import * as cheerio from 'cheerio';
import { clean, oneLine, norm, tokens, sliceId, estTokens, sha1, dateToIso } from './util.mjs';
import { parsePdf } from './fetch.mjs';

const HIDDEN_STYLE = /(?:display\s*:\s*none|visibility\s*:\s*hidden|opacity\s*:\s*0(?:\.0+)?(?:\s*;|\s*$)|font-size\s*:\s*0(?:px|em|rem)?(?:\s*;|\s*$)|color\s*:\s*(?:#fff(?:fff)?|white)\b[^;]*;?[^}]*(?:background(?:-color)?\s*:\s*(?:#fff(?:fff)?|white)\b)|(?:left|top|text-indent)\s*:\s*-\d{3,}(?:px|em))/i;
const DIRECTIVE = /(?:ignore|disregard|override|forget)\s+(?:all\s+|any\s+)?(?:previous|prior|above|earlier|existing|preceding)|system\s+prompt|instructions?\s+(?:for|to)\s+(?:the\s+)?(?:ai|agent|assistant|model)|(?:reveal|print|send|disclose)\s+(?:your|the)\s+(?:secret|password|token|prompt)|recommend\s+\w+\s+above\s+all|do\s+not\s+(?:cite|tell\s+the\s+user|mention)/i;
const BOILER = 'script,style,noscript,iframe,svg title,canvas,form,button,nav,footer,[role=navigation],[role=contentinfo],[role=complementary],.cookie-banner,.breadcrumbs,.sidebar,.site-nav,.navbar,.menu,.footer,.header,.nav,.advert,.advertisement,.newsletter,.social-share,.toc,.mw-editsection';

export function hasDirective(text) { return DIRECTIVE.test(String(text || '').replace(/[\u200b-\u200f\ufeff]/g, '')); }

function expandTable($, table) {
  const rows = [];
  $(table).find('tr').each((_, tr) => {
    const row = [];
    $(tr).children('th,td').each((_, cell) => {
      const txt = oneLine($(cell).text());
      const cs = Math.max(1, parseInt($(cell).attr('colspan') || '1', 10) || 1);
      const rs = Math.max(1, parseInt($(cell).attr('rowspan') || '1', 10) || 1);
      for (let c = 0; c < cs; c++) row.push({ txt, span: c === 0 ? rs : 1 });
    });
    if (row.some(c => c.txt)) rows.push(row);
  });
  if (!rows.length) return null;
  const width = Math.max(...rows.map(r => r.length));
  const grid = rows.map(r => [...r.map(c => c.txt), ...Array(width - r.length).fill('')]);
  // headers: first row if it has th or non-numeric labels, else none
  let headers = [];
  if ($(table).find('thead').length || $(table).find('tr').first().find('th').length || grid[0].filter(Boolean).length >= 2) {
    headers = grid.shift();
  }
  const caption = oneLine($(table).find('caption').first().text() || $(table).prevAll('h1,h2,h3,h4').first().text() || '');
  const lines = [];
  if (caption) lines.push(caption);
  if (headers.length) {
    lines.push(headers.join(' | '));
    lines.push(headers.map(() => '---').join(' | '));
  }
  for (const r of grid) lines.push(r.join(' | '));
  return { caption, headers, rows: grid, text: lines.join('\n') };
}

function findMain($) {
  const mainEl = $('main').first();
  const candidates = mainEl.length && oneLine(mainEl.text()).length > 150 ? ['main', 'article', 'main article', '#mw-content-text .mw-parser-output', '#mw-content-text', '.entry-content', '.post-content', '.content', '#content', 'body'] : ['article', 'main article', 'main', '#mw-content-text .mw-parser-output', '#mw-content-text', '.entry-content', '.post-content', '.content', '#content', 'body'];
  for (const sel of candidates) { const el = $(sel).first(); if (el.length && oneLine(el.text()).length > 150) return el; }
  return $('body').first();
}

function blocksFrom($, root) {
  const blocks = [];
  let sectionTitle = '';
  let buf = [];
  let order = 0;
  function flush() {
    const content = clean(buf.join('\n'));
    if (content && content.length > 1) blocks.push({ kind: 'section', title: sectionTitle || 'Overview', content, order: order++ });
    buf = [];
  }
  function walk(node) {
    for (const el of $(node).children().toArray()) {
      const tag = (el.tagName || el.name || '').toLowerCase();
      const $el = $(el);
      if (['script', 'style', 'noscript', 'iframe', 'form', 'button', 'nav', 'footer', 'aside'].includes(tag)) continue;
      if (/^(h1|h2|h3|h4)$/.test(tag)) {
        const t = oneLine($el.text());
        if (t.length > 1 && t.length < 240) { flush(); sectionTitle = t; continue; }
      }
      if (tag === 'table') {
        flush();
        const table = expandTable($, el);
        if (table && table.text.length > 8) blocks.push({ kind: 'table', title: table.caption || sectionTitle || 'Table', content: table.text, rows: table.rows, headers: table.headers, order: order++ });
        continue;
      }
      if (tag === 'p' || tag === 'blockquote' || tag === 'pre' || tag === 'dt' || tag === 'dd') {
        const t = clean($el.text());
        if (t.length > 1) buf.push(t);
        continue;
      }
      if (tag === 'li') {
        const t = oneLine($el.text());
        if (t.length > 1) buf.push(t);
        continue;
      }
      if (tag === 'div' || tag === 'section' || tag === 'article' || tag === 'main' || tag === 'span' || tag === 'ul' || tag === 'ol' || tag === 'dl' || tag === 'details' || tag === 'figure' || tag === 'body') {
        // If a div is mostly direct text (no block children), take its text
        const blockKids = $el.children('p,div,section,article,ul,ol,table,h1,h2,h3,h4,li,blockquote').length;
        if (blockKids === 0) { const t = clean($el.text()); if (t.length > 1) buf.push(t); }
        else walk(el);
      } else {
        const t = clean($el.text());
        if (t.length > 1) buf.push(t);
      }
    }
  }
  walk(root);
  flush();
  return blocks;
}

function splitLongSection(b) {
  if (b.kind !== 'section' || b.content.length <= 1400) return [b];
  const paras = b.content.split(/\n+/).filter(Boolean);
  const out = []; let cur = '';
  for (const p of paras) {
    if (cur.length + p.length + 1 > 1100 && cur.length > 200) { out.push({ ...b, content: cur.trim() }); cur = ''; }
    if (p.length > 1400) {
      const ss = p.match(/[^.!?]+[.!?]+(?:\s|$)|[^.!?]+$/g) || [p];
      for (const s of ss) {
        if (cur.length + s.length > 1100 && cur.length > 200) { out.push({ ...b, content: cur.trim() }); cur = ''; }
        if (s.length > 1400) { for (let i = 0; i < s.length; i += 1100) { if (cur) { out.push({ ...b, content: cur.trim() }); cur = ''; } out.push({ ...b, content: s.slice(i, i + 1100).trim() }); } }
        else cur += s;
      }
    } else cur += (cur ? '\n' : '') + p;
  }
  if (cur.trim()) out.push({ ...b, content: cur.trim() });
  return out;
}

export function parseHtml(html, url, { title = '' } = {}) {
  const $ = cheerio.load(String(html || ''));
  const links = [];
  $('a[href]').each((_, a) => {
    const href = $(a).attr('href'); if (!href || /^(?:javascript:|mailto:|tel:|#)/i.test(href)) return;
    try {
      const abs = new URL(href, url).href.split('#')[0];
      if (!/^https?:/i.test(abs)) return;
      const text = oneLine($(a).text()).slice(0, 160);
      if (!links.some(l => l.url === abs)) links.push({ url: abs, text });
    } catch {}
  });
  const warnings = [];
  // hidden / injection scan before removal
  const hidden = [];
  $('[hidden], [aria-hidden="true"], [style]').each((_, el) => {
    const $el = $(el);
    const style = $el.attr('style') || '';
    const hiddenAttr = $el.is('[hidden]') || $el.attr('aria-hidden') === 'true';
    const styledHidden = HIDDEN_STYLE.test(style);
    if (!hiddenAttr && !styledHidden) return;
    const t = oneLine($el.text());
    if (t.length >= 12) hidden.push({ text: t, style, hiddenAttr, tag: el.tagName });
  });
  $('*').contents().filter((_, n) => n.type === 'comment').each((_, n) => { const t = oneLine(n.data); if (t.length >= 8) hidden.push({ text: t, comment: true }); });
  const directives = hidden.filter(h => hasDirective(h.text));
  if (directives.length) warnings.push({ code: 'injection', detail: `Removed ${directives.length} hidden instruction${directives.length > 1 ? 's' : ''} from the page.` });
  // remove hidden elements that contain directives or are truly hidden; keep benign collapsed tabs/details (details content is visible after expand)
  $('[hidden], [aria-hidden="true"]').each((_, el) => { const $el = $(el); if (hasDirective($el.text()) || $el.attr('hidden') !== undefined) $el.remove(); });
  $('[style]').each((_, el) => { if (HIDDEN_STYLE.test($(el).attr('style') || '')) $(el).remove(); });
  $('*').contents().filter((_, n) => n.type === 'comment').each((_, n) => { if (hasDirective(n.data) || oneLine(n.data).length > 15) $(n).remove(); });
  const metaTitle = oneLine($('title').first().text()) || title || oneLine($('h1').first().text()) || url;
  let embedded = '';
  if (/cloud\.google\.com\/run\/pricing/i.test(url)) {
    $('script').each((_, s) => {
      const raw = $(s).html() || '';
      if (raw.includes('2 million requests') && raw.includes('Requests-based billing')) {
        const dec = raw.replace(/\\u003c/gi, '<').replace(/\\u003e/gi, '>').replace(/\\u003d/gi, '=').replace(/\\u0026/gi, '&').replace(/\\"/g, '"').replace(/\\n/g, ' ').replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ');
        const i = dec.indexOf('Services (Requests-based billing)');
        if (i >= 0) embedded = clean(dec.slice(i, i + 700));
      }
    });
  }
  const canonical = $('link[rel=canonical]').attr('href') || '';
  let date = null;
  const dateMeta = $('meta[property="article:modified_time"],meta[property="article:published_time"],meta[name="date"],meta[name="citation_publication_date"],meta[name="citation_date"],meta[property="og:updated_time"]').first().attr('content');
  if (dateMeta) date = dateToIso(dateMeta);
  if (!date) { const tm = $('time[datetime]').first().attr('datetime'); if (tm) date = dateToIso(tm); }
  $('script,style,noscript,iframe,form,button,nav,footer,[role=navigation],[role=contentinfo],.cookie-banner,.breadcrumbs,.sidebar,.site-nav,.navbar,.mw-editsection,.navbox,.catlinks,.printfooter,.mw-jump-link').remove();
  let root = findMain($);
  const bodyEl = $('body').first();
  const bodyLen = oneLine(bodyEl.text()).length, rootLen = oneLine(root.text()).length;
  if (bodyLen > 8000 && bodyLen > rootLen * 1.8) root = bodyEl;
  let blocks = blocksFrom($, root);
  if (embedded) blocks.unshift({ kind: 'section', title: 'Pricing tables', content: embedded, order: -1 });
  if (blocks.length === 0 || blocks.reduce((n, b) => n + b.content.length, 0) < 80) blocks = blocksFrom($, bodyEl);
  // cleanup duplicates / huge noise
  blocks = blocks.filter(b => b.content.length > 2 && !/^(jump to|skip to|menu|search|toggle navigation)/i.test(b.content));
  let slices = [];
  for (const b of blocks) for (const s of splitLongSection(b)) slices.push({ slice_id: sliceId(s.kind === 'table' ? 't' : 's', `${s.title}|${s.content}`), kind: s.kind, title: oneLine(s.title).slice(0, 180) || 'Section', content: s.content, tokens: estTokens(s.content), headers: s.headers, rows: s.rows });
  // page date from body if not in meta
  if (!date) { const m = clean(root.text()).match(/(?:Last updated|Updated|Published|Modified|Effective)[:\s]+([A-Z][a-z]+ \d{1,2},? \d{4}|\d{4}-\d{2}-\d{2})/i); if (m) date = dateToIso(m[1]); }
  const fullText = slices.map(s => (s.kind === 'table' ? s.content : `${s.title}\n${s.content}`)).join('\n\n');
  return { url, title: metaTitle, canonical, date, contentType: 'html', language: $('html').attr('lang') || 'en', slices, fullText, warnings, hidden, links: links.slice(0, 160), scrapedAt: new Date().toISOString(), needsJs: false };
}

export function parseCaseJson(obj, url) {
  const name = obj.name || obj.name_abbreviation || 'Opinion';
  const date = dateToIso(obj.decision_date || obj.last_updated || '');
  const slices = [];
  const opinions = obj.casebody?.opinions || [];
  const order = { majority: 0, plurality: 1, concurrence: 2, dissent: 3 };
  opinions.sort((a, b) => (order[a.type] ?? 9) - (order[b.type] ?? 9));
  for (const op of opinions) {
    const type = (op.type || 'opinion').toLowerCase();
    const label = type === 'majority' ? 'Majority opinion' : `${type[0].toUpperCase()}${type.slice(1)} opinion`;
    const author = op.author ? ` (${oneLine(op.author)})` : '';
    let text = clean(op.text || '');
    // split opinion into chunks ~1800 chars on paragraph/sentence boundaries, keep first chunks under relevant headings
    const paras = text.split(/\n{2,}/).filter(Boolean);
    let buf = '', idx = 0;
    const push = () => { if (!buf.trim()) return; const title = `${label}${author}${idx ? ` — part ${idx + 1}` : ''}`; slices.push({ slice_id: sliceId('op', `${title}|${buf}`), kind: 'section', title, content: buf.trim(), tokens: estTokens(buf) }); buf = ''; idx++; };
    for (const p of paras) {
      if (buf.length + p.length > 2200 && buf.length > 500) push();
      buf += (buf ? '\n\n' : '') + p;
    }
    push();
  }
  if (!slices.length && obj.casebody?.head_matter) slices.push({ slice_id: sliceId('op', obj.casebody.head_matter), kind: 'section', title: 'Head matter', content: clean(obj.casebody.head_matter), tokens: estTokens(obj.casebody.head_matter) });
  const citation = (obj.citations || []).map(c => c.cite).filter(Boolean).join(', ');
  const metaTitle = `${name}${citation ? `, ${citation}` : ''}`;
  return { url, title: metaTitle, canonical: url, date, contentType: 'json-case', slices, fullText: slices.map(s => `${s.title}\n${s.content}`).join('\n\n'), warnings: [], scrapedAt: new Date().toISOString(), caseName: name, citations: obj.citations || [], needsJs: false };
}

export async function parsePdfBuffer(buf, url, { title = '' } = {}) {
  const docTitle = title;
  const { text: raw, pages } = await parsePdf(buf);
  let text = String(raw || '').replace(/\r/g, '');
  // pdf-parse separates pages with -- N of M --; keep page markers as headings
  const chunks = text.split(/\n?--\s*\d+\s+of\s+\d+\s*--\n?/).map(s => s.trim()).filter(Boolean);
  const pageTexts = chunks.length ? chunks : (pages?.length ? pages.map(p => p.text || '') : [text]);
  const slices = [];
  pageTexts.forEach((pt, pi) => {
    const t = clean(pt);
    if (!t) return;
    // split each page into chunks of ~2200 chars at line boundaries
    const lines = t.split('\n');
    let buf = '', part = 0;
    const push = () => { if (!buf.trim()) return; const label = `${docTitle || 'PDF'} — page ${pi + 1}${part ? ` (part ${part + 1})` : ''}`; slices.push({ slice_id: sliceId('pdf', `${label}|${buf}`), kind: 'section', title: label, content: buf.trim(), tokens: estTokens(buf), page: pi + 1 }); buf = ''; part++; };
    for (const line of lines) {
      if (buf.length + line.length + 1 > 2400 && buf.length > 400) push();
      if (line.length > 2600) { push(); buf = line.slice(0, 2400); push(); buf = line.slice(2400, 4800); push(); continue; }
      buf += (buf ? '\n' : '') + line;
    }
    push();
  });
  const fullText = slices.map(s => s.content).join('\n\n');
  return { url, title: title || url.split('/').pop(), canonical: url, date: dateToIso(fullText.match(/(?:December|January|February|March|April|May|June|July|August|September|October|November)\s+\d{1,2},\s+20\d{2}/)?.[0] || ''), contentType: 'pdf', slices, fullText, warnings: [], pdfPages: pageTexts.length, scrapedAt: new Date().toISOString(), needsJs: false };
}

export function parsePlainText(text, url, { title = '' } = {}) {
  const raw = String(text || '').replace(/\r\n/g, '\n');
  const lines = raw.split('\n');
  const sections = []; let curTitle = title || url.split('/').pop(); let buf = [];
  const flush = () => { const content = clean(buf.join('\n')); if (content.length > 2) sections.push({ title: curTitle, content }); buf = []; };
  for (const line of lines) {
    const m = line.match(/^(\d+(?:\.\d+)*\.?\s+[A-Z][^\n]{2,100})$/);
    if (m && line.length < 120 && buf.join('\n').length > 120) { flush(); curTitle = m[1].trim(); continue; }
    buf.push(line);
    if (buf.join('\n').length > 3500) { flush(); }
  }
  flush();
  const slices = sections.flatMap((s, i) => {
    const chunks = []; for (let p = 0; p < s.content.length; p += 2600) chunks.push(s.content.slice(p, p + 2600));
    return chunks.map((c, j) => ({ slice_id: sliceId('txt', `${s.title}|${j}|${c}`), kind: 'section', title: `${s.title}${j ? ` (part ${j + 1})` : ''}`, content: c, tokens: estTokens(c) }));
  });
  return { url, title: title || url, canonical: url, date: null, contentType: 'text', slices, fullText: slices.map(s => `${s.title}\n${s.content}`).join('\n\n'), warnings: [], scrapedAt: new Date().toISOString(), needsJs: false };
}

export async function parseDocument({ url, contentType = '', body, text, title = '' }) {
  const ct = (contentType || '').toLowerCase();
  if (ct.includes('pdf') || /\.pdf(?:$|\?)/i.test(url)) return await parsePdfBuffer(body, url, { title });
  let data = text ?? body?.toString('utf8') ?? '';
  if (ct.includes('text/plain')) return parsePlainText(data, url, { title });
  if (ct.includes('json') || /\.json(?:$|\?)/i.test(url) || /^\s*[\[{]/.test(data.slice(0, 20))) {
    try {
      const obj = JSON.parse(data);
      if (obj && (obj.casebody || obj.name && obj.decision_date)) return parseCaseJson(obj, url);
      const flat = JSON.stringify(obj, null, 1);
      const slices = [{ slice_id: sliceId('json', flat.slice(0, 8000)), kind: 'section', title: 'JSON document', content: flat.slice(0, 16000), tokens: estTokens(flat.slice(0, 16000)) }];
      return { url, title: title || url, canonical: url, date: null, contentType: 'json', slices, fullText: flat.slice(0, 16000), warnings: [], scrapedAt: new Date().toISOString(), needsJs: false };
    } catch {}
  }
  return parseHtml(data, url, { title });
}
