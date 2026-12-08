"""Actual browser playback of a saved synthetic MP3; no provider requests."""
import argparse
import asyncio
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic

from app.contracts import CartEdit
from app.settings import load_settings
from app.web import create_app
from scripts.chat import make_controller
from scripts.verify_browser import server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--channel', default='msedge')
    parser.add_argument('--fixture', type=Path, default=Path('runtime/sarvam_stream_probe.mp3'))
    parser.add_argument('--report', type=Path, default=Path('results/stage2_browser_stream.json'))
    args = parser.parse_args()
    from playwright.sync_api import sync_playwright
    fixture = args.fixture.read_bytes()
    settings, root = load_settings()
    report = {'scope': 'browser transport; fixed synthetic speech, no LLM or provider requests',
              'human_voice_validated': False, 'checks': []}
    class Voice:
        streaming = True
        def __init__(self):
            self.release = Event()
            self.calls = 0
            self.fail = False
        async def stream_synthesize(self, text, language, *, cancelled):
            self.calls += 1
            split = len(fixture) * 3 // 4
            yield fixture[:split]
            while not self.release.is_set() and not cancelled.is_set():
                await asyncio.sleep(.02)
            if self.fail:
                raise ValueError('Synthetic midstream failure')
            if not cancelled.is_set():
                yield fixture[split:]
    voice = Voice()
    with TemporaryDirectory(prefix='stream_browser_', dir=root / 'runtime') as folder:
        controller = make_controller(settings, root, Path(folder) / 'browser.sqlite3', 'rules')
        tokens = []
        original_start = controller.start_call
        def prepared(contact_id, **kwargs):
            opened = original_start(contact_id, **kwargs)
            token = opened['token']; tokens.append(token)
            controller.engine.verify_identity(token, matches=True)
            controller.engine.grant_permission(token, agrees=True)
            controller.engine.edit_cart(token, CartEdit(sku_id='P001', quantity=10))
            summary = controller.engine.prepare_summary(token)
            return {**controller._response(token, summary.text, 'SUMMARY_PLAYING'), 'token': token}
        controller.start_call = prepared
        app = create_app(settings=settings, root=root, controller=controller, voice=voice, disposable=True)
        with server(app) as url, sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel=args.channel, headless=True,
                args=['--autoplay-policy=no-user-gesture-required'])
            page = browser.new_page()
            diagnostics = []
            page.on('pageerror', lambda error: diagnostics.append(str(error)))
            page.on('response', lambda response: diagnostics.append(f'{response.status} {response.url}') if '/api/audio/' in response.url else None)
            def state_is(expected):
                deadline = monotonic() + 12
                while controller.engine.session_state(tokens[-1])['state'] != expected:
                    if monotonic() > deadline:
                        raise AssertionError('Browser did not reach ' + expected)
                    page.wait_for_timeout(50)
            try:
                page.goto(url)
                page.locator('#start').click()
                page.wait_for_function("() => document.querySelector('#reply-audio').currentTime > .05", timeout=12000)
                assert controller.engine.session_state(tokens[-1])['state'] == 'SUMMARY_PLAYING'
                assert not next(iter(app.state.runtime.streams.values())).complete
                report['checks'].append('browser plays MP3 before stream EOF; approval remains locked')
                voice.release.set()
                state_is('AWAITING_CONFIRMATION')
                report['checks'].append('natural browser end after EOF acknowledges the readback')
                page.locator('#play').click()
                page.wait_for_function("() => document.querySelector('#reply-audio').currentTime > .05 && !document.querySelector('#reply-audio').ended")
                page.locator('#stop').click()
                state_is('AWAITING_CONFIRMATION')
                assert voice.calls == 1
                report['checks'].append('replay uses cached audio; stopping replay preserves the earlier completed readback')
                page.locator('#end').click()
                page.wait_for_function("() => !document.querySelector('#start').disabled")
                voice.release.clear(); voice.fail = True
                page.locator('#start').click()
                page.wait_for_function("() => document.querySelector('#reply-audio').currentTime > .05", timeout=12000)
                voice.release.set()
                state_is('DISCOVERY')
                assert controller._summary(tokens[-1]) is None
                report['checks'].append('midstream failure discards readback approval')
                report['passed'] = True
            except Exception:
                print(json.dumps({'diagnostics': diagnostics, 'voice_requests': voice.calls,
                    'browser': page.evaluate("() => ({notice:document.querySelector('#notice').textContent, activity:document.querySelector('#activity').textContent, audio:{src:document.querySelector('#reply-audio').src,readyState:document.querySelector('#reply-audio').readyState,error:document.querySelector('#reply-audio').error?.message,currentTime:document.querySelector('#reply-audio').currentTime}})")}, indent=2))
                raise
            finally:
                voice.release.set()
                browser.close()
    (root / args.report).write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
