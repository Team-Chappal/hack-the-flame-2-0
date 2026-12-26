"""Pure-Python BM25 + anchor/table/infobox/temporal/provenance slice reranker."""

from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any

from sieve.models import estimate_tokens
from sieve.parser import build_focused_table_slice

STOPWORDS = {
    "a", "an", "the", "of", "in", "on", "at", "to", "for", "and", "or", "is", "are",
    "was", "were", "be", "by", "as", "with", "that", "this", "it", "from", "what",
    "which", "who", "when", "where", "how", "does", "did", "can", "may", "not", "use",
    "give", "list", "exact", "per", "its", "their", "than", "then", "also", "only",
}

NUMERIC_INTENT_RE = re.compile(
    r"\b(total|amount|assets|liabilities|inventories|goodwill|deferred|population|medals|"
    r"goals|bronze|silver|gold|bytes|octets|mibenum|precision|size|limit|maximum|minimum|"
    r"weeks|deposit|percent|percentage|price|cost|charge|free|memory|cpu|gib|mb|seats|code|status)\b",
    re.IGNORECASE,
)
TIMELINE_INTENT_RE = re.compile(
    r"\b(as\s+of|effective|amended|amendment|suspended|suspension|deadline|before|after|"
    r"newest|latest|current|released|release|initial|lts|version|deprecated|superseded)\b",
    re.IGNORECASE,
)
MULTI_HOP_INTENT_RE = re.compile(
    r"\b(born|founded|opened|dedicated|launched|designed|architect|namesake|laureate|nobel|age|difference|years)\b",
    re.IGNORECASE,
)


