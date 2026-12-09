"""Shared chat-completions transport; scoped tools execute only in the controller."""
import json
import math
import os
import re
from time import monotonic, perf_counter

import httpx

from app.providers import CloudAgent, ProviderUnavailable


def json_schema(value):
    if isinstance(value, list):
        return [json_schema(item) for item in value]
    if not isinstance(value, dict):
        return value
    result = {key: json_schema(item) for key, item in value.items() if key != 'nullable'}
    return {'anyOf': [result, {'type': 'null'}]} if value.get('nullable') else result


def chat_messages(contents, system):
    messages = [{'role': 'system', 'content': system}]
    for content in contents:
        if content['role'] == 'model' and '_chat_message' in content:
            # Preserve opaque tool signatures/reasoning metadata for continuation.
            messages.append(content['_chat_message'])
            continue
        parts = content['parts']
        text = '\n'.join(p['text'] for p in parts if 'text' in p and not p.get('thought'))
        if content['role'] == 'model':
            message = {'role': 'assistant', 'content': text or None}
            calls = [p['functionCall'] for p in parts if 'functionCall' in p]
            if calls:
                message['tool_calls'] = [{'id': call['id'], 'type': 'function', 'function': {
                    'name': call['name'], 'arguments': json.dumps(call['args'], ensure_ascii=False, separators=(',', ':'))}}
                    for call in calls]
            messages.append(message)
        else:
            if text:
                messages.append({'role': 'user', 'content': text})
            for part in parts:
                if 'functionResponse' in part:
                    result = part['functionResponse']
                    messages.append({'role': 'tool', 'tool_call_id': result['id'],
                                     'content': json.dumps(result['response'], ensure_ascii=False, separators=(',', ':'))})
    return messages


