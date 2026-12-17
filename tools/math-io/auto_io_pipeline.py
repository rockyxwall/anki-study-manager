"""Auto-generate native Anki Image Occlusion notes from deduplicated math slide PNGs."""
import argparse
import base64
import hashlib
import json
import os
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import requests

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parents[2]
PAGES_MANIFEST = ROOT / "data" / "math_pages_manifest.json"
IO_MANIFEST = ROOT / "data" / "math_io_manifest.json"
ANKI_URL = os.environ.get("ANKI_CONNECT_URL", "http://127.0.0.1:8765")
DECK_NAME = "[🎓] Academic::7.[📊] Higher Math"
DEFAULT_MODEL = "gemini-3.1-flash-lite"

_anki_lock = threading.Lock()
_manifest_lock = threading.Lock()


def load_api_keys() -> list[str]:
    keys: list[str] = []
    env_text = (ROOT / ".env").read_text(encoding="utf-8") if (ROOT / ".env").exists() else ""
    for var in ("GEMINI_API_KEYS", "GEMINI_API_KEY"):
        val = os.environ.get(var, "").strip()
        if not val and env_text:
            m = re.search(rf'^{var}\s*=\s*["\']?([^"\'\r\n]+)["\']?', env_text, re.MULTILINE)
            if m:
                val = m.group(1).strip()
        for k in val.split(","):
            k = k.strip()
            if k and k not in keys:
                keys.append(k)
    if not keys:
        raise RuntimeError("GEMINI_API_KEY(S) not found in environment or .env")
    return keys


class KeyPool:
    def __init__(self, keys: list[str]):
        self._keys = keys
        self._idx = 0
        self._lock = threading.Lock()

    def current(self) -> str:
        with self._lock:
            return self._keys[self._idx]

    def rotate(self, failed_key: str) -> bool:
        """Advance to next key if current matches failed_key. Returns True if rotated to a different key."""
        with self._lock:
            if len(self._keys) <= 1:
                return False
            if self._keys[self._idx] == failed_key:
                self._idx = (self._idx + 1) % len(self._keys)
            return True


def call_anki(action: str, params: dict | None = None):
    with _anki_lock:
        res = requests.post(
            ANKI_URL,
            json={"action": action, "version": 6, "params": params or {}},
            timeout=30,
        )
        if not res.ok:
            raise RuntimeError(f"Gemini HTTP {res.status_code}: {res.text[:200]}")
        data = res.json()
        if data.get("error"):
            raise RuntimeError(f"AnkiConnect {action} error: {data['error']}")
        return data["result"]


def fetch_covered_topics(tag: str) -> list[str]:
    """Fetch existing Anki headers/comments for a chapter tag to avoid duplicating covered topics."""
    note_ids = call_anki("findNotes", {"query": f"tag:{tag}*"})
    if not note_ids:
        return []
    notes = call_anki("notesInfo", {"notes": note_ids[:100]})
    summaries = []
    for n in notes:
        fields = n.get("fields", {})
        header = (fields.get("Header", {}).get("value") or "").strip()
        comments = (fields.get("Comments", {}).get("value") or "").strip()
        text = (fields.get("Text", {}).get("value") or "").strip()
        label = header or re.sub(r"<[^>]+>", " ", text)[:80].strip()
        snippet = comments[:140] if comments else ""
        if label:
            summaries.append(f"- {label}: {snippet}" if snippet else f"- {label}")
    return summaries


def box_to_anki_rect(box: dict, pad: int = 4) -> str | None:
    """Convert {ymin, xmin, ymax, xmax} in 0..1000 to Anki Image Occlusion rect string."""
    try:
        ymin = max(0, min(1000, int(box["ymin"]) - pad))
        xmin = max(0, min(1000, int(box["xmin"]) - pad))
        ymax = max(0, min(1000, int(box["ymax"]) + pad))
        xmax = max(0, min(1000, int(box["xmax"]) + pad))
    except (KeyError, TypeError, ValueError):
        return None

    left = xmin / 1000.0
    top = ymin / 1000.0
    width = (xmax - xmin) / 1000.0
    height = (ymax - ymin) / 1000.0
    if width < 0.02 or height < 0.02 or left >= 1.0 or top >= 1.0:
        return None
    return (
        f"{{{{c1::image-occlusion:rect:left={left:.4f}:top={top:.4f}:"
        f"width={width:.4f}:height={height:.4f}:oi=1}}}}"
    )


