"""Wave 169B approval/helper/auth boundary hardening and hot-path SQL ratchets.

Fixed-seed properties pin the trust-boundary contract.  PostgreSQL-only SQL
ratchets count every real SELECT emitted by the HTTP hot path; they are exact
so an added round trip cannot hide inside a loose upper bound.
"""
from __future__ import annotations

import json
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from hypothesis import given, seed, settings, strategies as st
from pydantic import ValidationError
from sqlalchemy import Engine, event, func, select

from conftest import test_session as sessions

from app.approval import service as approval_service
from app.approval.models import ActionGrant
from app.approval.routes import CreateApprovalRequest
from app.approval.service import validate_approval_metadata
from app.auth import google_oauth, rate_limit_proxy
from app.config import Settings
from app.core.security import create_access_token
from app.helper import service as helper_service, work_state
from app.helper.models import HelperDevice
from app.helper.service_work_states import set_seat_work_state_by_helper
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User

HELPERS = "/api/v1/helpers"
ROOMS = "/api/v1/rooms"


@contextmanager
def capture_sql():
    statements: list[str] = []

    def capture(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    event.listen(Engine, "before_cursor_execute", capture)
    try:
        yield statements
    finally:
        event.remove(Engine, "before_cursor_execute", capture)


def require_postgresql(db) -> None:
    if db.get_bind().dialect.name != "postgresql":
        pytest.skip("SQL shape ratchet requires real PostgreSQL")


def headers(user: User) -> dict[str, str]:
    return {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}


def helper_headers(paired: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {paired['helper_token']}"}


def make_user(label: str) -> User:
    return User(
        id=str(uuid.uuid4()),
        username=f"w169-{label}-{uuid.uuid4().hex[:12]}",
        display_name=f"wave169 {label}",
        user_type="human",
    )


async def seed_room(db, label: str, *, transport: str = "xmtp"):
    owner = make_user(label)
    db.add(owner)
    await db.flush()
    room = Room(
        id=str(uuid.uuid4()),
        name=f"wave169 {label} room",
        description="wave169 boundary room",
        created_by=owner.id,
        is_active=True,
        transport=transport,
    )
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id))
    await db.commit()
    return owner, room


async def pair_helper(client, owner: User) -> dict:
    response = await client.post(f"{HELPERS}/pairing-codes", headers=headers(owner))
    assert response.status_code == 201, response.text
    response = await client.post(
        f"{HELPERS}/pair",
        json={"code": response.json()["code"], "device_name": "wave169 helper", "platform": "linux"},
    )
    assert response.status_code == 200, response.text
    return response.json()


