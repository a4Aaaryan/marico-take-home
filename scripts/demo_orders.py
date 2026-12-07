"""Typed business-core demonstration. Playback completion is simulated, not audio."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from app.clock import SimulationClock
from app.contracts import CartEdit,ConfirmationEvidence
from app.database import connection,import_workbook
from app.orders import OrderEngine
from app.settings import load_settings


def run_demo(workbook: Path, clock: SimulationClock, scratch: Path) -> dict:
    scratch.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(prefix='stage2_demo_',dir=scratch) as folder:
        database=Path(folder)/'demo.sqlite3'
        import_workbook(workbook,database)
        engine=OrderEngine(database,clock)
        opened=engine.open_session('TEST-0063')
        token=opened['token']
        engine.verify_identity(token,matches=True)
        engine.grant_permission(token,agrees=True)
        original=engine.edit_cart(token,CartEdit(sku_id='P001',quantity=10))
        corrected=engine.edit_cart(token,CartEdit(sku_id='P001',quantity=15))
        summary=engine.prepare_summary(token)
        finished=engine.playback_finished(token,summary.playback)
        assent=ConfirmationEvidence(playback=summary.playback,transcript='yes',input_id='demo-confirmation')
        receipt=engine.confirm(token,assent)
        retry=engine.confirm(token,assent)
        with connection(database) as conn:
            stock=conn.execute("SELECT source_units,available_units FROM inventory WHERE distributor_id='D007' AND sku_id='P001'").fetchone()
            count=conn.execute('SELECT COUNT(*) FROM orders').fetchone()[0]
        return {
            'modality':'typed_core_simulation','voice_validated':False,
            'playback_source':'simulated natural-end acknowledgement; no actual audio',
            'simulation_time':clock.now().isoformat(),
            'initial_quantity':original.lines[0].quantity,
            'corrected_quantity':corrected.lines[0].quantity,
            'summary':summary.model_dump(),'playback_acknowledged':finished,
            'receipt':receipt,'retry_returned_same_receipt':receipt==retry,
            'persisted_order_count':count,
            'source_stock_units':stock['source_units'],
            'remaining_available_units':stock['available_units'],
            'database_scope':'isolated temporary fixture; default runtime database unchanged',
        }


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',type=Path,default=Path('config.json'))
    parser.add_argument('--output',type=Path)
    args=parser.parse_args()
    settings,root=load_settings(args.config)
    report=run_demo(root/settings.workbook,SimulationClock(settings.simulation_time),root/'runtime')
    text=json.dumps(report,ensure_ascii=False,indent=2)+'\n'
    if args.output:
        args.output.parent.mkdir(parents=True,exist_ok=True)
        args.output.write_text(text,encoding='utf-8',newline='\n')
    print(text,end='')


if __name__=='__main__':
    main()
