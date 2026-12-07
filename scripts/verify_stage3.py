"""Cumulative regression gate with separate diagnostic-text scenario evidence."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import xml.etree.ElementTree as ET

from app.workbook import profile_workbook


def main():
    root=Path(__file__).resolve().parents[1]
    results=root/'results'
    results.mkdir(exist_ok=True)
    sources=['Marico_Synthetic_Data.xlsx','Marico_Candidate_Challenge (002).docx','IMPLEMENTATION_PLAN_V5.md','MARICO_EVALUATOR_BRIEF_V2.md']
    def fingerprints():
        return {name:hashlib.sha256((root/name).read_bytes()).hexdigest() for name in sources}
    before=fingerprints()
    data,_=profile_workbook(root/sources[0])
    expected={row['Scenario_ID'] for row in data['Call_Scenarios']}
    run=subprocess.run([sys.executable,'-m','pytest','-q','--junitxml',str(results/'stage3_tests.xml')],cwd=root)
    after=fingerprints()
    suites=ET.parse(results/'stage3_tests.xml').getroot().findall('testsuite')
    scenarios={key:'not_tested' for key in sorted(expected)}
    for suite in suites:
        for case in suite.findall('testcase'):
            match=re.match(r'test_(CS\d{2})_',case.get('name',''))
            if match and match[1] in expected and case.get('classname')=='tests.test_scenarios':
                scenarios[match[1]]='failed' if case.find('failure') is not None or case.find('error') is not None else 'skipped' if case.find('skipped') is not None else 'passed'
    report={
        'stage':3,'scope':'conversation controller and scoped outcomes; cumulative Stage 1/2 regressions',
        'passed':run.returncode==0 and before==after and all(value=='passed' for value in scenarios.values()),
        'test_counts':{key:sum(int(s.get(key,0)) for s in suites) for key in ['tests','failures','errors','skipped']},
        'source_files_unchanged':before==after,'source_sha256':after,
        'scenario_suite':{'modality':'text','interpreter':'diagnostic_rules','playback':'simulated completion events','passed':sum(v=='passed' for v in scenarios.values()),'total':len(expected),'results':scenarios},
        'live_llm_tested':False,'voice_validated':False,'verified_voice_languages':[],
        'model_adapter_tests':'mock transport and adversarial proposals; no downloaded/running model',
        'implemented':['stage1_foundation','stage2_order_core','persistent_conversation_state','bounded_text_diagnostic','scoped_catalogue_and_own_history','confirmed_callbacks','complaints_and_human_tickets','refusal_and_dnc','market_insights','stock_aware_single_cross_sell_hint','text_language_switch','turn_retry_reconciliation'],
        'not_implemented':['live_model_inference','voice_runtime','browser_interface','full_contact_attempt_scheduler','statistical_replenishment_ranking','cross_call_preference_memory','inbound_assistance'],
        'paid_api_requests':0,
    }
    (results/'stage3_verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8',newline='\n')
    print(json.dumps({key:report[key] for key in ['stage','passed','test_counts','scenario_suite','source_files_unchanged']},indent=2))
    raise SystemExit(0 if report['passed'] else 1)


if __name__=='__main__':
    main()
