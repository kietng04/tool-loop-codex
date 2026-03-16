#!/usr/bin/env python3

from __future__ import annotations

import argparse
import copy
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Iterable

from PyPDF2 import PdfReader
from docx import Document
from docx.document import Document as DocumentObject
from docx.enum.section import WD_SECTION
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from docx.table import Table, _Cell
from docx.text.paragraph import Paragraph


BODY_FONT_NAME = "Times New Roman"
BODY_FONT_SIZE = 13
BODY_COLOR = RGBColor(0x00, 0x00, 0x00)

FRONT_MATTER_PAGE_LABELS = {
    "LỜI CAM ĐOAN": "ii",
    "LỜI CẢM ƠN": "iii",
    "DANH MỤC TỪ VIẾT TẮT": "iv",
    "DANH MỤC BẢNG": "v",
}

ABBREVIATIONS = [
    ("API", "Application Programming Interface - giao diện lập trình ứng dụng"),
    ("JWT", "JSON Web Token - mã thông báo web JSON"),
    ("RBAC", "Role-Based Access Control - kiểm soát truy cập theo vai trò"),
    ("REST", "Representational State Transfer - phong cách kiến trúc giao tiếp trên web"),
    ("STOMP", "Simple Text Oriented Messaging Protocol - giao thức nhắn tin định hướng văn bản"),
    ("SGU", "Trường Đại học Sài Gòn"),
]

TABLE_CAPTIONS = [
    "Bảng 2.1. Đối chiếu một số nghiên cứu liên quan với đề tài",
    "Bảng 3.1. Mối liên hệ giữa giao diện, cổng API và dịch vụ chính",
    "Bảng 5.1. Mức độ hoàn thiện của các thành phần chính",
]


def normalize_text(text: str) -> str:
    collapsed = re.sub(r"\s+", " ", text or "").strip()
    return collapsed.casefold()


def clear_paragraph(paragraph: Paragraph) -> None:
    element = paragraph._element
    for child in list(element):
        element.remove(child)


def delete_paragraph(paragraph: Paragraph) -> None:
    element = paragraph._element
    parent = element.getparent()
    if parent is not None:
        parent.remove(element)
    paragraph._p = paragraph._element = None


def insert_paragraph_before_block(block, text: str = "", style_name: str | None = None) -> Paragraph:
    new_p = OxmlElement("w:p")
    block._element.addprevious(new_p)
    paragraph = Paragraph(new_p, block._parent)
    if style_name:
        paragraph.style = style_name
    if text:
        paragraph.add_run(text)
    return paragraph


def set_run_font(run, *, bold: bool | None = None, italic: bool | None = None, size: int = BODY_FONT_SIZE) -> None:
    run.font.name = BODY_FONT_NAME
    run.font.size = Pt(size)
    run.font.color.rgb = BODY_COLOR
    if bold is not None:
        run.bold = bold
    if italic is not None:
        run.italic = italic
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.rFonts
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    for attr in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        rfonts.set(qn(attr), BODY_FONT_NAME)


def set_paragraph_text(
    paragraph: Paragraph,
    text: str,
    *,
    alignment: WD_ALIGN_PARAGRAPH | None = None,
    style_name: str | None = None,
    size: int = BODY_FONT_SIZE,
    bold: bool = False,
    italic: bool = False,
) -> None:
    if style_name:
        paragraph.style = style_name
    clear_paragraph(paragraph)
    if alignment is not None:
        paragraph.alignment = alignment
    run = paragraph.add_run(text)
    set_run_font(run, bold=bold, italic=italic, size=size)


def add_page_number_field(paragraph: Paragraph, alignment: WD_ALIGN_PARAGRAPH) -> None:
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


def set_page_number_format(section, fmt: str, start: int) -> None:
    sect_pr = section._sectPr
    node = sect_pr.find(qn("w:pgNumType"))
    if node is None:
        node = OxmlElement("w:pgNumType")
        sect_pr.append(node)
    node.set(qn("w:start"), str(start))
    node.set(qn("w:fmt"), fmt)


def clear_header_footer(container) -> Paragraph:
    if not container.paragraphs:
        paragraph = container.add_paragraph()
    else:
        paragraph = container.paragraphs[0]
    clear_paragraph(paragraph)
    for extra in list(container.paragraphs)[1:]:
        delete_paragraph(extra)
    return paragraph


