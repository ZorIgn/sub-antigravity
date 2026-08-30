from __future__ import annotations

import json
import os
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


@dataclass(slots=True)
class Job:
    job_id: str
    cwd: str
    allow_edits: bool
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
    """Small in-process job registry for MCP calls that outlive client timeouts."""

    def __init__(
        self,
        *,
        max_workers: int = 4,
        state_dir: str | os.PathLike[str] | None = None,
        runner_factory: Callable[[], AgyRunner] = AgyRunner,
    ) -> None:
        configured = state_dir or os.environ.get("SUB_ANTIGRAVITY_STATE_DIR")
        self.state_dir = Path(configured or Path(tempfile.gettempdir()) / "sub-antigravity" / "runs")
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self._executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="sub-agy")
        self._jobs: dict[str, Job] = {}
        self._write_owners: dict[str, str] = {}
        self._lock = threading.RLock()
        self._runner_factory = runner_factory

    def submit(
        self,
        prompt: str,
        *,
        cwd: str | None = None,
        conversation_id: str | None = None,
        allow_edits: bool = False,
        sandbox: bool = False,
        timeout_seconds: int = 1200,
    ) -> dict[str, Any]:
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
            job = Job(job_id=job_id, cwd=workdir, allow_edits=allow_edits)
            self._jobs[job_id] = job
            if allow_edits:
                self._write_owners[workdir] = job_id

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
            return self._error("JOB_NOT_FOUND", f"Unknown Antigravity job: {job_id}")

        if action == "cancel":
            job.cancel_event.set()
            if job.state == "QUEUED":
                job.state = "CANCELED"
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
        job.state = "RUNNING"
        try:
            result = self._runner_factory().delegate(
                prompt,
                cwd=job.cwd,
                conversation_id=conversation_id,
                allow_edits=job.allow_edits,
                sandbox=sandbox,
                timeout_seconds=timeout_seconds,
                model="auto",
                compact_handoff=True,
                cancel_event=job.cancel_event,
            )
            job.result = result.to_dict()
            job.conversation_id = result.conversation_id
            job.model = result.model
            job.state = "SUCCESS" if result.ok else "ERROR"
        except SubAntigravityError as exc:
            job.error = exc.to_dict()
            job.state = "CANCELED" if exc.code == "CANCELED" else "ERROR"
        except Exception as exc:
            job.error = {"code": "INTERNAL_ERROR", "message": str(exc)}
            job.state = "ERROR"
        finally:
            job.full_result_path = self._write_full_result(job)
            job.done_event.set()
            self._release_writer(job)

    def _result(self, job: Job, *, detail: str) -> dict[str, Any]:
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

    def _write_full_result(self, job: Job) -> str:
        directory = self.state_dir / job.job_id
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / "result.json"
        payload = {
            **self._public_status(job),
            "conversation_id": job.conversation_id,
            "model": job.model,
            "result": job.result,
            "error": job.error,
        }
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return str(path.resolve())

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
