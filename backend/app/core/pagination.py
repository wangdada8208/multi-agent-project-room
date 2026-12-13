"""Shared pagination bounds for PostgreSQL BIGINT offsets."""

import re

MAX_PAGE_AT_LIMIT_200 = (2**63 - 1) // 200 + 1
_CANONICAL_INTEGER_RE = re.compile(r"(?:0|-?[1-9][0-9]*)")


def is_canonical_integer_text(value: object) -> bool:
    """Whether ``value`` is canonical base-10 integer text."""
    return isinstance(value, str) and _CANONICAL_INTEGER_RE.fullmatch(value) is not None
