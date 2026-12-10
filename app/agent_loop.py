"""Bounded LLM-first dialogue; write barriers still allow response generation."""
import json
import os
import re
from time import perf_counter

from pydantic import ValidationError

from app.agent_tools import TOOLS, declarations,TURN_LANGUAGE_FIELDS
from app.agent_language import turn_language,language_ack
from app.agent_reply import reply_facts, render_reply, model_facts
from app.contracts import State
from app.orders import OrderError
from app.providers import ProviderUnavailable
from app.agent_verification import verify_approval, verify_reply, reply_evidence, verify_call_end
from app.semantic import approval_agrees
from app.agent_ack import transaction_ack,cart_ack,catalogue_ack,catalogue_recovery
from app.agent_confirmation import approval_context, confirmation_target, record_confirmation, proposal_wording, PROPOSALS
from app.turn_execution import checkpoint,current_execution,TurnCancelled,reconciliation
from app.latency import options,turn_timings
from app.agent_batch import execute_batch,pending_edits,business_key


def diagnostic_text(text,limit=1800):
    for name in ('AIROUTER_API_KEY','SARVAM_API_KEY','GEMINI_API_KEY','GROQ_API_KEY'):
        secret = os.environ.get(name)
        if secret:
            text = text.replace(secret, '[redacted]')
    return re.sub(r'(?:sk-[a-zA-Z0-9_-]{12,}|AIza[a-zA-Z0-9_-]{20,})', '[redacted]', text)[:limit]


