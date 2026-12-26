import { rawFetch, cookieHeaderFor } from './fetch.mjs';
import { clean, oneLine, tokens, dateToIso, clip, unique, norm } from './util.mjs';

export function fillSearchUrl(template, query, role = null) {
  if (!template) return [];
  const qEnc = encodeURIComponent(query || '');
  const rEnc = encodeURIComponent(role || '');
  if (/\{(?:query|q|searchTerms|search_term|search)\}|%s/i.test(template) || /\{role\}/i.test(template)) {
    return [template
      .replace(/\{(?:query|q|searchTerms|search_term|search)\}/gi, qEnc)
      .replace(/\{role\}/gi, rEnc)
      .replace(/%s/g, (m, off, str) => /role/i.test(str.slice(Math.max(0, off - 12), off)) ? rEnc : qEnc)];
  }
  let u;
  try { u = new URL(template); } catch { return []; }
  const params = [...u.searchParams.entries()];
  let filled = false;
  const updated = [];
  for (const [k, v] of params) {
    const kl = k.toLowerCase();
    if (!v && !filled && ['q', 'query', 's', 'search', 'term', 'keywords', 'keyword'].includes(kl)) { updated.push([k, query]); filled = true; }
    else if (!v && role && kl === 'role') { updated.push([k, role]); }
    else updated.push([k, v]);
  }
  if (!filled) {
    const hasQ = updated.some(([k, v]) => ['q', 'query', 's', 'search', 'term', 'keywords', 'keyword'].includes(k.toLowerCase()) && v);
    if (!hasQ) updated.push(['q', query]);
  }
  if (role && !updated.some(([k]) => k.toLowerCase() === 'role')) updated.push(['role', role]);
  const out = new URL(u.href); out.search = ''; for (const [k, v] of updated) out.searchParams.append(k, v);
  return [out.href];
}

export function extractSearchHits(payload, baseUrl) {
  const hits = [];
  const seen = new Set();
  const add = (rawUrl, title, snippet, date, extra = {}) => {
    if (!rawUrl) return;
    let url; try { url = new URL(String(rawUrl).trim(), baseUrl).href; } catch { return; }
    if (!/^https?:/i.test(url)) return;
    url = url.split('#')[0];
    if (seen.has(url)) return;
    seen.add(url);
    hits.push({ url, title: oneLine(title || url).slice(0, 220) || url, snippet: oneLine(snippet || '').slice(0, 800), date: dateToIso(date || '') || oneLine(snippet || '').match(/\b20\d{2}-\d{2}-\d{2}\b/)?.[0] || null, ...extra });
  };
  let data = null;
  if (typeof payload !== 'string') data = payload;
  else { try { data = JSON.parse(payload); } catch {} }
  if (data != null) {
    const visit = (node) => {
      if (Array.isArray(node)) { node.forEach(visit); return; }
      if (!node || typeof node !== 'object') return;
      const low = {}; for (const [k, v] of Object.entries(node)) low[k.toLowerCase()] = v;
      const url = ['url', 'link', 'href', 'permalink', 'uri', 'path'].map(k => low[k]).find(v => typeof v === 'string' && v.trim());
      if (url) {
        const pick = (...keys) => { for (const k of keys) { const v = low[k]; if (typeof v === 'string' && v.trim()) return v; if (v && typeof v === 'object') return JSON.stringify(v); } return ''; };
        add(url, pick('title', 'name', 'heading'), pick('snippet', 'description', 'summary', 'excerpt', 'content', 'text'), pick('published_date', 'date', 'updated_at', 'updated', 'modified', 'published', 'datePublished', 'dateModified', 'page_age'), { score: typeof low.score === 'number' ? low.score : undefined });
      }
      for (const v of Object.values(node)) if (v && typeof v === 'object') visit(v);
    };
    visit(data);
    return hits;
  }
  // HTML anchor parsing
  return hits;
}

