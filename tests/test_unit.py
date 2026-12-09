"""Unit tests for CLI argument construction, truncation, formatting, and branch guards."""

from __future__ import annotations

from pathlib import Path

import pytest

from branchcrew.formatting import auto_format_files
from branchcrew.git_ops import validate_subagent_branch_name
from branchcrew.harness import (
    build_explore_command,
    build_explore_prompt,
    build_worker_command,
    tail_lines,
    truncate_text,
)
from branchcrew.server import cleanup_subagent_branch


def test_build_explore_command_opencode_positional_no_password_flag(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "branchcrew.harness.resolve_binary",
        lambda name: f"/usr/bin/{name}",
    )
    prompt = build_explore_prompt("Where is auth handled?")
    cmd = build_explore_command("opencode", prompt)

    assert cmd == ["/usr/bin/opencode", "run", "--agent", "explorer", prompt]
    assert "-p" not in cmd


def test_build_explore_command_codex_readonly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "branchcrew.harness.resolve_binary",
        lambda name: f"/usr/bin/{name}",
    )
    prompt = build_explore_prompt("Map the database layer")
    cmd = build_explore_command("codex", prompt)

    assert cmd == ["/usr/bin/codex", "exec", "--sandbox", "read-only", prompt]


@pytest.mark.parametrize("agent", ["fast-worker", "deep-worker"])
def test_build_worker_command_opencode(
    monkeypatch: pytest.MonkeyPatch,
    agent: str,
) -> None:
    monkeypatch.setattr(
        "branchcrew.harness.resolve_binary",
        lambda name: f"/usr/bin/{name}",
    )
    cmd = build_worker_command("opencode", agent, "Add unit tests")  # type: ignore[arg-type]

    assert cmd == ["/usr/bin/opencode", "run", "--agent", agent, "Add unit tests"]
    assert "-p" not in cmd


def test_build_worker_command_codex_workspace_write(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "branchcrew.harness.resolve_binary",
        lambda name: f"/usr/bin/{name}",
    )
    cmd = build_worker_command("codex", "fast-worker", "Fix bug")

    assert cmd == ["/usr/bin/codex", "exec", "--sandbox", "workspace-write", "Fix bug"]


def test_truncate_text_caps_output() -> None:
    long_text = "x" * 3000
    capped = truncate_text(long_text, max_chars=2500)

    assert len(capped) <= 2500
    assert capped.endswith("... [truncated]")


def test_tail_lines_caps_to_last_n_lines() -> None:
    lines = "\n".join(f"line-{i}" for i in range(50))
    tailed = tail_lines(lines, max_lines=30)
    result_lines = tailed.splitlines()

    assert result_lines[0] == "... [earlier lines omitted]"
    assert result_lines[-1] == "line-49"
    assert len(result_lines) == 31

def test_auto_format_files_runs_rustfmt_on_rs_files(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    (tmp_path / "main.rs").write_text("fn main(){}\n", encoding="utf-8")

    calls: list[list[str]] = []

    def fake_which(binary: str) -> str | None:
        return f"/usr/bin/{binary}" if binary == "rustfmt" else None

    def fake_run(args: list[str], cwd: Path, timeout_seconds: int):  # type: ignore[no-untyped-def]
        calls.append(args)
        from branchcrew.harness import CommandResult

        return CommandResult(returncode=0, stdout="", stderr="")

    monkeypatch.setattr("branchcrew.formatting.shutil.which", fake_which)
    monkeypatch.setattr("branchcrew.formatting.run_subprocess", fake_run)

    ran = auto_format_files(tmp_path, ["main.rs"])

    assert ran == ["rustfmt"]
    assert calls == [["/usr/bin/rustfmt", "main.rs"]]
    
def test_auto_format_files_runs_only_for_existing_matching_files(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    (tmp_path / "app.py").write_text("x=1\n", encoding="utf-8")
    (tmp_path / "notes.txt").write_text("hello\n", encoding="utf-8")
    # deleted.py does not exist on disk and must be skipped.

    calls: list[list[str]] = []

    def fake_which(binary: str) -> str | None:
        return f"/usr/bin/{binary}" if binary == "ruff" else None

    def fake_run(args: list[str], cwd: Path, timeout_seconds: int):  # type: ignore[no-untyped-def]
        calls.append(args)
        from branchcrew.harness import CommandResult

        return CommandResult(returncode=0, stdout="", stderr="")

    monkeypatch.setattr("branchcrew.formatting.shutil.which", fake_which)
    monkeypatch.setattr("branchcrew.formatting.run_subprocess", fake_run)

    ran = auto_format_files(tmp_path, ["app.py", "deleted.py", "notes.txt"])

    assert ran == ["ruff"]
    assert calls == [["/usr/bin/ruff", "format", "app.py"]]



@pytest.mark.parametrize(
    "bad_branch",
    [
        "main",
        "master",
        "feature/foo",
        "subagent/",
        "subagent/-D",
        "subagent/foo..bar",
        "subagent/has space",
    ],
)
def test_cleanup_subagent_branch_rejects_invalid_names(
    tmp_path: Path, bad_branch: str
) -> None:
    with pytest.raises(ValueError):
        validate_subagent_branch_name(bad_branch)

    response = cleanup_subagent_branch(bad_branch, str(tmp_path))
    assert response.startswith("Status: ERROR")
