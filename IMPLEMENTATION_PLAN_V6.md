# Marico voice agent — cloud migration plan (V6)

**Decision date:** 8 December 2026 (IST)  
**Working deadline:** 10 December, 15:30 IST (soft; actual submission time unconfirmed)  
**Status:** Stage 1 tool agent implemented; deterministic transaction/privacy regressions pass. A full live cloud order remains blocked by intermittent provider timeouts/quota errors. Speech migration has not started.

**Authority:** This plan supersedes [V5](IMPLEMENTATION_PLAN_V5.md) for future implementation. The [challenge](Marico_Candidate_Challenge%20(002).docx) and [synthetic workbook](Marico_Synthetic_Data.xlsx) remain the requirements and data sources. Preserve the existing local implementation and evidence as a recoverable checkpoint.

## Outcome and constraints

Deliver a retailer-facing voice agent that can conduct a natural, proactive sales conversation, answer combined requests, handle corrections and exceptions, and reliably complete a confirmed simulated order. The model directs the conversation and chooses scoped business tools; the backend owns account access, catalogue facts, prices, stock, order state and irreversible writes. The next milestone is **one complete typed cloud-agent order followed by one complete human voice order**, including a correction and natural approval.

The manual call in the new context is the primary failure case: ~10.7 seconds average across its ten timed turns, weak product/name transcription, reactive and mechanical replies, and an order that remained unconfirmed despite two explicit requests. Earlier 452 passing tests and local-model probes establish backend regression coverage, not this user experience. Stage 0 traced the lost readback; the exact browser gesture causing its cancellation remains unknown.

The workbook has 100 synthetic retailers, 20 SKUs, 1,000 retailer–SKU purchase summaries, 200 distributor stock snapshots and **19** supplied scenarios. It contains no current retailer-side stock. Recommendations must say they are estimates based on purchase history and ask about actual shop stock. Preferred languages: Hindi 30, Tamil 15, Gujarati/Marathi/Telugu 10 each, and Kannada/Malayalam/Bengali/Odia/Assamese 5 each. English is an important switching case, although no retailer has it as their recorded preference. The challenge permits public APIs for synthetic data and requires any real outbound calling to be simulated or approved and consent-based.

## Architectural decisions

| Decision | Why | Trade-off / mitigation |
| --- | --- | --- |
| **Primary pipeline:** Sarvam Saaras v4 → Gemini 3.8 Flash → Sarvam Bulbul v4 Flash; SQLite and business tools stay local | Removes the laptop's serial CPU/GPU inference bottleneck and gives the conversation to a stronger model | Paid requests, network dependence and provider latency; meter each stage, cap usage, keep local checkpoint recoverable. Flash-Lite is excluded as the primary model |
| **Gemini native tool-calling agent**, with concise session context and a bounded tool loop | Lets one utterance trigger several relevant reads or an ordered sequence of business actions, then produce its own grounded reply | More model autonomy can produce invalid calls; allowlisted, session-scoped tools validate inputs and return explicit errors; never expose SQL or authoritative account/price/stock IDs |
| **One model turn for interpretation and final wording where possible**; return tool results to the same interaction | Eliminates the routine interpretation + cosmetic phrasing double call and rigid one-intent routing | Some tool turns still need a second model continuation; measure and bound it, parallelise only independent reads |
| **Strict checks at the sensitive action**, flexible language elsewhere | Natural approval and paraphrasing should work while orders, callbacks and preference memory retain consent and version checks | Invalid or ambiguous critical fields require targeted clarification; a genuinely unsafe confirmation repeats a fresh full summary |
| **Incremental browser transport change**: push-to-talk first, streaming first audio when stable | Gets a working cloud voice demo quickly without rebuilding the UI | Automatic turn taking and barge-in remain optional; preserve cancellation epochs, readback playback acknowledgement and replay |

