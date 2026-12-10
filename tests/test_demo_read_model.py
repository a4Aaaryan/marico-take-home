"""Operator projections must reflect commits without becoming a write path."""
import sqlite3
import pytest
from fastapi.testclient import TestClient
from app.demo_read_model import DemoReadModel
from app.settings import load_settings
from app.web import create_app
from tests.conversation_helpers import verified_call,complete_order
from tests.web_helpers import ScriptVoice


def test_draft_commit_and_historical_inventory_proof(controller):
    demo=DemoReadModel(controller.engine)
    token=verified_call(controller)
    controller.turn(token,'Parachute 500 ml 15 pieces')
    stock=lambda: next(r for r in demo.listing('inventory',limit=100,distributor='D007')['rows'] if r['sku_id']=='P001')
    assert stock()['available_units']==26  # draft has no stock side effect
    receipt=complete_order(controller,token)
    detail=demo.order(receipt['order_id'])
    assert detail['receipt']==receipt
    assert detail['database_evidence']['audit_event_recorded']
    assert detail['inventory_changes'][0]['previous_availability']==26
    assert detail['inventory_changes'][0]['remaining_after_order']==11
    assert stock()['available_units']==11
    second=verified_call(controller)
    controller.turn(second,'Parachute 500 ml 5 pieces')
    complete_order(controller,second)
    prior=demo.order(receipt['order_id'])['inventory_changes'][0]
    assert (prior['previous_availability'],prior['remaining_after_order'],prior['current_availability'])==(26,11,6)
    assert demo.summary()['confirmed_orders']==2
    assert demo.listing('orders',limit=1)['has_more']


def test_unreconciled_inventory_is_never_invented_and_connections_are_read_only(controller):
    demo=DemoReadModel(controller.engine)
    token=verified_call(controller)
    controller.turn(token,'Parachute 500 ml 15 pieces')
    receipt=complete_order(controller,token)
    with sqlite3.connect(controller.engine.database) as conn:
        conn.execute("UPDATE inventory SET available_units=10 WHERE distributor_id='D007' AND sku_id='P001'")
    proof=demo.order(receipt['order_id'])['inventory_changes'][0]
    assert proof['previous_availability'] is None and proof['current_availability']==10
    with demo.snapshot() as conn,pytest.raises(sqlite3.OperationalError):
        conn.execute('DELETE FROM orders')


def test_operator_routes_are_local_bounded_and_sanitized(controller):
    settings,root=load_settings()
    app=create_app(settings=settings,root=root,controller=controller,voice=ScriptVoice())
    with TestClient(app,base_url='http://127.0.0.1',client=('127.0.0.1',5050)) as client:
        token=verified_call(controller)
        assert client.get('/api/demo/summary').json()['simulated_calls']==1
        assert client.get('/api/demo/inventory?limit=1000').status_code==422
        assert client.get('/api/demo/retailers/R063').json()['profile']['name']=='Mahalaxmi Mart'
        for path in ['orders','events','inventory','retailers','exceptions','system']:
            response=client.get('/api/demo/'+path)
            assert response.status_code==200,response.text
            assert 'token_hash' not in response.text and token not in response.text and 'payload_json' not in response.text
        assert client.get('/api/demo/events',headers={'origin':'http://evil.test'}).status_code==403
        assert client.get('/api/demo/events',headers={'sec-fetch-site':'same-site'}).status_code==403
        assert client.get('/api/demo/sessions').status_code==404
        assert client.get('/api/demo/orders/unknown').status_code==404
        assert client.get('/api/demo/orders?retailer=R063%27%20OR%201=1--').json()['rows']==[]
    with TestClient(app,base_url='http://localhost',client=('192.0.2.1',5050)) as remote:
        assert remote.get('/api/demo/summary').status_code==403
