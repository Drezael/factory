import test from 'node:test';import assert from 'node:assert/strict';import fs from 'node:fs';
import {readClaudeUsage,projectUsageReport,probeEnv} from '../worker/claude-limits.mjs';
const report=JSON.parse(fs.readFileSync(new URL('./fixtures/claude-usage/usage-valid.json',import.meta.url)));
const ledger={input_tokens:0,output_tokens:0,cache_read_input_tokens:0,cache_creation_input_tokens:0,
  service_tier:'standard',speed:'standard',inference_geo:'',fallback_credit:null,iterations:[],server_tool_use:{web_search_requests:0}};
function fixture({version='2.1.332',commands=[{name:'usage',builtin:true}],events,initHang=false,streamFail=false,account,preamble=[]}={}) {
  const state={inputs:[],closed:0,options:null};
  state.query=({prompt,options})=>{
    state.options=options;const id=options.sessionId;
    return {initializationResult:()=>initHang?new Promise(()=>{}):Promise.resolve({claude_code_version:version,account}),
      supportedCommands:async()=>commands,close:()=>state.closed++,
      async *[Symbol.asyncIterator](){
        if(streamFail)throw Error('SYNTHETIC_PRIVATE_ID');
        for(const entry of preamble)yield typeof entry==='function'?entry(id):entry;
        for await(const input of prompt){
          state.inputs.push(input);assert.equal(input.message.content,'/usage');assert.equal(input.parent_tool_use_id,null);
          yield {type:'system',subtype:'init',session_id:id,claude_code_version:'2.1.332',tools:[],mcp_servers:[],plugins:[],apiKeySource:'none',permissionMode:'dontAsk'};
          const normal=[{type:'assistant',session_id:id,parent_tool_use_id:null,message:{content:[{type:'text',text:'SYNTHETIC_PRIVATE_ID'}]},usage_report:structuredClone(report)},
            {type:'result',session_id:id,subtype:'success',is_error:false,num_turns:0,total_cost_usd:0,usage:structuredClone(ledger),modelUsage:{},permission_denials:[],local_command:'usage'}];
          for(const e of events?events(normal):normal)yield e;
        }
      }};
  };return state;
}
const run=(f,extra={})=>readClaudeUsage({sdkQuery:f.query,timeoutMs:100,env:{PATH:process.env.PATH},checkAuth:async()=>true,...extra});
test('handshake gates exactly one native command; projection drops PII and spend',async()=>{
 const f=fixture();const out=await run(f);assert.equal(out.status,'ok');assert.equal(out.model_calls,0);
 assert.equal(f.inputs.length,1);assert(f.closed);assert.equal(f.options.pathToClaudeCodeExecutable,'/usr/local/bin/claude');
 assert.deepEqual(f.options.settingSources,[]);assert.deepEqual(f.options.tools,[]);assert.equal(f.options.permissionMode,'dontAsk');
 assert(!JSON.stringify(out).includes('SYNTHETIC_PRIVATE_ID'));assert(!JSON.stringify(out).includes('used_credits'));
 assert.deepEqual(out.usage_report.rate_limits.limits,report.rate_limits.limits);
});
test('no input for failed auth, wrong version, nonnative command, early stream failure and init timeout',async()=>{
 for(const opts of [{version:'2.1.333'},{commands:[{name:'usage'}]},{commands:[]},{commands:[{name:'usage',builtin:false}]},{streamFail:true},{initHang:true}]){
  const f=fixture(opts);const out=await run(f);assert.equal(out.status,'unknown');assert.equal(f.inputs.length,0);assert.equal(out.model_calls,0);assert(f.closed);
 }
 const f=fixture();assert.equal((await run(f,{checkAuth:async()=>false})).reason,'auth_invalid');assert.equal(f.inputs.length,0);
});
test('invalid event streams cannot publish a positive report or claim zero inference',async()=>{
 const variants=[n=>[{...n[0],session_id:undefined},n[1]],n=>[n[0],{...n[1],session_id:undefined}],n=>[...n,n[0]],n=>[n[0]],n=>[{...n[0],session_id:'wrong'},n[1]],
  n=>[n[0],{...n[1],subtype:'error_during_execution'}],n=>[n[0],{...n[1],total_cost_usd:0.01}],
  n=>[n[0],{...n[1],num_turns:1}],n=>[n[0],{...n[1],modelUsage:{anything:{inputTokens:1}}}],
  n=>[n[0],{...n[1],usage:{...ledger,input_tokens:1}}],
  n=>[{...n[0],message:{content:[{type:'tool_use'}]}},n[1]],
  n=>[n[0],{type:'system',subtype:'commands_changed',commands:[]},n[1]],
  n=>[{...n[0],parent_tool_use_id:'tool'},n[1]],
  n=>[{...n[0],usage_report:{...report,session:{...report.session,total_api_duration_ms:1}}},n[1]],
  n=>[n[0],{...n[1],local_command:'not_usage'}],
  n=>[{type:'tool_progress',session_id:n[0].session_id},...n],
  n=>[{...n[0],usage_report:undefined},n[1]],
  n=>(function*(){yield n[0];throw Error('SYNTHETIC_PRIVATE_ID');})()];
 for(const events of variants){const f=fixture({events});const out=await run(f);assert.equal(out.status,'unknown');assert.equal(out.model_calls,null);assert(!JSON.stringify(out).includes('SYNTHETIC_PRIVATE_ID'));}
});
test('native builtin plugins are bounded identities; arbitrary plugins/tools are unsafe',async()=>{
 const f=fixture({events:n=>[{type:'system',subtype:'init',session_id:n[0].session_id,claude_code_version:'2.1.332',tools:['Bash'],mcp_servers:[],plugins:[],apiKeySource:'none',permissionMode:'dontAsk'},...n]});
 assert.equal((await run(f)).status,'unknown');
});
test('oversized and malformed usage report fail closed; unknown additive fields discarded',()=>{
 assert.throws(()=>projectUsageReport({...report,rate_limits:{limits:Array(33).fill({})}}));
 assert.throws(()=>projectUsageReport({...report,note:'x'.repeat(65536)}));
 assert.throws(()=>projectUsageReport({...report,rate_limits:{limits:'bad'}}));
 const projected=projectUsageReport(report);assert.equal(projected.rate_limits.limits[0].is_active,false);
});
test('environment cannot inherit model keys, hooks, config paths or provider URL',()=>{
 const e=probeEnv({PATH:'/bin',ANTHROPIC_API_KEY:'SECRET',CLAUDE_CODE_OAUTH_TOKEN:'SECRET',ANTHROPIC_BASE_URL:'https://bad',NODE_OPTIONS:'bad',HOME:'/project',HTTPS_PROXY:'https://approved'});
 assert.equal(e.HOME,'/auth');assert.equal(e.HTTPS_PROXY,'https://approved');assert(!JSON.stringify(e).includes('SECRET'));assert(!Object.hasOwn(e,'NODE_OPTIONS'));
});
test('known unsupported plan remains flagged instead of assuming Pro/Max',async()=>{
 const f=fixture({account:{apiProvider:'firstParty',subscriptionType:'ultra'}});const out=await run(f);assert.equal(out.status,'ok');assert.equal(out.plan_supported,false);
});
test('n8n keeps Codex reset and renders every scoped Claude row without summing',()=>{
 const wf=JSON.parse(fs.readFileSync(new URL('../n8n-workflows/10-factory-ki-limit-monitor.json',import.meta.url)));
 const render=new Function('$input',wf.nodes.find(n=>n.type==='n8n-nodes-base.code').parameters.jsCode);
 const out=render({first:()=>({json:{profiles:[{provider:'claude',profile:'a',status:'unknown',fresh:false,details:{buckets:{claude:{windows:[{window:'five_hour',used_percent:94.999,remaining_percent:5.001,resets_at:null},{window:'weekly_scoped',scope:{model:'Fable'},resets_at:2999999999}]}}}},{provider:'codex',profile:'a',details:{buckets:{codex:{windows:[{window:'primary',resets_at:2999999999}]}}}}]}})});
 assert.equal(out[0].json.windows[0].used_percent,95);assert.equal(out[0].json.limits.claude.windows[0].used_percent,94.999);
 assert.equal(out[0].json.windows.length,2);assert.equal(out[0].json.reset_at,null);assert.equal(out[0].json.next_reset_at,2999999999);assert.equal(out[1].json.reset_at,2999999999);
 assert.equal(wf.nodes.find(n=>n.type==='n8n-nodes-base.scheduleTrigger').parameters.rule.interval[0].minutesInterval,1);
});

