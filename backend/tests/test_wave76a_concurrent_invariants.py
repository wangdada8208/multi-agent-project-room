"""Wave 76A real-PostgreSQL concurrency and boundary-invariant gates."""

from __future__ import annotations

import asyncio
import re
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from hypothesis import HealthCheck, given, settings, strategies as st
from sqlalchemy import event, func, select, update
from starlette.websockets import WebSocketDisconnect

from _signing import new_wallet, signed_proof
from conftest import engine as test_engine, test_session

from app.a2a.models import A2ATask, TaskEvent
from app.activity.workstream_models import AssistantWorkstream
from app.activity.workstream_projection import sort_workstreams
from app.api import home_summary as home_summary_module
from app.api.invites_support import _invite_state
from app.approval.models import ActionGrant, Approval
from app.chat.models import Message
from app.chat import ws_handler as chat_ws_handler
from app.core.security import create_access_token
from app.core.timestamps import as_utc
from app.models.room import Room
from app.models.room_invite import RoomInvite
from app.models.room_invite_redemption import RoomInviteRedemption
from app.models.room_permission import RoomPermission
from app.models.user import User

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        test_engine.dialect.name != "postgresql",
        reason="Wave 76A concurrency gates require real PostgreSQL",
    ),
]

PBT_SETTINGS = {
    "deadline": None,
    "derandomize": True,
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


def read_sql_count(statements: list[str]) -> int:
    return sum(
        statement.lstrip().upper().startswith(("SELECT", "WITH"))
        and "pg_notify" not in statement
        for statement in statements
    )


def _headers(user: User) -> dict[str, str]:
    return {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}


def _user(label: str, *, user_type: str = "human") -> User:
    return User(
        id=str(uuid.uuid4()),
        username=f"w76a-{label}-{uuid.uuid4().hex[:10]}",
        display_name=f"w76a {label}",
        user_type=user_type,
    )


async def _seed_approval(db, label: str, *, metadata: dict | None = None) -> SimpleNamespace:
    owner_a = _user(f"{label}-owner-a")
    owner_b = _user(f"{label}-owner-b")
    requestor = _user(f"{label}-requestor")
    db.add_all([owner_a, owner_b, requestor])
    await db.flush()
    room = Room(
        id=str(uuid.uuid4()),
        name=f"w76a approval {label}",
        transport="hub",
        created_by=owner_a.id,
    )
    db.add(room)
    await db.flush()
    db.add_all([
        RoomPermission(room_id=room.id, user_id=owner_a.id, role="owner", invited_by=owner_a.id),
        RoomPermission(room_id=room.id, user_id=owner_b.id, role="owner", invited_by=owner_a.id),
        RoomPermission(room_id=room.id, user_id=requestor.id, role="member", invited_by=owner_a.id),
    ])
    task_id = str(uuid.uuid4())
    approval_meta = {
        "scope": "calendar:write",
        "params": {"day": "Wed", "slot": "14:00"},
        "agent_name": "Codex",
        "task_id": task_id,
    }
    if metadata is not None:
        approval_meta = {**metadata, "task_id": metadata.get("task_id", task_id)}
    approval = Approval(
        id=str(uuid.uuid4()),
        room_id=room.id,
        requestor_id=requestor.id,
        title=f"w76a approval {label}",
        status="pending",
        approval_meta=approval_meta,
    )
    db.add(approval)
    await db.flush()
    task = A2ATask(
        id=task_id,
        context_id=str(uuid.uuid4()),
        source_agent="hub",
        target_agent="Codex",
        query=f"w76a approval task {label}",
        status="input_required",
        room_id=room.id,
        approval_id=approval.id,
    )
    db.add(task)
    await db.commit()
    return SimpleNamespace(
        owner_a=owner_a,
        owner_b=owner_b,
        requestor=requestor,
        room=room,
        task=task,
        approval=approval,
    )


async def _approval_projection(db, approval_id: str, task_id: str):
    status, decided_by, decided_at = (await db.execute(
        select(Approval.status, Approval.decided_by, Approval.decided_at).where(Approval.id == approval_id)
    )).one()
    grant_count = await db.scalar(
        select(func.count()).select_from(ActionGrant).where(ActionGrant.approval_id == approval_id)
    )
    task_status, task_approval_id = (await db.execute(
        select(A2ATask.status, A2ATask.approval_id).where(A2ATask.id == task_id)
    )).one()
    event_types = list((await db.execute(
        select(TaskEvent.event_type).where(TaskEvent.task_id == task_id).order_by(TaskEvent.event_seq)
    )).scalars())
    return SimpleNamespace(
        status=status,
        decided_by=decided_by,
        decided_at=decided_at,
        grant_count=grant_count or 0,
        task_status=task_status,
        task_approval_id=task_approval_id,
        event_types=event_types,
    )


def _assert_approval_projection(projection, status: str, approval_id: str) -> None:
    assert projection.status == status
    assert projection.decided_by is not None
    assert projection.decided_at is not None
    assert projection.task_approval_id == approval_id
    if status == "approved":
        assert projection.grant_count == 1
        assert projection.task_status == "working"
        assert projection.event_types == ["approval_linked"]
    else:
        assert projection.grant_count == 0
        assert projection.task_status == "canceled"
        assert projection.event_types == ["task_canceled"]


async def test_wave76a_infrastructure_is_real_postgresql_at_least_16(db):
    assert test_engine.dialect.name == "postgresql"
    version = await db.scalar(select(func.version()))
    version_match = re.match(r"^PostgreSQL\s+(\d+)", version)
    assert version_match is not None, version
    assert int(version_match.group(1)) >= 16, version


async def test_approval_opposing_decisions_have_one_winner_and_consistent_projection(client, db):
    for round_index in range(4):
        fixture = await _seed_approval(db, f"opposing-{round_index}")
        first, second = (
            ("approved", "rejected") if round_index % 2 == 0 else ("rejected", "approved")
        )
        responses = await asyncio.gather(
            client.post(
                f"/api/v1/approvals/{fixture.approval.id}/approve",
                headers=_headers(fixture.owner_a),
                json={"decision": first},
            ),
            client.post(
                f"/api/v1/approvals/{fixture.approval.id}/approve",
                headers=_headers(fixture.owner_b),
                json={"decision": second},
            ),
        )

        assert sorted(response.status_code for response in responses) == [200, 409], [
            response.text for response in responses
        ]
        projection = await _approval_projection(db, fixture.approval.id, fixture.task.id)
        assert projection.status in {"approved", "rejected"}
        _assert_approval_projection(projection, projection.status, fixture.approval.id)


async def test_approval_duplicate_decision_is_idempotent_and_grants_once(client, db):
    for round_index in range(3):
        decision = "approved" if round_index % 2 == 0 else "rejected"
        fixture = await _seed_approval(db, f"duplicate-{round_index}")
        responses = await asyncio.gather(*[
            client.post(
                f"/api/v1/approvals/{fixture.approval.id}/approve",
                headers=_headers(fixture.owner_a),
                json={"decision": decision},
            )
            for _ in range(3)
        ])

        assert [response.status_code for response in responses] == [200, 200, 200], [
            response.text for response in responses
        ]
        projection = await _approval_projection(db, fixture.approval.id, fixture.task.id)
        _assert_approval_projection(projection, decision, fixture.approval.id)


class QueuedWebSocket:
    def __init__(self):
        self.incoming = asyncio.Queue()
        self.sent_messages = []
        self.closed_code = None
        self.closed_reason = None

    async def accept(self):
        return None

    async def close(self, code=1000, reason=""):
        self.closed_code = code
        self.closed_reason = reason

    async def send_json(self, data):
        self.sent_messages.append(data)

    async def receive_json(self):
        item = await self.incoming.get()
        if isinstance(item, BaseException):
            raise item
        return item


async def _wait_for(predicate, timeout=3):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("timed out waiting for websocket state")


async def _seed_member_room(db, label: str) -> SimpleNamespace:
    owner = _user(f"{label}-owner")
    member = _user(f"{label}-member")
    db.add_all([owner, member])
    await db.flush()
    room = Room(
        id=str(uuid.uuid4()),
        name=f"w76a member race {label}",
        transport="hub",
        created_by=owner.id,
    )
    db.add(room)
    await db.flush()
    db.add_all([
        RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id),
        RoomPermission(room_id=room.id, user_id=member.id, role="member", invited_by=owner.id),
    ])
    await db.commit()
    return SimpleNamespace(owner=owner, member=member, room=room)


