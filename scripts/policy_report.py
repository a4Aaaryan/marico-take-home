"""Reproducible CPU source audit, not a demand forecast or uplift evaluation."""
from datetime import date
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from app.database import connection
from app.statistics import StatisticalPolicy,historical_mean,implied_urgency,scenario_quantity,explanation_audit
from app.settings import load_settings
from scripts.chat import make_controller


def main():
    settings,root=load_settings()
    (root/'runtime').mkdir(exist_ok=True)
    with TemporaryDirectory(prefix='stage6_policy_',dir=root/'runtime') as scratch:
        controller=make_controller(settings,root,Path(scratch)/'policy.sqlite3','rules',scheduled=True)
        policy=StatisticalPolicy(controller.engine)
        started=perf_counter()
        with connection(controller.engine.database) as conn:
            rows=[dict(r) for r in conn.execute('''SELECT h.*,p.brand,p.name,p.pack_size,p.selling_unit,p.billing_price_paise,p.moq_units,
                i.available_units,f.frequency_days,f.preferred_brands,f.typical_order_value_paise
                FROM purchase_history h JOIN retailers r USING(retailer_id) JOIN products p USING(sku_id)
                JOIN inventory i ON i.distributor_id=r.distributor_id AND i.sku_id=h.sku_id
                JOIN preferences f ON f.retailer_id=h.retailer_id''')]
        old_due=sum((settings.simulation_time.date()-date.fromisoformat(r['order_date'])).days/r['frequency_days']>=1 for r in rows)
        new_due=sum(implied_urgency((settings.simulation_time.date()-date.fromisoformat(r['order_date'])).days,r['last_quantity'],r['average_monthly_quantity'])>=1 for r in rows)
        audited=[]; changed={str(ratio):0 for ratio in [.5,1,2]}
        for row in rows:
            if row['available_units']<row['moq_units']: continue
            history={key:row[key] for key in ['sku_id','order_date','last_quantity','previous_quantity','average_monthly_quantity']}
            evidence=policy._evidence(row,history,row)
            audited.append(explanation_audit(evidence))
            for ratio in [.5,1,2]:
                selected=scenario_quantity(**evidence['scenarios'],moq=row['moq_units'],stock=row['available_units'],shortage_cost=ratio)
                changed[str(ratio)]+=selected!=evidence['proposed_units']
        strict=controller.scheduler.queue()
        demos=controller.scheduler.queue(candidate_demo=True,language='English')
        elapsed=perf_counter()-started
        emitted=sum(a['emitted'] for a in audited); supported=sum(a['supported'] for a in audited)
        report={'stage':6,'simulation_time':settings.simulation_time.isoformat(),'source_rows':len(rows),
                'production_policy':'rounded historical mean, MOQ/stock bounded; current stated need wins',
                'baseline_quantity_means':{'last_order':sum(r['last_quantity'] for r in rows)/len(rows),
                    'historical_mean':sum(historical_mean(r['last_quantity'],r['previous_quantity']) for r in rows)/len(rows)},
                'due_counts':{'old_sku_days_over_retailer_cadence':old_due,
                    'retailers_latest_order_over_cadence':sum(r['due_by_cadence'] for r in strict),
                    'sku_implied_interval_proxy':new_due},
                'explanation_audit':{'audited_in_stock_rows':len(audited),'emitted_reasons':emitted,'supported_reasons':supported,
                    'fidelity':supported/emitted if emitted else None,
                    'unsupported_numeric_fields':sum(len(a['unsupported_numeric_fields']) for a in audited)},
                'queue':{'verified_language_eligible':sum(r['eligible'] for r in strict),
                    'manual_candidate_eligible':sum(r['eligible'] for r in demos),'manual_candidates':demos,
                    'automatic_outreach':False},
                'offline_sensitivity':{'deployed':False,'weights':[.25,.5,.25],
                    'shortage_over_excess_cost_ratios':[.5,1,2],'changed_quantity_counts':changed,
                    'interpretation':'Assumed three-point scenarios only. No observed needs, measured costs or validated performance gain.'},
                'timing_seconds_excluding_import':round(elapsed,4),'compute':'CPU SQL and arithmetic only; no model inference',
                'peer_records_sent_to_model':0,'paid_api_requests':0,'voice_validated':False,
                'limitations':['Purchase summaries are not sequential baskets, retailer inventory or observed demand.',
                    'Captured orders are reservations, not delivery or sales.',
                    'No peer fallback, learned forecasts or deployed asymmetric-cost policy.',
                    'Contact limits are configurable prototype assumptions, not asserted Marico policy.']}
        assert len(rows)==1000 and old_due==739 and new_due==509
        assert report['due_counts']['retailers_latest_order_over_cadence']==21
        assert supported==emitted and report['explanation_audit']['unsupported_numeric_fields']==0
        path=root/'results'/'stage6_policy_report.json'; path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
        print(json.dumps(report,indent=2))


if __name__=='__main__':
    main()
