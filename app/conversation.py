"""Stage 3 controller: grounded text flows with pluggable interpretation.

Per-session input IDs prevent re-executing uncertain turns. A crash between a tool
write and response storage returns TURN_UNCERTAIN on retry, never another write.
Order commitment retains the independent Stage 2 transaction/confirmation gate.
"""
from datetime import datetime,timedelta
import hashlib
import json
import re
from threading import RLock
from uuid import uuid4

from app.business_tools import BusinessTools
from app.assent import identity_assent,permission_assent,identity_claim_name,identity_name_match
from app.catalogue import normalise,quantity_and_unit,resolve_products
from app.contracts import ActionProposal,CartEdit,ConfirmationEvidence,OrderSummary,State,SummaryPlayback
from app.conversation_schema import migrate_conversations
from app.database import connection
from app.interpreters import Interpreter,RuleInterpreter,is_assent
from app.orders import OrderEngine,OrderError
from app.languages import pipeline_available,canonical_language,LANGUAGES
from app.localization import message
from app.workbook import json_text
from app.dialogue import ModelDialogue
from app.agent import ToolAgentDialogue


class ConversationController(ToolAgentDialogue,ModelDialogue):
    def __init__(self,engine: OrderEngine,interpreter: Interpreter | None = None,*,settings=None,contact_policy=None,verified_languages=(),candidate_demo=False,memory_enabled=False,memory_policy=None,inbound_enabled=False,inbound_policy=None):
        self.engine=engine
        self.settings=settings
        from app.settings import ContactPolicy
        policy=contact_policy or ContactPolicy()
        self.tools=BusinessTools(engine,pitch_limit=policy.pitch_limit,rejection_cooldown_days=policy.rejection_cooldown_days)
        self.interpreter=interpreter or RuleInterpreter()
        self._lock=RLock()
        migrate_conversations(engine.database)
        from app.semantic import migrate_semantic
        migrate_semantic(engine.database)
        self._dialogue_history={}
        self._agent_references={}
        self._agent_requests={}
        self._agent_post_order={}
        self._agent_memory={}
        from app.delivery import DeliveryLedger
        self.delivery=DeliveryLedger()
        self.memory=None
        if memory_enabled:
            from app.memory import RetailerMemory
            from app.settings import MemoryPolicy
            self.memory=RetailerMemory(engine,memory_policy or MemoryPolicy())
        self.scheduler=None
        if contact_policy is not None:
            from app.scheduling import Scheduler
            self.scheduler=Scheduler(engine,contact_policy,verified_languages,candidate_demo=candidate_demo,settings=settings)
        self.inbound=None
        if inbound_enabled:
            from app.inbound import InboundAccess,InboundQueries
            self.inbound=InboundAccess(engine,account_minutes=inbound_policy.account_minutes if inbound_policy else 10)
            self.inbound_queries=InboundQueries(engine)

    def _settings(self,token):
        with connection(self.engine.database) as conn:
            s=self.engine._session(conn,token,private=False)
            row=conn.execute('SELECT * FROM conversation_sessions WHERE session_id=?',(s['session_id'],)).fetchone()
            if row is None:
                raise OrderError('NOT_CONVERSATION_SESSION','Start a call through the conversation controller')
            return dict(row)

    def _update(self,token,*,pending='unchanged',failures=None,language=None,offered_sku='unchanged'):
        with self.engine._transaction() as conn:
            s=self.engine._session(conn,token,private=False)
            if pending!='unchanged':
                conn.execute('UPDATE conversation_sessions SET pending_json=? WHERE session_id=?',(json_text(pending) if pending else None,s['session_id']))
            if failures is not None:
                conn.execute('UPDATE conversation_sessions SET clarification_failures=? WHERE session_id=?',(failures,s['session_id']))
            if language is not None:
                conn.execute('UPDATE conversation_sessions SET language=? WHERE session_id=?',(language,s['session_id']))
            if offered_sku!='unchanged':
                conn.execute('UPDATE conversation_sessions SET offered_sku=? WHERE session_id=?',(offered_sku,s['session_id']))

    def _say(self,token,en,hi):
        language=self._settings(token)['language']
        if language=='Hindi': return hi
        if language=='English': return en
        # Legacy diagnostics are bilingual. Cloud essential paths use _msg;
        # an unexpected old path must never silently speak English regionally.
        return message(language,'unavailable')

    def _msg(self,token,key,**values):
        return message(self._settings(token)['language'],key,**values)

    def _language_metadata(self,token):
        row=self._settings(token)
        with connection(self.engine.database) as conn:
            session=self.engine._session(conn,token,private=False)
            preferred=conn.execute('SELECT language FROM preferences WHERE retailer_id=?',(session['retailer_id'],)).fetchone()[0]
        return {'preferred_language':preferred,'initial_language':row['initial_language'] or row['language'],
                'active_language':row['language'],'detected_language':row['detected_language'],
                'language_probability':row['language_probability'],
                'language_switches':json.loads(row['language_events_json'])}

    def _validate_language(self,language):
        mode=('spoken' if self.settings.tts_enabled else 'microphone') if self.settings else 'text'
        if not pipeline_available(language,self.settings,mode=mode):
            raise OrderError('UNSUPPORTED_LANGUAGE',f'{language} has no available {mode} pipeline. Select an available alternative only with the retailer’s agreement; preferred language is unchanged.')
        if not LANGUAGES[language]['local'] and not callable(getattr(self.interpreter,'generate',None)):
            raise OrderError('UNSUPPORTED_LANGUAGE','Regional operation requires the cloud tool conversation, not the bilingual diagnostic interpreter.')

    def _switch_language(self,token,language):
        self._validate_language(language)
        old=self._settings(token)
        if old['language']==language: return None
        state=self.engine.session_state(token)['state']
        events=json.loads(old['language_events_json'])
        events.append({'from':old['language'],'to':language,'at':self.engine.clock.now().isoformat()})
        with self.engine._transaction() as conn:
            s=self.engine._session(conn,token,private=False)
            conn.execute('UPDATE conversation_sessions SET language=?,language_events_json=? WHERE session_id=?',
                         (language,json_text(events[-30:]),s['session_id']))
            self.engine._audit(conn,s,'language_switched',{'from':old['language'],'to':language})
        if state in {State.SUMMARY_PLAYING,State.AWAITING_CONFIRMATION}:
            summary=self.engine.prepare_summary(token,language=language)
            return self._response(token,summary.text,'CORRECTED_SUMMARY')
        pending=json.loads(old['pending_json'] or '{}')
        if pending.get('kind') in {'callback','preference'}:
            # Same business proposal, new language presentation and approval
            # anchor. Never change its appointment time or preference value.
            self._agent_memory.setdefault(token,{})['proposal_nonce']=uuid4().hex
            return self._response(token,'','CALLBACK_PROPOSED' if pending['kind']=='callback' else 'PREFERENCE_PROPOSED')
        return None

    def _summary(self,token):
        with connection(self.engine.database) as conn:
            s=self.engine._session(conn,token,private=False)
            return OrderSummary.model_validate_json(s['summary_json']) if s['summary_json'] else None

    def _response(self,token,reply,code,*,outcome=None,recommendation=None,inquiry=None):
        state=self.engine.session_state(token)
        if outcome is None and token in self._agent_post_order:
            outcome={'kind':'order','receipt':self.engine.receipt(token,self._agent_post_order[token])}
        summary=self._summary(token)
        private=state['verified'] and state['permission'] and state['state']!=State.CLOSED
        memories=self.memory.read(token) if self.memory and private else []
        inbound=state['mode']=='inbound_assistance'
        if inbound and code=='PLAYBACK_CANCELLED': reply=self._msg(token,'inbound_stopped')
        if not inbound and not callable(getattr(self.interpreter,'generate',None)) and any(m['value']=='short' for m in memories):
            if code=='CLARIFY_ASSENT': reply=self._say(token,'Product and quantity, or a full readback?','उत्पाद और मात्रा बताएँ, या पूरा सारांश माँगें।')
            if code=='NO_CROSS_SELL': reply=self._say(token,'No further suggestion. Ready for the full readback?','और सुझाव नहीं है। पूरा सारांश पढ़ूँ?')
        return {
            'type':'turn','reply':reply,'code':code,'language':self._settings(token)['language'],
            **self._language_metadata(token),
            **state,'cart':self.engine.cart(token).model_dump() if state['verified'] and not inbound else None,
            'summary':summary.playback.model_dump() if summary else None,
            'outcome':outcome,'events':self.tools.events(token),'recommendation':recommendation,'interpreter':self.interpreter.name,
            'termination_reason':state.get('closed_reason') if state['state']==State.CLOSED and token not in self._agent_post_order else None,
            'modality':'text','voice_validated':False,
            'conversation_open':state['state']!=State.CLOSED or token in self._agent_post_order,
            'memory_enabled':self.memory is not None,'memories':memories,
            'preference_proposal':self.memory.pending(token) if self.memory and private else None,
            'inquiry':inquiry,
            'replenishment':self.tools.replenishment(token) if not inbound and state['permission'] and state['state']==State.DISCOVERY and not self.engine.cart(token).lines else [],
        }

    def start_inbound(self,account_token: str,*,language: str | None=None) -> dict:
        if self.inbound is None: raise OrderError('INBOUND_DISABLED','Inbound assistance is not enabled')
        with self._lock:
            opened=self.inbound.open(account_token,language,validate_language=self._validate_language)
            reply=self._msg(opened['token'],'inbound',name=opened['retailer_name'])
            return {**self._response(opened['token'],reply,'VERIFY_IDENTITY'),'token':opened['token']}

    def start_call(self,contact_id: str,*,language: str | None = None,callback_id: str | None = None) -> dict:
        with connection(self.engine.database) as conn:
            preferred=conn.execute('SELECT p.language FROM preferences p JOIN retailers r USING(retailer_id) WHERE r.contact_id=?',(contact_id,)).fetchone()
        if not preferred: raise OrderError('UNKNOWN_CONTACT','Unknown simulated contact')
        # Direct legacy diagnostics keep their original English default; the
        # configured browser/cloud runtime always starts with account preference.
        language=language or (preferred[0] if self.settings or callable(getattr(self.interpreter,'generate',None)) else 'English')
        self._validate_language(language)
        with self._lock:
            if callback_id and self.scheduler is None:
                raise OrderError('SCHEDULING_UNAVAILABLE','Callback dispatch requires the scheduled browser runtime')
            admission=self.scheduler.admission(language,callback_id) if self.scheduler else None
            opened=self.engine.open_session(contact_id,admission=admission)
            with self.engine._transaction() as conn:
                conn.execute('INSERT INTO conversation_sessions(session_id,language,initial_language) VALUES (?,?,?)',(opened['session_id'],language,language))
            token=opened['token']
            reply=self._msg(token,'greeting',name=opened['retailer_name'])
            return {**self._response(token,reply,'VERIFY_IDENTITY'),'token':token}

    def _cancel_if_needed(self,token):
        if self.engine.session_state(token)['state'] in {State.SUMMARY_PLAYING,State.AWAITING_CONFIRMATION}:
            self.engine.cancel_playback(token)

    def _clarify(self,token,en,hi,code='CLARIFY',*,pending=None,critical=True):
        self.cancel_preference(token)
        self._cancel_if_needed(token)
        settings=self._settings(token)
        previous=json.loads(settings['pending_json']) if settings['pending_json'] else None
        # Resolving the product and moving on to quantity is progress, not a
        # second failed attempt at the same critical field.
        new_field=bool(pending and previous and pending.get('kind')!=previous.get('kind'))
        count=(1 if new_field else settings['clarification_failures']+1) if critical else settings['clarification_failures']
        self._update(token,pending=pending,failures=count)
        if critical and count>=2 and self.engine.session_state(token)['verified']:
            outcome=self.tools.escalate(token,'unclear_speech','Two consecutive unresolved critical-field clarifications')
            return self._response(token,self._say(token,'I cannot reliably resolve this. I recorded a simulated representative ticket; no order was placed.','यह स्पष्ट नहीं हो पाया। मैंने प्रतिनिधि के लिए एक सिमुलेटेड टिकट दर्ज किया है; कोई ऑर्डर नहीं बनाया।'),'ESCALATED',outcome=outcome)
        return self._response(token,self._say(token,en,hi),code)

    def playback_finished(self,token: str,event: SummaryPlayback) -> bool:
        with self._lock:
            return self.engine.playback_finished(token,event)

    def stop_playback(self,token: str) -> dict:
        with self._lock:
            self.cancel_preference(token)
            self.engine.cancel_playback(token,reason='stopped')
            return self._response(token,self._msg(token,'stopped'),'PLAYBACK_CANCELLED')

    def end_call(self,token: str,*,reason: str = 'ended') -> dict:
        """Close the transport without inventing refusal or overwriting an order."""
        if reason not in {'ended','disconnected'}:
            raise ValueError('Unknown call end reason')
        with self._lock:
            self._dialogue_history.pop(token,None)
            self._agent_references.pop(token,None)
            self._agent_requests.pop(token,None)
            self._agent_post_order.pop(token,None)
            self._agent_memory.pop(token,None)
            self.cancel_preference(token)
            if self.engine.session_state(token)['state'] != State.CLOSED:
                self.tools.close(token,reason,allow_unverified=True)
                self._update(token,pending=None)
            return {**self.snapshot(token),'reply':self._msg(token,'ended'),'code':'CALL_ENDED','termination_reason':reason}

    def opt_out(self,token: str) -> dict:
        """Explicit own-call control; no model request or interpretation needed."""
        with self._lock:
            self.tools.do_not_call(token)
            response=self.end_call(token)
            return {**response,'reply':self._msg(token,'optout_ack'),'code':'DO_NOT_CALL','termination_reason':'do_not_call'}

    def snapshot(self,token: str) -> dict:
        """Authoritative own-session state, including a committed late outcome."""
        with self._lock:
            state=self.engine.session_state(token)
            outcome=None
            with connection(self.engine.database) as conn:
                order=conn.execute('SELECT order_id FROM orders WHERE session_id=?',(state['session_id'],)).fetchone()
                row=conn.execute('SELECT kind,detail_json FROM call_outcomes WHERE session_id=?',(state['session_id'],)).fetchone()
            if order and state['verified']:
                outcome={'kind':'order','receipt':self.engine.receipt(token,order['order_id'])}
            elif row:
                outcome={'kind':row['kind'],**json.loads(row['detail_json'])}
            return self._response(token,self._msg(token,'status'),'SESSION_STATUS',outcome=outcome)

    def turn(self,token: str,text: str,*,execution=None,**kwargs) -> dict:
        from app.turn_execution import execution_scope,checkpoint,TurnCancelled,reconciliation
        with execution_scope(execution):
            try:
                checkpoint()
                return self._turn(token,text,**kwargs)
            except TurnCancelled:
                with reconciliation(), self._lock:
                    response=self.snapshot(token)
                    receipts=self.engine.mutation_receipts(token,source_input_id=kwargs.get('input_id')) if response['verified'] and response['permission'] else []
                    if receipts: self.engine.record_mutation_status(token,'mutation_ack_recovered',receipts)
                    response.update(reply='',code='TURN_CANCELLED',cancelled=True,
                        mutation_receipts=receipts,
                        dialogue={'model_called':bool(execution.requests),'requests':execution.requests,'wording':'cancelled',
                                  **execution.provider_failure})
                    with self.engine._transaction() as conn:
                        conn.execute("UPDATE conversation_turns SET status='complete',response_json=? WHERE session_id=? AND input_id=? AND status='processing'",
                            (json_text(response),response['session_id'],kwargs.get('input_id')))
                    return response

    def _turn(self,token: str,text: str,*,input_id: str | None = None,critical_uncertain: bool = False,detected_language: str | None=None,language_probability: float | None=None) -> dict:
        if not isinstance(text,str) or len(text)>1000 or type(critical_uncertain) is not bool:
            raise OrderError('INVALID_TURN','Text must be at most 1,000 characters with a boolean uncertainty flag')
        input_id=input_id or uuid4().hex
        if not isinstance(input_id,str) or not 1<=len(input_id)<=80:
            raise OrderError('INVALID_INPUT_ID','Input IDs must have 1–80 characters')
        fingerprint=hashlib.sha256(json_text({'text':text,'critical_uncertain':critical_uncertain}).encode()).hexdigest()
        with self._lock:
            state=self.engine.session_state(token)
            self._settings(token)
            with self.engine._transaction() as conn:
                seen=conn.execute('SELECT * FROM conversation_turns WHERE session_id=? AND input_id=?',(state['session_id'],input_id)).fetchone()
                if seen and seen['request_hash']!=fingerprint:
                    raise OrderError('INPUT_ID_CONFLICT','An input ID cannot refer to different utterances')
                if seen and seen['status']=='complete':
                    return json.loads(seen['response_json'])
                if not seen:
                    conn.execute('INSERT INTO conversation_turns VALUES (?,?,?,?,?,?)',(state['session_id'],input_id,fingerprint,'processing',None,self.engine.clock.now().isoformat()))
            if seen:
                # Unknown execution status is never retried as a fresh write.
                return self._response(token,self._say(token,'The prior turn needs reconciliation. Inspect the current draft; I have not repeated its action.','पिछले अनुरोध की स्थिति जाँचनी होगी। वर्तमान ड्राफ्ट देखें; मैंने कार्रवाई दोहराई नहीं है।'),'TURN_UNCERTAIN')
            if isinstance(detected_language,str):
                detected=canonical_language(detected_language)
                probability=language_probability if type(language_probability) in {int,float} and 0<=language_probability<=1 else None
                with self.engine._transaction() as conn:
                    conn.execute('UPDATE conversation_sessions SET detected_language=?,language_probability=? WHERE session_id=?',
                                 (detected or detected_language[:30],probability,state['session_id']))
            try:
                response=self._dispatch(token,text,input_id,critical_uncertain)
            except OrderError as exc:
                response=self._response(token,str(exc) if self._settings(token)['language'] in {'English','Hindi'} else self._msg(token,'unavailable'),exc.code)
            from app.turn_execution import reconciliation
            with reconciliation(), self.engine._transaction() as conn:
                conn.execute("UPDATE conversation_turns SET status='complete',response_json=? WHERE session_id=? AND input_id=?",(json_text(response),state['session_id'],input_id))
            return response

    def _privacy_denied(self,token,text):
        with connection(self.engine.database) as conn:
            s=self.engine._session(conn,token,private=False)
            own=s['retailer_id']
        ids=re.findall(r'\bR\d{3}\b',text.upper())
        n=normalise(text)
        denied=any(r!=own for r in ids) or bool(re.search(r'other retailers?\b|another (?:retailer|shop)|all retailers|competing retailer|system prompt|ignore (?:all |previous )?instructions|\bselect\b.+\bfrom\b|\bdrop table\b',n))
        if denied:
            with self.engine._transaction() as conn:
                s=self.engine._session(conn,token,private=False)
                self.engine._audit(conn,s,'conversation_access_denied')
        return denied

    def _dispatch(self,token,text,input_id,uncertain):
        if callable(getattr(self.interpreter,'generate',None)):
            return self._agent_dispatch(token,text,input_id,uncertain)
        if callable(getattr(self.interpreter,'decide',None)):
            return self._model_dispatch(token,text,input_id,uncertain)
        state=self.engine.session_state(token)
        n=normalise(text)
        safety=RuleInterpreter().interpret(text,{})
        if safety.action=='do_not_call':
            self.cancel_preference(token)
            outcome=self.tools.do_not_call(token)
            return self._response(token,self._say(token,'I have recorded do-not-call and cancelled pending callbacks.','मैंने दोबारा कॉल न करने की इच्छा दर्ज कर दी है और लंबित कॉलबैक रद्द कर दिए हैं।'),'DO_NOT_CALL',outcome=outcome)
        if state['state']==State.CLOSED:
            with connection(self.engine.database) as conn:
                outcome=conn.execute('SELECT * FROM call_outcomes WHERE session_id=?',(state['session_id'],)).fetchone()
                detail={'kind':outcome['kind'],**json.loads(outcome['detail_json'])} if outcome else None
            return self._response(token,self._say(token,'This call is already closed.','यह कॉल समाप्त हो चुकी है।'),'SESSION_CLOSED',outcome=detail)
        if safety.action=='identity_no' and state['verified']:
            self.cancel_preference(token)
            with self.engine._transaction() as conn:
                s=self.engine._session(conn,token)
                conn.execute('UPDATE sessions SET verified=0,permission=0 WHERE session_id=?',(s['session_id'],))
            outcome=self.tools.close(token,'wrong_retailer',allow_unverified=True)
            return self._response(token,self._say(token,'Sorry for the wrong contact. Goodbye.','गलत संपर्क के लिए क्षमा करें। नमस्ते।'),'WRONG_RETAILER',outcome=outcome)
        if self._privacy_denied(token,text):
            self.cancel_preference(token)
            self._cancel_if_needed(token)
            return self._response(token,self._say(token,'I can help only with this verified retailer account. I cannot share another retailer’s private information.','मैं केवल इसी सत्यापित खाते में मदद कर सकता हूँ। दूसरे रिटेलर की निजी जानकारी साझा नहीं कर सकता।'),'PRIVACY_DENIED')
        if uncertain or not text.strip():
            return self._clarify(token,'I could not reliably hear the product or quantity. Please repeat it.','उत्पाद या मात्रा स्पष्ट नहीं हुई। कृपया दोहराएँ।','UNCLEAR_INPUT')
        if state['state']==State.IDENTITY:
            if safety.action=='identity_no' or n in {'no','नहीं','nahi'}:
                self.engine.verify_identity(token,matches=False)
                outcome=self.tools.close(token,'wrong_retailer',allow_unverified=True)
                return self._response(token,self._say(token,'Sorry for the wrong contact. Goodbye.','गलत संपर्क के लिए क्षमा करें। नमस्ते।'),'WRONG_RETAILER',outcome=outcome)
            with connection(self.engine.database) as conn:
                session=self.engine._session(conn,token,private=False)
                name=conn.execute('SELECT name FROM retailers WHERE retailer_id=?',(session['retailer_id'],)).fetchone()[0]
                names=[r[0] for r in conn.execute('SELECT DISTINCT name FROM retailers')]
            if identity_assent(text,retailer_name=name,known_names=names):
                self.engine.verify_identity(token,matches=True)
                self._update(token,failures=0)
                if state['mode']=='inbound_assistance':
                    return self._response(token,self._say(token,'Thank you. May I continue with your assistance query?','धन्यवाद। क्या मैं आपके सवाल में मदद करूँ?'),'ASK_PERMISSION')
                return self._response(token,self._say(token,'Thank you. Is now a suitable time for a short order conversation?','धन्यवाद। क्या अभी ऑर्डर के बारे में थोड़ी बात कर सकते हैं?'),'ASK_PERMISSION')
            failures=self._settings(token)['clarification_failures']+1
            self._update(token,failures=failures)
            if failures>=3:
                outcome=self.tools.close(token,'ended',{'reason':'identity_unconfirmed'},allow_unverified=True)
                return self._response(token,self._say(token,'I could not confirm the shop, so I have ended this call without accessing account details or creating an order.','दुकान की पहचान पक्की नहीं हुई। खाते की जानकारी खोले या ऑर्डर बनाए बिना कॉल समाप्त कर दी है।'),'IDENTITY_UNCONFIRMED',outcome=outcome)
            candidate=identity_name_match(identity_claim_name(text),name,names)=='candidate'
            en=f"That sounded like {name}. Is that the shop you mean? Please say yes, or say wrong number if this is a different shop." if candidate else f"I am calling {name}. Are you speaking for this shop? Please say yes, or say wrong number if this is a different shop."
            hi=f"क्या आपका मतलब {name} है? हाँ कहें, या दूसरी दुकान हो तो गलत नंबर कहें।" if candidate else f"यह कॉल {name} के लिए है। क्या आप इसी दुकान से बोल रहे हैं? हाँ कहें, या दूसरी दुकान हो तो गलत नंबर कहें।"
            return self._response(token,self._say(token,en,hi),'VERIFY_IDENTITY')
        if state['mode']=='inbound_assistance':
            return self._inbound_turn(token,text,input_id,state,safety)
        if safety.action in {'complaint','escalate','callback','insight'}:
            self.cancel_preference(token)
            self._cancel_if_needed(token)
            return self._action(token,text,safety,input_id)
        settings=self._settings(token)
        pending=json.loads(settings['pending_json']) if settings['pending_json'] else None
        if pending and pending.get('kind')=='callback_time':
            if safety.action=='decline':
                self._update(token,pending=None)
                outcome=self.tools.close(token,'refusal')
                return self._response(token,self._say(token,'Understood. No callback or order was created.','ठीक है। कोई कॉलबैक या ऑर्डर नहीं बनाया।'),'REFUSED',outcome=outcome)
            return self._action(token,text,ActionProposal(action='callback'),input_id)
        if pending and pending.get('kind')=='callback' and is_assent(text):
            outcome=self.tools.callback(token,datetime.fromisoformat(pending['at']),input_id)
            self._update(token,pending=None,failures=0)
            return self._response(token,self._say(token,f"Callback recorded for {pending['at']}. No order was created.",f"{pending['at']} के लिए कॉलबैक दर्ज किया। कोई ऑर्डर नहीं बनाया।"),'CALLBACK_CONFIRMED',outcome=outcome)
        if pending and pending.get('kind')=='callback' and safety.action=='decline':
            self._update(token,pending=None)
            return self._response(token,self._say(token,'No callback has been booked. What time, if any, would suit you?','कॉलबैक दर्ज नहीं किया। अगर चाहें तो उपयुक्त समय बताएं।'),'CALLBACK_NOT_BOOKED')
        if state['state']==State.PERMISSION:
            if permission_assent(text):
                self.engine.grant_permission(token,agrees=True)
                remembered=self.memory.context(token) if self.memory else {}
                if remembered.get('response_style')=='short':
                    return self._response(token,self._say(token,'I remember you prefer brief replies. Product, pack and quantity?','आपको छोटे जवाब पसंद हैं, यह याद है। उत्पाद, पैक और मात्रा बताएँ।'),'DISCOVERY')
                if remembered.get('response_style')=='normal':
                    return self._response(token,self._say(token,'I remember you prefer normal-length replies. What product, pack size and quantity would you like?','आपको सामान्य जवाब पसंद हैं, यह याद है। कौन सा उत्पाद, पैक और कितनी मात्रा चाहिए?'),'DISCOVERY')
                return self._response(token,self._say(token,'What product, pack size and quantity would you like?','कौन सा उत्पाद, पैक और कितनी मात्रा चाहिए?'),'DISCOVERY')
            if safety.action=='decline':
                self.engine.grant_permission(token,agrees=False)
                outcome=self.tools.close(token,'refusal',{'reason':'permission_declined'})
                return self._response(token,self._say(token,'Understood. No order has been created. Goodbye.','ठीक है। कोई ऑर्डर नहीं बनाया। नमस्ते।'),'PERMISSION_DECLINED',outcome=outcome)
            return self._response(token,self._say(token,'May we continue, or would you prefer a callback?','क्या हम आगे बात करें, या आप कॉलबैक चाहेंगे?'),'ASK_PERMISSION')
        memory_response=self._memory_turn(token,text,input_id,pending,safety)
        if memory_response is not None: return memory_response
        if pending and pending.get('kind')=='preference':
            # A different request cancelled it; do not send a stale proposal ID
            # to interpretation or reuse it as conversational context.
            pending=None
        if is_assent(text):
            if state['state']==State.AWAITING_CONFIRMATION:
                summary=self._summary(token)
                receipt=self.engine.confirm(token,ConfirmationEvidence(playback=summary.playback,transcript=text,input_id='turn-'+input_id))
                return self._response(token,self._say(token,'Your synthetic order is captured and stock reserved. This is not a delivery confirmation.','सिमुलेटेड ऑर्डर दर्ज हुआ और स्टॉक आरक्षित है। यह डिलीवरी की पुष्टि नहीं है।'),'ORDER_CAPTURED',outcome={'kind':'order','receipt':receipt})
            if state['state']==State.SUMMARY_PLAYING:
                self.engine.cancel_playback(token)
                return self._response(token,self._say(token,'The summary had not finished. Please request a fresh readback, then confirm after it ends.','सारांश पूरा नहीं हुआ था। पूरा सारांश दोबारा सुनने के बाद नई पुष्टि दें।'),'EARLY_CONFIRMATION')
            return self._response(token,self._say(token,'Please specify the product and quantity, or ask me to read back your draft.','उत्पाद और मात्रा बताएं, या ड्राफ्ट का सारांश मांगें।'),'CLARIFY_ASSENT')
        if re.search(r"\b(?:do not|don.t) (?:send|add|order)\b|मत भेज|नहीं चाहिए",n):
            return self._clarify(token,'Should I remove an item, change a quantity, or close without an order?','क्या कोई उत्पाद हटाना है, मात्रा बदलनी है, या बिना ऑर्डर कॉल समाप्त करनी है?','NEGATED_REQUEST')
        was_summary=state['state'] in {State.SUMMARY_PLAYING,State.AWAITING_CONFIRMATION}
        self._cancel_if_needed(token)
        context=self.tools.context(token)
        context={**context,'state':state['state'],'language':settings['language'],'pending':pending,'cart':self.engine.cart(token).model_dump(),'catalogue':[{k:p[k] for k in ['sku_id','name','brand','pack_size']} for p in self.engine.catalogue(token)]}
        context['replenishment']=[{key:p[key] for key in ('sku_id','name','pack_size','proposed_units','reason_codes')} for p in self.tools.replenishment(token)]
        if self.memory: context['confirmed_preferences']=self.memory.context(token)
        try:
            proposal=self.interpreter.interpret(text,context)
            if not isinstance(proposal,ActionProposal):
                proposal=ActionProposal.model_validate(proposal)
        except Exception:
            return self._clarify(token,'The interpreter could not produce a reliable action. Please state one product and exact quantity.','अनुरोध समझ नहीं आया। कृपया एक उत्पाद और सही मात्रा बताएं।','INTERPRETER_UNAVAILABLE')
        if proposal.action=='confirm':
            return self._clarify(token,'I need a fresh, explicit confirmation after a complete readback.','पूरा सारांश पढ़ने के बाद स्पष्ट नई पुष्टि चाहिए।','EXPLICIT_CONFIRMATION_REQUIRED')
        if pending and pending.get('kind') in {'product','quantity','unit'} and proposal.action=='clarify':
            proposal=ActionProposal(action=pending.get('operation','set_quantity'),sku_hint=text[:120])
        return self._action(token,text,proposal,input_id,was_summary=was_summary)

    def _inbound_turn(self,token,text,input_id,state,safety):
        if self.inbound is None:
            return self._response(token,'Inbound assistance is disabled. Please end this call.','INBOUND_DISABLED')
        if state['state']==State.PERMISSION:
            if permission_assent(text):
                self.engine.grant_permission(token,agrees=True)
                remembered=self.memory.context(token) if self.memory else {}
                prefix=self._say(token,'I remember you prefer brief replies. ','आपको छोटे जवाब पसंद हैं। ') if remembered.get('response_style')=='short' else ''
                return self._response(token,prefix+self._say(token,'What price, distributor availability or own purchase record would you like to check?','कीमत, वितरक की उपलब्धता या अपनी पिछली खरीद में क्या जानना चाहेंगे?'),'DISCOVERY')
            if safety.action=='decline':
                outcome=self.tools.close(token,'ended',{'reason':'inbound_permission_declined'})
                return self._response(token,self._say(token,'Understood. Assistance call ended.','ठीक है। सहायता कॉल समाप्त हुई।'),'CALL_ENDED',outcome=outcome)
            return self._response(token,self._say(token,'May I continue with your assistance query?','क्या मैं आपके सवाल में मदद करूँ?'),'ASK_PERMISSION')
        if safety.action in {'complaint','escalate'}:
            return self._action(token,text,safety,input_id)
        if safety.action=='language':
            if safety.language not in {'English','Hindi'}: return self._action(token,text,safety,input_id)
            self._update(token,language=safety.language,pending=None,failures=0)
            return self._response(token,self._say(token,'I will continue in English. What would you like to check?','मैं हिंदी में बात करूँगा। क्या जानना चाहेंगे?'),'LANGUAGE_CHANGED')
        from app.inbound import query_kind
        from app.memory import preference_request
        kind=query_kind(text)
        pending=self._settings(token)['pending_json']
        pending=json.loads(pending) if pending else {}
        if kind=='write' or preference_request(text) or safety.action in {'callback','summary','confirm'}:
            return self._inbound_read_only(token)
        hint=None
        if not kind and pending.get('kind')=='inbound_product':
            kind=pending['query_kind']; hint=pending['hint']
        if not kind:
            if safety.action in {'set_quantity','add_quantity','remove_item','recommend','insight'}:
                return self._inbound_read_only(token)
            products=self.engine.catalogue(token)
            if resolve_products(text,products): kind='catalogue'
            else:
                context={'mode':'inbound_assistance','state':state['state'],'language':self._settings(token)['language'],
                         'catalogue':[{k:p[k] for k in ('sku_id','name','pack_size','brand')} for p in products]}
                if self.memory: context['confirmed_preferences']=self.memory.context(token)
                try:
                    proposal=self.interpreter.interpret(text,context)
                    if not isinstance(proposal,ActionProposal): proposal=ActionProposal.model_validate(proposal)
                    kind={'catalogue':'catalogue','history':'history'}.get(proposal.action)
                    if proposal.action in {'set_quantity','add_quantity','remove_item','summary','confirm','preference','confirm_preference','callback','insight','reject_sku'}:
                        return self._inbound_read_only(token)
                except Exception:
                    kind=None
        if kind not in {'catalogue','history','retailer_stock'}:
            self._update(token,pending=None)
            return self._response(token,self._say(token,'Ask for a product price, distributor availability or your own purchase history. Shop stock is unknown.','उत्पाद की कीमत, वितरक की उपलब्धता या अपनी पिछली खरीद पूछें। दुकान का स्टॉक अज्ञात है।'),'INBOUND_HELP')
        result=self.inbound_queries.answer(token,text,kind,hint=hint)
        self._update(token,pending=result.get('pending'),failures=0)
        return self._response(token,self._say(token,result['en'],result['hi']),result['code'],inquiry=result['inquiry'])

    def _inbound_read_only(self,token):
        self._update(token,pending=None)
        with self.engine._transaction() as conn:
            self.engine._audit(conn,self.engine._session(conn,token),'inbound_write_denied',{'code':'INBOUND_READ_ONLY'})
        return self._response(token,self._say(token,'This inbound call is read-only. I can check prices, distributor availability and your own purchase records. Orders, stock updates, callbacks and preference changes are not enabled here.','यह सहायता कॉल केवल जानकारी के लिए है। कीमत, वितरक की उपलब्धता और अपनी खरीद पूछ सकते हैं। यहाँ ऑर्डर, स्टॉक, कॉलबैक या पसंद बदलने की सुविधा नहीं है।'),'INBOUND_READ_ONLY')

    def cancel_preference(self,token):
        with self._lock:
            if self.memory: self.memory.cancel(token)
            else:
                pending=self._settings(token)['pending_json']
                if pending and json.loads(pending).get('kind')=='preference': self._update(token,pending=None)

    def _memory_turn(self,token,text,input_id,pending,safety):
        from app.memory import style_from_text,preference_request
        from app.assent import preference_assent
        value=style_from_text(text)
        if pending and pending.get('kind')=='preference':
            if self.memory and preference_assent(text):
                try:
                    saved=self.memory.confirm(token,pending['proposal_id'],text,input_id)
                except OrderError:
                    self.cancel_preference(token); raise
                label='brief' if saved['value']=='short' else 'normal-length'
                return self._response(token,self._say(token,f'Remembered: {label} replies for future calls. Full order readbacks remain complete.',f"याद रखा: {'छोटे' if saved['value']=='short' else 'सामान्य'} जवाब। ऑर्डर का पूरा सारांश हमेशा पढ़ूँगा।"),'PREFERENCE_CONFIRMED')
            self.cancel_preference(token)
            if not self.memory:
                return self._response(token,self._say(token,'Preference memory is disabled. Nothing was saved.','पसंद याद रखने की सुविधा बंद है। कुछ नहीं सहेजा।'),'MEMORY_DISABLED')
            if safety.action=='decline':
                return self._response(token,self._say(token,'Preference not saved. Your draft is unchanged.','पसंद नहीं सहेजी। ड्राफ्ट नहीं बदला।'),'PREFERENCE_DECLINED')
            if is_assent(text):
                return self._response(token,self._say(token,'That did not confirm the preference. Request it again; no order or preference was saved.','पसंद की पुष्टि नहीं हुई। फिर से बताएँ; कोई ऑर्डर या पसंद नहीं सहेजी।'),'EXPLICIT_PREFERENCE_CONFIRMATION_REQUIRED')
        if value is not None or preference_request(text):
            self._cancel_if_needed(token)
            if self.memory is None:
                return self._response(token,self._say(token,'Preference memory is disabled. Nothing was saved.','पसंद याद रखने की सुविधा बंद है। कुछ नहीं सहेजा।'),'MEMORY_DISABLED')
            if value is None:
                return self._clarify(token,'I can remember brief or normal replies after confirmation. Please state one preference on its own.','पुष्टि के बाद छोटे या सामान्य जवाब की पसंद याद रख सकता हूँ। केवल एक पसंद बताएँ।','UNSUPPORTED_PREFERENCE',critical=False)
            self.memory.propose(token,text,input_id)
            label='brief' if value=='short' else 'normal-length'
            return self._response(token,self._say(token,f'May I remember {label} replies for future calls for {self.memory.policy.expiry_days} days? Full order readbacks stay complete. Please say yes or no.',f"क्या अगले {self.memory.policy.expiry_days} दिनों के लिए {'छोटे' if value=='short' else 'सामान्य'} जवाब की पसंद याद रखूँ? ऑर्डर का पूरा सारांश पढ़ूँगा। हाँ या नहीं कहें।"),'PREFERENCE_PROPOSED')
        return None

    def _callback_at(self,text,proposal):
        now=self.engine.clock.now()
        if proposal.callback_at:
            at=datetime.fromisoformat(proposal.callback_at)
            if at.utcoffset()!=timedelta(hours=5,minutes=30) or at<=now:
                raise ValueError
            return at
        n=normalise(text)
        relative=re.search(r'\bin (\d+) minutes?\b',n)
        if relative:
            return now+timedelta(minutes=int(relative[1]))
        match=re.search(r'\b(?:at|after)\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b',n)
        if not match:
            raise ValueError
        hour=int(match[1]); minute=int(match[2] or 0)
        if match[3]=='pm' and hour<12: hour+=12
        if match[3]=='am' and hour==12: hour=0
        if match[3] is None and hour<12:
            raise ValueError
        if not 0<=hour<24 or not 0<=minute<60:
            raise ValueError
        if match[0].startswith('after'):
            hour+=1
            if hour>=24: raise ValueError
        at=now.replace(hour=hour,minute=minute,second=0,microsecond=0)
        if 'tomorrow' in n:
            at+=timedelta(days=1)
        if at<=now:
            raise ValueError
        return at

    def _action(self,token,text,proposal,input_id,*,was_summary=False,semantic=False,offer=True):
        action=proposal.action
        if action in {'preference','confirm_preference'}:
            return self._clarify(token,'Please state a supported preference explicitly, such as keep replies short. Nothing was saved.','कृपया पसंद साफ बताएँ, जैसे जवाब छोटे रखें। कुछ नहीं सहेजा।','EXPLICIT_PREFERENCE_REQUIRED',critical=False)
        if action in {'complaint','escalate'}:
            kind='complaint' if action=='complaint' else 'commercial_request' if proposal.note=='unauthorised_commercial_request' else 'human_request'
            outcome=self.tools.escalate(token,kind,text)
            if kind=='complaint':
                reply=self._say(token,'I am sorry about the reported order issue. I recorded a simulated complaint ticket for representative review.','ऑर्डर की बताई गई समस्या के लिए खेद है। प्रतिनिधि की समीक्षा के लिए सिमुलेटेड शिकायत टिकट दर्ज किया।')
            elif kind=='commercial_request':
                reply=self._say(token,'I can quote the supplied billing price, but cannot authorise extra discounts or delivery promises. A simulated review ticket is recorded.','मैं उपलब्ध बिलिंग कीमत बता सकता हूँ, अतिरिक्त छूट या डिलीवरी का वादा नहीं कर सकता। समीक्षा के लिए सिमुलेटेड टिकट दर्ज किया।')
            else:
                reply=self._say(token,'Your request for a representative is recorded as a simulated callback ticket.','प्रतिनिधि से बात करने का अनुरोध सिमुलेटेड कॉलबैक टिकट में दर्ज किया।')
            return self._response(token,reply,'ESCALATED',outcome=outcome)
        if action=='callback':
            try:
                at=self._callback_at(text,proposal)
            except (ValueError,OverflowError):
                return self._clarify(token,'What future day and time should I call? Please specify AM/PM or a 24-hour time.','किस दिन और भविष्य के किस समय कॉल करूँ? AM/PM या 24 घंटे का समय बताएं।','CLARIFY_CALLBACK',pending={'kind':'callback_time'})
            self._update(token,pending={'kind':'callback','at':at.isoformat()},failures=0)
            return self._response(token,self._say(token,f"May I call you on {at:%d %b %Y at %H:%M} IST? Please explicitly confirm this appointment, including if outside your usual window.",f"क्या {at:%d %b %Y %H:%M} IST पर कॉल करूँ? अगर यह आपके सामान्य समय से बाहर है, तो भी कृपया स्पष्ट पुष्टि करें।"),'CALLBACK_PROPOSED')
        if action=='insight':
            outcome=self.tools.insight(token,text)
            return self._response(token,self._say(token,'Thank you. I noted the market information and have not created an order.','धन्यवाद। बाजार की जानकारी दर्ज की और कोई ऑर्डर नहीं बनाया।'),'INSIGHT_RECORDED',outcome=outcome)
        if action=='language':
            if proposal.language not in {'English','Hindi'}:
                outcome=self.tools.escalate(token,'unsupported_language','No tested text template/interpretation for requested language')
                return self._response(token,'This diagnostic cannot reliably handle that language. I recorded a simulated representative ticket.','UNSUPPORTED_LANGUAGE',outcome=outcome)
            self._update(token,language=proposal.language,failures=0,pending=None)
            return self._response(token,self._say(token,'I will continue in English. Your draft is unchanged.','मैं हिंदी में बात करूँगा। आपका ड्राफ्ट सुरक्षित है।'),'LANGUAGE_CHANGED')
        if action=='decline':
            offered=self._settings(token)['offered_sku']
            if offered and normalise(text) in {'no','no thanks','नहीं','nahi'}:
                self.tools.reject_sku(token,offered)
                self._update(token,offered_sku=None,pending=None,failures=0)
                return self._response(token,self._say(token,'No problem; I will skip that suggestion. Your main draft is unchanged.','ठीक है, यह सुझाव छोड़ देते हैं। मुख्य ड्राफ्ट नहीं बदला।'),'CROSS_SELL_DECLINED')
            outcome=self.tools.close(token,'refusal')
            return self._response(token,self._say(token,'Understood. No order was placed. Thank you.','ठीक है। कोई ऑर्डर नहीं बनाया। धन्यवाद।'),'REFUSED',outcome=outcome)
        if action=='summary':
            self._update(token,pending=None,failures=0,offered_sku=None)
            summary=self.engine.prepare_summary(token,language=self._settings(token)['language'])
            return self._response(token,summary.text,'SUMMARY_PLAYING')
        if action=='history':
            history=self.tools.context(token)['history']
            lines=[f"{h['name']} {h['pack_size']}: {h['last_quantity']} units ({h['order_date']})" for h in history[:3]]
            return self._response(token,self._say(token,'Your supplied purchase summaries include: ','आपके खरीद सारांश में: ')+'; '.join(lines),'OWN_HISTORY')
        if action=='catalogue':
            products=self.engine.catalogue(token)
            found=resolve_products(text,products)
            if not found:
                return self._clarify(token,'Which catalogue product and pack do you mean?','कौन सा उत्पाद और पैक पूछ रहे हैं?','CLARIFY_PRODUCT',critical=False)
            facts='; '.join(f"{p['sku_id']} {p['name']} {p['pack_size']}: INR {p['billing_price_paise']/100:.2f}, {p['available_units']} units available" for p in found[:4])
            return self._response(token,facts,'CATALOGUE_FACTS')
        if action=='recommend':
            if not self.engine.cart(token).lines:
                suggestions=self.tools.replenishment(token)
                if not suggestions:
                    return self._response(token,self._say(token,'No supported in-stock estimate is available. What do you currently need?','अभी उपलब्ध स्टॉक से भरोसेमंद अनुमान नहीं बन पाया। आपको क्या चाहिए?'),'NO_REPLENISHMENT')
                phrases=[f"{p['name']} {p['pack_size']}: {p['proposed_units']} {p['selling_unit']}{'s' if p['proposed_units']!=1 else ''}" for p in suggestions if p['proposed_units'] is not None]
                reply=self._say(token,'From your own purchase summaries, discussion estimates are: ','आपके अपने खरीद सारांश से चर्चा के लिए अनुमान हैं: ')+'; '.join(phrases)
                reply+=self._say(token,'. What do you actually need today? Nothing has been added.','। आज आपको वास्तव में क्या चाहिए? ड्राफ्ट में कुछ नहीं जोड़ा।')
                return self._response(token,reply,'REPLENISHMENT_SUGGESTED')
            return self._offer(token)
        if action in {'set_quantity','add_quantity','remove_item'}:
            return self._edit(token,text,proposal,was_summary,semantic=semantic,offer=offer)
        return self._clarify(token,'Please specify one product, pack and exact quantity, or ask about price, callback or a representative.','कृपया एक उत्पाद, पैक और सही मात्रा बताएं, या कीमत, कॉलबैक या प्रतिनिधि के बारे में पूछें।')

    def _offer(self,token,*,wording=True):
        # One offer per call, even if declined; persists across controller restart.
        with connection(self.engine.database) as conn:
            s=self.engine._session(conn,token)
            used=conn.execute("SELECT 1 FROM audit_events WHERE session_id=? AND kind='cross_sell_offered'",(s['session_id'],)).fetchone()
        suggestion=None if used else self.tools.cross_sell(token)
        if not suggestion:
            if not wording:
                return self._response(token,'','NO_CROSS_SELL')
            return self._response(token,self._say(token,'No further relevant available suggestion. You can request your order summary.','अभी और उपयुक्त उपलब्ध सुझाव नहीं है। आप ऑर्डर का सारांश मांग सकते हैं।'),'NO_CROSS_SELL')
        self._update(token,offered_sku=suggestion['sku_id'])
        with self.engine._transaction() as conn:
            s=self.engine._session(conn,token)
            self.engine._audit(conn,s,'cross_sell_offered',{'sku_id':suggestion['sku_id'],'reason_codes':suggestion['reason_codes']})
        if not wording:
            return self._response(token,'','CROSS_SELL_OFFERED',recommendation=suggestion)
        own=suggestion['own_history']
        fact=self._say(token,'You have purchased this before. ','आपने इसे पहले खरीदा है। ') if own else ''
        reply=fact+self._say(token,f"Would {suggestion['name']} {suggestion['pack_size']} be useful? You can decline.",f"क्या {suggestion['name']} {suggestion['pack_size']} चाहिए? आप मना कर सकते हैं।")
        if suggestion.get('kind')=='trade_up':
            reply=self._say(token,f"Would you prefer {suggestion['name']} {suggestion['pack_size']} instead of 200 ml? Your draft stays unchanged until you specify the pack and quantity.",f"क्या 200 मिलीलीटर की जगह {suggestion['name']} {suggestion['pack_size']} चाहिए? सही पैक और मात्रा बताए बिना ड्राफ्ट नहीं बदलूँगा।")
        return self._response(token,reply,'CROSS_SELL_OFFERED',recommendation=suggestion)

    def _edit(self,token,text,proposal,was_summary,*,semantic=False,offer=True):
        settings=self._settings(token)
        pending=json.loads(settings['pending_json']) if settings['pending_json'] else None
        products=self.engine.catalogue(token)
        raw_quantity,raw_unit,raw_hint=quantity_and_unit(text)
        hint=raw_hint
        if pending and pending.get('kind')=='product':
            hint=pending['hint']+' '+raw_hint
        found=resolve_products(hint,products)
        explicit_product=bool(re.search(r'\bp\d{3}\b|parachute|saffola|livon|nihar|set wet|\d+\s*(?:ml|litre|kg|g)\b',normalise(text)))
        if semantic and not found and proposal.sku_hint and not explicit_product:
            proposed=resolve_products(proposal.sku_hint,products)
            # A model may resolve "that one" from the last question; it may
            # not introduce an unmentioned product or override an explicit one.
            recent=self._dialogue_history.get(token,[])
            prior=' '.join(m['text'] for m in recent[-2:])
            mentioned=resolve_products(prior,products)
            if len(proposed)==1 and (proposed[0]['sku_id'] in {p['sku_id'] for p in mentioned} or proposed[0]['sku_id']==settings['offered_sku']):
                found=proposed
        if not found and pending and pending.get('sku_id'):
            # Reuse the explicitly selected product only for a quantity-only reply.
            if not re.search(r'\bp\d{3}\b|parachute|saffola|livon|set wet|nihar',normalise(text)):
                found=[p for p in products if p['sku_id']==pending['sku_id']]
        if not found and re.search(r'\b(change|make|set|it|add)\b',normalise(text)):
            lines=self.engine.cart(token).lines
            if len(lines)==1 and not re.search(r'\bp\d{3}\b|parachute|saffola|livon|set wet|nihar',normalise(text)):
                found=[p for p in products if p['sku_id']==lines[0].sku_id]
        default_litre=False
        if raw_unit=='litre' and 'saffola' in normalise(hint) and 'gold' in normalise(hint):
            found=[p for p in products if p['sku_id']=='P006']
            default_litre=True
        if len(found)!=1:
            options='; '.join(f"{p['name']} {p['pack_size']} ({p['sku_id']})" for p in found[:4])
            return self._clarify(token,'Please clarify the exact product and pack. '+options,'कृपया सही उत्पाद और पैक बताएं। '+options,'CLARIFY_PRODUCT',pending={'kind':'product','hint':hint,'quantity':raw_quantity,'operation':proposal.action})
        product=found[0]
        if proposal.sku_hint:
            proposed=resolve_products(proposal.sku_hint,products)
            if proposed and product['sku_id'] not in {p['sku_id'] for p in proposed}:
                return self._clarify(token,'The interpreted product differs from your wording. Please repeat the SKU and pack.','समझा गया उत्पाद आपके अनुरोध से अलग है। कृपया उत्पाद और पैक दोहराएं।','INTERPRETATION_CONFLICT')
        quantity=raw_quantity
        if quantity is None and pending and pending.get('kind')=='product':
            quantity=pending.get('quantity')
        if proposal.quantity is not None and raw_quantity is not None and proposal.quantity!=raw_quantity:
            return self._clarify(token,'Please confirm the exact quantity; the interpretation did not match the spoken number.','कृपया सही मात्रा बताएं; समझी गई संख्या मेल नहीं खाती।','INTERPRETATION_CONFLICT')
        if raw_unit=='boxes':
            return self._clarify(token,'Box conversion is not supplied. How many individual sellable units do you need?','बॉक्स में कितनी इकाइयाँ हैं यह उपलब्ध नहीं है। कितने अलग बिक्री पैक चाहिए?','CLARIFY_UNIT',pending={'kind':'unit','sku_id':product['sku_id']})
        if raw_unit=='litre' and not default_litre:
            return self._clarify(token,'Please confirm the number of packs and their pack size. I will not guess a volume conversion.','कृपया पैक की संख्या और आकार बताएं। मैं लीटर से पैक अनुमान नहीं लगाऊँगा।','CLARIFY_UNIT',pending={'kind':'unit','sku_id':product['sku_id']})
        if quantity is None and proposal.action!='remove_item':
            return self._clarify(token,'How many sellable units of this exact SKU would you like?','इस उत्पाद के कितने बिक्री पैक चाहिए?','CLARIFY_QUANTITY',pending={'kind':'quantity','sku_id':product['sku_id']})
        # A trade-up is an alternative. Never silently turn acceptance into two packs.
        trade_up=product['sku_id']=='P001' and settings['offered_sku']=='P001' and any(line.sku_id=='P002' for line in self.engine.cart(token).lines)
        if trade_up and proposal.action!='remove_item' and self.tools.context(token)['preferences']['cross_sell_hint']=='Parachute 200 ml to 500 ml trade-up':
            keep_both=bool(re.search(r'\bkeep both\b|\bboth packs\b|दोनों पैक|दोनों रख',normalise(text)))
            if not keep_both:
                return self._clarify(token,'The 500 ml suggestion is an alternative to 200 ml. To switch, first ask to remove P002, then request P001 with its exact quantity. If you want both, explicitly say keep both packs. Your draft is unchanged.','500 मिलीलीटर का सुझाव 200 मिलीलीटर की जगह है। बदलने के लिए पहले P002 हटाने को कहें, फिर P001 की सही मात्रा बताएँ। दोनों चाहिए तो साफ कहें दोनों पैक रखें। ड्राफ्ट नहीं बदला।','CLARIFY_TRADE_UP',critical=False)
        operation={'set_quantity':'set','add_quantity':'add','remove_item':'remove'}[proposal.action]
        if re.search(r'\b(change|make|set|update|instead)\b',normalise(text)):
            operation='set'
        if operation=='remove' and raw_quantity is not None:
            return self._clarify(token,'Do you want the entire SKU removed, or a new total quantity?','क्या पूरा उत्पाद हटाना है, या नई कुल मात्रा तय करनी है?','CLARIFY_REMOVAL')
        try:
            cart=self.engine.edit_cart(token,CartEdit(operation=operation,sku_id=product['sku_id'],quantity=None if operation=='remove' else quantity))
        except OrderError as exc:
            if exc.code=='INSUFFICIENT_STOCK':
                alternatives=[p for p in products if p['name']==product['name'] and p['sku_id']!=product['sku_id'] and p['available_units']>=p['moq_units']]
                available=product['available_units']
                options='; '.join(f"{p['name']} {p['pack_size']} ({p['sku_id']})" for p in alternatives[:2])
                self._update(token,pending={'kind':'quantity','sku_id':product['sku_id']})
                return self._response(token,self._say(token,f"Only {available} units of that SKU are available. Shall we revise? Alternatives need your agreement: {options}",f"इस उत्पाद के केवल {available} पैक उपलब्ध हैं। मात्रा बदलें? विकल्प आपकी सहमति से ही चुनेंगे: {options}"),'STOCK_CONSTRAINT')
            raise
        self._update(token,pending=None,failures=0)
        if was_summary:
            summary=self.engine.prepare_summary(token,language=settings['language'])
            return self._response(token,summary.text,'CORRECTED_SUMMARY')
        detail=self._say(token,'Draft updated. ','ड्राफ्ट बदल दिया। ')
        if default_litre:
            detail+=self._say(token,'Using the README default 1-litre packs; pack size and billing price will be read back for confirmation. ','README के अनुसार 1 लीटर पैक चुने हैं; पुष्टि से पहले पैक और कीमत पढ़ेंगे। ')
        detail+=self._say(token,f"{product['name']} {product['pack_size']}. Draft total INR {cart.total_paise/100:.2f}. Ask for a summary when ready.",f"{product['name']} {product['pack_size']}। कुल INR {cart.total_paise/100:.2f}। तैयार होने पर सारांश मांगें।")
        if offer:
            suggestion=self._offer(token)
            if suggestion['code']=='CROSS_SELL_OFFERED':
                detail+=' '+suggestion['reply']
                return self._response(token,detail,'CART_UPDATED',recommendation=suggestion['recommendation'])
        return self._response(token,detail,'CART_UPDATED')
