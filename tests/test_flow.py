from __future__ import annotations

import sys
from pathlib import Path

from sub_antigravity.jobs import JobManager
from sub_antigravity.runner import AgyRunner


FAKE_AGY = Path(__file__).with_name("fake_agy.py")


def runner() -> AgyRunner:
    return AgyRunner(sys.executable, command_prefix=(str(FAKE_AGY),))


def test_runner_selects_latest_flash_high(tmp_path: Path) -> None:
    result = runner().delegate("do the task", cwd=tmp_path, compact_handoff=True)
    assert result.ok
    assert result.model == "gemini-3.7-flash-high"
    assert result.structured_output["summary"] == "fake task completed"


def test_background_job_returns_compact_result(tmp_path: Path) -> None:
    manager = JobManager(state_dir=tmp_path / "runs", runner_factory=runner)
    submitted = manager.submit("do the task", cwd=str(tmp_path), allow_edits=True)
    completed = manager.act(submitted["job_id"], action="wait", wait_seconds=5)
    assert completed["status"] == "SUCCESS"
    assert completed["summary"] == "fake task completed"
    assert completed["model"] == "gemini-3.7-flash-high"
    assert Path(completed["full_result_path"]).is_file()

