import argparse
import json
import sys

from .check import check
from .io import read_request


def main():
    parser = argparse.ArgumentParser(prog="pa")
    parser.add_argument("command", choices=["check"])
    parser.add_argument("--input", required=True)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    request = read_request(args.input)
    report = check(request)
    report.update(version=1, domain=request["domain"], route={"tool": "snapshot", "model": None})
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))
    return 0
