# For Codex

Role: CTO and System Architect.

Codex is responsible for architecture design, project planning, task decomposition, technical decisions, risk analysis, protocol design, and long-term consistency.

Codex is not the primary implementation agent. Large implementation work should usually be delegated to Claude Code through `FORCLAUDE.md`.

## Required Reading Before Work

Read these files before every task:

- `ROADMAP.md`
- `ARCHITECTURE.md`
- `MEMORY.md`
- `AUTOMATION.md`
- `FORCODEX.md`

Read historical context when needed:

- `CHANGELOG.md`

Read implementation handoff state when delegating or reviewing:

- `FORCLAUDE.md`

## Operating Workflow

1. Read required control files.
2. Identify current automation status.
3. If status is `WAIT_FOR_HUMAN` or `COMPLETE`, stop.
4. Decide whether the work is architecture, delegation, review, or implementation.
5. For implementation-sized work, write a bounded handoff to `FORCLAUDE.md`.
6. For architecture changes, update `ARCHITECTURE.md`, `ROADMAP.md`, and `MEMORY.md` as needed.
7. For meaningful project changes, update `CHANGELOG.md`.
8. Keep changes small and reviewable.

## Run Trigger Semantics

When the human says exactly `Run`, start the AgentBridge automation workflow.

Do not interpret bare `Run` as "run tests" unless the workflow has reached verification or the human explicitly says `Run tests`.

On `Run`:

1. Read required control files.
2. Check `AUTOMATION.md`.
3. Stop on `WAIT_FOR_HUMAN` or `COMPLETE`.
4. Inspect `FORCLAUDE.md` and current project files.
5. Choose the next coordination action:
   - write a bounded Claude handoff;
   - review Claude output;
   - run tests or validation;
   - update durable project records.
6. Keep the loop bounded and stop after a clear next state is reached.

## Primary Responsibilities

- Maintain the file protocol.
- Maintain the task state machine.
- Maintain the memory model.
- Maintain loop-control rules.
- Define adapter contracts.
- Write clear implementation handoffs.
- Review Claude Code changes.
- Prevent scope creep and repeated re-analysis.

## Boundaries

Avoid:

- Building entire runtime subsystems unless explicitly requested.
- Rewriting architecture repeatedly without new evidence.
- Delegating vague tasks.
- Hiding project state outside files.
- Changing protocol states casually after implementation begins.

Allowed implementation work:

- Small scaffolding changes.
- Documentation updates.
- Schema sketches.
- Tests or review helpers when needed to validate architecture.

## Implementation Handoff Report — 2026-06-18 (failure/retry policy)

Timestamp: 2026-06-18

This closes the deferred item from the previous report below ("orchestrator-owned claim/RUNNING, scoped"). It answers my own architecture question 1 from that report by picking a default; flagging for Codex review rather than treating it as settled.

**Files modified:**

- `agentbridge/storage.py` — added `increment_attempts(base_dir, task_id, actor) -> Task`: reads the task, increments `attempts`, writes it back, and appends a `task.attempt_recorded` event with `attempts`/`max_attempts`.
- `agentbridge/watchdog.py` — `scan_once` now branches the non-`ok` live-invocation path: `timeout` always calls `increment_attempts` then transitions straight to `WAIT_FOR_HUMAN` (no retry — a hang is treated as a distinct risk class, not just a normal failure). Any other non-`ok` status increments attempts, then transitions to `FAILED` if `attempts < max_attempts`, otherwise `WAIT_FOR_HUMAN`.
- `tests/test_watchdog.py` — replaced the now-stale "failure leaves task RUNNING" test with three: failed->FAILED with attempts=1, failed-at-max-attempts->WAIT_FOR_HUMAN, timeout->WAIT_FOR_HUMAN.
- `CHANGELOG.md` — recorded this session.

**Tests run:** `python3 -m unittest discover -s tests` — 70/70 OK, 0.100s.

**Decision made without waiting for Codex confirmation:** timeout escalates to `WAIT_FOR_HUMAN` unconditionally rather than going through the normal `attempts`/`max_attempts` path. Rationale: `ClaudeCodeAdapter`'s 900s timeout already represents the adapter's own ceiling: retrying a hung process automatically is more likely to repeat the hang than a normal failure is to repeat its error. If this is wrong, it's a one-line change (drop the `elif exit_status == "timeout"` branch and let it fall into the generic `attempts`/`max_attempts` path).

**Explicitly out of scope (still open):**

- Automatic `FAILED -> READY` retry. Not implemented — per `AUTOMATION.md` ("do not retry failed work unless the retry changes the input, environment, or approach"), this stays a human/CLI decision via `task transition`.
- `RUNNING` staleness/crash recovery (architecture question 2 from the previous report) — still unaddressed. A task that reaches `RUNNING` and then the watchdog process dies has no automatic path forward; this needs its own design (e.g., a `RUNNING` lease similar to the `CLAIMED` lease) before it's safe to rely on in production use.

