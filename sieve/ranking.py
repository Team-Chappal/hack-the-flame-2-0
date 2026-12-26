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

    # Remember query on table slices so /open("tbl-N~focus") reproduces the exact subset
    candidates: list[dict[str, Any]] = []
    for s in base_slices:
        if s.get("kind") == "table":
            s["_last_query"] = query
            focused = build_focused_table_slice(s, query)
            if focused is not None:
                candidates.append(focused)
        candidates.append(s)

    q_tokens = tokenize(query)
    if not q_tokens:
        return candidates[:max_slices]

    # Build lightweight BM25 stats
    doc_tfs: list[Counter[str]] = []
    doc_lens: list[int] = []
    df: Counter[str] = Counter()
    for c in candidates:
        toks = tokenize(c.get("title", "") + " " + c.get("title", "") + " " + c.get("content", ""))
        tf = Counter(toks)
        doc_tfs.append(tf)
        doc_lens.append(len(toks) or 1)
        for t in tf:
            df[t] += 1

    n_docs = len(candidates)
    avgdl = sum(doc_lens) / max(1, n_docs)
    k1, b = 1.4, 0.72

    numeric_intent = bool(NUMERIC_INTENT_RE.search(query))
    timeline_intent = bool(TIMELINE_INTENT_RE.search(query))
    mh_intent = bool(MULTI_HOP_INTENT_RE.search(query))

    # Extract 2-word exact phrases from query for precision bonus
    q_low = (query or "").lower()
    quoted_phrases = [m.group(1).lower() for m in re.finditer(r'"([^"]{4,80})"', query)]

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

        hay_low = (c.get("title", "") + " " + c.get("content", "")).lower()
        for ph in quoted_phrases:
            if ph in hay_low:
                score += 4.5

        if c.get("is_focused_table"):
            score += 2.2
        elif c.get("kind") == "table" and numeric_intent:
            score += 1.0
        elif c.get("kind") == "table" and estimate_tokens(c.get("content", "")) > 2000:
            score -= 0.8  # Prefer focused row subset over massive raw dump

        if c.get("is_infobox") and mh_intent:
            score += 3.0
        elif c.get("is_infobox"):
            score += 1.2

        t_info = c.get("temporal") or {}
        if timeline_intent and t_info.get("is_timeline_relevant"):
            score += 2.5

        # Provenance: slightly prefer authoritative / quoted artifacts over unverified UGC
        trust = c.get("trust", "authoritative")
        if trust == "unverified_ugc":
            score -= 1.0
        elif trust == "quoted_artifact" and any(w in q_low for w in ("hidden", "attack", "research", "email", "quoted", "injection")):
            score += 3.0

        # Mild compactness tie-breaker (fewer tokens wins ties)
        toks = estimate_tokens(c.get("content", ""))
        scored.append((score, -toks, c))

    scored.sort(key=lambda x: (-x[0], -x[1]))
    return [c for _, _, c in scored[:max_slices]]
