#!/usr/bin/env node

/**
 * Deterministic patch runner for HSC (ক + খ) 2-beat alignment.
 *
 * Usage:
 *   node tools/apply-ab-2beat.mjs --patch data/patches/ab_bangla.json --dry-run
 *   node tools/apply-ab-2beat.mjs --patch data/patches/ab_bangla.json --execute
 *   node tools/apply-ab-2beat.mjs --restore
 */

import fs from 'fs';
import path from 'path';
import {
  callAnki,
  fetchNotesInfoChunked,
  validateNoteText,
  extractQuestionPrefix
} from './audit-ab-cards.mjs';

const BACKUP_FULL_PATH = path.resolve('data/backups/ab_pre_2beat_alignment.json');
const BACKUP_ROLLBACK_PATH = path.resolve('data/backups/ab_pre_2beat_rollback.json');
const MULTI_CHUNK_SIZE = 50;

function getArg(flag) {
  const idx = process.argv.indexOf(flag);
  return idx >= 0 ? process.argv[idx + 1] : null;
}

const isDryRun = process.argv.includes('--dry-run');
const isExecute = process.argv.includes('--execute');
const isRestore = process.argv.includes('--restore');
const patchArg = getArg('--patch');

async function applyUpdatesInMultiChunks(updates) {
  let succeeded = 0;
  const failures = [];
  for (let i = 0; i < updates.length; i += MULTI_CHUNK_SIZE) {
    const chunk = updates.slice(i, i + MULTI_CHUNK_SIZE);
    const actions = chunk.map((u) => ({
      action: 'updateNoteFields',
      params: {
        note: {
          id: u.noteId,
          fields: { Text: u.Text }
        }
      }
    }));
    const results = await callAnki('multi', { actions });
    for (let j = 0; j < results.length; j++) {
      const slot = results[j];
      if (slot && typeof slot === 'object' && 'error' in slot && slot.error) {
        failures.push({ noteId: chunk[j].noteId, error: slot.error });
      } else {
        succeeded++;
      }
    }
  }
  return { succeeded, failures };
}

async function ensureFullBackup() {
  if (fs.existsSync(BACKUP_FULL_PATH) && fs.existsSync(BACKUP_ROLLBACK_PATH)) {
    console.log(`Backup already exists at ${BACKUP_FULL_PATH} (preserving original).`);
    return;
  }
  fs.mkdirSync(path.dirname(BACKUP_FULL_PATH), { recursive: true });
  const ids = await callAnki('findNotes', { query: 'tag:*::a-b note:Cloze' });
  const notes = await fetchNotesInfoChunked(ids, 200);
  if (!fs.existsSync(BACKUP_FULL_PATH)) {
    fs.writeFileSync(BACKUP_FULL_PATH, JSON.stringify({ createdAt: new Date().toISOString(), count: notes.length, notes }, null, 2), 'utf8');
    console.log(`Saved full backup (${notes.length} notes) to ${BACKUP_FULL_PATH}`);
  }
  if (!fs.existsSync(BACKUP_ROLLBACK_PATH)) {
    const rollback = {};
    for (const n of notes) {
      rollback[String(n.noteId)] = n.fields?.Text?.value || '';
    }
    fs.writeFileSync(BACKUP_ROLLBACK_PATH, JSON.stringify(rollback, null, 2), 'utf8');
    console.log(`Saved rollback map (${Object.keys(rollback).length} entries) to ${BACKUP_ROLLBACK_PATH}`);
  }
}

async function main() {
  if (isRestore) {
    if (!fs.existsSync(BACKUP_ROLLBACK_PATH)) {
      throw new Error(`Rollback file not found: ${BACKUP_ROLLBACK_PATH}`);
    }
    const rollback = JSON.parse(fs.readFileSync(BACKUP_ROLLBACK_PATH, 'utf8'));
    const updates = Object.entries(rollback).map(([id, Text]) => ({ noteId: Number(id), Text }));
    if (isDryRun) {
      console.log(`[DRY RUN] Would restore ${updates.length} notes' Text fields from ${BACKUP_ROLLBACK_PATH}`);
      return;
    }
    const { succeeded, failures } = await applyUpdatesInMultiChunks(updates);
    console.log(`Restored ${succeeded}/${updates.length} notes. Failures: ${failures.length}`);
    if (failures.length) {
      console.error(JSON.stringify(failures.slice(0, 10), null, 2));
      process.exit(1);
    }
    return;
  }

  if (!patchArg) {
    throw new Error('Missing --patch <file> (or use --restore).');
  }
  if (!isDryRun && !isExecute) {
    throw new Error('Specify either --dry-run or --execute.');
  }

  const patchPath = path.resolve(patchArg);
  const rawPatch = JSON.parse(fs.readFileSync(patchPath, 'utf8'));
  if (!Array.isArray(rawPatch)) {
    throw new Error(`Patch must be an array of { noteId, Text } objects: ${patchPath}`);
  }

  const ids = rawPatch.map((p) => p.noteId);
  const currentNotes = await fetchNotesInfoChunked(ids, 200);
  const byId = new Map(currentNotes.map((n) => [n.noteId, n]));

  const diffs = [];
  const errors = [];

  for (const entry of rawPatch) {
    const cur = byId.get(entry.noteId);
    if (!cur) {
      errors.push({ noteId: entry.noteId, reason: 'Note not found in Anki' });
      continue;
    }
    const oldText = cur.fields?.Text?.value || '';
    const newText = entry.Text;
    const backExtra = cur.fields?.['Back Extra']?.value || '';

    const oldPrefix = extractQuestionPrefix(oldText);
    const newPrefix = extractQuestionPrefix(newText);
    if (oldPrefix !== newPrefix) {
      errors.push({ noteId: entry.noteId, reason: `Question prefix mismatch: "${oldPrefix}" vs "${newPrefix}"` });
      continue;
    }

    const issues = validateNoteText({
      text: newText,
      backExtra,
      tags: cur.tags,
      cardCount: null,
      skipCardCount: true
    });
    if (issues.length > 0) {
      errors.push({ noteId: entry.noteId, reason: `Validation failed: ${issues.join(', ')}` });
      continue;
    }

    if (oldText !== newText) {
      diffs.push({ noteId: entry.noteId, oldText, Text: newText });
    }
  }

  console.log(`Patch: ${patchPath}`);
  console.log(`Total patch entries: ${rawPatch.length} | Diffs: ${diffs.length} | Errors: ${errors.length}`);

  if (errors.length > 0) {
    console.error('ABORTING — validation errors found:');
    console.error(JSON.stringify(errors.slice(0, 15), null, 2));
    process.exit(1);
  }

  for (const d of diffs.slice(0, 3)) {
    console.log(`\n--- SAMPLE DIFF noteId=${d.noteId} ---`);
    console.log('OLD:', d.oldText.slice(0, 260));
    console.log('NEW:', d.Text.slice(0, 260));
  }

  if (isDryRun) {
    console.log('\n[DRY RUN] No changes written.');
    return;
  }

  await ensureFullBackup();
  if (diffs.length === 0) {
    console.log('Nothing to apply (0 diffs).');
    return;
  }

  const { succeeded, failures } = await applyUpdatesInMultiChunks(diffs);
  console.log(`\nApplied ${succeeded}/${diffs.length} updates. Failures: ${failures.length}`);
  if (failures.length > 0) {
    console.error('Failures:', JSON.stringify(failures.slice(0, 15), null, 2));
    process.exit(1);
  }
}

main().catch((err) => {
  console.error(err.message);
  process.exit(1);
});
