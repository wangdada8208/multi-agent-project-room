"""Wave 145B: auth/attachments/search/WS boundary hardening + slimming.

Fixed-seed Hypothesis + real PostgreSQL/Redis regressions. Every defect
pinned here was reproduced against the pre-fix code first:

* a WebSocket frame whose ``type`` is unhashable (list/dict) crashed dispatch
  with TypeError and tore the socket down instead of answering invalid_frame;
* search queries containing control/bidi characters or only whitespace ran a
  full ILIKE scan instead of failing at the boundary;
* ``ConnectionManager.disconnect`` under the wrong room name left the socket
  registered (room-cap and presence residue) in its real room;
* Google ``sub`` claims with control/space characters and ``picture`` URLs
  with whitespace/quotes were retained (a NUL subject would later fail the
  PostgreSQL write with a 500);
* punctuation-only usernames ("...", "---") registered successfully and, by
  folding to one comparison key, blocked the whole equivalence class;
* file list/download fetched the rooms row twice per request.
"""

from __future__ import annotations

import asyncio
import json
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
from sqlalchemy import Engine, event

from app.api.search import _search_query_is_clean
from app.auth import google_oauth as google_module
from app.auth.google_oauth import _claim_text_is_clean, _picture_url_is_clean, verify_google_id_token
from app.agent.identity import comparison_identity, normalize_unicode_casefold
from app.auth.routes import EmailRegisterRequest, RegisterRequest, _validate_storable_username
from app.chat import service as chat_service
from app.chat.ws_handler import _frame_type_is_valid, handle_chat
from app.config import get_settings
from app.core.security import create_access_token
from app.core.text import char_has_visible_ink, has_invisible_identity_chars
from app.files.models import RoomFile
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User
from app.ws.connection_manager import ConnectionManager
from starlette.websockets import WebSocketDisconnect

HYP = dict(
    derandomize=True,
    database=None,
    deadline=None,
    max_examples=60,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)

_FORBIDDEN = {"Cc", "Cf", "Cs", "Zl", "Zp"}
_JOINERS = {"\u200c", "\u200d"}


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


async def _seed_room(db, *, transport="hub", prefix="w145", role="owner"):
    suffix = uuid.uuid4().hex[:8]
    owner = User(
        id=str(uuid.uuid4()), username=f"{prefix}o-{suffix}",
        display_name="W145 Owner", user_type="human",
    )
    db.add(owner)
    await db.flush()
    room = Room(
        id=str(uuid.uuid4()), name=f"{prefix} room", created_by=owner.id,
        transport=transport, is_active=True, settings_json={}, settings_version=0,
    )
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role=role, invited_by=owner.id))
    await db.commit()
    await db.refresh(room)
    return owner, room


class _ScriptedWebSocket:
    def __init__(self, incoming):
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

    async def receive_json(self):
        if not self.incoming:
            raise WebSocketDisconnect(code=1000)
        item = self.incoming.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item


class _FakeSocket:
    async def accept(self):
        return None

    async def close(self, code=1000, reason=""):
        return None


# ---------------------------------------------------------------------------
# Search query boundary (real PostgreSQL)
# ---------------------------------------------------------------------------

def _oracle_clean(q: str) -> bool:
    if not any(char_has_visible_ink(ch) for ch in q):
        return False
    if any(ch in "\u115f\u1160\u2800\u3164\uffa0" for ch in q):
        return False
    return all(ch in _JOINERS or unicodedata.category(ch) not in _FORBIDDEN for ch in q)


@hyp_settings(**HYP)
@given(q=st.text(max_size=40))
def test_search_query_clean_property(q):
    assert _search_query_is_clean(q) == _oracle_clean(q)


def test_search_query_clean_cases():
    assert _search_query_is_clean("needle")
    assert _search_query_is_clean("👨\u200d👩\u200d👧")  # ZWJ emoji stays searchable
    assert _search_query_is_clean("100%_literal")
    for bad in ("", "   ", "\t", "a\x01b", "a\x1bb", "\x7f", "a\u202eb", "a\u200bb", "a\ufeffb"):
        assert not _search_query_is_clean(bad), repr(bad)


