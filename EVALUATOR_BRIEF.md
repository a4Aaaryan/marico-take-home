# Marico AI Retail Relationship Assistant

**Final presentation prototype · 10 December 2026 · `ui-overhaul` branch**

The product combines an LLM-led retail conversation with a small, authoritative business system. It demonstrates natural order discovery, product/stock enquiries, corrections, consented follow-ups, confirmed preference memory and retailer-initiated read-only assistance. An industrial retail console exposes the current draft, actual transaction outcomes and supporting evidence.

## Architecture and decisions

| Decision | Benefit | Practical limit |
|---|---|---|
| Sarvam realtime STT/TTS and AIRouter GPT-6 Luna | Reuses the cloud conversation architecture; avoids local GPU inference bottlenecks on the 16 GB laptop | Internet, credits and provider availability are required; no automatic model substitution |
| LLM-first dialogue, typed backend tools | Natural paraphrases, code mixing and detours, while account access, price, MOQ and inventory remain scoped | Semantic interpretation can still be wrong; ambiguity requires clarification |
| Selective independent-context checks | Verify commercial prose, exact approvals and proposed call-ending intent without an extra call for every greeting | Same-model correlated errors and claims outside selective triggers remain possible |
| SQLite, one active call, transaction admission barriers | Atomic stock reservation, idempotency and auditability with little infrastructure | Demonstrates correctness boundaries, not production concurrency |
| Browser-local VAD, echo reference and fast playback interruption | No paid speech detector; microphone remains available during replies | Full duplex is experimental; real-room acceptance remains hardware-dependent |
| Complete displayed financial review plus fresh bound approval | A retailer can interrupt audio to approve the exact current cart | Any correction requires a new review; display visibility/version and approval timing are checked |

Brief speech pauses have a 1.4-second endpoint. Closely following segments can retain an unanswered request; already saved edits are reconciled. “No more items” is distinct from “end the call,” and model-proposed call termination receives a separate semantic check. Successful transactions have authoritative backend acknowledgements if generation fails; recovery does not repeat writes.

## Business behaviour

- **Contact policy:** DNC, preferred windows, attempt limits and agreed callbacks govern admission. Defaults are prototype assumptions, not claimed Marico policy. No automatic outbound carrier calls occur.
- **Replenishment:** CPU rules use own purchase summaries, cadence, preferences, supplied cross-sell hints and mapped distributor stock. These are explainable proxies, not calibrated demand/acceptance probabilities. Current stated need overrides estimates.
- **Financial authority:** tools supply exact catalogue/pack/unit/price and available stock. The complete current review is bound to its cart version. Fresh unconditional approval triggers revalidation, one atomic reservation and an immutable receipt. Order capture is not shipment/delivery.
- **Relationship support:** callbacks and brief/normal response preferences require their own confirmations. Tickets and attributed market feedback are non-terminal; neither proves human handling or an independently verified market result.
- **Privacy and inbound:** account scope is fixed by the backend; spoken IDs cannot select another retailer. Inbound assistance permits own enquiries, not order/inventory writes. Account selection is a simulation rather than production authentication.

The supplied workbook contains **100 retailers, 20 SKUs, 1,000 purchase summaries and 200 distributor inventory records**. It does not contain current retailer shelf inventory, complete sales baskets, delivery guarantees, observed conversion probabilities or causal uplift data. Those gaps remain explicit.

## Languages, evidence and boundaries

English, Hindi/Hinglish, Tamil, Telugu, Marathi, Gujarati, Kannada, Malayalam, Bengali and Odia share one conversation/tool architecture. Greetings use retailer preference unless overridden; substantive or explicit language changes can switch mid-call. Complete financial reviews are re-presented when their language changes. Candidate coverage spans **95/100 supplied retailers**; Assamese is unavailable. Human pronunciation/fluency certification across all candidates is not claimed.

The [final audit](results/final_audit.json) records current source fingerprints and final checks. The [backend gate](results/stage9_verification.json), [browser UI evidence](results/industrial_ui.json), [speech boundary checks](results/speech_gate.json) and [full-app voice-mode journey](results/voice_mode.json) identify their actual scope. Scripted providers and synthetic microphones test integration and safeguards, not semantic or acoustic accuracy. A [small live Hindi check](results/call_end_live.json) confirms the reported list-ending example, not general multilingual acceptance.

No carrier, real distributor OMS, real delivery promise or automatic human transfer is demonstrated. Production would need operational authentication, telephony/OMS integration, durable shared infrastructure, monitoring, native-speaker evaluation and a controlled retailer pilot. The economics and large-call-volume sizing in the console are illustrative assumptions; neither is measured commercial uplift or benchmarked prototype capacity.

## Presentation

Run `.venv\Scripts\python.exe -m scripts.serve --presentation` and open http://127.0.0.1:8000. The preset enables TTS, full duplex and latency options, using a separate persistent presentation database. No local LLM/GPU weights are required for the configured cloud build. Starting a call uses credits; starting the server does not probe paid providers.

Follow the [five-minute runbook](DEMO_RUNBOOK.md): language switch, grounded stock enquiry, multi-item order, correction, conditional approval rejection, fresh review, one reservation and post-order receipt. Show the recorded before/reserved/remaining evidence and the distinction between retailer observations and authoritative data.

Original requirements and decisions remain in [V5](IMPLEMENTATION_PLAN_V5.md), [V6](IMPLEMENTATION_PLAN_V6.md) and the [original evaluator brief](MARICO_EVALUATOR_BRIEF_V2.md). Earlier evaluation notes are [archived](docs/history/EVALUATOR_BRIEF_PRE_FINAL.md).
