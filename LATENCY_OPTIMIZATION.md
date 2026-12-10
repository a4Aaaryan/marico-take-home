> Historical implementation checkpoint. Final runtime, TTS settings and startup instructions are in [README](README.md) and the [presentation runbook](DEMO_RUNBOOK.md).

# Latency optimization checkpoint

Branch: `full-duplex`; `main` unchanged. No live API probes, retries, model substitutions or paid synthesis were used. Full duplex remains experimental; TTS and the default voice mode are unchanged.

## Results

The original full-suite baseline was **554 passed / 14 failed**. Historical fixtures expected obsolete verifier schemas, extra post-transaction model calls, old cooldown/readiness behaviour or English-only wording. Those expectations were aligned with current behaviour while retaining the assertions about authorization, amounts, immutable orders and single execution. Unadvertised tools are now rejected before language changes or other effects.

The complete suite subsequently passed **586 tests**. Focused checks also cover both push-to-talk output modes, cancellation after commitment, pending batch questions, wrong-product prices with and without annotations, and publication suppression. Browser evidence uses synthetic microphones and injected providers, not human speech or live semantic validation.

[Payload comparison](results/latency_comparison.json) uses the same seven scripted scenarios with independent flags disabled/enabled in this build. These are actual serialized AIRouter-compatible request sizes; the disabled profile is a controlled baseline, not a historical network capture.

| Scenario | Flags disabled: requests | All flags enabled: requests |
|---|---:|---:|
| Ordinary conversation / simple language switch | 1 / 1 | 1 / 1 |
| Pure cart edit | 3 | 1 |
| Two independent products, sequential legacy proposals | 4 | 1 |
| Product price enquiry | 3 | 3 |
| Full review / final approval | 1 / 2 | 1 / 2 |

Aggregate payload: **480,468 → 291,229 bytes (39.39% reduction)**; requests: **15 → 10**. This does not establish a token reduction, live latency, p50/p95 or model accuracy. Those remain unmeasured.

## Changes and safeguards

- `duplex.py`, `turn_execution.py`, `sarvam_realtime.py`, browser controls: preserve originating generations, reject stale queued publications, reconcile suppressed receipts once, buffer early finals until the browser boundary, retain ordered finals and reject incomplete/conflicting speech. Length-limit capture is discarded rather than executed as a complete request.
- `latency.py`, provider transports, call review: request purposes, payload components, cached/reasoning tokens when reported, completion/failure/blocking status, costs, context/tool/verification timing, endpoint/finalization/queue timing and cancellation drain. Server and browser durations stay in their own clock domains. Overlapping STT is not summed as sequential work. Missing billing/token reports remain unknown.
- `agent_projection.py`, `agent_reply.py`: model-visible state/fact deltas, unchanged history window, compact delivery metadata, current quantities overriding removed lines, complete internal verifier evidence. Previously sent signed messages are not rewritten.
- `agent_tools.py`, `agent_batch.py`, `agent_loop.py`, `agent_ack.py` reuse: cached schemas and conservative subsets; up to eight distinct ordinary-state cart edits through existing source/privacy/quantity/stock validators. The full envelope and operation budget are checked first. Items execute sequentially with cancellation between transactions. Unresolved items survive subsequent successes and block review. Ambiguous/repeated SKU batches and review corrections use existing tools instead.
- Eligible pure edits can request an authoritative backend acknowledgement. Missing/uncertain routing metadata, extra questions, conditions, failures or pending reviews retain normal conversation. Both transports track acknowledgement presentation/recovery. Fast acknowledgements still use normal finishing, persistence, memory and receipt mechanisms. Independent commercial-prose and approval verification remain intact.

## Configuration and rollback

All four consequential flags default to **false** in `Settings.latency`: `compact_context`, `tool_subsets`, `cart_batch`, `cart_ack`. Enable separately with `--latency-compact`, `--latency-tools`, `--latency-batch`, `--latency-ack`, or together with `--latency-optimized`. The eight-second soft target is observation only. Request/tool/call limits are unchanged.

```powershell
.venv\Scripts\python.exe -m scripts.serve --model luna --duplex --latency-optimized
```

For an existing database use `--database "<existing path>"`; this refuses a missing file and cannot be combined with `--temporary`. Roll back by restarting without the affected latency flags, retaining the same database. No migration or reset is required.

## Manual acceptance still required

1. In both modes: identity/consent, multilingual switch, one edit, several products and a mixed edit/pricing objection; inspect the exported request purposes and sizes.
2. Try missing quantities before/after successful items, repeated SKUs, conditional requests, an interrupted increment and a retry. Verify quantities once and pending questions retained.
3. Correct a review, interrupt it, begin approval before display, approve the fresh version, then ask for the receipt. Check one order and exact totals.
4. Interrupt during inference/verification, End/opt out, pause mid-sentence, speak beyond the capture limit, mute/unmute and test speaker echo. Check explicit unprocessed speech and cancellation drain.
5. Only when explicitly enabling paid TTS, measure real first audio and barge-in on the actual microphone/speakers. Compare enough live samples before quoting p50/p95.

Selective verification and routing hints still depend on model semantics. The synchronous provider request may continue until completion/timeout after interruption and may be billable. Cancellable transport, speculative inference, LLM streaming and trusted catalogue-component rendering are deferred until profiling justifies them. No abandoned worker threads or weaker verification were introduced.
