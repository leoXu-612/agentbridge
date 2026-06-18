# AgentBridge Architecture

Status: DESIGN_DRAFT

AgentBridge is a file-based orchestration layer for asynchronous collaboration between AI agents. The architecture treats the project workspace as the coordination medium. Agents read and write files, not messages to each other.

## System Boundary

AgentBridge coordinates work among:

- Human users.
- Codex CLI.
- Claude Code CLI.
- Future agent CLIs such as Gemini, Cursor Agent, and OpenHands.

AgentBridge does not require agents to share memory, sockets, APIs, or chat sessions. It assumes each agent can read and write files in the project workspace.

## Source Of Truth

The source of truth is the project file tree.

Root control files:

- `ROADMAP.md`: phased project plan.
- `ARCHITECTURE.md`: system design and protocol.
- `MEMORY.md`: durable project memory and decision log.
- `AUTOMATION.md`: automation status and loop-control rules.
- `FORCODEX.md`: Codex operating instructions.
- `FORCLAUDE.md`: Claude Code handoff.
- `CHANGELOG.md`: historical record.

Runtime files, once implemented, should live under `.agentbridge/`:

```text
.agentbridge/
  tasks/
  handoffs/
  claims/
  runs/
  events/
  memory/
  locks/
  tmp/
```

Human-facing files should be Markdown. Machine-facing state should be JSON or JSONL.

## Core Design Decisions

Decision D001: file-based coordination

Agents coordinate through shared files only. This keeps state inspectable, portable, and recoverable.

Decision D002: Markdown for human intent, JSON for machine state

Handoffs, plans, reviews, and memory are Markdown. Tasks, claims, locks, and event logs are JSON or JSONL.

Decision D003: append-only history

Event logs and changelogs are append-only. Current state files may be overwritten through atomic writes.

Decision D004: human authority

Any unclear, unsafe, conflicting, or repeated-failure state resolves to `WAIT_FOR_HUMAN`.

Decision D005: minimal adapters

Agent adapters should translate file tasks into agent CLI invocations. They should not own the project state machine.

Decision D006: timestamp-slug task IDs for MVP

Task IDs use a timestamp plus a human-readable slug for the MVP. This keeps task files sortable and inspectable. Runtime task creation should check for file collisions and append a short numeric or random suffix if needed. Do not use content-addressed task IDs in the MVP because task identity should not change when task content is revised.

Decision D007: polling watchdog first

The MVP watchdog should use a simple standard-library polling loop. Filesystem event libraries may be added later as an optional optimization, but they should not be required for the first working runtime.

Decision D008: adapters do not own task state

Agent adapters should not transition task lifecycle state directly. The watchdog/orchestrator owns claim handling and transitions such as `CLAIMED -> RUNNING -> REVIEW/FAILED/WAIT_FOR_HUMAN`. Adapters prepare context, invoke or preview agents, classify exits, and write adapter events.

Decision D009: structured handoff files before real invocation

The Claude Code adapter may use inline prompts for the first preview-era contract. Before relying on real invocation, AgentBridge should generate Markdown handoff files under `.agentbridge/handoffs/` and pass a short instruction or file path to the agent.

Decision D010: one handoff per attempt/run

The orchestrator should generate one structured handoff for each task attempt/run and reuse it throughout that attempt. Polling cycles should not create unbounded duplicate handoff files for the same run.

## File Protocol

### Task Files

Task files represent units of work.

Recommended path:

```text
.agentbridge/tasks/TASK-YYYYMMDD-HHMMSS-slug.json
```

Minimum fields:

```json
{
  "id": "TASK-20260614-000000-example",
  "title": "Short task title",
  "status": "READY",
  "owner": null,
  "requested_by": "human",
  "created_at": "2026-06-14T00:00:00Z",
  "updated_at": "2026-06-14T00:00:00Z",
  "files_to_read": [],
  "files_to_write": [],
  "acceptance_criteria": [],
  "constraints": [],
  "attempts": 0,
  "max_attempts": 3,
  "depends_on": []
}
```

### Handoff Files

Handoff files are human-readable work packets.

Recommended path:

```text
.agentbridge/handoffs/HANDOFF-YYYYMMDD-HHMMSS-from-to-slug.md
```

Minimum sections:

- Objective.
- Required context.
- Files to read.
- Files to change.
- Constraints.
- Acceptance criteria.
- Stop conditions.
- Reporting format.

The root `FORCLAUDE.md` is the current simple handoff channel for Claude Code until the runtime protocol exists.

Runtime handoffs record a task status snapshot at generation time. The orchestrator determines when generation occurs; adapters do not mutate or reinterpret task state.

### Claim Files

Claim files prevent two agents from working the same task at the same time.

Recommended path:

```text
.agentbridge/claims/TASK-ID.agent.json
```

Minimum fields:

```json
{
  "task_id": "TASK-20260614-000000-example",
  "agent": "claude-code",
  "claimed_at": "2026-06-14T00:00:00Z",
  "lease_until": "2026-06-14T00:15:00Z",
  "run_id": "RUN-20260614-000000-claude-code"
}
```

Expired leases may be reclaimed by another agent after writing an event.

### Event Logs

Event logs describe what happened.

Recommended path:

```text
.agentbridge/events/YYYY-MM-DD.jsonl
```

Each line is one JSON object:

