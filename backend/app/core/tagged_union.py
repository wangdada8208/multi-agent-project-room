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
    names = {name for name, _type in columns}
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
