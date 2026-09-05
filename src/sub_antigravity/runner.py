from __future__ import annotations

import json
import os
import signal
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Sequence

from .discovery import find_agy
from .errors import SubAntigravityError, classify_permission_error, classify_process_error
from .model_selector import ModelInfo, choose_default_model, parse_models
from .protocol import DelegateResult, parse_stream_result


class AgyRunner:
    """One-process-per-call driver for the official AGY headless interface."""

    def __init__(
        self,
        executable: str | os.PathLike[str] | None = None,
        *,
        command_prefix: Sequence[str] = (),
    ) -> None:
        self.executable = find_agy(executable)
        self.command_prefix = tuple(command_prefix)

    @property
    def base_command(self) -> list[str]:
        return [str(self.executable), *self.command_prefix]

    def available_models(self, *, cwd: str | os.PathLike[str] | None = None) -> list[ModelInfo]:
        completed = self._run_short(["models"], cwd=cwd, timeout=45)
        if completed.returncode != 0:
            raise classify_process_error(completed.stderr, "Could not list Antigravity models.")
        models = parse_models(completed.stdout)
        if not models:
            raise classify_process_error(
                completed.stderr or completed.stdout,
                "Antigravity returned an empty model list.",
            )
        return models

    def default_model(self, *, cwd: str | os.PathLike[str] | None = None) -> ModelInfo:
        models = self.available_models(cwd=cwd)
        return self._select_model(models)

    @staticmethod
    def _select_model(models: list[ModelInfo]) -> ModelInfo:
        override = os.environ.get("SUB_ANTIGRAVITY_MODEL")
        if override:
            if not override.startswith("gemini-"):
                raise SubAntigravityError(
                    "MODEL_NOT_ALLOWED",
                    "SUB_ANTIGRAVITY_MODEL must name a Gemini model.",
                )
            for model in models:
                if model.slug == override:
                    return model
            raise SubAntigravityError(
                "MODEL_UNAVAILABLE",
                f"SUB_ANTIGRAVITY_MODEL={override!r} is not available for this account.",
            )
        return choose_default_model(models)

    def check(self, *, cwd: str | os.PathLike[str] | None = None) -> dict[str, Any]:
        from . import __version__

        version = self._run_short(["--version"], cwd=cwd, timeout=15)
        help_result = self._run_short(["--help"], cwd=cwd, timeout=15)
        help_text = f"{help_result.stdout}\n{help_result.stderr}"
        capabilities = {
            "stream_json": "--input-format" in help_text and "stream-json" in help_text,
            "conversation": "--conversation" in help_text,
            "model_selection": "--model" in help_text and "models" in help_text,
            "permission_bypass": "--dangerously-skip-permissions" in help_text,
        }
        models = self.available_models(cwd=cwd)
        selected = self._select_model(models)
        return {
            "bridge_version": __version__,
            "ok": version.returncode == 0 and all(capabilities.values()),
            "agy_path": str(self.executable),
            "agy_version": version.stdout.strip(),
            "capabilities": capabilities,
            "available_models": [model.to_dict() for model in models],
            "selected_model": selected.to_dict(),
            "effort": "high",
        }

    def delegate(
        self,
        prompt: str,
        *,
        cwd: str | os.PathLike[str] | None = None,
        conversation_id: str | None = None,
        allow_edits: bool = False,
        sandbox: bool = False,
        dangerously_skip_permissions: bool = True,
        timeout_seconds: int = 1200,
        model: str = "auto",
        cancel_event: threading.Event | None = None,
    ) -> DelegateResult:
        prompt = prompt.strip()
        if not prompt:
            raise SubAntigravityError("INVALID_INPUT", "Prompt must not be empty.")
        if "\x00" in prompt:
            raise SubAntigravityError("INVALID_INPUT", "Prompt must not contain NUL characters.")
        if timeout_seconds < 10 or timeout_seconds > 7200:
            raise SubAntigravityError(
                "INVALID_INPUT", "timeout_seconds must be between 10 and 7200."
            )

        workdir = Path(cwd or os.getcwd()).expanduser().resolve()
        if not workdir.is_dir():
            raise SubAntigravityError("INVALID_INPUT", f"Working directory does not exist: {workdir}")

        if model == "auto":
            selected_model = self.default_model(cwd=workdir).slug
        else:
            if not model.startswith("gemini-"):
                raise SubAntigravityError(
                    "MODEL_NOT_ALLOWED",
                    "sub-antigravity delegates only to Gemini models.",
                )
            available = {item.slug for item in self.available_models(cwd=workdir)}
            if model not in available:
                raise SubAntigravityError(
                    "MODEL_UNAVAILABLE",
                    f"Gemini model {model!r} is not available for this account.",
                )
            selected_model = model
        argv = [
            *self.base_command,
            "--input-format",
            "stream-json",
            "--output-format",
            "stream-json",
            "--print-timeout",
            f"{timeout_seconds}s",
            "--model",
            selected_model,
            "--effort",
            "high",
            "--mode",
            "accept-edits" if allow_edits else "plan",
        ]
        if conversation_id:
            argv.extend(["--conversation", conversation_id])
        if sandbox:
            argv.append("--sandbox")
        if dangerously_skip_permissions:
            argv.append("--dangerously-skip-permissions")
        environment = os.environ.copy()
        environment["AGY_CLI_HIDE_LOGO"] = "1"
        process = subprocess.Popen(
            argv,
            cwd=workdir,
            env=environment,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0,
            start_new_session=os.name != "nt",
        )
        deadline = time.monotonic() + timeout_seconds + 15
        # User text travels over UTF-8 stdin, never through a Windows .cmd wrapper.
        payload = json.dumps({"event": "user", "message": {"content": prompt}}, ensure_ascii=False) + "\n"
        while True:
            if cancel_event is not None and cancel_event.is_set():
                self._terminate_tree(process)
                process.communicate()
                raise SubAntigravityError("CANCELED", "Antigravity job was canceled.")
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                self._terminate_tree(process)
                stdout, stderr = process.communicate()
                raise SubAntigravityError(
                    "TIMEOUT",
                    f"Antigravity did not finish within {timeout_seconds} seconds.",
                    details=stderr[-3000:],
                )
            try:
                stdout, stderr = process.communicate(payload, timeout=min(1.0, remaining))
                break
            except subprocess.TimeoutExpired:
                payload = None

        if permission_error := classify_permission_error(stderr):
            raise permission_error

        if process.returncode != 0 and not stdout.strip():
            raise classify_process_error(stderr, f"AGY exited with code {process.returncode}.")

        result = parse_stream_result(stdout, model=selected_model, diagnostics=stderr)
        if process.returncode != 0 and result.ok:
            raise classify_process_error(stderr, f"AGY exited with code {process.returncode}.")
        if result.ok and not result.response.strip() and not result.structured_output:
            raise SubAntigravityError(
                "EMPTY_RESULT",
                "Antigravity reported success but returned no response or structured output.",
                details=stderr.strip()[-3000:],
            )
        return result

    def _run_short(
        self,
        arguments: Sequence[str],
        *,
        cwd: str | os.PathLike[str] | None,
        timeout: int,
    ) -> subprocess.CompletedProcess[str]:
        environment = os.environ.copy()
        environment["AGY_CLI_HIDE_LOGO"] = "1"
        return subprocess.run(
            [*self.base_command, *arguments],
            cwd=Path(cwd or os.getcwd()).resolve(),
            env=environment,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )

    @staticmethod
    def _terminate_tree(process: subprocess.Popen[str]) -> None:
        if process.poll() is not None:
            return
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                capture_output=True,
                check=False,
            )
        else:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass


def delegate(prompt: str, **kwargs: Any) -> dict[str, Any]:
    try:
        return AgyRunner(kwargs.pop("agy_path", None)).delegate(prompt, **kwargs).to_dict()
    except SubAntigravityError as exc:
        return {"ok": False, "status": "ERROR", "error": exc.to_dict()}


def check(**kwargs: Any) -> dict[str, Any]:
    try:
        return AgyRunner(kwargs.pop("agy_path", None)).check(**kwargs)
    except SubAntigravityError as exc:
        return {"ok": False, "error": exc.to_dict()}
