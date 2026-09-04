from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Literal

from .errors import SubAntigravityError
from .runner import AgyRunner


TERMINAL_STATES = {"SUCCESS", "ERROR", "CANCELED"}
JOB_ID_PATTERN = re.compile(r"^agy-[0-9a-f]{12}$")
DEFAULT_RETENTION_SECONDS = 7 * 24 * 60 * 60


@dataclass(slots=True)
class Job:
    job_id: str
    cwd: str
    allow_edits: bool
    dangerously_skip_permissions: bool = False
    created_at: float = field(default_factory=time.time)
    state: str = "QUEUED"
    conversation_id: str = ""
    model: str = ""
    result: dict[str, Any] | None = None
    error: dict[str, Any] | None = None
    full_result_path: str = ""
    cancel_event: threading.Event = field(default_factory=threading.Event)
    done_event: threading.Event = field(default_factory=threading.Event)


class JobManager:
    """Background job registry with disk-backed status and results."""

    def __init__(
        self,
        *,
        max_workers: int = 4,
        state_dir: str | os.PathLike[str] | None = None,
        runner_factory: Callable[[], AgyRunner] = AgyRunner,
        retention_seconds: float | int | None = None,
    ) -> None:
        configured = state_dir or os.environ.get("SUB_ANTIGRAVITY_STATE_DIR")
        self.state_dir = Path(configured or Path(tempfile.gettempdir()) / "sub-antigravity" / "runs")
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.retention_seconds = self._resolve_retention_seconds(retention_seconds)
        self._executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="sub-agy")
        self._jobs: dict[str, Job] = {}
        self._write_owners: dict[str, str] = {}
        self._lock = threading.RLock()
        self._runner_factory = runner_factory
        self._cleanup_expired()

    def submit(
        self,
        prompt: str,
        *,
        cwd: str | None = None,
        conversation_id: str | None = None,
        allow_edits: bool = False,
        sandbox: bool = False,
        timeout_seconds: int = 1200,
        dangerously_skip_permissions: bool = False,
    ) -> dict[str, Any]:
        self._cleanup_expired()
        workdir = str(Path(cwd or os.getcwd()).expanduser().resolve())
        if not Path(workdir).is_dir():
            return self._error("INVALID_INPUT", f"Working directory does not exist: {workdir}")

        with self._lock:
            if allow_edits and workdir in self._write_owners:
                owner = self._write_owners[workdir]
                return self._error(
                    "WORKSPACE_BUSY",
                    f"A write-enabled Antigravity job is already running in this workspace: {owner}",
                )
            job_id = f"agy-{uuid.uuid4().hex[:12]}"
            job = Job(
                job_id=job_id,
                cwd=workdir,
                allow_edits=allow_edits,
                dangerously_skip_permissions=dangerously_skip_permissions,
            )
            self._jobs[job_id] = job
            if allow_edits:
                self._write_owners[workdir] = job_id
            self._persist_state_locked(job)

        self._executor.submit(
            self._run_job,
            job,
            prompt,
            conversation_id,
            sandbox,
            timeout_seconds,
        )
        return self._public_status(job)

    def act(
        self,
        job_id: str,
        *,
        action: Literal["status", "wait", "result", "cancel"] = "status",
        wait_seconds: int = 45,
        detail: Literal["compact", "full"] = "compact",
    ) -> dict[str, Any]:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                job = self._restore_job_locked(job_id)
        if job is None:
            return self._error("JOB_NOT_FOUND", f"Unknown Antigravity job: {job_id}")

        if action == "cancel":
            with self._lock:
                job.cancel_event.set()
                if job.state == "QUEUED":
                    job.state = "CANCELED"
                    self._persist_state_locked(job)
                    job.done_event.set()
                    self._release_writer(job)
            return self._public_status(job)
        if action == "wait":
            job.done_event.wait(timeout=max(0, min(wait_seconds, 55)))
            return self._result(job, detail=detail) if job.done_event.is_set() else self._public_status(job)
        if action == "result":
            return self._result(job, detail=detail)
        return self._public_status(job)

    def _run_job(
        self,
        job: Job,
        prompt: str,
        conversation_id: str | None,
        sandbox: bool,
        timeout_seconds: int,
    ) -> None:
        with self._lock:
            if job.state == "CANCELED":
                return
            job.state = "RUNNING"
            self._persist_state_locked(job)
        try:
            result = self._runner_factory().delegate(
                prompt,
                cwd=job.cwd,
                conversation_id=conversation_id,
                allow_edits=job.allow_edits,
                dangerously_skip_permissions=job.dangerously_skip_permissions,
                sandbox=sandbox,
                timeout_seconds=timeout_seconds,
                model="auto",
                compact_handoff=True,
                cancel_event=job.cancel_event,
            )
            with self._lock:
                job.result = result.to_dict()
                job.conversation_id = result.conversation_id
                job.model = result.model
                job.state = "SUCCESS" if result.ok else "ERROR"
        except SubAntigravityError as exc:
            with self._lock:
                job.error = exc.to_dict()
                job.state = "CANCELED" if exc.code == "CANCELED" else "ERROR"
        except Exception as exc:
            with self._lock:
                job.error = {"code": "INTERNAL_ERROR", "message": str(exc)}
                job.state = "ERROR"
        finally:
            with self._lock:
                try:
                    self._persist_state_locked(job)
                finally:
                    job.done_event.set()
                    self._release_writer(job)

    def _result(self, job: Job, *, detail: str) -> dict[str, Any]:
        with self._lock:
            if job.state not in TERMINAL_STATES:
                return self._public_status(job)
            if detail == "full":
                return {
                    **self._public_status(job),
                    "result": job.result,
                    "error": job.error,
                    "full_result_path": job.full_result_path,
                }

            structured = (job.result or {}).get("structured_output") or {}
            summary = structured.get("summary") if isinstance(structured, dict) else ""
            if not summary:
                summary = (job.result or {}).get("response", "")
            compact = {
                **self._public_status(job),
                "summary": str(summary)[:1600],
                "changed_files": list(structured.get("changed_files") or [])[:30],
                "tests": list(structured.get("tests") or [])[:20],
                "remaining": list(structured.get("remaining") or [])[:10],
                "error": job.error or (job.result or {}).get("error") or None,
                "full_result_path": job.full_result_path,
            }
            return {key: value for key, value in compact.items() if value not in (None, "", [], {})}

    def _public_status(self, job: Job) -> dict[str, Any]:
        with self._lock:
            result: dict[str, Any] = {
                "ok": job.state not in {"ERROR", "CANCELED"},
                "job_id": job.job_id,
                "status": job.state,
                "cwd": job.cwd,
                "allow_edits": job.allow_edits,
                "elapsed_seconds": round(max(0.0, time.time() - job.created_at), 1),
            }
            if job.conversation_id:
                result["conversation_id"] = job.conversation_id
            if job.model:
                result["model"] = job.model
            return result

    def _persist_state_locked(self, job: Job) -> str:
        """Atomically persist a job snapshot. Caller must hold ``_lock``."""
        directory = self.state_dir / job.job_id
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / "result.json"
        resolved_path = str(path.resolve())
        payload = {
            **self._public_status(job),
            "created_at": job.created_at,
            "dangerously_skip_permissions": job.dangerously_skip_permissions,
            "conversation_id": job.conversation_id,
            "model": job.model,
            "result": job.result,
            "error": job.error,
            "full_result_path": resolved_path,
        }
        temporary_name: str | None = None
        try:
            descriptor, temporary_name = tempfile.mkstemp(
                prefix=".result-",
                suffix=".tmp",
                dir=directory,
                text=True,
            )
            with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as temporary:
                json.dump(payload, temporary, ensure_ascii=False, indent=2)
                temporary.write("\n")
            os.replace(temporary_name, path)
            temporary_name = None
        finally:
            if temporary_name is not None:
                try:
                    os.unlink(temporary_name)
                except FileNotFoundError:
                    pass
        job.full_result_path = resolved_path
        return resolved_path

    def _restore_job_locked(self, job_id: str) -> Job | None:
        """Restore a persisted job, marking interrupted work as a server restart."""
        if not JOB_ID_PATTERN.fullmatch(job_id):
            return None
        directory = self.state_dir / job_id
        result_path = directory / "result.json"
        if directory.is_symlink() or not directory.is_dir():
            return None
        if result_path.is_symlink() or not result_path.is_file():
            return None
        try:
            payload = json.loads(result_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            return None
        if not isinstance(payload, dict):
            return None
        state = payload.get("status")
        if not isinstance(state, str) or (
            state not in TERMINAL_STATES and state not in {"QUEUED", "RUNNING"}
        ):
            return None
        cwd = payload.get("cwd")
        if not isinstance(cwd, str) or not cwd:
            return None
        created_at_value = payload.get("created_at")
        try:
            created_at = float(created_at_value)
        except (TypeError, ValueError):
            created_at = result_path.stat().st_mtime
        conversation_id = payload.get("conversation_id")
        model = payload.get("model")
        job = Job(
            job_id=job_id,
            cwd=cwd,
            allow_edits=bool(payload.get("allow_edits", False)),
            dangerously_skip_permissions=bool(payload.get("dangerously_skip_permissions", False)),
            created_at=created_at,
            state=state,
            conversation_id=conversation_id if isinstance(conversation_id, str) else "",
            model=model if isinstance(model, str) else "",
            result=payload.get("result") if isinstance(payload.get("result"), dict) else None,
            error=payload.get("error") if isinstance(payload.get("error"), dict) else None,
            full_result_path=str(result_path.resolve()),
        )
        if state in {"QUEUED", "RUNNING"}:
            job.state = "ERROR"
            job.error = {
                "code": "SERVER_RESTARTED",
                "message": "Antigravity job was interrupted when the MCP server stopped.",
            }
            self._persist_state_locked(job)
        job.done_event.set()
        self._jobs[job_id] = job
        return job

    def _cleanup_expired(self) -> None:
        now = time.time()
        with self._lock:
            expired_ids: set[str] = set()
            try:
                children = list(self.state_dir.iterdir())
            except OSError:
                children = []
            for child in children:
                if not JOB_ID_PATTERN.fullmatch(child.name):
                    continue
                if child.is_symlink() or not child.is_dir():
                    continue
                result_path = child / "result.json"
                if result_path.is_symlink() or not result_path.is_file():
                    continue
                try:
                    payload = json.loads(result_path.read_text(encoding="utf-8"))
                    if not isinstance(payload, dict) or payload.get("status") not in TERMINAL_STATES:
                        continue
                    expired = now - result_path.stat().st_mtime > self.retention_seconds
                except (OSError, UnicodeError, json.JSONDecodeError):
                    continue
                if not expired:
                    continue
                expired_ids.add(child.name)
                try:
                    shutil.rmtree(child)
                except OSError:
                    pass

            for job_id, job in list(self._jobs.items()):
                if job.state not in TERMINAL_STATES:
                    continue
                if job_id in expired_ids or now - job.created_at > self.retention_seconds:
                    self._jobs.pop(job_id, None)
                    if self._write_owners.get(job.cwd) == job_id:
                        self._write_owners.pop(job.cwd, None)

    @staticmethod
    def _resolve_retention_seconds(value: float | int | None) -> float:
        if value is None:
            value = os.environ.get("SUB_ANTIGRAVITY_RETENTION_SECONDS")
        if value is None:
            return float(DEFAULT_RETENTION_SECONDS)
        try:
            return max(0.0, float(value))
        except (TypeError, ValueError):
            return float(DEFAULT_RETENTION_SECONDS)

    def _release_writer(self, job: Job) -> None:
        if not job.allow_edits:
            return
        with self._lock:
            if self._write_owners.get(job.cwd) == job.job_id:
                self._write_owners.pop(job.cwd, None)

    @staticmethod
    def _error(code: str, message: str) -> dict[str, Any]:
        return {"ok": False, "status": "ERROR", "error": {"code": code, "message": message}}


jobs = JobManager()
