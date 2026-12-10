# Marico AI Retail Relationship Assistant

**Retail Desk UI:** the `ui-overhaul` branch adds an industrial call console with Call, Retailers, Records, receipts and supporting inspectors. See [implementation and offline evidence](UI_OVERHAUL.md). The original `full-duplex` branch remains available.

**Full-duplex branch:** experimental hands-free capture, realtime captions, automatic endpointing/barge-in, cancellation-safe tools and delivery-aware confirmation are implemented behind an opt-in flag. Push-to-talk stays available; no merge into `main`, paid evaluation or default TTS enablement. [Trial instructions, decisions and limits](FULL_DUPLEX.md).

**Recommendation follow-up:** verifier evidence now retains catalogue selling units from discussed products and current lookups. Reply checks return concrete quoted violations instead of conflicting pass/fail fields; repairs receive the full finding and catalogue evidence. Persistent rejection can recover with refreshed catalogue facts, without inventing a recommendation, draft or approval. [10 focused offline checks](results/recommendation_verification_validation.json); live semantic acceptance remains pending, TTS is off and no paid validation calls were made.

**Live-call recovery checkpoint, 9 December:** cart edits now carry atomic before/after receipts and receive authoritative multilingual acknowledgements if wording fails. Recovery retains every successful item and flags unresolved items; retry reconciliation protects recovered increments without blocking genuine additions. Tickets and retailer-reported insights keep the conversation open and survive order capture. Read-only catalogue comparisons support multiple products/packs. The verifier receives the current utterance, recent exchanges and compact current tool evidence. AIRouter allows 100 requests per call; a normal approval uses two requests and a backend acknowledgement. End, Stop and the explicit Do not call control require no model request. [Focused offline evidence and limits](results/live_call_recovery_validation.json), [manual retest steps](DEMO_RUNBOOK.md). No database migration, paid API tests or TTS calls were needed. Earlier request-count descriptions below are historical.

**Mid-call language correction, 9 December:** the normal model call now declares its reply language, reason and whether the turn only selects a language. Explicit requests win; substantial utterances can switch immediately, while short acknowledgements and brands retain the current language. The decision is applied before tools and financial rendering, with no separate classifier/translation request. Language-only turns cannot grant discussion permission or run account/business tools; permission has its own required consent interpretation. A failed language-only reply receives a backend language acknowledgement, and call review includes the chosen language decision and detailed verifier rejection. [19 focused offline checks](results/language_turn_validation.json); live acceptance remains pending.

**Multilingual checkpoint, 9 December:** English, Hindi/Hinglish, Tamil, Telugu, Marathi, Gujarati, Kannada, Malayalam, Bengali and Odia share the cloud agent and business safeguards. Calls start in the recorded retailer language; the dropdown provides explicit test overrides. Temporary switches preserve business state and never save a new retailer preference. Original script/code mixing and detected-language metadata reach the agent and call review. Provider language probability, when supplied, is not transcription confidence.

Native essential/financial templates and bounded aliases cover all twenty SKUs. Original-language number words use semantic interpretation; explicit numeric conflicts and unsupported box/volume conversions remain blocked. Changing a financial review’s language creates a fresh review capability. Re-presented callback/preference questions receive fresh approval anchors for the unchanged proposal. Existing v3 session databases migrate safely to v4 without resetting business records.

Workbook coverage: **95/100 candidate text+microphone**, **0 enabled spoken while TTS is off**, **0 human-verified multilingual**. Assamese accounts for the remaining 5 and is blocked rather than silently switched to English. Malayalam/Odia have accepted Bulbul codes but no dedicated v4 personas and particularly need pronunciation review. Local diagnostic speech stays bilingual. Manual candidates span workbook languages; scheduled outreach still requires verified preferred-language support and every contact-policy check.

Validation is offline only: scripted actor/verifier and mocked speech do not establish live semantic accuracy or native pronunciation. See [offline evidence](results/multilingual_validation.json), [browser evidence](results/multilingual_browser.json), and [manual acceptance steps](DEMO_RUNBOOK.md). Earlier checkpoints below retain their historical restrictions and test counts.

Sarvam assistant speech is enabled (`tts_enabled: true` in `config.json`). Set it to `false` and restart for transcript-only testing without TTS charges. Hands-free mode uses a local WebRTC speech detector, playback-reference echo rejection and confirmed speech before interruption; these checks use no API credits. Real-room microphone/speaker acceptance still requires a manual call.

The consolidated relationship-manager prompt permits business challenges, budgets, competitor offerings, relevant festivals, humour and small talk. It prioritizes privacy/consent, required tools, the actual request, context, sales, then style. No topic classifier or keyword gate; a successful conversation need not make a sale.

**Demo recovery refinements (9 December):** failed response generation or verification after a completed order/callback/preference returns an authoritative backend acknowledgement, including order total/reference or callback time/reference, without repeating the write. Commercial tool outcomes, an active financial confirmation and the post-order receipt phase trigger verification even when annotations are omitted; ordinary conversation outside these contexts remains unchanged. Approval uses a separate backend-owned question bound to the exact review/proposal and includes the most recent intervening exchange, rather than general question memory. Callback/preference confirmation questions are supplied by the backend and preserved in the displayed reply.

Normal turns retain the four-request/ten-tool caps. One additional request is allowed only to verify a single bounded reply repair (absolute turn maximum five); the overall call budget is unchanged. Approval, acknowledgement and verification capacity is reserved before commitment against turn, call and tool limits. Missing capacity blocks the write; completed writes always retain their authoritative acknowledgement. [13 focused offline checks passed](results/demo_recovery_validation.json), including HTTP-mocked provider flows; no paid calls. TTS remains off.

**Remaining limitation:** selective checking still cannot catch every omitted claim outside the expanded commercial triggers. Checks use a separate context with the same model; correlated errors and ambiguous assent remain possible. Call review exposes context triggers, authoritative acknowledgements and extra repair usage. Mocked checks do not establish live semantic accuracy or latency. Separate [development](tests/data/relationship_development.jsonl) and [held-out](tests/data/relationship_heldout.jsonl) rubrics remain ready for manual acceptance. Product references and unresolved questions persist through detours; prices/stock refresh from the backend. Final financial reviews and transactional checks remain authoritative.

**Review policy selected by the user:** the complete financial review may be acknowledged as displayed, then approved by a fresh voice turn while audio is playing. That display acknowledgement is bound to the exact current cart/version; corrections invalidate it. Audio completion is tracked separately. A captured order stays immutable while its call remains open for receipt questions until the retailer ends it. The review export records LLM/backend wording, rejected replies, repairs and spoken/displayed discrepancies. Central language configuration enables English/Hindi candidates only; other regional pipelines remain pending. Current-build live model quality still requires manual acceptance; earlier paid journey evidence below predates this response contract. See [offline validation](results/llm_first_validation.json).

Current implementation follows [IMPLEMENTATION_PLAN_V6.md](IMPLEMENTATION_PLAN_V6.md). Configuration selects **AIRouter GPT-6 Luna** with Sarvam speech. One [live typed order](results/airouter_gpt-6-luna_order.json) passed identity/permission, two products, declined offer, full readback, correction, fresh readback, natural approval, exact stock reconciliation and duplicate-approval protection. Ten model requests cost **$0.00179039**, with simulated playback and no speech calls. **Human voice/conversation acceptance remains pending.** Gemini and other providers remain selectable.

**Conversation repair (9 December):** The user's call review confirms two `INVALID_SOURCE_EVIDENCE` failures despite clear STT. Non-cart actions now bind directly to the actual server turn; cart item hints use Unicode/format/unit alignment, with no approximate matching of numbers. The model interprets request/condition/negation and explicit/missing/ambiguous count expressions; spelled-out counts no longer require membership in the English/Hindi parser. Numeric-digit conflicts, catalogue/stock checks and complete-readback approval remain enforced. A missing count keeps the pending item for the next answer. One argument/wording repair is allowed inside the existing request caps, with successful edits deduplicated; transport failures are never automatically retried. Call review includes rejected fields and repair outcomes. [Offline evidence](results/agent_recovery_validation.json): 69 focused tests and 18 browser checks; no paid calls. Scripted model responses establish controller behaviour, not live natural-language accuracy. Full regional-language speech/readback support remains pending.

