"""Compare one project's Feishu milestones with a local Gitea snapshot."""

from datetime import date, datetime

from .io import Invalid, field, summary_lines


def records(obj, key, path=""):
    for row in field(obj, key, path, list):
        if not isinstance(row, dict):
            raise Invalid(f"{key} 需要对象列表")
        yield row


def index(rows, key, path):
    result = {}
    for row in rows:
        identity = key(row)
        if identity in result:
            raise Invalid(f"{path} 标识重复")
        result[identity] = row
    return result


def repository(row):
    instance, repo = field(row, "instance"), field(row, "repo")
    if "/" in instance or ":" in repo:
        raise Invalid("仓库标识无效")
    return instance, repo


def number(issue):
    value = field(issue, "number", kind=int)
    if value <= 0:
        raise Invalid("工单编号无效")
    return value


def issue_key(issue):
    return (*repository(issue), number(issue))


def assess(criterion, revision):
    item = {"id": criterion["id"], "text": field(criterion, "text", "criteria"),
            "verdict": "unknown", "refs": []}
    if "result" in criterion:
        result = field(criterion, "result", "criteria", dict)
        ref = field(result, "id", "result")
        passed = field(result, "passed", "result", bool)
        if field(result, "revision", "result") == revision:
            item.update(verdict="pass" if passed else "fail", refs=[ref])
    return item


def issue_name(issue):
    return f"{issue['instance']}/{issue['repo']}#{issue['number']}"


def decision(row, linked, criteria, gaps):
    opened = [issue_name(i) for i in linked if i["state"] in ("open", "reopened")]
    missing = [c["text"] for c in criteria if c["verdict"] == "unknown"]
    if opened and row["state"] == "done":
        return "fail", "飞书已完成，与 " + "、".join(opened) + " 开放状态冲突", "请验收人复核"
    failed = [c["text"] for c in criteria if c["verdict"] == "fail"]
    if failed:
        return "fail", "、".join(failed) + " 验收失败", "请修复后复验"
    if opened:
        return "unknown", "、".join(opened) + " 未关", "请执行者补用例结果" if missing else "请执行者核实工单状态"
    if missing:
        return "unknown", "、".join(missing) + " 缺证", "请补验收记录"
    ambiguous = [f"#{i['number']}" for i in linked if i["state"] == "ambiguous"]
    if ambiguous:
        return "unknown", "、".join(ambiguous) + " 关联不明", "请补仓库名与实例"
    if gaps:
        return "unknown", "部分来源未核实", "请核对已获授权的快照"
    if not linked or not criteria:
        return "unknown", "", ""
    return "pass", "关联工单均已关闭，判据均已满足", "" if row["state"] == "done" else "验收人可确认收尾"


UNREAD = {"denied": "无权读取", "timeout": "读取超时", "absent": "未提供状态"}


def resolve(link, repositories, issues, gaps):
    ticket = number(link)
    if "instance" not in link and "repo" not in link:
        if len(repositories) != 1:
            return {"number": ticket, "state": "ambiguous"}
        instance, repo = next(iter(repositories))
    else:
        instance, repo = repository(link)
        if (instance, repo) not in repositories:
            raise Invalid("关联超出项目仓库范围")
    link = {"instance": instance, "repo": repo, "number": ticket}
    issue = issues.get((instance, repo, ticket))
    state = issue["state"] if issue else "absent"
    if state in UNREAD:
        gaps.append(f"Gitea {issue_name(link)} {UNREAD[state]}")
        return {**link, "state": state}
    commits = issue.get("commits", [])
    if not isinstance(commits, list) or not all(isinstance(c, str) and c.strip() for c in commits):
        raise Invalid("commits 格式错误")
    return {**link, "state": state, "commits": commits}


