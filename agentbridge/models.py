from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import List, Optional


class TaskStatus(str, Enum):
    DRAFT = "DRAFT"
    READY = "READY"
    CLAIMED = "CLAIMED"
    RUNNING = "RUNNING"
    REVIEW = "REVIEW"
    COMPLETE = "COMPLETE"
    BLOCKED = "BLOCKED"
    FAILED = "FAILED"
    WAIT_FOR_HUMAN = "WAIT_FOR_HUMAN"


@dataclass
class Task:
    id: str
    title: str
    status: TaskStatus
    requested_by: str
    created_at: str
    updated_at: str
    owner: Optional[str] = None
    files_to_read: List[str] = field(default_factory=list)
    files_to_write: List[str] = field(default_factory=list)
    acceptance_criteria: List[str] = field(default_factory=list)
    constraints: List[str] = field(default_factory=list)
    attempts: int = 0
    max_attempts: int = 3
    depends_on: List[str] = field(default_factory=list)


@dataclass
class Claim:
    task_id: str
    agent: str
    claimed_at: str
    lease_until: str
    run_id: str
