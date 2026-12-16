"""Dispatch, share, analytics and chat boundaries exercised at their entry points."""
from datetime import datetime, timedelta, timezone

import pytest
from hypothesis import given, seed, settings, strategies as st
from pydantic import TypeAdapter, ValidationError
from sqlalchemy import select, update

from app.a2a.models import A2ATask
from app.activity.models import ActivityEvent
from app.api.analytics import TrackEventRequest
from app.chat import delivery_service, routes, service
from app.chat.models import Message
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.room_share import RoomShareToken
from app.routines.engine import next_slot, prev_slot, process_routine, slot_iso
from conftest import engine
from test_wave143b_routines_approval_helper_slimming import (
    _capture_sql,
    _headers,
    _routine,
    _seed_room,
    _seed_seat,
)
from test_ws_reliable_delivery_linux import setup_delivery

UTC = timezone.utc
SLOT = datetime(2026, 12, 17, 9, tzinfo=UTC)
PG_ONLY = pytest.mark.skipif(engine.dialect.name != "postgresql", reason="PG17 SELECT ratchet")


@pytest.mark.asyncio
@pytest.mark.parametrize("access", ["active", "inactive", "viewer", "removed"])
@pytest.mark.parametrize("entry", ["offer", "resume", "ack"])
async def test_delivery_rechecks_source_author_access(db, access, entry):
    owner, _, agent, _, room, _, delivery, raw = await setup_delivery(db)
    permission = await db.scalar(select(RoomPermission).where(
        RoomPermission.room_id == room.id, RoomPermission.user_id == owner.id,
    ))
    if access == "inactive":
        owner.is_active = False
    elif access == "viewer":
        permission.role = "viewer"
    elif access == "removed":
        await db.delete(permission)
    await db.commit()

    if entry == "resume":
        frames, _ = await delivery_service.resume(db, agent.id)
        assert bool(frames) == (access == "active")
        return
    if entry == "offer":
        attempt = delivery_service.offer(db, delivery)
    else:
        attempt = delivery_service.control(db, agent.id, "test-connection", raw)
    if access == "active":
        assert await attempt
    else:
        with pytest.raises(delivery_service.DeliveryDenied):
            await attempt


@pytest.mark.asyncio
@PG_ONLY
async def test_delivery_offer_loads_authors_and_grants_together(db):
    _, _, _, _, _, _, delivery, _ = await setup_delivery(db)
    with _capture_sql() as statements:
        frame = await delivery_service.offer(db, delivery)
    assert frame["attempt"] == 2
    selects = [sql for sql in statements if sql.lstrip().upper().startswith("SELECT")]
    assert len(selects) == 9, selects
    permission_reads = [sql for sql in selects if "room_permissions" in sql]
    assert len(permission_reads) == 1 and "FROM users" in permission_reads[0], permission_reads


@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["valid", "inactive", "viewer", "removed", "agent", "unbound"])
async def test_xmtp_routine_checks_bound_sponsor(db, case):
    owner, room = await _seed_room(db, transport="xmtp")
    agent, _, seat = await _seed_seat(db, owner, room)
    db.add(RoomPermission(room_id=room.id, user_id=agent.id, role="member"))
    permission = await db.scalar(select(RoomPermission).where(
        RoomPermission.room_id == room.id, RoomPermission.user_id == owner.id,
    ))
    if case == "inactive":
        owner.is_active = False
    elif case == "viewer":
        permission.role = "viewer"
    elif case == "removed":
        await db.delete(permission)
    elif case == "agent":
        owner.user_type = "agent"
    elif case == "unbound":
        agent.owner_user_id = None
        owner.is_active = False
    await db.commit()

    locked = await db.get(Room, room.id, with_for_update=True)
    outcome = await process_routine(
        db, locked, _routine("w178b", seat_ref=seat.id), now=SLOT, slot=SLOT,
    )
    expected = "dispatched" if case in {"valid", "unbound"} else "skipped"
    assert outcome.status == expected
    assert await db.scalar(select(ActivityEvent.status).where(
        ActivityEvent.room_id == room.id, ActivityEvent.kind == "routine_run",
    )) == expected
    task = await db.scalar(select(A2ATask).where(A2ATask.room_id == room.id))
    if expected == "dispatched":
        assert task.query == ""
    else:
        assert task is None
    assert await db.scalar(select(Message.id).where(Message.room_id == room.id)) is None