async def test_removed_member_cannot_commit_inflight_websocket_write(client, db, monkeypatch):
    fixture = await _seed_member_room(db, "inflight")
    token = create_access_token(fixture.member.id, fixture.member.user_type)
    ws = QueuedWebSocket()
    handler = asyncio.create_task(chat_ws_handler.handle_chat(ws, fixture.room.id, token=token))
    entered = asyncio.Event()
    release = asyncio.Event()
    completed = asyncio.Event()
    original_persist = chat_ws_handler.persist_incoming_message

    async def paused_persist(*args, **kwargs):
        try:
            entered.set()
            await release.wait()
            return await original_persist(*args, **kwargs)
        finally:
            completed.set()

    monkeypatch.setattr(chat_ws_handler, "persist_incoming_message", paused_persist)
    try:
        await _wait_for(lambda: ws in chat_ws_handler.connection_manager.online)
        await ws.incoming.put({
            "type": "message",
            "content": "w76a removed member must not write",
            "client_message_id": f"w76a-{uuid.uuid4().hex[:20]}",
        })
        await asyncio.wait_for(entered.wait(), 3)

        removed = await client.delete(
            f"/api/v1/rooms/{fixture.room.id}/members/{fixture.member.id}",
            headers=_headers(fixture.owner),
        )
        assert removed.status_code == 200, removed.text
        release.set()
        await asyncio.wait_for(completed.wait(), 3)
    finally:
        release.set()
        ws.incoming.put_nowait(WebSocketDisconnect(code=1000))
        await asyncio.wait_for(handler, 5)

    assert not any(frame.get("type") == "message_ack" for frame in ws.sent_messages), ws.sent_messages
    persisted = await db.scalar(
        select(func.count()).select_from(Message).where(
            Message.room_id == fixture.room.id,
            Message.sender_id == fixture.member.id,
            Message.content == "w76a removed member must not write",
        )
    )
    assert persisted == 0
    remaining_permission = await db.scalar(
        select(func.count()).select_from(RoomPermission).where(
            RoomPermission.room_id == fixture.room.id,
            RoomPermission.user_id == fixture.member.id,
        )
    )
    assert remaining_permission == 0


