# sub-antigravity

把本机已经登录的官方 Google Antigravity CLI 当作外部子代理，供任何支持 MCP 的 Harness 委派任务；也提供不经过宿主模型的 Direct CLI。

```text
Codex / DSH / Claude Code / Cursor / Hermes / any MCP host
                         │
                    stdio MCP
                         │
                 sub-antigravity
                         │
                  official agy CLI
```

## 它解决什么

- MCP 自动委派：宿主保留原来的界面和工作流，把代码分析、修改、测试或长任务交给 AGY。
- Direct 直通：直接运行 `sub-antigravity direct`，不调用宿主模型，宿主模型 Token 消耗为零。
- 长任务：MCP 提交后立即返回 Job ID，避免把数分钟的 AGY 任务塞进一次长 Tool Call。
- 紧凑交付：MCP 默认只返回摘要、变更文件、测试结果和会话 ID；完整 AGY 结果保存在本地文件。
- 对话续接：把上次的 `conversation_id` 传给下一次委派即可继续。
- 无额外 API Key：直接使用当前机器上官方 `agy` 已保存的登录状态。

## 模型策略

每次任务前读取 `agy models`，只在账号当前可用的 Gemini 模型中选择：

1. 最新版本的 Gemini Flash；
2. 同版本选择最高推理档；
3. 没有 Flash 时选择最新 Gemini Pro 的最高推理档；
4. 始终传入 `--effort high`。

项目不写死具体版本。当前账号可见列表下会选择 `gemini-3.7-flash-high`；未来出现更高版本的 Flash High 时会自动切换。

## 安装

先安装并登录官方 AGY：

```powershell
agy
```

然后安装本项目：

```powershell
uv tool install "git+https://github.com/ZorIgn/sub-antigravity"
sub-antigravity check
```

本地开发：

```powershell
git clone https://github.com/ZorIgn/sub-antigravity
cd sub-antigravity
uv sync --extra dev
uv run sub-antigravity check
```

AGY 不在当前进程 PATH 时，项目也会检测 Windows 官方默认位置。仍未发现时可设置：

```powershell
$env:SUB_ANTIGRAVITY_AGY_PATH = "C:\Users\you\AppData\Local\agy\bin\agy.exe"
```

## Direct 模式

只读或分析任务：

```powershell
sub-antigravity direct --cwd E:\project "分析登录失败的原因并给出结论"
```

授权 AGY 修改当前工作区：

```powershell
sub-antigravity direct --cwd E:\project --edit "修复登录失败并运行相关测试"
```

继续上次对话：

```powershell
sub-antigravity continue <conversation-id> --cwd E:\project --edit "继续处理剩余问题"
```

Direct 命令本身不经过 Codex、Claude、DSH 等宿主模型。要在某个 Harness 的 `/agy` 命令中实现相同效果，该 Harness 必须支持在模型调用前直接执行本地命令；普通 Prompt 型 Slash Command 仍会消耗宿主 Token。

## MCP

通用 stdio MCP 启动配置：

```json
{
  "mcpServers": {
    "sub-antigravity": {
      "command": "uvx",
      "args": [
        "--from",
        "git+https://github.com/ZorIgn/sub-antigravity",
        "sub-antigravity-mcp"
      ]
    }
  }
}
```

MCP 只暴露三个工具：

- `antigravity_delegate`：提交新任务；传 `conversation_id` 时继续旧对话。
- `antigravity_job`：`status`、`wait`、`result` 或 `cancel`。
- `antigravity_check`：检查 AGY、模型和自动选择结果。

典型调用流程：

```text
antigravity_delegate
→ 得到 job_id
→ antigravity_job(action="wait", wait_seconds=45, detail="compact")
→ 未完成则再 wait；完成后直接使用 compact 结果
```

完整结果保存在系统临时目录的 `sub-antigravity/runs/<job-id>/result.json`。可用 `SUB_ANTIGRAVITY_STATE_DIR` 修改位置。

### Codex

```powershell
codex mcp add sub-antigravity -- uvx --from git+https://github.com/ZorIgn/sub-antigravity sub-antigravity-mcp
```

### Claude Code

```powershell
claude mcp add --transport stdio sub-antigravity -- uvx --from git+https://github.com/ZorIgn/sub-antigravity sub-antigravity-mcp
```

### Cursor / 兼容 JSON MCP 配置的 Harness

使用上面的通用 `mcpServers` JSON。

### DeepSeek Harness

```yaml
- id: mcp-sub-antigravity
  name: '@deepseek-ai/dsh-mcp-client'
  config:
    serverName: sub-antigravity
    transport: stdio
    command: uvx
    args:
      - --from
      - git+https://github.com/ZorIgn/sub-antigravity
      - sub-antigravity-mcp
    toolCallTimeoutMs: 60000
```

`antigravity_delegate` 会立即返回，`antigravity_job(wait)` 最多等待 55 秒，因此可以在 DSH 默认的一分钟 Tool Call 预算内工作。

## Skill

仓库中的 [`skills/delegate-to-antigravity`](skills/delegate-to-antigravity/SKILL.md) 用来告诉宿主：哪些任务应该委派、如何避免重复消耗 Token、何时允许 AGY 修改文件。

把整个目录安装到对应 Harness 的 Skills 目录即可。Skill 负责自动委派策略；它本身不是零 Token 直通入口。

## 工作区与权限

- `allow_edits=false` 使用 AGY `plan` 模式。
- `allow_edits=true` 使用 `accept-edits`，只应在用户授权修改时启用。
- 项目不会默认传 `--dangerously-skip-permissions`。
- 运行测试或 Shell 命令所需权限由用户在 AGY 中配置；被 headless 权限阻断时会作为任务错误返回。
- 同一工作区同时只允许一个写任务，避免宿主和多个 AGY Job 同时修改文件。

## 项目边界

本项目启动用户自行安装的官方 `agy`，使用该 CLI 已保存的本机登录状态。它不是 OpenAI API 反代，不捆绑 AGY，不提供账号池或多账号轮换。

## Acknowledgements

实现参考了官方 [Antigravity Headless 文档](https://antigravity.google/docs/cli/headless/) 和以下开源项目的实践：

- [F1rstDan/call-agy](https://github.com/F1rstDan/call-agy)
- [rhishi99/agy-headless-bridge](https://github.com/rhishi99/agy-headless-bridge)
- [ZEM17/dsh-subagent-agy](https://github.com/ZEM17/dsh-subagent-agy)

本项目使用 MIT License。

