import {$,el,table,detail,money} from './dom.js';

export function runtime(data){
  $('database-label').textContent=`SQLite / ${data.database_mode==='disposable'?'temporary · lasts until server stops':'persistent database'}`;
  $('speech-mode-note').textContent=data.speech.tts==='disabled'?'TTS OFF · transcript replies':'TTS / '+data.speech.tts;
  $('architecture-stt').textContent=`${data.speech.stt} / speech to text`;
  $('architecture-llm').textContent=`${data.interpreter} / ${data.llm_model||'configured local model'}`;
  $('architecture-output').textContent=data.speech.tts==='disabled'?'Transcript / assistant speech disabled':`${data.speech.tts} / speech + transcript`;
  $('runtime-detail').textContent=`Transport: push-to-talk${data.duplex.enabled?' + experimental full duplex':''}. Providers are configured, not probed. Human voice acceptance: pending.`;
}
export function observed(data){
  const stats=[['SIMULATED CALLS',data.simulated_calls],['CONFIRMED ORDERS',data.confirmed_orders],['CAPTURED VALUE',money(data.captured_value_paise)],['AVG. ORDER VALUE',money(data.average_order_paise)],['TICKETS / CALLBACKS',`${data.tickets} / ${data.callbacks}`]];
  $('impact-stats').replaceChildren(...stats.map(([label,value])=>{const node=el('div','','stat');node.append(el('strong',String(value)),el('span',label));return node;}));
}
export function business(data){
  const p=data.contact_policy;
  const rules=[
    ['When to call',`Due consented callbacks first; then purchase cadence urgency. DNC, calling window and language readiness are admission gates. Unsolicited interval ${p.unsolicited_interval_hours}h, maximum ${p.max_attempts_seven_days} attempts / 7 days; refusal cooldown ${p.refusal_cooldown_days} days. Callbacks can override attempt limits, never DNC.`],
    ['What to recommend',`Retailer's own purchase history and preferences, filtered by mapped distributor stock. Pitch limit ${p.pitch_limit}; current stated need takes precedence. Recommendations are estimates, not observed shop stock or a trained demand forecast.`],
    ['How much to recommend','Rounded mean of last and previous purchased quantities, constrained by MOQ and distributor availability. Purchase cadence is an urgency proxy, not a SKU quantity multiplier. Never guess boxes-to-pieces conversions.'],
    ['When to cross-sell',`One relevant, in-stock offer after primary needs. Supplied retailer hint first, then supported history/preferences or privacy-safe aggregates. Rejected SKU suppressed for ${p.rejection_cooldown_days} days. Refusal is respected.`],
    ['When to escalate','Complaints, human requests, unsupported commitments, unavailable languages without an agreed alternative or repeated critical-field ambiguity. The backend creates a simulated ticket, not a representative transfer, discount approval or delivery guarantee.']
  ];
  $('business-rules').replaceChildren(...rules.map(([name,text])=>detail(name,text)));
  const e=data.economics,a=e.assumptions;
  $('commercial-impact').replaceChildren(table(['Illustrative / INR','AI route','Human route'],[['Total / '+a.attempts+' attempts',money(e.ai.total_inr*100),money(e.human.total_inr*100)],['Cost / assumed order',money(e.ai.cost_per_confirmed_order_inr*100),money(e.human.cost_per_confirmed_order_inr*100)]]),detail('Assumptions and exclusions',`${a.attempts} attempts; ${a.answer_rate*100}% answered; ${a.conversion_among_answered*100}% conversion among answered; ${a.connected_minutes} connected minutes. Hypothetical per-minute INR: carrier ${a.carrier_per_minute}, STT ${a.stt_per_connected_minute}, LLM ${a.llm_per_connected_minute}, TTS ${a.tts_per_connected_minute}, infrastructure ${a.infra_per_connected_minute}, human ${a.human_cost_per_minute}. Excludes hardware, electricity, development, shared overhead and measured business uplift.`));
  const c=data.capacity;
  $('capacity-stats').replaceChildren(...[['Average call starts / second',c.average_starts_per_second.toFixed(2)],['Average concurrent calls',Math.round(c.average_concurrency).toLocaleString('en-IN')],['Peak concurrent calls',Math.round(c.peak_concurrency).toLocaleString('en-IN')]].map(([label,value])=>{const row=el('div','','capacity-row');row.append(el('span',label),el('b',value));return row;}));
}
