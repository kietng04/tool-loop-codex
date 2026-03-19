---
name: codex-loop-runner
description: Use only when the user explicitly asks to use, build, extend, or run the general-purpose Codex loop-runner package in docs/codex-loop-runner. Do not use this skill automatically for unrelated loop or thesis tasks.
---

# Codex Loop Runner

This skill is for the general-purpose loop runner stored in:

- source repo: `/home/ubuntu/tool-loop-codex/docs/codex-loop-runner/scripts/loop_runner.py`
- installed skill copy: `/home/ubuntu/.codex/skills/codex-loop-runner/scripts/loop_runner.py`
- installed prompt compiler: `/home/ubuntu/.codex/skills/codex-loop-runner/scripts/prompt_compiler.py`
- installed schema: `/home/ubuntu/.codex/skills/codex-loop-runner/schemas/loop_result.schema.json`

## Explicit-use only

Use this skill only when the user clearly asks for one of these:

- use the `codex-loop-runner` package;
- build or modify the general loop-runner;
- debug the loop-runner JSON contract or thread-resume behavior;
- create prompts, configs, or wrappers around this loop-runner.

Do not apply this skill automatically to unrelated looping tasks. The user requested that this skill be used only on demand.

## What the package does

The package implements a reusable Codex loop pattern:

1. Optionally start a fresh planner `codex exec` session from a raw user goal.
2. Let the planner inspect the workspace and emit detailed generated inputs.
3. Start a fresh execution `codex exec` session.
4. Capture the execution `thread_id` from `--json` event output.
5. Store the raw agent response.
6. Require the agent to emit valid JSON as the loop contract.
7. Resume the same session with `codex exec resume <thread_id>`.
8. Stop only when the JSON says `done=true` and every definition-of-done item is satisfied.

## Files

### `scripts/prompt_compiler.py`

Compiles:

- planner prompts;
- bootstrap prompts;
- resume prompts;
- a consistent JSON response contract reminder.

### `scripts/loop_runner.py`

Runs the loop:

- supports prompt-driven planner mode that generates task/context/dod inputs;
- creates a run directory;
- emits progress logs to `stderr` for each Codex turn;
- writes prompts, raw responses, normalized state, and event logs;
- writes `run_summary.json` so the current/final run state is easy to inspect;
- extracts `thread_id`;
- validates JSON output;
- requests repair turns if the agent emits invalid JSON;
- supports `--codex-timeout-seconds` to fail fast on stalled Codex calls;
- stops when the contract says the work is truly done.

### `scripts/iteration_time_loop_runner.py`

Runs the same loop contract, but also enforces a total session time budget:

- accepts `--iteration-time-seconds`;
- caps each Codex turn by the remaining session budget;
- stops with `reason = "iteration_time_exhausted"` when time runs out.

### `schemas/loop_result.schema.json`

Documents the intended result shape:

- `done`
- `status`
- `summary`
- `deliverable_message`
- `next_step`
- `definition_of_done_check`
- `artifacts`
- `blocked`

## Recommended workflow

1. Choose one input mode:
   - explicit mode with task/context/dod files
   - planner mode with a raw goal or goal file
2. Run `loop_runner.py`.
3. Inspect the generated run directory.
4. If needed, resume or debug based on:
   - `planning/plan.json`
   - `run_summary.json`
   - prompts
   - raw responses
   - normalized loop state
   - captured `thread_id`

## Example invocation

```bash
python3 "/home/ubuntu/.codex/skills/codex-loop-runner/scripts/loop_runner.py" \
  --task-file "/abs/path/task.md" \
  --context-file "/abs/path/context.md" \
  --dod-file "/abs/path/definition-of-done.md" \
  --workspace "/abs/path/workspace" \
  --output-dir "/abs/path/loop-run-output" \
  --model "gpt-5.4" \
  --max-loops 5 \
  --codex-timeout-seconds 300
```

Time-budgeted variant:

```bash
python3 "/home/ubuntu/.codex/skills/codex-loop-runner/scripts/iteration_time_loop_runner.py" \
  --task-file "/abs/path/task.md" \
  --context-file "/abs/path/context.md" \
  --dod-file "/abs/path/definition-of-done.md" \
  --workspace "/abs/path/workspace" \
  --output-dir "/abs/path/loop-run-output" \
  --model "gpt-5.4" \
  --max-loops 20 \
  --iteration-time-seconds 1800
```

Planner-first example:

```bash
python3 "/Users/kietnguyen/Documents/New project/docs/codex-loop-runner/scripts/loop_runner.py" \
  --goal-file "/abs/path/user-goal.md" \
  --workspace "/abs/path/workspace" \
  --output-dir "/abs/path/loop-run-output" \
  --planner-model "gpt-5.4" \
  --model "gpt-5.4" \
  --max-loops 5
```

## Done detection rule

Treat the task as done only when all of the following are true:

- the final message parses as valid JSON;
- `done == true`;
- `status == "done"`;
- `blocked == false`;
- every `definition_of_done_check[].met == true`.

If any one of those fails, continue looping or request a repair turn.

## Verification

Run:

```bash
python3 -m unittest "/home/ubuntu/.codex/skills/codex-loop-runner/tests/test_loop_runner.py"
```

Use this before claiming the package still works after edits.
