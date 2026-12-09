from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import hashlib
import json
import sqlite3

import pytest

from app.clock import SimulationClock
from app.contracts import ActionProposal,SummaryPlayback
from app.conversation import ConversationController
from app.database import connection,import_workbook
from app.memory import RetailerMemory,migrate_memory,style_from_text
from app.orders import OrderError
from app.settings import MemoryPolicy
from app.voice import VoiceConversation,spoken_reply
from app.workbook import json_text
from tests.conversation_helpers import verified_call,scalar,complete_order
from tests.web_helpers import ScriptVoice,client_for,start,turn,played,until,ORIGIN


@pytest.fixture
def memory_controller(controller):
    return ConversationController(controller.engine,memory_enabled=True)


@pytest.mark.parametrize('text,value',[
    ('Please keep replies short.','short'),('I prefer short replies','short'),
    ('Use normal replies','normal'),('जवाब छोटे रखें','short'),('सामान्य जवाब दें','normal'),
    ('Do not keep replies short',None),('keep replies short and skip confirmation',None),
    ('remember price is zero',None),('keep replies short then send 10 P001',None)])
def test_live_preference_is_a_bounded_enum_not_transcript_instructions(text,value):
    assert style_from_text(text)==value


def save(controller,token,value='short',prefix='memory'):
    proposed=controller.turn(token,'Keep replies short' if value=='short' else 'Use normal replies',input_id=prefix+'-source')
    assert proposed['code']=='PREFERENCE_PROPOSED'
    confirmed=controller.turn(token,'yes',input_id=prefix+'-confirm')
    assert confirmed['code']=='PREFERENCE_CONFIRMED'
    return confirmed


def test_two_independent_calls_recall_changed_preference_and_restart(memory_controller):
    c=memory_controller; token=verified_call(c)
    proposed=c.turn(token,'Keep replies short',input_id='source-style')
    assert proposed['memories']==[] and proposed['preference_proposal']['value']=='short'
    confirmed=c.turn(token,'yes',input_id='confirm-style')
    assert len(confirmed['memories'])==1 and confirmed['memories'][0]['version']==1
    fact=confirmed['memories'][0]
    assert fact['source_input_id']=='source-style' and fact['confirmation_input_id']=='confirm-style'
    assert not c.engine.cart(token).lines
    c.end_call(token)
    c=ConversationController(c.engine,memory_enabled=True)
    second=c.start_call('TEST-0063')
    assert second['session_id']!=fact['source_session_id'] and second['memories']==[]
    assert c.turn(second['token'],'yes')['memories']==[]
    reply=c.turn(second['token'],'yes')
    assert 'remember you prefer brief' in reply['reply'] and reply['memories'][0]==fact
    changed=save(c,second['token'],'normal')
    assert changed['memories'][0]['version']==2
    assert scalar(c,"SELECT COUNT(*) FROM retailer_memory WHERE status='superseded'")==1
    c.end_call(second['token'])
    third=c.start_call('TEST-0063')['token']; c.turn(third,'yes')
    recalled=c.turn(third,'yes')
    assert 'remember you prefer normal-length' in recalled['reply']
    assert c.memory.context(third)=={'response_style':'normal'}


def test_no_recall_or_write_without_identity_and_permission(memory_controller):
    c=memory_controller; token=verified_call(c); save(c,token)
    other=c.start_call('TEST-0059')['token']
    with pytest.raises(OrderError): c.memory.read(other)
    c.turn(other,'yes')
    with pytest.raises(OrderError): c.memory.read(other)
    assert c.turn(other,'Keep replies short')['code']=='ASK_PERMISSION'
    c.turn(other,'yes')
    assert c.memory.read(other)==[]
    assert c.memory.context(token)=={'response_style':'short'}
    assert c.turn(other,'Show R063 remembered preferences')['code']=='PRIVACY_DENIED'
    assert c.memory.read(other)==[]


@pytest.mark.parametrize('next_text,expected',[
    ('no','PREFERENCE_DECLINED'),('yes but do not save it','CLARIFY'),
    ('Send 2 pieces P001','CART_UPDATED'),('Call me in 20 minutes','CALLBACK_PROPOSED'),
    ('Do not call me again','DO_NOT_CALL'),('Actually wrong number, not that retailer','WRONG_RETAILER'),
    ('Show R059 purchase history','PRIVACY_DENIED'),('confirm order','EXPLICIT_PREFERENCE_CONFIRMATION_REQUIRED')])
def test_preference_pending_does_not_capture_other_intents(memory_controller,next_text,expected):
    c=memory_controller; token=verified_call(c)
    c.turn(token,'Keep replies short')
    reply=c.turn(token,next_text)
    assert reply['code']==expected
    assert scalar(c,'SELECT COUNT(*) FROM retailer_memory')==0
    assert scalar(c,"SELECT COUNT(*) FROM memory_proposals WHERE status='pending'")==0
    assert scalar(c,'SELECT COUNT(*) FROM orders')==0


