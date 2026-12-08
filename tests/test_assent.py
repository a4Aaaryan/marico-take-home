import pytest

from app.assent import confirmation_assent, identity_assent, permission_assent,identity_name_match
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


@pytest.mark.parametrize('text',[
    'Yes, I am from Balaji Provision.',
    'Hello, yes, I am from Balaji Provision.',
    "Hi, yes, I'm from Balaji Provisions.",
    "Hello, yes, we're speaking from Balaji Provision.",
    'Yes, this is Balaji Provision speaking.',
    'Balaji Provisions speaking.',
    'Yes, you are talking to Balaji Provision.',
    'Hello. Yes, I am from Balaji Provision.',
    'Yes, I am the owner of Balaji Provision.',
    'Yes, we are owners of Balaji Provisions.',
    'Yes, of course, I am from Balaji Provision.',
    'Balaji Provisions here.',
])
def test_self_identification_frames_accept_balaji_without_fixed_sentence_matching(controller,text):
    token=controller.start_call('TEST-0042')['token']
    reply=controller.turn(token,text)
    assert reply['code']=='ASK_PERMISSION' and reply['verified'] and not reply['permission']
    assert not confirmation_assent(text)
    assert scalar(controller,'SELECT COUNT(*) FROM orders')==0


@pytest.mark.parametrize('frame',[
    'Hello, yes, I am from {}.', 'Yes, we are speaking from {}.',
    'Yes, this is {} speaking.', '{} speaking.',
])
def test_identity_frames_work_across_every_supplied_shop(controller,frame):
    from app.database import connection
    with connection(controller.engine.database) as conn:
        names=[r[0] for r in conn.execute('SELECT name FROM retailers')]
    assert len(names)==100
    for name in names:
        assert identity_assent(frame.format(name),retailer_name=name),name
        assert not confirmation_assent(frame.format(name))


def test_misheard_name_gets_scoped_clarification_and_a_fresh_yes_can_verify(controller):
    token=controller.start_call('TEST-0042')['token']
    reply=controller.turn(token,'Hello, yes, I am from biology provision.')
    assert reply['code']=='VERIFY_IDENTITY' and not reply['verified']
    assert 'Balaji Provisions' in reply['reply'] and 'say yes' in reply['reply']
    assert reply['cart'] is None and not reply['memories']
    assert controller.turn(token,'Hello, yes.')['code']=='ASK_PERMISSION'
    assert not controller.engine.session_state(token)['permission']


def test_screenshot_correction_is_accepted_after_the_misheard_name(controller):
    token=controller.start_call('TEST-0042')['token']
    controller.turn(token,'Hello, yes, I am from biology provision.')
    assert controller.turn(token,'Yes, I am from Balaji Provision.')['code']=='ASK_PERMISSION'
    assert controller._settings(token)['clarification_failures']==0


@pytest.mark.parametrize('text',[
    'Hello, no, I am from Balaji Provision.',
    'Yes, I am not from Balaji Provision.',
    'Yes, I am from Sharma Traders.',
    'Yes, I am from biology provision.',
    'Yes, I am from Balaji Provision but send 10 P001.',
    'Hello, yes, I am from Balaji Provision?',
    'Yes, I am from Balaji Provision if you give a discount.',
])
def test_greetings_do_not_hide_negative_wrong_named_or_mixed_identity(text):
    assert not identity_assent(text,retailer_name='Balaji Provisions')
    assert not confirmation_assent(text)


def test_identity_clarification_is_bounded_and_creates_no_order(controller):
    token=controller.start_call('TEST-0042')['token']
    for _ in range(2):
        assert controller.turn(token,'Hello, I cannot hear you')['code']=='VERIFY_IDENTITY'
    reply=controller.turn(token,'Hello, I cannot hear you')
    assert reply['code']=='IDENTITY_UNCONFIRMED' and reply['state']=='CLOSED'
    assert not reply['verified'] and not reply['permission']
    assert scalar(controller,'SELECT COUNT(*) FROM orders')==0


@pytest.mark.parametrize('heard,expected',[
    ('Balaajee Provision','Balaji Provisions'),
    ('Bala Jee Provisions','Balaji Provisions'),
    ('Shree Laxmi Stores','Sri Lakshmi Stores'),
    ('Sarma Traders','Sharma Traders'),
    ('Mohamad General Store','Mohammed General Store'),
    ('Krishana Super Stores','Krishna Super Store'),
])
def test_phonetic_name_variations_can_match_without_exact_asr_spelling(heard,expected):
    assert identity_name_match(heard,expected,[expected,'Gupta Traders'])=='phonetic'
    text='Hello, yes, I am from '+heard+'.'
    assert identity_assent(text,retailer_name=expected,known_names=[expected,'Gupta Traders'])
    assert not confirmation_assent(text)


def test_low_similarity_phonetic_candidate_does_not_silently_verify(controller):
    assert identity_name_match('biology provision','Balaji Provisions',['Balaji Provisions'])=='candidate'
    token=controller.start_call('TEST-0042')['token']
    reply=controller.turn(token,'Hello, yes, I am from biology provision.')
    assert 'That sounded like Balaji Provisions' in reply['reply']
    assert not reply['verified'] and not reply['permission']
    assert controller.turn(token,'yes')['code']=='ASK_PERMISSION'


def test_phonetic_name_collision_or_another_known_shop_requires_clarification():
    names=['Balaji Provisions','Balaajee Provisions']
    assert identity_name_match('Balaajee Provision','Balaji Provisions',names)=='conflict'
    assert identity_name_match('Bala Jee Provisions','Balaji Provisions',names)=='candidate'
    assert not identity_assent('Yes, I am from Bala Jee Provisions.',retailer_name=names[0],known_names=names)


@pytest.mark.parametrize('heard', ['Balaji Stores','A2 Mart','Om Provisions','Balaji Provision send 10 P001'])
def test_name_leeway_does_not_drop_business_suffixes_digits_or_extra_clauses(heard):
    assert identity_name_match(heard,'Balaji Provisions',['Balaji Provisions']) not in {'exact','phonetic'}


def test_all_known_other_shop_names_stay_conflicts_with_phonetic_matching(controller):
    from app.database import connection
    with connection(controller.engine.database) as conn:
        names=[r[0] for r in conn.execute('SELECT DISTINCT name FROM retailers')]
    for other in names:
        if other!='Balaji Provisions':
            assert identity_name_match(other,'Balaji Provisions',names)=='conflict'
            assert not identity_assent('Yes, I am from '+other+'.',retailer_name='Balaji Provisions',known_names=names)


def test_phonetic_identity_never_becomes_order_confirmation(controller):
    token=controller.start_call('TEST-0042')['token']
    assert controller.turn(token,'Hello, yes, I am from Balaajee Provision.')['code']=='ASK_PERMISSION'
    controller.turn(token,'yes'); controller.turn(token,'Send 2 pieces P001')
    summary=controller.turn(token,'summary')
    assert controller.playback_finished(token,SummaryPlayback.model_validate(summary['summary']))
    assert controller.turn(token,'Hello, yes, I am from Balaajee Provision.')['code']!='ORDER_CAPTURED'
    assert scalar(controller,'SELECT COUNT(*) FROM orders')==0


def test_numbered_store_names_never_fuzzily_match():
    assert identity_name_match('A2 Mart','A1 Mart')=='none'
    assert identity_name_match('A1 Mart','A1 Mart')=='exact'
