"""Exercise both source declarations with temporary synthetic batches."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from examples.replay_demo import generate
from pa.check import check
from pa.replay import fingerprint, replay, score
from tests.cli import ROOT, run_python


class LocalReplay(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory(prefix="PRIVATE-"))) / "batch"
        generate(self.root)
        self.manifest = json.loads((self.root / "labels.json").read_bytes())
        self.samples = {p.stem: json.loads(p.read_bytes()) for p in self.root.glob("S*.json")}

    def declare_non_synthetic(self):
        # Simulate the approved branch only. No real data is read or retained.
        self.manifest["synthetic"] = False
        for key in self.samples:
            self.manifest[key]["synthetic"] = False

    def write_batch(self):
        for name, obj in {"labels": self.manifest, **self.samples}.items():
            (self.root / f"{name}.json").write_text(json.dumps(obj), encoding="utf-8")

    def replay(self, code=0):
        self.write_batch()
        result = run_python("-m", "pa.replay", "--input", self.root)
        self.assertEqual(result.returncode, code, result.stderr)
        self.assertNotIn("PRIVATE", result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        report = json.loads(result.stdout)
        if code:
            self.assertEqual(report["baseline"]["status"], "真实基线未完成")
            self.assertTrue(report["rejected"])
            self.assertFalse({"samples", "counts", "rates", "rule_ms"} & report.keys())
        return report

    def test_ten_synthetic_cases_run_twice_and_pool_by_acceptance(self):
        # S5 now contradicts its frozen pass label, adding one false positive.
        self.samples["S5"]["evidence"][0]["value"] += 1
        self.manifest["S1"]["blind_minutes"] = 3
        self.manifest["S1"]["labels"][0]["review_minutes"] = 1.5
        self.manifest["S2"]["labels"][0]["review_minutes"] = 0
        report = self.replay()
        self.assertEqual(report["synthetic_valid"], 10)
        self.assertEqual(report["baseline"]["status"], "真实基线未完成")
        self.assertEqual((report["baseline"]["valid"], report["baseline"]["needed"]), (0, 10))
        self.assertTrue(report["consistent"])
        self.assertEqual(report["fingerprint"], fingerprint(self.manifest, self.samples))
        self.assertEqual((report["sample_version"], report["label_version"]), (1, 2))
        self.assertEqual(report["counts"], {"tp": 7, "fp": 1, "fn": 1, "unknown": 1, "total": 11})
        self.assertEqual(report["rates"], {"fp": "1/8", "fn": "1/8", "unknown": "1/11"})
        self.assertEqual(report["blind_minutes"], {"sum": 3, "missing": 9})
        self.assertEqual(report["review_minutes"], {"sum": 1.5, "missing": 9})
        samples = {s["sample_id"]: s for s in report["samples"]}
        self.assertCountEqual(samples, self.samples)
        for sample in samples.values():
            self.assertEqual(len(sample["rule_ms"]), 2)
            self.assertTrue(all(ms > 0 for ms in sample["rule_ms"]))
        for index in range(2):
            self.assertAlmostEqual(report["rule_ms"][index],
                                   sum(s["rule_ms"][index] for s in samples.values()))
        omitted = samples["S1"]["items"][-1]
        self.assertEqual(omitted["expected"]["acceptance"], "R2")
        self.assertEqual(omitted["actual"], [])
        self.assertEqual(omitted["result"], ["fn", "unknown"])
        missing = samples["S2"]["items"][0]["actual"][0]
        self.assertIn("缺少", missing["reason"])
        self.assertIn("回读", missing["next"])
        self.assertIn("artifact:A1", missing["location"])
        mismatch, = samples["S5"]["items"]
        self.assertEqual(mismatch["expected"]["verdict"], "pass")
        self.assertEqual(mismatch["actual"][0]["gap"], "mismatch")
        self.assertEqual(mismatch["actual"][0]["refs"], ["E1"])
        self.assertEqual(mismatch["result"], ["fp"])

    def test_approved_branch_requires_all_ten_distinct_tasks(self):
        self.declare_non_synthetic()
        report = self.replay()
        self.assertEqual(report["baseline"]["status"], "真实基线已完成")
        self.assertEqual((report["baseline"]["valid"], report["baseline"]["needed"]), (10, 0))
        self.samples["S10"]["task_id"] = self.manifest["S10"]["task_id"] = "T1"
        report = self.replay(code=3)
        self.assertEqual(report["rejected"]["S10"], "duplicate_task")
        self.assertEqual((report["baseline"]["valid"], report["baseline"]["needed"]), (9, 1))
        del self.samples["S10"], self.manifest["S10"]
        (self.root / "S10.json").unlink()
        report = self.replay(code=3)
        self.assertIn("insufficient_samples", report["rejected"].values())
        self.assertEqual((report["baseline"]["valid"], report["baseline"]["needed"]), (9, 1))

    def test_disqualify_cases_individually_before_reporting(self):
        self.declare_non_synthetic()
        self.samples["S3"]["project"] = "P2"
        self.samples["S4"]["domain"] = "company"
        self.manifest["S5"]["closed"] = False
        self.manifest["S6"]["synthetic"] = True
        self.manifest["S7"]["redacted"] = False
        self.manifest["S8"]["blind"] = False
        self.manifest["S9"]["revision"] = "V2"
        self.manifest["S10"]["labels"] = []
        report = self.replay(code=3)
        self.assertEqual(report["rejected"], {
            "S3": "wrong_project", "S4": "wrong_domain", "S5": "not_closed",
            "S6": "mixed_source", "S7": "not_redacted", "S8": "not_blind",
            "S9": "version_mismatch", "S10": "invalid_labels",
        })
        self.assertEqual((report["baseline"]["valid"], report["baseline"]["needed"]), (2, 8))

    def test_batch_must_be_approved_frozen_and_cover_semantic_omissions(self):
        self.declare_non_synthetic()
        for key, reason in [("approved", "not_approved"), ("frozen", "not_frozen")]:
            with self.subTest(key=key), patch.dict(self.manifest, {key: False}):
                self.assertIn(reason, self.replay(code=3)["rejected"].values())
        del self.manifest["S1"]["semantic_only"], self.manifest["S1"]["labels"][-1]
        self.assertIn("missing_coverage", self.replay(code=3)["rejected"].values())

    def test_label_only_pass_does_not_cover_a_semantic_gap(self):
        row = self.manifest["S1"]["labels"][-1]
        row.update(verdict="pass", gap=None, severity="none")
        del row["missing"]
        self.assertIn("missing_coverage", self.replay(code=3)["rejected"].values())

    def test_declared_redaction_cannot_hide_raw_text_or_labels_in_rule_input(self):
        self.samples["S1"]["requirements"][0]["text"] = "PRIVATE@example.invalid"
        self.samples["S2"]["labels"] = self.manifest["S2"]["labels"]
        self.samples["S3"]["evidence"][0]["note"] = "PRIVATE"
        report = self.replay(code=3)
        self.assertEqual(report["synthetic_valid"], 7)
        self.assertEqual(set(report["rejected"]), {"S1", "S2", "S3"})

    def test_invalid_times_and_incomplete_blind_labels(self):
        self.manifest["S1"]["labels"].pop()
        self.manifest["S2"]["labels"][0]["refs"] = ["E99"]
        self.manifest["S3"]["blind_minutes"] = -1
        self.manifest["S4"]["labels"][0]["review_minutes"] = True
        report = self.replay(code=3)
        self.assertEqual(report["rejected"], {
            "S1": "invalid_labels", "S2": "invalid_labels",
            "S3": "invalid_time", "S4": "invalid_time",
        })

    def test_labels_cannot_cite_another_task_or_revision(self):
        self.samples["S4"]["evidence"][0]["task_id"] = "T9"
        self.samples["S5"]["evidence"][0]["revision"] = "V0"
        report = self.replay(code=3)
        self.assertEqual(report["rejected"], {"S4": "invalid_labels", "S5": "invalid_labels"})
        self.assertEqual(report["synthetic_valid"], 8)

    def test_pass_and_mismatch_require_readings_for_the_acceptance(self):
        self.samples["S5"]["evidence"][0]["ref"] = "artifact:A2"
        self.samples["S9"]["evidence"][0].update(kind="file_exists", value=True)
        self.samples["S4"]["evidence"][0].update(kind="claim", value="V1")
        sample = self.samples["S8"]
        sample["requirements"][0].update(check="filter_equals", column="C1", expected="V1")
        sample["evidence"][0].update(kind="filter_equals", column="C2", value="V2")
        report = self.replay(code=3)
        self.assertEqual(report["rejected"], {s: "invalid_labels" for s in ("S4", "S5", "S8", "S9")})

    def test_conflicts_require_distinct_cited_readings_for_the_acceptance(self):
        first, second = self.samples["S3"]["evidence"]
        self.samples["S3"]["evidence"].append(dict(second, id="E3"))
        second["value"] = first["value"]  # The only different reading is uncited.
        for record in self.samples["S7"]["evidence"]:
            record["ref"] = "artifact:A2"
        report = self.replay(code=3)
        self.assertEqual(report["rejected"], {"S3": "invalid_labels", "S7": "invalid_labels"})

    def test_conflicts_cannot_mix_cells_or_rely_on_claims(self):
        self.samples["S3"]["requirements"][0].update(check="cell_equals", cell="B2", expected="V1")
        first, second = self.samples["S3"]["evidence"]
        first.update(kind="cell_equals", cell="B2", value="V1")
        second.update(kind="cell_equals", cell="C2", value="V2")
        for i, record in enumerate(self.samples["S7"]["evidence"]):
            record.update(kind="claim", value=f"V{i}")
        report = self.replay(code=3)
        self.assertEqual(report["rejected"], {"S3": "invalid_labels", "S7": "invalid_labels"})

    def test_different_missing_cells_are_scored_even_with_identical_supporting_refs(self):
        sample = self.samples["S2"]
        sample["requirements"][0].update(check="cell_equals", cell="B2", expected="V1")
        sample["evidence"] = [
            {"id": "E1", "revision": "V1", "ref": "artifact:A1", "kind": "file_exists", "value": True},
            {"id": "E2", "revision": "V0", "ref": "artifact:A1", "kind": "row_count", "value": 12},
        ]
        label = self.manifest["S2"]["labels"][0]
        label["refs"] = ["E1"]
        label["missing"].update(check="cell_equals", cell="C2")
        report = self.replay()
        sample = next(s for s in report["samples"] if s["sample_id"] == "S2")
        item, = sample["items"]
        self.assertEqual(item["actual"][0]["refs"], ["E1"])
        self.assertEqual(item["result"], ["fp", "fn"])

    def test_changed_reference_between_runs_rejects_even_with_equal_counts(self):
        seen = set()

        def run_check(request, labels):
            items = check(request)["items"]
            task = request["task_id"]
            if task == "T1" and task in seen:
                items[0]["refs"] = ["E2"]  # Same pass verdict, different citation.
            seen.add(task)
            return score(labels, items), 1

        with patch("pa.replay.run_check", side_effect=run_check):
            report = replay(self.root)
        self.assertEqual(report["rejected"]["S1"], "inconsistent")
        self.assertFalse({"samples", "counts", "rates"} & report.keys())

    def test_only_external_data_directories_and_no_imports_from_the_batch(self):
        with patch("pa.replay.read_request") as read:
            self.assertEqual(replay(ROOT / "examples/replay-data")["rejected"],
                             {"manifest": "invalid_manifest"})
            read.assert_not_called()
        for path in (Path("batch"), self.root / ".." / "batch"):
            with self.subTest(path=path):
                result = run_python("-m", "pa.replay", "--input", path, cwd=self.root.parent)
                self.assertEqual(result.returncode, 3, result.stderr)
                self.assertEqual(json.loads(result.stdout)["rejected"], {"manifest": "invalid_manifest"})
        for name in ("pa.py", "sitecustomize.py"):
            (self.root / name).write_text("raise SystemExit(99)", encoding="utf-8")
        self.assertTrue(self.replay()["consistent"])

    def test_frozen_identity_covers_samples_and_labels_but_excludes_timings(self):
        original = fingerprint(self.manifest, self.samples)
        self.manifest["S1"]["blind_minutes"] = 5
        label = self.manifest["S3"]["labels"][0]
        label["review_minutes"] = 1
        self.assertEqual(fingerprint(self.manifest, self.samples), original)
        with patch.dict(label, severity="low"):
            self.assertNotEqual(fingerprint(self.manifest, self.samples), original)
        self.samples["S5"]["evidence"][0]["value"] += 1
        self.assertNotEqual(fingerprint(self.manifest, self.samples), original)
