"""Momentum model: turn public attention data into gentle heat/lifecycle updates.

Pure functions only (no network) so the scoring rules are unit-tested.

Signal per trend:
  * views7d   - Wiktionary page views over the last 7 days (people looking the word up)
  * ratio     - this week vs. the average of the previous 3 weeks (momentum)
  * trending  - the term shows up in Google's US daily trending searches

The editorial heat in trends.json stays in charge: each run can only nudge a
score a little (max_up / max_down), pinned rows are never touched, and rows
with no public signal are left exactly as they are.
"""

from __future__ import annotations

import math
import re
from typing import Any, Iterable

LIFECYCLES = {"rising", "peaking", "stable", "cooling", "fading", "dormant"}

# Tags that describe a trend instead of naming it; never used as lookup terms.
_GENERIC_TAGS = {
    "slang", "curated", "seed", "radar", "tiktok", "meme", "memes", "gen-z", "gen z",
    "gen-alpha", "gen alpha", "internet", "abbreviation", "abbreviations", "dating",
    "gaming", "sports", "music", "money", "work", "school", "fandom", "streamers",
    "word-of-the-year", "brainrot", "ai", "status", "flex", "relationship",
    "dictionary-com", "collins", "oxford", "cambridge", "stan", "trend", "viral",
}

DEFAULTS = {
    "k": 0.04,                  # heat change per doubling/halving of week-over-week views
    "max_up": 0.04,             # biggest single-run increase
    "max_down": 0.03,           # biggest single-run decrease
    "floor": 0.15,              # the radar never pushes a trend below this
    "min_views": 50,            # weekly views needed before the signal counts at all
    "lifecycle_min_views": 100, # weekly views needed before a lifecycle label can flip
    "rising_ratio": 1.5,        # week-over-week jump that marks a trend as rising
    "cooling_ratio": 0.6,       # week-over-week drop that marks it as cooling
    "trending_bonus": 0.02,     # extra nudge when the term is in Google's daily trends
}


def lookup_terms(trend: dict[str, Any], limit: int = 3) -> list[str]:
    """Words to look up for a trend, most specific first (deduped, case kept)."""
    title = str(trend.get("title") or "")
    title = re.sub(r"\([^)]*\)", " ", title)
    parts = re.split(r"\s*(?:/|,|\bor\b|\+|&)\s*", title)
    out: list[str] = []
    for part in parts:
        p = re.sub(r"\s+", " ", part).strip(" .!?:;-'\"")
        if 2 <= len(p) <= 40:
            out.append(p)
    # Tags only count when they are a form of the title word (e.g. "mog" for "Mogging");
    # topical tags like "campus" would measure the wrong thing.
    title_l = title.lower()
    for tag in trend.get("tags") or []:
        t = str(tag).strip()
        if t and t.lower() not in _GENERIC_TAGS and not t.isdigit() and len(t) >= 3 and t.lower() in title_l:
            out.append(t)
    seen: set[str] = set()
    uniq: list[str] = []
    for t in out:
        k = t.lower()
        if k not in seen:
            seen.add(k)
            uniq.append(t)
    return uniq[:limit]


def article_variants(term: str) -> list[str]:
    """Wiktionary titles are case-sensitive: try lowercase, then as written, then UPPER for short abbrevs."""
    t = term.strip()
    variants = [t.lower(), t]
    if len(t) <= 6 and t.isalpha():
        variants.append(t.upper())
    seen: list[str] = []
    for v in variants:
        if v not in seen:
            seen.append(v)
    return seen


def weekly_stats(daily: Iterable[int | float]) -> dict[str, float]:
    """Last 7 days vs. the weekly average of the days before (up to 21)."""
    vals = [max(0.0, float(v or 0)) for v in daily]
    last7 = vals[-7:]
    prior = vals[:-7][-21:]
    views7d = sum(last7)
    prior_weekly = (sum(prior) / len(prior) * 7.0) if prior else views7d
    ratio = (views7d + 5.0) / (prior_weekly + 5.0)
    return {"views7d": int(round(views7d)), "priorWeekly": int(round(prior_weekly)), "ratio": round(ratio, 3)}


def heat_delta(ratio: float, *, trending: bool = False, cfg: dict[str, Any] | None = None) -> float:
    """How much one run moves heat: driven by momentum against the term's OWN baseline.

    Absolute Wiktionary volume differs wildly between words (and is tiny for most
    slang), so it is only a confidence gate; ratio == 1 means no change.
    """
    c = {**DEFAULTS, **(cfg or {})}
    delta = float(c["k"]) * math.log2(max(ratio, 1e-6))
    if trending:
        delta += float(c["trending_bonus"])
    return max(-float(c["max_down"]), min(float(c["max_up"]), delta))


