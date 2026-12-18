"""Pure helpers: sticker-pack link parsing and message formatting."""
from __future__ import annotations

import html
import re
from typing import Iterable, List, Optional, Tuple

_URL_RE = re.compile(
    r"(?:https?://)?(?:t|telegram)\.me/(?:addstickers|addemoji)/([A-Za-z0-9_]{1,64})"
    r"|tg://(?:addstickers|addemoji)\?set=([A-Za-z0-9_]{1,64})",
    re.IGNORECASE,
)
_BARE_RE = re.compile(r"^[A-Za-z0-9_]{1,64}$")


def parse_pack_names(text: str) -> List[str]:
    """Extract sticker set names from links and/or bare names.

    Accepts t.me/addstickers/NAME, telegram.me/..., tg://addstickers?set=NAME,
    and plain NAME tokens. Returns lower-cased, de-duplicated names in order.
    """
    found: List[str] = []

    def push(name: str) -> None:
        name = name.lower()
        if name not in found:
            found.append(name)

    for m in _URL_RE.finditer(text):
        push(m.group(1) or m.group(2))

    remainder = _URL_RE.sub(" ", text)
    for token in re.split(r"[\s,;]+", remainder):
        token = token.strip()
        if token and _BARE_RE.match(token):
            push(token)
    return found


def pack_link(name: str) -> str:
    return f"https://t.me/addstickers/{name}"


def pack_line(name: str, title: Optional[str]) -> str:
    label = html.escape(title) if title else html.escape(name)
    return f'• <a href="{pack_link(name)}">{label}</a> (<code>{html.escape(name)}</code>)'


def format_pack_list(packs: Iterable[Tuple[str, Optional[str]]]) -> str:
    packs = list(packs)
    if not packs:
        return "<b>Approved sticker packs:</b> none yet."
    lines = "\n".join(pack_line(n, t) for n, t in packs)
    return f"<b>Approved sticker packs ({len(packs)}):</b>\n{lines}"
