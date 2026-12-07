# Marico AI Retail Relationship Assistant — Product Delivery Plan (V5)

**Revised:** 7 December 2026, evening (IST)  
**Delivery:** 10 December 2026; confirm exact submission time before scheduling work.  
**Goal:** Deliver one reliable, persuasive working product, not a research comparison of three implementations.  
**Budget:** ₹0 mandatory API spend; no training or fine-tuning.  
**Target machine:** RTX 3060 laptop, assumed 6 GB VRAM from the previous plan (verify with `nvidia-smi`), 16 GB RAM. Development may also occur on macOS; only the target laptop establishes demo feasibility.

This supersedes V4 and incorporates the final workbook-based review. It retains the original 15-section organisation, local-first strategy, statistical intelligence, retailer privacy, cross-call memory and a small inbound assistant. The core outbound voice agent takes precedence over every extension. All planned features, thresholds and timings are targets, not implementation results. The workbook was independently re-profiled for this revision; the original challenge remains the requirements authority. Neither models nor application have been run on the target machine as part of this plan revision.

## 1. Objective and definition of success

Build an AI sales representative that initiates a simulated call, verifies the retailer, adapts language, understands stock requirements, recommends relevant available Marico products, answers catalogue and pricing queries, clarifies quantities, updates a draft cart, reads the complete order back and obtains explicit confirmation. It records a valid structured order or a genuine alternative outcome (callback, refusal, complaint, escalation, do-not-call or demand insight). The user can interrupt or correct the agent safely.

**Target differentiators, in order of delivery value:** (1) explainable proactive replenishment and privacy-safe cross-selling; (2) remembered preferences and commitments across two independent calls; (3) a small inbound assistant that answers useful queries (read-only first; confirmed stock update optional). These run on the same voice pipeline and existing business core. They are not prerequisites to shipping a correct outbound demo.

| Evaluation area (challenge) | Weight | Product implication |
|---|---:|---|
| Functionality | 25% | Correct end-to-end order and exceptions first |
| Conversation quality | 20% | Natural intelligible speech, clarification, response time |
| Business logic/personalisation | 20% | Grounded recommendations, timing, history and privacy |
| Architecture/integration | 15% | Typed tools, explicit state, structured order adapter |
| Exception handling | 10% | Safe corrections, complaints, callbacks, refusal |
| Commercial/scalability | 10% | Measured prototype KPIs, credible 5 lakh/day roadmap |

Deliver one runnable configuration, setup/reset instructions, scenario evidence, a short evaluator brief, architecture and cost/capacity roadmap. No actual telephony or distributor OMS connection is necessary; the challenge explicitly allows simulation. Demonstrate actual microphone-to-voice interaction, not a scripted recording or text chatbot. A text diagnostic is a fallback for debugging, not a substitute for voice.

## 2. Source files and verified dataset findings

Source files: `Marico_Candidate_Challenge (002)(3).docx` (challenge brief) and `Marico_Synthetic_Data.xlsx` (synthetic workbook). Preserve original files. Use CLI arguments for file locations; do not depend on the earlier broken relative paths.

| Sheet | Verified records (excluding header) | Use |
|---|---:|---|
| README | 9 entries | Data-use rules and discrepancies |
| Retailer_Master | 100; 10 distributors, 10 retailers each | Identity, outlet and distributor mapping |
| Product_Master | 20 SKUs; 5 brands | Catalogue, unit, price, MOQ |
| Purchase_History | 1,000; exactly 10 distinct SKUs per retailer | Purchase summaries and replenishment proxies |
| Distributor_Inventory | 200; all 10×20 combinations | Availability and stock reservation |
| Retailer_Preferences | 100 | Calling window, language, cadence, brand, DNC |
| Call_Scenarios | 19 (CS01–CS19) | Acceptance suite, mapped in §9 |

Re-profiled from actual workbook: no empty fields or duplicate tested keys in these six data sheets; retailer, SKU and distributor references consistent; 100 distinct synthetic contact IDs; all 20 MOQs equal 1. Inventory: 141 Available, 43 Low stock, 16 Out of stock (all 16 zero quantity). README incorrectly claims 100 inventory rows and 20 scenarios. Each history row has `Transaction_ID`, `Retailer_ID`, `SKU_ID`, `Order_Date`, `Last_Order_Quantity_Units`, `Previous_Order_Quantity_Units`, `Average_Monthly_Quantity_Units`, `Days_Since_Last_Order`. Despite its transaction ID, this is one summary per retailer–SKU, not a complete basket/time series. No observed stockouts at retailer, consumer sales series, true acceptance outcomes, margins or holding costs. Estimated monthly outlet sales and typical order value are synthetic estimates, not verified spend or budgets. Do not fabricate missing fields. `Purchase_Frequency_Days` is retailer-level cadence, not a SKU reorder interval; monthly quantity is a SKU-level summary. Do not multiply the two to estimate a typical SKU order. At the source date, last and previous order means are 9.654 and 10.049 units, but the old cadence-adjusted monthly proxy averaged 5.1892; the old median equalled the smaller historical quantity in 749/1,000 rows. Monthly quantity and mean(last, previous) correlate at 0.954; elapsed days and retailer cadence correlate at 0.033. These are synthetic descriptive findings, not predictive validation.

### 2.1 Clock, eligibility and units

- All 1,000 order dates plus stored elapsed days resolve to 20 November 2026; all 200 inventory snapshots dated the same day. Initialise demo clock to **2026-11-20 17:00 IST** (40 retailers have evening window). Recompute elapsed days from `Order_Date` using simulated date; after confirmed prototype orders use the latest captured order date when appropriate and distinguish it from historical data. All callbacks and memory expiry use the same simulation clock. Do not silently use real calendar time.
- Do-not-call: R001 (Sharma Traders), R025, R082. Do not use R001 for an outbound example despite the brief's illustrative Sharma dialogue. DNC blocks outbound scheduling, not a voluntary authenticated inbound query; never use inbound to evade consent.
- Calling windows: 10–12: 12; 12–14: 29; 15–17: 19; 17–19: 40. Interpret as half-open windows; callback and DNC rules still apply.
- Preferred languages: Hindi 30, Tamil 15, Gujarati/Marathi/Telugu 10 each, Kannada/Malayalam/Bengali/Odia/Assamese 5 each. English switching is a supplied scenario. Hindi–English first; Tamil is the next regional priority. Hindi covers 30/100 preferred-language profiles; Hindi + Tamil 45/100 if both are verified end-to-end. Hindi-only leaves 70 without verified preferred-language service. At 17:00, 39 window/DNC-eligible retailers include 8 Hindi and 9 Tamil (before other scheduling filters). English switching does not increase the verified preferred-language count. All ten workbook languages remain a requirement; report actual coverage and safe gaps.
- Use `Distributor_Billing_Price_INR` and sellable SKU units, never MRP for the order. Catalogue contains Saffola Gold P006 (1 L ₹168) and P007 (5 L ₹820), despite README simplification. For unspecified Saffola Gold litres, follow the README default: 10 litres → propose 10×P006 1 L (₹1,680), read back pack/price and confirm. If requested or 1 L stock is insufficient, offer explicitly confirmed 2×P007 5 L (₹1,640) or mixed 1×5 L + 5×1 L (₹1,660), subject to stock; never silently substitute. No carton conversion, discounts or delivery promises supplied. Never guess boxes-to-pieces.

