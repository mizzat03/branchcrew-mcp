"""Subprocess resolution, CLI command construction, execution, and output capping."""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from branchcrew.config import (
    MAX_ERROR_LINES,
    MAX_SUMMARY_CHARS,
    HarnessName,
    WorkerAgent,
    get_logger,
)

logger = get_logger(__name__)

_SHELL_OPERATORS = ("&&", "||", "|", ";", ">", "<")


@dataclass(slots=True)
class CommandResult:
    """Captured result from running a subprocess."""

    returncode: int
    stdout: str
    stderr: str
    timed_out: bool = False


def resolve_binary(name: str) -> str:
    """Resolve a CLI binary via shutil.which so Windows .exe/.cmd shims run cleanly."""
    resolved = shutil.which(name)
    if not resolved:
        raise FileNotFoundError(
            f"Required CLI '{name}' was not found on PATH. "
            f"Install '{name}' or ensure its directory is on PATH."
        )
    return resolved


def truncate_text(text: str, max_chars: int = MAX_SUMMARY_CHARS) -> str:
    """Trim surrounding whitespace and cap text length with a clear marker."""
    cleaned = text.strip()
    if len(cleaned) <= max_chars:
        return cleaned
    marker = "\n... [truncated]"
    keep = max(0, max_chars - len(marker))
    return cleaned[:keep].rstrip() + marker


def tail_lines(text: str, max_lines: int = MAX_ERROR_LINES) -> str:
    """Return at most the last max_lines lines of text."""
    cleaned = text.strip()
    if not cleaned:
        return ""
    lines = cleaned.splitlines()
    if len(lines) <= max_lines:
        return cleaned
    return "... [earlier lines omitted]\n" + "\n".join(lines[-max_lines:])


def build_explore_prompt(question: str) -> str:
    """Wrap an exploration query with strict read-only and conciseness instructions."""
    return (
        "Read-only codebase discovery task. Do NOT modify any files.\n"
        "Return a concise `file:line` map and architectural summary (max ~20 lines) "
        "answering the question below.\n\n"
        f"Question: {question.strip()}"
    )


def build_explore_command(harness: HarnessName, prompt: str) -> list[str]:
    """Build the read-only CLI command for opencode or codex."""
    if harness == "opencode":
        # Prompt must be positional; never pass -p (which means --password).
        return [resolve_binary("opencode"), "run", "--agent", "explorer", prompt]
    if harness == "codex":
        return [resolve_binary("codex"), "exec", "--sandbox", "read-only", prompt]
    raise ValueError(f"Unsupported harness: {harness!r}")


def build_worker_command(
    harness: HarnessName, agent: WorkerAgent, task: str
) -> list[str]:
    """Build the headless worker CLI command for opencode or codex."""
    if harness == "opencode":
        # Prompt must be positional; never pass -p (which means --password).
        return [resolve_binary("opencode"), "run", "--agent", agent, task]
    if harness == "codex":
        return [resolve_binary("codex"), "exec", "--sandbox", "workspace-write", task]
    raise ValueError(f"Unsupported harness: {harness!r}")


def _decode_output(data: str | bytes | None) -> str:
    """Normalize subprocess output to a string."""
    if data is None:
        return ""
    if isinstance(data, bytes):
        return data.decode("utf-8", errors="replace")
    return data


def run_subprocess(
    args: list[str],
    cwd: Path,
    timeout_seconds: int,
) -> CommandResult:
    """Execute a command without shell=True and capture UTF-8 output safely."""
    logger.info("Running command in %s: %s", cwd, args[0])
    try:
        completed = subprocess.run(
            args,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_seconds,
            shell=False,
        )
        return CommandResult(
            returncode=completed.returncode,
            stdout=completed.stdout or "",
            stderr=completed.stderr or "",
            timed_out=False,
        )
    except subprocess.TimeoutExpired as exc:
        logger.warning("Command timed out after %ss: %s", timeout_seconds, args[0])
        return CommandResult(
            returncode=124,
            stdout=_decode_output(exc.stdout),
            stderr=(
                _decode_output(exc.stderr)
                + f"\nCommand timed out after {timeout_seconds}s."
            ).strip(),
            timed_out=True,
        )


def run_test_command(
    test_command: str,
    cwd: Path,
    timeout_seconds: int,
) -> CommandResult:
    """Run an optional test command inside cwd, avoiding shell=True when possible."""
    cmd = test_command.strip()
    if not cmd:
        return CommandResult(returncode=0, stdout="", stderr="", timed_out=False)

    has_shell_ops = any(op in cmd for op in _SHELL_OPERATORS)
    if not has_shell_ops:
        parts = shlex.split(cmd, posix=(os.name != "nt"))
        if parts:
            resolved = shutil.which(parts[0])
            if resolved:
                parts[0] = resolved
            return run_subprocess(parts, cwd=cwd, timeout_seconds=timeout_seconds)

    logger.info("Running shell test command in %s", cwd)
    try:
        completed = subprocess.run(
            cmd,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_seconds,
            shell=True,
        )
        return CommandResult(
            returncode=completed.returncode,
            stdout=completed.stdout or "",
            stderr=completed.stderr or "",
            timed_out=False,
        )
    except subprocess.TimeoutExpired as exc:
        return CommandResult(
            returncode=124,
            stdout=_decode_output(exc.stdout),
            stderr=(
                _decode_output(exc.stderr)
                + f"\nTest command timed out after {timeout_seconds}s."
            ).strip(),
            timed_out=True,
        )
