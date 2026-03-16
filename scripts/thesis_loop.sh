#!/bin/sh

set -eu

usage() {
  cat <<'EOF'
Usage: thesis_loop.sh --workspace DIR --thesis-file FILE [--max-loops N]

Runs an aggressive thesis revision loop with two Codex CLI roles:
- judge: reviews formatting, academic tone, and human-like writing quality
- writer: edits the thesis file directly to address judge feedback
- for PDF inputs, the script extracts text into an editable Markdown working copy
EOF
}

WORKSPACE=""
THESIS_FILE=""
MAX_LOOPS=3
JUDGE_MODE="always-revise"

while [ "$#" -gt 0 ]; do
  case "$1" in
    --workspace)
      WORKSPACE="$2"
      shift 2
      ;;
    --thesis-file)
      THESIS_FILE="$2"
      shift 2
      ;;
    --max-loops)
      MAX_LOOPS="$2"
      shift 2
      ;;
    --judge-mode)
      JUDGE_MODE="$2"
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown argument: $1" >&2
      usage >&2
      exit 64
      ;;
  esac
done

if [ -z "$WORKSPACE" ] || [ -z "$THESIS_FILE" ]; then
  usage >&2
  exit 64
fi

if ! command -v codex >/dev/null 2>&1; then
  echo "codex CLI is required but was not found in PATH" >&2
  exit 127
fi

if [ ! -d "$WORKSPACE" ]; then
  echo "Workspace does not exist: $WORKSPACE" >&2
  exit 66
fi

if [ ! -f "$THESIS_FILE" ]; then
  echo "Thesis file does not exist: $THESIS_FILE" >&2
  exit 66
fi

case "$JUDGE_MODE" in
  always-revise|allow-pass) ;;
  *)
    echo "Unsupported judge mode: $JUDGE_MODE" >&2
    exit 64
    ;;
esac

LOOP_ROOT="$WORKSPACE/.thesis-loop"
BACKUP_DIR="$LOOP_ROOT/backups"
PROMPT_DIR="$LOOP_ROOT/prompts"
LOG_DIR="$LOOP_ROOT/logs"
FEEDBACK_DIR="$LOOP_ROOT/feedback"
WORKING_DIR="$LOOP_ROOT/working"
PROMPT_TARGET="$WORKING_DIR/current-draft.md"
OUTPUT_DIR="$LOOP_ROOT/output"
DOCX_BRIDGE="$WORKSPACE/scripts/docx_text_bridge.py"
REVIEW_PACKET_BUILDER="$WORKSPACE/scripts/build_review_packet.py"
JUDGE_IMAGE_DIR="$WORKING_DIR/judge-images"
MERGE_FRONT_MATTER="$WORKSPACE/scripts/merge_front_matter.py"
FRONT_MATTER_TEMPLATE="${THESIS_FRONT_MATTER_TEMPLATE:-/Users/kietnguyen/Downloads/clinic-booking-kltn-local (4).pdf}"

mkdir -p "$BACKUP_DIR" "$PROMPT_DIR" "$LOG_DIR" "$FEEDBACK_DIR" "$WORKING_DIR" "$OUTPUT_DIR" "$JUDGE_IMAGE_DIR"

THESIS_BASENAME=$(basename "$THESIS_FILE")
THESIS_STEM="${THESIS_BASENAME%.*}"
TIMESTAMP=$(date +"%Y%m%d-%H%M%S")
BACKUP_FILE="$BACKUP_DIR/$THESIS_BASENAME.$TIMESTAMP.bak"
cp "$THESIS_FILE" "$BACKUP_FILE"

