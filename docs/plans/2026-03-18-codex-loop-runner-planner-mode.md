# Codex Loop Runner Planner Mode Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add a prompt-driven planner phase to `docs/codex-loop-runner` so the tool can start from a high-level user goal, launch a fresh Codex CLI discovery thread, inspect the workspace, and generate detailed task/context/definition-of-done inputs before the main execution loop starts.

**Architecture:** Keep the existing execution loop intact and add a separate preparation phase ahead of it. The new preparation phase should use its own strict JSON contract, write planner artifacts to disk, and feed generated inputs into the existing execution loop so the package gains a discovery/planning workflow without becoming a large framework.

**Tech Stack:** Python 3 standard library, `unittest`, Markdown docs

---

### Task 1: Add tests for the planner prompt and planner contract

**Files:**
- Modify: `docs/codex-loop-runner/tests/test_loop_runner.py`
- Modify: `docs/codex-loop-runner/scripts/prompt_compiler.py`
- Modify: `docs/codex-loop-runner/scripts/loop_runner.py`

**Step 1: Write a failing test for planner prompt generation**

Assert that the planner prompt:
- frames the turn as a workspace discovery/planning phase
- instructs the agent to inspect files before proposing the result
- asks for a detailed definition of done
- requires valid JSON only

**Step 2: Write a failing test for planner result validation**

Assert that planner result parsing accepts a valid structure and rejects:
- missing `definition_of_done`
- too-short or empty `definition_of_done`
- wrong field types

**Step 3: Run the tests to confirm they fail**

Run: `python3 -m unittest "/Users/kietnguyen/Documents/New project/docs/codex-loop-runner/tests/test_loop_runner.py"`

Expected: the new planner tests fail before implementation.

### Task 2: Add tests for prompt-driven input preparation

**Files:**
- Modify: `docs/codex-loop-runner/tests/test_loop_runner.py`
- Modify: `docs/codex-loop-runner/scripts/loop_runner.py`

**Step 1: Write a failing test for planner artifact generation**

Mock the Codex command runner so the planner phase returns valid planning JSON. Assert that the tool writes:
- `planning/thread_id.txt`
- `planning/plan.json`
- `planning/generated-task.md`
- `planning/generated-context.md`
- `planning/generated-dod.md`

**Step 2: Keep the explicit-input mode untouched**

Do not regress the old mode that still accepts `task/context/dod` directly.

**Step 3: Run the tests to confirm the new preparation-path assertion fails**

Run: `python3 -m unittest "/Users/kietnguyen/Documents/New project/docs/codex-loop-runner/tests/test_loop_runner.py"`

Expected: planner preparation tests fail before implementation.

### Task 3: Implement the planner phase with the smallest useful surface

**Files:**
- Modify: `docs/codex-loop-runner/scripts/prompt_compiler.py`
- Modify: `docs/codex-loop-runner/scripts/loop_runner.py`
- Modify: `docs/codex-loop-runner/schemas/loop_result.schema.json`

**Step 1: Add planner prompt support**

Create a planner JSON contract with fields for:
- `refined_task`
- `context_summary`
- `definition_of_done`
- `assumptions`
- `risks`

**Step 2: Add planner result parsing and validation**

Keep it strict and operator-friendly:
- require non-empty strings
- require a non-empty detailed `definition_of_done` array
- normalize whitespace as needed

**Step 3: Add a preparation helper**

Implement a helper that:
- starts a fresh Codex CLI thread for planning
- repairs invalid planning JSON if needed
- writes planning artifacts to `output_dir/planning/`
- returns generated task/context/dod strings for the main loop

**Step 4: Keep the old execution loop intact**

Do not merge planning logic into the core run loop unless it materially simplifies the code.

### Task 4: Wire the CLI for two input modes

**Files:**
- Modify: `docs/codex-loop-runner/scripts/loop_runner.py`

**Step 1: Support explicit mode**

Preserve the existing:
- `--task-file`
- `--context-file`
- `--dod-file`

**Step 2: Add prompt-driven planner mode**

Add a new entry path using:
- `--goal`
- `--goal-file`
- optional planner-specific flags if genuinely needed

**Step 3: Validate CLI combinations clearly**

Reject ambiguous or incomplete combinations with actionable error messages.

### Task 5: Update docs for the new workflow

**Files:**
- Modify: `docs/codex-loop-runner/README.md`
- Modify: `docs/codex-loop-runner/SKILL.md`

**Step 1: Document the planner mode**

Explain:
- when to use explicit mode
- when to use prompt-driven planner mode
- what gets written under `planning/`

**Step 2: Keep examples copy-pasteable**

Add one example that starts from a raw prompt file instead of prebuilt task/context/dod files.

### Task 6: Verify the whole package

**Files:**
- Modify: `docs/codex-loop-runner/tests/test_loop_runner.py`
- Modify: `docs/codex-loop-runner/scripts/prompt_compiler.py`
- Modify: `docs/codex-loop-runner/scripts/loop_runner.py`
- Modify: `docs/codex-loop-runner/README.md`
- Modify: `docs/codex-loop-runner/SKILL.md`

**Step 1: Run the full test file**

Run: `python3 -m unittest "/Users/kietnguyen/Documents/New project/docs/codex-loop-runner/tests/test_loop_runner.py"`

Expected: all tests pass.

**Step 2: Review the docs and CLI shape**

Make sure the new planner mode feels like a natural extension, not a separate unrelated tool.

**Step 3: Summarize the capability honestly**

Call out that the tool now supports:
- explicit-input execution
- prompt-driven planning
- generated detailed definition of done
