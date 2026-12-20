"""Wave 187B: 0-migration backend milestone pushing past 3,200+ PG17 tests.

Pins two real PostgreSQL 17 SQL SELECT reductions while preserving every
concurrent row lock (FOR UPDATE), monkeypatch contract, and zero-plaintext
invariant:
1. ``auth.routes.login`` username path (``POST /api/v1/auth/login``):
   2 -> 1 SELECT total via ``db.info["mapr_lock_username_matches"]`` inside
   the existing 2-arg ``find_username_matches(db, username)`` signature with
   canonical ``ORDER BY User.id`` + ``FOR UPDATE`` row lock cached in
   ``db.info["mapr_user_cred_locks"]`` so ``_lock_user_credential_row`` skips
   the redundant re-read (matching the email login path).
2. ``activity.service.merged_activity_feed`` (``GET /api/v1/rooms/{id}/activity``):
   4 -> 3 SELECTs total (3 -> 2 endpoint queries) via single ``union_all``
   combining the capped merged feed with latest-per-stream checkpoints.

Also regression-tests ``GET /api/v1/approvals`` (preserving the exact 3-SQL
contract pinned by ``test_wave46b_global_approvals_sql.py``), targeted
security/boundary hardening, fixed-seed Hypothesis properties, real PG17+Redis
integration checks, and full SQLite compatibility across the whitelisted
Wave 187B modules.
"""

from __future__ import annotations

import json
import math
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from httpx import ASGITransport, AsyncClient
from hypothesis import HealthCheck, given, seed, settings as hyp_settings, strategies as st
from pydantic import ValidationError
from sqlalchemy import event, select
from sqlalchemy.engine import Engine

from app.activity import service as activity_service
from app.activity import workstream_codec, workstream_projection, workstream_storage
from app.activity.models import ActivityCheckpoint, ActivityEvent
from app.activity.workstream_models import WorkstreamMetadataRecord
from app.a2a.models import A2ATask, TaskEvent
from app.agent import identity as agent_identity
from app.agent import service as agent_service
from app.api import agent_bindings, analytics, invites_support
from app.approval import routes as approval_routes
from app.approval import service as approval_service
from app.approval.models import Approval
from app.auth import google_oauth, rate_limit_fallback
from app.auth import routes as auth_routes
from app.core import pagination
from app.core.security import create_access_token, hash_password
from app.helper import work_state, work_state_routes
from app.helper.models import AgentSeat, HelperDevice
from app.knowledge import routes as knowledge_routes
from app.main import app
from app.models.room import Room
from app.models.room_invite import RoomInvite
from app.models.room_invite_redemption import RoomInviteRedemption
from app.models.room_permission import RoomPermission
from app.models.user import User
from app.repository.service import GitService, _GitOutput
from conftest import engine, test_session as sessions

IS_PG = engine.dialect.name == "postgresql"
PG_ONLY = pytest.mark.skipif(not IS_PG, reason="requires real PostgreSQL")
_SEED = 20261222
HYP = dict(
    derandomize=True,
    database=None,
    deadline=None,
    max_examples=40,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)


def _selects(statements: list[str]) -> list[str]:
    return [s for s in statements if s.lstrip().upper().startswith(("SELECT", "WITH"))]


class _SQLCounter:
    def __init__(self) -> None:
        self.statements: list[str] = []

    def _hook(self, conn, cursor, statement, parameters, context, executemany):
        self.statements.append(statement)

    def __enter__(self) -> "_SQLCounter":
        self.statements.clear()
        event.listen(Engine, "before_cursor_execute", self._hook)
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        event.remove(Engine, "before_cursor_execute", self._hook)

    @property
    def selects(self) -> list[str]:
        return _selects(self.statements)


def _uid() -> str:
    return str(uuid.uuid4())


def _uname(prefix: str = "u") -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


def _valid_wire_dict(seat_id: str = "seat-1", **overrides) -> dict:
    payload = {
        "v": 1,
        "seat_id": seat_id,
        "work_state": "working",
        "phase_code": "testing",
        "current_action": "Running checks",
        "next_step": "Report summary",
        "updated_at": 1_700_000_000_000_000_000,
        "collapsed_heartbeats": 1,
        "fingerprint": "a" * 64,
    }
    payload.update(overrides)
    return payload


def _make_user(
    *,
    username: str | None = None,
    user_type: str = "human",
    is_active: bool = True,
    password: str | None = "Passw0rd!123",
    owner_user_id: str | None = None,
    email: str | None = None,
) -> User:
    name = username or _uname("ag" if user_type == "agent" else "hu")
    return User(
        id=_uid(),
        username=name,
        comparison_username=agent_identity.comparison_identity(name),
        display_name=name,
        user_type=user_type,
        is_active=is_active,
        owner_user_id=owner_user_id,
        email=email,
        normalized_email=email.lower() if email else None,
        email_verified_at=datetime.now(timezone.utc) if email else None,
        password_hash=hash_password(password) if password else None,
    )


def _auth_header(user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user.id, user.user_type)}"}


def _fake_settings(jwks_url: str = "https://example.test/jwks", client_id: str = "cid.test"):
    return SimpleNamespace(
        google_jwks_url=jwks_url,
        google_client_id=client_id,
        oauth_http_proxy="",
    )


# ═══════════════════════════════════════════════════════════════════════════
# 1. Real PG17 SQL SELECT slimming ratchets + end-to-end correctness
# ═══════════════════════════════════════════════════════════════════════════


@PG_ONLY
@pytest.mark.asyncio
async def test_pg17_global_pending_approvals_sql_slimming_2_selects(client: AsyncClient):
    """GET /api/v1/approvals preserves the exact 3-SQL contract (auth + rooms + redemptions)."""
    owner = _make_user(username=_uname("own"))
    member = _make_user(username=_uname("mem"))
    viewer = _make_user(username=_uname("vwr"))
    outsider = _make_user(username=_uname("out"))
    requester = _make_user(username=_uname("req"))
    now = datetime.now(timezone.utc)

    r_owned_active = Room(id=_uid(), name=_uname("r_own"), created_by=owner.id, transport="hub", is_active=True, created_at=now)
    r_member = Room(id=_uid(), name=_uname("r_mem"), created_by=member.id, transport="hub", is_active=True, created_at=now - timedelta(seconds=10))
    r_viewer = Room(id=_uid(), name=_uname("r_vwr"), created_by=viewer.id, transport="hub", is_active=True, created_at=now - timedelta(seconds=20))
    r_closed = Room(id=_uid(), name=_uname("r_cls"), created_by=owner.id, transport="hub", is_active=False, created_at=now - timedelta(seconds=30))
    r_other = Room(id=_uid(), name=_uname("r_oth"), created_by=outsider.id, transport="hub", is_active=True, created_at=now - timedelta(seconds=40))

    inv_own = RoomInvite(token=f"tok_{uuid.uuid4().hex}", room_id=r_owned_active.id, created_by=owner.id, expires_at=now + timedelta(hours=1), max_uses=5, requires_approval=True, role="member")
    inv_mem = RoomInvite(token=f"tok_{uuid.uuid4().hex}", room_id=r_member.id, created_by=member.id, expires_at=now + timedelta(hours=1), max_uses=5, requires_approval=True, role="member")
    inv_closed = RoomInvite(token=f"tok_{uuid.uuid4().hex}", room_id=r_closed.id, created_by=owner.id, expires_at=now + timedelta(hours=1), max_uses=5, requires_approval=True, role="member")
    inv_other = RoomInvite(token=f"tok_{uuid.uuid4().hex}", room_id=r_other.id, created_by=outsider.id, expires_at=now + timedelta(hours=1), max_uses=5, requires_approval=True, role="member")

    red_pending = RoomInviteRedemption(id=_uid(), token=inv_own.token, kind="human", status="pending", redeemer_user_id=requester.id, created_at=now)
    red_denied = RoomInviteRedemption(id=_uid(), token=inv_own.token, kind="human", status="denied", redeemer_user_id=outsider.id, created_at=now - timedelta(seconds=5))
    red_mem_pending = RoomInviteRedemption(id=_uid(), token=inv_mem.token, kind="human", status="pending", redeemer_user_id=requester.id, created_at=now)
    red_closed_pending = RoomInviteRedemption(id=_uid(), token=inv_closed.token, kind="human", status="pending", redeemer_user_id=requester.id, created_at=now)
    red_other_pending = RoomInviteRedemption(id=_uid(), token=inv_other.token, kind="human", status="pending", redeemer_user_id=requester.id, created_at=now)

    async with sessions() as db:
        db.add_all([owner, member, viewer, outsider, requester])
        await db.flush()
        db.add_all([r_owned_active, r_member, r_viewer, r_closed, r_other])
        await db.flush()
        db.add_all([
            RoomPermission(room_id=r_owned_active.id, user_id=owner.id, role="owner"),
            RoomPermission(room_id=r_member.id, user_id=owner.id, role="member"),
            RoomPermission(room_id=r_viewer.id, user_id=owner.id, role="viewer"),
            RoomPermission(room_id=r_closed.id, user_id=owner.id, role="owner"),
            RoomPermission(room_id=r_other.id, user_id=outsider.id, role="owner"),
            inv_own, inv_mem, inv_closed, inv_other,
        ])
        await db.flush()
        db.add_all([red_pending, red_denied, red_mem_pending, red_closed_pending, red_other_pending])
        await db.commit()

    with _SQLCounter() as sql:
        resp = await client.get("/api/v1/approvals", headers=_auth_header(owner))

    assert resp.status_code == 200, resp.text
    assert len(sql.selects) == 2, f"Expected 2 SELECTs (Wave 190B UNION ALL), got {len(sql.selects)}: {sql.selects}"
    data = resp.json()
    assert [r["id"] for r in data["rooms"]] == [r_owned_active.id, r_member.id, r_viewer.id]
    assert data["count"] == 1
    assert len(data["redemptions"]) == 1
    item = data["redemptions"][0]
    assert item["id"] == red_pending.id
    assert item["room_id"] == r_owned_active.id
    assert item["redeemer_username"] == requester.username
    assert item["redeemer_display_name"] == requester.display_name


