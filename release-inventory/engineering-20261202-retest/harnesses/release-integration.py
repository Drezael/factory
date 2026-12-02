import json,os,subprocess,tempfile,shutil,importlib.util,sys
from pathlib import Path
repo=Path('/mnt/e/github/factory');base=Path('/home/gerald/factory-systemabnahme/evidence/engineering-20261202-retest');host='unix:///home/gerald/factory-systemabnahme/daemon/docker.sock'
sys.path.insert(0,str(repo))
os.environ['DOCKER_HOST']=host;os.environ['COMPOSE_PROJECT_NAME']='factory-retest-pinned-release'
spec=importlib.util.spec_from_file_location('release_runtime_test',repo/'release-runtime.py');mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
def docker(*args):return subprocess.check_output(['docker','--host',host,*args],text=True)
report={'synthetic_entrypoints':True,'real_model_calls':0,'production_deployment':False,'existing_services_modified':False}
with tempfile.TemporaryDirectory(prefix='factory-pinned-release-') as tmp:
 root=Path(tmp);inventory=root/'inventory';shutil.copytree(base/'images',inventory)
 aliases={};rows=[]
 import csv
 for row in csv.DictReader((inventory/'images.tsv').open(),delimiter='\t'):
  old=row['image'];alias=old.replace('factory-retest-','factory-retest-release-',1);identity=row['image_id'];docker('tag',identity,alias);aliases[alias]=identity;rows.append({**row,'image':alias})
 with (inventory/'images.tsv').open('w') as f:w=csv.DictWriter(f,fieldnames=('image','image_id','platform'),delimiter='\t');w.writeheader();w.writerows(rows)
 services={}
 for service,component in mod.SERVICE_COMPONENTS.items():
  config={'image':'factory-retest-release-'+component+':locked','network_mode':'none','read_only':True,'cap_drop':['ALL'],'security_opt':['no-new-privileges'],'entrypoint':['sh','-c','true' if service=='database-setup' else "trap 'exit 0' TERM; while :; do sleep 1 & wait $!; done"]}
  if service.startswith('image-'):config['profiles']=['agent-images']
  services[service]=config
 services['agent-manager']['environment']={'FACTORY_AGENT_IMAGE_PREFIX':'factory-retest-release','FACTORY_AGENT_IMAGE_TAG':'locked'}
 (root/'compose.yaml').write_text(json.dumps({'services':services}));(root/'.env').write_text('')
 override=root/'snapshot.json';compose=['docker','--host',host,'compose','--env-file','.env','-f','compose.yaml','-f',str(override)]
 try:
  snapshot=mod.prepare_release(inventory,services,'factory-retest-release');override.write_text(json.dumps(snapshot));override.chmod(0o600)
  for alias in aliases:docker('tag','factory-audit-codex:locked',alias)
  report['all_service_tags_reassigned_after_successful_gate']=True
  subprocess.run(compose+['up','-d','--no-build','--pull','never'],cwd=root,check=True,capture_output=True)
  mod.verify_started(override,root)
  ids=subprocess.check_output(compose+['ps','--all','--quiet'],cwd=root,text=True).split()
  actual=json.loads(docker('inspect',*ids))
  manager_info=next(c for c in actual if c['Config']['Labels']['com.docker.compose.service']=='agent-manager')
  manager_env=dict(value.split('=',1) for value in manager_info['Config']['Env'])
  received=json.loads(manager_env['FACTORY_RELEASE_WORKER_IMAGES'])
  expected_map=json.loads(snapshot['services']['agent-manager']['environment']['FACTORY_RELEASE_WORKER_IMAGES'])
  assert received==expected_map
  report['manager_worker_map_received']=received
  report['containers']=[{'service':c['Config']['Labels']['com.docker.compose.service'],'image_id':c['Image']} for c in actual]
  subprocess.run(compose+['up','-d','--no-build','--pull','never'],cwd=root,check=True,capture_output=True);mod.verify_started(override,root);report['repeat_start_passed']=True
  docker('rm','-f',ids[0])
  try:mod.verify_started(override,root)
  except ValueError:report['partial_start_detected']=True
  else:raise AssertionError('Missing service was accepted')
  subprocess.run(compose+['up','-d','--no-build','--pull','never'],cwd=root,check=True,capture_output=True);mod.verify_started(override,root);report['controlled_retry_passed']=True
  report['result']='passed'
 finally:
  if override.exists():subprocess.run(compose+['down','--remove-orphans'],cwd=root,capture_output=True)
  for alias in aliases:docker('image','rm',alias)
  (base/'release-pinning-integration.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report))
