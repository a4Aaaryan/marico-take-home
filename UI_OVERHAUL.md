> Historical implementation checkpoint. Final runtime, TTS settings and startup instructions are in [README](README.md) and the [presentation runbook](DEMO_RUNBOOK.md).

﻿# Industrial retail operations UI

Current branch: `ui-overhaul`. The industrial refinement supersedes the editorial styling at `663a1a5`; `ui-editorial-checkpoint` preserves that rollback point.

- **Call:** one instrument panel with transcript, current order and committed inventory evidence. Gray chassis, orange controls, sans-serif text and monospace financial values.
- **Retailers:** existing admission rules, queue filters, profiles and simulation clock.
- **Records:** orders, structured receipts, inventory, follow-ups and audit history.
- **Overflow:** system architecture, business decisions, economics, scale, diagnostics and scenarios.

Supporting pages and non-modal inspectors use the right-hand pane during calls. The transcript, recorder and audio player stay mounted. Navigation and viewport changes keep the latest financial review presentable; the existing visibility and version-binding guards remain unchanged. Long reviews may exceed the compact layout.

Presentation uses existing responses and read-only SQLite projections. Draft reservations remain projected. Confirmed inventory balances appear only with reconciled source/history evidence; unavailable historical balances remain unavailable. Receipts retain JSON export, printing and historical access. Cancelled responses still trigger database reconciliation without replaying actions.

The database journal uses the simulation clock; browser/tool observations are separately disclosed. The latest database order is restored after refresh and labelled as a global record, avoiding confusion with the current draft.

No changes to `app.js`, `audio.js`, `duplex.js`, `presentation.js`, `review.js`, backend routes, order logic, verification, providers, VAD or database schemas. Full-duplex microphone levels retain actual sample-based metering; push-to-talk shows its actual recording state without a fabricated level display. TTS remains disabled.

## Offline acceptance

The previous 589-test backend run and browser reports were treated as baseline evidence. The refinement received a fresh complete backend run: **589 passed**, with one existing dependency deprecation warning. Browser evidence and all five state captures at 1366×768 and 1920×1080 are indexed in `results/industrial_ui.json`.

The browser harness now waits for actual synthetic worklet samples before release, avoiding empty recordings during device warm-up. Its transaction acknowledgement check accepts the existing authoritative backend acknowledgement and validates its order reference. Production audio and acknowledgement behaviour were not modified.

All validation uses synthetic microphones and fake providers: **zero paid API requests**. Human speech quality, provider latency and acoustic full-duplex acceptance remain manual checks.

The existing running instance serves the updated static files; refresh to load them. Returning to `ui-editorial-checkpoint` restores the earlier UI without a database migration.

References supplied in the brief: [TX–6](https://teenage.engineering/products/tx-6), [Braun](https://secure-us.braun.com/en-us/design/design-and-innovation), [Industrial Technical](https://uiskills.design/playbooks/industrial-technical). No external dependencies or templates were imported.