@pytest.mark.asyncio
async def test_search_rejects_control_and_blank_queries_before_sql(client, db):
    owner, room = await _seed_room(db)
    await chat_service.save_message(db, room.id, owner.id, content="hello needle world")
    await chat_service.save_message(db, room.id, owner.id, content="family 👨\u200d👩\u200d👧 photo")
    for q in ("a\x01b", "needle\x1b", "   ", "a\u202eb", "a\u200bb", "\x7f"):
        with _capture_sql() as statements:
            resp = await client.get(
                f"/api/v1/rooms/{room.id}/messages/search", params={"q": q}, headers=_headers(owner)
            )
        assert resp.status_code == 422, (q, resp.text)
        search_statements = [s for s in statements if "messages" in s.lower()]
        assert search_statements == [], (q, search_statements)


@pytest.mark.asyncio
async def test_search_permission_denial_still_precedes_query_validation(client, db):
    owner, room = await _seed_room(db)
    outsider = User(
        id=str(uuid.uuid4()), username=f"w145out-{uuid.uuid4().hex[:8]}",
        display_name="Outsider", user_type="human",
    )
    db.add(outsider)
    await db.commit()
    resp = await client.get(
        f"/api/v1/rooms/{room.id}/messages/search", params={"q": "a\x01b"}, headers=_headers(outsider)
    )
    assert resp.status_code == 403, resp.text


@pytest.mark.asyncio
async def test_search_valid_queries_still_find_literal_text(client, db):
    owner, room = await _seed_room(db)
    await chat_service.save_message(db, room.id, owner.id, content="hello needle world")
    await chat_service.save_message(db, room.id, owner.id, content="family 👨\u200d👩\u200d👧 photo")
    await chat_service.save_message(db, room.id, owner.id, content="100%_literal")
    found = await client.get(
        f"/api/v1/rooms/{room.id}/messages/search", params={"q": "needle"}, headers=_headers(owner)
    )
    assert found.status_code == 200 and found.json()["total"] == 1
    emoji = await client.get(
        f"/api/v1/rooms/{room.id}/messages/search",
        params={"q": "👨\u200d👩\u200d👧"}, headers=_headers(owner),
    )
    assert emoji.status_code == 200 and emoji.json()["total"] == 1, emoji.text
    literal = await client.get(
        f"/api/v1/rooms/{room.id}/messages/search", params={"q": "100%_literal"}, headers=_headers(owner)
    )
    assert literal.status_code == 200 and literal.json()["total"] == 1, literal.text


