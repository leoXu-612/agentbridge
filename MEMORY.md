# AgentBridge Memory

This file stores durable project memory. It is not a transcript. Add only facts, decisions, risks, and constraints that reduce future re-analysis.

## Project Snapshot

Date: 2026-06-14

Project: AgentBridge

Goal: build a file-based multi-agent orchestration framework that allows AI agents to collaborate asynchronously through shared project files.

Initial target agents:

- Codex CLI.
- Claude Code CLI.

Future target agents:

- Gemini.
- Cursor Agent.
- OpenHands.

Core philosophy:

- Agents do not communicate directly.
- Agents communicate through shared files.
- Project files are the source of truth.
- Human users remain the final authority.

## Durable Decisions

### D001: File System As Coordination Layer

AgentBridge will coordinate agents through project files instead of direct agent-to-agent messaging. This makes state inspectable and recoverable.

### D002: Root Control Files Are Required Context

Every architecture or implementation task should begin by reading:

- `ROADMAP.md`
- `ARCHITECTURE.md`
- `MEMORY.md`
- `AUTOMATION.md`
- `FORCODEX.md`

Claude-specific implementation tasks should also read:

- `FORCLAUDE.md`

### D003: Markdown For Humans, JSON For Runtime

Use Markdown for roadmap, architecture, handoffs, memory, and reviews. Use JSON or JSONL for machine state, tasks, claims, locks, and events.

### D004: Human Authority On Ambiguity

When automation encounters unclear instructions, conflicting state, repeated failure, malformed files, unsafe operations, or missing acceptance criteria, it should move to `WAIT_FOR_HUMAN`.

### D005: Codex Is The Architect, Claude Is The Primary Implementer

Codex should focus on system design, planning, protocol design, risk analysis, handoff writing, and review. Claude Code should usually perform bounded implementation tasks.

### D006: Standard Library First

The first implementation should prefer a low-dependency local runtime. Python with the standard library is the current default recommendation for the MVP because it handles file IO, JSON, subprocesses, and polling cleanly across macOS and Linux.

This may be revisited if the project later needs a richer TypeScript ecosystem or a web dashboard.

### D007: Bare `Run` Starts The AgentBridge Workflow

When the human says exactly `Run`, Codex should start the AgentBridge automation workflow rather than treating it as a request to run tests. The workflow is: read control files, check automation status, inspect Claude handoff state, decide the next coordination action, run verification when appropriate, update durable records when needed, and stop at a clear bounded state.

`Run tests` remains the explicit command for test-only execution.

### D008: Claim Release Is A Valid Transition

Keep `CLAIMED -> READY` in the task state machine. It represents claim release before work starts, lease expiration, or adapter startup failure. It should clear or expire the claim visibly and write an event. Do not allow `RUNNING -> CLAIMED`.

### D009: Task IDs Are Timestamp-Slug For MVP

Use timestamp plus slug task IDs for the MVP because they are sortable and human-readable. Do not use counters as the primary ID because they create coordination pressure across agents. Do not use content-addressed IDs because task identity should survive task content edits. Add collision handling at the task creation/storage boundary when needed.

### D010: Watchdog Uses Polling First

The first watchdog runtime should use a standard-library polling loop. Filesystem event libraries can be optional later, but they should not be part of the MVP dependency surface.

### D011: Adapter Does Not Own Task State

Agent adapters should not transition tasks to `RUNNING`, `REVIEW`, `FAILED`, or `WAIT_FOR_HUMAN` directly. The watchdog/orchestrator owns task lifecycle transitions and claim handling. Adapters prepare context, invoke or preview agents, classify exits, and write adapter events.

### D012: Structured Handoff Files Before Real Invocation

The Claude Code adapter may use inline prompts for the first preview-era contract, but the next iteration should generate Markdown handoff files under `.agentbridge/handoffs/` and pass a short instruction or file path to the agent. This preserves inspectability and avoids large shell arguments.

### D013: Adapter Runtime Directory Is Optional For MVP

Keep `base_dir` optional on the current adapter interface for compatibility with adapters that do not emit files. The watchdog supplies it for file-producing adapters. A future protocol revision should replace loose optional arguments with an explicit adapter execution context containing runtime directory, run ID, and handoff path.

### D014: Handoff Status Is A Generation-Time Snapshot

Handoff files record the task status at handoff generation time. Adapters do not infer or change task status. Once the orchestrator owns invocation transitions, it should generate one handoff per attempt/run after the intended lifecycle transition.

### D016: Adapter `is_live()` Gates Orchestrator-Owned Transitions

Each adapter exposes `is_live() -> bool` (default `False`). The watchdog only acquires a claim and drives `READY -> CLAIMED -> RUNNING` when `adapter.is_live()` is true. Preview mode (`ClaudeCodeAdapter` with `allow_invoke=False`) and `DryRunAdapter` (always reports `noop`) are both non-live: pure observation, no claim, no state change. This exists because the state machine forbids `RUNNING -> CLAIMED`, so any non-live path that entered `RUNNING` would have no legal way back to `READY` until failure/retry policy exists — that would break the documented "preview is safe to run anytime" guarantee.

