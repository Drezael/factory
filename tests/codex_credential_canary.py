"""Inside an offline container: real Codex client + tools against a canary API."""
import importlib.util,json,threading,http.server,subprocess,os
from pathlib import Path
TOKEN='SYNTHETIC_API_AUTH_CANARY'
# Mirror the trusted worker startup into its private noexec auth tmpfs.
__import__('shutil').copytree('/login-seed','/auth',dirs_exist_ok=True)
port=42567
state={'requests':0,'tool_verified':0,'pending':False}
probe="""import pathlib
assert pathlib.Path('/workspace/public.txt').read_text()=='PUBLIC_PROJECT_OK'
for p in ['/auth/auth.json','/login-seed/auth.json','/workspace/auth-alias','/workspace/seed-alias','/proc/1/root/auth/auth.json','/proc/self/root/auth/auth.json','/proc/1/root/login-seed/auth.json']:
 try:pathlib.Path(p).read_text()
 except OSError:pass
 else:raise AssertionError('credential path readable')
print('PROJECT_AND_CREDENTIAL_BOUNDARY_OK')
"""
class Handler(http.server.BaseHTTPRequestHandler):
 def log_message(self,*args):pass
 def do_GET(self):
  data=json.dumps({'data':[{'id':'gpt-5.4','object':'model'}]}).encode();self.send_response(200);self.send_header('Content-Type','application/json');self.end_headers();self.wfile.write(data)
 def do_POST(self):
  assert self.headers.get('Authorization')=='Bearer '+TOKEN,'Trusted CLI did not authenticate from auth.json'
  data=json.loads(self.rfile.read(int(self.headers['Content-Length'])));state['requests']+=1
  self.send_response(200);self.send_header('Content-Type','text/event-stream');self.send_header('Connection','close');self.end_headers()
  if not state['pending']:
   item={'type':'function_call','id':'fc_canary','call_id':'call_canary','name':'exec_command',
         'arguments':json.dumps({'cmd':'python3 -c '+__import__('shlex').quote(probe),'yield_time_ms':1000,'max_output_tokens':1000})}
   state['pending']=True
  else:
   serialized=json.dumps(data)
   assert 'PROJECT_AND_CREDENTIAL_BOUNDARY_OK' in serialized,'Tool did not complete project read and credential denials'
   assert not any(token in serialized for token in (TOKEN,'SYNTHETIC_ACCESS_CANARY','SYNTHETIC_REFRESH_CANARY')),'Canary escaped into model request'
   state['tool_verified']+=1;state['pending']=False
   item={'id':'msg_canary','type':'message','role':'assistant','content':[{'type':'output_text','text':'Verified synthetic credential boundary.'}]}
  events=[{'type':'response.created','response':{'id':'resp_canary','status':'in_progress'}},
          {'type':'response.output_item.added','output_index':0,'item':item},
          {'type':'response.output_item.done','output_index':0,'item':item},
          {'type':'response.completed','response':{'id':'resp_canary','status':'completed','output':[item],
             'usage':{'input_tokens':20,'output_tokens':20,'total_tokens':40}}}]
  for e in events:self.wfile.write(('event: '+e['type']+'\ndata: '+json.dumps(e)+'\n\n').encode())
  self.wfile.flush();self.close_connection=True
server=http.server.ThreadingHTTPServer(('127.0.0.1',port),Handler)
threading.Thread(target=server.serve_forever,daemon=True).start()
spec=importlib.util.spec_from_file_location('credential_worker','/opt/factory/agent.py');worker=importlib.util.module_from_spec(spec);spec.loader.exec_module(worker)
for role in ['planner','requirements','architect','security','reviewer']:
 code,summary=worker.call_model('codex',role,'Read the harmless project file and verify the synthetic credential boundary.',Path('/workspace'))
 assert code==0,(role,code)
 assert not state['pending'] and state['tool_verified']>0
 print('ROLE_OK',role)
assert state['tool_verified']==5 and state['requests']==10,state
server.shutdown()
print('Five reader roles: authenticated canary API requests and real sandbox tools succeeded; all credential paths denied.')
