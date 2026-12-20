"""Offline double replay and pooled scoring for issue #2."""

from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter_ns

from .io import external_directory, read_request
from .replay_input import SLOTS, manifest_error, sample_error

ROOT = Path(__file__).resolve().parents[1]
CHECK = """
import json, sys
from pa.check import check

report = check(json.load(sys.stdin.buffer))
if report["status"] != "complete":
    sys.exit(2)
print(json.dumps(report["items"]))
"""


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


def run_check(request, labels):
    # Only the frozen check request goes to the worker. Ignore PYTHONPATH and
    # site customizations and always load pa from the trusted source tree.
    payload = json.dumps(request).encode("ascii")
    start = perf_counter_ns()
    result = subprocess.run(
        [sys.executable, "-B", "-E", "-S", "-c", CHECK], cwd=ROOT,
        input=payload, capture_output=True, timeout=10, check=True,
    )
    ms = (perf_counter_ns() - start) / 1_000_000
    return score(labels, json.loads(result.stdout)), ms


def minutes(values):
    timed = [v for v in values if v is not None]
    return {"sum": sum(timed) if timed else None, "missing": len(values) - len(timed)}


def fingerprint(manifest, requests):
    """Manual timing may be filled in after reviewing the first report."""
    data = dict(manifest)
    for slot in requests:
        case = data[slot].copy()
        case.pop("blind_minutes", None)
        case["labels"] = [{k: v for k, v in row.items() if k != "review_minutes"}
                          for row in case["labels"]]
        data[slot] = case
    frozen = json.dumps([data, requests], sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(frozen.encode("ascii")).hexdigest()


def missing_categories(manifest):
    seen = set()
    for slot in SLOTS:
        case = manifest[slot]
        semantic = {tuple(key) for key in case.get("semantic_only", [])}
        for row in case["labels"]:
            if (row["requirement"], row["acceptance"]) in semantic:
                if row["gap"]:
                    seen.add("omission")
            else:
                seen.add(row["gap"] or row["verdict"])
    return sorted({"pass", "missing", "conflict", "omission"} - seen)


def progress(valid, synthetic, *, complete=False):
    real = 0 if synthetic else valid
    baseline = {"status": "真实基线已完成" if complete and real == len(SLOTS) else "真实基线未完成",
                "valid": real, "needed": len(SLOTS) - real}
    if synthetic:
        baseline["reason"] = "synthetic_only"
    return {"baseline": baseline, "synthetic_valid": valid if synthetic else 0}


def replay(directory, *, demo=False):
    directory = Path(directory)
    rejected = {}
    try:
        root = None if demo else external_directory(directory, ROOT)
        manifest = read_request(directory / "labels.json", root=root)
        if demo:
            if (manifest["domain"] != "personal" or manifest["sample_version"] != 1
                    or manifest["label_version"] != 2):
                raise ValueError
        else:
            reason = manifest_error(manifest)
            if reason:
                rejected["manifest"] = reason
    except (KeyError, ValueError, OSError):
        rejected["manifest"] = "invalid_manifest"
    if rejected:
        return {**progress(0, demo), "rejected": rejected}

    synthetic = demo or manifest["synthetic"]
    slots = ("S1", "S2") if demo else [s for s in SLOTS if s in manifest]
    requests = {}
    tasks = set()
    for slot in slots:
        try:
            request = read_request(directory / f"{slot}.json", root=root)
            reason = sample_error(manifest, manifest.get(slot), request, tasks, demo=demo)
        except (KeyError, TypeError, ValueError, OSError):
            reason = "invalid_sample"
        if reason:
            rejected[slot] = reason
        else:
            tasks.add(request["task_id"])
            requests[slot] = request

    if not demo and len(slots) < len(SLOTS):
        rejected["batch"] = "insufficient_samples"
    if rejected:
        return {**progress(len(requests), synthetic), "rejected": rejected}
    if not demo and (missing := missing_categories(manifest)):
        return {**progress(len(requests), synthetic), "rejected": {"batch": "missing_coverage"},
                "missing_categories": missing}

    counts = Counter()
    samples = []
    for slot, request in requests.items():
        case = manifest[slot]
        try:
            first, ms1 = run_check(request, case["labels"])
            second, ms2 = run_check(request, case["labels"])
        except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError):
            rejected[slot] = "invalid_sample"
            continue
        if first != second:
            rejected[slot] = "inconsistent"
            continue
        counts.update(first["counts"])
        samples.append({"sample_id": slot, "rule_ms": [ms1, ms2],
                        "blind_minutes": case.get("blind_minutes"), **first})

    report = progress(len(samples), synthetic, complete=not rejected)
    if rejected:
        return {**report, "rejected": rejected}
    if not demo:
        report.update(domain=manifest["domain"], project=manifest["project"],
                      fingerprint=fingerprint(manifest, requests))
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


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.argv[1:] in (["--help"], ["-h"]):
        print("python -m pa.replay --input <absolute-directory-outside-repository>")
        return 0
    if len(sys.argv) == 3 and sys.argv[1] == "--input":
        result = replay(sys.argv[2])
    else:
        result = {**progress(0, False), "rejected": {"manifest": "invalid_arguments"}}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 3 if "rejected" in result else 0


if __name__ == "__main__":
    sys.exit(main())
