"""Opt-in ONE synthetic typed cloud order. No microphone or speech APIs."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import httpx

from app.contracts import SummaryPlayback
from app.database import connection
from app.providers import ProviderUnavailable
from app.settings import load_settings
from scripts.chat import make_controller


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true', help='Allow at most 12 configured cloud requests for one typed journey; no retries or local fallback.')
    parser.add_argument('--provider', choices=['gemini', 'groq', 'airouter'], help='Defaults to llm_provider in config.json.')
    parser.add_argument('--model', help='AIRouter alias: gemini, luna or oss')
    parser.add_argument('--budget-usd',type=float,default=.08,help='AIRouter conservative request-estimate guard, not an invoice or account limit')
    parser.add_argument('--pace-seconds', type=int, default=0, help='Pause between retailer turns for low-RPM accounts; not included in measured turn latency.')
    args = parser.parse_args()
    if not args.live:
        parser.error('This live probe requires --live; it is never run by pytest.')
    settings, root = load_settings()
    provider = args.provider or settings.llm_provider
    if provider not in {'gemini', 'groq', 'airouter'}:
        parser.error('Select a cloud provider with --provider.')
    if not 0 < args.budget_usd <= .10:
        parser.error('This probe permits a budget guard above zero and at most $0.10')
    if args.model:
        if provider != 'airouter':
            parser.error('--model requires AIRouter')
        from app.airouter import model_id
        settings.airouter.model = model_id(args.model)
    cloud = getattr(settings, provider)
    cloud.local_fallback = False
    cloud.max_requests_per_call = 12
    report = {'scope': 'one synthetic typed native-tool order', 'provider': provider, 'model': cloud.model,
              'reasoning_effort':getattr(cloud,'reasoning_effort',None),
              'human_voice_validated': False, 'playback': 'explicitly simulated completion; no audio', 'turns': [],
              'request_cap':12,'automatic_retries':0,'reported_cost_usd':0,'model_requests':0}
    prices = None
    if provider == 'airouter':
        # Public GET, no API key or generation charge. Never use guessed prices.
        with httpx.Client(timeout=20,trust_env=False,follow_redirects=False) as client:
            catalogue = client.get('https://api.airouter.in/v1/models')
            catalogue.raise_for_status()
            selected = next(item for item in catalogue.json()['data'] if item['id']==cloud.model)
        prices = {key:float(selected['pricing'][key]) for key in ('prompt','completion')}
        report.update(prices_usd_per_million_tokens=prices,budget_guard_usd=args.budget_usd,
                      budget_note='Conservative UTF-8-byte input estimate plus output ceiling; provider key/account limit is authoritative. Timeouts may be billed without usage.')
    with TemporaryDirectory(prefix='cloud_agent_', dir=root / 'runtime') as folder:
        c = make_controller(settings, root, Path(folder) / 'probe.sqlite3', provider)
        token = c.start_call('TEST-0063')['token']
        # Catalogue access is private. Read simulator balances only for independent verification.
        with connection(c.engine.database) as conn:
            state = c.engine._session(conn,token,private=False)
            initial = {row['sku_id']:dict(row) for row in conn.execute(
                'SELECT i.sku_id,i.available_units,p.billing_price_paise FROM inventory i JOIN products p USING(sku_id) WHERE i.distributor_id=? AND i.sku_id IN (?,?)',
                (state['distributor_id'],'P001','P006'))}
        original_generate = c.interpreter.generate
        def bounded_generate(contents, tools, system):
            if report['model_requests'] >= 12:
                raise ProviderUnavailable('PROBE_REQUEST_LIMIT')
            if prices:
                upper_input = len(json.dumps([contents,tools,system],ensure_ascii=False).encode('utf-8')) + 4096
                reserve = (upper_input*prices['prompt'] + cloud.max_output_tokens*prices['completion'])/1_000_000
                if report['reported_cost_usd'] + reserve > args.budget_usd:
                    raise ProviderUnavailable('PROBE_BUDGET_GUARD')
            report['model_requests'] += 1
            def meter(usage):
                amount = usage.get('reported_cost_usd')
                if isinstance(amount,(int,float)):
                    report['reported_cost_usd'] = round(report['reported_cost_usd']+amount,8)
            try:
                content, usage = original_generate(contents,tools,system)
            except ProviderUnavailable as exc:
                meter(exc.details.get('request_usage',{}))
                raise
            meter(usage)
            if prices and 'reported_cost_usd' not in usage:
                raise ProviderUnavailable('PROBE_COST_UNREPORTED',{'request_usage':usage})
            return content, usage
        c.interpreter.generate = bounded_generate
        original_grounding = c._agent_wording_safe
        def checked_wording(text, facts):
            safe = original_grounding(text, facts)
            if not safe:
                # Synthetic probe only: retain rejected prose for offline diagnosis.
                report.setdefault('rejected_wording',[]).append(text)
            return safe
        c._agent_wording_safe = checked_wording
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
            input_id = f'probe-{index}'
            result = c.turn(token, text, input_id=input_id)
            report['turns'].append({'input': text, 'reply': result['reply'], 'code': result['code'],
                                    'state': result['state'], 'dialogue': result.get('dialogue', {})})
            print(json.dumps({'code': result['code'], 'state': result['state'], 'reply': result['reply'],
                              'reported_cost_usd':report['reported_cost_usd'],'model_requests':report['model_requests']}, ensure_ascii=True), flush=True)
            if result['code'] in {'SUMMARY_PLAYING', 'CORRECTED_SUMMARY'}:
                assert c.playback_finished(token, SummaryPlayback.model_validate(result['summary']))
            if result.get('dialogue',{}).get('error') or result['state'] == 'CLOSED':
                break
        final = c.snapshot(token)
        receipt = (final.get('outcome') or {}).get('receipt')
        report['receipt'] = receipt
        expected = {'P001':20,'P006':10}
        with connection(c.engine.database) as conn:
            stocks = {row['sku_id']:row['available_units'] for row in conn.execute(
                'SELECT sku_id,available_units FROM inventory WHERE distributor_id=? AND sku_id IN (?,?)',
                (state['distributor_id'],'P001','P006'))}
            orders = conn.execute('SELECT COUNT(*) FROM orders').fetchone()[0]
        before_replay = report['model_requests']
        replay_ok = bool(receipt and c.turn(token,text,input_id=input_id)==result and report['model_requests']==before_replay)
        report['checks'] = {'exact_lines':bool(receipt and {line['sku_id']:line['quantity'] for line in receipt['lines']}==expected),
            'exact_total':bool(receipt and receipt['total_paise']==sum(initial[sku]['billing_price_paise']*qty for sku,qty in expected.items())),
            'stock_reserved_once':all(stocks[sku]==initial[sku]['available_units']-qty for sku,qty in expected.items()),
            'one_order':orders==1,'replayed_approval_is_idempotent_without_api':replay_ok}
        report['passed'] = all(report['checks'].values())
        c.interpreter.client.close()
    filename = f'airouter_{cloud.model.split("/")[-1]}_order.json' if provider=='airouter' else 'stage1_groq_agent.json' if provider == 'groq' else 'stage1_cloud_agent.json'
    if (root / 'results' / filename).exists():
        filename = f'{Path(filename).stem}_{time.time_ns()}.json'
    (root / 'results' / filename).write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    print('Typed order passed:', report['passed'])
    raise SystemExit(0 if report['passed'] else 1)


if __name__ == '__main__':
    main()
