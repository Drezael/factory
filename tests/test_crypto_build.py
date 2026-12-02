"""Fail closed on corrupt crypto build inputs and escaping source archives."""
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('crypto_build', ROOT/'manager/install_crypto_tools.py')
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)


class BuildInputs(unittest.TestCase):
    def test_hash_and_download_size_fail_before_extraction(self):
        data = b'synthetic archive'
        digest = hashlib.sha256(data).hexdigest()
        with patch.object(build,'urlopen',side_effect=lambda *a,**k:io.BytesIO(data)):
            self.assertEqual(build.download('https://invalid.example/input',digest),data)
            with self.assertRaises(ValueError):
                build.download('https://invalid.example/input','0'*64)
            with patch.object(build,'MAX_DOWNLOAD',4),self.assertRaises(ValueError):
                build.download('https://invalid.example/input',digest)

    def archive(self, name, *, link=None):
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer,mode='w:gz') as archive:
            item = tarfile.TarInfo(name)
            if link:
                item.type=tarfile.SYMTYPE;item.linkname=link
            else:
                item.size=2
            archive.addfile(item,None if link else io.BytesIO(b'ok'))
        return buffer.getvalue()

    def test_archive_cannot_escape_through_paths_or_symlinks(self):
        for name,link in (('../escaped',None),('source/link','../../escaped')):
            with self.subTest(name=name),tempfile.TemporaryDirectory() as root:
                directory=Path(root)/'extract'
                with self.assertRaises(tarfile.FilterError):
                    build.extract(self.archive(name,link=link),directory)
                self.assertFalse((Path(root)/'escaped').exists())

    def test_single_source_root_preserved_and_multiple_roots_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            directory=Path(root)/'extract'
            source=build.extract(self.archive('source/file'),directory)
            self.assertEqual((source/'file').read_bytes(),b'ok')
            (directory/'second').mkdir()
            with self.assertRaises(ValueError):
                build.extract(self.archive('source/file'),directory)

    def test_missing_dependency_source_never_gets_main_project_license(self):
        with tempfile.TemporaryDirectory() as root:
            source=Path(root);(source/'LICENSE').write_text('main project only')
            raw=json.dumps({'Module':{'Path':'dependency','Version':'v1.0.0'}})
            with patch.object(build.subprocess,'check_output',return_value=raw),self.assertRaises(ValueError):
                build.licenses('go',source,{},source/'licenses',['./cmd/example'])
            self.assertFalse((source/'licenses').exists())
