from __future__ import annotations

from agentbridge.models import TaskStatus

# Each key may transition to any value in its set.
ALLOWED_TRANSITIONS: dict[TaskStatus, set[TaskStatus]] = {
    TaskStatus.DRAFT:          {TaskStatus.READY},
    TaskStatus.READY:          {TaskStatus.CLAIMED},
    TaskStatus.CLAIMED:        {TaskStatus.RUNNING, TaskStatus.READY},
    TaskStatus.RUNNING:        {TaskStatus.REVIEW, TaskStatus.BLOCKED, TaskStatus.FAILED, TaskStatus.WAIT_FOR_HUMAN},
    TaskStatus.REVIEW:         {TaskStatus.COMPLETE, TaskStatus.READY, TaskStatus.WAIT_FOR_HUMAN},
    TaskStatus.COMPLETE:       set(),
    TaskStatus.BLOCKED:        {TaskStatus.READY, TaskStatus.WAIT_FOR_HUMAN},
    TaskStatus.FAILED:         {TaskStatus.READY, TaskStatus.WAIT_FOR_HUMAN},
    TaskStatus.WAIT_FOR_HUMAN: set(),
}


def validate_transition(current: TaskStatus, next_status: TaskStatus) -> bool:
    return next_status in ALLOWED_TRANSITIONS.get(current, set())


def transition(current: TaskStatus, next_status: TaskStatus) -> TaskStatus:
    if not validate_transition(current, next_status):
        raise ValueError(f"Invalid transition: {current.value} -> {next_status.value}")
    return next_status
