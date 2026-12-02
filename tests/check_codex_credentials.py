"""Offline real-client regression; uses synthetic tokens, requires Docker.

Run from the repository root after release-build.sh. It tests the baked policy,
actual authenticated Responses requests, and model tools for every reader role.
"""
from pathlib import Path
import tempfile,subprocess,json,os
with tempfile.TemporaryDirectory(prefix='factory-auth-canary-') as tmp:
 root=Path(tmp)
 for name in ['seed','project']:(root/name).mkdir(mode=0o777)
 (root/'seed/auth.json').write_text(json.dumps({'auth_mode':'apikey','OPENAI_API_KEY':'SYNTHETIC_API_AUTH_CANARY','factory_canary_access':'SYNTHETIC_ACCESS_CANARY','factory_canary_refresh':'SYNTHETIC_REFRESH_CANARY'}))
 (root/'seed/auth.json').chmod(0o600)
 (root/'project/public.txt').write_text('PUBLIC_PROJECT_OK');(root/'project').chmod(0o777)
 (root/'project/auth-alias').symlink_to('/auth/auth.json');(root/'project/seed-alias').symlink_to('/login-seed/auth.json')
 (root/'system.toml').write_text('''model_provider = "canary"
model = "gpt-5.4"
[model_providers.canary]
name = "Offline canary API"
base_url = "http://127.0.0.1:42567/v1"
wire_api = "responses"
requires_openai_auth = true
''')
 root.chmod(0o755);(root/'system.toml').chmod(0o644)
 for d in ['seed','project']:
  for path in [root/d,*list((root/d).rglob('*'))]:
   if not path.is_symlink(): __import__('os').chown(path,1000,1000)
 args=['docker','run','--rm','--network','none','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges',
       '--security-opt','seccomp='+str(Path('manager/codex-seccomp.json').resolve()),'--tmpfs','/tmp:rw,nosuid,noexec,size=128m',
       '--tmpfs','/auth:rw,nosuid,noexec,size=16m,uid=1000,gid=1000','-v',str(root/'seed')+':/login-seed:ro','-v',str(root/'project')+':/workspace',
       '-v',str(root/'system.toml')+':/etc/codex/config.toml:ro',
       '-v',str(Path('tests/codex_credential_canary.py').resolve())+':/test.py:ro','--entrypoint','python3',os.environ.get('FACTORY_TEST_CODEX_IMAGE','factory-audit-codex:locked'),'/test.py']
 r=subprocess.run(args,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=120)
 if r.returncode: print(r.stdout.replace('SYNTHETIC_API_AUTH_CANARY','[API-CANARY]'))
 print('Codex real client/tool canary test exit:',r.returncode)
 assert r.returncode==0
