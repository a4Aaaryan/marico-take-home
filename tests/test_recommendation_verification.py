"""Small offline checks from call review (5), not live semantic acceptance."""
import json
from pathlib import Path

import pytest

from app.agent_reply import reply_facts
from app.agent_verification import REPLY_TOOL, reply_evidence, verify_reply
from app.providers import ProviderUnavailable
from tests.test_agent import agent_call,call,ready,say
from tests.conversation_helpers import scalar

SOURCE=json.loads((Path(__file__).parent/'data/recommendation_review_5.json').read_text(encoding='utf-8'))


def test_cached_sachet_and_nested_access_evidence_survive_compaction(agent_call):
    c,m,token=agent_call; ready(c,m,token)
    product=next(p for p in c.engine.catalogue(token) if p['sku_id']=='P011')
    assert product['selling_unit']=='sachet' and product['billing_price_paise']==1600
    facts=[{'discussed_products':[product]},{'session':{'discussed_products':[product]}}]
    payload=reply_evidence(SOURCE['turns'][0]['rejected_replies'][0]['text'],reply_facts(facts),facts,c.engine.session_state(token),{})
    assert len(payload['catalogue_results'])==1
    assert payload['catalogue_results'][0]['selling_unit']=='sachet'
    assert payload['catalogue_results'][0]['billing_price_paise']==1600


def test_reply_decision_comes_from_concrete_violations_never_positive_prose():
    candidate=SOURCE['turns'][1]['rejected_replies'][0]['text']
    detail=SOURCE['turns'][1]['verification'][0]['detail']
    def request_for(args):
        return lambda *a: {'parts':[call('check_reply',**args)]}
    state={'state':'DISCOVERY','verified':True,'permission':True}
    assert set(REPLY_TOOL['parameters']['properties'])=={'assessment','violations'}
    result=verify_reply(request_for({'assessment':detail,'violations':[]}),candidate,reply_facts([]),[],state)
    assert result['supported']
    # An explanation saying "supported" never overrides a concrete blocker.
    with pytest.raises(ProviderUnavailable) as rejected:
        verify_reply(request_for({'assessment':detail,'violations':[{'claim':candidate,
            'reason':'unsupported_value','detail':detail}]}),candidate,reply_facts([]),[],state)
    assert rejected.value.code=='REPLY_VERIFICATION_REJECTED'
    with pytest.raises(ProviderUnavailable) as malformed:
        verify_reply(request_for({'supported':False,'reason':'unsupported_value','detail':detail}),candidate,reply_facts([]),[],state)
    assert malformed.value.code=='VERIFICATION_INCOMPLETE'
    with pytest.raises(ProviderUnavailable):
        verify_reply(request_for({'assessment':detail,'violations':[{'claim':'Not in this answer',
            'reason':'unsupported_value','detail':detail}]}),candidate,reply_facts([]),[],state)


def test_original_recommendation_rejections_repair_with_detail_then_deliver_facts(agent_call):
    c,m,token=agent_call; c._switch_language(token,'English'); ready(c,m,token)
    source=SOURCE['turns'][1]
    replies=[r['text'] for r in source['rejected_replies']]
    m.verifier_queue=[{'assessment':verdict['detail'],'violations':[{'claim':text,
        'reason':verdict['verdict_reason'],'detail':verdict['detail']}]} for text,verdict in zip(replies,source['verification'])]
    result=say(c,m,token,source['retailer'],[call('get_products',queries=[
        'Nihar Naturals Coconut Oil 200 ml','Parachute Hair Cream 100 g','Saffola Active 1 litre'])],replies[0],replies[1])
    assert result['code']=='CATALOGUE_RECOVERY' and result['state']=='DISCOVERY'
    assert '76.00' in result['reply'] and '156.00' in result['reply']
    assert all(word not in result['reply'].lower() for word in ('draft','approval','could not verify'))
    assert result['dialogue']['backend_reason']=='authoritative_catalogue_recovery'
    assert result['dialogue']['request_attempts']==5 and result['cart']['lines']==[]
    assert scalar(c,'SELECT COUNT(*) FROM orders')==0
    # Repair gets the actual finding, rather than only "unsupported_value".
    repair=m.seen[-2][-1]['parts'][0]['functionResponse']['response']
    assert repair['verification_detail']['detail']==source['verification'][0]['detail']
    assert repair['verification_detail']['violations'][0]['claim']==replies[0]
    assert all(p.get('selling_unit') for p in repair['catalogue_evidence'])


def test_generic_verification_recovery_does_not_invent_a_draft_or_approval(agent_call):
    c,m,token=agent_call
    c._switch_language(token,'English')
    result=c._agent_unavailable(token,'REPLY_VERIFICATION_REJECTED',{})
    assert 'last question' in result['reply'] and 'draft' not in result['reply'] and 'approval' not in result['reply']
    from app.localization import MESSAGES
    for messages in MESSAGES.values():
        assert '{items}' in messages['catalogue_recovery'] and messages['verification']
