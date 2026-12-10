import {$,el,table,button,description,detail,money,date,Reads} from './dom.js';
import {Receipts} from './receipts.js';
import {Ledger} from './ledger.js';
import {runtime,observed,business} from './system.js';

const eventNames={identity_verified:'Retailer identity verified',permission_granted:'Permission recorded',cart_edited:'Draft updated',cart_edit_rejected:'Draft edit rejected',summary_prepared:'Current review prepared',complete_order_review_displayed:'Full order review displayed',summary_playback_completed:'Order readback completed',summary_invalidated:'Previous review invalidated',order_reserved:'Database transaction committed',confirmation_rejected:'Order confirmation rejected',call_callback:'Consented callback recorded',ticket_recorded:'Escalation ticket recorded',insight_recorded:'Market feedback recorded',do_not_call_updated:'Do-not-call preference saved'};
const reasonNames={DO_NOT_CALL:'Do not call',OUTSIDE_WINDOW:'Outside calling window',LANGUAGE_NOT_VERIFIED:'Language review pending',INVALID_CALLBACK:'Callback unavailable',ATTEMPT_INTERVAL:'Recent call attempt',WEEKLY_LIMIT:'Weekly attempt limit',REFUSAL_COOLDOWN:'Refusal cooldown',RECENT_ORDER:'Recent captured order'};
export class Operations {
  constructor(hooks){
    this.h=hooks;this.reads=new Reads();this.receipts=new Receipts(this.reads);this.ledger=new Ledger(this.reads,this.receipts,(...args)=>this.select(...args));
    this.session=null;this.sessionEpoch=0;this.queueData=[];this.localEvents=[];this.active=false;
    const distributor=el('select');distributor.id='queue-distributor';distributor.setAttribute('aria-label','Filter queue distributor');distributor.append(el('option','All distributors'));distributor.firstChild.value='';$('queue-language').after(distributor);
    const transport=el('span','','transport-note');transport.id='transport-note';$('speech-mode-note').before(transport);
    for(const id of ['queue-search','queue-filter','queue-language','queue-distributor'])$(id).addEventListener(id==='queue-search'?'input':'change',()=>this.renderQueue());
    $('voice-mode').addEventListener('change',()=>this.transport());
    $('refresh-queue').addEventListener('click',()=>this.h.refreshQueue().catch(()=>{$('schedule-status').textContent='Queue unavailable. Retry refresh.';}));
    document.addEventListener('desk:navigate',event=>{if(event.detail==='ledger')this.ledger.refresh();if(event.detail==='system')this.refresh();});
    document.querySelectorAll('[data-close]').forEach(b=>b.addEventListener('click',()=>$(b.dataset.close).close()));
    $('diagnostics-open').addEventListener('click',()=>{this.diagnostics();this.inspector('diagnostics-dialog');});
    $('scenarios-open').addEventListener('click',()=>this.inspector('scenarios-dialog'));
    $('inspect-transaction').addEventListener('click',()=>{this.h.open('desk');document.querySelector('[data-register="activity"]').click();});
  }
  bootstrap(data){
    this.bootstrapData=data;runtime(data);
    $('connection-label').textContent='ONLINE';
    this.transport();
    if(!this.systemLoaded){this.systemLoaded=true;this.reads.get('system','/api/demo/system').then(data=>{business(data);this.scenarios(data.scenarios);}).catch(()=>{this.systemLoaded=false;$('scenario-content').replaceChildren(el('p','Scenario catalogue unavailable. Refresh the page to retry.','data-error'));});}
    this.context();this.refresh();
  }
  call(active){
    if(active!==this.active){this.active=active;this.renderQueue();if(this.catalogue)this.scenarios(this.catalogue);if(active){this.started=performance.now();this.timer=setInterval(()=>{if(!document.body.classList.contains('hands-free'))$('call-duration').textContent=new Date(performance.now()-this.started).toISOString().slice(14,19);},1000);}else{clearInterval(this.timer);this.signal();}}
    if(!document.body.classList.contains('hands-free')){$('phone-status').hidden=!active;$('mic-status').textContent=this.h.recording()?'Microphone recording':'Push-to-talk';$('assistant-status').textContent=$('activity').textContent;}
    this.diagnosticsIfOpen();
    const retailer=this.bootstrapData?.contacts.find(c=>c.contact_id===$('contact').value);
    if(retailer&&$('call-mode').value==='outbound')$('retailer-detail').textContent=`${retailer.retailer_id} / ${retailer.distributor_id}`;
  }
  inspector(id){document.dispatchEvent(new CustomEvent('desk:inspector',{detail:id}));$(id).show();}
  transport(){
    $('transport-note').textContent=$('voice-mode').value==='hands-free'?'FULL DUPLEX · EXPERIMENTAL':'PUSH-TO-TALK · HOLD MIC TO SPEAK';
  }
  begin(){
    document.body.dataset.orderState='empty';
    this.session=null;this.sessionEpoch++;this.current=null;this.lastResponseKey=null;this.localEvents=[];this.events=[];this.reads.cancel('journal');this.reads.cancel('session-orders');this.receipts.begin();$('cross-sell-evidence')?.remove();$('call-journal').replaceChildren(el('p','Starting a new call…','empty-copy'));$('draft-version').textContent='—';$('order-lifecycle').querySelectorAll('span').forEach(n=>n.classList.remove('reached'));
  }
  response(response){
    this.current=response;
    document.body.dataset.orderState=response.outcome?.kind==='order'?'confirmed':response.outcome?'exception':response.state==='AWAITING_CONFIRMATION'||response.state==='SUMMARY_PLAYING'?'review':response.cart?.lines?.length?'draft':'empty';
    if(document.body.dataset.orderState==='review')document.querySelector('[data-register="order"]').click();
    if(response.session_id!==this.session){this.session=response.session_id;this.sessionEpoch++;this.localEvents=[];}
    $('draft-version').textContent=response.cart?`v${response.cart.version}`:'—';
    const receipt=response.outcome?.kind==='order'?response.outcome.receipt:null;
    const phases=[Boolean(response.cart?.lines?.length),Boolean(response.cart?.lines?.length),Boolean(receipt)||['SUMMARY_PLAYING','AWAITING_CONFIRMATION'].includes(response.state),Boolean(receipt)];
    $('order-lifecycle').querySelectorAll('span').forEach((node,i)=>node.classList.toggle('reached',phases[i]));
    $('order-lifecycle').setAttribute('aria-label',receipt?'Confirmed reservation':response.state==='AWAITING_CONFIRMATION'?'Current review presented; awaiting approval':response.cart?.lines?.length?'Validated draft; no stock reserved':'Empty draft');
    for(const node of $('conversation').querySelectorAll('[data-review-version]'))if(Number(node.dataset.reviewVersion)!==response.cart?.version||node.dataset.reviewId!==response.summary?.utterance_id)node.classList.add('superseded');
    const entries=response.dialogue?.tools||[];
    const key=response.response_id||`${response.code}:${response.cart?.version}:${response.reply}`;
    if(key!==this.lastResponseKey){
      this.lastResponseKey=key;
      for(const entry of entries)this.localEvents.push({kind:`Tool result / ${entry.tool}`,at:new Date().toISOString(),source:entry.replayed_without_execution?'Recorded result recovered · no repeated execution':`${entry.code||'Result returned'} · a result alone does not prove a write`,evidence:{tool:entry.tool,code:entry.code,field:entry.field,replayed_without_execution:entry.replayed_without_execution}});
      for(const check of response.dialogue?.verification||[])this.localEvents.push({kind:'Independent reply verification',at:new Date().toISOString(),source:'Verifier result',evidence:check});
      if(response.dialogue?.wording==='backend_fallback')this.localEvents.push({kind:'Backend recovery reply',at:new Date().toISOString(),source:'Response generation fallback',evidence:{code:response.code}});
      this.localEvents=this.localEvents.slice(-60);
    }
    if(receipt)this.receipts.capture(receipt.order_id).catch(()=>{});
    if(response.recommendation){
      const r=response.recommendation,section=el('div','','policy-row');section.id='cross-sell-evidence';
      section.append(el('strong',`Suggested / ${r.name} · ${r.pack_size}`),detail('Why this suggestion?',`Backend evidence: ${(r.reason_codes||[]).join(', ')}. ${r.hint_evidence?'Retailer hint: '+r.hint_evidence+'. ':''}MOQ ${r.moq_units}; distributor availability ${r.available_units}. This is an offer, not an accepted order.`));
      $('cross-sell-evidence')?.remove();$('register-context').append(section);
    }
    this.signal();this.renderJournal();
  }
  signal(event){
    // Signals never replay actions or feed operator data back into the agent.
    if(event?.type==='transcript_partial'||event?.type==='frame')return;
    if(event?.type==='turn_cancelled'||event?.type==='response_cancelled')this.localEvents.push({kind:'Response interrupted',at:new Date().toISOString(),source:'Refreshing committed state; cancellation does not undo writes',evidence:{generation:event.generation}});
    clearTimeout(this.refreshTimer);this.refreshTimer=setTimeout(()=>this.refresh(),180);
  }
  async refresh(){
    if(this.refreshing){this.refreshAgain=true;return;}this.refreshing=true;
    const epoch=this.sessionEpoch,session=this.session;
    try{
      const tasks=[this.reads.get('summary','/api/demo/summary').then(data=>{observed(data);this.summary=data;const select=$('ledger-distributor'),selected=select.value;select.replaceChildren(el('option','All distributors'));select.firstChild.value='';for(const id of data.distributors){const option=el('option',id);option.value=id;select.append(option);}select.value=selected;})];
      const receiptRevision=this.receipts.revision;
      tasks.push(this.reads.get('latest-order','/api/demo/orders?limit=1').then(data=>{const latest=data.rows[0];if(latest&&receiptRevision===this.receipts.revision)this.receipts.latestRecord(latest);}));
      if(session){
        const params=new URLSearchParams({limit:100,session});
        tasks.push(this.reads.get('journal',`/api/demo/events?${params}`).then(data=>{if(epoch!==this.sessionEpoch)return;this.events=data.rows;this.renderJournal();}));
        tasks.push(this.reads.get('session-orders',`/api/demo/orders?${params}`).then(async data=>{if(epoch!==this.sessionEpoch)return;await Promise.all(data.rows.reverse().map(r=>this.receipts.capture(r.order_id)));}));
        const distributor=this.bootstrapData?.contacts.find(r=>r.contact_id===$('contact').value)?.distributor_id,version=this.current?.cart?.version;
        if(distributor&&this.current?.cart?.lines?.length)tasks.push(this.reads.get('draft-stock',`/api/demo/inventory?limit=100&distributor=${encodeURIComponent(distributor)}`).then(data=>{
          if(epoch!==this.sessionEpoch||this.current?.cart?.version!==version)return;
          const committed=this.current.outcome?.kind==='order'&&this.current.outcome.receipt.draft_version===version;
          for(const line of this.current.cart.lines){const row=$('draft-lines').querySelector(`[data-sku="${line.sku_id}"]`),stock=data.rows.find(r=>r.sku_id===line.sku_id);if(!row||!stock)continue;row.querySelector('.stock-projection')?.remove();row.append(el('small',`Actual available: ${stock.available_units} · ${committed?'Committed reservation':'Projected reservation'}: ${line.quantity}${committed?'':' (draft only)'}`,'stock-projection'));}
        }));
      }
      const results=await Promise.allSettled(tasks);
      if(results.some(r=>r.status==='rejected'&&r.reason.name!=='AbortError'))$('transaction-detail').textContent='Database view refresh failed; voice operation continues. Open Ledger to retry.';
      if(document.body.dataset.page==='ledger')await this.ledger.refresh();
      this.diagnosticsIfOpen();
    }finally{this.refreshing=false;if(this.refreshAgain){this.refreshAgain=false;this.signal();}}
  }
  queue(data){
    this.queueData=data.candidates||[];
    const selected=$('queue-language').value;$('queue-language').replaceChildren(el('option','All languages'));$('queue-language').firstChild.value='';
    for(const language of [...new Set(this.queueData.map(r=>r.preferred_language))].sort()){const option=el('option',language);option.value=language;$('queue-language').append(option);}$('queue-language').value=selected;
    const dist=$('queue-distributor'),selectedDistributor=dist.value;dist.replaceChildren(el('option','All distributors'));dist.firstChild.value='';
    for(const id of [...new Set((this.bootstrapData?.contacts||[]).map(c=>c.distributor_id))].sort()){const option=el('option',id);option.value=id;dist.append(option);}dist.value=selectedDistributor;
    this.renderQueue();
    if(this.catalogue)this.scenarios(this.catalogue);
  }
  renderQueue(){
    const search=$('queue-search').value.toLowerCase(),filter=$('queue-filter').value,language=$('queue-language').value,distributor=$('queue-distributor').value;
    const rows=this.queueData.map(r=>({...r,distributor_id:this.bootstrapData?.contacts.find(c=>c.contact_id===r.contact_id)?.distributor_id||'—'})).filter(r=>(!search||JSON.stringify(r).toLowerCase().includes(search))&&(!language||r.preferred_language===language)&&(!distributor||r.distributor_id===distributor)&&(filter==='all'||filter==='eligible'&&r.eligible||filter==='blocked'&&!r.eligible||filter==='callback'&&r.consented_callback));
    $('schedule-rows').replaceChildren(table(['Retailer','Language / distributor','Window / cadence','Priority','Admission','Action'],rows.map(r=>{
      const why=description(r.eligible?r.consented_callback?'Ready · agreed callback':'Eligible now':r.reason_codes.map(c=>reasonNames[c]||c).join(' · '),'');
      why.append(detail('Why this retailer?',`${r.consented_callback?'Due consented callback · '+date(r.callback_due_at)+'. ':''}${r.elapsed_days??'Unknown'} days since latest purchase / ${r.retailer_cadence_days}-day cadence. Urgency ${r.urgency?.toFixed(2)??'unavailable'}. ${r.eligible?'Eligible for manual candidate demonstration; human language review may still be pending.':r.reason_codes.map(c=>reasonNames[c]||c).join('; ')+'.'} Calling window ${r.calling_window} IST. Backend admission is always rechecked.`));
      const action=button('Select retailer ↗',()=>this.select(r.contact_id));action.disabled=!r.eligible||this.active;
      return [description(r.name,r.retailer_id),description(r.preferred_language,r.distributor_id),description(r.calling_window+' IST',`${r.retailer_cadence_days}-day cadence`),description(r.consented_callback?'Due callback':r.urgency?.toFixed(2)??'Unknown',r.elapsed_days==null?'No purchase date':`${r.elapsed_days} days since purchase`),why,action];
    })));
  }
  async select(contactId,retailerId,inspect=false){
    if(inspect){this.h.open('desk');document.querySelector('[data-register="context"]').click();await this.context(retailerId);return;}
    if(this.active)return;
    if(contactId){const option=[...$('contact').options].find(o=>o.value===contactId);if(!option||option.disabled)return;$('contact').value=contactId;$('contact').dispatchEvent(new Event('change'));this.h.open('desk');$('scenarios-dialog').close();}
  }
  async context(id){
    const selected=this.bootstrapData?.contacts.find(c=>c.contact_id===$('contact').value);
    id=id||selected?.retailer_id||this.queueData.find(c=>c.contact_id===$('contact').value)?.retailer_id;
    if(!id)return;
    $('retailer-context').replaceChildren(el('p','Reading retailer record…','empty-copy'));
    try{
      const data=await this.reads.get('profile',`/api/demo/retailers/${encodeURIComponent(id)}`),p=data.profile;
      const dl=el('dl');
      for(const [name,value] of [['Retailer',`${p.retailer_id} · ${p.name}`],['Distributor',p.distributor_id],['Location',Object.values(p.location).filter(Boolean).join(' · ')],['Language',p.language],['Calling window',p.calling_window+' IST'],['Cadence',p.frequency_days+' days'],['Typical order',money(p.typical_order_value_paise)+' · soft guide'],['Preferred brands',p.preferred_brands],['Cross-sell hint',p.cross_sell_hint],['Shop stock','Unknown'],['Outbound contact',p.do_not_call?'Do not call':'Subject to scheduling gates']]){dl.append(el('dt',name),el('dd',value));}
      const history=el('details');history.append(el('summary',`Purchase summaries / ${data.purchase_history.length} SKUs`),table(['Product','Latest / previous','Date'],data.purchase_history.map(r=>[description(r.name,r.pack_size),`${r.last_quantity} / ${r.previous_quantity}`,r.order_date])),el('p','Imported purchase summaries. Captured reservations below are not delivered stock.'));
      const reservations=detail('Captured reservations',data.captured_reservations.length?data.captured_reservations.map(r=>`${r.order_id} · ${money(r.total_paise)} · ${date(r.created_at)}`).join('\n'):'No captured reservations.');
      const memory=detail('Persistent confirmed memory',data.confirmed_memory.length?data.confirmed_memory.map(r=>`${r.key}: ${r.value} · expires ${date(r.expires_at)}`).join('\n'):'No current confirmed memory.');
      $('retailer-context').replaceChildren(dl,history,reservations,memory);
    }catch(error){if(error.name!=='AbortError')$('retailer-context').replaceChildren(el('p',error.message,'data-error'));}
  }
  renderJournal(){
    const database=[...(this.events||[])].reverse().map(e=>({kind:eventNames[e.kind]||e.kind.replaceAll('_',' '),at:e.created_at,source:`${e.kind==='order_reserved'?'COMMITTED':e.kind.includes('rejected')?'REJECTED':'RECORDED'} / SQLite audit #${e.event_id}`,evidence:e.evidence,style:e.kind==='order_reserved'?'committed':e.kind.includes('rejected')?'rejected':''}));
    const render=e=>{
      const row=el('article','',`journal-entry ${e.style||''}`),info=el('div'),time=el('time',new Date(e.at).toLocaleTimeString('en-GB',{timeZone:'Asia/Kolkata',hour12:false}));
      time.dateTime=e.at;time.title=date(e.at);row.append(time);info.append(el('strong',e.kind),el('small',e.source));
      if(e.evidence&&Object.keys(e.evidence).length){const d=el('details');d.append(el('summary','Evidence'),el('pre',JSON.stringify(e.evidence,null,2)));info.append(d);}row.append(info);return row;
    };
    if(!database.length&&!this.localEvents.length){$('call-journal').replaceChildren(el('p','No recorded actions yet.','empty-copy'));return;}
    const nodes=[el('h3',`DATABASE JOURNAL / SIMULATION CLOCK · ${database.length} latest events`,'register-label'),...database.map(render)];
    if(this.localEvents.length){
      const observations=el('details','','turn-observations');observations.append(el('summary',`Model & transport observations / browser clock · ${this.localEvents.length}`),el('p','Observed when replies arrived. These use the browser clock; they are not the database commit chronology. Tool results do not alone prove a successful write.'),...this.localEvents.map(render));nodes.push(observations);
    }
    $('call-journal').replaceChildren(...nodes);
  }
  diagnosticsIfOpen(){if($('diagnostics-dialog').open)this.diagnostics();}
  diagnostics(){
    const review=this.h.review().export(),node=el('div','','system-block');
    const rows=[['LLM requests (metered)',review.token_reporting.requests],['Reported input / output tokens',`${review.reported_llm_tokens.input??'Unavailable'} / ${review.reported_llm_tokens.output??'Unavailable'}`],['Reported LLM cost / USD',review.reported_llm_cost_usd==null?'Unavailable':String(review.reported_llm_cost_usd)],['Requests without reported cost',review.requests_without_reported_cost],['First audio p50 / p95',review.first_audio.samples?`${review.first_audio.p50_seconds.toFixed(2)}s / ${review.first_audio.p95_seconds.toFixed(2)}s · n=${review.first_audio.samples}`:'Unavailable · no audio samples'],['Browser history truncated',String(review.history_truncated)],['Human microphone validation','Pending']];
    node.append(table(['Current browser call','Observed'],rows));
    const latest=[...review.entries].reverse().find(e=>e.kind==='reply');
    for(const [label,data] of [['Latest response timings',latest?.timings],['Submitted speech usage',review.submitted_speech_usage],['Verification / recovery',latest?{checks:latest.verification,fallback:latest.fallback,repair_outcome:latest.repair_outcome}:null]]){const d=el('details');d.append(el('summary',label),el('pre',data?JSON.stringify(data,null,2):'Unavailable'));node.append(d);}
    $('diagnostics-content').replaceChildren(node);
  }
  scenarios(catalogue){
    this.catalogue=catalogue;
    const fixtures=[['Hindi → English','TEST-0063','Switch language mid-call; check language badge and preserved draft.'],['Out-of-stock request','TEST-0059','R059 / P001 has zero source stock. Inspect current distributor inventory.'],['Previous-order complaint','TEST-0063','Inspect imported history and the simulated escalation ticket.'],['Quantity correction','TEST-0063','Change a quantity; inspect draft version and superseded review.'],['Boxes versus pieces','TEST-0083','Ask for boxes. Pack conversions require clarification; no guessed conversion.'],['Refusal with callback','TEST-0063','Decline, then agree a specific callback. Inspect consent and due time.']];
    const nodes=fixtures.map(([name,contact,text])=>{const section=el('section','','scenario'),record=this.bootstrapData?.contacts.find(c=>c.contact_id===contact),select=button(`Locate ${contact} ↗`,()=>this.select(contact));select.disabled=this.active||!record?.eligible;section.append(el('h3',name),el('p',text),select);if(!record?.eligible)section.append(el('p','Contact currently unavailable: '+(record?.eligibility_reasons||['Check Call Queue']).map(c=>reasonNames[c]||c).join(' · ')));return section;});
    const full=el('details');full.append(el('summary',`Supplied scenario catalogue / ${catalogue.length}`));for(const item of catalogue)full.append(detail(item.scenario_id+' · '+item.name,item.setup+'\nExpected: '+item.expected_behaviour+'\nPass: '+item.pass_criteria));
    $('scenario-content').replaceChildren(...nodes,full);
  }
}
