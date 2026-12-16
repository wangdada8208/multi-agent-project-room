"""Regression and property coverage for backend room boundary operations."""

import asyncio
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import pytest
from hypothesis import given, seed, settings, strategies as st
from sqlalchemy import event

from app.a2a import dialogue_common, http_protocol, routes, url_policy
from app.a2a.models import A2ATask
from app.api.search import _search_query_is_clean
from app.files import routes as files
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User
from app.routines.engine import next_slot, prev_slot
from conftest import engine, test_session as sessions


PG_ONLY = pytest.mark.skipif(engine.dialect.name != "postgresql", reason="requires real PG17")


@pytest.mark.parametrize("blank", ["\u115f", "\u1160", "\u2800", "\u3164", "\uffa0"])
@seed(17601)
@settings(max_examples=12)
@given(word=st.text(alphabet="abc日本🙂", min_size=1, max_size=20))
def test_search_accepts_visible_text_but_rejects_blank_glyphs_inside_it(blank, word):
    assert _search_query_is_clean(word)
    assert not _search_query_is_clean(word + blank + word)


@pytest.mark.parametrize("scheme,port", [("http", 80), ("https", 443), ("https", 8443)])
@pytest.mark.parametrize("host", ["8.8.8.8", "[2606:4700:4700::1111]"])
@seed(17602)
@settings(max_examples=12)
@given(segment=st.text(alphabet="abcdef0123456789", min_size=1, max_size=20))
def test_public_ip_url_policy_preserves_pinned_endpoint_and_path(scheme, port, host, segment):
    default_port = 443 if scheme == "https" else 80
    authority = host if port == default_port else f"{host}:{port}"
    endpoint = url_policy.validate_agent_card_url(f"{scheme}://{authority}/{segment}?mode=card")
    assert endpoint.pinned_ip == host.strip("[]")
    assert endpoint.is_ipv6 == host.startswith("[")
    assert endpoint.port == port
    assert endpoint.base_path == f"/{segment}?mode=card"


@pytest.mark.parametrize("char,width", [("a", 1), ("界", 3), (" ", 1), ("🙂", 1)])
@seed(17603)
@settings(max_examples=12)
@given(length=st.integers(1, 40))
def test_upload_filename_uses_sanitized_utf8_byte_length(char, width, length):
    stem = char * length
    expected_stem = stem if char in ("a", "界") else "_" * length
    result = files._validate_upload_filename("x" + stem + ".txt")
    assert result == "x" + expected_stem + ".txt"
    assert len(result.encode()) == length * width + 5


@pytest.mark.parametrize("field", ["room_id", "dialogue_id", "sender_id", "participant", "target_agent"])
@seed(17604)
@settings(max_examples=12)
@given(value=st.text(alphabet="ab09-_.", min_size=1, max_size=36))
def test_dialogue_machine_metadata_is_preserved_exactly(field, value):
    assert dialogue_common._bounded_text(value, 36, field) == value


@pytest.mark.parametrize("body", ["query", "result", "payload"])
@pytest.mark.parametrize("status", ["working", "completed"])
@seed(17605)
@settings(max_examples=12)
@given(content=st.text(min_size=1, max_size=20))
def test_encrypted_task_views_remove_only_body_fields(body, status, content):
    original = {"status": status, "id": "record", body: {"content": content}}
    if body == "payload":
        assert routes._metadata_only_event(original) == {"status": status, "id": "record", "payload": None}
    else:
        assert routes._metadata_only_task(original) == {
            "status": status, "id": "record", "query": "", "result": None,
        }
    assert original[body] == {"content": content}


@pytest.mark.parametrize("cadence", [
    {"kind": "interval_hours", "interval_hours": 7},
    {"kind": "daily", "hour": 13},
    {"kind": "weekdays", "hour": 13},
    {"kind": "weekly", "weekday": 1, "hour": 13},
], ids=["interval", "daily", "weekdays", "weekly"])
@seed(17606)
@settings(max_examples=12)
@given(hours=st.integers(-1000, 1000))
def test_routine_slots_bracket_time_across_calendar_boundaries(cadence, hours):
    stamp = datetime(2026, 1, 1, 0, 19, tzinfo=timezone.utc) + timedelta(hours=hours)
    previous, following = prev_slot(cadence, stamp), next_slot(cadence, stamp)
    assert previous <= stamp < following
    assert next_slot(cadence, previous) == following
    assert prev_slot(cadence, following) == following


@pytest.fixture
def selects():
    statements = []

    def capture(connection, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith("SELECT"):
            statements.append(statement)

    event.listen(engine.sync_engine, "before_cursor_execute", capture)
    try:
        yield statements
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", capture)


async def _seed_room(db):
    user = User(
        id="wave176b-user", username="wave176b-user", display_name="Wave 176B owner",
        user_type="human", is_active=True,
    )
    db.add(user)
    await db.flush()
    room = Room(id="wave176b-room", name="Wave 176B", created_by=user.id, is_active=True)
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=user.id, role="owner"))
    await db.commit()
    return room, user


@PG_ONLY
@pytest.mark.asyncio
async def test_a2a_send_role_lookup_uses_one_select_on_a_cold_session(db, selects):
    room, user = await _seed_room(db)
    async with sessions() as cold_session:
        selects.clear()
        authorized_room, role = await http_protocol.room_role(cold_session, room.id, user)
        assert (authorized_room.id, role) == (room.id, "owner")
    assert len(selects) == 1
    assert "rooms" in selects[0] and "room_permissions" in selects[0]


@PG_ONLY
@pytest.mark.asyncio
async def test_a2a_agent_task_lookup_loads_sponsor_with_target_candidates(db, selects):
    room, owner = await _seed_room(db)
    agent = User(
        id="wave176b-agent", username="wave176b-agent", display_name="Wave 176B agent",
        user_type="agent", owner_user_id=owner.id, is_active=True,
    )
    db.add(agent)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=agent.id, role="member"))
    task = A2ATask(room_id=room.id, query="sample task", target_agent=agent.id)
    db.add(task)
    await db.commit()

    async with sessions() as cold_session:
        selects.clear()
        authorized_task, authorized_room = await http_protocol.check_task(cold_session, task.id, agent)
        assert (authorized_task.id, authorized_room.id) == (task.id, room.id)
    assert len(selects) == 3
    assert "JOIN users AS" in selects[1]
    assert "room_permissions" in selects[-1]


@pytest.mark.asyncio
async def test_cancelled_upload_authorization_removes_uncommitted_temp_file(tmp_path, monkeypatch):
    temp_path = tmp_path / "unfinished.tmp"
    temp_path.write_bytes(b"test upload")
    recheck = AsyncMock(side_effect=asyncio.CancelledError)
    monkeypatch.setattr(files, "_require_role_for_update", recheck)

    with pytest.raises(asyncio.CancelledError):
        await files._recheck_upload_membership(None, "room", None, temp_path)

    recheck.assert_awaited_once()
    assert not temp_path.exists()
