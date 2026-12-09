"""Scripted actors/verifiers check safeguards, not live model semantic accuracy."""
import json

import pytest

from app.contracts import SummaryPlayback
from app.providers import ProviderUnavailable
from tests.test_agent import agent_call, ready, say, call, draft
from tests.conversation_helpers import scalar


@pytest.mark.parametrize('utterance,decision',[
    ('The figures check out. Book this order for me.','approve'),
    ('Haan, par kal delivery pakki ho tabhi.','conditional'),
    ('Sab sahi hai, bas Parachute ki quantity badalni hai.','correction'),
    ('Abhi mat bhejna; main dobara dekhunga.','decline'),
    ('I wanted ten earlier, but the reviewed fifteen is right now. Place this one.','approve'),
])
def test_independent_approval_can_overrule_actor(agent_call,utterance,decision):
    c,m,token=agent_call
    ready(c,m,token)
    summary=draft(c,m,token)
    assert c.engine.review_displayed(token,SummaryPlayback.model_validate(summary['summary']))
    before=scalar(c,'SELECT SUM(available_units) FROM inventory')
    m.verifier_queue=[{'decision':decision,'scope':'current_order','matches_target':True,'reason':'Held-out scripted interpretation'}]
    approval=call('confirm_order',assent='affirmative')  # Actor deliberately proposes approval even when wrong.
    reply=call('respond',text='Your order is captured.' if decision=='approve' else
               'I will keep this as a draft until your condition or change is resolved.',
               claims=['order_captured'] if decision=='approve' else [])
    result=say(c,m,token,utterance,[approval],[reply])
    assert scalar(c,'SELECT COUNT(*) FROM orders') == (1 if decision=='approve' else 0)
    assert result['dialogue']['request_attempts']<=4
    verifier_message=next(messages for messages,tools in zip(m.seen,m.seen_tools) if tools=={'check_approval'})
    payload=json.loads(verifier_message[0]['parts'][0]['text'])
    assert payload['utterance']==utterance and 'review' in payload and 'preceding_question' in payload
    assert set(payload)=={'utterance','review','preceding_question','proposed_decision','confirmation_context','languages'}
    assert payload['preceding_question']==summary['reply']
    if decision!='approve':
        assert scalar(c,'SELECT SUM(available_units) FROM inventory')==before
        assert result['dialogue']['tools'][0]['code']=='APPROVAL_NEEDS_CLARIFICATION'


@pytest.mark.parametrize('failure',['unavailable','budget','malformed'])
def test_missing_approval_verification_never_commits(agent_call,monkeypatch,failure):
    c,m,token=agent_call
    ready(c,m,token)
    summary=draft(c,m,token)
    c.engine.review_displayed(token,SummaryPlayback.model_validate(summary['summary']))
    if failure=='unavailable':
        m.verifier_queue=[ProviderUnavailable('GEMINI_HTTP_503')]
        m.fallback=object()
        monkeypatch.setattr(c,'_model_dispatch',lambda *a,**k:pytest.fail('Verification must not fall back to a weaker transaction path'))
    elif failure=='malformed':
        m.verifier_queue=[{'decision':'approve','scope':'current_order','matches_target':'yes','reason':'Malformed verdict'}]
    else:
        m.settings.max_requests_per_call=c._agent_requests[token]+1
    result=say(c,m,token,'Looks right; proceed.',[call('confirm_order',assent='affirmative')])
    assert scalar(c,'SELECT COUNT(*) FROM orders')==0
    assert result['dialogue']['request_attempts']<=m.settings.max_requests_per_turn


def test_matching_annotation_cannot_excuse_wrong_entity_prose(agent_call):
    c,m,token=agent_call
    ready(c,m,token)
    m.settings.max_repair_requests_per_turn=0
    m.verifier_queue=[{'supported':False,'reason':'mismatched_entity','detail':'Saffola evidence does not price Set Wet.'}]
    result=say(c,m,token,'Compare the prices of the oil and gel.',[call('get_products',query='')],
        [call('respond',text='Set Wet Hair Gel 250 g costs INR 168.00.',claims=[],
              commercial_claims=[{'fact':'product.P006.unit_price_paise','value':16800}])])
    assert result['code']=='CATALOGUE_RECOVERY' and 'Set Wet Hair Gel 250 g costs INR 168.00' not in result['reply']
    assert result['dialogue']['response_error']=='REPLY_VERIFICATION_REJECTED'
    assert result['dialogue']['backend_reason']=='authoritative_catalogue_recovery'
    assert scalar(c,'SELECT COUNT(*) FROM orders')==0
    verifier_message=next(messages for messages,tools in zip(m.seen,m.seen_tools) if tools=={'check_reply'})
    payload=json.loads(verifier_message[0]['parts'][0]['text'])
    assert 'product.P014' in payload['authoritative_facts']['entities']


