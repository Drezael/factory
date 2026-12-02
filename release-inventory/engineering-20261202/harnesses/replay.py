import subprocess,tempfile,tarfile,io,json,os,shutil
from pathlib import Path
root=Path('/mnt/e/github/factory');baseline='e7747ac4badd06360adb1e980c911a5ecd255ea2'
names=['Lifecycle::test_ea001_cancel_created_then_retry_never_starts','QuotaContract::test_ea002_present_invalid_window_never_allows','Lifecycle::test_ea003_creation_uses_checked_immutable_image','ReleaseContract::test_ea004_header_only_inventory_is_rejected','ReleaseContract::test_ea005_no_runtime_hash_success_without_checked_files','QuotaContract::test_ea006_reset_expired_invalidates_measurement']
with tempfile.TemporaryDirectory(prefix='factory-engineering-baseline-') as tmp:
 data=subprocess.check_output(['git','archive',baseline],cwd=root)
 with tarfile.open(fileobj=io.BytesIO(data),mode='r:') as tar:tar.extractall(tmp,filter='data')
 shutil.copy2(root/'tests/test_engineering_20261202.py',Path(tmp)/'tests/test_engineering_20261202.py')
 env={'PATH':'/usr/local/bin:/usr/bin:/bin','HOME':'/home/gerald/factory-systemabnahme/fixtures/offline-home','PYTHONPATH':'/home/gerald/factory-systemabnahme/fixtures/python-deps','PYTHONNOUSERSITE':'1','PYTEST_DISABLE_PLUGIN_AUTOLOAD':'1','DOCKER_HOST':'unix:///nonexistent/factory-engineering-baseline.sock'}
 run=subprocess.run(['/tmp/factory-continued-test-env/bin/python','-m','pytest','-q',*[str(Path(tmp)/'tests/test_engineering_20261202.py')+'::'+n for n in names]],cwd=tmp,env=env,capture_output=True,text=True,timeout=60)
 log=run.stdout+run.stderr;Path('/tmp/factory-engineering-baseline-replay.log').write_text(log)
 assert run.returncode==1 and '6 failed' in log,log[-1000:]
 print('Final six regressions replayed against original commit: all six fail as required.')
