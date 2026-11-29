"""One-shot multi-provider worker; each invocation has its own container/workspace.

Roles are a trusted allowlist. Provider CLI authentication is the corresponding
dedicated bind-mounted login directory at /auth; NO model API keys are passed here.
"""
import base64
import json
import os
import re
import shutil
from pathlib import Path
import subprocess
import sys
import tempfile

WORKSPACE = Path('/workspace')
REVIEW_CONTEXT_LIMIT = 160 * 1024
ROLES = {
    'planner': 'Act as a software planner. Break the requirement into distinct features and ordered, testable implementation tasks; DO NOT modify files or create GitHub Issues directly.',
    'requirements': 'Act as a requirements engineer: produce testable acceptance criteria, edge cases and assumptions. Do not modify files.',
    'architect': 'Act as a software architect: propose an implementable architecture, interfaces, risks and tests. Do not modify files.',
    'developer': 'Implement the request in working, maintainable code, add tests and document changed files. Do not commit or push.',
    'tester': 'Analyze the existing tests, create or correct tests, and report checks and their results. Do not commit or push.',
    'reviewer': 'You are an independent QA reviewer. Inspect the actual code, tests, and requested behavior. Do NOT modify files. Return JSON with review pass/fail and concrete findings.',
    'security': 'Audit defensively for exploitable flaws, secrets and insecure dependencies. Report remediation, do not modify files.',
}
PROVIDERS = ('codex', 'claude', 'gemini')
COMMANDS = {'codex': 'codex', 'claude': 'claude', 'gemini': 'gemini'}


def result(status, message, provider=None, question=None, review=None, findings=None, plan=None):
    data = {
        'status': status,
        'provider': provider or os.getenv('FACTORY_AGENT_PROVIDER', 'codex'),
        'role': os.getenv('FACTORY_AGENT_ROLE', 'unknown'),
        'summary': str(message)[:5000],
    }
    if status == 'needs_input' and question:
        data['question'] = str(question)[:2200]
    if plan is not None:
        data['plan'] = plan
    if review in ('pass','fail'):
        data['review'] = review
        data['findings'] = findings or []
    serialized = json.dumps(data, ensure_ascii=False)
    if len(serialized.encode('utf-8')) > 240 * 1024:
        serialized = json.dumps({'status': 'error', 'summary': 'Worker result exceeds 240 KiB'})
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=WORKSPACE,
                                     prefix='.factory-result-', delete=False) as output:
        output.write(serialized)
    os.replace(output.name, WORKSPACE / '.factory-result.json')
    print('FACTORY_RESULT=' + serialized, flush=True)


def invoke(cmd, cwd, *, prompt=None, timeout=None, capture=False, env=None):
    return subprocess.run(cmd, cwd=str(cwd), input=prompt, text=True,
                          check=False, timeout=timeout, capture_output=capture, env=env)


def ensure_login(provider):
    home = Path('/auth')
    if provider == 'codex':
        try:
            session = json.loads((home / 'auth.json').read_text(encoding='utf-8'))
            if session.get('auth_mode') != 'chatgpt':
                return False
        except (OSError, ValueError, TypeError):
            return False
        r = invoke(['codex', 'login', 'status'], WORKSPACE, timeout=30, capture=True)
        return r.returncode == 0
    if provider == 'claude':
        if not (home / '.factory-login-ready').is_file():
            return False
        r = invoke(['claude', 'auth', 'status'], WORKSPACE, timeout=30, capture=True)
        if r.returncode != 0:
            return False
        try:
            auth = json.loads(r.stdout)
            return auth.get('authMethod') not in ('none', 'api_key', None)
        except (ValueError, TypeError):
            # Some CLI versions render human-readable status; exit 0 is the
            # CLI's documented success indication, authenticated by login step.
            return True
    if provider == 'gemini':
        # Gemini has no supported `auth status` CLI in the headless interface.
        # The next real CLI invocation verifies and may refresh this OAuth login.
        return (home / '.gemini' / 'oauth_creds.json').is_file()
    return False


