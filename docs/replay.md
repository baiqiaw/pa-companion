# 离线回放收尾核验

**真实基线未完成。** [工单 02](planning/backlog/02.md) 要求同一项目十个不同的已结束任务。当前获准的真实样本为 0，待补 10 例。合成样本只用于联调，不计入真实基线。

## 运行十例合成演示

在项目根目录用 Python 3.12+ 和 PowerShell 运行。第一条 Python 命令在仓外新建目录，写入十份合成请求和一份标注。第二条只读该目录，向标准输出写一份 JSON。

```powershell
$batch = Join-Path ([IO.Path]::GetTempPath()) ('pa-demo-' + [guid]::NewGuid())
python -m examples.replay_demo "$batch"
python -m pa.replay --input "$batch"
```

预期 `consistent=true`、`synthetic_valid=10`，11 项中命中 7 次，误报 0/7、漏报 1/8、无法判断 1/11。S1 的 Q1/R1 行数正确，但原要求还包括保留筛选。Q1/R2 只在盲标中列出，规则未识别，计漏报和无法判断各一次。演示中的授权和盲标均为模拟，人工时间全部缺测。

快速检查可运行 `python -m examples.replay`，只回放仓内的 [S1](../examples/replay-data/S1.json) 和 [S2](../examples/replay-data/S2.json)。这两例命中 3 次，误报 0/3、漏报 1/4、无法判断 1/5。

## 准备获准的真实批次

1. **脱敏并隔离。** 个人与公司材料、标注和报告分目录留在本机仓外。仅使用受信的本机绝对路径，避开链接与重解析点。逐例去掉身份、凭据、私有地址和业务原文，保留稳定代号及必要比较值。程序可检查格式，授权、脱敏和盲标过程仍需人工确认。
2. **先盲标。** 只给标注者看收尾当时的脱敏材料，隐藏后续追问、修复记录及规则输出。按样本、需求、验收项逐项记录预期，另计每例盲标分钟数。整批的显式验收项要覆盖通过、缺证和同版证据矛盾，另需至少一项只从语义识别的有效缺口。
3. **冻结再运行。** 固定样本和标注版本，将 `frozen` 设为 `true`。让 `$batch` 指向该目录，仅运行 `python -m pa.replay --input "$batch"`。规则子进程只收到样本。保留代码提交号、版本和报告中的 `fingerprint` 以便复现。变更样本或结论需另存新版本并重新冻结。
4. **逐项复查。** 对照结果和证据，补录每项 `review_minutes` 后重跑。仅补时间不改变指纹。完整报告只留在同域本机，日志只留脱敏代号、原因码和计数，避免将标准输出同步到共享终端或 CI。

### 文件约定

每批使用独立目录，按[生成示例](../examples/replay_demo.py)的结构准备 UTF-8 JSON。真实批次须独立采集，不能改写演示的合成标记充数。

- `S1.json` 至 `S10.json` 各是一份[收尾请求](check.md)，另填同一 `project`，省略顶层的 `claim` 和 `uncovered`。编号、需求 `text`、列名及文本比较值用一个大写字母加 1–6 位数字，如 `P1`、`T1`、`D1`、`V1`。保留必要的行数和单元格坐标。工件用 `artifact:A1` 等代号或 `artifact:export`。不要加入标注或额外说明。
- `labels.json` 顶层填 `version: 1`、同一 `domain` 和 `project`、正整数 `sample_version` 与 `label_version`、`approved: true`、`frozen: true`、`synthetic`（真实为 `false`）及 `S1` 至 `S10` 十个对象。
- 每例填与请求一致的 `task_id`、`revision`，与整批一致的 `synthetic`，另填 `closed: true`、`redacted: true`、`blind: true`、`blind_minutes` 和 `labels`。仅从语义识别的验收项另列在 `semantic_only`，如 `[["Q1","R2"]]`，仍需在 `labels` 中标注。
- `labels` 每项对应唯一的 `requirement`、`acceptance`，填 `verdict`、`gap`、证据编号数组 `refs`、`severity` 和 `review_minutes`。无缺口时 `gap` 填 `null`，严重性填 `none`。有缺口时严重性选 `low`、`medium` 或 `high`。
- `refs` 只能引用本任务本版的证据。缺证时可留空数组或引用旁证，用 `missing` 对象标明 `ref`、`check` 和对应的 `cell` 或 `column`。
- 显式验收项标为通过、不符或冲突时，所引读数须与该项的工件、检查类型和位置一致。冲突须引用同一目标至少两个不同的实测值。`claim` 和 `file_exists` 只能作旁证。引用不合规时拒绝该例，原因码为 `invalid_labels`。程序不按规则改写人工结论。

## 如何读报告

退出码 **0** 表示两轮逐项结果和计数一致。按 `sample_id`、`requirement`、`acceptance` 对照 `expected`、`actual` 和 `result`。两轮只展示一份结果。

- 同一项的相同提示去重后，按缺口、引用集合和缺证目标匹配。要求回读 B2 却提示 C2，计一次误报和一次漏报。没有输出或只有未指出缺口的 `unknown` 时计无法判断，有盲标缺口仍计漏报。
- 跨例先加总，再算误报 `FP/(TP+FP)`、漏报 `FN/(TP+FN)` 和无法判断 `unknown/total`。分母为零显示“不适用”。[工单手算例](planning/backlog/02.md)刻意加入重复提示和错误引用，预期为 1/2、2/3、1/4。
- `rule_ms` 按轮列出每例从规则进程启动到输出结束的毫秒数及跨例合计。两轮耗时可以不同。盲标与复查分钟数分别求和，未计时用 `null`，实测为零才填 0。`missing` 统计缺测数，全部缺测时 `sum` 为 `null`。

退出码 **3** 表示拒绝完整报告。先看 `rejected` 定位原因，如任务重复、缺标、未脱敏、混用来源、覆盖不足或两轮不一致。再看 `baseline.valid` 和 `baseline.needed` 确认真实有效例数与待补例数，合成有效例数另看 `synthetic_valid`。

十例均有效但四类覆盖不足时，`rejected.batch` 为 `missing_coverage`，顶层 `missing_categories` 列出缺少的类别（`pass`、`missing`、`conflict` 或 `omission`）。
