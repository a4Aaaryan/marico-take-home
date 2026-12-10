"""Serve the local browser call desk with one process and a bounded audio frame."""
import argparse
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory

from app.settings import load_settings
from app.web import create_app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port',type=int,default=8000)
    parser.add_argument('--presentation',action='store_true',help='Enable voice, full duplex and latency options; keep a separate persistent presentation database')
    parser.add_argument('--temporary',action='store_true',help='Fresh disposable database; leave configured runtime stock and orders untouched')
    parser.add_argument('--database',help='Reuse an existing database without resetting its state; cannot be combined with --temporary')
    parser.add_argument('--model',help='AIRouter model alias: gemini, luna or oss')
    parser.add_argument('--duplex',action='store_true',help='Enable experimental hands-free mode; STT charges start only when selected and a call starts')
    parser.add_argument('--tts',action='store_true',help='Explicitly enable assistant speech for this instance; incurs TTS credits')
    parser.add_argument('--latency-optimized',action='store_true',help='Opt into the four independently reversible latency optimizations')
    for feature in ('compact','tools','batch','ack'):
        parser.add_argument('--latency-'+feature,action='store_true',help='Enable only this latency optimization')
    args = parser.parse_args()
    if args.database and args.temporary: parser.error('Choose an existing database OR a disposable database')
    import uvicorn
    settings,root = load_settings()
    if args.duplex or args.presentation: settings.duplex.enabled=True
    if args.tts or args.presentation: settings.tts_enabled=True
    for flag,field in [('compact','compact_context'),('tools','tool_subsets'),('batch','cart_batch'),('ack','cart_ack')]:
        if args.presentation or args.latency_optimized or getattr(args,'latency_'+flag): setattr(settings.latency,field,True)
    if args.model:
        from app.airouter import model_id
        try:
            settings.airouter.model = model_id(args.model)
        except ValueError as exc:
            parser.error(str(exc))
        settings.llm_provider = 'airouter'
    if settings.llm_provider == 'airouter':
        import os
        key = os.environ.get('AIROUTER_API_KEY', '')
        if not key or key.startswith('replace-with-'):
            parser.error('Save AIROUTER_API_KEY in the ignored .env file before starting the paid demo')
    if args.presentation and (settings.stt_provider=='sarvam' or settings.tts_provider=='sarvam'):
        import os
        key=os.environ.get('SARVAM_API_KEY','')
        if not key or key.startswith('replace-with-'):
            parser.error('Save SARVAM_API_KEY in the ignored .env file before starting voice presentation mode')
    (root/'runtime').mkdir(exist_ok=True)
    scratch = TemporaryDirectory(prefix='browser_demo_',dir=root/'runtime') if args.temporary else nullcontext(None)
    with scratch as folder:
        database=Path(args.database).resolve() if args.database else Path(folder)/'browser.sqlite3' if folder else None
        if args.presentation and database is None: database=root/'runtime/presentation.sqlite3'
        if args.database and not database.is_file(): parser.error('--database must name an existing database')
        app = create_app(settings=settings,root=root,database=database,disposable=bool(folder))
        uvicorn.run(app,host='127.0.0.1',port=args.port,workers=1,
                    ws_max_size=1000000,timeout_graceful_shutdown=120)


if __name__ == '__main__':
    main()
