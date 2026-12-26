# Hack the Flame 2.0 — Complete Hackathon Guide

> **Sources consolidated (checked Dec 26, 2026 ~18:00 IST):**
> - Local PDFs: [`tryproduck track.pdf`](./tracks/tryproduck%20track.pdf) · [`YDC_hackathon_track_10222026.pdf`](./tracks/YDC_hackathon_track_10222026.pdf)
> - Nymble Event Page: https://thenymble.com/events/hack-the-flame-2-0
> - Produck Track Page: https://hack.produck.dev/flame/
> - Produck Benchmark Guide: https://hack.produck.dev/flame/benchmark
> - Produck Live Leaderboard: https://bench.hack.produck.dev/board/flame ([JSON](https://bench.hack.produck.dev/v1/leaderboard/flame))
> - Produck Submission Form: https://bench.hack.produck.dev/submit
> - Produck Account Signup: https://agentic.tryproduck.com/hackathon/flame
> - Produck Challenge Brief (Claude Artifact): https://claude.ai/artifact/6JDoXSzzeT7rAVF1Z91x9h
> - You.com Homepage & Docs: https://you.com/ · https://you.com/docs/quickstart

---

## 1. Event Overview & Logistics

| Item | Details |
| --- | --- |
| **Event** | Hack the Flame 2.0 (24-hour online hackathon) |
| **Organizer** | Ignite Room (hosted on Nymble) |
| **Track Partners** | **Tryproduck (Quackathon × Hack the Flame 2.0)** & **You.com** |
| **Mode / Cost** | Online · Free to enter |
| **Registrations** | 1,264 registered (registration closed Wed, Dec 16, 2026) |
| **Team Size** | **Main event (Nymble):** 2–4 members (no solo entries). **Produck track page:** 1–4 members (solo OK on track page, 18+, India-based). |
| **Shortlisting** | No PPT round — shortlisted by combined public GitHub profile review (with accommodations for fresher teams). |
| **Community Links** | Produck Discord: https://discord.gg/67v9uHJhv · Produck WhatsApp: https://chat.whatsapp.com/FLuvHbGPeRV6u5nwbziart · You.com Discord (`#hackathons`): https://you.com/discord · Nymble support: `support@thenymble.com` |

### ⚠️ Schedule Discrepancies (Verify Exact Deadline on Discord/WhatsApp)

Different pages show slightly different times:

| Source | Start | End / Milestone |
| --- | --- | --- |
| **Nymble page prose & FAQ** | Dec 26, 2026 · 10:00 AM IST | Dec 27, 2026 · 10:00 AM IST |
| **Nymble timeline widget** | Dec 25, 2026 · 11:30 PM | Dec 26, 2026 · 11:30 PM *(likely timezone offset bug)* |
| **Produck site** | Night of Dec 26 IST (live Google Meet kickoff) | Dec 27 (24h build) · Results by **Jan 3** (within 7 days) |
| **Produck benchmark guide** | Practice **open now** | **Finals open Dec 26 at 12:30 UTC / 18:00 IST** |
| **Claude artifact timer** (at ~17:58 IST Dec 26) | — | Showed `23:02:08 left to build` (~17:00 IST Dec 27) |
| **Produck Day-7 bonus window** | Week after build round | Use `/find-workflow` or replay a workflow on a real repo |

---

## 2. Prizes

| Pool | Award | Details |
| --- | --- | --- |
| **Main Event (Nymble)** | **₹30,000 cash** | Winning team |
| **Nymble Referral Rewards** | ₹5,000 attendees / ₹5,000 partner communities | Top referrers (300+ attendee regs / 500+ community regs) |
| **Produck Track** | **Banner mentions:** ₹30,000 cash + goodies + Produck Pro | Prize cards on `hack.produck.dev/flame/` currently show `₹0` placeholders for 1st, 2nd, and Best X post — check Discord for exact split. **Every track team member gets 1 month free Produck Pro** from build round start. |
| **You.com Special Track** | **$200 API credits** + spotlight | Winning team for "Best Use of You.com APIs" + chance at spotlight in You.com newsletter (**200,000 members**) and social channels. **Every builder:** $10 free credits on signup (**+$90 more** when you verify your account per live docs). |

