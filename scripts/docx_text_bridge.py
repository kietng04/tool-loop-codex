#!/usr/bin/env python3

from __future__ import annotations

import sys
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor


DEFAULT_FONT_NAME = "Times New Roman"
DEFAULT_FONT_SIZE = 13
DEFAULT_COLOR = "000000"


def set_run_font(run) -> None:
    run.font.name = DEFAULT_FONT_NAME
    run.font.size = Pt(DEFAULT_FONT_SIZE)
    run.font.color.rgb = RGBColor.from_string(DEFAULT_COLOR)


def append_page_number_field(paragraph) -> None:
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = "PAGE"
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")

    run = paragraph.add_run()
    set_run_font(run)
    run._r.append(begin)
    run._r.append(instr)
    run._r.append(end)


def clear_paragraph(paragraph) -> None:
    element = paragraph._element
    for child in list(element):
        element.remove(child)


def extract_text(input_path: Path, output_path: Path) -> int:
    document = Document(str(input_path))
    lines = []
    for paragraph in document.paragraphs:
        text = paragraph.text.rstrip()
        if text:
            lines.append(text)
        else:
            lines.append("")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    return 0


def normalize_docx(input_path: Path) -> int:
    document = Document(str(input_path))

    normal_style = document.styles["Normal"]
    normal_font = normal_style.font
    normal_font.name = DEFAULT_FONT_NAME
    normal_font.size = Pt(DEFAULT_FONT_SIZE)
    normal_font.color.rgb = RGBColor.from_string(DEFAULT_COLOR)

    for section in document.sections:
        section.top_margin = Pt(72)
        section.bottom_margin = Pt(72)
        section.left_margin = Pt(108)
        section.right_margin = Pt(72)

        footer = section.footer
        footer_paragraph = footer.paragraphs[0] if footer.paragraphs else footer.add_paragraph()
        clear_paragraph(footer_paragraph)
        footer_paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        append_page_number_field(footer_paragraph)
        for run in footer_paragraph.runs:
            set_run_font(run)

    for paragraph in document.paragraphs:
        if paragraph.style and paragraph.style.name in {"Heading 1", "Title"}:
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        elif paragraph.text.strip().lower().startswith("chương "):
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        for run in paragraph.runs:
            set_run_font(run)

    for style_name in ("Heading 1", "Heading 2", "Heading 3", "Title"):
        if style_name in document.styles:
            style_font = document.styles[style_name].font
            style_font.name = DEFAULT_FONT_NAME
            style_font.color.rgb = RGBColor.from_string(DEFAULT_COLOR)
            if style_name == "Heading 1":
                style_font.size = Pt(16)
            elif style_name == "Heading 2":
                style_font.size = Pt(14)
            else:
                style_font.size = Pt(DEFAULT_FONT_SIZE)

    document.save(str(input_path))
    return 0


def main() -> int:
    if len(sys.argv) < 3:
        print("Usage: docx_text_bridge.py extract INPUT_DOCX OUTPUT_TEXT | normalize INPUT_DOCX", file=sys.stderr)
        return 64

    mode = sys.argv[1]
    input_path = Path(sys.argv[2])
    if not input_path.exists():
        print(f"Input file does not exist: {input_path}", file=sys.stderr)
        return 66

    if mode == "extract":
        if len(sys.argv) != 4:
            print("Usage: docx_text_bridge.py extract INPUT_DOCX OUTPUT_TEXT", file=sys.stderr)
            return 64
        return extract_text(input_path, Path(sys.argv[3]))

    if mode == "normalize":
        if len(sys.argv) != 3:
            print("Usage: docx_text_bridge.py normalize INPUT_DOCX", file=sys.stderr)
            return 64
        return normalize_docx(input_path)

    print(f"Unsupported mode: {mode}", file=sys.stderr)
    return 64


if __name__ == "__main__":
    raise SystemExit(main())
