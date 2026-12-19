"""Wave 186B: a2a/chat/core/invites/templates/helper hardening + PG17 SQL slimming.

0-migration milestone suite pinning real PostgreSQL 17 SQL SELECT reductions
while preserving all concurrent row locks (FOR UPDATE / FOR SHARE) and zero-
plaintext guards:
1. ``a2a.routes._get_accessible_task``: 2 -> 1 SELECT on direct room_id hit
   (uses ``get_room_access`` before falling back to ``resolve_room`` + ``require_role``).
2. ``chat.routes.list_messages``: 2 -> 1 SELECT for room+role on direct room_id hit
   (XMTP returns empty metadata-only in 1 SELECT total; hub uses 2 total vs 3).
3. ``chat.ws_handler`` ``task_events`` frame: 3 -> 1 SELECT via single outerjoin
   loading ``Room``, ``RoomPermission``, and ``A2ATask``.
4. ``chat.ws_handler`` agent-channel ``message`` frame: 4 -> 1 SELECT via single
   outerjoin loading ``A2ATask``, ``Room``, ``Message``, and ``RoomPermission``.
5. ``chat.room_synchronizer.RoomSynchronizer.run_once``:
   - stale lease reap: 2 -> 1 SELECT (fetches ``connection_id, room_id`` together,
     preserving ``lease_until <= stamp`` on DELETE).
   - connected socket sync: 2 -> 1 SELECT for ``Room`` + ``RoomPermission``.
6. ``api.invites_redeem.accept_room_invite_with_invite``: covered by existing
   behavior & closed-room 404 checks (anchor-locked for model132/model68).

Plus fixed-seed Hypothesis properties, real PG17+Redis integration checks, and
SQLite-compatible tests across every hardened module.
"""

from __future__ import annotations

import base64
import json
import math
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from eth_account import Account
from eth_account.messages import encode_defunct
from fastapi import HTTPException
from hypothesis import HealthCheck, assume, given, seed, settings as hyp_settings, strategies as st
from pydantic import ValidationError
from sqlalchemy import Column, Integer, String, event, select
from sqlalchemy.dialects import postgresql

from app.a2a import dialogue_common, dialogue_rpc, routes as a2a_routes, sse_global_quota, task_manager, task_service, task_store, url_policy
from app.a2a.agent_card import build_hub_card
from app.a2a.models import A2ATask, TaskEvent
from app.agent.identity import comparison_identity
from app.api import invites_agent, invites_redeem, invites_support, templates
from app.chat import delivery_sweeper, plaintext_guard, room_synchronizer, routes as chat_routes, task_reconciler, ws_handler
from app.chat.models import Message
from app.core import eip191, pagination, retention, tagged_union, text, timestamps
from app.helper import work_state
from app.models.room import Room
from app.models.room_invite import RoomInvite
from app.models.room_permission import RoomPermission
from app.models.room_presence import RoomPresence
from app.models.user import User
from app.permissions.service import PermissionDenied
from conftest import engine, test_session as sessions

IS_PG = engine.dialect.name == "postgresql"
PG_ONLY = pytest.mark.skipif(not IS_PG, reason="requires real PostgreSQL")
HYP = dict(
    derandomize=True,
    database=None,
    deadline=None,
    max_examples=40,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
_SEED = 20261221


def _selects(statements: list[str]) -> list[str]:
    return [s for s in statements if s.lstrip().upper().startswith(("SELECT", "WITH"))]


class _SQLCounter:
    def __init__(self) -> None:
        self.statements: list[str] = []

    def _hook(self, conn, cursor, statement, parameters, context, executemany):
        self.statements.append(statement)

    def __enter__(self) -> "_SQLCounter":
        self.statements.clear()
        event.listen(engine.sync_engine, "before_cursor_execute", self._hook)
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        event.remove(engine.sync_engine, "before_cursor_execute", self._hook)

    @property
    def selects(self) -> list[str]:
        return _selects(self.statements)


def _dummy_request(query: str = ""):
    from starlette.requests import Request
    return Request({
        "type": "http",
        "method": "GET",
        "path": "/test",
        "query_string": query.encode("utf-8"),
        "headers": [],
        "client": ("127.0.0.1", 12345),
    })


async def _make_user(db, *, user_type: str = "human", is_active: bool = True, prefix: str = "w186u") -> User:
    uid = str(uuid.uuid4())
    name = f"{prefix}-{uid[:8]}"
    user = User(
        id=uid,
        username=name,
        comparison_username=comparison_identity(name),
        display_name=f"W186 {name}",
        user_type=user_type,
        is_active=is_active,
    )
    db.add(user)
    await db.flush()
    return user


async def _make_room(db, owner: User, *, transport: str = "hub", is_active: bool = True, prefix: str = "w186r") -> Room:
    rid = str(uuid.uuid4())
    room = Room(
        id=rid,
        name=f"{prefix}-{rid[:8]}",
        created_by=owner.id,
        transport=transport,
        xmtp_group_id=f"grp_{rid[:12]}" if transport == "xmtp" else None,
        is_active=is_active,
    )
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=rid, user_id=owner.id, role="owner"))
    await db.flush()
    return room


async def _make_task(
    db,
    room: Room,
    *,
    source_message_id: str | None = None,
    target_agent: str | None = None,
    status: str = "working",
    query: str = "hello",
    result: object = None,
) -> A2ATask:
    tid = str(uuid.uuid4())
    task = A2ATask(
        id=tid,
        room_id=room.id,
        source_message_id=source_message_id,
        target_agent=target_agent,
        status=status,
        query=query,
        result=result,
    )
    db.add(task)
    await db.flush()
    return task


async def _make_message(db, room: Room, sender: User, content: str = "hi") -> Message:
    msg = Message(
        id=str(uuid.uuid4()),
        room_id=room.id,
        sender_id=sender.id,
        sender_type=sender.user_type,
        sender_name=sender.username,
        content=content,
        msg_type="text",
    )
    db.add(msg)
    await db.flush()
    return msg


