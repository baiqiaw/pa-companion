import json
import unittest

from tests.cli import run_cli, run_python


def route(mcp, cli, *, domain="personal", filename="examples/check.json"):
    process = run_python("-m", "pa.check_route", "--domain", domain,
                         "--input", filename, "--mcp", mcp, "--cli", cli)
    if process.returncode not in (0, 2, 3):
        raise AssertionError(process.stderr)
    return process.returncode, json.loads(process.stdout)


class CheckRoute(unittest.TestCase):
    def test_later_flag_cannot_override_denial(self):
        process = run_python("-m", "pa.check_route", "--domain", "personal",
                             "--input", "examples/check.json", "--mcp", "denied",
                             "--mcp", "unavailable", "--cli", "allowed")
        self.assertEqual(process.returncode, 3)
        self.assertNotIn("items", json.loads(process.stdout))

    def test_authorized_mcp_takes_a_structured_request(self):
        code, report = route("allowed", "allowed")
        self.assertEqual(code, 0)
        self.assertEqual(report["route"]["entry"], "mcp")
        self.assertIn("结构化", report["route"]["reason"])
        self.assertEqual([item["verdict"] for item in report["items"]], ["fail", "pass", "unknown"])

    def test_denial_stops_before_even_opening_input(self):
        for mcp, cli in [("denied", "allowed"), ("allowed", "denied"), ("unavailable", "denied")]:
            with self.subTest(mcp=mcp, cli=cli):
                code, result = route(mcp, cli, filename="../secret")
                self.assertEqual(code, 3)
                self.assertEqual(result["status"], "rejected")
                self.assertIn("拒绝授权", result["error"])
                self.assertNotIn("items", result)

    def test_unavailable_mcp_can_use_authorized_same_domain_cli_only(self):
        cli = run_cli("check", "--input", "examples/check.json", "--json")
        code, report = route("unavailable", "allowed")
        self.assertEqual(code, 0)
        self.assertEqual(report["items"], json.loads(cli.stdout)["items"])
        self.assertEqual(report["route"]["entry"], "cli")
        self.assertIn("MCP 不可用", report["route"]["reason"])
        self.assertIn("已获准", report["route"]["reason"])
        for mcp, cli, domain in [("unknown", "allowed", "personal"),
                                 ("unavailable", "unknown", "personal"),
                                 ("unavailable", "allowed", "company")]:
            with self.subTest(mcp=mcp, cli=cli, domain=domain):
                code, report = route(mcp, cli, domain=domain)
                self.assertEqual(code, 3)
                self.assertNotIn("items", report)
