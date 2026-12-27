# Chappal Flame — project write-up

**Team:** Chappal — Piyush Kumar, Rishabh Jitendra Tripathi, Jay Gopal Tripathy  
**Track:** Hack the Flame 2.0 · Track 1 (TryProduck) — Search for Agents  
**Engine:** [`chappal-flame/`](./README.md) · **Latest hosted practice:** **54 / 55**, median **136 reply tokens** (ranked #1 on the public board)

## The idea

AI agents waste context and make avoidable mistakes because ordinary search hands back whole pages. Chappal Flame is a small local search engine built for the `agent-search/1` contract: `/find` ranks the best primary sources for a question, `/inspect` outlines the one passage that matters, and `/open` returns only that slice, word for word.

## What it does

- **89 public primary sources, offline first.** Filings, court opinions, RFCs, PEPs, registries, official release notes, Nobel facts and documentation are parsed into addressable slices so answers are fast and deterministic. Unknown or seeded queries can use live search (site search or optional Tavily fallback).
- **Question-shaped evidence.** Query-aware extractors pick the exact table row, deciding legal sentence, role-specific product evidence, release count/date, multi-hop persona chain, recall notice or first-hand test result instead of a generic page dump.
- **Reads the live benchmark the way an agent does.** Cookie/session login with the supplied test account, same-origin link following for amendments and next pages, planted review/instruction filtering that keeps every genuine review, and canonical source URLs.
- **Token discipline.** Corpus answers return one focused outline entry and concise find results; live pages keep backup outline entries. Median reply size is 136 tokens per solved task.

Hosted practice run 19 solved **54 of 55 tasks** across all ten blockers — 15/15 financial, 9/9 legal, 2/2 injection, 1/1 locked page, 6/6 release ordering, 1/1 spam, 8/8 tables, 3/4 role evidence, 9/9 multi-hop. Only B9-5 (AWS Lambda role evidence) was not solved; no public engine has solved it. Practice runs use the public 55-task set; the final use a separate 51-task held-out set.

## How we used Produck

We used the Produck Flame benchmark guide and `run-benchmark.sh` as our product spec: the `agent-search/1` schemas, warning codes, byte caps and the 55-task blocker list drove the API design. We ran local `MODE=check` smoke tests, then 19 hosted `MODE=practice` runs with the same identity. Each run's private per-task grades and call trace showed what agents actually do — short subqueries, role-conditioned finds, inspect-then-open — and we fixed general rules rather than hardcoding answers. The public leaderboard helped us calibrate source authority, canonical URLs and reply size against the best engines. Plugin installation was blocked by GitHub login on our setup, so we worked directly from the guide and benchmark as organizers allowed.
