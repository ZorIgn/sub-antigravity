from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from .errors import SubAntigravityError


@dataclass(slots=True)
class DelegateResult:
    ok: bool
    status: str
    response: str
    conversation_id: str
    model: str
    usage: dict[str, Any] = field(default_factory=dict)
    structured_output: dict[str, Any] = field(default_factory=dict)
    error: str = ""
    diagnostics: str = ""

    def to_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "ok": self.ok,
            "status": self.status,
            "response": self.response,
            "conversation_id": self.conversation_id,
            "model": self.model,
            "usage": self.usage,
        }
        if self.structured_output:
            result["structured_output"] = self.structured_output
        if self.error:
            result["error"] = self.error
        if self.diagnostics:
            result["diagnostics"] = self.diagnostics
        return result


def user_event(prompt: str) -> str:
    return json.dumps(
        {"event": "user", "message": {"content": prompt}},
        ensure_ascii=False,
        separators=(",", ":"),
    ) + "\n"


def parse_stream(output: str, *, model: str, diagnostics: str = "") -> DelegateResult:
    result_payload: dict[str, Any] | None = None
    malformed: list[str] = []

    for raw_line in output.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            malformed.append(line)
            continue
        if event.get("event") == "result" and isinstance(event.get("result"), dict):
            result_payload = event["result"]

    if result_payload is None:
        detail = diagnostics.strip()
        if malformed:
            bad = "\n".join(malformed[-3:])
            detail = f"{detail}\nUnexpected stdout:\n{bad}".strip()
        raise SubAntigravityError(
            "NO_RESULT",
            "AGY exited without a terminal result event.",
            details=detail[-3000:],
        )

    status = str(result_payload.get("status", "INVALID"))
    response = str(result_payload.get("response", ""))
    error = str(result_payload.get("error", ""))
    return DelegateResult(
        ok=status == "SUCCESS",
        status=status,
        response=response,
        conversation_id=str(result_payload.get("conversation_id", "")),
        model=model,
        usage=result_payload.get("usage") if isinstance(result_payload.get("usage"), dict) else {},
        structured_output=(
            result_payload.get("structured_output")
            if isinstance(result_payload.get("structured_output"), dict)
            else {}
        ),
        error=error,
        diagnostics=diagnostics.strip()[-3000:],
    )
