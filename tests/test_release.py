from dataclasses import replace
import hashlib
import json
import zipfile

import pytest

from app.settings import load_settings
from scripts.commercial_model import Assumptions,economics,capacity
from scripts.integration_demo import run
from scripts.release_support import TOP,ASSETS,build_bundle,implementation_fingerprint,payload
from scripts.preflight import inspect


def test_persistent_cross_stage_integration_keeps_default_database_untouched(tmp_path):
    settings,root=load_settings()
    # Even a configured runtime path containing opaque bytes must never be opened.
    marker=tmp_path/'live.sqlite3'; marker.write_bytes(b'untouched runtime sentinel')
    settings=settings.model_copy(update={'database':str(marker)})
    report=run(settings,root)
    assert report['passed'] and report['counts']['orders']==1
    assert all(report['checks'].values())
    assert marker.read_bytes()==b'untouched runtime sentinel'


@pytest.fixture
def package_root(tmp_path):
    for name in (*TOP,*ASSETS):
        path=tmp_path/name; path.parent.mkdir(parents=True,exist_ok=True); path.write_text('fixture '+name)
    for name in ['app/main.py','scripts/check.py','tests/test_core.py','.github/workflows/tests.yml']:
        path=tmp_path/name; path.parent.mkdir(parents=True,exist_ok=True); path.write_text('fixture code')
    (tmp_path/'results').mkdir()
    gate={'passed':True,'implementation_sha256':implementation_fingerprint(tmp_path),'test_counts':{'tests':1}}
    (tmp_path/'results/stage9_verification.json').write_text(json.dumps(gate))
    return tmp_path


def test_bundle_manifest_is_complete_reproducible_and_excludes_runtime_secrets(package_root):
    root=package_root
    for name in ['runtime/live.sqlite3','models/weights.bin','.env','app/.env','results/recording.wav',
                 'results/secret.jsonl','results/stage9_package.json','app/__pycache__/cache.py']:
        path=root/name; path.parent.mkdir(parents=True,exist_ok=True); path.write_text('must stay outside bundle')
    first=build_bundle(root,root/'runtime/first.zip')
    second=build_bundle(root,root/'runtime/second.zip')
    assert first['sha256']==second['sha256']
    with zipfile.ZipFile(root/'runtime/first.zip') as archive:
        manifest=json.loads(archive.read('MANIFEST.json'))
        assert set(archive.namelist())==set(manifest['files'])|{'MANIFEST.json'}
        assert 'app/main.py' in archive.namelist()
        for name,record in manifest['files'].items():
            assert hashlib.sha256(archive.read(name)).hexdigest()==record['sha256']
        assert set(ASSETS)<=set(archive.namelist()) and '.env.example' in archive.namelist()
        assert all(not any(part in name for part in ['models/','runtime/','__pycache__','stage9_package.json']) for name in archive.namelist())
        assert all(not any(part.startswith('.env') and part!='.env.example' for part in name.split('/')) for name in archive.namelist())
        assert all(not name.endswith(('.jsonl','.wav')) or name in ASSETS for name in archive.namelist())


def test_changed_code_or_failed_verification_blocks_packaging(package_root):
    root=package_root
    (root/'app/main.py').write_text('changed after the test run')
    with pytest.raises(ValueError,match='stale'): build_bundle(root,root/'runtime/source.zip')
    gate=root/'results/stage9_verification.json'
    gate.write_text(json.dumps({'passed':False,'implementation_sha256':implementation_fingerprint(root)}))
    with pytest.raises(ValueError,match='failed'): build_bundle(root,root/'runtime/source.zip')
    assert not (root/'runtime/source.zip').exists()


def test_bundle_refuses_output_over_source_and_missing_required_documents(package_root):
    root=package_root
    with pytest.raises(ValueError): build_bundle(root,root/'app/overwritten.zip')
    (root/'DEMO_RUNBOOK.md').unlink()
    with pytest.raises(ValueError,match='missing'): build_bundle(root,root/'runtime/source.zip')


def test_bundle_rejects_resolved_path_outside_root(package_root):
    root=package_root
    with pytest.raises(ValueError):
        from scripts.release_support import checked
        checked(root,root.parent/'outside.py')


def test_economics_reproduces_brief_and_has_no_fabricated_zero_conversion_cpo():
    report=economics()
    assert report['confirmed_orders']==18 and report['carrier_minutes']==190
    assert report['ai']['total_inr']==234 and report['human']['total_inr']==839
    assert report['ai']['cost_per_confirmed_order_inr']==13
    assert report['human']['cost_per_confirmed_order_inr']==46.61
    zero=economics(replace(Assumptions(),conversion_among_answered=0))
    assert zero['ai']['cost_per_confirmed_order_inr'] is None
    assert not report['measured_business_result']


@pytest.mark.parametrize('changes',[{'answer_rate':1.1},{'conversion_among_answered':-1},
    {'carrier_per_minute':float('nan')},{'attempts':0},{'attempts':True},{'escalation_rate':float('inf')}])
def test_invalid_commercial_assumptions_are_rejected(changes):
    with pytest.raises(ValueError): economics(replace(Assumptions(),**changes))


def test_capacity_is_attempt_based_and_hypothetical():
    report=capacity()
    assert report['average_concurrency']==3125 and report['peak_concurrency']==5000
    assert report['average_starts_per_second']==pytest.approx(17.361111)
    assert not report['prototype_capacity_claim']
    with pytest.raises(ValueError): capacity(peak_hours=0)
    with pytest.raises(ValueError): capacity(peak_share=1.1)


def test_preflight_cannot_contact_a_remote_inference_endpoint(package_root,monkeypatch):
    import httpx
    settings,_=load_settings()
    settings=settings.model_copy(update={'llm_url':'https://remote.example/v1/chat/completions'})
    def forbidden(*args,**kwargs): raise AssertionError('Preflight attempted a remote request')
    monkeypatch.setattr(httpx,'get',forbidden)
    report=inspect(settings,package_root,server=True)
    assert not report['operational_preflight_passed']
    assert not report['llm_endpoint_is_loopback'] and not report['server_health']['checked']
    assert not report['microphone_opened'] and not report['model_inference_run']


def test_preflight_rejects_model_manifest_path_escape(package_root):
    settings,_=load_settings()
    manifest=package_root/'results/stage4_model_manifest.json'
    manifest.write_text(json.dumps({'files':[{'path':'../outside.bin','bytes':1}]}))
    with pytest.raises(ValueError,match='Unsafe model manifest'): inspect(settings,package_root)
