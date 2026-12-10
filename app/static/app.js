import {Recorder} from './audio.js';
import {CallReview} from './review.js';
import {HandsFreeCall} from './duplex.js';
import {Navigation} from './navigation.js';
import {presented} from './presentation.js';
import {Operations} from './operations.js';

const $ = id => document.getElementById(id);
const state = {socket: null, call: false, busy: false, ending: false, awaitingStop: false,
  response: null, audio: null, lastAudio: null, pending: null, recorder: null, recording: false,
  opening: false, wantRecord: false, captureGeneration: 0, minEpoch: 0, bootstrap: null, startingAccount: false,
  speechEndedAt: null, uploadAckSeconds: null, review: new CallReview()};
let recordingTimer, processingTimer, stopWaiters = [];
let handsFree;
let operations;
const navigation=new Navigation(page=>document.dispatchEvent(new CustomEvent('desk:navigate',{detail:page})));
const money = paise => new Intl.NumberFormat('en-IN', {style:'currency',currency:'INR'}).format(paise / 100);
const inboundMode = () => $('call-mode').value === 'inbound_assistance';
const contacts = () => inboundMode() ? state.bootstrap?.inbound?.accounts || [] : state.bootstrap?.contacts || [];
const contactKey = item => inboundMode() ? item.account_id : item.contact_id;

