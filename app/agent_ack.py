"""Read-only acknowledgements for completed backend writes, never retries."""


def transaction_ack(c, token, latest=None):
    response = latest or c.snapshot(token)
    outcome = response.get('outcome') or {}
    kind, code = outcome.get('kind'), response['code']
    if kind=='order':
        receipt = outcome['receipt']
        total, reference = f"{receipt['total_paise']/100:.2f}", receipt['order_id']
        en = f'Your order has been successfully recorded. The total is INR {total}, and your order reference is {reference}.'
        hi = f'आपका ऑर्डर दर्ज हो गया है। कुल राशि {total} रुपये है और ऑर्डर संदर्भ {reference} है।'
        code = 'ORDER_CAPTURED'
    elif kind=='callback':
        en = f"Your callback has been recorded for {outcome['due_at']}. Callback reference: {outcome['callback_id']}."
        hi = f"आपका कॉलबैक {outcome['due_at']} के लिए दर्ज है। संदर्भ: {outcome['callback_id']}।"
        code = 'CALLBACK_CONFIRMED'
    elif code=='PREFERENCE_CONFIRMED':
        en,hi = 'Your preference for future calls has been saved.','आगे की कॉल के लिए आपकी पसंद सेव हो गई है।'
    elif kind=='do_not_call':
        en,hi = 'Your request to stop calls has been recorded.','कॉल रोकने का आपका अनुरोध दर्ज हो गया है।'
        code = 'DO_NOT_CALL'
    elif kind=='escalated':
        en = f"Your request has been recorded for a representative. Ticket reference: {outcome['ticket_id']}."
        hi = f"प्रतिनिधि के लिए आपका अनुरोध दर्ज है। टिकट संदर्भ: {outcome['ticket_id']}।"
        code = 'ESCALATED'
    elif kind=='insight':
        en,hi = 'Your market feedback has been recorded.','बाज़ार के बारे में आपकी जानकारी दर्ज हो गई है।'
        code = 'INSIGHT_RECORDED'
    else:
        return None
    return {**response,'reply':c._say(token,en,hi),'code':code}
