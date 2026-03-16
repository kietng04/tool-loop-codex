#!/usr/bin/env python3

from __future__ import annotations

import sys
from pathlib import Path


def main() -> int:
    if len(sys.argv) != 4:
        print("Usage: build_review_packet.py SOURCE_TEXT LOOP_NO OUTPUT_PACKET", file=sys.stderr)
        return 64

    source_path = Path(sys.argv[1])
    loop_no = sys.argv[2]
    output_path = Path(sys.argv[3])

    if not source_path.exists():
        print(f"Source text does not exist: {source_path}", file=sys.stderr)
        return 66

    text = source_path.read_text(encoding="utf-8")
    normalized = text.replace("\r\n", "\n")
    lines = normalized.splitlines()

    head = lines[:120]
    tail = lines[-120:] if len(lines) > 120 else []

    packet = [
        f"THESIS REVIEW PACKET",
        f"Loop: {loop_no}",
        f"Source: {source_path}",
        f"Characters: {len(normalized)}",
        f"Lines: {len(lines)}",
        "",
        "Instructions for judge:",
        "- Review only from this packet unless a specific path is missing.",
        "- Prioritize the highest-signal issues that a writer can fix in one pass.",
        "- Focus on formatting consistency, academic tone, human-like phrasing, repetition, and awkward terminology.",
        "",
        "=== HEAD EXCERPT ===",
        *head,
    ]

    if tail:
        packet.extend(["", "=== TAIL EXCERPT ===", *tail])

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(packet).rstrip() + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
