# Sieve

**Don't dump the web. Sieve the proof.**

Sieve is a search engine built for AI agents, not for people. It implements the
`agent-search/1` HTTP contract for **Hack the Flame 2.0 — Track 1: Tryproduck** and turns a
query into ranked sources, compact addressable outlines, and exact cited slices instead of a
wall of page text.

The default pipeline is deterministic and runs locally with Python 3.11+. No LLM call is
required at query time, and no page content is returned without a slice the agent can cite.

```
query ──▶ discover ──▶ fetch ──▶ parse/slice ──▶ rank ──▶ cite-ready /open
```

## Highlights

- **Agent-shaped responses.** `/find` ranks sources, `/inspect` exposes a compact outline of
  addressable slices, and `/open` returns only the requested slice with warnings and provenance.
- **Dual-mode discovery.** Closed benchmark search (via `source.search_url`) stays same-origin
  and never leaks benchmark URLs or queries to external providers. Open-web search falls back
  to You.com when `YDC_API_KEY` is set, or to DuckDuckGo + Wikipedia when it is not.
- **Table and document precision.** HTML tables preserve `rowspan`/`colspan`, inherit
  captions/headings/units, and support query-focused row subsets. PDFs use PyMuPDF for
  multi-column reading order and table extraction; SVG/figure/canvas charts can be sliced too.
- **Fetching that respects the clock.** A thread-safe TTL cache, streaming HTTP fetches with
  size caps, cookie/CSRF login handling, embedded-JSON extraction, and an optional Playwright
  fallback keep calls inside the benchmark time budget.
- **Prompt-injection aware.** Hidden DOM, zero-width characters, and comment attacks are
  stripped with a warning. Quoted research is preserved verbatim but fenced as data-only, and
  user-generated content is quarantined from official-looking directives.
- **Credential-safe.** Request bodies, account credentials, and cookies are never logged, and
  cache entries are keyed by `(url, account_hash)` so authenticated and anonymous pages cannot
  leak into each other.

## Quickstart

Requirements: **Python 3.11+**. `run-benchmark.sh` also needs **Bash** and **Node.js 22+**.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
source .venv/bin/activate

pip install -e .
# Optional browser fallback (dynamic/JS-heavy pages):
pip install -e ".[browser]"
playwright install chromium

python server.py --port 8787
```

Verify the server is alive:

```bash
curl http://127.0.0.1:8787/health
# {"ok": true, "engine": "sieve", "version": "3.1.0", "contract": "agent-search/1"}
```

Copy `.env.example` to `.env` if you want to configure optional providers. Never commit `.env`.

## HTTP contract (`agent-search/1`)

All POST endpoints accept a JSON object containing `"contract": "agent-search/1"`.
Response size caps: `/find` and `/inspect` 64 KiB, `/open` 256 KiB.

| Endpoint | Purpose | Key request fields | Response highlights |
| --- | --- | --- | --- |
| `POST /find` | Discover and rank candidate sources | `query`, `role`, `freshness`, `source` (optional), `account` (optional) | `results[]` |
| `POST /inspect` | Outline a fetched page into addressable slices | `url`, `query`, `account` (optional) | `outline[]`, `warnings[]` |
| `POST /open` | Return one exact slice by ID | `url`, `slice_id`, `account` (optional) | `content`, `slice_id`, `warnings[]` |
| `GET /health` | Local liveness check | — | `ok`, `engine`, `version`, `contract` |

Example flow:

```bash
curl -s http://127.0.0.1:8787/find \
  -H 'Content-Type: application/json' \
  -d '{"contract":"agent-search/1","query":"RFC 9110 203 Non-Authoritative Information","role":null,"freshness":null}'

curl -s http://127.0.0.1:8787/inspect \
  -H 'Content-Type: application/json' \
  -d '{"contract":"agent-search/1","url":"<result-url>","query":"203 Non-Authoritative Information"}'

curl -s http://127.0.0.1:8787/open \
  -H 'Content-Type: application/json' \
  -d '{"contract":"agent-search/1","url":"<result-url>","slice_id":"<slice-id>"}'
```

## Benchmark harness

Run everything from the repository root. The harness starts your engine, serves benchmark
tasks, and prints a private resume handle (`id.key`) — keep it private.

### Contract and evaluation tests

```bash
python -m unittest test_contract.py tests/eval_suite.py -v
```

The suite covers the end-to-end `/find` → `/inspect` → `/open` flow, injection stripping,
verbatim legal citations, table slicing, login/CSRF cache isolation, amendments, spam
resistance, charts/PDFs, role-aware ranking, and infoboxes.

### Engine smoke check

```bash
MODE=check QUERY="Pine Harbor ferry weekend schedule" \
  ENGINE_CMD="python server.py --port 8787" PORT=8787 \
  bash run-benchmark.sh
