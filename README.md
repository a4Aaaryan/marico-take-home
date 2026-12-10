# Marico AI Retail Relationship Assistant

A voice-driven retailer desk: natural conversation and multilingual product enquiries, with backend-owned prices, stock, consent and order capture. The industrial console keeps the transcript, current order, receipts and inventory evidence together.

**Final presentation branch: [`ui-overhaul`](https://github.com/a4Aaaryan/marico-take-home/tree/ui-overhaul).** `main` retains the earlier checkpoint. See the [presentation runbook](DEMO_RUNBOOK.md), [evaluator brief](EVALUATOR_BRIEF.md) and [final audit](results/final_audit.json).

## Run the presentation

From the repository root, using Python 3.12:

```powershell
# First-time setup only; the existing laptop already has its environment.
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.lock.txt
Copy-Item .env.example .env
```

Save `AIROUTER_API_KEY` and `SARVAM_API_KEY` in the ignored `.env`. Keep an existing `.env`; do not overwrite it with the example. Other provider keys are optional for their respective configurations.

```powershell
.venv\Scripts\python.exe -m scripts.serve --presentation
```

Open **http://127.0.0.1:8000** in Edge or Chrome, allow the microphone, choose an eligible retailer and start a call. Full duplex is selected by default when available; an explicitly chosen mode survives refresh. TTS is enabled. The presentation preset enables the latency options and uses **`runtime/presentation.sqlite3`**, preserving it across restarts and leaving earlier demo databases alone. No local LLM, GPU model, Kaggle session or model download is needed for this cloud configuration.

For an independent fresh fixture without changing saved presentation data:

```powershell
.venv\Scripts\python.exe -m scripts.serve --presentation --temporary
```

A temporary database lasts for that process. Refreshing the page never resets contact limits, inventory or orders. To stop, end the call, export its review/receipt if needed, then press **Ctrl+C** in the server terminal. Startup performs no paid provider probe; actual calls use provider credits.

## Current architecture

```mermaid
flowchart LR
    Mic[Browser microphone + local VAD / echo checks] --> STT[Sarvam realtime STT]
    STT --> LLM[AIRouter: GPT-6 Luna]
    LLM --> Tools[Typed, account-scoped tools]
    Tools --> DB[(SQLite: catalogue, stock, drafts, orders, audit)]
    Tools --> Verify[Selective commercial and approval verification]
    Verify --> UI[Transcript + exact versioned financial review]
    UI --> TTS[Sarvam streaming TTS]
    UI --> Receipt[Atomic reservation + immutable receipt]
```

The LLM interprets dialogue, language switches, enquiries and proposed actions. Code validates account access, packs/counts, MOQ, prices, stock, exact approval targets and transaction idempotency. An order becomes a captured reservation only after a fresh approval of the complete current review; it is not shipment or delivery. Approval can interrupt audio once that exact review is fully displayed and acknowledged.

Hands-free mode supports local interruption, continuous microphone capture, final-only STT execution and cancellation barriers. Brief pauses of up to the 1.4-second endpoint remain within one utterance. A closely following fragment can retain an unanswered request, with committed edits reconciled rather than repeated. Call-ending tools receive an independent semantic check to distinguish finishing a list from ending the conversation. Explicit End/Stop controls remain available without model capacity.

## Implemented scope

| Area | Current behaviour |
|---|---|
| Retail conversation | Identity/permission, business enquiries, relevant small talk, task focus, corrections and post-order questions |
| Order safety | Scoped catalogue/stock reads, validated edits, fresh financial review, approval verification, atomic reservation and authoritative acknowledgement |
| Relationship support | Confirmed brief/normal response preference, consented callbacks, simulated escalation tickets and attributed market feedback |
| Recommendations | Explainable CPU history/cadence and supplied cross-sell signals; retailer need overrides estimates |
| Inbound assistance | Simulated account selection, own purchase records and product enquiries; order/inventory writes blocked |
| UI and review | Retailer queue, records, receipts, reconciled inventory evidence, diagnostic call-review export, scenarios and illustrative economics |
| Languages | English, Hindi/Hinglish, Tamil, Telugu, Marathi, Gujarati, Kannada, Malayalam, Bengali and Odia candidates; mid-call switching |

The supplied synthetic workbook has 100 retailers, 20 SKUs, 1,000 purchase summaries and 200 distributor inventory rows. It supports **95/100 retailer-language candidates**; Assamese is unavailable. Candidates are not a claim of complete human language/pronunciation validation. Retailer shelf stock, real delivery guarantees, learned demand probabilities and demonstrated commercial uplift are unavailable.

## Validation and limits

The [final audit](results/final_audit.json) records the final implementation fingerprint and actual checks. The [release gate](results/stage9_verification.json) covers backend tests and all 19 supplied text scenarios. Browser checks use synthetic microphones and fake/scripted providers; [speech-gate checks](results/speech_gate.json) and the [full-app voice-mode check](results/voice_mode.json) are separate from human acoustic acceptance. The recorded Hindi list-ending probe used one live model request, not a full voice evaluation.

Full duplex remains experimental in real rooms. Use the explicit push-to-talk fallback for an unsuitable microphone/speaker setup. Selective verification reduces unsupported commercial claims; it is not a proof against every omitted claim or a same-model error. The app permits one active call, uses simulated account binding and creates no carrier calls, real human transfers or OMS submissions.

Offline reproduction:

```powershell
.venv\Scripts\python.exe -m scripts.verify_stage9
# Optional browser tooling; requires installed Edge, or adapt the browser channel.
.venv\Scripts\python.exe -m pip install -r requirements-browser.txt
.venv\Scripts\python.exe -m scripts.verify_speech_gate
.venv\Scripts\python.exe -m scripts.verify_voice_mode
.venv\Scripts\python.exe -m scripts.package_submission
```

The source ZIP is generated at **`runtime/submission/marico_source.zip`**, with per-file hashes in `MANIFEST.json`. It includes source, synthetic inputs, licensed VAD assets, test fixtures, documentation and evidence. It excludes `.env`, runtime databases, recorded calls, caches, virtual environments and local model weights. Packaging rejects a stale or failed implementation gate.

Original decisions remain in [V5](IMPLEMENTATION_PLAN_V5.md), [V6](IMPLEMENTATION_PLAN_V6.md) and the [original evaluator brief](MARICO_EVALUATOR_BRIEF_V2.md). [Earlier build notes](docs/history/README_PRE_FINAL.md) are historical; the instructions above describe the final presentation build.
