# 实施说明

`sub-antigravity` 为不同 Harness 提供两个入口：统一的 stdio MCP Server 和 Direct CLI。两者共用同一个 `AgyRunner`、模型选择策略、权限参数和会话续接方式。

## 执行器

`AgyRunner` 每次任务启动一个官方 AGY 调用：

```text
agy -p <prompt> --output-format json --model <selected-model> --effort high
```

继续已有会话时追加 `--conversation <conversation_id>`。需要紧凑交付时追加 `--json-schema`，让 AGY 返回摘要、变更文件、测试状态和剩余事项等结构化结果。

模型选择在任务开始前读取 `agy models`，优先选择最新 Gemini Flash 的最高推理档；没有 Flash 时选择最新 Gemini Pro。除非用户显式指定可用的 Gemini 模型，否则使用自动选择结果。所有任务使用 `--effort high`。

`allow_edits` 与 `dangerously_skip_permissions` 是两个独立选项：

- `allow_edits=true` 将任务置于允许修改工作区的执行模式；
- `dangerously_skip_permissions=true` 才会向 AGY 传递跳过工具权限确认的选项，默认关闭，只有用户明确授权指定工作区时才启用。

协议解析器只接受 AGY 的终端 JSON 结果。权限软拒绝、空的终端成功结果或缺少有效结果都会转换为明确错误，调用方不会收到一个带有 `ok=true` 的空成功。

## Job 管理

MCP 的 `JobManager` 在后台执行 `AgyRunner`，并提供 `status`、`wait`、`result` 和 `cancel` 操作。

Job 的状态、元数据和完整结果写入状态目录。默认状态目录位于系统临时目录下的 `sub-antigravity/runs`，也可以通过 `SUB_ANTIGRAVITY_STATE_DIR` 指定。已完成 Job 的结果在 MCP Server 重启后仍可读取；重启时仍处于运行中的 Job 会标记为 `SERVER_RESTARTED`。临时结果默认保留 7 天。

允许修改文件的 Job 以工作区为粒度串行执行，避免两个 AGY 任务同时写入同一目录。

## MCP Server

MCP Server 注册三个工具：

| 工具 | 作用 |
| --- | --- |
| `antigravity_delegate` | 创建委派 Job，可传入 `conversation_id`、`allow_edits` 和 `dangerously_skip_permissions` |
| `antigravity_job` | 查询、等待、读取或取消 Job |
| `antigravity_check` | 检查 AGY 路径、版本、登录可见模型和自动选择结果 |

`antigravity_delegate` 立即返回 `job_id`。调用方通过 `antigravity_job(action="wait")` 等待完成，再读取 compact 结果；完整 AGY 结果保存在本地结果文件中。

## Direct CLI

`direct`、`delegate` 和 `continue` 子命令都通过 `AgyRunner` 执行。`direct` 默认只打印 AGY 的回答，`--json` 可输出完整 JSON；`delegate` 和 `continue` 输出机器可读 JSON。三个命令都支持 `--dangerously-skip-permissions`，而允许修改文件仍需显式使用 `--edit`。

## Skill

`skills/delegate-to-antigravity/SKILL.md` 为支持 Skill 的 Harness 提供委派规则：将可独立完成的实质性任务交给 `antigravity_delegate`，使用 Job 工具等待紧凑结果，并复用返回的 `conversation_id` 进行后续委派。Skill 不改变 MCP 的权限默认值，也不会把权限错误当成完成。
