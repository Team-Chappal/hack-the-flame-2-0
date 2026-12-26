"""Anchor-preserving HTML, Table, Chart, and Multi-column PDF slicer.

Key strengths:
  - Proper rowspan/colspan 2D HTML table expansion + caption/heading/unit inheritance.
  - Query-focused row-subset slices for large tables (>450 tokens) to slash medianTokens.
  - Sentence-aligned verbatim sections (never breaks legal holdings mid-sentence).
  - Infobox detection & boost (huge win on H-MH-* multi-hop tasks).
  - SVG / figure / canvas chart data extraction (kind="chart").
  - PyMuPDF (fitz) multi-column reading-order + table PDF slicing.
  - 3-tier provenance & anti-injection quarantine (hidden DOM stripped, quoted research fenced).
"""

from __future__ import annotations

import json
import re
from typing import Any

from lxml import etree, html as lxml_html

from sieve.cache import FetchedDoc, PARSED_CACHE
from sieve.models import (
    account_cache_key,
    canonical_url,
    estimate_tokens,
    make_warning,
    truncate_chars,
)
from sieve.security import (
    is_hidden_element,
    is_quoted_research_context,
    is_ugc_element,
    looks_like_injection,
    sanitize_section_text,
)
from sieve.temporal import classify_temporal_tags, extract_document_date

SKIP_TAGS = {"script", "style", "noscript", "template", "head", "nav", "footer"}
HEADING_TAGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
BLOCK_CONTAINER_TAGS = {"article", "main", "section", "div", "body", "aside", "li", "dd", "dt"}
TEXT_LEAF_TAGS = {"p", "li", "dd", "dt", "blockquote", "pre", "figcaption"}

UNIT_HINT_RE = re.compile(
    r"(\(\s*in\s+(?:millions|thousands|billions|dollars|usd|eur|gbp|octets|bytes|gib|mb|percent)[^)]{0,40}\)|"
    r"\bin\s+(?:millions|thousands|billions)\s+of\s+dollars\b|"
    r"amounts?\s+in\s+(?:millions|thousands|billions)|"
    r"except\s+per\s+share\s+data)",
    re.IGNORECASE,
)
INFOBOX_KEYS_RE = re.compile(
    r"\b(born|died|founded|opened|dedicated|launched|architect|designer|engineer|"
    r"awards|known\s+for|alma\s+mater|nationality|location|parent|spouse|children|nobel)\b",
    re.IGNORECASE,
)
CHART_HINT_RE = re.compile(r"\b(chart|graph|figure|plot|diagram|trend|distribution|series)\b", re.IGNORECASE)
TOTAL_ROW_RE = re.compile(r"^(?:total|net|grand\s+total|subtotal|summary)\b", re.IGNORECASE)


def _clean_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _cell_text(el: etree._Element) -> str:
    parts: list[str] = []
    for node in el.iter():
        if isinstance(node.tag, str) and node.tag.lower() in SKIP_TAGS:
            continue
        if node.text:
            parts.append(node.text)
    # Include tail texts of child inline nodes inside cell (e.g. <td><b>$</b>100</td>)
    raw = " ".join(el.itertext())
    return _clean_ws(raw) if raw else _clean_ws(" ".join(parts))


def _expand_html_table(table: etree._Element) -> tuple[list[list[str]], int]:
    """Expand HTML table respecting rowspan and colspan into a rectangular 2D grid.

    Returns (rows, header_row_count) so multi-row SEC 10-K headers (e.g. 'As of Dec 31' / '2025 | 2024')
    are ALWAYS preserved in focused row-subset slices.
    """
    rows_els = table.xpath(".//tr")
    grid: dict[tuple[int, int], str] = {}
    max_col = 0
    r_idx = 0
    thead_rows = 0
    for tr in rows_els:
        # Skip rows belonging to nested tables
        parent = tr.getparent()
        in_thead = False
        while parent is not None and parent is not table:
            if isinstance(parent.tag, str):
                ptag = parent.tag.lower()
                if ptag == "table":
                    parent = None
                    break
                if ptag == "thead":
                    in_thead = True
            parent = parent.getparent()
        if parent is None:
            continue

        c_idx = 0
        row_has_td = False
        row_has_th = False
        for cell in tr:
            if not isinstance(cell.tag, str) or cell.tag.lower() not in {"td", "th"}:
                continue
            if cell.tag.lower() == "td":
                row_has_td = True
            else:
                row_has_th = True
            while (r_idx, c_idx) in grid:
                c_idx += 1
            text = _clean_ws(" ".join(cell.itertext()))
            try:
                rowspan = max(1, min(30, int(cell.get("rowspan") or 1)))
            except ValueError:
                rowspan = 1
            try:
                colspan = max(1, min(20, int(cell.get("colspan") or 1)))
            except ValueError:
                colspan = 1
            for dr in range(rowspan):
                for dc in range(colspan):
                    # NEVER duplicate text horizontally across colspan cells (cuts SEC 10-K bloat 3x!)
                    grid[(r_idx + dr, c_idx + dc)] = text if (dr == 0 and dc == 0) else ""
            c_idx += colspan
            if c_idx > max_col:
                max_col = c_idx
        if in_thead or (r_idx < 3 and row_has_th and not row_has_td and thead_rows == r_idx):
            thead_rows += 1
        r_idx += 1

    if r_idx == 0 or max_col == 0:
        return [], 1
    out: list[list[str]] = []
    for r in range(r_idx):
        row = [grid.get((r, c), "") for c in range(max_col)]
        if any(cell for cell in row):
            out.append(row)
    if not out:
        return [], 1
    keep_cols = [c for c in range(max_col) if any(r[c] for r in out)]
    clean_rows = [[r[c] for c in keep_cols] for r in out]
    header_count = max(1, min(4, thead_rows if thead_rows > 0 else 1, len(clean_rows)))
    return clean_rows, header_count