def next_heat(old: float, delta: float, cfg: dict[str, Any] | None = None) -> float:
    c = {**DEFAULTS, **(cfg or {})}
    if abs(delta) < 0.005:
        return round(old, 2)
    new = old + delta
    if delta < 0:
        new = max(new, min(old, float(c["floor"])))
    return round(min(0.99, max(0.0, new)), 2)


def next_lifecycle(current: str, heat: float, ratio: float, views7d: float, cfg: dict[str, Any] | None = None) -> str:
    """Only flips lifecycle on a clear week-over-week move with enough volume."""
    c = {**DEFAULTS, **(cfg or {})}
    cur = current if current in LIFECYCLES else "stable"
    if views7d < float(c["lifecycle_min_views"]):
        return cur
    if ratio >= float(c["rising_ratio"]):
        if cur == "peaking" and heat >= 0.85:
            return "peaking"
        return "rising"
    if ratio <= float(c["cooling_ratio"]):
        if heat < 0.35:
            return "fading"
        if cur in ("rising", "peaking", "stable"):
            return "cooling"
    return cur


def is_pinned(trend: dict[str, Any]) -> bool:
    return bool(trend.get("pinned") or trend.get("radarPinned"))


def apply_momentum(
    trends: list[dict[str, Any]],
    signals: dict[str, dict[str, Any]],
    cfg: dict[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Return (new_trends, stats). signals maps trend id -> {views7d, ratio, trending, term}.

    Order, ids, titles, copy and every field except heatScore / lifecycle / radar
    are preserved.
    """
    c = {**DEFAULTS, **(cfg or {})}
    out: list[dict[str, Any]] = []
    stats: dict[str, Any] = {
        "checked": 0, "withSignal": 0, "heatChanged": 0, "lifecycleChanged": 0,
        "pinned": 0, "rising": [], "cooling": [],
    }
    for trend in trends:
        row = dict(trend)
        tid = str(row.get("id") or "")
        if is_pinned(row):
            stats["pinned"] += 1
            out.append(row)
            continue
        stats["checked"] += 1
        sig = signals.get(tid)
        if not sig:
            out.append(row)
            continue
        views = float(sig.get("views7d") or 0)
        trending = bool(sig.get("trending"))
        if views < float(c["min_views"]) and not trending:
            out.append(row)
            continue
        stats["withSignal"] += 1
        ratio = float(sig.get("ratio") or 1.0)
        old_heat = float(row.get("heatScore") or 0)
        heat = next_heat(old_heat, heat_delta(ratio, trending=trending, cfg=c), c)
        life = next_lifecycle(str(row.get("lifecycle") or ""), heat, ratio, views, c)
        if abs(heat - old_heat) >= 0.01:
            row["heatScore"] = heat
            stats["heatChanged"] += 1
        if life != row.get("lifecycle"):
            row["lifecycle"] = life
            stats["lifecycleChanged"] += 1
            (stats["rising"] if life == "rising" else stats["cooling"]).append(str(row.get("title")))
        radar: dict[str, Any] = {
            "source": "wiktionary-pageviews",
            "term": sig.get("term"),
            "views7d": int(round(views, -1)) if views >= 100 else int(views),
            "weekOverWeek": round(ratio, 1),
        }
        if trending:
            radar["googleTrending"] = True
        row["radar"] = radar
        out.append(row)
    return out, stats


def validate_trends(before: list[dict[str, Any]], after: list[dict[str, Any]]) -> list[str]:
    """Safety net run before anything is written. Returns a list of problems (empty = ok)."""
    problems: list[str] = []
    if len(before) != len(after):
        problems.append(f"row count changed {len(before)} -> {len(after)}")
    for a, b in zip(before, after):
        if a.get("id") != b.get("id") or a.get("title") != b.get("title"):
            problems.append(f"row identity changed: {a.get('id')} -> {b.get('id')}")
        h = b.get("heatScore")
        if not isinstance(h, (int, float)) or not 0 <= float(h) <= 1:
            problems.append(f"{b.get('id')}: heatScore out of range ({h!r})")
        if b.get("lifecycle") not in LIFECYCLES:
            problems.append(f"{b.get('id')}: unknown lifecycle {b.get('lifecycle')!r}")
        for key in ("summary", "originStory", "world", "tags"):
            if a.get(key) != b.get(key):
                problems.append(f"{b.get('id')}: curated field {key} was modified")
    return problems
