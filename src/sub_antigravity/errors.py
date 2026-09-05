from __future__ import annotations

import re


class SubAntigravityError(RuntimeError):
    """A user-facing bridge error with a stable machine code."""

    def __init__(self, code: str, message: str, *, details: str = "") -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details

    def to_dict(self) -> dict[str, str]:
        result = {"code": self.code, "message": self.message}
        if self.details:
            result["details"] = self.details
        return result


def classify_process_error(stderr: str, fallback: str) -> SubAntigravityError:
    if permission_error := classify_permission_error(stderr):
        return permission_error
    lowered = stderr.lower()
    if "eof" in lowered or "connection refused" in lowered or "tls handshake" in lowered:
        return SubAntigravityError(
            "NETWORK_ERROR",
            "The official AGY CLI could not reach its upstream service. Check the AGY/proxy connection.",
            details=_tail(stderr),
        )
    if "not logged" in lowered or "sign in" in lowered or "authentication required" in lowered:
        return SubAntigravityError(
            "AUTHENTICATION_REQUIRED",
            "Antigravity is not authenticated. Run `agy` in your terminal and sign in once.",
            details=_tail(stderr),
        )
    if "invalid model" in lowered or "not recognized as a known model" in lowered:
        return SubAntigravityError(
            "MODEL_UNAVAILABLE",
            "The requested Antigravity model is not available for this account.",
            details=_tail(stderr),
        )
    return SubAntigravityError("PROCESS_FAILED", fallback, details=_tail(stderr))


def classify_permission_error(stderr: str) -> SubAntigravityError | None:
    lowered = stderr.lower()
    denied = (
        "auto-denied" in lowered
        or "headless mode cannot prompt" in lowered
        or "permission request" in lowered and "could not" in lowered
    )
    if not denied:
        return None

    match = re.search(r'required the ["\']([^"\']+)["\'] permission', stderr, re.IGNORECASE)
    tool = match.group(1) if match else "requested"
    return SubAntigravityError(
        "PERMISSION_REQUIRED",
        f"Antigravity could not use the {tool} tool in headless mode. "
        "Trust the workspace, add a scoped AGY permission rule, or explicitly enable "
        "dangerously_skip_permissions for this delegated task.",
        details=_tail(stderr),
    )


def _tail(value: str, limit: int = 3000) -> str:
    value = value.strip()
    return value if len(value) <= limit else value[-limit:]