test('structured provider rejection blocks without inventing percentages or reset',async()=>{
 const f=fixture({events:n=>[{type:'rate_limit_event',session_id:n[0].session_id,rate_limit_info:{status:'rejected',errorCode:'credits_required'}},n[1]]});
 const out=await run(f);assert.equal(out.status,'exhausted');assert.equal(out.reason,'provider_rejected');assert(!Object.hasOwn(out,'usage_report'));
});


test('account initialization UI invalidation is bounded metadata, never quota evidence',async()=>{
 const ui=id=>({type:'system',subtype:'ui_invalidate',event:'ui.render',session_id:id,uuid:'11111111-2222-4333-8444-555555555555'});
 const f=fixture({preamble:[ui]});const out=await run(f);
 assert.equal(out.status,'ok');assert.equal(out.model_calls,0);assert.equal(f.inputs.length,1);
 for(const prefix of [id=>({...ui(id),session_id:'wrong'}),id=>({...ui(id),uuid:[]}),id=>({...ui(id),event:'other'}),
                      id=>({...ui(id),session_id:undefined}),id=>({...ui(id),uuid:undefined}),
                      id=>({...ui(id),message:{content:[{type:'tool_use'}]}}),
                      id=>({...ui(id),usage_report:report}),id=>({...ui(id),subtype:'unknown_notice'})]){
  const unsafe=fixture({preamble:[prefix]});const result=await run(unsafe);
  assert.equal(result.status,'unknown');assert.equal(unsafe.inputs.length,0);assert.equal(result.model_calls,0);
 }
 const noReport=fixture({preamble:[ui],events:n=>[n[1]]});
 assert.equal((await run(noReport)).reason,'no_usage_report');
 const afterTerminal=fixture({events:n=>[...n,ui(n[0].session_id)]});
 assert.equal((await run(afterTerminal)).status,'unknown');
});
