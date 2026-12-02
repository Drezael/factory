"""CR-042/046/047/048/049/050/051/052: synthetic, deterministic regressions."""
import base64
from contextlib import ExitStack
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

import test_manager as manager_tests
import test_claude_review as claude_tests
import test_registry_credentials as credential_tests
import test_github_registry as registry_tests
import lifecycle
from test_limits_monitor import codex_result

m = manager_tests.manager
FakeEngine = manager_tests.FakeEngine


class FinalClock(unittest.TestCase):
    setUp = claude_tests.AdmissionTests.setUp
    engine = claude_tests.AdmissionTests.engine

    def test_login_changes_during_last_image_inspection(self):
        cm = claude_tests.m
        cm.create_job(self.payload)
        info = next(iter(self.fake.containers.values()))
        info['State']['Status'] = 'created'
        admission = cm.limit_availability('claude','developer')
        self.starts.clear()
        inspections = [0]
        def image():
            inspections[0] += 1
            if inspections[0] == 2:
                self.marker.write_text('b'*32)
            return {'Id':self.image}
        with patch.object(cm,'claude_worker_image',side_effect=image), \
             patch.object(cm,'limit_availability',return_value=admission):
            with self.assertRaises(cm.ApiError):
                cm.start_model_container(info)
        self.assertFalse(self.starts)
        self.assertFalse(self.fake.containers)

    def test_ttl_and_reset_crossed_inside_probe_io_block_normal_start(self):
        cm = claude_tests.m
        for boundary in ('ttl','reset'):
            self.fake.containers.clear();self.starts.clear();self.clock=claude_tests.NOW
            self.result=claude_tests.clean()
            deadline=self.clock+(300 if boundary=='ttl' else 100)
            if boundary=='reset':
                self.result['buckets']['claude']['windows'][0]['resets_at']=deadline
            self.clock=deadline-1
            reads=[0]
            def read_probe(_):
                reads[0]+=1
                if reads[0]>=2:self.clock=deadline+1
                return self.result
            with self.subTest(boundary=boundary),patch.object(cm,'_probe_result',side_effect=read_probe):
                with self.assertRaises(cm.ApiError):cm.create_job(self.payload)
            self.assertGreaterEqual(reads[0],2)
            self.assertFalse(self.starts)

    def test_final_gate_and_resume_reject_ttl_or_reset_crossed_during_io(self):
        cm=claude_tests.m
        for boundary in ('ttl','reset'):
            self.fake.containers.clear();self.starts.clear();self.clock=claude_tests.NOW
            self.result=claude_tests.clean()
            job=cm.create_job(self.payload)
            info=next(iter(self.fake.containers.values()));info['State']['Status']='created'
            self.starts.clear()
            deadline=self.clock+(300 if boundary=='ttl' else 100)
            if boundary=='reset':self.result['buckets']['claude']['windows'][0]['resets_at']=deadline
            self.clock=deadline-1
            def read_probe(_):self.clock=deadline+1;return self.result
            with self.subTest(boundary=boundary),patch.object(cm,'_probe_result',side_effect=read_probe):
                with self.assertRaises(cm.ApiError):cm.resume_job(job['job_id'],self.payload['run_id'],info['Config']['Labels']['factory.request_hash'])
            self.assertFalse(self.starts)
            self.assertFalse(self.fake.containers)


