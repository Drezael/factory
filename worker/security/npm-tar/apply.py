"""Exact downstream backport of node-tar 73b352e UnpackSync UNPEND fix.

No dependency upgrade: npm 12.2.3 still requires the stream/sync API removed in v8.
"""
import hashlib,json,re,sys
from pathlib import Path
ROOT=Path(sys.argv[1] if len(sys.argv)>1 else '/usr/local/lib/node_modules/npm/node_modules/tar')
EXPECTED={'dist/esm/index.min.js':'1902a2a0b8cc2771f7e2aa0a855e9215a2d1023b1345fd504d28eb9c420c958c',
 'dist/esm/unpack.js':'d95795464b13cfa4b5a9da8497d189ca946749951b73b22f4d017c4eace7dfbe',
 'dist/commonjs/index.min.js':'b9464172723801f6ad013a1a819b5f31838753559d56c879202d7fb3c1326167',
 'dist/commonjs/unpack.js':'03515ed98f5df6ec0f23177b7016274f8cdc91b038d0dcd036f438a70e614eed'}
meta=json.loads((ROOT/'package.json').read_text());assert meta['version']=='7.5.22'
files={}
for relative,digest in EXPECTED.items():
 p=ROOT/relative;data=p.read_bytes();assert hashlib.sha256(data).hexdigest()==digest,relative
 text=data.decode()
 if relative.endswith('unpack.js'):
  # Both CJS and ESM publish the same named class and symbol.
  anchor='class UnpackSync extends Unpack {'
  assert text.count(anchor)==1
  text=text.replace(anchor,anchor+'\n    [UNPEND]() {}',1)
 else:
  symbol=re.findall(r'([A-Za-z_$][\w$]*)=Symbol\("unpend"\)',text);assert len(symbol)==1
  pattern=r'(class extends [A-Za-z_$][\w$]*\{sync=!0;)(\[[A-Za-z_$][\w$]*\]\([A-Za-z_$][\w$]*,[A-Za-z_$][\w$]*\)\{return super)'
  text,count=re.subn(pattern,lambda m:m[1]+'['+symbol[0]+'](){}'+m[2],text);assert count==1
 p.write_text(text);files[str(p)]=hashlib.sha256(p.read_bytes()).hexdigest()
meta['version']='7.5.22+factory.1';(ROOT/'package.json').write_text(json.dumps(meta,indent=2)+'\n')
files[str(ROOT/'package.json')]=hashlib.sha256((ROOT/'package.json').read_bytes()).hexdigest()
Path('/opt/factory-security/npm-tar-patch.json').write_text(json.dumps({'advisory':'GHSA-25mm-r35j-6hgm',
 'upstream_commit':'73b352e','upstream_version':'7.5.22','downstream_version':meta['version'],
 'operation':'UnpackSync overrides UNPEND with no-op: synchronous work has no pending count.',
 'original_sha256':EXPECTED,'files_sha256':files},indent=2)+'\n')