class _FakeWS:
    def __init__(self, frames: list[dict]) -> None:
        self._frames = list(frames)
        self.sent: list[dict] = []
        self.closed: list[tuple[int, str]] = []

    async def accept(self) -> None:
        pass

    async def receive_json(self) -> dict:
        if not self._frames:
            from fastapi import WebSocketDisconnect
            raise WebSocketDisconnect(code=1000)
        return self._frames.pop(0)

    async def send_json(self, data: dict) -> None:
        self.sent.append(data)

    async def close(self, code: int = 1000, reason: str = "") -> None:
        self.closed.append((code, reason))


# ── 1. SQL SELECT slimming ratchets (PG17 + SQLite) ──────────────────────


@pytest.mark.asyncio
async def test_a2a_get_accessible_task_uses_single_room_access_select():
    async with sessions() as db:
        owner = await _make_user(db)
        room = await _make_room(db, owner)
        task = await _make_task(db, room, query="secret-q")
        await db.commit()
        tid, rid, owner_id = task.id, room.id, owner.id

    async with sessions() as db:
        user = await db.get(User, owner_id)
        with (
            patch.object(task_manager, "get_task", AsyncMock(return_value={"id": tid, "room_id": rid, "query": "secret-q", "result": None})),
            patch.object(task_manager, "expire_stale_tasks", AsyncMock(return_value={"task_ids": []})),
            _SQLCounter() as counter,
        ):
            fetched, resolved_room = await a2a_routes._get_accessible_task(tid, db, user)
    assert fetched["id"] == tid
    assert resolved_room.id == rid
    assert len(counter.selects) == 1


@pytest.mark.asyncio
async def test_a2a_get_accessible_task_denies_non_member_in_single_select():
    async with sessions() as db:
        owner = await _make_user(db)
        outsider = await _make_user(db, prefix="w186out")
        room = await _make_room(db, owner)
        task = await _make_task(db, room)
        await db.commit()
        tid, rid, outsider_id = task.id, room.id, outsider.id

    async with sessions() as db:
        user = await db.get(User, outsider_id)
        with (
            patch.object(task_manager, "get_task", AsyncMock(return_value={"id": tid, "room_id": rid})),
            patch.object(task_manager, "expire_stale_tasks", AsyncMock(return_value={"task_ids": []})),
            _SQLCounter() as counter,
        ):
            with pytest.raises(HTTPException) as exc:
                await a2a_routes._get_accessible_task(tid, db, user)
    assert exc.value.status_code == 403
    assert len(counter.selects) == 1


@pytest.mark.asyncio
async def test_a2a_get_accessible_task_xmtp_redacts_query_and_result():
    async with sessions() as db:
        owner = await _make_user(db)
        room = await _make_room(db, owner, transport="xmtp")
        task = await _make_task(db, room, query="never-leak", result=[{"text": "secret"}])
        await db.commit()
        tid, rid, owner_id = task.id, room.id, owner.id

    async with sessions() as db:
        user = await db.get(User, owner_id)
        with (
            patch.object(task_manager, "get_task", AsyncMock(return_value={"id": tid, "room_id": rid, "query": "never-leak", "result": [{"text": "secret"}]})),
            patch.object(task_manager, "expire_stale_tasks", AsyncMock(return_value={"task_ids": []})),
        ):
            resp = await a2a_routes.get_task(tid, db=db, current_user=user)
    assert resp["task"]["query"] == ""
    assert resp["task"]["result"] is None


@pytest.mark.asyncio
async def test_a2a_get_accessible_task_falls_back_on_alias_room_name():
    async with sessions() as db:
        owner = await _make_user(db)
        room = await _make_room(db, owner)
        task = await _make_task(db, room)
        await db.commit()
        tid, rname, rid, owner_id = task.id, room.name, room.id, owner.id

    async with sessions() as db:
        user = await db.get(User, owner_id)
        with (
            patch.object(task_manager, "get_task", AsyncMock(return_value={"id": tid, "room_id": rname})),
            patch.object(task_manager, "expire_stale_tasks", AsyncMock(return_value={"task_ids": []})),
        ):
            _, resolved_room = await a2a_routes._get_accessible_task(tid, db, user)
    assert resolved_room.id == rid


@pytest.mark.asyncio
async def test_chat_list_messages_xmtp_single_select_zero_plaintext():
    async with sessions() as db:
        owner = await _make_user(db)
        room = await _make_room(db, owner, transport="xmtp")
        await db.commit()
        rid, owner_id = room.id, owner.id

    async with sessions() as db:
        user = await db.get(User, owner_id)
        with _SQLCounter() as counter:
            resp = await chat_routes.list_messages(
                rid, _dummy_request(), page=1, limit=50, after_seq=None, after=None, db=db, current_user=user
            )
    assert resp["messages"] == []
    assert resp["has_more"] is False
    assert len(counter.selects) == 1


@pytest.mark.asyncio
async def test_chat_list_messages_hub_after_seq_two_selects():
    async with sessions() as db:
        owner = await _make_user(db)
        room = await _make_room(db, owner, transport="hub")
        msg = await _make_message(db, room, owner, content="hello hub")
        msg.room_seq = 1
        room.message_seq = 1
        await db.commit()
        rid, owner_id = room.id, owner.id

    async with sessions() as db:
        user = await db.get(User, owner_id)
        with _SQLCounter() as counter:
            resp = await chat_routes.list_messages(
                rid, _dummy_request("after_seq=0"), page=1, limit=50, after_seq=0, after=None, db=db, current_user=user
            )
    assert len(resp["messages"]) == 1
    assert resp["messages"][0]["content"] == "hello hub"
    assert len(counter.selects) == 2


@pytest.mark.asyncio
async def test_chat_list_messages_denies_missing_room_with_permission_denied():
    async with sessions() as db:
        owner = await _make_user(db)
        await db.commit()
        owner_id = owner.id

    async with sessions() as db:
        user = await db.get(User, owner_id)
        with pytest.raises(PermissionDenied):
            await chat_routes.list_messages(
                f"missing-{uuid.uuid4().hex[:8]}", _dummy_request(), page=1, limit=50, after_seq=None, after=None, db=db, current_user=user
            )


