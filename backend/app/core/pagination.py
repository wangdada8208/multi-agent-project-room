"""Shared pagination bounds for PostgreSQL BIGINT offsets."""

MAX_PAGE_AT_LIMIT_200 = (2**63 - 1) // 200 + 1
