"""Acceptance and privacy checks for frozen issue #2 replay batches."""

import re

from .check import requirement_key, validate_request

SLOTS = tuple(f"S{i}" for i in range(1, 11))
HEADER = {"version", "domain", "project", "sample_version", "label_version",
          "approved", "frozen", "synthetic"}
CASE = {"synthetic", "redacted", "task_id", "revision", "semantic_only",
        "blind_minutes", "labels", "closed", "blind"}
LABEL = {"requirement", "acceptance", "verdict", "gap", "refs", "severity",
         "missing", "review_minutes"}
REQUEST = {"version", "domain", "project", "task_id", "revision", "requirements", "evidence"}
RECORD = {"id", "task_id", "revision", "ref", "cell", "column"}


def code(value):
    return isinstance(value, str) and re.fullmatch(r"[A-Z][0-9]{1,6}", value)


def manifest_error(manifest):
    if (manifest.keys() - HEADER - set(SLOTS) or not code(manifest.get("project"))
            or type(manifest.get("synthetic")) is not bool
            or any(type(manifest.get(k)) is not int or manifest[k] < 1
                   for k in ("sample_version", "label_version"))):
        return "invalid_manifest"
    if manifest.get("approved") is not True:
        return "not_approved"
    if manifest.get("frozen") is not True:
        return "not_frozen"


def safe_fields(record):
    for key in ("id", "task_id", "acceptance", "text", "column"):
        if key in record and not code(record[key]):
            return False
    if "revision" in record and not re.fullmatch(r"[A-Zv][0-9]{1,6}", record["revision"]):
        return False
    if "ref" in record and not re.fullmatch(r"artifact:(export|[A-Z][0-9]{1,6})", record["ref"]):
        return False
    if "cell" in record and not re.fullmatch(r"[A-Z]{1,3}[1-9][0-9]{0,6}", record["cell"]):
        return False
    return all(not isinstance(record.get(k), str) or code(record[k]) for k in ("expected", "value"))


def redacted(request, requirements, evidence):
    if request.keys() - REQUEST or not safe_fields(request):
        return False
    for records, extra in ((requirements, {"acceptance", "text", "check", "expected"}),
                           (evidence, {"kind", "value"})):
        if any(r.keys() - RECORD - extra or not safe_fields(r) for r in records):
            return False
    return True


def valid_target(target, semantic):
    if not isinstance(target, dict) or "ref" not in target:
        return False
    fields = {"row_count": set(), "cell_equals": {"cell"}, "filter_equals": {"column"}}
    positions = fields.get(target.get("check"))
    if positions is None:
        return False
    given = target.keys() - {"ref", "check"}
    # An omitted semantic requirement may not have specified a location.
    return (given == positions or (semantic and not given)) and safe_fields(target)


def reading_target(record):
    return (record.get("ref", "artifact:export"), record.get("check", record.get("kind")),
            record.get("cell"), record.get("column"))


def valid_label(row, evidence, requirement):
    if not isinstance(row, dict) or row.keys() - LABEL:
        return False
    gap = row.get("gap", "")
    verdicts = {None: ("pass", "unknown"), "missing": ("unknown",),
                "conflict": ("unknown",), "mismatch": ("fail",)}
    if row.get("verdict") not in verdicts.get(gap, ()):
        return False
    severity = row.get("severity")
    if severity not in ("none", "low", "medium", "high") or (severity == "none") != (gap is None):
        return False
    refs = row.get("refs")
    if not isinstance(refs, list) or len(set(refs)) != len(refs) or not set(refs) <= evidence.keys():
        return False
    if gap == "missing":
        return valid_target(row.get("missing"), requirement is None)
    if "missing" in row or not refs:
        return False
    readings = [evidence[ref] for ref in refs]
    if gap == "conflict":
        if len({e["value"] for e in readings}) < 2:
            return False
        # A semantic-only conflict must still concern one measured target.
        if requirement is None:
            requirement = readings[0]
            if requirement["kind"] not in ("row_count", "cell_equals", "filter_equals"):
                return False
    elif requirement is None or row["verdict"] == "unknown":
        return True
    target = reading_target(requirement)
    return all(reading_target(e) == target for e in readings)


def labels_error(case, requirements, evidence):
    try:
        explicit = {requirement_key(req): req for req in requirements}
        keys = explicit.keys()
        semantic = set()
        extra = case.get("semantic_only", [])
        if not isinstance(extra, list):
            return "invalid_labels"
        for pair in extra:
            if not isinstance(pair, list) or len(pair) != 2 or not all(map(code, pair)):
                return "invalid_labels"
            semantic.add(tuple(pair))
        if len(semantic) != len(extra) or semantic & keys:
            return "invalid_labels"
        labels = case.get("labels")
        if not isinstance(labels, list) or len(labels) != len(keys | semantic):
            return "invalid_labels"
        remaining = keys | semantic
        current = {e["id"]: e for e in evidence if e["revision"] == case["revision"]
                   and e.get("task_id", case["task_id"]) == case["task_id"]}
        for row in labels:
            key = row["requirement"], row["acceptance"]
            if key not in remaining or not valid_label(row, current, explicit.get(key)):
                return "invalid_labels"
            remaining.remove(key)
    except (KeyError, TypeError):
        return "invalid_labels"
    for value in [case.get("blind_minutes"), *(r.get("review_minutes") for r in labels)]:
        if value is not None and (type(value) not in (int, float) or not 0 <= value <= 1e300):
            return "invalid_time"


def sample_error(manifest, case, request, tasks, *, demo):
    if not isinstance(case, dict):
        return "invalid_labels"
    if demo:
        if case.get("synthetic") is not True:
            return "not_synthetic"
    else:
        if case.get("synthetic") is not manifest["synthetic"]:
            return "mixed_source"
        if case.get("closed") is not True:
            return "not_closed"
        if case.get("blind") is not True:
            return "not_blind"
        if request.get("project") != manifest["project"]:
            return "wrong_project"
    if case.get("redacted") is not True:
        return "not_redacted"
    if request["domain"] != manifest["domain"]:
        return "wrong_domain"
    if request["task_id"] in tasks:
        return "duplicate_task"
    if any(case.get(k) != request[k] for k in ("task_id", "revision")):
        return "version_mismatch"
    requirements, evidence = validate_request(request)
    if not demo and (case.keys() - CASE or not redacted(request, requirements, evidence)):
        return "not_redacted"
    return labels_error(case, requirements, evidence)