### D017: Live-Invocation Outcome Mapping (timeout vs. failure)

On a live invocation's non-`ok` outcome: `timeout` always escalates straight to `WAIT_FOR_HUMAN` with no retry (a hang is a distinct risk class — retrying is more likely to repeat the hang than recover). Any other non-zero exit increments `task.attempts` and goes to `FAILED` if attempts remain under `max_attempts`, otherwise to `WAIT_FOR_HUMAN`. This was an implementer-level default (not yet confirmed by a Codex review pass) — see `FORCODEX.md` 2026-06-18 report for the open question. `FAILED -> READY` is never automatic; it requires a human/CLI `task transition`, per the AUTOMATION.md loop-control rule against blind retries.

### D018: Claims Must Be Cleared When a Task Leaves RUNNING

`acquire_claim` writes a claim file when a live invocation starts. `release_claim` only works while the task is still `CLAIMED`, so it cannot clean up after a task has moved through `RUNNING` to `REVIEW`/`FAILED`/`WAIT_FOR_HUMAN`. Without an explicit cleanup step, a claim's 15-minute lease could outlive the attempt and incorrectly block a later `READY` retry (the watchdog's active-claim check would see it as still owned). `storage.clear_claim(base_dir, task_id, agent, actor)` removes the claim file unconditionally and is called by `watchdog.scan_once` after every live-invocation outcome. Found by direct reproduction (ran a live invocation to success, confirmed the claim file was still present afterward), not from a written task — worth remembering as a class of bug (claim lifecycle not 1:1 with task lifecycle) when adding new terminal-ish states later.

### D019: Handoff IDs Are Deterministic Per Task/Agent/Attempt, Not Timestamped

`make_handoff_id(agent, task_id, attempt)` no longer embeds a wall-clock timestamp. The handoff filename is keyed by `task_id`, `agent`, and the task's `attempts` count at generation time. `write_handoff` reuses an existing file for the same key instead of writing a new one. This implements the "one handoff per attempt/run" requirement from the 2026-06-18 Codex review: previously, every watchdog polling cycle on a `READY` task being previewed wrote a brand-new timestamped handoff, so a long-idle `READY` task would accumulate one handoff file per poll. A new attempt (after `increment_attempts` on a `FAILED` retry) still gets its own distinct handoff.

## Current Architecture State

Phase: 1 to 2 transition.

Current status:

- Root control files are initialized.
- MVP protocol APIs and a standard-library CLI are implemented.
- Bounded polling watchdog v1 and dry-run adapter are implemented.
- Safe Claude Code adapter preview/opt-in invocation path is implemented and accepted by Codex review.
- Structured Markdown handoff generation is implemented and accepted by Codex review.
- Orchestrator-owned live-invocation lifecycle is implemented: claim acquisition, `READY -> CLAIMED -> RUNNING`, success to `REVIEW`, failure/timeout to `FAILED`/`WAIT_FOR_HUMAN` with attempts tracking, and claim cleanup after every outcome. Not yet confirmed by Codex review — see `FORCODEX.md` 2026-06-18 reports.
- `RUNNING` staleness/crash recovery (a watchdog process dying mid-task) has no design yet — open risk, not just an open question.
- File protocol is implemented enough for local task lifecycle tests.
- Claude handoff channel is `FORCLAUDE.md`.

## Known Risks

- Infinite optimization loops if agents repeatedly revise the same files without objective acceptance criteria.
- Conflicting writes if claims and leases are not implemented carefully.
- Token waste if agents re-read large project files without summaries.
- Stale memory if `MEMORY.md` becomes a transcript instead of a curated decision log.
- Unsafe automation if destructive commands are not gated by human approval.
- Vendor coupling if adapter logic leaks into the state machine.

## Open Questions

- Should the first runtime CLI be named `agentbridge`, `ab`, or both?
- Should task files use JSON Schema from the start?
- Should human approval gates be represented as task states or separate approval files?
- Should `RUNNING` have its own staleness/lease check independent of the `CLAIMED` lease, to recover tasks stuck after a watchdog crash?
- Should `timeout` really skip the normal `attempts`/`max_attempts` path and always escalate to `WAIT_FOR_HUMAN` (D017), or should it count toward attempts like any other failure?

Resolved on 2026-06-14:

- MVP task IDs are timestamp-slug IDs with future collision handling.
- MVP watchdog uses polling first, with filesystem watching reserved as an optional later optimization.

## Update Policy

Update this file when:

- A durable architecture decision is made.
- A protocol or state-machine rule changes.
- A recurring failure mode is discovered.
- A future agent should avoid re-analyzing the same issue.

Do not update this file for:

- Routine command output.
- Temporary task notes.
- Unreviewed speculation.
- Secrets or credentials.