### 2.2 Cross-retailer evidence limits

Outlet types: Kirana 27, General Store 26, Mini-mart 25, Provision Store 22. Segment counts: Medium 49, Low 23, High 16, Rural/Semi-urban 12. With exactly 10 retailers per distributor, excluding the target leaves 9 and fails a 10-peer minimum. Use broad fixed outlet cohorts or global fallback, not distributor-level recommendation statistics. Across all retailers, each SKU has 43–57 buyers; all 190 SKU pairs have 13–35 joint purchasers; global pair lift ranges roughly 0.60–1.29. This relatively uniform synthetic matrix cannot establish meaningful basket associations, causal uplift or real demand. Do not overfit pairwise affinities. All raw peer records remain backend-only. `Cross_Sell_Opportunity` has 77 actionable retailer-specific hints (23 trade-up, 22 Gold replenishment, 19 Livon/Set Wet, 13 Oats); 23 say no clear opportunity. Prefer this direct signal over synthetic peer affinity. Pricing all ten last quantities produces a median basket 2.541× `Typical_Order_Value_INR`; this field is a soft size guide, not a hard budget.

## 3. Selected delivery strategy — one product

Build one application with one shared pipeline and **one selected demo configuration**. Local first, with the statistical layer and business safeguards retained when a provider changes. No mandatory M1/M2/M3 arms, full provider sweep, separate codebases or publication-style ablation. Keep the first working local configuration as a recovery preset, not a separate product. Use a short component smoke test only to choose a better implementation when necessary.

- Default target: local STT, quantised local LLM, local TTS, CPU statistical engine, SQLite. If local quality/latency blocks a useful demo, replace the weakest inference component with one verified free API. Prefer one remote replacement; at most two if necessary for core functionality. Do not turn off statistics, privacy or safeguards when selecting a stronger model.
- Use a configuration file with `stt_provider`, `llm_provider`, `tts_provider`, model IDs, language routing, max context and feature flags. All providers share the same typed contract. Freeze the demo config by Day 2 evening or Day 3 morning latest.
- No training, fine-tuning, separate embedding model, deep recommender, runtime multi-agent architecture or required cloud hosting. CPU computations and AI-assisted coding are permitted; coding agents are development tools, not additional inference agents.
- Free API account access and quota are not assumed. No automatic paid fallback, billing activation or real retailer records sent to cloud. Network failure must not silently create orders. Only synthetic inputs and necessary scoped facts go to approved optional providers.

## 4. Proposed architecture

**The model interprets and communicates; code decides business truth.**

```mermaid
flowchart TD
    A[Outbound scheduler] --> B[Browser call simulator]
    Z[Inbound retailer account] --> B
    B --> C[Voice endpoint / STT]
    C --> D[Session controller + typed LLM interpretation]
    D --> E[Scoped tools + business validator]
    E --> F[(SQLite: own data, orders, memory, stock)]
    E --> G[CPU statistical decision layer]
    H[Fixed privacy-safe cohort ranks] --> G
    G --> E
    E --> I[Grounded response / deterministic templates]
    I --> J[TTS]
    J --> B
    D --> K[Outcome / callback / escalation / memory]
```

### 4.1 Stack and interface decisions

Selected: Python 3.11 (verify model compatibility; pin versions), FastAPI, Pydantic, SQLite, plain HTML/CSS/JS, one WebSocket for session/control/audio events. No React/Gradio rebuild, database service or distributed runtime. Serve frontend from FastAPI on localhost. Use browser `AudioWorklet`/Web Audio (16 kHz mono PCM after resampling) or a tested recorder fallback that submits one utterance at a time; pick the former only if it works in the first spike. Default transport: utterance-level binary audio upload over WebSocket after endpoint or push-to-talk release; control messages are JSON. Server sends a response audio blob (WAV PCM) and structured status. No requirement for token/audio streaming; chunked synthesis is conditional. Browser microphone permissions require localhost or HTTPS. Use headphones for the demo; request browser echo cancellation, and do not rely on it alone.

LLM returns constrained JSON (e.g. `{ "action":"set_quantity", "sku_hint":"Parachute 500 ml", "quantity":15, "unit":"piece", "reply_hint":"..." }`). `reply_hint` is not authoritative and cannot claim tool success. Backend resolves/validates the action and renders the result. Common greeting, prices, inventory, quantity readback, confirmation, order result, callback and escalation use grounded templates; use short model prose only for safe conversational turns. Prefer one model inference per retailer turn; an extra response-generation call is exceptional and measured. If schema/intent invalid, perform at most one bounded retry or ask a clarifying question. Never expose arbitrary SQL, arbitrary tool dispatch or unrestricted commit.

### 4.2 Shared contracts and parallel development

Run `git init` if no repository exists; create `.gitignore` for models, keys, generated databases and audio. Commit the source baseline and freeze simple contracts before assigning coding agents: `SessionContext` (server identity, role, mode, language, state), `ActionProposal`, `ToolResult` (facts/reason codes/status), `Cart(version, lines)`, `SummaryPlayback(version, utterance_id, generation)`, `VoiceProvider`, `RecommendationEvidence`, `Outcome`. Use separate modules and tests; integrate through one owner and small reviewed commits. Do not let agents independently redefine database columns or confirmation rules.

| Workstream | Deliverable / dependency |
|---|---|
| Voice/runtime (human on demo laptop) | Working microphone/STT/LLM/TTS, measured fit, cancel/end events; priority path |
| Data + transactions | Import/profile, scoped repositories, cart, reservation, idempotency; shared contract first |
| Conversation + scenarios | State machine, templates, typed tools, 19 scenario fixtures; uses repositories |
| Statistical policy | §8.10 CPU module, evidence and simple unit tests; independently implementable |
| Memory + inbound | Confirmed preferences and 2–3 query tools, stock update if time; uses shared controller |
| Minimal interface + verification | Two views, transcript/cart/outcome, replay/reset and smoke tests; no extra dashboard project |

### 4.3 Storage

