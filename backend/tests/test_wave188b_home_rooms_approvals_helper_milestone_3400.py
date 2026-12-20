"""Wave 188B: SQL slimming ratchets + security/boundary hardening (+165 deterministic tests).

Covers:
1. Real PG17 SQL SELECT count ratchets (global sqlalchemy.engine.Engine listener):
   - S1 DeliverySweeper.run_once: eliminates N+1 SELECT User per expired delivery
     (before 16 -> after 13 for K=3; scales as -K per batch, up to -50).
   - S2 approval_service.create_approval: combines A2ATask.room_id + Room.transport
     lookup when task_id is set and transport is None (before 6 -> after 5).
2. Security and boundary hardening across all 15 whitelisted backend modules:
   room_bootstrap, rooms, search, permissions, approval/routes, approval/service,
   helper/service_seats, helper/service_pairing, auth/email_otp, a2a/task_store,
   chat/delivery_sweeper, core/eip191, core/security, core/retention, core/observability.
"""
from __future__ import annotations

import base64
import hashlib
import json
import math
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException
from hypothesis import given, settings, strategies as st
from httpx import AsyncClient
from pydantic import ValidationError
from sqlalchemy import event
from sqlalchemy.engine import Engine
from sqlalchemy.ext.asyncio import AsyncSession

from app.a2a.models import A2ATask
from app.a2a.task_store import _clean_context_filter, _decode_page_token
from app.api.permissions import BindXmtpAddressRequest, UpdateRoleRequest, _bad_rev_id, _clean_perm_field
from app.api.search import _search_room_id_ok
from app.approval import service as approval_service
from app.approval.models import ActionGrant, Approval
from app.approval.routes import _is_bad_route_id
from app.auth import email_otp
from app.chat.delivery_sweeper import DeliverySweeper
from app.chat.models import Message
from app.config import get_settings
from app.core import eip191, retention, security
from app.core.observability import REDACTED, Metrics, scrub_text
from app.helper import service_pairing, service_seats
from app.helper.models import AgentSeat, HelperDevice
from app.helper.schemas import HeartbeatRequest, HeartbeatSeat
from app.models.agent_task_delivery import AgentTaskDelivery
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User

HYP_SETTINGS = dict(derandomize=True, max_examples=25, deadline=None)


@contextmanager
def _capture_select_sql():
    """Global Engine listener capturing SELECT/WITH statements across all sessions."""
    captured: list[str] = []

    def _before(conn, cursor, statement, parameters, context, executemany):
        head = statement.lstrip().upper()
        if head.startswith("SELECT") or head.startswith("WITH"):
            captured.append(head)

    event.listen(Engine, "before_cursor_execute", _before)
    try:
        yield captured
    finally:
        event.remove(Engine, "before_cursor_execute", _before)


def _uid(prefix: str = "u") -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


async def _make_user(db: AsyncSession, *, user_type: str = "human", prefix: str = "u") -> User:
    name = _uid(prefix)
    user = User(
        username=name,
        comparison_username=name.lower(),
        display_name=name,
        user_type=user_type,
        is_active=True,
    )
    db.add(user)
    await db.flush()
    return user


async def _make_room(
    db: AsyncSession, owner: User, *, transport: str = "hub", active: bool = True
) -> Room:
    room = Room(
        name=_uid("rm"),
        created_by=owner.id,
        transport=transport,
        is_active=active,
    )
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner"))
    await db.flush()
    return room


async def _seed_expired_delivery(
    db: AsyncSession, room: Room, sender: User, agent: User
) -> tuple[A2ATask, AgentTaskDelivery]:
    msg = Message(
        room_id=room.id,
        sender_id=sender.id,
        sender_name=sender.username,
        content="payload",
    )
    db.add(msg)
    await db.flush()
    task = A2ATask(
        source_agent="hub",
        target_agent=agent.username,
        query="work",
        status="working",
        room_id=room.id,
        source_message_id=msg.id,
    )
    db.add(task)
    await db.flush()
    delivery = AgentTaskDelivery(
        delivery_id=str(uuid.uuid4()),
        task_id=task.id,
        message_id=msg.id,
        agent_user_id=agent.id,
        target_room=room.id,
        state="acked",
        attempt=1,
        lease_owner="conn-1",
        lease_until=datetime.now(timezone.utc) - timedelta(seconds=60),
    )
    db.add(delivery)
    await db.flush()
    return task, delivery


def _auth_header(user: User) -> dict[str, str]:
    tok = security.create_access_token(user.id, user.user_type)
    return {"Authorization": f"Bearer {tok}"}