@pytest.mark.asyncio
async def test_search_xmtp_gate_still_precedes_query_validation(client, db):
    owner, room = await _seed_room(db, transport="xmtp", prefix="w145x")
    resp = await client.get(
        f"/api/v1/rooms/{room.id}/messages/search", params={"q": "a\x01b"}, headers=_headers(owner)
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["reason"] == "body_not_on_hub"
    assert resp.json()["results"] == []


# ---------------------------------------------------------------------------
# WebSocket malformed frame types (real PostgreSQL via handle_chat)
# ---------------------------------------------------------------------------

@hyp_settings(**HYP)
@given(
    value=st.one_of(
        st.text(max_size=8), st.integers(-5, 100), st.booleans(), st.none(),
        st.floats(allow_nan=False, allow_infinity=False),
        st.lists(st.integers(), max_size=3), st.dictionaries(st.text(max_size=3), st.integers(), max_size=2),
    )
)
def test_frame_type_validity_property(value):
    # Valid iff a non-empty string; everything else (incl. unhashable
    # list/dict) must be rejected before set-membership dispatch.
    assert _frame_type_is_valid(value) == (isinstance(value, str) and bool(value))


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_type", [[], {}, ["message"], {"x": 1}, 7, 1.5, True, None, ""])
async def test_ws_malformed_frame_type_answers_invalid_frame_and_survives(db, bad_type):
    owner, room = await _seed_room(db, prefix="w145ws")
    token = create_access_token(owner.id, owner.user_type)
    socket = _ScriptedWebSocket([{"type": bad_type, "content": "hi"}, {"type": "ping"}])
    await handle_chat(socket, room.id, token=token)
    codes = [frame.get("code") for frame in socket.sent if frame.get("type") == "error"]
    assert "invalid_frame" in codes, socket.sent
    # The connection must survive the bad frame: the following ping is answered.
    assert any(frame.get("type") == "pong" for frame in socket.sent), socket.sent
    assert not any(frame.get("content") == "Connection error" for frame in socket.sent), socket.sent


@pytest.mark.asyncio
async def test_ws_missing_frame_type_answers_invalid_frame_and_survives(db):
    owner, room = await _seed_room(db, prefix="w145ws2")
    token = create_access_token(owner.id, owner.user_type)
    socket = _ScriptedWebSocket([{"content": "hi"}, {"type": "ping"}])
    await handle_chat(socket, room.id, token=token)
    assert any(frame.get("code") == "invalid_frame" for frame in socket.sent), socket.sent
    assert any(frame.get("type") == "pong" for frame in socket.sent), socket.sent


# ---------------------------------------------------------------------------
# ConnectionManager cleanup invariants
# ---------------------------------------------------------------------------

async def _manager_scenario(home_room: str, disconnect_room: str) -> dict:
    manager = ConnectionManager()
    socket = _FakeSocket()
    await manager.connect(home_room, socket, user_id="user-1")
    manager.register(socket, home_room, "user-1", "conn-1")
    participant = await manager.identify(home_room, socket, {
        "sender_id": "user-1", "sender_name": "User One", "sender_type": "human",
    })
    returned = manager.disconnect(disconnect_room, socket)
    return {
        "returned_is_participant": returned == participant,
        "online": socket in manager.online,
        "rooms_with_socket": [r for r, socks in manager._connections.items() if socket in socks],
        "rooms_with_participant": [r for r, parts in manager._participants.items() if socket in parts],
        "identity_left": socket in manager._connection_identities,
    }


@pytest.mark.asyncio
async def test_manager_disconnect_wrong_room_reaps_real_room():
    state = await _manager_scenario("room-a", "room-b")
    assert state["online"] is False
    assert state["rooms_with_socket"] == []
    assert state["rooms_with_participant"] == []
    assert state["identity_left"] is False
    assert state["returned_is_participant"] is True


@hyp_settings(**HYP)
@given(
    home=st.sampled_from(["room-a", "room-b", "room-c"]),
    away=st.sampled_from(["room-a", "room-b", "room-c", "room-nowhere"]),
)
def test_manager_disconnect_always_reaps_socket(home, away):
    state = asyncio.run(_manager_scenario(home, away))
    assert state["online"] is False
    assert state["rooms_with_socket"] == []
    assert state["rooms_with_participant"] == []
    assert state["identity_left"] is False
    assert state["returned_is_participant"] is True


@pytest.mark.asyncio
async def test_manager_presence_snapshot_hands_out_copies():
    manager = ConnectionManager()
    socket = _FakeSocket()
    await manager.connect("room-a", socket, user_id="user-1")
    await manager.identify("room-a", socket, {
        "sender_id": "user-1", "sender_name": "Original", "sender_type": "human",
    })
    snapshot = manager.presence_snapshot("room-a")
    snapshot[0]["sender_name"] = "MUTATED"
    assert manager.presence_snapshot("room-a")[0]["sender_name"] == "Original"


@pytest.mark.asyncio
async def test_manager_broadcast_to_empty_room_skips_encoding(monkeypatch):
    manager = ConnectionManager()
    calls: list[dict] = []

    def counting_encode(payload):
        calls.append(payload)
        return "{}"

    import app.ws.connection_manager as cm_module

    monkeypatch.setattr(cm_module, "_encode_payload", counting_encode)
    await manager.broadcast("empty-room", {"type": "message", "message": {"id": "x"}})
    assert calls == []


# ---------------------------------------------------------------------------
# Google claim boundaries (real RS256 verification against a cached JWKS)
# ---------------------------------------------------------------------------

@hyp_settings(**HYP)
@given(value=st.text(max_size=40))
def test_google_claim_text_property(value):
    expected = all(
        not ch.isspace() and unicodedata.category(ch) not in _FORBIDDEN for ch in value
    )
    assert _claim_text_is_clean(value) == expected


@hyp_settings(**HYP)
@given(value=st.text(max_size=40))
def test_google_picture_property(value):
    expected = _claim_text_is_clean(value) and not any(ch in {'"', "'", "<", ">", "\\", "`"} for ch in value)
    assert _picture_url_is_clean(value) == expected


def _google_token(claims: dict) -> str:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    jwk = dict(json.loads(RSAAlgorithm.to_jwk(key.public_key())))
    jwk["kid"] = "wave145b-kid"
    jwk["use"] = "sig"
    jwk["alg"] = "RS256"
    google_module._jwks_cache["url"] = "https://www.googleapis.com/oauth2/v3/certs"
    google_module._jwks_cache["keys_by_kid"] = {"wave145b-kid": jwk}
    google_module._jwks_cache["expires_at"] = time.monotonic() + 3600
    google_module._jwks_cache["last_forced_refresh"] = time.monotonic()
    return pyjwt.encode(claims, pem, algorithm="RS256", headers={"kid": "wave145b-kid"})


def _google_claims(**over) -> dict:
    claims = {
        "iss": "https://accounts.google.com",
        "aud": "wave145b-client",
        "exp": 9999999999,
        "sub": "1234567890",
        "email_verified": True,
        "email": "alice@example.com",
        "name": "Alice",
        "picture": "https://lh3.googleusercontent.com/a/alice",
    }
    claims.update(over)
    return claims


@pytest.mark.asyncio
async def test_google_normal_claims_verified(monkeypatch):
    monkeypatch.setattr(get_settings(), "google_client_id", "wave145b-client", raising=False)
    token = _google_token(_google_claims())
    identity = await verify_google_id_token(token, get_settings())
    assert identity.sub == "1234567890"
    assert identity.picture == "https://lh3.googleusercontent.com/a/alice"


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_sub", ["123\x01456", "123\x00456", "123 456", "123\u200b456", "123\u202e456"])
async def test_google_control_bearing_sub_rejected(monkeypatch, bad_sub):
    monkeypatch.setattr(get_settings(), "google_client_id", "wave145b-client", raising=False)
    token = _google_token(_google_claims(sub=bad_sub))
    with pytest.raises(Exception) as exc:
        await verify_google_id_token(token, get_settings())
    assert getattr(exc.value, "status_code", None) == 401


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "bad_picture",
    ["https://x.com/a b.png", 'https://x.com/a".png', "https://x.com/a\nb.png", "https://x.com/a\\b.png", "https://x.com/a<b>.png"],
)
async def test_google_unsafe_picture_dropped_not_stored(monkeypatch, bad_picture):
    monkeypatch.setattr(get_settings(), "google_client_id", "wave145b-client", raising=False)
    token = _google_token(_google_claims(picture=bad_picture))
    identity = await verify_google_id_token(token, get_settings())
    assert identity.picture is None


