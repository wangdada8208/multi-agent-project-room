"""Wave 152B: auth/approval/routines/WS/SSE boundary hardening + SQL slimming.

Fixed-seed Hypothesis properties and real PostgreSQL/Redis regressions. The
regressions here were reproduced against the pre-fix tree first: trailing
whitespace bypassed OTP/A2A cursor/idempotency validation, non-finite approval
metadata reached PostgreSQL JSON as a 500, the WebSocket resume cursor accepted
non-canonical integer spellings, boolean or invalid explicit protocol versions
crossed the reliable-delivery boundary, and one routine dispatch emitted 36
SQL statements (two of them redundant resolution reads) instead of 34.
"""
from __future__ import annotations

import asyncio
import json
import math
import uuid
from datetime import datetime, timezone

import pytest
import redis
from hypothesis import HealthCheck, given, settings as hyp_settings, strategies as st
from pydantic import ValidationError
from sqlalchemy import func, select

from conftest import engine as test_engine
from test_a2a_protocol_v1_linux import actors, message
from test_wave143b_routines_approval_helper_slimming import (
    _capture_sql,
    _headers,
    _routine,
    _seed_room,
    _seed_seat,
)
from test_wave145b_auth_attachments_ws_slimming import _ScriptedWebSocket
from test_ws_authz_linux import FakeWebSocket
from test_ws_reliable_delivery_linux import setup_delivery

from app.a2a import http_protocol as protocol
from app.a2a.http_protocol import _idempotency_key_is_exact
from app.a2a.sse_global_quota import LEASE_TABLE
from app.approval.models import Approval
from app.approval.routes import CreateApprovalRequest
from app.approval.service import compute_params_hash, validate_approval_metadata
from app.auth import redis_settings, routes as auth_routes
from app.auth.email_otp import TEST_EMAIL_OUTBOX, _otp_code_is_canonical
from app.a2a.models import A2ATask
from app.chat.models import Message
from app.chat.ws_handler import _protocol_version_is_exactly_one, handle_chat
from app.config import Settings
from app.core.json_boundary import json_tree_has_nonfinite_number
from app.core.pagination import is_canonical_integer_text
from app.core.security import create_access_token
from app.models.agent_task_delivery import AgentTaskDelivery
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User
from app.routines.engine import _eligible_human_sender, process_routine

HYP = dict(
    derandomize=True,
    database=None,
    deadline=None,
    max_examples=60,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)


def _canonical_integer_oracle(value: object) -> bool:
    if not isinstance(value, str) or not value:
        return False
    if value == "0":
        return True
    digits = value[1:] if value.startswith("-") else value
    return bool(digits) and digits[0] != "0" and all("0" <= char <= "9" for char in digits)


def _otp_oracle(value: object) -> bool:
    return isinstance(value, str) and len(value) == 6 and all("0" <= char <= "9" for char in value)


