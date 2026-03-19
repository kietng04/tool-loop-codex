#!/usr/bin/env python3

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path
from typing import Any

from loop_runner import (
    CodexCommandTimeoutError,
    LoopResultError,
    build_codex_base_command,
    extract_thread_id,
    log_progress,
    parse_loop_result,
    read_lines_file,
    repair_prompt,
    run_codex_command,
    should_stop_loop,
)
from prompt_compiler import build_bootstrap_prompt, build_resume_prompt


def remaining_iteration_time_seconds(
    started_at: float,
    iteration_time_seconds: int,
    *,
    now: float | None = None,
) -> float:
    current_time = time.monotonic() if now is None else now
    return iteration_time_seconds - (current_time - started_at)


def resolve_turn_timeout_seconds(
    *,
    remaining_budget_seconds: float | None,
    codex_timeout_seconds: int | None,
) -> int | None:
    candidates: list[int] = []
    if remaining_budget_seconds is not None:
        candidates.append(max(1, math.ceil(remaining_budget_seconds)))
    if codex_timeout_seconds is not None:
        candidates.append(codex_timeout_seconds)
    if not candidates:
        return None
    return min(candidates)


def build_iteration_time_exhausted_result(
    *,
    thread_id: str | None,
    loop_index: int,
) -> dict[str, Any]:
    return {
        "thread_id": thread_id,
        "done": False,
        "loop": loop_index,
        "reason": "iteration_time_exhausted",
    }


