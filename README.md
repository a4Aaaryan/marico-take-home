# Marico AI Retail Relationship Assistant

Implementation follows [IMPLEMENTATION_PLAN_V5.md](IMPLEMENTATION_PLAN_V5.md) and the supplied challenge. The evaluator brief remains a pre-implementation proposal until evidence is available.

## Current checkpoint: Stage 1 — foundation

Implemented:

- Project environment with pinned application dependencies and a transitive dependency lock.
- Typed action, session, playback, recommendation, and tool-result contracts.
- Validated settings with a single simulation clock and a **10 December 2026, 3:30 PM IST** soft submission deadline.
- Standard-library XLSX reader that respects sheet relationships, inline/shared strings, and sparse cell coordinates.
- Workbook schema, key, reference, numeric, unit-price, snapshot, and preference checks.
- SQLite data foundation with exact integer-paise prices, constraints, source fingerprint, and atomic import.
- Non-destructive re-import: identical input is a no-op; a different source or schema requires an explicit migration/new database.
- Repeatable regression gate and machine-readable verification artifacts.

The order engine, dialogue, model runtime, and browser interface are later stages. There is no runnable voice product at this checkpoint. No language is marked verified and extension feature flags remain off.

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

Build the scoped order engine on this foundation: draft edits, authoritative summaries, playback/version confirmation, transactional reservation, structured receipts, and idempotency. Add meaningful order and privacy tests while keeping the Stage 1 suite green. Voice setup is a separately measured integration step; no performance or language claim is made yet.
