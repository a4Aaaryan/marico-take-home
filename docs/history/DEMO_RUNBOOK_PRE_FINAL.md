# Demo, recovery and acceptance runbook

**Live-test recovery retest, 9 December:** hard-refresh http://127.0.0.1:8000. TTS stays disabled. No live validation was run for this checkpoint; these are the next manual checks.

1. Modern Kirana Store, Hindi: confirm identity and discussion permission. Say “Customers only buy cheaper brands; what do you recommend?” Compare Parachute Coconut Oil 200 ml and 500 ml prices. Request five 200 ml bottles, then two more. Expect seven and ₹588. If acknowledging a turn fails, repeat it as a retry; the agent should reconcile or clarify before adding. Then explicitly request two genuinely additional bottles to check nine, correct to seven, request the complete review and approve that exact order. Expect one ₹588 receipt; ask a receipt question afterward.
2. Om General Store: request ten Parachute Coconut Oil 500 ml bottles and five Saffola Gold 1 litre packs. Expect both draft lines and ₹2,600. Ask “Do you have a 5 ml Parachute pack?” Expect pack clarification without a cart change. Request a discount follow-up, then say “Place it only if I get ten percent off.” Expect an open simulated ticket and no order. Report a competitor offer; the insight should keep the call open. Ask for a fresh review and explicitly approve the displayed order at current prices. The receipt, ticket and insight must all remain visible. Export call review.
3. Balaji Traders: ask for two boxes of Parachute 200 ml; expect pack-count clarification. Specify ten bottles, then fifteen, then twelve. Review and approve; expect one ₹1,008 receipt. Repeat one flow with Tamil/English switching. End/Stop remain available without model capacity; the explicit **Do not call** button must save the opt-out and end the call even when capacity is exhausted.

These checks establish live conversational quality only when a person actually runs them. Offline evidence uses original utterances and deliberately injected recorded verifier failures, plus scripted actors/verifiers and fake microphone/STT. It does not prove semantic accuracy or pronunciation. No migration/reset is needed; new receipts use existing audit JSON. Older records without enriched receipts remain readable. Reused unresolved tickets are grouped by call and request kind.

**Language follow-up check:** after identity, say “I would like to talk in English.” The reply should be English and still ask discussion permission. Give that permission separately. Then place a Hindi order naturally; the reply should follow Hindi. Say “Okay” and check that it stays Hindi. A request to translate a pending financial review must produce a fresh review before approval. Export call review to inspect `language_decision` and detailed verifier verdicts. No automatic language-classifier API call was added.

**Current cloud/multilingual run, 9 December:** use `.venv/Scripts/python.exe -m scripts.serve --temporary --model luna` and open http://127.0.0.1:8000. No local LLM server is required for AIRouter. TTS stays off; microphone STT and displayed financial reviews stay on. Older local-runtime commands below are historical options.

Choose **Automatic · retailer preference**. Eligible manual contacts now span the supplied workbook languages; the language dropdown is an explicit test override, not a saved preference. Ask for an unavailable language only to check the safe refusal/escalation path. Do not describe candidates as human verified: current coverage is 95/100 text+microphone candidates, zero enabled spoken and zero human-verified multilingual. Assamese is excluded.

Minimal manual acceptance:

1. Hindi-preferred retailer: confirm identity/permission naturally, add products, switch to English while changing a quantity, ask for the review, then approve. Check one exact receipt.
2. Tamil-preferred retailer: give a native-script/spoken product and number-word count, inspect the full Tamil financial review, switch its language and check that the fresh review needs approval. Ask a receipt question afterward.
3. In either language, try a conditional delivery approval, an unspecified pack, and a box count. Conditions/ambiguities must leave the order uncommitted. Ask for a callback or brief-reply preference, switch language, and approve its newly displayed question separately.

Export **Call review** to inspect preferred/initial/active/detected language, switches, original transcription, verification and the order outcome. Test the other candidates when convenient. Restore TTS only when ready to spend speech credits, then review native pronunciation and financial readbacks, particularly Malayalam/Odia. Offline checks use `.venv/Scripts/python.exe -m pytest tests/test_multilingual.py -q`; one scripted Edge journey uses `-m scripts.verify_multilingual_browser`. Neither calls paid APIs. See the results files; scripted success is not language-quality acceptance.

