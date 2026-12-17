"""Keep the review queue clean: drop NSFW, hateful, junk and already-known terms.

Trendy is used by teens, so this errs on the side of dropping things. A dropped
term can always be added by hand after a human looks at it.
"""

from __future__ import annotations

import re
from typing import Iterable

# Substrings that make a candidate unsafe for an all-ages review queue.
_BLOCK_SUBSTRINGS = (
    "fuck", "shit", "bitch", "cunt", "dick", "cock", "pussy", "penis", "vagin", "boob",
    "tits", "titty", "porn", "nsfw", "sex", "horny", "jizz", "orgasm", "fap",
    "nude", "naked", "onlyfans", "hentai", "milf", "dildo", "anal", "butthole",
    "whore", "slut", "rape", "molest", "pedo", "incest", "nazi", "hitler",
    "nigg", "fag", "retard", "tranny", "kike", "chink", "gook", "wetback",
    "dyke", "fetish", "kink", "erotic", "lewd", "kill yourself", "suicide", "self harm", "cocaine",
    "heroin", "meth", "bong", "booze", "massacre", "murder", "corpse",
)
_BLOCK_RE = re.compile("|".join(re.escape(s) for s in _BLOCK_SUBSTRINGS), re.I)
# Short words that are only unsafe as whole words (avoid blocking "cucumber", "hoedown"...).
_BLOCK_WORDS = re.compile(r"\b(?:cum|hoe|hoes|kys|spic|coon|anus|weed|420|gun|guns|shoot|bomb|terror|drunk)\b", re.I)

_JUNK_WORDS = {
    "the", "and", "for", "with", "this", "that", "what", "why", "how", "who", "when",
    "where", "news", "video", "update", "today", "game", "live", "score", "vs", "weather",
}

# Lowercase words / short phrases, or short ALL-CAPS abbreviations (IYKYK, NGL).
_SLANG_SHAPE = re.compile(r"^(?:[a-z0-9][a-z0-9'\- ]{1,29}|[A-Z0-9]{2,6})$")
_MEME_SHAPE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9'\-:!?.,& ]{1,59}$")


def is_unsafe(text: str) -> bool:
    t = str(text or "")
    return bool(_BLOCK_RE.search(t) or _BLOCK_WORDS.search(t))


def looks_like_slang(term: str) -> bool:
    t = term.strip()
    if not _SLANG_SHAPE.match(t):
        return False
    if t.lower() in _JUNK_WORDS:
        return False
    if t.count(" ") > 3:
        return False
    return any(ch.isalpha() for ch in t)


def looks_like_meme_title(title: str) -> bool:
    t = title.strip()
    return bool(_MEME_SHAPE.match(t)) and any(ch.isalpha() for ch in t)


def known_terms(slang_doc: dict, trends: Iterable[dict]) -> set[str]:
    """Every term Trendy already knows (slang.json terms + trend titles/tags), lowercased."""
    known: set[str] = set()
    for entry in (slang_doc or {}).get("entries") or []:
        for t in entry.get("terms") or []:
            known.add(str(t).strip().lower())
    for tr in trends or []:
        title = str(tr.get("title") or "")
        known.add(title.strip().lower())
        for part in re.split(r"\s*(?:/|,|\(|\))\s*", title):
            if part.strip():
                known.add(part.strip().lower())
        for tag in tr.get("tags") or []:
            known.add(str(tag).strip().lower())
    known.discard("")
    return known