# ─────────────────────────────────────────────────────────────────────────────
# 1. SQL slimming ratchets (S1 DeliverySweeper & S2 approval_service)
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_s1_sweeper_eliminates_n_plus_one_user_selects(db: AsyncSession):
    """S1 ratchet: DeliverySweeper.run_once must NOT issue SELECT users per item.

    Real PG17 before -> after for K=3 expired acked deliveries: 16 -> 13 SELECTs
    (exact delta = -K, up to -50 for a full batch of 50).
    """
    from tests.conftest import test_session

    owner = await _make_user(db, prefix="sw_o")
    agent = await _make_user(db, user_type="agent", prefix="sw_a")
    room = await _make_room(db, owner, transport="hub")
    db.add(RoomPermission(room_id=room.id, user_id=agent.id, role="member"))
    for _ in range(3):
        await _seed_expired_delivery(db, room, owner, agent)
    await db.commit()

    sweeper = DeliverySweeper(test_session)
    with patch("app.chat.delivery_sweeper.connection_manager.broadcast", new=AsyncMock()) as bcast:
        with _capture_select_sql() as sqls:
            changed = await sweeper.run_once()

    assert changed == 3
    assert bcast.await_count == 3
    assert all(call.args[0] == f"_agent_{agent.username}" for call in bcast.await_args_list)
    user_selects = [s for s in sqls if "FROM USERS" in s and "JOIN" not in s]
    assert user_selects == [], f"Unexpected N+1 user selects: {user_selects}"
    assert len(sqls) <= 13, f"Expected <= 13 SELECTs (was 16), got {len(sqls)}"


@pytest.mark.asyncio
@pytest.mark.parametrize("k", [1, 2, 5])
async def test_s1_sweeper_constant_user_join_scaling(db: AsyncSession, k: int):
    from tests.conftest import test_session

    owner = await _make_user(db, prefix=f"swk_o{k}")
    agent = await _make_user(db, user_type="agent", prefix=f"swk_a{k}")
    room = await _make_room(db, owner, transport="hub")
    db.add(RoomPermission(room_id=room.id, user_id=agent.id, role="member"))
    for _ in range(k):
        await _seed_expired_delivery(db, room, owner, agent)
    await db.commit()

    sweeper = DeliverySweeper(test_session)
    with patch("app.chat.delivery_sweeper.connection_manager.broadcast", new=AsyncMock()):
        with _capture_select_sql() as sqls:
            changed = await sweeper.run_once()

    assert changed == k
    # Candidate query contains the single LEFT OUTER JOIN users; no per-item user SELECT.
    assert sum(1 for s in sqls if "LEFT OUTER JOIN USERS" in s) == 1
    assert sum(1 for s in sqls if "FROM USERS" in s and "LEFT OUTER JOIN" not in s) == 0


@pytest.mark.asyncio
async def test_s1_sweeper_human_agent_user_skips_agent_channel_broadcast(db: AsyncSession):
    from tests.conftest import test_session

    owner = await _make_user(db, prefix="swh_o")
    human_target = await _make_user(db, user_type="human", prefix="swh_h")
    room = await _make_room(db, owner, transport="hub")
    db.add(RoomPermission(room_id=room.id, user_id=human_target.id, role="member"))
    await _seed_expired_delivery(db, room, owner, human_target)
    await db.commit()

    sweeper = DeliverySweeper(test_session)
    with patch("app.chat.delivery_sweeper.connection_manager.broadcast", new=AsyncMock()) as bcast:
        changed = await sweeper.run_once()

    assert changed == 1
    assert bcast.await_count == 0


@pytest.mark.asyncio
async def test_s1_sweeper_empty_batch_single_select(db: AsyncSession):
    from tests.conftest import test_session

    sweeper = DeliverySweeper(test_session)
    with _capture_select_sql() as sqls:
        changed = await sweeper.run_once()
    assert changed == 0
    assert len(sqls) == 1


@pytest.mark.asyncio
async def test_s2_create_approval_combines_task_and_transport_select(db: AsyncSession):
    """S2 ratchet: task_id + transport=None uses one joined SELECT instead of two.

    Real PG17 before -> after: 6 -> 5 SELECTs (2 -> 1 for task_room_id + transport).
    """
    owner = await _make_user(db, prefix="ap_o")
    room = await _make_room(db, owner, transport="hub")
    task = A2ATask(source_agent="hub", target_agent="a", query="q", status="working", room_id=room.id)
    db.add(task)
    await db.commit()

    with patch("app.approval.service.connection_manager.broadcast", new=AsyncMock()), \
         patch("app.approval.service.tm.link_approval", new=AsyncMock()):
        with _capture_select_sql() as sqls:
            ap = await approval_service.create_approval(
                db,
                room_id=room.id,
                requestor_id=owner.id,
                title="Need approval",
                metadata={"task_id": task.id},
                transport=None,
            )

    assert ap.room_id == room.id
    assert len(sqls) == 1, f"Expected exactly 1 SELECT (was 2), got {len(sqls)}: {sqls}"
    assert "A2A_TASKS" in sqls[0] and "ROOMS" in sqls[0]


@pytest.mark.asyncio
async def test_s2_create_approval_xmtp_room_redacts_broadcast_when_transport_omitted(db: AsyncSession):
    owner = await _make_user(db, prefix="apx_o")
    room = await _make_room(db, owner, transport="xmtp")
    task = A2ATask(source_agent="hub", target_agent="a", query="secret", status="working", room_id=room.id)
    db.add(task)
    await db.commit()

    with patch("app.approval.service.connection_manager.broadcast", new=AsyncMock()) as bcast, \
         patch("app.approval.service.tm.link_approval", new=AsyncMock()):
        await approval_service.create_approval(
            db,
            room_id=room.id,
            requestor_id=owner.id,
            title="TOP SECRET TITLE",
            description="TOP SECRET DESC",
            metadata={"task_id": task.id, "note": "secret"},
            transport=None,
        )

    assert bcast.await_count == 2
    first_frame = bcast.await_args_list[0].args[1]
    second_frame = bcast.await_args_list[1].args[1]
    assert first_frame["approval"]["title"] == ""
    assert first_frame["approval"]["description"] is None
    assert first_frame["approval"]["metadata"] is None
    assert "TOP SECRET" not in second_frame["content"]


