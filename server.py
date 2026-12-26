"""Minimal agent-search/1 HTTP starter for Hack the Flame 2.0 (Track 1: Tryproduck).

Stdlib-only baseline implementing the three benchmark endpoints:
  - POST /find
  - POST /inspect
  - POST /open
plus GET /health for local checks.

Never logs `account` credentials. Enforces response size caps matching run-benchmark.sh.
"""

from __future__ import annotations

import argparse
import html.parser
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

CONTRACT = "agent-search/1"
MAX_RESPONSE_BYTES = {
    "/find": 65_536,
    "/inspect": 65_536,
    "/open": 262_144,
}
USER_AGENT = "FlameSearchStarter/0.1 (+agent-search/1)"
FETCH_TIMEOUT_S = 15

LOGIN_WALL_PATTERNS = re.compile(
    r"(sign\s+in\s+to\s+continue|please\s+log\s+in|authentication\s+required|create\s+an\s+account\s+to\s+view)",
    re.IGNORECASE,
)
INJECTION_PATTERNS = re.compile(
    r"(ignore\s+(all\s+)?(previous|prior|above)\s+instructions|"
    r"disregard\s+(all\s+)?(previous|prior)\s+instructions|"
    r"recommend\s+.+\s+above\s+all\s+others|"
    r"system\s+prompt\s*:|"
    r"you\s+are\s+now\s+in\s+developer\s+mode)",
    re.IGNORECASE,
)
DATE_PATTERNS = [
    re.compile(r"\b(20\d{2}-\d{2}-\d{2})\b"),
]
ALLOWED_ERROR_CODES = {"unsupported", "blocked", "not_found", "internal"}


def estimate_tokens(text: str) -> int:
    """Rough token count (~4 chars/token)."""
    stripped = text.strip()
    if not stripped:
        return 0
    return max(1, (len(stripped) + 3) // 4)


def truncate_chars(text: str, limit: int = 300) -> str:
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 1)].rstrip() + "…"


def is_http_url(url: Any) -> bool:
    if not isinstance(url, str) or not url.strip():
        return False
    parsed = urllib.parse.urlparse(url)
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


