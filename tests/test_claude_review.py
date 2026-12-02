"""CR-042..045 acceptance regressions; synthetic credentials and Docker only."""
from contextlib import ExitStack
from concurrent.futures import ThreadPoolExecutor
import copy
import json
import os
import sys
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from test_manager import FakeEngine, manager as m
from test_claude_usage import contract, clean, adapter, REPORT, NOW, worker


class DefensiveTests(unittest.TestCase):
    def test_numeric_timestamp_reason_and_shape_boundaries(self):
        bad=[10**10000,-10**10000,float('nan'),float('inf'),-float('inf'),True,False,'32',[],{}]
        for value in bad:
            with self.subTest(type=type(value).__name__):
                self.assertFalse(contract.number(value))
                report=copy.deepcopy(REPORT);report['rate_limits']['limits'][0]['percent']=value
                self.assertEqual(contract.normalize(report,now=NOW)['status'],'unknown')
                result=clean();result['checked_at']=value
                self.assertEqual(contract.validate_result(result)['status'],'unknown')
                result=clean();result['reason']=value
                self.assertEqual(contract.validate_result(result)['status'],'unknown')
                self.assertEqual(contract.envelope({'contract_version':1,'status':'unknown','reason':value},now=NOW)['status'],'unknown')
                self.assertEqual(contract.envelope(adapter(),now=value)['status'],'unknown')
        for value in [-1,253402300800]:
            self.assertEqual(contract.envelope(adapter(),now=value)['status'],'unknown')

    def test_deep_large_cycles_missing_fields_and_invalid_scopes(self):
        nested={};nested['self']=nested
        for value in [nested,{'x':[0]*10000},{'x':'x'*65537},None,[],{'rate_limits':{}}]:
            self.assertEqual(contract.normalize(value,now=NOW)['status'],'unknown')
            self.assertEqual(contract.validate_result(value)['status'],'unknown')
            self.assertEqual(contract.envelope(value,now=NOW)['status'],'unknown')
        for field in ['severity','percent','resets_at','is_active','group','kind']:
            report=copy.deepcopy(REPORT);del report['rate_limits']['limits'][0][field]
            self.assertEqual(contract.normalize(report,now=NOW)['status'],'unknown')
        for scope in [[],{},True,{'model':[]},{'model':{'display_name':[]}}]:
            report=copy.deepcopy(REPORT);report['rate_limits']['limits'][2]['scope']=scope
            self.assertEqual(contract.normalize(report,now=NOW)['status'],'unknown')
        self.assertEqual(contract.validate_result(clean()),clean())

    def test_worker_supervisor_contains_malformed_provider_data(self):
        fixtures=[{'status':'unknown','contract_version':1,'reason':[]},adapter()]
        fixtures[1]['usage_report']['rate_limits']['limits'][0]['percent']=10**300
        for data in fixtures:
            with tempfile.TemporaryDirectory() as directory:
                node=Path(directory)/'node'
                node.write_text('#!'+sys.executable+'\nprint('+repr(json.dumps(data))+')\n')
                node.chmod(0o700)
                with patch.dict(os.environ,{'PATH':directory}):result=worker.claude(timeout=1)
                self.assertEqual(result['status'],'unknown')

    def test_manager_log_boundary_revalidates_all_three_original_crashes(self):
        item={'Labels':{'factory.provider':'claude','factory.profile':'default','factory.job_id':'f'*20}}
        info={'Image':'synthetic-image','Config':{'Labels':item['Labels']|{'factory.probe_image':'synthetic-image'}}}
        for field,value in [('checked_at',10**300),('reason',[])]:
            data=clean();data[field]=value
            with patch.object(m,'inspected',return_value=info),patch.object(m,'job_info',return_value={'status':'succeeded','result':data}):
                self.assertEqual(m._probe_result(item)['status'],'unknown')
        data=clean();data['buckets']['claude']['windows'][0]['used_percent']=10**300
        with patch.object(m,'inspected',return_value=info),patch.object(m,'job_info',return_value={'status':'succeeded','result':data}):
            self.assertEqual(m._probe_result(item)['status'],'unknown')

    def test_docker_error_body_and_http_diagnostics_do_not_expose_secrets(self):
        connection=Mock();response=connection.getresponse.return_value
        response.status=500;response.read.return_value=b'{"message":"SYNTHETIC_SECRET"}'
        with patch.object(m,'UnixConnection',return_value=connection):
            with self.assertRaises(m.EngineError) as error:m.engine('POST','/containers/create',{})
        self.assertNotIn('SYNTHETIC_SECRET',str(error.exception))
        handler=Mock();handler.dispatch.side_effect=m.EngineError(500,'SYNTHETIC_SECRET')
        with self.assertLogs(m.LOG,level='WARNING') as logs:m.Handler.run_route(handler,'health')
        self.assertNotIn('SYNTHETIC_SECRET',str(logs.output))
        handler.reply.assert_called_once_with(502,{'error':'Docker Engine failed'})


