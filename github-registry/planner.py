"""Planning-Issue lifecycle: turn one plan result into feature/task Issues.

Human-facing questions always stay inside the original Issue. Only a finished
planning result creates implementation Issues. Work is released after the parent
Planning Issue is marked Done, with dependency-based incremental dispatch.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re

MARKER = re.compile(r'<!-- factory:plan-parent=(\d+) kind=(feature|task) key=([a-z0-9-]{1,50})(?: deps=([a-z0-9,-]*))?(?: source=(development|bug|feature))? -->')
REVISION = re.compile(r'\A<!-- factory:plan-revision=([0-9a-f]{24}) -->\n')
LOG = logging.getLogger('factory.github-planner')
MAX_FEATURES = 12
MAX_TASKS = 40
MAX_PER_FEATURE = 12
KEY = re.compile(r'^[a-z][a-z0-9-]{1,49}$')


def parse_child(issue):
    """Return original Planning Issue and child marker from GitHub Issue body."""
    body = str(issue.get('body') or '')
    matches = list(MARKER.finditer(body))
    revision = REVISION.match(body)
    if not matches:
        return None
    parent,kind,key,deps,source_type=matches[-1].groups()
    return {'parent':int(parent),'kind':kind,'key':key, 'source_type':source_type,
            'depends_on':[x for x in (deps or '').split(',') if x],
            'revision':revision.group(1) if revision else None}


def _text(text, field, minimum, maximum):
    if not isinstance(text,str) or not minimum<=len(text.strip())<=maximum:
        raise ValueError(f'Invalid planning {field} (length {minimum}..{maximum})')
    return text.strip()


def validate_plan(value):
    if not isinstance(value,dict) or set(value)!={'features'}:
        raise ValueError('Plan must contain exactly features')
    features=value['features']
    if not isinstance(features,list) or not 1<=len(features)<=MAX_FEATURES:
        raise ValueError(f'Plan must contain 1..{MAX_FEATURES} features')
    keys=set();feature_keys=set();task_count=0
    cleaned=[]
    for feat in features:
        if not isinstance(feat,dict) or set(feat)!={'key','title','description','tasks'}:
            raise ValueError('Invalid feature fields')
        fkey=feat['key']
        if not isinstance(fkey,str) or not KEY.fullmatch(fkey) or fkey in feature_keys:
            raise ValueError('Invalid or repeated feature key')
        feature_keys.add(fkey)
        tasks=feat['tasks']
        if not isinstance(tasks,list) or not 1<=len(tasks)<=MAX_PER_FEATURE:
            raise ValueError('Feature must contain 1..12 tasks')
        prepared=[]
        for t in tasks:
            if (not isinstance(t,dict) or
                set(t)!={'key','title','description','acceptance_criteria','depends_on'}):
                raise ValueError('Invalid task fields')
            key=t['key']
            if not isinstance(key,str) or not KEY.fullmatch(key) or key in keys:
                raise ValueError('Invalid or repeated task key')
            keys.add(key)
            criteria=t['acceptance_criteria']
            depends=t['depends_on']
            if (not isinstance(criteria,list) or not 1<=len(criteria)<=8 or
                any(not isinstance(x,str) or not 8<=len(x.strip())<=220 for x in criteria)):
                raise ValueError('Task needs 1..8 concrete acceptance criteria')
            if (not isinstance(depends,list) or len(depends)>12 or
                any(not isinstance(x,str) or not KEY.fullmatch(x) for x in depends) or len(set(depends))!=len(depends)):
                raise ValueError('Invalid task dependencies')
            prepared.append({'key':key,'title':_text(t['title'],'task title',5,150),
                'description':_text(t['description'],'task description',15,1400),
                'acceptance_criteria':[x.strip() for x in criteria],
                'depends_on':depends})
            task_count+=1
        cleaned.append({'key':fkey,'title':_text(feat['title'],'feature title',5,150),
                        'description':_text(feat['description'],'feature description',15,1400),
                        'tasks':prepared})
    if task_count>MAX_TASKS:
        raise ValueError(f'Maximum {MAX_TASKS} tasks per plan')
    # Dependency keys must exist. Reject cycles, including self dependencies.
    deps={t['key']:t['depends_on'] for f in cleaned for t in f['tasks']}
    for key, requirements in deps.items():
        if any(x not in deps for x in requirements):
            raise ValueError(f'Unknown task dependency in {key}')
    visiting=set();done=set()
    def visit(k):
        if k in visiting:
            raise ValueError('Circular task dependencies are not allowed')
        if k in done:
            return
        visiting.add(k)
        for prior in deps[k]:visit(prior)
        visiting.remove(k);done.add(k)
    for k in deps:visit(k)
    return {'features':cleaned}


def _all_repo_issues(gh, repo):
    from urllib.parse import quote
    owner,name=repo.split('/')
    endpoint=f'repos/{quote(owner)}/{quote(name)}/issues'
    for issue in gh.pages(endpoint,query={'state':'all','per_page':100}):
        if not issue.get('pull_request'):
            yield issue


def content_hash(issue):
    return hashlib.sha256(json.dumps([issue['title'],issue['body']],ensure_ascii=False).encode()).hexdigest()


def _body_for(parent,kind,key,feature,details,dep_keys=(),source_type=None):
    deps=','.join(dep_keys)
    source=f' source={source_type}' if source_type in ('development','bug','feature') else ''
    marker=f'<!-- factory:plan-parent={parent} kind={kind} key={key} deps={deps}{source} -->'
    parts=[f'Erstellt aus Planungs-Issue #{parent}.',
           f'{"Fixbereich" if source_type=="bug" else "Entwicklungsbereich" if source_type=="development" else "Feature"}: {feature}',
           '',details['description']]
    if kind=='task':
        parts+=['','### Akzeptanzkriterien']+[f'- [ ] {c}' for c in details['acceptance_criteria']]
        if dep_keys:
            parts+=['','### Voraussetzungen (Task-Schluessel)']+[f'- `{key}`' for key in dep_keys]
    parts+=['',marker]
    return '\n'.join(parts)


def _link_child(gh, endpoint, parent_number, child):
    # GitHub-native parent -> sub-issue relationship; safe on retries.
    # The same markdown marker independently records lineage in issue bodies.
    path=f'{endpoint}/{parent_number}/sub_issues'
    if not isinstance(child.get('id'),int):
        raise RuntimeError('GitHub Issue REST response missing numeric id for sub-issue link')
    for existing in gh.pages(path,query={'per_page':100}):
        if existing.get('id')==child['id']:
            return False
    linked=gh.request('POST',path,{'sub_issue_id':child['id']})
    if not linked or linked.get('id')!=child['id']:
        raise RuntimeError('Failed to link GitHub sub-issue')
    return True


def publish_plan(gh, repo, parent, plan, board, *, work_type=None, record_child=None, revision=None):
    """Idempotently publish feature and task Issues in GitHub; preserve existing."""
    from urllib.parse import quote
    plan=validate_plan(plan)
    if work_type not in (None,'development','bug','feature'):
        raise ValueError('Invalid planning issue type')
    child_labels=([f'factory:{work_type}','factory:planned'] if work_type else [])
    endpoint='repos/'+'/'.join(quote(x,safe='') for x in repo.split('/'))+'/issues'
    existing=list(_all_repo_issues(gh,repo))
    identity=gh.identity().lower()
    if not identity:
        raise RuntimeError('Missing GitHub publisher identity')
    feature_numbers={};task_numbers={};new_numbers=[];feature_tasks={}

    def get_or_create(title, body):
        if revision:
            body=f'<!-- factory:plan-revision={revision} -->\n'+body
        matching=[issue for issue in existing
                  if (issue.get('user') or {}).get('login','').lower()==identity
                  and issue.get('title')==title and issue.get('body')==body]
        if len(matching)>1:
            raise RuntimeError('Multiple matching Factory plan children')
        if matching:
            child=matching[0]
        else:
            child=gh.request('POST',endpoint,{'title':title,'body':body,
                **({'labels':child_labels} if child_labels else {})})
            new_numbers.append(child['number'])
        if record_child:
            record_child(child)
        return child

    feature_label={'bug':'Fixbereich','development':'Entwicklungsbereich'}.get(work_type,'Feature')
    task_label={'bug':'Fix','development':'Entwicklung'}.get(work_type,'Task')
    for feature in plan['features']:
        found=get_or_create(f'[{feature_label}] {feature["title"]}',
            _body_for(parent,'feature',feature['key'],feature['title'],feature,source_type=work_type))
        feature_numbers[feature['key']]=found['number']
        _link_child(gh,endpoint,parent,found)
    for feature in plan['features']:
        feature_number=feature_numbers[feature['key']]
        feature_tasks[feature_number]=[]
        for task in feature['tasks']:
            found=get_or_create(f'[{task_label}] {task["title"]}',
                _body_for(parent,'task',task['key'],f'#{feature_number} {feature["title"]}',
                          task,task['depends_on'],source_type=work_type))
            task_numbers[task['key']]=found['number']
            feature_tasks[feature_number].append(found['number'])
            _link_child(gh,endpoint,feature_number,found)
    return {'features':feature_numbers,'tasks':task_numbers,'created_numbers':new_numbers,'feature_tasks':feature_tasks}


def task_key(marker, key):
    return marker['parent'], marker['revision'], key


def _feature_ready(gh,endpoint,number,marker,cards,visible_tasks,trusted,expected,done_status):
    if not expected:
        raise ValueError('Verified task inventory missing; replan or complete this legacy feature manually')
    native=list(gh.pages(f'{endpoint}/{number}/sub_issues',query={'per_page':100}))
    native_numbers=[task.get('number') for task in native]
    if not native or len(native_numbers)!=len(set(native_numbers)) or None in native_numbers:
        raise ValueError('Native task membership is missing or ambiguous')
    members=set(native_numbers)
    if len(expected)!=len(members) or set(expected)!=members or not visible_tasks.issubset(members):
        raise ValueError('Native task membership differs from the published plan')

    keys=set()
    ready=True
    for task in native:
        child=parse_child(task)
        if (not child or child['kind']!='task' or task_key(child,None)!=task_key(marker,None)
                or not _belongs_to_feature(task,number) or (trusted and not trusted(task))
                or child['key'] in keys):
            raise ValueError(f'Task #{task["number"]} has invalid plan provenance')
        keys.add(child['key'])
        matches=cards.get(task['number'],[])
        if len(matches)!=1 or not matches[0].get('status'):
            raise ValueError(f'Task #{task["number"]} has a missing, archived or ambiguous board status')
        board_task=matches[0]['issue']
        if (board_task.get('node_id')!=task.get('node_id') or
                (trusted and not trusted(board_task))):
            raise ValueError(f'Task #{task["number"]} does not match its board card')
        if matches[0]['status']!=done_status:
            ready=False
    return ready


def _belongs_to_feature(issue,number):
    return bool(re.search(r'^(?:Feature|Fixbereich|Entwicklungsbereich): #'+str(number)+r'\b',
                          str(issue.get('body') or ''),re.MULTILINE))


def release_tasks(gh,board,*,trusted=None,planned_tasks=None):
    """Promote unblocked Backlog task cards after their plan is Done.

    This is GitHub-only state orchestration; no AI worker is spawned.
    """
    cards=board.all_cards()
    columns=board.board['columns']
    by_number={}
    for card in cards:
        by_number.setdefault(card['issue']['number'],[]).append(card)
    task_by_key={}
    tasks=[]
    for card in cards:
        marker=parse_child(card['issue'])
        if marker and marker['kind']=='task' and (trusted is None or trusted(card['issue'])):
            key=task_key(marker,marker['key'])
            task_by_key[key]=None if key in task_by_key else card
            tasks.append((card,marker))
    released=[]
    for card,marker in tasks:
        if (card['status']!=columns['backlog'] or card['issue'].get('state')!='open'
                or task_by_key.get(task_key(marker,marker['key'])) is None):
            continue
        plan_cards=by_number.get(marker['parent'],[])
        if len(plan_cards)!=1 or plan_cards[0]['status']!=columns['done']:
            continue
        deps=[task_by_key.get(task_key(marker,key)) for key in marker['depends_on']]
        if any(x is None or x['status']!=columns['done'] for x in deps):
            continue
        board.set_status(card['item_id'],'ready')
        released.append(card['issue']['number'])
    # Features are grouping Issues. Complete them when every belonging task is
    # Done, so the Kanban board does not accumulate endless Backlog features.
    for feature_card in cards:
        marker=parse_child(feature_card['issue'])
        if (not marker or marker['kind']!='feature' or feature_card['status']==columns['done']
                or (trusted is not None and not trusted(feature_card['issue']))):
            continue
        number=feature_card['issue']['number']
        visible_tasks={card['issue']['number'] for card,child in tasks
                       if task_key(child,None)==task_key(marker,None)
                       and _belongs_to_feature(card['issue'],number)}
        from urllib.parse import quote
        endpoint='repos/'+'/'.join(quote(x,safe='') for x in board.config['repository'].split('/'))+'/issues'
        try:
            if len(by_number[number])!=1:
                raise ValueError('Feature has ambiguous board cards')
            expected=planned_tasks(number,marker) if planned_tasks else None
            ready=_feature_ready(gh,endpoint,number,marker,by_number,visible_tasks,trusted,expected,columns['done'])
        except Exception as exc:
            LOG.warning('Feature #%s in %s cannot be completed: %s',number,board.config['repository'],exc)
            continue
        if ready:
            if feature_card['issue'].get('state')=='open':
                gh.request('PATCH',f'{endpoint}/{number}',{'state':'closed','state_reason':'completed'})
            board.set_status(feature_card['item_id'],'done')
    return released


def verify_native_child(gh, repo, issue, child):
    """Reject forged `factory:plan-parent` comments without GitHub sub-Issue links.

    Only legitimate generated sub-Issues may bypass the mandatory planning
    phase. A source marker in arbitrary user-controlled text is NOT proof.
    """
    if not child or child.get('kind') not in ('feature','task'):
        return False
    issue_id=issue.get('id')
    if isinstance(issue_id,bool) or not isinstance(issue_id,int):
        return False
    from urllib.parse import quote
    endpoint='repos/'+'/'.join(quote(x,safe='') for x in repo.split('/'))+'/issues'
    parent=child['parent']
    if child['kind']=='feature':
        return any(x.get('id')==issue_id for x in gh.pages(
            f'{endpoint}/{parent}/sub_issues',query={'per_page':100}))
    # Tasks are sub-Issues of feature grouping Issues. Those in turn must be
    # genuine native sub-Issues of the planning parent.
    for feature in gh.pages(f'{endpoint}/{parent}/sub_issues',query={'per_page':100}):
        marker=parse_child(feature)
        if not marker or marker['kind']!='feature' or task_key(marker,None)!=task_key(child,None):
            continue
        if any(x.get('id')==issue_id for x in gh.pages(
                f'{endpoint}/{feature["number"]}/sub_issues',query={'per_page':100})):
            return True
    return False
