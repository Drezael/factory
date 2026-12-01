#!/usr/local/bin/python3
"""Synthetic stdin protocol peer for the actual SDK; never a provider client."""
import json,os,sys,urllib.request
from pathlib import Path

def emit(value):print(json.dumps(value),flush=True)
for line in sys.stdin:
    value=json.loads(line)
    if value.get('type')=='control_request':
        request=value['request']
        if request.get('subtype')=='initialize':
            # Logged-in CLI 2.1.332 emits render metadata before its init reply.
            sid=next((arg.split('=',1)[1] for arg in sys.argv if arg.startswith('--session-id=')),None)
            if sid is None:sid=sys.argv[sys.argv.index('--session-id')+1]
            emit({'type':'system','subtype':'ui_invalidate','event':'ui.render',
                  'uuid':'11111111-2222-4333-8444-555555555555','session_id':sid})
            emit({'type':'control_response','response':{'subtype':'success','request_id':value['request_id'],
                'response':{'commands':[{'name':'usage','builtin':True,'description':'Synthetic native usage','argumentHint':''}],
                    'models':[],'agents':[],'account':{'subscriptionType':'pro','apiProvider':'firstParty'},
                    'claude_code_version':'2.1.332','output_style':'default','available_output_styles':['default']}}})
    elif value.get('type')=='user':
        if value['message']['content']!='/usage':
            urllib.request.urlopen(os.environ['FACTORY_TEST_MODEL_TRAP']+'/v1/messages',timeout=1).close()
            raise SystemExit(2)
        sid=value['session_id']
        emit({'type':'system','subtype':'init','session_id':sid,'claude_code_version':'2.1.332',
              'tools':[],'mcp_servers':[],'plugins':[],'apiKeySource':'none','permissionMode':'dontAsk'})
        report=json.loads((Path(__file__).parent/'usage-valid.json').read_text())
        emit({'type':'assistant','session_id':sid,'parent_tool_use_id':None,
              'message':{'role':'assistant','content':[{'type':'text','text':'SYNTHETIC_PRIVATE_ID'}]},'usage_report':report})
        emit({'type':'result','session_id':sid,'subtype':'success','is_error':False,'num_turns':0,
              'local_command':'usage','total_cost_usd':0,'modelUsage':{},'permission_denials':[],
              'usage':{'input_tokens':0,'output_tokens':0,'cache_read_input_tokens':0,'cache_creation_input_tokens':0}})
        print('SYNTHETIC_PRIVATE_ID',file=sys.stderr,flush=True)
        break
