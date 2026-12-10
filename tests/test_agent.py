"""Focused native-agent integration checks with scripted Gemini responses; no paid calls."""
import json

import httpx
import pytest

from app.contracts import SummaryPlayback
from app.conversation import ConversationController
from app.gemini import GeminiAgent, ProviderUnavailable
from app.settings import GeminiSettings
from tests.conversation_helpers import make_controller, scalar


def call(name, **args):
    if name=='update_call_access' and args.get('permission')=='granted':
        args.setdefault('permission_source','discussion_consent')
    if name == 'edit_cart':
        args.setdefault('request_status','requested')
        args.setdefault('quantity_status','explicit')
        if 'quantity_expression' not in args:
            from app.catalogue import NUMBER_WORDS
            import re
            args['quantity_expression'] = next((word for word in re.findall(r'\w+',args.get('evidence','')) if NUMBER_WORDS.get(word.casefold())==args.get('quantity')),'')
    if name in {'confirm_order','confirm_proposal'}:
        args.setdefault('unconditional',args.get('assent')=='affirmative')
        args.setdefault('has_correction',False)
        args.setdefault('scope','current_order' if name=='confirm_order' else 'callback')
    return {'functionCall': {'name': name, 'args': args}}


class ScriptAgent(GeminiAgent):
    def __init__(self):
        super().__init__(GeminiSettings(local_fallback=False))
        self.queue, self.seen, self.seen_tools = [], [], []
        self.verifier_queue = []

    def generate(self, messages, tools, system):
        self.seen.append(json.loads(json.dumps(messages)))
        self.seen_tools.append({tool['name'] for tool in tools})
        if self.seen_tools[-1] in ({'check_approval'},{'check_reply'},{'check_call_end'}):
            # Scripted verifier, NOT an independent semantic accuracy claim.
            if self.verifier_queue:
                value = self.verifier_queue.pop(0)
                if isinstance(value,Exception):
                    raise value
            elif self.seen_tools[-1]=={'check_approval'}:
                payload=json.loads(messages[0]['parts'][0]['text'])
                value={'decision':'approve','scope':payload['proposed_decision']['scope'],
                       'matches_target':True,'reason':'Explicit scripted fixture verdict'}
            elif self.seen_tools[-1]=={'check_call_end'}:
                value={'decision':'end_call','reason':'Explicit scripted fixture verdict'}
            else:
                value={'supported':True,'reason':'grounded','detail':'Explicit scripted fixture verdict'}
            name=next(iter(self.seen_tools[-1]))
            if name=='check_reply' and set(value)=={'supported','reason','detail'}:
                # Adapt historical scripted verdicts to the new wire contract.
                # Production never accepts the old flag/reason combination.
                payload=json.loads(messages[0]['parts'][0]['text'])
                if type(value['supported']) is bool and value['reason']!='grounded' and not value['supported']:
                    value={'assessment':value['detail'],'violations':[{'claim':payload['candidate'],
                        'reason':value['reason'],'detail':value['detail']}]}
                elif value['supported'] is True and value['reason']=='grounded':
                    value={'assessment':value['detail'],'violations':[]}
            return {'role':'model','parts':[call(name,**value)]}, {'tokens':{},'seconds':0}
        value = self.queue.pop(0) if self.queue else 'Understood. Is there anything else you need?' if self.seen_tools[-1]=={'respond'} else self.queue.pop(0)
        if isinstance(value, Exception):
            raise value
        return {'role': 'model', 'parts': [call('respond',text=value,claims=[])] if isinstance(value, str) else value}, {'tokens': {}, 'seconds': 0}


@pytest.fixture
def agent_call(workbook, tmp_path):
    model = ScriptAgent()
    controller = make_controller(workbook, tmp_path / 'agent.sqlite3', model)
    token = controller.start_call('TEST-0063')['token']
    return controller, model, token


