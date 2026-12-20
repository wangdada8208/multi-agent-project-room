"""Wave 153B: chat/files/auth/API boundary hardening and SQL slimming.

Fixed-seed Hypothesis + real PostgreSQL/Redis regressions.  The regressions
in this file were first run against the pre-fix tree and failed there:

* WebSocket and A2A chat accepted ANSI/terminal and Unicode control characters
  in message bodies and committed them to PostgreSQL/broadcasts;
* WebSocket and raw HTTP/A2A JSON accepted NaN/Infinity/overflowing numbers and
  dispatched the input instead of rejecting malformed JSON at the boundary;
* Google credentials/subjects with leading/trailing whitespace were silently
  canonicalized instead of rejecting the inexact transport/machine identity;
* REST and probed agent-card skill metadata accepted non-finite JSON numbers,
  which PostgreSQL JSON then rejected during the INSERT;
* successful password login and agent registration each paid a redundant
  post-commit refresh SELECT even though every persisted attribute is already
  client-side known and sessions use expire_on_commit=False;
* file upload re-selected the room row for its transport gate and re-read the
  just-inserted file row, while agent registration repeated the same locked
  authorization probe inside one request.
"""

from __future__ import annotations

import json
import math
import time
import unicodedata
import uuid
from contextlib import contextmanager

import jwt as pyjwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from hypothesis import HealthCheck, given, settings as hyp_settings, strategies as st
from jwt.algorithms import RSAAlgorithm
from pydantic import ValidationError
from sqlalchemy import Engine, event, func, select

from app.a2a import discovery as discovery_module
from app.a2a.discovery import AgentDiscovery, _card_skills
from app.agent import service as agent_service
from app.agent.routes import RegisterAgentRequest
from app.auth import google_oauth as google_module
from app.auth.google_oauth import _claim_text_is_clean, _machine_claim_text_is_exact, _transport_text_is_exact
from app.chat.ws_handler import handle_chat
from app.chat.models import Message
from app.config import get_settings
from app.core.json_boundary import json_text_has_nonfinite_number, json_tree_has_nonfinite_number
from app.core.security import create_access_token, hash_password
from app.core.text import message_text_is_clean
from app.files import routes as files_routes
from app.files.models import RoomFile
from app.models.oauth_account import UserOAuthAccount
from app.models.room import Room
from app.models.agent_card import AgentCardRecord
from app.models.room_permission import RoomPermission
from test_a2a_protocol_v1_linux import actors
from app.models.user import User

HYP = dict(
    derandomize=True,
    database=None,
    deadline=None,
    max_examples=60,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)


@contextmanager
def _capture_sql():
    statements: list[str] = []

    def capture(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    event.listen(Engine, "before_cursor_execute", capture)
    try:
        yield statements
    finally:
        event.remove(Engine, "before_cursor_execute", capture)


def _headers(user) -> dict[str, str]:
    return {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}


async def _user(db, username: str, *, user_type: str = "human", password: str | None = None) -> User:
    user = User(
        id=str(uuid.uuid4()),
        username=username,
        display_name=username,
        user_type=user_type,
        password_hash=hash_password(password) if password else None,
        is_active=True,
    )
    db.add(user)
    await db.flush()
    return user


async def _seed_room(db, *, prefix="w153", role="owner", transport="hub"):
    suffix = uuid.uuid4().hex[:8]
    owner = await _user(db, f"{prefix}o-{suffix}")
    room = Room(
        id=str(uuid.uuid4()), name=f"{prefix} room", created_by=owner.id,
        transport=transport, is_active=True, settings_json={}, settings_version=0,
    )
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role=role, invited_by=owner.id))
    await db.commit()
    return owner, room


class _RawScriptedWebSocket:
    """Small raw-ASGI websocket double that exercises the real JSON parser."""

    def __init__(self, incoming: list[str]):
        self.incoming = list(incoming)
        self.sent: list[dict] = []
        self.closed_code = None
        self.accepted = False

    async def accept(self):
        self.accepted = True

    async def close(self, code=1000, reason=""):
        self.closed_code = code

    async def send_json(self, payload):
        self.sent.append(payload)

    async def receive(self):
        if not self.incoming:
            return {"type": "websocket.disconnect", "code": 1000}
        return {"type": "websocket.receive", "text": self.incoming.pop(0)}


# ---------------------------------------------------------------------------
# Fixed-seed properties for the boundary predicates and schemas
# ---------------------------------------------------------------------------

