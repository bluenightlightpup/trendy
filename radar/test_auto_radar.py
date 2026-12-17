"""Tests for the auto radar: momentum scoring, safety filters, review queue, cache bump."""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from radar.pipeline import cachebump
from radar.pipeline.candidates import filter_raw, merge_queue, render_markdown
from radar.pipeline.momentum import (
    apply_momentum,
    article_variants,
    heat_delta,
    lookup_terms,
    next_heat,
    next_lifecycle,
    validate_trends,
    weekly_stats,
)
from radar.pipeline.safety import is_unsafe, known_terms, looks_like_slang

REPO = Path(__file__).resolve().parents[1]

try:
    from radar import run_ingest
except ImportError:  # httpx / PyYAML not installed
    run_ingest = None  # type: ignore[assignment]


def _trend(**kw):
    base = {"id": "t1", "title": "Rizz", "summary": "s", "originStory": "o", "world": "TikTok",
            "heatScore": 0.6, "lifecycle": "peaking", "tags": ["rizz", "slang"]}
    base.update(kw)
    return base


class LookupTermsTest(unittest.TestCase):
    def test_title_alternatives_and_parentheses(self) -> None:
        self.assertEqual(lookup_terms(_trend(title="Huss / hussing", tags=[])), ["Huss", "hussing"])
        self.assertEqual(lookup_terms(_trend(title="Maxxing (-maxxing)", tags=[])), ["Maxxing"])

    def test_topical_tags_are_ignored(self) -> None:
        terms = lookup_terms(_trend(title="Midterm arc", tags=["campus", "slang", "arc"]))
        self.assertNotIn("campus", terms)
        self.assertIn("arc", terms)

    def test_article_variants_case(self) -> None:
        self.assertEqual(article_variants("IYKYK"), ["iykyk", "IYKYK"])
        self.assertEqual(article_variants("rizz"), ["rizz", "RIZZ"])
        self.assertEqual(article_variants("crash out"), ["crash out"])


class MomentumMathTest(unittest.TestCase):
    def test_weekly_stats_ratio(self) -> None:
        flat = weekly_stats([10] * 28)
        self.assertEqual(flat["views7d"], 70)
        self.assertAlmostEqual(flat["ratio"], 1.0)
        spike = weekly_stats([10] * 21 + [40] * 7)
        self.assertGreater(spike["ratio"], 3.5)

    def test_flat_momentum_does_not_move_heat(self) -> None:
        self.assertEqual(next_heat(0.8, heat_delta(1.0)), 0.8)
        self.assertEqual(next_heat(0.8, heat_delta(1.05)), 0.8)  # dead band

    def test_heat_moves_are_capped(self) -> None:
        self.assertEqual(next_heat(0.5, heat_delta(100.0)), 0.54)
        self.assertEqual(next_heat(0.5, heat_delta(0.01)), 0.47)
        self.assertLessEqual(next_heat(0.98, heat_delta(100.0)), 0.99)

    def test_floor(self) -> None:
        self.assertEqual(next_heat(0.16, heat_delta(0.01)), 0.15)
        self.assertEqual(next_heat(0.1, heat_delta(0.01)), 0.1)  # never pushed further down

    def test_trending_bonus(self) -> None:
        self.assertGreater(heat_delta(1.0, trending=True), 0)

    def test_lifecycle_needs_volume_and_a_clear_move(self) -> None:
        self.assertEqual(next_lifecycle("cooling", 0.6, 3.0, 40), "cooling")  # too few views
        self.assertEqual(next_lifecycle("cooling", 0.6, 3.0, 500), "rising")
        self.assertEqual(next_lifecycle("peaking", 0.9, 3.0, 500), "peaking")
        self.assertEqual(next_lifecycle("peaking", 0.6, 0.4, 500), "cooling")
        self.assertEqual(next_lifecycle("cooling", 0.3, 0.4, 500), "fading")
        self.assertEqual(next_lifecycle("rising", 0.6, 1.1, 500), "rising")
        self.assertEqual(next_lifecycle("weird", 0.6, 1.0, 500), "stable")