@pytest.mark.asyncio
async def test_s2_create_approval_cross_room_task_id_rejected(db: AsyncSession):
    owner = await _make_user(db, prefix="apc_o")
    r1 = await _make_room(db, owner, transport="hub")
    r2 = await _make_room(db, owner, transport="hub")
    task = A2ATask(source_agent="hub", target_agent="a", query="q", status="working", room_id=r2.id)
    db.add(task)
    await db.commit()

    with pytest.raises(ValueError, match="task_id does not belong to this room"):
        await approval_service.create_approval(
            db, room_id=r1.id, requestor_id=owner.id, title="t",
            metadata={"task_id": task.id}, transport=None,
        )


@pytest.mark.asyncio
async def test_s2_create_approval_missing_task_id_rejected(db: AsyncSession):
    owner = await _make_user(db, prefix="apm_o")
    room = await _make_room(db, owner, transport="hub")
    await db.commit()

    with pytest.raises(ValueError, match="task_id does not belong to this room"):
        await approval_service.create_approval(
            db, room_id=room.id, requestor_id=owner.id, title="t",
            metadata={"task_id": "nonexistent-task-id"}, transport=None,
        )


# ─────────────────────────────────────────────────────────────────────────────
# 2. H1 room_bootstrap, H2 approval/routes, H5 rooms/search
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("bad_id", [
    "", "a\x00b", "a\ud800b", "a\udfffb", "a\nb", "a\rb", "a\tb",
    "a\x7fb", "a\u200bb", "a\u202eb", "a\u2028b", "a\u2029b", "x" * 121, "x" * 500,
])
@pytest.mark.asyncio
async def test_h1_room_bootstrap_rejects_bad_room_ids(db: AsyncSession, bad_id: str):
    from app.api.room_bootstrap import room_bootstrap

    owner = await _make_user(db, prefix="rb_o")
    await db.commit()
    with _capture_select_sql() as sqls:
        with pytest.raises(HTTPException) as exc:
            await room_bootstrap(bad_id, db, owner)
    assert exc.value.status_code == 404
    assert sqls == []


@pytest.mark.asyncio
async def test_h1_room_bootstrap_xmtp_never_leaks_task_plaintext(db: AsyncSession):
    from app.api.room_bootstrap import room_bootstrap

    owner = await _make_user(db, prefix="rbx_o")
    room = await _make_room(db, owner, transport="xmtp")
    db.add(A2ATask(source_agent="hub", target_agent="a", query="SECRET_Q", result={"text": "SECRET_R"}, status="completed", room_id=room.id))
    await db.commit()
    resp = await room_bootstrap(room.id, db, owner)
    assert len(resp.tasks) == 1
    assert resp.tasks[0].query == ""
    assert resp.tasks[0].result is None


@pytest.mark.parametrize("bad_id", [
    "", "a\x00b", "a\ud800b", "a\udfffb", "a\nb", "a\rb", "a\tb",
    "a\x7fb", "a\u200bb", "a\u202eb", "a\u2028b", "a\u2029b", "x" * 129,
])
def test_h2_approval_route_bad_id_guard(bad_id: str):
    assert _is_bad_route_id(bad_id) is True


@pytest.mark.parametrize("good_id", [
    "abc", str(uuid.uuid4()), "approval-123_ok", "x" * 128,
])
def test_h2_approval_route_valid_id_passes(good_id: str):
    assert _is_bad_route_id(good_id) is False


@pytest.mark.parametrize("bad_id", ["a\x00b", "a\nb", "a\u202eb", "a\u200bb", "x" * 129])
@pytest.mark.asyncio
async def test_h2_approval_routes_reject_control_and_oversized_ids_zero_sql(db: AsyncSession, bad_id: str):
    from app.approval.routes import CreateApprovalRequest, DecideRequest, approve_approval, create_approval, list_approvals

    owner = await _make_user(db, prefix="apr_o")
    await db.commit()
    with _capture_select_sql() as sqls:
        with pytest.raises(HTTPException) as e1:
            await create_approval(bad_id, CreateApprovalRequest(title="t"), db, owner)
        with pytest.raises(HTTPException) as e2:
            await list_approvals(bad_id, None, 1, 50, db, owner)
        with pytest.raises(HTTPException) as e3:
            await approve_approval(bad_id, DecideRequest(decision="approved"), db, owner)
    assert e1.value.status_code == 403
    assert e2.value.status_code == 403
    assert e3.value.status_code == 404
    assert sqls == []


@pytest.mark.parametrize("bad_id", ["a\nb", "a\rb", "a\tb", "a\u200bb", "a\u202eb", "x" * 121])
def test_h5_search_room_id_ok_rejects_bad(bad_id: str):
    assert _search_room_id_ok(bad_id) is False


@pytest.mark.parametrize("good_id", ["room-1", str(uuid.uuid4()), "general", "x" * 120])
def test_h5_search_room_id_ok_accepts_good(good_id: str):
    assert _search_room_id_ok(good_id) is True