def ensure_styles(document: DocumentObject) -> None:
    normal = document.styles["Normal"]
    normal.font.name = BODY_FONT_NAME
    normal.font.size = Pt(BODY_FONT_SIZE)
    normal.font.color.rgb = BODY_COLOR
    normal._element.rPr.rFonts.set(qn("w:ascii"), BODY_FONT_NAME)
    normal._element.rPr.rFonts.set(qn("w:hAnsi"), BODY_FONT_NAME)

    for style_name, size, bold, alignment in [
        ("Heading 1", 16, True, WD_ALIGN_PARAGRAPH.CENTER),
        ("Heading 2", 14, True, WD_ALIGN_PARAGRAPH.LEFT),
        ("Heading 3", 13, True, WD_ALIGN_PARAGRAPH.LEFT),
        ("Title", 16, True, WD_ALIGN_PARAGRAPH.CENTER),
    ]:
        if style_name not in document.styles:
            continue
        style = document.styles[style_name]
        style.font.name = BODY_FONT_NAME
        style.font.size = Pt(size)
        style.font.bold = bold
        style.font.color.rgb = BODY_COLOR
        style._element.rPr.rFonts.set(qn("w:ascii"), BODY_FONT_NAME)
        style._element.rPr.rFonts.set(qn("w:hAnsi"), BODY_FONT_NAME)
        style.paragraph_format.alignment = alignment
        style.paragraph_format.space_before = Pt(12)
        style.paragraph_format.space_after = Pt(6)

    if "Table Caption" not in [style.name for style in document.styles]:
        style = document.styles.add_style("Table Caption", WD_STYLE_TYPE.PARAGRAPH)
        style.font.name = BODY_FONT_NAME
        style.font.size = Pt(BODY_FONT_SIZE)
        style.font.bold = True
        style.font.italic = True
        style.font.color.rgb = BODY_COLOR
        style.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
        style.paragraph_format.space_before = Pt(6)
        style.paragraph_format.space_after = Pt(6)


def iter_block_items(parent) -> Iterable[Paragraph | Table]:
    if isinstance(parent, DocumentObject):
        parent_elm = parent.element.body
    elif isinstance(parent, _Cell):
        parent_elm = parent._tc
    else:
        raise TypeError(f"Unsupported parent type: {type(parent)!r}")

    for child in parent_elm.iterchildren():
        if child.tag == qn("w:p"):
            yield Paragraph(child, parent)
        elif child.tag == qn("w:tbl"):
            yield Table(child, parent)


def find_paragraphs(document: DocumentObject, text: str) -> list[Paragraph]:
    expected = normalize_text(text)
    return [paragraph for paragraph in document.paragraphs if normalize_text(paragraph.text) == expected]


def find_cover_end(document: DocumentObject, body_break_index: int) -> int:
    for index in range(body_break_index - 1, -1, -1):
        paragraph = document.paragraphs[index]
        text = normalize_text(paragraph.text)
        if "tháng" in text and "năm" in text:
            return index
    raise RuntimeError("Could not locate the end of the cover page.")


def find_body_break_index(document: DocumentObject) -> int:
    for index, paragraph in enumerate(document.paragraphs):
        if "sectPr" in paragraph._p.xml and index + 1 < len(document.paragraphs):
            next_text = normalize_text(document.paragraphs[index + 1].text)
            if next_text.startswith("chương 1"):
                return index
    raise RuntimeError("Could not find the section break before Chapter 1.")


def configure_sections(document: DocumentObject) -> None:
    if len(document.sections) < 2:
        document.add_section(WD_SECTION.NEW_PAGE)

    for section in document.sections:
        section.page_width = Cm(21)
        section.page_height = Cm(29.7)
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

    front_section = document.sections[0]
    front_section.different_first_page_header_footer = True
    set_page_number_format(front_section, "lowerRoman", 1)
    clear_header_footer(front_section.first_page_header)
    clear_header_footer(front_section.first_page_footer)
    add_page_number_field(clear_header_footer(front_section.header), WD_ALIGN_PARAGRAPH.CENTER)
    clear_header_footer(front_section.footer)
    add_page_number_field(clear_header_footer(front_section.even_page_header), WD_ALIGN_PARAGRAPH.CENTER)
    clear_header_footer(front_section.even_page_footer)

    body_section = document.sections[1]
    body_section.different_first_page_header_footer = False
    set_page_number_format(body_section, "decimal", 1)
    add_page_number_field(clear_header_footer(body_section.header), WD_ALIGN_PARAGRAPH.CENTER)
    clear_header_footer(body_section.footer)
    add_page_number_field(clear_header_footer(body_section.even_page_header), WD_ALIGN_PARAGRAPH.CENTER)
    clear_header_footer(body_section.even_page_footer)


