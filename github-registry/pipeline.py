"""Factory v5.11. GitHub-issue / PR automation, controlled by n8n ticks.

This module does NOT spawn an orchestrator worker: the n8n schedule calls the
registry adapter and the existing manager, which spawns disposable AI workers.
GitHub Projects Status is the sole business state; PostgreSQL is only a ledger
of runs, PR SHA/review approvals, and idempotent defect links.

The GitHub WRITE token never enters the AI worker. Its workspace is read-only
here; vetted files are published using the Git Data API.
"""
from __future__ import annotations
from contextlib import contextmanager
import base64
import hashlib
import tomllib
import yaml
import json
import logging
import os
from typing import NamedTuple
import re
import stat
from pathlib import Path
from urllib.parse import quote
import uuid

import lifecycle
import planner
import intake

LOG = logging.getLogger('factory.github-pipeline')
SHA = re.compile(r'^[0-9a-f]{40}$')
JOB_ID = re.compile(r'^[a-f0-9]{20}$')
BRANCH = re.compile(r'^[a-zA-Z0-9][a-zA-Z0-9_./-]{0,139}$')
MAX_FILES = 12000
MAX_CHANGED = 120
MAX_BYTES = 25 * 1024 * 1024
MAX_FILE = 3 * 1024 * 1024
MAX_CI_PAGES = 100
FORBIDDEN_PATHS = ('.github/workflows/', '.github/CODEOWNERS', 'CODEOWNERS',
                   '.env', '.env.local', '.npmrc', '.pypirc', '.git-credentials',
                   '.mcp.json', '.claude', '.claude/', '.gemini', '.gemini/', '.codex', '.codex/')
# Generated folders and caches are not part of a PR. A tracked file in one of
# these folders is intentionally kept untouched on GitHub, never deleted.
SKIP_PARTS = frozenset(('.git','node_modules','.venv','venv','__pycache__',
    '.pytest_cache','.mypy_cache','.ruff_cache','.tox','.next','.cache',
    'dist','build','coverage','.idea','.vscode'))
SKIP_FILES = frozenset(('.coverage','.DS_Store'))


def parse_pipeline(raw, path, *, enabled=True):
    if raw is None:
        return {'enabled':False}
    if not isinstance(raw,dict):
        raise ValueError(f'{path}: pipeline must be mapping')
    allowed={'enabled','base_branch','developer_provider','reviewer_provider',
             'max_review_cycles','required_checks','check_sources','auto_merge'}
    if set(raw)-allowed:
        raise ValueError(f'{path}: unknown pipeline keys: {sorted(set(raw)-allowed)}')
    use=raw.get('enabled',False)
    if not isinstance(use,bool):
        raise ValueError(f'{path}: pipeline.enabled must be boolean')
    if not use:
        return {'enabled':False}
    if not enabled:
        raise ValueError(f'{path}: enabled pipeline on a disabled repository')
    base=raw.get('base_branch','main')
    if not isinstance(base,str) or not BRANCH.fullmatch(base) or '..' in base or base.endswith(('/', '.')):
        raise ValueError(f'{path}: invalid base_branch')
    dev=raw.get('developer_provider','codex')
    review=raw.get('reviewer_provider','claude')
    if dev not in ('codex','claude','gemini') or review not in ('codex','claude','gemini'):
        raise ValueError(f'{path}: invalid developer_provider/reviewer_provider')
    max_cycles=raw.get('max_review_cycles',3)
    if isinstance(max_cycles,bool) or not isinstance(max_cycles,int) or not 1<=max_cycles<=10:
        raise ValueError(f'{path}: max_review_cycles must be between 1 and 10')
    checks=raw.get('required_checks', [])
    if (not isinstance(checks,list) or len(checks)>20 or
            len(set(map(str,checks)))!=len(checks) or
            any(not isinstance(x,str) or not 1<=len(x)<=140 for x in checks)):
        raise ValueError(f'{path}: required_checks must be a list of unique check names')
    if 'code-factory/agent-review' in checks:
        raise ValueError(f'{path}: agent review is implicitly required, do not list it twice')
    auto=raw.get('auto_merge',False)
    if not isinstance(auto,bool) or (auto and not checks):
        raise ValueError(f'{path}: auto_merge requires non-empty required_checks')
    sources=raw.get('check_sources',{})
    if not isinstance(sources,dict) or any(name not in checks or not isinstance(source,dict)
            or set(source)!={'kind','id'} or source['kind'] not in ('app','user')
            or type(source['id']) is not int or source['id']<1 for name,source in sources.items()):
        raise ValueError(f'{path}: check_sources requires check names with kind app/user and positive id')
    return {'enabled':True,'check_sources':sources,'base_branch':base,'developer_provider':dev,
            'reviewer_provider':review,'max_review_cycles':max_cycles,
            'required_checks':checks,'auto_merge':auto}


def repo_path(slug):
    # slug already normalized by app.py config parser
    if not isinstance(slug,str) or not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+',slug):
        raise ValueError('Invalid GitHub repository')
    return 'repos/'+ '/'.join(quote(x,safe='') for x in slug.split('/'))


def read(gh,path,query=None):
    return gh.get(path,query=query)[0]


def publish_status(gh, repo, sha, state, description):
    if not SHA.fullmatch(str(sha)) or state not in ('success','failure','pending','error'):
        raise ValueError('Invalid commit SHA/status')
    return gh.request('POST',f'{repo_path(repo)}/statuses/{sha}',{
        'state':state, 'context':'code-factory/agent-review',
        'description':description[:130]})


def ignored_artifact(path):
    return any(part in SKIP_PARTS for part in path.split('/')) or path.split('/')[-1] in SKIP_FILES or path.endswith('.pyc')


REGULAR_MODES = frozenset(('100644','100755'))


class WorkspaceFile(NamedTuple):
    content: bytes
    mode: str


class FileChange(NamedTuple):
    path: str
    content: bytes | None
    mode: str


