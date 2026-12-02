"""Synthetic retest regressions. No provider requests or production Docker."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import test_engineering_20261202 as prior
import test_manager as fixtures
m=fixtures.manager


class RecoveryTools:
    setUp=fixtures.ValidationTests.setUp
    tearDown=fixtures.ValidationTests.tearDown
    prepare=prior.Lifecycle.prepare
    pending=prior.Lifecycle.pending
    cancel=prior.Lifecycle.cancel
    def recorded(self,jid='a'*20):
        value={'version':1,'job_id':jid,'run_id':jid+'aaaa','request_hash':'f'*64,
               'cancelled_at':prior.NOW,'terminal_status':'failed','completed_before_cancel':False}
        m.durable_json(m.cancellation_path(jid),value)
        seed=m.WORKSPACE_ROOT/'.login-seeds'/jid;seed.mkdir(parents=True,exist_ok=True)
        (seed/'auth.json').write_text('SYNTHETIC');return seed


class Recovery(RecoveryTools,unittest.TestCase):
    def test_ea007_containerless_cancel_recovers_credentials_immediately(self):
        self.prepare();seed=self.recorded()
        m.sweep_once()
        self.assertFalse(seed.exists())
    def test_ea010_bad_record_does_not_block_independent_cleanup(self):
        self.prepare();good=self.recorded('b'*20);self.recorded()
        for jid in ('a'*20,'b'*20):
            value=m.cancellation(jid)
            labels={'factory.managed':'true','factory.owner':m.OWNER,'factory.job_id':jid,
                    'factory.role':'developer','factory.provider':'codex','factory.profile':'default',
                    'factory.run_id':value['run_id'],'factory.request_hash':value['request_hash'],
                    'factory.created_at':str(prior.NOW),'factory.timeout':'900'}
            self.fake('POST','/containers/create?name='+m.job_name(jid),{'Image':prior.IMAGE,'Labels':labels})
        m.cancellation_path('a'*20).write_text('{BROKEN')
        rows=self.fake('GET','/containers/json');error=None
        with patch.object(m,'streamed_containers',return_value=iter(rows)):
            try:m.sweep_once()
            except m.ApiError as exc:error=exc
        self.assertIsNone(error,'A single corrupt record must not abort the sweep')
        self.assertFalse(good.exists())
        self.assertEqual(m.cancellation_path('a'*20).read_text(),'{BROKEN')
        with self.assertRaises(m.ApiError):m.assert_not_cancelled('a'*20)


class Quota(unittest.TestCase):
    def test_ea008_exhaustion_beats_unknown_and_survives_envelope(self):
        raw=prior.response();raw['rateLimits']['primary']['usedPercent']=100
        raw['rateLimitsByLimitId']={'other':{'limitId':'other'}}
        data=m.codex_usage.normalize(raw,monitored='codex,other')
        self.assertEqual(data['status'],'exhausted')
        out=m.codex_usage.envelope(data,now=prior.NOW,monitored='codex,other')
        self.assertEqual(out['status'],'exhausted');self.assertIn('codex',out['buckets'])


class Release(unittest.TestCase):
    def test_ea009_runtime_uses_verified_identity_not_tag(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);prior.release_fixture(root)
            prior.RuntimeVerification().proof(root,prior.IMAGE)
            calls=[]
            def command(*args):
                calls.append(args)
                if args[:3]==('docker','image','inspect'):
                    return json.dumps([{'Id':prior.IMAGE,'Os':'linux','Architecture':'amd64'}])
                return ''
            with patch.object(prior.security,'command',side_effect=command),patch.object(prior.security,'verify_files') as hashes:
                prior.evaluate(root,True)
            self.assertEqual(hashes.call_args.args[0],prior.IMAGE)
            self.assertTrue(all('factory-manager:locked' not in args for args in calls if args[1]=='run'))

class RecoveryBoundaries(RecoveryTools,unittest.TestCase):
    def test_crashes_at_every_cleanup_boundary_recover_without_container(self):
        for boundary,after in [('delete_checkout',False),('delete_checkout',True),('clear_job_seed',False),('clear_job_seed',True),('clear_pending_workspace',False),('clear_pending_workspace',True),('completed',False)]:
            with self.subTest(boundary=boundary,after=after):
                self.prepare();self.payload['run_id']=__import__('hashlib').sha256((boundary+str(after)).encode()).hexdigest()[:24]
                self.pending();jid=self.payload['run_id'][:20]
                seed=m.WORKSPACE_ROOT/'.login-seeds'/jid;seed.mkdir(parents=True,exist_ok=True);(seed/'test').write_text('SYNTHETIC')
                if boundary=='completed':
                    original=m.durable_json
                    def fail(target,value):
                        if value.get('cleanup_status')=='cleanup_completed':raise SystemExit('synthetic crash')
                        return original(target,value)
                    context=patch.object(m,'durable_json',side_effect=fail)
                else:
                    original=getattr(m,boundary)
                    def fail(*args,**kw):
                        if after:original(*args,**kw)
                        raise SystemExit('synthetic crash')
                    context=patch.object(m,boundary,side_effect=fail)
                with context,self.assertRaises(SystemExit):m.cancel_job(jid)
                self.assertTrue(m.cancellation(jid))
                m.recover_cancellations(startup=True)
                self.assertFalse(seed.exists());self.assertEqual(m.cancellation(jid)['cleanup_status'],'cleanup_completed')
                self.assertFalse(self.fake.containers)
                with self.assertRaises(m.ApiError):m.create_job(self.payload)
    def test_journal_before_ledger_crash_is_fail_closed_and_recovered(self):
        self.prepare();self.pending();original=m.durable_json
        def fail(target,value):
            if target.parent.name=='.factory-cancellations':raise SystemExit()
            return original(target,value)
        with patch.object(m,'durable_json',side_effect=fail),self.assertRaises(SystemExit):m.cancel_job('a'*20)
        with self.assertRaises(m.ApiError):m.create_job(self.payload)
        m.recover_cancellations(startup=True)
        self.assertEqual(m.cancellation('a'*20)['cleanup_status'],'cleanup_completed')
    def test_corruption_types_isolated_and_blocked(self):
        self.prepare();seed=self.recorded();original=json.loads(m.cancellation_path('a'*20).read_text())
        changes=[None,[],{}, {'version':9},{'version':True},{'run_id':[]},{'request_hash':'bad'},
                 {'cancelled_at':True},{'cancelled_at':float('inf')},{'terminal_status':[]},
                 {'completed_before_cancel':'false'},{'version':2,'cleanup_status':'invalid'}]
        for change in changes:
            with self.subTest(change=change):
                value=original|change if isinstance(change,dict) and change else change
                m.cancellation_path('a'*20).write_text(json.dumps(value))
                with self.assertRaises(m.CancellationError):m.assert_not_cancelled('a'*20)
        m.cancellation_path('a'*20).write_text(json.dumps(original));m.recover_cancellations(startup=True)
        self.assertFalse(seed.exists())
    def test_identity_mismatch_preserved_and_no_delete(self):
        self.prepare();seed=self.recorded();m.save_workspace('a'*20,{'request_hash':'e'*64,'run_id':'a'*24})
        with self.assertRaises(m.CancellationError) as error:m.assert_not_cancelled('a'*20)
        self.assertEqual(error.exception.reason,'identity_mismatch');m.recover_cancellations(startup=True);self.assertTrue(seed.exists())
    def test_global_storage_failure_blocks_then_recovers(self):
        self.prepare();self.recorded();original=m.durable_json
        def fail(path,data):
            if path.name=='.storage-check':raise PermissionError('synthetic')
            return original(path,data)
        with patch.object(m,'durable_json',side_effect=fail),self.assertRaises(m.CancellationError) as error:m.recover_cancellations()
        self.assertTrue(error.exception.global_storage)
        with self.assertRaises(m.CancellationError):m.assert_not_cancelled('b'*20)
        m.recover_cancellations(startup=True);self.assertIsNone(m.cancellation('b'*20))
    def test_completed_results_and_completed_index_are_preserved(self):
        self.prepare();info=self.pending();info['State']={'Status':'exited','ExitCode':0,'Running':False}
        workspace=m.WORKSPACE_ROOT/('a'*20)
        (workspace/'result').write_text('preserve')
        m.cancel_job('a'*20);m.recover_cancellations(startup=True)
        self.assertEqual((workspace/'result').read_text(),'preserve');self.assertFalse(m.cleanup_path('a'*20).exists())
    def test_history_not_rescanned_on_every_sweep(self):
        self.prepare();self.recorded();m.recover_cancellations(startup=True)
        with patch.object(m,'cancellation',side_effect=AssertionError('historical rescan')):
            m.recover_cancellations();m.recover_cancellations()
    def test_per_record_permission_errors_and_log_cooldown(self):
        self.prepare();self.recorded();original=Path.read_text
        def read(path,*a,**kw):
            if path==m.cancellation_path('a'*20):raise PermissionError('private contents must not log')
            return original(path,*a,**kw)
        with patch.object(Path,'read_text',read),patch.object(m.LOG,'error') as log:
            m.recover_cancellations(startup=True);m.recover_cancellations();m.recover_cancellations()
            self.assertLessEqual(log.call_count,1)
            with self.assertRaises(m.CancellationError) as error:m.assert_not_cancelled('a'*20)
            self.assertEqual(error.exception.reason,'unreadable')

class BucketPriority(unittest.TestCase):
    def sample(self,a,b):
        def bucket(key,value):
            out={'limitId':key}
            if value!='unknown':out['primary']={'usedPercent':100 if value=='exhausted' else 95 if value=='reserve' else 20}
            if value=='blocked':out['spendControlReached']=True
            if value=='invalid':out['primary']['usedPercent']=101
            return out
        return {'rateLimits':bucket('codex',a),'rateLimitsByLimitId':{'other':bucket('other',b)}}
    def test_all_bucket_orders_and_policies_and_independent_manager_adoption(self):
        cases=[('exhausted','unknown','exhausted'),('reserve','unknown','exhausted'),('blocked','unknown','exhausted'),('available','exhausted','exhausted'),('available','unknown','unknown'),('unknown','unknown','unknown'),('available','available','available'),('available','invalid','unknown'),('exhausted','invalid','unknown')]
        for a,b,status in cases:
            for watched in ('codex,other','other,codex'):
                for policy in ('allow','block'):
                    with self.subTest(a=a,b=b,watched=watched,policy=policy),tempfile.TemporaryDirectory() as tmp:
                        data=m.codex_usage.normalize(self.sample(a,b),monitored=watched)
                        self.assertEqual(data['status'],status)
                        out=m.codex_usage.envelope(data,now=prior.NOW,monitored=watched)
                        validated=m.codex_usage.validate_result(out,monitored=watched,now=prior.NOW,started=prior.NOW-1)
                        if 'invalid' not in (a,b):self.assertEqual(validated['buckets'],data['buckets'])
                        item=prior.quotas.fake_container(timestamp=prior.NOW-1);item['Labels']['factory.auth_generation']='gen'
                        with patch.object(m,'WORKSPACE_ROOT',Path(tmp)),patch.object(m,'LIMIT_ENABLED',True),patch.object(m,'LIMIT_UNKNOWN_POLICY',policy),patch.object(m,'LIMIT_CODEX_BUCKETS',watched),patch.object(m,'auth_ready',return_value=True),patch.object(m,'auth_generation',return_value='gen'),patch.object(m,'_probe_result',return_value=out),patch.object(m.time,'time',return_value=prior.NOW):
                            allowed=m.limit_availability('codex','developer',[item])['available']
                        self.assertEqual(allowed,status=='available' or status=='unknown' and 'invalid' not in (a,b) and policy=='allow')
    def test_tampered_unknown_cannot_discard_known_bucket(self):
        data=m.codex_usage.normalize(self.sample('exhausted','unknown'),monitored='codex,other');data.update(status='unknown',reason='no_reported_windows',checked_at=prior.NOW)
        self.assertFalse(m.codex_usage.validate_result(data,monitored='codex,other')['contract_safe'])
        data['buckets'].pop('codex');self.assertFalse(m.codex_usage.validate_result(data,monitored='codex,other')['contract_safe'])
    def test_partial_unknown_preserves_reset_boundaries(self):
        raw=self.sample('available','unknown');raw['rateLimits']['primary']['resetsAt']=prior.NOW
        data=m.codex_usage.envelope(m.codex_usage.normalize(raw,monitored='codex,other'),now=prior.NOW-1,monitored='codex,other')
        self.assertEqual(m.codex_usage.freshness(data,now=prior.NOW,started=prior.NOW-2,timeout=25,ttl=300),'reset_expired')

class ReleaseBinding(unittest.TestCase):
    def module(self):
        import importlib.util
        spec=importlib.util.spec_from_file_location('retest_runtime',prior.ROOT/'release-runtime.py');mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod);return mod
    def full(self,root):
        prior.release_fixture(root)
        manifest=root/'images.tsv';manifest.write_text(manifest.read_text().replace('factory-manager:locked','factory-audit-manager:locked'))
        for c in ('registry','codex','claude','gemini','n8n','postgres'):prior.add_release_image(root,'factory-audit-'+c+':locked',prior.IMAGE)
    def services(self,mod):
        services={s:{'image':ref} for s,ref in mod.BUILT_SERVICES.items()};services['agent-manager']['environment']={'FACTORY_AGENT_IMAGE_PREFIX':'factory-audit','FACTORY_AGENT_IMAGE_TAG':'locked'};return services
    def test_snapshot_uses_only_ids_even_after_gate_retags_every_image(self):
        mod=self.module()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.full(root);inspected=[]
            with patch.object(mod,'inspect_image',side_effect=lambda ref,row:inspected.append(ref)),patch.object(mod.subprocess,'run'),patch.object(mod.subprocess,'check_output',return_value=json.dumps([{'Id':prior.IMAGE,'Config':{'Labels':{'factory.release.worker-images-contract':'1'}}}])):
                snapshot=mod.prepare_release(root,self.services(mod))
            self.assertEqual(len(inspected),14)
            self.assertTrue(all(x==prior.IMAGE for x in inspected[7:]))
            self.assertTrue(all(x['image']==prior.IMAGE and x['pull_policy']=='never' for x in snapshot['services'].values()))
            self.assertEqual(set(json.loads(snapshot['services']['agent-manager']['environment']['FACTORY_RELEASE_WORKER_IMAGES'])),set(m.PROVIDERS))
    def test_partial_inventory_and_missing_id_fail_before_start(self):
        mod=self.module()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);prior.release_fixture(root)
            with self.assertRaises(ValueError):mod.prepare_release(root,self.services(mod))
            self.full(root)
            with patch.object(mod,'inspect_image',side_effect=ValueError('missing approved image')),self.assertRaises(ValueError):mod.prepare_release(root,self.services(mod))
    def test_post_start_rejects_missing_wrong_and_unhealthy_containers(self):
        mod=self.module();snapshot={'services':{s:{'image':prior.IMAGE} for s in mod.SERVICE_COMPONENTS}}
        rows=[{'Image':prior.IMAGE,'Config':{'Labels':{'com.docker.compose.service':s}},'State':{'Running':True}} for s in mod.SERVICE_COMPONENTS if not s.startswith('image-')]
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'override.json';path.write_text(json.dumps(snapshot))
            for problem in (None,'missing','wrong','unhealthy'):
                values=copy.deepcopy(rows)
                if problem=='missing':values.pop()
                if problem=='wrong':values[0]['Image']='sha256:'+'2'*64
                if problem=='unhealthy':values[0]['State']['Running']=False
                with patch.object(mod.subprocess,'check_output',side_effect=['container-id',json.dumps(values)]):
                    if problem:
                        with self.assertRaises(ValueError):mod.verify_started(path,Path(tmp))
                    else:mod.verify_started(path,Path(tmp))
    def test_every_security_runtime_command_is_immutable(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);prior.release_fixture(root);prior.RuntimeVerification().proof(root,prior.IMAGE)
            calls=[]
            def cmd(*args):
                calls.append(args)
                return json.dumps([{'Id':prior.IMAGE,'Os':'linux','Architecture':'amd64'}]) if args[1]=='image' else ''
            with patch.object(prior.security,'command',side_effect=cmd),patch.object(prior.security,'verify_files'):
                prior.evaluate(root,True)
            self.assertTrue(any(x[1]=='run' for x in calls));self.assertTrue(all(prior.IMAGE in x for x in calls if x[1]=='run'))

class ManagerReleaseImages(RecoveryTools,unittest.TestCase):
    def test_dynamic_workers_and_probe_images_ignore_tag_changes(self):
        self.prepare()
        approved={p:prior.IMAGE for p in m.PROVIDERS}
        with patch.object(m,'RELEASE_WORKER_IMAGES',approved):
            for provider in m.PROVIDERS:
                out=m.create_job({'provider':provider,'role':'smoke'})
                item=m.inspected(out['job_id']);self.assertEqual(item['Image'],prior.IMAGE)
                self.assertEqual(m.worker_image(provider),prior.IMAGE)
    def test_pending_worker_wrong_release_identity_is_discarded(self):
        self.prepare();info=self.pending()
        with patch.object(m,'RELEASE_WORKER_IMAGES',{p:'sha256:'+'2'*64 for p in m.PROVIDERS}),self.assertRaises(m.ApiError):m.resume_job('a'*20,self.payload['run_id'],info['Config']['Labels']['factory.request_hash'])
        self.assertFalse(self.fake.containers);self.assertFalse((m.WORKSPACE_ROOT/'.login-seeds'/('a'*20)).exists())

class FinalRetestBoundaries(RecoveryTools,unittest.TestCase):
    def test_large_completed_history_has_no_per_sweep_record_reads(self):
        self.prepare()
        for n in range(300):
            jid=f'{n:020x}';seed=self.recorded(jid);__import__('shutil').rmtree(seed)
            value=json.loads(m.cancellation_path(jid).read_text());m.queue_cancellation(jid,value)
            value=m.cancellation(jid);value['cleanup_status']='cleanup_completed';m.durable_json(m.cancellation_path(jid),value);m.finish_cleanup_index(jid)
        m.recover_cancellations(startup=True)
        with patch.object(m,'cancellation',side_effect=AssertionError('historical scan')):m.recover_cancellations()
    def test_known_exhaustion_denies_regular_and_resumed_start(self):
        self.prepare();info=self.pending();data=m.codex_usage.envelope(m.codex_usage.normalize(BucketPriority().sample('exhausted','unknown'),monitored='codex,other'),now=prior.NOW,monitored='codex,other')
        info['Config']['Labels']['factory.created_at']=str(prior.NOW-1)
        item=prior.quotas.fake_container(timestamp=prior.NOW-1);item['Labels']['factory.auth_generation']='gen'
        with patch.object(m,'LIMIT_ENABLED',True),patch.object(m,'LIMIT_UNKNOWN_POLICY','allow'),patch.object(m,'LIMIT_CODEX_BUCKETS','codex,other'),patch.object(m,'_probe_result',return_value=data),patch.object(m,'docker_list',return_value=[item]),patch.object(m.time,'time',return_value=prior.NOW):
            with self.assertRaises(m.ApiError):m.resume_job('a'*20,self.payload['run_id'],info['Config']['Labels']['factory.request_hash'])
            with self.assertRaises(m.ApiError):m.create_job(self.payload)
        self.assertFalse(self.fake.starts)
    def test_failed_cleanup_retries_after_persistent_cooldown(self):
        self.prepare();self.recorded();m.recover_cancellations(startup=True)
        m.queue_cancellation('a'*20,m.cancellation('a'*20))
        with patch.object(m,'clear_job_seed',side_effect=OSError('synthetic')):m.recover_cancellations()
        value=m.cancellation('a'*20);self.assertEqual(value['cleanup_status'],'cleanup_failed')
        with patch.object(m.time,'time',return_value=value['cleanup_retry_at']+61):m.recover_cancellations()
        self.assertEqual(m.cancellation('a'*20)['cleanup_status'],'cleanup_completed')
        self.assertNotIn((str(m.WORKSPACE_ROOT/'.factory-cancellations'),'a'*20),m.CANCELLATION_RETRY)

class ThreeBuckets(unittest.TestCase):
    def test_three_buckets_and_both_windows_respect_exhaustion(self):
        for exhausted in ('primary','secondary'):
            raw=BucketPriority().sample('available','unknown');raw['rateLimits'][exhausted]={'usedPercent':100}
            raw['rateLimitsByLimitId']['third']={'limitId':'third','primary':{'usedPercent':20}}
            for watched in ('codex,other,third','third,other,codex','other,codex,third'):
                self.assertEqual(m.codex_usage.normalize(raw,monitored=watched)['status'],'exhausted')

class LegacyWorkspaceRecovery(RecoveryTools,unittest.TestCase):
    def test_pre_ledger_checkout_cancel_migrates_without_container(self):
        self.prepare();jid='a'*20
        m.save_workspace(jid,{'created':prior.NOW,'timeout':900,'requires_ack':True,'run_id':'a'*24,'request_hash':'f'*64,'preparation_cancelled':True})
        seed=m.WORKSPACE_ROOT/'.login-seeds'/jid;seed.mkdir(parents=True);(seed/'test').write_text('SYNTHETIC')
        m.recover_cancellations(startup=True)
        self.assertFalse(seed.exists());self.assertEqual(m.cancellation(jid)['cleanup_status'],'cleanup_completed')
    def test_http_cancel_reports_actual_completed_cleanup(self):
        self.prepare();self.pending();out=m.cancel_job('a'*20)
        self.assertEqual(out['cleanup_status'],'cleanup_completed')
        self.assertEqual(m.pending_checkout('a'*20)['cleanup_status'],'cleanup_completed')

class RecoveryMonitoring(RecoveryTools,unittest.TestCase):
    def test_global_storage_failure_logging_is_bounded(self):
        self.prepare()
        with patch.object(m,'sweep_once',side_effect=m.CancellationError('storage_unavailable',global_storage=True)),patch.object(m.time,'sleep',side_effect=[None,None,SystemExit()]),patch.object(m.LOG,'error') as log:
            with self.assertRaises(SystemExit):m.sweeper()
            self.assertEqual(log.call_count,1)

class TarSourceEvidence(unittest.TestCase):
    def fixture(self,root):
        import gzip
        prior.release_fixture(root);files=prior.RuntimeVerification().proof(root,prior.IMAGE)
        proof=json.loads((root/'remediation-evidence.json').read_text());proof['images'][prior.IMAGE]['files_sha256'].update(prior.security.NPM_TAR_FILES)
        proof['images'][prior.IMAGE]['npm_tar_upstream_sha256']=prior.security.NPM_TAR_UPSTREAM_SHA256
        report_path=root/(prior.IMAGE[7:]+'.vulnerabilities.json.gz')
        with gzip.open(report_path,'rt') as f:report=json.load(f)
        report['matches']=[{'vulnerability':{'id':'GHSA-25mm-r35j-6hgm','severity':'High','fix':{'state':'fixed','versions':['8.0.0']}},'artifact':{'name':'tar','version':'7.5.22+factory.1'}}]
        with gzip.open(report_path,'wt') as f:json.dump(report,f)
        (root/'remediation-evidence.json').write_text(json.dumps(proof));return proof
    def test_exact_backport_evidence_is_source_fix_not_waiver(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.fixture(root);out=prior.evaluate(root)
            self.assertEqual(out['unresolved_prioritized_matches'],0)
            self.assertEqual(out['resolved_scanner_matches'][0]['status'],'fixed_upstream_tar_sync_pending_source')
            self.assertFalse(out['verified_runtime_hashes'])
    def test_unrelated_or_incomplete_patch_cannot_pass_policy(self):
        for corruption in ('hash','source','version'):
            with self.subTest(corruption=corruption),tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);proof=self.fixture(root)
                if corruption=='hash':proof['images'][prior.IMAGE]['files_sha256'].pop(next(iter(prior.security.NPM_TAR_FILES)))
                elif corruption=='source':proof['images'][prior.IMAGE]['npm_tar_upstream_sha256']='bad'
                else:
                    import gzip
                    path=root/(prior.IMAGE[7:]+'.vulnerabilities.json.gz')
                    with gzip.open(path,'rt') as f:doc=json.load(f)
                    doc['matches'][0]['artifact']['version']='7.5.22'
                    with gzip.open(path,'wt') as f:json.dump(doc,f)
                (root/'remediation-evidence.json').write_text(json.dumps(proof))
                with self.assertRaises(prior.security.SecurityFindingsFailure):prior.evaluate(root)

class FactoryReleaseCommand(unittest.TestCase):
    def run_start(self,mode,fail=False):
        import subprocess,os
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'bin').mkdir();runtime=ReleaseBinding().module();services=ReleaseBinding().services(runtime)
            for name in ('factory.sh','compose.yaml','.env.example','release-runtime.py','release-security.py','release_inventory_contract.py'):
                __import__('shutil').copy2(prior.ROOT/name,root/name)
            inventory=root/'release-inventory';inventory.mkdir();ReleaseBinding().full(inventory)
            (root/'services.json').write_text(json.dumps({'services':services}))
            mock=root/'bin/docker';mock.write_text('''#!/usr/bin/python3
import json,sys,os
from pathlib import Path
a=sys.argv[1:];r=Path(os.environ['MOCK_ROOT']);row={'args':a}
if a and a[0]=='compose' and 'up' in a:
 for i,v in enumerate(a):
  if v=='-f' and a[i+1].endswith('compose.json'):row['snapshot']=json.loads(Path(a[i+1]).read_text())
with (r/'calls.log').open('a') as f:f.write(json.dumps(row)+'\\n')
identity='sha256:'+'1'*64
if a[:2]==['image','inspect']:
 print(identity+' linux/amd64' if '--format' in a else json.dumps([{'Id':identity,'Os':'linux','Architecture':'amd64','Config':{'Labels':{'factory.release.worker-images-contract':'1'}}}]))
elif a and a[0]=='compose':
 if 'config' in a and '--format' in a:print((r/'services.json').read_text())
 elif 'up' in a and os.environ.get('MOCK_FAIL')=='1':sys.exit(44)
 elif 'ps' in a and '--all' in a:print('fake')
elif a and a[0]=='inspect':
 services=json.loads((r/'services.json').read_text())['services']
 print(json.dumps([{'Image':identity,'Config':{'Labels':{'com.docker.compose.service':s}},'State':{'Running':True}} for s in services if not s.startswith('image-')]))
''');mock.chmod(0o755)
            env={'PATH':str(root/'bin')+':/usr/local/bin:/usr/bin:/bin','HOME':str(root),'MOCK_ROOT':str(root),'MOCK_FAIL':'1' if fail else '0','DOCKER_HOST':'unix:///nonexistent/retest.sock'}
            subprocess.run(['bash','factory.sh','init'],cwd=root,env=env,check=True,capture_output=True)
            command=['bash','factory.sh','start']+(['--release-images'] if mode=='release' else [])
            run=subprocess.run(command,cwd=root,env=env,capture_output=True,text=True,timeout=30)
            calls=[json.loads(line) for line in (root/'calls.log').read_text().splitlines()]
            return run,calls
    def test_release_start_uses_snapshot_and_postcheck(self):
        run,calls=self.run_start('release');self.assertEqual(run.returncode,0,run.stderr)
        ups=[x for x in calls if x['args'][0]=='compose' and 'up' in x['args']]
        self.assertTrue(ups)
        for row in ups:
            self.assertIn('--no-build',row['args']);self.assertIn('never',row['args'])
            self.assertTrue(all(v['image']==prior.IMAGE for v in row['snapshot']['services'].values()))
        self.assertTrue(any(x['args'][0]=='inspect' for x in calls))
    def test_partial_start_failure_reports_error_and_preserves_data(self):
        run,calls=self.run_start('release',True);self.assertNotEqual(run.returncode,0)
        self.assertIn('Daten bleiben erhalten',run.stderr)
        self.assertFalse(any('down' in x['args'] for x in calls))
    def test_development_start_keeps_build_mode(self):
        run,calls=self.run_start('development');self.assertEqual(run.returncode,0,run.stderr)
        ups=[x for x in calls if x['args'][0]=='compose' and 'up' in x['args']]
        self.assertTrue(ups);self.assertTrue(all('--build' in x['args'] and 'snapshot' not in x for x in ups))

class LateCreatedContainer(RecoveryTools,unittest.TestCase):
    def test_completed_cleanup_rearms_if_docker_create_becomes_visible_late(self):
        self.prepare();info=copy.deepcopy(self.pending());m.cancel_job('a'*20)
        self.assertEqual(m.cancellation('a'*20)['cleanup_status'],'cleanup_completed')
        self.fake.containers[info['Name']]=info
        rows=self.fake('GET','/containers/json')
        with patch.object(m,'streamed_containers',return_value=iter(rows)):m.sweep_once()
        self.assertFalse(self.fake.containers);self.assertFalse(self.fake.starts)
        self.assertEqual(m.cancellation('a'*20)['cleanup_status'],'cleanup_completed')

class EnvelopeNoDataSafety(unittest.TestCase):
    def test_transport_unknown_cannot_erase_an_explicit_provider_block(self):
        value=m.codex_usage.base(['codex'],5)|m.codex_usage.unknown('codex_rate_limits_timeout')|{'ordinary_usage_allowed':False}
        self.assertFalse(m.codex_usage.envelope(value,now=prior.NOW)['contract_safe'])
    def test_no_windows_reason_requires_the_reported_bucket_structure(self):
        value=m.codex_usage.base(['codex'],5)|m.codex_usage.unknown('no_reported_windows')|{'checked_at':prior.NOW}
        self.assertFalse(m.codex_usage.validate_result(value)['contract_safe'])

class HistoricalManagerReleaseSafety(unittest.TestCase):
    def test_legacy_manager_cannot_silently_ignore_release_worker_map(self):
        mod=ReleaseBinding().module()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);ReleaseBinding().full(root)
            with patch.object(mod,'inspect_image'),patch.object(mod.subprocess,'check_output',return_value=json.dumps([{'Id':prior.IMAGE,'Config':{'Labels':{}}}])),patch.object(mod.subprocess,'run') as gate:
                with self.assertRaisesRegex(ValueError,'immutable worker image contract'):mod.prepare_release(root,ReleaseBinding().services(mod))
                gate.assert_not_called()
