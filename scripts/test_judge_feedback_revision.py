from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path
import unittest

from docx import Document


SCRIPT_PATH = Path("/Users/kietnguyen/Documents/New project/scripts/strengthen_judge_feedback_docx.py")
SOURCE_DOCX = Path("/Users/kietnguyen/Downloads/latest-review-source.docx")


def _normalize(text: str) -> str:
    return " ".join(text.split())


def _run_revision(tmp_path: Path) -> Document:
    working_copy = tmp_path / "latest-review-source.docx"
    shutil.copy2(SOURCE_DOCX, working_copy)
    result = subprocess.run(
        ["python3", str(SCRIPT_PATH), str(working_copy)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr or result.stdout
    return Document(working_copy)


class JudgeFeedbackRevisionTest(unittest.TestCase):
    def test_adds_required_front_matter_and_toc_entries(self) -> None:
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as tmp_dir:
            doc = _run_revision(Path(tmp_dir))
        texts = [_normalize(p.text) for p in doc.paragraphs]

        tom_tat_idx = texts.index("TÓM TẮT")
        abstract_idx = texts.index("ABSTRACT")
        loi_cam_doan_idx = texts.index("LỜI CAM ĐOAN")
        danh_muc_hinh_idx = texts.index("DANH MỤC HÌNH")
        muc_luc_idx = texts.index("MỤC LỤC")

        self.assertLess(tom_tat_idx, abstract_idx)
        self.assertLess(abstract_idx, loi_cam_doan_idx)
        self.assertLess(danh_muc_hinh_idx, muc_luc_idx)

        tom_tat_body = [text for text in texts[tom_tat_idx + 1 : abstract_idx] if text]
        abstract_body = [text for text in texts[abstract_idx + 1 : loi_cam_doan_idx] if text]
        self.assertGreaterEqual(len(tom_tat_body), 2)
        self.assertGreaterEqual(len(abstract_body), 2)

        toc_slice = texts[muc_luc_idx + 1 : muc_luc_idx + 16]
        self.assertTrue(any("TÓM TẮT" in text for text in toc_slice))
        self.assertTrue(any("ABSTRACT" in text for text in toc_slice))
        self.assertTrue(any("DANH MỤC HÌNH" in text for text in toc_slice))

    def test_adds_honest_figure_placeholders_with_reserved_space(self) -> None:
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as tmp_dir:
            doc = _run_revision(Path(tmp_dir))
        texts = [_normalize(p.text) for p in doc.paragraphs]

        figure_captions = [text for text in texts if re.match(r"^Hình [45A]\.", text)]
        self.assertGreaterEqual(len(figure_captions), 6)
        self.assertTrue(any("kiến trúc tổng thể" in text.lower() for text in figure_captions))
        self.assertTrue(any("đặt lịch" in text.lower() for text in figure_captions))
        self.assertTrue(any("thanh toán" in text.lower() for text in figure_captions))
        self.assertTrue(any("tư vấn trực tuyến" in text.lower() for text in figure_captions))
        self.assertTrue(any("giao diện" in text.lower() for text in figure_captions))
        self.assertTrue(any("kiểm thử" in text.lower() or "dashboard" in text.lower() for text in figure_captions))

        placeholder_cells = [
            _normalize(cell.text)
            for table in doc.tables
            for row in table.rows
            for cell in row.cells
            if "[Khu vực dự kiến chèn hình" in cell.text
        ]
        self.assertGreaterEqual(len(placeholder_cells), 6)

    def test_strengthens_chapter_5_with_tables_and_rubric(self) -> None:
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as tmp_dir:
            doc = _run_revision(Path(tmp_dir))
        texts = [_normalize(p.text) for p in doc.paragraphs]

        self.assertIn("Ma trận tổng hợp bằng chứng kiểm thử theo mô-đun", texts)
        self.assertIn("Ma trận ca kiểm thử đại diện", texts)
        self.assertIn("Bảng tiêu chí diễn giải mức độ hoàn thiện", texts)
        self.assertIn("Bảng ghi nhận lỗi và rủi ro tích hợp đại diện", texts)

        self.assertGreaterEqual(len(doc.tables), 8)

    def test_expands_appendix_a_with_substantive_supporting_material(self) -> None:
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as tmp_dir:
            doc = _run_revision(Path(tmp_dir))
        texts = [_normalize(p.text) for p in doc.paragraphs]

        appendix_idx = texts.index("PHỤ LỤC A. TÓM TẮT CÁC THÀNH PHẦN CHÍNH")
        appendix_slice = texts[appendix_idx:]

        self.assertIn("Ma trận mô-đun giao diện theo vai trò", appendix_slice)
        self.assertIn("Ma trận dịch vụ và điểm tích hợp đại diện", appendix_slice)
        self.assertIn("Tóm tắt môi trường phát triển và kiểm thử", appendix_slice)
        self.assertIn("Danh mục bằng chứng nên bổ sung khi hoàn thiện bảo vệ", appendix_slice)

    def test_preserves_core_section_geometry(self) -> None:
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as tmp_dir:
            doc = _run_revision(Path(tmp_dir))

        self.assertEqual(len(doc.sections), 2)
        for section in doc.sections:
            self.assertEqual(round(section.top_margin.cm, 1), 3.5)
            self.assertEqual(round(section.bottom_margin.cm, 1), 3.0)
            self.assertEqual(round(section.left_margin.cm, 1), 3.5)
            self.assertEqual(round(section.right_margin.cm, 1), 2.0)


if __name__ == "__main__":
    unittest.main()
