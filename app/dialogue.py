"""State-aware local conversation, with independently validated business tools.

The diagnostic rule controller remains useful for deterministic regression tests.
The live adapter takes this path for *every* open conversational turn instead.
"""
import json
import re
from collections import Counter

from app.assent import identity_claim_name, identity_name_match
from app.catalogue import normalise
from app.contracts import ConfirmationEvidence, State
from app.database import connection
from app.dialogue_contracts import DialogueDecision
from app.semantic import record_decision


class ModelDialogue:
    def _dialogue_context(self,token,state):
        settings=self._settings(token)
        pending=json.loads(settings['pending_json']) if settings['pending_json'] else None
        with connection(self.engine.database) as conn:
            s=self.engine._session(conn,token,private=False)
            name=conn.execute('SELECT name FROM retailers WHERE retailer_id=?',(s['retailer_id'],)).fetchone()[0]
            prior=conn.execute("SELECT response_json FROM conversation_turns WHERE session_id=? AND status='complete' ORDER BY rowid DESC LIMIT 1",(s['session_id'],)).fetchone()
        last=json.loads(prior[0])['reply'] if prior else f'Am I speaking with {name}?'
        context={'retailer_name':name,'state':state['state'],'mode':state['mode'],
                 'language':settings['language'],'simulation_time':self.engine.clock.now().isoformat(),
                 'last_question':last,'pending':pending,'recent_dialogue':self._dialogue_history.get(token,[])}
        if state['verified'] and state['permission']:
            products=self.engine.catalogue(token)
            context['cart']=self.engine.cart(token).model_dump()
            offered=settings['offered_sku']
            context['offered_product']=next(({k:p[k] for k in ('sku_id','name','pack_size')} for p in products if p['sku_id']==offered),None)
            if self.memory: context['confirmed_preferences']=self.memory.context(token)
        return context

    def _model_dispatch(self,token,text,input_id,uncertain):
        state=self.engine.session_state(token)
        if state['state']==State.CLOSED:
            return self.snapshot(token)
        if self._privacy_denied(token,text):
            self.cancel_preference(token); self._cancel_if_needed(token)
            return self._response(token,self._say(token,'I can help with this account only. What would you like to check for your shop?','मैं केवल आपके खाते में मदद कर सकता हूँ। अपनी दुकान के लिए क्या जानना चाहेंगे?'),'PRIVACY_DENIED')
        if uncertain or not text.strip():
            return self._response(token,self._say(token,'I missed that. Could you repeat the part about what you need?','यह साफ नहीं सुनाई दिया। कृपया अपनी ज़रूरत दोहराएँ।'),'UNCLEAR_INPUT')
        context=self._dialogue_context(token,state)
        try:
            decision=self.interpreter.decide(text,context)
            if not isinstance(decision,DialogueDecision): decision=DialogueDecision.model_validate(decision)
            for action in decision.actions:
                if action.source_text.casefold() not in text.casefold():
                    raise ValueError('Model invented a source excerpt')
        except Exception:
            self._cancel_if_needed(token)
            response=self._response(token,self._say(token,'I had trouble processing that reply. Could you try once more? Your order has not been placed.','जवाब समझने में तकनीकी परेशानी हुई। कृपया फिर कहें। ऑर्डर नहीं बनाया गया है।'),'INTERPRETER_UNAVAILABLE')
            response['dialogue']={'model_called':True,'decision_valid':False,'wording':'backend'}
            return response
        target={'state':state['state'],'pending':context['pending'] or {}}
        summary=self._summary(token)
        if summary: target['playback']=summary.playback.model_dump()
        decision_id=record_decision(self.engine,token,input_id,text,decision,target)
        response=self._execute_dialogue(token,text,input_id,state,context,decision,decision_id)
        response=self._phrase_dialogue(text,context,decision,response)
        response['dialogue']={**response.get('dialogue',{}),'model_called':True,'decision_valid':True,
                              'actions':[a.action for a in decision.actions]}
        history=self._dialogue_history.setdefault(token,[])
        history.extend([{'role':'retailer','text':text[:350]},{'role':'assistant','text':response['reply'][:350]}])
        del history[:-4]
        if response['state']==State.CLOSED: self._dialogue_history.pop(token,None)
        # Runtime dialogue is bounded, session-local, and never retailer memory.
        while len(self._dialogue_history)>32: self._dialogue_history.pop(next(iter(self._dialogue_history)))
        return response

    def _execute_dialogue(self,token,text,input_id,state,context,decision,decision_id):
        actions=decision.actions
        kinds={a.action for a in actions}
        if 'do_not_call' in kinds:
            self.cancel_preference(token)
            return self._response(token,self._say(token,'I have recorded do-not-call and cancelled pending callbacks.','दोबारा कॉल न करने की इच्छा दर्ज की और लंबित कॉलबैक रद्द किए।'),'DO_NOT_CALL',outcome=self.tools.do_not_call(token))
        if kinds & {'complaint','escalate'}:
            self.cancel_preference(token); self._cancel_if_needed(token)
            action=next(a for a in actions if a.action in {'complaint','escalate'})
            kind='complaint' if action.action=='complaint' else 'commercial_request' if action.note=='unauthorised_commercial_request' else 'human_request'
            outcome=self.tools.escalate(token,kind,text,allow_unverified=True)
            return self._response(token,self._say(token,'I have recorded a simulated representative ticket for your request.','आपके अनुरोध पर प्रतिनिधि के लिए सिमुलेटेड टिकट दर्ज किया है।'),'ESCALATED',outcome=outcome)
        if 'language' in kinds:
            action=next(a for a in actions if a.action=='language')
            if action.language not in {'English','Hindi'}:
                outcome=self.tools.escalate(token,'unsupported_language','Requested language is not available',allow_unverified=True)
                return self._response(token,'I cannot reliably handle that language yet. I recorded a simulated representative ticket.','UNSUPPORTED_LANGUAGE',outcome=outcome)
            self._update(token,language=action.language,failures=0)
            actions=[a for a in actions if a.action!='language']; kinds={a.action for a in actions}
            if not actions:
                prompt=f"I will continue in English. Are you speaking for {context['retailer_name']}?" if state['state']==State.IDENTITY else 'I will continue in English. May we continue?' if state['state']==State.PERMISSION else 'I will continue in English. What would you like to do next?'
                return self._response(token,self._say(token,prompt,f"मैं हिंदी में बात करूँगा। {'क्या आप '+context['retailer_name']+' की ओर से बोल रहे हैं?' if state['state']==State.IDENTITY else 'क्या आगे बात कर सकते हैं?' if state['state']==State.PERMISSION else 'आपको किस चीज़ में मदद चाहिए?'}"),'LANGUAGE_CHANGED')
        if 'identity_no' in kinds:
            if decision.assent!='negative':
                return self._response(token,self._say(token,f"Just to check, are you speaking for {context['retailer_name']}?",f"पुष्टि कर लूँ, क्या आप {context['retailer_name']} की ओर से बोल रहे हैं?"),'VERIFY_IDENTITY')
            self.cancel_preference(token)
            # Close the bound account; never switch to a different spoken name.
            with self.engine._transaction() as conn:
                s=self.engine._session(conn,token,private=False)
                conn.execute('UPDATE sessions SET verified=0,permission=0 WHERE session_id=?',(s['session_id'],))
            return self._response(token,self._say(token,'Thank you for letting me know. I will end this call.','बताने के लिए धन्यवाद। कॉल समाप्त करता हूँ।'),'WRONG_RETAILER',outcome=self.tools.close(token,'wrong_retailer',allow_unverified=True))
        # A callback can be proposed before call permission. Its confirmation
        # still answers that exact appointment, not the permission question.
        pending=context['pending'] or {}
        if state['verified'] and state['mode']=='outbound' and pending.get('kind')=='callback' and decision.assent=='affirmative' and kinds=={'confirm'}:
            from datetime import datetime
            outcome=self.tools.callback(token,datetime.fromisoformat(pending['at']),input_id)
            self._update(token,pending=None,failures=0)
            return self._response(token,self._say(token,f"Callback confirmed for {pending['at']}. No order was placed.",f"{pending['at']} के लिए कॉलबैक तय है। ऑर्डर नहीं बनाया।"),'CALLBACK_CONFIRMED',outcome=outcome)
        if pending.get('kind')=='callback' and decision.assent=='negative':
            self._update(token,pending={'kind':'callback_time'})
            return self._response(token,self._say(token,'I have not booked that callback. What day and time would suit you instead?','कॉलबैक दर्ज नहीं किया। कौन सा दिन और समय ठीक रहेगा?'),'CALLBACK_NOT_BOOKED')
        if pending.get('kind')=='callback' and decision.assent=='conditional':
            return self._response(token,self._say(token,'I have not booked that callback. Could you clarify the condition or suggest another time?','कॉलबैक दर्ज नहीं किया। शर्त स्पष्ट करेंगे या कोई दूसरा समय बताएँगे?'),'CALLBACK_NEEDS_CLARIFICATION')
        if state['state']==State.IDENTITY:
            if 'identity_yes' not in kinds or decision.assent!='affirmative':
                return self._response(token,self._say(token,f"Are you speaking on behalf of {context['retailer_name']}?",f"क्या आप {context['retailer_name']} की ओर से बात कर रहे हैं?"),'VERIFY_IDENTITY')
            with connection(self.engine.database) as conn:
                names=[r[0] for r in conn.execute('SELECT DISTINCT name FROM retailers')]
            match=identity_name_match(identity_claim_name(text),context['retailer_name'],names)
            if match=='conflict':
                return self._response(token,self._say(token,f"This call is for {context['retailer_name']}. Are you representing that shop?",f"यह कॉल {context['retailer_name']} के लिए है। क्या आप इसी दुकान की ओर से हैं?"),'VERIFY_IDENTITY')
            if match=='candidate':
                return self._response(token,self._say(token,f"Did you mean {context['retailer_name']}?",f"क्या आपका मतलब {context['retailer_name']} है?"),'VERIFY_IDENTITY')
            self.engine.verify_identity(token,matches=True); self._update(token,failures=0)
            state=self.engine.session_state(token)
        if state['state']==State.PERMISSION:
            if 'decline' in kinds:
                inbound=state['mode']=='inbound_assistance'
                return self._response(token,self._say(token,'Understood. Thank you for your time.','ठीक है। आपके समय के लिए धन्यवाद।'),'CALL_ENDED' if inbound else 'PERMISSION_DECLINED',outcome=self.tools.close(token,'ended' if inbound else 'refusal',{'reason':'inbound_permission_declined' if inbound else 'permission_declined'}))
            if 'callback' in kinds and state['mode']=='outbound':
                action=next(a for a in actions if a.action=='callback')
                return self._action(token,action.source_text,action,input_id)
            if 'permission' not in kinds:
                return self._response(token,self._say(token,'Is now a convenient time for a quick conversation?','क्या अभी थोड़ी बात करने का समय है?'),'ASK_PERMISSION')
            self.engine.grant_permission(token,agrees=True); self._update(token,pending=None,failures=0)
            state=self.engine.session_state(token)
            remaining=[a for a in actions if a.action not in {'identity_yes','permission'}]
            if not remaining:
                prompt='What would you like to check?' if state['mode']=='inbound_assistance' else 'What products do you need today?'
                remembered=self.memory.context(token) if self.memory else {}
                style=remembered.get('response_style')
                prefix=f"I remember you prefer {'brief' if style=='short' else 'normal-length'} replies. " if style else ''
                hi_prefix=f"आपको {'छोटे' if style=='short' else 'सामान्य'} जवाब पसंद हैं, यह याद है। " if style else ''
                return self._response(token,self._say(token,prefix+prompt,hi_prefix+'आज आपको किस चीज़ में मदद चाहिए?'),'DISCOVERY')
            actions=remaining; kinds={a.action for a in actions}
        if state['mode']=='inbound_assistance':
            return self._model_inbound(token,text,input_id,actions,context)
        pending=context['pending'] or {}
        if pending.get('kind')=='preference':
            if self.memory and decision.assent=='affirmative' and kinds in ({'confirm'},{'confirm_preference'}):
                saved=self.memory.confirm(token,pending['proposal_id'],text,input_id,semantic_decision_id=decision_id)
                label='brief' if saved['value']=='short' else 'normal-length'
                return self._response(token,self._say(token,f'I will remember your preference for {label} replies for future calls. Full order readbacks remain complete.',f"आगे के लिए {'छोटे' if saved['value']=='short' else 'सामान्य'} जवाब याद रखूँगा। ऑर्डर सारांश पूरा रहेगा।"),'PREFERENCE_CONFIRMED')
            self.cancel_preference(token)
            if decision.assent=='negative':
                return self._response(token,self._say(token,'I will not save that preference. What would you like to do next?','यह पसंद नहीं सहेजूँगा। आगे क्या करना चाहेंगे?'),'PREFERENCE_DECLINED')
        if 'confirm' in kinds and decision.assent=='affirmative' and len(actions)==1:
            if state['state']==State.AWAITING_CONFIRMATION:
                if len(text)>500:
                    return self._response(token,'Could you confirm the current order separately from your other questions? No order has been placed.','CONFIRMATION_TOO_LONG')
                summary=self._summary(token)
                receipt=self.engine.confirm(token,ConfirmationEvidence(playback=summary.playback,transcript=text,input_id='turn-'+input_id,semantic_decision_id=decision_id))
                return self._response(token,self._say(token,'Your synthetic order is captured and stock reserved. This is not a delivery confirmation.','सिमुलेटेड ऑर्डर दर्ज हुआ और स्टॉक आरक्षित है। यह डिलीवरी की पुष्टि नहीं है।'),'ORDER_CAPTURED',outcome={'kind':'order','receipt':receipt})
            if state['state']==State.SUMMARY_PLAYING:
                self._cancel_if_needed(token)
                return self._response(token,self._say(token,'Let me finish a fresh full order readback before you confirm.','पुष्टि से पहले पूरा नया सारांश सुनना ज़रूरी है।'),'EARLY_CONFIRMATION')
            if state['state']==State.DISCOVERY and self.engine.cart(token).lines and not context.get('offered_product'):
                summary=self.engine.prepare_summary(token,language=self._settings(token)['language'])
                return self._response(token,summary.text,'SUMMARY_PLAYING')
        if not actions or kinds<={'clarify','confirm'}:
            if state['state'] in {State.SUMMARY_PLAYING,State.AWAITING_CONFIRMATION}: self._cancel_if_needed(token)
            if decision.assent=='conditional':
                return self._response(token,self._say(token,'I have not placed an order or accepted that condition. What would you like to clarify first?','ऑर्डर बनाया या शर्त स्वीकार नहीं की है। पहले क्या स्पष्ट करना चाहेंगे?'),'CONDITIONAL_REQUEST')
            if decision.assent=='negative' and state['state']==State.AWAITING_CONFIRMATION:
                return self._response(token,self._say(token,'I have not placed the order. What would you like to change or check?','ऑर्डर नहीं बनाया। क्या बदलना या जाँचना चाहेंगे?'),'CONFIRMATION_DECLINED')
            return self._response(token,self._say(token,'I can help with your products, prices, purchase history or draft order. What would you like to do next?','उत्पाद, कीमत, पिछली खरीद या ड्राफ्ट ऑर्डर में मदद कर सकता हूँ। क्या करना चाहेंगे?'),'CONVERSATION')
        if decision.assent=='conditional' and kinds & {'set_quantity','add_quantity','remove_item','confirm'}:
            self._cancel_if_needed(token)
            return self._response(token,self._say(token,'I have not changed or placed your order. Could you clarify the condition before we continue?','ऑर्डर बदला या बनाया नहीं है। आगे बढ़ने से पहले अपनी शर्त स्पष्ट करेंगे?'),'CONDITIONAL_REQUEST')
        results=[]
        edits={'set_quantity','add_quantity','remove_item'}
        batch=sum(a.action in edits for a in actions)>1
        correct_batch=batch and state['state'] in {State.SUMMARY_PLAYING,State.AWAITING_CONFIRMATION}
        for action in actions:
            if action.action in {'identity_yes','permission'}: continue
            if action.action=='preference':
                self._cancel_if_needed(token)
                if not self.memory:
                    result=self._response(token,'Preference memory is disabled. Nothing was saved.','MEMORY_DISABLED')
                elif action.preference_key!='response_style' or action.preference_value not in {'short','normal'}:
                    result=self._response(token,'I can remember a preference for brief or normal replies. Which would you prefer?','UNSUPPORTED_PREFERENCE')
                else:
                    self.memory.propose(token,text,input_id,semantic_decision_id=decision_id,semantic_value=action.preference_value)
                    label='brief' if action.preference_value=='short' else 'normal-length'
                    result=self._response(token,self._say(token,f'May I remember that you prefer {label} replies for future calls for {self.memory.policy.expiry_days} days? Order readbacks will still be complete.',f"क्या अगले {self.memory.policy.expiry_days} दिनों तक {'छोटे' if action.preference_value=='short' else 'सामान्य'} जवाब की पसंद याद रखूँ? ऑर्डर सारांश पूरा रहेगा।"),'PREFERENCE_PROPOSED')
            elif action.action=='retailer_stock':
                result=self._response(token,self._say(token,'I do not have a verified count of the stock in your shop. I can check distributor availability or your recorded purchases.','आपकी दुकान के स्टॉक की सत्यापित गिनती मेरे पास नहीं है। वितरक की उपलब्धता या दर्ज खरीद देख सकता हूँ।'),'RETAILER_STOCK_UNKNOWN')
            elif action.action=='reject_sku':
                offered=self._settings(token)['offered_sku']
                if offered: self.tools.reject_sku(token,offered)
                self._update(token,offered_sku=None,pending=None,failures=0)
                result=self._response(token,self._say(token,'We can skip that suggestion. Your existing draft is unchanged.','यह सुझाव छोड़ देते हैं। आपका ड्राफ्ट नहीं बदला।'),'CROSS_SELL_DECLINED')
            else:
                was_summary=self.engine.session_state(token)['state'] in {State.SUMMARY_PLAYING,State.AWAITING_CONFIRMATION}
                self._cancel_if_needed(token)
                result=self._action(token,action.source_text,action,input_id,was_summary=was_summary and not batch,semantic=True,offer=not batch)
            results.append(result)
            if result['state']==State.CLOSED or result['code'].startswith(('CLARIFY','INTERPRETATION','UNSUPPORTED')) or result.get('summary'):
                break
        if not results: return self._response(token,'What would you like to do next?','CONVERSATION')
        result=results[-1]
        if correct_batch and len(results)==len(actions) and all(r['code']=='CART_UPDATED' for r in results):
            summary=self.engine.prepare_summary(token,language=self._settings(token)['language'])
            return self._response(token,summary.text,'CORRECTED_SUMMARY')
        if len(results)<len(actions) and not result.get('summary') and result['state']!=State.CLOSED:
            result['reply']+=self._say(token,' I have not processed the remaining items yet.',' बाकी उत्पाद अभी नहीं जोड़े हैं।')
        if len(results)>1 and not result.get('summary'):
            result['reply']=' '.join(r['reply'] for r in results)
            result['completed_actions']=[r['code'] for r in results]
        return result

    def _model_inbound(self,token,text,input_id,actions,context):
        from app.inbound import query_kind
        if self.inbound is None:
            return self._response(token,'Inbound assistance is disabled. Please end this call.','INBOUND_DISABLED')
        if not actions:
            return self._response(token,self._say(token,'I can check prices, distributor availability and your own purchases. What do you need?','कीमत, वितरक की उपलब्धता और आपकी पिछली खरीद देख सकता हूँ। क्या जानना चाहेंगे?'),'INBOUND_HELP')
        if any(a.action not in {'catalogue','history','retailer_stock','language','complaint','escalate','clarify'} for a in actions):
            return self._inbound_read_only(token)
        a=actions[0]
        if a.action in {'language','complaint','escalate'}: return self._action(token,text,a,input_id)
        kind=query_kind(text)
        if kind=='write': return self._inbound_read_only(token)
        kind=kind if kind in {'catalogue','history','retailer_stock'} else {'catalogue':'catalogue','history':'history','retailer_stock':'retailer_stock'}.get(a.action)
        pending=context['pending'] or {}
        if not kind and pending.get('kind')=='inbound_product': kind=pending['query_kind']
        if not kind: return self._response(token,'What product or purchase record would you like to check?','INBOUND_HELP')
        result=self.inbound_queries.answer(token,text,kind,hint=pending.get('hint'))
        self._update(token,pending=result.get('pending'),failures=0)
        return self._response(token,self._say(token,result['en'],result['hi']),result['code'],inquiry=result['inquiry'])

    def _phrase_dialogue(self,text,context,decision,response):
        # Exact readbacks and financial/consent outcomes remain fully grounded.
        # Conversation wording is generated only after the tool result exists.
        protected={'SUMMARY_PLAYING','CORRECTED_SUMMARY','ORDER_CAPTURED','CALLBACK_PROPOSED',
                   'CALLBACK_CONFIRMED','PREFERENCE_PROPOSED','PREFERENCE_CONFIRMED','DO_NOT_CALL',
                   'CATALOGUE_FACTS','OWN_HISTORY','REPLENISHMENT_SUGGESTED','STOCK_CONSTRAINT',
                   'PRIVACY_DENIED','ESCALATED'}
        response['dialogue']={'wording':'backend'}
        if response['code'] in protected or response.get('summary') or response.get('inquiry'): return response
        try:
            phrasing_context={k:context[k] for k in ('language','last_question','mode','state')}
            phrasing_context['language']=response['language']
            phrasing_context['goal']=decision.conversational_goal
            phrasing_context['current_state']=response['state']
            phrasing_context['response_style']=next((m['value'] for m in response.get('memories',[]) if m['key']=='response_style'),'normal')
            wording=self.interpreter.phrase(text,phrasing_context,{'reply':response['reply'],'code':response['code']})
            # Never introduce or lose numeric facts, SKU IDs or catalogue names.
            numbers=lambda value:Counter(re.findall(r'\d+(?:\.\d+)?',value))
            if numbers(wording)!=numbers(response['reply']): raise ValueError('Changed numeric facts')
            if re.search(r'\b(?:placed|booked|reserved|saved|delivered|discount|tomorrow)\b',wording,re.I):
                raise ValueError('Generated an unvalidated commercial claim')
            for brand in ('parachute','saffola','livon','nihar','set wet'):
                if brand in normalise(wording) and brand not in normalise(response['reply']): raise ValueError('Invented product')
            if not 1<=len(wording)<=700: raise ValueError('Invalid speech length')
            response['reply']=wording; response['dialogue']['wording']='local_model'
        except Exception:
            response['dialogue']['wording']='backend_fallback'
        return response
