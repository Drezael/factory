import subprocess,json,time,secrets,tempfile,hashlib,os
from pathlib import Path
lab=Path('/home/gerald/factory-systemabnahme');host='unix://'+str(lab/'daemon/docker.sock')
root=Path(tempfile.mkdtemp(prefix='engineering-',dir=lab/'fixtures'));(root/'auth').mkdir();(root/'workspaces').mkdir()
owner='factory-retest-20261202';name=owner+'-manager'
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
report={'owner':owner,'synthetic_only':True,'existing_logins_or_services_modified':False,'real_provider_requests':0,'real_model_starts':0,'worker_network':'none'}
args=['run','-d','--name',name,'--network','factory_systemabnahme_egress','--read-only','--cap-drop','ALL','--cap-add','CHOWN','--cap-add','DAC_OVERRIDE','--security-opt','no-new-privileges','--tmpfs','/tmp:rw,nosuid,noexec,size=64m','-e','FACTORY_AGENT_API_TOKEN',
 '-e','FACTORY_NAME='+owner,'-e','FACTORY_AGENT_IMAGE_PREFIX=factory-runtime-retest','-e','FACTORY_AGENT_IMAGE_TAG=locked','-e','FACTORY_WORKER_NETWORK_MODE=none','-e','FACTORY_EGRESS_NETWORK=none','-e','FACTORY_LIMIT_MONITOR_ENABLED=false','-e','FACTORY_AGENT_MIN_WORKSPACE_FREE_MB=0','-e','FACTORY_HOST_AUTH_ROOT='+str(root/'auth'),'-e','FACTORY_HOST_WORKSPACE_ROOT='+str(root/'workspaces'),
 '--mount','type=bind,source='+str(lab/'daemon/docker.sock')+',target=/var/run/docker.sock','--mount','type=bind,source='+str(root/'auth')+',target=/opt/factory-auth,readonly','--mount','type=bind,source='+str(root/'workspaces')+',target=/opt/factory-workspaces','factory-retest-manager:locked']
approved={p:image('factory-retest-'+p+':locked')['Id'] for p in ('codex','claude','gemini')}
args[-1:-1]=['-e','FACTORY_RELEASE_WORKER_IMAGES='+json.dumps(approved)]
try:
 docker(*args);ready()
 payload={'provider':'codex','role':'developer','task':'synthetic stub never inference','run_id':'9'*24}
 jid=payload['run_id'][:20];fp=hashlib.sha256(json.dumps(payload,sort_keys=True).encode()).hexdigest();worker_image=image('factory-retest-codex:locked')['Id']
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
 code='''import server,json,sys
jid=sys.argv[1];p=server.WORKSPACE_ROOT/'.login-seeds'/jid;p.mkdir(parents=True,exist_ok=True);(p/'orphan').write_text('SYNTHETIC')
v=server.cancellation(jid);server.queue_cancellation(jid,v)
server.cancellation_path('a'*20).write_text('{BROKEN')
'''
 docker('exec',name,'python3','-c',code,jid)
 late_jid='8'*20;late_name=owner+'-agent-'+late_jid
 late_record={**record,'run_id':'8'*24,'request_hash':'e'*64}
 docker('exec',name,'python3','-c','import server,json,sys; server.save_workspace(sys.argv[1],json.loads(sys.argv[2]))',late_jid,json.dumps(late_record))
 late_labels={**labels,'factory.job_id':late_jid,'factory.run_id':'8'*24,'factory.request_hash':'e'*64}
 late_args=['create','--name',late_name,'--network','none','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--entrypoint','python3']
 for key,value in late_labels.items():late_args+=['--label',key+'='+value]
 docker(*late_args,worker_image,'-c','import time; time.sleep(300)')
 assert api('POST','/jobs/'+late_jid+'/cancel',{})['body']['cleanup_status']=='cleanup_completed'
 # A previously timed-out Docker Create becomes visible only after cleanup completed.
 docker(*late_args,worker_image,'-c','import time; time.sleep(300)')
 docker('kill','--signal=KILL',name);docker('start',name);ready()
 assert docker('inspect',late_name,check=False).returncode!=0
 report['late_created_cancelled_container_removed_on_startup']=True
 recovered=json.loads(docker('exec',name,'python3','-c',check,jid).stdout);assert all(recovered.values())
 report['containerless_cancel_crash_recovery']=recovered
 report['corrupt_unrelated_marker_did_not_block_startup']=True
 retry=api('POST','/jobs',payload)
 assert retry['code']==409 and 'cancelled' in retry['body']['error'].lower()
 assert api('POST','/jobs/'+jid+'/cancel',{})['code']==200
 assert api('GET','/jobs/'+jid)['body']['cancelled']
 report.update(cancel_created=first,cleanup=cleaned,retry_after_delete_and_crash=retry,repeated_cancel=True,manager_image=image('factory-retest-manager:locked')['Id'])
 for provider in approved:docker('tag','factory-audit-codex:locked','factory-runtime-retest-'+provider+':locked')
 smokes={}
 for provider in ('codex','claude','gemini'):
  result=docker('exec',name,'python3','/app/smoke.py',provider)
  assert '"status": "succeeded"' in result.stdout
  smoke_ids=docker('ps','-aq','--filter','label=factory.owner='+owner,'--filter','label=factory.provider='+provider,'--filter','label=factory.role=smoke').stdout.split()
  assert len(smoke_ids)==1
  smoke_info=json.loads(docker('inspect',smoke_ids[0]).stdout)[0];actual_image=smoke_info['Image'];assert actual_image==approved[provider];assert smoke_info['HostConfig']['NetworkMode']=='none'
  smokes[provider]={'passed':True,'image_id':actual_image,'approved_image_id':approved[provider],'actual_docker_identity_checked':True}
 report['worker_smokes']=smokes;report['result']='passed'
finally:
 for provider in approved:docker('image','rm','factory-runtime-retest-'+provider+':locked',check=False)
 docker('rm','-f',name,check=False)
 ids=docker('ps','-aq','--filter','label=factory.owner='+owner).stdout.split()
 if ids:docker('rm','-f',*ids)
 (lab/'evidence/engineering-20261202-retest/runtime-integration.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report))