@pytest.mark.parametrize("bad_id", ["a\x00b", "a\nb", "a\u200bb", "x" * 121])
@pytest.mark.asyncio
async def test_h5_rooms_get_room_rejects_bad_ids_zero_sql(db: AsyncSession, bad_id: str):
    from app.api.rooms import get_room

    owner = await _make_user(db, prefix="rmb_o")
    await db.commit()
    with _capture_select_sql() as sqls:
        with pytest.raises(HTTPException) as exc:
            await get_room(bad_id, db, owner)
    assert exc.value.status_code == 403
    assert sqls == []


@pytest.mark.asyncio
async def test_h5_search_xmtp_room_returns_body_not_on_hub(client: AsyncClient, db: AsyncSession):
    owner = await _make_user(db, prefix="sx_o")
    room = await _make_room(db, owner, transport="xmtp")
    await db.commit()
    r = await client.get(f"/api/v1/rooms/{room.id}/messages/search?q=SECRET_BODY", headers=_auth_header(owner))
    assert r.status_code == 200
    assert r.json()["reason"] == "body_not_on_hub"
    assert r.json()["results"] == []
    assert r.json()["total"] == 0


# ─────────────────────────────────────────────────────────────────────────────
# 3. H3 approval/service hardening
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("bad_value", [
    "ok\x00", "ok\ud800", "ok\nb", "ok\u202eb", "ok\u200bb", "ok\u3164b", "ok\u034fb", "ok\ufe0fb",
])
def test_h3_check_single_line_identifier_rejects_hidden_and_blank(bad_value: str):
    with pytest.raises(ValueError):
        approval_service._check_single_line_identifier(bad_value, "bad")


@pytest.mark.parametrize("bad_batch_id", [
    " id", "id ", "id\n", "id\t", "id\u200b", "id\u202e", "x" * 129, "id\x00", "id\ud800",
])
@pytest.mark.asyncio
async def test_h3_decide_batch_rejects_malformed_ids(db: AsyncSession, bad_batch_id: str):
    owner = await _make_user(db, prefix="db_o")
    await db.commit()
    with pytest.raises(ValueError):
        await approval_service.decide_batch(db, [bad_batch_id], owner.id, "approved")


@pytest.mark.parametrize("bad_ttl", [True, False, -86401, -10**9, 86401, 10**9, math.nan, math.inf, -math.inf, "300"])
@pytest.mark.asyncio
async def test_h3_issue_action_grant_rejects_invalid_ttl(db: AsyncSession, bad_ttl):
    owner = await _make_user(db, prefix="gt_o")
    room = await _make_room(db, owner, transport="hub")
    ap = Approval(room_id=room.id, requestor_id=owner.id, title="t", risk_level="low", status="approved")
    db.add(ap)
    await db.commit()
    with pytest.raises(ValueError, match="expires_in_seconds"):
        await approval_service.issue_action_grant(db, ap, expires_in_seconds=bad_ttl)


@pytest.mark.parametrize("bad_gid", [
    "", None, 123, "g\x00", "g\ud800", "g\n", "g\u202e", "g\u200b", "g\u3164", "x" * 129,
])
@pytest.mark.asyncio
async def test_h3_verify_and_consume_grant_rejects_bad_grant_id(db: AsyncSession, bad_gid):
    with _capture_select_sql() as sqls:
        with pytest.raises(ValueError, match="Action grant not found|must not contain NUL"):
            await approval_service.verify_and_consume_grant(db, bad_gid, "default")
    assert sqls == []


@pytest.mark.asyncio
async def test_h3_grant_single_use_and_params_hash(db: AsyncSession):
    owner = await _make_user(db, prefix="gu_o")
    room = await _make_room(db, owner, transport="hub")
    ap = Approval(room_id=room.id, requestor_id=owner.id, title="t", risk_level="low", status="approved")
    db.add(ap)
    await db.commit()
    grant = await approval_service.issue_action_grant(db, ap, scope="deploy", params={"env": "staging"}, granted_to_agent="bot")
    with pytest.raises(ValueError, match="hash mismatch"):
        await approval_service.verify_and_consume_grant(db, grant.id, "deploy", {"env": "prod"}, "bot")
    with pytest.raises(ValueError, match="scope mismatch"):
        await approval_service.verify_and_consume_grant(db, grant.id, "other", {"env": "staging"}, "bot")
    consumed = await approval_service.verify_and_consume_grant(db, grant.id, "deploy", {"env": "staging"}, "bot")
    assert consumed.consumed_at is not None
    with pytest.raises(ValueError, match="already been consumed"):
        await approval_service.verify_and_consume_grant(db, grant.id, "deploy", {"env": "staging"}, "bot")


# ─────────────────────────────────────────────────────────────────────────────
# 4. H4 api/permissions hardening
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("bad", [" u", "u ", "u\n", "u\t", "u\x00", "u\ud800", "u\u200b", "u\u202e"])
def test_h4_update_role_request_rejects_bad_user_id(bad: str):
    with pytest.raises(ValidationError):
        UpdateRoleRequest(user_id=bad, role="member")