class ApplyMomentumTest(unittest.TestCase):
    def test_pinned_and_unsignalled_rows_untouched(self) -> None:
        trends = [_trend(id="a", pinned=True), _trend(id="b", title="Cooked"), _trend(id="c", title="Delulu")]
        sig = {"a": {"views7d": 900, "ratio": 4.0}, "c": {"views7d": 900, "ratio": 4.0, "term": "delulu"}}
        out, stats = apply_momentum(trends, sig)
        self.assertEqual(out[0], trends[0])
        self.assertEqual(out[1], trends[1])
        self.assertGreater(out[2]["heatScore"], trends[2]["heatScore"])
        self.assertEqual(out[2]["radar"]["term"], "delulu")
        self.assertEqual(stats["pinned"], 1)
        self.assertEqual(validate_trends(trends, out), [])

    def test_thin_signal_ignored(self) -> None:
        trends = [_trend()]
        out, stats = apply_momentum(trends, {"t1": {"views7d": 10, "ratio": 5.0}})
        self.assertEqual(out, trends)
        self.assertEqual(stats["withSignal"], 0)

    def test_validate_catches_damage(self) -> None:
        before = [_trend()]
        self.assertTrue(validate_trends(before, []))
        self.assertTrue(validate_trends(before, [_trend(heatScore=1.5)]))
        self.assertTrue(validate_trends(before, [_trend(lifecycle="viral")]))
        self.assertTrue(validate_trends(before, [_trend(summary="rewritten")]))


class SafetyTest(unittest.TestCase):
    def test_unsafe(self) -> None:
        for bad in ("big fetish energy", "nsfw thing", "kys", "porn"):
            self.assertTrue(is_unsafe(bad), bad)
        for ok in ("cucumber", "hoedown", "rizz", "aura farming", "Scunthorpe"[:3]):
            self.assertFalse(is_unsafe(ok), ok)

    def test_slang_shape(self) -> None:
        self.assertTrue(looks_like_slang("slop grenade"))
        self.assertTrue(looks_like_slang("IYKYK"))
        self.assertFalse(looks_like_slang("British Broadcasting Corp"))
        self.assertFalse(looks_like_slang("/ref"))
        self.assertFalse(looks_like_slang("news"))

    def test_known_terms(self) -> None:
        known = known_terms({"entries": [{"terms": ["Rizz", "rizzler"]}]}, [{"title": "Huss / hussing", "tags": ["roblox"]}])
        self.assertTrue({"rizz", "rizzler", "huss", "hussing", "roblox"} <= known)


