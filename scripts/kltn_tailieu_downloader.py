import argparse
import csv
import json
import re
import sys
import time
import unicodedata
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen


USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0 Safari/537.36"
NUXT_DATA_RE = re.compile(
    r'<script type="application/json" data-nuxt-data="nuxt-app" data-ssr="true" id="__NUXT_DATA__">(.*?)</script>',
    re.DOTALL,
)
SEARCH_API = "https://api-fe.tailieu.vn/api/search?q={query}&page={page}"
CSV_FIELDS = [
    "document_id",
    "title",
    "pages",
    "document_url",
    "sample_url",
    "filename",
    "uploaded_date",
]


def fetch_text(url: str, *, accept: str = "text/html") -> str:
    request = Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": accept,
        },
    )
    with urlopen(request, timeout=30) as response:
        return response.read().decode("utf-8", "ignore")


def fetch_bytes(url: str) -> bytes:
    request = Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/pdf,*/*",
        },
    )
    with urlopen(request, timeout=60) as response:
        return response.read()


def fetch_json(url: str) -> Dict[str, Any]:
    return json.loads(fetch_text(url, accept="application/json"))


def _resolve_ref(data: List[Any], ref: Any, seen: Optional[set] = None) -> Any:
    if isinstance(ref, bool) or ref is None:
        return ref

    if seen is None:
        seen = set()

    if not isinstance(ref, int):
        return _resolve_value(data, ref, seen)

    if ref < 0 or ref >= len(data):
        return ref
    if ref in seen:
        raise ValueError(f"Circular reference in Nuxt payload at index {ref}")

    next_seen = set(seen)
    next_seen.add(ref)
    return _resolve_value(data, data[ref], next_seen)


def _resolve_value(data: List[Any], value: Any, seen: Optional[set] = None) -> Any:
    if isinstance(value, bool) or value is None:
        return value

    if isinstance(value, list):
        if len(value) == 2 and value[0] in {"ShallowReactive", "Reactive", "Ref", "EmptyRef"}:
            return _resolve_ref(data, value[1], seen)
        return [_resolve_ref(data, item, seen) for item in value]

    if isinstance(value, dict):
        return {key: _resolve_ref(data, ref, seen) for key, ref in value.items()}

    return value


def extract_document_detail(html: str) -> Dict[str, Any]:
    match = NUXT_DATA_RE.search(html)
    if not match:
        raise ValueError("Nuxt payload not found in document page")

    payload = json.loads(match.group(1))
    for item in payload:
        if not isinstance(item, dict):
            continue
        for key, value in item.items():
            if key.startswith("document-") and isinstance(value, int):
                detail = _resolve_ref(payload, value)
                if isinstance(detail, dict) and "document" in detail and "sample" in detail:
                    return detail

    raise ValueError("Document detail not found in Nuxt payload")


def slugify_filename(title: str, document_id: int) -> str:
    normalized = unicodedata.normalize("NFKD", title)
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii")
    ascii_text = ascii_text.lower()
    ascii_text = re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-")
    ascii_text = re.sub(r"-{2,}", "-", ascii_text)
    if not ascii_text:
        ascii_text = "document"
    return f"{ascii_text}-{document_id}.pdf"


def build_search_url(query: str, page: int) -> str:
    return SEARCH_API.format(query=quote(query), page=page)


def load_existing_rows(metadata_path: Path) -> List[Dict[str, str]]:
    if not metadata_path.exists():
        return []
    with metadata_path.open("r", newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def save_rows(metadata_path: Path, rows: Iterable[Dict[str, Any]]) -> None:
    with metadata_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def download_document(
    item: Dict[str, Any],
    output_dir: Path,
) -> Optional[Dict[str, Any]]:
    html = fetch_text(item["url"])
    detail = extract_document_detail(html)
    document = detail.get("document") or {}
    sample_url = detail.get("sample")
    document_id = int(document.get("document_id") or item["document_id"])
    title = document.get("document_title") or item["document_title"]
    pages = document.get("document_numpage") or item.get("document_numpage") or ""
    uploaded_date = document.get("document_uploaddate") or item.get("document_uploaddate") or ""

    if not sample_url:
        return None

    filename = slugify_filename(title, document_id)
    target_path = output_dir / filename

    if not target_path.exists() or target_path.stat().st_size == 0:
        pdf_bytes = fetch_bytes(sample_url)
        if not pdf_bytes.startswith(b"%PDF"):
            raise ValueError(f"Downloaded content is not a PDF for document {document_id}")
        target_path.write_bytes(pdf_bytes)

    return {
        "document_id": document_id,
        "title": title,
        "pages": pages,
        "document_url": item["url"],
        "sample_url": sample_url,
        "filename": filename,
        "uploaded_date": uploaded_date,
    }


def collect_documents(
    query: str,
    target_count: int,
    output_dir: Path,
    start_page: int = 1,
    max_pages: int = 50,
    pause_seconds: float = 0.15,
) -> List[Dict[str, Any]]:
    metadata_path = output_dir / "metadata.csv"
    rows = load_existing_rows(metadata_path)
    seen_ids = {int(row["document_id"]) for row in rows if row.get("document_id")}

    page = start_page
    last_page = start_page + max_pages - 1

    while len(rows) < target_count and page <= last_page:
        search_url = build_search_url(query, page)
        payload = fetch_json(search_url)
        items = payload.get("data") or []
        if not items:
            break

        for item in items:
            if len(rows) >= target_count:
                break

            document_id = int(item["document_id"])
            if document_id in seen_ids:
                continue

            try:
                record = download_document(item, output_dir)
            except (HTTPError, URLError, TimeoutError, ValueError) as exc:
                print(f"[skip] {document_id}: {exc}", file=sys.stderr)
                continue

            if not record:
                print(f"[skip] {document_id}: no sample URL", file=sys.stderr)
                continue

            rows.append(record)
            seen_ids.add(document_id)
            save_rows(metadata_path, rows)
            print(f"[ok] {len(rows)}/{target_count} - {record['filename']}")
            time.sleep(pause_seconds)

        meta = payload.get("meta") or {}
        if page >= int(meta.get("last_page") or page):
            break
        page += 1

    return rows


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Download public KLTN sample PDFs from tailieu.vn into a local folder."
    )
    parser.add_argument("--query", default="khoa luan tot nghiep")
    parser.add_argument("--count", type=int, default=100)
    parser.add_argument("--output-dir", default="kltn")
    parser.add_argument("--start-page", type=int, default=1)
    parser.add_argument("--max-pages", type=int, default=20)
    parser.add_argument("--pause-seconds", type=float, default=0.15)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    rows = collect_documents(
        query=args.query,
        target_count=args.count,
        output_dir=output_dir,
        start_page=args.start_page,
        max_pages=args.max_pages,
        pause_seconds=args.pause_seconds,
    )

    print(f"Downloaded {len(rows)} document(s) into {output_dir}")
    return 0 if len(rows) >= args.count else 1


if __name__ == "__main__":
    raise SystemExit(main())
