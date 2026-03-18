# Codex Loop Runner Quality Upgrade Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Upgrade the local `docs/codex-loop-runner` package so it keeps the same "guide the agent through a loop" purpose while adopting stronger contract validation, better run-state reporting, and clearer package docs inspired by `ralph-loop-agent`.

**Architecture:** Keep the current Python CLI shape, but separate the loop contract and run-status concerns into small helpers so the loop engine is easier to reason about and inspect. Borrow the good parts from Ralph's design philosophy, especially explicit loop state, observability, and clearer operator-facing documentation, without turning this package into a large framework.

**Tech Stack:** Python 3 standard library, `unittest`, Markdown docs

---

### Task 1: Capture the reference-driven design direction

**Files:**
- Create: `docs/plans/2026-03-18-codex-loop-runner-quality-upgrade.md`
- Modify: `docs/codex-loop-runner/README.md`

**Step 1: Record the main takeaways from `ralph-loop-agent`**

Write down the ideas we are intentionally borrowing:
- explicit outer-loop state
- stronger completion contract semantics
- operator-facing documentation with architecture and workflow

**Step 2: Keep scope intentionally narrow**

Do not rebuild the package as a framework.
Ship only:
- stricter loop-result validation
- machine-readable run summary output
- improved docs

### Task 2: Write failing tests for contract hardening

**Files:**
- Modify: `docs/codex-loop-runner/tests/test_loop_runner.py`
- Modify: `docs/codex-loop-runner/scripts/loop_runner.py`

**Step 1: Write a failing test for invalid `status` values**

Add a test asserting that `parse_loop_result()` rejects unknown statuses such as `"almost_done"`.

**Step 2: Write a failing test for malformed `artifacts` values**

Add a test asserting that `parse_loop_result()` rejects non-string artifact entries.

**Step 3: Write a failing test for empty definition-of-done checks**

Add a test asserting that `parse_loop_result()` rejects an empty `definition_of_done_check` array.

**Step 4: Run the targeted test file**

Run: `python3 -m unittest "/Users/kietnguyen/Documents/New project/docs/codex-loop-runner/tests/test_loop_runner.py"`

Expected: new tests fail for the current implementation.

### Task 3: Write a failing test for run-summary reporting

**Files:**
- Modify: `docs/codex-loop-runner/tests/test_loop_runner.py`
- Modify: `docs/codex-loop-runner/scripts/loop_runner.py`

**Step 1: Add a run-loop integration-style test with mocked Codex subprocesses**

Patch the command runner so `run_loop()` sees:
- one initial valid JSON result
- a `thread.started` event
- a final done state

**Step 2: Assert a machine-readable summary file is written**

Verify the output directory gains a top-level summary/status JSON file that includes:
- `thread_id`
- `loop_count`
- `stop_reason`
- final parsed result

**Step 3: Run the targeted test file**

Run: `python3 -m unittest "/Users/kietnguyen/Documents/New project/docs/codex-loop-runner/tests/test_loop_runner.py"`

Expected: the new run-summary assertion fails before implementation.

### Task 4: Implement the minimal production changes

**Files:**
- Modify: `docs/codex-loop-runner/scripts/loop_runner.py`
- Modify: `docs/codex-loop-runner/scripts/prompt_compiler.py`
- Modify: `docs/codex-loop-runner/schemas/loop_result.schema.json`

**Step 1: Tighten loop-result validation**

Implement small helpers/constants so validation covers:
- allowed statuses
- non-empty `definition_of_done_check`
- string-only `artifacts`

Keep backward compatibility for `"completed"` if needed by normalizing or explicitly allowing it.

**Step 2: Add run-summary writing**

Write a top-level machine-readable summary file in the run output directory and update it whenever:
- the run starts
- a repair occurs
- a loop is parsed
- the loop stops

**Step 3: Improve prompt/compiler contract wording**

Clarify that:
- each definition-of-done item should be checked explicitly
- `blocked=true` should only be used for real blockers
- artifact paths should be absolute when possible

**Step 4: Keep the implementation simple**

Prefer small helper functions and plain dicts over a large refactor.

### Task 5: Refresh package docs from an operator viewpoint

**Files:**
- Create: `docs/codex-loop-runner/README.md`
- Modify: `docs/codex-loop-runner/SKILL.md`

**Step 1: Write a concise README**

Cover:
- what the package does
- architecture
- run directory layout
- common workflow
- verification command

**Step 2: Keep the skill aligned**

Refresh wording only where the README introduces clearer terminology or new summary-file behavior.

### Task 6: Verify end-to-end

**Files:**
- Modify: `docs/codex-loop-runner/tests/test_loop_runner.py`
- Modify: `docs/codex-loop-runner/scripts/loop_runner.py`
- Modify: `docs/codex-loop-runner/scripts/prompt_compiler.py`
- Modify: `docs/codex-loop-runner/schemas/loop_result.schema.json`
- Create: `docs/codex-loop-runner/README.md`

**Step 1: Run the test suite**

Run: `python3 -m unittest "/Users/kietnguyen/Documents/New project/docs/codex-loop-runner/tests/test_loop_runner.py"`

Expected: all tests pass.

**Step 2: Review the diff for clarity**

Check that the package still reads as a lightweight loop-runner rather than a new framework.

**Step 3: Summarize the borrowed ideas honestly**

Call out what came from Ralph conceptually and what we intentionally did not copy.