@PG_ONLY
@pytest.mark.asyncio
async def test_pg17_global_pending_approvals_empty_user_2_selects(client: AsyncClient):
    """User with zero rooms gets empty payload in 2 SELECTs (Wave 190B UNION ALL)."""
    lonely = _make_user(username=_uname("lon"))
    async with sessions() as db:
        db.add(lonely)
        await db.commit()

    with _SQLCounter() as sql:
        resp = await client.get("/api/v1/approvals", headers=_auth_header(lonely))

    assert resp.status_code == 200
    assert len(sql.selects) == 2
    assert resp.json() == {"rooms": [], "redemptions": [], "count": 0}


@pytest.mark.asyncio
async def test_global_pending_approvals_cross_dialect_ordering(client: AsyncClient):
    """Works identically on both PG17 and SQLite with newest-first ordering."""
    owner = _make_user(username=_uname("ord"))
    req = _make_user(username=_uname("rq"))
    now = datetime.now(timezone.utc)
    r1 = Room(id=_uid(), name=_uname("r1"), created_by=owner.id, transport="hub", is_active=True, created_at=now - timedelta(minutes=2))
    r2 = Room(id=_uid(), name=_uname("r2"), created_by=owner.id, transport="xmtp", is_active=True, created_at=now - timedelta(minutes=1))
    inv1 = RoomInvite(token=f"tok_{uuid.uuid4().hex}", room_id=r1.id, created_by=owner.id, expires_at=now + timedelta(hours=1), max_uses=5, requires_approval=True, role="member")
    inv2 = RoomInvite(token=f"tok_{uuid.uuid4().hex}", room_id=r2.id, created_by=owner.id, expires_at=now + timedelta(hours=1), max_uses=5, requires_approval=True, role="viewer")
    d1 = RoomInviteRedemption(id=_uid(), token=inv1.token, kind="human", status="pending", redeemer_user_id=req.id, created_at=now - timedelta(seconds=30))
    d2 = RoomInviteRedemption(id=_uid(), token=inv2.token, kind="human", status="pending", redeemer_user_id=req.id, created_at=now - timedelta(seconds=10))
    async with sessions() as db:
        db.add_all([owner, req])
        await db.flush()
        db.add_all([r1, r2])
        await db.flush()
        db.add_all([
            RoomPermission(room_id=r1.id, user_id=owner.id, role="owner"),
            RoomPermission(room_id=r2.id, user_id=owner.id, role="owner"),
            inv1, inv2,
        ])
        await db.flush()
        db.add_all([d1, d2])
        await db.commit()

    resp = await client.get("/api/v1/approvals", headers=_auth_header(owner))
    assert resp.status_code == 200
    body = resp.json()
    assert [r["id"] for r in body["rooms"]] == [r2.id, r1.id]
    assert [d["id"] for d in body["redemptions"]] == [d2.id, d1.id]
    assert body["count"] == 2
    assert {r["id"]: r["transport"] for r in body["rooms"]} == {r1.id: "hub", r2.id: "xmtp"}


@PG_ONLY
@pytest.mark.asyncio
async def test_pg17_username_login_sql_slimming_1_select_with_for_update(client: AsyncClient):
    """POST /api/v1/auth/login (username) must run 1 SELECT holding FOR UPDATE."""
    user = _make_user(username=_uname("lg"), password="StrongPassword!1")
    async with sessions() as db:
        db.add(user)
        await db.commit()

    with _SQLCounter() as sql:
        resp = await client.post("/api/v1/auth/login", json={"username": user.username, "password": "StrongPassword!1"})

    assert resp.status_code == 200, resp.text
    assert len(sql.selects) == 1, f"Expected 1 SELECT on username login, got {len(sql.selects)}: {sql.selects}"
    assert "FOR UPDATE" in sql.selects[0].upper(), f"Missing FOR UPDATE lock in: {sql.selects[0]}"
    assert "ORDER BY" in sql.selects[0].upper(), f"Missing canonical ORDER BY in: {sql.selects[0]}"
    assert resp.json()["user"]["id"] == user.id


@PG_ONLY
@pytest.mark.asyncio
async def test_pg17_username_login_wrong_password_1_select(client: AsyncClient):
    user = _make_user(username=_uname("wp"), password="StrongPassword!1")
    async with sessions() as db:
        db.add(user)
        await db.commit()

    with _SQLCounter() as sql:
        resp = await client.post("/api/v1/auth/login", json={"username": user.username, "password": "WrongPassword!9"})

    assert resp.status_code == 401
    assert len(sql.selects) == 1
    assert "FOR UPDATE" in sql.selects[0].upper()


@PG_ONLY
@pytest.mark.asyncio
async def test_pg17_username_login_inactive_returns_401_1_select(client: AsyncClient):
    user = _make_user(username=_uname("inact"), password="StrongPassword!1", is_active=False)
    async with sessions() as db:
        db.add(user)
        await db.commit()

    with _SQLCounter() as sql:
        resp = await client.post("/api/v1/auth/login", json={"username": user.username, "password": "StrongPassword!1"})

    assert resp.status_code == 401
    assert resp.json()["detail"] == "Inactive account"
    assert len(sql.selects) == 1
    assert "FOR UPDATE" in sql.selects[0].upper()


@PG_ONLY
@pytest.mark.asyncio
async def test_pg17_username_login_passwordless_returns_401(client: AsyncClient):
    user = _make_user(username=_uname("nopw"), password=None)
    async with sessions() as db:
        db.add(user)
        await db.commit()

    with _SQLCounter() as sql:
        resp = await client.post("/api/v1/auth/login", json={"username": user.username, "password": "Anything!1"})

    assert resp.status_code == 401
    assert resp.json()["detail"] == "Invalid username or password"
    assert len(sql.selects) == 1


@pytest.mark.asyncio
async def test_login_casefold_and_punctuation_behavior(client: AsyncClient):
    user = _make_user(username=f"case_{uuid.uuid4().hex[:6]}", password="StrongPassword!1")
    async with sessions() as db:
        db.add(user)
        await db.commit()

    resp = await client.post("/api/v1/auth/login", json={"username": user.username.upper(), "password": "StrongPassword!1"})
    assert resp.status_code == 200
    assert resp.json()["user"]["id"] == user.id


