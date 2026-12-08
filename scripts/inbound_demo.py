"""Disposable read-only inbound proof, including a do-not-call retailer."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from app.database import connection
from app.orders import OrderError
from app.settings import load_settings
from scripts.chat import make_controller


def main():
    settings,root=load_settings(); (root/'runtime').mkdir(exist_ok=True)
    with TemporaryDirectory(prefix='stage8_inbound_',dir=root/'runtime') as scratch:
        c=make_controller(settings,root,Path(scratch)/'inbound.sqlite3','rules',scheduled=True)
        account=c.inbound.issue('DEMO-0001')
        opened=c.start_inbound(account['account_token']); token=opened.pop('token')
        responses=[opened,c.turn(token,'yes'),c.turn(token,'yes')]
        assert all(r['inquiry'] is None for r in responses)
        for text in ['What is the price of P001?','What is my stock of P001?',
                     'My purchase history','Show R063 purchase history','Send 10 pieces P001','yes']:
            responses.append({'input':text,'response':c.turn(token,text)})
        assert responses[3]['response']['code']=='INBOUND_CATALOGUE'
        assert responses[4]['response']['inquiry']['quantity'] is None
        assert responses[6]['response']['code']=='PRIVACY_DENIED'
        assert responses[7]['response']['code']=='INBOUND_READ_ONLY'
        c.end_call(token)
        try:
            c.start_call('TEST-0001')
        except OrderError as exc:
            outbound_still_blocked=exc.code=='DO_NOT_CALL'
        else: outbound_still_blocked=False
        with connection(c.engine.database) as conn:
            orders=conn.execute('SELECT COUNT(*) FROM orders').fetchone()[0]
            attempts=conn.execute('SELECT COUNT(*) FROM outbound_attempts').fetchone()[0]
            unchanged=conn.execute('SELECT COUNT(*) FROM inventory WHERE available_units!=source_units').fetchone()[0]==0
        report={'stage':8,'modality':'typed diagnostic; no model or speech inference','responses':responses,
                'outbound_dnc_still_blocked':outbound_still_blocked,'outbound_attempts':attempts,
                'captured_orders':orders,'distributor_stock_unchanged':unchanged,
                'retailer_stock':'unknown; no stock-writing feature enabled','authentication':'server-issued simulated account session, not production authentication',
                'paid_api_requests':0,'voice_validated':False,
                'passed':outbound_still_blocked and orders==0 and attempts==0 and unchanged}
    path=root/'results'/'stage8_inbound_demo.json'; path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k!='responses'},indent=2))
    if not report['passed']: raise SystemExit(1)


if __name__=='__main__': main()
