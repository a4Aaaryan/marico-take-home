# Retail Desk UI

Branch: `ui-overhaul`, based on `full-duplex` at `ceba80c`. FastAPI, vanilla JS and existing voice transports remain in place. No new model/speech calls, framework dependencies, database migrations or transaction paths.

- **Live Desk:** chronological telephone transcript; persistent audio/microphone controls; versioned order register; retailer context; transaction journal. Navigation keeps the desk mounted and visible during an active call.
- **Call Queue:** existing scheduling decisions, reasons, search and language/eligibility filters. Selection never starts a call or overrides admission.
- **Ledger:** confirmed orders, inventory, retailer history/memory, follow-ups and sanitized audit events. Records come from the runtime engine's SQLite database, including temporary databases.
- **System & Impact:** actual provider configuration, five business decisions, database statistics, existing hypothetical commercial/capacity models and six surprise-scenario fixtures.

## Database and receipts

`app/demo_read_model.py` exposes read-only, snapshot-consistent projections through `/api/demo/{summary,orders,inventory,retailers,events,exceptions,system}` and order/retailer detail routes. Views require a loopback client and reject cross-origin requests. Queries use explicit output fields, bound parameters and capped pages. No session capabilities, raw provider payloads or arbitrary SQL are exposed.

Receipts reuse `OrderEngine._receipt()`. Inventory before/after balances are reconstructed only when every reservation has an attributable audit event and the full reservation history reconciles with immutable source stock and current availability. Otherwise historical balances are unavailable. The current balance is separate from the balance immediately after a historical order.

WebSocket events coalesce asynchronous read refreshes. Session epochs and cancellable fetches discard stale projections. Cancelled replies trigger reconciliation; refresh failures never resend mutations. Receipts are keyed by order ID and remain accessible in the Ledger after call end/refresh, subject to database lifetime. Draft reservations are labelled projected; actual stock is never deducted by the UI.

## Presentation safety

Existing functional DOM IDs and recorder/audio lifecycles are retained. Display acknowledgements use the originating transcript node and current response/version, with shared hidden/detached/clipping checks. Long replies expand the transcript for complete display. Operator drawers are non-modal; obscured transcript nodes cannot acknowledge presentation. No typed chat, manual approval or alternate transaction controls were added.

## Offline evidence

- Initial relevant backend baseline: 104 passed.
- Complete backend regression run: 589 passed (one existing dependency deprecation warning).
- New UI acceptance: six checks covering viewport widths, active navigation, hidden review rejection, stock/receipt correctness, JSON/PDF and persistence.
- Existing push-to-talk browser journey: ten checks passed with fake speech providers.
- Full-duplex browser evidence: `results/duplex_browser.json` (synthetic microphone and scripted actor/verifier).
- UI evidence: `results/ui_overhaul.json`; preview screenshots alongside it.

Zero paid API requests during validation. Real microphone, pronunciation, conversation quality and full-duplex acoustic acceptance remain manual checks. TTS configuration remains disabled. No real server is started by these verification scripts after they finish.

To return to the previous UI, switch to `full-duplex`; this overhaul changes no database schema. Keep existing launch/provider/voice flags and `--database` selection when reviewing this branch.
