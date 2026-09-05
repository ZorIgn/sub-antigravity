from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

from sub_antigravity import cli
from sub_antigravity.errors import SubAntigravityError
from sub_antigravity.jobs import JobManager
from sub_antigravity.runner import AgyRunner


FAKE_AGY = Path(__file__).with_name("fake_agy.py")


def runner() -> AgyRunner:
    return AgyRunner(sys.executable, command_prefix=(str(FAKE_AGY),))


def test_runner_selects_latest_flash_high(tmp_path: Path) -> None:
    result = runner().delegate("do the task", cwd=tmp_path)
    assert result.ok
    assert result.model == "gemini-3.8-flash-high"
    assert result.response == "completed: do the task"


def test_background_job_returns_compact_result(tmp_path: Path) -> None:
    manager = JobManager(state_dir=tmp_path / "runs", runner_factory=runner)
    submitted = manager.submit("do the task", cwd=str(tmp_path), allow_edits=True)
    completed = manager.act(submitted["job_id"], action="wait", wait_seconds=5)
    assert completed["status"] == "SUCCESS"
    assert completed["summary"] == "completed: do the task"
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


def test_stream_preserves_unicode_and_permission_flag(tmp_path: Path) -> None:
    unicode_result = runner().delegate("中文正常", cwd=tmp_path)
    permission_result = runner().delegate(
        "report permissions",
        cwd=tmp_path,
        dangerously_skip_permissions=True,
    )

    assert unicode_result.response == "completed: 中文正常"
    assert permission_result.response == "skipped"


def test_long_multiline_task_and_complete_response(tmp_path: Path) -> None:
    prompt = ('中文教程\n"quoted" & echo %PATH%\n' * 2000) + "尾部结束"
    manager = JobManager(state_dir=tmp_path / "runs", runner_factory=runner)
    submitted = manager.submit(prompt, cwd=str(tmp_path))
    compact = manager.act(submitted["job_id"], action="wait", wait_seconds=10)
    assert compact["status"] == "SUCCESS"
    assert compact["truncated"] is True
    complete = manager.act(submitted["job_id"], action="result", detail="response")
    assert complete["response"] == "completed: " + prompt
    assert Path(compact["response_path"]).read_text(encoding="utf-8") == complete["response"]


@pytest.mark.skipif(os.name != "nt", reason="Windows .cmd launcher")
def test_windows_wrapper_preserves_task_and_permissions(tmp_path: Path) -> None:
    wrapper = tmp_path / "agy.cmd"
    wrapper.write_text(f'@echo off\n"{sys.executable}" "{FAKE_AGY}" %*\n', encoding="ascii")
    command = AgyRunner(wrapper)
    prompt = '只改 README.md\n引号 "示例" & echo %PATH%\n' * 1000
    assert command.delegate(prompt, cwd=tmp_path).response == "completed: " + prompt.strip()
    assert command.delegate("report permissions", cwd=tmp_path).response == "skipped"


def test_cli_task_file_and_complete_output(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    prompt = '中文改稿\n保留 "代码" 与链接\n' * 1000
    source = tmp_path / "task.txt"
    output = tmp_path / "answer.md"
    source.write_text(prompt, encoding="utf-8")
    monkeypatch.setattr(cli, "AgyRunner", lambda _path: runner())
    cli.main(["direct", "--cwd", str(tmp_path), "--prompt-file", str(source), "--output", str(output)])
    assert output.read_text(encoding="utf-8") == "completed: " + prompt.strip()