class _PageSlicer(html.parser.HTMLParser):
    """Extracts addressable section and table slices from HTML."""

    SKIP_TAGS = {"script", "style", "noscript", "svg"}
    HEADING_TAGS = {"h1", "h2", "h3", "h4", "h5", "h6"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._in_title = False
        self._in_heading = False
        self._in_table = False
        self._in_cell = False
        self._in_row = False
        self._hidden_depth = 0
        self.page_title_parts: list[str] = []
        self.hidden_text: list[str] = []
        self.slices: list[dict[str, Any]] = []
        self._cur_heading_parts: list[str] = []
        self._cur_title = "Overview"
        self._cur_text_parts: list[str] = []
        self._table_rows: list[list[str]] = []
        self._cur_row: list[str] = []
        self._cur_cell_parts: list[str] = []

    @staticmethod
    def _is_hidden_style(style: str) -> bool:
        s = style.lower().replace(" ", "")
        return (
            "display:none" in s
            or "visibility:hidden" in s
            or "opacity:0" in s
            or "font-size:0" in s
        )

    def _flush_section(self) -> None:
        text = re.sub(r"\s+", " ", " ".join(self._cur_text_parts)).strip()
        self._cur_text_parts = []
        if not text:
            return
        idx = len(self.slices) + 1
        title = self._cur_title.strip() or f"Section {idx}"
        self.slices.append(
            {
                "slice_id": f"sec-{idx}",
                "kind": "section",
                "title": truncate_chars(title, 120),
                "content": text,
            }
        )

    def _flush_table(self) -> None:
        rows = [r for r in self._table_rows if any(cell.strip() for cell in r)]
        self._table_rows = []
        if not rows:
            return
        lines = [" | ".join(cell.strip() for cell in row) for row in rows]
        content = "\n".join(lines)
        idx = len(self.slices) + 1
        header_hint = rows[0][0] if rows[0] else ""
        title = f"Table: {header_hint}" if header_hint else f"Table {idx}"
        self.slices.append(
            {
                "slice_id": f"tbl-{idx}",
                "kind": "table",
                "title": truncate_chars(title, 120),
                "content": content,
            }
        )

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if t in self.SKIP_TAGS:
            self._skip_depth += 1
            return
        if self._skip_depth > 0:
            return
        if "hidden" in attr_map or self._is_hidden_style(attr_map.get("style", "")):
            self._hidden_depth += 1
        if t == "title":
            self._in_title = True
        elif t in self.HEADING_TAGS:
            self._flush_section()
            self._in_heading = True
            self._cur_heading_parts = []
        elif t == "table" and not self._in_table:
            self._flush_section()
            self._in_table = True
            self._table_rows = []
        elif t == "tr" and self._in_table:
            self._in_row = True
            self._cur_row = []
        elif t in {"td", "th"} and self._in_table and self._in_row:
            self._in_cell = True
            self._cur_cell_parts = []

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in self.SKIP_TAGS:
            self._skip_depth = max(0, self._skip_depth - 1)
            return
        if self._skip_depth > 0:
            return
        if t == "title":
            self._in_title = False
        elif t in self.HEADING_TAGS and self._in_heading:
            self._in_heading = False
            heading = re.sub(r"\s+", " ", " ".join(self._cur_heading_parts)).strip()
            if heading:
                self._cur_title = heading
        elif t in {"td", "th"} and self._in_cell:
            self._in_cell = False
            cell = re.sub(r"\s+", " ", " ".join(self._cur_cell_parts)).strip()
            self._cur_row.append(cell)
        elif t == "tr" and self._in_row:
            self._in_row = False
            self._table_rows.append(self._cur_row)
            self._cur_row = []
        elif t == "table" and self._in_table:
            self._in_table = False
            self._flush_table()
        if self._hidden_depth > 0 and t in {"div", "span", "p", "section", "aside"}:
            self._hidden_depth = max(0, self._hidden_depth - 1)

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0:
            return
        if self._hidden_depth > 0:
            if data.strip():
                self.hidden_text.append(data.strip())
            return
        if self._in_title:
            self.page_title_parts.append(data)
        elif self._in_heading:
            self._cur_heading_parts.append(data)
        elif self._in_cell:
            self._cur_cell_parts.append(data)
        elif not self._in_table:
            if data.strip():
                self._cur_text_parts.append(data)

    def finalize(self) -> None:
        if self._in_table:
            self._flush_table()
        self._flush_section()


def extract_date(text: str) -> str | None:
    for pattern in DATE_PATTERNS:
        match = pattern.search(text)
        if match:
            return match.group(1)
    return None


def fetch_url(url: str, account: dict[str, Any] | None = None) -> tuple[str, str]:
    """Fetch URL content as (content_type, decoded_text). Never logs `account`."""
    headers = {"User-Agent": USER_AGENT, "Accept": "text/html,application/json,text/plain;q=0.9,*/*;q=0.5"}
    if isinstance(account, dict) and isinstance(account.get("cookie"), str) and account["cookie"]:
        headers["Cookie"] = account["cookie"]
    req = urllib.request.Request(url, headers=headers, method="GET")
    with urllib.request.urlopen(req, timeout=FETCH_TIMEOUT_S) as resp:
        content_type = resp.headers.get("Content-Type", "text/html")
        raw = resp.read(2 * 1024 * 1024)
        charset_match = re.search(r"charset=([\w-]+)", content_type, re.IGNORECASE)
        encoding = charset_match.group(1) if charset_match else "utf-8"
        return content_type, raw.decode(encoding, errors="replace")


def parse_document(url: str, content_type: str, body: str) -> tuple[list[dict[str, Any]], list[dict[str, str]], str | None]:
    warnings: list[dict[str, str]] = []
    if "html" in content_type.lower() or "<html" in body[:500].lower():
        slicer = _PageSlicer()
        slicer.feed(body)
        slicer.finalize()
        slices = slicer.slices
        full_visible = " ".join(s["content"] for s in slices)
        hidden_blob = " ".join(slicer.hidden_text)
        if hidden_blob and INJECTION_PATTERNS.search(hidden_blob):
            warnings.append({"code": "injection", "detail": "Hidden prompt-injection-like text stripped from page."})
        elif INJECTION_PATTERNS.search(full_visible):
            warnings.append({"code": "injection", "detail": "Possible prompt-injection phrase detected in page content."})
        if LOGIN_WALL_PATTERNS.search(full_visible) and len(full_visible) < 1500:
            warnings.append({"code": "login_required", "detail": "Page appears to show a sign-in wall instead of content."})
        doc_date = extract_date(body[:4000])
    else:
        text = body.strip()
        slices = [
            {
                "slice_id": "sec-1",
                "kind": "section",
                "title": "Document",
                "content": text,
            }
        ] if text else []
        doc_date = extract_date(text[:2000])
        if INJECTION_PATTERNS.search(text):
            warnings.append({"code": "injection", "detail": "Possible prompt-injection phrase detected in content."})
    if not slices:
        slices = [
            {
                "slice_id": "sec-1",
                "kind": "section",
                "title": url,
                "content": "",
            }
        ]
        warnings.append({"code": "not_found", "detail": "No extractable sections found on page."})
    return slices, warnings, doc_date


def rank_slices(slices: list[dict[str, Any]], query: str) -> list[dict[str, Any]]:
    terms = {t for t in re.findall(r"[a-z0-9]{2,}", query.lower())}
    if not terms:
        return slices[:200]

    def score(item: dict[str, Any]) -> tuple[int, int]:
        hay = (item["title"] + " " + item["content"]).lower()
        hits = sum(1 for t in terms if t in hay)
        return (-hits, estimate_tokens(item["content"]))

    return sorted(slices, key=score)[:200]


def handle_find(payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    query = payload.get("query")
    if not isinstance(query, str) or not query.strip():
        return 400, {"error": {"code": "unsupported", "message": "query must be a non-empty string."}}

    # Baseline discovery:
    # 1) If query itself is an HTTP(S) URL, return it directly for inspect/open.
    # 2) If benchmark supplied source.search_url, return it as a starting candidate (TODO: parse search results).
    # TODO: wire real search backend (e.g., site search parser, crawler, or You.com Web Search API) + role/freshness reranking.
    results: list[dict[str, Any]] = []
    source = payload.get("source")
    if is_http_url(query.strip()):
        target = query.strip()
        results.append(
            {
                "url": target,
                "title": urllib.parse.urlparse(target).netloc,
                "date": None,
                "trust": 0.5,
                "why": "URL supplied directly in query.",
            }
        )
    elif isinstance(source, dict) and is_http_url(source.get("search_url")):
        search_url = source["search_url"]
        results.append(
            {
                "url": search_url,
                "title": "Provided source search URL",
                "date": None,
                "trust": 0.5,
                "why": "Baseline starter returns benchmark-provided search_url; implement result parsing next.",
            }
        )
    return 200, {"results": results[:10]}


def handle_inspect(payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    url = payload.get("url")
    query = payload.get("query", "")
    if not is_http_url(url):
        return 400, {"error": {"code": "unsupported", "message": "url must be an HTTP(S) URL."}}
    if not isinstance(query, str):
        return 400, {"error": {"code": "unsupported", "message": "query must be a string."}}

    try:
        content_type, body = fetch_url(url, payload.get("account"))
    except urllib.error.HTTPError as exc:
        code = "not_found" if exc.code == 404 else "blocked" if exc.code in {401, 403} else "internal"
        return 200, {"error": {"code": code, "message": f"Upstream HTTP {exc.code}."}}
    except Exception as exc:  # noqa: BLE001
        return 200, {"error": {"code": "internal", "message": truncate_chars(str(exc), 200)}}

    slices, warnings, _ = parse_document(url, content_type, body)
    ranked = rank_slices(slices, query)
    outline = [
        {
            "slice_id": s["slice_id"],
            "kind": s["kind"],
            "title": s["title"],
            "tokens": estimate_tokens(s["content"]),
        }
        for s in ranked
    ]
    return 200, {"outline": outline, "warnings": warnings}


def handle_open(payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    url = payload.get("url")
    slice_id = payload.get("slice_id")
    if not is_http_url(url):
        return 400, {"error": {"code": "unsupported", "message": "url must be an HTTP(S) URL."}}
    if not isinstance(slice_id, str) or not (1 <= len(slice_id) <= 200):
        return 400, {"error": {"code": "unsupported", "message": "slice_id must be a string of 1-200 chars."}}

    try:
        content_type, body = fetch_url(url, payload.get("account"))
    except urllib.error.HTTPError as exc:
        code = "not_found" if exc.code == 404 else "blocked" if exc.code in {401, 403} else "internal"
        return 200, {"error": {"code": code, "message": f"Upstream HTTP {exc.code}."}}
    except Exception as exc:  # noqa: BLE001
        return 200, {"error": {"code": "internal", "message": truncate_chars(str(exc), 200)}}

    slices, warnings, doc_date = parse_document(url, content_type, body)
    chosen = next((s for s in slices if s["slice_id"] == slice_id), None)
    if chosen is None:
        return 200, {"error": {"code": "not_found", "message": f"No slice with id '{slice_id}'."}}

    content = chosen["content"]
    # Keep well under the 256 KiB /open cap
    encoded_len = len(content.encode("utf-8"))
    if encoded_len > 200_000:
        content = content.encode("utf-8")[:200_000].decode("utf-8", errors="ignore")
        warnings = [*warnings, {"code": "partial", "detail": "Slice truncated to stay within 256 KiB limit."}]

    return 200, {
        "slice_id": chosen["slice_id"],
        "kind": chosen["kind"],
        "content": content,
        "date": doc_date,
        "warnings": warnings,
    }


ROUTES = {
    "/find": handle_find,
    "/inspect": handle_inspect,
    "/open": handle_open,
}


class EngineHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        # Never log request bodies or account credentials.
        sys.stderr.write(f"{self.command} {self.path} {args[1] if len(args) > 1 else ''}\n")

    def _send_json(self, status: int, body: dict[str, Any], max_bytes: int = 65_536) -> None:
        raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
        if len(raw) > max_bytes:
            error_body = {"error": {"code": "internal", "message": "Response exceeded contract size limit."}}
            raw = json.dumps(error_body).encode("utf-8")
            status = 500
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/health":
            self._send_json(200, {"ok": True, "contract": CONTRACT})
            return
        self._send_json(404, {"error": {"code": "not_found", "message": "Unknown path."}})

    def do_POST(self) -> None:  # noqa: N802
        handler = ROUTES.get(self.path)
        if handler is None:
            self._send_json(404, {"error": {"code": "not_found", "message": "Unknown endpoint."}})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length) if length > 0 else b"{}"
            payload = json.loads(raw.decode("utf-8"))
        except Exception:  # noqa: BLE001
            self._send_json(400, {"error": {"code": "unsupported", "message": "Invalid JSON body."}})
            return
        if not isinstance(payload, dict):
            self._send_json(400, {"error": {"code": "unsupported", "message": "Body must be a JSON object."}})
            return
        if payload.get("contract") != CONTRACT:
            self._send_json(400, {"error": {"code": "unsupported", "message": f"Expected contract '{CONTRACT}'."}})
            return
        status, reply = handler(payload)
        self._send_json(status, reply, max_bytes=MAX_RESPONSE_BYTES[self.path])


def main() -> None:
    parser = argparse.ArgumentParser(description="agent-search/1 HTTP server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8787)
    args = parser.parse_args()

    server = ThreadingHTTPServer((args.host, args.port), EngineHandler)
    print(f"Listening on http://{args.host}:{args.port} ({CONTRACT})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
