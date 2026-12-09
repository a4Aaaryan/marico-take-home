"""Allowlisted, typed tool arguments. Account/price/stock authority stays local."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Arguments(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


class Evidence(Arguments):
    # Legacy clients may still send this. Only cart edits use it as a scope hint;
    # every other action is bound to the real turn by the server.
    evidence: str = Field(default='', max_length=1000, description='Optional current-utterance item excerpt. Preserve its language; do not translate it.')


class Access(Evidence):
    identity: Literal['confirmed', 'denied', 'unclear'] = 'unclear'
    permission: Literal['granted', 'refused', 'unclear'] = 'unclear'


class ProductQuery(Arguments):
    query: str = Field(default='', max_length=120)


class Edit(Evidence):
    operation: Literal['set', 'add', 'remove']
    product: str = Field(min_length=1, max_length=120, description='Exact product AND pack, or the product unambiguously referenced in context. Never invent a pack.')
    quantity: int | None = Field(default=None, ge=1, le=100000)
    unit: Literal['sellable_unit', 'boxes', 'litre'] = 'sellable_unit'
    request_status: Literal['requested', 'conditional', 'negated', 'question', 'unclear'] = Field(default='requested', description='Meaning of the FULL current utterance in any language. Questions, negation, conditions and uncertain requests must not be treated as unconditional requests.')
    quantity_status: Literal['explicit', 'missing', 'ambiguous'] = Field(default='explicit', description='Whether the retailer stated an exact item count. Interpret original-language number words and exact expressions; vague amounts are ambiguous, pack sizes are not item counts.')
    quantity_expression: str = Field(default='', max_length=120, description='Original words expressing the item count, especially number words in any language. Never use the product pack size. Empty when count is missing.')


class Approval(Arguments):
    assent: Literal['affirmative', 'negative', 'conditional', 'unclear']


class Callback(Evidence):
    at: str = Field(max_length=60, description='Future absolute ISO timestamp with +05:30, resolved using simulation_time.')


class Preference(Evidence):
    style: Literal['short', 'normal']


class Escalation(Evidence):
    kind: Literal['complaint', 'human_request', 'commercial_request', 'unsupported_language']


class Language(Evidence):
    language: Literal['English', 'Hindi']


class End(Evidence):
    reason: Literal['refusal', 'ended', 'wrong_retailer']


TOOLS = {
    'update_call_access': (Access, 'Interpret current identity and permission naturally. Identity alone is not permission. Never infer either from a question or a greeting.'),
    'get_account_overview': (Arguments, 'Own purchase history, historical restock estimates and preferences. Shop stock is UNKNOWN; ask the retailer. After permission, proactively use this before a relevant restock question.'),
    'get_products': (ProductQuery, 'Authoritative product packs, billing prices, MOQ and distributor availability; empty query lists the catalogue. Not shop stock.'),
    'get_cart': (Arguments, 'Current draft, total and full-readback status. A draft is not a confirmed order.'),
    'edit_cart': (Edit, 'Set total, add EXTRA units, or remove a whole product. Interpret meaning in the retailer language; use one action per item. For multiple items, evidence scopes ONLY this item and its count, in original wording. Resolve pronouns from context; ask about missing quantities. No boxes without conversion. Never execute conditional or negated requests.'),
    'prepare_order_summary': (Arguments, 'Read the FULL authoritative financial summary. Required before approval. Never approve on the same utterance as a new readback or correction.'),
    'confirm_order': (Approval, 'Only fresh unconditional approval of the exact already-completed readback. Questions, changes or unresolved delivery/discount conditions are not approval.'),
    'get_offer': (Arguments, 'One relevant optional cross-sell/trade-up suggestion; never add it automatically or repeat a declined offer.'),
    'decline_offer': (Evidence, 'Decline the pending suggestion while preserving the main draft and continuing the call.'),
    'propose_callback': (Callback, 'Propose a future appointment for separate confirmation; does not book it. Use when retailer is busy.'),
    'propose_preference': (Preference, 'Propose saving brief/normal replies for FUTURE calls. Needs separate confirmation. Do not save a temporary instruction.'),
    'confirm_proposal': (Approval, 'Approve ONLY the callback/preference proposed in an earlier turn, never an order. Reject conditional agreement.'),
    'set_language': (Language, 'Switch current conversation language. English and Hindi are the currently installed speech candidates.'),
    'escalate': (Escalation, 'Record a simulated representative ticket for a complaint, human request or an unauthorised discount/delivery request.'),
    'record_insight': (Evidence, 'Record retailer-provided market information and close a no-order call. This never updates shop or distributor inventory.'),
    'opt_out': (Evidence, 'Immediately honour do-not-call and cancel callbacks, even before identity/permission.'),
    'end_call': (End, 'Close on an explicit request to end, wrong retailer, or refusal of this call. Declining an optional product is decline_offer instead.'),
}


def declarations():
    # Gemini supports nullable primitive fields. Keep the schema small and omit
    # JSON Schema metadata that is not part of its function parameter subset.
    def clean(value):
        if isinstance(value, list):
            return [clean(v) for v in value]
        if not isinstance(value, dict):
            return value
        result = {k: clean(v) for k, v in value.items()
                  if k not in {'title', 'default', 'additionalProperties'}}
        if 'anyOf' in result:
            options = result.pop('anyOf')
            result.update(next(v for v in options if v.get('type') != 'null'))
            result['nullable'] = True
        return result
    result = []
    for name, (contract, description) in TOOLS.items():
        schema = clean(contract.model_json_schema())
        if name != 'edit_cart':
            schema['properties'].pop('evidence', None)
        else:
            # Required in new model calls; Python defaults retain old fixtures.
            schema['required'] = list(dict.fromkeys(schema.get('required', []) + ['request_status', 'quantity_status', 'quantity_expression']))
        result.append({'name': name, 'description': description, 'parameters': schema})
    return result
