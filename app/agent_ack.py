"""Read-only acknowledgements for completed backend writes, never retries."""


def transaction_ack(c, token, latest=None):
    response = latest or c.snapshot(token)
    outcome = response.get('outcome') or {}
    kind, code = outcome.get('kind'), response['code']
    if kind=='order':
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
        return None
    keys={'ORDER_CAPTURED':('order_ack',{'total':total,'reference':reference})} if code=='ORDER_CAPTURED' else {}
    if code=='CALLBACK_CONFIRMED': keys[code]=('callback_ack',{'at':outcome['due_at'],'reference':outcome['callback_id']})
    if code=='ESCALATED': keys[code]=('escalation_ack',{'reference':outcome['ticket_id']})
    simple={'PREFERENCE_CONFIRMED':'preference_ack','DO_NOT_CALL':'optout_ack','INSIGHT_RECORDED':'insight_ack','CALL_ENDED':'ended'}
    key,values=keys.get(code,(simple.get(code),{}))
    return {**response,'reply':c._msg(token,key,**values),'code':code,
            'language':c._settings(token)['language'],**c._language_metadata(token)}