def reconcile(request):
    captured = field(request, "captured_at")
    try:
        if datetime.fromisoformat(captured).tzinfo is None:
            raise ValueError
    except ValueError:
        raise Invalid("captured_at 需要带时区的时间") from None
    project = field(request, "project")
    repositories = index(records(request, "repositories"), repository, "repositories")
    originals = {}
    if "originals" in request:
        originals = index(records(request, "originals"), lambda r: field(r, "record_id"), "originals")
    gitea = field(request, "gitea", kind=dict)
    complete = field(gitea, "complete", "gitea", bool)
    issues = index(records(gitea, "issues", "gitea"), issue_key, "issues")
    for (instance, repo, _), issue in issues.items():
        if (instance, repo) not in repositories:
            raise Invalid("工单超出项目仓库范围")
        if field(issue, "state") not in ("open", "closed", "reopened", "denied", "timeout"):
            raise Invalid("工单状态无效")
    rows = index(records(request, "feishu"), lambda r: field(r, "record_id"), "feishu")
    items = []
    uncovered = []
    for row in rows.values():
        if not field(row, "milestone", "feishu", bool) or row.get("state") == "void":
            continue
        if field(row, "state", "feishu") not in ("pending", "done"):
            raise Invalid("飞书状态无效")
        field(row, "title", "feishu")
        revision = field(row, "revision", "feishu")
        try:
            date.fromisoformat(field(row, "due", "feishu"))
        except ValueError:
            raise Invalid("飞书 due 日期无效") from None
        due_window = field(row, "due_window", "feishu") if "due_window" in row else ""
        gaps = []
        detail = row
        if "links" not in row or "criteria" not in row:
            original = originals.get(row["record_id"])
            if not original:
                gaps.append("飞书原记录缺失")
            elif field(original, "revision", "originals") != revision:
                gaps.append("飞书原记录版本不符")
            else:
                detail = {"links": [], "criteria": [], **original, **row}
        if detail.get("links") and not complete:
            gaps.append("Gitea 工单列表缺页")
        # Only a field seen on the list or checked against its original can be empty.
        empty = [label for key, label in (("links", "关联工单"), ("criteria", "完成判据"))
                 if detail.get(key) == []]
        detail = {"links": [], "criteria": [], **detail}
        linked = [resolve(link, repositories, issues, gaps) for link in records(detail, "links")]
        cases = index(records(detail, "criteria"), lambda c: field(c, "id"), "criteria")
        criteria = [assess(c, revision) for c in cases.values()]
        verdict, reason, action = decision(row, linked, criteria, gaps)
        if empty:
            fields = "和".join(empty)
            reason = "，".join(filter(None, [reason, f"未填{fields}"]))
            action = "，".join(filter(None, [action, f"请补填{fields}"]))
        uncovered.extend(f"{row['record_id']} {gap}" for gap in gaps)
        items.append({
            "record_id": row["record_id"], "revision": revision, "state": row["state"],
            "title": row["title"], "due": row["due"], "due_window": due_window,
            "issues": linked, "criteria": criteria,
            "verdict": verdict, "reason": reason, "next": action,
        })
    return {"project": project, "captured_at": captured, "status": "partial" if uncovered else "complete",
            "items": items, "uncovered": uncovered}


def summary(report):
    lines = []
    for item in report["items"]:
        if not item["next"]:
            continue
        state = "已完成" if item["state"] == "done" else "未完成"
        due = item["due_window"] or "到期日"
        lines.append(f"飞书 {item['record_id']}「{item['title']}」{item['revision']} {state}，"
                     f"{due}（{item['due']}），采集于 {report['captured_at']}")
        for issue in item["issues"]:
            if issue["state"] == "ambiguous":
                lines.append(f"Gitea #{issue['number']} 关联不明")
                continue
            label = {"open": "开放", "closed": "关闭", "reopened": "重开", **UNREAD}[issue["state"]]
            commits = "、".join(issue.get("commits", []))
            lines.append(f"Gitea {issue_name(issue)} {label}" + (f"（提交 {commits}）" if commits else ""))
        for criterion in item["criteria"]:
            refs = "、".join(criterion["refs"]) or "无本版记录"
            lines.append(f"{criterion['id']}「{criterion['text']}」{criterion['verdict']}（{refs}）")
        lines.append(f"{item['reason']}。{item['next']}。")
    lines.extend(f"未查：{gap}" for gap in report["uncovered"])
    return summary_lines(lines)
