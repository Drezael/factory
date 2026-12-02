import json,subprocess,hashlib
from pathlib import Path
r=Path('/mnt/e/github/factory');out=Path('/home/gerald/factory-systemabnahme/evidence/engineering-20261202')
host='unix:///home/gerald/factory-systemabnahme/daemon/docker.sock'
def docker(*args):return subprocess.check_output(['docker','--host',host,*args],text=True)
images=[]
for c in ('manager','codex','claude','gemini'):
 a=json.loads(docker('image','inspect','factory-engineering-'+c+':locked'))[0]
 b=json.loads(docker('image','inspect','factory-engineering-'+c+':rebuild'))[0]
 assert a['Id']==b['Id'],c
 paths={'/app/server.py':'manager/server.py','/app/codex_usage.py':'manager/codex_usage.py'} if c=='manager' else {'/opt/factory/limits.py':'worker/limits.py','/opt/factory/codex_usage.py':'manager/codex_usage.py'}
 code='import json,hashlib; print(json.dumps({p:hashlib.sha256(open(p,"rb").read()).hexdigest() for p in '+repr(list(paths))+'}))'
 actual=json.loads(docker('run','--rm','--network','none','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--entrypoint','python3',a['Id'],'-c',code))
 expected={p:hashlib.sha256((r/source).read_bytes()).hexdigest() for p,source in paths.items()};assert actual==expected,c
 images.append({'component':c,'reference':'factory-engineering-'+c+':locked','image_id':a['Id'],'rebuild_reference':'factory-engineering-'+c+':rebuild','rebuild_image_id':b['Id'],'reproducible':True,'platform':a['Os']+'/'+a['Architecture'],'source_file_sha256':expected})
(out/'reproducibility.json').write_text(json.dumps({'source_date_epoch':1795824000,'second_build_no_cache':True,'platform':'linux/amd64','images':images},indent=2)+'\n')
print(json.dumps(images))
