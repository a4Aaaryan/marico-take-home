"""Sequential, independently admitted cart edits; no batch-wide transaction."""
import json

from app.catalogue import resolve_products
from app.contracts import State
from app.orders import OrderError
from app.turn_execution import checkpoint,reconciliation

ROUTING_FIELDS={'response_mode','request_complete','has_additional_request'}


def validate_batch(c,token,args):
    state=c.engine.session_state(token)
    if (state['state']!=State.DISCOVERY or state['mode']=='inbound' or token in c._agent_post_order or
        json.loads(c._settings(token)['pending_json'] or '{}')):
        raise OrderError('BATCH_NOT_ELIGIBLE','Use individual tools to resolve the current question or review correction before batching.')
    catalogue=c.engine.catalogue(token)
    skus=[]
    for item in args.edits:
        products=resolve_products(item.product,catalogue)
        if len(products)!=1: raise OrderError('BATCH_NOT_ELIGIBLE','Resolve ambiguous products using the existing enquiry/clarification path first. No batch edit executed.')
        skus.append(products[0]['sku_id'])
    if len(set(skus))!=len(skus):
        raise OrderError('BATCH_NOT_ELIGIBLE','Repeated SKU instructions need the individual interpretation path. No batch edit executed.')
    return skus


def pending_edits(c,token,data=None):
    memory=c._agent_memory.setdefault(token,{})
    unresolved=memory.setdefault('unresolved_edits',[])
    mutation=(data or {}).get('mutation') or (data or {}).get('reconciled_mutation')
    if mutation: unresolved[:]=[x for x in unresolved if x.get('sku_id')!=mutation['sku_id']]
    if unresolved:
        with reconciliation(): c._update(token,pending=unresolved[0]['pending'])
    return unresolved


def execute_batch(c,token,text,input_id,args,target):
    skus=validate_batch(c,token,args)  # Entire envelope checked before any item.
    from app.agent import cart_facts
    items=[]; receipts=[]
    unresolved=c._agent_memory.setdefault(token,{}).setdefault('unresolved_edits',[])
    try:
        for item,sku in zip(args.edits,skus):
            checkpoint()
            try:
                data,result=c._agent_tool(token,text,input_id,'edit_cart',item,target)
                data={**data,'event':result['code'] if result else 'OK'}
                data.pop('result',None)
                pending_edits(c,token,data)
                if data.get('mutation'): receipts.append(data['mutation'])
                items.append({'product':item.product,'status':'succeeded','data':data})
            except OrderError as exc:
                pending=json.loads(c._settings(token)['pending_json'] or '{}')
                if pending.get('sku_id')!=sku: pending={'kind':'quantity','sku_id':sku} if 'QUANTITY' in exc.code else {'kind':'agent_product','choices':[sku]}
                issue={'code':exc.code,'product':item.product,'sku_id':sku,'pending':pending,'status':'rejected_or_unresolved'}
                unresolved.append(issue)
                items.append({'product':item.product,'status':'unresolved','data':{'error':exc.code,'message':str(exc)}})
    finally:
        pending_edits(c,token)
    data={'items':items,'mutations':receipts,'unresolved_operations':list(unresolved),
          'cart':cart_facts(c.engine.cart(token)),'current_turn':True}
    return data,c._response(token,'','CART_PARTIAL' if unresolved else 'CART_UPDATED')


def business_key(value):
    if isinstance(value,list): return [business_key(x) for x in value]
    if not isinstance(value,dict): return value
    return {key:business_key(item) for key,item in value.items() if key not in ROUTING_FIELDS |
            {'evidence','quantity_expression','reply_language','language_basis','language_only'}}
