# Marico AI Retail Relationship Assistant

**Reliability follow-up:** atomic draft receipts distinguish edits from placed orders; failed wording recovers from backend facts without repeating writes. Tickets/market feedback remain separate from call termination and completed orders. Comparisons use batch catalogue reads; approval still requires a fresh exact review and an independent semantic check. A normal successful approval now uses two model requests followed by an authoritative acknowledgement. [23 focused offline checks and a scripted browser journey](results/live_call_recovery_validation.json) passed with zero paid API calls; unscripted multilingual acceptance remains pending. No database migration was required.

**Multilingual update, 9 December:** ten cloud conversation candidates now share one LLM/tool architecture: English, Hindi/Hinglish, Tamil, Telugu, Marathi, Gujarati, Kannada, Malayalam, Bengali and Odia. Initial greetings use retailer preference; temporary switches preserve the account/draft/receipt. Translated financial reviews and re-presented callback/preference questions require fresh approval. Native essential templates, regional all-SKU aliases and original transcript/detection metadata are integrated.

Candidate text+microphone coverage is 95/100 supplied retailers. Assamese (5) is unavailable for a complete spoken pipeline. TTS is off; enabled spoken and human-verified multilingual coverage are both zero. Offline integration checks do not prove live multilingual fluency or pronunciation. Malayalam/Odia need particular voice review because Bulbul v4 has no dedicated personas. Manual demos span available workbook languages; automatic outreach remains disabled. Earlier evidence below describes its dated checkpoint.

**Implemented prototype · 8 December 2026 · Stage 9 integration checkpoint**

The product is a local voice desk for simulated retailer calls. Its strongest feature is grounded order capture: the language model interprets every live conversational turn in context, while application code owns account binding, product/number validation, pricing, stock and transaction authority. Explainable replenishment, confirmed cross-call preferences and retailer-initiated assistance reuse that core.

The browser and business flows are implemented. Initial user microphone review has begun; full speech/pronunciation acceptance remains pending. The first review identified overly rigid identity handling and silent playback at the user's device: natural account-bound identity phrases are now supported, and a visible audio player/replay control exposes playback and volume. Non-silent server speech was verified, and the user subsequently confirmed audible assistant speech after refreshing. This does not establish pronunciation accuracy or complete language acceptance. Hindi transcription and response latency remain known gaps. This checkpoint is a reviewable prototype, not a claim that every challenge requirement has passed voice acceptance. The original [V2 planning brief](MARICO_EVALUATOR_BRIEF_V2.md) is preserved separately.

## Product and architecture

```mermaid
flowchart TD
    A[Manual simulated outbound contact or simulated inbound account] --> B[Browser microphone: hold to talk]
    B --> C[faster-whisper small: CPU INT8]
    C --> D[State-aware dialogue: last question and recent context]
    L[Qwen3 4B Q4: llama.cpp on GPU] --> D
    D --> E[Scoped SQL and CPU recommendation policy]
    E --> F[(SQLite: supplied data, drafts, reservations, outcomes and memory)]
    E --> G[Local conversational wording and protected factual readbacks]
    G --> H[Kokoro 82M: CPU]
    H --> I[Browser audio and visible transcript]
    I --> J[Full readback completion plus fresh explicit assent]
    J --> K[Atomic stock reservation and structured receipt]
```

FastAPI serves a plain HTML/JavaScript frontend and a WebSocket connection. The local RTX 3060 has **6 GB VRAM**; the laptop has **16 GB RAM**. Speech runs on CPU, leaving the GPU for the quantized LLM. The application permits one active call. Models are downloaded explicitly, then inference is local; no API key, paid inference, training or Kaggle workload is required. Exact models, revisions, checksums and runtime settings are in the [model manifest](results/stage4_model_manifest.json), [config](config.json) and dependency locks.

| Decision | Benefit | Cost or limit |
|---|---|---|
| Local STT–LLM–TTS, shared across both call modes | No mandatory API cost; works without an inference provider | Laptop latency and Hindi quality need improvement/review |
| Model understands conversation; backend validates proposed actions and protects factual readbacks | Natural paraphrases without phrase whitelists; prices and reservations remain authoritative | Small-model accuracy still needs varied live evaluation; routine wording adds a local generation pass |
| SQLite and one active call | Small footprint; transactional reservations and easy inspection | Production needs distributed workers and a transactional shared database |
| Confirmed typed response-style memory | Relevant recall without inserting old transcripts into prompts | Only brief/normal response length is implemented |
| Read-only inbound mode with server-issued simulated account session | Own prices, availability and purchase records without a sales objective | Account selection demonstrates isolation, not production authentication; no inbound writes |

