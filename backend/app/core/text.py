"""User-visible text boundary cleanup."""

from __future__ import annotations

import re
from typing import Optional

_MEANINGFUL_JOINERS = {"‌", "‍"}
# These characters have letter/symbol categories but render as blank glyphs.
# They must not satisfy the "something visible remains" invariant.
_VISUALLY_BLANK_CHARS = {"\u115f", "\u1160", "\u2800", "\u3164", "\uffa0"}


def normalize_visible_name(value: Optional[str]) -> Optional[str]:
    """Return a single-line visible name, or ``None`` when nothing visible remains.

    Zero-width characters and other invisible controls become ordinary spaces,
    except joiners that change the meaning of emoji and some writing systems.
    Whitespace is then collapsed. Names made only from invisible characters are
    rejected without rejecting legitimate Unicode letters, punctuation, or emoji.
    """
    if value is None:
        return None
    prepared = "".join(" " if ch in _VISUALLY_BLANK_CHARS else ch for ch in value)
    printable = "".join(
        ch if (ch.isprintable() or ch.isspace() or ch in _MEANINGFUL_JOINERS) else " "
        for ch in prepared
    )
    cleaned = re.sub(r"\s+", " ", printable).strip()
    if not any(ch.isprintable() and not ch.isspace() for ch in cleaned):
        return None
    return cleaned
