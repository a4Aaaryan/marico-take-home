"""Read the public catalogue, or explicitly allow ONE synthetic tool-selection request."""
import argparse
import json

import httpx

from app.airouter import AIRouterAgent, MODELS, model_id
from app.agent_tools import declarations
from app.providers import ProviderUnavailable
from app.settings import load_settings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--catalog', action='store_true', help='Public GET only; no key or generation charge')
    mode.add_argument('--live', action='store_true', help='Allow one paid request; no retries, speech or tool execution')
    parser.add_argument('--model', help='gemini, luna, oss or exact catalogue ID')
    args = parser.parse_args()
    settings, root = load_settings()
    if args.catalog:
        with httpx.Client(timeout=20, trust_env=False, follow_redirects=False) as client:
            response = client.get('https://api.airouter.in/v1/models')
            response.raise_for_status()
            found = {item['id']: item for item in response.json()['data']}
        report = {'source':'https://api.airouter.in/v1/models', 'generation_requests':0, 'models':[
            {'alias':alias, **{key:found.get(slug, {}).get(key) for key in
                ('id','name','type','tags','pricing','zdr')}, 'available':slug in found}
            for alias, slug in MODELS.items()]}
        path = root / 'results' / 'airouter_catalogue.json'
    else:
        try:
            selected = model_id(args.model or settings.airouter.model)
        except ValueError as exc:
            parser.error(str(exc))
        config = settings.airouter.model_copy(update={'model':selected, 'local_fallback':False, 'max_output_tokens':512})
        agent = AIRouterAgent(config)
        report = {'provider':'airouter','model':selected,'scope':'one synthetic tool-selection request',
                  'automatic_retries':0,'business_tools_executed':False,'human_voice_validated':False}
        try:
            content, metrics = agent.generate(
                [{'role':'user','parts':[{'text':'Call get_cart to check my current draft.'}]}],
                [tool for tool in declarations() if tool['name']=='get_cart'],
                'Use get_cart. Do not invent cart contents.')
            report.update(metrics)
            report['passed'] = any(part.get('functionCall', {}).get('name')=='get_cart'
                and part['functionCall']['args']=={} for part in content['parts'])
        except ProviderUnavailable as exc:
            report.update(passed=False,error=exc.code,details=exc.details)
        finally:
            agent.client.close()
        alias = next(alias for alias, slug in MODELS.items() if slug == selected)
        path = root / 'results' / f'airouter_{alias}_connectivity.json'
    path.write_text(json.dumps(report, indent=2)+'\n', encoding='utf-8')
    print(json.dumps(report, indent=2))
    if args.live and not report['passed']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
