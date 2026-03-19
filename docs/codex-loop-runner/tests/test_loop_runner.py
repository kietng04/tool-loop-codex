import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from loop_runner import (  # type: ignore
    CodexCommandTimeoutError,
    LoopResultError,
    decode_subprocess_output,
    extract_thread_id,
    parse_planner_result,
    parse_loop_result,
    prepare_prompt_driven_inputs,
    read_lines_file,
    run_loop,
    run_codex_command,
    should_stop_loop,
)
from prompt_compiler import (  # type: ignore
    build_bootstrap_prompt,
    build_planner_prompt,
    build_resume_prompt,
    load_definition_of_done,
)
from iteration_time_loop_runner import (  # type: ignore
    build_iteration_time_exhausted_result,
    remaining_iteration_time_seconds,
    resolve_turn_timeout_seconds,
)


class PromptCompilerTests(unittest.TestCase):
    def test_bootstrap_prompt_contains_task_context_dod_and_json_contract(self) -> None:
        prompt = build_bootstrap_prompt(
            task="Improve the thesis draft.",
            context="Current PDF path: /tmp/latest.pdf",
            definition_of_done=[
                "All front matter is final-safe.",
                "Page numbers are bottom-right.",
            ],
        )

        self.assertIn("Improve the thesis draft.", prompt)
        self.assertIn("Current PDF path: /tmp/latest.pdf", prompt)
        self.assertIn("All front matter is final-safe.", prompt)
        self.assertIn("Page numbers are bottom-right.", prompt)
        self.assertIn("valid JSON object only", prompt)
        self.assertIn('"done"', prompt)

    def test_resume_prompt_contains_previous_state_and_contract_reminder(self) -> None:
        prompt = build_resume_prompt(
            task="Improve the thesis draft.",
            definition_of_done=["No draft traces remain."],
            previous_state={
                "done": False,
                "next_step": "Fix the footer.",
            },
        )

        self.assertIn("Improve the thesis draft.", prompt)
        self.assertIn("No draft traces remain.", prompt)
        self.assertIn('"next_step": "Fix the footer."', prompt)
        self.assertIn("Return valid JSON only", prompt)

    def test_load_definition_of_done_normalizes_markdown_bullets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            dod_file = Path(tmp_dir) / "definition-of-done.md"
            dod_file.write_text(
                "\n".join(
                    [
                        "The task is done only if all checks below are true:",
                        "",
                        "- First criterion",
                        "* Second criterion",
                        "  - Third criterion",
                    ]
                ),
                encoding="utf-8",
            )

            items = load_definition_of_done([], str(dod_file))

        self.assertEqual(
            items,
            [
                "First criterion",
                "Second criterion",
                "Third criterion",
            ],
        )

    def test_planner_prompt_requests_workspace_scan_and_detailed_definition_of_done(self) -> None:
        prompt = build_planner_prompt(
            goal="Add prompt-driven planner mode to the loop runner.",
            planner_context="The repo already has a Python execution loop.",
        )

        self.assertIn("workspace discovery and planning phase", prompt)
        self.assertIn("inspect the workspace", prompt)
        self.assertIn("detailed definition of done", prompt)
        self.assertIn("valid JSON object only", prompt)
        self.assertIn('"refined_task"', prompt)


