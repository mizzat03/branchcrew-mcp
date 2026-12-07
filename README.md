# branchcrew-mcp

A cross-platform, provider-agnostic local `stdio` **Model Context Protocol (MCP)** server and rule suite that lets an Antigravity (`agy`) planner (such as Gemini 4 Neon) dispatch parallel headless coding subagents (`opencode run` or `codex exec`) inside isolated Git worktrees.

---

## Architecture

Everything runs locally on your machine. The only outbound network traffic is stateless HTTPS from your chosen CLI harness (`opencode` or `codex`) to your configured model provider.

```text
+-----------------------------------------------------------------------------+
| Local Machine (Windows / macOS / Linux)                                     |
|                                                                             |
|  +---------------------------+        stdio (JSON-RPC)                      |
|  | Antigravity (`agy`)       | <==============================> +---------+ |
|  | Planner (e.g. Gemini 4)   |                                  |branchcrew| |
|  | - AGENTS.md (always_on)   |                                  |MCP Server| |
|  | - PROGRESS.md handoffs    |                                  +----+----+ |
|  +---------------------------+                                       |      |
|                                                                      v      |
|  +---------------------------+      git worktree add -b subagent/<id>       |
|  | Main Repo Working Tree    | <-------------------------------------+      |
|  | (clean HEAD; sequential   |                                       |      |
|  |  `git merge --no-ff`)     |      +--------------------------------+---+  |
|  +---------------------------+      | Ephemeral Worktrees in <tempdir>/  |  |
|                                     |  branchcrew-wt-<id1> (fast-worker) |  |
|                                     |  branchcrew-wt-<id2> (deep-worker) |  |
|                                     +----------------+-------------------+  |
|                                                      |                      |
+------------------------------------------------------|----------------------+
                                                       | Stateless HTTPS
                                                       v (OpenAI-compatible /
                                                         Codex API)
                                              +--------------------+
                                              | External Model API |
                                              +--------------------+
```

### Exposed MCP Tools

| Tool | Purpose |
| :--- | :--- |
| `explore_repo` | Read-only codebase discovery (`opencode run --agent explorer` or `codex exec --sandbox read-only`). Offloads `grep`/`glob` scanning and returns a capped `file:line` map. |
| `delegate_isolated_task` | Validates a clean Git repo, creates `<tempdir>/branchcrew-wt-<id>` on `subagent/<id>`, runs `opencode` or `codex`, optionally runs `test_command`, auto-formats modified files (`gofmt`, `ruff format`, `prettier`), commits non-empty diffs, and always removes the worktree in `finally:`. |
| `cleanup_subagent_branch` | Safely deletes a merged or discarded branch, strictly enforcing the `subagent/*` prefix. |

---

## Antigravity Clause 6 ToS Compliance

`branchcrew-mcp` is designed for clean compliance with Antigravity Terms of Service (Clause 6):

- **Unmodified `agy` runtime:** Antigravity is never patched, wrapped, or modified.
- **Standard MCP `stdio` integration:** `branchcrew` connects solely through the documented `mcp_config.json` `stdio` server interface.
- **No OAuth extraction or inference MITM:** Subagents use your own separately configured `opencode` / `codex` credentials and endpoints over standard HTTPS—never Antigravity's internal auth tokens or inference endpoints.

---

## Gemini 4 Neon Implicit KV-Cache Preservation Strategy

Long-horizon planning sessions stay fast and inexpensive when the prompt prefix remains stable:

1. **Static `AGENTS.md` + `PROGRESS.md` handoffs:** Keep `AGENTS.md` (`examples/AGENTS.md`) static and never edit it or toggle model effort mid-session. Start fresh sessions at milestone boundaries using the compact 15–20 line `examples/PROGRESS.md` template to minimize cold-cache re-prefill costs.
2. **Sub-2-minute parallel batches:** Dispatch independent `explore_repo` and disjoint `delegate_isolated_task` calls in a **single turn** so wall-clock wait stays inside Gemini 4's 1–2 minute implicit KV-cache window.
3. **`"eager": true` MCP loading:** Keep `branchcrew` tools eagerly registered in `mcp_config.json` so tool schemas never mutate mid-conversation.
4. **Capped tool payloads:** `branchcrew` truncates agent stdout (~2,500 chars) and caps failure logs to the last 30 lines, preventing subagent verbosity from bloating the planner's context.

