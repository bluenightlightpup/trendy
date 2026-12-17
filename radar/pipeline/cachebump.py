"""Bump the PWA cache version so phones pick up fresh trends right away.

web/sw.js   ->  const CACHE = "trendy-v21";
web/app.js  ->  const bust = "v=21";

Both move to max(current) + 1 so they stay in lockstep.
"""

from __future__ import annotations

import re
from pathlib import Path

SW_RE = re.compile(r'(const\s+CACHE\s*=\s*"trendy-v)(\d+)(")')
APP_RE = re.compile(r'(const\s+bust\s*=\s*"v=)(\d+)(")')


def current_versions(sw_text: str, app_text: str) -> tuple[int | None, int | None]:
    s = SW_RE.search(sw_text)
    a = APP_RE.search(app_text)
    return (int(s.group(2)) if s else None, int(a.group(2)) if a else None)


def bump_texts(sw_text: str, app_text: str) -> tuple[str, str, int]:
    sw_v, app_v = current_versions(sw_text, app_text)
    if sw_v is None or app_v is None:
        raise ValueError("cache version markers not found in sw.js/app.js")
    new = max(sw_v, app_v) + 1
    sw_new = SW_RE.sub(lambda m: f"{m.group(1)}{new}{m.group(3)}", sw_text, count=1)
    app_new = APP_RE.sub(lambda m: f"{m.group(1)}{new}{m.group(3)}", app_text, count=1)
    return sw_new, app_new, new


def bump_files(repo: Path) -> int:
    sw = repo / "web" / "sw.js"
    app = repo / "web" / "app.js"
    sw_new, app_new, new = bump_texts(sw.read_text(encoding="utf-8"), app.read_text(encoding="utf-8"))
    sw.write_text(sw_new, encoding="utf-8")
    app.write_text(app_new, encoding="utf-8")
    return new
