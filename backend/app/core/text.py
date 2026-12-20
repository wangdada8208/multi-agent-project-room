"""User-visible text boundary cleanup."""

from __future__ import annotations

import re
import unicodedata
from typing import Optional

_MEANINGFUL_JOINERS = {"‌", "‍"}
# These characters have letter/symbol categories but render as blank glyphs.
# They must not satisfy the "something visible remains" invariant.
_VISUALLY_BLANK_CHARS = {"\u115f", "\u1160", "\u2800", "\u3164", "\uffa0"}


def is_invisible_unicode_modifier(ch: str) -> bool:
    cp = ord(ch)
    return (
        cp == 0x034F
        or 0x17B4 <= cp <= 0x17B5
        or 0x180B <= cp <= 0x180D
        or cp == 0x180F
        or 0xFE00 <= cp <= 0xFE0F
        or 0xE0100 <= cp <= 0xE01EF
    )


def char_has_visible_ink(ch: str) -> bool:
    return (
        ch.isprintable()
        and not ch.isspace()
        and ch not in _VISUALLY_BLANK_CHARS
        and not is_invisible_unicode_modifier(ch)
    )


def has_visible_text(value: str) -> bool:
    if not isinstance(value, str):
        return False
    return any(char_has_visible_ink(ch) for ch in value)


def has_visually_blank_chars(value: str) -> bool:
    """Whether text contains a Unicode letter/symbol that renders blank."""
    if not isinstance(value, str):
        return False
    return any(ch in _VISUALLY_BLANK_CHARS for ch in value)


def normalize_visible_name(value: Optional[str]) -> Optional[str]:
    """Return a single-line visible name, or ``None`` when nothing visible remains.

    Zero-width characters and other invisible controls become ordinary spaces,
    except joiners that change the meaning of emoji and some writing systems.
    Whitespace is then collapsed. Names made only from invisible characters are
    rejected without rejecting legitimate Unicode letters, punctuation, or emoji.
    """
    if value is None:
        return None
    if not isinstance(value, str):
        return None
    prepared = "".join(" " if ch in _VISUALLY_BLANK_CHARS else ch for ch in value)
    printable = "".join(
        ch if (ch.isprintable() or ch.isspace() or ch in _MEANINGFUL_JOINERS) else " "
        for ch in prepared
    )
    cleaned = re.sub(r"\s+", " ", printable).strip()
    if not any(ch.isprintable() and not ch.isspace() for ch in cleaned):
        return None
    if not has_visible_text(cleaned):
        return None
    return cleaned


def has_invisible_identity_chars(value: str) -> bool:
    """True when *value* carries a character that can never legitimately
    appear inside an account name (zero-width / bidi / control characters).

    Account identities are matched, not rendered: silently rewriting such a
    character would resolve to a *different* account than the one typed, and
    storing it would create an invisible name.  Boundary validators refuse
    these inputs outright (422) instead of normalizing them away.
    """
    return any(
        (not ch.isprintable() and not ch.isspace())
        or ch in _VISUALLY_BLANK_CHARS
        or (unicodedata.category(ch) in ("Cf", "Cc") and ch not in _MEANINGFUL_JOINERS)
        for ch in value
    ) or any(unicodedata.category(ch) in ("Cs", "Zl", "Zp") for ch in value)


def has_invisible_metadata_chars(value: str) -> bool:
    """Whether machine metadata carries invisible or visually blank Unicode.

    Unlike rich display prose, capabilities, skills, account references and
    identifiers have no legitimate use for variation selectors or invisible
    combining marks.  Meaningful joiners remain exempt because they can change
    the identity of legitimate Unicode text.
    """
    return has_invisible_identity_chars(value) or any(
        is_invisible_unicode_modifier(ch) for ch in value
    )


_MESSAGE_TEXT_FORBIDDEN_CATEGORIES = {"Cc", "Cf", "Cs", "Zl", "Zp"}
_MESSAGE_TEXT_WHITESPACE = {"\t", "\n", "\r"}
_METADATA_TEXT_FORBIDDEN_CATEGORIES = _MESSAGE_TEXT_FORBIDDEN_CATEGORIES
_METADATA_TEXT_WHITESPACE = _MESSAGE_TEXT_WHITESPACE


def metadata_text_is_clean(value: object, *, allow_newline: bool = False) -> bool:
    """Whether user-controlled metadata text is safe to store and redistribute.

    Metadata may span lines only at boundaries that explicitly allow markdown.
    Terminal escapes, NUL/control bytes, bidi/zero-width format characters,
    lone surrogates, and Unicode line separators are never valid metadata.
    Meaningful joiners remain legal so emoji families and writing systems that
    need them are not mangled.
    """
    if not isinstance(value, str):
        return False
    for char in value:
        if char in _MEANINGFUL_JOINERS or (allow_newline and char in _METADATA_TEXT_WHITESPACE):
            continue
        if unicodedata.category(char) in _METADATA_TEXT_FORBIDDEN_CATEGORIES:
            return False
    return True


def message_text_is_clean(value: object) -> bool:
    """Whether plaintext message body text is safe to store and fan out.

    Chat bodies may span lines, but terminal escapes, NUL/control bytes,
    bidi/zero-width format characters, lone surrogates, and Unicode line
    separators must not be persisted or broadcast as user-visible plaintext.
    Meaningful joiners remain legal so emoji families and writing systems that
    need them are not mangled.
    """
    if not isinstance(value, str):
        return False
    for char in value:
        if char in _MEANINGFUL_JOINERS or char in _MESSAGE_TEXT_WHITESPACE:
            continue
        if char in _VISUALLY_BLANK_CHARS:
            return False
        if unicodedata.category(char) in _MESSAGE_TEXT_FORBIDDEN_CATEGORIES:
            return False
    return True


def machine_id_text_is_exact(value: object, *, max_length: int = 36) -> bool:
    """Whether a machine identifier is exact, visible, non-whitespace text."""
    if isinstance(max_length, bool) or not isinstance(max_length, int) or max_length < 1:
        return False
    return (
        isinstance(value, str)
        and bool(value)
        and len(value) <= max_length
        and value == value.strip()
        and all(
            char_has_visible_ink(ch)
            and unicodedata.category(ch) not in _METADATA_TEXT_FORBIDDEN_CATEGORIES
            for ch in value
        )
    )


_XMTP_GROUP_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/+=_-]{0,127}$")


def validate_xmtp_group_id(value: str) -> str:
    """Return a canonical ASCII XMTP group identifier or raise ``ValueError``.

    Group identifiers are protocol tokens, not display text.  Keeping them
    ASCII prevents control characters and invisible Unicode from entering
    signatures, revocation audit rows, and exact group-binding comparisons.
    """
    if not isinstance(value, str):
        raise ValueError("invalid xmtp_group_id")
    if not _XMTP_GROUP_ID_RE.fullmatch(value):
        raise ValueError("invalid xmtp_group_id")
    return value
