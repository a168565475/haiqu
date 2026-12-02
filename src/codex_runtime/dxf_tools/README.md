# Codex DXF 执行工具

本包独立于 Django。`DxfToolSession` 绑定 schema_version=2 的原 DXF 字节和人工确认参数；仅响应真实工具调用运行几何子进程，不接受模型代码、任意路径或模型声称的单耗与核验结论。

- `inspect_source({})`：读取独占目录中的真实 `source.dxf`，核验 SHA256 并提取裁片。
- `search_layout({mode, proposal})`：baseline 的 proposal 必须为 null；guided 使用返回的 search_context 构造完整实例顺序及许可角度计划。基准预算 90 秒，最多三次 guided 共用 120 秒。
- `finalize_layout({})`：核验原文件及最终几何，计算完整单耗和向上四位值，生成同一坐标下的 `layout.svg`、`layout.dxf`。

extract 阶段只开放 inspect/finalize；nest 阶段必须先 inspect/baseline，至少执行一次合法 guided 搜索或超时尝试，最后 finalize。工具结果、调用记录、文件字节由执行上下文生成；模型最终文本没有结果写入权。

`await call(...)` 返回业务字典，预期失败抛 `ToolSessionError`，固定错误码在 `.code`；`failure_code` 保留最近业务失败，未 finalize 的 `completed_result()` 继续抛该码。未知内部错误继续抛出。runtime 负责匹配真实 thread/turn/call、包装官方动态工具响应、取消和最终回传。`tool_definitions()` 包含 CLI 0.165.0 所需的 `type: function`。

必须使用 `async with DxfToolSession(payload)` 或 `finally: await session.close()`。每个子进程独立限制 CPU、内存及墙钟时间；取消杀死并回收进程后才移除会话独占临时目录。成功结果和最多 8 MiB 的单件文件可在 close 前读入内存，close 后仅保留需要回传的数据。

纯工具测试（需要本包固定依赖，不调用账号、模型或数据库）：

```text
PYTHONPATH=src python -B -m unittest codex_runtime.tests.test_dxf_tools -v
```

这些测试证明工具执行，不代表已完成真实 Codex 工具调用验收。真实验收还必须保存实际模型的动态工具调用记录、完整图和单耗回传证据。
