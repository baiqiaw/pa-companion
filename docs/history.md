# 查找和更正决定、承诺与收尾证据

在仓库根目录用 Python 3.12+ 查询[合成快照](../examples/history.json)。两个项目都叫「导出」，查询指定 `P7`，因此只会看到小林在 12 月 16 日答应周三交付的原话和依据 `minutes / E1`。

```powershell
python -m pa history --input examples/history.json
python -m pa history --input examples/history.json --json
```

## 回放一次改期

复制样例，在副本的 `records` 数组末尾追加以下记录，保留原来的 `E1`。每次修改后，用副本路径重跑上面的命令。

```json
{
  "project_id": "P7", "source": "handover", "id": "E4",
  "kind": "commitment", "topic": "导出交付", "date": "2026-12-18",
  "author": "小林", "quote": "向小许交付导出功能改为周五。", "value": "周五",
  "supersedes": "E1", "confirmed": true
}
```

| 副本中的设置 | 查询结果 |
|---|---|
| 按上文追加 | 当前值为周五，依据为 `handover / E4`。搜「周三」未找到 |
| 将 `query` 改为 `{"keyword": "周三", "include_history": true}` | 列出已替代的 E1 和更正它的 E4，可核对两段原话 |
| 将 E4 的 `confirmed` 改成 `false` | 不采纳这条更正，仍显示周三 |
| 删掉 E4 的 `supersedes` 和 `confirmed` | 两份独立记录冲突，周三和周五并列待确认 |
| 将 `allowed_sources` 改为 `[]` | JSON 返回空的 `items`，中文提示未找到 |

## 准备查询

只把用户选定、确认保留的脱敏记录放进受信的 UTF-8 JSON 文件。实际快照保存在仓外，按域隔离。命令读取整个输入文件，按其中的白名单筛选，无网络调用，不另存索引、片段或更正。撤销授权时更新白名单并移除不再保留的记录。旧快照或已导出的结果需自行管理。

- `version` 为 1。`domain` 选 `company` 或 `personal`，混域拒绝。根字段 `project_id` 和 `allowed_sources` 分别指定项目 ID 和获准来源 ID 列表，按原字符串精确匹配。`project_name` 只供辨认。
- `as_of` 固定本次判断日期，忽略更晚的记录。日期统一写作 `YYYY-MM-DD`。`query` 可用空对象，或填写任意组合的 `from`、`to`（记录日期，含首尾）、`keyword`（在事项、发言人或原话中匹配子串，忽略大小写）、`include_history`（布尔值，默认关闭）。
- `records` 按追加顺序排列。每条用 `project_id`、`source`、项目内唯一证据编号 `id` 定位，填写 `date`、发言人或记录者 `author`、原话片段 `quote` 和其中可逐字找到的 `value`。承诺对象、期限或取消情况请保留在原话中。没有写期限时不推定逾期。
- `kind` 仅接受明确的 `evidence`（收尾证据）、`decision`（决定）、`commitment`（承诺）进入结果。提案 `proposal` 和推测 `inference` 等其他类型跳过。分类、确认和引文真实性由提供快照的用户负责，程序无法判断原话语义。
- 同一 `kind` 下用稳定的 `topic` 标识同一事项。可选 `valid_until` 表示最后有效日。更正须另附新证据，注明 `supersedes` 和用户明确给出的 `confirmed: true`。原记录须在前、同事项同类型，且日期不晚于更正。未确认、原记录缺失、排在后面或已撤权时跳过该更正，避免展示失去依据的内容。

先按授权和判断日期处理更正、过期与冲突，再查询。默认显示有效记录 `current`。同一事项有多个不同的有效值时，只要命中其中一条，就并列展示整组 `conflict`，包括未命中日期或关键词的另一方。历史模式额外显示匹配的 `superseded` 和 `expired` 记录。命中旧记录时，一并列出截至 `as_of` 且仍获授权的后续更正，即使更正日期或原话不符合筛选条件。

## 撤销更正来源的授权

在改期样例中，将 `allowed_sources` 改为 `["minutes"]`。若快照仍保留 E4，程序仅用用户已确认的替代关系判断 E1 失效。默认查询显示未找到，历史查询仍可查看已替代的 E1。两种查询都不会展示 E4 的编号、来源或原话。

删除 E4 时，如需保留这次失效决定，可在 `records` 中将它替换为以下标记。标记只影响同项目、同类型、同事项的在先记录，须经确认，日期须在原记录日期和判断日期之间（含首尾）。

```json
{
  "invalidation": true, "project_id": "P7", "kind": "commitment",
  "topic": "导出交付", "date": "2026-12-18", "supersedes": "E1", "confirmed": true
}
```

程序不在快照外保存历史。若连替代关系也删除，程序无法判断 E1 已失效。此时请一并移除 E1，避免再次将它作为有效记录。

查询完成返回 `complete / 0`，包括未找到和冲突。无效请求、重复证据编号、值不在引文中或更正指向其他事项时返回 `rejected / 3`。可用 `python -m unittest tests.test_history` 重放[工单 #9](planning/backlog/09.md)。
