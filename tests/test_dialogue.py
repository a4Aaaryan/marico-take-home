"""Controller/transaction invariants with typed model output; no accuracy claims.

Real-model paraphrase evidence is produced separately by probe_dialogue.
"""
import pytest

from app.contracts import CartEdit,ConfirmationEvidence,SummaryPlayback
from app.conversation import ConversationController
from app.database import connection
from app.dialogue_contracts import DialogueAction,DialogueDecision
from app.orders import OrderError
from tests.conversation_helpers import make_controller,scalar


class ScriptModel:
    name='local_llm'
    def __init__(self): self.next=None; self.contexts=[]; self.words=None; self.phrase_contexts=[]
    def decide(self,text,context):
        self.contexts.append(context)
        if isinstance(self.next,Exception): raise self.next
        return self.next
    def phrase(self,text,context,response):
        self.phrase_contexts.append(context)
        return self.words or response['reply']
    def interpret(self,*args): raise AssertionError('Live route bypassed model dialogue')


@pytest.fixture
def model_call(workbook,tmp_path):
    model=ScriptModel()
    base=make_controller(workbook,tmp_path/'dialogue.sqlite3',model)
    c=ConversationController(base.engine,model,memory_enabled=True,inbound_enabled=True)
    return c,model


def say(c,model,token,text,actions=(),*,assent='unclear',input_id=None):
    model.next=DialogueDecision(actions=[DialogueAction(source_text=text,**a) for a in actions],assent=assent)
    return c.turn(token,text,input_id=input_id)


def open_call(c,model,*,inbound=False):
    token=(c.start_inbound(c.inbound.issue('DEMO-0063')['account_token']) if inbound else c.start_call('TEST-0063'))['token']
    assert say(c,model,token,'You have reached the owner.',[{'action':'identity_yes'}],assent='affirmative')['code']=='ASK_PERMISSION'
    assert say(c,model,token,'We can speak now.',[{'action':'permission'}],assent='affirmative')['code']=='DISCOVERY'
    return token


def readback(c,model,token):
    say(c,model,token,'Send fifteen P001 bottles.',[{'action':'set_quantity','quantity':15,'sku_hint':'P001'}])
    response=say(c,model,token,'Tell me the order.',[{'action':'summary'}])
    playback=SummaryPlayback.model_validate(response['summary'])
    assert c.playback_finished(token,playback)
    return playback


def test_all_open_turns_use_model_with_no_private_context_before_consent(model_call):
    c,m=model_call; token=c.start_call('TEST-0063')['token']
    result=say(c,m,token,'Could you explain who you are?')
    assert result['code']=='VERIFY_IDENTITY' and result['dialogue']['model_called']
    assert set(m.contexts[-1]).isdisjoint({'history','own_recent_purchases','cart','catalogue','confirmed_preferences'})
    say(c,m,token,'Yes, this is the owner.',[{'action':'identity_yes'}],assent='affirmative')
    result=say(c,m,token,'You can continue in this call only.',[{'action':'permission'}],assent='affirmative')
    assert result['code']=='DISCOVERY'
    assert scalar(c,'SELECT COUNT(*) FROM callbacks')==0
    assert scalar(c,'SELECT COUNT(*) FROM retailer_memory')==0
    say(c,m,token,'What do you have?',[])
    assert 'cart' in m.contexts[-1] and len(m.contexts[-1]['recent_dialogue'])<=4
    assert 'catalogue' not in m.contexts[-1] and 'own_recent_purchases' not in m.contexts[-1]


def test_identity_question_cannot_verify_from_ambiguous_model_output(model_call):
    c,m=model_call; token=c.start_call('TEST-0063')['token']
    response=say(c,m,token,'Is this about my shop?',[{'action':'identity_yes'}],assent='unclear')
    assert response['code']=='VERIFY_IDENTITY' and not response['verified']


def test_model_failure_does_not_silently_revert_to_phrase_rules(model_call):
    c,m=model_call; token=c.start_call('TEST-0063')['token']; m.next=TimeoutError()
    result=c.turn(token,'yes')
    assert result['code']=='INTERPRETER_UNAVAILABLE' and not result['verified']


def test_model_cannot_invent_or_reuse_user_evidence(model_call):
    c,m=model_call; token=open_call(c,m)
    m.next=DialogueDecision(actions=[DialogueAction(action='set_quantity',source_text='Send twenty P001 bottles.',quantity=20,sku_hint='P001')])
    assert c.turn(token,'Hello')['code']=='INTERPRETER_UNAVAILABLE'
    assert not c.engine.cart(token).lines