def say(c, m, token, text, *steps, input_id=None):
    m.queue = list(steps)
    return c.turn(token, text, input_id=input_id)


def ready(c, m, token):
    say(c, m, token, 'Speaking, I run this store.',
        [call('update_call_access', identity='confirmed', evidence='Speaking, I run this store.')],
        'Thanks. Is now a convenient time to talk?')
    result = say(c, m, token, 'You can continue in this call only.',
        [call('update_call_access', permission='granted', evidence='You can continue in this call only.')],
        'Thanks. Based on your purchase history, shall we discuss a restock? What stock is left at your shop?')
    assert result['permission']


def draft(c, m, token):
    text = 'Send fifteen P001 bottles and ten P006 packs.'
    result = say(c, m, token, text,
        [call('edit_cart', operation='set', product='P001', quantity=15, evidence='fifteen P001 bottles'),
         call('edit_cart', operation='set', product='P006', quantity=10, evidence='ten P006 packs')],
        'Both items are in your draft. Shall I read back the full order?')
    assert len(result['cart']['lines']) == 2
    return say(c, m, token, 'Tell me the order.', [call('prepare_order_summary')])


def test_failed_interpretation_requires_new_readback_before_approval(agent_call):
    c, m, token = agent_call
    ready(c, m, token)
    summary = draft(c, m, token)
    playback = SummaryPlayback.model_validate(summary['summary'])
    assert c.playback_finished(token, playback)
    failed = say(c, m, token, 'Actually make the Parachute twenty bottles instead.',
                 ProviderUnavailable('AIROUTER_INCOMPLETE_RESPONSE'))
    assert failed['state'] == 'DISCOVERY' and failed['summary'] is None
    assert not c.playback_finished(token, playback)
    attempted = say(c, m, token, 'Go ahead.', [call('confirm_order', assent='affirmative')],
                    'Let me read the draft again first.')
    assert scalar(c, 'SELECT COUNT(*) FROM orders') == 0
    assert attempted['state'] == 'DISCOVERY'


def test_recorded_multi_product_turn_tolerates_formatting_and_completes_order(agent_call):
    c, m, token = agent_call
    ready(c, m, token)
    text = 'Okay, so I was thinking Saffola Gold 1 litre, 10 packs, and Set Wet Hair Gel 250 g, 7 pieces.'
    result = say(c, m, token, text,
        [call('edit_cart', operation='set', product='P006', quantity=10, evidence='Saffola Gold 1-litre 10 packs'),
         call('edit_cart', operation='set', product='P014', quantity=7, evidence='Set Wet Hair Gel 250 grams 7 pieces')],
        'Both products are in your draft. Shall I read it back?')
    assert {line['sku_id']:line['quantity'] for line in result['cart']['lines']} == {'P006':10,'P014':7}
    summary = say(c, m, token, 'That is all.', [call('prepare_order_summary')])
    assert c.playback_finished(token, SummaryPlayback.model_validate(summary['summary']))
    result = say(c, m, token, 'Everything sounds right; go ahead.', [call('confirm_order', assent='affirmative')])
    assert result['outcome']['receipt']['total_paise'] == 238000
    assert scalar(c, 'SELECT COUNT(*) FROM orders') == 1


def test_missing_second_count_asks_specific_question_and_keeps_first_item(agent_call):
    c, m, token = agent_call
    ready(c, m, token)
    result = say(c, m, token, 'Saffola Gold 1 litre 10 packs and Set Wet Hair Gel 250 grams.',
        [call('edit_cart', operation='set', product='P006', quantity=10, evidence='Saffola Gold 1 litre 10 packs'),
         call('edit_cart', operation='set', product='P014', quantity=7, evidence='Set Wet Hair Gel 250 grams')],
        'How many pieces of {{product.P014.identity}} would you like?')
    assert result['reply'].startswith('How many pieces')
    assert result['dialogue']['tools'][-1]['code'] == 'CLARIFY_QUANTITY'
    assert {line['sku_id']:line['quantity'] for line in result['cart']['lines']} == {'P006':10}
    result = say(c, m, token, 'Seven pieces please.',
        [call('edit_cart', operation='set', product='P014', quantity=7,quantity_expression='Seven')], 'Both products are in your draft.')
    assert {line['sku_id']:line['quantity'] for line in result['cart']['lines']} == {'P006':10,'P014':7}


