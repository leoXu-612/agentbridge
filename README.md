# AgentBridge

**Status: MVP / pre-1.0.** The core protocol, state machine, polling watchdog, and a `claude-code` adapter work and are covered by tests, but the design is still settling (see Known Risks below) and may change without a deprecation period.

AgentBridge is a file-based multi-agent orchestration framework.

Its purpose is to enable AI agents to collaborate asynchronously through shared project files.

Core principles:

1. Agents communicate through files.
2. Project memory persists outside chat sessions.
3. Human users remain the final authority.
4. State transitions are explicit.
5. Infinite agent loops must be prevented.
6. Token efficiency is a first-class design goal.

Core files:

* MEMORY.md
* FORCODEX.md
* FORCLAUDE.md
* AUTOMATION.md
* CHANGELOG.md

Initial supported agents:

* Codex CLI
* Claude Code CLI

Future support:

* Gemini
* Cursor Agent
* OpenHands

The long-term vision is to create a reusable protocol for AI-assisted software development, game development, research projects, and personal knowledge workflows.

## Structure

```
agentbridge/        Core library
  models.py         Task and Claim dataclasses, TaskStatus enum
  state_machine.py  Allowed transitions and validation
  protocol.py       ID generators and path helpers
  storage.py        Atomic JSON write, JSONL event append, task/claim I/O
  cli.py            Standard library command line control surface
  watchdog.py       Bounded polling watchdog
  adapters.py       Adapter interface, dry-run adapter, and Claude Code adapter
tests/              Standard library tests (no extra dependencies)
schemas/            JSON Schema for task and claim files
```

Runtime state lives under `.agentbridge/` (created by the orchestrator, not included in MVP):

```
.agentbridge/
  tasks/      Task JSON files
  handoffs/   Human-readable handoff Markdown
  claims/     Agent lease files
  events/     Append-only JSONL event logs
  memory/     Runtime memory snapshots
  locks/      Advisory lock files
  tmp/        Staging area for atomic writes
```

## Run tests

```bash
python -m unittest discover -s tests
```

## CLI

The MVP CLI uses only the Python standard library:

```bash
python -m agentbridge.cli init
python -m agentbridge.cli task create "Review README"
python -m agentbridge.cli task list
python -m agentbridge.cli task show TASK-...
python -m agentbridge.cli task transition TASK-... READY
python -m agentbridge.cli claim acquire TASK-... claude-code
python -m agentbridge.cli claim release TASK-... claude-code
python -m agentbridge.cli status
python -m agentbridge.cli watchdog --once --adapter dry-run
python -m agentbridge.cli watchdog --once --adapter claude-code
python -m agentbridge.cli watchdog --once --adapter claude-code --allow-agent-invoke
```

By default, runtime files are written under `.agentbridge/`. Use `--base-dir` to point at another runtime directory for tests or experiments.

## Claude Code adapter

The `claude-code` adapter prepares work packets for Claude Code CLI tasks.

**Default behavior (preview mode):**

Running the watchdog with `--adapter claude-code` without `--allow-agent-invoke` produces a preview of the command that would be invoked. No subprocess is executed, and the task's claim/status is left untouched: preview mode never claims a task or moves it out of `READY`. This is safe to run at any time. The same applies to the `dry-run` adapter, which always reports `noop` and never claims or transitions a task either.

```bash
python -m agentbridge.cli watchdog --once --adapter claude-code
```

**Invocation mode:**

Pass `--allow-agent-invoke` to allow the adapter to invoke the discovered Claude Code CLI binary. The adapter searches for `claude` and `claude-code` on `PATH` using `shutil.which`. If no binary is found in invocation mode, the watchdog exits with an error.

```bash
python -m agentbridge.cli watchdog --once --adapter claude-code --allow-agent-invoke
```

Unlike preview mode, invocation mode is a *live* invocation: the watchdog (not the adapter) owns the task lifecycle around it. Before invoking, it acquires a claim and transitions the task `READY -> CLAIMED -> RUNNING`. After the subprocess exits:

- Success (exit 0) transitions the task `RUNNING -> REVIEW`.
- A timeout escalates straight to `WAIT_FOR_HUMAN` (no automatic retry — a hang is treated as a distinct risk from a clean failure).
- Any other non-zero exit increments `task.attempts`; the task moves to `FAILED` if attempts remain under `max_attempts`, otherwise to `WAIT_FOR_HUMAN`.

In every case the claim acquired for the attempt is cleared once the task leaves `RUNNING`, so a `FAILED` task that a human later moves back to `READY` is not blocked by a stale claim lease. Moving a `FAILED` task back to `READY` is a manual `task transition` decision — there is no automatic retry loop.

Both modes write an `adapter.claude_code` event to the JSONL event log. The invocation mode enforces a 15-minute timeout per task attempt.

## Handoff files

When the watchdog runs a task through the `claude-code` adapter, it writes a structured Markdown handoff file under `.agentbridge/handoffs/` before invoking (or previewing) the agent.

Filename format (deterministic, no timestamp):

```
HANDOFF-{task-id}-{agent-slug}-a{attempt:03d}.md
```

The filename is keyed by task ID, agent, and the task's current `attempts` count, not by wall-clock time. Repeated watchdog polling cycles for a task that hasn't advanced past its current attempt (e.g. a `READY` task being previewed every cycle) reuse the same handoff file instead of writing a new one each time. A new attempt (`attempts` incremented after a `FAILED` retry) gets its own handoff: one handoff per attempt/run.

Each handoff file contains: Objective, Task Details, Files to Read, Files to Change, Acceptance Criteria, Constraints, Stop Conditions, and Reporting Format.

In invocation mode, the adapter passes a short instruction to Claude Code referencing the handoff file path, rather than embedding the full task prompt inline. This keeps shell arguments short and makes task context inspectable from the filesystem.

## State machine

```
DRAFT -> READY -> CLAIMED -> RUNNING -> REVIEW -> COMPLETE
                  |                 -> BLOCKED  -> READY | WAIT_FOR_HUMAN
                  |                 -> FAILED   -> READY | WAIT_FOR_HUMAN
                  |                 -> WAIT_FOR_HUMAN
                  -> READY
```

Terminal states: `COMPLETE`, `WAIT_FOR_HUMAN`.

## Known risks

- `RUNNING` staleness/crash recovery has no design yet: if the watchdog process dies mid-task, the task is stuck at `RUNNING` with no automatic path forward.
- Agent identity is a self-reported string, not an authenticated credential — the protocol trusts whatever `agent`/`actor` name a process writes into claim and event files.
- Conflicting writes are possible if claims and leases aren't respected by every adapter.
- `MEMORY.md` can become stale if it isn't kept curated rather than turned into a transcript.

See `MEMORY.md`'s Known Risks and Open Questions sections for the full, current list.

## Design decisions

See `ARCHITECTURE.md` and `MEMORY.md` for authoritative decisions.