def run_agent_turn(c, token, text, input_id, uncertain):
    from app.agent import SYSTEM, BOUNDARY, READS, SENSITIVE
    agent, started = c.interpreter, perf_counter()
    state = c.engine.session_state(token)
    if state['state'] == State.CLOSED and token not in c._agent_post_order:
        return c.snapshot(token)
    if uncertain or not text.strip():
        return c._response(token,c._msg(token,'unclear'),'UNCLEAR_INPUT')
    context = c._agent_context(token)
    if current_execution() and current_execution().speech_continuation:
        context['speech_continuation']=current_execution().speech_continuation
    context_seconds=perf_counter()-started
    tool_seconds=0
    optimization=options(c)
    target = {'state':state['state'], 'pending':json.loads(c._settings(token)['pending_json'] or '{}')}
    summary = c._summary(token)
    if summary:
        target['playback'] = summary.playback.model_dump()
    facts, trace, metrics, rejected = [context], [], [], []
    bank = reply_facts(facts, context['language'])
    context['reply_facts'] = model_facts(bank)
    from app.agent_projection import Projection
    projection=Projection(context,model_facts(bank))
    messages = [{'role':'user','parts':[{'text':json.dumps({'session':projection.context if optimization.compact_context else context,'retailer':text},ensure_ascii=False,separators=(',',':'))}]}]
    context_seconds=perf_counter()-started
    latest, response_only, repair_used, wrote = None, False, False, False
    completed = {}
    account_supplied = False
    used, tool_calls_used, verification_log = 0, 0, []
    starting_requests=c._agent_requests.get(token,0)
    mutations,unresolved,catalogue_unresolved=[],[],[]
    generated=[]
    if current_execution(): current_execution().requests=metrics
    conversation_evidence={
        'current_utterance':{'text':text,'source':'retailer','independently_verified':False},
        'previous_exchanges':[{'role':item['role'],'text':item.get('text','')[:650],
            'source':'retailer' if item['role']=='retailer' else 'prior_assistant_not_commercial_authority',
            'independently_verified':False,
            **({'delivery':c.delivery.get(item['response_id'])} if item.get('response_id') else {})} for item in c._dialogue_history.get(token,[])[-6:]],
        'confirmation':{key:value for key,value in c._agent_memory.get(token,{}).get('confirmation',{}).items()
                        if key in {'scope','prompt','intervened','last_exchange'}}}
    base_limit = agent.settings.max_requests_per_turn
    hard_limit = min(5,base_limit + agent.settings.max_repair_requests_per_turn)
    commercial_turn = state['state']==State.AWAITING_CONFIRMATION or token in c._agent_post_order
    language_decision,language_presentation=None,None

    def request(messages, tools, system, purpose='conversation'):
        nonlocal used, tool_calls_used
        checkpoint()
        if callable(getattr(agent,'check_available',None)):
            try: agent.check_available()
            except ProviderUnavailable as exc:
                metrics.append({'request_index':len(metrics)+1,'purpose':purpose,'status':'locally_blocked',
                                'error':exc.code,'seconds':0,'tokens':{},'possibly_billable':False})
                raise
        if current_execution() and current_execution().on_phase:
            current_execution().on_phase('verifying' if purpose in {'approval_verification','reply_verification','call_end_verification'} else 'thinking')
        if used >= base_limit and not (repair_used and purpose=='reply_verification' and used<hard_limit):
            raise ProviderUnavailable('TURN_REQUEST_LIMIT')
        count = c._agent_requests.get(token,0)
        if count >= agent.settings.max_requests_per_call:
            raise ProviderUnavailable('CALL_REQUEST_LIMIT')
        used += 1
        c._agent_requests[token] = count + 1
        if purpose not in {'approval_verification','reply_verification','call_end_verification'}:
            system += '\nActive language: '+c._settings(token)['language']+'. Choose reply_language from this utterance and explicit requests; active language is a default, not a lock.'
            if language_decision:
                system += ' This turn has chosen '+language_decision['language']+'; keep that language decision for the remaining calls and reply.'
        try:
            content, usage = agent.generate(messages,tools,system)
        except ProviderUnavailable as exc:
            usage=exc.details.pop('request_usage',None)
            if usage is None: usage={'seconds':0,'tokens':{},'status':'failed','error':exc.code,'possibly_billable':True}
            metrics.append({**usage,'request_index':len(metrics)+1,'purpose':purpose})
            if current_execution():
                current_execution().provider_failure={'error':exc.code,'provider_details':exc.details}
            raise
        metrics.append({**usage,'request_index':len(metrics)+1,'purpose':purpose,'status':usage.get('status','completed'),
                        'advertised_tool_count':len(tools),'business_operations':0})
        for part in content.get('parts',[]):
            if part.get('functionCall',{}).get('name')=='respond':
                generated.append(diagnostic_text(str(part['functionCall'].get('args',{}).get('text','')),limit=4000))
            elif part.get('text') and not part.get('thought'):
                generated.append(diagnostic_text(part['text'],limit=4000))
        checkpoint()
        tool_calls_used += sum(len(part['functionCall'].get('args',{}).get('edits',[])) or 1
            if part.get('functionCall',{}).get('name')=='edit_cart_batch' else 1
            for part in content.get('parts',[]) if 'functionCall' in part)
        if tool_calls_used > agent.settings.max_tools_per_turn:
            raise ProviderUnavailable('TURN_TOOL_LIMIT')
        return content

    def audit_wording(wording, proposal=None):
        # User-selected selective mode: ordinary replies have no verifier call.
        # Known consequential writes are checked even if annotations are omitted.
        critical = any(item['code'] in {'ORDER_CAPTURED','CALLBACK_CONFIRMED','PREFERENCE_CONFIRMED',
                       'DO_NOT_CALL','ESCALATED'} for item in trace)
        if commercial_turn or critical or (proposal and (proposal.claims or proposal.commercial_claims)):
            try:
                verdict = verify_reply(request,wording,bank,facts,c.engine.session_state(token),conversation=conversation_evidence)
            except ProviderUnavailable as exc:
                verification_log.append({'kind':'reply','result':'not_verified','reason':exc.code,
                    'verdict_reason':exc.details.get('reason'),'detail':diagnostic_text(str(exc.details.get('detail') or '')),
                    'assessment':diagnostic_text(str(exc.details.get('assessment') or '')),
                    'violations':[{key:diagnostic_text(value) for key,value in issue.items()}
                                  for issue in exc.details.get('violations',[])]})
                raise
            verification_log.append({'kind':'reply','result':'supported','reason':verdict['reason'],
                'assessment':diagnostic_text(verdict['detail']),'violations':[]})

    def finish(response, wording=None, error=None):
        checkpoint()
        execution=current_execution()
        if execution:
            response.update(response_id=execution.response_id,generation=execution.generation)
            c.delivery.generated(execution.response_id,execution.generation)
        record_confirmation(c,token,response,text)
        result = c._agent_finish(token,text,response,trace,metrics,started,wording=wording,error=error)
        result['dialogue']['rejected_replies'] = rejected
        result['dialogue']['response_only_pass'] = response_only
        result['dialogue']['repair_attempted'] = repair_used
        result['dialogue']['repair_outcome'] = ('failed' if error else 'response_generated') if repair_used else None
        result['dialogue']['claim_annotations'] = 'backend' if wording else 'structured'
        result['dialogue']['verification_mode'] = 'selective'
        result['dialogue']['request_attempts'] = used
        result['dialogue']['repair_extra_requests'] = max(0,used-base_limit)
        result['dialogue']['verification_triggered_by_context'] = commercial_turn
        result['dialogue']['verification'] = verification_log
        result['dialogue']['generated_responses']=generated[-3:]
        result['dialogue']['language_decision']=language_decision
        if optimization.instrumentation:
            result['timings']=turn_timings(started,context_seconds,tool_seconds,metrics,optimization.soft_target_seconds)
        result['dialogue']['model_called']=used>0
        result['mutation_receipts']=list(mutations)
        result['unresolved_operations']=list(unresolved)
        result['request_budget']={'used':starting_requests+used,'limit':agent.settings.max_requests_per_call,
            'remaining':max(0,agent.settings.max_requests_per_call-starting_requests-used),'approval_requests_required':2}
        result['dialogue']['unannotated_claims_independently_checked'] = any(
            item['kind']=='reply' and item['result']=='supported' for item in verification_log)
        return result

    def recover_language(reason):
        result=finish(language_ack(c,token,language_presentation),wording='backend_language_acknowledgement')
        result['dialogue'].update(response_error=reason,backend_reason='language_change_acknowledgement')
        return result

    try:
        remaining=agent.settings.max_requests_per_call-starting_requests
        if remaining<=0 or (remaining<2 and (target['state']==State.AWAITING_CONFIRMATION or target['pending'].get('kind') in {'callback','preference'})):
            raise ProviderUnavailable('CALL_REQUEST_LIMIT' if remaining<=0 else 'VERIFICATION_BUDGET_EXHAUSTED')
        for index in range(hard_limit):
            available = declarations(optimization.cart_batch,optimization.cart_ack,optimization.tool_subsets)
            current = c.engine.session_state(token)
            if response_only or used >= agent.settings.max_requests_per_turn - 1:
                available = [tool for tool in available if tool['name']=='respond']
            elif token in c._agent_post_order:
                available = [tool for tool in available if tool['name'] in {'respond','get_order_receipt','end_call','opt_out','set_language'}]
            elif not (current['verified'] and current['permission']):
                available = [tool for tool in available if tool['name'] in {'respond','update_call_access','propose_callback','confirm_proposal','set_language','escalate','opt_out','end_call'}]
            elif account_supplied:
                available = [tool for tool in available if tool['name'] != 'get_account_overview']
            if optimization.tool_subsets:
                pending=json.loads(c._settings(token)['pending_json'] or '{}')
                omitted=set()
                if current['state']!=State.AWAITING_CONFIRMATION: omitted.add('confirm_order')
                if pending.get('kind') not in {'callback','preference'}: omitted.add('confirm_proposal')
                if token not in c._agent_post_order: omitted.add('get_order_receipt')
                if not c._settings(token)['offered_sku']: omitted.add('decline_offer')
                if current['mode']=='inbound': omitted.update({'edit_cart','prepare_order_summary','confirm_order','get_offer','decline_offer'})
                available=[tool for tool in available if tool['name'] not in omitted]
            if current['state']!=State.DISCOVERY or current['mode']=='inbound' or json.loads(c._settings(token)['pending_json'] or '{}'):
                available=[tool for tool in available if tool['name']!='edit_cart_batch']
            purpose='repair' if repair_used else 'response_generation' if {x['name'] for x in available}=={'respond'} else 'initial_interpretation' if used==0 else 'tool_continuation'
            content = request(messages,available,SYSTEM,purpose)
            proposal_metric=metrics[-1]
            calls = [part['functionCall'] for part in content['parts'] if 'functionCall' in part]
            if calls:
                advertised={tool['name'] for tool in available}
                if any(call.get('name') not in advertised for call in calls):
                    raise ProviderUnavailable('TOOL_NOT_ADVERTISED')
                for candidate in calls:
                    if candidate['name']=='edit_cart_batch':
                        if len(calls)!=1: raise ProviderUnavailable('MIXED_BATCH_ACTIONS')
                        try: envelope=TOOLS['edit_cart_batch'][0].model_validate(candidate.get('args',{}))
                        except ValidationError: raise ProviderUnavailable('INVALID_BATCH_ENVELOPE') from None
                        language=envelope.reply_language or c._settings(token)['language']
                        if any((item.reply_language and item.reply_language!=language) or item.language_only!=envelope.language_only for item in envelope.edits):
                            raise ProviderUnavailable('CONFLICTING_TURN_LANGUAGE')
                old_language=c._settings(token)['language']
                language_decision,presentation=turn_language(c,token,calls,language_decision)
                if presentation:
                    language_presentation=latest=presentation
                    commercial_turn=True
                if old_language!=c._settings(token)['language']:
                    facts.append(c._agent_context(token))
                    bank=reply_facts(facts,c._settings(token)['language'])
                    current=c.engine.session_state(token)
                    target={'state':current['state'],'pending':json.loads(c._settings(token)['pending_json'] or '{}')}
                    summary=c._summary(token)
                    if summary: target['playback']=summary.playback.model_dump()
                if presentation and any(call['name'] in {'confirm_order','confirm_proposal'} for call in calls):
                    return finish(language_ack(c,token,presentation),wording='backend')
            if len(calls)==1 and calls[0]['name']=='respond':
                try:
                    proposal = TOOLS['respond'][0].model_validate(calls[0].get('args',{}))
                    if language_presentation and language_presentation['code']=='CORRECTED_SUMMARY':
                        return finish(language_presentation,wording='backend')
                    wording = render_reply(proposal,bank)
                    wording = proposal_wording(c,token,latest,wording)
                    audit_wording(wording,proposal)
                    c._agent_focus(token,proposal.model_copy(update={'text':wording}),bank)
                except (ValidationError,ProviderUnavailable) as exc:
                    reason = exc.code if isinstance(exc,ProviderUnavailable) else 'INVALID_REPLY_FORMAT'
                    rejected.append({'reason':reason,'text':diagnostic_text(str(calls[0].get('args',{}).get('text','')))})
                    local_errors = {'UNSUPPORTED_OUTCOME_CLAIM','UNSUPPORTED_COMMERCIAL_CLAIM','INVALID_FACT_REFERENCE',
                                    'INVALID_REPLY_LENGTH','INVALID_REPLY_FORMAT','REPLY_VERIFICATION_REJECTED'}
                    if reason not in local_errors:
                        raise
                    if mutations or unresolved or catalogue_unresolved:
                        raise ProviderUnavailable(reason)
                    if repair_used or used + 2 > hard_limit:
                        raise ProviderUnavailable(reason)
                    repair_used = True
                    response_only = True
                    messages.extend([content,{'role':'user','parts':[{'functionResponse':{
                        **({'id':calls[0]['id']} if calls[0].get('id') else {}), 'name':'respond', 'response':{
                            'error':reason,'verification_reason':exc.details.get('reason') if isinstance(exc,ProviderUnavailable) else None,
                            'verification_detail':exc.details if isinstance(exc,ProviderUnavailable) else {},
                            'catalogue_evidence':reply_evidence('',bank,facts,c.engine.session_state(token),{})['catalogue_results'],
                            'reply_facts':model_facts(bank),'instruction':'Correct the unsupported assertion using the matching facts. Write naturally; product names, pack sizes and numbers are allowed. Do not ask the retailer to repeat understood input.'}}}]}])
                    continue
                response = latest or c._response(token,'','CONVERSATION')
                response.update(c._language_metadata(token),language=c._settings(token)['language'])
                response['reply'] = wording
                return finish(response)
            if not calls:
                wording = ' '.join(part.get('text','') for part in content['parts'] if not part.get('thought'))
                if not wording.strip() or len(wording)>1800:
                    raise ProviderUnavailable('INVALID_REPLY_LENGTH')
                wording = proposal_wording(c,token,latest,wording)
                try:
                    audit_wording(wording)
                except ProviderUnavailable as exc:
                    rejected.append({'reason':exc.code,'text':diagnostic_text(wording)})
                    if mutations or unresolved or catalogue_unresolved:
                        raise
                    if exc.code!='REPLY_VERIFICATION_REJECTED' or repair_used or used+2>hard_limit:
                        raise
                    repair_used=response_only=True
                    messages.extend([content,{'role':'user','parts':[{'text':json.dumps({
                        'error':exc.code,'reason':exc.details.get('reason'),'verification_detail':exc.details,'reply_facts':model_facts(bank),
                        'catalogue_evidence':reply_evidence('',bank,facts,c.engine.session_state(token),{})['catalogue_results'],
                        'instruction':'Correct the factual assertion. Respond without executing business actions or asking the retailer to repeat understood input.'})}]}])
                    continue
                response = latest or c._response(token,'','CONVERSATION')
                response.update(c._language_metadata(token),language=c._settings(token)['language'])
                response['reply'] = wording.strip()
                result = finish(response)
                result['dialogue']['claim_annotations'] = 'not_supplied'
                return result
            if any(call['name']=='respond' for call in calls):
                raise ProviderUnavailable('MIXED_REPLY_ACTIONS')
            if any(call['name'] not in TOOLS for call in calls):
                raise ProviderUnavailable('UNKNOWN_TOOL')
            names = [call['name'] for call in calls]
            boundaries = [name for name in names if name in BOUNDARY]
            if boundaries and (len(boundaries)>1 or names[-1] != boundaries[0]):
                raise ProviderUnavailable('MIXED_BOUNDARY_ACTIONS')
            if set(names) & SENSITIVE and (len(names)!=1 or wrote):
                raise ProviderUnavailable('MIXED_APPROVAL_ACTIONS')
            if response_only or used > agent.settings.max_requests_per_turn - 1:
                raise ProviderUnavailable('RESPONSE_ONLY_MODE')
            messages.append(content)
            results, correction, protocol_error, batch_error = [], bool(language_presentation and language_presentation['code']=='CORRECTED_SUMMARY'), False, False
            for call in calls:
                name, args, replayed = call['name'], None, False
                try:
                    checkpoint()
                    args = TOOLS[name][0].model_validate(call.get('args',{}))
                    if language_decision and language_decision['language_only'] and name!='set_language':
                        response_only=True
                        raise OrderError('LANGUAGE_ONLY_TURN','This turn only selects a language. No permission, account access or business action was authorized. Respond in the chosen language and resume the pending question.')
                    key = (name,json.dumps(business_key(args.model_dump()),sort_keys=True))
                    if name not in READS and key in completed:
                        data = dict(completed[key])
                        result, replayed = None, True
                        if 'cart' in data:
                            from app.agent import cart_facts
                            data['cart'] = cart_facts(c.engine.cart(token))
                    else:
                        if name=='end_call':
                            verdict=verify_call_end(request,{'utterance':text,'latest_fragment':
                                (current_execution().speech_continuation or {}).get('latest_text',text) if current_execution() else text,
                                'recent_dialogue':c._dialogue_history.get(token,[])[-4:],
                                'pending':target['pending'],'cart':context.get('cart'),
                                'proposed_reason':args.reason})
                            verification_log.append({'kind':'call_end',**verdict})
                            if verdict['decision']!='end_call':
                                raise OrderError('CALL_END_NOT_AUTHORIZED','This finishes a request or is ambiguous, not a clear request to end the call. Preserve existing items, interpret the whole unfinished order, and ask only for missing product/pack/quantity details. Clarify call-level intent if necessary.')
                        if batch_error and name=='prepare_order_summary':
                            raise OrderError('UNRESOLVED_ITEM','Resolve the preceding item error before preparing the financial review.')
                        if name=='prepare_order_summary' and c._agent_memory.get(token,{}).get('unresolved_edits'):
                            raise OrderError('UNRESOLVED_ITEM','Resolve all pending batch item questions before reviewing this order.')
                        proof = None
                        pending = target['pending']
                        valid_target = (target['state']==State.AWAITING_CONFIRMATION and summary is not None and not pending
                                        if name=='confirm_order' else pending.get('kind') in {'callback','preference'})
                        if name in {'confirm_order','confirm_proposal'} and args.assent=='affirmative' and valid_target:
                            call_remaining = agent.settings.max_requests_per_call-c._agent_requests.get(token,0)
                            if min(base_limit-used,call_remaining,agent.settings.max_tools_per_turn-tool_calls_used) < 1:
                                verification_log.append({'kind':'approval','result':'not_verified','reason':'budget'})
                                raise ProviderUnavailable('VERIFICATION_BUDGET_EXHAUSTED')
                            try:
                                scope='current_order' if name=='confirm_order' else pending['kind']
                                confirmation=approval_context(c,token,scope)
                                target['confirmation_key']=confirmation['key']
                                proof = verify_approval(request,{
                                    'utterance':text,'review':confirmation['review'],
                                    'languages':c._language_metadata(token),
                                    'preceding_question':confirmation['prompt'],
                                    'confirmation_context':{'scope':scope,'intervened':confirmation['intervened'],
                                                            'last_exchange':confirmation['last_exchange']},
                                    'proposed_decision':args.model_dump(exclude={'evidence'})})
                            except ProviderUnavailable as exc:
                                verification_log.append({'kind':'approval','result':'not_verified','reason':exc.code})
                                raise
                            agreed = approval_agrees(args.model_dump(),proof)
                            checkpoint()
                            verification_log.append({'kind':'approval','result':'agreed' if agreed else 'disagreed',
                                                     'decision':proof['decision'],'scope':proof['scope']})
                            if not agreed:
                                raise OrderError('APPROVAL_NEEDS_CLARIFICATION',
                                    'Approval check found '+proof['decision']+'. Clarify the condition, correction or target; no commitment was executed.')
                            proof['confirmation_key']=confirmation['key']
                        wrote |= name not in READS
                        began_tool=perf_counter()
                        try:
                            if name=='edit_cart_batch': data,result=execute_batch(c,token,text,input_id,args,target)
                            else: data,result = c._agent_tool(token,text,input_id,name,args,target,approval_verification=proof)
                        finally: tool_seconds+=perf_counter()-began_tool
                        proposal_metric['business_operations']+=len(args.edits) if name=='edit_cart_batch' else 1
                        data = dict(data)
                        if data.get('mutation'): pending_edits(c,token,data)
                        if name not in READS:
                            completed[key] = data
                    code = result['code'] if result else data.get('error','OK')
                    if data.get('mutation') and not any(item['mutation_id']==data['mutation']['mutation_id'] for item in mutations):
                        mutations.append(data['mutation'])
                    for receipt in data.get('mutations',[]):
                        if not any(item['mutation_id']==receipt['mutation_id'] for item in mutations): mutations.append(receipt)
                    unresolved.extend(item for item in data.get('unresolved_operations',[]) if item not in unresolved)
                    catalogue_unresolved.extend(data.get('unresolved_queries',[]))
                    commercial_turn |= name in {'get_products','get_account_overview','get_cart','get_order_receipt',
                                                'edit_cart','edit_cart_batch','get_offer','propose_callback','propose_preference'} or 'account' in data or code in {'CALLBACK_PROPOSED','PREFERENCE_PROPOSED'}
                    data.pop('result',None)  # Legacy tool prose is never a dialogue instruction.
                    if result:
                        latest = result
                        data.update(event=code,outcome=result.get('outcome'),recommendation=result.get('recommendation'))
                        if code in {'CALLBACK_PROPOSED','PREFERENCE_PROPOSED'}:
                            confirmation=confirmation_target(c,token,PROPOSALS[code])
                            if confirmation:
                                data['confirmation_prompt']=confirmation['prompt']
                        correction |= code=='CORRECTED_SUMMARY'
                        if code in {'SUMMARY_PLAYING','CORRECTED_SUMMARY'} and name=='prepare_order_summary':
                            trace.append({'tool':name,'code':code})
                            return finish(result,wording='backend')
                        if code in {'ORDER_CAPTURED','CALLBACK_CONFIRMED','PREFERENCE_CONFIRMED','DO_NOT_CALL','CALL_ENDED'}:
                            trace.append({'tool':name,'code':code})
                            acknowledged=transaction_ack(c,token,result)
                            acknowledged=finish(acknowledged,wording='backend_transaction_acknowledgement')
                            acknowledged['dialogue'].update(authoritative_acknowledgement=True,backend_reason='successful_transaction_acknowledgement')
                            return acknowledged
                        if name in BOUNDARY or (result['state']==State.CLOSED and not result.get('conversation_open')):
                            response_only = True
                    if code=='OK' and (name=='get_account_overview' or (name=='update_call_access' and 'account' in data)):
                        account_supplied = True
                except (OrderError,ValidationError,ValueError) as exc:
                    batch_error = True
                    code = exc.code if isinstance(exc,OrderError) else 'INVALID_TOOL_ARGUMENTS'
                    field = '.'.join(map(str,exc.errors()[0]['loc'])) if isinstance(exc,ValidationError) else 'quantity' if 'QUANTITY' in code else 'request_status' if code=='CONDITIONAL_REQUEST' else 'evidence'
                    data = {'error':code,'field':field,'message':str(exc) if isinstance(exc,OrderError) else 'Correct the field using the declared schema; ask for missing information.'}
                    if name=='edit_cart':
                        commercial_turn=True
                        unresolved.append({'code':code,'product':args.product if args else text[:100],'status':'rejected_or_unresolved'})
                        c._cancel_if_needed(token)
                        if args and current['verified'] and current['permission'] and current['state'] != State.CLOSED:
                            from app.agent import product_facts,cart_facts
                            from app.catalogue import resolve_products
                            data.update(products=product_facts(resolve_products(args.product,c.engine.catalogue(token))),cart=cart_facts(c.engine.cart(token)))
                    protocol_error |= code in {'SOURCE_SCOPE_REQUIRED','INVALID_TOOL_ARGUMENTS','INVALID_QUANTITY_SOURCE'}
                entry = {'tool':name,'code':code}
                if data.get('field'):
                    entry['field'] = data['field']
                if replayed:
                    entry['replayed_without_execution'] = True
                trace.append(entry)
                facts.append(data)
                facts.extend(item['data'] for item in data.get('items',[]))
                if data.get('items'): facts.append({'cart':data['cart']})
                c._agent_remember(token,data)
                bank = reply_facts(facts,c._settings(token)['language'])
                visible=projection.result(data,model_facts(bank)) if optimization.compact_context else {**data,'reply_facts':model_facts(bank)}
                results.append({'functionResponse':{'name':name,**({'id':call['id']} if call.get('id') else {}),'response':visible}})
            messages.append({'role':'user','parts':results})
            execution=current_execution()
            if (optimization.cart_ack and len(calls)==1 and calls[0]['name'] in {'edit_cart','edit_cart_batch'}
                and target['state']==State.DISCOVERY and not target['pending'] and not protocol_error and not batch_error
                and mutations and not unresolved and not c._agent_memory.get(token,{}).get('unresolved_edits')
                and args.response_mode=='backend_acknowledgement' and args.request_complete and not args.has_additional_request
                ):
                result=finish(cart_ack(c,token,mutations),wording='backend_cart_acknowledgement')
                result['dialogue'].update(backend_reason='validated_cart_acknowledgement',authoritative_acknowledgement=True)
                return result
            if correction and c._summary(token):
                result = c._response(token,c._summary(token).text,'CORRECTED_SUMMARY')
                return finish(result,wording='backend')
            if protocol_error:
                if repair_used:
                    response_only = True
                repair_used = True
            if response_only:
                messages.append({'role':'user','parts':[{'text':'The business action is complete or needs clarification. Respond naturally using verified results. No further business tools are permitted in this turn.'}]})
        raise ProviderUnavailable('TURN_REQUEST_LIMIT')
    except TurnCancelled:
        # Reconcile durable work only; never run a new business tool or verifier.
        with reconciliation():
            current=c.engine.session_state(token)
            receipts=c.engine.mutation_receipts(token,source_input_id=input_id) if current['verified'] and current['permission'] else []
            if receipts: c.engine.record_mutation_status(token,'mutation_ack_recovered',receipts)
            response=c.snapshot(token)
            response.update(reply='',code='TURN_CANCELLED',cancelled=True,mutation_receipts=receipts)
            result=c._agent_finish(token,text,response,trace,metrics,started,wording='cancelled',error='TURN_CANCELLED')
            result['dialogue'].update(generated_responses=generated[-3:],verification=verification_log,request_attempts=used)
            if current_execution():
                result['timings']={**turn_timings(started,context_seconds,tool_seconds,metrics,optimization.soft_target_seconds),
                                   **current_execution().cancellation_timings()}
                for item in metrics:
                    if item.get('status')!='locally_blocked': item['superseded']=True
            return result
    except ProviderUnavailable as exc:
        if language_decision and language_decision['language_only']:
            return recover_language(exc.code)
        current=c.engine.session_state(token)
        if current['verified'] and current['permission']:
            mutations[:]=c.engine.mutation_receipts(token,source_input_id=input_id)
        acknowledgement=transaction_ack(c,token,latest,mutations=mutations,unresolved=unresolved)
        if acknowledgement:
            if mutations: c.engine.record_mutation_status(token,'mutation_ack_recovered',mutations)
            result=finish(acknowledgement,wording='backend_acknowledgement')
            result['dialogue'].update(authoritative_acknowledgement=True,response_error=exc.code,
                                     backend_reason='successful_transaction_acknowledgement')
            if repair_used:
                result['dialogue']['repair_outcome']='backend_acknowledged'
            return result
        clarification=catalogue_ack(c,token,catalogue_unresolved) if catalogue_unresolved else cart_ack(c,token,[],unresolved) if unresolved else None
        if clarification:
            result=finish(clarification,wording='backend_clarification')
            result['dialogue'].update(response_error=exc.code,backend_reason='grounded_clarification_recovery')
            return result
        if exc.code in {'REPLY_VERIFICATION_REJECTED','VERIFICATION_INCOMPLETE'}:
            grounded=catalogue_recovery(c,token,facts)
            if grounded:
                result=finish(grounded,wording='backend_catalogue_recovery')
                result['dialogue'].update(response_error=exc.code,backend_reason='authoritative_catalogue_recovery')
                if repair_used: result['dialogue']['repair_outcome']='backend_facts_delivered'
                return result
        if (not wrote and not verification_log and target['state']!=State.AWAITING_CONFIRMATION
            and target['pending'].get('kind') not in {'callback','preference'}
            and c._settings(token)['language'] in {'English','Hindi'}
            and agent.fallback is not None and exc.code!='CALL_REQUEST_LIMIT' and not exc.code.endswith(('HTTP_429','COOLDOWN'))):
            response = c._model_dispatch(token,text,input_id,uncertain)
            response['dialogue'] = {'provider':'local','fallback_reason':exc.code,'cloud_requests':metrics,'tools':trace}
            return response
        if wrote or exc.code not in {'VERIFICATION_BUDGET_EXHAUSTED','CALL_REQUEST_LIMIT','TURN_REQUEST_LIMIT'}:
            c._cancel_if_needed(token)
        response = c._agent_unavailable(token,exc.code,exc.details)
        if latest and latest.get('outcome'):
            response['outcome'] = latest['outcome']
        result = finish(response,wording='backend_fallback',error=exc.code)
        result['dialogue']['provider_details'] = exc.details
        result.setdefault('provider_status',{key:exc.details[key] for key in ('cause_code','retry_after_seconds') if key in exc.details})
        return result
    except Exception:
        # A completed write remains successful even if an unexpected response
        # error occurs. Never expose the exception or attempt the write again.
        if language_decision and language_decision['language_only']:
            return recover_language('RESPONSE_GENERATION_FAILED')
        current=c.engine.session_state(token)
        if current['verified'] and current['permission']:
            mutations[:]=c.engine.mutation_receipts(token,source_input_id=input_id)
        acknowledgement=transaction_ack(c,token,latest,mutations=mutations,unresolved=unresolved)
        if acknowledgement is None:
            raise
        if mutations: c.engine.record_mutation_status(token,'mutation_ack_recovered',mutations)
        result=finish(acknowledgement,wording='backend_acknowledgement')
        result['dialogue'].update(authoritative_acknowledgement=True,response_error='RESPONSE_GENERATION_FAILED',
                                 backend_reason='successful_transaction_acknowledgement')
        return result
