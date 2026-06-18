import json
import os
import tempfile
import unittest

from agentbridge.models import Claim, Task, TaskStatus
from agentbridge.protocol import (
    claim_file_path,
    make_run_id,
    make_task_id,
    task_file_path,
    utcnow,
)
from agentbridge.storage import (
    append_event,
    atomic_write_json,
    read_task,
    write_claim,
    write_task,
)


class TestProtocolHelpers(unittest.TestCase):
    def test_task_id_prefix(self):
        self.assertTrue(make_task_id("example").startswith("TASK-"))

    def test_task_id_slugified(self):
        tid = make_task_id("Example Task! With Spaces")
        self.assertNotIn(" ", tid)
        self.assertNotIn("!", tid)

    def test_run_id_prefix(self):
        self.assertTrue(make_run_id("claude-code").startswith("RUN-"))

    def test_run_id_contains_agent(self):
        self.assertIn("claude-code", make_run_id("claude-code"))

    def test_task_file_path(self):
        path = task_file_path("/ws/.agentbridge", "TASK-20260614-000000-x")
        self.assertEqual(path, "/ws/.agentbridge/tasks/TASK-20260614-000000-x.json")

    def test_claim_file_path(self):
        path = claim_file_path("/ws/.agentbridge", "TASK-001", "claude-code")
        self.assertEqual(path, "/ws/.agentbridge/claims/TASK-001.claude-code.json")

    def test_utcnow_format(self):
        ts = utcnow()
        self.assertRegex(ts, r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


class TestAtomicWrite(unittest.TestCase):
    def test_creates_file_and_directories(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "sub", "file.json")
            atomic_write_json(path, {"k": "v"})
            self.assertTrue(os.path.exists(path))
            with open(path) as f:
                self.assertEqual(json.load(f), {"k": "v"})

    def test_overwrites_previous_content(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "file.json")
            atomic_write_json(path, {"v": 1})
            atomic_write_json(path, {"v": 2})
            with open(path) as f:
                self.assertEqual(json.load(f)["v"], 2)

    def test_no_tmp_files_left_behind(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "file.json")
            atomic_write_json(path, {})
            leftovers = [n for n in os.listdir(d) if n.endswith(".tmp")]
            self.assertEqual(leftovers, [])


class TestAppendEvent(unittest.TestCase):
    def test_creates_jsonl_entries(self):
        with tempfile.TemporaryDirectory() as d:
            log = os.path.join(d, "events", "2026-06-14.jsonl")
            append_event(log, "claude-code", "task.started", task_id="T-001")
            append_event(log, "claude-code", "task.completed", task_id="T-001")
            with open(log) as f:
                lines = f.readlines()
            self.assertEqual(len(lines), 2)
            e = json.loads(lines[0])
            self.assertEqual(e["actor"], "claude-code")
            self.assertEqual(e["event"], "task.started")
            self.assertEqual(e["task_id"], "T-001")
            self.assertIn("time", e)

    def test_entries_are_valid_json(self):
        with tempfile.TemporaryDirectory() as d:
            log = os.path.join(d, "events", "test.jsonl")
            for i in range(5):
                append_event(log, "test-agent", f"event.{i}")
            with open(log) as f:
                for line in f:
                    json.loads(line)  # must not raise


class TestTaskRoundtrip(unittest.TestCase):
    def test_write_and_read_task(self):
        with tempfile.TemporaryDirectory() as d:
            task = Task(
                id="TASK-20260614-000000-test",
                title="Test task",
                status=TaskStatus.READY,
                requested_by="human",
                created_at="2026-06-14T00:00:00Z",
                updated_at="2026-06-14T00:00:00Z",
                acceptance_criteria=["criterion A"],
            )
            write_task(d, task)
            path = os.path.join(d, "tasks", "TASK-20260614-000000-test.json")
            loaded = read_task(path)
            self.assertEqual(loaded.id, task.id)
            self.assertEqual(loaded.status, TaskStatus.READY)
            self.assertEqual(loaded.acceptance_criteria, ["criterion A"])

    def test_write_claim(self):
        with tempfile.TemporaryDirectory() as d:
            claim = Claim(
                task_id="TASK-001",
                agent="claude-code",
                claimed_at="2026-06-14T00:00:00Z",
                lease_until="2026-06-14T00:15:00Z",
                run_id="RUN-20260614-000000-claude-code",
            )
            write_claim(d, claim)
            path = os.path.join(d, "claims", "TASK-001.claude-code.json")
            self.assertTrue(os.path.exists(path))
            with open(path) as f:
                data = json.load(f)
            self.assertEqual(data["agent"], "claude-code")
            self.assertEqual(data["task_id"], "TASK-001")


if __name__ == "__main__":
    unittest.main()
