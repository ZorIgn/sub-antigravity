from __future__ import annotations

import asyncio
from typing import Any, Literal

from mcp.server import MCPServer

from .jobs import jobs
from .runner import check


mcp = MCPServer(
    "sub-antigravity",
    instructions=(
        "Delegate substantial work to the user's official local Antigravity CLI. "
        "Delegation is asynchronous and uses the newest available high-effort Gemini Flash. "
        "Use antigravity_job with action=wait or result to retrieve a compact handoff."
    ),
)


@mcp.tool()
async def antigravity_delegate(
    prompt: str,
    cwd: str | None = None,
    conversation_id: str | None = None,
    allow_edits: bool = False,
    sandbox: bool = False,
    dangerously_skip_permissions: bool = False,
    timeout_seconds: int = 1200,
) -> dict[str, Any]:
    """Start a delegated Antigravity job and return immediately with a job ID.

    Give one complete goal with constraints and expected completion evidence. Pass a previous
    conversation_id to continue that Antigravity conversation. Enable edits only when authorized.
    Enable dangerously_skip_permissions only when the user explicitly authorizes AGY to
    auto-approve tool use in the supplied workspace.
    """

    return await asyncio.to_thread(
        jobs.submit,
        prompt,
        cwd=cwd,
        conversation_id=conversation_id,
        allow_edits=allow_edits,
        sandbox=sandbox,
        dangerously_skip_permissions=dangerously_skip_permissions,
        timeout_seconds=timeout_seconds,
    )


@mcp.tool()
async def antigravity_job(
    job_id: str,
    action: Literal["status", "wait", "result", "cancel"] = "status",
    wait_seconds: int = 45,
    detail: Literal["compact", "full"] = "compact",
) -> dict[str, Any]:
    """Wait for, inspect, retrieve, or cancel a delegated Antigravity job.

    Prefer action=wait and detail=compact. Request detail=full only when the user needs the
    complete AGY response because full tool results consume the host model's context.
    """

    return await asyncio.to_thread(
        jobs.act,
        job_id,
        action=action,
        wait_seconds=wait_seconds,
        detail=detail,
    )


@mcp.tool()
async def antigravity_check(cwd: str | None = None) -> dict[str, Any]:
    """Check AGY discovery, local login-visible models, and the selected Gemini model."""

    return await asyncio.to_thread(check, cwd=cwd)


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
