"""Groq protocol and shared transaction checks with HTTP mocks; no paid requests."""
import json

import httpx
import pytest

from app.agent_tools import declarations
from app.contracts import SummaryPlayback
from app.groq import GroqAgent
from app.providers import ProviderUnavailable
from app.settings import GroqSettings
from tests.conversation_helpers import make_controller, scalar


def response(name=None, args=None, text=None, finish=None):
    if name == 'edit_cart':
        args = {**args,'request_status':'requested','quantity_status':'explicit','quantity_expression':'fifteen'}
    if name == 'confirm_order':
        args = {**args,'unconditional':True,'has_correction':False,'scope':'current_order'}
    message = {'role': 'assistant', 'content': text, 'reasoning': 'Not retailer-facing.'}
    if name:
        message['tool_calls'] = [{'id': 'call_1', 'type': 'function', 'function': {
            'name': name, 'arguments': json.dumps(args or {})}}]
    return {'choices': [{'finish_reason': finish or ('tool_calls' if name else 'stop'), 'message': message}],
            'model': 'test-model', 'usage': {'prompt_tokens': 12, 'completion_tokens': 9, 'total_tokens': 21}}


def test_tool_ids_schema_usage_and_reasoning_are_handled(monkeypatch):
    monkeypatch.setenv('GROQ_API_KEY', 'test-only-key')
    bodies = []
    def handler(request):
        assert request.url.host == 'api.groq.com'
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json=response('get_cart') if len(bodies) == 1 else response(text='Your draft is empty.'))
    provider = GroqAgent(GroqSettings(), client=httpx.Client(transport=httpx.MockTransport(handler)))
    first = [{'role': 'user', 'parts': [{'text': 'Check my draft.'}]}]
    content, usage = provider.generate(first, declarations(), 'sales instructions')
    output, _ = provider.generate(first + [content, {'role': 'user', 'parts': [{'functionResponse': {
        'id': 'call_1', 'name': 'get_cart', 'response': {'lines': []}}}]}], declarations(), 'sales instructions')
    assert bodies[-1]['messages'][-1]['tool_call_id'] == 'call_1'
    assert bodies[-1]['messages'][-2]['tool_calls'][0]['id'] == 'call_1'
    assert bodies[0]['include_reasoning'] is False
    assert 'nullable' not in json.dumps(bodies[0]['tools'])
    assert output['parts'] == [{'text': 'Your draft is empty.'}]
    assert usage['tokens']['total_tokens'] == 21


def test_groq_native_order_uses_existing_approval_and_replay_guards(workbook, tmp_path, monkeypatch):
    monkeypatch.setenv('GROQ_API_KEY', 'test-only-key')
    queue = [response('update_call_access', {'identity': 'confirmed', 'permission': 'granted', 'permission_source':'discussion_consent', 'evidence': 'I run this shop and can talk now.'}),
             response('respond', {'text':'Thank you. What stock do you need?','claims':[]}),
             response('check_reply',{'supported':True,'reason':'grounded','detail':'Scripted account context check'}),
             response('edit_cart', {'operation': 'set', 'product': 'P001', 'quantity': 15, 'evidence': 'Send fifteen P001 bottles.'}),
             response('respond', {'text':'Your draft is updated. Shall I read it back?','claims':[]}),
             response('check_reply',{'supported':True,'reason':'grounded','detail':'Scripted draft context check'}),
             response('prepare_order_summary'), response('confirm_order', {'assent': 'affirmative'}),
             response('check_approval',{'decision':'approve','scope':'current_order','matches_target':True,'reason':'Scripted approval'}),
             response('respond',{'text':'Your order is captured. Is there anything else you need?','claims':['order_captured']}),
             response('check_reply',{'supported':True,'reason':'grounded','detail':'Scripted authoritative receipt check'})]
    model = GroqAgent(GroqSettings(local_fallback=False), client=httpx.Client(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json=queue.pop(0)))))
    c = make_controller(workbook, tmp_path / 'groq.sqlite3', model)
    token = c.start_call('TEST-0063')['token']
    assert c.turn(token, 'I run this shop and can talk now.')['permission']
    edited = c.turn(token, 'Send fifteen P001 bottles.')
    assert edited['dialogue']['provider'] == 'groq' and edited['dialogue']['wording'] == 'groq'
    summary = c.turn(token, 'Please read my draft.')
    assert c.playback_finished(token, SummaryPlayback.model_validate(summary['summary']))
    result = c.turn(token, 'Everything sounds right; go ahead.', input_id='groq-approval')
    assert result['code'] == 'ORDER_CAPTURED'
    assert c.turn(token, 'Everything sounds right; go ahead.', input_id='groq-approval') == result
    assert scalar(c, 'SELECT COUNT(*) FROM orders') == 1
    assert not queue


@pytest.mark.parametrize('kind', ['rate_limit', 'truncated', 'malformed'])
def test_failed_response_is_not_retried_or_executed(monkeypatch, kind):
    monkeypatch.setenv('GROQ_API_KEY', 'test-only-key')
    seen = []
    def handler(request):
        seen.append(request)
        if kind == 'rate_limit':
            return httpx.Response(429, headers={'retry-after': '45'}, json={'error': {'message': 'must not leak'}})
        body = response('get_cart', finish='length' if kind == 'truncated' else None)
        if kind == 'malformed':
            body['choices'][0]['message']['tool_calls'][0]['function']['arguments'] = 'invalid json'
        return httpx.Response(200, json=body)
    model = GroqAgent(GroqSettings(), client=httpx.Client(transport=httpx.MockTransport(handler)))
    with pytest.raises(ProviderUnavailable) as failed:
        model.generate([], declarations(), 'test')
    with pytest.raises(ProviderUnavailable, match='COOLDOWN') as cooldown:
        model.generate([], declarations(), 'test')
    if kind == 'rate_limit':
        assert failed.value.details['retry_after_seconds'] >= 45
        assert 1 <= cooldown.value.details['retry_after_seconds'] <= 60
    assert len(seen) == 1