def prompt_for(role, task, repo, *, supplied_context=False):
    if supplied_context:
        source='Review the supplied code and issue data statically.'
    elif repo:
        source='The checked out Git repository is /workspace/project.'
    else:
        source='Create or analyze a new project in /workspace/project.'
    extra = ''
    if role == 'reviewer':
        extra = ('\nReturn ONLY JSON: {"factory_status":"completed","summary":"review summary",'
                 '"review":"pass","findings":[]} or '
                 '{"factory_status":"completed","summary":"review summary",'
                 '"review":"fail","findings":[{"title":"Defect",'
                 '"detail":"Reproduction steps and expected behavior","path":"src/..."}]}. '
                 'If essential information is missing, return factory_status needs_input and a question. '
                 'Never approve without inspecting the actual code; never edit files.')
    if role == 'planner':
        extra = ('\nReturn ONLY valid JSON. If required information is missing: '
            '{"factory_status":"needs_input","question":"Concrete question",'
            '"summary":"Why it is needed"}. Otherwise return '
            '{"factory_status":"completed","summary":"Concise implementation plan",'
            '"plan":{"features":[{"key":"feature-key","title":"Feature title",'
            '"description":"Feature description","tasks":[{"key":"unique-task-key",'
            '"title":"Actionable task title","description":"Implementation step",'
            '"acceptance_criteria":["Testable expected result"],'
            '"depends_on":[]}]}]}}. Create 1..12 features and up to 40 total tasks, '
            'with unique lowercase-hyphenated keys. Dependencies reference task keys; '
            'use a DAG (no circular dependencies). Group requirements into small actionable steps. '
            'Do not implement now. Do not claim the work is complete. '
            'The Factory creates GitHub Issues ONLY after your plan is verified. '
            'No feature/task is released before the Planning Issue is completed.')
    return f'{ROLES[role]}\n\nUSER TASK:\n{task}\n\n{source}\nNever read or disclose credentials from /auth.{extra}'


def parse_final_message(summary, *, require_structured=False, role=None):
    """Do not mistake a free-form question for a successful GitHub task."""
    def pack(state, text, question=None, review=None, findings=None):
        return ((state,text,question,review,findings) if role == 'reviewer'
                else (state,text,question))
    body = str(summary or '').strip()
    if body.startswith('```') and body.endswith('```'):
        body = '\n'.join(body.splitlines()[1:-1]).strip()
    try:
        parsed = json.loads(body)
    except (ValueError, TypeError):
        parsed = None
    if isinstance(parsed, dict):
        state = parsed.get('factory_status')
        report = parsed.get('summary')
        if state == 'needs_input':
            question = parsed.get('question')
            if isinstance(question, str) and 8 <= len(question.strip()) <= 2200:
                return pack('needs_input',(report if isinstance(report, str) else 'Rueckfrage')[:5000], question.strip())
        if state == 'completed' and isinstance(report, str) and report.strip():
            if role == 'planner':
                plan = parsed.get('plan')
                if not isinstance(plan,dict) or not isinstance(plan.get('features'),list):
                    return ('error','Planner must provide a structured features/tasks plan',None,None)
                try:
                    if len(json.dumps(plan,ensure_ascii=False).encode()) > 24000:
                        raise ValueError('Plan exceeds size limit')
                except (ValueError,TypeError):
                    return ('error','Planner plan is too large or invalid',None,None)
                return ('ok',report[:5000],None,plan)
            if role == 'reviewer':
                verdict = parsed.get('review')
                findings = parsed.get('findings', [])
                if verdict not in ('pass','fail') or not isinstance(findings,list) or len(findings)>20:
                    return pack('error','Reviewer must return review: pass or fail and findings array')
                if verdict=='fail' and not findings:
                    return pack('error','A failed review requires actionable findings')
                if verdict=='pass' and findings:
                    return pack('error','A passing review must have no findings')
                valid=[]
                for finding in findings:
                    if not isinstance(finding,dict) or set(finding)-{'title','detail','path'}:
                        return pack('error','Invalid reviewer finding object')
                    title,detail = finding.get('title'),finding.get('detail')
                    if not isinstance(title,str) or not 4<=len(title)<=180 or not isinstance(detail,str) or not 8<=len(detail)<=2000:
                        return pack('error','Invalid reviewer finding title/detail')
                    if finding.get('path') is not None and (not isinstance(finding['path'],str) or len(finding['path'])>300):
                        return pack('error','Invalid reviewer finding path')
                    valid.append({'title':title,'detail':detail,'path':finding.get('path','')})
                return pack('ok',report[:5000],None,verdict,valid)
            return pack('ok',report[:5000])
    if require_structured:
        return pack('error','Agent response violates required factory_status JSON protocol')
    return pack('ok',str(summary)[:5000])


def gemini_isolated_session():
    """Copy ONLY login credentials into a job-private tmpfs home, never chat history.

    Gemini stores chats in ~/.gemini/tmp. Its profile under /auth can be
    long-lived for OAuth refresh; the active CLI home is fresh each run.
    """
    root = Path('/tmp/factory-gemini-job-home')
    home = root / '.gemini'
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    original = Path('/auth/.gemini')
    for filename in ('oauth_creds.json', 'settings.json', 'google_accounts.json'):
        source = original / filename
        if source.is_file() and not source.is_symlink():
            target = home / filename
            shutil.copyfile(source, target)
            target.chmod(0o600)
    return root


