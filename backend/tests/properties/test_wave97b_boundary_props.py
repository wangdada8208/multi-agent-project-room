"""Deterministic Wave 97B boundary properties.

The room cursor format is hub-generated and timezone-aware, while activity
integer metadata is backed by PostgreSQL INTEGER storage. These properties pin
both boundaries without depending on wall-clock examples or a Hypothesis DB.
"""
from __future__ import annotations

import json
from base64 import urlsafe_b64encode
from datetime import datetime

import pytest
from fastapi import HTTPException
from hypothesis import given, strategies as st
from pydantic import ValidationError

from app.activity.schemas import MAX_POSTGRES_INTEGER, SafeActivityEventIn, SignedCheckpointIn
from app.api.rooms import room_page_after


def encode_cursor(values: list[object]) -> str:
    payload = json.dumps(values, separators=(",", ":"))
    return urlsafe_b64encode(payload.encode()).decode().rstrip("=")


@given(
    created_at=st.datetimes(
        min_value=datetime(1970, 1, 1),
        max_value=datetime(2038, 1, 19),
        timezones=st.timezones(),
    ),
    room_id=st.text(
        alphabet=st.characters(categories=("L", "N"), include_characters="-_"),
        min_size=1,
        max_size=36,
    ),
)
def test_timezone_aware_room_cursor_is_accepted(created_at, room_id):
    cursor = encode_cursor([created_at.isoformat(), room_id])
    assert room_page_after(cursor) is not None


@given(
    created_at=st.datetimes(
        min_value=datetime(1970, 1, 1),
        max_value=datetime(2038, 1, 19),
        timezones=st.none(),
    ),
    room_id=st.text(
        alphabet=st.characters(categories=("L", "N"), include_characters="-_"),
        min_size=1,
        max_size=36,
    ),
)
def test_naive_room_cursor_is_rejected_before_sql(created_at, room_id):
    cursor = encode_cursor([created_at.isoformat(), room_id])
    with pytest.raises(HTTPException) as error:
        room_page_after(cursor)
    assert error.value.status_code == 422


@given(value=st.integers())
def test_activity_stream_seq_matches_postgres_integer_range(value):
    base = {
        "id": "00000000-0000-0000-0000-000000000000",
        "room_id": "00000000-0000-0000-0000-000000000000",
        "actor_kind": "agent",
        "actor_id": "agent-1",
        "kind": "action_finished",
        "stream_seq": value,
        "created_at": "2026-01-01T00:00:00Z",
    }
    if 0 <= value <= MAX_POSTGRES_INTEGER:
        assert SafeActivityEventIn.model_validate(base).stream_seq == value
    else:
        with pytest.raises(ValidationError):
            SafeActivityEventIn.model_validate(base)


@given(head_seq=st.integers(), entry_count=st.integers())
def test_checkpoint_integer_fields_match_postgres_integer_range(head_seq, entry_count):
    base = {
        "version": 1,
        "room_id": "00000000-0000-0000-0000-000000000000",
        "stream_id": "ledger-main",
        "head_seq": head_seq,
        "head_hash": "a" * 64,
        "entry_count": entry_count,
        "created_at": "2026-01-01T00:00:00.000Z",
        "signer": "0x" + "1" * 40,
        "signature": "0x" + "ab" * 65,
    }
    valid = 0 <= head_seq <= MAX_POSTGRES_INTEGER and 0 <= entry_count <= MAX_POSTGRES_INTEGER
    if valid:
        parsed = SignedCheckpointIn.model_validate(base)
        assert parsed.head_seq == head_seq
        assert parsed.entry_count == entry_count
    else:
        with pytest.raises(ValidationError):
            SignedCheckpointIn.model_validate(base)
