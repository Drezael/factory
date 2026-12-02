"""Engineering findings: deterministic synthetic regressions, no provider calls."""
from contextlib import ExitStack
import copy
import gzip
import hashlib
import importlib.util
import inspect
import json
from pathlib import Path
import tempfile
import threading
import types
import unittest
from unittest.mock import patch

import test_manager as fixtures
import test_limits_monitor as quotas

m=fixtures.manager
ROOT=Path(__file__).resolve().parents[1]
NOW=2000000000
IMAGE='sha256:'+'1'*64
spec=importlib.util.spec_from_file_location('engineering_release_security',ROOT/'release-security.py')
security=importlib.util.module_from_spec(spec);spec.loader.exec_module(security)


def response():
    return {'rateLimits':{'limitId':'codex','primary':{'usedPercent':20,'windowDurationMins':300,'resetsAt':NOW+100},
                         'secondary':{'usedPercent':30,'windowDurationMins':10080,'resetsAt':NOW+200}}}


def result(checked=NOW):
    return {'status':'available','provider':'codex','method':'codex_app_server','model_calls':0,
            'contract_version':1,'checked_at':checked,'reason':'below_threshold',
            'monitored_buckets':['codex'],'minimum_remaining_percent':5,
            'ordinary_usage_allowed':None,'buckets':{'codex':{'reached_type':None,'spend_control_reached':None,
            'windows':[{'window':'primary','used_percent':20,'remaining_percent':80,'window_minutes':300,'resets_at':NOW+100},
                       {'window':'secondary','used_percent':30,'remaining_percent':70,'window_minutes':10080,'resets_at':NOW+200}]}}}


class Engine(fixtures.FakeEngine):
    def __init__(self):super().__init__();self.starts=[]
    def __call__(self,method,path,payload=None,**kwargs):
        if path.startswith('/images/'):
            return {'Id':IMAGE,'Config':{'Labels':{'factory.codex.credential-policy':'deny-auth-v1'}}}
        if method=='POST' and path.endswith('/unpause'):
            item=next(c for c in self.containers.values() if c['Id']==path.split('/')[2])
            item['State']['Status']='running';item['State']['Running']=True;return {}
        out=super().__call__(method,path,payload,**kwargs)
        if method=='POST' and path.startswith('/containers/create'):
            next(c for c in self.containers.values() if c['Id']==out['Id'])['Image']=IMAGE
        if method=='POST' and path.endswith('/start'):self.starts.append(path)
        return out


class Lifecycle(unittest.TestCase):
    setUp=fixtures.ValidationTests.setUp
    tearDown=fixtures.ValidationTests.tearDown
    def prepare(self):
        stack=ExitStack();self.addCleanup(stack.close);self.fake=Engine()
        for name,value in [('engine',self.fake),('streamed_containers',lambda:[]),('LIMIT_ENABLED',False),
                           ('auth_ready',lambda *a:True),('auth_generation',lambda *a:'gen'),('prepare_job_auth',lambda *a:None)]:
            stack.enter_context(patch.object(m,name,value))
        self.payload={'provider':'codex','role':'developer','task':'synthetic','run_id':'a'*24}
    def pending(self):
        with patch.object(m,'start_model_container',side_effect=RuntimeError('synthetic manager crash')):
            with self.assertRaises(RuntimeError):m.create_job(self.payload)
        return next(iter(self.fake.containers.values()))
    def cancel(self):
        handler=types.SimpleNamespace(command='POST',path='/jobs/'+('a'*20)+'/cancel',read_json=lambda:{})
        return m.Handler.dispatch(handler)
    def test_ea001_cancel_created_then_retry_never_starts(self):
        self.prepare();self.pending();self.cancel()
        try:m.create_job(self.payload)
        except m.ApiError:pass
        self.assertFalse(self.fake.starts)
    def test_ea003_creation_uses_checked_immutable_image(self):
        self.prepare();m.create_job(self.payload)
        self.assertEqual(next(iter(self.fake.containers.values()))['Config']['Image'],IMAGE)


class QuotaContract(unittest.TestCase):
    def test_ea002_present_invalid_window_never_allows(self):
        raw=response();raw['rateLimits']['secondary']['usedPercent']=101
        self.assertEqual(quotas.probe.parse_codex_limits(raw)['status'],'unknown')
    def test_ea006_reset_expired_invalidates_measurement(self):
        item=quotas.fake_container(timestamp=NOW-10);item['Labels']['factory.auth_generation']='gen'
        data=result(NOW-5);data['buckets']['codex']['windows'][0]['resets_at']=NOW
        with tempfile.TemporaryDirectory() as root,patch.object(m,'WORKSPACE_ROOT',Path(root)), \
             patch.object(m,'LIMIT_ENABLED',True),patch.object(m,'LIMIT_UNKNOWN_POLICY','allow'), \
             patch.object(m,'auth_ready',return_value=True),patch.object(m,'auth_generation',return_value='gen'), \
             patch.object(m,'_probe_result',return_value=data),patch.object(m.time,'time',return_value=NOW):
            self.assertFalse(m.limit_availability('codex','developer',[item])['available'])


def release_fixture(root, *, empty=False):
    (root/'images.tsv').write_text('image\timage_id\tplatform\n'+('' if empty else 'factory-manager:locked\t'+IMAGE+'\tlinux/amd64\n'))
    (root/'remediation-evidence.json').write_text('{"images":{}}')
    (root/'curl-advisories.json').write_text('{}')
    doc={'matches':[],'source':{'type':'image','target':{'imageID':IMAGE,'os':'linux','architecture':'amd64','userInput':IMAGE}}}
    with gzip.open(root/(IMAGE[7:]+'.vulnerabilities.json.gz'),'wt') as f:json.dump(doc,f)
    with gzip.open(root/(IMAGE[7:]+'.spdx.json.gz'),'wt') as f:json.dump({'name':IMAGE,'spdxVersion':'SPDX-2.3','packages':[]},f)


def evaluate(root,verify=False):
    # The new explicit partial-scope API is not present on the vulnerable baseline.
    kwargs={'components':{'manager':'factory-manager:locked'}} if 'components' in inspect.signature(security.evaluate).parameters else {}
    return security.evaluate(root,verify=verify,**kwargs)


class ReleaseContract(unittest.TestCase):
    def test_ea004_header_only_inventory_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);release_fixture(root,empty=True)
            with self.assertRaises(ValueError):evaluate(root)
    def test_ea005_no_runtime_hash_success_without_checked_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);release_fixture(root)
            metadata=json.dumps([{'Id':IMAGE,'Os':'linux','Architecture':'amd64'}])
            with patch.object(security,'command',return_value=metadata):out=evaluate(root,verify=True)
            self.assertFalse(out['verified_runtime_hashes'])