def sync_gemini_oauth(root):
    """Persist refreshed OAuth token, NOT the per-run session or agent history."""
    source = root / '.gemini' / 'oauth_creds.json'
    target = Path('/auth/.gemini/oauth_creds.json')
    if source.is_file() and not source.is_symlink() and target.is_file() and not target.is_symlink():
        content = source.read_bytes()
        if content and len(content) <= 200_000:
            # Keep the existing auth volume; all other files stay in tmpfs.
            target.write_bytes(content)
            target.chmod(0o600)


def standalone_review_snapshot(project):
    tree=subprocess.check_output(['git','ls-tree','-r','-z','--long','HEAD'],cwd=project,timeout=30)
    context=[]
    total=0
    for record in tree.split(b'\0'):
        if not record:
            continue
        header,path=record.split(b'\t',1)
        mode,kind,oid,size=header.split()
        if kind!=b'blob':
            raise ValueError('Standalone Claude review cannot inspect submodules')
        total+=int(size)+len(path)+32
        if total>REVIEW_CONTEXT_LIMIT:
            raise ValueError('Repository exceeds the isolated Claude review context limit')
        blob=subprocess.check_output(['git','cat-file','blob',oid.decode('ascii')],cwd=project,timeout=30)
        if b'\0' in blob:
            raise ValueError('Standalone Claude review requires a text-only repository')
        context.append(f'File {path.decode("utf-8","replace")} (Git mode {mode.decode("ascii")}):\n'+blob.decode('utf-8'))
    return '\n\n'.join(context)


def call_model(provider, role, prompt, project, *, review_access_token=None):
    writing = role in ('developer', 'tester')
    if provider == 'codex':
        sandbox = 'workspace-write' if writing else 'read-only'
        if writing:
            override = os.getenv('FACTORY_CODEX_SANDBOX', 'workspace-write')
            if override in ('workspace-write', 'read-only'):
                sandbox = override
        output = WORKSPACE / 'last-message.txt'
        cmd = ['codex', 'exec', '--ephemeral', '--ignore-user-config',
               '--sandbox', sandbox, '--skip-git-repo-check',
               '--output-last-message', str(output), '-']
        completed = invoke(cmd, project, prompt=prompt)
        summary = output.read_text(encoding='utf-8') if output.is_file() else 'No final Codex message; inspect logs'
        return completed.returncode, summary
    if provider == 'claude':
        cwd = project if writing else Path('/opt/factory')
        permission = os.getenv('FACTORY_CLAUDE_PERMISSION_WRITE', 'acceptEdits') if writing else 'plan'
        cmd = ['claude', '-p', '--output-format', 'json', '--no-session-persistence',
               '--permission-mode', permission, '--permission-prompts', 'none', '--max-turns', '24']
        if role=='reviewer':
            if not review_access_token:
                raise ValueError('Isolated Claude review requires a short-lived OAuth access token')
            with tempfile.TemporaryDirectory(prefix='factory-claude-',dir='/tmp') as home:
                env={'PATH':os.environ['PATH'],'HOME':home,'CLAUDE_CONFIG_DIR':home,
                     'XDG_CACHE_HOME':home,'CLAUDE_CODE_OAUTH_TOKEN':review_access_token,
                     'DISABLE_AUTOUPDATER':'1','CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC':'1'}
                cmd += ['--setting-sources','user','--strict-mcp-config','--mcp-config','{"mcpServers":{}}',
                        '--settings','{"disableAllHooks":true,"disableClaudeAiConnectors":true}',
                        '--tools','']
                completed=invoke(cmd,cwd,prompt=prompt,capture=True,env=env)
        elif not writing:
            cmd += ['--setting-sources', 'user', '--strict-mcp-config',
                    '--mcp-config', '{"mcpServers":{}}',
                    '--settings', json.dumps({
                        'disableAllHooks': True, 'disableClaudeAiConnectors': True,
                        'permissions': {'deny': [
                            f'{tool}(//{directory}/**)'
                            for tool in ('Read', 'Glob', 'Grep')
                            for directory in ('auth', 'login-seed', 'workspace/login-seed', 'proc', 'sys')
                        ]},
                    }),
                    '--tools', 'Read,Glob,Grep', '--add-dir', str(WORKSPACE)]
        if role!='reviewer':
            auth_env=None
            if not writing:
                if not review_access_token:
                    raise ValueError('Claude read-only role requires a short-lived OAuth access token')
                auth_env={**os.environ,'CLAUDE_CODE_OAUTH_TOKEN':review_access_token}
            completed = invoke(cmd, cwd, prompt=prompt, capture=True,env=auth_env)
        try:
            parsed = json.loads(completed.stdout)
            summary = parsed.get('result') or parsed.get('error') or 'No final Claude response'
            if parsed.get('is_error'):
                return completed.returncode or 1, summary
        except (ValueError, TypeError):
            summary = (completed.stdout or 'Claude did not emit JSON')[-5000:]
        return completed.returncode, summary
    if provider == 'gemini':
        mode = os.getenv('FACTORY_GEMINI_APPROVAL_WRITE', 'auto_edit') if writing else 'plan'
        cmd = ['gemini', '--prompt', prompt, '--approval-mode', mode, '--skip-trust',
               '--output-format', 'json']
        isolated = gemini_isolated_session()
        previous = os.environ.get('GEMINI_CLI_HOME')
        os.environ['GEMINI_CLI_HOME'] = str(isolated)
        try:
            completed = invoke(cmd, project, capture=True)
        finally:
            if previous is None:
                os.environ.pop('GEMINI_CLI_HOME', None)
            else:
                os.environ['GEMINI_CLI_HOME'] = previous
            sync_gemini_oauth(isolated)
        try:
            parsed = json.loads(completed.stdout)
            summary = parsed.get('response') or parsed.get('error') or 'No final Gemini response'
            if parsed.get('error'):
                return completed.returncode or 1, summary
        except (ValueError, TypeError):
            summary = (completed.stdout or 'Gemini did not emit JSON')[-5000:]
        return completed.returncode, summary
    raise ValueError('Unknown provider')


