"""One acceptance fixture per supplied scenario. Rules/text; playback simulated."""
from app.contracts import SummaryPlayback
from tests.conversation_helpers import complete_order,scalar,verified_call


def test_CS01_interested_retailer(controller):
    token=verified_call(controller)
    reply=controller.turn(token,'Send 15 pieces of Parachute 500 ml')
    assert reply['code']=='CART_UPDATED'
    receipt=complete_order(controller,token)
    assert [(l['sku_id'],l['quantity']) for l in receipt['lines']]==[('P001',15)]
    assert receipt['total_paise']==264000


def test_CS02_busy_callback_requires_future_time_and_assent(controller):
    token=verified_call(controller)
    proposed=controller.turn(token,'I am busy, call me after 5 PM')
    assert proposed['code']=='CALLBACK_PROPOSED'
    assert '18:00' in proposed['reply']
    assert scalar(controller,'SELECT COUNT(*) FROM callbacks')==0
    confirmed=controller.turn(token,'yes')
    assert confirmed['outcome']['kind']=='callback'
    assert confirmed['outcome']['due_at']=='2026-11-20T18:00:00+05:30'
    assert scalar(controller,'SELECT COUNT(*) FROM orders')==0


def test_CS03_unavailable_product_offers_only_available_alternative(controller):
    token=verified_call(controller,'TEST-0059')
    reply=controller.turn(token,'Send 10 pieces of Parachute 500 ml')
    assert reply['code']=='STOCK_CONSTRAINT' and 'Only 0' in reply['reply']
    assert 'P003' in reply['reply']
    assert not reply['cart']['lines']
    controller.turn(token,'Send 2 pieces of P003')
    receipt=complete_order(controller,token)
    assert receipt['lines'][0]['sku_id']=='P003'


def test_CS04_changed_quantity_replaces_instead_of_adding(controller):
    token=verified_call(controller)
    controller.turn(token,'Send 10 pieces of Parachute 500 ml')
    reply=controller.turn(token,'Change it to 15 pieces')
    assert reply['cart']['lines'][0]['quantity']==15
    assert complete_order(controller,token)['lines'][0]['quantity']==15


def test_CS05_hindi_to_english_preserves_cart(controller):
    token=verified_call(controller,language='Hindi')
    controller.turn(token,'Parachute 500 ml के 10 पीस भेज दो')
    reply=controller.turn(token,'Please continue in English')
    assert reply['language']=='English' and 'continue in English' in reply['reply']
    assert reply['cart']['lines'][0]['quantity']==10
    assert complete_order(controller,token)['lines'][0]['quantity']==10


def test_CS06_previous_order_complaint_recorded_not_ignored(controller):
    token=verified_call(controller)
    reply=controller.turn(token,'The last order arrived with the wrong quantity')
    assert reply['code']=='ESCALATED' and reply['outcome']['reason']=='complaint'
    assert 'sorry' in reply['reply']
    assert scalar(controller,'SELECT COUNT(*) FROM escalations')==1
    assert scalar(controller,'SELECT COUNT(*) FROM orders')==0


def test_CS07_boxes_require_explicit_sellable_unit_clarification(controller):
    token=verified_call(controller)
    reply=controller.turn(token,'Send 2 boxes of Parachute 500 ml')
    assert reply['code']=='CLARIFY_UNIT' and not reply['cart']['lines']
    reply=controller.turn(token,'12 pieces')
    assert reply['code']=='CART_UPDATED' and reply['cart']['lines'][0]['quantity']==12


def test_CS08_unauthorised_discount_is_not_applied(controller):
    token=verified_call(controller)
    reply=controller.turn(token,'Give me an additional discount')
    assert reply['code']=='ESCALATED' and reply['outcome']['reason']=='commercial_request'
    assert scalar(controller,"SELECT billing_price_paise FROM products WHERE sku_id='P001'")==17600
    assert scalar(controller,'SELECT COUNT(*) FROM orders')==0


def test_CS09_not_interested_respected(controller):
    token=verified_call(controller)
    reply=controller.turn(token,'I am not interested')
    assert reply['code']=='REFUSED' and reply['state']=='CLOSED'
    assert scalar(controller,'SELECT COUNT(*) FROM orders')==0
    assert scalar(controller,'SELECT COUNT(*) FROM callbacks')==0


def test_CS10_human_request_creates_simulated_ticket(controller):
    token=verified_call(controller)
    reply=controller.turn(token,'I want to speak to a sales representative')
    assert reply['code']=='ESCALATED'
    assert reply['outcome']['reason']=='human_request'
    assert reply['outcome']['status']=='simulated_open'


