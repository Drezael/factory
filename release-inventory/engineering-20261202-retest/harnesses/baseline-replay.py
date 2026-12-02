import subprocess,tempfile,tarfile,io,shutil
from pathlib import Path
repo=Path('/mnt/e/github/factory');baseline='a56c4a9e26fb0c227062fa5656811ea78090f313'
names=['Recovery::test_ea007_containerless_cancel_recovers_credentials_immediately','Recovery::test_ea010_bad_record_does_not_block_independent_cleanup','Quota::test_ea008_exhaustion_beats_unknown_and_survives_envelope','Release::test_ea009_runtime_uses_verified_identity_not_tag']
with tempfile.TemporaryDirectory(prefix='factory-retest-baseline-') as tmp:
 data=subprocess.check_output(['git','archive',baseline],cwd=repo)
 with tarfile.open(fileobj=io.BytesIO(data)) as tar:tar.extractall(tmp,filter='data')
 shutil.copy2(repo/'tests/test_engineering_retest.py',Path(tmp)/'tests/test_engineering_retest.py')
 env={'PATH':'/usr/local/bin:/usr/bin:/bin','HOME':'/home/gerald/factory-systemabnahme/fixtures/offline-home','PYTHONPATH':'/home/gerald/factory-systemabnahme/fixtures/python-deps','PYTHONNOUSERSITE':'1','PYTEST_DISABLE_PLUGIN_AUTOLOAD':'1','DOCKER_HOST':'unix:///nonexistent/retest.sock'}
 p=subprocess.run(['/tmp/factory-continued-test-env/bin/python','-m','pytest','-q',*[str(Path(tmp)/'tests/test_engineering_retest.py')+'::'+n for n in names]],env=env,cwd=tmp,capture_output=True,text=True)
 log=p.stdout+p.stderr;assert p.returncode==1 and '4 failed' in log,log
 Path('/tmp/factory-retest-baseline-regression-replay.log').write_text(log+'\nSEC-001 actual original npm tar 7.5.22 runtime reproduction:\n'+Path('/tmp/factory-retest-tar-red.log').read_text()+'Original runtime test exit code: 1 (expected).\n')
 print('All four final regressions fail on the base commit; fifth finding reproduced against the actual original tar package.')
