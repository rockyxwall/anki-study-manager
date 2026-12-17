"""Update auto_io Anki notes: put [LXX · page/max] in Header and clear Back Extra."""
import json
import re
import sys
from pathlib import Path

import pymupdf
import requests

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parents[2]
ANKI_URL = "http://127.0.0.1:8765"
IO_MANIFEST = ROOT / "data" / "math_io_manifest.json"
PAGES_MANIFEST = ROOT / "data" / "math_pages_manifest.json"
PDF_MANIFEST = ROOT / "data" / "pdf_manifest.json"


def anki(action: str, params: dict | None = None):
    r = requests.post(ANKI_URL, json={"action": action, "version": 6, "params": params or {}}, timeout=30)
    r.raise_for_status()
    d = r.json()
    if d.get("error"):
        raise RuntimeError(f"AnkiConnect {action} error: {d['error']}")
    return d["result"]


def load_pdf_page_counts() -> tuple[dict[str, int], dict[tuple[str, int], int]]:
    """Return ({pdf_path: total_pages}, {(tag_slug, lec_num): total_pages})."""
    pdfs = json.loads(PDF_MANIFEST.read_text(encoding="utf-8"))
    by_path: dict[str, int] = {}
    by_tag_lec: dict[tuple[str, int], int] = {}
    for entry in pdfs:
        path_str = entry["path"]
        p = Path(path_str)
        if not p.exists():
            continue
        doc = pymupdf.open(p)
        count = len(doc)
        doc.close()
        by_path[path_str] = count
        tag_slug = entry["tag"].replace("math::", "").replace("::", "_")
        by_tag_lec[(tag_slug, int(entry.get("lecture_number") or 0))] = count
    return by_path, by_tag_lec


def main() -> None:
    by_path, by_tag_lec = load_pdf_page_counts()
    io_m = json.loads(IO_MANIFEST.read_text(encoding="utf-8"))
    pg_m = {x["id"]: x for x in json.loads(PAGES_MANIFEST.read_text(encoding="utf-8"))}

    by_note_id: dict[int, tuple[int, int, int]] = {}
    for pid, rec in io_m.items():
        if rec.get("status") == "created" and rec.get("noteId") and pid in pg_m:
            pg = pg_m[pid]
            lnum = int(pg.get("lecture_number") or 0)
            pnum = int(pg.get("page_num") or 0)
            total = by_path.get(pg.get("pdf_path", ""), 0)
            by_note_id[int(rec["noteId"])] = (lnum, pnum, total)

    live_ids = anki("findNotes", {"query": "tag:auto_io"})
    print(f"Found {len(live_ids)} live tag:auto_io notes in Anki.")

    updated = 0
    already = 0
    unresolved = 0
    back_cleared = 0
    actions = []

    for i in range(0, len(live_ids), 100):
        chunk = live_ids[i:i + 100]
        notes = anki("notesInfo", {"notes": chunk})
        for n in notes:
            nid = int(n["noteId"])
            info = by_note_id.get(nid)
            if not info:
                img_html = n.get("fields", {}).get("Image", {}).get("value", "")
                m = re.search(r"auto_io_(p\d+_ch\d+)_L(\d+)_.*?_p(\d+)_", img_html)
                if m:
                    tag_slug, lnum, pnum = m.group(1), int(m.group(2)), int(m.group(3))
                    total = by_tag_lec.get((tag_slug, lnum), 0)
                    info = (lnum, pnum, total)
                else:
                    unresolved += 1
                    continue

            lnum, pnum, total = info
            header = (n.get("fields", {}).get("Header", {}).get("value") or "").strip()
            back_extra = (n.get("fields", {}).get("Back Extra", {}).get("value") or "").strip()

            clean_header = re.sub(r"^\[L\d+[^\]]*\]\s*", "", header).strip()
            prefix = f"[L{lnum:02d} · {pnum}/{total}]" if total > 0 else f"[L{lnum:02d} · p{pnum}]"
            new_header = f"{prefix} {clean_header}" if clean_header else prefix

            new_fields = {}
            if new_header != header:
                new_fields["Header"] = new_header
            if back_extra.startswith("📺 "):
                new_fields["Back Extra"] = ""
                back_cleared += 1

            if not new_fields:
                already += 1
                continue

            actions.append({
                "action": "updateNoteFields",
                "params": {"note": {"id": nid, "fields": new_fields}},
            })
            updated += 1

    for i in range(0, len(actions), 100):
        anki("multi", {"actions": actions[i:i + 100]})

    print(f"Done. updated={updated}, back_cleared={back_cleared}, already_ok={already}, unresolved={unresolved}")


if __name__ == "__main__":
    main()
