"""Session-scoped reads and non-order outcomes. No retailer ID from the model."""
from datetime import datetime,timedelta
import json
from uuid import uuid4

from app.database import connection
from app.orders import OrderEngine,OrderError
from app.workbook import json_text


class BusinessTools:
    def __init__(self,engine: OrderEngine):
        self.engine=engine

    def context(self,token: str) -> dict:
        with connection(self.engine.database) as conn:
            s=self.engine._session(conn,token)
            r=conn.execute('SELECT name,language FROM retailers WHERE retailer_id=?',(s['retailer_id'],)).fetchone()
            p=conn.execute('SELECT calling_window,cross_sell_hint,preferred_brands FROM preferences WHERE retailer_id=?',(s['retailer_id'],)).fetchone()
            history=[dict(h) for h in conn.execute('SELECT h.sku_id,h.order_date,h.last_quantity,h.previous_quantity,h.average_monthly_quantity,p.name,p.pack_size FROM purchase_history h JOIN products p USING(sku_id) WHERE retailer_id=? ORDER BY order_date DESC',(s['retailer_id'],))]
            return {'retailer_name':r['name'],'preferred_language':r['language'],'preferences':dict(p),'history':history}

    def close(self,token: str,kind: str,detail: dict | None = None,*,allow_unverified: bool = False) -> dict:
        allowed={'refusal','do_not_call','insight','escalated','callback','wrong_retailer','ended','disconnected'}
        if kind not in allowed:
            raise ValueError('Unknown outcome kind')
        with self.engine._transaction() as conn:
            s=self.engine._session(conn,token,private=not allow_unverified)
            return self._finish(conn,s,kind,detail or {})

    def _finish(self,conn,s,kind,payload):
        existing=conn.execute('SELECT * FROM call_outcomes WHERE session_id=?',(s['session_id'],)).fetchone()
        if existing:
            return {'kind':existing['kind'],**json.loads(existing['detail_json'])}
        if s['state']=='CLOSED' and s['closed_reason']=='order_reserved':
            raise OrderError('SESSION_CLOSED','An order has already been captured')
        conn.execute("UPDATE sessions SET state='CLOSED',closed_reason=?,summary_json=NULL,summary_completed_at=NULL,generation=generation+1 WHERE session_id=?",(kind,s['session_id']))
        conn.execute('INSERT INTO call_outcomes VALUES (?,?,?,?)',(s['session_id'],kind,json_text(payload),self.engine.clock.now().isoformat()))
        self.engine._audit(conn,s,'call_'+kind,payload)
        return {'kind':kind,**payload}

    def do_not_call(self,token: str) -> dict:
        # Opt-out applies immediately, including before identity confirmation.
        with self.engine._transaction() as conn:
            s=self.engine._session(conn,token,private=False)
            conn.execute('UPDATE preferences SET do_not_call=1 WHERE retailer_id=?',(s['retailer_id'],))
            conn.execute("UPDATE callbacks SET status='cancelled' WHERE retailer_id=? AND status='pending'",(s['retailer_id'],))
            conn.execute("UPDATE sessions SET state='CLOSED',closed_reason='do_not_call',summary_json=NULL,summary_completed_at=NULL,generation=generation+1 WHERE retailer_id=? AND state!='CLOSED'",(s['retailer_id'],))
            self.engine._audit(conn,s,'do_not_call_updated')
            conn.execute('INSERT INTO call_outcomes VALUES (?,?,?,?) ON CONFLICT(session_id) DO NOTHING',(s['session_id'],'do_not_call',json_text({}),self.engine.clock.now().isoformat()))
        return {'kind':'do_not_call'}

    def escalate(self,token: str,kind: str,detail: str) -> dict:
        if kind not in {'complaint','human_request','commercial_request','unclear_speech','unsupported_language'}:
            raise ValueError('Unknown escalation type')
        with self.engine._transaction() as conn:
            s=self.engine._session(conn,token)
            if s['state']=='CLOSED':
                raise OrderError('SESSION_CLOSED','Session is closed')
            ticket='TKT-'+uuid4().hex
            conn.execute('INSERT INTO escalations VALUES (?,?,?,?,?,?,?)',(ticket,s['session_id'],s['retailer_id'],kind,detail[:300],'simulated_open',self.engine.clock.now().isoformat()))
            return self._finish(conn,s,'escalated',{'ticket_id':ticket,'reason':kind,'status':'simulated_open'})

    def callback(self,token: str,at: datetime,source_input_id: str) -> dict:
        if at.utcoffset()!=timedelta(hours=5,minutes=30) or at<=self.engine.clock.now():
            raise OrderError('INVALID_CALLBACK_TIME','Confirm a future absolute IST timestamp')
        with self.engine._transaction() as conn:
            s=self.engine._session(conn,token)
            if s['state']=='CLOSED':
                raise OrderError('SESSION_CLOSED','Session is closed')
            p=conn.execute('SELECT do_not_call,calling_window FROM preferences WHERE retailer_id=?',(s['retailer_id'],)).fetchone()
            if p['do_not_call']:
                raise OrderError('DO_NOT_CALL','Do-not-call overrides callback consent')
            start,end=p['calling_window'].split('-')
            outside=not start<=at.strftime('%H:%M')<end
            callback_id='CB-'+uuid4().hex
            conn.execute('INSERT INTO callbacks VALUES (?,?,?,?,?,?,?,?)',(callback_id,s['session_id'],s['retailer_id'],at.isoformat(),'pending',int(outside),source_input_id,self.engine.clock.now().isoformat()))
            return self._finish(conn,s,'callback',{'callback_id':callback_id,'due_at':at.isoformat(),'consent_outside_window':outside})

    def insight(self,token: str,detail: str) -> dict:
        with self.engine._transaction() as conn:
            s=self.engine._session(conn,token)
            if s['state']=='CLOSED':
                raise OrderError('SESSION_CLOSED','Session is closed')
            insight='INS-'+uuid4().hex
            conn.execute('INSERT INTO insights VALUES (?,?,?,?,?)',(insight,s['session_id'],s['retailer_id'],detail[:300],self.engine.clock.now().isoformat()))
            return self._finish(conn,s,'insight',{'insight_id':insight})

    def cross_sell(self,token: str) -> dict | None:
        context=self.context(token)
        products=self.engine.catalogue(token)
        cart={l.sku_id for l in self.engine.cart(token).lines}
        if not cart:
            return None
        hint=context['preferences']['cross_sell_hint']
        mappings={
            'Saffola Gold replenishment':['P006','P007'],
            'Saffola Oats cross-sell':['P009','P010','P011'],
            'Livon / Set Wet personal care cross-sell':['P012','P013','P014','P015'],
            'Parachute 200 ml to 500 ml trade-up':['P001'] if 'P002' in cart else [],
        }
        candidates=mappings.get(hint,[])
        history={h['sku_id']:h for h in context['history']}
        with connection(self.engine.database) as conn:
            s=self.engine._session(conn,token)
            rejected={r[0] for r in conn.execute('SELECT sku_id FROM recommendation_rejections WHERE retailer_id=? AND expires_at>?',(s['retailer_id'],self.engine.clock.now().isoformat()))}
        valid=[p for p in products if p['sku_id'] in candidates and p['sku_id'] not in cart|rejected and p['available_units']>=p['moq_units']]
        valid.sort(key=lambda p:(p['sku_id'] not in history,p['sku_id']))
        if not valid:
            return None
        p=valid[0]
        return {**p,'reason_codes':['own_cross_sell_hint','in_stock']+(['own_purchase_history'] if p['sku_id'] in history else []),'own_history':history.get(p['sku_id'])}

    def reject_sku(self,token: str,sku_id: str) -> None:
        with self.engine._transaction() as conn:
            s=self.engine._session(conn,token)
            conn.execute('INSERT INTO recommendation_rejections VALUES (?,?,?,?) ON CONFLICT(retailer_id,sku_id) DO UPDATE SET source_session=excluded.source_session,expires_at=excluded.expires_at',(s['retailer_id'],sku_id,s['session_id'],(self.engine.clock.now()+timedelta(days=30)).isoformat()))
            self.engine._audit(conn,s,'recommendation_rejected',{'sku_id':sku_id})
