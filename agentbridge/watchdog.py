from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import TextIO

from agentbridge.adapters import AgentAdapter, get_adapter
from agentbridge.models import TaskStatus
from agentbridge.storage import (
    acquire_claim,
    append_runtime_event,
    claim_is_expired,
    clear_claim,
    increment_attempts,
    init_runtime,
    list_claims,
    list_tasks,
    transition_task,
)


@dataclass
class WatchdogCycleResult:
    ready_tasks: list[str] = field(default_factory=list)
    skipped_tasks: list[str] = field(default_factory=list)
    actions: list[str] = field(default_factory=list)


def scan_once(base_dir: str, adapter: AgentAdapter | None = None, actor: str = "watchdog") -> WatchdogCycleResult:
    init_runtime(base_dir)
    result = WatchdogCycleResult()
    for task in list_tasks(base_dir):
        if task.status in (TaskStatus.COMPLETE, TaskStatus.WAIT_FOR_HUMAN):
            continue
        if task.status is not TaskStatus.READY:
            result.skipped_tasks.append(task.id)
            continue

        claims = list_claims(base_dir, task.id)
        active_claims = [claim for claim in claims if not claim_is_expired(claim)]
        if active_claims:
            result.skipped_tasks.append(task.id)
            append_runtime_event(
                base_dir,
                actor,
                "watchdog.claim_conflict",
                task_id=task.id,
                claims=[claim.agent for claim in active_claims],
            )
            result.actions.append(f"SKIP {task.id} active-claim")
            continue

        result.ready_tasks.append(task.id)
        append_runtime_event(base_dir, actor, "watchdog.ready", task_id=task.id)
        result.actions.append(f"READY {task.id} {task.title}")

        if adapter is None:
            continue

        if not adapter.is_live():
            # Observation only (preview / dry-run): no claim, no state change.
            adapter.prepare_context(task, base_dir=base_dir)
            raw = adapter.invoke_agent(task)
            captured = adapter.capture_result(raw)
            adapter.classify_exit(captured)
            adapter.write_events(base_dir, captured)
            result.actions.append(f"ADAPTER {adapter.name} {task.id} {captured.status}")
            continue

        # Live invocation: orchestrator owns the claim and lifecycle transitions.
        acquire_claim(base_dir, task.id, adapter.name)
        running_task = transition_task(base_dir, task.id, TaskStatus.RUNNING, actor=adapter.name)

        adapter.prepare_context(running_task, base_dir=base_dir)
        raw = adapter.invoke_agent(running_task)
        captured = adapter.capture_result(raw)
        exit_status = adapter.classify_exit(captured)
        adapter.write_events(base_dir, captured)

        if exit_status == "ok":
            transition_task(base_dir, task.id, TaskStatus.REVIEW, actor=adapter.name)
            result.actions.append(f"ADAPTER {adapter.name} {task.id} ok -> REVIEW")
        elif exit_status == "timeout":
            # A timeout may indicate a runaway process; escalate immediately
            # rather than silently retrying something that can hang again.
            increment_attempts(base_dir, task.id, actor=adapter.name)
            transition_task(base_dir, task.id, TaskStatus.WAIT_FOR_HUMAN, actor=adapter.name)
            result.actions.append(f"ADAPTER {adapter.name} {task.id} timeout -> WAIT_FOR_HUMAN")
        else:
            updated = increment_attempts(base_dir, task.id, actor=adapter.name)
            if updated.attempts >= updated.max_attempts:
                transition_task(base_dir, task.id, TaskStatus.WAIT_FOR_HUMAN, actor=adapter.name)
                result.actions.append(
                    f"ADAPTER {adapter.name} {task.id} {exit_status} -> WAIT_FOR_HUMAN "
                    f"(attempts {updated.attempts}/{updated.max_attempts})"
                )
            else:
                transition_task(base_dir, task.id, TaskStatus.FAILED, actor=adapter.name)
                result.actions.append(
                    f"ADAPTER {adapter.name} {task.id} {exit_status} -> FAILED "
                    f"(attempts {updated.attempts}/{updated.max_attempts})"
                )

        # The task has left RUNNING (REVIEW, FAILED, or WAIT_FOR_HUMAN); the
        # claim's job was only to gate it while RUNNING, so clear it now.
        # Otherwise a still-leased claim could block a later READY retry.
        clear_claim(base_dir, task.id, adapter.name, actor=adapter.name)
    return result


def run_watchdog(
    base_dir: str,
    adapter_name: str | None = None,
    once: bool = False,
    max_cycles: int | None = None,
    interval: float = 1.0,
    stdout: TextIO | None = None,
    allow_agent_invoke: bool = False,
) -> int:
    adapter = get_adapter(adapter_name, allow_invoke=allow_agent_invoke) if adapter_name else None
    if adapter is not None and not adapter.discover_agent():
        raise RuntimeError(f"Adapter unavailable: {adapter_name}")

    cycles = 1 if once or max_cycles is None else max_cycles
    for cycle in range(cycles):
        result = scan_once(base_dir, adapter=adapter)
        if stdout is not None:
            for action in result.actions:
                print(action, file=stdout)
        if cycle < cycles - 1:
            time.sleep(interval)
    return 0

