"""Render Higher Math PDFs to PNGs and perform light deduplication."""
import argparse
import json
import re
import sys
from pathlib import Path

import fitz  # PyMuPDF
from PIL import Image

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parents[2]
PDF_MANIFEST = ROOT / "data" / "pdf_manifest.json"
PAGES_DIR = ROOT / "data" / "math_pages"
OUT_MANIFEST = ROOT / "data" / "math_pages_manifest.json"


def compute_dhash(img: Image.Image, hash_size: int = 8) -> int:
    """Compute 64-bit difference hash for near-duplicate image detection."""
    gray = img.convert("L").resize((hash_size + 1, hash_size), Image.Resampling.LANCZOS)
    pixels = list(gray.getdata())
    bits = 0
    for row in range(hash_size):
        row_start = row * (hash_size + 1)
        for col in range(hash_size):
            bits = (bits << 1) | (1 if pixels[row_start + col] > pixels[row_start + col + 1] else 0)
    return bits


def hamming_distance(a: int, b: int) -> int:
    return (a ^ b).bit_count()


def non_white_ratio(img: Image.Image) -> float:
    """Return fraction of pixels darker than near-white (245)."""
    thumb = img.convert("L").resize((120, 120), Image.Resampling.BILINEAR)
    pixels = thumb.getdata()
    dark = sum(1 for p in pixels if p < 245)
    return dark / len(pixels)


def tokenize(text: str) -> set[str]:
    return set(re.findall(r"[\w\u0980-\u09FF]+", text.lower()))


def jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def process_manifest(chapters_filter: set[str] | None, dpi: int) -> list[dict]:
    if not PDF_MANIFEST.exists():
        raise FileNotFoundError(f"Missing {PDF_MANIFEST}. Run download_math_pdfs.py first.")

    pdfs = json.loads(PDF_MANIFEST.read_text(encoding="utf-8"))
    if chapters_filter:
        pdfs = [p for p in pdfs if p["tag"] in chapters_filter]

    kept_pages: list[dict] = []
    seen_by_tag: dict[str, list[tuple[int, set[str]]]] = {}
    stats = {"total_pages": 0, "blank_dropped": 0, "dup_dropped": 0, "kept": 0}

    zoom = dpi / 72.0
    mat = fitz.Matrix(zoom, zoom)

    for entry in pdfs:
        tag = entry["tag"]
        tag_slug = tag.replace("math::", "").replace("::", "_")
        pdf_path = Path(entry["path"])
        if not pdf_path.exists():
            print(f"[WARN] Missing PDF: {pdf_path}")
            continue

        out_dir = PAGES_DIR / tag_slug
        out_dir.mkdir(parents=True, exist_ok=True)
        seen = seen_by_tag.setdefault(tag, [])

        doc = fitz.open(pdf_path)
        try:
            for page_idx in range(len(doc)):
                stats["total_pages"] += 1
                page = doc[page_idx]
                text = page.get_text("text").strip()
                tokens = tokenize(text)

                pix = page.get_pixmap(matrix=mat, alpha=False)
                img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)

                if non_white_ratio(img) < 0.008 and len(text) < 10:
                    stats["blank_dropped"] += 1
                    continue

                dhash = compute_dhash(img)
                is_dup = any(
                    hamming_distance(dhash, prev_hash) <= 4
                    or (len(tokens) >= 15 and jaccard(tokens, prev_tokens) >= 0.88)
                    for prev_hash, prev_tokens in seen
                )
                if is_dup:
                    stats["dup_dropped"] += 1
                    continue

                seen.append((dhash, tokens))
                lec_num = int(entry.get("lecture_number") or 0)
                pdf_type = entry.get("pdf_type", "lecture")
                page_id = f"{tag_slug}_L{lec_num:02d}_{pdf_type}_p{page_idx + 1:03d}"
                img_path = out_dir / f"{page_id}.png"
                if not img_path.exists():
                    img.save(img_path, format="PNG", optimize=True)

                kept_pages.append({
                    "id": page_id,
                    "tag": tag,
                    "lecture_number": lec_num,
                    "lecture_title": entry.get("lecture_title", ""),
                    "pdf_path": str(pdf_path),
                    "page_num": page_idx + 1,
                    "image_path": str(img_path),
                    "text_snippet": text[:300],
                })
                stats["kept"] += 1
        finally:
            doc.close()

    OUT_MANIFEST.write_text(json.dumps(kept_pages, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Render & dedup complete: {stats}")
    print(f"Manifest written to {OUT_MANIFEST}")
    return kept_pages


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--chapters", nargs="*", help="Optional list of tags, e.g. math::p1::ch7")
    parser.add_argument("--dpi", type=int, default=150)
    args = parser.parse_args()
    chapters_filter = set(args.chapters) if args.chapters else None
    process_manifest(chapters_filter, args.dpi)


if __name__ == "__main__":
    main()
