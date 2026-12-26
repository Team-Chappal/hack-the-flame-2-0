import fs from 'node:fs';
import path from 'node:path';
import { DATA_DIR, CORPUS_DIR, ensureDir, readJsonFile, writeJsonFile, sha1, clean, tokens, unique, oneLine } from '../src/util.mjs';
import { fetchWithJar } from '../src/fetch.mjs';
import { parseDocument } from '../src/parse.mjs';

const sources = readJsonFile(path.join(DATA_DIR, 'sources.json'), []);
ensureDir(CORPUS_DIR);
const only = process.argv.slice(2).filter(x => !x.startsWith('--'));
const force = process.argv.includes('--force');
const queue = sources.filter(s => !only.length || only.some(o => String(s.id) === o || s.url.includes(o)));
const indexFile = path.join(CORPUS_DIR, 'index.json');
let index = readJsonFile(indexFile, { docs: [] });
const byUrl = new Map(index.docs.map(d => [d.url, d]));

async function fetchOne(src) {
  const slug = `${String(src.id).padStart(2, '0')}-${sha1(src.url).slice(0, 8)}`;
  const outFile = path.join(CORPUS_DIR, `${slug}.json`);
  if (!force && fs.existsSync(outFile)) {
    const old = readJsonFile(outFile);
    if (old && old.slices?.length) { console.log(`SKIP ${src.id} ${src.url} slices=${old.slices.length}`); return; }
  }
  let lastErr;
  for (let attempt = 0; attempt < 3; attempt++) {
    try {
      let res;
      try {
        res = await fetchWithJar(src.url, { timeoutMs: 30000, maxBytes: 40 * 1024 * 1024 });
      } catch (e) {
        // retry once on timeout
        if (attempt < 1) { await new Promise(r => setTimeout(r, 1200)); res = await fetchWithJar(src.url, { timeoutMs: 45000, maxBytes: 40 * 1024 * 1024 }); } else throw e;
      }
      if (res.status === 404 || res.status === 410) throw new Error(`HTTP ${res.status}`);
      if (res.status >= 400) throw new Error(`HTTP ${res.status}`);
      const doc = await parseDocument({ url: res.url || src.url, contentType: res.contentType, body: res.body, title: src.title });
      doc.id = src.id; doc.sourceTitle = src.title; doc.requestedUrl = src.url; doc.slug = slug;
      if (!doc.slices?.length) throw new Error('no slices');
      doc.textLen = doc.fullText?.length || 0;
      writeJsonFile(outFile, doc);
      const summary = { id: src.id, slug, url: src.url, finalUrl: res.url || src.url, title: doc.title || src.title, sourceTitle: src.title, date: doc.date || null, contentType: doc.contentType, pageType: doc.contentType, slices: doc.slices.length, textLen: doc.textLen, keywords: unique(doc.slices.slice(0, 12).flatMap(s => tokens(`${s.title} ${s.content.slice(0, 500)}`))).slice(0, 60), fetchedAt: new Date().toISOString() };
      index.docs = index.docs.filter(d => d.url !== src.url);
      index.docs.push(summary);
      writeJsonFile(indexFile, index);
      console.log(`OK ${src.id} ${slug} ${doc.contentType} slices=${doc.slices.length} text=${doc.textLen} ${src.url}`);
      return;
    } catch (e) { lastErr = e; await new Promise(r => setTimeout(r, 800)); }
  }
  const failFile = path.join(CORPUS_DIR, `${slug}.error.txt`);
  fs.writeFileSync(failFile, `${src.url}\n${lastErr?.stack || lastErr}`);
  console.log(`FAIL ${src.id} ${src.url} :: ${lastErr?.message}`);
}

let idx = 0;
async function worker() {
  while (idx < queue.length) {
    const src = queue[idx++];
    await fetchOne(src);
  }
}
await Promise.all(Array.from({ length: Math.min(4, queue.length) }, worker));
console.log('DONE index docs', index.docs.length);
