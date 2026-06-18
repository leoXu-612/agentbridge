import io
import json
import tempfile
import unittest
from unittest.mock import patch

from agentbridge.cli import run
from agentbridge.models import TaskStatus
from agentbridge.storage import create_task, read_task_by_id


class TestCli(unittest.TestCase):
    def test_task_create_list_show(self):
        with tempfile.TemporaryDirectory() as d:
            out = io.StringIO()
            code = run(["--base-dir", d, "task", "create", "CLI task", "--status", "READY"], stdout=out)
            self.assertEqual(code, 0)
            task_id = out.getvalue().strip()

            out = io.StringIO()
            code = run(["--base-dir", d, "task", "list"], stdout=out)
            self.assertEqual(code, 0)
            self.assertIn(task_id, out.getvalue())
            self.assertIn("READY", out.getvalue())

            out = io.StringIO()
            code = run(["--base-dir", d, "task", "show", task_id], stdout=out)
            self.assertEqual(code, 0)
            data = json.loads(out.getvalue())
            self.assertEqual(data["id"], task_id)
            self.assertEqual(data["title"], "CLI task")

    def test_valid_cli_transition(self):
        with tempfile.TemporaryDirectory() as d:
            task = create_task(d, "Transition me", status=TaskStatus.DRAFT)
            out = io.StringIO()
            code = run(["--base-dir", d, "task", "transition", task.id, "READY"], stdout=out)
            self.assertEqual(code, 0)
            self.assertIn("READY", out.getvalue())
            self.assertEqual(read_task_by_id(d, task.id).status, TaskStatus.READY)

    def test_invalid_cli_transition_returns_error(self):
        with tempfile.TemporaryDirectory() as d:
            task = create_task(d, "Invalid transition", status=TaskStatus.READY)
            err = io.StringIO()
            code = run(["--base-dir", d, "task", "transition", task.id, "COMPLETE"], stderr=err)
            self.assertEqual(code, 1)
            self.assertIn("Invalid transition", err.getvalue())
            self.assertEqual(read_task_by_id(d, task.id).status, TaskStatus.READY)

    def test_claim_acquire_release(self):
        with tempfile.TemporaryDirectory() as d:
            task = create_task(d, "Claim through CLI", status=TaskStatus.READY)
            out = io.StringIO()
            code = run(["--base-dir", d, "claim", "acquire", task.id, "claude-code"], stdout=out)
            self.assertEqual(code, 0)
            self.assertIn("claude-code", out.getvalue())
            self.assertEqual(read_task_by_id(d, task.id).status, TaskStatus.CLAIMED)

            out = io.StringIO()
            code = run(["--base-dir", d, "claim", "release", task.id, "claude-code"], stdout=out)
            self.assertEqual(code, 0)
            self.assertIn("READY", out.getvalue())
            self.assertEqual(read_task_by_id(d, task.id).status, TaskStatus.READY)


    def test_watchdog_adapter_claude_code_preview(self):
        with tempfile.TemporaryDirectory() as d:
            create_task(d, "Claude preview task", status=TaskStatus.READY)
            out = io.StringIO()
            with patch("shutil.which", return_value=None):
                code = run(["--base-dir", d, "watchdog", "--adapter", "claude-code", "--once"], stdout=out)
            self.assertEqual(code, 0)
            self.assertIn("preview", out.getvalue().lower())

    def test_watchdog_adapter_claude_code_invoke_fails_without_command(self):
        with tempfile.TemporaryDirectory() as d:
            create_task(d, "Claude invoke task", status=TaskStatus.READY)
            err = io.StringIO()
            with patch("shutil.which", return_value=None):
                code = run(
                    ["--base-dir", d, "watchdog", "--adapter", "claude-code", "--once", "--allow-agent-invoke"],
                    stderr=err,
                )
            self.assertEqual(code, 1)
            self.assertIn("unavailable", err.getvalue().lower())


if __name__ == "__main__":
    unittest.main()

