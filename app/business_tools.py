"""Session-scoped reads and non-order outcomes. No retailer ID from the model."""
from datetime import datetime,timedelta
import json
from uuid import uuid4

from app.database import connection
from app.orders import OrderEngine,OrderError
from app.statistics import StatisticalPolicy
from app.workbook import json_text


class BusinessTools:
    def __init__(self,engine: OrderEngine,*,pitch_limit=2,rejection_cooldown_days=30):
        self.engine=engine
        self.statistics=StatisticalPolicy(engine,pitch_limit=pitch_limit)
        self.rejection_cooldown_days=rejection_cooldown_days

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

    def escalate(self,token: str,kind: str,detail: str,*,allow_unverified: bool=False) -> dict:
        if kind not in {'complaint','human_request','commercial_request','unclear_speech','unsupported_language'}:
            raise ValueError('Unknown escalation type')
        with self.engine._transaction() as conn:
            s=self.engine._session(conn,token,private=not allow_unverified)
            if s['state']=='CLOSED':
                raise OrderError('SESSION_CLOSED','Session is closed')
            existing=conn.execute('SELECT ticket_id,detail FROM escalations WHERE session_id=? AND kind=? AND status=? ORDER BY created_at LIMIT 1',(s['session_id'],kind,'simulated_open')).fetchone()
            ticket=existing['ticket_id'] if existing else 'TKT-'+uuid4().hex
            if not existing:
                conn.execute('INSERT INTO escalations VALUES (?,?,?,?,?,?,?)',(ticket,s['session_id'],s['retailer_id'],kind,detail[:300],'simulated_open',self.engine.clock.now().isoformat()))
            elif detail[:300]!=existing['detail']:
                conn.execute('UPDATE escalations SET detail=? WHERE ticket_id=?',((existing['detail']+'; '+detail)[:300],ticket))
            payload={'kind':'escalated','ticket_id':ticket,'reason':kind,'status':'simulated_open','terminal':False}
            self.engine._audit(conn,s,'ticket_recorded',{**payload,'retailer_statement':detail[:300],'reused':bool(existing)})
            return payload

    def callback(self,token: str,at: datetime,source_input_id: str) -> dict:
        if at.utcoffset()!=timedelta(hours=5,minutes=30) or at<=self.engine.clock.now():
            raise OrderError('INVALID_CALLBACK_TIME','Confirm a future absolute IST timestamp')
        with self.engine._transaction() as conn:
            s=self.engine._session(conn,token)
            self.engine._outbound(s)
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
            self.engine._outbound(s)
            if s['state']=='CLOSED':
                raise OrderError('SESSION_CLOSED','Session is closed')
            existing=conn.execute('SELECT insight_id FROM insights WHERE session_id=? AND detail=?',(s['session_id'],detail[:300])).fetchone()
            insight=existing[0] if existing else 'INS-'+uuid4().hex
            if not existing:
                conn.execute('INSERT INTO insights VALUES (?,?,?,?,?)',(insight,s['session_id'],s['retailer_id'],detail[:300],self.engine.clock.now().isoformat()))
            payload={'kind':'insight','insight_id':insight,'source':'retailer','independently_verified':False,'terminal':False}
            self.engine._audit(conn,s,'insight_recorded',payload)
            return payload

    def events(self,token):
        with connection(self.engine.database) as conn:
            s=self.engine._session(conn,token,private=False)
            tickets=[{'kind':'escalated',**dict(row),'terminal':False} for row in conn.execute(
                'SELECT ticket_id,kind AS reason,status FROM escalations WHERE session_id=? ORDER BY created_at',(s['session_id'],))]
            insights=[{'kind':'insight',**dict(row),'source':'retailer','independently_verified':False,'terminal':False} for row in conn.execute(
                'SELECT insight_id,detail FROM insights WHERE session_id=? ORDER BY created_at',(s['session_id'],))]
            return tickets+insights

    def cross_sell(self,token: str) -> dict | None:
        return self.statistics.cross_sell(token)

    def replenishment(self,token: str) -> list[dict]:
        return self.statistics.primary(token)

    def reject_sku(self,token: str,sku_id: str) -> None:
        with self.engine._transaction() as conn:
            s=self.engine._session(conn,token)
            self.engine._outbound(s)
            conn.execute('INSERT INTO recommendation_rejections VALUES (?,?,?,?) ON CONFLICT(retailer_id,sku_id) DO UPDATE SET source_session=excluded.source_session,expires_at=excluded.expires_at',(s['retailer_id'],sku_id,s['session_id'],(self.engine.clock.now()+timedelta(days=self.rejection_cooldown_days)).isoformat()))
            self.engine._audit(conn,s,'recommendation_rejected',{'sku_id':sku_id})
