#!/usr/bin/env python3

from __future__ import annotations

import argparse
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor


FONT_NAME = "Times New Roman"
FONT_SIZE = 13
FONT_COLOR = RGBColor(0x00, 0x00, 0x00)


def clear_paragraph(paragraph) -> None:
    element = paragraph._element
    for child in list(element):
        element.remove(child)


def delete_paragraph(paragraph) -> None:
    element = paragraph._element
    parent = element.getparent()
    if parent is not None:
        parent.remove(element)


def set_run_font(run) -> None:
    run.font.name = FONT_NAME
    run.font.size = Pt(FONT_SIZE)
    run.font.color.rgb = FONT_COLOR
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.rFonts
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    for attr in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        rfonts.set(qn(attr), FONT_NAME)


def clear_container(container):
    if not container.paragraphs:
        paragraph = container.add_paragraph()
    else:
        paragraph = container.paragraphs[0]
    clear_paragraph(paragraph)
    for extra in list(container.paragraphs)[1:]:
        delete_paragraph(extra)
    return paragraph


def add_page_field(paragraph, alignment: WD_ALIGN_PARAGRAPH) -> None:
    clear_paragraph(paragraph)
    paragraph.alignment = alignment
    run = paragraph.add_run()
    set_run_font(run)
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = "PAGE"
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    run._r.append(fld_begin)
    run._r.append(instr)
    run._r.append(fld_end)


def set_pg_num_type(section, *, start: int | None, fmt: str) -> None:
    sect_pr = section._sectPr
    node = sect_pr.find(qn("w:pgNumType"))
    if node is None:
        node = OxmlElement("w:pgNumType")
        sect_pr.append(node)
    node.set(qn("w:fmt"), fmt)
    if start is None:
        if qn("w:start") in node.attrib:
            del node.attrib[qn("w:start")]
    else:
        node.set(qn("w:start"), str(start))


def apply_numbering(doc: Document) -> None:
    for index, section in enumerate(doc.sections):
        section.top_margin = Cm(3.5)
        section.bottom_margin = Cm(3.0)
        section.left_margin = Cm(3.5)
        section.right_margin = Cm(2.0)
        section.header_distance = Cm(1.5)
        section.footer_distance = Cm(1.5)

        section.header.is_linked_to_previous = False
        section.footer.is_linked_to_previous = False
        section.first_page_header.is_linked_to_previous = False
        section.first_page_footer.is_linked_to_previous = False
        section.even_page_header.is_linked_to_previous = False
        section.even_page_footer.is_linked_to_previous = False
        section.different_first_page_header_footer = False

        set_pg_num_type(section, start=1 if index == 0 else None, fmt="decimal")

        clear_container(section.header)
        clear_container(section.first_page_header)
        clear_container(section.even_page_header)

        add_page_field(clear_container(section.footer), WD_ALIGN_PARAGRAPH.RIGHT)
        add_page_field(clear_container(section.first_page_footer), WD_ALIGN_PARAGRAPH.RIGHT)
        add_page_field(clear_container(section.even_page_footer), WD_ALIGN_PARAGRAPH.RIGHT)


def main() -> int:
    parser = argparse.ArgumentParser(description="Set all thesis page numbers to decimal in the right footer.")
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    input_path = Path(args.input)
    output_path = Path(args.output)
    doc = Document(str(input_path))
    apply_numbering(doc)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(output_path))
    print(output_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
