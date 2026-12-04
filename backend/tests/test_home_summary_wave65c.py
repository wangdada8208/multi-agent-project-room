"""Wave 65C home-summary SQL budget and concurrent cursor-pagination properties."""

from __future__ import annotations

import asyncio
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
import redis
from hypothesis import HealthCheck, given, settings, strategies as st
from sqlalchemy import delete, event, select, update

from conftest import engine as test_engine, test_session as session_factory

from app.a2a.models import A2ATask, TaskEvent
from app.activity.models import ActivityEvent
from app.api import home_summary as home_summary_module
from app.approval.models import Approval
from app.core.security import create_access_token
from app.helper.models import AgentSeat
from app.models.room import Room
from app.models.room_invite import RoomInvite
from app.models.room_invite_redemption import RoomInviteRedemption
from app.models.room_permission import RoomPermission
from app.models.user import User

FIXTURE_PBT_SETTINGS = {
    "deadline": None,
    "suppress_health_check": [HealthCheck.function_scoped_fixture],
}


@contextmanager
def capture_sql():
    statements: list[str] = []

    def capture(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    event.listen(test_engine.sync_engine, "before_cursor_execute", capture)
    try:
        yield statements
    finally:
        event.remove(test_engine.sync_engine, "before_cursor_execute", capture)


def _headers(user: User) -> dict[str, str]:
    return {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}


def _address() -> str:
    return "0x" + uuid.uuid4().hex + uuid.uuid4().hex[:8]


async def _seed_home_budget_account(db, *, label: str, room_count: int):
    """Seed one owner whose rooms all have members, seats, requests, and activity."""
    base = datetime(2026, 11, 20, 12, 0, tzinfo=timezone.utc)
    unique = uuid.uuid4().hex[:8]
    owner = User(
        id=str(uuid.uuid4()),
        username=f"w65c-{label}-owner-{unique}",
        display_name=f"w65c {label} owner",
        user_type="human",
    )
    member = User(
        id=str(uuid.uuid4()),
        username=f"w65c-{label}-member-{unique}",
        display_name=f"w65c {label} member",
        user_type="human",
    )
    applicant = User(
        id=str(uuid.uuid4()),
        username=f"w65c-{label}-applicant-{unique}",
        display_name=f"w65c {label} applicant",
        user_type="human",
    )
    db.add_all([owner, member, applicant])
    await db.flush()

    rooms: list[Room] = []
    seats: list[AgentSeat] = []
    for index in range(room_count):
        transport = "hub" if index % 5 == 0 else "xmtp"
        room = Room(
            id=str(uuid.uuid4()),
            name=f"w65c {label} room {index}",
            description="metadata-only SQL budget fixture",
            created_by=owner.id,
            is_active=True,
            transport=transport,
            xmtp_group_id=None if transport == "hub" else f"w65c-group-{label}-{index}-{unique}",
            created_at=base - timedelta(minutes=index),
        )
        db.add(room)
        rooms.append(room)
        await db.flush()
        db.add_all([
            RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id),
            RoomPermission(room_id=room.id, user_id=member.id, role="member", invited_by=owner.id),
        ])

        agent = User(
            id=str(uuid.uuid4()),
            username=f"w65c-{label}-agent-{index}-{unique}",
            display_name=f"w65c {label} agent {index}",
            user_type="agent",
            owner_user_id=owner.id,
        )
        db.add(agent)
        await db.flush()
        seat = AgentSeat(
            id=str(uuid.uuid4()),
            helper_id=None,
            agent_user_id=agent.id,
            room_id=room.id,
            agent_key=f"manual:{uuid.uuid4()}",
            kind="cloud-agent",
            xmtp_address=_address(),
            group_status="added" if index % 2 == 0 else "pending",
            source="invite",
            created_at=base - timedelta(seconds=index),
        )
        seats.append(seat)
        db.add(seat)

        invite = RoomInvite(
            token=f"w65c-{label}-token-{index}-{uuid.uuid4().hex[:16]}",
            room_id=room.id,
            created_by=owner.id,
            proposed_scopes=["calendar.read"],
            expires_at=base + timedelta(days=2),
            max_uses=8,
            use_count=0,
            requires_approval=True,
            role="member",
            created_at=base - timedelta(seconds=index),
        )
        db.add(invite)
        await db.flush()
        db.add(RoomInviteRedemption(
            id=str(uuid.uuid4()),
            token=invite.token,
            kind="human",
            status="pending",
            redeemer_user_id=applicant.id,
            expires_at=base + timedelta(days=1),
            created_at=base - timedelta(seconds=index),
        ))

        db.add(ActivityEvent(
            id=str(uuid.uuid4()),
            room_id=room.id,
            actor_kind="agent",
            actor_id=agent.id,
            kind="action_finished",
            app="shell",
            status="ok",
            subject_id=f"w65c-subject-{label}-{index}",
            stream_seq=index,
            reported_by="wave65c",
            created_at=base - timedelta(seconds=index),
        ))
        task = A2ATask(
            id=f"w65c-{label}-task-{index}-{unique}",
            context_id=f"w65c-{label}-context-{index}-{unique}",
            source_agent="hub",
            target_agent=agent.id,
            query="TASK_QUERY_SECRET_MUST_NOT_LEAK",
            status="completed",
            room_id=room.id,
            created_at=base - timedelta(minutes=1, seconds=index),
        )
        db.add(task)
        await db.flush()
        db.add(TaskEvent(
            id=f"w65c-{label}-task-event-{index}-{unique}",
            task_id=task.id,
            event_seq=1,
            event_type="task_completed",
            payload={"secret": "TASK_PAYLOAD_SECRET_MUST_NOT_LEAK"},
            created_at=base - timedelta(minutes=1, seconds=index),
        ))
        db.add(Approval(
            id=str(uuid.uuid4()),
            room_id=room.id,
            requestor_id=agent.id,
            title="metadata approval title",
            description="APPROVAL_DESCRIPTION_SECRET_MUST_NOT_LEAK",
            status="pending",
            created_at=base - timedelta(minutes=2, seconds=index),
        ))

    await db.commit()
    return SimpleNamespace(owner=owner, member=member, applicant=applicant, rooms=rooms, seats=seats)


