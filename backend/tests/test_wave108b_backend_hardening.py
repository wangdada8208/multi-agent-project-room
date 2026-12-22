"""Wave 108B regression and property tests for rooms/messages/events boundaries."""

from __future__ import annotations

import asyncio
import json
import uuid

import pytest
from eth_account.messages import encode_defunct
from hypothesis import HealthCheck, given, settings as hypothesis_settings, strategies as st
from sqlalchemy import func, select

from _signing import new_wallet
from app.activity.models import ActivityCheckpoint
from app.chat.ws_handler import handle_chat
from app.core.security import create_access_token, hash_password
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User
from test_ws_authz_linux import FakeWebSocket


def _headers(user: User) -> dict[str, str]:
    return {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}


async def _user(db, prefix: str, *, user_type: str = "human") -> User:
    user = User(
        id=str(uuid.uuid4()),
        username=f"{prefix}-{uuid.uuid4().hex[:10]}",
        display_name=f"{prefix} user",
        password_hash=hash_password("Pass123!"),
        user_type=user_type,
    )
    db.add(user)
    await db.flush()
    return user


async def _room(db, owner: User, *, transport: str = "hub") -> Room:
    room = Room(
        id=str(uuid.uuid4()),
        name=f"wave108b {uuid.uuid4().hex[:10]}",
        transport=transport,
        created_by=owner.id,
        is_active=True,
    )
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id))
    await db.flush()
    return room


