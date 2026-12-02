"""Codex 0.172.0 account/rateLimits/read contract; no provider identifiers retained."""
import math
import json
import re

CONTRACT=1
METHOD='codex_app_server'
REACHED=frozenset(('rate_limit_reached','workspace_owner_credits_depleted',
                  'workspace_member_credits_depleted','workspace_owner_usage_limit_reached',
                  'workspace_member_usage_limit_reached'))
INDETERMINATE=frozenset(('codex_app_server_exited','codex_initialization_error',
                       'codex_rate_limits_error','codex_rate_limits_timeout','no_reported_windows'))
BUCKET=re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,63}')


def loads(text):
    if len(text)>65536:raise ValueError('Codex JSON response exceeds size limit')
    def pairs(items):
        output={}
        for key,value in items:
            if key in output:raise ValueError('Duplicate Codex JSON field')
            output[key]=value
        return output
    def invalid(value):raise ValueError('Invalid Codex JSON numeric constant')
    data=json.loads(text,object_pairs_hook=pairs,parse_constant=invalid)
    if not bounded(data):raise ValueError('Unsafe Codex JSON graph')
    return data


def number(value):
    return type(value) is int and abs(value)<2**53 or type(value) is float and math.isfinite(value) and abs(value)<2**53


def timestamp(value):
    return number(value) and 0<=value<=253402300799


def bounded(value):
    pending=[(value,0)];budget=4096;size=0
    while pending:
        item,depth=pending.pop();budget-=1
        if budget<0 or depth>16:return False
        if type(item) in (dict,list):
            if len(item)>512:return False
            if type(item) is dict:
                for key,child in item.items():
                    if type(key) is not str or len(key)>256:return False
                    size+=len(key);pending.append((child,depth+1))
            else:pending.extend((child,depth+1) for child in item)
        elif type(item) is str:size+=len(item)
        elif item is not None and type(item) is not bool and not number(item):return False
        if size>65536:return False
    return True


def watched(value):
    if isinstance(value,str):value=value.split(',')
    if (type(value) is not list or not 1<=len(value)<=16
            or any(type(x) is not str or not BUCKET.fullmatch(x) for x in value)
            or len(set(value))!=len(value)):raise ValueError('invalid_monitored_buckets')
    return value


def unknown(reason, *, safe=False):
    return {'status':'unknown','reason':reason,'buckets':{},'contract_safe':safe}


def base(monitored,minimum):
    return {'provider':'codex','method':METHOD,'contract_version':CONTRACT,'model_calls':0,
            'monitored_buckets':monitored,'minimum_remaining_percent':minimum,
            'ordinary_usage_allowed':None,'buckets':{}}


def scalar_flag(value):
    if value is not None and type(value) is not bool:raise ValueError('invalid_codex_response')
    return value


def bucket(raw,key):
    if type(raw) is not dict:raise ValueError('invalid_codex_response')
    if raw.get('limitId') is not None and raw['limitId']!=key:raise ValueError('invalid_codex_response')
    reached=raw.get('rateLimitReachedType')
    if reached is not None and (type(reached) is not str or reached not in REACHED):raise ValueError('invalid_codex_response')
    windows=[]
    for kind in ('primary','secondary'):
        value=raw.get(kind)
        if value is None:continue  # Both are optional/nullable in the pinned schema.
        if type(value) is not dict:raise ValueError('invalid_limit_window')
        pct=value.get('usedPercent')
        if type(pct) is not int or not 0<=pct<=100:raise ValueError('invalid_used_percent')
        duration=value.get('windowDurationMins');reset=value.get('resetsAt')
        if duration is not None and (type(duration) is not int or not 0<duration<2**53):raise ValueError('invalid_limit_window')
        if reset is not None and (type(reset) is not int or not timestamp(reset)):raise ValueError('invalid_reset_timestamp')
        windows.append({'window':kind,'used_percent':pct,'remaining_percent':100-pct,
                        'window_minutes':duration,'resets_at':reset})
    return {'windows':windows,'reached_type':reached,'spend_control_reached':scalar_flag(raw.get('spendControlReached'))}


def decision(buckets,monitored,minimum,ordinary):
    if any(key not in buckets for key in monitored):return 'unknown','requested_limit_bucket_missing'
    chosen=[buckets[key] for key in monitored]
    if ordinary is False or any(b['reached_type'] or b['spend_control_reached'] is True for b in chosen):
        return 'exhausted','provider_rejected'
    if any(not b['windows'] for b in chosen):return 'unknown','no_reported_windows'
    if any(w['remaining_percent']<=minimum for b in chosen for w in b['windows']):
        return 'exhausted','rate_limit_reached_or_reserve_threshold'
    return 'available','below_threshold'


