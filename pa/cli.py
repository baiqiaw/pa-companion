import argparse
import json
import sys

from . import check, history, reconcile
from .io import Invalid, read_request


COMMANDS = {
    "check": (check.check, check.summary),
    "history": (history.history, history.summary),
    "reconcile": (reconcile.reconcile, reconcile.summary),
}


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Invalid("命令参数无效，请运行 pa --help 查看用法")


def main():
    parser = Parser(prog="pa", allow_abbrev=False)
    parser.add_argument("command", choices=COMMANDS)
    parser.add_argument("--input", required=True)
    parser.add_argument("--json", action="store_true")
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    try:
        args = parser.parse_args()
        request = read_request(args.input)
        run, summary = COMMANDS[args.command]
        report = run(request)
        report.update(version=1, domain=request["domain"])
        report["route"] = {"tool": "snapshot", "model": None, "reason": "仅离线核验明确事实"}
    except Invalid as exc:
        report = {"version": 1, "status": "rejected", "error": str(exc)}
        print(exc, file=sys.stderr)
    if "--json" in sys.argv[1:]:
        print(json.dumps(report, ensure_ascii=False))
    elif report["status"] != "rejected":
        text = summary(report)
        if text:
            print(text)
    return {"complete": 0, "partial": 2, "rejected": 3}[report["status"]]
