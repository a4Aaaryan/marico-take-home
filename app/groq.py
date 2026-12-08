"""Groq local-tool transport; one request per generate, no built-in remote tools."""
import json
import math
import os
import re
from time import monotonic, perf_counter

import httpx

from app.providers import CloudAgent, ProviderUnavailable


def json_schema(value):
    """Convert the existing nullable tool schema to standard JSON Schema."""
    if isinstance(value, list):
        return [json_schema(item) for item in value]
    if not isinstance(value, dict):
        return value
    result = {key: json_schema(item) for key, item in value.items() if key != 'nullable'}
    if value.get('nullable'):
        return {'anyOf': [result, {'type': 'null'}]}
    return result


def chat_messages(contents, system):
    messages = [{'role': 'system', 'content': system}]
    for content in contents:
        parts = content['parts']
        text = '\n'.join(p['text'] for p in parts if 'text' in p and not p.get('thought'))
        if content['role'] == 'model':
            message = {'role': 'assistant', 'content': text or None}
            calls = [p['functionCall'] for p in parts if 'functionCall' in p]
            if calls:
                message['tool_calls'] = [
                    {'id': call['id'], 'type': 'function',
                        'function': {'name': call['name'], 'arguments': json.dumps(call['args'], ensure_ascii=False, separators=(',', ':'))}}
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


class GroqAgent(CloudAgent):
    name = 'groq_agent'
    provider = 'groq'

    def generate(self, contents, tools, system):
        if monotonic() < self.unavailable_until:
            raise ProviderUnavailable('GROQ_COOLDOWN', {'retry_after_seconds': math.ceil(self.unavailable_until - monotonic())})
        key = os.environ.get('GROQ_API_KEY')
        if not key:
            raise ProviderUnavailable('GROQ_KEY_MISSING')
        if not re.fullmatch(r'[a-zA-Z0-9_./\-]+', self.settings.model):
            raise ProviderUnavailable('INVALID_MODEL')
        started = perf_counter()
        try:
            body = {'model': self.settings.model, 'messages': chat_messages(contents, system),
                    'tools': [{'type': 'function', 'function': {
                        'name': tool['name'], 'description': tool['description'],
                        'parameters': json_schema(tool['parameters'])}} for tool in tools],
                    'tool_choice': 'auto', 'parallel_tool_calls': False,
                    'max_completion_tokens': self.settings.max_output_tokens, 'stream': False}
            if self.settings.model.startswith('openai/gpt-oss-'):
                body.update(reasoning_effort='low', include_reasoning=False)
            response = self.client.post('https://api.groq.com/openai/v1/chat/completions',
                                        headers={'Authorization': 'Bearer ' + key}, json=body)
            if response.status_code != 200:
                details = {}
                delay = response.headers.get('retry-after', '')
                if re.fullmatch(r'\d+(?:\.\d+)?', delay):
                    details['retry_after_seconds'] = float(delay)
                # Never expose provider error bodies, headers containing secrets,
                # or arbitrary exception messages to logs/browser responses.
                raise ProviderUnavailable(f'GROQ_HTTP_{response.status_code}', details)
            result = response.json()
            choice = result['choices'][0]
            if choice.get('finish_reason') not in {'stop', 'tool_calls'}:
                raise ProviderUnavailable('GROQ_INCOMPLETE_RESPONSE')
            message = choice['message']
            parts, ids = [], set()
            for call in message.get('tool_calls') or []:
                args = json.loads(call['function']['arguments'])
                if not isinstance(args, dict) or not isinstance(call.get('id'), str) or not call['id'] or call['id'] in ids:
                    raise ProviderUnavailable('GROQ_INVALID_TOOL_CALL')
                ids.add(call['id'])
                parts.append({'functionCall': {'name': call['function']['name'], 'args': args, 'id': call['id']}})
            if isinstance(message.get('content'), str) and message['content'].strip():
                parts.append({'text': message['content']})
            if not parts:
                raise ProviderUnavailable('GROQ_EMPTY_RESPONSE')
            usage = result.get('usage', {})
            tokens = {key: usage[key] for key in ('prompt_tokens', 'completion_tokens', 'total_tokens') if isinstance(usage.get(key), int)}
            reasoning = usage.get('completion_tokens_details', {}).get('reasoning_tokens')
            if isinstance(reasoning, int):
                tokens['reasoning_tokens'] = reasoning
            return {'role': 'model', 'parts': parts}, {
                'model': self.settings.model, 'reported_model': result.get('model'),
                'seconds': round(perf_counter() - started, 3), 'tokens': tokens}
        except (httpx.HTTPError, ValueError, KeyError, TypeError, IndexError, AttributeError, ProviderUnavailable) as exc:
            details = exc.details if isinstance(exc, ProviderUnavailable) else {}
            self.unavailable_until = monotonic() + max(self.settings.cooldown_seconds,
                                                       min(details.get('retry_after_seconds', 0), 600))
            code = exc.code if isinstance(exc, ProviderUnavailable) else type(exc).__name__
            if code == 'GROQ_HTTP_429':
                details['retry_after_seconds'] = math.ceil(self.unavailable_until - monotonic())
            raise ProviderUnavailable(code, details) from None