class LoopRunnerParsingTests(unittest.TestCase):
    def test_extract_thread_id_from_jsonl_events(self) -> None:
        events = "\n".join(
            [
                json.dumps({"type": "thread.started", "thread_id": "abc-123"}),
                json.dumps({"type": "turn.started"}),
            ]
        )

        self.assertEqual(extract_thread_id(events), "abc-123")

    def test_parse_loop_result_accepts_valid_contract(self) -> None:
        result = parse_loop_result(
            json.dumps(
                {
                    "done": False,
                    "status": "continue",
                    "summary": "Footer fixed, TOC still pending.",
                    "deliverable_message": "Loop 1 complete.",
                    "next_step": "Fix the TOC formatting.",
                    "definition_of_done_check": [
                        {
                            "criterion": "TOC is clean",
                            "met": False,
                            "evidence": "Still wraps badly on page 2.",
                        }
                    ],
                    "artifacts": ["/tmp/latest.pdf"],
                    "blocked": False,
                }
            )
        )

        self.assertFalse(result["done"])
        self.assertEqual(result["status"], "continue")
        self.assertEqual(result["artifacts"], ["/tmp/latest.pdf"])

    def test_parse_loop_result_rejects_missing_required_fields(self) -> None:
        with self.assertRaises(LoopResultError):
            parse_loop_result(json.dumps({"done": True}))

    def test_parse_loop_result_rejects_unknown_status(self) -> None:
        with self.assertRaises(LoopResultError):
            parse_loop_result(
                json.dumps(
                    {
                        "done": False,
                        "status": "almost_done",
                        "summary": "Work is nearly complete.",
                        "deliverable_message": "Not ready yet.",
                        "next_step": "Keep going.",
                        "definition_of_done_check": [
                            {
                                "criterion": "Everything is verified",
                                "met": False,
                                "evidence": "Verification has not run.",
                            }
                        ],
                        "artifacts": ["/tmp/output.txt"],
                        "blocked": False,
                    }
                )
            )

    def test_parse_loop_result_rejects_non_string_artifacts(self) -> None:
        with self.assertRaises(LoopResultError):
            parse_loop_result(
                json.dumps(
                    {
                        "done": False,
                        "status": "continue",
                        "summary": "One artifact is malformed.",
                        "deliverable_message": "Still running.",
                        "next_step": "Repair artifact list.",
                        "definition_of_done_check": [
                            {
                                "criterion": "Artifacts are usable",
                                "met": False,
                                "evidence": "One artifact is an object.",
                            }
                        ],
                        "artifacts": ["/tmp/output.txt", {"path": "/tmp/other.txt"}],
                        "blocked": False,
                    }
                )
            )

    def test_parse_loop_result_rejects_empty_definition_of_done_checks(self) -> None:
        with self.assertRaises(LoopResultError):
            parse_loop_result(
                json.dumps(
                    {
                        "done": False,
                        "status": "continue",
                        "summary": "Missing evidence checklist.",
                        "deliverable_message": "Still running.",
                        "next_step": "Add checklist entries.",
                        "definition_of_done_check": [],
                        "artifacts": ["/tmp/output.txt"],
                        "blocked": False,
                    }
                )
            )

    def test_should_stop_loop_requires_done_and_all_criteria_met(self) -> None:
        keep_going = should_stop_loop(
            {
                "done": True,
                "status": "done",
                "summary": "Almost there.",
                "deliverable_message": "Not ready.",
                "next_step": "Fix final footer issue.",
                "definition_of_done_check": [
                    {"criterion": "Footer fixed", "met": False, "evidence": "Still centered."}
                ],
                "artifacts": [],
                "blocked": False,
            }
        )
        stop_now = should_stop_loop(
            {
                "done": True,
                "status": "done",
                "summary": "Ready.",
                "deliverable_message": "Final draft complete.",
                "next_step": "",
                "definition_of_done_check": [
                    {"criterion": "Footer fixed", "met": True, "evidence": "All pages checked."}
                ],
                "artifacts": ["/tmp/final.pdf"],
                "blocked": False,
            }
        )

        self.assertFalse(keep_going)
        self.assertTrue(stop_now)

    def test_should_stop_loop_accepts_completed_status_alias(self) -> None:
        stop_now = should_stop_loop(
            {
                "done": True,
                "status": "completed",
                "summary": "Ready.",
                "deliverable_message": "Final output complete.",
                "next_step": "",
                "definition_of_done_check": [
                    {"criterion": "Output created", "met": True, "evidence": "Verified on disk."}
                ],
                "artifacts": ["/tmp/output.md"],
                "blocked": False,
            }
        )

        self.assertTrue(stop_now)

    def test_read_lines_file_normalizes_markdown_bullets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            dod_file = Path(tmp_dir) / "definition-of-done.md"
            dod_file.write_text(
                "\n".join(
                    [
                        "Definition of done:",
                        "",
                        "- Criterion one",
                        "* Criterion two",
                        "  - Criterion three",
                    ]
                ),
                encoding="utf-8",
            )

            items = read_lines_file(dod_file)

        self.assertEqual(
            items,
            [
                "Criterion one",
                "Criterion two",
                "Criterion three",
            ],
        )

    def test_run_codex_command_raises_timeout_error(self) -> None:
        with self.assertRaises(CodexCommandTimeoutError):
            run_codex_command(
                ["python3", "-c", "import time; time.sleep(2)"],
                "",
                Path("."),
                timeout_seconds=1,
            )

    def test_decode_subprocess_output_accepts_bytes(self) -> None:
        self.assertEqual(decode_subprocess_output(b"hello"), "hello")

    def test_remaining_iteration_time_seconds_subtracts_elapsed_time(self) -> None:
        remaining = remaining_iteration_time_seconds(10.0, 30, now=22.5)
        self.assertEqual(remaining, 17.5)

    def test_resolve_turn_timeout_seconds_prefers_smaller_budget(self) -> None:
        self.assertEqual(
            resolve_turn_timeout_seconds(
                remaining_budget_seconds=12.2,
                codex_timeout_seconds=30,
            ),
            13,
        )

    def test_resolve_turn_timeout_seconds_prefers_smaller_codex_timeout(self) -> None:
        self.assertEqual(
            resolve_turn_timeout_seconds(
                remaining_budget_seconds=12.2,
                codex_timeout_seconds=5,
            ),
            5,
        )

    def test_build_iteration_time_exhausted_result_marks_reason(self) -> None:
        self.assertEqual(
            build_iteration_time_exhausted_result(thread_id="abc-123", loop_index=4),
            {
                "thread_id": "abc-123",
                "done": False,
                "loop": 4,
                "reason": "iteration_time_exhausted",
            },
        )


