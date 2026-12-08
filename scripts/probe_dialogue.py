"""Real local-model conversational regression; no STT/TTS or API spending.

Run after starting llama.cpp. This is separate from deterministic CI tests.
"""
import argparse
from datetime import datetime
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from app.clock import SimulationClock
from app.contracts import SummaryPlayback
from app.conversation import ConversationController
from app.database import import_workbook
from app.interpreters import LocalLLMInterpreter
from app.orders import OrderEngine
from app.workbook import json_text


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',default='results/stage9_dialogue_model_probe.json')
    parser.add_argument('--journey-only',action='store_true')
    args=parser.parse_args()
    provider=LocalLLMInterpreter('http://127.0.0.1:8081/v1/chat/completions','qwen3-4b')
    results=[]
    cases=[
        ('IDENTITY','Yes, I am from Balaji Provision.','identity_yes',None),
        ('IDENTITY',"You have reached the owner, speaking.",'identity_yes',None),
        ('IDENTITY','Hello, yes, I am from biology provision.',('identity_yes','clarify'),None),
        ('IDENTITY','Who is calling and what is this regarding?',None,None),
        ('IDENTITY','No, you have reached the wrong shop.','identity_no',None),
        ('IDENTITY','Is this about Balaji Provisions?',None,None),
        ('IDENTITY','Yes.','identity_yes',None),
        ('PERMISSION','Yes.','permission',None),
        ('PERMISSION','You can continue in this call only.','permission',None),
        ('PERMISSION','Continue.','permission',None),
        ('PERMISSION',"I am listening, tell me.",'permission',None),
        ('PERMISSION',"Sure, I've got a little time right now.",'permission',None),
        ('PERMISSION','No callback needed, we can speak now.','permission',None),
        ('PERMISSION','Not now, please ring me tomorrow morning.','callback',None),
        ('PERMISSION',"I'd rather not discuss an order today.",'decline',None),
        ('PERMISSION','Haan boliye, abhi baat kar sakte hain.','permission',None),
        ('PERMISSION','हाँ बोलिए, अभी बात कर सकते हैं।','permission',None),
        ('PERMISSION','Send fifteen bottles of Parachute 500 ml.','set_quantity',None),
        ('AWAITING_CONFIRMATION','Everything sounds right, please place that order.','confirm','affirmative'),
        ('AWAITING_CONFIRMATION','Go ahead with the exact order you just read.','confirm','affirmative'),
        ('AWAITING_CONFIRMATION','Yes, but only if it arrives tomorrow.',None,'conditional'),
        ('AWAITING_CONFIRMATION','Do not place it yet.',None,'negative'),
        ('AWAITING_CONFIRMATION','Actually make the Parachute 500 ml twelve bottles.','set_quantity',None),
        ('DISCOVERY','What can you help me with?',None,None),
        ('DISCOVERY','How much would Parachute 500 ml cost me?','catalogue',None),
        ('DISCOVERY','Please keep your answers concise from now on.','preference',None),
        ('DISCOVERY','Please take my shop off your calling list.','do_not_call',None),
        ('DISCOVERY','Could I speak to an actual person?','escalate',None),
        ('IDENTITY',"That's me, I look after this store.",'identity_yes',None),
        ('IDENTITY','You are speaking to the manager of Balaji Provisions.','identity_yes',None),
        ('IDENTITY','Yes, from Balaajee Provisions, speaking.','identity_yes',None),
        ('PERMISSION',"I'm all ears.",'permission',None),
        ('PERMISSION','Talk to me now, rather than calling again.','permission',None),
        ('PERMISSION','Haan ji, shuru kijiye.','permission',None),
        ('AWAITING_CONFIRMATION','Please proceed with what you just described.','confirm','affirmative'),
        ('AWAITING_CONFIRMATION','Yes, only with a lower price.',None,'conditional'),
        ('AWAITING_CONFIRMATION',"Hold on, I haven't agreed to buy yet.",None,'negative'),
        ('DISCOVERY','How many bottles do I still have in my shop?','retailer_stock',None),
        ('DISCOVERY','What did I buy on my previous visit?','history',None),
        ('DISCOVERY','Could you give me a suggestion based on my last purchases?','recommend',None),
    ]
    if not args.journey_only:
        for state,text,expected,assent in cases:
            context={'state':state,'retailer_name':'Balaji Provisions','language':'English','mode':'outbound',
                     'last_question':{'IDENTITY':'Am I speaking with Balaji Provisions?',
                         'PERMISSION':'May we continue, or would you prefer a callback?',
                         'AWAITING_CONFIRMATION':'Do you confirm this order?',
                         'DISCOVERY':'What products do you need today?'}[state]}
            start=perf_counter()
            try:
                decision=provider.decide(text,context)
                kinds=[a.action for a in decision.actions]
                passed=(bool(set(expected if isinstance(expected,tuple) else [expected]) & set(kinds)) if expected else not kinds or (state=='AWAITING_CONFIRMATION' and decision.assent!='affirmative'))
                if assent: passed=passed and decision.assent==assent
                result={'kind':'interpretation','state':state,'text':text,'expected':expected,
                        'decision':decision.model_dump(),'passed':passed}
            except Exception as exc:
                result={'kind':'interpretation','text':text,'passed':False,'error':type(exc).__name__+': '+str(exc)}
            result['seconds']=round(perf_counter()-start,3); results.append(result)
            print(json_text(result),flush=True)
    with TemporaryDirectory(prefix='marico_dialogue_') as temp:
        path=Path(temp)/'probe.sqlite3'; import_workbook('Marico_Synthetic_Data.xlsx',path)
        engine=OrderEngine(path,SimulationClock(datetime.fromisoformat('2026-11-20T17:00:00+05:30')))
        controller=ConversationController(engine,provider,memory_enabled=True,inbound_enabled=True)
        opened=controller.start_call('TEST-0063'); token=opened['token']
        turns=[
            ('Yes, I am speaking from Mahalaxmi Market.',{'ASK_PERMISSION'}),
            ('You can continue in this call only.',{'DISCOVERY'}),
            ('What can you help me with?',{'CONVERSATION'}),
            ('How much does Parachute 500 ml cost?',{'CATALOGUE_FACTS'}),
            ('I need fifteen bottles of Parachute 500 ml.',{'CART_UPDATED'}),
            ('Could you read everything back?',{'SUMMARY_PLAYING'}),
            ('Actually make the Parachute 500 ml twelve bottles.',{'CORRECTED_SUMMARY'}),
            ('Everything sounds right, please place that order.',{'ORDER_CAPTURED'}),
        ]
        for index,(text,expected) in enumerate(turns):
            start=perf_counter()
            response=controller.turn(token,text,input_id=f'journey-{index}')
            passed=response['code'] in expected
            if response['code'] in {'SUMMARY_PLAYING','CORRECTED_SUMMARY'}:
                controller.playback_finished(token,SummaryPlayback.model_validate(response['summary']))
            if response['code']=='ORDER_CAPTURED':
                receipt=response['outcome']['receipt']
                passed=passed and len(receipt['lines'])==1 and receipt['lines'][0]['quantity']==12
            result={'kind':'journey','text':text,'expected':sorted(expected),'code':response['code'],
                    'reply':response['reply'],'dialogue':response.get('dialogue'),'passed':passed,'seconds':round(perf_counter()-start,3)}
            results.append(result); print(json_text(result),flush=True)
        token=controller.start_call('TEST-0042')['token']
        for index,(text,expected) in enumerate([
            ('Hello, yes, I am from biology provision.',{'VERIFY_IDENTITY'}),
            ("That's the shop I represent, yes.",{'ASK_PERMISSION'}),
            ('We can talk now, no need for another call.',{'DISCOVERY'}),
            ('What did I buy previously?',{'OWN_HISTORY'}),
        ]):
            start=perf_counter(); response=controller.turn(token,text,input_id=f'name-bridge-{index}')
            result={'kind':'name_clarification','text':text,'code':response['code'],'reply':response['reply'],
                    'expected':sorted(expected),'passed':response['code'] in expected,'seconds':round(perf_counter()-start,3)}
            results.append(result); print(json_text(result),flush=True)
        token=controller.start_inbound(controller.inbound.issue('DEMO-0063')['account_token'])['token']
        for index,(text,expected) in enumerate([
            ('Yes, this is Mahalaxmi Mart speaking.',{'ASK_PERMISSION'}),
            ('I am listening, please go on.',{'DISCOVERY'}),
            ('How much is Parachute 500 ml?',{'INBOUND_CATALOGUE'}),
            ('How many bottles of Parachute 500 ml do I still have in my shop?',{'RETAILER_STOCK_UNKNOWN'}),
            ('Could you send me five of those?',{'INBOUND_READ_ONLY'}),
        ]):
            start=perf_counter(); response=controller.turn(token,text,input_id=f'inbound-{index}')
            result={'kind':'inbound','text':text,'code':response['code'],'reply':response['reply'],
                    'expected':sorted(expected),'passed':response['code'] in expected,'seconds':round(perf_counter()-start,3)}
            results.append(result); print(json_text(result),flush=True)
        token=controller.start_call('TEST-0059')['token']
        for index,(text,expected) in enumerate([
            ('Yes, this is the shop owner speaking.',{'ASK_PERMISSION'}),
            ('Please, carry on.',{'DISCOVERY'}),
            ('Please keep your answers concise from now on.',{'PREFERENCE_PROPOSED'}),
            ("Yes, remember that for our future conversations.",{'PREFERENCE_CONFIRMED'}),
            ('Call me tomorrow at 11:30 AM.',{'CALLBACK_PROPOSED'}),
            ('That time works perfectly for me.',{'CALLBACK_CONFIRMED'}),
        ]):
            start=perf_counter(); response=controller.turn(token,text,input_id=f'memory-callback-{index}')
            result={'kind':'memory_callback','text':text,'code':response['code'],'reply':response['reply'],
                    'dialogue':response.get('dialogue'),
                    'expected':sorted(expected),'passed':response['code'] in expected,'seconds':round(perf_counter()-start,3)}
            results.append(result); print(json_text(result),flush=True)
    report={'runtime':'real local Qwen3-4B; no speech recognition or microphone acceptance',
            'passed':all(r['passed'] for r in results),'checks':len(results),'failures':sum(not r['passed'] for r in results),
            'results':results}
    destination=Path(args.output); destination.parent.mkdir(parents=True,exist_ok=True)
    destination.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json_text({k:v for k,v in report.items() if k!='results'}),flush=True)
    if not report['passed']: raise SystemExit(1)


if __name__=='__main__': main()
