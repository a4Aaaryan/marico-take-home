"""Entity-bound commercial slots and verified outcome claims for LLM wording.

The model writes the prose. Commercial values are inserted by the backend as
complete entity/value phrases, rather than permitting unrelated known numbers.
Claim annotations are model interpretations, not an independent proof of prose.
"""
import re
import unicodedata

from app.providers import ProviderUnavailable
from app.languages import FACT_LABELS


EVENTS = {'ORDER_CAPTURED':'order_captured', 'CALLBACK_CONFIRMED':'callback_booked',
          'PREFERENCE_CONFIRMED':'preference_saved', 'ESCALATED':'escalation_recorded',
          'DO_NOT_CALL':'opted_out', 'INSIGHT_RECORDED':'insight_recorded', 'CALL_ENDED':'call_ended'}


def reply_facts(facts, language='English'):
    bank, events = {}, set()
    hindi = language == 'Hindi'
    labels = FACT_LABELS[language]
    money = lambda n: f"{'INR' if not hindi else 'रुपये'} {n / 100:.2f}"
    def visit(value):
        if isinstance(value, list):
            for item in value:
                visit(item)
        elif isinstance(value, dict):
            events.update(value.get('verified_events', []))
            if value.get('event') in EVENTS:
                events.add(EVENTS[value['event']])
            sku, name, pack = value.get('sku_id'), value.get('name', value.get('product_name')), value.get('pack_size')
            if sku and name and pack:
                identity = f'{name} ({pack})'
                bank[f'product.{sku}.identity'] = identity
                price = value.get('billing_price_paise', value.get('unit_price_paise'))
                if type(price) is int:
                    bank[f'product.{sku}.price'] = f"{identity}: {money(price)} {labels['per_unit']}"
                for key, suffix in [('quantity','quantity'), ('available_units','stock'), ('proposed_units','estimate')]:
                    if type(value.get(key)) is int:
                        bank[f'product.{sku}.{suffix}'] = f"{value[key]} {labels['units' if suffix=='quantity' else suffix]} — {identity}"
                if type(value.get('line_total_paise')) is int:
                    bank[f'product.{sku}.line_total'] = f"{identity}: {money(value['line_total_paise'])} {labels['line_total']}"
            if type(value.get('total_paise')) is int:
                kind = 'order' if value.get('order_id') else 'cart'
                bank[f'{kind}.total'] = f"{labels[kind]}: {money(value['total_paise'])}"
            if value.get('order_id') and value.get('confirmation_status') == 'confirmed':
                events.add('order_captured')
                bank['order.reference'] = f"{labels['reference']}: {value['order_id']}"
            if value.get('callback_at'):
                bank['callback.time'] = f"{labels['callback']}: {value['callback_at']}"
            for key, item in value.items():
                if key != 'reply_facts':
                    visit(item)
    visit(facts)
    return {'slots': bank, 'verified_events': sorted(events)}


def render_reply(proposal, facts):
    if not set(proposal.claims) <= set(facts['verified_events']):
        raise ProviderUnavailable('UNSUPPORTED_OUTCOME_CLAIM')
    pattern = r'\{\{([a-zA-Z0-9_.-]+)\}\}'
    bare = re.sub(pattern, '', proposal.text)
    if any(unicodedata.category(char) == 'Nd' for char in bare):
        raise ProviderUnavailable('COMMERCIAL_REFERENCE_REQUIRED')
    if '{{' in re.sub(pattern, '', proposal.text) or '}}' in re.sub(pattern, '', proposal.text):
        raise ProviderUnavailable('INVALID_FACT_REFERENCE')
    def replace(match):
        if match[1] not in facts['slots']:
            raise ProviderUnavailable('INVALID_FACT_REFERENCE')
        return facts['slots'][match[1]]
    text = re.sub(pattern, replace, proposal.text).strip()
    if not text or len(text) > 4000:
        raise ProviderUnavailable('INVALID_REPLY_LENGTH')
    return text