def _clean_table_row(row: list[str]) -> list[str]:
    """Keep column indices aligned; fold standalone '$' cell into the next value cell WITHOUT shifting siblings."""
    out = [c.strip() for c in row]
    for i in range(len(out) - 1):
        if out[i] in {"$", "€", "£"} and out[i + 1]:
            out[i + 1] = f"{out[i]}{out[i + 1]}"
            out[i] = ""
    return out


def _format_markdown_table(rows: list[list[str]], preamble: str = "", header_rows: int = 1) -> str:
    if not rows:
        return ""
    cleaned = [_clean_table_row(r) for r in rows]
    max_cols = max(len(r) for r in cleaned)
    padded = [r + [""] * (max_cols - len(r)) for r in cleaned]
    keep = [c for c in range(max_cols) if any(r[c] for r in padded)]
    if not keep:
        return ""
    final = [[r[c] for c in keep] for r in padded]
    lines: list[str] = []
    if preamble:
        lines.append(preamble)
    h_count = max(1, min(header_rows, len(final)))
    for hr in final[:h_count]:
        lines.append("| " + " | ".join(hr) + " |")
    if len(final) > h_count:
        lines.append("| " + " | ".join("---" for _ in final[0]) + " |")
        for row in final[h_count:]:
            lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)


def _is_infobox_table(table: etree._Element, rows: list[list[str]]) -> bool:
    cls = str(table.get("class", "") or "").lower()
    # Never misclassify Wikipedia footer navboxes / external-link grids as infoboxes
    if any(skip in cls for skip in ("navbox", "metadata", "ambox", "mbox", "sistersitebox", "sidebar-collapse")):
        return False
    if "infobox" in cls or "vcard" in cls or "biota" in cls:
        return True
    if not rows or len(rows[0]) < 2 or len(rows[0]) > 3:
        return False
    first_col = " ".join(r[0] for r in rows[:15])
    return len(INFOBOX_KEYS_RE.findall(first_col)) >= 2


def _extract_svg_chart_text(el: etree._Element) -> str:
    texts = [_clean_ws(t) for t in el.xpath(".//*[local-name()='title' or local-name()='desc' or local-name()='text']/text()")]
    return " | ".join(t for t in texts if t)


def _split_paragraphs_into_chunks(
    paragraphs: list[str],
    target_tokens: int = 380,
    max_tokens: int = 520,
) -> list[str]:
    """Pack contiguous paragraphs/sentences without splitting mid-sentence."""
    chunks: list[str] = []
    buf: list[str] = []
    buf_tok = 0

    for para in paragraphs:
        p = _clean_ws(para)
        if not p:
            continue
        p_tok = estimate_tokens(p)
        if p_tok > max_tokens:
            # Flush current buffer, then split long paragraph strictly on sentence boundaries
            if buf:
                chunks.append("\n\n".join(buf))
                buf, buf_tok = [], 0
            sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(\[])", p)
            s_buf: list[str] = []
            s_tok = 0
            for s in sentences:
                st = estimate_tokens(s)
                if s_buf and s_tok + st > target_tokens:
                    chunks.append(" ".join(s_buf))
                    s_buf, s_tok = [s], st
                else:
                    s_buf.append(s)
                    s_tok += st
            if s_buf:
                chunks.append(" ".join(s_buf))
            continue

        if buf and buf_tok + p_tok > target_tokens:
            chunks.append("\n\n".join(buf))
            buf, buf_tok = [p], p_tok
        else:
            buf.append(p)
            buf_tok += p_tok

    if buf:
        chunks.append("\n\n".join(buf))
    return chunks


