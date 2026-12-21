"""Look up user-selected, locally retained evidence."""

from datetime import date

from .io import Invalid, field, summary_lines

KINDS = {"commitment": "承诺", "decision": "决定", "evidence": "收尾证据"}
STATES = {"current": "有效", "superseded": "已替代", "conflict": "冲突待确认", "expired": "已过期"}


def day(obj, key):
    value = field(obj, key)
    try:
        if date.fromisoformat(value).isoformat() == value:
            return value
    except ValueError:
        pass
    raise Invalid(f"{key} 需要 YYYY-MM-DD 日期")


def read_record(row, as_of):
    item = {k: field(row, k, "records")
            for k in ("source", "id", "kind", "topic", "author", "quote", "value")}
    item["date"] = day(row, "date")
    if item["value"] not in item["quote"]:
        raise Invalid("原文中缺少所引用的值")
    if item["date"] > as_of:
        return None
    item["state"] = "current"
    if "valid_until" in row:
        item["valid_until"] = day(row, "valid_until")
        if item["valid_until"] < as_of:
            item["state"] = "expired"
    return item


def apply_correction(row, records, as_of):
    if row.get("confirmed") is not True:
        return None
    previous = records.get(field(row, "supersedes", "records"))
    if previous is None:
        return None
    effective = day(row, "date")
    if effective > as_of:
        return None
    if (previous["date"] > effective or previous["kind"] != row.get("kind")
            or previous["topic"] != row.get("topic")):
        raise Invalid("更正与原记录不匹配")
    previous["state"] = "superseded"
    return previous["id"]


def authorized_records(request, project, as_of):
    sources = field(request, "allowed_sources", kind=list)
    if not all(isinstance(s, str) and s.strip() for s in sources):
        raise Invalid("allowed_sources 需要非空字符串列表")
    records = {}
    seen = set()
    for row in field(request, "records", kind=list):
        if field(row, "project_id", "records") != project:
            continue
        if row.get("invalidation") is True or field(row, "source", "records") not in sources:
            # Only a retained user confirmation can retire an earlier record.
            # Do not parse the revoked quote or add it to the result set.
            try:
                apply_correction(row, records, as_of)
            except Invalid:
                pass
            continue
        if field(row, "kind", "records") not in KINDS:
            continue
        ref = field(row, "id", "records")
        if ref in seen:
            raise Invalid("授权范围内的证据编号重复")
        seen.add(ref)
        item = read_record(row, as_of)
        if item is None:
            continue
        if "supersedes" in row:
            target = apply_correction(row, records, as_of)
            if target is None:
                continue
            item["supersedes"] = target
        records[item["id"]] = item
    return records.values()


def history(request):
    project = field(request, "project_id")
    as_of = day(request, "as_of")
    query = field(request, "query", kind=dict)
    if query.keys() - {"from", "to", "keyword", "include_history"}:
        raise Invalid("query 包含不支持的字段")
    start = day(query, "from") if "from" in query else ""
    end = day(query, "to") if "to" in query else as_of
    if start > end:
        raise Invalid("查询起点晚于终点")
    keyword = field(query, "keyword").casefold() if "keyword" in query else ""
    trace = field(query, "include_history", kind=bool) if "include_history" in query else False

    def matches(item):
        return start <= item["date"] <= end and any(
            keyword in item[k].casefold() for k in ("topic", "author", "quote")
        )

    records = authorized_records(request, project, as_of)
    selected = set()
    groups = {}
    for item in records:
        # Corrections follow their targets in snapshot order. In history mode
        # a match includes its authorized successors, even outside the filter.
        follows_match = trace and item.get("supersedes") in selected
        if follows_match or ((trace or item["state"] == "current") and matches(item)):
            selected.add(item["id"])
        if item["state"] == "current":
            groups.setdefault((item["kind"], item["topic"]), []).append(item)
    # A match on one disputed value must not hide competing evidence.
    for group in groups.values():
        if len({i["value"] for i in group}) > 1 and any(i["id"] in selected for i in group):
            for item in group:
                item["state"] = "conflict"
    items = [i for i in records if i["state"] == "conflict" or i["id"] in selected]
    return {"status": "complete", "project_id": project, "as_of": as_of, "items": items}


def summary(report):
    lines = [f"项目 {report['project_id']} · 截至 {report['as_of']}"]
    if not report["items"]:
        lines.append("未找到符合条件的记录")
    lines.extend(
        f"{STATES[item['state']]} · {item['date']} · {item['author']} · {KINDS[item['kind']]} · "
        f"{item['topic']} · {item['value']}「{item['quote']}」"
        f" [{item['source']} / {item['id']}]"
        + (f" 有效至 {item['valid_until']}" if "valid_until" in item else "")
        + (f" 更正 {item['supersedes']}" if "supersedes" in item else "")
        for item in report["items"]
    )
    return summary_lines(lines)
