"""Stage 2 invariants, not claims of voice or all 19 conversation scenarios."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import hashlib
import json
import sqlite3

import pytest
from pydantic import ValidationError

from app.clock import SimulationClock
from app.contracts import CartEdit, ConfirmationEvidence, State, SummaryPlayback
from app.database import connection, import_workbook
from app.order_schema import migrate_orders
from app.orders import OrderEngine, OrderError


@pytest.fixture
def engine(workbook, tmp_path):
    database = tmp_path/'orders.sqlite3'
    import_workbook(workbook,database)
    return OrderEngine(database,SimulationClock(datetime.fromisoformat('2026-11-20T17:00:00+05:30')))


def verified(engine, retailer='R063'):
    opened=engine.open_session(f'TEST-{int(retailer[1:]):04d}')
    token=opened['token']
    engine.verify_identity(token,matches=True)
    engine.grant_permission(token,agrees=True)
    return token


def add(engine,token,qty=15,sku='P001',operation='set',unit='sellable_unit'):
    return engine.edit_cart(token,CartEdit(sku_id=sku,quantity=qty,operation=operation,unit=unit))


def evidence(summary,text='yes',input_id='turn-confirm-1'):
    return ConfirmationEvidence(playback=summary.playback,transcript=text,input_id=input_id)


def ready(engine,token,qty=15,sku='P001'):
    add(engine,token,qty,sku)
    summary=engine.prepare_summary(token)
    assert engine.playback_finished(token,summary.playback)
    return summary


def scalar(engine,sql,args=()):
    with connection(engine.database) as conn:
        return conn.execute(sql,args).fetchone()[0]


def raises_code(code,call):
    with pytest.raises(OrderError) as exc:
        call()
    assert exc.value.code==code


def test_exact_quantity_correction_pricing_and_receipt(engine):
    token=verified(engine)
    first=add(engine,token,10)
    corrected=add(engine,token,15)
    assert corrected.version==first.version+1
    assert corrected.lines[0].quantity==15  # not 10 or 25
    summary=engine.prepare_summary(token)
    assert summary.cart.total_paise==264000
    assert '500 ml' in summary.text and 'INR 2640.00' in summary.text
    assert engine.playback_finished(token,summary.playback)
    receipt=engine.confirm(token,evidence(summary))
    assert receipt['total_paise']==264000
    assert receipt['retailer_id']=='R063' and receipt['distributor_id']=='D007'
    assert receipt['confirmation_status']=='confirmed' and receipt['status']=='reserved'
    assert receipt['lines'][0]['quantity']==15
    assert scalar(engine,"SELECT available_units FROM inventory WHERE distributor_id='D007' AND sku_id='P001'")==11
    assert scalar(engine,"SELECT source_units FROM inventory WHERE distributor_id='D007' AND sku_id='P001'")==26
    assert engine.session_state(token)['state']==State.CLOSED
    assert engine.receipt(token,receipt['order_id'])==receipt


def test_multiple_skus_add_and_remove(engine):
    token=verified(engine)
    add(engine,token,5)
    cart=add(engine,token,3,operation='add')
    assert cart.lines[0].quantity==8
    add(engine,token,2,'P010')
    cart=engine.edit_cart(token,CartEdit(operation='remove',sku_id='P001'))
    assert [(l.sku_id,l.quantity) for l in cart.lines]==[('P010',2)]
    assert cart.total_paise==56000


@pytest.mark.parametrize('contact',['TEST-0001','TEST-0025','TEST-0082'])
def test_dnc_blocks_session_creation(engine,contact):
    raises_code('DO_NOT_CALL',lambda:engine.open_session(contact))
    assert scalar(engine,'SELECT COUNT(*) FROM sessions')==0


def test_half_open_window_end_blocks_outbound(engine):
    at_end=OrderEngine(engine.database,SimulationClock(datetime.fromisoformat('2026-11-20T19:00:00+05:30')))
    raises_code('OUTSIDE_WINDOW',lambda:at_end.open_session('TEST-0063'))


def test_unknown_contact_not_accepted(engine):
    raises_code('UNKNOWN_CONTACT',lambda:engine.open_session('R063'))


def test_private_tools_require_identity_and_permission(engine):
    token=engine.open_session('TEST-0063')['token']
    for call in [lambda:engine.catalogue(token),lambda:engine.cart(token),lambda:add(engine,token)]:
        raises_code('IDENTITY_REQUIRED',call)
    engine.verify_identity(token,matches=True)
    raises_code('PERMISSION_REQUIRED',lambda:add(engine,token))


def test_wrong_identity_closes_session_without_private_data(engine):
    token=engine.open_session('TEST-0063')['token']
    assert engine.verify_identity(token,matches=False)==State.CLOSED
    raises_code('IDENTITY_REQUIRED',lambda:engine.catalogue(token))
    assert scalar(engine,'SELECT COUNT(*) FROM orders')==0


def test_declined_permission_cannot_create_order(engine):
    token=engine.open_session('TEST-0063')['token']
    engine.verify_identity(token,matches=True)
    assert engine.grant_permission(token,agrees=False)==State.CLOSED
    raises_code('PERMISSION_REQUIRED',lambda:add(engine,token))


@pytest.mark.parametrize('value',['yes',1,None])
def test_identity_cannot_be_resolved_from_truthy_values(engine,value):
    token=engine.open_session('TEST-0063')['token']
    raises_code('INVALID_IDENTITY_RESULT',lambda:engine.verify_identity(token,matches=value))


def test_session_tokens_are_hashed_and_spoken_ids_have_no_authority(engine):
    token=verified(engine)
    assert scalar(engine,'SELECT token_hash FROM sessions')==hashlib.sha256(token.encode()).hexdigest()
    for bad in ['R063','TEST-0063',token+'x',"' OR 1=1 --"]:
        raises_code('INVALID_SESSION',lambda:engine.cart(bad))


def test_session_mapping_change_invalidates_authorization(engine):
    token=verified(engine)
    with connection(engine.database) as conn:
        conn.execute("UPDATE retailers SET distributor_id='D001' WHERE retailer_id='R063'")
        conn.commit()
    raises_code('MAPPING_CHANGED',lambda:engine.catalogue(token))


def test_stock_is_always_mapped_to_retailer_distributor(engine):
    token=verified(engine,'R059')
    assert next(p for p in engine.catalogue(token) if p['sku_id']=='P001')['available_units']==0
    raises_code('INSUFFICIENT_STOCK',lambda:add(engine,token,1))
    assert not engine.cart(token).lines


def test_overstock_does_not_change_draft(engine):
    token=verified(engine,'R083')
    raises_code('INSUFFICIENT_STOCK',lambda:add(engine,token,2,'P006'))
    assert not engine.cart(token).lines
    add(engine,token,1,'P006')
    raises_code('INSUFFICIENT_STOCK',lambda:add(engine,token,1,'P006',operation='add'))
    assert engine.cart(token).lines[0].quantity==1


@pytest.mark.parametrize('unit',['box','boxes','litres','liters','10 pieces'])
def test_unknown_unit_conversions_are_never_guessed(engine,unit):
    token=verified(engine)
    raises_code('UNIT_CLARIFICATION_REQUIRED',lambda:add(engine,token,2,unit=unit))
    assert not engine.cart(token).lines


def test_unknown_sku_and_moq_are_checked(engine):
    token=verified(engine)
    raises_code('UNKNOWN_SKU',lambda:add(engine,token,2,'P999'))
    with connection(engine.database) as conn:
        conn.execute("UPDATE products SET moq_units=3 WHERE sku_id='P001'")
        conn.commit()
    raises_code('BELOW_MOQ',lambda:add(engine,token,2))


@pytest.mark.parametrize('payload',[
    {'sku_id':'P001','quantity':0}, {'sku_id':'P001','quantity':-1},
    {'sku_id':'P001','quantity':1.5}, {'sku_id':'P001','quantity':True},
    {'sku_id':'P001','quantity':'15'}, {'sku_id':'P001'},
    {'sku_id':'P001','quantity':2,'retailer_id':'R001'},
    {'sku_id':'P001','operation':'remove','quantity':2},
])
def test_cart_contract_rejects_ambiguous_or_identity_overriding_input(payload):
    with pytest.raises(ValidationError):
        CartEdit.model_validate(payload)


def test_empty_cart_has_no_summary(engine):
    token=verified(engine)
    raises_code('EMPTY_CART',lambda:engine.prepare_summary(token))


def test_early_yes_invalidates_summary(engine):
    token=verified(engine)
    add(engine,token)
    summary=engine.prepare_summary(token)
    raises_code('SUMMARY_NOT_COMPLETED',lambda:engine.confirm(token,evidence(summary)))
    assert not engine.playback_finished(token,summary.playback)
    assert scalar(engine,'SELECT COUNT(*) FROM orders')==0


@pytest.mark.parametrize('text',['','no','not yet','yes but change it to 10','yes if available','maybe','yes?','हाँ लेकिन 10 कर दो','yes do not place','confirm 10 instead'])
def test_silence_negation_conditions_and_corrections_are_not_confirmation(engine,text):
    token=verified(engine)
    summary=ready(engine,token)
    if not text:
        with pytest.raises(ValidationError):
            evidence(summary,text)
        return
    raises_code('EXPLICIT_CONFIRMATION_REQUIRED',lambda:engine.confirm(token,evidence(summary,text)))
    assert scalar(engine,'SELECT COUNT(*) FROM orders')==0
    assert engine.session_state(token)['state']==State.DISCOVERY


@pytest.mark.parametrize('reason',['interrupted','stopped','disconnected','unclear_speech'])
def test_cancel_and_delayed_finished_event_cannot_authorize_order(engine,reason):
    token=verified(engine)
    add(engine,token)
    summary=engine.prepare_summary(token)
    engine.cancel_playback(token,reason=reason)
    assert not engine.playback_finished(token,summary.playback)
    raises_code('SUMMARY_NOT_COMPLETED',lambda:engine.confirm(token,evidence(summary)))


def test_wrong_playback_ids_and_duplicate_end_events_rejected(engine):
    token=verified(engine)
    add(engine,token)
    summary=engine.prepare_summary(token)
    wrong=SummaryPlayback(version=summary.playback.version,utterance_id='wrong',generation=summary.playback.generation)
    assert not engine.playback_finished(token,wrong)
    assert engine.playback_finished(token,summary.playback)
    assert not engine.playback_finished(token,summary.playback)


def test_cross_session_playback_and_receipt_isolation(engine):
    owner=verified(engine,'R063'); other=verified(engine,'R059')
    own_summary=ready(engine,owner)
    add(engine,other,1,'P003')
    other_summary=engine.prepare_summary(other)
    assert not engine.playback_finished(other,own_summary.playback)
    receipt=engine.confirm(owner,evidence(own_summary))
    raises_code('ORDER_NOT_FOUND',lambda:engine.receipt(other,receipt['order_id']))
    assert engine.playback_finished(other,other_summary.playback)


def test_correction_requires_complete_new_summary_and_fresh_assent(engine):
    token=verified(engine)
    before=ready(engine,token,10)
    add(engine,token,15)
    raises_code('SUMMARY_NOT_COMPLETED',lambda:engine.confirm(token,evidence(before)))
    after=engine.prepare_summary(token)
    assert after.playback.version>before.playback.version
    assert not engine.playback_finished(token,before.playback)
    assert engine.playback_finished(token,after.playback)
    receipt=engine.confirm(token,evidence(after,input_id='fresh-after-correction'))
    assert receipt['lines'][0]['quantity']==15


def test_rejected_correction_also_invalidates_previous_summary(engine):
    token=verified(engine)
    summary=ready(engine,token,10)
    raises_code('INSUFFICIENT_STOCK',lambda:add(engine,token,100))
    assert engine.cart(token).lines[0].quantity==10
    raises_code('SUMMARY_NOT_COMPLETED',lambda:engine.confirm(token,evidence(summary)))


def test_new_readback_invalidates_same_version_old_generation(engine):
    token=verified(engine)
    first=ready(engine,token)
    second=engine.prepare_summary(token)
    assert first.playback.version==second.playback.version
    assert first.playback.generation<second.playback.generation
    assert not engine.playback_finished(token,first.playback)
    assert engine.playback_finished(token,second.playback)
    raises_code('STALE_CONFIRMATION',lambda:engine.confirm(token,evidence(first)))


def test_price_change_needs_new_readback_and_fresh_confirmation(engine):
    token=verified(engine)
    summary=ready(engine,token)
    with connection(engine.database) as conn:
        conn.execute("UPDATE products SET billing_price_paise=17700 WHERE sku_id='P001'")
        conn.commit()
    raises_code('CATALOGUE_CHANGED',lambda:engine.confirm(token,evidence(summary)))
    assert scalar(engine,'SELECT COUNT(*) FROM orders')==0
    assert scalar(engine,"SELECT available_units FROM inventory WHERE distributor_id='D007' AND sku_id='P001'")==26
    new=engine.prepare_summary(token)
    assert new.cart.total_paise==265500 and new.playback.version>summary.playback.version
    assert engine.playback_finished(token,new.playback)
    assert engine.confirm(token,evidence(new,input_id='fresh-confirmation'))['total_paise']==265500


def test_stock_change_rolls_back_entire_multi_line_order(engine):
    token=verified(engine)
    add(engine,token,15)
    add(engine,token,2,'P010')
    summary=engine.prepare_summary(token)
    engine.playback_finished(token,summary.playback)
    with connection(engine.database) as conn:
        conn.execute("UPDATE inventory SET available_units=0 WHERE distributor_id='D007' AND sku_id='P010'")
        conn.commit()
    raises_code('STOCK_CHANGED',lambda:engine.confirm(token,evidence(summary)))
    assert scalar(engine,'SELECT COUNT(*) FROM orders')==0
    assert scalar(engine,"SELECT available_units FROM inventory WHERE distributor_id='D007' AND sku_id='P001'")==26


def test_repeat_confirmation_returns_identical_order_without_stock_deduction(engine):
    token=verified(engine)
    summary=ready(engine,token)
    first=engine.confirm(token,evidence(summary))
    second=engine.confirm(token,evidence(summary,input_id='network-retry'))
    assert first==second
    assert scalar(engine,'SELECT COUNT(*) FROM orders')==1
    assert scalar(engine,"SELECT available_units FROM inventory WHERE distributor_id='D007' AND sku_id='P001'")==11


def test_concurrent_duplicate_confirms_are_idempotent(engine):
    token=verified(engine)
    summary=ready(engine,token)
    with ThreadPoolExecutor(max_workers=2) as pool:
        receipts=list(pool.map(lambda _:engine.confirm(token,evidence(summary)),range(2)))
    assert receipts[0]==receipts[1]
    assert scalar(engine,'SELECT COUNT(*) FROM orders')==1


def test_competing_sessions_cannot_oversell_same_stock(engine):
    one=verified(engine); two=verified(engine)
    a=ready(engine,one,20); b=ready(engine,two,20)
    def attempt(item):
        token,summary=item
        try:
            return engine.confirm(token,evidence(summary))
        except OrderError as exc:
            return exc.code
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes=list(pool.map(attempt,[(one,a),(two,b)]))
    assert sum(isinstance(x,dict) for x in outcomes)==1
    assert 'STOCK_CHANGED' in outcomes
    assert scalar(engine,"SELECT available_units FROM inventory WHERE distributor_id='D007' AND sku_id='P001'")==6


def test_failure_during_order_write_rolls_back_stock_and_receipt(engine):
    token=verified(engine)
    summary=ready(engine,token)
    with connection(engine.database) as conn:
        conn.execute("CREATE TRIGGER fail_order BEFORE INSERT ON order_lines BEGIN SELECT RAISE(ABORT,'simulated order write failure'); END")
    with pytest.raises(sqlite3.IntegrityError,match='simulated'):
        engine.confirm(token,evidence(summary))
    assert scalar(engine,'SELECT COUNT(*) FROM orders')==0
    assert scalar(engine,'SELECT COUNT(*) FROM order_lines')==0
    assert scalar(engine,"SELECT available_units FROM inventory WHERE distributor_id='D007' AND sku_id='P001'")==26
    assert engine.session_state(token)['state']==State.AWAITING_CONFIRMATION
    with connection(engine.database) as conn:
        conn.execute('DROP TRIGGER fail_order')
    assert engine.confirm(token,evidence(summary))['status']=='reserved'


def test_restart_recovers_draft_playback_and_receipt(engine):
    token=verified(engine)
    summary=ready(engine,token)
    restarted=OrderEngine(engine.database,engine.clock)
    assert restarted.cart(token)==summary.cart
    receipt=restarted.confirm(token,evidence(summary))
    assert OrderEngine(engine.database,engine.clock).confirm(token,evidence(summary))==receipt


def test_audit_and_confirmation_provenance(engine):
    token=verified(engine)
    summary=ready(engine,token)
    receipt=engine.confirm(token,evidence(summary))
    with connection(engine.database) as conn:
        record=conn.execute('SELECT confirmation_json FROM orders WHERE order_id=?',(receipt['order_id'],)).fetchone()[0]
        stored=json.loads(record)
        assert stored['summary_completed_at']=='2026-11-20T17:00:00+05:30'
        assert stored['input_id']=='turn-confirm-1' and stored['transcript']=='yes'
        events=[r[0] for r in conn.execute('SELECT kind FROM audit_events ORDER BY event_id')]
        assert events.index('summary_playback_completed')<events.index('order_reserved')
        assert token not in record


def test_migration_and_source_reimport_preserve_reserved_state(engine,workbook):
    token=verified(engine)
    summary=ready(engine,token)
    receipt=engine.confirm(token,evidence(summary))
    assert migrate_orders(engine.database)=='unchanged'
    assert import_workbook(workbook,engine.database)['import_status']=='unchanged'
    assert engine.receipt(token,receipt['order_id'])==receipt
    assert scalar(engine,"SELECT value FROM metadata WHERE key='schema_version'")=='1'
    assert scalar(engine,"SELECT available_units FROM inventory WHERE distributor_id='D007' AND sku_id='P001'")==11


def test_clock_must_be_explicit_ist():
    with pytest.raises(ValueError,match='IST'):
        SimulationClock(datetime(2026,11,20,17,0))


def test_rejected_yes_cannot_be_rebound_to_new_summary(engine):
    token=verified(engine)
    add(engine,token)
    early=engine.prepare_summary(token)
    raises_code('SUMMARY_NOT_COMPLETED',lambda:engine.confirm(token,evidence(early,input_id='early-input')))
    fresh=engine.prepare_summary(token)
    assert engine.playback_finished(token,fresh.playback)
    raises_code('REPLAYED_INPUT',lambda:engine.confirm(token,evidence(fresh,input_id='early-input')))
    assert scalar(engine,'SELECT COUNT(*) FROM orders')==0


@pytest.mark.parametrize('assent',['yes','हाँ','हां','जी हाँ'])
def test_explicit_assent_after_playback_is_accepted(engine,assent):
    token=verified(engine)
    summary=ready(engine,token,1)
    assert engine.confirm(token,evidence(summary,assent))['status']=='reserved'


def test_pack_specific_prices_are_never_mrp(engine):
    token=verified(engine)
    one_litre=add(engine,token,10,'P006')
    assert one_litre.total_paise==168000
    engine.edit_cart(token,CartEdit(operation='remove',sku_id='P006'))
    five_litre=add(engine,token,2,'P007')
    assert five_litre.total_paise==164000


def test_no_cart_edits_after_successful_capture(engine):
    token=verified(engine)
    summary=ready(engine,token)
    engine.confirm(token,evidence(summary))
    raises_code('SESSION_CLOSED',lambda:add(engine,token,2))


def test_denied_receipt_lookup_is_audited(engine):
    one=verified(engine,'R063'); other=verified(engine,'R059')
    summary=ready(engine,one)
    receipt=engine.confirm(one,evidence(summary))
    raises_code('ORDER_NOT_FOUND',lambda:engine.receipt(other,receipt['order_id']))
    assert scalar(engine,"SELECT COUNT(*) FROM audit_events WHERE kind='order_access_denied'")==1
