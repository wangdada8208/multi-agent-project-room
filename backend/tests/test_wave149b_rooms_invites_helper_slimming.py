"""Wave 149B: boundary hardening and SQL slimming gates for rooms/invites/helpers.

The property tests are deterministic (``derandomize=True``) and are written
against the fixed wire contract.  The API regressions run in the same real
PostgreSQL + Redis configuration as the rest of the backend suite and pin the
boundary behavior end to end.  SQL ratchets count real emitted statements;
they intentionally fail on the pre-fix N+1/per-stream query shapes.
"""

from __future__ import annotations

import json
import re
import uuid
from base64 import urlsafe_b64encode
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from eth_account.messages import encode_defunct
from fastapi import HTTPException
from hypothesis import HealthCheck, given, settings as hypothesis_settings, strategies as st
from pydantic import ValidationError
from sqlalchemy import Engine, event, func, select

from _signing import new_wallet
from app.activity.models import ActivityCheckpoint, ActivityEvent
from app.activity.schemas import SafeActivityEventIn, SignedCheckpointIn
from app.activity.service import _preload_checkpoint_states
from app.api.invites_support import (
    CreateInviteRequest,
    DenyRedemptionRequest,
    NonceRequest,
    RedeemInviteRequest,
)
from app.api.permissions import RevocationConfirmRequest
from app.api.rooms import ShareLinkRequest, XmtpBindingRequest, room_page_after
from app.api.templates import CreateFromTemplateRequest
from app.core.security import create_access_token
from app.core.text import normalize_visible_name
from app.helper.models import AgentSeat, HelperCode
from app.helper.schemas import HeartbeatAgent, HeartbeatRequest, JoinTicketRequest
from app.models.room import Room
from app.models.room_invite import RoomInvite
from app.models.room_invite_redemption import RoomInviteRedemption
from app.models.room_permission import RoomPermission
from app.models.user import User
from app.models.xmtp_auth_nonce import XmtpAuthNonce

BASE = "/api/v1/helpers"
ROOMS = "/api/v1/rooms"
INVITES = "/api/v1/invites"
CHECKPOINT_PREFIX = "MAPR1-LEDGER-CHECKPOINT "

SEAT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
ROOM_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,35}$")
HEARTBEAT_AGENT_KEY_RE = re.compile(
    r"^([a-z0-9][a-z0-9-]{0,62}|magpie:[a-z0-9][a-z0-9-]{0,62}|manual:[0-9a-f-]{36})$"
)
NONCE_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
XMTP_GROUP_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/+=_-]{0,127}$")


@contextmanager
def capture_sql():
    records: list[tuple[str, object]] = []

    def capture(conn, cursor, statement, parameters, context, executemany):
        records.append((statement, parameters))

    event.listen(Engine, "before_cursor_execute", capture)
    try:
        yield records
    finally:
        event.remove(Engine, "before_cursor_execute", capture)


def _headers(user: User) -> dict[str, str]:
    return {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}


def _helper_headers(paired: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {paired['helper_token']}"}


def _user(label: str, *, user_type: str = "human") -> User:
    return User(
        id=str(uuid.uuid4()),
        username=f"w149-{label}-{uuid.uuid4().hex[:12]}",
        display_name=f"w149 {label}",
        user_type=user_type,
    )


async def _seed_room(db, label: str, *, transport: str = "xmtp"):
    owner = _user(f"{label}-owner")
    db.add(owner)
    await db.flush()
    room = Room(
        id=str(uuid.uuid4()),
        name=f"w149 {label} room",
        description="wave149 boundary room",
        created_by=owner.id,
        is_active=True,
        transport=transport,
    )
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id))
    await db.commit()
    return owner, room


@pytest_asyncio.fixture
async def paired_helper(client, db):
    owner, room = await _seed_room(db, "paired")
    code = (
        await client.post(f"{BASE}/pairing-codes", headers=_headers(owner))
    ).json()["code"]
    response = await client.post(
        f"{BASE}/pair",
        json={"code": code, "device_name": "wave149 helper", "platform": "linux"},
    )
    assert response.status_code == 200, response.text
    paired = response.json()
    return owner, room, paired