EDIT_TARGET="$THESIS_FILE"
READ_TARGET="$EDIT_TARGET"
LATEST_REVIEW_TARGET="$THESIS_FILE"
case "$THESIS_FILE" in
  *.pdf|*.PDF)
    if command -v pdftotext >/dev/null 2>&1; then
      READ_TARGET="$WORKING_DIR/$(basename "$THESIS_FILE" .pdf).extracted.md"
      pdftotext "$THESIS_FILE" "$READ_TARGET"
    else
      echo "pdftotext is required for PDF inputs" >&2
      exit 69
    fi
    ;;
  *.docx|*.DOCX)
    if ! command -v python3 >/dev/null 2>&1; then
      echo "python3 is required for DOCX inputs" >&2
      exit 69
    fi
    if [ ! -f "$DOCX_BRIDGE" ]; then
      echo "DOCX bridge helper not found: $DOCX_BRIDGE" >&2
      exit 66
    fi
    READ_TARGET="$WORKING_DIR/$THESIS_STEM.extracted.md"
    python3 "$DOCX_BRIDGE" extract "$THESIS_FILE" "$READ_TARGET"
    initial_pdf="$OUTPUT_DIR/$THESIS_STEM.review-source.pdf"
    python3 "$WORKSPACE/scripts/export_thesis_pdf.py" "$THESIS_FILE" "$initial_pdf" >>"$LOG_DIR/export.log" 2>&1 || true
    if [ -f "$initial_pdf" ]; then
      LATEST_REVIEW_TARGET="$initial_pdf"
    fi
    ;;
esac

rm -f "$PROMPT_TARGET"
ln -s "$READ_TARGET" "$PROMPT_TARGET"

run_codex_prompt() {
  role="$1"
  loop_no="$2"
  prompt_text="$3"
  output_file="$4"
  log_file="$5"
  image_list_file="${6:-}"

  set -- codex exec \
    --skip-git-repo-check \
    --dangerously-bypass-approvals-and-sandbox \
    -m gpt-5.4 \
    -C "$WORKSPACE" \
    -o "$output_file"

  if [ -n "$image_list_file" ] && [ -s "$image_list_file" ]; then
    while IFS= read -r image_path; do
      [ -n "$image_path" ] || continue
      set -- "$@" -i "$image_path"
    done < "$image_list_file"
    set -- "$@" -
    printf '%s\n' "$prompt_text" | "$@" >"$log_file" 2>&1
  else
    set -- "$@" "$prompt_text"
    "$@" >"$log_file" 2>&1
  fi

  printf '\n==== %s LOOP %s OUTPUT ====\n' "$role" "$loop_no" >>"$log_file"
  cat "$output_file" >>"$log_file"
}

build_review_packet() {
  loop_no="$1"
  review_packet="$WORKING_DIR/review-packet-loop-$loop_no.md"

  if ! command -v python3 >/dev/null 2>&1; then
    echo "python3 is required to build judge review packets" >&2
    exit 69
  fi
  if [ ! -f "$REVIEW_PACKET_BUILDER" ]; then
    echo "Review packet builder not found: $REVIEW_PACKET_BUILDER" >&2
    exit 66
  fi

  python3 "$REVIEW_PACKET_BUILDER" "$READ_TARGET" "$loop_no" "$review_packet"
  printf '%s' "$review_packet"
}

render_judge_images() {
  loop_no="$1"
  pdf_path="$2"
  image_list_file="$WORKING_DIR/judge-images-loop-$loop_no.txt"
  : > "$image_list_file"

  if [ ! -f "$pdf_path" ] || ! command -v pdftoppm >/dev/null 2>&1; then
    printf '%s' "$image_list_file"
    return 0
  fi

  total_pages=1
  if command -v pdfinfo >/dev/null 2>&1; then
    total_pages=$(pdfinfo "$pdf_path" 2>/dev/null | awk '/^Pages:/ {print $2; exit}')
  fi
  [ -n "${total_pages:-}" ] || total_pages=1

  pages="1"
  if [ "$total_pages" -ge 2 ]; then
    pages="$pages 2"
  fi
  if [ "$total_pages" -ge 3 ]; then
    pages="$pages $total_pages"
  fi

  seen_pages=""
  for page_no in $pages; do
    case " $seen_pages " in
      *" $page_no "*) continue ;;
    esac
    seen_pages="$seen_pages $page_no"
    prefix="$JUDGE_IMAGE_DIR/loop-$loop_no-page-$page_no"
    pdftoppm -f "$page_no" -l "$page_no" -png "$pdf_path" "$prefix" >/dev/null 2>&1 || continue
    for generated_image in "$prefix"-*.png; do
      [ -f "$generated_image" ] || continue
      printf '%s\n' "$generated_image" >> "$image_list_file"
      break
    done
  done

  printf '%s' "$image_list_file"
}