```json
{
  "time": "2026-06-14T00:00:00Z",
  "actor": "codex",
  "event": "task.created",
  "task_id": "TASK-20260614-000000-example",
  "summary": "Created task from human request"
}
```

## State Machine

Task states:

```text
DRAFT
  -> READY
  -> CLAIMED
  -> RUNNING
  -> REVIEW
  -> COMPLETE
```

Failure and pause states:

```text
CLAIMED -> READY
RUNNING -> BLOCKED
RUNNING -> FAILED
RUNNING -> WAIT_FOR_HUMAN
REVIEW  -> READY
REVIEW  -> WAIT_FOR_HUMAN
FAILED  -> READY
FAILED  -> WAIT_FOR_HUMAN
```

Automation status values:

- `IN_PROGRESS`: continue.
- `WAIT_FOR_HUMAN`: stop.
- `COMPLETE`: stop.

State rules:

- `DRAFT` means not yet actionable.
- `READY` means an agent may claim the task.
- `CLAIMED` means a valid lease exists.
- `RUNNING` means an agent is actively working.
- `REVIEW` means work is ready for another agent or a human to inspect.
- `COMPLETE` means no required work remains.
- `BLOCKED` means progress requires external information or state.
- `FAILED` means the attempt ended with an error and may be retried.
- `WAIT_FOR_HUMAN` means automation must stop.

`CLAIMED -> READY` is allowed only for claim release before work starts, lease expiration, or adapter startup failure. The claim release must be visible in file state and should write an event. Once a task reaches `RUNNING`, it should not return to `CLAIMED`.

## Memory Model

AgentBridge uses layered memory:

1. Project memory: `MEMORY.md`.
2. Runtime summaries: `.agentbridge/memory/*.md`.
3. Event history: `.agentbridge/events/*.jsonl`.
4. Handoff records: `.agentbridge/handoffs/*.md`.

`MEMORY.md` stores durable decisions and project facts that should survive across sessions. It should not become a transcript. It should contain only information that prevents future re-analysis.

Memory update rules:

- Add durable decisions, architecture constraints, protocol choices, and known risks.
- Do not store secrets.
- Do not store temporary command output unless it explains a durable issue.
- Prefer short entries with dates and decision IDs.

## Agent Roles

### Codex

Primary role:

- CTO and system architect.
- Reads control files before task work.
- Designs protocol and state machine.
- Writes precise handoffs for implementation agents.
- Reviews implementations.
- Updates roadmap, architecture, memory, and changelog.

Codex should avoid large implementation work unless explicitly requested.

### Claude Code

Primary role:

- Implementation agent.
- Reads `FORCLAUDE.md` and required control files.
- Makes bounded source changes.
- Runs verification commands.
- Reports changed files, tests run, and blockers.

Claude should not rewrite architecture without a handoff.

## Adapter Model

Each agent adapter should expose the same conceptual interface:

```text
discover_agent()
prepare_context(task)
invoke_agent(task, handoff)
capture_result(run)
classify_exit(run)
write_events(run)
```

Adapters may differ internally, but they must not bypass the shared file state.

Adapters return results; they do not own task lifecycle transitions. The orchestrator decides when a task is claimed, running, ready for review, failed, or waiting for a human.

## Watchdog Model

The watchdog observes `.agentbridge/tasks/` and `.agentbridge/handoffs/`.

Responsibilities:

- Detect `READY` tasks.
- Check claims and leases.
- Invoke the configured adapter.
- Write events.
- Stop on terminal or unsafe states.

MVP behavior:

- Use polling with `time.sleep`, not a required external filesystem-watch dependency.
- Make the polling interval configurable.
- Support a bounded mode for tests, such as max cycles or one-shot scan.
- Keep filesystem-event support as a later adapter behind the same watchdog interface.

Non-responsibilities:

- Deciding architecture.
- Editing project code directly.
- Resolving human judgment calls.

## Loop Control

Loop controls are mandatory.

Minimum policy:

- Maximum attempts per task: 3.
- Maximum runtime per attempt: adapter-specific, default 15 minutes.
- Maximum consecutive no-op attempts: 1.
- Maximum architecture rewrite attempts without human approval: 1.
- Repeated failure with the same error class resolves to `WAIT_FOR_HUMAN`.

No automation may repeatedly modify the same design without measurable benefit.

## Safety Rules

- Never store secrets in handoff, memory, task, event, or log files.
- Never run destructive filesystem or Git operations without explicit human approval.
- Never allow an adapter to modify files outside the workspace unless explicitly allowed.
- Prefer atomic writes: write to `.agentbridge/tmp/`, then rename.
- Avoid symlink traversal in runtime-controlled paths.
- Treat malformed task files as `WAIT_FOR_HUMAN`.
- Treat conflicting claims as `WAIT_FOR_HUMAN`.
- Treat missing acceptance criteria as `DRAFT` or `WAIT_FOR_HUMAN`.

## MVP Scope

In scope:

- File protocol.
- Handoff protocol.
- State machine.
- Memory model.
- Minimal watchdog design.
- Agent adapter contracts.
- Loop control and stop rules.

Out of scope for the first implementation:

- Web dashboard.
- Cloud sync.
- Multi-user permissions.
- Networked agent communication.
- Full plugin marketplace.
- Complex scheduling.
