import argparse
import json
from pathlib import Path

from app.database import import_workbook
from app.settings import load_settings


def main():
    parser = argparse.ArgumentParser(description="Import validated workbook into an empty DB; repeat runs preserve runtime state.")
    parser.add_argument("--config", type=Path, default=Path("config.json"))
    parser.add_argument("--workbook", type=Path)
    parser.add_argument("--database", type=Path)
    args = parser.parse_args()
    settings, root = load_settings(args.config)
    report = import_workbook(args.workbook or root/settings.workbook, args.database or root/settings.database)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
