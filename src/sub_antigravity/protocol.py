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


def parse_json_result(output: str, *, model: str, diagnostics: str = "") -> DelegateResult:
    text = output.strip()
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise SubAntigravityError(
            "INVALID_RESULT",
            "AGY did not return a valid JSON result.",
            details=f"{diagnostics}\nUnexpected stdout:\n{text}".strip()[-3000:],
        ) from exc

    if not isinstance(payload, dict):
        raise SubAntigravityError(
            "INVALID_RESULT",
            "AGY returned a JSON value instead of a result object.",
            details=text[-3000:],
        )

    return _delegate_result(payload, model=model, diagnostics=diagnostics)


def _delegate_result(
    result_payload: dict[str, Any],
    *,
    model: str,
    diagnostics: str,
) -> DelegateResult:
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