def run_iteration_time_loop(
    *,
    task: str,
    context: str,
    definition_of_done: list[str],
    workspace: Path,
    output_dir: Path,
    model: str,
    max_loops: int,
    repair_attempts: int,
    codex_timeout_seconds: int | None,
    iteration_time_seconds: int,
) -> int:
    output_dir.mkdir(parents=True, exist_ok=True)
    prompts_dir = output_dir / "prompts"
    responses_dir = output_dir / "responses"
    events_dir = output_dir / "events"
    state_dir = output_dir / "state"
    for directory in (prompts_dir, responses_dir, events_dir, state_dir):
        directory.mkdir(parents=True, exist_ok=True)

    started_at = time.monotonic()
    thread_id: str | None = None

    def write_timeout_events(path: Path, exc: CodexCommandTimeoutError) -> None:
        path.write_text(exc.stdout, encoding="utf-8")
        if exc.stderr:
            sys.stderr.write(exc.stderr)

    def should_stop_for_time(loop_index: int) -> bool:
        remaining_seconds = remaining_iteration_time_seconds(
            started_at,
            iteration_time_seconds,
        )
        if remaining_seconds > 0:
            return False
        log_progress(
            f"Iteration time budget exhausted before starting the next turn at loop {loop_index}."
        )
        print(
            json.dumps(
                build_iteration_time_exhausted_result(
                    thread_id=thread_id,
                    loop_index=loop_index,
                ),
                ensure_ascii=False,
            )
        )
        return True

    bootstrap_prompt = build_bootstrap_prompt(
        task=task,
        context=context,
        definition_of_done=definition_of_done,
    )
    bootstrap_prompt_path = prompts_dir / "bootstrap.txt"
    bootstrap_prompt_path.write_text(bootstrap_prompt, encoding="utf-8")
    first_last_message = responses_dir / "loop-1.raw.txt"
    first_events = events_dir / "loop-1.jsonl"

    initial_remaining = remaining_iteration_time_seconds(started_at, iteration_time_seconds)
    if initial_remaining <= 0:
        print(
            json.dumps(
                build_iteration_time_exhausted_result(thread_id=None, loop_index=1),
                ensure_ascii=False,
            )
        )
        return 124

    initial_turn_timeout = resolve_turn_timeout_seconds(
        remaining_budget_seconds=initial_remaining,
        codex_timeout_seconds=codex_timeout_seconds,
    )
    start_command = build_codex_base_command(workspace, model, first_last_message)
    log_progress(
        f"Starting loop 1 with iteration time budget {iteration_time_seconds}s "
        f"and turn timeout {initial_turn_timeout}s."
    )
    try:
        start_result, elapsed_seconds = run_codex_command(
            start_command,
            bootstrap_prompt,
            workspace,
            initial_turn_timeout,
        )
    except CodexCommandTimeoutError as exc:
        write_timeout_events(first_events, exc)
        if initial_turn_timeout is not None and initial_turn_timeout == max(1, math.ceil(initial_remaining)):
            log_progress("Iteration time budget exhausted during loop 1.")
            print(
                json.dumps(
                    build_iteration_time_exhausted_result(thread_id=None, loop_index=1),
                    ensure_ascii=False,
                )
            )
            return 124
        log_progress(str(exc))
        return 124
    first_events.write_text(start_result.stdout, encoding="utf-8")
    if start_result.returncode != 0:
        sys.stderr.write(start_result.stderr)
        return start_result.returncode or 1

    thread_id = extract_thread_id(start_result.stdout)
    (output_dir / "thread_id.txt").write_text(thread_id, encoding="utf-8")
    log_progress(
        f"Loop 1 session started in {elapsed_seconds:.1f}s. Captured thread_id={thread_id}."
    )

    loop_index = 1
    while loop_index <= max_loops:
        raw_message_path = responses_dir / f"loop-{loop_index}.raw.txt"
        raw_message = raw_message_path.read_text(encoding="utf-8")

        parsed: dict[str, Any] | None = None
        for repair_index in range(repair_attempts + 1):
            try:
                parsed = parse_loop_result(raw_message)
                break
            except LoopResultError as exc:
                if repair_index == repair_attempts:
                    raise
                if should_stop_for_time(loop_index):
                    return 124
                repair_message = repair_prompt(raw_message, str(exc))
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
                remaining_seconds = remaining_iteration_time_seconds(started_at, iteration_time_seconds)
                turn_timeout = resolve_turn_timeout_seconds(
                    remaining_budget_seconds=remaining_seconds,
                    codex_timeout_seconds=codex_timeout_seconds,
                )
                log_progress(
                    f"Loop {loop_index} emitted invalid JSON. "
                    f"Requesting repair turn {repair_index + 1}/{repair_attempts} with timeout {turn_timeout}s."
                )
                try:
                    repair_result, repair_elapsed_seconds = run_codex_command(
                        repair_command,
                        repair_message,
                        workspace,
                        turn_timeout,
                    )
                except CodexCommandTimeoutError as timeout_exc:
                    write_timeout_events(repair_events, timeout_exc)
                    if turn_timeout is not None and turn_timeout == max(1, math.ceil(remaining_seconds)):
                        log_progress(
                            f"Iteration time budget exhausted during repair turn for loop {loop_index}."
                        )
                        print(
                            json.dumps(
                                build_iteration_time_exhausted_result(
                                    thread_id=thread_id,
                                    loop_index=loop_index,
                                ),
                                ensure_ascii=False,
                            )
                        )
                        return 124
                    log_progress(str(timeout_exc))
                    return 124
                repair_events.write_text(repair_result.stdout, encoding="utf-8")
                if repair_result.returncode != 0:
                    sys.stderr.write(repair_result.stderr)
                    return repair_result.returncode or 1
                raw_message = repair_last_message.read_text(encoding="utf-8")
                log_progress(
                    f"Repair turn {repair_index + 1} for loop {loop_index} completed "
                    f"in {repair_elapsed_seconds:.1f}s."
                )

        assert parsed is not None
        normalized_state_path = state_dir / f"loop-{loop_index}.json"
        normalized_state_path.write_text(
            json.dumps(parsed, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        log_progress(
            f"Loop {loop_index} parsed successfully with status={parsed['status']!r} "
            f"done={parsed['done']} blocked={parsed['blocked']}."
        )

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

        if should_stop_for_time(loop_index + 1):
            return 124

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
        remaining_seconds = remaining_iteration_time_seconds(started_at, iteration_time_seconds)
        turn_timeout = resolve_turn_timeout_seconds(
            remaining_budget_seconds=remaining_seconds,
            codex_timeout_seconds=codex_timeout_seconds,
        )
        log_progress(
            f"Continuing with loop {loop_index + 1} on thread_id={thread_id} "
            f"with remaining budget {remaining_seconds:.1f}s and timeout {turn_timeout}s."
        )
        try:
            resume_result, resume_elapsed_seconds = run_codex_command(
                resume_command,
                next_prompt,
                workspace,
                turn_timeout,
            )
        except CodexCommandTimeoutError as exc:
            write_timeout_events(next_events, exc)
            if turn_timeout is not None and turn_timeout == max(1, math.ceil(remaining_seconds)):
                log_progress(f"Iteration time budget exhausted during loop {loop_index + 1}.")
                print(
                    json.dumps(
                        build_iteration_time_exhausted_result(
                            thread_id=thread_id,
                            loop_index=loop_index + 1,
                        ),
                        ensure_ascii=False,
                    )
                )
                return 124
            log_progress(str(exc))
            return 124
        next_events.write_text(resume_result.stdout, encoding="utf-8")
        if resume_result.returncode != 0:
            sys.stderr.write(resume_result.stderr)
            return resume_result.returncode or 1
        log_progress(f"Loop {loop_index + 1} completed in {resume_elapsed_seconds:.1f}s.")
        loop_index += 1

    return 2


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Codex loop runner with a total iteration time budget."
    )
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
    parser.add_argument(
        "--codex-timeout-seconds",
        type=int,
        default=None,
        help="Optional hard timeout for each codex exec or resume call",
    )
    parser.add_argument(
        "--iteration-time-seconds",
        type=int,
        required=True,
        help="Maximum total runtime budget for the full loop session",
    )
    args = parser.parse_args()

    if args.iteration_time_seconds <= 0:
        raise SystemExit("--iteration-time-seconds must be greater than zero")

    return run_iteration_time_loop(
        task=Path(args.task_file).read_text(encoding="utf-8"),
        context=Path(args.context_file).read_text(encoding="utf-8"),
        definition_of_done=read_lines_file(Path(args.dod_file)),
        workspace=Path(args.workspace),
        output_dir=Path(args.output_dir),
        model=args.model,
        max_loops=args.max_loops,
        repair_attempts=args.repair_attempts,
        codex_timeout_seconds=args.codex_timeout_seconds,
        iteration_time_seconds=args.iteration_time_seconds,
    )


if __name__ == "__main__":
    raise SystemExit(main())
