import sys
import unittest
from pathlib import Path

from docx import Document

sys.path.insert(0, str(Path(__file__).resolve().parent))

import finalize_thesis_submission as thesis


class FinalizeThesisSubmissionTests(unittest.TestCase):
    def test_normalize_back_matter_promotes_chapter_and_reorders_sections(self):
        document = Document()
        document.add_paragraph("Mở đầu giả lập")
        chapter_six = document.add_paragraph("CHƯƠNG 6. KẾT LUẬN VÀ KIẾN NGHỊ")
        document.add_paragraph("6.1. Kết luận")
        refs_heading = document.add_paragraph("TÀI LIỆU THAM KHẢO")
        document.add_paragraph("[1] Z. Reference")
        appendix_heading = document.add_paragraph("PHỤ LỤC A. TÓM TẮT CÁC THÀNH PHẦN CHÍNH")
        document.add_paragraph("A.1. Nội dung phụ lục")

        thesis.ensure_styles(document)
        thesis.normalize_back_matter_structure(document)

        chapter_six_after = next(
            paragraph for paragraph in document.paragraphs if paragraph.text == "CHƯƠNG 6. KẾT LUẬN VÀ KIẾN NGHỊ"
        )
        refs_index = next(
            index for index, paragraph in enumerate(document.paragraphs) if paragraph.text == "TÀI LIỆU THAM KHẢO"
        )
        appendix_index = next(
            index
            for index, paragraph in enumerate(document.paragraphs)
            if paragraph.text == "PHỤ LỤC A. TÓM TẮT CÁC THÀNH PHẦN CHÍNH"
        )

        self.assertEqual(chapter_six_after.style.name, "Heading 1")
        self.assertTrue(chapter_six_after.paragraph_format.page_break_before)
        self.assertLess(refs_index, appendix_index)
        self.assertTrue(document.paragraphs[refs_index].paragraph_format.page_break_before)
        self.assertTrue(document.paragraphs[appendix_index].paragraph_format.page_break_before)

    def test_bibliography_range_stops_before_appendix(self):
        document = Document()
        document.add_paragraph("Nội dung thân bài")
        document.add_paragraph("TÀI LIỆU THAM KHẢO")
        document.add_paragraph("[1] A. Reference")
        document.add_paragraph("[2] B. Reference")
        document.add_paragraph("PHỤ LỤC A. TÓM TẮT CÁC THÀNH PHẦN CHÍNH")
        document.add_paragraph("A.1. Nội dung phụ lục")

        start, end = thesis.bibliography_range(document)

        self.assertEqual(start, 1)
        self.assertEqual(end, 4)

    def test_normalize_back_matter_ignores_appendix_line_inside_toc(self):
        document = Document()
        document.add_paragraph("MỤC LỤC")
        document.add_paragraph("PHỤ LỤC A. TÓM TẮT CÁC THÀNH PHẦN CHÍNH 31")
        document.add_paragraph("CHƯƠNG 6. KẾT LUẬN VÀ KIẾN NGHỊ")
        document.add_paragraph("6.1. Kết luận")
        document.add_paragraph("PHỤ LỤC A. TÓM TẮT CÁC THÀNH PHẦN CHÍNH")
        document.add_paragraph("A.1. Nội dung phụ lục")
        document.add_paragraph("TÀI LIỆU THAM KHẢO")
        document.add_paragraph("[1] A. Reference")

        thesis.ensure_styles(document)
        thesis.normalize_back_matter_structure(document)

        references_index = next(
            index for index, paragraph in enumerate(document.paragraphs) if paragraph.text == "TÀI LIỆU THAM KHẢO"
        )
        appendix_index = next(
            index
            for index, paragraph in enumerate(document.paragraphs)
            if paragraph.text == "PHỤ LỤC A. TÓM TẮT CÁC THÀNH PHẦN CHÍNH"
        )

        self.assertGreater(references_index, 1)
        self.assertLess(references_index, appendix_index)

    def test_find_page_for_texts_uses_fallback_candidate(self):
        pages = [
            "trang đầu",
            "30CHƯƠNG 6. KẾT LUẬN VÀ KIẾN NGHN 6.1. Kết luận",
        ]

        page = thesis.find_page_for_texts(
            pages,
            ["CHƯƠNG 6. KẾT LUẬN VÀ KIẾN NGHỊ", "6.1. Kết luận"],
            start_page=1,
        )

        self.assertEqual(page, 2)

    def test_normalize_back_matter_demotes_appendix_subheadings(self):
        document = Document()
        document.add_paragraph("CHƯƠNG 6. KẾT LUẬN VÀ KIẾN NGHỊ")
        document.add_paragraph("6.1. Kết luận")
        document.add_paragraph("TÀI LIỆU THAM KHẢO")
        document.add_paragraph("[1] A. Reference")
        document.add_paragraph("PHỤ LỤC A. TÓM TẮT CÁC THÀNH PHẦN CHÍNH")
        appendix_subheading = document.add_paragraph("A.1. Nội dung phụ lục")

        thesis.ensure_styles(document)
        appendix_subheading.style = document.styles["Heading 1"]
        appendix_subheading.paragraph_format.page_break_before = True

        thesis.normalize_back_matter_structure(document)

        appendix_subheading_after = next(
            paragraph for paragraph in document.paragraphs if paragraph.text == "A.1. Nội dung phụ lục"
        )
        self.assertEqual(appendix_subheading_after.style.name, "Heading 2")
        self.assertFalse(appendix_subheading_after.paragraph_format.page_break_before)


if __name__ == "__main__":
    unittest.main()
