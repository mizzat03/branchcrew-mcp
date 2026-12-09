"""Integration tests using real temporary Git repositories and a stub Python harness."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from branchcrew.config import WORKTREE_DIR_PREFIX
from branchcrew.server import (
    cleanup_subagent_branch,
    delegate_isolated_task,
    explore_repo,
)


def _git(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )


def _init_temp_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.name", "BranchCrew Test")
    _git(repo, "config", "user.email", "test@branchcrew.local")
    _git(repo, "config", "commit.gpgsign", "false")
    (repo / "README.md").write_text("# Test Repo\n", encoding="utf-8")
    _git(repo, "add", "README.md")
    _git(repo, "commit", "-m", "initial commit")
    return repo


def _install_stub_harness(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Create cross-platform opencode/codex stub shims on PATH."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()

    stub_py = bin_dir / "stub_harness.py"
    stub_py.write_text(
        """import sys
from pathlib import Path

args = sys.argv[1:]
prompt = args[-1] if args else ""

if "--agent" in args and "explorer" in args:
    print("README.md:1 - Test repo entry")
    sys.exit(0)

if "--sandbox" in args and "read-only" in args:
    print("README.md:1 - Codex read-only scan")
    sys.exit(0)

if "FAIL_AGENT" in prompt:
    Path("partial.txt").write_text("partial work\\n", encoding="utf-8")
    print("Simulated agent error", file=sys.stderr)
    sys.exit(2)

if "NO_CHANGES" in prompt:
    print("Nothing needed")
    sys.exit(0)

Path("feature.txt").write_text(f"implemented: {prompt}\\n", encoding="utf-8")
print("Implemented feature.txt cleanly.")
sys.exit(0)
""",
        encoding="utf-8",
    )

    for name in ("opencode", "codex"):
        if os.name == "nt":
            shim = bin_dir / f"{name}.cmd"
            shim.write_text(
                f'@echo off\r\n"{sys.executable}" "{stub_py}" %*\r\n',
                encoding="utf-8",
            )
        else:
            shim = bin_dir / name
            shim.write_text(
                f'#!/bin/sh\nexec "{sys.executable}" "{stub_py}" "$@"\n',
                encoding="utf-8",
            )
            shim.chmod(0o755)

    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")


def _extract_branch(result_text: str) -> str:
    for line in result_text.splitlines():
        if line.startswith("Branch: "):
            return line.removeprefix("Branch: ").strip()
    raise AssertionError(f"Branch line not found in:\n{result_text}")


def _list_worktree_dirs() -> list[Path]:
    temp_root = Path(tempfile.gettempdir())
    return [
        p for p in temp_root.iterdir() if p.is_dir() and p.name.startswith(WORKTREE_DIR_PREFIX)
    ]


def test_dirty_working_tree_rejected_cleanly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _init_temp_repo(tmp_path)
    _install_stub_harness(tmp_path, monkeypatch)

    (repo / "dirty.txt").write_text("uncommitted", encoding="utf-8")

    result = delegate_isolated_task(
        task="Add feature",
        repo_dir=str(repo),
        auto_format=False,
    )

    assert "Status: ABORTED" in result
    assert "Uncommitted changes" in result


def test_delegate_isolated_task_commits_and_cleans_worktree(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _init_temp_repo(tmp_path)
    _install_stub_harness(tmp_path, monkeypatch)
    before_wt = set(_list_worktree_dirs())

    result = delegate_isolated_task(
        task="Create feature.txt",
        repo_dir=str(repo),
        agent="fast-worker",
        harness="opencode",
        auto_format=False,
    )

    assert "Status: OK" in result
    branch = _extract_branch(result)
    assert branch.startswith("subagent/")
    assert "feature.txt" in result

    # Worktree directory must be removed after completion.
    after_wt = set(_list_worktree_dirs())
    assert after_wt == before_wt

    # Main working tree must remain untouched.
    assert not (repo / "feature.txt").exists()

    # Branch must contain the committed file.
    show = _git(repo, "show", f"{branch}:feature.txt")
    assert "implemented: Create feature.txt" in show.stdout

    # cleanup_subagent_branch deletes the branch cleanly.
    cleanup_res = cleanup_subagent_branch(branch, str(repo), force=True)
    assert "Status: OK" in cleanup_res

    branches = _git(repo, "branch", "--list", branch).stdout.strip()
    assert branches == ""


def test_delegate_isolated_task_cleans_worktree_on_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _init_temp_repo(tmp_path)
    _install_stub_harness(tmp_path, monkeypatch)
    before_wt = set(_list_worktree_dirs())

    result = delegate_isolated_task(
        task="FAIL_AGENT",
        repo_dir=str(repo),
        test_command=f'"{sys.executable}" -c "import sys; print(\'test failed\'); sys.exit(1)"',
        auto_format=False,
    )

    assert "Status: FAILED" in result
    assert "Agent Exit Code: 2" in result
    assert "Test Exit Code: 1" in result
    assert "Simulated agent error" in result
    assert "test failed" in result

    # Worktree directory must still be removed even on failure.
    after_wt = set(_list_worktree_dirs())
    assert after_wt == before_wt


def test_empty_diff_leaves_no_orphan_branch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _init_temp_repo(tmp_path)
    _install_stub_harness(tmp_path, monkeypatch)

    result = delegate_isolated_task(
        task="NO_CHANGES",
        repo_dir=str(repo),
        auto_format=False,
    )

    assert "Status: OK" in result
    assert "Branch: none (no changes committed)" in result

    subagent_branches = _git(repo, "branch", "--list", "subagent/*").stdout.strip()
    assert subagent_branches == ""


def test_explore_repo_with_stub_harness(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _init_temp_repo(tmp_path)
    _install_stub_harness(tmp_path, monkeypatch)

    res_opencode = explore_repo("Where is README?", str(repo), harness="opencode")
    assert "Status: OK" in res_opencode
    assert "README.md:1" in res_opencode

    res_codex = explore_repo("Where is README?", str(repo), harness="codex")
    assert "Status: OK" in res_codex
    assert "README.md:1" in res_codex
