import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tests.cli import run_cli


class Check(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.file = self.root / "input.json"
        self.request = {
            "version": 1, "domain": "personal", "task_id": "demo", "revision": "v1",
            "requirements": [{"id": "Q1", "acceptance": "R1", "text": "导出 12 行",
                              "check": "row_count", "expected": 12}],
            "evidence": [{"id": "E1", "revision": "v1", "ref": "artifact:export",
                          "kind": "row_count", "value": 10}],
        }

    def report(self, status="complete", code=0):
        original = json.dumps(self.request, ensure_ascii=False).encode()
        self.file.write_bytes(original)
        result = run_cli("check", "--input", self.file, "--json", cwd=self.root)
        self.assertEqual(result.returncode, code, result.stderr)
        self.assertEqual(self.file.read_bytes(), original)
        report = json.loads(result.stdout)
        self.assertEqual(report["status"], status)
        return report

    def test_row_count_correction_retracts_warning(self):
        item, = self.report()["items"]
        self.assertEqual((item["requirement"], item["acceptance"], item["text"]),
                         ("Q1", "R1", "导出 12 行"))
        self.assertEqual(item["verdict"], "fail")
        self.assertIn("少 2 行", item["reason"])
        self.assertIn("核对导出范围", item["next"])
        self.assertEqual(item["refs"], ["E1"])
        self.assertIn("artifact:export", item["location"])
        self.request["evidence"][0]["value"] = 12
        item, = self.report()["items"]
        self.assertEqual(item["verdict"], "pass")
        self.assertFalse(item["next"])
        self.assertNotIn("少", item["reason"])
