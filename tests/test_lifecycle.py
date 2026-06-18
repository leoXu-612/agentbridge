import json
import os
import tempfile
import unittest

import agentbridge.storage as storage
from agentbridge.models import TaskStatus
from agentbridge.protocol import event_log_path


def read_events(base_dir):
    path = event_log_path(base_dir)
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f]


class TestTaskLifecycle(unittest.TestCase):
    def test_task_id_collision_suffix(self):
        original = storage.make_task_id
        storage.make_task_id = lambda slug: "TASK-20260614-000000-same"
        try:
            with tempfile.TemporaryDirectory() as d:
                first = storage.create_task(d, "Same", status=TaskStatus.READY)
                second = storage.create_task(d, "Same", status=TaskStatus.READY)
                self.assertEqual(first.id, "TASK-20260614-000000-same")
                self.assertEqual(second.id, "TASK-20260614-000000-same-01")
        finally:
            storage.make_task_id = original

    def test_task_create_list_show_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            task = storage.create_task(
                d,
                "Implement lifecycle",
                status=TaskStatus.READY,
                acceptance_criteria=["can roundtrip"],
            )
            tasks = storage.list_tasks(d)
            loaded = storage.read_task_by_id(d, task.id)
            self.assertEqual([t.id for t in tasks], [task.id])
            self.assertEqual(loaded.title, "Implement lifecycle")
            self.assertEqual(loaded.status, TaskStatus.READY)
            self.assertEqual(loaded.acceptance_criteria, ["can roundtrip"])

    def test_claim_acquire_and_release_write_events(self):
        with tempfile.TemporaryDirectory() as d:
            task = storage.create_task(d, "Claim me", status=TaskStatus.READY)
            claim = storage.acquire_claim(d, task.id, "claude-code", lease_minutes=5)
            claimed = storage.read_task_by_id(d, task.id)
            self.assertEqual(claimed.status, TaskStatus.CLAIMED)
            self.assertEqual(claimed.owner, "claude-code")
            self.assertTrue(os.path.exists(storage.claim_file_path(d, task.id, "claude-code")))

            released = storage.release_claim(d, task.id, "claude-code")
            self.assertEqual(released.status, TaskStatus.READY)
            self.assertIsNone(released.owner)
            self.assertFalse(os.path.exists(storage.claim_file_path(d, task.id, "claude-code")))

            events = read_events(d)
            event_names = [event["event"] for event in events]
            self.assertIn("claim.acquired", event_names)
            self.assertIn("claim.released", event_names)
            self.assertEqual(claim.task_id, task.id)


if __name__ == "__main__":
    unittest.main()

