// Operator-initiated local review. Never copy session capabilities or raw audio.
export class CallReview {
  constructor() { this.begin(null); }
  begin(language) {
    this.language = language; this.startedAt = new Date().toISOString();
    this.entries = []; this.speechUsage = {}; this.truncated = false;
    this.duplexEvents=[]; this.duplexEventsTruncated=false;
  }
  append(entry) {
    this.entries.push(entry);
    if (this.entries.length > 60) { this.entries.shift(); this.truncated = true; }
    return entry;
  }
  usage(values) { if (values) this.speechUsage = {...values}; }
  event(type,values) {
    this.duplexEvents.push({type,at:new Date().toISOString(),...values});
    if(this.duplexEvents.length>500) { this.duplexEvents.shift(); this.duplexEventsTruncated=true; }
  }
  reply(meta) {
    this.usage(meta.speech_usage);
    const response = meta.response, dialogue = response.dialogue || {};
    if (!this.language) this.language=response.initial_language || response.language;
    return this.append({kind:'reply', at:new Date().toISOString(), retailer:meta.transcript?.text || null,
      transcription_uncertain:meta.transcript?.critical_uncertain ?? null,
      transcription_language_code:meta.transcript?.language ?? null,
      assistant:response.reply,language:response.language,state:response.state,code:response.code,
      preferred_language:response.preferred_language,initial_language:response.initial_language,
      active_language:response.active_language,detected_language:response.detected_language,
      language_probability:response.language_probability,language_switches:response.language_switches,
      language_decision:dialogue.language_decision || null,
      response_id:response.response_id || null,generation:response.generation ?? null,
      generated_responses:dialogue.generated_responses || [],
      mutation_receipts:response.mutation_receipts || [],unresolved_operations:response.unresolved_operations || [],
      request_budget:response.request_budget || null,non_terminal_events:response.events || [],
      termination_reason:response.termination_reason || null,failure_category:response.failure_category || null,
      provider:dialogue.provider || null, fallback:dialogue.wording === 'backend_fallback',
      final_response_generated_by_llm:dialogue.final_response_generated_by_llm ?? false,
      llm_called:dialogue.model_called ?? false,
      backend_reason:dialogue.backend_reason || (!dialogue.model_called ? meta.transcript ? 'no_model_interpretation' : 'initial_greeting' : null),
      response_only_pass:dialogue.response_only_pass || false,
      claim_annotations:dialogue.claim_annotations || null,
      verification_mode:dialogue.verification_mode || null,
      verification_triggered_by_context:dialogue.verification_triggered_by_context || false,
      authoritative_acknowledgement:dialogue.authoritative_acknowledgement || false,
      repair_extra_requests:dialogue.repair_extra_requests || 0,
      verification:dialogue.verification || [],
      unannotated_claims_independently_checked:dialogue.unannotated_claims_independently_checked ?? false,
      rejected_replies:dialogue.rejected_replies || [],
      repair_attempted:dialogue.repair_attempted || false,
      repair_outcome:dialogue.repair_outcome || null,
      tts_disabled:response.tts_disabled || false,
      spoken_reply:response.tts_disabled ? null : response.spoken_reply ?? response.reply,
      displayed_spoken_discrepancy:!response.tts_disabled && (response.spoken_reply ?? response.reply) !== response.reply,
      unnecessary_clarification:null,
      error:dialogue.error || dialogue.response_error || dialogue.fallback_reason || null,
      provider_details:dialogue.provider_details || response.provider_status || null,
      tools:(dialogue.tools || []).map(item => ({tool:item.tool,code:item.code,
        field:item.field || null,repairable:item.repairable ?? null,
        replayed_without_execution:item.replayed_without_execution || false})),
      requests:(dialogue.requests || dialogue.cloud_requests || []).map(item => ({...item,tokens:item.tokens || {},reported_cost_usd:item.reported_cost_usd ?? null})),
      timings:{...(response.timings || {}),...(meta.timings || {})}, playback_completed:false, playback_acknowledged:false, interrupted:false});
  }
  error(event) {
    this.usage(event.speech_usage);
    this.append({kind:'error',at:new Date().toISOString(),code:event.code,message:event.message});
  }
  end(response) {
    if (!response) return;
    this.append({kind:'call_end',at:new Date().toISOString(),code:response.code,state:response.state,
      termination_reason:response.termination_reason,non_terminal_events:response.events || [],
      order_reference:response.outcome?.receipt?.order_id || null});
  }
  export() {
    const replies = this.entries.filter(item => item.kind === 'reply');
    const retailerTurns = replies.filter(item => item.retailer !== null);
    const samples = replies.map(item => item.timings.first_audio_seconds).filter(Number.isFinite).sort((a,b) => a-b);
    const percentile = value => samples.length ? samples[Math.max(0,Math.ceil(samples.length*value)-1)] : null;
    const tokens = {input:0,output:0};
    let meteredRequests=0,inputReports=0,outputReports=0;
    const costs = [];
    let unpricedRequests = 0;
    for (const reply of replies) for (const request of reply.requests) {
      if(request.status==='locally_blocked') continue;
      meteredRequests++;
      const input=request.tokens.prompt_tokens ?? request.tokens.promptTokenCount;
      const output=request.tokens.completion_tokens ?? (Number.isFinite(request.tokens.candidatesTokenCount) || Number.isFinite(request.tokens.thoughtsTokenCount) ? (request.tokens.candidatesTokenCount || 0)+(request.tokens.thoughtsTokenCount || 0) : null);
      if(Number.isFinite(input)) { tokens.input+=input; inputReports++; }
      if(Number.isFinite(output)) { tokens.output+=output; outputReports++; }
      if (Number.isFinite(request.reported_cost_usd)) costs.push(request.reported_cost_usd);
      else unpricedRequests++;
    }
    return {version:1,started_at:this.startedAt,exported_at:new Date().toISOString(),language:this.language,
      response_generation:{llm:retailerTurns.filter(item => item.final_response_generated_by_llm).length,
        backend:retailerTurns.filter(item => !item.final_response_generated_by_llm).length,
        turns_bypassed_llm:retailerTurns.filter(item => !item.llm_called).length},
      human_voice_validated:false,history_truncated:this.truncated,
      latency_metric:'microphone release to first browser playing event; not hardware audibility',
      first_audio:{samples:samples.length,p50_seconds:percentile(.5),p95_seconds:percentile(.95)},
      reported_llm_tokens:{input:inputReports || !meteredRequests ? tokens.input : null,output:outputReports || !meteredRequests ? tokens.output : null},
      token_reporting:{requests:meteredRequests,with_input_tokens:inputReports,with_output_tokens:outputReports},submitted_speech_usage:this.speechUsage,
      reported_llm_cost_usd:costs.length ? Number(costs.reduce((a,b) => a+b,0).toFixed(8)) : null,
      requests_without_reported_cost:unpricedRequests,
      metering_note:'Submitted/reported units, not an invoice. Interrupted requests may still incur charges. Truncated history excludes earlier LLM totals.',
      duplex_event_history_truncated:this.duplexEventsTruncated,duplex_events:this.duplexEvents,entries:this.entries};
  }
}