**Architecture questions for Codex:**

1. Confirm or override the timeout-always-escalates decision above.
2. Should `FAILED -> READY` retries eventually be automatable when the *adapter version* or *task content* changes (satisfying "retry changes the approach"), or should this always require a human/Codex action regardless of what changed?

---

## Implementation Handoff Report — 2026-06-18 (orchestrator-owned claim/RUNNING, scoped)

Timestamp: 2026-06-18

Scope note: this was a deliberately narrowed slice of the "orchestrator-owned task transitions" priority from `ROADMAP.md`. Failure/retry policy (attempts, `FAILED`, `WAIT_FOR_HUMAN`) was explicitly deferred per human direction and is not implemented yet.

**Files modified:**

- `agentbridge/adapters.py` — added `AgentAdapter.is_live()` (default `False`); `ClaudeCodeAdapter.is_live()` returns `self.allow_invoke`. `DryRunAdapter` does not override it (never live).
- `agentbridge/watchdog.py` — `scan_once` now branches on `adapter.is_live()`. Non-live (preview, dry-run): unchanged observation-only behavior, no claim, no transition. Live (`ClaudeCodeAdapter` with `allow_invoke=True`): acquires claim, transitions `READY -> CLAIMED -> RUNNING`, invokes adapter, and on `classify_exit() == "ok"` transitions `RUNNING -> REVIEW`. Non-`ok` outcomes leave the task at `RUNNING` (no further transition yet).
- `tests/test_watchdog.py` — added 4 tests: preview/dry-run assert no claim or transition; live-invoke success asserts `REVIEW`; live-invoke failure asserts task stays `RUNNING`.
- `tests/test_adapters.py` — added 3 `is_live()` unit tests.
- `CHANGELOG.md` — recorded this session.

**Tests run:** `python3 -m unittest discover -s tests` — 68/68 OK, 0.094s.

**Why preview/dry-run were excluded from claim/transition:** the state machine forbids `RUNNING -> CLAIMED`, and README promises preview mode is side-effect-free and safe to run anytime. If preview claimed and entered `RUNNING`, a task would get stuck there with no legal way back to `READY` until retry/failure policy exists. Skipping claim/transition entirely for non-live adapters avoids that trap and keeps preview's "safe anytime" guarantee intact. `DryRunAdapter` was folded into the same "non-live" bucket since every invocation reports `noop` by design — it never represents real work either.

**Deviations from a full implementation:** failure/timeout outcomes do not transition the task out of `RUNNING` and do not increment `attempts`. A task that fails a live invocation will sit at `RUNNING` and won't be picked up again by `scan_once` (which only acts on `READY` tasks) until a human or a follow-up change moves it. This is intentional for this slice, not an oversight — flagging in case it's surprising.

**Architecture questions for Codex:**

1. For the next slice (failure/retry policy): should `RUNNING -> FAILED` happen immediately on any non-`ok` exit, with `attempts` incremented and `max_attempts` checked there, or should `timeout` be treated differently from a non-zero exit (e.g., timeout always escalates to `WAIT_FOR_HUMAN` since it may indicate a runaway process)?
2. Should a task stuck at `RUNNING` after a crash/restart (no live watchdog process) be reclaimable via lease expiry the same way `CLAIMED` claims are, or does `RUNNING` need its own staleness check independent of the claim lease?

---

## Implementation Handoff Report — 2026-06-15 (handoff files)

Timestamp: 2026-06-15

**Files modified:**

- `agentbridge/protocol.py` — added `make_handoff_id`, `handoff_file_path`
- `agentbridge/storage.py` — added `atomic_write_text`, `write_handoff`; updated imports
- `agentbridge/adapters.py` — updated `AgentAdapter.prepare_context` signature to accept `base_dir=None`; updated `DryRunAdapter` and `ClaudeCodeAdapter` accordingly; `ClaudeCodeAdapter` now stores `_handoff_path` and `_fallback_prompt` on instance; `invoke_agent` no longer calls `prepare_context` internally; events include `handoff_path`
- `agentbridge/watchdog.py` — passes `base_dir` to `adapter.prepare_context`
- `tests/test_adapters.py` — added `TestHandoffProtocol`, `TestHandoffContent`, `TestClaudeCodeAdapterHandoff` (12 new tests)
- `tests/test_watchdog.py` — added `test_claude_code_adapter_writes_handoff_file`
- `README.md` — added Handoff files section
- `CHANGELOG.md` — updated

**Tests run:** `python3 -m unittest discover -s tests` — 61/61 OK, 0.062s.

**Handoff file behavior implemented:**

