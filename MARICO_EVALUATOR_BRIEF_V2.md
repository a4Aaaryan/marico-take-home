# Marico AI Retail Relationship Assistant
## Proposed product and technology decision brief

**Current implementation note, 9 December:** this remains the original proposal. The current [evaluator brief](EVALUATOR_BRIEF.md) and [V6 plan](IMPLEMENTATION_PLAN_V6.md) supersede its implementation-status claims. Ten multilingual cloud candidates now have shared agent/tool handling and backend financial templates. Candidate text+microphone coverage is 95/100; human multilingual acceptance is pending and assistant TTS is off. Assamese remains unavailable for the full spoken pipeline.

**Status:** Pre-implementation draft, 7 December 2026. Update the evidence fields in Section 6 after running the selected prototype. This document describes planned functionality, not completed work or measured performance. Internal implementation details are in `IMPLEMENTATION_PLAN_V5.md`.

### 1. Business problem and product

General Trade sales calls are limited by human calling capacity, retailer availability, language differences and inconsistent personalisation. We propose an AI sales representative with a Hindi–English voice target and additional language coverage subject to testing that conducts a real two-way voice conversation in a simulated telephone interface. It uses retailer purchase summaries and mapped distributor stock to recommend relevant products, clarifies requirements, captures a draft order, reads the complete order back and records a structured order only after explicit confirmation. Refusals, complaints and callbacks are legitimate outcomes, not failed sales that the agent must overcome.

The central differentiator is reliable, grounded order capture and explainable business decisions rather than a generic voice chatbot. Proactive replenishment is one component, based on purchase summaries rather than a learned demand forecast. Two lightweight extensions make the relationship more useful: confirmed preferences that persist across calls, and a small inbound assistant that retailers can contact for catalogue, purchase or inventory enquiries. Both reuse the same voice infrastructure. No new model training is required.

### 2. Architecture and deployment

```text
Outbound scheduler / inbound retailer
              ↓
Browser microphone → STT → LLM interpretation
              ↓
Session controller → Scoped business tools
                       ↕             ↕
                 SQLite data   CPU decision layer
              ↓
Grounded response / templates → TTS → Browser
```

One shared pretrained STT–LLM–TTS pipeline handles one active call at a time; retailer sessions are isolated. The language model interprets requests and generates concise conversational responses; deterministic application code resolves products, checks stock, calculates prices and commits orders. The controller enforces identity and confirmation. Transactional responses are template-grounded to reduce hallucinations and avoid a second model call on most turns.

The target is a laptop with an RTX 3060 (6 GB VRAM assumed, to be verified) and 16 GB RAM. The initial local candidates are faster-whisper small CPU INT8, Qwen3-4B-Instruct-2507 Q4 via llama.cpp and Kokoro-82M for Hindi/English. Regional-language candidates are IndicConformer and Indic Parler-TTS, subject to measured feasibility; Tamil is tested next after Hindi–English. Hindi is the preferred language of 30% of retailers; Hindi and Tamil together cover 45% if both pass all voice stages. Hindi-only leaves 70% without a verified preferred-language path. English switching is assessed separately. No language has been verified on the target machine at this planning stage. A targeted free API replacement is permitted if a local bottleneck cannot be resolved. The final configuration will be selected on reliability and voice quality, not a commitment to compare three systems. SQLite, FastAPI and a lightweight browser frontend keep deployment simple. One active call, no required paid APIs or carrier network, and no model training. Kaggle is unnecessary unless it resolves a specific blocking question.

### 3. Business intelligence and data

The supplied synthetic workbook was independently checked: 100 retailers, 20 SKUs, 1,000 retailer–SKU purchase summaries, 200 distributor stock records, 100 preference records and 19 scenarios. It does not contain a full sequence of sales baskets, current retailer-side stock, observed response probabilities or true contribution margins. The system therefore avoids claiming a learned demand forecast or calibrated acceptance model.

Retailer purchase cadence is not SKU-level reorder frequency. Mixing them in a quantity estimator biased the old proxy to 5.19 units versus last/previous means of 9.65/10.05. The revised CPU policy uses a historical mean for quantity and separate urgency measures. The workbook's own cross-sell hint is actionable for 77 retailers; use it before broad peer prevalence. The latter is weak in this synthetic dataset, where every retailer has exactly ten recorded SKUs. Neither the history nor the hint proves demand.

