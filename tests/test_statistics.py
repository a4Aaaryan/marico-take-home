from copy import deepcopy
from datetime import timedelta

import pytest

from app.clock import SimulationClock
from app.database import connection
from app.orders import OrderError
from app.statistics import historical_mean,implied_urgency,scenario_quantity,explanation_audit,StatisticalPolicy
from tests.conversation_helpers import verified_call,complete_order


@pytest.mark.parametrize('last,previous,expected',[(10,11,11),(9,9,9),(1,2,2),(0,2,None),(True,2,None),(None,5,None)])
def test_mean_is_half_up_and_missing_is_unknown(last,previous,expected):
    assert historical_mean(last,previous)==expected


def test_interval_is_an_explicit_proxy_and_scenario_costs_are_assumed():
    assert implied_urgency(15,10,20)==1
    assert implied_urgency(15,10,0) is None
    assert implied_urgency(-1,10,20) is None
    assert scenario_quantity(4,10,20,1,100)==10
    assert scenario_quantity(4,10,20,1,7)==7
    assert scenario_quantity(4,10,20,9,8) is None
    assert scenario_quantity(4,10,20,1,100,shortage_cost=4)==20
    assert scenario_quantity(4,10,20,1,100,excess_cost=4)==4
    with pytest.raises(ValueError):
        scenario_quantity(4,10,20,1,100,shortage_cost=0)


def test_policy_requires_identity_and_permission_and_never_adds_cart(controller):
    opened=controller.start_call('TEST-0063')
    token=opened['token']
    assert opened['replenishment']==[]
    with pytest.raises(OrderError,match='Verify'):
        controller.tools.replenishment(token)
    response=controller.turn(token,'yes')
    assert response['replenishment']==[]
    with pytest.raises(OrderError,match='permission'):
        controller.tools.replenishment(token)
    response=controller.turn(token,'yes')
    assert len(response['replenishment'])==2
    assert not response['cart']['lines']
    response=controller.turn(token,'what should I buy')
    assert response['code']=='REPLENISHMENT_SUGGESTED'
    assert '1-litre packs' in response['reply'] and 'pieces' in response['reply']
    assert not response['cart']['lines']
    controller.turn(token,'yes')
    assert not controller.engine.cart(token).lines
    # The explicit requested quantity wins over every estimate.
    controller.turn(token,'Send 3 pieces P001')
    assert controller.engine.cart(token).lines[0].quantity==3


def test_stock_moq_missing_monthly_soft_value_and_reason_fidelity(controller):
    token=verified_call(controller)
    with connection(controller.engine.database) as conn:
        conn.execute("UPDATE preferences SET typical_order_value_paise=1 WHERE retailer_id='R063'")
        conn.execute("UPDATE purchase_history SET last_quantity=3,previous_quantity=4 WHERE retailer_id='R063'")
        conn.execute("UPDATE products SET moq_units=5 WHERE sku_id='P013'")
        conn.execute("UPDATE inventory SET available_units=6 WHERE distributor_id='D007' AND sku_id='P013'")
        conn.commit()
    policy=StatisticalPolicy(controller.engine,pitch_limit=3)
    items=policy.primary(token)
    assert len(items)==3
    assert all(p['basket_exceeds_typical_value'] for p in items)
    assert all(p['base_units']==4 and p['clarification_required'] for p in items)
    with connection(controller.engine.database) as conn:
        # Exercise a specific MOQ-floor item regardless of its rank.
        p=dict(conn.execute("SELECT p.*,i.available_units FROM products p JOIN inventory i USING(sku_id) WHERE p.sku_id='P013' AND i.distributor_id='D007'").fetchone())
        h=dict(conn.execute("SELECT sku_id,order_date,last_quantity,previous_quantity,average_monthly_quantity FROM purchase_history WHERE retailer_id='R063' AND sku_id='P013'").fetchone())
        prefs=dict(conn.execute("SELECT * FROM preferences WHERE retailer_id='R063'").fetchone())
    item=policy._evidence(p,h,prefs)
    assert item['proposed_units']==5 and 'moq_floor' in item['reason_codes']
    assert policy._evidence(p,{**h,'average_monthly_quantity':None},prefs)['urgency'] is None
    item=policy._evidence({**p,'available_units':2,'moq_units':1},h,prefs)
    assert item['proposed_units']==2 and 'stock_limited' in item['reason_codes']
    assert explanation_audit(item)['unsupported_numeric_fields']==[]
    broken=deepcopy(item); broken['proposed_units']=999; broken['reason_codes'].append('invented_peer_popularity')
    audit=explanation_audit(broken)
    assert audit['unsupported_reasons']==['invented_peer_popularity']
    assert 'proposed_units' in audit['unsupported_numeric_fields']
    with connection(controller.engine.database) as conn:
        conn.execute("UPDATE inventory SET available_units=0 WHERE distributor_id='D007'"); conn.commit()
    assert policy.primary(token)==[]


