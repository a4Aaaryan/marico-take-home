import argparse
import json
from pathlib import Path

from app.order_schema import migrate_orders
from app.settings import load_settings


def main():
    parser=argparse.ArgumentParser(description="Add Stage 2 order tables without resetting Stage 1 data")
    parser.add_argument('--config',type=Path,default=Path('config.json'))
    parser.add_argument('--database',type=Path)
    args=parser.parse_args()
    settings,root=load_settings(args.config)
    database=args.database or root/settings.database
    print(json.dumps({'runtime_schema_version':'2','migration_status':migrate_orders(database)}))


if __name__=='__main__':
    main()
