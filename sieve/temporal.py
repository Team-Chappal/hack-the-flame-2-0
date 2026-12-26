"""Temporal metadata extractor & amendment/release status classifier (A5-*, H-FV-*)."""

from __future__ import annotations

import datetime as dt
import email.utils
import json
import re
from typing import Any

MONTH_MAP = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}

ISO_DATE_RE = re.compile(r"\b(19\d{2}|20\d{2})-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])\b")
DMY_DATE_RE = re.compile(
    r"\b([0-3]?\d)\s+(January|February|March|April|May|June|July|August|September|October|November|December|"
    r"Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\.?,?\s+(19\d{2}|20\d{2})\b",
    re.IGNORECASE,
)
MDY_DATE_RE = re.compile(
    r"\b(January|February|March|April|May|June|July|August|September|October|November|December|"
    r"Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\.?\s+([0-3]?\d)(?:st|nd|rd|th)?,?\s+(19\d{2}|20\d{2})\b",
    re.IGNORECASE,
)
URL_DATE_RE = re.compile(r"/(19\d{2}|20\d{2})/(0[1-9]|1[0-2])(?:/(0[1-9]|[12]\d|3[01]))?(?:/|$)")

META_DATE_RE = re.compile(
    r'<meta[^>]+(?:property|name|itemprop)\s*=\s*["\']'
    r'(?:article:modified_time|article:published_time|datePublished|dateModified|dc\.date|date|pubdate|last-modified)'
    r'["\'][^>]+content\s*=\s*["\']([^"\']+)["\']',
    re.IGNORECASE,
)
META_DATE_REV_RE = re.compile(
    r'<meta[^>]+content\s*=\s*["\']([^"\']+)["\'][^>]+(?:property|name|itemprop)\s*=\s*["\']'
    r'(?:article:modified_time|article:published_time|datePublished|dateModified|dc\.date|date|pubdate|last-modified)'
    r'["\']',
    re.IGNORECASE,
)
JSON_LD_RE = re.compile(
    r'<script[^>]+type\s*=\s*["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.IGNORECASE | re.DOTALL,
)
TIME_TAG_RE = re.compile(r'<time[^>]+datetime\s*=\s*["\']([^"\']+)["\']', re.IGNORECASE)

STATUS_EFFECTIVE_RE = re.compile(
    r"(?:effective(?:\s+date|\s+from|\s+as\s+of|\s+on)?|takes?\s+effect(?:\s+on)?|in\s+force(?:\s+from)?|"
    r"commences?\s+on|applies\s+from)\s*:?\s*([^\n.;,]{4,40})",
    re.IGNORECASE,
)
STATUS_SUPERSEDED_RE = re.compile(
    r"\b(superseded|deprecated|repealed|obsolete|archived|no\s+longer\s+maintained|legacy\s+version|end[\s-]of[\s-]life)\b",
    re.IGNORECASE,
)
STATUS_SUSPENDED_RE = re.compile(
    r"\b(suspended|temporarily\s+suspended|on\s+hold|paused|moratorium|stayed)\b",
    re.IGNORECASE,
)
STATUS_AMENDMENT_RE = re.compile(
    r"\b(amendment|amended\s+by|revision|updated\s+rule|corrigendum|addendum)\b",
    re.IGNORECASE,
)
PRERELEASE_RE = re.compile(
    r"\b(alpha|beta|rc\d*|release\s+candidate|prerelease|pre-release|preview\s+\d+|dev\s+build)\b",
    re.IGNORECASE,
)
PATCH_VERSION_RE = re.compile(r"\b\d+\.\d+\.([1-9]\d*)\b")
INITIAL_RELEASE_RE = re.compile(r"\b\d+\.\d+\.0\b|\binitial\s+release\b|\bfirst\s+stable\b", re.IGNORECASE)


def _safe_iso(year: int, month: int, day: int) -> str | None:
    try:
        return dt.date(year, month, day).isoformat()
    except ValueError:
        return None