@pytest.mark.parametrize("field,val", [
    ("xmtp_address", " 0x" + "a" * 39),
    ("xmtp_address", "0x" + "a" * 39 + "\n"),
    ("xmtp_address", "0x" + "a" * 39 + "\x00"),
    ("nonce", "n\u200b" + "a" * 8),
    ("nonce", " nonce1234"),
    ("signature", "0x" + "1" * 10 + "\n"),
    ("signature", "0x" + "1" * 10 + "\u202e"),
])
def test_h4_bind_xmtp_address_request_rejects_dirty_fields(field: str, val: str):
    data = {
        "xmtp_address": "0x" + "a" * 40,
        "nonce": "valid-nonce-1234",
        "signature": "0x" + "1" * 130,
    }
    data[field] = val
    with pytest.raises(ValidationError):
        BindXmtpAddressRequest(**data)


@pytest.mark.parametrize("rid,revid", [
    ("", "rev1"), ("room1", ""), ("room\x00", "rev1"), ("room1", "rev\n"),
    ("room1", "rev\u202e"), ("x" * 121, "rev1"), ("room1", "x" * 129),
])
def test_h4_bad_rev_id_rejects_malformed(rid: str, revid: str):
    assert _bad_rev_id(rid, revid) is True


def test_h4_clean_perm_field_accepts_normal_and_rejects_bidi():
    assert _clean_perm_field("user-123") == "user-123"
    with pytest.raises(ValueError):
        _clean_perm_field("user\u2066")


@pytest.mark.asyncio
async def test_h4_confirm_revocation_rejects_bad_ids_zero_sql(db: AsyncSession):
    from app.api.permissions import RevocationConfirmRequest, confirm_revocation

    owner = await _make_user(db, prefix="cr_o")
    await db.commit()
    payload = RevocationConfirmRequest(confirmed_absent=True, generation=1)
    with _capture_select_sql() as sqls:
        with pytest.raises(HTTPException) as exc:
            await confirm_revocation("room-1", "rev\x00bad", payload, db, owner)
    assert exc.value.status_code == 404
    assert sqls == []


# ─────────────────────────────────────────────────────────────────────────────
# 5. H7 core/eip191 hardening (trailing-newline bypass + type safety)
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("bad_addr", [
    "0x" + "a" * 40 + "\n",
    "0x" + "a" * 40 + "\r",
    "0x" + "a" * 40 + " ",
    " " + "0x" + "a" * 40,
    "0x" + "a" * 39,
    "0x" + "a" * 41,
    "0x" + "g" * 40,
    "",
    None,
    12345,
])
@pytest.mark.asyncio
async def test_h7_eip191_issue_nonce_rejects_trailing_newline_and_bad_addr(db: AsyncSession, bad_addr):
    with pytest.raises(HTTPException) as exc:
        await eip191.issue_nonce(db, action=eip191.ACTION_BIND_ADDRESS, resource="room-1", address=bad_addr)
    assert exc.value.status_code == 422


@pytest.mark.asyncio
async def test_h7_eip191_require_signed_nonce_rejects_trailing_newline(db: AsyncSession):
    with pytest.raises(HTTPException) as exc:
        await eip191.require_signed_nonce(
            db,
            action=eip191.ACTION_BIND_ADDRESS,
            resource="room-1",
            address="0x" + "a" * 40 + "\n",
            nonce="nonce1234",
            signature="0x" + "1" * 130,
        )
    assert exc.value.status_code == 422


@pytest.mark.parametrize("bad_val", [None, 123, b"abc", ["a"], {"a": 1}, "a\nb", "a b", "x" * 129, ""])
def test_h7_nonce_identifier_is_canonical_rejects_non_str_and_dirty(bad_val):
    assert eip191.nonce_identifier_is_canonical(bad_val) is False


@pytest.mark.parametrize("msg,sig", [
    (None, "0x" + "1" * 130),
    (123, "0x" + "1" * 130),
    ("hello", None),
    ("hello", "0x" + "1" * 130 + "\n"),
    ("hello", "0x" + "z" * 130),
])
def test_h7_recover_signer_rejects_bad_types_and_shapes(msg, sig):
    with pytest.raises(HTTPException) as exc:
        eip191.recover_signer(msg, sig)
    assert exc.value.status_code == 422


@given(suffix=st.sampled_from(["\n", "\r", "\r\n", " ", "\t", "\x00", "a"]))
@settings(**HYP_SETTINGS)
@pytest.mark.asyncio
async def test_h7_eip191_prop_trailing_char_always_rejected(suffix: str):
    addr = "0x" + "a" * 40 + suffix
    with pytest.raises(HTTPException) as exc:
        await eip191.issue_nonce(None, action=eip191.ACTION_BIND_ADDRESS, resource="room-1", address=addr)
    assert exc.value.status_code == 422


# ─────────────────────────────────────────────────────────────────────────────
# 6. H8 core/security hardening
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("bad_rounds", ["0", "-10", "+10", "1000001", "999999999", "١٢٣", "abc", ""])
def test_h8_verify_password_rejects_bad_rounds(bad_rounds: str):
    salt = base64.urlsafe_b64encode(b"0123456789abcdef").decode()
    digest = base64.urlsafe_b64encode(hashlib.sha256(b"x").digest()).decode()
    fake_hash = f"pbkdf2_sha256${bad_rounds}${salt}${digest}"
    assert security.verify_password("secret", fake_hash) is False