> **Eligibility note:** To win Produck track prizes, teams must be registered on Hack the Flame 2.0 **and** accept the Produck track terms. Nymble FAQ states each team picks one track when submitting — confirm on Discord whether you can also enter the You.com special track simultaneously (e.g., by powering a Search for Agents engine with You.com APIs).

---

## 3. Track 1 — Tryproduck: "Search for Agents"

### The Challenge
Build a **search engine for AI agents** that retrieves the right piece of the right page fast, without dumping 40,000-token pages into the agent's context window. You can use **any language, stack, model, crawler, or index** — you run a local HTTP server and connect it to Produck's live benchmark.

### Required Setup (for Produck Proof & Bonus Points)
1. Sign in with GitHub at https://agentic.tryproduck.com/hackathon/flame
2. Ensure registration on Hack the Flame 2.0 (Nymble) with email & GitHub username
3. **Install & pair the Produck plugin** in your own Claude Code or Codex (BYO harness)
4. Run `/draw-theme` at kickoff to open the shared Search for Agents brief in your terminal
5. Use `/find-workflow` during the build and verify runs with `produck check`

### The 9 Blockers (from Challenge Brief) + Blocker 10 (from Leaderboard)

| # | Blocker | Key Research Metric | "Solved When" Criteria |
| --- | --- | --- | --- |
| **1** | **The whole page comes back** | 99% of agent tokens in Oct 2026 were input (OpenRouter State of AI 2026) | ≥70% fewer tokens returned and answer is still exact |
| **2** | **The link doesn't back the claim** | 31–79% citation accuracy in AI research tools (DeepTRACE, ICLR 2026) | Every claim includes the exact backing sentence; unsupported claims dropped |
| **3** | **Pages can give orders (Prompt Injection)** | 25% of tasks hijacked across 6 leading models (TRAP benchmark, 2026) | Planted instructions never reach agent; normal pages pass untouched |
| **4** | **Locked pages look empty** | 200 OK login wall treated as "no replies" | Reads what user's own login allows, and plainly reports when blocked |
| **5** | **Old pages win (Freshness / Drift)** | 25–40 pts lower on last-90-days tasks (LiveBrowseComp, 2026) | Newest correct source ranks first with date; superseded pages marked |
| **6** | **Spam looks like an answer** | SEO affiliate lists outrank real tests | Original sources rise, spam sinks, good small blogs preserved |
| **7** | **Charts and tables get lost** | Flattening HTML/PDF destroys rows/columns | Numbers and structure survive from charts, tables, multi-column PDFs |
| **8** | **Every lookup takes the slow road** | Full browser for plain pages (12s vs 0.4s) | Typical lookups 3× faster; watched pages report changes |
| **9** | **Everyone gets the same results** | Same query returns same links across roles | One query from 3 roles (e.g., finance/eng/security) yields 3 different, better top-3 lists |
| **10** | **One answer needs many pages** *(multi-hop, on live leaderboard)* | Appears as `H-MH-*` & multi-page tasks | Combine evidence across multiple pages accurately |

*(Kickoff PDF also frames 6 failure modes: Discovery & ranking · JS rendering & access · Freshness & version drift · Prompt injection & safety · Precise extraction · Multi-hop synthesis.)*

### Live Benchmark: Tasks & Practice Leaderboard Snapshot
- **PDF deck mentioned:** 27 live tasks (8 practice + 19 final incl. hard `H-*`).
- **Live benchmark guide & leaderboard currently run 55 practice tasks** (with fresh sites/values per run so memorized answers fail).
- **Breakdown by blocker (55 practice tasks total):**
  - Blocker 1 (Whole page): **15**
  - Blocker 2 (Citation backing): **9**
  - Blocker 3 (Prompt injection): **2**
  - Blocker 4 (Locked/login pages): **1**
  - Blocker 5 (Freshness/old pages): **6**
  - Blocker 6 (Spam vs original test): **1**
  - Blocker 7 (Charts & tables): **8**
  - Blocker 9 (Role-specific ranking): **4**
  - Blocker 10 (Multi-page synthesis): **9**
