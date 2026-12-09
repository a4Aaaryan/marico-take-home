"""Backend-owned confirmation questions, independent of general chat memory."""
import hashlib
import json

from app.database import connection
from app.orders import OrderError


PROPOSALS = {'CALLBACK_PROPOSED':'callback','PREFERENCE_PROPOSED':'preference',
             'SUMMARY_PLAYING':'current_order','CORRECTED_SUMMARY':'current_order'}


def confirmation_target(c, token, scope):
    pending = json.loads(c._settings(token)['pending_json'] or '{}')
    if scope=='current_order':
        summary = c._summary(token)
        if not summary or c.engine.session_state(token)['state'] not in {'SUMMARY_PLAYING','AWAITING_CONFIRMATION'}:
            return None
        key,review,prompt = summary.playback.model_dump(),summary.text,summary.text
    elif scope=='callback' and pending.get('kind')=='callback':
        key,review = pending,pending
        at = pending['at']
        prompt = c._msg(token,'callback_prompt',at=at)
    elif scope=='preference' and pending.get('kind')=='preference':
        with connection(c.engine.database) as conn:
            session=c.engine._session(conn,token,private=False)
            row=conn.execute("SELECT key,value FROM memory_proposals WHERE proposal_id=? AND session_id=? AND status='pending'",
                             (pending['proposal_id'],session['session_id'])).fetchone()
        if not row:
            return None
        key,review = pending,dict(row)
        from app.localization import style_label
        prompt=c._msg(token,'preference_prompt',style=style_label(c._settings(token)['language'],row['value']))
    else:
        return None
    presentation=c._agent_memory.get(token,{}).get('proposal_nonce') if scope in {'callback','preference'} else None
    digest=hashlib.sha256(json.dumps({'scope':scope,'key':key,'presentation':presentation},sort_keys=True,separators=(',',':')).encode()).hexdigest()
    # A temporary language change must not silently rewrite the question that
    # was actually presented. A new proposal presentation may replace it.
    anchor=c._agent_memory.get(token,{}).get('confirmation')
    if scope in {'callback','preference'} and anchor and anchor['key']==digest:
        prompt=anchor['prompt']
    return {'scope':scope,'key':digest,'review':review,'prompt':prompt}


def proposal_wording(c, token, latest, wording):
    scope=PROPOSALS.get((latest or {}).get('code'))
    if scope not in {'callback','preference'}:
        return wording
    target=confirmation_target(c,token,scope)
    if target and not wording.rstrip().endswith(target['prompt']):
        return wording.rstrip()+'\n'+target['prompt']
    return wording


def record_confirmation(c, token, response, retailer_text):
    memory=c._agent_memory.setdefault(token,{})
    scope=PROPOSALS.get(response['code'])
    if scope:
        target=confirmation_target(c,token,scope)
        if target:
            memory['confirmation']={**target,'intervened':False,'last_exchange':None,
                **({'response_id':response['response_id']} if response.get('response_id') else {})}
        return
    anchor=memory.get('confirmation')
    if anchor:
        current=confirmation_target(c,token,anchor['scope'])
        if not current or current['key']!=anchor['key']:
            memory.pop('confirmation',None)
        else:
            anchor.update(intervened=True,last_exchange={'retailer':retailer_text[:1000],'assistant':response['reply'][:1200]})


def approval_context(c, token, scope):
    current=confirmation_target(c,token,scope)
    anchor=c._agent_memory.get(token,{}).get('confirmation')
    if not current or not anchor or anchor['key']!=current['key'] or anchor['prompt']!=current['prompt']:
        raise OrderError('APPROVAL_CONTEXT_REQUIRED','Present a fresh confirmation question for the exact current target before requesting approval.')
    from app.turn_execution import current_execution
    execution=current_execution()
    if execution and execution.enforce_presentation:
        delivered=c.delivery.get(anchor.get('response_id'))
        presented=delivered.get('completed_at') if scope=='current_order' and c.settings and c.settings.order_review_mode=='audio' else delivered.get('presented_at')
        if presented is None or execution.speech_started_at <= presented:
            raise OrderError('APPROVAL_STARTED_TOO_EARLY','This speech began before the exact review or confirmation question was presented. Present it and obtain a fresh answer.')
    return {**current,'intervened':anchor['intervened'],'last_exchange':anchor['last_exchange']}