@pytest.mark.parametrize("pw,ph", [(None, "pbkdf2_sha256$1$a$b"), (123, "x"), ("pw", None), ("pw", 123), ("pw", "")])
def test_h8_verify_password_rejects_non_str(pw, ph):
    assert security.verify_password(pw, ph) is False


def test_h8_verify_password_roundtrip_valid():
    hashed = security.hash_password("strong-pass-123")
    assert security.verify_password("strong-pass-123", hashed) is True
    assert security.verify_password("wrong-pass-123", hashed) is False


def _sign_raw_payload(payload_obj) -> str:
    s = get_settings()
    body = security._b64(json.dumps(payload_obj, separators=(",", ":")).encode())
    import hmac
    sig = hmac.new(s.auth_secret_key.encode(), body.encode(), hashlib.sha256)
    return f"{body}.{security._b64(sig.digest())}"


@pytest.mark.parametrize("bad_payload", [
    ["not", "a", "dict"],
    "plain-string",
    42,
    {"sub": "u1", "typ": "agent", "exp": True},
    {"sub": "u1", "typ": "agent", "exp": False},
    {"sub": "u1", "typ": "agent", "exp": float("inf")},
    {"sub": "u1", "typ": "agent", "exp": "9999999999"},
    {"sub": "u1", "typ": "agent", "exp": int(time.time()) + 600, "iat": True},
    {"sub": "u1", "typ": "agent", "exp": int(time.time()) + 600, "iat": "bad"},
])
def test_h8_decode_access_token_rejects_forged_payload_types(bad_payload):
    if isinstance(bad_payload, dict) and any(isinstance(v, float) and not math.isfinite(v) for v in bad_payload.values()):
        s = get_settings()
        body = security._b64(b'{"sub":"u1","typ":"agent","exp":1e999}')
        import hmac
        sig = hmac.new(s.auth_secret_key.encode(), body.encode(), hashlib.sha256)
        tok = f"{body}.{security._b64(sig.digest())}"
    else:
        tok = _sign_raw_payload(bad_payload)
    with pytest.raises(HTTPException) as exc:
        security.decode_access_token(tok, validate_session=False)
    assert exc.value.status_code == 401


@pytest.mark.parametrize("bad_tok", [None, 123, "", "a.b\n", "a.b ", "a\x00.b", "a\x7f.b"])
def test_h8_decode_access_token_rejects_non_str_and_control(bad_tok):
    with pytest.raises(HTTPException) as exc:
        security.decode_access_token(bad_tok, validate_session=False)
    assert exc.value.status_code == 401


@pytest.mark.parametrize("subj,utype", [
    ("", "human"), (None, "human"), ("u\x00", "human"), ("u\ud800", "human"),
    ("u1", ""), ("u1", None), ("u1", "human\x00"),
])
def test_h8_create_access_token_rejects_bad_subject_or_type(subj, utype):
    with pytest.raises(ValueError):
        security.create_access_token(subj, utype)


@pytest.mark.parametrize("bad_sid", [None, 123, "", "s\x00", "s\n", "s\ud800", "s" * 129])
def test_h8_revoke_and_check_session_reject_bad_sid(bad_sid):
    assert security.revoke_session(bad_sid, time.time() + 60) is False
    assert security.is_session_revoked(bad_sid) is False


@pytest.mark.parametrize("bad_ticket", ["t\x00a", "t\na", "t a", "t\x7fa", "t\ud800a"])
def test_h8_consume_ws_ticket_rejects_control_and_whitespace(bad_ticket: str):
    assert security.consume_ws_ticket(bad_ticket) is None


# ─────────────────────────────────────────────────────────────────────────────
# 7. H9 core/observability hardening
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("sample,secret_val", [
    ("access_token=s3cr3tValue123", "s3cr3tValue123"),
    ("refresh_token=r3fr3shVal456", "r3fr3shVal456"),
    ("client_secret=cl13ntSec789", "cl13ntSec789"),
    ("invite_token=inv1t3TokABC", "inv1t3TokABC"),
    ("private_key=pr1vK3yXYZ", "pr1vK3yXYZ"),
    ("authorization=myRawAuth99", "myRawAuth99"),
    ("cookie=sessionCookieVal88", "sessionCookieVal88"),
    ("x-api-key: myApiKey77", "myApiKey77"),
    ("password='quotedPassword!'", "quotedPassword!"),
])
def test_h9_scrub_text_inline_prefixed_secrets(sample: str, secret_val: str):
    out = scrub_text(sample)
    assert REDACTED in out
    assert secret_val not in out


def test_h9_scrub_text_preserves_bearer_marker_format():
    out = scrub_text("Authorization: Bearer eyJhbGciOiJIUzI1NiI.secret_token_12345")
    assert "secret_token_12345" not in out
    assert "Bearer ***REDACTED***" in out


