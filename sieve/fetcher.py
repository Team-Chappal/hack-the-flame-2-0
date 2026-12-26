"""3-tier zero-waste fetcher: Cache -> httpx (20 MB) -> CSRF/cookie login -> embedded JSON / Playwright.

Never logs `account` credentials, passwords, or cookies.
Enforces strict per-stage budgets so calls finish cleanly before the 20s benchmark timeout.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
import urllib.parse
from typing import Any

import httpx
from lxml import html as lxml_html

from sieve.cache import DOC_CACHE, FetchedDoc
from sieve.models import (
    BROWSER_USER_AGENT,
    MAX_FETCH_BYTES,
    USER_AGENT,
    account_cache_key,
    canonical_url,
    is_benchmark_private_host,
    make_warning,
    scrub_secrets,
)
from sieve.security import looks_like_login_wall

TIER1_TIMEOUT_S = 6.0
TIER2_TIMEOUT_S = 5.0
TIER3_BROWSER_TIMEOUT_S = 7.5
TOTAL_BUDGET_S = 14.5

_BROWSER_SEMAPHORE = threading.BoundedSemaphore(2)

JS_SHELL_RE = re.compile(
    r"(enable\s+javascript|javascript\s+is\s+required|you\s+need\s+to\s+enable\s+javascript|"
    r"loading\.\.\.|please\s+wait\s+while\s+we\s+load)",
    re.IGNORECASE,
)
WAF_BLOCK_RE = re.compile(
    r"(generated\s+by\s+cloudfront|the\s+request\s+could\s+not\s+be\s+satisfied|"
    r"attention\s+required!\s*\|\s*cloudflare|just\s+a\s+moment\.\.\.|"
    r"checking\s+your\s+browser|access\s+denied|request\s+blocked|"
    r"incapsula\s+incident|akamai\s+reference|error\s+1020|bot\s+protection)",
    re.IGNORECASE,
)
EMBEDDED_JSON_RE = re.compile(
    r'<script[^>]+(?:id="__NEXT_DATA__"|type="application/json"|id="__INITIAL_STATE__")[^>]*>(.*?)</script>',
    re.IGNORECASE | re.DOTALL,
)


def _is_waf_block_page(status_code: int, vis_text: str) -> bool:
    if status_code in {202, 403, 429, 502, 503}:
        return True
    if len(vis_text) < 1200 and WAF_BLOCK_RE.search(vis_text):
        return True
    return False


def _decode_bytes(raw: bytes, content_type: str) -> str:
    m = re.search(r"charset=([\w-]+)", content_type or "", re.IGNORECASE)
    encoding = m.group(1) if m else "utf-8"
    try:
        return raw.decode(encoding, errors="replace")
    except LookupError:
        return raw.decode("utf-8", errors="replace")


def _stream_get(client: httpx.Client, url: str, max_bytes: int = MAX_FETCH_BYTES) -> httpx.Response:
    chunks: list[bytes] = []
    total = 0
    with client.stream("GET", url) as resp:
        for chunk in resp.iter_bytes():
            if not chunk:
                continue
            remaining = max_bytes - total
            if remaining <= 0:
                break
            if len(chunk) > remaining:
                chunks.append(chunk[:remaining])
                total += remaining
                break
            chunks.append(chunk)
            total += len(chunk)
        content = b"".join(chunks)
        # iter_bytes() already decompressed gzip/deflate/br; drop encoding/length headers so
        # the reconstructed Response never tries to double-decode.
        clean_headers = {
            k: v for k, v in resp.headers.items()
            if k.lower() not in {"content-encoding", "content-length", "transfer-encoding"}
        }
        return httpx.Response(
            status_code=resp.status_code,
            headers=clean_headers,
            content=content,
            request=resp.request,
            history=resp.history,
        )


def _is_pdf(content_type: str, url: str, body: bytes) -> bool:
    if "application/pdf" in (content_type or "").lower():
        return True
    if urllib.parse.urlparse(url).path.lower().endswith(".pdf"):
        return True
    return body[:5] == b"%PDF-"


def _has_password_input(raw_html: str) -> bool:
    return bool(re.search(r'<input[^>]+type\s*=\s*["\']password["\']', raw_html, re.IGNORECASE))


def _visible_text_quick(raw_html: str) -> str:
    if not raw_html:
        return ""
    stripped = re.sub(r"<(script|style|noscript)[^>]*>.*?</\1>", " ", raw_html, flags=re.IGNORECASE | re.DOTALL)
    stripped = re.sub(r"<[^>]+>", " ", stripped)
    return re.sub(r"\s+", " ", stripped).strip()


def _is_js_shell(raw_html: str, content_type: str) -> bool:
    if "html" not in (content_type or "").lower() and "<html" not in raw_html[:500].lower():
        return False
    vis = _visible_text_quick(raw_html)
    script_count = len(re.findall(r"<script\b", raw_html, re.IGNORECASE))
    if len(vis) < 220 and script_count >= 1:
        return True
    if len(vis) < 600 and JS_SHELL_RE.search(vis) and script_count >= 1:
        return True
    if re.search(r'<div[^>]+id\s*=\s*["\'](?:root|app|__next|__nuxt)["\'][^>]*>\s*</div>', raw_html, re.IGNORECASE):
        if len(vis) < 400:
            return True
    return False


def _extract_embedded_json_text(raw_html: str) -> str | None:
    """Pull readable JSON state (__NEXT_DATA__, inline application/json) without booting a browser."""
    fragments: list[str] = []
    for m in EMBEDDED_JSON_RE.finditer(raw_html):
        blob = m.group(1).strip()
        if len(blob) < 20:
            continue
        try:
            data = json.loads(blob)
            pretty = json.dumps(data, ensure_ascii=False)
            if len(pretty) > 100:
                fragments.append(pretty)
        except Exception:  # noqa: BLE001
            continue
    if not fragments:
        return None
    combined = "\n".join(fragments)
    return combined[:180_000]


def _extract_login_form(page_html: str, base_url: str) -> tuple[str, dict[str, str], str, str] | None:
    """Find login <form> with a password input, preserving hidden CSRF inputs."""
    try:
        doc = lxml_html.fromstring(page_html)
    except Exception:  # noqa: BLE001
        return None
    forms = doc.xpath("//form[.//input[@type='password' or @type='PASSWORD']]")
    if not forms:
        return None
    form = forms[0]
    action = form.get("action") or base_url
    action_url = urllib.parse.urljoin(base_url, action)
    hidden: dict[str, str] = {}
    user_field = "username"
    pass_field = "password"
    found_user = False
    for inp in form.xpath(".//input"):
        name = inp.get("name")
        if not name:
            continue
        itype = (inp.get("type") or "text").lower()
        if itype == "hidden":
            hidden[name] = inp.get("value") or ""
        elif itype == "password":
            pass_field = name
        elif not found_user and itype in {"text", "email", "tel"}:
            user_field = name
            found_user = True
    return action_url, hidden, user_field, pass_field


def _attempt_login(client: httpx.Client, target_url: str, account: dict[str, Any]) -> bool:
    """Attempt form or JSON login using provided account. Never logs credentials."""
    username = str(account.get("username") or "")
    password = str(account.get("password") or "")
    login_url = str(account.get("login_url") or target_url)
    if not username or not password:
        return False
    try:
        login_page = _stream_get(client, login_url, max_bytes=2 * 1024 * 1024)
        login_html = _decode_bytes(login_page.content, login_page.headers.get("content-type", "text/html"))
        form_info = _extract_login_form(login_html, str(login_page.url))
        if form_info is not None:
            action_url, hidden, user_field, pass_field = form_info
            data = {**hidden, user_field: username, pass_field: password}
            client.post(action_url, data=data, headers={"Referer": str(login_page.url)})
            return True
        # Fallback: JSON POST directly to login_url
        client.post(login_url, json={"username": username, "email": username, "password": password})
        return True
    except Exception:  # noqa: BLE001
        return False


def _fetch_with_browser(
    url: str,
    account: dict[str, Any] | None,
    timeout_s: float,
) -> tuple[str, str, int] | None:
    """Tier 3 optional Playwright headless Chromium fetch (semaphore-bounded)."""
    if not _BROWSER_SEMAPHORE.acquire(timeout=2.0):
        return None
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            try:
                context = browser.new_context(user_agent=USER_AGENT)
                if isinstance(account, dict) and account.get("cookie"):
                    parsed = urllib.parse.urlparse(url)
                    cookies = []
                    for part in str(account["cookie"]).split(";"):
                        if "=" in part:
                            k, v = part.split("=", 1)
                            cookies.append(
                                {
                                    "name": k.strip(),
                                    "value": v.strip(),
                                    "domain": parsed.hostname or "",
                                    "path": "/",
                                }
                            )
                    if cookies:
                        context.add_cookies(cookies)
                page = context.new_page()

                def _block_heavy(route: Any) -> None:
                    if route.request.resource_type in {"image", "media", "font"}:
                        route.abort()
                    else:
                        route.continue_()

                page.route("**/*", _block_heavy)
                timeout_ms = int(max(2000, timeout_s * 1000))
                resp = page.goto(url, wait_until="networkidle", timeout=timeout_ms)
                status = resp.status if resp else 200
                rendered = page.content()
                # If login wall + credentials supplied, try browser form login once
                if (
                    isinstance(account, dict)
                    and account.get("username")
                    and account.get("password")
                    and looks_like_login_wall(_visible_text_quick(rendered), _has_password_input(rendered))
                ):
                    login_url = str(account.get("login_url") or url)
                    if login_url != url:
                        page.goto(login_url, wait_until="domcontentloaded", timeout=timeout_ms)
                    pw_input = page.locator("input[type='password']").first
                    if pw_input.count() > 0:
                        user_input = page.locator(
                            "input[type='email'], input[name*='user' i], input[name*='email' i], input[type='text']"
                        ).first
                        if user_input.count() > 0:
                            user_input.fill(str(account["username"]))
                        pw_input.fill(str(account["password"]))
                        pw_input.press("Enter")
                        page.wait_for_timeout(1200)
                        resp2 = page.goto(url, wait_until="networkidle", timeout=timeout_ms)
                        status = resp2.status if resp2 else 200
                        rendered = page.content()
                return str(page.url), rendered, status
            finally:
                browser.close()
    except Exception:  # noqa: BLE001
        return None
    finally:
        _BROWSER_SEMAPHORE.release()


def _extract_via_youcom(url: str, timeout_s: float = 7.0) -> tuple[str, str] | None:
    """Tier 2.5 fallback for PUBLIC WAF-blocked/403/timeout pages using You.com Extract API.

    NEVER called for private benchmark hosts (*.sites.hack.produck.dev, localhost) or authenticated requests.
    """
    api_key = os.environ.get("YDC_API_KEY", "").strip()
    if not api_key or is_benchmark_private_host(url):
        return None
    try:
        resp = httpx.post(
            "https://ydc-index.io/v1/extract",
            headers={"X-API-Key": api_key, "Content-Type": "application/json"},
            json={"url": url},
            timeout=timeout_s,
        )
        if resp.status_code != 200:
            return None
        data = resp.json()
        contents = data.get("contents") or {}
        full_page = contents.get("full_page") if isinstance(contents, dict) else None
        md = ""
        if isinstance(full_page, dict):
            md = full_page.get("markdown") or full_page.get("html") or ""
        if not md and isinstance(contents, dict):
            md = contents.get("markdown") or contents.get("html") or ""
        if not md:
            md = data.get("markdown") or data.get("content") or ""
        if isinstance(md, str) and len(md.strip()) >= 60:
            ct = "text/html; charset=utf-8" if "<html" in md[:200].lower() else "text/markdown; charset=utf-8"
            return ct, md
    except Exception:  # noqa: BLE001
        pass
    return None


def _select_user_agent(url: str) -> str:
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    # SEC EDGAR and Wikimedia strictly require a descriptive User-Agent with contact email.
    if any(d in host for d in ("sec.gov", "wikipedia.org", "wikimedia.org", "rfc-editor.org", "iana.org")):
        return USER_AGENT
    return BROWSER_USER_AGENT


def fetch_document(
    url: str,
    account: dict[str, Any] | None = None,
    *,
    allow_browser: bool = True,
    use_cache: bool = True,
    budget_s: float = TOTAL_BUDGET_S,
) -> FetchedDoc:
    """Fetch a document using the 3-tier escalation ladder with hard wall-time budget."""
    start = time.monotonic()
    canon = canonical_url(url)
    acct_hash = account_cache_key(account)
    cache_key = (canon, acct_hash)
    is_authed = isinstance(account, dict) and bool(account.get("cookie") or account.get("password"))

    if use_cache:
        cached = DOC_CACHE.get(cache_key)
        if isinstance(cached, FetchedDoc):
            return cached

    headers: dict[str, str] = {
        "User-Agent": _select_user_agent(url),
        "Accept": "text/html,application/xhtml+xml,application/pdf,application/json,text/plain;q=0.9,*/*;q=0.5",
        "Accept-Language": "en-US,en;q=0.9",
    }
    if isinstance(account, dict) and isinstance(account.get("cookie"), str) and account["cookie"].strip():
        headers["Cookie"] = account["cookie"].strip()

    tier = "http"
    warnings: list[dict[str, str]] = []
    login_blocked = False
    t1_failed_exc: Exception | None = None

    is_large_pdf = url.lower().split("?", 1)[0].endswith(".pdf")
    eff_budget = max(budget_s, 15.0) if is_large_pdf else budget_s
    remaining = max(2.0, eff_budget - (time.monotonic() - start))
    t1_timeout = min(9.5 if is_large_pdf else TIER1_TIMEOUT_S, remaining)

    content_type = ""
    raw_bytes = b""
    final_url = url
    status_code = 0
    resp_headers: dict[str, str] = {}
    text = ""
    vis_quick = ""
    wall_hit = False

    try:
        with httpx.Client(
            headers=headers,
            follow_redirects=True,
            timeout=httpx.Timeout(t1_timeout, connect=min(4.0, t1_timeout)),
            verify=True,
        ) as client:
            resp = _stream_get(client, url)
            content_type = resp.headers.get("content-type", "")
            raw_bytes = resp.content
            final_url = str(resp.url)
            status_code = resp.status_code
            resp_headers = {k.lower(): v for k, v in resp.headers.items()}

            if _is_pdf(content_type, final_url, raw_bytes):
                doc = FetchedDoc(
                    url=url,
                    final_url=final_url,
                    status_code=status_code,
                    content_type="application/pdf",
                    headers=resp_headers,
                    body_bytes=raw_bytes,
                    text="",
                    tier=tier,
                    warnings=warnings,
                )
                if use_cache and status_code == 200:
                    DOC_CACHE.set(cache_key, doc)
                return doc

            text = _decode_bytes(raw_bytes, content_type)
            vis_quick = _visible_text_quick(text) if "html" in content_type.lower() or "<html" in text[:400].lower() else text
            wall_hit = status_code in {401, 403} or (
                ("html" in content_type.lower() or "<html" in text[:400].lower())
                and looks_like_login_wall(vis_quick, _has_password_input(text))
            )

            # Tier 2: Automatic CSRF/cookie login if credentials supplied
            if wall_hit and isinstance(account, dict) and account.get("username") and account.get("password"):
                rem2 = budget_s - (time.monotonic() - start)
                if rem2 >= 3.0:
                    client.timeout = httpx.Timeout(min(TIER2_TIMEOUT_S, rem2))
                    if _attempt_login(client, url, account):
                        resp2 = _stream_get(client, url)
                        content_type2 = resp2.headers.get("content-type", "")
                        text2 = _decode_bytes(resp2.content, content_type2)
                        vis2 = _visible_text_quick(text2)
                        still_wall = resp2.status_code in {401, 403} or looks_like_login_wall(
                            vis2, _has_password_input(text2)
                        )
                        if resp2.status_code < 400 and (not still_wall or len(vis2) > len(vis_quick) + 80):
                            raw_bytes = resp2.content
                            content_type = content_type2
                            final_url = str(resp2.url)
                            status_code = resp2.status_code
                            resp_headers = {k.lower(): v for k, v in resp2.headers.items()}
                            text = text2
                            vis_quick = vis2
                            tier = "auth_http"
                            wall_hit = still_wall
    except Exception as exc:  # noqa: BLE001
        t1_failed_exc = exc

    # Tier 2.5: Public WAF/403/CloudFront-block/timeout fallback via You.com Extract API (never for private/authed URLs!)
    waf_blocked = _is_waf_block_page(status_code, vis_quick) if not t1_failed_exc else False
    if (t1_failed_exc is not None or waf_blocked or (wall_hit and not is_authed)):
        if not is_authed and not is_benchmark_private_host(url):
            rem_ext = budget_s - (time.monotonic() - start)
            if rem_ext >= 2.5:
                extracted = _extract_via_youcom(url, timeout_s=min(7.0, rem_ext))
                if extracted is not None:
                    content_type, text = extracted
                    raw_bytes = text.encode("utf-8", errors="replace")
                    status_code = 200
                    wall_hit = False
                    login_blocked = False
                    t1_failed_exc = None
                    tier = "youcom_extract"

    if t1_failed_exc is not None:
        raise t1_failed_exc

    if wall_hit:
        login_blocked = True
        warnings.append(
            make_warning(
                "login_required",
                "Page returned a sign-in wall or access restriction instead of full content.",
            )
        )

    # Tier 3a: Zero-browser embedded JSON extraction for thin JS shells
    if "html" in content_type.lower() and _is_js_shell(text, content_type):
        embedded = _extract_embedded_json_text(text)
        if embedded and len(embedded) > 400:
            text = f"{text}\n<section data-sieve-embedded='true'><h2>Embedded Page Data</h2><pre>{embedded}</pre></section>"
            tier = "embedded_json"
        elif allow_browser and not wall_hit:
            rem3 = budget_s - (time.monotonic() - start)
            if rem3 >= 3.5:
                rendered = _fetch_with_browser(url, account, min(TIER3_BROWSER_TIMEOUT_S, rem3))
                if rendered is not None:
                    b_url, b_html, b_status = rendered
                    b_vis = _visible_text_quick(b_html)
                    if len(b_vis) > len(vis_quick) + 40:
                        final_url = b_url
                        text = b_html
                        raw_bytes = b_html.encode("utf-8", errors="replace")
                        status_code = b_status
                        tier = "browser"
                        login_blocked = looks_like_login_wall(b_vis, _has_password_input(b_html))
                        if not login_blocked:
                            warnings = [w for w in warnings if w.get("code") != "login_required"]

    doc = FetchedDoc(
        url=url,
        final_url=final_url,
        status_code=status_code,
        content_type=content_type,
        headers=resp_headers,
        body_bytes=raw_bytes,
        text=text,
        tier=tier,
        login_blocked=login_blocked,
        warnings=warnings,
    )
    if use_cache and 200 <= status_code < 300 and not login_blocked:
        DOC_CACHE.set(cache_key, doc)
    return doc


def safe_error_detail(exc: Exception, account: dict[str, Any] | None = None) -> str:
    return scrub_secrets(str(exc), account)
