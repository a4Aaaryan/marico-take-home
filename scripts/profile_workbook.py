import argparse
import json
from pathlib import Path

from app.workbook import profile_workbook


def main():
    parser = argparse.ArgumentParser(description="Validate and profile the synthetic source workbook without modifying it.")
    parser.add_argument("--workbook", type=Path, default=Path("Marico_Synthetic_Data.xlsx"))
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    _, report = profile_workbook(args.workbook)
    text = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8")
    print(text, end="")


if __name__ == "__main__":
    main()