def test_as_of_dates_own_history_and_rejection_expiry(controller):
    token=verified_call(controller)
    before=controller.tools.replenishment(token)
    with connection(controller.engine.database) as conn:
        conn.execute("UPDATE purchase_history SET last_quantity=99999 WHERE retailer_id='R059'")
        conn.commit()
    assert controller.tools.replenishment(token)==before
    sku=before[0]['sku_id']
    controller.tools.reject_sku(token,sku)
    assert sku not in {p['sku_id'] for p in controller.tools.replenishment(token)}
    now=controller.engine.clock.now()
    controller.engine.clock=SimulationClock(now+timedelta(days=30))
    assert sku in {p['sku_id'] for p in controller.tools.replenishment(token)}
    with connection(controller.engine.database) as conn:
        conn.execute("UPDATE purchase_history SET order_date='2099-01-01' WHERE retailer_id='R063'"); conn.commit()
    assert controller.tools.replenishment(token)==[]


def test_captured_reservations_update_estimate_without_claiming_delivery(controller):
    for quantity in [4,6]:
        token=verified_call(controller)
        controller.turn(token,f'Send {quantity} pieces P001')
        complete_order(controller,token)
    token=verified_call(controller)
    policy=StatisticalPolicy(controller.engine,pitch_limit=20)
    item=next(p for p in policy.primary(token) if p['sku_id']=='P001')
    assert item['own_history']['last_quantity']==6
    assert item['own_history']['previous_quantity']==4
    assert item['own_history']['provenance']=='captured_reservation_not_delivery'
    assert item['own_history']['elapsed_days']==0 and item['urgency'] is None
    assert 'average_monthly_quantity' not in item['own_history']
    assert item['proposed_units']==5


def test_trade_up_is_an_alternative_and_rejection_blocks_it(controller):
    token=verified_call(controller,'TEST-0002')
    with connection(controller.engine.database) as conn:
        conn.execute("UPDATE preferences SET cross_sell_hint='Parachute 200 ml to 500 ml trade-up' WHERE retailer_id='R002'"); conn.commit()
    assert controller.tools.cross_sell(token) is None
    offered=controller.turn(token,'Send 2 pieces P002')
    from app.voice import spoken_reply
    assert 'instead of 200 ml' in spoken_reply(offered)
    suggestion=controller.tools.cross_sell(token)
    assert suggestion['sku_id']=='P001' and suggestion['kind']=='trade_up'
    assert controller.engine.cart(token).lines[0].sku_id=='P002'
    controller.tools.reject_sku(token,'P001')
    assert controller.tools.cross_sell(token) is None
    # Accepting a pack alternative cannot silently leave both in the draft.
    reply=controller.turn(token,'Send 3 pieces P001')
    assert reply['code']=='CLARIFY_TRADE_UP'
    assert [line.sku_id for line in controller.engine.cart(token).lines]==['P002']
    controller.turn(token,'Remove P002')
    controller.turn(token,'Send 3 pieces P001')
    assert [(line.sku_id,line.quantity) for line in controller.engine.cart(token).lines]==[('P001',3)]
    both=verified_call(controller,'TEST-0002')
    # Expire the SKU rejection for this independent acceptance case.
    with connection(controller.engine.database) as conn:
        conn.execute("DELETE FROM recommendation_rejections WHERE retailer_id='R002'"); conn.commit()
    controller.turn(both,'Send 2 pieces P002')
    controller.turn(both,'Keep both packs and send 3 pieces P001')
    assert {line.sku_id for line in controller.engine.cart(both).lines}=={'P001','P002'}


def test_model_receives_only_two_scoped_recommendations_and_cannot_fill_a_missing_quantity(controller):
    from app.contracts import ActionProposal
    contexts=[]
    class InventingInterpreter:
        name='test_unsafe_quantity'
        def interpret(self,text,context):
            contexts.append(context)
            return ActionProposal(action='set_quantity',sku_hint='P001',quantity=10,unit='pieces')
    token=verified_call(controller)
    controller.interpreter=InventingInterpreter()
    reply=controller.turn(token,'Send Parachute 500 ml')
    assert not reply['cart']['lines']
    assert len(contexts)==1 and len(contexts[0]['replenishment'])==2
    assert len(contexts[0]['history'])==10
    assert all(set(item)=={'sku_id','name','pack_size','proposed_units','reason_codes'} for item in contexts[0]['replenishment'])
    assert 'peer' not in str(contexts[0]).lower()