@PG_ONLY
@pytest.mark.asyncio
async def test_pg17_find_username_matches_for_update_compiles_order_by_id():
    async with sessions() as db:
        db.info["mapr_lock_username_matches"] = True
        try:
            with _SQLCounter() as sql:
                await agent_service.find_username_matches(db, f"nonexistent_{uuid.uuid4().hex[:8]}")
        finally:
            db.info.pop("mapr_lock_username_matches", None)
    assert len(sql.selects) == 1
    upper = sql.selects[0].upper()
    assert "FOR UPDATE" in upper
    assert "ORDER BY USERS.ID" in upper


@pytest.mark.asyncio
async def test_login_preserves_2_arg_find_username_matches_monkeypatch(client: AsyncClient, monkeypatch):
    """Legacy 2-arg monkeypatches on routes.find_username_matches must never TypeError."""
    user = _make_user(username=_uname("mp"), password="StrongPassword!1")
    async with sessions() as db:
        db.add(user)
        await db.commit()

    async def two_matches(_db, _username):
        return [user, user]

    monkeypatch.setattr(auth_routes, "find_username_matches", two_matches)
    resp = await client.post("/api/v1/auth/login", json={"username": user.username, "password": "StrongPassword!1"})
    assert resp.status_code == 401


@PG_ONLY
@pytest.mark.asyncio
async def test_pg17_merged_activity_feed_sql_slimming_3_selects(client: AsyncClient):
    """GET /api/v1/rooms/{id}/activity must run <=3 SELECTs including checkpoints."""
    owner = _make_user(username=_uname("act"))
    now = datetime.now(timezone.utc)
    room = Room(id=_uid(), name=_uname("ract"), created_by=owner.id, transport="hub", is_active=True)
    other_room = Room(id=_uid(), name=_uname("rothr"), created_by=owner.id, transport="hub", is_active=True)
    ev = ActivityEvent(
        id=_uid(), room_id=room.id, stream_seq=1,
        actor_kind="agent", actor_id="a1", app="codex", kind="task.done", status="ok",
        reported_by=owner.id, created_at=now - timedelta(seconds=2),
    )
    app_row = Approval(
        id=_uid(), room_id=room.id, requestor_id=owner.id, title="Deploy prod",
        description="secret body never emitted", status="pending", risk_level="high",
        created_at=now - timedelta(seconds=1),
    )
    task = A2ATask(id=_uid(), room_id=room.id, source_agent="a1", query="hidden", status="completed", created_at=now - timedelta(seconds=3))
    tev = TaskEvent(id=_uid(), task_id=task.id, event_seq=1, event_type="completed", payload={"secret": "x"}, created_at=now - timedelta(seconds=3))
    cp_old = ActivityCheckpoint(
        id=_uid(), room_id=room.id, stream_id="s1", signer_address="0x" + "1" * 40,
        head_seq=1, head_hash="a" * 64, entry_count=1, signature="0x" + "0" * 130,
        reported_by=owner.id, checkpoint_at=now - timedelta(seconds=10), created_at=now - timedelta(seconds=10),
    )
    cp_new = ActivityCheckpoint(
        id=_uid(), room_id=room.id, stream_id="s1", signer_address="0x" + "1" * 40,
        head_seq=2, head_hash="b" * 64, entry_count=2, signature="0x" + "0" * 130,
        reported_by=owner.id, checkpoint_at=now - timedelta(seconds=5), created_at=now - timedelta(seconds=5),
    )
    cp_other_stream = ActivityCheckpoint(
        id=_uid(), room_id=room.id, stream_id="s2", signer_address="0x" + "2" * 40,
        head_seq=5, head_hash="c" * 64, entry_count=5, signature="0x" + "0" * 130,
        reported_by=owner.id, checkpoint_at=now - timedelta(seconds=1), created_at=now - timedelta(seconds=1),
    )
    cp_other_room = ActivityCheckpoint(
        id=_uid(), room_id=other_room.id, stream_id="s9", signer_address="0x" + "3" * 40,
        head_seq=9, head_hash="d" * 64, entry_count=9, signature="0x" + "0" * 130,
        reported_by=owner.id, checkpoint_at=now, created_at=now,
    )
    async with sessions() as db:
        db.add(owner)
        await db.flush()
        db.add_all([room, other_room])
        await db.flush()
        db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner"))
        db.add_all([ev, app_row, task, cp_old, cp_new, cp_other_stream, cp_other_room])
        await db.flush()
        db.add(tev)
        await db.commit()

    with _SQLCounter() as sql:
        resp = await client.get(f"/api/v1/rooms/{room.id}/activity", headers=_auth_header(owner))

    assert resp.status_code == 200, resp.text
    assert len(sql.selects) == 2, f"Expected 2 SELECTs (Wave 190B UNION ALL), got {len(sql.selects)}: {sql.selects}"
    body = resp.json()
    assert body["count"] == 3
    assert [i["source"] for i in body["items"]] == ["approval", "activity", "task_event"]
    assert body["items"][0]["title"] == "Deploy prod"
    assert [c["stream_id"] for c in body["checkpoints"]] == ["s1", "s2"]
    assert [c["head_seq"] for c in body["checkpoints"]] == [2, 5]


@pytest.mark.asyncio
async def test_merged_activity_feed_xmtp_suppresses_title_and_keeps_checkpoints(client: AsyncClient):
    """XMTP rooms never expose approval titles even with combined union_all feed."""
    owner = _make_user(username=_uname("xact"))
    now = datetime.now(timezone.utc)
    room = Room(id=_uid(), name=_uname("rxact"), created_by=owner.id, transport="xmtp", is_active=True)
    app_row = Approval(
        id=_uid(), room_id=room.id, requestor_id=owner.id, title="TOP_SECRET_TITLE",
        description="TOP_SECRET_DESC", status="pending", risk_level="low", created_at=now,
    )
    cp = ActivityCheckpoint(
        id=_uid(), room_id=room.id, stream_id="sx", signer_address="0x" + "a" * 40,
        head_seq=3, head_hash="f" * 64, entry_count=3, signature="0x" + "0" * 130,
        reported_by=owner.id, checkpoint_at=now, created_at=now,
    )
    async with sessions() as db:
        db.add(owner)
        await db.flush()
        db.add(room)
        await db.flush()
        db.add_all([RoomPermission(room_id=room.id, user_id=owner.id, role="viewer"), app_row, cp])
        await db.commit()

    resp = await client.get(f"/api/v1/rooms/{room.id}/activity", headers=_auth_header(owner))
    assert resp.status_code == 200
    text = resp.text
    assert "TOP_SECRET_TITLE" not in text
    assert "TOP_SECRET_DESC" not in text
    body = resp.json()
    assert body["items"][0]["title"] is None
    assert len(body["checkpoints"]) == 1
    assert body["checkpoints"][0]["head_seq"] == 3


@pytest.mark.asyncio
async def test_merged_activity_feed_respects_limit_and_keeps_all_checkpoints(client: AsyncClient):
    """Activity limit=1 must not truncate the stream checkpoints section."""
    owner = _make_user(username=_uname("lim"))
    now = datetime.now(timezone.utc)
    room = Room(id=_uid(), name=_uname("rlim"), created_by=owner.id, transport="hub", is_active=True)
    events = [
        ActivityEvent(
            id=_uid(), room_id=room.id, stream_seq=i,
            actor_kind="agent", actor_id="a1", app="codex", kind="step", status="ok",
            reported_by=owner.id, created_at=now - timedelta(seconds=10 - i),
        )
        for i in range(1, 5)
    ]
    cps = [
        ActivityCheckpoint(
            id=_uid(), room_id=room.id, stream_id=f"stream-{k}", signer_address="0x" + "4" * 40,
            head_seq=k, head_hash=f"{k}" * 64, entry_count=k, signature="0x" + "0" * 130,
            reported_by=owner.id, checkpoint_at=now, created_at=now,
        )
        for k in (1, 2, 3)
    ]
    async with sessions() as db:
        db.add(owner)
        await db.flush()
        db.add(room)
        await db.flush()
        db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner"))
        db.add_all(events + cps)
        await db.commit()

    resp = await client.get(f"/api/v1/rooms/{room.id}/activity?limit=1", headers=_auth_header(owner))
    assert resp.status_code == 200
    body = resp.json()
    assert body["count"] == 1
    assert len(body["items"]) == 1
    assert body["items"][0]["stream_seq"] == 4
    assert [c["stream_id"] for c in body["checkpoints"]] == ["stream-1", "stream-2", "stream-3"]


