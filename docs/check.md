# 离线检查导出证据

[返回总览](../README.md) · [示例请求](../examples/check.json) · [工单验收](planning/backlog/01.md)

用 Python 3.12 及以上版本在项目根目录运行下列命令。第一条只显示待处理事项，第二条输出完整 JSON。示例中 R1 少 2 行，R2 通过，R3 只有文件存在记录，需回读状态列筛选条件。

```sh
python -m pa check --input examples/check.json
python -m pa check --input examples/check.json --json
```

## 准备输入

将同一域的数据放在受信的本机目录，从该目录运行命令。仅接受当前目录及其子目录中的 UTF-8 JSON 普通文件。不要使用 `..`、硬链接、符号链接、联接点或其他重解析点。工具只读这份请求，不打开工件、不执行证据里的命令。

- 顶层填 `version: 1`、`domain`（`personal` 或 `company`）、`task_id`、交付版本 `revision`。记录沿用顶层域和任务，混域会拒绝整份输入。可用 `claim` 填写交付声明。
- `requirements` 逐项填写需求编号 `id`、验收编号 `acceptance`（省略时沿用 `id`）、原文 `text`、工件代号 `ref`（默认 `artifact:export`）、规则 `check` 和期望值 `expected`。编号组合必须唯一。同一需求的多项验收共用需求编号。每张表使用独立工件代号，`artifact:` 后接字母、数字、点、下划线或短横线。
- `evidence` 无证据时填 `[]`。每条填写唯一 `id`、实测版本 `revision`、`ref`、`kind` 和 `value`。只比较任务、版本、工件、检查类型和位置均相同的读数。仅有 `file_exists`（布尔值）或 `claim`（文本）时可引用其编号，仍缺实测值。
- 若某个来源应读却不可用，在 `uncovered` 字符串数组中逐条填写范围和原因，如 `["附件快照缺页"]`。单纯缺少一条读数时无需填写。

| check 与实测 kind | 双方还需填写 | 值的类型 |
|---|---|---|
| `row_count` | 无 | 非负整数 |
| `cell_equals` | `cell`，如 `B2` | 文本 |
| `filter_equals` | `column`，如 `状态` | 文本 |

## 读报告

缺少读数时，`missing` 对象标明需要回读的 `ref`、`check` 和相应的 `cell` 或 `column`。

`items` 按输入顺序列出 `requirement`、`acceptance`、`text`、位置 `location`、证据编号 `refs`、判定 `verdict`、理由 `reason` 和核查动作 `next`。沿编号回查原始记录。完全相同为 `pass`，实测不符为 `fail`（`gap=mismatch`），缺少读数或同版读数相互冲突为 `unknown`（`missing` 或 `conflict`）。不从原文推断额外验收项。

退出码只表示处理情况。完整处理返回 `complete / 0`，含未查范围时返回 `partial / 2` 并保留已核实结果。输入损坏、版本不支持或越界返回 `rejected / 3`，不含业务结论。诊断写到标准错误流。