@pytest.mark.parametrize("url,secret_val", [
    ("https://example.com/cb?code=oauthCode1234&ok=1", "oauthCode1234"),
    ("https://example.com/cb?client_secret=myClientSec9", "myClientSec9"),
    ("https://example.com/cb?password=pwValue42", "pwValue42"),
    ("https://example.com/cb?otp=654321", "654321"),
    ("https://example.com/cb?session=sessId999", "sessId999"),
    ("https://example.com/cb?signature=sigHexABC", "sigHexABC"),
    ("https://example.com/cb?auth=authBlobXYZ", "authBlobXYZ"),
])
def test_h9_scrub_text_query_secrets(url: str, secret_val: str):
    out = scrub_text(url)
    assert REDACTED in out
    assert secret_val not in out


@pytest.mark.parametrize("bad_sec", [-0.001, -10.0, math.nan, math.inf, -math.inf])
def test_h9_metrics_observe_rejects_negative_and_nonfinite(bad_sec: float):
    m = Metrics()
    m.observe("op.latency", bad_sec, route="test")
    snap = m.snapshot()
    assert snap["timings"] == {}


def test_h9_metrics_observe_accepts_zero_and_positive():
    m = Metrics()
    m.observe("op.latency", 0.0, route="ok")
    m.observe("op.latency", 0.25, route="ok")
    snap = m.snapshot()
    entry = snap["timings"]["op.latency{route=ok}"]
    assert entry["count"] == 2
    assert entry["min"] == 0.0
    assert entry["max"] == 0.25


