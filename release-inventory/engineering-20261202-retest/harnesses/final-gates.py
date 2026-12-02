import json,csv,subprocess,sys,datetime
from pathlib import Path
repo=Path('/mnt/e/github/factory');out=repo/'release-inventory/engineering-20261202-retest'
env={'PATH':'/usr/local/bin:/usr/bin:/bin','HOME':'/home/gerald/factory-systemabnahme/fixtures/offline-home','DOCKER_HOST':'unix:///home/gerald/factory-systemabnahme/daemon/docker.sock'}
images=json.loads((out/'reproducibility.json').read_text())['images']
for row in images:subprocess.run(['docker','tag',row['image_id'],'factory-retest-second-'+row['component']+':locked'],env=env,check=True)
with (out/'reproducibility.tsv').open('w') as f:
 w=csv.writer(f,delimiter='\t',lineterminator='\n');w.writerow(('component','working_image_id','fresh_image_id','platform'))
 for row in images:w.writerow((row['component'],row['image_id'],row['rebuild_image_id'],row['platform']))
checks=[('security-verification.json','release-security.py',['--scope','full','--image-prefix','factory-retest','--verify']),('audit.json','release-audit.py',['--scope','full','--image-prefix','factory-retest']),('runtime-images.tsv','release-runtime.py',['--scope','full','--image-prefix','factory-retest']),('audit-verify.log','release-audit.py',['--scope','full','--image-prefix','factory-retest','--verify','--rebuilt-prefix','factory-retest-second'])]
receipts=[]
for name,script,options in checks:
 args=[sys.executable,str(repo/script),str(out),*options];p=subprocess.run(args,env=env,capture_output=True,text=True)
 (out/name).write_text(p.stdout);(out/(name+'.stderr.log')).write_text(p.stderr)
 receipts.append({'command':args,'exit_code':p.returncode,'stdout':name,'stderr':name+'.stderr.log','timestamp_utc':datetime.datetime.now(datetime.timezone.utc).isoformat()})
 print(script,name,'exit',p.returncode,flush=True)
 if p.returncode:raise RuntimeError('Final published gate failed: '+script)
(out/'release-gate-receipts.json').write_text(json.dumps(receipts,indent=2)+'\n')
gate=json.loads((out/'security-verification.json').read_text());assert gate['unresolved_prioritized_matches']==0 and gate['verified_files']==70
print('Full release gates passed against the final repository inventory.')