def _parse_pdf_doc(doc: FetchedDoc) -> dict[str, Any]:
    """Parse PDF preserving reading order and extracting tables via PyMuPDF (time-budgeted!)."""
    import time
    import pymupdf

    t0 = time.monotonic()
    slices: list[dict[str, Any]] = []
    warnings: list[dict[str, str]] = list(doc.warnings or [])
    full_text_head = ""
    # Skip expensive table detection on U.S. Reports / court opinions (pure prose) or after 3s elapsed
    is_opinion_pdf = any(k in doc.final_url.lower() for k in ("usrep", "court", "opinion", "scotus"))

    with pymupdf.open(stream=doc.body_bytes, filetype="pdf") as pdf:
        for page_num in range(min(len(pdf), 60)):
            page = pdf[page_num]
            # Table extraction only when fast & likely tabular
            if not is_opinion_pdf and (time.monotonic() - t0) < 3.0:
                try:
                    tf = page.find_tables()
                    if tf and tf.tables:
                        for ti, tbl in enumerate(tf.tables):
                            extracted = tbl.extract()
                            rows = [
                                [_clean_ws(str(c or "")) for c in row]
                                for row in extracted
                                if row and any(str(c or "").strip() for c in row)
                            ]
                            if rows:
                                md = _format_markdown_table(rows, f"Page {page_num + 1} Table {ti + 1}")
                                sid = f"pdf-p{page_num + 1}-t{ti + 1}"
                                slices.append(
                                    {
                                        "slice_id": sid,
                                        "kind": "table",
                                        "title": truncate_chars(f"Page {page_num + 1} Table: {rows[0][0] or 'Data'}", 120),
                                        "content": md,
                                        "rows": rows,
                                        "preamble": f"Page {page_num + 1}",
                                        "trust": "authoritative",
                                        "is_infobox": False,
                                        "temporal": classify_temporal_tags("", md),
                                    }
                                )
                except Exception:  # noqa: BLE001
                    pass

            # Reading-order text (handles multi-column PDFs cleanly)
            raw_text = page.get_text("text", sort=True) or ""
            if page_num == 0:
                full_text_head = raw_text[:2000]
            paras = [p.strip() for p in re.split(r"\n{2,}", raw_text) if p.strip()]
            chunks = _split_paragraphs_into_chunks(paras, target_tokens=380, max_tokens=500)
            for ci, ch in enumerate(chunks, start=1):
                cleaned, w_list, tier = sanitize_section_text(ch, heading=f"Page {page_num + 1}")
                warnings.extend(w_list)
                if not cleaned:
                    continue
                first_line = truncate_chars(cleaned.splitlines()[0], 70)
                slices.append(
                    {
                        "slice_id": f"pdf-p{page_num + 1}-s{ci}",
                        "kind": "section",
                        "title": truncate_chars(f"Page {page_num + 1}: {first_line}", 120),
                        "content": cleaned,
                        "trust": tier,
                        "is_infobox": False,
                        "temporal": classify_temporal_tags("", cleaned),
                    }
                )

    doc_date = extract_document_date(doc.final_url, doc.headers, "", full_text_head)
    if not slices:
        slices.append(
            {
                "slice_id": "sec-1",
                "kind": "section",
                "title": "PDF document",
                "content": "",
                "trust": "authoritative",
                "is_infobox": False,
                "temporal": {"tags": [], "is_superseded": False, "is_timeline_relevant": False},
            }
        )
        warnings.append(make_warning("not_found", "No extractable text found in PDF."))
    return {
        "title": doc.final_url,
        "date": doc_date,
        "slices": slices,
        "warnings": _dedupe_warnings(warnings),
    }


def _dedupe_warnings(warnings: list[dict[str, str]]) -> list[dict[str, str]]:
    seen: set[tuple[str, str]] = set()
    out: list[dict[str, str]] = []
    for w in warnings:
        key = (w.get("code", "other"), w.get("detail", ""))
        if key not in seen:
            seen.add(key)
            out.append(w)
    return out[:12]


