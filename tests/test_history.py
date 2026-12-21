import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tests.cli import ROOT, run_cli


class History(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.request = json.loads((ROOT / "examples/history.json").read_text("utf-8"))
        self.records = self.request["records"]
        self.query = self.request["query"]

    def snapshot(self, *args, code=0):
        path = self.root / "input.json"
        data = json.dumps(self.request, ensure_ascii=False).encode()
        path.write_bytes(data)
        result = run_cli("history", "--input", path, *args, cwd=self.root)
        self.assertEqual(result.returncode, code, result.stderr)
        self.assertEqual(path.read_bytes(), data)
        if not code:
            self.assertEqual(result.stderr, "")
        return result.stdout

    def test_closeout_evidence_shows_scope_and_exact_result(self):
        self.records[0].update(kind="evidence", topic="导出验收", quote="导出验收通过。", value="通过")
        self.query.clear()
        item, = json.loads(self.snapshot("--json"))["items"]
        self.assertEqual((item["kind"], item["value"]), ("evidence", "通过"))
        summary = self.snapshot()
        for fact in ("收尾证据", "P7", "2026-12-20", "导出验收通过。"):
            self.assertIn(fact, summary)

    def test_bad_filters_do_not_silently_broaden_the_search(self):
        for query in ({"keyword": ""}, {"keywords": "不存在"}, {"include_history": "false"},
                      {"from": "2026-02-30"}, {"from": "2026-12-18", "to": "2026-12-17"}):
            with self.subTest(query=query):
                self.request["query"] = query
                self.assertEqual(json.loads(self.snapshot("--json", code=3))["status"], "rejected")

    def test_reject_ambiguous_or_unsupported_corrections(self):
        correction = dict(self.records[0], id="E4", source="handover", date="2026-12-18",
                          quote="导出交付改为周五。", value="周五", confirmed=True, supersedes="E1")
        self.records.append(correction)
        for change in ({"id": "E1"}, {"quote": "这里没有新日期"}, {"date": "2026-12-15"},
                       {"topic": "其他交付"}, {"quote": ""}):
            with self.subTest(change=change):
                self.records[-1] = correction | change
                report = json.loads(self.snapshot("--json", code=3))
                self.assertEqual(report["status"], "rejected")
                self.assertNotIn("周五", str(report))

    def test_revoking_a_correction_does_not_restore_the_old_commitment(self):
        correction = dict(self.records[0], id="E4", source="handover", date="2026-12-18",
                          quote="导出交付改为周五。", value="周五", confirmed=True, supersedes="E1")
        self.records.append(correction)
        self.request["allowed_sources"] = ["minutes"]
        self.assertEqual(json.loads(self.snapshot("--json"))["items"], [])
        self.assertIn("未找到", self.snapshot())
        self.query.update(keyword="周三", include_history=True)
        old, = json.loads(self.snapshot("--json"))["items"]
        self.assertEqual((old["id"], old["state"]), ("E1", "superseded"))
        for change in ({"project_id": "P8"}, {"date": "2026-12-21"}, {"date": "2026-12-15"},
                       {"date": "2026-02-30"}, {"confirmed": 1}, {"topic": "另一事项"},
                       {"kind": "decision"}):
            with self.subTest(change=change):
                self.records[-1] = correction | change
                item, = json.loads(self.snapshot("--json"))["items"]
                self.assertEqual(item["state"], "current")

    def test_user_can_keep_only_the_invalidation_after_deleting_evidence(self):
        self.records.append(dict(invalidation=True, project_id="P7", kind="commitment",
                                 topic="导出交付", date="2026-12-18", confirmed=True, supersedes="E1"))
        self.request["as_of"] = "2026-12-17"
        item, = json.loads(self.snapshot("--json"))["items"]
        self.assertEqual(item["state"], "current")
        self.request["as_of"] = "2026-12-18"
        self.assertIn("未找到", self.snapshot())
        self.query["include_history"] = True
        old, = json.loads(self.snapshot("--json"))["items"]
        self.assertEqual((old["id"], old["state"]), ("E1", "superseded"))

    def test_revoking_either_source_removes_its_quotes_and_references(self):
        self.records.append(dict(self.records[0], id="E4", source="handover", date="2026-12-18",
                                 quote="导出交付改为周五。", value="周五",
                                 confirmed=True, supersedes="E1"))
        self.query["include_history"] = True
        self.assertIn("周五", self.snapshot())
        for allowed, hidden in [(["minutes"], ("周五", "E4", "handover")),
                                (["handover"], ("周三", "E1", "minutes"))]:
            self.request["allowed_sources"] = allowed
            for output in (self.snapshot("--json"), self.snapshot()):
                for word in hidden:
                    self.assertNotIn(word, output)
        self.request["allowed_sources"] = []
        self.assertEqual(json.loads(self.snapshot("--json"))["items"], [])
        self.assertIn("未找到", self.snapshot())

    def test_expired_decision_is_only_historical_and_does_not_conflict(self):
        self.request["project_id"] = "P8"
        self.records[1]["valid_until"] = "2026-12-19"
        self.records.append(dict(self.records[1], id="E4", date="2026-12-20", value="PDF",
                                 quote="导出采用 PDF。", valid_until="2026-12-20"))
        current, = json.loads(self.snapshot("--json"))["items"]
        self.assertEqual((current["state"], current["value"]), ("current", "PDF"))
        self.query["include_history"] = True
        expired, current = json.loads(self.snapshot("--json"))["items"]
        self.assertEqual((expired["state"], expired["valid_until"]), ("expired", "2026-12-19"))
        self.assertIn("已过期", self.snapshot())

    def test_conflicts_stay_together_even_when_only_one_matches(self):
        self.records.append(dict(self.records[0], id="E4", source="handover", date="2026-12-18",
                                 quote="周五交付。", value="周五"))
        self.query.update(keyword="周三", to="2026-12-16")
        items = json.loads(self.snapshot("--json"))["items"]
        self.assertEqual([(i["value"], i["state"]) for i in items],
                         [("周三", "conflict"), ("周五", "conflict")])
        summary = self.snapshot()
        for fact in ("冲突", "待确认", "周三", "周五"):
            self.assertIn(fact, summary)

    def test_confirmed_correction_uses_new_evidence_and_keeps_the_original(self):
        correction = dict(self.records[0], source="handover", id="E4", date="2026-12-18",
                          quote="向小许交付导出功能改为周五。", value="周五",
                          supersedes="E1", confirmed=False)
        self.records.append(correction)
        original, = json.loads(self.snapshot("--json"))["items"]
        self.assertEqual(original["value"], "周三")
        correction["confirmed"] = True
        current, = json.loads(self.snapshot("--json"))["items"]
        self.assertEqual((current["id"], current["value"], current["state"]), ("E4", "周五", "current"))
        self.assertNotIn("周三", self.snapshot())
        self.query["keyword"] = "周三"
        self.assertIn("未找到", self.snapshot())
        self.query.update(include_history=True, to="2026-12-16")
        old, new = json.loads(self.snapshot("--json"))["items"]
        self.assertEqual((old["state"], old["value"]), ("superseded", "周三"))
        self.assertEqual(new["supersedes"], old["id"])
        summary = self.snapshot()
        for fact in ("已替代", "周三", "E1", "更正", "周五", "E4", "handover"):
            self.assertIn(fact, summary)

    def test_inferences_and_proposals_never_count_as_facts(self):
        self.records[0]["kind"] = "proposal"
        self.records.append(dict(self.records[0], kind="inference", id="I1", confirmed=True))
        self.query["include_history"] = True
        self.assertEqual(json.loads(self.snapshot("--json"))["items"], [])
        self.assertIn("未找到", self.snapshot())

    def test_dates_are_inclusive_and_keyword_matches_the_quote(self):
        self.query.update({"from": "2026-12-16", "to": "2026-12-16", "keyword": "小许"})
        self.records.extend(dict(self.records[0], id=day, date=day)
                            for day in ("2026-12-15", "2026-12-17", "2026-12-21"))
        item, = json.loads(self.snapshot("--json"))["items"]
        self.assertEqual(item["id"], "E1")
        self.query["keyword"] = "验收"
        self.assertEqual(json.loads(self.snapshot("--json"))["items"], [])
        self.assertIn("未找到", self.snapshot())

    def test_only_authorized_project_and_source_show_in_both_views(self):
        self.records.append(dict(self.records[0], id="E3", source="private", author="小唐"))
        report = json.loads(self.snapshot("--json"))
        self.assertEqual(report["status"], "complete")
        self.assertEqual(report["project_id"], "P7")
        item, = report["items"]
        self.assertEqual(item["kind"], "commitment")
        for output in (json.dumps(report, ensure_ascii=False), self.snapshot()):
            for fact in ("小林", "2026-12-16", "我周三向小许交付导出功能。", "minutes", "E1"):
                self.assertIn(fact, output)
            for hidden in ("小夏", "小唐", "CSV", "private", "E2", "E3"):
                self.assertNotIn(hidden, output)
