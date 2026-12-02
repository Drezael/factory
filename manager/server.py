"""Factory Agent Manager.

An authenticated, allowlisted HTTP facade around the local Docker Engine.
Does NOT accept image, command, mount, network or privilege settings from clients.
Docker socket is root-equivalent: operate only on a trusted local host.
"""

import base64
import codecs
import hashlib
import hmac
import http.client
import json
import logging
from pathlib import Path
import os
import re
import shutil
import socket
import stat
import threading
import time
import uuid
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import claude_usage
import codex_usage
import registry_credentials
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlencode, urlsplit, parse_qs, quote

logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
LOG = logging.getLogger('factory-agent-manager')

ROLES = ('smoke', 'planner', 'requirements', 'architect', 'developer', 'tester', 'reviewer', 'security')
PROVIDERS = ('codex', 'claude', 'gemini')
JOB_ID = re.compile(r'^[a-f0-9]{20}$')
PART = re.compile(r'^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,99}$')
REF = re.compile(r'^[a-zA-Z0-9][a-zA-Z0-9_./-]{0,139}$')

OWNER = os.getenv('FACTORY_NAME', 'factory')
TOKEN = os.getenv('FACTORY_AGENT_API_TOKEN', '')
IMAGE_PREFIX = os.getenv('FACTORY_AGENT_IMAGE_PREFIX', 'factory-agent')
IMAGE_TAG = os.getenv('FACTORY_AGENT_IMAGE_TAG', 'local')
RELEASE_WORKER_IMAGES=json.loads(os.getenv('FACTORY_RELEASE_WORKER_IMAGES','{}'))
if (type(RELEASE_WORKER_IMAGES) is not dict or RELEASE_WORKER_IMAGES and
        (set(RELEASE_WORKER_IMAGES)!=set(PROVIDERS) or any(type(v) is not str or not re.fullmatch(r'sha256:[a-f0-9]{64}',v) for v in RELEASE_WORKER_IMAGES.values()))):
    raise RuntimeError('Invalid immutable release worker image map')


def worker_image(provider):
    return RELEASE_WORKER_IMAGES.get(provider) or f'{IMAGE_PREFIX}-{provider}:{IMAGE_TAG}'


MAX_CONCURRENT = int(os.getenv('FACTORY_AGENT_MAX_CONCURRENT', '3'))
DEFAULT_TIMEOUT = int(os.getenv('FACTORY_AGENT_DEFAULT_TIMEOUT_SEC', '900'))
MAX_TIMEOUT = int(os.getenv('FACTORY_AGENT_MAX_TIMEOUT_SEC', '1800'))
RETENTION = int(os.getenv('FACTORY_AGENT_RETENTION_SEC', '7200'))
ACK_GRACE = int(os.getenv('FACTORY_AGENT_ACK_GRACE_SEC', '604800'))
QUARANTINE_RETENTION = int(os.getenv('FACTORY_AGENT_QUARANTINE_RETENTION_SEC', '2592000'))
MAX_WORKSPACES = int(os.getenv('FACTORY_AGENT_MAX_WORKSPACES', '200'))
MIN_FREE_MB = int(os.getenv('FACTORY_AGENT_MIN_WORKSPACE_FREE_MB', '512'))
ACTIVE_STATES = ('created', 'running', 'restarting', 'paused')
MAX_RESULT_BYTES = 240 * 1024
MEMORY_MB = int(os.getenv('FACTORY_AGENT_MEMORY_MB', '1536'))
CPUS = float(os.getenv('FACTORY_AGENT_CPUS', '2.0'))
PIDS_LIMIT = int(os.getenv('FACTORY_AGENT_PIDS_LIMIT', '256'))
NETWORK_MODE = os.getenv('FACTORY_WORKER_NETWORK_MODE', 'factory_egress')
EGRESS_NETWORK = os.getenv('FACTORY_EGRESS_NETWORK', 'factory_egress')
HOST_AUTH_ROOT = Path(os.getenv('FACTORY_HOST_AUTH_ROOT', '/nonexistent/factory-auth'))
HOST_WORKSPACE_ROOT = Path(os.getenv('FACTORY_HOST_WORKSPACE_ROOT', '/nonexistent/factory-workspaces'))
WORKSPACE_ROOT = Path('/opt/factory-workspaces')
CODEX_SANDBOX = os.getenv('FACTORY_CODEX_SANDBOX', 'workspace-write')
CLAUDE_WRITE = os.getenv('FACTORY_CLAUDE_PERMISSION_WRITE', 'acceptEdits')
GEMINI_WRITE = os.getenv('FACTORY_GEMINI_APPROVAL_WRITE', 'auto_edit')
AUTH_ROOT = Path('/opt/factory-auth')
# Only allow predetermined profiles, never user-supplied image/mount/credential paths.
AUTH_PROFILES = ('default', 'planner', 'requirements', 'architect', 'developer',
                 'tester', 'reviewer', 'security')
ROLE_PROFILE = {
    provider: {role: os.getenv(f'FACTORY_{provider.upper()}_PROFILE_{role.upper()}', 'default')
               for role in ROLES if role != 'smoke'}
    for provider in PROVIDERS
}
GITHUB_TOKEN = os.getenv('FACTORY_GITHUB_TOKEN', '')
MANAGER_PORT = int(os.getenv('FACTORY_AGENT_MANAGER_PORT', '8080'))
DOCKER_SOCK = '/var/run/docker.sock'
CREATE_LOCK = threading.Lock()
PREPARING_JOBS = {}
CANCELLED_PREPARATIONS = set()
PROBE_ATTEMPTS = {}
PROBE_FAILURES = {}
LIMIT_ENABLED = os.getenv('FACTORY_LIMIT_MONITOR_ENABLED', 'false').lower() == 'true'
LIMIT_UNKNOWN_POLICY = os.getenv('FACTORY_LIMIT_UNKNOWN_POLICY', 'block')
LIMIT_REFRESH_SEC = int(os.getenv('FACTORY_LIMIT_REFRESH_SEC', '300'))
LIMIT_CHECK_TIMEOUT_SEC = int(os.getenv('FACTORY_LIMIT_CHECK_TIMEOUT_SEC', '25'))
LIMIT_MIN_REMAINING_PERCENT = float(os.getenv('FACTORY_LIMIT_MIN_REMAINING_PERCENT', '5'))
LIMIT_CODEX_BUCKETS = os.getenv('FACTORY_LIMIT_CODEX_BUCKETS', 'codex')
LIMIT_MAX_PROBES = int(os.getenv('FACTORY_LIMIT_MAX_PROBES', '3'))


class ApiError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


class EngineError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


class EngineUnavailable(Exception):
    """A connection to the Docker Engine could not be established."""


class UnixConnection(http.client.HTTPConnection):
    def __init__(self, path=DOCKER_SOCK):
        super().__init__('localhost', timeout=15)
        self.path = path

    def connect(self):
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(self.timeout)
        sock.connect(self.path)
        self.sock = sock


def engine(method, path, payload=None, *, binary=False):
    connection = UnixConnection()
    body = json.dumps(payload).encode('utf-8') if payload is not None else None
    headers = {'Content-Type': 'application/json'} if body is not None else {}
    try:
        connection.request(method, path, body=body, headers=headers)
        response = connection.getresponse()
        limit = 8 * 1024 * 1024 if path.startswith('/containers/json?') else 256 * 1024
        data = response.read(limit + 1)
        if len(data) > limit:
            raise EngineError(502, 'Docker response exceeded size limit')
        if response.status >= 400:
            # Docker errors may echo environment or mount data; never retain their body.
            raise EngineError(response.status, 'Docker Engine request failed')
        if binary:
            return data
        return json.loads(data) if data.strip() else {}
    except (OSError, TimeoutError) as exc:
        raise EngineUnavailable(f'Docker Engine connection failed: {exc}') from exc
    finally:
        connection.close()


def daemon_mount_paths():
    """Discover bind sources as seen by the Docker DAEMON, not the WSL client.

    Docker Desktop may rewrite /mnt/e/... into /run/desktop/... . Copying the
    .env path directly into a Docker Engine API create request would then fail.
    The manager asks Docker which host paths back its own verified bind mounts.
    """
    container_id = socket.gethostname()
    if not re.fullmatch(r'[a-f0-9]{12,64}', container_id):
        raise RuntimeError('Cannot determine manager container ID to resolve bind paths')
    info = engine('GET', '/containers/' + container_id + '/json')
    sources = {
        entry.get('Destination'): entry.get('Source')
        for entry in info.get('Mounts', [])
        if entry.get('Type') == 'bind'
    }
    auth = sources.get('/opt/factory-auth')
    workspace = sources.get('/opt/factory-workspaces')
    if not auth or not workspace:
        raise RuntimeError('Required manager bind mounts are missing')
    if (not Path(auth).is_absolute() or not Path(workspace).is_absolute()
            or auth == workspace or auth == '/' or workspace == '/'):
        raise RuntimeError('Unsafe daemon bind mount paths')
    return Path(auth), Path(workspace)


def _container_query(*, active=False, probes=False, limit=None):
    labels = ['factory.managed=true', f'factory.owner={OWNER}']
    if probes:
        labels.append('factory.role=limit-check')
    filters = {'label': labels}
    if active:
        filters['status'] = list(ACTIVE_STATES)
    params = {'all': '1', 'filters': json.dumps(filters)}
    if limit is not None:
        params['limit'] = limit
    return '/containers/json?' + urlencode(params)


def docker_list(*, active=False, probes=False):
    return engine('GET', _container_query(active=active, probes=probes, limit=None if active else 200))


def streamed_containers():
    """Decode one Docker list entry at a time so stale containers can be removed."""
    connection = UnixConnection()
    try:
        connection.request('GET', _container_query())
        response = connection.getresponse()
        if response.status != 200:
            raise EngineError(response.status, 'Failed to list Docker containers')
        yield from decode_container_array(response)
    except (OSError, TimeoutError) as exc:
        raise EngineUnavailable(f'Docker container listing failed: {exc}') from exc
    finally:
        connection.close()


def decode_container_array(response):
    decoder = json.JSONDecoder()
    utf8 = codecs.getincrementaldecoder('utf-8')()
    buffer = ''
    eof = False

    def refill():
        nonlocal buffer, eof
        data = response.read(16 * 1024)
        eof = not data
        buffer += utf8.decode(data, final=eof)

    def token():
        nonlocal buffer
        buffer = buffer.lstrip()
        while not buffer and not eof:
            refill()
            buffer = buffer.lstrip()
        return buffer[:1]

    if token() != '[':
        raise ValueError('Expected an array from Docker')
    buffer = buffer[1:]
    if token() == ']':
        return
    while token() == '{':
        while True:
            try:
                item, end = decoder.raw_decode(buffer)
                break
            except ValueError:
                if eof or len(buffer) > 1024 * 1024:
                    raise ValueError('Invalid or oversized Docker container record') from None
                refill()
        buffer = buffer[end:]
        yield item
        delimiter = token()
        if delimiter == ']':
            return
        if delimiter != ',':
            break
        buffer = buffer[1:]
    raise ValueError('Invalid Docker container list')


def job_name(job_id):
    return f'{OWNER}-agent-{job_id}'


def inspected(job_id):
    if not JOB_ID.fullmatch(job_id):
        raise ApiError(400, 'Invalid job ID')
    try:
        info = engine('GET', '/containers/' + job_name(job_id) + '/json')
    except EngineError as exc:
        if exc.code == 404:
            raise ApiError(404, 'Job not found') from exc
        raise
    labels = info.get('Config', {}).get('Labels', {})
    if (labels.get('factory.managed') != 'true' or
            labels.get('factory.owner') != OWNER or
            labels.get('factory.job_id') != job_id):
        raise ApiError(404, 'Job not found')
    return info


def checkout_info(job_id):
    if not JOB_ID.fullmatch(job_id):
        raise ApiError(400,'Invalid job ID')
    try:
        info = engine('GET','/containers/'+job_name(job_id)+'-checkout/json')
    except EngineError as exc:
        if exc.code == 404:
            return None
        raise
    labels = info.get('Config',{}).get('Labels',{})
    if (labels.get('factory.managed') != 'true' or labels.get('factory.owner') != OWNER
            or labels.get('factory.job_id') != job_id or labels.get('factory.role') != 'checkout'):
        raise ApiError(409,'Conflicting checkout identity; refusing removal')
    return info


def delete_checkout(job_id, *, run_id=None, fingerprint=None):
    info = checkout_info(job_id)
    if info is None:
        return False
    labels = info['Config']['Labels']
    if fingerprint is not None and (labels.get('factory.request_hash') != fingerprint
                                     or labels.get('factory.run_id') != run_id):
        raise ApiError(409,'Checkout belongs to a different dispatch')
    engine('DELETE',f'/containers/{info["Id"]}?force=true&v=true')
    return True