postprocess_review_pdf() {
  pdf_path="$1"
  loop_label="$2"
  processed_pdf="$pdf_path"

  if [ -f "$FRONT_MATTER_TEMPLATE" ] && [ -f "$MERGE_FRONT_MATTER" ] && command -v python3 >/dev/null 2>&1; then
    processed_pdf="$OUTPUT_DIR/$THESIS_STEM.review-$loop_label.pdf"
    python3 "$MERGE_FRONT_MATTER" "$FRONT_MATTER_TEMPLATE" "$pdf_path" "$processed_pdf" >>"$LOG_DIR/export.log" 2>&1 || processed_pdf="$pdf_path"
  fi

  printf '%s' "$processed_pdf"
}

export_pdf_if_possible() {
  export_target="$1"
  loop_no="$2"
  output_pdf="$OUTPUT_DIR/$THESIS_STEM.revised-loop-$loop_no.pdf"

  case "$THESIS_FILE" in
    *.docx|*.DOCX)
      if command -v python3 >/dev/null 2>&1; then
        python3 "$WORKSPACE/scripts/export_thesis_pdf.py" "$export_target" "$output_pdf" >>"$LOG_DIR/export.log" 2>&1
        printf '%s' "$output_pdf"
      fi
      ;;
    *.pdf|*.PDF)
      if command -v python3 >/dev/null 2>&1; then
        python3 "$WORKSPACE/scripts/export_thesis_pdf.py" "$export_target" "$output_pdf" >>"$LOG_DIR/export.log" 2>&1
        printf '%s' "$output_pdf"
      fi
      ;;
  esac
}

case "$THESIS_FILE" in
  *.docx|*.DOCX)
    if [ -f "$LATEST_REVIEW_TARGET" ]; then
      LATEST_REVIEW_TARGET=$(postprocess_review_pdf "$LATEST_REVIEW_TARGET" "source")
    fi
    ;;
esac