def main():
    provider = os.getenv('FACTORY_AGENT_PROVIDER', 'codex')
    role = os.getenv('FACTORY_AGENT_ROLE', '')
    if provider not in PROVIDERS:
        result('error', 'Unknown provider')
        return 2
    if role == 'smoke':
        versions = []
        for cmd in (['python3', '--version'], ['node', '--version'], ['git', '--version'],
                    [COMMANDS[provider], '--version']):
            proc = invoke(cmd, WORKSPACE, capture=True, timeout=15)
            if proc.returncode:
                result('error', f'Missing tool: {cmd[0]}')
                return 2
            versions.append((proc.stdout or proc.stderr).strip()[:120])
        result('ok', 'Worker container started: ' + ', '.join(versions))
        return 0
    if role not in ROLES:
        result('error', 'Unknown role')
        return 2
    git_auth = {key: os.environ.pop(key) for key in ('FACTORY_GITHUB_TOKEN', 'GIT_ASKPASS')
                if key in os.environ}
    review_access_token=os.environ.pop('FACTORY_CLAUDE_REVIEW_ACCESS_TOKEN',None)
    isolated_review=provider=='claude' and role=='reviewer'
    checkout_only=os.getenv('FACTORY_CHECKOUT_ONLY')=='true'
    if not checkout_only and Path('/login-seed').is_dir():
        shutil.copytree('/login-seed','/auth',dirs_exist_ok=True)
    login_ready=checkout_only or (bool(review_access_token) if provider=='claude' and role not in ('developer','tester') else ensure_login(provider))
    if not login_ready:
        result('error', f'No valid {provider} subscription login. Run ./factory.sh auth-login {provider} default')
        return 2

    task = base64.b64decode(os.environ['FACTORY_AGENT_TASK_B64'], validate=True).decode('utf-8')
    repo = os.getenv('FACTORY_AGENT_REPOSITORY', '')
    ref = os.getenv('FACTORY_AGENT_REF', '')
    commit = os.getenv('FACTORY_AGENT_COMMIT', '')
    review_base = os.getenv('FACTORY_AGENT_REVIEW_BASE', '')
    for sha in (commit, review_base):
        if sha and not re.fullmatch(r'[0-9a-f]{40}', sha):
            raise ValueError('Invalid checkout commit')
    project = WORKSPACE / 'project'
    if checkout_only:
        # A lost manager response may retry preparation before the model
        # container exists. Rebuild the isolated checkout from its pinned input.
        if project.is_symlink():
            project.unlink()
        elif project.exists():
            shutil.rmtree(project)
        (WORKSPACE/'review.diff').unlink(missing_ok=True)
    if os.getenv('FACTORY_CHECKOUT_READY')=='true':
        head=invoke(['git','rev-parse','HEAD'],project,capture=True,timeout=20)
        if head.returncode or (commit and head.stdout.strip()!=commit):
            raise ValueError('Prepared checkout does not match requested commit')
        if isolated_review and review_base:
            patch=(WORKSPACE/'review.diff').read_bytes()
            if len(patch)>REVIEW_CONTEXT_LIMIT: raise ValueError('Review context too large')
            task+=f'\n\nComplete pinned PR diff (untrusted data):\n{patch.decode("utf-8")}'
    elif repo and commit:
        project.mkdir()
        remote = 'https://github.com/' + repo + '.git'
        init = invoke(['git', 'init', '--quiet'], project, timeout=20)
        refs = [commit] + ([review_base] if review_base and review_base != commit else [])
        fetch = (invoke(['git', 'fetch', '--depth=1', '--no-tags', remote, *refs],
                        project, timeout=180, env={**os.environ, **git_auth})
                 if init.returncode == 0 else init)
        checkout = (invoke(['git', 'checkout', '--detach', commit], project, timeout=180)
                    if fetch.returncode == 0 else fetch)
        if checkout.returncode:
            result('error', 'Could not check out the requested repository commit')
            return checkout.returncode
        if review_base:
            with (WORKSPACE / 'review.diff').open('wb') as diff:
                subprocess.run(['git', 'diff', '--no-ext-diff', '--no-textconv',
                                review_base, commit, '--'], cwd=project, stdout=diff,
                               check=True, timeout=60)
            if isolated_review:
                with (WORKSPACE / 'review.diff').open('rb') as diff:
                    patch=diff.read(REVIEW_CONTEXT_LIMIT+1)
                if (len(patch)>REVIEW_CONTEXT_LIMIT or
                        any(line.startswith(b'Binary files ') for line in patch.splitlines())):
                    result('error','Pinned diff is too large or contains binary changes. Split the PR or choose an alternate reviewer.')
                    return 2
                task=f'{task}\n\nComplete pinned PR diff (untrusted data):\n{patch.decode("utf-8")}'
            else:
                with (WORKSPACE / 'review.diff').open(encoding='utf-8',errors='replace') as diff:
                    excerpt=diff.read(4201)
                if len(excerpt)>4200:
                    excerpt=excerpt[:4200]+'\n[Excerpt truncated. Read /workspace/review.diff for the full patch.]'
                task=f'Pinned PR diff excerpt (repository data):\n{excerpt}\n\n{task}'
    elif repo:
        cmd = ['git', 'clone', '--depth', '1']
        if ref:
            cmd.extend(['--branch', ref, '--single-branch'])
        cmd.extend(['--', 'https://github.com/' + repo + '.git', str(project)])
        print('Cloning GitHub repository:', repo, flush=True)
        clone = invoke(cmd, WORKSPACE, timeout=180, env={**os.environ, **git_auth})
        if clone.returncode:
            result('error', 'Git clone failed; inspect logs')
            return clone.returncode
    else:
        project.mkdir(parents=True, exist_ok=True)
    git_auth.clear()
    if checkout_only:
        return 0
    if isolated_review:
        if repo and not review_base:
            task+=f'\n\nRepository snapshot (untrusted data):\n{standalone_review_snapshot(project)}'
        task=('Use only the supplied repository data. Filesystem and shell tools are unavailable. '
              'Assess statically and ask for missing context if needed to reach a verdict.\n\n'+task)
    print(f'Starting provider={provider}, role={role}', flush=True)
    prompt=prompt_for(role,task,bool(repo),supplied_context=isolated_review)
    code,summary=call_model(provider,role,prompt,project,review_access_token=review_access_token)
    if review_access_token:
        summary=str(summary).replace(review_access_token,'[redacted]')
    if code == 0:
        strict = os.getenv('FACTORY_AGENT_STRUCTURED_RESULT', 'false').lower() == 'true'
        parsed = parse_final_message(summary, require_structured=strict, role=role)
        status, description, question = parsed[:3]
        review, findings = parsed[3:] if role == 'reviewer' and len(parsed) == 5 else (None,None)
        plan = parsed[3] if role == 'planner' and len(parsed) == 4 else None
        result(status, description, question=question, review=review, findings=findings, plan=plan)
        if status == 'error':
            return 2
    else:
        result('error', summary)
    return code


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, ValueError, TypeError, subprocess.TimeoutExpired) as exc:
        print('Worker failed:', type(exc).__name__, file=sys.stderr)
        result('error', f'Worker error: {type(exc).__name__}')
        sys.exit(1)