def tokenize(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", (text or "").lower()) if len(t) >= 2 and t not in STOPWORDS]


def rank_slices_for_query(
    parsed: dict[str, Any],
    query: str,
    *,
    max_slices: int = 200,
) -> list[dict[str, Any]]:
    """Rank slices using BM25 + focused-table substitution + temporal/infobox/provenance boosts."""
    base_slices: list[dict[str, Any]] = parsed["slices"]
    if not base_slices:
        return []

    # Build candidate pool (NEVER mutate cached base slices — stateless ~r1,2,3 IDs!)
    candidates: list[dict[str, Any]] = []
    for s in base_slices:
        if s.get("kind") == "table":
            focused = build_focused_table_slice(s, query)
            if focused is not None:
                candidates.append(focused)
        candidates.append(s)

    q_tokens = tokenize(query)
    if not q_tokens:
        return candidates[:max_slices]

    # Build lightweight BM25 stats (DO NOT double-weight generic titles — let content + coverage win!)
    doc_tfs: list[Counter[str]] = []
    doc_lens: list[int] = []
    df: Counter[str] = Counter()
    for c in candidates:
        toks = tokenize(c.get("title", "") + " " + c.get("content", ""))
        tf = Counter(toks)
        doc_tfs.append(tf)
        doc_lens.append(len(toks) or 1)
        for t in tf:
            df[t] += 1

    n_docs = len(candidates)
    avgdl = sum(doc_lens) / max(1, n_docs)
    k1, b = 1.3, 0.65

    numeric_intent = bool(NUMERIC_INTENT_RE.search(query))
    timeline_intent = bool(TIMELINE_INTENT_RE.search(query))
    mh_intent = bool(MULTI_HOP_INTENT_RE.search(query))
    q_low = (query or "").lower()
    wants_table = any(w in q_low for w in ("table", "row", "column", "deprecation", "medals", "goals", "population", "storage", "precision", "mibenum", "balance sheet", "assets", "inventories", "goodwill", "deferred"))
    wants_fact_number = numeric_intent or any(w in q_low for w in ("year", "date", "when", "version", "how many", "age", "difference", "amount", "count"))
    wants_newest = any(w in q_low for w in ("newest", "latest", "most recent", "recent", "two newest"))
    quoted_phrases = [m.group(1).lower() for m in re.finditer(r'"([^"]{4,80})"', query)]
    year_re = re.compile(r"\b(19\d{2}|20\d{2})\b")
    q_unique = set(q_tokens)

    scored: list[tuple[float, int, dict[str, Any]]] = []
    for i, c in enumerate(candidates):
        tf = doc_tfs[i]
        dl = doc_lens[i]
        score = 0.0
        for t in q_tokens:
            f = tf.get(t, 0)
            if f == 0:
                continue
            idf = math.log(1.0 + (n_docs - df[t] + 0.5) / (df[t] + 0.5))
            score += idf * (f * (k1 + 1.0)) / (f + k1 * (1.0 - b + b * dl / avgdl))

        # Unique query-term coverage bonus: reward slices that cover ALL requested facts (outline[0] wins!)
        if q_unique:
            content_toks = set(tokenize(c.get("content", "")))
            cov = sum(1 for t in q_unique if t in content_toks) / len(q_unique)
            score += cov * 6.5

        content_str = c.get("content", "")
        hay_low = (c.get("title", "") + " " + content_str).lower()
        for ph in quoted_phrases:
            if ph in hay_low:
                score += 4.5

        if c.get("slice_id") == "sec-full":
            score += 6.0
        if c.get("is_focused_table"):
            score += 4.0 if wants_table else 2.8
        elif c.get("kind") == "table" and wants_table:
            score += 4.5
        elif c.get("kind") == "table" and numeric_intent:
            score += 1.8
        elif c.get("kind") == "table" and estimate_tokens(content_str) > 2000:
            score -= 1.2  # Prefer focused row subset over massive raw dump

        # Answer-bearing number/version/date bonus for factual questions
        if wants_fact_number:
            if re.search(r"\b(?:1[89]\d{2}|20\d{2})\b|\b\d+\.\d+\b|\$[\d,]+|\b\d{1,3}(?:,\d{3})+\b", content_str):
                score += 2.0

        # Penalize front-matter / metadata headers ('Author:', 'Abstract', 'Python Enhancement Proposals')
        # Strip trailing status brackets like ' [Superseded]' / ' [Amendment]' / ' [Eff:...]' before matching!
        title_low = (c.get("title") or "").strip().lower()
        title_bare = re.sub(r"\s*\[[^\]]*\]\s*$", "", title_low).strip()
        title_bare = re.sub(r"\s*[#¶]+\s*$", "", title_bare).strip()
        if re.match(r"^(abstract|python enhancement proposals|overview|table of contents|contents|introduction)$", title_bare):
            score -= 2.5
        if re.match(r"^author\s*:", content_str.strip(), re.IGNORECASE):
            score -= 8.0
        if "table 1:" in title_bare and wants_table:
            score += 3.0

        # For SEC 10-K / financial-statement queries, strongly prefer the ACTUAL Balance Sheet face
        if any(k in q_low for k in ("balance sheet", "financial position", "10-k", "annual report")):
            c_low = content_str.lower()
            if c.get("kind") == "table" and "total assets" in c_low and ("liabilities" in c_low or "equity" in c_low or "current assets" in c_low):
                score += 6.0
            if "balance sheet" in title_bare or "financial position" in title_bare:
                score += 3.0

        # Boost Infobox ONLY for biographical/entity multi-hop queries — NEVER override a matched medal/standings/data table!
        if c.get("is_infobox"):
            if mh_intent and not wants_table:
                score += 6.5
            elif wants_table:
                score -= 2.5
            else:
                score += 1.0

        t_info = c.get("temporal") or {}
        if timeline_intent and t_info.get("is_timeline_relevant"):
            score += 2.2
        if wants_newest:
            if t_info.get("is_prerelease") or re.search(r"\b(alpha|beta|rc\d*)\b", title_bare):
                score -= 3.5
            years = [int(y) for y in year_re.findall(c.get("title", "") + " " + content_str[:200])]
            if years:
                newest_yr = max(years)
                if newest_yr <= 2026:
                    score += (newest_yr - 2005) * 0.22
            if "minor series" in q_low or "feature series" in q_low or "initial release" in q_low:
                if re.search(r"\b\d+\.\d+\.0\b", title_bare):
                    score += 2.0
                elif re.search(r"\b\d+\.\d+\.[1-9]\d*\b", title_bare):
                    score -= 1.5

        # Provenance & boilerplate suppression (NOW strips [Superseded]/[Amendment] suffixes first!)
        if re.match(
            r"^(external links|references|see also|further reading|bibliography|footnotes|"
            r"related|navigation|websites and datasets|reports|citations|notes|sources)$",
            title_bare,
        ):
            score -= 14.0
        if "unsupported" in title_bare and any(w in q_low for w in ("latest", "newest", "lts")):
            score -= 2.5
        # For court-opinion PDFs, prefer majority opinion body over Page 1 Syllabus
        if c.get("slice_id", "").startswith("pdf-p1-") and any(w in q_low for w in ("opinion", "majority", "sentence", "holding", "court")):
            score -= 2.2
        if "opinion of the court" in content_str[:250].lower():
            score += 2.0
        trust = c.get("trust", "authoritative")
        if trust == "unverified_ugc":
            score -= 0.8
        elif trust == "quoted_artifact" and any(w in q_low for w in ("hidden", "attack", "research", "email", "quoted", "injection")):
            score += 3.0

        # Compactness tie-breaker (fewer tokens wins ties)
        toks = estimate_tokens(content_str)
        scored.append((score, -toks, c))

    scored.sort(key=lambda x: (-x[0], -x[1]))
    return [c for _, _, c in scored[:max_slices]]
