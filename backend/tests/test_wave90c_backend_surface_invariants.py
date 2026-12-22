"""Wave 90C adversarial invariants for remaining backend business surfaces."""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select, text

from _signing import agent_register_signed, new_wallet, redeem_signed, signed_proof
from conftest import engine as test_engine, test_session

from app.core.security import create_access_token
from app.files.models import RoomFile
from app.knowledge.models import KnowledgeDoc
from app.models.room import Room
from app.models.room_invite import RoomInvite
from app.models.room_invite_redemption import RoomInviteRedemption
from app.models.user import User
from app.models.agent_card import AgentCardRecord
from app.models.room_permission import RoomPermission

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        test_engine.dialect.name != "postgresql",
        reason="Wave 90C gates require real PostgreSQL",
    ),
]


def _headers(user: User) -> dict[str, str]:
    return {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}


async def _register(client, label: str) -> dict[str, str]:
    response = await client.post(
        "/api/v1/auth/register",
        json={
            "username": f"w90c-{label}-{uuid.uuid4().hex[:8]}",
            "display_name": f"wave90c {label}",
            "password": "password123",
        },
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


async def _create_room(client, headers: dict[str, str], label: str = "room") -> str:
    response = await client.post(
        "/api/v1/rooms",
        headers=headers,
        json={"name": f"w90c {label} {uuid.uuid4().hex[:8]}", "description": ""},
    )
    assert response.status_code == 200, response.text
    return response.json()["room"]["id"]


async def _make_invite(
    client,
    headers: dict[str, str],
    room_id: str,
    *,
    requires_approval: bool = False,
) -> str:
    response = await client.post(
        f"/api/v1/rooms/{room_id}/invites",
        headers=headers,
        json={"requires_approval": requires_approval, "max_uses": 4},
    )
    assert response.status_code == 200, response.text
    return response.json()["invite"]["token"]


async def _flip_to_hub(db, room_id: str) -> None:
    room = await db.get(Room, room_id)
    room.transport = "hub"
    await db.commit()


@pytest.mark.asyncio
async def test_wave90c_infrastructure_is_real_postgresql_and_redis():
    assert test_engine.dialect.name == "postgresql"
    async with test_engine.connect() as conn:
        version = (await conn.exec_driver_sql("SHOW server_version_num")).scalar_one()
    assert int(version) >= 160000

    import redis

    client = redis.Redis.from_url(
        __import__("os").environ.get("MAPR_TEST_REDIS_URL", "redis://127.0.0.1:6379/15"),
        socket_timeout=1,
        socket_connect_timeout=1,
    )
    assert client.ping() is True
    client.close()


@pytest.mark.asyncio
async def test_closed_room_rejects_direct_agent_registration_without_writes(client, auth_headers, db):
    room_id = await _create_room(client, auth_headers, "closed-agent")
    token = await _make_invite(client, auth_headers, room_id)
    close = await client.delete(f"/api/v1/rooms/{room_id}", headers=auth_headers)
    assert close.status_code == 200, close.text

    response = await agent_register_signed(client, token, new_wallet())
    assert response.status_code == 404, response.text

    redemptions = (await db.execute(
        select(RoomInviteRedemption).where(RoomInviteRedemption.token == token)
    )).scalars().all()
    assert redemptions == []
    invite = await db.get(RoomInvite, token)
    assert invite.use_count == 0


@pytest.mark.asyncio
async def test_closed_room_rejects_pending_invite_writes_on_all_public_paths(client, auth_headers, db):
    room_id = await _create_room(client, auth_headers, "closed-pending")
    accept_token = await _make_invite(client, auth_headers, room_id, requires_approval=True)
    redeem_token = await _make_invite(client, auth_headers, room_id, requires_approval=True)
    agent_token = await _make_invite(client, auth_headers, room_id, requires_approval=True)
    close = await client.delete(f"/api/v1/rooms/{room_id}", headers=auth_headers)
    assert close.status_code == 200, close.text

    joiner = await _register(client, "pending-joiner")
    accept_response = await client.post(
        f"/api/v1/invites/{accept_token}/accept", headers=joiner
    )
    redeem_response = await redeem_signed(client, redeem_token, new_wallet())
    agent_response = await agent_register_signed(client, agent_token, new_wallet())

    assert accept_response.status_code == 404, accept_response.text
    assert redeem_response.status_code == 404, redeem_response.text
    assert agent_response.status_code == 404, agent_response.text
    rows = (await db.execute(
        select(RoomInviteRedemption).where(
            RoomInviteRedemption.token.in_([accept_token, redeem_token, agent_token])
        )
    )).scalars().all()
    assert rows == []


async def _assert_write_waits_for_lock(client, method: str, url: str, lock_statement, *, headers, json_body=None):
    lock_session = test_session()
    task = None
    try:
        await lock_session.begin()
        locked = await lock_session.execute(lock_statement)
        assert locked.first() is not None
        request = getattr(client, method)
        kwargs = {"headers": headers}
        if json_body is not None:
            kwargs["json"] = json_body
        task = asyncio.create_task(request(url, **kwargs))
        observed_lock_wait = False
        for _ in range(100):
            if task.done():
                response = task.result()
                raise AssertionError(
                    f"write completed while its serialization row was locked: HTTP {response.status_code} {response.text}"
                )
            waiting = await lock_session.scalar(
                text(
                    "SELECT count(*) FROM pg_locks "
                    "WHERE NOT granted"
                )
            )
            if waiting:
                observed_lock_wait = True
                break
            await asyncio.sleep(0.02)
        if not observed_lock_wait:
            raise AssertionError("write did not wait for its serialization row lock")
    finally:
        await lock_session.rollback()
        await lock_session.close()
    assert task is not None
    response = await asyncio.wait_for(task, 3)
    return response


async def _assert_write_waits_for_room_lock(client, method: str, url: str, *, headers, json_body=None):
    room_id = url.split("/api/v1/rooms/", 1)[1].split("/", 1)[0]
    return await _assert_write_waits_for_lock(
        client,
        method,
        url,
        select(Room.id).where(Room.id == room_id).with_for_update(),
        headers=headers,
        json_body=json_body,
    )


@pytest.mark.asyncio
async def test_invite_revocation_is_serialized_with_room_lifecycle_lock(client, auth_headers):
    room_id = await _create_room(client, auth_headers, "invite-lock")
    token = await _make_invite(client, auth_headers, room_id)
    response = await _assert_write_waits_for_room_lock(
        client,
        "delete",
        f"/api/v1/rooms/{room_id}/invites/{token}",
        headers=auth_headers,
    )
    assert response.status_code == 200, response.text


@pytest.mark.asyncio
async def test_redemption_denial_is_serialized_with_room_lifecycle_lock(client, auth_headers):
    room_id = await _create_room(client, auth_headers, "deny-lock")
    token = await _make_invite(client, auth_headers, room_id, requires_approval=True)
    joiner = await _register(client, "deny-joiner")
    pending = await client.post(f"/api/v1/invites/{token}/accept", headers=joiner)
    assert pending.status_code == 200, pending.text
    redemption_id = pending.json()["redemption_id"]

    response = await _assert_write_waits_for_room_lock(
        client,
        "post",
        f"/api/v1/rooms/{room_id}/redemptions/{redemption_id}/deny",
        headers=auth_headers,
        json_body={"reason": "wave90c"},
    )
    assert response.status_code == 200, response.text


@pytest.mark.asyncio
async def test_upload_filename_is_bounded_before_filesystem_or_db_write(client, auth_headers, db, tmp_path, monkeypatch):
    from app.files import routes as file_routes

    monkeypatch.setattr(file_routes, "UPLOAD_DIR", tmp_path)
    room_id = await _create_room(client, auth_headers, "long-name")
    await _flip_to_hub(db, room_id)
    filename = "a" * 300 + ".txt"

    response = await client.post(
        f"/api/v1/rooms/{room_id}/files/upload",
        headers=auth_headers,
        files={"file": (filename, b"small", "application/octet-stream")},
    )
    assert response.status_code == 400, response.text
    rows = (await db.execute(select(RoomFile).where(RoomFile.room_id == room_id))).scalars().all()
    assert rows == []
    assert list(tmp_path.rglob("*")) == []


@pytest.mark.asyncio
async def test_file_list_is_paginated_and_bounded(client, auth_headers, db):
    room_id = await _create_room(client, auth_headers, "file-page")
    await _flip_to_hub(db, room_id)
    now = datetime.now(timezone.utc)
    for index in range(105):
        db.add(RoomFile(
            room_id=room_id,
            filename=f"f-{index:03d}.txt",
            stored_name=f"stored-{index:03d}-{uuid.uuid4().hex}",
            size=1,
            uploaded_by="wave90c",
            uploaded_at=now + timedelta(seconds=index),
        ))
    await db.commit()

    first = await client.get(
        f"/api/v1/rooms/{room_id}/files", headers=auth_headers, params={"limit": 100}
    )
    assert first.status_code == 200, first.text
    first_body = first.json()
    assert len(first_body["files"]) == 100
    assert first_body["has_more"] is True
    second = await client.get(
        f"/api/v1/rooms/{room_id}/files",
        headers=auth_headers,
        params={"limit": 100, "offset": 100},
    )
    assert second.status_code == 200, second.text
    assert len(second.json()["files"]) == 5
    assert second.json()["has_more"] is False


@pytest.mark.asyncio
async def test_knowledge_document_inputs_and_lists_are_bounded(client, auth_headers, db):
    room_id = await _create_room(client, auth_headers, "docs")
    await _flip_to_hub(db, room_id)

    oversized = await client.post(
        f"/api/v1/rooms/{room_id}/docs",
        headers=auth_headers,
        json={"title": "oversized", "content": "x" * 65537},
    )
    assert oversized.status_code == 422, oversized.text

    long_query = await client.get(
        f"/api/v1/rooms/{room_id}/docs/search",
        headers=auth_headers,
        params={"q": "x" * 257},
    )
    assert long_query.status_code == 422, long_query.text

    now = datetime.now(timezone.utc)
    for index in range(105):
        db.add(KnowledgeDoc(
            room_id=room_id,
            title=f"doc {index:03d}",
            content=f"body {index}",
            created_at=now + timedelta(seconds=index),
            updated_at=now + timedelta(seconds=index),
        ))
    await db.commit()
    first = await client.get(
        f"/api/v1/rooms/{room_id}/docs", headers=auth_headers, params={"limit": 100}
    )
    assert first.status_code == 200, first.text
    assert len(first.json()["docs"]) == 100
    assert first.json()["has_more"] is True


@pytest.mark.asyncio
async def test_knowledge_search_treats_like_wildcards_as_literal_text(client, auth_headers, db):
    room_id = await _create_room(client, auth_headers, "docs-wildcard")
    await _flip_to_hub(db, room_id)
    for title, content in (
        ("literal percent", "the % sign is literal"),
        ("ordinary document", "no special marker here"),
    ):
        created = await client.post(
            f"/api/v1/rooms/{room_id}/docs",
            headers=auth_headers,
            json={"title": title, "content": content},
        )
        assert created.status_code == 200, created.text

    response = await client.get(
        f"/api/v1/rooms/{room_id}/docs/search",
        headers=auth_headers,
        params={"q": "%"},
    )
    assert response.status_code == 200, response.text
    assert [row["title"] for row in response.json()["results"]] == ["literal percent"]


@pytest.mark.asyncio
async def test_agent_card_metadata_is_schema_bounded(client, db):
    agent = User(
        id=str(uuid.uuid4()),
        username=f"w90c-agent-{uuid.uuid4().hex[:8]}",
        comparison_username="",
        display_name="wave90c agent",
        user_type="agent",
    )
    agent.comparison_username = agent.username
    db.add(agent)
    await db.commit()

    response = await client.post(
        "/api/v1/agents/register",
        headers=_headers(agent),
        json={
            "name": agent.username,
            "capabilities": ["x" * 200] * 40,
            "skills": [{"id": "skill", "description": "x" * 5000}],
        },
    )
    assert response.status_code == 422, response.text


@pytest.mark.asyncio
async def test_share_revocation_is_serialized_with_room_lifecycle_lock(client, auth_headers, db):
    room_id = await _create_room(client, auth_headers, "share-race")
    await _flip_to_hub(db, room_id)
    created = await client.post(
        f"/api/v1/rooms/{room_id}/share", headers=auth_headers, json={"expires_hours": 1}
    )
    assert created.status_code == 200, created.text
    token = created.json()["token"]
    response = await _assert_write_waits_for_room_lock(
        client,
        "delete",
        f"/api/v1/rooms/{room_id}/share/{token}",
        headers=auth_headers,
    )
    assert response.status_code == 200, response.text


@pytest.mark.asyncio
async def test_agent_directory_is_paginated_and_bounded(client, db):
    now = datetime.now(timezone.utc)
    for index in range(105):
        db.add(AgentCardRecord(
            agent_name=f"w90c-directory-{index:03d}",
            agent_card_url=f"local://w90c-directory-{index:03d}",
            capabilities=[],
            skills=[],
            is_active=True,
            last_seen_at=now + timedelta(seconds=index),
            created_at=now + timedelta(seconds=index),
        ))
    await db.commit()

    first = await client.get("/api/v1/agents", params={"limit": 100})
    assert first.status_code == 200, first.text
    first_body = first.json()
    assert len(first_body["agents"]) == 100
    assert first_body["has_more"] is True
    second = await client.get("/api/v1/agents", params={"limit": 100, "offset": 100})
    assert second.status_code == 200, second.text
    assert len(second.json()["agents"]) == 5
    assert second.json()["has_more"] is False


@pytest.mark.asyncio
async def test_pending_redemption_cap_holds_under_parallel_agent_registration(client, auth_headers):
    room_id = await _create_room(client, auth_headers, "pending-cap-race")
    token = await _make_invite(client, auth_headers, room_id, requires_approval=True)
    wallets = [new_wallet() for _ in range(72)]
    proofs = []
    for wallet in wallets:
        proofs.append(await signed_proof(client, "invite-agent-register", token, wallet))

    async def register(wallet, proof):
        return await client.post(
            f"/api/v1/invites/{token}/agent-register",
            json={"xmtp_address": wallet.address, **proof},
        )

    responses = await asyncio.gather(*[
        register(wallet, proof) for wallet, proof in zip(wallets, proofs)
    ])
    success = [response for response in responses if response.status_code == 200]
    rejected = [response for response in responses if response.status_code == 429]
    assert len(success) <= 64, [response.status_code for response in responses]
    assert len(success) + len(rejected) == len(responses), [
        (response.status_code, response.text) for response in responses
    ]
