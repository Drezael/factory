import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {createRequire} from 'node:module';
import {pathToFileURL} from 'node:url';
const pnpm='/usr/local/lib/node_modules/n8n/node_modules/.pnpm';
let checked=0;
async function verify(z, failFast=false) {
  let parsed=0;
  const element=z.preprocess(value=>{parsed++;return value},z.string());
  const oversized=Array(5000).fill(17);
  for (const schema of [z.array(element).max(1),z.array(element).length(1)]) {
    parsed=0;
    const result=schema.safeParse(oversized);
    assert.equal(result.success,false);
    assert.equal(result.error.issues.length,1);
    assert.equal(result.error.issues[0].code,'too_big');
    assert.equal(parsed,0,'Oversized array must fail before element work');
    parsed=0;
    const asyncResult=await schema.safeParseAsync(oversized);
    assert.equal(asyncResult.success,false);
    assert.equal(asyncResult.error.issues.length,1);
    assert.equal(parsed,0,'Async oversized array must fail before element work');
  }
  parsed=0;
  const setResult=z.set(element).max(1).safeParse(new Set(['a','b','c']));
  assert.equal(setResult.success,false);
  assert.equal(setResult.error.issues.length,1);
  assert.equal(parsed,0,'Oversized set must fail before element work');
  assert.deepEqual(z.array(z.string().transform(v=>v.toUpperCase())).max(2).parse(['a','b']),['A','B']);
  assert.equal(z.array(z.string()).length(2).safeParse(['a']).success,false);
  assert.equal(z.object({name:z.string(),count:z.number()}).parse({name:'test',count:1}).count,1);
  if (failFast) {
    parsed=0;
    const invalid=z.array(element).safeParse(oversized);
    assert.equal(invalid.success,false);
    assert.equal(invalid.error.issues.length,1);
    assert.equal(parsed,1);
    parsed=0;
    const invalidAsync=await z.array(element).safeParseAsync(oversized);
    assert.equal(invalidAsync.success,false);
    assert.equal(invalidAsync.error.issues.length,1);
    assert.equal(parsed,1);
  }
  checked++;
}
for (const entry of fs.readdirSync(pnpm).filter(p=>p.startsWith('zod@3.25.76'))) {
  const root=path.join(pnpm,entry,'node_modules/zod');
  const req=createRequire(path.join(root,'package.json'));
  await verify(req('./v3/index.cjs'),true);
  await verify(await import(pathToFileURL(path.join(root,'v3/index.js'))),true);
  await verify(req('./v4/index.cjs'));
  await verify(await import(pathToFileURL(path.join(root,'v4/index.js'))));
}
assert.ok(checked>=4);
console.log('Zod bounded arrays/sets: CommonJS, ESM, v3 and v4, sync and async passed; valid transforms preserved.');
