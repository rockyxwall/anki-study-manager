#!/usr/bin/env node

/**
 * Shared read-only audit & validator for HSC (ক + খ) Cloze cards (`tag:*::a-b note:Cloze`).
 *
 * Usage:
 *   node tools/audit-ab-cards.mjs --subject all
 *   node tools/audit-ab-cards.mjs --subject bangla
 *   node tools/audit-ab-cards.mjs --subject ict --json
 */

import path from 'path';
import { pathToFileURL } from 'url';

export const ANKI_URL = process.env.ANKI_CONNECT_URL || 'http://127.0.0.1:8765';
const ALLOWED_TAGS = new Set(['b', 'br', 'i', 'sub', 'sup', 'u', 'img', 'span']);

export async function callAnki(action, params = {}) {
  const res = await fetch(ANKI_URL, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ action, version: 6, params })
  });
  if (!res.ok) throw new Error(`Anki HTTP error ${res.status}`);
  const data = await res.json();
  if (data.error) throw new Error(`AnkiConnect error: ${data.error}`);
  return data.result;
}

export async function fetchNotesInfoChunked(noteIds, chunkSize = 200) {
  const out = [];
  for (let i = 0; i < noteIds.length; i += chunkSize) {
    const chunk = noteIds.slice(i, i + chunkSize);
    const infos = await callAnki('notesInfo', { notes: chunk });
    out.push(...infos);
  }
  return out;
}

/**
 * Depth-aware cloze parser matching tools/update-cloze-template.mjs.
 * Returns { ok, error, clozes: [{ ord, rawInner }], literalDoubleColon }.
 */
export function parseTopLevelClozes(str) {
  const clozes = [];
  let literalDoubleColon = false;
  let i = 0;
  while (i < str.length) {
    const start = str.indexOf('{{c', i);
    if (start === -1) break;
    const colon = str.indexOf('::', start + 3);
    if (colon === -1) {
      return { ok: false, error: 'Missing :: after {{c', clozes, literalDoubleColon };
    }
    const num = str.slice(start + 3, colon);
    if (!/^\d+$/.test(num)) {
      return { ok: false, error: `Invalid cloze ordinal "${num}"`, clozes, literalDoubleColon };
    }
    let j = colon + 2;
    let braceDepth = 1;
    while (j < str.length && braceDepth > 0) {
      if (str[j] === '{' && str[j + 1] === '{') {
        braceDepth++;
        j += 2;
      } else if (str[j] === '}' && str[j + 1] === '}') {
        braceDepth--;
        if (braceDepth === 0) break;
        j += 2;
      } else {
        j++;
      }
    }
    if (braceDepth !== 0) {
      return { ok: false, error: 'Unbalanced {{ / }} braces', clozes, literalDoubleColon };
    }
    const inner = str.slice(colon + 2, j);
    // Check literal :: at braceDepth === 0 inside this cloze (triggers hint truncation in template)
    let bd = 0;
    for (let k = 0; k < inner.length - 1; k++) {
      if (inner[k] === '{' && inner[k + 1] === '{') { bd++; k++; }
      else if (inner[k] === '}' && inner[k + 1] === '}') { bd--; k++; }
      else if (bd === 0 && inner[k] === ':' && inner[k + 1] === ':') {
        literalDoubleColon = true;
      }
    }
    // Recursively validate nested clozes
    const nested = parseTopLevelClozes(inner);
    if (!nested.ok) return nested;
    if (nested.literalDoubleColon) literalDoubleColon = true;
    clozes.push({ ord: num, rawInner: inner });
    i = j + 2;
  }
  return { ok: true, error: null, clozes, literalDoubleColon };
}

export function stripHtmlAndCloze(s) {
  return s
    .replace(/\{\{c\d+::/g, '')
    .replace(/\}\}/g, '')
    .replace(/<[^>]+>/g, '')
    .trim();
}

export function findRawLessThanTags(html) {
  const bad = [];
  const re = /<(\/?)([a-zA-Z][a-zA-Z0-9]*)/g;
  let m;
  while ((m = re.exec(html)) !== null) {
    const tag = m[2].toLowerCase();
    if (!ALLOWED_TAGS.has(tag)) {
      bad.push(m[0]);
    }
  }
  return bad;
}

export function isChemistryReactionContext(text, idx) {
  const window = stripHtmlAndCloze(text.slice(Math.max(0, idx - 35), Math.min(text.length, idx + 35)));
  // Typical chemical equation markers: formula tokens/ions/state symbols/stoichiometry around → or ⇌
  const chemSignal = /(?:[A-Z][a-z]?(?:[₀-₉\d]+)?\s*(?:\([a-z]+\)|[⁺⁻])?|Δ|\+|H₂O|CO₂|O₂|H₂|N₂|NH₃|NaOH|HCl|e⁻|hν|তাপ|প্রভাবক|[\d.]+\s*[A-Z])/;
  const hasLeft = chemSignal.test(window.slice(0, Math.min(window.length, 35)));
  const hasRight = /[A-Z][a-z]?[₀-₉\d]*|\([a-z]+\)|[⁺⁻]|[\d.]+\s*[A-Z]|Δ|তাপ|উৎপাদ/.test(
    window.slice(Math.max(0, window.length - 35))
  );
  // Reject obvious Bangla prose shorthand arrows like "বেগ → বৃদ্ধি" or "pH → কমে"
  const banglaVerbAfter = /^\s*(?:বেশি|কম|কমে|বাড়ে|বৃদ্ধি|হ্রাস|হয়|না|নয়|তাই|ফলে|অর্থাৎ|সুতরাং)/;
  const after = stripHtmlAndCloze(text.slice(idx + 1, idx + 20));
  if (banglaVerbAfter.test(after)) return false;
  return hasLeft && hasRight;
}

