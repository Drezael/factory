"""Synthetic credential isolation, repository binding and real SOPS round trips."""
import copy
import base64
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from unittest.mock import Mock

import test_manager as manager_tests
from test_registry_allowlist import app, registry_files
import registry_credentials as crypto
import registry_cli

manager = manager_tests.manager
FakeEngine = manager_tests.FakeEngine

TOKEN = 'github_pat_'+'synthetic'*5
REPO = 'acme/project'


def sealed():
    return {'version':2, 'repository':'https://github.com/'+REPO,
            'clone_token':'ENC[AES256_GCM,data:synthetic,iv:abc,tag:abc,type:str]',
            'sops':{'age':[{'recipient':'age1'+'q'*58, 'enc':'-----BEGIN AGE ENCRYPTED FILE-----\nsynthetic\n-----END AGE ENCRYPTED FILE-----\n'}],
                    'encrypted_regex':'^clone_token$', 'lastmodified':'2026-12-01T00:00:00Z',
                    'mac':'ENC[AES256_GCM,data:synthetic,iv:abc,tag:abc,type:str]', 'version':'3.13.3'}}


class Validation(unittest.TestCase):
    def test_registry_resolves_encrypted_entry_without_decrypting_it(self):
        text=json.dumps(sealed());gh=Mock()
        gh.get.side_effect=[([{'type':'file','name':'x.repo','path':'repos/x.repo','size':len(text)}],''),
                            ({'encoding':'base64','content':base64.b64encode(text.encode()).decode()},''),
                            ({'full_name':REPO,'owner':{'login':'acme','type':'Organization'},'has_issues':True,'default_branch':'main'},'')]
        config=registry_files.parse_allowlist(gh,'acme/registry','main','repos',parse_config=app.parse_config,validate_slug=app._validate_repo_slug)[0]
        self.assertEqual(config['checkout_credential'],text)
        self.assertNotIn(TOKEN,json.dumps(config))
        gh.request.assert_not_called()

    def test_registry_preserves_url_entries_and_rejects_plaintext_tokens(self):
        self.assertEqual(registry_files.parse_entry('https://github.com/'+REPO,'x.repo'),(REPO,None))
        text=json.dumps(sealed())
        self.assertEqual(registry_files.parse_entry(text,'x.repo'),(REPO,text))
        invalid=sealed();invalid['clone_token']=TOKEN
        for value in (json.dumps(invalid),text[:-1]+',"version":2}', '{'+('['*1500), 'x'*17000):
            with self.subTest(value_type=type(value).__name__),self.assertRaises(ValueError):
                registry_files.parse_entry(value,'x.repo')

    def test_rejects_mismatched_repository_extra_keys_backends_plugins_and_unbounded_inputs(self):
        crypto.validate(json.dumps(sealed()),REPO)
        cases=[None,[],{},True,'x'*17000,json.dumps(sealed())[:-1]+',"version":2}']
        for mutate in (
            lambda x:x.update(repository='https://github.com/acme/other'),
            lambda x:x.update(version=True),lambda x:x.update(clone_token=TOKEN),
            lambda x:x.update(unexpected='field'),lambda x:x['sops'].update(mac_only_encrypted=True),
            lambda x:x['sops'].update(kms=[{'arn':'untrusted'}]),lambda x:x['sops'].update(encrypted_regex='.*'),
            lambda x:x['sops'].update(age=[]),lambda x:x['sops']['age'][0].update(recipient='age1plugin1evil'),
            lambda x:x['sops']['age'][0].update(enc='x'*5000)):
            value=sealed();mutate(value);cases.append(json.dumps(value))
        for value in cases:
            with self.subTest(value_type=type(value).__name__),self.assertRaises(crypto.CredentialError):
                crypto.validate(value,REPO)
        for value in cases[6:]:
            # Repository mismatch is a manager-level binding check; other
            # format/metadata failures must already stop registry ingestion.
            if json.loads(value).get('repository') != 'https://github.com/'+REPO:
                continue
            with self.assertRaises(ValueError):registry_files.parse_entry(value,'x.repo')

    def test_missing_unsafe_or_symlink_key_fails_before_decryption(self):
        with tempfile.TemporaryDirectory() as temp:
            key=Path(temp)/'key'
            with patch.object(crypto,'KEY_FILE',key),patch.object(crypto.subprocess,'run') as command:
                with self.assertRaises(crypto.CredentialError):crypto.decrypt(json.dumps(sealed()),REPO)
                key.write_text('AGE-SECRET-KEY-1'+'A'*58);key.chmod(0o644)
                with self.assertRaises(crypto.CredentialError):crypto.decrypt(json.dumps(sealed()),REPO)
                key.chmod(0o600);link=Path(temp)/'link';link.symlink_to(key)
                with patch.object(crypto,'KEY_FILE',link),self.assertRaises(crypto.CredentialError):
                    crypto.decrypt(json.dumps(sealed()),REPO)
                command.assert_not_called()

    def test_crypto_error_is_sanitized_and_uses_no_inherited_provider_environment(self):
        with tempfile.TemporaryDirectory() as temp:
            key=Path(temp)/'key';key.write_text('AGE-SECRET-KEY-1'+'A'*58);key.chmod(0o600)
            with patch.object(crypto,'KEY_FILE',key),patch.object(crypto.subprocess,'run',side_effect=subprocess.CalledProcessError(1,'sops',stderr=TOKEN)) as command:
                with self.assertRaises(crypto.CredentialError) as caught:crypto.decrypt(json.dumps(sealed()),REPO)
                self.assertNotIn(TOKEN,str(caught.exception))
                self.assertEqual(set(command.call_args.kwargs['env']),{'PATH','HOME','SOPS_AGE_KEY_FILE'})
                self.assertEqual(command.call_args.kwargs['stderr'],subprocess.DEVNULL)


