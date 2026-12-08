"""Wave 107B regression and property tests for auth/files/helper/core boundaries."""

from __future__ import annotations

import uuid
from contextlib import contextmanager

import pytest
from hypothesis import HealthCheck, given, settings as hypothesis_settings, strategies as st
from sqlalchemy import Engine, event

from app.core.security import create_access_token
from app.helper.models import AgentSeat
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User

INT4_MAX = 2**31 - 1


def _headers(user: User) -> dict[str, str]:
    return {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}


async def _user(db, prefix: str, *, user_type: str = "human") -> User:
    user = User(
        id=str(uuid.uuid4()),
        username=f"{prefix}-{uuid.uuid4().hex[:10]}",
        display_name=f"{prefix} user",
        user_type=user_type,
    )
    db.add(user)
    await db.flush()
    return user


async def _room(db, owner: User) -> Room:
    room = Room(
        id=str(uuid.uuid4()),
        name=f"wave107b {uuid.uuid4().hex[:10]}",
        transport="hub",
        created_by=owner.id,
        is_active=True,
    )
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id))
    await db.flush()
    return room


async def _seat(db, room: Room, agent: User) -> AgentSeat:
    seat = AgentSeat(
        id=str(uuid.uuid4()),
        helper_id=None,
        agent_user_id=agent.id,
        room_id=room.id,
        agent_key="codex",
        kind="codex",
        xmtp_address="0x" + "a" * 40,
        source="invite",
    )
    db.add(seat)
    await db.flush()
    return seat