class CandidateQueueTest(unittest.TestCase):
    def test_filter_drops_known_unsafe_and_junk(self) -> None:
        raw = [
            {"term": "rizz", "source": "wiktionary"},
            {"term": "slop grenade", "source": "wiktionary"},
            {"term": "slop grenade", "source": "reddit"},
            {"term": "porn brain", "source": "wiktionary"},
            {"term": "Some Proper Noun", "source": "wiktionary"},
            {"term": "Frutiger Aero", "kind": "meme", "source": "knowyourmeme"},
        ]
        kept, dropped = filter_raw(raw, {"rizz"})
        self.assertEqual([k["term"] for k in kept], ["slop grenade", "Frutiger Aero"])
        self.assertEqual(kept[0]["sources"], ["reddit", "wiktionary"])
        self.assertEqual(dropped, {"unsafe": 1, "known": 1, "shape": 1})

    def test_first_seen_is_stable_and_old_rows_expire(self) -> None:
        prev = [
            {"term": "gwip", "kind": "slang", "sources": ["wiktionary"], "firstSeen": "2026-12-01"},
            {"term": "ancient", "kind": "slang", "sources": ["wiktionary"], "firstSeen": "2026-09-01"},
            {"term": "now known", "kind": "slang", "sources": ["wiktionary"], "firstSeen": "2026-12-10"},
        ]
        fresh = [{"term": "gwip", "kind": "slang", "sources": ["reddit"], "views7d": 99},
                 {"term": "zull", "kind": "slang", "sources": ["wiktionary"]}]
        queue, new = merge_queue(prev, fresh, today=date(2026, 12, 17), known={"now known"})
        terms = {q["term"]: q for q in queue}
        self.assertEqual(set(terms), {"gwip", "zull"})
        self.assertEqual(terms["gwip"]["firstSeen"], "2026-12-01")
        self.assertEqual(terms["gwip"]["sources"], ["reddit", "wiktionary"])
        self.assertEqual(terms["zull"]["firstSeen"], "2026-12-17")
        self.assertEqual(new, 1)

    def test_common_words_and_meme_cap(self) -> None:
        fresh = [{"term": "end", "kind": "slang", "sources": ["wiktionary"]},
                 {"term": "giga", "kind": "slang", "sources": ["wiktionary"], "views7d": 50000}]
        fresh += [{"term": f"Meme {i}", "kind": "meme", "sources": ["knowyourmeme"]} for i in range(15)]
        queue, _ = merge_queue([], fresh, today=date(2026, 12, 17), known=set(), max_items=12, max_memes=4)
        self.assertEqual(len(queue), 4)
        self.assertTrue(all(q["kind"] == "meme" for q in queue))

    def test_markdown(self) -> None:
        md = render_markdown([{"term": "a|b", "kind": "slang", "sources": ["wiktionary"], "firstSeen": "2026-12-17",
                               "url": "https://en.wiktionary.org/wiki/a"}], generated="2026-12-17")
        self.assertIn("| 1 | a/b | slang | wiktionary |", md)
        self.assertIn("Nothing new", render_markdown([], generated="x"))


class CacheBumpTest(unittest.TestCase):
    def test_bump_in_lockstep(self) -> None:
        sw, app, v = cachebump.bump_texts('const CACHE = "trendy-v21";\n', 'const bust = "v=19";\n')
        self.assertEqual(v, 22)
        self.assertIn('"trendy-v22"', sw)
        self.assertIn('"v=22"', app)

    def test_missing_markers_raise(self) -> None:
        with self.assertRaises(ValueError):
            cachebump.bump_texts("nothing here", 'const bust = "v=1";')

    def test_real_files_have_markers(self) -> None:
        sw_v, app_v = cachebump.current_versions(
            (REPO / "web" / "sw.js").read_text(encoding="utf-8"),
            (REPO / "web" / "app.js").read_text(encoding="utf-8"),
        )
        self.assertIsNotNone(sw_v)
        self.assertEqual(sw_v, app_v, "web/sw.js CACHE and web/app.js bust must match")


