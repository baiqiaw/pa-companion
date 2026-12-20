"""Offline replay of synthetic check cases from issue #2."""

from collections import Counter, defaultdict
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter_ns

from pa.check import requirement_key
from pa.io import read_request

DATA = Path("examples/replay-data")


def rates(counts):
    def ratio(n, d):
        return f"{n}/{d}" if d else "不适用"

    return {
        "fp": ratio(counts["fp"], counts["fp"] + counts["tp"]),
        "fn": ratio(counts["fn"], counts["fn"] + counts["tp"]),
        "unknown": ratio(counts["unknown"], counts["total"]),
    }


def hint_key(item):
    target = item.get("missing", {}) if item["gap"] == "missing" else {}
    return item["gap"], frozenset(item["refs"]), frozenset(target.items())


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
        hints = {hint_key(item) for item in actual if item["gap"]}
        match = hint_key(label) in hints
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


def validate(case, path, tasks):
    if not isinstance(case, dict):
        return "invalid_labels"
    if case.get("synthetic") is not True:
        return "not_synthetic"
    if case.get("redacted") is not True:
        return "not_redacted"
    request = read_request(path)
    if request["domain"] != "personal":
        return "wrong_domain"
    if request["task_id"] in tasks:
        return "duplicate_task"
    if any(case[k] != request[k] for k in ("task_id", "revision")):
        return "version_mismatch"
    labels = case.get("labels")
    if not isinstance(labels, list) or not all(isinstance(row, dict) for row in labels):
        return "invalid_labels"
    keys = {requirement_key(req) for req in request["requirements"]}
    keys.update(tuple(key) for key in case.get("semantic_only", []))
    if len(labels) != len(keys) or {(r.get("requirement"), r.get("acceptance")) for r in labels} != keys:
        return "invalid_labels"
    evidence = {item["id"] for item in request["evidence"]}
    for row in labels:
        if (not row.get("severity") or row.get("verdict") not in ("pass", "fail", "unknown")
                or row.get("gap", "") not in (None, "missing", "mismatch", "conflict")
                or (row["gap"] == "missing" and not isinstance(row.get("missing"), dict))
                or not isinstance(row.get("refs"), list) or not set(row["refs"]) <= evidence
                or not (row["refs"] or row.get("missing"))):
            return "invalid_labels"
    for value in [case.get("blind_minutes"), *(row.get("review_minutes") for row in labels)]:
        if value is not None and (type(value) not in (int, float) or value < 0):
            return "invalid_time"


def replay():
    report = {
        "baseline": {"status": "真实基线未完成", "valid": 0, "needed": 10, "reason": "synthetic_only"},
        "synthetic_valid": 0,
    }
    try:
        manifest = read_request(DATA / "labels.json")
        if manifest["domain"] != "personal" or manifest["sample_version"] != 1 or manifest["label_version"] != 2:
            raise ValueError
    except (KeyError, TypeError, ValueError, OSError):
        return {**report, "rejected": {"manifest": "invalid_manifest"}}
    rejected = {}
    tasks = set()
    samples = []
    counts = Counter()
    for sample_id in ("S1", "S2"):
        path = DATA / f"{sample_id}.json"
        try:
            case = manifest.get(sample_id)
            reason = validate(case, path, tasks)
            if reason:
                rejected[sample_id] = reason
                continue
            labels = case["labels"]
            first, ms1 = run_check(path, labels)
            second, ms2 = run_check(path, labels)
        except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError):
            rejected[sample_id] = "invalid_sample"
            continue
        if first != second:
            rejected[sample_id] = "inconsistent"
            continue
        counts.update(first["counts"])
        tasks.add(case["task_id"])
        samples.append({"sample_id": sample_id, "rule_ms": [ms1, ms2],
                        "blind_minutes": case.get("blind_minutes"), **first})
    report["synthetic_valid"] = len(samples)
    if rejected:
        return {**report, "rejected": rejected}
    return {
        **report,
        "sample_version": manifest["sample_version"], "label_version": manifest["label_version"],
        "consistent": True, "samples": samples,
        "counts": counts, "rates": rates(counts),
        "rule_ms": [sum(run) for run in zip(*(s["rule_ms"] for s in samples))],
        "blind_minutes": minutes([s["blind_minutes"] for s in samples]),
        "review_minutes": minutes([row["expected"].get("review_minutes")
                                   for s in samples for row in s["items"]]),
    }


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    result = replay()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    sys.exit(3 if "rejected" in result else 0)