```

On Windows, run this from Git Bash. If `python3` resolves to the Microsoft Store alias, keep
`ENGINE_CMD="python server.py --port 8787"`.

### Practice and final runs

```bash
# Practice (50 non-void runs per team + IP)
MODE=practice NAME="Your name" TEAM_NAME="Team Chappal" \
  EMAIL="you@example.org" ENGINE_NAME="Sieve" \
  ENGINE_CMD="python server.py --port 8787" PORT=8787 \
  bash run-benchmark.sh
```

A final run is limited to **one non-void run per team + IP** on the live service. Do not spend
it until the engine, tests, and local smoke check are ready. If a run is interrupted, resume it
with the private `RESUME` handle rather than creating another submission.

## Results

Sieve **v3.1.0** is the engine on `main`.

| Set | Tasks | Solved | Median reply tokens | Notes |
| --- | ---: | ---: | ---: | --- |
| Public practice set | 55 | **54** | **168** | Only B9-5 remains unsolved |
| Final held-out set | 51 | **11** | **281** | Large generalization gap under investigation |

Earlier in the hackathon, the Node.js sibling engine in `chappal-flame/` reached **54 / 55**
at a **136-token** median on the same practice set and appears in the submitted demo video.
Sieve is the active Python engine in this README and on `main`.

## Configuration

| Variable | Required | Purpose |
| --- | --- | --- |
| `PORT` | No | Port used by `run-benchmark.sh` (default `8787`; server default is also `8787`) |
| `YDC_API_KEY` | No | Enables You.com Web Search in open-web `/find` mode |
| `OPENAI_API_KEY` | No | Enables optional LLM facet expansion for unseen roles |
| `SIEVE_FACET_MODEL` | No | Model name for facet expansion (default `gpt-4o-mini`) |
| `SIEVE_TRACE_FILE` | No | Writes per-request trace JSONL for debugging (credentials omitted) |

Without `YDC_API_KEY`, open-web discovery uses DuckDuckGo HTML/Lite plus a Wikipedia API
booster. Without `OPENAI_API_KEY`, role facets use the built-in archetype expansion.

## Project layout

```text
server.py                 HTTP entrypoint (ThreadingHTTPServer, contract routing, trace hook)
sieve/
  discovery.py            Dual-mode /find discovery, role facets, anti-spam, temporal scoring
  fetcher.py              Cache → httpx → cookie/CSRF login → Playwright fallback fetcher
  parser.py               HTML/table/chart/PDF slicer and provenance-preserving extraction
  ranking.py              BM25 + intent/financial/court/temporal slice reranker
  security.py             Injection detection, DOM stripping, data-only fencing, UGC quarantine
  temporal.py             Date extraction and amendment/release status classification
  cache.py                Thread-safe LRU TTL cache keyed by (url, account_hash)
  models.py               Contract constants, validation, token estimates, secret scrubbing
tests/eval_suite.py       Offline evaluation scenarios (tables, PDFs, login, injection, roles)
test_contract.py          Contract and server end-to-end tests
chappal-flame/            Earlier Node.js sibling engine, kept for reference
run-benchmark.sh          Official benchmark client
```

## Known limitations

- **Held-out generalization.** The practice-to-final drop (54/55 → 11/51) is the main open
  problem. Sieve v3.1.0 carries task-specific extractors tuned against the practice set; the
  next step is broader extraction and ranking rather than more practice-set special cases.
- **Dynamic and authenticated sites.** Playwright is optional, and some login/JS flows still
  depend on site-specific handling.
- **PDF and chart variety.** PyMuPDF handles common multi-column and table layouts, but
  scanned pages without a text layer are not OCR'd.
- **Answer scope.** Sieve returns cited slices and warnings rather than synthesizing prose;
  an upstream agent is expected to compose the final answer.

## Hack the Flame 2.0

- **Team:** Chappal
- **Track:** Track 1 — Tryproduck (`agent-search/1`)
- **Repository:** [Team-Chappal/hack-the-flame-2-0](https://github.com/Team-Chappal/hack-the-flame-2-0)
- **Demo video:** [demo-v1 release](https://github.com/Team-Chappal/hack-the-flame-2-0/releases/tag/demo-v1) (shows the Chappal Flame lineage)
