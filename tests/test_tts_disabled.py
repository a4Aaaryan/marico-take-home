"""One focused offline check for the temporary text-output mode."""
from fastapi.testclient import TestClient

from app.settings import load_settings
from app.web import create_app
from tests.conversation_helpers import scalar
from tests.web_helpers import ScriptVoice, ORIGIN, audio, until


def test_text_replies_keep_stt_and_displayed_review_approval(controller):
    settings, root = load_settings()
    settings.tts_enabled = False
    settings.order_review_mode = 'display_or_audio'
    voice = ScriptVoice(['yes','yes','Send 10 pieces P001','summary','yes'])
    voice.fail_tts = True  # Any accidental synthesis fails this journey.
    with TestClient(create_app(settings=settings,root=root,controller=controller,voice=voice),base_url='http://127.0.0.1:8000',headers={'host':'127.0.0.1:8000'}) as client:
        assert client.get('/api/bootstrap').json()['speech']['tts'] == 'disabled'
        with client.websocket_connect('/ws',headers=ORIGIN) as ws:
            ws.send_json({'type':'start','contact_id':'TEST-0063','language':'English'})
            opened = until(ws,'text_reply')
            assert opened['response']['tts_disabled'] and opened['response']['spoken_reply'] is None
            until(ws,'ready')
            for number in range(1,5):
                audio(ws,number)
                reply = until(ws,'text_reply')
                until(ws,'ready')
            assert reply['response']['code'] == 'SUMMARY_PLAYING'
            assert scalar(controller,'SELECT COUNT(*) FROM orders') == 0
            ws.send_json({'type':'review_displayed','audio_id':reply['audio_id'],
                          'session_id':reply['response']['session_id'],'summary':reply['response']['summary']})
            assert until(ws,'review_accepted')['accepted']
            audio(ws,5)
            assert until(ws,'text_reply')['response']['code'] == 'ORDER_CAPTURED'
            until(ws,'ready')
            assert scalar(controller,'SELECT COUNT(*) FROM orders') == 1
            ws.send_json({'type':'end'})
            until(ws,'ended')
