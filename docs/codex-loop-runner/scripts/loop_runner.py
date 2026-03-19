#!/usr/bin/env python3

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
import time
from pathlib import Path
from typing import Any

from prompt_compiler import (
    build_bootstrap_prompt,
    build_planner_prompt,
    build_resume_prompt,
    load_text,
)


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

PLANNER_REQUIRED_TOP_LEVEL_FIELDS = {
    "refined_task": str,
    "context_summary": str,
    "definition_of_done": list,
    "assumptions": list,
    "risks": list,
}

ALLOWED_STATUSES = {"continue", "done", "blocked", "completed"}
RUN_SUMMARY_FILENAME = "run_summary.json"


class LoopResultError(ValueError):
    pass


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def canonicalize_status(status: str) -> str:
    return "done" if status == "completed" else status


def write_run_summary(path: Path, summary: dict[str, Any]) -> None:
    summary["updated_at"] = utc_now_iso()
    path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")


def normalize_string_list(items: list[Any], field_name: str, *, min_items: int = 0) -> list[str]:
    normalized: list[str] = []
    for index, item in enumerate(items, start=1):
        if not isinstance(item, str):
            raise LoopResultError(f"{field_name}[{index}] must be str")
        value = item.strip()
        if not value:
            raise LoopResultError(f"{field_name}[{index}] must not be empty")
        normalized.append(value)
    if len(normalized) < min_items:
        raise LoopResultError(f"{field_name} must contain at least {min_items} item(s)")
    return normalized


class CodexCommandTimeoutError(RuntimeError):
    def __init__(
        self,
        *,
        command: list[str],
        timeout_seconds: int,
        stdout: str | None,
        stderr: str | None,
    ) -> None:
        super().__init__(f"Codex command timed out after {timeout_seconds}s: {' '.join(command)}")
        self.stdout = decode_subprocess_output(stdout)
        self.stderr = decode_subprocess_output(stderr)


def log_progress(message: str) -> None:
    print(f"[loop-runner] {message}", file=sys.stderr, flush=True)


def decode_subprocess_output(output: str | bytes | None) -> str:
    if output is None:
        return ""
    if isinstance(output, bytes):
        return output.decode("utf-8", errors="replace")
    return output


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


def try_extract_thread_id(events_text: str) -> str | None:
    try:
        return extract_thread_id(events_text)
    except LoopResultError:
        return None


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

    status = result["status"]
    if status not in ALLOWED_STATUSES:
        raise LoopResultError(
            f"Field status must be one of: {', '.join(sorted(ALLOWED_STATUSES))}"
        )
    result["status"] = canonicalize_status(status)

    if not result["definition_of_done_check"]:
        raise LoopResultError("definition_of_done_check must contain at least one item")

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

    for index, artifact in enumerate(result["artifacts"], start=1):
        if not isinstance(artifact, str):
            raise LoopResultError(f"artifacts[{index}] must be str")
    return result


def parse_planner_result(message_text: str) -> dict[str, Any]:
    try:
        result = json.loads(message_text)
    except json.JSONDecodeError as exc:
        raise LoopResultError(f"Planner result is not valid JSON: {exc}") from exc

    for field_name, expected_type in PLANNER_REQUIRED_TOP_LEVEL_FIELDS.items():
        if field_name not in result:
            raise LoopResultError(f"Planner result missing required field: {field_name}")
        if not isinstance(result[field_name], expected_type):
            raise LoopResultError(
                f"Planner field {field_name} must be {expected_type.__name__}"
            )

    for field_name in ("refined_task", "context_summary"):
        value = result[field_name].strip()
        if not value:
            raise LoopResultError(f"Planner field {field_name} must not be empty")
        result[field_name] = value

    result["definition_of_done"] = normalize_string_list(
        result["definition_of_done"],
        "definition_of_done",
        min_items=3,
    )
    result["assumptions"] = normalize_string_list(result["assumptions"], "assumptions") if result["assumptions"] else []
    result["risks"] = normalize_string_list(result["risks"], "risks") if result["risks"] else []
    return result


def should_stop_loop(result: dict[str, Any]) -> bool:
    final_status = result["status"] in {"done", "completed"}
    return (
        result["done"] is True
        and result["blocked"] is False
        and final_status
        and all(item["met"] is True for item in result["definition_of_done_check"])
    )