async def create_seat(client, paired: dict, room_id: str, *, agent_key: str = "codex") -> dict:
    response = await client.post(
        f"{HELPERS}/me/seats",
        headers=helper_headers(paired),
        json={
            "via": "local",
            "room_id": room_id,
            "agent_key": agent_key,
            "kind": "codex",
            "display_name": "Wave169 Codex",
            "xmtp_address": "0x" + "a" * 40,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


async def paired_helper_with_seat(client, db, label: str):
    owner, room = await seed_room(db, label)
    paired = await pair_helper(client, owner)
    grant = await create_seat(client, paired, room.id)
    return owner, room, paired, grant


@seed(16902)
@settings(max_examples=24, database=None, deadline=None)
@given(
    invisible=st.sampled_from("\u115f\u1160\u2800\u3164\uffa0\u034f\u17b4\u180b\ufe0f"),
    visible=st.text(alphabet="abc家🙂", max_size=16),
)
def test_approval_single_line_text_rejects_invisible_unicode(invisible: str, visible: str):
    baseline = visible or "x"
    assert CreateApprovalRequest(title=baseline).title == baseline
    with pytest.raises(ValidationError):
        CreateApprovalRequest(title=baseline + invisible + "🙂")
    with pytest.raises(ValidationError):
        CreateApprovalRequest(title=baseline, risk_summary="risk" + invisible)


@seed(16902)
@settings(max_examples=24, database=None, deadline=None)
@given(
    invisible=st.sampled_from("\u115f\u1160\u2800\u3164\uffa0\u034f\u17b4\u180b\ufe0f"),
    visible=st.text(alphabet="abc家🙂", max_size=16),
)
def test_approval_metadata_rejects_invisible_unicode(invisible: str, visible: str):
    baseline = visible or "x"
    validate_approval_metadata({"note": baseline})
    with pytest.raises(ValueError, match="forbidden control"):
        validate_approval_metadata({"note": baseline + invisible + "🙂"})


@seed(16902)
@settings(max_examples=12, database=None, deadline=None)
@given(number=st.sampled_from((float("nan"), float("inf"), float("-inf"))))
def test_approval_metadata_never_accepts_nonfinite_json_numbers(number: float):
    with pytest.raises(ValueError, match="finite JSON"):
        validate_approval_metadata({"params": {"value": number}})
    with pytest.raises(ValidationError):
        CreateApprovalRequest(title="finite", metadata={"params": [number]})


@pytest.mark.asyncio
async def test_revoked_helper_stale_snapshot_cannot_pull_room_inventory(client, db):
    _owner, _room, paired, _grant = await paired_helper_with_seat(client, db, "revoked-rooms")
    helper = await db.get(HelperDevice, paired["helper_id"])
    assert helper is not None and helper.revoked_at is None

    async with sessions() as other:
        stored = await other.get(HelperDevice, helper.id)
        assert stored is not None
        stored.revoked_at = datetime.now(timezone.utc)
        await other.commit()

    with pytest.raises(HTTPException) as excinfo:
        await helper_service.list_helper_rooms(db, helper)
    assert excinfo.value.status_code == 401


@pytest.mark.asyncio
async def test_revoked_helper_stale_snapshot_cannot_pull_seat_status(client, db):
    _owner, _room, paired, grant = await paired_helper_with_seat(client, db, "revoked-seat")
    helper = await db.get(HelperDevice, paired["helper_id"])
    assert helper is not None and helper.revoked_at is None

    async with sessions() as other:
        stored = await other.get(HelperDevice, helper.id)
        assert stored is not None
        stored.revoked_at = datetime.now(timezone.utc)
        await other.commit()

    with pytest.raises(HTTPException) as excinfo:
        await helper_service.get_seat(db, helper, grant["seat_id"])
    assert excinfo.value.status_code == 401


@pytest.mark.asyncio
async def test_revoked_helper_stale_snapshot_cannot_write_work_state(client, db):
    _owner, room, paired, grant = await paired_helper_with_seat(client, db, "revoked-write")
    helper = await db.get(HelperDevice, paired["helper_id"])
    assert helper is not None and helper.revoked_at is None

    async with sessions() as other:
        stored = await other.get(HelperDevice, helper.id)
        assert stored is not None
        stored.revoked_at = datetime.now(timezone.utc)
        await other.commit()

    with pytest.raises(HTTPException) as excinfo:
        await set_seat_work_state_by_helper(db, helper, room.id, grant["seat_id"], "working")
    assert excinfo.value.status_code == 401


def test_malformed_forwarded_hops_collapse_to_one_bounded_bucket(monkeypatch):
    monkeypatch.setattr(rate_limit_proxy, "_effective_trusted_proxies", lambda: ["10.0.0.0/8"])

    def request(forwarded: str):
        return SimpleNamespace(
            client=SimpleNamespace(host="10.0.0.8"),
            headers={"X-Forwarded-For": forwarded},
        )

    first = rate_limit_proxy._client_ip(request("not-an-ip-1"))
    second = rate_limit_proxy._client_ip(request("not-an-ip-2"))
    assert first == second == rate_limit_proxy._client_ip(request(" , ")) == "10.0.0.8"


@pytest.mark.asyncio
async def test_helper_seat_token_refresh_uses_exactly_seven_selects(client, db):
    require_postgresql(db)
    _owner, _room, paired, seat = await paired_helper_with_seat(client, db, "token-sql")

    with capture_sql() as statements:
        response = await client.post(
            f"{HELPERS}/me/seats/{seat['seat_id']}/token",
            headers=helper_headers(paired),
        )

    assert response.status_code == 200, response.text
    selects = [sql for sql in statements if sql.lstrip().upper().startswith("SELECT")]
    assert len(selects) == 7, selects


@pytest.mark.asyncio
async def test_batch_approval_hot_path_uses_exactly_three_reads(client, db):
    owner, room = await seed_room(db, "batch-sql", transport="hub")
    require_postgresql(db)
    approval = await approval_service.create_approval(
        db, room.id, owner.id, "Wave169 batch read count", transport=room.transport,
    )
    with capture_sql() as statements:
        response = await client.post(
            "/api/v1/approvals/batch-decide",
            headers=headers(owner),
            json={"approval_ids": [approval.id], "decision": "rejected"},
        )

    assert response.status_code == 200, response.text
    reads = [sql for sql in statements if sql.lstrip().upper().startswith(("SELECT", "WITH"))]
    assert len(reads) == 3, reads


@pytest.mark.asyncio
async def test_batch_retry_after_another_session_claims_only_emits_once(db, monkeypatch):
    require_postgresql(db)
    owner, room = await seed_room(db, "batch-retry", transport="hub")
    approval = await approval_service.create_approval(
        db, room.id, owner.id, "Wave169 concurrent decision", transport=room.transport,
    )
    broadcasts = []
    load_decision_state = approval_service._load_decision_state

    async def broadcast(room_id, payload, system_text):
        broadcasts.append((room_id, payload["id"]))

    async def load_after_first_claim(session, approval_id, decider_id):
        if session is db:
            async with sessions() as other:
                await approval_service.decide_approval(other, approval_id, decider_id, "approved", None)
        return await load_decision_state(session, approval_id, decider_id)

    monkeypatch.setattr(approval_service, "_broadcast_approval_frames", broadcast)
    monkeypatch.setattr(approval_service, "_load_decision_state", load_after_first_claim)

    results = await approval_service.decide_batch(db, [approval.id], owner.id, "approved")

    assert [result.status for result in results] == ["approved"]
    assert broadcasts == [(room.id, approval.id)]
    assert await db.scalar(
        select(func.count()).select_from(ActionGrant).where(ActionGrant.approval_id == approval.id)
    ) == 1


@seed(16902)
@settings(max_examples=16, database=None, deadline=None)
@given(zone=st.text(alphabet="abcdef0123456789", min_size=1, max_size=12))
def test_ipv6_scope_does_not_change_rate_limit_bucket(zone):
    assert rate_limit_proxy._rate_limit_bucket_key(f"fe80::1%{zone}") == "fe80::1"


@seed(16902)
@settings(max_examples=16, database=None, deadline=None)
@given(timestamp=st.integers(min_value=2**63, max_value=2**128))
def test_work_state_ignores_out_of_range_storage_timestamps(timestamp):
    assert work_state._parse_stored(json.dumps({
        "work_state": "working",
        "updated_at": timestamp,
    })) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("expiry", [float("inf"), float("-inf"), None, []])
async def test_google_non_numeric_jwt_expiration_is_unauthorized(monkeypatch, expiry):
    import jwt

    from test_email_and_google_auth import _generate_rsa_jwk

    config = Settings(google_client_id="wave169-google-test")
    key, jwk = _generate_rsa_jwk()

    async def get_jwk(kid, settings):
        return jwk

    monkeypatch.setattr(google_oauth, "_get_jwk_for_kid", get_jwk)
    token = jwt.encode({
        "exp": expiry,
        "sub": "wave169-test-subject",
        "aud": config.google_client_id,
        "iss": "https://accounts.google.com",
    }, key, algorithm="RS256", headers={"kid": jwk["kid"]})
    with pytest.raises(HTTPException) as excinfo:
        await google_oauth.verify_google_id_token(token, config)
    assert excinfo.value.status_code == 401