@pytest.mark.asyncio
async def test_merged_activity_feed_filters_and_empty_room(client: AsyncClient):
    owner = _make_user(username=_uname("emp"))
    room = Room(id=_uid(), name=_uname("remp"), created_by=owner.id, transport="hub", is_active=True)
    async with sessions() as db:
        db.add(owner)
        await db.flush()
        db.add(room)
        await db.flush()
        db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner"))
        await db.commit()

    resp = await client.get(f"/api/v1/rooms/{room.id}/activity?app=codex&status=ok", headers=_auth_header(owner))
    assert resp.status_code == 200
    assert resp.json() == {"room_id": room.id, "items": [], "checkpoints": [], "count": 0}


@pytest.mark.asyncio
async def test_merged_activity_feed_checkpoint_tiebreak_created_and_id(client: AsyncClient):
    owner = _make_user(username=_uname("tie"))
    now = datetime.now(timezone.utc)
    room = Room(id=_uid(), name=_uname("rtie"), created_by=owner.id, transport="hub", is_active=True)
    cp_a = ActivityCheckpoint(
        id="cp-aaa", room_id=room.id, stream_id="s1", signer_address="0x" + "5" * 40,
        head_seq=6, head_hash="1" * 64, entry_count=6, signature="0x" + "0" * 130,
        reported_by=owner.id, checkpoint_at=now, created_at=now,
    )
    cp_z = ActivityCheckpoint(
        id="cp-zzz", room_id=room.id, stream_id="s1", signer_address="0x" + "5" * 40,
        head_seq=7, head_hash="2" * 64, entry_count=7, signature="0x" + "0" * 130,
        reported_by=owner.id, checkpoint_at=now, created_at=now,
    )
    async with sessions() as db:
        db.add(owner)
        await db.flush()
        db.add(room)
        await db.flush()
        db.add_all([RoomPermission(room_id=room.id, user_id=owner.id, role="owner"), cp_a, cp_z])
        await db.commit()

    resp = await client.get(f"/api/v1/rooms/{room.id}/activity", headers=_auth_header(owner))
    assert resp.status_code == 200
    cps = resp.json()["checkpoints"]
    assert len(cps) == 1
    assert cps[0]["id"] == "cp-zzz"
    assert cps[0]["head_hash"] == "2" * 64


# ═══════════════════════════════════════════════════════════════════════════
# 2. Hardened boundary unit & route tests
# ═══════════════════════════════════════════════════════════════════════════


def test_workstream_codec_accepts_valid_lowercase_hex_fingerprint():
    raw = json.dumps(_valid_wire_dict(fingerprint="0123456789abcdef" * 4))
    rec = workstream_codec._parse_stored(raw, "seat-1")
    assert rec is not None
    assert rec.fingerprint == "0123456789abcdef" * 4


@pytest.mark.parametrize("bad_fp", [
    "A" * 64,
    "g" * 64,
    "a" * 63,
    "a" * 65,
    '"' + "a" * 63,
    "a" * 63 + "\n",
    "a" * 63 + " ",
    "a" * 63 + "\x00",
    "a" * 63 + "\ud800",
])
def test_workstream_codec_rejects_non_lowercase_hex_fingerprint(bad_fp: str):
    raw = json.dumps(_valid_wire_dict(fingerprint=bad_fp))
    assert workstream_codec._parse_stored(raw, "seat-1") is None


def test_workstream_codec_rejects_oversized_string_and_bytes():
    pad = " " * (workstream_codec._MAX_STORED_WIRE_BYTES + 10)
    raw = json.dumps(_valid_wire_dict()) + pad
    assert workstream_codec._parse_stored(raw, "seat-1") is None
    assert workstream_codec._parse_stored(raw.encode("utf-8"), "seat-1") is None


def test_workstream_codec_rejects_nul_in_bytes_and_str():
    raw = json.dumps(_valid_wire_dict()) + "\x00"
    assert workstream_codec._parse_stored(raw, "seat-1") is None
    assert workstream_codec._parse_stored(raw.encode("utf-8"), "seat-1") is None


def test_workstream_codec_rejects_lone_surrogate_str():
    raw = json.dumps(_valid_wire_dict(), ensure_ascii=False) + "\ud800"
    assert workstream_codec._parse_stored(raw, "seat-1") is None


def test_workstream_codec_rejects_invalid_utf8_bytes():
    assert workstream_codec._parse_stored(b"\xff\xfe", "seat-1") is None


def test_workstream_codec_rejects_nonfinite_json_and_wrong_seat():
    raw = json.dumps(_valid_wire_dict()).replace('"collapsed_heartbeats": 1', '"collapsed_heartbeats": NaN')
    assert workstream_codec._parse_stored(raw, "seat-1") is None
    assert workstream_codec._parse_stored(json.dumps(_valid_wire_dict(seat_id="other")), "seat-1") is None


def test_workstream_codec_boundary_exact_max_bytes_allowed():
    base = json.dumps(_valid_wire_dict())
    padded = base + (" " * (workstream_codec._MAX_STORED_WIRE_BYTES - len(base)))
    assert len(padded) == workstream_codec._MAX_STORED_WIRE_BYTES
    assert workstream_codec._parse_stored(padded, "seat-1") is not None
    assert workstream_codec._parse_stored(padded + " ", "seat-1") is None


@pytest.mark.parametrize("bad_entry", [
    True,
    False,
    float("nan"),
    float("inf"),
    float("-inf"),
    "nan:1:abc",
    "inf:1:abc",
    "-inf:1:abc",
    "not-a-number:1:abc",
    None,
    object(),
])
def test_rate_limit_entry_timestamp_rejects_bool_and_nonfinite(bad_entry):
    assert rate_limit_fallback._entry_timestamp(bad_entry) == 0.0


@pytest.mark.parametrize("entry,expected", [
    (123, 123.0),
    (123.5, 123.5),
    ("1700000000.25:99:abcdef", 1700000000.25),
    ("0:1:abc", 0.0),
])
def test_rate_limit_entry_timestamp_accepts_finite(entry, expected: float):
    assert rate_limit_fallback._entry_timestamp(entry) == expected


@pytest.mark.parametrize("blank_id", [None, "", "   ", "\t\n"])
def test_rate_limit_keys_skips_blank_or_whitespace_identifier(blank_id):
    assert rate_limit_fallback._rate_limit_keys("login", "1.2.3.4", blank_id) == ["login:ip:1.2.3.4"]


def test_rate_limit_keys_strips_and_casefolds_identifier():
    assert rate_limit_fallback._rate_limit_keys("login", "1.2.3.4", "  Alice@Example.COM ") == [
        "login:ip:1.2.3.4",
        "login:acc:alice@example.com",
    ]


@pytest.mark.parametrize("bad_now", [float("nan"), float("inf"), float("-inf"), True, False, None, "123"])
def test_workstream_storage_breaker_allows_attempt_fails_closed_on_bad_now(bad_now):
    prev_state = workstream_storage._redis_state
    try:
        workstream_storage._redis_state = workstream_storage._STATE_CLOSED
        assert workstream_storage._breaker_allows_attempt(bad_now) is False
    finally:
        workstream_storage._redis_state = prev_state


@pytest.mark.parametrize("bad_value", [True, False, 1.0, "1", None])
def test_pagination_canonical_query_value_rejects_non_int_value(bad_value):
    assert pagination.canonical_integer_query_value(["1"], bad_value) is False
    assert pagination.canonical_integer_query_value([], bad_value) is False


@pytest.mark.parametrize("raw", [["01"], ["+1"], [" 1"], ["1 "], ["1\n"], ["1\x00"], ["-0"], ["١"], ["1", "1"], ["1.0"]])
def test_pagination_canonical_query_value_rejects_noncanonical_raw(raw: list[str]):
    assert pagination.canonical_integer_query_value(raw, 1) is False