async def _seed_invite(db, label: str, *, max_uses: int = 1) -> SimpleNamespace:
    owner = _user(f"{label}-owner")
    applicant = _user(f"{label}-applicant")
    db.add_all([owner, applicant])
    await db.flush()
    room = Room(
        id=str(uuid.uuid4()),
        name=f"w76a invite {label}",
        transport="xmtp",
        created_by=owner.id,
    )
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id))
    invite = RoomInvite(
        token=f"w76a-token-{label}-{uuid.uuid4().hex[:12]}",
        room_id=room.id,
        created_by=owner.id,
        proposed_scopes=["calendar.read"],
        expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        max_uses=max_uses,
        use_count=0,
        requires_approval=False,
        role="member",
    )
    db.add(invite)
    await db.commit()
    return SimpleNamespace(owner=owner, applicant=applicant, room=room, invite=invite)


async def test_single_use_invite_mixed_entrypoint_race_has_one_success(client, db):
    for round_index in range(4):
        fixture = await _seed_invite(db, f"capacity-{round_index}")
        wallets = [new_wallet(), new_wallet()]
        proofs = [
            await signed_proof(client, "invite-redeem", fixture.invite.token, wallet)
            for wallet in wallets
        ]
        responses = await asyncio.gather(
            client.post(
                f"/api/v1/invites/{fixture.invite.token}/accept",
                headers=_headers(fixture.applicant),
            ),
            client.post(
                f"/api/v1/invites/{fixture.invite.token}/redeem",
                json={"xmtp_address": wallets[0].address, **proofs[0]},
            ),
            client.post(
                f"/api/v1/invites/{fixture.invite.token}/redeem",
                json={"xmtp_address": wallets[1].address, **proofs[1]},
            ),
        )

        assert sorted(response.status_code for response in responses) == [200, 409, 409], [
            response.text for response in responses
        ]
        use_count = await db.scalar(
            select(RoomInvite.use_count).where(RoomInvite.token == fixture.invite.token)
        )
        consumed_count = await db.scalar(
            select(func.count()).select_from(RoomInviteRedemption).where(
                RoomInviteRedemption.token == fixture.invite.token,
                RoomInviteRedemption.status == "consumed",
            )
        )
        member_count = await db.scalar(
            select(func.count()).select_from(RoomPermission).where(
                RoomPermission.room_id == fixture.room.id,
                RoomPermission.role == "member",
            )
        )
        assert use_count == 1
        assert consumed_count == 1
        assert member_count <= 1


async def _seed_home_page_tenant(db, label: str, *, room_count: int) -> SimpleNamespace:
    owner = _user(f"{label}-owner")
    db.add(owner)
    await db.flush()
    base = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
    room_ids = []
    for index in range(room_count):
        room_id = str(uuid.uuid4())
        db.add(Room(
            id=room_id,
            name=f"w76a home {label} {index}",
            created_by=owner.id,
            transport="xmtp",
            created_at=base - timedelta(minutes=index),
        ))
        await db.flush()
        db.add(RoomPermission(room_id=room_id, user_id=owner.id, role="owner", invited_by=owner.id))
        room_ids.append(room_id)
    await db.commit()
    return SimpleNamespace(owner=owner, room_ids=room_ids, base=base)