def test_one_schema_repair_does_not_repeat_a_successful_add(agent_call):
    c, m, token = agent_call
    ready(c, m, token)
    good = call('edit_cart', operation='add', product='P006', quantity=10, evidence='Saffola Gold 1 litre 10 packs')
    bad = call('edit_cart', operation='set', product='P014', quantity='seven', evidence='Set Wet Hair Gel 250 g 7 pieces')
    repaired = call('edit_cart', operation='set', product='P014', quantity=7, evidence='Set Wet Hair Gel 250 g 7 pieces')
    result = say(c, m, token, 'Saffola Gold 1 litre 10 packs and Set Wet Hair Gel 250 g 7 pieces.',
        [good, bad], [good, repaired], [good], 'Both items are in your draft.')
    assert result['dialogue']['tools'][1]['field'] == 'quantity'
    assert result['dialogue']['tools'][2]['replayed_without_execution']
    assert {line['sku_id']:line['quantity'] for line in result['cart']['lines']} == {'P006':10,'P014':7}
    assert len(result['dialogue']['requests']) == 5  # Includes independent commercial verification.


def test_bad_item_scope_can_be_repaired_once_with_real_source(agent_call):
    c, m, token = agent_call
    ready(c, m, token)
    text = 'Saffola Gold 1 litre 10 packs and Set Wet Hair Gel 250 g 7 pieces.'
    malformed = call('edit_cart', operation='set', product='P006', quantity=10, evidence=text)
    corrected = call('edit_cart', operation='set', product='P006', quantity=10, evidence='Saffola Gold 1 litre, 10 packs')
    result = say(c, m, token, text, [malformed], [corrected], 'The Saffola packs are in your draft.')
    assert result['dialogue']['tools'][0]['code'] == 'SOURCE_SCOPE_REQUIRED'
    assert result['cart']['lines'][0]['quantity'] == 10
    result = say(c, m, token, text, [malformed], [malformed], 'Could you clarify the count for the first product?')
    assert result['dialogue']['final_response_generated_by_llm']
    assert len(result['dialogue']['requests']) == 4  # Includes independent commercial verification.
    assert result['cart']['lines'][0]['quantity'] == 10


def test_input_binding_preserves_numbers_and_noncart_tools_need_no_quote(agent_call):
    from app.agent_evidence import aligned_excerpt
    assert aligned_excerpt('10 packs', '11 packs') is None
    assert aligned_excerpt('-5 packs', '5 packs') is None
    assert aligned_excerpt('1.5 packs', '15 packs') is None
    assert aligned_excerpt('.5 packs', '5 packs') is None
    assert aligned_excerpt('−5 packs', '5 packs') is None
    assert aligned_excerpt('½ packs', '1 packs') is None
    assert aligned_excerpt('That one please.', 'That one please.') == 'that one please'
    c, m, token = agent_call
    result = say(c, m, token, 'मैं दुकान का मालिक हूँ, अभी बात कर सकते हैं।',
        [call('update_call_access', identity='confirmed', permission='granted', evidence='paraphrased owner and permission')],
        'Thank you. What would you like to restock?')
    assert result['verified'] and result['permission']
    result = say(c, m, token, 'Parachute 500 ml -5 packs.',
        [call('edit_cart', operation='set', product='P001', quantity=5, quantity_expression='-5')],
        'How many whole bottles would you like?')
    assert not result['cart']['lines']
    assert result['dialogue']['tools'][0]['code'] == 'CLARIFY_QUANTITY'


