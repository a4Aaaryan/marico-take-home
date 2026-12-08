"""User-started local microphone check; no raw audio is saved or uploaded."""
import argparse
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import wave

from app.audio_playback import play_reply
from app.settings import load_settings
from app.voice import configured_voice, VoiceConversation
from scripts.chat import make_controller
from scripts.voice_smoke import input_pcm


def escape_pressed():
    import msvcrt
    pressed = False
    while msvcrt.kbhit():
        pressed = msvcrt.getwch() == '\x1b' or pressed
    return pressed


def record(device, seconds):
    # Use the input device's native rate, then the existing PyAV resampler.
    rate = int(device.query_devices(kind='input')['default_samplerate'])
    samples = device.rec(round(rate * seconds), samplerate=rate, channels=1, dtype='int16')
    try:
        while device.get_stream().active:
            if escape_pressed():
                return None
            device.sleep(20)
        if device.wait(ignore_errors=False):
            raise RuntimeError('Input overflow: repeat this utterance')
        output = io.BytesIO()
        with wave.open(output, 'wb') as stream:
            stream.setnchannels(1)
            stream.setsampwidth(2)
            stream.setframerate(rate)
            stream.writeframes(samples.tobytes())
        return input_pcm(output.getvalue())
    finally:
        device.stop()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--language', choices=['English', 'Hindi'], default='English')
    parser.add_argument('--seconds', type=int, choices=range(2,21), default=8)
    parser.add_argument('--devices', action='store_true', help='List devices without opening the microphone')
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding='utf-8')
    import sounddevice as sd
    if args.devices:
        print(sd.query_devices())
        return
    settings, root = load_settings()
    report = {'stage':4, 'input_source':'user-started microphone', 'language':args.language,
              'voice_validated':False, 'human_pronunciation_review':'pending',
              'raw_audio_saved':False, 'remote_inference_requests':0, 'events':[]}
    path = root/'runtime'/f'microphone_check_{args.language.lower()}.json'
    path.parent.mkdir(exist_ok=True)
    print('Local microphone check: Enter starts recording; Escape cancels recording or playback; /quit exits.')
    print('Try identity, permission, 10 packs, readback, interrupt, change to 15, readback, then confirm.')
    print('Orders use a disposable database. Transcripts and timings are saved under runtime/.')
    with TemporaryDirectory(prefix='stage4_microphone_', dir=root/'runtime') as folder:
        controller = make_controller(settings, root, Path(folder)/'check.sqlite3', 'local')
        service = VoiceConversation(controller, configured_voice(settings,root))
        opened = controller.start_call('TEST-0063', language=args.language)
        token = opened.pop('token')
        number = 0
        try:
            result = service.render(token,opened)
            while True:
                print(f'Assistant [{result.response["code"]}]: {result.response["reply"]}')
                played = play_reply(controller,token,result,sd,escape_pressed)
                report['events'].append({'response':result.response,'transcript':result.transcript,
                                         'timings':result.timings,'natural_playback_completed':played})
                path.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
                while True:
                    if input('Press Enter to record, or /quit: ').strip() == '/quit':
                        return
                    print(f'Recording for {args.seconds} seconds; Escape discards this recording.')
                    pcm = record(sd,args.seconds)
                    if pcm is not None:
                        break
                    print('Recording discarded.')
                number += 1
                result = service.turn(token,pcm,input_id=f'microphone-{number}')
                print('Heard:',result.transcript['text'])
        except (EOFError,KeyboardInterrupt):
            print('\nCheck stopped.')
        finally:
            sd.stop()
            # A completed/closed call must not be reopened or cancelled on exit.
            if controller.engine.session_state(token)['state'] in {'SUMMARY_PLAYING','AWAITING_CONFIRMATION'}:
                controller.stop_playback(token)


if __name__ == '__main__':
    main()