class ChatCompletionsAgent(CloudAgent):
    def status(self):
        """Local diagnostics only; never probes a provider or returns its body."""
        failure = getattr(self, 'last_failure', None)
        return {'retry_after_seconds': max(0, math.ceil(self.unavailable_until - monotonic())),
                'cause_code': failure['code'] if failure else None}

    def check_available(self):
        if monotonic() < self.unavailable_until:
            raise ProviderUnavailable(self.provider.upper() + '_COOLDOWN', self.status())

    def parameters(self):
        return {}

    def generate(self, contents, tools, system):
        prefix = self.provider.upper()
        self.check_available()
        key = os.environ.get(self.key_variable, '')
        if not key or key.startswith('replace-with-'):
            raise ProviderUnavailable(prefix + '_KEY_MISSING')
        if not re.fullmatch(r'[a-zA-Z0-9_./\-]+', self.settings.model):
            raise ProviderUnavailable('INVALID_MODEL')
        started, metrics = perf_counter(), None
        try:
            body = {'model': self.settings.model, 'messages': chat_messages(contents, system),
                    'tools': [{'type': 'function', 'function': {
                        'name': tool['name'], 'description': tool['description'],
                        'parameters': json_schema(tool['parameters'])}} for tool in tools],
                    'tool_choice': 'required', 'parallel_tool_calls': False,
                    'max_completion_tokens': self.settings.max_output_tokens, 'stream': False,
                    **self.parameters()}
            from app.turn_execution import checkpoint
            from app.latency import request_shape
            metrics={'model':self.settings.model,'tokens':{},'status':'failed',
                     **request_shape(body,system,contents,tools)}
            checkpoint()
            response = self.client.post(self.endpoint, headers={'Authorization': 'Bearer ' + key}, json=body)
            if response.status_code != 200:
                details = {}
                delay = response.headers.get('retry-after', '')
                if re.fullmatch(r'\d+(?:\.\d+)?', delay):
                    details['retry_after_seconds'] = float(delay)
                code = f'{prefix}_HTTP_{response.status_code}'
                # Only recognise a fixed billing code; never expose provider error text.
                if self.provider == 'airouter' and response.status_code == 429:
                    try:
                        error = response.json().get('error', {})
                        if error.get('code') == 'api_key_reservation_exceeds_limit' or error.get('type') == 'api_key_reservation_exceeds_limit':
                            code = 'AIROUTER_SPEND_LIMIT'
                    except (ValueError, AttributeError, TypeError):
                        pass
                raise ProviderUnavailable(code, details)
            result = response.json()
            usage = result.get('usage') or {}
            tokens = {key: usage[key] for key in ('prompt_tokens', 'completion_tokens', 'total_tokens')
                      if type(usage.get(key)) is int and usage[key] >= 0}
            reasoning = (usage.get('completion_tokens_details') or {}).get('reasoning_tokens')
            if type(reasoning) is int and reasoning >= 0:
                tokens['reasoning_tokens'] = reasoning
            cached = (usage.get('prompt_tokens_details') or {}).get('cached_tokens')
            if type(cached) is int and cached>=0: tokens['cached_tokens']=cached
            metrics.update(reported_model=result.get('model'),tokens=tokens)
            cost = usage.get('total_cost')
            if self.provider == 'airouter' and isinstance(cost, (int, float, str)) and not isinstance(cost, bool):
                try:
                    parsed_cost = float(cost)
                    if math.isfinite(parsed_cost) and parsed_cost >= 0:
                        metrics['reported_cost_usd'] = parsed_cost
                except ValueError:
                    pass
            choice = result['choices'][0]
            metrics['completion_status']=choice.get('finish_reason')
            if choice.get('finish_reason') not in {'stop', 'tool_calls'}:
                raise ProviderUnavailable(prefix + '_INCOMPLETE_RESPONSE')
            message = choice['message']
            parts, ids = [], set()
            for call in message.get('tool_calls') or []:
                if call.get('type', 'function') != 'function':
                    raise ProviderUnavailable(prefix + '_INVALID_TOOL_CALL')
                args = json.loads(call['function']['arguments'])
                if not isinstance(args, dict) or not isinstance(call.get('id'), str) or not call['id'] or call['id'] in ids:
                    raise ProviderUnavailable(prefix + '_INVALID_TOOL_CALL')
                ids.add(call['id'])
                parts.append({'functionCall': {'name': call['function']['name'], 'args': args, 'id': call['id']}})
            if isinstance(message.get('content'), str) and message['content'].strip():
                parts.append({'text': message['content']})
            if not parts:
                raise ProviderUnavailable(prefix + '_EMPTY_RESPONSE')
            native = {key: value for key, value in message.items() if key in {
                'content', 'tool_calls', 'reasoning_details', 'reasoning_content', 'extra_content'}}
            native['role'] = 'assistant'
            self.last_failure = None
            self.unavailable_until = 0
            metrics.update(status='completed',seconds=round(perf_counter()-started,6))
            return {'role': 'model', 'parts': parts, '_chat_message': native}, metrics
        except (httpx.HTTPError, ValueError, KeyError, TypeError, IndexError, AttributeError, ProviderUnavailable) as exc:
            details = dict(exc.details) if isinstance(exc, ProviderUnavailable) else {}
            code = (exc.code if isinstance(exc, ProviderUnavailable) else
                    prefix + '_TIMEOUT' if isinstance(exc, httpx.TimeoutException) else
                    prefix + '_CONNECTION_ERROR' if isinstance(exc, httpx.HTTPError) else
                    prefix + '_INVALID_RESPONSE')
            self.last_failure = {'code': code}
            # A bad/truncated answer is not a provider outage. Do not block
            # unrelated later turns for a minute; never retry this request here.
            outage = (code.endswith(('HTTP_429', 'HTTP_401', 'HTTP_403', 'HTTP_402', 'SPEND_LIMIT',
                                     '_TIMEOUT', '_CONNECTION_ERROR')) or
                      bool(re.fullmatch(prefix + r'_HTTP_5\d\d', code)))
            delay = min(self.settings.cooldown_seconds, 10) if code.endswith(('_TIMEOUT', '_CONNECTION_ERROR')) else self.settings.cooldown_seconds
            self.unavailable_until = monotonic() + max(delay, min(details.get('retry_after_seconds', 0), 600)) if outage else 0
            if outage:
                details['retry_after_seconds'] = math.ceil(self.unavailable_until - monotonic())
            details['cause_code'] = code
            if metrics is not None:
                metrics.update(status='failed',error=code,seconds=round(perf_counter()-started,6),possibly_billable=True)
                details['request_usage']=metrics
            raise ProviderUnavailable(code, details) from None
