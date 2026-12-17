#!/usr/bin/env python3
"""Trendy Trend Radar (auto mode) - runs itself on GitHub Actions every day.

  1. Momentum:   Wiktionary page views (+ Google daily trends cross-check) nudge the
                 heatScore / lifecycle of every trend in web/data/trends.json.
  2. Discovery:  new words in Wiktionary's English slang categories, newly confirmed
                 Know Your Meme entries (and Reddit when it answers) are filtered for
                 safety and queued in radar/out/candidates.json + CANDIDATES.md for a
                 human to define. slang.json is read-only here, so the Word of the Day
                 pool can never change by itself.
  3. Ship:       if trends changed, bump the PWA cache version (web/sw.js + web/app.js)
                 so phones get fresh data; radar/out/last-run.json records the run.

Exit 0 on partial source failure; non-zero only if a write fails.
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from radar.adapters.base import utc_now_iso  # noqa: E402
from radar.adapters.instagram import InstagramAdapter  # noqa: E402
from radar.adapters.mock_seed import MockSeedAdapter  # noqa: E402
from radar.adapters.public_sources import (  # noqa: E402
    Fetcher,
    SourceError,
    daily_views,
    google_trending_titles,
    kym_new_memes,
    wiktionary_new_terms,
)
from radar.adapters.reddit import RedditAdapter  # noqa: E402
from radar.adapters.tiktok import TikTokAdapter  # noqa: E402
from radar.adapters.wikipedia_current import WikipediaCurrentAdapter  # noqa: E402
from radar.adapters.youtube import YouTubeAdapter  # noqa: E402
from radar.pipeline.cachebump import bump_files  # noqa: E402
from radar.pipeline.candidates import filter_raw, merge_queue, render_markdown  # noqa: E402
from radar.pipeline.momentum import (  # noqa: E402
    apply_momentum,
    article_variants,
    is_pinned,
    lookup_terms,
    validate_trends,
    weekly_stats,
)
from radar.pipeline.normalize import extract_slang_candidates  # noqa: E402
from radar.pipeline.safety import known_terms  # noqa: E402
from radar.pipeline.store import read_json, write_json_atomic  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
log = logging.getLogger("radar")

# Legacy pluggable adapters (stubs + Reddit). Their text signals only feed the review queue.
ADAPTERS = {
    "mock_seed": MockSeedAdapter,
    "reddit": RedditAdapter,
    "wikipedia_current": WikipediaCurrentAdapter,
    "youtube": YouTubeAdapter,
    "tiktok": TikTokAdapter,
    "instagram": InstagramAdapter,
}


def load_config(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def _report(source: str, mode: str, *, ok: bool = True, skipped: bool = False, count: int = 0,
            error: str | None = None, notes: str | None = None) -> dict[str, Any]:
    return {"source": source, "mode": mode, "ok": ok, "skipped": skipped, "signal_count": count,
            "error": error, "notes": notes}


def collect_momentum(fetcher: Fetcher, trends: list[dict[str, Any]], trending: list[str], today: date,
                     max_terms: int) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    signals: dict[str, dict[str, Any]] = {}
    errors: list[str] = []
    for trend in trends:
        if is_pinned(trend):
            continue
        tid = str(trend.get("id") or "")
        found: dict[str, Any] | None = None
        try:
            for term in lookup_terms(trend, limit=max_terms):
                for article in article_variants(term):
                    views = daily_views(fetcher, article, today)
                    if views is not None:
                        found = {"term": article, **weekly_stats(views)}
                        break
                if found:
                    break
        except SourceError as exc:
            errors.append(f"{tid}: {exc}")
            if len(errors) >= 15:
                break  # the API is clearly unhappy; keep what we have
            continue
        terms = [t.lower() for t in lookup_terms(trend, limit=max_terms) if len(t) >= 4]
        hit = any(re.search(rf"\b{re.escape(t)}\b", title) for t in terms for title in trending)
        if found or hit:
            sig = found or {"term": terms[0] if terms else None, "views7d": 0, "ratio": 1.0}
            sig["trending"] = hit
            signals[tid] = sig
    report = _report(
        "wiktionary_pageviews", "live", ok=not errors or bool(signals), count=len(signals),
        error="; ".join(errors[:5]) or None,
        notes=f"{fetcher.requests} requests so far; {len(errors)} errors",
    )
    return signals, report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Trendy Trend Radar (auto mode)")
    parser.add_argument("--config", default=str(ROOT / "radar" / "config.yaml"))
    parser.add_argument("--repo-root", default=str(ROOT))
    parser.add_argument("--summary-md", default=None, help="Append a Markdown run summary here (e.g. $GITHUB_STEP_SUMMARY)")
    parser.add_argument("--no-bump", action="store_true", help="Don't bump the PWA cache version")
    parser.add_argument("--today", default=None, help="Override today's date (YYYY-MM-DD), for testing")
    args = parser.parse_args(argv)

    repo = Path(args.repo_root).resolve()
    cfg_path = Path(args.config)
    if not cfg_path.is_absolute():
        cfg_path = (repo / cfg_path).resolve()
    cfg = load_config(cfg_path)
    paths = cfg.get("paths") or {}
    trends_path = repo / paths.get("trends", "web/data/trends.json")
    slang_path = repo / paths.get("slang", "web/data/slang.json")
    last_run_path = repo / paths.get("last_run", "radar/out/last-run.json")
    cand_path = repo / paths.get("candidates", "radar/out/candidates.json")
    cand_md_path = repo / paths.get("candidates_md", "radar/out/CANDIDATES.md")
    auto = cfg.get("auto") or {}
    today = date.fromisoformat(args.today) if args.today else datetime.now(timezone.utc).date()

    trends = read_json(trends_path, default=[])
    if not isinstance(trends, list):
        log.error("%s is not a list; refusing to touch it", trends_path)
        return 1
    slang = read_json(slang_path, default={"entries": []})  # read-only
    reports: list[dict[str, Any]] = []
    raw_candidates: list[dict[str, Any]] = []

    fetcher = Fetcher(
        str(cfg.get("user_agent") or "TrendyRadar/0.2 (+https://github.com/bluenightlightpup/trendy)"),
        min_interval=float(auto.get("min_interval_seconds", 0.12)),
        max_requests=int(auto.get("max_requests", 800)),
    )
    try:
        # Google daily trends: cross-check only.
        trending: list[str] = []
        try:
            trending = google_trending_titles(fetcher)
            reports.append(_report("google_trends", "live", count=len(trending)))
        except (SourceError, ValueError, Exception) as exc:  # noqa: BLE001
            reports.append(_report("google_trends", "live", ok=False, error=str(exc)))

        # 1. Momentum for every trend
        signals, rep = collect_momentum(fetcher, trends, trending, today, int(auto.get("max_terms_per_trend", 3)))
        reports.append(rep)
        new_trends, tstats = apply_momentum(trends, signals, auto.get("momentum") or {})
        problems = validate_trends(trends, new_trends)
        if problems:
            log.error("trend validation failed, keeping trends.json as-is: %s", problems[:5])
            new_trends = trends
        trends_changed = new_trends != trends

        # 2. Discovery -> review queue
        disc = cfg.get("discovery") or {}
        if disc.get("wiktionary", True):
            try:
                found = wiktionary_new_terms(fetcher, list(disc.get("wiktionary_categories") or ["English internet slang", "English slang"]))
                raw_candidates += found
                reports.append(_report("wiktionary_new", "live", count=len(found)))
            except (SourceError, Exception) as exc:  # noqa: BLE001
                reports.append(_report("wiktionary_new", "live", ok=False, error=str(exc)))
        if disc.get("knowyourmeme", True):
            try:
                found = kym_new_memes(fetcher)
                raw_candidates += found
                reports.append(_report("knowyourmeme", "live", count=len(found)))
            except (SourceError, Exception) as exc:  # noqa: BLE001
                reports.append(_report("knowyourmeme", "live", ok=False, error=str(exc)))

        for name, src_cfg in (cfg.get("sources") or {}).items():
            cls = ADAPTERS.get(name)
            if cls is None:
                continue
            adapter = cls(src_cfg or {}, cfg)
            if (src_cfg or {}).get("mode"):
                adapter.mode = str(src_cfg["mode"])
            result = adapter.run()
            reports.append(result.summary())
            if result.ok and not result.skipped and name != "mock_seed":
                for sig in result.signals:
                    for c in extract_slang_candidates(sig):
                        raw_candidates.append({"term": c["terms"][0], "kind": "slang", "source": name,
                                               "url": c.get("radarUrl"), "context": sig.get("title")})

        known = known_terms(slang if isinstance(slang, dict) else {}, trends)
        fresh, dropped = filter_raw(raw_candidates, known)
        # Pageviews for the freshest few so the queue is ranked by real interest.
        for cand in fresh[: int(disc.get("max_view_lookups", 40))]:
            try:
                views = daily_views(fetcher, cand["term"], today)
            except SourceError:
                views = None
            if views is not None:
                cand["views7d"] = weekly_stats(views)["views7d"]
        prev_doc = read_json(cand_path, default={}) or {}
        prev_queue = prev_doc.get("candidates") if isinstance(prev_doc, dict) else None
        queue, new_count = merge_queue(prev_queue or [], fresh, today=today, known=known,
                                       max_items=int(disc.get("max_queue", 30)),
                                       max_memes=int(disc.get("max_memes", 10)))
        candidates_changed = queue != (prev_queue or [])
    finally:
        fetcher.close()

    cache_version = None
    try:
        if trends_changed:
            write_json_atomic(trends_path, new_trends)
            if not args.no_bump:
                cache_version = bump_files(repo)
        if candidates_changed or not cand_path.exists():
            write_json_atomic(cand_path, {"updated": today.isoformat(), "candidates": queue})
            cand_md_path.write_text(render_markdown(queue, generated=today.isoformat()), encoding="utf-8")
        summary = {
            "version": 2,
            "timestamp": utc_now_iso(),
            "signals": len(signals) + len(raw_candidates),
            "requests": fetcher.requests,
            "adapters": reports,
            "trends": {"added": 0, "updated": tstats["heatChanged"], "lifecycleChanged": tstats["lifecycleChanged"],
                       "withSignal": tstats["withSignal"], "pinned": tstats["pinned"], "total": len(new_trends),
                       "rising": tstats["rising"][:10], "cooling": tstats["cooling"][:10],
                       "validationProblems": problems[:5]},
            "slang": {"added": 0, "updated": 0, "total": len((slang or {}).get("entries") or []),
                      "note": "read-only: new words go to the review queue, never straight into slang.json"},
            "candidates": {"total": len(queue), "new": new_count, "dropped": dropped},
            "changed": {"trends": trends_changed, "candidates": bool(candidates_changed)},
            "cacheVersion": cache_version,
            "paths": {"trends": str(trends_path.relative_to(repo)), "candidates": str(cand_md_path.relative_to(repo))},
        }
        write_json_atomic(last_run_path, summary)
    except Exception as exc:  # noqa: BLE001
        log.error("write failed: %s", exc)
        return 1

    md = render_summary(summary, queue)
    log.info("\n%s", md)
    if args.summary_md:
        with open(args.summary_md, "a", encoding="utf-8") as f:
            f.write(md + "\n")
    return 0


def render_summary(s: dict[str, Any], queue: list[dict[str, Any]]) -> str:
    t = s["trends"]
    lines = [
        "## Trend Radar run",
        "",
        f"- **Trends with a live signal:** {t['withSignal']} of {t['total']} ({s['requests']} API requests)",
        f"- **Heat nudged:** {t['updated']} - **lifecycle changed:** {t['lifecycleChanged']}",
    ]
    if t["rising"]:
        lines.append("- **Now rising:** " + ", ".join(t["rising"]))
    if t["cooling"]:
        lines.append("- **Cooling off:** " + ", ".join(t["cooling"]))
    lines.append(f"- **Review queue:** {s['candidates']['total']} candidates ({s['candidates']['new']} new today)")
    lines.append(f"- **PWA cache bumped to:** {s['cacheVersion'] if s['cacheVersion'] else 'no (trends unchanged)'}")
    lines += ["", "| Source | Status | Signals | Notes |", "|---|---|---|---|"]
    for a in s["adapters"]:
        status = "skip" if a.get("skipped") else ("ok" if a.get("ok") else "fail")
        note = (a.get("error") or a.get("notes") or "").replace("|", "/")[:120]
        lines.append(f"| {a['source']} | {status} | {a.get('signal_count', 0)} | {note} |")
    if queue:
        lines += ["", "Top candidates: " + ", ".join(q["term"] for q in queue[:10])]
    return "\n".join(lines)


if __name__ == "__main__":
    raise SystemExit(main())