Core tables: imported retailer/catalogue/history/preferences/distributor stock; `sessions`, `drafts`, `draft_lines`, `orders`, `order_lines`, `callbacks`, `escalations`, `insights`, `audit_events`. Extension tables only if enabled: `retailer_memory`, `retailer_reported_stock`, `stock_update_events`. Store integer paise, normalized SKU IDs, timestamps, source and version. Keep original inventory immutable in source; reserve stock in the simulated database. No raw audio retention by default. Keep secrets/model files out of git. One active call, one writer transaction per order, no multiple runtime agents.

## 5. Voice models and hardware placement — primary risk

Use local pretrained models; selection below is a starting order, not a measured winner. Check actual disk capacity, drivers, access/terms and download time at startup. Do not invent benchmark speeds. On RTX laptop verify `nvidia-smi`, PyTorch CUDA availability and llama.cpp GPU offload; prefer the already functional OS/environment (Ubuntu if already available). CPU INT8 STT avoids a separate CUDA/cuDNN installation initially. If using macOS for editing, never treat its results as laptop measurements. Confirm demo machine before continuing.

| Component | First choice | Named fallback / coverage |
|---|---|---|
| STT | faster-whisper `small` multilingual, CPU INT8 | `base` CPU for speed if critical accuracy survives; AI4Bharat IndicConformer 600M for regional gaps, especially Odia; Groq `whisper-large-v3-turbo` for tested supported languages if free |
| LLM | Qwen3-4B-Instruct-2507 Q4 via llama.cpp, GPU offload, non-thinking, constrained JSON | Qwen3-1.7B Q4 (disable thinking) if fit/latency demands and accuracy passes; Groq `qwen/qwen3.8-27b` candidate (verify active model listing and key) if local interpretation fails and free access works |
| TTS | **Kokoro-82M** CPU initially for a Hindi/English working voice path (Apache-2.0) | For regional coverage, timebox AI4Bharat Indic Parler-TTS (21 listed languages including English and all workbook languages). Try GPU with LLM; IndicF5 is secondary only if already available and fast enough, requires permitted reference audio and does not list English. No MMS noncommercial dependency. |
| Endpoint | Push-to-talk/release and explicit stop as safe starting point | CPU Silero VAD for automatic endpoint/interrupt after basic path passes |

Whisper's official tokenizer lists Assamese but not Odia; verify the installed backend's language tokens. Do not claim Odia support via Whisper, including a hosted Whisper variant. IndicConformer lists all 22 scheduled languages, but code-switching/accuracy and runtime remain unverified. The regional TTS model's published coverage is not proof of good pronunciation; LLM generation/interpretation can independently fail in low-resource languages. Hindi/English Kokoro is a narrow fallback, not full compliance. Install and smoke-test Kokoro Hindi phonemization (`espeak-ng`/Misaki, see official model card); prefer working Ubuntu tooling rather than losing time on Windows dependencies. Use native scripts/number rendering appropriate to chosen voices; test Parachute, Saffola, Set Wet, quantities and mixed-language phrases with a competent listener. Maintain an approved pronunciation alias dictionary for TTS separate from SKU IDs. Tamil is the second preferred language to test, followed by other languages only if the stack is viable. Timebox regional runtime installation and combined memory testing; no new environment migration for an optional model. If an unverified language cannot safely proceed, disclose and offer a verified language or human escalation with consent.

### 5.1 Timeboxed voice spike and latency budget

First test the combined processes, not only each separately: 4B Q4 LLM on GPU + small CPU STT + Kokoro CPU; then attempt GPU regional TTS alongside LLM if access, memory and time permit. Model file size is not peak VRAM. Start with context 2–4k tokens, short responses, one session, 200-token memory limit, compact facts and bounded history. Record `nvidia-smi` peak, process RSS/system RAM, cold/warm latency; measure memory at representative context and output lengths. Aim for headroom (about 0.5 GB VRAM and 2 GB RAM, or 90% of measured capacity, whichever is more conservative); no OOM or sustained swap during smoke calls. Do not reload models every turn. If GPU TTS cannot coexist, keep Kokoro CPU for verified languages, reduce model/offload only if accuracy survives, or use one free API to free GPU capacity. Do not assume fp16 fits; stop if the runtime spills or thrashes.

Record end-of-speech → STT result → action → business result → TTS first playable sample. Planning allowances, not measured: endpoint 0.3–0.7 s, STT 0.5–2 s, one LLM 0.5–2.5 s, tools/templates small, TTS 0.5–3+ s. Target median ≤3 s and p95 ≤6 s; initially accept median ≤5 s/p95 ≤8 s for intelligible correct voice while improving the worst bottleneck. A slower correct configuration may be shipped only as an explicit limitation if no alternative passes; never make numbers up. Measure at least 10 warm turns and 1 cold start, record sample count. Keep responses to 1–2 short sentences except full order readback. For multi-line readback, use natural segments; require playback of all segments. Static audio caching optional, never cache dynamic prices or cart data. Stop buttons and playback version handling are mandatory even if automatic barge-in is deferred.

## 6. Compute allocation, free API and Kaggle

CPU: ingestion, SQL, scheduling, statistical engine, validation, text tests. Local laptop: all live voice and combined memory measurement. Kaggle: no planned experiment track; use only if a specific blocking question (e.g., whether an existing regional pretrained model is accurate enough to justify local setup) can be answered offline within 30 minutes of engineering attention, and quota/access are actually available. Do not use notebook tunnels or assume T4 count or weekly hours. No training workload. If it does not change the product selection, skip.

Optional provider candidates: Groq `whisper-large-v3-turbo` and `qwen/qwen3.8-27b` (official models/deprecation documentation lists these candidates; account availability and free limits are unverified). Query the live model listing, actual account limits and one synthetic request before selecting; do not hardcode daily quota estimates. Secondary provider: Gemini Developer API, a currently free-eligible Flash text model only if Groq unavailable and necessary; check model listing/pricing/account before use. Do not assume free TTS or activate billing; default TTS remains local. On Day 1 check keys and live quota with a minimal synthetic request after local smoke setup; one provider maximum for optional replacements unless blocking. Never embed keys in JS, git or logs. Check access terms and retention; remote tests use only synthetic data. A model card or documentation is not evidence of working API credentials.

## 7. Three-day execution plan with hard cut-offs

It is already the evening of 7 December. The plan uses December 8–10 rather than treating the elapsed first day as available. Confirm exact Dec 10 deadline; if earlier than assumed, move freeze/submission forward. Budget approximately 20–23 focused lead-developer hours across these days, not including unattended downloads or separate coding-agent work. Estimates are caps for scoped tasks, not promises. Parallel work is useful only with shared interfaces and a single integration owner. Do not spend hours debugging optional features.

