import subprocess,json,sys
from pathlib import Path
phase=sys.argv[1];host='unix:///home/gerald/factory-systemabnahme/daemon/docker.sock';jobs=[]
for component in ('manager','codex','claude','gemini'):
 tag='factory-engineering-'+component+(':locked' if phase=='a' else ':rebuild')
 args=['docker','--host',host,'buildx','build','--builder','factory-engineering-20261202','--platform','linux/amd64','--build-arg','SOURCE_DATE_EPOCH=1795824000','--provenance=false','--output','type=docker,rewrite-timestamp=true','--tag',tag]
 if phase=='b':args+=['--no-cache']
 args+=['manager'] if component=='manager' else ['-f','worker/Dockerfile.'+component,'.']
 log=open('/tmp/factory-engineering-'+component+'-build-'+phase+'.log','w')
 jobs.append((component,subprocess.Popen(args,stdout=log,stderr=subprocess.STDOUT),log))
results={}
for component,p,log in jobs:results[component]=p.wait();log.close()
Path('/tmp/factory-engineering-build-'+phase+'-results.json').write_text(json.dumps(results)+'\n')
print(json.dumps(results));assert not any(results.values())
