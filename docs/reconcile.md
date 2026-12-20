# 离线核对飞书里程碑

在仓库根目录用 Python 3.12+ 运行[合成快照](../examples/reconcile.json)。命令只读本地文件，无需凭据。结果只描述采集时刻的状态。

```powershell
python -m pa reconcile --input examples/reconcile.json
python -m pa reconcile --input examples/reconcile.json --json
```

## 回放 M7「导出上线」

按顺序修改样例的副本，每步重新运行。也可用 `python -m unittest tests.test_reconcile` 自动回放[工单 #6](planning/backlog/06.md)。

| 快照变化 | 预期提示 |
|---|---|
| 保留原样 | #42 未关。提交 a17bc92 只说明引用，需补「空数据导出」用例结果 |
| 把 `gitea.issues[1].state` 改为 `closed` | 缺本版验收记录，判据 C2 为 `unknown` |
| 在 C2 中增加 `"result": {"id":"E2","revision":"r1","passed":true}` | 两单均关闭且全部判据已满足，验收人可确认收尾 |
| 把 `feishu[0].state` 改为 `done` | 中文摘要静默，JSON 保留核对范围和证据 |
| 把 #42 改为 `reopened` | 提示飞书与 Gitea 状态冲突，请验收人复核 |

## 准备脱敏快照

快照须符合[本地输入要求](check.md#准备输入)，不接受硬链接。一份 UTF-8 JSON 只含一个 `domain`、一个 `project`，飞书与 Gitea 共用带时区的采集时间 `captured_at`。

- `feishu` 列表中仅核对 `milestone: true` 且状态为 `pending` 或 `done` 的记录，跳过普通任务和 `void` 记录。可选的 `due_window` 原样引用飞书到期窗口。
- 列表省略 `links` 或 `criteria` 时，按 `record_id` 从 `originals` 同版记录补齐。已读原记录但未填字段或填空数组，提示补填。判据保留原文，`refs` 指向本版实测 `result.id`。只有同版 `passed: false` 才表示用例失败。
- `repositories` 列出本项目允许的实例和仓库。关联和工单按 `instance`、`repo`、正整数 `number` 匹配。仅有 `{"number":42}` 时须唯一对应一个仓库，否则请补仓库名和实例。
- `gitea.complete` 表示分页是否齐全。工单状态为 `open`、`closed`、`reopened`、`denied` 或 `timeout`。无权项停止核查，不使用提交记录推断状态。

完整处理返回 `complete / 0`，允许存在失败或未知判据。应读原记录缺失或版本不符、缺页、工单缺失、无权或超时返回 `partial / 2`，`uncovered` 列出缺口。无效请求、路径越界或混域返回 `rejected / 3`，没有业务结论。