@pytest.mark.asyncio
@given(existing_first=st.booleans())
@hypothesis_settings(max_examples=4, deadline=None, derandomize=True, database=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
async def test_room_detail_missing_and_foreign_share_one_no_access_response(client, db, existing_first):
    owner = await _user(db, "w108-room-owner")
    outsider = await _user(db, "w108-room-outsider")
    room = await _room(db, owner)
    await db.commit()

    cases = [room.id, str(uuid.uuid4())]
    if not existing_first:
        cases.reverse()
    responses = [
        await client.get(f"/api/v1/rooms/{target}", headers=_headers(outsider))
        for target in cases
    ]

    assert [response.status_code for response in responses] == [403, 403]
    assert responses[0].json() == responses[1].json()


@pytest.mark.asyncio
@given(existing_first=st.booleans())
@hypothesis_settings(max_examples=4, deadline=None, derandomize=True, database=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
async def test_message_list_missing_and_foreign_share_one_no_access_response(client, db, existing_first):
    owner = await _user(db, "w108-msg-owner")
    outsider = await _user(db, "w108-msg-outsider")
    room = await _room(db, owner)
    await db.commit()

    cases = [room.id, str(uuid.uuid4())]
    if not existing_first:
        cases.reverse()
    responses = [
        await client.get(f"/api/v1/rooms/{target}/messages", headers=_headers(outsider))
        for target in cases
    ]

    assert [response.status_code for response in responses] == [403, 403]
    assert responses[0].json() == responses[1].json()


@pytest.mark.asyncio
@given(value=st.one_of(st.none(), st.integers(), st.lists(st.text(max_size=4), max_size=3), st.dictionaries(st.text(max_size=3), st.text(max_size=3), max_size=2)))
@hypothesis_settings(max_examples=8, deadline=None, derandomize=True, database=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
async def test_websocket_message_content_must_be_a_string_before_persistence(client, db, value):
    owner = await _user(db, "w108-ws-type-owner")
    room = await _room(db, owner)
    await db.commit()

    ws = FakeWebSocket([{"type": "message", "content": value}])
    await handle_chat(ws, room.id, token=create_access_token(owner.id, "human"))

    errors = [frame for frame in ws.sent_messages if frame.get("type") == "error"]
    assert errors and errors[-1]["code"] == "invalid_content"
    count = await db.scalar(select(func.count()).select_from(Room).where(Room.id == room.id))
    assert count == 1
    from app.chat.models import Message
    assert await db.scalar(select(func.count()).select_from(Message).where(Message.room_id == room.id)) == 0


@pytest.mark.asyncio
async def test_websocket_message_content_rejects_nul_before_postgresql(client, db):
    owner = await _user(db, "w108-ws-nul-owner")
    room = await _room(db, owner)
    await db.commit()

    ws = FakeWebSocket([{"type": "message", "content": "before\x00after"}])
    await handle_chat(ws, room.id, token=create_access_token(owner.id, "human"))

    errors = [frame for frame in ws.sent_messages if frame.get("type") == "error"]
    assert errors and errors[-1]["code"] == "invalid_content"
    from app.chat.models import Message
    assert await db.scalar(select(func.count()).select_from(Message).where(Message.room_id == room.id)) == 0


def _signed_checkpoint(account, *, room_id: str, stream_id: str, head_seq: int, head_hash: str) -> dict:
    payload = {
        "version": 1,
        "room_id": room_id,
        "stream_id": stream_id,
        "head_seq": head_seq,
        "head_hash": head_hash,
        "entry_count": head_seq + 1,
        "created_at": "2026-11-20T00:00:00.000Z",
    }
    message = "MAPR1-LEDGER-CHECKPOINT " + json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    signature = account.sign_message(encode_defunct(text=message)).signature.hex()
    return {**payload, "signer": account.address, "signature": "0x" + signature.removeprefix("0x")}


@pytest.mark.asyncio
@given(first_high_seq=st.booleans())
@hypothesis_settings(max_examples=4, deadline=None, derandomize=True, database=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
async def test_concurrent_checkpoint_claims_cannot_split_stream_ownership(client, db, first_high_seq):
    owner = await _user(db, "w108-cp-owner")
    room = await _room(db, owner)
    owner_wallet = new_wallet()
    seat_wallet = new_wallet()
    owner_permission = await db.scalar(select(RoomPermission).where(
        RoomPermission.room_id == room.id,
        RoomPermission.user_id == owner.id,
    ))
    owner_permission.xmtp_address = owner_wallet.address.lower()
    await db.commit()

    code_response = await client.post("/api/v1/helpers/pairing-codes", headers=_headers(owner))
    assert code_response.status_code == 201, code_response.text
    pair_response = await client.post(
        "/api/v1/helpers/pair",
        json={"code": code_response.json()["code"], "device_name": "wave108b", "platform": "linux"},
    )
    assert pair_response.status_code == 200, pair_response.text
    helper_headers = {"Authorization": "Bearer " + pair_response.json()["helper_token"]}
    seat_response = await client.post(
        "/api/v1/helpers/me/seats",
        headers=helper_headers,
        json={
            "via": "local",
            "room_id": room.id,
            "agent_key": "wave108b-seat",
            "kind": "codex",
            "display_name": "Wave108B Seat",
            "xmtp_address": seat_wallet.address,
        },
    )
    assert seat_response.status_code == 201, seat_response.text

    stream_id = "wave108b-shared-stream"
    seqs = [1, 0] if first_high_seq else [0, 1]
    checkpoints = [
        _signed_checkpoint(owner_wallet, room_id=room.id, stream_id=stream_id, head_seq=seqs[0], head_hash="a" * 64),
        _signed_checkpoint(seat_wallet, room_id=room.id, stream_id=stream_id, head_seq=seqs[1], head_hash="b" * 64),
    ]
    responses = await asyncio.gather(*[
        client.post("/api/v1/helpers/me/activity/checkpoints", headers=helper_headers, json={"checkpoints": [checkpoint]})
        for checkpoint in checkpoints
    ])

    rows = (await db.execute(select(ActivityCheckpoint).where(
        ActivityCheckpoint.room_id == room.id,
        ActivityCheckpoint.stream_id == stream_id,
    ))).scalars().all()
    assert len(rows) == 1
    assert sorted(response.status_code for response in responses) == [200, 403]
    assert {row.signer_address.lower() for row in rows} in ({owner_wallet.address.lower()}, {seat_wallet.address.lower()})