class CancellationRegression(unittest.TestCase):
    setUp=fixtures.ValidationTests.setUp
    tearDown=fixtures.ValidationTests.tearDown
    prepare=Lifecycle.prepare
    pending=Lifecycle.pending
    cancel=Lifecycle.cancel

    def test_running_completed_and_repeated_cancellation_preserve_result(self):
        for state in ('running','paused','exited'):
            with self.subTest(state=state):
                self.prepare();self.payload['run_id']=hashlib.sha256(state.encode()).hexdigest()[:24]
                info=self.pending();jobid=self.payload['run_id'][:20]
                info['State']={'Status':state,'Running':state=='running','ExitCode':0}
                with patch.object(m,'engine',side_effect=self.fake):
                    first=m.cancel_job(jobid);second=m.cancel_job(jobid)
                self.assertEqual(first['status'],second['status'])
                self.assertEqual(first['status'],'succeeded' if state=='exited' else 'failed')
                with self.assertRaises(m.ApiError):m.create_job(self.payload)
                self.assertFalse(self.fake.starts)

    def test_tombstone_survives_delete_ack_sweep_and_new_manager(self):
        self.prepare();self.pending();self.cancel();jobid='a'*20
        m.acknowledge_workspace(jobid);m.delete_workspace(jobid);m.sweep_once()
        self.assertTrue(m.cancellation(jobid))
        self.assertTrue(m.pending_checkout(jobid)['cancelled'])
        spec=importlib.util.spec_from_file_location('restarted_engineering_manager',ROOT/'manager/server.py')
        fresh=importlib.util.module_from_spec(spec);spec.loader.exec_module(fresh)
        fresh.WORKSPACE_ROOT=m.WORKSPACE_ROOT
        with patch.object(fresh,'engine',side_effect=AssertionError('cancelled dispatch touched Docker')):
            with self.assertRaises(fresh.ApiError):fresh.create_job(self.payload)
        self.assertFalse(self.fake.starts)

    def test_cancel_without_container_after_checkout_and_workspace_cleanup(self):
        self.prepare();self.pending();self.fake.containers.clear()
        seed=m.WORKSPACE_ROOT/'.login-seeds'/('a'*20);seed.mkdir(parents=True)
        (seed/'auth.json').write_text('synthetic')
        self.cancel();self.assertFalse(seed.exists());m.delete_workspace('a'*20)
        with self.assertRaises(m.ApiError):m.create_job(self.payload)
        self.assertFalse(self.fake.starts)

    def test_lost_create_and_start_responses_cannot_revive_cancelled_job(self):
        for operation in ('create','start'):
            with self.subTest(operation=operation):
                self.prepare();self.payload['run_id']=('b' if operation=='create' else 'c')*24
                fake=self.fake
                def engine(method,path,payload=None,**kw):
                    out=fake(method,path,payload,**kw)
                    if method=='POST' and ('/create?' in path if operation=='create' else path.endswith('/start')):
                        if operation=='start':next(iter(fake.containers.values()))['State']={'Status':'running','Running':True,'ExitCode':0}
                        raise m.EngineError(502,'synthetic lost response')
                    return out
                with patch.object(m,'engine',side_effect=engine):
                    with self.assertRaises(m.EngineError):m.create_job(self.payload)
                m.cancel_job(self.payload['run_id'][:20]);starts=len(fake.starts)
                with self.assertRaises(m.ApiError):m.create_job(self.payload)
                self.assertEqual(len(fake.starts),starts)

    def test_cancellation_persistence_failure_never_reports_success(self):
        self.prepare();info=self.pending()
        with patch.object(m.os,'fsync',side_effect=OSError('synthetic disk failure')):
            with self.assertRaises(OSError):self.cancel()
        self.assertIn(info['Name'],self.fake.containers)
        self.assertFalse(self.fake.starts)

    def test_cancel_first_wins_against_concurrent_start(self):
        self.prepare();info=self.pending();inside=threading.Event();release=threading.Event();errors=[]
        original=m.durable_json
        def persist(path,data):
            original(path,data)
            if '.factory-cancellations' in str(path):
                inside.set();self.assertTrue(release.wait(3))
        def cancel():
            try:self.cancel()
            except BaseException as e:errors.append(e)
        def start():
            try:m.start_model_container(info)
            except m.ApiError:pass
            except BaseException as e:errors.append(e)
        with patch.object(m,'durable_json',side_effect=persist):
            a=threading.Thread(target=cancel);a.start();self.assertTrue(inside.wait(3))
            b=threading.Thread(target=start);b.start();release.set();a.join(3);b.join(3)
        self.assertFalse(a.is_alive());self.assertFalse(b.is_alive());self.assertFalse(errors)
        self.assertFalse(self.fake.starts)

    def test_start_first_then_cancel_is_serialized(self):
        self.prepare();info=self.pending();inside=threading.Event();release=threading.Event();errors=[]
        fake=self.fake
        def engine(method,path,payload=None,**kw):
            if method=='POST' and path.endswith('/start'):
                inside.set();self.assertTrue(release.wait(3));out=fake(method,path,payload,**kw)
                info['State']={'Status':'running','Running':True,'ExitCode':0};return out
            return fake(method,path,payload,**kw)
        def start():
            try:m.start_model_container(info)
            except BaseException as e:errors.append(e)
        def cancel():
            try:self.cancel()
            except BaseException as e:errors.append(e)
        with patch.object(m,'engine',side_effect=engine):
            a=threading.Thread(target=start);a.start();self.assertTrue(inside.wait(3))
            b=threading.Thread(target=cancel);b.start();release.set();a.join(3);b.join(3)
        self.assertFalse(errors);self.assertEqual(len(self.fake.starts),1)
        self.assertTrue(m.cancellation('a'*20));self.assertFalse(info['State']['Running'])
        with self.assertRaises(m.ApiError):m.create_job(self.payload)

    def test_legacy_checkout_cancellation_migrates_before_deletion(self):
        self.prepare();self.pending();record=m.read_workspace('a'*20)
        record['preparation_cancelled']=True;m.save_workspace('a'*20,record)
        m.read_workspace('a'*20);m.delete_workspace('a'*20)
        self.assertTrue(m.cancellation('a'*20))
        with self.assertRaises(m.ApiError):m.resume_job('a'*20,self.payload['run_id'],record['request_hash'])

    def test_normal_retry_and_independent_job_unaffected(self):
        self.prepare();self.pending();self.cancel()
        second=dict(self.payload,run_id='d'*24)
        job=m.create_job(second);count=len(self.fake.starts)
        self.assertEqual(m.create_job(second)['job_id'],job['job_id'])
        self.assertEqual(len(self.fake.starts),count)
        self.assertEqual(count,1)


