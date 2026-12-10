"""Three independent typed calls over one disposable, persisted SQLite database."""
from datetime import timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from app.database import connection
from app.settings import load_settings
from scripts.chat import make_controller


def verified(controller,callback_id=None):
    opened=controller.start_call('TEST-0063',language='English',callback_id=callback_id)
    token=opened['token']
    assert opened['memories']==[]
    assert controller.turn(token,'yes')['memories']==[]
    discovery=controller.turn(token,'yes')
    return token,discovery


def main():
    settings,root=load_settings()
    (root/'runtime').mkdir(exist_ok=True)
    report={'stage':7,'modality':'typed text; no speech/model inference','paid_api_requests':0,
            'voice_validated':False,'feature':'confirmed response_style enum only','calls':[]}
    with TemporaryDirectory(prefix='stage7_memory_',dir=root/'runtime') as scratch:
        database=Path(scratch)/'memory.sqlite3'
        controller=make_controller(settings,root,database,'rules',scheduled=True)
        token,first=verified(controller)
        proposal=controller.turn(token,'Keep replies short',input_id='call1-style')
        assert proposal['preference_proposal'] and not proposal['memories']
        saved=controller.turn(token,'yes',input_id='call1-style-confirm')
        first_fact=saved['memories'][0]
        report['calls'].append({'session_id':first['session_id'],'confirmed_memory':first_fact})
        controller.turn(token,'Call me in 20 minutes')
        appointment=controller.turn(token,'yes')['outcome']
        controller.end_call(token)
        second_settings=settings.model_copy(update={'simulation_time':settings.simulation_time+timedelta(minutes=20)})
        controller=make_controller(second_settings,root,database,'rules',scheduled=True)
        token,second=verified(controller,appointment['callback_id'])
        assert second['memories'][0]==first_fact and 'remember you prefer brief' in second['reply']
        controller.turn(token,'Use normal replies',input_id='call2-style')
        changed=controller.turn(token,'yes',input_id='call2-style-confirm')
        report['calls'].append({'session_id':second['session_id'],'recalled_reply':second['reply'],'confirmed_memory':changed['memories'][0]})
        controller.turn(token,'Call me in 20 minutes')
        appointment=controller.turn(token,'yes')['outcome']; controller.end_call(token)
        third_settings=settings.model_copy(update={'simulation_time':settings.simulation_time+timedelta(minutes=40)})
        controller=make_controller(third_settings,root,database,'rules',scheduled=True)
        token,third=verified(controller,appointment['callback_id'])
        assert third['memories'][0]['value']=='normal' and 'remember you prefer normal-length' in third['reply']
        assert len({first['session_id'],second['session_id'],third['session_id']})==3
        assert controller.memory.context(token)=={'response_style':'normal'}
        report['calls'].append({'session_id':third['session_id'],'recalled_reply':third['reply']})
        with connection(database) as conn:
            report.update({'confirmed_versions':conn.execute('SELECT COUNT(*) FROM retailer_memory').fetchone()[0],
                           'active_memories':conn.execute("SELECT COUNT(*) FROM retailer_memory WHERE status='active'").fetchone()[0],
                           'captured_orders':conn.execute('SELECT COUNT(*) FROM orders').fetchone()[0],
                           'callback_attempts':conn.execute("SELECT COUNT(*) FROM outbound_attempts WHERE kind='callback'").fetchone()[0]})
        controller.end_call(token)
        report.update({'passed':report['confirmed_versions']==2 and report['active_memories']==1 and report['captured_orders']==0 and report['callback_attempts']==2,
                       'application_controllers_recreated_between_calls':True,'database_reset_between_calls':False,
                       'clock':'simulation time advanced to explicitly consented callbacks; no contact limits bypassed',
                       'model_memory_context':{'response_style':'normal'},'raw_conversation_memory':False})
    path=root/'results'/'stage7_memory_demo.json'; path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report,indent=2))
    if not report['passed']: raise SystemExit(1)


if __name__=='__main__':
    main()