class PlannerResultParsingTests(unittest.TestCase):
    def test_parse_planner_result_accepts_valid_contract(self) -> None:
        result = parse_planner_result(
            json.dumps(
                {
                    "refined_task": "Implement planner mode before execution mode begins.",
                    "context_summary": "The package already supports explicit task/context/dod inputs.",
                    "definition_of_done": [
                        "CLI accepts a raw goal input.",
                        "A planner thread inspects the workspace before execution starts.",
                        "Planner artifacts are written under the planning output directory.",
                    ],
                    "assumptions": ["The workspace is readable by Codex."],
                    "risks": ["Planner may overfit to noisy repository files."],
                }
            )
        )

        self.assertEqual(
            result["refined_task"],
            "Implement planner mode before execution mode begins.",
        )
        self.assertEqual(len(result["definition_of_done"]), 3)

    def test_parse_planner_result_rejects_missing_definition_of_done(self) -> None:
        with self.assertRaises(LoopResultError):
            parse_planner_result(
                json.dumps(
                    {
                        "refined_task": "Implement planner mode.",
                        "context_summary": "Existing loop runner is Python-based.",
                        "assumptions": [],
                        "risks": [],
                    }
                )
            )

    def test_parse_planner_result_rejects_empty_definition_of_done(self) -> None:
        with self.assertRaises(LoopResultError):
            parse_planner_result(
                json.dumps(
                    {
                        "refined_task": "Implement planner mode.",
                        "context_summary": "Existing loop runner is Python-based.",
                        "definition_of_done": [],
                        "assumptions": [],
                        "risks": [],
                    }
                )
            )

    def test_parse_planner_result_rejects_wrong_field_types(self) -> None:
        with self.assertRaises(LoopResultError):
            parse_planner_result(
                json.dumps(
                    {
                        "refined_task": "Implement planner mode.",
                        "context_summary": ["This should have been a string."],
                        "definition_of_done": ["Planner writes generated input files."],
                        "assumptions": [],
                        "risks": [],
                    }
                )
            )