No carrier calls or real distributor OMS connection are made. The structured receipt is the integration boundary: retailer, distributor, SKU, pack, selling unit, quantity, integer-paise amounts, confirmation evidence and reservation status. Capturing an order is not shipment or delivery.

Every open live turn uses Qwen, including identity and permission. Focused opening/approval schemas keep the small model on task; other turns produce typed action proposals. Only the bound shop name and conversational context are sent before identity and permission; cart, offered-product and confirmed-preference context is added afterwards. Full catalogue/history dumps are omitted from intent extraction: scoped tools retrieve those facts after interpretation. Recent dialogue is bounded to four in-memory messages per session and is not cross-call memory. The CPU name matcher supplies scoped phonetic evidence; weak candidates ask for clarification instead of silently changing accounts. Rule-mode phrase fixtures remain useful historical tests, but do not describe the live route.

Natural final approval is stored as typed meaning with a request digest and exact readback target. The order core checks that binding alongside completed playback, cart version, stock, pricing and idempotency. Callback and memory approval target their own pending proposals. The model generates ordinary spoken wording after validated tool results; complete readbacks, financial facts and write/consent outcomes retain backend text. Wording that changes numeric facts falls back to the grounded result. Corrected readbacks use the same browser completion and interruption guards as initial readbacks.

[Current real-model conversation evidence](results/stage9_dialogue_model_probe.json) includes natural paraphrases and complete outbound, preference/callback and inbound flows. It uses real local Qwen with text inputs and simulated playback events, not microphone/STT/TTS acceptance. No paid API requests, new weights or dependencies are involved.

That probe passes **63/63 text checks**. The separate [current speech integration](results/stage9_dialogue_voice_smoke.json) passes **12/12 synthesized-English STT/Qwen/TTS turns**, with one corrected reservation and independent memory/inbound checks. Mixed cold/warm median processing time was **8.72 seconds** to a complete response WAV, excluding fixture synthesis and playback. Peak sampled benchmark/server RSS was **7.78 GiB**; minimum system-available RAM **0.48 GiB**; whole-system VRAM **3,997/6,144 MiB**. These are uncontrolled laptop observations with one-second sampling, not streaming latency or human acceptance. RAM headroom remains tight, and the planning latency target remains unmet.

## Business decisions

**When to call.** DNC and consent come first, followed by the supplied half-open calling window, language readiness and attempt limits. Due explicitly agreed callbacks take priority and can override attempt limits, never DNC. Defaults are one unsolicited attempt per 24 hours, at most two per seven days, a seven-day refusal cooldown and a 30-day rejected-SKU cooldown. These are configurable prototype assumptions. With no human-verified language yet, strict verified-language eligibility is zero; four named Hindi profiles are explicitly available for manual English/Hindi candidate demonstrations. Calls never start automatically.

**What and how much to recommend.** Use the current retailer's purchase summaries, preferences, actual mapped distributor balance and supplied cross-sell hint. SKU urgency is elapsed days divided by an implied interval, `30 × last quantity / monthly quantity`; retailer contact urgency uses retailer cadence separately. Proposed units are the mean of last and previous quantities, rounded half up and bounded by MOQ/stock. The retailer's stated need controls the draft. Neither urgency nor quantity is a learned forecast. Offer at most two primary suggestions and one contextual cross-sell; trade-up requires explicit replacement or an explicit decision to retain both packs. No peer fallback or asymmetric-cost optimizer is deployed.

**When to stop or escalate.** Respect refusal and opt-out. Ambiguous pack, boxes, quantity or speech leads to clarification. Complaints, explicit human requests and unsupported commercial/language requests can create a simulated ticket; no real human handoff is claimed. DNC immediately suppresses future outbound calls. A voluntary inbound question does not remove that suppression or consume an outbound attempt.

The supplied workbook contains 100 synthetic retailers, 20 SKUs, 1,000 retailer–SKU purchase summaries, 200 distributor inventory rows and **19 actual scenarios**, despite its README claiming 20. It contains no reliable current shop stock, complete sales time series, true margins or observed acceptance outcomes. Inbound shop stock is therefore **unknown, not zero**. Purchase summaries and captured reservations are separately labelled and dated. Distributor availability is never presented as shop inventory or a delivery promise.

## Evidence and remaining acceptance

The [cumulative Stage 9 gate](results/stage9_verification.json) records the current test count and outcome, with zero failures or skips, including **19/19 supplied text scenarios**; it records source hashes and the implementation fingerprint. The earlier Stage 8 gate passed 353 tests. Earlier [browser evidence](results/stage8_browser_verification.json) and [transport regressions](results/stage8_transport_browser_verification.json) preserve 21 checks. The [updated transport probe](results/stage9_transport_browser_verification.json) passes 16 checks, including natural identity confirmation, visible unmuted audio/replay, muted non-order reply recovery, duplicate acknowledgement prevention and seek/mute invalidation of unfinished readbacks. These use synthetic microphone input and fake STT/TTS; they are integration checks, not human speech accuracy.

