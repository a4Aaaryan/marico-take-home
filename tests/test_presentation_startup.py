"""Presentation startup configures the existing server without provider probes."""
import sys

from app.settings import load_settings
from scripts import serve


def test_presentation_preset_keeps_a_separate_persistent_database(tmp_path,monkeypatch):
    import uvicorn
    settings,_=load_settings();captured={}
    monkeypatch.setattr(serve,'load_settings',lambda:(settings,tmp_path))
    monkeypatch.setenv('AIROUTER_API_KEY','offline-fixture');monkeypatch.setenv('SARVAM_API_KEY','offline-fixture')
    def create(**kwargs):captured.update(kwargs);return object()
    monkeypatch.setattr(serve,'create_app',create)
    monkeypatch.setattr(uvicorn,'run',lambda *args,**kwargs:captured.update(server=kwargs))
    monkeypatch.setattr(sys,'argv',['serve','--presentation'])
    serve.main()
    assert captured['database']==tmp_path/'runtime/presentation.sqlite3' and not captured['disposable']
    assert settings.duplex.enabled and settings.tts_enabled
    assert all(getattr(settings.latency,key) for key in ('compact_context','tool_subsets','cart_batch','cart_ack'))
    assert captured['server']['host']=='127.0.0.1' and captured['server']['port']==8000
