"""Create a synthetic ten-task batch for python -m pa.replay."""

import argparse
import json
from pathlib import Path


def generate(directory: Path):
    repository = Path(__file__).resolve().parents[1]
    if (not directory.is_absolute() or directory.drive.startswith("\\\\")
            or ".." in directory.parts or directory.resolve().is_relative_to(repository)):
        raise ValueError("Choose a new absolute directory outside the repository.")
    directory.mkdir()
    batch = {"version": 1, "domain": "personal", "project": "P1"}
    manifest = {**batch, "synthetic": True, "approved": True, "frozen": True,
                "sample_version": 1, "label_version": 2}
    for i in range(1, 11):
        task = {"task_id": f"T{i}", "revision": "V1"}
        rows = 10 + i
        verdict, gap, readings = [
            ("pass", None, [rows]),
            ("unknown", "missing", []),
            ("unknown", "conflict", [rows, rows - 1]),
            ("fail", "mismatch", [rows - 1]),
        ][(i - 1) % 4]
        target = {"ref": "artifact:A1", "check": "row_count"}
        evidence = [{"id": f"E{n}", "revision": task["revision"], "ref": target["ref"],
                     "kind": "row_count", "value": value}
                    for n, value in enumerate(readings, 1)]
        request = {**batch, **task, "evidence": evidence, "requirements": [
            {**target, "id": "Q1", "acceptance": "R1", "text": f"D{i}", "expected": rows}
        ]}
        label = {"requirement": "Q1", "acceptance": "R1", "verdict": verdict, "gap": gap,
                 "refs": [e["id"] for e in evidence], "severity": "high" if gap else "none",
                 "review_minutes": None}
        if gap == "missing":
            label["missing"] = target
        case = {**task, "synthetic": True, "redacted": True, "closed": True, "blind": True,
                "blind_minutes": None, "labels": [label]}
        if i == 1:
            # D1 also requires preserving the filter, omitted from the explicit checks.
            case["semantic_only"] = [["Q1", "R2"]]
            case["labels"].append({
                "requirement": "Q1", "acceptance": "R2", "verdict": "unknown", "gap": "missing",
                "refs": ["E1"], "severity": "high", "review_minutes": None,
                "missing": {"ref": "artifact:A1", "check": "filter_equals", "column": "C1"},
            })
        manifest[f"S{i}"] = case
        (directory / f"S{i}.json").write_text(json.dumps(request, indent=2), encoding="utf-8")
    (directory / "labels.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    try:
        generate(parser.parse_args().directory)
    except (OSError, ValueError):
        parser.error("Choose a new absolute directory outside the repository with a writable parent.")
