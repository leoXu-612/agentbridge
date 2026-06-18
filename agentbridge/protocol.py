from __future__ import annotations

import os
import re
from datetime import datetime, timezone

DEFAULT_RUNTIME_DIR = ".agentbridge"
RUNTIME_SUBDIRS = ("tasks", "handoffs", "claims", "runs", "events", "memory", "locks", "tmp")


def utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ts() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")


def _slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug or "item"


def make_task_id(slug: str) -> str:
    return f"TASK-{_ts()}-{_slugify(slug)}"


def make_run_id(agent: str) -> str:
    return f"RUN-{_ts()}-{_slugify(agent)}"


def runtime_dir(root: str = ".") -> str:
    return os.path.join(root, DEFAULT_RUNTIME_DIR)


def task_file_path(base_dir: str, task_id: str) -> str:
    return os.path.join(base_dir, "tasks", f"{task_id}.json")


def claim_file_path(base_dir: str, task_id: str, agent: str) -> str:
    return os.path.join(base_dir, "claims", f"{task_id}.{_slugify(agent)}.json")


def event_log_path(base_dir: str, date: str | None = None) -> str:
    day = date or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return os.path.join(base_dir, "events", f"{day}.jsonl")


def make_handoff_id(agent: str, task_id: str, attempt: int = 0) -> str:
    # Deterministic (no timestamp) so the same task+agent+attempt always maps
    # to the same handoff file: one handoff per attempt/run, reused across
    # repeated watchdog polling cycles instead of accumulating duplicates.
    return f"HANDOFF-{task_id}-{_slugify(agent)}-a{attempt:03d}"


def handoff_file_path(base_dir: str, handoff_id: str) -> str:
    return os.path.join(base_dir, "handoffs", f"{handoff_id}.md")