@pytest.mark.asyncio
async def test_home_summary_sql_budget_is_constant_for_1_2_4_8_12_25_rooms(client, db):
    query_counts: dict[int, int] = {}
    for room_count in (1, 2, 4, 8, 12, 25):
        fixture = await _seed_home_budget_account(
            db,
            label=f"budget{room_count}",
            room_count=room_count,
        )
        with capture_sql() as statements:
            response = await client.get("/api/v1/home-summary", headers=_headers(fixture.owner))
        assert response.status_code == 200, response.text
        query_counts[room_count] = len(statements)
        body = response.json()
        room_ids = {room.id for room in fixture.rooms}
        assert {room["id"] for room in body["rooms"]} == room_ids
        assert set(body["room_summaries"]) == room_ids
        for summary in body["room_summaries"].values():
            assert summary["human_member_count"] == 2
            assert summary["seat_count"] == 1
            assert summary["total_seat_count"] == 1
            assert summary["pending_redemption_count"] == 1
            assert len(summary["pending_redemptions"]) == 1
            assert summary["activity_summary"]["count"] >= 1

    print(
        "wave65c home-summary SQL query counts: "
        + " ".join(f"N={count}:{query_counts[count]}" for count in (1, 2, 4, 8, 12, 25))
    )
    assert len(set(query_counts.values())) == 1
    assert query_counts[25] <= 4


