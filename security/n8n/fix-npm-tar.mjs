// Same pinned upstream UNPEND backport as the worker applier, for Node-only n8n.
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
const root='/usr/local/lib/node_modules/npm/node_modules/tar';
const original={
 'dist/esm/index.min.js':'1902a2a0b8cc2771f7e2aa0a855e9215a2d1023b1345fd504d28eb9c420c958c',
 'dist/esm/unpack.js':'d95795464b13cfa4b5a9da8497d189ca946749951b73b22f4d017c4eace7dfbe',
 'dist/commonjs/index.min.js':'b9464172723801f6ad013a1a819b5f31838753559d56c879202d7fb3c1326167',
 'dist/commonjs/unpack.js':'03515ed98f5df6ec0f23177b7016274f8cdc91b038d0dcd036f438a70e614eed'};
const hash=data=>crypto.createHash('sha256').update(data).digest('hex');
const metadata=JSON.parse(fs.readFileSync(path.join(root,'package.json'),'utf8'));
if(metadata.version!=='7.5.22')throw new Error('Unexpected npm tar baseline');
const files={};
for(const [relative,digest] of Object.entries(original)){
 const file=path.join(root,relative);let text=fs.readFileSync(file,'utf8');
 if(hash(text)!==digest)throw new Error('Unexpected tar runtime bytes: '+relative);
 if(relative.endsWith('unpack.js')){
  const anchor='class UnpackSync extends Unpack {';
  if(text.split(anchor).length!==2)throw new Error('Unexpected class layout');
  text=text.replace(anchor,anchor+'\n    [UNPEND]() {}');
 }else{
  const symbols=[...text.matchAll(/([A-Za-z_$][\w$]*)=Symbol\("unpend"\)/g)];
  if(symbols.length!==1)throw new Error('Unexpected symbol layout');
  const pattern=/(class extends [A-Za-z_$][\w$]*\{sync=!0;)(\[[A-Za-z_$][\w$]*\]\([A-Za-z_$][\w$]*,[A-Za-z_$][\w$]*\)\{return super)/g;
  if([...text.matchAll(pattern)].length!==1)throw new Error('Unexpected bundled class layout');
  text=text.replace(pattern,(_,a,b)=>a+'['+symbols[0][1]+'](){}'+b);
 }
 fs.writeFileSync(file,text);files[file]=hash(text);
}
metadata.version='7.5.22+factory.1';const file=path.join(root,'package.json');
fs.writeFileSync(file,JSON.stringify(metadata,null,2)+'\n');files[file]=hash(fs.readFileSync(file));
fs.writeFileSync('/opt/factory-security/npm-tar-patch.json',JSON.stringify({advisory:'GHSA-25mm-r35j-6hgm',upstream_commit:'73b352e',files_sha256:files},null,2)+'\n');
