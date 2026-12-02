from pathlib import Path
import subprocess,os,secrets,json,time
w=Path('/home/gerald/factory-systemabnahme');host='unix://'+str(w/'daemon/docker.sock');password=secrets.token_hex(24)
env={'PATH':'/usr/local/bin:/usr/bin:/bin','HOME':str(w/'fixtures/offline-home'),'DOCKER_HOST':host,'POSTGRES_PASSWORD':password,'POSTGRES_USER':'test_admin','POSTGRES_DB':'postgres'}
name='factory-retest-pg-fixture'
cmd=['docker','run','-d','--pull','never','--name',name,'--label','factory.systemtest=postgres-fixture','--network','factory_systemabnahme_internal','--network-alias','postgres-fixture','--tmpfs','/var/lib/postgresql/data:rw,nosuid,size=256m','-e','POSTGRES_PASSWORD','-e','POSTGRES_USER','-e','POSTGRES_DB','factory-retest-postgres:locked']
cid=subprocess.check_output(cmd,env=env,text=True).strip()
try:
 for _ in range(60):
  r=subprocess.run(['docker','exec',cid,'pg_isready','-U','test_admin','-d','postgres'],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
  if r.returncode==0:break
  time.sleep(.5)
 else:raise RuntimeError('Disposable PostgreSQL not ready')
 env['FACTORY_TEST_PG_DSN']='postgresql://test_admin:'+password+'@postgres-fixture:5432/postgres'
 test=['docker','run','--rm','--pull','never','--network','factory_systemabnahme_internal','--env','FACTORY_TEST_PG_DSN','-v','/mnt/e/github/factory:/source:ro','--entrypoint','python3','factory-systemabnahme-registry:review-fixes','-m','unittest','discover','-s','/source/tests','-p','test_claim_scheduler.py','-v']
 r=subprocess.run(test,env=env,capture_output=True,text=True,timeout=120)
 (w/'evidence/engineering-20261202-retest/postgresql-tests.log').write_text((r.stdout+r.stderr).replace(password,'[REDACTED]'))
 (w/'evidence/engineering-20261202-retest/postgresql-tests.json').write_text(json.dumps({'exit_code':r.returncode,'fixture_container':name,'fixture_only_tmpfs':True,'factory_database_used':False,'secret_or_dsn_recorded':False,'method':'Dedicated disposable PostgreSQL; test creates/drops own unique DB; no host ports.'},indent=2)+'\n')
 print('Dedicated PostgreSQL test exit:',r.returncode)
finally:
 subprocess.run(['docker','rm','-f',cid],env=env,check=True,stdout=subprocess.DEVNULL)
 print('Only disposable fixture container removed; Factory databases untouched.')
