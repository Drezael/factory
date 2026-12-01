"""Versioned Claude quota contract shared by the trusted probe and manager."""
from datetime import datetime
import math
import unicodedata

CONTRACT = 1
CLI_VERSION = '2.1.332'
SDK_VERSION = '0.3.332'
REASONS = frozenset(('below_threshold','reserve_threshold','provider_rejected',
    'no_usage_report','no_rate_limits','no_meters','unsupported_plan_windows',
    'unsupported_limit_kind','invalid_usage_report','invalid_reset','reset_unknown',
    'duplicate_meter','incomplete_windows','probe_timeout','provider_unavailable',
    'auth_invalid','unsupported_cli_contract','probe_contract_unsafe','profile_changed'))
WINDOWS = {'session':('five_hour',300,'session'),
           'weekly_all':('seven_day',10080,'weekly'),
           'weekly_scoped':('weekly_scoped',10080,'weekly')}


def number(value):
    return (type(value) is int and -(2**53)<value<2**53
            or type(value) is float and math.isfinite(value) and abs(value)<2**53)


def bounded(value):
    """Bound untrusted graphs iteratively, including ignored additive fields."""
    pending=[(value,0)];budget=4096;size=0
    while pending:
        item,depth=pending.pop();budget-=1
        if budget<0 or depth>16:return False
        if type(item) in (dict,list):
            if len(item)>512:return False
            children=list(item.items()) if type(item) is dict else enumerate(item)
            for key,child in children:
                if type(item) is dict:
                    if type(key) is not str or len(key)>256:return False
                    size+=len(key)
                pending.append((child,depth+1))
        elif type(item) is str:size+=len(item)
        elif item is not None and type(item) is not bool and not number(item):return False
        if size>65536:return False
    return True


def timestamp(value):
    return number(value) and 0<=value<=253402300799


def parameters(now,minimum):
    return timestamp(now) and number(minimum) and 0<=minimum<=100


def label(value):
    return (isinstance(value,str) and 0<len(value)<=80
            and not any(unicodedata.category(c).startswith('C') for c in value))


def unknown(reason, *, model_calls=None):
    return {'status':'unknown','reason':reason,'model_calls':model_calls,'buckets':{}}


def normalize(report, *, now, minimum=5):
    """Project validated meters only; no provider account/session data survives."""
    if not parameters(now,minimum) or not bounded(report):return unknown('invalid_usage_report')
    if report is None:return unknown('no_usage_report')
    if not isinstance(report,dict):return unknown('invalid_usage_report')
    rates=report.get('rate_limits')
    if rates is None:return unknown('no_rate_limits')
    if not isinstance(rates,dict) or 'limits' not in rates:return unknown('invalid_usage_report')
    rows=rates['limits']
    if rows is None:return unknown('no_rate_limits')
    if not isinstance(rows,list) or len(rows)>32:return unknown('invalid_usage_report')
    if not rows:return unknown('no_meters')
    windows=[];seen=set();primary=set();reset_reason=None
    for row in rows:
        if not isinstance(row,dict):return unknown('invalid_usage_report')
        kind=row.get('kind')
        if not isinstance(kind,str) or kind not in WINDOWS:return unknown('unsupported_limit_kind')
        window,minutes,_=WINDOWS[kind]
        group=row.get('group')
        pct=row.get('percent')
        if (not label(group) or not number(pct) or not 0<=pct<=100
                or type(row.get('is_active')) is not bool
                or not isinstance(row.get('severity'),str) or 'resets_at' not in row):
            return unknown('invalid_usage_report')
        scope=row.get('scope');projected=None
        if scope is not None:
            if not isinstance(scope,dict):return unknown('invalid_usage_report')
            projected={}
            for dimension in ('model','surface'):
                value=scope.get(dimension)
                if value is not None:
                    if not isinstance(value,dict) or not label(value.get('display_name')):
                        return unknown('invalid_usage_report')
                    projected[dimension]=value['display_name']
                else:projected[dimension]=None
            if not any(projected.values()):return unknown('invalid_usage_report')
        if (kind=='weekly_scoped') != (projected is not None):return unknown('invalid_usage_report')
        key=(kind,group,(projected or {}).get('model'),(projected or {}).get('surface'))
        if key in seen:return unknown('duplicate_meter')
        seen.add(key)
        if kind!='weekly_scoped':
            if kind in primary:return unknown('duplicate_meter')
            primary.add(kind)
        reset=row['resets_at'];epoch=None
        if reset is not None:
            if not isinstance(reset,str) or len(reset)>40:return unknown('invalid_reset')
            try:
                dt=datetime.fromisoformat(reset.replace('Z','+00:00'))
                if dt.tzinfo is None or dt.utcoffset() is None:raise ValueError()
                epoch=int(dt.timestamp())
            except (ValueError,OverflowError,TypeError):return unknown('invalid_reset')
            if epoch<=now or epoch>now+minutes*60+300:reset_reason='invalid_reset'
        elif pct>0:reset_reason='reset_unknown'
        windows.append({'window':window,'source_kind':kind,'group':group,'scope':projected,
            'used_percent':pct,'remaining_percent':100-pct,'window_minutes':minutes,'resets_at':epoch})
    exhausted=any(w['remaining_percent']<=minimum for w in windows)
    if exhausted:status,reason='exhausted','reserve_threshold'
    elif primary!={'session','weekly_all'}:status,reason='unknown','incomplete_windows'
    elif reset_reason:status,reason='unknown',reset_reason
    else:status,reason='available','below_threshold'
    extra=rates.get('extra_usage')
    enabled=extra.get('is_enabled') if isinstance(extra,dict) else None
    if type(enabled) is not bool:enabled=None
    return {'status':status,'reason':reason,'model_calls':0,
        'minimum_remaining_percent':minimum,'monitored_buckets':['claude'],
        'extra_usage_enabled':enabled,'buckets':{'claude':{'windows':windows,
            'reached_type':'reserve_threshold' if exhausted else None}}}


