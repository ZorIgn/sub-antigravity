from __future__ import annotations

import json
import os
import time
from pathlib import Path

from sub_antigravity.jobs import JobManager
from sub_antigravity.protocol import DelegateResult


class FakeRunner:
    calls: list[dict[str, object]] = []

    def delegate(self, prompt: str, **kwargs: object) -> DelegateResult:
        self.calls.append({"prompt": prompt, **kwargs})
        return DelegateResult(
            ok=True,
            status="SUCCESS",
            response="completed",
            conversation_id="conversation-1",
            model="gemini-3.8-flash-high",
            structured_output={
                "summary": "completed",
                "changed_files": [],
                "tests": [],
                "remaining": [],
            },
        )


def test_completed_job_recovers_across_managers(tmp_path: Path) -> None:
    state_dir = tmp_path / "runs"
    FakeRunner.calls = []
    first = JobManager(state_dir=state_dir, runner_factory=FakeRunner)

    submitted = first.submit(
        "finish the task",
        cwd=str(tmp_path),
        allow_edits=True,
        dangerously_skip_permissions=True,
    )
    completed = first.act(submitted["job_id"], action="wait", wait_seconds=5, detail="full")

    assert completed["status"] == "SUCCESS"
    assert completed["conversation_id"] == "conversation-1"
    assert FakeRunner.calls[0]["dangerously_skip_permissions"] is True

    state_path = state_dir / submitted["job_id"] / "result.json"
    persisted = json.loads(state_path.read_text(encoding="utf-8"))
    assert persisted["status"] == "SUCCESS"
    assert persisted["cwd"] == str(tmp_path)
    assert persisted["allow_edits"] is True
    assert persisted["dangerously_skip_permissions"] is True
    assert persisted["conversation_id"] == "conversation-1"
    assert persisted["model"] == "gemini-3.8-flash-high"
    assert persisted["result"]["structured_output"]["summary"] == "completed"
    assert persisted["error"] is None

    second = JobManager(state_dir=state_dir, runner_factory=FakeRunner)
    recovered = second.act(submitted["job_id"], action="result", detail="full")

    assert recovered["status"] == "SUCCESS"
    assert recovered["result"]["conversation_id"] == "conversation-1"
    assert recovered["full_result_path"] == str(state_path.resolve())


def test_interrupted_running_job_is_restored_as_server_restart(tmp_path: Path) -> None:
    state_dir = tmp_path / "runs"
    job_id = "agy-0123456789ab"
    job_dir = state_dir / job_id
    job_dir.mkdir(parents=True)
    state_path = job_dir / "result.json"
    state_path.write_text(
        json.dumps(
            {
                "job_id": job_id,
                "status": "RUNNING",
                "cwd": str(tmp_path),
                "allow_edits": False,
                "dangerously_skip_permissions": False,
                "created_at": time.time(),
                "conversation_id": "conversation-1",
                "model": "gemini-3.8-flash-high",
                "result": None,
                "error": None,
            }
        ),
        encoding="utf-8",
    )

    manager = JobManager(state_dir=state_dir, runner_factory=FakeRunner)
    restored = manager.act(job_id, action="result", detail="full")

    assert restored["status"] == "ERROR"
    assert restored["error"]["code"] == "SERVER_RESTARTED"
    persisted = json.loads(state_path.read_text(encoding="utf-8"))
    assert persisted["status"] == "ERROR"
    assert persisted["error"]["code"] == "SERVER_RESTARTED"
    assert manager.act(job_id, action="wait")["status"] == "ERROR"


def test_expired_state_directories_are_removed(tmp_path: Path) -> None:
    state_dir = tmp_path / "runs"
    expired_id = "agy-aaaaaaaaaaaa"
    expired_dir = state_dir / expired_id
    expired_dir.mkdir(parents=True)
    expired_result = expired_dir / "result.json"
    expired_result.write_text(
        json.dumps(
            {
                "job_id": expired_id,
                "status": "SUCCESS",
                "cwd": str(tmp_path),
                "allow_edits": False,
                "dangerously_skip_permissions": False,
                "created_at": time.time() - 100,
                "conversation_id": "",
                "model": "",
                "result": {},
                "error": None,
            }
        ),
        encoding="utf-8",
    )
    old = time.time() - 100
    os.utime(expired_result, (old, old))

    keep_id = "agy-bbbbbbbbbbbb"
    keep_dir = state_dir / keep_id
    keep_dir.mkdir(parents=True)
    keep_result = keep_dir / "result.json"
    keep_result.write_text("{}", encoding="utf-8")

    ignored_dir = state_dir / "not-a-job"
    ignored_dir.mkdir(parents=True)
    ignored_result = ignored_dir / "result.json"
    ignored_result.write_text("{}", encoding="utf-8")
    os.utime(ignored_result, (old, old))

    JobManager(state_dir=state_dir, runner_factory=FakeRunner, retention_seconds=10)

    assert not expired_dir.exists()
    assert keep_dir.exists()
    assert ignored_dir.exists()