---

## Security & Sandboxing Model

- **Git worktree isolation:** Every `delegate_isolated_task` runs in an ephemeral `<tempdir>/branchcrew-wt-<id>` directory on a dedicated `subagent/<id>` branch. Your main working tree is never touched directly, and uncommitted changes trigger an immediate clean abort before any worktree is created.
- **No `shell=True` for harness execution:** CLI binaries (`git`, `opencode`, `codex`, formatters) are resolved via `shutil.which()` and invoked as argument lists—preventing shell-injection and handling Windows `.exe`/`.cmd` shims cleanly.
- **Permission & recursion guardrails (`examples/opencode.example.jsonc`):**
  - `"subagent_depth": 0` blocks workers from spawning recursive nested subagents.
  - Explicit `"permission"` deny rules block `rm -rf *`, `git push *`, `git reset --hard *`, `curl`/`wget`, `.env*` reads, and out-of-worktree edits.
- **Prefix-locked branch cleanup:** `cleanup_subagent_branch` refuses any branch name not starting with `subagent/`.

---

## Quickstart

### Prerequisites
- Python **3.11+**
- [`uv`](https://docs.astral.sh/uv/) (recommended) or `pip`
- `git` on `PATH`
- At least one headless harness on `PATH`: [`opencode`](https://opencode.ai/) or [`codex`](https://github.com/openai/codex)

### 1. Clone & Install

**Windows PowerShell:**
```powershell
git clone https://github.com/mizzat03/branchcrew-mcp.git
cd branchcrew-mcp
uv sync
```

**macOS / Linux:**
```bash
git clone https://github.com/mizzat03/branchcrew-mcp.git
cd branchcrew-mcp
uv sync
```

*(Alternative with `pip`: `python -m venv .venv` then activate and run `pip install -e .`)*

### 2. Configure Antigravity (`mcp_config.json`)

Copy `examples/mcp_config.example.json` into `~/.gemini/config/mcp_config.json` (on Windows: `%USERPROFILE%\.gemini\config\mcp_config.json`) and point `--directory` to your local `branchcrew-mcp` path:

```json
{
  "mcpServers": {
    "branchcrew": {
      "command": "uv",
      "args": [
        "run",
        "--directory",
        "C:\\Users\\you\\branchcrew-mcp",
        "branchcrew"
      ],
      "eager": true,
      "timeoutSeconds": 600
    }
  }
}
```

### 3. Install OpenCode Profiles & Planner Rules (Optional)

- Copy `examples/opencode.example.jsonc` to `~/.config/opencode/opencode.jsonc` and set `OPENAI_API_KEY` + your endpoint URL.
- Copy `examples/.opencode/agents/*.md` into `~/.config/opencode/agents/` (or `<your-repo>/.opencode/agents/`).
- Copy `examples/AGENTS.md` and `examples/.agents/rules/subagent-coordination.md` into your project root.

---

## Model-Tiering Guide

| Role | Tool / Agent | Recommended Model Tier | Use Case |
| :--- | :--- | :--- | :--- |
| **Planner** | Antigravity (`agy`) | Gemini 4 Neon (or frontier reasoning model) | Architecture, decomposition, `git diff` review, sequential `git merge --no-ff` |
| **Explorer** | `explore_repo` (`explorer`) | Fast low-latency models (e.g. **Nemotron 3.5 30B**, Qwen3-30B-A3B) | Read-only `grep`, `glob`, `file:line` mapping |
| **Fast Worker** | `delegate_isolated_task` (`fast-worker`) | Fast coding MoEs (e.g. **Qwen3-Coder-Next**, Devstral Small) | Single-module edits, unit tests, boilerplate |
| **Deep Worker** | `delegate_isolated_task` (`deep-worker`) | Frontier open/coding models (e.g. **DeepSeek V4.1 Flash**, **GLM 5.3 Flash**) | Multi-file refactors, concurrency, retry escalations |

---

## Development & Testing

```bash
uv sync --extra dev
uv run pytest -v
```

## License

[MIT](LICENSE)