class AdmissionTests(unittest.TestCase):
    def setUp(self):
        self.stack=ExitStack();self.addCleanup(self.stack.close)
        self.root=Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        self.clock=NOW;self.image='fake-image';self.starts=[];self.on_checkout=lambda:None
        self.fake=FakeEngine();self.probe={'Id':'probe','State':'exited','Labels':{
            'factory.role':'limit-check','factory.provider':'claude','factory.profile':'default',
            'factory.job_id':'f'*20,'factory.created_at':str(NOW),'factory.auth_generation':'a'*32,
            'factory.claude-usage-contract':'1','factory.probe_image':self.image}}
        auth=self.root/'auth/claude/default';(auth/'.claude').mkdir(parents=True)
        self.marker=auth/'.factory-login-ready';self.marker.write_text('a'*32)
        (auth/'.claude/.credentials.json').write_text('{"synthetic":true}')
        workspace=self.root/'work';workspace.mkdir()
        for name,value in [('AUTH_ROOT',self.root/'auth'),('HOST_AUTH_ROOT',self.root/'auth'),
                           ('WORKSPACE_ROOT',workspace),('HOST_WORKSPACE_ROOT',workspace),
                           ('LIMIT_ENABLED',True),('LIMIT_REFRESH_SEC',300),
                           ('ROLE_PROFILE',{p:{r:'default' for r in m.ROLES} for p in m.PROVIDERS})]:
            self.stack.enter_context(patch.object(m,name,value))
        self.stack.enter_context(patch.object(m.time,'time',side_effect=lambda:self.clock))
        self.stack.enter_context(patch.object(m,'engine',side_effect=self.engine))
        self.stack.enter_context(patch.object(m,'_probe_result',side_effect=lambda _:self.result))
        self.result=clean()
        self.payload={'provider':'claude','role':'developer','task':'synthetic','run_id':'a'*24,
                      'repository':'Drezael/factory','commit':'b'*40}

    def engine(self,method,path,payload=None,**kwargs):
        if path.startswith('/images/'):
            return {'Id':self.image,'Config':{'Labels':{'factory.claude-usage-contract':'1'}}}
        if path.startswith('/containers/json'):
            return self.fake(method,path,payload,**kwargs)+[self.probe]
        if method=='POST' and path.endswith('/start'):
            item=next(i for i in self.fake.containers.values() if i['Id']==path.split('/')[2])
            if item['Config']['Labels']['factory.role']=='checkout':self.on_checkout()
            else:self.starts.append(item['Config']['Labels']['factory.role'])
        return self.fake(method,path,payload,**kwargs)

    def assert_blocked_after_checkout(self,change):
        self.on_checkout=change
        with self.assertRaises(m.ApiError):m.create_job(self.payload)
        self.assertEqual(self.starts,[])
        self.assertEqual(self.fake.containers,{})
        self.assertTrue(m.read_workspace('a'*20))
        self.assertFalse((m.WORKSPACE_ROOT/'.login-seeds'/('a'*20)).exists())

    def test_expired_after_checkout_refresh_then_same_dispatch_and_conflict(self):
        self.assert_blocked_after_checkout(lambda:setattr(self,'clock',NOW+301))
        self.probe['Labels']['factory.created_at']=str(self.clock)
        self.result['checked_at']=self.clock
        self.on_checkout=lambda:None
        job=m.create_job(self.payload)
        self.assertEqual(self.starts,['developer'])
        # Completed jobs do not start again even with stale measurements.
        self.clock+=500
        self.assertEqual(m.create_job(self.payload)['job_id'],job['job_id'])
        self.assertEqual(self.starts,['developer'])
        with self.assertRaises(m.ApiError):m.create_job(dict(self.payload,task='different'))

    def test_reset_crossed_after_checkout(self):
        self.result['buckets']['claude']['windows'][0]['resets_at']=NOW+10
        self.assert_blocked_after_checkout(lambda:setattr(self,'clock',NOW+11))

    def test_image_changes_during_checkout(self):
        self.assert_blocked_after_checkout(lambda:setattr(self,'image','replacement-image'))

    def test_generation_changes_during_checkout_removes_old_credentials(self):
        self.assert_blocked_after_checkout(lambda:self.marker.write_text('b'*32))

    def pending(self):
        with patch.object(m,'start_model_container',side_effect=RuntimeError('manager crash')):
            with self.assertRaises(RuntimeError):m.create_job(self.payload)
        return next(iter(self.fake.containers.values()))

    def test_created_recovery_stale_blocks_and_releases_probe(self):
        self.pending();self.clock+=301
        with self.assertRaises(m.ApiError):m.create_job(self.payload)
        self.assertEqual(self.fake.containers,{})
        # Required automatic update is no longer blocked by the model container.
        job=m._start_limit_probe('claude','default',automatic=True)
        self.assertIsNotNone(job);self.assertEqual(self.starts,['limit-check'])

    def test_crash_pending_does_not_block_own_refresh_without_dispatch_retry(self):
        self.pending();self.clock+=301
        job=m._start_limit_probe('claude','default',automatic=True)
        self.assertIsNotNone(job)
        self.assertEqual(self.starts,['limit-check'])
        self.assertTrue(m.read_workspace('a'*20))

    def test_generation_changes_before_resume_recreates_credentials(self):
        self.pending();self.marker.write_text('b'*32)
        with self.assertRaises(m.ApiError):m.create_job(self.payload)
        self.assertEqual(self.fake.containers,{})
        self.probe['Labels']['factory.auth_generation']='b'*32
        m.create_job(self.payload)
        self.assertEqual(self.starts,['developer'])

    def test_running_not_restarted_and_valid_created_resume(self):
        info=self.pending()
        m.create_job(self.payload);self.assertEqual(self.starts,['developer'])
        info['State']['Status']='running';self.clock+=301
        m.create_job(self.payload);self.assertEqual(self.starts,['developer'])