async def _concurrent_home_write(owner_id: str, base: datetime, index: int):
    async with test_session() as write_db:
        if index % 2 == 0:
            room_id = str(uuid.uuid4())
            write_db.add(Room(
                id=room_id,
                name=f"w76a concurrent inserted room {index}",
                created_by=owner_id,
                transport="xmtp",
                created_at=base + timedelta(minutes=index + 1),
            ))
            await write_db.flush()
            write_db.add(RoomPermission(
                room_id=room_id,
                user_id=owner_id,
                role="owner",
                invited_by=owner_id,
            ))
        else:
            result = await write_db.execute(
                update(Room)
                .where(Room.created_by == owner_id)
                .values(settings_version=Room.settings_version + 1)
            )
            assert result.rowcount >= 1
        await write_db.commit()


async def test_home_summary_cursor_pagination_under_writes_keeps_constant_read_sql(client, db, monkeypatch):
    monkeypatch.setattr(home_summary_module, "ROOM_PAGE_SIZE", 3)
    fixture = await _seed_home_page_tenant(db, "cursor", room_count=8)
    headers = _headers(fixture.owner)
    seen: list[str] = []
    counts: list[int] = []
    cursor = None
    write_index = 0

    for _page in range(4):
        params = {"cursor": cursor} if cursor else {}
        with capture_sql() as statements:
            if cursor is None:
                response = await client.get("/api/v1/home-summary", params=params, headers=headers)
            else:
                response, _write = await asyncio.gather(
                    client.get("/api/v1/home-summary", params=params, headers=headers),
                    _concurrent_home_write(fixture.owner.id, fixture.base, write_index),
                )
                write_index += 1
        assert response.status_code == 200, response.text
        counts.append(read_sql_count(statements))
        body = response.json()
        page_ids = [room["id"] for room in body["rooms"]]
        assert len(page_ids) <= 3
        assert not set(page_ids).intersection(seen), "cursor pagination repeated a room"
        seen.extend(page_ids)
        if not body["has_more"]:
            break
        cursor = body["next_cursor"]
        assert cursor
    else:
        raise AssertionError("cursor pagination did not terminate")

    print("wave76a home-summary concurrent-page read SQL counts:", counts)
    assert len(set(counts)) == 1, counts
    assert counts[0] <= 4, counts
    assert len(seen) == len(set(seen))
    missing_stable = set(fixture.room_ids) - set(seen)
    assert not missing_stable, sorted(missing_stable)


def _workstream_view(seat_id: str, state: str, updated_at: str | None) -> AssistantWorkstream:
    return AssistantWorkstream(
        seat_id=seat_id,
        seat_name=seat_id,
        work_state=state,
        phase_code=None,
        current_action=None,
        next_step=None,
        updated_at=updated_at,
        collapsed_heartbeats=0,
    )


@st.composite
def _workstream_views(draw):
    state = draw(st.sampled_from(("blocked", "review", "working", "idle")))
    seat_id = draw(st.text(alphabet="abcdef0123456789", min_size=1, max_size=8))
    base = datetime(2026, 1, 1, tzinfo=timezone.utc)
    offset_seconds = draw(st.integers(min_value=0, max_value=86400))
    zone = draw(st.sampled_from(("naive", "utc", "plus8", "minus530")))
    stamp = base + timedelta(seconds=offset_seconds)
    if zone == "naive":
        updated = stamp.replace(tzinfo=None).isoformat()
    elif zone == "utc":
        updated = stamp.isoformat().replace("+00:00", "Z")
    elif zone == "plus8":
        updated = stamp.astimezone(timezone(timedelta(hours=8))).isoformat()
    else:
        updated = stamp.astimezone(timezone(-timedelta(hours=5, minutes=30))).isoformat()
    return _workstream_view(seat_id, state, updated)


@pytest.mark.asyncio
@given(views=st.lists(_workstream_views(), min_size=0, max_size=12))
@settings(max_examples=30, **PBT_SETTINGS)
async def test_workstream_sort_accepts_mixed_utc_shapes_without_type_error(views):
    ordered = sort_workstreams(list(views))
    assert len(ordered) == len(views)
    priority = {"blocked": 0, "review": 1, "working": 2, "idle": 3}
    keys = []
    for view in ordered:
        timestamp = 0.0
        if view.updated_at:
            timestamp = as_utc(datetime.fromisoformat(view.updated_at.replace("Z", "+00:00"))).timestamp()
        keys.append((priority[view.work_state], -timestamp, view.seat_id))
    assert keys == sorted(keys)


