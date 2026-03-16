import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from kltn_tailieu_downloader import extract_document_detail, slugify_filename  # noqa: E402


class ExtractDocumentDetailTests(unittest.TestCase):
    def test_treats_resolved_integers_as_values_not_followup_references(self):
        html = """
        <html>
          <body>
            <script type="application/json" data-nuxt-data="nuxt-app" data-ssr="true" id="__NUXT_DATA__">
              [["ShallowReactive",1],{"document-demo-doc-2946301":2},{"code":5,"document":3,"sample":10},{"document_id":4,"document_title":6,"document_numpage":7},2946301,8,"Khoa luan tot nghiep Demo moi",78,"should-not-be-used",1,"https://cdn.tailieu.vn/files/samples/2026/demo/sample_2946301.pdf"]
            </script>
          </body>
        </html>
        """

        detail = extract_document_detail(html)

        self.assertEqual(detail["code"], 8)
        self.assertEqual(detail["document"]["document_id"], 2946301)
        self.assertEqual(detail["sample"], "https://cdn.tailieu.vn/files/samples/2026/demo/sample_2946301.pdf")

    def test_extracts_sample_and_document_fields_from_nuxt_payload(self):
        html = """
        <html>
          <body>
            <script type="application/json" data-nuxt-data="nuxt-app" data-ssr="true" id="__NUXT_DATA__">
              [["ShallowReactive",1],{"document-demo-doc-12345":2},{"sample":3,"document":4,"ishasHtml":8},"https://cdn.tailieu.vn/files/samples/2026/demo/sample_12345.pdf",{"document_id":5,"document_title":6,"document_numpage":7},12345,"Khoa luan tot nghiep Demo",80,true]
            </script>
          </body>
        </html>
        """

        detail = extract_document_detail(html)

        self.assertEqual(detail["document"]["document_id"], 12345)
        self.assertEqual(detail["document"]["document_title"], "Khoa luan tot nghiep Demo")
        self.assertEqual(detail["document"]["document_numpage"], 80)
        self.assertEqual(
            detail["sample"],
            "https://cdn.tailieu.vn/files/samples/2026/demo/sample_12345.pdf",
        )


class SlugifyFilenameTests(unittest.TestCase):
    def test_slugifies_title_to_ascii_and_appends_document_id(self):
        filename = slugify_filename(
            "Khóa luận tốt nghiệp: Phân tích hành vi tiêu dùng",
            2946301,
        )

        self.assertEqual(
            filename,
            "khoa-luan-tot-nghiep-phan-tich-hanh-vi-tieu-dung-2946301.pdf",
        )


if __name__ == "__main__":
    unittest.main()