def boxes_to_occlusion_field(boxes: list[dict]) -> str:
    rects = [r for b in boxes if (r := box_to_anki_rect(b)) is not None]
    if not rects:
        return ""
    return "<br>".join(rects) + "<br>"


RESPONSE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "skip": {"type": "BOOLEAN"},
        "skip_reason": {"type": "STRING"},
        "card_type": {"type": "STRING", "enum": ["concept", "problem"]},
        "header": {"type": "STRING"},
        "comments": {"type": "STRING"},
        "boxes": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "ymin": {"type": "INTEGER"},
                    "xmin": {"type": "INTEGER"},
                    "ymax": {"type": "INTEGER"},
                    "xmax": {"type": "INTEGER"},
                },
                "required": ["ymin", "xmin", "ymax", "xmax"],
            },
        },
    },
    "required": ["skip", "skip_reason", "card_type", "header", "comments", "boxes"],
}


def analyze_slide(key_pool: KeyPool, model: str, img_bytes: bytes, tag: str, covered_topics: list[str], gap_fill: bool) -> dict:
    b64 = base64.b64encode(img_bytes).decode("ascii")
    covered_block = ""
    if gap_fill and covered_topics:
        covered_block = (
            "\nExisting Anki cards for this chapter (set skip=true ONLY if this slide's exact formula or exact problem is already clearly covered above):\n"
            + "\n".join(covered_topics[:40])
            + "\n"
        )

    prompt = f"""You are an HSC Higher Mathematics (Bangladesh NCTB) Anki Image Occlusion generator for tag `{tag}`.
Analyze this lecture slide image and return JSON matching the schema.

Rules:
1. Set `skip: true` if the slide is a title/cover/agenda/blank/transition slide, has no math formula or solved problem, or is an unsolved practice list with no solution/formula to learn.{covered_block}
2. `card_type`: `"concept"` for formulas, theorems, properties, definitions; `"problem"` for worked math problems.
3. `header`: concise bilingual title `"বাংলা শিরোনাম (English Title)"` (e.g. `"ত্রিকোণমিতিক অভেদাবলি (Trig Identities)"` or `"অন্তরীকরণ সমস্যা (Differentiation Problem)"`).
4. `comments`: concise 2-4 sentence summary of the formulas/steps/answer (LaTeX `$...$` allowed), useful for search/review.
5. `boxes`: bounding boxes `[ymin, xmin, ymax, xmax]` in `0..1000` normalized coordinates (top=0, bottom=1000, left=0, right=1000):
   - If `card_type == "problem"`: KEEP the problem statement/question completely VISIBLE (do NOT box the question!). Box ONLY the solution steps and final answer. Use 1 to 4 clean non-overlapping rectangles.
   - If `card_type == "concept"`: Box the key formulas, conditions, or worked example results (keep the heading/labels visible so the prompt makes sense). Use 1 to 6 clean rectangles.
   - Never return empty `boxes` when `skip` is `false`."""

    payload = {
        "contents": [{
            "parts": [
                {"text": prompt},
                {"inline_data": {"mime_type": "image/png", "data": b64}},
            ]
        }],
        "generationConfig": {
            "responseMimeType": "application/json",
            "responseSchema": RESPONSE_SCHEMA,
            "temperature": 0.1,
        },
    }

    for attempt in range(1, 6):
        api_key = key_pool.current()
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        res = requests.post(url, json=payload, timeout=90)
        if res.status_code == 429:
            rotated = key_pool.rotate(api_key)
            if rotated and attempt == 1:
                continue
            time.sleep(min(30, 2 ** attempt))
            continue
        if res.status_code in (500, 502, 503, 504):
            time.sleep(min(30, 2 ** attempt))
            continue
        if not res.ok:
            raise RuntimeError(f"Gemini HTTP {res.status_code}: {res.text[:200]}")
        data = res.json()
        text = data["candidates"][0]["content"]["parts"][0]["text"]
        return json.loads(text)

    raise RuntimeError("Gemini API failed after retries")


def load_io_manifest() -> dict[str, dict]:
    if not IO_MANIFEST.exists():
        return {}
    return json.loads(IO_MANIFEST.read_text(encoding="utf-8"))


def save_io_manifest(manifest: dict[str, dict]) -> None:
    with _manifest_lock:
        IO_MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")


