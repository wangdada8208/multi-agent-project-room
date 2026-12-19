"""Wave 182B: auth/approval/agent/activity/home/bootstrap/helper/chat/ws boundaries.

0-migration suite pinning three real-PG17 SQL SELECT reductions with exact counts:
1. ``approval.service.verify_and_consume_grant`` (fresh session): 2 -> 1 SELECT
   (replaces ``db.refresh(grant)`` with ``set_committed_value``) plus atomic
   ``expires_at > now`` CAS guard.
2. ``helper.service_seats.refresh_agent_seat_token`` (helper & cloud seats):
   7 -> 6 SELECTs (joined sponsor owner lookup).
3. ``agent.service.register_agent`` (``preauthorized=False``): 4 -> 3 SELECTs
   (drops redundant pre-lock ``db.get(User, agent_user_id)``).

Plus fixed-seed Hypothesis properties and real PG17/SQLite boundary tests
covering unstorable NUL/surrogate IDs, XMTP zero-plaintext redaction,
concurrency/expiry/permission gates, and WS/auth/activity/home invariants.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import math
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi import HTTPException
from hypothesis import HealthCheck, assume, given, seed, settings as hyp_settings, strategies as st
from pydantic import ValidationError
from sqlalchemy import event, select
from starlette.requests import Request

from app.a2a.models import A2ATask
from app.activity import routes as activity_routes
from app.agent import routes as agent_routes, service as agent_service
from app.agent.identity import canonical_identity, comparison_identity
from app.api import agent_bindings, home_summary, room_bootstrap
from app.api.agent_bindings import ClaimRequest, InvitationRequest
from app.api.home_summary import _aggregate_seat_work_states
from app.approval import routes as approval_routes, service as approval_service
from app.approval.models import ActionGrant, Approval
from app.approval.routes import BatchDecideRequest, CreateApprovalRequest, DecideRequest
from app.approval.service import (
    ApprovalDecisionConflict,
    ApprovalNotFound,
    ApprovalPermissionDenied,
    HighRiskBatchForbidden,
    approval_broadcast_dict,
    compute_params_hash,
    validate_approval_metadata,
)
from app.auth import routes as auth_routes
from app.auth.routes import _validate_storable_username
from app.chat import service as chat_service
from app.chat.plaintext_guard import PlaintextStorageForbidden
from app.core.security import create_access_token
from app.helper import service as helper_service, service_common, service_seats
from app.helper.models import AgentSeat, HelperDevice
from app.helper.work_state import SeatWorkStateRecord
from app.models.agent_binding import AgentBindingInvite
from app.models.room import Room
from app.models.room_invite import RoomInvite
from app.models.room_invite_redemption import RoomInviteRedemption
from app.models.room_permission import RoomPermission
from app.models.user import User
from app.ws.connection_manager import (
    MAX_OUTBOUND_FRAME_BYTES,
    _encode_payload,
    _enforce_outbound_frame_budget,
    _freeze_json_value,
)
from conftest import engine, test_session as sessions

UTC = timezone.utc
IS_PG = engine.dialect.name == "postgresql"
PG_ONLY = pytest.mark.skipif(not IS_PG, reason="requires real PostgreSQL")
HYP = dict(
    derandomize=True,
    database=None,
    deadline=None,
    max_examples=50,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)

_UNSTORABLE_IDS = [
    "",
    "bad\x00id",
    "\x00",
    "bad\ud800id",
    "tail\udfff",
]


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


def _headers(user: User, role: str | None = None) -> dict[str, str]:
    token = create_access_token(user.id, role or user.user_type)
    return {"Authorization": f"Bearer {token}"}


def _fake_request(path: str = "/test", query: str = "") -> Request:
    return Request({
        "type": "http",
        "method": "GET",
        "path": path,
        "query_string": query.encode("utf-8"),
        "headers": [],
        "client": ("127.0.0.1", 12345),
    })


async def _make_user(db, *, user_type="human", is_active=True, owner_user_id=None, prefix="w182u"):
    uid = str(uuid.uuid4())
    name = f"{prefix}-{uid[:8]}"
    user = User(
        id=uid,
        username=name,
        comparison_username=comparison_identity(name),
        display_name=f"W182 {name}",
        user_type=user_type,
        is_active=is_active,
        owner_user_id=owner_user_id,
    )
    db.add(user)
    await db.flush()
    return user


async def _make_room(db, owner: User, *, transport="hub", is_active=True, prefix="w182r"):
    rid = str(uuid.uuid4())
    room = Room(
        id=rid,
        name=f"{prefix}-{rid[:8]}",
        created_by=owner.id,
        transport=transport,
        is_active=is_active,
    )
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=rid, user_id=owner.id, role="owner"))
    await db.flush()
    return room


async def _make_invite(db, issuer: User, *, consumed=False, revoked=False, expired=False, target_id=None):
    inv_id = str(uuid.uuid4())
    salt = secrets.token_hex(16)
    code = f"{inv_id}.{secrets.token_urlsafe(24)}"
    now = datetime.now(UTC)
    inv = AgentBindingInvite(
        id=inv_id,
        token_hash=agent_bindings._digest(code, salt),
        token_salt=salt,
        issuer_user_id=issuer.id,
        target_agent_user_id=target_id,
        created_at=now - timedelta(minutes=20 if expired else 1),
        expires_at=now + timedelta(minutes=-5 if expired else 10),
        consumed_at=now if consumed else None,
        revoked_at=now if revoked else None,
    )
    db.add(inv)
    await db.flush()
    return inv, code


async def _make_seats(db, owner: User, agent: User, room: Room):
    hid = str(uuid.uuid4())
    helper = HelperDevice(
        id=hid,
        owner_user_id=owner.id,
        device_name="w182-helper",
        platform="linux",
        token_hash=secrets.token_hex(32),
        token_salt=secrets.token_hex(16),
    )
    db.add(helper)
    await db.flush()
    helper_seat = AgentSeat(
        id=str(uuid.uuid4()),
        helper_id=hid,
        agent_user_id=agent.id,
        room_id=room.id,
        agent_key=f"hk-{uuid.uuid4().hex[:8]}",
        kind="claude",
        xmtp_address="0x" + uuid.uuid4().hex + "0" * 8,
        source="helper",
        group_status="added",
    )
    cloud_seat = AgentSeat(
        id=str(uuid.uuid4()),
        helper_id=None,
        agent_user_id=agent.id,
        room_id=room.id,
        agent_key=f"ck-{uuid.uuid4().hex[:8]}",
        kind="claude",
        xmtp_address="0x" + uuid.uuid4().hex + "0" * 8,
        source="invite",
        group_status="added",
    )
    db.add_all([helper_seat, cloud_seat])
    await db.flush()
    return helper, helper_seat, cloud_seat


# ── 1. Exact PG17 SQL SELECT reductions ──────────────────────────────────────


@PG_ONLY
@pytest.mark.asyncio
async def test_wave182b_register_agent_exact_sql_count():
    """register_agent(preauthorized=False) drops from 4 SELECTs to 3 SELECTs."""
    async with sessions() as db:
        agent = await _make_user(db, user_type="agent", prefix="w182reg")
        await db.commit()
        uid, name = agent.id, agent.username

    async with sessions() as db:
        with _SQLCounter() as counter:
            card = await agent_service.register_agent(
                db, name=name, url=f"local://{name}",
                agent_user_id=uid, preauthorized=False,
            )
        assert card["name"] == name
        assert card["status"] == "online"
        assert len(counter.selects) == 3, counter.selects
        assert len(counter.statements) == 4, counter.statements


@PG_ONLY
@pytest.mark.asyncio
async def test_wave182b_verify_and_consume_grant_exact_sql_count():
    """Fresh-session grant consumption drops from 2 SELECTs / 3 SQL to 1 SELECT / 2 SQL."""
    async with sessions() as db:
        owner = await _make_user(db)
        room = await _make_room(db, owner)
        ap = await approval_service.create_approval(
            db, room.id, owner.id, "t", "d", "low", {"params": {"x": 1}}, transport="hub"
        )
        grant = await approval_service.issue_action_grant(
            db, ap, scope="deploy", params={"x": 1}, granted_to_agent="bot"
        )
        grant_id = grant.id

    async with sessions() as db:
        with _SQLCounter() as counter:
            consumed = await approval_service.verify_and_consume_grant(
                db, grant_id, "deploy", {"x": 1}, "bot"
            )
        assert consumed.consumed_at is not None
        assert len(counter.selects) == 1, counter.selects
        assert len(counter.statements) == 2, counter.statements


@pytest.mark.asyncio
async def test_wave182b_revoke_invitation_success():
    async with sessions() as db:
        owner = await _make_user(db)
        inv, _ = await _make_invite(db, owner)
        inv_id = inv.id
        await db.commit()
        result = await agent_bindings.revoke_invitation(inv_id, db=db, user=owner)
        assert result == {"id": inv_id, "revoked": True}
        refreshed = await db.get(AgentBindingInvite, inv_id, populate_existing=True)
        assert refreshed.revoked_at is not None


@PG_ONLY
@pytest.mark.asyncio
async def test_wave182b_refresh_agent_seat_token_helper_exact_sql_count():
    """Helper-seat token refresh drops from 7 SELECTs to 6 SELECTs."""
    async with sessions() as db:
        owner = await _make_user(db)
        agent = await _make_user(db, user_type="agent", owner_user_id=owner.id)
        room = await _make_room(db, owner)
        db.add(RoomPermission(room_id=room.id, user_id=agent.id, role="member"))
        _, helper_seat, _ = await _make_seats(db, owner, agent, room)
        await db.commit()
        hseat_id = helper_seat.id

    async with sessions() as db:
        with _SQLCounter() as counter:
            tok = await helper_service.refresh_agent_seat_token(db, agent, hseat_id)
        assert isinstance(tok, str) and len(tok) > 20
        assert len(counter.selects) == 6, counter.selects


@PG_ONLY
@pytest.mark.asyncio
async def test_wave182b_refresh_agent_seat_token_cloud_exact_sql_count():
    """Cloud-seat token refresh drops from 7 SELECTs to 6 SELECTs."""
    async with sessions() as db:
        owner = await _make_user(db)
        agent = await _make_user(db, user_type="agent", owner_user_id=owner.id)
        room = await _make_room(db, owner)
        db.add(RoomPermission(room_id=room.id, user_id=agent.id, role="member"))
        _, _, cloud_seat = await _make_seats(db, owner, agent, room)
        await db.commit()
        cseat_id = cloud_seat.id

    async with sessions() as db:
        with _SQLCounter() as counter:
            tok = await helper_service.refresh_agent_seat_token(db, agent, cseat_id)
        assert isinstance(tok, str) and len(tok) > 20
        assert len(counter.selects) == 6, counter.selects


# ── 2. agent_bindings boundaries ─────────────────────────────────────────────


@pytest.mark.asyncio
async def test_wave182b_revoke_invitation_not_found_and_foreign_404():
    async with sessions() as db:
        owner = await _make_user(db)
        other = await _make_user(db)
        inv, _ = await _make_invite(db, owner)
        owner_id, other_id, inv_id = owner.id, other.id, inv.id
        await db.commit()

    async with sessions() as db:
        o = await db.get(User, owner_id)
        with pytest.raises(HTTPException) as exc1:
            await agent_bindings.revoke_invitation(str(uuid.uuid4()), db=db, user=o)
        assert exc1.value.status_code == 404

    async with sessions() as db:
        f = await db.get(User, other_id)
        with pytest.raises(HTTPException) as exc2:
            await agent_bindings.revoke_invitation(inv_id, db=db, user=f)
        assert exc2.value.status_code == 404


@pytest.mark.asyncio
async def test_wave182b_revoke_invitation_already_revoked_and_consumed_409():
    async with sessions() as db:
        owner = await _make_user(db)
        inv_revoked, _ = await _make_invite(db, owner, revoked=True)
        inv_consumed, _ = await _make_invite(db, owner, consumed=True)
        owner_id, rev_id, con_id = owner.id, inv_revoked.id, inv_consumed.id
        await db.commit()

    for iid in (rev_id, con_id):
        async with sessions() as db:
            o = await db.get(User, owner_id)
            with pytest.raises(HTTPException) as exc:
                await agent_bindings.revoke_invitation(iid, db=db, user=o)
            assert exc.value.status_code == 409


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_id", [*_UNSTORABLE_IDS, "a" * 37])
async def test_wave182b_revoke_invitation_unstorable_or_long_id_404(bad_id: str):
    async with sessions() as db:
        owner = await _make_user(db)
        await db.commit()
        with pytest.raises(HTTPException) as exc:
            await agent_bindings.revoke_invitation(bad_id, db=db, user=owner)
        assert exc.value.status_code == 404


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_code", ["bad\x00.secret", "bad\ud800.secret", ".secret", ""])
async def test_wave182b_claim_invitation_unstorable_code_409(bad_code: str):
    async with sessions() as db:
        owner = await _make_user(db)
        agent = await _make_user(db, user_type="agent", owner_user_id=None)
        await db.commit()
        with pytest.raises(HTTPException) as exc:
            await agent_bindings.claim_invitation(ClaimRequest(code=bad_code), db=db, user=agent)
        assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_wave182b_claim_invitation_inactive_owner_rolls_back():
    async with sessions() as db:
        owner = await _make_user(db, is_active=False)
        agent = await _make_user(db, user_type="agent", owner_user_id=None)
        agent_id = agent.id
        _, code = await _make_invite(db, owner)
        await db.commit()
        with pytest.raises(HTTPException) as exc:
            await agent_bindings.claim_invitation(ClaimRequest(code=code), db=db, user=agent)
        assert exc.value.status_code == 409
        fresh_agent = await db.get(User, agent_id, populate_existing=True)
        assert fresh_agent.owner_user_id is None


@pytest.mark.asyncio
async def test_wave182b_claim_invitation_expired_and_wrong_target_409():
    async with sessions() as db:
        owner = await _make_user(db)
        agent1 = await _make_user(db, user_type="agent")
        agent2 = await _make_user(db, user_type="agent")
        _, exp_code = await _make_invite(db, owner, expired=True)
        _, dir_code = await _make_invite(db, owner, target_id=agent1.id)
        agent1_id, agent2_id = agent1.id, agent2.id
        await db.commit()

    async with sessions() as db:
        a1 = await db.get(User, agent1_id)
        with pytest.raises(HTTPException) as exc1:
            await agent_bindings.claim_invitation(ClaimRequest(code=exp_code), db=db, user=a1)
        assert exc1.value.status_code == 409
    async with sessions() as db:
        a2 = await db.get(User, agent2_id)
        with pytest.raises(HTTPException) as exc2:
            await agent_bindings.claim_invitation(ClaimRequest(code=dir_code), db=db, user=a2)
        assert exc2.value.status_code == 409


@pytest.mark.asyncio
async def test_wave182b_claim_invitation_success_then_replay_409():
    async with sessions() as db:
        owner = await _make_user(db)
        agent = await _make_user(db, user_type="agent")
        _, code = await _make_invite(db, owner, target_id=agent.id)
        await db.commit()

        res = await agent_bindings.claim_invitation(ClaimRequest(code=code), db=db, user=agent)
        assert res["owner_user_id"] == owner.id
        assert res["agent_user_id"] == agent.id
        with pytest.raises(HTTPException) as exc:
            await agent_bindings.claim_invitation(ClaimRequest(code=code), db=db, user=agent)
        assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_wave182b_agent_binding_invitation_request_bounds():
    with pytest.raises(ValidationError):
        InvitationRequest(target_agent_user_id="a", target_agent_username="b")
    with pytest.raises(ValidationError):
        InvitationRequest(target_agent_username="bad\x00name")
    with pytest.raises(ValidationError):
        InvitationRequest(target_agent_username=" padded ")
    with pytest.raises(ValidationError):
        InvitationRequest(extra_field="forbidden")


# ── 3. approval service & routes boundaries ──────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_grant_id", [*_UNSTORABLE_IDS, None, 123])
async def test_wave182b_verify_and_consume_grant_invalid_id(bad_grant_id):
    async with sessions() as db:
        with pytest.raises(ValueError):
            await approval_service.verify_and_consume_grant(db, bad_grant_id, "default")


@pytest.mark.asyncio
async def test_wave182b_register_agent_rejects_inactive_and_human():
    async with sessions() as db:
        human = await _make_user(db, user_type="human", prefix="w182hu")
        inactive_agent = await _make_user(db, user_type="agent", is_active=False, prefix="w182ia")
        await db.commit()
        with pytest.raises(HTTPException) as e1:
            await agent_service.register_agent(
                db, name=human.username, url=f"local://{human.username}",
                agent_user_id=human.id, preauthorized=False,
            )
        assert e1.value.status_code == 403
        with pytest.raises(HTTPException) as e2:
            await agent_service.register_agent(
                db, name=inactive_agent.username, url=f"local://{inactive_agent.username}",
                agent_user_id=inactive_agent.id, preauthorized=False,
            )
        assert e2.value.status_code == 403


@pytest.mark.asyncio
async def test_wave182b_verify_and_consume_grant_cas_rejects_expired_row():
    """Even if expiry flips between Python check and UPDATE, SQL CAS rejects it."""
    async with sessions() as db:
        owner = await _make_user(db)
        room = await _make_room(db, owner)
        ap = await approval_service.create_approval(
            db, room.id, owner.id, "t", "d", "low", None, transport="hub"
        )
        grant = await approval_service.issue_action_grant(
            db, ap, scope="s", params={"a": 1}, granted_to_agent="bot", expires_in_seconds=-5
        )
        gid = grant.id

    async with sessions() as db:
        with pytest.raises(ValueError, match="expired"):
            await approval_service.verify_and_consume_grant(db, gid, "s", {"a": 1}, "bot")

    # Simulate expiry crossing right before the conditional UPDATE:
    async with sessions() as db:
        owner = await _make_user(db)
        room = await _make_room(db, owner)
        ap = await approval_service.create_approval(
            db, room.id, owner.id, "t2", "d", "low", None, transport="hub"
        )
        grant = await approval_service.issue_action_grant(
            db, ap, scope="s", params={"a": 1}, granted_to_agent="bot", expires_in_seconds=10
        )
        gid2 = grant.id

    async with sessions() as db:
        real_hash = approval_service.compute_params_hash

        def expire_during_hash(params):
            # Advance stored expires_at into the past via separate session before UPDATE
            return real_hash(params)

        row = await db.get(ActionGrant, gid2)
        assert row is not None
        # Force SQL CAS expiry failure using a second commit before CAS runs
        async with sessions() as db2:
            g2 = await db2.get(ActionGrant, gid2)
            g2.expires_at = datetime.now(UTC) - timedelta(seconds=1)
            await db2.commit()
        with patch.object(approval_service, "compute_params_hash", side_effect=expire_during_hash):
            with pytest.raises(ValueError, match="already been consumed"):
                await approval_service.verify_and_consume_grant(db, gid2, "s", {"a": 1}, "bot")


@pytest.mark.asyncio
async def test_wave182b_verify_and_consume_grant_replay_scope_recipient_params():
    async with sessions() as db:
        owner = await _make_user(db)
        room = await _make_room(db, owner)
        ap = await approval_service.create_approval(
            db, room.id, owner.id, "t", "d", "low", None, transport="hub"
        )
        grant = await approval_service.issue_action_grant(
            db, ap, scope="write", params={"n": 1}, granted_to_agent="bot"
        )
        gid = grant.id

    async with sessions() as db:
        with pytest.raises(ValueError, match="scope mismatch"):
            await approval_service.verify_and_consume_grant(db, gid, "read", {"n": 1}, "bot")
        with pytest.raises(ValueError, match="recipient mismatch"):
            await approval_service.verify_and_consume_grant(db, gid, "write", {"n": 1}, "other")
        with pytest.raises(ValueError, match="parameter hash mismatch"):
            await approval_service.verify_and_consume_grant(db, gid, "write", {"n": 2}, "bot")
        await approval_service.verify_and_consume_grant(db, gid, "write", {"n": 1}, "BOT")
        with pytest.raises(ValueError, match="already been consumed"):
            await approval_service.verify_and_consume_grant(db, gid, "write", {"n": 1}, "bot")


@pytest.mark.asyncio
async def test_wave182b_create_approval_task_room_mismatch_and_xmtp_broadcast():
    async with sessions() as db:
        owner = await _make_user(db)
        room1 = await _make_room(db, owner, transport="hub")
        room2 = await _make_room(db, owner, transport="xmtp")
        tid = str(uuid.uuid4())
        db.add(A2ATask(id=tid, room_id=room2.id, source_agent="bot", query="secret", status="submitted"))
        await db.commit()

        with pytest.raises(ValueError, match="does not belong"):
            await approval_service.create_approval(
                db, room1.id, owner.id, "t", "d", "low", {"task_id": tid}, transport=None
            )
        with pytest.raises(ValueError, match="does not belong"):
            await approval_service.create_approval(
                db, room1.id, owner.id, "t", "d", "low", {"task_id": str(uuid.uuid4())}, transport=None
            )
        with pytest.raises(ValueError, match="NUL|invalid"):
            await approval_service.create_approval(
                db, room1.id, owner.id, "t", "d", "low", {"task_id": "bad\x00tid"}, transport=None
            )

        ap = await approval_service.create_approval(
            db, room2.id, owner.id, "TOP SECRET TITLE", "TOP SECRET DESC", "high",
            {"task_id": tid, "params": {"secret": "pw"}}, transport=None,
        )
        redacted = approval_broadcast_dict(ap, "xmtp")
        assert redacted["title"] == ""
        assert redacted["description"] is None
        assert redacted["metadata"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_ids", [
    [],
    [""],
    ["   "],
    ["bad\x00id"],
    ["bad\ud800id"],
    [None],
    [123],
])
async def test_wave182b_decide_batch_rejects_bad_ids(bad_ids):
    async with sessions() as db:
        owner = await _make_user(db)
        await db.commit()
        with pytest.raises(ValueError):
            await approval_service.decide_batch(db, bad_ids, owner.id, "approved")


@pytest.mark.asyncio
async def test_wave182b_decide_batch_high_risk_zero_writes_and_missing_404():
    async with sessions() as db:
        owner = await _make_user(db)
        room = await _make_room(db, owner)
        low = await approval_service.create_approval(
            db, room.id, owner.id, "low", "", "low", None, transport="hub"
        )
        high = await approval_service.create_approval(
            db, room.id, owner.id, "high", "", "high", None, transport="hub"
        )
        with pytest.raises(HighRiskBatchForbidden) as exc:
            await approval_service.decide_batch(db, [low.id, high.id], owner.id, "approved")
        assert exc.value.high_risk_ids == [high.id]
        assert (await db.get(Approval, low.id, populate_existing=True)).status == "pending"
        with pytest.raises(ApprovalNotFound):
            await approval_service.decide_batch(db, [str(uuid.uuid4())], owner.id, "approved")


@pytest.mark.asyncio
async def test_wave182b_decide_batch_atomicity_rollback_on_conflict():
    async with sessions() as db:
        owner = await _make_user(db)
        room = await _make_room(db, owner)
        a1 = await approval_service.create_approval(
            db, room.id, owner.id, "a1", "", "low", None, transport="hub"
        )
        a2 = await approval_service.create_approval(
            db, room.id, owner.id, "a2", "", "low", None, transport="hub"
        )
        a1_id = a1.id
        await approval_service.decide_approval(db, a2.id, owner.id, "rejected", None)
        with pytest.raises(ApprovalDecisionConflict):
            await approval_service.decide_batch(db, [a1_id, a2.id], owner.id, "approved")
        assert (await db.get(Approval, a1_id, populate_existing=True)).status == "pending"


@pytest.mark.parametrize("bad_entry", ["", " padded", "padded ", "bad\x00id", "bad\ud800id", "a\nb", "x" * 37])
def test_wave182b_batch_decide_request_rejects_bad_entries(bad_entry: str):
    with pytest.raises(ValidationError):
        BatchDecideRequest(approval_ids=[bad_entry], decision="approved")


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_id", _UNSTORABLE_IDS)
async def test_wave182b_approval_routes_reject_unstorable_ids(bad_id: str):
    async with sessions() as db:
        owner = await _make_user(db)
        await db.commit()
        with pytest.raises(HTTPException) as e1:
            await approval_routes.approve_approval(
                bad_id, DecideRequest(decision="approved"), db=db, current_user=owner
            )
        assert e1.value.status_code == 404
        with pytest.raises(HTTPException) as e2:
            await approval_routes.create_approval(
                bad_id, CreateApprovalRequest(title="ok"), db=db, current_user=owner
            )
        assert e2.value.status_code == 403
        with pytest.raises(HTTPException) as e3:
            await approval_routes.list_approvals(
                bad_id, status=None, page=1, limit=50, db=db, current_user=owner
            )
        assert e3.value.status_code == 403


# ── 4. helper/service_seats boundaries ───────────────────────────────────────


@pytest.mark.asyncio
async def test_wave182b_refresh_agent_seat_token_guards():
    async with sessions() as db:
        owner = await _make_user(db)
        agent = await _make_user(db, user_type="agent", owner_user_id=owner.id)
        other_agent = await _make_user(db, user_type="agent", owner_user_id=owner.id)
        room = await _make_room(db, owner)
        perm = RoomPermission(room_id=room.id, user_id=agent.id, role="member")
        db.add(perm)
        _, hseat, cseat = await _make_seats(db, owner, agent, room)
        await db.commit()

        # Wrong agent -> 404
        with pytest.raises(HTTPException) as e1:
            await helper_service.refresh_agent_seat_token(db, other_agent, hseat.id)
        assert e1.value.status_code == 404

        # Paused -> 409
        hseat.paused_at = datetime.now(UTC)
        await db.commit()
        with pytest.raises(HTTPException) as e2:
            await helper_service.refresh_agent_seat_token(db, agent, hseat.id)
        assert e2.value.status_code == 409

        # Removed -> 409
        hseat.paused_at = None
        hseat.removed_at = datetime.now(UTC)
        await db.commit()
        with pytest.raises(HTTPException) as e3:
            await helper_service.refresh_agent_seat_token(db, agent, hseat.id)
        assert e3.value.status_code == 409

        # Owner deactivated -> 403
        owner.is_active = False
        await db.commit()
        with pytest.raises(HTTPException) as e4:
            await helper_service.refresh_agent_seat_token(db, agent, cseat.id)
        assert e4.value.status_code == 403

        # Restore owner active, demote owner to viewer -> 403
        owner.is_active = True
        owner_perm = (await db.execute(
            select(RoomPermission).where(
                RoomPermission.room_id == room.id, RoomPermission.user_id == owner.id
            )
        )).scalar_one()
        owner_perm.role = "viewer"
        await db.commit()
        with pytest.raises(HTTPException) as e5:
            await helper_service.refresh_agent_seat_token(db, agent, cseat.id)
        assert e5.value.status_code == 403


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_id", _UNSTORABLE_IDS)
async def test_wave182b_service_seats_unstorable_ids_404(bad_id: str):
    async with sessions() as db:
        owner = await _make_user(db)
        agent = await _make_user(db, user_type="agent", owner_user_id=owner.id)
        room = await _make_room(db, owner)
        helper, _, _ = await _make_seats(db, owner, agent, room)
        await db.commit()

        for coro in (
            service_seats.get_agent_seat_status(db, agent, bad_id),
            service_seats.refresh_agent_seat_token(db, agent, bad_id),
            service_seats.get_seat(db, helper, bad_id),
            service_seats.refresh_agent_token(db, helper, bad_id),
            service_seats.mark_group_added(db, owner, room.id, bad_id),
            service_seats.mark_group_added(db, owner, bad_id, "some-seat"),
            service_seats.set_seat_paused(db, owner, room.id, bad_id, True),
            service_seats.set_seat_paused(db, owner, bad_id, "some-seat", False),
        ):
            with pytest.raises(HTTPException) as exc:
                await coro
            assert exc.value.status_code == 404


# ── 5. room_bootstrap, home_summary, agent, chat, activity boundaries ────────


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_id", _UNSTORABLE_IDS)
async def test_wave182b_room_bootstrap_unstorable_room_id_404(bad_id: str):
    async with sessions() as db:
        owner = await _make_user(db)
        await db.commit()
        with pytest.raises(HTTPException) as exc:
            await room_bootstrap.room_bootstrap(bad_id, db=db, current_user=owner)
        assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_wave182b_room_bootstrap_xmtp_redaction_and_viewer_isolation():
    async with sessions() as db:
        owner = await _make_user(db)
        viewer = await _make_user(db)
        outsider = await _make_user(db)
        room = await _make_room(db, owner, transport="xmtp")
        db.add(RoomPermission(room_id=room.id, user_id=viewer.id, role="viewer"))
        token = f"inv-{uuid.uuid4().hex}"
        db.add(RoomInvite(
            token=token, room_id=room.id, created_by=owner.id, role="viewer",
            max_uses=5, expires_at=datetime.now(UTC) + timedelta(hours=1),
        ))
        db.add(RoomInviteRedemption(
            id=str(uuid.uuid4()), token=token, kind="human", status="pending",
            redeemer_user_id=outsider.id, expires_at=datetime.now(UTC) + timedelta(hours=1),
        ))
        db.add(A2ATask(
            id=str(uuid.uuid4()), room_id=room.id, source_agent="bot",
            query="NEVER_LEAK_QUERY", result={"body": "NEVER_LEAK_RESULT"}, status="completed",
        ))
        await db.commit()

        # Owner sees pending redemption, but zero plaintext task query/result
        owner_resp = await room_bootstrap.room_bootstrap(room.id, db=db, current_user=owner)
        assert len(owner_resp.pending_redemptions) == 1
        assert len(owner_resp.tasks) == 1
        assert owner_resp.tasks[0].query == ""
        assert owner_resp.tasks[0].result is None

        # Viewer gets no work_states and no pending_redemptions
        viewer_resp = await room_bootstrap.room_bootstrap(room.id, db=db, current_user=viewer)
        assert viewer_resp.work_states is None
        assert viewer_resp.pending_redemptions == []
        assert viewer_resp.tasks[0].query == ""
        assert viewer_resp.tasks[0].result is None

        # Outsider with pending redemption gets structured 403 pending_approval
        with pytest.raises(HTTPException) as exc:
            await room_bootstrap.room_bootstrap(room.id, db=db, current_user=outsider)
        assert exc.value.status_code == 403
        assert exc.value.detail["code"] == "pending_approval"


@pytest.mark.asyncio
async def test_wave182b_home_summary_duplicate_cursor_422():
    async with sessions() as db:
        owner = await _make_user(db)
        await db.commit()
        req = _fake_request("/api/v1/home-summary", "cursor=a&cursor=b")
        with pytest.raises(HTTPException) as exc:
            await home_summary.home_summary(req, db=db, user=owner, cursor=None)
        assert exc.value.status_code == 422


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_id", _UNSTORABLE_IDS)
async def test_wave182b_agent_get_unstorable_id_404(bad_id: str):
    async with sessions() as db:
        with pytest.raises(HTTPException) as exc:
            await agent_routes.get_agent(bad_id, db=db)
        assert exc.value.status_code == 404


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_id", _UNSTORABLE_IDS)
async def test_wave182b_chat_resolve_room_unstorable_none(bad_id: str):
    async with sessions() as db:
        assert await chat_service.resolve_room(db, bad_id) is None


@pytest.mark.asyncio
async def test_wave182b_chat_save_message_xmtp_forbidden():
    async with sessions() as db:
        owner = await _make_user(db)
        room = await _make_room(db, owner, transport="xmtp")
        await db.commit()
        with pytest.raises(PlaintextStorageForbidden):
            await chat_service.save_message(db, room.id, owner.id, content="secret")


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_id", _UNSTORABLE_IDS)
async def test_wave182b_activity_routes_unstorable_room_id_403(bad_id: str):
    async with sessions() as db:
        human = await _make_user(db, user_type="human")
        agent = await _make_user(db, user_type="agent")
        await db.commit()
        req = _fake_request(f"/api/v1/rooms/x/activity")

        with pytest.raises(HTTPException) as e1:
            await activity_routes.room_activity_feed(
                bad_id, req, db=db, user=human,
                actor=None, app=None, kind=None, status=None, since=None, until=None, limit=10,
            )
        assert e1.value.status_code == 403
        with pytest.raises(HTTPException) as e2:
            await activity_routes.agent_report_activity(
                bad_id, SimpleNamespace(events=[]), db=db, agent=agent
            )
        assert e2.value.status_code == 403
        with pytest.raises(HTTPException) as e3:
            await activity_routes.agent_report_checkpoints(
                bad_id, SimpleNamespace(checkpoints=[]), db=db, agent=agent
            )
        assert e3.value.status_code == 403


@pytest.mark.asyncio
async def test_wave182b_activity_feed_invalid_time_window_422():
    async with sessions() as db:
        owner = await _make_user(db)
        room = await _make_room(db, owner)
        await db.commit()
        now = datetime.now(UTC)
        with pytest.raises(HTTPException) as e1:
            await activity_routes.room_activity_feed(
                room.id, _fake_request(), db=db, user=owner,
                actor=None, app=None, kind=None, status=None,
                since=now, until=now - timedelta(seconds=1), limit=10,
            )
        assert e1.value.status_code == 422
        with pytest.raises(HTTPException) as e2:
            await activity_routes.room_activity_feed(
                room.id, _fake_request(query="since=a&since=b"), db=db, user=owner,
                actor=None, app=None, kind=None, status=None,
                since=None, until=None, limit=10,
            )
        assert e2.value.status_code == 422


# ── 6. Fixed-seed Hypothesis properties ──────────────────────────────────────


_JSON_LEAF = st.one_of(
    st.none(),
    st.booleans(),
    st.integers(min_value=-10**6, max_value=10**6),
    st.floats(allow_nan=False, allow_infinity=False, width=32),
    st.text(alphabet=st.characters(blacklist_categories=("Cc", "Cf", "Cs", "Zl", "Zp")), max_size=12),
)
_JSON_DICT = st.dictionaries(
    st.text(alphabet="abcdefghij", min_size=1, max_size=6),
    _JSON_LEAF,
    max_size=6,
)


@seed(182001)
@hyp_settings(**HYP)
@given(data=_JSON_DICT)
def test_wave182b_prop_params_hash_key_order_invariant(data: dict):
    reversed_data = dict(reversed(list(data.items())))
    assert compute_params_hash(data) == compute_params_hash(reversed_data)
    assert len(compute_params_hash(data)) == 64


@seed(182002)
@hyp_settings(**HYP)
@given(bad=st.sampled_from([math.nan, math.inf, -math.inf]))
def test_wave182b_prop_params_hash_rejects_nonfinite(bad: float):
    with pytest.raises(ValueError, match="finite"):
        compute_params_hash({"v": bad})


@seed(182003)
@hyp_settings(**HYP)
@given(
    scope=st.text(alphabet="abcdefghijklmnopqrstuvwxyz_-", min_size=1, max_size=24),
    params=_JSON_DICT,
)
def test_wave182b_prop_validate_approval_metadata_accepts_clean(scope: str, params: dict):
    validate_approval_metadata({"scope": scope, "params": params})


@seed(182004)
@hyp_settings(**HYP)
@given(bad_char=st.sampled_from(["\x00", "\ud800", "\u202e", "\u2066", "\x1b"]))
def test_wave182b_prop_validate_approval_metadata_rejects_forbidden_chars(bad_char: str):
    with pytest.raises(ValueError):
        validate_approval_metadata({"params": {"k": f"ok{bad_char}x"}})


@seed(182005)
@hyp_settings(**HYP)
@given(
    raw_id=st.text(min_size=0, max_size=40),
)
def test_wave182b_prop_is_storable_id_sound(raw_id: str):
    ok = service_seats._is_storable_id(raw_id)
    has_bad = (not raw_id) or ("\0" in raw_id) or any(0xD800 <= ord(c) <= 0xDFFF for c in raw_id)
    assert ok == (not has_bad)


@seed(182006)
@hyp_settings(**HYP)
@given(
    prefix=st.sampled_from(["mpc_", "mjt_", "mhp_"]),
    row_id=st.text(alphabet="abcdef0123456789-", min_size=1, max_size=36),
    secret=st.text(alphabet="abcdef0123456789", min_size=1, max_size=32),
)
def test_wave182b_prop_helper_row_id_from_roundtrip(prefix: str, row_id: str, secret: str):
    presented = f"{prefix}{row_id}.{secret}"
    if len(presented) <= service_common._MAX_SECRET_LENGTH:
        assert service_common._row_id_from(presented, prefix) == row_id
    else:
        assert service_common._row_id_from(presented, prefix) is None


@seed(182007)
@hyp_settings(**HYP)
@given(
    owner_id=st.text(alphabet="abcdef0123456789-", min_size=12, max_size=36),
    agent_key=st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789:-", min_size=1, max_size=43),
)
def test_wave182b_prop_agent_username_bounded_and_no_colon(owner_id: str, agent_key: str):
    name = service_common._agent_username(owner_id, agent_key)
    assert ":" not in name
    assert len(name) <= 64
    assert name.startswith(f"agent-{owner_id[:12]}-")


@seed(182008)
@hyp_settings(**HYP)
@given(
    rooms=st.lists(st.text(alphabet="abcde", min_size=1, max_size=4), min_size=1, max_size=5, unique=True),
    seats_per_room=st.integers(min_value=0, max_value=4),
    state_choice=st.data(),
)
def test_wave182b_prop_home_aggregate_work_states_canonical(rooms, seats_per_room, state_choice):
    refs = []
    records = {}
    expected_total = {"working": 0, "blocked": 0, "needs_review": 0}
    for r in rooms:
        for i in range(seats_per_room):
            sid = f"{r}-s{i}"
            refs.append((r, sid))
            ws = state_choice.draw(st.sampled_from(["idle", "working", "blocked", "needs_review"]))
            records[(r, sid)] = SeatWorkStateRecord(ws, None if ws == "idle" else 1700000000)
            if ws in expected_total:
                expected_total[ws] += 1
    # Duplicate refs must not double-count, foreign room refs must be ignored
    agg = _aggregate_seat_work_states(refs + refs + [("foreign-room", "x")], records, rooms)
    assert agg.total_counts == expected_total
    for r in rooms:
        assert [v.seat_id for v in agg.states_by_room[r]] == [sid for rr, sid in refs if rr == r]
    assert "foreign-room" not in agg.states_by_room


@seed(182009)
@hyp_settings(**HYP)
@given(name=st.text(alphabet="abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.-", min_size=3, max_size=30))
def test_wave182b_prop_identity_idempotent(name: str):
    c1 = canonical_identity(name)
    assert canonical_identity(c1) == c1
    k1 = comparison_identity(name)
    assert comparison_identity(k1) == k1


@seed(182010)
@hyp_settings(**HYP)
@given(name=st.text(alphabet="_-.", min_size=3, max_size=10))
def test_wave182b_prop_username_rejects_punctuation_only(name: str):
    with pytest.raises(ValueError):
        _validate_storable_username(name)


@seed(182011)
@hyp_settings(**HYP)
@given(n=st.integers(min_value=33, max_value=64))
def test_wave182b_prop_username_rejects_casefold_expansion_over_64(n: str):
    # Each 'ß' expands to 'ss' (2x length)
    with pytest.raises(ValueError, match="longer than 64"):
        _validate_storable_username("ß" * n)


@seed(182012)
@hyp_settings(**HYP)
@given(payload=_JSON_DICT)
def test_wave182b_prop_ws_encode_payload_compact_and_hashable_freeze(payload: dict):
    encoded = _encode_payload(payload)
    assert ": " not in encoded
    frozen = _freeze_json_value(payload)
    assert hash(frozen) == hash(_freeze_json_value(dict(payload)))


@seed(182013)
@hyp_settings(**HYP)
@given(bad=st.sampled_from([math.nan, math.inf, -math.inf]))
def test_wave182b_prop_ws_encode_payload_rejects_nonfinite(bad: float):
    with pytest.raises(ValueError, match="non-finite"):
        _encode_payload({"x": bad})


@seed(182014)
@hyp_settings(**HYP)
@given(extra=st.integers(min_value=1, max_value=50))
def test_wave182b_prop_ws_outbound_frame_budget(extra: int):
    _enforce_outbound_frame_budget("a" * MAX_OUTBOUND_FRAME_BYTES)
    with pytest.raises(ValueError, match="too large"):
        _enforce_outbound_frame_budget("a" * (MAX_OUTBOUND_FRAME_BYTES + extra))


@seed(182015)
@hyp_settings(**HYP)
@given(bad_url=st.sampled_from(["http://127.0.0.1/a", "file:///etc/passwd", "javascript:alert(1)", "ftp://x"]))
def test_wave182b_prop_agent_registration_url_rejects_disallowed(bad_url: str):
    with pytest.raises(HTTPException) as exc:
        agent_service.validate_registration_url("mybot", bad_url)
    assert exc.value.status_code == 400


@seed(182016)
@hyp_settings(**HYP)
@given(cap=st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789-_", min_size=1, max_size=32))
def test_wave182b_prop_agent_capabilities_accepts_clean(cap: str):
    assert agent_service.validate_capability_entries([cap]) == [cap]


@seed(182017)
@hyp_settings(**HYP)
@given(bad=st.sampled_from([" lead", "trail ", "a\x00b", "a\u202eb", "", " "]))
def test_wave182b_prop_agent_capabilities_rejects_unclean(bad: str):
    with pytest.raises(ValueError):
        agent_service.validate_capability_entries([bad])


@seed(182018)
@hyp_settings(**HYP)
@given(val=st.text(alphabet="abcdef0123456789", min_size=1, max_size=24))
def test_wave182b_prop_agent_skills_accepts_clean_and_rejects_oversize(val: str):
    assert agent_service.validate_skill_entries([{"id": val}]) == [{"id": val}]
    with pytest.raises(ValueError, match="1024"):
        agent_service.validate_skill_entries([{"id": "x" * 1025}])
