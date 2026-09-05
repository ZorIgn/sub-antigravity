# 实现说明

当前 Harness 通过 MCP 或终端直接调用本机 AGY。MCP 与 CLI 共用 `AgyRunner`，不会启动另一个 Harness 或额外的调度模型。

## 执行和输出

执行器先读取 `agy models`，动态选择最新 Gemini Flash 的最高可用档，设置 `--effort high`。可通过 `SUB_ANTIGRAVITY_MODEL` 或 CLI `--model` 指定当前账号可用的 Gemini。

任务正文以 UTF-8 NDJSON 写入 AGY 标准输入，使用官方 `--input-format stream-json --output-format stream-json`。多行、引号、中文和长正文不经过 Windows 命令行解析。读取终态事件中的原始回答，不强制指定内容 JSON Schema；文章、代码与 Markdown 都可以完整返回。

MCP 立即返回 Job ID。`antigravity_job` 的 `wait` 最多等待 55 秒；`compact` 返回前 1600 字符和 `truncated` 标记，`response` 返回完整回答，`full` 包含原始结果元数据。`response_path` 指向完整 UTF-8 正文，`full_result_path` 指向 Job 的 JSON 记录。裁剪只影响返回宿主的预览，不影响 AGY 生成的内容或保存的文件。

CLI 支持任务参数、`--prompt-file` 和 `--stdin`。`--output` 把完整回答写入指定文件，终端只输出模型、会话 ID 和文件路径。宿主的终端工具可以跟踪运行中的同一个进程，不需要额外模型传话。

## 文件与权限

默认向 AGY 传入 `--dangerously-skip-permissions`，让已经授权的委派任务在无头模式下执行工具。`allow_edits=true` / `--edit` 选择 accept-edits，否则选择 plan。调用方必须传递用户允许的任务与文件范围；工作目录和 plan 模式不构成操作系统级文件隔离。

需要遵守 AGY 现有权限配置时，MCP 传 `dangerously_skip_permissions=false`，CLI 使用 `--configured-permissions`。权限拒绝返回 `PERMISSION_REQUIRED`，缺少终态返回 `NO_RESULT`，空成功返回 `EMPTY_RESULT`；都不会被当成完成。

## Job 生命周期

状态保存在系统临时目录的 `sub-antigravity/runs`，可通过 `SUB_ANTIGRAVITY_STATE_DIR` 配置。完成结果在服务重启后可读取；查询中断任务时返回 `SERVER_RESTARTED`，不保证恢复正在运行的 AGY 进程。默认在启动或提交任务时清理 7 天以前的终态结果，可用 `SUB_ANTIGRAVITY_RETENTION_SECONDS` 调整。

同一 MCP 进程按工作目录限制并发写任务。不同宿主进程和用户手动编辑仍需避免同时修改相同文件。

## 宿主接入

每个 Harness 分别注册同一个 stdio MCP，并安装 `delegate-to-antigravity` Skill。日常使用先安装包，再以 `sub-antigravity-mcp` 启动，避免在每次启动时拉取 Git。更新后重新启动宿主的 MCP 进程。

MCP 路由仍需要宿主模型理解任务和接收结果。Direct 命令在不经过宿主模型时只消耗 AGY 推理额度；本项目不将 AGY 伪装成原 Harness 的原生模型接口。