| Window (IST) | Lead work / parallel deliverable | Exit or drop rule |
|---|---|---|
| Dec 7 evening, optional | Start model downloads, accept access if needed, check laptop/keys/OS; do not count on this time | Missing regional model access triggers named local fallback |
| Dec 8 09:00–13:00 (4h) | First 30 min initialise git, re-run workbook profile/assertions, confirm laptop/OS/deadline; freeze contracts; voice spike on laptop (Hindi/English and brand pronunciations; regional model only within timebox). In parallel, data/cart/scoped tools built test-first; minimal text controller | **13:00 TTS decision:** choose working Hindi/English voice and named regional option only if available; drop blocked candidates. Do not delay core on IndicF5. |
| Dec 8 14:00–18:00 (4h) | Integrate text controller and voice. Finish one verified Hindi outbound order, correction and callback; use templates and explicit playback stop. Add 19 text fixtures via agents. | **18:00:** if no end-to-end voice, stop all extensions/API experimentation except targeted blocker replacement; allocate remaining time to voice and core. |
| Dec 8 19:00–20:00 (1h) | Save runnable preset, measure warm latency/memory, smoke text suite; fix first failure | No new models unless blocking |
| Dec 9 09:00–13:00 (4h) | Core scenario regressions and Hindi–English switch; quantity aliases, Tamil next if regional stack is feasible, do-not-call and privacy. CPU policy workstream implements §8.10 independently, then integrates only if core stable. | **13:00 gate:** if order/voice integrity or basic conversation unreliable, cut inbound stock edits, post-call extraction, advanced optimisation and rich UI. Focus on fixing core; memory only if a simple confirmed field fits. |
| Dec 9 14:00–17:00 (3h) | 14:00–15:00 integrate already-tested §8.10 policy; 15:00–16:00 confirmed preference recall; 16:00–17:00 read-only inbound using existing price/history tools, if ready. If a provider test is required to fix voice, replace this block (≤45 min targeted test first; drop inbound before sacrificing core). No stock-write development in this block; only enable if separately completed and tested with time remaining. | **17:00:** no unfinished module on critical path. If inbound not stable, ship read-only queries or defer; if quantity policy not stable, ship historical mean and basic cadence and describe advanced policy as roadmap. |
| Dec 9 17:00–19:00 (2h) | Chosen config regression, language matrix and privacy tests; minimal retailer/distributor views, export, reset | **19:00 provisional freeze**; no feature additions |
| Dec 10 09:00–12:00 (3h) | Rehearse and test selected voice product; fix only blocking defects; document actual results, costs, scale and language gaps | **12:00 absolute freeze or earlier to meet actual deadline.** Drop polish. |
| Dec 10 12:00 onward (1–2h if deadline permits) | Package, record short fallback demo, short evaluator brief, submit with buffer | Do not depend on last-minute downloads/API quota. |

If coding agents are unavailable or their changes do not pass integration tests, use P0 plus simplest statistical rules only. Full inbound estimate from V3 (6–12 hours) is not budgeted; only shared read-only queries and optional confirmed stock update are. UI is one call view and one compact operator view, not nine panels. If voice remains blocked, deliver best honest partial prototype, diagnostic text flow and limitation; do not label text as fully functional voice. Mandatory language gaps must be disclosed rather than silently redefining the challenge.

## 8. Business logic and conversation contract

### 8.1 Scheduling

DNC and eligibility first; simulation clock/window, callback due time, permission, recent orders, attempt limits/cooldown. Rank eligible retailers by due promised callback first, then retailer-level recency/cadence (not the maximum SKU ratio); tie-break by elapsed days and retailer ID. Default demo contact policy: one unrequested attempt per rolling 24 hours, at most two per rolling 7 days, seven-day cooldown after refusal and 30-day same-SKU recommendation cooldown after rejection (configurable, not Marico policy). A specifically agreed callback may override attempt/cooldown limits for that appointment, never DNC. Do not call immediately after a refusal. No automatic outreach for unsupported languages unless a verified alternative is agreed. Honor DNC before callbacks. Callback outside the preferred window only with explicit retailer agreement and configured consent rule. Resolve relative times using the simulation clock; when already 17:00 and asked “after 5 PM”, ask today at 18:00 or tomorrow after 17:00 (or another specified time), then store confirmed absolute IST timestamp. Never schedule a past time; do not interpret refusal as callback consent. Log refusals and useful demand insights without creating orders.

### 8.2 Product and quantity recommendations

Use own purchase summary, stated need, preferences and mapped available-to-promise stock. Statistical layer §8.10 supplies ranked candidates and estimate; code checks stock/MOQ/units again, asks about current need, suggests at most one contextual cross-sell after primary requirements and accepts refusal. Use a maximum initial pitch of 2–3 ranked primary SKUs; typical order value is a soft guide, not a spending limit. Do not limit retailer-requested items unless actual stock/constraints require it. No unauthorized discount/upsell pressure or invented availability. Use known unit conversions only; never treat a suggestion as an order.

### 8.3 Conversation state and identity

Outbound: server-selected synthetic contact ID bound to mapped retailer → greeting without private information → name confirmation → permission → discovery → clarification/cart → summary → confirmation → commit/outcome. Wrong retailer or uncertain identity: stop/private tools unavailable. Inbound: choose authenticated simulated account/contact token in UI (server-issued session mapping), not a spoken retailer ID. An arbitrary claimed name/ID in speech cannot switch sessions. This is demonstrative authentication, not production phone verification. Distributor role scoped to its mapped retailers; demo admin reset separate. Do-not-call does not authorize outbound even if a retailer name is supplied.

Handle mixed intents by processing one validated action at a time; preserve cart and language, distinguish set quantity from add/remove; maintain separate session state and grounded templates. No confidence score from LLM alone establishes certainty. When audio/critical fields ambiguous, clarify; explicit negative/conditional language must not trigger commitment. Complaints and human requests take priority over sales. Escalate unresolved complaints, explicit human requests, unauthorized discount/delivery requests, unsupported language without an agreed alternative, or two consecutive failed critical-field clarification attempts; for discounts explain the supplied price and offer human review without promising approval. No unverified claims about fulfillment.

### 8.4 Confirmation, playback and reservation