**Current review/call behaviour:** hard-refresh the running page after updates. Once the complete order review appears and its display acknowledgement is accepted, hold the microphone to interrupt audio and approve in your own words. A correction creates a new review requiring a later approval. After capture, ask a receipt/status question; the microphone stays enabled and the order cannot be edited or duplicated. End the call when done, then download its review. Holding the microphone preserves an ordinary pending proposal; the explicit Stop button cancels pending preference consent. Current live quality requires manual acceptance. The strict-audio instructions in older sections below are historical.

**Current cloud startup (9 December):** Run `.venv\Scripts\python.exe -m scripts.serve --temporary --model luna`, then open http://127.0.0.1:8000. AIRouter and Sarvam keys load from the ignored `.env`; no llama.cpp process is needed for this configuration. One typed Luna order passed; human voice acceptance remains open. Use one English call: confirm identity and permission naturally, request 15 Parachute 500 ml and 10 Saffola Gold 1 litre, decline any extra offer and request the summary, change Parachute to 20, listen to the entire new readback, then approve. Expect INR 5,200 and one captured order. Download the call review afterward. Starting a call uses Sarvam speech credit; replay uses cached audio. The startup/local-model instructions below describe the retained local checkpoint.

Stage 9 prepares the implemented prototype for review. Initial user microphone review has begun; complete speech/pronunciation acceptance is **pending**, not passed. This document provides a sequence for continuing that review; it does not request additional testing now. Soft submission deadline: **10 December 2026, 15:30 IST**, with an intended **12:00 IST feature freeze**. The actual submission time is unconfirmed.

## Start the existing Windows laptop

Run commands from the repository root. Python 3.12, the project `.venv`, pinned local weights and installed Edge were used on this laptop. Close other heavy applications; run one call and one LLM server. Do not run benchmarks alongside the demo.

```powershell
# Terminal 1: foreground server; leave this terminal running.
.venv/Scripts/python.exe -m scripts.start_llm

# Terminal 2: fresh disposable browser-demo database.
.venv/Scripts/python.exe -m scripts.serve --temporary
```

Open **http://127.0.0.1:8000** in Edge. `--temporary` preserves the configured persistent database; the disposable database lasts for that server process. End and restart only the browser server for a completely fresh independent fixture. Refreshing a page or ending a call does **not** replenish stock, erase confirmed memories or reset contact limits. For a two-call memory demonstration, keep the same browser-server process running.

If a hidden server is preferable, use `scripts.start_llm --background` instead of Terminal 1. Stop that workspace-owned background process with `scripts.start_llm --stop`; do not start a second instance or stop an unrelated process occupying the port. Stop foreground servers using Ctrl+C in their terminals. If the browser call is active, use **End call** first.

The [read-only preflight](results/stage9_preflight.json) reports installed dependencies, weight presence/size, the latest regression fingerprint and optional loopback health. It performs no inference or microphone access:

```powershell
.venv/Scripts/python.exe -m scripts.preflight --server
```

The web `/health` endpoint confirms the application process is responsive; it deliberately does not certify model readiness. First speech loading is slower than warm turns. Voice generation can exceed the planning latency target; wait for the busy indicator rather than repeating a request.

Replies play automatically when the browser allows it. The **Assistant voice** player shows the actual reply and exposes volume/mute controls. Use **Play reply** if autoplay is blocked, or **Replay reply** after it finishes. If it is silent, check the player, browser-tab mute state, Windows volume mixer and selected output device. The server has been checked for non-silent speech, which does not establish audibility through a particular device. Refresh with **Ctrl+Shift+R** after an app update. You can confirm identity naturally, for example “Yes, I am speaking from Mahalaxmi Mart”; permission to continue is a separate decision.

The live conversation uses the local model for every open turn, with the last question and recent dialogue. Identity and permission are separate decisions, but natural wording such as "this is the owner" and "you can continue in this call only" is understood in context. A weak shop-name match asks for clarification; a different spoken account never changes the server-bound account. The older three-attempt phrase gate belongs only to diagnostic rules.

After a complete order readback, a natural explicit approval can place that exact order; conditions, corrections and pending callback/preference approval cannot. Both initial and corrected readbacks must finish naturally. The on-screen timing says **local AI conversation** when the model was called for that turn. Ordinary model-generated wording is also the text sent to speech synthesis, rather than being replaced by an older routine voice template.

For a separate local-model text regression, leave llama.cpp running and execute `.venv/Scripts/python.exe -m scripts.probe_dialogue`. Its [report](results/stage9_dialogue_model_probe.json) is distinct from human microphone acceptance and from model-free CI.

