import asyncio
import logging
import uuid
from types import SimpleNamespace
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import pytest
import app.auth.rate_limit as redis_mod
from app.models.room import Room
from app.remote_mcp.models import RemoteMcpToken
from app.remote_mcp.tokens import generate_token
from test_remote_mcp_tokens import auth_for, create_token, mcp_call, mcp_headers, seed_remote_fixture

pytestmark = pytest.mark.asyncio


async def test_missing_wrong_expired_revoked_and_wrong_room_tokens_fail(client, db):
    fixture = await seed_remote_fixture(db)
    url = f"/api/v1/mcp/{fixture.room.id}"
    body = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
    base_headers = {"Content-Type": "application/json", "Accept": "application/json"}

    missing = await client.post(url, headers=base_headers, json=body)
    assert missing.status_code == 401
    assert missing.headers["www-authenticate"] == 'Bearer realm="parlor", error="invalid_token"'

    malformed = await client.post(url, headers={**base_headers, "Authorization": "Bearer rmt_bad"}, json=body)
    assert malformed.status_code == 401
    unknown = await client.post(url, headers={**base_headers, "Authorization": f"Bearer {generate_token()}"}, json=body)
    assert unknown.status_code == 401

    expired_token = await create_token(client, fixture.users["owner"], fixture.room.id)
    row = await db.get(RemoteMcpToken, expired_token["id"])
    row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    await db.commit()
    expired = await mcp_call(client, fixture.room.id, expired_token["token"], "ping")
    assert expired.status_code == 401

    revoked_token = await create_token(client, fixture.users["owner"], fixture.room.id)
    revoked = await client.delete(f"/api/v1/remote-mcp/tokens/{revoked_token['id']}", headers=auth_for(fixture.users["owner"]))
    assert revoked.status_code == 200
    after_revoke = await mcp_call(client, fixture.room.id, revoked_token["token"], "ping")
    assert after_revoke.status_code == 401

    other_room = Room(id=str(uuid.uuid4()), name="other-room", transport="hub", created_by=fixture.users["owner"].id)
    db.add(other_room)
    await db.commit()
    valid_token = await create_token(client, fixture.users["owner"], fixture.room.id)
    wrong_room = await mcp_call(client, other_room.id, valid_token["token"], "ping")
    assert wrong_room.status_code == 403


async def test_concurrent_revoke_is_immediate_for_next_mcp_call(client, db):
    fixture = await seed_remote_fixture(db)
    token = await create_token(client, fixture.users["owner"], fixture.room.id)
    headers = auth_for(fixture.users["owner"])
    first, second = await asyncio.gather(
        client.delete(f"/api/v1/remote-mcp/tokens/{token['id']}", headers=headers),
        client.delete(f"/api/v1/remote-mcp/tokens/{token['id']}", headers=headers),
    )
    assert first.status_code == 200
    assert second.status_code == 200
    denied = await mcp_call(client, fixture.room.id, token["token"], "ping")
    assert denied.status_code == 401


async def test_redis_unavailable_fails_closed_in_production(client, db, monkeypatch):
    fixture = await seed_remote_fixture(db)
    token = await create_token(client, fixture.users["owner"], fixture.room.id)

    def prod_settings():
        return SimpleNamespace(environment="production", trusted_proxies=[], redis_url="redis://127.0.0.1:6379/0")

    monkeypatch.setattr(redis_mod, "get_settings", prod_settings)
    monkeypatch.setattr(redis_mod, "_get_redis_async", AsyncMock(return_value=None))
    response = await mcp_call(client, fixture.room.id, token["token"], "ping")
    assert response.status_code == 503


async def test_raw_token_never_appears_in_responses_logs_or_audit_fields(client, db, caplog):
    caplog.set_level(logging.WARNING)
    fixture = await seed_remote_fixture(db)
    token = await create_token(client, fixture.users["owner"], fixture.room.id, scopes=("read", "write"))
    secret = token["token"]
    params = {"protocolVersion": "2025-06-18", "clientInfo": {"name": secret}}
    initialize = await mcp_call(client, fixture.room.id, secret, "initialize", params)
    unknown = await mcp_call(client, fixture.room.id, secret, "tools/call", {"name": "not-real", "arguments": {}})
    listed = await client.get("/api/v1/remote-mcp/tokens", params={"room_id": fixture.room.id}, headers=auth_for(fixture.users["owner"]))
    assert initialize.status_code == 200
    assert unknown.status_code == 200
    assert listed.status_code == 200
    combined = initialize.text + unknown.text + listed.text + caplog.text
    assert secret not in combined
    row = await db.get(RemoteMcpToken, token["id"])
    assert row.token_hash != secret
    assert row.token_preview != secret
    assert row.last_client_name != secret


async def test_origin_validation_allows_nonbrowser_and_valid_browser_origin(client, db):
    fixture = await seed_remote_fixture(db)
    token = await create_token(client, fixture.users["owner"], fixture.room.id)
    headers = mcp_headers(token["token"])
    for origin in ("null", "javascript:alert(1)", "https://example.com/path", "not a url"):
        response = await client.post(
            f"/api/v1/mcp/{fixture.room.id}",
            headers={**headers, "Origin": origin},
            json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
        )
        assert response.status_code == 403, origin
    valid = await client.post(
        f"/api/v1/mcp/{fixture.room.id}",
        headers={**headers, "Origin": "https://hub.example.com"},
        json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
    )
    assert valid.status_code == 200
    assert valid.json()["result"] == {}