class ManagerIsolation(unittest.TestCase):
    setUp = manager_tests.ValidationTests.setUp
    tearDown = manager_tests.ValidationTests.tearDown
    def test_per_repo_secret_only_enters_checkout_and_never_model_or_persistent_metadata(self):
        fake=FakeEngine();created=[]
        def engine(method,path,payload=None,**kwargs):
            if method=='POST' and path.startswith('/containers/create'):created.append(payload)
            return fake(method,path,payload,**kwargs)
        with patch.object(manager,'engine',side_effect=engine),patch.object(manager,'auth_ready',return_value=True), \
             patch.object(manager,'prepare_job_auth'),patch.object(manager,'limit_availability',return_value={'available':True}), \
             patch.object(crypto,'decrypt',return_value=TOKEN),patch.object(manager,'GITHUB_TOKEN','legacy-global'):
            manager.create_job({'role':'developer','task':'test','repository':REPO,'checkout_credential':json.dumps(sealed())})
        helper,model=created
        self.assertIn('FACTORY_GITHUB_TOKEN='+TOKEN,helper['Env'])
        self.assertNotIn(TOKEN,json.dumps(model));self.assertNotIn('legacy-global',json.dumps(created))
        self.assertFalse(any('registry-secrets' in json.dumps(m) for c in created for m in c['HostConfig']['Mounts']))
        self.assertFalse(any(TOKEN in p.read_text() for p in manager.WORKSPACE_ROOT.rglob('*.json')))

    def test_bad_credential_never_falls_back_to_global_token_or_creates_container(self):
        fake=FakeEngine()
        with patch.object(manager,'engine',fake),patch.object(manager,'auth_ready',return_value=True), \
             patch.object(manager,'prepare_job_auth'),patch.object(manager,'limit_availability',return_value={'available':True}), \
             patch.object(crypto,'decrypt',side_effect=crypto.CredentialError('cannot decrypt')),patch.object(manager,'GITHUB_TOKEN','legacy-global'):
            with self.assertRaises(manager.ApiError):
                manager.create_job({'role':'developer','task':'test','repository':REPO,'checkout_credential':json.dumps(sealed())})
        self.assertFalse(fake.containers)

    def test_shared_login_still_produces_fresh_specialized_workers_and_blocks_parallel_use(self):
        fake=FakeEngine();profiles={'codex':{r:'default' for r in manager.ROLES}}
        with patch.object(manager,'engine',fake),patch.object(manager,'ROLE_PROFILE',profiles), \
             patch.object(manager,'auth_ready',return_value=True),patch.object(manager,'prepare_job_auth'), \
             patch.object(manager,'limit_availability',return_value={'available':True}):
            for role in ('planner','developer','reviewer'):
                manager.create_job({'role':role,'task':'specialized '+role})
            configs=[x['Config'] for x in fake.containers.values()]
            self.assertEqual(len(configs),3)
            self.assertEqual({c['Labels']['factory.profile'] for c in configs},{'default'})
            self.assertEqual({c['Labels']['factory.role'] for c in configs},{'planner','developer','reviewer'})
            self.assertEqual(len({c['Labels']['factory.job_id'] for c in configs}),3)
            next(iter(fake.containers.values()))['State']['Status']='running'
            with self.assertRaises(manager.ApiError) as caught:manager.create_job({'role':'reviewer','task':'another review'})
            self.assertEqual(caught.exception.code,429)