# ---------------------------------------------------------------------------
# Username storable-identity boundary
# ---------------------------------------------------------------------------

@hyp_settings(**HYP)
@given(
    value=st.text(
        alphabet=st.characters(whitelist_categories=("Lu", "Ll", "Nd", "Po", "Sm"), blacklist_characters="\x00"),
        min_size=1, max_size=20,
    )
)
def test_storable_username_property(value):
    canonical = normalize_unicode_casefold(value)
    visible_alnum = any(ch.isalnum() and char_has_visible_ink(ch) for ch in canonical)
    invalid = (
        has_invisible_identity_chars(value)
        or has_invisible_identity_chars(canonical)
        or not visible_alnum
        or len(canonical) > 64
        or len(comparison_identity(value)) > 64
    )
    try:
        result = _validate_storable_username(value)
    except ValueError:
        assert invalid
        return
    assert not invalid
    assert result == value


@pytest.mark.parametrize("punct_only", ["...", "---", "___", "._-", ".._--.."])
def test_punctuation_only_usernames_rejected_by_schema(punct_only):
    with pytest.raises(ValidationError):
        RegisterRequest(username=punct_only, password="password-123", display_name="X")
    with pytest.raises(ValidationError):
        EmailRegisterRequest(email="a@b.com", code="123456", password="password-123", username=punct_only)


