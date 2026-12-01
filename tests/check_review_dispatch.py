"""31-second real HTTP contract test with synthetic Docker and credentials.

Run explicitly: python3 tests/check_review_dispatch.py
No Docker socket or provider connection is used. It intentionally takes >30s.
"""
from contextlib import ExitStack
import json
import os
from pathlib import Path
import sys
import threading
import time
import unittest
from unittest.mock import patch
from http.server import ThreadingHTTPServer

sys.path.insert(0,str(Path(__file__).parent))
import test_manager as fixtures
import test_github_registry  # installs only the repository-local module path
import lifecycle

m=fixtures.manager


class LongDispatchHTTP(unittest.TestCase):
    setUp=fixtures.ValidationTests.setUp
    tearDown=fixtures.ValidationTests.tearDown

    def test_long_checkout_pending_retries_profile_isolation_and_other_provider(self):
        fake=fixtures.FakeEngine();lock=threading.RLock();entered=threading.Event()
        clock=[None];model_starts=[];errors=[];reply=[]
        def engine(method,path,payload=None,**kw):
            with lock:
                result=fake(method,path,payload,**kw)
                parts=path.split('/')
                if method=='POST' and path.endswith('/start'):
                    item=next(v for v in fake.containers.values() if v['Id']==parts[2])
                    if item['Config']['Labels']['factory.role']=='checkout':
                        item['State'].update(Status='running',Running=True)
                        clock[0]=time.monotonic();entered.set()
                    else:model_starts.append(item['Config']['Labels']['factory.job_id'])
                if method=='GET' and path.endswith('/json') and result.get('Config',{}).get('Labels',{}).get('factory.role')=='checkout':
                    if clock[0] is not None and time.monotonic()-clock[0]>=31:
                        result['State'].update(Status='exited',Running=False,ExitCode=0)
                return result
        server=ThreadingHTTPServer(('127.0.0.1',0),m.Handler)
        worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
        request=lifecycle.Request
        payload={'provider':'codex','role':'developer','task':'synthetic long checkout','repository':'acme/project','run_id':'9'*24}
        def client():
            try:reply.append(lifecycle._manager('POST','/jobs',payload))
            except BaseException as error:errors.append(error)
        with ExitStack() as stack:
            for name,value in [('auth_ready',lambda *a:True),('auth_generation',lambda *a:'synthetic-login'),
                               ('prepare_job_auth',lambda *a:None),('limit_availability',lambda *a,**k:{'available':True}),
                               ('ROLE_PROFILE',{p:{r:'default' for r in m.ROLES} for p in m.PROVIDERS}),
                               ('MAX_CONCURRENT',3),('GITHUB_TOKEN','synthetic-checkout-secret')]:
                stack.enter_context(patch.object(m,name,value))
            stack.enter_context(patch.object(m,'engine',side_effect=engine))
            stack.enter_context(patch.dict(os.environ,{'FACTORY_AGENT_API_TOKEN':m.TOKEN,'FACTORY_AGENT_MANAGER_PORT':str(server.server_port)}))
            stack.enter_context(patch.object(lifecycle,'Request',side_effect=lambda url,**kw:request(url.replace('http://agent-manager:','http://127.0.0.1:'),**kw)))
            thread=threading.Thread(target=client);start=time.monotonic();thread.start()
            try:
                self.assertTrue(entered.wait(3))
                status=lifecycle._manager('GET','/jobs/'+payload['run_id'][:20])
                self.assertEqual(status['status'],'pending');self.assertEqual(status['stage'],'checkout')
                self.assertNotIn('synthetic-checkout-secret',json.dumps(status))
                with self.assertRaises(lifecycle.ManagerHTTPError) as duplicate:lifecycle._manager('POST','/jobs',payload)
                self.assertEqual(duplicate.exception.status,429)
                with self.assertRaises(lifecycle.ManagerHTTPError) as busy:lifecycle._manager('POST','/jobs',{'role':'reviewer','task':'same profile'})
                self.assertEqual(busy.exception.status,429)
                with self.assertRaises(lifecycle.ManagerHTTPError) as probe:lifecycle._manager('POST','/limits/check',{'provider':'codex','role':'reviewer'})
                self.assertEqual(probe.exception.status,429)
                independent=lifecycle._manager('POST','/jobs',{'provider':'gemini','role':'planner','task':'independent synthetic provider'})
                self.assertEqual(independent['provider'],'gemini');self.assertTrue(thread.is_alive())
                self.assertLess(time.monotonic()-start,10)
                thread.join(40)
                self.assertFalse(thread.is_alive());self.assertEqual(errors,[])
                elapsed=time.monotonic()-start
                self.assertGreaterEqual(elapsed,30.5)
                self.assertEqual(reply[0]['job_id'],payload['run_id'][:20])
                replay=lifecycle._manager('POST','/jobs',payload)
                self.assertEqual(replay['job_id'],reply[0]['job_id'])
                self.assertEqual(model_starts.count(payload['run_id'][:20]),1)
                self.assertFalse(any(n.endswith('-checkout') for n in fake.containers))
                report={'elapsed_seconds':round(elapsed,3),'actual_http_transport':True,
                        'manager_timeout_seconds':330,'pending_status_verified':True,'same_profile_worker_and_probe_denied':True,
                        'other_provider_completed_during_checkout':True,'same_dispatch_model_starts_simulated':1,
                        'real_model_starts':0,'real_docker_calls':0,'passed':True}
                target=os.environ.get('FACTORY_REVIEW_EVIDENCE_DIR')
                if target:
                    path=Path(target);path.mkdir(parents=True,exist_ok=True)
                    (path/'long-dispatch-http.json').write_text(json.dumps(report,indent=2)+'\n')
                print(json.dumps(report))
            finally:
                thread.join(40);server.shutdown();server.server_close();worker.join(3)


if __name__=='__main__':unittest.main(verbosity=2)
