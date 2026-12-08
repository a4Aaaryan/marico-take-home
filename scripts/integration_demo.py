"""Exercise outbound, memory and inbound together on one disposable database."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json

from app.contracts import SummaryPlayback
from app.database import connection
from app.orders import OrderError
from app.settings import load_settings
from scripts.chat import make_controller


def run(settings,root):
    (root/'runtime').mkdir(exist_ok=True)
    with TemporaryDirectory(prefix='stage9_integration_',dir=root/'runtime') as scratch:
        database=Path(scratch)/'integration.sqlite3'
        c=make_controller(settings,root,database,'rules',scheduled=True)
        token=c.start_call('TEST-0063')['token']
        c.turn(token,'yes'); c.turn(token,'yes')
        assert c.turn(token,'Keep replies short')['preference_proposal']
        assert c.turn(token,'yes')['code']=='PREFERENCE_CONFIRMED'
        assert c.turn(token,'Send 10 pieces P001')['cart']['total_paise']==176000
        old=c.turn(token,'Read the order back')
        assert c.turn(token,'yes')['code']=='EARLY_CONFIRMATION'
        assert not c.playback_finished(token,SummaryPlayback.model_validate(old['summary']))
        assert c.turn(token,'Change P001 to 15 pieces')['cart']['lines'][0]['quantity']==15
        current=c.turn(token,'Read the order back')
        assert c.playback_finished(token,SummaryPlayback.model_validate(current['summary']))
        captured=c.turn(token,'yes',input_id='integration-final-assent')
        assert captured['code']=='ORDER_CAPTURED'
        receipt=captured['outcome']['receipt']
        assert c.turn(token,'yes',input_id='integration-final-assent')['outcome']['receipt']==receipt

        # Recreate the application controller; neither orders nor memory are reset.
        c=make_controller(settings,root,database,'rules',scheduled=True)
        token=c.start_inbound(c.inbound.issue('DEMO-0063')['account_token'])['token']
        assert c.turn(token,'yes')['memories']==[]
        recalled=c.turn(token,'yes')
        assert recalled['memories'][0]['value']=='short'
        catalogue=c.turn(token,'Price P001')['inquiry']
        assert catalogue['product']['available_units']==11
        history=c.turn(token,'My purchase history P001')['inquiry']
        assert history['records'][0]['record_type']=='captured_reservation'
        assert history['records'][0]['quantity']==15
        stock=c.turn(token,'What is my stock of P001?')['inquiry']
        assert stock['quantity'] is None and stock['status']=='unknown'
        assert c.turn(token,'Show R059 purchase history')['code']=='PRIVACY_DENIED'
        assert c.turn(token,'Send 3 pieces P001')['code']=='INBOUND_READ_ONLY'
        assert c.turn(token,'Use normal replies')['code']=='INBOUND_READ_ONLY'
        c.end_call(token)

        # A separate eligible contact has no P001 stock; do not silently replace it.
        token=c.start_call('TEST-0059')['token']
        c.turn(token,'yes'); c.turn(token,'yes')
        unavailable=c.turn(token,'Send 10 pieces P001')
        assert unavailable['code']=='STOCK_CONSTRAINT' and not unavailable['cart']['lines']
        escalation=c.turn(token,'I want to speak to a sales representative')
        assert escalation['code']=='ESCALATED'

        outside=settings.model_copy(update={'simulation_time':settings.simulation_time.replace(hour=20)})
        c=make_controller(outside,root,database,'rules',scheduled=True)
        token=c.start_inbound(c.inbound.issue('DEMO-0001')['account_token'])['token']
        c.turn(token,'yes'); c.turn(token,'yes')
        assert c.turn(token,'Price P001')['code']=='INBOUND_CATALOGUE'
        c.end_call(token)
        try: c.start_call('TEST-0001')
        except OrderError as exc: assert exc.code=='DO_NOT_CALL'
        else: raise AssertionError('Inbound call restored outbound permission')

        with connection(database) as conn:
            counts={key:conn.execute('SELECT COUNT(*) FROM '+table).fetchone()[0] for key,table in
                    [('orders','orders'),('outbound_attempts','outbound_attempts'),('memories','retailer_memory'),('tickets','escalations')]}
            modes={r['mode']:r['n'] for r in conn.execute('SELECT mode,COUNT(*) AS n FROM sessions GROUP BY mode')}
            balance_errors=conn.execute('''SELECT COUNT(*) FROM inventory i WHERE
                source_units-available_units != COALESCE((SELECT SUM(l.quantity) FROM order_lines l
                JOIN orders o USING(order_id) WHERE o.distributor_id=i.distributor_id AND l.sku_id=i.sku_id),0)''').fetchone()[0]
            inbound_orders=conn.execute("SELECT COUNT(*) FROM orders JOIN sessions USING(session_id) WHERE mode!='outbound'").fetchone()[0]
            negative_stock=conn.execute('SELECT COUNT(*) FROM inventory WHERE available_units<0').fetchone()[0]
            dnc=conn.execute("SELECT do_not_call FROM preferences WHERE retailer_id='R001'").fetchone()[0]
        assert counts=={'orders':1,'outbound_attempts':2,'memories':1,'tickets':1}
        assert modes=={'outbound':2,'inbound_assistance':2}
        assert balance_errors==inbound_orders==negative_stock==0 and dnc==1
        assert receipt['total_paise']==264000 and receipt['lines'][0]['quantity']==15
        return {'stage':9,'passed':True,'modality':'typed rules; simulated playback acknowledgements',
                'voice_validated':False,'paid_api_requests':0,'configured_runtime_database_used':False,
                'controller_recreated_without_database_reset':True,'counts':counts,'sessions_by_mode':modes,
                'stock_balance_errors':balance_errors,'inbound_orders':inbound_orders,'negative_stock_rows':negative_stock,
                'checks':{'early_assent_rejected':True,'stale_playback_rejected':True,'corrected_order_captured_once':True,
                          'confirmed_memory_recalled_in_separate_inbound_call':True,'reservation_visible_in_own_history':True,
                          'shop_stock_remains_unknown':True,'foreign_history_denied':True,'inbound_writes_denied':True,
                          'out_of_stock_requires_alternative_consent':True,'human_request_creates_simulated_ticket':True,
                          'voluntary_dnc_inbound_outside_window_preserves_outbound_opt_out':True},
                'receipt':receipt,'catalogue_after_reservation':catalogue,'own_history':history,
                'metrics_note':'Fixed integration fixtures; counts are not sales conversion, uplift or live voice accuracy.'}


def main():
    settings,root=load_settings()
    report=run(settings,root)
    (root/'results'/'stage9_integration.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k not in {'receipt','catalogue_after_reservation','own_history'}},indent=2))


if __name__=='__main__': main()