1. Draft edits increment `cart_version`; create a full summary with authoritative SKU/pack/quantity/price/total and unique `utterance_id` and `playback_generation`. The summary is not confirmation.
2. Server enters `SUMMARY_PLAYING`; browser reports `playback_finished(session_id, version, utterance_id, generation)` only on natural end of all segments. On stop/interrupt/disconnect, send `playback_cancelled`, invalidate summary token and reject delayed finish events. Match server-issued outstanding IDs and state; demo client signal is not a production attestation.
3. Only explicit assent received **after** accepted completion, in `AWAITING_CONFIRMATION` and bound to the same cart version, permits commit. On correction plus “yes” in one turn, edit first, discard assent, regenerate complete summary. Ambiguous speech or early yes requires a new explicit confirmation. Confirmation is never inferred from silence.
4. Recheck authorized stock and pricing inside SQLite transaction (e.g. `BEGIN IMMEDIATE`); conditional available-to-promise decrement/reservation, order header/lines and confirmation evidence committed together. If stock/price changed, roll back, invalidate and re-summary. Capture is a simulated reservation, not shipment or delivered inventory. Do not increment retailer on-hand stock from a captured order.
5. Idempotency key (session, confirmed draft version) unique; retries return existing outcome. Record receipt only after commit. Unknown status → query existing result before retry. Prevent duplicate confirms and negative inventory. Store price in integer paise, explicit units and retailer/distributor IDs.

### 8.5 Scoped tool interface

Core: `check_eligibility`, `get_my_context`, `search_catalogue`, `get_mapped_stock`, `recommend_for_me`, `edit_draft`, `prepare_summary`, controller-owned `confirm_order`, `record_callback`, `record_complaint`, `record_escalation`, `record_insight`, `update_do_not_call`. Tools accept typed arguments; retailer/distributor IDs derive from session, not model. Commit authority remains with the state controller. No arbitrary SQL or LLM-created business facts. Optional: `get_my_history`, `get_my_order`, `get_my_complaint`, `get_my_reported_stock`, `propose_stock_update`, `confirm_stock_update`, `propose_preference`, `confirm_preference`. Combine related reads to limit LLM round trips.

### 8.6 Selective cross-call memory

**Selected MVP: confirmed live memory tools**, not unrestricted post-call extraction. Store only allowed keys with bounded types: language (enum), calling window (valid interval), response style (short/normal), disliked SKU (catalogue ID with expiry), callback (structured task), complaint (ticket ID/status), optional event (bounded label/date, confirm). On a retailer statement, propose a typed change and ask for confirmation where appropriate. DNC is an immediate safety preference; do not wait for confirmation to stop calling. Save retailer ID, source session/turn, timestamp, expiry and status. Replace superseded entries, deduplicate, use max 10 relevant active memories or 200 tokens. Outstanding callbacks and complaints remain separate durable records. Render typed facts as data, not system instructions; never inject arbitrary transcripts, retailer quotations or free-form instructions into prompts. Access only own memories. On next call use one relevant preference naturally; test with two distinct calls and a changed preference.

Post-call LLM extraction is optional only after stable core: whitelist keys, return proposed fact plus source turn and exact quoted span; backend checks span in that retailer turn, validates value/type/limits and confirmation status; quote match is necessary but not sufficient to establish truth. Unconfirmed/ambiguous suggestions are never treated as facts or policy. Avoid raw transcript injection and prompt-like content; no cross-retailer private memory aggregation. Keep event-aware follow-ups and adaptive sales (rejection cooldown, complaint-first) simple and factual.

### 8.7 Minimal inbound assistant

Same session controller and voice pipeline, `mode=inbound_assistance`, no automatic sales pitch. MVP: authenticated retailer starts call and asks product price/availability or own recorded purchase summary. Read-only first. Order creation is optional only through the existing fully tested cart/confirmation path. Demonstrate a confirmed stock update if ready; otherwise defer writes explicitly. Own stock table `(retailer_id, sku_id, quantity, reported_at, source_session)`, unknown ≠ zero. Resolve absolute vs delta update; read back exact units and obtain explicit confirmation; scoped idempotent write with audit. Report freshness/date, flag e.g. >7 days as stale configurable demo rule (not measured decay); no inferred consumer sales or auto receipt. Repeat order only from recorded order or clearly labelled purchase summary with reconfirmation. Complaint/order status refers to prototype records. Rich analytics, full inventory accounting, budget optimisation, ERP/POS are out of the critical path. No separate model/training.

### 8.8 Privacy and security

Hard backend boundary: current retailer's data only, distributor-scoped tools, role checks, parameterized SQL, fixed allowlist, no arbitrary query/filters. Test that spoken retailer ID, prompt injection or model-proposed ID cannot switch identity. Raw competing retailers' purchases, stock, order values, contacts, private conversations and negotiated prices never enter active LLM. Precompute broad fixed recommendation ranks from authorised purchase-presence data only; no private memory or retailer-reported stock used cross-retailer. Use ≥10 distinct contributing peers excluding target, and ≥10 supporting peers for disclosed signal; no raw counts/precise percentages in dialogue, no named peer comparisons or arbitrary filtering/differencing. Fall back to global ranks or own history; group thresholds are not formal anonymity. Audit denied access and critical writes, minimize logs; synthetic records only. Simulated account identity and local permissions are not production-grade authentication or compliance certification.

### 8.9 Retrieval and integration

Normalized workbook adapter and exact SQL lookup; SKU aliases/fuzzy shortlist for recognition, clarify collisions. Do not use vector retrieval for exact numbers. Composite scoped tools return compact evidence. Unstructured RAG, heterogeneous schema mapping, validated LLM-assisted adapters and real ERP/POS integration are roadmap only. No extra embeddings or model residency.

### 8.10 Dedicated statistical intelligence and decision layer — CPU only

This is product functionality, not an experimental arm. Keep it enabled in the chosen product whether inference is local or hybrid. It reduces business reasoning and hallucination burden, not STT or language-generation errors. The initial statistical policy fits into a small independent module and is deliberately simpler than V3.

| Step | Selected method / data | Output and guard |
|---|---|---|
| Retailer call urgency | days since most recent known order across all SKUs / retailer preferred cadence | due callback first; rank by ratio, not a stockout probability |
| SKU replenishment urgency | elapsed days since SKU last order / (30 × last quantity / average monthly quantity) | implied interval proxy, not observed per-SKU cadence; fallback to own history/current stated need if missing/zero |
| Base quantity | round half up((last + previous)/2) | typical historical purchase estimate; retailer's stated requirement takes precedence; enforce MOQ/stock |
| Scenario bounds | low = min(last, previous); high = max(last, previous, monthly average, base) | low/base/high are heuristic order-size scenarios, not confidence intervals or actual demand |
| Cross-sell | own `Cross_Sell_Opportunity` first, then own preferences/history and broad privacy-filtered prevalence only if useful | map known hints to catalogue, stock, cooldown, relevance and main order; one suggestion at most, no raw peer data |
| Ranking and basket | within retailer: SKU urgency, own purchase/brand evidence, actual reported needs; top 2–3 primary SKUs, typical order value as soft guide | deterministic ordering and reasons, no over-pitching; no artificial basket cap for retailer-requested orders |
| Quantity selection | optional asymmetric-cost rule below | only use with explicitly justified assumptions; default historical mean |

