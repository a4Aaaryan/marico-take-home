"""Opt-in ONE synthetic typed cloud order. No microphone or speech APIs."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time

from app.contracts import SummaryPlayback
from app.settings import load_settings
from scripts.chat import make_controller


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true', help='Allow at most 12 configured cloud requests for one typed journey; no retries or local fallback.')
    parser.add_argument('--provider', choices=['gemini', 'groq'], help='Defaults to llm_provider in config.json.')
    parser.add_argument('--pace-seconds', type=int, default=0, help='Pause between retailer turns for low-RPM accounts; not included in measured turn latency.')
    args = parser.parse_args()
    if not args.live:
        parser.error('This live probe requires --live; it is never run by pytest.')
    settings, root = load_settings()
    provider = args.provider or settings.llm_provider
    if provider not in {'gemini', 'groq'}:
        parser.error('Select a cloud provider with --provider.')
    cloud = getattr(settings, provider)
    cloud.local_fallback = False
    cloud.max_requests_per_call = 12
    report = {'scope': 'one synthetic typed native-tool order', 'provider': provider, 'model': cloud.model,
              'human_voice_validated': False, 'playback': 'explicitly simulated completion; no audio', 'turns': []}
    with TemporaryDirectory(prefix='cloud_agent_', dir=root / 'runtime') as folder:
        c = make_controller(settings, root, Path(folder) / 'probe.sqlite3', provider)
        token = c.start_call('TEST-0063')['token']
        for index, text in enumerate([
            'Yes, I run this shop. You can continue in this call only.',
            'Send fifteen Parachute 500 ml bottles and ten Saffola Gold 1 litre packs.',
            'That is all. Please read the whole order.',
            'Actually make the Parachute twenty bottles instead.',
            'Everything sounds right; go ahead and place it.',
        ]):
            if text == 'That is all. Please read the whole order.' and c.engine.session_state(token)['state'] == 'AWAITING_CONFIRMATION':
                continue  # The agent may already have proactively read it back.
            if index and args.pace_seconds:
                print('Pacing next retailer turn for account quota; no API retry.', flush=True)
                time.sleep(max(0, min(args.pace_seconds, 120)))
            result = c.turn(token, text)
            report['turns'].append({'input': text, 'reply': result['reply'], 'code': result['code'],
                                    'state': result['state'], 'dialogue': result.get('dialogue', {})})
            print(json.dumps({'code': result['code'], 'state': result['state'], 'reply': result['reply']}, ensure_ascii=True), flush=True)
            if result['code'] in {'SUMMARY_PLAYING', 'CORRECTED_SUMMARY'}:
                assert c.playback_finished(token, SummaryPlayback.model_validate(result['summary']))
            if result['code'] == 'AGENT_UNAVAILABLE' or result['state'] == 'CLOSED':
                break
        final = c.snapshot(token)
        receipt = (final.get('outcome') or {}).get('receipt')
        report['receipt'] = receipt
        report['passed'] = bool(receipt and {line['sku_id']: line['quantity'] for line in receipt['lines']} == {'P001': 20, 'P006': 10})
    filename = 'stage1_groq_agent.json' if provider == 'groq' else 'stage1_cloud_agent.json'
    (root / 'results' / filename).write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    print('Typed order passed:', report['passed'])
    raise SystemExit(0 if report['passed'] else 1)


if __name__ == '__main__':
    main()
