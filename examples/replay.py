"""Offline replay of synthetic check cases from issue #2."""

from collections import Counter, defaultdict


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
