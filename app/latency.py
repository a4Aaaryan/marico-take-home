"""Prompt sizes and same-clock stage timings, without retaining prompt contents."""
import json
from time import perf_counter

from app.settings import LatencySettings


def options(controller):
    return getattr(controller.settings,'latency',None) or LatencySettings()


def size(value):
    return len(json.dumps(value,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode('utf-8'))


def request_shape(body,system,contents,tools):
    context,results=0,0
    for message in contents:
        for part in message.get('parts',[]):
            if 'functionResponse' in part: results+=size(part['functionResponse'])
            elif message.get('role')=='user': context+=size(part)
    return {'serialized_request_bytes':size(body),'system_bytes':len(system.encode('utf-8')),
            'context_bytes':context,'schema_bytes':size(tools),'tool_result_bytes':results,
            'advertised_tool_count':len(tools)}


def turn_timings(started,context_seconds,tool_seconds,requests,soft_target):
    elapsed=perf_counter()-started
    return {'context_seconds':round(context_seconds,6),'business_tool_seconds':round(tool_seconds,6),
            'controller_seconds':round(elapsed,6),
            'verification_seconds':round(sum(x.get('seconds',0) for x in requests if x.get('purpose') in {'approval_verification','reply_verification'}),6),
            'soft_target_seconds':soft_target,'soft_target_exceeded':elapsed>soft_target,
            'policy':'observation_only'}
