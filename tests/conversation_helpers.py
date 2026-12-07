from datetime import datetime

from app.clock import SimulationClock
from app.contracts import SummaryPlayback
from app.conversation import ConversationController
from app.database import connection,import_workbook
from app.orders import OrderEngine


def make_controller(workbook,path,interpreter=None):
    import_workbook(workbook,path)
    engine=OrderEngine(path,SimulationClock(datetime.fromisoformat('2026-11-20T17:00:00+05:30')))
    return ConversationController(engine,interpreter)


def verified_call(controller,contact='TEST-0063',language='English'):
    opened=controller.start_call(contact,language=language)
    token=opened['token']
    assert controller.turn(token,'yes')['code']=='ASK_PERMISSION'
    assert controller.turn(token,'yes')['code']=='DISCOVERY'
    return token


def complete_order(controller,token):
    summary=controller.turn(token,'read the order back')
    assert summary['code']=='SUMMARY_PLAYING'
    assert controller.playback_finished(token,SummaryPlayback.model_validate(summary['summary']))
    reply=controller.turn(token,'yes')
    assert reply['code']=='ORDER_CAPTURED'
    return reply['outcome']['receipt']


def scalar(controller,sql,args=()):
    with connection(controller.engine.database) as conn:
        return conn.execute(sql,args).fetchone()[0]