def reconcile_checkout(job_id, *, run_id=None, fingerprint=None):
    """An interrupted helper is never resumed with old credentials."""
    if cancellation(job_id):
        cleanup_cancelled(job_id)
        return True
    if job_id in PREPARING_JOBS:
        return False
    info = checkout_info(job_id)
    if info is None:
        return False
    try:
        model = inspected(job_id)
    except ApiError as exc:
        if exc.code != 404:
            raise
        model = None
    if model is not None and fingerprint is not None:
        labels = model['Config']['Labels']
        if labels.get('factory.request_hash') != fingerprint or labels.get('factory.run_id') != run_id:
            raise ApiError(409,'Job belongs to a different dispatch')
    delete_checkout(job_id,run_id=run_id,fingerprint=fingerprint)
    if model is None:
        clear_pending_workspace(job_id)
    return True


def pending_checkout(job_id):
    decision=cancellation(job_id)
    if decision:return cancelled_status(job_id,decision)
    record = read_workspace(job_id)
    helper = checkout_info(job_id)
    preparation = PREPARING_JOBS.get(job_id)
    if preparation is not None or helper is not None:
        labels = helper['Config']['Labels'] if helper else preparation
        return {'job_id':job_id, 'status':'pending', 'stage':'checkout',
                'provider':labels.get('factory.provider'), 'role':labels.get('factory.worker_role')}
    if record and record.get('preparation_cancelled'):
        return {'job_id':job_id,'status':'failed','stage':'checkout',
                'result':{'status':'error','summary':'Checkout cancelled'}}
    return None


def container_logs(container_id, lines=80, *, truncate=True):
    query = urlencode({'stdout': 'true', 'stderr': 'true', 'tail': str(lines)})
    data = engine('GET', f'/containers/{container_id}/logs?' + query, binary=True)
    # Worker containers use Tty=true, so the Docker log stream has no multiplex header.
    logs = data.decode('utf-8', errors='replace')
    return logs[-50000:] if truncate else logs