@hyp_settings(**HYP)
@given(value=st.one_of(st.text(max_size=80), st.integers(), st.none(), st.booleans()))
def test_message_text_is_clean_property(value):
    expected = isinstance(value, str) and all(
        ch in {"\u200c", "\u200d", "\t", "\n", "\r"}
        or unicodedata.category(ch) not in {"Cc", "Cf", "Cs", "Zl", "Zp"}
        for ch in value
    )
    assert message_text_is_clean(value) == expected


@hyp_settings(**HYP)
@given(value=st.text(max_size=60))
def test_google_machine_claim_exactness_property(value):
    exact_expected = bool(value) and value == value.strip()
    clean_expected = all(
        not ch.isspace() and unicodedata.category(ch) not in {"Cc", "Cf", "Cs", "Zl", "Zp"}
        for ch in value
    )
    exact = _machine_claim_text_is_exact(value)
    assert exact == exact_expected
    assert (exact and _claim_text_is_clean(value)) == (exact_expected and clean_expected)


@hyp_settings(**HYP)
@given(value=st.text(max_size=60))
def test_google_transport_text_exactness_property(value):
    expected = bool(value.strip()) and value == value.strip()
    assert _transport_text_is_exact(value, max_length=8192) == expected


@hyp_settings(**HYP)
@given(number=st.floats())
def test_json_tree_nonfinite_number_property(number):
    assert json_tree_has_nonfinite_number({"nested": [number]}) == (not math.isfinite(number))


@hyp_settings(**HYP)
@given(number=st.floats())
def test_json_text_nonfinite_number_property(number):
    encoded = json.dumps({"nested": [number]}, allow_nan=True)
    assert json_text_has_nonfinite_number(encoded) == (not math.isfinite(number))


@hyp_settings(**HYP)
@given(number=st.integers())
def test_json_text_integer_numbers_remain_finite_property(number):
    encoded = json.dumps({"nested": [number]})
    assert not json_text_has_nonfinite_number(encoded)


_json_scalars = st.one_of(
    st.none(), st.booleans(), st.integers(), st.floats(), st.text(max_size=24)
)
_json_values = st.recursive(
    _json_scalars,
    lambda children: st.one_of(
        st.lists(children, max_size=3),
        st.dictionaries(st.text(max_size=12), children, max_size=3),
    ),
    max_leaves=10,
)


@hyp_settings(**HYP)
@given(value=_json_values)
def test_json_text_scanner_matches_parsed_tree_property(value):
    encoded = json.dumps(value, allow_nan=True)
    parsed = json.loads(encoded)
    assert json_text_has_nonfinite_number(encoded) == json_tree_has_nonfinite_number(parsed)


@hyp_settings(**HYP)
@given(number=st.floats())
def test_agent_skill_schema_nonfinite_property(number):
    skill = {"name": "calc", "nested": {"score": number}}
    try:
        parsed = RegisterAgentRequest(name="agent", skills=[skill])
    except ValidationError:
        assert not math.isfinite(number)
    else:
        assert math.isfinite(number)
        assert parsed.skills == [skill]


@hyp_settings(**HYP)
@given(number=st.floats())
def test_discovery_card_skills_nonfinite_property(number):
    skills = [{"name": "calc", "nested": {"score": number}}]
    extracted = _card_skills({"skills": skills})
    if math.isfinite(number):
        assert extracted is skills
    else:
        assert extracted == []


# ---------------------------------------------------------------------------
# WebSocket chat input boundary (real PostgreSQL + Redis-backed sessions)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
@pytest.mark.parametrize(
    "poison",
    ["hello\x1b[31mworld", "bell\x07here", "erase\x7fhere", "bidi\u202ehere", "zero\u200bwidth"],
)
async def test_ws_message_control_characters_rejected_before_postgres(db, poison):
    owner, room = await _seed_room(db, prefix="w153ctl")
    socket = _RawScriptedWebSocket([
        json.dumps({"type": "message", "content": poison}, ensure_ascii=False),
        '{"type":"ping"}',
    ])
    await handle_chat(socket, room.id, token=create_access_token(owner.id, owner.user_type))

    errors = [frame for frame in socket.sent if frame.get("type") == "error"]
    assert any(frame.get("code") == "invalid_content" for frame in errors), socket.sent
    assert any(frame.get("type") == "pong" for frame in socket.sent), socket.sent
    count = await db.scalar(select(func.count()).select_from(Message).where(Message.room_id == room.id))
    assert count == 0