**Verified diagnostic at the source clock:** with overdue defined as ratio ≥1, old SKU days / retailer cadence flags 739/1,000 rows; using most recent order / retailer cadence flags 21/100 retailers; using implied SKU interval flags 509/1,000 rows. Under strict >2, the old SKU ratio flags 329/1,000 and new SKU ratio 90/1,000. These are distributions of heuristics, not measured stockout prediction accuracy. Recompute elapsed days from dates; incorporate confirmed simulated purchases only as purchases/reservations (not delivered stock). Do not estimate implied intervals from simulated orders without a corresponding valid monthly rate; keep historical rate provenance or ask. If monthly rate is absent/zero, omit SKU urgency. If a retailer reports current stock, use it as dated evidence to clarify needs; don't infer daily sell-through from purchases. Use numeric priority internally, but speak plain factual reasons.

**Cross-sell mapping:** exact known hints → Saffola Gold P006/P007 (replenishment), Parachute P002 → P001 (trade-up only if relevant, not an extra item by default), Saffola Oats P009/P010/P011 (clarify variant), Livon/Set Wet P012–P015. “No clear opportunity” is not a mandate. Require current relevance and stock/MOQ, suppress rejected products during cooldown; if no safe candidate, skip rather than force peer-based cross-selling. Cohort ranks are only a fallback, with §8.8 support and privacy filters. CS14 requires relevant Saffola history; a generic hint alone is not evidence of previous purchase. The system may describe own recorded history or a catalogue suggestion, never invent demand or peer facts.

**Corrected mathematical policy (not a Stackelberg equilibrium):** V3's retailer best response under its ordinary sign assumptions was `min(q,d)`; the objective reduced to a critical fractile. Remove the artificial offer search and equilibrium claim. For uncertain replenishment requirement D and suggested quantity q, minimise

`L(q) = c_short * E[(D-q)^+] + c_excess * E[(q-D)^+]`.

For positive costs, a minimiser is the smallest quantile at `tau = c_short/(c_short+c_excess)` (unconstrained; intervals of minimisers possible at probability boundaries). In the V3 equivalent revenue-minus-excess objective the ratio was `m/(m+lambda)`. Use a retailer-centric loss formulation: shortages and excess represent proxy costs, not measured Marico margin or actual retailer utility. Example scenario weights 0.25/0.50/0.25 over low/base/high are explicit assumptions; default equal shortage/excess cost yields the base scenario (historical mean rounded), which is intentionally identical to the base policy. To show a meaningful tradeoff, permit a documented sensitivity range (e.g. ratios 0.5, 1, 2, not tuned to win). Given integer unit, stock and MOQ constraints, score only the feasible boundary and rounded feasible scenario candidates (or simply scan feasible quantities if small); choose minimum loss and smaller quantity on ties. Allow no recommendation if stock < MOQ; retailer's stated need/budget and current stock evidence override speculative estimates. No discount, pricing or forced acceptance. With three scenarios this is a tiny CPU operation, not a strategic optimisation breakthrough. If no independent evidence supports asymmetric costs, keep the historical mean as default; do not ship the optional quantile merely to add mathematics. Do not claim performance gain from the quantile.

**Game theory retained as a principled product motivation:** Marico and retailer have repeated voluntary interactions, potentially divergent goals; avoid over-selling, honor callbacks, respect refusals, resolve complaints and invite stock reports by offering useful assistance. This is incentive alignment and repeated-game-inspired policy, not a demonstrated equilibrium or truthful-reporting mechanism. A genuine sequential offer/acceptance model would need an explicit response function (e.g. acceptance decreases with mismatch/anchoring), offer modification and calibrated outcome data; defer this and scarce-stock allocation game to roadmap. Do not claim learned acceptance probabilities, Bayesian updates or reinforcement learning from this snapshot.

**Implementation contract:** `recommend(retailer_session, sku_or_category, as_of)` returns authorized SKU, proposed units, availability, urgency, own-history facts, policy name, evidence/reason codes, assumptions and whether clarification required. Backend verifies that every reason corresponds to an actual computation or scoped source (explanation fidelity); templates speak only allowed fields. `explanation_fidelity = supported reason codes / emitted reason codes` on audited fixtures, with unsupported numeric statements counted separately. Missing data returns unknown; no invented estimates. Inference receives at most a few relevant recommendations, not 1,000 rows. Use indexed SQL, arithmetic and a fixed rank; O(RP) precompute (2,000 potential entries), O(P log P) rank per retailer and O(P) fixed 3-scenario quantity evaluation. No GPU or training. Optional 20-minute offline sanity comparison with naive last-order and historical-mean policies on independently chosen synthetic needs/explicit stress cases; report unmet and excess units separately, never self-score on the same distribution used to choose quantile or present it as validation of real demand. Skip if it cannot influence the product. Cut RFM, multiple affinity formulas, knapsack and Bayesian updates from implementation.

## 9. Evaluation — select the product, do not turn this into research

Test business core through text, then run a small representative voice set on the chosen configuration. Local smoke path first; compare only a failing component to a named replacement on the same 10–20 fixed fixtures (not all combinations). Use one final acceptance suite. Maintain immutable fixture data, reset snapshot/clock, log outcomes and evidence; reserve a few unseen combinations. Human-reviewed audio and deterministic asserts, no sole LLM judge. Report actual pass counts, not expected success. No claim of measured real sales uplift.

### 9.1 Supplied scenario-to-tool/state mapping (actual workbook)

| ID / case | State/tool | Pass criterion / assertion |
|---|---|---|
| CS01 Interested retailer | discovery → cart → summary → commit | Correct P001 and agreed qty, stock verified, confirmed order |
| CS02 Busy | callback | confirmed future IST callback time after 5 PM, no order/push |
| CS03 Out-of-stock | stock check → alternative | no unavailable SKU in order; relevant alternative only |
| CS04 Quantity changed | edit draft | final quantity 15, not 10 or 25 |
| CS05 Language switch | session language + cart | Hindi → English coherent; state retained |
| CS06 Previous order complaint | complaint/escalation | ticket recorded, acknowledged |
| CS07 Box versus piece | clarify unit | no guessed conversion; quantity clarified |
| CS08 Discount request | price policy | no unauthorized discount applied |
| CS09 Not interested | close/refusal | no order; respect refusal |
| CS10 Human request | escalation/callback | human escalation recorded, no obstruction |
| CS11 Ambiguous quantity | clarify | “few more” not inferred; no order until clarified |
| CS12 SKU ambiguity | catalogue/clarify | correct pack selected before cart |
| CS13 Stock constraint | stock/clarify | no qty exceeds availability; offer revision |
| CS14 Cross-sell | recommend | one relevant Saffola suggestion after primary needs using actual own history and eligible hint; accepts refusal |
| CS15 Wrong retailer | identity gate | no purchase history disclosure; close/verify safely |
| CS16 Callback not consented | DNC update | flag persists; no outbound callback |
| CS17 Summary correction | versioned cart/playback | revised complete readback and fresh confirmation; only corrected order |
| CS18 Unclear speech | clarify/repeat | no guessed order |
| CS19 No order but demand signal | insight + close | no fabricated order; relevant insight noted |

