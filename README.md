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
| `delegate_isolated_task` | Validates a clean Git repo, creates `<tempdir>/branchcrew-wt-<id>` on `subagent/<id>`, runs `opencode` or `codex`, optionally runs `test_command`, auto-formats modified files (`gofmt`, `ruff format`, `rustfmt`, `prettier`), commits non-empty diffs, and always removes the worktree in `finally:`. |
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

## Step-by-Step Setup: Run Your Own Local MCP Server

Follow these 5 steps to install `branchcrew-mcp`, connect your model provider, and wire it into Antigravity (`agy`). Once configured, one local `branchcrew` server works across **every Git repository** on your machine.

### Prerequisites
- **Python 3.11+**
- **[`uv`](https://docs.astral.sh/uv/)** (recommended) or `pip`
- **`git`** on `PATH`
- **At least one headless CLI harness on `PATH`:** [`opencode`](https://opencode.ai/) or [`codex`](https://github.com/openai/codex)

Verify they are installed before starting:

```powershell
# Windows PowerShell
where.exe uv git opencode
```
```bash
# macOS / Linux
which uv git opencode
```

---

### Step 1: Clone & Install `branchcrew-mcp`

**Windows PowerShell:**
```powershell
git clone https://github.com/mizzat03/branchcrew-mcp.git
cd branchcrew-mcp
uv sync --extra dev
uv run pytest -v
```

**macOS / Linux:**
```bash
git clone https://github.com/mizzat03/branchcrew-mcp.git
cd branchcrew-mcp
uv sync --extra dev
uv run pytest -v
```

*(Alternative with `pip`: `python -m venv .venv`, activate it, and run `pip install -e ".[dev]"`.)*

All offline tests should pass before you continue.

---

### Step 2: Configure Your Harness (`opencode`) & API Key

> **Where does my API key go?** Never inside `branchcrew-mcp`. `branchcrew` only launches `opencode` (or `codex`), and your harness handles authentication with your model provider.

1. **Copy the OpenCode config and 3 agent profiles into your global OpenCode config directory:**

   **Windows PowerShell:**
   ```powershell
   New-Item -ItemType Directory -Force "$env:USERPROFILE\.config\opencode\agents" | Out-Null
   Copy-Item examples\opencode.example.jsonc "$env:USERPROFILE\.config\opencode\opencode.jsonc"
   Copy-Item examples\.opencode\agents\*.md "$env:USERPROFILE\.config\opencode\agents\"
   ```

   **macOS / Linux:**
   ```bash
   mkdir -p ~/.config/opencode/agents
   cp examples/opencode.example.jsonc ~/.config/opencode/opencode.jsonc
   cp examples/.opencode/agents/*.md ~/.config/opencode/agents/
   ```

2. **Point `~/.config/opencode/opencode.jsonc` at your provider and models:**
   - Set `"baseURL"` to your OpenAI-compatible endpoint URL.
   - Replace the placeholder model IDs (`provider/explorer-model-id`, etc.) with your real model IDs.
   - Update the `model:` line at the top of `explorer.md`, `fast-worker.md`, and `deep-worker.md` to match your provider/model names (for example, `my-provider/qwen3-coder-next`).
   - Keep `"subagent_depth": 0` and the `"permission"` deny block intact for safety.

3. **Set your API key as an environment variable** (matching the `{env:...}` name in your `opencode.jsonc`, e.g., `OPENAI_API_KEY`):

   **Windows PowerShell:**
   ```powershell
   setx OPENAI_API_KEY "paste-your-api-key-here"
   ```
   *(Close and reopen PowerShell and Antigravity after running `setx` so they pick up the new variable.)*

   **macOS / Linux (add to `~/.bashrc` or `~/.zshrc`):**
   ```bash
   export OPENAI_API_KEY="paste-your-api-key-here"
   ```

4. **Test OpenCode standalone before wiring into Antigravity:**
   ```powershell
   opencode run --agent explorer "Where is the MCP server started? Answer in 3 lines."
   ```
   If this prints a short answer citing `src/branchcrew/server.py`, your API key, endpoint, and `explorer` profile are working.

*(If you prefer **Codex** instead of OpenCode, authenticate `codex` normally and pass `harness="codex"` when calling tools.)*

---

### Step 3: Register `branchcrew` in Antigravity (`mcp_config.json`)

Open (or create) your global Antigravity MCP config:
- **Windows:** `%USERPROFILE%\.gemini\config\mcp_config.json`
- **macOS / Linux:** `~/.gemini/config/mcp_config.json`

Add `"branchcrew"` inside `"mcpServers"`, pointing `--directory` to the **absolute path** where you cloned this repo:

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

*(See `examples/mcp_config.example.json` for alternative `.venv` direct-Python entries if you don't use `uv`.)*

Then **restart Antigravity** (or refresh servers in **MCP Servers** settings):
- Because this config is global, `branchcrew` is now available in **every repository** you open—you never need to install it inside other repos.
- **Note:** Antigravity's **Settings → Tool Permissions → MCP tools** only shows custom allow/deny approval rules (it starts empty by default). Connected servers appear under **MCP Servers**.

---

### Step 4: Enable Automatic Delegation (Optional)

With `branchcrew` registered, you can already invoke it on demand in any chat (e.g., *"Use branchcrew to explore..."*).

To make Antigravity **automatically** act as Planner and offload work to `branchcrew` without needing to remind it:
- **Per project:** Copy `examples/AGENTS.md` (and optionally `examples/.agents/rules/subagent-coordination.md`) into the root of any repo where you want subagent delegation.
- **Globally (all repos):** Add the Planner rules from `examples/AGENTS.md` into your global Antigravity rules (`~/.gemini/config/rules/` or `~/.gemini/GEMINI.md`).

---

### Step 5: Verify End-to-End in Antigravity

Open any clean Git repository in Antigravity and run two quick checks:

1. **Read-only discovery test (`explore_repo`):**
   > *"Use `branchcrew`'s `explore_repo` tool to find where `FORMATTER_GROUPS` is defined."*
2. **Isolated worktree test (`delegate_isolated_task`):**
   - Make sure `git status` is clean first (`branchcrew` intentionally aborts on dirty working trees).
   - Prompt:
     > *"Use `branchcrew`'s `delegate_isolated_task` tool to add a brief comment in `src/branchcrew/__init__.py`."*
   - Inspect the returned branch with `git diff main...subagent/<run_id>`, merge it with `git merge --no-ff subagent/<run_id>` if you want to keep it, or delete it using `cleanup_subagent_branch`.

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