export function validateNoteText({ text, backExtra = '', tags = [], cardCount = null, skipCardCount = false }) {
  const issues = [];
  const isChem = tags.some((t) => t.startsWith('chemistry::'));
  const isKh = /\(খ\.|অনুধাবন/.test(text);

  if (text.includes('\n')) issues.push('newline_in_text');
  if (!skipCardCount && cardCount !== null && cardCount !== 1) {
    issues.push(`card_count_${cardCount}`);
  }
  if (!backExtra.trim()) issues.push('empty_back_extra');

  const parsed = parseTopLevelClozes(text);
  if (!parsed.ok) {
    issues.push(`broken_cloze:${parsed.error}`);
  } else {
    if (parsed.clozes.length === 0) issues.push('no_cloze');
    if (parsed.literalDoubleColon) issues.push('literal_double_colon_in_cloze');
    const nonC1 = parsed.clozes.some((c) => c.ord !== '1');
    if (nonC1) issues.push('non_c1_cloze');
  }

  if (!text.includes('class="kw"')) issues.push('missing_kw');

  const rawLt = findRawLessThanTags(text);
  if (rawLt.length > 0) issues.push(`raw_lt:${rawLt.join(',')}`);

  // Arrow check across ALL Text (ক + খ)
  if (text.includes('⇒')) {
    issues.push('arrow_double_in_text');
  }
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (ch === '→' || ch === '⇌') {
      if (!isChem || !isChemistryReactionContext(text, i)) {
        issues.push('arrow_shorthand_in_text');
        break;
      }
    }
  }

  // Mandatory 2-beat check for (খ) inside outer {{c1::...}}
  if (isKh && parsed.ok && parsed.clozes.length >= 1) {
    // Strip question prefix <b>(খ. i/N) ...</b><br> first and inspect outer cloze body
    const outerBody = parsed.clozes.map((c) => c.rawInner).join('');
    const segments = outerBody
      .split(/<br\s*\/?>/i)
      .map((seg) => stripHtmlAndCloze(seg))
      .filter((seg) => seg.length > 0);
    if (segments.length < 2) {
      issues.push('single_para_kh');
    }
  }

  return issues;
}

export function extractQuestionPrefix(text) {
  const m = text.match(/^<b>\([^)]+\)\s*.*?<\/b>/);
  return m ? m[0] : null;
}

async function runCli() {
  const args = process.argv.slice(2);
  const subjIdx = args.indexOf('--subject');
  const subject = subjIdx >= 0 ? (args[subjIdx + 1] || 'all').toLowerCase() : 'all';
  const asJson = args.includes('--json');

  const subjectFilter = subject === 'all' ? '' : ` tag:"${subject}::*"`;
  const clozeIds = await callAnki('findNotes', { query: `tag:*::a-b note:Cloze${subjectFilter}` });
  const nonClozeIds = await callAnki('findNotes', { query: `tag:*::a-b -note:Cloze${subjectFilter}` });
  const notes = await fetchNotesInfoChunked(clozeIds, 200);

  const ruleCounts = {};
  const bySubject = {};
  const affectedNotes = [];

  for (const n of notes) {
    const subj = (n.tags.find((t) => t.endsWith('::a-b')) || 'unknown').split('::')[0];
    if (!bySubject[subj]) {
      bySubject[subj] = { total: 0, k: 0, kh: 0, affected: 0, rules: {} };
    }
    const s = bySubject[subj];
    s.total++;
    const text = n.fields?.Text?.value || '';
    const backExtra = n.fields?.['Back Extra']?.value || '';
    if (/\(ক\.|জ্ঞানমূলক/.test(text)) s.k++;
    if (/\(খ\.|অনুধাবন/.test(text)) s.kh++;

    const issues = validateNoteText({
      text,
      backExtra,
      tags: n.tags,
      cardCount: Array.isArray(n.cards) ? n.cards.length : null
    });

    if (issues.length > 0) {
      s.affected++;
      affectedNotes.push({
        noteId: n.noteId,
        subject: subj,
        tag: n.tags.find((t) => t.endsWith('::a-b')) || '',
        issues
      });
      for (const iss of issues) {
        const key = iss.split(':')[0];
        ruleCounts[key] = (ruleCounts[key] || 0) + 1;
        s.rules[key] = (s.rules[key] || 0) + 1;
      }
    }
  }

  const report = {
    subject,
    totalClozeNotes: notes.length,
    nonClozeAbNotes: nonClozeIds.length,
    uniqueAffectedNotes: affectedNotes.length,
    ruleCounts,
    bySubject,
    ...(asJson ? { affectedNotes } : {})
  };

  if (asJson) {
    console.log(JSON.stringify(report, null, 2));
    return;
  }

  console.log(`=== Audit: HSC a-b Cloze (subject=${subject}) ===`);
  console.log(`Total Cloze notes: ${notes.length} | Non-Cloze ::a-b notes: ${nonClozeIds.length}`);
  console.log(`Unique affected notes: ${affectedNotes.length} / ${notes.length}`);
  console.log('Rule counts:', JSON.stringify(ruleCounts));
  for (const [subj, s] of Object.entries(bySubject).sort()) {
    console.log(
      `  [${subj}] total=${s.total} (ক=${s.k}, খ=${s.kh}) | affected=${s.affected} | ${JSON.stringify(s.rules)}`
    );
  }
}

const isMain = process.argv[1] && import.meta.url === pathToFileURL(path.resolve(process.argv[1])).href;
if (isMain) {
  runCli().catch((err) => {
    console.error(err.message);
    process.exit(1);
  });
}
