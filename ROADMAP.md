# AgentBridge Roadmap

Status: IN_PROGRESS

AgentBridge is a file-based multi-agent orchestration framework. Its purpose is to let AI agents collaborate asynchronously through shared project files, while keeping project files as the source of truth and human users as the final authority.

## Guiding Principles

- Agents do not communicate directly.
- Agents communicate through shared files.
- Human-readable files are preferred for decisions, handoffs, and review.
- Machine-readable files are used only for state, locks, queues, and event logs.
- The framework must reduce repeated project re-analysis and token waste.
- The framework must stop cleanly when human input is required.
- Every automation loop must have explicit exit conditions.

## Phase 0: Project Control Plane

Goal: create the durable files that let agents coordinate without re-discovering project context.

Deliverables:

- `ROADMAP.md`: phased plan and success criteria.
- `ARCHITECTURE.md`: system design, protocol, state machine, and safety model.
- `MEMORY.md`: durable project memory and decision log.
- `AUTOMATION.md`: automation status and loop-control rules.
- `FORCODEX.md`: Codex role, workflow, and constraints.
- `FORCLAUDE.md`: implementation handoff for Claude Code.
- `CHANGELOG.md`: append-only history of meaningful changes.

Exit criteria:

- A new agent can read the root control files and understand the project state.
- Claude Code has a bounded implementation task.
- Codex can review future implementation against an explicit design.

## Phase 1: MVP Protocol Design

Goal: define the minimum viable file protocol for safe asynchronous collaboration.

Deliverables:

- File layout for project control files and runtime files.
- Handoff format for agent-to-agent work delegation.
- Task state machine.
- Memory model.
- Event log model.
- Lock and lease rules.
- Safety rules for destructive actions and secrets.

Exit criteria:

- A task can be created, claimed, worked, reviewed, completed, or blocked using only files.
- A human can inspect all state without running the orchestrator.
- Ambiguous or risky states resolve to `WAIT_FOR_HUMAN`.

## Phase 2: Runtime Orchestration Design

Goal: design the watchdog and adapter layer without coupling the framework to one agent vendor.

Deliverables:

- Watchdog orchestration model.
- Agent adapter interface.
- Codex CLI adapter contract.
- Claude Code CLI adapter contract.
- Loop control policy.
- Retry and backoff policy.
- Failure classification.

Exit criteria:

- Runtime can observe file changes and enqueue agent work.
- Runtime can invoke agent adapters through a stable interface.
- Runtime can stop on `WAIT_FOR_HUMAN`, `COMPLETE`, budget exhaustion, or repeated no-op loops.

## Phase 3: Implementation Review

Goal: review Claude Code implementations against the architecture.

Deliverables:

- Code review checklist.
- Protocol conformance review.
- State-machine tests.
- Safety and loop-control tests.
- Documentation drift review.

Exit criteria:

- MVP implementation matches the file protocol.
- Failure modes are understandable from files and logs.
- No automation path can enter an unbounded loop.

## Future Phases

- Gemini adapter.
- Cursor Agent adapter.
- OpenHands adapter.
- Cross-project template generation.
- Project-specific policy packs.
- Local dashboard for state inspection.
- Long-running monitor mode.
- Human approval gates.

## Current Priority

Implement orchestrator-owned task transitions around safe adapter invocation, with one handoff file per attempt/run.