def envelope(data, *, now, minimum=5):
    valid=parameters(now,minimum) and bounded(data)
    meta={'provider':'claude','method':'claude_sdk_usage','contract_version':CONTRACT,
          'cli_version':CLI_VERSION,'sdk_version':SDK_VERSION,'checked_at':int(now) if timestamp(now) else None}
    if not valid:return meta|unknown('probe_contract_unsafe')
    if not isinstance(data,dict) or type(data.get('contract_version')) is not int or data.get('contract_version')!=CONTRACT:
        return meta|unknown('probe_contract_unsafe')
    if data.get('status')=='unknown':
        reason=data.get('reason')
        return meta|unknown(reason if isinstance(reason,str) and reason in REASONS else 'probe_contract_unsafe',
                            model_calls=0 if type(data.get('model_calls')) is int and data.get('model_calls')==0 else None)
    if (data.get('cli_version')!=CLI_VERSION or data.get('sdk_version')!=SDK_VERSION
            or type(data.get('model_calls')) is not int or data['model_calls']!=0):
        return meta|unknown('probe_contract_unsafe')
    if data.get('status')=='exhausted' and data.get('reason')=='provider_rejected':
        return meta|{'status':'exhausted','reason':'provider_rejected','model_calls':0,'buckets':{}}
    if data.get('status')!='ok':return meta|unknown('probe_contract_unsafe')
    clean=normalize(data.get('usage_report'),now=int(now),minimum=minimum)
    if data.get('plan_supported') is False and clean['status']=='available':
        clean.update(status='unknown',reason='unsupported_plan_windows',plan_supported=False)
    return meta|clean


def validate_result(data, *, minimum=5):
    """Revalidate an untrusted log result instead of accepting old PTY positives."""
    if (not bounded(data) or not number(minimum) or not 0<=minimum<=100
            or not isinstance(data,dict) or data.get('provider')!='claude'
            or type(data.get('contract_version')) is not int or data['contract_version']!=CONTRACT
            or data.get('method')!='claude_sdk_usage' or data.get('cli_version')!=CLI_VERSION
            or data.get('sdk_version')!=SDK_VERSION or not timestamp(data.get('checked_at'))
            or not isinstance(data.get('reason'),str) or data.get('reason') not in REASONS):return unknown('probe_contract_unsafe')
    status=data.get('status')
    if status=='unknown' and not data.get('buckets'):
        return {k:data[k] for k in ('provider','method','contract_version','cli_version','sdk_version','checked_at')}|unknown(data['reason'])
    if status not in ('available','exhausted','unknown') or type(data.get('model_calls')) is not int or data['model_calls']!=0:
        return unknown('probe_contract_unsafe')
    if status=='exhausted' and data.get('reason')=='provider_rejected':
        return {k:data[k] for k in ('provider','method','contract_version','cli_version','sdk_version','checked_at','status','reason','model_calls')}|{'buckets':{}}
    try:
        raw=[]
        windows=data['buckets']['claude']['windows']
        if not isinstance(windows,list) or len(windows)>32:raise ValueError()
        for w in windows:
            scope=w['scope']
            row={'kind':w['source_kind'],'group':w['group'],'percent':w['used_percent'],
                 'severity':'normal','is_active':True,'resets_at':None,'scope':None}
            if scope is not None:row['scope']={k:None if v is None else {'display_name':v} for k,v in scope.items()}
            if w['resets_at'] is not None:
                if not timestamp(w['resets_at']):raise ValueError()
                row['resets_at']=datetime.fromtimestamp(w['resets_at'],__import__('datetime').timezone.utc).isoformat()
            raw.append(row)
        clean=normalize({'rate_limits':{'limits':raw,'extra_usage':{'is_enabled':data.get('extra_usage_enabled')}}},
                        now=data['checked_at'],minimum=minimum)
        if data.get('plan_supported') is False and clean['status']=='available':
            clean.update(status='unknown',reason='unsupported_plan_windows',plan_supported=False)
        if clean['status']!=status or clean['reason']!=data['reason'] or clean['buckets']!=data['buckets']:
            raise ValueError()
    except (KeyError,TypeError,ValueError,OverflowError,AttributeError):return unknown('probe_contract_unsafe')
    return {k:data[k] for k in ('provider','method','contract_version','cli_version','sdk_version','checked_at')}|clean