Official documentation currently lists `saaras:v4` with keyterms and realtime transcription, `gemini-3.8-flash` with function calling and configurable thinking, and `bulbul:v4-flash` with HTTP/WebSocket streamed synthesis. **Confirm those IDs and model access using the actual accounts before enabling the demo.** The Gemini text model is distinct from Gemini 3.8 Live and Gemini 3.8 Flash TTS. Select a v4 Flash speaker by listening to candidate voices; do not rely on a default voice. [Sarvam STT](https://docs.sarvam.ai/api/api-guides-tutorials/speech-to-text/overview), [keyterms](https://docs.sarvam.ai/api/api-guides-tutorials/speech-to-text/how-to/keyterms), [Sarvam TTS](https://docs.sarvam.ai/api/api-guides-tutorials/text-to-speech/best-practices), [Gemini model](https://aistudio.google.com/docs/models/gemini-3.8-flash), [Gemini tools](https://aistudio.google.com/docs/function-calling).

## Stages and exit gates

### 0. Trace the failed call and establish a cloud baseline — 8 December, first checkpoint

- Read the live turn path across `app/dialogue.py`, `app/conversation.py`, `app/semantic.py`, `app/orders.py`, `app/web.py`, `app/voice.py` and browser playback. Reproduce the supplied transcript with typed input. Trace model tool/action proposals, state, cart version, readback generation, playback completion, cancellation and confirmation audit. The current generic branch can cancel an awaiting summary when no action is returned; establish whether this, model classification, or playback caused the reported loop.
- Add lightweight stage timings from end of speech through **first audible sample**. Record one local baseline and provider account access/model availability; do not claim improvement from complete-WAV timings.
- Configure server-only keys in environment or ignored `.env`; add a secret-free `.env.example`. Verify a minimal synthetic request to each provider when credentials are available. If not, finish the adapters and deterministic tests without claiming live validation.

**Exit:** documented root cause or an explicitly unresolved trace gap; working provider connectivity or a precise credential blocker; measured baseline. No application behavior is changed merely to raise test counts.

**Stage 0 finding (8 December):** The saved manual-call audit shows the order readback was invalidated with reason `stopped` before either approval turn. Both approval turns therefore targeted `DISCOVERY`; the controller returned `CONVERSATION`. The same two-item order succeeds in a local typed run when playback completion is acknowledged. The exact browser gesture that caused Stop is not recorded. Both keys now load server-side from ignored `.env`. Sarvam TTS and STT passed one short synthetic probe. Gemini's model listing accepted the key and listed 3.8, but two 3.8 requests returned 503 and one full 3.6 Flash request timed out; no Gemini generation success is claimed. See [provider evidence](results/stage0_cloud_probe.json) and [alternative model probe](results/stage0_gemini_probe.json). Browser timing starts at microphone release and reports the browser `playing` event, an approximation of first audio; hardware audibility and earlier actual speech end are not measured. The historical ~10.7-second manual and 8.72-second synthetic figures measure complete-response timing.

### 1. Replace the dialogue route with a tool-using sales agent — 8–9 December, P0

- Build one Gemini interaction per retailer turn with short instructions: be a courteous Marico sales representative; ask permission before account detail; lead with a relevant, evidence-backed restock question after permission; respond to the retailer's actual question; guide toward an order without pressure. Keep coherent conversation history plus structured unresolved references. Source cart, pending offer, summary and consent state from the backend every turn.
- Expose a small tool set backed by existing services: own history and recommendations, product/availability, cart edit, cart/summary, approved order confirmation, callback, preference, escalation and opt-out. Tools derive retailer/distributor from the server session. For combined “inventory and what should I order?” requests, return own purchase evidence, unknown shop stock and estimates in one natural answer. Make read-only calls concurrently only when independent; serialize writes.
- Remove routine phrase gates and broad protected-wording categories from the live route. Present compact structured facts so Gemini can speak naturally; use concise authoritative templates for full financial readbacks and irreversible outcomes. Validate every model tool request and final factual claim against backend facts; recover with a natural clarification when necessary.
- Fix the confirmation lifecycle using the Stage 0 trace. Preserve completed readbacks across irrelevant or unclassified turns. Keep cart-version, full-playback, explicit-approval, atomic reservation and idempotency guards. A correction creates a new readback; interrupted/failed playback cannot approve. A safe failure says what needs to happen and offers a fresh summary, never a generic loop.

**Exit:** the exact manual transcript and several unseen paraphrases complete typed orders with correct SQL receipts; combined queries, indirect references, correction, conditional approval, offer refusal and callback work. Retain the original 19 scenarios and focused transaction/privacy regressions. No paid APIs run in CI.

**Stage 1 checkpoint (8 December):** Native Gemini tool calls now handle the live route, including combined reads, scoped cart edits, callback/preference proposals, separate approvals and inbound restrictions. Financial readbacks and sensitive outcomes retain authoritative backend text. Completed readbacks survive unrelated dialogue and interruption of an ordinary answer; corrections require a new readback. Requests have per-turn/per-call caps, no automatic retries, and a failure cooldown; fallback is labelled and cannot replay a write. Deterministic tests cover a corrected two-item receipt and replay protection. A live 3.5 alias probe succeeded (Google redirects it to 3.6), so configuration temporarily selects **3.6 Flash**, not Flash-Lite. The first live journey reached a correct two-item readback, then hit HTTP 429; a paced direct-3.6 journey timed out. See [connectivity](results/stage1_gemini_connectivity.json), [first journey](results/stage1_first_attempt.json), and [paced journey](results/stage1_cloud_agent.json). **Do not close this stage's live-order gate or claim voice validation yet.** Gemini 3.8 remains the planned primary when available. [Model alias documentation](https://aistudio.google.com/docs/models/gemini-3.5-flash).

### 2. Connect cloud speech and the existing browser — 9 December, P0

- Use `saaras:v4` for speech recognition. Start with the existing ≤30-second push-to-talk clips; use `codemix` or `transcribe` after testing product names and Hindi/Hinglish. Supply at most 50 scoped keyterms: current shop name, 20 product names/brands, packs and relevant variants. Keyterms bias recognition; they are not certainty. Clarify uncertain **product or quantity** specifically before a write.
- Use `bulbul:v4-flash` with an explicitly selected voice and correct language code. Start with streamed TTS over HTTP or WebSocket so playback can start before the whole reply is ready. Keep the final transcript visible. Protect complete order readback across audio chunks; acknowledge only after the final chunk actually plays. Discard stale chunks after Stop, interruption or End Call. Keep operator labels separate from speech.
- Bound provider timeouts, retries and output size; show a helpful retry on STT/LLM/TTS failure without duplicating a business write. Keep keys server-side. Track end-of-speech, upload, STT, model/tool, first TTS chunk, browser playback start and playback completion.

**Exit:** one real microphone → Sarvam → Gemini/tools → Sarvam → audible order, including correction, readback and approval, with the exact receipt and stock effect verified. Test replay, Stop and a failed playback. Human listening, not synthesized audio alone, is required here.

### 3. Improve commercial behavior, languages and latency — 9–10 December, P1

- Run a small set of unscripted human conversations before polishing further. Check proactive but respectful opening, natural question answering, suggestions, objections, corrections, product/pack pronunciation and clear order closure. Fix the highest-impact observed failure first. Keep a concise failure log with transcript, state/tool trace and first-audio latency.
- Prioritise English, Hindi and Hinglish, then Tamil and other workbook languages where **STT ∩ Gemini ∩ TTS** actually works. Bulbul v4 Flash advertises 11 languages; Assamese is not on its documented list, so do not claim full workbook-language coverage. Verify each supported language with a human and report candidate versus verified coverage separately.
- Target roughly 1–2 seconds first audio for simple turns and 2–4 seconds for most business turns where practical. These are targets, not promises. Optimise measured critical paths: connection reuse, compact context, fewer model calls, parallel independent reads and streamed TTS. Consider realtime STT and automatic turn-taking only if the reliable push-to-talk path is already strong.

**Exit:** several unscripted complete voice journeys, measured first-audio distribution and a documented language/recognition matrix. If a target is missed, state the measured limitation and keep the reliable flow.

### 4. Freeze, package and rehearse — by 10 December, 12:00 IST; soft deadline 15:30

- Recheck the 19 challenge scenarios, order/callback/preference/inbound write boundaries, account isolation, DNC, stock and arithmetic. Update the evaluator brief, runbook, `.env.example`, launch commands, measured latency and cost per call. Label local Stage 9 results as historical and cloud results by actual provider and test type.
- Rehearse a clean start, one ordinary sale and one surprise case with real speech. Preserve a working cloud config and the local checkpoint. Build the submission artifact only after code/config freeze and check that it excludes keys, raw audio, databases and model weights. Push the reviewed milestone to GitHub as previously requested.

**Exit:** the evaluator can launch the product, hear a complete natural order and inspect the structured simulated receipt. Keep a buffer before 15:30 IST for provider/network or microphone issues.

## Cost and data handling

The working spend envelope is approximately **₹1,000**, flexible if a measured quality improvement justifies it; this is an envelope, not a spending target. Keep paid probes minimal and rely on the user's manual conversation tests plus focused deterministic regressions. Sarvam's current pay-as-you-go documentation lists **₹0.49/min STT** and **₹2 per 1,000 Bulbul v4 Flash characters**; Gemini 3.8 Flash pricing depends on free/paid tier and token usage. Record billable speech duration, TTS characters and Gemini input/output tokens per call, then estimate actual INR cost using the account's tier and current exchange rate. Do not assume free-tier availability or enable uncontrolled retries. [Sarvam pricing](https://docs.sarvam.ai/api/getting-started/pricing), [Gemini pricing](https://aistudio.google.com/docs/pricing#gemini-3.8-flash).

The workbook is explicitly synthetic. Send only the current retailer's minimum necessary facts to providers; keep raw peer records, credentials, other retailers' identities and the full workbook local. Review account data-use settings before live requests. No fine-tuning, external web search in the agent, Kaggle work or new frontend framework is planned. Kaggle does not help the cloud critical path.

## Working rule for the next implementation turn

Implement **one stage at a time**, show its actual exit evidence, and check that prior business invariants still hold before moving on. Next: finish one complete live typed cloud order when account/service capacity permits, then begin Stage 2. Manual human voice testing remains deferred to the user.