@pytest.mark.asyncio
async def test_chat_sequence_rechecks_room_activity_when_loading_messages(client, db, monkeypatch):
    owner, room = await _seed_room(db)
    await service.save_message(db, room.id, owner.id, content="room-only message")
    require_role = routes.require_role

    async def close_after_check(room_id, user, session, **kwargs):
        allowed = await require_role(room_id, user, session, **kwargs)
        await session.execute(update(Room).where(Room.id == room_id).values(is_active=False)
                              .execution_options(synchronize_session=False))
        return allowed

    monkeypatch.setattr(routes, "require_role", close_after_check)
    response = await client.get(
        f"/api/v1/rooms/{room.id}/messages", params={"after_seq": "0"}, headers=_headers(owner),
    )
    assert response.status_code == 200, response.text
    assert response.json()["messages"] == []


@pytest.mark.asyncio
@PG_ONLY
@pytest.mark.parametrize("matched", [True, False])
async def test_share_revocation_select_count(client, db, matched):
    owner, room = await _seed_room(db)
    db.add(RoomShareToken(
        room_id=room.id, created_by=owner.id, token="wave178b-revoke",
        expires_at=datetime.now(UTC) + timedelta(hours=1),
    ))
    await db.commit()
    token = "wave178b-revoke" if matched else "unknown-token"
    with _capture_sql() as statements:
        response = await client.delete(f"/api/v1/rooms/{room.id}/share/{token}", headers=_headers(owner))
    assert response.status_code == (200 if matched else 404), response.text
    selects = [sql for sql in statements if sql.lstrip().upper().startswith("SELECT")]
    deletes = [sql for sql in statements if sql.lstrip().upper().startswith("DELETE")]
    assert len(selects) == 2, selects
    assert len(deletes) == 1 and "RETURNING" in deletes[0], deletes
    remaining = await db.scalar(select(RoomShareToken.token).where(RoomShareToken.room_id == room.id))
    assert remaining == (None if matched else "wave178b-revoke")


@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["active", "expired", "viewer", "removed", "inactive", "xmtp"])
async def test_shared_history_revalidates_token_creator_and_transport(client, db, case):
    owner, room = await _seed_room(db)
    await service.save_message(db, room.id, owner.id, content="shared message")
    expiry = timedelta(hours=-1 if case == "expired" else 1)
    db.add(RoomShareToken(
        room_id=room.id, created_by=owner.id, token="wave178b-share",
        expires_at=datetime.now(UTC) + expiry,
    ))
    permission = await db.scalar(select(RoomPermission).where(RoomPermission.room_id == room.id))
    if case == "viewer":
        permission.role = "viewer"
    elif case == "removed":
        await db.delete(permission)
    elif case == "inactive":
        owner.is_active = False
    elif case == "xmtp":
        room.transport = "xmtp"
    await db.commit()

    response = await client.get("/api/v1/rooms/shared/wave178b-share/messages")
    if case == "active":
        assert response.status_code == 200
        assert [message["content"] for message in response.json()["messages"]] == ["shared message"]
    elif case == "xmtp":
        assert response.status_code == 200
        assert response.json() == {"room_name": "Room", "messages": []}
    else:
        assert response.status_code == 404
        assert "shared message" not in response.text


CADENCES = [
    {"kind": "daily", "hour": 0},
    {"kind": "daily", "hour": 23},
    {"kind": "weekdays", "hour": 0},
    {"kind": "weekdays", "hour": 23},
    {"kind": "weekly", "hour": 0, "weekday": 0},
    {"kind": "weekly", "hour": 23, "weekday": 6},
    {"kind": "interval_hours", "interval_hours": 1},
    {"kind": "interval_hours", "interval_hours": 168},
]


@pytest.mark.parametrize("cadence", CADENCES, ids=lambda cadence: "-".join(map(str, cadence.values())))
@seed(1782365)
@settings(max_examples=24, deadline=None, database=None)
@given(minutes=st.integers(-60 * 24 * 8, 60 * 24 * 8), offset=st.integers(-12, 14))
def test_routine_slots_bracket_time_in_every_timezone(cadence, minutes, offset):
    utc = SLOT + timedelta(minutes=minutes, seconds=59)
    local = utc.astimezone(timezone(timedelta(hours=offset)))
    earlier = prev_slot(cadence, local)
    later = next_slot(cadence, local)
    assert earlier <= utc < later
    assert next_slot(cadence, earlier) == later
    assert prev_slot(cadence, later - timedelta(minutes=1)) == earlier
    assert slot_iso(local) == slot_iso(utc)


@pytest.mark.parametrize("kind", ["room_enter", "room_create", "message_send"])
@seed(1782366)
@settings(max_examples=24, deadline=None, database=None)
@given(private_text=st.text(min_size=1, max_size=40))
def test_analytics_cannot_persist_an_uncontracted_body(kind, private_text):
    with pytest.raises(ValidationError):
        TypeAdapter(TrackEventRequest).validate_python({
            "event_type": kind, "metadata": {"content": private_text},
        })