class LoginRevision(unittest.TestCase):
    def test_gemini_replacement_at_final_gate_blocks_old_seed(self):
        with tempfile.TemporaryDirectory() as root, \
             patch.object(m,'AUTH_ROOT',Path(root)), \
             patch.object(m,'WORKSPACE_ROOT',Path(root)), \
             patch.object(m,'ROLE_PROFILE',{'gemini':{'developer':'default'}}):
            profile = Path(root)/'gemini/default/.gemini'
            profile.mkdir(parents=True)
            auth = profile/'oauth_creds.json'
            auth.write_text('{"access_token":"synthetic-A"}')
            generation = m.auth_generation('gemini','default')
            info = {'Config':{'Labels':{'factory.provider':'gemini',
                'factory.profile':'default','factory.role':'developer','factory.job_id':'a'*20,
                'factory.auth_generation':generation}}}
            def availability(*args):
                auth.write_text('{"access_token":"synthetic-B-longer"}')
                return {'available':True}
            with patch.object(m,'auth_ready',return_value=True), \
                 patch.object(m,'limit_availability',side_effect=availability):
                with self.assertRaises(m.ApiError):m.final_model_start(info)
            self.assertNotEqual(m.auth_generation('gemini','default'),generation)

    def test_account_replacement_import_logout_and_roles(self):
        with tempfile.TemporaryDirectory() as root,ExitStack() as stack:
            stack.enter_context(patch.object(m,'AUTH_ROOT',Path(root)))
            stack.enter_context(patch.object(m,'WORKSPACE_ROOT',Path(root)/'work'))
            stack.enter_context(patch.object(m,'LIMIT_ENABLED',True))
            stack.enter_context(patch.object(m,'ROLE_PROFILE',{'codex':{r:'default' for r in m.ROLES}}))
            profile=Path(root)/'codex/default';profile.mkdir(parents=True)
            auth=profile/'auth.json'
            auth.write_text(json.dumps({'auth_mode':'chatgpt','tokens':{'access_token':'synthetic-A'}}))
            generation=m.auth_generation('codex','default')
            item={'Id':'probe-A','State':'exited','Labels':{'factory.provider':'codex','factory.profile':'default','factory.role':'limit-check','factory.auth_generation':generation,'factory.created_at':'2000000000'}}
            stack.enter_context(patch.object(m,'docker_list',return_value=[item]))
            stack.enter_context(patch.object(m.time,'time',return_value=2000000001))
            stack.enter_context(patch.object(m,'_probe_result',side_effect=lambda *a:codex_result()))
            for role in ('planner','developer','reviewer'):
                self.assertTrue(m.limit_availability('codex',role)['available'])
                self.assertEqual(m.auth_generation('codex','default'),generation)
            for old_status in ('available','exhausted'):
                with patch.object(m,'_probe_result',return_value=codex_result(status=old_status)):
                    changing=profile/'.factory-login-changing';changing.write_text('changing')
                    self.assertFalse(m.limit_availability('codex','developer')['available'])
                    self.assertEqual(m.limit_snapshot('codex','default',[item])['status'],'missing_login')
                    auth.write_text(json.dumps({'auth_mode':'chatgpt','tokens':{'access_token':'synthetic-B'}}))
                    (profile/'.factory-login-generation').write_text('b'*32)
                    changing.unlink()
                    self.assertEqual(m.limit_snapshot('codex','default',[item])['reason'],'profile_changed')
                    self.assertFalse(m.limit_availability('codex','reviewer')['available'])
            item['Labels']['factory.auth_generation']=m.auth_generation('codex','default')
            self.assertTrue(m.limit_availability('codex','reviewer')['available'])
            auth.unlink();self.assertFalse(m.limit_availability('codex','developer')['available'])

    def test_delayed_failure_cannot_overwrite_new_attempt_or_login(self):
        with tempfile.TemporaryDirectory() as root,patch.object(m,'WORKSPACE_ROOT',Path(root)), \
             patch.object(m,'auth_generation',return_value='new'):
            key=(root,'codex','default');old={'id':'A','generation':'old'};new={'id':'B','generation':'new'}
            m.PROBE_ATTEMPTS[key]=new
            m.probe_failure('codex','default',write=True,attempt=old)
            self.assertFalse(m.probe_failure('codex','default'))
            m.probe_failure('codex','default',write=True,attempt=new)
            self.assertTrue(m.probe_failure('codex','default'))
            with patch.object(m,'auth_generation',return_value='third'):
                self.assertFalse(m.probe_failure('codex','default'))

    def test_failure_commit_is_inside_creation_lock(self):
        with tempfile.TemporaryDirectory() as root,patch.object(m,'WORKSPACE_ROOT',Path(root)), \
             patch.object(m,'auth_generation',return_value='A'), \
             patch.object(m,'_prepare_limit_probe',side_effect=m.EngineError(404,'synthetic-secret')):
            original=m.probe_failure
            seen=[]
            def failure(*args,**kwargs):
                if kwargs.get('write'):seen.append(m.CREATE_LOCK.locked())
                return original(*args,**kwargs)
            with patch.object(m,'probe_failure',side_effect=failure):
                with self.assertRaises(m.EngineError):m._start_limit_probe('codex','default')
            self.assertEqual(seen,[True])

    def test_two_threads_commit_old_failure_before_new_success(self):
        inside=threading.Event();release=threading.Event();b_entered=threading.Event();b_done=threading.Event();errors=[]
        fake=FakeEngine();first=[True];original=m.probe_failure
        def engine(method,path,payload=None,**kw):
            if method=='POST' and path.startswith('/containers/create') and first[0]:
                first[0]=False;raise m.EngineError(404,'synthetic-secret')
            return fake(method,path,payload,**kw)
        def failure(*args,**kw):
            if kw.get('write'):
                inside.set()
                if not release.wait(5):raise AssertionError('test barrier timed out')
            return original(*args,**kw)
        def a():
            try:m._start_limit_probe('codex','default')
            except m.EngineError:pass
            except BaseException as e:errors.append(e)
        def b():
            b_entered.set()
            try:m._start_limit_probe('codex','default')
            except BaseException as e:errors.append(e)
            finally:b_done.set()
        with tempfile.TemporaryDirectory() as root,patch.object(m,'WORKSPACE_ROOT',Path(root)), \
             patch.object(m,'auth_generation',return_value='same-login'),patch.object(m,'auth_ready',return_value=True), \
             patch.object(m,'prepare_job_auth'),patch.object(m,'engine',side_effect=engine), \
             patch.object(m,'_probe_result',side_effect=lambda *a:codex_result()),patch.object(m,'probe_failure',side_effect=failure):
            ta=threading.Thread(target=a);tb=threading.Thread(target=b);ta.start()
            try:
                self.assertTrue(inside.wait(2));tb.start();self.assertTrue(b_entered.wait(2));self.assertFalse(b_done.wait(.1))
            finally:
                release.set();ta.join(5)
                if tb.ident is not None:tb.join(5)
            self.assertFalse(ta.is_alive());self.assertFalse(tb.is_alive());self.assertFalse(errors)
            self.assertFalse(m.probe_failure('codex','default'))
            self.assertTrue(m.limit_snapshot('codex','default')['fresh'])


