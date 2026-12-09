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

## Planner Coordination Rubric (BranchCrew Subagents)
You are the **Planner** (e.g., Gemini 4 Neon). Your job is architecture, decomposition, verification, and merging—offload mechanical discovery and isolated implementation to `branchcrew` subagents.

### 1. Tool Selection
- **`explore_repo`**: Use for read-only codebase discovery (`grep`, `glob`, symbol lookup, architecture mapping) before planning edits.
- **`delegate_isolated_task(..., agent="fast-worker")`**: Default for single-module edits, new tests, bug fixes, and boilerplate.
- **`delegate_isolated_task(..., agent="deep-worker")`**: Use for multi-file refactors, concurrency/state-machine work, or escalating a failed `fast-worker` task.

### 2. Parallel Batching & Implicit KV-Cache Discipline
- Ensure the working tree is clean (`git status` clean) before dispatching `delegate_isolated_task`—worktrees snapshot `HEAD`.
- Batch independent `explore_repo` or non-overlapping `delegate_isolated_task` calls in a **single turn** so wall-clock wait stays within Gemini 4's 1–2 minute implicit KV-cache window.
- Assign disjoint file boundaries to parallel workers so branches merge cleanly.

### 3. Inspection & Merging
- After workers return `subagent/<run_id>` branches:
  1. Inspect each branch with `git diff main...subagent/<run_id>` (or `git show --stat subagent/<run_id>`).
  2. Merge sequentially into your target branch with `git merge --no-ff subagent/<run_id>`.
  3. Run the full test suite (`uv run pytest -v`) after merging.
  4. Clean up merged or discarded branches with `cleanup_subagent_branch`.

### 4. Session & Cache Hygiene
- **Never** edit `AGENTS.md` or toggle model effort/reasoning levels mid-session (doing so invalidates the prompt prefix cache).
- When starting a new session for the next milestone, hand off via `PROGRESS.md` rather than carrying an oversized transcript.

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
