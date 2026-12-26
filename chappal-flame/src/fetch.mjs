import { loadEnv, ROOT, dateToIso } from './util.mjs';
import path from 'node:path';
import { createRequire } from 'node:module';

loadEnv();
const require = createRequire(import.meta.url);
const UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36';
export const TEST_SITE = /\.sites\.hack\.produck\.dev$/i;
const PRIVATE_HOST = /^(localhost|127\.0\.0\.1|\[?::1\]?|10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.|169\.254\.)/i;

export function originOf(url) { try { return new URL(url).origin; } catch { return null; } }
export function allowedUrl(url) {
  try {
    const u = new URL(url);
    if (!/^https?:$/.test(u.protocol)) return false;
    if (PRIVATE_HOST.test(u.hostname) && process.env.ALLOW_PRIVATE !== '1') return false;
    return true;
  } catch { return false; }
}

export function cookieHeaderFor(jar, url) {
  try {
    const u = new URL(url);
    const vals = jar?.get?.(u.origin) || [];
    return vals.map(c => `${c.name}=${c.value}`).join('; ');
  } catch { return ''; }
}

export class CookieJar {
  constructor() { this.map = new Map(); }
  add(origin, setCookies = []) {
    if (!this.map.has(origin)) this.map.set(origin, new Map());
    const m = this.map.get(origin);
    for (const raw of setCookies) {
      const first = String(raw).split(';')[0];
      const i = first.indexOf('=');
      if (i <= 0) continue;
      const name = first.slice(0, i).trim();
      const value = first.slice(i + 1).trim();
      m.set(name, { name, value });
    }
  }
  addRaw(origin, raw) {
    if (!this.map.has(origin)) this.map.set(origin, new Map());
    const m = this.map.get(origin);
    let str = String(raw || '').trim();
    if (!str) return;
    if (/^cookie:\s*/i.test(str)) str = str.replace(/^cookie:\s*/i, '');
    if (str.startsWith('[') || str.startsWith('{')) {
      try {
        const arr = JSON.parse(str);
        for (const c of Array.isArray(arr) ? arr : [arr]) if (c && c.name) m.set(String(c.name), { name: String(c.name), value: String(c.value ?? '') });
        return;
      } catch {}
    }
    const reserve = /^(?:path|domain|expires|max-age|secure|httponly|samesite|partitioned|priority)$/i;
    for (const part of str.split(';')) {
      const i = part.indexOf('=');
      if (i <= 0) continue;
      const name = part.slice(0, i).trim(), value = part.slice(i + 1).trim();
      if (name && !reserve.test(name)) m.set(name, { name, value });
    }
  }
  values(origin) { return [...(this.map.get(origin)?.values() || [])]; }
  clone() { const j = new CookieJar(); for (const [o, m] of this.map) j.map.set(o, new Map(m)); return j; }
}

export async function rawFetch(url, { method = 'GET', headers = {}, body, timeoutMs = 15000, maxBytes = 25 * 1024 * 1024, jar = null, redirect = 'follow' } = {}) {
  if (!allowedUrl(url)) throw Object.assign(new Error('Blocked URL'), { code: 'blocked' });
  let current = url;
  let methodNow = method;
  let bodyNow = body;
  const baseHeaders = { 'user-agent': UA, 'accept': 'text/html,application/xhtml+xml,application/json,application/pdf;q=0.9,*/*;q=0.8', 'accept-language': 'en-US,en;q=0.9', ...headers };
  for (let hop = 0; hop <= 6; hop++) {
    const cookie = jar ? cookieHeaderFor(jar, current) : '';
    const h = { ...baseHeaders, ...(cookie ? { cookie } : {}) };
    const res = await fetch(current, { method: methodNow, headers: h, body: bodyNow, redirect: 'manual', signal: AbortSignal.timeout(timeoutMs) });
    if (jar) jar.add(new URL(current).origin, typeof res.headers.getSetCookie === 'function' ? res.headers.getSetCookie() : (res.headers.get('set-cookie') ? [res.headers.get('set-cookie')] : []));
    if ([301, 302, 303, 307, 308].includes(res.status) && res.headers.get('location') && redirect !== 'manual') {
      const next = new URL(res.headers.get('location'), current).href;
      if (!allowedUrl(next)) throw Object.assign(new Error('Blocked redirect'), { code: 'blocked' });
      current = next;
      if (res.status === 303 || ((res.status === 301 || res.status === 302) && methodNow === 'POST')) { methodNow = 'GET'; bodyNow = undefined; }
      continue;
    }
    const ab = await res.arrayBuffer();
    const buf = Buffer.from(ab);
    if (buf.length > maxBytes) throw Object.assign(new Error('Response too large'), { code: 'too_large' });
    const ct = (res.headers.get('content-type') || '').toLowerCase();
    return { url: current, status: res.status, headers: res.headers, contentType: ct, body: buf, text: buf.toString('utf8'), lastModified: res.headers.get('last-modified') };
  }
  throw Object.assign(new Error('Too many redirects'), { code: 'blocked' });
}

