"""Local stdio MCP server for the offline check tool."""

import argparse
import json
import sys

from .check import check
from .io import Invalid, field, parse_json, validate_snapshot


VERSION = "2025-06-18"
SERVER = {
    "protocolVersion": VERSION,
    "capabilities": {"tools": {"listChanged": False}},
    "serverInfo": {"name": "pa-companion", "version": "0.1.0"},
}
TOOL = {
    "name": "pa_check",
    "description": "只读核验收尾证据。按 pa check 的 JSON 格式传入完整对象，禁止传文件路径。",
    "inputSchema": {
        "type": "object",
        "properties": {"request": {"type": "object"}},
        "required": ["request"],
        "additionalProperties": False,
    },
    "annotations": {"readOnlyHint": True, "openWorldHint": False},
}


def call_tool(request, domain):
    try:
        validate_snapshot(request, allowed_domain=domain)
        report = check(request)
        report.update(version=1, domain=domain)
        report["route"] = {"tool": "snapshot", "model": None, "reason": "仅离线核验明确事实"}
    except Invalid as exc:
        report = {"version": 1, "status": "rejected", "error": str(exc)}
    return {
        "isError": report["status"] == "rejected",
        "structuredContent": report,
        "content": [{"type": "text", "text": json.dumps(report, ensure_ascii=False)}],
    }


def error(ident, code, message):
    return {"jsonrpc": "2.0", "id": ident, "error": {"code": code, "message": message}}


class Session:
    def __init__(self, domain):
        self.domain = domain
        self.state = "new"

    def handle(self, message):
        if (not isinstance(message, dict) or message.get("jsonrpc") != "2.0"
                or not isinstance(message.get("method"), str)
                or type(message.get("id", 0)) not in (int, str)):
            return error(None, -32600, "请求无效")
        method = message["method"]
        params = message.get("params", {})
        if "id" not in message:
            if (method == "notifications/initialized" and self.state == "starting"
                    and isinstance(params, dict)):
                self.state = "ready"
            return

        ident = message["id"]
        if isinstance(ident, str) and not ident.isascii():
            try:
                ident.encode("utf-8")
            except UnicodeError:
                return error(None, -32600, "请求编号无效")
        if not isinstance(params, dict):
            return error(ident, -32602, "参数应为对象")
        if method == "ping":
            result = {}
        elif method == "initialize" and self.state == "new":
            try:
                field(params, "protocolVersion")
                field(params, "capabilities", kind=dict)
                client = field(params, "clientInfo", kind=dict)
                field(client, "name")
                field(client, "version")
            except Invalid as exc:
                return error(ident, -32602, str(exc))
            result = SERVER
            self.state = "starting"
        elif self.state != "ready":
            return error(ident, -32002, "尚未完成初始化")
        elif method == "tools/list":
            result = {"tools": [TOOL]}
        elif method == "tools/call":
            args = params.get("arguments")
            if (params.get("name") != TOOL["name"] or params.keys() - {"name", "arguments", "_meta"}
                    or not isinstance(args, dict) or args.keys() != {"request"}
                    or not isinstance(args["request"], dict)):
                return error(ident, -32602, "工具名或参数无效")
            result = call_tool(args["request"], self.domain)
        else:
            return error(ident, -32601, "不支持该方法")
        return {"jsonrpc": "2.0", "id": ident, "result": result}


class ServerParser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(3, "启动参数无效或重复，请仅指定一次 --domain personal 或 --domain company\n")

    def print_help(self, file=None):
        super().print_help(file=sys.stderr)


class Once(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(namespace, self.dest) is not None:
            parser.error("重复的参数")
        setattr(namespace, self.dest, values)


def main():
    sys.stderr.reconfigure(encoding="utf-8")
    parser = ServerParser(allow_abbrev=False)
    parser.add_argument("--domain", choices=["personal", "company"], required=True, action=Once)
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    session = Session(args.domain)
    for line in sys.stdin.buffer:
        try:
            response = session.handle(parse_json(line.decode("utf-8")))
        except (ValueError, RecursionError):
            response = error(None, -32700, "JSON 消息无效")
        if response is not None:
            print(json.dumps(response, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
