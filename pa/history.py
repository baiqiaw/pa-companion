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


def authorized_records(request, project, as_of):
    sources = field(request, "allowed_sources", kind=list)
    if not all(isinstance(s, str) and s.strip() for s in sources):
        raise Invalid("allowed_sources 需要非空字符串列表")
    records = {}
    seen = set()
    for row in field(request, "records", kind=list):
        if field(row, "project_id", "records") != project or field(row, "source", "records") not in sources:
            continue
        if field(row, "kind", "records") not in KINDS:
            continue
        ref = field(row, "id", "records")
        if ref in seen:
            raise Invalid("授权范围内的证据编号重复")
        seen.add(ref)
        item = {k: field(row, k, "records")
                for k in ("source", "id", "kind", "topic", "author", "quote", "value")}
        item["date"] = day(row, "date")
        if item["value"] not in item["quote"]:
            raise Invalid("原文中缺少所引用的值")
        if item["date"] > as_of:
            continue
        item["state"] = "current"
        if "valid_until" in row:
            item["valid_until"] = day(row, "valid_until")
            if item["valid_until"] < as_of:
                item["state"] = "expired"
        if "supersedes" in row:
            if row.get("confirmed") is not True:
                continue
            target = field(row, "supersedes", "records")
            previous = records.get(target)
            if previous is None:
                continue
            if (previous["date"] > item["date"] or previous["kind"] != item["kind"]
                    or previous["topic"] != item["topic"]):
                raise Invalid("更正与原记录不匹配")
            previous["state"] = "superseded"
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
    groups = {}
    for item in records:
        if item["state"] == "current":
            groups.setdefault((item["kind"], item["topic"]), []).append(item)
    # A match on one disputed value must not hide competing evidence.
    for group in groups.values():
        if len({i["value"] for i in group}) > 1 and any(map(matches, group)):
            for item in group:
                item["state"] = "conflict"
    items = [i for i in records if i["state"] == "conflict"
             or ((trace or i["state"] == "current") and matches(i))]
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