def process_page(entry: dict, key_pool: KeyPool, model: str, covered_topics: list[str], gap_fill: bool, dry_run: bool) -> tuple[str, dict]:
    page_id = entry["id"]
    img_path = Path(entry["image_path"])
    img_bytes = img_path.read_bytes()
    img_hash = hashlib.sha256(img_bytes).hexdigest()[:16]

    result = analyze_slide(key_pool, model, img_bytes, entry["tag"], covered_topics, gap_fill)
    if result.get("skip"):
        return page_id, {"status": "skipped", "reason": result.get("skip_reason", ""), "hash": img_hash, "tag": entry["tag"]}

    occlusion_val = boxes_to_occlusion_field(result.get("boxes", []))
    if not occlusion_val:
        return page_id, {"status": "skipped", "reason": "no_valid_boxes", "hash": img_hash, "tag": entry["tag"]}

    card_type = result.get("card_type", "problem")
    header = result.get("header", "")
    comments = result.get("comments", "")
    media_name = f"auto_io_{page_id}_{img_hash[:8]}.png"
    tags = [f"{entry['tag']}::{card_type}", "auto_io"]

    if dry_run:
        return page_id, {
            "status": "dry_run",
            "tag": entry["tag"],
            "card_type": card_type,
            "header": header,
            "boxes_count": len(result.get("boxes", [])),
            "occlusion": occlusion_val,
            "hash": img_hash,
        }

    call_anki("storeMediaFile", {
        "filename": media_name,
        "data": base64.b64encode(img_bytes).decode("ascii"),
    })
    note_id = call_anki("addNote", {
        "note": {
            "deckName": DECK_NAME,
            "modelName": "Image Occlusion",
            "fields": {
                "Occlusion": occlusion_val,
                "Image": f'<img src="{media_name}">',
                "Header": header,
                "Back Extra": "",
                "Comments": comments,
            },
            "tags": tags,
        }
    })
    return page_id, {
        "status": "created",
        "noteId": note_id,
        "tag": entry["tag"],
        "card_type": card_type,
        "header": header,
        "media": media_name,
        "hash": img_hash,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--chapters", nargs="*", help="Filter tags, e.g. math::p1::ch7")
    parser.add_argument("--gap-fill", nargs="*", default=["math::p1::ch1", "math::p1::ch3", "math::p1::ch9"], help="Tags to check against existing Anki notes")
    parser.add_argument("--limit", type=int, default=0, help="Max pages to process (0 = all)")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    key_pool = KeyPool(load_api_keys())
    print(f"Loaded {len(key_pool._keys)} Gemini API key(s)")
    pages = json.loads(PAGES_MANIFEST.read_text(encoding="utf-8"))
    if args.chapters:
        chap_set = set(args.chapters)
        pages = [p for p in pages if p["tag"] in chap_set]

    manifest = load_io_manifest()
    todo = [p for p in pages if p["id"] not in manifest]
    if args.limit > 0:
        todo = todo[:args.limit]

    print(f"Total pages matching filter: {len(pages)}, remaining todo: {len(todo)}")
    if not todo:
        return

    gap_tags = set(args.gap_fill)
    covered_cache: dict[str, list[str]] = {}
    for t in {p["tag"] for p in todo}:
        if t in gap_tags:
            covered_cache[t] = fetch_covered_topics(t)
            print(f"[{t}] Loaded {len(covered_cache[t])} existing Anki topics for gap-fill")
        else:
            covered_cache[t] = []

    counts = {"created": 0, "skipped": 0, "dry_run": 0, "error": 0}
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futs = {
            pool.submit(
                process_page,
                entry,
                key_pool,
                args.model,
                covered_cache[entry["tag"]],
                entry["tag"] in gap_tags,
                args.dry_run,
            ): entry
            for entry in todo
        }
        for i, fut in enumerate(as_completed(futs), 1):
            entry = futs[fut]
            try:
                page_id, record = fut.result()
                manifest[page_id] = record
                if not args.dry_run:
                    save_io_manifest(manifest)
                st = record["status"]
                counts[st] = counts.get(st, 0) + 1
                print(f"[{i}/{len(todo)}] {page_id} -> {st} ({record.get('header') or record.get('reason', '')})")
            except Exception as exc:
                counts["error"] += 1
                print(f"[{i}/{len(todo)}] {entry['id']} -> ERROR: {exc}")

    print(f"Summary: {counts}")


if __name__ == "__main__":
    main()
