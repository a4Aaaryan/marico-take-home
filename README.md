# Marico AI Retail Relationship Assistant

Implementation follows [IMPLEMENTATION_PLAN_V5.md](IMPLEMENTATION_PLAN_V5.md) and the supplied challenge. The evaluator brief remains a pre-implementation proposal until evidence is available.

## Current checkpoint: Stage 2 — transactional order core

Stage 2 builds on the validated Stage 1 foundation. It adds persistent, retailer-scoped sessions; exact SKU cart edits; full authoritative summaries; playback/version-bound confirmation; transactional stock reservation; idempotent receipts; and audit evidence. An additive runtime migration preserves the original source schema and data.

The demonstration at this checkpoint uses **typed Python inputs and simulated playback-completion events**. Speech, natural-language interpretation, and the browser are not implemented yet. No preferred language is marked verified. The core checks are not equivalent to passing the 19 end-to-end conversation scenarios.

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
- `scripts.verify_stage2` runs the cumulative suite, including every Stage 1 test.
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

Integrate the natural-language conversation controller, scoped tools, and supplied exception scenarios with the tested order core. Preserve the foundation and order invariants. Voice setup remains a separately measured integration step; no performance or language claim is made yet.