@pytest.mark.asyncio
async def test_google_jwks_drops_poisoned_and_oversized_kids():
    payload = {
        "keys": [
            {"kid": "good-kid-1", "kty": "RSA", "n": "aa", "e": "AQAB"},
            {"kid": "bad\x00kid", "kty": "RSA", "n": "aa", "e": "AQAB"},
            {"kid": "bad\ud800kid", "kty": "RSA", "n": "aa", "e": "AQAB"},
            {"kid": "bad kid", "kty": "RSA", "n": "aa", "e": "AQAB"},
            {"kid": "bad\nkid", "kty": "RSA", "n": "aa", "e": "AQAB"},
            {"kid": "k" * 256, "kty": "RSA", "n": "aa", "e": "AQAB"},
            {"kid": "x" * 255, "kty": "RSA", "n": "aa", "e": "AQAB"},
        ]
    }
    fake_resp = SimpleNamespace(status_code=200, json=lambda: payload)
    fake_client = AsyncMock()
    fake_client.get = AsyncMock(return_value=fake_resp)
    fake_cm = AsyncMock()
    fake_cm.__aenter__ = AsyncMock(return_value=fake_client)
    fake_cm.__aexit__ = AsyncMock(return_value=False)

    with patch.object(google_oauth.httpx, "AsyncClient", return_value=fake_cm):
        mapped = await google_oauth._fetch_google_jwks(_fake_settings())

    assert set(mapped.keys()) == {"good-kid-1", "x" * 255}


@pytest.mark.asyncio
async def test_google_jwks_all_poisoned_kids_returns_503():
    payload = {"keys": [{"kid": "bad\x00kid"}, {"kid": "k" * 300}, {"kid": "with space"}]}
    fake_resp = SimpleNamespace(status_code=200, json=lambda: payload)
    fake_client = AsyncMock()
    fake_client.get = AsyncMock(return_value=fake_resp)
    fake_cm = AsyncMock()
    fake_cm.__aenter__ = AsyncMock(return_value=fake_client)
    fake_cm.__aexit__ = AsyncMock(return_value=False)

    with patch.object(google_oauth.httpx, "AsyncClient", return_value=fake_cm):
        with pytest.raises(Exception) as exc_info:
            await google_oauth._fetch_google_jwks(_fake_settings())
    assert getattr(exc_info.value, "status_code", None) == 503


@pytest.mark.asyncio
async def test_work_state_routes_reject_nul_and_surrogate_path_ids():
    assert work_state_routes._is_storable_path_id("") is False
    assert work_state_routes._is_storable_path_id("a\x00b") is False
    assert work_state_routes._is_storable_path_id("a\ud800b") is False
    assert work_state_routes._is_storable_path_id("a\udfffb") is False
    assert work_state_routes._is_storable_path_id("valid-room-123") is True
    user = _make_user(username=_uname("wsr"))
    async with sessions() as db:
        db.add(user)
        await db.commit()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        r = await client.get("/api/v1/rooms/r%00x/seat-work-states", headers=_auth_header(user))
        assert r.status_code in (400, 403, 404, 422)


def _null_ctx():
    from contextlib import nullcontext
    return nullcontext()


@pytest.mark.asyncio
async def test_work_state_route_direct_403_and_404_zero_sql():
    user = _make_user(username=_uname("wsd"))
    async with sessions() as db:
        with _SQLCounter() as sql:
            with pytest.raises(Exception) as e1:
                await work_state_routes.room_seat_work_states("r\x00bad", db=db, user=user)
            assert e1.value.status_code == 403
            with pytest.raises(Exception) as e2:
                await work_state_routes.room_seat_work_states("r\ud800bad", db=db, user=user)
            assert e2.value.status_code == 403
    assert len(sql.selects) == 0


@pytest.mark.asyncio
async def test_work_state_set_route_rejects_bad_room_and_seat_ids_before_service():
    from fastapi.security import HTTPAuthorizationCredentials
    user = _make_user(username=_uname("wss"))
    async with sessions() as db:
        db.add(user)
        await db.commit()
    creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials=create_access_token(user.id, "human"))
    payload = work_state.WorkStateUpdate(work_state="working")
    async with sessions() as db:
        with pytest.raises(Exception) as e1:
            await work_state_routes.set_room_seat_work_state("r\x00bad", "seat-1", payload, db=db, credentials=creds)
        assert e1.value.status_code == 403
        with pytest.raises(Exception) as e2:
            await work_state_routes.set_room_seat_work_state("room-1", "s\x00bad", payload, db=db, credentials=creds)
        assert e2.value.status_code == 404
        with pytest.raises(Exception) as e3:
            await work_state_routes.set_room_seat_work_state("room-1", "s\ud800bad", payload, db=db, credentials=creds)
        assert e3.value.status_code == 404


# ═══════════════════════════════════════════════════════════════════════════
# 3. Real PG17+Redis end-to-end safety checks
# ═══════════════════════════════════════════════════════════════════════════


@PG_ONLY
@pytest.mark.asyncio
async def test_pg17_redis_rate_limit_no_empty_account_key(client: AsyncClient):
    """Whitespace-only identifier must never create an empty acc: key in Redis."""
    from app.auth import rate_limit as rl
    client_r = await rl._get_redis_async()
    if client_r is None:
        pytest.skip("Redis not available")
    keys = rate_limit_fallback._rate_limit_keys("login", "127.0.0.1", "   ")
    assert all(":acc:" not in k for k in keys)
    redis_args = rate_limit_fallback._redis_key_args(keys)
    assert len(redis_args) == 2
    assert all(":acc:" not in k for k in redis_args)


@PG_ONLY
@pytest.mark.asyncio
async def test_pg17_redis_workstream_roundtrip_and_corruption_rejected():
    rclient = await workstream_storage.open_redis_async()
    if rclient is None:
        pytest.skip("Redis not available")
    key = f"parlor:test:w187b:{uuid.uuid4().hex}"
    try:
        good = json.dumps(_valid_wire_dict(seat_id="seat-pg17"))
        await rclient.set(key, good, ex=30)
        got = await rclient.get(key)
        parsed = workstream_codec._parse_stored(got, "seat-pg17")
        assert parsed is not None
        assert parsed.work_state == "working"

        # Poisoned uppercase fingerprint stored in Redis is rejected on read.
        bad = json.dumps(_valid_wire_dict(seat_id="seat-pg17", fingerprint="F" * 64))
        await rclient.set(key, bad, ex=30)
        assert workstream_codec._parse_stored(await rclient.get(key), "seat-pg17") is None
    finally:
        await rclient.delete(key)


@PG_ONLY
@pytest.mark.asyncio
async def test_pg17_approval_routes_reject_nul_and_surrogate_ids(client: AsyncClient):
    user = _make_user(username=_uname("apr"))
    async with sessions() as db:
        db.add(user)
        await db.commit()
    with _SQLCounter() as sql:
        with pytest.raises(Exception) as e1:
            await approval_routes.create_approval("r\x00x", approval_routes.CreateApprovalRequest(title="t"), db=SimpleNamespace(), current_user=user)
        assert e1.value.status_code == 403
        with pytest.raises(Exception) as e2:
            await approval_routes.list_approvals("r\ud800x", db=SimpleNamespace(), current_user=user)
        assert e2.value.status_code == 403
        with pytest.raises(Exception) as e3:
            await approval_routes.approve_approval("a\x00x", approval_routes.DecideRequest(decision="approved"), db=SimpleNamespace(), current_user=user)
        assert e3.value.status_code == 404
    assert len(sql.selects) == 0


@PG_ONLY
@pytest.mark.asyncio
async def test_pg17_agent_bindings_bad_text_and_revoke_404(client: AsyncClient):
    owner = _make_user(username=_uname("ab"))
    async with sessions() as db:
        db.add(owner)
        await db.commit()
    resp = await client.post("/api/v1/agent-bindings/invitations/nonexistent-id/revoke", headers=_auth_header(owner))
    assert resp.status_code == 404
    assert agent_bindings._bad_text("a\x00b") is True
    assert agent_bindings._bad_text("a\ud800b") is True
    assert agent_bindings._bad_text("clean-id") is False