function notice(text, style = '') { $('notice').textContent = text; $('notice').className = `notice ${style}`; }
function send(message) {
  if (state.socket?.readyState !== WebSocket.OPEN) throw new Error('Call disconnected. Start a new call.');
  state.socket.send(JSON.stringify(message));
}
function activity(text, active = false) {
  clearTimeout(processingTimer);
  if (active && state.busy && !state.recording) processingTimer = setTimeout(() => {
    if (state.busy && !state.ending) notice('Still waiting for the speech or conversation provider. Stop or End remains available; your message will not be automatically resent.','pending');
  },20000);
  $('activity').replaceChildren();
  const dot = document.createElement('span'); dot.className = `dot ${active ? '' : 'muted'}`;
  $('activity').append(dot, document.createTextNode(text));
}
function replyNotice(response) {
  const failure = response.failure_category || response.dialogue?.error || response.dialogue?.response_error;
  if (failure) {
    const status = response.provider_status || response.dialogue?.provider_details || {};
    const delay = status.retry_after_seconds;
    notice(`${response.reply}${delay > 0 ? ` Retry after ${Math.ceil(delay)} seconds.` : ''}`,'error');
  } else notice(response.tts_disabled ? 'Reply ready. Hold to speak again.' : 'Reply ready. You can speak again or stop playback.');
}
function controls() {
  navigation.call(state.call);
  operations?.call(state.call);
  if(handsFree?.active) { handsFree.controls(); return; }
  $('voice-mode').disabled=state.call;
  const eligible = contacts().some(item => contactKey(item) === $('contact').value && (inboundMode() || item.eligible));
  $('start').disabled = !eligible || state.call || state.ending;
  $('contact').disabled = state.call; $('language').disabled = state.call;
  $('call-mode').disabled = state.call;
  $('start').textContent = inboundMode() ? 'Start assistance call' : 'Start call ↗';
  const unavailable = !state.call || !state.response || (state.response.state === 'CLOSED' && !state.response.conversation_open) || state.busy || state.awaitingStop || state.ending;
  // Keep a held button live so release cannot be swallowed during async setup.
  $('record').disabled = unavailable && !state.wantRecord;
  $('record').classList.toggle('recording', state.recording);
  $('record-label').textContent = state.recording ? 'Recording… release to send' : state.opening ? 'Opening microphone…' : state.wantRecord && state.awaitingStop ? 'Stopping reply…' : 'Hold to speak';
  $('stop').disabled = !state.call || state.ending;
  $('end').disabled = !state.call || state.ending;
  $('opt-out').disabled = !state.call || !state.response || state.ending;
  $('play').hidden = !(state.audio?.blocked || (!state.audio && state.lastAudio)) || state.awaitingStop || state.ending || state.busy || state.recording || state.opening;
  $('play').textContent = state.audio?.blocked ? 'Play reply' : 'Replay reply';
  $('download-review').disabled = state.review.entries.length === 0;
}
function bubble(speaker, text, detail) {
  $('empty-conversation')?.remove();
  const node = document.createElement('div'); node.className = `bubble ${speaker === 'Retailer' ? 'retailer' : ''}`;
  if(speaker==='Marico assistant' && state.response?.summary && ['SUMMARY_PLAYING','CORRECTED_SUMMARY'].includes(state.response.code)){
    node.dataset.reviewVersion=state.response.summary.version;node.dataset.reviewId=state.response.summary.utterance_id;
  }
  const label = document.createElement('span'); label.className = 'speaker'; label.textContent = speaker;
  const timestamp=document.createElement('time'); timestamp.dateTime=new Date().toISOString();
  timestamp.textContent=new Date().toLocaleTimeString('en-GB',{hour12:false}); label.append(timestamp);
  const content=document.createElement('span');content.className='transcript-text';content.textContent=text || '(No reliable speech detected)';
  node.append(label,content);
  let detailNode = null;
  if (detail) { detailNode = document.createElement('small'); detailNode.textContent = detail; node.append(detailNode); }
  $('conversation').append(node);
  const expanded=speaker==='Marico assistant' && node.scrollHeight+20>$('conversation').clientHeight;
  document.body.classList.toggle('review-expanded',expanded);
  if(expanded)document.body.style.setProperty('--review-height',`${node.scrollHeight+20}px`);
  while ($('conversation').children.length > 100) $('conversation').firstChild.remove();
  $('conversation').scrollTop = $('conversation').scrollHeight;
  return detailNode;
}
function paragraph(parent, text, tag = 'p') { const node = document.createElement(tag); node.textContent = text; parent.append(node); return node; }
function showResponse(response) {
  const previousLines=new Map((state.response?.session_id===response.session_id?state.response?.cart?.lines||[]:[]).map(line=>[line.sku_id,line.quantity]));
  state.response = response;
  const inbound = response.mode === 'inbound_assistance';
  $('language-badge').textContent = response.language;
  const labels = {IDENTITY:'Verify identity',PERMISSION:'Ask permission',DISCOVERY:'Conversation in progress',
    SUMMARY_PLAYING:'Readback in progress',AWAITING_CONFIRMATION:'Awaiting confirmation',CLOSED:'Call complete'};
  $('call-badge').textContent = inbound && response.state === 'DISCOVERY' ? 'Assistance in progress' : labels[response.state] || 'Conversation';
  if (response.state === 'CLOSED' && response.conversation_open) $('call-badge').textContent = 'Order captured · call open';
  $('step-identity').classList.toggle('active', response.verified);
  $('step-permission').classList.toggle('active', response.permission);
  $('step-draft').classList.toggle('active', inbound ? response.permission : Boolean(response.cart?.lines?.length));
  $('step-confirm').classList.toggle('active', inbound ? Boolean(response.inquiry) : response.outcome?.kind === 'order');
  $('inquiry-card').hidden = !(inbound && response.verified && response.permission && response.state !== 'CLOSED');
  $('inquiry-facts').replaceChildren();
  const inquiry = response.inquiry;
  if (inquiry?.kind === 'catalogue') {
    const p = inquiry.product;
    paragraph($('inquiry-facts'),`${p.name} · ${p.pack_size}`,'strong');
    paragraph($('inquiry-facts'),`${money(p.billing_price_paise)} per ${p.selling_unit}`);
    paragraph($('inquiry-facts'),`Distributor availability: ${p.available_units} sellable units`);
    paragraph($('inquiry-facts'),`Source snapshot ${inquiry.source_snapshot_date} · Current simulator balance`,'small');
  } else if (inquiry?.kind === 'history') {
    if (!inquiry.records.length) paragraph($('inquiry-facts'),'No recorded purchase for this product. Missing is not zero.');
    for (const row of inquiry.records) {
      paragraph($('inquiry-facts'),`${row.name} · ${row.pack_size}`,'strong');
      paragraph($('inquiry-facts'),`${row.quantity} units · ${row.order_date}`);
      paragraph($('inquiry-facts'),row.record_type === 'captured_reservation' ? 'Captured reservation · not delivered' : 'Supplied purchase summary','small');
    }
    if (inquiry.has_more) paragraph($('inquiry-facts'),'Showing three most recent records.','small');
  } else if (inquiry?.kind === 'retailer_stock') {
    paragraph($('inquiry-facts'),'Shop stock: unknown','strong');
    paragraph($('inquiry-facts'),'No retailer stock record was supplied or recorded. This does not mean zero stock.');
  } else paragraph($('inquiry-facts'),'Ask a product price, distributor availability or your own purchase history.');
  const lines = response.cart?.lines || [];
  $('memory-card').hidden = !(response.memory_enabled && response.verified && response.permission && response.state !== 'CLOSED');
  document.querySelector('#memory-card .card-footnote').textContent = inbound ? 'Existing preferences can be recalled. Preference changes are available in an outbound conversation.' : 'Say “keep replies short” or “use normal replies”, then confirm. Full order readbacks always stay complete.';
  $('memory-facts').replaceChildren();
  const remembered = response.memories?.[0], proposed = response.preference_proposal;
  $('memory-badge').textContent = remembered ? remembered.source_session_id === response.session_id ? 'Confirmed this call' : 'From previous call' : inbound ? 'Read only' : 'Confirm first';
  if (remembered) {
    paragraph($('memory-facts'),remembered.value === 'short' ? 'Brief replies' : 'Normal-length replies','strong');
    paragraph($('memory-facts'),`Confirmed ${new Date(remembered.created_at).toLocaleDateString('en-IN',{timeZone:'Asia/Kolkata'})} · Valid until ${new Date(remembered.expires_at).toLocaleDateString('en-IN',{timeZone:'Asia/Kolkata'})}`,'small');
  } else paragraph($('memory-facts'),'No confirmed preference yet.');
  if (proposed) paragraph($('memory-facts'),`Awaiting your confirmation: ${proposed.value === 'short' ? 'brief' : 'normal-length'} replies. Nothing saved yet.`);
  const suggestions = response.permission ? response.replenishment || [] : [];
  $('suggestions-card').hidden = !suggestions.length;
  $('suggestions').replaceChildren();
  for (const item of suggestions) {
    const row = document.createElement('div'); row.className = 'policy-row';
    paragraph(row,`${item.name} · ${item.pack_size}`,'strong');
    paragraph(row,item.proposed_units == null ? 'Quantity unknown — ask the retailer.' : `Estimate: ${item.proposed_units} ${item.selling_unit}${item.proposed_units === 1 ? '' : 's'} · ${money(item.suggested_total_paise)}`);
    const why = document.createElement('details'); paragraph(why,'Why this estimate?','summary');
    const h = item.own_history;
    if (h) paragraph(why,`Latest recorded purchase ${h.order_date}: ${h.last_quantity} units; previous: ${h.previous_quantity ?? 'unknown'}. ${h.provenance === 'captured_reservation_not_delivery' ? 'Latest record is a captured reservation, not delivery.' : ''}`);
    if (item.base_units != null) paragraph(why,`Rounded mean ${item.base_units}; MOQ ${item.moq_units}; available ${item.available_units}.`);
    if (item.urgency != null) paragraph(why,`Purchase-interval proxy ${item.urgency.toFixed(2)}. This does not measure retailer stock.`);
    if (item.basket_exceeds_typical_value) paragraph(why,'These estimates exceed the usual order value. Discuss priorities; this is not a spending limit.');
    row.append(why); $('suggestions').append(row);
  }
  $('draft-empty').hidden = lines.length > 0; $('draft-total').hidden = !lines.length;
  $('draft-badge').textContent = lines.length ? `v${response.cart.version} · ${lines.length} ${lines.length === 1 ? 'item' : 'items'}` : 'No items yet';
  $('draft-lines').replaceChildren();
  for (const line of lines) {
    const row = document.createElement('div'); row.className = 'draft-line';
    row.dataset.sku=line.sku_id;
    row.classList.toggle('changed',previousLines.has(line.sku_id)&&previousLines.get(line.sku_id)!==line.quantity);
    const description = document.createElement('div'), price = document.createElement('div'); price.className = 'line-price';
    paragraph(description,line.product_name,'strong');
    paragraph(description,`${line.sku_id} · ${line.pack_size} · ${line.quantity} ${line.selling_unit}${line.quantity === 1 ? '' : 's'}`,'small');
    paragraph(price,money(line.line_total_paise),'strong'); paragraph(price,`${money(line.unit_price_paise)} each`,'small');
    row.append(description,price); $('draft-lines').append(row);
  }
  if (response.cart) $('total').textContent = money(response.cart.total_paise);
  if (response.outcome) {
    $('outcome-card').hidden = false; $('outcome-detail').replaceChildren();
    const detail = $('outcome-detail'), outcome = response.outcome;
    if (outcome.kind === 'order') {
      $('outcome-title').textContent = 'Order captured';
      paragraph(detail,money(outcome.receipt.total_paise),'strong');
      paragraph(detail,`Reference ${outcome.receipt.order_id}`);
      paragraph(detail,'Distributor stock reserved. This is a synthetic order, not shipment or delivery confirmation.');
      $('draft-note').textContent = 'Explicitly confirmed against the current reviewed draft. Synthetic stock reserved.';
    } else {
      const names = {callback:'Callback agreed',escalated:'Representative ticket recorded',do_not_call:'Do not call recorded',
        refusal:'Closed without an order',wrong_retailer:'Wrong retailer',insight:'Market insight noted',ended:'Call ended',disconnected:'Call disconnected'};
      $('outcome-title').textContent = names[outcome.kind] || 'Call completed';
      if (outcome.due_at) paragraph(detail,`Scheduled: ${new Date(outcome.due_at).toLocaleString('en-IN',{timeZone:'Asia/Kolkata'})} IST`);
      if (outcome.ticket_id) paragraph(detail,`Reference ${outcome.ticket_id}`);
      paragraph(detail,outcome.kind === 'do_not_call' ? 'Future outbound calls are disabled for this retailer.' : 'Recorded in the local simulator. No actual call or human handoff has been placed.');
    }
  }
  if (response.events?.length) {
    $('outcome-card').hidden=false;
    if (!response.outcome) {
      $('outcome-title').textContent='Recorded requests · call open';
      $('outcome-detail').replaceChildren();
    }
    for (const event of response.events) {
      if (event.ticket_id && event.ticket_id!==response.outcome?.ticket_id)
        paragraph($('outcome-detail'),`Request ${event.ticket_id} · ${event.reason} · simulated; no discount or delivery approval`,'small');
      if (event.insight_id) paragraph($('outcome-detail'),`Market feedback ${event.insight_id} · retailer reported`,'small');
    }
  } else if (!response.outcome) $('outcome-card').hidden=true;
  controls();
  operations?.response(response);
}
function silence() {
  const current = state.audio || state.lastAudio; state.audio = state.lastAudio = null;
  if (current) {
    if (!current.acknowledged) current.review.interrupted = true;
    current.element.onended = current.element.onerror = null;
    current.element.onplay = current.element.onplaying = current.element.onseeking = current.element.onratechange = current.element.onvolumechange = null;
    current.element.pause(); current.element.removeAttribute('src'); current.element.load();
    if (current.blobUrl) URL.revokeObjectURL(current.url);
  }
  $('play').hidden = true;
  $('voice-output').hidden = true;
}
async function playCurrent() {
  const current = state.audio || state.lastAudio;
  if (!current) return;
  state.audio = current;
  try {
    current.element.muted = false;
    if (current.element.volume === 0) current.element.volume = 1;
    await current.element.play();
    if (state.audio === current) { current.blocked = false; activity('Assistant speaking',true); controls(); }
  } catch (error) {
    if (state.audio !== current) return;
    if (error.name === 'NotAllowedError') {
      current.blocked = true; notice('Tap “Play reply” to hear the assistant. A readback must finish before confirmation.','pending'); controls();
    } else {
      notice('Reply audio could not play. Stop it and ask for a fresh readback.','error');
      requestStop().catch(() => {});
    }
  }
}
function receiveAudio(meta, bytes = null) {
  if (state.awaitingStop || state.ending || meta.epoch < state.minEpoch) return;
  state.busy = false;
  const streamed = meta.type === 'audio_stream', textOnly = meta.type === 'text_reply';
  if ((!textOnly && !streamed && bytes.byteLength !== meta.nbytes) || (streamed && meta.url !== `/api/audio/${meta.audio_id}`)) { notice('Incomplete reply audio. Request a fresh readback.','error'); requestStop().catch(() => {}); return; }
  silence(); showResponse(meta.response);
  if (meta.transcript) bubble('Retailer',meta.transcript.text,meta.transcript.critical_uncertain ? 'Uncertain transcription · clarification required' : null);
  const cloudNames = {gemini:'Gemini',groq:'Groq',airouter:'AIRouter'};
  const processing = meta.response.dialogue?.wording === 'backend_fallback' ? 'Conversation paused' : cloudNames[meta.response.dialogue?.provider] ? `${cloudNames[meta.response.dialogue.provider]} conversation` : meta.response.dialogue?.model_called ? 'local AI conversation' : 'Assistant voice';
  const timing = streamed ? `Preparing streamed voice · ${processing}` : meta.timings.total_seconds ? `${meta.timings.total_seconds.toFixed(1)} s response · ${processing}` : 'Voice assistant';
  const timingNode = bubble('Marico assistant',meta.response.reply,timing);
  const responseNode=$('conversation').lastElementChild;
  responseNode.dataset.responseId=meta.audio_id;
  const review = state.review.reply(meta);
  const endedAt=state.speechEndedAt;
  requestAnimationFrame(() => {
    if(state.response?.response_id!==meta.audio_id || state.ending || !state.call || !presented(responseNode)) return;
    if(endedAt!==null) review.timings.end_of_speech_to_text_display_seconds=(performance.now()-endedAt)/1000;
    try { send({type:'reply_displayed',audio_id:meta.audio_id,session_id:meta.response.session_id}); }
    catch(error) { notice(error.message,'error'); }
  });
  replyNotice(meta.response);
  if (state.uploadAckSeconds !== null) review.timings.release_to_server_ack_seconds = state.uploadAckSeconds;
  if (textOnly) {
    if (timingNode) timingNode.textContent = 'Assistant speech disabled · text reply';
    if (['SUMMARY_PLAYING','CORRECTED_SUMMARY'].includes(meta.response.code) && state.bootstrap?.order_review_mode === 'display_or_audio') {
      requestAnimationFrame(() => {
        if (state.response?.summary?.utterance_id !== meta.response.summary?.utterance_id || !presented(responseNode)) return;
        try { send({type:'review_displayed',audio_id:meta.audio_id,session_id:meta.response.session_id,summary:meta.response.summary}); }
        catch (error) { notice(error.message,'error'); }
      });
    }
    state.speechEndedAt = null;
    activity('Your turn',true); controls(); return;
  }
  const url = streamed ? meta.url : URL.createObjectURL(new Blob([bytes],{type:'audio/wav'})), element = $('reply-audio');
  element.src = url; element.muted = false; element.volume = 1; element.playbackRate = 1;
  const current = {element,url,meta,review,blobUrl:!streamed,streamComplete:!streamed,blocked:false,acknowledged:false}; state.audio = state.lastAudio = current;
  const readback = ['SUMMARY_PLAYING','CORRECTED_SUMMARY'].includes(meta.response.code);
  if (readback && state.bootstrap?.order_review_mode === 'display_or_audio') {
    requestAnimationFrame(() => {
      if (state.response?.summary?.utterance_id !== meta.response.summary?.utterance_id || !presented(responseNode)) return;
      try { send({type:'review_displayed',audio_id:meta.audio_id,session_id:meta.response.session_id,summary:meta.response.summary}); }
      catch (error) { notice(error.message,'error'); }
    });
  }
  $('voice-output').hidden = false;
  element.onplay = () => {
    if (state.lastAudio !== current) return;
    state.audio = current; activity('Assistant speaking',true); controls();
  };
  element.onplaying = () => {
    if (state.lastAudio !== current || element.muted || element.volume === 0) return;
    if (streamed && timingNode && state.speechEndedAt === null) timingNode.textContent = `Streamed voice · ${processing}`;
    if (!current.firstPlayed && state.speechEndedAt !== null) {
      const elapsed = (performance.now() - state.speechEndedAt) / 1000;
      review.timings.first_audio_seconds = Number(elapsed.toFixed(3));
      if (timingNode) timingNode.textContent = `${elapsed.toFixed(1)} s to first audio · ${processing}`;
      state.speechEndedAt = null;
    }
    if (!current.firstPlayed) current.playingAt = performance.now();
    current.firstPlayed = true;
  };
  const invalidateSkippedSummary = () => {
    if (state.lastAudio !== current || current.acknowledged || !readback) return;
    requestStop().then(() => notice(current.review.displayed_review_acknowledged ? 'Audio stopped. The full displayed order review remains available for your approval or correction.' : 'The order readback was skipped, sped up or muted. Request a fresh complete readback before confirming.','pending')).catch(error => notice(error.message,'error'));
  };
  element.onseeking = () => { if (current.firstPlayed || element.currentTime > .05) invalidateSkippedSummary(); };
  element.onratechange = () => { if (element.playbackRate !== 1) invalidateSkippedSummary(); };
  element.onvolumechange = () => { if (element.muted || element.volume === 0) invalidateSkippedSummary(); };
  element.onended = () => {
    if (state.audio !== current || !element.ended || !current.streamComplete) return;
    if (Number.isFinite(element.duration) ? element.currentTime < element.duration - .05 : !streamed) return;
    if (readback && !current.acknowledged && (element.muted || element.volume === 0 || element.playbackRate !== 1)) { invalidateSkippedSummary(); return; }
    if (readback && !current.acknowledged && !current.firstPlayed) return;
    state.audio = null;
    if (!review.playback_completed && current.playingAt) review.timings.playback_seconds = Number(((performance.now()-current.playingAt)/1000).toFixed(3));
    review.playback_completed = true;
    try {
      if (!current.acknowledged) {
        current.acknowledged = true;
        send({type:'playback_finished',audio_id:meta.audio_id,session_id:meta.response.session_id,
          summary:readback ? meta.response.summary : null});
      }
      activity(meta.response.state === 'CLOSED' && !meta.response.conversation_open ? 'Call complete' : 'Your turn',true);
      controls();
    } catch (error) { notice(error.message,'error'); }
  };
  element.onerror = () => { notice('Playback failed. Please request a fresh readback.','error'); requestStop().catch(() => {}); };
  notice(readback ? state.bootstrap?.order_review_mode === 'display_or_audio' ? 'Review all displayed order details. You may interrupt the voice to approve this review or make a correction.' : 'Listen to the full order. To change it, stop playback and speak your correction.' : 'Hold the microphone button to respond. Release when you have finished.');
  playCurrent(); controls();
}
function resolveStops(error) { for (const item of stopWaiters.splice(0)) { clearTimeout(item.timer); error ? item.reject(error) : item.resolve(); } }
function requestStop(preserveHold = false) {
  if (state.startingAccount) { endCall(); return Promise.resolve(); }
  silence(); state.pending = null; state.captureGeneration++; state.wantRecord = false;
  finishRecording(true).catch(() => {});
  state.wantRecord = preserveHold;
  state.awaitingStop = true;
  notice('Playback stopped. Finishing any current processing before the next recording…','pending');
  activity('Stopping'); controls();
  const result = new Promise((resolve,reject) => {
    const item = {resolve,reject}; item.timer = setTimeout(() => { stopWaiters = stopWaiters.filter(other => other !== item); reject(new Error('Processing has not stopped yet. End the call and retry.')); },120000);
    stopWaiters.push(item);
  });
  try { send({type:'stop',reason:preserveHold ? 'barge_in' : 'stop'}); } catch (error) { resolveStops(error); }
  return result;
}
async function beginRecording() {
  if ($('record').disabled || state.wantRecord || state.opening || state.busy || state.awaitingStop || state.ending) return;
  state.wantRecord = true;
  try {
    if (state.audio) {
      const stopped = requestStop(true);
      await stopped;
      if (!state.wantRecord) return;
    }
    if (!state.call || state.ending) return;
    silence(); // A completed reply can be replayed until the next microphone turn.
    const generation = ++state.captureGeneration;
    const recorder = new Recorder(() => { notice('Microphone disconnected; this recording was discarded.','error'); finishRecording(true).catch(() => {}); });
    state.recorder = recorder; state.opening = true; controls(); activity('Opening microphone');
    await recorder.open();
    if (!state.wantRecord || generation !== state.captureGeneration || !state.call) { recorder.close(); if (state.recorder === recorder) state.recorder = null; return; }
    state.recording = true;
    recordingTimer = setTimeout(() => {
      finishRecording(true).then(() => {activity('Your turn',true); notice('Recording reached its length limit and was discarded. Please repeat a shorter complete request.','error');}).catch(error => notice(error.message,'error'));
    },28000);
    notice('Listening… release the microphone button to send. Maximum 28 seconds.'); activity('Recording',true);
  } catch (error) {
    state.recorder?.close(); state.recorder = null; state.wantRecord = false;
    notice(error.name === 'NotAllowedError' ? 'Microphone permission was denied. Allow access for localhost, then try again.' : `Microphone unavailable: ${error.message}`,'error');
  } finally { state.opening = false; controls(); }
}
async function finishRecording(discard = false) {
  state.wantRecord = false; clearTimeout(recordingTimer);
  if (!state.recording) { controls(); return; }
  state.recording = false;
  state.speechEndedAt = discard ? null : performance.now();
  state.uploadAckSeconds = null;
  const recorder = state.recorder, generation = state.captureGeneration; state.recorder = null;
  try {
    const bytes = await recorder.finish(discard);
    if (!bytes || generation !== state.captureGeneration || !state.call || state.ending || state.awaitingStop) return;
    state.busy = true;
    send({type:'audio',input_id:crypto.randomUUID(),sample_rate:16000,nbytes:bytes.byteLength});
    state.socket.send(bytes);
    activity('Understanding your request',true); notice('The assistant is processing your request. Stop remains available.');
  } finally { controls(); }
}
function endCall(action = 'end') {
  if(handsFree?.active) { handsFree.end(action); return; }
  state.wantRecord = false; state.captureGeneration++; silence(); state.pending = null; state.speechEndedAt = null;
  finishRecording(true).catch(() => {}); state.ending = true;
  activity('Ending call'); notice('Ending the call and saving its final outcome…'); controls();
  if (state.startingAccount) return;
  try { send({type:action}); } catch (error) { state.socket?.close(); notice(error.message,'error'); }
}
async function startCall() {
  state.review.begin($('language').value);
  operations.begin();
  document.body.classList.remove('review-expanded');
  state.call = true; state.busy = true; state.ending = state.awaitingStop = false;
  state.speechEndedAt = null; state.uploadAckSeconds = null;
  state.response = null; state.minEpoch = 0;
  $('conversation').replaceChildren(); $('outcome-card').hidden = true;
  $('suggestions-card').hidden = true; $('suggestions').replaceChildren();
  $('memory-card').hidden = true; $('memory-facts').replaceChildren();
  $('inquiry-card').hidden = true; $('inquiry-facts').replaceChildren();
  $('draft-lines').replaceChildren(); $('draft-empty').hidden = false; $('draft-total').hidden = true;
  $('draft-badge').textContent = 'No items yet'; $('draft-note').textContent = 'A draft does not reserve stock. Confirmation follows a complete readback.';
  for (const node of document.querySelectorAll('.step')) node.classList.remove('active');
  let startMessage;
  if (inboundMode()) {
    state.startingAccount = true; state.socket = null; controls(); activity('Selecting simulated account');
    try {
      const result = await fetch('/api/inbound/account',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({account_id:$('contact').value})});
      if (!result.ok) throw new Error('Could not select this simulated account. Refresh and try again.');
      const account = await result.json();
      startMessage = {type:'start_inbound',account_token:account.account_token,language:$('language').value || null};
    } catch (error) {
      state.call = state.busy = state.ending = false; notice(error.message,'error'); activity('Needs attention'); return;
    } finally { state.startingAccount = false; controls(); }
    if (state.ending) { state.call = state.busy = state.ending = false; activity('Call cancelled'); notice('Assistance call cancelled before it started.'); controls(); return; }
  } else startMessage = {type:'start',contact_id:$('contact').value,language:$('language').value || null,
    callback_id:state.bootstrap.contacts.find(item => item.contact_id === $('contact').value)?.callback_id ?? null};
  if($('voice-mode').value==='hands-free') {
    await handsFree.start(startMessage,state.bootstrap.duplex); state.socket=handsFree.socket; return;
  }
  const socket = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws`);
  state.socket = socket; socket.binaryType = 'arraybuffer';
  socket.onopen = () => { send(state.ending ? {type:'end'} : startMessage); startMessage = null; };
  socket.onmessage = ({data}) => {
    if (state.socket !== socket) return;
    if (typeof data !== 'string') { const meta = state.pending; state.pending = null; if (meta) receiveAudio(meta,data); return; }
    const event = JSON.parse(data);
    if(['stopped','snapshot','turn_cancelled','ended','error','review_accepted'].includes(event.type)) operations.signal(event);
    if (event.type === 'audio_reply') {
      state.pending = event;
      if (event.response.code === 'VERIFY_IDENTITY') loadSchedule().catch(() => {});
    }
    if (event.type === 'audio_stream' || event.type === 'text_reply') {
      receiveAudio(event);
      if (event.response.code === 'VERIFY_IDENTITY') loadSchedule().catch(() => {});
    }
    if (event.type === 'audio_stream_complete') {
      state.review.usage(event.speech_usage);
      const current = state.lastAudio;
      if (current && current.meta.audio_id === event.audio_id && current.meta.epoch === event.epoch) {
        current.streamComplete = true;
        Object.assign(current.review.timings,event.timings || {});
        if (current.element.ended) current.element.onended?.();
      }
    }
    if (event.type === 'processing') {
      if (state.awaitingStop || state.ending || (event.epoch != null && event.epoch < state.minEpoch)) return;
      if (event.phase === 'listening' && state.speechEndedAt !== null) state.uploadAckSeconds = Number(((performance.now()-state.speechEndedAt)/1000).toFixed(3));
      state.busy = true;
      const phase = {starting:'Preparing assistant',listening:'Transcribing your speech',thinking:'Generating reply',verifying:'Checking the reply'}[event.phase] || 'Understanding your request';
      activity(phase,true); notice(`${phase}… Stop remains available.`,'pending');
    }
    if (event.type === 'ready' && !state.awaitingStop && !state.ending) state.busy = false;
    if (event.type === 'stopping') { state.awaitingStop = true; state.minEpoch = event.epoch; }
    if (event.type === 'stopped') {
      state.review.usage(event.speech_usage);
      state.minEpoch = event.epoch; state.awaitingStop = state.busy = false;
      if (event.response) showResponse(event.response);
      const committed = event.response?.outcome?.kind === 'order';
      notice(committed ? 'Playback stopped. Your confirmed order remains captured; you can ask follow-up questions.' : event.response?.state === 'AWAITING_CONFIRMATION' && state.bootstrap?.order_review_mode === 'display_or_audio' ? 'Audio stopped. Approve the displayed order review or speak a correction.' : 'Stopped. If a readback was interrupted, request a fresh complete summary.');
      activity(event.response?.state === 'CLOSED' && !event.response?.conversation_open ? 'Call complete' : 'Your turn',true); resolveStops();
    }
    if (event.type === 'snapshot') showResponse(event.response);
    if (event.type === 'turn_cancelled') state.review.reply(event);
    if (event.type === 'review_accepted' && event.accepted) {
      if (state.lastAudio?.meta.audio_id === event.audio_id) state.lastAudio.review.displayed_review_acknowledged = true;
      if (!state.lastAudio) {
        const latest = state.review.entries[state.review.entries.length - 1];
        if (latest?.kind === 'reply' && ['SUMMARY_PLAYING','CORRECTED_SUMMARY'].includes(latest.code)) latest.displayed_review_acknowledged = true;
      }
      if (state.response) showResponse({...state.response,state:event.state});
      notice('The full current order review is displayed. You may approve it by voice or speak a correction.');
    }
    if (event.type === 'playback_accepted' && event.accepted) {
      if (state.lastAudio?.meta.audio_id === event.audio_id) state.lastAudio.review.playback_acknowledged = true;
      if (state.response) showResponse({...state.response,state:event.state});
      if (event.state === 'AWAITING_CONFIRMATION') notice('Full readback complete. Explicitly confirm, or speak a correction.');
    }
    if (event.type === 'error') { state.review.error(event); notice(event.message,'error'); if (event.code !== 'TURN_BUSY') state.busy = false; activity('Needs attention'); }
    if (event.type === 'ended') {
      state.review.usage(event.speech_usage);
      state.review.end(event.response);
      if (event.response) showResponse(event.response);
      state.call = state.ending = state.busy = state.awaitingStop = false;
      resolveStops(new Error('Call ended.')); activity('Call ended'); notice('Call ended. Choose a retailer to begin another conversation.');
      state.bootstrap = null; socket.close(); loadBootstrap().catch(() => {});
    }
    controls();
  };
  socket.onclose = () => {
    if (state.socket !== socket) return;
    const unexpected = state.call;
    operations.signal();
    state.captureGeneration++; state.wantRecord = false; silence(); finishRecording(true).catch(() => {});
    state.call = state.busy = state.ending = state.awaitingStop = false;
    resolveStops(new Error('Call disconnected.'));
    if (unexpected) { state.bootstrap = null; loadBootstrap().catch(() => {}); notice('Connection ended. Start a new call; an interrupted summary cannot authorize an order.','error'); activity('Disconnected'); }
    controls();
  };
  socket.onerror = () => notice('Could not connect to the local call server. Check that it is running.','error');
  notice('Preparing the voice assistant.'); activity('Starting call',true); controls();
}
function retailerChanged() {
  const retailer = contacts().find(item => contactKey(item) === $('contact').value);
  if (!retailer) return;
  $('retailer-name').textContent = retailer.name;
  $('avatar').textContent = retailer.name.split(' ').slice(0,2).map(word => word[0]).join('');
  $('retailer-detail').textContent = inboundMode() ? `${retailer.distributor_id} · Preferred ${retailer.language} · Simulated account${retailer.do_not_call ? ' · Outbound opt-out remains active' : ''}` : `${retailer.distributor_id} · Preferred ${retailer.language} · ${retailer.calling_window} IST`;
  $('language-badge').textContent = $('language').value || retailer.language;
  operations?.context();
  controls();
}
function populateContacts(selected = '') {
  $('contact').replaceChildren();
  for (const retailer of contacts()) {
    const option = document.createElement('option'); option.value = contactKey(retailer);
    option.textContent = `${retailer.name}${!inboundMode() && !retailer.eligible ? ' · unavailable' : ''}`;
    option.disabled = !inboundMode() && !retailer.eligible; $('contact').append(option);
  }
  $('contact').value = contacts().some(item => contactKey(item) === selected && (inboundMode() || item.eligible)) ? selected : inboundMode() ? contacts()[0]?.account_id || '' : state.bootstrap.default_contact;
  document.querySelector('label[for="contact"]').textContent = inboundMode() ? 'Simulated retailer account' : 'Demo retailer';
  $('call-title').textContent = inboundMode() ? 'Retailer-initiated assistance' : 'Outbound conversation';
  document.querySelector('h1').textContent = inboundMode() ? 'Retailer assistance.' : 'The live retail desk.';
  document.querySelector('.intro').textContent = inboundMode() ? 'Check prices, distributor availability and your own purchase records.' : 'A voice conversation. An accountable order.';
  $('mode-note').textContent = inboundMode() ? 'Local simulated account selection. Confirm identity before checking your records. Read only; outbound opt-outs stay active.' : 'Choose a demo retailer for an outbound conversation.';
  document.querySelector('.draft-card').hidden = inboundMode();
  $('schedule-title').closest('section').hidden = inboundMode();
  document.querySelector('#step-draft b').textContent = inboundMode() ? 'Query' : 'Draft';
  document.querySelector('#step-confirm b').textContent = inboundMode() ? 'Answer' : 'Confirm';
  retailerChanged(); controls();
}
async function loadBootstrap() {
  const response = await fetch('/api/bootstrap'); if (!response.ok) throw new Error('Local desk is unavailable.');
  state.bootstrap = await response.json();
  $('voice-mode').querySelector('[value="hands-free"]').disabled=!state.bootstrap.duplex?.enabled;
  if(!state.call) {
    let preferred=$('voice-mode').value;
    if(!state.bootstrapLoaded) {
      try { preferred=localStorage.getItem('marico.voice-mode.v1'); } catch { preferred=null; }
      if(!['hands-free','push-to-talk'].includes(preferred))
        preferred=state.bootstrap.duplex?.enabled?'hands-free':'push-to-talk';
    }
    $('voice-mode').value=preferred==='hands-free' && state.bootstrap.duplex?.enabled?'hands-free':'push-to-talk';
  }
  const selectedLanguage=$('language').value;
  $('language').replaceChildren();
  const automatic=document.createElement('option'); automatic.value=''; automatic.textContent='Automatic · retailer preference';
  $('language').append(automatic);
  for (const item of state.bootstrap.languages.filter(item=>item.microphone_available)) {
    const option=document.createElement('option'); option.value=item.language;
    option.textContent=`${item.native_name} · test override`; $('language').append(option);
  }
  if (state.bootstrapLoaded) $('language').value=selectedLanguage;
  else $('language').value='';
  state.bootstrapLoaded=true;
  const modelNames = {'google/gemini-3.8-flash':'Gemini 3.8 Flash','openai/gpt-6-luna':'GPT-6 Luna','openai/gpt-oss-120b':'GPT OSS 120B'};
  const provider = state.bootstrap.interpreter === 'airouter_agent' ? `AIRouter · ${modelNames[state.bootstrap.llm_model] || state.bootstrap.llm_model}` : {gemini_agent:'Gemini',groq_agent:'Groq'}[state.bootstrap.interpreter];
  const cloudSpeech = state.bootstrap.speech?.stt === 'sarvam' || state.bootstrap.speech?.tts === 'sarvam';
  const cloud = Boolean(provider) || cloudSpeech;
  $('inference-provider').textContent = cloud ? `${provider || 'Local AI'} + ${cloudSpeech ? 'Sarvam speech' : 'local speech'}` : 'On this laptop';
  $('api-meter').textContent = cloud ? 'API usage metered' : '₹0 APIs';
  const selected = $('contact').value;
  document.querySelector('#call-mode option[value="inbound_assistance"]').disabled = !state.bootstrap.inbound?.enabled;
  populateContacts(selected);
  const date = new Date(state.bootstrap.simulation_time);
  $('clock').textContent = `${date.toLocaleDateString('en-GB',{day:'2-digit',month:'short',year:'numeric',timeZone:'Asia/Kolkata'})} · ${date.toLocaleTimeString('en-GB',{hour:'2-digit',minute:'2-digit',timeZone:'Asia/Kolkata'})}`;
  const covered = state.bootstrap.languages.filter(item => state.bootstrap.verified_languages.includes(item.language)).reduce((n,item) => n + item.retailers,0);
  $('coverage').textContent = `${covered} / ${state.bootstrap.coverage.total} human verified · ${state.bootstrap.coverage.microphone_candidates} microphone candidates`;
  $('languages').replaceChildren();
  for (const language of state.bootstrap.languages) {
    const row = document.createElement('div'); row.className = 'language-row';
    paragraph(row,`${language.language}${language.retailers ? ` · ${language.retailers} retailers` : ''}`,'div');
    paragraph(row,language.human_verified ? 'Human verified' : language.status==='candidate' ? `Text + microphone candidate · ${language.spoken_available ? 'voice output enabled' : 'voice output off'} · review pending` : 'Unavailable · alternative requires agreement','span'); $('languages').append(row);
  }
  $('connection-label').textContent = 'Local desk connected'; $('connection-dot').classList.remove('muted');
  operations.bootstrap(state.bootstrap);
  await loadSchedule();
  if (!state.call && state.bootstrap.database_mode === 'disposable') notice('Temporary demo: orders last until this server stops. Microphone access starts only when you record.');
  retailerChanged(); controls();
}
async function loadSchedule() {
  const response = await fetch('/api/schedule'); if (!response.ok) throw new Error('Contact queue is unavailable.');
  const data = await response.json(); $('schedule-rows').replaceChildren();
  $('schedule-status').textContent = data.enabled ? `${data.verified_eligible} / ${data.verified_total} eligible for verified preferred-language outreach. Manual candidate calls follow the same contact limits.` : 'Isolated diagnostic session; contact limits are not enabled.';
  operations.queue(data);
}

handsFree=new HandsFreeCall({review:()=>state.review,bubble,notice,
  response:showResponse,replyNotice,
  signal:event=>operations.signal(event),
  finished:()=>{state.call=false; state.busy=false; state.ending=false; controls(); loadBootstrap().catch(()=>{});}});
operations=new Operations({review:()=>state.review,recording:()=>state.recording,open:page=>navigation.open(page),refreshQueue:loadSchedule});
$('voice-mode').addEventListener('change',()=>{
  try { localStorage.setItem('marico.voice-mode.v1',$('voice-mode').value); } catch {}
});
$('mute').addEventListener('click',()=>handsFree.mute());
$('retry-mic').addEventListener('click',()=>handsFree.retry());
$('start').addEventListener('click',startCall);
$('end').addEventListener('click',() => endCall());
$('opt-out').addEventListener('click',() => endCall('opt_out'));
$('stop').addEventListener('click',() => handsFree.active?handsFree.interrupt():requestStop().catch(error => notice(error.message,'error')));
$('play').addEventListener('click',()=>handsFree.active?handsFree.play():playCurrent());
$('download-review').addEventListener('click',() => {
  const url = URL.createObjectURL(new Blob([JSON.stringify(state.review.export(),null,2)],{type:'application/json'}));
  const link = document.createElement('a'); link.href = url; link.download = 'marico-call-review.json'; link.click();
  setTimeout(() => URL.revokeObjectURL(url),1000);
});
$('contact').addEventListener('change',retailerChanged);
$('language').addEventListener('change',retailerChanged);
$('call-mode').addEventListener('change',() => { $('inquiry-card').hidden = true; $('memory-card').hidden = true; $('suggestions-card').hidden = true; populateContacts(); });
$('record').addEventListener('pointerdown',event => { if (event.button !== 0) return; event.preventDefault(); $('record').setPointerCapture(event.pointerId); beginRecording(); });
$('record').addEventListener('pointerup',() => finishRecording().catch(error => notice(error.message,'error')));
$('record').addEventListener('pointercancel',() => finishRecording(true).catch(() => {}));
$('record').addEventListener('keydown',event => { if ([' ','Enter'].includes(event.key)) { event.preventDefault(); if (!event.repeat) beginRecording(); } });
$('record').addEventListener('keyup',event => { if ([' ','Enter'].includes(event.key)) { event.preventDefault(); finishRecording().catch(error => notice(error.message,'error')); } });
window.addEventListener('keydown',event => { if (event.key === 'Escape' && state.call && !state.ending) { if(handsFree.active) handsFree.interrupt(); else requestStop().catch(error => notice(error.message,'error')); } });
window.addEventListener('pointerup',() => { if (state.wantRecord) finishRecording().catch(error => notice(error.message,'error')); });
window.addEventListener('keyup',event => { if (state.wantRecord && [' ','Enter'].includes(event.key)) finishRecording().catch(error => notice(error.message,'error')); });
window.addEventListener('blur',() => { if (state.wantRecord || state.recording || state.opening) finishRecording(true).catch(() => {}); });
document.addEventListener('visibilitychange',() => { if (document.hidden && state.call && !state.ending) { if(handsFree.active && !handsFree.muted) handsFree.mute(); else if(!handsFree.active) requestStop().catch(() => {}); } });
window.addEventListener('beforeunload',() => { handsFree.recorder?.close(); state.recorder?.close(); silence(); state.socket?.close(); });
loadBootstrap().catch(error => { notice(error.message,'error'); $('connection-label').textContent = 'Local desk unavailable'; });