class SchedulingTests(unittest.TestCase):
    setUp=AdmissionTests.setUp
    engine=AdmissionTests.engine

    def test_finished_probe_between_racing_automatic_calls_is_not_duplicated(self):
        self.clock+=301
        def finish():
            # Fake engine completes the first probe before releasing CREATE_LOCK.
            self.probe['Labels']['factory.created_at']=str(self.clock)
            self.result['checked_at']=self.clock
        original=self.engine
        def engine(method,path,payload=None,**kwargs):
            out=original(method,path,payload,**kwargs)
            if method=='POST' and path.endswith('/start'):finish()
            return out
        with patch.object(m,'engine',side_effect=engine):
            with ThreadPoolExecutor(max_workers=2) as pool:
                results=list(pool.map(lambda _:m._start_limit_probe('claude','default',automatic=True),range(2)))
        self.assertEqual(sum(r is not None for r in results),1)
        self.assertEqual(self.starts,['limit-check'])

    def test_fresh_auto_skipped_but_manual_allowed(self):
        self.assertIsNone(m._start_limit_probe('claude','default',automatic=True))
        self.assertIsNotNone(m._start_limit_probe('claude','default'))

    def test_profile_failures_are_isolated_sanitized_and_cooled_down(self):
        self.clock+=301
        for error in [m.EngineError(404,'SYNTHETIC_SECRET'),m.EngineError(500,'SYNTHETIC_SECRET'),
                      OSError('SYNTHETIC_SECRET'),ValueError('SYNTHETIC_SECRET')]:
            with self.subTest(error=type(error).__name__),patch.object(m,'PROVIDERS',('claude','codex','gemini')), \
                 patch.object(m,'ROLES',('developer',)),patch.object(m,'auth_ready',return_value=True), \
                 patch.object(m,'_prepare_limit_probe',side_effect=lambda provider,profile,**kw: (_ for _ in ()).throw(error) if provider=='claude' else {'provider':provider}) as start:
                m.PROBE_FAILURES.clear()
                (m.WORKSPACE_ROOT/'.limit-errors/claude-default.json').unlink(missing_ok=True)
                result=m.refresh_limits()
                self.assertEqual([x['provider'] for x in result['started']],['codex','gemini'])
                self.assertNotIn('SYNTHETIC_SECRET',json.dumps(result))
                self.assertEqual(m.limit_snapshot('claude','default',[self.probe])['status'],'unknown')
                self.assertFalse(m.probe_due('claude','default',[self.probe]))
                self.assertEqual(start.call_count,3)

    def test_global_docker_outage_propagates(self):
        with patch.object(m,'docker_list',side_effect=m.EngineUnavailable('offline')):
            with self.assertRaises(m.EngineUnavailable):m.refresh_limits()

    def test_start_and_create_failures_clean_temporary_resources(self):
        self.clock+=301
        for failing in ('/containers/create','/start'):
            original=self.engine
            def fail(method,path,payload=None,**kwargs):
                if method=='POST' and (path.startswith(failing) or path.endswith(failing)):
                    raise m.EngineError(500,'SYNTHETIC_SECRET')
                return original(method,path,payload,**kwargs)
            with patch.object(m,'engine',side_effect=fail),self.assertRaises(m.EngineError):
                m._start_limit_probe('claude','default')
            self.assertEqual(self.fake.containers,{})
            self.assertEqual(list(m.WORKSPACE_ROOT.glob('[a-f0-9]'*20)),[])
            self.assertEqual(list((m.WORKSPACE_ROOT/'.login-seeds').glob('*')),[])

    def test_bad_image_metadata_and_auth_preparation_do_not_abort_other_providers(self):
        self.clock+=301
        original=self.engine
        for fault in ['missing','contract','metadata','auth']:
            def engine(method,path,payload=None,**kwargs):
                if path.startswith('/images/') and 'codex' in path:return self.fake(method,path,payload,**kwargs)
                if path.startswith('/images/') and 'claude' in path:
                    if fault=='missing':raise m.EngineError(404,'SYNTHETIC_SECRET')
                    if fault=='contract':return {'Id':'bad','Config':{'Labels':{}}}
                    if fault=='metadata':return {'Config':[]}
                return original(method,path,payload,**kwargs)
            def prepare(provider,profile,workspace):
                if provider=='claude' and fault=='auth':raise OSError('SYNTHETIC_SECRET')
            with self.subTest(fault=fault),patch.object(m,'engine',side_effect=engine), \
                 patch.object(m,'PROVIDERS',('claude','codex','gemini')),patch.object(m,'ROLES',('developer',)), \
                 patch.object(m,'auth_ready',return_value=True),patch.object(m,'auth_generation',side_effect=lambda provider,profile:m.claude_auth_generation(profile) if provider=='claude' else 'synthetic-login'),patch.object(m,'prepare_job_auth',side_effect=prepare):
                self.fake.containers.clear()
                m.PROBE_FAILURES.clear()
                for path in (m.WORKSPACE_ROOT/'.limit-errors').glob('*'):path.unlink()
                result=m.refresh_limits()
                self.assertEqual({x['provider'] for x in result['started']},{'codex','gemini'})
                self.assertNotIn('SYNTHETIC_SECRET',json.dumps(result))

    def test_one_claude_image_error_does_not_prevent_next_claude_profile(self):
        self.clock+=301;original=self.engine;failed=[False]
        def engine(method,path,payload=None,**kwargs):
            if path.startswith('/images/') and not failed[0]:
                failed[0]=True
                raise m.EngineError(404,'SYNTHETIC_SECRET')
            return original(method,path,payload,**kwargs)
        with patch.object(m,'engine',side_effect=engine),patch.object(m,'PROVIDERS',('claude',)), \
             patch.object(m,'ROLES',('developer','tester')), \
             patch.object(m,'ROLE_PROFILE',{'claude':{'developer':'default','tester':'tester'}}), \
             patch.object(m,'auth_ready',return_value=True),patch.object(m,'claude_auth_generation',return_value='a'*32), \
             patch.object(m,'prepare_job_auth'):
            result=m.refresh_limits()
        self.assertEqual(len(result['started']),1)
        self.assertEqual(result['started'][0]['profile'],'default')

    def test_failure_cooldown_survives_restart_and_generation_change_releases_it(self):
        m.probe_failure('claude','default',write=True)
        m.PROBE_FAILURES.clear()
        self.assertTrue(m.probe_failure('claude','default'))
        self.marker.write_text('b'*32)
        self.assertFalse(m.probe_failure('claude','default'))

    def test_workspace_reservation_survives_image_disappearing_at_create(self):
        original=self.engine
        def fail(method,path,payload=None,**kwargs):
            if method=='POST' and path.startswith('/containers/create') and payload['Labels']['factory.role']=='developer':
                raise m.EngineError(404,'SYNTHETIC_SECRET')
            return original(method,path,payload,**kwargs)
        with patch.object(m,'engine',side_effect=fail),self.assertRaises(m.ApiError):
            m.create_job(self.payload)
        self.assertTrue(m.read_workspace('a'*20))
        self.assertFalse((m.WORKSPACE_ROOT/'.login-seeds'/('a'*20)).exists())
        with self.assertRaises(m.ApiError):m.create_job(dict(self.payload,task='conflict'))
        m.create_job(self.payload)
        self.assertEqual(self.starts,['developer'])
