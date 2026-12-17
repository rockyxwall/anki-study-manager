---
name: hsc-a-b-cloze
description: Convert HSC Mark 1 (ক) and Mark 2 (খ) questions from PDFs, images, or Anki Image Occlusion notes into simplified Bangla Cloze flashcards with formula-backed Back Extra explanations.
---

# HSC CQ (ক + খ) to Formula-Backed Cloze

Convert Mark 1 (`ক`) and Mark 2 (`খ`) board/guidebook questions into atomic, easy-to-memorize Bangla `Cloze` cards in Anki.

---

## 1. Resolve Inputs & Targets

Confirm or infer from the user's request:
- **Source:** PDF path(s), image file(s), or an Anki IO tag (e.g. `chemistry::p1::ch2::a+b`).
- **Target Deck:** Match subject in Anki:
  - Chemistry → `[🎓] Academic::6.[🧪] Chemistry`
  - Physics → `[🎓] Academic::5.[⚡] Physics`
  - Higher Math → `[🎓] Academic::7.[📊] Higher Math`
  - ICT → `[🎓] Academic::2.[💻] ICT`
  - Bangla → `[🎓] Academic::3.[📙] Bangla`
  - English → `[🎓] Academic::4.[📕] English`
- **Target Tag:** `<subject>::p<paper>::ch<num>::a-b` (or `<subject>::ch<num>::a-b` for single-paper subjects), unless the user specifies another tag.

---

## 2. Extract Source Content

### From Images
- Read images in batches using `read_file`.

### From PDFs
- Read the PDF with `read_file` (use `StartLine`/`EndLine` or page chunks if large).
- If the PDF is a scanned image-only PDF and `read_file` cannot render all pages cleanly, render pages to PNG/JPG in a scratch folder (e.g. via Python `pymupdf` / `pdf2image` or `pdftoppm` if installed) and read them with `read_file`.

### From Anki Image Occlusion Notes
1. Query `findNotes` + `notesInfo` for the source tag.
2. Pull all images via AnkiConnect `retrieveMediaFile` and save both `notes_backup.json` and the numbered images to `data/backups/<tag_slug>_io/` **before** any modification.
3. Read all backed-up images with `read_file`.

### Unreadable / Diagram Rule
- If any page, handwriting, or 2-mark (`খ`) diagram/figure cannot be understood with high confidence, **stop and ask the user** for a clearer image rather than guessing.

---

## 3. Author Simplified Cloze Notes

Use the `Cloze` note type (`Text` + `Back Extra`) with this exact 1:1 structure:

### `Text` Field
```html
<b>ক. Question text?</b><br>{{c1::Simplified Bangla answer with {{c1::<b class="kw">keyword 1</b>}} and {{c1::<b class="kw">keyword 2</b>}}।}}
```

Rules for `Text`:
- **Mark prefix:** Start every question with `ক. ` (1-mark / জ্ঞানমূলক / a) or `খ. ` (2-mark / অনুধাবনমূলক / b) inside `<b>...</b>`.
- **Single `<br>` with NO newline `\n`** between question and answer so Anki Editor matches Reviewer 1:1.
- **Outer `{{c1::...}}`** wraps the entire answer.
- **Inner `{{c1::<b class="kw">...</b>}}`** wraps key board-exam terms, values, formulas, or conditions so the user can later strip the outer `c1` and keep keyword clozes intact (styled via `.kw` in [update-cloze-template.mjs](file:///e:/rockyxwall/04_Github/anki-study-manager/tools/update-cloze-template.mjs)).
- **Simplify Bangla:** Cut verbose textbook filler while keeping every board-exam required keyword and unit.
- **Fix obvious guidebook typos:** Correct clear symbol/inequality/exponent typos (e.g., `l < n` instead of `n >= l`, correct ion charges) without altering the scientific meaning.

### `Back Extra` Field
```html
<b>মনে রাখার সূত্র:</b> [governing formula / symbolic rule / mnemonic]<br>• [concise step, condition, or value 1]<br>• [concise step, condition, or value 2]
```

Rules for `Back Extra`:
- **Mark 1 (`ক`):** State the compact formula, symbol, or memory hook (`S = (m_দ্রব / m_দ্রাবক) × 100`, `⁴₂He²⁺`, `{n, l, m, s}`) plus 1–3 short bullets.
- **Mark 2 (`খ`):** Lead with the governing equation/principle (`(n + l)` rule, `K_sp = xˣ yʸ S^(x+y)`, Le Chatelier `ΔH > 0`) and 2–3 cause-and-effect steps so the 2-mark answer is derived from logic.

---

## 4. Deduplicate, Validate & Import

1. **Deduplicate:** Query existing notes in the target tag/deck (`findNotes` + `notesInfo`). Skip questions already present or exact duplicates within the source batch.
2. **Validate before writing:**
   - Every note has `{{c1::` and balanced `{{c1::` / `}}` counts.
   - Every note has non-empty `Back Extra`.
3. **Import:** Batch-insert via AnkiConnect `addNotes` (`allowDuplicate: false`).
4. **Source IO Cleanup (only when migrating Anki IO notes):**
   - Confirm local backup exists in `data/backups/`.
   - Delete source IO notes via `deleteNotes` (if Anki reports an open editor lock, switch Browser via `guiBrowse` or ask the user to close the open editor).

---

## 5. Verify

Query AnkiConnect after import (`findNotes`, `notesInfo`, `findCards`):
- Confirm all new notes exist under the target tag.
- Confirm **0** zero-card notes (no broken cloze syntax).
- Confirm **0** empty `Back Extra` fields.
- Ensure Cloze template styling matches [update-cloze-template.mjs](file:///e:/rockyxwall/04_Github/anki-study-manager/tools/update-cloze-template.mjs) (`npm run template:cloze`) if the user hasn't applied it yet.