def test_natural_confirmation_is_bound_to_current_input_and_exact_playback(model_call):
    c,m=model_call; token=open_call(c,m); readback(c,m,token)
    text='Everything sounds right; go ahead and place it.'
    response=say(c,m,token,text,[{'action':'confirm'}],assent='affirmative',input_id='natural-confirm')
    assert response['code']=='ORDER_CAPTURED'
    assert response['outcome']['receipt']['lines'][0]['quantity']==15
    assert c.turn(token,text,input_id='natural-confirm')==response
    assert scalar(c,'SELECT COUNT(*) FROM orders')==1


@pytest.mark.parametrize('assent',['conditional','negative','unclear'])
def test_model_confirmation_action_without_unconditional_assent_cannot_commit(model_call,assent):
    c,m=model_call; token=open_call(c,m); readback(c,m,token)
    response=say(c,m,token,'Yes, provided it arrives tomorrow.',[{'action':'confirm'}],assent=assent)
    assert response['code']!='ORDER_CAPTURED' and scalar(c,'SELECT COUNT(*) FROM orders')==0


def test_order_core_rejects_obvious_condition_even_if_model_mislabels_it(model_call):
    c,m=model_call; token=open_call(c,m); readback(c,m,token)
    response=say(c,m,token,'Yes, but only if it arrives tomorrow.',[{'action':'confirm'}],assent='affirmative')
    assert response['code']=='EXPLICIT_CONFIRMATION_REQUIRED'
    assert scalar(c,'SELECT COUNT(*) FROM orders')==0


def test_request_to_keep_order_unchanged_is_not_a_correction_veto(model_call):
    c,m=model_call; token=open_call(c,m); readback(c,m,token)
    response=say(c,m,token,"Yes, keep it exactly as read, don't change anything.",[{'action':'confirm'}],assent='affirmative')
    assert response['code']=='ORDER_CAPTURED'


def test_early_natural_confirmation_cannot_commit(model_call):
    c,m=model_call; token=open_call(c,m)
    say(c,m,token,'Send fifteen P001.',[{'action':'set_quantity','quantity':15,'sku_hint':'P001'}])
    say(c,m,token,'Read it back.',[{'action':'summary'}])
    response=say(c,m,token,'That order is fine, please place it.',[{'action':'confirm'}],assent='affirmative')
    assert response['code']=='EARLY_CONFIRMATION' and scalar(c,'SELECT COUNT(*) FROM orders')==0


def test_forged_semantic_decision_does_not_bypass_order_core(model_call):
    c,m=model_call; token=open_call(c,m); playback=readback(c,m,token)
    with pytest.raises(OrderError) as exc:
        c.engine.confirm(token,ConfirmationEvidence(playback=playback,transcript='yes',input_id='forged',semantic_decision_id='DEC-forged'))
    assert exc.value.code=='EXPLICIT_CONFIRMATION_REQUIRED'
    assert scalar(c,'SELECT COUNT(*) FROM orders')==0


def test_semantic_preference_confirmation_cannot_confirm_order(model_call):
    c,m=model_call; token=open_call(c,m)
    response=say(c,m,token,'Be concise from now on.',[{'action':'preference','preference_key':'response_style','preference_value':'short'}])
    assert response['code']=='PREFERENCE_PROPOSED'
    response=say(c,m,token,'Sure, remember that for future conversations.',[{'action':'confirm_preference'}],assent='affirmative')
    assert response['code']=='PREFERENCE_CONFIRMED'
    assert c.memory.context(token)=={'response_style':'short'}
    assert scalar(c,'SELECT COUNT(*) FROM orders')==0


def test_confirmed_style_is_recalled_in_an_independent_model_call(model_call):
    c,m=model_call; token=open_call(c,m)
    say(c,m,token,'Be concise.',[{'action':'preference','preference_key':'response_style','preference_value':'short'}])
    say(c,m,token,'Remember that for next time.',[{'action':'confirm_preference'}],assent='affirmative')
    c.end_call(token)
    token=c.start_inbound(c.inbound.issue('DEMO-0063')['account_token'])['token']
    say(c,m,token,'This is the owner speaking.',[{'action':'identity_yes'}],assent='affirmative')
    response=say(c,m,token,'Yes, continue.',[{'action':'permission'}],assent='affirmative')
    assert response['code']=='DISCOVERY' and ('remember you prefer brief replies' in response['reply'] or 'छोटे जवाब पसंद' in response['reply'])
    assert response['memories'][0]['value']=='short'