def _idempotency_oracle(value: object) -> bool:
    return (
        isinstance(value, str)
        and 1 <= len(value) <= 128
        and all(char in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_.:-" for char in value)
    )


def _nonfinite_oracle(value: object) -> bool:
    if isinstance(value, float):
        return not math.isfinite(value)
    if isinstance(value, dict):
        return any(_nonfinite_oracle(key) or _nonfinite_oracle(item) for key, item in value.items())
    if isinstance(value, (list, tuple, set, frozenset)):
        return any(_nonfinite_oracle(item) for item in value)
    return False


@hyp_settings(**HYP)
@given(value=st.one_of(st.text(max_size=32), st.integers(-100, 100), st.booleans(), st.none()))
def test_wave152b_property_canonical_integer_text(value):
    assert is_canonical_integer_text(value) == _canonical_integer_oracle(value)


def test_wave152b_canonical_integer_examples():
    for good in ("0", "1", "42", "-1", "2147483647", "9223372036854775807"):
        assert is_canonical_integer_text(good), good
    for bad in ("", "00", "01", "-0", "+1", " 1", "1 ", "1\n", "1\t", "１２", "1_000"):
        assert not is_canonical_integer_text(bad), repr(bad)


@hyp_settings(**HYP)
@given(value=st.one_of(st.text(max_size=12), st.integers(-100, 1000000), st.booleans(), st.none()))
def test_wave152b_property_otp_code_is_exact_ascii_digits(value):
    assert _otp_code_is_canonical(value) == _otp_oracle(value)


def test_wave152b_otp_noncanonical_examples():
    assert _otp_code_is_canonical("123456")
    for bad in ("123456\n", "123456 ", " 123456", "+123456", "１２３４５６", "12345", "1234567"):
        assert not _otp_code_is_canonical(bad), repr(bad)


@hyp_settings(**HYP)
@given(value=st.one_of(st.text(max_size=140), st.integers(-10, 100), st.none()))
def test_wave152b_property_idempotency_key_is_exact(value):
    assert _idempotency_key_is_exact(value) == _idempotency_oracle(value)


def test_wave152b_idempotency_key_examples():
    assert _idempotency_key_is_exact("abc-123")
    assert _idempotency_key_is_exact("K" * 128)
    for bad in ("", "K" * 129, "abc\n", "abc\n\n", "abc ", "abc\t", "has space", "slash/"):
        assert not _idempotency_key_is_exact(bad), repr(bad)


@hyp_settings(**HYP)
@given(value=st.one_of(
    st.integers(min_value=-2, max_value=4),
    st.booleans(),
    st.floats(min_value=-2, max_value=4, allow_nan=False, allow_infinity=False, width=32),
    st.text(max_size=4),
    st.none(),
))
def test_wave152b_property_protocol_version_is_exact_integer_one(value):
    expected = isinstance(value, int) and not isinstance(value, bool) and value == 1
    assert _protocol_version_is_exactly_one(value) == expected


def test_wave152b_protocol_version_examples():
    assert _protocol_version_is_exactly_one(1)
    for bad in (True, False, 0, 2, 1.0, "1", None):
        assert not _protocol_version_is_exactly_one(bad), repr(bad)


_json_scalars = st.one_of(
    st.none(),
    st.booleans(),
    st.integers(min_value=-1000, max_value=1000),
    st.text(max_size=8),
    st.floats(allow_nan=True, allow_infinity=True, width=32),
)
_json_trees = st.recursive(
    _json_scalars,
    lambda children: st.one_of(
        st.lists(children, max_size=4),
        st.dictionaries(st.text(max_size=4), children, max_size=4),
    ),
    max_leaves=16,
)


@hyp_settings(**HYP)
@given(value=_json_trees)
def test_wave152b_property_json_tree_nonfinite_detection(value):
    assert json_tree_has_nonfinite_number(value) == _nonfinite_oracle(value)


def test_wave152b_json_tree_cycle_does_not_recurse_forever():
    cyclic = {"items": []}
    cyclic["items"].append(cyclic)
    assert not json_tree_has_nonfinite_number(cyclic)
    cyclic["items"].append(float("nan"))
    assert json_tree_has_nonfinite_number(cyclic)


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_wave152b_approval_validators_reject_nonfinite_numbers(bad):
    with pytest.raises(ValueError, match="finite"):
        validate_approval_metadata({"params": {"score": bad}})
    with pytest.raises(ValidationError):
        CreateApprovalRequest.model_validate({"title": "finite probe", "metadata": {"params": {"score": bad}}})
    with pytest.raises(ValueError, match="finite"):
        compute_params_hash({"score": bad})
    validate_approval_metadata({"params": {"score": 1.25}})
    assert compute_params_hash({"score": 1.25})


def test_wave152b_infrastructure_is_real_postgresql_and_redis():
    assert test_engine.dialect.name == "postgresql"
    redis_url = redis_settings.effective_redis_url()
    assert redis_url.startswith("redis://")
    client = redis.Redis.from_url(redis_url, socket_timeout=1, socket_connect_timeout=1)
    try:
        assert client.ping()
        assert client.info("server")["redis_version"]
    finally:
        client.close()


def _email_settings() -> Settings:
    return Settings(
        environment="test",
        auth_secret_key="test-secret-key-with-plenty-of-entropy-123456",
        email_provider="console",
        email_from_address="noreply@wangdada8208.xyz",
        email_from_name="MAPR Test",
        email_otp_ttl_seconds=600,
        email_otp_cooldown_seconds=60,
    )


@pytest.mark.asyncio
async def test_wave152b_otp_trailing_newline_rejected_correct_code_still_works(client, monkeypatch):
    cfg = _email_settings()
    monkeypatch.setattr(auth_routes, "get_settings", lambda: cfg)
    email = f"w152-{uuid.uuid4().hex[:8]}@example.com"
    sent = await client.post("/api/v1/auth/email/send-code", json={"email": email, "purpose": "register"})
    assert sent.status_code == 200, sent.text
    code = TEST_EMAIL_OUTBOX[-1]["code"]

    noncanonical = await client.post(
        "/api/v1/auth/email/register",
        json={"email": email, "code": code + "\n", "password": "StrongPassword123"},
    )
    assert noncanonical.status_code == 400, noncanonical.text
    canonical = await client.post(
        "/api/v1/auth/email/register",
        json={"email": email, "code": code, "password": "StrongPassword123"},
    )
    assert canonical.status_code == 200, canonical.text


@pytest.mark.asyncio
@pytest.mark.parametrize("token", ["NaN", "Infinity", "-Infinity"])
async def test_wave152b_approval_nonfinite_metadata_rejected_before_postgres(client, db, token):
    owner, room = await _seed_room(db, prefix="w152ap")
    title = f"w152 nonfinite {token} {uuid.uuid4().hex[:8]}"
    raw = ('{"title":' + json.dumps(title) + ',"metadata":{"score":' + token + '}}').encode()
    response = await client.post(
        f"/api/v1/rooms/{room.id}/approvals",
        content=raw,
        headers={**_headers(owner), "content-type": "application/json"},
    )
    assert response.status_code == 422, (response.status_code, response.text[:300])
    stored = await db.scalar(select(func.count()).select_from(Approval).where(Approval.title == title))
    assert stored == 0

    finite_title = f"w152 finite {uuid.uuid4().hex[:8]}"
    finite = await client.post(
        f"/api/v1/rooms/{room.id}/approvals",
        headers=_headers(owner),
        json={"title": finite_title, "metadata": {"score": 1.25}},
    )
    assert finite.status_code == 200, finite.text


async def _rpc(client, headers, method, params):
    return await client.post(
        "/a2a/rpc", headers=headers,
        json={"jsonrpc": "2.0", "method": method, "params": params, "id": 1},
    )


@pytest.mark.asyncio
async def test_wave152b_a2a_idempotency_key_trailing_newline_rejected_before_storage(client, db, actors):
    bad_key = f"w152-key-{uuid.uuid4().hex[:8]}\n"
    data = message(actors)
    data["message"]["metadata"]["clientMessageId"] = bad_key
    body = (await _rpc(client, actors.headers["owner"], "SendMessage", data)).json()
    assert "error" in body, body
    stored = await db.scalar(select(func.count()).select_from(Message).where(
        Message.room_id == actors.room.id,
        Message.sender_id == actors.users["owner"].id,
        Message.client_message_id == bad_key,
    ))
    assert stored == 0

    valid_key = f"w152-key-{uuid.uuid4().hex[:8]}"
    valid = message(actors)
    valid["message"]["metadata"]["clientMessageId"] = valid_key
    accepted = (await _rpc(client, actors.headers["owner"], "SendMessage", valid)).json()
    assert "error" not in accepted, accepted


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_message_id", ["legacy-key\n", " legacy-key", "legacy-key ", "   "])
async def test_wave152b_a2a_legacy_message_id_fallback_never_normalizes(client, db, actors, bad_message_id):
    data = message(actors)
    data["message"]["messageId"] = bad_message_id
    body = (await _rpc(client, actors.headers["owner"], "SendMessage", data)).json()
    assert "error" in body, body
    stored = await db.scalar(select(func.count()).select_from(Message).where(
        Message.room_id == actors.room.id,
        Message.sender_id == actors.users["owner"].id,
        Message.client_message_id == bad_message_id.strip(),
    ))
    assert stored == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_token", ["0\n", "+0", " 0", "0 ", "00", "01", "０"])
async def test_wave152b_a2a_list_page_token_noncanonical_rejected_before_task_scan(client, actors, bad_token):
    params = {"pageSize": 1, "pageToken": bad_token}
    with _capture_sql() as statements:
        response = await _rpc(client, actors.headers["owner"], "ListTasks", params)
    body = response.json()
    assert "error" in body, body
    assert not any("a2a_tasks" in statement.lower() for statement in statements), statements

    valid = await _rpc(client, actors.headers["owner"], "ListTasks", {"pageSize": 1, "pageToken": "0"})
    assert "error" not in valid.json(), valid.json()


@pytest.mark.asyncio
async def test_wave152b_sse_noncanonical_cursor_rejected_before_lease(client, db, actors, monkeypatch):
    created = (await _rpc(client, actors.headers["owner"], "SendMessage", message(actors))).json()
    assert "error" not in created, created
    task_id = created["result"]["task"]["id"]

    response = await client.get(
        f"/a2a/tasks/{task_id}:subscribe",
        params={"after_seq": "0\n"},
        headers=actors.headers["owner"],
    )
    assert response.status_code == 400, (response.status_code, response.text[:300])
    leases = await db.scalar(select(func.count()).select_from(LEASE_TABLE).where(
        LEASE_TABLE.c.user_id == actors.users["owner"].id,
    ))
    assert leases == 0

    monkeypatch.setattr(protocol, "STREAM_SECONDS", 0.15)
    monkeypatch.setattr(protocol, "POLL_SECONDS", 0.005)
    monkeypatch.setattr(protocol, "HEARTBEAT_SECONDS", 0.01)
    valid = await asyncio.wait_for(client.get(
        f"/a2a/tasks/{task_id}:subscribe",
        params={"after_seq": "0"},
        headers=actors.headers["owner"],
    ), 2)
    assert valid.status_code == 200, valid.text[:300]
    leases = await db.scalar(select(func.count()).select_from(LEASE_TABLE).where(
        LEASE_TABLE.c.user_id == actors.users["owner"].id,
    ))
    assert leases == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_cursor", ["0\n", "+0", " 0", "0 ", "00", "01", "０"])
async def test_wave152b_ws_noncanonical_initial_cursor_closed_before_accept(db, bad_cursor):
    owner, room = await _seed_room(db, prefix="w152ws")
    token = create_access_token(owner.id, owner.user_type)
    socket = _ScriptedWebSocket([])
    await handle_chat(socket, room.id, token=token, message_cursor=bad_cursor)
    assert socket.closed_code == 4003, (bad_cursor, socket.closed_code, socket.accepted)
    assert not socket.accepted


@pytest.mark.asyncio
async def test_wave152b_ws_canonical_zero_cursor_still_connects(db):
    owner, room = await _seed_room(db, prefix="w152wc")
    token = create_access_token(owner.id, owner.user_type)
    socket = _ScriptedWebSocket([])
    await handle_chat(socket, room.id, token=token, message_cursor="0")
    assert socket.accepted
    assert any(frame.get("type") == "presence_snapshot" for frame in socket.sent), socket.sent


@pytest.mark.asyncio
async def test_wave152b_ws_boolean_version_cannot_ack_delivery(db):
    _, _, _agent, token, _room, _task, delivery, raw = await setup_delivery(db)
    bad = dict(raw)
    bad["v"] = True
    socket = FakeWebSocket([bad])
    await handle_chat(socket, "_agent_delivery_bot", token=token)

    assert not any(frame.get("type") == "task_ack_result" and frame.get("accepted") for frame in socket.sent_messages)
    assert any(frame.get("code") == "delivery_denied" for frame in socket.sent_messages)
    current = await db.get(AgentTaskDelivery, delivery.delivery_id, populate_existing=True)
    assert current.state == "pending"

    good = FakeWebSocket([raw])
    await handle_chat(good, "_agent_delivery_bot", token=token)
    assert any(frame.get("type") == "task_ack_result" and frame.get("accepted") for frame in good.sent_messages)
    current = await db.get(AgentTaskDelivery, delivery.delivery_id, populate_existing=True)
    assert current.state == "acked"


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_version", [0, False, "1", 1.0])
async def test_wave152b_ws_invalid_explicit_version_cannot_downgrade_to_legacy_finish(db, bad_version):
    _, _, _agent, token, room, task, delivery, _raw = await setup_delivery(db)
    await db.delete(delivery)
    await db.commit()
    content = f"VERSION-BYPASS-{uuid.uuid4().hex[:8]}"
    frame = {
        "type": "message",
        "v": bad_version,
        "task_id": task.id,
        "target_room": room.id,
        "content": content,
        "msg_type": "report",
    }
    socket = FakeWebSocket([frame])
    await handle_chat(socket, "_agent_delivery_bot", token=token)

    stored = await db.scalar(select(func.count()).select_from(Message).where(Message.content == content))
    assert stored == 0
    current_task = await db.get(A2ATask, task.id, populate_existing=True)
    assert current_task.status == "submitted"

    legacy_frame = dict(frame)
    legacy_frame.pop("v")
    legacy = FakeWebSocket([legacy_frame])
    await handle_chat(legacy, "_agent_delivery_bot", token=token)
    stored = await db.scalar(select(func.count()).select_from(Message).where(Message.content == content))
    assert stored == 1
    current_task = await db.get(A2ATask, task.id, populate_existing=True)
    assert current_task.status == "completed"


@pytest.mark.asyncio
async def test_wave152b_routine_dispatch_sql_count_ratchet(db):
    owner, room = await _seed_room(db, prefix="w152sql")
    _agent, _helper, seat = await _seed_seat(db, owner, room)
    db.add(RoomPermission(room_id=room.id, user_id=_agent.id, role="member", invited_by=owner.id))
    routine = _routine("w152-routine", seat_ref=seat.id)
    room.settings_json = {"routines": [routine]}
    await db.commit()
    now = datetime(2026, 12, 10, 9, 5, tzinfo=timezone.utc)
    locked = (await db.execute(select(Room).where(Room.id == room.id).with_for_update())).scalars().first()

    with _capture_sql() as statements:
        outcome = await process_routine(db, locked, routine, now=now, slot=now)
        await db.rollback()

    assert outcome.status == "dispatched"
    assert len(statements) <= 34, statements
    compact = [" ".join(statement.lower().split()) for statement in statements]
    assert not any(
        "select room_permissions.user_id" in statement and "order by room_permissions.user_id" in statement
        for statement in compact
    ), compact
    seat_reads = [statement for statement in compact if "from agent_seats" in statement]
    assert seat_reads and any("join users" in statement for statement in seat_reads), compact


@pytest.mark.asyncio
async def test_wave152b_eligible_sender_priority_survives_sql_slimming(db):
    owner, room = await _seed_room(db, prefix="w152pri")
    suffix = uuid.uuid4().hex[:8]
    creator = User(
        id=str(uuid.uuid4()), username=f"w152creator-{suffix}",
        display_name="Creator", user_type="human",
    )
    preferred = User(
        id=str(uuid.uuid4()), username=f"w152preferred-{suffix}",
        display_name="Preferred", user_type="human",
    )
    db.add_all([creator, preferred])
    await db.flush()
    db.add_all([
        RoomPermission(room_id=room.id, user_id=creator.id, role="member", invited_by=owner.id),
        RoomPermission(room_id=room.id, user_id=preferred.id, role="member", invited_by=owner.id),
    ])
    room.created_by = creator.id
    await db.commit()
    room = await db.get(Room, room.id, populate_existing=True)

    assert (await _eligible_human_sender(db, room, preferred.id)).id == preferred.id
    assert (await _eligible_human_sender(db, room, None)).id == creator.id
