import json,subprocess,hashlib
from pathlib import Path
repo=Path('/mnt/e/github/factory');base=Path('/home/gerald/factory-systemabnahme/evidence/engineering-20261202-retest');host='unix:///home/gerald/factory-systemabnahme/daemon/docker.sock';rows=[]
for component in ('manager','registry','codex','claude','gemini','n8n','postgres'):
 def inspect(tag):return json.loads(subprocess.check_output(['docker','--host',host,'image','inspect','factory-retest-'+component+':'+tag],text=True))[0]
 a=inspect('locked');b=inspect('rebuild');assert a['Id']==b['Id'],component
 sources={'/app/server.py':'manager/server.py','/app/codex_usage.py':'manager/codex_usage.py'} if component=='manager' else {'/opt/factory/limits.py':'worker/limits.py','/opt/factory/codex_usage.py':'manager/codex_usage.py'} if component in ('codex','claude','gemini') else {}
 checked={}
 if sources:
  code='import json,hashlib; print(json.dumps({p:hashlib.sha256(open(p,"rb").read()).hexdigest() for p in '+repr(list(sources))+'}))'
  actual=json.loads(subprocess.check_output(['docker','--host',host,'run','--rm','--network','none','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--entrypoint','python3',a['Id'],'-c',code],text=True))
  expected={p:hashlib.sha256((repo/source).read_bytes()).hexdigest() for p,source in sources.items()};assert actual==expected,component;checked=actual
 rows.append({'component':component,'image':'factory-retest-'+component+':locked','image_id':a['Id'],'rebuild_image_id':b['Id'],'reproducible':True,'platform':a['Os']+'/'+a['Architecture'],'source_files_verified_sha256':checked})
(base/'reproducibility.json').write_text(json.dumps({'source_date_epoch':1795824000,'second_build_no_cache':True,'images':rows},indent=2)+'\n')
print('Seven final IDs reproduce without cache; all changed manager/worker runtime sources match the working tree.')
