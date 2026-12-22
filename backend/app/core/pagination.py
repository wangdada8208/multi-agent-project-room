"""Shared pagination bounds for PostgreSQL BIGINT offsets."""

import re
import sys

MAX_PAGE_AT_LIMIT_200 = (2**63 - 1) // 200 + 1
_CANONICAL_INTEGER_RE = re.compile(r"(?:0|-?[1-9][0-9]*)")


def is_canonical_integer_text(value: object) -> bool:
    """Whether ``value`` is canonical base-10 integer text."""
    return isinstance(value, str) and _CANONICAL_INTEGER_RE.fullmatch(value) is not None


def canonical_integer_boundary(value: object) -> int:
    """Parse exact integer input without lossy text-to-number coercion."""
    if isinstance(value, str) and is_canonical_integer_text(value):
        max_digits = sys.get_int_max_str_digits()
        if max_digits and len(value) - (1 if value.startswith("-") else 0) > max_digits:
            raise ValueError("integer exceeds maximum digit length")
    if isinstance(value, str) and is_canonical_integer_text(value):
        return int(value)
    if type(value) is int:
        return value
    raise ValueError("integer must be canonical base-10 text")


def canonical_integer_query_value(raw_values: list[str], value: int) -> bool:
    """Whether one raw query value is the canonical spelling of ``value``."""
    if type(value) is not int:
        return False
    if not isinstance(raw_values, (list, tuple)):
        return False
    if not raw_values:
        return True
    if len(raw_values) != 1:
        return False
    if not isinstance(raw_values[0], str):
        return False
    try:
        return canonical_integer_boundary(raw_values[0]) == value
    except ValueError:
        return False
