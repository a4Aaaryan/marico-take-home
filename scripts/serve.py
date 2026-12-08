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
    parser.add_argument('--temporary',action='store_true',help='Fresh disposable database; leave configured runtime stock and orders untouched')
    args = parser.parse_args()
    import uvicorn
    settings,root = load_settings()
    (root/'runtime').mkdir(exist_ok=True)
    scratch = TemporaryDirectory(prefix='browser_demo_',dir=root/'runtime') if args.temporary else nullcontext(None)
    with scratch as folder:
        app = create_app(settings=settings,root=root,database=Path(folder)/'browser.sqlite3' if folder else None,disposable=bool(folder))
        uvicorn.run(app,host='127.0.0.1',port=args.port,workers=1,
                    ws_max_size=1000000,timeout_graceful_shutdown=120)


if __name__ == '__main__':
    main()
