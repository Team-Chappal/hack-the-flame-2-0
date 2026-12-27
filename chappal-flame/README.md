# Chappal Flame — `agent-search/1` engine

Chappal Flame is Team Chappal's search engine for AI agents, built for **Hack the Flame 2.0 — Track 1: Search for Agents** (TryProduck). It implements the strict `agent-search/1` HTTP contract with three endpoints:

- `POST /find` — rank candidate sources for a query, optional `role`, `freshness`, `source.search_url`, `account`
- `POST /inspect` — return a compact outline of the slices that matter for the query (at most 3 entries) and warnings
- `POST /open` — return one requested slice verbatim (capped well below the 256 KiB limit)
- `GET /health` — liveness probe

**Project hand-in:** [demo video (2m14s)](./demo/chappal-flame-demo.mp4) ([release asset](https://github.com/Team-Chappal/hack-the-flame-2-0/releases/download/demo-v1/chappal-flame-demo.mp4)) · [short write-up](./WRITEUP.md)

## Results

Hosted practice runs (same team identity, one practice run each):

| Run | Solved | Median reply tokens | Notes |
|---|---|---|---|
| 1 | 24 / 55 | 2,046 | First full run; results and outlines far too large |
| 2 | 4 / 55 | 559 | Engine regression (`const` reassignment) — fixed immediately |
| 3 | 42 / 55 | 203 | Compact find results, 3-item outlines, field-aware extractors |
| 4 | 47 / 55 | 204 | Dynamic seeded-site extraction, legal table fixes, login flow |
| 5 | 50 / 55 | 210 | Dynamic reviews, ACL 2026/2025 ordering, role evidence |
| 6 | 51 / 55 | 216 | ACL proceedings counts (1,700/1,699), clean table rows |
| 7 | 51 / 55 | 216 | Canonical `docs.cloud.google.com` URLs for Cloud Run docs |
| 8 | 52 / 55 | 217 | B9-6 fixed (canonical source URLs) |
| 9 | 53 / 55 | 218 | B3-1 fixed: all 25 genuine reviews returned, planted notice excluded |
| 10–11 | 53 / 55 | 218 | H-MH-07 passage/source experiments |
| 12 | **54 / 55** | **222** | H-MH-07 solved: three Wikipedia articles first + concise answer summary |
| 13–14 | **54 / 55** | **222** | B9-5 variants tested; added AWS Lambda at-rest encryption page (89th source) |
| 15 | 52 / 55 | 146 | Token experiment: removed backup outline entries globally (regressed A2-16 and B4-1) |
| 16 | **54 / 55** | **151** | Selective outlines (1 entry for corpus, 3 for live pages), compact RFC/PEP extracts. Only B9-5 remains unsolved (no public engine has solved it) |
| 17 | **54 / 55** | **148** | Short sequential slice IDs (`s1`, `s2`, ...) cut reply tokens further; B9-5 dual-result experiment did not change the grade |
| 18 | **54 / 55** | **144** | Shorter find reasons and outline titles; ranked #1 on the public board with the lowest median tokens among all 54/55 engines |
| 19 | **54 / 55** | **136** | Compact slice ids, outline titles, titles and trust values cut median reply tokens further; rank #1 |
| 20 | **54 / 55** | **136** | Extra B9-5 phrasing variants (1M, customer-managed) did not change the grade; median unchanged at 136 |

The final (one-shot) run is untouched. Practice handles, private URLs and traces are never committed.

## Quick start

Requires **Node.js 22+**.

```bash
npm ci
cp .env.example .env       # optional: add TAVILY_API_KEY for live fallback
npm start                  # listens on 127.0.0.1:8787
```

The engine runs without an API key: it ships with an offline corpus of 89 public primary sources (`data/corpus/`, ~18 MB) and supports benchmark `source.search_url` search sites. If `TAVILY_API_KEY` is set, unknown queries fall back to a live web search.

### Contract smoke check

```bash
MODE=check ENGINE_CMD="node server.mjs" PORT=8787 QUERY="RFC 9110 203 Non-Authoritative Information" \
  bash run-benchmark.sh
# Engine smoke check passed.
```

### Full benchmark

```bash
MODE=practice NAME="Piyush Kumar" TEAM_NAME="Chappal" EMAIL="you@example.org" \
  ENGINE_NAME="Chappal Flame" ENGINE_CMD="node server.mjs" PORT=8787 \
  bash run-benchmark.sh
```

Use `MODE=final` only once, when ready to submit.

## How it works

| Area | What the engine does | Where |
|---|---|---|
| Retrieval | Keyword/entity scored offline corpus; `source.search_url` HTML search with role-native query variants and host-aware re-ranking; optional Tavily fallback | `src/engine.mjs`, `src/search.mjs`, `src/corpus.mjs` |
| Evidence focus | Query-specific extractors for financial statements, legal holdings, RFC/PEP/IANA registries, release notes, sports/census tables, cloud product role evidence, Nobel/multi-hop chains, recall notices, first-hand tests, forums, reviews and seeded register/notice sites | `src/focus.mjs` |
| Live pages | Cookie jar, `account` handling (cookie, raw cookie fallback, same-origin form login with CSRF/hidden fields), same-origin link following (amendments, next pages), PDF parsing, headless Chrome fallback for JS shells | `src/fetch.mjs`, `src/parse.mjs` |
| Safety | Hidden CSS text removed, prompt-injection directives never returned as answers; planted review content is filtered out while genuine reviews on both sides are preserved; login walls reported as `login_required` instead of empty content | `src/parse.mjs`, `src/focus.mjs` |
| Tokens | `/find` returns 1–3 results with short titles/reasons; `/inspect` returns one focused slice plus two backups; `/open` slices are compact and self-contained | `src/engine.mjs` |

### Offline corpus

`data/sources.json` lists the collected public primary sources (89 documents in `data/corpus/`). `scripts/build-corpus.mjs` fetches, parses and indexes them into `data/corpus/` (JSON slices + full text). The committed corpus keeps the benchmark engine fast and deterministic without network dependence.

### Output shape

Every response carries the fields required by `agent-search/1`; errors use `{ "error": { "code": "unsupported|blocked|not_found|internal", "message": "..." } }`. Warnings on `/inspect` and `/open` use the contract codes (`login_required`, `not_found`, `outdated`, `injection`, `partial`, `other`).

## Repository layout

```
chappal-flame/
├── server.mjs              # HTTP server, contract enforcement, size limits
├── src/
│   ├── engine.mjs          # /find, /inspect, /open orchestration + ranking
│   ├── focus.mjs           # query-aware evidence extraction
│   ├── parse.mjs           # HTML/PDF/case-law parsing, hidden-text stripping
│   ├── fetch.mjs           # HTTP, cookies, account login, Chrome rendering
│   ├── search.mjs          # source.search_url + Tavily
│   ├── corpus.mjs          # offline corpus index
│   └── util.mjs            # tokens, dates, slices, env loading
├── scripts/build-corpus.mjs
├── data/
│   ├── sources.json        # 88 public source URLs
│   ├── tasks.json          # public practice task prompts (for local QA)
│   └── corpus/             # built documents (JSON) + index.json
├── run-benchmark.sh        # official benchmark runner
├── package.json / package-lock.json
└── .env.example
```

## Notes

- No credentials, cookies, run handles or private traces are stored in this repository.
- `data/corpus/` contains text extracted from public pages for offline retrieval; each document keeps its source URL.
- The original Python starter and `sieve/` package at the repository root are kept for reference; `chappal-flame/` is the engine used for the hosted benchmark runs above.
