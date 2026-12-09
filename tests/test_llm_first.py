"""Controller contracts with scripted model choices; not language-quality evals."""
import pytest

from app.agent_reply import reply_facts, render_reply
from app.agent_tools import Reply, Edit
from app.contracts import SummaryPlayback
from app.providers import ProviderUnavailable
from tests.test_agent import agent_call, say, ready, draft, call
from tests.conversation_helpers import scalar


def test_entity_bound_commercial_values_and_negated_outcomes():
    facts = reply_facts([{'products':[
        {'sku_id':'P006','name':'Saffola Gold','pack_size':'1 litre','billing_price_paise':16800},
        {'sku_id':'P014','name':'Set Wet Hair Gel','pack_size':'250 g','billing_price_paise':10000}]}])
    for text in ('Your order has not been placed yet.', "I haven't saved that preference.", 'Delivery is not guaranteed.'):
        assert render_reply(Reply(text=text,claims=[]),facts)==text
    text = render_reply(Reply(text='The price is {{product.P014.price}}.',claims=[]),facts)
    assert 'Set Wet Hair Gel (250 g): INR 100.00' in text and '168.00' not in text
    assert render_reply(Reply(text='Would you like the 500 ml pack?',claims=[]),facts) == 'Would you like the 500 ml pack?'
    with pytest.raises(ProviderUnavailable):
        render_reply(Reply(text='Delivery is confirmed.',claims=['delivery_confirmed']),facts)
    with pytest.raises(ProviderUnavailable):
        render_reply(Reply(text='Saffola costs INR 100.00.',claims=[],commercial_claims=[
            {'fact':'product.P006.unit_price_paise','value':10000}]),facts)
    assert render_reply(Reply(text='Set Wet Hair Gel 250 g costs INR 100.00.',claims=[],commercial_claims=[
        {'fact':'product.P014.unit_price_paise','value':10000}]),facts).endswith('100.00.')


def test_polite_if_and_earlier_correction_but_do_not_override_semantics(agent_call):
    c,m,token=agent_call
    ready(c,m,token)
    result=say(c,m,token,'I was wondering if you could send ten Parachute 500 ml bottles.',
        [call('edit_cart',operation='set',product='P001',quantity=10,quantity_expression='ten')],
        'That is in your draft.')
    assert result['cart']['lines'][0]['quantity']==10
    summary=say(c,m,token,'Please show the financial review.',[call('prepare_order_summary')])
    assert c.playback_finished(token,SummaryPlayback.model_validate(summary['summary']))
    result=say(c,m,token,'There was a correction earlier, but this review is right; go ahead.',
        [call('confirm_order',assent='affirmative')],
        [call('respond',text='Your order is captured. Anything else?',claims=['order_captured'])])
    assert result['code']=='ORDER_CAPTURED' and result['conversation_open']
    assert result['dialogue']['request_attempts']==2 and result['dialogue']['authoritative_acknowledgement']
    assert not result['dialogue']['final_response_generated_by_llm']
    result=say(c,m,token,'Is delivery confirmed?', [call('get_order_receipt')],
        'Delivery is not confirmed; the order has only been captured.')
    assert result['conversation_open'] and result['reply'].startswith('Delivery is not confirmed')
    assert result['outcome']['receipt']['lines'][0]['quantity']==10
    result=say(c,m,token,'Change it to twenty bottles.',
        [call('edit_cart',operation='set',product='P001',quantity=20,quantity_expression='twenty')],
        'The captured order is immutable here.')
    assert (result['dialogue'].get('error') or result['dialogue'].get('response_error'))=='TOOL_NOT_ADVERTISED'
    assert scalar(c,'SELECT COUNT(*) FROM orders')==1
    assert c.engine.cart(token).lines[0].quantity==10
    result=say(c,m,token,'That is all, goodbye.',[call('end_call',reason='ended')],
        [call('respond',text='Thank you. Goodbye.',claims=['call_ended'])])
    assert not result['conversation_open']