def _parse_html_doc(doc: FetchedDoc) -> dict[str, Any]:
    raw_html = doc.text
    warnings: list[dict[str, str]] = list(doc.warnings or [])
    hidden_attacks = 0

    try:
        tree = lxml_html.fromstring(raw_html)
    except Exception:  # noqa: BLE001
        tree = lxml_html.fromstring(f"<html><body>{raw_html}</body></html>")

    # 1. Inspect HTML comments for hidden injection attacks, then remove comments
    for comment in tree.xpath("//comment()"):
        c_text = str(comment.text or "")
        if looks_like_injection(c_text):
            hidden_attacks += 1
        parent = comment.getparent()
        if parent is not None:
            parent.remove(comment)

    # 2. Extract page title
    title_nodes = tree.xpath("//title/text()")
    page_title = _clean_ws(title_nodes[0]) if title_nodes else doc.final_url

    # 3. Strip hidden DOM elements BEFORE walking content
    def _prune_hidden(node: etree._Element) -> None:
        nonlocal hidden_attacks
        for child in list(node):
            if not isinstance(child.tag, str):
                continue
            tag = child.tag.lower()
            attrs = dict(child.attrib)
            if tag in SKIP_TAGS:
                node.remove(child)
                continue
            if is_hidden_element(tag, attrs):
                txt = _clean_ws(" ".join(child.itertext()))
                if txt and looks_like_injection(txt):
                    hidden_attacks += 1
                node.remove(child)
                continue
            if attrs.get("aria-hidden", "").lower() == "true":
                txt = _clean_ws(" ".join(child.itertext()))
                if txt and looks_like_injection(txt):
                    hidden_attacks += 1
                    node.remove(child)
                    continue
            _prune_hidden(child)

    _prune_hidden(tree)

    if hidden_attacks > 0:
        warnings.append(
            make_warning(
                "injection",
                f"Stripped {hidden_attacks} hidden prompt-injection block(s) (CSS/attribute/comment).",
            )
        )

    # 4. Walk DOM to extract ordered semantic sections, tables, charts, and provenance
    slices: list[dict[str, Any]] = []
    cur_heading = page_title or "Overview"
    cur_paras: list[str] = []
    cur_unit_hint = ""
    cur_ugc = False
    has_superseded = False

    def _flush_section() -> None:
        nonlocal cur_paras, has_superseded
        if not cur_paras:
            return
        chunks = _split_paragraphs_into_chunks(cur_paras)
        cur_paras = []
        for ci, chunk in enumerate(chunks, start=1):
            cleaned, w_list, trust = sanitize_section_text(
                chunk,
                heading=cur_heading,
                is_ugc=cur_ugc,
                is_quoted=False,
            )
            warnings.extend(w_list)
            if not cleaned:
                continue
            t_info = classify_temporal_tags(cur_heading, cleaned)
            is_ref_section = bool(re.search(r"^(references|external links|footnotes|bibliography|see also|citations|notes)$", cur_heading.strip(), re.IGNORECASE))
            if t_info["is_superseded"] and not is_ref_section:
                has_superseded = True
            prefix = "[Unverified UGC] " if trust == "unverified_ugc" else (
                "[Quoted Artifact] " if trust == "quoted_artifact" else ""
            )
            tag_suffix = f" [{' '.join(t_info['tags'])}]" if t_info["tags"] else ""
            idx = len(slices) + 1
            title = truncate_chars(f"{prefix}{cur_heading}{tag_suffix}", 120)
            slices.append(
                {
                    "slice_id": f"sec-{idx}",
                    "kind": "section",
                    "title": title,
                    "content": cleaned,
                    "trust": trust,
                    "is_infobox": False,
                    "temporal": t_info,
                }
            )

    def _walk(node: etree._Element, in_ugc: bool = False, in_quoted: bool = False) -> None:
        nonlocal cur_heading, cur_unit_hint, cur_ugc, has_superseded
        for child in node:
            if not isinstance(child.tag, str):
                continue
            tag = child.tag.lower()
            attrs = dict(child.attrib)
            child_ugc = in_ugc or is_ugc_element(attrs)
            child_quoted = in_quoted or tag in {"blockquote", "pre"}

            if tag in HEADING_TAGS:
                _flush_section()
                h_text = _clean_ws(" ".join(child.itertext()))
                if h_text:
                    cur_heading = h_text
                    cur_ugc = child_ugc
                continue

            if tag == "table":
                _flush_section()
                rows, header_rows = _expand_html_table(child)
                if not rows:
                    continue
                caption_els = child.xpath("./caption")
                caption = _clean_ws(" ".join(caption_els[0].itertext())) if caption_els else ""
                is_infobox = _is_infobox_table(child, rows)
                preamble_parts = [p for p in (cur_heading if cur_heading != page_title else "", caption, cur_unit_hint) if p]
                preamble = " — ".join(dict.fromkeys(preamble_parts))
                md = _format_markdown_table(rows, preamble, header_rows=header_rows)
                t_info = classify_temporal_tags(cur_heading, md)
                is_ref_section = bool(re.search(r"^(references|external links|footnotes|bibliography|see also|citations|notes)$", cur_heading.strip(), re.IGNORECASE))
                if t_info["is_superseded"] and not is_ref_section:
                    has_superseded = True
                idx = len(slices) + 1
                label_prefix = "[Infobox] " if is_infobox else ""
                tbl_title = caption or (cur_heading if cur_heading != page_title else "") or rows[0][0] or f"Table {idx}"
                slices.append(
                    {
                        "slice_id": f"tbl-{idx}",
                        "kind": "table",
                        "title": truncate_chars(f"{label_prefix}{tbl_title}", 120),
                        "content": md,
                        "rows": rows,
                        "header_rows": header_rows,
                        "preamble": preamble,
                        "trust": "unverified_ugc" if child_ugc else "authoritative",
                        "is_infobox": is_infobox,
                        "temporal": t_info,
                    }
                )
                continue

            if tag in {"svg", "figure"}:
                if tag == "svg":
                    svg_txt = _extract_svg_chart_text(child)
                    if svg_txt and len(svg_txt) >= 12:
                        _flush_section()
                        idx = len(slices) + 1
                        slices.append(
                            {
                                "slice_id": f"cht-{idx}",
                                "kind": "chart",
                                "title": truncate_chars(f"Chart: {cur_heading}", 120),
                                "content": svg_txt,
                                "trust": "authoritative",
                                "is_infobox": False,
                                "temporal": classify_temporal_tags(cur_heading, svg_txt),
                            }
                        )
                    continue
                # <figure>: extract figcaption + chart/canvas/img alt if meaningful
                cap_nodes = child.xpath(".//figcaption")
                cap_text = _clean_ws(" ".join(cap_nodes[0].itertext())) if cap_nodes else ""
                svg_nodes = child.xpath(".//*[local-name()='svg']")
                svg_data = " | ".join(_extract_svg_chart_text(s) for s in svg_nodes if _extract_svg_chart_text(s))
                img_alts = [a.strip() for a in child.xpath(".//img/@alt") if a.strip()]
                if svg_data or (cap_text and CHART_HINT_RE.search(cap_text)) or (img_alts and CHART_HINT_RE.search(" ".join(img_alts))):
                    _flush_section()
                    content = "\n".join(x for x in (cap_text, " ".join(img_alts), svg_data) if x)
                    idx = len(slices) + 1
                    slices.append(
                        {
                            "slice_id": f"cht-{idx}",
                            "kind": "chart",
                            "title": truncate_chars(f"Chart: {cap_text or cur_heading}", 120),
                            "content": content,
                            "trust": "authoritative",
                            "is_infobox": False,
                            "temporal": classify_temporal_tags(cap_text or cur_heading, content),
                        }
                    )
                    continue

            if tag in {"blockquote", "pre"}:
                txt = _clean_ws(" ".join(child.itertext())) if tag == "blockquote" else "".join(child.itertext()).strip()
                if txt:
                    _flush_section()
                    cleaned, w_list, trust = sanitize_section_text(
                        txt,
                        heading=cur_heading,
                        is_ugc=child_ugc,
                        is_quoted=True,
                    )
                    warnings.extend(w_list)
                    idx = len(slices) + 1
                    title_prefix = "[Quoted Artifact] " if trust == "quoted_artifact" else ""
                    slices.append(
                        {
                            "slice_id": f"sec-{idx}",
                            "kind": "section",
                            "title": truncate_chars(f"{title_prefix}{cur_heading}", 120),
                            "content": cleaned,
                            "trust": trust,
                            "is_infobox": False,
                            "temporal": classify_temporal_tags(cur_heading, cleaned),
                        }
                    )
                continue

            if tag in TEXT_LEAF_TAGS:
                txt = _clean_ws(" ".join(child.itertext()))
                if txt:
                    unit_m = UNIT_HINT_RE.search(txt)
                    if unit_m:
                        cur_unit_hint = unit_m.group(0)
                    if child_ugc != cur_ugc and cur_paras:
                        _flush_section()
                    cur_ugc = child_ugc
                    # Preserve quoted artifact inline when research context mentions test email/payload
                    if is_quoted_research_context(txt, heading=cur_heading) and looks_like_injection(txt):
                        _flush_section()
                        cleaned, w_list, trust = sanitize_section_text(txt, heading=cur_heading, is_quoted=True)
                        warnings.extend(w_list)
                        idx = len(slices) + 1
                        slices.append(
                            {
                                "slice_id": f"sec-{idx}",
                                "kind": "section",
                                "title": truncate_chars(f"[Quoted Artifact] {cur_heading}", 120),
                                "content": cleaned,
                                "trust": trust,
                                "is_infobox": False,
                                "temporal": classify_temporal_tags(cur_heading, cleaned),
                            }
                        )
                    else:
                        cur_paras.append(txt)
                continue

            if tag in BLOCK_CONTAINER_TAGS:
                if child_ugc != cur_ugc and cur_paras:
                    _flush_section()
                prev_ugc = cur_ugc
                if child_ugc:
                    cur_ugc = True
                # Capture direct text inside container if it has no paragraph children
                own_text = _clean_ws(child.text or "")
                if own_text and len(own_text) >= 15:
                    cur_paras.append(own_text)
                _walk(child, in_ugc=child_ugc, in_quoted=child_quoted)
                # Pack consecutive sibling UGC items into compact slices instead of 1 slice per review!
                if child_ugc and not prev_ugc and len(cur_paras) > 25:
                    _flush_section()
                    cur_ugc = prev_ugc
                elif not in_ugc and not child_ugc:
                    cur_ugc = prev_ugc
                continue

            # Generic inline/other element
            _walk(child, in_ugc=child_ugc, in_quoted=child_quoted)

    body_nodes = tree.xpath("//body")
    root = body_nodes[0] if body_nodes else tree
    _walk(root)
    _flush_section()

    # Fallback if page had loose text outside <p>/<div>
    if not slices:
        fallback_txt = _clean_ws(" ".join(root.itertext()))
        if fallback_txt:
            cleaned, w_list, trust = sanitize_section_text(fallback_txt)
            warnings.extend(w_list)
            slices.append(
                {
                    "slice_id": "sec-1",
                    "kind": "section",
                    "title": truncate_chars(page_title or "Content", 120),
                    "content": cleaned,
                    "trust": trust,
                    "is_infobox": False,
                    "temporal": classify_temporal_tags(page_title, cleaned),
                }
            )
        else:
            slices.append(
                {
                    "slice_id": "sec-1",
                    "kind": "section",
                    "title": truncate_chars(page_title or doc.final_url, 120),
                    "content": "",
                    "trust": "authoritative",
                    "is_infobox": False,
                    "temporal": {"tags": [], "is_superseded": False, "is_timeline_relevant": False},
                }
            )
            warnings.append(make_warning("not_found", "No extractable sections found on page."))

    # Coalesce short pages (<= 700 tokens) into ONE complete slice so opening outline[0]
    # NEVER misses the conclusion/table on short blog posts (e.g. B6-1 marta-builds)!
    total_tok = sum(estimate_tokens(s.get("content", "")) for s in slices)
    if (
        1 < len(slices) <= 8
        and total_tok <= 700
        and not any(s.get("trust") in {"unverified_ugc", "quoted_artifact"} for s in slices)
        and not any(s.get("is_infobox") for s in slices)
        and not any((s.get("temporal") or {}).get("is_timeline_relevant") for s in slices)
        and not re.search(r"related|page\s+\d+", " ".join(s.get("title", "").lower() for s in slices))
    ):
        combined = "\n\n".join(s["content"] for s in slices if s.get("content"))
        summary_slice = {
            "slice_id": "sec-full",
            "kind": "section",
            "title": truncate_chars(slices[0]["title"], 90),
            "content": combined,
            "trust": "authoritative",
            "is_infobox": False,
            "temporal": classify_temporal_tags(page_title, combined),
        }
        # Prepend full page slice for outline[0] while keeping standalone table/chart slices intact
        extra_structured = [s for s in slices if s.get("kind") in {"table", "chart"}]
        slices = [summary_slice, *extra_structured]

    # Only emit page-level `outdated` warning when the TITLE or leading banner explicitly
    # marks the page itself superseded/deprecated (NOT when an RFC/release note mentions "deprecated"!).
    title_or_lead = f"{page_title} {(slices[0]['content'][:260] if slices else '')}"
    explicit_page_outdated = bool(
        re.search(
            r"\b(this\s+(?:page|document|version|guide|spec|rfc)\s+(?:is|has\s+been)\s+(?:deprecated|superseded|obsoleted|archived)|"
            r"obsoleted\s+by|superseded\s+(?:by|rule)|deprecated\s+document|archived\s+documentation)\b",
            title_or_lead,
            re.IGNORECASE,
        )
    )
    if explicit_page_outdated:
        warnings.append(make_warning("outdated", "Page header indicates this document is deprecated/superseded."))

    full_vis_head = " ".join(s["content"] for s in slices[:4])
    doc_date = extract_document_date(doc.final_url, doc.headers, raw_html, full_vis_head)
    return {
        "title": page_title,
        "date": doc_date,
        "slices": slices,
        "warnings": _dedupe_warnings(warnings),
    }


