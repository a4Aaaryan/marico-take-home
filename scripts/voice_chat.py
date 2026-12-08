"""File-based voice console; scripts.microphone_check tests actual local devices."""
from pathlib import Path
import sys

from app.contracts import SummaryPlayback
from app.settings import load_settings
from app.voice import configured_voice, VoiceConversation, read_wav
from scripts.chat import make_controller


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    settings, root = load_settings()
    controller = make_controller(settings, root, root/settings.database, 'local')
    service = VoiceConversation(controller, configured_voice(settings, root))
    opened = controller.start_call('TEST-0063')
    token = opened.pop('token')
    output = root / 'runtime' / 'voice_reply.wav'
    result = service.render(token, opened)
    output.write_bytes(result.audio)
    print(result.response['reply'])
    print(f'Reply audio: {output}')
    print('Enter a mono PCM16 16kHz WAV path; /played SIMULATES completion; /stop; /quit.')
    number = 0
    while True:
        try:
            text = input('Audio> ').strip()
        except (EOFError, KeyboardInterrupt):
            controller.stop_playback(token)
            return
        if text == '/quit':
            controller.stop_playback(token)
            return
        if text == '/stop':
            print(controller.stop_playback(token)['reply'])
            continue
        if text == '/played':
            summary = controller._summary(token)
            print('SIMULATED completion:', bool(summary and controller.playback_finished(token, SummaryPlayback.model_validate(summary.playback))))
            continue
        number += 1
        try:
            pcm = read_wav(Path(text.strip('"')).read_bytes())
            result = service.turn(token, pcm, input_id=f'console-audio-{number}')
        except Exception as exc:
            print(type(exc).__name__, str(exc))
            continue
        output.write_bytes(result.audio)
        print('Heard:', result.transcript['text'])
        print(f'Assistant [{result.response["code"]}]:', result.response['reply'])
        print('Timings:', result.timings)
        print(f'Reply audio: {output}')


if __name__ == '__main__':
    main()
