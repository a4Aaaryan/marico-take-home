from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest

from app.clock import SimulationClock
from app.database import connection
from app.orders import OrderError
from app.policy_schema import migrate_policy
from app.scheduling import Scheduler
from app.settings import ContactPolicy
from tests.conversation_helpers import verified_call,scalar,complete_order
from tests.web_helpers import client_for,ScriptVoice,ORIGIN,start,until


def scheduler(controller,**kwargs):
    return Scheduler(controller.engine,ContactPolicy(),**kwargs)


def test_verified_queue_blocks_unreviewed_languages_but_demo_is_explicit(controller):
    policy=scheduler(controller)
    rows=policy.queue()
    assert len(rows)==100 and not any(r['eligible'] for r in rows)
    demo=policy.queue(candidate_demo=True,language='English')
    assert len(demo)==100 and any(r['eligible'] for r in demo)
    assert all(not r['eligible'] for r in demo if 'DO_NOT_CALL' in r['reason_codes'] or 'OUTSIDE_WINDOW' in r['reason_codes'])
    assert not policy.evaluate('TEST-0063',candidate_demo=True,language='Tamil')['eligible']
    assert 'DO_NOT_CALL'==policy.evaluate('TEST-0001')['reason_codes'][0]
    assert not policy.evaluate('TEST-0001',candidate_demo=True,language='English')['eligible']


def test_retailer_priority_uses_most_recent_not_oldest_sku(controller):
    policy=scheduler(controller)
    with connection(controller.engine.database) as conn:
        conn.execute("UPDATE purchase_history SET order_date='2026-10-01' WHERE retailer_id='R063'")
        conn.execute("UPDATE purchase_history SET order_date='2026-11-19' WHERE retailer_id='R063' AND sku_id='P013'")
        conn.commit()
    result=policy.evaluate('TEST-0063',candidate_demo=True,language='English')
    assert result['elapsed_days']==1 and result['urgency']==1/18
    assert result['eligible'] and not result['due_by_cadence']


def test_window_is_half_open_and_default_clock_is_used(controller):
    policy=scheduler(controller,verified_languages=['Hindi'])
    assert policy.evaluate('TEST-0063')['eligible']
    controller.engine.clock=SimulationClock(controller.engine.clock.now().replace(hour=19))
    assert 'OUTSIDE_WINDOW' in policy.evaluate('TEST-0063')['reason_codes']


def test_attempt_creation_is_atomic_under_concurrent_admission(controller):
    policy=scheduler(controller,candidate_demo=True)
    def attempt(_):
        try:
            return controller.engine.open_session('TEST-0063',admission=policy.admission('English'))['session_id']
        except OrderError as exc:
            return exc.code
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(attempt,range(2)))
    assert results.count('ATTEMPT_INTERVAL')==1
    assert scalar(controller,'SELECT COUNT(*) FROM sessions')==1
    assert scalar(controller,'SELECT COUNT(*) FROM outbound_attempts')==1
    controller.engine.clock=SimulationClock(controller.engine.clock.now()+timedelta(days=1))
    controller.engine.open_session('TEST-0063',admission=policy.admission('English'))
    controller.engine.clock=SimulationClock(controller.engine.clock.now()+timedelta(days=1))
    assert 'WEEKLY_LIMIT' in policy.evaluate('TEST-0063',candidate_demo=True,language='English')['reason_codes']
    controller.engine.clock=SimulationClock(controller.engine.clock.now()+timedelta(days=5))
    assert policy.evaluate('TEST-0063',candidate_demo=True,language='English')['eligible']


def test_migration_backfills_legacy_without_reset_and_is_idempotent(controller):
    verified_call(controller)
    assert migrate_policy(controller.engine.database)=='created'
    assert scalar(controller,"SELECT COUNT(*) FROM outbound_attempts WHERE kind='legacy'")==1
    assert migrate_policy(controller.engine.database)=='unchanged'
    assert scalar(controller,'SELECT COUNT(*) FROM outbound_attempts')==1
    assert scalar(controller,'SELECT COUNT(*) FROM sessions')==1
    assert 'ATTEMPT_INTERVAL' in scheduler(controller,candidate_demo=True).evaluate('TEST-0063',candidate_demo=True,language='English')['reason_codes']


def test_failed_ledger_write_rolls_back_session_and_draft(controller):
    policy=scheduler(controller,candidate_demo=True)
    admission=policy.admission('English')
    def fail(*args):
        raise RuntimeError('ledger failed')
    admission.record=fail
    with pytest.raises(RuntimeError):
        controller.engine.open_session('TEST-0063',admission=admission)
    assert scalar(controller,'SELECT COUNT(*) FROM sessions')==0
    assert scalar(controller,'SELECT COUNT(*) FROM drafts')==0


def appointment(controller,*,outside=False):
    token=verified_call(controller)
    at=controller.engine.clock.now().replace(hour=20) if outside else controller.engine.clock.now()+timedelta(minutes=30)
    result=controller.tools.callback(token,at,'consented-test')
    return result,at


