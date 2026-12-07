# Marico AI Retail Relationship Assistant

Implementation follows [IMPLEMENTATION_PLAN_V5.md](IMPLEMENTATION_PLAN_V5.md) and the supplied challenge. The evaluator brief remains a pre-implementation proposal until evidence is available.

## Current checkpoint: Stage 3 — text conversation controller

Stage 3 adds a persistent controller over the unchanged order-commit safeguards. It handles identity/permission, product/pack/quantity clarification, callbacks with separately confirmed future IST times, complaints, human requests, refusals, do-not-call, market insights, own-history enquiries, and one stock-aware cross-sell based on the supplied retailer hint. An opt-out cancels pending callbacks; it applies immediately without requiring identity or a second confirmation.

The default interpreter is a **bounded diagnostic rule parser**, explicitly identified in every response and test report. It is not an LLM, an unrestricted natural-language agent, or a voice prototype. English/Hindi templates and a small set of quantity expressions are supported for text testing. A loopback-only llama.cpp adapter is implemented and mock-tested; no model has been downloaded or run at this checkpoint. The verified voice-language list remains empty.

### Run the text diagnostic

```powershell
.venv/Scripts/python.exe -m scripts.chat
```

This idempotently imports the source and adds the Stage 2/3 runtime tables in the configured local database. A typical interaction is:

```text
yes
yes
Send 10 pieces of Parachute 500 ml
read the order back
Yes, change P001 to 15 pieces
/played
yes
```

`/played` is an **explicitly simulated playback-completion event**, not proof of spoken audio. `/stop` invalidates the current summary. `/state` shows the current controller state and `/quit` exits. Use `--contact TEST-0059` for the unavailable-P001 fixture or `--language Hindi` for Hindi text templates. Separate demo/scenario fixtures reset their data; ordinary interactive runs retain orders and stock.

### Reproduce the checkpoint

```powershell
.venv/Scripts/python.exe -m scripts.chat --demo --output results/stage3_demo.json
.venv/Scripts/python.exe -m scripts.verify_stage3
```

The demo uses a temporary database and leaves the configured database unchanged. The verification report distinguishes the **19 supplied diagnostic-text fixtures** from live-model and voice results. Scenario coverage is extracted from the actual JUnit results and matched to workbook scenario IDs; it is not inferred from test counts.

For later local-model integration, start the configured llama.cpp server separately and run `scripts.chat --interpreter local`. The adapter only accepts loopback HTTP, constrains output to the typed action schema, and fails to clarification when unavailable. It does not silently switch to rules or a remote provider. Model-generated wording is never used for prices, stock or tool-success claims. The application still verifies literal assent, source numbers, product resolution and summary completion.

Turn IDs prevent replaying an addition or callback. If execution is interrupted after a tool write, the retry returns `TURN_UNCERTAIN` with the current draft rather than repeating the action. Operators should inspect/reconcile the draft; this is intentionally a safe partial recovery, not automatic crash repair.

### Remaining scope

No microphone, TTS, actual playback, browser interface or live LLM validation is included yet. Full contact-attempt/callback execution scheduling, statistical replenishment ranking, cross-call preferences, inbound assistance and production authentication remain later checkpoints. Basic calling-window/DNC gates and current-retailer isolation are already enforced. Threshold-based peer recommendations are not used; no other retailer's raw data is sent to interpretation.

## Stage 2 — transactional order core retained

Stage 2 builds on the validated Stage 1 foundation. It adds persistent, retailer-scoped sessions; exact SKU cart edits; full authoritative summaries; playback/version-bound confirmation; transactional stock reservation; idempotent receipts; and audit evidence. An additive runtime migration preserves the original source schema and data.

The Stage 2 demonstration uses **typed Python inputs and simulated playback-completion events**. It remains an independent regression checkpoint underneath the Stage 3 text controller.

### Initialise and exercise Stage 2

```powershell
.venv/Scripts/python.exe -m scripts.import_workbook
.venv/Scripts/python.exe -m scripts.migrate_orders
.venv/Scripts/python.exe -m scripts.demo_orders --output results/stage2_demo.json
.venv/Scripts/python.exe -m scripts.verify_stage2
```

The demo uses an isolated temporary database. For R063, it changes P001 from 10 to 15 pieces, prepares the full summary, simulates completed playback, explicitly confirms, and retries confirmation. The result is one reserved order for **INR 2,640**, with distributor stock decreasing from 26 to 11. The default database is not modified by the demo.

`OrderEngine` is an internal controller service, not a public model tool. A future browser/voice controller must issue fresh input IDs and pass playback events only from the current session. `ActionProposal(action="confirm")` cannot independently commit an order. Unknown boxes/litres require clarification before canonical sellable-unit input; no conversion is guessed. The English summary template and small English/Hindi assent whitelist are conservative core mechanisms, not verified conversational language support.