def normalize(raw, *, monitored='codex', minimum=5):
    try:
        monitored=watched(monitored)
        if not number(minimum) or not 0<=minimum<=50 or not bounded(raw) or type(raw) is not dict:
            raise ValueError('invalid_codex_response')
        output=base(monitored,minimum)
        ordinary=scalar_flag(raw.get('ordinaryUsageAllowed'))
        primary=raw.get('rateLimits')
        if type(primary) is not dict:raise ValueError('invalid_codex_response')
        key=primary.get('limitId') or 'codex'
        if type(key) is not str or not BUCKET.fullmatch(key):raise ValueError('invalid_codex_response')
        mapped=raw.get('rateLimitsByLimitId')
        if mapped is None:mapped={}
        if type(mapped) is not dict or len(mapped)>32:raise ValueError('invalid_codex_response')
        buckets={}
        for name,value in mapped.items():
            if not BUCKET.fullmatch(name):raise ValueError('invalid_codex_response')
            buckets[name]=bucket(value,name)
        single=bucket(primary,key)
        if key in buckets and buckets[key]!=single:raise ValueError('invalid_codex_response')
        buckets[key]=single
        status,reason=decision(buckets,monitored,minimum,ordinary)
        if reason=='requested_limit_bucket_missing':raise ValueError(reason)
        return output|{'status':status,'reason':reason,'buckets':buckets,'ordinary_usage_allowed':ordinary,
                       'contract_safe':True}
    except (ValueError,TypeError,OverflowError,RecursionError) as error:
        reason=str(error)
        if reason not in ('invalid_limit_window','invalid_used_percent','invalid_reset_timestamp','requested_limit_bucket_missing'):
            reason='invalid_codex_response'
        return unknown(reason)


def validate_result(value, *, monitored='codex', minimum=5, now=None, started=None, timeout=25):
    try:
        monitored=watched(monitored)
        if (not bounded(value) or type(value) is not dict or not number(minimum) or not 0<=minimum<=50
                or value.get('provider')!='codex' or value.get('method')!=METHOD
                or type(value.get('contract_version')) is not int or value['contract_version']!=CONTRACT
                or type(value.get('model_calls')) is not int or value['model_calls']!=0
                or 'ordinary_usage_allowed' not in value
                or value.get('monitored_buckets')!=monitored or value.get('minimum_remaining_percent')!=minimum
                or not number(value.get('minimum_remaining_percent'))
                or not timestamp(value.get('checked_at'))):raise ValueError('probe_contract_unsafe')
        checked=value['checked_at']
        if now is not None and (not timestamp(now) or checked>now+2):raise ValueError('probe_contract_unsafe')
        if started is not None and (not timestamp(started) or checked<started-2 or checked>started+timeout+17):
            raise ValueError('probe_contract_unsafe')
        ordinary=scalar_flag(value.get('ordinary_usage_allowed'))
        buckets=value.get('buckets')
        if type(buckets) is not dict or len(buckets)>32:raise ValueError('probe_contract_unsafe')
        if value.get('status')=='unknown' and value.get('reason') in INDETERMINATE and not buckets and ordinary is not False:
            return base(monitored,minimum)|unknown(value['reason'],safe=True)|{'checked_at':checked}
        projected={}
        for key,b in buckets.items():
            if (not BUCKET.fullmatch(key) or type(b) is not dict or set(b)!={'windows','reached_type','spend_control_reached'}
                    or type(b.get('windows')) is not list or len(b['windows'])>2):
                raise ValueError('probe_contract_unsafe')
            raw={'limitId':key,'rateLimitReachedType':b.get('reached_type'),'spendControlReached':b.get('spend_control_reached')}
            seen=set()
            for w in b['windows']:
                if type(w) is not dict or w.get('window') not in ('primary','secondary') or w['window'] in seen:
                    raise ValueError('probe_contract_unsafe')
                seen.add(w['window']);pct=w.get('used_percent');remaining=w.get('remaining_percent')
                if type(pct) is not int or type(remaining) is not int or pct+remaining!=100:
                    raise ValueError('probe_contract_unsafe')
                if set(w)!= {'window','used_percent','remaining_percent','window_minutes','resets_at'}:
                    raise ValueError('probe_contract_unsafe')
                raw[w['window']]={'usedPercent':pct,'windowDurationMins':w['window_minutes'],'resetsAt':w['resets_at']}
            projected[key]=bucket(raw,key)
        status,reason=decision(projected,monitored,minimum,ordinary)
        if status!=value.get('status') or reason!=value.get('reason') or reason=='requested_limit_bucket_missing':
            raise ValueError('probe_contract_unsafe')
        return base(monitored,minimum)|{'status':status,'reason':reason,'buckets':projected,
                'ordinary_usage_allowed':ordinary,'checked_at':checked,'contract_safe':True}
    except (ValueError,TypeError,OverflowError,RecursionError,KeyError):return unknown('probe_contract_unsafe')


def envelope(value, *, now, monitored='codex', minimum=5):
    try:
        output=base(watched(monitored),minimum)|value|{'checked_at':now}
        if value.get('status')=='unknown' and value.get('reason') in INDETERMINATE:
            output=base(watched(monitored),minimum)|unknown(value['reason'])|{'checked_at':now}
        validated=validate_result(output,monitored=monitored,minimum=minimum,now=now)
        if not validated['contract_safe']:
            return base(watched(monitored),minimum)|validated|{'checked_at':now}
        return validated
    except (ValueError,TypeError):return unknown('probe_contract_unsafe')


def freshness(result, *, now, started, timeout, ttl):
    checked=result.get('checked_at')
    if (not timestamp(now) or not timestamp(checked) or not timestamp(started)
            or checked>now+2 or checked<started-2 or checked>started+timeout+17):return 'probe_contract_unsafe'
    if checked>now:return 'measurement_not_yet_current'
    if now-checked>=ttl:return 'measurement_expired'
    if any(w['resets_at'] is not None and w['resets_at']<=now
           for b in result.get('buckets',{}).values() for w in b['windows']):return 'reset_expired'
    return None
