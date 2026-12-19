import argparse
import json
import sys

from .check import check
from .io import Invalid, read_request


def main():
    parser = argparse.ArgumentParser(prog="pa")
    parser.add_argument("command", choices=["check"])
    parser.add_argument("--input", required=True)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    try:
        request = read_request(args.input)
        report = check(request)
        report.update(version=1, domain=request["domain"], route={"tool": "snapshot", "model": None})
    except Invalid as exc:
        report = {"version": 1, "status": "rejected", "error": str(exc)}
        print(exc, file=sys.stderr)
    print(json.dumps(report, ensure_ascii=False))
    return {"complete": 0, "partial": 2, "rejected": 3}[report["status"]]