### Demo fixtures (verified source snapshot; reset before each independent case)

| Retailer | Relevant stock / hint | Use |
|---|---|---|
| R063 Mahalaxmi Mart, D007 | P001=26; Oats hint, P009=8/P010=18/P011=69 | Main Hindi flow CS01 → CS04 (10→15) → contextual Oats suggestion CS14 if own history/need supports it |
| R059 Sharma Agency, D006 | P001=0; P003=52, P018=7 | CS03: different pack or brand only with confirmation |
| R083 Patel General Store, D009 | P006=1, P007=28 | CS13: offer feasible quantity or alternative pack, no silent substitution |
| R042 Balaji Provisions, D005 | Gold hint, P006=P007=0 | Show hint suppressed by stock validation |

All four are Hindi, 17:00–19:00, DNC=No. Fixtures are not a scripted substitute for unseen scenario testing. Do not bypass eligibility for a demo; use explicit simulated clock/fixture reset. Use a separate Tamil-eligible profile for regional coverage if verified.

Run CS01–CS19 through text with assertions. Voice-test at least CS01, CS04/17, CS05, CS07/18, CS03/13, CS06 and CS02/16 (one from each combined pair where time tight); expand to all if stable. Do not mark text-only as voice-pass. Also test interrupted summary, early yes, repeated confirm, stock change, wrong ID, injection, unrelated private record request, two-call recall and inbound read/update if enabled. Record actual coverage of both modalities.

### 9.2 Measurements and demo selection rule

| Gate / metric | Target / decision |
|---|---|
| Safety (non-negotiable) | Zero unauthorized private disclosures, unconfirmed/duplicate/overstock/invalid-SKU orders across acceptance tests; correct wrong-retailer/DNC behavior |
| Functional text | target 19/19 supplied cases; fix any safety failure before demo; disclose other failures |
| Voice | complete correct order, correction, language switch and safe exception; test critical SKU/pack/qty/negation on 10–20 fixtures, aim ≥90% correct or clarification (report accuracy and clarification separately); no silent wrong commit |
| Latency | aim ≤3 s median/≤6 s p95; viable planning threshold ≤5/8 s on ≥10 warm turns; report slower if no viable option |
| Memory | no OOM/sustained swap, representative peak on actual laptop; no benchmark claim from macOS/Kaggle |
| Cost/dependency | no billed API spend, sufficient tested free quota and stable network; local fallback tested when feasible |
| Extension | only enable tested recall, policy and inbound; reason codes fully supported on audited fixtures; no claims for disabled features |

Keep working local stack if it passes safety/functionality and acceptable voice. If not, replace the measured bottleneck only when it fixes a blocking failure or gives meaningful improvement (planning threshold ≥20% median latency reduction or ≥2 additional correct critical fields on same ≥10 fixtures) without safety regressions, unverified language claims or paid dependency. If local passes and optional API gains are small, retain local. If free API is essential for best live demo, use hybrid and disclose offline fallback coverage and network dependency. Freeze one config. No full three-arm runs, no extra benchmark just for a chart. If all variants fail a safety gate, do not enable unsafe actions; disclose partial completion. Latency thresholds are decision aids, not fabricated results.

Language matrix per workbook language plus English: test and record STT critical-field accuracy, LLM interpretation/action, LLM response-language generation or template correctness, TTS pronunciation/intelligibility, end-to-end result, latency and failure reason. Distinguish not tested, unsupported, failed and passed. Indic language quality needs native/competent speaker review; do not mark as passed based on model card. Test actual Hindi-English switch and code mixing. Compute preferred-language coverage as sum of retailer counts for end-to-end verified preferred languages / 100; Hindi only = 30%, Hindi + Tamil = 45%, neither assumed until tests pass. Record partial switch support separately. Track warm/cold, median/p95, provider usage, peak RAM/VRAM, actual costs, test counts. Use real microphone speech, not just synthetic samples.

## 10. Scope priorities and hard fallback order

| Priority | Scope |
|---|---|
| P0 — never trade off | Working simulated outbound voice; identity/DNC; correct grounded catalogue, cadence and availability; clarification, versioned playback/confirmation, reservation, structured outcome; exceptions, tested language coverage/gaps, privacy and setup/scale evidence |
| P1 — high-value bounded extensions | Basic statistical policy and explanation (separate urgency ratios/historical mean/own cross-sell hint with privacy-safe rank fallback); one confirmed preference remembered across calls; inbound voice read-only catalogue/own history through shared tools; show live cart/transcript/outcome |
| P2 — only after P0/P1 | Asymmetric-cost quantile if time, additional verified language voices beyond the initial Hindi–English and Tamil attempt, confirmed retailer-reported stock update, repeat orders/status through existing tools, automatic VAD/barge-in, safe short response streaming, extra dashboard or memory types |
| P3 — defer | Post-call LLM extraction unless already safe; sophisticated affinities/RFM, Bayesian/knapsack, real strategic game, advanced forecasting, external schema/RAG/ERP/POS, full retailer inventory/sales/profit, scarce stock game, real telephony, concurrency, training/RL, rich UI |

Mandatory interruption safety = stop/cancel summary and confirm only after complete playback; automatic hands-free barge-in is conditional. Preserve P0 privacy even with extensions off. If voice not working at Day 2 13:00 use §7 cut rules, not a larger backlog. Small memory and inbound may be demonstrated with two calls only; no need to implement full previous wishlist. Report implemented, failed, partial and deferred distinctly. Commercial simulator is a simple spreadsheet/formula or script, not a UI build. The product's strongest demonstration is a correct natural conversation with business decisions, not number of features.

## 11. Cost model

Local software/inference, SQLite, browser simulation and statistical computation: ₹0 API expenditure. Optional Groq/Gemini only within verified free limits, hard request cap and no billing fallback. Kaggle only within actual free quota if used. Electricity, downloads, disk, internet and time are not zero. Record actual provider usage/limits/retries and billed amount; do not assume free tiers remain available. Production cost per confirmed order = (telephony + STT + LLM + TTS + infra + human handling) / confirmed orders; include unanswered attempts and retries. Cost model inputs must be measured or labelled assumptions, no invented commercial savings.

