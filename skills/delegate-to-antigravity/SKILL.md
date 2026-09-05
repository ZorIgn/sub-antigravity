---
name: delegate-to-antigravity
description: Delegate coding, writing, rewriting, translation, analysis, and other substantial tasks to the user's local Antigravity/Gemini through sub-antigravity. Use when asked to use AGY or Gemini, or to save the current harness's model usage by handing off substantial work.
---

# Delegate to Antigravity

Keep the current harness as the coordinator. Send the actual work directly to the local AGY runtime. Delegate before doing the expensive work yourself when the user wants to save host tokens.

## Choose the available entry

- If this harness has `antigravity_delegate`, call it directly. Tool names may have an MCP server prefix.
- Otherwise use this harness's terminal to run `sub-antigravity direct`. If not on PATH, use `uvx --from git+https://github.com/ZorIgn/sub-antigravity sub-antigravity direct`.
- Do not launch Hermes, Codex, Claude Code, or another model-driven harness as a relay. MCP and the CLI use the same AGY runner.

## Give AGY a complete task

Pass the user's goal, absolute `cwd`, relevant file paths, and intended output. Preserve their exclusions: a writing task does not imply running tests or auditing code. Refer to existing local files rather than copying them into the host's context.

For edits, use `allow_edits=true` (CLI `--edit`) and name the allowed files. Do not edit those files concurrently. Tool permissions are auto-approved by default within the authorized task; the user need not separately approve every AGY read. `cwd` and plan mode are not filesystem confinement. Use `dangerously_skip_permissions=false` (CLI `--configured-permissions`) if the user requests AGY's configured permissions; do not retry a denial with more privileges against that request.

Keep the automatic Gemini selection unless the user asks for a specific available Gemini. The runner discovers the latest Flash and uses high effort.

## Receive the actual deliverable

- File edits: ask AGY to save the work in the named files and return a brief description. Wait with `antigravity_job(action="wait", detail="compact")`; show the resulting files to the user.
- Text output: ask for the actual text in the desired format. Use `detail="response"` for the full response, or consume `response_path` directly from disk. A truncated preview is not the final article.
- CLI: `--prompt-file` or `--stdin` accepts long/multiline input. `--output` saves the complete answer and prints only its path and metadata, reducing host context usage.

```powershell
sub-antigravity direct --cwd E:\project --edit "把 README.md 改得通俗自然，保留代码和链接，只改这一个文件。完成后简短说明。"
sub-antigravity direct --cwd E:\project --prompt-file task.txt --output answer.md
```

Wait on the same job or terminal process until completion. To follow up, reuse its `conversation_id`. On error, report the actual failure and whether AGY started; a process that is merely running is not proof that AGY is working. Do not repeat unchanged failed calls or invent a successful handoff.

MCP/Skill delegation still spends host tokens on dispatch and the returned context. A local command invoked without host model inference can use only AGY model quota; this tool does not replace the harness's model provider.
