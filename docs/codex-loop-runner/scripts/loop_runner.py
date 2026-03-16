#!/usr/bin/env python3

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import re
from pathlib import Path
from typing import Any

from prompt_compiler import build_bootstrap_prompt, build_resume_prompt


REQUIRED_TOP_LEVEL_FIELDS = {
    "done": bool,
    "status": str,
    "summary": str,
    "deliverable_message": str,
    "next_step": str,
    "definition_of_done_check": list,
    "artifacts": list,
    "blocked": bool,
}


class LoopResultError(ValueError):
    pass


def extract_thread_id(events_text: str) -> str:
    for line in events_text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event.get("type") == "thread.started" and isinstance(event.get("thread_id"), str):
            return event["thread_id"]
    raise LoopResultError("Could not find thread.started event with thread_id.")


def parse_loop_result(message_text: str) -> dict[str, Any]:
    try:
        result = json.loads(message_text)
    except json.JSONDecodeError as exc:
        raise LoopResultError(f"Loop result is not valid JSON: {exc}") from exc

    for field_name, expected_type in REQUIRED_TOP_LEVEL_FIELDS.items():
        if field_name not in result:
            raise LoopResultError(f"Missing required field: {field_name}")
        if not isinstance(result[field_name], expected_type):
            raise LoopResultError(f"Field {field_name} must be {expected_type.__name__}")

    for index, item in enumerate(result["definition_of_done_check"], start=1):
        if not isinstance(item, dict):
            raise LoopResultError(f"definition_of_done_check[{index}] must be an object")
        for nested_field, nested_type in {
            "criterion": str,
            "met": bool,
            "evidence": str,
        }.items():
            if nested_field not in item:
                raise LoopResultError(
                    f"definition_of_done_check[{index}] missing field {nested_field}"
                )
            if not isinstance(item[nested_field], nested_type):
                raise LoopResultError(
                    f"definition_of_done_check[{index}].{nested_field} must be {nested_type.__name__}"
                )
    return result


def should_stop_loop(result: dict[str, Any]) -> bool:
    final_status = result["status"] in {"done", "completed"}
    return (
        result["done"] is True
        and result["blocked"] is False
        and final_status
        and all(item["met"] is True for item in result["definition_of_done_check"])
    )


def run_codex_command(command: list[str], prompt_text: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        input=prompt_text,
        text=True,
        capture_output=True,
        cwd=str(cwd),
        check=False,
    )


def build_codex_base_command(
    workspace: Path,
    model: str,
    last_message_path: Path,
    *,
    resume_thread_id: str | None = None,
) -> list[str]:
    if resume_thread_id:
        return [
            "codex",
            "exec",
            "resume",
            resume_thread_id,
            "--skip-git-repo-check",
            "--dangerously-bypass-approvals-and-sandbox",
            "-m",
            model,
            "--json",
            "-o",
            str(last_message_path),
            "-",
        ]
    return [
        "codex",
        "exec",
        "--skip-git-repo-check",
        "--dangerously-bypass-approvals-and-sandbox",
        "-m",
        model,
        "-C",
        str(workspace),
        "--json",
        "-o",
        str(last_message_path),
        "-",
    ]


