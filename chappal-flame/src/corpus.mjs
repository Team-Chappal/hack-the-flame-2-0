import fs from 'node:fs';
import path from 'node:path';
import { CORPUS_DIR, readJsonFile, norm } from './util.mjs';

let corpus = null;
const byKey = new Map();

export function initCorpus() {
  if (corpus) return corpus;
  const idx = readJsonFile(path.join(CORPUS_DIR, 'index.json'), { docs: [] });
  corpus = [];
  for (const s of idx.docs || []) {
    const p = path.join(CORPUS_DIR, `${s.slug}.json`);
    if (!fs.existsSync(p)) continue;
    const doc = readJsonFile(p);
    if (!doc?.slices?.length) continue;
    doc.slug = s.slug; doc.id = s.id; doc.sourceTitle = s.sourceTitle || doc.sourceTitle; doc.requestedUrl = s.url; doc.keywords = s.keywords || [];
    corpus.push(doc);
    for (const u of [s.url, s.finalUrl, doc.url, doc.canonical].filter(Boolean)) {
      byKey.set(u, doc);
      byKey.set(u.replace(/\/$/, ''), doc);
      byKey.set(u.replace(/^https?:\/\//, ''), doc);
    }
  }
  return corpus;
}

export function getCorpusDoc(url) {
  initCorpus();
  if (!url) return null;
  const variants = [url, url.replace(/\/$/, ''), url.replace(/^https?:\/\//, '')];
  for (const v of variants) if (byKey.has(v)) return byKey.get(v);
  // compare normalized urls ignoring query/hash
  try {
    const u = new URL(url); u.hash = '';
    const bare = u.origin + u.pathname.replace(/\/$/, '');
    for (const d of corpus) {
      for (const x of [d.url, d.requestedUrl, d.canonical]) {
        if (!x) continue;
        try { const y = new URL(x); y.hash = ''; if (y.origin + y.pathname.replace(/\/$/, '') === bare) return d; } catch {}
      }
    }
  } catch {}
  return null;
}

export function corpusList() { return initCorpus(); }
