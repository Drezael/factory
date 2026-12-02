// Actual bundled and modular CJS/ESM paths, synthetic archives, no network.
const assert=require('node:assert/strict'),fs=require('node:fs'),os=require('node:os'),path=require('node:path');
const {pathToFileURL}=require('node:url');
const root=process.env.FACTORY_TAR_ROOT||'/usr/local/lib/node_modules/npm/node_modules/tar';
(async()=>{
const modules=[require(root),require(root+'/dist/commonjs/index.js'),
 await import(pathToFileURL(root+'/dist/esm/index.min.js')),await import(pathToFileURL(root+'/dist/esm/index.js'))];
let cases=0;
for(const tar of modules){
 for(const damaged of [false,true]){
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),'factory-tar-'));
  try{
   const header=Buffer.alloc(512);new tar.Header({path:damaged?'bad-link':'ok.txt',type:damaged?'Link':'File',linkpath:damaged?'missing-target':'',size:damaged?0:3,mode:0o644}).encode(header);
   const body=damaged?Buffer.alloc(0):Buffer.concat([Buffer.from('ok\n'),Buffer.alloc(509)]);
   const archive=Buffer.concat([header,body,Buffer.alloc(1024)]);
   const stream=tar.x({sync:true,cwd:dir});let finished=false,warnings=0;
   stream.on('finish',()=>finished=true);stream.on('end',()=>finished=true);stream.on('warn',()=>warnings++);
   stream.end(archive);await new Promise(r=>setTimeout(r,25));
   assert(finished,`sync extraction never completed (damaged=${damaged})`);
   if(damaged){assert(warnings>0);assert(!fs.existsSync(path.join(dir,'bad-link')));}
   else assert.equal(fs.readFileSync(path.join(dir,'ok.txt'),'utf8'),'ok\n');
   // File-based async extraction is the npm pacote install path.
   const file=path.join(dir,'archive.tar');fs.writeFileSync(file,archive);
   await tar.x({cwd:dir,file,onwarn:()=>{}});cases++;
  }finally{fs.rmSync(dir,{recursive:true,force:true});}
 }
}
console.log(JSON.stringify({passed:true,entry_points:modules.length,cases,regular_and_damaged:true}));
})().catch(e=>{console.error(e.message);process.exitCode=1;});
