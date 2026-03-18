# Codex Loop Runner

Lightweight Python loop-runner for Codex tasks that need more than one turn.

The package now supports two entry paths:

1. explicit execution inputs (`task/context/dod`)
2. prompt-driven planner mode that first discovers the workspace and generates those inputs for you

The execution phase still wraps a `codex exec` session in a small outer loop:

1. start a fresh session
2. require a strict JSON status message
3. repair invalid JSON when possible
4. resume the same thread until the definition of done is truly met

It stays intentionally small. Unlike a larger autonomy framework, this package is optimized for one job: guiding an agent through a repeatable Codex loop with inspectable artifacts on disk.

## Why This Exists

Single-turn tool use is often not enough for tasks that need:

- honest done detection
- thread reuse across resumed turns
- a machine-readable progress contract
- a forensic trail you can inspect after a run

This package borrows the good product lessons from loop-based agent systems such as `ralph-loop-agent`, especially explicit loop state and operator-friendly observability, while keeping the implementation simple and Python-only.

## Architecture

There are now four moving parts:

- `scripts/prompt_compiler.py`
  - builds the planner, bootstrap, and resume prompts
  - repeats the JSON contracts so the agent knows exactly what to emit
- `scripts/loop_runner.py`
  - optionally runs a planner thread first
  - starts and resumes Codex
  - validates each JSON result
  - requests repair turns when the result is malformed
  - writes run artifacts and a top-level status summary
- `schemas/loop_result.schema.json`
  - documents the intended result shape for external tooling and docs

## Loop Contract

Each turn must end with a JSON object containing:

- `done`
- `status`
- `summary`
- `deliverable_message`
- `next_step`
- `definition_of_done_check`
- `artifacts`
- `blocked`

Best-practice expectations:

- every definition-of-done line should be covered explicitly in `definition_of_done_check`
- `status` should normally be one of `continue`, `done`, or `blocked`
- `artifacts` should use absolute paths whenever the agent can point to concrete files
- `blocked=true` should mean a real blocker, not just unfinished work

For backward compatibility, the runner also accepts `status="completed"` and normalizes it to `done`.

## Input Modes

### 1. Explicit Mode

Use this when you already know exactly what the execution loop should receive:

- `--task-file`
- `--context-file`
- `--dod-file`

### 2. Planner Mode

Use this when you only have a raw user goal or prompt:

- `--goal`
- `--goal-file`
- optional `--planner-context` or `--planner-context-file`

Planner mode starts a fresh Codex discovery thread that inspects the workspace and generates:

- `generated-task.md`
- `generated-context.md`
- `generated-dod.md`

Those generated inputs are then fed into the normal execution loop.

## Run Directory Layout

Each run writes a structured output directory like this:

```text
run-output/
  planning/
    planner-prompt.txt
    planner.jsonl
    planner.raw.txt
    plan.json
    thread_id.txt
    generated-task.md
    generated-context.md
    generated-dod.md
  run_summary.json
  thread_id.txt
  prompts/
    bootstrap.txt
    loop-2.txt
    loop-2.repair-1.txt
  responses/
    loop-1.raw.txt
    loop-2.raw.txt
    loop-2.repair-1.raw.txt
  events/
    loop-1.jsonl
    loop-2.jsonl
    loop-2.repair-1.jsonl
  state/
    loop-1.json
    loop-2.json
```

### `run_summary.json`

This file is the fastest way to inspect the current or final state of a run. It includes:

- model and workspace
- thread id
- loop count
- repair count
- stop reason
- last error
- last normalized loop result
- timestamps for start, update, and finish

## Basic Workflow

### Explicit Mode

1. Write a task file.
2. Write a context file.
3. Write a definition-of-done file with one item per line.
4. Run the loop runner.
5. Inspect `run_summary.json`, `state/`, and the raw responses if something looks off.

Example:

```bash
python3 "/Users/kietnguyen/Documents/New project/docs/codex-loop-runner/scripts/loop_runner.py" \
  --task-file "/abs/path/task.md" \
  --context-file "/abs/path/context.md" \
  --dod-file "/abs/path/definition-of-done.md" \
  --workspace "/abs/path/workspace" \
  --output-dir "/abs/path/loop-run-output" \
  --model "gpt-5.4" \
  --max-loops 5
```

### Planner Mode

1. Write a raw prompt or goal.
2. Run the loop runner with `--goal` or `--goal-file`.
3. Inspect `planning/plan.json` and the generated input files.
4. Let the main loop continue with those generated inputs.

Example:

```bash
python3 "/Users/kietnguyen/Documents/New project/docs/codex-loop-runner/scripts/loop_runner.py" \
  --goal-file "/abs/path/user-goal.md" \
  --planner-context-file "/abs/path/planner-notes.md" \
  --workspace "/abs/path/workspace" \
  --output-dir "/abs/path/loop-run-output" \
  --planner-model "gpt-5.4" \
  --model "gpt-5.4" \
  --max-loops 5
```

## Verification

Run the test suite before claiming the package still works:

```bash
python3 -m unittest "/Users/kietnguyen/Documents/New project/docs/codex-loop-runner/tests/test_loop_runner.py"
```

## What This Package Is Not

This package is not trying to be:

- a general agent framework
- a rich tool orchestration runtime
- a UI product
- a replacement for Codex itself

It is a thin, debuggable outer loop for Codex runs.
