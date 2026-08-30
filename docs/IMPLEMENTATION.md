# 实施说明

`sub-antigravity` 的第一版只包含四层：

1. `AgyRunner`：调用官方 `agy` 的 `stream-json` 接口。
2. `JobManager`：让 MCP 长任务在后台执行，并提供 wait/result/cancel。
3. MCP 与 Direct CLI：分别服务自动委派和零宿主模型直通。
4. `delegate-to-antigravity` Skill：规定委派范围和紧凑交付方式。

不包含数据库、独立 Daemon、Web UI、OAuth 反代、账号池、Git 自动提交、哈希审计或复杂测试平台。

默认模型策略为动态选择最新 Gemini Flash 的最高推理档，并传入 `--effort high`。MCP 模式使用 AGY `--json-schema` 生成紧凑交付；完整结果写入本地，避免大段 Tool Result 进入宿主上下文。

第一版确认标准：

- `check` 能找到已登录的官方 AGY，并选中当前最新 Flash High；
- Direct CLI 能完成一次真实任务；
- MCP 能发现三个工具，后台 Job 能返回紧凑结果；
- `conversation_id` 可以传回下一次委派。