class ImageRegression(unittest.TestCase):
    setUp=fixtures.ValidationTests.setUp
    tearDown=fixtures.ValidationTests.tearDown
    prepare=Lifecycle.prepare
    pending=Lifecycle.pending

    def test_bad_image_metadata_never_creates_any_container(self):
        self.prepare()
        for meta in (None,[],{}, {'Id':IMAGE,'Config':{}}, {'Id':'mutable','Config':{'Labels':{'factory.codex.credential-policy':'deny-auth-v1'}}},
                     {'Id':IMAGE,'Config':{'Labels':{'factory.codex.credential-policy':'wrong'}}}):
            with self.subTest(metadata=meta),patch.object(m,'engine',return_value=meta):
                with self.assertRaises(m.ApiError):m.codex_worker_image()
        self.assertFalse(self.fake.containers)

    def test_tag_changes_never_change_pinned_checkout_or_model(self):
        for phase in ('inspection','checkout','model_create','start'):
            self.prepare();self.payload.update(repository='acme/project',run_id=hashlib.sha256(phase.encode()).hexdigest()[:24])
            fake=self.fake;tag=[IMAGE];tag_reads=[];created=[]
            def engine(method,path,payload=None,**kw):
                if path.startswith('/images/'):
                    if 'sha256' not in path:
                        tag_reads.append(path);out={'Id':tag[0],'Config':{'Labels':{'factory.codex.credential-policy':'deny-auth-v1'}}}
                        if phase=='inspection':tag[0]='sha256:'+'2'*64
                        return out
                    return fake(method,path,payload,**kw)
                if method=='POST' and '/create?' in path:
                    created.append(payload)
                    if phase=='model_create' and payload['Labels']['factory.role']=='developer':tag[0]='sha256:'+'2'*64
                if phase=='checkout' and method=='GET' and path.endswith('/json'):
                    item=next((c for c in fake.containers.values() if c['Id']==path.split('/')[2]),None)
                    if item and item['Config']['Labels']['factory.role']=='checkout' and item['State']['Status']!='created':tag[0]='sha256:'+'2'*64
                if phase=='start' and method=='POST' and path.endswith('/start'):
                    item=next(c for c in fake.containers.values() if c['Id']==path.split('/')[2])
                    if item['Config']['Labels']['factory.role']=='developer':tag[0]='sha256:'+'2'*64
                return fake(method,path,payload,**kw)
            with patch.object(m,'engine',side_effect=engine):m.create_job(self.payload)
            self.assertEqual(len(tag_reads),1)
            self.assertEqual([c['Image'] for c in created],[IMAGE,IMAGE])
            self.assertEqual(len(fake.starts),2)

    def test_actual_image_mismatch_and_deleted_image_remove_pending_seed_allow_retry(self):
        for failure in ('actual','deleted'):
            self.prepare();self.payload['run_id']=hashlib.sha256(failure.encode()).hexdigest()[:24]
            info=self.pending();jobid=self.payload['run_id'][:20]
            seed=m.WORKSPACE_ROOT/'.login-seeds'/jobid;seed.mkdir(parents=True)
            (seed/'auth.json').write_text('synthetic')
            if failure=='actual':info['Image']='sha256:'+'2'*64
            def unavailable(*a,**k):raise m.EngineError(404,'synthetic image missing')
            with patch.object(m,'codex_worker_image',side_effect=unavailable) if failure=='deleted' else ExitStack():
                with self.assertRaises((m.ApiError,m.EngineError)):m.resume_job(jobid,self.payload['run_id'],info['Config']['Labels']['factory.request_hash'])
            self.assertFalse(seed.exists());self.assertFalse(self.fake.containers)
            self.assertTrue(m.read_workspace(jobid));m.create_job(self.payload)
            self.assertEqual(len(self.fake.starts),1)