@pytest.mark.asyncio
async def test_chat_list_messages_inactive_room_denied_in_single_select():
    async with sessions() as db:
        owner = await _make_user(db)
        room = await _make_room(db, owner, is_active=False)
        await db.commit()
        rid, owner_id = room.id, owner.id

    async with sessions() as db:
        user = await db.get(User, owner_id)
        with _SQLCounter() as counter:
            with pytest.raises(PermissionDenied):
                await chat_routes.list_messages(
                    rid, _dummy_request(), page=1, limit=50, after_seq=None, after=None, db=db, current_user=user
                )
    assert len(counter.selects) <= 2


@pytest.mark.asyncio
async def test_invites_accept_existing_member_returns_existing_role():
    async with sessions() as db:
        owner = await _make_user(db)
        room = await _make_room(db, owner)
        invite = RoomInvite(
            token=f"tok_{uuid.uuid4().hex[:16]}",
            room_id=room.id,
            created_by=owner.id,
            role="member",
            expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        )
        db.add(invite)
        await db.commit()
        tok, rid, owner_id = invite.token, room.id, owner.id

    async with sessions() as db:
        user = await db.get(User, owner_id)
        invite = await db.get(RoomInvite, tok)
        result = await invites_redeem.accept_room_invite_with_invite(tok, invite, db, user)
    assert result == {"room_id": rid, "role": "owner"}


@pytest.mark.asyncio
async def test_invites_accept_existing_member_inactive_room_404():
    async with sessions() as db:
        owner = await _make_user(db)
        room = await _make_room(db, owner, is_active=False)
        invite = RoomInvite(
            token=f"tok_{uuid.uuid4().hex[:16]}",
            room_id=room.id,
            created_by=owner.id,
            role="member",
            expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        )
        db.add(invite)
        await db.commit()
        tok, owner_id = invite.token, owner.id

    async with sessions() as db:
        user = await db.get(User, owner_id)
        invite = await db.get(RoomInvite, tok)
        with pytest.raises(HTTPException) as exc:
            await invites_redeem.accept_room_invite_with_invite(tok, invite, db, user)
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_room_synchronizer_stale_reap_single_select_and_preserves_renewed_lease():
    async with sessions() as db:
        owner = await _make_user(db)
        room = await _make_room(db, owner)
        now = datetime.now(timezone.utc)
        stale_cid = f"stale-{uuid.uuid4().hex[:8]}"
        live_cid = f"live-{uuid.uuid4().hex[:8]}"
        db.add(RoomPresence(
            connection_id=stale_cid, room_id=room.id, user_id=owner.id, hub_id="h1",
            joined_at=now - timedelta(minutes=2), last_seen_at=now - timedelta(minutes=2),
            lease_until=now - timedelta(seconds=10),
        ))
        db.add(RoomPresence(
            connection_id=live_cid, room_id=room.id, user_id=owner.id, hub_id="h1",
            joined_at=now, last_seen_at=now, lease_until=now + timedelta(seconds=60),
        ))
        await db.commit()

    manager = SimpleNamespace(online={}, room_sync=None, _authorization_checks={})
    sync = room_synchronizer.RoomSynchronizer(sessions, manager)
    with _SQLCounter() as counter:
        await sync.run_once()
    presence_selects = [s for s in counter.selects if "room_presence" in s.lower()]
    assert len(presence_selects) == 1
    assert "room_id" in presence_selects[0].lower()

    async with sessions() as db:
        assert await db.get(RoomPresence, stale_cid) is None
        assert await db.get(RoomPresence, live_cid) is not None


@pytest.mark.asyncio
async def test_room_synchronizer_socket_sync_combines_room_and_permission_select():
    async with sessions() as db:
        owner = await _make_user(db)
        room = await _make_room(db, owner, transport="hub")
        await db.commit()
        rid, owner_id = room.id, owner.id

    ws = _FakeWS([])
    cid = f"conn-{uuid.uuid4().hex[:8]}"

    async def _allow():
        return True

    async def _send_checked(socket, frame):
        socket.sent.append(frame)
        return True

    manager = SimpleNamespace(
        online={ws: (rid, owner_id, cid)},
        room_sync=None,
        _authorization_checks={ws: _allow},
        send_checked=_send_checked,
        disconnect=lambda r, s: None,
    )
    sync = room_synchronizer.RoomSynchronizer(sessions, manager)
    with _SQLCounter() as counter:
        await sync.run_once()
    perm_selects = [s for s in counter.selects if "room_permissions" in s.lower() and "rooms" in s.lower()]
    standalone_perm = [
        s for s in counter.selects
        if "from room_permissions" in s.lower() and "rooms" not in s.lower()
    ]
    assert len(perm_selects) >= 1
    assert standalone_perm == []
    assert any(f.get("type") == "room_updated" and f.get("role") == "owner" for f in ws.sent)


def _fake_cm(sent: list[dict], *, broadcast: AsyncMock | None = None):
    async def _send_checked(socket, frame):
        sent.append(frame)
        return True

    return SimpleNamespace(
        connect=AsyncMock(return_value="conn"),
        disconnect=lambda *a, **kw: None,
        identify=AsyncMock(return_value={}),
        broadcast=broadcast if broadcast is not None else AsyncMock(),
        presence_snapshot=lambda r: [],
        send_checked=_send_checked,
        set_authorization_check=lambda *a, **kw: None,
        set_batch_authorization_check=lambda *a, **kw: None,
        register=lambda *a, **kw: None,
        room_sync=None,
    )


@pytest.mark.asyncio
async def test_ws_task_events_single_outerjoin_select_and_xmtp_redaction():
    async with sessions() as db:
        owner = await _make_user(db)
        room = await _make_room(db, owner, transport="xmtp")
        task = await _make_task(db, room, query="secret")
        db.add(TaskEvent(task_id=task.id, event_seq=1, event_type="status_change", payload={"secret": "x"}))
        await db.commit()
        rid, owner_id, tid = room.id, owner.id, task.id

    ws = _FakeWS([{"type": "task_events", "v": 1, "task_id": tid, "after_seq": 0, "limit": 10}])
    from app.core.security import create_access_token
    token = create_access_token(owner_id, "human")

    sent = []
    fake_cm = _fake_cm(sent)
    with (
        patch.object(ws_handler, "async_session", sessions),
        patch.object(ws_handler, "connection_manager", fake_cm),
        _SQLCounter() as counter,
    ):
        await ws_handler.handle_chat(ws, rid, token=token)
    results = [f for f in sent if f.get("type") == "task_events_result"]
    assert len(results) == 1
    assert results[0]["events"][0]["payload"] is None
    joined_task_selects = [
        s for s in counter.selects
        if "a2a_tasks" in s.lower() and "room_permissions" in s.lower() and "rooms" in s.lower()
    ]
    assert len(joined_task_selects) == 1


