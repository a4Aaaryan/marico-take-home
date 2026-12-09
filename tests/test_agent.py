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
    return {'functionCall': {'name': name, 'args': args}}


class ScriptAgent(GeminiAgent):
    def __init__(self):
        super().__init__(GeminiSettings(local_fallback=False))
        self.queue, self.seen, self.seen_tools = [], [], []

    def generate(self, messages, tools, system):
        self.seen.append(json.loads(json.dumps(messages)))
        self.seen_tools.append({tool['name'] for tool in tools})
        value = self.queue.pop(0)
        if isinstance(value, Exception):
            raise value
        return {'role': 'model', 'parts': [{'text': value}] if isinstance(value, str) else value}, {'tokens': {}, 'seconds': 0}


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
    assert denied['dialogue']['tools'][0]['code'] == 'IDENTITY_REQUIRED'
    assert 'history' not in m.seen[-1][-1]['parts'][0]['functionResponse']['response']
    ready(c, m, token)
    result = say(c, m, token, 'Check availability and what should I order.',
        [call('get_account_overview'), call('get_products', query='Parachute 500 ml')],
        'I can check distributor availability and suggest restocking from your history. How much stock is left in your shop?')
    assert result['dialogue']['wording'] == 'gemini'
    facts = m.seen[-1][-1]['parts']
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
        [call('confirm_order', assent='affirmative')], 'I cannot promise a delivery date. Shall we clarify that first?')
    assert conditional['code'] != 'ORDER_CAPTURED'
    assert scalar(c, 'SELECT COUNT(*) FROM orders') == 0
    failed = say(c, m, token, 'Add five P001 bottles.',
        [call('edit_cart', operation='add', product='P001', quantity=5, evidence='Add five P001 bottles.')],
        ProviderUnavailable('GEMINI_HTTP_503'), input_id='edit-failure')
    assert next(line for line in c.engine.cart(token).lines if line.sku_id == 'P001').quantity == 20
    assert failed['dialogue']['error'] == 'GEMINI_HTTP_503'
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
    invalid = say(c, m, token, 'Check another account.', [call('get_account_overview', retailer_id='R001')])
    assert invalid['code'] == 'AGENT_UNAVAILABLE'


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
    confirmed = say(c, m, token, 'Yes, remember that for next time.', [call('confirm_proposal', assent='affirmative')])
    assert confirmed['code'] == 'PREFERENCE_CONFIRMED'
    assert scalar(c, 'SELECT COUNT(*) FROM orders') == 0
    inbound = c.start_inbound(c.inbound.issue('DEMO-0063')['account_token'])['token']
    ready(c, m, inbound)
    denied = say(c, m, inbound, 'Send ten P001 bottles.',
        [call('edit_cart', operation='set', product='P001', quantity=10, evidence='Send ten P001 bottles.')],
        'This assistance call can check prices and purchases. Orders need an outbound order call.')
    assert denied['dialogue']['tools'][0]['code'] == 'INBOUND_READ_ONLY'


def test_local_fallback_preserves_completed_readback_and_is_labelled(agent_call):
    from app.dialogue_contracts import DialogueDecision
    c, m, token = agent_call
    ready(c, m, token)
    summary = draft(c, m, token)
    assert c.playback_finished(token, SummaryPlayback.model_validate(summary['summary']))
    class Local:
        name = 'local_llm'
        def decide(self, text, context):
            return DialogueDecision()
        def phrase(self, text, context, response):
            return response['reply']
    m.fallback = Local()
    result = say(c, m, token, 'Are you still there?', ProviderUnavailable('GEMINI_HTTP_503'))
    assert result['state'] == 'AWAITING_CONFIRMATION'
    assert result['dialogue']['provider'] == 'local'
    assert result['dialogue']['fallback_reason'] == 'GEMINI_HTTP_503'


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
        assert result['code'] == 'AGENT_RATE_LIMITED' and 'usage limit' in result['reply']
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
