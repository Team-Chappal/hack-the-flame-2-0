import http from 'node:http';
import { loadEnv, ensureDir } from './src/util.mjs';
import { createEngine } from './src/engine.mjs';
import fs from 'node:fs';
import path from 'node:path';

loadEnv();
const args = process.argv.slice(2);
const portArg = args.indexOf('--port');
const PORT = Number(portArg >= 0 ? args[portArg + 1] : (process.env.PORT || 8787));
const engine = await createEngine();
ensureDir(path.join(process.cwd(), 'logs'));
const ERROR = (code, message) => ({ error: { code, message } });

function send(res, obj, status = 200) {
  if (res.writableEnded) return;
  const body = JSON.stringify(obj);
  res.writeHead(status, { 'content-type': 'application/json; charset=utf-8', 'content-length': Buffer.byteLength(body), 'cache-control': 'no-store' });
  res.end(body);
}

const server = http.createServer(async (req, res) => {
  try {
    const url = new URL(req.url, 'http://127.0.0.1');
    if (req.method === 'GET' && (url.pathname === '/' || url.pathname === '/health')) return send(res, { ok: true, service: 'chappal-agent-search', contract: 'agent-search/1', endpoints: ['/find', '/inspect', '/open'] });
    if (req.method !== 'POST') return send(res, ERROR('unsupported', 'Use POST /find, /inspect or /open.'));
    if (!['/find', '/inspect', '/open'].includes(url.pathname)) return send(res, ERROR('not_found', 'No such endpoint.'));
    const chunks = []; let size = 0;
    for await (const c of req) { size += c.length; if (size > 131072) return send(res, ERROR('unsupported', 'Request body is too large.')); chunks.push(c); }
    let body;
    try { body = JSON.parse(Buffer.concat(chunks).toString('utf8')); } catch { return send(res, ERROR('unsupported', 'Request body must be valid JSON.')); }
    if (!body || typeof body !== 'object' || Array.isArray(body)) return send(res, ERROR('unsupported', 'Request body must be a JSON object.'));
    if (body.contract !== 'agent-search/1') return send(res, ERROR('unsupported', 'Expected contract "agent-search/1".'));
    let out;
    if (url.pathname === '/find') out = await engine.find(body);
    else if (url.pathname === '/inspect') out = await engine.inspect(body);
    else out = await engine.open(body);
    return send(res, out);
  } catch (e) {
    try { fs.appendFileSync(path.join(process.cwd(), 'logs', 'errors.log'), `${new Date().toISOString()} ${e?.stack || e}\n`); } catch {}
    return send(res, ERROR('internal', 'The request could not be completed.'));
  }
});
server.requestTimeout = 30000;
server.headersTimeout = 10000;
server.listen(PORT, '127.0.0.1', () => console.log(`chappal-agent-search listening on 127.0.0.1:${PORT}`));
process.on('SIGTERM', () => server.close(() => process.exit(0)));
process.on('SIGINT', () => server.close(() => process.exit(0)));
