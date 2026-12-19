from .io import field


def check(request):
    task = field(request, "task_id")
    evidence = field(request, "evidence", kind=list)
    items = []
    for req in field(request, "requirements", kind=list):
        reading = evidence[0]
        delta = req["expected"] - reading["value"]
        items.append({
            "requirement": req["id"], "acceptance": req["acceptance"], "text": req["text"],
            "location": reading["ref"] + " 行数", "refs": [reading["id"]],
            "verdict": "fail" if delta else "pass",
            "reason": f"少 {delta} 行" if delta else "行数符合要求",
            "next": "请核对导出范围" if delta else "",
            "gap": "mismatch" if delta else None,
        })
    return {"task_id": task, "items": items, "status": "complete", "uncovered": []}