class CheckoutLifecycle(unittest.TestCase):
    setUp = manager_tests.ValidationTests.setUp
    tearDown = manager_tests.ValidationTests.tearDown

    def setup_job(self):
        stack=ExitStack();self.addCleanup(stack.close)
        self.fake=FakeEngine();self.calls=[];self.fake_lock=threading.RLock()
        self.payload={'provider':'codex','role':'developer','task':'synthetic','repository':'acme/project','run_id':'e'*24}
        stack.enter_context(patch.object(m,'auth_ready',return_value=True))
        stack.enter_context(patch.object(m,'auth_generation',return_value='same-login'))
        stack.enter_context(patch.object(m,'prepare_job_auth'))
        stack.enter_context(patch.object(m,'limit_availability',return_value={'available':True}))
        stack.enter_context(patch.object(m,'ROLE_PROFILE',{p:{r:'default' for r in m.ROLES} for p in m.PROVIDERS}))
        stack.enter_context(patch.object(m,'engine',side_effect=self.engine))
        stack.enter_context(patch.object(m,'streamed_containers',side_effect=lambda:iter(self.engine('GET','/containers/json'))))

    def engine(self,method,path,payload=None,**kwargs):
        with self.fake_lock:
            self.calls.append((method,path,payload))
            return self.fake(method,path,payload,**kwargs)

    def orphan(self,state='running'):
        jid=self.payload['run_id'][:20]
        fingerprint=hashlib.sha256(json.dumps(self.payload,sort_keys=True).encode()).hexdigest()
        now=int(m.time.time())
        labels={'factory.managed':'true','factory.owner':m.OWNER,'factory.job_id':jid,'factory.role':'checkout','factory.provider':'codex','factory.profile':'default','factory.worker_role':'developer','factory.created_at':str(now),'factory.timeout':'900','factory.run_id':self.payload['run_id'],'factory.request_hash':fingerprint}
        m.save_workspace(jid,{'created':now,'timeout':900,'requires_ack':True,'request_hash':fingerprint,'checkout_name':m.job_name(jid)+'-checkout','checkout_stage':'creating'})
        workspace=m.WORKSPACE_ROOT/jid;workspace.mkdir();(workspace/'partial').write_text('partial checkout')
        seed=m.WORKSPACE_ROOT/'.login-seeds'/jid;seed.mkdir(parents=True);(seed/'auth.json').write_text('synthetic credential copy')
        out=self.fake('POST','/containers/create?name='+m.job_name(jid)+'-checkout',{'Labels':labels,'Env':['FACTORY_GITHUB_TOKEN=synthetic-secret'],'Image':'fake-image'})
        self.fake.containers[m.job_name(jid)+'-checkout']['State']['Status']=state
        return jid,out['Id']

    def test_created_running_exited_orphans_are_removed_before_same_dispatch_retry(self):
        self.setup_job()
        for state in ('created','running','exited','dead'):
            self.fake.containers.clear();self.calls.clear()
            jid,cid=self.orphan(state)
            m.sweep_once()
            self.assertFalse(self.fake.containers)
            self.assertTrue(m.read_workspace(jid))
            self.assertFalse((m.WORKSPACE_ROOT/'.login-seeds'/jid).exists())
            job=m.create_job(self.payload)
            self.assertEqual(job['job_id'],jid)
            starts=[c for c in self.calls if c[0]=='POST' and c[1].endswith('/start')]
            self.assertEqual(len(starts),2) # one fresh helper, one model
            before=len(starts);m.create_job(self.payload)
            self.assertEqual(len([c for c in self.calls if c[0]=='POST' and c[1].endswith('/start')]),before)
            m.delete_workspace(jid)

    def test_lost_create_response_is_cleaned_by_name(self):
        self.setup_job();original=self.engine
        def engine(method,path,payload=None,**kw):
            result=original(method,path,payload,**kw)
            if method=='POST' and path.startswith('/containers/create') and payload['Labels']['factory.role']=='checkout':
                raise m.EngineUnavailable('synthetic lost create response')
            return result
        with patch.object(m,'engine',side_effect=engine):
            with self.assertRaises(m.EngineUnavailable):m.create_job(self.payload)
        self.assertFalse(self.fake.containers)
        self.assertFalse(m.PREPARING_JOBS)
        self.assertEqual(m.create_job(self.payload)['job_id'],self.payload['run_id'][:20])

    def test_conflicting_dispatch_helper_is_never_deleted(self):
        self.setup_job();jid,cid=self.orphan()
        self.fake.containers[m.job_name(jid)+'-checkout']['Config']['Labels']['factory.request_hash']='different'
        with self.assertRaises(m.ApiError):m.create_job(self.payload)
        self.assertTrue(self.fake.containers)

    def test_orphan_does_not_block_its_required_quota_probe(self):
        self.setup_job();self.orphan()
        self.assertEqual(m._start_limit_probe('codex','default')['status'],'checking')
        self.assertFalse(any(n.endswith('-checkout') for n in self.fake.containers))
        self.assertTrue(all(c['Config']['Labels']['factory.role']=='limit-check' for c in self.fake.containers.values()))

    def test_cancel_during_checkout_prevents_model_start_and_retry(self):
        self.setup_job();entered=threading.Event();release=threading.Event();errors=[];original=self.engine
        def engine(method,path,payload=None,**kw):
            result=original(method,path,payload,**kw)
            if (method=='GET' and path.endswith('/json') and result.get('Config',{}).get('Labels',{}).get('factory.role')=='checkout'
                    and result.get('State',{}).get('Status')!='created' and not entered.is_set()):
                entered.set();release.wait(5)
            return result
        def run():
            try:m.create_job(self.payload)
            except BaseException as e:errors.append(e)
        with patch.object(m,'engine',side_effect=engine):
            thread=threading.Thread(target=run);thread.start()
            try:
                self.assertTrue(entered.wait(2))
                handler=Mock();handler.headers={'Content-Length':'2'};handler.command='POST';handler.path='/jobs/'+self.payload['run_id'][:20]+'/cancel';handler.read_json.return_value={}
                code,result=m.Handler.dispatch(handler);self.assertEqual(code,200);self.assertEqual(result['status'],'failed')
            finally:release.set();thread.join(5)
        self.assertEqual(len(errors),1);self.assertIsInstance(errors[0],m.ApiError);self.assertEqual(errors[0].code,409)
        self.assertFalse(self.fake.containers)
        with self.assertRaises(m.ApiError) as error:m.create_job(self.payload)
        self.assertEqual(error.exception.code,409)

    def test_checkout_releases_global_lock_but_keeps_profile_and_capacity_reserved(self):
        self.setup_job();entered=threading.Event();release=threading.Event();errors=[];original=self.engine
        def engine(method,path,payload=None,**kwargs):
            result=original(method,path,payload,**kwargs)
            if (method=='GET' and path.endswith('/json') and result.get('Config',{}).get('Labels',{}).get('factory.role')=='checkout'
                    and result.get('State',{}).get('Status')!='created' and not entered.is_set()):
                entered.set()
                if not release.wait(5):raise AssertionError('test did not release checkout')
            return result
        def run():
            try:m.create_job(self.payload)
            except BaseException as e:errors.append(e)
        with patch.object(m,'engine',side_effect=engine),patch.object(m,'MAX_CONCURRENT',3):
            thread=threading.Thread(target=run);thread.start()
            try:
                self.assertTrue(entered.wait(2));self.assertFalse(m.CREATE_LOCK.locked())
                self.assertEqual(m.pending_checkout(self.payload['run_id'][:20])['status'],'pending')
                m.sweep_once();self.assertTrue(any(n.endswith('-checkout') for n in self.fake.containers))
                with self.assertRaises(m.ApiError) as busy:m.create_job({'role':'reviewer','task':'same login'})
                self.assertEqual(busy.exception.code,429)
                with self.assertRaises(m.ApiError) as probe:m._start_limit_probe('codex','default')
                self.assertEqual(probe.exception.code,429)
                self.assertEqual(m.create_job({'provider':'gemini','role':'planner','task':'independent provider'})['provider'],'gemini')
                with patch.object(m,'MAX_CONCURRENT',1),self.assertRaises(m.ApiError):
                    m.create_job({'provider':'claude','role':'smoke'})
            finally:release.set();thread.join(5)
        self.assertFalse(thread.is_alive());self.assertEqual(errors,[])


