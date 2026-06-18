from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timedelta, timezone
from typing import Any

from agentbridge.models import Claim, Task, TaskStatus
from agentbridge.protocol import (
    RUNTIME_SUBDIRS,
    claim_file_path,
    event_log_path,
    handoff_file_path,
    make_handoff_id,
    make_run_id,
    make_task_id,
    task_file_path,
    utcnow,
)
from agentbridge.state_machine import transition


def atomic_write_json(path: str, data: Any) -> None:
    """Write JSON to path via a temp file + rename to prevent partial reads."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    dir_name = os.path.dirname(path)
    with tempfile.NamedTemporaryFile(
        mode="w",
        dir=dir_name,
        suffix=".tmp",
        delete=False,
        encoding="utf-8",
    ) as f:
        json.dump(data, f, indent=2)
        tmp_path = f.name
    os.replace(tmp_path, path)


def atomic_write_text(path: str, content: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    dir_name = os.path.dirname(path)
    with tempfile.NamedTemporaryFile(
        mode="w",
        dir=dir_name,
        suffix=".tmp",
        delete=False,
        encoding="utf-8",
    ) as f:
        f.write(content)
        tmp_path = f.name
    os.replace(tmp_path, path)


_HANDOFF_STOP_CONDITIONS = (
    "- Stop if the task lacks acceptance criteria or has conflicting requirements.\n"
    "- Stop if completing the task requires changes outside the project workspace.\n"
    "- Stop if a secret or credential appears in any file you are asked to write.\n"
    "- Stop if you encounter a state not covered by the task description."
)

_HANDOFF_REPORTING_FORMAT = (
    "Report when done:\n"
    "- Files changed.\n"
    "- Tests run and results.\n"
    "- Any deviations from this handoff.\n"
    "- Any architecture questions for Codex."
)


def write_handoff(base_dir: str, task: Any, agent: str) -> str:
    handoff_id = make_handoff_id(agent, task.id, attempt=task.attempts)
    path = handoff_file_path(base_dir, handoff_id)

    if os.path.exists(path):
        # Same task+agent+attempt: reuse the existing handoff instead of
        # writing a new one, so repeated watchdog polling cycles for the
        # same attempt don't accumulate duplicate handoff files.
        return path

    lines: list[str] = [
        f"# Handoff: {task.title}",
        "",
        f"**Handoff ID:** {handoff_id}",
        f"**Agent:** {agent}",
        "",
        "## Objective",
        "",
        f"Complete task `{task.id}`: {task.title}",
        "",
        "## Task Details",
        "",
        f"- **Task ID:** {task.id}",
        f"- **Title:** {task.title}",
        f"- **Requested by:** {task.requested_by}",
        f"- **Status:** {task.status.value}",
        "",
    ]

    if task.files_to_read:
        lines += ["## Files to Read", ""]
        for p in task.files_to_read:
            lines.append(f"- `{p}`")
        lines.append("")

    if task.files_to_write:
        lines += ["## Files to Change", ""]
        for p in task.files_to_write:
            lines.append(f"- `{p}`")
        lines.append("")

    if task.acceptance_criteria:
        lines += ["## Acceptance Criteria", ""]
        for c in task.acceptance_criteria:
            lines.append(f"- {c}")
        lines.append("")

    if task.constraints:
        lines += ["## Constraints", ""]
        for c in task.constraints:
            lines.append(f"- {c}")
        lines.append("")

    lines += [
        "## Stop Conditions",
        "",
        _HANDOFF_STOP_CONDITIONS,
        "",
        "## Reporting Format",
        "",
        _HANDOFF_REPORTING_FORMAT,
    ]

    atomic_write_text(path, "\n".join(lines))
    return path


def append_event(log_path: str, actor: str, event: str, **kwargs: Any) -> None:
    os.makedirs(os.path.dirname(log_path), exist_ok=True)
    entry = {"time": utcnow(), "actor": actor, "event": event, **kwargs}
    with open(log_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")


def append_runtime_event(base_dir: str, actor: str, event: str, **kwargs: Any) -> None:
    append_event(event_log_path(base_dir), actor, event, **kwargs)


def init_runtime(base_dir: str) -> None:
    for subdir in RUNTIME_SUBDIRS:
        os.makedirs(os.path.join(base_dir, subdir), exist_ok=True)


def task_to_dict(task: Task) -> dict[str, Any]:
    return {
        "id": task.id,
        "title": task.title,
        "status": task.status.value,
        "owner": task.owner,
        "requested_by": task.requested_by,
        "created_at": task.created_at,
        "updated_at": task.updated_at,
        "files_to_read": task.files_to_read,
        "files_to_write": task.files_to_write,
        "acceptance_criteria": task.acceptance_criteria,
        "constraints": task.constraints,
        "attempts": task.attempts,
        "max_attempts": task.max_attempts,
        "depends_on": task.depends_on,
    }


def claim_to_dict(claim: Claim) -> dict[str, Any]:
    return {
        "task_id": claim.task_id,
        "agent": claim.agent,
        "claimed_at": claim.claimed_at,
        "lease_until": claim.lease_until,
        "run_id": claim.run_id,
    }


def task_from_dict(data: dict[str, Any]) -> Task:
    return Task(
        id=data["id"],
        title=data["title"],
        status=TaskStatus(data["status"]),
        owner=data.get("owner"),
        requested_by=data["requested_by"],
        created_at=data["created_at"],
        updated_at=data["updated_at"],
        files_to_read=data.get("files_to_read", []),
        files_to_write=data.get("files_to_write", []),
        acceptance_criteria=data.get("acceptance_criteria", []),
        constraints=data.get("constraints", []),
        attempts=data.get("attempts", 0),
        max_attempts=data.get("max_attempts", 3),
        depends_on=data.get("depends_on", []),
    )


def claim_from_dict(data: dict[str, Any]) -> Claim:
    return Claim(
        task_id=data["task_id"],
        agent=data["agent"],
        claimed_at=data["claimed_at"],
        lease_until=data["lease_until"],
        run_id=data["run_id"],
    )


def write_task(base_dir: str, task: Task) -> None:
    path = task_file_path(base_dir, task.id)
    atomic_write_json(path, task_to_dict(task))


def read_task(path: str) -> Task:
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    return task_from_dict(data)


def read_task_by_id(base_dir: str, task_id: str) -> Task:
    return read_task(task_file_path(base_dir, task_id))


def list_task_paths(base_dir: str) -> list[str]:
    tasks_dir = os.path.join(base_dir, "tasks")
    if not os.path.isdir(tasks_dir):
        return []
    return [
        os.path.join(tasks_dir, name)
        for name in sorted(os.listdir(tasks_dir))
        if name.endswith(".json")
    ]


def list_tasks(base_dir: str) -> list[Task]:
    return [read_task(path) for path in list_task_paths(base_dir)]


def _allocate_task_id(base_dir: str, slug: str) -> str:
    base_task_id = make_task_id(slug)
    if not os.path.exists(task_file_path(base_dir, base_task_id)):
        return base_task_id
    for index in range(1, 1000):
        candidate = f"{base_task_id}-{index:02d}"
        if not os.path.exists(task_file_path(base_dir, candidate)):
            return candidate
    raise RuntimeError(f"Unable to allocate unique task id for {base_task_id}")


def create_task(
    base_dir: str,
    title: str,
    status: TaskStatus = TaskStatus.DRAFT,
    requested_by: str = "human",
    owner: str | None = None,
    files_to_read: list[str] | None = None,
    files_to_write: list[str] | None = None,
    acceptance_criteria: list[str] | None = None,
    constraints: list[str] | None = None,
    depends_on: list[str] | None = None,
    max_attempts: int = 3,
    slug: str | None = None,
) -> Task:
    init_runtime(base_dir)
    now = utcnow()
    task = Task(
        id=_allocate_task_id(base_dir, slug or title),
        title=title,
        status=status,
        requested_by=requested_by,
        created_at=now,
        updated_at=now,
        owner=owner,
        files_to_read=files_to_read or [],
        files_to_write=files_to_write or [],
        acceptance_criteria=acceptance_criteria or [],
        constraints=constraints or [],
        max_attempts=max_attempts,
        depends_on=depends_on or [],
    )
    write_task(base_dir, task)
    append_runtime_event(base_dir, requested_by, "task.created", task_id=task.id, status=status.value)
    return task


def write_claim(base_dir: str, claim: Claim) -> None:
    path = claim_file_path(base_dir, claim.task_id, claim.agent)
    atomic_write_json(path, claim_to_dict(claim))


def read_claim(path: str) -> Claim:
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    return claim_from_dict(data)


def read_claim_for_task(base_dir: str, task_id: str, agent: str) -> Claim:
    return read_claim(claim_file_path(base_dir, task_id, agent))


def list_claim_paths(base_dir: str, task_id: str | None = None) -> list[str]:
    claims_dir = os.path.join(base_dir, "claims")
    if not os.path.isdir(claims_dir):
        return []
    paths = []
    for name in sorted(os.listdir(claims_dir)):
        if not name.endswith(".json"):
            continue
        if task_id is not None and not name.startswith(f"{task_id}."):
            continue
        paths.append(os.path.join(claims_dir, name))
    return paths


def list_claims(base_dir: str, task_id: str | None = None) -> list[Claim]:
    return [read_claim(path) for path in list_claim_paths(base_dir, task_id)]


def _lease_until(minutes: int) -> str:
    return (datetime.now(timezone.utc) + timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_utc(ts: str) -> datetime:
    return datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def claim_is_expired(claim: Claim, now: datetime | None = None) -> bool:
    current = now or datetime.now(timezone.utc)
    return parse_utc(claim.lease_until) <= current


def clear_claim(base_dir: str, task_id: str, agent: str, actor: str) -> None:
    """Remove a claim file once a task has left RUNNING (REVIEW, FAILED, or
    WAIT_FOR_HUMAN). Unlike release_claim, this does not require the task to
    still be CLAIMED and does not transition task status."""
    path = claim_file_path(base_dir, task_id, agent)
    if os.path.exists(path):
        os.remove(path)
        append_runtime_event(base_dir, actor, "claim.cleared", task_id=task_id, agent=agent)


def increment_attempts(base_dir: str, task_id: str, actor: str) -> Task:
    task = read_task_by_id(base_dir, task_id)
    task.attempts += 1
    task.updated_at = utcnow()
    write_task(base_dir, task)
    append_runtime_event(
        base_dir,
        actor,
        "task.attempt_recorded",
        task_id=task_id,
        attempts=task.attempts,
        max_attempts=task.max_attempts,
    )
    return task


def transition_task(base_dir: str, task_id: str, next_status: TaskStatus, actor: str = "human") -> Task:
    task = read_task_by_id(base_dir, task_id)
    previous = task.status
    task.status = transition(task.status, next_status)
    task.updated_at = utcnow()
    write_task(base_dir, task)
    append_runtime_event(
        base_dir,
        actor,
        "task.transitioned",
        task_id=task.id,
        from_status=previous.value,
        to_status=task.status.value,
    )
    return task


def acquire_claim(base_dir: str, task_id: str, agent: str, lease_minutes: int = 15) -> Claim:
    init_runtime(base_dir)
    task = read_task_by_id(base_dir, task_id)
    if task.status is not TaskStatus.READY:
        raise ValueError(f"Task {task_id} must be READY to claim, got {task.status.value}")
    task.status = transition(task.status, TaskStatus.CLAIMED)
    task.owner = agent
    task.updated_at = utcnow()
    write_task(base_dir, task)
    claim = Claim(
        task_id=task_id,
        agent=agent,
        claimed_at=utcnow(),
        lease_until=_lease_until(lease_minutes),
        run_id=make_run_id(agent),
    )
    write_claim(base_dir, claim)
    append_runtime_event(base_dir, agent, "claim.acquired", task_id=task_id, run_id=claim.run_id)
    return claim


def release_claim(base_dir: str, task_id: str, agent: str, actor: str | None = None) -> Task:
    task = read_task_by_id(base_dir, task_id)
    if task.status is not TaskStatus.CLAIMED:
        raise ValueError(f"Task {task_id} must be CLAIMED to release, got {task.status.value}")
    previous = task.status
    task.status = transition(task.status, TaskStatus.READY)
    task.owner = None
    task.updated_at = utcnow()
    write_task(base_dir, task)
    claim_path = claim_file_path(base_dir, task_id, agent)
    if os.path.exists(claim_path):
        os.remove(claim_path)
    append_runtime_event(
        base_dir,
        actor or agent,
        "claim.released",
        task_id=task_id,
        from_status=previous.value,
        to_status=task.status.value,
    )
    return task
