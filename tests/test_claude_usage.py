"""Synthetic quota, cache and bounded-supervisor regressions (no provider login)."""
from concurrent.futures import ThreadPoolExecutor
import copy
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock,patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'manager'))
import claude_usage as contract
spec=importlib.util.spec_from_file_location('claude_quota_manager',ROOT/'manager/server.py')
manager=importlib.util.module_from_spec(spec);spec.loader.exec_module(manager)
manager.DOCKER_SOCK='/nonexistent/factory-unit-docker.sock'
spec=importlib.util.spec_from_file_location('claude_quota_worker',ROOT/'worker/limits.py')
worker=importlib.util.module_from_spec(spec);spec.loader.exec_module(worker)
NOW=2000000000
REPORT=json.loads((ROOT/'tests/fixtures/claude-usage/usage-valid.json').read_text())


def adapter(report=None):
    return {'status':'ok','contract_version':1,'cli_version':'2.1.332','sdk_version':'0.3.332',
            'model_calls':0,'usage_report':copy.deepcopy(REPORT if report is None else report)}


def clean(report=None):return contract.envelope(adapter(report),now=NOW,minimum=5)


class NormalizationTests(unittest.TestCase):
    def test_standard_and_scoped_rows_preserve_order_and_reset_offsets(self):
        r=copy.deepcopy(REPORT);r['rate_limits']['limits'][0]['resets_at']='2033-05-18T04:33:20+00:00'
        r['rate_limits']['limits'][0]['resets_at']='2033-05-18T06:33:20+02:00'
        out=clean(r);self.assertEqual(out['status'],'available')
        windows=out['buckets']['claude']['windows']
        self.assertEqual(windows[0]['resets_at'],NOW+3600)
        self.assertEqual([w['window'] for w in windows],['five_hour','seven_day','weekly_scoped'])
        self.assertEqual(windows[2]['scope']['model'],'Fable')
        self.assertNotIn('SYNTHETIC_PRIVATE_ID',json.dumps(out));self.assertNotIn('used_credits',json.dumps(out))
        self.assertEqual(contract.validate_result(out),out)

    def test_reserve_uses_unrounded_numbers_and_all_scope_rows(self):
        for pct,status in [(0,'available'),(100,'exhausted'),(95,'exhausted'),(94.999,'available'),(95.001,'exhausted')]:
            with self.subTest(pct=pct):
                r=copy.deepcopy(REPORT);r['rate_limits']['limits'][2]['percent']=pct
                r['rate_limits']['limits'][2]['scope']['model']['display_name']='Future Model'
                self.assertEqual(clean(r)['status'],status)

    def test_bad_numbers_shapes_and_scopes_never_become_available(self):
        for value in [True,False,float('nan'),float('inf'),-1,100.01,'32',None]:
            r=copy.deepcopy(REPORT);r['rate_limits']['limits'][0]['percent']=value
            with self.subTest(value=value):self.assertEqual(clean(r)['status'],'unknown')
        for rows in [None,[],{},'bad',[None],[{}]]:
            r=copy.deepcopy(REPORT);r['rate_limits']['limits']=rows
            self.assertEqual(clean(r)['status'],'unknown')
        for field,value in [('kind','future_kind'),('group','bad\nlabel'),('scope',{}),('is_active',1)]:
            r=copy.deepcopy(REPORT);r['rate_limits']['limits'][2][field]=value
            self.assertEqual(clean(r)['status'],'unknown')
        r=copy.deepcopy(REPORT);r['rate_limits']['limits'].append(copy.deepcopy(r['rate_limits']['limits'][0]))
        self.assertEqual(clean(r)['reason'],'duplicate_meter')
        r=copy.deepcopy(REPORT);r['rate_limits']['limits'][2]['scope']['model']['display_name']='bad\nlabel'
        self.assertEqual(clean(r)['status'],'unknown')

    def test_null_missing_stale_and_ambiguous_resets(self):
        r=copy.deepcopy(REPORT);row=r['rate_limits']['limits'][0];row.update(percent=0,resets_at=None)
        self.assertEqual(clean(r)['status'],'available')
        row['percent']=1;self.assertEqual(clean(r)['reason'],'reset_unknown')
        row['percent']=95;self.assertEqual(clean(r)['status'],'exhausted')
        for reset in ['2033-05-18T04:33:20','invalid','2000-01-01T00:00:00Z','2099-01-01T00:00:00Z',1,True]:
            row.update(percent=1,resets_at=reset)
            self.assertEqual(clean(r)['status'],'unknown')
        row.pop('resets_at');self.assertEqual(clean(r)['reason'],'invalid_usage_report')
        r=copy.deepcopy(REPORT);r['rate_limits']['limits']=r['rate_limits']['limits'][2:]
        self.assertEqual(clean(r)['reason'],'incomplete_windows')
        r['rate_limits']['limits'][0]['percent']=95;self.assertEqual(clean(r)['status'],'exhausted')

    def test_manager_revalidation_rejects_forged_contract_and_percentages(self):
        for field,value in [('provider','codex'),('contract_version',True),('model_calls',1),('reason','secret-value')]:
            result=clean();result[field]=value
            self.assertEqual(contract.validate_result(result)['status'],'unknown')
        result=clean();result['buckets']['claude']['windows'][0]['remaining_percent']=100
        self.assertEqual(contract.validate_result(result)['status'],'unknown')
        self.assertEqual(contract.validate_result({'status':'available'})['status'],'unknown')
        a=adapter();a['plan_supported']=False
        result=contract.envelope(a,now=NOW);self.assertEqual(result['reason'],'unsupported_plan_windows')
        self.assertEqual(contract.validate_result(result)['reason'],'unsupported_plan_windows')

    def test_surface_scope_additive_fields_and_meter_bounds(self):
        r=copy.deepcopy(REPORT);row=r['rate_limits']['limits'][2]
        row['scope']={'surface':{'display_name':'Future Surface'}};row['group']='future_group'
        row['private_email']='SYNTHETIC_PRIVATE_ID'
        out=clean(r);self.assertEqual(out['status'],'available')
        self.assertEqual(out['buckets']['claude']['windows'][2]['scope'],{'model':None,'surface':'Future Surface'})
        self.assertNotIn('SYNTHETIC_PRIVATE_ID',json.dumps(out))
        r['rate_limits']['limits']*=11;self.assertEqual(clean(r)['status'],'unknown')



class CacheTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        root=Path(self.tmp.name);self.marker=root/'claude/default/.factory-login-ready';self.marker.parent.mkdir(parents=True)
        self.marker.write_text('a'*32)
        for p in [patch.object(manager,'AUTH_ROOT',root),patch.object(manager,'LIMIT_ENABLED',True),
                  patch.object(manager,'LIMIT_UNKNOWN_POLICY','allow'),patch.object(manager.time,'time',return_value=NOW),
                  patch.object(manager,'engine',return_value={'Id':'image-1','Config':{'Labels':{'factory.claude-usage-contract':'1'}}})]:
            p.start();self.addCleanup(p.stop)
        self.item={'State':'exited','Labels':{'factory.role':'limit-check','factory.provider':'claude','factory.profile':'default',
                    'factory.job_id':'a'*20,'factory.created_at':str(NOW),'factory.claude-usage-contract':'1',
                    'factory.auth_generation':'a'*32,'factory.probe_image':'image-1'}}

    def snapshot(self,result=None):
        with patch.object(manager,'_probe_result',return_value=clean() if result is None else result):
            return manager.limit_snapshot('claude','default',[self.item])

    def test_generation_changes_and_logout_invalidate_cache_before_ttl(self):
        self.assertTrue(self.snapshot()['fresh'])
        self.marker.write_text('b'*32);self.assertEqual(self.snapshot()['reason'],'profile_changed')
        self.marker.unlink();self.assertEqual(self.snapshot()['status'],'missing_login')
        self.marker.touch();g=manager.claude_auth_generation('default')
        self.assertTrue(g.startswith('legacy:'));self.assertEqual(g,manager.claude_auth_generation('default'))
        self.marker.unlink();self.marker.symlink_to('/dev/null');self.assertIsNone(manager.claude_auth_generation('default'))

    def test_freshness_boundaries_future_and_prestart_times(self):
        with patch.object(manager.time,'time',return_value=NOW+299):self.assertTrue(self.snapshot()['fresh'])
        with patch.object(manager.time,'time',return_value=NOW+300):self.assertFalse(self.snapshot()['fresh'])
        for checked in [NOW-3,NOW+3,float('nan'),True]:
            result=clean();result['checked_at']=checked
            self.assertEqual(self.snapshot(result)['status'],'unknown')
        self.item['State']='running';self.assertEqual(self.snapshot()['status'],'checking')

    def test_stale_resets_unsupported_images_and_unknown_are_hard_blocks(self):
        with patch.object(manager.time,'time',return_value=NOW+3601):self.assertFalse(self.snapshot()['fresh'])
        self.item['Labels'].pop('factory.claude-usage-contract');self.assertEqual(self.snapshot()['reason'],'unsupported_cli_contract')
        with patch.object(manager,'limit_snapshot',return_value={'status':'unknown','fresh':True}):
            for role in manager.ROLES:
                if role!='smoke':self.assertFalse(manager.limit_availability('claude',role)['available'])
        with patch.object(manager,'limit_snapshot',return_value={'status':'available','fresh':False}):
            self.assertFalse(manager.limit_availability('claude','developer')['available'])

    def test_distinct_profiles_and_newer_failed_probe_do_not_reuse_positive_cache(self):
        reviewer=self.marker.parent.parent/'reviewer/.factory-login-ready';reviewer.parent.mkdir();reviewer.write_text('b'*32)
        second=copy.deepcopy(self.item);second['Labels'].update({'factory.profile':'reviewer','factory.auth_generation':'b'*32})
        report=copy.deepcopy(REPORT);report['rate_limits']['limits'][2]['percent']=100
        with patch.object(manager,'_probe_result',side_effect=lambda c:clean(report) if c['Labels']['factory.profile']=='reviewer' else clean()):
            self.assertEqual(manager.limit_snapshot('claude','default',[self.item,second])['status'],'available')
            self.assertEqual(manager.limit_snapshot('claude','reviewer',[self.item,second])['status'],'exhausted')
        older=copy.deepcopy(self.item);older['Labels']['factory.created_at']=str(NOW-5)
        failed=contract.envelope({'status':'unknown','reason':'provider_unavailable','contract_version':1},now=NOW)
        with patch.object(manager,'_probe_result',side_effect=lambda c:failed if c['Labels']['factory.created_at']==str(NOW) else clean()):
            self.assertEqual(manager.limit_snapshot('claude','default',[older,self.item])['status'],'unknown')

    def test_probe_image_admission_and_create_failure_clean_seed_workspace(self):
        with tempfile.TemporaryDirectory() as root, \
             patch.object(manager,'WORKSPACE_ROOT',Path(root)), \
             patch.object(manager,'docker_list',return_value=[]), \
             patch.object(manager,'prepare_job_auth'), \
             patch.object(manager,'claude_auth_generation',return_value='a'*32):
            with patch.object(manager,'engine',return_value={'Config':{'Labels':{}}}):
                with self.assertRaises(manager.ApiError):manager._start_limit_probe('claude','default')
            metadata={'Id':'image-1','Config':{'Labels':{'factory.claude-usage-contract':'1'}}}
            def fail_create(method,path,payload=None,**kwargs):
                if path.startswith('/images/'):return metadata
                raise manager.EngineError(500,'synthetic create failure')
            with patch.object(manager,'engine',side_effect=fail_create):
                with self.assertRaises(manager.EngineError):manager._start_limit_probe('claude','default')
            self.assertFalse([p for p in Path(root).iterdir() if not p.name.startswith('.')])

    def test_generation_change_between_seed_and_start_removes_created_probe(self):
        metadata={'Id':'image-1','Config':{'Labels':{'factory.claude-usage-contract':'1'}}}
        calls=[]
        generation=['a'*32]
        def engine(method,path,payload=None,**kwargs):
            calls.append((method,path))
            if path.startswith('/images/'):return metadata
            if path.startswith('/containers/create'):
                generation[0]='b'*32
                return {'Id':'probe-1'}
            return {}
        # A real state transition at Create, independent of getter call counts.
        with tempfile.TemporaryDirectory() as root,patch.object(manager,'WORKSPACE_ROOT',Path(root)), \
             patch.object(manager,'docker_list',return_value=[]),patch.object(manager,'prepare_job_auth'), \
             patch.object(manager,'auth_ready',return_value=True), \
             patch.object(manager,'claude_auth_generation',side_effect=lambda profile:generation[0]), \
             patch.object(manager,'engine',side_effect=engine):
            with self.assertRaises(manager.ApiError):manager._start_limit_probe('claude','default')
            self.assertIn(('DELETE','/containers/probe-1?force=true&v=true'),calls)
            self.assertFalse(any(path.endswith('/start') for _,path in calls))


    def test_reset_and_new_generation_trigger_refresh_before_error_cooldown(self):
        self.item['Labels']['factory.created_at']=str(NOW-20)
        for status,reason,starts in [('exhausted','reset_expired',True),
                                     ('unknown','profile_changed',True),
                                     ('unknown','probe_contract_unsafe',False)]:
            with self.subTest(reason=reason),patch.object(manager,'PROVIDERS',('claude',)), \
                 patch.object(manager,'ROLES',('developer',)), \
                 patch.object(manager,'docker_list',return_value=[self.item]), \
                 patch.object(manager,'limit_snapshot',return_value={'status':status,'fresh':False,'reason':reason}), \
                 patch.object(manager,'_start_limit_probe',return_value={'job_id':'fake'}) as start:
                result=manager.refresh_limits()
                self.assertEqual(bool(result['started']),starts)
                self.assertEqual(start.called,starts)



