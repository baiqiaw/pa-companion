# 合成收尾回放

**真实基线未完成。** [工单 02](planning/backlog/02.md) 需要同一项目十个不同的已结束任务。当前获准的真实样本为 0，待补 10 例。以下两例只用于离线联调。请勿将真实材料或报告放入仓库。

在项目根目录用 Python 3.12+ 运行，无需联网或安装依赖。

```powershell
python -m examples.replay
python -m unittest tests.test_replay
```

脚本只处理固定的 [S1](../examples/replay-data/S1.json) 和 [S2](../examples/replay-data/S2.json)。每例各启动两次 `python -m pa check --input <样本文件> --json`。独立的 [标注文件](../examples/replay-data/labels.json) 仅供复算，保留样本版本、标注版本、严重性和人工计时。复现时使用同一 Git 提交，修改样本或标注需同步更新相应版本。

## 如何读报告

标注第 2 版用 `missing` 对象描述缺失的读数。按工件 `ref`、规则 `check` 和原要求明确的位置（`cell` 或 `column`）精确匹配。即使引用同一份文件存在记录，要求回读 B2 却提示回读 C2 也计一次误报和一次漏报。

按 `sample_id`、`requirement`、`acceptance` 查看 `expected`、`actual` 与 `result`。每项最多标一个缺口。同一项中缺口与引用集合相同的提示只计一次。两次逐项结果与计数一致时仅展示一份，`rule_ms` 按轮分别列出进程启动至结束耗时和跨例合计。人工核对 `review_minutes` 与盲标 `blind_minutes` 分开汇总，`missing` 为缺测数，全部缺测时 `sum` 为 `null`。

| 样本 | 可检查的结果 |
|---|---|
| S1 | R1 行数通过。R2 缺 B2 回读、R3 标题不符各命中一次。R4 保留筛选仅列在标注中，计漏报和无法判断各一次 |
| S2 | 两条同版行数回读矛盾，规则明确指出冲突，计命中一次 |

合计命中 3，误报 0/3，漏报 1/4，无法判断 1/5。分母为零时显示“不适用”。工单手算例特意重复提示并引用错误证据，测试用它单独验证 `score(labels, items)`，预期三项比例分别为 1/2、2/3、1/4。

退出码 0 表示合成回放一致。重复任务、缺标、未声明合成或脱敏、版本不符、核验失败或两轮不同等情况返回 3，仅给原因码和计数。脚本只检查合成样本的声明和结构，不自动识别或脱敏真实数据。