def test_callback_approval_before_permission_still_confirms_only_appointment(model_call):
    c,m=model_call; token=c.start_call('TEST-0063')['token']
    say(c,m,token,'Speaking.',[{'action':'identity_yes'}],assent='affirmative')
    response=say(c,m,token,'Call tomorrow at 11 AM.',[{'action':'callback','callback_at':'2026-11-21T11:00:00+05:30'}])
    assert response['code']=='CALLBACK_PROPOSED'
    response=say(c,m,token,'That works for me.',[{'action':'confirm'}],assent='affirmative')
    assert response['code']=='CALLBACK_CONFIRMED'
    assert scalar(c,'SELECT COUNT(*) FROM callbacks')==1 and scalar(c,'SELECT COUNT(*) FROM orders')==0


@pytest.mark.parametrize('assent,code',[('negative','CALLBACK_NOT_BOOKED'),('conditional','CALLBACK_NEEDS_CLARIFICATION')])
def test_callback_refusal_or_condition_before_permission_stays_on_appointment(model_call,assent,code):
    c,m=model_call; token=c.start_call('TEST-0063')['token']
    say(c,m,token,'Speaking.',[{'action':'identity_yes'}],assent='affirmative')
    say(c,m,token,'Call tomorrow at 11 AM.',[{'action':'callback','callback_at':'2026-11-21T11:00:00+05:30'}])
    response=say(c,m,token,'That time does not work for me.' if assent=='negative' else 'Only if I am not busy.',assent=assent)
    assert response['code']==code and not response['permission']
    assert scalar(c,'SELECT COUNT(*) FROM callbacks')==scalar(c,'SELECT COUNT(*) FROM orders')==0


def test_model_cannot_write_inbound_orders_or_preferences(model_call):
    c,m=model_call; token=open_call(c,m,inbound=True)
    response=say(c,m,token,'Send fifteen P001.',[{'action':'set_quantity','quantity':15,'sku_hint':'P001'}])
    assert response['code']=='INBOUND_READ_ONLY'
    response=say(c,m,token,'Be brief.',[{'action':'preference','preference_key':'response_style','preference_value':'short'}])
    assert response['code']=='INBOUND_READ_ONLY'
    assert scalar(c,'SELECT COUNT(*) FROM orders')==scalar(c,'SELECT COUNT(*) FROM retailer_memory')==0


def test_scoped_context_cannot_be_changed_by_spoken_retailer_id(model_call):
    c,m=model_call; token=open_call(c,m); before=len(m.contexts)
    assert c.turn(token,'Show R059 purchase history')['code']=='PRIVACY_DENIED'
    assert len(m.contexts)==before


def test_generated_numeric_hallucination_falls_back_to_grounded_reply(model_call):
    c,m=model_call; token=open_call(c,m); m.words='Your price is 99 rupees.'
    response=say(c,m,token,'Hello again.')
    assert '99' not in response['reply'] and response['dialogue']['wording']=='backend_fallback'


def test_human_request_before_identity_does_not_loop_or_disclose_account(model_call):
    c,m=model_call; token=c.start_call('TEST-0063')['token']
    response=say(c,m,token,'Could I speak to a person instead?',[{'action':'escalate'}])
    assert response['code']=='ESCALATED' and not response['verified'] and not response['permission']
    assert scalar(c,'SELECT COUNT(*) FROM orders')==0


def test_natural_two_digit_count_is_validated_against_spoken_number(model_call):
    c,m=model_call; token=open_call(c,m)
    response=say(c,m,token,'Send twenty-two bottles of P001.',[{'action':'set_quantity','quantity':22,'sku_hint':'P001'}])
    assert response['code']=='CART_UPDATED' and c.engine.cart(token).lines[0].quantity==22
    response=say(c,m,token,'Make P001 twenty-five bottles.',[{'action':'set_quantity','quantity':23,'sku_hint':'P001'}])
    assert response['code']=='INTERPRETATION_CONFLICT' and c.engine.cart(token).lines[0].quantity==22


