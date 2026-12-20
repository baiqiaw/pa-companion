# PA Companion

独立的个人助理工具，帮助使用者在交付前发现缺失的验收证据，在飞书与 Gitea 之间发现可能漏掉的工作。

**离线试用**　可用 CLI 核验任务收尾证据、对照飞书里程碑与 Gitea 工单快照，或将核验结果与人工盲标逐项比较。MCP、外部模型及实时数据源接入仍在规划中。

在 [GitHub Issues](https://github.com/baiqiaw/pa-companion/issues) 跟踪评审与验收进度，按[里程碑](https://github.com/baiqiaw/pa-companion/milestones)查看四次迭代。本轮覆盖 [#1 收尾核验](https://github.com/baiqiaw/pa-companion/issues/1)、[#6 快照对账](https://github.com/baiqiaw/pa-companion/issues/6) 和 [#2 十例收尾回放](https://github.com/baiqiaw/pa-companion/issues/2)。

## 运行离线样例

在项目根目录使用 Python 3.12+，无需安装依赖或提供凭据。前两条命令去掉 `--json` 可查看中文提示。

```sh
python -m pa check --input examples/check.json --json
python -m pa reconcile --input examples/reconcile.json --json
python -m examples.replay
```

- [收尾核验](docs/check.md)会指出导出少了 2 行，筛选条件还缺回读证据。
- [快照对账](docs/reconcile.md)会指出里程碑 M7 关联的 #42 仍未关闭，「空数据导出」还缺用例结果。
- 第三条命令回放仓内两例。[十例演示](docs/replay.md#运行十例合成演示)在仓外生成整批合成数据，再用 `python -m pa.replay --input <仓外绝对目录>` 复算误报、漏报和无法判断。**真实基线未完成**，还缺同一项目十个已结束任务的获准脱敏记录和独立盲标。

如需 `pa check` 和 `pa reconcile` 短命令，可在虚拟环境中运行 `python -m pip install .`，构建需要 setuptools。

## 运行测试

在项目根目录运行 `python -m unittest discover -s tests -v` 执行全部测试，无需安装依赖。

提交或更新拉取请求（PR）以及向 `main` 推送时，[GitHub Actions](.github/workflows/ci.yml) 会在 Ubuntu（Python 3.12）和 Windows（Python 3.13）上运行同一条命令。

## 文档导航

| 分类 | 阅读目的 | 入口 |
|---|---|---|
| 产品 | 了解使用场景、模拟简报和验收标准 | [产品规格](docs/product/SPEC.md) |
| 设计 | 了解工具复用、数据隔离和模型选择 | [架构与接口](docs/design/ARCHITECTURE.md) · [决策规则与评测](docs/design/ROUTING.md) |
| 规划 | 查看四次迭代，按依赖评审十张工单 | [迭代计划与工单清单](docs/planning/ROADMAP.md) · [第一张工单](docs/planning/backlog/01.md) |
| 示例 | 离线演算工具和模型的选择过程 | [路由演算脚本](examples/route-demo.ps1) |

## 路由演算

在项目根目录用 PowerShell 7 运行 `pwsh -NoProfile -File ./examples/route-demo.ps1`。演算仅使用虚构的三项部署和预设工具状态，不联网、不改配置、不需要凭据。它检查策略选择，未测量任何厂商的真实表现。

## 项目约束

- 新项目独立维护。第三方 EA 由上游管理，可选调用本工具。这里不复制技能、会话编排器、模型网关、任务管理或知识库。
- 已有工具负责取证，明确规则负责核验，模型只参与需要理解语义的步骤。按任务和评测结果选择合格组合，保留无模型路径。
- 默认本地、业务只读、跨域关闭。接入真实项目、启用模型或调度分别配置。仓内仅收录脱敏或合成的设计样例。

需求背景见 [Shirley 关于 Personal Agent 的文章](https://mp.weixin.qq.com/s/qJklEW7-fDGMRGXA3NZQow)。本项目将“主动多做一步”落实到用户可验证的遗漏、下一步和净节省时间。
