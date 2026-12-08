"""One typed live preference, scoped to a verified consenting retailer.

No transcript extraction, embeddings, raw quotations or model-owned writes.
"""
from datetime import timedelta
import hashlib
import json
from uuid import uuid4

from app.assent import canonical,preference_assent
from app.database import connection
from app.conversation_schema import migrate_conversations
from app.orders import OrderError
from app.workbook import json_text


PHRASES={
    'short':{'keep replies short','keep your replies short','keep responses brief','keep it brief',
             'i prefer short replies','remember i prefer short replies','remember that i prefer short replies',
             'use short replies','जवाब छोटे रखें','मुझे छोटे जवाब चाहिए','छोटे जवाब याद रखें','मुझे संक्षिप्त जवाब पसंद हैं'},
    'normal':{'use normal replies','use normal length replies','use normal-length replies','i prefer normal replies',
              'remember i prefer normal replies','remember that i prefer normal replies','सामान्य जवाब दें','मुझे सामान्य जवाब चाहिए'},
}


def style_from_text(text):
    value=canonical(text)
    if value.startswith('please '): value=value[7:]
    if value.endswith(' please'): value=value[:-7]
    return next((style for style,phrases in PHRASES.items() if value in phrases),None)


def preference_request(text):
    """Route unsupported memory requests to clarification, never to a write."""
    value=canonical(text)
    return style_from_text(text) is not None or any(word in value for word in ('remember','preference','replies','response style','याद रख','जवाब'))


def migrate_memory(database):
    migrate_conversations(database)
    with connection(database) as conn:
        conn.execute('BEGIN IMMEDIATE')
        try:
            row=conn.execute("SELECT value FROM metadata WHERE key='memory_schema_version'").fetchone()
            if row:
                if row['value']!='7': raise ValueError('Unknown memory schema; explicit migration required')
                conn.rollback(); return 'unchanged'
            conn.execute('''CREATE TABLE memory_proposals (
                proposal_id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL REFERENCES sessions(session_id),
                source_input_id TEXT NOT NULL,
                key TEXT NOT NULL CHECK(key='response_style'),
                value TEXT NOT NULL CHECK(value IN ('short','normal')),
                expected_version INTEGER NOT NULL CHECK(expected_version>=0),
                status TEXT NOT NULL CHECK(status IN ('pending','confirmed','cancelled')),
                created_at TEXT NOT NULL, expires_at TEXT NOT NULL,
                confirmation_input_id TEXT,
                UNIQUE(session_id,source_input_id),
                FOREIGN KEY(session_id,source_input_id) REFERENCES conversation_turns(session_id,input_id),
                FOREIGN KEY(session_id,confirmation_input_id) REFERENCES conversation_turns(session_id,input_id))''')
            conn.execute('''CREATE TABLE retailer_memory (
                memory_id TEXT PRIMARY KEY,
                retailer_id TEXT NOT NULL REFERENCES retailers(retailer_id),
                key TEXT NOT NULL CHECK(key='response_style'),
                value TEXT NOT NULL CHECK(value IN ('short','normal')),
                version INTEGER NOT NULL CHECK(version>=1),
                status TEXT NOT NULL CHECK(status IN ('active','superseded')),
                source_session_id TEXT NOT NULL REFERENCES sessions(session_id),
                source_input_id TEXT NOT NULL, confirmation_input_id TEXT NOT NULL,
                created_at TEXT NOT NULL, expires_at TEXT NOT NULL,
                UNIQUE(retailer_id,key,version), UNIQUE(source_session_id,source_input_id),
                FOREIGN KEY(source_session_id,source_input_id) REFERENCES conversation_turns(session_id,input_id),
                FOREIGN KEY(source_session_id,confirmation_input_id) REFERENCES conversation_turns(session_id,input_id))''')
            conn.execute("CREATE UNIQUE INDEX one_active_memory ON retailer_memory(retailer_id,key) WHERE status='active'")
            conn.execute('CREATE INDEX memory_proposal_session ON memory_proposals(session_id,status)')
            conn.execute("INSERT INTO metadata VALUES ('memory_schema_version','7')")
            conn.commit(); return 'created'
        except Exception:
            conn.rollback(); raise


