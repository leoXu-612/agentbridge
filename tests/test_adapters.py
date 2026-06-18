from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from agentbridge.adapters import ClaudeCodeAdapter, DryRunAdapter, get_adapter
from agentbridge.models import TaskStatus
from agentbridge.protocol import event_log_path, handoff_file_path, make_handoff_id
from agentbridge.storage import create_task, write_handoff


def read_events(base_dir: str) -> list[dict]:
    path = event_log_path(base_dir)
    try:
        with open(path, encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]
    except FileNotFoundError:
        return []


class TestAdapterIsLive(unittest.TestCase):
    def test_dry_run_is_not_live(self):
        self.assertFalse(DryRunAdapter().is_live())

    def test_claude_code_default_not_live(self):
        self.assertFalse(ClaudeCodeAdapter().is_live())

    def test_claude_code_allow_invoke_is_live(self):
        self.assertTrue(ClaudeCodeAdapter(allow_invoke=True).is_live())


class TestClaudeCodeAdapterDiscovery(unittest.TestCase):
    def test_discover_finds_command(self):
        adapter = ClaudeCodeAdapter(allow_invoke=False)
        with patch("shutil.which", return_value="/usr/local/bin/claude"):
            found = adapter.discover_agent()
        self.assertTrue(found)
        self.assertEqual(adapter._command, "/usr/local/bin/claude")

    def test_discover_checks_both_names(self):
        adapter = ClaudeCodeAdapter(allow_invoke=False)
        calls = []

        def fake_which(name):
            calls.append(name)
            return None

        with patch("shutil.which", side_effect=fake_which):
            adapter.discover_agent()
        self.assertIn("claude", calls)
        self.assertIn("claude-code", calls)

    def test_discover_without_command_preview_mode_returns_true(self):
        adapter = ClaudeCodeAdapter(allow_invoke=False)
        with patch("shutil.which", return_value=None):
            found = adapter.discover_agent()
        self.assertTrue(found)
        self.assertIsNone(adapter._command)

    def test_discover_without_command_invoke_mode_returns_false(self):
        adapter = ClaudeCodeAdapter(allow_invoke=True)
        with patch("shutil.which", return_value=None):
            found = adapter.discover_agent()
        self.assertFalse(found)
        self.assertIsNone(adapter._command)


class TestClaudeCodeAdapterPreview(unittest.TestCase):
    def test_preview_without_command(self):
        with tempfile.TemporaryDirectory() as d:
            task = create_task(d, "Preview task", status=TaskStatus.READY)
            adapter = ClaudeCodeAdapter(allow_invoke=False)
            adapter._command = None
            result = adapter.invoke_agent(task)
        self.assertEqual(result.status, "preview")
        self.assertEqual(result.agent, "claude-code")
        self.assertEqual(result.task_id, task.id)
        self.assertIn("preview", result.message.lower())

    def test_preview_with_command_includes_command_name(self):
        with tempfile.TemporaryDirectory() as d:
            task = create_task(d, "Preview with binary", status=TaskStatus.READY)
            adapter = ClaudeCodeAdapter(allow_invoke=False)
            adapter._command = "/usr/local/bin/claude"
            result = adapter.invoke_agent(task)
        self.assertEqual(result.status, "preview")
        self.assertIn("claude", result.message)

    def test_preview_does_not_call_subprocess(self):
        with tempfile.TemporaryDirectory() as d:
            task = create_task(d, "No subprocess", status=TaskStatus.READY)
            adapter = ClaudeCodeAdapter(allow_invoke=False)
            with patch("subprocess.run") as mock_run:
                adapter.invoke_agent(task)
        mock_run.assert_not_called()

    def test_prepare_context_includes_task_fields(self):
        with tempfile.TemporaryDirectory() as d:
            task = create_task(
                d,
                "Context task",
                status=TaskStatus.READY,
                files_to_read=["README.md"],
                acceptance_criteria=["tests pass"],
                constraints=["stdlib only"],
            )
            adapter = ClaudeCodeAdapter()
            ctx = adapter.prepare_context(task)
        self.assertEqual(ctx["task_id"], task.id)
        self.assertIn("README.md", ctx["prompt"])
        self.assertIn("tests pass", ctx["prompt"])
        self.assertIn("stdlib only", ctx["prompt"])


