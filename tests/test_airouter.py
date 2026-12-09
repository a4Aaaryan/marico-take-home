"""Gateway protocol and transaction checks; HTTP mocks only, no paid requests."""
import json

import httpx
import pytest

from app.airouter import AIRouterAgent, MODELS, model_id
from app.agent_tools import declarations
from app.providers import ProviderUnavailable
from app.settings import AIRouterSettings
from tests.conversation_helpers import make_controller, scalar
from tests.test_groq import response


@pytest.mark.parametrize('slug', list(MODELS.values()))
def test_models_preserve_tool_signatures_and_report_cost(monkeypatch, slug):
    monkeypatch.setenv('AIROUTER_API_KEY','test-only-key')
    bodies = []
    first = response('get_cart')
    first['choices'][0]['message'].pop('reasoning')
    first['choices'][0]['message']['tool_calls'][0]['extra_content'] = {'google':{'thought_signature':'opaque-signature'}}
    first['choices'][0]['message']['reasoning_details'] = [{'type':'reasoning.encrypted','data':'opaque-data'}]
    first['usage']['total_cost'] = 0.00042
    def handler(request):
        assert str(request.url) == 'https://api.airouter.in/v1/chat/completions'
        assert request.headers['Authorization'] == 'Bearer test-only-key'
        bodies.append(json.loads(request.content))
        return httpx.Response(200,json=first if len(bodies)==1 else response(text='Your draft is empty.'))
    model = AIRouterAgent(AIRouterSettings(model=slug),client=httpx.Client(transport=httpx.MockTransport(handler)))
    messages = [{'role':'user','parts':[{'text':'Check my cart.'}]}]
    content, metrics = model.generate(messages,declarations(),'sales assistant')
    final, _ = model.generate(messages+[content,{'role':'user','parts':[{'functionResponse':{
        'id':'call_1','name':'get_cart','response':{'lines':[]}}}]}],declarations(),'sales assistant')
    assert bodies[-1]['messages'][2] == first['choices'][0]['message']
    assert bodies[-1]['messages'][-1]['tool_call_id'] == 'call_1'
    assert bodies[0]['model'] == slug and bodies[0]['max_completion_tokens'] == 1024
    assert 'include_reasoning' not in bodies[0]
    assert bodies[0]['reasoning_effort'] == 'low'
    assert bodies[0]['tool_choice']=='required'
    assert final['parts'] == [{'text':'Your draft is empty.'}]
    assert metrics['reported_cost_usd'] == 0.00042


def test_errors_and_incomplete_billed_answers_never_retry(monkeypatch):
    monkeypatch.setenv('AIROUTER_API_KEY','test-only-key')
    responses = [httpx.Response(402,json={'error':{'message':'private provider data'}}),
        httpx.Response(429,json={'error':{'code':'api_key_reservation_exceeds_limit','message':'private provider data'}})]
    incomplete = response('get_cart',finish='length')
    incomplete['usage']['total_cost'] = 0.0002
    responses.append(httpx.Response(200,json=incomplete))
    for returned, expected in zip(responses,['AIROUTER_HTTP_402','AIROUTER_SPEND_LIMIT','AIROUTER_INCOMPLETE_RESPONSE']):
        requests = []
        def handler(request):
            requests.append(request)
            return returned
        model = AIRouterAgent(AIRouterSettings(),client=httpx.Client(transport=httpx.MockTransport(handler)))
        with pytest.raises(ProviderUnavailable) as failed:
            model.generate([],declarations(),'test')
        assert failed.value.code == expected
        assert 'private provider data' not in str(failed.value.details)
        if expected.endswith('INCOMPLETE_RESPONSE'):
            assert failed.value.details['request_usage']['reported_cost_usd'] == 0.0002
        with pytest.raises(ProviderUnavailable,match='COOLDOWN'):
            model.generate([],declarations(),'test')
        assert len(requests) == 1
    monkeypatch.delenv('AIROUTER_API_KEY')
    with pytest.raises(ProviderUnavailable,match='KEY_MISSING'):
        AIRouterAgent(AIRouterSettings()).generate([],[],'test')
    with pytest.raises(ValueError):
        model_id('openai/an-unselected-expensive-model')


def test_gateway_order_and_credit_failure_preserve_business_guards(workbook, tmp_path, monkeypatch):
    monkeypatch.setenv('AIROUTER_API_KEY','test-only-key')
    queue = [response('update_call_access',{'identity':'confirmed','permission':'granted','permission_source':'discussion_consent','evidence':'I run this shop and can talk now.'}),
        response('respond',{'text':'What do you need?','claims':[]}),
        response('check_reply',{'supported':True,'reason':'grounded','detail':'Scripted account context check'}),
        response('edit_cart',{'operation':'set','product':'P001','quantity':15,'evidence':'Send fifteen P001 bottles.'}),
        response('respond',{'text':'Your draft is updated. Shall I read it back?','claims':[]}),
        response('check_reply',{'supported':True,'reason':'grounded','detail':'Scripted draft context check'}),
        response('prepare_order_summary'),response('confirm_order',{'assent':'affirmative'}),
        response('check_approval',{'decision':'approve','scope':'current_order','matches_target':True,'reason':'Scripted approval'}),
        response('respond',{'text':'Your order is captured. Is there anything else you need?','claims':['order_captured']}),
        response('check_reply',{'supported':True,'reason':'grounded','detail':'Scripted authoritative receipt check'})]
    model = AIRouterAgent(AIRouterSettings(),client=httpx.Client(transport=httpx.MockTransport(
        lambda request:httpx.Response(200,json=queue.pop(0)))))
    c = make_controller(workbook,tmp_path/'gateway.sqlite3',model)
    token = c.start_call('TEST-0063')['token']
    c.turn(token,'I run this shop and can talk now.')
    edited = c.turn(token,'Send fifteen P001 bottles.')
    assert edited['dialogue']['wording'] == 'airouter'
    summary = c.turn(token,'Read my draft.')
    assert c.playback_finished(token,c._summary(token).playback)
    result = c.turn(token,'Everything sounds right; go ahead.',input_id='approved')
    assert result['code'] == 'ORDER_CAPTURED'
    assert c.turn(token,'Everything sounds right; go ahead.',input_id='approved') == result
    assert scalar(c,'SELECT COUNT(*) FROM orders') == 1
    # New call: access succeeds, then a credits error must preserve granted permission.
    opened = c.start_call('TEST-0063')['token']
    queue.extend([response('update_call_access',{'identity':'confirmed','permission':'granted','permission_source':'discussion_consent','evidence':'I run this shop and can talk now.'})])
    count = 0
    def credits(request):
        nonlocal count
        count += 1
        return httpx.Response(200,json=queue.pop(0)) if queue else httpx.Response(402)
    model.client = httpx.Client(transport=httpx.MockTransport(credits))
    failed = c.turn(opened,'I run this shop and can talk now.')
    assert failed['code'] == 'AGENT_CREDITS_REQUIRED' and failed['permission']
    assert count == 2 and not c.engine.cart(opened).lines