async def _make_seat(client, paired, room_id: str, wallet, *, agent_key: str = "codex", kind: str = "codex"):
    response = await client.post(
        f"{BASE}/me/seats",
        headers=_helper_headers(paired),
        json={
            "via": "local",
            "room_id": room_id,
            "agent_key": agent_key,
            "kind": kind,
            "display_name": f"wave149 {agent_key}",
            "xmtp_address": wallet.address,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def sign_checkpoint(account, *, room_id: str, stream_id: str, head_seq: int, head_hash: str, created_at: str) -> dict:
    payload = {
        "version": 1,
        "room_id": room_id,
        "stream_id": stream_id,
        "head_seq": head_seq,
        "head_hash": head_hash,
        "entry_count": head_seq,
        "created_at": created_at,
    }
    message = CHECKPOINT_PREFIX + json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    signature = account.sign_message(encode_defunct(text=message)).signature.hex()
    return {
        **payload,
        "signer": account.address,
        "signature": "0x" + signature.removeprefix("0x"),
    }


def _encode_cursor(values: list[object]) -> str:
    payload = json.dumps(values, separators=(",", ":"))
    return urlsafe_b64encode(payload.encode()).decode().rstrip("=")


def _activity_event(room_id: str, actor_id: str, *, created_at: str) -> dict:
    return {
        "id": str(uuid.uuid4()),
        "room_id": room_id,
        "actor_kind": "human",
        "actor_id": actor_id,
        "kind": "message_sent",
        "status": "ok",
        "created_at": created_at,
    }


async def _seed_redemption_queue(db, label: str, *, count: int):
    now = datetime.now(timezone.utc)
    owner, room = await _seed_room(db, f"{label}-queue")
    invite = RoomInvite(
        token=f"w149-{label}-{uuid.uuid4().hex[:24]}",
        room_id=room.id,
        created_by=owner.id,
        proposed_scopes=[],
        expires_at=now + timedelta(days=1),
        max_uses=16,
        use_count=0,
        requires_approval=True,
        role="member",
    )
    db.add(invite)
    redemptions: list[RoomInviteRedemption] = []
    applicants: list[User] = []
    for index in range(count):
        applicant = _user(f"{label}-applicant-{index}")
        db.add(applicant)
        await db.flush()
        redemption = RoomInviteRedemption(
            id=str(uuid.uuid4()),
            token=invite.token,
            kind="human",
            status="pending",
            redeemer_user_id=applicant.id,
            expires_at=now + timedelta(hours=12),
            created_at=now - timedelta(seconds=index),
        )
        db.add(redemption)
        redemptions.append(redemption)
        applicants.append(applicant)
    await db.commit()
    return owner, room, invite, redemptions, applicants


# ── deterministic wire-boundary properties ──────────────────────────────


@hypothesis_settings(
    derandomize=True,
    database=None,
    deadline=None,
    max_examples=36,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
@given(
    offset_minutes=st.integers(min_value=-840, max_value=840),
    day=st.integers(min_value=1, max_value=28),
)
def test_wave149b_property_client_timestamps_fail_closed(offset_minutes: int, day: int):
    """Past aware timestamps are valid; far-future/overflowing ones never are."""
    tz = timezone(timedelta(minutes=offset_minutes))
    past = datetime(2024, 1, day, 12, 0, tzinfo=tz)
    far_future = datetime(9999, 1, min(day, 28), 12, 0, tzinfo=tz)

    heartbeat = HeartbeatRequest.model_validate({
        "agents": [],
        "seats": [],
        "since_revocation_ts": past.isoformat(),
    })
    assert heartbeat.since_revocation_ts is not None

    event = SafeActivityEventIn.model_validate({
        "id": str(uuid.uuid4()),
        "room_id": str(uuid.uuid4()),
        "actor_kind": "human",
        "actor_id": "actor",
        "kind": "message_sent",
        "created_at": past.isoformat(),
    })
    assert event.created_at is not None

    checkpoint = SignedCheckpointIn.model_validate({
        "version": 1,
        "room_id": str(uuid.uuid4()),
        "stream_id": "stream",
        "head_seq": 1,
        "head_hash": "a" * 64,
        "entry_count": 1,
        "created_at": past.isoformat(),
        "signer": "0x" + "a" * 40,
        "signature": "0x" + "1" * 130,
    })
    assert checkpoint.created_at

    for payload in (far_future.isoformat(), "9999-12-31T23:00:00-23:00"):
        with pytest.raises(ValidationError):
            HeartbeatRequest.model_validate({
                "agents": [],
                "seats": [],
                "since_revocation_ts": payload,
            })
        with pytest.raises(ValidationError):
            SafeActivityEventIn.model_validate({
                "id": str(uuid.uuid4()),
                "room_id": str(uuid.uuid4()),
                "actor_kind": "human",
                "actor_id": "actor",
                "kind": "message_sent",
                "created_at": payload,
            })
        with pytest.raises(ValidationError):
            SignedCheckpointIn.model_validate({
                "version": 1,
                "room_id": str(uuid.uuid4()),
                "stream_id": "stream",
                "head_seq": 1,
                "head_hash": "a" * 64,
                "entry_count": 1,
                "created_at": payload,
                "signer": "0x" + "a" * 40,
                "signature": "0x" + "1" * 130,
            })

    for cursor_ts in ("9999-12-31T23:00:00-23:00", "0001-01-01T00:30:00+01:00"):
        cursor = _encode_cursor([cursor_ts, str(uuid.uuid4())])
        with pytest.raises(HTTPException) as error:
            room_page_after(cursor)
        assert error.value.status_code == 422


@hypothesis_settings(
    derandomize=True,
    database=None,
    deadline=None,
    max_examples=48,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
@given(raw=st.text(min_size=1, max_size=70))
def test_wave149b_property_heartbeat_identifiers_are_canonical(raw: str):
    seat_valid = SEAT_ID_RE.fullmatch(raw) is not None
    key_valid = HEARTBEAT_AGENT_KEY_RE.fullmatch(raw) is not None and len(raw) <= 45
    room_valid = ROOM_ID_RE.fullmatch(raw) is not None

    def validate_all(value: str) -> None:
        HeartbeatRequest.model_validate({
            "agents": [{"key": value, "kind": "codex"}],
            "seats": [{"seat_id": value, "status": "running"}],
            "settings_version": {value: 1},
        })

    if seat_valid and key_valid and room_valid:
        validate_all(raw)
    else:
        with pytest.raises(ValidationError):
            validate_all(raw)


@hypothesis_settings(
    derandomize=True,
    database=None,
    deadline=None,
    max_examples=24,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
@given(
    seat_id=st.sampled_from(["seat-a", "seat-1", str(uuid.UUID(int=149))]),
    agent_key=st.sampled_from(["codex", "claude-code", f"manual:{uuid.UUID(int=149)}"]),
)
def test_wave149b_property_heartbeat_rejects_duplicate_entries(seat_id: str, agent_key: str):
    valid = HeartbeatRequest.model_validate({
        "agents": [{"key": agent_key, "kind": "codex"}],
        "seats": [{"seat_id": seat_id, "status": "running"}],
    })
    assert len(valid.seats) == 1
    with pytest.raises(ValidationError):
        HeartbeatRequest.model_validate({
            "agents": [
                {"key": agent_key, "kind": "codex"},
                {"key": agent_key, "kind": "codex"},
            ],
            "seats": [{"seat_id": seat_id, "status": "running"}],
        })
    with pytest.raises(ValidationError):
        HeartbeatRequest.model_validate({
            "agents": [{"key": agent_key, "kind": "codex"}],
            "seats": [
                {"seat_id": seat_id, "status": "running"},
                {"seat_id": seat_id, "status": "stopped"},
            ],
        })


@hypothesis_settings(
    derandomize=True,
    database=None,
    deadline=None,
    max_examples=48,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
@given(raw=st.text(min_size=1, max_size=130))
def test_wave149b_property_invite_nonce_identifiers_are_canonical(raw: str):
    valid = NONCE_TOKEN_RE.fullmatch(raw) is not None
    address = "0x" + "a" * 40
    signature = "0x" + "1" * 130
    if valid:
        NonceRequest(action="invite-redeem", resource=raw, address=address)
        RedeemInviteRequest(nonce=raw, signature=signature, xmtp_address=address)
    else:
        with pytest.raises(ValidationError):
            NonceRequest(action="invite-redeem", resource=raw, address=address)
        with pytest.raises(ValidationError):
            RedeemInviteRequest(nonce=raw, signature=signature, xmtp_address=address)


@hypothesis_settings(
    derandomize=True,
    database=None,
    deadline=None,
    max_examples=48,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
@given(raw=st.text(min_size=1, max_size=140))
def test_wave149b_property_xmtp_group_ids_are_protocol_tokens(raw: str):
    valid = XMTP_GROUP_ID_RE.fullmatch(raw) is not None
    if valid:
        assert XmtpBindingRequest(xmtp_group_id=raw).xmtp_group_id == raw
    else:
        with pytest.raises(ValidationError):
            XmtpBindingRequest(xmtp_group_id=raw)


@hypothesis_settings(
    derandomize=True,
    database=None,
    deadline=None,
    max_examples=48,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
@given(raw=st.text(max_size=64))
def test_wave149b_property_deny_reasons_use_visible_text_contract(raw: str):
    parsed = DenyRedemptionRequest(reason=raw)
    assert parsed.reason == normalize_visible_name(raw)


@hypothesis_settings(
    derandomize=True,
    database=None,
    deadline=None,
    max_examples=32,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
@given(
    key_body=st.from_regex(r"[a-z0-9][a-z0-9-]{0,8}", fullmatch=True),
    hex40=st.text(alphabet="0123456789abcdef", min_size=40, max_size=40),
    suffix=st.sampled_from(["", "\n"]),
)
def test_wave149b_property_helper_regex_tokens_reject_trailing_newline(key_body: str, hex40: str, suffix: str):
    key = key_body + suffix
    address = "0x" + hex40 + suffix
    if suffix:
        with pytest.raises(ValidationError):
            HeartbeatAgent.model_validate({"key": key, "kind": "codex"})
        with pytest.raises(ValidationError):
            JoinTicketRequest.model_validate({
                "room_id": str(uuid.UUID(int=149)),
                "agent_key": key,
                "owner_xmtp_address": "0x" + hex40,
            })
        with pytest.raises(ValidationError):
            JoinTicketRequest.model_validate({
                "room_id": str(uuid.UUID(int=149)),
                "agent_key": key_body,
                "owner_xmtp_address": address,
            })
    else:
        assert HeartbeatAgent.model_validate({"key": key, "kind": "codex"}).key == key
        assert JoinTicketRequest.model_validate({
            "room_id": str(uuid.UUID(int=149)),
            "agent_key": key,
            "owner_xmtp_address": address,
        }).owner_xmtp_address == address


@hypothesis_settings(
    derandomize=True,
    database=None,
    deadline=None,
    max_examples=32,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
@given(
    hex64=st.text(alphabet="0123456789abcdef", min_size=64, max_size=64),
    suffix=st.sampled_from(["", "\n"]),
)
def test_wave149b_property_checkpoint_hash_rejects_trailing_newline(hex64: str, suffix: str):
    payload = {
        "version": 1,
        "room_id": str(uuid.UUID(int=149)),
        "stream_id": "ledger-main",
        "head_seq": 1,
        "head_hash": hex64 + suffix,
        "entry_count": 1,
        "created_at": "2026-01-01T00:00:00Z",
        "signer": "0x" + "1" * 40,
        "signature": "0x" + "ab" * 65,
    }
    if suffix:
        with pytest.raises(ValidationError):
            SignedCheckpointIn.model_validate(payload)
    else:
        assert SignedCheckpointIn.model_validate(payload).head_hash == hex64


# ── real PostgreSQL/Redis API regressions ───────────────────────────────


@pytest.mark.asyncio
async def test_wave149b_join_ticket_trailing_newline_identifiers_fail_closed(client, db, paired_helper):
    owner, room, paired = paired_helper
    valid_address = "0x" + "c" * 40
    valid = await client.post(
        f"{BASE}/{paired['helper_id']}/join-tickets",
        headers=_headers(owner),
        json={"room_id": room.id, "agent_key": "codex", "owner_xmtp_address": valid_address},
    )
    assert valid.status_code == 201, valid.text

    malformed_payloads = [
        {"room_id": room.id, "agent_key": "codex\n", "owner_xmtp_address": valid_address},
        {"room_id": room.id, "agent_key": "codex", "owner_xmtp_address": valid_address + "\n"},
    ]
    for payload in malformed_payloads:
        response = await client.post(
            f"{BASE}/{paired['helper_id']}/join-tickets",
            headers=_headers(owner),
            json=payload,
        )
        assert response.status_code == 422, response.text

    join_rows = (await db.execute(
        select(HelperCode).where(HelperCode.kind == "join")
    )).scalars().all()
    assert len(join_rows) == 1
    assert "\n" not in (join_rows[0].agent_key or "")
    assert "\n" not in (join_rows[0].owner_xmtp_address or "")


@pytest.mark.asyncio
async def test_wave149b_helper_heartbeat_rejects_malformed_wire_boundaries(client, paired_helper):
    _owner, _room, paired = paired_helper
    headers = _helper_headers(paired)

    valid = await client.post(f"{BASE}/me/heartbeat", headers=headers, json={"agents": [], "seats": []})
    assert valid.status_code == 200, valid.text

    malformed_payloads = [
        {"agents": [], "seats": [], "since_revocation_ts": "9999-12-31T23:00:00-23:00"},
        {"agents": [], "seats": [], "since_revocation_ts": "9999-01-01T00:00:00Z"},
        {"agents": [], "seats": [{"seat_id": "seat\ncontrol", "status": "running"}]},
        {
            "agents": [],
            "seats": [
                {"seat_id": "seat-a", "status": "running"},
                {"seat_id": "seat-a", "status": "stopped"},
            ],
        },
        {"agents": [{"key": "codex\ncontrol", "kind": "codex"}], "seats": []},
        {"agents": [], "seats": [], "settings_version": {"room\ncontrol": 1}},
    ]
    for payload in malformed_payloads:
        response = await client.post(f"{BASE}/me/heartbeat", headers=headers, json=payload)
        assert response.status_code == 422, response.text
        assert paired["helper_token"] not in response.text


@hypothesis_settings(
    derandomize=True,
    database=None,
    deadline=None,
    max_examples=36,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
@given(
    bad_value=st.one_of(
        st.booleans(),
        st.integers(min_value=-8, max_value=8).map(float),
        st.integers(min_value=-8, max_value=8).map(str),
    )
)
def test_wave149b_property_wire_integer_fields_are_strict(bad_value):
    """Coerced values are not integers on trust-boundary wire fields."""
    activity = _activity_event(str(uuid.uuid4()), "actor", created_at="2026-01-01T00:00:00Z")
    activity["stream_seq"] = bad_value
    with pytest.raises(ValidationError):
        SafeActivityEventIn.model_validate(activity)

    checkpoint = {
        "version": 1,
        "room_id": str(uuid.uuid4()),
        "stream_id": "stream",
        "head_seq": bad_value,
        "head_hash": "a" * 64,
        "entry_count": 1,
        "created_at": "2026-01-01T00:00:00Z",
        "signer": "0x" + "a" * 40,
        "signature": "0x" + "1" * 130,
    }
    with pytest.raises(ValidationError):
        SignedCheckpointIn.model_validate(checkpoint)
    checkpoint["head_seq"] = 1
    checkpoint["entry_count"] = bad_value
    with pytest.raises(ValidationError):
        SignedCheckpointIn.model_validate(checkpoint)

    with pytest.raises(ValidationError):
        CreateInviteRequest.model_validate({"expires_hours": bad_value})
    with pytest.raises(ValidationError):
        CreateInviteRequest.model_validate({"max_uses": bad_value})
    with pytest.raises(ValidationError):
        ShareLinkRequest.model_validate({"expires_hours": bad_value})
    with pytest.raises(ValidationError):
        RevocationConfirmRequest.model_validate({"confirmed_absent": True, "generation": bad_value})
    with pytest.raises(ValidationError):
        HeartbeatRequest.model_validate({"agents": [], "seats": [], "settings_version": {"room-1": bad_value}})
    with pytest.raises(ValidationError):
        CreateFromTemplateRequest.model_validate({"template_key": "blank", "name": "room", "default_max_rounds": bad_value})

    assert type(SafeActivityEventIn.model_validate({**activity, "stream_seq": 1}).stream_seq) is int
    checkpoint["entry_count"] = 1
    assert type(SignedCheckpointIn.model_validate(checkpoint).head_seq) is int
    assert type(CreateInviteRequest.model_validate({"expires_hours": 1}).expires_hours) is int
    assert type(ShareLinkRequest.model_validate({"expires_hours": 1}).expires_hours) is int
    assert type(RevocationConfirmRequest.model_validate({"confirmed_absent": True, "generation": 1}).generation) is int
    heartbeat = HeartbeatRequest.model_validate({"agents": [], "seats": [], "settings_version": {"room-1": 1}})
    assert type(heartbeat.settings_version["room-1"]) is int
    template = CreateFromTemplateRequest.model_validate({"template_key": "blank", "name": "room", "default_max_rounds": 1})
    assert type(template.default_max_rounds) is int


@pytest.mark.asyncio
async def test_wave149b_numeric_json_fields_fail_closed_before_database_writes(client, db, paired_helper):
    owner, room, paired = paired_helper
    helper_headers = _helper_headers(paired)
    wallet = new_wallet()
    await _make_seat(client, paired, room.id, wallet)

    for payload in (
        {"expires_hours": True},
        {"max_uses": 1.0},
    ):
        response = await client.post(
            f"{ROOMS}/{room.id}/invites", headers=_headers(owner), json=payload
        )
        assert response.status_code == 422, response.text

    response = await client.post(
        f"{ROOMS}/{room.id}/share", headers=_headers(owner), json={"expires_hours": 1.0}
    )
    assert response.status_code == 422, response.text

    response = await client.post(
        f"{ROOMS}/{room.id}/revocations/{uuid.uuid4()}/confirm",
        headers=_headers(owner),
        json={"confirmed_absent": True, "generation": True},
    )
    assert response.status_code == 422, response.text

    response = await client.post(
        f"{BASE}/me/heartbeat",
        headers=helper_headers,
        json={"agents": [], "seats": [], "settings_version": {room.id: 1.0}},
    )
    assert response.status_code == 422, response.text

    for bad_number in (True, 1.0):
        event = _activity_event(room.id, owner.id, created_at="2026-01-01T00:00:00Z")
        event["stream_seq"] = bad_number
        response = await client.post(
            f"{BASE}/me/activity", headers=helper_headers, json={"events": [event]}
        )
        assert response.status_code == 422, response.text

        checkpoint = sign_checkpoint(
            wallet,
            room_id=room.id,
            stream_id=f"wave149-numeric-{type(bad_number).__name__}",
            head_seq=bad_number,
            head_hash="cc" * 32,
            created_at="2026-01-01T00:00:00Z",
        )
        response = await client.post(
            f"{BASE}/me/activity/checkpoints", headers=helper_headers, json={"checkpoints": [checkpoint]}
        )
        assert response.status_code == 422, response.text

    assert (await db.scalar(select(func.count()).select_from(RoomInvite))) == 0
    assert (await db.scalar(select(func.count()).select_from(ActivityEvent))) == 0
    assert (await db.scalar(select(func.count()).select_from(ActivityCheckpoint))) == 0


@pytest.mark.asyncio
async def test_wave149b_activity_and_checkpoint_timestamps_fail_closed(client, db, paired_helper):
    owner, room, paired = paired_helper
    headers = _helper_headers(paired)
    wallet = new_wallet()
    await _make_seat(client, paired, room.id, wallet)

    valid_event = _activity_event(room.id, owner.id, created_at="2026-01-01T00:00:00Z")
    accepted = await client.post(
        f"{BASE}/me/activity", headers=headers, json={"events": [valid_event]}
    )
    assert accepted.status_code == 200, accepted.text

    for created_at in ("9999-12-31T23:00:00-23:00", "9999-01-01T00:00:00Z"):
        bad_event = _activity_event(room.id, owner.id, created_at=created_at)
        response = await client.post(
            f"{BASE}/me/activity", headers=headers, json={"events": [bad_event]}
        )
        assert response.status_code == 422, response.text
    assert (await db.scalar(select(func.count()).select_from(ActivityEvent))) == 1

    valid_checkpoint = sign_checkpoint(
        wallet,
        room_id=room.id,
        stream_id="wave149-valid",
        head_seq=1,
        head_hash="aa" * 32,
        created_at="2026-01-01T00:00:00Z",
    )
    accepted_checkpoint = await client.post(
        f"{BASE}/me/activity/checkpoints", headers=headers, json={"checkpoints": [valid_checkpoint]}
    )
    assert accepted_checkpoint.status_code == 200, accepted_checkpoint.text

    for index, created_at in enumerate(("9999-12-31T23:00:00-23:00", "9999-01-01T00:00:00Z")):
        bad_checkpoint = sign_checkpoint(
            wallet,
            room_id=room.id,
            stream_id=f"wave149-bad-{index}",
            head_seq=1,
            head_hash="bb" * 32,
            created_at=created_at,
        )
        response = await client.post(
            f"{BASE}/me/activity/checkpoints", headers=headers, json={"checkpoints": [bad_checkpoint]}
        )
        assert response.status_code == 422, response.text

    newline_hash_checkpoint = sign_checkpoint(
        wallet,
        room_id=room.id,
        stream_id="wave149-newline-hash",
        head_seq=1,
        head_hash="ab" * 32 + "\n",
        created_at="2026-01-01T00:00:00Z",
    )
    response = await client.post(
        f"{BASE}/me/activity/checkpoints", headers=headers, json={"checkpoints": [newline_hash_checkpoint]}
    )
    assert response.status_code == 422, response.text
    assert (await db.scalar(select(func.count()).select_from(ActivityCheckpoint))) == 1


@pytest.mark.asyncio
async def test_wave149b_invite_nonce_rejects_noncanonical_resource_without_rows(client, db):
    address = "0x" + "a" * 40
    for resource in ("invite\ncontrol", "invite\u200bcontrol", "invite control"):
        response = await client.post(
            f"{INVITES}/nonce",
            json={"action": "invite-redeem", "resource": resource, "address": address},
        )
        assert response.status_code == 422, response.text
        assert resource not in response.text
    assert (await db.scalar(select(func.count()).select_from(XmtpAuthNonce))) == 0

    signature = "0x" + "1" * 130
    with capture_sql() as records:
        proof_response = await client.post(
            f"{INVITES}/invite-token/redeem",
            json={
                "nonce": "nonce\ncontrol",
                "signature": signature,
                "xmtp_address": address,
            },
        )
    assert proof_response.status_code == 422, proof_response.text
    nonce_selects = [
        statement
        for statement, _parameters in records
        if statement.lstrip().upper().startswith("SELECT") and "xmtp_auth_nonces" in statement.lower()
    ]
    assert nonce_selects == []


@pytest.mark.asyncio
async def test_wave149b_room_and_home_cursors_reject_overflowing_timestamps(client, db):
    owner, _room = await _seed_room(db, "cursor")
    cursor = _encode_cursor(["9999-12-31T23:00:00-23:00", str(uuid.uuid4())])
    for path in ("/api/v1/rooms", "/api/v1/home-summary"):
        response = await client.get(path, headers=_headers(owner), params={"cursor": cursor})
        assert response.status_code == 422, response.text


@pytest.mark.asyncio
async def test_wave149b_xmtp_group_binding_rejects_noncanonical_identifier(client, db):
    owner, room = await _seed_room(db, "binding")
    response = await client.post(
        f"{ROOMS}/{room.id}/xmtp-binding",
        headers=_headers(owner),
        json={"xmtp_group_id": "group\ncontrol"},
    )
    assert response.status_code == 422, response.text
    await db.refresh(room)
    assert room.xmtp_group_id is None

    valid = await client.post(
        f"{ROOMS}/{room.id}/xmtp-binding",
        headers=_headers(owner),
        json={"xmtp_group_id": "xmtp-group-01"},
    )
    assert valid.status_code == 200, valid.text
    await db.refresh(room)
    assert room.xmtp_group_id == "xmtp-group-01"


@pytest.mark.asyncio
async def test_wave149b_deny_reason_is_normalized_before_audit_storage(client, db):
    owner, room, _invite, redemptions, _applicants = await _seed_redemption_queue(db, "deny", count=1)
    redemption = redemptions[0]
    response = await client.post(
        f"{ROOMS}/{room.id}/redemptions/{redemption.id}/deny",
        headers=_headers(owner),
        json={"reason": "spam\n\u200breason  "},
    )
    assert response.status_code == 200, response.text
    await db.refresh(redemption)
    assert redemption.deny_reason == "spam reason"


# ── SQL slimming ratchets ───────────────────────────────────────────────


@pytest.mark.asyncio
async def test_wave149b_helper_heartbeat_uses_one_lifecycle_seat_query(client, db, paired_helper):
    _owner, room, paired = paired_helper
    manual_key = f"manual:{uuid.uuid4()}"
    seats = [
        await _make_seat(client, paired, room.id, new_wallet()),
        await _make_seat(client, paired, room.id, new_wallet(), agent_key=manual_key, kind="cloud-agent"),
        await _make_seat(client, paired, room.id, new_wallet(), agent_key="claude-code", kind="claude-code"),
    ]
    now = datetime.now(timezone.utc)
    rows = (await db.execute(select(AgentSeat).where(AgentSeat.helper_id == paired["helper_id"]))).scalars().all()
    assert len(rows) == 3
    rows[0].paused_at = now
    rows[1].removed_at = now
    await db.commit()

    since = (now - timedelta(minutes=5)).isoformat()
    with capture_sql() as records:
        response = await client.post(
            f"{BASE}/me/heartbeat",
            headers=_helper_headers(paired),
            json={
                "agents": [],
                "seats": [{"seat_id": seat["seat_id"], "status": "running"} for seat in seats],
                "since_revocation_ts": since,
            },
        )
    assert response.status_code == 200, response.text
    seat_selects = [
        statement
        for statement, _parameters in records
        if statement.lstrip().upper().startswith("SELECT") and "agent_seats" in statement.lower()
    ]
    assert len(seat_selects) == 1
    assert rows[0].id in response.json()["seats_to_pause"]
    assert rows[1].id in response.json()["seats_to_stop"]


def _flatten_parameters(parameters: object) -> list[object]:
    if isinstance(parameters, dict):
        return list(parameters.values())
    if isinstance(parameters, (list, tuple)):
        flattened: list[object] = []
        for item in parameters:
            if isinstance(item, (list, tuple, dict)):
                flattened.extend(_flatten_parameters(item))
            else:
                flattened.append(item)
        return flattened
    return [parameters]


@pytest.mark.asyncio
async def test_wave149b_redemption_list_has_no_per_row_user_lookup(client, db):
    owner, room, _invite, redemptions, applicants = await _seed_redemption_queue(db, "list", count=3)
    applicant_ids = {user.id for user in applicants}
    with capture_sql() as records:
        response = await client.get(f"{ROOMS}/{room.id}/redemptions", headers=_headers(owner))
    assert response.status_code == 200, response.text
    by_id = {item["id"]: item for item in response.json()["redemptions"]}
    assert set(by_id) == {row.id for row in redemptions}
    for applicant in applicants:
        row = next(item for item in by_id.values() if item["redeemer_user_id"] == applicant.id)
        assert row["redeemer_display_name"] == applicant.display_name
        assert row["redeemer_username"] == applicant.username

    per_row_user_lookups = []
    for statement, parameters in records:
        flattened = _flatten_parameters(parameters)
        if "users" in statement.lower() and any(user_id in flattened for user_id in applicant_ids):
            per_row_user_lookups.append(statement)
    assert per_row_user_lookups == []


@pytest.mark.asyncio
async def test_wave149b_checkpoint_preload_is_constant_sql_not_per_stream(client, db, paired_helper):
    _owner, room, paired = paired_helper
    wallet = new_wallet()
    await _make_seat(client, paired, room.id, wallet)
    now = datetime.now(timezone.utc)
    streams = [f"wave149-stream-{index}" for index in range(4)]
    for stream_index, stream_id in enumerate(streams):
        for sequence in range(1, 4):
            db.add(ActivityCheckpoint(
                id=str(uuid.uuid4()),
                room_id=room.id,
                stream_id=stream_id,
                signer_address=wallet.address.lower(),
                head_seq=sequence,
                head_hash=f"{stream_index}{sequence}" * 32,
                entry_count=sequence,
                signature="0x" + "1" * 130,
                reported_by=paired["helper_id"],
                checkpoint_at=now,
                created_at=now,
            ))
    await db.commit()

    checkpoints = [
        sign_checkpoint(
            wallet,
            room_id=room.id,
            stream_id=stream_id,
            head_seq=4,
            head_hash="ab" * 32,
            created_at="2026-01-01T00:00:00Z",
        )
        for stream_id in streams
    ]
    wire_checkpoints = [SignedCheckpointIn.model_validate(checkpoint) for checkpoint in checkpoints]
    preloaded = await _preload_checkpoint_states(db, wire_checkpoints)
    # Twelve historical rows exist, but only the current head per stream is
    # needed unless a batch item collides with an older sequence.
    assert sum(len(state["by_seq"]) for state in preloaded.values()) == len(streams)

    with capture_sql() as records:
        response = await client.post(
            f"{BASE}/me/activity/checkpoints",
            headers=_helper_headers(paired),
            json={"checkpoints": checkpoints},
        )
    assert response.status_code == 200, response.text
    assert response.json()["accepted"] == 4
    checkpoint_selects = [
        statement
        for statement, _parameters in records
        if statement.lstrip().upper().startswith("SELECT") and "activity_checkpoints" in statement.lower()
    ]
    assert len(checkpoint_selects) == 1


@pytest.mark.asyncio
async def test_wave149b_same_sequence_checkpoint_state_does_not_cross_streams(client, paired_helper):
    """A duplicate retry must dedupe against its own stream, not another stream."""
    _owner, room, paired = paired_helper
    wallet = new_wallet()
    await _make_seat(client, paired, room.id, wallet)
    first = sign_checkpoint(
        wallet,
        room_id=room.id,
        stream_id="wave149-cross-stream-a",
        head_seq=1,
        head_hash="aa" * 32,
        created_at="2026-01-01T00:00:00Z",
    )
    second = sign_checkpoint(
        wallet,
        room_id=room.id,
        stream_id="wave149-cross-stream-b",
        head_seq=1,
        head_hash="bb" * 32,
        created_at="2026-01-01T00:00:00Z",
    )

    response = await client.post(
        f"{BASE}/me/activity/checkpoints",
        headers=_helper_headers(paired),
        json={"checkpoints": [first, second, dict(second)]},
    )
    assert response.status_code == 200, response.text
    assert response.json()["accepted"] == 2
    assert response.json()["duplicates"] == 1