def build_toc_line(paragraph: Paragraph, title: str, page_label: str, level: int) -> None:
    clear_paragraph(paragraph)
    paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.space_after = Pt(0)
    paragraph.paragraph_format.line_spacing = 1.0
    paragraph.paragraph_format.first_line_indent = None
    paragraph.paragraph_format.left_indent = Cm(0.7) if level == 1 else Cm(0)
    paragraph.paragraph_format.tab_stops.clear_all()
    paragraph.paragraph_format.tab_stops.add_tab_stop(Cm(15.5), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
    run = paragraph.add_run(f"{title}\t{page_label}")
    set_run_font(run)


def build_abbreviation_line(paragraph: Paragraph, abbr: str, meaning: str) -> None:
    clear_paragraph(paragraph)
    paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.space_after = Pt(0)
    paragraph.paragraph_format.line_spacing = 1.15
    paragraph.paragraph_format.tab_stops.clear_all()
    paragraph.paragraph_format.tab_stops.add_tab_stop(Cm(3.2), WD_TAB_ALIGNMENT.LEFT, WD_TAB_LEADER.SPACES)
    run = paragraph.add_run(f"{abbr}\t{meaning}")
    set_run_font(run)


def add_front_heading(block, text: str) -> Paragraph:
    paragraph = insert_paragraph_before_block(block, text)
    paragraph.paragraph_format.page_break_before = True
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.space_after = Pt(12)
    paragraph.paragraph_format.line_spacing = 1.15
    paragraph.paragraph_format.first_line_indent = None
    paragraph.paragraph_format.left_indent = Cm(0)
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for run in paragraph.runs:
        set_run_font(run, bold=True, size=16)
    return paragraph


def add_front_body(block, text: str) -> Paragraph:
    paragraph = insert_paragraph_before_block(block, text)
    paragraph.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.space_after = Pt(6)
    paragraph.paragraph_format.line_spacing = 1.5
    paragraph.paragraph_format.first_line_indent = Cm(1.0)
    for run in paragraph.runs:
        set_run_font(run)
    return paragraph


def rebuild_front_matter(
    document: DocumentObject,
    toc_entries: list[dict[str, object]],
    toc_page_labels: dict[str, str],
    table_page_labels: dict[str, str],
) -> None:
    body_break_index = find_body_break_index(document)
    cover_end_index = find_cover_end(document, body_break_index)
    break_paragraph = document.paragraphs[body_break_index]

    for paragraph in list(document.paragraphs[cover_end_index + 1 : body_break_index]):
        delete_paragraph(paragraph)

    add_front_heading(break_paragraph, "LỜI CAM ĐOAN")
    add_front_body(
        break_paragraph,
        "Nhóm tác giả cam đoan rằng nội dung khóa luận này là kết quả nghiên cứu, phân tích, thiết kế và tổng hợp do chính nhóm thực hiện trên cơ sở phạm vi đề tài đã được giao. Các tài liệu, số liệu và quan điểm tham khảo từ nguồn bên ngoài đều được trích dẫn trong phần tài liệu tham khảo theo quy định.",
    )
    add_front_body(
        break_paragraph,
        "Nhóm tác giả chịu trách nhiệm về tính trung thực của nội dung trình bày, đồng thời cam kết không sao chép trái phép kết quả của bất kỳ công trình nào khác. Nếu có sai sót hoặc vi phạm về học thuật, nhóm tác giả hoàn toàn chịu trách nhiệm trước Khoa Công nghệ Thông tin và Trường Đại học Sài Gòn.",
    )

    add_front_heading(break_paragraph, "LỜI CẢM ƠN")
    add_front_body(
        break_paragraph,
        "Nhóm tác giả xin trân trọng cảm ơn Quý Thầy Cô Khoa Công nghệ Thông tin, Trường Đại học Sài Gòn đã trang bị nền tảng kiến thức và tạo điều kiện thuận lợi trong suốt quá trình học tập và thực hiện khóa luận. Nhóm tác giả cũng xin gửi lời cảm ơn chân thành đến giảng viên hướng dẫn vì đã dành thời gian góp ý, định hướng và hỗ trợ nhóm trong quá trình hoàn thiện đề tài.",
    )
    add_front_body(
        break_paragraph,
        "Bên cạnh đó, nhóm tác giả xin cảm ơn gia đình, bạn bè và các anh chị đã luôn động viên, hỗ trợ và chia sẻ kinh nghiệm trong suốt thời gian thực hiện khóa luận. Những góp ý và sự đồng hành đó là nguồn động lực quan trọng giúp nhóm tác giả hoàn thiện bản thảo này.",
    )

    add_front_heading(break_paragraph, "DANH MỤC TỪ VIẾT TẮT")
    for abbr, meaning in ABBREVIATIONS:
        build_abbreviation_line(insert_paragraph_before_block(break_paragraph), abbr, meaning)

    add_front_heading(break_paragraph, "DANH MỤC BẢNG")
    for caption in TABLE_CAPTIONS:
        build_toc_line(
            insert_paragraph_before_block(break_paragraph),
            caption,
            table_page_labels.get(caption, "xx"),
            0,
        )

    toc_heading = add_front_heading(break_paragraph, "MỤC LỤC")
    toc_heading.paragraph_format.page_break_before = True
    for entry in toc_entries:
        build_toc_line(
            insert_paragraph_before_block(break_paragraph),
            str(entry["title"]),
            toc_page_labels.get(str(entry["title"]), str(entry["placeholder_page"])),
            int(entry["level"]),
        )


def apply_paragraph_formatting(document: DocumentObject) -> None:
    front_headings = set(FRONT_MATTER_PAGE_LABELS) | {"MỤC LỤC"}
    table_caption_set = set(TABLE_CAPTIONS)
    for paragraph in document.paragraphs:
        text = paragraph.text.strip()
        style_name = paragraph.style.name if paragraph.style else ""
        if not text:
            for run in paragraph.runs:
                set_run_font(run)
            continue

        for run in paragraph.runs:
            set_run_font(run, size=16 if style_name == "Heading 1" else 14 if style_name == "Heading 2" else BODY_FONT_SIZE)

        if text in front_headings:
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
            paragraph.paragraph_format.first_line_indent = None
            paragraph.paragraph_format.left_indent = Cm(0)
            paragraph.paragraph_format.space_before = Pt(0)
            paragraph.paragraph_format.space_after = Pt(12)
            paragraph.paragraph_format.line_spacing = 1.15
            for run in paragraph.runs:
                set_run_font(run, bold=True, size=16)
            continue

        if text in table_caption_set:
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
            paragraph.paragraph_format.first_line_indent = None
            paragraph.paragraph_format.left_indent = Cm(0)
            paragraph.paragraph_format.space_before = Pt(6)
            paragraph.paragraph_format.space_after = Pt(6)
            paragraph.paragraph_format.line_spacing = 1.15
            for run in paragraph.runs:
                set_run_font(run, bold=True, italic=True)
            continue

        if style_name == "Heading 1":
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
            paragraph.paragraph_format.first_line_indent = None
            paragraph.paragraph_format.left_indent = Cm(0)
            paragraph.paragraph_format.line_spacing = 1.15
            paragraph.paragraph_format.space_before = Pt(12)
            paragraph.paragraph_format.space_after = Pt(6)
            for run in paragraph.runs:
                set_run_font(run, bold=True, size=16)
            continue

        if style_name in {"Heading 2", "Heading 3"}:
            paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
            paragraph.paragraph_format.first_line_indent = None
            paragraph.paragraph_format.left_indent = Cm(0)
            paragraph.paragraph_format.line_spacing = 1.15
            paragraph.paragraph_format.space_before = Pt(12)
            paragraph.paragraph_format.space_after = Pt(6)
            for run in paragraph.runs:
                set_run_font(run, bold=True, size=14 if style_name == "Heading 2" else 13)
            continue

        if text.startswith("CHƯƠNG "):
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER

        if "\t" in text and (text.startswith("CHƯƠNG") or re.match(r"^\d", text) or text.startswith("LỜI") or text.startswith("DANH MỤC")):
            paragraph.paragraph_format.first_line_indent = None
            paragraph.paragraph_format.left_indent = Cm(0)
            paragraph.paragraph_format.space_before = Pt(0)
            paragraph.paragraph_format.space_after = Pt(0)
            paragraph.paragraph_format.line_spacing = 1.0
            continue

        if re.match(r"^\[\d+\]", text):
            paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
            paragraph.paragraph_format.first_line_indent = Cm(-1.0)
            paragraph.paragraph_format.left_indent = Cm(1.0)
            paragraph.paragraph_format.space_before = Pt(0)
            paragraph.paragraph_format.space_after = Pt(6)
            paragraph.paragraph_format.line_spacing = 1.15
            continue

        if text.startswith("PHỤ LỤC") or text == "TÀI LIỆU THAM KHẢO":
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
            paragraph.paragraph_format.first_line_indent = None
            paragraph.paragraph_format.left_indent = Cm(0)
            paragraph.paragraph_format.space_before = Pt(12)
            paragraph.paragraph_format.space_after = Pt(6)
            paragraph.paragraph_format.line_spacing = 1.15
            for run in paragraph.runs:
                set_run_font(run, bold=True, size=16 if text == "TÀI LIỆU THAM KHẢO" else 14)
            continue

        if re.match(r"^\d+\.", text):
            paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
            paragraph.paragraph_format.first_line_indent = Cm(-0.7)
            paragraph.paragraph_format.left_indent = Cm(1.0)
            paragraph.paragraph_format.space_before = Pt(0)
            paragraph.paragraph_format.space_after = Pt(6)
            paragraph.paragraph_format.line_spacing = 1.5
            continue

        paragraph.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        paragraph.paragraph_format.first_line_indent = Cm(1.0)
        paragraph.paragraph_format.left_indent = Cm(0)
        paragraph.paragraph_format.space_before = Pt(0)
        paragraph.paragraph_format.space_after = Pt(6)
        paragraph.paragraph_format.line_spacing = 1.5

    for table in document.tables:
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        for row in table.rows:
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
                    paragraph.paragraph_format.first_line_indent = None
                    paragraph.paragraph_format.left_indent = Cm(0)
                    paragraph.paragraph_format.space_before = Pt(0)
                    paragraph.paragraph_format.space_after = Pt(0)
                    paragraph.paragraph_format.line_spacing = 1.15
                    for run in paragraph.runs:
                        set_run_font(run)


def update_chapter_six_title(document: DocumentObject) -> None:
    replacements = {
        "CHƯƠNG 6. KẾT LUẬN VÀ HƯỚNG PHÁT TRIỂN": "CHƯƠNG 6. KẾT LUẬN VÀ KIẾN NGHỊ",
        "CHƯƠNG 6. KẾT LUẬN VÀ HƯỚNG PHÁT TRIỂN\t44": "CHƯƠNG 6. KẾT LUẬN VÀ KIẾN NGHỊ\t44",
    }
    for paragraph in document.paragraphs:
        normalized = paragraph.text.strip()
        if normalized in replacements:
            set_paragraph_text(
                paragraph,
                replacements[normalized],
                alignment=paragraph.alignment,
                style_name=paragraph.style.name if paragraph.style else None,
                size=16 if paragraph.style and paragraph.style.name == "Heading 1" else BODY_FONT_SIZE,
                bold=bool(paragraph.style and paragraph.style.name == "Heading 1"),
            )


def find_first_paragraph(document: DocumentObject, predicate) -> Paragraph | None:
    for paragraph in document.paragraphs:
        if predicate(paragraph):
            return paragraph
    return None


def find_first_paragraph_after_index(document: DocumentObject, start_index: int, predicate) -> Paragraph | None:
    for paragraph in document.paragraphs[start_index:]:
        if predicate(paragraph):
            return paragraph
    return None


def paragraph_index(document: DocumentObject, target: Paragraph) -> int:
    return next(index for index, paragraph in enumerate(document.paragraphs) if paragraph._element is target._element)


def remove_blank_paragraphs_before(paragraph: Paragraph) -> None:
    previous = paragraph._element.getprevious()
    while previous is not None and previous.tag == qn("w:p"):
        candidate = Paragraph(previous, paragraph._parent)
        if candidate.text.strip():
            break
        to_remove = previous
        previous = previous.getprevious()
        to_remove.getparent().remove(to_remove)


def move_paragraphs_before(document: DocumentObject, start_index: int, end_index: int, target_index: int) -> None:
    target_element = document.paragraphs[target_index]._element
    elements = [document.paragraphs[index]._element for index in range(start_index, end_index)]
    for element in elements:
        element.getparent().remove(element)
    for element in elements:
        target_element.addprevious(element)


def normalize_back_matter_structure(document: DocumentObject) -> None:
    chapter_heading = find_first_paragraph(
        document,
        lambda paragraph: normalize_text(paragraph.text) == normalize_text("CHƯƠNG 6. KẾT LUẬN VÀ KIẾN NGHỊ"),
    )
    if chapter_heading is not None:
        chapter_heading.style = document.styles["Heading 1"]
        remove_blank_paragraphs_before(chapter_heading)
        chapter_heading.paragraph_format.page_break_before = True

    search_start_index = 0
    if chapter_heading is not None:
        search_start_index = paragraph_index(document, chapter_heading)
    else:
        try:
            search_start_index = find_body_break_index(document) + 1
        except RuntimeError:
            search_start_index = 0

    references_heading = find_first_paragraph_after_index(
        document,
        search_start_index,
        lambda paragraph: normalize_text(paragraph.text) == normalize_text("TÀI LIỆU THAM KHẢO"),
    )
    appendix_heading = find_first_paragraph_after_index(
        document,
        search_start_index,
        lambda paragraph: paragraph.text.strip().startswith("PHỤ LỤC"),
    )

    if references_heading is not None and appendix_heading is not None:
        appendix_index = paragraph_index(document, appendix_heading)
        references_index = paragraph_index(document, references_heading)
        if appendix_index < references_index:
            move_paragraphs_before(document, references_index, len(document.paragraphs), appendix_index)
            references_heading = find_first_paragraph_after_index(
                document,
                search_start_index,
                lambda paragraph: normalize_text(paragraph.text) == normalize_text("TÀI LIỆU THAM KHẢO"),
            )
            appendix_heading = find_first_paragraph_after_index(
                document,
                search_start_index,
                lambda paragraph: paragraph.text.strip().startswith("PHỤ LỤC"),
            )

    for heading in (references_heading, appendix_heading):
        if heading is None:
            continue
        remove_blank_paragraphs_before(heading)
        heading.paragraph_format.page_break_before = True

    if appendix_heading is not None:
        appendix_index = paragraph_index(document, appendix_heading)
        for paragraph in document.paragraphs[appendix_index + 1 :]:
            text = paragraph.text.strip()
            if re.match(r"^[A-Z]\.\d+\.", text):
                paragraph.style = document.styles["Heading 2"]
                paragraph.paragraph_format.page_break_before = False

    if appendix_heading is not None:
        appendix_index = paragraph_index(document, appendix_heading)
        for paragraph in document.paragraphs[appendix_index + 1 :]:
            text = paragraph.text.strip()
            if re.match(r"^[A-Z]\.\d+\.", text):
                paragraph.style = document.styles["Heading 2"]
                paragraph.paragraph_format.page_break_before = False


def format_cover_page(document: DocumentObject) -> None:
    body_break_index = find_body_break_index(document)
    cover_end_index = find_cover_end(document, body_break_index)
    for paragraph in document.paragraphs[: cover_end_index + 1]:
        if not paragraph.text.strip():
            continue
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        paragraph.paragraph_format.first_line_indent = None
        paragraph.paragraph_format.left_indent = Cm(0)
        paragraph.paragraph_format.space_before = Pt(0)
        paragraph.paragraph_format.space_after = Pt(6)
        paragraph.paragraph_format.line_spacing = 1.5
        for run in paragraph.runs:
            set_run_font(run, size=BODY_FONT_SIZE, bold=run.bold, italic=run.italic)


def insert_table_captions(document: DocumentObject) -> None:
    tables = [block for block in iter_block_items(document) if isinstance(block, Table)]
    for table, caption in zip(tables, TABLE_CAPTIONS):
        previous = table._tbl.getprevious()
        if previous is not None and previous.tag == qn("w:p"):
            previous_paragraph = Paragraph(previous, table._parent)
            if previous_paragraph.text.strip().startswith("Bảng "):
                set_paragraph_text(previous_paragraph, caption, style_name="Table Caption", alignment=WD_ALIGN_PARAGRAPH.CENTER, bold=True, italic=True)
                continue
        paragraph = insert_paragraph_before_block(table, caption, "Table Caption")
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        paragraph.paragraph_format.space_before = Pt(6)
        paragraph.paragraph_format.space_after = Pt(6)
        for run in paragraph.runs:
            set_run_font(run, bold=True, italic=True)


def bibliography_range(document: DocumentObject) -> tuple[int, int]:
    start = None
    end = len(document.paragraphs)
    for index, paragraph in enumerate(document.paragraphs):
        normalized = normalize_text(paragraph.text)
        if start is None and normalized == normalize_text("TÀI LIỆU THAM KHẢO"):
            start = index
            continue
        if start is not None and paragraph.text.strip().startswith("PHỤ LỤC"):
            end = index
            break
    if start is None:
        raise RuntimeError("Could not find the bibliography heading.")
    return start, end


def reference_sort_key(reference_text: str) -> str:
    text = re.sub(r"^\[\d+\]\s*", "", reference_text).strip()
    lead = text.split(",", 1)[0].strip()
    return normalize_text(lead.split()[-1] if lead else text)


def replace_citations_in_text(text: str, mapping: dict[int, int]) -> str:
    def replace(match: re.Match[str]) -> str:
        content = match.group(1)
        parts = re.split(r"(\D+)", content)
        rebuilt = []
        for part in parts:
            if part.isdigit():
                rebuilt.append(str(mapping.get(int(part), int(part))))
            else:
                rebuilt.append(part)
        return "[" + "".join(rebuilt) + "]"

    return re.sub(r"\[([0-9,\-\s]+)\]", replace, text)


def update_all_citations(document: DocumentObject, mapping: dict[int, int], bibliography_start: int) -> None:
    for index, paragraph in enumerate(document.paragraphs):
        if index >= bibliography_start:
            break
        updated = replace_citations_in_text(paragraph.text, mapping)
        if updated != paragraph.text:
            set_paragraph_text(
                paragraph,
                updated,
                alignment=paragraph.alignment,
                style_name=paragraph.style.name if paragraph.style else None,
                size=16 if paragraph.style and paragraph.style.name == "Heading 1" else 14 if paragraph.style and paragraph.style.name == "Heading 2" else BODY_FONT_SIZE,
                bold=bool(paragraph.style and paragraph.style.name.startswith("Heading")),
            )

    for table in document.tables:
        for row in table.rows:
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    updated = replace_citations_in_text(paragraph.text, mapping)
                    if updated != paragraph.text:
                        set_paragraph_text(paragraph, updated, alignment=paragraph.alignment, style_name=paragraph.style.name if paragraph.style else None)


def reorder_bibliography(document: DocumentObject) -> None:
    bibliography_start, bibliography_end = bibliography_range(document)
    paragraphs = [paragraph for paragraph in document.paragraphs[bibliography_start + 1 : bibliography_end] if paragraph.text.strip()]
    references = [paragraph.text.strip() for paragraph in paragraphs]
    indexed = []
    for text in references:
        match = re.match(r"^\[(\d+)\]\s*(.+)$", text)
        if not match:
            continue
        indexed.append((int(match.group(1)), match.group(2)))

    sorted_refs = sorted(indexed, key=lambda item: reference_sort_key(item[1]))
    mapping = {old: new for new, (old, _) in enumerate(sorted_refs, start=1)}
    update_all_citations(document, mapping, bibliography_start)

    while len(paragraphs) < len(sorted_refs):
        paragraphs.append(insert_paragraph_before_block(document.paragraphs[bibliography_start + 1], ""))
    for paragraph, (_, body) in zip(paragraphs, sorted_refs):
        set_paragraph_text(paragraph, f"[{mapping[next(old for old, ref in indexed if ref == body)]}] {body}")

    if len(paragraphs) > len(sorted_refs):
        for extra in paragraphs[len(sorted_refs) :]:
            delete_paragraph(extra)


def toc_entries(document: DocumentObject) -> list[dict[str, object]]:
    entries: list[dict[str, object]] = [
        {"title": title, "level": 0, "placeholder_page": page}
        for title, page in FRONT_MATTER_PAGE_LABELS.items()
    ]
    body_break_index = find_body_break_index(document)
    for paragraph in document.paragraphs[body_break_index + 1 :]:
        text = paragraph.text.strip()
        style_name = paragraph.style.name if paragraph.style else ""
        if style_name == "Heading 1" and text.startswith("CHƯƠNG "):
            entries.append({"title": text, "level": 0, "placeholder_page": "00"})
        elif style_name == "Heading 2" and re.match(r"^\d+\.\d+\.", text):
            entries.append({"title": text, "level": 1, "placeholder_page": "00"})
        elif text.startswith("PHỤ LỤC"):
            entries.append({"title": text, "level": 0, "placeholder_page": "00"})
        elif text == "TÀI LIỆU THAM KHẢO":
            entries.append({"title": text, "level": 0, "placeholder_page": "00"})
    return entries


def export_pdf(docx_path: Path, pdf_path: Path) -> None:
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
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["osascript", "-", str(docx_path), str(pdf_path)],
        input=script,
        text=True,
        check=True,
    )