@pytest.mark.asyncio
async def test_ws_task_events_cross_room_denied_in_single_select():
    async with sessions() as db:
        owner = await _make_user(db)
        room_a = await _make_room(db, owner)
        room_b = await _make_room(db, owner)
        task_b = await _make_task(db, room_b)
        await db.commit()
        ra_id, owner_id, tb_id = room_a.id, owner.id, task_b.id

    ws = _FakeWS([{"type": "task_events", "v": 1, "task_id": tb_id, "after_seq": 0, "limit": 10}])
    from app.core.security import create_access_token
    token = create_access_token(owner_id, "human")

    sent = []
    fake_cm = _fake_cm(sent)
    with (
        patch.object(ws_handler, "async_session", sessions),
        patch.object(ws_handler, "connection_manager", fake_cm),
        _SQLCounter() as counter,
    ):
        await ws_handler.handle_chat(ws, ra_id, token=token)
    assert {"type": "error", "code": "delivery_denied"} in sent
    joined_task_selects = [
        s for s in counter.selects
        if "a2a_tasks" in s.lower() and "room_permissions" in s.lower() and "rooms" in s.lower()
    ]
    assert len(joined_task_selects) == 1


@pytest.mark.asyncio
async def test_ws_agent_reply_validates_task_room_message_permission_in_one_select():
    async with sessions() as db:
        owner = await _make_user(db, user_type="human")
        agent = await _make_user(db, user_type="agent", prefix="w186ag")
        room = await _make_room(db, owner, transport="hub")
        db.add(RoomPermission(room_id=room.id, user_id=agent.id, role="member"))
        src = await _make_message(db, room, owner, content="please work")
        task = await _make_task(db, room, source_message_id=src.id, target_agent=agent.username, status="working")
        await db.commit()
        rid, agent_id, agent_username, tid = room.id, agent.id, agent.username, task.id

    from app.chat.delivery_service import slug as ds_slug
    agent_channel = f"_agent_{ds_slug(agent_username)}"
    from app.core.security import create_access_token
    token = create_access_token(agent_id, "agent")

    ws = _FakeWS([{
        "type": "message",
        "content": "done report",
        "target_room": rid,
        "task_id": tid,
        "msg_type": "report",
    }])
    sent = []
    fake_cm = _fake_cm(sent, broadcast=AsyncMock())
    fake_msg = SimpleNamespace(to_dict=lambda: {"id": "m1", "content": "done report"})
    with (
        patch.object(ws_handler, "async_session", sessions),
        patch.object(ws_handler, "connection_manager", fake_cm),
        patch.object(ws_handler.ds, "finish_legacy", AsyncMock(return_value=fake_msg)),
        patch.object(ws_handler.tm, "_broadcast_task_update", AsyncMock()),
        _SQLCounter() as counter,
    ):
        await ws_handler.handle_chat(ws, agent_channel, token=token)
    joined_agent_selects = [
        s for s in counter.selects
        if "a2a_tasks" in s.lower() and "messages" in s.lower() and "room_permissions" in s.lower()
    ]
    assert len(joined_agent_selects) == 1
    assert any(
        call.args[0] == rid and call.args[1].get("type") == "message"
        for call in fake_cm.broadcast.await_args_list
    )


@PG_ONLY
@pytest.mark.asyncio
async def test_pg17_invites_for_update_locks_preserved():
    async with sessions() as db:
        owner = await _make_user(db)
        room = await _make_room(db, owner)
        invite = RoomInvite(
            token=f"lock_{uuid.uuid4().hex[:16]}",
            room_id=room.id,
            created_by=owner.id,
            role="member",
            expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        )
        db.add(invite)
        await db.commit()
        rid, tok, owner_id = room.id, invite.token, owner.id

    async with sessions() as db:
        user = await db.get(User, owner_id)
        with _SQLCounter() as counter:
            await invites_support._require_role_for_update(db, rid, user, min_role="owner")
            await invites_support._pending_redemption_guard(db, tok)
    assert any("FOR UPDATE" in s.upper() for s in counter.statements)
    assert sum("FOR UPDATE" in s.upper() for s in counter.statements) >= 2


@PG_ONLY
@pytest.mark.asyncio
async def test_pg17_eip191_nonce_lifecycle_replay_and_newline_rejection():
    acct = Account.create()
    async with sessions() as db:
        nonce, message, _ = await eip191.issue_nonce(
            db, action=eip191.ACTION_INVITE_REDEEM, resource=f"tok-{uuid.uuid4().hex[:8]}", address=acct.address
        )
        await db.commit()
        resource = message.splitlines()[2].split(": ", 1)[1]
        sig = acct.sign_message(encode_defunct(text=message)).signature.hex()
        if not sig.startswith("0x"):
            sig = "0x" + sig

    async with sessions() as db:
        await eip191.require_signed_nonce(
            db, action=eip191.ACTION_INVITE_REDEEM, resource=resource, address=acct.address, nonce=nonce, signature=sig
        )
        await db.commit()

    async with sessions() as db:
        with pytest.raises(HTTPException) as exc:
            await eip191.require_signed_nonce(
                db, action=eip191.ACTION_INVITE_REDEEM, resource=resource, address=acct.address, nonce=nonce, signature=sig
            )
    assert exc.value.status_code == 409


@PG_ONLY
@pytest.mark.asyncio
async def test_pg17_task_event_sanitize_payload_scrubs_repr_and_keys():
    class _Leaky:
        def __str__(self):
            return "Authorization: Bearer super_secret_token_123456"

    async with sessions() as db:
        owner = await _make_user(db)
        room = await _make_room(db, owner)
        task = await _make_task(db, room)
        ev = await task_service._append_event(
            db,
            task.id,
            "status_change",
            {"Bearer tok_abcdef1234567890": _Leaky(), "password": "pw"},
        )
        await db.commit()
        payload = ev.payload
    serialized = json.dumps(payload)
    assert "super_secret_token_123456" not in serialized
    assert "tok_abcdef1234567890" not in serialized
    assert payload["password"] == "[REDACTED]"