The first Gemini journey exhausted its output cap on reasoning; low reasoning removed that issue in the next attempt, which then failed the wording guard. Gemini is not accepted for the demo yet; the rejected wording from that attempt was not retained, so its cause remains unresolved. Both failed attempts are preserved. Current-session total reported LLM spend, including Luna: **$0.04664264**. Failed interpretation now invalidates an existing approval readback while preserving the draft. The focused offline checkpoint passes **63 tests**. These are fixed checks, not broad model-quality evidence.

Save `AIROUTER_API_KEY=...` in the ignored `.env` file; never share the value in chat. Then run `.venv\Scripts\python.exe -m scripts.serve --temporary --model luna` and open `http://127.0.0.1:8000`. Replace `luna` with `gemini` or `oss` to select another candidate; stop the server before switching. The browser labels the selected model. Typed testing uses `scripts.chat --interpreter airouter --model luna`.

The [public catalogue snapshot](results/airouter_catalogue.json) confirms all three IDs and tool-use tags; it uses no key or generation credit. `scripts.probe_airouter --catalog` refreshes it; `scripts.probe_airouter --live --model gemini` explicitly allows one synthetic tool-selection request, with no speech or tool execution. No paid probe runs automatically. [AIRouter protocol](https://www.airouter.in/docs/api-reference/chat-completions), [catalogue](https://www.airouter.in/docs/api-reference/models).

The current LLM trial budget is **$1 in AIRouter credits**. Defaults cap output at 1,024 tokens, four model requests per turn and 40 per call; local fallback is disabled for model comparisons. Set an AIRouter API-key spending limit of at most $1 in its dashboard for provider-side enforcement; request counts are not a dollar cap. Call review includes `usage.total_cost` when returned, including billed truncated replies; missing/time-out costs require checking the provider dashboard. Sarvam speech is billed separately. The application sends no automatic retries or model substitutions; AIRouter may perform its own upstream failover. [Billing and limits](https://www.airouter.in/docs/api-reference/chat-completions).

In typed mode, use `/played` to simulate completion of a full readback before approving; this does not validate audio. Local dialogue fallback, when explicitly selected, requires the existing llama.cpp server. Successful writes are never replayed through fallback. Groq Free remains subject to token/request limits. Stage 9 below is historical local evidence; the evaluator brief is not yet updated for a completed cloud product.

**Stage 2 speech checkpoint:** configuration now selects Sarvam `saaras:v4` recognition and `bulbul:v4-flash` streamed replies, with English/Hindi candidate voices. Recognition uses bounded clips and scoped product/shop keyterms, without assuming recognition confidence. Readback approval requires complete synthesis plus natural browser playback completion. Stop, interruption and stream failures discard unfinished readbacks; replay reuses the current audio cache without another synthesis request. To select local speech, set both `stt_provider` and `tts_provider` to `"local"` in `config.json`; Sarvam failures do not silently switch providers. Setting `sarvam.streaming` to `false` selects buffered WAV output.

One [synthetic Sarvam round-trip](results/stage2_sarvam_stream_probe.json) passed using exactly one TTS and one STT request: 37 submitted speech characters and 3.168 seconds of submitted recognition audio. First provider bytes arrived in 0.521 seconds; this is **not** browser audibility or end-to-end conversation latency. [Edge playback checks](results/stage2_browser_stream.json) use that saved clip and no API calls: playback before stream EOF, complete readback acknowledgement, cached replay and failed-stream invalidation. MP3 playback can buffer initial bytes, particularly for short replies. **Human microphone/listening acceptance, Hindi/Hinglish quality and a complete live cloud order remain pending.**

The first cloud microphone trial understood identity and permission, then hit **Groq HTTP 429** while composing the restock response. The saved turn reports a 37-second provider retry delay; permission remained granted and the cart was empty. Recovery now explains the quota pause, preserves state and does not reinterpret that turn through local fallback. Earlier-stage tools and account facts are sent more selectively to reduce token use. These changes pass offline checks; an uninterrupted live cloud order remains unverified, and Groq Free is not yet a dependable panel-demo provider.

**Stage 3 implementation checkpoint:** cross-sell acceptance can resolve “that one”; declining restores the main-item reference, and accepted offers stop appearing as pending. Common Hindi/Hinglish counts are normalised before quantity validation. Model instructions handle stock/budget objections respectfully and avoid inserting offers before a requested summary. These are offline implementation checks, not a claim of measured conversational quality.

For manual testing, expand **Review this test call → Download call review**. The local JSON contains the transcript, state/tool outcomes, provider errors, first-audio p50/p95, reported LLM tokens and submitted speech units for this call. It excludes raw audio and session credentials; conversation text is included. A new call replaces the review. Browser `playing` timing approximates first audio and includes autoplay/network delays; submitted units are not an invoice. [Browser review checks](results/stage3_browser_review.json) and [streaming regressions](results/stage3_browser_stream.json) use synthetic audio with no API calls.

| Language | Workbook retailers | Current readiness |
|---|---:|---|
| English | 0 preferred | Candidate; human review pending |
| Hindi / Hinglish | 30 prefer Hindi | Candidate; select Hindi for mixed speech; human review pending |
| Tamil | 15 | Full conversation/readback path not implemented |
| Other workbook languages | 55 | Full conversation/readback paths not implemented |

**Stage 3 remains open:** complete unscripted human sales journeys, listening/pronunciation checks and real first-audio measurements after reliable provider access is available. No regional-language quality or latency target is claimed.

## Historical local checkpoint: Stage 9 — integration evidence and submission preparation

The live browser now uses **state-aware Qwen interpretation on every open conversational turn**, including identity, permission, questions, preferences, callbacks, corrections and order approval. The model receives the last question and bounded recent dialogue. A natural answer is not checked against an acceptance phrase list. The diagnostic rule interpreter remains available for deterministic regression tests; it is not the live conversational route.

The controller validates typed proposals, exact current-utterance excerpts, account scope, product/number consistency, stock and prices. Natural order approval needs a server-recorded semantic decision bound to its real input, the exact completed readback and current cart. A conditional answer, old decision or preference/callback approval cannot place an order. Routine conversational wording comes from a second local model pass after backend results; authoritative financial facts, complete readbacks and consent/write outcomes retain grounded text. No API, download or dependency was added. [Real-model dialogue evidence](results/stage9_dialogue_model_probe.json) is separate from mocked controller and browser tests; reproduce it with `python -m scripts.probe_dialogue` after starting llama.cpp.

The current dialogue probe passes **63/63 real-Qwen text checks**, including both screenshot phrases, identity clarification, questions, corrections, conditional/refused approval, memory, callbacks and read-only inbound assistance. A separate [local speech integration](results/stage9_dialogue_voice_smoke.json) passes **12/12 synthesized-English STT/Qwen/TTS turns** through the WebSocket handler, capturing one corrected order and checking independent memory/inbound reads. Its mixed cold/warm median is **8.72 seconds** to a complete response WAV; this is not first-audio latency or human microphone acceptance. Peak sampled combined benchmark/server RSS was **7.78 GiB**, minimum available system RAM **0.48 GiB**, and whole-system VRAM **3,997/6,144 MiB**. RAM headroom was tight; run one server/call and close heavy applications. This is not a controlled speed or memory comparison with earlier fixtures.

A CPU phonetic matcher provides entity evidence for Indian shop names within the already-bound account. Weaker names such as "biology provision" trigger clarification; the model understands the subsequent natural answer. This is prototype name matching, not production identity authentication or measured pronunciation accuracy. [Earlier rule-mode name fixtures](results/stage9_identity_matching.json) remain historical evidence. The former three-attempt identity phrase gate applies only to diagnostic rules.

Replies have a visible native audio player and **Replay reply**, including volume/mute controls and autoplay recovery. Replaying does not duplicate the transcript or playback acknowledgement. Seeking, muting or speeding up an unfinished order readback invalidates it and requires a fresh complete readback. [Updated browser evidence](results/stage9_transport_browser_verification.json) covers these cases and both Balaji screenshot turns; [real-server audio evidence](results/stage9_audio_delivery.json) confirms non-silent Kokoro output. The user confirmed that assistant speech is audible after refreshing; full microphone/pronunciation acceptance remains incomplete.

Stage 9 adds a shared-database integration demonstration, a read-only laptop preflight, reproducible commercial/capacity arithmetic, an implemented evaluator brief, a demo/recovery runbook and a verified source bundle. **Initial user microphone review has begun; full speech/pronunciation acceptance is incomplete. Hindi quality and latency remain open; this is not a production release.** Stages 1–8 keep their feature flags and earlier evidence; the first review fixes are described above.

Start with [EVALUATOR_BRIEF.md](EVALUATOR_BRIEF.md) for the implemented architecture, business decisions, measured evidence, limitations and production roadmap. [DEMO_RUNBOOK.md](DEMO_RUNBOOK.md) covers startup, independent fixture resets, the deferred human review and recovery. The original V5 plan and V2 planning brief remain unchanged.

```powershell
.venv/Scripts/python.exe -m scripts.verify_stage9
.venv/Scripts/python.exe -m scripts.integration_demo
.venv/Scripts/python.exe -m scripts.commercial_model
.venv/Scripts/python.exe -m scripts.preflight
.venv/Scripts/python.exe -m scripts.package_submission
```

The [cumulative gate](results/stage9_verification.json) passes **452 tests**, with no failures or skips, including earlier components and all **19 supplied text scenarios**. Live-model dialogue evaluation is reported separately, including a [five-turn callback rescheduling conversation](results/stage9_callback_conversation_probe.json) that rejects one appointment, proposes another and confirms it without granting current-call permission. The [integration evidence](results/stage9_integration.json) uses one disposable SQLite database across four calls and recreated controllers: one corrected 15-unit P001 order for **₹2,640**, exact stock reconciliation, confirmed preference recall, own reserved-order history, blocked foreign/inbound writes, safe out-of-stock escalation and preserved DNC. The configured runtime database is never opened by this demo. Counts describe fixed fixtures, not measured sales conversion.

The [real-model probe](results/stage9_local_model_smoke.json) passed 12 synthesized-English turns through local STT/LLM/TTS and the actual application WebSocket handler before the first microphone-review fixes, including the corrected order and separate inbound recall/price/write-denial flow. It uses an ASGI client, simulated playback acknowledgements and no microphone. Mixed cold/warm median processing time was **7.19 s**; peak combined Python/server RSS **5.05 GiB**, minimum available system RAM **1.79 GiB**, whole-system VRAM **3,636/6,144 MiB**, sampled once per second. Different fixtures prevent a controlled latency comparison with Stage 4. This evidence does not validate human pronunciation, Hindi or live browser speech quality. Earlier 21 synthetic-audio browser checks are retained; the separate updated browser evidence covers the identity/audio-player fixes.

The [commercial model](results/stage9_commercial_model.json) reproduces the plan's hypothetical **₹13 AI / ₹46.61 human cost per order** and **5,000 peak concurrent sessions** example. These are assumptions and formula outputs, not provider quotes, demonstrated savings or laptop capacity. All inference remains local; paid API requests remain **zero**. No model download, Kaggle compute or new dependency is added by this stage.

### Stage 9 decisions and artifact boundaries

| Decision | Benefit | Trade-off |
|---|---|---|
| Integration check uses the scheduled production controller over one disposable database | Confirms memory, orders, inbound reads and contact rules coexist without resetting state | Typed rule interpretation and simulated playback are not human voice acceptance |
| Preflight checks dependencies, weight presence/size and optionally loopback health without inference | Diagnoses setup without opening a microphone, downloading or warming models | Presence/size is not model integrity or GPU/voice quality validation |
| Packaging requires a passing gate matching the current implementation fingerprint | Changed code cannot reuse stale passing evidence; every bundled file has a checksum | Code, config or dependency changes require another cumulative verification |
| Allowlisted source/evidence ZIP, deterministic for identical input bytes | Small inspectable handoff, excluding runtime state, weights and secrets | Fresh machines must install pinned packages and explicitly download models |
| Preserve the planning brief and write a separate implemented brief | Planned and measured claims stay distinct | Evaluators should read the implemented brief first |

The ZIP is generated at **runtime/submission/marico_source.zip**; [package evidence](results/stage9_package.json) records its SHA256 and size, and its `MANIFEST.json` records file hashes. It is ignored by Git because it is reproducible. [Preflight evidence](results/stage9_preflight.json) is machine-specific; an operational pass does not remove the human acceptance hold. CI performs the cumulative tests, shared-database integration, commercial arithmetic, retained demos and source-bundle integrity check; it does not run local speech models. Optional local real-model probe: start the existing LLM server, then run `scripts.smoke_release_models`.

The earlier-stage sections below retain historical local decisions and diagnostic fixtures. The current cloud migration status is stated at the top of this file.

## Stage 8 — retailer-initiated read-only assistance retained

Stage 8 adds an inbound call mode using the existing local voice pipeline and session controller. A retailer can check product billing prices, mapped distributor availability and their own recorded purchases. **Orders, retailer-stock updates, callbacks and preference changes are disabled in this mode.** Outbound selling and Stage 7 confirmed preference memory remain available in the outbound mode. **Your microphone/pronunciation review remains deferred**, and the Stage 4 Hindi/latency gaps remain open.

### Use Stage 8

Run the same browser product described below. Select **Inbound assistance · read only**, choose a **simulated retailer account**, then **Start assistance call**. Confirm identity and permission with the microphone. Try “What is the price of P001?”, “Price of Parachute” followed by “500 ml”, “My purchase history P013”, or “What is my stock of P001?”. Exact numbers come from scoped SQL, not generated prose. English/Hindi remain candidate voices; selecting inbound does not verify additional languages.

The assistance card shows billing price per selling unit, mapped distributor availability and the source inventory date. Shop stock is explicitly **unknown**, with no reported quantity/date: distributor inventory and captured reservations do not establish what is on the retailer's shelves. Missing purchase history is also unknown, not zero. Historical rows are labelled **supplied purchase summaries**, rather than a full sequence of sales baskets. Prototype orders appear separately as **captured reservations, not delivery**. Queries show at most three recent records, and ambiguous product/pack requests require clarification.

### Stage 8 architecture decisions

| Decision | Benefit | Limitation / tradeoff |
| --- | --- | --- |
| One-use server-issued account session bound to a fixed simulated retailer | Spoken IDs, names or model hints cannot change account ownership; credentials are hashed at rest and excluded from model context | The local account selector emulates sign-in. It is not production authentication; five fixed demo accounts are available |
| Server-owned `inbound_assistance` session mode with write guards in the order engine and business tools | A model-proposed order or forged confirmation cannot turn an inquiry into a write | Inbound ordering, repeat orders and stock updates are deferred; use the established outbound order flow |
| Shared controller, voice models, WebSocket and single-call lease | No additional weights, model residency, API, training or infrastructure | Existing local speech accuracy and latency limitations still apply |
| State-aware local model interprets every live query; scoped SQL supplies answers | Natural inquiry wording shares the same conversation model as outbound calls | Additional local inference; missing shop stock remains unknown and inbound writes remain disabled |
| Separate incoming calls from outbound eligibility and attempt accounting | A retailer with an outbound opt-out can voluntarily ask a question without restoring outbound permission | Inbound is a distinct explicit call action, never an automatic workaround for a blocked outbound call |

The browser obtains an opaque account credential from an exact-same-origin POST and supplies it only in the inbound WebSocket start frame. The backend derives the retailer/distributor from that credential, consumes it atomically with session creation and never accepts a spoken retailer ID as authority. `inbound_policy.account_minutes` defaults to **10 minutes on the simulation clock** for an unused credential; this is a prototype assumption. One credential opens one call, including under concurrent claims. Account credentials and conversation tokens are not placed in URLs, transcripts, local storage or model context.

Do-not-call, window, attempt-limit and callback checks remain unchanged for outbound starts. Incoming queries require a fresh account session, identity and permission, but do not require an outbound calling window or consume an outbound attempt. The Sharma Traders demo account illustrates voluntary inbound access while its DNC flag remains set. An incoming permission decline does not create an outbound refusal cooldown. Existing opt-outs still take effect immediately; explicit complaints/human requests can create the existing simulated handoff ticket. Read-only here governs orders, inventory, callbacks and preference edits; session, audit, opt-out and handoff records still have their normal lifecycle.

The additive Stage 8 migration preserves existing orders, stock, memories and sessions; existing sessions default to outbound. Incoming sessions are excluded from legacy outbound-attempt backfill. Neither the browser nor the model can change a session's mode. `features.inbound` enables the extension; disabling it blocks new inbound account sessions and inquiry handling without removing saved data. Core write guards continue to reject writes from an already-created inbound session. `features.stock_updates` remains **false**; no retailer-stock table or update pipeline is claimed.

### Stage 8 evidence

The [cumulative verification](results/stage8_verification.json) passes **353 tests** with no failures or skips, retaining all earlier stages and **19/19 supplied text scenarios**. Inbound cases cover account/session scoping, nonce expiry/single use/concurrent claim, transaction rollback, unknown schemas, identity/permission, product/pack ambiguity, Set Wet brand recognition, current distributor balance, dated own records/reservations, read-only guards, feature-off behavior, DNC/window separation, outbound-ledger isolation, exact-origin checks and the shared call lease. The [typed inbound demonstration](results/stage8_inbound_demo.json) serves a DNC retailer's queries, rejects another retailer's records and write requests, and leaves outbound DNC, distributor stock, orders and attempt counts intact.

The [real Edge inbound probe](results/stage8_browser_verification.json) passes **12 checks** using a synthetic microphone, fake STT/TTS and muted output. It exercises the read-only account-bound UI outside outbound windows, identity/permission, catalogue/history/unknown stock, privacy denial, blocked writes, Hindi candidate templates, mobile layout and Escape during pending account selection. The [earlier browser regression](results/stage8_transport_browser_verification.json) passes **9 checks**, including interrupted readback and the corrected **INR 2,640.00** outbound order. These probes do not establish live-model, microphone or human pronunciation accuracy. Earlier checkpoint evidence is preserved.

Screenshots: [inbound price and availability](results/stage8_inbound_price.png), [unknown shop stock](results/stage8_shop_stock_unknown.png), [mobile inbound](results/stage8_inbound_mobile.png).

```powershell
.venv/Scripts/python.exe -m scripts.verify_stage8
.venv/Scripts/python.exe -m scripts.inbound_demo
.venv/Scripts/python.exe -m scripts.verify_inbound_browser
.venv/Scripts/python.exe -m scripts.verify_browser --stage 8
```

CI runs cumulative model-free tests, the typed inbound/recall demos, the CPU policy audit and earlier order/conversation demos. Browser probes use the existing optional browser dependencies and installed Edge. **Stage 8 adds no dependencies, paid API requests, model downloads or Kaggle workload.** SQL/account handling runs on the local CPU.

## Stage 7 — confirmed cross-call preference memory retained

Stage 7 adds one confirmed live preference: **brief or normal replies**, remembered across independent calls. The browser, local speech pipeline, contact rules, recommendations and transactional order safeguards are retained. **Your microphone/pronunciation tests remain deferred**, and the Stage 4 Hindi/latency gaps remain open. Stage 8 now adds the read-only inbound assistance described above.

### Use and verify Stage 7

After identity and permission, say **“Keep replies short”**, **“I prefer short replies”** or **“Use normal replies”**. Hindi examples are **“जवाब छोटे रखें”** and **“सामान्य जवाब दें”**. The assistant asks whether to remember the preference for future calls. A separate **“yes”** / **“हाँ याद रखें”** saves it; **“no”** declines only that preference. The browser shows an unconfirmed proposal separately from the remembered fact, then displays its confirmation date and recall expiry. Supported phrasing is deliberately bounded; mixed requests and unsupported facts require clarification.

On a later independent call, after fresh identity and permission, the assistant naturally recalls the preference and the desk marks it **From previous call**. Brief style shortens selected routine prompts; normal style restores their baseline wording. Existing short speech prompts remain in use for latency. **Full order readbacks, quantities, prices, confirmation rules and safety explanations are never truncated by the preference.** The preference cannot fill a missing quantity or authorise an order. Changing it while awaiting order confirmation invalidates that readback; the subsequent yes confirms only the preference. An order then needs a fresh complete readback and fresh explicit assent.

To demonstrate recall in the browser, keep the same server/database and use a specifically agreed callback, or retain the database and deliberately advance the simulation clock for the next eligible call. Restarting `serve --temporary` starts a new database and loses that temporary run's preferences. Normal persistent startup preserves memory, orders, stock and contact attempts; memory never bypasses the Stage 6 contact rules. The automated demonstration below recreates controllers between calls over the same disposable database and advances only to consented callback appointments.

| Decision | Benefit | Limitation / tradeoff |
| --- | --- | --- |
| One typed `response_style` enum, confirmed through live tools | A useful recall example with no API, training, embeddings or extra model call | Calling-window/language/event memory and post-call extraction are deferred; DNC, SKU rejection, callbacks and complaints retain their existing dedicated records |
| Anchored English/Hindi phrase matching plus separate bounded assent | A model cannot invent or confirm a preference; combined commands and arbitrary instructions are not stored as facts | Fewer paraphrases are accepted; unsupported requests need a repeat |
| Additive SQLite proposals and versioned facts, linked to source/confirmation session turns | Survives restart; deduplicates unchanged values; confirmation, supersession and audit write together | Concurrent changes reject a stale proposal and require a fresh request |
| One enum fact in model context; recall only after identity and permission | No past quotations or raw conversation-memory injection; a small addition to context | Recall is scoped to one retailer and one preference type |

`features.memory` enables the module in `config.json`. `memory_policy` sets **90 days of recall eligibility** and a **10-minute confirmation proposal lifetime**, using the simulation clock; these are configurable prototype assumptions. Expired facts are excluded from recall rather than erased from local audit history. Reconfirming an unchanged active value creates no duplicate fact and does not extend its expiry. A changed or expired preference gets a new version, and the previous version is superseded. Outstanding callbacks/complaints remain durable separate records.

Memory stores only a whitelisted enum plus source IDs, version, status and timestamps. Its source is checked against the current reliable retailer turn's hash; unconfirmed proposals never become context facts. The model receives at most `{"response_style":"short"}` or `{"response_style":"normal"}`, far below the 200-token memory budget. Stop, interruption, uncertain speech, a different request, failed proposal TTS, end and disconnect invalidate an unfinished proposal. Stopping after an already explicit confirmation preserves the confirmed fact. Disabling memory stops new memory use/writes while leaving order/privacy protections intact.

### Stage 7 evidence

The [cumulative gate](results/stage7_verification.json) passes **327 tests**, retaining all earlier tests and **19/19 supplied text scenarios**, and adding source validation, two-call recall/change, identity/permission isolation, enum boundaries, Hindi assent, expiry/deduplication, concurrency, rollback, feature-off behavior and interrupted-proposal safeguards. The [typed demonstration](results/stage7_memory_demo.json) uses **three independent calls with controller recreation**, recalls brief replies, confirms normal replies, and recalls the newer version on a third agreed callback. It creates no orders and does not reset the database between calls.

The [Edge memory probe](results/stage7_browser_verification.json) uses real browser controls with a **synthetic microphone, fake STT/TTS and muted output**. It verifies persistence across an application restart, permission-gated recall, another retailer's isolation, complete readback under brief style, preference confirmation separated from order confirmation, and a fresh readback followed by a captured **INR 1,760.00** order. The [browser regression](results/stage7_transport_browser_verification.json) separately repeats the earlier transport, interruption and corrected-order safeguards. Existing voice trade-up output now preserves the explicit alternative wording instead of turning it into an additional-item offer. These checks establish integration behavior, not microphone or language accuracy.

Screenshots: [confirmed preference](results/stage7_confirmed_preference.png), [recall after restart](results/stage7_recall.png), [changed preference](results/stage7_changed_preference.png).

```powershell
.venv/Scripts/python.exe -m scripts.verify_stage7
.venv/Scripts/python.exe -m scripts.memory_demo
.venv/Scripts/python.exe -m scripts.verify_memory_browser
.venv/Scripts/python.exe -m scripts.verify_browser --stage 7
```

Browser probes use the existing optional browser dependencies and installed Edge. CI runs the cumulative model-free gate, the typed recall demonstration, CPU policy audit and existing order/conversation demos. **Stage 7 adds no dependencies, API charges, GPU work or Kaggle workload.** Earlier checkpoint evidence is preserved. Human speech review and verified language coverage remain unchanged.

## Stage 6 — CPU recommendations and contact scheduling retained

Stage 6 added scoped replenishment estimates, evidence explanations and a contact queue to the existing browser voice desk. It preserves the order controller, exact confirmation gate, push-to-talk and Stop/End controls. **Your hands-on microphone/pronunciation tests are deferred at your request.** Stage 4 Hindi/latency gaps remain open. Stages 7/8 now add the confirmed response-style memory and read-only inbound assistance described above.

### Stage 6 behavior and architecture decisions

After identity and permission, the desk shows at most two replenishment estimates with expandable purchase facts. Asking “what should I buy?” speaks those estimates and asks about current need. Estimates never enter the cart automatically; even “yes” cannot supply a missing product quantity. Only the retailer's explicit request builds a draft. Price, stock, full readback, corrections and explicit confirmation retain their existing guards.

| Decision | Benefit | Limitation / tradeoff |
| --- | --- | --- |
| CPU SQL and arithmetic; rounded mean of the last two quantities, half-up, bounded by MOQ and available stock | Reproducible, explainable, no new dependencies, API cost or GPU workload | A purchase-size estimate, not a demand forecast or measured retailer inventory |
| Separate retailer and SKU urgency | Retailer queue uses days since its **most recent** order / retailer cadence; SKU pitches use days / implied interval `30 × last quantity / monthly quantity` | Cadence and monthly summaries are proxies; they do not establish a stockout |
| Two primary suggestions; typical order value as a soft guide | Shorter pitches and visible priorities without limiting the retailer's requested basket | No basket optimiser; a retailer may request more or different items |
| Own history and supplied cross-sell hints; one contextual offer, with SKU rejection cooldown | No raw peer records or unsupported popularity claims; an unavailable hint produces no forced replacement | No peer fallback. Synthetic purchase summaries do not establish sequential basket affinity |
| Code-owned call admission and an additive attempt ledger | Window, DNC, language, cooldown and callback claims are checked in the same transaction that opens the session; concurrent claims cannot duplicate an appointment | Attempts measure simulator call starts, not telephone connection or delivery |
| Historical mean remains the production quantity rule | Avoids tuning invented demand or economic costs | The offline scenario sensitivity is illustrative only and is not a deployed optimisation feature |

Low/base/high scenarios are the smaller recent quantity / rounded mean / maximum of the recent quantities, mean and source monthly quantity. They are **not confidence bounds**. Missing monthly evidence yields unknown SKU urgency. Captured reservations can update recent purchase-size evidence; they are labelled as reservations, never delivery or sell-through. Future-dated purchase records are excluded. Every emitted reason and calculated quantity/urgency/total is checked against its evidence before returning a recommendation. The model receives only the two small recommendation records and its existing scoped context; it never controls admission or ordering rules. A 200 ml → 500 ml trade-up is offered as an alternative: replacing it requires an explicit removal of P002 followed by the requested P001 quantity. Keeping both requires an explicit “keep both packs”; accepting a suggestion never silently creates both lines.

The operator queue ranks eligible agreed callbacks first, then retailer urgency, elapsed days and retailer ID. It never starts calls automatically. **Verified preferred-language eligibility remains 0/100** because no voice language has passed human review. The four existing English/Hindi candidate demo contacts are explicit manual exceptions for testing; they still obey DNC, calling windows and contact limits. An agreed callback outside the normal window requires recorded consent and the configured rule, then permits one attempted dispatch. A claimed callback is not a claim that the retailer answered.

`config.json` records configurable **prototype assumptions**, not Marico policy: 24 hours between unrequested calls, at most two attempts in rolling seven days before another unrequested call, seven days after refusal and 30 days before recommending a rejected SKU again. Due specifically agreed callbacks can override attempt/refusal limits for that appointment; DNC always wins. Callback and legacy attempts count conservatively when deciding whether another unrequested call is allowed. Recent captured orders also suppress unrequested contact for 24 hours. Windows use an inclusive start and exclusive end. Ratios below one reduce priority without making a contact categorically ineligible.

The actual browser factory enables these checks. Earlier text/file/microphone diagnostics retain isolated scheduling-free call loops so that repeated regression cases remain reproducible; they are not the contact-dispatch path. Migration preserves existing stock/orders and counts saved sessions conservatively as legacy attempts. With the frozen simulation clock, a saved call can make that contact unavailable on restart. Use `serve --temporary` for a separate fresh demo, or deliberately advance the configured simulation time; do not reset a persistent order database to bypass limits.

### Stage 6 evidence

The [cumulative gate](results/stage6_verification.json) passes **295 tests**, including all **19 supplied text scenarios**, with the workbook, challenge, V5 plan and evaluator brief unchanged. New cases cover evidence/privacy, unknown data, stock/MOQ bounds, explicit quantity precedence, captured reservations, trade-up alternatives, rejection expiry, rolling limits, refusal/recent-order suppression, window boundaries, migration, rollback and concurrent session/callback admission.

The [CPU source audit](results/stage6_policy_report.json) checks 920 in-stock retailer/SKU records: **4,374 / 4,374 supported reason codes**, zero unsupported calculated numeric fields. This is explanation consistency, not demand-forecast accuracy. It reproduces the distinction between 739 rows flagged by the old SKU-days/retailer-cadence formula, 21 retailers due by their latest-order cadence and 509 SKU implied-interval proxies. Under explicitly assumed three-point weights, cost ratios 0.5, 1 and 2 all selected the baseline quantity; there is no measured improvement to claim, so asymmetric costs stay out of the product.

The [Stage 6 Edge check](results/stage6_browser_verification.json) exercises real page controls and fake speech through the scheduling-enabled controller: permission-gated estimates, no automatic cart mutation, refreshed contact limits, and one due outside-window callback. The [browser regression](results/stage6_transport_browser_verification.json) separately repeats existing audio/control/order safeguards with scheduling disabled for isolated repeated calls. Both use a synthetic microphone, fake STT/TTS and muted output. They do not replace your deferred microphone/pronunciation review or establish new live-model accuracy. Screenshots: [estimates](results/stage6_recommendations.png), [contact queue](results/stage6_contact_queue.png), [confirmed order](results/stage6_confirmed.png).

```powershell
.venv/Scripts/python.exe -m scripts.verify_stage6
.venv/Scripts/python.exe -m scripts.policy_report
.venv/Scripts/python.exe -m scripts.verify_policy_browser
.venv/Scripts/python.exe -m scripts.verify_browser --stage 6
```

Browser probes require the optional `requirements-browser.txt` packages and installed Edge. CI runs the cumulative model-free gate, CPU policy audit and existing typed demos. Stage 6 uses **₹0 APIs**, no training, and no Kaggle workload; its SQL and arithmetic fit the local CPU. Earlier stage evidence is preserved.

### Run the browser product

After the model setup below, run these in separate PowerShell terminals:

```powershell
.venv/Scripts/python.exe -m scripts.start_llm
```

```powershell
.venv/Scripts/python.exe -m scripts.serve --temporary
```

Open **http://127.0.0.1:8000** in current Edge or Chrome. `--temporary` uses a fresh disposable database for that server run, leaving saved runtime orders, preferences and stock untouched. Restarting that temporary server gives fresh fixtures. Omit `--temporary` to retain data in the configured database. Import remains non-destructive; starting the server does not reset saved stock. `--port 8001` selects another loopback port.

Choose a server-provided demo retailer and an English/Hindi candidate voice, then **Start call**. Hold the microphone button while speaking; release to send. A focused mic button also supports holding Space or Enter. Microphone permission is requested only when recording. Use headphones. Recordings stop at 28 seconds; malformed, shorter-than-50-ms or over-30-second audio is rejected. The browser AudioWorklet captures audio and converts it to mono PCM16 at 16 kHz; no raw recordings are retained by the application. Transcripts are displayed in the page; conversation state and business audit records use the selected local database.

**Stop** or Escape silences playback immediately, discards any recording and invalidates a pending readback. If local inference is already running, the page waits for it to drain and drops its late reply before allowing another recording. Threads are not force-killed. A complete fresh readback and fresh explicit assent are required after interruption. **End call** or disconnect closes the session after in-flight work drains. Stopping speech cannot undo an order that was already explicitly confirmed and committed; the authoritative receipt remains visible. Autoplay blocking exposes a Play reply button. Playback failures cannot unlock confirmation. Natural completion comes from the media element's `ended` event, never a timer or an audio-generation acknowledgement.

There is no typed chat or manual “mark played” shortcut in the browser. Source-contact selection is an operator-controlled simulation; spoken names/IDs cannot change the session's retailer. The page shows all ten workbook languages and their retailer counts. English/Hindi remain candidates, the other languages are not installed, and reviewed preferred-language coverage stays **0/100** until actual review. This browser stage does not extend language-model coverage.

### Stage 5 decisions and verification

- **One process, one active call, shared model instances:** fits the laptop and keeps ownership clear. A second tab cannot start a concurrent call. Throughput is deliberately limited; do not launch multiple workers for this simulator.
- **One utterance per upload over one WebSocket:** avoids streaming infrastructure and lets control events continue during inference. Replies remain buffered WAV audio, so the Stage 4 latency limitations still apply. Automatic hands-free barge-in is deferred.
- **Keep the existing controller authoritative:** the client cannot set a retailer token, price, stock or cart directly. Server-bound audio IDs, summary versions and playback generations reject stale events. This is localhost demo protection with exact Origin/Host checks, not production authentication or proof that a human listened.

The cumulative [Stage 5 regression evidence](results/stage5_verification.json) covers all earlier components plus transport isolation, malformed controls/audio, cancelled inference, disconnects, TTS failure and preservation of a receipt committed before a stop. The [real Edge automation](results/stage5_browser_verification.json) exercises the actual DOM, AudioWorklet/PCM upload, keyboard/pointer recording, interrupted audio, blocked autoplay, microphone denial, grounded draft, complete readback and corrected INR 2,640 order. It uses a **synthetic browser microphone, fake STT/TTS and the diagnostic rule controller**; output is muted, and it is not a language accuracy or human intelligibility test. Screenshots: [desktop](results/stage5_desktop.png), [confirmed order](results/stage5_confirmed.png), [mobile](results/stage5_mobile.png).

The separate [local-model probe](results/stage5_local_model_smoke.json) passed using real faster-whisper, Qwen and Kokoro through the same WebSocket handlers. Synthesized English identity, permission and order utterances produced the expected controller states and a ten-pack P001 draft at INR 1,760.00. Its client playback acknowledgements are explicitly simulated. It is separate from real-browser automation and from your deferred human review.

```powershell
.venv/Scripts/python.exe -m scripts.verify_stage5
# Optional browser tooling, separate from the speech runtime:
uv pip install --python .venv/Scripts/python.exe --cache-dir .cache/uv -r requirements-browser.txt
.venv/Scripts/python.exe -m scripts.verify_browser
# With the local LLM server running:
.venv/Scripts/python.exe -m scripts.smoke_browser_models
```

`verify_browser` uses installed Edge (or `--channel chrome`); no browser download is required on this laptop. All probes use disposable databases. CI runs cumulative model-free tests and typed demos, without speech weights, microphone access or browser downloads. Stage 4 benchmark artifacts are preserved.

## Stage 4 — local speech baseline and pending review

The optional runtime uses Qwen3-4B-Instruct-2507 Q4_K_M through a loopback-only llama.cpp server on the RTX 3060, faster-whisper small CPU INT8, and Kokoro-82M CPU with English/Hindi voice candidates. The business controller continues to own catalogue facts, quantities, permissions and order commitment. No paid API, remote inference, training or Kaggle runtime is required.

Model downloads are explicit, resumable and checked against pinned source hashes. Calls run offline; missing files fail with a setup error. Weights, binaries, caches, audio and session databases stay out of git. See [the model manifest](results/stage4_model_manifest.json), [live smoke evidence](results/stage4_voice_smoke.json), and [cumulative regression evidence](results/stage4_verification.json).

### Set up and run on the Windows laptop

Use the Stage 1 environment instructions below first. Allow several GB of disk space for the models, extracted CUDA runtime, CPU packages and setup cache. The preset uses eight CPU speech threads, four LLM CPU threads, one LLM session, 4,096 context tokens and GPU offload; it does not install a CUDA PyTorch build.

```powershell
uv --cache-dir .cache/uv pip install --python .venv/Scripts/python.exe --index-strategy unsafe-best-match -r requirements-voice.lock.txt
.venv/Scripts/python.exe -m scripts.download_models
.venv/Scripts/python.exe -m scripts.start_llm
```

Keep that terminal running. In another terminal:

```powershell
.venv/Scripts/python.exe -m scripts.voice_chat
# Or use the same real LLM with typed input:
.venv/Scripts/python.exe -m scripts.chat --interpreter local
```

For a hidden background server, use `scripts.start_llm --background`; `scripts.start_llm --stop` checks the recorded process belongs to this workspace before stopping it. Logs and the PID stay under `runtime/`.

The file voice console accepts **mono PCM16 WAV at 16 kHz, at most 30 seconds**, and writes the assistant reply to `runtime/voice_reply.wav` at 24 kHz. It starts a simulated call for TEST-0063 and persists orders in the configured database. `/stop` invalidates the current summary; `/played` explicitly **simulates** playback completion. Generating an audio file never unlocks confirmation. The separate microphone check below uses real audio-device completion; browser integration remains Stage 5.

### Manual Stage 4 microphone and pronunciation check

With the local LLM server running, use headphones and run:

```powershell
.venv/Scripts/python.exe -m scripts.microphone_check --devices
.venv/Scripts/python.exe -m scripts.microphone_check --language English
.venv/Scripts/python.exe -m scripts.microphone_check --language Hindi
```

Device listing does not open the microphone. During a call, Enter explicitly starts an eight-second recording; speak after the recording message. `--seconds 5` changes the recording window. Escape discards a recording or interrupts playback; Ctrl+C or `/quit` exits. This is push-to-talk testing, without automatic barge-in. Audio is resampled from the default input device's native rate; no raw audio is stored or uploaded. Transcripts, responses and timings are saved to `runtime/microphone_check_<language>.json`. Each run uses a disposable database and cannot change configured runtime stock or orders.

Test identity and permission, request ten Parachute Coconut Oil 500 ml packs, request a readback, interrupt it with Escape, and attempt an early confirmation. No order should be captured. Change to fifteen packs, request a fresh full readback, wait for natural playback completion, then explicitly confirm. The corrected order should total **INR 2,640.00**. Check the spoken product, pack, quantity, unit price and total against the displayed summary. Also try a missing quantity, a box-unit request and an opt-out. Review Hindi pronunciation with a competent speaker; synthetic self-transcription is insufficient evidence.

Only successful audio-device completion unlocks the versioned summary gate. An interruption, output failure or buffer underflow invalidates that summary. The runner and device detection have been checked without recording ambient audio; real microphone accuracy and intelligibility remain pending. Running this command does not automatically mark any language verified.

To run the separate laptop benchmark and lightweight regression gate:

```powershell
.venv/Scripts/python.exe -m scripts.voice_smoke --output results/stage4_voice_smoke_improved.json
.venv/Scripts/python.exe -m scripts.verify_stage4
```

The live smoke test uses synthesized input fixtures and a disposable database. It records cold voice loading, ten warm STT → real LLM → business controller → complete WAV turns, confidence diagnostics, critical SKU/quantity matches, and combined process/system memory samples. Its order demonstrations use simulated playback completion. These measurements do **not** establish microphone accuracy, noise robustness, human-approved pronunciation, or the full 19-scenario voice evaluation. The verified voice-language list remains empty pending that review. CI runs all contracts with fake speech providers and downloads no models.

### Measured local baseline

The original checkpoint uses ten independent calls: five English and five Hindi requests for P001 with varied quantities. Identity/permission setup is typed for those timed cases; separate order demonstrations use synthesized speech throughout. Its evidence is retained unchanged in `results/stage4_voice_smoke.json`.

| Candidate | SKU + quantity matches | Median response | p95 response | Separate spoken order demo |
|---|---:|---:|---:|---|
| English | 5/5 | 8.52 s | 8.77 s | Captured INR 1,760 order after simulated playback completion |
| Hindi | 0/5 | 19.72 s | 20.59 s | Failed identity transcription; no order placed |

Across ten turns, median was **8.77 s**, p95 **20.59 s**. New-process speech loading plus first synthesis/transcription took **25.94 s**, with the LLM server already loaded. Peak combined Python/server RSS was **4.96 GiB**, minimum available system RAM **2.59 GiB**, and peak whole-system VRAM **3,629 MiB / 6,144 MiB**, sampled once per second. This establishes hardware fit and a zero-API baseline, but **misses the planned latency targets**. Hindi pack-size and assent recognition remain blocking gaps. Neither language has passed human microphone/pronunciation review.

An initial intent prompt yielded only 1/10 field matches. Explicit action definitions/examples fixed the tested English requests; those failed runs are retained separately as diagnostic history. Long clarification audio contributes to Hindi latency. [CPU TTS tuning](results/stage4_tts_tuning.json) found four threads faster than one or two for the tested phrase. Further work should prioritise speech quality, shorter clarification prompts, and time to first playable audio before adding extensions.

Runtime sources: [llama.cpp](https://github.com/ggml-org/llama.cpp/releases/tag/b13045), [Qwen quantization](https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF), [faster-whisper](https://github.com/SYSTRAN/faster-whisper), [Kokoro](https://huggingface.co/hexgrad/Kokoro-82M), and [bundled Windows espeak loader](https://github.com/thewh1teagle/espeakng-loader). English phonemization uses the pinned small spaCy resource. PyAV is pinned to 15.1.0 because the newer decoder removed an API required by the selected Whisper implementation.

### Stage 4 local fixes and follow-up measurement

The local-only follow-up adds exact Hindi number/paise pronunciation using pinned [AI4Bharat indic-numtowords](https://github.com/AI4Bharat/indic-numtowords), full product/unit presentation aliases, shorter clarification speech, and separate identity, permission and order-assent phrases. Identity or permission phrases cannot authorize an order. No fuzzy quantity repair, confidence relaxation or inferred box conversion is used. Parser fixes preserve `500, मिलीलीटर`, `1L`, Hindi sentence punctuation and combining marks without turning the imperative ending of `भेज़्दो` into quantity two. Complete order readbacks retain all facts.

The [follow-up evidence](results/stage4_voice_smoke_improved.json) uses the same ten request prompts and the same LLM/STT/TTS model weights as the original checkpoint. Synthetic input WAVs are regenerated and their hashes recorded; laptop load is not controlled. This is a small diagnostic comparison, not a microphone accuracy estimate or a controlled attribution of each change's effect.

| Candidate | SKU + quantity matches | Median response | p95 response | Spoken order demo |
|---|---:|---:|---:|---|
| English | 5/5 | 9.22 s | 11.28 s | Captured after simulated completion |
| Hindi | 3/5 | 11.92 s | 12.41 s | Identity transcription still failed; no order |

The follow-up achieved **8/10** field matches, versus 5/10 originally. Across ten turns, median was **10.29 s**, p95 **12.41 s**; cold voice load plus first synthesis/transcription was **32.26 s**, with the LLM already loaded. Peak combined process RSS was **4.67 GiB**, minimum system available RAM **2.28 GiB**, and sampled whole-system VRAM **3,566 / 6,144 MiB**. Hindi median latency improved in this run; English and aggregate median latency increased. The mixed success/clarification samples have different reply lengths and cannot establish a general speedup. Latency targets and Hindi end-to-end acceptance remain unmet.

Local decisions and tradeoffs:

- **Eight speech CPU threads:** the paired [CPU probe](results/stage4_speech_probe.json) was faster than four on this 8-core/16-thread laptop. This uses more CPU; the complete follow-up did not improve English response latency.
- **Keep Hindi `hf_alpha` and beam size three:** three additional small Kokoro voice packs performed worse in the probe. The [same-audio decode probe](results/stage4_decoding_probe.json) found beam one unreliable on additional Hindi pack fields. These remain diagnostic observations; the selected voice still needs human review. Optional voice packs can be reproduced with `scripts.download_models --extra-hindi-voices`.
- **Exact written Hindi numbers and bounded assent:** these improve clarity and preserve monetary facts, at the cost of rejecting unsupported or misheard phrases. Rejection/clarification is retained where the recording does not establish the critical field. The [rendering probe](results/stage4_hindi_rendering_probe.json) is separate from the complete benchmark.

The candidate [Piper Hindi voice's model card](https://huggingface.co/rhasspy/piper-voices/blob/main/hi/hi_IN/priyamvada/medium/MODEL_CARD) identifies a non-commercial dataset licence; it was not installed as a replacement. No Groq account/key is available, and API comparison is deferred per the user's local-only instruction. No paid or remote inference requests were made. Human microphone, pronunciation, code-switching and the required voice exception/correction scenarios remain open Stage 4 gates while Stage 5 integration is used.

## Stage 3 — text conversation controller retained

Stage 3 adds a persistent controller over the unchanged order-commit safeguards. It handles identity/permission, product/pack/quantity clarification, callbacks with separately confirmed future IST times, complaints, human requests, refusals, do-not-call, market insights, own-history enquiries, and one stock-aware cross-sell based on the supplied retailer hint. An opt-out cancels pending callbacks; it applies immediately without requiring identity or a second confirmation.

The default text interpreter is a **bounded diagnostic rule parser**, explicitly identified in every response and test report. English/Hindi templates and bounded quantity expressions support reproducible text testing. Stage 3 tested the loopback llama.cpp adapter with mock transport; Stage 4 separately adds live-model evidence. The diagnostic rule results remain separate from AI and speech results.

### Run the text diagnostic

```powershell
.venv/Scripts/python.exe -m scripts.chat
```

This idempotently imports the source and adds the Stage 2/3 runtime tables in the configured local database. A typical interaction is:

```text
yes
yes
Send 10 pieces of Parachute 500 ml
read the order back
Yes, change P001 to 15 pieces
/played
yes
```

`/played` is an **explicitly simulated playback-completion event**, not proof of spoken audio. `/stop` invalidates the current summary. `/state` shows the current controller state and `/quit` exits. Use `--contact TEST-0059` for the unavailable-P001 fixture or `--language Hindi` for Hindi text templates. Separate demo/scenario fixtures reset their data; ordinary interactive runs retain orders and stock.

### Reproduce the checkpoint

```powershell
.venv/Scripts/python.exe -m scripts.chat --demo --output results/stage3_demo.json
.venv/Scripts/python.exe -m scripts.verify_stage3
```

The demo uses a temporary database and leaves the configured database unchanged. The verification report distinguishes the **19 supplied diagnostic-text fixtures** from live-model and voice results. Scenario coverage is extracted from the actual JUnit results and matched to workbook scenario IDs; it is not inferred from test counts.

For later local-model integration, start the configured llama.cpp server separately and run `scripts.chat --interpreter local`. The adapter only accepts loopback HTTP, constrains output to the typed action schema, and fails to clarification when unavailable. It does not silently switch to rules or a remote provider. Model-generated wording is never used for prices, stock or tool-success claims. The application still verifies literal assent, source numbers, product resolution and summary completion.

Turn IDs prevent replaying an addition or callback. If execution is interrupted after a tool write, the retry returns `TURN_UNCERTAIN` with the current draft rather than repeating the action. Operators should inspect/reconcile the draft; this is intentionally a safe partial recovery, not automatic crash repair.

### Remaining scope

Stage 3 itself covers text. Stages 4–8 now supply the local speech runtime, browser microphone/playback integration, contact admission, statistical replenishment, confirmed response-style memory and read-only inbound assistance described above. Production authentication remains later work. Basic calling-window/DNC gates and current-retailer isolation are retained. Threshold-based peer recommendations are not used; no other retailer's raw data is sent to interpretation.

## Stage 2 — transactional order core retained

Stage 2 builds on the validated Stage 1 foundation. It adds persistent, retailer-scoped sessions; exact SKU cart edits; full authoritative summaries; playback/version-bound confirmation; transactional stock reservation; idempotent receipts; and audit evidence. An additive runtime migration preserves the original source schema and data.

The Stage 2 demonstration uses **typed Python inputs and simulated playback-completion events**. It remains an independent regression checkpoint underneath the Stage 3 text controller.

### Initialise and exercise Stage 2

```powershell
.venv/Scripts/python.exe -m scripts.import_workbook
.venv/Scripts/python.exe -m scripts.migrate_orders
.venv/Scripts/python.exe -m scripts.demo_orders --output results/stage2_demo.json
.venv/Scripts/python.exe -m scripts.verify_stage2
```

The demo uses an isolated temporary database. For R063, it changes P001 from 10 to 15 pieces, prepares the full summary, simulates completed playback, explicitly confirms, and retries confirmation. The result is one reserved order for **INR 2,640**, with distributor stock decreasing from 26 to 11. The default database is not modified by the demo.

`OrderEngine` is an internal controller service, not a public model tool. A future browser/voice controller must issue fresh input IDs and pass playback events only from the current session. `ActionProposal(action="confirm")` cannot independently commit an order. Unknown boxes/litres require clarification before canonical sellable-unit input; no conversion is guessed. The English summary template and small English/Hindi assent whitelist are conservative core mechanisms, not verified conversational language support.

Order capture reserves synthetic distributor inventory; it is not shipment or delivery and does not update retailer on-hand stock. Existing stock status/update timestamps retain their source-snapshot meaning; use `available_units` for live available-to-promise checks.

### Regression checkpoints and repository

- `scripts.verify_stage1` retains the original foundation checks.
- `scripts.verify_stage2` retains the Stage 1 + 2 gate; `scripts.verify_stage3` runs the entire current suite.
- `results/stage2_verification.json` and `results/stage2_tests.xml` contain actual local evidence.
- `.github/workflows/tests.yml` runs the cumulative gate and typed demo on pushes to `main` and pull requests. GitHub execution status is separate from local results.
- Repository: [a4Aaaryan/marico-take-home](https://github.com/a4Aaaryan/marico-take-home). Tested stage checkpoints are pushed to `main`.

## Stage 1 — foundation retained

Implemented:

- Project environment with pinned application dependencies and a transitive dependency lock.
- Typed action, session, playback, recommendation, and tool-result contracts.
- Validated settings with a single simulation clock and a **10 December 2026, 3:30 PM IST** soft submission deadline.
- Standard-library XLSX reader that respects sheet relationships, inline/shared strings, and sparse cell coordinates.
- Workbook schema, key, reference, numeric, unit-price, snapshot, and preference checks.
- SQLite data foundation with exact integer-paise prices, constraints, source fingerprint, and atomic import.
- Non-destructive re-import: identical input is a no-op; a different source or schema requires an explicit migration/new database.
- Repeatable regression gate and machine-readable verification artifacts.

The original foundation remains covered by regression tests. Stage 1 originally left extension flags off; the current configuration enables the tested memory and read-only inbound extensions, with stock updates off.

## Setup on Windows PowerShell

Run commands from the project directory. The current environment uses **Python 3.12.0** because it is available on this laptop. V5 proposed Python 3.11; model compatibility will be checked before selecting the voice environment.

```powershell
uv --cache-dir .cache/uv venv .venv --python python --system-site-packages
uv pip install --python .venv/Scripts/python.exe --cache-dir .cache/uv -r requirements.lock.txt
```

The existing virtual environment can see system packages, including a CPU-only PyTorch installation. Stage 1 does not depend on PyTorch or other global model packages. GPU detection by `nvidia-smi` alone does not establish CUDA-enabled inference. Model installation and combined memory tests are a separate checkpoint.

Weights, caches, generated databases, secrets, and audio are excluded from Git. No API credentials are required for Stage 1.

## Profile the workbook

```powershell
.venv/Scripts/python.exe -m scripts.profile_workbook --output results/workbook_profile.json
```

For a different location, pass `--workbook "C:/path/to/input.xlsx"`. The source file is read only.

Verified contents: 100 retailers, 20 SKUs, 1,000 purchase summaries, 200 inventory rows, 100 preferences, and 19 scenarios. The report also records README discrepancies, language distribution, DNC retailers, snapshot alignment, and the workbook SHA-256.

## Initialise the data foundation

```powershell
.venv/Scripts/python.exe -m scripts.import_workbook
```

Defaults come from `config.json`. Relative workbook and database paths resolve against the config file directory, independently of the shell's working directory. You may also pass `--config`, `--workbook`, and `--database` explicitly.

The default database is `runtime/marico.sqlite3`. Repeating this command **does not restore deducted stock or reset changed preferences**. To create an independent fixture database, select a new path:

```powershell
.venv/Scripts/python.exe -m scripts.import_workbook --database runtime/independent_fixture.sqlite3
```

Source inventory is preserved in `source_units`; `available_units` starts at the same value and is reserved for later order processing. Retailer-reported on-hand stock is not inferred or incremented by import.

## Run the regression checkpoint

```powershell
.venv/Scripts/python.exe -m scripts.verify_stage1
```

This runs the foundation tests against temporary databases, records actual test results, and verifies that the workbook, challenge, final plan, and evaluator brief were not changed by verification.

Artifacts:

- `results/workbook_profile.json`: data profile and source fingerprint.
- `results/stage1_verification.json`: checkpoint result, source hashes, and implementation boundary.
- `results/stage1_tests.xml`: actual test-run evidence.
- `results/environment_stage1.json`: Python/package/GPU/disk probe, with voice explicitly unverified.

To run the complete test suite as later components are added:

```powershell
.venv/Scripts/python.exe -m pytest -q
```

Keep this suite passing before and after each integration. Existing foundation tests must remain part of later-stage verification.

## Next checkpoint

Stage 9 supplies automated integration evidence, the implemented evaluator brief, a runbook and reproducible source packaging. User-led microphone/pronunciation acceptance, remaining Hindi/latency work and final submission review remain pending; the user will perform hands-on testing later. Retailer-stock writes and inbound ordering remain deferred. Do not claim final voice acceptance or start another feature stage without the user's direction.