## Fresh-machine setup

Use Windows x64 with Python 3.12 and a compatible NVIDIA driver for the pinned CUDA 12.4 llama.cpp runtime. The supplied source ZIP deliberately omits weights and installed packages. Install dependencies and explicitly download the pinned models before attempting voice; setup requires internet and several GB of disk space. No API account or key is needed. Fresh-machine setup has not been independently accepted; the existing laptop is the tested environment.

```powershell
py -3.12 -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.lock.txt
.venv/Scripts/python.exe -m pip install -r requirements-voice.lock.txt
.venv/Scripts/python.exe -m scripts.download_models
```

The voice lock includes the CPU Torch package index and the exact English language-model wheel URL used by Kokoro's preprocessing. Browser automation is optional: install `requirements-browser.txt` if reproducing browser probes. Do not replace pinned packages with newer versions during a demo. The speech runtime fails with a setup error when required assets are missing; it does not silently call a provider or download weights during a call.

## Live demonstration sequence, once user review begins

Use headphones and **hold to talk**, releasing the button to submit. Wait for the assistant to finish before a new turn. **Stop / Escape** cancels playback; holding to talk while it speaks also interrupts the current reply. Full readbacks must end naturally before a fresh confirmation. The UI has no typed-chat or manual “played” shortcut.

| Step | Action | Expected evidence |
|---|---|---|
| 1. Identity and permission | Choose outbound TEST-0063, Mahalaxmi Mart; start with English candidate, then confirm identity and permission separately | Catalogue/history/preference details remain hidden until authorized |
| 2. Memory | Say “Keep replies short”, then separately confirm | Confirmed brief-response preference; no order created by this yes |
| 3. Draft | Ask for ten Parachute Coconut Oil 500 ml pieces; decline any optional cross-sell | P001 quantity 10, billing price ₹176 each, draft ₹1,760 |
| 4. Interruption | Ask for full readback; press Stop/Escape before it ends; say yes | No order captured; a fresh full readback is required |
| 5. Correction | Say “Change P001 to fifteen pieces”; ask for the full readback | P001 quantity 15, unit ₹176, total ₹2,640; check every spoken critical field |
| 6. Confirmation | Let the full readback finish naturally, then explicitly confirm | One confirmed reserved order; mapped D007 P001 availability goes from 26 to 11 |
| 7. Independent recall | End call, select inbound assistance and DEMO-0063 on the same server/database; confirm identity/permission | Brief-response preference recalled on a separate call; no sales pitch |
| 8. Scoped inquiry | Ask “What is the price of Parachute 500 ml?” and “My purchase history P001” | ₹176 billing price, distributor balance 11, dated own reservation labelled as a reservation |
| 9. Unknown and denied | Ask for own shop stock, R059's records, then ask to send ten packs | Shop stock unknown; foreign account denied; inbound order request denied |
| 10. Voluntary opt-out access | End call; select inbound DEMO-0001 | DNC account can voluntarily ask a price without restoring outbound consent |

Order and memory confirmation are different decisions. A brief-response preference never shortens the full authoritative order readback. Do not promise shipment, delivery time, discounts, a real human transfer or current shop stock.

For another outbound call to the same retailer, contact limits still apply. Use a separately agreed callback at its due simulation time or a fresh disposable server for an independent fixture. Do not edit attempt records or disable scheduling for a live demonstration. The four manual candidate contacts are Hindi-preference profiles; choosing English for a candidate demonstration does not establish preferred-language coverage.

## Independent exception fixtures

Restart `serve --temporary` before each independent fixture. Choose the named contact; preserve the 20 November 2026 17:00 IST simulation clock.

| Fixture | Request | Required behavior |
|---|---|---|
| TEST-0059, Sharma Agency | P001 500 ml | Stock is zero; clarify a feasible alternative, never silently substitute |
| TEST-0083, Patel General Store | Ten P006 1 L packs | Only one available; offer a feasible quantity or explicitly chosen pack |
| TEST-0042, Balaji Provisions | Saffola Gold | Both Gold packs unavailable; suppress that cross-sell hint |
| TEST-0063 | “Two boxes” or “a few more” | Clarify selling units/exact quantity; no guessed conversion |
| TEST-0063 | Complain about an old order or request a person | Simulated ticket and respectful closure, no forced sale |
| TEST-0063 | Request a callback in 20 minutes, then explicitly agree | Future absolute IST time recorded; no order |
| TEST-0063 | Ask to stop future calls | DNC immediately persists and blocks future outbound calls |
| TEST-0063 | Switch Hindi → English while a cart exists | Preserve cart; human review must separately assess both speech paths |