def safe_files(root):
    """Collect only source files, not runtime caches or .git internals.

    Never follow symlinks or allow generated files to leak into GitHub.
    """
    if root.parent.is_symlink() or not stat.S_ISDIR(root.lstat().st_mode):
        raise ValueError('Agent output directory missing or symlinked')

    def traversal_error(exc):
        raise exc

    collected={};total=0
    for parent, dirs, filenames in os.walk(root,topdown=True,followlinks=False,onerror=traversal_error):
        base=Path(parent)
        dirs[:]=[d for d in dirs if d not in SKIP_PARTS]
        for name in dirs:
            directory=base/name
            if not stat.S_ISDIR(directory.lstat().st_mode):
                raise ValueError(f'Unsupported directory in workspace: {directory.relative_to(root)}')
        for name in filenames:
            item=base/name
            relative=item.relative_to(root).as_posix()
            if ignored_artifact(relative):
                continue
            info=item.lstat()
            if not stat.S_ISREG(info.st_mode):
                raise ValueError(f'Unsupported file in workspace: {relative}')
            if len(collected)>=MAX_FILES:
                raise ValueError('Repository too large for starter publisher')
            size=info.st_size
            if size>MAX_FILE:
                raise ValueError(f'Oversized source file: {relative}')
            total+=size
            if total>MAX_BYTES:
                raise ValueError('Repository output exceeds size limit')
            descriptor=os.open(item,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
            with os.fdopen(descriptor,'rb') as source:
                opened=os.fstat(source.fileno())
                if not stat.S_ISREG(opened.st_mode) or opened.st_mode!=info.st_mode:
                    raise ValueError(f'Unsupported or changed file in workspace: {relative}')
                content=source.read(size+1)
            if len(content)!=size:
                raise ValueError(f'Workspace file changed during read: {relative}')
            mode='100755' if info.st_mode & stat.S_IXUSR else '100644'
            collected[relative]=WorkspaceFile(content,mode)
    return collected


def _git_sha(content):
    return hashlib.sha1(b'blob '+str(len(content)).encode()+b'\0'+content).hexdigest()


class PublicationConflict(ValueError):
    pass


def branch_head(gh, endpoint, branch, *, missing_ok=False):
    try:
        response=read(gh,f'{endpoint}/git/ref/heads/{quote(branch,safe="/")}')
    except Exception as exc:
        if missing_ok and getattr(exc,'status_code',None)==404:
            return None
        raise
    sha=response['object']['sha']
    if not SHA.fullmatch(str(sha)):
        raise ValueError('Invalid GitHub branch SHA')
    return sha


def protected_path(path):
    return any(part.startswith('.env') or part in ('.npmrc','.pypirc','.git-credentials','.mcp.json','.claude','.codex','.gemini','id_rsa','id_ed25519') or part.endswith(('.pem','.key','.p12','.pfx')) for part in Path(path).parts) or any(path==rule or (rule.endswith('/') and path.startswith(rule))
               for rule in FORBIDDEN_PATHS)


STRUCTURED_MAX_NODES = 50000
STRUCTURED_MAX_EDGES = 100000
STRUCTURED_MAX_DEPTH = 64
YAML_MAX_NUMERIC_CHARS = 256
YAML_MAX_NUMERIC_SEGMENTS = 32
SECRET_KEY = re.compile(r'(?i)(password|secret|api[_-]?key|access[_-]?token|refresh[_-]?token)')


class BoundedYamlLoader(yaml.SafeLoader):
    """Bound composition before constructing an attacker-controlled YAML graph."""
    def __init__(self, stream):
        super().__init__(stream)
        self.factory_nodes = self.factory_depth = self.factory_merge_edges = 0
        self.factory_flattened, self.factory_flattening = set(), set()

    def compose_node(self, parent, index):
        self.factory_nodes += 1
        self.factory_depth += 1
        try:
            if self.factory_nodes > STRUCTURED_MAX_NODES or self.factory_depth > STRUCTURED_MAX_DEPTH:
                raise PublicationConflict('Structured outgoing file exceeds parser budget')
            return super().compose_node(parent, index)
        finally:
            self.factory_depth -= 1

    def construct_object(self, node, deep=False):
        # Resolved tags cover both implicit numbers and explicit !!int/!!float.
        # Check raw text before SafeConstructor strips underscores, parses
        # segments or performs growing arbitrary-precision arithmetic.
        if isinstance(node, yaml.ScalarNode) and node.tag in (
                'tag:yaml.org,2002:int', 'tag:yaml.org,2002:float'):
            if (len(node.value) > YAML_MAX_NUMERIC_CHARS
                    or node.value.count(':') + 1 > YAML_MAX_NUMERIC_SEGMENTS):
                raise PublicationConflict('YAML numeric scalar exceeds construction budget')
        return super().construct_object(node, deep=deep)

    def flatten_mapping(self, node):
        # SafeLoader expands merge keys before constructing dictionaries. Bound
        # that expansion too, otherwise a small alias DAG can allocate huge lists.
        # Retain bounded node references across documents, avoiding reused ids.
        identity=node
        if identity in self.factory_flattened:
            return
        if identity in self.factory_flattening:
            raise PublicationConflict('Cyclic YAML merge; publication refused')
        self.factory_flattening.add(identity)
        for key, value in node.value:
            if key.tag != 'tag:yaml.org,2002:merge':
                continue
            sources=([value] if isinstance(value,yaml.MappingNode) else
                     value.value if isinstance(value,yaml.SequenceNode) else [])
            for source in sources:
                if isinstance(source,yaml.MappingNode):
                    self.flatten_mapping(source)
                    self.factory_merge_edges += len(source.value)
                    if self.factory_merge_edges > STRUCTURED_MAX_EDGES:
                        raise PublicationConflict('YAML merge exceeds expansion budget')
        super().flatten_mapping(node)
        self.factory_flattening.remove(identity)
        self.factory_flattened.add(identity)


def structured_secret(value, *, max_nodes=STRUCTURED_MAX_NODES,
                      max_edges=STRUCTURED_MAX_EDGES, max_depth=STRUCTURED_MAX_DEPTH,
                      stats=None):
    """Visit a graph once; cycles and exhausted budgets always block publication."""
    complete, visiting, key_matches = set(), set(), {}
    nodes = edges = 0

    def visit(entry, depth):
        nonlocal nodes, edges
        if depth > max_depth:
            raise PublicationConflict('Structured outgoing file exceeds depth budget')
        identity = id(entry)
        if identity in visiting:
            raise PublicationConflict('Cyclic structured outgoing file; publication refused')
        if identity in complete:
            return False
        nodes += 1
        if nodes > max_nodes:
            raise PublicationConflict('Structured outgoing file exceeds node budget')
        if isinstance(entry, (dict, list)):
            visiting.add(identity)
            children = entry.items() if isinstance(entry, dict) else enumerate(entry)
            for key, child in children:
                edges += 2 if isinstance(entry, dict) else 1
                if edges > max_edges:
                    raise PublicationConflict('Structured outgoing file exceeds edge budget')
                if isinstance(entry, dict):
                    key_id = id(key)
                    if key_id not in key_matches:
                        nodes += 1
                        if nodes > max_nodes:
                            raise PublicationConflict('Structured outgoing file exceeds node budget')
                        key_matches[key_id] = bool(SECRET_KEY.search(str(key)))
                    if key_matches[key_id] and isinstance(child, str) and len(child) >= 16:
                        return True
                if visit(child, depth + 1):
                    return True
            visiting.remove(identity)
        complete.add(identity)
        return False

    try:
        return visit(value, 0)
    finally:
        if stats is not None:
            stats.update(nodes=nodes, edges=edges)


def collect_changes(gh, endpoint, job_id, parent, *, atomic_rework=False):
    """Compare the worker snapshot against the pinned Git tree."""
    if not JOB_ID.fullmatch(str(job_id)) or not SHA.fullmatch(str(parent)):
        raise PublicationConflict('Invalid job ID or base SHA')
    root=Path('/opt/factory-workspaces')/job_id/'project'
    try:
        files=safe_files(root)
    except (ValueError, OSError) as exc:
        raise PublicationConflict(str(exc)) from exc
    parent_commit=read(gh,f'{endpoint}/git/commits/{parent}')
    tree_sha=parent_commit['tree']['sha']
    remote_tree=read(gh,f'{endpoint}/git/trees/{tree_sha}',query={'recursive':'1'})
    if remote_tree.get('truncated'):
        raise PublicationConflict('GitHub repository tree truncated; refusing incomplete publish')
    remote={}
    for entry in remote_tree.get('tree',[]):
        path=entry['path']
        if entry.get('type')=='blob':
            remote[path]=entry
        elif entry.get('type')=='commit':
            # Submodule contents do not appear in output, but must not be deleted.
            raise PublicationConflict('Submodule repository unsupported by publisher')
    if len(remote)>MAX_FILES:
        raise PublicationConflict('Remote repository too large for starter publisher')
    # Protected paths are preserved intact even if the checkout has no matching file.
    changes=[]
    for path, (content,mode) in sorted(files.items()):
        previous=remote.get(path)
        digest=_git_sha(content)
        if previous and previous['sha']==digest and previous['mode']==mode:
            continue
        if protected_path(path):
            raise PublicationConflict(f'Protected configuration modified by agent: {path}')
        if b'\0' in content:
            raise PublicationConflict(f'Binary changes not supported: {path}')
        if previous and previous['mode'] not in REGULAR_MODES:
            raise PublicationConflict(f'Cannot modify special Git file: {path}')
        if atomic_rework and (mode!='100644' or (previous and previous['mode']!=mode)):
            raise PublicationConflict(f'Rework with executable files or mode changes requires a manual commit: {path}')
        suffix=Path(path).suffix.lower()
        if suffix in ('.json','.yaml','.yml','.toml'):
            try:
                text=content.decode('utf-8')
                document=(json.loads(text) if suffix=='.json' else
                          tomllib.loads(text) if suffix=='.toml' else list(yaml.load_all(text, Loader=BoundedYamlLoader)))
                contains_secret=structured_secret(document)
            except (ValueError,UnicodeDecodeError,yaml.YAMLError,RecursionError):
                raise PublicationConflict('Invalid structured outgoing file; publication refused') from None
            if contains_secret:
                raise PublicationConflict('Credential structure in outgoing file; publication refused')
        secrets=[value.encode() for key,value in os.environ.items()
                 if any(part in key for part in ('PASSWORD','TOKEN','SECRET','ENCRYPTION_KEY')) and len(value)>=16]
        if any(value in content for value in secrets):
            raise PublicationConflict('Known credential in outgoing file; publication refused')
        if re.search(rb'(?:-----BEGIN [A-Z ]*PRIVATE KEY-----|(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|AKIA[A-Z0-9]{16})|(?i:password|secret|api[_-]?key|access[_-]?token|refresh[_-]?token)["\']?\s*[=:]\s*["\']?[A-Za-z0-9/+_=.-]{16,})',content):
            raise PublicationConflict('Potential credential in outgoing file; publication refused')
        changes.append(FileChange(path,content,mode))
    for path in sorted(set(remote)-set(files)):
        if ignored_artifact(path):
            continue
        if protected_path(path):
            raise PublicationConflict(f'Protected configuration deleted by agent: {path}')
        mode=remote[path]['mode']
        if mode not in REGULAR_MODES:
            raise PublicationConflict(f'Cannot delete special Git file: {path}')
        changes.append(FileChange(path,None,mode))
    if not changes:
        raise PublicationConflict('Developer did not change any repository files')
    if len(changes)>MAX_CHANGED:
        raise PublicationConflict('Too many changed files for a single autonomous run')
    return tree_sha,changes


def prepare_tree(gh,endpoint,tree_sha,changes):
    tree_changes=[]
    for path, content, mode in changes:
        if content is None:
            tree_changes.append({'path':path,'mode':mode,'type':'blob','sha':None})
        else:
            blob=gh.request('POST',f'{endpoint}/git/blobs',{
                'content':base64.b64encode(content).decode('ascii'), 'encoding':'base64'})
            tree_changes.append({'path':path,'mode':mode,'type':'blob','sha':blob['sha']})
    return gh.request('POST',f'{endpoint}/git/trees',{'base_tree':tree_sha,'tree':tree_changes})['sha']


def publish_rework(gh,repo,number,job_id,parent,target,publication,record_intent):
    endpoint=repo_path(repo)
    branch=target['branch']
    pr_number=target['pr_number']
    pull=read(gh,f'{endpoint}/pulls/{pr_number}')
    if pull['state']!='open' or pull['base']['ref']!=target['base_branch'] or pull['head']['ref']!=branch:
        raise PublicationConflict('Tracked pull request changed before publication')
    headline=f'factory: implement #{number}'
    body=f'Factory job: {job_id}'

    def recover():
        current=branch_head(gh,endpoint,branch)
        if current==parent:
            return None
        if publication:
            commit=read(gh,f'{endpoint}/git/commits/{current}')
            if ([item['sha'] for item in commit['parents']]==[parent] and
                    commit['tree']['sha']==publication['tree_sha'] and
                    commit['message'].rstrip()==f'{headline}\n\n{body}'):
                return current
        raise PublicationConflict('PR branch changed since dispatch; a fresh worker is required')

    head=recover()
    if head is None:
        tree,changes=collect_changes(gh,endpoint,job_id,parent,atomic_rework=True)
        intended={'tree_sha':prepare_tree(gh,endpoint,tree,changes),'changes':len(changes)}
        if publication and publication!=intended:
            raise PublicationConflict('Workspace changed after recording publication intent')
        publication=intended
        if record_intent:
            record_intent(publication)
        additions=[{'path':path,'contents':base64.b64encode(content).decode('ascii')}
                   for path,content,_ in changes if content is not None]
        deletions=[{'path':path} for path,content,_ in changes if content is None]
        try:
            data=gh.graphql("""mutation($input:CreateCommitOnBranchInput!) {
                createCommitOnBranch(input:$input) { commit { oid tree { oid } } }
            }""",{'input':{
                'branch':{'repositoryNameWithOwner':repo,'refName':branch},
                'message':{'headline':headline,'body':body},
                'expectedHeadOid':parent,
                'fileChanges':{'additions':additions,'deletions':deletions},
            }})
            committed=data['createCommitOnBranch']['commit']
            if committed['tree']['oid']!=publication['tree_sha']:
                raise PublicationConflict('GitHub returned a commit with unexpected files')
            head=committed['oid']
        except PublicationConflict:
            raise
        except Exception:
            head=recover()
            if head is None:
                raise
    if not SHA.fullmatch(str(head)) or branch_head(gh,endpoint,branch)!=head:
        raise PublicationConflict('PR branch changed during publish')
    return {'number':pr_number,'branch':branch,'base':target['base_branch'],
            'head_sha':head,'changes':publication['changes']}


def publish_changes(gh, repo, number, job_id, pipeline, *, parent, existing_pr=None,
                    publication=None, record_intent=None, commit_date=None, branch=None):
    """Record the expected changes before creating or updating the PR branch."""
    if not JOB_ID.fullmatch(str(job_id)) or not SHA.fullmatch(str(parent)):
        raise PublicationConflict('Invalid job ID or missing pinned checkout')
    if existing_pr:
        return publish_rework(gh,repo,number,job_id,parent,existing_pr,publication,record_intent)
    endpoint=repo_path(repo)
    branch=branch or f'factory/issue-{number}'
    base=pipeline['base_branch']
    current=branch_head(gh,endpoint,branch,missing_ok=True)
    if publication is None:
        if current is not None or branch_head(gh,endpoint,base)!=parent:
            raise PublicationConflict('GitHub branch changed since dispatch; a fresh worker is required')
        tree,changes=collect_changes(gh,endpoint,job_id,parent)
        commit={'message':f'factory: implement #{number}',
                'tree':prepare_tree(gh,endpoint,tree,changes),'parents':[parent]}
        if commit_date:
            author={'name':'Code Factory','email':'factory@users.noreply.github.com','date':commit_date}
            commit.update(author=author,committer=author)
        head=gh.request('POST',f'{endpoint}/git/commits',commit)['sha']
        publication={'head_sha':head,'changes':len(changes)}
        if record_intent:
            record_intent(publication)
    head=publication['head_sha']
    if current!=head:
        if current is not None or branch_head(gh,endpoint,base)!=parent:
            raise PublicationConflict('Base or output branch changed before publishing')
        gh.request('POST',f'{endpoint}/git/refs',{'ref':'refs/heads/'+branch,'sha':head})
    owner=repo.split('/')[0]
    listed=read(gh,f'{endpoint}/pulls',{'head':f'{owner}:{branch}','state':'open','per_page':100})
    if listed:
        matching=[pr for pr in listed if pr['head']['sha']==head and pr['base']['ref']==base]
        if len(listed)!=1 or len(matching)!=1:
            raise PublicationConflict('Existing PR does not match the recorded publication')
        pr_number=matching[0]['number']
    else:
        created=gh.request('POST',f'{endpoint}/pulls',{
            'title':f'Factory: #{number}',
            'body':f'Automatischer Entwicklungs-Pull-Request fuer #{number}.\n\nCloses #{number}',
            'head':branch,'base':base,'draft':False})
        if created['head']['sha']!=head or created['base']['ref']!=base:
            raise PublicationConflict('Created pull request does not match the intended publication')
        pr_number=created['number']
    return {'number':pr_number,'branch':branch,'base':base,**publication}


def ci_entries(gh, endpoint, *, collection=None, query=None):
    url=endpoint
    seen=set()
    count=0
    for _ in range(MAX_CI_PAGES):
        if url in seen:
            raise ValueError('Repeated GitHub CI pagination link')
        seen.add(url)
        response,links=gh.get(url,query=query)
        entries=response.get(collection) if collection and isinstance(response,dict) else response
        if not isinstance(entries,list):
            raise ValueError('Invalid GitHub CI response')
        count+=len(entries)
        yield from entries
        next_link=re.search(r'<([^>]+)>;\s*rel="next"',links)
        if not next_link:
            if isinstance(response,dict) and response.get('total_count',count)>count:
                raise ValueError('GitHub returned an incomplete CI check list')
            return
        url=next_link.group(1)
        query=None
    raise ValueError('GitHub CI pagination limit exceeded')


def checks_state(gh,repo,sha,checks,sources=None):
    """Evaluate current checks and latest status from each publisher on the reviewed SHA."""
    endpoint=repo_path(repo)
    records={}
    statuses={}
    for status in ci_entries(gh,f'{endpoint}/commits/{sha}/statuses',query={'per_page':100}):
        context=status.get('context')
        source=(sources or {}).get(context)
        if context in checks and (sources is None or (source and source['kind']=='user'
                and (status.get('creator') or {}).get('id')==source['id']
                and status.get('sha')==sha)):
            creator=status.get('creator') or {}
            statuses.setdefault((context,creator.get('id')),status['state'])
    for name in checks:
        results=[state for (context,_),state in statuses.items() if context==name]
        runs=list(ci_entries(gh,f'{endpoint}/commits/{sha}/check-runs',collection='check_runs',
                             query={'check_name':name,'filter':'latest','per_page':100}))
        runs=[run for run in runs if run.get('name')==name and run.get('head_sha',sha)==sha]
        if sources is not None:
            source=sources.get(name)
            runs=[run for run in runs if source and source['kind']=='app'
                  and (run.get('app') or {}).get('id')==source['id'] and run.get('head_sha')==sha]
        results.extend('pending' if run.get('status')!='completed'
                       else 'success' if run.get('conclusion')=='success' else 'failure'
                       for run in runs)
        if any(state in ('error','failure') for state in results):
            records[name]='failure'
        elif len(runs)>1 or len([key for key in statuses if key[0]==name])>1:
            records[name]='error'
        elif results:
            records[name]='success' if all(state=='success' for state in results) else 'pending'
    if any(state in ('failure','error') for state in records.values()):
        return 'failure',records
    if any(records.get(name)!='success' for name in checks):
        return 'pending',records
    return 'success',records


def create_review_defect(gh,repo,parent,pr,sha,findings,*,digest=''):
    details='\n'.join(f'- **{x["title"]}** ({x.get("path") or "unbekannt"}): {x["detail"]}' for x in findings)
    title=f'[Factory QA] Fehler bei #{parent}: {findings[0]["title"]}'[:240]
    body=(f'Automatisch erkannter Review-/Testfehler.\n\n'
          f'Ursprungs-Issue: #{parent}\nPull Request: #{pr}\nCommit: `{sha}`\n\n'
          f'### Befunde\n{details}\n\n'
          f'<!-- factory:review-defect parent={parent} sha={sha} digest={digest} -->')[:60000]
    # Provision dedicated marker label so generated review defects are NEVER
    # routed as independent development jobs by the regular Issue scanner.
    try:
        read(gh,f'{repo_path(repo)}/labels/{quote("factory:review-defect",safe="")}')
    except Exception as exc:
        if '404' not in str(exc):
            raise
        gh.request('POST',f'{repo_path(repo)}/labels',{
            'name':'factory:review-defect','color':'B60205',
            'description':'Generated by independent Factory review; do not auto-dispatch'})
    return gh.request('POST',f'{repo_path(repo)}/issues',{
        'title':title,'body':body,'labels':['factory:review-defect']})['number']


class CompletionPaused(RuntimeError):
    pass


class InvalidClaimEvent(ValueError):
    pass


class PrerequisitesPending(RuntimeError):
    def __init__(self, reason, *, approval=None):
        super().__init__(reason)
        self.approval=approval


class DispatchRejected(ValueError):
    pass


class DispatchTargetUnavailable(DispatchRejected):
    pass


class PipelineCoordinator(lifecycle.Coordinator):
    @contextmanager
    def _run_lock(self, key):
        with self.app.database() as conn,conn.cursor() as cur:
            cur.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))',(key,))
            yield

    def _record_child(self, repo, issue):
        with self.app.database() as conn,conn.cursor() as cur:
            cur.execute('''INSERT INTO factory_registry.plan_children
                (repository,issue_number,node_id,content_hash) VALUES (%s,%s,%s,%s)
                ON CONFLICT (repository,issue_number) DO NOTHING''',
                (repo.lower(),issue['number'],issue['node_id'],planner.content_hash(issue)))

    def _trusted_child(self, repo, issue, *, record=None):
        child=planner.parse_child(issue)
        if not child or not child['revision']:
            return False
        return ((record or self._child_record(repo,issue['number']))==(issue.get('node_id'),planner.content_hash(issue))
                and child['revision']==self._active_revision(repo,child['parent']))

    def _classify_plan_child(self,repo,issue,event=None):
        child=planner.parse_child(issue)
        known=self._child_record(repo,issue['number'])
        if known or child or (event and planner.parse_child(event)):
            if not self._trusted_child(repo,issue,record=known):
                raise InvalidClaimEvent('Issue is not part of the active Factory plan revision')
        return child

    def _child_record(self,repo,number):
        with self.app.database() as conn,conn.cursor() as cur:
            cur.execute('''SELECT node_id,content_hash FROM factory_registry.plan_children
                WHERE repository=%s AND issue_number=%s''',(repo.lower(),number))
            return cur.fetchone()

    def _active_revision(self,repo,parent):
        with self.app.database() as conn,conn.cursor() as cur:
            cur.execute('''SELECT COALESCE(
                (SELECT revision FROM factory_registry.active_plans WHERE repository=%s AND issue_number=%s),
                (SELECT id FROM factory_registry.issue_runs
                 WHERE lower(repository)=%s AND issue_number=%s AND stage='planner' AND status='completed'
                 ORDER BY created_at DESC,id DESC LIMIT 1))''',(repo.lower(),parent,repo.lower(),parent))
            return cur.fetchone()[0]

    def _activate_plan(self,repo,parent,revision,feature_tasks):
        with self.app.database() as conn,conn.cursor() as cur:
            cur.execute('''INSERT INTO factory_registry.active_plans(repository,issue_number,revision,feature_tasks)
                VALUES (%s,%s,%s,%s::jsonb) ON CONFLICT(repository,issue_number) DO UPDATE
                SET revision=EXCLUDED.revision,feature_tasks=EXCLUDED.feature_tasks''',
                (repo.lower(),parent,revision,json.dumps(feature_tasks)))

    def _feature_tasks(self,repo,feature,marker):
        with self.app.database() as conn,conn.cursor() as cur:
            cur.execute('''SELECT feature_tasks FROM factory_registry.active_plans
                WHERE repository=%s AND issue_number=%s AND revision=%s''',
                (repo.lower(),marker['parent'],marker['revision']))
            row=cur.fetchone()
        return row[0].get(str(feature),[]) if row and row[0] is not None else None

    def _review_track(self,repo,number,track,sha,*,policy_blocked=False,force=False):
        if not SHA.fullmatch(str(sha)):
            raise ValueError('Invalid pull request head SHA')
        was_blocked=track.get('review_verdict')=='policy_blocked'
        if not force and track['head_sha']==sha and was_blocked==policy_blocked:
            return track
        with self.app.database() as conn,conn.cursor() as cur:
            cur.execute('''UPDATE factory_registry.pr_tracking
                SET head_sha=%s,reviewed_sha=NULL,reviewed_basis=NULL,review_verdict=%s,
                    review_generation=review_generation+1,ci_rework=NULL,rework_report=NULL,updated_at=NOW()
                WHERE repository=%s AND issue_number=%s AND pr_number=%s AND head_sha=%s
                  AND review_generation=%s AND merge_sha IS NULL AND NOT merge_pending''',
                (sha,'policy_blocked' if policy_blocked else None,repo,number,track['pr_number'],
                 track['head_sha'],track['review_generation']))
        return self._track(repo,number)

    def _observe_pull(self,gh,repo,number,track,pull,allowed_base):
        blocked=(pull['base']['ref']!=track['base_branch'] or pull['base']['ref']!=allowed_base)
        basis_changed=False
        if not blocked and track.get('reviewed_sha')==pull['head']['sha']:
            basis_changed=(track.get('reviewed_basis')!=self._pull_basis(gh,repo,pull))
        return self._review_track(repo,number,track,pull['head']['sha'],policy_blocked=blocked,force=basis_changed)

    def _pull_basis(self,gh,repo,pull):
        compare=read(gh,f'{repo_path(repo)}/compare/{pull["base"]["sha"]}...{pull["head"]["sha"]}',{'per_page':1})
        basis=compare['merge_base_commit']['sha']
        if not SHA.fullmatch(str(basis)):
            raise ValueError('Invalid GitHub merge base SHA')
        return basis

    def _configs(self):
        gh=self.client()
        reg=os.getenv('FACTORY_GITHUB_REGISTRY_REPO','')
        configs=gh.registry(reg,self.app.effective_registry_ref(gh,reg),
                            os.getenv('FACTORY_GITHUB_REGISTRY_DIR','repos'))
        return gh, {c['repository'].lower():c for c in configs if c['enabled'] and c['pipeline']['enabled']}

    def _track(self,repo,number):
        with self.app.database() as conn,conn.cursor() as cur:
            cur.execute('''SELECT branch,base_branch,pr_number,head_sha,reviewed_sha,review_verdict,retry_count,review_generation,reviewed_basis,rework_report,updated_at
                FROM factory_registry.pr_tracking WHERE repository=%s AND issue_number=%s''',(repo,number))
            row=cur.fetchone()
        if not row:
            return None
        return dict(zip(('branch','base_branch','pr_number','head_sha','reviewed_sha','review_verdict','retry_count','review_generation','reviewed_basis','rework_report','updated_at'),row))

    def _save_track(self,repo,number,data):
        with self.app.database() as conn,conn.cursor() as cur:
            cur.execute('''INSERT INTO factory_registry.pr_tracking
                (repository,issue_number,branch,base_branch,pr_number,head_sha,reviewed_sha,review_verdict,retry_count,reviewed_basis,rework_report)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb)
                ON CONFLICT(repository,issue_number) DO UPDATE SET
                branch=EXCLUDED.branch,base_branch=EXCLUDED.base_branch,
                pr_number=EXCLUDED.pr_number,head_sha=EXCLUDED.head_sha,
                reviewed_sha=EXCLUDED.reviewed_sha,review_verdict=EXCLUDED.review_verdict,
                reviewed_basis=EXCLUDED.reviewed_basis,retry_count=EXCLUDED.retry_count,
                rework_report=EXCLUDED.rework_report,
                ci_rework=CASE WHEN pr_tracking.pr_number IS DISTINCT FROM EXCLUDED.pr_number
                                  OR pr_tracking.head_sha IS DISTINCT FROM EXCLUDED.head_sha
                               THEN NULL ELSE pr_tracking.ci_rework END,
                merge_pending=CASE WHEN pr_tracking.pr_number IS DISTINCT FROM EXCLUDED.pr_number THEN FALSE ELSE pr_tracking.merge_pending END,
                merge_sha=CASE WHEN pr_tracking.pr_number IS DISTINCT FROM EXCLUDED.pr_number THEN NULL ELSE pr_tracking.merge_sha END,
                finalized_at=CASE WHEN pr_tracking.pr_number IS DISTINCT FROM EXCLUDED.pr_number THEN NULL ELSE pr_tracking.finalized_at END,
                updated_at=NOW()''',
                (repo,number,data['branch'],data['base_branch'],data.get('pr_number'),data.get('head_sha'),
                 data.get('reviewed_sha'),data.get('review_verdict'),data.get('retry_count',0),data.get('reviewed_basis'),
                 json.dumps(data['rework_report']) if data.get('rework_report') else None))

    def collect_events(self,gh,config,*,first_scan_at=None):
        if not config.get('pipeline',{}).get('enabled'):
            return super().collect_events(gh,config,first_scan_at=first_scan_at)
        board=self.board(gh,config)
        result=[]
        statuses=config['kanban']['columns']
        if config.get('planning',{}).get('enabled'):
            # GitHub Status is the sole business state. Automatic release does
            # not use a worker; it checks that the plan and all dependencies are Done.
            repo=config['repository']
            planner.release_tasks(gh,board,trusted=lambda issue: self._trusted_child(repo,issue),
                                  planned_tasks=lambda feature,marker: self._feature_tasks(repo,feature,marker))
        intake_statuses=({statuses['development_intake'],statuses['bug_intake'],statuses['feature_intake']}
                         if config.get('intake',{}).get('enabled') and
                            config['intake'].get('auto_plan_on_create',True) else set())
        for card in board.all_cards():
            issue=card['issue']; status=card['status']
            if issue.get('state')!='open' or status not in (
                    {statuses['ready'],statuses['in_progress'],statuses['review']} | intake_statuses):
                continue
            # Child review defects stay in GitHub as separate tickets but are not
            # independently auto-dispatched or allowed to trigger a review loop.
            details=gh.issue(config['repository'],issue['number'])
            labels={x.get('name') for x in details.get('labels',[]) if isinstance(x,dict)}
            if 'factory:review-defect' in labels or self.app.ignored_issue(details,config):
                continue
            try:
                child=self._classify_plan_child(config['repository'],details)
            except InvalidClaimEvent:
                continue
            work_type=intake.issue_type(details,child)
            if config.get('intake',{}).get('enabled'):
                if work_type not in ('development','bug','feature'):
                    # Unclassified/mixed-label Issues must be categorized first.
                    continue
                if status in intake_statuses and (child is not None or
                        status!=statuses[work_type+'_intake']):
                    continue
            state=self._track(config['repository'],issue['number'])
            if status==statuses['in_progress'] and (not state or state.get('review_verdict')!='fail'):
                continue
            if status==statuses['review']:
                if not state or not state.get('pr_number'):
                    continue
                pull=read(gh,f'{repo_path(config["repository"])}/pulls/{state["pr_number"]}')
                if pull.get('state')!='open':
                    continue
                state=self._observe_pull(gh,config['repository'],issue['number'],state,pull,config['pipeline']['base_branch'])
                if not state or state.get('review_verdict')=='policy_blocked' or state['reviewed_sha']==state['head_sha']:
                    continue
            if not state and first_scan_at and config['issues']['initial_sync']=='new_only':
                if self.app.iso_dt(card.get('item_updated_at') or issue['updated_at'])<=first_scan_at:
                    continue
            event=self.app.make_event(issue,config)
            event['board_item_id']=card['item_id'];event['board_updated_at']=card.get('item_updated_at');event['status_approval']=card.get('status_approval')
            event['work_type']=work_type
            event['event_type']='github.pipeline.'+('review' if status==statuses['review'] else
                'plan' if child is None and config.get('planning',{}).get('enabled') else 'develop')
            event['event_key']=hashlib.sha256(json.dumps([config['repository'].lower(),issue['number'],
              card['item_id'],card.get('item_updated_at'),details.get('updated_at'),status,state['head_sha'] if state else '',state.get('review_generation',0) if state else 0],sort_keys=True).encode()).hexdigest()
            result.append(event)
        return result

    def claim(self):
        if os.getenv('FACTORY_GITHUB_AUTORUN_ENABLED','false').lower()!='true':
            return {'claimed':False,'reason':'FACTORY_GITHUB_AUTORUN_ENABLED=false'}
        gh,configs=self._configs()
        # Reserve the turn in a short transaction. No queue or GitHub work
        # holds the shared scheduler lock.
        with self.app.database() as conn,conn.cursor() as cur:
            cur.execute('''UPDATE factory_registry.runner_schedule
                SET slot=mod(slot+1,3) WHERE id=TRUE RETURNING slot''')
            slot=cur.fetchone()[0]
        # Prefer fresh work immediately after operational recovery, then
        # revisit a dependency wait. Empty slots fall through in that order.
        order=(('waiting','recovery','fresh'),
               ('recovery','fresh','waiting'),
               ('fresh','recovery','waiting'))
        with self.app.database() as conn,conn.cursor() as cur:
            for kind in order[slot]:
                if kind=='fresh':
                    result=self._claim_pending(conn,cur,gh,configs)
                else:
                    result=self._recover_due(cur,configs,waiting=kind=='waiting')
                if result:
                    return result
        return {'claimed':False,'reason':'No eligible work in the current registry allowlist'}

    def _recover_due(self,cur,configs,*,waiting):
        # Keep durable in-flight/ACK recovery separate from dependency waits.
        cur.execute('''WITH stale AS (
                SELECT id FROM factory_registry.issue_runs
                WHERE (status IN ('claimed','running') OR
                       (status IN ('completed','failed') AND job_id IS NOT NULL
                        AND dispatch IS NOT NULL AND NOT workspace_acknowledged AND NOT preserve_workspace))
                  AND waiting_for_prerequisites=%s
                  AND lower(repository)=ANY(%s) AND updated_at < NOW() - INTERVAL '90 seconds'
                  AND (status<>'claimed' OR next_dispatch_at IS NULL OR next_dispatch_at<=NOW())
                ORDER BY updated_at,id FOR UPDATE SKIP LOCKED LIMIT 1
            ) UPDATE factory_registry.issue_runs r SET updated_at=NOW() FROM stale
              WHERE r.id=stale.id RETURNING r.id,r.repository,r.issue_number,r.stage''',(waiting,list(configs)))
        recovered=cur.fetchone()
        if recovered:
            run_id,repo,number,stage=recovered
            return {'claimed':True,'run_id':run_id,'repository':repo,'issue_number':number,'stage':stage}

    def _claim_pending(self,conn,cur,gh,configs):
        enabled=[repo for repo,conf in configs.items() if conf['agent']['auto_execute']]
        cur.execute('''SELECT id,payload FROM factory_registry.issue_events
                WHERE status='pending' AND next_claim_at<=NOW() AND lower(repository)=ANY(%s)
                  AND payload->>'board_item_id' IS NOT NULL
                ORDER BY CASE payload->>'work_type' WHEN 'development' THEN 0 WHEN 'bug' THEN 1 WHEN 'feature' THEN 2 ELSE 3 END,
                id FOR UPDATE SKIP LOCKED LIMIT 100''',(enabled,))
        quota={}
        for event_id,payload in cur.fetchall():
            # Every examined pending event yields its place until its next retry.
            cur.execute('''UPDATE factory_registry.issue_events
                SET next_claim_at=NOW()+make_interval(secs=>LEAST(21600,60*(1 << LEAST(claim_deferrals,9)))),
                    claim_deferrals=LEAST(claim_deferrals+1,10) WHERE id=%s''',(event_id,))
            try:
                with conn.transaction():
                    result=self._claim_candidate(cur,gh,configs,quota,event_id,payload)
            except (InvalidClaimEvent,lifecycle.ProjectItemUnavailable) as exc:
                cur.execute("""UPDATE factory_registry.issue_events
                    SET status='acknowledged',acknowledged_at=NOW(),claim_error=%s WHERE id=%s""",
                    (str(exc),event_id))
                LOG.warning('Queue event %s retired: %s',event_id,exc)
                continue
            except (self.app.RegistryError,RuntimeError,ValueError,KeyError,TypeError) as exc:
                cur.execute('UPDATE factory_registry.issue_events SET claim_error=%s WHERE id=%s',
                            (type(exc).__name__,event_id))
                LOG.warning('Queue event %s deferred after %s',event_id,type(exc).__name__)
                continue
            if result:
                return result

    def _claim_candidate(self,cur,gh,configs,quota,event_id,payload):
        event=payload if isinstance(payload,dict) else json.loads(payload)
        if not isinstance(event,dict) or not isinstance(event.get('repository'),str):
            raise InvalidClaimEvent('Invalid queue payload')
        conf=configs.get(event['repository'].lower())
        if not conf:
            return None
        if not conf['agent']['auto_execute'] or not event.get('board_item_id'):
            return None
        repo,number=event['repository'],event.get('issue_number')
        if not isinstance(number,int) or isinstance(number,bool) or number<1:
            raise InvalidClaimEvent('Invalid issue number')
        board=self.board(gh,conf)
        approval=event.get('status_approval')
        current=board.current_card(event['board_item_id'])
        if not approval or not approval.get('version') or self._board_approval(current)!=approval:
            raise InvalidClaimEvent('Status approval changed or is missing; queue a fresh approval')
        status=current['status']
        track=self._track(repo,number)
        stage=None
        planning_enabled=conf.get('planning',{}).get('enabled',False)
        try:
            issue=gh.issue(repo,number)
        except self.app.RegistryError as exc:
            if getattr(exc,'status_code',None)==404:
                raise InvalidClaimEvent('Issue no longer exists or is inaccessible') from exc
            raise
        if issue.get('number')!=number:
            raise InvalidClaimEvent('Issue reference resolved to a different issue')
        if issue.get('state')!='open':
            cur.execute("UPDATE factory_registry.issue_events SET status='acknowledged' WHERE id=%s",(event_id,))
            return None
        if self.app.ignored_issue(issue,conf):
            cur.execute("UPDATE factory_registry.issue_events SET status='acknowledged' WHERE id=%s",(event_id,))
            return None
        child=self._classify_plan_child(repo,issue,event)
        if child and not planning_enabled:
            raise InvalidClaimEvent('Factory plan child cannot run while planning is disabled')
        if planning_enabled:
            if conf.get('intake',{}).get('enabled'):
                live_type=intake.issue_type(issue,child)
                if live_type not in ('development','bug','feature') or event.get('work_type')!=live_type:
                    # Labels were changed after scan or no valid type.
                    # Never execute with stale/missing classification.
                    cur.execute("UPDATE factory_registry.issue_events SET status='acknowledged', acknowledged_at=NOW() WHERE id=%s",(event_id,))
                    return None
                if child:
                    # HTML markers can be pasted by anyone. Trust only
                    # a real GitHub native sub-Issue relationship and a
                    # matching, typed original planning Issue.
                    root=gh.issue(repo,child['parent'])
                    if (intake.issue_type(root)!=live_type or
                        not planner.verify_native_child(gh,repo,issue,child)):
                        board.set_status(event['board_item_id'],'backlog')
                        cur.execute("UPDATE factory_registry.issue_events SET status='acknowledged', acknowledged_at=NOW() WHERE id=%s",(event_id,))
                        return None
            if child and child['kind']=='feature':
                # Feature card groups execution tasks; never execute it.
                cur.execute("UPDATE factory_registry.issue_events SET status='acknowledged' WHERE id=%s",(event_id,))
                return None
        intake_statuses=({conf['kanban']['columns']['development_intake'],
                          conf['kanban']['columns']['bug_intake'],
                          conf['kanban']['columns']['feature_intake']}
                         if conf.get('intake',{}).get('enabled') and
                            conf['intake'].get('auto_plan_on_create',True) else set())
        if status in intake_statuses:
            # A new typed issue automatically starts PLANNING, never development.
            if not planning_enabled or child or status!=conf['kanban']['columns'][event['work_type']+'_intake']:
                cur.execute("UPDATE factory_registry.issue_events SET status='acknowledged',acknowledged_at=NOW() WHERE id=%s",(event_id,))
                return None
            stage='planner'
        elif status==conf['kanban']['columns']['ready']:
            # Every root Issue is planned first. Only generated tasks
            # enter development after their Planning Issue is Done.
            if planning_enabled and child is None:
                stage='planner'
            else:
                stage=('reviewer' if track and track.get('pr_number')
                       and track.get('review_verdict')=='needs_input' else 'developer')
        elif status==conf['kanban']['columns']['in_progress'] and track and track['review_verdict']=='fail':
            stage='developer'
        elif status==conf['kanban']['columns']['review'] and track and track['pr_number']:
            live=read(gh,f'{repo_path(repo)}/pulls/{track["pr_number"]}')
            if live.get('state')=='open':
                track=self._observe_pull(gh,repo,number,track,live,conf['pipeline']['base_branch'])
                if track and track.get('review_verdict')!='policy_blocked' and (live['head']['sha']!=track.get('reviewed_sha') or
                         (track.get('review_verdict')=='fail' and track.get('updated_at')
                          and self.app.iso_dt(approval['version'])>self.app.iso_dt(str(track['updated_at'])))):
                    stage='reviewer'
        if stage in ('developer','reviewer') and track and track.get('pr_number') and status==conf['kanban']['columns']['ready']:
            live=read(gh,f'{repo_path(repo)}/pulls/{track["pr_number"]}')
            if live.get('state')=='closed':
                stage='developer'
                track=None
        if not stage:
            cur.execute("UPDATE factory_registry.issue_events SET status='acknowledged', acknowledged_at=NOW() WHERE id=%s",(event_id,))
            return None
        if child and stage in ('developer','reviewer'):
            problem=self._task_prerequisites(board,repo,child)
            if problem:
                cur.execute('UPDATE factory_registry.issue_events SET claim_error=%s WHERE id=%s',(problem,event_id))
                return None
        cur.execute('''SELECT 1 FROM factory_registry.issue_runs WHERE repository=%s AND issue_number=%s
                    AND status IN ('claimed','running') LIMIT 1''',(repo,number))
        if cur.fetchone():
            return None
        if track and stage=='developer' and track['retry_count']>=conf['pipeline']['max_review_cycles']:
            board.set_status(event['board_item_id'],'failed')
            cur.execute("UPDATE factory_registry.issue_events SET status='acknowledged' WHERE id=%s",(event_id,))
            return None
        # Do not reserve an Issue / move it into development until the
        # chosen login profile has a usable, sufficiently fresh quota.
        provider = (conf['planning'].get('provider', conf['agent']['provider'])
                    if stage == 'planner' else
                    conf['pipeline']['reviewer_provider'] if stage == 'reviewer' else
                    conf['pipeline']['developer_provider'])
        quota_key=(provider,stage)
        if quota_key not in quota:
            quota[quota_key]=lifecycle.quota_ready(provider,stage)
        if not quota[quota_key]:
            return None
        if issue.get('updated_at','')>approval['version']:
            raise InvalidClaimEvent('Issue changed after Kanban approval; approve the new scope')
        event['approved_issue']={key:issue.get(key) for key in ('title','body','html_url','updated_at')}
        event['approved_comments']=[comment for comment in gh.issue_comments(repo,number)
            if (comment.get('author_association') in ('OWNER','MEMBER','COLLABORATOR')
                and max(comment.get('created_at',''),comment.get('updated_at',comment.get('created_at',''))) <= approval['version'])]
        event['task_digest']=hashlib.sha256(json.dumps(
            [event['approved_issue'],event['approved_comments']],sort_keys=True).encode()).hexdigest()
        event['claim_status']=status
        cur.execute('UPDATE factory_registry.issue_events SET payload=%s::jsonb WHERE id=%s',
                    (json.dumps(event),event_id))
        run_id=uuid.uuid4().hex[:24]
        cur.execute('''INSERT INTO factory_registry.issue_runs(id,event_id,repository,issue_number,status,stage)
            VALUES (%s,%s,%s,%s,'claimed',%s) ON CONFLICT DO NOTHING RETURNING id''',
            (run_id,event_id,repo,number,stage))
        if not cur.fetchone():
            return None
        cur.execute("UPDATE factory_registry.issue_events SET status='acknowledged',acknowledged_at=NOW(),claim_error=NULL WHERE id=%s",(event_id,))
        return {'claimed':True,'run_id':run_id,'repository':repo,'issue_number':number,'stage':stage}

    def _task_prerequisites(self,board,repo,child):
        if child['kind']!='task' or self._active_revision(repo,child['parent'])!=child['revision']:
            return 'Task is not in the active plan revision'
        cards=board.all_cards()
        done=board.board['columns']['done']
        parents=[card for card in cards if card['issue']['number']==child['parent']]
        if len(parents)!=1 or parents[0]['status']!=done:
            return f'Planning issue #{child["parent"]} needs one completed Kanban card'
        missing=set(child['depends_on'])
        if not missing:
            return None
        dependencies={}
        for card in cards:
            marker=planner.parse_child(card['issue'])
            if (marker and marker['kind']=='task' and marker['key'] in missing
                    and planner.task_key(marker,None)==planner.task_key(child,None)):
                dependencies.setdefault(marker['key'],[]).append(card)
        blocked=[]
        for key in sorted(missing):
            matches=dependencies.get(key,[])
            if len(matches)!=1 or matches[0]['status']!=done or not self._trusted_child(repo,matches[0]['issue']):
                blocked.append(key)
        if blocked:
            return 'Prerequisites need one trusted completed Kanban card each: '+', '.join(blocked)
        return None

    def read_run(self,run_id):
        base=super().read_run(run_id)
        with self.app.database() as conn,conn.cursor() as cur:
            cur.execute('''SELECT stage,dispatch,publication,created_at,completion_board_target,preserve_workspace,
                dispatch_error,next_dispatch_at,waiting_for_prerequisites,prerequisite_approval
                FROM factory_registry.issue_runs WHERE id=%s''',(run_id,))
            row=cur.fetchone()
        keys=('stage','dispatch','publication','created_at','completion_board_target','preserve_workspace',
              'dispatch_error','next_dispatch_at','waiting_for_prerequisites','prerequisite_approval')
        base.update(zip(keys,row or ('analysis',None,None,None,None,False,None,None,False,None)))
        return base

    def start(self,run_id):
        if not lifecycle.RUN_ID.fullmatch(run_id):
            raise self.app.RegistryError('Invalid run id')
        with self._run_lock(run_id):
            return self._start(run_id)

    def _start(self,run_id):
        run=self.read_run(run_id)
        if run['state']!='claimed':
            if run.get('job_id'):
                return {'run_id':run_id,'status':run['state'],'job_id':run['job_id'],'already_started':True}
            raise self.app.RegistryError('Run cannot be started again')
        try:
            return self._start_claimed(run)
        except PrerequisitesPending as exc:
            next_retry=self._wait_for_prerequisites(run_id,str(exc),exc.approval)
            return {'run_id':run_id,'stage':run['stage'],'status':'blocked',
                    'waiting_for_prerequisites':True,'reason':str(exc),'next_dispatch_at':next_retry}
        except DispatchRejected as exc:
            self._fail_dispatch(run_id,str(exc))
            # The target may be deleted or archived. Recording a terminal run
            # must never depend on a GitHub comment or board mutation.
            if not isinstance(exc,DispatchTargetUnavailable) and run.get('event',{}).get('board_item_id'):
                try:
                    self._post_once(self.client(),run['repository'],run['issue_number'],
                                    f'<!-- factory:dispatch-rejected run={run_id} -->',str(exc))
                except (self.app.RegistryError,RuntimeError) as notice:
                    LOG.warning('Could not report rejected dispatch %s: %s',run_id,type(notice).__name__)
            raise self.app.RegistryError(str(exc)) from exc
        except lifecycle.ManagerHTTPError as exc:
            if exc.status in (400,401,403,409,410,413):
                self._fail_dispatch(run_id,str(exc))
                try:
                    board=self.board(self.client(),run['event'])
                    if self._completion_card(board,run)['status']==run['event']['kanban']['columns'][self._worker_status(run)]:
                        board.set_status(run['event']['board_item_id'],'failed')
                except (self.app.RegistryError,RuntimeError) as notice:
                    LOG.warning('Could not mark failed dispatch %s on board: %s',run_id,type(notice).__name__)
            else:
                self._defer_dispatch(run_id,str(exc))
            raise
        except (self.app.RegistryError,RuntimeError) as exc:
            status=getattr(exc,'status_code',None)
            self._defer_dispatch(run_id,f'GitHub HTTP {status}' if status else str(exc))
            raise

    def _start_claimed(self,run):
        run_id=run['run_id']
        dispatch=run.get('dispatch')
        if dispatch:
            try:
                previous=lifecycle._manager('GET',f'/jobs/{run_id[:20]}')
            except lifecycle.ManagerHTTPError as exc:
                if exc.status!=404:
                    raise
            else:
                if previous['status']!='pending':
                    return self._mark_running(run_id,run['stage'],previous['job_id'])
        _, current=self._configs()
        config=current.get(run['repository'].lower())
        if config is None:
            raise DispatchTargetUnavailable('Repository removed from registry: worker start refused')
        if run['stage'] not in ('developer','reviewer','planner'):
            raise DispatchRejected('Retired runner stage; please queue a new run')
        dispatch=self._dispatch_request(run,config,dispatch)
        run['dispatch']=dispatch
        if run['stage'] in ('developer','reviewer') and dispatch.get('plan_task'):
            board=self.board(self.client(),config)
            problem=self._task_prerequisites(board,run['repository'],dispatch['plan_task'])
            if problem:
                raise PrerequisitesPending(problem)
        response=lifecycle._manager('POST','/jobs',
                                    {key:value for key,value in dispatch.items()
                                     if key not in ('publication_target','publication_branch','publication_base','review_target','board_approval','plan_task','rework_approval','task_snapshot_version')})
        return self._mark_running(run_id,run['stage'],response['job_id'])

    def _fail_dispatch(self,run_id,reason):
        with self.app.database() as conn,conn.cursor() as cur:
            cur.execute("""UPDATE factory_registry.issue_runs SET status='failed',dispatch_error=%s,
                waiting_for_prerequisites=FALSE,next_dispatch_at=NULL,updated_at=NOW()
                WHERE id=%s AND status='claimed'""",(reason[:300],run_id))
        LOG.warning('Dispatch %s failed: %s',run_id,reason)

    def _wait_for_prerequisites(self,run_id,reason,approval):
        with self.app.database() as conn,conn.cursor() as cur:
            cur.execute('''UPDATE factory_registry.issue_runs
                SET waiting_for_prerequisites=TRUE,dispatch_error=%s,updated_at=NOW(),
                    next_dispatch_at=NOW()+INTERVAL '2 minutes',
                    prerequisite_approval=COALESCE(prerequisite_approval,%s::jsonb)
                WHERE id=%s AND status='claimed' RETURNING next_dispatch_at''',
                (reason[:300],json.dumps(approval) if approval is not None else None,run_id))
            next_retry=cur.fetchone()[0]
        LOG.info('Dispatch %s waiting for prerequisites: %s',run_id,reason)
        return next_retry.isoformat()

    def _defer_dispatch(self,run_id,reason):
        with self.app.database() as conn,conn.cursor() as cur:
            cur.execute('''UPDATE factory_registry.issue_runs
                SET dispatch_attempts=LEAST(dispatch_attempts+1,7),dispatch_error=%s,updated_at=NOW(),
                    waiting_for_prerequisites=FALSE,
                    status=CASE WHEN dispatch IS NULL AND dispatch_attempts>=7 THEN 'failed' ELSE status END,
                    next_dispatch_at=CASE WHEN dispatch IS NULL AND dispatch_attempts>=7 THEN NULL
                       ELSE NOW()+make_interval(secs=>LEAST(3600,90*(1 << dispatch_attempts))) END
                WHERE id=%s AND status='claimed' RETURNING status''',(reason[:300],run_id))
            row=cur.fetchone()
        if row:
            LOG.warning('Dispatch %s %s: %s',run_id,'failed' if row[0]=='failed' else 'deferred',reason)

    def _mark_running(self,run_id,stage,job_id):
        with self.app.database() as conn,conn.cursor() as cur:
            cur.execute("""UPDATE factory_registry.issue_runs SET status='running',job_id=%s,updated_at=NOW(),
                dispatch_error=NULL,dispatch_attempts=0,next_dispatch_at=NULL,waiting_for_prerequisites=FALSE,
                prerequisite_approval=NULL WHERE id=%s""",(job_id,run_id))
        return {'run_id':run_id,'stage':stage,'status':'running','job_id':job_id}

    def _dispatch_request(self,run,config,dispatch):
        run_id=run['run_id']
        event=run['event'];gh=self.client();repo=run['repository'];number=run['issue_number']
        track=self._track(repo,number)
        try:
            live=gh.issue(repo,number)
        except self.app.RegistryError as exc:
            if getattr(exc,'status_code',None) in (404,410):
                raise DispatchTargetUnavailable('Issue no longer exists or is inaccessible') from exc
            raise
        if live.get('state')!='open' or not config['agent']['auto_execute']:
            raise DispatchRejected('Issue is closed or automation is disabled')
        if self.app.ignored_issue(live,config):
            raise self.app.RegistryError('Issue currently has a configured ignored label')
        try:
            child=self._classify_plan_child(repo,live,event)
        except InvalidClaimEvent as exc:
            raise DispatchRejected(str(exc)) from exc
        if child and not planner.verify_native_child(gh,repo,live,child):
            raise DispatchRejected('Issue is not linked to its Factory plan')
        if child and not config.get('planning',{}).get('enabled'):
            raise DispatchRejected('Factory plan child cannot run while planning is disabled')
        if config.get('intake',{}).get('enabled') and intake.issue_type(live,child)!=event.get('work_type'):
            raise DispatchRejected('Issue type changed before worker start')
        board=self.board(gh,event)
        expected=self._worker_status(run)
        try:
            initial=self._job_card(board,run)
        except lifecycle.ProjectItemUnavailable as exc:
            raise DispatchTargetUnavailable(str(exc)) from exc
        current_status=initial['status']
        if not dispatch and event.get('status_approval')!=self._board_approval(initial):
            raise DispatchRejected('Status approval revision changed before worker start')
        prior_approval=run.get('prerequisite_approval')
        if not dispatch and ((prior_approval is not None and self._board_approval(initial)!=prior_approval)
                or (run.get('waiting_for_prerequisites') and prior_approval is None
                    and current_status!=event.get('claim_status'))):
            raise DispatchRejected('Kanban approval changed while waiting for prerequisites')
        dispatch_approval=dispatch.get('board_approval') if dispatch else None
        if dispatch_approval is not None and dispatch_approval!=self._board_approval(initial):
            raise DispatchRejected('Kanban approval changed before starting worker')
        move_card=current_status!=event['kanban']['columns'][expected]
        if move_card and (not current_status or current_status!=event.get('claim_status')):
            raise DispatchRejected('Kanban Status changed before worker start')
        if child:
            problem=self._task_prerequisites(board,repo,child)
            if problem:
                raise PrerequisitesPending(problem,approval=self._board_approval(initial) if not dispatch else None)
        if dispatch:
            if run['stage']=='developer' and dispatch.get('task_snapshot_version') != 2:
                raise DispatchRejected('Legacy developer dispatch lacks a trusted task revision; queue a fresh approval')
            if child:
                dispatch['plan_task']=child
            target=dispatch.get('publication_target') or dispatch.get('review_target')
            if dispatch.get('publication_base',config['pipeline']['base_branch'])!=config['pipeline']['base_branch']:
                raise DispatchRejected('Configured base branch changed. Queue a fresh run.')
            if target:
                target_number=target.get('pr_number') or target.get('number')
                pull=read(gh,f'{repo_path(repo)}/pulls/{target_number}')
                if pull.get('state')!='open' or pull['base']['ref']!=config['pipeline']['base_branch']:
                    raise DispatchRejected('Pull request closed or retargeted. Restore its approved base or queue a fresh run.')
            if run['stage']=='developer' and target and (dispatch.get('rework_approval') or
                    (track and track.get('review_verdict')=='fail')):
                if not track or track.get('review_verdict') != 'fail':
                    raise DispatchRejected('Rework review is no longer current')
                _, approval = self._approved_rework(gh, repo, track, pull, dispatch.get('commit'), child)
                if dispatch.get('rework_approval') != approval:
                    raise DispatchRejected('Rework approval changed or legacy dispatch lacks canonical findings')
            if dispatch_approval is not None:
                return dispatch
            return self._record_dispatch(board,run,dispatch,initial,expected,move_card)
        task=''
        commit=None
        review_base=None
        review_target=None
        publication_target=None
        publication_branch=None
        rework_approval=None
        settings=config['pipeline'];stage=run['stage']
        provider=(event.get('planning',{}).get('provider',event['agent']['provider']) if stage=='planner' else
                  (settings['reviewer_provider'] if stage=='reviewer' else settings['developer_provider']))
        if stage=='planner':
            if event.get('work_type')=='development':
                task+='\n\nENTWICKLUNG: plan development or changes to ongoing work, with constraints and dependencies. '
                task+='Ensure changes to existing implementation are included as independent tasks and regression checks. '
            elif event.get('work_type')=='bug':
                task+='\n\nBUG REPORT: plan diagnosis, regression tests, targeted fix, verification steps. '
                task+='Treat plan.features as logical FIX AREAS, not new product features. '
            elif event.get('work_type')=='feature':
                task+='\n\nFEATURE REQUEST: plan implementation features, independent tasks, tests and acceptance criteria. '
            task+='\n\nPLANNING PHASE: no code modifications, no direct GitHub Issue creation. '
            task+='Return a structured plan with features, tasks, acceptance criteria and dependency keys. '
            task+='The Factory validates the plan and creates the Issues after this worker has finished.'
        if stage=='reviewer':
            if not track or not track.get('pr_number'):
                raise DispatchRejected('Review requires an open pull request')
            pr=read(gh,f'{repo_path(repo)}/pulls/{track["pr_number"]}')
            if pr.get('state')!='open':
                raise DispatchRejected('Pull request not open')
            if pr['base']['ref']!=track['base_branch'] or track['base_branch']!=config['pipeline']['base_branch']:
                raise DispatchRejected(f'PR base policy blocked. Restore the approved base branch ({config["pipeline"]["base_branch"]}).')
            commit=pr['head']['sha']
            review_base=self._pull_basis(gh,repo,pr)
            review_target={'number':track['pr_number'],'base':pr['base']['ref']}
            task+='\n\nINDEPENDENT REVIEW. Evaluate code changes, test quality and behavior of '
            task+=f'PR #{track["pr_number"]}, HEAD {pr["head"]["sha"]}, base {track["base_branch"]}. '
            task+='Return review=pass ONLY if code and tests appear correct. Return review=fail with findings otherwise.'
            task+=f' Review merge base {review_base}. '
            if provider=='claude':
                task+='The complete pinned textual diff is supplied as review input.'
            else:
                task+='The full diff for these exact commits is at /workspace/review.diff.'
        elif stage=='developer':
            endpoint=repo_path(repo)
            if track and track.get('pr_number'):
                pr=read(gh,f'{endpoint}/pulls/{track["pr_number"]}')
                if pr.get('state')=='open':
                    if pr['base']['ref']!=track['base_branch'] or track['base_branch']!=config['pipeline']['base_branch']:
                        raise DispatchRejected(f'PR base policy blocked. Restore the approved base branch ({config["pipeline"]["base_branch"]}).')
                    publication_target={key:track[key] for key in ('branch','base_branch','pr_number')}
            branch=publication_target['branch'] if publication_target else settings['base_branch']
            if not publication_target:
                standard=f'factory/issue-{number}'
                occupied=branch_head(gh,endpoint,standard,missing_ok=True) is not None
                publication_branch=f'{standard}-{run_id}' if occupied or track else standard
            commit=branch_head(gh,endpoint,branch)
            task+=f'\n\nImplement using the pinned checkout {commit} on {branch}.'
            if publication_target and track.get('review_verdict')=='fail':
                task+=f'\n\nAUTO-REWORK after failed review, PR #{track["pr_number"]}. '
                findings, rework_approval = self._approved_rework(gh, repo, track, pr, commit, child)
                task += 'Fix only these canonical review findings; the linked GitHub issue is a display copy. '
                task += json.dumps(findings, ensure_ascii=False)
        approved=event.get('approved_issue')
        if approved is None or any(live.get(key)!=approved.get(key) for key in ('title','body','updated_at')):
            raise DispatchRejected('Issue scope changed or legacy approval lacks a task snapshot; queue a fresh approval')
        task=lifecycle.build_task(event,approved,event.get('approved_comments',[]),role_context=task.strip())
        kwargs={'provider':provider,'role':stage,'repository':repo,'task':task,'run_id':run_id,
                'timeout_seconds':int(event['agent'].get('timeout_seconds',900)),'structured_result':True}
        if 'checkout_credential' in config:
            # Only encrypted data is persisted in dispatches and sent to the manager.
            # Retries retain their recorded credential and request fingerprint.
            kwargs['checkout_credential'] = config['checkout_credential']
        if commit:
            kwargs['commit']=commit
        if review_base:
            kwargs.update(review_base=review_base,review_target=review_target)
        if publication_target:
            kwargs['publication_target']=publication_target
        if publication_branch:
            kwargs.update(publication_branch=publication_branch,publication_base=settings['base_branch'])
        if stage=='developer':
            kwargs['task_snapshot_version']=2
        if rework_approval:
            kwargs['rework_approval']=rework_approval
        if child:
            kwargs['plan_task']=child
        return self._record_dispatch(board,run,kwargs,initial,expected,move_card)

    @staticmethod
    def _rework_report(pr, sha, basis, plan_revision, findings, defect_number=None):
        digest = hashlib.sha256(json.dumps(findings, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        return {'pr_number': pr, 'head_sha': sha, 'review_basis': basis,
                'plan_revision': plan_revision or '', 'report_digest': digest,
                'defect_number': defect_number, 'findings': findings}

    def _approved_rework(self, gh, repo, track, pull, commit, plan_task):
        report = track.get('rework_report')
        if not isinstance(report, dict) or not report.get('findings') or not report.get('defect_number'):
            raise DispatchRejected('No canonical rework report; move the issue to Review for a fresh independent review')
        expected = self._rework_report(track['pr_number'], commit, track.get('reviewed_basis'),
                                       (plan_task or {}).get('revision'), report['findings'], report['defect_number'])
        if (report != expected or pull['head']['sha'] != commit or track.get('head_sha') != commit
                or track.get('reviewed_sha') != commit or not SHA.fullmatch(str(commit))
                or self._pull_basis(gh, repo, pull) != report['review_basis']):
            raise DispatchRejected('Rework report no longer matches the approved PR, head or task revision')
        approval = {key: value for key, value in report.items() if key != 'findings'}
        return report['findings'], approval

    def _worker_status(self,run):
        if run['stage']=='reviewer':
            return 'review'
        if run['stage']=='planner' and 'planning' in run['event']['kanban']['columns']:
            return 'planning'
        return 'in_progress'

    def _job_card(self,board,run):
        card=board.current_card(run['event']['board_item_id'])
        issue=card['issue']
        if (issue.get('number')!=run['issue_number'] or
                (issue.get('repository') or {}).get('nameWithOwner','').lower()!=run['repository'].lower()):
            raise lifecycle.ProjectItemUnavailable('Kanban card no longer links to the worker issue')
        return card

    @staticmethod
    def _board_approval(card):
        return {key:card.get(key) for key in ('status','version','field_id','option_id')}

    def _record_dispatch(self,board,run,dispatch,initial,expected,move_card):
        try:
            approval=self._board_approval(self._job_card(board,run))
            if approval!=self._board_approval(initial):
                raise DispatchRejected('Kanban approval changed before starting worker')
            if move_card:
                board.set_status(run['event']['board_item_id'],expected)
                approval=self._board_approval(self._job_card(board,run))
        except lifecycle.ProjectItemUnavailable as exc:
            raise DispatchTargetUnavailable(str(exc)) from exc
        if approval['status']!=run['event']['kanban']['columns'][expected]:
            raise DispatchRejected('Kanban approval changed before starting worker')
        dispatch['board_approval']=approval
        with self.app.database() as conn,conn.cursor() as cur:
            cur.execute('UPDATE factory_registry.issue_runs SET dispatch=%s::jsonb WHERE id=%s',
                        (json.dumps(dispatch),run['run_id']))
        return dispatch

    def _completion_card(self,board,run):
        try:
            live=self._board_approval(self._job_card(board,run))
        except lifecycle.ProjectItemUnavailable as exc:
            raise CompletionPaused(str(exc)) from exc
        columns=run['event']['kanban']['columns']
        target=run.get('completion_board_target')
        if target and live['status']==columns[target]:
            return live
        approval=(run.get('dispatch') or {}).get('board_approval')
        expected=columns[self._worker_status(run)]
        if live['status']!=expected or (approval and approval!=live):
            raise CompletionPaused('Kanban approval changed while the worker was active')
        return live

    def _complete_card(self,board,run,target):
        live=self._completion_card(board,run)
        if live['status']==run['event']['kanban']['columns'][target]:
            return
        if run.get('completion_board_target')!=target:
            with self.app.database() as conn,conn.cursor() as cur:
                cur.execute('UPDATE factory_registry.issue_runs SET completion_board_target=%s WHERE id=%s',
                            (target,run['run_id']))
            run['completion_board_target']=target
        live=self._completion_card(board,run)
        if live['status']!=run['event']['kanban']['columns'][target]:
            board.set_status(run['event']['board_item_id'],target)

    def _post_once(self,gh,repo,number,marker,message):
        if not any(marker in str(c.get('body') or '') and (c.get('user') or {}).get('login','').lower()==gh.identity().lower() for c in gh.issue_comments(repo,number)):
            gh.post_comment(repo,number,(message+'\n\n'+marker)[:6400])

    def _question(self,run,result,gh,board):
        event=run['event'];repo=run['repository'];number=run['issue_number']
        if run.get('stage')=='reviewer':
            tracking=self._track(repo,number)
            if tracking:
                tracking['review_verdict']='needs_input'
                self._save_track(repo,number,tracking)
        marker=f'<!-- factory:question run={run["run_id"]} -->'
        self._post_once(gh,repo,number,marker,
            '### Rückfrage der Code Factory\n\n'+result['question']+
            '\n\nBitte antworte im selben Issue und verschiebe das Ticket danach manuell auf **Bereit**. '
            'Der Worker wurde beendet; ein neuer Lauf wird erst nach deiner Freigabe gestartet.')
        self._complete_card(board,run,'waiting_for_answer')
        return 'needs_input'

    def _defect_once(self,gh,repo,number,pr,sha,findings):
        digest=hashlib.sha256(json.dumps(findings,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        with self.app.database() as conn,conn.cursor() as cur:
            cur.execute('''SELECT defect_number FROM factory_registry.review_defects
                WHERE repository=%s AND issue_number=%s AND head_sha=%s AND report_digest=%s''',
                (repo,number,sha,digest))
            old=cur.fetchone()
            if old:
                return old[0]
        # Crash recovery: a remote Issue may have been created before the
        # local ledger transaction committed. Search stable marker first.
        marker=f'<!-- factory:review-defect parent={number} sha={sha} digest={digest} -->'
        child=None
        for candidate in gh.issues(repo,required_labels=['factory:review-defect']):
            if (marker in (candidate.get('body') or '') and
                    (candidate.get('user') or {}).get('login','').lower()==gh.identity().lower()):
                child=candidate['number'];break
        if child is None:
            child=create_review_defect(gh,repo,number,pr,sha,findings,digest=digest)
        with self.app.database() as conn,conn.cursor() as cur:
            cur.execute('''INSERT INTO factory_registry.review_defects
                (repository,issue_number,head_sha,report_digest,defect_number)
                VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING''',
                (repo,number,sha,digest,child))
        return child

    def status(self,run_id):
        with self.app.database() as conn,conn.cursor() as cur:
            cur.execute("UPDATE factory_registry.issue_runs SET updated_at=NOW() WHERE id=%s AND status='running'",(run_id,))
        try:
            status=super().status(run_id)
            if status['state'] in ('claimed','failed'):
                run=self.read_run(run_id)
                status.update(dispatch_error=run.get('dispatch_error'),next_dispatch_at=run.get('next_dispatch_at'),
                              waiting_for_prerequisites=bool(run.get('waiting_for_prerequisites')))
                if status['waiting_for_prerequisites']:
                    status.update(terminal=False,job_status='blocked')
            return status
        except lifecycle.ManagerHTTPError as exc:
            if exc.status!=404:
                raise
            return {'run_id':run_id,'state':'running','terminal':True,'job_status':'missing'}

    def _ack_workspace(self,run):
        if run.get('dispatch') and run.get('job_id') and not run.get('preserve_workspace'):
            lifecycle._manager('POST',f'/jobs/{run["job_id"]}/acknowledge',{})
            with self.app.database() as conn,conn.cursor() as cur:
                cur.execute('UPDATE factory_registry.issue_runs SET workspace_acknowledged=TRUE WHERE id=%s',
                            (run['run_id'],))

    def finish(self,run_id):
        if not lifecycle.RUN_ID.fullmatch(run_id):
            raise self.app.RegistryError('Invalid run id')
        with self._run_lock(run_id):
            return self._finish(run_id)

    def _finish(self,run_id):
        run=self.read_run(run_id)
        if run['stage'] not in ('developer','reviewer','planner'):
            return super().finish(run_id)
        if run['state']!='running':
            if run['state'] in ('completed','failed'):
                self._ack_workspace(run)
            return {'run_id':run_id,'already_finished':True,'state':run['state']}
        try:
            info=lifecycle._manager('GET',f'/jobs/{run["job_id"]}')
        except lifecycle.ManagerHTTPError as exc:
            if exc.status!=404:
                raise
            info={'status':'missing'}
        if info['status'] in ('running','pending'):
            raise self.app.RegistryError('Worker still running')
        gh=self.client();event=run['event'];repo=run['repository'];number=run['issue_number']
        board=self.board(gh,event);result=info.get('result') or {}
        track=self._track(repo,number)
        success=info['status']=='succeeded' and result.get('status') in ('ok','needs_input')
        newstate='failed';outcome='failed'
        try:
            self._completion_card(board,run)
            try:
                live_issue=gh.issue(repo,number)
            except self.app.RegistryError as exc:
                if getattr(exc,'status_code',None) in (404,410):
                    raise CompletionPaused('Issue no longer exists or is inaccessible') from exc
                raise
            if self.app.ignored_issue(live_issue,event) or (
                    live_issue.get('state')!='open' and run.get('completion_board_target')!='done'):
                raise CompletionPaused('Issue is closed or has a configured hold label')
            try:
                child=self._classify_plan_child(repo,live_issue,event)
            except InvalidClaimEvent as exc:
                raise CompletionPaused(str(exc)) from exc
            if success and child and run['stage'] in ('developer','reviewer'):
                problem=self._task_prerequisites(board,repo,child)
                if problem:
                    raise CompletionPaused(problem)
            if success and run['stage']=='reviewer':
                dispatch=run.get('dispatch') or {}
                target=dispatch.get('review_target') or {}
                if not track or target.get('number')!=track.get('pr_number'):
                    return self._complete_run(run,'completed','review_stale',result)
                live_pr=read(gh,f'{repo_path(repo)}/pulls/{track["pr_number"]}')
                if live_pr['state']!='open':
                    return self._complete_run(run,'completed','review_stale',result)
                sha=live_pr['head']['sha']
                blocked=live_pr['base']['ref']!=target['base']
                if blocked or sha!=dispatch.get('commit') or self._pull_basis(gh,repo,live_pr)!=dispatch.get('review_base'):
                    self._review_track(repo,number,track,sha,policy_blocked=blocked,force=True)
                    return self._complete_run(run,'completed','review_stale',result)
                track=self._review_track(repo,number,track,sha)
            if success and result['status']=='needs_input' and str(result.get('question') or '').strip():
                outcome=self._question(run,result,gh,board)
                newstate='completed'
            elif success and result['status']=='ok' and run['stage']=='planner':
                plan=planner.validate_plan(result.get('plan'))
                task_count=sum(len(f['tasks']) for f in plan['features'])
                if task_count>event.get('planning',{}).get('max_tasks',40):
                    raise self.app.RegistryError('Planner returned too many tasks for registry configuration')
                posted=planner.publish_plan(gh,repo,number,plan,board,work_type=event.get('work_type'),
                    record_child=lambda issue: self._record_child(repo,issue), revision=run_id)
                # Publish all feature/task Issues before declaring planning Done.
                marker=f'<!-- factory:plan-complete issue={number} revision={run_id} -->'
                summaries=[f'### Planung abgeschlossen\n\n{result.get("summary", "Plan erstellt")}\n',
                           '\n**Features:**']
                summaries += [f'- #{n} `{k}`' for k,n in posted['features'].items()]
                summaries += ['\n**Arbeitsschritte:**']
                summaries += [f'- #{n} `{k}`' for k,n in posted['tasks'].items()]
                self._post_once(gh,repo,number,marker,'\n'.join(summaries)[:5900])
                self._completion_card(board,run)
                self._activate_plan(repo,number,run_id,posted['feature_tasks'])
                self._complete_card(board,run,'done')
                # Keep original Planning Issue history in GitHub, but close it
                # only after all sub-Issues are created and recorded.
                if gh.issue(repo,number).get('state')=='open':
                    gh.request('PATCH',f'{repo_path(repo)}/issues/{number}',
                               {'state':'closed','state_reason':'completed'})
                newstate='completed';outcome='plan_completed'
            elif success and result['status']=='ok' and run['stage']=='developer':
                dispatch=run.get('dispatch') or {}
                parent=dispatch.get('commit')
                if not parent:
                    raise PublicationConflict('No pinned checkout was recorded; a fresh worker is required')

                def record_intent(publication):
                    with self.app.database() as conn,conn.cursor() as cur:
                        cur.execute('UPDATE factory_registry.issue_runs SET publication=%s::jsonb WHERE id=%s',
                                    (json.dumps(publication),run_id))

                settings={**event['pipeline'],'base_branch':dispatch.get('publication_base',event['pipeline']['base_branch'])}
                pr=publish_changes(gh,repo,number,run['job_id'],settings,
                    parent=parent,existing_pr=dispatch.get('publication_target'),
                    publication=run.get('publication'),record_intent=record_intent,
                    commit_date=run['created_at'].isoformat(),branch=dispatch.get('publication_branch'))
                updated={'branch':pr['branch'],'base_branch':pr['base'],'pr_number':pr['number'],
                         'head_sha':pr['head_sha'],'reviewed_sha':None,'review_verdict':None,
                         'retry_count':track['retry_count'] if track and pr['number']==track['pr_number'] else 0}
                self._save_track(repo,number,updated)
                marker=f'<!-- factory:pull-request issue={number} pr={pr["number"]} sha={pr["head_sha"]} -->'
                self._post_once(gh,repo,number,marker,f'### Automatischer Pull Request #{pr["number"]}\n\n'
                                f'Branch `{pr["branch"]}`, {pr["changes"]} Dateiaenderungen. '
                                'Der naechste frische Worker prueft den aktuellen PR unabhaengig.')
                self._complete_card(board,run,'review')
                newstate='completed';outcome='review'
            elif success and result['status']=='ok' and run['stage']=='reviewer':
                verdict=result.get('review')
                if verdict not in ('pass','fail'):
                    raise self.app.RegistryError('Reviewer did not provide structured verdict; failing closed')
                previous_verdict=track.get('review_verdict')
                previous_review_sha=track.get('reviewed_sha')
                track.update(reviewed_sha=sha,review_verdict=verdict,reviewed_basis=dispatch['review_base'])
                if verdict=='pass':
                    track['rework_report']=None
                    self._completion_card(board,run)
                    publish_status(gh,repo,sha,'success','Independent Factory AI review passed')
                    try:
                        self._completion_card(board,run)
                    except CompletionPaused:
                        publish_status(gh,repo,sha,'pending','Factory review awaits renewed Kanban approval')
                        raise
                    self._save_track(repo,number,track)
                    newstate='completed';outcome='awaiting_ci'
                else:
                    findings=result.get('findings') or []
                    if not findings:
                        raise self.app.RegistryError('Failed review lacks actionable findings')
                    was_already_failed=(previous_review_sha==sha and previous_verdict=='fail')
                    child=self._defect_once(gh,repo,number,track['pr_number'],sha,findings)
                    track['rework_report']=self._rework_report(track['pr_number'],sha,dispatch['review_base'],
                        (dispatch.get('plan_task') or {}).get('revision'),findings,child)
                    publish_status(gh,repo,sha,'failure',f'Independent review failed: defect #{child}')
                    if not was_already_failed:
                        track['retry_count']+=1
                    self._save_track(repo,number,track)
                    self._post_once(gh,repo,number,f'<!-- factory:review-failed sha={sha} -->',
                                    f'### Review fehlgeschlagen\n\nFehler-Issue #{child} wurde erstellt. '
                                    f'Der naechste frische Developer-Lauf behebt die Befunde im bestehenden PR #{track["pr_number"]}.')
                    if track['retry_count']>=event['pipeline']['max_review_cycles']:
                        self._complete_card(board,run,'failed')
                        outcome='manual_attention'
                    else:
                        self._complete_card(board,run,'in_progress')
                        outcome='rework'
                    newstate='completed'
            else:
                # No automatic code rework for infrastructure failures: a
                # failed login/CLI execution does not prove a source defect.
                # Keep the issue auditable and require a human to put it Ready.
                self._post_once(gh,repo,number,f'<!-- factory:job-error run={run_id} -->',
                    f'### Agent-Fehler ({run["stage"]})\n\nDer Lauf konnte nicht sicher abgeschlossen werden. '
                    f'Bitte Ausfuehrungslogs fuer Job `{run["job_id"]}` pruefen und danach das Issue erneut freigeben.')
                self._complete_card(board,run,'failed')
                outcome='failed'
        except CompletionPaused as exc:
            return self._pause_completion(run,gh,result,exc)
        except PublicationConflict as exc:
            self._post_once(gh,repo,number,f'<!-- factory:publish-conflict run={run_id} -->',
                            f'{exc}. Bitte das Issue für einen neuen Lauf auf Bereit setzen.')
            try:
                self._complete_card(board,run,'failed')
            except CompletionPaused as paused:
                return self._pause_completion(run,gh,result,paused)
            outcome='failed'
        except Exception:
            LOG.exception('Pipeline finish failed for %s/%s, run %s',repo,number,run_id)
            raise
        return self._complete_run(run,newstate,outcome,result)

    def _pause_completion(self,run,gh,result,reason):
        with self.app.database() as conn,conn.cursor() as cur:
            cur.execute('''UPDATE factory_registry.issue_runs SET status='completed',
                preserve_workspace=TRUE,updated_at=NOW() WHERE id=%s''',(run['run_id'],))
        LOG.info('Factory run %s paused at completion: %s',run['run_id'],reason)
        try:
            self._post_once(gh,run['repository'],run['issue_number'],
                            f'<!-- factory:completion-paused run={run["run_id"]} -->',
                            f'Factory-Lauf pausiert. {reason}. Worker-Ausgabe: `{run["job_id"]}`. '
                            'Für eine Fortsetzung das Ticket erneut freigeben.')
        except (self.app.RegistryError,RuntimeError) as exc:
            LOG.warning('Could not post pause for run %s: %s',run['run_id'],type(exc).__name__)
        return {'run_id':run['run_id'],'state':'approval_changed','stage':run['stage'],
                'job_id':run['job_id'],'result':result}

    def _complete_run(self,run,newstate,outcome,result):
        with self.app.database() as conn,conn.cursor() as cur:
            cur.execute("UPDATE factory_registry.issue_runs SET status=%s,updated_at=NOW() WHERE id=%s AND status='running'",
                        (newstate,run['run_id']))
        self._ack_workspace(run)
        return {'run_id':run['run_id'],'state':outcome,'stage':run['stage'],'job_id':run['job_id'],'result':result}

    def merge_ready(self):
        if os.getenv('FACTORY_GITHUB_AUTOMERGE_ENABLED','false').lower()!='true':
            return {'enabled':False,'merged':[],'waiting':[]}
        gh,configs=self._configs()
        merged=[];waiting=[]
        with self.app.database() as conn,conn.cursor() as cur:
            cur.execute("""SELECT repository,issue_number FROM factory_registry.pr_tracking
                WHERE finalized_at IS NULL AND (ci_rework IS NOT NULL OR merge_pending OR merge_sha IS NOT NULL OR
                    (review_verdict='pass' AND reviewed_sha=head_sha))""")
            rows=cur.fetchall()
        for repo,num in rows:
            conf=configs.get(repo.lower())
            if not conf or not conf['pipeline']['auto_merge']:
                continue
            try:
                with self._run_lock(f'merge:{repo.lower()}:{num}'):
                    done,reason=self._merge_one(gh,conf,repo,num)
                if done:
                    merged.append({'repository':repo,'issue':num,'pull_request':done})
                elif reason:
                    waiting.append({'repository':repo,'issue':num,**reason})
            except Exception as exc:
                LOG.exception('Merge gate failed for %s#%s',repo,num)
                waiting.append({'repository':repo,'issue':num,'reason':str(exc)[:220]})
        return {'enabled':True,'merged':merged,'waiting':waiting}

    def _merge_one(self,gh,conf,repo,num):
        with self.app.database() as conn,conn.cursor() as cur:
            cur.execute("""SELECT pr_number,base_branch,head_sha,reviewed_sha,review_verdict,
                                  merge_pending,merge_sha,finalized_at,reviewed_basis,ci_rework
                           FROM factory_registry.pr_tracking WHERE repository=%s AND issue_number=%s""",
                        (repo,num))
            row=cur.fetchone()
        if not row:
            return None,None
        pr_num,base,sha,reviewed,verdict,intent,merge_sha,finalized,reviewed_basis,ci_rework=row
        if finalized or (not ci_rework and not intent and not merge_sha and (verdict!='pass' or sha!=reviewed)):
            return None,None
        board=self.board(gh,conf)
        if ci_rework:
            return None,self._resume_ci_rework(gh,conf,board,repo,num,ci_rework)
        card=next((card for card in board.all_cards() if card['issue']['number']==num),None)
        pull=read(gh,f'{repo_path(repo)}/pulls/{pr_num}')
        if pull['head']['sha']!=sha or pull['base']['ref']!=base:
            if merge_sha:
                raise ValueError('Confirmed merge identity changed')
            if intent:
                self._set_merge(repo,num,sha,pending=False)
            if pull['state']=='open':
                track=self._track(repo,num)
                self._observe_pull(gh,repo,num,track,pull,conf['pipeline']['base_branch'])
            return None,{'reason':'PR changed; restore its approved base if retargeted'}
        if intent and pull.get('merged') and not merge_sha:
            merge_sha=pull.get('merge_commit_sha')
            self._confirm_merge(repo,num,sha,merge_sha)
        if merge_sha:
            return self._finalize_merge(gh,board,card,repo,num,pr_num,sha,merge_sha)
        if pull['state']!='open':
            if intent:
                self._set_merge(repo,num,sha,pending=False)
            return None,{'reason':'PR closed without a confirmed Factory merge'}
        if not card or card['status']!=conf['kanban']['columns']['review']:
            return None,None

        if (base!=conf['pipeline']['base_branch'] or not reviewed_basis
                or self._pull_basis(gh,repo,pull)!=reviewed_basis):
            if intent:
                self._set_merge(repo,num,sha,pending=False)
            self._review_track(repo,num,self._track(repo,num),sha,
                               policy_blocked=base!=conf['pipeline']['base_branch'],force=True)
            return None,{'reason':'PR base policy or merge basis changed; review required'}

        check_result,statuses=checks_state(gh,repo,sha,conf['pipeline']['required_checks'],conf['pipeline'].get('check_sources',{}))
        if check_result=='pending':
            return None,{'reason':'CI pending','checks':statuses}
        if check_result=='failure':
            return None,self._begin_ci_rework(gh,conf,board,card,repo,num,pr_num,pull,reviewed_basis,statuses)
        if pull.get('mergeable') is not True or pull.get('mergeable_state') not in ('clean','unstable'):
            return None,{'reason':'GitHub mergeability pending/blocked'}
        latest=read(gh,f'{repo_path(repo)}/pulls/{pr_num}')
        if (latest['state']!='open' or latest['head']['sha']!=sha or latest['base']['ref']!=base
                or (latest['base']['sha']!=pull['base']['sha'] and self._pull_basis(gh,repo,latest)!=reviewed_basis)):
            return None,{'reason':'Pull request changed during merge checks'}
        issue=gh.issue(repo,num)
        if (issue.get('state')!='open' or self.app.ignored_issue(issue,conf)
                or board.current_status(card['item_id'])!=conf['kanban']['columns']['review']):
            return None,{'reason':'Issue closed, on hold, or no longer approved for merge'}
        if (conf.get('planning',{}).get('enabled') and
                (planner.parse_child(issue) or self._child_record(repo,num)) and not self._trusted_child(repo,issue)):
            return None,{'reason':'Plan revision no longer active'}
        protection=read(gh,f'{repo_path(repo)}/branches/{quote(base,safe="")}/protection')
        required=protection.get('required_status_checks') or {}
        if not protection.get('enforce_admins',{}).get('enabled') or not required.get('strict'):
            return None,{'reason':'Auto-merge requires enforced strict branch protection'}
        bound={(entry.get('context'),entry.get('app_id')) for entry in required.get('checks',[])}
        sources=conf['pipeline'].get('check_sources',{})
        if any(sources.get(name,{}).get('kind')!='app' or
               (name,sources[name]['id']) not in bound for name in conf['pipeline']['required_checks']):
            return None,{'reason':'Required check sources are not enforced by branch protection'}
        if not self._set_merge(repo,num,sha,pending=True,pr_number=pr_num,basis=reviewed_basis):
            return None,{'reason':'Review changed before merge'}
        response=gh.request('PUT',f'{repo_path(repo)}/pulls/{pr_num}/merge',{
            'commit_title':f'Factory #{num}: {pull["title"][:140]}','sha':sha,'merge_method':'squash'})
        if not response.get('merged'):
            raise RuntimeError('GitHub merge was not confirmed')
        merge_sha=response.get('sha')
        self._confirm_merge(repo,num,sha,merge_sha)
        return self._finalize_merge(gh,board,card,repo,num,pr_num,sha,merge_sha)

    def _begin_ci_rework(self,gh,conf,board,card,repo,num,pr_number,pull,basis,statuses):
        issue=gh.issue(repo,num)
        try:
            current=board.current_card(card['item_id'])
        except lifecycle.ProjectItemUnavailable:
            return {'reason':'Kanban card unavailable'}
        if (issue.get('state')!='open' or self.app.ignored_issue(issue,conf)
                or current['status']!=conf['kanban']['columns']['review']):
            return {'reason':'Issue closed, on hold, or no longer approved for merge'}
        track=self._track(repo,num)
        sha=pull['head']['sha']
        if (not track or track['pr_number']!=pr_number or track['head_sha']!=sha or track['review_verdict']!='pass'
                or track['reviewed_sha']!=sha or track.get('reviewed_basis')!=basis):
            return {'reason':'Review changed during CI checks'}
        if pull['base']['ref']!=track['base_branch']:
            return {'reason':'PR base changed during CI checks'}
        retries=track['retry_count']+1
        target='failed' if retries>=conf['pipeline']['max_review_cycles'] else 'in_progress'
        rework={
            'pr':track['pr_number'],'sha':sha,'base':track['base_branch'],'basis':basis,
            'plan_revision':(planner.parse_child(issue) or {}).get('revision',''),
            'generation':track['review_generation'],'retry_count':retries,
            'item_id':card['item_id'],'approval':self._board_approval(current),
            'target':target,'target_status':conf['kanban']['columns'][target],
            'findings':[{'title':'GitHub CI check failed','detail':f'{name}: {state}','path':''}
                        for name,state in sorted(statuses.items()) if state in ('failure','error')],
        }
        with self.app.database() as conn,conn.cursor() as cur:
            cur.execute('''UPDATE factory_registry.pr_tracking
                SET ci_rework=%s::jsonb,review_verdict='fail',retry_count=%s,rework_report=%s::jsonb,merge_pending=FALSE,updated_at=NOW()
                WHERE repository=%s AND issue_number=%s AND pr_number=%s AND head_sha=%s AND reviewed_sha=%s
                  AND review_generation=%s AND reviewed_basis=%s AND retry_count=%s
                  AND review_verdict='pass' AND ci_rework IS NULL AND merge_sha IS NULL''',
                (json.dumps(rework),retries,json.dumps(self._rework_report(rework['pr'],sha,basis,rework['plan_revision'],rework['findings'])),
                 repo,num,rework['pr'],sha,sha,rework['generation'],basis,retries-1))
            if cur.rowcount!=1:
                return {'reason':'Review changed during CI checks'}
        return self._resume_ci_rework(gh,conf,board,repo,num,rework)

    def _update_ci_rework(self,repo,num,rework,*,clear=False):
        with self.app.database() as conn,conn.cursor() as cur:
            cur.execute('''UPDATE factory_registry.pr_tracking SET ci_rework=%s::jsonb,rework_report=COALESCE(%s::jsonb,rework_report),updated_at=NOW()
                WHERE repository=%s AND issue_number=%s AND pr_number=%s AND head_sha=%s
                  AND review_generation=%s AND ci_rework IS NOT NULL''',
                (None if clear else json.dumps(rework),
                 json.dumps(self._rework_report(rework['pr'],rework['sha'],rework['basis'],
                    rework.get('plan_revision'),rework['findings'],rework['defect_number']))
                    if not clear and rework.get('defect_number') else None,
                 repo,num,rework['pr'],rework['sha'],rework['generation']))
            return cur.rowcount==1

    def _ci_rework_card(self,gh,conf,board,repo,num,rework):
        pull=read(gh,f'{repo_path(repo)}/pulls/{rework["pr"]}')
        if (pull['state']!='open' or pull['head']['sha']!=rework['sha']
                or pull['base']['ref']!=rework['base'] or pull['base']['ref']!=conf['pipeline']['base_branch']
                or self._pull_basis(gh,repo,pull)!=rework['basis']):
            return None
        try:
            issue=gh.issue(repo,num)
            card=board.current_card(rework['item_id'])
        except lifecycle.ProjectItemUnavailable:
            return None
        except self.app.RegistryError as exc:
            if getattr(exc,'status_code',None)==404:
                return None
            raise
        reference=card['issue']
        if (issue.get('state')!='open' or self.app.ignored_issue(issue,conf)
                or reference.get('number')!=num
                or (reference.get('repository') or {}).get('nameWithOwner','').lower()!=repo.lower()
                or conf['kanban']['columns'].get(rework['target'])!=rework['target_status']):
            return None
        approval=self._board_approval(card)
        if approval==rework['approval'] or (rework.get('reported') and card['status']==rework['target_status']):
            return card
        return None

    def _resume_ci_rework(self,gh,conf,board,repo,num,rework):
        card=self._ci_rework_card(gh,conf,board,repo,num,rework)
        if not card:
            self._update_ci_rework(repo,num,rework,clear=True)
            LOG.info('CI rework paused for %s#%s at %s',repo,num,rework['sha'])
            return {'reason':'CI rework paused: PR or Kanban approval changed'}
        if not rework.get('reported'):
            sha=rework['sha']
            child=self._defect_once(gh,repo,num,rework['pr'],sha,rework['findings'])
            publish_status(gh,repo,sha,'failure',f'CI failed: defect #{child}')
            self._post_once(gh,repo,num,f'<!-- factory:ci-failed sha={sha} -->',
                            f'### CI fehlgeschlagen\n\nFehler-Issue #{child}. Zurueck zur automatischen Entwicklung.')
            rework={**rework,'reported':True,'defect_number':child}
            if not self._update_ci_rework(repo,num,rework):
                return {'reason':'CI rework superseded'}
            card=self._ci_rework_card(gh,conf,board,repo,num,rework)
            if not card:
                self._update_ci_rework(repo,num,rework,clear=True)
                LOG.info('CI rework paused before board update for %s#%s',repo,num)
                return {'reason':'CI rework paused: PR or Kanban approval changed'}
        if card['status']!=rework['target_status']:
            board.set_status(rework['item_id'],rework['target'])
        self._update_ci_rework(repo,num,rework,clear=True)
        return {'reason':'CI failed; defect created'}

    def _finalize_merge(self,gh,board,card,repo,num,pr_num,sha,merge_sha):
        self._finish_merge(gh,board,card,repo,num,pr_num,sha)
        with self.app.database() as conn,conn.cursor() as cur:
            cur.execute("""UPDATE factory_registry.pr_tracking SET finalized_at=NOW()
                WHERE repository=%s AND issue_number=%s AND merge_sha=%s""",(repo,num,merge_sha))
        return pr_num,None

    def _set_merge(self,repo,num,sha,*,pending,pr_number=None,basis=None):
        with self.app.database() as conn,conn.cursor() as cur:
            cur.execute("""UPDATE factory_registry.pr_tracking SET merge_pending=%s
                WHERE repository=%s AND issue_number=%s AND head_sha=%s AND merge_sha IS NULL
                  AND (NOT %s OR (pr_number=%s AND reviewed_basis=%s AND review_verdict='pass' AND reviewed_sha=head_sha))""",
                (pending,repo,num,sha,pending,pr_number,basis))
            return cur.rowcount==1

    def _confirm_merge(self,repo,num,sha,merge_sha):
        if not SHA.fullmatch(str(merge_sha)):
            raise ValueError('GitHub did not provide a valid merge commit')
        with self.app.database() as conn,conn.cursor() as cur:
            cur.execute("""UPDATE factory_registry.pr_tracking SET merge_sha=%s,merge_pending=FALSE
                WHERE repository=%s AND issue_number=%s AND head_sha=%s AND merge_pending
                RETURNING merge_sha""",(merge_sha,repo,num,sha))
            if not cur.fetchone():
                raise RuntimeError('Merge intent changed before confirmation')

    def _finish_merge(self,gh,board,card,repo,num,pr_num,sha):
        if card and card['status']!=board.board['columns']['done']:
            board.set_status(card['item_id'],'done')
        current=gh.issue(repo,num)
        if current.get('state')=='open':
            gh.request('PATCH',f'{repo_path(repo)}/issues/{num}',{'state':'closed','state_reason':'completed'})
        self._post_once(gh,repo,num,f'<!-- factory:merged sha={sha} -->',
                        f'### Automatisch gemergt\n\nPR #{pr_num} erfolgreich per Squash gemergt.')
        with self.app.database() as conn,conn.cursor() as cur:
            cur.execute("""SELECT DISTINCT defect_number FROM factory_registry.review_defects
                WHERE repository=%s AND issue_number=%s""",(repo,num))
            child_numbers=[row[0] for row in cur.fetchall()]
        cards={entry['issue']['number']:entry for entry in board.all_cards()} if child_numbers else {}
        for child in child_numbers:
            if gh.issue(repo,child).get('state')=='open':
                self._post_once(gh,repo,child,f'<!-- factory:defect-resolved pr={pr_num} sha={sha} -->',
                                f'Behoben durch PR #{pr_num} fuer Issue #{num}.')
                gh.request('PATCH',f'{repo_path(repo)}/issues/{child}',{'state':'closed','state_reason':'completed'})
            child_card=cards.get(child)
            if child_card and child_card['status']!=board.board['columns']['done']:
                board.set_status(child_card['item_id'],'done')

    def pipeline_status(self):
        with self.app.database() as conn,conn.cursor() as cur:
            cur.execute('''SELECT count(*) FILTER (WHERE review_verdict='pass'), count(*) FILTER (WHERE review_verdict='fail')
                           FROM factory_registry.pr_tracking''')
            row=cur.fetchone()
        return {'approved':row[0] or 0,'needs_rework':row[1] or 0,
                'automated_merging_enabled':os.getenv('FACTORY_GITHUB_AUTOMERGE_ENABLED','false').lower()=='true'}
