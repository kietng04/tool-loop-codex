import os
import stat
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path
from typing import List, Optional

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from PyPDF2 import PdfReader
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas


ROOT = Path("/Users/kietnguyen/Documents/New project")
SCRIPT = ROOT / "scripts" / "thesis_loop.sh"
DOCX_BRIDGE = ROOT / "scripts" / "docx_text_bridge.py"
MERGE_FRONT_MATTER = ROOT / "scripts" / "merge_front_matter.py"


def make_executable(path: Path, content: str) -> None:
    path.write_text(content, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


class ThesisLoopTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.workdir = Path(self.tmpdir.name)
        self.thesis = self.workdir / "thesis.md"
        self.thesis.write_text("# Chuong 1\n\nNoi dung ban dau.\n", encoding="utf-8")
        self.bin_dir = self.workdir / "bin"
        self.bin_dir.mkdir()
        self.log_dir = self.workdir / "logs"
        self.scripts_dir = self.workdir / "scripts"
        self.scripts_dir.mkdir()
        (self.scripts_dir / "export_thesis_pdf.py").write_text(
            textwrap.dedent(
                """\
                import sys
                from pathlib import Path

                input_path = Path(sys.argv[1])
                output_path = Path(sys.argv[2])
                output_path.parent.mkdir(parents=True, exist_ok=True)
                output_path.write_text("fake pdf from " + input_path.read_text(encoding="utf-8"), encoding="utf-8")
                print(output_path)
                """
            ),
            encoding="utf-8",
        )
        (self.scripts_dir / "docx_text_bridge.py").write_text(
            textwrap.dedent(
                """\
                import sys
                from pathlib import Path

                mode = sys.argv[1]
                input_path = Path(sys.argv[2])
                if mode == "extract":
                    output_path = Path(sys.argv[3])
                    output_path.parent.mkdir(parents=True, exist_ok=True)
                    output_path.write_text(input_path.read_text(encoding="utf-8"), encoding="utf-8")
                elif mode == "normalize":
                    text = input_path.read_text(encoding="utf-8")
                    if not text.endswith("\\n[NORMALIZED]\\n"):
                        input_path.write_text(text + "\\n[NORMALIZED]\\n", encoding="utf-8")
                else:
                    raise SystemExit(64)
                """
            ),
            encoding="utf-8",
        )
        (self.scripts_dir / "build_review_packet.py").write_text(
            textwrap.dedent(
                """\
                import sys
                from pathlib import Path

                source_path = Path(sys.argv[1])
                loop_no = sys.argv[2]
                output_path = Path(sys.argv[3])
                output_path.parent.mkdir(parents=True, exist_ok=True)
                output_path.write_text(
                    f"THESIS REVIEW PACKET\\nLoop: {loop_no}\\nSource: {source_path}\\n\\n"
                    + source_path.read_text(encoding="utf-8"),
                    encoding="utf-8",
                )
                """
            ),
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def run_loop(self, max_loops: int = 2, extra_args: Optional[List[str]] = None) -> subprocess.CompletedProcess[str]:
        env = os.environ.copy()
        env["PATH"] = f"{self.bin_dir}:{env['PATH']}"
        args = [
            str(SCRIPT),
            "--workspace",
            str(self.workdir),
            "--thesis-file",
            str(self.thesis),
            "--max-loops",
            str(max_loops),
        ]
        if extra_args:
            args.extend(extra_args)
        return subprocess.run(
            args,
            text=True,
            capture_output=True,
            env=env,
            check=False,
        )

    def test_creates_backup_and_stops_after_judge_passes(self) -> None:
        make_executable(
            self.bin_dir / "codex",
            textwrap.dedent(
                """\
                #!/bin/sh
                output=""
                workdir=""
                args="$*"
                stdin_content="$(cat)"
                while [ "$#" -gt 0 ]; do
                  case "$1" in
                    exec) shift ;;
                    -o|--output-last-message) output="$2"; shift 2 ;;
                    -C|--cd) workdir="$2"; shift 2 ;;
                    *) shift ;;
                  esac
                done
                state_dir="$workdir/.thesis-loop-state"
                mkdir -p "$state_dir"
                judge_count_file="$state_dir/judge-count"
                judge_count=0
                [ -f "$judge_count_file" ] && judge_count=$(cat "$judge_count_file")
                case "$args" in
                  *"[ROLE: JUDGE]"*)
                    judge_count=$((judge_count + 1))
                    echo "$judge_count" > "$judge_count_file"
                    if [ "$judge_count" -eq 1 ]; then
                      printf 'VERDICT: REVISE\n- Viet lai doan mo dau cho hoc thuat hon.\n' > "$output"
                    else
                      printf 'VERDICT: PASS\n- Ban thao dat yeu cau.\n' > "$output"
                    fi
                    ;;
                  *"[ROLE: WRITER]"*)
                    printf '\nDa duoc writer sua theo feedback.\n' >> "$workdir/thesis.md"
                    printf 'WRITER_STATUS: APPLIED\n' > "$output"
                    ;;
                  *)
                    printf 'UNEXPECTED\n' > "$output"
                    ;;
                esac
                """,
            ),
        )

        result = self.run_loop(max_loops=3, extra_args=["--judge-mode", "allow-pass"])

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("PASS", result.stdout)
        self.assertIn("writer sua", self.thesis.read_text(encoding="utf-8"))
        backups = list((self.workdir / ".thesis-loop" / "backups").glob("thesis.md.*.bak"))
        self.assertTrue(backups, "expected a backup to be created")

    def test_stops_immediately_when_judge_passes_on_first_round(self) -> None:
        make_executable(
            self.bin_dir / "codex",
            textwrap.dedent(
                """\
                #!/bin/sh
                output=""
                args="$*"
                while [ "$#" -gt 0 ]; do
                  case "$1" in
                    exec) shift ;;
                    -o|--output-last-message) output="$2"; shift 2 ;;
                    *) shift ;;
                  esac
                done
                case "$args" in
                  *"[ROLE: JUDGE]"*) printf 'VERDICT: PASS\n- Tot.\n' > "$output" ;;
                  *"[ROLE: WRITER]"*) printf 'writer should not run\n' >&2; exit 9 ;;
                esac
                """,
            ),
        )

        result = self.run_loop(max_loops=2, extra_args=["--judge-mode", "allow-pass"])

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("PASS", result.stdout)
        self.assertNotIn("writer sua", self.thesis.read_text(encoding="utf-8"))

    def test_returns_nonzero_when_max_loops_is_reached(self) -> None:
        make_executable(
            self.bin_dir / "codex",
            textwrap.dedent(
                """\
                #!/bin/sh
                output=""
                workdir=""
                args="$*"
                while [ "$#" -gt 0 ]; do
                  case "$1" in
                    exec) shift ;;
                    -o|--output-last-message) output="$2"; shift 2 ;;
                    -C|--cd) workdir="$2"; shift 2 ;;
                    *) shift ;;
                  esac
                done
                case "$args" in
                  *"[ROLE: JUDGE]"*) printf 'VERDICT: REVISE\n- Chua dat.\n' > "$output" ;;
                  *"[ROLE: WRITER]"*)
                    printf '\nLoop rewrite.\n' >> "$workdir/thesis.md"
                    printf 'WRITER_STATUS: APPLIED\n' > "$output"
                    ;;
                esac
                """,
            ),
        )

        result = self.run_loop(max_loops=2)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("MAX_LOOPS_REACHED", result.stdout)

    def test_default_mode_never_stops_on_pass(self) -> None:
        make_executable(
            self.bin_dir / "codex",
            textwrap.dedent(
                """\
                #!/bin/sh
                output=""
                workdir=""
                args="$*"
                while [ "$#" -gt 0 ]; do
                  case "$1" in
                    exec) shift ;;
                    -o|--output-last-message) output="$2"; shift 2 ;;
                    -C|--cd) workdir="$2"; shift 2 ;;
                    *) shift ;;
                  esac
                done
                case "$args" in
                  *"[ROLE: JUDGE]"*) printf 'VERDICT: PASS\n- Tot roi.\n' > "$output" ;;
                  *"[ROLE: WRITER]"*)
                    printf '\nWriter still revised.\n' >> "$workdir/thesis.md"
                    printf 'WRITER_STATUS: APPLIED\n' > "$output"
                    ;;
                esac
                """,
            ),
        )

        result = self.run_loop(max_loops=1)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("MAX_LOOPS_REACHED", result.stdout)
        self.assertIn("Writer still revised", self.thesis.read_text(encoding="utf-8"))

    def test_pdf_input_creates_editable_working_copy(self) -> None:
        pdf_file = self.workdir / "thesis.pdf"
        pdf_file.write_text("fake pdf bytes", encoding="utf-8")
        self.thesis = pdf_file

        make_executable(
            self.bin_dir / "pdftotext",
            textwrap.dedent(
                """\
                #!/bin/sh
                input="$1"
                output="$2"
                printf 'Noi dung trich tu %s\n' "$input" > "$output"
                """,
            ),
        )
        make_executable(
            self.bin_dir / "codex",
            textwrap.dedent(
                """\
                #!/bin/sh
                output=""
                workdir=""
                args="$*"
                while [ "$#" -gt 0 ]; do
                  case "$1" in
                    exec) shift ;;
                    -o|--output-last-message) output="$2"; shift 2 ;;
                    -C|--cd) workdir="$2"; shift 2 ;;
                    *) shift ;;
                  esac
                done
                working_file="$workdir/.thesis-loop/working/current-draft.md"
                case "$args" in
                  *"[ROLE: JUDGE]"*) printf 'VERDICT: REVISE\n- Chinh lai cau van.\n' > "$output" ;;
                  *"[ROLE: WRITER]"*)
                    printf '\nBan sua tren working copy.\n' >> "$working_file"
                    printf 'WRITER_STATUS: APPLIED\n' > "$output"
                    ;;
                esac
                """,
            ),
        )

        env = os.environ.copy()
        env["PATH"] = f"{self.bin_dir}:{env['PATH']}"

        result = subprocess.run(
            [
                str(SCRIPT),
                "--workspace",
                str(self.workdir),
                "--thesis-file",
                str(pdf_file),
                "--max-loops",
                "1",
            ],
            text=True,
            capture_output=True,
            env=env,
            check=False,
        )

        self.assertNotEqual(result.returncode, 0)
        working_copy = self.workdir / ".thesis-loop" / "working" / "thesis.extracted.md"
        self.assertTrue(working_copy.exists())
        self.assertIn("Ban sua tren working copy", working_copy.read_text(encoding="utf-8"))
        self.assertTrue((self.workdir / ".thesis-loop" / "working" / "current-draft.md").exists())

    def test_next_judge_round_targets_latest_revised_pdf(self) -> None:
        pdf_file = self.workdir / "thesis.pdf"
        pdf_file.write_text("fake pdf bytes", encoding="utf-8")
        self.thesis = pdf_file

        make_executable(
            self.bin_dir / "pdftotext",
            textwrap.dedent(
                """\
                #!/bin/sh
                input="$1"
                output="$2"
                printf 'Noi dung tu %s\n' "$input" > "$output"
                """
            ),
        )
        make_executable(
            self.bin_dir / "codex",
            textwrap.dedent(
                """\
                #!/bin/sh
                output=""
                workdir=""
                args="$*"
                while [ "$#" -gt 0 ]; do
                  case "$1" in
                    exec) shift ;;
                    -o|--output-last-message) output="$2"; shift 2 ;;
                    -C|--cd) workdir="$2"; shift 2 ;;
                    *) shift ;;
                  esac
                done
                state_dir="$workdir/.thesis-loop-state"
                mkdir -p "$state_dir"
                judge_count_file="$state_dir/judge-count"
                judge_count=0
                [ -f "$judge_count_file" ] && judge_count=$(cat "$judge_count_file")
                case "$args" in
                  *"[ROLE: JUDGE]"*)
                    judge_count=$((judge_count + 1))
                    echo "$judge_count" > "$judge_count_file"
                    printf '%s\n' "$args" >> "$state_dir/judge-prompts.log"
                    if [ "$judge_count" -eq 1 ]; then
                      printf 'VERDICT: REVISE\n- Sua tiep.\n' > "$output"
                    else
                      case "$args" in
                        *"revised-loop-1.pdf"*) printf 'VERDICT: PASS\n- Dat.\n' > "$output" ;;
                        *) printf 'VERDICT: REVISE\n- Wrong review target.\n' > "$output" ;;
                      esac
                    fi
                    ;;
                  *"[ROLE: WRITER]"*)
                    printf '\nDa sua xong loop writer.\n' >> "$workdir/.thesis-loop/working/current-draft.md"
                    printf 'WRITER_STATUS: APPLIED\n' > "$output"
                    ;;
                esac
                """
            ),
        )

        env = os.environ.copy()
        env["PATH"] = f"{self.bin_dir}:{env['PATH']}"
        result = subprocess.run(
            [
                str(SCRIPT),
                "--workspace",
                str(self.workdir),
                "--thesis-file",
                str(pdf_file),
                "--max-loops",
                "2",
                "--judge-mode",
                "allow-pass",
            ],
            text=True,
            capture_output=True,
            env=env,
            check=False,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.workdir / ".thesis-loop" / "output" / "thesis.revised-loop-1.pdf").exists())
        prompts = (self.workdir / ".thesis-loop-state" / "judge-prompts.log").read_text(encoding="utf-8")
        self.assertIn("thesis.revised-loop-1.pdf", prompts)

    def test_docx_input_refreshes_context_and_exports_pdf(self) -> None:
        docx_file = self.workdir / "thesis.docx"
        docx_file.write_bytes(b"PK\x03\x04fake-docx-binary")
        self.thesis = docx_file

        make_executable(
            self.bin_dir / "codex",
            textwrap.dedent(
                """\
                #!/bin/sh
                output=""
                workdir=""
                args="$*"
                while [ "$#" -gt 0 ]; do
                  case "$1" in
                    exec) shift ;;
                    -o|--output-last-message) output="$2"; shift 2 ;;
                    -C|--cd) workdir="$2"; shift 2 ;;
                    *) shift ;;
                  esac
                done
                case "$args" in
                  *"[ROLE: JUDGE]"*)
                    printf 'VERDICT: REVISE\n- Chinh lai van phong.\n' > "$output"
                    ;;
                  *"[ROLE: WRITER]"*)
                    printf '\nDa sua truc tiep tren docx.\n' >> "$workdir/thesis.docx"
                    printf 'WRITER_STATUS: APPLIED\n' > "$output"
                    ;;
                esac
                """
            ),
        )

        result = self.run_loop(max_loops=1)

        self.assertNotEqual(result.returncode, 0)
        current_draft = self.workdir / ".thesis-loop" / "working" / "current-draft.md"
        self.assertTrue(current_draft.exists())
        self.assertNotEqual(current_draft.resolve(), docx_file.resolve())
        self.assertIn("Da sua truc tiep tren docx", current_draft.read_text(encoding="utf-8"))
        self.assertIn("[NORMALIZED]", docx_file.read_text(encoding="utf-8"))
        self.assertTrue((self.workdir / ".thesis-loop" / "output" / "thesis.revised-loop-1.pdf").exists())

    def test_judge_reads_review_packet_instead_of_pdf(self) -> None:
        pdf_file = self.workdir / "thesis.pdf"
        pdf_file.write_text("fake pdf bytes", encoding="utf-8")
        self.thesis = pdf_file

        make_executable(
            self.bin_dir / "pdftotext",
            textwrap.dedent(
                """\
                #!/bin/sh
                output="$2"
                printf 'Dong 1\\nDong 2\\n' > "$output"
                """
            ),
        )
        make_executable(
            self.bin_dir / "codex",
            textwrap.dedent(
                """\
                #!/bin/sh
                output=""
                workdir=""
                args="$*"
                while [ "$#" -gt 0 ]; do
                  case "$1" in
                    exec) shift ;;
                    -o|--output-last-message) output="$2"; shift 2 ;;
                    -C|--cd) workdir="$2"; shift 2 ;;
                    *) shift ;;
                  esac
                done
                case "$args" in
                  *"[ROLE: JUDGE]"*)
                    printf '%s\\n' "$args" > "$workdir/judge-args.log"
                    printf 'VERDICT: REVISE\\n- Sua tiep.\\n' > "$output"
                    ;;
                  *"[ROLE: WRITER]"*) printf 'WRITER_STATUS: APPLIED\\n' > "$output" ;;
                esac
                """
            ),
        )

        result = self.run_loop(max_loops=1)

        self.assertNotEqual(result.returncode, 0)
        judge_args = (self.workdir / "judge-args.log").read_text(encoding="utf-8")
        self.assertIn("review-packet-loop-1.md", judge_args)
        self.assertIn("Do not open the PDF", judge_args)

    def test_writer_prompt_forbids_planning_files(self) -> None:
        make_executable(
            self.bin_dir / "codex",
            textwrap.dedent(
                """\
                #!/bin/sh
                output=""
                workdir=""
                args="$*"
                while [ "$#" -gt 0 ]; do
                  case "$1" in
                    exec) shift ;;
                    -o|--output-last-message) output="$2"; shift 2 ;;
                    -C|--cd) workdir="$2"; shift 2 ;;
                    *) shift ;;
                  esac
                done
                case "$args" in
                  *"[ROLE: JUDGE]"*)
                    printf 'VERDICT: REVISE\\n- Sua tiep.\\n' > "$output"
                    ;;
                  *"[ROLE: WRITER]"*)
                    printf '%s\\n' "$args" > "$workdir/writer-args.log"
                    printf 'WRITER_STATUS: APPLIED\\n' > "$output"
                    ;;
                esac
                """
            ),
        )

        result = self.run_loop(max_loops=1)

        self.assertNotEqual(result.returncode, 0)
        writer_args = (self.workdir / "writer-args.log").read_text(encoding="utf-8")
        self.assertIn("Do not create planning files", writer_args)
        self.assertIn("Edit the target directly now", writer_args)

    def test_judge_receives_rendered_page_images_for_format_review(self) -> None:
        docx_file = self.workdir / "thesis.docx"
        docx_file.write_text("Noi dung Word ban dau.\n", encoding="utf-8")
        self.thesis = docx_file

        make_executable(
            self.bin_dir / "pdftoppm",
            textwrap.dedent(
                """\
                #!/bin/sh
                eval "prefix=\${$#}"
                printf 'fake image' > "${prefix}-1.png"
                printf 'fake image' > "${prefix}-2.png"
                """
            ),
        )
        make_executable(
            self.bin_dir / "pdfinfo",
            textwrap.dedent(
                """\
                #!/bin/sh
                printf 'Pages:           12\n'
                """
            ),
        )
        make_executable(
            self.bin_dir / "codex",
            textwrap.dedent(
                """\
                #!/bin/sh
                output=""
                workdir=""
                args="$*"
                while [ "$#" -gt 0 ]; do
                  case "$1" in
                    exec) shift ;;
                    -o|--output-last-message) output="$2"; shift 2 ;;
                    -C|--cd) workdir="$2"; shift 2 ;;
                    *) shift ;;
                  esac
                done
                payload="$args
$stdin_content"
                case "$payload" in
                  *"[ROLE: JUDGE]"*)
                    printf '%s\n' "$payload" > "$workdir/judge-images-args.log"
                    printf 'VERDICT: REVISE\n- Sua tiep.\n' > "$output"
                    ;;
                  *"[ROLE: WRITER]"*)
                    printf 'WRITER_STATUS: APPLIED\n' > "$output"
                    ;;
                esac
                """
            ),
        )

        result = self.run_loop(max_loops=1)

        self.assertNotEqual(result.returncode, 0)
        image_list = (self.workdir / ".thesis-loop" / "working" / "judge-images-loop-1.txt").read_text(encoding="utf-8")
        self.assertIn("loop-1-page-1-1.png", image_list)

    def test_judge_accepts_padded_pdftoppm_image_names(self) -> None:
        docx_file = self.workdir / "thesis.docx"
        docx_file.write_text("Noi dung Word ban dau.\n", encoding="utf-8")
        self.thesis = docx_file

        make_executable(
            self.bin_dir / "pdftoppm",
            textwrap.dedent(
                """\
                #!/bin/sh
                eval "prefix=\${$#}"
                printf 'fake image' > "${prefix}-01.png"
                """
            ),
        )
        make_executable(
            self.bin_dir / "pdfinfo",
            textwrap.dedent(
                """\
                #!/bin/sh
                printf 'Pages:           1\n'
                """
            ),
        )
        make_executable(
            self.bin_dir / "codex",
            textwrap.dedent(
                """\
                #!/bin/sh
                output=""
                workdir=""
                args="$*"
                stdin_content="$(cat)"
                while [ "$#" -gt 0 ]; do
                  case "$1" in
                    exec) shift ;;
                    -o|--output-last-message) output="$2"; shift 2 ;;
                    -C|--cd) workdir="$2"; shift 2 ;;
                    *) shift ;;
                  esac
                done
                payload="$args
$stdin_content"
                case "$payload" in
                  *"[ROLE: JUDGE]"*)
                    printf '%s\n' "$payload" > "$workdir/judge-padded-images-args.log"
                    printf 'VERDICT: REVISE\n- Sua tiep.\n' > "$output"
                    ;;
                  *"[ROLE: WRITER]"*)
                    printf 'WRITER_STATUS: APPLIED\n' > "$output"
                    ;;
                esac
                """
            ),
        )

        result = self.run_loop(max_loops=1)

        self.assertNotEqual(result.returncode, 0)
        judge_args = (self.workdir / "judge-padded-images-args.log").read_text(encoding="utf-8")
        self.assertIn("loop-1-page-1-01.png", judge_args)

    def test_prompts_include_format_and_terminology_rules(self) -> None:
        docx_file = self.workdir / "thesis.docx"
        docx_file.write_text("Noi dung Word ban dau.\n", encoding="utf-8")
        self.thesis = docx_file

        make_executable(
            self.bin_dir / "codex",
            textwrap.dedent(
                """\
                #!/bin/sh
                output=""
                workdir=""
                args="$*"
                while [ "$#" -gt 0 ]; do
                  case "$1" in
                    exec) shift ;;
                    -o|--output-last-message) output="$2"; shift 2 ;;
                    -C|--cd) workdir="$2"; shift 2 ;;
                    *) shift ;;
                  esac
                done
                case "$args" in
                  *"[ROLE: JUDGE]"*)
                    printf '%s\\n' "$args" > "$workdir/judge-format-args.log"
                    printf 'VERDICT: REVISE\\n- Sua tiep.\\n' > "$output"
                    ;;
                  *"[ROLE: WRITER]"*)
                    printf '%s\\n' "$args" > "$workdir/writer-format-args.log"
                    printf 'WRITER_STATUS: APPLIED\\n' > "$output"
                    ;;
                esac
                """
            ),
        )

        result = self.run_loop(max_loops=1)

        self.assertNotEqual(result.returncode, 0)
        judge_args = (self.workdir / "judge-format-args.log").read_text(encoding="utf-8")
        writer_args = (self.workdir / "writer-format-args.log").read_text(encoding="utf-8")
        self.assertIn("page numbers", judge_args)
        self.assertIn("bottom-right", judge_args)
        self.assertIn("current page number only", judge_args)
        self.assertIn("chapter title alignment", judge_args)
        self.assertIn("English (Vietnamese)", judge_args)
        self.assertIn("Definition of good", judge_args)
        self.assertIn("best version to submit and defend before the committee", judge_args)
        self.assertIn("bottom-right footer", writer_args)
        self.assertIn("current page number only", writer_args)
        self.assertIn("English (Vietnamese)", writer_args)
        self.assertIn("Center chapter headings", writer_args)
        self.assertIn("Definition of good", writer_args)
        self.assertIn("best version to submit and defend before the committee", writer_args)


class DocxBridgeTests(unittest.TestCase):
    def test_normalize_sets_right_aligned_footer_and_centers_chapter_heading(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            docx_path = Path(tmp) / "sample.docx"
            document = Document()
            chapter = document.add_paragraph("Chương 1. MỞ ĐẦU")
            chapter.style = document.styles["Heading 1"]
            section = document.sections[0]
            footer = section.footer.paragraphs[0]
            footer.text = "Trang 1 / 35"
            document.save(str(docx_path))

            result = subprocess.run(
                ["python3", str(DOCX_BRIDGE), "normalize", str(docx_path)],
                text=True,
                capture_output=True,
                check=False,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            normalized = Document(str(docx_path))
            self.assertEqual(
                normalized.sections[0].footer.paragraphs[0].alignment,
                WD_ALIGN_PARAGRAPH.RIGHT,
            )
            self.assertEqual(normalized.sections[0].footer.paragraphs[0].text, "")
            self.assertEqual(
                normalized.paragraphs[0].alignment,
                WD_ALIGN_PARAGRAPH.CENTER,
            )
            self.assertEqual(normalized.styles["Heading 1"].font.name, "Times New Roman")


class MergeFrontMatterTests(unittest.TestCase):
    def write_pdf(self, path: Path, pages: list[str]) -> None:
        c = canvas.Canvas(str(path), pagesize=A4)
        for text in pages:
            c.drawString(72, 800, text)
            c.showPage()
        c.save()

    def test_merge_ignores_toc_mentions_of_chapter_one(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmpdir = Path(tmp)
            template = tmpdir / "template.pdf"
            source = tmpdir / "source.pdf"
            output = tmpdir / "merged.pdf"

            self.write_pdf(
                template,
                [
                    "BIA",
                    "MUC LUC CHUONG 1 MO DAU .... 1",
                    "DANH MUC HINH",
                    "CHUONG 1 MO DAU Noi dung than bai mau",
                ],
            )
            self.write_pdf(
                source,
                [
                    "BIA XAU",
                    "MUC LUC CHUONG 1 MO DAU .... 1",
                    "CHUONG 1 MO DAU Noi dung moi",
                    "Trang tiep theo",
                ],
            )

            result = subprocess.run(
                ["python3", str(MERGE_FRONT_MATTER), str(template), str(source), str(output)],
                text=True,
                capture_output=True,
                check=False,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            reader = PdfReader(str(output))
            texts = [(page.extract_text() or "") for page in reader.pages]
            self.assertIn("BIA", texts[0])
            self.assertIn("MUC LUC", texts[1])
            self.assertIn("DANH MUC HINH", texts[2])
            self.assertIn("Noi dung moi", texts[3])


if __name__ == "__main__":
    unittest.main()
