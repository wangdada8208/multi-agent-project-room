"""Canonical identity normalization and Unicode casefold candidate expansion.

Provides centralized helpers for:
- Canonical identity normalization (canonical_identity)
- Slug generation (canonical_slug) matching chat delivery and WS channels
- Deterministic index-backed casefold candidate expansion (expand_casefold_candidates)
  for sub-millisecond database queries without full table scans.
"""

from __future__ import annotations

import re
import unicodedata

# Bidirectional mapping between folded substrings and their Unicode alternate spellings.
# Sorted by length descending during substitution so compound ligatures (e.g. 'ffi')
# take precedence over simple sequences ('ff', 'fi').
FOLD_EXPANSIONS: dict[str, list[str]] = {
    "ss": ["ß", "ẞ"],
    "ff": ["ﬀ"],
    "fi": ["ﬁ"],
    "fl": ["ﬂ"],
    "ffi": ["ﬃ"],
    "ffl": ["ﬄ"],
    "st": ["ﬆ", "ﬅ"],
    "s": ["ſ"],
    "k": ["K"],
    "μ": ["µ"],
    "µ": ["μ"],
    "σ": ["ς"],
    "ς": ["σ"],
}


def normalize_unicode_casefold(value: str) -> str:
    """Normalize text using Unicode NFKC followed by full casefold.

    This provides complete Unicode casefold equivalence class coverage
    (including Greek theta/script theta θ/ϑ, German eszett ß/ss/ẞ, ligatures
    ﬁ/fi, ﬃ/ffi, Greek sigmas Σ/σ/ς, etc.) without relying on ad-hoc
    replacement tables.
    """
    if not isinstance(value, str):
        return ""
    return unicodedata.normalize("NFKC", value.strip()).strip().casefold()


def canonical_identity(value: str) -> str:
    """Return the canonical casefolded identity for an account or agent name.

    Applies Unicode NFKC normalization followed by full Unicode case folding.
    """
    return normalize_unicode_casefold(value)


# 判重专用：用户名允许的字符集（见 RegisterRequest 的 pattern `^[\w.-]+$`）里，
# 下划线、连字符、点号在口语上都是"同一个名字的不同写法"。
# 例如 `race_x_bot` 与 `race_x-bot` 在视觉和朗读上无法区分，必须算同一个人。
_NAME_PUNCTUATION_SUBSTITUTES = str.maketrans({"_": "-", ".": "-", "·": "-", "・": "-"})


def comparison_identity(value: str) -> str:
    """Return the key used to decide whether two account names are the same person.

    Stricter than `canonical_identity`: after the ordinary casefold it also folds
    the punctuation that account names may contain (`_`, `-`, `.`, `·`, `・`) to a
    single separator, so `race_x_bot`, `race_x-bot` and `race.x.bot` compare equal.

    This is a *comparison* helper only. It must never be used to rewrite a stored
    username: we must refuse the second registration, not silently rename it.
    """
    return normalize_unicode_casefold(value).translate(_NAME_PUNCTUATION_SUBSTITUTES)


def canonical_slug(value: str) -> str:
    """Return the canonical slug identifier with whitespace collapsed to underscores.

    Matches the slug convention used in chat delivery service and WebSocket channels:
    re.sub(r"\\s+", "_", value.strip().casefold())
    """
    if not isinstance(value, str):
        return ""
    return re.sub(r"\s+", "_", normalize_unicode_casefold(value))


def expand_casefold_candidates(username: str, max_candidates: int = 64) -> set[str]:
    """Generate bounded candidate representations that map to the same casefold identity.

    Covers exact, trimmed, lowercase, uppercase, titlecase, casefolded, and
    bidirectional multi-character Unicode folding variants (e.g. ss <-> ß/ẞ, s <-> ſ).

    Allows SQL queries of the form:
        SELECT * FROM users WHERE username IN (:candidates)
    to leverage the unique B-Tree index on User.username in sub-millisecond time,
    eliminating sequential scans while detecting collisions symmetrically.
    """
    if not isinstance(username, str):
        return set()
    if max_candidates <= 0:
        return set()

    raw = username
    stripped = username.strip()
    if not stripped:
        return {raw} if raw else set()

    cf = stripped.casefold()
    lower = stripped.lower()
    identity = normalize_unicode_casefold(stripped)

    ordered: list[str] = []
    seen: set[str] = set()

    def offer(candidate: str) -> bool:
        if len(ordered) >= max_candidates:
            return True
        if candidate and candidate not in seen and normalize_unicode_casefold(candidate) == identity:
            seen.add(candidate)
            ordered.append(candidate)
        return len(ordered) >= max_candidates

    for candidate in (
        raw,
        stripped,
        lower,
        stripped.upper(),
        stripped.title(),
        cf,
        cf.upper(),
        cf.title(),
    ):
        if offer(candidate):
            return set(ordered)

    patterns: list[tuple[str, list[str]]] = []
    for target in sorted(FOLD_EXPANSIONS.keys(), key=len, reverse=True):
        if target in cf:
            patterns.append((target, FOLD_EXPANSIONS[target]))

    current_variants = list(dict.fromkeys((cf, lower, stripped)))
    materialization_limit = max_candidates * 4
    for target, alts in patterns:
        next_variants = list(current_variants)
        stop = False
        for variant in current_variants:
            if target not in variant:
                continue
            for alt in alts:
                substituted = variant.replace(target, alt)
                for spelling in (
                    substituted,
                    substituted.lower(),
                    substituted.upper(),
                    substituted.title(),
                ):
                    if spelling not in next_variants and len(next_variants) < materialization_limit:
                        next_variants.append(spelling)
                    if offer(spelling):
                        stop = True
                        break
                if stop:
                    break
            if stop:
                break
        current_variants = next_variants
        if stop:
            break

    return set(ordered)