class TestClaudeCodeAdapterInvoke(unittest.TestCase):
    def _make_proc(self, returncode: int, stdout: str = "", stderr: str = "") -> object:
        return type("P", (), {"returncode": returncode, "stdout": stdout, "stderr": stderr})()

    def test_invoke_success(self):
        with tempfile.TemporaryDirectory() as d:
            task = create_task(d, "Invoke success", status=TaskStatus.READY)
            adapter = ClaudeCodeAdapter(allow_invoke=True)
            adapter._command = "/usr/local/bin/claude"
            with patch("subprocess.run", return_value=self._make_proc(0, stdout="done")):
                result = adapter.invoke_agent(task)
        self.assertEqual(result.status, "ok")
        self.assertIn("done", result.message)

    def test_invoke_nonzero_exit(self):
        with tempfile.TemporaryDirectory() as d:
            task = create_task(d, "Invoke failure", status=TaskStatus.READY)
            adapter = ClaudeCodeAdapter(allow_invoke=True)
            adapter._command = "/usr/local/bin/claude"
            with patch("subprocess.run", return_value=self._make_proc(1, stderr="something broke")):
                result = adapter.invoke_agent(task)
        self.assertEqual(result.status, "failed")
        self.assertIn("1", result.message)

    def test_invoke_timeout(self):
        with tempfile.TemporaryDirectory() as d:
            task = create_task(d, "Timeout task", status=TaskStatus.READY)
            adapter = ClaudeCodeAdapter(allow_invoke=True)
            adapter._command = "/usr/local/bin/claude"
            with patch("subprocess.run", side_effect=subprocess.TimeoutExpired(cmd="claude", timeout=900)):
                result = adapter.invoke_agent(task)
        self.assertEqual(result.status, "timeout")
        self.assertIn("timed out", result.message.lower())


class TestClaudeCodeAdapterEvents(unittest.TestCase):
    def test_write_events_appends_jsonl(self):
        with tempfile.TemporaryDirectory() as d:
            task = create_task(d, "Event task", status=TaskStatus.READY)
            adapter = ClaudeCodeAdapter(allow_invoke=False)
            adapter._command = None
            result = adapter.invoke_agent(task)
            adapter.write_events(d, result)
            events = read_events(d)
        event_names = [e["event"] for e in events]
        self.assertIn("adapter.claude_code", event_names)

    def test_event_contains_task_id_and_status(self):
        with tempfile.TemporaryDirectory() as d:
            task = create_task(d, "Event fields", status=TaskStatus.READY)
            adapter = ClaudeCodeAdapter(allow_invoke=False)
            adapter._command = None
            result = adapter.invoke_agent(task)
            adapter.write_events(d, result)
            events = read_events(d)
        cc_events = [e for e in events if e["event"] == "adapter.claude_code"]
        self.assertTrue(cc_events)
        ev = cc_events[0]
        self.assertEqual(ev["task_id"], task.id)
        self.assertEqual(ev["status"], "preview")


class TestHandoffProtocol(unittest.TestCase):
    def test_make_handoff_id_prefix(self):
        hid = make_handoff_id("claude-code", "TASK-20260615-120000-my-task")
        self.assertTrue(hid.startswith("HANDOFF-"))

    def test_make_handoff_id_contains_agent_slug(self):
        hid = make_handoff_id("claude-code", "TASK-20260615-120000-my-task")
        self.assertIn("claude-code", hid)

    def test_make_handoff_id_contains_task_slug(self):
        hid = make_handoff_id("claude-code", "TASK-20260615-120000-my-task")
        self.assertIn("my-task", hid)

    def test_handoff_file_path_is_under_handoffs(self):
        path = handoff_file_path("/base", "HANDOFF-20260615-120000-claude-code-my-task")
        self.assertIn("/handoffs/", path)
        self.assertTrue(path.endswith(".md"))


class TestHandoffContent(unittest.TestCase):
    def test_handoff_includes_required_sections(self):
        with tempfile.TemporaryDirectory() as d:
            task = create_task(
                d,
                "Handoff content test",
                status=TaskStatus.READY,
                files_to_read=["README.md"],
                files_to_write=["agentbridge/foo.py"],
                acceptance_criteria=["all tests pass"],
                constraints=["stdlib only"],
            )
            path = write_handoff(d, task, "claude-code")
            with open(path, encoding="utf-8") as f:
                content = f.read()
        self.assertIn(task.id, content)
        self.assertIn("Handoff content test", content)
        self.assertIn("README.md", content)
        self.assertIn("agentbridge/foo.py", content)
        self.assertIn("all tests pass", content)
        self.assertIn("stdlib only", content)
        self.assertIn("Acceptance Criteria", content)
        self.assertIn("Constraints", content)
        self.assertIn("Stop Conditions", content)
        self.assertIn("Reporting Format", content)

    def test_handoff_written_atomically_no_tmp_files(self):
        with tempfile.TemporaryDirectory() as d:
            task = create_task(d, "Atomic handoff", status=TaskStatus.READY)
            path = write_handoff(d, task, "claude-code")
            self.assertTrue(os.path.exists(path))
            handoff_dir = os.path.join(d, "handoffs")
            tmp_files = [f for f in os.listdir(handoff_dir) if f.endswith(".tmp")]
        self.assertEqual(tmp_files, [])

    def test_write_handoff_same_attempt_reuses_file(self):
        with tempfile.TemporaryDirectory() as d:
            task = create_task(d, "Repeated polling", status=TaskStatus.READY)
            first = write_handoff(d, task, "claude-code")
            second = write_handoff(d, task, "claude-code")
            handoff_dir = os.path.join(d, "handoffs")
            handoff_files = [f for f in os.listdir(handoff_dir) if f.endswith(".md")]
        self.assertEqual(first, second)
        self.assertEqual(len(handoff_files), 1)

    def test_write_handoff_new_attempt_creates_new_file(self):
        with tempfile.TemporaryDirectory() as d:
            task = create_task(d, "Retried task", status=TaskStatus.READY)
            first = write_handoff(d, task, "claude-code")
            task.attempts += 1
            second = write_handoff(d, task, "claude-code")
            handoff_dir = os.path.join(d, "handoffs")
            handoff_files = [f for f in os.listdir(handoff_dir) if f.endswith(".md")]
        self.assertNotEqual(first, second)
        self.assertEqual(len(handoff_files), 2)