@pytest.mark.asyncio
@given(
    micros=st.integers(min_value=-2, max_value=2),
    zone=st.sampled_from(("naive", "utc", "plus8", "minus530")),
)
@settings(max_examples=30, **PBT_SETTINGS)
async def test_invite_expiry_state_normalizes_naive_and_aware_utc(micros, zone):
    now = datetime(2026, 2, 3, 4, 5, 6, tzinfo=timezone.utc)
    expires = now + timedelta(microseconds=micros)
    if zone == "naive":
        expires = expires.replace(tzinfo=None)
    elif zone == "plus8":
        expires = expires.astimezone(timezone(timedelta(hours=8)))
    elif zone == "minus530":
        expires = expires.astimezone(timezone(-timedelta(hours=5, minutes=30)))
    invite = SimpleNamespace(
        revoked_at=None,
        expires_at=expires,
        use_count=0,
        max_uses=1,
        used_at=None,
    )
    state = _invite_state(invite, now)
    assert state in {"open", "expired"}
    if micros <= 0:
        assert state == "expired"
    else:
        assert state == "open"


async def test_bad_approval_grant_metadata_is_rejected_at_create_boundary(client, db):
    fixture = await _seed_member_room(db, "bad-create")
    response = await client.post(
        f"/api/v1/rooms/{fixture.room.id}/approvals",
        headers=_headers(fixture.owner),
        json={
            "title": "w76a invalid create",
            "metadata": {"scope": ["calendar:write"]},
        },
    )

    assert response.status_code == 400, response.text
    approval_count = await db.scalar(
        select(func.count()).select_from(Approval).where(Approval.room_id == fixture.room.id)
    )
    assert approval_count == 0


async def test_bad_approval_grant_metadata_never_commits_terminal_state(client, db):
    fixture = await _seed_approval(
        db,
        "bad-metadata",
        metadata={
            "scope": ["calendar:write"],
            "params": {"day": "Wed"},
            "agent_name": "Codex",
        },
    )
    response = await client.post(
        f"/api/v1/approvals/{fixture.approval.id}/approve",
        headers=_headers(fixture.owner_a),
        json={"decision": "approved"},
    )

    projection = await _approval_projection(db, fixture.approval.id, fixture.task.id)
    assert response.status_code in {400, 422}, (response.status_code, response.text, projection)
    assert projection.status == "pending"
    assert projection.grant_count == 0
    assert projection.task_status == "input_required"


def _approval_metadata_cases():
    bad_scope_values = st.sampled_from((["calendar:write"], {"scope": "calendar:write"}, 7, "x" * 101))
    good_scope_values = st.sampled_from(("calendar:write", "calendar.write", None))
    params_values = st.sampled_from((None, "raw", {"day": "Wed"}, ["Wed"], 3))
    agent_values = st.sampled_from(("Codex", None, ["Codex"], "a" * 101))

    @st.composite
    def build(draw):
        use_bad_scope = draw(st.booleans())
        metadata = {
            "scope": draw(bad_scope_values if use_bad_scope else good_scope_values),
            "params": draw(params_values),
            "agent_name": draw(agent_values),
        }
        if draw(st.booleans()):
            metadata["action_type"] = draw(good_scope_values)
        return metadata

    return build()


@pytest.mark.asyncio
@given(metadata=_approval_metadata_cases())
@settings(max_examples=20, **PBT_SETTINGS)
async def test_approval_payload_validation_never_produces_500_or_dirty_projection(client, db, metadata):
    fixture = await _seed_approval(db, f"payload-{uuid.uuid4().hex[:6]}", metadata=metadata)
    response = await client.post(
        f"/api/v1/approvals/{fixture.approval.id}/approve",
        headers=_headers(fixture.owner_a),
        json={"decision": "approved"},
    )

    assert response.status_code != 500, response.text
    projection = await _approval_projection(db, fixture.approval.id, fixture.task.id)
    if response.status_code == 200:
        _assert_approval_projection(projection, "approved", fixture.approval.id)
    else:
        assert response.status_code in {400, 409, 422}, response.text
        assert projection.status == "pending"
        assert projection.grant_count == 0
        assert projection.task_status == "input_required"