def pdf_text_pages(pdf_path: Path) -> list[str]:
    reader = PdfReader(str(pdf_path))
    return [normalize_text(page.extract_text() or "") for page in reader.pages]


def find_body_start_pdf_page(pages: list[str]) -> int:
    chapter_one = normalize_text("CHƯƠNG 1. MỞ ĐẦU")
    first_subheading = normalize_text("1.1. Bối cảnh nghiên cứu")
    toc_heading = normalize_text("MỤC LỤC")
    for index, page_text in enumerate(pages, start=1):
        if toc_heading in page_text:
            continue
        if chapter_one in page_text and first_subheading in page_text:
            return index
    raise RuntimeError("Could not locate the first body page in the exported PDF.")


def find_page_for_text(pages: list[str], text: str, *, start_page: int = 1) -> int:
    needle = normalize_text(text)
    for index, page_text in enumerate(pages[start_page - 1 :], start=start_page):
        if needle and needle in normalize_text(page_text):
            return index
    raise RuntimeError(f"Could not find text in exported PDF: {text}")


def find_page_for_texts(pages: list[str], texts: list[str], *, start_page: int = 1) -> int:
    for text in texts:
        if not text.strip():
            continue
        try:
            return find_page_for_text(pages, text, start_page=start_page)
        except RuntimeError:
            continue
    raise RuntimeError(f"Could not find any candidate text in exported PDF: {texts}")


