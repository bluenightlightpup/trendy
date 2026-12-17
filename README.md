# Trendy

**Decode slang, texting abbreviations and meme trends, from your terminal or straight from your AI agent.**

Trendy is a small, dependency-free Python CLI and a read-only **MCP server**. It works from one curated lexicon covering Gen Alpha, Gen Z and internet slang plus about 370 texting abbreviations, and a trend catalog with heat scores, lifecycle stages and age bands. It doesn't judge anyone for asking. A phone-friendly **PWA** and a native **iOS app** read the same data.

<!-- mcp-name: io.github.bluenightlightpup/trendy -->

**Website:** [bluenightlightpup.github.io/trendy](https://bluenightlightpup.github.io/trendy/) · web app at [/app/](https://bluenightlightpup.github.io/trendy/app/) (source in [`site/`](site/), published by [`pages.yml`](.github/workflows/pages.yml))

```console
$ trendy decode rizz
rizz  [slang]
short:   Charisma / flirting game — “W rizz” good, “L rizz” bad.
explain: Can be serious compliment or joke. Oxford’s 2023 Word of the Year spotlight cemented it.
origin:  Popularized by Kai Cenat and stream culture; exploded on TikTok; Oxford Word of the Year 2023.
age:     Gen Z — mostly teens and early twenties
```

## Install

You need Python **3.10+** (3.9 also works but is not supported). There are no runtime dependencies.

```bash
# From a clone (recommended while the repo is private)
git clone https://github.com/bluenightlightpup/trendy.git
cd trendy
python3 -m pip install .          # or: pipx install .   /   pip install -e .  (development)

# Without installing (uv)
uvx --from /path/to/trendy trendy decode rizz
uvx --from git+https://github.com/bluenightlightpup/trendy trendy decode rizz   # needs repo access
```

Installing gives you three commands: `trendy`, `trendy-mcp` (the MCP server) and `trendy-cli` (an alias of `trendy`). The lexicon and trend data ship inside the package, so they work from any directory. The package is **not on PyPI yet**; the distribution name will be `trendy-cli`.

Not installing at all? Every command also runs from a checkout: `python3 cli/trendy.py …` or `python3 -m cli …`. On Windows, use `py` or `python` instead of `python3`.

## CLI quickstart

```bash
trendy decode 67                      # slang card: meaning, origin, who says it
trendy decode lgtm --json             # machine-readable; exit code 1 if no match
trendy trends --min-heat 0.7 --limit 10
trendy trends --world TikTok --json
trendy word                           # today's word of the day (alias: trendy wotd)
trendy word --date 2026-12-25 --json  # any date, machine-readable
trendy radar status                   # last Trend Radar run (adapters, errors, catalog size)
trendy --version
```

Exit codes: `0` found, `1` no lexicon match (`decode`), `2` usage or runtime error.

## MCP quickstart (Cursor, Claude Desktop, any MCP client)

The server is local stdio only and exposes five **read-only** tools: `decode_term`, `search_slang`, `get_trends`, `radar_status`, `word_of_the_day`. It has no write tools and no network access, and it never puts API keys in results. It negotiates MCP protocol versions `2024-11-05` through `2025-11-25`.

**Installed** (`pip install .` / `pipx install .`):

```json
{
  "mcpServers": {
    "trendy": { "command": "trendy", "args": ["mcp"] }
  }
}
```

**From a checkout** (no install). Use an absolute path, so it works no matter which directory the client starts in:

```json
{
  "mcpServers": {
    "trendy": {
      "command": "python3",
      "args": ["/ABSOLUTE/PATH/TO/trendy/cli/trendy.py", "mcp"]
    }
  }
}
```

- macOS/Linux: `python3`. Windows: use `"command": "py"` (or the full path to `python.exe`) and a path like `"C:\\path\\to\\trendy\\cli\\trendy.py"`.
- Output is always UTF-8, including on Windows code pages such as cp1252. If you pipe CLI output in an old PowerShell console, run `[Console]::OutputEncoding = [Text.Encoding]::UTF8` first so emoji and curly quotes render.
- With uv: `{"command": "uvx", "args": ["--from", "/ABSOLUTE/PATH/TO/trendy", "trendy", "mcp"]}`.

There's also a [`server.json`](server.json) for the MCP registry (`io.github.bluenightlightpup/trendy`), prepared but not published. More detail: [`docs/cli-mcp-integration.md`](docs/cli-mcp-integration.md).

## Phone app (PWA)

A static Progressive Web App in [`web/`](web/) has four tabs: Home (word of the day plus what's hot now), Decode (chat-style lookups), Explore (browse by world) and You (filters, saved trends).

```bash
python3 -m http.server 4173 --directory web    # or: npx --yes serve web -l 4173
```

Open it on your phone (same Wi‑Fi) and use Add to Home Screen. Decode checks the on-device lexicon first. For single words it can also look up Wiktionary or a free dictionary API. Details: [`web/README.md`](web/README.md).

<p>
  <img src="docs/images/trendy-home.png" alt="Trendy Home: trend feed sorted by what's hot now" width="300" />
  <img src="docs/images/trendy-decode.png" alt="Trendy Decode: lexicon answer for rizz with origin and age band" width="300" />
</p>

### Optional: Live Decode proxy

When the lexicon has no answer, the PWA can ask a proxy you run yourself. It uses a model API key that stays on that computer.

```bash
export OPENAI_API_KEY=sk-...          # or ANTHROPIC_API_KEY
trendy serve                          # http://127.0.0.1:8787 (this computer only)

# Reach it from your phone on the LAN: a token is required
export TRENDY_PROXY_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')"
trendy serve --host 0.0.0.0           # then enter URL + token in the PWA's You tab
```

The proxy binds `127.0.0.1` by default. It refuses to listen on a non-loopback address without `TRENDY_PROXY_TOKEN`, checks `Authorization: Bearer <token>`, and only allows CORS from localhost and private-LAN origins (add more with `--allow-origin`). It's meant for personal or trusted-LAN use only. See [`docs/live-decode.md`](docs/live-decode.md) and [`docs/community-lexicon.md`](docs/community-lexicon.md) (suggest → consensus).

### Trendy Daily (quiz + streaks)

A Wordle-style daily hook in the PWA: five quick questions, the same for everyone each day, starting with the word of the day. Answers lock as you go. You get instant feedback, a streak, stats and a one-tap emoji result to share (`Trendy Daily #351 · 4/5 🟩🟩🟥🟩🟩 🔥 3-day streak`). It's offline and stored on the device only. Open it from the card on Home, or with `app/?daily`. Spec: [`docs/daily-quiz.md`](docs/daily-quiz.md).

### Word of the day

Every day Trendy picks one curated slang word and shows what it means, where it comes from, who says it and an example. It's on top of Home in the PWA and the iOS app, on the website, from `trendy word` and from the MCP tool `word_of_the_day`. Every surface picks the same word for a given local date, offline, with no server: a seeded shuffle of the eligible lexicon that shows each word once per cycle. Spec, eligibility rules and overrides: [`docs/word-of-the-day.md`](docs/word-of-the-day.md).

## iOS app (native SwiftUI)

[`App/`](App/) holds a native iPhone app (iOS 17+, SwiftUI, no dependencies) that matches the PWA: Home (word of the day, the same heat × lifecycle × recency ranking, digest card, origin stories, Save), Explore (world chips, search), Decode (an offline port of the `web/decode-ai.js` ladder, with an optional single-word dictionary lookup) and You (worlds, digest, New here, saved list). It bundles the `web/data/` JSON at build time, works offline, has no accounts or API keys, and collects no data.

Building it requires a Mac with Xcode 26+:

```bash
brew install xcodegen
xcodegen generate            # project.yml is the source of truth; Trendy.xcodeproj is gitignored
open Trendy.xcodeproj        # set DEVELOPMENT_TEAM in project.yml first; ⌘U runs TrendyTests
```

The Foundation-only engine in `App/Core` also builds and tests on Linux: `scripts/swift-linux-check.sh` parses every Swift file, runs the Core tests and diffs Decode output against the PWA. Release docs: [`docs/xcode-setup.md`](docs/xcode-setup.md) · [`docs/testflight.md`](docs/testflight.md) · [`docs/app-store/release-checklist.md`](docs/app-store/release-checklist.md) · [`docs/app-store/app-store-listing.md`](docs/app-store/app-store-listing.md) · [privacy policy](docs/app-store/privacy-policy.md).

## Self-updating Trend Radar

Trendy updates itself. Every day a GitHub Actions job (`radar-ingest`) measures how much attention each slang term is getting, nudges trend heat and lifecycle, queues brand-new words for review, runs the full test suite, and pushes the refresh, which redeploys the site and PWA. No API keys needed.

- **Momentum:** Wiktionary page views (Wikimedia API) compare this week to the weeks before, plus a Google Trends daily cross-check. Scores move in small, capped steps; curated copy is never rewritten.
- **New slang:** Wiktionary's new slang entries and Know Your Meme's new memes are filtered for safety and listed in [`radar/out/CANDIDATES.md`](radar/out/CANDIDATES.md) for a human to define. `slang.json` and the Word of the Day are never touched automatically.
- **Ship safely:** if trends changed, the PWA cache version is bumped so phones fetch fresh data; any test failure means nothing is pushed.
- **Status:** `trendy radar status`, the MCP `radar_status` tool, or each run's summary on GitHub Actions.

```bash
pip install -r radar/requirements.txt
python3 radar/run_ingest.py
```

How it works: [`docs/auto-radar.md`](docs/auto-radar.md) · [`radar/README.md`](radar/README.md) · [`docs/radar.md`](docs/radar.md).

## Development

```bash
python3 -m unittest discover -s cli -t .          # CLI, MCP, proxy
python3 -m unittest discover -s radar -t . -p "test_*.py"
cd web && node --test tests/*.mjs                 # PWA Decode logic
```

CI (`.github/workflows/validate.yml`) runs all three. It also installs the package and smoke-tests `trendy` and `trendy mcp` from outside the checkout.

Repo layout:

```
cli/        CLI, stdio MCP server, Live Decode proxy (installs as trendy_cli)
web/        PWA + the shared data in web/data/
site/       project website (GitHub Pages; the PWA is published at /app/)
radar/      Trend Radar ingest
App/        native iOS app (SwiftUI; see docs/xcode-setup.md)
Config/     iOS Info.plist
Tests/      iOS unit tests (TrendyTests)
scripts/    icon + lexicon generators, Linux Swift check
docs/       PRD, architecture, ADRs, backlog
```

Planning docs: [`docs/prd.md`](docs/prd.md) · [`docs/architecture.md`](docs/architecture.md) · [`docs/phased-implementation.md`](docs/phased-implementation.md) · [`docs/backlog.md`](docs/backlog.md) · [`docs/adr/0001-cli-mcp.md`](docs/adr/0001-cli-mcp.md) · [`docs/age-demographics.md`](docs/age-demographics.md).

Contributing: [`CONTRIBUTING.md`](CONTRIBUTING.md) · Security: [`SECURITY.md`](SECURITY.md).

## License and credits

Trendy is released under the **MIT** license. Copyright (c) 2026 bluenightlightpup. See [`LICENSE`](LICENSE).

The abbreviation list (`web/data/abbreve.json`) is derived from **[Abbreve](https://github.com/Njong392/Abbreve)** by Njong Emy and contributors. It is licensed under **Apache-2.0**: see [`web/data/ABBREVE-LICENSE`](web/data/ABBREVE-LICENSE) and [`NOTICE`](NOTICE) for the changes Trendy made.
