// Container-only offline integration: actual SDK, synthetic CLI and model trap.
import {query} from '@anthropic-ai/claude-agent-sdk';
import {readClaudeUsage} from '/opt/factory-deps/claude-limits.mjs';
import http from 'node:http';import assert from 'node:assert/strict';
let requests=0;
const server=http.createServer((req,res)=>{requests++;res.writeHead(500);res.end();});
await new Promise(r=>server.listen(0,'127.0.0.1',r));
try {
 const data=await readClaudeUsage({timeoutMs:5000,env:{PATH:process.env.PATH},checkAuth:async()=>true,
   sdkQuery:args=>query({...args,options:{...args.options,
     pathToClaudeCodeExecutable:'/tests/fixtures/claude-usage/fake-claude.py',
     env:{...args.options.env,FACTORY_TEST_MODEL_TRAP:'http://127.0.0.1:'+server.address().port}}})});
 assert.equal(data.status,'ok',JSON.stringify(data));assert.equal(data.model_calls,0);assert.equal(requests,0);
 assert(!JSON.stringify(data).includes('SYNTHETIC_PRIVATE_ID'));
 assert.equal(data.usage_report.rate_limits.limits.length,3);
 console.log(JSON.stringify({actual_sdk:'0.3.332',synthetic_protocol:true,model_requests:requests,model_calls:data.model_calls,pii_removed:true}));
}finally{server.close();}