class StrictCodex(unittest.TestCase):
    def test_numeric_window_boundaries_and_partial_damage(self):
        bad=[-1,101,True,False,'20',20.5,20.0,None,[],{},float('nan'),float('inf'),-float('inf'),10**10000]
        for kind in ('primary','secondary'):
            for value in bad:
                with self.subTest(window=kind,type=type(value).__name__):
                    raw=response();raw['rateLimits'][kind]['usedPercent']=value
                    self.assertEqual(quotas.probe.parse_codex_limits(raw)['status'],'unknown')
        self.assertEqual(quotas.probe.parse_codex_limits(response())['status'],'available')

    def test_optional_windows_duration_reset_and_required_fields(self):
        raw=response();del raw['rateLimits']['secondary']
        for field in ('windowDurationMins','resetsAt'):raw['rateLimits']['primary'].pop(field)
        out=quotas.probe.parse_codex_limits(raw)
        self.assertEqual(out['status'],'available');self.assertIsNone(out['buckets']['codex']['windows'][0]['resets_at'])
        raw['rateLimits']['primary']=None
        self.assertEqual(quotas.probe.parse_codex_limits(raw)['reason'],'no_reported_windows')
        for field,bad in [('windowDurationMins',[-1,0,True,'300',[],float('inf'),10**10000]),
                          ('resetsAt',[-1,True,'2000000000',{},float('nan'),10**10000])]:
            for value in bad:
                with self.subTest(field=field,value_type=type(value).__name__):
                    raw=response();raw['rateLimits']['primary'][field]=value
                    self.assertEqual(quotas.probe.parse_codex_limits(raw)['status'],'unknown')
        raw=response();del raw['rateLimits']['primary']['usedPercent']
        self.assertEqual(quotas.probe.parse_codex_limits(raw)['status'],'unknown')

    def test_buckets_conflicts_missing_and_explicit_provider_blocks(self):
        raw=response();raw['rateLimitsByLimitId']={'codex':copy.deepcopy(raw['rateLimits'])}
        self.assertEqual(quotas.probe.parse_codex_limits(raw)['status'],'available')
        raw['rateLimitsByLimitId']['codex']['secondary']['usedPercent']=99
        self.assertEqual(quotas.probe.parse_codex_limits(raw)['status'],'unknown')
        with patch.dict(quotas.probe.os.environ,{'FACTORY_LIMIT_CODEX_BUCKETS':'codex,other'}):
            self.assertEqual(quotas.probe.parse_codex_limits(response())['reason'],'requested_limit_bucket_missing')
        for flag,value in [('rateLimitReachedType','rate_limit_reached'),('spendControlReached',True)]:
            raw=response();raw['rateLimits'][flag]=value
            self.assertEqual(quotas.probe.parse_codex_limits(raw)['status'],'exhausted')
        raw=response();raw['ordinaryUsageAllowed']=False
        self.assertEqual(quotas.probe.parse_codex_limits(raw)['status'],'exhausted')
        for remaining,expected in [(4,'exhausted'),(5,'exhausted'),(6,'available')]:
            raw=response();raw['rateLimits']['primary']['usedPercent']=100-remaining
            self.assertEqual(quotas.probe.parse_codex_limits(raw)['status'],expected)

    def test_large_deep_cycles_invalid_shapes_and_bucket_keys(self):
        cycle={};cycle['cycle']=cycle
        nested={};cursor=nested
        for _ in range(25):cursor['child']={};cursor=cursor['child']
        values=[None,True,[],{}, {'rateLimits':[]}, {'rateLimits':{} ,'rateLimitsByLimitId':[]},cycle]
        for extra in (nested,{'x':'x'*70000},{'x':[0]*5000}):
            raw=response();raw['ignored']=extra;values.append(raw)
        for value in values:self.assertEqual(quotas.probe.parse_codex_limits(value)['status'],'unknown')
        for key in ('','bad/name','a'*65):
            raw=response();raw['rateLimitsByLimitId']={key:{}}
            self.assertEqual(quotas.probe.parse_codex_limits(raw)['status'],'unknown')

    def test_manager_rederives_status_and_rejects_all_tampering(self):
        for mutate in (
            lambda d:d.update(provider='claude'),lambda d:d.update(model_calls=True),
            lambda d:d.update(monitored_buckets=['other']),lambda d:d.update(minimum_remaining_percent=0),
            lambda d:d.update(checked_at=float('nan')),lambda d:d.update(checked_at=NOW+100),
            lambda d:d['buckets']['codex']['windows'][0].update(remaining_percent=100),
            lambda d:d['buckets']['codex']['windows'][0].update(used_percent=101),
            lambda d:d['buckets']['codex'].update(reached_type='rate_limit_reached'),
            lambda d:d.update(ordinary_usage_allowed=False),lambda d:d.pop('ordinary_usage_allowed'),
            lambda d:d['buckets']['codex'].pop('spend_control_reached')):
            data=result();mutate(data)
            with self.subTest(mutation=mutate),patch.object(m,'inspected',return_value={'Image':IMAGE,'Config':{'Labels':{
                    'factory.provider':'codex','factory.profile':'default','factory.created_at':str(NOW-10),'factory.probe_image':IMAGE}}}), \
                 patch.object(m,'job_info',return_value={'status':'succeeded','result':data}),patch.object(m.time,'time',return_value=NOW):
                out=m._probe_result({'Labels':{'factory.provider':'codex','factory.profile':'default','factory.job_id':'f'*20}})
                self.assertEqual(out['status'],'unknown');self.assertFalse(out.get('contract_safe'))

    def test_unsafe_unknown_never_uses_allow_legitimate_fresh_unknown_can(self):
        item=quotas.fake_container(timestamp=NOW-10);item['Labels']['factory.auth_generation']='gen'
        unsafe=result();unsafe['buckets']['codex']['windows'][0]['remaining_percent']=100
        legitimate=m.codex_usage.envelope({'status':'unknown','reason':'codex_rate_limits_timeout'},now=NOW-1)
        with tempfile.TemporaryDirectory() as root,patch.object(m,'WORKSPACE_ROOT',Path(root)), \
             patch.object(m,'auth_ready',return_value=True),patch.object(m,'auth_generation',return_value='gen'), \
             patch.object(m,'LIMIT_ENABLED',True),patch.object(m,'LIMIT_UNKNOWN_POLICY','allow'),patch.object(m.time,'time',return_value=NOW):
            with patch.object(m,'_probe_result',return_value=unsafe):
                self.assertFalse(m.limit_availability('codex','developer',[item])['available'])
            with patch.object(m,'_probe_result',return_value=legitimate):
                self.assertTrue(m.limit_availability('codex','developer',[item])['available'])
            with patch.object(m,'_probe_result',return_value=legitimate),patch.object(m.time,'time',return_value=NOW+400):
                self.assertFalse(m.limit_availability('codex','developer',[item])['available'])


