#!/usr/bin/env python3

from __future__ import annotations

import argparse
import re
import subprocess
import unicodedata
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION_START
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_ROW_HEIGHT_RULE, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from docx.table import Table
from docx.text.paragraph import Paragraph


FONT_NAME = "Times New Roman"
BODY_SIZE = 13
HEADING_SIZE = 16
SUBHEADING_SIZE = 14
BLACK = RGBColor(0x00, 0x00, 0x00)
PAGE_LABEL_PLACEHOLDER = "__"


def normalize(text: str) -> str:
    return " ".join(text.split())


def search_key(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", normalize(text))
    stripped = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    return stripped.upper()


def clear_paragraph(paragraph: Paragraph) -> None:
    element = paragraph._element
    for child in list(element):
        if child.tag.endswith("}pPr"):
            continue
        element.remove(child)


def set_run_font(run, size: int = BODY_SIZE, bold: bool | None = None, italic: bool | None = None) -> None:
    run.font.name = FONT_NAME
    run.font.size = Pt(size)
    run.font.color.rgb = BLACK
    if bold is not None:
        run.bold = bold
    if italic is not None:
        run.italic = italic
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.rFonts
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    rfonts.set(qn("w:ascii"), FONT_NAME)
    rfonts.set(qn("w:hAnsi"), FONT_NAME)
    rfonts.set(qn("w:eastAsia"), FONT_NAME)
    rfonts.set(qn("w:cs"), FONT_NAME)


def set_body_paragraph_format(paragraph: Paragraph) -> None:
    paragraph.style = "Normal"
    paragraph.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    fmt = paragraph.paragraph_format
    fmt.first_line_indent = Cm(1)
    fmt.space_before = Pt(0)
    fmt.space_after = Pt(6)
    fmt.line_spacing = 1.5
    fmt.page_break_before = False


def set_heading_paragraph_format(paragraph: Paragraph, page_break_before: bool = False) -> None:
    paragraph.style = "Normal"
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    fmt = paragraph.paragraph_format
    fmt.first_line_indent = Pt(0)
    fmt.space_before = Pt(0)
    fmt.space_after = Pt(0)
    fmt.line_spacing = 1.0
    fmt.page_break_before = page_break_before


def set_label_paragraph_format(paragraph: Paragraph) -> None:
    paragraph.style = "Normal"
    paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
    fmt = paragraph.paragraph_format
    fmt.first_line_indent = Pt(0)
    fmt.space_before = Pt(0)
    fmt.space_after = Pt(6)
    fmt.line_spacing = 1.5
    fmt.page_break_before = False


def set_caption_paragraph_format(paragraph: Paragraph) -> None:
    paragraph.style = "Normal"
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    fmt = paragraph.paragraph_format
    fmt.first_line_indent = Pt(0)
    fmt.space_before = Pt(0)
    fmt.space_after = Pt(3)
    fmt.line_spacing = 1.0
    fmt.page_break_before = False


def set_list_line_format(paragraph: Paragraph, alignment: WD_ALIGN_PARAGRAPH, hanging: bool = False) -> None:
    paragraph.style = "Normal"
    paragraph.alignment = alignment
    fmt = paragraph.paragraph_format
    fmt.first_line_indent = Cm(1) if hanging else Pt(0)
    fmt.space_before = Pt(0)
    fmt.space_after = Pt(0 if alignment != WD_ALIGN_PARAGRAPH.JUSTIFY else 6)
    fmt.line_spacing = 1.0 if alignment != WD_ALIGN_PARAGRAPH.JUSTIFY else 1.5
    fmt.page_break_before = False
    fmt.tab_stops.add_tab_stop(Cm(15.5), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)


def set_paragraph_text(paragraph: Paragraph, text: str, *, kind: str = "body", bold: bool = False, italic: bool = False) -> Paragraph:
    clear_paragraph(paragraph)
    if kind == "body":
        set_body_paragraph_format(paragraph)
    elif kind == "front-heading":
        set_heading_paragraph_format(paragraph, page_break_before=True)
    elif kind == "list-heading":
        set_heading_paragraph_format(paragraph, page_break_before=True)
    elif kind == "label":
        set_label_paragraph_format(paragraph)
    elif kind == "caption":
        set_caption_paragraph_format(paragraph)
    else:
        raise ValueError(f"Unsupported paragraph kind: {kind}")
    run = paragraph.add_run(text)
    set_run_font(run, size=HEADING_SIZE if kind in {"front-heading", "list-heading"} else BODY_SIZE, bold=bold, italic=italic)
    return paragraph


def set_list_line(paragraph: Paragraph, title: str, page_label: str, *, alignment: WD_ALIGN_PARAGRAPH, hanging: bool = False) -> Paragraph:
    clear_paragraph(paragraph)
    set_list_line_format(paragraph, alignment=alignment, hanging=hanging)
    title_run = paragraph.add_run(title)
    set_run_font(title_run)
    tab_run = paragraph.add_run("\t")
    set_run_font(tab_run)
    page_run = paragraph.add_run(page_label)
    set_run_font(page_run)
    return paragraph


def ensure_doc_defaults(doc: Document) -> None:
    normal_style = doc.styles["Normal"]
    normal_style.font.name = FONT_NAME
    normal_style.font.size = Pt(BODY_SIZE)
    normal_style.font.color.rgb = BLACK
    for style_name, size in [("Heading 1", HEADING_SIZE), ("Heading 2", SUBHEADING_SIZE), ("Heading 3", BODY_SIZE)]:
        if style_name in doc.styles:
            style = doc.styles[style_name]
            style.font.name = FONT_NAME
            style.font.size = Pt(size)
            style.font.color.rgb = BLACK
    for section in doc.sections:
        section.top_margin = Cm(3.5)
        section.bottom_margin = Cm(3.0)
        section.left_margin = Cm(3.5)
        section.right_margin = Cm(2.0)


def paragraph_texts(doc: Document) -> list[str]:
    return [normalize(p.text) for p in doc.paragraphs]


def paragraph_exists(doc: Document, exact_text: str) -> bool:
    target = normalize(exact_text)
    return any(normalize(p.text) == target for p in doc.paragraphs)


def find_paragraph(doc: Document, exact_text: str) -> Paragraph:
    target = normalize(exact_text)
    for paragraph in doc.paragraphs:
        if normalize(paragraph.text) == target:
            return paragraph
    raise ValueError(f"Paragraph not found: {exact_text}")


def paragraph_index(doc: Document, target: Paragraph) -> int:
    target_element = target._element
    for idx, paragraph in enumerate(doc.paragraphs):
        if paragraph._element == target_element:
            return idx
    raise ValueError("Target paragraph is not present in the current paragraph list.")


def delete_paragraph(paragraph: Paragraph) -> None:
    element = paragraph._element
    parent = element.getparent()
    if parent is not None:
        parent.remove(element)


def block_xml(block: Paragraph | Table):
    return block._p if isinstance(block, Paragraph) else block._tbl


def insert_paragraph_after(block: Paragraph | Table) -> Paragraph:
    new_p = OxmlElement("w:p")
    block_xml(block).addnext(new_p)
    return Paragraph(new_p, block._parent)


class BlockCursor:
    def __init__(self, doc: Document, anchor: Paragraph | None):
        self.doc = doc
        self.anchor = anchor
        self.last: Paragraph | Table | None = None

    def add_paragraph(self) -> Paragraph:
        if self.last is None:
            if self.anchor is None:
                paragraph = self.doc.add_paragraph()
            else:
                paragraph = self.anchor.insert_paragraph_before()
        else:
            paragraph = insert_paragraph_after(self.last)
        self.last = paragraph
        return paragraph

    def add_table(self, rows: int, cols: int) -> Table:
        table = self.doc.add_table(rows=rows, cols=cols)
        if self.last is None:
            if self.anchor is not None:
                self.anchor._p.addprevious(table._tbl)
        else:
            block_xml(self.last).addnext(table._tbl)
        self.last = table
        return table


def format_table(table: Table, rows: list[list[str]], header_center: bool = True) -> None:
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = True
    if len(table.rows) != len(rows):
        raise ValueError("Table row count does not match data.")
    for row_idx, row_data in enumerate(rows):
        for col_idx, value in enumerate(row_data):
            cell = table.cell(row_idx, col_idx)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            paragraph = cell.paragraphs[0]
            clear_paragraph(paragraph)
            paragraph.style = "Normal"
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER if row_idx == 0 and header_center else WD_ALIGN_PARAGRAPH.LEFT
            fmt = paragraph.paragraph_format
            fmt.first_line_indent = Pt(0)
            fmt.space_before = Pt(0)
            fmt.space_after = Pt(0)
            fmt.line_spacing = 1.0
            run = paragraph.add_run(value)
            set_run_font(run, bold=row_idx == 0)


def add_placeholder_figure(cursor: BlockCursor, caption: str, height_cm: float = 4.0) -> None:
    caption_paragraph = cursor.add_paragraph()
    set_paragraph_text(caption_paragraph, caption, kind="caption", bold=True, italic=True)

    table = cursor.add_table(rows=1, cols=1)
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.rows[0].height = Cm(height_cm)
    table.rows[0].height_rule = WD_ROW_HEIGHT_RULE.EXACTLY
    cell = table.rows[0].cells[0]
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
    paragraph = cell.paragraphs[0]
    clear_paragraph(paragraph)
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    fmt = paragraph.paragraph_format
    fmt.first_line_indent = Pt(0)
    fmt.space_before = Pt(0)
    fmt.space_after = Pt(0)
    fmt.line_spacing = 1.0
    run = paragraph.add_run("[Khu vực dự kiến chèn hình thực tế ở giai đoạn hoàn thiện khóa luận]")
    set_run_font(run, italic=True)


def find_section_break_paragraph(doc: Document) -> Paragraph:
    for paragraph in doc.paragraphs:
        if "w:sectPr" in paragraph._p.xml:
            return paragraph
    raise ValueError("Section break paragraph not found.")


def find_next_heading_anchor(doc: Document, heading_text: str) -> Paragraph | None:
    target = find_paragraph(doc, heading_text)
    paragraphs = doc.paragraphs
    start_idx = paragraph_index(doc, target)
    for paragraph in paragraphs[start_idx + 1 :]:
        if paragraph.style and paragraph.style.name in {"Heading 1", "Heading 2"}:
            return paragraph
        normalized = normalize(paragraph.text)
        if normalized in {"TÀI LIỆU THAM KHẢO", "PHỤ LỤC A. TÓM TẮT CÁC THÀNH PHẦN CHÍNH"}:
            return paragraph
    return None


def insert_front_matter_summaries(doc: Document) -> None:
    if paragraph_exists(doc, "TÓM TẮT") and paragraph_exists(doc, "ABSTRACT"):
        return

    anchor = find_paragraph(doc, "LỜI CAM ĐOAN")
    cursor = BlockCursor(doc, anchor)

    heading = cursor.add_paragraph()
    set_paragraph_text(heading, "TÓM TẮT", kind="front-heading", bold=True)

    paragraphs = [
        "Khóa luận trình bày quá trình phân tích, thiết kế và hiện thực hệ thống quản lý và đặt lịch khám bệnh trên nền tảng web theo kiến trúc vi dịch vụ. Mục tiêu của đề tài là làm rõ cách tổ chức giao diện đa vai trò, cổng API, các dịch vụ nghiệp vụ và hạ tầng hỗ trợ trong một bài toán phòng khám có các chức năng xác thực, tìm bác sĩ, đặt lịch, hồ sơ y tế, tư vấn trực tuyến, thanh toán và quản trị.",
        "Phạm vi khóa luận tập trung vào mã nguồn, cấu hình và các tư liệu kiểm thử hiện có của dự án Clinic Booking. Phương pháp thực hiện gồm tổng hợp cơ sở lý thuyết, phân tích yêu cầu, đối chiếu hiện thực trong mã nguồn và sử dụng các bằng chứng như kiểm thử theo vai trò, kiểm thử tích hợp, hợp đồng định tuyến qua gateway và tài liệu khắc phục lỗi để đánh giá mức độ hoàn thiện của hệ thống.",
        "Kết quả cho thấy hệ thống đã hình thành chuỗi nghiệp vụ cốt lõi và có nền tảng kỹ thuật tương đối rõ cho các mô-đun chính; tuy vậy, ảnh chụp giao diện, sơ đồ kiến trúc hoàn chỉnh và số liệu đo kiểm độc lập vẫn cần được bổ sung ở giai đoạn hoàn thiện bảo vệ. Vì vậy, khóa luận giữ cách diễn giải thận trọng và chỉ kết luận trong phạm vi bằng chứng đã được kiểm tra.",
        "Từ khóa: khóa luận, phòng khám, đặt lịch khám bệnh, kiến trúc vi dịch vụ, tư vấn trực tuyến, thanh toán điện tử.",
    ]
    for text in paragraphs:
        paragraph = cursor.add_paragraph()
        set_paragraph_text(paragraph, text, kind="body")

    heading = cursor.add_paragraph()
    set_paragraph_text(heading, "ABSTRACT", kind="front-heading", bold=True)

    paragraphs = [
        "This thesis presents the analysis, design, and implementation of a web-based clinic management and appointment booking system built with a microservices architecture. The study focuses on how multi-role user interfaces, an API gateway, domain services, and supporting infrastructure are organized to support authentication, doctor search, appointment booking, medical records, online consultation, payment, and administration.",
        "The thesis scope is limited to the available source code, configuration files, and testing artefacts of the Clinic Booking project. The evaluation approach combines theoretical review, requirement analysis, implementation inspection, role-based testing artefacts, integration notes, and documented defect-handling evidence so that the discussion remains grounded in verifiable material.",
        "The current system already demonstrates a workable core workflow and a reasonably clear technical foundation for its main modules. However, final defense material still needs additional screenshots, architecture diagrams, and independent measurement evidence; therefore, the discussion in this report intentionally avoids claims that are stronger than the available proof.",
        "Keywords: undergraduate thesis, clinic booking, microservices architecture, online consultation, electronic payment, web system.",
    ]
    for text in paragraphs:
        paragraph = cursor.add_paragraph()
        set_paragraph_text(paragraph, text, kind="body")


def collect_table_entries(doc: Document) -> list[str]:
    entries = []
    for paragraph in doc.paragraphs:
        text = normalize(paragraph.text)
        if re.match(r"^Bảng \d+\.\d+\.", text):
            entries.append(text)
    return entries


def collect_figure_entries(doc: Document) -> list[str]:
    entries = []
    for paragraph in doc.paragraphs:
        text = normalize(paragraph.text)
        if re.match(r"^Hình [A-Z0-9]+\.\d+\.", text):
            entries.append(text)
    return entries


def collect_toc_entries(doc: Document) -> list[tuple[str, str]]:
    entries: list[tuple[str, str]] = []
    front_matter = [
        "TÓM TẮT",
        "ABSTRACT",
        "LỜI CAM ĐOAN",
        "LỜI CẢM ƠN",
        "DANH MỤC TỪ VIẾT TẮT",
        "DANH MỤC BẢNG",
        "DANH MỤC HÌNH",
    ]
    entries.extend((item, "front") for item in front_matter if paragraph_exists(doc, item))

    body_start = find_paragraph(doc, "CHƯƠNG 1. MỞ ĐẦU")
    paragraphs = doc.paragraphs
    start_idx = paragraph_index(doc, body_start)
    for paragraph in paragraphs[start_idx:]:
        text = normalize(paragraph.text)
        if not text:
            continue
        if re.match(r"^[A-Z]\.\d+\.", text):
            continue
        if paragraph.style and paragraph.style.name == "Heading 1":
            entries.append((text, "major"))
        elif paragraph.style and paragraph.style.name == "Heading 2":
            entries.append((text, "minor"))
        elif text in {"TÀI LIỆU THAM KHẢO", "PHỤ LỤC A. TÓM TẮT CÁC THÀNH PHẦN CHÍNH"}:
            entries.append((text, "major"))
    return entries


def remove_existing_front_lists(doc: Document) -> None:
    section_break = find_section_break_paragraph(doc)
    paragraphs = doc.paragraphs
    anchor_idx = paragraph_index(doc, section_break)
    start_idx = None
    for idx, paragraph in enumerate(paragraphs[:anchor_idx]):
        text = normalize(paragraph.text)
        if text in {"DANH MỤC BẢNG", "DANH MỤC HÌNH", "MỤC LỤC"}:
            start_idx = idx
            break
    if start_idx is None:
        return
    for paragraph in list(doc.paragraphs[start_idx:anchor_idx]):
        delete_paragraph(paragraph)


def rebuild_front_lists(doc: Document, page_map: dict[str, str] | None = None) -> None:
    remove_existing_front_lists(doc)
    section_break = find_section_break_paragraph(doc)
    cursor = BlockCursor(doc, section_break)
    page_map = page_map or {}

    heading = cursor.add_paragraph()
    set_paragraph_text(heading, "DANH MỤC BẢNG", kind="list-heading", bold=True)
    for entry in collect_table_entries(doc):
        paragraph = cursor.add_paragraph()
        set_list_line(paragraph, entry, page_map.get(entry, PAGE_LABEL_PLACEHOLDER), alignment=WD_ALIGN_PARAGRAPH.JUSTIFY, hanging=True)

    heading = cursor.add_paragraph()
    set_paragraph_text(heading, "DANH MỤC HÌNH", kind="list-heading", bold=True)
    for entry in collect_figure_entries(doc):
        paragraph = cursor.add_paragraph()
        set_list_line(paragraph, entry, page_map.get(entry, PAGE_LABEL_PLACEHOLDER), alignment=WD_ALIGN_PARAGRAPH.JUSTIFY, hanging=True)

    heading = cursor.add_paragraph()
    set_paragraph_text(heading, "MỤC LỤC", kind="list-heading", bold=True)
    for title, entry_kind in collect_toc_entries(doc):
        paragraph = cursor.add_paragraph()
        alignment = WD_ALIGN_PARAGRAPH.CENTER if entry_kind == "major" else WD_ALIGN_PARAGRAPH.LEFT
        set_list_line(paragraph, title, page_map.get(title, PAGE_LABEL_PLACEHOLDER), alignment=alignment, hanging=False)


def add_block_after_section(doc: Document, heading_text: str, marker_text: str, builder) -> None:
    if paragraph_exists(doc, marker_text):
        return
    anchor = find_next_heading_anchor(doc, heading_text)
    cursor = BlockCursor(doc, anchor)
    builder(cursor)


def add_chapter_4_scaffolding(doc: Document) -> None:
    add_block_after_section(
        doc,
        "4.1. Xác thực và quản lý danh tính",
        "Khối minh chứng triển khai xác thực",
        lambda cursor: _build_authentication_block(cursor),
    )
    add_block_after_section(
        doc,
        "4.4. Quản lý vòng đời và tra cứu lịch hẹn",
        "Ma trận luồng đặt lịch và chuyển trạng thái",
        lambda cursor: _build_booking_block(cursor),
    )
    add_block_after_section(
        doc,
        "4.6. Tư vấn trực tuyến",
        "Luồng trao đổi tư vấn trực tuyến đại diện",
        lambda cursor: _build_consultation_block(cursor),
    )
    add_block_after_section(
        doc,
        "4.8. Thanh toán",
        "Dữ liệu nghiệp vụ và điểm đồng bộ của thanh toán",
        lambda cursor: _build_payment_block(cursor),
    )
    add_block_after_section(
        doc,
        "4.9. Bảng điều khiển theo vai trò",
        "Điểm quan sát theo vai trò trên dashboard",
        lambda cursor: _build_dashboard_block(cursor),
    )
    add_block_after_section(
        doc,
        "4.11. Hạ tầng hỗ trợ phát triển và kiểm thử",
        "Tóm tắt môi trường chạy cục bộ và dịch vụ hỗ trợ",
        lambda cursor: _build_environment_block(cursor),
    )


def _build_authentication_block(cursor: BlockCursor) -> None:
    paragraph = cursor.add_paragraph()
    set_paragraph_text(paragraph, "Khối minh chứng triển khai xác thực", kind="label", bold=True)

    paragraph = cursor.add_paragraph()
    set_paragraph_text(
        paragraph,
        "Luồng xác thực có thể quan sát tương đối rõ ở cả giao diện, gateway và user-service. Đây là phần phù hợp để minh họa mối liên hệ giữa trang đăng nhập, các tuyến /api/auth/* và cơ chế kiểm soát truy cập theo vai trò trước khi đi sâu vào các nghiệp vụ chuyên môn hơn.",
        kind="body",
    )

    rows = [
        ["Lớp thành phần", "Điểm đại diện", "Ý nghĩa trong luồng"],
        ["Giao diện", "Auth pages và route bảo vệ theo vai trò trong App.jsx", "Thu nhận thông tin đăng nhập và điều hướng người dùng theo quyền."],
        ["Gateway", "/api/auth/register, /api/auth/login, /api/auth/refresh", "Cung cấp điểm vào thống nhất cho các yêu cầu xác thực."],
        ["User-service", "AuthController, README_JWT_IMPLEMENTATION, các test AuthServiceImpl", "Phát hành, làm mới và kiểm soát thông tin danh tính."],
    ]
    table = cursor.add_table(rows=len(rows), cols=len(rows[0]))
    format_table(table, rows)

    add_placeholder_figure(cursor, "Hình 4.1. [Chèn sơ đồ kiến trúc tổng thể giữa giao diện, API Gateway và các dịch vụ chính của hệ thống Clinic Booking]", height_cm=4.5)


def _build_booking_block(cursor: BlockCursor) -> None:
    paragraph = cursor.add_paragraph()
    set_paragraph_text(paragraph, "Ma trận luồng đặt lịch và chuyển trạng thái", kind="label", bold=True)

    rows = [
        ["Bước", "Tác nhân / màn hình", "Tuyến hoặc dịch vụ liên quan", "Điểm cần minh họa"],
        ["1", "Bệnh nhân tìm bác sĩ và chọn lịch", "Patient pages, /api/schedules/**, /api/appointments/search", "Dữ liệu lịch trống và thông tin bác sĩ cần hiển thị nhất quán."],
        ["2", "Bệnh nhân gửi yêu cầu đặt lịch", "/api/appointments", "Tạo bản ghi hẹn và liên kết với hồ sơ bệnh nhân."],
        ["3", "Hệ thống gắn thanh toán nếu cần", "/api/appointments/{id}/payment-link, payment-service", "Phản ánh đúng trạng thái thanh toán vào lịch hẹn."],
        ["4", "Bệnh nhân, bác sĩ và quản trị viên tra cứu", "/api/appointments/patient/{id}, /doctor/{id}, /search", "Cho phép theo dõi vòng đời lịch hẹn theo nhiều góc nhìn."],
    ]
    table = cursor.add_table(rows=len(rows), cols=len(rows[0]))
    format_table(table, rows)

    paragraph = cursor.add_paragraph()
    set_paragraph_text(
        paragraph,
        "Với cách trình bày này, phần hiện thực không chỉ liệt kê module mà còn cho thấy yêu cầu nào được xử lý ở giao diện, ở gateway và ở appointment-service tại từng bước của luồng nghiệp vụ.",
        kind="body",
    )

    add_placeholder_figure(cursor, "Hình 4.2. [Chèn ảnh giao diện bệnh nhân khi tìm bác sĩ và điền thông tin đặt lịch khám]", height_cm=3.8)
    add_placeholder_figure(cursor, "Hình 4.3. [Chèn sơ đồ luồng đặt lịch và chuyển trạng thái lịch hẹn từ tạo mới đến xác nhận/thanh toán]", height_cm=4.2)


def _build_consultation_block(cursor: BlockCursor) -> None:
    paragraph = cursor.add_paragraph()
    set_paragraph_text(paragraph, "Luồng trao đổi tư vấn trực tuyến đại diện", kind="label", bold=True)

    rows = [
        ["Bước", "Điểm gọi / cấu hình", "Ý nghĩa triển khai"],
        ["1", "/api/consultations và ConsultationRequest/ConsultationList", "Bệnh nhân tạo yêu cầu tư vấn và xem danh sách phiên đã có."],
        ["2", "/api/consultations/{id}/accept hoặc /reject", "Bác sĩ xác nhận hoặc từ chối yêu cầu trước khi trao đổi."],
        ["3", "SockJS endpoint /ws, app prefix /app, broker /topic", "Kênh thời gian thực dùng để phát tin nhắn và cập nhật trạng thái."],
        ["4", "/api/messages/consultation/{consultationId} và @MessageMapping('/consultation/{consultationId}/send')", "Tải lịch sử tin nhắn, gửi tin nhắn mới và đánh dấu đã đọc."],
    ]
    table = cursor.add_table(rows=len(rows), cols=len(rows[0]))
    format_table(table, rows)

    paragraph = cursor.add_paragraph()
    set_paragraph_text(
        paragraph,
        "Các trang ConsultationList, ConsultationChat và DoctorConsultations cho thấy luồng này không chỉ là mô tả lý thuyết. Các thành phần giao diện đã phân biệt rõ bước tạo yêu cầu, bước bác sĩ chấp nhận và giai đoạn trao đổi khi phiên ở trạng thái phù hợp.",
        kind="body",
    )

    add_placeholder_figure(cursor, "Hình 4.4. [Chèn ảnh giao diện tư vấn trực tuyến và sơ đồ tương tác giữa bệnh nhân, bác sĩ và kênh WebSocket]", height_cm=4.0)


def _build_payment_block(cursor: BlockCursor) -> None:
    paragraph = cursor.add_paragraph()
    set_paragraph_text(paragraph, "Dữ liệu nghiệp vụ và điểm đồng bộ của thanh toán", kind="label", bold=True)

    rows = [
        ["Trường / tín hiệu", "Vai trò trong nghiệp vụ", "Nguồn bằng chứng hiện có"],
        ["paymentOrderId", "Liên kết lịch hẹn với đơn thanh toán", "README_CURRENT_STATUS.md và luồng continue payment."],
        ["paymentStatus", "Phản ánh trạng thái chờ/hoàn tất/đối soát", "Appointment records và PaymentResult."],
        ["paymentMethod", "Phân biệt MoMo sandbox hay thanh toán tại quầy", "README_CURRENT_STATUS.md và controller thanh toán."],
        ["paymentExpiresAt / paymentCompletedAt", "Cho biết hạn thanh toán và thời điểm hoàn tất", "Các trường linkage được nêu trong tài liệu trạng thái hiện tại."],
    ]
    table = cursor.add_table(rows=len(rows), cols=len(rows[0]))
    format_table(table, rows)

    paragraph = cursor.add_paragraph()
    set_paragraph_text(
        paragraph,
        "Cách trình bày theo trường dữ liệu cho phép người đọc hình dung rõ phần nào của lịch hẹn được đồng bộ với payment-service, thay vì chỉ biết rằng hệ thống \"có thanh toán\".",
        kind="body",
    )

    add_placeholder_figure(cursor, "Hình 4.5. [Chèn sơ đồ hoặc ảnh giao diện luồng thanh toán MoMo sandbox, bao gồm bước tạo đơn, chuyển hướng và quay lại kết quả]", height_cm=4.0)


def _build_dashboard_block(cursor: BlockCursor) -> None:
    paragraph = cursor.add_paragraph()
    set_paragraph_text(paragraph, "Điểm quan sát theo vai trò trên dashboard", kind="label", bold=True)

    rows = [
        ["Vai trò", "Màn hình / nguồn dữ liệu", "Giá trị minh họa"],
        ["Bệnh nhân", "PatientDashboard.jsx, patientDashboardStats.test.js", "Theo dõi lịch hẹn, hồ sơ, chỉ số sức khỏe và dữ liệu cá nhân liên quan."],
        ["Bác sĩ", "DoctorAnalytics.jsx, DoctorAnalytics.test.jsx", "Quan sát thống kê và dữ liệu phân tích dành cho bác sĩ."],
        ["Quản trị viên", "AdminDashboard.jsx, /api/statistics/aggregate/dashboard, /analytics/admin/dashboard", "Theo dõi số liệu tổng hợp và kiểm tra độ ổn định tích hợp liên dịch vụ."],
    ]
    table = cursor.add_table(rows=len(rows), cols=len(rows[0]))
    format_table(table, rows)

    add_placeholder_figure(cursor, "Hình 4.6. [Chèn ảnh giao diện dashboard bệnh nhân, bác sĩ hoặc quản trị để minh họa dữ liệu theo vai trò]", height_cm=3.8)


def _build_environment_block(cursor: BlockCursor) -> None:
    paragraph = cursor.add_paragraph()
    set_paragraph_text(paragraph, "Tóm tắt môi trường chạy cục bộ và dịch vụ hỗ trợ", kind="label", bold=True)

    rows = [
        ["Thành phần", "Vai trò trong môi trường phát triển"],
        ["Eureka, API Gateway", "Phát hiện dịch vụ và định tuyến tập trung cho toàn bộ backend."],
        ["Kafka, Redis, MailHog", "Hỗ trợ hàng đợi, cache và giả lập gửi thư trong quá trình tích hợp."],
        ["Nhiều PostgreSQL service", "Tách dữ liệu theo miền cho appointment, medical, consultation, payment và chatbot."],
        ["start_payment_dev.sh + ngrok", "Mở luồng MoMo sandbox cục bộ và tạo callback công khai cho gateway."],
    ]
    table = cursor.add_table(rows=len(rows), cols=len(rows[0]))
    format_table(table, rows)


def add_chapter_5_scaffolding(doc: Document) -> None:
    add_block_after_section(
        doc,
        "5.1. Tổng quan chiến lược kiểm thử",
        "Ma trận tổng hợp bằng chứng kiểm thử theo mô-đun",
        lambda cursor: _build_testing_summary_block(cursor),
    )
    add_block_after_section(
        doc,
        "5.3. Kiểm thử đầu cuối theo vai trò",
        "Ma trận ca kiểm thử đại diện",
        lambda cursor: _build_test_case_block(cursor),
    )
    add_block_after_section(
        doc,
        "5.4. Ghi nhận lỗi tích hợp và hướng khắc phục",
        "Bảng ghi nhận lỗi và rủi ro tích hợp đại diện",
        lambda cursor: _build_defect_block(cursor),
    )
    add_block_after_section(
        doc,
        "5.5. Đánh giá mức độ hoàn thiện theo thành phần",
        "Bảng tiêu chí diễn giải mức độ hoàn thiện",
        lambda cursor: _build_rubric_block(cursor),
    )


def _build_testing_summary_block(cursor: BlockCursor) -> None:
    paragraph = cursor.add_paragraph()
    set_paragraph_text(paragraph, "Ma trận tổng hợp bằng chứng kiểm thử theo mô-đun", kind="label", bold=True)

    rows = [
        ["Nhóm bằng chứng", "Tệp / nguồn đại diện", "Giá trị đối với khóa luận"],
        ["Hợp đồng định tuyến", "gatewayCoverage.test.js, gatewayPatterns.js, api-gateway/application.yml", "Cho thấy giao diện và gateway có cơ chế đối chiếu tuyến định kỳ."],
        ["Appointment / search", "FULL_STACK_TEST_API_FAILURES.md, AppointmentRepositorySearchAppointmentsPostgresTest", "Có tài liệu tái hiện lỗi thực và kiểm thử hồi quy bằng PostgreSQL thật."],
        ["Consultation", "consultation-realtime.spec.js và README test của consultation-service", "Kết hợp bằng chứng theo vai trò với test service/repository được tài liệu hóa."],
        ["Payment", "patient-momo-redirect.spec.js, patient-payment-history-continue.spec.js, README_CURRENT_STATUS.md", "Minh họa được luồng redirect và tiếp tục thanh toán trong sandbox."],
        ["Dashboard", "AdminDashboard.jsx, DoctorAnalytics.test.jsx, patientDashboardStats.test.js, FIX_503_ADMIN_ANALYTICS.md", "Liên kết được giữa logic hiển thị, test đơn vị và ghi nhận lỗi tích hợp."],
    ]
    table = cursor.add_table(rows=len(rows), cols=len(rows[0]))
    format_table(table, rows)


def _build_test_case_block(cursor: BlockCursor) -> None:
    paragraph = cursor.add_paragraph()
    set_paragraph_text(paragraph, "Ma trận ca kiểm thử đại diện", kind="label", bold=True)

    rows = [
        ["Mã ca", "Mục tiêu", "Nguồn bằng chứng hiện có", "Mức kết luận được phép"],
        ["TC-AUTH-01", "Xác nhận đăng nhập và làm mới phiên theo vai trò", "AuthController, LoginPage test, các test AuthServiceImpl", "Có thể kết luận rằng luồng xác thực đã được hiện thực và kiểm tra ở nhiều lớp."],
        ["TC-BOOK-01", "Tạo lịch hẹn và truy vấn khung giờ tránh đặt trùng", "Route /api/appointments/search, tài liệu FULL_STACK_TEST_API_FAILURES", "Có thể kết luận rằng phần đặt lịch đã có bài học sửa lỗi tích hợp cụ thể."],
        ["TC-CONS-01", "Bệnh nhân và bác sĩ trao đổi trong phiên tư vấn", "consultation-realtime.spec.js và báo cáo 14/14 ca hiện có trong mô-đun consultation", "Chỉ kết luận trong phạm vi bộ ca kiểm thử hiện hành, không suy rộng sang tải thực tế."],
        ["TC-PAY-01", "Tiếp tục thanh toán MoMo từ lịch sử thanh toán", "patient-payment-history-continue.spec.js và README_CURRENT_STATUS.md", "Xác nhận được luồng redirect sandbox, chưa đủ để suy luận về ổn định vận hành lâu dài."],
        ["TC-ADM-01", "Dashboard quản trị xử lý tình huống analytics trả 503 tạm thời", "FIX_503_ADMIN_ANALYTICS.md và thư mục screenshot verification", "Có thể dùng như ví dụ về xử lý lỗi tích hợp và phương án retry/fallback."],
    ]
    table = cursor.add_table(rows=len(rows), cols=len(rows[0]))
    format_table(table, rows)


def _build_defect_block(cursor: BlockCursor) -> None:
    paragraph = cursor.add_paragraph()
    set_paragraph_text(paragraph, "Bảng ghi nhận lỗi và rủi ro tích hợp đại diện", kind="label", bold=True)

    rows = [
        ["Vấn đề", "Nguồn ghi nhận", "Ảnh hưởng", "Hướng xử lý đã áp dụng"],
        ["503 tạm thời ở analytics dashboard quản trị", "FIX_503_ADMIN_ANALYTICS.md", "Dashboard dễ hiển thị trạng thái lỗi chung khi service phụ hoặc gateway đang khởi động lại.", "Frontend dùng banner retry + exponential backoff; backend bổ sung circuit breaker và fallback."],
        ["Lỗi /api/appointments/search khi dùng fromDate/toDate", "FULL_STACK_TEST_API_FAILURES.md", "Nguy cơ làm giao diện hiểu sai khung giờ trống và ảnh hưởng đến bước đặt lịch.", "Đổi truy vấn sang COALESCE(...), thêm regression test bằng Testcontainers PostgreSQL."],
    ]
    table = cursor.add_table(rows=len(rows), cols=len(rows[0]))
    format_table(table, rows)

    paragraph = cursor.add_paragraph()
    set_paragraph_text(
        paragraph,
        "Hai ví dụ trên giúp phần đánh giá đi từ mô tả cảm tính sang bằng chứng cụ thể: có lỗi, có phân tích nguyên nhân và có dấu vết khắc phục. Đây là cơ sở phù hợp hơn để bàn về độ ổn định của hệ thống trong phạm vi khóa luận.",
        kind="body",
    )

    add_placeholder_figure(cursor, "Hình 5.1. [Chèn ảnh kết quả kiểm thử, banner retry dashboard, log xác minh hoặc ảnh chụp màn hình sau khi xử lý lỗi tích hợp]", height_cm=3.8)


def _build_rubric_block(cursor: BlockCursor) -> None:
    paragraph = cursor.add_paragraph()
    set_paragraph_text(paragraph, "Bảng tiêu chí diễn giải mức độ hoàn thiện", kind="label", bold=True)

    rows = [
        ["Mức", "Điều kiện tối thiểu", "Dạng bằng chứng ưu tiên", "Giới hạn diễn giải"],
        ["Cao", "Luồng cốt lõi đã hiện thực đầy đủ và có ít nhất hai lớp bằng chứng hỗ trợ", "Mã nguồn vận hành + kiểm thử hoặc tài liệu xử lý lỗi", "Không đồng nghĩa với đã sẵn sàng triển khai thực tế quy mô lớn."],
        ["Khá cao", "Đã có hiện thực rõ và có một hoặc nhiều bằng chứng kiểm tra, nhưng vẫn còn khoảng trống đáng kể", "Controller/service rõ ràng, test đơn vị hoặc E2E từng phần", "Cần nêu rõ phần nào còn thiếu như ảnh minh họa, realtime nâng cao hoặc tự động hóa rộng hơn."],
        ["Trung bình", "Đã có hướng triển khai hoặc chức năng nền tảng nhưng bằng chứng còn hạn chế", "Mã nguồn, route, tài liệu trạng thái hiện tại", "Không được suy diễn sang hiệu quả vận hành hoặc độ ổn định dài hạn."],
    ]
    table = cursor.add_table(rows=len(rows), cols=len(rows[0]))
    format_table(table, rows)

    paragraph = cursor.add_paragraph()
    set_paragraph_text(
        paragraph,
        "Bảng 5.1 cần được đọc cùng bảng tiêu chí trên để tránh hiểu các nhãn Cao, Khá cao và Trung bình như những nhận định tuyệt đối. Cách diễn giải này giúp phần đánh giá bám sát bằng chứng sẵn có hơn.",
        kind="body",
    )


def expand_appendix(doc: Document) -> None:
    add_block_after_section(
        doc,
        "A.1. Nhóm thành phần giao diện người dùng",
        "Ma trận mô-đun giao diện theo vai trò",
        lambda cursor: _build_appendix_ui_block(cursor),
    )
    add_block_after_section(
        doc,
        "A.2. Nhóm thành phần dịch vụ phía máy chủ",
        "Ma trận dịch vụ và điểm tích hợp đại diện",
        lambda cursor: _build_appendix_service_block(cursor),
    )
    add_block_after_section(
        doc,
        "A.3. Nhóm thành phần hạ tầng và đánh giá",
        "Tóm tắt môi trường phát triển và kiểm thử",
        lambda cursor: _build_appendix_environment_block(cursor),
    )


def _build_appendix_ui_block(cursor: BlockCursor) -> None:
    paragraph = cursor.add_paragraph()
    set_paragraph_text(paragraph, "Ma trận mô-đun giao diện theo vai trò", kind="label", bold=True)

    rows = [
        ["Nhóm màn hình", "Route / thành phần đại diện", "Vai trò chính"],
        ["Xác thực và hồ sơ", "Login, register, profile, family members", "Tất cả người dùng có xác thực hoặc quản lý hồ sơ."],
        ["Bệnh nhân", "PatientDashboard, tìm bác sĩ, lịch hẹn, PaymentHistory, PaymentResult", "Theo dõi toàn bộ chuỗi nghiệp vụ từ đặt lịch đến thanh toán."],
        ["Bác sĩ", "DoctorConsultations, DoctorAnalytics, quản lý phiên tư vấn", "Theo dõi danh sách bệnh nhân, phiên tư vấn và dữ liệu phân tích."],
        ["Quản trị viên", "AdminDashboard, UserManagement, DoctorManagement, Reports", "Quản trị dữ liệu nền, người dùng và báo cáo tổng hợp."],
        ["Hỗ trợ người dùng", "ChatbotWidget và các màn hình consultation", "Hỗ trợ tra cứu thông tin và giao tiếp trực tuyến."],
    ]
    table = cursor.add_table(rows=len(rows), cols=len(rows[0]))
    format_table(table, rows)


def _build_appendix_service_block(cursor: BlockCursor) -> None:
    paragraph = cursor.add_paragraph()
    set_paragraph_text(paragraph, "Ma trận dịch vụ và điểm tích hợp đại diện", kind="label", bold=True)

    rows = [
        ["Dịch vụ", "Điểm đại diện", "Ghi chú tích hợp"],
        ["api-gateway", "Định tuyến toàn bộ /api/**", "Là điểm vào tập trung cho frontend và callback thanh toán."],
        ["user-service", "/api/auth/*, hồ sơ cá nhân, thành viên gia đình", "Giữ dữ liệu danh tính và các luồng xác thực."],
        ["appointment-service", "/api/appointments, /api/schedules, /api/statistics/aggregate/*", "Là trục nghiệp vụ cho đặt lịch, tra cứu và analytics."],
        ["medical-service", "Hồ sơ y tế, đơn thuốc, chỉ số sức khỏe", "Tách dữ liệu chuyên môn khỏi lịch hẹn."],
        ["consultation-service", "/api/consultations, /api/messages, /ws", "Kết hợp REST và WebSocket cho tư vấn trực tuyến."],
        ["payment-service", "/api/payments, /api/payments/momo/callback", "Xử lý tạo đơn, theo dõi trạng thái và biên lai thanh toán."],
        ["chatbot-service", "/api/chatbot/classify, /chat, /sessions", "Đóng vai trò bổ trợ tra cứu và điều hướng người dùng."],
    ]
    table = cursor.add_table(rows=len(rows), cols=len(rows[0]))
    format_table(table, rows)


def _build_appendix_environment_block(cursor: BlockCursor) -> None:
    paragraph = cursor.add_paragraph()
    set_paragraph_text(paragraph, "Tóm tắt môi trường phát triển và kiểm thử", kind="label", bold=True)

    rows = [
        ["Thành phần", "Vai trò / ghi chú"],
        ["Frontend Vite :3000", "Điểm truy cập chính cho người dùng và là nơi Playwright chạy các luồng kiểm thử."],
        ["API Gateway :8080", "Nhận yêu cầu từ frontend và callback công khai từ MoMo qua ngrok."],
        ["Payment-service :8084, consultation-service :8085, chatbot-service :8086", "Các service được docker-compose dựng riêng theo miền."],
        ["Redis, Kafka, MailHog", "Hỗ trợ cache, sự kiện và giả lập gửi thư khi tích hợp."],
        ["Ngrok + start_payment_dev.sh", "Tạo đường callback công khai để tái hiện thanh toán MoMo sandbox."],
    ]
    table = cursor.add_table(rows=len(rows), cols=len(rows[0]))
    format_table(table, rows)

    paragraph = cursor.add_paragraph()
    set_paragraph_text(paragraph, "Danh mục bằng chứng nên bổ sung khi hoàn thiện bảo vệ", kind="label", bold=True)

    rows = [
        ["Loại bằng chứng", "Vị trí đề xuất", "Trạng thái hiện tại", "Ghi chú"],
        ["Ảnh giao diện bệnh nhân và bác sĩ", "Các Hình 4.2, 4.4, 4.6", "Chưa chèn", "Nên chụp trên dữ liệu ổn định để khớp luồng mô tả."],
        ["Sơ đồ kiến trúc và luồng thanh toán", "Các Hình 4.1, 4.3, 4.5", "Chưa chèn", "Có thể dựng từ mã nguồn và route thực tế hiện có."],
        ["Ảnh xác minh xử lý lỗi dashboard", "Hình 5.1", "Mới có thư mục screenshot trong repo", "Nên chọn ảnh trước/sau hoặc banner retry rõ ràng."],
        ["Biên bản chạy kiểm thử cuối", "Phụ lục hoặc thư mục nộp kèm", "Chưa tổng hợp", "Nên lưu lệnh chạy, thời điểm và môi trường thực hiện."],
    ]
    table = cursor.add_table(rows=len(rows), cols=len(rows[0]))
    format_table(table, rows)


def extract_pdf_pages(pdf_path: Path) -> list[str]:
    result = subprocess.run(
        ["pdftotext", str(pdf_path), "-"],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr or "pdftotext failed")
    pages = [page for page in result.stdout.split("\f") if page.strip()]
    return pages


def detect_page_label(page_text: str) -> str:
    for line in page_text.splitlines():
        text = normalize(line)
        if not text:
            continue
        if re.fullmatch(r"[ivxlcdmIVXLCDM]+", text) or re.fullmatch(r"\d+", text):
            return text
        return ""
    return ""


def build_page_map(doc: Document, pdf_path: Path) -> dict[str, str]:
    pages = extract_pdf_pages(pdf_path)
    normalized_pages = [search_key(page) for page in pages]
    labels = [detect_page_label(page) for page in pages]

    page_map: dict[str, str] = {}

    front_titles = [title for title, kind in collect_toc_entries(doc) if kind == "front"]
    body_titles = [title for title, kind in collect_toc_entries(doc) if kind != "front"]
    table_titles = collect_table_entries(doc)
    figure_titles = collect_figure_entries(doc)

    def locate(title: str, pick: str) -> str:
        key = search_key(title)
        matches = [idx for idx, page in enumerate(normalized_pages) if key in page]
        if not matches:
            return PAGE_LABEL_PLACEHOLDER
        idx = matches[0] if pick == "first" else matches[-1]
        return labels[idx] or PAGE_LABEL_PLACEHOLDER

    for title in front_titles:
        page_map[title] = locate(title, "first")
    for title in body_titles:
        page_map[title] = locate(title, "last")
    for title in table_titles:
        page_map[title] = locate(title, "last")
    for title in figure_titles:
        page_map[title] = locate(title, "last")

    return page_map


def enhance_document(doc: Document) -> None:
    ensure_doc_defaults(doc)
    insert_front_matter_summaries(doc)
    add_chapter_4_scaffolding(doc)
    add_chapter_5_scaffolding(doc)
    expand_appendix(doc)
    rebuild_front_lists(doc)


def validate_sections(doc: Document) -> None:
    if len(doc.sections) != 2:
        raise RuntimeError(f"Expected 2 sections, found {len(doc.sections)}")
    for section in doc.sections:
        margins = (
            round(section.top_margin.cm, 1),
            round(section.bottom_margin.cm, 1),
            round(section.left_margin.cm, 1),
            round(section.right_margin.cm, 1),
        )
        if margins != (3.5, 3.0, 3.5, 2.0):
            raise RuntimeError(f"Unexpected section margins: {margins}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("docx_path", type=Path)
    parser.add_argument("--refresh-from-pdf", dest="pdf_path", type=Path)
    args = parser.parse_args()

    if not args.docx_path.exists():
        raise SystemExit(f"Input DOCX does not exist: {args.docx_path}")

    doc = Document(str(args.docx_path))

    if args.pdf_path is None:
        enhance_document(doc)
        validate_sections(doc)
        doc.save(str(args.docx_path))
        print("Enhanced thesis DOCX with judge-feedback scaffolding.")
        return 0

    if not args.pdf_path.exists():
        raise SystemExit(f"PDF for refresh does not exist: {args.pdf_path}")

    page_map = build_page_map(doc, args.pdf_path)
    rebuild_front_lists(doc, page_map=page_map)
    validate_sections(doc)
    doc.save(str(args.docx_path))
    print("Refreshed manual front-matter page numbers from exported PDF.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
