"""Build tagged UNION ALL branches with one explicit column shape."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from sqlalchemy import String, literal, select
from sqlalchemy.sql.sqltypes import TypeEngine

UnionColumn = tuple[str, TypeEngine[Any]]


def tagged_select(
    columns: tuple[UnionColumn, ...],
    section: str,
    expressions: Mapping[str, Any],
) -> Any:
    """Return one UNION branch whose missing fields are typed NULLs."""
    if not isinstance(section, str) or not section or len(section) > 16 or section != section.strip():
        raise ValueError("invalid tagged union section")
    if not section.isascii() or any(ord(ch) < 32 or ord(ch) == 127 for ch in section):
        raise ValueError("invalid tagged union section")
    if not columns:
        raise ValueError("tagged union columns cannot be empty")
    if not isinstance(expressions, Mapping):
        raise ValueError("tagged union expressions must be a mapping")
    column_names = [name for name, _type in columns]
    if any(
        not isinstance(name, str)
        or not name
        or name != name.strip()
        or any(ord(ch) < 32 or ord(ch) == 127 or 0xD800 <= ord(ch) <= 0xDFFF for ch in name)
        for name in column_names
    ):
        raise ValueError("invalid tagged union column name")
    if len(column_names) != len(set(column_names)):
        raise ValueError("duplicate tagged union columns")
    names = set(column_names)
    unknown = set(expressions) - names
    if unknown:
        raise ValueError(f"unknown tagged union columns: {sorted(unknown)}")
    selected = []
    for name, type_ in columns:
        if name == "section":
            expression = literal(section, type_=type_)
        else:
            expression = expressions.get(name)
            if expression is None:
                expression = literal(None, type_=type_)
        selected.append(expression.label(name))
    return select(*selected)


def union_column_types(*columns: UnionColumn) -> tuple[UnionColumn, ...]:
    """Keep section first and make the column tuple explicit at call sites."""
    return (("section", String(16)), *columns)