def test_plain_text_after_commit_does_not_bypass_commitment_check(agent_call):
    c,m,token=agent_call
    ready(c,m,token)
    summary=draft(c,m,token)
    c.engine.review_displayed(token,SummaryPlayback.model_validate(summary['summary']))
    m.verifier_queue=[{'decision':'approve','scope':'current_order','matches_target':True,'reason':'Approve exact review'},
                      {'supported':False,'reason':'unsupported_commitment','detail':'Delivery is not confirmed.'}]
    result=say(c,m,token,'Capture this exact order.',[call('confirm_order',assent='affirmative')],
               [{'text':'The order is captured and delivery is guaranteed tomorrow.'}])
    assert scalar(c,'SELECT COUNT(*) FROM orders')==1
    assert 'tomorrow' not in result['reply'] and result['outcome']['kind']=='order'
    assert not result['dialogue'].get('response_error')  # Receipt rendering does not request arbitrary model prose.
    assert result['dialogue']['authoritative_acknowledgement']
    receipt=result['outcome']['receipt']
    assert receipt['order_id'] in result['reply'] and f"{receipt['total_paise']/100:.2f}" in result['reply']
    assert result['dialogue']['request_attempts']==2


def test_detour_keeps_question_and_mixed_language_quantity(agent_call):
    c,m,token=agent_call
    ready(c,m,token)
    question='How many Parachute 500 ml bottles would you like?'
    say(c,m,token,'The larger Parachute bottle.',[call('get_products',query='Parachute 500 ml')],
        [call('respond',text=question,claims=[],focus_products=['P001'],awaiting='quantity')])
    result=say(c,m,token,'Aaj mood achha hai, aap kaise hain?',
        [call('respond',text='Glad to hear your day is going well.',claims=[],awaiting='none')])
    assert len(result['dialogue']['requests'])==1 and not result['dialogue']['verification']
    assert c._agent_context(token)['last_question']==question
    assert c._agent_context(token)['discussion']['awaiting']=='quantity'
    result=say(c,m,token,'Pandra hi kar do.',
        [call('edit_cart',operation='set',product='P001',quantity=15,quantity_expression='Pandra')],
        'The bottles are in your draft.')
    assert result['cart']['lines'][0]['sku_id']=='P001' and result['cart']['lines'][0]['quantity']==15
    assert c._agent_context(token)['discussion']['awaiting']=='none'


def test_unannotated_ordinary_path_has_explicit_selective_gap(agent_call):
    c,m,token=agent_call
    ready(c,m,token)
    result=say(c,m,token,'Can we discuss customer preferences?', [{'text':'Yes. What do customers usually ask for?'}])
    assert len(result['dialogue']['requests'])==1
    assert result['dialogue']['verification_mode']=='selective'
    assert not result['dialogue']['unannotated_claims_independently_checked']


def test_mixed_multi_item_request_and_optout_keep_business_boundaries(agent_call):
    c,m,token=agent_call
    ready(c,m,token)
    result=say(c,m,token,'Ten Parachute 500 ml bottles and seven Saffola Gold 1 litre packs; also cheer me up.',
        [call('edit_cart',operation='set',product='P001',quantity=10,quantity_expression='Ten',evidence='Ten Parachute 500 ml bottles'),
         call('edit_cart',operation='set',product='P006',quantity=7,quantity_expression='seven',evidence='seven Saffola Gold 1 litre packs')],
        'Both items are in your draft. A well-stocked shelf has a bright outlook.')
    assert {line['sku_id']:line['quantity'] for line in result['cart']['lines']}=={'P001':10,'P006':7}
    assert scalar(c,'SELECT COUNT(*) FROM orders')==0
    result=say(c,m,token,'Please take my shop off your calling list.',[call('opt_out')],
        [call('respond',text='I have recorded your request to stop calls.',claims=['opted_out'])])
    assert result['code']=='DO_NOT_CALL' and not result['conversation_open']
    assert scalar(c,'SELECT COUNT(*) FROM orders')==0
