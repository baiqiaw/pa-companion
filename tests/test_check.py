import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import subprocess
import sys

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

    def test_rejects_damaged_json_or_missing_id_without_echoing_payload(self):
        del self.request["requirements"][0]["id"]
        self.request["task_id"] = "SECRET"
        for raw, detail in [('{"SECRET":', "列 11"),
                            (json.dumps(self.request), "requirements[0].id")]:
            self.file.write_text(raw, encoding="utf-8")
            result = run_cli("check", "--input", self.file, "--json", cwd=self.root)
            self.assertEqual(result.returncode, 3)
            report = json.loads(result.stdout)
            self.assertEqual(report["status"], "rejected")
            self.assertNotIn("items", report)
            self.assertIn(detail, report["error"])
            self.assertNotIn("SECRET", result.stdout + result.stderr)

    def test_domain_and_version_apply_before_any_business_results(self):
        for record, key, value in [
            (self.request, "version", True), (self.request, "version", 2),
            (self.request, "domain", "other"),
            (self.request["evidence"][0], "domain", "company"),
            (self.request["requirements"][0], "domain", "company"),
        ]:
            with self.subTest(key=key, value=value):
                original = record.copy()
                record[key] = value
                self.assertNotIn("items", self.report("rejected", 3))
                record.clear()
                record.update(original)

    def test_only_files_inside_working_directory_without_links(self):
        trusted = self.root / "trusted"
        trusted.mkdir()
        self.file.write_text(json.dumps(self.request), encoding="utf-8")
        outside = self.file
        link = trusted / "via-link"
        if sys.platform == "win32":
            subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                            "New-Item -ItemType Junction -Path via-link -Target (Get-Item ..).FullName"],
                           cwd=trusted, check=True, capture_output=True)
        else:
            link.symlink_to(self.root, target_is_directory=True)
        for filename in [outside, "../input.json", link / "input.json", trusted, "absent"]:
            result = run_cli("check", "--input", filename, "--json", cwd=trusted)
            self.assertEqual(result.returncode, 3, result.stderr)
            self.assertEqual(json.loads(result.stdout)["status"], "rejected")
            self.assertNotIn(str(self.root), result.stderr)

    def test_title_requires_exact_text_and_names_both_values_on_mismatch(self):
        req = self.request["requirements"][0]
        req.update(id="R2", text="标题正确", check="cell_equals", cell="B2", expected="项目复盘")
        del req["acceptance"]
        reading = self.request["evidence"][0]
        reading.update(kind="cell_equals", cell="B2", value="????")
        item, = self.report()["items"]
        self.assertEqual(item["acceptance"], "R2")
        self.assertEqual(item["verdict"], "fail")
        self.assertIn("项目复盘", item["reason"])
        self.assertIn("????", item["reason"])
        self.assertIn("编码", item["next"])
        self.assertIn("B2", item["next"])
        reading["value"] = "项目复盘"
        self.assertEqual(self.report()["items"][0]["verdict"], "pass")

    def test_missing_title_and_non_measurements_do_not_count_as_readings(self):
        self.request["requirements"][0].update(check="cell_equals", cell="B2", expected="项目复盘")
        record = self.request["evidence"][0]
        self.request["claim"] = "已完成"
        for evidence in [[], [dict(record, kind="file_exists", value=True)],
                         [dict(record, kind="claim", value="已完成")]]:
            self.request["evidence"] = evidence
            item, = self.report()["items"]
            self.assertEqual(item["verdict"], "unknown")
            self.assertIn("B2", item["reason"])
            self.assertIn("回读", item["next"])
            self.assertEqual(item["refs"], ["E1"] if evidence else [])

    def test_nearby_readings_neither_prove_nor_disprove_the_title(self):
        self.request["requirements"][0].update(check="cell_equals", cell="B2", expected="项目复盘")
        record = self.request["evidence"][0]
        record.update(kind="cell_equals", cell="B2")
        for change in [dict(task_id="other"), dict(ref="artifact:other"),
                       dict(revision="v0"), dict(cell="C2")]:
            for value in ["项目复盘", "????"]:
                self.request["evidence"] = [dict(record, value=value, **change)]
                item, = self.report()["items"]
                self.assertEqual((item["verdict"], item["refs"]), ("unknown", []))
                self.assertIn("本版 artifact:export 的 B2", item["next"])

    def test_filter_only_when_explicit_and_independent_of_title(self):
        rows = self.request["requirements"][0]
        rows["text"] = "导出 12 行，检查标题，保留状态列筛选条件"
        self.request["evidence"][0]["value"] = 12
        self.assertEqual(len(self.report()["items"]), 1)
        self.request["requirements"].extend([
            dict(rows, acceptance="R2", check="cell_equals", cell="B2", expected="项目复盘"),
            dict(rows, acceptance="R3", check="filter_equals", column="状态", expected="已完成"),
        ])
        item = self.report()["items"][2]
        self.assertEqual(item["verdict"], "unknown")
        self.assertIn("状态列筛选条件", item["next"])
        record = self.request["evidence"][0]
        self.request["evidence"].extend([
            dict(record, id="E2", kind="cell_equals", cell="B2", value="项目复盘"),
            dict(record, id="E3", kind="filter_equals", column="状态", value="全部"),
        ])
        self.assertEqual(self.report()["items"][2]["verdict"], "fail")
        self.request["evidence"][2]["value"] = "已完成"
        original = self.report()["items"]
        self.assertEqual([i["verdict"] for i in original], ["pass"] * 3)
        del self.request["evidence"][1]
        rows, title, filters = self.report()["items"]
        self.assertEqual([rows, filters], [original[0], original[2]])
        self.assertEqual((title["verdict"], title["refs"]), ("unknown", []))

    def test_invalid_records_are_rejected_before_comparison(self):
        req = self.request["requirements"][0]
        record = self.request["evidence"][0]
        for update in [
            {"requirements": []}, {"requirements": [None]}, {"requirements": [req, req]},
            {"requirements": [dict(req, expected=True)]},
            {"requirements": [dict(req, check="cell_equals", expected="标题")]},
            {"requirements": [dict(req, check="invented")]},
            {"evidence": [record, record]}, {"evidence": [dict(record, value=False)]},
            {"evidence": [dict(record, revision="")]}, {"evidence": [dict(record, ref="file:///x")]},
            {"claim": 42}, {"revision": None},
        ]:
            with self.subTest(update=update):
                base = self.request
                self.request = dict(base, **update)
                self.assertNotIn("items", self.report("rejected", 3))
                self.request = base

    def test_contradictory_readings_are_not_resolved_by_input_order(self):
        record = self.request["evidence"][0]
        self.request["evidence"].append(dict(record, id="E2", value=12))
        for _ in range(2):
            item, = self.report()["items"]
            self.assertEqual((item["verdict"], item["gap"]), ("unknown", "conflict"))
            self.assertCountEqual(item["refs"], ["E1", "E2"])
            self.assertIn("回读", item["next"])
            self.request["evidence"].reverse()

    def test_json_must_be_unambiguous_finite_and_utf8(self):
        base = json.dumps(self.request)[:-1]
        for suffix in ['"version":1', '"extra":NaN', '"extra":1e900', r'"extra":"\ud800"', '"extra":' + '9' * 5000,
                '"extra":' + '[' * 2000 + ']' * 2000]:
            self.file.write_text(base + ',' + suffix + '}', encoding="utf-8")
            result = run_cli("check", "--input", self.file, "--json", cwd=self.root)
            self.assertEqual(result.returncode, 3, result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            self.assertEqual(json.loads(result.stdout)["status"], "rejected")

    def test_uncovered_source_keeps_verified_findings(self):
        self.request["uncovered"] = ["附件快照缺页"]
        report = self.report("partial", 2)
        self.assertEqual(report["uncovered"], ["附件快照缺页"])
        self.assertEqual(report["items"][0]["verdict"], "fail")
        self.assertEqual(self.report("partial", 2), report)

    def test_chinese_summary_is_traceable_and_command_text_has_no_effect(self):
        before = self.report()
        self.request["evidence"][0]["command"] = "echo pass > unexpected.txt"
        self.assertEqual(self.report(), before)
        self.request["uncovered"] = ["附件缺页"]
        item = self.report("partial", 2)["items"][0]
        result = run_cli("check", "--input", self.file, cwd=self.root)
        self.assertEqual(result.returncode, 2)
        for text in ["Q1", "R1", "E1", item["location"], item["next"], item["reason"], "附件缺页"]:
            self.assertIn(text, result.stdout)
        self.assertNotIn("unexpected", result.stdout)
        self.assertEqual(list(self.root.iterdir()), [self.file])
        self.request["uncovered"] = []
        self.request["evidence"][0]["value"] = 12
        self.report()
        result = run_cli("check", "--input", self.file, cwd=self.root)
        self.assertEqual(result.stdout, "")

    def test_invalid_arguments_do_not_echo_the_input_or_return_partial(self):
        result = run_cli("check", "--json", "--secret-argument", cwd=self.root)
        self.assertEqual(result.returncode, 3)
        self.assertEqual(json.loads(result.stdout)["status"], "rejected")
        self.assertNotIn("secret", result.stderr)
