"""Deterministic auto-formatting on modified worktree files."""

from __future__ import annotations

import shutil
from pathlib import Path

from branchcrew.config import get_logger
from branchcrew.harness import run_subprocess

logger = get_logger(__name__)

# Mapping of (binary_name, flags) -> supported file suffixes (lowercase).
FORMATTER_GROUPS: list[tuple[str, list[str], frozenset[str]]] = [
    ("gofmt", ["-w"], frozenset({".go"})),
    ("ruff", ["format"], frozenset({".py", ".pyi"})),
    ("rustfmt", [] , frozenset({".rs"})), 
    (
        "prettier",
        ["--write"],
        frozenset(
            {
                ".js",
                ".jsx",
                ".ts",
                ".tsx",
                ".mjs",
                ".cjs",
                ".json",
                ".css",
                ".scss",
                ".html",
                ".md",
                ".yaml",
                ".yml",
            }
        ),
    ),
]


def auto_format_files(worktree_dir: Path, changed_rel_paths: list[str]) -> list[str]:
    """Run available local formatters strictly on existing modified files.

    Returns the list of formatter names that ran cleanly.
    """
    existing_files = [
        rel for rel in changed_rel_paths if (worktree_dir / rel).is_file()
    ]
    if not existing_files:
        return []

    ran_formatters: list[str] = []
    for binary, flags, extensions in FORMATTER_GROUPS:
        matching = [
            rel for rel in existing_files if Path(rel).suffix.lower() in extensions
        ]
        if not matching:
            continue

        resolved = shutil.which(binary)
        if not resolved:
            continue

        result = run_subprocess(
            [resolved, *flags, *matching],
            cwd=worktree_dir,
            timeout_seconds=60,
        )
        if result.returncode == 0:
            ran_formatters.append(binary)
        else:
            logger.warning(
                "Formatter '%s' exited with code %s: %s",
                binary,
                result.returncode,
                result.stderr.strip(),
            )

    return ran_formatters