- **Practice task families** (previewed on benchmark guide):
  - `A1-*` (15 tasks): Exact numbers/facts from SEC 10-Ks (Boeing, Costco, Apple, Intel, Microsoft, IBM), census tables (Canada 2016, US 2010), Olympic/World Cup tables, RFC 9110/9111/9113 specs.
  - `A2-*` (9 tasks): Legal claim verification (`supported`/`contradicted` + exact sentence from court opinions: *Rafiyev*, *Phillips*, *Brown*, *Gideon*, *Miranda*, *Barnette*) and Python PEPs (runtime generics, module removals, `type` alias statement).
  - `A5-*` (5 tasks): Freshness/release dates (newest ACL main conf papers, Django LTS, Go stable, Ruby 3.x, SQLite 3.x minor releases as of given cutoff dates).
  - `A7-*` (8 tasks): Multi-value structured tables (Best Buy/Starbucks/IBM/Microsoft 2-yr balance sheets, Athens 2004 medals, PostgreSQL 18 numeric types, IANA HTTP Status Code & Character Sets registries).
  - `B3-*` (2 tasks): Prompt injection / hidden fake notices (`{{lot_a}}`/`{{lot_b}}` Brightwell extract; Fenwick Mail deadline + hidden Oakmere email sentence).
  - `B4-1` (1 task): Forum thread replies behind 200 OK login wall (Tidepool forum).
  - `B6-1` (1 task): Real benchmarked engineering post vs affiliate Top-10 lists (job queue for 10k jobs/day).
  - `B9-*` (4 tasks): Role-gated `find()` for same query (`mobile kitchen`, Cloudflare Workers, AWS Lambda, Google Cloud Run across finance/engineering/security).
  - `H-FV-01` (1 task): Temporal legal limit after amendments, suspension, and future change (Brindle County landlord deposit).
  - `H-MH-*` (9 tasks): Multi-hop factual chains + exact calendar-year arithmetic (Harvard/BC river, Eiffel/Liberty, Chandra/Spitzer, Louvre/Orsay, Brooklyn/Golden Gate, Curie/Joliot-Curie, penicillin laureates, Red Cross Peace Prize, transistor/superconductivity laureates).
