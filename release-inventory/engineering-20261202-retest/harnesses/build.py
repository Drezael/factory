import subprocess,sys,json
from pathlib import Path
phase=sys.argv[1];selected=sys.argv[2:] or ['codex','claude','gemini','registry','n8n','postgres','manager']
jobs=[]
for c in selected:
 file,context=('worker/Dockerfile.'+c,'.') if c in ('codex','claude','gemini') else ('manager/Dockerfile','manager') if c=='manager' else ('github-registry/Dockerfile','github-registry') if c=='registry' else ('security/'+c+'/Dockerfile','.')
 tag='factory-retest-'+c+(':locked' if phase=='a' else ':rebuild')
 args=['docker','--host','unix:///home/gerald/factory-systemabnahme/daemon/docker.sock','buildx','build','--builder','factory-retest-20261202','--platform','linux/amd64','--build-arg','SOURCE_DATE_EPOCH=1795824000','--provenance=false','--output','type=docker,rewrite-timestamp=true','-t',tag,'-f',file]
 if phase=='b':args+=['--no-cache']
 log=open('/tmp/factory-retest-'+c+'-build-'+phase+'.log','w');jobs.append((c,subprocess.Popen(args+[context],stdout=log,stderr=subprocess.STDOUT),log))
results={}
for c,p,log in jobs:results[c]=p.wait();log.close()
Path('/tmp/factory-retest-build-'+phase+'-'+selected[0]+'.json').write_text(json.dumps(results)+'\n');print(results);assert not any(results.values())