@unittest.skipIf(run_ingest is None, "httpx / PyYAML not installed")
class EndToEndOfflineTest(unittest.TestCase):
    """Full run against a temp repo with the network mocked out."""

    def test_run_updates_trends_bumps_cache_and_never_writes_slang(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "web" / "data").mkdir(parents=True)
            (repo / "radar").mkdir()
            trends = [_trend(id="a", title="Rizz", heatScore=0.5, lifecycle="cooling"), _trend(id="b", title="Zzz", tags=[])]
            slang = {"entries": [{"terms": ["rizz"], "short": "charm", "wotd": True}], "fallback": {}}
            (repo / "web/data/trends.json").write_text(json.dumps(trends), encoding="utf-8")
            slang_text = json.dumps(slang)
            (repo / "web/data/slang.json").write_text(slang_text, encoding="utf-8")
            (repo / "web/sw.js").write_text('const CACHE = "trendy-v5";\n', encoding="utf-8")
            (repo / "web/app.js").write_text('const bust = "v=5";\n', encoding="utf-8")
            (repo / "radar/config.yaml").write_text("sources: {}\n", encoding="utf-8")

            def views(_f, article, _today, project="en.wiktionary"):
                if article == "rizz":
                    return [20] * 21 + [80] * 7  # 4x week-over-week
                if article == "slop grenade":
                    return [5] * 28
                return None

            with mock.patch.object(run_ingest, "daily_views", side_effect=views), \
                 mock.patch.object(run_ingest, "google_trending_titles", return_value=["rizz news"]), \
                 mock.patch.object(run_ingest, "wiktionary_new_terms", return_value=[
                     {"term": "slop grenade", "kind": "slang", "source": "wiktionary", "url": "u"},
                     {"term": "rizz", "kind": "slang", "source": "wiktionary"}]), \
                 mock.patch.object(run_ingest, "kym_new_memes", side_effect=run_ingest.SourceError("HTTP 403")):
                code = run_ingest.main(["--repo-root", str(repo), "--config", str(repo / "radar/config.yaml"), "--today", "2026-12-17"])
            self.assertEqual(code, 0)
            out = json.loads((repo / "web/data/trends.json").read_text(encoding="utf-8"))
            self.assertEqual(out[0]["heatScore"], 0.54)
            self.assertEqual(out[0]["lifecycle"], "rising")
            self.assertTrue(out[0]["radar"]["googleTrending"])
            self.assertEqual(out[1], trends[1])
            self.assertEqual((repo / "web/data/slang.json").read_text(encoding="utf-8"), slang_text)
            self.assertIn('"trendy-v6"', (repo / "web/sw.js").read_text(encoding="utf-8"))
            self.assertIn('"v=6"', (repo / "web/app.js").read_text(encoding="utf-8"))
            queue = json.loads((repo / "radar/out/candidates.json").read_text(encoding="utf-8"))["candidates"]
            self.assertEqual([q["term"] for q in queue], ["slop grenade"])
            status = json.loads((repo / "radar/out/last-run.json").read_text(encoding="utf-8"))
            self.assertEqual(status["cacheVersion"], 6)
            kym = [a for a in status["adapters"] if a["source"] == "knowyourmeme"][0]
            self.assertFalse(kym["ok"])

    def test_unchanged_trends_do_not_bump(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "web" / "data").mkdir(parents=True)
            (repo / "radar").mkdir()
            (repo / "web/data/trends.json").write_text(json.dumps([_trend()]), encoding="utf-8")
            (repo / "web/data/slang.json").write_text('{"entries": []}', encoding="utf-8")
            (repo / "web/sw.js").write_text('const CACHE = "trendy-v5";\n', encoding="utf-8")
            (repo / "web/app.js").write_text('const bust = "v=5";\n', encoding="utf-8")
            (repo / "radar/config.yaml").write_text("sources: {}\n", encoding="utf-8")
            err = run_ingest.SourceError("HTTP 429")
            with mock.patch.object(run_ingest, "daily_views", side_effect=err), \
                 mock.patch.object(run_ingest, "google_trending_titles", side_effect=err), \
                 mock.patch.object(run_ingest, "wiktionary_new_terms", side_effect=err), \
                 mock.patch.object(run_ingest, "kym_new_memes", side_effect=err):
                self.assertEqual(run_ingest.main(["--repo-root", str(repo), "--config", str(repo / "radar/config.yaml"), "--today", "2026-12-17"]), 0)
            self.assertIn('"trendy-v5"', (repo / "web/sw.js").read_text(encoding="utf-8"))
            status = json.loads((repo / "radar/out/last-run.json").read_text(encoding="utf-8"))
            self.assertIsNone(status["cacheVersion"])
            self.assertTrue(all(not a["ok"] for a in status["adapters"]))


if __name__ == "__main__":
    unittest.main()
