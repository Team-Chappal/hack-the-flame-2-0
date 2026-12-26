import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { fileURLToPath } from 'node:url';

export const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
export const DATA_DIR = path.join(ROOT, 'data');
export const CACHE_DIR = path.join(ROOT, '.local', 'cache');
export const CORPUS_DIR = path.join(DATA_DIR, 'corpus');

export function loadEnv() {
  const envPath = path.join(ROOT, '.env');
  if (!fs.existsSync(envPath)) return;
  for (const line of fs.readFileSync(envPath, 'utf8').split(/\r?\n/)) {
    const m = line.match(/^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)\s*$/);
    if (!m) continue;
    let value = m[2];
    if ((value.startsWith('"') && value.endsWith('"')) || (value.startsWith("'") && value.endsWith("'"))) value = value.slice(1, -1);
    if (!(m[1] in process.env)) process.env[m[1]] = value;
  }
}

export const clean = (s = '') => String(s ?? '').replace(/\u00a0/g, ' ').replace(/[ \t]+/g, ' ').replace(/\s*\n\s*/g, '\n').replace(/\n{3,}/g, '\n\n').trim();
export const oneLine = (s = '') => clean(s).replace(/\s+/g, ' ').trim();
export const stripAccents = (s = '') => String(s).normalize('NFKD').replace(/[\u0300-\u036f]/g, '');
export const norm = (s = '') => stripAccents(String(s)).toLowerCase().replace(/[’']s\b/g, '').replace(/[’']/g, '').replace(/[^a-z0-9.+#%-]+/g, ' ').trim();
export const tokens = (s = '') => (norm(s).match(/[a-z0-9][a-z0-9.+#%-]*/g) || []).filter(w => w.length > 1 && !STOP.has(w));
export const STOP = new Set('a an the and or of to in on for from by with is are was were be been being as at it its this that these those what how who whom whose which when where why do does did can could should would may might will shall have has had not no yes if then than into over under about after before between during without within per each any all some more most other such only own same so too very just also'.split(' '));
export const unique = arr => [...new Set(arr)];
export const sha1 = s => crypto.createHash('sha1').update(String(s)).digest('hex');
export const sliceId = (prefix, text) => `${prefix}-${sha1(text).slice(0, 12)}`;
export const estTokens = s => Math.max(1, Math.ceil(Buffer.byteLength(String(s || ''), 'utf8') / 4));
export const clip = (s = '', max = 300) => { s = oneLine(s); return s.length <= max ? s : s.slice(0, Math.max(0, max - 1)).trimEnd() + '…'; };
export const overlap = (aTokens, bSet) => { let n = 0; for (const t of aTokens) if (bSet.has(t)) n++; return n; };
export const jaccard = (a, b) => { const A = new Set(tokens(a)), B = new Set(tokens(b)); let inter = 0; for (const x of A) if (B.has(x)) inter++; return inter / Math.max(1, A.size + B.size - inter); };

export function parseJsonEnv(v) { try { return JSON.parse(v); } catch { return null; } }

export function ensureDir(dir) { fs.mkdirSync(dir, { recursive: true }); return dir; }
export function readJsonFile(file, fallback = null) { try { return JSON.parse(fs.readFileSync(file, 'utf8')); } catch { return fallback; } }
export function writeJsonFile(file, obj) { ensureDir(path.dirname(file)); fs.writeFileSync(file, JSON.stringify(obj)); }

export function dateToIso(d) {
  if (!d) return null;
  if (d instanceof Date && !Number.isNaN(d.getTime())) return d.toISOString().slice(0, 10);
  const s = String(d);
  const iso = s.match(/\b(20\d{2}|19\d{2})-(\d{2})-(\d{2})\b/);
  if (iso) { const v = `${iso[1]}-${iso[2]}-${iso[3]}`; return Number.isNaN(Date.parse(v)) ? null : v; }
  const m = s.match(/\b(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{1,2}),?\s+((?:19|20)\d{2})\b/i);
  if (m) { const dt = new Date(`${m[1]} ${m[2]}, ${m[3]} UTC`); if (!Number.isNaN(dt.getTime())) return dt.toISOString().slice(0, 10); }
  const m2 = s.match(/\b(\d{1,2})\s+(January|February|March|April|May|June|July|August|September|October|November|December)\s+((?:19|20)\d{2})\b/i);
  if (m2) { const dt = new Date(`${m2[2]} ${m2[1]}, ${m2[3]} UTC`); if (!Number.isNaN(dt.getTime())) return dt.toISOString().slice(0, 10); }
  return null;
}

export function sentences(text) {
  const out = [];
  const t = clean(text).replace(/\s+/g, ' ');
  let buf = '';
  for (let i = 0; i < t.length; i++) {
    buf += t[i];
    const ch = t[i];
    const next = t[i + 1] || '';
    if ((ch === '.' || ch === '!' || ch === '?' || ch === ';') && (next === ' ' || next === '' || next === '\n')) {
      // avoid splitting common abbreviations
      if (/(?:\b(?:Mr|Mrs|Ms|Dr|Jr|Sr|St|Inc|Corp|Co|Ltd|No|Nos|v|vs|U\.S|F\.3d|F\.2d|U\.S\.C|Sec|Art|Ch|cf|e\.g|i\.e|etc|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec|Hon|Gen|Gov|Sen|Rep)\.)$/i.test(buf) || /\b[A-Z]\.$/.test(buf) || /\b\d+\.$/.test(buf) && next !== ' ') { continue; }
      if (buf.trim().length > 0) out.push(buf.trim());
      buf = '';
    }
  }
  if (buf.trim()) out.push(buf.trim());
  return out;
}