def test_due_callback_overrides_limits_and_refusal_once_but_never_dnc(controller):
    cb,at=appointment(controller)
    # A prior refused call plus the callback-producing call count as two attempts.
    token=verified_call(controller)
    controller.tools.close(token,'refusal')
    policy=scheduler(controller,candidate_demo=True)
    assert 'INVALID_CALLBACK' in policy.evaluate('TEST-0063',callback_id=cb['callback_id'],candidate_demo=True,language='English')['reason_codes']
    controller.engine.clock=SimulationClock(at)
    row=policy.queue(candidate_demo=True,language='English')[0]
    assert row['contact_id']=='TEST-0063' and row['consented_callback'] and row['eligible']
    assert 'REFUSAL_COOLDOWN' in policy.evaluate('TEST-0063',candidate_demo=True,language='English')['reason_codes']
    with pytest.raises(OrderError) as mismatch:
        controller.engine.open_session('TEST-0059',admission=policy.admission('English',cb['callback_id']))
    assert mismatch.value.code=='INVALID_CALLBACK'
    def claim(_):
        try:
            return controller.engine.open_session('TEST-0063',admission=policy.admission('English',cb['callback_id']))['session_id']
        except OrderError as exc:
            return exc.code
    with ThreadPoolExecutor(max_workers=2) as pool:
        claims=list(pool.map(claim,range(2)))
    assert claims.count('INVALID_CALLBACK')==1
    assert scalar(controller,"SELECT COUNT(*) FROM outbound_attempts WHERE callback_id=?",(cb['callback_id'],))==1
    with connection(controller.engine.database) as conn:
        conn.execute("UPDATE preferences SET do_not_call=1 WHERE retailer_id='R063'"); conn.commit()
    assert policy.evaluate('TEST-0063',callback_id=cb['callback_id'])['reason_codes'][0]=='DO_NOT_CALL'


@pytest.mark.parametrize('allow',[True,False])
def test_outside_window_requires_explicit_callback_consent_and_configuration(controller,allow):
    cb,at=appointment(controller,outside=True)
    policy=Scheduler(controller.engine,ContactPolicy(allow_consented_callback_outside_window=allow),['Hindi'])
    controller.engine.clock=SimulationClock(at)
    row=policy.evaluate('TEST-0063',callback_id=cb['callback_id'])
    assert row['eligible'] is allow
    with connection(controller.engine.database) as conn:
        conn.execute('UPDATE callbacks SET consent_outside_window=0'); conn.commit()
    assert 'OUTSIDE_WINDOW' in policy.evaluate('TEST-0063',callback_id=cb['callback_id'])['reason_codes']
    with connection(controller.engine.database) as conn:
        conn.execute("UPDATE callbacks SET status='cancelled'"); conn.commit()
    assert 'INVALID_CALLBACK' in policy.evaluate('TEST-0063',callback_id=cb['callback_id'])['reason_codes']


def test_recent_order_and_refusal_cooldowns_expire(controller):
    token=verified_call(controller)
    controller.turn(token,'Send 2 pieces P001'); complete_order(controller,token)
    policy=scheduler(controller,candidate_demo=True)
    row=policy.evaluate('TEST-0063',candidate_demo=True,language='English')
    assert 'RECENT_ORDER' in row['reason_codes'] and row['elapsed_days']==0
    controller.engine.clock=SimulationClock(controller.engine.clock.now()+timedelta(days=1))
    token=verified_call(controller); controller.tools.close(token,'refusal')
    assert 'REFUSAL_COOLDOWN' in policy.evaluate('TEST-0063',candidate_demo=True,language='English')['reason_codes']
    controller.engine.clock=SimulationClock(controller.engine.clock.now()+timedelta(days=7))
    assert policy.evaluate('TEST-0063',candidate_demo=True,language='English')['eligible']


def test_browser_admission_and_queue_refresh_share_the_same_gate(controller):
    controller.scheduler=scheduler(controller,candidate_demo=True)
    with client_for(controller,ScriptVoice()) as client:
        queue=client.get('/api/schedule').json()
        assert queue['enabled'] and queue['verified_eligible']==0 and not queue['automatic_outreach']
        with client.websocket_connect('/ws',headers=ORIGIN) as ws:
            opened=start(ws)
            assert opened['response']['replenishment']==[]
            ws.send_json({'type':'end'}); until(ws,'ended')
        contact=next(r for r in client.get('/api/bootstrap').json()['contacts'] if r['contact_id']=='TEST-0063')
        assert not contact['eligible'] and contact['eligibility_reasons']==['ATTEMPT_INTERVAL']
        with client.websocket_connect('/ws',headers=ORIGIN) as ws:
            ws.send_json({'type':'start','contact_id':'TEST-0063','language':'English'})
            event=ws.receive_json()
            if event['type']=='processing': event=ws.receive_json()
            assert event['type']=='error' and event['code']=='ATTEMPT_INTERVAL'