@pytest.mark.asyncio
async def test_ws_multiline_unicode_and_joiner_text_still_accepted(db):
    owner, room = await _seed_room(db, prefix="w153ok")
    content = "first line\nsecond\tcolumn family 👨\u200d👩\u200d👧"
    socket = _RawScriptedWebSocket([
        json.dumps({"type": "message", "content": content}, ensure_ascii=False),
    ])
    await handle_chat(socket, room.id, token=create_access_token(owner.id, owner.user_type))
    stored = (await db.execute(select(Message).where(Message.room_id == room.id))).scalars().one()
    assert stored.content == content
    assert not any(frame.get("code") == "invalid_content" for frame in socket.sent if frame.get("type") == "error")


@pytest.mark.asyncio
@pytest.mark.parametrize("number_text", ["NaN", "Infinity", "-Infinity", "1e999"])
async def test_ws_nonfinite_json_number_is_invalid_frame_not_dispatch(db, number_text):
    owner, room = await _seed_room(db, prefix="w153num")
    socket = _RawScriptedWebSocket([
        '{"type":"task_progress","percent":' + number_text + '}',
        '{"type":"ping"}',
    ])
    await handle_chat(socket, room.id, token=create_access_token(owner.id, owner.user_type))

    errors = [frame for frame in socket.sent if frame.get("type") == "error"]
    assert any(frame.get("code") == "invalid_frame" for frame in errors), socket.sent
    assert not any(frame.get("code") == "delivery_denied" for frame in errors), socket.sent
    assert any(frame.get("type") == "pong" for frame in socket.sent), socket.sent


@pytest.mark.asyncio
async def test_http_json_middleware_rejects_nonfinite_number(client):
    body = b'{"username":"nobody","password":NaN}'
    resp = await client.post(
        "/api/v1/auth/login",
        content=body,
        headers={"content-type": "application/json"},
    )
    assert resp.status_code == 422, resp.text
    assert resp.json()["detail"] == "JSON body contains a non-finite number"


@pytest.mark.asyncio
async def test_dialogue_rpc_rejects_nonfinite_number_even_without_json_content_type(client, actors):
    body = b'{"jsonrpc":"2.0","id":1,"method":"dialogues/status","params":{"dialogue_id":"x","extra":NaN}}'
    resp = await client.post(
        "/a2a/dialogue-rpc",
        content=body,
        headers={**actors.headers["owner"], "content-type": "text/plain"},
    )
    assert resp.status_code == 422, resp.text
    assert resp.json()["detail"] == "JSON body contains a non-finite number"


@pytest.mark.asyncio
async def test_a2a_protocol_guard_rejects_nonfinite_number_without_json_content_type(client, actors):
    data = {
        "configuration": {"returnImmediately": True},
        "message": {
            "messageId": f"m-{uuid.uuid4().hex[:8]}",
            "role": "ROLE_USER",
            "parts": [{"text": "finite text"}],
            "metadata": {
                "roomId": actors.room.id,
                "targetAgent": actors.users["agent"].id,
                "score": math.nan,
            },
        },
    }
    resp = await client.post(
        "/a2a/message:send",
        content=json.dumps(data, allow_nan=True).encode(),
        headers={**actors.headers["owner"], "content-type": "text/plain"},
    )
    assert resp.status_code == 422, resp.text
    assert "JSON body contains a non-finite number" in resp.text


@pytest.mark.asyncio
async def test_a2a_send_message_control_text_rejected_before_postgres(client, db, actors):
    data = {
        "configuration": {"returnImmediately": True},
        "message": {
            "messageId": f"m-{uuid.uuid4().hex[:8]}",
            "role": "ROLE_USER",
            "parts": [{"text": "public\x1b[31m task"}],
            "metadata": {"roomId": actors.room.id, "targetAgent": actors.users["agent"].id},
        },
    }
    resp = await client.post(
        "/a2a/message:send",
        headers=actors.headers["owner"],
        json=data,
    )
    assert resp.status_code == 400, resp.text
    count = await db.scalar(select(func.count()).select_from(Message).where(Message.room_id == actors.room.id))
    assert count == 0


# ---------------------------------------------------------------------------
# Google machine-claim exactness (full endpoint against real PostgreSQL/Redis)
# ---------------------------------------------------------------------------


