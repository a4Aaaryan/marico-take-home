"""Focused offline checks for language choice, consent and review binding."""
import pytest

from app.contracts import SummaryPlayback
from app.providers import ProviderUnavailable
from app.agent_tools import declarations,TURN_LANGUAGE_FIELDS
from tests.test_multilingual import multi,contact,access,native_draft
from tests.test_agent import call,say
from tests.conversation_helpers import scalar


def language(name,basis='retain',only=False):
    return dict(reply_language=name,language_basis=basis,language_only=only)


def reply(text,name,basis='retain',only=False):
    return call('respond',text=text,claims=[],**language(name,basis,only))


def test_explicit_switch_is_one_request_and_never_discussion_permission(multi):
    c,m,s=multi; token=c.start_call('TEST-0063')['token']
    say(c,m,token,'Yes, I run this shop.',[call('update_call_access',identity='confirmed')],'May we discuss your needs?')
    result=say(c,m,token,'I would like to talk in English.',
        [reply('Of course. May we discuss your shop needs now?','English','explicit_request',True)])
    assert result['language']=='English' and result['preferred_language']=='Hindi'
    assert result['state']=='PERMISSION' and not result['permission']
    assert result['dialogue']['request_attempts']==1 and not result['dialogue']['tools']
    # Even an erroneous access action cannot act on a language-only decision.
    result=say(c,m,token,'Please use Hindi.',
        [call('update_call_access',permission='granted',**language('Hindi','explicit_request',True))],
        [reply('क्या हम आपकी दुकान की ज़रूरतों पर बात कर सकते हैं?','Hindi',only=True)])
    assert result['language']=='Hindi' and not result['permission']
    assert result['dialogue']['tools'][0]['code']=='LANGUAGE_ONLY_TURN'
    # Independently labelled language preference cannot grant consent either.
    result=say(c,m,token,'I want to talk in English.',
        [call('update_call_access',permission='granted',permission_source='language_preference',**language('English','explicit_request'))],
        [reply('May we discuss your shop needs?','English')])
    assert not result['permission'] and result['dialogue']['tools'][0]['code']=='PERMISSION_SOURCE_REQUIRED'


def test_substantial_hindi_order_switches_before_edit_and_short_ack_retains_it(multi):
    c,m,s=multi; token=c.start_call('TEST-0063',language='English')['token']; access(c,m,token)
    result=say(c,m,token,'मैं Saffola Gold 1 litre के दस packs चाहूँगा।',
        [call('edit_cart',operation='set',product='Saffola Gold 1 litre',quantity=10,
            quantity_expression='दस',evidence='Saffola Gold 1 litre के दस packs',**language('Hindi','substantial_utterance'))],
        [reply('दस पैक जोड़ दिए हैं। और क्या चाहिए?','Hindi')])
    assert result['language']=='Hindi' and result['cart']['lines'][0]['quantity']==10
    assert result['dialogue']['request_attempts']==3  # edit, response, required commercial verification
    result=say(c,m,token,'इतना काफी है अभी के लिए।',[reply('क्या पूरा ऑर्डर पढ़कर सुनाऊँ?','Hindi','substantial_utterance')])
    assert result['language']=='Hindi'
    m.queue=[[reply('ठीक है।','Hindi')]]
    result=c.turn(token,'Okay.',detected_language='en-IN',language_probability=0.999)
    assert result['language']=='Hindi' and result['detected_language']=='English'


def test_response_language_rebuilds_exact_financial_review_before_approval(multi):
    c,m,s=multi; token=c.start_call(contact(c,'Tamil'),language='English')['token']; access(c,m,token); native_draft(c,m,token)
    old=say(c,m,token,'Review the order.',[call('prepare_order_summary')])
    old_event=SummaryPlayback.model_validate(old['summary']); assert c.engine.review_displayed(token,old_event)
    result=say(c,m,token,'தமிழில் சொல்லுங்கள்.',[reply('தமிழில் சொல்கிறேன்.','Tamil','explicit_request',True)])
    assert result['code']=='CORRECTED_SUMMARY' and result['language']=='Tamil'
    assert result['cart']==old['cart'] and result['summary']!=old['summary']
    assert not c.engine.review_displayed(token,old_event) and scalar(c,'SELECT COUNT(*) FROM orders')==0
    assert 'INR 1680.00' in result['reply'] and result['state']=='SUMMARY_PLAYING'


@pytest.mark.parametrize('failure',[ProviderUnavailable('GEMINI_HTTP_503'),RuntimeError('Scripted response failure')])
def test_failed_language_only_wording_has_authoritative_ack_and_keeps_permission_question(multi,failure):
    c,m,s=multi; token=c.start_call('TEST-0063')['token']
    say(c,m,token,'I run this shop.',[call('update_call_access',identity='confirmed')],'May we discuss your shop needs?')
    result=say(c,m,token,'Please use English.',
        [call('set_language',language='English',**language('English','explicit_request',True))],failure)
    assert result['code']=='LANGUAGE_CHANGED' and 'continue in English' in result['reply']
    assert result['state']=='PERMISSION' and not result['permission']
    assert result['dialogue']['backend_reason']=='language_change_acknowledgement'
    assert scalar(c,'SELECT COUNT(*) FROM orders')==0


def test_live_declarations_require_turn_language_and_separate_permission_source():
    for tool in declarations():
        assert TURN_LANGUAGE_FIELDS<=set(tool['parameters']['required'])
        if tool['name']=='update_call_access': assert 'permission_source' in tool['parameters']['required']
        if tool['name']=='respond':
            assert not TURN_LANGUAGE_FIELDS.intersection(tool['parameters']['properties']['commercial_claims']['items']['properties'])