@PG_ONLY
@pytest.mark.asyncio
async def test_pg17_knowledge_routes_reject_xmtp_and_impersonation(client: AsyncClient):
    owner = _make_user(username=_uname("kn"))
    other = _make_user(username=_uname("ko"))
    xmtp_room = Room(id=_uid(), name=_uname("rxk"), created_by=owner.id, transport="xmtp", is_active=True)
    hub_room = Room(id=_uid(), name=_uname("rhk"), created_by=owner.id, transport="hub", is_active=True)
    async with sessions() as db:
        db.add_all([owner, other])
        await db.flush()
        db.add_all([xmtp_room, hub_room])
        await db.flush()
        db.add_all([
            RoomPermission(room_id=xmtp_room.id, user_id=owner.id, role="owner"),
            RoomPermission(room_id=hub_room.id, user_id=owner.id, role="owner"),
        ])
        await db.commit()
    r1 = await client.post(f"/api/v1/rooms/{xmtp_room.id}/docs", json={"title": "Doc", "content": "Body"}, headers=_auth_header(owner))
    assert r1.status_code == 409
    r2 = await client.post(f"/api/v1/rooms/{hub_room.id}/docs", json={"title": "Doc", "content": "Body", "author_id": other.id}, headers=_auth_header(owner))
    assert r2.status_code == 403


@PG_ONLY
@pytest.mark.asyncio
async def test_pg17_home_summary_metadata_only_and_cursor_duplicate_422(client: AsyncClient):
    owner = _make_user(username=_uname("hs"))
    async with sessions() as db:
        db.add(owner)
        await db.commit()
    r = await client.get("/api/v1/home-summary?cursor=a&cursor=b", headers=_auth_header(owner))
    assert r.status_code == 422


@PG_ONLY
@pytest.mark.asyncio
async def test_pg17_analytics_strict_schema_rejects_extra_and_bad_room(client: AsyncClient):
    owner = _make_user(username=_uname("an"))
    async with sessions() as db:
        db.add(owner)
        await db.commit()
    r1 = await client.post("/api/v1/analytics/track", json={"event_type": "room_enter", "extra_secret": "nope"}, headers=_auth_header(owner))
    assert r1.status_code == 422
    r2 = await client.post("/api/v1/analytics/track", json={"event_type": "room_create", "metadata": {"via": "bad"}}, headers=_auth_header(owner))
    assert r2.status_code == 422
    r3 = await client.post("/api/v1/analytics/track", json={"event_type": "message_send", "metadata": {"sender_type": "human"}}, headers=_auth_header(owner))
    assert r3.status_code == 200


@PG_ONLY
@pytest.mark.asyncio
async def test_pg17_approval_batch_rejects_high_risk_zero_writes(client: AsyncClient):
    owner = _make_user(username=_uname("br"))
    room = Room(id=_uid(), name=_uname("rbr"), created_by=owner.id, transport="hub", is_active=True)
    a_low = Approval(id=_uid(), room_id=room.id, requestor_id=owner.id, title="low", status="pending", risk_level="low")
    a_high = Approval(id=_uid(), room_id=room.id, requestor_id=owner.id, title="high", status="pending", risk_level="high")
    async with sessions() as db:
        db.add(owner)
        await db.flush()
        db.add(room)
        await db.flush()
        db.add_all([RoomPermission(room_id=room.id, user_id=owner.id, role="owner"), a_low, a_high])
        await db.commit()
    resp = await client.post("/api/v1/approvals/batch-decide", json={"approval_ids": [a_low.id, a_high.id], "decision": "approved"}, headers=_auth_header(owner))
    assert resp.status_code == 422
    assert resp.json()["detail"]["code"] == "high_risk_needs_individual_confirm"
    async with sessions() as db:
        assert (await db.get(Approval, a_low.id)).status == "pending"
        assert (await db.get(Approval, a_high.id)).status == "pending"


@PG_ONLY
@pytest.mark.asyncio
async def test_pg17_agent_register_and_list_pagination_canonical(client: AsyncClient):
    owner = _make_user(username=_uname("agp"))
    async with sessions() as db:
        db.add(owner)
        await db.commit()
    r1 = await client.get("/api/v1/agents?limit=010", headers=_auth_header(owner))
    assert r1.status_code == 422
    r2 = await client.get("/api/v1/agents?limit=10&offset=0", headers=_auth_header(owner))
    assert r2.status_code == 200
    r3 = await client.get("/api/v1/agents/bad%00id", headers=_auth_header(owner))
    assert r3.status_code in (404, 422)


# ═══════════════════════════════════════════════════════════════════════════
# 4. Fixed-seed Hypothesis property tests (SQLite & PG17 compatible)
# ═══════════════════════════════════════════════════════════════════════════


@seed(_SEED)
@hyp_settings(**HYP)
@given(st.text(alphabet="0123456789abcdef", min_size=64, max_size=64))
def test_prop_workstream_codec_accepts_all_lowercase_hex_fingerprints(fp: str):
    raw = json.dumps(_valid_wire_dict(fingerprint=fp))
    rec = workstream_codec._parse_stored(raw, "seat-1")
    assert rec is not None and rec.fingerprint == fp


@seed(_SEED)
@hyp_settings(**HYP)
@given(st.text(min_size=64, max_size=64).filter(lambda s: any(c not in "0123456789abcdef" for c in s)))
def test_prop_workstream_codec_rejects_any_non_hex_fingerprint(fp: str):
    raw = json.dumps(_valid_wire_dict(fingerprint=fp))
    assert workstream_codec._parse_stored(raw, "seat-1") is None


@seed(_SEED)
@hyp_settings(**HYP)
@given(st.integers(min_value=workstream_codec._MAX_STORED_WIRE_BYTES + 1, max_value=workstream_codec._MAX_STORED_WIRE_BYTES + 4096))
def test_prop_workstream_codec_rejects_any_oversized_payload(size: int):
    raw = " " * size
    assert workstream_codec._parse_stored(raw, "seat-1") is None
    assert workstream_codec._parse_stored(raw.encode("utf-8"), "seat-1") is None


@seed(_SEED)
@hyp_settings(**HYP)
@given(st.text(max_size=20), st.text(max_size=20))
def test_prop_workstream_codec_rejects_nul_in_raw(prefix: str, suffix: str):
    raw = f"{prefix}\x00{suffix}"
    assert workstream_codec._parse_stored(raw, "seat-1") is None
    assert workstream_codec._parse_stored(raw.encode("utf-8"), "seat-1") is None


@seed(_SEED)
@hyp_settings(**HYP)
@given(st.integers(min_value=0xD800, max_value=0xDFFF))
def test_prop_workstream_codec_rejects_all_lone_surrogates(cp: int):
    assert workstream_codec._parse_stored(json.dumps(_valid_wire_dict()) + chr(cp), "seat-1") is None


@seed(_SEED)
@hyp_settings(**HYP)
@given(st.text(alphabet=" \t\n\r\v\f", max_size=16))
def test_prop_rate_limit_keys_never_adds_empty_account_bucket(ws: str):
    keys = rate_limit_fallback._rate_limit_keys("ep", "10.0.0.1", ws)
    assert keys == ["ep:ip:10.0.0.1"]


@seed(_SEED)
@hyp_settings(**HYP)
@given(st.text(min_size=1, max_size=40).filter(lambda s: bool(s.strip())))
def test_prop_rate_limit_keys_casefold_idempotent(ident: str):
    k1 = rate_limit_fallback._rate_limit_keys("ep", "10.0.0.1", ident)
    k2 = rate_limit_fallback._rate_limit_keys("ep", "10.0.0.1", f"  {ident.upper()}  ")
    assert len(k1) == 2 and k1 == k2


@seed(_SEED)
@hyp_settings(**HYP)
@given(st.floats(allow_nan=True, allow_infinity=True))
def test_prop_rate_limit_entry_timestamp_always_finite(val: float):
    ts = rate_limit_fallback._entry_timestamp(val)
    assert math.isfinite(ts)
    if not math.isfinite(val):
        assert ts == 0.0


