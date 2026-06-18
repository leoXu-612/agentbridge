# AgentBridge Automation

Status: IN_PROGRESS

This file defines the current automation mode and stop rules for AgentBridge.

## Current Mode

Mode: MVP_RUNTIME_BOOTSTRAP

Meaning:

- Root control files are initialized.
- MVP protocol APIs, CLI, polling watchdog, dry-run adapter, and safe Claude Code adapter preview are implemented.
- Runtime automation is still bounded and must not run uncontrolled agent loops.
- Claude Code receives bounded implementation tasks through `FORCLAUDE.md`.

## Run Trigger

When the human says exactly `Run`, treat it as a request to start the AgentBridge automation workflow.

`Run` does not mean "run tests" by default. Tests should be run when the workflow reaches a verification step, or when the human explicitly says `Run tests`.

Until full orchestrator-owned state transitions exist, `Run` means:

1. Read the required control files.
2. Check the automation status.
3. Stop if status is `WAIT_FOR_HUMAN` or `COMPLETE`.
4. Inspect `FORCLAUDE.md`, recent implementation reports, and the project file state.
5. Decide the next workflow action:
   - write or refine a bounded Claude handoff;
   - review Claude's reported implementation;
   - run verification for completed implementation work;
   - update architecture, memory, or changelog when a durable decision changes.
6. Report the next state clearly to the human.

The Claude Code adapter is available in preview mode. Real invocation requires an explicit opt-in flag and must remain bounded.

## Status Rules

Automation status values:

- `IN_PROGRESS`: continue.
- `WAIT_FOR_HUMAN`: stop.
- `COMPLETE`: stop.

The current status is:

```text
IN_PROGRESS
```

## Mandatory Stop Conditions

Stop and set or request `WAIT_FOR_HUMAN` when:

- Instructions conflict.
- Required files are missing and cannot be safely created.
- A task lacks acceptance criteria.
- An agent attempts a destructive command without explicit human approval.
- A task fails repeatedly with the same error class.
- A task produces no meaningful diff after a retry.
- A claim conflict cannot be resolved from file timestamps and leases.
- A protocol file is malformed.
- A secret or credential appears in a task, handoff, memory, or log.

## Loop Control Policy

Default limits:

- Max attempts per task: 3.
- Max consecutive no-op attempts: 1.
- Max design rewrites without human review: 1.
- Max agent handoff chain depth before review: 2.
- Max runtime per agent invocation: 15 minutes unless overridden.

Loop prevention rules:

- Do not repeatedly modify the same design without measurable benefit.
- Do not retry failed work unless the retry changes the input, environment, or approach.
- Do not ask another agent to redo work that already met acceptance criteria.
- Do not continue after `WAIT_FOR_HUMAN` or `COMPLETE`.

## Watchdog Draft

The future watchdog should:

- Scan `.agentbridge/tasks/` for `READY` tasks.
- Validate task shape before invocation.
- Check claim files and leases.
- Invoke one adapter per task attempt.
- Write JSONL events.
- Stop on terminal or unsafe states.

The watchdog should not:

- Make architecture decisions.
- Rewrite root control files without a task.
- Hide state in process memory only.
- Continue when state cannot be explained from files.

## Human Approval Gates

Human approval is required for:

- Destructive Git commands.
- Deleting project files.
- Modifying files outside the workspace.
- Installing global dependencies.
- Running untrusted remote scripts.
- Changing core protocol states after implementation begins.
- Marking a blocked task as complete.
