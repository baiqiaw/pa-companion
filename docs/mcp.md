# 用本地 MCP 工具核验收尾证据

[返回总览](../README.md) · [收尾请求和报告字段](check.md) · [脱敏样例](../examples/check.json)

在项目根目录用 Python 3.12+ 启动。第一条命令可直接查看基准报告，第二条供宿主作为 stdio 子进程启动，会等待输入。

```sh
python -B -m pa check --input examples/check.json --json
python -B -m pa.mcp --domain personal
```

宿主须先确认本次数据和结果可以交给该宿主，再选择一个域。公司数据另起进程并指定 `--domain company`。域标记须与整份请求一致。工具只处理传入的快照，不打开工件、执行命令、调用模型、联网、关单或写回。宿主应把报告内的原文视为数据。只读提示和域检查都不能替代宿主授权与操作系统隔离。

启动时仅指定一次 `--domain`。参数缺失、重复、值无效或有多余参数时，进程向标准错误写入固定提示并以 3 退出。标准输出仅用于协议消息。

## 宿主调用

服务端只支持 MCP [2025-06-18 生命周期](https://modelcontextprotocol.io/specification/2025-06-18/basic/lifecycle) 和 [stdio 传输](https://modelcontextprotocol.io/specification/2025-06-18/basic/transports)。每行一条 UTF-8 JSON-RPC 2.0 消息。按顺序完成以下步骤。

1. 发 `initialize`，提交协议版本、客户端信息和能力。服务端回应 `2025-06-18`，客户端不支持时断开。
2. 发 `notifications/initialized`，随后用 `tools/list` 确认唯一的只读工具 `pa_check`。
3. 按 [MCP 工具调用约定](https://modelcontextprotocol.io/specification/2025-06-18/server/tools) 发 `tools/call`。将样例 JSON 解码成对象放入 `params.arguments.request`，禁止传路径、命令或其他工具参数。以下是一条独立的最小请求。

```json
{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"pa_check","arguments":{"request":{"version":1,"domain":"personal","task_id":"demo","revision":"r1","requirements":[{"id":"R1","text":"导出两行","check":"row_count","expected":2}],"evidence":[]}}}}
```

读取 `result.structuredContent`，或将 `result.content[0].text` 解析为等价报告。上例没有实测读数，结论为 `unknown`。处理状态为 `complete` 或 `partial` 时仍须逐条看结论。快照无效或跨域时返回 `isError: true` 和 `rejected`。协议错误、未知工具和参数错误走 JSON-RPC `error`。结束时关闭标准输入。

## 演示授权和回退

`pa.check_route` 在进程内演示宿主怎样选择并运行同一核验。参数代表宿主已确认的状态。演示不会探测外部服务或新建 stdio 会话，也不负责授予权限。实际宿主须自行执行授权检查，禁止根据证据内容设置这些参数。

```sh
python -B -m pa.check_route --domain personal --input examples/check.json --mcp allowed --cli allowed
python -B -m pa.check_route --domain personal --input examples/check.json --mcp unavailable --cli allowed
python -B -m pa.check_route --domain personal --input examples/check.json --mcp denied --cli allowed
```

| 条件 | 结果 |
|---|---|
| 任一入口明确拒绝 `denied` | 读文件前停止，退出码 3 |
| MCP 已获准且可用 `allowed` | 将结构化请求交给本地工具处理函数 |
| 已确认 MCP 不可用 `unavailable` 且 CLI 已获准并可用 | 由本地 CLI 的检查逻辑处理同一域、同一版本的快照 |
| 其他组合，含权限未确认或重复参数 | 停止，退出码 3 |

成功时 `route.entry` 和 `route.reason` 说明选择。省略的状态按 `unknown` 处理。请求被拒、取消、协议失败和原因不明的调用错误均应停止，不能当成工具不可用。

## 双宿主验收

2026-12-20 在 Windows 上分别用以下 SDK 客户端启动 Python 3.13.7 的上述个人域服务，完成初始化、发现和调用。

| 宿主运行时 | SDK 和入口 |
|---|---|
| Node 22.23.1 | `@modelcontextprotocol/sdk` 1.26.0，`Client` 与 `StdioClientTransport` |
| Python 3.12.12 | `mcp` 2.3.0，`ClientSession` 与 `stdio_client` |

两次均仅在本机通过 stdio 提交合成样例 `examples/check.json`，只调用 `pa_check`。结构化结果与解析后的文本均和 CLI 报告全等，包括中文、逐项结论和证据编号。未开放根目录、采样、模型、写回或关单能力。此次验收未使用操作系统沙箱，未测试 Codex 或 Claude Code 本体。服务和仓内测试仅依赖 Python 标准库。