@unittest.skipUnless(os.environ.get('FACTORY_TEST_SOPS_BIN') and os.environ.get('FACTORY_TEST_AGE_KEYGEN_BIN'), 'Pinned real crypto tools not provided')
class RealCrypto(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.key=Path(self.temp.name)/'age.key'
        subprocess.run([os.environ['FACTORY_TEST_AGE_KEYGEN_BIN'],'-o',str(self.key)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        self.recipient=subprocess.check_output([os.environ['FACTORY_TEST_AGE_KEYGEN_BIN'],'-y',str(self.key)],text=True).strip()
        self.patches=[patch.object(crypto,'SOPS',os.environ['FACTORY_TEST_SOPS_BIN']),patch.object(crypto,'KEY_FILE',self.key)]
        for p in self.patches:p.start();self.addCleanup(p.stop)

    def test_roundtrip_reloaded_key_and_token_rotation(self):
        first=registry_cli.encrypt(REPO,self.recipient,TOKEN)
        self.assertNotIn(TOKEN,first)
        self.assertEqual(crypto.decrypt(first,REPO),TOKEN)
        rotated=registry_cli.encrypt(REPO,self.recipient,TOKEN+'new')
        self.assertEqual(crypto.decrypt(rotated,REPO),TOKEN+'new')
        # A fresh process reads only the persistent key, as after manager restart.
        result=subprocess.check_output([crypto.SOPS,'decrypt','--input-type','json','--output-type','json','/dev/stdin'],
            input=rotated.encode(),env={'SOPS_AGE_KEY_FILE':str(self.key)},stderr=subprocess.DEVNULL)
        self.assertEqual(json.loads(result)['clone_token'],TOKEN+'new')

    @unittest.skipUnless(os.environ.get('FACTORY_TEST_OLD_SOPS_BIN'), 'Original SOPS binary not provided')
    def test_existing_envelopes_and_new_envelopes_remain_cross_compatible(self):
        old = os.environ['FACTORY_TEST_OLD_SOPS_BIN']
        with patch.object(crypto,'SOPS',old):
            previous = registry_cli.encrypt(REPO,self.recipient,TOKEN)
        self.assertEqual(crypto.decrypt(previous,REPO),TOKEN)
        current = registry_cli.encrypt(REPO,self.recipient,TOKEN)
        result = subprocess.check_output(
            [old,'decrypt','--input-type','json','--output-type','json','/dev/stdin'],
            input=current.encode(), env={'SOPS_AGE_KEY_FILE':str(self.key)},
            stderr=subprocess.DEVNULL, timeout=10)
        self.assertEqual(json.loads(result)['clone_token'],TOKEN)

    def test_repository_tamper_and_ciphertext_tamper_fail_mac_validation(self):
        text=registry_cli.encrypt(REPO,self.recipient,TOKEN)
        for field in ('repository','clone_token'):
            value=json.loads(text)
            if field=='repository':value[field]='https://github.com/acme/other';repo='acme/other'
            else:value[field]=value[field].replace('data:','data:AAAA',1);repo=REPO
            with self.subTest(field=field),self.assertRaises(crypto.CredentialError):
                crypto.decrypt(json.dumps(value),repo)

    def test_wrong_key_and_classic_token_are_rejected(self):
        text=registry_cli.encrypt(REPO,self.recipient,TOKEN)
        with self.assertRaises(ValueError):registry_cli.encrypt(REPO,self.recipient,'ghp_'+'a'*36)
        self.key.unlink();subprocess.run([os.environ['FACTORY_TEST_AGE_KEYGEN_BIN'],'-o',str(self.key)],check=True,stderr=subprocess.DEVNULL)
        with self.assertRaises(crypto.CredentialError):crypto.decrypt(text,REPO)