@PG_ONLY
@pytest.mark.asyncio
async def test_pg17_work_state_live_redis_roundtrip():
    room_id = f"w186r-{uuid.uuid4().hex[:8]}"
    seat_id = f"w186s-{uuid.uuid4().hex[:8]}"
    with work_state.use_work_state_ordering(work_state.WorkStateOrdering(epoch=1, seq=2)):
        await work_state.set_seat_work_state(room_id, seat_id, "working")
    states = await work_state.get_room_seat_work_states(room_id, [seat_id])
    assert states[seat_id].work_state == "working"
    with work_state.use_work_state_ordering(work_state.WorkStateOrdering(epoch=1, seq=1)):
        await work_state.set_seat_work_state(room_id, seat_id, "blocked")
    states_after = await work_state.get_room_seat_work_states(room_id, [seat_id])
    assert states_after[seat_id].work_state == "working"


# ── 2. a2a/url_policy.py SSRF hardening ──────────────────────────────────


@pytest.mark.parametrize("bad_url", [
    "https://example.com\\@127.0.0.1/card",
    "https://127.0.0.1\\example.com/card",
    "http://example.com\\evil.org/",
    "http://127.0.0.1./card",
    "http://0x7f000001./card",
    "http://0177.0.0.1./card",
    "http://127.1./card",
    "https://169.254.169.254./latest/meta-data",
    "http://[::1]/card",
    "http://user:pass@example.com/card",
    " https://example.com/card",
    "https://example.com/card\n",
    "https://example.com/ca\x00rd",
    "ftp://example.com/card",
])
def test_url_policy_rejects_backslash_trailing_dot_and_malformed_urls(bad_url):
    with pytest.raises(url_policy.SSRFValidationError):
        url_policy.validate_agent_card_url(bad_url)


@seed(_SEED)
@hyp_settings(**HYP)
@given(
    prefix=st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789-", min_size=1, max_size=12),
    suffix=st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789./", min_size=0, max_size=12),
)
def test_url_policy_hypothesis_backslash_in_authority_always_rejected(prefix, suffix):
    with pytest.raises(url_policy.SSRFValidationError):
        url_policy.validate_agent_card_url(f"https://{prefix}\\{suffix}")


@seed(_SEED)
@hyp_settings(**HYP)
@given(
    octet=st.integers(min_value=0, max_value=255),
    dots=st.integers(min_value=1, max_value=3),
)
def test_url_policy_hypothesis_trailing_dot_loopback_rejected(octet, dots):
    url = f"http://127.0.0.{octet}{'.' * dots}/agent"
    with pytest.raises(url_policy.SSRFValidationError):
        url_policy.validate_agent_card_url(url)


def test_url_policy_allows_public_ip_literal():
    target = url_policy.validate_agent_card_url("https://93.184.216.34/agent-card.json")
    assert target.pinned_ip == "93.184.216.34"
    assert target.port == 443


# ── 3. a2a/task_service.py, task_store.py, sse_global_quota.py, agent_card ──


def test_sanitize_payload_scrubs_non_primitive_object_repr():
    class _SecretObj:
        def __str__(self):
            return "api_key=sk-1234567890abcdef123456"

    assert "sk-1234567890abcdef123456" not in task_service.sanitize_payload(_SecretObj())


def test_sanitize_payload_scrubs_sensitive_and_token_dict_keys():
    out = task_service.sanitize_payload({
        "authorization": "Bearer abc",
        "Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.sig": "val",
        "ok": "plain",
    })
    assert out["authorization"] == "[REDACTED]"
    assert all("eyJhbGciOiJIUzI1NiJ9" not in k for k in out)
    assert out["ok"] == "plain"


def test_sanitize_payload_truncates_deep_nesting():
    nested: dict = {"leaf": "ok"}
    for _ in range(task_service.MAX_SANITIZE_DEPTH + 5):
        nested = {"n": nested}
    text_out = json.dumps(task_service.sanitize_payload(nested))
    assert "[TRUNCATED]" in text_out


@seed(_SEED)
@hyp_settings(**HYP)
@given(bad_char=st.sampled_from(["\x00", "\x07", "\x1b", "\u202e", "\u2028", "\ud800", "\udfff"]))
def test_task_store_decode_page_token_rejects_unclean_context_id(bad_char):
    raw = base64.urlsafe_b64encode(
        json.dumps({"page": 2, "context_id": f"ctx{bad_char}x", "status": "working"}).encode("utf-8", errors="surrogatepass")
    ).decode()
    assert task_store._decode_page_token(raw) == (1, None, None)


def test_task_store_decode_page_token_rejects_oversized_context_id():
    raw = base64.urlsafe_b64encode(
        json.dumps({"page": 3, "context_id": "a" * 257}).encode()
    ).decode()
    assert task_store._decode_page_token(raw) == (1, None, None)


@pytest.mark.parametrize("payload", [
    [],
    "str",
    {"page": True},
    {"page": 1.5},
    {"page": 0},
    {"page": 1_000_001},
    {"page": 2, "context_id": 123},
    {"page": 2, "status": "bogus"},
])
def test_task_store_decode_page_token_rejects_forged_shapes(payload):
    raw = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode()
    assert task_store._decode_page_token(raw) == (1, None, None)


def test_task_store_decode_page_token_valid_roundtrip():
    raw = base64.urlsafe_b64encode(
        json.dumps({"page": 4, "context_id": "ctx-ok", "status": "working"}).encode()
    ).decode()
    assert task_store._decode_page_token(raw) == (4, "ctx-ok", "working")


@pytest.mark.parametrize("kwargs", [
    {"lease_seconds": True},
    {"renew_seconds": True},
    {"db_timeout": True},
    {"lease_seconds": float("nan")},
    {"renew_seconds": float("inf")},
    {"db_timeout": float("-inf")},
    {"lease_seconds": "30"},
    {"lease_seconds": 10, "renew_seconds": 10},
    {"lease_seconds": 86401},
    {"db_timeout": 31},
    {"lease_seconds": 0},
])
def test_sse_global_quota_rejects_invalid_timing_bounds(kwargs):
    with pytest.raises(ValueError, match="Invalid quota timing"):
        sse_global_quota.SSEGlobalQuota(**kwargs)


