"""In-memory MCP SDK v2 Client(mcp) verification tests."""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from pathlib import Path

import pytest
from mcp import Client

from branchcrew.server import mcp


def _init_temp_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    for args in (
        ("init", "-b", "main"),
        ("config", "user.name", "BranchCrew Test"),
        ("config", "user.email", "test@branchcrew.local"),
        ("config", "commit.gpgsign", "false"),
    ):
        subprocess.run(["git", *args], cwd=str(repo), check=True, capture_output=True)
    (repo / "README.md").write_text("# Test Repo\n", encoding="utf-8")
    subprocess.run(["git", "add", "README.md"], cwd=str(repo), check=True, capture_output=True)
    subprocess.run(
        ["git", "commit", "-m", "initial commit"],
        cwd=str(repo),
        check=True,
        capture_output=True,
    )
    return repo


def _install_stub_harness(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    stub_py = bin_dir / "stub_harness.py"
    stub_py.write_text(
        'import sys\nprint("README.md:1 - MCP explorer stub")\nsys.exit(0)\n',
        encoding="utf-8",
    )
    if os.name == "nt":
        shim = bin_dir / "opencode.cmd"
        shim.write_text(
            f'@echo off\r\n"{sys.executable}" "{stub_py}" %*\r\n',
            encoding="utf-8",
        )
    else:
        shim = bin_dir / "opencode"
        shim.write_text(
            f'#!/bin/sh\nexec "{sys.executable}" "{stub_py}" "$@"\n',
            encoding="utf-8",
        )
        shim.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")


def test_mcp_client_lists_and_calls_tools(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _init_temp_repo(tmp_path)
    _install_stub_harness(tmp_path, monkeypatch)

    async def _run() -> None:
        async with Client(mcp) as client:
            tools = await client.list_tools()
            tool_names = {t.name for t in tools.tools}
            assert {
                "explore_repo",
                "delegate_isolated_task",
                "cleanup_subagent_branch",
            }.issubset(tool_names)

            bad_cleanup = await client.call_tool(
                "cleanup_subagent_branch",
                {"branch_name": "main", "repo_dir": str(repo)},
            )
            bad_text = bad_cleanup.content[0].text  # type: ignore[union-attr]
            assert "Status: ERROR" in bad_text
            assert "subagent/" in bad_text

            explore_res = await client.call_tool(
                "explore_repo",
                {"question": "Locate README", "repo_dir": str(repo)},
            )
            explore_text = explore_res.content[0].text  # type: ignore[union-attr]
            assert "Status: OK" in explore_text
            assert "README.md:1" in explore_text

    asyncio.run(_run())