async def _seed_cursor_tenant(db, *, stable_count: int, volatile_count: int, ticks: list[int]):
    base = datetime(2026, 11, 21, 12, 0, tzinfo=timezone.utc)
    unique = uuid.uuid4().hex[:8]
    owner = User(
        id=str(uuid.uuid4()),
        username=f"w65c-cursor-owner-{unique}",
        display_name="w65c cursor owner",
        user_type="human",
    )
    db.add(owner)
    await db.flush()

    stable_ids: list[str] = []
    volatile_ids: list[str] = []
    created_at_by_id: dict[str, datetime] = {}
    total = stable_count + volatile_count
    for index in range(total):
        stable = index < stable_count
        room_id = f"w65c-{unique}-{index:02d}"
        created_at = base - timedelta(minutes=ticks[index])
        room = Room(
            id=room_id,
            name=f"w65c cursor room {index}",
            created_by=owner.id,
            is_active=True,
            transport="xmtp",
            created_at=created_at,
        )
        db.add(room)
        await db.flush()
        db.add(RoomPermission(room_id=room_id, user_id=owner.id, role="owner", invited_by=owner.id))
        db.add(Approval(
            id=str(uuid.uuid4()),
            room_id=room_id,
            requestor_id=owner.id,
            title=f"cursor approval {index}",
            status="pending",
            created_at=created_at,
        ))
        if stable:
            stable_ids.append(room_id)
        else:
            volatile_ids.append(room_id)
        created_at_by_id[room_id] = created_at
    await db.commit()
    return SimpleNamespace(
        owner=owner,
        base=base,
        stable_ids=stable_ids,
        volatile_ids=volatile_ids,
        created_at_by_id=created_at_by_id,
    )


_CURSOR_WRITE_KINDS = (
    "create_newer",
    "create_older",
    "create_tie",
    "rename",
    "approve",
    "permission_role",
    "archive",
    "revoke",
    "delete",
)


def _cursor_case():
    op = st.tuples(
        st.sampled_from(_CURSOR_WRITE_KINDS),
        st.integers(min_value=0, max_value=999),
        st.integers(min_value=0, max_value=999),
    )

    @st.composite
    def build(draw):
        stable_count = draw(st.integers(min_value=3, max_value=5))
        volatile_count = draw(st.integers(min_value=1, max_value=3))
        page_size = draw(st.integers(min_value=2, max_value=3))
        total = stable_count + volatile_count
        ticks = draw(st.lists(st.integers(min_value=0, max_value=2), min_size=total, max_size=total))
        operations = draw(st.lists(op, min_size=6, max_size=6))
        return {
            "stable_count": stable_count,
            "volatile_count": volatile_count,
            "page_size": page_size,
            "ticks": ticks,
            "operations": operations,
        }

    return build()


def _plan_cursor_write(
    operation,
    *,
    stable_ids: list[str],
    volatile_available: list[str],
    created_at_by_id: dict[str, datetime],
    base: datetime,
    write_index: int,
):
    kind, target_seed, variant = operation
    if kind in {"archive", "revoke", "delete"} and volatile_available:
        target = volatile_available.pop(target_seed % len(volatile_available))
        return {"kind": kind, "target": target}
    if kind in {"archive", "revoke", "delete"}:
        kind = "rename"
    if kind in {"create_newer", "create_older", "create_tie"}:
        if kind == "create_newer":
            created_at = base + timedelta(minutes=10 + write_index)
        elif kind == "create_older":
            created_at = base - timedelta(days=1, minutes=write_index)
        else:
            tie_target = stable_ids[target_seed % len(stable_ids)]
            created_at = created_at_by_id[tie_target]
        return {"kind": kind, "created_at": created_at, "write_index": write_index}

    target = stable_ids[target_seed % len(stable_ids)]
    planned = {"kind": kind, "target": target}
    if kind == "approve":
        planned["decision"] = "approved" if variant % 2 == 0 else "rejected"
    elif kind == "permission_role":
        planned["role"] = ("owner", "member", "viewer")[variant % 3]
    elif kind == "rename":
        planned["name"] = f"w65c renamed {write_index}"
    return planned