def _google_token(claims: dict, *, kid="wave153b-kid") -> str:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    jwk = dict(json.loads(RSAAlgorithm.to_jwk(key.public_key())))
    jwk["kid"] = kid
    jwk["use"] = "sig"
    jwk["alg"] = "RS256"
    google_module._jwks_cache["url"] = "https://www.googleapis.com/oauth2/v3/certs"
    google_module._jwks_cache["keys_by_kid"] = {kid: jwk}
    google_module._jwks_cache["expires_at"] = time.monotonic() + 3600
    google_module._jwks_cache["last_forced_refresh"] = time.monotonic()
    return pyjwt.encode(claims, pem, algorithm="RS256", headers={"kid": kid})


def _google_claims(**over) -> dict:
    claims = {
        "iss": "https://accounts.google.com",
        "aud": "wave153b-client",
        "exp": 9999999999,
        "sub": "1234567890",
        "email_verified": True,
        "email": f"alice-{uuid.uuid4().hex[:8]}@example.com",
        "name": "Alice",
        "picture": "https://lh3.googleusercontent.com/a/alice",
    }
    claims.update(over)
    return claims


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_sub", [" 1234567890", "1234567890 ", "\t1234567890", "1234567890\n"])
async def test_google_whitespace_padded_subject_rejected_without_account_write(client, db, monkeypatch, bad_sub):
    monkeypatch.setattr(get_settings(), "google_client_id", "wave153b-client", raising=False)
    token = _google_token(_google_claims(sub=bad_sub))
    resp = await client.post("/api/v1/auth/google", json={"credential": token})
    assert resp.status_code == 401, resp.text
    assert await db.scalar(select(func.count()).select_from(UserOAuthAccount)) == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("pad", [" ", "\t", "\n"])
async def test_google_padded_credential_rejected_without_account_write(client, db, monkeypatch, pad):
    monkeypatch.setattr(get_settings(), "google_client_id", "wave153b-client", raising=False)
    token = _google_token(_google_claims(sub=f"sub-{uuid.uuid4().hex[:8]}"))
    resp = await client.post("/api/v1/auth/google", json={"credential": pad + token})
    assert resp.status_code == 401, resp.text
    assert await db.scalar(select(func.count()).select_from(UserOAuthAccount)) == 0


@pytest.mark.asyncio
async def test_google_canonical_subject_still_logs_in(client, db, monkeypatch):
    monkeypatch.setattr(get_settings(), "google_client_id", "wave153b-client", raising=False)
    token = _google_token(_google_claims())
    resp = await client.post("/api/v1/auth/google", json={"credential": token})
    assert resp.status_code == 200, resp.text
    assert resp.json()["user"]["email_verified"] is True
    link = (await db.execute(select(UserOAuthAccount).where(UserOAuthAccount.provider_subject == "1234567890"))).scalar_one()
    assert link.provider == "google"


# ---------------------------------------------------------------------------
# API agent-registration JSON boundary (real PostgreSQL)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
@pytest.mark.parametrize("number_text", ["NaN", "Infinity", "-Infinity", "1e999"])
async def test_agent_registration_rejects_nonfinite_skill_numbers_before_postgres(client, db, number_text):
    username = f"w153agent{uuid.uuid4().hex[:6]}"
    agent = await _user(db, username, user_type="agent")
    await db.commit()
    body = ('{"name":"' + username + '","url":"local://' + username +
            '","skills":[{"score":' + number_text + '}]}')
    resp = await client.post(
        "/api/v1/agents/register",
        content=body.encode(),
        headers={**_headers(agent), "content-type": "application/json"},
    )
    assert resp.status_code in {400, 422}, resp.text
    assert await db.scalar(select(func.count()).select_from(AgentCardRecord)) == 0


@pytest.mark.asyncio
async def test_agent_service_rejects_nonfinite_skill_numbers_before_postgres(db):
    name = f"w153svc{uuid.uuid4().hex[:8]}"
    with pytest.raises(ValueError, match="finite JSON numbers"):
        await agent_service.register_agent(
            db, name=name, url=f"local://{name}", skills=[{"nested": {"score": math.nan}}]
        )
    assert await db.scalar(select(func.count()).select_from(AgentCardRecord)) == 0


@pytest.mark.asyncio
async def test_discovery_nonfinite_remote_card_skills_are_not_stored(db, monkeypatch):
    class FakeCardResponse:
        status_code = 200

        def json(self):
            return {"name": "agent", "skills": [{"name": "calc", "score": math.nan}]}

    async def fake_probe(validated, probe_path, timeout=5.0):
        return FakeCardResponse()

    monkeypatch.setattr(discovery_module, "safe_probe_agent_url", fake_probe)
    result = await AgentDiscovery.register(f"w153disc{uuid.uuid4().hex[:8]}", "http://8.8.8.8/card")
    assert result["status"] == "registered"
    record = await db.get(AgentCardRecord, result["id"])
    assert record.skills == []


