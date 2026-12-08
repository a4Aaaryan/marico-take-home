"""Create a verified source/evidence ZIP; does not submit or publish anything."""
import argparse
import json
from app.settings import load_settings
from scripts.release_support import build_bundle


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',default='runtime/submission/marico_source.zip')
    args=parser.parse_args()
    _,root=load_settings()
    report=build_bundle(root,root/args.output)
    (root/'results/stage9_package.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report,indent=2))


if __name__=='__main__': main()