class LoopRunnerExecutionTests(unittest.TestCase):
    def test_run_loop_writes_machine_readable_summary_file(self) -> None:
        valid_result = json.dumps(
            {
                "done": True,
                "status": "done",
                "summary": "The task is complete.",
                "deliverable_message": "Final deliverable ready.",
                "next_step": "",
                "definition_of_done_check": [
                    {
                        "criterion": "Deliverable exists",
                        "met": True,
                        "evidence": "Verified in the workspace.",
                    }
                ],
                "artifacts": ["/tmp/final-output.md"],
                "blocked": False,
            }
        )

        def fake_run_codex_command(
            command: list[str],
            prompt_text: str,
            cwd: Path,
            timeout_seconds: int | None,
        ) -> tuple[subprocess.CompletedProcess[str], float]:
            del prompt_text
            del cwd
            del timeout_seconds
            output_path = Path(command[command.index("-o") + 1])
            output_path.write_text(valid_result, encoding="utf-8")
            return (
                subprocess.CompletedProcess(
                    args=command,
                    returncode=0,
                    stdout=json.dumps({"type": "thread.started", "thread_id": "thread-123"}) + "\n",
                    stderr="",
                ),
                0.25,
            )

        with tempfile.TemporaryDirectory() as tmp_dir:
            output_dir = Path(tmp_dir) / "run-output"

            with patch("loop_runner.run_codex_command", side_effect=fake_run_codex_command):
                exit_code = run_loop(
                    task="Finish the task.",
                    context="No extra context.",
                    definition_of_done=["Deliverable exists"],
                    workspace=Path(tmp_dir),
                    output_dir=output_dir,
                    model="gpt-5.4",
                    max_loops=3,
                    repair_attempts=1,
                    timeout_retries=1,
                    codex_timeout_seconds=30,
                )

            self.assertEqual(exit_code, 0)
            summary_path = output_dir / "run_summary.json"
            self.assertTrue(summary_path.exists())

            summary = json.loads(summary_path.read_text(encoding="utf-8"))
            self.assertEqual(summary["thread_id"], "thread-123")
            self.assertEqual(summary["loop_count"], 1)
            self.assertEqual(summary["stop_reason"], "done")
            self.assertEqual(summary["last_result"]["status"], "done")

    def test_run_loop_start_timeout_writes_summary_and_partial_thread_id(self) -> None:
        timeout_error = CodexCommandTimeoutError(
            command=["codex", "exec"],
            timeout_seconds=30,
            stdout=json.dumps({"type": "thread.started", "thread_id": "thread-timeout-1"}) + "\n",
            stderr="",
        )

        with tempfile.TemporaryDirectory() as tmp_dir:
            output_dir = Path(tmp_dir) / "run-output"

            with patch("loop_runner.run_codex_command", side_effect=timeout_error):
                exit_code = run_loop(
                    task="Finish the task.",
                    context="No extra context.",
                    definition_of_done=["Deliverable exists"],
                    workspace=Path(tmp_dir),
                    output_dir=output_dir,
                    model="gpt-5.4",
                    max_loops=3,
                    repair_attempts=1,
                    timeout_retries=1,
                    codex_timeout_seconds=30,
                )

            self.assertEqual(exit_code, 124)
            summary = json.loads((output_dir / "run_summary.json").read_text(encoding="utf-8"))
            self.assertEqual(summary["thread_id"], "thread-timeout-1")
            self.assertEqual(summary["stop_reason"], "start_command_timeout")
            self.assertIn("timed out after", summary["last_error"])
            self.assertIsNotNone(summary["finished_at"])
            self.assertEqual(
                (output_dir / "thread_id.txt").read_text(encoding="utf-8"),
                "thread-timeout-1",
            )

    def test_run_loop_resume_timeout_updates_summary(self) -> None:
        initial_result = json.dumps(
            {
                "done": False,
                "status": "continue",
                "summary": "Loop 1 complete.",
                "deliverable_message": "Still working.",
                "next_step": "Continue to loop 2.",
                "definition_of_done_check": [
                    {
                        "criterion": "Deliverable exists",
                        "met": False,
                        "evidence": "Still pending.",
                    }
                ],
                "artifacts": [],
                "blocked": False,
            }
        )

        def fake_run_codex_command(
            command: list[str],
            prompt_text: str,
            cwd: Path,
            timeout_seconds: int | None,
        ) -> tuple[subprocess.CompletedProcess[str], float]:
            del prompt_text
            del cwd
            del timeout_seconds
            output_path = Path(command[command.index("-o") + 1])
            if "resume" in command:
                raise CodexCommandTimeoutError(
                    command=command,
                    timeout_seconds=30,
                    stdout=json.dumps({"type": "thread.started", "thread_id": "thread-123"}) + "\n",
                    stderr="",
                )
            output_path.write_text(initial_result, encoding="utf-8")
            return (
                subprocess.CompletedProcess(
                    args=command,
                    returncode=0,
                    stdout=json.dumps({"type": "thread.started", "thread_id": "thread-123"}) + "\n",
                    stderr="",
                ),
                0.25,
            )

        with tempfile.TemporaryDirectory() as tmp_dir:
            output_dir = Path(tmp_dir) / "run-output"

            with patch("loop_runner.run_codex_command", side_effect=fake_run_codex_command):
                exit_code = run_loop(
                    task="Finish the task.",
                    context="No extra context.",
                    definition_of_done=["Deliverable exists"],
                    workspace=Path(tmp_dir),
                    output_dir=output_dir,
                    model="gpt-5.4",
                    max_loops=3,
                    repair_attempts=1,
                    timeout_retries=1,
                    codex_timeout_seconds=30,
                )

            self.assertEqual(exit_code, 124)
            summary = json.loads((output_dir / "run_summary.json").read_text(encoding="utf-8"))
            self.assertEqual(summary["thread_id"], "thread-123")
            self.assertEqual(summary["loop_count"], 1)
            self.assertEqual(summary["stop_reason"], "resume_command_timeout")
            self.assertIn("timed out after", summary["last_error"])
            self.assertIsNotNone(summary["finished_at"])

    def test_run_loop_recovers_from_start_timeout_by_resuming_same_thread(self) -> None:
        valid_result = json.dumps(
            {
                "done": True,
                "status": "done",
                "summary": "Recovered after timeout.",
                "deliverable_message": "Final deliverable ready.",
                "next_step": "",
                "definition_of_done_check": [
                    {
                        "criterion": "Deliverable exists",
                        "met": True,
                        "evidence": "Verified in the workspace.",
                    }
                ],
                "artifacts": ["/tmp/final-output.md"],
                "blocked": False,
            }
        )
        call_count = 0

        def fake_run_codex_command(
            command: list[str],
            prompt_text: str,
            cwd: Path,
            timeout_seconds: int | None,
        ) -> tuple[subprocess.CompletedProcess[str], float]:
            nonlocal call_count
            del prompt_text
            del cwd
            del timeout_seconds
            call_count += 1
            output_path = Path(command[command.index("-o") + 1])
            if call_count == 1:
                raise CodexCommandTimeoutError(
                    command=command,
                    timeout_seconds=30,
                    stdout=json.dumps({"type": "thread.started", "thread_id": "thread-recover-1"}) + "\n",
                    stderr="",
                )
            output_path.write_text(valid_result, encoding="utf-8")
            return (
                subprocess.CompletedProcess(
                    args=command,
                    returncode=0,
                    stdout=json.dumps({"type": "turn.completed"}) + "\n",
                    stderr="",
                ),
                0.25,
            )

        with tempfile.TemporaryDirectory() as tmp_dir:
            output_dir = Path(tmp_dir) / "run-output"

            with patch("loop_runner.run_codex_command", side_effect=fake_run_codex_command):
                exit_code = run_loop(
                    task="Finish the task.",
                    context="No extra context.",
                    definition_of_done=["Deliverable exists"],
                    workspace=Path(tmp_dir),
                    output_dir=output_dir,
                    model="gpt-5.4",
                    max_loops=3,
                    repair_attempts=1,
                    timeout_retries=1,
                    codex_timeout_seconds=30,
                )

            self.assertEqual(exit_code, 0)
            self.assertEqual(call_count, 2)
            summary = json.loads((output_dir / "run_summary.json").read_text(encoding="utf-8"))
            self.assertEqual(summary["thread_id"], "thread-recover-1")
            self.assertEqual(summary["stop_reason"], "done")
            self.assertEqual(summary["last_result"]["summary"], "Recovered after timeout.")

    def test_prepare_prompt_driven_inputs_writes_planning_artifacts(self) -> None:
        planner_result = json.dumps(
            {
                "refined_task": "Add planner mode to the loop runner.",
                "context_summary": "The existing package already supports explicit execution inputs.",
                "definition_of_done": [
                    "CLI accepts a high-level goal.",
                    "A separate planner thread scans the workspace before execution.",
                    "Generated task, context, and dod files are written to disk.",
                ],
                "assumptions": ["Codex can inspect the current workspace."],
                "risks": ["Planner may include irrelevant files unless prompted carefully."],
            }
        )

        def fake_run_codex_command(
            command: list[str],
            prompt_text: str,
            cwd: Path,
            timeout_seconds: int | None,
        ) -> tuple[subprocess.CompletedProcess[str], float]:
            del prompt_text
            del cwd
            del timeout_seconds
            output_path = Path(command[command.index("-o") + 1])
            output_path.write_text(planner_result, encoding="utf-8")
            return (
                subprocess.CompletedProcess(
                    args=command,
                    returncode=0,
                    stdout=json.dumps({"type": "thread.started", "thread_id": "planner-thread-1"}) + "\n",
                    stderr="",
                ),
                0.25,
            )

        with tempfile.TemporaryDirectory() as tmp_dir:
            output_dir = Path(tmp_dir) / "run-output"

            with patch("loop_runner.run_codex_command", side_effect=fake_run_codex_command):
                task, context, definition_of_done = prepare_prompt_driven_inputs(
                    goal="Add planner mode to the loop runner.",
                    planner_context="This is a Python package inside docs/codex-loop-runner.",
                    workspace=Path(tmp_dir),
                    output_dir=output_dir,
                    model="gpt-5.4",
                    repair_attempts=1,
                    timeout_retries=1,
                    codex_timeout_seconds=30,
                )

            self.assertIn("Add planner mode", task)
            self.assertIn("explicit execution inputs", context)
            self.assertEqual(len(definition_of_done), 3)

            planning_dir = output_dir / "planning"
            self.assertTrue((planning_dir / "thread_id.txt").exists())
            self.assertTrue((planning_dir / "plan.json").exists())
            self.assertTrue((planning_dir / "generated-task.md").exists())
            self.assertTrue((planning_dir / "generated-context.md").exists())
            self.assertTrue((planning_dir / "generated-dod.md").exists())

    def test_prepare_prompt_driven_inputs_recovers_from_planner_timeout(self) -> None:
        planner_result = json.dumps(
            {
                "refined_task": "Add planner mode to the loop runner.",
                "context_summary": "The existing package already supports explicit execution inputs.",
                "definition_of_done": [
                    "CLI accepts a high-level goal.",
                    "A separate planner thread scans the workspace before execution.",
                    "Generated task, context, and dod files are written to disk.",
                ],
                "assumptions": ["Codex can inspect the current workspace."],
                "risks": ["Planner may include irrelevant files unless prompted carefully."],
            }
        )
        call_count = 0

        def fake_run_codex_command(
            command: list[str],
            prompt_text: str,
            cwd: Path,
            timeout_seconds: int | None,
        ) -> tuple[subprocess.CompletedProcess[str], float]:
            nonlocal call_count
            del prompt_text
            del cwd
            del timeout_seconds
            call_count += 1
            output_path = Path(command[command.index("-o") + 1])
            if call_count == 1:
                raise CodexCommandTimeoutError(
                    command=command,
                    timeout_seconds=30,
                    stdout=json.dumps({"type": "thread.started", "thread_id": "planner-recover-1"}) + "\n",
                    stderr="",
                )
            output_path.write_text(planner_result, encoding="utf-8")
            return (
                subprocess.CompletedProcess(
                    args=command,
                    returncode=0,
                    stdout=json.dumps({"type": "turn.completed"}) + "\n",
                    stderr="",
                ),
                0.25,
            )

        with tempfile.TemporaryDirectory() as tmp_dir:
            output_dir = Path(tmp_dir) / "run-output"

            with patch("loop_runner.run_codex_command", side_effect=fake_run_codex_command):
                task, context, definition_of_done = prepare_prompt_driven_inputs(
                    goal="Add planner mode to the loop runner.",
                    planner_context="This is a Python package inside docs/codex-loop-runner.",
                    workspace=Path(tmp_dir),
                    output_dir=output_dir,
                    model="gpt-5.4",
                    repair_attempts=1,
                    timeout_retries=1,
                    codex_timeout_seconds=30,
                )

            self.assertEqual(call_count, 2)
            self.assertIn("Add planner mode", task)
            self.assertIn("explicit execution inputs", context)
            self.assertEqual(len(definition_of_done), 3)
            planning_dir = output_dir / "planning"
            self.assertEqual(
                (planning_dir / "thread_id.txt").read_text(encoding="utf-8"),
                "planner-recover-1",
            )


if __name__ == "__main__":
    unittest.main()