def parse_first_date(text: str) -> str | None:
    if not text:
        return None
    m = ISO_DATE_RE.search(text)
    if m:
        return _safe_iso(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    m = DMY_DATE_RE.search(text)
    if m:
        mon = MONTH_MAP.get(m.group(2).lower().rstrip("."))
        if mon:
            return _safe_iso(int(m.group(3)), mon, int(m.group(1)))
    m = MDY_DATE_RE.search(text)
    if m:
        mon = MONTH_MAP.get(m.group(1).lower().rstrip("."))
        if mon:
            return _safe_iso(int(m.group(3)), mon, int(m.group(2)))
    return None


def parse_target_date(query: str) -> str | None:
    """Detect explicit cutoff/target date in query ('as of December 31, 2025', 'on 15 December 2026')."""
    if not query:
        return None
    cue = re.search(
        r"(?:as\s+of|on|by|before|until|effective)\s+([^\n?;]{4,35})",
        query,
        re.IGNORECASE,
    )
    if cue:
        d = parse_first_date(cue.group(1))
        if d:
            return d
    return parse_first_date(query)


def extract_document_date(
    url: str,
    headers: dict[str, str] | None,
    raw_html: str,
    visible_text: str = "",
) -> str | None:
    """Extract best YYYY-MM-DD date from metadata, JSON-LD, <time>, URL, headers, or visible text."""
    head = raw_html[:25_000] if raw_html else ""
    # 1. Explicit HTML meta tags
    for rx in (META_DATE_RE, META_DATE_REV_RE):
        for m in rx.finditer(head):
            d = parse_first_date(m.group(1))
            if d:
                return d
    # 2. JSON-LD
    for m in JSON_LD_RE.finditer(head):
        try:
            obj = json.loads(m.group(1))
            items = obj if isinstance(obj, list) else [obj]
            for it in items:
                if isinstance(it, dict):
                    for key in ("dateModified", "datePublished", "releaseDate"):
                        val = it.get(key)
                        if isinstance(val, str):
                            d = parse_first_date(val)
                            if d:
                                return d
        except Exception:  # noqa: BLE001
            continue
    # 3. <time datetime=...>
    for m in TIME_TAG_RE.finditer(head):
        d = parse_first_date(m.group(1))
        if d:
            return d
    # 4. URL date path
    um = URL_DATE_RE.search(url)
    if um:
        day = int(um.group(3)) if um.group(3) else 1
        d = _safe_iso(int(um.group(1)), int(um.group(2)), day)
        if d:
            return d
    # 5. Visible leading date header
    if visible_text:
        d = parse_first_date(visible_text[:800])
        if d:
            return d
    # 6. HTTP Last-Modified header
    if headers:
        lm = headers.get("last-modified") or headers.get("Last-Modified")
        if lm:
            try:
                parsed = email.utils.parsedate_to_datetime(lm)
                return parsed.date().isoformat()
            except Exception:  # noqa: BLE001
                pass
    return None


def classify_temporal_tags(title: str, content: str) -> dict[str, Any]:
    """Classify slice temporal cues so amendments, suspensions, and future rules never get buried."""
    blob = f"{title} {content[:800]}"
    tags: list[str] = []
    eff_date = None
    eff_m = STATUS_EFFECTIVE_RE.search(blob)
    if eff_m:
        eff_date = parse_first_date(eff_m.group(1))
        if eff_date:
            tags.append(f"Eff:{eff_date}")
    is_superseded = bool(STATUS_SUPERSEDED_RE.search(blob))
    is_suspended = bool(STATUS_SUSPENDED_RE.search(blob))
    is_amendment = bool(STATUS_AMENDMENT_RE.search(blob))
    is_prerelease = bool(PRERELEASE_RE.search(title))
    if is_superseded:
        tags.append("Superseded")
    if is_suspended:
        tags.append("Suspended")
    if is_amendment:
        tags.append("Amendment")
    if is_prerelease:
        tags.append("Prerelease")
    return {
        "tags": tags,
        "effective_date": eff_date,
        "is_superseded": is_superseded,
        "is_suspended": is_suspended,
        "is_amendment": is_amendment,
        "is_prerelease": is_prerelease,
        "is_timeline_relevant": bool(tags),
    }


def is_older_than(doc_date: str | None, max_age_days: int) -> bool:
    if not doc_date or max_age_days <= 0:
        return False
    try:
        parsed = dt.date.fromisoformat(doc_date)
        return (dt.date.today() - parsed).days > max_age_days
    except ValueError:
        return False


def release_url_score(url: str, title: str) -> float:
    """Boost initial x.y.0 release notes over patch releases and prereleases."""
    blob = f"{url} {title}"
    score = 0.0
    if PRERELEASE_RE.search(blob):
        score -= 0.45
    if INITIAL_RELEASE_RE.search(blob):
        score += 0.30
    elif PATCH_VERSION_RE.search(blob):
        score -= 0.20
    return score