loop_no=1
while [ "$loop_no" -le "$MAX_LOOPS" ]; do
  judge_output="$FEEDBACK_DIR/judge-loop-$loop_no.md"
  judge_log="$LOG_DIR/judge-loop-$loop_no.log"
  writer_output="$FEEDBACK_DIR/writer-loop-$loop_no.md"
  writer_log="$LOG_DIR/writer-loop-$loop_no.log"
  review_packet=$(build_review_packet "$loop_no")
  judge_images=$(render_judge_images "$loop_no" "$LATEST_REVIEW_TARGET")

  judge_prompt=$(cat <<EOF
[ROLE: JUDGE]
You are a brutally strict undergraduate thesis judge for a Vietnamese graduation thesis.
Primary review source: $review_packet
Editable full draft context: $PROMPT_TARGET
Latest exported PDF artifact: $LATEST_REVIEW_TARGET

Definition of good:
- A good thesis is the best version to submit and defend before the committee, not the most technical-sounding version and not the version with the most code detail.
- Better means balancing five things well:
  1. True thesis quality: academic tone, serious vocabulary, and no repo walkthrough voice.
  2. Clear focus on the thesis topic: objectives, scope, contributions, and evaluation must align.
  3. Clean structure and logic: chapters, table of contents, lists of figures/tables, appendix, references, and page layout must feel edited and final.
  4. Sufficient technical depth without becoming developer-centric: use correct terminology and enough technical evidence, but do not overload the body with file/class/test details.
  5. Safe against strict judges: avoid overclaiming, immature phrasing, self-praise, or rough draft traces.
- Good does not mean using the most English, the most code detail, the most tech-looking prose, or showing off the most modules.

Your job:
- Check academic formatting consistency
- Check academic tone and vocabulary
- Check whether wording sounds human, natural, and scholarly
- Check coherence, redundancy, grammar, and weak phrasing
- Check that page numbers sit at the bottom-right footer where appropriate, using the current page number only
- Check chapter title alignment, especially major "Chuong/Chương" headings that should be centered
- Check specialized terminology is introduced consistently in the form English (Vietnamese) on first clear mention when useful
- Prefer concrete feedback that a writer can fix in one pass
- Default policy for this loop: always provide revision feedback, even when the draft is already strong
- Review from the packet first and keep the pass focused on the highest-signal issues
- Do not open the PDF unless the packet is missing or clearly insufficient
- Use the attached page screenshots to inspect layout, spacing, margins, headings, and table formatting
- You must actively inspect the attached page screenshots like a visual reviewer, not just mention them superficially
- Call out screenshot-visible issues such as misalignment, ugly spacing, broken tables, header/footer problems, and page-number placement when present

Return exactly:
VERDICT: PASS
or
VERDICT: REVISE

Then provide a short bullet list of required fixes.
EOF
)

  run_codex_prompt "judge" "$loop_no" "$judge_prompt" "$judge_output" "$judge_log" "$judge_images"

  if [ "$JUDGE_MODE" = "allow-pass" ] && grep -q "VERDICT: PASS" "$judge_output"; then
    if [ "$loop_no" -gt 1 ] && [ -f "$OUTPUT_DIR/$THESIS_STEM.revised-loop-$((loop_no - 1)).pdf" ]; then
      echo "Latest revised PDF: $OUTPUT_DIR/$THESIS_STEM.revised-loop-$((loop_no - 1)).pdf"
    fi
    echo "PASS: judge approved on loop $loop_no"
    echo "Backup: $BACKUP_FILE"
    echo "Latest judge report: $judge_output"
    exit 0
  fi

  judge_feedback=$(cat "$judge_output")

  writer_prompt=$(cat <<EOF
[ROLE: WRITER]
You are the thesis writer.
Primary edit target: $EDIT_TARGET
Readable thesis context: $PROMPT_TARGET

Goal:
- Apply every valid item from the judge feedback below
- Preserve the original meaning and structure unless needed for quality
- Make the writing more academic, human-like, and natural in Vietnamese
- Improve formatting consistency if needed
- Do not invent citations or data

Definition of good:
- A good thesis is the best version to submit and defend before the committee, not the most technical-sounding version and not the version with the most code detail.
- Better means balancing five things well:
  1. True thesis quality: academic tone, serious vocabulary, and no repo walkthrough voice.
  2. Clear focus on the thesis topic: objectives, scope, contributions, and evaluation must align.
  3. Clean structure and logic: chapters, table of contents, lists of figures/tables, appendix, references, and page layout must feel edited and final.
  4. Sufficient technical depth without becoming developer-centric: use correct terminology and enough technical evidence, but do not overload the body with file/class/test details.
  5. Safe against strict judges: avoid overclaiming, immature phrasing, self-praise, or rough draft traces.
- Good does not mean using the most English, the most code detail, the most tech-looking prose, or showing off the most modules.

Formatting rules:
- For DOCX inputs, edit the Word source directly with python-docx or another document-aware method
- Preserve thesis layout and section structure
- Keep the whole document in Times New Roman, black text, thesis-appropriate formatting
- Keep page numbers in the bottom-right footer unless the section intentionally omits numbering, and use the current page number only
- Center chapter headings such as "Chuong/Chương 1", while normal subsection headings stay consistent with thesis style
- Prefer specialized terms in the form English (Vietnamese) on first strong mention, for example microservice (vi dich vu)
- If many repeated terms appear, you may add or improve a short terminology summary table instead of overloading every sentence
- Do not replace the document with plain extracted text
- Edit the target directly now; do not spend this run creating a separate plan first
- Do not create planning files, progress files, or sidecar notes

Judge feedback:
$judge_feedback

When finished, provide a brief summary of what you changed.
EOF
)

  run_codex_prompt "writer" "$loop_no" "$writer_prompt" "$writer_output" "$writer_log"
  case "$THESIS_FILE" in
    *.docx|*.DOCX)
      python3 "$DOCX_BRIDGE" normalize "$EDIT_TARGET" >>"$writer_log" 2>&1
      python3 "$DOCX_BRIDGE" extract "$EDIT_TARGET" "$READ_TARGET" >>"$writer_log" 2>&1
      ;;
  esac
  exported_pdf=$(export_pdf_if_possible "$EDIT_TARGET" "$loop_no" || true)
  if [ -n "$exported_pdf" ] && [ -f "$exported_pdf" ]; then
    LATEST_REVIEW_TARGET=$(postprocess_review_pdf "$exported_pdf" "$loop_no")
  fi

  loop_no=$((loop_no + 1))
done

final_pdf=$(export_pdf_if_possible "$EDIT_TARGET" "$MAX_LOOPS" || true)
if [ -n "$final_pdf" ] && [ -f "$final_pdf" ]; then
  final_review_pdf=$(postprocess_review_pdf "$final_pdf" "final")
  echo "Latest revised PDF: $final_review_pdf"
fi
echo "MAX_LOOPS_REACHED: judge never approved after $MAX_LOOPS loops"
echo "Backup: $BACKUP_FILE"
exit 2