@contextmanager
def _capture_sql():
    statements = []

    def capture(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    event.listen(Engine, "before_cursor_execute", capture)
    try:
        yield statements
    finally:
        event.remove(Engine, "before_cursor_execute", capture)


@pytest.mark.asyncio
@given(valid_seat_first=st.booleans(), outsider_role=st.sampled_from(["none", "viewer"]))
@hypothesis_settings(max_examples=4, deadline=None, derandomize=True, database=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
async def test_seat_group_added_missing_and_unauthorized_share_one_no_access_response(client, db, valid_seat_first, outsider_role):
    owner = await _user(db, "w107-group-owner")
    outsider = await _user(db, "w107-group-outsider")
    agent = await _user(db, "w107-group-agent", user_type="agent")
    room = await _room(db, owner)
    seat = await _seat(db, room, agent)
    if outsider_role == "viewer":
        db.add(RoomPermission(room_id=room.id, user_id=outsider.id, role="viewer", invited_by=owner.id))
    await db.commit()

    seat_ids = [seat.id, str(uuid.uuid4())]
    if not valid_seat_first:
        seat_ids.reverse()
    responses = []
    for seat_id in seat_ids:
        responses.append(await client.post(
            f"/api/v1/rooms/{room.id}/seats/{seat_id}/group-added",
            headers=_headers(outsider),
        ))

    assert [response.status_code for response in responses] == [403, 403]
    assert responses[0].json() == responses[1].json()


@pytest.mark.asyncio
@given(valid_seat_first=st.booleans(), verb=st.sampled_from(["pause", "resume"]), outsider_role=st.sampled_from(["none", "viewer"]))
@hypothesis_settings(max_examples=4, deadline=None, derandomize=True, database=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
async def test_seat_pause_missing_and_unauthorized_share_one_no_access_response(client, db, valid_seat_first, verb, outsider_role):
    owner = await _user(db, "w107-pause-owner")
    outsider = await _user(db, "w107-pause-outsider")
    agent = await _user(db, "w107-pause-agent", user_type="agent")
    room = await _room(db, owner)
    seat = await _seat(db, room, agent)
    if outsider_role == "viewer":
        db.add(RoomPermission(room_id=room.id, user_id=outsider.id, role="viewer", invited_by=owner.id))
    await db.commit()

    seat_ids = [seat.id, str(uuid.uuid4())]
    if not valid_seat_first:
        seat_ids.reverse()
    responses = []
    for seat_id in seat_ids:
        responses.append(await client.post(
            f"/api/v1/rooms/{room.id}/seats/{seat_id}/{verb}",
            headers=_headers(outsider),
        ))

    assert [response.status_code for response in responses] == [403, 403]
    assert responses[0].json() == responses[1].json()


@pytest.mark.asyncio
@given(valid_seat_first=st.booleans(), outsider_role=st.sampled_from(["none", "viewer"]))
@hypothesis_settings(max_examples=4, deadline=None, derandomize=True, database=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
async def test_seat_delete_missing_and_unauthorized_share_one_no_access_response(client, db, valid_seat_first, outsider_role):
    owner = await _user(db, "w107-delete-owner")
    outsider = await _user(db, "w107-delete-outsider")
    agent = await _user(db, "w107-delete-agent", user_type="agent")
    room = await _room(db, owner)
    seat = await _seat(db, room, agent)
    if outsider_role == "viewer":
        db.add(RoomPermission(room_id=room.id, user_id=outsider.id, role="viewer", invited_by=owner.id))
    await db.commit()

    seat_ids = [seat.id, str(uuid.uuid4())]
    if not valid_seat_first:
        seat_ids.reverse()
    responses = []
    for seat_id in seat_ids:
        responses.append(await client.delete(
            f"/api/v1/rooms/{room.id}/seats/{seat_id}",
            headers=_headers(outsider),
        ))

    assert [response.status_code for response in responses] == [403, 403]
    assert responses[0].json() == responses[1].json()


@pytest.mark.asyncio
async def test_room_settings_version_int4_max_fails_closed_before_write(client, db):
    owner = await _user(db, "w107-settings-owner")
    room = await _room(db, owner)
    room.settings_version = INT4_MAX
    await db.commit()

    with _capture_sql() as statements:
        response = await client.patch(
            f"/api/v1/rooms/{room.id}/settings",
            json={"settings": {"template_key": "wave107b"}},
            headers=_headers(owner),
        )

    assert response.status_code == 409
    await db.rollback()
    fresh = await db.get(Room, room.id, populate_existing=True)
    assert fresh.settings_version == INT4_MAX
    assert fresh.settings_json != {"template_key": "wave107b"}
    assert not any(
        statement.lstrip().upper().startswith("UPDATE") and "rooms" in statement
        for statement in statements
    )


@pytest.mark.asyncio
@given(extra_length=st.integers(min_value=1, max_value=32))
@hypothesis_settings(max_examples=4, deadline=None, derandomize=True, database=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
async def test_analytics_room_id_is_bounded_to_storage_shape_before_sql(client, db, extra_length):
    owner = await _user(db, "w107-analytics-owner")
    await db.commit()
    room_id = str(uuid.uuid4()) + ("x" * extra_length)

    with _capture_sql() as statements:
        response = await client.post(
            "/api/v1/analytics/track",
            json={"event_type": "room_enter", "room_id": room_id},
            headers=_headers(owner),
        )

    assert response.status_code == 422
    assert not any("room_permissions" in statement or "rooms" in statement for statement in statements)


@pytest.mark.asyncio
async def test_pairing_code_issue_locks_user_without_noop_update(client, db):
    owner = await _user(db, "w107-pair-owner")
    await db.commit()

    with _capture_sql() as statements:
        response = await client.post("/api/v1/helpers/pairing-codes", headers=_headers(owner))

    assert response.status_code == 201, response.text
    user_writes = [
        statement for statement in statements
        if statement.lstrip().upper().startswith("UPDATE") and "users" in statement
    ]
    assert user_writes == []
    if db.get_bind().dialect.name == "postgresql":
        user_locks = [
            statement for statement in statements
            if statement.lstrip().upper().startswith("SELECT") and "FROM USERS" in statement.upper()
        ]
        assert any("FOR UPDATE" in statement.upper() for statement in user_locks)


@pytest.mark.asyncio
async def test_analytics_global_stats_endpoint_is_not_exposed(client, db):
    owner = await _user(db, "w107-analytics-privacy")
    await db.commit()

    response = await client.get("/api/v1/analytics/stats", headers=_headers(owner))

    assert response.status_code == 404
    assert "total_users" not in response.text


@pytest.mark.asyncio
async def test_file_upload_survives_max_length_display_name_by_recording_username(client, db, tmp_path, monkeypatch):
    from app.files import routes as file_routes

    owner = await _user(db, "w107-file-owner")
    owner.display_name = "D" * 128
    room = await _room(db, owner)
    await db.commit()
    monkeypatch.setattr(file_routes, "UPLOAD_DIR", tmp_path)

    response = await client.post(
        f"/api/v1/rooms/{room.id}/files/upload",
        files={"file": ("note.txt", b"wave107b", "text/plain")},
        headers=_headers(owner),
    )

    assert response.status_code == 200, response.text
    assert response.json()["file"]["uploaded_by"] == owner.username
