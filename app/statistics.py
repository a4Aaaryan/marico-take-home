"""Scoped CPU heuristics over purchase summaries; no forecast or peer records."""
from datetime import date,datetime
from fractions import Fraction

from app.contracts import RecommendationEvidence
from app.database import connection


def historical_mean(last,previous):
    if any(type(n) is not int or n<=0 for n in (last,previous)):
        return None
    return (last+previous+1)//2


def implied_urgency(elapsed,last,monthly):
    if elapsed is None or elapsed<0 or any(type(n) is not int or n<=0 for n in (last,monthly)):
        return None
    return float(Fraction(elapsed*monthly,30*last))


def scenario_quantity(low,base,high,moq,stock,shortage_cost=1,excess_cost=1):
    """Optional assumed-loss sensitivity only; production uses historical mean."""
    values=(low,base,high,moq,stock)
    if any(type(n) is not int for n in values) or not 0<low<=base<=high or moq<1 or stock<0:
        raise ValueError('Use ordered positive integer scenarios, MOQ and stock')
    short,excess = Fraction(str(shortage_cost)),Fraction(str(excess_cost))
    if short<=0 or excess<=0:
        raise ValueError('Scenario costs must be positive assumed values')
    if stock<moq:
        return None
    scenarios=((low,Fraction(1,4)),(base,Fraction(1,2)),(high,Fraction(1,4)))
    candidates={moq,stock,*[min(stock,max(moq,n)) for n in (low,base,high)]}
    def loss(q):
        return sum(weight*(short*max(d-q,0)+excess*max(q-d,0)) for d,weight in scenarios)
    return min(candidates,key=lambda q:(loss(q),q))


def explanation_audit(item):
    """Check each emitted reason and numeric calculation, independently of prose."""
    h=item.get('own_history') or {}
    base=historical_mean(h.get('last_quantity'),h.get('previous_quantity'))
    stock,moq=item['available_units'],item['moq_units']
    checks={
        'own_purchase_history':bool(h),
        'historical_mean':base is not None and item.get('base_units')==base,
        'in_stock':stock>=moq,
        'stock_limited':base is not None and base>stock,
        'moq_floor':base is not None and base<moq,
        'implied_interval':implied_urgency(h.get('elapsed_days'),h.get('last_quantity'),h.get('average_monthly_quantity')) is not None,
        'preferred_brand':item['brand'] in item.get('preferred_brands',[]),
        'own_cross_sell_hint':item.get('hint_evidence') in HINTS and item['sku_id'] in HINTS[item['hint_evidence']],
    }
    unsupported=[code for code in item['reason_codes'] if not checks.get(code,False)]
    numeric=[]
    expected=min(stock,max(moq,base)) if base is not None and stock>=moq else None
    if item['proposed_units']!=expected:
        numeric.append('proposed_units')
    urgency=implied_urgency(h.get('elapsed_days'),h.get('last_quantity'),h.get('average_monthly_quantity'))
    if item.get('urgency')!=urgency:
        numeric.append('urgency')
    if item.get('suggested_total_paise')!=(expected*item['billing_price_paise'] if expected is not None else None):
        numeric.append('suggested_total_paise')
    return {'emitted':len(item['reason_codes']),'supported':len(item['reason_codes'])-len(unsupported),
            'unsupported_reasons':unsupported,'unsupported_numeric_fields':numeric}


HINTS={
    'Saffola Gold replenishment':['P006','P007'],
    'Saffola Oats cross-sell':['P009','P010','P011'],
    'Livon / Set Wet personal care cross-sell':['P012','P013','P014','P015'],
    'Parachute 200 ml to 500 ml trade-up':['P001'],
}


