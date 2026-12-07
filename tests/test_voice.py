import io
import wave

import pytest

from app.contracts import SummaryPlayback
from app.catalogue import quantity_and_unit, resolve_products
from app.voice import VoiceConversation, VoiceError, read_wav, speech_text, spoken_reply, validate_pcm
from tests.conversation_helpers import scalar, verified_call


PCM = b'\x01\x01' * 1600


def wav(pcm=PCM, rate=16000, channels=1):
    out = io.BytesIO()
    with wave.open(out, 'wb') as stream:
        stream.setnchannels(channels)
        stream.setsampwidth(2)
        stream.setframerate(rate)
        stream.writeframes(pcm)
    return out.getvalue()


class FakeVoice:
    def __init__(self, text, uncertain=False, fail=False):
        self.text, self.uncertain, self.fail = text, uncertain, fail

    def transcribe(self, pcm, sample_rate, language):
        return {'text': self.text, 'critical_uncertain': self.uncertain}

    def synthesize(self, text, language):
        if self.fail:
            raise VoiceError('Unavailable TTS')
        return wav()


@pytest.mark.parametrize('pcm,rate', [(b'\0',16000), (b'',16000), (PCM,24000), (PCM,True), (b'\0\0'*480001,16000)], ids=['odd_samples', 'empty', 'wrong_rate', 'boolean_rate', 'oversized'])
def test_invalid_audio_cannot_enter_pipeline(pcm, rate):
    with pytest.raises(VoiceError):
        validate_pcm(pcm, rate)


def test_wav_requires_exact_format_and_complete_samples():
    assert read_wav(wav()) == PCM
    for data in [b'not a wav', wav(rate=24000), wav(channels=2), wav()[:-100], wav(pcm=b'\0\0'*480001)]:
        with pytest.raises(VoiceError):
            read_wav(data)


def test_uncertain_audio_cannot_mutate_cart(controller):
    token = verified_call(controller)
    result = VoiceConversation(controller, FakeVoice('Send 10 pieces P001', uncertain=True)).turn(token, PCM, input_id='audio-uncertain')
    assert result.response['code'] == 'UNCLEAR_INPUT'
    assert scalar(controller, 'SELECT COUNT(*) FROM draft_lines') == 0
    assert result.response['modality'] == 'voice'
    assert not result.response['voice_validated']


def test_audio_generation_cannot_unlock_confirmation(controller):
    token = verified_call(controller)
    controller.turn(token, 'Send 10 pieces P001')
    service = VoiceConversation(controller, FakeVoice('summary'))
    reply = service.turn(token, PCM, input_id='audio-summary')
    assert reply.audio and reply.response['state'] == 'SUMMARY_PLAYING'
    assert controller.turn(token, 'yes')['code'] == 'EARLY_CONFIRMATION'
    assert scalar(controller, 'SELECT COUNT(*) FROM orders') == 0


def test_tts_failure_invalidates_summary_and_rejects_late_completion(controller):
    token = verified_call(controller)
    controller.turn(token, 'Send 10 pieces P001')
    summary = controller.turn(token, 'summary')
    with pytest.raises(VoiceError):
        VoiceConversation(controller, FakeVoice('', fail=True)).render(token, summary)
    assert not controller.playback_finished(token, SummaryPlayback.model_validate(summary['summary']))
    assert scalar(controller, 'SELECT COUNT(*) FROM orders') == 0


def test_duplicate_transcribed_add_does_not_repeat_write(controller):
    token = verified_call(controller)
    service = VoiceConversation(controller, FakeVoice('Add 10 pieces P001'))
    first = service.turn(token, PCM, input_id='audio-add')
    again = service.turn(token, PCM, input_id='audio-add')
    assert first.response == again.response
    assert controller.engine.cart(token).lines[0].quantity == 10


def test_speech_aliases_preserve_facts():
    rendered = speech_text('Marico Parachute 500 ml, 15 pieces, INR 2640.00', 'Hindi')
    for fact in ['500', '15', '2640.00']:
        assert fact in rendered
    assert 'पैराशूट' in rendered


@pytest.mark.parametrize('word,quantity', [('चौदह',14), ('पन्द्रह',15), ('उन्नीस',19)])
def test_hindi_spoken_quantity_is_separate_from_pack_and_imperative(word, quantity):
    assert quantity_and_unit(f'पैराशूट 500 मिलीलीटर की {word} बोतलें भेज दो।')[:2] == (quantity, 'sellable_unit')


def test_observed_parachute_transcription_still_needs_an_explicit_pack(controller):
    token = verified_call(controller)
    products = controller.engine.catalogue(token)
    assert len(resolve_products('पेरा शुट', products)) > 1
    assert [p['sku_id'] for p in resolve_products('पेरा शुट 500 मिलीलीटर', products)] == ['P001']


def test_spoken_summary_is_never_shortened(controller):
    token = verified_call(controller)
    controller.turn(token, 'Send 10 pieces P001')
    summary = controller.turn(token, 'summary')
    assert spoken_reply(summary) == summary['reply']
    assert '1760' in spoken_reply(summary)


@pytest.mark.parametrize('text', ['पैराशूट पाँच सौ मिलीलीटर की दस बोतलें भेज दो', 'Send ten bottles of Parachute five hundred millilitres'])
def test_spoken_hundreds_in_pack_do_not_become_order_quantity(text, controller):
    quantity, unit, hint = quantity_and_unit(text)
    assert (quantity, unit) == (10, 'sellable_unit')
    token = verified_call(controller)
    assert [p['sku_id'] for p in resolve_products(hint, controller.engine.catalogue(token))] == ['P001']
