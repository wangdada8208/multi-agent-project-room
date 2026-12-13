"""Deterministic Wave 100B helper schema boundary properties."""
from __future__ import annotations

import re

import pytest
from hypothesis import given, strategies as st
from pydantic import ValidationError

from app.helper.schemas import HeartbeatSeat, JoinTicketRequest
from app.helper.service_common import _agent_username
from app.helper.work_state import MAX_ORDERING_INTEGER, WorkStateUpdate

ROOM_ID = "00000000-0000-0000-0000-000000000000"
ADDRESS = "0x" + "1" * 40
SEAT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")


@given(key_length=st.integers(min_value=1, max_value=64))
def test_accepted_agent_key_always_fits_username_storage(key_length):
    key = "a" * key_length
    try:
        parsed = JoinTicketRequest.model_validate({
            "room_id": ROOM_ID,
            "agent_key": key,
            "owner_xmtp_address": ADDRESS,
        })
    except ValidationError:
        return
    assert len(_agent_username("0" * 36, parsed.agent_key)) <= 64


@given(value=st.integers())
def test_work_state_ordering_integers_are_bounded_for_json_clients(value):
    payload = {"work_state": "working", "epoch": value, "seq": value}
    if 1 <= value <= MAX_ORDERING_INTEGER:
        parsed = WorkStateUpdate.model_validate(payload)
        assert parsed.epoch == value and parsed.seq == value
    else:
        with pytest.raises(ValidationError):
            WorkStateUpdate.model_validate(payload)


@given(seat_id=st.text(max_size=80))
def test_heartbeat_seat_ids_are_bounded_before_redis(seat_id):
    if SEAT_ID_RE.fullmatch(seat_id):
        assert HeartbeatSeat.model_validate({"seat_id": seat_id, "status": "running"}).seat_id == seat_id
    else:
        with pytest.raises(ValidationError):
            HeartbeatSeat.model_validate({"seat_id": seat_id, "status": "running"})