Order capture reserves synthetic distributor inventory; it is not shipment or delivery and does not update retailer on-hand stock. Existing stock status/update timestamps retain their source-snapshot meaning; use `available_units` for live available-to-promise checks.

### Regression checkpoints and repository

- `scripts.verify_stage1` retains the original foundation checks.
- `scripts.verify_stage2` retains the Stage 1 + 2 gate; `scripts.verify_stage3` runs the entire current suite.
- `results/stage2_verification.json` and `results/stage2_tests.xml` contain actual local evidence.
- `.github/workflows/tests.yml` runs the cumulative gate and typed demo on pushes to `main` and pull requests. GitHub execution status is separate from local results.
- Repository: [a4Aaaryan/marico-take-home](https://github.com/a4Aaaryan/marico-take-home). Tested stage checkpoints are pushed to `main`.

## Stage 1 — foundation retained

Implemented:

- Project environment with pinned application dependencies and a transitive dependency lock.
- Typed action, session, playback, recommendation, and tool-result contracts.
- Validated settings with a single simulation clock and a **10 December 2026, 3:30 PM IST** soft submission deadline.
- Standard-library XLSX reader that respects sheet relationships, inline/shared strings, and sparse cell coordinates.
- Workbook schema, key, reference, numeric, unit-price, snapshot, and preference checks.
- SQLite data foundation with exact integer-paise prices, constraints, source fingerprint, and atomic import.
- Non-destructive re-import: identical input is a no-op; a different source or schema requires an explicit migration/new database.
- Repeatable regression gate and machine-readable verification artifacts.

The original foundation remains covered by regression tests. Extension feature flags remain off.

## Setup on Windows PowerShell

Run commands from the project directory. The current environment uses **Python 3.12.0** because it is available on this laptop. V5 proposed Python 3.11; model compatibility will be checked before selecting the voice environment.

```powershell
uv --cache-dir .cache/uv venv .venv --python python --system-site-packages
uv pip install --python .venv/Scripts/python.exe --cache-dir .cache/uv -r requirements.lock.txt
```

The existing virtual environment can see system packages, including a CPU-only PyTorch installation. Stage 1 does not depend on PyTorch or other global model packages. GPU detection by `nvidia-smi` alone does not establish CUDA-enabled inference. Model installation and combined memory tests are a separate checkpoint.

Weights, caches, generated databases, secrets, and audio are excluded from Git. No API credentials are required for Stage 1.

## Profile the workbook

```powershell
.venv/Scripts/python.exe -m scripts.profile_workbook --output results/workbook_profile.json
```

For a different location, pass `--workbook "C:/path/to/input.xlsx"`. The source file is read only.

Verified contents: 100 retailers, 20 SKUs, 1,000 purchase summaries, 200 inventory rows, 100 preferences, and 19 scenarios. The report also records README discrepancies, language distribution, DNC retailers, snapshot alignment, and the workbook SHA-256.

## Initialise the data foundation

```powershell
.venv/Scripts/python.exe -m scripts.import_workbook
```

Defaults come from `config.json`. Relative workbook and database paths resolve against the config file directory, independently of the shell's working directory. You may also pass `--config`, `--workbook`, and `--database` explicitly.

The default database is `runtime/marico.sqlite3`. Repeating this command **does not restore deducted stock or reset changed preferences**. To create an independent fixture database, select a new path:

```powershell
.venv/Scripts/python.exe -m scripts.import_workbook --database runtime/independent_fixture.sqlite3
```

Source inventory is preserved in `source_units`; `available_units` starts at the same value and is reserved for later order processing. Retailer-reported on-hand stock is not inferred or incremented by import.

## Run the regression checkpoint

```powershell
.venv/Scripts/python.exe -m scripts.verify_stage1
```

This runs the foundation tests against temporary databases, records actual test results, and verifies that the workbook, challenge, final plan, and evaluator brief were not changed by verification.

Artifacts:

- `results/workbook_profile.json`: data profile and source fingerprint.
- `results/stage1_verification.json`: checkpoint result, source hashes, and implementation boundary.
- `results/stage1_tests.xml`: actual test-run evidence.
- `results/environment_stage1.json`: Python/package/GPU/disk probe, with voice explicitly unverified.

To run the complete test suite as later components are added:

```powershell
.venv/Scripts/python.exe -m pytest -q
```

Keep this suite passing before and after each integration. Existing foundation tests must remain part of later-stage verification.

## Next checkpoint

Integrate and measure the actual local STT, language-model and TTS runtime on the target laptop, then connect the browser audio/playback events. Retain all text and order checks, test real microphone speech, and record actual combined memory and latency. The current diagnostic rule parser and simulated playback events must not be used as evidence that voice or the language model works.
