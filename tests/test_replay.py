import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from tests.cli import ROOT

from examples.replay import score


class Scoring(unittest.TestCase):
    def test_ticket_02_duplicate_wrong_reference_and_omitted_requirement(self):
        labels = [
            {"requirement": "Q1", "acceptance": "R1", "verdict": "pass", "gap": None, "refs": ["E1"]},
            {"requirement": "Q1", "acceptance": "R2", "verdict": "unknown", "gap": "missing", "refs": ["E2"]},
            {"requirement": "Q1", "acceptance": "R3", "verdict": "fail", "gap": "mismatch", "refs": ["E3"]},
            {"requirement": "Q1", "acceptance": "R4", "verdict": "unknown", "gap": "missing", "refs": ["E1"]},
        ]
        items = [labels[0], labels[1], labels[1], dict(labels[2], refs=["E1"])]
        report = score(labels, items)
        self.assertEqual([row["result"] for row in report["items"]],
                         [[], ["tp"], ["fp", "fn"], ["fn", "unknown"]])
        self.assertEqual(report["counts"], {"tp": 1, "fp": 1, "fn": 2, "unknown": 1, "total": 4})
        self.assertEqual(report["rates"], {"fp": "1/2", "fn": "2/3", "unknown": "1/4"})

    def test_unexplained_unknown_and_pass_are_not_hints(self):
        labels = [
            {"requirement": "Q1", "acceptance": "R1", "verdict": "unknown", "gap": None, "refs": []},
            {"requirement": "Q2", "acceptance": "R1", "verdict": "pass", "gap": None, "refs": ["E1"]},
        ]
        self.assertEqual(score(labels, labels)["rates"],
                         {"fp": "不适用", "fn": "不适用", "unknown": "1/2"})

    def test_missing_or_ambiguous_labels_invalidate_the_score(self):
        item = {"requirement": "Q1", "acceptance": "R1", "verdict": "pass", "gap": None, "refs": ["E1"]}
        for labels in ([], [item, item], [dict(item, requirement="Q2")]):
            with self.subTest(labels=labels), self.assertRaises(ValueError):
                score(labels, [item])


class Replay(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.data = self.root / "examples/replay-data"
        shutil.copytree(ROOT / "examples/replay-data", self.data)
        self.file = self.data / "labels.json"
        self.manifest = json.loads(self.file.read_bytes())

    def replay(self, code=0):
        self.file.write_text(json.dumps(self.manifest), encoding="utf-8")
        result = subprocess.run(
            [sys.executable, "-B", "-m", "examples.replay"],
            cwd=self.root, capture_output=True, encoding="utf-8", timeout=15,
            env={**os.environ, "PYTHONPATH": str(ROOT)},
        )
        self.assertEqual(result.returncode, code, result.stderr)
        return json.loads(result.stdout)

    def test_real_check_twice_leaves_label_only_item_unrecognized(self):
        report = self.replay()
        self.assertEqual(report["baseline"]["status"], "真实基线未完成")
        self.assertEqual(report["baseline"]["valid"], 0)
        self.assertEqual(report["baseline"]["needed"], 10)
        self.assertTrue(report["consistent"])
        self.assertEqual(report["review_minutes"], {"sum": None, "missing": 5})
        first = report["samples"][0]
        self.assertEqual(first["sample_id"], "S1")
        self.assertEqual(len(first["rule_ms"]), 2)
        self.assertTrue(all(ms > 0 for ms in first["rule_ms"]))
        row = first["items"][0]
        self.assertEqual(row["actual"][0]["verdict"], "pass")
        self.assertEqual(row["actual"][0]["refs"], ["E1"])
        self.assertEqual([item["actual"][0]["gap"] for item in first["items"][:-1]],
                         [None, "missing", "mismatch"])
        self.assertEqual(report["samples"][1]["items"][0]["actual"][0]["gap"], "conflict")
        self.assertEqual(first["items"][-1]["actual"], [])
        self.assertEqual(first["items"][-1]["result"], ["fn", "unknown"])

    def test_missing_evidence_must_match_the_target_not_just_the_file(self):
        self.manifest["S1"]["labels"][1]["missing"] = {
            "ref": "artifact:export", "check": "cell_equals", "cell": "C2"
        }
        report = self.replay()
        row = report["samples"][0]["items"][1]
        self.assertEqual(row["result"], ["fp", "fn"])
        self.assertEqual(row["actual"][0]["missing"]["cell"], "B2")

    def test_omitted_acceptance_defaults_to_requirement_id(self):
        path = self.data / "S2.json"
        sample = json.loads(path.read_bytes())
        del sample["requirements"][0]["acceptance"]
        path.write_text(json.dumps(sample), encoding="utf-8")
        self.manifest["S2"]["labels"][0]["acceptance"] = "Q1"
        row = self.replay()["samples"][1]["items"][0]
        self.assertEqual(row["result"], ["tp"])

    def test_pool_items_across_samples_and_report_missing_time_separately(self):
        self.manifest["S1"]["labels"][0]["review_minutes"] = 1.5
        self.manifest["S1"]["blind_minutes"] = 3
        report = self.replay()
        self.assertEqual(report["synthetic_valid"], 2)
        self.assertEqual(report["rates"], {"fp": "0/3", "fn": "1/4", "unknown": "1/5"})
        self.assertEqual(report["review_minutes"], {"sum": 1.5, "missing": 4})
        self.assertEqual(report["blind_minutes"], {"sum": 3, "missing": 1})
        self.assertEqual(report["rule_ms"], [sum(pair) for pair in zip(
            *(sample["rule_ms"] for sample in report["samples"]))])

    def test_refuse_ineligible_samples_without_printing_their_contents(self):
        for change, reason in [
            ({"synthetic": False}, "not_synthetic"),
            ({"redacted": False}, "not_redacted"),
            ({"labels": []}, "invalid_labels"),
            ({"revision": "wrong"}, "version_mismatch"),
        ]:
            with self.subTest(reason=reason):
                original = self.manifest["S1"]
                self.manifest["S1"] = {**original, **change, "note": "SENSITIVE"}
                report = self.replay(code=3)
                self.assertNotIn("SENSITIVE", str(report))
                self.assertEqual(report["rejected"], {"S1": reason})
                self.assertEqual(report["synthetic_valid"], 1)
                self.assertEqual(report["baseline"]["needed"], 10)
                self.assertNotIn("rates", report)
                self.manifest["S1"] = original

    def test_duplicate_task_is_never_counted_twice(self):
        self.manifest["S2"] = self.manifest["S1"]
        shutil.copyfile(self.data / "S1.json", self.data / "S2.json")
        report = self.replay(code=3)
        self.assertEqual(report["synthetic_valid"], 1)
        self.assertEqual(report["rejected"], {"S2": "duplicate_task"})

    def test_incomplete_labels_cannot_hide_omissions(self):
        labels = self.manifest["S1"]["labels"]
        for broken in (labels[:-1], [dict(labels[0], severity=None), *labels[1:]],
                       [dict(labels[0], refs=["E99"]), *labels[1:]]):
            with self.subTest(labels=broken):
                self.manifest["S1"]["labels"] = broken
                self.assertEqual(self.replay(code=3)["rejected"], {"S1": "invalid_labels"})