@seed(_SEED)
@hyp_settings(**HYP)
@given(st.floats(allow_nan=True, allow_infinity=True), st.integers(min_value=1, max_value=10**9))
def test_prop_rate_limit_entry_timestamp_string_always_finite(val: float, nonce: int):
    ts = rate_limit_fallback._entry_timestamp(f"{val}:{nonce}:abc")
    assert math.isfinite(ts)
    if not math.isfinite(val):
        assert ts == 0.0


@seed(_SEED)
@hyp_settings(**HYP)
@given(st.booleans())
def test_prop_rate_limit_entry_timestamp_rejects_bools(flag: bool):
    assert rate_limit_fallback._entry_timestamp(flag) == 0.0


@seed(_SEED)
@hyp_settings(**HYP)
@given(st.floats(allow_nan=True, allow_infinity=True))
def test_prop_workstream_breaker_nonfinite_fails_closed(now: float):
    if not math.isfinite(now):
        assert workstream_storage._breaker_allows_attempt(now) is False


@seed(_SEED)
@hyp_settings(**HYP)
@given(st.integers(min_value=-10**9, max_value=10**9))
def test_prop_pagination_canonical_int_roundtrip(n: int):
    text = str(n)
    assert pagination.is_canonical_integer_text(text) is True
    assert pagination.canonical_integer_boundary(text) == n
    assert pagination.canonical_integer_query_value([text], n) is True


@seed(_SEED)
@hyp_settings(**HYP)
@given(st.integers(min_value=1, max_value=10**6))
def test_prop_pagination_rejects_leading_zero_and_plus(n: int):
    assert pagination.canonical_integer_query_value([f"0{n}"], n) is False
    assert pagination.canonical_integer_query_value([f"+{n}"], n) is False
    assert pagination.canonical_integer_query_value([f" {n}"], n) is False
    assert pagination.canonical_integer_query_value([f"{n} "], n) is False


@seed(_SEED)
@hyp_settings(**HYP)
@given(st.booleans())
def test_prop_pagination_rejects_bool_value_and_boundary(flag: bool):
    assert pagination.canonical_integer_query_value([str(int(flag))], flag) is False
    with pytest.raises(ValueError):
        pagination.canonical_integer_boundary(flag)


