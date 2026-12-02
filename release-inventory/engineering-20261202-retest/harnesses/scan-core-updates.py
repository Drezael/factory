from pathlib import Path
import subprocess,os,json,gzip,hashlib,csv,shutil,tempfile
root=Path('/mnt/e/github/factory');base=Path('/home/gerald/factory-systemabnahme/evidence/engineering-20261202-retest');old=base/'before-envelope-safety-fix';out=base/'images';out.mkdir(exist_ok=True)
env={'PATH':'/usr/local/bin:/usr/bin:/bin','HOME':'/home/gerald/factory-systemabnahme/fixtures/offline-home','DOCKER_HOST':'unix:///home/gerald/factory-systemabnahme/daemon/docker.sock','GRYPE_DB_CACHE_DIR':'/tmp/factory-review-grype-db','GRYPE_DB_AUTO_UPDATE':'false'}
previous=list(csv.DictReader((old/'images.tsv').open(),delimiter='\t'));proof=json.loads((old/'remediation-evidence.json').read_text());newproof={**proof,'images':{}};rows=[]
for component in ('manager','registry','codex','claude','gemini','n8n','postgres'):
 ref='factory-retest-'+component+':locked';doc=json.loads(subprocess.check_output(['docker','image','inspect',ref],env=env,text=True))[0];identity=doc['Id'];digest=identity[7:]
 prior=next(r for r in previous if r['image']==ref)
 if component in ('registry','n8n','postgres'):
  assert prior['image_id']==identity
  for path in old.glob(digest+'.*'):shutil.copy2(path,out/path.name)
  if identity in proof['images']:newproof['images'][identity]=proof['images'][identity]
 else:
  with tempfile.TemporaryDirectory(prefix='factory-retest-scan-') as tmp:
   tar=Path(tmp)/'image.tar';subprocess.run(['docker','image','save','-o',str(tar),identity],env=env,check=True)
   subprocess.run(['python3',str(root/'release-image-identity.py'),str(tar),identity,'linux/amd64',str(out/(digest+'.identity.json'))],env=env,check=True)
   subprocess.run(['/tmp/factory-review-scan-tools/syft','docker-archive:'+str(tar),'--source-name',identity,'-o','spdx-json='+str(out/(digest+'.spdx.json'))],env=env,check=True)
  with (out/(digest+'.vulnerabilities.json')).open('w') as f:subprocess.run(['/tmp/factory-review-scan-tools/grype','sbom:'+str(out/(digest+'.spdx.json')),'-o','json'],env=env,check=True,stdout=f)
  cid=subprocess.check_output(['docker','create','--network','none','--entrypoint','true',identity],env=env,text=True).strip()
  try:
   process=subprocess.Popen(['docker','export',cid],env=env,stdout=subprocess.PIPE)
   with (out/(digest+'.notices.json')).open('w') as f:subprocess.run(['python3',str(root/'release-notices.py')],env=env,stdin=process.stdout,stdout=f,check=True)
   process.stdout.close();assert process.wait()==0
  finally:subprocess.run(['docker','rm',cid],env=env,check=True,stdout=subprocess.DEVNULL)
  for kind in ('spdx','vulnerabilities','notices'):
   p=out/(digest+'.'+kind+'.json')
   with (out/(p.name+'.gz')).open('wb') as f,gzip.GzipFile(filename='',fileobj=f,mode='wb',mtime=0) as zipped:zipped.write(p.read_bytes())
  if component in ('codex','claude','gemini'):
   baseline=proof['images'][prior['image_id']];files=baseline['files_sha256']
   code='import json,hashlib; print(json.dumps({p:hashlib.sha256(open(p,"rb").read()).hexdigest() for p in '+repr(list(files))+'}))'
   actual=json.loads(subprocess.check_output(['docker','run','--rm','--network','none','--entrypoint','python3',identity,'-c',code],env=env,text=True));assert actual==files
   newproof['images'][identity]=baseline
  if component=='n8n':
   baseline={**proof['images'][prior['image_id']]};files=dict(baseline['files_sha256'])
   files['/opt/factory-security/apply-patches.mjs']=hashlib.sha256((root/'security/n8n/apply-patches.mjs').read_bytes()).hexdigest()
   metadata=subprocess.check_output(['docker','run','--rm','--network','none','--entrypoint','cat',identity,'/opt/factory-security/patches.json'],env=env)
   files['/opt/factory-security/patches.json']=hashlib.sha256(metadata).hexdigest()
   npm=json.loads(subprocess.check_output(['docker','run','--rm','--network','none','--entrypoint','cat',identity,'/opt/factory-security/npm-tar-patch.json'],env=env,text=True));files.update(npm['files_sha256'])
   for name in ('test.cjs','apply.py','upstream.json','upstream-unpack.ts','LICENSE.md'):files['/opt/factory-security/npm-tar/'+name]=hashlib.sha256((root/'worker/security/npm-tar'/name).read_bytes()).hexdigest()
   files['/opt/factory-security/fix-npm-tar.mjs']=hashlib.sha256((root/'security/n8n/fix-npm-tar.mjs').read_bytes()).hexdigest()
   code='const fs=require("fs"),c=require("crypto");console.log(JSON.stringify(Object.fromEntries('+json.dumps(list(files))+'.map(p=>[p,c.createHash("sha256").update(fs.readFileSync(p)).digest("hex")]))))'
   actual=json.loads(subprocess.check_output(['docker','run','--rm','--network','none','--entrypoint','node',identity,'-e',code],env=env,text=True));assert actual==files
   baseline['files_sha256']=files;baseline['npm_tar_upstream_sha256']=json.loads((root/'worker/security/npm-tar/upstream.json').read_text())['source_sha256'];newproof['images'][identity]=baseline
 rows.append({'image':ref,'image_id':identity,'platform':'linux/amd64'});print(component,identity,'actual reports and source-fix bytes verified',flush=True)
with (out/'images.tsv').open('w') as f:
 w=csv.DictWriter(f,fieldnames=('image','image_id','platform'),delimiter='\t',lineterminator='\n');w.writeheader();w.writerows(rows)
(out/'remediation-evidence.json').write_text(json.dumps(newproof,indent=2)+'\n');shutil.copy2(old/'curl-advisories.json',out/'curl-advisories.json');shutil.copytree(old/'upstream',out/'upstream',dirs_exist_ok=True)
