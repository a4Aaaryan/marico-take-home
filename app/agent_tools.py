"""Allowlisted, typed tool arguments. Account/price/stock authority stays local."""
from typing import Literal
from functools import lru_cache
from copy import deepcopy

from pydantic import BaseModel, ConfigDict, Field
from app.languages import ActiveLanguage


class Arguments(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


TURN_LANGUAGE_FIELDS={'reply_language','language_basis','language_only'}


class TurnArguments(Arguments):
    reply_language: ActiveLanguage | None = Field(default=None,description='Reply language for this turn, from session.available_languages.')
    language_basis: Literal['explicit_request','substantial_utterance','retain'] = Field(default='retain',description='Explicit request wins; follow substantial utterance language. Retain for short acknowledgements or brand names.')
    language_only: bool = Field(default=False,description='True if this turn only chooses a language; it grants no discussion consent or business authorization.')


class Evidence(TurnArguments):
    # Legacy clients may still send this. Only cart edits use it as a scope hint;
    # every other action is bound to the real turn by the server.
    evidence: str = Field(default='', max_length=1000, description='Optional current-utterance item excerpt. Preserve its language; do not translate it.')


class Access(Evidence):
    identity: Literal['confirmed', 'denied', 'unclear'] = 'unclear'
    permission: Literal['granted', 'refused', 'unclear'] = 'unclear'
    permission_source: Literal['discussion_consent','language_preference','unclear'] = Field(default='unclear',description='Independent discussion-permission meaning. A language choice alone is language_preference, never discussion_consent.')


class ProductQuery(TurnArguments):
    query: str = Field(default='', max_length=120)
    queries: list[str] = Field(default_factory=list,max_length=8,description='Independent product/pack/category searches for a comparison or multi-product question; batch in one call.')


class Edit(Evidence):
    operation: Literal['set', 'add', 'remove']
    product: str = Field(min_length=1, max_length=120, description='Exact product AND pack, or the product unambiguously referenced in context. Never invent a pack.')
    quantity: int | None = Field(default=None, ge=1, le=100000)
    unit: Literal['sellable_unit', 'boxes', 'litre'] = 'sellable_unit'
    request_status: Literal['requested', 'conditional', 'negated', 'question', 'unclear'] = Field(default='unclear', description='Meaning of the FULL current utterance in any language. Polite question-form instructions can be requested; information-seeking questions, negation and unresolved conditions do not authorise changes.')
    quantity_status: Literal['explicit', 'missing', 'ambiguous'] = Field(default='ambiguous', description='Whether the retailer stated an exact item count. Interpret original-language number words and exact expressions; vague amounts are ambiguous, pack sizes are not item counts.')
    quantity_expression: str = Field(default='', max_length=120, description='Original words expressing the item count, especially number words in any language. Never use the product pack size. Empty when count is missing.')
    increment_intent: Literal['new_increment','retry_previous','unclear'] = Field(default='unclear',description='When recovering an earlier incremental edit, distinguish a genuinely additional purchase from retrying the already successful edit. Ask if unclear.')
    retry_mutation_id: str | None = Field(default=None,max_length=40,description='Own-session recovery receipt being retried; required for retry_previous. Never invent one.')
    response_mode: Literal['backend_acknowledgement','continue_conversation'] = 'continue_conversation'
    request_complete: bool = Field(default=False,description='True only if this edit addresses the ENTIRE retailer request; no remaining question, objection or condition.')
    has_additional_request: bool = Field(default=True,description='True for any extra discussion, question, objection, condition or proposal beyond the edit.')


class EditBatch(TurnArguments):
    edits: list[Edit] = Field(min_length=1,max_length=8,description='Independent distinct-SKU edits with original-language evidence for each item. Never use for repeated SKU instructions or review corrections.')
    response_mode: Literal['backend_acknowledgement','continue_conversation'] = 'continue_conversation'
    request_complete: bool = False
    has_additional_request: bool = True


class Approval(TurnArguments):
    assent: Literal['affirmative', 'negative', 'conditional', 'unclear']
    unconditional: bool = Field(default=False,description='The current utterance approves the exact pending target without an unresolved condition. Interpret meaning in its language.')
    has_correction: bool = Field(default=False,description='This utterance requests a NEW change to the pending target. Mentioning an earlier completed correction is not a new change.')
    scope: Literal['current_order', 'callback', 'preference', 'none'] = Field(default='none',description='What is actually being approved, based on the current question and conversation history.')


class CommercialClaim(Arguments):
    fact: str = Field(max_length=120, description='Exact key from reply_facts.values, e.g. product.P018.unit_price_paise or cart.total_paise.')
    value: int = Field(description='Authoritative numeric value of the fact; money is in paise. Never use an unrelated product value.')


class Reply(TurnArguments):
    text: str = Field(min_length=1, max_length=1800, description='Natural customer-facing prose. Numbers, product names and pack sizes are allowed directly; no placeholders required.')
    claims: list[Literal['cart_updated','order_captured','callback_booked','preference_saved','escalation_recorded','opted_out','insight_recorded','call_ended','delivery_confirmed','delivery_promised','discount_granted','discount_promised']] = Field(description='All affirmative outcome assertions and future commercial commitments in the response. Negations, questions and hypothetical explanations are not affirmative claims. Only verified_events may be asserted.')
    commercial_claims: list[CommercialClaim] = Field(default_factory=list, max_length=16, description='Declare asserted unit prices, availability, draft quantities and totals using reply_facts.values. Product mentions, pack-size questions and asking a desired quantity need no claim.')
    focus_products: list[str] = Field(default_factory=list, max_length=8, description='Catalogue SKU IDs currently being discussed, if useful for follow-up references. Not an order instruction.')
    awaiting: Literal['none','product','pack','quantity'] = Field(default='none', description='The specific detail requested from the retailer, if any. Keep product/pack choice distinct from desired order quantity.')


class Callback(Evidence):
    at: str = Field(max_length=60, description='Future absolute ISO timestamp with +05:30, resolved using simulation_time.')


class Preference(Evidence):
    style: Literal['short', 'normal']


class Escalation(Evidence):
    kind: Literal['complaint', 'human_request', 'commercial_request', 'unsupported_language']


class Language(Evidence):
    language: ActiveLanguage


class End(Evidence):
    reason: Literal['refusal', 'ended', 'wrong_retailer']


TOOLS = {
    'respond': (Reply, 'Reply in natural prose; declare asserted commercial facts and completed outcomes, and optionally retain product focus. Questions and product pack sizes are unrestricted. This never executes a business write.'),
    'get_order_receipt': (Arguments, 'Read the captured order for this session. After capture the call remains open for questions, but this order is immutable.'),
    'update_call_access': (Access, 'Interpret current identity and permission naturally. Identity alone is not permission. Never infer either from a question or a greeting.'),
    'get_account_overview': (Arguments, 'Own purchase history, historical restock estimates and preferences. Shop stock is UNKNOWN; ask the retailer. After permission, proactively use this before a relevant restock question.'),
    'get_products': (ProductQuery, 'Authoritative product packs, billing prices, MOQ and distributor availability; empty query lists the catalogue. Not shop stock.'),
    'get_cart': (Arguments, 'Current draft, total and full-readback status. A draft is not a confirmed order.'),
    'edit_cart': (Edit, 'Set total, add EXTRA units, or remove a whole product. Interpret meaning in the retailer language; use one action per item. For multiple items, evidence scopes ONLY this item and its count, in original wording. Resolve pronouns from context; ask about missing quantities. No boxes without conversion. Never execute conditional or negated requests.'),
    'edit_cart_batch': (EditBatch, 'Edit up to eight distinct independent products in one proposal. Same source and quantity safeguards as edit_cart; results are item-specific. Ordinary discovery only; use existing tools for ambiguity, repeated SKU operations or corrections to an existing review.'),
    'prepare_order_summary': (Arguments, 'Read the FULL authoritative financial summary. Required before approval. Never approve on the same utterance as a new readback or correction.'),
    'confirm_order': (Approval, 'Only fresh unconditional approval of the exact complete financial review, acknowledged as displayed OR fully played. Questions, new changes or unresolved conditions are not approval.'),
    'get_offer': (Arguments, 'One relevant optional cross-sell/trade-up suggestion; never add it automatically or repeat a declined offer.'),
    'decline_offer': (Evidence, 'Decline the pending suggestion while preserving the main draft and continuing the call.'),
    'propose_callback': (Callback, 'Propose a future appointment for separate confirmation; does not book it. Use when retailer is busy.'),
    'propose_preference': (Preference, 'Propose saving brief/normal replies for FUTURE calls. Needs separate confirmation. Do not save a temporary instruction.'),
    'confirm_proposal': (Approval, 'Approve ONLY the callback/preference proposed in an earlier turn, never an order. Reject conditional agreement.'),
    'set_language': (Language, 'Switch the active session language to an available candidate in session.available_languages. Does not save retailer preference or approve anything. Use on an explicit switch request or clear sustained language preference, not short acknowledgements or brand names.'),
    'escalate': (Escalation, 'Record a non-terminal simulated representative ticket for a complaint, human request or unauthorised discount/delivery request. Preserve the draft and continue the call; this is not a human transfer or approval.'),
    'record_insight': (Evidence, 'Record attributed retailer market feedback and continue the call. This does not update inventory or establish independently verified market research.'),
    'opt_out': (Evidence, 'Immediately honour do-not-call and cancel callbacks, even before identity/permission.'),
    'end_call': (End, 'Close on an explicit request to end, wrong retailer, or refusal of this call. Declining an optional product is decline_offer instead.'),
}


TOOLS={name:(TurnArguments if contract is Arguments else contract,description) for name,(contract,description) in TOOLS.items()}


@lru_cache(maxsize=8)
def _declarations(include_batch=False,include_ack=False,compact_schema=False):
    # Gemini supports nullable primitive fields. Keep the schema small and omit
    # JSON Schema metadata that is not part of its function parameter subset.
    def clean(value, definitions):
        if isinstance(value, list):
            return [clean(v,definitions) for v in value]
        if not isinstance(value, dict):
            return value
        if '$ref' in value:
            return clean(definitions[value['$ref'].rsplit('/',1)[-1]],definitions)
        result = {k: clean(v,definitions) for k, v in value.items()
                  if k not in {'title', 'default', 'additionalProperties', '$defs'}}
        if 'anyOf' in result:
            options = result.pop('anyOf')
            result.update(next(v for v in options if v.get('type') != 'null'))
            result['nullable'] = True
        return result
    result = []
    for name, (contract, description) in TOOLS.items():
        if name=='edit_cart_batch' and not include_batch: continue
        raw = contract.model_json_schema()
        schema = clean(raw,raw.get('$defs',{}))
        schema['required']=list(dict.fromkeys(schema.get('required',[])+sorted(TURN_LANGUAGE_FIELDS)))
        schema['properties']['reply_language'].pop('nullable',None)
        if compact_schema:
            descriptions={'reply_language':'Reply language for this turn.',
                          'language_basis':'Explicit request wins, then substantial utterance; retain for short acknowledgements/brands.',
                          'language_only':'Only a language choice; grants no consent or business authorization.'}
            for key,description in descriptions.items(): schema['properties'][key]['description']=description
        if name=='update_call_access':
            schema['required'].append('permission_source')
        if name not in {'edit_cart','edit_cart_batch'}:
            schema['properties'].pop('evidence', None)
        elif name=='edit_cart':
            # Required in new model calls; Python defaults retain old fixtures.
            schema['required'] = list(dict.fromkeys(schema.get('required', []) + ['request_status', 'quantity_status', 'quantity_expression','increment_intent']))
        if name=='edit_cart_batch':
            inner=schema['properties']['edits']['items']
            for field in TURN_LANGUAGE_FIELDS | {'response_mode','request_complete','has_additional_request'}:
                inner['properties'].pop(field,None)
            inner['required']=list(dict.fromkeys(inner.get('required',[])+['request_status','quantity_status','quantity_expression','increment_intent','evidence']))
        if name=='edit_cart' and not include_ack:
            for key in ('response_mode','request_complete','has_additional_request'): schema['properties'].pop(key,None)
        if name in {'confirm_order', 'confirm_proposal'}:
            schema['required'] = list(schema['properties'])
        result.append({'name': name, 'description': description, 'parameters': schema})
    return result


def declarations(include_batch=False,include_ack=False,compact_schema=False):
    return deepcopy(_declarations(include_batch,include_ack,compact_schema))