class CodexTime(unittest.TestCase):
    setUp=fixtures.ValidationTests.setUp
    tearDown=fixtures.ValidationTests.tearDown
    pending=Lifecycle.pending
    def prepare(self):
        Lifecycle.prepare(self);self.clock=NOW;self.data=result(NOW-5)
        self.probe=quotas.fake_container(timestamp=NOW-10);self.probe['Labels']['factory.auth_generation']='gen'
        stack=ExitStack();self.addCleanup(stack.close)
        stack.enter_context(patch.object(m,'LIMIT_ENABLED',True))
        stack.enter_context(patch.object(m,'LIMIT_UNKNOWN_POLICY','allow'))
        stack.enter_context(patch.object(m.time,'time',side_effect=lambda:self.clock))
        stack.enter_context(patch.object(m,'_probe_result',side_effect=lambda *a:self.data))
        fake=self.fake
        def engine(method,path,payload=None,**kw):
            out=fake(method,path,payload,**kw)
            return out+[self.probe] if path.startswith('/containers/json') else out
        stack.enter_context(patch.object(m,'engine',side_effect=engine))
    def test_measurement_age_future_reset_and_custom_ttl_boundaries(self):
        self.prepare()
        for mode,available in [('fresh',True),('ttl',False),('future',False),('invalid',False),
                                ('reset_equal',False),('reset_before',False),('reset_after',True)]:
            self.data=result(NOW-5)
            if mode=='ttl':self.clock=NOW+296
            else:self.clock=NOW
            if mode=='future':self.data['checked_at']=NOW+3
            if mode=='invalid':self.data['checked_at']=True
            if mode.startswith('reset'):self.data['buckets']['codex']['windows'][1]['resets_at']=NOW+({'reset_equal':0,'reset_before':-1,'reset_after':1}[mode])
            with self.subTest(mode=mode):self.assertEqual(m.limit_availability('codex','developer')['available'],available)
        self.clock=NOW
        with patch.object(m,'LIMIT_REFRESH_SEC',4):self.assertFalse(m.limit_availability('codex','developer')['available'])

    def test_expiry_during_checkout_create_probe_io_and_last_login(self):
        for phase in ('checkout','create','probe_io','last_login'):
            self.prepare();self.payload.update(run_id=hashlib.sha256(phase.encode()).hexdigest()[:24],repository='acme/project')
            original=m.engine;reads=[0];admissions=[0];after=[False]
            def engine(method,path,payload=None,**kw):
                out=original(method,path,payload,**kw)
                if phase=='checkout' and method=='POST' and path.endswith('/start'):self.clock=NOW+301
                if phase=='create' and method=='POST' and '/create?' in path and payload['Labels']['factory.role']=='developer':self.clock=NOW+301
                return out
            def probe(*a):
                reads[0]+=1
                if phase=='probe_io' and reads[0]>=2:self.clock=NOW+301
                return self.data
            original_admission=m.limit_availability
            def admission(*a,**kw):
                out=original_admission(*a,**kw);admissions[0]+=1
                if admissions[0]>=2:after[0]=True
                return out
            def generation(*a):
                if phase=='last_login' and after[0]:self.clock=NOW+301
                return 'gen'
            with patch.object(m,'engine',side_effect=engine),patch.object(m,'_probe_result',side_effect=probe), \
                 patch.object(m,'limit_availability',side_effect=admission),patch.object(m,'auth_generation',side_effect=generation):
                with self.subTest(phase=phase),self.assertRaises(m.ApiError):m.create_job(self.payload)
            # Helpers are deleted; the only permissible start is the checkout.
            self.assertLessEqual(len(self.fake.starts),1)
            self.assertFalse(self.fake.containers)
            self.assertTrue(m.read_workspace(self.payload['run_id'][:20]))

    def test_expired_resume_releases_profile_then_fresh_retry_and_disabled_monitor(self):
        self.prepare();self.pending();self.clock=NOW+301
        with self.assertRaises(m.ApiError):m.create_job(self.payload)
        self.assertFalse(self.fake.containers)
        self.data=result(self.clock);self.probe['Labels']['factory.created_at']=str(self.clock)
        for w in self.data['buckets']['codex']['windows']:w['resets_at']=self.clock+500
        m.create_job(self.payload);self.assertEqual(len(self.fake.starts),1)
        self.clock+=1000
        m.create_job(self.payload);self.assertEqual(len(self.fake.starts),1)
        with patch.object(m,'LIMIT_ENABLED',False):
            m.create_job(dict(self.payload,run_id='e'*24));self.assertEqual(len(self.fake.starts),2)


def add_release_image(root,reference,identity):
    with (root/'images.tsv').open('a') as f:f.write(reference+'\t'+identity+'\tlinux/amd64\n')
    for suffix,data in [('spdx',{'name':identity,'spdxVersion':'SPDX-2.3','packages':[]}),
        ('vulnerabilities',{'matches':[],'source':{'type':'image','target':{'imageID':identity,'userInput':identity,'os':'linux','architecture':'amd64'}}})]:
        with gzip.open(root/(identity[7:]+'.'+suffix+'.json.gz'),'wt') as f:json.dump(data,f)


class InventoryRegression(unittest.TestCase):
    def test_manifest_empty_missing_columns_invalid_entries_and_duplicates(self):
        variants=['','image\timage_id\tplatform\n','image\timage_id\nref\t'+IMAGE+'\n',
                  'image\timage_id\tplatform\ninvalid image\t'+IMAGE+'\tlinux/amd64\n',
                  'image\timage_id\tplatform\nfactory-manager:locked\tbad\tlinux/amd64\n',
                  'image\timage_id\tplatform\nfactory-manager:locked\t'+IMAGE+'\twindows/amd64\n']
        for variant in variants:
            with self.subTest(manifest=variant),tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);release_fixture(root);(root/'images.tsv').write_text(variant)
                with self.assertRaises(ValueError):evaluate(root)
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);release_fixture(root)
            with (root/'images.tsv').open('a') as f:f.write('factory-manager:locked\t'+IMAGE+'\tlinux/amd64\n')
            with self.assertRaises(ValueError):evaluate(root)

    def test_missing_corrupt_wrong_source_and_invalid_scanner_structures(self):
        for bad in ('missing','corrupt','wrong_image','wrong_spdx','bad_matches','bad_severity','bad_fix'):
            with self.subTest(case=bad),tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);release_fixture(root);path=root/(IMAGE[7:]+'.vulnerabilities.json.gz')
                if bad=='missing':path.unlink()
                elif bad=='corrupt':path.write_bytes(b'not gzip')
                elif bad=='wrong_spdx':
                    with gzip.open(root/(IMAGE[7:]+'.spdx.json.gz'),'wt') as f:json.dump({'name':'other','packages':[]},f)
                else:
                    with gzip.open(path,'rt') as f:data=json.load(f)
                    if bad=='wrong_image':data['source']['target']['imageID']='sha256:'+'2'*64
                    if bad=='bad_matches':data['matches']={}
                    if bad in ('bad_severity','bad_fix'):
                        data['matches']=[{'vulnerability':{'id':'synthetic','severity':7 if bad=='bad_severity' else 'Low','fix':{'state':'fixed','versions':{}} if bad=='bad_fix' else {}},'artifact':{'name':'synthetic','version':'1'}}]
                    with gzip.open(path,'wt') as f:json.dump(data,f)
                with self.assertRaises(ValueError):evaluate(root)

    def test_full_scope_independent_of_inventory_and_shared_image_ids_allowed(self):
        from release_inventory_contract import expected_images
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);release_fixture(root)
            with self.assertRaises(ValueError):security.evaluate(root)
            (root/'images.tsv').write_text('image\timage_id\tplatform\n')
            for reference in expected_images().values():add_release_image(root,reference,IMAGE)
            out=security.evaluate(root)
            self.assertEqual(out['inventory_scope'],'full');self.assertTrue(out['full_release_scope'])
            self.assertEqual(len(out['images']),7)
            rows=(root/'images.tsv').read_text().splitlines();(root/'images.tsv').write_text('\n'.join(rows[:-1])+'\n')
            with self.assertRaises(ValueError):security.evaluate(root)

    def test_explicit_partial_scope_is_not_full_and_cannot_omit_expected_component(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);release_fixture(root);out=evaluate(root)
            self.assertEqual(out['inventory_scope'],'partial');self.assertFalse(out['full_release_scope'])
            with self.assertRaises(ValueError):security.evaluate(root,components={'manager':'factory-manager:locked','codex':'factory-codex:locked'})
            import subprocess,sys
            r=subprocess.run([sys.executable,str(ROOT/'release-security.py'),str(root),'--scope','full','--component','manager=factory-manager:locked'],capture_output=True)
            self.assertNotEqual(r.returncode,0)

    def test_conflicting_shared_identity_platform_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);release_fixture(root);add_release_image(root,'factory-codex:locked',IMAGE)
            p=root/'images.tsv';p.write_text(p.read_text().replace('factory-codex:locked\t'+IMAGE+'\tlinux/amd64','factory-codex:locked\t'+IMAGE+'\tlinux/arm64'))
            with self.assertRaises(ValueError):security.evaluate(root,components={'manager':'factory-manager:locked','codex':'factory-codex:locked'})