def run_codex_command(
    command: list[str],
    prompt_text: str,
    cwd: Path,
    timeout_seconds: int | None,
) -> tuple[subprocess.CompletedProcess[str], float]:
    started_at = time.monotonic()
    try:
        result = subprocess.run(
            command,
            input=prompt_text,
            text=True,
            capture_output=True,
            cwd=str(cwd),
            check=False,
            timeout=timeout_seconds,
        )
    except subprocess.TimeoutExpired as exc:
        raise CodexCommandTimeoutError(
            command=command,
            timeout_seconds=timeout_seconds or 0,
            stdout=exc.stdout,
            stderr=exc.stderr,
        ) from exc
    return result, time.monotonic() - started_at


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


def planner_repair_prompt(invalid_message: str, error_message: str) -> str:
    return f"""Your previous planning response was invalid for the planner protocol.

Error:
{error_message}

Previous response:
{invalid_message}

Re-emit the full planning response now as valid JSON only, following the same planner contract.
"""


def loop_timeout_recovery_prompt() -> str:
    return """Your previous turn was interrupted before the loop-runner received a valid response.

Continue from the current thread state and emit the full loop-runner response now.
Return valid JSON only, following the same loop-runner contract.
"""


def planner_timeout_recovery_prompt() -> str:
    return """Your previous planning turn was interrupted before the loop-runner received a valid response.

Continue from the current planner thread state and emit the full planner response now.
Return valid JSON only, following the same planner contract.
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


def build_generated_context(planner_result: dict[str, Any]) -> str:
    sections = [planner_result["context_summary"]]
    if planner_result["assumptions"]:
        assumptions = "\n".join(f"- {item}" for item in planner_result["assumptions"])
        sections.append(f"Assumptions:\n{assumptions}")
    if planner_result["risks"]:
        risks = "\n".join(f"- {item}" for item in planner_result["risks"])
        sections.append(f"Risks:\n{risks}")
    return "\n\n".join(sections)


def record_timeout_state(
    *,
    summary_path: Path,
    run_summary: dict[str, Any],
    stop_reason: str,
    error_message: str,
    events_text: str,
    thread_id_path: Path | None = None,
) -> None:
    thread_id = try_extract_thread_id(events_text)
    if thread_id and not run_summary.get("thread_id"):
        run_summary["thread_id"] = thread_id
        if thread_id_path is not None:
            thread_id_path.write_text(thread_id, encoding="utf-8")
    run_summary["stop_reason"] = stop_reason
    run_summary["last_error"] = error_message
    run_summary["finished_at"] = utc_now_iso()
    write_run_summary(summary_path, run_summary)


def run_codex_command_with_timeout_recovery(
    *,
    command: list[str],
    prompt_text: str,
    cwd: Path,
    timeout_seconds: int | None,
    workspace: Path,
    model: str,
    last_message_path: Path,
    recovery_prompt: str,
    timeout_retries: int,
) -> tuple[subprocess.CompletedProcess[str], float]:
    attempt = 0
    active_command = command
    active_prompt = prompt_text
    active_timeout_seconds = timeout_seconds
    collected_stdout = ""
    collected_stderr = ""
    total_elapsed = 0.0

    while True:
        try:
            result, elapsed_seconds = run_codex_command(
                active_command,
                active_prompt,
                cwd,
                active_timeout_seconds,
            )
            total_elapsed += elapsed_seconds
            if collected_stdout or collected_stderr:
                result = subprocess.CompletedProcess(
                    args=result.args,
                    returncode=result.returncode,
                    stdout=collected_stdout + result.stdout,
                    stderr=collected_stderr + result.stderr,
                )
            return result, total_elapsed
        except CodexCommandTimeoutError as exc:
            collected_stdout += exc.stdout
            collected_stderr += exc.stderr
            if attempt >= timeout_retries:
                raise CodexCommandTimeoutError(
                    command=active_command,
                    timeout_seconds=active_timeout_seconds or 0,
                    stdout=collected_stdout,
                    stderr=collected_stderr,
                ) from exc

            thread_id = try_extract_thread_id(collected_stdout)
            if not thread_id:
                raise CodexCommandTimeoutError(
                    command=active_command,
                    timeout_seconds=active_timeout_seconds or 0,
                    stdout=collected_stdout,
                    stderr=collected_stderr,
                ) from exc

            attempt += 1
            if timeout_seconds is not None:
                active_timeout_seconds = timeout_seconds * (attempt + 1)
            active_command = build_codex_base_command(
                workspace,
                model,
                last_message_path,
                resume_thread_id=thread_id,
            )
            active_prompt = recovery_prompt
            log_progress(
                f"Timeout detected. Retrying via resume on thread_id={thread_id} "
                f"({attempt}/{timeout_retries}) with timeout {active_timeout_seconds}s."
            )


def prepare_prompt_driven_inputs(
    *,
    goal: str,
    planner_context: str,
    workspace: Path,
    output_dir: Path,
    model: str,
    repair_attempts: int,
    timeout_retries: int,
    codex_timeout_seconds: int | None = None,
) -> tuple[str, str, list[str]]:
    planning_dir = output_dir / "planning"
    planning_dir.mkdir(parents=True, exist_ok=True)

    planner_prompt = build_planner_prompt(goal=goal, planner_context=planner_context)
    planner_prompt_path = planning_dir / "planner-prompt.txt"
    planner_prompt_path.write_text(planner_prompt, encoding="utf-8")

    planner_raw_path = planning_dir / "planner.raw.txt"
    planner_events_path = planning_dir / "planner.jsonl"
    planner_thread_path = planning_dir / "thread_id.txt"
    planner_plan_path = planning_dir / "plan.json"
    generated_task_path = planning_dir / "generated-task.md"
    generated_context_path = planning_dir / "generated-context.md"
    generated_dod_path = planning_dir / "generated-dod.md"

    planner_command = build_codex_base_command(workspace, model, planner_raw_path)
    planner_result, _ = run_codex_command_with_timeout_recovery(
        command=planner_command,
        prompt_text=planner_prompt,
        cwd=workspace,
        timeout_seconds=codex_timeout_seconds,
        workspace=workspace,
        model=model,
        last_message_path=planner_raw_path,
        recovery_prompt=planner_timeout_recovery_prompt(),
        timeout_retries=timeout_retries,
    )
    planner_events_path.write_text(planner_result.stdout, encoding="utf-8")
    if planner_result.returncode != 0:
        raise RuntimeError(planner_result.stderr.strip() or "Planner command failed")

    planner_thread_id = extract_thread_id(planner_result.stdout)
    planner_thread_path.write_text(planner_thread_id, encoding="utf-8")

    raw_message = planner_raw_path.read_text(encoding="utf-8")
    parsed: dict[str, Any] | None = None
    for repair_index in range(repair_attempts + 1):
        try:
            parsed = parse_planner_result(raw_message)
            break
        except LoopResultError as exc:
            if repair_index == repair_attempts:
                raise
            repair_message = planner_repair_prompt(raw_message, str(exc))
            repair_prompt_path = planning_dir / f"planner.repair-{repair_index + 1}.txt"
            repair_prompt_path.write_text(repair_message, encoding="utf-8")
            repair_raw_path = planning_dir / f"planner.repair-{repair_index + 1}.raw.txt"
            repair_events_path = planning_dir / f"planner.repair-{repair_index + 1}.jsonl"
            repair_command = build_codex_base_command(
                workspace,
                model,
                repair_raw_path,
                resume_thread_id=planner_thread_id,
            )
            repair_result, _ = run_codex_command_with_timeout_recovery(
                command=repair_command,
                prompt_text=repair_message,
                cwd=workspace,
                timeout_seconds=codex_timeout_seconds,
                workspace=workspace,
                model=model,
                last_message_path=repair_raw_path,
                recovery_prompt=planner_timeout_recovery_prompt(),
                timeout_retries=timeout_retries,
            )
            repair_events_path.write_text(repair_result.stdout, encoding="utf-8")
            if repair_result.returncode != 0:
                raise RuntimeError(repair_result.stderr.strip() or "Planner repair command failed")
            raw_message = repair_raw_path.read_text(encoding="utf-8")

    assert parsed is not None
    planner_plan_path.write_text(
        json.dumps(parsed, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    generated_context = build_generated_context(parsed)
    generated_task_path.write_text(parsed["refined_task"], encoding="utf-8")
    generated_context_path.write_text(generated_context, encoding="utf-8")
    generated_dod_path.write_text(
        "\n".join(f"- {item}" for item in parsed["definition_of_done"]),
        encoding="utf-8",
    )

    return parsed["refined_task"], generated_context, parsed["definition_of_done"]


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
    timeout_retries: int,
    codex_timeout_seconds: int | None,
) -> int:
    output_dir.mkdir(parents=True, exist_ok=True)
    prompts_dir = output_dir / "prompts"
    responses_dir = output_dir / "responses"
    events_dir = output_dir / "events"
    state_dir = output_dir / "state"
    for directory in (prompts_dir, responses_dir, events_dir, state_dir):
        directory.mkdir(parents=True, exist_ok=True)

    thread_id_path = output_dir / "thread_id.txt"
    summary_path = output_dir / RUN_SUMMARY_FILENAME
    run_summary: dict[str, Any] = {
        "started_at": utc_now_iso(),
        "updated_at": None,
        "finished_at": None,
        "workspace": str(workspace),
        "model": model,
        "max_loops": max_loops,
        "repair_attempts": repair_attempts,
        "thread_id": None,
        "loop_count": 0,
        "repair_count": 0,
        "stop_reason": None,
        "last_error": None,
        "last_result": None,
    }
    write_run_summary(summary_path, run_summary)

    bootstrap_prompt = build_bootstrap_prompt(task=task, context=context, definition_of_done=definition_of_done)
    bootstrap_prompt_path = prompts_dir / "bootstrap.txt"
    bootstrap_prompt_path.write_text(bootstrap_prompt, encoding="utf-8")
    first_last_message = responses_dir / "loop-1.raw.txt"
    first_events = events_dir / "loop-1.jsonl"

    start_command = build_codex_base_command(workspace, model, first_last_message)
    log_progress("Starting loop 1 with a fresh codex exec session.")
    try:
        start_result, elapsed_seconds = run_codex_command_with_timeout_recovery(
            command=start_command,
            prompt_text=bootstrap_prompt,
            cwd=workspace,
            timeout_seconds=codex_timeout_seconds,
            workspace=workspace,
            model=model,
            last_message_path=first_last_message,
            recovery_prompt=loop_timeout_recovery_prompt(),
            timeout_retries=timeout_retries,
        )
    except CodexCommandTimeoutError as exc:
        first_events.write_text(exc.stdout, encoding="utf-8")
        if exc.stderr:
            sys.stderr.write(exc.stderr)
        record_timeout_state(
            summary_path=summary_path,
            run_summary=run_summary,
            stop_reason="start_command_timeout",
            error_message=str(exc),
            events_text=exc.stdout,
            thread_id_path=thread_id_path,
        )
        log_progress(str(exc))
        return 124
    first_events.write_text(start_result.stdout, encoding="utf-8")
    if start_result.returncode != 0:
        run_summary["stop_reason"] = "start_command_failed"
        run_summary["last_error"] = start_result.stderr.strip() or "codex start command failed"
        run_summary["finished_at"] = utc_now_iso()
        write_run_summary(summary_path, run_summary)
        sys.stderr.write(start_result.stderr)
        return start_result.returncode or 1

    try:
        thread_id = extract_thread_id(start_result.stdout)
    except LoopResultError as exc:
        run_summary["stop_reason"] = "thread_id_missing"
        run_summary["last_error"] = str(exc)
        run_summary["finished_at"] = utc_now_iso()
        write_run_summary(summary_path, run_summary)
        raise
    thread_id_path.write_text(thread_id, encoding="utf-8")
    run_summary["thread_id"] = thread_id
    write_run_summary(summary_path, run_summary)
    log_progress(
        f"Loop 1 session started in {elapsed_seconds:.1f}s. Captured thread_id={thread_id}."
    )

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
                    run_summary["loop_count"] = loop_index
                    run_summary["stop_reason"] = "invalid_loop_result"
                    run_summary["last_error"] = error
                    run_summary["finished_at"] = utc_now_iso()
                    write_run_summary(summary_path, run_summary)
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
                log_progress(
                    f"Loop {loop_index} emitted invalid JSON. "
                    f"Requesting repair turn {repair_index + 1}/{repair_attempts}."
                )
                try:
                    repair_result, repair_elapsed_seconds = run_codex_command_with_timeout_recovery(
                        command=repair_command,
                        prompt_text=repair_message,
                        cwd=workspace,
                        timeout_seconds=codex_timeout_seconds,
                        workspace=workspace,
                        model=model,
                        last_message_path=repair_last_message,
                        recovery_prompt=loop_timeout_recovery_prompt(),
                        timeout_retries=timeout_retries,
                    )
                except CodexCommandTimeoutError as exc:
                    repair_events.write_text(exc.stdout, encoding="utf-8")
                    if exc.stderr:
                        sys.stderr.write(exc.stderr)
                    run_summary["loop_count"] = loop_index
                    run_summary["repair_count"] = int(run_summary["repair_count"]) + 1
                    record_timeout_state(
                        summary_path=summary_path,
                        run_summary=run_summary,
                        stop_reason="repair_command_timeout",
                        error_message=str(exc),
                        events_text=exc.stdout,
                        thread_id_path=thread_id_path,
                    )
                    log_progress(str(exc))
                    return 124
                repair_events.write_text(repair_result.stdout, encoding="utf-8")
                if repair_result.returncode != 0:
                    run_summary["loop_count"] = loop_index
                    run_summary["repair_count"] = int(run_summary["repair_count"]) + 1
                    run_summary["stop_reason"] = "repair_command_failed"
                    run_summary["last_error"] = (
                        repair_result.stderr.strip() or "codex repair command failed"
                    )
                    run_summary["finished_at"] = utc_now_iso()
                    write_run_summary(summary_path, run_summary)
                    sys.stderr.write(repair_result.stderr)
                    return repair_result.returncode or 1
                run_summary["repair_count"] = int(run_summary["repair_count"]) + 1
                run_summary["last_error"] = error
                write_run_summary(summary_path, run_summary)
                raw_message = repair_last_message.read_text(encoding="utf-8")
                log_progress(
                    f"Repair turn {repair_index + 1} for loop {loop_index} completed "
                    f"in {repair_elapsed_seconds:.1f}s."
                )

        assert parsed is not None
        normalized_state_path = state_dir / f"loop-{loop_index}.json"
        normalized_state_path.write_text(json.dumps(parsed, ensure_ascii=False, indent=2), encoding="utf-8")
        run_summary["loop_count"] = loop_index
        run_summary["last_error"] = None
        run_summary["last_result"] = parsed
        write_run_summary(summary_path, run_summary)
        log_progress(
            f"Loop {loop_index} parsed successfully with status={parsed['status']!r} "
            f"done={parsed['done']} blocked={parsed['blocked']}."
        )

        if should_stop_loop(parsed):
            run_summary["stop_reason"] = "done"
            run_summary["finished_at"] = utc_now_iso()
            write_run_summary(summary_path, run_summary)
            print(json.dumps({"thread_id": thread_id, "done": True, "loop": loop_index}, ensure_ascii=False))
            return 0

        if loop_index == max_loops:
            run_summary["stop_reason"] = "max_loops_reached"
            run_summary["finished_at"] = utc_now_iso()
            write_run_summary(summary_path, run_summary)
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
        log_progress(f"Continuing with loop {loop_index + 1} on thread_id={thread_id}.")
        try:
            resume_result, resume_elapsed_seconds = run_codex_command_with_timeout_recovery(
                command=resume_command,
                prompt_text=next_prompt,
                cwd=workspace,
                timeout_seconds=codex_timeout_seconds,
                workspace=workspace,
                model=model,
                last_message_path=next_last_message,
                recovery_prompt=loop_timeout_recovery_prompt(),
                timeout_retries=timeout_retries,
            )
        except CodexCommandTimeoutError as exc:
            next_events.write_text(exc.stdout, encoding="utf-8")
            if exc.stderr:
                sys.stderr.write(exc.stderr)
            run_summary["loop_count"] = loop_index
            record_timeout_state(
                summary_path=summary_path,
                run_summary=run_summary,
                stop_reason="resume_command_timeout",
                error_message=str(exc),
                events_text=exc.stdout,
                thread_id_path=thread_id_path,
            )
            log_progress(str(exc))
            return 124
        next_events.write_text(resume_result.stdout, encoding="utf-8")
        if resume_result.returncode != 0:
            run_summary["loop_count"] = loop_index
            run_summary["stop_reason"] = "resume_command_failed"
            run_summary["last_error"] = resume_result.stderr.strip() or "codex resume command failed"
            run_summary["finished_at"] = utc_now_iso()
            write_run_summary(summary_path, run_summary)
            sys.stderr.write(resume_result.stderr)
            return resume_result.returncode or 1
        log_progress(f"Loop {loop_index + 1} completed in {resume_elapsed_seconds:.1f}s.")
        loop_index += 1

    return 2


def main() -> int:
    parser = argparse.ArgumentParser(description="General-purpose Codex loop runner.")
    parser.add_argument("--task-file", help="Path to the primary task file")
    parser.add_argument("--context-file", help="Path to the context file")
    parser.add_argument(
        "--dod-file",
        help="Path to the definition-of-done file, one item per line",
    )
    parser.add_argument("--goal", help="High-level user goal or prompt to refine via planner mode")
    parser.add_argument("--goal-file", help="Path to a high-level user goal or prompt file")
    parser.add_argument(
        "--planner-context",
        help="Optional extra planning context for the planner phase",
    )
    parser.add_argument(
        "--planner-context-file",
        help="Path to optional extra planning context for the planner phase",
    )
    parser.add_argument("--workspace", required=True, help="Workspace path for Codex")
    parser.add_argument("--output-dir", required=True, help="Directory to store loop artifacts")
    parser.add_argument("--model", default="gpt-5.4", help="Codex model")
    parser.add_argument("--planner-model", help="Optional Codex model for the planner phase")
    parser.add_argument("--max-loops", type=int, default=5, help="Maximum loop count")
    parser.add_argument(
        "--repair-attempts",
        type=int,
        default=2,
        help="Number of repair turns to request if the agent emits invalid JSON",
    )
    parser.add_argument(
        "--planner-repair-attempts",
        type=int,
        default=1,
        help="Number of repair turns to request if the planner emits invalid JSON",
    )
    parser.add_argument(
        "--timeout-retries",
        type=int,
        default=2,
        help="Number of automatic resume attempts to make after a codex timeout when thread_id is available",
    )
    parser.add_argument(
        "--codex-timeout-seconds",
        type=int,
        default=None,
        help="Optional timeout for each codex exec or resume call",
    )
    args = parser.parse_args()

    has_explicit_inputs = any([args.task_file, args.context_file, args.dod_file])
    has_planner_inputs = any([args.goal, args.goal_file])

    if has_explicit_inputs and has_planner_inputs:
        parser.error(
            "Use either explicit execution inputs (--task-file/--context-file/--dod-file) "
            "or planner mode (--goal/--goal-file), not both."
        )
    if not has_explicit_inputs and not has_planner_inputs:
        parser.error(
            "Provide either explicit execution inputs or a planner goal via --goal/--goal-file."
        )

    if has_explicit_inputs:
        if not all([args.task_file, args.context_file, args.dod_file]):
            parser.error(
                "Explicit mode requires --task-file, --context-file, and --dod-file together."
            )
        task = Path(args.task_file).read_text(encoding="utf-8")
        context = Path(args.context_file).read_text(encoding="utf-8")
        definition_of_done = read_lines_file(Path(args.dod_file))
    else:
        goal = load_text(args.goal, args.goal_file).strip()
        if not goal:
            parser.error("Planner mode requires a non-empty --goal or --goal-file.")
        planner_context = load_text(args.planner_context, args.planner_context_file).strip()
        task, context, definition_of_done = prepare_prompt_driven_inputs(
            goal=goal,
            planner_context=planner_context,
            workspace=Path(args.workspace),
            output_dir=Path(args.output_dir),
            model=args.planner_model or args.model,
            repair_attempts=args.planner_repair_attempts,
            timeout_retries=args.timeout_retries,
            codex_timeout_seconds=args.codex_timeout_seconds,
        )

    return run_loop(
        task=task,
        context=context,
        definition_of_done=definition_of_done,
        workspace=Path(args.workspace),
        output_dir=Path(args.output_dir),
        model=args.model,
        max_loops=args.max_loops,
        repair_attempts=args.repair_attempts,
        timeout_retries=args.timeout_retries,
        codex_timeout_seconds=args.codex_timeout_seconds,
    )


if __name__ == "__main__":
    raise SystemExit(main())