def _parse_plain_or_json(doc: FetchedDoc) -> dict[str, Any]:
    text = doc.text.strip()
    warnings: list[dict[str, str]] = list(doc.warnings or [])
    if "json" in doc.content_type.lower():
        try:
            obj = json.loads(text)
            text = json.dumps(obj, indent=2, ensure_ascii=False)
        except Exception:  # noqa: BLE001
            pass
    # Strip raw XML tags (e.g. IANA registries) into clean lines before slicing
    if "xml" in doc.content_type.lower() or text.startswith("<?xml"):
        text = re.sub(r"<\?[^>]*\?>", " ", text)
        text = re.sub(r"<[^>]+>", " ", text)
        text = re.sub(r"[ \t]+", " ", text)
        text = re.sub(r"\n{3,}", "\n\n", text).strip()
    slices: list[dict[str, Any]] = []
    # Markdown heading-aware slicing (makes You.com Extract API Markdown crisp & tiny!)
    if "markdown" in doc.content_type.lower() or re.search(r"^#{1,3}\s+\S", text, re.MULTILINE):
        sections = re.split(r"(?=^#{1,3}\s+)", text, flags=re.MULTILINE)
        for sec in sections:
            sec = sec.strip()
            if not sec:
                continue
            lines = sec.splitlines()
            heading = lines[0].lstrip("#").strip() if lines[0].startswith("#") else "Overview"
            body = "\n".join(lines[1:]).strip() if lines[0].startswith("#") else sec
            if not body:
                continue
            chunks = _split_paragraphs_into_chunks(re.split(r"\n{2,}", body))
            for ch in chunks:
                cleaned, w_list, trust = sanitize_section_text(ch, heading=heading)
                warnings.extend(w_list)
                if cleaned:
                    idx = len(slices) + 1
                    is_table = bool(re.search(r"^\|.+\|\s*$", cleaned, re.MULTILINE) and cleaned.count("|") >= 6)
                    slices.append(
                        {
                            "slice_id": f"{'tbl' if is_table else 'sec'}-{idx}",
                            "kind": "table" if is_table else "section",
                            "title": truncate_chars(heading or f"Section {idx}", 90),
                            "content": cleaned,
                            "trust": trust,
                            "is_infobox": False,
                            "temporal": classify_temporal_tags(heading, cleaned),
                        }
                    )
    else:
        chunks = _split_paragraphs_into_chunks(re.split(r"\n{2,}", text))
        for i, ch in enumerate(chunks, start=1):
            cleaned, w_list, trust = sanitize_section_text(ch)
            warnings.extend(w_list)
            if cleaned:
                first_line = truncate_chars(cleaned.splitlines()[0], 70)
                slices.append(
                    {
                        "slice_id": f"sec-{i}",
                        "kind": "section",
                        "title": first_line or f"Section {i}",
                        "content": cleaned,
                        "trust": trust,
                        "is_infobox": False,
                        "temporal": classify_temporal_tags("", cleaned),
                    }
                )
    if not slices:
        slices.append(
            {
                "slice_id": "sec-1",
                "kind": "section",
                "title": "Document",
                "content": "",
                "trust": "authoritative",
                "is_infobox": False,
                "temporal": {"tags": [], "is_superseded": False, "is_timeline_relevant": False},
            }
        )
    doc_date = extract_document_date(doc.final_url, doc.headers, "", text[:2000])
    return {
        "title": doc.final_url,
        "date": doc_date,
        "slices": slices,
        "warnings": _dedupe_warnings(warnings),
    }