const STOP_FOR_HREF = /\/(?:login|signin|sign-in|logout|signup|register|cart|account|help|privacy|terms|about|contact|search)(?:\/|$|\?)/i;
export function parseHtmlSearchHits(html, baseUrl) {
  const hits = [];
  const seen = new Set();
  const base = new URL(baseUrl);
  const links = [...String(html).matchAll(/<a\b[^>]*href\s*=\s*["']([^"']+)["'][^>]*>([\s\S]*?)<\/a>/gi)];
  for (const m of links) {
    let href; try { href = new URL(m[1], baseUrl).href; } catch { continue; }
    if (!/^https?:/i.test(href)) continue;
    href = href.split('#')[0];
    if (seen.has(href)) continue;
    const text = clean(m[2].replace(/<[^>]+>/g, ' '));
    if (text.length < 3) continue;
    if (STOP_FOR_HREF.test(new URL(href).pathname) && href === baseUrl) continue;
    // skip nav-ish links when page has many article tags
    seen.add(href);
    // get surrounding context
    const idx = m.index;
    const around = clean(String(html).slice(Math.max(0, idx - 150), Math.min(String(html).length, idx + m[0].length + 350)).replace(/<[^>]+>/g, ' '));
    hits.push({ url: href, title: text.slice(0, 220), snippet: around.slice(0, 600), date: oneLine(around).match(/\b20\d{2}-\d{2}-\d{2}\b/)?.[0] || null });
  }
  // Prefer results that look like articles/list items (not nav); rank by contextual markers
  return hits.map((h, i) => ({ ...h, _i: i })).filter(h => !/^\s*(home|about|contact|login|sign in|register|privacy|terms)\s*$/i.test(h.title) || h.url !== baseUrl).sort((a, b) => {
    const score = h => (/result|article|post|entry|item|card|snippet/i.test(h.snippet) ? 2 : 0) + (h.snippet.length > 80 ? 1 : 0) - h._i * 0.002;
    return score(b) - score(a);
  }).map(({ _i, ...h }) => h);
}

export async function siteSearch(searchUrl, query, { role = null, jar = null, timeoutMs = 12000 } = {}) {
  const urls = fillSearchUrl(searchUrl, query, role);
  // also try without role param if first fails / returns too little
  const plainUrls = fillSearchUrl(searchUrl, query, role ? null : role).filter(u => !urls.includes(u));
  let best = [];
  for (const u of [...urls, ...plainUrls]) {
    try {
      const res = await rawFetch(u, { jar, timeoutMs, maxBytes: 4 * 1024 * 1024 });
      if (res.status >= 400) continue;
      let hits = [];
      if ((res.contentType || '').includes('json') || /^\s*[\[{]/.test(res.text.slice(0, 30))) hits = extractSearchHits(res.text, res.url || u);
      if (!hits.length) hits = parseHtmlSearchHits(res.text, res.url || u);
      // exclude self search page and home page
      hits = hits.filter(h => { try { const x = new URL(h.url), b = new URL(res.url || u); return !(x.origin === b.origin && (x.pathname === b.pathname || x.pathname === '/')); } catch { return false; } });
      if (hits.length > best.length) best = hits;
      if (best.length >= 5) break;
    } catch {}
  }
  return best;
}

export async function tavilySearch(query, { role = null, maxResults = 8, freshness = null, includeDomains = null, timeoutMs = 12000 } = {}) {
  const key = process.env.TAVILY_API_KEY;
  if (!key) return [];
  const body = { api_key: key, query: role ? `${query}` : query, max_results: maxResults, search_depth: 'basic', include_answer: false, include_raw_content: false };
  if (freshness?.max_age_days) { const d = new Date(Date.now() - freshness.max_age_days * 86400000).toISOString().slice(0, 10); body.start_date = d; }
  if (includeDomains?.length) body.include_domains = includeDomains;
  try {
    const res = await fetch('https://api.tavily.com/search', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body), signal: AbortSignal.timeout(timeoutMs) });
    if (!res.ok) return [];
    const data = await res.json();
    return (data.results || []).map(r => ({ url: r.url, title: oneLine(r.title || r.url), snippet: oneLine(r.content || r.snippet || '').slice(0, 900), date: dateToIso(r.published_date || r.publishedDate || '') || null, score: r.score }));
  } catch { return []; }
}
