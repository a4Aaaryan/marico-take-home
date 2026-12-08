"""One opt-in synthetic Groq tool request; executes no business tools."""
import argparse
import json

from app.agent_tools import declarations
from app.groq import GroqAgent
from app.providers import ProviderUnavailable
from app.settings import load_settings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true')
    args = parser.parse_args()
    if not args.live:
        parser.error('Use --live to authorize exactly one request, with no retries.')
    settings, root = load_settings()
    config = settings.groq.model_copy(update={'local_fallback': False, 'max_output_tokens': 256})
    model = GroqAgent(config)
    report = {'provider': 'groq', 'model': config.model, 'scope': 'one synthetic tool-selection check',
              'requests': 1, 'automatic_retries': 0, 'business_tools_executed': False,
              'human_voice_validated': False}
    try:
        content, metrics = model.generate(
            [{'role': 'user', 'parts': [{'text': 'Please call get_cart to check my current draft.'}]}],
            [tool for tool in declarations() if tool['name'] == 'get_cart'],
            'Use the get_cart tool. Do not invent the cart contents.')
        report.update(metrics)
        report['passed'] = any(part.get('functionCall', {}).get('name') == 'get_cart'
                               and part['functionCall']['args'] == {} for part in content['parts'])
    except ProviderUnavailable as exc:
        report.update(passed=False, error=exc.code, details=exc.details)
    (root / 'results' / 'stage1_groq_connectivity.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, indent=2))
    raise SystemExit(0 if report['passed'] else 1)


if __name__ == '__main__':
    main()
