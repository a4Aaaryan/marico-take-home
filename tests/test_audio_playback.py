import pytest

from app.audio_playback import play_reply
from app.voice import VoiceReply
from tests.conversation_helpers import scalar, verified_call
from tests.test_voice import wav


class Device:
    active = True

    def __init__(self, *, status=None, fail=False):
        self.status, self.fail, self.stopped = status, fail, False

    def play(self, samples, **kwargs):
        if self.fail:
            raise RuntimeError('Output device unavailable')

    def get_stream(self):
        active, self.active = self.active, False
        return type('Stream', (), {'active':active})()

    def stop(self):
        self.stopped = True

    def wait(self, **kwargs):
        return self.status


def pending_summary(controller):
    token = verified_call(controller)
    controller.turn(token,'Send 10 pieces P001')
    response = controller.turn(token,'summary')
    return token, VoiceReply(response,wav(),None,{})


def test_successful_device_completion_unlocks_explicit_confirmation(controller):
    token,reply = pending_summary(controller)
    assert play_reply(controller,token,reply,Device())
    assert scalar(controller,'SELECT COUNT(*) FROM orders') == 0
    assert controller.turn(token,'yes')['code'] == 'ORDER_CAPTURED'


@pytest.mark.parametrize('mode',['interrupted','underflow','device_error'])
def test_failed_or_interrupted_device_playback_invalidates_summary(controller,mode):
    token,reply = pending_summary(controller)
    device = Device(status=True if mode=='underflow' else None,fail=mode=='device_error')
    if mode=='device_error':
        with pytest.raises(RuntimeError):
            play_reply(controller,token,reply,device)
    else:
        assert not play_reply(controller,token,reply,device,lambda: mode=='interrupted')
    from app.contracts import SummaryPlayback
    assert not controller.playback_finished(token,SummaryPlayback.model_validate(reply.response['summary']))
    assert controller.turn(token,'yes')['code'] != 'ORDER_CAPTURED'
    assert scalar(controller,'SELECT COUNT(*) FROM orders') == 0
    assert device.stopped