def test_semantic_number_words_and_conditions_do_not_need_acceptance_phrases(agent_call):
    c, m, token = agent_call
    ready(c, m, token)
    result = say(c, m, token, 'Parachute 500 ml की इक्कीस बोतलें भेजिए।',
        [call('edit_cart', operation='set', product='P001', quantity=21, quantity_expression='इक्कीस')],
        'The requested bottles are in your draft.')
    assert result['cart']['lines'][0]['quantity'] == 21
    result = say(c, m, token, 'Make Parachute 500 ml half a dozen bottles.',
        [call('edit_cart', operation='set', product='P001', quantity=6, quantity_expression='half a dozen')],
        'The draft quantity is updated.')
    assert result['cart']['lines'][0]['quantity'] == 6
    result = say(c, m, token, 'Make Parachute 500 ml a few bottles.',
        [call('edit_cart', operation='set', product='P001', quantity=7, quantity_expression='a few', quantity_status='ambiguous')],
        'How many bottles would you like?')
    assert result['cart']['lines'][0]['quantity'] == 6
    result = say(c, m, token, 'छूट मिले तभी Parachute 500 ml की तीस बोतलें लूँगा।',
        [call('edit_cart', operation='set', product='P001', quantity=30, request_status='conditional', quantity_expression='तीस')],
        'I cannot approve a discount. Would you like to discuss the listed price?')
    assert result['dialogue']['tools'][0]['code'] == 'CONDITIONAL_REQUEST'
    assert result['cart']['lines'][0]['quantity'] == 6
    # A valid narrow excerpt must not hide the full-turn condition either.
    result = say(c, m, token, 'Only if discounted, send Parachute 500 ml 30 bottles.',
        [call('edit_cart', operation='set', product='P001', quantity=30, evidence='Parachute 500 ml 30 bottles',request_status='conditional')],
        'Let us resolve the discount request first.')
    assert result['cart']['lines'][0]['quantity'] == 6


def test_native_order_correction_question_and_natural_approval(agent_call):
    c, m, token = agent_call
    assert 'cart' not in c._agent_context(token)
    ready(c, m, token)
    assert scalar(c, 'SELECT COUNT(*) FROM callbacks') == 0
    summary = draft(c, m, token)
    old = SummaryPlayback.model_validate(summary['summary'])
    assert c.playback_finished(token, old)
    changed = say(c, m, token, 'Make P001 twenty bottles.',
                  [call('edit_cart', operation='set', product='P001', quantity=20, evidence='Make P001 twenty bottles.')])
    assert changed['code'] == 'CORRECTED_SUMMARY'
    assert not c.playback_finished(token, old)
    assert c.playback_finished(token, SummaryPlayback.model_validate(changed['summary']))
    question = say(c, m, token, 'Is that the entire draft?', [call('get_cart')],
                   'Yes, those are all the items in your draft. Would you like to go ahead?')
    assert question['state'] == 'AWAITING_CONFIRMATION'
    answer = 'Everything sounds right; go ahead and place it.'
    receipt = say(c, m, token, answer, [call('confirm_order', assent='affirmative')], input_id='approved')
    assert receipt['code'] == 'ORDER_CAPTURED'
    assert {p['sku_id']: p['quantity'] for p in receipt['outcome']['receipt']['lines']} == {'P001': 20, 'P006': 10}
    assert c.turn(token, answer, input_id='approved') == receipt
    assert scalar(c, 'SELECT COUNT(*) FROM orders') == 1


