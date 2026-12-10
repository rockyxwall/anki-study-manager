#!/usr/bin/env node

/**
 * Updates Anki's built-in "Cloze" note type with a clean, left-aligned,
 * top-anchored UI that separates Text and Back Extra with minimal visual shift.
 *
 * Usage:
 *   node tools/update-cloze-template.mjs
 *   node tools/update-cloze-template.mjs --dry-run
 *   node tools/update-cloze-template.mjs --restore
 */

import fs from 'fs';
import path from 'path';

const ANKI_URL = process.env.ANKI_CONNECT_URL || 'http://127.0.0.1:8765';
const MODEL_NAME = 'Cloze';
const BACKUP_PATH = path.resolve('data/backups/cloze_template_backup.json');

const isDryRun = process.argv.includes('--dry-run');
const isRestore = process.argv.includes('--restore');

const frontTemplate = `<div class="cloze-wrap cloze-front">
  <div class="cloze-main">
    {{cloze:Text}}
  </div>
</div>`;

const backTemplate = `<div class="cloze-wrap cloze-back">
  <div class="cloze-main">
    {{cloze:Text}}
  </div>
  {{#Back Extra}}
  <div class="cloze-extra">
    {{Back Extra}}
  </div>
  {{/Back Extra}}
</div>`;

const stylingCss = `html,
body {
  height: auto;
  min-height: 100%;
  margin: 0;
  padding: 0;
}

body {
  display: block !important;
  justify-content: flex-start !important;
}

#qa {
  margin-top: 0 !important;
  vertical-align: top !important;
}

.card {
  font-family: "Hind Siliguri", "Noto Sans Bengali", "SolaimanLipi", "Segoe UI", Arial, sans-serif;
  font-size: 19px;
  line-height: 1.65;
  text-align: left;
  direction: ltr;
  color: #1e293b;
  margin: 0;
  padding: 16px;
}

.cloze-wrap,
.cloze-main,
.cloze-extra {
  box-sizing: border-box;
}

.cloze-wrap {
  max-width: 720px;
  margin: 0 auto 28px;
}

.cloze-main {
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  padding: 20px 22px;
}

.cloze-extra {
  margin-top: 14px;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  padding: 16px 20px;
  font-size: 16.5px;
  line-height: 1.6;
  color: #334155;
}

.cloze-front .cloze {
  font-weight: 700;
  color: #0284c7;
}

.cloze-back .cloze {
  font-weight: inherit;
  color: inherit;
}

img {
  max-width: 100%;
  height: auto;
  border-radius: 6px;
}

/* Night Mode */
.nightMode.card,
.nightMode .card {
  color: #e2e8f0;
}

.nightMode .cloze-main {
  border-color: #334155;
}

.nightMode .cloze-extra {
  border-color: #334155;
  color: #cbd5e1;
}

.nightMode .cloze-front .cloze {
  color: #38bdf8;
}

.nightMode .cloze-back .cloze {
  color: inherit;
}

@media (max-width: 480px) {
  .card {
    padding: 10px;
    font-size: 17.5px;
  }

  .cloze-main {
    padding: 16px;
  }

  .cloze-extra {
    padding: 14px 16px;
    font-size: 15.5px;
  }
}`;

async function callAnki(action, params = {}) {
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

async function main() {
  if (isRestore) {
    if (!fs.existsSync(BACKUP_PATH)) {
      throw new Error(`Backup not found at ${BACKUP_PATH}`);
    }
    const backup = JSON.parse(fs.readFileSync(BACKUP_PATH, 'utf8'));
    if (isDryRun) {
      console.log('[DRY RUN] Would restore Cloze template & styling from', BACKUP_PATH);
      return;
    }
    await callAnki('updateModelTemplates', {
      model: { name: MODEL_NAME, templates: backup.templates }
    });
    await callAnki('updateModelStyling', {
      model: { name: MODEL_NAME, css: backup.css }
    });
    console.log('Restored Cloze template & styling from', BACKUP_PATH);
    return;
  }

  const currentTemplates = await callAnki('modelTemplates', { modelName: MODEL_NAME });
  const currentStyling = await callAnki('modelStyling', { modelName: MODEL_NAME });

  if (isDryRun) {
    console.log('[DRY RUN] Current templates:', Object.keys(currentTemplates));
    console.log('[DRY RUN] Would backup to:', BACKUP_PATH);
    console.log('[DRY RUN] Would update Front, Back, and CSS for model:', MODEL_NAME);
    return;
  }

  if (!fs.existsSync(BACKUP_PATH)) {
    fs.mkdirSync(path.dirname(BACKUP_PATH), { recursive: true });
    fs.writeFileSync(
      BACKUP_PATH,
      JSON.stringify({ modelName: MODEL_NAME, templates: currentTemplates, css: currentStyling.css }, null, 2),
      'utf8'
    );
    console.log('Saved backup to', BACKUP_PATH);
  } else {
    console.log('Backup already exists at', BACKUP_PATH, '(preserving original)');
  }

  await callAnki('updateModelTemplates', {
    model: {
      name: MODEL_NAME,
      templates: {
        Cloze: {
          Front: frontTemplate,
          Back: backTemplate
        }
      }
    }
  });

  await callAnki('updateModelStyling', {
    model: {
      name: MODEL_NAME,
      css: stylingCss
    }
  });

  console.log('Updated Cloze template and styling successfully.');
}

main().catch((err) => {
  console.error(err.message);
  process.exit(1);
});
