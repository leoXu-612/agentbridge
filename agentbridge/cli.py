from __future__ import annotations

import argparse
import json
import sys
from typing import Sequence, TextIO

from agentbridge.models import TaskStatus
from agentbridge.storage import (
    acquire_claim,
    create_task,
    init_runtime,
    list_claims,
    list_tasks,
    read_task_by_id,
    release_claim,
    task_to_dict,
    transition_task,
)
from agentbridge.watchdog import run_watchdog


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="agentbridge")
    parser.add_argument("--base-dir", default=".agentbridge", help="AgentBridge runtime directory")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("init", help="Create the .agentbridge runtime directories")
    subparsers.add_parser("status", help="Show runtime task and claim counts")

    task_parser = subparsers.add_parser("task", help="Manage tasks")
    task_sub = task_parser.add_subparsers(dest="task_command", required=True)

    task_create = task_sub.add_parser("create", help="Create a task")
    task_create.add_argument("title")
    task_create.add_argument("--status", choices=[TaskStatus.DRAFT.value, TaskStatus.READY.value], default=TaskStatus.DRAFT.value)
    task_create.add_argument("--requested-by", default="human")
    task_create.add_argument("--acceptance", action="append", default=[])
    task_create.add_argument("--file-read", action="append", default=[])
    task_create.add_argument("--file-write", action="append", default=[])
    task_create.add_argument("--constraint", action="append", default=[])

    task_sub.add_parser("list", help="List tasks")

    task_show = task_sub.add_parser("show", help="Show one task as JSON")
    task_show.add_argument("task_id")

    task_transition = task_sub.add_parser("transition", help="Transition a task")
    task_transition.add_argument("task_id")
    task_transition.add_argument("status", choices=[status.value for status in TaskStatus])
    task_transition.add_argument("--actor", default="human")

    claim_parser = subparsers.add_parser("claim", help="Manage claims")
    claim_sub = claim_parser.add_subparsers(dest="claim_command", required=True)

    claim_acquire = claim_sub.add_parser("acquire", help="Acquire a task claim")
    claim_acquire.add_argument("task_id")
    claim_acquire.add_argument("agent")
    claim_acquire.add_argument("--lease-minutes", type=int, default=15)

    claim_release = claim_sub.add_parser("release", help="Release a task claim")
    claim_release.add_argument("task_id")
    claim_release.add_argument("agent")
    claim_release.add_argument("--actor")

    watchdog = subparsers.add_parser("watchdog", help="Run the bounded polling watchdog")
    watchdog.add_argument("--once", action="store_true")
    watchdog.add_argument("--max-cycles", type=int)
    watchdog.add_argument("--interval", type=float, default=1.0)
    watchdog.add_argument("--adapter", choices=["dry-run", "claude-code"])
    watchdog.add_argument(
        "--allow-agent-invoke",
        action="store_true",
        help="Allow the adapter to invoke the real agent CLI (off by default)",
    )

    return parser


def _print_status(base_dir: str, stdout: TextIO) -> None:
    tasks = list_tasks(base_dir)
    claims = list_claims(base_dir)
    counts = {status.value: 0 for status in TaskStatus}
    for task in tasks:
        counts[task.status.value] += 1
    print(f"tasks: {len(tasks)}", file=stdout)
    for status, count in counts.items():
        if count:
            print(f"{status}: {count}", file=stdout)
    print(f"claims: {len(claims)}", file=stdout)


def run(argv: Sequence[str] | None = None, stdout: TextIO | None = None, stderr: TextIO | None = None) -> int:
    out = stdout or sys.stdout
    err = stderr or sys.stderr
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "init":
            init_runtime(args.base_dir)
            print(args.base_dir, file=out)
            return 0

        if args.command == "status":
            _print_status(args.base_dir, out)
            return 0

        if args.command == "task":
            if args.task_command == "create":
                task = create_task(
                    args.base_dir,
                    title=args.title,
                    status=TaskStatus(args.status),
                    requested_by=args.requested_by,
                    files_to_read=args.file_read,
                    files_to_write=args.file_write,
                    acceptance_criteria=args.acceptance,
                    constraints=args.constraint,
                )
                print(task.id, file=out)
                return 0
            if args.task_command == "list":
                for task in list_tasks(args.base_dir):
                    print(f"{task.id}\t{task.status.value}\t{task.title}", file=out)
                return 0
            if args.task_command == "show":
                task = read_task_by_id(args.base_dir, args.task_id)
                print(json.dumps(task_to_dict(task), indent=2), file=out)
                return 0
            if args.task_command == "transition":
                task = transition_task(args.base_dir, args.task_id, TaskStatus(args.status), actor=args.actor)
                print(f"{task.id}\t{task.status.value}", file=out)
                return 0

        if args.command == "claim":
            if args.claim_command == "acquire":
                claim = acquire_claim(args.base_dir, args.task_id, args.agent, lease_minutes=args.lease_minutes)
                print(f"{claim.task_id}\t{claim.agent}\t{claim.run_id}", file=out)
                return 0
            if args.claim_command == "release":
                task = release_claim(args.base_dir, args.task_id, args.agent, actor=args.actor)
                print(f"{task.id}\t{task.status.value}", file=out)
                return 0

        if args.command == "watchdog":
            return run_watchdog(
                args.base_dir,
                adapter_name=args.adapter,
                once=args.once,
                max_cycles=args.max_cycles,
                interval=args.interval,
                stdout=out,
                allow_agent_invoke=args.allow_agent_invoke,
            )
    except (FileNotFoundError, ValueError, RuntimeError) as exc:
        print(f"error: {exc}", file=err)
        return 1

    parser.error("unhandled command")
    return 2


def main() -> None:
    raise SystemExit(run())


if __name__ == "__main__":
    main()