def test_combined_reads_remain_scoped_and_do_not_invent_shop_stock(agent_call):
    c, m, token = agent_call
    denied = say(c, m, token, 'What have I bought?', [call('get_account_overview')], 'Could you confirm which shop you represent?')
    assert denied['dialogue']['error']=='TOOL_NOT_ADVERTISED'
    assert not denied['verified'] and 'history' not in json.dumps(m.seen[-1])
    ready(c, m, token)
    result = say(c, m, token, 'Check availability and what should I order.',
        [call('get_account_overview'), call('get_products', query='Parachute 500 ml')],
        'I can check distributor availability and suggest restocking from your history. How much stock is left in your shop?')
    assert result['dialogue']['wording'] == 'gemini'
    facts = next(parts['parts'] for exchange in reversed(m.seen) for parts in reversed(exchange)
                 if len(parts.get('parts',[]))==2 and all('functionResponse' in p for p in parts['parts']))
    assert facts[0]['functionResponse']['response']['shop_stock'] is None
    assert facts[1]['functionResponse']['response']['stock_location'] == 'distributor, not retailer shop'


def test_early_conditional_and_provider_failure_cannot_place_or_repeat_order(agent_call):
    c, m, token = agent_call
    ready(c, m, token)
    draft(c, m, token)
    early = say(c, m, token, 'Please place it.', [call('confirm_order', assent='affirmative')],
                'The full readback must finish before I can take a new approval. Shall I read it again?')
    assert early['code'] != 'ORDER_CAPTURED'
    assert c.playback_finished(token, c._summary(token).playback)
    conditional = say(c, m, token, 'Yes, but only if it arrives tomorrow.',
        [call('confirm_order', assent='affirmative',unconditional=False)], 'I cannot promise a delivery date. Shall we clarify that first?')
    assert conditional['code'] != 'ORDER_CAPTURED'
    assert scalar(c, 'SELECT COUNT(*) FROM orders') == 0
    failed = say(c, m, token, 'Add five P001 bottles.',
        [call('edit_cart', operation='add', product='P001', quantity=5, evidence='Add five P001 bottles.')],
        ProviderUnavailable('GEMINI_HTTP_503'), input_id='edit-failure')
    assert next(line for line in c.engine.cart(token).lines if line.sku_id == 'P001').quantity == 20
    assert failed['code']=='CORRECTED_SUMMARY' and not failed['dialogue'].get('error')
    assert isinstance(m.queue[0],ProviderUnavailable)  # No unnecessary response-generation call after readback.
    assert c.turn(token, 'Add five P001 bottles.', input_id='edit-failure') == failed
    summary = say(c, m, token, 'Read the draft.', [call('prepare_order_summary')])
    assert c.playback_finished(token, SummaryPlayback.model_validate(summary['summary']))
    unresolved = say(c, m, token, 'Make P001 a few bottles.',
        [call('edit_cart', operation='set', product='P001', quantity=None, evidence='Make P001 a few bottles.')],
        'How many individual bottles would you like?')
    assert unresolved['state'] == 'DISCOVERY' and unresolved['summary'] is None


def test_tool_cannot_choose_other_account_or_invent_missing_quantity(agent_call):
    c, m, token = agent_call
    ready(c, m, token)
    say(c, m, token, 'Tell me about Parachute 500 ml.', [call('get_products', query='Parachute 500 ml')], 'Would you like that pack?')
    result = say(c, m, token, 'That one please.',
        [call('edit_cart', operation='set', product='P001', quantity=12, evidence='That one please.')],
        'How many individual bottles would you like?')
    assert result['dialogue']['tools'][0]['code'] == 'CLARIFY_QUANTITY'
    assert not c.engine.cart(token).lines
    invalid = say(c, m, token, 'Check another account.', [call('get_account_overview', retailer_id='R001')],
                  'I can help with your own account. What would you like to check?')
    assert invalid['dialogue']['tools'][0]['code'] == 'INVALID_TOOL_ARGUMENTS'
    assert invalid['dialogue']['tools'][0]['field'] == 'retailer_id'
    assert invalid['dialogue']['wording'] == 'gemini'


