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
<b>(ক. 1/20) Question text?</b><br>{{c1::Clear step-by-step Bangla answer with {{c1::<b class="kw">keyword 1</b>}} and {{c1::<b class="kw">keyword 2</b>}}।}}
```

Rules for `Text`:
- **Mark & chapter progress prefix:** Start every question with `(ক. i/N)` (1-mark / জ্ঞানমূলক / a) or `(খ. i/N)` (2-mark / অনুধাবনমূলক / b) inside `<b>...</b>`, numbered `1..N` separately for `ক` and `খ` within each chapter tag.
- **Single `<br>` with NO newline `\n`** between question and answer so Anki Editor matches Reviewer 1:1 (multi-line steps inside answers also use `<br>`, never `\n`).
- **Outer `{{c1::...}}`** wraps the entire answer.
- **Inner `{{c1::<b class="kw">...</b>}}`** wraps key board-exam terms, values, formulas, or conditions so the user can later strip the outer `c1` and keep keyword clozes intact (styled via `.kw` in [update-cloze-template.mjs](file:///e:/rockyxwall/04_Github/anki-study-manager/tools/update-cloze-template.mjs)).
- **Clear, exam-ready Bangla (ban arrow shorthand in `Text`):** Every step must read smoothly on an exam script. **Ban `⇒` everywhere in `Text`** (`ক` and `খ`). Allow `→` / `⇌` in `Text` **only** inside `chemistry::` chemical reaction equations. Keep arrow-only hooks (`T ↑ ⇒ ...`) strictly inside `Back Extra` (`মনে রাখার ট্রিক:`).
- **HTML & template safety:** Avoid raw `<` immediately followed by an ASCII letter (write Bangla words like `অপেক্ষা কম` or `&lt;` so `src.innerHTML` never strips it). Never write literal `::` at `braceDepth === 0` inside cloze content (the Cloze Front script treats it as a hint delimiter).
- **Fix obvious guidebook typos:** Correct clear symbol/inequality/exponent typos (e.g., `l < n` instead of `n >= l`, correct ion charges) without altering the scientific meaning.

### Mandatory 2-Beat Format for `(খ)` (2-Mark) `Text` Field
Every `(খ)` answer inside the outer `{{c1::...}}` MUST contain **two non-empty beats separated by a single `<br>`** (no `\n`):
- **Beat 1 (জ্ঞান — 1 mark, 1 crisp sentence):** Direct answer, core meaning, named law/principle, or definition.
- **Beat 2 (অনুধাবন — 1 mark, 2–4 crisp sentences):** Subject-specific explanation in standard Bangla:
  - **Bangla:** Textbook context, character motive, or underlying implication (avoid forcing uddipok unless the prompt asks).
  - **ICT:** Working mechanism or concise technical reasoning.
  - **Physics:** Cause-and-effect physical reasoning with governing equation/proportionality written cleanly in prose.
  - **Chemistry:** Chemical principle/trend/hybridization/equilibrium reasoning + compact balanced equation when directly proving the claim.

### `Back Extra` Field
```html
<b>সহজ ব্যাখ্যা:</b> [kid-friendly 1–2 sentence explanation of the question & answer in everyday Bangla]<br><b>মনে রাখার ট্রিক:</b> [compact formula / mnemonic / keyword hook]
```

Rules for `Back Extra`:
- **Kid-friendly explanation first:** Always open with `<b>সহজ ব্যাখ্যা:</b>` explaining both what the question asks and why the answer works in simple everyday Bangla so zero prior chapter knowledge is needed.
- **Memory trick second:** Follow with `<br><b>মনে রাখার ট্রিক:</b>` giving the governing formula, symbol, or quick mnemonic hook (`S = (m_দ্রব / m_দ্রাবক) × 100`, `(n + l)` rule, `T ↑ ⇒ ...`).
- **Preserve diagrams:** Keep any existing `<img src="...">` tags intact after the text.

---

## 4. Deduplicate, Validate & Import

1. **Deduplicate:** Query existing notes in the target tag/deck (`findNotes` + `notesInfo`). Skip questions already present or exact duplicates within the source batch.
2. **Validate before writing (aligned 1:1 with `tools/audit-ab-cards.mjs`):**
   - Depth-balanced `{{c1::` / `}}` clozes and `note.cards.length === 1` (0 zero-card notes, 0 accidental `c2+` splits).
   - Zero raw `\n` inside `Text`; non-empty `Back Extra`.
   - At least one inner `{{c1::<b class="kw">...</b>}}` highlight per note.
   - Every `(খ)` note has `>= 2` non-empty `<br>`-delimited segments inside the outer `{{c1::...}}` answer (Beat 1 + Beat 2).
   - Zero `⇒` in `Text`; `→` / `⇌` allowed only in Chemistry reaction equations.
   - Zero raw `<[a-zA-Z]` non-allowlisted tags and zero literal `::` at `braceDepth === 0` inside cloze content.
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
