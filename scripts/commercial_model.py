"""Illustrative economics and scale arithmetic, not measured supplier pricing."""
from dataclasses import dataclass,asdict
import json
from app.settings import load_settings


@dataclass(frozen=True)
class Assumptions:
    attempts: int = 100
    answer_rate: float = .60
    conversion_among_answered: float = .30
    connected_minutes: float = 3
    unanswered_minutes: float = .25
    carrier_per_minute: float = .60
    stt_per_connected_minute: float = .08
    llm_per_connected_minute: float = .12
    tts_per_connected_minute: float = .20
    infra_per_connected_minute: float = .10
    escalation_rate: float = .05
    escalation_cost: float = 10
    human_admin_minutes_per_attempt: float = 1
    human_cost_per_minute: float = 2.50


def economics(a=Assumptions()):
    import math
    values=asdict(a)
    if any(not math.isfinite(v) or v<0 for v in values.values()): raise ValueError('Use finite non-negative assumptions')
    if type(a.attempts) is not int or a.attempts<1: raise ValueError('Attempts must be a positive integer')
    if any(values[k]>1 for k in ['answer_rate','conversion_among_answered','escalation_rate']): raise ValueError('Rates must be between zero and one')
    answered=a.attempts*a.answer_rate; speech=answered*a.connected_minutes
    occupied=speech+(a.attempts-answered)*a.unanswered_minutes
    orders=answered*a.conversion_among_answered
    ai={'carrier':occupied*a.carrier_per_minute,'stt':speech*a.stt_per_connected_minute,
        'llm':speech*a.llm_per_connected_minute,'tts':speech*a.tts_per_connected_minute,
        'infrastructure':speech*a.infra_per_connected_minute,'human_escalation':answered*a.escalation_rate*a.escalation_cost}
    human={'carrier':ai['carrier'],'labour':(occupied+a.attempts*a.human_admin_minutes_per_attempt)*a.human_cost_per_minute}
    def totals(costs):
        total=sum(costs.values())
        return {'costs_inr':{k:round(v,2) for k,v in costs.items()},'total_inr':round(total,2),
                'cost_per_confirmed_order_inr':round(total/orders,2) if orders else None}
    return {'assumptions':values,'answered':answered,'confirmed_orders':orders,'connected_minutes':speech,
            'carrier_minutes':occupied,'ai':totals(ai),'human':totals(human),'measured_business_result':False}


def capacity(attempts=500000,hours=8,occupancy_seconds=180,peak_share=.40,peak_hours=2):
    import math
    if any(not math.isfinite(v) for v in [attempts,hours,occupancy_seconds,peak_share,peak_hours]): raise ValueError('Use finite assumptions')
    if attempts<=0 or hours<=0 or occupancy_seconds<0 or not 0<=peak_share<=1 or not 0<peak_hours<=hours: raise ValueError('Invalid capacity assumptions')
    average=attempts/(hours*3600); peak=attempts*peak_share/(peak_hours*3600)
    return {'attempts':attempts,'hours':hours,'occupancy_seconds_per_attempt':occupancy_seconds,
            'peak_share':peak_share,'peak_hours':peak_hours,'average_starts_per_second':average,
            'average_concurrency':average*occupancy_seconds,'peak_starts_per_second':peak,
            'peak_concurrency':peak*occupancy_seconds,'prototype_capacity_claim':False}


def main():
    _,root=load_settings()
    report={'stage':9,'evidence_type':'hypothetical formula, not provider quotes or actual Marico outcomes',
            'base_case':economics(),'sensitivity':[economics(Assumptions(conversion_among_answered=r)) for r in [.15,.30,.45]],
            'capacity':capacity(),'exclusions':['electricity/hardware/development cost','shared fixed overhead',
            'retry/inbound load and headroom in capacity example','measured sell-through, uptake or real conversion'],
            'actual_prototype_paid_api_requests':0}
    (root/'results'/'stage9_commercial_model.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'ai_inr_per_order':report['base_case']['ai']['cost_per_confirmed_order_inr'],
                      'human_inr_per_order':report['base_case']['human']['cost_per_confirmed_order_inr'],
                      'illustrative_peak_concurrency':report['capacity']['peak_concurrency']}))


if __name__=='__main__': main()
