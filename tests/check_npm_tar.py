"""Explicit isolated Docker regression: offline npm pack/install and tar/CLI APIs."""
import json,os,subprocess
if not os.environ.get('DOCKER_HOST'):raise SystemExit('Set an isolated DOCKER_HOST explicitly')
prefix=os.environ.get('FACTORY_TEST_IMAGE_PREFIX','factory-retest')
script=r'''set -eu
export HOME=/tmp/home npm_config_cache=/tmp/cache npm_config_userconfig=/dev/null npm_config_update_notifier=false
mkdir -p "$HOME" /tmp/pkg /tmp/project
node /opt/factory-security/npm-tar/test.cjs
printf '{"name":"factory-offline-canary","version":"1.0.0","main":"index.js"}\n' > /tmp/pkg/package.json
printf 'module.exports=42;\n' > /tmp/pkg/index.js
cd /tmp
npm pack /tmp/pkg --ignore-scripts --offline --json > /tmp/pack.json
npm install --prefix /tmp/project /tmp/factory-offline-canary-1.0.0.tgz --ignore-scripts --offline --no-audit --no-fund > /tmp/install.log
node -e 'if(require("/tmp/project/node_modules/factory-offline-canary")!==42)process.exit(1)'
npm ls --global --all --json > /tmp/npm-tree.json
find /opt/factory-deps /usr/local/lib/node_modules -path '*/tar/package.json' -print
npm --version
"$1" --version
'''
rows=[]
for provider in ('codex','claude','gemini'):
 image=prefix+'-'+provider+':locked'
 p=subprocess.run(['docker','run','--rm','--network','none','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--tmpfs','/tmp:rw,nosuid,noexec,size=256m','--entrypoint','sh',image,'-c',script,'factory-npm-test',provider],capture_output=True,text=True,timeout=120)
 row={'provider':provider,'passed':p.returncode==0,'exit_code':p.returncode,'stdout':p.stdout,'stderr':p.stderr,'real_provider_calls':0}
 rows.append(row)
print(json.dumps(rows,indent=2));assert all(r['passed'] for r in rows)