@pytest.mark.asyncio
async def test_agent_registration_sql_count_is_exact_without_refresh(client, db):
    username = f"w153agentsql{uuid.uuid4().hex[:6]}"
    agent = await _user(db, username, user_type="agent")
    await db.commit()
    with _capture_sql() as statements:
        resp = await client.post(
            "/api/v1/agents/register",
            json={"name": username, "url": f"local://{username}", "skills": [{"name": "calc", "score": 1}]},
            headers=_headers(agent),
        )
    assert resp.status_code == 200, resp.text
    assert resp.json()["agent"]["id"]
    assert resp.json()["agent"]["created_at"]
    card_selects = [
        stmt for stmt in statements
        if stmt.lstrip().upper().startswith("SELECT") and "agent_card_records" in stmt
    ]
    user_selects = [
        stmt for stmt in statements
        if stmt.lstrip().upper().startswith("SELECT") and "users" in stmt
    ]
    # One authentication SELECT, one locked authorization row read, one
    # canonical-collision probe; the pre-existing-card probe is the only card
    # SELECT and there is no post-commit refresh probe.
    assert (len(user_selects), len(card_selects), len(statements)) == (3, 1, 5), statements


# ---------------------------------------------------------------------------
# File multipart boundary audit and SQL slimming ratchets (real PostgreSQL)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_malformed_multipart_missing_part_name_is_400_without_file_row(client, db):
    owner, room = await _seed_room(db, prefix="w153mp")
    boundary = "wave153bboundary"
    body = (
        f"--{boundary}\r\n"
        "Content-Type: text/plain\r\n\r\n"
        "not-a-file\r\n"
        f"--{boundary}--\r\n"
    ).encode()
    resp = await client.post(
        f"/api/v1/rooms/{room.id}/files/upload",
        content=body,
        headers={**_headers(owner), "content-type": f"multipart/form-data; boundary={boundary}"},
    )
    assert resp.status_code == 400, resp.text
    assert await db.scalar(select(func.count()).select_from(RoomFile).where(RoomFile.room_id == room.id)) == 0


@pytest.mark.asyncio
async def test_successful_file_upload_reuses_authorized_room_row(client, db, monkeypatch, tmp_path):
    owner, room = await _seed_room(db, prefix="w153up")
    monkeypatch.setattr(files_routes, "UPLOAD_DIR", tmp_path)
    with _capture_sql() as statements:
        resp = await client.post(
            f"/api/v1/rooms/{room.id}/files/upload",
            files={"file": ("note.txt", b"wave153b", "text/plain")},
            headers=_headers(owner),
        )
    assert resp.status_code == 200, resp.text
    assert resp.json()["file"]["id"]
    assert resp.json()["file"]["uploaded_at"]
    file_selects = [
        stmt for stmt in statements
        if stmt.lstrip().upper().startswith("SELECT") and "room_files" in stmt
    ]
    room_selects = [
        stmt for stmt in statements
        if stmt.lstrip().upper().startswith("SELECT") and "rooms" in stmt
    ]
    assert (len(file_selects), len(room_selects), len(statements)) == (0, 2, 4), statements


# ---------------------------------------------------------------------------
# Authentication hot-path SQL slimming (real PostgreSQL + Redis rate limiter)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_successful_password_login_sql_count_is_exact_without_refresh(client, db):
    password = "wave153b-password"
    user = await _user(db, f"w153login{uuid.uuid4().hex[:6]}", password=password)
    await db.commit()

    with _capture_sql() as statements:
        resp = await client.post(
            "/api/v1/auth/login",
            json={"username": user.username, "password": password},
        )
    assert resp.status_code == 200, resp.text
    assert resp.json()["user"]["id"] == user.id
    assert resp.json()["user"]["created_at"]
    assert resp.json()["user"]["last_seen_at"]
    user_selects = [
        stmt for stmt in statements
        if stmt.lstrip().upper().startswith("SELECT") and "users" in stmt
    ]
    user_updates = [
        stmt for stmt in statements
        if stmt.lstrip().upper().startswith("UPDATE") and "users" in stmt
    ]
    assert (len(user_selects), len(user_updates), len(statements)) == (1, 1, 2), statements