class RuntimeVerification(unittest.TestCase):
    def proof(self,root,identity):
        files={p:'a'*64 for p in ('/usr/bin/curl','/usr/local/bin/python3.12','/lib/libcurl.so.4','/lib/libcurl-gnutls.so.4')}
        data={'images':{identity:{'kind':'worker','files_sha256':files}}}
        (root/'remediation-evidence.json').write_text(json.dumps(data));return files
    def test_no_verify_means_no_runtime_calls_or_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);release_fixture(root)
            with patch.object(security,'command',side_effect=AssertionError('unexpected Docker')):out=evaluate(root)
            row=out['images'][0]
            self.assertFalse(out['verification_requested']);self.assertFalse(out['verified_runtime_hashes'])
            self.assertEqual(row['image_identity_verification']['status'],'not_run')
            self.assertEqual(row['runtime_hash_verification']['status'],'not_applicable')
    def test_every_identity_and_platform_checked_even_without_remediation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);release_fixture(root);metadata=json.dumps([{'Id':IMAGE,'Os':'linux','Architecture':'amd64'}])
            with patch.object(security,'command',return_value=metadata) as command:out=evaluate(root,True)
            command.assert_called_once_with('docker','image','inspect','factory-manager:locked')
            row=out['images'][0];self.assertTrue(row['image_identity_verified']);self.assertTrue(row['platform_verified'])
            self.assertFalse(out['verified_runtime_hashes']);self.assertEqual(out['verified_files'],0)
    def test_identity_platform_missing_image_and_docker_failure_are_not_success(self):
        import subprocess
        for problem in ('identity','platform','missing','engine'):
            with self.subTest(problem=problem),tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);release_fixture(root)
                doc=[{'Id':IMAGE if problem!='identity' else 'sha256:'+'2'*64,'Os':'linux','Architecture':'arm64' if problem=='platform' else 'amd64'}]
                effect=subprocess.CalledProcessError(1,'docker') if problem in ('missing','engine') else None
                with patch.object(security,'command',return_value=json.dumps(doc),side_effect=effect):
                    with self.assertRaises(security.VerificationFailure) as error:evaluate(root,True)
                row=error.exception.images[0]
                self.assertIn('failed',(row['image_identity_verification']['status'],row['platform_verification']['status']))
                self.assertEqual(row['runtime_hash_verification']['verified_files'],0)
    def test_actual_hash_verifier_rejects_mismatch_missing_file_and_docker_failure(self):
        import subprocess
        for result in ('{}','{"/file":"bad"}',None):
            with self.subTest(result=result),patch.object(security,'command',return_value=result,side_effect=subprocess.CalledProcessError(1,'docker') if result is None else None):
                with self.assertRaises((ValueError,subprocess.CalledProcessError)):security.verify_files('synthetic',{'/file':'a'*64},True)
    def test_mixed_requirements_count_only_actual_hashes_and_record_not_run_on_failure(self):
        second='sha256:'+'2'*64
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);release_fixture(root);add_release_image(root,'factory-codex:locked',second)
            expected={'manager':'factory-manager:locked','codex':'factory-codex:locked'};files=self.proof(root,second)
            def command(*args):
                if args[:3]==('docker','image','inspect'):
                    return json.dumps([{'Id':IMAGE if args[3]=='factory-manager:locked' else second,'Os':'linux','Architecture':'amd64'}])
                return ''
            with patch.object(security,'command',side_effect=command),patch.object(security,'verify_files') as hashes:
                out=security.evaluate(root,True,components=expected)
            hashes.assert_called_once_with('factory-codex:locked',files,True)
            self.assertTrue(out['verified_runtime_hashes']);self.assertEqual(out['verified_files'],4)
            self.assertEqual(out['images'][0]['runtime_hash_verification']['status'],'not_applicable')
            self.assertEqual(out['images'][1]['remediation_verification']['status'],'passed')
            with patch.object(security,'command',side_effect=OSError('synthetic Docker unavailable')):
                with self.assertRaises(security.VerificationFailure) as error:security.evaluate(root,True,components=expected)
            self.assertEqual(error.exception.images[1]['image_identity_verification']['status'],'not_run')
            with patch.object(security,'command',side_effect=command),patch.object(security,'verify_files',side_effect=ValueError('synthetic hash mismatch')):
                with self.assertRaises(security.VerificationFailure) as error:security.evaluate(root,True,components=expected)
            self.assertEqual(error.exception.images[1]['runtime_hash_verification']['status'],'failed')


class CodexTransport(unittest.TestCase):
    def test_bad_json_rpc_and_oversized_stream_never_become_legitimate_unknown(self):
        import io
        for text in ('[]\n','NaN\n','{"id":true}\n','not json\n','x'*70000+'\n'):
            process=types.SimpleNamespace(stdin=io.StringIO(),stdout=io.StringIO(text),poll=lambda:0)
            with self.subTest(case=text[:20]),patch.object(quotas.probe.subprocess,'Popen',return_value=process):
                out=quotas.probe.codex()
            self.assertEqual(out['reason'],'invalid_codex_response')
            env=m.codex_usage.envelope(out,now=NOW)
            self.assertFalse(env['contract_safe'])
    def test_actual_protocol_only_sends_initialization_and_quota_read(self):
        import io
        stream=io.StringIO(json.dumps({'id':1,'result':{}})+'\n'+json.dumps({'id':2,'result':response()})+'\n')
        process=types.SimpleNamespace(stdin=io.StringIO(),stdout=stream,poll=lambda:0)
        with patch.object(quotas.probe.subprocess,'Popen',return_value=process):out=quotas.probe.codex()
        self.assertEqual(out['status'],'available')
        self.assertEqual([json.loads(l)['method'] for l in process.stdin.getvalue().splitlines()],
                         ['initialize','initialized','account/rateLimits/read'])


