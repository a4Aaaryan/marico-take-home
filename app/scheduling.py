"""CPU call admission, not telephony. Recheck inside session creation transaction."""
from datetime import date,datetime,timedelta
from uuid import uuid4

from app.database import connection
from app.orders import OrderError
from app.policy_schema import migrate_policy


DEMO_CONTACTS=('TEST-0063','TEST-0059','TEST-0083','TEST-0042')
MESSAGES={
    'DO_NOT_CALL':'Outbound calling is disabled for this retailer.',
    'OUTSIDE_WINDOW':'Outside the preferred calling window.',
    'LANGUAGE_NOT_VERIFIED':'Preferred-language voice review is pending; this contact is not enabled for scheduled outreach.',
    'INVALID_CALLBACK':'This appointment is missing, not due, cancelled, already attempted, or belongs to another retailer.',
    'ATTEMPT_INTERVAL':'A recent call attempt blocks unsolicited follow-up within the contact interval.',
    'WEEKLY_LIMIT':'The rolling seven-day contact attempt limit blocks unsolicited follow-up.',
    'REFUSAL_COOLDOWN':'The retailer recently declined; the refusal cooldown is active.',
    'RECENT_ORDER':'A recent captured order suppresses unsolicited follow-up for the contact interval.',
}


class Scheduler:
    def __init__(self,engine,policy,verified_languages=(),*,candidate_demo=False,settings=None):
        self.engine,self.policy=engine,policy
        self.verified_languages=set(verified_languages)
        self.candidate_demo=candidate_demo
        self.settings=settings
        migrate_policy(engine.database)

    def _decision(self,conn,retailer,*,language=None,callback_id=None,candidate_demo=False):
        now=self.engine.clock.now()
        rid=retailer['retailer_id']
        p=conn.execute('SELECT * FROM preferences WHERE retailer_id=?',(rid,)).fetchone()
        reasons=[]
        if p['do_not_call']: reasons.append('DO_NOT_CALL')
        callback=None
        if callback_id:
            callback=conn.execute('''SELECT c.* FROM callbacks c LEFT JOIN outbound_attempts a USING(callback_id)
                WHERE c.callback_id=? AND c.retailer_id=? AND c.status='pending' AND c.due_at<=? AND a.attempt_id IS NULL''',
                                  (callback_id,rid,now.isoformat())).fetchone()
            if callback is None: reasons.append('INVALID_CALLBACK')
        start,end=p['calling_window'].split('-')
        in_window=start<=now.strftime('%H:%M')<end
        outside=bool(callback and callback['consent_outside_window'] and self.policy.allow_consented_callback_outside_window)
        if not in_window and not outside: reasons.append('OUTSIDE_WINDOW')
        from app.languages import pipeline_available
        supported=pipeline_available(language or p['language'],self.settings,mode=('spoken' if self.settings.tts_enabled else 'microphone') if self.settings else 'microphone')
        allowed_demo=candidate_demo and supported
        if not supported or (not allowed_demo and (p['language'] not in self.verified_languages or language not in {None,p['language']})):
            reasons.append('LANGUAGE_NOT_VERIFIED')
        if not callback:
            lower=(now-timedelta(hours=self.policy.unsolicited_interval_hours)).isoformat()
            if conn.execute('SELECT 1 FROM outbound_attempts WHERE retailer_id=? AND created_at>? AND created_at<=? LIMIT 1',(rid,lower,now.isoformat())).fetchone():
                reasons.append('ATTEMPT_INTERVAL')
            count=conn.execute('SELECT COUNT(*) FROM outbound_attempts WHERE retailer_id=? AND created_at>? AND created_at<=?',
                               (rid,(now-timedelta(days=7)).isoformat(),now.isoformat())).fetchone()[0]
            if count>=self.policy.max_attempts_seven_days: reasons.append('WEEKLY_LIMIT')
            if conn.execute("SELECT 1 FROM call_outcomes o JOIN sessions s USING(session_id) WHERE s.retailer_id=? AND o.kind='refusal' AND o.created_at>? AND o.created_at<=? LIMIT 1",
                            (rid,(now-timedelta(days=self.policy.refusal_cooldown_days)).isoformat(),now.isoformat())).fetchone():
                reasons.append('REFUSAL_COOLDOWN')
            if conn.execute('SELECT 1 FROM orders WHERE retailer_id=? AND created_at>? AND created_at<=? LIMIT 1',(rid,lower,now.isoformat())).fetchone():
                reasons.append('RECENT_ORDER')
        latest=conn.execute('SELECT MAX(order_date) FROM purchase_history WHERE retailer_id=? AND order_date<=?',(rid,now.date().isoformat())).fetchone()[0]
        captured=conn.execute('SELECT MAX(created_at) FROM orders WHERE retailer_id=? AND created_at<=?',(rid,now.isoformat())).fetchone()[0]
        if captured:
            latest=max(latest or '0001-01-01',datetime.fromisoformat(captured).date().isoformat())
        elapsed=(now.date()-date.fromisoformat(latest)).days if latest else None
        urgency=elapsed/p['frequency_days'] if elapsed is not None else None
        return {'contact_id':retailer['contact_id'],'retailer_id':rid,'name':retailer['name'],
                'preferred_language':p['language'],'calling_window':p['calling_window'],
                'eligible':not reasons,'reason_codes':reasons,'callback_id':callback_id,
                'callback_due_at':callback['due_at'] if callback else None,'consented_callback':bool(callback),
                'elapsed_days':elapsed,'retailer_cadence_days':p['frequency_days'],'urgency':urgency,
                'due_by_cadence':urgency is not None and urgency>=1,
                'language_mode':'candidate_demo' if allowed_demo else 'verified_preferred_language',
                'outside_window_override':outside}

    def evaluate(self,contact_id,*,language=None,callback_id=None,candidate_demo=False):
        with connection(self.engine.database) as conn:
            row=conn.execute('SELECT * FROM retailers WHERE contact_id=?',(contact_id,)).fetchone()
            if row is None: raise OrderError('UNKNOWN_CONTACT','Unknown simulated contact')
            return self._decision(conn,row,language=language,callback_id=callback_id,candidate_demo=candidate_demo)

    def queue(self,*,candidate_demo=False,language=None):
        """Operator preview only; this never starts a call or claims a callback."""
        with connection(self.engine.database) as conn:
            result=[]
            for row in conn.execute('SELECT * FROM retailers ORDER BY retailer_id'):
                callback=conn.execute('''SELECT c.callback_id FROM callbacks c LEFT JOIN outbound_attempts a USING(callback_id)
                    WHERE c.retailer_id=? AND c.status='pending' AND c.due_at<=? AND a.attempt_id IS NULL ORDER BY c.due_at,c.callback_id LIMIT 1''',
                                      (row['retailer_id'],self.engine.clock.now().isoformat())).fetchone()
                result.append(self._decision(conn,row,language=language,callback_id=callback[0] if callback else None,candidate_demo=candidate_demo))
        result.sort(key=lambda r:(not r['eligible'],not r['consented_callback'],r['callback_due_at'] or '',
                                  -(r['urgency'] if r['urgency'] is not None else -1),-(r['elapsed_days'] or 0),r['retailer_id']))
        return result

    def admission(self,language,callback_id=None):
        scheduler=self
        class Admission:
            def check(self,conn,retailer):
                self.decision=scheduler._decision(conn,retailer,language=language,callback_id=callback_id,candidate_demo=scheduler.candidate_demo)
                if self.decision['reason_codes']:
                    code=self.decision['reason_codes'][0]
                    raise OrderError(code,MESSAGES[code])
                return self.decision['outside_window_override']

            def record(self,conn,retailer,session_id):
                conn.execute('INSERT INTO outbound_attempts VALUES (?,?,?,?,?,?)',
                             ('ATT-'+uuid4().hex,session_id,retailer['retailer_id'],callback_id,
                              'callback' if callback_id else 'unsolicited',scheduler.engine.clock.now().isoformat()))
        return Admission()