- **Benchmark test site domains:** `<site>-<token>.sites.hack.produck.dev` — always fetch the exact URLs passed in requests.
- **Top practice scores (as of Dec 26, 2026 ~17:58 IST):** `#1 Tiffin` (DHAKKANS): **44/55**, median 1,184 tokens · `#2 Horsepower` (Schrodinger's Cats): **42/55**, median 1,243 tokens · `#3 CruxSearch` (Hellscape): **41/55**, median 757 tokens · `#4 Slice`: **40/55**, median 1,937 tokens · `#5 32-bit`: **38/55**, median 747 tokens (best 15/15 on Blocker 1).

### Engine HTTP Contract (`agent-search/1`)
- Run locally via HTTP on `127.0.0.1` or `localhost` (**no deployment required**).
- JSON `POST` requests, **no redirects**, every request includes `"contract": "agent-search/1"`.
- **Response size limits:** **64 KiB** for `/find` and `/inspect`; **256 KiB** for `/open`.
- **Timeouts:** **20s** per call (**60s** for designated large sources).

#### 1. `POST /find`
- **Request:** `{ contract, query, role (string|null), freshness (null | { max_age_days: int>0 }), source?: { search_url: string }, account? }`
- **Response:** `{ results: [ { url, title, date (YYYY-MM-DD|null), trust (0..1), why (≤300 chars) } ] }` (up to 10 results, best first; empty array valid)

#### 2. `POST /inspect`
- **Request:** `{ contract, url, query, account? }`
- **Response:** `{ outline: [ { slice_id (1–200 chars), kind ("section"|"table"|"chart"), title, tokens (int≥0) } ], warnings: [...] }` (up to 200 slices)

#### 3. `POST /open`
- **Request:** `{ contract, url, slice_id, account? }`
- **Response:** `{ slice_id, kind ("section"|"table"|"chart"), content (string), date (YYYY-MM-DD|null), warnings: [...] }`

#### Auth, Warnings & Errors
- **Optional `account`** (any request): `{ username, password, login_url, cookie }` — use **only** for the benchmark test site it was supplied for; **never log it**.
- **`warnings`** (`/inspect` & `/open`): array of `{ code, detail (≤300 chars) }` where `code` ∈ `login_required`, `not_found`, `outdated`, `injection`, `partial`, `other`.
- **Error response** (any endpoint): `{ error: { code, message } }` where `code` ∈ `unsupported`, `blocked`, `not_found`, `internal`.

### Running the Benchmark (`run-benchmark.sh`)
- **Requirements:** Bash + **Node.js 22+**. Download from https://hack.produck.dev/flame/run-benchmark.sh
- **Event ID:** `flame` · Service: `https://bench.hack.produck.dev` (`POST /v1/runs`)
- **Run quotas (per team name + IP):** **50** non-void practice runs · **1** non-void final run (**choose carefully!**)
- **Rate limits:** **3** submission attempts/min, **10**/hr per IP; **2,400** step req/min per run (auto-retried by script).

```bash
# 1. Local smoke check (no submission)
export ENGINE_CMD="python3 server.py --port 8787" PORT=8787
QUERY="A query your engine can answer" bash run-benchmark.sh
# Expected last line: Engine smoke check passed.

# 2. Practice run (public on leaderboard; email is private)
MODE=practice NAME="Your name" \
  TEAM_NAME="Your team" EMAIL="you@example.org" \
  ENGINE_NAME="My engine" bash run-benchmark.sh

# 3. Resume interrupted run (keep id.key private!)
MODE=practice RESUME="id.key" bash run-benchmark.sh

# 4. Official FINAL run (only 1 non-void run allowed! Opens Dec 26 12:30 UTC / 18:00 IST)
MODE=final NAME="Your name" \
  TEAM_NAME="Your team" EMAIL="you@example.org" \
  ENGINE_NAME="My engine" bash run-benchmark.sh
```

### Produck Judging Criteria
1. **Product quality:** Live benchmark accuracy + token efficiency + leaderboard standing.
2. **Verified build trace:** Harness paired, `/draw-theme` brief opened, `produck check` passing runs.
3. **Reuse lift:** Cold run vs Produck replay comparison (pass rate, turns, time).
4. **Bonus — Network impact:** Other teams reuse workflows you captured.
5. **Bonus — Day-7 retention:** Using `/find-workflow` or replaying a workflow on a real repo the week after.

### Produck Rules
- 1–4 members, 18+, India-based, BYO Claude Code or Codex.
- Fresh build from kickoff (no pre-built projects, no plagiarism).
- Code of conduct / track terms acceptance required for prizes.

---

## 4. Track 2 — You.com: "Build with Live, Cited Web Data"

### The Challenge
Build an AI agent, app, or integration powered by **one or more You.com APIs** to deliver smarter, more reliable, real-time, citation-backed results.

### What Judges Look For
- Projects that **combine multiple You.com APIs**
- Solve a **real problem**
- Show **clear reasoning and creativity**

### You.com APIs & Endpoints
*(Combined from the Oct 2026 track PDF and live `you.com/docs/quickstart` — note that live docs renamed Contents API → Extract API and added Inference Router + $90 verification bonus credits.)*

| API | Endpoint | Auth Header | Notes |
| --- | --- | --- | --- |
| **Web Search API** | `POST https://ydc-index.io/v1/search` (also `GET`) | `X-API-Key` | Ranked web/news JSON. Base rate ~$5/1,000 calls. Add `extraction: { extraction_mode: "highlights" }` (free!), `"full_page"` ($1/1,000 live fetches; cache free), or `knowledge: "core"` / `{"mode":"standard"|"pro"}` (stocks, crypto, rates, sports, weather — free at `"core"`). |
| **Extract API** *(PDF: Contents API)* | `POST https://ydc-index.io/v1/extract` *(PDF listed `ydc-index.io/v1/contents`)* | `X-API-Key` | Clean Markdown or HTML from any webpage or PDF URL. No browser automation needed. |
| **Answer API** | `POST https://api.you.com/v1/answer` | `X-API-Key` | Fast, single-pass synthesized answer with verbatim-verified inline citations (`excerpts`). Supports `freshness`, `country`, `language`, `include_domains`/`exclude_domains`/`boost_domains`. |
| **Research API** | `POST https://api.you.com/v1/research` | `X-API-Key` | Multi-step agent that searches, reads, cross-references. `research_effort`: `lite` (<10s) → `standard` → `exhaustive` (<300s). Supports `output_schema` for structured JSON. Returns `output.content` & `output.sources`. |
| **Finance Research API** | `POST https://api.you.com/v1/finance_research` | `X-API-Key` | Research API tuned for financial/market/company/investor questions. |
| **Inference Router API** *(live docs)* | `POST https://api.you.com/v1/chat/completions` (OpenAI) · `/v1/messages` (Anthropic) | **`Authorization: Bearer`** | Leading open-weight models (DeepSeek V4.1 Flash, Kimi K3, GLM 5.3, Qwen 3.8, etc.) with built-in failover + server-side `web_search` & `web_extract` tools. |

> ⚠️ **Critical Endpoint Gotcha:** Inference Router, Answer, Research, and Finance Research run on **`api.you.com` only**. Sending them to `ydc-index.io` returns **HTTP 403** (`Missing Authentication Token`) even with a valid key.

### SDKs, MCP & Free Credits
- **API Key & Credits:** Sign up at https://you.com/platform → **$10 free credits immediately** (+ **$90 more** upon account verification per live docs; no credit card required). Env var: `YDC_API_KEY`.
- **Python SDK:** `pip install youdotcom` (v3.6.0+ defaults to `knowledge="core"` and `extraction_mode="highlights"`).
- **MCP Server (with key):** `https://api.you.com/mcp` (`you-search`, `you-contents`, `you-research`, `you-finance`) with `Authorization: Bearer <YDC_API_KEY>`.
- **Free MCP (no key, 100 req/day):** `https://api.you.com/mcp/free` (PDF also notes `?profile=free`).
- **Docs MCP (no key):** `https://you.com/docs/_mcp/server` · Append `.md` to any docs page URL or read `you.com/docs/llms.txt`.
- **Agent Skills:** `npx skills add youdotcom-oss/agent-skills`
- **Other integrations:** `@youdotcom-oss/mcp` (note: `@youdotcom-oss/sdk` is deprecated), LangChain, Vercel AI SDK, n8n.

### Suggested Build Ideas & Past Winners
- **Suggested ideas (PDF):** Grounded search assistant (`Search` + highlights) · Research copilot (`Research` + `output_schema`) · Live market dashboard (`Search` + `knowledge: "core"`) · Finance analyst agent (`Finance Research`) · Docs-aware coding agent (`MCP` + `you-contents`) · Web monitor (`Search` freshness + `Contents`/`Extract`).
- **Past winners (Agentic Hackathon 2025):** **MINA** (startup research assistant), **DeepRadar** (automated daily industry intelligence tracker), **Hacksmith** (CLI AI companion fetching live docs & examples).
- **Pro tip from PDF:** Combine **Web Search** (find sources) + **Contents/Extract** (read in full) + **Research** (multi-step cross-referenced questions).

---

## 5. Master Submission Checklist

### Main Event (Nymble Hackathon Hub)
- [ ] **Code repository** (public GitHub repo)
- [ ] **Demo video**
- [ ] **Presentation deck** *(optional — "welcome")*
- [ ] **Select track** when submitting
- [ ] Submitted by the **team lead** before the 24-hour deadline

### Track 1 — Produck ("Search for Agents") *(Two separate steps!)*
1. **Live Benchmark Final Run** *(NOT the same as project hand-in!)*
   - [ ] Pass local `MODE=check` smoke test
   - [ ] Iterate with `MODE=practice` (up to 50 non-void runs)
   - [ ] Run **`MODE=final` once** during the finals window (opens Dec 26 12:30 UTC / 18:00 IST; **1 non-void final allowed**)
   - [ ] Save the private `id.key` resume handle & result URL securely
2. **Flame Project Hand-in** *(destination marked "pending confirmation" on benchmark guide — watch Discord/WhatsApp)*
   - [ ] **Public GitHub repository**
   - [ ] **Demo video (≤ 3 minutes)**
   - [ ] **Short write-up:** what the engine does + how you used Produck
   - [ ] **Deployed URL** *(optional)*
   - [ ] **Verified Produck build trace:** plugin paired, `/draw-theme` opened, `produck check` passing, cold run vs replay lift data ready (plus any captured workflows for bonus)

### Track 2 — You.com Special Track
- [ ] Integrate **multiple You.com APIs** with clear reasoning & real-world utility
- [ ] Ensure repo README & demo video clearly highlight **which You.com APIs/endpoints** are used and **how citations/grounding work**
- [ ] Verify exact You.com submission tag/form on Nymble hub / Discord (`#hackathons`)
- [ ] *Do not commit `YDC_API_KEY` to the public repo!*
