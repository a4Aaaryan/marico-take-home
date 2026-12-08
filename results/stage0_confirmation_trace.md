# Stage 0 confirmation trace

Read-only inspection of the existing disposable manual-call database (`browser_demo_8p5sdnxv`), 8 December 2026. No transcript text or credentials are stored here.

1. `SUMMARY_PLAYING` followed the two-item draft; audit recorded `summary_prepared`.
2. Audit then recorded `summary_invalidated` with reason `stopped`. No `summary_playback_completed` event appears.
3. The two subsequent retailer turns each produced model action `confirm`, but their recorded target state was `DISCOVERY` and both replies were `CONVERSATION`.
4. A separate typed run using the real local Qwen model, the same two-item draft, completed playback and the first quoted approval sentence returned `ORDER_CAPTURED` with two order lines.

Conclusion: the recorded call lost its readback before approval. The log does not identify whether the user pressed Stop, pressed the microphone during playback, or a browser playback event caused Stop. The generic fallback then concealed the missing readback and trapped the conversation. The next-stage fix must preserve valid completed readbacks and recover with a fresh summary when playback was interrupted; it must retain the backend's explicit approval, playback, cart-version and idempotency checks.

Stage 0 checks: 29 dialogue/environment regressions and 16 browser transport checks passed, without paid API use. A separate opt-in cloud probe made one 37-character TTS request and transcribed its 2.96-second generated clip; both passed (complete-response times 0.931 s / 0.975 s, not first audio or human voice validation). Gemini 3.8 returned 503 twice; Gemini 3.6 timed out once. Model listing succeeded. Stop paid retries until the next implementation checkpoint. No cloud order completion is claimed.