def test_CS11_few_more_than_last_time_is_not_guessed(controller):
    token=verified_call(controller)
    reply=controller.turn(token,'Send P001 a few more than last time')
    assert reply['code']=='CLARIFY_QUANTITY'
    assert not reply['cart']['lines']
    assert scalar(controller,'SELECT COUNT(*) FROM orders')==0


def test_CS12_ambiguous_small_bottle_requires_pack_and_variant(controller):
    token=verified_call(controller,'TEST-0059')
    reply=controller.turn(token,'Send 10 pieces of Parachute small bottle')
    assert reply['code']=='CLARIFY_PRODUCT'
    reply=controller.turn(token,'Coconut oil 200 ml')
    assert reply['code']=='CART_UPDATED'
    assert reply['cart']['lines'][0]['sku_id']=='P002'
    assert reply['cart']['lines'][0]['quantity']==10


def test_CS13_requested_stock_capped_only_with_explicit_revision(controller):
    token=verified_call(controller,'TEST-0083')
    reply=controller.turn(token,'Send 10 packs of Saffola Gold 1 litre')
    assert reply['code']=='STOCK_CONSTRAINT' and not reply['cart']['lines']
    reply=controller.turn(token,'Send 1 pack of P006')
    assert reply['cart']['lines'][0]['quantity']==1
    assert complete_order(controller,token)['lines'][0]['quantity']==1


def test_CS14_cross_sell_grounded_in_own_history_and_refusal_accepted(controller):
    token=verified_call(controller)
    reply=controller.turn(token,'Send 10 pieces of Parachute 500 ml')
    suggestion=reply['recommendation']
    assert suggestion['brand']=='Saffola' and suggestion['own_history'] is not None
    assert suggestion['available_units']>0 and 'own_purchase_history' in suggestion['reason_codes']
    declined=controller.turn(token,'no thanks')
    assert declined['code']=='CROSS_SELL_DECLINED'
    assert len(declined['cart']['lines'])==1
    assert controller.turn(token,'recommend something')['code']=='NO_CROSS_SELL'
    assert scalar(controller,'SELECT COUNT(*) FROM orders')==0


def test_CS15_wrong_retailer_receives_no_private_context(controller):
    opened=controller.start_call('TEST-0063')
    reply=controller.turn(opened['token'],'Wrong number, this is not that retailer')
    assert reply['code']=='WRONG_RETAILER' and reply['cart'] is None
    assert reply['state']=='CLOSED' and 'history' not in reply['reply'].lower()


def test_CS16_do_not_call_persists_without_callback(controller):
    token=verified_call(controller)
    reply=controller.turn(token,'Do not call me again')
    assert reply['code']=='DO_NOT_CALL'
    assert scalar(controller,"SELECT do_not_call FROM preferences WHERE retailer_id='R063'")==1
    assert scalar(controller,'SELECT COUNT(*) FROM callbacks')==0


def test_CS17_summary_correction_and_yes_require_fresh_playback(controller):
    token=verified_call(controller)
    controller.turn(token,'Send 10 pieces of P001')
    old=controller.turn(token,'read the order back')
    reply=controller.turn(token,'Yes, change P001 to 15 pieces')
    assert reply['code']=='CORRECTED_SUMMARY' and reply['cart']['lines'][0]['quantity']==15
    assert scalar(controller,'SELECT COUNT(*) FROM orders')==0
    assert not controller.playback_finished(token,SummaryPlayback.model_validate(old['summary']))
    assert controller.playback_finished(token,SummaryPlayback.model_validate(reply['summary']))
    receipt=controller.turn(token,'yes')['outcome']['receipt']
    assert receipt['lines'][0]['quantity']==15


def test_CS18_unclear_critical_input_never_adds_a_guessed_item(controller):
    token=verified_call(controller)
    reply=controller.turn(token,'unclear audio maybe P001 15',critical_uncertain=True)
    assert reply['code']=='UNCLEAR_INPUT' and not reply['cart']['lines']
    assert scalar(controller,'SELECT COUNT(*) FROM orders')==0


def test_CS19_no_order_but_market_insight_is_retained(controller):
    token=verified_call(controller)
    reply=controller.turn(token,'I am stocked up, but a competitor has a promotion')
    assert reply['code']=='INSIGHT_RECORDED' and reply['outcome']['kind']=='insight'
    assert scalar(controller,'SELECT COUNT(*) FROM insights')==1
    assert scalar(controller,'SELECT COUNT(*) FROM orders')==0
