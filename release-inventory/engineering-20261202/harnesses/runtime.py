import subprocess,json,time,secrets,tempfile,hashlib,os
from pathlib import Path
lab=Path('/home/gerald/factory-systemabnahme');host='unix://'+str(lab/'daemon/docker.sock')
root=Path(tempfile.mkdtemp(prefix='engineering-',dir=lab/'fixtures'));(root/'auth').mkdir();(root/'workspaces').mkdir()
owner='factory-engineering-20261202';name=owner+'-manager'
env={'PATH':'/usr/local/bin:/usr/bin:/bin','HOME':str(lab/'fixtures/offline-home'),'DOCKER_HOST':host,'FACTORY_AGENT_API_TOKEN':secrets.token_hex(32)}
def docker(*args,check=True):return subprocess.run(['docker',*args],env=env,check=check,capture_output=True,text=True)
def image(ref):return json.loads(docker('image','inspect',ref).stdout)[0]
request_code='''import json,sys,os
from urllib.request import Request,urlopen
from urllib.error import HTTPError
method,path,data=json.loads(sys.argv[1]);body=None if data is None else json.dumps(data).encode()
req=Request('http://127.0.0.1:8080'+path,method=method,data=body,headers={'Authorization':'Bearer '+os.environ['FACTORY_AGENT_API_TOKEN'],'Content-Type':'application/json'})
try:
 with urlopen(req,timeout=15) as response:print(json.dumps({'code':response.status,'body':json.load(response)}))
except HTTPError as error:print(json.dumps({'code':error.code,'body':json.load(error)}))
'''
def api(method,path,data=None):return json.loads(docker('exec',name,'python3','-c',request_code,json.dumps([method,path,data])).stdout)
def ready():
 for _ in range(60):
  try:
   if api('GET','/health')['code']==200:return
  except Exception:pass
  time.sleep(.2)
 raise RuntimeError('Isolated manager not ready')
report={'owner':owner,'synthetic_only':True,'existing_logins_or_services_modified':False,'real_provider_requests':0,'real_model_starts':0}
args=['run','-d','--name',name,'--network','factory_systemabnahme_egress','--read-only','--cap-drop','ALL','--cap-add','CHOWN','--cap-add','DAC_OVERRIDE','--security-opt','no-new-privileges','--tmpfs','/tmp:rw,nosuid,noexec,size=64m','-e','FACTORY_AGENT_API_TOKEN',
 '-e','FACTORY_NAME='+owner,'-e','FACTORY_AGENT_IMAGE_PREFIX=factory-engineering','-e','FACTORY_AGENT_IMAGE_TAG=locked','-e','FACTORY_WORKER_NETWORK_MODE=factory_systemabnahme_egress','-e','FACTORY_EGRESS_NETWORK=factory_systemabnahme_egress','-e','FACTORY_LIMIT_MONITOR_ENABLED=false','-e','FACTORY_AGENT_MIN_WORKSPACE_FREE_MB=0','-e','FACTORY_HOST_AUTH_ROOT='+str(root/'auth'),'-e','FACTORY_HOST_WORKSPACE_ROOT='+str(root/'workspaces'),
 '--mount','type=bind,source='+str(lab/'daemon/docker.sock')+',target=/var/run/docker.sock','--mount','type=bind,source='+str(root/'auth')+',target=/opt/factory-auth,readonly','--mount','type=bind,source='+str(root/'workspaces')+',target=/opt/factory-workspaces','factory-engineering-manager:locked']
try:
 docker(*args);ready()
 payload={'provider':'codex','role':'developer','task':'synthetic stub never inference','run_id':'9'*24}
 jid=payload['run_id'][:20];fp=hashlib.sha256(json.dumps(payload,sort_keys=True).encode()).hexdigest();worker_image=image('factory-engineering-codex:locked')['Id']
 record={'created':int(time.time()),'timeout':900,'requires_ack':True,'request_hash':fp,'run_id':payload['run_id'],'codex_image_id':worker_image}
 code='''import server,json,sys
from pathlib import Path
jid,record=json.loads(sys.argv[1]);server.save_workspace(jid,record)
for p in (server.WORKSPACE_ROOT/jid,server.WORKSPACE_ROOT/'.login-seeds'/jid):
 p.mkdir(parents=True,exist_ok=True);(p/'synthetic').write_text('synthetic only')
'''
 docker('exec',name,'python3','-c',code,json.dumps([jid,record]))
 labels={'factory.managed':'true','factory.owner':owner,'factory.job_id':jid,'factory.run_id':payload['run_id'],'factory.request_hash':fp,'factory.role':'developer','factory.provider':'codex','factory.profile':'default','factory.codex_image':worker_image,'factory.auth_generation':'synthetic','factory.created_at':str(record['created']),'factory.timeout':'900'}
 model_name=owner+'-agent-'+jid
 create=['create','--name',model_name,'--network','none','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--entrypoint','python3']
 for k,v in labels.items():create+=['--label',k+'='+v]
 docker(*create,worker_image,'-c','import time; time.sleep(300)')
 assert json.loads(docker('inspect',model_name).stdout)[0]['State']['Status']=='created'
 first=api('POST','/jobs/'+jid+'/cancel')
 assert first['code']==200 and first['body']['cancelled']
 assert docker('inspect',model_name,check=False).returncode!=0
 check='import server,json,sys; j=sys.argv[1]; print(json.dumps({"tombstone":bool(server.cancellation(j)),"seed_removed":not(server.WORKSPACE_ROOT/".login-seeds"/j).exists(),"workspace_removed":not(server.WORKSPACE_ROOT/j).exists()}))'
 cleaned=json.loads(docker('exec',name,'python3','-c',check,jid).stdout);assert all(cleaned.values())
 assert api('DELETE','/jobs/'+jid)['code']==200
 docker('kill','--signal=KILL',name);docker('start',name);ready()
 retry=api('POST','/jobs',payload)
 assert retry['code']==409 and 'cancelled' in retry['body']['error'].lower()
 assert api('POST','/jobs/'+jid+'/cancel',{})['code']==200
 assert api('GET','/jobs/'+jid)['body']['cancelled']
 report.update(cancel_created=first,cleanup=cleaned,retry_after_delete_and_crash=retry,repeated_cancel=True,manager_image=image('factory-engineering-manager:locked')['Id'])
 smokes={}
 for provider in ('codex','claude','gemini'):
  result=docker('exec',name,'python3','/app/smoke.py',provider)
  assert '"status": "succeeded"' in result.stdout
  smokes[provider]={'passed':True,'image_id':image('factory-engineering-'+provider+':locked')['Id']}
 report['worker_smokes']=smokes;report['result']='passed'
finally:
 docker('rm','-f',name,check=False)
 ids=docker('ps','-aq','--filter','label=factory.owner='+owner).stdout.split()
 if ids:docker('rm','-f',*ids)
 (lab/'evidence/engineering-20261202/runtime-integration.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report))