class RetailerMemory:
    def __init__(self,engine,policy):
        self.engine,self.policy=engine,policy
        migrate_memory(engine.database)

    def read(self,token):
        with connection(self.engine.database) as conn:
            s=self.engine._session(conn,token); self.engine._active(s)
            now=self.engine.clock.now().isoformat()
            return [dict(r) for r in conn.execute("SELECT * FROM retailer_memory WHERE retailer_id=? AND status='active' AND created_at<=? AND expires_at>? ORDER BY key LIMIT 1",(s['retailer_id'],now,now))]

    def context(self,token):
        # Exactly one enum fact, about ten tokens; no provenance or free text.
        result={r['key']:r['value'] for r in self.read(token)}
        assert len(json_text(result).encode('ascii'))<=200
        return result

    def pending(self,token):
        with connection(self.engine.database) as conn:
            s=self.engine._session(conn,token); self.engine._active(s)
            pointer=conn.execute('SELECT pending_json FROM conversation_sessions WHERE session_id=?',(s['session_id'],)).fetchone()[0]
            pending=json.loads(pointer) if pointer else {}
            if pending.get('kind')!='preference': return None
            row=conn.execute("SELECT proposal_id,key,value,created_at,expires_at FROM memory_proposals WHERE proposal_id=? AND session_id=? AND status='pending' AND created_at<=? AND expires_at>?",(pending['proposal_id'],s['session_id'],self.engine.clock.now().isoformat(),self.engine.clock.now().isoformat())).fetchone()
            return dict(row) if row else None

    def _source(self,conn,s,input_id,text):
        row=conn.execute('SELECT request_hash,status FROM conversation_turns WHERE session_id=? AND input_id=?',(s['session_id'],input_id)).fetchone()
        digest=hashlib.sha256(json_text({'text':text,'critical_uncertain':False}).encode()).hexdigest()
        if row is None or row['request_hash']!=digest or row['status']!='processing':
            raise OrderError('INVALID_MEMORY_SOURCE','Preference must come from the current reliable retailer turn')

    @staticmethod
    def _cancel(conn,s):
        conn.execute("UPDATE memory_proposals SET status='cancelled' WHERE session_id=? AND status='pending'",(s['session_id'],))
        row=conn.execute('SELECT pending_json FROM conversation_sessions WHERE session_id=?',(s['session_id'],)).fetchone()
        pending=json.loads(row[0]) if row and row[0] else None
        if pending and pending.get('kind')=='preference':
            conn.execute('UPDATE conversation_sessions SET pending_json=NULL WHERE session_id=?',(s['session_id'],))

    def cancel(self,token):
        with self.engine._transaction() as conn:
            s=self.engine._session(conn,token,private=False)
            self._cancel(conn,s)

    def propose(self,token,text,input_id,*,semantic_decision_id=None,semantic_value=None):
        value=semantic_value if semantic_decision_id else style_from_text(text)
        if value not in {'short','normal'}: value=None
        if value is None: raise OrderError('UNSUPPORTED_PREFERENCE','Use brief or normal replies; no other memory type is enabled')
        with self.engine._transaction() as conn:
            s=self.engine._session(conn,token); self.engine._active(s)
            self.engine._outbound(s)
            if semantic_decision_id:
                from app.semantic import validated_decision
                if not validated_decision(conn,s,semantic_decision_id,text,scope='preference_proposal',input_id=input_id,value=value):
                    raise OrderError('INVALID_MEMORY_SOURCE','Preference meaning is not bound to this input')
            if s['state']!='DISCOVERY': raise OrderError('INVALID_STATE','Cancel the readback before proposing a preference')
            self._source(conn,s,input_id,text)
            self._cancel(conn,s)
            version=conn.execute('SELECT COALESCE(MAX(version),0) FROM retailer_memory WHERE retailer_id=?',(s['retailer_id'],)).fetchone()[0]
            now=self.engine.clock.now(); pid='PREF-'+uuid4().hex
            conn.execute('INSERT INTO memory_proposals VALUES (?,?,?,?,?,?,?,?,?,NULL)',(pid,s['session_id'],input_id,'response_style',value,version,'pending',now.isoformat(),(now+timedelta(minutes=self.policy.proposal_minutes)).isoformat()))
            conn.execute('UPDATE conversation_sessions SET pending_json=? WHERE session_id=?',(json_text({'kind':'preference','proposal_id':pid}),s['session_id']))
            self.engine._audit(conn,s,'preference_proposed',{'proposal_id':pid,'key':'response_style','value':value,'source_input_id':input_id})
        return {'proposal_id':pid,'key':'response_style','value':value}

    def confirm(self,token,proposal_id,text,input_id,*,semantic_decision_id=None):
        if not semantic_decision_id and not preference_assent(text): raise OrderError('EXPLICIT_PREFERENCE_CONFIRMATION_REQUIRED','Explicitly confirm this preference')
        with self.engine._transaction() as conn:
            s=self.engine._session(conn,token); self.engine._active(s)
            self.engine._outbound(s)
            if semantic_decision_id:
                from app.semantic import validated_decision
                if not validated_decision(conn,s,semantic_decision_id,text,scope='preference',input_id=input_id,proposal_id=proposal_id):
                    raise OrderError('EXPLICIT_PREFERENCE_CONFIRMATION_REQUIRED','Confirm the current preference without conditions')
            if s['state']!='DISCOVERY': raise OrderError('INVALID_STATE','A preference cannot confirm an order')
            self._source(conn,s,input_id,text)
            row=conn.execute("SELECT * FROM memory_proposals WHERE proposal_id=? AND session_id=? AND status='pending'",(proposal_id,s['session_id'])).fetchone()
            pending=conn.execute('SELECT pending_json FROM conversation_sessions WHERE session_id=?',(s['session_id'],)).fetchone()[0]
            if row is None or not pending or json.loads(pending)!={'kind':'preference','proposal_id':proposal_id}:
                raise OrderError('PREFERENCE_PROPOSAL_MISSING','Ask for a fresh preference proposal')
            now=self.engine.clock.now()
            if not row['created_at']<=now.isoformat()<row['expires_at']:
                raise OrderError('PREFERENCE_PROPOSAL_EXPIRED','Please request the preference again')
            version=conn.execute('SELECT COALESCE(MAX(version),0) FROM retailer_memory WHERE retailer_id=?',(s['retailer_id'],)).fetchone()[0]
            if version!=row['expected_version']:
                raise OrderError('PREFERENCE_PROPOSAL_STALE','A newer preference was confirmed; request this change again')
            active=conn.execute("SELECT * FROM retailer_memory WHERE retailer_id=? AND status='active' AND created_at<=? AND expires_at>?",(s['retailer_id'],now.isoformat(),now.isoformat())).fetchone()
            if active and active['value']==row['value']:
                result=dict(active)
            else:
                conn.execute("UPDATE retailer_memory SET status='superseded' WHERE retailer_id=? AND status='active'",(s['retailer_id'],))
                mid='MEM-'+uuid4().hex
                conn.execute('INSERT INTO retailer_memory VALUES (?,?,?,?,?,?,?,?,?,?,?)',(mid,s['retailer_id'],row['key'],row['value'],version+1,'active',s['session_id'],row['source_input_id'],input_id,now.isoformat(),(now+timedelta(days=self.policy.expiry_days)).isoformat()))
                result=dict(conn.execute('SELECT * FROM retailer_memory WHERE memory_id=?',(mid,)).fetchone())
            conn.execute("UPDATE memory_proposals SET status='confirmed',confirmation_input_id=? WHERE proposal_id=?",(input_id,proposal_id))
            conn.execute('UPDATE conversation_sessions SET pending_json=NULL WHERE session_id=?',(s['session_id'],))
            self.engine._audit(conn,s,'preference_confirmed',{'memory_id':result['memory_id'],'version':result['version'],'source_input_id':row['source_input_id'],'confirmation_input_id':input_id})
            return result