async def _apply_cursor_write(owner_id: str, planned: dict):
    kind = planned["kind"]
    async with session_factory() as write_db:
        if kind in {"create_newer", "create_older", "create_tie"}:
            room_id = str(uuid.uuid4())
            write_db.add(Room(
                id=room_id,
                name=f"w65c concurrent room {planned['write_index']}",
                created_by=owner_id,
                is_active=True,
                transport="xmtp",
                created_at=planned["created_at"],
            ))
            await write_db.flush()
            write_db.add(RoomPermission(
                room_id=room_id,
                user_id=owner_id,
                role="viewer",
                invited_by=owner_id,
            ))
            await write_db.commit()
            return room_id

        target = planned["target"]
        if kind == "rename":
            result = await write_db.execute(
                update(Room).where(Room.id == target).values(name=planned["name"])
            )
            assert result.rowcount == 1
        elif kind == "approve":
            now = datetime.now(timezone.utc)
            result = await write_db.execute(
                update(Approval)
                .where(Approval.room_id == target)
                .values(status=planned["decision"], decided_by=owner_id, decided_at=now)
            )
            assert result.rowcount == 1
        elif kind == "permission_role":
            result = await write_db.execute(
                update(RoomPermission)
                .where(RoomPermission.room_id == target, RoomPermission.user_id == owner_id)
                .values(role=planned["role"])
            )
            assert result.rowcount == 1
        elif kind == "archive":
            result = await write_db.execute(
                update(Room).where(Room.id == target).values(is_active=False)
            )
            assert result.rowcount == 1
        elif kind == "revoke":
            result = await write_db.execute(
                delete(RoomPermission).where(
                    RoomPermission.room_id == target,
                    RoomPermission.user_id == owner_id,
                )
            )
            assert result.rowcount == 1
        elif kind == "delete":
            permission_result = await write_db.execute(
                delete(RoomPermission).where(
                    RoomPermission.room_id == target,
                    RoomPermission.user_id == owner_id,
                )
            )
            assert permission_result.rowcount == 1
            await write_db.execute(delete(Approval).where(Approval.room_id == target))
            room_result = await write_db.execute(delete(Room).where(Room.id == target))
            assert room_result.rowcount == 1
        else:  # pragma: no cover - strategy construction prevents this branch
            raise AssertionError(f"unknown write kind {kind}")
        await write_db.commit()
        return target


def _page_room_ids(body: dict) -> list[str]:
    return [room["id"] for room in body["rooms"]]


