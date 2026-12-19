import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tests.cli import ROOT, run_cli


class Reconcile(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.file = self.root / "input.json"
        self.request = json.loads((ROOT / "examples/reconcile.json").read_text("utf-8"))
        self.record = self.request["feishu"][0]
        self.original = self.request["originals"][0]
        self.issue = self.request["gitea"]["issues"][1]
        self.case = self.original["criteria"][1]

    def run_snapshot(self, *args, code=0):
        data = json.dumps(self.request, ensure_ascii=False).encode()
        self.file.write_bytes(data)
        result = run_cli("reconcile", "--input", self.file, *args, cwd=self.root)
        self.assertEqual(result.returncode, code, result.stderr)
        self.assertEqual(self.file.read_bytes(), data)
        return result.stdout

    def milestone(self, code=0):
        report = json.loads(self.run_snapshot("--json", code=code))
        self.assertEqual(report["status"], "partial" if code else "complete")
        self.assertEqual(report["captured_at"], "2026-12-18T09:00:00+08:00")
        item, = report["items"]
        self.assertEqual(item["record_id"], "M7")
        return item

    def test_export_release_replay(self):
        item = self.milestone()
        self.assertEqual([i["state"] for i in item["issues"]], ["closed", "open"])
        self.assertEqual(item["issues"][1]["commits"], ["a17bc92"])
        self.assertIn("demo/export#42", item["reason"])
        self.assertIn("未关", item["reason"])
        self.assertIn("补", item["next"])
        self.assertIn("用例结果", item["next"])
        self.assertEqual(item["criteria"][1]["text"], "空数据导出")
        self.assertEqual(item["criteria"][1]["verdict"], "unknown")

        self.issue["state"] = "closed"
        item = self.milestone()
        self.assertNotIn("未关", item["reason"])
        self.assertIn("空数据导出", item["reason"])
        self.assertIn("验收记录", item["next"])
        self.assertEqual(item["criteria"][0]["refs"], ["E1"])
        self.assertEqual(item["criteria"][1]["refs"], [])

        self.case["result"] = {"id": "E2", "revision": "r1", "passed": True}
        item = self.milestone()
        self.assertEqual(item["verdict"], "pass")
        self.assertIn("验收人可确认收尾", item["next"])
        self.assertEqual(item["criteria"][1]["refs"], ["E2"])

        self.record["state"] = "done"
        item = self.milestone()
        self.assertFalse(item["next"])
        self.assertEqual(len(item["issues"]), 2)
        self.assertEqual(self.run_snapshot(), "")

        self.issue["state"] = "reopened"
        item = self.milestone()
        self.assertIn("冲突", item["reason"])
        self.assertIn("验收人复核", item["next"])
        summary = self.run_snapshot()
        for fact in ("飞书", "M7", "已完成", "Gitea", "demo/export#42", "重开",
                     "空数据导出", "E2", "2026-12-18T09:00:00+08:00", item["next"]):
            self.assertIn(fact, summary)

    def close_and_pass(self):
        self.issue["state"] = "closed"
        self.case["result"] = {"id": "E2", "revision": "r1", "passed": True}

    def test_failure_requires_current_evidence(self):
        self.close_and_pass()
        self.case["result"]["passed"] = False
        item = self.milestone()
        self.assertEqual(item["criteria"][1]["verdict"], "fail")
        self.assertIn("复验", item["next"])
        self.assertIn("E2", self.run_snapshot())
        self.case["result"]["revision"] = "old"
        for passed in (False, True):
            self.case["result"]["passed"] = passed
            item = self.milestone()
            self.assertEqual(item["verdict"], "unknown")
            self.assertFalse(item["criteria"][1]["refs"])

    def test_issue_number_is_local_to_instance_and_repository(self):
        self.close_and_pass()
        self.original["links"] = [{"number": 42}]
        self.assertEqual(self.milestone()["verdict"], "pass")
        for repo in ({"instance": "forge", "repo": "demo/other"},
                     {"instance": "other", "repo": "demo/export"}):
            with self.subTest(repo=repo):
                self.request["repositories"].append(repo)
                self.request["gitea"]["issues"].append({**repo, "number": 42, "state": "open"})
                self.original["links"] = [
                    {**self.request["repositories"][0], "number": 42}, {**repo, "number": 42},
                ]
                item = self.milestone()
                self.assertEqual([i["state"] for i in item["issues"]], ["closed", "open"])
                self.assertIn(f"{repo['instance']}/{repo['repo']}#42", item["reason"])
                self.original["links"] = [{"number": 42}]
                item = self.milestone()
                self.assertEqual(item["verdict"], "unknown")
                self.assertIn("仓库", item["next"])
                self.assertIn("#42", item["reason"])

    def test_only_active_milestones_use_their_original_when_list_is_abbreviated(self):
        self.close_and_pass()
        self.request["gitea"]["issues"].append({**self.issue, "number": 43, "state": "open"})
        for record, flags in (("T1", {"milestone": False}), ("M2", {"state": "void"})):
            self.request["feishu"].append({**self.record, "record_id": record, **flags,
                                           "links": [{"number": 43}], "criteria": []})
        self.assertEqual(self.milestone()["verdict"], "pass")
        self.record.update(self.original)
        self.request["originals"] = []
        self.assertEqual(self.milestone()["verdict"], "pass")
        for key, label in (("links", "关联"), ("criteria", "判据")):
            self.record.update(self.original)
            self.record[key] = []
            item = self.milestone()
            self.assertEqual(item["verdict"], "unknown")
            self.assertIn(label, item["next"])

    def test_incomplete_sources_keep_due_date_and_known_facts(self):
        self.close_and_pass()
        for scenario, reason in [
            ("missing", "原记录缺失"), ("stale", "版本不符"), ("page", "缺页"),
            ("denied", "无权"), ("absent", "未提供"), ("timeout", "超时"),
        ]:
            with self.subTest(scenario=scenario):
                self.request["gitea"]["complete"] = scenario != "page"
                self.request["originals"] = [] if scenario == "missing" else [self.original]
                self.original["revision"] = "old" if scenario == "stale" else "r1"
                self.record["links"] = self.original["links"]
                self.issue["state"] = scenario if scenario in ("denied", "timeout") else "closed"
                if scenario == "absent":
                    self.request["gitea"]["issues"].pop()
                report = json.loads(self.run_snapshot("--json", code=2))
                self.assertEqual(report["status"], "partial")
                self.assertIn(reason, " ".join(report["uncovered"]))
                item, = report["items"]
                self.assertEqual(item["verdict"], "unknown")
                self.assertEqual(item["due"], "2026-12-18")
                self.assertEqual(item["issues"][0]["state"], "closed")
                summary = self.run_snapshot(code=2)
                for fact in ("2026-12-18", "demo/export#41", "关闭", reason):
                    self.assertIn(fact, summary)
                self.assertNotIn("收尾", summary)
                if scenario in ("denied", "timeout"):
                    self.assertNotIn("a17bc92", summary)
                if scenario == "absent":
                    self.request["gitea"]["issues"].append(self.issue)

    def test_rejects_invalid_or_ambiguous_input_without_findings(self):
        self.close_and_pass()
        for obj, key, value in [
            (self.request, "captured_at", "secret"),
            (self.record, "due", "2026-02-30"),
            (self.record, "milestone", "false"),
            (self.issue, "state", "secret"),
            (self.issue, "number", True),
            (self.issue, "repo", "outside"),
            (self.original, "links", [None]),
            (self.original, "criteria", [self.case, self.case]),
            (self.case["result"], "passed", "false"),
            (self.request["gitea"], "issues", [self.issue, self.issue]),
        ]:
            with self.subTest(key=key):
                previous = obj[key]
                obj[key] = value
                try:
                    report = json.loads(self.run_snapshot("--json", code=3))
                finally:
                    obj[key] = previous
                self.assertEqual(report["status"], "rejected")
                self.assertNotIn("items", report)
                self.assertNotIn("secret", str(report))

    def test_summary_tracks_original_criterion_and_snapshot_provenance(self):
        first = self.run_snapshot("--json")
        self.assertEqual(first, self.run_snapshot("--json"))
        summary = self.run_snapshot()
        item, = json.loads(first)["items"]
        for fact in ("M7", "r1", "今日到期", "空数据导出", "a17bc92", "demo/export#42", item["next"]):
            self.assertIn(fact, summary)
        self.assertNotIn("可确认", summary)

    def test_project_tags_must_match_even_for_same_record_and_revision(self):
        self.close_and_pass()
        for row in (self.original, self.record, self.issue, self.case["result"]):
            row["project"] = "other"
            report = json.loads(self.run_snapshot("--json", code=3))
            self.assertNotIn("items", report)
            row["project"] = self.request["project"]
        self.assertEqual(self.milestone()["verdict"], "pass")

    def test_unfilled_fields_remain_actionable_alongside_other_findings(self):
        self.original["criteria"] = []
        item = self.milestone()
        self.assertIn("#42", item["reason"])
        self.assertIn("补填完成判据", item["next"])
        self.original["links"] = []
        item = self.milestone()
        self.assertEqual(item["verdict"], "unknown")
        for key in ("reason", "next"):
            self.assertIn("关联", item[key])
            self.assertIn("判据", item[key])
        del self.request["originals"]
        self.assertNotIn("补填", self.milestone(code=2)["next"])

    def test_summary_cannot_inject_lines_or_terminal_controls(self):
        self.record["title"] = "导出\n伪造"
        self.case["text"] = "用例\x1b[31m"
        self.issue["commits"] = ["a\rb"]
        summary = self.run_snapshot()
        for text in ("导出 伪造", "用例 [31m", "a b"):
            self.assertIn(text, summary)
        self.assertEqual(self.milestone()["title"], self.record["title"])

    def test_missing_page_does_not_hide_unfilled_original_criterion(self):
        self.close_and_pass()
        del self.original["criteria"]
        self.request["gitea"]["complete"] = False
        self.assertIn("补填完成判据", self.milestone(code=2)["next"])

    def test_unfilled_original_is_distinct_from_missing_source(self):
        self.close_and_pass()
        del self.original["criteria"]
        self.assertIn("补填完成判据", self.milestone()["next"])
        del self.request["originals"]
        self.assertEqual(self.milestone(code=2)["verdict"], "unknown")
