import os

from app.environment import load_environment


def test_credentials_load_without_expansion_or_environment_override(tmp_path, monkeypatch):
    monkeypatch.setenv('GEMINI_API_KEY', 'process-value')
    monkeypatch.delenv('SARVAM_API_KEY', raising=False)
    env = tmp_path / '.env'
    env.write_text('\ufeff# local only\nGEMINI_API_KEY=file-value\nSARVAM_API_KEY="literal-$value"\n', encoding='utf-8')
    load_environment(env)
    assert os.environ['GEMINI_API_KEY'] == 'process-value'
    assert os.environ['SARVAM_API_KEY'] == 'literal-$value'
