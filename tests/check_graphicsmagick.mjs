// Offline function check in the release image; enable experimental coders
// only for this synthetic SVG fixture (MAGICK_CODER_STABILITY=UNSTABLE).
import {spawnSync} from 'node:child_process';
import fs from 'node:fs';
import assert from 'node:assert/strict';
const svg='<svg xmlns="http://www.w3.org/2000/svg" width="4" height="4"><rect width="4" height="4" fill="red"/></svg>';
fs.writeFileSync('/tmp/canary.svg',svg);
const result=spawnSync('gm',['convert','/tmp/canary.svg','png:-'],{input:svg,timeout:10000,maxBuffer:32768});
assert.equal(result.status,0,result.stderr.toString());
assert.equal(result.stdout.subarray(0,8).toString('hex'),'89504e470d0a1a0a');
const check=spawnSync('gm',['identify','png:-'],{input:result.stdout,timeout:10000,maxBuffer:32768});
assert.equal(check.status,0,check.stderr.toString());assert.match(check.stdout.toString(),/4x4/);
console.log('GraphicsMagick 1.3.49: safe SVG decode, PNG encode and identify passed.');