class CancelHTTPCompatibility(unittest.TestCase):
    setUp=fixtures.ValidationTests.setUp
    tearDown=fixtures.ValidationTests.tearDown
    prepare=Lifecycle.prepare
    pending=Lifecycle.pending
    def test_existing_n8n_empty_post_and_explicit_json_are_both_supported(self):
        for length in (None,'0','2'):
            self.prepare();self.payload['run_id']=hashlib.sha256(str(length).encode()).hexdigest()[:24]
            self.pending();jobid=self.payload['run_id'][:20]
            headers={} if length is None else {'Content-Length':length}
            handler=types.SimpleNamespace(command='POST',path='/jobs/'+jobid+'/cancel',headers=headers,read_json=lambda:{})
            code,out=m.Handler.dispatch(handler)
            self.assertEqual(code,200);self.assertTrue(out['cancelled'])
            self.assertEqual(out['provider'],'codex');self.assertEqual(out['role'],'developer')
            with self.assertRaises(m.ApiError):m.create_job(self.payload)
    def test_bad_body_or_chunked_cancel_never_changes_decision(self):
        self.prepare();self.pending()
        for headers in ({'Content-Length':'4'},{'Transfer-Encoding':'chunked'}):
            handler=types.SimpleNamespace(command='POST',path='/jobs/'+('a'*20)+'/cancel',headers=headers,read_json=lambda:[])
            with self.assertRaises(m.ApiError):m.Handler.dispatch(handler)
            self.assertIsNone(m.cancellation('a'*20))


class ProbeContext(unittest.TestCase):
    def test_worker_result_cannot_be_attributed_to_replaced_probe_or_login(self):
        item={'Id':'probe-A','Labels':{'factory.provider':'codex','factory.profile':'default','factory.job_id':'f'*20,'factory.auth_generation':'gen-A'}}
        for mismatch in ('container','generation'):
            info={'Id':'probe-B' if mismatch=='container' else 'probe-A','Image':IMAGE,'Config':{'Labels':{
                'factory.provider':'codex','factory.profile':'default','factory.created_at':str(NOW-10),
                'factory.probe_image':IMAGE,'factory.auth_generation':'gen-B' if mismatch=='generation' else 'gen-A'}}}
            with self.subTest(mismatch=mismatch),patch.object(m,'inspected',return_value=info), \
                 patch.object(m,'job_info',return_value={'status':'succeeded','result':result()}):
                self.assertEqual(m._probe_result(item)['status'],'unknown')


class RuntimeScopeRegression(unittest.TestCase):
    def test_partial_compose_cannot_pass_full_runtime_scope(self):
        spec=importlib.util.spec_from_file_location('engineering_runtime_contract',ROOT/'release-runtime.py')
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        with self.assertRaises(ValueError):module.configured_images({})
        with self.assertRaises(ValueError):module.configured_images({'agent-manager':{'image':'synthetic'}})
    def test_missing_runtime_services_rejected_before_any_docker_call(self):
        from release_inventory_contract import expected_images
        spec=importlib.util.spec_from_file_location('engineering_runtime_scope',ROOT/'release-runtime.py')
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);release_fixture(root);(root/'images.tsv').write_text('image\timage_id\tplatform\n')
            images={}
            for reference in expected_images().values():
                add_release_image(root,reference,IMAGE);images[reference]={'image':reference,'image_id':IMAGE,'platform':'linux/amd64'}
            (root/'runtime-images.tsv').write_text('service\trelease_reference\timage_id\tplatform\n')
            with patch.object(module.subprocess,'check_output',side_effect=AssertionError('unexpected Docker')):
                with self.assertRaises(ValueError):module.verify_runtime(root,images)


class DuplicateContract(unittest.TestCase):
    def test_conflicting_duplicate_json_fields_are_rejected_on_both_boundaries(self):
        text=json.dumps(response()).replace('"usedPercent": 20','"usedPercent": 101, "usedPercent": 20')
        with self.assertRaises(ValueError):m.codex_usage.loads(text)
        worker=json.dumps(result()).replace('"used_percent": 20','"used_percent": 101, "used_percent": 20')
        with tempfile.TemporaryDirectory() as root,patch.object(m,'WORKSPACE_ROOT',Path(root)), \
             patch.object(m,'container_logs',return_value='FACTORY_RESULT='+worker):
            labels={'factory.job_id':'f'*20,'factory.role':'limit-check','factory.provider':'codex','factory.created_at':str(NOW)}
            info={'Id':'probe','State':{'Status':'exited','ExitCode':0},'Config':{'Labels':labels}}
            out=m.job_info(info)
        self.assertEqual(out['result']['status'],'error')


class StrictInventoryJSON(unittest.TestCase):
    def test_duplicate_scanner_keys_cannot_hide_critical_matches(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);release_fixture(root)
            path=root/(IMAGE[7:]+'.vulnerabilities.json.gz')
            with gzip.open(path,'rt') as f:raw=f.read()
            raw=raw.replace('"matches": []','"matches": [{"vulnerability":{"severity":"Critical"}}], "matches": []')
            with gzip.open(path,'wt') as f:f.write(raw)
            with self.assertRaises(ValueError):evaluate(root)
    def test_policy_failure_output_keeps_per_image_checks_and_nonzero_exit(self):
        import subprocess,sys
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);release_fixture(root);path=root/(IMAGE[7:]+'.vulnerabilities.json.gz')
            with gzip.open(path,'rt') as f:raw=json.load(f)
            raw['matches']=[{'vulnerability':{'id':'synthetic-high','severity':'High','fix':{'state':'fixed','versions':['2']}},'artifact':{'name':'synthetic','version':'1'}}]
            with gzip.open(path,'wt') as f:json.dump(raw,f)
            run=subprocess.run([sys.executable,str(ROOT/'release-security.py'),str(root),'--scope','partial','--component','manager=factory-manager:locked'],capture_output=True,text=True)
            self.assertNotEqual(run.returncode,0);out=json.loads(run.stdout)
            self.assertEqual(out['status'],'failed');self.assertEqual(out['unresolved_prioritized_matches'],1)
            self.assertEqual(out['images'][0]['image_identity_verification']['status'],'not_run')
            self.assertEqual(out['images'][0]['security_assessment']['status'],'failed')


