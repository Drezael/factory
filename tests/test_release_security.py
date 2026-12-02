"""A newly introduced actionable vulnerability must block release promotion."""
import csv
import gzip
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('release_security',ROOT/'release-security.py')
security=importlib.util.module_from_spec(spec)
spec.loader.exec_module(security)


class ReleaseSecurityTests(unittest.TestCase):
    def inventory(self,root,severity,fix,**package):
        identity='sha256:'+'a'*64
        (root/'images.tsv').write_text('image\timage_id\tplatform\nfactory-test:locked\t'+identity+'\tlinux/amd64\n')
        (root/'remediation-evidence.json').write_text(json.dumps({'images':{},'accepted_risks':['everything']}))
        (root/'curl-advisories.json').write_text('{}')
        report={'source':{'type':'image','target':{'imageID':identity,'userInput':identity,'os':'linux','architecture':'amd64'}},'matches':[{'vulnerability':{'id':'CVE-new-unreviewed','severity':severity,'fix':{'state':fix}},
                            'artifact':{'name':'openssl','version':'old',**package}}]}
        with gzip.open(root/(identity[7:]+'.vulnerabilities.json.gz'),'wt') as file:json.dump(report,file)
        with gzip.open(root/(identity[7:]+'.spdx.json.gz'),'wt') as file:json.dump({'name':identity,'spdxVersion':'SPDX-2.3','packages':[]},file)

    def test_new_critical_or_fixable_high_cannot_be_waived(self):
        for severity,fix in [('Critical','fixed'),('Critical','wont-fix'),('High','fixed')]:
            with self.subTest(severity=severity,fix=fix),tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);self.inventory(root,severity,fix)
                with self.assertRaisesRegex(ValueError,'Unresolved prioritized'):
                    security.evaluate(root,components={"manager":"factory-test:locked"})

    def test_no_namespace_or_version_only_exemption(self):
        for package in [{'name':'curl','version':'8.23.0-1+factory1'},
                        {'name':'zod','version':'3.25.76+factory.1'},
                        {'name':'graphicsmagick','version':'1.3.49-r0'}]:
            with self.subTest(package=package),tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);self.inventory(root,'Critical','fixed',**package)
                with self.assertRaisesRegex(ValueError,'Unresolved prioritized'):
                    security.evaluate(root,components={"manager":"factory-test:locked"})

    def test_self_declared_fix_without_runtime_files_is_rejected(self):
        for kind in ('worker','n8n'):
            with self.subTest(kind=kind),tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);self.inventory(root,'Critical','fixed')
                proof={'images':{'sha256:'+'a'*64:{'kind':kind,'files_sha256':{}}}}
                (root/'remediation-evidence.json').write_text(json.dumps(proof))
                with self.assertRaisesRegex(ValueError,'required runtime files'):
                    security.evaluate(root,components={"manager":"factory-test:locked"})

    def test_nonprioritized_matches_stay_in_raw_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.inventory(root,'Medium','fixed')
            result=security.evaluate(root,components={"manager":"factory-test:locked"})
            self.assertEqual(result['unresolved_prioritized_matches'],0)
            report=next(root.glob('*.gz'))
            self.assertIn('CVE-new-unreviewed',gzip.open(report,'rt').read())
