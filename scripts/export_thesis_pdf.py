#!/usr/bin/env python3

from __future__ import annotations

import sys
import subprocess
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer


def register_font() -> str:
    candidates = [
        ("/System/Library/Fonts/Supplemental/Times New Roman.ttf", "TimesNewRoman"),
        ("/Library/Fonts/Times New Roman.ttf", "TimesNewRoman"),
        ("/System/Library/Fonts/Supplemental/Arial Unicode.ttf", "ArialUnicode"),
        ("/System/Library/Fonts/Supplemental/Times New Roman Bold.ttf", "TimesNewRoman"),
    ]
    for path, name in candidates:
        if Path(path).exists():
            pdfmetrics.registerFont(TTFont(name, path))
            return name
    return "Helvetica"


def build_story(text: str, font_name: str):
    styles = getSampleStyleSheet()
    base = styles["Normal"]
    base.fontName = font_name
    base.fontSize = 11
    base.leading = 16
    story = []

    for page_index, page in enumerate(text.replace("\r\n", "\n").split("\f")):
        lines = [line.rstrip() for line in page.splitlines()]
        paragraph_lines = []
        for line in lines:
            if not line.strip():
                if paragraph_lines:
                    story.append(Paragraph("<br/>".join(paragraph_lines), base))
                    story.append(Spacer(1, 0.18 * cm))
                    paragraph_lines = []
            else:
                paragraph_lines.append(line.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))
        if paragraph_lines:
            story.append(Paragraph("<br/>".join(paragraph_lines), base))
        if page_index != len(text.replace("\r\n", "\n").split("\f")) - 1:
            story.append(PageBreak())

    return story


def export_docx_with_pages(input_path: Path, output_path: Path) -> int:
    script = r'''
on run argv
  set inputPath to POSIX file (item 1 of argv)
  set outputPath to POSIX file (item 2 of argv)
  tell application "Pages"
    activate
    set docRef to open inputPath
    export docRef to outputPath as PDF
    close docRef saving no
  end tell
end run
'''
    output_path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["osascript", "-", str(input_path), str(output_path)],
        input=script,
        text=True,
        check=True,
    )
    return 0


def main() -> int:
    if len(sys.argv) != 3:
      print("Usage: export_thesis_pdf.py INPUT_TEXT OUTPUT_PDF", file=sys.stderr)
      return 64

    input_path = Path(sys.argv[1])
    output_path = Path(sys.argv[2])

    if not input_path.exists():
        print(f"Input file does not exist: {input_path}", file=sys.stderr)
        return 66

    if input_path.suffix.lower() == ".docx":
        export_docx_with_pages(input_path, output_path)
        print(output_path)
        return 0

    text = input_path.read_text(encoding="utf-8")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    font_name = register_font()
    doc = SimpleDocTemplate(
        str(output_path),
        pagesize=A4,
        leftMargin=2.5 * cm,
        rightMargin=2.0 * cm,
        topMargin=2.2 * cm,
        bottomMargin=2.2 * cm,
        title=input_path.stem,
    )
    doc.build(build_story(text, font_name))
    print(output_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
