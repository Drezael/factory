/** Trusted quota adapter; stdout is a private, bounded pipe to limits.py. */
import {randomUUID} from 'node:crypto';
import {mkdtemp, rm, readFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {fileURLToPath} from 'node:url';
import {spawn} from 'node:child_process';

const CLI='2.1.332', SDK='0.3.332', CONTRACT=1, CLI_PATH='/usr/local/bin/claude';
const BUILTINS=new Set(['cc-plugin-agents-md','cc-plugin-telemetry','cc-plugin-privacy','cc-plugin-plugin-authoring']);
const own=(o,k)=>Object.hasOwn(o,k);
const record=o=>o!==null&&typeof o==='object'&&!Array.isArray(o);
const size=o=>Buffer.byteLength(JSON.stringify(o));
const failure=(reason,calls=null)=>({status:'unknown',reason,model_calls:calls,contract_version:CONTRACT,cli_version:CLI,sdk_version:SDK});
class Unsafe extends Error {constructor(reason='probe_contract_unsafe'){super(reason);this.reason=reason;}}

export function projectUsageReport(report) {
  if(!record(report)||size(report)>65536) throw new Unsafe('invalid_usage_report');
  if(report.rate_limits===null)return {rate_limits:null};
  const rates=report.rate_limits;
  if(!record(rates)||!own(rates,'limits'))throw new Unsafe('invalid_usage_report');
  const rows=rates.limits;
  if(rows!==null&&(!Array.isArray(rows)||rows.length>32))throw new Unsafe('invalid_usage_report');
  const limits=rows===null?null:rows.map(row=>{
    if(!record(row))throw new Unsafe('invalid_usage_report');
    const out={};
    for(const key of ['kind','group','percent','resets_at','severity','is_active']) {
      if(!own(row,key))throw new Unsafe('invalid_usage_report');
      out[key]=row[key];
    }
    if(own(row,'scope')) {
      if(row.scope===null)out.scope=null;
      else {
        if(!record(row.scope))throw new Unsafe('invalid_usage_report');
        out.scope={};
        for(const key of ['model','surface']) {
          const v=row.scope[key];
          if(v==null)out.scope[key]=null;
          else if(record(v)&&typeof v.display_name==='string')out.scope[key]={display_name:v.display_name};
          else throw new Unsafe('invalid_usage_report');
        }
      }
    }
    return out;
  });
  return {rate_limits:{limits,extra_usage:{is_enabled:typeof rates.extra_usage?.is_enabled==='boolean'?rates.extra_usage.is_enabled:null}}};
}

// An isolated empty session must have zero ledger counters. Capacities such as
// contextWindow are not usage counters; absent required accounting is unsafe.
function zeroUsage(usage,keys) {
  return record(usage)&&keys.every(k=>own(usage,k)&&usage[k]===0)
    && Object.entries(usage).every(([k,v])=> {
      if(record(v))return Object.values(v).every(x=>x===0||x===null);
      if(['service_tier','speed'].includes(k))return v==='standard'||v===null;
      if(k==='inference_geo')return v===''||v===null;
      if(typeof v==='number')return Number.isFinite(v)&&v===0;
      return v===null||Array.isArray(v)&&v.length===0;
    });
}
function emptyModels(models) {return record(models)&&Object.keys(models).length===0;}
function terminalSafe(e) {
  return e.subtype==='success'&&e.is_error===false&&e.num_turns===0&&e.total_cost_usd===0
    && zeroUsage(e.usage,['input_tokens','output_tokens','cache_read_input_tokens','cache_creation_input_tokens'])
    && emptyModels(e.modelUsage)&&Array.isArray(e.permission_denials)&&!e.permission_denials.length
    && e.local_command==='usage'
    && (e.queued_turn_count===undefined||e.queued_turn_count===0);
}
function reportSafe(report) {
  const s=report?.session;
  return record(s)&&s.total_cost_usd===0&&s.total_api_duration_ms===0
    &&s.total_lines_added===0&&s.total_lines_removed===0&&emptyModels(s.model_usage);
}
export function probeEnv(env) {
  const out={PATH:env.PATH||'/usr/local/bin:/usr/bin:/bin',HOME:'/auth',CLAUDE_CONFIG_DIR:'/auth/.claude',
    XDG_CACHE_HOME:'/tmp/.cache',DISABLE_AUTOUPDATER:'1'};
  for(const key of ['HTTPS_PROXY','HTTP_PROXY','NO_PROXY','https_proxy','http_proxy','no_proxy',
                    'SSL_CERT_FILE','SSL_CERT_DIR','NODE_EXTRA_CA_CERTS']) {
    if(typeof env[key]==='string'&&env[key].length<=4096)out[key]=env[key];
  }
  return out;
}
async function authCheck(env,signal) {
  return await new Promise(resolve=>{
    const p=spawn(CLI_PATH,['auth','status'],{env,signal,stdio:['ignore','pipe','pipe']});
    let bytes=0,out='',bad=false;
    p.stdout.on('data',b=>{bytes+=b.length;if(bytes>65536){bad=true;p.kill();}else out+=b.toString('utf8');});
    p.stderr.on('data',b=>{bytes+=b.length;if(bytes>65536){bad=true;p.kill();}});
    p.on('error',()=>resolve(false));
    p.on('close',code=>{try {const a=JSON.parse(out);resolve(!bad&&code===0&&a.loggedIn===true&&a.authMethod==='claude.ai');}catch{resolve(false);}});
  });
}

export async function readClaudeUsage({sdkQuery,timeoutMs=25000,env=process.env,checkAuth=authCheck}={}) {
  let release,q,dir,sent=false,closed=false,timer,events=0,bytes=0,session=null,report=null,terminal=null,rejected=false,planSupported=true;
  const controller=new AbortController();
  const gate=new Promise(r=>release=r);
  let stop;
  const timeout=new Promise((_,reject)=>{stop=reject;timer=setTimeout(()=>{
    release(false);controller.abort();close();reject(new Unsafe('probe_timeout'));
  },Math.max(1,Math.min(timeoutMs,35000)));});
  const close=()=>{try{q?.close();}catch{}};
  // All error paths race the same deadline, including auth and initialization.
  try {
    const work=(async()=>{
      const allowed=probeEnv(env);
      if(!await checkAuth(allowed,controller.signal))throw new Unsafe('auth_invalid');
      dir=await mkdtemp(join(tmpdir(),'factory-claude-usage-'));
      const id=randomUUID();
      async function* input(){if(await gate&&!controller.signal.aborted&&!closed){sent=true;yield {type:'user',session_id:id,
        parent_tool_use_id:null,message:{role:'user',content:'/usage'}};}}
      q=sdkQuery({prompt:input(),options:{cwd:dir,sessionId:id,pathToClaudeCodeExecutable:CLI_PATH,env:allowed,
        abortController:controller,settingSources:[],strictMcpConfig:true,mcpServers:{},plugins:[],
        tools:[],allowedTools:[],disallowedTools:['*'],permissionMode:'dontAsk',allowDangerouslySkipPermissions:false,
        persistSession:false,maxTurns:1,promptSuggestions:false,verbatimPrompts:false,
        extraArgs:{'safe-mode':null,'no-chrome':null},stderr:b=>{bytes+=Buffer.byteLength(b);if(bytes>262144){release(false);controller.abort();close();stop(new Unsafe());}}}});
      const consume=(async()=>{
        for await(const e of q) {
          bytes+=size(e);events++;
          if(size(e)>65536||bytes>262144||events>128||!record(e))throw new Unsafe();
          if(terminal)throw new Unsafe();
          if(['assistant','result'].includes(e.type)&&e.session_id!==id)throw new Unsafe();
          if(e.type==='result'&&e.parent_tool_use_id!=null)throw new Unsafe();
          if(e.session_id!==undefined) {
            if(typeof e.session_id!=='string'||e.session_id!==id||session!==null&&session!==e.session_id)throw new Unsafe();
            session=e.session_id;
          }
          if(e.type==='system'&&e.subtype==='init') {
            if(e.claude_code_version!==CLI||!Array.isArray(e.tools)||e.tools.length
              ||!Array.isArray(e.mcp_servers)||e.mcp_servers.length||!Array.isArray(e.plugins)
              ||e.plugins.some(p=>!BUILTINS.has(p.name)||p.path!=='builtin'||p.source!==p.name+'@builtin')
              ||e.apiKeySource!=='none'||e.permissionMode!=='dontAsk')throw new Unsafe();
          } else if(e.type==='system'&&e.subtype==='commands_changed') {
            if(!e.commands?.some(c=>c.name==='usage'&&c.builtin===true))throw new Unsafe();
          } else if(e.type==='system'&&e.subtype==='ui_invalidate') {
            // CLI 2.1.332 emits this render notification for logged-in accounts,
            // including before initialization. It is never quota or admission evidence.
            if(e.event!=='ui.render'||e.session_id!==id
              ||typeof e.uuid!=='string'||!/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i.test(e.uuid)
              ||Object.keys(e).some(k=>!['type','subtype','event','session_id','uuid'].includes(k)))throw new Unsafe();
          } else if(e.type==='system'&&e.subtype==='status') {
            // Bounded local lifecycle notifications contain no quota evidence.
          } else if(e.type==='assistant') {
            if(!sent||e.parent_tool_use_id!==null||!own(e,'usage_report')||report!==null
              ||!reportSafe(e.usage_report)||!Array.isArray(e.message?.content)
              ||e.message.content.some(c=>c.type!=='text')
              ||e.message.usage!==undefined&&!zeroUsage(e.message.usage,['input_tokens','output_tokens']))throw new Unsafe();
            report=projectUsageReport(e.usage_report);
          } else if(e.type==='rate_limit_event') {
            if(!sent)throw new Unsafe();
            rejected ||= e.rate_limit_info?.status==='rejected'||e.rate_limit_info?.errorCode==='credits_required';
          } else if(e.type==='result') {
            if(!sent||!terminalSafe(e))throw new Unsafe();terminal=e;
          } else if(e.type==='user'&&sent&&e.parent_tool_use_id===null&&e.message?.content==='/usage') {
            // A literal echo is not a second user turn.
          } else throw new Unsafe();
        }
      })();
      // Attach rejection immediately so an early stream error cannot be lost
      // while waiting on initialization (and cannot unlock input).
      const streamError=consume.then(()=>{if(!closed&&!sent)throw new Unsafe();return new Promise(()=>{});});
      const [init,commands]=await Promise.race([Promise.all([q.initializationResult(),q.supportedCommands()]),streamError]);
      if(init.claude_code_version!==CLI||!Array.isArray(commands)||!commands.some(c=>c.name==='usage'&&c.builtin===true))
        throw new Unsafe('unsupported_cli_contract');
      if(init.account?.apiProvider&&init.account.apiProvider!=='firstParty')throw new Unsafe('auth_invalid');
      const plan=init.account?.subscriptionType;
      planSupported=plan==null||plan==='pro'||plan==='max';
      release(true);
      await consume;
      if(!terminal||!session)throw new Unsafe();
      if(!report&&!rejected)throw new Unsafe('no_usage_report');
      return {status:rejected?'exhausted':'ok',...(rejected?{reason:'provider_rejected'}:{usage_report:report}),
        contract_version:CONTRACT,cli_version:CLI,sdk_version:SDK,model_calls:0,plan_supported:planSupported};
    })();
    return await Promise.race([work,timeout]);
  } catch(e) {return failure(e instanceof Unsafe?e.reason:'provider_unavailable',sent?null:0);}
  finally {
    closed=true;release(false);clearTimeout(timer);controller.abort();close();
    if(dir)await rm(dir,{recursive:true,force:true}).catch(()=>{});
  }
}

if(process.argv[1]&&fileURLToPath(import.meta.url)===process.argv[1]) {
  process.umask(0o077);
  try {
    const pkg=JSON.parse(await readFile(new URL('node_modules/@anthropic-ai/claude-agent-sdk/package.json',import.meta.url),'utf8'));
    if(pkg.version!==SDK)throw new Unsafe('unsupported_cli_contract');
    const {query}=await import('@anthropic-ai/claude-agent-sdk');
    const result=await readClaudeUsage({sdkQuery:query,timeoutMs:Number(process.env.FACTORY_LIMIT_CHECK_TIMEOUT_SEC||25)*1000});
    process.stdout.write(JSON.stringify(result)+'\n');
  }catch {process.stdout.write(JSON.stringify(failure('unsupported_cli_contract',0))+'\n');}
}