class SupervisorTests(unittest.TestCase):
    def node(self,body):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        path=Path(tmp.name)/'node';path.write_text('#!'+sys.executable+'\n'+body);path.chmod(0o700)
        return tmp.name

    def test_bounded_pipes_and_invalid_json_never_echo_private_data(self):
        for body in ["print('SYNTHETIC_PRIVATE_ID')", "print('{\"status\":NaN}')",
                     "import os;os.write(2,b'SYNTHETIC_PRIVATE_ID'*16000)"]:
            directory=self.node(body)
            with patch.dict(os.environ,{'PATH':directory}):out=worker.claude(timeout=1)
            self.assertEqual(out['status'],'unknown');self.assertNotIn('SYNTHETIC_PRIVATE_ID',json.dumps(out))

    def test_timeout_kills_process_group_even_when_child_keeps_pipes_open(self):
        directory=self.node('import subprocess,time,sys\nsubprocess.Popen([sys.executable,"-c","import time; time.sleep(30)"])\ntime.sleep(30)')
        start=time.monotonic()
        with patch.dict(os.environ,{'PATH':directory}):out=worker.claude(timeout=.15)
        self.assertEqual(out['reason'],'probe_timeout');self.assertLess(time.monotonic()-start,3)


class SchedulerTests(unittest.TestCase):
    def test_seven_profiles_and_simultaneous_refreshes_are_fair_and_bounded(self):
        items=[];clock=[NOW];seen=[]
        profiles={role:role for role in manager.ROLES if role!='smoke'}
        def listing(*,active=False,probes=False):return [dict(c) for c in items if not active or c['State']=='running']
        def engine(method,path,payload=None,**kwargs):
            if path.startswith('/images/'):return {'Id':'image-1','Config':{'Labels':{'factory.claude-usage-contract':'1'}}}
            if path.startswith('/containers/create'):
                cid=str(len(items));items.append({'Id':cid,'State':'running','Labels':payload['Labels']});seen.append(payload['Labels']['factory.profile']);return {'Id':cid}
            return {}
        with tempfile.TemporaryDirectory() as workspace,patch.object(manager,'PROVIDERS',('claude',)), \
             patch.object(manager,'ROLE_PROFILE',{'claude':profiles}),patch.object(manager,'WORKSPACE_ROOT',Path(workspace)), \
             patch.object(manager,'LIMIT_ENABLED',True),patch.object(manager,'LIMIT_MAX_PROBES',3), \
             patch.object(manager,'auth_ready',return_value=True),patch.object(manager,'claude_auth_generation',return_value='a'*32), \
             patch.object(manager,'prepare_job_auth'),patch.object(manager,'engine',side_effect=engine), \
             patch.object(manager,'docker_list',side_effect=listing),patch.object(manager.time,'time',side_effect=lambda:clock[0]), \
             patch.object(manager,'_probe_result',side_effect=lambda c:contract.envelope({'status':'unknown','reason':'provider_unavailable','contract_version':1},now=int(c['Labels']['factory.created_at']))):
            with ThreadPoolExecutor(max_workers=2) as pool:
                results=list(pool.map(lambda _:manager.refresh_limits(),range(2)))
            self.assertEqual(sum(len(r['started']) for r in results),3);self.assertEqual(len(set(seen)),3)
            for _ in range(2):
                for c in items:c['State']='exited'
                clock[0]+=60;manager.refresh_limits()
            self.assertEqual(set(seen),set(profiles.values()))
            for c in items:c['State']='exited'
            clock[0]+=1;self.assertEqual(manager.refresh_limits()['started'],[])

if __name__=='__main__':unittest.main()
