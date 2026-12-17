# Trend Radar

Self-updating data pipeline for Trendy. It runs **every day on GitHub Actions**, with no API keys, and keeps `web/data/trends.json` current. Full write-up with diagram: [`docs/auto-radar.md`](../docs/auto-radar.md). Niche list: `docs/explore-niches.md`.

## How it works

```
public sources ──► momentum (heat/lifecycle nudges) ──► validate ──► web/data/trends.json ──► PWA cache bump
       └────────► discovery ──► safety filter ──► radar/out/candidates.json + CANDIDATES.md (human review)
                                                  radar/out/last-run.json (status)
```

| Module | Role |
|---|---|
| `adapters/public_sources.py` | Polite fetcher (UA, spacing, 429/5xx backoff, request budget) + Wikimedia pageviews, Wiktionary categories, Know Your Meme RSS, Google Trends RSS |
| `pipeline/momentum.py` | Week-over-week momentum → capped heat change + lifecycle; `validate_trends` safety net |
| `pipeline/safety.py` | NSFW/hate blocklist, slang-shape checks, "already known" set |
| `pipeline/candidates.py` | Review queue: dedupe, rank, stable `firstSeen`, 45-day expiry, Markdown |
| `pipeline/cachebump.py` | Bumps `web/sw.js` `trendy-vN` and `web/app.js` `v=N` in lockstep |
| `run_ingest.py` | Orchestration, `last-run.json`, Actions run summary |
| `adapters/reddit.py` etc. | Legacy pluggable adapters; Reddit/stub text only feeds the review queue |

**slang.json is read-only here.** New words never go live without a human-written definition, and the Word of the Day pool can't shift by itself.

## Ops

- **Local:** `python3 radar/run_ingest.py` from the repo root (needs `httpx` + `PyYAML`). Flags: `--no-bump`, `--summary-md PATH`, `--today YYYY-MM-DD`.
- **CI:** `.github/workflows/radar-ingest.yml` runs daily at 11:17 UTC and on demand (`gh workflow run radar-ingest`, optional `-f dry_run=true`). It runs the pipeline, checks slang.json is untouched, runs every test suite, then commits only if trends or the review queue changed.
- **Tests:** `python3 -m unittest discover -s radar -t . -p "test_*.py"` (network is mocked).
- **Status:** `trendy radar status` or the MCP `radar_status` tool.

Partial source failure is fine (exit 0). Non-zero only if a write fails.

## Sources

| Source | Status | Used for |
|--------|--------|----------|
| Wikimedia pageviews (en.wiktionary) | **LIVE** | Momentum per trend |
| Google Trends daily RSS (US) | **LIVE** | Cross-check bonus |
| Wiktionary category members | **LIVE** | New slang → review queue |
| Know Your Meme RSS | **LIVE** | New memes → review queue |
| `reddit` | **LIVE, usually blocked** | Public JSON answers HTTP 403 to CI runners; fails soft |
| `mock_seed` | **OFF** | Old seed list; kept for offline experiments |
| `wikipedia_current`, `youtube` | **OFF** | Off-topic noise |
| `tiktok`, `instagram` | **STUB** | Need official API access + owner keys |

## Legal / ethics

- No scrapers for TikTok/Instagram, no login walls, no ToS workarounds. When a site blocks us (Reddit), we report it and move on.
- Every request carries an identifiable User-Agent linking to this repo, is spaced out, and counts against a per-run budget.
- The review queue is safety-filtered before it is written, because the repo is public and Trendy's users are teens.

## Config

`config.yaml`: momentum knobs (`auto.momentum`), discovery sources and queue size (`discovery`), legacy adapters (`sources`), output paths.

## Layout

```
radar/
  run_ingest.py
  config.yaml
  requirements.txt
  adapters/     public_sources.py + legacy adapters
  pipeline/     momentum, safety, candidates, cachebump (+ legacy normalize/heat/merge)
  out/          last-run.json, candidates.json, CANDIDATES.md (committed); raw/ gitignored
```

Product overview: [`docs/radar.md`](../docs/radar.md).