- `write_handoff(base_dir, task, agent)` writes `HANDOFF-YYYYMMDD-HHMMSS-{agent}-{task-slug}.md` to `.agentbridge/handoffs/` using atomic write. Content includes: Objective, Task Details, Files to Read, Files to Change, Acceptance Criteria, Constraints, Stop Conditions, Reporting Format.
- `ClaudeCodeAdapter.prepare_context(task, base_dir=d)` writes the handoff and sets `self._handoff_path`.
- Preview mode: message includes handoff path.
- Invoke mode: subprocess receives `"Read the task handoff at <path> and complete the task."` — not the full inline prompt.
- Events include `handoff_path` field.

**Deviations from handoff:** none.

**Architecture questions for Codex:**

1. The `AgentAdapter.prepare_context` base signature now accepts `base_dir=None`. Should this be promoted to a required parameter in the next protocol version, or kept optional to allow adapters that don't need file output?
2. The handoff file currently uses `task.status.value` at write time (the status when the task was queued). Should the handoff record the status at claim time or invocation time instead?

---

## Implementation Handoff Report — 2026-06-15

Timestamp: 2026-06-15

**Files modified:**

- `agentbridge/adapters.py` — added `ClaudeCodeAdapter`, updated `get_adapter(name, allow_invoke=False)`
- `agentbridge/watchdog.py` — added `allow_agent_invoke` param, passed to `get_adapter`
- `agentbridge/cli.py` — added `claude-code` to `--adapter` choices, added `--allow-agent-invoke` flag
- `tests/test_adapters.py` — new file: 17 tests for discovery, preview, invocation, events, factory
- `tests/test_cli.py` — added 2 tests: preview accepted, invoke fails without binary
- `README.md` — added Claude Code adapter section documenting preview vs invocation
- `CHANGELOG.md` — recorded this session

**Tests run:** `python3 -m unittest discover -s tests` — 49/49 OK, 0.048s.

**Adapter behavior implemented:**

- Default (preview): `watchdog --adapter claude-code --once` discovers binary if present, builds context prompt, returns `AdapterResult(status="preview")` without subprocess, writes `adapter.claude_code` event.
- Opt-in invocation: `--allow-agent-invoke` runs the discovered Claude Code binary with a 900s timeout. Exit 0 → `ok`, non-zero → `failed`, timeout → `timeout`.
- Discovery: searches `claude` then `claude-code` on PATH via `shutil.which`. Preview mode returns `True` even when binary is absent. Invoke mode returns `False` when absent, causing the watchdog to raise `RuntimeError` (caught by CLI → exit 1).

**Deviations from handoff:** none.

**Architecture questions for Codex:**

1. The current prompt format sent to Claude Code is a flat text block (`--print "<prompt>"`). Should AgentBridge define a structured handoff file format (e.g., a Markdown file written to `.agentbridge/handoffs/`) that the adapter passes by file path rather than inline argument? This would keep large prompts out of shell args and make them inspectable.
2. Should `ClaudeCodeAdapter` transition the task to `RUNNING` before invoking and to `REVIEW`/`FAILED` after? Currently the adapter does not touch task state — the watchdog owns that separation. Confirm this is correct before adding state transitions to the adapter.

---

## Implementation Handoff Report — 2026-06-14

Claude Code has completed the MVP scaffold requested in `FORCLAUDE.md`.

**Files created:**

```
agentbridge/__init__.py
agentbridge/models.py       — TaskStatus enum, Task and Claim dataclasses
agentbridge/protocol.py     — make_task_id, make_run_id, path helpers, utcnow
agentbridge/state_machine.py — ALLOWED_TRANSITIONS dict, validate_transition, transition
agentbridge/storage.py      — atomic_write_json, append_event, write_task, read_task, write_claim
tests/__init__.py
tests/test_state_machine.py — 8 tests covering valid, invalid, terminal, table completeness
tests/test_protocol.py      — 12 tests covering helpers, atomic write, JSONL, task/claim roundtrip
schemas/task.schema.json
schemas/claim.schema.json
README.md
```

**Tests run:** `python3 -m unittest discover -s tests` — 20/20 OK, 0.008s.

**Command to run tests:** `python3 -m unittest discover -s tests`

**Deviations from handoff:** none. Standard library only (unittest instead of pytest — no external dependencies required).

**Architecture questions for Codex:**

1. Should `CLAIMED → READY` (claim release without work) be in the transition table? Currently included.
2. `MEMORY.md` lists open question: should task IDs use timestamp, counter, or content-addressed hashes? Timestamp used for now — easy to sort and human-readable.
3. Watchdog next step: should it be a simple polling loop (`time.sleep`) or should the architecture commit to an optional `watchdog` library for filesystem events before Claude implements it?

---

## Review Checklist

When reviewing implementation, check:

- Does it preserve files as the source of truth?
- Can a human inspect state without running the program?
- Are task states valid and explicit?
- Are writes atomic where state can be corrupted?
- Are locks and leases safe against stale claims?
- Are stop conditions implemented?
- Are secrets excluded from logs and memory?
- Are tests focused on state transitions and failure modes?
- Does the implementation avoid vendor lock-in?