@pytest.mark.asyncio
@given(case=_cursor_case())
@settings(max_examples=25, **FIXTURE_PBT_SETTINGS)
async def test_home_summary_cursor_pages_have_no_duplicates_or_missing_stable_rooms_under_concurrent_writes(
    client,
    db,
    monkeypatch,
    case,
):
    if test_engine.dialect.name != "postgresql":
        pytest.skip("Wave 65C concurrency evidence requires real PostgreSQL")

    monkeypatch.setattr(home_summary_module, "ROOM_PAGE_SIZE", case["page_size"])
    fixture = await _seed_cursor_tenant(
        db,
        stable_count=case["stable_count"],
        volatile_count=case["volatile_count"],
        ticks=case["ticks"],
    )
    initial_room_count = case["stable_count"] + case["volatile_count"]
    headers = _headers(fixture.owner)

    first = await client.get("/api/v1/home-summary", headers=headers)
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["has_more"] is True
    assert body["next_cursor"]

    seen_ids: list[str] = []
    seen_set: set[str] = set()
    used_cursors: set[str] = set()
    volatile_available = list(fixture.volatile_ids)
    hidden_volatile_ids: set[str] = set()

    def ingest_page(page_body: dict):
        ids = _page_room_ids(page_body)
        assert len(ids) <= case["page_size"]
        duplicates = seen_set.intersection(ids)
        assert not duplicates, f"duplicate room ids across cursor pages: {sorted(duplicates)}"
        seen_ids.extend(ids)
        seen_set.update(ids)

    ingest_page(body)
    cursor = body["next_cursor"]
    fetch_count = 1
    write_index = 0
    max_fetches = (initial_room_count + len(case["operations"]) + case["page_size"] - 1) // case["page_size"] + 2

    while body["has_more"]:
        assert fetch_count < max_fetches, "cursor pagination did not terminate inside the finite row bound"
        assert cursor and cursor not in used_cursors, "cursor repeated without terminating"
        used_cursors.add(cursor)
        kind, target_seed, variant = case["operations"][write_index % len(case["operations"])]
        planned = _plan_cursor_write(
            (kind, target_seed, variant),
            stable_ids=fixture.stable_ids,
            volatile_available=volatile_available,
            created_at_by_id=fixture.created_at_by_id,
            base=fixture.base,
            write_index=write_index,
        )
        if planned["kind"] in {"archive", "revoke", "delete"}:
            hidden_volatile_ids.add(planned["target"])
        write_index += 1
        fetch_coro = client.get(
            "/api/v1/home-summary",
            params={"cursor": cursor},
            headers=headers,
        )
        write_coro = _apply_cursor_write(fixture.owner.id, planned)
        if variant % 2 == 0:
            fetch_task = asyncio.create_task(fetch_coro)
            write_task = asyncio.create_task(write_coro)
        else:
            write_task = asyncio.create_task(write_coro)
            fetch_task = asyncio.create_task(fetch_coro)
        response, _write_result = await asyncio.gather(fetch_task, write_task)
        assert response.status_code == 200, response.text
        body = response.json()
        ingest_page(body)
        cursor = body["next_cursor"]
        fetch_count += 1

    assert len(seen_ids) == len(set(seen_ids))
    owed_preexisting = (set(fixture.stable_ids) | set(fixture.volatile_ids)) - hidden_volatile_ids
    missing_preexisting = owed_preexisting - seen_set
    assert not missing_preexisting, f"pre-existing visible rooms missing from completed cursor pagination: {sorted(missing_preexisting)}"


@pytest.mark.asyncio
async def test_home_summary_cursor_tie_boundary_is_deterministic(client, db, monkeypatch):
    """A small deterministic ratchet for the tie case Hypothesis explores broadly."""
    monkeypatch.setattr(home_summary_module, "ROOM_PAGE_SIZE", 1)
    ticks = [0, 0, 0, 1]
    fixture = await _seed_cursor_tenant(db, stable_count=3, volatile_count=1, ticks=ticks)
    headers = _headers(fixture.owner)
    expected_ids = sorted(fixture.stable_ids + fixture.volatile_ids)

    seen: list[str] = []
    cursor = None
    for _ in range(6):
        params = {"cursor": cursor} if cursor else {}
        response = await client.get("/api/v1/home-summary", params=params, headers=headers)
        assert response.status_code == 200, response.text
        body = response.json()
        seen.extend(_page_room_ids(body))
        if not body["has_more"]:
            break
        cursor = body["next_cursor"]
        assert cursor

    assert seen == expected_ids
    assert len(seen) == len(set(seen)) == 4


@pytest.mark.asyncio
async def test_wave65c_cursor_fixture_really_uses_postgresql_and_redis(db):
    """Prove the service shape whenever the PostgreSQL evidence suite runs."""
    if test_engine.dialect.name != "postgresql":
        pytest.skip("Wave 65C concurrency evidence requires real PostgreSQL")
    from app.auth import redis_settings

    effective_url = redis_settings.effective_redis_url()
    assert effective_url.rstrip("/").endswith("/15")
    redis_client = redis.Redis.from_url(
        effective_url,
        socket_timeout=1.0,
        socket_connect_timeout=1.0,
        decode_responses=True,
    )
    try:
        assert redis_client.ping() is True
    finally:
        redis_client.close()

    assert (await db.execute(select(1))).scalar_one() == 1