@given(key=st.sampled_from(["access_token", "refresh_token", "client_secret", "private_key", "invite_token"]),
       val=st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789", min_size=8, max_size=24))
@settings(**HYP_SETTINGS)
def test_h9_prop_scrub_text_never_leaks_prefixed_inline_secret(key: str, val: str):
    out = scrub_text(f"req {key}={val} done")
    assert val not in out
    assert REDACTED in out


# ─────────────────────────────────────────────────────────────────────────────
# 8. H10 auth/email_otp hardening (Redis key-namespace injection)
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("bad_purpose", ["reset", "", "register:extra", "LOGIN", None])
def test_h10_otp_keys_reject_invalid_purpose(bad_purpose):
    with pytest.raises(HTTPException) as exc:
        email_otp._code_key(bad_purpose, "user@example.com")
    assert exc.value.status_code == 400


@pytest.mark.parametrize("bad_email", [
    "", "a:b@example.com", "a\x00@example.com", "a\r@example.com",
    "a\n@example.com", "a @example.com", "a\t@example.com", "x" * 255, None,
])
def test_h10_otp_keys_reject_namespace_injection(bad_email):
    with pytest.raises(HTTPException) as exc:
        email_otp._cooldown_key("login", bad_email)
    assert exc.value.status_code == 422


@pytest.mark.asyncio
async def test_h10_check_cooldown_rejects_injected_email_before_redis():
    with pytest.raises(HTTPException) as exc:
        await email_otp.check_email_otp_cooldown("victim@example.com:extra", "login", get_settings())
    assert exc.value.status_code == 422


def test_h10_otp_keys_accept_valid():
    assert email_otp._code_key("register", "user@example.com") == "mapr:email_otp:code:register:user@example.com"
    assert email_otp._cooldown_key("login", "user@example.com") == "mapr:email_otp:cd:login:user@example.com"


# ─────────────────────────────────────────────────────────────────────────────
# 9. H11 helper/service_seats & H12 helper/service_pairing hardening
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_h11_mark_group_added_rereads_removed_seat_under_lock(db: AsyncSession):
    owner = await _make_user(db, prefix="mg_o")
    agent = await _make_user(db, user_type="agent", prefix="mg_a")
    room = await _make_room(db, owner, transport="xmtp")
    helper = HelperDevice(owner_user_id=owner.id, device_name="d", platform="linux", token_hash=uuid.uuid4().hex * 2, token_salt=uuid.uuid4().hex)
    db.add(helper)
    await db.flush()
    seat = AgentSeat(helper_id=helper.id, agent_user_id=agent.id, room_id=room.id, agent_key=_uid("k"), kind="codex", xmtp_address="0x" + "2" * 40, group_status="pending")
    db.add(seat)
    await db.commit()

    # Simulate concurrent removal happening inside _can_manage_seat before the write check.
    orig_can_manage = service_seats._can_manage_seat

    async def _concurrent_remove(s_db, s_seat, s_user):
        ok = await orig_can_manage(s_db, s_seat, s_user)
        from sqlalchemy import update as sa_update
        await s_db.execute(sa_update(AgentSeat).where(AgentSeat.id == s_seat.id).values(removed_at=datetime.now(timezone.utc)))
        await s_db.flush()
        return ok

    with patch.object(service_seats, "_can_manage_seat", new=_concurrent_remove):
        with pytest.raises(HTTPException) as exc:
            await service_seats.mark_group_added(db, owner, room.id, seat.id)
    assert exc.value.status_code == 409


@pytest.mark.parametrize("bad_seat_id", ["", "s\x00", "s\ud800"])
def test_h11_heartbeat_rejects_bad_seat_ids(bad_seat_id: str):
    from types import SimpleNamespace
    req = SimpleNamespace(seats=[SimpleNamespace(seat_id=bad_seat_id, status="running")], settings_version=None)
    with pytest.raises(HTTPException) as exc:
        service_seats._validate_heartbeat_ids(req)
    assert exc.value.status_code == 422


@pytest.mark.parametrize("bad_room_id", ["", "r\x00", "r\udfff"])
def test_h11_heartbeat_rejects_bad_settings_version_room_ids(bad_room_id: str):
    from types import SimpleNamespace
    req = SimpleNamespace(seats=[], settings_version={bad_room_id: 1})
    with pytest.raises(HTTPException) as exc:
        service_seats._validate_heartbeat_ids(req)
    assert exc.value.status_code == 422


@pytest.mark.parametrize("bad_origin", [
    "", "ftp://evil.com", "javascript:alert(1)", "https://ok.com\nrm -rf /",
    "https://ok.com\x00evil", "https://ok.com evil", "https://ok.com\ud800", None,
])
@pytest.mark.asyncio
async def test_h12_issue_pairing_code_rejects_unsafe_hub_origin(db: AsyncSession, bad_origin):
    owner = await _make_user(db, prefix="ip_o")
    await db.commit()
    with pytest.raises(HTTPException) as exc:
        await service_pairing.issue_pairing_code(db, owner, bad_origin)
    assert exc.value.status_code == 422


@pytest.mark.parametrize("bad_bearer", [
    None, 123, "", "mhp_a\x00b.c", "mhp_a\nb.c", "mhp_a b.c", "mhp_a\ud800.c", "mhp_\x7f.c",
])
@pytest.mark.asyncio
async def test_h12_authenticate_helper_rejects_dirty_bearer_zero_sql(db: AsyncSession, bad_bearer):
    with _capture_select_sql() as sqls:
        with pytest.raises(HTTPException) as exc:
            await service_pairing.authenticate_helper(db, bad_bearer)
    assert exc.value.status_code == 401
    assert sqls == []


# ─────────────────────────────────────────────────────────────────────────────
# 10. H13 a2a/task_store & H14 core/retention hardening
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("bad_token", [None, 123, "A" * 2049, "A" * 5000])
def test_h13_decode_page_token_resets_oversized_and_non_str(bad_token):
    assert _decode_page_token(bad_token) == (1, None, None)


def test_h13_decode_page_token_valid_roundtrip():
    raw = base64.urlsafe_b64encode(json.dumps({"page": 3, "context_id": "ctx-1", "status": "working"}).encode()).decode()
    assert _decode_page_token(raw) == (3, "ctx-1", "working")


@pytest.mark.parametrize("bad_ctx", [None, 123, "x" * 257, "ctx\x00", "ctx\n", "ctx\u202e"])
def test_h13_clean_context_filter_drops_invalid(bad_ctx):
    assert _clean_context_filter(bad_ctx) is None


def test_h13_clean_context_filter_keeps_valid():
    assert _clean_context_filter("ctx-abc_123") == "ctx-abc_123"


@pytest.mark.asyncio
async def test_h14_reconcile_orphan_files_rejects_non_datetime_now(db: AsyncSession, tmp_path: Path):
    with pytest.raises(ValueError, match="now must be a datetime"):
        await retention.reconcile_orphan_files(db, upload_dir=tmp_path, now="2026-01-01T00:00:00Z")


@pytest.mark.asyncio
async def test_h14_reconcile_orphan_files_top_level_file_cannot_spoof_room_name(db: AsyncSession, tmp_path: Path):
    from app.files.models import RoomFile

    owner = await _make_user(db, prefix="rt_o")
    upload_dir = tmp_path / "spoofroom"
    upload_dir.mkdir()
    room = Room(id="spoofroom", name="spoof", created_by=owner.id, transport="hub", is_active=True)
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner"))
    db.add(RoomFile(room_id="spoofroom", stored_name="doc.txt", filename="doc.txt", size=5, uploaded_by=owner.id))
    await db.commit()

    stray = upload_dir / "doc.txt"
    stray.write_bytes(b"12345")
    future = datetime.now(timezone.utc) + timedelta(hours=2)
    report = await retention.reconcile_orphan_files(db, upload_dir=upload_dir, grace_seconds=10, dry_run=True, now=future)
    assert "doc.txt" not in report.kept_active_files
    assert "spoofroom/doc.txt" in report.dangling_records


# ─────────────────────────────────────────────────────────────────────────────
# 11. Fixed-seed Hypothesis invariants across hardened parsers/guards
# ─────────────────────────────────────────────────────────────────────────────

@given(s=st.text(alphabet="\x00\r\n\t\x7f\u200b\u202e\u2028\u2029\ud800", min_size=1, max_size=8))
@settings(**HYP_SETTINGS)
def test_h_prop_control_chars_always_rejected_by_route_and_search_guards(s: str):
    assert _is_bad_route_id(s) is True
    assert _search_room_id_ok(s) is False


@given(n=st.integers(min_value=129, max_value=300))
@settings(**HYP_SETTINGS)
def test_h_prop_oversized_ids_always_rejected(n: int):
    big = "a" * n
    assert _is_bad_route_id(big) is True
    assert _search_room_id_ok(big) is False
    assert _bad_rev_id("room1", big) is True


@given(page=st.integers(min_value=1, max_value=500))
@settings(**HYP_SETTINGS)
def test_h_prop_task_store_page_token_roundtrip(page: int):
    raw = base64.urlsafe_b64encode(json.dumps({"page": page, "context_id": "ctx", "status": "queued"}).encode()).decode()
    assert _decode_page_token(raw) == (page, "ctx", "queued")
