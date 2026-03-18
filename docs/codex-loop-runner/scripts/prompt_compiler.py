#!/usr/bin/env python3

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any


JSON_CONTRACT = """{
  "done": false,
  "status": "continue",
  "summary": "Short factual state update.",
  "deliverable_message": "What should be shown to the user or stored as the loop output.",
  "next_step": "What you should do in the next loop if not done.",
  "definition_of_done_check": [
    {
      "criterion": "One definition-of-done item",
      "met": false,
      "evidence": "Concrete evidence from files, commands, or screenshots."
    }
  ],
  "artifacts": [
    "/absolute/path/to/relevant/file"
  ],
  "blocked": false
}"""

PLANNER_JSON_CONTRACT = """{
  "refined_task": "A concrete execution-ready task statement.",
  "context_summary": "A grounded summary of the current workspace and relevant constraints.",
  "definition_of_done": [
    "A measurable completion check grounded in the codebase."
  ],
  "assumptions": [
    "Important assumption the execution agent should know."
  ],
  "risks": [
    "A real implementation risk or ambiguity to watch."
  ]
}"""


def render_definition_of_done(definition_of_done: list[str]) -> str:
    return "\n".join(f"- {item}" for item in definition_of_done)


def build_bootstrap_prompt(task: str, context: str, definition_of_done: list[str]) -> str:
    return f"""You are starting a fresh loop-runner session.

Primary task:
{task}

Context:
{context}

Definition of done:
{render_definition_of_done(definition_of_done)}

Rules:
- Treat this as a long-running task that may require multiple resumed turns.
- You must decide honestly whether the task is done.
- Do not say done just because progress was made.
- If any definition-of-done item is not fully satisfied, set done=false.
- Emit at least one `definition_of_done_check` item, and make sure every definition-of-done line is covered explicitly.
- If the task is complete, prefer `status` = `done`.
- Use `status` = `blocked` only for a real blocker that prevents further progress in the current workspace.
- Put absolute paths in `artifacts` whenever you can point to a concrete file or directory.
- Your final message for this turn must be a valid JSON object only.
- Do not wrap the JSON in markdown fences.

Return a valid JSON object only, following this contract:
{JSON_CONTRACT}
"""


def build_planner_prompt(goal: str, planner_context: str) -> str:
    return f"""You are in a workspace discovery and planning phase.

High-level goal:
{goal}

Additional planning context:
{planner_context or "(none provided)"}

Rules:
- You must inspect the workspace before finalizing your answer.
- Read the relevant files, directories, configs, and tests needed to understand the task.
- Ground your plan in what actually exists in the repository.
- Produce a refined execution-ready task statement.
- Produce a detailed definition of done with measurable checks. Prefer 6-12 checklist items for non-trivial tasks.
- Include assumptions only when they are necessary.
- Include real risks that could affect execution quality or correctness.
- Your final message for this turn must be a valid JSON object only.
- Do not wrap the JSON in markdown fences.

Return a valid JSON object only, following this contract:
{PLANNER_JSON_CONTRACT}
"""


def build_resume_prompt(task: str, definition_of_done: list[str], previous_state: dict[str, Any]) -> str:
    previous_state_json = json.dumps(previous_state, ensure_ascii=False, indent=2)
    return f"""Continue the existing loop-runner session.

Original task:
{task}

Definition of done:
{render_definition_of_done(definition_of_done)}

Previous machine state:
{previous_state_json}

Rules:
- Continue from the same task and same definition of done.
- Re-evaluate honestly whether the task is now complete.
- If the previous response was incomplete or optimistic, correct it.
- Emit at least one `definition_of_done_check` item, and keep the checklist aligned with the full definition of done.
- If the task is complete, prefer `status` = `done`.
- Use `status` = `blocked` only if a real blocker now prevents forward progress.
- Put absolute paths in `artifacts` whenever you can point to a concrete file or directory.
- Return valid JSON only.
- Do not wrap the JSON in markdown fences.

Return valid JSON only, using the same contract as before.
"""


def normalize_definition_of_done_lines(lines: list[str]) -> list[str]:
    normalized: list[str] = []
    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            continue

        while True:
            updated = re.sub(r"^[*+-]\s+", "", line)
            if updated == line:
                break
            line = updated.strip()

        lowered = line.lower()
        if lowered in {"definition of done:", "definition of done"}:
            continue
        if lowered.startswith("the task is done only if") and lowered.endswith(":"):
            continue

        normalized.append(line)
    return normalized


def load_text(text: str | None, file_path: str | None) -> str:
    if text:
        return text
    if file_path:
        return Path(file_path).read_text(encoding="utf-8")
    return ""


def load_definition_of_done(items: list[str], file_path: str | None) -> list[str]:
    loaded_items = normalize_definition_of_done_lines(items)
    if file_path:
        loaded_items.extend(
            normalize_definition_of_done_lines(
                Path(file_path).read_text(encoding="utf-8").splitlines()
            )
        )
    return loaded_items


def main() -> int:
    parser = argparse.ArgumentParser(description="Compile prompts for the Codex loop-runner.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    bootstrap = subparsers.add_parser("bootstrap")
    bootstrap.add_argument("--task", help="Task text")
    bootstrap.add_argument("--task-file", help="Path to task file")
    bootstrap.add_argument("--context", help="Context text")
    bootstrap.add_argument("--context-file", help="Path to context file")
    bootstrap.add_argument("--dod", action="append", default=[], help="Definition of done item")
    bootstrap.add_argument("--dod-file", help="Path to definition-of-done file")
    bootstrap.add_argument("--output-file", help="Optional output file")

    resume = subparsers.add_parser("resume")
    resume.add_argument("--task", help="Task text")
    resume.add_argument("--task-file", help="Path to task file")
    resume.add_argument("--dod", action="append", default=[], help="Definition of done item")
    resume.add_argument("--dod-file", help="Path to definition-of-done file")
    resume.add_argument("--state-file", required=True, help="Path to previous JSON state")
    resume.add_argument("--output-file", help="Optional output file")

    args = parser.parse_args()

    if args.command == "bootstrap":
        prompt = build_bootstrap_prompt(
            task=load_text(args.task, args.task_file),
            context=load_text(args.context, args.context_file),
            definition_of_done=load_definition_of_done(args.dod, args.dod_file),
        )
    else:
        prompt = build_resume_prompt(
            task=load_text(args.task, args.task_file),
            definition_of_done=load_definition_of_done(args.dod, args.dod_file),
            previous_state=json.loads(Path(args.state_file).read_text(encoding="utf-8")),
        )

    if args.output_file:
        Path(args.output_file).write_text(prompt, encoding="utf-8")
    else:
        print(prompt)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