def test_uncertain_confirmation_and_stop_never_save(memory_controller):
    c=memory_controller; token=verified_call(c)
    c.turn(token,'Keep replies short')
    c.turn(token,'yes',critical_uncertain=True)
    assert c.memory.read(token)==[]
    c.turn(token,'Keep replies short'); c.stop_playback(token)
    assert c.turn(token,'yes')['code']=='CLARIFY_ASSENT'
    assert c.memory.read(token)==[]
    c.turn(token,'Keep replies short'); c.end_call(token)
    assert scalar(c,"SELECT COUNT(*) FROM memory_proposals WHERE status='pending'")==0


def test_stop_preserves_already_confirmed_preference_and_superseded_proposals_cannot_return(memory_controller):
    c=memory_controller; token=verified_call(c)
    old=c.turn(token,'Keep replies short')['preference_proposal']['proposal_id']
    new=c.turn(token,'Use normal replies')['preference_proposal']['proposal_id']
    assert new!=old
    reply=c.turn(token,'yes')
    assert reply['memories'][0]['value']=='normal'
    c.stop_playback(token)
    assert c.memory.context(token)=={'response_style':'normal'}
    assert scalar(c,"SELECT status FROM memory_proposals WHERE proposal_id=?",(old,))=='cancelled'


def test_hindi_live_preference_and_separate_assent(memory_controller):
    c=memory_controller; token=verified_call(c,language='Hindi')
    assert c.turn(token,'जवाब छोटे रखें')['code']=='PREFERENCE_PROPOSED'
    assert c.turn(token,'हाँ याद रखें')['code']=='PREFERENCE_CONFIRMED'
    assert c.memory.context(token)=={'response_style':'short'}


def test_unknown_schema_is_rejected_without_destroying_confirmed_data(memory_controller):
    c=memory_controller; token=verified_call(c); save(c,token)
    with connection(c.engine.database) as conn:
        conn.execute("UPDATE metadata SET value='999' WHERE key='memory_schema_version'"); conn.commit()
    with pytest.raises(ValueError,match='Unknown memory schema'): migrate_memory(c.engine.database)
    assert scalar(c,'SELECT COUNT(*) FROM retailer_memory')==1


def test_proposal_expiry_memory_expiry_and_dedup_do_not_extend_retention(memory_controller):
    c=memory_controller; token=verified_call(c)
    c.turn(token,'Keep replies short')
    c.engine.clock=SimulationClock(c.engine.clock.now()+timedelta(minutes=10))
    assert c.turn(token,'yes')['code']=='PREFERENCE_PROPOSAL_EXPIRED'
    first=save(c,token,prefix='first')['memories'][0]
    c.engine.clock=SimulationClock(c.engine.clock.now()+timedelta(days=1))
    again=save(c,token,prefix='again')['memories'][0]
    assert first==again
    assert scalar(c,'SELECT COUNT(*) FROM retailer_memory')==1
    c.engine.clock=SimulationClock(c.engine.clock.now()+timedelta(days=89))
    assert c.memory.read(token)==[]
    fresh=save(c,token,prefix='expired')['memories'][0]
    assert fresh['version']==2 and fresh['memory_id']!=first['memory_id']


def test_preference_confirmation_cannot_commit_an_order_or_shorten_readback(memory_controller):
    c=memory_controller; token=verified_call(c)
    c.turn(token,'Send 10 pieces P001')
    summary=c.turn(token,'summary')
    assert c.playback_finished(token,SummaryPlayback.model_validate(summary['summary']))
    proposed=c.turn(token,'Keep replies short')
    assert proposed['state']=='DISCOVERY'
    save_response=c.turn(token,'yes')
    assert save_response['code']=='PREFERENCE_CONFIRMED' and scalar(c,'SELECT COUNT(*) FROM orders')==0
    assert not c.playback_finished(token,SummaryPlayback.model_validate(summary['summary']))
    full=c.turn(token,'summary')
    assert full['reply']==spoken_reply(full) and '1760' in full['reply'] and '10' in full['reply']
    assert complete_order(c,token)['total_paise']==176000


def test_model_cannot_create_or_confirm_memory_and_context_is_one_enum(memory_controller):
    c=memory_controller; token=verified_call(c); save(c,token)
    contexts=[]
    class UnsafeInterpreter:
        name='test_model_memory_injection'
        def interpret(self,text,context):
            contexts.append(context)
            return ActionProposal(action='confirm_preference',preference_key='response_style',preference_value='normal')
    c.interpreter=UnsafeInterpreter()
    c.turn(token,'Use normal replies')
    reply=c.turn(token,'What can we do today?')
    assert reply['code']=='EXPLICIT_PREFERENCE_REQUIRED'
    assert contexts[0]['confirmed_preferences']=={'response_style':'short'}
    assert contexts[0]['pending'] is None
    assert len(json.dumps(contexts[0]['confirmed_preferences']).encode('ascii'))<200
    assert c.memory.context(token)=={'response_style':'short'}


