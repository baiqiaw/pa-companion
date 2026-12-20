import re

from .io import Invalid, field, summary_lines


def requirement_key(req):
    return req["id"], req.get("acceptance", req["id"])


def _validate_records(request, key):
    requirements = key == "requirements"
    records = field(request, key, kind=list)
    if requirements and not records:
        raise Invalid("requirements 不能为空")
    seen = set()
    for i, record in enumerate(records):
        path = f"{key}[{i}]"
        ident = field(record, "id", path)
        if requirements:
            field(record, "text", path)
            if "acceptance" in record:
                field(record, "acceptance", path)
            ident = requirement_key(record)
            if any(k in record and record[k] != request[k] for k in ("task_id", "revision")):
                raise Invalid(f"{path} 与任务或版本不一致")
            kind = field(record, "check", path)
            value = "expected"
            ref = record.get("ref", "artifact:export")
        else:
            field(record, "revision", path)
            if "task_id" in record:
                field(record, "task_id", path)
            kind = field(record, "kind", path)
            value = "value"
            ref = field(record, "ref", path)
        if ident in seen:
            raise Invalid(f"{path} 编号重复")
        seen.add(ident)
        if not isinstance(ref, str) or not re.fullmatch(r"artifact:[\w.-]+", ref):
            raise Invalid(f"{path}.ref 格式错误")
        if kind == "row_count":
            if field(record, value, path, int) < 0:
                raise Invalid(f"{path}.{value} 不能为负数")
        elif kind in ("cell_equals", "filter_equals"):
            field(record, "cell" if kind == "cell_equals" else "column", path)
            if not isinstance(record.get(value), str):
                raise Invalid(f"{path}.{value} 应为文本")
        elif not requirements and kind in ("claim", "file_exists"):
            field(record, value, path, bool if kind == "file_exists" else str)
        else:
            raise Invalid(f"{path} 检查或证据类型不支持")
        if ("cell" in record) != (kind == "cell_equals") or ("column" in record) != (kind == "filter_equals"):
            raise Invalid(f"{path} 检查位置不符")
    return records


def _compare(req, value):
    expected = req["expected"]
    if value == expected:
        return "pass", f"实测 {value}，符合要求", "", None
    reason = f"期望 {expected}，实测 {value}"
    if req["check"] == "row_count":
        delta = expected - value
        reason += f"，{'少' if delta > 0 else '多'} {abs(delta)} 行"
        action = "请核对导出范围"
    elif req["check"] == "filter_equals":
        action = f"请核对{req['column']}列筛选条件"
    else:
        action = f"请核对编码后重读 {req['cell']}"
    return "fail", reason, action, "mismatch"


def validate_request(request):
    field(request, "task_id")
    field(request, "revision")
    if "claim" in request:
        field(request, "claim")
    uncovered = request.get("uncovered", [])
    if not isinstance(uncovered, list) or any(not isinstance(s, str) or not s.strip() for s in uncovered):
        raise Invalid("uncovered 应为非空说明组成的数组")
    evidence = _validate_records(request, "evidence")
    return _validate_records(request, "requirements"), evidence


def check(request):
    requirements, evidence = validate_request(request)
    task, uncovered = request["task_id"], request.get("uncovered", [])
    items = []
    for req in requirements:
        requirement, acceptance = requirement_key(req)
        ref = req.get("ref", "artifact:export")
        target = f"{req['column']}列筛选条件" if "column" in req else req.get("cell", "行数")
        current = [e for e in evidence if e.get("task_id", task) == task
                   and e["revision"] == request["revision"] and e["ref"] == ref]
        readings = [e for e in current if e["kind"] == req["check"]
                    and e.get("cell") == req.get("cell") and e.get("column") == req.get("column")]
        if len({e["value"] for e in readings}) > 1:
            verdict, gap = "unknown", "conflict"
            reason = f"同版 {target} 实测值互相矛盾"
            action = f"请重新回读本版 {ref} 的 {target}"
        elif readings:
            verdict, reason, action, gap = _compare(req, readings[0]["value"])
        else:
            verdict, gap = "unknown", "missing"
            reason = f"缺少 {target} 实测值"
            action = f"请回读本版 {ref} 的 {target}"
            readings = [e for e in current if e["kind"] in ("file_exists", "claim")]
        item = {
            "requirement": requirement, "acceptance": acceptance,
            "text": req["text"], "location": f"{ref} {target}",
            "refs": [e["id"] for e in readings], "verdict": verdict, "reason": reason,
            "next": action, "gap": gap,
        }
        if gap == "missing":
            item["missing"] = {"ref": ref, "check": req["check"],
                               **{k: req[k] for k in ("cell", "column") if k in req}}
        items.append(item)
    return {
        "task_id": task, "revision": request["revision"], "items": items,
        "status": "partial" if uncovered else "complete", "uncovered": uncovered,
    }


def summary(report):
    lines = []
    for item in report["items"]:
        if item["verdict"] == "pass":
            continue
        refs = "、".join(item["refs"]) or "无"
        verdict = "不符" if item["verdict"] == "fail" else "未核实"
        lines.append(
            f"{item['requirement']}/{item['acceptance']} {item['text']}（{verdict}）"
            f"{item['reason']}，{item['next']}。位置 {item['location']}，引用 {refs}"
        )
    lines.extend(f"未查范围 {scope}" for scope in report["uncovered"])
    return summary_lines(lines)