The [shared-database integration](results/stage9_integration.json) rejects early confirmation and stale playback, changes 10 to 15 units, captures one **₹2,640** order, reconciles distributor stock from 26 to 11 and recalls confirmed memory after recreating the controller. An independent inbound call sees that reservation in its own history. Foreign history and inbound writes are denied; a separate out-of-stock contact escalates safely. Two inbound calls leave outbound attempt accounting and DNC intact. Duplicate, unconfirmed, invalid-SKU and overstock cases are also covered by the cumulative tests; this does not establish a production-wide error rate.

The [CPU explanation audit](results/stage6_policy_report.json) supports all 4,374 emitted reasons across 920 in-stock history rows, with zero unsupported numeric fields. That measures consistency with the supplied source and policy, not demand prediction or sales uplift.

The earlier [ten-fixture local speech probe](results/stage4_voice_smoke_improved.json) matched SKU/quantity on **5/5 English and 3/5 Hindi** synthesized inputs. English median/p95 were **9.22/11.28 seconds**; Hindi **11.92/12.41 seconds**. These measured complete input availability to complete response WAV availability, excluding playback; they are not streaming first-audio latency. Combined Python/server peak RSS was **4.67 GiB** and whole-system VRAM **3,566/6,144 MiB**, sampled once per second and excluding other applications from process RSS. These historical observations support feasibility on this laptop, not a current performance guarantee. The separate [Stage 9 local-model integration](results/stage9_local_model_smoke.json) records the latest synthetic probe independently.

The Stage 9 probe reached the expected controller response on **12/12 synthesized-English turns**, including a corrected ₹2,640 order, confirmed memory recall in a separate inbound call, current distributor availability and a denied inbound order request. Its mixed cold/warm median was **7.19 seconds**; these are different fixtures from Stage 4, so this is not a controlled speed comparison. Peak combined process RSS was **5.05 GiB**, minimum available system RAM **1.79 GiB**, and whole-system VRAM **3,636/6,144 MiB**, with the same sampling limitations. Run one call and avoid other heavy workloads. This is still synthesized input and simulated playback acknowledgement.

**Verified preferred-language coverage remains 0/100.** English/Hindi are candidates; native/competent-speaker Hindi review and real microphone testing remain pending. Tamil, Gujarati, Marathi, Telugu, Kannada, Malayalam, Bengali, Odia and Assamese are not installed or accepted. The language-switch controller path is tested, but this does not verify multilingual speech quality. Full natural conversation, representative unseen voice cases and acceptable response time remain acceptance work. The [runbook](DEMO_RUNBOOK.md) gives the deferred review sequence.

## Commercial potential and scale

The proposed benefits are more consistent coverage, context-aware replenishment, fewer order errors and repeat useful interactions. A consenting-retailer pilot must measure confirmed-order conversion, order value, accepted cross-sells, callbacks, complaint resolution, retention and cost per confirmed order. Inbound engagement must be reported separately. Fixed synthetic fixture counts are not business KPIs or evidence of uplift.

The [reproducible commercial model](results/stage9_commercial_model.json) uses hypothetical rates from V5. Per 100 attempts, 60 answered calls of three minutes and 30% answered-call conversion produce 18 assumed orders. Including unanswered carrier time, AI totals ₹234 (**₹13/order**); a human comparison totals ₹839 (**₹46.61/order**). At 15%/30%/45% conversion, assumed AI cost per order is ₹26/₹13/₹8.67. These are arithmetic illustrations, not vendor quotes, payroll measurements or demonstrated savings. Equal answer/conversion rates deliberately isolate assumed costs. Actual prototype paid API requests are **zero**; electricity, hardware, internet and development effort are excluded.

500,000 attempts over eight hours imply **17.36 starts/second**. At 180 seconds occupancy per attempt, illustrative average concurrency is **3,125**; concentrating 40% into two hours implies **27.78 starts/second and 5,000 concurrent sessions**, before retries, inbound demand and headroom. The single-call laptop does not demonstrate this capacity. Production requires approved telephony and consent controls, queueing, separately scalable STT/LLM/TTS workers, PostgreSQL reservations, idempotent OMS integration/reconciliation, secure authentication, monitoring, retention controls, language-specific evaluation and staffed escalation.

Immediate priorities are human voice acceptance and the Hindi/latency gaps. Production pilots, additional accepted languages and secure identity follow. Retailer-stock updates, inbound ordering, training, full ERP/POS integration and advanced strategic/demand models remain deferred.