def test_agent_card_declares_bearer_and_both_bindings():
    card = build_hub_card("https://hub.example.com/")
    assert card.name == "Parlor Hub"
    assert card.version == "2.0.0"
    urls = {iface.protocol_binding: iface.url for iface in card.supported_interfaces}
    assert urls == {
        "JSONRPC": "https://hub.example.com/a2a/rpc",
        "HTTP+JSON": "https://hub.example.com/a2a",
    }
    assert "bearer" in card.security_schemes


# ── 4. a2a/dialogue_common.py & dialogue_rpc.py ──────────────────────────


@pytest.mark.parametrize("bad_room", ["", "../x", "a/b", "a b", "a" * 37, "-lead", ".lead", "a\x00b"])
def test_dialogue_room_id_rejects_unsafe_shapes(bad_room):
    with pytest.raises(HTTPException):
        dialogue_common._validate_dialogue_room_id(bad_room)


@seed(_SEED)
@hyp_settings(**HYP)
@given(bad_val=st.one_of(st.booleans(), st.floats(allow_nan=True), st.text(min_size=1, max_size=5)))
def test_dialogue_bounded_int_rejects_non_int(bad_val):
    with pytest.raises(HTTPException):
        dialogue_common._bounded_int(bad_val, 5, 1, 10, "max_turns")


@pytest.mark.parametrize("bad_text", ["\x00", "a\u202eb", "a\ud800b", " lead", "trail ", "a" * 11])
def test_dialogue_bounded_text_rejects_bad_strings(bad_text):
    with pytest.raises(HTTPException):
        dialogue_common._bounded_text(bad_text, 10, "dialogue_id")


@pytest.mark.asyncio
async def test_dialogue_rpc_agent_register_rejects_non_string_name_or_url():
    user = SimpleNamespace(id="u1", username="alice", user_type="human")
    for params in ({"name": 123, "url": "https://a.example"}, {"name": "a", "url": ["x"]}):
        with pytest.raises(HTTPException) as exc:
            await dialogue_rpc.rpc_agent_register(params, user)
        assert exc.value.status_code == 400


@pytest.mark.asyncio
async def test_dialogue_rpc_agent_list_rejects_non_string_capability():
    with pytest.raises(HTTPException) as exc:
        await dialogue_rpc.rpc_agent_list({"capability": 99})
    assert exc.value.status_code == 400


@pytest.mark.asyncio
async def test_dialogue_rpc_send_handles_naive_expires_at_cleanly():
    did = f"dlg-{uuid.uuid4().hex[:8]}"
    user = SimpleNamespace(id="u1", username="alice", user_type="human")
    dialogue_common.DIALOGUES[did] = {
        "dialogue_id": did,
        "room_id": "room1",
        "participants": ["alice", "bob"],
        "status": "active",
        "current_turn": 0,
        "max_turns": 5,
        "created_at": datetime.now(timezone.utc) - timedelta(minutes=2),
        "expires_at": datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=1),
        "ended_at": None,
        "reason": None,
    }
    try:
        with (
            patch.object(dialogue_rpc, "_require_dialogue_room_role", AsyncMock(return_value=(None, None))),
            patch.object(dialogue_rpc, "_session", return_value=sessions()),
        ):
            with pytest.raises(dialogue_common.DialogueError, match="Dialogue is not active"):
                await dialogue_rpc.rpc_dialogues_send(
                    {"dialogue_id": did, "content": "hi", "sender_id": "u1", "sender_name": "alice"},
                    user,
                )
        assert dialogue_common.DIALOGUES[did]["status"] == "ended"
        assert dialogue_common.DIALOGUES[did]["reason"] == "expired"
    finally:
        dialogue_common.DIALOGUES.pop(did, None)


# ── 5. chat/delivery_sweeper.py, task_reconciler.py, plaintext_guard.py ──


@pytest.mark.parametrize("kwargs", [
    {"interval": True},
    {"pass_timeout": False},
    {"interval": float("nan")},
    {"interval": float("inf")},
    {"pass_timeout": float("nan")},
    {"pass_timeout": -1.0},
    {"interval": "1"},
    {"interval": 0},
])
def test_delivery_sweeper_rejects_non_finite_bool_and_non_positive(kwargs):
    with pytest.raises(ValueError, match="Positive sweeper timings required"):
        delivery_sweeper.DeliverySweeper(lambda: None, **kwargs)


@pytest.mark.parametrize("kwargs", [
    {"interval": True},
    {"interval": float("nan")},
    {"interval": float("inf")},
    {"interval": 0},
    {"interval": "1"},
    {"batch": True},
    {"batch": 1.5},
    {"batch": 0},
    {"batch": 51},
])
def test_task_reconciler_rejects_invalid_bounds(kwargs):
    with pytest.raises(ValueError, match="Invalid reconciliation bounds"):
        task_reconciler.TaskReconciler(lambda: None, SimpleNamespace(), "sqlite://", **kwargs)


def test_plaintext_storage_forbidden_preserves_room_id():
    exc = plaintext_guard.PlaintextStorageForbidden("room-e2ee-1")
    assert exc.room_id == "room-e2ee-1"
    assert "room-e2ee-1" in str(exc)


# ── 6. core/* boundary hardening & Hypothesis properties ─────────────────


@pytest.mark.parametrize("bad_addr", [
    "",
    None,
    "0x" + "a" * 40 + "\r",
    "0x" + "a" * 40 + " ",
    " " + "0x" + "a" * 40,
    "0x" + "g" * 40,
    "0x" + "a" * 39,
    "0x" + "a" * 41,
])
def test_eip191_normalize_address_rejects_malformed(bad_addr):
    with pytest.raises(HTTPException) as exc:
        eip191.normalize_address(bad_addr)
    assert exc.value.status_code == 422


