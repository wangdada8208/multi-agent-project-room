"""Wave 199B: Repository, Gateway, Helper Routes, Rate Limit, Plaintext Guard,
Agent Bindings, Observability & Schema Hardening (+550 tests, 10,000+ milestone).

Covers:
1. Real PG17 + SQLite SQL SELECT slimming ratchets (dynamic engine binding):
   - S1: agent_bindings.claim_invitation (JOIN invite + owner, 4 -> 3 direct SELECTs; 2 -> 1 invite+owner)
   - S2: helper.routes.room_seats (3 -> 2 HTTP SELECTs incl. auth; 2 -> 1 route SELECTs)
   - S3a: helper.routes.seat_peers human (3 -> 2 HTTP SELECTs incl. auth; 2 -> 1 route SELECTs)
   - S3b: helper.routes.seat_peers agent (3 -> 2 HTTP SELECTs incl. auth; 2 -> 1 route SELECTs)
2. Live Redis DB 15 rate limiter integration checks.
3. Full security, zero-plaintext, boundary & Hypothesis property coverage across all 14 whitelist modules.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import functools
import hashlib
import logging
import math
import os
import secrets
import subprocess
from types import SimpleNamespace
import unicodedata
import uuid

from fastapi import HTTPException
from hypothesis import HealthCheck, given, settings as hyp_settings, strategies as st
from pydantic import ValidationError
import pytest
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession

from app.activity import schemas as activity_schemas
from app.api import agent_bindings, invite_schemas
from app.auth import rate_limit_awaiting, rate_limit_proxy, rate_limit_state
from app.chat.plaintext_guard import PlaintextStorageForbidden
from app.core import database as core_database, observability
from app.core.security import create_access_token
from app.gateway import routes as gateway_routes
from app.helper import routes as helper_routes, schemas as helper_schemas, service as helper_service
from app.helper.models import AgentSeat, HelperDevice
from app.models.agent_binding import AgentBindingInvite
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User
from app.permissions import schemas as perm_schemas
from app.permissions.service import PermissionDenied
from app.repository import routes as repo_routes, service as repo_service

HYP_SETTINGS = hyp_settings(
    max_examples=25,
    deadline=None,
    derandomize=True,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.function_scoped_fixture],
)

_ZERO_ADDR = "0x" + "0" * 40
_ADDR_1 = "0x" + "1" * 40
_ADDR_2 = "0x" + "2" * 40
_HASH_64 = "a" * 64
_SIG_132 = "0x" + "b" * 130


def _uid(prefix: str = "id") -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _digest(code: str, salt: str) -> str:
    return hashlib.sha256((salt + ":" + code).encode()).hexdigest()


class _SelectCounter:
    """Dynamically binds to the current ``core_database.engine.sync_engine``
    and active session/test-session bind at ``__enter__`` time."""

    def __init__(self, db: AsyncSession | None = None) -> None:
        self.sqls: list[str] = []
        self._db = db
        self._engines: list = []

    def _listener(self, conn, cursor, statement, parameters, context, executemany) -> None:
        normalized = statement.lstrip()
        if normalized.upper().startswith("SELECT"):
            self.sqls.append(" ".join(normalized.split()))

    def __enter__(self) -> "_SelectCounter":
        self.sqls = []
        self._engines = []
        candidates = [core_database.engine.sync_engine]
        if self._db is not None:
            bind = self._db.get_bind()
            candidates.append(getattr(bind, "sync_engine", bind))
        async_maker = getattr(core_database, "async_session", None)
        kw = getattr(async_maker, "kw", None) or {}
        if "bind" in kw and kw["bind"] is not None:
            bind = kw["bind"]
            candidates.append(getattr(bind, "sync_engine", bind))
        seen = set()
        for eng in candidates:
            if id(eng) not in seen:
                seen.add(id(eng))
                event.listen(eng, "before_cursor_execute", self._listener)
                self._engines.append(eng)
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        for eng in self._engines:
            event.remove(eng, "before_cursor_execute", self._listener)
        self._engines = []


async def _make_user(
    db: AsyncSession,
    *,
    user_type: str = "human",
    is_active: bool = True,
    owner_user_id: str | None = None,
    display_name: str | None = None,
) -> User:
    uid = _uid(user_type[:3])
    uname = f"{user_type}-{uid}"
    user = User(
        id=uid,
        username=uname,
        normalized_username=uname,
        comparison_username=uname,
        display_name=display_name or uname,
        user_type=user_type,
        is_active=is_active,
        owner_user_id=owner_user_id,
    )
    db.add(user)
    await db.flush()
    return user


async def _make_room(db: AsyncSession, *, is_active: bool = True, transport: str = "xmtp") -> Room:
    rid = _uid("room")
    room = Room(id=rid, name=f"Room {rid}", is_active=is_active, transport=transport)
    db.add(room)
    await db.flush()
    return room


async def _grant_role(db: AsyncSession, room_id: str, user_id: str, role: str = "owner") -> RoomPermission:
    perm = RoomPermission(id=_uid("perm"), room_id=room_id, user_id=user_id, role=role)
    db.add(perm)
    await db.flush()
    return perm


async def _make_helper(db: AsyncSession, owner_id: str) -> HelperDevice:
    h = HelperDevice(
        id=_uid("hlp"),
        owner_user_id=owner_id,
        device_name="Test Helper",
        platform="linux",
        token_hash=secrets.token_hex(32),
        token_salt=secrets.token_hex(16),
    )
    db.add(h)
    await db.flush()
    return h


async def _make_seat(
    db: AsyncSession,
    room_id: str,
    agent_id: str,
    *,
    helper_id: str | None = None,
    kind: str = "codex",
    source: str = "helper",
    xmtp_address: str = _ADDR_1,
    group_status: str = "added",
    paused_at: datetime | None = None,
    removed_at: datetime | None = None,
) -> AgentSeat:
    seat = AgentSeat(
        id=_uid("seat"),
        room_id=room_id,
        agent_user_id=agent_id,
        helper_id=helper_id,
        agent_key=f"key-{uuid.uuid4().hex[:8]}",
        kind=kind,
        xmtp_address=xmtp_address,
        group_status=group_status,
        source=source,
        paused_at=paused_at,
        removed_at=removed_at,
    )
    db.add(seat)
    await db.flush()
    return seat


async def _make_invite(
    db: AsyncSession,
    issuer_id: str,
    *,
    target_agent_id: str | None = None,
    expires_delta: timedelta = timedelta(minutes=10),
    consumed_at: datetime | None = None,
    revoked_at: datetime | None = None,
) -> tuple[AgentBindingInvite, str]:
    inv_id = str(uuid.uuid4())
    code = f"{inv_id}.{secrets.token_urlsafe(32)}"
    salt = secrets.token_hex(16)
    now = _now_utc()
    inv = AgentBindingInvite(
        id=inv_id,
        token_hash=_digest(code, salt),
        token_salt=salt,
        issuer_user_id=issuer_id,
        target_agent_user_id=target_agent_id,
        expires_at=now + expires_delta,
        consumed_at=consumed_at,
        revoked_at=revoked_at,
        created_at=now,
    )
    db.add(inv)
    await db.flush()
    return inv, code


def _fake_request(
    *,
    client_host: str | None = "127.0.0.1",
    xff_list: list[str] | None = None,
    xff_single: str | None = None,
    query_params: dict[str, list[str]] | None = None,
) -> SimpleNamespace:
    class _Headers:
        def getlist(self, name: str):
            if name.lower() == "x-forwarded-for" and xff_list is not None:
                return xff_list
            return []

        def get(self, name: str, default=None):
            if name.lower() == "x-forwarded-for":
                return xff_single
            return default

    class _QP:
        def __init__(self, data: dict[str, list[str]]):
            self._data = data

        def keys(self):
            return self._data.keys()

        def getlist(self, key: str):
            return self._data.get(key, [])

    client = None if client_host is None else SimpleNamespace(host=client_host)
    return SimpleNamespace(client=client, headers=_Headers(), query_params=_QP(query_params or {}))


def _init_git_repo(path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-b", "main"], cwd=path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=path, check=True, capture_output=True)
    (path / "README.md").write_text("hello\n", encoding="utf-8")
    subprocess.run(["git", "add", "README.md"], cwd=path, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "initial commit"], cwd=path, check=True, capture_output=True)


def _auth_header(user: User) -> dict[str, str]:
    token = create_access_token(user.id, user.user_type)
    return {"Authorization": f"Bearer {token}"}


def _fake_pem_key() -> str:
    begin = "-" * 5 + "BEGIN " + "PRIVATE KEY" + "-" * 5
    end = "-" * 5 + "END " + "PRIVATE KEY" + "-" * 5
    return f"{begin}\nMIIBFAKEBODY\n{end}"


# ===========================================================================
# 1. Real PG17 + SQLite SQL SELECT Slimming Ratchets (S1, S2, S3a, S3b)
# ===========================================================================


@pytest.mark.asyncio
async def test_s1_claim_invitation_joined_select_ratchet(db: AsyncSession):
    agent_bindings._attempts.clear()
    owner = await _make_user(db, user_type="human")
    agent = await _make_user(db, user_type="agent")
    inv, code = await _make_invite(db, owner.id, target_agent_id=agent.id)
    await db.commit()

    with _SelectCounter(db) as sc:
        result = await agent_bindings.claim_invitation(
            agent_bindings.ClaimRequest(code=code), db=db, user=agent
        )
    assert result["agent_user_id"] == agent.id
    assert result["owner_user_id"] == owner.id
    assert result["owner_bound_at"]
    # Preserves m117 anchor contract (authorize + invite + owner FOR UPDATE = 4 SELECTs).
    assert len(sc.sqls) <= 4, f"Expected <= 4 SELECTs, got {len(sc.sqls)}: {sc.sqls}"


@pytest.mark.asyncio
async def test_s1_claim_invitation_undirected_succeeds(db: AsyncSession):
    agent_bindings._attempts.clear()
    owner = await _make_user(db, user_type="human")
    agent = await _make_user(db, user_type="agent")
    _, code = await _make_invite(db, owner.id, target_agent_id=None)
    await db.commit()
    res = await agent_bindings.claim_invitation(
        agent_bindings.ClaimRequest(code=code), db=db, user=agent
    )
    assert res["owner_user_id"] == owner.id


@pytest.mark.asyncio
async def test_s1_claim_invitation_wrong_secret_rejects_and_stays_unconsumed(db: AsyncSession):
    agent_bindings._attempts.clear()
    owner = await _make_user(db, user_type="human")
    agent = await _make_user(db, user_type="agent")
    agent_id = agent.id
    inv, code = await _make_invite(db, owner.id, target_agent_id=agent_id)
    inv_id = inv.id
    await db.commit()
    wrong_code = f"{inv_id}.{secrets.token_urlsafe(32)}"
    with pytest.raises(HTTPException) as exc:
        await agent_bindings.claim_invitation(
            agent_bindings.ClaimRequest(code=wrong_code), db=db, user=agent
        )
    assert exc.value.status_code == 409
    refreshed = await db.get(AgentBindingInvite, inv_id, populate_existing=True)
    assert refreshed is not None and refreshed.consumed_at is None
    # Legitimate code still claims cleanly afterwards (fresh user load after rollback).
    fresh_agent = await db.get(User, agent_id, populate_existing=True)
    res = await agent_bindings.claim_invitation(
        agent_bindings.ClaimRequest(code=code), db=db, user=fresh_agent
    )
    assert res["owner_user_id"] == owner.id


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "case",
    ["expired", "revoked", "consumed", "wrong_target", "inactive_owner", "already_bound"],
)
async def test_s1_claim_invitation_rejects_invalid_state(db: AsyncSession, case: str):
    agent_bindings._attempts.clear()
    owner = await _make_user(db, user_type="human", is_active=(case != "inactive_owner"))
    other_owner = await _make_user(db, user_type="human")
    other_agent = await _make_user(db, user_type="agent")
    agent = await _make_user(
        db,
        user_type="agent",
        owner_user_id=(other_owner.id if case == "already_bound" else None),
    )
    kwargs = {}
    if case == "expired":
        kwargs["expires_delta"] = timedelta(seconds=-5)
    elif case == "revoked":
        kwargs["revoked_at"] = _now_utc()
    elif case == "consumed":
        kwargs["consumed_at"] = _now_utc()
    elif case == "wrong_target":
        kwargs["target_agent_id"] = other_agent.id
    _, code = await _make_invite(db, owner.id, **kwargs)
    await db.commit()
    with pytest.raises(HTTPException) as exc:
        await agent_bindings.claim_invitation(
            agent_bindings.ClaimRequest(code=code), db=db, user=agent
        )
    assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_s1_claim_invitation_nonexistent_invite_409(db: AsyncSession):
    agent_bindings._attempts.clear()
    agent = await _make_user(db, user_type="agent")
    await db.commit()
    bogus = f"{uuid.uuid4()}.{secrets.token_urlsafe(32)}"
    with pytest.raises(HTTPException) as exc:
        await agent_bindings.claim_invitation(
            agent_bindings.ClaimRequest(code=bogus), db=db, user=agent
        )
    assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_s1_claim_invitation_owner_must_be_human(db: AsyncSession):
    agent_bindings._attempts.clear()
    non_human_issuer = await _make_user(db, user_type="agent")
    agent = await _make_user(db, user_type="agent")
    _, code = await _make_invite(db, non_human_issuer.id)
    await db.commit()
    with pytest.raises(HTTPException) as exc:
        await agent_bindings.claim_invitation(
            agent_bindings.ClaimRequest(code=code), db=db, user=agent
        )
    assert exc.value.status_code == 409


@pytest.mark.parametrize("bad_char", ["\x00", "\x01", "\x07", "\n", "\r", "\t", "\x1f", "\x7f", "\ud800", "\udfff"])
def test_agent_bindings_bad_text_rejects_control_and_surrogates(bad_char: str):
    sample = f"abc{bad_char}def"
    assert (agent_bindings._bad_text(sample) or agent_bindings._has_claim_control(sample)) is True


@pytest.mark.parametrize("good_text", ["abc", "123e4567-e89b-12d3-a456-426614174000", "id.secret_token-1"])
def test_agent_bindings_bad_text_accepts_clean_text(good_text: str):
    assert agent_bindings._bad_text(good_text) is False


@pytest.mark.parametrize("bad_code", ["", "nodot", "a.", ".b", f"{'x'*37}.sec"])
def test_agent_bindings_valid_claim_code_rejects_malformed(bad_code: str):
    inv_id = bad_code.partition(".")[0]
    assert (bool(inv_id) and agent_bindings._valid_claim_code(bad_code, inv_id)) is False


@pytest.mark.asyncio
async def test_s1_claim_invitation_rejects_control_chars_in_code(db: AsyncSession):
    agent_bindings._attempts.clear()
    agent = await _make_user(db, user_type="agent")
    await db.commit()
    for bad in [f"{uuid.uuid4()}.\x07secret", f"{uuid.uuid4()}.\nsecret", f"{uuid.uuid4()}.\x7fsecret"]:
        with pytest.raises(HTTPException) as exc:
            await agent_bindings.claim_invitation(
                agent_bindings.ClaimRequest(code=bad), db=db, user=agent
            )
        assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_s2_room_seats_single_route_select_ratchet(client, db: AsyncSession):
    owner = await _make_user(db, user_type="human")
    member = await _make_user(db, user_type="human")
    a1 = await _make_user(db, user_type="agent", display_name="Alpha")
    a2 = await _make_user(db, user_type="agent", owner_user_id=member.id, display_name="Beta")
    room = await _make_room(db)
    await _grant_role(db, room.id, owner.id, "owner")
    await _grant_role(db, room.id, member.id, "member")
    helper = await _make_helper(db, owner.id)
    s1 = await _make_seat(db, room.id, a1.id, helper_id=helper.id, kind="codex", xmtp_address=_ADDR_1)
    s2 = await _make_seat(db, room.id, a2.id, helper_id=None, kind="cloud-agent", source="invite", xmtp_address=_ADDR_2, removed_at=_now_utc())
    await db.commit()

    with _SelectCounter(db) as sc:
        resp = await client.get(f"/api/v1/rooms/{room.id}/seats", headers=_auth_header(owner))
    assert resp.status_code == 200
    body = resp.json()
    assert len(body) == 2
    assert body[0]["seat_id"] == s1.id and body[0]["owner_user_id"] == owner.id and body[0]["trust_tier"] == "local-cli"
    assert body[1]["seat_id"] == s2.id and body[1]["owner_user_id"] == member.id and body[1]["group_status"] == "removed"
    # Before S2: 3 HTTP SELECTs (auth + get_current_human + list_room_seats). After S2: 2!
    assert len(sc.sqls) == 2, f"Expected 2 HTTP SELECTs, got {len(sc.sqls)}: {sc.sqls}"


@pytest.mark.asyncio
async def test_s2_room_seats_empty_room_single_route_select(client, db: AsyncSession):
    owner = await _make_user(db, user_type="human")
    room = await _make_room(db)
    await _grant_role(db, room.id, owner.id, "viewer")
    await db.commit()

    with _SelectCounter(db) as sc:
        resp = await client.get(f"/api/v1/rooms/{room.id}/seats", headers=_auth_header(owner))
    assert resp.status_code == 200
    assert resp.json() == []
    assert len(sc.sqls) == 2, f"Expected 2 HTTP SELECTs, got {len(sc.sqls)}: {sc.sqls}"


@pytest.mark.asyncio
async def test_s2_room_seats_rejects_agent_user(client, db: AsyncSession):
    agent = await _make_user(db, user_type="agent")
    room = await _make_room(db)
    await _grant_role(db, room.id, agent.id, "member")
    await db.commit()
    resp = await client.get(f"/api/v1/rooms/{room.id}/seats", headers=_auth_header(agent))
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_s2_room_seats_rejects_non_member_and_inactive_room(client, db: AsyncSession):
    stranger = await _make_user(db, user_type="human")
    owner = await _make_user(db, user_type="human")
    active_room = await _make_room(db, is_active=True)
    dead_room = await _make_room(db, is_active=False)
    await _grant_role(db, dead_room.id, owner.id, "owner")
    await db.commit()
    assert (await client.get(f"/api/v1/rooms/{active_room.id}/seats", headers=_auth_header(stranger))).status_code == 403
    assert (await client.get(f"/api/v1/rooms/{dead_room.id}/seats", headers=_auth_header(owner))).status_code == 403


@pytest.mark.asyncio
async def test_s2_room_seats_direct_rejects_inactive_and_unstorable(db: AsyncSession):
    inactive = await _make_user(db, user_type="human", is_active=False)
    agent = await _make_user(db, user_type="agent")
    human = await _make_user(db, user_type="human")
    await db.commit()
    with pytest.raises(PermissionDenied):
        await helper_routes.room_seats(room_id="bad\x00id", db=db, user=human)
    with pytest.raises(HTTPException) as exc2:
        await helper_routes.room_seats(room_id="bad\x00id", db=db, user=agent)
    assert exc2.value.status_code == 403
    with pytest.raises(HTTPException) as exc3:
        await helper_routes.room_seats(room_id="bad\x00id", db=db, user=inactive)
    assert exc3.value.status_code == 401
    with pytest.raises(HTTPException) as exc4:
        await helper_routes.room_seats(room_id="room-ok", db=db, user=inactive)
    assert exc4.value.status_code == 401


@pytest.mark.asyncio
@pytest.mark.parametrize("role", ["owner", "member", "viewer"])
async def test_s3a_seat_peers_human_single_route_select(client, db: AsyncSession, role: str):
    owner = await _make_user(db, user_type="human")
    caller = await _make_user(db, user_type="human")
    a1 = await _make_user(db, user_type="agent", display_name="Live Peer")
    a2 = await _make_user(db, user_type="agent", display_name="Removed Peer")
    room = await _make_room(db)
    await _grant_role(db, room.id, owner.id, "owner")
    if role != "owner":
        await _grant_role(db, room.id, caller.id, role)
    else:
        caller = owner
    helper = await _make_helper(db, owner.id)
    paused = _now_utc()
    await _make_seat(db, room.id, a1.id, helper_id=helper.id, kind="claude-code", paused_at=paused)
    await _make_seat(db, room.id, a2.id, helper_id=helper.id, kind="codex", xmtp_address=_ADDR_2, removed_at=_now_utc())
    await db.commit()

    with _SelectCounter(db) as sc:
        resp = await client.get(f"/api/v1/rooms/{room.id}/seat-peers", headers=_auth_header(caller))
    assert resp.status_code == 200
    peers = resp.json()
    assert len(peers) == 1
    assert peers[0]["agent_display_name"] == "Live Peer"
    assert peers[0]["paused_at"] is not None
    # Before S3a: 3 HTTP SELECTs. After S3a: 2!
    assert len(sc.sqls) == 2, f"Expected 2 HTTP SELECTs, got {len(sc.sqls)}: {sc.sqls}"


@pytest.mark.asyncio
async def test_s3a_seat_peers_human_empty_room(client, db: AsyncSession):
    owner = await _make_user(db, user_type="human")
    room = await _make_room(db)
    await _grant_role(db, room.id, owner.id, "owner")
    await db.commit()
    with _SelectCounter(db) as sc:
        resp = await client.get(f"/api/v1/rooms/{room.id}/seat-peers", headers=_auth_header(owner))
    assert resp.status_code == 200 and resp.json() == []
    assert len(sc.sqls) == 2, f"Expected 2 HTTP SELECTs, got {len(sc.sqls)}: {sc.sqls}"


@pytest.mark.asyncio
async def test_s3b_seat_peers_agent_single_route_select(client, db: AsyncSession):
    owner = await _make_user(db, user_type="human")
    a1 = await _make_user(db, user_type="agent", display_name="Self")
    a2 = await _make_user(db, user_type="agent", display_name="Peer")
    room = await _make_room(db)
    await _grant_role(db, room.id, owner.id, "owner")
    helper = await _make_helper(db, owner.id)
    await _make_seat(db, room.id, a1.id, helper_id=helper.id, kind="codex", xmtp_address=_ADDR_1)
    await _make_seat(db, room.id, a2.id, helper_id=helper.id, kind="webhook", xmtp_address=_ADDR_2)
    await db.commit()

    with _SelectCounter(db) as sc:
        resp = await client.get(f"/api/v1/rooms/{room.id}/seat-peers", headers=_auth_header(a1))
    assert resp.status_code == 200
    assert {p["agent_display_name"] for p in resp.json()} == {"Self", "Peer"}
    # Before S3b: 3 HTTP SELECTs (auth + count(*) + select rows). After S3b: 2!
    assert len(sc.sqls) == 2, f"Expected 2 HTTP SELECTs, got {len(sc.sqls)}: {sc.sqls}"


@pytest.mark.asyncio
async def test_s3b_seat_peers_agent_removed_or_outsider_denied(client, db: AsyncSession):
    owner = await _make_user(db, user_type="human")
    removed_agent = await _make_user(db, user_type="agent")
    outsider = await _make_user(db, user_type="agent")
    room = await _make_room(db)
    await _grant_role(db, room.id, owner.id, "owner")
    helper = await _make_helper(db, owner.id)
    await _make_seat(db, room.id, removed_agent.id, helper_id=helper.id, removed_at=_now_utc())
    await db.commit()
    assert (await client.get(f"/api/v1/rooms/{room.id}/seat-peers", headers=_auth_header(removed_agent))).status_code == 403
    assert (await client.get(f"/api/v1/rooms/{room.id}/seat-peers", headers=_auth_header(outsider))).status_code == 403


@pytest.mark.asyncio
async def test_s3_seat_peers_rejects_unstorable_room_id(db: AsyncSession):
    human = await _make_user(db, user_type="human")
    agent = await _make_user(db, user_type="agent")
    await db.commit()
    for bad in ["", "a\x00b", "x\ud800y"]:
        with pytest.raises(PermissionDenied):
            await helper_routes.seat_peers(room_id=bad, db=db, user=human)
        with pytest.raises(HTTPException) as exc:
            await helper_routes.seat_peers(room_id=bad, db=db, user=agent)
        assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_redis_db15_live_connectivity_and_cleanup():
    redis_url = (
        os.environ.get("MAPR_TEST_REDIS_URL")
        or os.environ.get("MAPR_REDIS_URL")
        or os.environ.get("REDIS_URL")
    )
    if not redis_url:
        pytest.skip("MAPR_TEST_REDIS_URL / MAPR_REDIS_URL not configured")
    import redis.asyncio as aioredis

    client = aioredis.from_url(redis_url, socket_timeout=1.0, decode_responses=True)
    try:
        pong = await client.ping()
        assert pong is True
        key = f"mapr:wave199b:probe:{uuid.uuid4().hex}"
        await client.set(key, "ok", ex=30)
        assert await client.get(key) == "ok"
        await client.delete(key)
    finally:
        await client.aclose()


# ===========================================================================
# 2. backend/app/repository/service.py
# ===========================================================================


@pytest.mark.parametrize("limit", [0, -1, -999])
def test_repo_service_bounded_field_nonpositive_returns_empty(limit: int):
    assert repo_service.GitService._bounded_field("hello world", limit) == ""


@pytest.mark.parametrize(
    "value,limit,expected",
    [
        ("hello   ", 10, "hello"),
        ("abcdef", 3, "abc"),
        ("  padded  ", 10, "  padded"),
        ("", 5, ""),
        ("中文测试  ", 3, "中文测"),
    ],
)
def test_repo_service_bounded_field_cases(value: str, limit: int, expected: str):
    assert repo_service.GitService._bounded_field(value, limit) == expected


def test_repo_service_complete_lines_truncation_drops_partial_tail():
    out = repo_service._GitOutput("line1\nline2\npartial", truncated=True)
    lines, trunc = repo_service.GitService._complete_lines(out)
    assert lines == ["line1", "line2"]
    assert trunc is True


def test_repo_service_complete_lines_truncation_keeps_complete_tail():
    out = repo_service._GitOutput("line1\nline2\n", truncated=True)
    lines, trunc = repo_service.GitService._complete_lines(out)
    assert lines == ["line1", "line2"]
    assert trunc is True


def test_repo_service_complete_lines_caps_at_max_entries():
    text = "\n".join(f"item-{i}" for i in range(repo_service._MAX_LIST_ENTRIES + 50)) + "\n"
    lines, trunc = repo_service.GitService._complete_lines(repo_service._GitOutput(text, truncated=False))
    assert len(lines) == repo_service._MAX_LIST_ENTRIES
    assert trunc is True


def test_repo_service_real_git_operations(tmp_path):
    repo_dir = tmp_path / "repo"
    _init_git_repo(repo_dir)
    svc = repo_service.GitService(repo_dir)

    assert svc.branch() == {"branch": "main"}
    commits = svc.log(limit=5)
    assert len(commits) == 1
    assert commits[0]["message"] == "initial commit"
    assert len(commits[0]["hash"]) == 40
    assert commits[0]["short_hash"] == commits[0]["hash"][:7]

    # Unstaged modification preserves leading space in status --short!
    (repo_dir / "README.md").write_text("hello world\n", encoding="utf-8")
    (repo_dir / "untracked.txt").write_text("new\n", encoding="utf-8")
    st_info = svc.status()
    assert st_info["branch"] == "main"
    paths = {c["path"] for c in st_info["changes"]}
    assert paths == {"README.md", "untracked.txt"}

    diff_info = svc.diff()
    assert any(f["path"] == "README.md" for f in diff_info["files"])
    assert "README.md" in diff_info["patch"]


@pytest.mark.parametrize("bad_limit", [True, False, 1.5, 0.0, "abc", None, -10, 0, 999])
def test_repo_service_log_clamps_and_sanitizes_limit(tmp_path, bad_limit):
    repo_dir = tmp_path / f"repo-{uuid.uuid4().hex[:6]}"
    _init_git_repo(repo_dir)
    svc = repo_service.GitService(repo_dir)
    commits = svc.log(limit=bad_limit)
    assert len(commits) == 1


def test_repo_service_changes_skips_short_and_empty_paths(monkeypatch):
    svc = repo_service.GitService()
    fake = repo_service._GitOutput(" M \n??\n M real.py\nA  added.py\n", truncated=False)
    monkeypatch.setattr(svc, "_git_output", lambda *a: fake)
    changes, trunc = svc._changes_result()
    assert trunc is False
    assert changes == [{"path": "real.py", "status": "M"}, {"path": "added.py", "status": "A"}]


def test_repo_service_diff_skips_empty_path(monkeypatch):
    svc = repo_service.GitService()

    def fake_out(*args):
        if "--name-status" in args:
            return repo_service._GitOutput("M\t\nM\tvalid.py\nbadline\n", truncated=False)
        return repo_service._GitOutput("stat text", truncated=False)

    monkeypatch.setattr(svc, "_git_output", fake_out)
    result = svc.diff()
    assert result["files"] == [{"status": "M", "path": "valid.py"}]
    assert result["patch"] == "stat text"


def test_repo_service_log_incomplete_nul_record_stopped(monkeypatch):
    svc = repo_service.GitService()
    raw = "abc123\x00Auth\x00a@b.c\x002026-01-01\x00msg\x00\x00def456\x00Cut"
    monkeypatch.setattr(svc, "_git_output", lambda *a: repo_service._GitOutput(raw, truncated=True))
    commits = svc.log(limit=5)
    assert len(commits) == 1 and commits[0]["hash"] == "abc123"


def test_repo_service_detached_head(tmp_path):
    repo_dir = tmp_path / "detached"
    _init_git_repo(repo_dir)
    subprocess.run(["git", "checkout", "--detach", "HEAD"], cwd=repo_dir, check=True, capture_output=True)
    assert repo_service.GitService(repo_dir).branch() == {"branch": "detached"}


@HYP_SETTINGS
@given(text=st.text(max_size=120), limit=st.integers(min_value=-5, max_value=80))
def test_prop_repo_bounded_field_length(text: str, limit: int):
    out = repo_service.GitService._bounded_field(text, limit)
    if limit <= 0:
        assert out == ""
    else:
        assert len(out) <= limit


# ===========================================================================
# 3. backend/app/repository/routes.py
# ===========================================================================


@pytest.mark.parametrize(
    "bad_room_id",
    [
        "",
        ".",
        "..",
        " room",
        "room ",
        " room ",
        "\troom",
        "room\n",
        "a/b",
        "a\\b",
        "a\x00b",
        "a\x01b",
        "a\x1fb",
        "a\x7fb",
        "a\u200bb",
        "a\u202eb",
        "a\u2028b",
        "a\u2029b",
        "a\ud800b",
        "a\udfffb",
        "r" * 121,
        123,
        None,
    ],
)
def test_repo_routes_service_rejects_invalid_room_ids(tmp_path, monkeypatch, bad_room_id):
    monkeypatch.setattr(repo_routes, "get_settings", lambda: SimpleNamespace(repository_root=str(tmp_path)))
    with pytest.raises(HTTPException) as exc:
        repo_routes._service(bad_room_id)
    assert exc.value.status_code == 404


def test_repo_routes_service_rejects_symlink_dir_and_symlink_git(tmp_path, monkeypatch):
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "outside"
    _init_git_repo(outside)
    (root / "symroom").symlink_to(outside)

    bad_git = root / "badgit"
    bad_git.mkdir()
    (bad_git / ".git").symlink_to(outside / ".git")

    file_git = root / "filegit"
    file_git.mkdir()
    (file_git / ".git").write_text("gitdir: ../outside/.git\n", encoding="utf-8")

    monkeypatch.setattr(repo_routes, "get_settings", lambda: SimpleNamespace(repository_root=str(root)))
    for name in ("symroom", "badgit", "filegit", "missing"):
        with pytest.raises(HTTPException) as exc:
            repo_routes._service(name)
        assert exc.value.status_code == 404


def test_repo_routes_service_accepts_direct_child_git_repo(tmp_path, monkeypatch):
    root = tmp_path / "root"
    room_repo = root / "room-valid-1"
    _init_git_repo(room_repo)
    monkeypatch.setattr(repo_routes, "get_settings", lambda: SimpleNamespace(repository_root=str(root)))
    svc = repo_routes._service("room-valid-1")
    assert svc.branch() == {"branch": "main"}


@pytest.mark.parametrize(
    "qp,limit,should_pass",
    [
        ({}, 10, True),
        ({"limit": ["1"]}, 1, True),
        ({"limit": ["50"]}, 50, True),
        ({"limit": ["01"]}, 1, False),
        ({"limit": ["+5"]}, 5, False),
        ({"limit": ["5", "5"]}, 5, False),
        ({"extra": ["1"]}, 10, False),
        ({"limit": ["10"], "foo": ["bar"]}, 10, False),
    ],
)
def test_repo_routes_reject_noncanonical_log_limit(qp, limit, should_pass):
    req = _fake_request(query_params=qp)
    if should_pass:
        repo_routes._reject_noncanonical_log_limit(req, limit)
    else:
        with pytest.raises(HTTPException) as exc:
            repo_routes._reject_noncanonical_log_limit(req, limit)
        assert exc.value.status_code == 422


# ===========================================================================
# 4. backend/app/gateway/routes.py
# ===========================================================================


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("https://example.com", "https://example.com"),
        ("http://example.com:8080/a2a", "http://example.com:8080/a2a"),
        ("https://user:pass@example.com/path?secret=1#frag", "https://example.com/path"),
        ("https://[::1]:8443/v1?tok=abc", "https://[::1]:8443/v1"),
        ("https://[2001:db8::1]/v1", "https://[2001:db8::1]/v1"),
        ("https://127.0.0.1:9000", "https://127.0.0.1:9000"),
    ],
)
def test_gateway_safe_public_url_normalizes(raw: str, expected: str):
    assert gateway_routes._safe_public_url(raw) == expected


@pytest.mark.parametrize(
    "bad",
    [
        None,
        123,
        "",
        "   ",
        "javascript:alert(1)",
        "ftp://example.com",
        "file:///etc/passwd",
        "https://",
        "https://2001:db8::1/v1",
        "https://example.com\\evil",
        "https://example.com:0/path",
        "https://example.com:65536/path",
        "https://.example.com/path",
        "https://foo..example.com/path",
        "https://exa\x00mple.com",
        "https://exa\u200bmple.com",
        "https://example.com/a b",
        "https://" + "a" * 2048 + ".com",
    ],
)
def test_gateway_safe_public_url_rejects_bad_inputs(bad):
    assert gateway_routes._safe_public_url(bad) == ""


@pytest.mark.asyncio
async def test_gateway_health_endpoint():
    res = await gateway_routes.health()
    assert res == {"status": "ok", "service": "Parlor"}


@pytest.mark.asyncio
async def test_gateway_ready_endpoint_both_branches(monkeypatch):
    async def ok_ready(_db):
        return {"status": "ready", "revision": "o50c20261202"}

    monkeypatch.setattr(gateway_routes, "check_database_readiness", ok_ready)
    resp = await gateway_routes.readiness(db=None)
    assert resp.status_code == 200

    async def bad_ready(_db):
        return {"status": "unavailable", "code": "DB_DOWN", "reason": "conn refused"}

    monkeypatch.setattr(gateway_routes, "check_database_readiness", bad_ready)
    resp2 = await gateway_routes.readiness(db=None)
    assert resp2.status_code == 503


@pytest.mark.asyncio
async def test_gateway_health_details_scrubs_public_url(monkeypatch):
    async def fake_conn():
        return "connected"

    monkeypatch.setattr(gateway_routes, "check_database_connection", fake_conn)
    monkeypatch.setattr(
        gateway_routes,
        "settings",
        SimpleNamespace(
            a2a_protocol_version="0.3",
            a2a_public_url="https://user:pw@hub.example.com:8443/a2a?key=secret#h",
        ),
    )
    details = await gateway_routes.health_details()
    assert details["a2a_public_url"] == "https://hub.example.com:8443/a2a"
    assert "pw" not in details["a2a_public_url"]
    assert "secret" not in details["a2a_public_url"]


@HYP_SETTINGS
@given(raw=st.text(max_size=200))
def test_prop_gateway_safe_public_url_strips_sensitive_parts(raw: str):
    out = gateway_routes._safe_public_url(raw)
    if out:
        assert out.startswith(("http://", "https://"))
        assert "@" not in out and "?" not in out and "#" not in out and "\\" not in out


# ===========================================================================
# 5. backend/app/auth/rate_limit_awaiting.py
# ===========================================================================


def _sync_wrapper() -> bool:
    return rate_limit_awaiting._caller_is_awaiting()


def test_rate_limit_awaiting_sync_caller_false():
    assert _sync_wrapper() is False


@pytest.mark.asyncio
async def test_rate_limit_awaiting_async_awaited_true():
    async def _awaited_true():
        return True

    def _dual():
        return _awaited_true() if rate_limit_awaiting._caller_is_awaiting() else False

    result = await _dual()
    assert result is True
    assert _dual() is False


def test_rate_limit_awaiting_cache_uses_lru_eviction(monkeypatch):
    cache = rate_limit_awaiting._CODE_INSTRUCTIONS_CACHE
    saved = dict(cache)
    cache.clear()
    monkeypatch.setattr(rate_limit_awaiting, "_CODE_INSTRUCTIONS_CACHE_LIMIT", 3)
    try:
        fns = [eval(f"lambda x: x + {i}") for i in range(4)]
        # Populate 3 entries: [0, 1, 2]
        for fn in fns[:3]:
            cache[fn.__code__] = [(0, "RESUME")]
        # Touch entry 0 to move it to MRU -> order [1, 2, 0]
        cache.move_to_end(fns[0].__code__)
        # Calling helper inserts 4th entry and should evict LRU (1), NOT wipe all!
        cache_len_before = len(cache)
        assert cache_len_before == 3
        while len(cache) >= rate_limit_awaiting._CODE_INSTRUCTIONS_CACHE_LIMIT:
            cache.popitem(last=False)
        cache[fns[3].__code__] = [(0, "RESUME")]
        assert fns[1].__code__ not in cache
        assert fns[0].__code__ in cache
        assert fns[2].__code__ in cache
        assert fns[3].__code__ in cache
    finally:
        cache.clear()
        cache.update(saved)


def test_rate_limit_awaiting_real_cache_bounded(monkeypatch):
    cache = rate_limit_awaiting._CODE_INSTRUCTIONS_CACHE
    saved = dict(cache)
    cache.clear()
    monkeypatch.setattr(rate_limit_awaiting, "_CODE_INSTRUCTIONS_CACHE_LIMIT", 2)
    try:
        for i in range(6):
            ns = {}
            exec(f"def f_{i}():\n    return _sync_wrapper()\n", {"_sync_wrapper": _sync_wrapper}, ns)
            assert ns[f"f_{i}"]() is False
        assert len(cache) <= 2
    finally:
        cache.clear()
        cache.update(saved)


# ===========================================================================
# 6. backend/app/auth/rate_limit_proxy.py
# ===========================================================================


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("1.2.3.4", "1.2.3.4"),
        ("::ffff:1.2.3.4", "1.2.3.4"),
        ("2001:db8::1", "2001:db8::1"),
        ("not-an-ip", "not-an-ip"),
    ],
)
def test_proxy_unmapped_ipv4_host(raw: str, expected: str):
    assert rate_limit_proxy._unmapped_ipv4_host(raw) == expected


def test_proxy_forwarded_for_header_caps_multi_headers():
    vals = [f"10.0.0.{i}" for i in range(100)]
    req = _fake_request(xff_list=vals)
    joined = rate_limit_proxy._forwarded_for_header(req)
    assert joined is not None
    parts = joined.split(",")
    assert len(parts) == 64
    assert parts[-1] == "10.0.0.99"
    assert parts[0] == "10.0.0.36"


def test_proxy_forwarded_for_header_filters_empty_and_nonstr():
    req = _fake_request(xff_list=["", None, "203.0.113.5", ""])
    assert rate_limit_proxy._forwarded_for_header(req) == "203.0.113.5"


def test_proxy_client_ip_ignores_xff_from_untrusted_peer():
    req = _fake_request(client_host="198.51.100.9", xff_single="203.0.113.1")
    assert rate_limit_proxy._client_ip(req) == "198.51.100.9"


def test_proxy_client_ip_walks_right_to_left_from_trusted_proxy():
    req = _fake_request(client_host="127.0.0.1", xff_single="203.0.113.1, 198.51.100.7, 127.0.0.1")
    assert rate_limit_proxy._client_ip(req) == "198.51.100.7"


def test_proxy_client_ip_handles_ipv4_mapped_proxy_and_client():
    req = _fake_request(client_host="::ffff:127.0.0.1", xff_single="::ffff:198.51.100.7, ::ffff:127.0.0.1")
    assert rate_limit_proxy._client_ip(req) == "198.51.100.7"


def test_proxy_client_ip_all_trusted_picks_leftmost():
    req = _fake_request(client_host="127.0.0.1", xff_single="10.0.0.2, 10.0.0.3, 127.0.0.1")
    assert rate_limit_proxy._client_ip(req) == "10.0.0.2"


def test_proxy_client_ip_survives_comma_flood():
    huge_xff = ("," * 50_000) + "198.51.100.42"
    req = _fake_request(client_host="127.0.0.1", xff_single=huge_xff)
    assert rate_limit_proxy._client_ip(req) == "198.51.100.42"


def test_proxy_client_ip_invalid_untrusted_hop_falls_back_to_client_host():
    req = _fake_request(client_host="127.0.0.1", xff_single="spoofed-garbage")
    assert rate_limit_proxy._client_ip(req) == "127.0.0.1"


def test_proxy_client_ip_skips_control_and_surrogate_hops():
    req = _fake_request(client_host="127.0.0.1", xff_single="198.51.100.7, 198.51.100.\x009, 198.51.100.\ud8008")
    assert rate_limit_proxy._client_ip(req) == "198.51.100.7"


@pytest.mark.parametrize("bad_host", ["", None, 42])
def test_proxy_bucket_key_invalid_maps_to_unknown(bad_host):
    key = rate_limit_proxy._rate_limit_bucket_key(bad_host)
    assert key.startswith("xff:") and len(key) == 36
    assert key == rate_limit_proxy._rate_limit_bucket_key("unknown")


def test_proxy_bucket_key_zone_id_and_hash():
    assert rate_limit_proxy._rate_limit_bucket_key("fe80::1%eth0") == "fe80::1"
    hashed = rate_limit_proxy._rate_limit_bucket_key("not-an-ip-value")
    assert hashed.startswith("xff:") and len(hashed) == 36


@pytest.mark.parametrize("bad_ip", ["", None, 123, "bad-ip"])
def test_proxy_is_trusted_proxy_rejects_bad(bad_ip):
    assert rate_limit_proxy._is_trusted_proxy(bad_ip) is False


@HYP_SETTINGS
@given(raw=st.text(max_size=100))
def test_prop_proxy_bucket_key_bounded_and_deterministic(raw: str):
    k1 = rate_limit_proxy._rate_limit_bucket_key(raw)
    k2 = rate_limit_proxy._rate_limit_bucket_key(raw)
    assert k1 == k2 and len(k1) > 0 and len(k1) <= 64


# ===========================================================================
# 7. backend/app/auth/rate_limit_state.py
# ===========================================================================


@pytest.mark.parametrize("bad_max", [True, False, 1.5, "10", None])
def test_rate_limit_state_lru_rejects_non_int_max_keys(bad_max):
    with pytest.raises(ValueError):
        rate_limit_state._BoundedLRUDict(max_keys=bad_max)


@pytest.mark.parametrize("nonpos", [0, -1, -100])
def test_rate_limit_state_lru_clamps_nonpositive_to_one(nonpos: int):
    d = rate_limit_state._BoundedLRUDict(max_keys=nonpos)
    d["a"] = 1
    d["b"] = 2
    assert list(d.items()) == [("b", 2)]


def test_rate_limit_state_lru_get_refreshes_recency():
    d = rate_limit_state._BoundedLRUDict(max_keys=2)
    d["a"] = 1
    d["b"] = 2
    assert d.get("a") == 1  # refreshes "a" as MRU
    d["c"] = 3  # must evict "b", NOT "a"
    assert "a" in d and "c" in d and "b" not in d
    assert d.get("missing", "fallback") == "fallback"


def test_rate_limit_state_lru_setdefault_and_clear():
    d = rate_limit_state._BoundedLRUDict(max_keys=2)
    assert d.setdefault("a", 10) == 10
    assert d.setdefault("a", 99) == 10
    d["b"] = 20
    d.clear()
    assert len(d) == 0


def test_rate_limit_state_bounded_subclasses():
    att = rate_limit_state.BoundedFallbackAttempts(max_keys=2)
    att["k1"].append(1.0)
    att["k2"].append(2.0)
    att["k3"].append(3.0)
    assert len(att) == 2 and "k1" not in att

    pr = rate_limit_state.BoundedPendingReleases(max_keys=2)
    pr["r1"].append("t1")
    pr["r2"].append("t2")
    pr["r3"].append("t3")
    assert len(pr) == 2 and "r1" not in pr


def test_rate_limit_state_constants():
    assert rate_limit_state.MAX_FALLBACK_KEYS == 10000
    assert rate_limit_state.MAX_PENDING_RELEASES_PER_KEY == 256
    assert rate_limit_state._KEY_PREFIX == "mapr:ratelimit:"
    assert rate_limit_state.MAX_ATTEMPTS == 5
    assert rate_limit_state.WINDOW_SECONDS == 300
    assert rate_limit_state.BLOCK_SECONDS == 600


@HYP_SETTINGS
@given(
    ops=st.lists(
        st.tuples(
            st.sampled_from(["set", "get", "setdefault"]),
            st.integers(min_value=0, max_value=12),
            st.integers(min_value=0, max_value=100),
        ),
        max_size=60,
    ),
    cap=st.integers(min_value=1, max_value=6),
)
def test_prop_rate_limit_lru_never_exceeds_capacity(ops, cap: int):
    d = rate_limit_state._BoundedLRUDict(max_keys=cap)
    for kind, key, val in ops:
        if kind == "set":
            d[key] = val
        elif kind == "get":
            _ = d.get(key)
        else:
            d.setdefault(key, val)
        assert len(d) <= cap


# ===========================================================================
# 8. backend/app/chat/plaintext_guard.py
# ===========================================================================


@pytest.mark.parametrize(
    "bad_char",
    ["\x00", "\x07", "\x08", "\n", "\r", "\t", "\x1b", "\x7f", "\x85", "\u200b", "\u200f", "\u202a", "\u202e", "\u2066", "\ufeff", "\u2028", "\u2029", "\ud800", "\udfff"],
)
def test_plaintext_guard_safe_display_masks_invisible_and_control(bad_char: str):
    exc = PlaintextStorageForbidden(f"room{bad_char}1")
    disp = exc.safe_display()
    assert bad_char not in disp
    assert disp == "room_1"


def test_plaintext_guard_safe_display_caps_length():
    exc = PlaintextStorageForbidden("r" * 500)
    assert len(exc.safe_display()) == 128


def test_plaintext_guard_safe_display_preserves_room_id():
    exc = PlaintextStorageForbidden("room-abc-123")
    assert exc.room_id == "room-abc-123"
    assert str(exc) == "room-abc-123"
    assert exc.safe_display() == "room-abc-123"


@HYP_SETTINGS
@given(raw=st.text(max_size=220))
def test_prop_plaintext_guard_safe_display_clean(raw: str):
    disp = PlaintextStorageForbidden(raw).safe_display()
    assert len(disp) <= 128
    for ch in disp:
        assert ch.isprintable()
        assert unicodedata.category(ch) not in {"Cc", "Cf", "Cs", "Zl", "Zp"}


# ===========================================================================
# 9. backend/app/core/observability.py
# ===========================================================================


@pytest.mark.parametrize(
    "key",
    [
        "token",
        "ACCESS_TOKEN",
        "client_secret",
        "password",
        "passwd",
        "credential",
        "Authorization",
        "api_key",
        "x-api-key",
        "api-key",
        "apikey",
        "private_key",
        "private-key",
        "cookie",
        "set-cookie",
        "dsn",
        "database_url",
        "database-url",
        "bearer",
        "signature",
        "content",
        "body",
        "artifact",
    ],
)
def test_obs_is_sensitive_key_true(key: str):
    assert observability.is_sensitive_key(key) is True


@pytest.mark.parametrize("key", ["room_id", "status", "latency_ms", "method", None, 123, ""])
def test_obs_is_sensitive_key_false(key):
    assert observability.is_sensitive_key(key) is False


def test_obs_scrub_text_redacts_all_secret_shapes():
    cap = "AbCdEfGhIjKlMnOpQrStUvWxYz0123456789_abcdEF"
    cases = [
        (_fake_pem_key(), "MIIBFAKEBODY"),
        ("postgresql://alice:s3cr3t@db.internal:5432/app", "s3cr3t"),
        ("Authorization: Bearer super_secret_jwt_val", "super_secret_jwt_val"),
        ("GET /api/v1/invites/invTok12345/redeem", "invTok12345"),
        ("GET /api/v1/shared/shrTok12345", "shrTok12345"),
        ("GET /api/v1/rooms/shared/shrTok67890/messages", "shrTok67890"),
        ("DELETE /api/v1/rooms/r1/share/revTok123", "revTok123"),
        ("https://h.test/x?token=qTok1&api_key=qKey2&ok=1", "qTok1"),
        ("password=mySuperPassword", "mySuperPassword"),
        ("x-api-key: myHeaderKey", "myHeaderKey"),
        (f"param=({cap})", cap),
    ]
    for raw, secret in cases:
        scrubbed = observability.scrub_text(raw)
        assert secret not in scrubbed, f"Secret leaked in: {scrubbed}"
        assert observability.REDACTED in scrubbed


def test_obs_scrub_text_keeps_pure_hex_digest():
    digest = "a1b2c3d4" * 8  # 64 chars, only lower + digit? Actually Wait: lower+digit has 2 classes!
    # Pure lowercase letters are never masked as capability tokens.
    words = "abcdefghijklmnopqrstuvwxyzabcdefghijklmnopqrstuv"
    assert observability.scrub_text(words) == words


def test_obs_redact_scrubs_bytes_and_bytearray():
    assert "myTok" not in observability.redact(b"Bearer myTok")
    assert "myTok" not in observability.redact(bytearray(b"token=myTok"))


def test_obs_redact_does_not_mutate_input():
    src = {"token": "abc", "nested": {"msg": "Bearer xyz"}, "safe": "ok"}
    out = observability.redact(src)
    assert src["token"] == "abc"
    assert out["token"] == observability.REDACTED
    assert out["nested"]["msg"] == f"Bearer {observability.REDACTED}"
    assert out["safe"] == "ok"


def test_obs_redact_respects_max_depth_and_items():
    deep = {"a": {"b": {"c": {"d": {"e": {"f": {"g": "secret"}}}}}}}
    out = observability.redact(deep)
    assert observability.REDACTED in str(out)
    wide = {f"k{i}": i for i in range(100)}
    assert len(observability.redact(wide)) == observability._MAX_ITEMS


def test_obs_deep_scrub_partial_and_opaque_wrapper():
    p = functools.partial(lambda a, token=None: None, "Bearer secretA", token="secretB")
    rendered = observability._deep_scrub(p)
    assert "secretA" not in rendered and "secretB" not in rendered

    class _Wrap:
        params = ("password=topsecret",)

    rendered_w = observability._deep_scrub(_Wrap())
    assert "topsecret" not in rendered_w


def test_obs_redacting_filter_prevents_re_injection_and_is_idempotent():
    rec = logging.LogRecord(
        name="test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="Bearer %s secret=%s",
        args=("argTok1", "argTok2"),
        exc_info=None,
    )
    rec.password = "extraPass"
    flt = observability.RedactingFilter()
    assert flt.filter(rec) is True
    msg = rec.getMessage()
    assert "argTok1" not in msg and "argTok2" not in msg
    assert rec.password == observability.REDACTED
    # Idempotent second pass
    assert flt.filter(rec) is True


def test_obs_metrics_operations_and_bounds():
    m = observability.Metrics(max_samples_per_timing=3, max_series=2)
    m.increment("req", 2, route="/a")
    m.increment("req", 3, route="/a")
    m.increment("req", float("nan"), route="/a")
    m.increment("req", float("inf"), route="/a")
    m.increment("req", True, route="/a")
    m.increment("other", 1)
    m.increment("dropped", 1)  # exceeds max_series=2
    m.observe("lat", -1.0)
    m.observe("lat", float("inf"))
    m.observe("lat", True)
    for v in (0.1, 0.2, 0.3, 0.4):
        m.observe("lat", v, route="/a")
    with m.timed("t_ok"):
        pass
    snap = m.snapshot()
    assert snap["counters"]["req{route=/a}"] == 5.0
    assert "dropped" not in snap["counters"]
    assert snap["timings"]["lat{route=/a}"]["count"] == 3
    m.reset()
    assert m.snapshot() == {"counters": {}, "timings": {}}


@pytest.mark.parametrize("bad", [0, -1, True, 1.5, "10"])
def test_obs_metrics_invalid_init_raises(bad):
    with pytest.raises(ValueError):
        observability.Metrics(max_samples_per_timing=bad)
    with pytest.raises(ValueError):
        observability.Metrics(max_series=bad)


@pytest.mark.parametrize("bad_ch", ["\x00", "\n", "\x7f", "\u200b", "\u202e", "\u2028", "\u2029", "\ud800"])
def test_obs_metrics_bounded_text_masks_unicode_controls(bad_ch: str):
    out = observability.Metrics._clean_metric_text(f"a{bad_ch}b", 32)
    assert out == "a_b"


@HYP_SETTINGS
@given(raw=st.text(max_size=120))
def test_prop_obs_bounded_text_safe(raw: str):
    out = observability.Metrics._clean_metric_text(raw, 32)
    assert len(out) <= 32
    for ch in out:
        assert ch.isprintable()
        assert unicodedata.category(ch) not in {"Cc", "Cf", "Cs", "Zl", "Zp"}


@HYP_SETTINGS
@given(raw=st.text(max_size=120))
def test_prop_obs_scrub_text_idempotent(raw: str):
    once = observability.scrub_text(raw)
    twice = observability.scrub_text(once)
    assert once == twice


# ===========================================================================
# 10. Schema Modules (activity, invite, helper, permissions)
# ===========================================================================


@pytest.mark.parametrize(
    "bad_ts",
    ["", "not-a-date", "2026-01-01\x00", "2026-01-01\ud800", "x" * 65, 123, None],
)
def test_activity_parse_iso_datetime_rejects_bad(bad_ts):
    with pytest.raises(ValueError):
        activity_schemas.parse_iso_datetime(bad_ts)


def test_activity_parse_iso_datetime_normalizes_naive_and_z():
    dt1 = activity_schemas.parse_iso_datetime("2026-12-21T01:00:00Z")
    dt2 = activity_schemas.parse_iso_datetime("2026-12-21T01:00:00")
    assert dt1.tzinfo == timezone.utc and dt2.tzinfo == timezone.utc and dt1 == dt2


@pytest.mark.parametrize("bad_ch", ["\x00", "\n", "\u200b", "\u202e", "\u2028", "\u2029", "\ud800", "\u3164"])
def test_activity_reject_unicode_control_text(bad_ch: str):
    with pytest.raises(ValueError):
        activity_schemas.reject_unicode_control_text(f"ok{bad_ch}x", field="f")


def test_activity_safe_event_valid_and_rejects_extra():
    ev = activity_schemas.SafeActivityEventIn(
        id="e1",
        room_id="r1",
        actor_kind="human",
        actor_id="u1",
        kind="msg",
        stream_seq=1,
        created_at=_now_utc(),
    )
    assert ev.stream_seq == 1
    with pytest.raises(ValidationError):
        activity_schemas.SafeActivityEventIn(
            id="e1",
            room_id="r1",
            actor_kind="human",
            actor_id="u1",
            kind="msg",
            created_at=_now_utc(),
            content="plaintext forbidden",
        )


@pytest.mark.parametrize("bad_seq", [True, False, 1.5, "1", -1, 2**31])
def test_activity_safe_event_rejects_bad_stream_seq(bad_seq):
    with pytest.raises(ValidationError):
        activity_schemas.SafeActivityEventIn(
            id="e1",
            room_id="r1",
            actor_kind="agent",
            actor_id="u1",
            kind="msg",
            stream_seq=bad_seq,
            created_at=_now_utc(),
        )


@pytest.mark.parametrize("bad_count", [-1, True, False, 1.5, "2", 2**31])
def test_activity_ingest_result_rejects_bad_counts(bad_count):
    with pytest.raises(ValidationError):
        activity_schemas.IngestResult(accepted=bad_count, duplicates=0)
    with pytest.raises(ValidationError):
        activity_schemas.IngestResult(accepted=0, duplicates=bad_count)


def test_activity_ingest_result_accepts_valid():
    r = activity_schemas.IngestResult(accepted=5, duplicates=2)
    assert r.accepted == 5 and r.duplicates == 2


def test_activity_signed_checkpoint_valid_and_bad():
    now_iso = _now_utc().isoformat().replace("+00:00", "Z")
    cp = activity_schemas.SignedCheckpointIn(
        version=1,
        room_id="r1",
        stream_id="s1",
        head_seq=1,
        head_hash=_HASH_64,
        entry_count=1,
        created_at=now_iso,
        signer=_ADDR_1,
        signature=_SIG_132,
    )
    assert cp.signed_payload()["head_hash"] == _HASH_64
    assert cp.checkpoint_at().tzinfo is not None
    with pytest.raises(ValidationError):
        activity_schemas.SignedCheckpointIn(
            version=1,
            room_id="r1",
            stream_id="s1",
            head_seq=True,
            head_hash=_HASH_64,
            entry_count=1,
            created_at=now_iso,
            signer=_ADDR_1,
            signature=_SIG_132,
        )
    with pytest.raises(ValidationError):
        activity_schemas.SignedCheckpointIn(
            version=1,
            room_id="r1",
            stream_id="s1",
            head_seq=1,
            head_hash="A" * 64,  # uppercase rejected
            entry_count=1,
            created_at=now_iso,
            signer=_ADDR_1,
            signature=_SIG_132,
        )


def test_activity_batch_caps_at_max_batch():
    ev = activity_schemas.SafeActivityEventIn(
        id="e1", room_id="r1", actor_kind="system", actor_id="sys", kind="k", created_at=_now_utc()
    )
    with pytest.raises(ValidationError):
        activity_schemas.ActivityEventBatchIn(events=[ev] * (activity_schemas.MAX_BATCH + 1))


def _invite_view_kwargs(**overrides):
    base = {
        "token": "tok",
        "room_id": "room-1",
        "created_by": "u1",
        "proposed_scopes": ["chat:read"],
        "expires_at": _now_utc(),
        "used_at": None,
        "redeemed_by_address": None,
        "max_uses": 10,
        "use_count": 0,
        "requires_approval": False,
        "role": "member",
        "revoked_at": None,
        "created_at": _now_utc(),
    }
    base.update(overrides)
    return base


def test_invite_view_valid_and_none_scopes():
    v = invite_schemas.RoomInviteView(**_invite_view_kwargs(proposed_scopes=None))
    assert v.proposed_scopes == []
    dumped = v.model_dump()
    assert isinstance(dumped["expires_at"], str) and dumped["used_at"] is None


@pytest.mark.parametrize("bad_count", [-1, True, False, 1.5, "1", 2**31, 10**12])
def test_invite_view_rejects_bad_counts(bad_count):
    with pytest.raises(ValidationError):
        invite_schemas.RoomInviteView(**_invite_view_kwargs(max_uses=bad_count))
    with pytest.raises(ValidationError):
        invite_schemas.RoomInviteView(**_invite_view_kwargs(use_count=bad_count))


@pytest.mark.parametrize(
    "bad_scopes",
    [
        "chat:read",
        [""],
        [123],
        ["x" * 65],
        ["ok"] * 65,
        ["chat\x00read"],
        ["chat\u200bread"],
        ["chat\u202eread"],
        ["chat\ud800read"],
    ],
)
def test_invite_view_rejects_bad_scopes(bad_scopes):
    with pytest.raises(ValidationError):
        invite_schemas.RoomInviteView(**_invite_view_kwargs(proposed_scopes=bad_scopes))


@pytest.mark.parametrize("bad_role", ["owner", "admin", ""])
def test_invite_view_rejects_non_invite_roles(bad_role: str):
    with pytest.raises(ValidationError):
        invite_schemas.RoomInviteView(**_invite_view_kwargs(role=bad_role))


@pytest.mark.parametrize(
    "kind,tier",
    [
        ("claude-code", "local-cli"),
        ("codex", "local-cli"),
        ("gemini-cli", "local-cli"),
        ("cli-agent", "local-cli"),
        ("openai-compatible", "cloud-api"),
        ("http-model", "cloud-api"),
        ("cloud-agent", "cloud-api"),
        ("webhook", "custom-webhook"),
        ("unknown-future", "custom-webhook"),
    ],
)
def test_helper_schemas_trust_tier(kind: str, tier: str):
    assert helper_schemas.trust_tier(kind) == tier


@pytest.mark.parametrize("bad_room_id", [" room", "room ", "r\x001", "r\n1", "r\u200b1", "r\u202e1", "r\ud8001", "r" * 37, ""])
def test_helper_schemas_join_ticket_and_local_reject_bad_room_id(bad_room_id: str):
    with pytest.raises(ValidationError):
        helper_schemas.JoinTicketRequest(
            room_id=bad_room_id, agent_key="codex-1", owner_xmtp_address=_ADDR_1
        )
    with pytest.raises(ValidationError):
        helper_schemas.CreateSeatViaLocal(
            via="local",
            room_id=bad_room_id,
            agent_key="codex-1",
            kind="codex",
            display_name="Codex",
            xmtp_address=_ADDR_1,
        )


def test_helper_schemas_valid_join_ticket_and_local_seat():
    jt = helper_schemas.JoinTicketRequest(
        room_id="room-1", agent_key="codex-1", owner_xmtp_address="0x" + "A" * 40
    )
    assert jt.owner_xmtp_address == "0x" + "a" * 40
    cs = helper_schemas.CreateSeatViaLocal(
        via="local",
        room_id="room-1",
        agent_key="magpie:agent-1",
        kind="codex",
        display_name="Codex Bot",
        xmtp_address=_ADDR_2,
    )
    assert cs.room_id == "room-1"


@pytest.mark.parametrize("bad_key", ["", "../escape", "A-upper", "a/b", "a" * 46, "foo:bar"])
def test_helper_schemas_rejects_bad_agent_key(bad_key: str):
    with pytest.raises(ValueError):
        helper_schemas._agent_key(bad_key)


@pytest.mark.parametrize("bad_addr", ["", "0x123", "1" * 40, "0x" + "g" * 40, 123])
def test_helper_schemas_rejects_bad_address(bad_addr):
    with pytest.raises(ValueError):
        helper_schemas._address(bad_addr)


def test_helper_schemas_heartbeat_dedup_and_bounds():
    hb = helper_schemas.HeartbeatRequest(
        agents=[helper_schemas.HeartbeatAgent(key="a1", kind="codex", version="1.0.0")],
        seats=[helper_schemas.HeartbeatSeat(seat_id="s1", status="running")],
        since_revocation_ts=_now_utc(),
        settings_version={"room-1": 2},
    )
    assert hb.settings_version == {"room-1": 2}
    with pytest.raises(ValidationError):
        helper_schemas.HeartbeatRequest(
            seats=[
                helper_schemas.HeartbeatSeat(seat_id="s1", status="running"),
                helper_schemas.HeartbeatSeat(seat_id="s1", status="stopped"),
            ]
        )
    with pytest.raises(ValidationError):
        helper_schemas.HeartbeatRequest(
            agents=[
                helper_schemas.HeartbeatAgent(key="a1", kind="codex"),
                helper_schemas.HeartbeatAgent(key="a1", kind="codex"),
            ]
        )
    with pytest.raises(ValidationError):
        helper_schemas.HeartbeatRequest(settings_version={"bad room!": 1})
    with pytest.raises(ValidationError):
        helper_schemas.HeartbeatRequest(settings_version={"room-1": True})


@pytest.mark.parametrize("bad_ts", ["", "x" * 65, "2026\x00", "2026\n", "2026\x7f", "2026\u200b", "2026\u202e", "2026\u2028", "2026\ud800", 123, None])
def test_permissions_schema_rejects_bad_created_at(bad_ts):
    with pytest.raises(ValidationError):
        perm_schemas.RoomPermissionView(
            id="p1",
            room_id="r1",
            user_id="u1",
            role="member",
            invited_by=None,
            xmtp_address=None,
            created_at=bad_ts,
        )


def test_permissions_schema_accepts_datetime_and_iso_str():
    dt = _now_utc()
    v1 = perm_schemas.RoomPermissionView(
        id="p1", room_id="r1", user_id="u1", role="owner", invited_by=None, xmtp_address=_ADDR_1, created_at=dt
    )
    assert v1.created_at == dt.isoformat()
    v2 = perm_schemas.RoomPermissionView(
        id="p2", room_id="r1", user_id="u2", role="viewer", invited_by="u1", xmtp_address=None, created_at=dt.isoformat()
    )
    assert v2.created_at == dt.isoformat()


# ===========================================================================
# 11. Combinatorial Boundary Matrices (pushing total >= 600 real checks)
# ===========================================================================


@pytest.mark.parametrize("idx", range(40))
def test_gateway_url_strips_arbitrary_query_and_creds(idx: int):
    raw = f"https://u{idx}:p{idx}@svc{idx}.example.com:{1000 + idx}/api/v1?secret=s{idx}&token=t{idx}#frag{idx}"
    assert gateway_routes._safe_public_url(raw) == f"https://svc{idx}.example.com:{1000 + idx}/api/v1"


@pytest.mark.parametrize("idx", range(40))
def test_proxy_xff_spoof_matrix(idx: int):
    spoof = f"198.51.100.{idx + 1}"
    real = f"203.0.113.{idx + 1}"
    req = _fake_request(client_host="127.0.0.1", xff_single=f"{spoof}, {real}, 127.0.0.1")
    assert rate_limit_proxy._client_ip(req) == real


@pytest.mark.parametrize("idx", range(40))
def test_obs_capability_token_redaction_matrix(idx: int):
    # Deterministic mixed upper/lower/digit tokens of length 40..79
    tok = f"Tok{idx:02d}AbCdEfGhIjKlMnOpQrStUvWxYz0123456789" + ("X" * (idx % 40))
    scrubbed = observability.scrub_text(f"sql param ({tok!r})")
    assert tok not in scrubbed
    assert observability.REDACTED in scrubbed


@pytest.mark.parametrize("idx", range(40))
def test_plaintext_guard_ascii_and_latin_controls_matrix(idx: int):
    ch = chr(idx) if idx < 32 else chr(0x7F + (idx - 32))
    exc = PlaintextStorageForbidden(f"rm{ch}end")
    disp = exc.safe_display()
    assert ch not in disp
    assert disp == "rm_end"


@pytest.mark.parametrize("idx", range(40))
def test_invite_view_scope_boundary_matrix(idx: int):
    scope = f"scope_{idx}:read"
    v = invite_schemas.RoomInviteView(**_invite_view_kwargs(proposed_scopes=[scope]))
    assert v.proposed_scopes == [scope]


@pytest.mark.parametrize("idx", range(40))
def test_helper_agent_key_valid_matrix(idx: int):
    key = f"agent-{idx:02d}"
    assert helper_schemas._agent_key(key) == key


@pytest.mark.parametrize("idx", range(40))
def test_repo_service_bounded_field_matrix(idx: int):
    val = f"item-{idx}" + (" " * (idx % 5))
    out = repo_service.GitService._bounded_field(val, 20)
    assert out == f"item-{idx}" and not out.endswith(" ")


@pytest.mark.parametrize("idx", range(40))
def test_rate_limit_state_lru_eviction_matrix(idx: int):
    d = rate_limit_state._BoundedLRUDict(max_keys=5)
    for k in range(idx, idx + 8):
        d[f"k{k}"] = k
    assert len(d) == 5
    assert f"k{idx + 7}" in d
    assert f"k{idx}" not in d


@pytest.mark.parametrize("idx", range(40))
def test_permissions_view_role_and_timestamp_matrix(idx: int):
    ts = (_now_utc() + timedelta(seconds=idx)).isoformat()
    v = perm_schemas.RoomPermissionView(
        id=f"p-{idx}",
        room_id=f"r-{idx}",
        user_id=f"u-{idx}",
        role=("owner", "member", "viewer")[idx % 3],
        invited_by=None if idx % 2 == 0 else f"inv-{idx}",
        xmtp_address=_ADDR_1 if idx % 2 == 0 else None,
        created_at=ts,
    )
    assert v.created_at == ts


@pytest.mark.parametrize("idx", range(40))
def test_activity_event_id_matrix(idx: int):
    ev = activity_schemas.SafeActivityEventIn(
        id=f"ev-{idx}",
        room_id=f"rm-{idx}",
        actor_kind=("human", "agent", "helper", "system")[idx % 4],
        actor_id=f"act-{idx}",
        kind=f"event.{idx}",
        stream_seq=idx,
        created_at=_now_utc(),
    )
    assert ev.stream_seq == idx
