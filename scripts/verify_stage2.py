"""Cumulative Stage 1 + 2 gate, with source preservation and actual test evidence."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET


def main():
    root=Path(__file__).resolve().parents[1]
    results=root/'results'
    results.mkdir(exist_ok=True)
    sources=['Marico_Synthetic_Data.xlsx','Marico_Candidate_Challenge (002).docx','IMPLEMENTATION_PLAN_V5.md','MARICO_EVALUATOR_BRIEF_V2.md']
    def fingerprints():
        return {name:hashlib.sha256((root/name).read_bytes()).hexdigest() for name in sources}
    before=fingerprints()
    run=subprocess.run([sys.executable,'-m','pytest','-q','tests/test_workbook.py','tests/test_database.py','tests/test_contracts.py','tests/test_orders.py','tests/test_order_migration.py','--junitxml',str(results/'stage2_tests.xml')],cwd=root)
    after=fingerprints()
    suites=ET.parse(results/'stage2_tests.xml').getroot().findall('testsuite')
    report={
        'stage':2,'scope':'scoped transactional order core; includes all Stage 1 regressions',
        'passed':run.returncode==0 and before==after,
        'test_counts':{key:sum(int(s.get(key,0)) for s in suites) for key in ['tests','failures','errors','skipped']},
        'source_files_unchanged':before==after,'source_sha256':after,
        'simulation_time':'2026-11-20T17:00:00+05:30',
        'implemented':['stage1_foundation','additive_runtime_migration','session_scoped_identity_and_distributor','dnc_and_window_gates','versioned_cart','grounded_summary','playback_cancellation_and_completion','explicit_confirmation','atomic_stock_reservation','idempotent_receipt','audit_evidence','restart_recovery'],
        'not_implemented':['natural_language_controller','callbacks_and_complaints','full_contact_scheduler','voice_runtime','browser_interface','recommendations','cross_call_memory','inbound_assistance'],
        'voice_validated':False,'verified_languages':[],
        'conversation_scenarios_passed':None,
        'note':'Core invariant tests are not end-to-end conversation or voice scenario passes.',
        'paid_api_requests':0,
    }
    (results/'stage2_verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8',newline='\n')
    print(json.dumps({key:report[key] for key in ['stage','passed','test_counts','source_files_unchanged']},indent=2))
    raise SystemExit(0 if report['passed'] else 1)


if __name__=='__main__':
    main()
