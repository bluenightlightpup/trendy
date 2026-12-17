"""Live, no-key public sources for the auto radar.

Every fetch is polite (identifiable User-Agent, small delay, retries with
backoff on 429/5xx) and fails soft: a source that errors is reported in
last-run.json and the run carries on with whatever else answered.

Sources
  * Wikimedia pageviews API  - daily Wiktionary views per term (momentum signal)
  * Wiktionary categories    - words newly added to English slang categories
  * Know Your Meme RSS       - newly confirmed meme entries
  * Google Trends daily RSS  - US trending searches (cross-check bonus)
"""

from __future__ import annotations

import time
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from typing import Any
from urllib.parse import quote

import httpx

PAGEVIEWS = "https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/{project}/all-access/user/{article}/daily/{start}/{end}"
WIKTIONARY_API = "https://en.wiktionary.org/w/api.php"
KYM_RSS = "https://knowyourmeme.com/memes.rss"
GOOGLE_TRENDS_RSS = "https://trends.google.com/trending/rss?geo=US"


class SourceError(Exception):
    pass


class Fetcher:
    """Tiny httpx wrapper: UA, timeout, min interval, retry/backoff, request budget."""

    def __init__(self, user_agent: str, *, min_interval: float = 0.05, timeout: float = 20.0,
                 max_requests: int = 800, retries: int = 2):
        self.client = httpx.Client(
            headers={"User-Agent": user_agent, "Accept": "application/json, application/xml, text/xml, */*"},
            timeout=timeout,
            follow_redirects=True,
        )
        self.min_interval = min_interval
        self.max_requests = max_requests
        self.retries = retries
        self.requests = 0
        self._last = 0.0

    def close(self) -> None:
        self.client.close()

    def get(self, url: str, params: dict[str, Any] | None = None) -> httpx.Response | None:
        """Returns the response for 2xx/404, None if the budget is spent. Raises SourceError otherwise."""
        last_err = ""
        for attempt in range(self.retries + 1):
            if self.requests >= self.max_requests:
                return None
            wait = self.min_interval - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
            self.requests += 1
            try:
                resp = self.client.get(url, params=params)
            except httpx.HTTPError as exc:
                last_err = f"{type(exc).__name__}: {exc}"
                time.sleep(1.5 * (attempt + 1))
                continue
            if resp.status_code < 300 or resp.status_code == 404:
                return resp
            last_err = f"HTTP {resp.status_code}"
            if resp.status_code in (429, 500, 502, 503, 504):
                retry_after = resp.headers.get("retry-after", "")
                delay = float(retry_after) if retry_after.isdigit() else 2.0 * (attempt + 1)
                time.sleep(min(delay, 10.0))
                continue
            break  # 401/403 etc: don't hammer
        raise SourceError(last_err or "request failed")


def pageview_window(today: date, days: int = 28) -> tuple[str, str]:
    # The API lags about a day; end two days back so the last bucket is complete.
    end = today - timedelta(days=2)
    start = end - timedelta(days=days - 1)
    return start.strftime("%Y%m%d"), end.strftime("%Y%m%d")


def daily_views(fetcher: Fetcher, article: str, today: date, project: str = "en.wiktionary") -> list[int] | None:
    """Daily views oldest->newest (missing days filled with 0), or None if no such page."""
    start, end = pageview_window(today)
    url = PAGEVIEWS.format(project=project, article=quote(article.replace(" ", "_"), safe=""), start=start, end=end)
    resp = fetcher.get(url)
    if resp is None or resp.status_code == 404:
        return None
    items = resp.json().get("items") or []
    by_day = {str(it.get("timestamp", ""))[:8]: int(it.get("views") or 0) for it in items}
    d0 = date(int(start[:4]), int(start[4:6]), int(start[6:]))
    return [by_day.get((d0 + timedelta(days=i)).strftime("%Y%m%d"), 0) for i in range(28)]


def wiktionary_new_terms(fetcher: Fetcher, categories: list[str], per_category: int = 50) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for cat in categories:
        resp = fetcher.get(WIKTIONARY_API, params={
            "action": "query", "list": "categorymembers", "cmtitle": f"Category:{cat}",
            "cmsort": "timestamp", "cmdir": "desc", "cmlimit": str(per_category),
            "cmprop": "title|timestamp", "cmnamespace": "0", "format": "json",
        })
        if resp is None or resp.status_code == 404:
            continue
        for m in (resp.json().get("query") or {}).get("categorymembers") or []:
            title = str(m.get("title") or "")
            out.append({
                "term": title,
                "kind": "slang",
                "source": "wiktionary",
                "url": "https://en.wiktionary.org/wiki/" + quote(title.replace(" ", "_")),
                "spotted": m.get("timestamp"),
            })
    return out


def _rss_items(xml_text: str) -> list[dict[str, str]]:
    root = ET.fromstring(xml_text)
    items = []
    for item in root.iter("item"):
        items.append({
            "title": (item.findtext("title") or "").strip(),
            "link": (item.findtext("link") or "").strip(),
            "pubDate": (item.findtext("pubDate") or "").strip(),
        })
    return items


def kym_new_memes(fetcher: Fetcher, limit: int = 30) -> list[dict[str, Any]]:
    resp = fetcher.get(KYM_RSS)
    if resp is None or resp.status_code == 404:
        return []
    return [
        {"term": it["title"], "kind": "meme", "source": "knowyourmeme", "url": it["link"], "spotted": it["pubDate"]}
        for it in _rss_items(resp.text)[:limit] if it["title"]
    ]


def google_trending_titles(fetcher: Fetcher) -> list[str]:
    resp = fetcher.get(GOOGLE_TRENDS_RSS)
    if resp is None or resp.status_code == 404:
        return []
    return [it["title"].lower() for it in _rss_items(resp.text) if it["title"]]
