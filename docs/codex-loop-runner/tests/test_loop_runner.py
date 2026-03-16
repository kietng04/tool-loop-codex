import json
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path("/Users/kietnguyen/Documents/New project/docs/codex-loop-runner")
sys.path.insert(0, str(ROOT / "scripts"))

from loop_runner import (  # type: ignore
    LoopResultError,
    extract_thread_id,
    parse_loop_result,
    read_lines_file,
    should_stop_loop,
)
from prompt_compiler import (  # type: ignore
    build_bootstrap_prompt,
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


if __name__ == "__main__":
    unittest.main()
