import unittest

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