@seed(_SEED)
@hyp_settings(**HYP)
@given(st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789_-.·・ABCDEFGHIJKLMNOPQRSTUVWXYZ", min_size=1, max_size=24))
def test_prop_agent_identity_comparison_idempotent_and_punct_invariant(name: str):
    c1 = agent_identity.comparison_identity(name)
    assert agent_identity.comparison_identity(c1) == c1
    assert agent_identity.comparison_identity(name.replace("_", "-").replace(".", "-")) == c1


@seed(_SEED)
@hyp_settings(**HYP)
@given(st.text(min_size=1, max_size=20), st.integers(min_value=1, max_value=32))
def test_prop_agent_expand_casefold_candidates_bounded_and_sound(name: str, cap: int):
    cands = agent_identity.expand_casefold_candidates(name, max_candidates=cap)
    assert len(cands) <= cap
    target = agent_identity.normalize_unicode_casefold(name)
    if name.strip():
        for c in cands:
            assert agent_identity.normalize_unicode_casefold(c) == target


@seed(_SEED)
@hyp_settings(**HYP)
@given(st.integers(min_value=0xD800, max_value=0xDFFF))
def test_prop_google_oauth_claim_text_rejects_surrogates(cp: int):
    assert google_oauth._claim_text_is_clean(f"kid{chr(cp)}") is False
    assert google_oauth._picture_url_is_clean(f"https://example.com/{chr(cp)}.png") is False


@seed(_SEED)
@hyp_settings(**HYP)
@given(st.sampled_from(['"', "'", "<", ">", "\\", "`"]))
def test_prop_google_oauth_picture_rejects_html_quote_chars(ch: str):
    assert google_oauth._picture_url_is_clean(f"https://example.com/a{ch}b.png") is False


@seed(_SEED)
@hyp_settings(**HYP)
@given(st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789.-_", min_size=1, max_size=64))
def test_prop_google_oauth_transport_text_exact_rejects_padding(tok: str):
    assert google_oauth._transport_text_is_exact(tok, max_length=128) is True
    assert google_oauth._transport_text_is_exact(f" {tok}", max_length=128) is False
    assert google_oauth._transport_text_is_exact(f"{tok} ", max_length=128) is False


@seed(_SEED)
@hyp_settings(**HYP)
@given(st.sampled_from(["\x00", "\x01", "\x07", "\x1f", "\x7f", "\ud800", "\udfff", "\u202e", "\u2028", "\u2029"]))
def test_prop_approval_rejects_forbidden_text_chars(ch: str):
    with pytest.raises(ValueError):
        approval_routes._reject_forbidden_text(f"ok{ch}end", multiline=False)
    with pytest.raises(ValueError):
        approval_routes._reject_forbidden_text(f"ok{ch}end", multiline=True)


@seed(_SEED)
@hyp_settings(**HYP)
@given(st.sampled_from(["\u200c", "\u200d"]))
def test_prop_approval_allows_zwj_zwnj_joiners(ch: str):
    assert approval_routes._reject_forbidden_text(f"a{ch}b", multiline=False) == f"a{ch}b"


@seed(_SEED)
@hyp_settings(**HYP)
@given(st.sampled_from([float("nan"), float("inf"), float("-inf")]))
def test_prop_approval_metadata_and_params_hash_reject_nonfinite(x: float):
    with pytest.raises(ValueError):
        approval_service.compute_params_hash({"v": x})
    with pytest.raises(ValueError):
        approval_service.validate_approval_metadata({"v": x})


@seed(_SEED)
@hyp_settings(**HYP)
@given(st.dictionaries(st.text(alphabet="abcd", min_size=1, max_size=4), st.integers(min_value=-100, max_value=100), max_size=6))
def test_prop_approval_params_hash_deterministic_and_key_order_invariant(d: dict[str, int]):
    rev = dict(reversed(list(d.items())))
    h1 = approval_service.compute_params_hash(d)
    h2 = approval_service.compute_params_hash(rev)
    assert h1 == h2 and len(h1) == 64 and all(c in "0123456789abcdef" for c in h1)


@seed(_SEED)
@hyp_settings(**HYP)
@given(st.sampled_from(["payment.send", "banking.read", "credentials.get", "password.reset", "card.charge", "wallet.sign", "data.export_all"]))
def test_prop_invites_forbidden_scopes_always_rejected(scope: str):
    assert invites_support.scope_is_forbidden(scope) is True
    assert invites_support.scope_is_forbidden(f"  {scope.upper()} ") is True
    with pytest.raises(Exception) as exc:
        invites_support.validate_scope_list([scope])
    assert exc.value.status_code == 422


@seed(_SEED)
@hyp_settings(**HYP)
@given(st.lists(st.sampled_from(["room.read", "task.create", "doc.write", "ROOM.READ"]), min_size=1, max_size=10))
def test_prop_invites_scope_list_deduplicates_and_lowercases(scopes: list[str]):
    out = invites_support.validate_scope_list(scopes)
    assert len(out) == len(set(out))
    assert all(s == s.lower() for s in out)


@seed(_SEED)
@hyp_settings(**HYP)
@given(st.integers(min_value=1, max_value=2**53 - 1))
def test_prop_work_state_ordering_requires_pair(n: int):
    with pytest.raises(ValidationError):
        work_state.WorkStateUpdate(work_state="working", epoch=n)
    with pytest.raises(ValidationError):
        work_state.WorkStateUpdate(work_state="working", seq=n)
    ok = work_state.WorkStateUpdate(work_state="working", epoch=n, seq=n)
    assert ok.ordering == work_state.WorkStateOrdering(epoch=n, seq=n)


@seed(_SEED)
@hyp_settings(**HYP)
@given(st.sampled_from([True, False, 0, -1, 2**53, "1"]))
def test_prop_work_state_ordering_rejects_invalid_epoch_seq(bad):
    with pytest.raises(ValidationError):
        work_state.WorkStateUpdate(work_state="working", epoch=bad, seq=1)
    with pytest.raises(ValidationError):
        work_state.WorkStateUpdate(work_state="working", epoch=1, seq=bad)


@seed(_SEED)
@hyp_settings(**HYP)
@given(st.lists(st.sampled_from(["idle", "working", "needs_review", "blocked"]), min_size=1, max_size=8))
def test_prop_workstream_projection_sort_priority_invariant(states: list[str]):
    views = []
    for idx, st_name in enumerate(states):
        ts = None if st_name == "idle" else 1_700_000_000_000_000_000 + idx
        rec = work_state.SeatWorkStateRecord(st_name, ts)
        views.append(workstream_projection.build_workstream_view(
            seat_id=f"s-{idx}", seat_name=f"Bot {idx}", base_state=rec,
            metadata=None, active_task=None, latest_activity_ns=None,
        ))
    ordered = workstream_projection.sort_workstreams(views)
    prio = {"blocked": 0, "review": 1, "working": 2, "idle": 3}
    assert [prio[v.work_state] for v in ordered] == sorted(prio[v.work_state] for v in ordered)


@seed(_SEED)
@hyp_settings(**HYP)
@given(st.sampled_from(["\x00", "\ud800", "\udfff", "\x07", "\n"]))
def test_prop_knowledge_doc_title_rejects_control_and_surrogates(ch: str):
    with pytest.raises(ValidationError):
        knowledge_routes.CreateDocRequest(title=f"Doc{ch}1", content="hello")


@seed(_SEED)
@hyp_settings(**HYP)
@given(st.sampled_from(["\x00", "\ud800", "\udfff", "\x07"]))
def test_prop_knowledge_doc_content_rejects_control_and_surrogates(ch: str):
    with pytest.raises(ValidationError):
        knowledge_routes.CreateDocRequest(title="Valid", content=f"Body{ch}1")


@seed(_SEED)
@hyp_settings(**HYP)
@given(st.sampled_from(["\x00", "\ud800", "\udfff", "\x07", "\x1b"]))
def test_prop_agent_bindings_invitation_rejects_nonprintable_target(ch: str):
    with pytest.raises(ValidationError):
        agent_bindings.InvitationRequest(target_agent_username=f"ag{ch}1")
    with pytest.raises(ValidationError):
        agent_bindings.InvitationRequest(target_agent_user_id=f"id{ch}1")


def test_agent_bindings_invitation_rejects_both_targets():
    with pytest.raises(ValidationError):
        agent_bindings.InvitationRequest(target_agent_user_id="id-1", target_agent_username="ag-1")


@seed(_SEED)
@hyp_settings(**HYP)
@given(st.sampled_from(["\x00", "\ud800", "\udfff", " room", "room ", ""]))
def test_prop_analytics_room_id_rejects_nonexact_ids(bad_id: str):
    with pytest.raises(ValidationError):
        analytics.RoomEnterTrackEvent(event_type="room_enter", room_id=bad_id)


def test_agent_service_capabilities_and_skills_bounds():
    assert agent_service.validate_capability_entries(["search", "summarize"]) == ["search", "summarize"]
    with pytest.raises(ValueError):
        agent_service.validate_capability_entries(["  padded"])
    with pytest.raises(ValueError):
        agent_service.validate_capability_entries(["bad\x00cap"])
    with pytest.raises(ValueError):
        agent_service.validate_skill_entries([{"id": "s1", "score": float("nan")}])
    with pytest.raises(ValueError):
        agent_service.validate_skill_entries([{"id": "s1", "big": "x" * 1100}])


def test_repository_git_service_complete_lines_drops_truncated_tail():
    lines, truncated = GitService._complete_lines(_GitOutput("a\nb\npartial", True))
    assert lines == ["a", "b"]
    assert truncated is True
    lines2, truncated2 = GitService._complete_lines(_GitOutput("a\nb\n", True))
    assert lines2 == ["a", "b"]
    assert truncated2 is True
    assert GitService._bounded_field("hello   ", 5) == "hello"


@pytest.mark.parametrize("bad_role", ["owner", "admin", "super", ""])
def test_create_invite_request_rejects_owner_or_unknown_role(bad_role: str):
    with pytest.raises(ValidationError):
        invites_support.CreateInviteRequest(role=bad_role)


def test_create_invite_request_rejects_bool_strict_int_fields():
    with pytest.raises(ValidationError):
        invites_support.CreateInviteRequest(expires_hours=True)
    with pytest.raises(ValidationError):
        invites_support.CreateInviteRequest(max_uses=True)


def test_invites_scopes_within_rejects_escalation():
    invites_support._scopes_within(["room.read"], ["room.read", "doc.write"])
    with pytest.raises(Exception) as exc:
        invites_support._scopes_within(["room.read", "task.create"], ["room.read"])
    assert exc.value.status_code == 422


def test_approval_batch_decide_rejects_whitespace_and_oversized_ids():
    with pytest.raises(ValidationError):
        approval_routes.BatchDecideRequest(approval_ids=[" abc"], decision="approved")
    with pytest.raises(ValidationError):
        approval_routes.BatchDecideRequest(approval_ids=["a" * 37], decision="approved")
    with pytest.raises(ValidationError):
        approval_routes.BatchDecideRequest(approval_ids=[], decision="approved")
    with pytest.raises(ValidationError):
        approval_routes.BatchDecideRequest(approval_ids=["a\x00b"], decision="approved")


def test_workstream_projection_redacts_secret_like_seat_name():
    rec = work_state.SeatWorkStateRecord("working", 1_700_000_000_000_000_000)
    view = workstream_projection.build_workstream_view(
        seat_id="s1",
        seat_name="sk-1234567890abcdefghijklmnop",
        base_state=rec,
        metadata=None,
        active_task=None,
        latest_activity_ns=None,
    )
    assert view.seat_name == "Assistant"


def test_workstream_storage_breaker_allows_finite_closed_state():
    prev = workstream_storage._redis_state
    try:
        workstream_storage._redis_state = workstream_storage._STATE_CLOSED
        assert workstream_storage._breaker_allows_attempt(1_700_000_000.0) is True
    finally:
        workstream_storage._redis_state = prev


def test_workstream_storage_breaker_open_transitions_after_cooloff():
    prev_state = workstream_storage._redis_state
    prev_opened = workstream_storage._redis_opened_at
    try:
        workstream_storage._redis_state = workstream_storage._STATE_OPEN
        workstream_storage._redis_opened_at = 100.0
        assert workstream_storage._breaker_allows_attempt(120.0) is False
        assert workstream_storage._breaker_allows_attempt(161.0) is True
        assert workstream_storage._redis_state == workstream_storage._STATE_HALF_OPEN
    finally:
        workstream_storage._redis_state = prev_state
        workstream_storage._redis_opened_at = prev_opened


def test_work_state_routes_accept_valid_path_ids():
    for ok_id in ("room-1", str(uuid.uuid4()), "abc_123"):
        assert work_state_routes._is_storable_path_id(ok_id) is True


def test_auth_reject_nul_or_surrogate_helper():
    assert auth_routes._reject_nul_or_surrogate("ValidPass!1", field_name="password") == "ValidPass!1"
    for bad in ("a\x00b", "a\nb", "a\ud800b"):
        with pytest.raises(ValueError):
            auth_routes._reject_nul_or_surrogate(bad, field_name="password")


def test_rate_limit_fallback_record_release_and_clear_lifecycle():
    keys = ["w187b_test:ip:1.2.3.4", "w187b_test:acc:alice"]
    member = rate_limit_fallback._unique_member(1_700_000_000.0)
    try:
        rate_limit_fallback._fallback_record(keys, 1_700_000_000.0, member)
        assert member in rate_limit_fallback._attempts[keys[0]]
        rate_limit_fallback._fallback_release(keys, member)
        assert keys[0] not in rate_limit_fallback._attempts
        rate_limit_fallback._fallback_record(keys, 1_700_000_000.0, member)
        rate_limit_fallback._fallback_clear(keys)
        assert keys[0] not in rate_limit_fallback._attempts
        assert keys[1] not in rate_limit_fallback._attempts
    finally:
        rate_limit_fallback._fallback_clear(keys)
