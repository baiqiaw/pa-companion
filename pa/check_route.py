"""Host-side selection for one local check. Permissions come from the host."""

import argparse
import json
import sys

from .check import check
from .io import Invalid, read_request
from .mcp import Once, call_tool


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Invalid("核验参数无效，请运行 python -m pa.check_route --help 查看用法")


def run(args):
    if "denied" in (args.mcp, args.cli):
        raise Invalid("已明确拒绝授权，停止核验")
    if args.mcp == "allowed":
        request = read_request(args.input, allowed_domain=args.domain)
        report = call_tool(request, args.domain)["structuredContent"]
        if report["status"] != "rejected":
            report["route"].update(entry="mcp", reason="MCP 已获准，可直接接收结构化核验请求")
        return report
    if args.mcp != "unavailable" or args.cli != "allowed":
        raise Invalid("无法确认可用且获准的入口，停止核验")
    request = read_request(args.input, allowed_domain=args.domain)
    report = check(request)
    report.update(version=1, domain=args.domain)
    report["route"] = {
        "tool": "snapshot", "model": None, "entry": "cli",
        "reason": "MCP 不可用，已获准的本地 CLI 可处理同一份结构化核验请求",
    }
    return report


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    parser = Parser(allow_abbrev=False)
    parser.add_argument("--domain", required=True, choices=("personal", "company"), action=Once)
    parser.add_argument("--input", required=True, action=Once)
    for flag in ("--mcp", "--cli"):
        parser.add_argument(flag, choices=("allowed", "unavailable", "denied", "unknown"), action=Once)
    try:
        report = run(parser.parse_args())
    except Invalid as exc:
        report = {"version": 1, "status": "rejected", "error": str(exc)}
    print(json.dumps(report, ensure_ascii=False))
    return {"complete": 0, "partial": 2, "rejected": 3}[report["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