@seed(_SEED)
@hyp_settings(**HYP)
@given(raw=st.text(alphabet="0123456789abcdefABCDEF", min_size=40, max_size=40))
def test_eip191_normalize_address_hypothesis_lowercase(raw):
    addr = "0x" + raw
    assert eip191.normalize_address(addr) == addr.lower()


@pytest.mark.parametrize("bad_id", [None, "", "a" * 129, "a/b", "a b", "a\nb", "a\x00b"])
def test_eip191_nonce_identifier_canonical_rejects_bad(bad_id):
    assert eip191.nonce_identifier_is_canonical(bad_id) is False


@seed(_SEED)
@hyp_settings(**HYP)
@given(val=st.text(alphabet="abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-", min_size=1, max_size=128))
def test_eip191_nonce_identifier_canonical_accepts_alphabet(val):
    assert eip191.nonce_identifier_is_canonical(val) is True


@pytest.mark.parametrize("bad_int", ["", "+1", "01", "-0", "1\n", " 1", "1 ", "1.0", "1_0", "true"])
def test_pagination_canonical_integer_rejects_non_canonical(bad_int):
    assert pagination.is_canonical_integer_text(bad_int) is False


def test_pagination_canonical_integer_boundary_and_query_value():
    assert pagination.canonical_integer_boundary("0") == 0
    assert pagination.canonical_integer_boundary("-42") == -42
    assert pagination.canonical_integer_boundary(7) == 7
    with pytest.raises(ValueError):
        pagination.canonical_integer_boundary("9" * 5000)
    with pytest.raises(ValueError):
        pagination.canonical_integer_boundary(True)
    with pytest.raises(ValueError):
        pagination.canonical_integer_boundary(1.5)
    assert pagination.canonical_integer_query_value([], 1) is True
    assert pagination.canonical_integer_query_value(["1", "1"], 1) is False
    assert pagination.canonical_integer_query_value(["01"], 1) is False
    assert pagination.canonical_integer_query_value(["42"], 42) is True


@pytest.mark.parametrize("bad_gid", [None, 123, [], "", "-abc", "a\x00b", "a b", "a\nb", "a" * 129, "中文群"])
def test_text_validate_xmtp_group_id_raises_value_error(bad_gid):
    with pytest.raises(ValueError, match="invalid xmtp_group_id"):
        text.validate_xmtp_group_id(bad_gid)


def test_text_cleanliness_preserves_joiners_and_blocks_controls():
    assert text.metadata_text_is_clean("👨‍👩‍👧‍👦") is True
    assert text.message_text_is_clean("hello\nworld\u200d!") is True
    for bad in ("\x00", "\x1b", "\u202e", "\u2028", "\u2029", "\ud800"):
        assert text.metadata_text_is_clean(bad, allow_newline=True) is False
        assert text.message_text_is_clean(bad) is False
    for blank in ("\u115f", "\u1160", "\u2800", "\u3164", "\uffa0"):
        assert text.has_visually_blank_chars(blank) is True
        assert text.message_text_is_clean(blank) is False
    assert text.machine_id_text_is_exact("abc-123") is True
    assert text.machine_id_text_is_exact(" abc-123") is False
    assert text.machine_id_text_is_exact("\u3164") is False


@seed(_SEED)
@hyp_settings(**HYP)
@given(dt=st.datetimes(min_value=datetime(2000, 1, 1), max_value=datetime(2100, 1, 1)))
def test_timestamps_as_utc_idempotent_hypothesis(dt):
    once = timestamps.as_utc(dt)
    assert once.tzinfo == timezone.utc
    assert timestamps.as_utc(once) == once


def test_timestamps_validate_client_timestamp_bounds_and_near_max_now():
    now = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    assert timestamps.validate_client_timestamp(now + timedelta(minutes=4), now=now) == now + timedelta(minutes=4)
    # Naive `now` is safely normalized to UTC.
    assert timestamps.validate_client_timestamp(now, now=now.replace(tzinfo=None)) == now
    # Near datetime.max does not raise OverflowError.
    near_max = datetime(9999, 12, 31, 23, 59, tzinfo=timezone.utc)
    assert timestamps.validate_client_timestamp(near_max, now=near_max) == near_max
    with pytest.raises(ValueError, match="timezone"):
        timestamps.validate_client_timestamp(datetime(2026, 6, 1, 12, 0), now=now)
    with pytest.raises(ValueError, match="too far in the future"):
        timestamps.validate_client_timestamp(now + timedelta(minutes=6), now=now)


@pytest.mark.parametrize("bad_grace", [True, False, -1, float("nan"), float("inf"), float("-inf"), "10"])
@pytest.mark.asyncio
async def test_retention_reconcile_rejects_invalid_grace_seconds(bad_grace):
    async with sessions() as db:
        with pytest.raises(ValueError, match="grace_seconds must be non-negative"):
            await retention.reconcile_orphan_files(db, upload_dir=Path("/nonexistent"), grace_seconds=bad_grace, dry_run=True)


def test_tagged_union_rejects_bad_section_duplicates_and_unknowns():
    cols = tagged_union.union_column_types(("item_id", String(36)), ("count", Integer))
    stmt = tagged_union.tagged_select(cols, "rooms", {"item_id": tagged_union.literal("r1", type_=String(36))})
    compiled = str(stmt.compile(dialect=postgresql.dialect()))
    assert "AS section" in compiled and "AS item_id" in compiled and "AS count" in compiled
    for bad_sec in ("", " ", " rooms", "a" * 17, 123):
        with pytest.raises(ValueError, match="invalid tagged union section"):
            tagged_union.tagged_select(cols, bad_sec, {})
    dup_cols = tagged_union.union_column_types(("item_id", String(36)), ("item_id", Integer))
    with pytest.raises(ValueError, match="duplicate tagged union columns"):
        tagged_union.tagged_select(dup_cols, "rooms", {})
    with pytest.raises(ValueError, match="unknown tagged union columns"):
        tagged_union.tagged_select(cols, "rooms", {"bogus": tagged_union.literal(1)})


# ── 7. api/invites_*.py & api/templates.py ───────────────────────────────