def test_transport_preserves_signed_parts_and_has_no_automatic_retries(monkeypatch):
    monkeypatch.setenv('GEMINI_API_KEY', 'test-only-key')
    bodies = []
    signed = {'role': 'model', 'parts': [{**call('get_cart'), 'thoughtSignature': 'opaque-signature'}]}
    def handler(request):
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json={'candidates': [{'content': signed, 'finishReason': 'STOP'}],
                                        'usageMetadata': {'promptTokenCount': 8}})
    provider = GeminiAgent(GeminiSettings(), client=httpx.Client(transport=httpx.MockTransport(handler)))
    output, usage = provider.generate([{'role': 'user', 'parts': [{'text': 'Check my cart.'}]}], [], 'sales instructions')
    provider.generate([output, {'role': 'user', 'parts': [{'functionResponse': {'name': 'get_cart', 'response': {}}}]}], [], 'sales instructions')
    assert bodies[-1]['contents'][0] == signed
    assert usage['tokens']['promptTokenCount'] == 8
    provider.client = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(503)))
    with pytest.raises(ProviderUnavailable, match='503'):
        provider.generate([], [], '')
    with pytest.raises(ProviderUnavailable, match='COOLDOWN'):
        provider.generate([], [], '')


def test_callback_preference_approvals_and_inbound_writes_stay_separate(agent_call):
    base, m, token = agent_call
    c = ConversationController(base.engine, m, memory_enabled=True, inbound_enabled=True)
    ready(c, m, token)
    proposed = say(c, m, token, 'Call me tomorrow at 5 pm.',
        [call('propose_callback', at='2026-11-21T17:00:00+05:30', evidence='Call me tomorrow at 5 pm.')])
    assert proposed['code'] == 'CALLBACK_PROPOSED'
    confirmed = say(c, m, token, 'That time works for me.', [call('confirm_proposal', assent='affirmative')])
    assert confirmed['code'] == 'CALLBACK_CONFIRMED'
    token = c.start_call('TEST-0063')['token']
    ready(c, m, token)
    proposed = say(c, m, token, 'Please remember that I prefer brief replies in future calls.',
        [call('propose_preference', style='short', evidence='Please remember that I prefer brief replies in future calls.')])
    assert proposed['code'] == 'PREFERENCE_PROPOSED'
    confirmed = say(c, m, token, 'Yes, remember that for next time.', [call('confirm_proposal', assent='affirmative',scope='preference')])
    assert confirmed['code'] == 'PREFERENCE_CONFIRMED'
    assert scalar(c, 'SELECT COUNT(*) FROM orders') == 0
    inbound = c.start_inbound(c.inbound.issue('DEMO-0063')['account_token'])['token']
    ready(c, m, inbound)
    denied = say(c, m, inbound, 'Send ten P001 bottles.',
        [call('edit_cart', operation='set', product='P001', quantity=10, evidence='Send ten P001 bottles.')],
        'This assistance call can check prices and purchases. Orders need an outbound order call.')
    assert denied['dialogue']['tools'][0]['code'] == 'INBOUND_READ_ONLY'


def test_local_fallback_cannot_bypass_pending_approval_verification(agent_call):
    from app.dialogue_contracts import DialogueDecision
    c, m, token = agent_call
    ready(c, m, token)
    summary = draft(c, m, token)
    assert c.playback_finished(token, SummaryPlayback.model_validate(summary['summary']))
    class Local:
        name = 'local_llm'
        def decide(self, text, context):
            pytest.fail('A pending approval must not enter the legacy transaction path')
        def phrase(self, text, context, response):
            return response['reply']
    m.fallback = Local()
    result = say(c, m, token, 'Are you still there?', ProviderUnavailable('GEMINI_HTTP_503'))
    assert result['state'] == 'DISCOVERY'
    assert result['dialogue']['provider'] == 'gemini'
    assert result['dialogue']['error'] == 'GEMINI_HTTP_503'
    assert scalar(c,'SELECT COUNT(*) FROM orders')==0