class RegistryContract(unittest.TestCase):
    def test_v2_url_contract_matches_at_both_boundaries_without_rewriting(self):
        cases=[('https://github.com/acme/project',True),('https://github.com/Acme/Project',True),
               ('https://github.com/acme/project/',False),('https://github.com/acme/project.git',False),
               (' https://github.com/acme/project',False),('https://github.com/acme/project\n',False),
               ('HTTPS://github.com/acme/project',False),('https://GITHUB.COM/acme/project',False),
               ('https://github.com/.acme/project',False)]
        for url,valid in cases:
            value=credential_tests.sealed();value['repository']=url;text=json.dumps(value)
            for reader in (credential_tests.crypto.document,lambda t:credential_tests.registry_files.parse_entry(t,'x.repo')):
                with self.subTest(url=url,reader=reader):
                    if valid:reader(text)
                    else:
                        with self.assertRaises(ValueError):reader(text)

    def test_moving_registry_branch_is_resolved_once_for_every_file(self):
        app=registry_tests.app;client=app.GitHubClient('synthetic-token');calls=[]
        def get(path,query=None):
            calls.append((path,query))
            if '/commits/' in path:return {'sha':'a'*40},''
            if path.endswith('/contents/repos'):
                return [{'type':'file','name':n+'.repo','path':'repos/'+n+'.repo','size':80} for n in ('one','two')],''
            if '/contents/repos/' in path:
                name=path.rsplit('/',1)[1].removesuffix('.repo');return {'encoding':'base64','content':base64.b64encode(('https://github.com/acme/'+name).encode()).decode()},''
            name=path.rsplit('/',1)[1];return {'full_name':'acme/'+name,'owner':{'type':'Organization','login':'acme'},'has_issues':True,'default_branch':'main'},''
        with patch.object(client,'get',side_effect=get):configs=client.registry('acme/registry','main','repos')
        self.assertEqual(len(configs),2)
        self.assertEqual(len([p for p,q in calls if '/commits/' in p]),1)
        self.assertTrue(all(q=={'ref':'a'*40} for p,q in calls if '/contents/' in p))

    def test_manager_timeout_contract_and_raw_timeout_are_controlled(self):
        response=Mock();response.read.return_value=b'{"status":"running"}'
        with patch.dict('os.environ',{'FACTORY_AGENT_API_TOKEN':'a'*64}), \
             patch.object(lifecycle,'urlopen') as request:
            request.return_value.__enter__.return_value=response
            lifecycle._manager('POST','/jobs',{})
            self.assertEqual(request.call_args.kwargs['timeout'],330)
            request.side_effect=TimeoutError('synthetic-secret')
            with self.assertRaisesRegex(RuntimeError,'Agent manager unreachable') as error:lifecycle._manager('POST','/jobs',{})
            self.assertNotIn('synthetic-secret',str(error.exception))
        root=Path(__file__).parents[1]
        for name in ('02-factory-agent-job.json','07-factory-github-issue-runner.json'):
            data=json.loads((root/'n8n-workflows'/name).read_text())
            for node in data['nodes']:
                p=node.get('parameters',{})
                if p.get('method')=='POST' and (p.get('url','').endswith('/jobs') or '/start' in p.get('url','')):
                    self.assertGreaterEqual(p['options']['timeout'],360000)
