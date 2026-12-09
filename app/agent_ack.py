"""Read-only acknowledgements for completed backend writes, never retries."""


def transaction_ack(c, token, latest=None, *, mutations=(),unresolved=()):
    response = latest or c.snapshot(token)
    outcome = response.get('outcome') or {}
    kind, code = outcome.get('kind'), response['code']
    if code=='CALL_ENDED':
        pass
    elif kind=='order':
        receipt = outcome['receipt']
        from app.localization import money
        total, reference = money(receipt['total_paise']), receipt['order_id']
        code = 'ORDER_CAPTURED'
    elif kind=='callback':
        code = 'CALLBACK_CONFIRMED'
    elif code=='PREFERENCE_CONFIRMED':
        pass
    elif kind=='do_not_call':
        code = 'DO_NOT_CALL'
    elif kind=='escalated':
        code = 'ESCALATED'
    elif kind=='insight':
        code = 'INSIGHT_RECORDED'
    elif code=='CALL_ENDED' or kind in {'ended','disconnected','refusal','wrong_retailer'}:
        code='CALL_ENDED'
    else:
        return cart_ack(c,token,mutations,unresolved) if mutations else None
    keys={'ORDER_CAPTURED':('order_ack',{'total':total,'reference':reference})} if code=='ORDER_CAPTURED' else {}
    if code=='CALLBACK_CONFIRMED': keys[code]=('callback_ack',{'at':outcome['due_at'],'reference':outcome['callback_id']})
    if code=='ESCALATED': keys[code]=('escalation_ack',{'reference':outcome['ticket_id']})
    simple={'PREFERENCE_CONFIRMED':'preference_ack','DO_NOT_CALL':'optout_ack','INSIGHT_RECORDED':'insight_ack','CALL_ENDED':'ended'}
    key,values=keys.get(code,(simple.get(code),{}))
    wording=c._msg(token,key,**values)
    if mutations and kind in {'escalated','insight'}:
        wording=cart_ack(c,token,mutations,unresolved)['reply']+'\n'+wording
    return {**response,'reply':wording,'code':code,
            'language':c._settings(token)['language'],**c._language_metadata(token)}


def cart_ack(c,token,mutations,unresolved=()):
    from app.localization import money
    cart=c.engine.cart(token)
    current={line.sku_id:line for line in cart.lines}
    by_sku={}
    for receipt in mutations: by_sku.setdefault(receipt['sku_id'],receipt)
    parts=[c._msg(token,'mutation_done')] if mutations else []
    if not mutations:
        by_sku={line.sku_id:{'product_name':line.product_name,'pack_size':line.pack_size,'previous_quantity':line.quantity} for line in cart.lines}
    for sku,receipt in by_sku.items():
        parts.append(c._msg(token,'mutation_line',product=receipt['product_name'],pack=receipt['pack_size'],
            before=receipt['previous_quantity'],after=current[sku].quantity if sku in current else 0))
    parts.append(c._msg(token,'draft_total',total=money(cart.total_paise)))
    if unresolved: parts.append(c._msg(token,'clarify_items',items=', '.join(dict.fromkeys(item.get('product') or item.get('query') or item['code'] for item in unresolved))))
    return c._response(token,' '.join(parts),'CART_PARTIAL' if unresolved else 'CART_UPDATED')


def catalogue_ack(c,token,queries):
    options=[]
    for item in queries:
        options.extend(f"{p['name']} {p['pack_size']}" for p in item.get('catalogue_candidates',[]))
    if not options: return None
    return c._response(token,c._msg(token,'catalogue_clarify',items=', '.join(dict.fromkeys(options))),'CLARIFY_PRODUCT')


def catalogue_recovery(c,token,facts):
    """Read-only facts, not an unverified recommendation or promised outcome."""
    from app.agent_verification import reply_evidence
    from app.localization import money
    state=c.engine.session_state(token)
    if not (state['verified'] and state['permission'] and state['state']=='DISCOVERY'):
        return None
    # Pending callbacks/preferences must retain their own explicit question.
    import json
    if json.loads(c._settings(token)['pending_json'] or '{}'):
        return None
    from app.agent_reply import reply_facts
    known=reply_evidence('',reply_facts(facts),facts,state,{})['catalogue_results']
    queried=[p['sku_id'] for fact in facts for p in fact.get('products',[]) if p.get('sku_id')]
    ids=list(dict.fromkeys(queried or [p['sku_id'] for p in known]))
    current={p['sku_id']:p for p in c.engine.catalogue(token)}
    products=[current[sku] for sku in ids if sku in current][:3]
    if not products: return None
    items='; '.join(f"{p['name']} {p['pack_size']}: {money(p['billing_price_paise'])} ({p['selling_unit']})" for p in products)
    return c._response(token,c._msg(token,'catalogue_recovery',items=items),'CATALOGUE_RECOVERY')
