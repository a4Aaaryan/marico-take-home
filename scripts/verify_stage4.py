"""Model-free cumulative regressions; live model evidence is stored separately."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import xml.etree.ElementTree as ET

from app.workbook import profile_workbook


def main(stage=4):
    root = Path(__file__).resolve().parents[1]
    sources = ['Marico_Synthetic_Data.xlsx', 'Marico_Candidate_Challenge (002).docx', 'IMPLEMENTATION_PLAN_V5.md', 'MARICO_EVALUATOR_BRIEF_V2.md']
    def fingerprints():
        return {name: hashlib.sha256((root/name).read_bytes()).hexdigest() for name in sources}
    before = fingerprints()
    implementation_before=None
    if stage>=9:
        from scripts.release_support import implementation_fingerprint
        implementation_before=implementation_fingerprint(root)
    results = root / 'results'
    results.mkdir(exist_ok=True)
    run = subprocess.run([sys.executable, '-m', 'pytest', '-q', '--junitxml', str(results/f'stage{stage}_tests.xml')], cwd=root)
    suites = ET.parse(results/f'stage{stage}_tests.xml').getroot().findall('testsuite')
    after = fingerprints()
    workbook, _ = profile_workbook(root/sources[0])
    scenarios = {row['Scenario_ID']:'not_tested' for row in workbook['Call_Scenarios']}
    for suite in suites:
        for case in suite.findall('testcase'):
            match = re.match(r'test_(CS\d{2})_', case.get('name',''))
            if match and match[1] in scenarios and case.get('classname')=='tests.test_scenarios':
                scenarios[match[1]] = 'failed' if case.find('failure') is not None or case.find('error') is not None else 'skipped' if case.find('skipped') is not None else 'passed'
    report = {'stage': stage, 'passed': run.returncode==0 and before==after and all(v=='passed' for v in scenarios.values()),
              'test_counts': {key:sum(int(s.get(key,0)) for s in suites) for key in ['tests','failures','errors','skipped']},
              'source_files_unchanged': before==after, 'source_sha256': after,
              'scope': 'cumulative Stage 1–3 plus speech boundaries, exact Hindi numbers, bounded assent and device playback safety; fake speech/audio devices',
              'scenario_suite': {'modality':'text', 'interpreter':'diagnostic_rules', 'results':scenarios, 'passed':sum(v=='passed' for v in scenarios.values()), 'total':len(scenarios)},
              'live_models_run_by_this_command': False,
              'live_model_evidence': ['results/stage4_voice_smoke.json', 'results/stage4_voice_smoke_improved.json'],
              'voice_validated': False, 'verified_voice_languages': [], 'paid_api_requests': 0}
    if stage>=5:
        report['scope']+='; browser WebSocket boundaries, cancellation, single-call isolation and durable outcomes'
        report['browser_evidence']='results/stage5_browser_verification.json; separately generated in Edge with fake speech'
        report['live_model_evidence'].append('results/stage5_local_model_smoke.json; separate local-model transport probe')
        report['human_voice_review']='deferred at user request; Stage 4 acceptance gaps remain open'
    if stage>=6:
        report['scope']+='; scoped replenishment evidence, contact limits, transactional callback admission and source-policy audit'
        report['policy_evidence']='results/stage6_policy_report.json; separate reproducible CPU source audit'
        report['browser_evidence']='results/stage6_browser_verification.json; separately generated in Edge with fake speech'
    if stage>=7:
        report['scope']+='; source-linked confirmed enum memory, identity/permission isolation, expiry, version conflicts, rollback and preference/order separation'
        report['memory_evidence']='results/stage7_memory_demo.json; separate typed three-call persistence/changed-preference demonstration'
        report['browser_evidence']='results/stage7_browser_verification.json and results/stage7_transport_browser_verification.json; separate Edge/fake-speech probes'
    if stage>=8:
        report['scope']+='; account-bound inbound reads, one-use account sessions, immutable mode and order/tool write denial, DNC/attempt isolation'
        report['inbound_evidence']='results/stage8_inbound_demo.json; typed diagnostic, no live speech/model accuracy claim'
        report['browser_evidence']='results/stage8_browser_verification.json and results/stage8_transport_browser_verification.json; Edge with synthetic microphone and fake speech'
    if stage>=9:
        report['scope']+='; cross-stage persistent integration, commercial arithmetic, allowlisted reproducible packaging and stale-evidence rejection'
        report['scope']+='; model-dialogue routing with mocked proposals, source-bound semantic approval, corrected-readback transport and protected factual speech'
        report['scope']+='; cloud-native tool routing, multilingual templates, selective verification, speech continuation, semantic call endings, presentation startup and packaged VAD/test assets'
        report['implementation_sha256']=implementation_fingerprint(root)
        report['implementation_unchanged_during_verification']=implementation_before==report['implementation_sha256']
        report['passed']=report['passed'] and report['implementation_unchanged_during_verification']
        report['integration_evidence']='results/stage9_integration.json; separately generated typed shared-database flow'
        report['human_voice_review']='initial user review begun; complete microphone/pronunciation acceptance pending'
        report['acceptance_status']='automated presentation gate; complete human multilingual and real-room acoustic acceptance remain manual'
        report['dialogue_evidence']='results/stage9_dialogue_model_probe.json; separately generated real-Qwen text conversations'
        report['browser_evidence']='results/stage9_transport_browser_verification.json; Edge with fake speech, separately generated'
    (results/f'stage{stage}_verification.json').write_text(json.dumps(report, indent=2)+'\n', encoding='utf-8')
    print(json.dumps(report, indent=2))
    raise SystemExit(0 if report['passed'] else 1)


if __name__ == '__main__':
    main()