def read_worker_result(job_id, *, decoder=json.loads):
    if not JOB_ID.fullmatch(job_id or ''):
        return None
    try:
        directory = os.open(WORKSPACE_ROOT / job_id, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except FileNotFoundError:
        return None
    try:
        descriptor = os.open('.factory-result.json', os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                             dir_fd=directory)
        with os.fdopen(descriptor, 'rb') as output:
            if not stat.S_ISREG(os.fstat(output.fileno()).st_mode):
                raise ValueError('Worker result must be a regular file')
            data = output.read(MAX_RESULT_BYTES + 1)
        if len(data) > MAX_RESULT_BYTES:
            raise ValueError('Worker result exceeds 240 KiB')
        result = decoder(data)
        if not isinstance(result, dict):
            raise ValueError('Worker result must be a JSON object')
        return result
    except FileNotFoundError:
        return None
    finally:
        os.close(directory)


def job_info(info, *, include_logs=True):
    state = info.get('State', {})
    labels = info.get('Config', {}).get('Labels', {})
    code = state.get('ExitCode', 0)
    raw_status = state.get('Status', 'unknown')
    created = int(labels.get('factory.created_at', int(time.time())))
    expired_before_start = (raw_status == 'created' and labels.get('factory.run_id')
                            and time.time() - created > int(labels['factory.timeout']))
    status = ('running' if raw_status in ('running', 'restarting', 'paused') else
              'failed' if expired_before_start else 'pending' if raw_status == 'created' else
              'succeeded' if raw_status == 'exited' and code == 0 else
              'failed' if raw_status in ('exited', 'dead') else raw_status)
    out = {
        'job_id': labels.get('factory.job_id'),
        'role': labels.get('factory.role'),
        'provider': labels.get('factory.provider', 'codex'),
        'repository': labels.get('factory.repository', '') or None,
        'status': status,
        'docker_status': raw_status,
        'exit_code': code if raw_status in ('exited', 'dead') else None,
        'container_id': info.get('Id', '')[:12],
        'created_at': labels.get('factory.created_at'),
        'timeout_seconds': int(labels.get('factory.timeout', DEFAULT_TIMEOUT)),
    }
    if include_logs:
        out['result'] = ({'status':'error', 'summary':'Job expired before Docker started it'}
                         if expired_before_start else None)
        try:
            logs = container_logs(info['Id'], 100, truncate=False)
            out['logs_tail'] = logs[-12000:]
        except EngineError as exc:
            if exc.code != 502:
                raise
            logs = ''
            out['logs_tail'] = exc.message
        if raw_status in ('exited', 'dead'):
            try:
                strict_codex=labels.get('factory.provider')=='codex' and labels.get('factory.role')=='limit-check'
                decoder=codex_usage.loads if strict_codex else json.loads
                out['result'] = read_worker_result(out['job_id'],decoder=decoder) if strict_codex else read_worker_result(out['job_id'])
                # Preserve results from quota probes and older worker images.
                if out['result'] is None:
                    for line in reversed(logs.splitlines()):
                        if line.startswith('FACTORY_RESULT='):
                            out['result'] = decoder(line.removeprefix('FACTORY_RESULT='))
                            break
            except (ValueError, OSError):
                out['result'] = {'status': 'error', 'summary': 'Invalid, unreadable or oversized worker result'}
    jid=labels.get('factory.job_id','')
    decision=cancellation(jid) if JOB_ID.fullmatch(jid) else None
    if decision and not decision.get('completed_before_cancel'):
        out.update(cancelled_status(jid,decision))
    return out


def check_repository(repo):
    if not repo:
        return ''
    if not isinstance(repo, str) or len(repo) > 201:
        raise ApiError(400, 'repository must be owner/repository')
    parts = repo.split('/')
    if len(parts) != 2 or any(not PART.fullmatch(p) or p in ('.', '..') or '..' in p for p in parts):
        raise ApiError(400, 'repository must be a valid GitHub owner/repository')
    return repo


def check_ref(ref):
    if not ref:
        return ''
    if (not isinstance(ref, str) or not REF.fullmatch(ref) or '..' in ref or
            '//' in ref or ref.endswith('/') or ref.endswith('.lock')):
        raise ApiError(400, 'Invalid Git branch/ref')
    return ref


def auth_root_for(provider, profile):
    return AUTH_ROOT / provider / profile


def read_profile_file(provider,profile,relative,*,with_stat=False):
    path=auth_root_for(provider,profile)/relative
    directory=os.open('/',os.O_RDONLY|os.O_DIRECTORY)
    try:
        for part in path.absolute().parts[1:-1]:
            child=os.open(part,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=directory)
            os.close(directory)
            directory=child
        fd=os.open(path.name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=directory)
        with os.fdopen(fd,'rb') as source:
            info=os.fstat(source.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size>128*1024:
                raise ValueError('Invalid credential file')
            data=source.read(128*1024+1)
            return (data,info) if with_stat else data
    finally:
        os.close(directory)


def prepare_job_auth(provider,profile,workspace):
    files={'codex':['auth.json'],'claude':['.claude/.credentials.json'],
           'gemini':['.gemini/oauth_creds.json','.gemini/google_accounts.json']}
    seed_root=workspace.parent/'.login-seeds'
    seed_root.mkdir(mode=0o700,exist_ok=True)
    destination=seed_root/workspace.name
    if destination.is_symlink():
        destination.unlink()
    elif destination.exists():
        shutil.rmtree(destination)
    destination.mkdir(mode=0o700)
    for name in files[provider]:
        try:
            content=read_profile_file(provider,profile,name)
        except FileNotFoundError:
            continue
        target=destination/name
        target.parent.mkdir(parents=True,exist_ok=True)
        target.write_bytes(content)
        target.chmod(0o600)
        if os.geteuid()==0:
            os.chown(target,1000,1000)
            os.chown(target.parent,1000,1000)
    if provider=='claude' and (destination/'.claude'/'.credentials.json').is_file():
        marker=destination/'.factory-login-ready'
        marker.touch(mode=0o600)
        if os.geteuid()==0: os.chown(marker,1000,1000)
    if os.geteuid()==0: os.chown(destination,1000,1000)
    return destination


def claude_review_token(profile):
    credential_file=auth_root_for('claude',profile)/'.claude'/'.credentials.json'
    try:
        directory=os.open('/',os.O_RDONLY|os.O_DIRECTORY)
        try:
            for part in credential_file.absolute().parts[1:-1]:
                child=os.open(part,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=directory)
                os.close(directory)
                directory=child
            fd=os.open(credential_file.name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=directory)
        finally:
            os.close(directory)
        with os.fdopen(fd,'rb') as source:
            if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
                return None
            data=json.loads(source.read(32*1024+1))
        credentials=data['claudeAiOauth']
        token=credentials['accessToken']
        expires_at=credentials['expiresAt']
        now=int(time.time()*1000)
        if (isinstance(expires_at,(int,float)) and now+30_000<expires_at<=now+24*60*60*1000
                and isinstance(token,str) and re.fullmatch(r'[!-~]{20,8192}',token)):
            return token
    except (OSError,ValueError,KeyError,TypeError):
        pass
    return None


def claude_auth_generation(profile):
    """Nonsecret login revision; never derive identity from credential contents."""
    try:
        data,info=read_profile_file('claude',profile,'.factory-login-ready',with_stat=True)
        text=data.decode('ascii').strip()
        if re.fullmatch(r'[0-9a-f]{32}',text):return text
        if not data:return f'legacy:{info.st_dev}:{info.st_ino}:{info.st_mtime_ns}'
    except (OSError,ValueError,UnicodeError):pass
    return None


def auth_generation(provider, profile):
    """Revision of the stored login, not of a role or model session."""
    if provider == 'claude':
        return claude_auth_generation(profile)
    if provider not in ('codex', 'gemini') or profile not in AUTH_PROFILES:
        return None
    try:
        try:
            read_profile_file(provider, profile, '.factory-login-changing')
        except FileNotFoundError:
            pass
        else:
            return None
        filename = 'auth.json' if provider == 'codex' else '.gemini/oauth_creds.json'
        _, info = read_profile_file(provider, profile, filename, with_stat=True)
        try:
            revision = read_profile_file(provider, profile, '.factory-login-generation').decode('ascii').strip()
            if not re.fullmatch(r'[0-9a-f]{32}', revision):
                return None
        except FileNotFoundError:
            revision = 'legacy'
        # Also invalidate replacements performed outside the official commands.
        return f'{revision}:{info.st_dev}:{info.st_ino}:{info.st_mtime_ns}:{info.st_size}'
    except (OSError, ValueError, UnicodeError):
        return None


def auth_ready(provider, profile):
    """Check for stored login files, without reading secrets into logs.

    This is only a preflight. Worker checks the provider CLI at runtime.
    """
    if provider not in PROVIDERS or profile not in AUTH_PROFILES:
        return False
    root = auth_root_for(provider, profile)
    try:
        if provider == 'codex':
            credentials = json.loads(read_profile_file(provider, profile, 'auth.json'))
            return (isinstance(credentials, dict)
                    and credentials.get('auth_mode') == 'chatgpt'
                    and bool(credentials.get('tokens', {}).get('access_token'))
                    and auth_generation(provider, profile) is not None)
        if provider == 'claude':
            return claude_auth_generation(profile) is not None
        if provider == 'gemini':
            return auth_generation(provider, profile) is not None
        return False
    except (OSError, ValueError, TypeError, AttributeError):
        return False


def login_profile(provider, role):
    profile = ROLE_PROFILE.get(provider, {}).get(role)
    if profile not in AUTH_PROFILES:
        raise ApiError(500, f'Invalid {provider} login profile configured for role {role}')
    return profile


def is_limit_probe(container):
    return container.get('Labels', {}).get('factory.role') == 'limit-check'


def _probe_result(container):
    """Read only the structured result, never raw terminal/account output."""
    try:
        info = inspected(container['Labels']['factory.job_id'])
        data = job_info(info)
        result = data.get('result')
        if data['status'] == 'succeeded' and isinstance(result, dict) and result.get('status') in ('available', 'exhausted', 'unknown'):
            if container['Labels'].get('factory.provider')=='claude':
                labels=info.get('Config',{}).get('Labels',{})
                if (labels.get('factory.provider')!='claude' or labels.get('factory.profile')!=container['Labels'].get('factory.profile')
                        or info.get('Image',info.get('Config',{}).get('Image'))!=labels.get('factory.probe_image')
                        or not claude_usage.bounded(result)
                        or len(json.dumps(result,allow_nan=False).encode())>32768):
                    return claude_usage.unknown('probe_contract_unsafe')
                return claude_usage.validate_result(result,minimum=LIMIT_MIN_REMAINING_PERCENT)
            if container['Labels'].get('factory.provider')=='codex':
                labels=info.get('Config',{}).get('Labels',{})
                if (labels.get('factory.provider')!='codex' or labels.get('factory.profile')!=container['Labels'].get('factory.profile')
                        or labels.get('factory.auth_generation')!=container['Labels'].get('factory.auth_generation')
                        or container.get('Id') is not None and info.get('Id')!=container['Id']
                        or not isinstance(labels.get('factory.probe_image'),str)
                        or info.get('Image')!=labels['factory.probe_image']):
                    return codex_usage.unknown('probe_contract_unsafe')
                return codex_usage.validate_result(result,monitored=LIMIT_CODEX_BUCKETS,minimum=LIMIT_MIN_REMAINING_PERCENT,
                    now=time.time(),started=int(labels.get('factory.created_at','0')),timeout=LIMIT_CHECK_TIMEOUT_SEC)
            return result
    except (EngineError, ApiError, KeyError, ValueError, TypeError, OverflowError, RecursionError):
        pass
    return {'status': 'unknown', 'reason': 'probe_incomplete_or_failed'}


def claude_worker_image():
    metadata=engine('GET','/images/'+quote(worker_image('claude'),safe='')+'/json')
    if not isinstance(metadata,dict):raise ApiError(409,'Invalid Claude worker image metadata')
    config=metadata.get('Config');image_id=metadata.get('Id')
    labels=config.get('Labels') if isinstance(config,dict) else None
    if (not isinstance(labels,dict) or labels.get('factory.claude-usage-contract')!='1'
            or not isinstance(image_id,str) or not 0<len(image_id)<=128):
        raise ApiError(409,'Claude worker image lacks usage contract 1')
    return metadata


def codex_worker_image(reference=None):
    reference=reference or worker_image('codex')
    metadata=engine('GET','/images/'+quote(reference,safe='')+'/json')
    if not isinstance(metadata,dict):raise ApiError(409,'Invalid Codex worker image metadata')
    config=metadata.get('Config');identity=metadata.get('Id')
    labels=config.get('Labels') if isinstance(config,dict) else None
    if (not isinstance(identity,str) or not re.fullmatch(r'sha256:[a-f0-9]{64}',identity)
            or not isinstance(labels,dict) or labels.get('factory.codex.credential-policy')!='deny-auth-v1'):
        raise ApiError(409,'Codex image lacks immutable identity or managed credential policy')
    if reference.startswith('sha256:') and identity!=reference:
        raise ApiError(409,'Codex image identity mismatch')
    return metadata


def verify_codex_dispatch_image(info):
    labels=info['Config']['Labels'];job_id=labels['factory.job_id']
    record=read_workspace(job_id) or {};expected=record.get('codex_image_id')
    if (not isinstance(expected,str) or not re.fullmatch(r'sha256:[a-f0-9]{64}',expected)
            or labels.get('factory.codex_image')!=expected or info.get('Image')!=expected
            or labels.get('factory.request_hash',record.get('request_hash'))!=record.get('request_hash')
            or labels.get('factory.run_id')!=record.get('run_id')):
        raise ApiError(429,'Codex image/dispatch binding changed; retry preparation')
    codex_worker_image(expected)


def limit_snapshot(provider, profile, containers=None):
    if containers is None:
        containers = docker_list(probes=True)
    if not auth_ready(provider, profile):
        return {'provider': provider, 'profile': profile, 'status': 'missing_login',
                'fresh': False, 'reason': 'auth_invalid' if provider=='claude' else 'Login is not configured'}
    if probe_failure(provider,profile):
        return {'provider':provider,'profile':profile,'status':'unknown','fresh':False,
                'reason':'provider_unavailable'}
    matches = [c for c in containers if is_limit_probe(c)
               and c.get('Labels', {}).get('factory.provider') == provider
               and c.get('Labels', {}).get('factory.profile') == profile]
    matches.sort(key=lambda c: int(c.get('Labels', {}).get('factory.created_at', 0)), reverse=True)
    if not matches:
        return {'provider': provider, 'profile': profile, 'status': 'unknown',
                'fresh': False, 'reason': 'no_usage_report' if provider=='claude' else 'No limit check completed'}
    item = matches[0]
    if provider=='claude':
        labels=item['Labels'];generation=claude_auth_generation(profile)
        base={'provider':provider,'profile':profile,'fresh':False,
              'last_attempt_at':int(labels.get('factory.created_at','0')),
              'worker_image':labels.get('factory.probe_image')}
        if not generation or labels.get('factory.auth_generation')!=generation:
            return base|{'status':'unknown','reason':'profile_changed'}
        if labels.get('factory.claude-usage-contract')!='1':
            return base|{'status':'unknown','reason':'unsupported_cli_contract'}
        try:
            image=claude_worker_image()
            if labels.get('factory.probe_image')!=image['Id']:
                return base|{'status':'unknown','reason':'unsupported_cli_contract'}
        except (EngineError,ApiError):
            return base|{'status':'unknown','reason':'unsupported_cli_contract'}
        now=time.time();started=base['last_attempt_at']
        if item.get('State') in ACTIVE_STATES:
            return base|{'status':'checking','age_seconds':max(0,int(now-started))}
        result=_probe_result(item);checked=result.get('checked_at')
        # I/O can cross both TTL and reset boundaries. Never reuse its start time.
        now=time.time()
        if (not claude_usage.number(checked) or checked<started-2 or checked>now+2
                or checked>started+LIMIT_CHECK_TIMEOUT_SEC+17):
            return base|{'status':'unknown','reason':'probe_contract_unsafe'}
        # Recheck after reading logs; a concurrent login cannot bless old data.
        if generation!=claude_auth_generation(profile):
            return base|{'status':'unknown','reason':'profile_changed'}
        now=time.time()
        age=max(0,now-checked)
        resets=[w.get('resets_at') for b in result.get('buckets',{}).values() for w in b.get('windows',[])]
        expired=any(r is not None and r<=now for r in resets)
        return base|{'status':result['status'],'fresh':age<LIMIT_REFRESH_SEC and not expired,
                     'age_seconds':int(age),'checked_at':checked,'details':result,
                     'reason':'reset_expired' if expired else result.get('reason')}
    if provider=='codex':
        labels=item['Labels'];generation=auth_generation(provider,profile)
        base={'provider':provider,'profile':profile,'fresh':False,'contract_safe':False,
              'last_attempt_at':int(labels.get('factory.created_at','0'))}
        if not generation or labels.get('factory.auth_generation')!=generation:
            return base|{'status':'unknown','reason':'profile_changed'}
        if item.get('State') in ACTIVE_STATES:return base|{'status':'checking'}
        data=_probe_result(item)
        data=codex_usage.validate_result(data,monitored=LIMIT_CODEX_BUCKETS,minimum=LIMIT_MIN_REMAINING_PERCENT,
             now=time.time(),started=base['last_attempt_at'],timeout=LIMIT_CHECK_TIMEOUT_SEC)
        if generation!=auth_generation(provider,profile):return base|{'status':'unknown','reason':'profile_changed'}
        # Re-read time after all potentially blocking result/auth operations.
        now=time.time()
        reason=codex_usage.freshness(data,now=now,started=base['last_attempt_at'],
                                     timeout=LIMIT_CHECK_TIMEOUT_SEC,ttl=LIMIT_REFRESH_SEC)
        safe=data.get('contract_safe',False)
        if reason=='probe_contract_unsafe':safe=False
        return base|{'status':data['status'],'fresh':safe and reason is None,'contract_safe':safe,
            'checked_at':data.get('checked_at'),'details':data,
            'age_seconds':max(0,now-data['checked_at']) if codex_usage.timestamp(data.get('checked_at')) else None,
            'reason':reason or data.get('reason')}
    generation = auth_generation(provider, profile)
    if not generation or item['Labels'].get('factory.auth_generation') != generation:
        return {'provider':provider, 'profile':profile, 'status':'unknown', 'fresh':False, 'reason':'profile_changed'}
    age = max(0, time.time() - int(item['Labels'].get('factory.created_at', '0')))
    if item.get('State') in ACTIVE_STATES:
        return {'provider': provider, 'profile': profile, 'status': 'checking',
                'fresh': False, 'age_seconds': age}
    result = _probe_result(item)
    if generation != auth_generation(provider, profile):
        return {'provider':provider, 'profile':profile, 'status':'unknown', 'fresh':False, 'reason':'profile_changed'}
    age = max(0, time.time() - int(item['Labels'].get('factory.created_at', '0')))
    return {'provider': provider, 'profile': profile, 'status': result['status'],
            'fresh': age < LIMIT_REFRESH_SEC, 'age_seconds': age,
            'checked_at': result.get('checked_at'), 'details': result}


def limit_availability(provider, role, containers=None):
    if provider not in PROVIDERS or role not in ROLES or role == 'smoke':
        raise ApiError(400, 'Invalid provider/role for quota check')
    profile = login_profile(provider, role)
    if not LIMIT_ENABLED:
        return {'available': True, 'status': 'disabled', 'provider': provider,
                'profile': profile, 'reason': 'Quota monitoring is disabled'}
    snapshot = limit_snapshot(provider, profile, containers)
    if snapshot['status'] == 'available' and snapshot['fresh']:
        available = True
    elif snapshot['status'] in ('missing_login', 'exhausted'):
        available = False
    elif snapshot['status'] == 'checking':
        available = False
    else:
        available = (provider!='claude' and LIMIT_UNKNOWN_POLICY == 'allow' and snapshot['status'] == 'unknown'
                     and (provider!='codex' or snapshot.get('contract_safe') is True and snapshot['fresh']))
        # A stale positive observation does not qualify, even with allow policy.
    return {'available': available, **snapshot,
            'reason': snapshot.get('reason') or snapshot.get('details', {}).get('reason', '')}


def probe_failure(provider,profile, *, write=False, attempt=None):
    root=WORKSPACE_ROOT/'.limit-errors'
    path=root/(provider+'-'+profile+'.json')
    generation=auth_generation(provider,profile)
    if write:
        if attempt is not None and (attempt != PROBE_ATTEMPTS.get((str(WORKSPACE_ROOT),provider,profile))
                                    or attempt['generation'] != generation):
            return
        value={'at':time.time(),'generation':generation, 'attempt':attempt['id'] if attempt else None}
        PROBE_FAILURES[(str(WORKSPACE_ROOT),provider,profile)]=value
        try:
            root.mkdir(mode=0o700,exist_ok=True)
            temporary=path.with_suffix('.'+uuid.uuid4().hex+'.tmp')
            temporary.write_text(json.dumps(value))
            temporary.replace(path)
        except OSError:
            LOG.warning('Cannot persist quota failure cooldown')
        return
    try:
        value=PROBE_FAILURES.get((str(WORKSPACE_ROOT),provider,profile))
        if value is None:value=json.loads(path.read_text())
        return (value.get('generation')==generation and claude_usage.timestamp(value.get('at'))
                and 0<=time.time()-value['at']<LIMIT_REFRESH_SEC)
    except (OSError,ValueError,TypeError,AttributeError):return False


def probe_due(provider,profile,current):
    if probe_failure(provider,profile):return False
    state=limit_snapshot(provider,profile,current)
    if state['fresh'] or state['status']=='checking':return False
    attempts=[int(c['Labels'].get('factory.created_at',0)) for c in current
              if is_limit_probe(c) and c['Labels'].get('factory.provider')==provider
              and c['Labels'].get('factory.profile')==profile]
    return not (state['status']=='unknown'
                and state.get('reason') not in ('profile_changed','unsupported_cli_contract')
                and attempts and time.time()-max(attempts)<LIMIT_REFRESH_SEC)


def quota_containers():
    # Active model containers and completed probes require different Docker filters.
    items=docker_list(active=True)+docker_list(probes=True)
    return list({c.get('Id') or c.get('Labels',{}).get('factory.job_id'):c for c in items}.values())


def _start_limit_probe(provider, profile, existing=None, *, automatic=False):
    if provider not in PROVIDERS or profile not in AUTH_PROFILES:
        raise ApiError(400, 'Invalid provider/profile')
    with CREATE_LOCK:
        attempt = {'id':uuid.uuid4().hex, 'generation':auth_generation(provider,profile)}
        PROBE_ATTEMPTS[(str(WORKSPACE_ROOT),provider,profile)] = attempt
        try:
            return _prepare_limit_probe(provider, profile, automatic=automatic)
        except (ApiError,EngineError,OSError,ValueError,TypeError,AttributeError) as exc:
            if not isinstance(exc,ApiError) or exc.code != 429:
                # Commit failure before releasing the creation lock, and only
                # for the login revision with which this attempt began.
                probe_failure(provider,profile,write=True,attempt=attempt)
            raise


def _prepare_limit_probe(provider, profile, *, automatic=False):
    if not auth_ready(provider, profile):
        raise ApiError(409, 'Login missing for requested quota profile')
    current = quota_containers()
    for item in current:
        if item.get('Labels',{}).get('factory.role') == 'checkout':
            reconcile_checkout(item['Labels']['factory.job_id'])
    retire_pending_claude(provider,profile,current)
    current=quota_containers()
    if automatic and not probe_due(provider,profile,current):
        return None
    active_probes = [item for item in current if is_limit_probe(item)
                     and item['State'] in ACTIVE_STATES]
    if len(active_probes) >= LIMIT_MAX_PROBES:
        raise ApiError(429, 'Maximum concurrent quota checks reached')
    if any(item['State'] in ACTIVE_STATES
           and item['Labels'].get('factory.provider') == provider
           and item['Labels'].get('factory.profile') == profile
           for item in current) or any(entry.get('factory.provider') == provider and entry.get('factory.profile') == profile
                                      for entry in PREPARING_JOBS.values()):
        raise ApiError(429, 'Login profile is currently busy')
    generation=auth_generation(provider,profile)
    image=worker_image(provider)
    metadata=None
    if provider in ('claude','codex'):
        metadata=claude_worker_image() if provider=='claude' else codex_worker_image()
        if not generation:raise ApiError(409,'Quota login generation missing')
    job_id = uuid.uuid4().hex[:20]
    labels = {
        'factory.managed': 'true', 'factory.owner': OWNER,
        'factory.job_id': job_id, 'factory.role': 'limit-check',
        'factory.provider': provider, 'factory.profile': profile,
        'factory.created_at': str(int(time.time())),
        'factory.auth_generation': generation,
        'factory.timeout': str(LIMIT_CHECK_TIMEOUT_SEC + 15),
    }
    if provider=='claude':
        labels.update({'factory.auth_generation':generation,'factory.claude-usage-contract':'1',
                       'factory.probe_image':metadata['Id']})
    if provider=='codex':labels['factory.probe_image']=metadata['Id']
    workspace=WORKSPACE_ROOT/job_id
    try:
        workspace.mkdir(mode=0o750)
        save_workspace(job_id,{'created':int(labels['factory.created_at']),
            'timeout':LIMIT_CHECK_TIMEOUT_SEC+15,'requires_ack':False})
        prepare_job_auth(provider,profile,workspace)
        if generation!=auth_generation(provider,profile):
            raise ValueError('profile_changed')
    except (OSError,ValueError):
        delete_workspace(job_id)
        raise ApiError(409,'Cannot safely prepare quota probe profile/workspace')
    config = {
        'Image': metadata['Id'] if metadata else worker_image(provider),
        'Entrypoint': ['python3', '/opt/factory/limits.py'],
        'Env': [f'FACTORY_LIMIT_PROVIDER={provider}', 'HOME=/auth',
                'CODEX_HOME=/auth', 'CLAUDE_CONFIG_DIR=/auth/.claude',
                'XDG_CACHE_HOME=/tmp/.cache', 'DISABLE_AUTOUPDATER=1',
                f'FACTORY_LIMIT_CHECK_TIMEOUT_SEC={LIMIT_CHECK_TIMEOUT_SEC}',
                f'FACTORY_LIMIT_MIN_REMAINING_PERCENT={LIMIT_MIN_REMAINING_PERCENT}',
                f'FACTORY_LIMIT_CODEX_BUCKETS={LIMIT_CODEX_BUCKETS}',
                'GEMINI_TELEMETRY_ENABLED=false', 'GEMINI_CLI_TRUST_WORKSPACE=true'],
        'Labels': labels, 'User': '1000:1000',
        'WorkingDir': '/tmp', 'Tty': True, 'OpenStdin': False,
        'HostConfig': {'NetworkMode': NETWORK_MODE,
            'Mounts': [{'Type': 'bind',
                        'Source': str(HOST_WORKSPACE_ROOT / '.login-seeds' / job_id),
                        'Target': '/login-seed', 'ReadOnly': True}],
            'Memory': min(MEMORY_MB, 1024) * 1024 * 1024,
            'NanoCpus': int(min(CPUS, 1.0) * 1e9),
            'PidsLimit': 128, 'ReadonlyRootfs': True,
            'CapDrop': ['ALL'], 'SecurityOpt': ['no-new-privileges'],
            'Tmpfs': {'/tmp': 'rw,nosuid,noexec,size=96m','/auth':'rw,nosuid,noexec,size=16m,uid=1000,gid=1000'},
            'AutoRemove': False,
            'LogConfig': {'Type': 'json-file', 'Config': {'max-size': '2m', 'max-file': '1'}}},
    }
    ctr=None
    try:
        ctr=engine('POST','/containers/create?'+urlencode({'name':job_name(job_id)}),config)
        if generation!=auth_generation(provider,profile):
            raise ApiError(409,'Login changed before quota probe start')
        if provider=='codex':
            actual=engine('GET',f'/containers/{ctr["Id"]}/json')
            if actual.get('Image')!=metadata['Id']:raise ApiError(409,'Quota probe image changed')
            if generation!=auth_generation(provider,profile):raise ApiError(409,'Quota probe login changed')
        engine('POST',f'/containers/{ctr["Id"]}/start')
    except Exception:
        try:
            if ctr:engine('DELETE',f'/containers/{ctr["Id"]}?force=true&v=true')
            else:
                try:orphan=inspected(job_id)
                except ApiError as missing:
                    if missing.code!=404:raise
                else:engine('DELETE',f'/containers/{orphan["Id"]}?force=true&v=true')
        finally:delete_workspace(job_id)
        raise
    PROBE_FAILURES.pop((str(WORKSPACE_ROOT),provider,profile),None)
    (WORKSPACE_ROOT/'.limit-errors'/(provider+'-'+profile+'.json')).unlink(missing_ok=True)
    return {'job_id': job_id, 'provider': provider, 'profile': profile,
            'status': 'checking', 'container_id': ctr['Id'][:12]}


def refresh_limits():
    """Launch at most LIMIT_MAX_PROBES for stale profiles, no model prompts."""
    if not LIMIT_ENABLED:
        return {'enabled': False, 'started': [], 'reason': 'Quota monitoring disabled'}
    current = docker_list(probes=True)
    profiles = sorted({(provider, login_profile(provider, role))
                       for provider in PROVIDERS for role in ROLES if role != 'smoke'})
    def last_attempt(pair):
        return max((int(c.get('Labels',{}).get('factory.created_at',0)) for c in current
            if is_limit_probe(c) and (c['Labels'].get('factory.provider'),c['Labels'].get('factory.profile'))==pair),default=0)
    profiles.sort(key=lambda pair:(last_attempt(pair),pair))
    started, skipped = [], []
    for provider, profile in profiles:
        try:
            if not probe_due(provider,profile,current):
                skipped.append({'provider':provider,'profile':profile,'reason':'not_due'})
                continue
            job = _start_limit_probe(provider, profile, automatic=True)
            if job is not None:started.append(job)
            else:skipped.append({'provider':provider,'profile':profile,'reason':'not_due'})
        except (ApiError,EngineError,OSError,ValueError,TypeError,AttributeError) as exc:
            # EngineUnavailable deliberately propagates: connectivity is global.
            transient=isinstance(exc,ApiError) and exc.code==429
            skipped.append({'provider':provider,'profile':profile,
                            'reason':'busy_or_capacity' if transient else 'profile_unavailable'})
    return {'enabled': True, 'started': started, 'skipped': skipped}


def all_limits():
    current = docker_list(probes=True)
    profiles = sorted({(provider, login_profile(provider, role))
                       for provider in PROVIDERS for role in ROLES if role != 'smoke'})
    return {'enabled': LIMIT_ENABLED, 'unknown_policy': LIMIT_UNKNOWN_POLICY,
            'claude_unknown_policy':'block',
            'profile_warning':'Claude profiles on the same subscription share quota; do not add percentages.',
            'refresh_seconds': LIMIT_REFRESH_SEC,
            'profiles': [limit_snapshot(provider, profile, current)
                         for provider, profile in profiles]}


def workspace_metadata(job_id):
    root = WORKSPACE_ROOT / '.factory-manager'
    root.mkdir(mode=0o700, exist_ok=True)
    return root / (job_id + '.json')


def read_workspace(job_id):
    try:
        record=json.loads(workspace_metadata(job_id).read_text(encoding='utf-8'))
        if not isinstance(record,dict):raise ApiError(503,'Workspace metadata unavailable')
        if record.get('preparation_cancelled') and cancellation(job_id) is None:
            queue_cancellation(job_id,{'version':1,'job_id':job_id,
                'run_id':record.get('run_id'),'request_hash':record.get('request_hash'),
                'cancelled_at':time.time(),'terminal_status':'failed','completed_before_cancel':False})
        return record
    except FileNotFoundError:
        return None


def durable_json(target, data):
    temporary = target.with_name(target.name+'.'+uuid.uuid4().hex+'.tmp')
    try:
        fd = os.open(temporary, os.O_WRONLY|os.O_CREAT|os.O_EXCL, 0o600)
        with os.fdopen(fd,'w') as stream:
            json.dump(data,stream);stream.flush();os.fsync(stream.fileno())
        os.replace(temporary,target)
        directory = os.open(target.parent,os.O_RDONLY|os.O_DIRECTORY)
        try:os.fsync(directory)
        finally:os.close(directory)
    finally:
        temporary.unlink(missing_ok=True)


def save_workspace(job_id, data):
    durable_json(workspace_metadata(job_id),data)


CANCELLATION_INITIALIZED=set()
CANCELLATION_STORAGE_FAILURE=set()
CANCELLATION_LOGS={}
CANCELLATION_CURSOR={}
CANCELLATION_RETRY={}
CLEANUP_STATES=('cancellation_recorded','cleanup_pending','cleanup_in_progress','cleanup_completed','cleanup_failed')


class CancellationError(ApiError):
    def __init__(self,reason, *, global_storage=False):
        super().__init__(503,'Cancellation metadata unavailable: '+reason)
        self.reason=reason
        self.global_storage=global_storage


def cancellation_directory(name='.factory-cancellations'):
    try:
        if not WORKSPACE_ROOT.is_dir():raise OSError('Workspace mount unavailable')
        root=WORKSPACE_ROOT/name
        if root.is_symlink():raise OSError('Unsafe metadata directory')
        root.mkdir(mode=0o700,exist_ok=True)
        # Test directory accessibility independently of any one record.
        with os.scandir(root) as entries:next(entries,None)
        return root
    except OSError:raise CancellationError('storage_unavailable',global_storage=True) from None


def cancellation_path(job_id):
    if not JOB_ID.fullmatch(job_id):raise ApiError(400,'Invalid job ID')
    return cancellation_directory()/(job_id+'.json')


def cleanup_path(job_id):
    if not JOB_ID.fullmatch(job_id):raise ApiError(400,'Invalid job ID')
    return cancellation_directory('.factory-cancellation-cleanup')/(job_id+'.json')


def cancellation_diagnostic(job_id,reason):
    key=(str(WORKSPACE_ROOT),job_id,reason);now=time.time()
    if now-CANCELLATION_LOGS.get(key,float('-inf'))>=300:
        LOG.error('cancellation_recovery job_id=%s code=%s',job_id,reason)
        if len(CANCELLATION_LOGS)>4096:CANCELLATION_LOGS.clear()
        CANCELLATION_LOGS[key]=now


def validate_cancellation(value,job_id):
    if not isinstance(value,dict):raise CancellationError('corrupted')
    if type(value.get('version')) is not int or value['version'] not in (1,2):
        raise CancellationError('unsupported_version')
    required={'job_id','run_id','request_hash','cancelled_at','terminal_status','completed_before_cancel'}
    if (not required.issubset(value) or value['job_id']!=job_id
            or value['run_id'] is not None and (not isinstance(value['run_id'],str)
                or not re.fullmatch(r'[a-f0-9]{24}',value['run_id']) or value['run_id'][:20]!=job_id)
            or value['request_hash'] is not None and (not isinstance(value['request_hash'],str)
                or not re.fullmatch(r'[a-f0-9]{64}',value['request_hash']))):raise CancellationError('corrupted')
    if (not codex_usage.timestamp(value['cancelled_at']) or type(value['completed_before_cancel']) is not bool
            or value['terminal_status'] not in ('failed','succeeded')
            or not value['completed_before_cancel'] and value['terminal_status']!='failed'):
        raise CancellationError('corrupted')
    if value['version']==2 and (value.get('cleanup_status') not in CLEANUP_STATES
            or type(value.get('cleanup_attempts')) is not int or not 0<=value['cleanup_attempts']<=1000000
            or not codex_usage.timestamp(value.get('cleanup_updated_at'))
            or not codex_usage.timestamp(value.get('cleanup_retry_at'))):raise CancellationError('corrupted')
    try:record=json.loads(workspace_metadata(job_id).read_text())
    except FileNotFoundError:record=None
    except (OSError,ValueError,TypeError):raise CancellationError('identity_mismatch') from None
    if record is not None and (not isinstance(record,dict)
            or record.get('request_hash') not in (None,value['request_hash'])
            or record.get('run_id') not in (None,value['run_id'])):raise CancellationError('identity_mismatch')
    return value


def cancellation(job_id):
    if str(WORKSPACE_ROOT) in CANCELLATION_STORAGE_FAILURE:
        raise CancellationError('storage_unavailable',global_storage=True)
    path=cancellation_path(job_id)
    try:
        # A journal is written first, so even a crash before ledger creation is safe.
        if not path.exists():path=cleanup_path(job_id)
        if path.stat().st_size>8192:raise CancellationError('corrupted')
        if path.is_symlink():raise CancellationError('corrupted')
        data=path.read_text()
        return validate_cancellation(json.loads(data),job_id)
    except FileNotFoundError:return None
    except CancellationError:raise
    except OSError:raise CancellationError('unreadable') from None
    except (ValueError,TypeError,RecursionError):raise CancellationError('corrupted') from None


def queue_cancellation(job_id,decision):
    value={**decision,'version':2,'cleanup_status':'cleanup_pending','cleanup_attempts':0,
           'cleanup_updated_at':time.time(),'cleanup_retry_at':0}
    durable_json(cleanup_path(job_id),value)
    durable_json(cancellation_path(job_id),value)
    return value


def finish_cleanup_index(job_id):
    path=cleanup_path(job_id);path.unlink(missing_ok=True)
    fd=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(fd)
    finally:os.close(fd)
    CANCELLATION_RETRY.pop((str(WORKSPACE_ROOT/'.factory-cancellations'),job_id),None)


def cleanup_cancelled(job_id):
    decision=cancellation(job_id)
    if decision is None:return None
    if decision['version']==1:decision=queue_cancellation(job_id,decision)
    if not cleanup_path(job_id).exists():durable_json(cleanup_path(job_id),decision)
    decision={**decision,'cleanup_status':'cleanup_in_progress',
              'cleanup_attempts':min(1000000,decision['cleanup_attempts']+1),'cleanup_updated_at':time.time()}
    durable_json(cancellation_path(job_id),decision)
    try:
        info=_cleanup_cancelled_resources(job_id,decision)
        state='cleanup_pending' if job_id in PREPARING_JOBS else 'cleanup_completed'
        decision.update(cleanup_status=state,cleanup_updated_at=time.time(),cleanup_retry_at=time.time()+15 if state=='cleanup_pending' else 0)
        durable_json(cancellation_path(job_id),decision)
        if state=='cleanup_completed':finish_cleanup_index(job_id)
        return info
    except (ApiError,EngineError,OSError) as exc:
        decision.update(cleanup_status='cleanup_failed',cleanup_updated_at=time.time(),
                        cleanup_retry_at=time.time()+min(300,2**min(8,decision['cleanup_attempts'])))
        try:durable_json(cancellation_path(job_id),decision)
        except OSError:cancellation_diagnostic(job_id,'cleanup_state_write_failed')
        raise exc


def recover_cancellations(*,startup=False):
    root=cancellation_directory();queue=cancellation_directory('.factory-cancellation-cleanup')
    try:
        health=root/'.storage-check'
        durable_json(health,{'version':1});health.unlink()
        CANCELLATION_STORAGE_FAILURE.discard(str(WORKSPACE_ROOT))
    except OSError:
        CANCELLATION_STORAGE_FAILURE.add(str(WORKSPACE_ROOT))
        raise CancellationError('storage_unavailable',global_storage=True) from None
    # One legacy migration scan per manager lifetime/root, never each sweep.
    initial=startup or str(root) not in CANCELLATION_INITIALIZED
    if initial:
        for path in root.glob('*.json'):
            jid=path.stem
            if not JOB_ID.fullmatch(jid):continue
            try:
                value=cancellation(jid)
                if value['version']==1:queue_cancellation(jid,value)
                elif value['cleanup_status']!='cleanup_completed' and not cleanup_path(jid).exists():
                    durable_json(cleanup_path(jid),value)
            except (ApiError,OSError) as exc:
                if getattr(exc,'global_storage',False):raise
                durable_json(cleanup_path(jid),{'blocked_record':True})
                cancellation_diagnostic(jid,getattr(exc,'reason','record_unavailable'))
        for path in workspace_metadata('unused').parent.glob('*.json'):
            if not JOB_ID.fullmatch(path.stem):continue
            try:read_workspace(path.stem)
            except (ApiError,OSError,ValueError,TypeError) as exc:
                if getattr(exc,'global_storage',False):raise
                cancellation_diagnostic(path.stem,getattr(exc,'reason','workspace_unavailable'))
        CANCELLATION_INITIALIZED.add(str(root))
    # Only unfinished decisions are indexed. Bounded fair batches and persisted cooldowns.
    paths=sorted(queue.glob('*.json'));cursor=CANCELLATION_CURSOR.get(str(root),'')
    paths=[p for p in paths if p.stem>cursor]+[p for p in paths if p.stem<=cursor]
    for path in paths[:128]:
        jid=path.stem;CANCELLATION_CURSOR[str(root)]=jid
        if not JOB_ID.fullmatch(jid):continue
        retry_key=(str(root),jid)
        if not initial and CANCELLATION_RETRY.get(retry_key,0)>time.time():continue
        try:
            with CREATE_LOCK:
                value=cancellation(jid)
                if value is None:continue
                if value.get('cleanup_status')=='cleanup_completed':finish_cleanup_index(jid);continue
                if not initial and value.get('cleanup_retry_at',0)>time.time():continue
                cleanup_cancelled(jid)
        except (ApiError,EngineError,OSError) as exc:
            if getattr(exc,'global_storage',False):raise
            CANCELLATION_RETRY[retry_key]=time.time()+60
            cancellation_diagnostic(jid,getattr(exc,'reason','cleanup_failed'))


def assert_not_cancelled(job_id, run_id=None, fingerprint=None):
    decision=cancellation(job_id)
    record=read_workspace(job_id)
    # Old checkout-only cancellations remain fail closed, even before migration.
    if decision or record and record.get('preparation_cancelled'):
        if decision and (run_id is not None and decision.get('run_id')!=run_id
                         or fingerprint is not None and decision.get('request_hash') not in (None,fingerprint)):
            raise ApiError(409,'Job ID belongs to another cancelled dispatch')
        raise ApiError(409,'Dispatch was cancelled; use a new run ID for a new job')


def cancelled_status(job_id, decision):
    return {'job_id':job_id,'status':decision.get('terminal_status','failed'),
            'provider':decision.get('provider'),'role':decision.get('role'),'stage':decision.get('stage','model'),
            'cancelled':not decision.get('completed_before_cancel',False),
            'cancellation_recorded':True,'cleanup_status':decision.get('cleanup_status','cleanup_pending'),
            'result':{'status':'error','summary':'Job cancelled'} if not decision.get('completed_before_cancel') else None}


def clear_job_seed(job_id):
    seed=WORKSPACE_ROOT/'.login-seeds'/job_id
    if seed.is_symlink():seed.unlink()
    elif seed.is_dir():shutil.rmtree(seed)


def _cleanup_cancelled_resources(job_id,decision):
    for candidate in (checkout_info(job_id),):
        if candidate and decision and decision.get('request_hash') is not None:
            labels=candidate['Config']['Labels']
            if labels.get('factory.request_hash',decision['request_hash'] if decision.get('run_id') is None else None)!=decision['request_hash']:
                raise ApiError(409,'Cancellation checkout identity mismatch')
    if job_id in PREPARING_JOBS:CANCELLED_PREPARATIONS.add(job_id)
    delete_checkout(job_id)
    try:info=inspected(job_id)
    except ApiError as exc:
        if exc.code!=404:raise
        info=None
    if info is not None:
        labels=info['Config']['Labels']
        if decision and decision.get('request_hash') is not None and (
                labels.get('factory.request_hash',decision['request_hash'] if decision.get('run_id') is None else None)!=decision['request_hash']
                or decision.get('run_id') is not None and labels.get('factory.run_id')!=decision['run_id']):
            raise ApiError(409,'Cancellation model identity mismatch')
        state=info['State']['Status']
        if state=='created':
            engine('DELETE',f'/containers/{info["Id"]}?force=true&v=true');info=None
        elif state in ('running','restarting','paused'):
            if state=='paused':engine('POST',f'/containers/{info["Id"]}/unpause')
            engine('POST',f'/containers/{info["Id"]}/stop?t=3')
            info=inspected(job_id)
            if info['State']['Status'] in ACTIVE_STATES:raise ApiError(503,'Cancellation cleanup incomplete')
    clear_job_seed(job_id)
    if info is None:clear_pending_workspace(job_id)
    return info


def cancel_job(job_id):
    with CREATE_LOCK:
        decision=cancellation(job_id)
        record=read_workspace(job_id)
        decision=decision or cancellation(job_id)
        try:info=inspected(job_id)
        except ApiError as exc:
            if exc.code!=404:raise
            info=None
        helper=checkout_info(job_id)
        labels=(info or helper or {}).get('Config',{}).get('Labels',PREPARING_JOBS.get(job_id,{}))
        if not decision:
            if not record and not labels:raise ApiError(404,'Job not found')
            fingerprint=(record or {}).get('request_hash',labels.get('factory.request_hash'))
            run_id=(record or {}).get('run_id',labels.get('factory.run_id'))
            if labels.get('factory.request_hash') and fingerprint!=labels['factory.request_hash']:
                raise ApiError(409,'Cancellation dispatch identity mismatch')
            completed=info is not None and info['State']['Status'] in ('exited','dead')
            decision={'version':1,'job_id':job_id,'run_id':run_id,'request_hash':fingerprint,
                      'cancelled_at':time.time(),'completed_before_cancel':completed,
                      'provider':labels.get('factory.provider'),'role':labels.get('factory.worker_role',labels.get('factory.role')),
                      'stage':'checkout' if helper is not None or job_id in PREPARING_JOBS else 'model',
                      'terminal_status':job_info(info,include_logs=False)['status'] if completed else 'failed'}
            # This decision survives all workspace/result/ack/retention deletion.
            # Tombstones are never automatically expired or removed by job APIs.
            queue_cancellation(job_id,decision)
        info=cleanup_cancelled(job_id)
        decision=cancellation(job_id)
        if info and decision.get('completed_before_cancel'):
            return job_info(info)|{'cancellation_recorded':True,'cancelled':False,'cleanup_status':decision['cleanup_status']}
        return (job_info(info) if info else {})|cancelled_status(job_id,decision)


def quarantine_root():
    target = WORKSPACE_ROOT / '.factory-quarantine'
    target.mkdir(mode=0o700, exist_ok=True)
    return target


def quarantine_workspace(job_id, record, now):
    seed=WORKSPACE_ROOT/'.login-seeds'/job_id
    if seed.is_symlink():
        seed.unlink()
    elif seed.is_dir():
        shutil.rmtree(seed)
    source = WORKSPACE_ROOT / job_id
    target = quarantine_root() / job_id
    if not target.exists():
        # Persist the reason before moving so recovery can finish after a crash.
        record.setdefault('quarantined_at', int(now))
        save_workspace(job_id, record)
        if source.is_symlink() or not source.is_dir():
            return
        source.rename(target)
        LOG.warning('Unacknowledged workspace moved to quarantine: %s', job_id)


def purge_quarantine(job_id):
    target = quarantine_root() / job_id
    if target.is_symlink():
        target.unlink()
    elif target.is_dir():
        shutil.rmtree(target)
    workspace_metadata(job_id).unlink(missing_ok=True)


def delete_workspace(job_id):
    if not JOB_ID.fullmatch(job_id):
        raise ValueError('Invalid workspace ID')
    seed=WORKSPACE_ROOT/'.login-seeds'/job_id
    if seed.is_symlink():
        seed.unlink()
    elif seed.is_dir():
        shutil.rmtree(seed)
    path = WORKSPACE_ROOT / job_id
    if path.is_symlink():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)
    workspace_metadata(job_id).unlink(missing_ok=True)


def acknowledge_workspace(job_id):
    with CREATE_LOCK:
        try:
            info = inspected(job_id)
        except ApiError as exc:
            if exc.code != 404:
                raise
        else:
            if job_info(info, include_logs=False)['status'] in ('running','pending'):
                raise ApiError(409, 'Cannot acknowledge an active workspace')
        record = read_workspace(job_id)
        if record and 'acknowledged' not in record:
            record['acknowledged'] = int(time.time())
            save_workspace(job_id, record)


def final_claude_start(info):
    """Final gate for never-started model containers, also used during recovery."""
    labels=info['Config']['Labels']
    if labels.get('factory.provider')!='claude' or labels.get('factory.role')=='smoke':return
    profile=labels.get('factory.profile');role=labels.get('factory.role')
    if (profile not in AUTH_PROFILES or role not in ROLES or login_profile('claude',role)!=profile
            or not auth_ready('claude',profile)
            or labels.get('factory.auth_generation')!=claude_auth_generation(profile)):
        raise ApiError(429,'Claude final admission: login changed; retry dispatch')
    image_id=claude_worker_image()['Id']
    if info.get('Image',info['Config'].get('Image'))!=image_id:
        raise ApiError(429,'Claude final admission: image changed; refresh quota and retry dispatch')
    admission=limit_availability('claude',role)
    if not admission['available'] or LIMIT_ENABLED and admission.get('worker_image')!=image_id:
        raise ApiError(429,'Claude final admission: quota unavailable; refresh quota and retry dispatch')
    if labels.get('factory.auth_generation')!=claude_auth_generation(profile):
        raise ApiError(429,'Claude final admission: login changed; retry dispatch')
    if claude_worker_image()['Id'] != image_id:
        raise ApiError(429,'Claude final admission: image changed; retry dispatch')
    if labels.get('factory.auth_generation') != claude_auth_generation(profile):
        raise ApiError(429,'Claude final admission: login changed; retry dispatch')
    # No blocking reads after this timestamp: enforce freshness and every reset
    # once more at the actual start boundary, not just at snapshot acquisition.
    if LIMIT_ENABLED:
        now = time.time()
        checked = admission.get('checked_at')
        windows = [window for bucket in admission.get('details',{}).get('buckets',{}).values()
                   for window in bucket.get('windows',[])]
        if (not claude_usage.number(checked) or not 0 <= now-checked < LIMIT_REFRESH_SEC
                or any(w.get('resets_at') is not None and w['resets_at'] <= now for w in windows)):
            raise ApiError(429,'Claude final admission: measurement expired; refresh quota and retry dispatch')


def discard_pending(info):
    job_id=info['Config']['Labels']['factory.job_id']
    record=read_workspace(job_id)
    labels=info['Config']['Labels']
    if not record and labels.get('factory.run_id') and labels.get('factory.request_hash'):
        record={'created':int(labels['factory.created_at']),'timeout':int(labels['factory.timeout']),
                'requires_ack':True,'request_hash':labels['factory.request_hash']}
        save_workspace(job_id,record)
    engine('DELETE',f'/containers/{info["Id"]}?force=true&v=true')
    clear_pending_workspace(job_id)


def clear_pending_workspace(job_id):
    # The durable reservation survives while temporary resources are removed.
    seed=WORKSPACE_ROOT/'.login-seeds'/job_id
    if seed.is_symlink():seed.unlink()
    elif seed.is_dir():shutil.rmtree(seed)
    workspace=WORKSPACE_ROOT/job_id
    if workspace.is_symlink():workspace.unlink()
    elif workspace.is_dir():shutil.rmtree(workspace)



def retire_pending_claude(provider,profile,current):
    for item in current:
        labels=item.get('Labels',{})
        if (item.get('State')!='created' or is_limit_probe(item)
                or labels.get('factory.provider')!=provider or labels.get('factory.profile')!=profile
                or labels.get('factory.role') not in ROLES or labels.get('factory.role')=='smoke'):continue
        info=inspected(labels['factory.job_id'])
        if info['State']['Status']!='created':continue
        try:final_model_start(info)
        except (ApiError,EngineError):discard_pending(info)


def final_model_start(info):
    labels = info['Config']['Labels']
    assert_not_cancelled(labels['factory.job_id'],labels.get('factory.run_id'),labels.get('factory.request_hash'))
    provider, role, profile = (labels.get('factory.provider'), labels.get('factory.role'), labels.get('factory.profile'))
    if RELEASE_WORKER_IMAGES:
        expected=worker_image(provider)
        if info.get('Image')!=expected:raise ApiError(429,'Container differs from approved release image')
        metadata=engine('GET','/images/'+quote(expected,safe='')+'/json')
        if not isinstance(metadata,dict) or metadata.get('Id')!=expected:raise ApiError(429,'Approved release image unavailable')
    if provider=='codex':
        verify_codex_dispatch_image(info)
    if role == 'smoke':
        return
    if provider == 'claude':
        return final_claude_start(info)
    if (provider not in PROVIDERS or role not in ROLES or profile != login_profile(provider,role)
            or not auth_ready(provider,profile)
            or labels.get('factory.auth_generation') != auth_generation(provider,profile)):
        raise ApiError(429,'Final admission: login changed; refresh quota and retry dispatch')
    admission = limit_availability(provider,role)
    if not admission['available'] or labels.get('factory.auth_generation') != auth_generation(provider,profile):
        raise ApiError(429,'Final admission: quota unavailable or login changed; retry dispatch')
    if provider=='codex':
        assert_not_cancelled(labels['factory.job_id'],labels.get('factory.run_id'),labels.get('factory.request_hash'))
        if labels.get('factory.auth_generation')!=auth_generation(provider,profile):
            raise ApiError(429,'Codex final admission: login changed')
        if LIMIT_ENABLED:
            reason=codex_usage.freshness(admission.get('details',{}),now=time.time(),
                started=admission.get('last_attempt_at'),timeout=LIMIT_CHECK_TIMEOUT_SEC,ttl=LIMIT_REFRESH_SEC)
            if not admission.get('contract_safe') or reason:
                raise ApiError(429,'Codex final admission: measurement expired or unsafe; refresh quota and retry')


def start_model_container(info, *, _locked=False):
    if not _locked:
        with CREATE_LOCK:return start_model_container(info,_locked=True)
    labels=info['Config']['Labels']
    assert_not_cancelled(labels['factory.job_id'],labels.get('factory.run_id'),labels.get('factory.request_hash'))
    if info['State']['Status']!='created':return
    try:
        final_model_start(info)
    except (ApiError,EngineError):
        # Release profile/capacity and all credential copies, keeping dispatch identity.
        discard_pending(info)
        raise
    engine('POST',f'/containers/{info["Id"]}/start')


def resume_job(job_id, run_id, fingerprint, *, _locked=False):
    if not _locked:
        with CREATE_LOCK:return resume_job(job_id,run_id,fingerprint,_locked=True)
    assert_not_cancelled(job_id,run_id,fingerprint)
    try:
        info = inspected(job_id)
    except ApiError as exc:
        if exc.code != 404:
            raise
        return None
    labels = info['Config']['Labels']
    if labels.get('factory.run_id') != run_id or labels.get('factory.request_hash') != fingerprint:
        raise ApiError(409, 'Job ID belongs to a different dispatch request')
    if job_info(info, include_logs=False)['status'] == 'pending':
        start_model_container(info,_locked=True)
        info = inspected(job_id)
    return job_info(info, include_logs=False)


def create_job(payload):
    if not isinstance(payload, dict):
        raise ApiError(400, 'JSON object expected')
    allowed = {'provider', 'role', 'task', 'repository', 'ref', 'timeout_seconds', 'structured_result',
               'run_id', 'commit', 'review_base', 'checkout_credential'}
    if set(payload) - allowed:
        raise ApiError(400, 'Unknown request fields; image/command/volumes are not accepted')
    provider = payload.get('provider', 'codex')
    if provider not in PROVIDERS:
        raise ApiError(400, f'provider must be one of: {", ".join(PROVIDERS)}')
    role = payload.get('role')
    if role not in ROLES:
        raise ApiError(400, f'role must be one of: {", ".join(ROLES)}')
    task = payload.get('task', '')
    if not isinstance(task, str) or len(task) > 12000 or '\x00' in task:
        raise ApiError(400, 'task must be a string of at most 12000 characters')
    if role != 'smoke' and not task.strip():
        raise ApiError(400, 'task is required for this role')
    profile = login_profile(provider, role) if role != 'smoke' else ''
    repo = check_repository(payload.get('repository', ''))
    sealed = payload.get('checkout_credential')
    if 'checkout_credential' in payload:
        if not repo:
            raise ApiError(400, 'Encrypted checkout credential requires a repository')
        try:
            registry_credentials.validate(sealed, repo)
        except registry_credentials.CredentialError as exc:
            raise ApiError(400, str(exc)) from None
    ref = check_ref(payload.get('ref', ''))
    commit = payload.get('commit', '')
    review_base = payload.get('review_base', '')
    for sha in (commit, review_base):
        if not isinstance(sha, str) or (sha and not re.fullmatch(r'[a-f0-9]{40}', sha)):
            raise ApiError(400, 'Invalid commit SHA')
    if (ref or commit) and not repo or ref and commit or review_base and (not commit or role != 'reviewer'):
        raise ApiError(400, 'Invalid repository checkout options')
    run_id = payload.get('run_id')
    if run_id is not None and (not isinstance(run_id, str) or not re.fullmatch(r'[a-f0-9]{24}', run_id)):
        raise ApiError(400, 'Invalid run ID')
    fingerprint = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    structured = payload.get('structured_result', False)
    if not isinstance(structured, bool):
        raise ApiError(400, 'structured_result must be a boolean')
    timeout = payload.get('timeout_seconds', DEFAULT_TIMEOUT)
    if isinstance(timeout, bool) or not isinstance(timeout, int) or not (10 <= timeout <= MAX_TIMEOUT):
        raise ApiError(400, f'timeout_seconds must be an integer between 10 and {MAX_TIMEOUT}')

    if not WORKSPACE_ROOT.is_dir():raise ApiError(500,'Agent workspace bind mount is not writable. Run sudo ./factory.sh repair-workspaces. Filesystem error: workspace root unavailable')

    with CREATE_LOCK:
        job_id = run_id[:20] if run_id else uuid.uuid4().hex[:20]
        if job_id in PREPARING_JOBS:
            raise ApiError(429,'Dispatch checkout is still in progress; poll status before retry')
        assert_not_cancelled(job_id,run_id,fingerprint)
        if repo:
            reconcile_checkout(job_id,run_id=run_id,fingerprint=fingerprint if run_id else None)
        if run_id:
            previous = resume_job(job_id, run_id, fingerprint,_locked=True)
            if previous is not None:
                return previous
        if (read_workspace(job_id) or {}).get('preparation_cancelled'):
            raise ApiError(409,'Dispatch checkout was cancelled')
        if profile and not auth_ready(provider, profile):
            raise ApiError(409, f'{provider} login missing for profile {profile}. '
                           f'Run ./factory.sh auth-login {provider} {profile} (or auth-import)')
        generation=auth_generation(provider,profile) if profile else None
        if provider=='claude' and profile and not generation:
            raise ApiError(409,'Claude login changed before quota admission')
        existing = docker_list(active=True)
        active = len({entry.get('Labels',{}).get('factory.job_id',entry.get('Id'))
                      for entry in existing if not is_limit_probe(entry) and entry.get('State') in ACTIVE_STATES}
                     | set(PREPARING_JOBS))
        if active >= MAX_CONCURRENT:
            raise ApiError(429, 'Maximum concurrent agent containers reached')
        # Refresh tokens are rotated in auth.json. Avoid concurrent writers
        # using the same login profile; use distinct profiles for parallel roles.
        if role != 'smoke':
            admission = limit_availability(provider, role)
            if not admission['available']:
                raise ApiError(429, f'Quota preflight blocked {provider}/{profile}: '
                               f'{admission["status"]}. Refresh quota status before dispatch.')
        if profile and (any(
            entry.get('State') in ACTIVE_STATES
            and entry.get('Labels', {}).get('factory.provider', 'codex') == provider
            and entry.get('Labels', {}).get('factory.profile', entry.get('Labels', {}).get('factory.codex_profile')) == profile
            for entry in existing
        ) or any(entry.get('factory.provider') == provider and entry.get('factory.profile') == profile
                 for entry in PREPARING_JOBS.values())):
            raise ApiError(429, f'{provider} profile {profile} is already in use; '
                           'use separate login profiles for parallel agents')
        isolated_review=provider=='claude' and role not in ('developer','tester','smoke')
        review_token=None
        if isolated_review:
            review_token=claude_review_token(profile)
            if not review_token:
                raise ApiError(409,f'Claude review requires a current OAuth access token. Renew with ./factory.sh auth-login claude {profile}')
        image = worker_image(provider)
        if provider=='claude' and role!='smoke':
            image=claude_worker_image()['Id']
        if provider == 'codex':
            image=codex_worker_image()['Id']
        labels = {
            'factory.managed': 'true',
            'factory.owner': OWNER,
            'factory.job_id': job_id,
            'factory.role': role,
            'factory.provider': provider,
            'factory.profile': profile,
            'factory.repository': repo,
            'factory.created_at': str(int(time.time())),
            'factory.timeout': str(timeout),
        }
        if profile:
            labels['factory.auth_generation']=generation
        if provider=='codex':labels['factory.codex_image']=image
        if run_id:
            labels.update({'factory.run_id':run_id,'factory.request_hash':fingerprint})
        if provider == 'codex':
            labels['factory.codex_profile'] = profile  # v3 active-session compatibility
        env = [
            f'FACTORY_AGENT_ROLE={role}',
            f'FACTORY_AGENT_PROVIDER={provider}',
            f'FACTORY_AGENT_TASK_B64={base64.b64encode(task.encode()).decode()}',
            f'FACTORY_AGENT_STRUCTURED_RESULT={str(structured).lower()}',
            f'FACTORY_AGENT_REPOSITORY={repo}',
            f'FACTORY_AGENT_REF={ref}',
            f'FACTORY_AGENT_COMMIT={commit}',
            f'FACTORY_AGENT_REVIEW_BASE={review_base}',
            f'FACTORY_CODEX_SANDBOX={CODEX_SANDBOX}',
            f'FACTORY_CLAUDE_PERMISSION_WRITE={CLAUDE_WRITE}',
            f'FACTORY_GEMINI_APPROVAL_WRITE={GEMINI_WRITE}',
        ]
        if role != 'smoke':
            env += [
                'HOME=/auth',
                'CODEX_HOME=/auth',
                'CLAUDE_CONFIG_DIR=/auth/.claude',
                'XDG_CACHE_HOME=/auth/.cache',
                'GIT_TERMINAL_PROMPT=0',
                'GIT_ASKPASS=/opt/factory/git-askpass.sh',
            ]
        if isolated_review:
            env.append(f'FACTORY_CLAUDE_REVIEW_ACCESS_TOKEN={review_token}')
        # Each job owns a host bind-mounted workspace; no anonymous Docker volumes.
        # The daemon sees HOST_WORKSPACE_ROOT; this manager container sees WORKSPACE_ROOT.
        workspace = WORKSPACE_ROOT / job_id
        try:
            reservation = read_workspace(job_id)
            if reservation and 'quarantined_at' in reservation:
                raise ApiError(410, 'Dispatch workspace is in quarantine')
            if reservation and (not run_id or reservation.get('request_hash') != fingerprint):
                raise ApiError(409, 'Workspace belongs to another dispatch')
            if not workspace.exists():
                count = sum(1 for entry in WORKSPACE_ROOT.iterdir() if JOB_ID.fullmatch(entry.name))
                if count >= MAX_WORKSPACES or shutil.disk_usage(WORKSPACE_ROOT).free < MIN_FREE_MB * 1024**2:
                    raise ApiError(429, 'Workspace capacity exhausted; check retained jobs and available disk space')
            if not reservation:
                save_workspace(job_id, {'created':int(labels['factory.created_at']), 'timeout': timeout,
                    'requires_ack': bool(run_id), 'request_hash':fingerprint, 'run_id':run_id})
            if workspace.is_symlink() or (workspace.exists() and not reservation):
                raise ApiError(409, 'Existing workspace has no matching reservation')
            if not workspace.exists():
                workspace.mkdir(mode=0o750)
                workspace.chmod(0o750)
                if os.geteuid() == 0:
                    os.chown(workspace, 1000, 1000)
        except OSError as exc:
            LOG.error('Workspace preparation denied at %s: %s', workspace, exc)
            try:
                workspace.rmdir()
            except OSError:
                pass
            raise ApiError(
                500,
                'Agent workspace bind mount is not writable. '
                'Run sudo ./factory.sh repair-workspaces and sudo ./factory.sh doctor. '
                f'Filesystem error: {exc.strerror or type(exc).__name__}'
            ) from exc
        if provider=='codex':
            record=read_workspace(job_id);record['codex_image_id']=image;record['run_id']=run_id
            save_workspace(job_id,record)
        mounts = [
            {'Type': 'bind', 'Source': str(HOST_WORKSPACE_ROOT / job_id),
             'Target': '/workspace', 'ReadOnly': False},
        ]
        if profile and not isolated_review:
            try:
                prepare_job_auth(provider,profile,workspace)
                if generation != auth_generation(provider,profile):
                    raise ValueError('login_changed')
            except (OSError,ValueError):
                clear_pending_workspace(job_id)
                raise ApiError(409,'Invalid login profile structure; renew the selected provider login')
            mounts.append({'Type':'bind','Source':str(HOST_WORKSPACE_ROOT/'.login-seeds'/job_id),
                           'Target':'/login-seed','ReadOnly':True})
        config = {
            'Image': image,
            'Env': env,
            'Labels': labels,
            'User': '1000:1000',
            'WorkingDir': '/workspace',
            'Tty': True,
            'OpenStdin': False,
            'HostConfig': {
                'NetworkMode': NETWORK_MODE,
                # Only the selected login bind directory is visible to the worker.
                # Writable because providers rotate OAuth refresh tokens.
                'Mounts': mounts,
                'Memory': MEMORY_MB * 1024 * 1024,
                'NanoCpus': int(CPUS * 1000000000),
                'PidsLimit': PIDS_LIMIT,
                'ReadonlyRootfs': True,
                'CapDrop': ['ALL'],
                'SecurityOpt': ['no-new-privileges'] + (['seccomp=' + json.dumps(
                    json.loads(Path(__file__).with_name('codex-seccomp.json').read_text()))]
                    if provider=='codex' and role!='smoke' else []),
                'Tmpfs': {'/tmp': 'rw,nosuid,noexec,size=256m','/auth':'rw,nosuid,noexec,size=16m,uid=1000,gid=1000'},
                'AutoRemove': False,
                'LogConfig': {'Type': 'json-file', 'Config': {'max-size': '10m', 'max-file': '2'}},
            },
        }
        if repo:
            # Persist the deterministic helper identity before the first Docker
            # mutation. Recovery never needs a returned container ID or token.
            record = read_workspace(job_id)
            record.update(checkout_name=job_name(job_id)+'-checkout', checkout_stage='creating')
            save_workspace(job_id,record)
            PREPARING_JOBS[job_id] = {**labels, 'factory.worker_role':role}
            CANCELLED_PREPARATIONS.discard(job_id)
            completed = False
            CREATE_LOCK.release()
            try:
                clone_token = GITHUB_TOKEN
                if sealed is not None:
                    try:
                        clone_token = registry_credentials.decrypt(sealed, repo)
                    except registry_credentials.CredentialError as exc:
                        raise ApiError(409,str(exc)) from None
                if job_id in CANCELLED_PREPARATIONS:
                    raise ApiError(409,'Checkout cancelled')
                checkout=dict(config)
                checkout['Env']=[item for item in env if not item.startswith(('FACTORY_CLAUDE_REVIEW_ACCESS_TOKEN=','HOME=','CODEX_HOME=','CLAUDE_CONFIG_DIR='))]
                checkout['Env'].append('FACTORY_CHECKOUT_ONLY=true')
                if clone_token:
                    checkout['Env'].append(f'FACTORY_GITHUB_TOKEN={clone_token}')
                checkout['HostConfig']={**config['HostConfig'],'Mounts':mounts[:1]}
                checkout['Labels']={**labels,'factory.role':'checkout','factory.worker_role':role}
                try:
                    with CREATE_LOCK:
                        assert_not_cancelled(job_id,run_id,fingerprint)
                        helper=engine('POST','/containers/create?'+urlencode({'name':job_name(job_id)+'-checkout'}),checkout)
                        if job_id in CANCELLED_PREPARATIONS or generation!=auth_generation(provider,profile) and profile:
                            raise ApiError(409,'Checkout cancelled or login changed')
                        if provider=='codex':
                            verify_codex_dispatch_image(engine('GET',f'/containers/{helper["Id"]}/json'))
                        engine('POST',f'/containers/{helper["Id"]}/start')
                    deadline=time.monotonic()+240
                    while True:
                        if job_id in CANCELLED_PREPARATIONS:
                            raise ApiError(409,'Checkout cancelled')
                        state=engine('GET',f'/containers/{helper["Id"]}/json')['State']
                        if state.get('Status') in ('exited','dead'):
                            if state.get('ExitCode')!=0:
                                raise ApiError(409,'Isolated repository checkout failed')
                            break
                        if time.monotonic()>=deadline:
                            raise ApiError(504,'Isolated repository checkout timed out')
                        time.sleep(0.25)
                finally:
                    # Even a lost Create response is cleaned up by its reserved
                    # name, after validating ownership and dispatch identity.
                    delete_checkout(job_id,run_id=run_id,fingerprint=fingerprint if run_id else None)
                completed = True
            finally:
                CREATE_LOCK.acquire()
                PREPARING_JOBS.pop(job_id,None)
                cancelled = job_id in CANCELLED_PREPARATIONS
                CANCELLED_PREPARATIONS.discard(job_id)
                if not completed or cancelled:
                    clear_pending_workspace(job_id)
            if cancelled:
                raise ApiError(409,'Checkout cancelled')
            record = read_workspace(job_id)
            if record:
                record['checkout_stage']='complete'
                save_workspace(job_id,record)
            config['Env']=[item for item in env if not item.startswith(('FACTORY_GITHUB_TOKEN=','GIT_ASKPASS='))]
            config['Env'].append('FACTORY_CHECKOUT_READY=true')
        if profile and generation!=auth_generation(provider,profile):
            seed=WORKSPACE_ROOT/'.login-seeds'/job_id
            if seed.is_dir():shutil.rmtree(seed)
            raise ApiError(409,'Login changed before job start')
        assert_not_cancelled(job_id,run_id,fingerprint)
        url = '/containers/create?' + urlencode({'name': job_name(job_id)})
        try:
            container = engine('POST', url, config)
        except EngineError as exc:
            if exc.code == 404:
                clear_pending_workspace(job_id)
                raise ApiError(503, f'Agent image missing: {image}. Run ./factory.sh build-agents') from exc
            raise
        start_model_container(engine('GET',f'/containers/{container["Id"]}/json'),_locked=True)
        LOG.info('Started provider=%s role=%s job=%s repo=%s', provider, role, job_id, repo or '(new)')
        return {'job_id': job_id, 'provider': provider, 'role': role, 'status': 'running',
                'status_url': f'/jobs/{job_id}', 'container_id': container['Id'][:12]}


def sweep_once():
    recover_cancellations()
    now = time.time()
    for container in streamed_containers():
        labels = container.get('Labels', {})
        job_id = labels.get('factory.job_id', '')
        if not JOB_ID.fullmatch(job_id):
            continue
        try:
            decision=cancellation(job_id)
            if decision and container.get('State') in ACTIVE_STATES:
                # A Docker create can become visible after a lost response and
                # completed cleanup. Re-arm only on actual newly observed work.
                if decision.get('cleanup_status')=='cleanup_completed':
                    with CREATE_LOCK:
                        queue_cancellation(job_id,decision)
                        cleanup_cancelled(job_id)
                continue
        except (ApiError,EngineError,OSError) as exc:
            if getattr(exc,'global_storage',False):raise
            cancellation_diagnostic(job_id,getattr(exc,'reason','cleanup_failed'))
            continue
        if labels.get('factory.role') == 'checkout':
            try:
                with CREATE_LOCK:
                    reconcile_checkout(job_id)
            except (ApiError,EngineError,OSError) as exc:
                LOG.warning('Checkout reconciliation failed for %s (%s)',job_id,type(exc).__name__)
            continue
        created = int(labels.get('factory.created_at', int(now)))
        timeout = int(labels.get('factory.timeout', DEFAULT_TIMEOUT))
        status = container.get('State')
        if status not in ('running','restarting','created','exited','dead'):
            continue
        if now - created <= min(120, timeout):
            continue
        try:
            with CREATE_LOCK:
                live = inspected(job_id)
                if live['Id']!=container['Id'] or live['State']['Status']!=status:
                    continue
                cid = live['Id']
                record = read_workspace(job_id)
                if (record and record['requires_ack'] and 'acknowledged' not in record
                        and status in ('exited','dead','created')
                        and now >= created + timeout + ACK_GRACE):
                    engine('DELETE', f'/containers/{cid}?v=true')
                    quarantine_workspace(job_id, record, now)
                elif status in ('running','restarting') and now - created > timeout:
                    engine('POST', f'/containers/{cid}/stop?t=3')
                elif status == 'created' and now - created > 120 and not (record and record['requires_ack']):
                    engine('DELETE', f'/containers/{cid}?v=true')
                    if record:
                        delete_workspace(job_id)
                elif status in ('exited','dead','created'):
                    expiry = (record.get('acknowledged', float('inf')) + RETENTION
                              if record and record['requires_ack'] else created + timeout + RETENTION)
                    if now > expiry:
                        engine('DELETE', f'/containers/{cid}?v=true')
                        if record:
                            delete_workspace(job_id)
        except (ApiError, EngineError, OSError) as exc:
            LOG.warning('Cleanup failed for job %s (%s)', job_id, type(exc).__name__)

    # Recover reservations left by an interrupted create or container deletion.
    for marker in workspace_metadata('unused').parent.glob('*.json'):
        job_id = marker.stem
        if not JOB_ID.fullmatch(job_id):
            continue
        try:
            with CREATE_LOCK:
                if job_id in PREPARING_JOBS:
                    continue
                record = read_workspace(job_id)
                if not record:
                    continue
                age_anchor = record['created'] + record['timeout']
                unacknowledged = record['requires_ack'] and 'acknowledged' not in record
                expiry = record.get('acknowledged', age_anchor) + (ACK_GRACE if unacknowledged else RETENTION)
                if now <= expiry:
                    continue
                try:
                    inspected(job_id)
                except ApiError as exc:
                    if exc.code != 404:
                        raise
                    workspace = WORKSPACE_ROOT / job_id
                    if 'quarantined_at' in record and (quarantine_root()/job_id).exists():
                        if now >= record['quarantined_at'] + QUARANTINE_RETENTION:
                            LOG.warning('Quarantine retention expired; removing workspace %s', job_id)
                            purge_quarantine(job_id)
                    elif unacknowledged and workspace.is_dir() and not workspace.is_symlink() and any(workspace.iterdir()):
                        quarantine_workspace(job_id, record, now)
                    else:
                        delete_workspace(job_id)
        except (ApiError,EngineError,OSError,ValueError,TypeError,KeyError) as exc:
            if getattr(exc,'global_storage',False):raise
            cancellation_diagnostic(job_id,getattr(exc,'reason','workspace_unavailable'))



def sweeper():
    while True:
        try:
            sweep_once()
        except CancellationError as exc:
            cancellation_diagnostic('global' if exc.global_storage else 'unknown',exc.reason)
        except Exception as exc:
            LOG.error('Sweeper error: %s', type(exc).__name__)
        time.sleep(15)


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def reply(self, code, content):
        payload = json.dumps(content, ensure_ascii=False).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(payload)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Connection', 'close')
        self.close_connection = True
        self.end_headers()
        self.wfile.write(payload)

    def authorized(self):
        header = self.headers.get('Authorization', '')
        if not hmac.compare_digest(header, f'Bearer {TOKEN}'):
            raise ApiError(401, 'Authorization: Bearer <token> required')

    def run_route(self, operation):
        try:
            if operation != 'health':
                self.authorized()
            result = self.dispatch()
            if result is not None:
                code, data = result
                self.reply(code, data)
        except ApiError as exc:
            self.reply(exc.code, {'error': exc.message})
        except EngineError as exc:
            LOG.warning('Docker request failed (HTTP %s)', exc.code)
            self.reply(502, {'error': 'Docker Engine failed'})
        except EngineUnavailable as exc:
            LOG.warning('Docker Engine unavailable: %s', exc)
            self.reply(503, {'error': 'Docker Engine unavailable'})
        except OSError as exc:
            LOG.warning('Local file access failed: %s', exc)
            self.reply(500, {'error': 'Local filesystem access failed',
                             'hint': 'Run sudo ./factory.sh doctor'})
        except Exception:
            LOG.exception('Unexpected server error')
            self.reply(500, {'error': 'Internal server error'})

    def read_json(self):
        value = self.headers.get('Content-Length')
        if value is None or not value.isdigit():
            raise ApiError(411, 'Content-Length required')
        length = int(value)
        if length > 65536:
            raise ApiError(413, 'Request too large')
        try:
            return json.loads(self.rfile.read(length))
        except (ValueError, UnicodeDecodeError):
            raise ApiError(400, 'Invalid JSON') from None

    def dispatch(self):
        url = urlsplit(self.path)
        path = url.path
        if self.command == 'GET' and path == '/health':
            ping = engine('GET', '/_ping', binary=True)
            return 200, {'service': 'factory-agent-manager', 'docker': ping.decode().strip(), 'status': 'ok'}
        if self.command == 'GET' and path == '/limits':
            return 200, all_limits()
        if self.command == 'POST' and path == '/limits/refresh':
            body = self.read_json()
            if body != {}:
                raise ApiError(400, 'Use an empty JSON body for quota refresh')
            return 200, refresh_limits()
        if self.command == 'POST' and path == '/limits/check':
            body = self.read_json()
            if not isinstance(body, dict) or set(body) - {'provider', 'role'}:
                raise ApiError(400, 'Only provider/role are accepted')
            provider = body.get('provider', 'codex')
            role = body.get('role', 'developer')
            if provider not in PROVIDERS or role not in ROLES or role == 'smoke':
                raise ApiError(400, 'Invalid provider or role')
            return 201, _start_limit_probe(provider, login_profile(provider, role))
        if self.command == 'GET' and path == '/limits/availability':
            query = parse_qs(url.query)
            provider, role = query.get('provider', ['codex'])[0], query.get('role', ['developer'])[0]
            return 200, limit_availability(provider, role)
        if self.command == 'GET' and path == '/roles':
            return 200, {
                'roles': list(ROLES), 'providers': list(PROVIDERS),
                'images': {provider: worker_image(provider)
                           for provider in PROVIDERS},
                'logins': {provider: {role: {'profile': login_profile(provider, role),
                                            'ready': auth_ready(provider, login_profile(provider, role))}
                                      for role in ROLES if role != 'smoke'}
                           for provider in PROVIDERS},
            }
        if self.command == 'POST' and path == '/jobs':
            return 201, create_job(self.read_json())
        if self.command == 'GET' and path == '/jobs':
            jobs = []
            for item in docker_list()[:200]:
                labels = item.get('Labels', {})
                jobs.append({'job_id': labels.get('factory.job_id'),
                             'role': labels.get('factory.role'),
                             'provider': labels.get('factory.provider', 'codex'),
                             'docker_status': item.get('State'), 'container_id': item['Id'][:12]})
            return 200, {'jobs': jobs}
        if self.command == 'GET' and path == '/jobs/quarantine':
            jobs = []
            for item in sorted(quarantine_root().iterdir(), key=lambda item: item.name):
                if JOB_ID.fullmatch(item.name):
                    record = read_workspace(item.name)
                    if record and 'quarantined_at' in record:
                        jobs.append({'job_id':item.name,'quarantined_at':record['quarantined_at']})
            return 200, {'jobs':jobs[:200], 'total':len(jobs)}
        match = re.fullmatch(r'/jobs/([^/]+)(/logs|/cancel|/acknowledge)?', path)
        if not match:
            raise ApiError(404, 'Endpoint not found')
        job_id, suffix = match.groups()
        if not JOB_ID.fullmatch(job_id):
            raise ApiError(400, 'Invalid job ID')
        if self.command == 'POST' and suffix == '/acknowledge':
            if self.read_json() != {}:
                raise ApiError(400, 'Use an empty JSON body for acknowledgement')
            acknowledge_workspace(job_id)
            return 200, {'job_id':job_id,'acknowledged':True}
        if self.command == 'DELETE' and not suffix:
            with CREATE_LOCK:
                if job_id in PREPARING_JOBS:
                    CANCELLED_PREPARATIONS.add(job_id)
                try:
                    info = inspected(job_id)
                except ApiError as exc:
                    if exc.code != 404 or (not read_workspace(job_id) and not (WORKSPACE_ROOT/job_id).exists()):
                        raise
                else:
                    engine('DELETE', f'/containers/{info["Id"]}?force=true&v=true')
                delete_checkout(job_id)
                record = read_workspace(job_id)
                if record and 'quarantined_at' in record:
                    purge_quarantine(job_id)
                delete_workspace(job_id)
            return 200, {'job_id': job_id, 'removed': True}
        if self.command == 'POST' and suffix == '/cancel':
            headers=getattr(self,'headers',None)
            if headers is not None and headers.get('Transfer-Encoding') is not None:
                raise ApiError(400,'Transfer-Encoding is not supported')
            body={} if headers is not None and headers.get('Content-Length') in (None,'0') else self.read_json()
            if body != {}:raise ApiError(400,'Use an empty JSON body for cancellation')
            return 200,cancel_job(job_id)
        try:
            info = inspected(job_id)
        except ApiError as exc:
            if exc.code == 404 and self.command == 'GET' and not suffix:
                pending = pending_checkout(job_id)
                if pending is not None:
                    return 200,pending
            raise
        if self.command == 'GET' and not suffix:
            return 200, job_info(info)
        if self.command == 'GET' and suffix == '/logs':
            return 200, {'job_id': job_id, 'logs': container_logs(info['Id'], 200)}
        raise ApiError(405, 'Method not allowed')

    def do_GET(self):
        self.run_route('health' if urlsplit(self.path).path == '/health' else 'api')

    def do_POST(self):
        self.run_route('api')

    def do_DELETE(self):
        self.run_route('api')

    def log_message(self, format, *args):
        LOG.info('%s %s', self.client_address[0], format % args)


def main():
    global HOST_AUTH_ROOT, HOST_WORKSPACE_ROOT
    if (len(TOKEN) < 32 or not re.fullmatch(r'[0-9a-fA-F]+', TOKEN) or
            NETWORK_MODE != EGRESS_NETWORK or
            not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}', EGRESS_NETWORK) or
            not HOST_AUTH_ROOT.is_absolute() or not HOST_WORKSPACE_ROOT.is_absolute() or
            str(HOST_AUTH_ROOT) == '/' or str(HOST_WORKSPACE_ROOT) == '/' or
            not WORKSPACE_ROOT.is_dir() or
            CODEX_SANDBOX not in ('read-only', 'workspace-write') or
            CLAUDE_WRITE != 'acceptEdits' or GEMINI_WRITE != 'auto_edit' or
            not re.fullmatch(r'[a-zA-Z0-9_-]{1,50}', OWNER) or
            any(profile not in AUTH_PROFILES
                for provider_profiles in ROLE_PROFILE.values()
                for profile in provider_profiles.values())):
        raise RuntimeError('Invalid manager configuration: check .env token, bind paths, egress network and sandbox')
    if (MAX_CONCURRENT < 1 or MAX_CONCURRENT > 16 or MEMORY_MB < 256 or
            MAX_WORKSPACES < MAX_CONCURRENT or MIN_FREE_MB < 0 or ACK_GRACE < 1 or QUARANTINE_RETENTION < 1 or
            PIDS_LIMIT < 32 or CPUS <= 0 or RETENTION < 60 or
            DEFAULT_TIMEOUT < 10 or MAX_TIMEOUT < DEFAULT_TIMEOUT or
            LIMIT_UNKNOWN_POLICY not in ('block', 'allow') or
            LIMIT_REFRESH_SEC < 30 or LIMIT_REFRESH_SEC > 86400 or
            LIMIT_CHECK_TIMEOUT_SEC < 8 or LIMIT_CHECK_TIMEOUT_SEC > 35 or
            LIMIT_MAX_PROBES < 1 or LIMIT_MAX_PROBES > 8 or
            LIMIT_MIN_REMAINING_PERCENT < 0 or LIMIT_MIN_REMAINING_PERCENT > 50 or
            not re.fullmatch(r'[a-zA-Z0-9_,.-]{1,128}', LIMIT_CODEX_BUCKETS)):
        raise RuntimeError('Invalid manager capacity/timeout configuration in .env')
    HOST_AUTH_ROOT, HOST_WORKSPACE_ROOT = daemon_mount_paths()
    LOG.info('Docker daemon bind mount roots resolved: auth=%s, workspaces=%s',
             HOST_AUTH_ROOT, HOST_WORKSPACE_ROOT)
    # Remove old credential-bearing helpers before accepting any new dispatch.
    recover_cancellations(startup=True)
    with CREATE_LOCK:
        for item in docker_list():
            jid=item.get('Labels',{}).get('factory.job_id','')
            try:
                if JOB_ID.fullmatch(jid):
                    decision=cancellation(jid)
                    if decision:
                        if item.get('State') in ACTIVE_STATES:
                            queue_cancellation(jid,decision)
                            cleanup_cancelled(jid)
                        continue
                if item.get('Labels',{}).get('factory.role') == 'checkout':reconcile_checkout(jid)
            except (ApiError,EngineError,OSError,ValueError,TypeError) as exc:
                if getattr(exc,'global_storage',False):raise
                cancellation_diagnostic(jid,getattr(exc,'reason','startup_recovery_failed'))
    threading.Thread(target=sweeper, daemon=True, name='job-sweeper').start()
    server = ThreadingHTTPServer(('0.0.0.0', MANAGER_PORT), Handler)
    LOG.info('Agent manager listening port=%s, owner=%s, max_concurrent=%s',
             MANAGER_PORT, OWNER, MAX_CONCURRENT)
    server.serve_forever()


if __name__ == '__main__':
    main()
