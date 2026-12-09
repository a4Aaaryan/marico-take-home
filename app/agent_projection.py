"""Model-visible deduplication; canonical records and verifier evidence stay intact."""
from copy import deepcopy


def compact(value):
    if isinstance(value,list): return [compact(item) for item in value]
    if not isinstance(value,dict): return value
    out={key:compact(item) for key,item in value.items()
         if not (key.endswith('_inr') and key[:-4]+'_paise' in value)}
    if 'delivery' in out:
        delivery=out['delivery'] or {}
        out['delivery']={key:delivery.get(key) for key in
            ('response_id','generated','displayed','playback_started','playback_completed','interrupted')}
        out['delivery']['presentation']='known' if delivery.get('presented_at') is not None else 'unknown'
    return out


class Projection:
    def __init__(self,context,bank):
        self.context=compact(context)
        self.bank=deepcopy(bank)

    def result(self,data,bank):
        out=compact({key:value for key,value in data.items() if key!='reply_facts'})
        session=out.pop('session',None)
        if session is not None:
            # Dialogue was already sent with the initial utterance. State/access
            # transitions expose all newly relevant fields, including account facts.
            session.pop('recent_dialogue',None)
            delta={key:value for key,value in session.items() if key!='reply_facts' and self.context.get(key)!=value}
            if 'cart' in out and delta.get('cart')==out['cart']: delta.pop('cart')
            self.context.update(session)
            if delta: out['state_update']=delta
        changed={key:value for key,value in bank['values'].items() if self.bank['values'].get(key)!=value}
        removed=[key for key in self.bank['values'] if key not in bank['values']]
        entities={key:value for key,value in bank['entities'].items() if self.bank['entities'].get(key)!=value}
        out['fact_update']={'values':changed,'removed_values':removed,'entities':entities,
                            'verified_events':bank['verified_events']}
        self.bank=deepcopy(bank)
        return out