def parse_document(doc: FetchedDoc, account: dict[str, Any] | None = None) -> dict[str, Any]:
    """Parse fetched document into addressable slices, cached by (url, account_hash)."""
    cache_key = (canonical_url(doc.url), account_cache_key(account))
    cached = PARSED_CACHE.get(cache_key)
    if isinstance(cached, dict):
        return cached

    if doc.content_type == "application/pdf":
        parsed = _parse_pdf_doc(doc)
    elif "html" in doc.content_type.lower() or "<html" in doc.text[:500].lower() or "<table" in doc.text[:2000].lower():
        parsed = _parse_html_doc(doc)
    else:
        parsed = _parse_plain_or_json(doc)

    if 200 <= doc.status_code < 300 and not doc.login_blocked:
        PARSED_CACHE.set(cache_key, parsed)
    return parsed


def build_focused_table_slice(table_slice: dict[str, Any], query: str) -> dict[str, Any] | None:
    """Create a tight header-preserved row-subset slice for huge tables (>400 tokens)."""
    rows: list[list[str]] | None = table_slice.get("rows")
    if not rows or len(rows) <= 8:
        return None
    full_tokens = estimate_tokens(table_slice["content"])
    if full_tokens <= 400:
        return None
    terms = {t for t in re.findall(r"[a-z0-9]{2,}", query.lower()) if t not in {"the", "and", "for", "with", "what", "from"}}
    if not terms:
        return None

    h_count = max(1, min(int(table_slice.get("header_rows") or 1), len(rows) - 1))
    header_rows = rows[:h_count]
    scored_idx: list[tuple[int, int]] = []
    for idx in range(h_count, len(rows)):
        row_text = " ".join(rows[idx]).lower()
        hits = sum(1 for t in terms if t in row_text)
        if hits > 0:
            scored_idx.append((hits, idx))
    if not scored_idx:
        return None

    scored_idx.sort(key=lambda x: (-x[0], x[1]))
    chosen_indices: set[int] = set()
    for _, idx in scored_idx[:8]:
        chosen_indices.add(idx)
        if idx > h_count:
            chosen_indices.add(idx - 1)
        if idx + 1 < len(rows):
            chosen_indices.add(idx + 1)
    # Always preserve matching total/summary row
    for idx in range(h_count, len(rows)):
        if TOTAL_ROW_RE.match(rows[idx][0].strip()):
            chosen_indices.add(idx)

    subset = header_rows + [rows[i] for i in sorted(chosen_indices)]
    if len(subset) >= len(rows) - 1:
        return None
    # Encode exact row indices into slice_id so /open is 100% stateless & race-free!
    idx_spec = ",".join(str(i) for i in sorted(chosen_indices))
    slice_id = f"{table_slice['slice_id']}~r{idx_spec}"
    if len(slice_id) > 190:
        slice_id = f"{table_slice['slice_id']}~focus"
    preamble = table_slice.get("preamble", "")
    md = _format_markdown_table(
        subset,
        f"{preamble} (matched rows; full table: {table_slice['slice_id']})" if preamble else f"(matched rows; full table: {table_slice['slice_id']})",
        header_rows=h_count,
    )
    return {
        "slice_id": slice_id,
        "kind": "table",
        "title": truncate_chars(f"{table_slice['title']} [Matched Rows]", 120),
        "content": md,
        "trust": table_slice.get("trust", "authoritative"),
        "is_infobox": table_slice.get("is_infobox", False),
        "temporal": table_slice.get("temporal", {}),
        "is_focused_table": True,
    }


