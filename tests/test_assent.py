import pytest

from app.assent import confirmation_assent, identity_assent, permission_assent
from app.contracts import SummaryPlayback
from tests.conversation_helpers import scalar


@pytest.mark.parametrize('text', ['हाँ, यह मेरी दुकान है।','Yes, this is me.','जी हाँ, मैं ही बोल रही हूँ।'])
def test_identity_only_assent_cannot_confirm_an_order(text):
    assert identity_assent(text)
    assert not confirmation_assent(text)


@pytest.mark.parametrize('text', ['हाँ, आप बात कर सकते हैं।','हाँ, आप बात कर सकती है।','Yes, we can talk.'])
def test_permission_only_assent_cannot_confirm_an_order(text):
    assert permission_assent(text)
    assert not confirmation_assent(text)


@pytest.mark.parametrize('text', ['हाँ, ऑर्डर पक्का कर दीजिए।','हां, अर्डर पक्का कर दीजिए।','जी हाँ, आर्डर पक्का कर दीजिए।'])
def test_explicit_hindi_order_assent_is_bounded(text):
    assert confirmation_assent(text)
    assert not confirmation_assent(text+' लेकिन पंद्रह की जगह बीस कर दें')


@pytest.mark.parametrize('text', ['yes?','no, yes','हाँ ऑर्डर पक्का मत करिए','नहीं, आप बात कर सकते हैं','हाँ, आप बात कर सकते हैं लेकिन बाद में'])
def test_negated_conditional_or_questioning_speech_is_not_assent(text):
    assert not confirmation_assent(text)
    assert not identity_assent(text)
    assert not permission_assent(text)


def test_long_hindi_phrases_keep_separate_identity_permission_and_order_gates(controller):
    token=controller.start_call('TEST-0063',language='Hindi')['token']
    assert controller.turn(token,'हाँ, यह मेरी दुकान है।')['code']=='ASK_PERMISSION'
    assert controller.turn(token,'हाँ, आप बात कर सकते हैं।')['code']=='DISCOVERY'
    controller.turn(token,'पैराशूट 500 मिलीलीटर की 12 बोतलें भेज़्दो')
    summary=controller.turn(token,'summary')
    assert controller.playback_finished(token,SummaryPlayback.model_validate(summary['summary']))
    # Permission to speak does not mean permission to commit the order.
    assert controller.turn(token,'हाँ, आप बात कर सकते हैं।')['code']!='ORDER_CAPTURED'
    assert scalar(controller,'SELECT COUNT(*) FROM orders')==0
    summary=controller.turn(token,'summary')
    assert controller.playback_finished(token,SummaryPlayback.model_validate(summary['summary']))
    assert controller.turn(token,'हाँ, ऑर्डर पक्का कर दीजिए।')['code']=='ORDER_CAPTURED'


@pytest.mark.parametrize('text',[
    'Yes, I am speaking from Malikshmi Market.',
    'Yes, I am speaking from Mahalaxmi Mart.',
    "Yes, I'm speaking from Mahalakshmi Market.",
    'Yes, this is Mahalaxmi Mart.',
    'Yes, you are speaking to Mahalaxmi Mart.',
    "Yes, that's me.", 'Yes, I am the owner.',
])
def test_natural_identity_confirmation_accepts_only_the_bound_account(controller,text):
    token=controller.start_call('TEST-0063')['token']
    reply=controller.turn(token,text)
    assert reply['code']=='ASK_PERMISSION' and reply['verified'] and not reply['permission']
    assert not confirmation_assent(text)
    assert controller.turn(token,'Yes, you can continue.')['code']=='DISCOVERY'
    assert scalar(controller,'SELECT COUNT(*) FROM orders')==0


@pytest.mark.parametrize('text',[
    'Yes, I am speaking from Sharma Traders.',
    'Yes, I am speaking from Mahalaxmi Mart but not the owner.',
    'Yes, I am speaking from Mahalaxmi Mart, send 15 P001.',
    'Yes, this is Mahalaxmi Mart?',
    'Yes, I am speaking from R059.',
    'Yes, I am speaking from Mahalaxmi Mart if you give a discount.',
])
def test_named_identity_conflicts_and_extra_instructions_do_not_verify(controller,text):
    token=controller.start_call('TEST-0063')['token']
    reply=controller.turn(token,text)
    assert not reply['verified'] and not reply['permission']
    assert not confirmation_assent(text)


def test_natural_identity_phrase_cannot_commit_a_read_back_order(controller):
    token=controller.start_call('TEST-0063')['token']
    controller.turn(token,'Yes, I am speaking from Malikshmi Market.')
    controller.turn(token,'Yes, go ahead.')
    controller.turn(token,'Send 10 pieces P001')
    summary=controller.turn(token,'summary')
    assert controller.playback_finished(token,SummaryPlayback.model_validate(summary['summary']))
    assert controller.turn(token,'Yes, I am speaking from Mahalaxmi Mart.')['code']!='ORDER_CAPTURED'
    assert scalar(controller,'SELECT COUNT(*) FROM orders')==0
