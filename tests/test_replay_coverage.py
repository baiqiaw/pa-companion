"""Coverage diagnostics for otherwise valid synthetic batches."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from examples.replay_demo import generate
from pa.replay import replay
from tests.cli import run_python


class ReplayCoverage(unittest.TestCase):
    def test_missing_categories_reject_before_running_rules(self):
        root = Path(self.enterContext(TemporaryDirectory(prefix="PRIVATE-"))) / "batch"
        generate(root)
        path = root / "labels.json"
        manifest = json.loads(path.read_bytes())
        del manifest["S1"]["semantic_only"], manifest["S1"]["labels"][-1]
        for expected in (["omission"], ["conflict", "omission"]):
            with self.subTest(expected=expected):
                if "conflict" in expected:
                    for slot in ("S3", "S7"):
                        manifest[slot]["labels"] = manifest["S5"]["labels"]
                path.write_text(json.dumps(manifest), encoding="utf-8")
                with patch("pa.replay.run_check") as run:
                    report = replay(root)
                    run.assert_not_called()
                self.assertEqual(set(report), {"baseline", "synthetic_valid", "rejected", "missing_categories"})
                self.assertEqual(report["synthetic_valid"], 10)
                self.assertEqual(report["rejected"], {"batch": "missing_coverage"})
                self.assertEqual(report["missing_categories"], expected)
                result = run_python("-m", "pa.replay", "--input", root)
                self.assertEqual(result.returncode, 3, result.stderr)
                self.assertNotIn("PRIVATE", result.stdout + result.stderr)
                self.assertEqual(json.loads(result.stdout), report)
