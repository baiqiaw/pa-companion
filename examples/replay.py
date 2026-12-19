"""Offline replay of synthetic check cases from issue #2."""

from collections import Counter, defaultdict
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter_ns

DATA = Path("examples/replay-data")


def rates(counts):
    def ratio(n, d):
        return f"{n}/{d}" if d else "不适用"

    return {
        "fp": ratio(counts["fp"], counts["fp"] + counts["tp"]),
        "fn": ratio(counts["fn"], counts["fn"] + counts["tp"]),
        "unknown": ratio(counts["unknown"], counts["total"]),
    }


def score(labels, items):
    """Compare one sample's labels and check items, with one gap per acceptance."""
    by_key = defaultdict(list)
    for item in items:
        by_key[item["requirement"], item["acceptance"]].append(item)
    keys = {(label["requirement"], label["acceptance"]) for label in labels}
    if not keys or len(keys) != len(labels) or not by_key.keys() <= keys:
        raise ValueError("invalid_labels")

    counts = Counter(tp=0, fp=0, fn=0, unknown=0, total=len(labels))
    rows = []
    for label in labels:
        actual = by_key[label["requirement"], label["acceptance"]]
        hints = {(item["gap"], frozenset(item["refs"])) for item in actual if item["gap"]}
        match = (label["gap"], frozenset(label["refs"])) in hints
        result = ["tp"] if match else []
        result.extend(["fp"] * (len(hints) - int(match)))
        if label["gap"] and not match:
            result.append("fn")
        if not hints and all(item["verdict"] == "unknown" for item in actual):
            result.append("unknown")
        counts.update(result)
        rows.append({"expected": label, "actual": actual, "result": result})
    return {"items": rows, "counts": counts, "rates": rates(counts)}


def run_check(path, labels):
    start = perf_counter_ns()
    result = subprocess.run(
        [sys.executable, "-B", "-m", "pa", "check", "--input", path, "--json"],
        capture_output=True, timeout=10, check=True,
    )
    ms = (perf_counter_ns() - start) / 1_000_000
    return score(labels, json.loads(result.stdout)["items"]), ms


def minutes(values):
    timed = [v for v in values if v is not None]
    return {"sum": sum(timed) if timed else None, "missing": len(values) - len(timed)}


def replay():
    manifest = json.loads((DATA / "labels.json").read_bytes())
    samples = []
    counts = Counter()
    for sample_id in ("S1", "S2"):
        path = DATA / f"{sample_id}.json"
        case = manifest[sample_id]
        labels = case["labels"]
        first, ms1 = run_check(path, labels)
        second, ms2 = run_check(path, labels)
        if first != second:
            raise ValueError("inconsistent")
        counts.update(first["counts"])
        samples.append({"sample_id": sample_id, "rule_ms": [ms1, ms2],
                        "blind_minutes": case["blind_minutes"], **first})
    return {
        "baseline": {"status": "真实基线未完成", "valid": 0, "needed": 10, "reason": "synthetic_only"},
        "sample_version": manifest["sample_version"], "label_version": manifest["label_version"],
        "consistent": True, "synthetic_valid": len(samples), "samples": samples,
        "counts": counts, "rates": rates(counts),
        "rule_ms": [sum(run) for run in zip(*(s["rule_ms"] for s in samples))],
        "blind_minutes": minutes([s["blind_minutes"] for s in samples]),
        "review_minutes": minutes([row["expected"]["review_minutes"]
                                   for s in samples for row in s["items"]]),
    }


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(replay(), ensure_ascii=False, indent=2))