def page_search_candidates(document: DocumentObject, title: str) -> list[str]:
    candidates = [title]
    chapter_match = re.match(r"^CHƯƠNG\s+(\d+)\.", title)
    if chapter_match:
        chapter_prefix = chapter_match.group(1)
        try:
            body_break_index = find_body_break_index(document)
        except RuntimeError:
            body_break_index = 0
        for paragraph in document.paragraphs[body_break_index + 1 :]:
            text = paragraph.text.strip()
            if re.match(rf"^{re.escape(chapter_prefix)}\.\d+\.", text):
                candidates.append(text)
                break
    elif title == "TÀI LIỆU THAM KHẢO":
        bibliography_start, bibliography_end = bibliography_range(document)
        for paragraph in document.paragraphs[bibliography_start + 1 : bibliography_end]:
            text = paragraph.text.strip()
            if text:
                candidates.append(text)
                break
    elif title.startswith("PHỤ LỤC"):
        appendix_heading = find_first_paragraph(document, lambda paragraph: paragraph.text.strip() == title)
        if appendix_heading is not None:
            appendix_index = paragraph_index(document, appendix_heading)
            for paragraph in document.paragraphs[appendix_index + 1 :]:
                text = paragraph.text.strip()
                if text:
                    candidates.append(text)
                    break

    return list(dict.fromkeys(candidates))


