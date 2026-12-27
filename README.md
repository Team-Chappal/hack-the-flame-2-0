# Hack the Flame 2.0 — Track 1: Search for Agents

Starter repository for **Team Chappal** building a search engine for AI agents under the **Tryproduck (Quackathon × Hack the Flame 2.0)** `agent-search/1` HTTP contract.

**Team Chappal:** Piyush Kumar · Rishabh Jitendra Tripathi · Jay Gopal Tripathy

See [`HACKATHON_GUIDE.md`](./HACKATHON_GUIDE.md) for full rules, track requirements, blocker list, practice tasks, and submission checklist.

## Chappal Flame engine (hosted benchmark engine)

The team's active `agent-search/1` engine is **[`chappal-flame/`](./chappal-flame/README.md)** — a Node.js 22+ ESM implementation combining an offline corpus of 89 public primary sources with live site search, session login, role-aware evidence and query-specific focus extractors.

- **Latest hosted practice:** **54 / 55 solved**, median **136 reply tokens** (27 Dec 2026; **ranked #1** on the public board with the lowest median tokens among all 54/55 engines; only B9-5 unsolved - see [`chappal-flame/README.md`](./chappal-flame/README.md) for the run history).
- **Run it:** `cd chappal-flame && npm ci && npm start` (or `MODE=check ENGINE_CMD="node server.mjs" PORT=8787 bash run-benchmark.sh`).
- **Full docs:** [`chappal-flame/README.md`](./chappal-flame/README.md).
- **Demo video (2m14s):** [`chappal-flame/demo/chappal-flame-demo.mp4`](./chappal-flame/demo/chappal-flame-demo.mp4) · [direct MP4 link](https://github.com/Team-Chappal/hack-the-flame-2-0/releases/download/demo-v1/chappal-flame-demo.mp4).
- **Short project write-up:** [`chappal-flame/WRITEUP.md`](./chappal-flame/WRITEUP.md).

The original Python starter (`server.py`) and the `sieve/` package remain in the repository for reference and experiments.

## Engine Contract (`agent-search/1`)

- `POST /find` — Discover and rank candidate sources (`results[]`, ≤10, 64 KiB cap)
- `POST /inspect` — Return addressable section/table/chart outline + warnings (`outline[]`, `warnings[]`, 64 KiB cap)
- `POST /open` — Return exact requested slice content + date + warnings (256 KiB cap)
- `GET /health` — Local liveness check

Baseline [`server.py`](./server.py) is a zero-dependency Python 3.11+ starter that:
- Slices HTML headings & tables into addressable slices with token estimates
- Strips hidden CSS (`display:none`, `visibility:hidden`, `opacity:0`, `font-size:0`) and emits `injection` warnings
- Flags short sign-in walls with `login_required` warnings
- Never logs `account` credentials

## Quickstart

### 1. Run Contract Tests
```bash
python -m unittest test_contract.py -v
```

### 2. Local Smoke Check (`run-benchmark.sh`)
Requires Bash and **Node.js 22+**.

> **Windows Git Bash note:** `python3` may resolve to the Microsoft Store alias inside Git Bash. Pass `ENGINE_CMD="python server.py --port 8787"`.

```bash
export ENGINE_CMD="python server.py --port 8787"
export PORT=8787
QUERY="https://example.com" bash run-benchmark.sh
# Expected last line: Engine smoke check passed.
```

On **Windows PowerShell**:
```powershell
$env:ENGINE_CMD = 'python server.py --port 8787'
$env:PORT = '8787'
$env:QUERY = 'https://example.com'
$env:MODE = 'check'
& 'C:\Program Files\Git\bin\bash.exe' ./run-benchmark.sh
```

### 3. Practice Run (50 non-void runs per team + IP)
```bash
MODE=practice NAME="Your name" \
  TEAM_NAME="Team Chappal" EMAIL="you@example.org" \
  ENGINE_NAME="flame-search" bash run-benchmark.sh
```

### 4. Final Run (**1 non-void run per team + IP — run carefully!**)
```bash
MODE=final NAME="Your name" \
  TEAM_NAME="Team Chappal" EMAIL="you@example.org" \
  ENGINE_NAME="flame-search" bash run-benchmark.sh
```

Keep the printed `id.key` resume handle and result URL private.

## Produck Plugin Setup (for Verified Build Trace & Bonus Points)

1. Sign in with GitHub at https://agentic.tryproduck.com/hackathon/flame
2. Install the plugin from `tryproduck/produck-plugin`:
   - **Claude Code:** `claude plugin install produck --marketplace tryproduck/produck-plugin`
   - Or inside Claude Code: `/plugin marketplace add tryproduck/produck-plugin` then `/plugin install produck@tryproduck-plugin`
   - *(Marketplace also ships packages for `codex`, `antigravity`, `opencode`, `copilot`, and `grok`.)*
3. Run `/draw-theme` to open the shared brief, use `/find-workflow`, and verify with `produck check`.

## Next Build Priorities (by Benchmark Weight)

Based on the 55 live practice tasks:
1. **Discovery & ranking** (`/find`): Parse `source.search_url`, integrate web search (or You.com APIs if allowed), handle role-aware ranking (`B9-*`, 4 tasks) & freshness cutoffs (`A5-*`, 6 tasks), filter SEO spam (`B6-1`).
2. **Whole-page & table precision** (`A1-*`, 15 tasks; `A7-*`, 8 tasks): Better HTML/PDF table preservation, multi-column PDF support, tight relevant slicing (top teams hit ~436–1,200 median tokens).
3. **Citation verification** (`A2-*`, 9 tasks): Exact sentence backing for legal opinions & PEPs.
4. **Multi-hop & dynamic/auth sites** (`H-MH-*`, 9 tasks; `B4-1`, 1 task; `B3-*`, 2 tasks): Auth/cookie login flow for `account`, headless browser fallback only when needed, stronger prompt-injection scrubbing.

## Submission Checklist

- [ ] `MODE=final` live benchmark run completed (1 shot)
- [ ] Public GitHub repo (`Team-Chappal/hack-the-flame-2-0`) updated with final code & clean README
- [ ] Demo video (≤ 3 minutes)
- [ ] Short write-up (what the engine does + how Produck was used)
- [ ] Deployed URL *(optional)*
- [ ] Main Nymble hub submission by team lead before deadline
