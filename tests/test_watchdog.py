import io
import json
import os
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from agentbridge.models import TaskStatus
from agentbridge.protocol import event_log_path
from agentbridge.storage import create_task, list_claim_paths, read_task_by_id
from agentbridge.watchdog import run_watchdog


def event_names(base_dir):
    path = event_log_path(base_dir)
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return [json.loads(line)["event"] for line in f]


class TestWatchdog(unittest.TestCase):
    def test_once_discovers_ready_task_and_exits(self):
        with tempfile.TemporaryDirectory() as d:
            task = create_task(d, "Ready for watchdog", status=TaskStatus.READY)
            out = io.StringIO()
            code = run_watchdog(d, once=True, stdout=out)
            self.assertEqual(code, 0)
            self.assertIn(f"READY {task.id}", out.getvalue())
            self.assertIn("watchdog.ready", event_names(d))

    def test_dry_run_adapter_writes_event(self):
        with tempfile.TemporaryDirectory() as d:
            task = create_task(d, "Adapter test", status=TaskStatus.READY)
            out = io.StringIO()
            code = run_watchdog(d, adapter_name="dry-run", once=True, stdout=out)
            self.assertEqual(code, 0)
            self.assertIn(f"ADAPTER dry-run {task.id} noop", out.getvalue())
            self.assertIn("adapter.dry_run", event_names(d))

    def test_terminal_state_not_advanced(self):
        with tempfile.TemporaryDirectory() as d:
            task = create_task(d, "Done", status=TaskStatus.COMPLETE)
            out = io.StringIO()
            code = run_watchdog(d, once=True, stdout=out)
            self.assertEqual(code, 0)
            self.assertEqual(out.getvalue(), "")
            self.assertNotIn("watchdog.ready", event_names(d))
            self.assertNotIn(task.id, out.getvalue())


    def test_claude_code_adapter_writes_handoff_file(self):
        with tempfile.TemporaryDirectory() as d:
            create_task(d, "Watchdog handoff test", status=TaskStatus.READY)
            out = io.StringIO()
            with patch("shutil.which", return_value=None):
                code = run_watchdog(d, adapter_name="claude-code", once=True, stdout=out)
            self.assertEqual(code, 0)
            handoff_dir = os.path.join(d, "handoffs")
            handoff_files = [f for f in os.listdir(handoff_dir) if f.endswith(".md")]
            self.assertTrue(handoff_files)

    def test_preview_repeated_cycles_reuse_one_handoff(self):
        with tempfile.TemporaryDirectory() as d:
            create_task(d, "Repeated preview polling", status=TaskStatus.READY)
            out = io.StringIO()
            with patch("shutil.which", return_value=None):
                code = run_watchdog(
                    d, adapter_name="claude-code", max_cycles=3, interval=0, stdout=out
                )
            self.assertEqual(code, 0)
            handoff_dir = os.path.join(d, "handoffs")
            handoff_files = [f for f in os.listdir(handoff_dir) if f.endswith(".md")]
            self.assertEqual(len(handoff_files), 1)

    def test_preview_mode_does_not_claim_or_transition(self):
        with tempfile.TemporaryDirectory() as d:
            task = create_task(d, "Preview no claim", status=TaskStatus.READY)
            out = io.StringIO()
            with patch("shutil.which", return_value=None):
                run_watchdog(d, adapter_name="claude-code", once=True, stdout=out)
            updated = read_task_by_id(d, task.id)
            self.assertEqual(updated.status, TaskStatus.READY)
            self.assertNotIn("claim.acquired", event_names(d))
            self.assertNotIn("task.transitioned", event_names(d))

    def test_dry_run_does_not_claim_or_transition(self):
        with tempfile.TemporaryDirectory() as d:
            task = create_task(d, "Dry run no claim", status=TaskStatus.READY)
            out = io.StringIO()
            run_watchdog(d, adapter_name="dry-run", once=True, stdout=out)
            updated = read_task_by_id(d, task.id)
            self.assertEqual(updated.status, TaskStatus.READY)
            self.assertNotIn("claim.acquired", event_names(d))
            self.assertNotIn("task.transitioned", event_names(d))

    def test_live_invoke_success_transitions_to_review(self):
        with tempfile.TemporaryDirectory() as d:
            task = create_task(d, "Live invoke success", status=TaskStatus.READY)
            out = io.StringIO()
            with patch("shutil.which", return_value="/usr/bin/claude"), patch(
                "subprocess.run"
            ) as mock_run:
                mock_run.return_value = subprocess.CompletedProcess(
                    args=[], returncode=0, stdout="done", stderr=""
                )
                code = run_watchdog(
                    d,
                    adapter_name="claude-code",
                    once=True,
                    stdout=out,
                    allow_agent_invoke=True,
                )
            self.assertEqual(code, 0)
            updated = read_task_by_id(d, task.id)
            self.assertEqual(updated.status, TaskStatus.REVIEW)
            self.assertIn("claim.acquired", event_names(d))
            self.assertIn("task.transitioned", event_names(d))
            self.assertIn(f"ADAPTER claude-code {task.id} ok -> REVIEW", out.getvalue())
            self.assertEqual(list_claim_paths(d, task.id), [])
            self.assertIn("claim.cleared", event_names(d))

    def test_live_invoke_failure_transitions_to_failed_and_records_attempt(self):
        with tempfile.TemporaryDirectory() as d:
            task = create_task(d, "Live invoke failure", status=TaskStatus.READY, max_attempts=3)
            out = io.StringIO()
            with patch("shutil.which", return_value="/usr/bin/claude"), patch(
                "subprocess.run"
            ) as mock_run:
                mock_run.return_value = subprocess.CompletedProcess(
                    args=[], returncode=1, stdout="", stderr="boom"
                )
                code = run_watchdog(
                    d,
                    adapter_name="claude-code",
                    once=True,
                    stdout=out,
                    allow_agent_invoke=True,
                )
            self.assertEqual(code, 0)
            updated = read_task_by_id(d, task.id)
            self.assertEqual(updated.status, TaskStatus.FAILED)
            self.assertEqual(updated.attempts, 1)
            self.assertIn("task.attempt_recorded", event_names(d))
            self.assertIn("failed -> FAILED", out.getvalue())
            self.assertEqual(list_claim_paths(d, task.id), [])

    def test_live_invoke_failure_at_max_attempts_escalates_to_wait_for_human(self):
        with tempfile.TemporaryDirectory() as d:
            task = create_task(d, "Live invoke exhausted", status=TaskStatus.READY, max_attempts=1)
            out = io.StringIO()
            with patch("shutil.which", return_value="/usr/bin/claude"), patch(
                "subprocess.run"
            ) as mock_run:
                mock_run.return_value = subprocess.CompletedProcess(
                    args=[], returncode=1, stdout="", stderr="boom"
                )
                code = run_watchdog(
                    d,
                    adapter_name="claude-code",
                    once=True,
                    stdout=out,
                    allow_agent_invoke=True,
                )
            self.assertEqual(code, 0)
            updated = read_task_by_id(d, task.id)
            self.assertEqual(updated.status, TaskStatus.WAIT_FOR_HUMAN)
            self.assertEqual(updated.attempts, 1)
            self.assertIn("-> WAIT_FOR_HUMAN", out.getvalue())

    def test_live_invoke_timeout_escalates_to_wait_for_human(self):
        with tempfile.TemporaryDirectory() as d:
            task = create_task(d, "Live invoke timeout", status=TaskStatus.READY, max_attempts=3)
            out = io.StringIO()
            with patch("shutil.which", return_value="/usr/bin/claude"), patch(
                "subprocess.run"
            ) as mock_run:
                mock_run.side_effect = subprocess.TimeoutExpired(cmd="claude", timeout=900)
                code = run_watchdog(
                    d,
                    adapter_name="claude-code",
                    once=True,
                    stdout=out,
                    allow_agent_invoke=True,
                )
            self.assertEqual(code, 0)
            updated = read_task_by_id(d, task.id)
            self.assertEqual(updated.status, TaskStatus.WAIT_FOR_HUMAN)
            self.assertEqual(updated.attempts, 1)
            self.assertIn("timeout -> WAIT_FOR_HUMAN", out.getvalue())


if __name__ == "__main__":
    unittest.main()