class StatisticalPolicy:
    def __init__(self,engine,*,pitch_limit=2):
        self.engine,self.pitch_limit=engine,pitch_limit

    def _rows(self,token):
        with connection(self.engine.database) as conn:
            session=self.engine._session(conn,token)
            self.engine._active(session)
            prefs=dict(conn.execute('SELECT * FROM preferences WHERE retailer_id=?',(session['retailer_id'],)).fetchone())
            products=[dict(r) for r in conn.execute('SELECT p.*,i.available_units FROM products p JOIN inventory i USING(sku_id) WHERE i.distributor_id=?',(session['distributor_id'],))]
            histories={r['sku_id']:dict(r) for r in conn.execute('SELECT sku_id,order_date,last_quantity,previous_quantity,average_monthly_quantity FROM purchase_history WHERE retailer_id=? AND order_date<=?',(session['retailer_id'],self.engine.clock.now().date().isoformat()))}
            recent={}
            for row in conn.execute('SELECT l.sku_id,l.quantity,o.created_at FROM orders o JOIN order_lines l USING(order_id) WHERE o.retailer_id=? AND o.created_at<=? ORDER BY o.created_at DESC,o.rowid DESC',(session['retailer_id'],self.engine.clock.now().isoformat())):
                recent.setdefault(row['sku_id'],[])
                if len(recent[row['sku_id']])<2:
                    recent[row['sku_id']].append(dict(row))
            rejected={r[0] for r in conn.execute('SELECT sku_id FROM recommendation_rejections WHERE retailer_id=? AND expires_at>?',(session['retailer_id'],self.engine.clock.now().isoformat()))}
            cart={r[0] for r in conn.execute('SELECT sku_id FROM draft_lines WHERE session_id=?',(session['session_id'],))}
        for sku,orders in recent.items():
            old=histories.get(sku,{})
            histories[sku]={**old,'sku_id':sku,'order_date':datetime.fromisoformat(orders[0]['created_at']).date().isoformat(),
                            'last_quantity':orders[0]['quantity'],
                            'previous_quantity':orders[1]['quantity'] if len(orders)>1 else old.get('last_quantity'),
                            'provenance':'captured_reservation_not_delivery'}
        return products,histories,prefs,rejected,cart

    def _evidence(self,p,history,prefs):
        # Only whitelisted product fields leave the repository: no source JSON.
        p={key:p[key] for key in ('sku_id','brand','name','pack_size','selling_unit','billing_price_paise','moq_units','available_units')}
        h=dict(history) if history else {}
        if h:
            h['provenance']=h.get('provenance','source_purchase_summary')
            elapsed=(self.engine.clock.now().date()-date.fromisoformat(h['order_date'])).days
            h['elapsed_days']=elapsed if elapsed>=0 else None
        base=historical_mean(h.get('last_quantity'),h.get('previous_quantity'))
        proposed=min(p['available_units'],max(p['moq_units'],base)) if base is not None else None
        urgency=implied_urgency(h.get('elapsed_days'),h.get('last_quantity'),h.get('average_monthly_quantity'))
        brands=[b.strip() for b in prefs['preferred_brands'].split(',')]
        reasons=['in_stock']
        if h: reasons.append('own_purchase_history')
        if base is not None: reasons.append('historical_mean')
        if urgency is not None: reasons.append('implied_interval')
        if base is not None and base>p['available_units']: reasons.append('stock_limited')
        if base is not None and base<p['moq_units']: reasons.append('moq_floor')
        if p['brand'] in brands: reasons.append('preferred_brand')
        assumptions=['Historical purchase size is a discussion estimate, not current demand or retailer stock.',
                     'Monthly purchase rate remains source-summary evidence, not measured sell-through.',
                     'Current stated need overrides this suggestion.']
        evidence=RecommendationEvidence(sku_id=p['sku_id'],proposed_units=proposed,availability=p['available_units'],
                                        urgency=urgency,own_history=h,reason_codes=reasons,
                                        policy_name='historical_mean' if base is not None else 'catalogue_hint_no_quantity',
                                        clarification_required=True,assumptions=assumptions).model_dump()
        return {**p,**evidence,'own_history':h or None,'base_units':base,'preferred_brands':brands,
                'suggested_total_paise':proposed*p['billing_price_paise'] if proposed is not None else None,
                'typical_order_value_paise':prefs['typical_order_value_paise'],
                'scenarios':{'low':min(h['last_quantity'],h['previous_quantity']),'base':base,
                             'high':max(h['last_quantity'],h['previous_quantity'],h.get('average_monthly_quantity') or 0,base)} if base is not None else None}

    def primary(self,token):
        products,histories,prefs,rejected,cart=self._rows(token)
        candidates=[self._evidence(p,histories[p['sku_id']],prefs) for p in products
                    if p['sku_id'] in histories and p['sku_id'] not in rejected|cart and p['available_units']>=p['moq_units']]
        candidates.sort(key=lambda p:(p['urgency'] is None,-(p['urgency'] or 0),p['brand'] not in p['preferred_brands'],p['sku_id']))
        selected=candidates[:self.pitch_limit]
        for item in selected:
            self._validate(item)
            item['basket_exceeds_typical_value']=sum(p['suggested_total_paise'] or 0 for p in selected)>prefs['typical_order_value_paise']
        return selected

    def cross_sell(self,token):
        products,histories,prefs,rejected,cart=self._rows(token)
        if not cart:
            return None
        hint=prefs['cross_sell_hint']
        ids=HINTS.get(hint,[])
        if hint=='Parachute 200 ml to 500 ml trade-up' and 'P002' not in cart:
            return None
        valid=[self._evidence(p,histories.get(p['sku_id']),prefs) for p in products
               if p['sku_id'] in ids and p['sku_id'] not in cart|rejected and p['available_units']>=p['moq_units']]
        valid.sort(key=lambda p:(not bool(p['own_history']),-(p['urgency'] or 0),p['sku_id']))
        if not valid:
            return None
        item=valid[0]
        item['reason_codes'].append('own_cross_sell_hint')
        item['hint_evidence']=hint
        item['kind']='trade_up' if hint=='Parachute 200 ml to 500 ml trade-up' else 'cross_sell'
        self._validate(item)
        return item

    @staticmethod
    def _validate(item):
        audit=explanation_audit(item)
        if audit['unsupported_reasons'] or audit['unsupported_numeric_fields']:
            raise ValueError('Recommendation explanation failed its evidence check')