def repair_prompt(invalid_message: str, error_message: str) -> str:
    return f"""Your previous response was invalid for the loop-runner protocol.

Error:
{error_message}

Previous response:
{invalid_message}

Re-emit the full response now as valid JSON only, following the same contract.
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


def read_lines_file(path: Path) -> list[str]:
    return normalize_definition_of_done_lines(path.read_text(encoding="utf-8").splitlines())


def run_loop(
    *,
    task: str,
    context: str,
    definition_of_done: list[str],
    workspace: Path,
    output_dir: Path,
    model: str,
    max_loops: int,
    repair_attempts: int,
) -> int:
    output_dir.mkdir(parents=True, exist_ok=True)
    prompts_dir = output_dir / "prompts"
    responses_dir = output_dir / "responses"
    events_dir = output_dir / "events"
    state_dir = output_dir / "state"
    for directory in (prompts_dir, responses_dir, events_dir, state_dir):
        directory.mkdir(parents=True, exist_ok=True)

    thread_id_path = output_dir / "thread_id.txt"

    bootstrap_prompt = build_bootstrap_prompt(task=task, context=context, definition_of_done=definition_of_done)
    bootstrap_prompt_path = prompts_dir / "bootstrap.txt"
    bootstrap_prompt_path.write_text(bootstrap_prompt, encoding="utf-8")
    first_last_message = responses_dir / "loop-1.raw.txt"
    first_events = events_dir / "loop-1.jsonl"

    start_command = build_codex_base_command(workspace, model, first_last_message)
    start_result = run_codex_command(start_command, bootstrap_prompt, workspace)
    first_events.write_text(start_result.stdout, encoding="utf-8")
    if start_result.returncode != 0:
        sys.stderr.write(start_result.stderr)
        return start_result.returncode or 1

    thread_id = extract_thread_id(start_result.stdout)
    thread_id_path.write_text(thread_id, encoding="utf-8")

    loop_index = 1
    while loop_index <= max_loops:
        raw_message_path = responses_dir / f"loop-{loop_index}.raw.txt"
        raw_message = raw_message_path.read_text(encoding="utf-8")

        error: str | None = None
        parsed: dict[str, Any] | None = None
        for repair_index in range(repair_attempts + 1):
            try:
                parsed = parse_loop_result(raw_message)
                break
            except LoopResultError as exc:
                error = str(exc)
                if repair_index == repair_attempts:
                    raise
                repair_message = repair_prompt(raw_message, error)
                repair_prompt_path = prompts_dir / f"loop-{loop_index}.repair-{repair_index + 1}.txt"
                repair_prompt_path.write_text(repair_message, encoding="utf-8")
                repair_last_message = responses_dir / f"loop-{loop_index}.repair-{repair_index + 1}.raw.txt"
                repair_events = events_dir / f"loop-{loop_index}.repair-{repair_index + 1}.jsonl"
                repair_command = build_codex_base_command(
                    workspace,
                    model,
                    repair_last_message,
                    resume_thread_id=thread_id,
                )
                repair_result = run_codex_command(repair_command, repair_message, workspace)
                repair_events.write_text(repair_result.stdout, encoding="utf-8")
                if repair_result.returncode != 0:
                    sys.stderr.write(repair_result.stderr)
                    return repair_result.returncode or 1
                raw_message = repair_last_message.read_text(encoding="utf-8")

        assert parsed is not None
        normalized_state_path = state_dir / f"loop-{loop_index}.json"
        normalized_state_path.write_text(json.dumps(parsed, ensure_ascii=False, indent=2), encoding="utf-8")

        if should_stop_loop(parsed):
            print(json.dumps({"thread_id": thread_id, "done": True, "loop": loop_index}, ensure_ascii=False))
            return 0

        if loop_index == max_loops:
            print(
                json.dumps(
                    {"thread_id": thread_id, "done": False, "loop": loop_index, "reason": "max_loops_reached"},
                    ensure_ascii=False,
                )
            )
            return 2

        next_prompt = build_resume_prompt(
            task=task,
            definition_of_done=definition_of_done,
            previous_state=parsed,
        )
        next_prompt_path = prompts_dir / f"loop-{loop_index + 1}.txt"
        next_prompt_path.write_text(next_prompt, encoding="utf-8")
        next_last_message = responses_dir / f"loop-{loop_index + 1}.raw.txt"
        next_events = events_dir / f"loop-{loop_index + 1}.jsonl"
        resume_command = build_codex_base_command(
            workspace,
            model,
            next_last_message,
            resume_thread_id=thread_id,
        )
        resume_result = run_codex_command(resume_command, next_prompt, workspace)
        next_events.write_text(resume_result.stdout, encoding="utf-8")
        if resume_result.returncode != 0:
            sys.stderr.write(resume_result.stderr)
            return resume_result.returncode or 1
        loop_index += 1

    return 2


def main() -> int:
    parser = argparse.ArgumentParser(description="General-purpose Codex loop runner.")
    parser.add_argument("--task-file", required=True, help="Path to the primary task file")
    parser.add_argument("--context-file", required=True, help="Path to the context file")
    parser.add_argument(
        "--dod-file",
        required=True,
        help="Path to the definition-of-done file, one item per line",
    )
    parser.add_argument("--workspace", required=True, help="Workspace path for Codex")
    parser.add_argument("--output-dir", required=True, help="Directory to store loop artifacts")
    parser.add_argument("--model", default="gpt-5.4", help="Codex model")
    parser.add_argument("--max-loops", type=int, default=5, help="Maximum loop count")
    parser.add_argument(
        "--repair-attempts",
        type=int,
        default=2,
        help="Number of repair turns to request if the agent emits invalid JSON",
    )
    args = parser.parse_args()

    return run_loop(
        task=Path(args.task_file).read_text(encoding="utf-8"),
        context=Path(args.context_file).read_text(encoding="utf-8"),
        definition_of_done=read_lines_file(Path(args.dod_file)),
        workspace=Path(args.workspace),
        output_dir=Path(args.output_dir),
        model=args.model,
        max_loops=args.max_loops,
        repair_attempts=args.repair_attempts,
    )


if __name__ == "__main__":
    raise SystemExit(main())