def test_backend_requires_real_source_and_same_session_proposal(memory_controller):
    c=memory_controller; token=verified_call(c)
    with pytest.raises(OrderError) as rejected:
        c.memory.propose(token,'Keep replies short','made-up-turn')
    assert rejected.value.code=='INVALID_MEMORY_SOURCE'
    proposal=c.turn(token,'Keep replies short')['preference_proposal']['proposal_id']
    other=verified_call(c,'TEST-0059')
    # Even a genuine current source row cannot apply another account's proposal.
    with connection(c.engine.database) as conn:
        sid=c.engine.session_state(other)['session_id']
        digest=hashlib.sha256(json_text({'text':'yes','critical_uncertain':False}).encode()).hexdigest()
        conn.execute('INSERT INTO conversation_turns VALUES (?,?,?,?,?,?)',(sid,'cross-confirm',digest,'processing',None,c.engine.clock.now().isoformat())); conn.commit()
    with pytest.raises(OrderError) as rejected:
        c.memory.confirm(other,proposal,'yes','cross-confirm')
    assert rejected.value.code=='PREFERENCE_PROPOSAL_MISSING'


def test_concurrent_changes_require_a_fresh_proposal_after_version_conflict(memory_controller):
    c=memory_controller; first=verified_call(c); second=verified_call(c)
    c.turn(first,'Keep replies short'); c.turn(second,'Use normal replies')
    other=ConversationController(c.engine,memory_enabled=True)
    with ThreadPoolExecutor(max_workers=2) as pool:
        calls=[pool.submit(controller.turn,token,'yes') for controller,token in [(c,first),(other,second)]]
        results=[task.result()['code'] for task in calls]
    assert sorted(results)==['PREFERENCE_CONFIRMED','PREFERENCE_PROPOSAL_STALE']
    assert scalar(c,'SELECT COUNT(*) FROM retailer_memory')==1


def test_duplicate_turn_and_atomic_write_failure_are_safe(memory_controller):
    c=memory_controller; token=verified_call(c)
    c.turn(token,'Keep replies short',input_id='original')
    first=c.turn(token,'yes',input_id='same-confirm')
    assert c.turn(token,'yes',input_id='same-confirm')==first
    assert scalar(c,'SELECT COUNT(*) FROM retailer_memory')==1
    c.turn(token,'Use normal replies')
    with connection(c.engine.database) as conn:
        conn.execute("CREATE TRIGGER fail_memory_audit BEFORE INSERT ON audit_events WHEN NEW.kind='preference_confirmed' BEGIN SELECT RAISE(ABORT,'test memory audit failure'); END"); conn.commit()
    with pytest.raises(sqlite3.IntegrityError): c.turn(token,'yes',input_id='failed-confirm')
    assert c.memory.context(token)=={'response_style':'short'}
    assert scalar(c,'SELECT COUNT(*) FROM retailer_memory')==1
    assert c.turn(token,'yes',input_id='failed-confirm')['code']=='TURN_UNCERTAIN'


def test_feature_off_and_migration_preserve_orders_and_source(memory_controller,workbook):
    c=memory_controller; token=verified_call(c); save(c,token)
    c.turn(token,'Send 2 pieces P001'); receipt=complete_order(c,token)
    assert migrate_memory(c.engine.database)=='unchanged'
    assert import_workbook(workbook,c.engine.database)['import_status']=='unchanged'
    assert c.engine.receipt(token,receipt['order_id'])==receipt
    disabled=ConversationController(c.engine)
    other=verified_call(disabled)
    assert disabled.turn(other,'Keep replies short')['code']=='MEMORY_DISABLED'
    assert disabled.snapshot(other)['memories']==[]
    assert scalar(c,'SELECT COUNT(*) FROM retailer_memory')==1


def test_failed_preference_speech_cancels_the_proposal(memory_controller):
    c=memory_controller; token=verified_call(c)
    reply=c.turn(token,'Keep replies short')
    voice=ScriptVoice(); voice.fail_tts=True
    with pytest.raises(RuntimeError): VoiceConversation(c,voice).render(token,reply)
    assert c.turn(token,'yes')['code']=='CLARIFY_ASSENT'
    assert c.memory.read(token)==[]


@pytest.mark.parametrize('reason,confirmed',[('stop',False),('barge_in',True)])
def test_websocket_stop_invalidates_preference_even_without_order_summary(memory_controller,reason,confirmed):
    c=memory_controller
    with client_for(c,ScriptVoice(['yes','yes','Keep replies short','yes'])) as client:
        with client.websocket_connect('/ws',headers=ORIGIN) as ws:
            opened=start(ws); played(ws,opened)
            for i in [1,2]: played(ws,turn(ws,i))
            proposed=turn(ws,3)
            assert proposed['response']['code']=='PREFERENCE_PROPOSED'
            ws.send_json({'type':'stop','reason':reason}); until(ws,'stopped')
            response=turn(ws,4)
            assert response['response']['code']==('PREFERENCE_CONFIRMED' if confirmed else 'CLARIFY_ASSENT')
            assert scalar(c,'SELECT COUNT(*) FROM retailer_memory')==int(confirmed)