class TestClaudeCodeAdapterHandoff(unittest.TestCase):
    def test_prepare_context_with_base_dir_writes_handoff_file(self):
        with tempfile.TemporaryDirectory() as d:
            task = create_task(d, "Handoff adapter test", status=TaskStatus.READY)
            adapter = ClaudeCodeAdapter(allow_invoke=False)
            ctx = adapter.prepare_context(task, base_dir=d)
            self.assertIsNotNone(ctx["handoff_path"])
            self.assertTrue(os.path.exists(ctx["handoff_path"]))
            self.assertIn("handoffs", ctx["handoff_path"])

    def test_prepare_context_without_base_dir_no_handoff(self):
        with tempfile.TemporaryDirectory() as d:
            task = create_task(d, "No handoff", status=TaskStatus.READY)
            adapter = ClaudeCodeAdapter(allow_invoke=False)
            ctx = adapter.prepare_context(task)
        self.assertIsNone(ctx["handoff_path"])

    def test_preview_with_base_dir_includes_handoff_path_in_message(self):
        with tempfile.TemporaryDirectory() as d:
            task = create_task(d, "Preview handoff message", status=TaskStatus.READY)
            adapter = ClaudeCodeAdapter(allow_invoke=False)
            adapter.prepare_context(task, base_dir=d)
            result = adapter.invoke_agent(task)
        self.assertEqual(result.status, "preview")
        self.assertIn("handoffs", result.message)

    def test_invoke_command_uses_handoff_path_not_full_prompt(self):
        with tempfile.TemporaryDirectory() as d:
            task = create_task(
                d,
                "Invoke handoff path check",
                status=TaskStatus.READY,
                acceptance_criteria=["all tests pass"],
            )
            adapter = ClaudeCodeAdapter(allow_invoke=True)
            adapter._command = "/usr/local/bin/claude"
            adapter.prepare_context(task, base_dir=d)

            captured: list[list[str]] = []

            def fake_run(cmd, **kwargs):
                captured.append(list(cmd))
                return type("P", (), {"returncode": 0, "stdout": "ok", "stderr": ""})()

            with patch("subprocess.run", side_effect=fake_run):
                adapter.invoke_agent(task)

        self.assertTrue(captured)
        cmd_str = " ".join(captured[0])
        self.assertIn("handoff", cmd_str.lower())
        self.assertNotIn("all tests pass", cmd_str)

    def test_event_includes_handoff_path(self):
        with tempfile.TemporaryDirectory() as d:
            task = create_task(d, "Event handoff path", status=TaskStatus.READY)
            adapter = ClaudeCodeAdapter(allow_invoke=False)
            adapter.prepare_context(task, base_dir=d)
            result = adapter.invoke_agent(task)
            adapter.write_events(d, result)
            events = read_events(d)
        cc = [e for e in events if e["event"] == "adapter.claude_code"]
        self.assertTrue(cc)
        self.assertIn("handoff_path", cc[0])
        self.assertIsNotNone(cc[0]["handoff_path"])


class TestGetAdapter(unittest.TestCase):
    def test_get_dry_run(self):
        adapter = get_adapter("dry-run")
        self.assertIsInstance(adapter, DryRunAdapter)

    def test_get_claude_code_defaults_no_invoke(self):
        adapter = get_adapter("claude-code")
        self.assertIsInstance(adapter, ClaudeCodeAdapter)
        self.assertFalse(adapter.allow_invoke)

    def test_get_claude_code_with_invoke(self):
        adapter = get_adapter("claude-code", allow_invoke=True)
        self.assertIsInstance(adapter, ClaudeCodeAdapter)
        self.assertTrue(adapter.allow_invoke)

    def test_unknown_adapter_raises(self):
        with self.assertRaises(ValueError):
            get_adapter("nonexistent")


if __name__ == "__main__":
    unittest.main()
