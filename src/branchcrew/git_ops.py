"""Git pre-flight validation, isolated worktree lifecycle, commit, and cleanup."""

from __future__ import annotations

import re
import shutil
import tempfile
from pathlib import Path

from branchcrew.config import (
    SUBAGENT_BRANCH_PREFIX,
    WORKTREE_DIR_PREFIX,
    get_logger,
)
from branchcrew.harness import CommandResult, resolve_binary, run_subprocess

logger = get_logger(__name__)


class GitError(RuntimeError):
    """Raised when a Git pre-flight or worktree operation fails."""


def run_git(
    args: list[str], cwd: Path, timeout_seconds: int = 60
) -> CommandResult:
    """Run a git subcommand inside cwd without shell=True."""
    git_bin = resolve_binary("git")
    return run_subprocess([git_bin, *args], cwd=cwd, timeout_seconds=timeout_seconds)


def validate_repo_preflight(repo_dir: Path) -> None:
    """Ensure repo_dir is a clean Git repository with at least one commit."""
    if not repo_dir.is_dir():
        raise GitError(f"Repository directory does not exist: {repo_dir}")

    inside = run_git(["rev-parse", "--is-inside-work-tree"], cwd=repo_dir)
    if inside.returncode != 0 or inside.stdout.strip().lower() != "true":
        raise GitError(
            f"Directory is not a Git repository: {repo_dir}. "
            f"{inside.stderr.strip()}"
        )

    head_check = run_git(["rev-parse", "--verify", "HEAD"], cwd=repo_dir)
    if head_check.returncode != 0:
        raise GitError(
            f"Repository at {repo_dir} has no commits yet. "
            "Create an initial commit before delegating worktree tasks."
        )

    status = run_git(["status", "--porcelain"], cwd=repo_dir)
    if status.returncode != 0:
        raise GitError(f"Failed to check git status: {status.stderr.strip()}")

    if status.stdout.strip():
        raise GitError(
            "Uncommitted changes detected in repository. "
            "Commit or stash your changes first because `git worktree add ... HEAD` "
            "only snapshots committed state."
        )


def create_worktree(repo_dir: Path, run_id: str) -> tuple[str, Path]:
    """Create an isolated worktree and branch `subagent/<run_id>` from HEAD."""
    branch_name = f"{SUBAGENT_BRANCH_PREFIX}{run_id}"
    worktree_dir = Path(tempfile.gettempdir()) / f"{WORKTREE_DIR_PREFIX}{run_id}"

    result = run_git(
        ["worktree", "add", "-b", branch_name, str(worktree_dir), "HEAD"],
        cwd=repo_dir,
    )
    if result.returncode != 0:
        raise GitError(
            f"Failed to create worktree at {worktree_dir} on branch {branch_name}: "
            f"{result.stderr.strip()}"
        )
    return branch_name, worktree_dir


def list_changed_files(worktree_dir: Path) -> list[str]:
    """List modified tracked files and untracked non-ignored files in worktree."""
    changed: list[str] = []
    seen: set[str] = set()

    for cmd in (
        ["diff", "--name-only"],
        ["ls-files", "--others", "--exclude-standard"],
    ):
        res = run_git(cmd, cwd=worktree_dir)
        if res.returncode == 0:
            for line in res.stdout.splitlines():
                rel = line.strip()
                if rel and rel not in seen:
                    seen.add(rel)
                    changed.append(rel)
    return changed


def _sanitize_commit_summary(task: str, max_len: int = 72) -> str:
    """Collapse whitespace and control characters into a clean single-line summary."""
    collapsed = re.sub(r"\s+", " ", task).strip()
    cleaned = "".join(ch for ch in collapsed if ch >= " " and ch != "`")
    if not cleaned:
        return "automated changes"
    if len(cleaned) <= max_len:
        return cleaned
    return cleaned[: max_len - 3].rstrip() + "..."


def stage_and_commit(
    worktree_dir: Path, run_id: str, task: str
) -> tuple[bool, str]:
    """Stage all changes in worktree and commit if the index is non-empty.

    Returns (committed, diff_stat).
    """
    add_res = run_git(["add", "-A"], cwd=worktree_dir)
    if add_res.returncode != 0:
        raise GitError(f"git add -A failed: {add_res.stderr.strip()}")

    quiet_res = run_git(["diff", "--cached", "--quiet"], cwd=worktree_dir)
    if quiet_res.returncode == 0:
        return False, ""

    stat_res = run_git(["diff", "--cached", "--stat"], cwd=worktree_dir)
    diff_stat = stat_res.stdout.strip() if stat_res.returncode == 0 else ""

    summary = _sanitize_commit_summary(task)
    commit_msg = f"subagent({run_id}): {summary}"
    commit_res = run_git(["commit", "-m", commit_msg], cwd=worktree_dir)
    if commit_res.returncode != 0:
        raise GitError(f"git commit failed: {commit_res.stderr.strip()}")

    return True, diff_stat


def remove_worktree(repo_dir: Path, worktree_dir: Path) -> None:
    """Remove a worktree directory and prune stale metadata (Windows-safe)."""
    res = run_git(
        ["worktree", "remove", "--force", str(worktree_dir)],
        cwd=repo_dir,
    )
    if res.returncode != 0:
        logger.warning(
            "git worktree remove --force returned %s: %s",
            res.returncode,
            res.stderr.strip(),
        )

    if worktree_dir.exists():
        shutil.rmtree(worktree_dir, ignore_errors=True)

    prune_res = run_git(["worktree", "prune"], cwd=repo_dir)
    if prune_res.returncode != 0:
        logger.warning("git worktree prune failed: %s", prune_res.stderr.strip())


def validate_subagent_branch_name(branch_name: str) -> None:
    """Validate that branch_name strictly targets a `subagent/*` branch."""
    if not branch_name.startswith(SUBAGENT_BRANCH_PREFIX):
        raise ValueError(
            f"Refusing to delete '{branch_name}': only branches starting with "
            f"'{SUBAGENT_BRANCH_PREFIX}' may be deleted."
        )
    suffix = branch_name[len(SUBAGENT_BRANCH_PREFIX) :]
    if (
        not suffix
        or suffix.startswith("-")
        or ".." in branch_name
        or any(ch.isspace() for ch in branch_name)
    ):
        raise ValueError(f"Invalid subagent branch name: '{branch_name}'.")


def delete_subagent_branch(
    repo_dir: Path, branch_name: str, force: bool = False
) -> str:
    """Delete a `subagent/*` branch from repo_dir."""
    validate_subagent_branch_name(branch_name)
    if not repo_dir.is_dir():
        raise GitError(f"Repository directory does not exist: {repo_dir}")

    flag = "-D" if force else "-d"
    res = run_git(["branch", flag, branch_name], cwd=repo_dir)
    if res.returncode != 0:
        raise GitError(
            f"Failed to delete branch '{branch_name}': {res.stderr.strip()}"
        )
    return res.stdout.strip() or f"Deleted branch {branch_name}."
