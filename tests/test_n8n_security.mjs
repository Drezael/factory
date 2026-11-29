// Execute against the built n8n image; checks the published Zod 4 map fix.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {createRequire} from 'node:module';
import {pathToFileURL} from 'node:url';
const pnpm='/usr/local/lib/node_modules/n8n/node_modules/.pnpm';
let checked=0;
for (const entry of fs.readdirSync(pnpm).filter(p=>p.startsWith('zod@3.25.76'))) {
  const root=path.join(pnpm,entry,'node_modules/zod');
  const require=createRequire(path.join(root,'package.json'));
  for (const z of [require('./v4/index.cjs'),await import(pathToFileURL(path.join(root,'v4/index.js')))]) {
    let parsed=0;
    const element=z.preprocess(value=>{parsed++;return value},z.string());
    for (const async of [false,true]) {
      parsed=0;
      const schema=z.map(element,element).max(1);
      const value=new Map([['a','b'],['c','d']]);
      const result=async ? await schema.safeParseAsync(value) : schema.safeParse(value);
      assert.equal(result.success,false);
      assert.equal(result.error.issues.length,1);
      assert.equal(parsed,0,'Oversized map must fail before entry work');
    }
    assert.deepEqual(z.map(z.string(),z.string().transform(v=>v.toUpperCase())).max(2).parse(new Map([['a','b']])),new Map([['a','B']]));
    checked++;
  }
}
assert.ok(checked>=2);
console.log('Zod 4 map size gates: CommonJS, ESM, sync/async and valid transformations passed.');
