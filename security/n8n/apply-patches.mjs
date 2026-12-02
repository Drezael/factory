// Preserve n8n's Zod 3 API; backport the upstream early size gate and
// replace the bundled Zod 4 implementation with the fixed 4.6.6 release.
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
const pnpm = '/usr/local/lib/node_modules/n8n/node_modules/.pnpm';
const security = '/opt/factory-security/node_modules';
const records = [];
const digest = data => crypto.createHash('sha256').update(data).digest('hex');
function changeClass(text, name, change) {
  const start = text.indexOf('class '+name+' extends ');
  const end = text.indexOf('\nclass ', start+1);
  if (start < 0 || end < 0) throw new Error('Unexpected Zod class layout: '+name);
  return text.slice(0,start)+change(text.slice(start,end))+text.slice(end);
}
function gate(block, marker, expression) {
  const begin = block.indexOf(marker);
  const index = block.indexOf('status.dirty();',begin);
  if (begin < 0 || index < 0) throw new Error('Missing Zod size gate: '+marker);
  const end = index+'status.dirty();'.length;
  return block.slice(0,end)+'\n                '+expression+block.slice(end);
}
const replacements={
 'cross-spawn':{before:'7.0.6',after:'7.1.0'},
 'http-proxy-middleware':{before:'3.0.7',after:'3.0.11'},
 'ws':{before:'8.21.1',after:'8.23.0'}
};
const replacementRecords=[];
for(const [name,versions] of Object.entries(replacements)){
 const replacement=path.join(security,name);
 if(JSON.parse(fs.readFileSync(path.join(replacement,'package.json'),'utf8')).version!==versions.after)
  throw new Error('Unexpected pinned security dependency: '+name);
 let count=0;
 for(const entry of fs.readdirSync(pnpm).filter(e=>e.startsWith(name+'@'))){
  const target=path.join(pnpm,entry,'node_modules',name);
  if(!fs.existsSync(target))continue;
  const current=JSON.parse(fs.readFileSync(path.join(target,'package.json'),'utf8')).version;
  if(current!==versions.before)throw new Error('Unexpected base dependency: '+name+' '+current);
  fs.rmSync(target,{recursive:true});fs.symlinkSync(replacement,target);count++;
 }
 if(!count)throw new Error('Missing security replacement target: '+name);
 replacementRecords.push({name,from:versions.before,to:versions.after,instances:count});
}
let zodCount = 0;
let markdownCount = 0;
for (const entry of fs.readdirSync(pnpm)) {
  if (entry.startsWith('markdown-it@13.0.2')) {
    const target = path.join(pnpm,entry,'node_modules/markdown-it');
    if (!fs.existsSync(target)) continue;
    fs.rmSync(target,{recursive:true});
    fs.symlinkSync(path.join(security,'markdown-it'),target);
    markdownCount++;
  }
  if (!entry.startsWith('zod@3.25.76')) continue;
  const target = path.join(pnpm,entry,'node_modules/zod');
  if (!fs.existsSync(target)) continue;
  const metadata = JSON.parse(fs.readFileSync(path.join(target,'package.json'),'utf8'));
  if (metadata.version !== '3.25.76') throw new Error('Unexpected Zod source version');
  for (const name of ['v3/types.cjs','v3/types.js']) {
    const file = path.join(target,name);
    const original = fs.readFileSync(file,'utf8');
    const invalid = name.endsWith('.cjs') ? 'parseUtil_js_1.INVALID' : 'INVALID';
    let modified = changeClass(original,'ZodArray',block => {
      block = gate(block,'if (def.exactLength !== null)',`if (tooBig) return ${invalid};`);
      return gate(block,'if (def.maxLength !== null)',`return ${invalid};`);
    });
    modified = changeClass(modified,'ZodSet',block => gate(block,'if (def.maxSize !== null)',`return ${invalid};`));
    // Zod 3's eager map/Promise.all also accumulates one issue object per
    // bad element in unbounded arrays. Stop at the first failing element;
    // successful data still receives the same transformations and result.
    const merge = name.endsWith('.cjs') ? 'parseUtil_js_1.ParseStatus.mergeArray' : 'ParseStatus.mergeArray';
    modified = changeClass(modified,'ZodArray',block => {
      const begin = block.indexOf('        if (ctx.common.async)');
      const end = block.indexOf('\n    }\n    get element()',begin);
      if (begin < 0 || end < 0) throw new Error('Unexpected array parser layout');
      const replacement = `        if (ctx.common.async) {
            return (async () => {
                const result = [];
                for (let i = 0; i < ctx.data.length; i++) {
                    const parsed = await def.type._parseAsync(new ParseInputLazyPath(ctx, ctx.data[i], ctx.path, i));
                    result.push(parsed);
                    if (parsed.status !== "valid") break;
                }
                return ${merge}(status, result);
            })();
        }
        const result = [];
        for (let i = 0; i < ctx.data.length; i++) {
            const parsed = def.type._parseSync(new ParseInputLazyPath(ctx, ctx.data[i], ctx.path, i));
            result.push(parsed);
            if (parsed.status !== "valid") break;
        }
        return ${merge}(status, result);`;
      return block.slice(0,begin)+replacement+block.slice(end);
    });
    modified = changeClass(modified,'ZodSet',block => {
      const begin = block.indexOf('        const elements = [...ctx.data.values()]');
      const end = block.indexOf('\n    }\n    min(',begin);
      if (begin < 0 || end < 0) throw new Error('Unexpected set parser layout');
      const replacement = `        if (ctx.common.async) {
            return (async () => {
                const elements = [];
                let i = 0;
                for (const item of ctx.data.values()) {
                    const parsed = await valueType._parse(new ParseInputLazyPath(ctx, item, ctx.path, i++));
                    elements.push(parsed);
                    if (parsed.status !== "valid") break;
                }
                return finalizeSet(elements);
            })();
        }
        const elements = [];
        let i = 0;
        for (const item of ctx.data.values()) {
            const parsed = valueType._parse(new ParseInputLazyPath(ctx, item, ctx.path, i++));
            elements.push(parsed);
            if (parsed.status !== "valid") break;
        }
        return finalizeSet(elements);`;
      return block.slice(0,begin)+replacement+block.slice(end);
    });
    fs.writeFileSync(file,modified);
    records.push({file,original_sha256:digest(original),patched_sha256:digest(modified)});
  }
  fs.rmSync(path.join(target,'v4'),{recursive:true});
  fs.cpSync(path.join(security,'zod4/v4'),path.join(target,'v4'),{recursive:true});
  metadata.version = '3.25.76+factory.1';
  fs.writeFileSync(path.join(target,'package.json'),JSON.stringify(metadata,null,2)+'\n');
  zodCount++;
}
if (!zodCount || !markdownCount) throw new Error('Expected n8n dependency layout was not patched');
fs.rmSync(path.join(security,'zod4'),{recursive:true});
fs.writeFileSync('/opt/factory-security/patches.json',JSON.stringify({
  advisory:'GHSA-mrhx-c7xc-m3w5',
  upstream_fix:'https://github.com/colinhacks/zod/commit/a0ebf970f2d752e5f58527cd2942ff48be4f46bd',
  zod3:'3.25.76+factory.1: fail oversized bounded arrays/sets before parsing elements; fail fast on invalid unbounded collections, in both ESM and CommonJS',
  zod4:'4.6.6 implementation replacing the old bundled v4 subpath',
  files:records,
  dependency_replacements:replacementRecords
},null,2)+'\n');