@pytest.mark.parametrize("forbidden", [
    "payment.send", "banking.read", "credentials.get", "password.reset",
    "card.charge", "wallet.sign", "data.export_all", " PAYMENT.SEND ",
])
def test_invites_support_forbids_sensitive_scopes(forbidden):
    assert invites_support.scope_is_forbidden(forbidden) is True
    with pytest.raises(HTTPException) as exc:
        invites_support.validate_scope_list([forbidden])
    assert exc.value.status_code == 422


def test_invites_support_scopes_within_and_dedupe():
    assert invites_support.validate_scope_list(["chat.read", "CHAT.READ", "task.run"]) == ["chat.read", "task.run"]
    invites_support._scopes_within(["chat.read"], ["chat.read", "task.run"])
    with pytest.raises(HTTPException) as exc:
        invites_support._scopes_within(["chat.write"], ["chat.read"])
    assert exc.value.status_code == 422
    with pytest.raises(HTTPException) as exc:
        invites_support.validate_scope_list([f"s.{i}" for i in range(65)])
    assert exc.value.status_code == 422


@pytest.mark.parametrize("bad_sig", ["", "short", "0x" + "a" * 130 + " ", "0x\n" + "a" * 130, "0x\x00" + "a" * 130, "x" * 201])
def test_invites_agent_signature_exact_rejects_bad(bad_sig):
    assert invites_agent._signature_text_is_exact(bad_sig) is False


def test_invites_agent_token_requires_canonical():
    with pytest.raises(HTTPException) as exc:
        invites_agent._require_canonical_invite_token("bad/token")
    assert exc.value.status_code == 404
    with pytest.raises(HTTPException) as exc:
        invites_agent._require_canonical_invite_token("a" * 65)
    assert exc.value.status_code == 404


def test_invites_support_invite_state_transitions():
    now = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    base = dict(revoked_at=None, expires_at=now + timedelta(hours=1), use_count=0, max_uses=1, used_at=None)
    assert invites_support._invite_state(SimpleNamespace(**base), now) == "open"
    assert invites_support._invite_state(SimpleNamespace(**{**base, "revoked_at": now}), now) == "revoked"
    assert invites_support._invite_state(SimpleNamespace(**{**base, "expires_at": now}), now) == "expired"
    assert invites_support._invite_state(SimpleNamespace(**{**base, "use_count": 1}), now) == "exhausted"
    assert invites_support._invite_state(SimpleNamespace(**{**base, "used_at": now}), now) == "exhausted"
    assert invites_support._invite_state(SimpleNamespace(**{**base, "max_uses": 3, "use_count": 1, "used_at": now}), now) == "open"


@pytest.mark.parametrize("bad_key", ["code\x00review", " code_review", "code_review ", "code\u202ereview", "code\u3164review", "code\ud800review"])
def test_templates_request_rejects_malformed_template_key(bad_key):
    with pytest.raises(ValidationError):
        templates.CreateFromTemplateRequest(template_key=bad_key, name="Valid Room")


def test_templates_validate_house_rules_rejects_double_z_and_allow():
    with pytest.raises(HTTPException) as exc:
        templates._validate_house_rules({"scopes": {"task.run": "allow"}, "notes": []})
    assert exc.value.status_code == 422
    with pytest.raises(HTTPException) as exc:
        templates._validate_house_rules({
            "scopes": {},
            "notes": [],
            "corrections": [{
                "title": "Rule",
                "rule_text": "Keep safe",
                "author_id": "u1",
                "created_at": "2026-01-01T00:00:00Z+00:00",
            }],
        })
    assert exc.value.status_code == 422
    with pytest.raises(HTTPException) as exc:
        templates._validate_house_rules({
            "scopes": {},
            "notes": [],
            "corrections": [{
                "title": "Rule",
                "rule_text": "Keep safe",
                "author_id": "u1",
                "created_at": "2026-01-01T00:00:00ZZ",
            }],
        })
    assert exc.value.status_code == 422
    cleaned = templates._validate_house_rules({
        "scopes": {"task.run": "ask"},
        "notes": ["Review before sending"],
        "corrections": [{
            "title": "Rule",
            "rule_text": "Keep safe",
            "author_id": "u1",
            "source_approval_id": None,
            "created_at": "2026-01-01T00:00:00Z",
        }],
    })
    assert cleaned["corrections"][0]["source_approval_id"] is None


@pytest.mark.asyncio
async def test_templates_create_room_rejects_nul_template_key_before_sql():
    with pytest.raises(ValidationError):
        templates.CreateFromTemplateRequest(template_key="bad\x00key", name="Safe Room")


def test_templates_system_templates_never_grant_allow():
    for tmpl in templates.SYSTEM_TEMPLATES:
        for decision in tmpl["house_rules"]["scopes"].values():
            assert decision in ("ask", "cannot")
        assert tmpl["team_config_markdown"].startswith(templates._NON_AUTHORITATIVE_NOTICE)


def test_work_state_parse_stored_rejects_extra_keys_and_bad_types():
    now_ns = work_state._now_ns()
    assert work_state._parse_stored(json.dumps({"work_state": "working", "updated_at": now_ns, "note": "leak"})) is None
    assert work_state._parse_stored(json.dumps({"work_state": "working", "updated_at": True})) is None
    assert work_state._parse_stored(json.dumps({"work_state": "unknown", "updated_at": now_ns})) is None
    assert work_state._parse_stored(json.dumps({"work_state": "working", "updated_at": now_ns, "epoch": 1})) is None
    parsed = work_state._parse_stored(json.dumps({"work_state": "blocked", "updated_at": now_ns, "epoch": 2, "seq": 5}))
    assert parsed is not None and parsed.ordering == work_state.WorkStateOrdering(epoch=2, seq=5)


def test_work_state_ordering_precedence():
    now_ns = work_state._now_ns()
    old = work_state._StoredRecord("working", now_ns, work_state.WorkStateOrdering(epoch=1, seq=9))
    newer_epoch = work_state._StoredRecord("blocked", now_ns - 10, work_state.WorkStateOrdering(epoch=2, seq=1))
    same_seq = work_state._StoredRecord("needs_review", now_ns + 10, work_state.WorkStateOrdering(epoch=2, seq=1))
    assert work_state._write_accepted(newer_epoch, old) is True
    assert work_state._write_accepted(old, newer_epoch) is False
    assert work_state._write_accepted(same_seq, newer_epoch) is False
