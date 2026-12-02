from pathlib import Path
import subprocess,os,json,gzip,hashlib,csv,shutil,tempfile
root=Path('/mnt/e/github/factory');out=Path('/home/gerald/factory-systemabnahme/evidence/engineering-20261202-retest/images');out.mkdir(parents=True,exist_ok=True)
env={'PATH':'/usr/local/bin:/usr/bin:/bin','HOME':'/home/gerald/factory-systemabnahme/fixtures/offline-home','DOCKER_HOST':'unix:///home/gerald/factory-systemabnahme/daemon/docker.sock','GRYPE_DB_CACHE_DIR':'/tmp/factory-review-grype-db','GRYPE_DB_AUTO_UPDATE':'false'}
old={r['image']:r for r in csv.DictReader((root/'release-inventory/images.tsv').open(),delimiter='\t')}
proof=json.loads((root/'release-inventory/remediation-evidence.json').read_text());newproof={**proof,'images':{}}
rows=[]
for component in ('manager','registry','codex','claude','gemini','n8n','postgres'):
 ref='factory-retest-'+component+':locked'
 doc=json.loads(subprocess.check_output(['docker','image','inspect',ref],env=env,text=True))[0];identity=doc['Id'];digest=identity[7:]
 with tempfile.TemporaryDirectory(prefix='factory-engineering-scan-') as tmp:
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
  path=out/(digest+'.'+kind+'.json')
  with (out/(path.name+'.gz')).open('wb') as f,gzip.GzipFile(filename='',fileobj=f,mode='wb',mtime=0) as zipped:zipped.write(path.read_bytes())
 rows.append({'image':ref,'image_id':identity,'platform':'linux/amd64'})
 if component in ('codex','claude','gemini','n8n'):
  baseline=proof['images'][old['factory-audit-'+component+':locked']['image_id']]
  files=baseline['files_sha256'];python=component!='n8n'
  if python:
   baseline={**baseline,'files_sha256':dict(files)}
   patch=json.loads(subprocess.check_output(['docker','run','--rm','--network','none','--entrypoint','cat',identity,'/opt/factory-security/npm-tar-patch.json'],env=env,text=True))
   upstream=json.loads((root/'worker/security/npm-tar/upstream.json').read_text())
   baseline['npm_tar_upstream_sha256']=upstream['source_sha256'];baseline['files_sha256'].update(patch['files_sha256'])
   for name in ('test.cjs','apply.py','upstream.json','upstream-unpack.ts','LICENSE.md'):
    path='/opt/factory-security/npm-tar/'+name
    baseline['files_sha256'][path]=hashlib.sha256((root/'worker/security/npm-tar'/name).read_bytes()).hexdigest()
   files=baseline['files_sha256']
   code='import json,hashlib; print(json.dumps({p:hashlib.sha256(open(p,"rb").read()).hexdigest() for p in '+repr(list(files))+'}))'
   actual=json.loads(subprocess.check_output(['docker','run','--rm','--network','none','--entrypoint','python3',identity,'-c',code],env=env,text=True))
  else:
   code='const fs=require("fs"),c=require("crypto");console.log(JSON.stringify(Object.fromEntries('+json.dumps(list(files))+'.map(p=>[p,c.createHash("sha256").update(fs.readFileSync(p)).digest("hex")]))))'
   actual=json.loads(subprocess.check_output(['docker','run','--rm','--network','none','--entrypoint','node',identity,'-e',code],env=env,text=True))
  assert actual==files,'Reviewed source-fix binaries differ: '+component
  newproof['images'][identity]=baseline
 print(component,identity,'scanned; existing source-fix hashes retained and checked',flush=True)
with (out/'images.tsv').open('w') as f:
 writer=csv.DictWriter(f,fieldnames=('image','image_id','platform'),delimiter='\t',lineterminator='\n');writer.writeheader();writer.writerows(rows)
(out/'remediation-evidence.json').write_text(json.dumps(newproof,indent=2)+'\n');shutil.copy2(root/'release-inventory/curl-advisories.json',out/'curl-advisories.json')

shutil.copytree(root/'release-inventory/upstream',out/'upstream',dirs_exist_ok=True)