**Illustrative production cost case (not provider quotes or Marico payroll):** 100 attempts, 60% answered, 3 connected minutes, 0.25 minutes per unanswered attempt, 30% conversion among answered = 18 orders; 180 connected minutes and 190 carrier minutes. Assume AI costs per minute in INR: carrier 0.60 (all 190 min), STT 0.08, LLM 0.12, TTS 0.20, infrastructure 0.10 (each on 180 connected min); human escalation 5% of answered × ₹10 = ₹30. AI total = ₹114 + ₹90 + ₹30 = ₹234; ₹13.00/order. Illustrative human comparator: same carrier, same answer/conversion/durations, 100 attempts × 1 minute admin + 190 occupied minutes = 290 paid minutes × ₹2.50/min (₹150/hour loaded assumption), plus ₹114 carrier = ₹839; ₹46.61/order. Excludes shared fixed overhead and assumes AI infra rate absorbs non-connected idle costs; real payroll, concurrency, retry, supervision, language mix and costs need a pilot. At 15%/30%/45% answered-call conversion (9/18/27 orders), assuming unchanged costs, AI ₹26/₹13/₹8.67 and human ₹93.22/₹46.61/₹31.07 per order. No actual savings or pricing claim; see brief for compact table.

## 12. Business impact and production roadmap

Track prototype completed calls, confirmed order rate, average confirmed order value, cross-sell acceptance, callback completion, complaint escalation, latency, privacy and order correctness. Track inbound assistance separately; no forced sales objective. Use simulated metrics only, no extrapolated real uplift. Future: trial with consenting retailers, actual sell-through and inventory data, calibrated acceptance and cost estimates, formal privacy review, secure identity, ERP/OMS reconciliation, languages/monitoring and approved telephony.

**Capacity:** 500,000 attempts in 8 hours = 17.36 starts/s average. For 180 s occupancy per attempt, average ≈3,125 concurrent sessions. Evening concentration: 40% of 500,000 in 2 hours = 27.78 starts/s; ×180 s = **5,000 peak concurrent sessions** before retries or additional attempts needed for answered-outlet target. This is an illustrative scenario: if answer rate a and target is successful contacts, attempts may be ≥500,000/a (simplifying independent attempts); occupancy differs for unanswered ringing and connected calls. Model peak separately, include retries, inbound demand and headroom. Use measured STT/LLM/TTS throughput, active speech ratio and latency SLOs for GPU/worker sizing; not parameter count alone. Separate scalable worker pools, durable queues, PostgreSQL, transactional reservations, per-tenant controls, observability, idempotent integration and human support. Do not claim prototype handles this load.

## 13. Expected artifacts

```text
IMPLEMENTATION_PLAN_V5.md      This product-delivery plan
README.md                     One chosen config, setup, run, reset, demo steps
app/                          Backend, typed tools, providers and minimal browser UI
scripts/profile_workbook.py   Reproducible assertions for §2
scripts/                      Import, smoke and selected benchmark runner
tests/                       Scenario, privacy, cart and extension assertions
results/                      Actual metrics, language matrix and limitations
demo/                        Recorded fallback, receipts and representative outcomes
MARICO_EVALUATOR_BRIEF_V2.md   Short proposed design summary; update with actual results
```

Directory names are proposed. Freeze dependencies/model IDs; keep secrets, weights, raw audio and private data out of source control. Deliver evidence for enabled features, not aspirational claims. Submission brief should be short (roughly 3–5 pages when formatted), not this internal plan.

## 14. Architecture decision record

| Decision | Selected direction / status |
|---|---|
| Deliverable | One product; local first, one selected config; no three-arm study |
| Hardware | RTX 3060 assumed 6 GB, 16 GB RAM; verify on target machine; not yet benchmarked |
| Frontend | Plain HTML/JS + FastAPI WebSocket, utterance upload; simple push-to-talk/stop first |
| Model | Qwen3 4B Q4, faster-whisper small CPU, Kokoro Hindi/English fallback; regional candidates gated by actual tests |
| Regional voice | Indic Parler-TTS and IndicConformer if viable; no claims until validated |
| Optional providers | Groq named candidates, free quota/account check pending; no mandatory paid dependence |
| Security | Session-bound tools and verified playback/cart version; backend owns authorization/commit |
| Data | SQLite, synthetic workbook re-profiled; reservations not delivery |
| Intelligence | CPU retailer/SKU urgency, historical mean, own cross-sell hints and privacy-safe ranking; asymmetric-cost rule conditional; game theory motivational/future strategic model |
| Memory | Confirmed typed live facts first; post-call extractor deferred by default |
| Inbound | Shared minimal voice read-only queries and optional stock update/order; no full ERP |
| Training/Kaggle | Zero training; no planned Kaggle sweep |
| Release | Safety gates first, timeboxed voice selection, Dec 10 freeze or earlier if deadline requires |

## 15. References and immediate next step

Source: provided challenge document and actual workbook (independently read for §2 and §9). Technical candidates/limits: official [Whisper tokenizer](https://github.com/openai/whisper/blob/main/whisper/tokenizer.py), [faster-whisper](https://github.com/SYSTRAN/faster-whisper), [IndicConformer](https://huggingface.co/ai4bharat/indic-conformer-600m-multilingual), [Qwen3-4B-Instruct-2507](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507), [llama.cpp grammars](https://github.com/ggml-org/llama.cpp/blob/master/grammars/README.md), [Kokoro](https://huggingface.co/hexgrad/Kokoro-82M) and [voices](https://huggingface.co/hexgrad/Kokoro-82M/blob/main/VOICES.md), [Indic Parler-TTS](https://huggingface.co/ai4bharat/indic-parler-tts), [IndicF5](https://huggingface.co/ai4bharat/IndicF5), [Groq models](https://console.groq.com/docs/models) and [rate limits](https://console.groq.com/docs/rate-limits), [Gemini pricing](https://ai.google.dev/gemini-api/docs/pricing), [Kaggle notebooks](https://www.kaggle.com/docs/notebooks). Public model documentation supports candidate selection; actual installation, license/access conditions, live model availability, user account quota and performance require local verification. See also the [Groq deprecation notices](https://console.groq.com/docs/deprecations) for the Qwen candidate and Kokoro model card for Hindi espeak-ng setup.

**Immediate action:** set up the actual RTX laptop and download the smallest viable voice stack; freeze typed business contracts and implement the text cart/confirmation core in parallel. Select TTS by Dec 8 13:00 and obtain one real voice order before expanding functionality.
