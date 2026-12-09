"""Bind semantic decisions to a real input and its exact confirmation target.

Only the controller writes these records. The order/memory cores check the
record, session, request digest and target before accepting natural assent.
No model-supplied ID can authorize a tool, and no raw transcript is stored here.
"""
import hashlib
import json
import re
from uuid import uuid4

from app.database import connection
from app.workbook import json_text


def migrate_semantic(database):
    with connection(database) as conn:
        conn.execute('''CREATE TABLE IF NOT EXISTS dialogue_decisions (
            decision_id TEXT PRIMARY KEY,
            session_id TEXT NOT NULL REFERENCES sessions(session_id),
            input_id TEXT NOT NULL,
            request_hash TEXT NOT NULL,
            decision_json TEXT NOT NULL,
            target_json TEXT NOT NULL,
            UNIQUE(session_id,input_id),
            FOREIGN KEY(session_id,input_id) REFERENCES conversation_turns(session_id,input_id))''')


def record_decision(engine, token, input_id, text, decision, target, *, qualifiers=None):
    digest=hashlib.sha256(json_text({'text':text,'critical_uncertain':False}).encode()).hexdigest()
    # Keep typed meaning and enum preferences, not raw user quotations or notes.
    meaning={'assent':decision.assent,'actions':[
        {'action':a.action,'preference_key':a.preference_key,'preference_value':a.preference_value}
        for a in decision.actions]}
    if qualifiers is not None:
        meaning['qualifiers'] = qualifiers
    with engine._transaction() as conn:
        s=engine._session(conn,token,private=False)
        row=conn.execute('SELECT request_hash,status FROM conversation_turns WHERE session_id=? AND input_id=?',(s['session_id'],input_id)).fetchone()
        if not row or row['request_hash']!=digest or row['status']!='processing':
            raise ValueError('Semantic decision must belong to the current input')
        decision_id='DEC-'+uuid4().hex
        conn.execute('INSERT INTO dialogue_decisions VALUES (?,?,?,?,?,?)',
                     (decision_id,s['session_id'],input_id,digest,json_text(meaning),json_text(target)))
        return decision_id


def validated_decision(conn, session, decision_id, text, *, scope, input_id=None, playback=None, proposal_id=None, value=None):
    if not decision_id: return False
    exists=conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='dialogue_decisions'").fetchone()
    if not exists: return False
    row=conn.execute('''SELECT d.*,t.request_hash AS original_hash FROM dialogue_decisions d
        JOIN conversation_turns t ON t.session_id=d.session_id AND t.input_id=d.input_id
        WHERE d.decision_id=? AND d.session_id=?''',(decision_id,session['session_id'])).fetchone()
    digest=hashlib.sha256(json_text({'text':text,'critical_uncertain':False}).encode()).hexdigest()
    if not row or row['request_hash']!=digest or row['original_hash']!=digest: return False
    if input_id is not None and row['input_id']!=input_id: return False
    meaning=json.loads(row['decision_json']); target=json.loads(row['target_json'])
    actions=meaning['actions']
    if scope=='preference_proposal':
        return target['state']=='DISCOVERY' and any(a['action']=='preference' and a['preference_key']=='response_style' and a['preference_value']==value for a in actions)
    if meaning['assent']!='affirmative': return False
    # Independent vetoes for visible conditions/corrections. This is a reject
    # guard, not an acceptance phrase list; semantic approval is still required.
    qualifiers = meaning.get('qualifiers')
    if qualifiers is not None:
        expected = {'order':'current_order','callback':'callback','preference':'preference'}.get(scope)
        if qualifiers.get('unconditional') is not True or qualifiers.get('has_correction') is not False or qualifiers.get('scope') != expected:
            return False
        if qualifiers.get('verification_required') and not approval_agrees(qualifiers,qualifiers.get('independent_verification',{})):
            return False
        if qualifiers.get('verification_required') and (
            not qualifiers.get('confirmation_key') or qualifiers['confirmation_key']!=target.get('confirmation_key')
        ):
            return False
    elif re.search(r"\b(?:if|unless|but|not yet)\b|\bprovided that\b|^(?:wait|hold on)\b|\b(?:do not|don.t)\s+(?:place|confirm|save|book|proceed)|subject to|only when|अगर|लेकिन|शर्त|मत करें|पुष्टि नहीं",text,re.I):
        return False
    if scope=='order':
        return (target['state']=='AWAITING_CONFIRMATION' and target.get('playback')==playback
                and len(actions)==1 and actions[0]['action']=='confirm')
    if scope=='callback':
        return (target.get('pending',{}).get('kind')=='callback'
                and len(actions)==1 and actions[0]['action']=='confirm')
    if scope=='preference':
        return (target['state']=='DISCOVERY' and target.get('pending',{}).get('proposal_id')==proposal_id
                and len(actions)==1 and actions[0]['action'] in {'confirm','confirm_preference'})
    return False


def approval_agrees(proposed, verdict):
    """A second interpretation must agree; this never replaces target binding."""
    return (proposed.get('unconditional') is True and proposed.get('has_correction') is False
            and verdict.get('decision')=='approve' and verdict.get('matches_target') is True
            and verdict.get('scope')==proposed.get('scope')
            and verdict.get('scope') in {'current_order','callback','preference'})
