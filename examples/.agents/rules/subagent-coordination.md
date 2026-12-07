---
trigger: model_decision
description: Guidelines for decomposing tasks into disjoint worktrees, resolving merge conflicts, and maintaining CLI session hygiene.
---

# Subagent Coordination & CLI Hygiene

## File-Boundary Decomposition
- Before dispatching parallel `delegate_isolated_task` calls, partition the work by module or directory so no two workers edit the same file.
- If a shared interface (e.g., types or API schema) must change first, land that interface commit on the base branch before fanning out parallel workers.

## Merge Conflict Handling
- Merge `subagent/<run_id>` branches one at a time using `git merge --no-ff subagent/<run_id>`.
- If a conflict occurs:
  1. Inspect both sides (`git diff --ours` / `git diff --theirs`).
  2. Resolve manually in the main workspace or abort (`git merge --abort`) and re-delegate a single `deep-worker` task with the combined context.
  3. Always re-run tests after resolving any conflict, then call `cleanup_subagent_branch`.

## Antigravity CLI Hygiene
- `/fork`: Branch the conversation before risky experiments so the main cache prefix stays intact.
- `/compact`: Summarize older turns once context grows large, keeping active file paths and branch names.
- `/btw`: Ask quick side questions without polluting the main planning thread.