def compute_page_labels(document: DocumentObject, temp_pdf: Path) -> tuple[dict[str, str], dict[str, str]]:
    pages = pdf_text_pages(temp_pdf)
    body_start_pdf = find_body_start_pdf_page(pages)

    toc_page_labels = dict(FRONT_MATTER_PAGE_LABELS)
    for entry in toc_entries(document):
        title = str(entry["title"])
        if title in FRONT_MATTER_PAGE_LABELS:
            continue
        pdf_page = find_page_for_texts(pages, page_search_candidates(document, title), start_page=body_start_pdf)
        toc_page_labels[str(entry["title"])] = str(pdf_page - body_start_pdf + 1)

    table_page_labels: dict[str, str] = {}
    for caption in TABLE_CAPTIONS:
        pdf_page = find_page_for_texts(pages, [caption], start_page=body_start_pdf)
        table_page_labels[caption] = str(pdf_page - body_start_pdf + 1)

    return toc_page_labels, table_page_labels


def load_document(input_path: Path, output_path: Path) -> DocumentObject:
    document = Document(str(input_path))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    return document


def save_document(document: DocumentObject, output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    document.save(str(output_path))


def build_submission_docx(input_path: Path, output_path: Path, pdf_output_path: Path | None) -> None:
    document = load_document(input_path, output_path)
    ensure_styles(document)
    configure_sections(document)
    update_chapter_six_title(document)
    normalize_back_matter_structure(document)
    insert_table_captions(document)
    reorder_bibliography(document)
    placeholder_toc = toc_entries(document)
    rebuild_front_matter(
        document,
        placeholder_toc,
        toc_page_labels={**FRONT_MATTER_PAGE_LABELS},
        table_page_labels={caption: "00" for caption in TABLE_CAPTIONS},
    )
    apply_paragraph_formatting(document)
    format_cover_page(document)
    save_document(document, output_path)

    with tempfile.TemporaryDirectory() as tmpdir:
        temp_pdf = Path(tmpdir) / "preview.pdf"
        export_pdf(output_path, temp_pdf)
        document = Document(str(output_path))
        ensure_styles(document)
        configure_sections(document)
        toc_page_labels, table_page_labels = compute_page_labels(document, temp_pdf)
        rebuild_front_matter(document, toc_entries(document), toc_page_labels, table_page_labels)
        apply_paragraph_formatting(document)
        format_cover_page(document)
        save_document(document, output_path)

    if pdf_output_path:
        export_pdf(output_path, pdf_output_path)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Finalize a Vietnamese undergraduate thesis DOCX for SGU submission.")
    parser.add_argument("--input", required=True, help="Path to the source DOCX file.")
    parser.add_argument("--output", required=True, help="Path to the output DOCX file.")
    parser.add_argument("--pdf-output", help="Optional path to export the finalized PDF via Pages.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    input_path = Path(args.input)
    output_path = Path(args.output)
    pdf_output_path = Path(args.pdf_output) if args.pdf_output else None

    if not input_path.exists():
        print(f"Input DOCX does not exist: {input_path}")
        return 66
    if input_path.suffix.lower() != ".docx":
        print(f"Only DOCX inputs are supported: {input_path}")
        return 64

    build_submission_docx(input_path, output_path, pdf_output_path)
    print(output_path)
    if pdf_output_path:
        print(pdf_output_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