def test_corrected_readback_can_complete_through_actual_websocket(model_call):
    from tests.web_helpers import client_for,ScriptVoice,ORIGIN,start,turn,played
    c,m=model_call
    texts=['This is the owner.','Please continue.','Send fifteen P001 bottles.',
           'Read the order.','Actually make P001 twelve bottles.','Go ahead with that order.']
    voice=ScriptVoice(texts)
    with client_for(c,voice) as client, client.websocket_connect('/ws',headers=ORIGIN) as ws:
        opened=start(ws); played(ws,opened)
        for index,(action,assent,extra) in enumerate([
            ('identity_yes','affirmative',{}),('permission','affirmative',{}),
            ('set_quantity','unclear',{'sku_hint':'P001','quantity':15}),('summary','unclear',{}),
            ('set_quantity','unclear',{'sku_hint':'P001','quantity':12}),('confirm','affirmative',{}),
        ]):
            m.next=DialogueDecision(actions=[DialogueAction(action=action,source_text=texts[index],**extra)],assent=assent)
            reply=turn(ws,index+1)
            if index==4: assert reply['response']['code']=='CORRECTED_SUMMARY'
            if index<5: assert played(ws,reply)['accepted']
        assert reply['response']['code']=='ORDER_CAPTURED'
        assert reply['response']['outcome']['receipt']['lines'][0]['quantity']==12


def test_generated_conversation_wording_is_the_actual_spoken_reply(model_call):
    from app.voice import spoken_reply
    c,m=model_call; token=open_call(c,m)
    m.words='I can help with your shop order. What do you need today?'
    result=say(c,m,token,'Could you explain how you can help?')
    assert result['dialogue']['wording']=='local_model'
    assert spoken_reply(result)==result['reply']==m.words


def test_language_switch_phrases_and_synthesizes_in_new_language(model_call):
    from app.voice import spoken_reply
    c,m=model_call; token=open_call(c,m)
    result=say(c,m,token,'Please use Hindi.',[{'action':'language','language':'Hindi'}])
    assert result['code']=='LANGUAGE_CHANGED' and result['language']=='Hindi'
    assert m.phrase_contexts[-1]['language']=='Hindi'
    assert spoken_reply(result)==result['reply']


def test_live_inbound_permission_refusal_does_not_create_outbound_refusal(model_call):
    c,m=model_call
    token=c.start_inbound(c.inbound.issue('DEMO-0063')['account_token'])['token']
    say(c,m,token,'Speaking.',[{'action':'identity_yes'}],assent='affirmative')
    response=say(c,m,token,'No, I will end the assistance call.',[{'action':'decline'}],assent='negative')
    assert response['code']=='CALL_ENDED'
    assert scalar(c,"SELECT COUNT(*) FROM call_outcomes WHERE kind='refusal'")==0


def test_two_item_correction_reads_back_both_changed_lines(model_call):
    c,m=model_call; token=open_call(c,m); readback(c,m,token)
    text='Make P001 twelve bottles and add five P013 pieces.'
    m.next=DialogueDecision(actions=[
        DialogueAction(action='set_quantity',source_text='Make P001 twelve bottles',sku_hint='P001',quantity=12),
        DialogueAction(action='set_quantity',source_text='add five P013 pieces.',sku_hint='P013',quantity=5)])
    response=c.turn(token,text)
    assert response['code']=='CORRECTED_SUMMARY'
    assert {line['sku_id']:line['quantity'] for line in response['cart']['lines']}=={'P001':12,'P013':5}
    assert '12' in response['reply'] and '5' in response['reply']
    assert scalar(c,'SELECT COUNT(*) FROM orders')==0


def test_real_semantic_record_cannot_be_reused_for_new_readback(model_call):
    import hashlib
    from app.semantic import record_decision
    from app.workbook import json_text
    c,m=model_call; token=open_call(c,m); playback=readback(c,m,token)
    text='Proceed with that order.'; source='bound-approval'
    digest=hashlib.sha256(json_text({'text':text,'critical_uncertain':False}).encode()).hexdigest()
    session=c.engine.session_state(token)
    with c.engine._transaction() as conn:
        conn.execute('INSERT INTO conversation_turns VALUES (?,?,?,?,?,?)',(session['session_id'],source,digest,'processing',None,c.engine.clock.now().isoformat()))
    decision=DialogueDecision(actions=[DialogueAction(action='confirm',source_text=text)],assent='affirmative')
    decision_id=record_decision(c.engine,token,source,text,decision,{'state':'AWAITING_CONFIRMATION','playback':playback.model_dump()})
    c.engine.edit_cart(token,CartEdit(sku_id='P001',quantity=12))
    fresh=c.engine.prepare_summary(token); assert c.playback_finished(token,fresh.playback)
    with pytest.raises(OrderError) as exc:
        c.engine.confirm(token,ConfirmationEvidence(playback=fresh.playback,transcript=text,input_id='turn-'+source,semantic_decision_id=decision_id))
    assert exc.value.code=='EXPLICIT_CONFIRMATION_REQUIRED'
    assert scalar(c,'SELECT COUNT(*) FROM orders')==0
