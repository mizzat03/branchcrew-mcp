# AGENTS.md — branchcrew-mcp

## Communication Style
- Explain things in **clear, concise plain English** without being overly technical.
- If a deeper or more technical explanation is needed, the user will ask for it.

## Git & Commit Workflow
- **Always commit after completing executed work.**
- Match the style and format of previous commits in this repository (Conventional Commits):
  - Subject line: `<type>: <concise summary>` (e.g., `feat:`, `fix:`, `test:`, `docs:`, `chore:`)
  - Optional short body and bullet list summarizing the changes when multiple areas are touched.
- Check `git log -n 5` before committing if you need a reminder of the repo's commit format.

## Project Structure
- `src/branchcrew/server.py` — MCP stdio server (`explore_repo`, `delegate_isolated_task`, `cleanup_subagent_branch`).
- `src/branchcrew/git_ops.py` — Git pre-flight checks, temporary worktree lifecycle, staging/committing, and `subagent/*` branch deletion guards.
- `src/branchcrew/harness.py` — CLI command builders (`opencode` / `codex`), safe subprocess execution, timeouts, and output truncation.
- `src/branchcrew/formatting.py` — Extension-based auto-formatting (`gofmt`, `ruff`, `rustfmt`, `prettier`) on changed files.
- `src/branchcrew/config.py` — Shared constants, type aliases, output caps, and stderr-only logging.
- `tests/` — Offline unit, integration, and MCP client tests (`uv run pytest -v`).
- `examples/` — Reference configs and templates for Antigravity and OpenCode.

## Codebase Invariants
- **Never write logs to `stdout`**: `stdout` is reserved exclusively for MCP JSON-RPC traffic. Always use `get_logger(__name__)` from `branchcrew.config` (`stderr` only).
- **Avoid `shell=True`**: Resolve CLI binaries with `shutil.which()` and pass argument lists.
- **Keep branch deletion restricted**: `cleanup_subagent_branch` must only ever allow `subagent/*` branches.
- **Always clean up worktrees**: Worktree removal must stay in a `finally:` block so temporary directories are not left behind on errors.
- **Keep tests offline and self-contained**: Temporary Git repos in tests must set `commit.gpgsign false` so they pass regardless of global signing settings.