@pytest.mark.asyncio
async def test_register_rejects_punctuation_only_but_accepts_word_names(client):
    bad = await client.post(
        "/api/v1/auth/register",
        json={"username": "...", "password": "password-123", "display_name": "Punct"},
    )
    assert bad.status_code == 422, bad.text
    good = await client.post(
        "/api/v1/auth/register",
        json={"username": "..wave145b..", "password": "password-123", "display_name": "Wordy"},
    )
    assert good.status_code == 200, good.text
    login = await client.post(
        "/api/v1/auth/login",
        json={"username": "..wave145b..", "password": "password-123"},
    )
    assert login.status_code == 200, login.text


# ---------------------------------------------------------------------------
# File list/download SQL ratchet (real PostgreSQL)
# ---------------------------------------------------------------------------

def _rooms_selects(statements: list[str]) -> list[str]:
    return [s for s in statements if "from rooms" in s.lower()]


@pytest.mark.asyncio
async def test_file_list_and_download_fetch_room_row_once(client, db):
    owner, room = await _seed_room(db, prefix="w145fs")
    headers = _headers(owner)
    for index in range(2):
        uploaded = await client.post(
            f"/api/v1/rooms/{room.id}/files/upload", headers=headers,
            files={"file": (f"wave145b-{index}.txt", b"data", "text/plain")},
        )
        assert uploaded.status_code == 200, uploaded.text
    file_id = uploaded.json()["file"]["id"]

    with _capture_sql() as statements:
        listed = await client.get(f"/api/v1/rooms/{room.id}/files", headers=headers)
    assert listed.status_code == 200, listed.text
    assert len(listed.json()["files"]) == 2
    assert len(_rooms_selects(statements)) == 1, statements
    assert len(statements) <= 3, statements

    with _capture_sql() as statements:
        downloaded = await client.get(f"/api/v1/rooms/{room.id}/files/{file_id}/download", headers=headers)
    assert downloaded.status_code == 200, downloaded.text
    assert len(_rooms_selects(statements)) == 1, statements
    assert len(statements) <= 3, statements


@pytest.mark.asyncio
async def test_file_access_denials_unchanged_after_slimming(client, db):
    owner, room = await _seed_room(db, prefix="w145fd")
    xmtp_owner, xmtp_room = await _seed_room(db, transport="xmtp", prefix="w145fx")
    outsider = User(
        id=str(uuid.uuid4()), username=f"w145fo-{uuid.uuid4().hex[:8]}",
        display_name="Outsider", user_type="human",
    )
    db.add(outsider)
    await db.commit()

    assert (await client.get(f"/api/v1/rooms/{room.id}/files", headers=_headers(outsider))).status_code == 403
    room_file = RoomFile(room_id=room.id, filename="x.txt", stored_name="nope.txt", size=1, uploaded_by=owner.username)
    db.add(room_file)
    await db.commit()
    assert (await client.get(f"/api/v1/rooms/{room.id}/files/{room_file.id}/download", headers=_headers(owner))).status_code == 404
    assert (await client.get(f"/api/v1/rooms/{xmtp_room.id}/files", headers=_headers(xmtp_owner))).status_code == 409
    assert (await client.get(f"/api/v1/rooms/{xmtp_room.id}/files/{room_file.id}/download", headers=_headers(xmtp_owner))).status_code == 409