def test_display_review_survives_audio_stop_but_not_a_correction(agent_call):
    c,m,token=agent_call
    ready(c,m,token)
    summary=draft(c,m,token)
    first=SummaryPlayback.model_validate(summary['summary'])
    assert c.engine.review_displayed(token,first)
    stopped=c.stop_playback(token)
    assert stopped['state']=='AWAITING_CONFIRMATION'
    changed=say(c,m,token,'Make Parachute twenty bottles instead.',
        [call('edit_cart',operation='set',product='P001',quantity=20,quantity_expression='twenty')])
    assert changed['code']=='CORRECTED_SUMMARY'
    assert not c.engine.review_displayed(token,first)
    current=SummaryPlayback.model_validate(changed['summary'])
    assert c.engine.review_displayed(token,current)
    c.stop_playback(token)
    result=say(c,m,token,'I have reviewed it; capture this order.',
        [call('confirm_order',assent='affirmative')],
        [call('respond',text='The reviewed order is captured.',claims=['order_captured'])])
    assert result['code']=='ORDER_CAPTURED'
    assert result['outcome']['receipt']['total_paise']==520000


def test_missing_semantic_classifications_are_uncertain(agent_call):
    assert Edit(operation='set',product='P001',quantity=10).request_status=='unclear'
    c,m,token=agent_call
    ready(c,m,token)
    result=say(c,m,token,'What about ten Parachute 500 ml bottles?',
        [{'functionCall':{'name':'edit_cart','args':{'operation':'set','product':'P001','quantity':10}}}],
        'Would you like to add them, or just check availability?')
    assert not result['cart']['lines']
    assert result['dialogue']['tools'][0]['code']=='CONDITIONAL_REQUEST'


def test_mentioning_another_shop_is_normal_dialogue(agent_call):
    c,m,token=agent_call
    ready(c,m,token)
    result=say(c,m,token,'Another shop nearby is selling it cheaper.',
        'Thanks for the market feedback. Which product are you comparing?')
    assert result['code']=='CONVERSATION'
    assert len(result['dialogue']['requests'])==1
    assert result['dialogue']['final_response_generated_by_llm']


def test_recorded_pack_question_and_followup_keep_product_context(agent_call):
    c,m,token=agent_call
    ready(c,m,token)
    wording='Thanks for letting me know. How many units of Nihar Naturals Coconut Oil (500 ml) would you like to restock?'
    result=say(c,m,token,'I do recall that Nihar Natural Coconut Oil was running low.',
        [call('get_products',query='Nihar Naturals Coconut Oil 500 ml')],
        [call('respond',text=wording,claims=[],focus_products=['P018'],awaiting='quantity')])
    assert result['reply']==wording and not result['dialogue']['repair_attempted']
    context=c._agent_context(token)
    assert context['discussion']['awaiting']=='quantity'
    assert any(p['sku_id']=='P018' and p['pack_size']=='500 ml' for p in context['discussed_products'])
    explanation='I mean how many bottles you would like to order. We were discussing the 500 ml pack.'
    result=say(c,m,token,'What do you mean, how many units are running low?', [{'text':explanation}])
    assert result['reply']==explanation and len(result['dialogue']['requests'])==1
    assert result['dialogue']['claim_annotations']=='not_supplied'
    result=say(c,m,token,'Make that fifteen bottles.',
        [call('edit_cart',operation='set',product='P018',quantity=15,quantity_expression='fifteen')],
        [call('respond',text='There are now 15 bottles in your draft.',claims=[],commercial_claims=[
            {'fact':'product.P018.quantity','value':15}])])
    assert result['cart']['lines'][0]['sku_id']=='P018' and result['cart']['lines'][0]['quantity']==15
    result=say(c,m,token,'Can we continue?',ProviderUnavailable('AIROUTER_HTTP_503'))
    assert 'repeat' not in result['reply'].lower()
    assert c._agent_context(token)['last_question']==wording
    assert scalar(c,'SELECT COUNT(*) FROM orders')==0