class ProbeImageBinding(unittest.TestCase):
    setUp=fixtures.ValidationTests.setUp
    tearDown=fixtures.ValidationTests.tearDown
    prepare=Lifecycle.prepare
    def test_quota_container_is_also_pinned_before_tag_update(self):
        self.prepare();created=[];original=self.fake;tag_calls=[]
        def engine(method,path,payload=None,**kw):
            if path.startswith('/images/'):
                tag_calls.append(path)
                return {'Id':IMAGE if len(tag_calls)==1 else 'sha256:'+'2'*64,'Config':{'Labels':{'factory.codex.credential-policy':'deny-auth-v1'}}}
            if method=='POST' and '/create?' in path:created.append(payload)
            return original(method,path,payload,**kw)
        with patch.object(m,'engine',side_effect=engine):out=m._start_limit_probe('codex','default')
        self.assertEqual(out['status'],'checking');self.assertEqual(created[0]['Image'],IMAGE)
        self.assertEqual(created[0]['Labels']['factory.probe_image'],IMAGE)
        self.assertEqual(len(tag_calls),1)
    def test_lost_status_create_response_cleans_container_workspace_and_seed(self):
        self.prepare();original=self.fake
        def seed(provider,profile,workspace):
            path=workspace.parent/'.login-seeds'/workspace.name;path.mkdir(parents=True)
            (path/'auth.json').write_text('synthetic only')
        def engine(method,path,payload=None,**kw):
            out=original(method,path,payload,**kw)
            if method=='POST' and '/create?' in path:raise m.EngineError(502,'synthetic lost create response')
            return out
        with patch.object(m,'engine',side_effect=engine),patch.object(m,'prepare_job_auth',side_effect=seed):
            with self.assertRaises(m.EngineError):m._start_limit_probe('codex','default')
        self.assertFalse(self.fake.containers)
        self.assertFalse(list((m.WORKSPACE_ROOT/'.login-seeds').iterdir()))
        self.assertFalse(list(m.WORKSPACE_ROOT.glob('[a-f0-9]'*20)))


class AdditionalLifecycleBoundaries(unittest.TestCase):
    setUp=fixtures.ValidationTests.setUp
    tearDown=fixtures.ValidationTests.tearDown
    prepare=Lifecycle.prepare
    pending=Lifecycle.pending
    def test_pending_image_binding_survives_fresh_manager_import(self):
        self.prepare();info=self.pending()
        spec=importlib.util.spec_from_file_location('engineering_recovery_image',ROOT/'manager/server.py')
        fresh=importlib.util.module_from_spec(spec);spec.loader.exec_module(fresh)
        fresh.WORKSPACE_ROOT=m.WORKSPACE_ROOT;fresh.DOCKER_SOCK='/nonexistent/factory-unit-docker.sock'
        with patch.object(fresh,'engine',side_effect=self.fake),patch.object(fresh,'auth_ready',return_value=True),patch.object(fresh,'auth_generation',return_value='gen'):
            out=fresh.resume_job('a'*20,self.payload['run_id'],info['Config']['Labels']['factory.request_hash'])
            self.assertEqual(out['status'],'succeeded')
            fresh.resume_job('a'*20,self.payload['run_id'],info['Config']['Labels']['factory.request_hash'])
        self.assertEqual(len(self.fake.starts),1)
    def test_persisted_cancel_with_failed_cleanup_is_recovered_by_sweeper(self):
        self.prepare();self.pending();fake=self.fake
        def unavailable(method,path,payload=None,**kw):
            if method=='DELETE':raise m.EngineError(502,'synthetic Docker unavailable')
            return fake(method,path,payload,**kw)
        with patch.object(m,'engine',side_effect=unavailable):
            with self.assertRaises(m.EngineError):m.cancel_job('a'*20)
        self.assertTrue(m.cancellation('a'*20));self.assertTrue(fake.containers)
        rows=fake('GET','/containers/json')
        with patch.object(m,'streamed_containers',return_value=iter(rows)):m.sweep_once()
        self.assertFalse(fake.containers)
        with self.assertRaises(m.ApiError):m.create_job(self.payload)
        self.assertFalse(fake.starts)


class FinalAdmissionCoverage(unittest.TestCase):
    setUp=fixtures.ValidationTests.setUp
    tearDown=fixtures.ValidationTests.tearDown
    prepare=Lifecycle.prepare
    def test_codex_smoke_checkout_receiving_repository_credential_is_pinned_too(self):
        self.prepare();self.payload.update(role='smoke',repository='acme/project')
        created=[];fake=self.fake
        def engine(method,path,payload=None,**kw):
            if method=='POST' and '/create?' in path:created.append(payload)
            return fake(method,path,payload,**kw)
        with patch.object(m,'engine',side_effect=engine):m.create_job(self.payload)
        self.assertEqual([x['Image'] for x in created],[IMAGE,IMAGE])
    def test_valid_structured_worker_result_survives_independent_adoption(self):
        labels={'factory.job_id':'f'*20,'factory.provider':'codex','factory.profile':'default',
                'factory.auth_generation':'gen','factory.probe_image':IMAGE,'factory.created_at':str(NOW-10)}
        info={'Id':'probe','Image':IMAGE,'Config':{'Labels':labels}}
        for nullable_reset in (False,True):
            data=result()
            if nullable_reset:
                for window in data['buckets']['codex']['windows']:window['resets_at']=None;window['window_minutes']=None
            with self.subTest(nullable_reset=nullable_reset),patch.object(m,'inspected',return_value=info),patch.object(m,'job_info',return_value={'status':'succeeded','result':data}),patch.object(m.time,'time',return_value=NOW):
                out=m._probe_result({'Id':'probe','Labels':labels})
            self.assertEqual(out['status'],'available');self.assertTrue(out['contract_safe'])
            self.assertEqual(len(out['buckets']['codex']['windows']),2)
            if nullable_reset:self.assertIsNone(out['buckets']['codex']['windows'][0]['resets_at'])


class ScannerFormats(unittest.TestCase):
    def test_real_docker_image_id_can_bind_tag_named_direct_scanner_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);release_fixture(root);p=root/(IMAGE[7:]+'.vulnerabilities.json.gz')
            with gzip.open(p,'rt') as f:raw=json.load(f)
            raw['source']['target']['userInput']='factory-manager:locked'
            with gzip.open(p,'wt') as f:json.dump(raw,f)
            self.assertEqual(evaluate(root)['unresolved_prioritized_matches'],0)
            raw['source']['target']['imageID']='DocumentRoot-Image-factory-manager'
            with gzip.open(p,'wt') as f:json.dump(raw,f)
            with self.assertRaises(ValueError):evaluate(root)
