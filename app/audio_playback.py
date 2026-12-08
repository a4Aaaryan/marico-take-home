"""Device playback gate shared by the manual Stage 4 microphone check."""
import io
from array import array
import sys
from time import sleep
import wave

from app.contracts import SummaryPlayback


def play_reply(controller, token, reply, device, interrupted=lambda: False):
    """Acknowledge only successful device completion; aborts fail closed."""
    completed = False
    try:
        with wave.open(io.BytesIO(reply.audio), 'rb') as stream:
            if stream.getsampwidth() != 2 or stream.getnchannels() != 1:
                raise ValueError('Playback requires mono PCM16 WAV')
            rate = stream.getframerate()
            samples = array('h')
            samples.frombytes(stream.readframes(stream.getnframes()))
            if sys.byteorder != 'little':
                samples.byteswap()
        device.play(samples, samplerate=rate, blocking=False)
        while device.get_stream().active:
            if interrupted():
                device.stop()
                return False
            sleep(.02)
        status = device.wait(ignore_errors=False)
        if status or interrupted():
            return False
        completed = True
        summary = reply.response.get('summary')
        return bool(controller.playback_finished(token, SummaryPlayback.model_validate(summary))) if summary else True
    finally:
        if not completed:
            device.stop()
            if reply.response.get('summary'):
                controller.stop_playback(token)
