"""Check declared business claims without prescribing conversational wording.

Annotations are model interpretations, not an independent proof of the prose.
Old slot references remain readable for compatibility; they are never required.
"""
import re

from app.providers import ProviderUnavailable
from app.languages import FACT_LABELS


EVENTS = {'CART_UPDATED':'cart_updated','CORRECTED_SUMMARY':'cart_updated','ORDER_CAPTURED':'order_captured', 'CALLBACK_CONFIRMED':'callback_booked',
          'PREFERENCE_CONFIRMED':'preference_saved', 'ESCALATED':'escalation_recorded',
          'DO_NOT_CALL':'opted_out', 'INSIGHT_RECORDED':'insight_recorded', 'CALL_ENDED':'call_ended'}


def reply_facts(facts, language='English'):
    bank, values, events = {}, {}, set()
    current_cart=None
    hindi = language == 'Hindi'
    labels = FACT_LABELS[language]
    money = lambda n: f"{'INR' if not hindi else 'रुपये'} {n//100}.{n%100:02d}"
    def visit(value):
        nonlocal current_cart
        if isinstance(value, list):
            for item in value:
                visit(item)
        elif isinstance(value, dict):
            if isinstance(value.get('cart'),dict): current_cart=value['cart']
            events.update(value.get('verified_events', []))
            if value.get('event') in EVENTS and (EVENTS[value['event']]!='cart_updated' or (value.get('current_turn') and value.get('mutation'))):
                events.add(EVENTS[value['event']])
            sku, name, pack = value.get('sku_id'), value.get('name', value.get('product_name')), value.get('pack_size')
            if sku and name and pack:
                identity = f'{name} ({pack})'
                bank[f'product.{sku}.identity'] = identity
                price = value.get('billing_price_paise', value.get('unit_price_paise'))
                if type(price) is int:
                    values[f'product.{sku}.unit_price_paise'] = price
                    bank[f'product.{sku}.price'] = f"{identity}: {money(price)} {labels['per_unit']}"
                for key, suffix in [('quantity','quantity'), ('available_units','stock'), ('proposed_units','estimate')]:
                    if type(value.get(key)) is int:
                        values[f'product.{sku}.{key}'] = value[key]
                        bank[f'product.{sku}.{suffix}'] = f"{value[key]} {labels['units' if suffix=='quantity' else suffix]} — {identity}"
                if type(value.get('line_total_paise')) is int:
                    values[f'product.{sku}.line_total_paise'] = value['line_total_paise']
                    bank[f'product.{sku}.line_total'] = f"{identity}: {money(value['line_total_paise'])} {labels['line_total']}"
            if type(value.get('total_paise')) is int:
                kind = 'order' if value.get('order_id') else 'cart'
                values[f'{kind}.total_paise'] = value['total_paise']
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
    if current_cart is not None:
        # Removed lines and old receipts cannot establish CURRENT quantities.
        for key in list(values):
            if key.startswith('product.') and key.endswith(('.quantity','.line_total_paise')): values.pop(key)
        for key in list(bank):
            if key.startswith('product.') and key.endswith(('.quantity','.line_total')): bank.pop(key)
        for line in current_cart.get('lines',[]): visit(line)
    return {'slots': bank, 'values': values, 'verified_events': sorted(events)}


def model_facts(bank):
    """Compact evidence, without repeated prewritten customer sentences."""
    return {**{key:bank[key] for key in ('values','verified_events')},
            'entities':{key.removesuffix('.identity'):value for key,value in bank['slots'].items() if key.endswith('.identity')}}


def render_reply(proposal, facts):
    if not set(proposal.claims) <= set(facts['verified_events']):
        raise ProviderUnavailable('UNSUPPORTED_OUTCOME_CLAIM')
    for claim in proposal.commercial_claims:
        if claim.fact not in facts['values'] or facts['values'][claim.fact] != claim.value:
            raise ProviderUnavailable('UNSUPPORTED_COMMERCIAL_CLAIM')
    pattern = r'\{\{([a-zA-Z0-9_.-]+)\}\}'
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
