"""Shared configuration, type aliases, constants, and stderr-only logging."""

from __future__ import annotations

import logging
import sys
from typing import Literal

HarnessName = Literal["opencode", "codex"]
WorkerAgent = Literal["fast-worker", "deep-worker"]

SUBAGENT_BRANCH_PREFIX = "subagent/"
WORKTREE_DIR_PREFIX = "branchcrew-wt-"

MAX_SUMMARY_CHARS = 2500
MAX_EXPLORE_CHARS = 2500
MAX_ERROR_LINES = 30


def get_logger(name: str) -> logging.Logger:
    """Return a logger that writes exclusively to sys.stderr (never stdout)."""
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stderr)
        formatter = logging.Formatter(
            "[%(asctime)s] %(levelname)s %(name)s: %(message)s",
            datefmt="%H:%M:%S",
        )
        handler.setFormatter(formatter)
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False
    return logger