**Explicit business rules (proposed demo defaults)**

| Decision | Rule |
|---|---|
| When to call | DNC, consent and preferred window first; due callbacks before other calls. Rank by days since most recent retailer order / retailer cadence. One unsolicited attempt per 24h, at most two per 7 days; seven-day cooldown after refusal. Confirm relative callback times; an agreed callback can override attempt limits, not DNC. |
| What to recommend | Own history, brand preferences and stated needs; rank SKU urgency by days since last SKU order / implied interval (30 × last qty / monthly qty). It is a proxy, not a stockout probability. Filter to available SKUs. |
| How much | Round half up the mean of last and previous quantities. Validate MOQ, sellable units and stock; current stated need overrides estimates. Pitch only top 2–3 primary SKUs; typical order value is a soft guide, not a budget. |
| When to cross-sell | At most one relevant in-stock suggestion after primary needs; use supplied retailer hint first, then own history/preference or privacy-safe aggregate fallback. Suppress rejected SKU for 30 days; accept refusal. |
| When to escalate | Unresolved complaint, explicit human request, unsupported language without agreed alternative, unauthorized discount/delivery request or two failed critical-field clarification attempts. Create a simulated ticket; do not claim actual human handoff. |
| Units / pricing | Use distributor billing price; for unspecified Saffola Gold litres default to 1 L packs per README and confirm. Other packs only with explicit agreement; never guess carton conversions. |

Rules and cooldowns are configurable prototype assumptions, not Marico operational policies. Peer-group calculations remain backend-only; no competing retailer's identity, individual purchases, quantities, prices, finances or conversations enter the model. Broad fixed ranks require at least 10 contributing and 10 supporting peers excluding the target; otherwise use wider safe ranks or own history. No raw counts in speech or arbitrary filters. Explain only verified own facts and supported policy reasons.

**Quantity tradeoffs.** An optional asymmetric-cost rule selects a feasible quantile of clearly labelled low/base/high requirement scenarios, balancing shortage versus excess-stock proxies. Use low = min(last, previous), base = rounded historical mean and high = max(last, previous, monthly average, base). With assumed 0.25/0.50/0.25 weights, equal costs select the base; use the simpler rule unless a different cost ratio is justified. Game theory motivates repeated voluntary interactions and mutually beneficial offers; the prototype does not assert a Stackelberg equilibrium, a proven truthful-reporting mechanism or a calibrated response curve. This policy uses only CPU arithmetic and can be omitted if unsupported by the available data or schedule.

**Relationship and inbound assistance.** Persist a confirmed preference (such as calling window or response length) as typed, source-linked data, rather than inserting raw past conversations into future prompts. An authenticated retailer can initiate a separate simulated voice call to ask about product prices, availability or own purchase summaries. If implemented and tested, reported stock may be updated after explicit confirmation. Reported retailer stock is separate from distributor inventory; unknown is not zero, and order capture is not delivery.

### 4. Reliability, privacy and demonstration

A simulated contact token and name confirmation bind outbound identity; inbound uses a server-issued simulated account session. Spoken IDs do not grant access. Business tools are scoped server-side; model-generated SQL is prohibited. The prototype demonstrates isolation, not production-grade authentication or formal privacy guarantees.

Each draft has a version. The browser reports completion of its full spoken summary; a correction or interruption invalidates that version's confirmation. Only explicit subsequent assent can commit the latest version. A transaction revalidates stock and price, reserves available stock, records the order and stores confirmation evidence. Idempotency prevents duplicate commits.

Suggested demonstration sequence, contingent on completed features:

1. At the reset 20 Nov 2026 17:00 IST clock, use eligible R063 Mahalaxmi Mart (P001 stock 26): complete a Hindi order, change 10 to 15, validate price/stock and read back for confirmation. If relevant, use its Saffola Oats hint for one cross-sell.
2. Handle an unseen exception or language switch. Example independent fixtures: R059 has zero P001 stock; R083 has only one P006 unit; R042 has a Gold hint but zero stock of both Gold packs. Reset before independent scenarios.
3. Conduct a second independent call with a previously confirmed preference, then demonstrate a retailer-initiated query and, if tested, a stock update.
4. Ask for a competing retailer's data; show refusal and a safe recommendation without revealing private information.

