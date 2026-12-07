"""MCP stdio server exposing explore_repo, delegate_isolated_task, and cleanup_subagent_branch."""

from __future__ import annotations

import uuid
from pathlib import Path

from mcp.server import MCPServer

from branchcrew.config import (
    MAX_EXPLORE_CHARS,
    MAX_SUMMARY_CHARS,
    HarnessName,
    WorkerAgent,
    get_logger,
)
from branchcrew.formatting import auto_format_files
from branchcrew.git_ops import (
    GitError,
    create_worktree,
    delete_subagent_branch,
    list_changed_files,
    remove_worktree,
    stage_and_commit,
    validate_repo_preflight,
)
from branchcrew.harness import (
    build_explore_command,
    build_explore_prompt,
    build_worker_command,
    run_subprocess,
    run_test_command,
    tail_lines,
    truncate_text,
)

logger = get_logger(__name__)

mcp = MCPServer("branchcrew")


@mcp.tool()
def explore_repo(
    question: str,
    repo_dir: str,
    harness: HarnessName = "opencode",
    timeout_seconds: int = 120,
) -> str:
    """Run a read-only codebase scan using an explorer subagent.

    Offloads grep, glob, and architecture mapping onto the subagent's quota
    and returns a concise file:line map and summary.
    """
    repo_path = Path(repo_dir).resolve()
    if not repo_path.is_dir():
        return f"Status: ERROR\nReason: Repository directory does not exist: {repo_path}"

    prompt = build_explore_prompt(question)
    try:
        cmd = build_explore_command(harness, prompt)
    except (FileNotFoundError, ValueError) as exc:
        return f"Status: ERROR\nReason: {exc}"

    result = run_subprocess(cmd, cwd=repo_path, timeout_seconds=timeout_seconds)
    status = "OK" if result.returncode == 0 else ("TIMEOUT" if result.timed_out else "FAILED")

    parts = [
        f"Status: {status} (exit_code={result.returncode}, harness={harness})",
    ]
    stdout_capped = truncate_text(result.stdout, max_chars=MAX_EXPLORE_CHARS)
    if stdout_capped:
        parts.append(f"Summary:\n{stdout_capped}")
    if result.returncode != 0 and result.stderr.strip():
        parts.append(f"Stderr (last lines):\n{tail_lines(result.stderr)}")

    return "\n\n".join(parts)


@mcp.tool()
def delegate_isolated_task(
    task: str,
    repo_dir: str,
    agent: WorkerAgent = "fast-worker",
    harness: HarnessName = "opencode",
    test_command: str = "",
    auto_format: bool = True,
    timeout_seconds: int = 300,
) -> str:
    """Execute a coding task in an isolated Git worktree and commit changes to subagent/<id>.

    Validates a clean working tree, creates an ephemeral worktree, runs the headless
    coding harness, optionally executes test_command, auto-formats modified files,
    commits results to subagent/<run_id>, and always cleans up the worktree directory.
    """
    repo_path = Path(repo_dir).resolve()
    try:
        validate_repo_preflight(repo_path)
    except (GitError, FileNotFoundError) as exc:
        return f"Status: ABORTED\nReason: {exc}"

    run_id = uuid.uuid4().hex[:8]
    branch_name = ""
    worktree_dir: Path | None = None
    committed = False
    diff_stat = ""
    formatters_ran: list[str] = []
    commit_error = ""

    try:
        branch_name, worktree_dir = create_worktree(repo_path, run_id)
    except (GitError, FileNotFoundError) as exc:
        return f"Status: ERROR\nReason: {exc}"

    try:
        try:
            cmd = build_worker_command(harness, agent, task)
        except (FileNotFoundError, ValueError) as exc:
            return f"Status: ERROR\nBranch: none\nReason: {exc}"

        agent_result = run_subprocess(
            cmd, cwd=worktree_dir, timeout_seconds=timeout_seconds
        )

        test_result = None
        if test_command.strip():
            test_result = run_test_command(
                test_command, cwd=worktree_dir, timeout_seconds=timeout_seconds
            )

        changed_files = list_changed_files(worktree_dir)
        if auto_format and changed_files:
            formatters_ran = auto_format_files(worktree_dir, changed_files)

        try:
            committed, diff_stat = stage_and_commit(worktree_dir, run_id, task)
        except GitError as exc:
            commit_error = str(exc)

    finally:
        if worktree_dir is not None:
            remove_worktree(repo_path, worktree_dir)
        if not committed and branch_name:
            try:
                delete_subagent_branch(repo_path, branch_name, force=True)
            except (GitError, ValueError) as exc:
                logger.warning(
                    "Failed to delete empty branch %s: %s", branch_name, exc
                )

    tests_ok = test_result is None or test_result.returncode == 0
    if commit_error:
        overall_status = "ERROR"
    elif agent_result.returncode == 0 and tests_ok:
        overall_status = "OK"
    elif agent_result.timed_out or (test_result is not None and test_result.timed_out):
        overall_status = "TIMEOUT"
    else:
        overall_status = "FAILED"

    branch_display = branch_name if committed else "none (no changes committed)"
    lines = [
        f"Status: {overall_status}",
        f"Branch: {branch_display}",
        f"Agent Exit Code: {agent_result.returncode} (harness={harness}, agent={agent})",
    ]
    if test_result is not None:
        lines.append(f"Test Exit Code: {test_result.returncode}")
    if formatters_ran:
        lines.append(f"Auto-Formatted With: {', '.join(formatters_ran)}")
    if commit_error:
        lines.append(f"Commit Error: {commit_error}")
    if diff_stat:
        lines.append(f"Diff Stat:\n{diff_stat}")
    elif not committed:
        lines.append("Diff Stat: (no file changes)")

    agent_summary = truncate_text(agent_result.stdout, max_chars=MAX_SUMMARY_CHARS)
    if agent_summary:
        lines.append(f"Agent Output:\n{agent_summary}")

    if agent_result.returncode != 0 and agent_result.stderr.strip():
        lines.append(f"Agent Stderr (last 30 lines):\n{tail_lines(agent_result.stderr)}")

    if test_result is not None and test_result.returncode != 0:
        combined_test = "\n".join(
            part for part in (test_result.stdout.strip(), test_result.stderr.strip()) if part
        )
        if combined_test:
            lines.append(f"Test Output (last 30 lines):\n{tail_lines(combined_test)}")

    return "\n\n".join(lines)


@mcp.tool()
def cleanup_subagent_branch(
    branch_name: str,
    repo_dir: str,
    force: bool = False,
) -> str:
    """Delete a subagent/* branch after merging or discarding it.

    Refuses to delete any branch that does not start with `subagent/`.
    """
    repo_path = Path(repo_dir).resolve()
    try:
        msg = delete_subagent_branch(repo_path, branch_name, force=force)
        return f"Status: OK\n{msg}"
    except (ValueError, GitError, FileNotFoundError) as exc:
        return f"Status: ERROR\nReason: {exc}"


def main() -> None:
    """Run the branchcrew MCP server over stdio."""
    logger.info("Starting branchcrew MCP server over stdio")
    mcp.run()


if __name__ == "__main__":
    main()
