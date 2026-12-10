> Historical implementation checkpoint. Final runtime, TTS settings and startup instructions are in [README](README.md) and the [presentation runbook](DEMO_RUNBOOK.md).

# Full-duplex trial

Branch: `full-duplex`, based on stable `main` checkpoint `3b8ad84`. Experimental and off by default. No changes have been merged into `main`. Existing push-to-talk remains available.

The opt-in latency checkpoint, measured payload/request comparisons and rollback instructions are in [LATENCY_OPTIMIZATION.md](LATENCY_OPTIMIZATION.md).

Recovery checkpoint: review `(6)` contained successful realtime transcripts followed by `AIROUTER_COOLDOWN`, not an STT failure. The original provider failure was lost when the preceding push-to-talk request was cancelled; its exact cause cannot be recovered from that log. Cooldowns now preserve the cause, timeout/network backoff is 10 seconds, malformed answers do not impose a shared cooldown, and blocked attempts do not consume the request budget. Push-to-talk clears its stale “processing” notice and reports transcription/model/verification progress. Exports and `/health` expose safe provider diagnostics without making a probe. Five focused offline cases plus the two-mode recovery browser check passed with zero paid requests; live provider recovery remains unverified.

Start a separate trial instance:

```powershell
.venv\Scripts\python.exe -m scripts.serve --temporary --model luna --duplex --port 8001
```

Open http://127.0.0.1:8001, choose **Hands-free**, then Start. Existing ignored `.env` credentials are reused. Starting a hands-free call connects to paid Sarvam realtime STT; speech-gated audio is submitted automatically. The default keeps assistant TTS off. Add `--tts` only when explicitly ready to spend speech credits and test spoken interruptions. This flag applies to that instance; it does not edit `config.json`.

## Behaviour and decisions

| Decision | Benefit | Trade-off |
|---|---|---|
| Separate `/ws/duplex` protocol behind a feature flag | Preserves push-to-talk and the existing single-call lease | Two transport paths to maintain |
| Continuous stateful 16 kHz capture; local endpointing and Saaras v4 manual boundaries | 20 ms frames, 300 ms pre-roll, partial captions, no VAD/translation LLM calls; idle silence is not uploaded | Energy thresholds and echo cancellation need real-device tuning |
| One business worker with cooperative cancellation and transaction admission | Stops superseded tools; preserves completed mutations and receipts | An in-flight synchronous provider request must settle and may still be billed |
| Delivery ledger and speech-start freshness | Unpresented or newly presented reviews cannot authorize older speech | Uncertain timing fails closed and needs a fresh answer |
| Reuse verified-response HTTP MP3 playback | Immediate local pause/flush without changing providers | Provider buffering and real spoken latency remain unmeasured; PCM playback is deferred |

Endpointing currently uses 600 ms silence plus 180 ms grace; speech resuming inside that window stays in one utterance. Candidate interruptions duck playback; 240 ms sustained speech confirms interruption. Short utterances retain a 120 ms minimum. These are configurable candidate settings, not human-validated thresholds.

Accepted final utterances run FIFO in a queue of four. New credible speech cancels active work, not successful writes; unexecuted cancelled actions are superseded. Queued requests are not silently replaced. Overflow, missing frames and STT failures explicitly report unprocessed speech; there is no automatic replay. Mute/disconnect releases capture. Pending unfinalized speech and requests left on end are identified in diagnostics.

Cancellation and transaction admission share a lock: if the transaction wins, it settles before cancellation is accepted; if cancellation wins, no new transaction is admitted. Audio/STT and playback continue independently of the one business worker. Displayed review approval remains bound to the exact cart version. Audio-only approval requires completion before speech starts. Callback/preference questions use equivalent presentation freshness. No commercial sentence enters TTS before the existing verification path.

## Manual acceptance

1. Establish identity/permission, request multiple products, and pause briefly between a product name and its pack. Check one final utterance and the correct draft.
2. With TTS explicitly enabled, interrupt a review with a quantity correction. Check playback stops, the old review becomes unusable, and the new full review requires fresh approval.
3. Ask about a discount, record a ticket, switch Hindi/English, approve a fresh displayed review and ask for the receipt. Check one order and persistent ticket references.
4. Try speech begun before a review appears, conditional approval, repeated interruptions, quiet acknowledgements, speaker echo, background noise, mute/unmute, End and Do not call during processing. Export the call review.

Offline evidence: [63 focused checks](results/duplex_validation.json), [browser journey](results/duplex_browser.json). Browser capture used synthetic audio, fake STT and scripted actor/verifier. It also tested actual local audio playback interruption and both resampling rates. It does **not** establish Sarvam connectivity, microphone echo performance, pronunciation or live conversation quality. The 2.5-second first-audio target is not established; existing model round trips remain a latency constraint. No schema migration or database reset is required. Delivery metadata is session-local and exported without raw audio/credentials. Push-to-talk Stop/End also signal cooperative cancellation; its existing review policy remains intact.

API contracts checked against [Sarvam realtime STT](https://docs.sarvam.ai/api/api-guides-tutorials/speech-to-text/realtime-streaming) and [HTTP streaming TTS](https://docs.sarvam.ai/api/api-guides-tutorials/text-to-speech/streaming-api/http-stream), 9 December 2026. Realtime uses `auto` language detection and `or-IN` for Odia; TTS keeps its existing language mapping.