### 5. Commercial potential and production roadmap

Measure completed calls, conversion to confirmed orders, average order value, cross-sell acceptance, callback completion, complaint handling, latency and cost per confirmed order. Inbound engagement is reported separately. The synthetic prototype can demonstrate working operations; real business uplift would require a controlled pilot with consenting retailers.

For 500,000 attempted calls over eight hours, the average initiation rate is 17.36/s. At three minutes of occupancy per attempt, average concurrency is approximately 3,125. If 40% of attempts fall in the two-hour evening window, peak initiation is 27.78/s and illustrative concurrency is **5,000** before retries. Production sizing depends on answer rate, ring time, connected-call duration, active speech, inbound load, throughput and target latency. Actual production would need approved telephony, scalable inference worker pools, durable queues, PostgreSQL, real OMS integration and reconciliation, secure authentication, retention controls, language monitoring and human escalation operations.

Cost per confirmed order = (telephony + speech + language-model inference + infrastructure + human handling) / confirmed orders. Local prototype API target is ₹0, excluding electricity, hardware, internet and development effort. Free allowances are not production cost assumptions.

**Illustrative economics per 100 outbound attempts** (hypothetical INR rates, not supplier quotes or actual Marico costs): 60 answered, 3 minutes each, 40 unanswered at 0.25 minute each, 30% of answered converted = 18 orders. Carrier occupancy 190 min; connected speech 180 min.

| Cost assumption | AI (₹) | Human (₹) |
|---|---:|---:|
| Carrier ₹0.60/min × 190 | 114.00 | 114.00 |
| STT ₹0.08/min × 180 | 14.40 | — |
| LLM ₹0.12/min × 180 | 21.60 | — |
| TTS ₹0.20/min × 180 | 36.00 | — |
| AI infrastructure ₹0.10/min × 180 | 18.00 | — |
| Human escalation: 5% of answered × ₹10 | 30.00 | — |
| Human labour: (190 occupied + 100 admin min) × ₹2.50/min | — | 725.00 |
| **Total per 100 attempts** | **234.00** | **839.00** |
| **Cost per confirmed order (18)** | **13.00** | **46.61** |

At 15% / 30% / 45% answered-call conversion (9 / 18 / 27 orders), holding costs fixed, AI cost per order is ₹26 / ₹13 / ₹8.67; human cost is ₹93.22 / ₹46.61 / ₹31.07. This deliberately holds answer and conversion rates equal to isolate illustrative cost differences; excludes shared fixed overhead, assumes AI infrastructure rate covers idle capacity, and does not establish actual savings. Replace with measured pilot economics when available. Advanced demand forecasting, full ERP/POS integration, genuine game-theoretic offer-response estimation and concurrent calls are deferred.

### 6. Evidence to complete before submission

Replace the following entries with measured outcomes; remove any proposed feature from the demonstration narrative if it was not completed. Do not present this draft as final results.

| Item | Actual result |
|---|---|
| Selected STT / LLM / TTS and deployment | Pending |
| Supplied scenario pass count (text and voice separately) | Pending / 19 |
| Languages verified (STT, interpretation, reply generation, TTS) | Pending; preferred-language coverage ___/100 |
| Median / p95 end-of-speech to first audio; sample size | Pending |
| Peak RAM / VRAM and local offline coverage | Pending |
| Invalid, duplicate, unconfirmed or over-stock commits | Pending |
| Unauthorized data disclosure in test cases | Pending |
| Statistical policy and supported explanation checks | Pending |
| Cross-call recall and inbound features actually implemented | Pending |
| Billed API expenditure, provider and quota constraints | Pending |
| Known limitations and deferred features | Pending |

Sources: supplied Marico challenge and independently inspected synthetic workbook; named pretrained model cards and official provider documentation are listed in the implementation plan. All commercial outcomes and hardware performance remain unverified until evaluation.
