#!/usr/bin/env python3

from __future__ import annotations

import sys
from pathlib import Path

from PyPDF2 import PdfReader, PdfWriter


MARKERS = (
    "CHƯƠNG 1",
    "Chương 1",
    "CHUONG 1",
    "MỞ ĐẦU",
    "MỞ  ĐẦU",
    "MO DAU",
)
FRONT_MATTER_MARKERS = (
    "MỤC LỤC",
    "MUC LUC",
    "DANH MỤC",
    "DANH MUC",
)


def find_body_start_page(reader: PdfReader) -> int:
    for index, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        if any(marker in text for marker in FRONT_MATTER_MARKERS):
            continue
        if any(marker in text for marker in MARKERS):
            return index
    return 1


def merge_front_matter(template_path: Path, source_path: Path, output_path: Path) -> int:
    template_reader = PdfReader(str(template_path))
    source_reader = PdfReader(str(source_path))

    template_body_start = find_body_start_page(template_reader)
    source_body_start = find_body_start_page(source_reader)

    writer = PdfWriter()

    for page in template_reader.pages[: max(template_body_start - 1, 0)]:
        writer.add_page(page)

    for page in source_reader.pages[max(source_body_start - 1, 0) :]:
        writer.add_page(page)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("wb") as handle:
        writer.write(handle)
    return 0


def main() -> int:
    if len(sys.argv) != 4:
        print("Usage: merge_front_matter.py TEMPLATE_PDF SOURCE_PDF OUTPUT_PDF", file=sys.stderr)
        return 64

    template_path = Path(sys.argv[1])
    source_path = Path(sys.argv[2])
    output_path = Path(sys.argv[3])

    if not template_path.exists():
        print(f"Template PDF does not exist: {template_path}", file=sys.stderr)
        return 66
    if not source_path.exists():
        print(f"Source PDF does not exist: {source_path}", file=sys.stderr)
        return 66

    return merge_front_matter(template_path, source_path, output_path)


if __name__ == "__main__":
    raise SystemExit(main())
