"""Interactive Stage 3 text diagnostic; /played simulates audio completion."""
import argparse
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from app.clock import SimulationClock
from app.conversation import ConversationController
from app.database import import_workbook
from app.interpreters import LocalLLMInterpreter
from app.orders import OrderEngine
from app.settings import load_settings


def make_controller(settings,root,database,interpreter_name,*,scheduled=False):
    import_workbook(root/settings.workbook,database)
    interpreter=LocalLLMInterpreter(settings.llm_url,settings.llm_model) if interpreter_name=='local' else None
    if interpreter_name=='gemini':
        from app.gemini import GeminiAgent
        fallback=LocalLLMInterpreter(settings.llm_url,settings.llm_model) if settings.gemini.local_fallback else None
        interpreter=GeminiAgent(settings.gemini,fallback=fallback)
    elif interpreter_name=='groq':
        from app.groq import GroqAgent
        fallback=LocalLLMInterpreter(settings.llm_url,settings.llm_model) if settings.groq.local_fallback else None
        interpreter=GroqAgent(settings.groq,fallback=fallback)
    elif interpreter_name=='airouter':
        from app.airouter import AIRouterAgent
        fallback=LocalLLMInterpreter(settings.llm_url,settings.llm_model) if settings.airouter.local_fallback else None
        interpreter=AIRouterAgent(settings.airouter,fallback=fallback)
    return ConversationController(OrderEngine(database,SimulationClock(settings.simulation_time)),interpreter,
                                  settings=settings,contact_policy=settings.contact_policy if scheduled else None,
                                  verified_languages=settings.verified_languages,candidate_demo=scheduled,
                                  memory_enabled=settings.features.memory,memory_policy=settings.memory_policy,
                                  inbound_enabled=settings.features.inbound,inbound_policy=settings.inbound_policy)


def run_demo(settings,root):
    scratch=root/'runtime'
    scratch.mkdir(exist_ok=True)
    with TemporaryDirectory(prefix='stage3_demo_',dir=scratch) as folder:
        controller=make_controller(settings,root,Path(folder)/'demo.sqlite3','rules')
        opened=controller.start_call('TEST-0063',language='Hindi')
        token=opened.pop('token')
        turns=[{'input':'start simulated contact TEST-0063','output':opened}]
        for text in ['yes','yes','Parachute 500 ml के 10 पीस भेज दो','Please continue in English','read the order back','Yes, change P001 to 15 pieces']:
            turns.append({'input':text,'output':controller.turn(token,text)})
        summary=controller._summary(token)
        played=controller.playback_finished(token,summary.playback)
        turns.append({'input':'simulated playback_finished','accepted':played})
        completed=controller.turn(token,'yes',input_id='demo-final-confirmation')
        turns.append({'input':'yes','output':completed})
        return {
            'stage':3,'modality':'text','interpreter':'diagnostic_rules',
            'live_llm_tested':False,'voice_validated':False,
            'playback':'explicitly simulated natural-end event; no audio',
            'simulation_time':settings.simulation_time.isoformat(),
            'turns':turns,'receipt':completed.get('outcome'),
            'runtime_database_unchanged':True,
        }


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',type=Path,default=Path('config.json'))
    parser.add_argument('--database',type=Path)
    parser.add_argument('--contact',default='TEST-0063')
    from app.languages import LANGUAGES
    parser.add_argument('--language',choices=[name for name,spec in LANGUAGES.items() if spec['implemented']],default=None,
                        help='Explicit test override; otherwise use the retailer preference in the cloud runtime')
    parser.add_argument('--interpreter',choices=['rules','local','gemini','groq','airouter'],default='rules')
    parser.add_argument('--model',help='AIRouter model alias: gemini, luna or oss')
    parser.add_argument('--demo',action='store_true')
    parser.add_argument('--output',type=Path)
    args=parser.parse_args()
    if hasattr(sys.stdout,'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    settings,root=load_settings(args.config)
    if args.model:
        if args.interpreter != 'airouter':
            parser.error('--model requires --interpreter airouter')
        from app.airouter import model_id
        try:
            settings.airouter.model = model_id(args.model)
        except ValueError as exc:
            parser.error(str(exc))
    if args.demo:
        if args.interpreter!='rules':
            parser.error('--demo is the reproducible rules diagnostic; use interactive mode to test a local model')
        report=run_demo(settings,root)
        text=json.dumps(report,ensure_ascii=False,indent=2)+'\n'
        if args.output:
            args.output.parent.mkdir(parents=True,exist_ok=True)
            args.output.write_text(text,encoding='utf-8',newline='\n')
        print(text,end='')
        return
    controller=make_controller(settings,root,args.database or root/settings.database,args.interpreter)
    opened=controller.start_call(args.contact,language=args.language)
    token=opened['token']
    print(f"TEXT DIAGNOSTIC — interpreter: {controller.interpreter.name}; no microphone or audio.")
    print('Simulation clock:',settings.simulation_time.isoformat())
    print('Commands: /played (SIMULATED summary completion), /stop, /state, /quit')
    print('Assistant:',opened['reply'])
    while True:
        try:
            text=input('Retailer> ')
        except (EOFError,KeyboardInterrupt):
            print('\nDiagnostic ended.')
            return
        if text=='/quit':
            return
        if text=='/state':
            print(json.dumps(controller.engine.session_state(token),indent=2))
            continue
        if text=='/played':
            summary=controller._summary(token)
            print('SIMULATED playback completed:',bool(summary and controller.playback_finished(token,summary.playback)))
            continue
        if text=='/stop':
            reply=controller.stop_playback(token)
        else:
            reply=controller.turn(token,text)
        print(f"Assistant [{reply['code']}]:",reply['reply'])
        if reply['cart']:
            print('Draft:',[(line['sku_id'],line['quantity']) for line in reply['cart']['lines']])
        if reply['outcome']:
            print('Outcome:',json.dumps(reply['outcome'],ensure_ascii=False))


if __name__=='__main__':
    main()
