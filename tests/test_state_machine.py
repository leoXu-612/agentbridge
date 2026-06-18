import unittest

from agentbridge.models import TaskStatus
from agentbridge.state_machine import ALLOWED_TRANSITIONS, transition, validate_transition

VALID = [
    (TaskStatus.DRAFT,    TaskStatus.READY),
    (TaskStatus.READY,    TaskStatus.CLAIMED),
    (TaskStatus.CLAIMED,  TaskStatus.RUNNING),
    (TaskStatus.CLAIMED,  TaskStatus.READY),
    (TaskStatus.RUNNING,  TaskStatus.REVIEW),
    (TaskStatus.RUNNING,  TaskStatus.BLOCKED),
    (TaskStatus.RUNNING,  TaskStatus.FAILED),
    (TaskStatus.RUNNING,  TaskStatus.WAIT_FOR_HUMAN),
    (TaskStatus.REVIEW,   TaskStatus.COMPLETE),
    (TaskStatus.REVIEW,   TaskStatus.READY),
    (TaskStatus.REVIEW,   TaskStatus.WAIT_FOR_HUMAN),
    (TaskStatus.BLOCKED,  TaskStatus.READY),
    (TaskStatus.BLOCKED,  TaskStatus.WAIT_FOR_HUMAN),
    (TaskStatus.FAILED,   TaskStatus.READY),
    (TaskStatus.FAILED,   TaskStatus.WAIT_FOR_HUMAN),
]

INVALID = [
    (TaskStatus.COMPLETE,       TaskStatus.READY),
    (TaskStatus.WAIT_FOR_HUMAN, TaskStatus.RUNNING),
    (TaskStatus.DRAFT,          TaskStatus.RUNNING),
    (TaskStatus.READY,          TaskStatus.COMPLETE),
    (TaskStatus.RUNNING,        TaskStatus.CLAIMED),
    (TaskStatus.REVIEW,         TaskStatus.BLOCKED),
    (TaskStatus.FAILED,         TaskStatus.COMPLETE),
]


class TestValidTransitions(unittest.TestCase):
    def test_valid(self):
        for current, nxt in VALID:
            with self.subTest(f"{current.value} -> {nxt.value}"):
                self.assertTrue(validate_transition(current, nxt))

    def test_invalid(self):
        for current, nxt in INVALID:
            with self.subTest(f"{current.value} -> {nxt.value}"):
                self.assertFalse(validate_transition(current, nxt))

    def test_transition_returns_next_status(self):
        result = transition(TaskStatus.DRAFT, TaskStatus.READY)
        self.assertEqual(result, TaskStatus.READY)

    def test_transition_raises_on_invalid(self):
        with self.assertRaises(ValueError):
            transition(TaskStatus.COMPLETE, TaskStatus.READY)

    def test_terminal_states_have_no_exits(self):
        for terminal in (TaskStatus.COMPLETE, TaskStatus.WAIT_FOR_HUMAN):
            for other in TaskStatus:
                with self.subTest(f"{terminal.value} -> {other.value}"):
                    self.assertFalse(validate_transition(terminal, other))

    def test_all_statuses_in_transition_table(self):
        for status in TaskStatus:
            self.assertIn(status, ALLOWED_TRANSITIONS)


if __name__ == "__main__":
    unittest.main()
