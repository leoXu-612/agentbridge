# Changelog

All meaningful project changes should be recorded here.

## 2026-06-19

- Implemented the deferred "one handoff per attempt/run" item from the 2026-06-18 Codex review (`FORCLAUDE.md` Next Recommended Task / `ROADMAP.md` Current Priority).
- `protocol.make_handoff_id(agent, task_id, attempt=0)` now generates a deterministic ID keyed by task ID, agent, and attempt number instead of a wall-clock timestamp.
- `storage.write_handoff` now reuses the existing handoff file when one already exists for the same task+agent+attempt, instead of writing a new timestamped file on every call. A new attempt (after `increment_attempts`) gets its own handoff.
- This closes the non-blocking risk Codex flagged: repeated preview-mode polling cycles on a `READY` task no longer accumulate duplicate handoff files.
- Added 3 tests: same-attempt reuse, new-attempt creates a new file, and a watchdog-level test confirming 3 preview polling cycles produce exactly one handoff file. Test count: 73/73 passing.
- Updated README's handoff filename documentation to match.

## 2026-06-18

- Added `AgentAdapter.is_live()` (default `False`): `DryRunAdapter` is never live; `ClaudeCodeAdapter.is_live()` returns `self.allow_invoke`.
- Updated `watchdog.scan_once` to give the orchestrator ownership of claim acquisition and the `READY -> CLAIMED -> RUNNING` transition, but only when `adapter.is_live()` is true. Preview mode and `DryRunAdapter` remain pure observation: no claim, no state change.
- On a live invocation, `classify_exit() == "ok"` now transitions the task `RUNNING -> REVIEW`. Added 7 tests: `is_live()` unit tests, preview/dry-run no-claim assertions, live-invoke success-to-REVIEW. Test count: 68/68 passing.
- Added failure/retry policy: `storage.increment_attempts` persists `task.attempts` and writes a `task.attempt_recorded` event. In `watchdog.scan_once`, a non-`ok` live invocation now increments attempts and transitions the task: `failed` goes to `FAILED` unless `attempts >= max_attempts`, in which case it escalates straight to `WAIT_FOR_HUMAN`; `timeout` always escalates to `WAIT_FOR_HUMAN` immediately (no retry), since a hang is a distinct risk class from a clean non-zero exit. Replaced the now-stale "leaves task running" test with three tests covering failed->FAILED, failed-at-max-attempts->WAIT_FOR_HUMAN, and timeout->WAIT_FOR_HUMAN. Test count: 70/70 passing.
- Automatic `FAILED -> READY` retry is intentionally not implemented; per `AUTOMATION.md` loop-control policy ("do not retry failed work unless the retry changes the input, environment, or approach"), moving a `FAILED` task back to `READY` remains a human/CLI decision (`task transition`).
- Fixed a claim leak: claim files written by `acquire_claim` were never removed once a task left `RUNNING` (`release_claim` only applies while a task is still `CLAIMED`). Added `storage.clear_claim(base_dir, task_id, agent, actor)`, called by `watchdog.scan_once` after every live-invocation outcome (REVIEW, FAILED, or WAIT_FOR_HUMAN). Without this, a manually-revived `FAILED -> READY` task could be incorrectly skipped by the watchdog if the old claim's 15-minute lease had not yet expired. Added assertions in the existing live-invoke tests confirming the claim file is gone afterward.

## 2026-06-14

- Initialized AgentBridge root control files.
- Defined the project roadmap from control-plane bootstrap through MVP protocol, runtime orchestration, and implementation review.
- Drafted the file-based architecture, task state machine, memory model, adapter model, watchdog model, and loop-control policy.
- Added Codex operating instructions.
- Added a bounded Claude Code implementation handoff for a minimal Python standard-library scaffold.
- Defined bare `Run` as the trigger for the AgentBridge Codex-Claude automation workflow, not test-only execution.
- Answered Claude's architecture questions: keep `CLAIMED -> READY`, use timestamp-slug task IDs for MVP, and implement the first watchdog with standard-library polling.
- Implemented MVP protocol lifecycle APIs, standard-library CLI, dry-run adapter, bounded polling watchdog, and expanded tests for task/claim/watchdog behavior.
- Activated a new Claude Code handoff to implement a safe Claude adapter preview/opt-in invocation path.
- Reviewed and accepted Claude Code adapter implementation; recorded next decisions for structured handoff files and orchestrator-owned task transitions.

## 2026-06-15

- Implemented `ClaudeCodeAdapter` in `agentbridge/adapters.py`: command discovery via `shutil.which`, prompt/context builder, preview mode (default, no subprocess), and opt-in invocation mode with 15-minute timeout and exit classification.
- Added `--adapter claude-code` and `--allow-agent-invoke` flag to the watchdog CLI.
- Added `tests/test_adapters.py` covering discovery, preview, mocked subprocess success/failure/timeout, event writing, and `get_adapter` factory.
- Added two new CLI tests: preview mode accepted, invoke mode fails clearly when Claude Code binary is absent.
- Updated README to document preview vs invocation behavior.
- Test count: 49/49 passing.
- Activated a new Claude Code handoff to implement structured `.agentbridge/handoffs/` Markdown handoff files and route Claude adapter prompts through handoff paths.
- Implemented structured Markdown handoff files: `make_handoff_id` and `handoff_file_path` in `protocol.py`; `atomic_write_text` and `write_handoff` in `storage.py`.
- Updated `ClaudeCodeAdapter`: `prepare_context` accepts optional `base_dir` and writes a handoff file when provided; `invoke_agent` reads stored state without double-calling `prepare_context`; invoke mode uses short handoff-path instruction; events include `handoff_path`.
- Updated watchdog to pass `base_dir` to `adapter.prepare_context`.
- Added 12 new tests (handoff protocol, content, adapter-handoff behavior, watchdog handoff creation). Test count: 61/61 passing.

## 2026-06-18

- Reviewed and accepted structured handoff implementation; recorded adapter-context and handoff-status decisions.
- Identified next work: orchestrator-owned invocation lifecycle with one handoff per attempt/run.
