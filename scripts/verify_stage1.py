"""Run the Stage 1 regression gate and save actual, machine-readable evidence."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET

from app.workbook import profile_workbook


def main():
    root = Path(__file__).resolve().parents[1]
    results = root/"results"
    results.mkdir(exist_ok=True)
    originals = [root/"Marico_Synthetic_Data.xlsx", root/"Marico_Candidate_Challenge (002).docx", root/"IMPLEMENTATION_PLAN_V5.md", root/"MARICO_EVALUATOR_BRIEF_V2.md"]
    def hashes():
        return {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in originals}
    before = hashes()
    _, profile = profile_workbook(originals[0])
    run = subprocess.run([sys.executable,"-m","pytest","-q","tests/test_workbook.py","tests/test_database.py","tests/test_contracts.py","--junitxml",str(results/"stage1_tests.xml")], cwd=root)
    after = hashes()
    suites = ET.parse(results/"stage1_tests.xml").getroot().findall("testsuite")
    report = {
        "stage": 1,
        "scope": "project foundation, shared contracts, workbook validation, atomic data import",
        "passed": run.returncode == 0 and before == after,
        "test_counts": {k:sum(int(s.get(k,0)) for s in suites) for k in ["tests","failures","errors","skipped"]},
        "source_files_unchanged": before == after,
        "source_sha256": after,
        "dataset_counts": profile["row_counts"],
        "simulation_time": "2026-11-20T17:00:00+05:30",
        "soft_deadline_ist": "2026-12-10T15:30:00+05:30",
        "implemented": ["configuration","shared_contracts","workbook_profile","validated_sqlite_import","stage1_regression_gate"],
        "not_implemented": ["order_engine","conversation_controller","voice_runtime","browser_interface","recommendations","cross_call_memory","inbound_assistance"],
        "paid_api_requests": 0,
    }
    (results/"stage1_verification.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({k:report[k] for k in ["stage","passed","test_counts","source_files_unchanged"]},indent=2))
    raise SystemExit(0 if report["passed"] else 1)


if __name__ == "__main__":
    main()
