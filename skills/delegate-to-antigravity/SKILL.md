---
name: delegate-to-antigravity
description: Delegate substantial coding, repository analysis, debugging, testing, or long-form work to the user's local Antigravity CLI through sub-antigravity MCP. Use when the user asks for Antigravity or when delegating the main work would materially reduce host-model usage. Do not use for trivial replies or questions about configuring the host itself.
---

# Delegate to Antigravity

Use Antigravity as the worker while the current Harness remains the coordinator.

## Delegate when

- The user explicitly asks to use Antigravity or AGY.
- A coding, debugging, repository-analysis, test, or research task can be completed independently in a specified workspace.
- Delegating the substantial work saves the current Harness from repeating long analysis or code generation.

Handle trivial questions, host configuration, and tasks that require the current Harness's private UI context directly.

## Workflow

1. Call `antigravity_delegate` with one self-contained goal, the absolute `cwd`, relevant constraints, and what counts as done. Do not paste unrelated conversation history.
2. Set `allow_edits=true` only when the user requested file changes. While a write-enabled Job is running, do not edit the same workspace from the host.
3. Set `dangerously_skip_permissions=true` only when the user explicitly authorizes AGY to use tools autonomously in the specified `cwd`. This option is independent of `allow_edits`; changing files still requires `allow_edits=true`.
4. Keep the automatic model policy. sub-antigravity chooses the newest available Gemini Flash at its highest reasoning level and uses high effort.
5. Use `antigravity_job` with `action=wait`, `wait_seconds=45`, and `detail=compact`. Wait again only when the Job is still running.
6. Use the compact handoff directly. Do not repeat AGY's analysis or request the full result unless the compact result is insufficient for the user's request.
7. To continue the same AGY context, submit the follow-up with the returned `conversation_id`.

If the Job returns `PERMISSION_REQUIRED`, report that the task did not complete and ask the user to authorize AGY for the specified workspace. Never claim completion from an empty response or a permission error.

If the user explicitly asks to bypass the host model, explain that the deterministic entry is `sub-antigravity direct`; a Skill-triggered MCP call still uses a small amount of host-model context.
