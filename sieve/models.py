"""Shared constants, types, validators, token estimation, and secret scrubbing."""

from __future__ import annotations

import hashlib
import re
import urllib.parse
from typing import Any

CONTRACT = "agent-search/1"
MAX_RESPONSE_BYTES = {
    "/find": 65_536,
    "/inspect": 65_536,
    "/open": 262_144,
}
MAX_FETCH_BYTES = 20 * 1024 * 1024  # 20 MB cap for SEC 10-Ks, RFCs, large PDFs
MAX_OPEN_CONTENT_BYTES = 200_000    # Safe margin under 256 KiB /open cap
USER_AGENT = (
    "SieveSearch/0.2 (HackTheFlame2; contact: rishabh.j.tripathi2903@gmail.com)"
)
BROWSER_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

ALLOWED_WARNING_CODES = {
    "login_required",
    "not_found",
    "outdated",
    "injection",
    "partial",
    "other",
}
ALLOWED_ERROR_CODES = {"unsupported", "blocked", "not_found", "internal"}
ALLOWED_SLICE_KINDS = {"section", "table", "chart"}


def estimate_tokens(text: str) -> int:
    """Fast token estimate (~3.8 chars/token for mixed prose/tables)."""
    stripped = text.strip()
    if not stripped:
        return 0
    return max(1, int((len(stripped) + 3) / 3.8))


def truncate_chars(text: str, limit: int = 300) -> str:
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 1)].rstrip() + "…"


def is_http_url(url: Any) -> bool:
    if not isinstance(url, str) or not url.strip():
        return False
    parsed = urllib.parse.urlparse(url.strip())
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def canonical_url(url: str) -> str:
    parsed = urllib.parse.urlparse(url.strip())
    # Drop fragment only; preserve query params because benchmark sites use tokens/filters.
    return urllib.parse.urlunparse(
        (parsed.scheme.lower(), parsed.netloc.lower(), parsed.path or "/", parsed.params, parsed.query, "")
    )


def account_cache_key(account: dict[str, Any] | None) -> str:
    """Deterministic hash so cached authenticated pages NEVER leak across accounts."""
    if not isinstance(account, dict):
        return "anon"
    raw = "|".join(
        str(account.get(k, "") or "") for k in ("username", "login_url", "cookie")
    )
    if raw == "||":
        return "anon"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def make_warning(code: str, detail: str) -> dict[str, str]:
    safe_code = code if code in ALLOWED_WARNING_CODES else "other"
    return {"code": safe_code, "detail": truncate_chars(re.sub(r"\s+", " ", detail).strip(), 300)}


def make_error(code: str, message: str) -> dict[str, dict[str, str]]:
    safe_code = code if code in ALLOWED_ERROR_CODES else "internal"
    return {"error": {"code": safe_code, "message": truncate_chars(message, 300)}}


def scrub_secrets(text: str, account: dict[str, Any] | None = None) -> str:
    """Remove any credential strings before returning error messages or details."""
    if not text:
        return text
    out = text
    if isinstance(account, dict):
        for field in ("password", "cookie", "username"):
            val = account.get(field)
            if isinstance(val, str) and len(val) >= 4:
                out = out.replace(val, "[REDACTED]")
    return out


def same_origin(url_a: str, url_b: str) -> bool:
    pa = urllib.parse.urlparse(url_a)
    pb = urllib.parse.urlparse(url_b)
    return (pa.scheme.lower(), pa.netloc.lower()) == (pb.scheme.lower(), pb.netloc.lower())


def is_benchmark_private_host(url: str) -> bool:
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    return (
        host.endswith(".sites.hack.produck.dev")
        or host in {"localhost", "127.0.0.1", "::1"}
        or host.startswith("127.")
        or host.startswith("10.")
        or host.startswith("192.168.")
    )
