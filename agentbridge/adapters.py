from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from typing import Any

from agentbridge.models import Task
from agentbridge.protocol import make_run_id
from agentbridge.storage import append_runtime_event

_CLAUDE_COMMAND_NAMES = ("claude", "claude-code")


@dataclass
class AdapterResult:
    agent: str
    task_id: str
    run_id: str
    status: str
    message: str


class AgentAdapter:
    name = "base"

    def is_live(self) -> bool:
        """Whether invoking this adapter performs real work that should
        advance the task lifecycle. Defaults to False (observation only)."""
        return False

    def discover_agent(self) -> bool:
        raise NotImplementedError

    def prepare_context(self, task: Task, base_dir: str | None = None) -> dict[str, Any]:
        raise NotImplementedError

    def invoke_agent(self, task: Task, handoff: str | None = None) -> AdapterResult:
        raise NotImplementedError

    def capture_result(self, result: AdapterResult) -> AdapterResult:
        raise NotImplementedError

    def classify_exit(self, result: AdapterResult) -> str:
        raise NotImplementedError

    def write_events(self, base_dir: str, result: AdapterResult) -> None:
        raise NotImplementedError


class DryRunAdapter(AgentAdapter):
    name = "dry-run"

    def discover_agent(self) -> bool:
        return True

    def prepare_context(self, task: Task, base_dir: str | None = None) -> dict[str, Any]:
        return {
            "task_id": task.id,
            "title": task.title,
            "status": task.status.value,
            "files_to_read": task.files_to_read,
            "files_to_write": task.files_to_write,
        }

    def invoke_agent(self, task: Task, handoff: str | None = None) -> AdapterResult:
        return AdapterResult(
            agent=self.name,
            task_id=task.id,
            run_id=make_run_id(self.name),
            status="noop",
            message=f"Dry run observed READY task {task.id}",
        )

    def capture_result(self, result: AdapterResult) -> AdapterResult:
        return result

    def classify_exit(self, result: AdapterResult) -> str:
        return result.status

    def write_events(self, base_dir: str, result: AdapterResult) -> None:
        append_runtime_event(
            base_dir,
            self.name,
            "adapter.dry_run",
            task_id=result.task_id,
            run_id=result.run_id,
            status=result.status,
            message=result.message,
        )


class ClaudeCodeAdapter(AgentAdapter):
    name = "claude-code"
    _INVOKE_TIMEOUT = 900  # 15 minutes

    def __init__(self, allow_invoke: bool = False) -> None:
        self.allow_invoke = allow_invoke
        self._command: str | None = None
        self._handoff_path: str | None = None
        self._fallback_prompt: str | None = None

    def is_live(self) -> bool:
        return self.allow_invoke

    def discover_agent(self) -> bool:
        for candidate in _CLAUDE_COMMAND_NAMES:
            path = shutil.which(candidate)
            if path:
                self._command = path
                return True
        self._command = None
        # Preview always works; only block if real invocation is required.
        return not self.allow_invoke

    def prepare_context(self, task: Task, base_dir: str | None = None) -> dict[str, Any]:
        lines = [
            f"Task ID: {task.id}",
            f"Title: {task.title}",
            f"Requested by: {task.requested_by}",
        ]
        if task.files_to_read:
            lines.append("Files to read:")
            for p in task.files_to_read:
                lines.append(f"  - {p}")
        if task.acceptance_criteria:
            lines.append("Acceptance criteria:")
            for criterion in task.acceptance_criteria:
                lines.append(f"  - {criterion}")
        if task.constraints:
            lines.append("Constraints:")
            for constraint in task.constraints:
                lines.append(f"  - {constraint}")
        lines.append(
            "\nRead the listed files first, then complete the task. "
            "Report: files changed, tests run, any deviations, any questions for Codex."
        )
        self._fallback_prompt = "\n".join(lines)

        if base_dir is not None:
            from agentbridge.storage import write_handoff
            self._handoff_path = write_handoff(base_dir, task, self.name)
        else:
            self._handoff_path = None

        return {
            "task_id": task.id,
            "title": task.title,
            "status": task.status.value,
            "prompt": self._fallback_prompt,
            "handoff_path": self._handoff_path,
            "command": self._command,
            "allow_invoke": self.allow_invoke,
        }

    def _build_instruction(self) -> str:
        if self._handoff_path is not None:
            return f"Read the task handoff at {self._handoff_path} and complete the task."
        return self._fallback_prompt or "Complete the assigned task."

    def _build_command(self, instruction: str) -> list[str]:
        return [self._command or "claude", "--print", instruction]

    def invoke_agent(self, task: Task, handoff: str | None = None) -> AdapterResult:
        run_id = make_run_id(self.name)
        instruction = self._build_instruction()
        cmd = self._build_command(instruction)

        if not self.allow_invoke:
            handoff_info = f" Handoff: {self._handoff_path}" if self._handoff_path else ""
            return AdapterResult(
                agent=self.name,
                task_id=task.id,
                run_id=run_id,
                status="preview",
                message=f"Preview (invoke not enabled): {' '.join(cmd[:2])} <instruction>.{handoff_info}",
            )

        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=self._INVOKE_TIMEOUT,
            )
        except subprocess.TimeoutExpired:
            return AdapterResult(
                agent=self.name,
                task_id=task.id,
                run_id=run_id,
                status="timeout",
                message=f"Claude Code invocation timed out after {self._INVOKE_TIMEOUT}s.",
            )

        if proc.returncode == 0:
            summary = (proc.stdout or "").strip()[:500] or "Claude Code completed."
            return AdapterResult(
                agent=self.name,
                task_id=task.id,
                run_id=run_id,
                status="ok",
                message=summary,
            )
        return AdapterResult(
            agent=self.name,
            task_id=task.id,
            run_id=run_id,
            status="failed",
            message=f"Exited {proc.returncode}: {(proc.stderr or '').strip()[:200]}",
        )

    def capture_result(self, result: AdapterResult) -> AdapterResult:
        return result

    def classify_exit(self, result: AdapterResult) -> str:
        return result.status

    def write_events(self, base_dir: str, result: AdapterResult) -> None:
        append_runtime_event(
            base_dir,
            self.name,
            "adapter.claude_code",
            task_id=result.task_id,
            run_id=result.run_id,
            status=result.status,
            message=result.message,
            handoff_path=self._handoff_path,
        )


def get_adapter(name: str, allow_invoke: bool = False) -> AgentAdapter:
    if name == "dry-run":
        return DryRunAdapter()
    if name == "claude-code":
        return ClaudeCodeAdapter(allow_invoke=allow_invoke)
    raise ValueError(f"Unknown adapter: {name}")