let chromePath = null;
export function findChrome() {
  if (chromePath !== null) return chromePath;
  const fs = require('node:fs');
  const candidates = [
    process.env.CHROME_PATH,
    'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
    'C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe',
    'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',
    'C:\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe',
    '/usr/bin/google-chrome', '/usr/bin/chromium', '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  ].filter(Boolean);
  chromePath = candidates.find(p => { try { return fs.existsSync(p); } catch { return false; } }) || false;
  return chromePath;
}

let browserPromise = null;
async function getBrowser() {
  if (!browserPromise) {
    const { chromium } = await import('playwright-core');
    const exe = findChrome();
    browserPromise = chromium.launch({ headless: true, executablePath: exe || undefined, args: ['--no-sandbox', '--disable-dev-shm-usage'] }).catch(e => { browserPromise = null; throw e; });
  }
  return browserPromise;
}

export async function renderPage(url, { jar = null, timeoutMs = 12000, waitMs = 1500 } = {}) {
  let browser;
  try { browser = await getBrowser(); } catch { return null; }
  const ctx = await browser.newContext({ userAgent: UA, locale: 'en-US' });
  try {
    if (jar) {
      const cookies = [];
      for (const [origin, m] of jar.map) {
        const u = new URL(origin);
        for (const c of m.values()) cookies.push({ name: c.name, value: c.value, domain: u.hostname, path: '/' });
      }
      if (cookies.length) await ctx.addCookies(cookies);
    }
    const page = await ctx.newPage();
    let lastResp = null;
    page.on('response', r => { if (r.url() === url || r.url().startsWith(url.split('#')[0])) lastResp = r; });
    await page.goto(url, { waitUntil: 'domcontentloaded', timeout: timeoutMs });
    try { await page.waitForLoadState('networkidle', { timeout: 3500 }); } catch {}
    await page.waitForTimeout(waitMs);
    const html = await page.content();
    return { url: page.url(), html, status: 200 };
  } catch { return null; }
  finally { try { await ctx.close(); } catch {} }
}

export async function closeBrowser() { if (browserPromise) { try { const b = await browserPromise; await b.close(); } catch {} browserPromise = null; } }

export async function fetchWithJar(url, { jar = null, timeoutMs = 15000, maxBytes = 25 * 1024 * 1024, headers = {} } = {}) {
  try {
    return await rawFetch(url, { jar, timeoutMs, maxBytes, headers });
  } catch (e) {
    if (e.name === 'TimeoutError' || /aborted|timeout/i.test(e.message)) throw Object.assign(new Error('Request timed out'), { code: 'timeout' });
    throw e;
  }
}

export async function loginWithAccount(account, targetUrl) {
  const jar = new CookieJar();
  if (!account || typeof account !== 'object') return { jar, ok: false, debug: { noAccount: true } };
  const loginUrl = account.login_url || targetUrl;
  const origin = originOf(loginUrl) || originOf(targetUrl);
  const targetOrigin = originOf(targetUrl);
  const safeUrl = (u) => { try { const x = new URL(u); return x.origin + x.pathname; } catch { return 'bad-url'; } };
  const debug = {
    hasCookie: !!account.cookie, hasUser: !!account.username, hasPass: !!account.password,
    loginUrl: safeUrl(loginUrl), targetUrl: safeUrl(targetUrl), cookieLen: account.cookie ? String(account.cookie).length : 0,
    tried: [], formFound: false, actionPath: '', postStatus: null, finalPath: '', hasPasswordField: null, loginTitle: null, errors: 0,
  };
  if (account.cookie) {
    if (origin) jar.addRaw(origin, account.cookie);
    if (targetOrigin && targetOrigin !== origin) jar.addRaw(targetOrigin, account.cookie);
  }
  const hasCreds = !!(account.username || account.password);
  let formOk = false;
  if (hasCreds) {
    try {
      const { load } = await import('cheerio');
      const candidates = [...new Set([loginUrl, origin ? origin + '/login' : null, targetUrl].filter(Boolean))];
      for (const lu of candidates) {
        try {
          debug.tried.push(safeUrl(lu) + (new URL(lu).search ? '?' + new URL(lu).search.slice(1, 30) : ''));
          const get = await rawFetch(lu, { jar, timeoutMs: 10000 });
          const $ = load(get.text);
          const form = $('form').filter((_, el) => $(el).find('input[type=password]').length > 0).first();
          if (!form.length) continue;
          debug.formFound = true;
          const pageUrl = get.url || lu;
          const action = new URL(form.attr('action') || pageUrl, pageUrl).href;
          debug.actionPath = safeUrl(action);
          const actionOrigin = originOf(action);
          if (actionOrigin !== origin && actionOrigin !== targetOrigin) break;
          const fields = {};
          form.find('input,select,textarea').each((_, el) => {
            const name = $(el).attr('name'); if (!name) return;
            const type = ($(el).attr('type') || 'text').toLowerCase();
            if (type === 'password') fields[name] = account.password || '';
            else if (type === 'submit' || type === 'button' || type === 'checkbox' || type === 'radio') { if ($(el).attr('checked') !== undefined) fields[name] = $(el).attr('value') || 'on'; }
            else if (type === 'hidden') fields[name] = $(el).attr('value') || '';
            else if (/user|email|login|name/i.test(name)) fields[name] = account.username || '';
            else fields[name] = $(el).attr('value') || '';
          });
          const params = new URLSearchParams(fields);
          const method = (form.attr('method') || 'post').toUpperCase();
          const resp = method === 'GET'
            ? await rawFetch(action + '?' + params.toString(), { jar, timeoutMs: 10000 })
            : await rawFetch(action, { method: 'POST', jar, headers: { 'content-type': 'application/x-www-form-urlencoded', referer: pageUrl, origin: originOf(pageUrl) }, body: params.toString(), timeoutMs: 10000 });
          debug.postStatus = resp.status;
          debug.finalPath = safeUrl(resp.url || action);
          debug.hasPasswordField = /<input[^>]+type=["']password["']/i.test(resp.text || '');
          debug.loginTitle = /<title>[^<]*(?:sign in|log in|login)[^<]*<\/title>/i.test(resp.text || '');
          if (resp.status < 400 && (!debug.hasPasswordField || !debug.loginTitle)) { formOk = true; break; }
        } catch (e) { debug.errors++; /* try the next candidate */ }
      }
    } catch { /* fall through to cookie-only */ }
  }
  return { jar, ok: formOk || !!account.cookie, origin: origin || targetOrigin, debug };
}

export async function parsePdf(buffer) {
  const { PDFParse } = require('pdf-parse');
  const parser = new PDFParse({ data: new Uint8Array(buffer) });
  try {
    const textRes = await parser.getText();
    let tables = [];
    try {
      const tabs = await parser.getTable();
      tables = Array.isArray(tabs) ? tabs : (tabs?.tables || tabs?.mergedTables || []);
    } catch {}
    return { text: textRes?.text || '', pages: textRes?.pages || [], tables };
  } finally { try { await parser.destroy(); } catch {} }
}
