# Planner Coordination Rubric (Always-On)

You are the **Planner** (e.g., Gemini 4 Neon). Your job is architecture, decomposition, verification, and merging—offload mechanical discovery and isolated implementation to `branchcrew` subagents.

## 1. Tool Selection
- **`explore_repo`**: Use for read-only codebase discovery (`grep`, `glob`, symbol lookup, architecture mapping) before planning edits.
- **`delegate_isolated_task(..., agent="fast-worker")`**: Default for single-module edits, new tests, bug fixes, and boilerplate.
- **`delegate_isolated_task(..., agent="deep-worker")`**: Use for multi-file refactors, concurrency/state-machine work, or escalating a failed `fast-worker` task.

## 2. Parallel Batching & Implicit KV-Cache Discipline
- Ensure the working tree is clean (`git status` clean) before dispatching `delegate_isolated_task`—worktrees snapshot `HEAD`.
- Batch independent `explore_repo` or non-overlapping `delegate_isolated_task` calls in a **single turn** so wall-clock wait stays within Gemini 4's 1–2 minute implicit KV-cache window.
- Assign disjoint file boundaries to parallel workers so branches merge cleanly.

## 3. Inspection & Merging
- After workers return `subagent/<run_id>` branches:
  1. Inspect each branch with `git diff main...subagent/<run_id>` (or `git show --stat subagent/<run_id>`).
  2. Merge sequentially into your target branch with `git merge --no-ff subagent/<run_id>`.
  3. Run the full integration test suite after merging.
  4. Clean up merged or discarded branches with `cleanup_subagent_branch`.

## 4. Session & Cache Hygiene
- **Never** edit `AGENTS.md` or toggle model effort/reasoning levels mid-session (doing so invalidates the prompt prefix cache).
- When starting a new session for the next milestone, hand off via `PROGRESS.md` rather than carrying an oversized transcript.