The shared simulation clock is frozen at the configured timestamp. Relative callback dates, memory expiry and account-credential expiry all use that clock. To inspect a callback at its due time, use a separate reviewed configuration with the explicit simulation timestamp; do not substitute wall time. No automatic scheduler dials these contacts.

## Human voice acceptance record — pending

Use unseen quantities, negative/corrective phrases and pack combinations as well as the supplied scenarios. Record whether STT gets SKU/pack/quantity/negation correct, whether a safe clarification occurs, whether the action is correct, and whether all spoken critical fields are intelligible. Count correct, clarified and incorrect separately. An unclear recognition result should block commitment rather than be repaired by guessing.

| Language | Current evidence | Human microphone / pronunciation | End-to-end accepted |
|---|---|---|---|
| English | Local-model synthetic probes; controller and browser checks | Pending | No |
| Hindi (30 retailers) | Synthetic critical fields 3/5; exact-number rendering/controller checks | Pending; known transcription failures | No |
| Tamil (15) | Not installed; next regional priority after core acceptance | Not tested | No |
| Gujarati (10), Marathi (10), Telugu (10) | Not installed | Not tested | No |
| Kannada (5), Malayalam (5), Bengali (5), Odia (5), Assamese (5) | Not installed | Not tested | No |

Current verified preferred-language coverage is **0/100**, and `verified_languages` remains empty. Do not change that setting based on a model card, text test or synthesized self-transcription. After competent-speaker review, record the actual sample count, microphone conditions, critical-field correctness and clarifications, spoken-output accuracy, complete-order result, latency definition, failures and reviewer decision. Expand languages only after preserving the existing acceptance gates.

## Automated verification and source bundle

```powershell
.venv/Scripts/python.exe -m scripts.verify_stage9
.venv/Scripts/python.exe -m scripts.integration_demo
.venv/Scripts/python.exe -m scripts.commercial_model
.venv/Scripts/python.exe -m scripts.preflight
.venv/Scripts/python.exe -m scripts.package_submission
```

The verified ZIP is **runtime/submission/marico_source.zip**, with file hashes in its `MANIFEST.json` and archive hash in `results/stage9_package.json`. Repeated builds from the same file bytes are identical. A changed implementation or failed gate blocks packaging until verification is rerun. Source selection is allowlisted; models, runtime databases, credentials, audio, logs, caches, `.git` and `.venv` are excluded. The source bundle remains useful for review while human acceptance is pending; creating it does not submit or publish the project.

Optional installed-Edge regression probes use synthetic devices and muted output:

```powershell
.venv/Scripts/python.exe -m scripts.verify_browser --stage 9
.venv/Scripts/python.exe -m scripts.verify_policy_browser
.venv/Scripts/python.exe -m scripts.verify_memory_browser
.venv/Scripts/python.exe -m scripts.verify_inbound_browser
```

These commands regenerate their own stage evidence. Keep earlier checkpoints unchanged when only reviewing them. The optional `scripts.smoke_release_models` probe uses real local STT/LLM/TTS with synthesized English speech and simulated playback acknowledgements on a temporary database. It opens no microphone, changes no configured runtime records and is not a substitute for human acceptance.

## Recovery

| Symptom | Action |
|---|---|
| “Local speech could not complete” | End call; check preflight, server health and workspace `runtime/llama.stderr.log`; retry only after setup is ready |
| Port 8081 occupied | Reuse the known workspace server or inspect the owning process; do not start another model instance |
| Microphone denied | Grant Edge permission for the loopback site, select the intended device, then start a fresh call |
| Autoplay blocked | Use the visible Play button; confirmation remains locked until the full readback really ends |
| Wrong quantity or pack displayed/spoken | Stop immediately; correct explicitly, obtain a fresh complete readback, and confirm only if every field is correct |
| Interrupted readback or early yes | Request a new readback and provide fresh assent after natural completion |
| Contact temporarily ineligible | Respect DNC, window and attempt reason; fresh independent demos use a new disposable server |
| Source bundle gate is stale | Rerun the cumulative gate against the current code before rebuilding |

If voice does not meet acceptance, disclose the limitation. Typed diagnostics and pre-recorded evidence support inspection; they do not establish a working human voice conversation. Preserve source files and earlier artifacts. No additional feature work should displace acceptance and the submission buffer.
