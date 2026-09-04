from __future__ import annotations

import sys
from pathlib import Path

import pytest

from sub_antigravity.errors import SubAntigravityError
from sub_antigravity.jobs import JobManager
from sub_antigravity.runner import AgyRunner


FAKE_AGY = Path(__file__).with_name("fake_agy.py")


def runner() -> AgyRunner:
    return AgyRunner(sys.executable, command_prefix=(str(FAKE_AGY),))


def test_runner_selects_latest_flash_high(tmp_path: Path) -> None:
    result = runner().delegate("do the task", cwd=tmp_path, compact_handoff=True)
    assert result.ok
    assert result.model == "gemini-3.8-flash-high"
    assert result.structured_output["summary"] == "fake task completed"


def test_background_job_returns_compact_result(tmp_path: Path) -> None:
    manager = JobManager(state_dir=tmp_path / "runs", runner_factory=runner)
    submitted = manager.submit("do the task", cwd=str(tmp_path), allow_edits=True)
    completed = manager.act(submitted["job_id"], action="wait", wait_seconds=5)
    assert completed["status"] == "SUCCESS"
    assert completed["summary"] == "fake task completed"
    assert completed["model"] == "gemini-3.8-flash-high"
    assert Path(completed["full_result_path"]).is_file()


def test_check_honors_model_override(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SUB_ANTIGRAVITY_MODEL", "gemini-3.7-flash-high")

    result = runner().check(cwd=tmp_path)

    assert result["selected_model"]["slug"] == "gemini-3.7-flash-high"


def test_permission_soft_denial_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(SubAntigravityError) as raised:
        runner().delegate("needs permission", cwd=tmp_path)

    assert raised.value.code == "PERMISSION_REQUIRED"


def test_empty_success_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(SubAntigravityError) as raised:
        runner().delegate("empty result", cwd=tmp_path)

    assert raised.value.code == "EMPTY_RESULT"


def test_json_print_preserves_unicode_and_permission_flag(tmp_path: Path) -> None:
    unicode_result = runner().delegate("中文正常", cwd=tmp_path)
    permission_result = runner().delegate(
        "report permissions",
        cwd=tmp_path,
        dangerously_skip_permissions=True,
    )

    assert unicode_result.response == "completed: 中文正常"
    assert permission_result.response == "skipped"
