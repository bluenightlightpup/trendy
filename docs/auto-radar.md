# Self-updating Trend Radar

Trendy keeps its trend feed current **by itself**. Every day a GitHub Actions job measures how much attention each slang term is getting, nudges the trend scores, queues brand-new words for review, tests everything, and publishes the result. Nobody has to run anything.

```
 GitHub Actions cron (daily 11:17 UTC)  ──or──  manual "Run workflow"
                     │
                     ▼
   radar/run_ingest.py ───────────────────────────────────────────────┐
   │ 1. Momentum   Wikimedia pageviews API (Wiktionary, per term)     │
   │               + Google Trends daily RSS (US) as a cross-check    │
   │               → nudge heatScore / lifecycle in trends.json       │
   │ 2. Discovery  Wiktionary "English (internet) slang" categories   │
   │               + Know Your Meme new entries (+ Reddit if it       │
   │               answers) → safety filter → review queue            │
   │ 3. Ship       trends changed? bump PWA cache (sw.js + app.js)    │
   └──────────────────────────────────────────────────────────────────┘
                     │
                     ▼
   Guard: slang.json + Word of the Day untouched
   Tests: CLI/MCP (Python) · radar unit tests · JSON · PWA (Node)
                     │  all green?
                     ▼
   commit "chore(radar): daily trend refresh" → push to main
                     │
                     ▼
   pages workflow redeploys the website + PWA  →  phones get fresh trends
```

Workflow: [`.github/workflows/radar-ingest.yml`](../.github/workflows/radar-ingest.yml) · Code: [`radar/`](../radar/) · Config: [`radar/config.yaml`](../radar/config.yaml)

## 1. Momentum: are people looking this word up more or less?

For each trend in `web/data/trends.json` the radar looks up the term on Wiktionary (title alternatives like "Huss / hussing" are tried in order, plus case variants such as `iykyk` / `IYKYK`) and pulls 28 days of daily page views from the public Wikimedia pageviews API.

- **Momentum ratio** = views in the last 7 days ÷ the average week before that.
- **Heat change** = `0.04 × log2(ratio)`, capped at **+0.04 / −0.03 per day**. Flat interest means no change; doubling interest adds about 0.04.
- **Lifecycle** only flips on a clear move with real volume (≥100 views/week): ≥1.5× → `rising`, ≤0.6× → `cooling` (or `fading` when heat is already low).
- **Google Trends cross-check:** if the term shows up in Google's US daily trending searches, it gets a small extra nudge.
- Each updated trend gets a small `radar` block (`term`, `views7d`, `weekOverWeek`) so the number behind the score is visible.

Why momentum and not raw volume? Most slang has only tens to hundreds of Wiktionary views a week, and common words like "ship" or "bag" get views for unrelated meanings. Comparing a word against **its own** recent baseline measures change without punishing small words.

### Guard rails

- Editorial heat stays in charge: small daily steps, a floor of 0.15, and no change at all when there is no signal (fewer than 50 views/week).
- `"pinned": true` on a trend freezes it.
- Before anything is written, `validate_trends` checks that ids, titles, summaries, origin stories, worlds and tags are unchanged, heat stays in 0–1, and lifecycles are valid. If anything is off, trends.json is left alone.

## 2. Discovery: new words go to a human first

New words are **never** auto-published. They appear in [`radar/out/CANDIDATES.md`](../radar/out/CANDIDATES.md) (and `candidates.json`) so a person can write a real definition:

- Sources: words recently added to Wiktionary's *English internet slang* / *English slang* categories, newly confirmed Know Your Meme entries, and Reddit (it currently answers HTTP 403 to unauthenticated runners, which is reported but never breaks the run).
- Filters: NSFW/hate/drug blocklist (Trendy is used by teens, so it errs strict), slang-shaped terms only, anything Trendy already knows is skipped, very short lowercase words and very high-traffic pages (ordinary words re-tagged with a slang sense) are dropped.
- Ranking: how many sources agree, then Wiktionary interest. Each candidate keeps its `firstSeen` date across runs and expires after 45 days.

Why not add them automatically? A made-up definition is worse than no definition, and `web/data/slang.json` also drives the deterministic Word of the Day (104-word pool, same result in JS, Python and Swift). The radar treats slang.json as **read-only**, and the workflow fails if it changes. When a candidate is promoted by hand it gets `"wotd": false` so future Words of the Day don't reshuffle.

## 3. Shipping safely

- **Cache bump:** when trends change, `web/sw.js` (`trendy-vN`) and `web/app.js` (`v=N`) move to the same next number so installed PWAs drop their cache and fetch fresh data.
- **Tests before commit:** the job runs the same suites as `validate.yml` (CLI/MCP tests, radar tests, JSON validation, PWA tests). Any failure means nothing is pushed.
- **Commit only on real change:** if neither trends nor the queue changed, nothing is committed (no daily "timestamp only" commits).
- **Race-safe push:** if `main` moved during the run, the job rebases; if that conflicts, it stops cleanly and the next day's run redoes the work.
- **Deploy:** the `pages` workflow listens for successful `radar-ingest` runs and redeploys the site + PWA.
- **Failure is soft:** every source can fail (429, 403, timeouts) and the run still finishes. Retries back off on 429/5xx, and each run has a request budget. Per-source status goes into `radar/out/last-run.json`, `trendy radar status`, the MCP `radar_status` tool, and the Actions run summary.

## Run it yourself

```bash
pip install -r radar/requirements.txt
python3 radar/run_ingest.py                      # live run, writes files
python3 radar/run_ingest.py --no-bump            # don't touch sw.js / app.js
python3 -m unittest discover -s radar -t . -p "test_*.py"
gh workflow run radar-ingest                     # trigger the cloud job
gh workflow run radar-ingest -f dry_run=true     # run + test, no commit
```

## Sources and etiquette

| Source | What it gives | Auth |
|---|---|---|
| Wikimedia pageviews API (en.wiktionary) | daily views per term → momentum | none |
| Wiktionary API (category members) | newly tagged slang words | none |
| Know Your Meme RSS | newly confirmed memes | none |
| Google Trends daily RSS (US) | trending searches (cross-check) | none |
| Reddit public JSON | discussion titles (usually 403 from CI) | none, fails soft |
| TikTok / Instagram | stubs; need official API access | owner keys |

All requests use an identifiable User-Agent with a link back to this repo, are spaced out, and stay under a per-run budget. No scraping behind logins, no ToS workarounds.