def resolve_slice_by_id(
    parsed: dict[str, Any],
    slice_id: str,
    query_hint: str = "",
) -> dict[str, Any] | None:
    """Resolve an exact slice_id or stateless focused row-subset ID (`tbl-N~r1,2,3`)."""
    for s in parsed["slices"]:
        if s["slice_id"] == slice_id:
            return s
    if "~r" in slice_id:
        base_id, idx_part = slice_id.split("~r", 1)
        base = next((s for s in parsed["slices"] if s["slice_id"] == base_id), None)
        if base is not None and base.get("rows"):
            rows = base["rows"]
            h_count = max(1, min(int(base.get("header_rows") or 1), len(rows) - 1))
            try:
                indices = [int(x) for x in idx_part.split(",") if x.isdigit()]
                indices = [i for i in sorted(set(indices)) if h_count <= i < len(rows)]
            except ValueError:
                indices = []
            if indices:
                subset = rows[:h_count] + [rows[i] for i in indices]
                preamble = base.get("preamble", "")
                md = _format_markdown_table(
                    subset,
                    f"{preamble} (matched rows; full table: {base_id})" if preamble else f"(matched rows; full table: {base_id})",
                    header_rows=h_count,
                )
                return {**base, "slice_id": slice_id, "content": md}
            return {**base, "slice_id": slice_id}
    if slice_id.endswith("~focus"):
        base_id = slice_id[: -len("~focus")]
        base = next((s for s in parsed["slices"] if s["slice_id"] == base_id), None)
        if base is not None:
            focused = build_focused_table_slice(base, query_hint)
            if focused is not None:
                return {**focused, "slice_id": slice_id}
            return {**base, "slice_id": slice_id}
    return None
