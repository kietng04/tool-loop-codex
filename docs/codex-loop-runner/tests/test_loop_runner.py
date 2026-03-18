import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path("/Users/kietnguyen/Documents/New project/docs/codex-loop-runner")
sys.path.insert(0, str(ROOT / "scripts"))

from loop_runner import (  # type: ignore
    LoopResultError,
    extract_thread_id,
    parse_planner_result,
    parse_loop_result,
    prepare_prompt_driven_inputs,
    read_lines_file,
    run_loop,
    should_stop_loop,
)
from prompt_compiler import (  # type: ignore
    build_bootstrap_prompt,
    build_planner_prompt,
    build_resume_prompt,
    load_definition_of_done,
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
        ) -> subprocess.CompletedProcess[str]:
            del prompt_text
            del cwd
            output_path = Path(command[command.index("-o") + 1])
            output_path.write_text(valid_result, encoding="utf-8")
            return subprocess.CompletedProcess(
                args=command,
                returncode=0,
                stdout=json.dumps({"type": "thread.started", "thread_id": "thread-123"}) + "\n",
                stderr="",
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
                )

            self.assertEqual(exit_code, 0)
            summary_path = output_dir / "run_summary.json"
            self.assertTrue(summary_path.exists())

            summary = json.loads(summary_path.read_text(encoding="utf-8"))
            self.assertEqual(summary["thread_id"], "thread-123")
            self.assertEqual(summary["loop_count"], 1)
            self.assertEqual(summary["stop_reason"], "done")
            self.assertEqual(summary["last_result"]["status"], "done")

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
        ) -> subprocess.CompletedProcess[str]:
            del prompt_text
            del cwd
            output_path = Path(command[command.index("-o") + 1])
            output_path.write_text(planner_result, encoding="utf-8")
            return subprocess.CompletedProcess(
                args=command,
                returncode=0,
                stdout=json.dumps({"type": "thread.started", "thread_id": "planner-thread-1"}) + "\n",
                stderr="",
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


if __name__ == "__main__":
    unittest.main()