@pytest.mark.parametrize('error', ['GROQ_HTTP_429', 'GROQ_HTTP_503'])
def test_permission_survives_provider_failure_without_inventing_a_draft(agent_call, error):
    c, m, token = agent_call
    say(c, m, token, 'Hello yes, this is Mahalakshmi Mart.',
        [call('update_call_access', identity='confirmed', evidence='Hello yes, this is Mahalakshmi Mart.')],
        'Is now a convenient time to discuss your product needs?')
    result = say(c, m, token, 'Yeah, sure. What do you want to do?',
        [call('update_call_access', permission='granted', evidence='Yeah, sure.')],
        ProviderUnavailable(error, {'retry_after_seconds': 60}))
    assert result['permission'] and result['state'] == 'DISCOVERY'
    assert result['dialogue']['error'] == error
    assert 'draft' not in result['reply'].lower()
    if error.endswith('429'):
        assert result['failure_category']=='quota' and ('usage limit' in result['reply'] or 'उपयोग सीमा' in result['reply'])
    assert not c.engine.cart(token).lines
    assert scalar(c, 'SELECT COUNT(*) FROM orders') == 0
    assert 'get_account_overview' not in m.seen_tools[0]
    assert 'get_account_overview' not in m.seen_tools[-1]
    assert 'edit_cart' in m.seen_tools[-1]
    assert 'account' in m.seen[-1][-1]['parts'][0]['functionResponse']['response']
    if error.endswith('429'):
        class UnexpectedFallback:
            def decide(self, *args):
                raise AssertionError('A quota pause must not reinterpret this turn locally')
        m.fallback = UnexpectedFallback()
        paused = say(c, m, token, 'What should I restock?', ProviderUnavailable('GROQ_COOLDOWN', {'retry_after_seconds': 40}))
        assert paused['code'] == 'AGENT_RATE_LIMITED' and paused['permission']


@pytest.mark.parametrize('accept', [True, False], ids=['accept_offer', 'decline_offer'])
def test_hinglish_count_and_contextual_offer_keep_the_main_order(agent_call, accept):
    c, m, token = agent_call
    ready(c, m, token)
    c._update(token, language='Hindi')
    text = 'Parachute 500 ml ki pandrah botalen bhej do.'
    say(c, m, token, text, [call('edit_cart', operation='set', product='P001', quantity=15, evidence=text)],
        'ड्राफ्ट बदल दिया। और कुछ चाहिए?')
    offered = say(c, m, token, 'Koi aur relevant product?', [call('get_offer')], 'क्या यह दूसरा उत्पाद भी चाहिए?')
    product = offered['recommendation']
    assert product['kind'] == 'cross_sell'
    if accept:
        quantity = max(20,product['moq_units'])
        text = f'Uske {quantity} packs bhi de dijiye.'
        say(c, m, token, text, [call('edit_cart', operation='set', product=product['sku_id'], quantity=quantity, evidence=text)],
            'दोनों उत्पाद ड्राफ्ट में हैं।')
        assert {line.sku_id for line in c.engine.cart(token).lines} == {'P001',product['sku_id']}
        assert c._settings(token)['offered_sku'] is None
    else:
        text = 'Not this time; keep my main item.'
        say(c, m, token, text, [call('decline_offer', evidence=text)], 'ठीक है। मुख्य उत्पाद ड्राफ्ट में है।')
        assert [line.sku_id for line in c.engine.cart(token).lines] == ['P001']
        assert c._agent_references[token] == ['P001']
    again = say(c, m, token, 'Anything else?', [call('get_offer')], 'क्या पूरा ऑर्डर पढ़ दूँ?')
    assert not again.get('recommendation')
    assert next(line for line in c.engine.cart(token).lines if line.sku_id == 'P001').quantity == 15
    assert scalar(c, 'SELECT COUNT(*) FROM orders') == 0
