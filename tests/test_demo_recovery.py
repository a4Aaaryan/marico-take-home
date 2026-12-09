"""Focused recovery checks; all actors/verifiers are scripted, no paid calls."""
import json

import pytest

from app.contracts import SummaryPlayback
from app.providers import ProviderUnavailable
from tests.test_agent import agent_call, ready, say, call, draft
from tests.conversation_helpers import scalar


def reviewed(c,m,token):
    result=draft(c,m,token)
    assert c.engine.review_displayed(token,SummaryPlayback.model_validate(result['summary']))
    return result


@pytest.mark.parametrize('failure',[ProviderUnavailable('GEMINI_HTTP_503'),RuntimeError('Private response error')])
def test_acknowledge_committed_order_when_generation_fails_once(agent_call,failure):
    c,m,token=agent_call
    ready(c,m,token); reviewed(c,m,token)
    result=say(c,m,token,'Record this reviewed order.',[call('confirm_order',assent='affirmative')],
               failure,input_id='ack-failure')
    receipt=result['outcome']['receipt']
    assert result['code']=='ORDER_CAPTURED' and result['dialogue']['authoritative_acknowledgement']
    assert receipt['order_id'] in result['reply'] and f"{receipt['total_paise']/100:.2f}" in result['reply']
    assert c.turn(token,'Record this reviewed order.',input_id='ack-failure')==result
    assert scalar(c,'SELECT COUNT(*) FROM orders')==1


@pytest.mark.parametrize('scope',['callback','preference'])
def test_proposal_ack_and_exact_question_survive_final_provider_failure(agent_call,scope):
    from app.memory import RetailerMemory
    from app.settings import MemoryPolicy
    c,m,token=agent_call
    ready(c,m,token)
    if scope=='callback':
        proposal=call('propose_callback',at='2026-11-21T18:00:00+05:30')
        request='Please call tomorrow at six in the evening.'
    else:
        c.memory=RetailerMemory(c.engine,MemoryPolicy())
        proposal=call('propose_preference',style='short')
        request='Save brief replies for future calls.'
    proposed=say(c,m,token,request,[proposal],'Shall I save this proposal?')
    anchor=c._agent_memory[token]['confirmation']
    assert proposed['reply'].endswith(anchor['prompt'])
    c._agent_memory[token]['last_question']='An unrelated chat question?'
    result=say(c,m,token,'Yes, save that specific proposal.',
        [call('confirm_proposal',assent='affirmative',scope=scope)],ProviderUnavailable('GEMINI_HTTP_503'))
    assert result['dialogue']['authoritative_acknowledgement']
    assert scalar(c,'SELECT COUNT(*) FROM callbacks' if scope=='callback' else 'SELECT COUNT(*) FROM retailer_memory')==1
    if scope=='callback':
        assert result['outcome']['callback_id'] in result['reply'] and result['outcome']['due_at'] in result['reply']
    else:
        assert result['code']=='PREFERENCE_CONFIRMED'
    messages=next(messages for messages,tools in zip(m.seen,m.seen_tools) if tools=={'check_approval'})
    assert json.loads(messages[0]['parts'][0]['text'])['preceding_question']==anchor['prompt']


def test_unannotated_product_reply_gets_one_bounded_verified_repair(agent_call):
    c,m,token=agent_call
    ready(c,m,token)
    m.verifier_queue=[{'supported':False,'reason':'unsupported_value','detail':'Wrong catalogue price'},
                      {'supported':True,'reason':'grounded','detail':'Correct product price'}]
    result=say(c,m,token,'What is the price of Set Wet Hair Gel 250 g?',
        [call('get_products',query='Set Wet Hair Gel 250 g')],
        [{'text':'Set Wet Hair Gel 250 g costs INR 999.00.'}],
        [call('respond',text='Set Wet Hair Gel 250 g costs INR 100.00.',claims=[],commercial_claims=[
            {'fact':'product.P014.unit_price_paise','value':10000}])])
    assert '100.00' in result['reply'] and '999.00' not in result['reply']
    assert result['dialogue']['request_attempts']==5 and result['dialogue']['repair_extra_requests']==1
    rejected=next(item for item in result['dialogue']['verification'] if item['result']=='not_verified')
    assert rejected['verdict_reason']=='unsupported_value' and rejected['detail']=='Wrong catalogue price'
    assert result['dialogue']['unannotated_claims_independently_checked']
    assert scalar(c,'SELECT COUNT(*) FROM orders')==0


def test_detour_assent_uses_review_question_and_intervening_exchange(agent_call):
    c,m,token=agent_call
    ready(c,m,token); review=reviewed(c,m,token)
    say(c,m,token,'What packs of hair gel do you sell?',
        [call('get_products',query='Set Wet Hair Gel')],'Would the smaller gel pack suit your customers?')
    c._agent_memory[token]['last_question']='A misleading generic memory question?'
    m.verifier_queue=[{'decision':'uncertain','scope':'none','matches_target':False,'reason':'Assent may concern the gel question'}]
    result=say(c,m,token,"Yes, that's fine.",[call('confirm_order',assent='affirmative')],
        'Are you approving the reviewed order, or answering the gel question?')
    assert scalar(c,'SELECT COUNT(*) FROM orders')==0
    messages=next(messages for messages,tools in zip(m.seen,m.seen_tools) if tools=={'check_approval'})
    payload=json.loads(messages[0]['parts'][0]['text'])
    assert payload['preceding_question']==review['reply'] and payload['confirmation_context']['intervened']
    assert payload['confirmation_context']['last_exchange']['retailer']=='What packs of hair gel do you sell?'
    assert result['dialogue']['tools'][0]['code']=='APPROVAL_NEEDS_CLARIFICATION'
    result=say(c,m,token,'I approve the exact reviewed order, not the gel suggestion.',
        [call('confirm_order',assent='affirmative')],
        [call('respond',text='Your reviewed order is recorded.',claims=['order_captured'])])
    assert result['code']=='ORDER_CAPTURED' and scalar(c,'SELECT COUNT(*) FROM orders')==1


def test_call_budget_is_reserved_before_commitment(agent_call):
    c,m,token=agent_call
    ready(c,m,token); reviewed(c,m,token)
    c._agent_requests[token]=m.settings.max_requests_per_call-1  # Approval needs interpretation plus independent verification.
    result=say(c,m,token,'Approve this reviewed order.',[call('confirm_order',assent='affirmative')])
    assert scalar(c,'SELECT COUNT(*) FROM orders')==0
    assert result['dialogue']['error']=='VERIFICATION_BUDGET_EXHAUSTED'
    assert c.engine.session_state(token)['state']=='AWAITING_CONFIRMATION'
