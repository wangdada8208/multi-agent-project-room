"""Wave 80C auth and room security invariants on real PostgreSQL."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import time
import uuid
from types import SimpleNamespace

import pytest
from hypothesis import HealthCheck, given, settings as hypothesis_settings, strategies as st
from sqlalchemy import func, select, text

from conftest import engine as test_engine, test_session as _test_session

from app.agent.identity import comparison_identity
from app.approval.models import Approval
from app.auth import routes as auth_routes
from app.auth.email_otp import TEST_EMAIL_OUTBOX
from app.config import Settings, get_settings
from app.core.security import create_access_token, decode_access_token
from app.helper.models import RevocationIntent
from app.main import EmbeddedNulRejectionMiddleware
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User


pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        test_engine.dialect.name != "postgresql",
        reason="Wave 80C security invariants require real PostgreSQL",
    ),
]

PBT_SETTINGS = {
    "deadline": None,
    "derandomize": True,
    "suppress_health_check": [HealthCheck.function_scoped_fixture],
}


async def test_postgresql_security_gate_is_at_least_major_16():
    assert test_engine.dialect.name == "postgresql"
    async with test_engine.connect() as conn:
        version_num = await conn.scalar(text("SHOW server_version_num"))
    assert int(version_num) // 10000 >= 16


def _assert_rejected_without_leak(response) -> None:
    assert response.status_code in {400, 422}, (response.status_code, response.text)
    _assert_no_internal_leak(response)


async def test_embedded_nul_inputs_are_rejected_before_the_database(client, db):
    label = uuid.uuid4().hex[:8]
    registered = await client.post(
        "/api/v1/auth/register",
        json={"username": f"w80nul{label}", "password": "password123", "display_name": "Wave 80C"},
    )
    assert registered.status_code == 200, registered.text
    headers = {"Authorization": f"Bearer {registered.json()['access_token']}"}
    created = await client.post("/api/v1/rooms", headers=headers, json={"name": f"w80 nul {label}"})
    assert created.status_code == 200, created.text
    room_id = created.json()["room"]["id"]
    room = await db.get(Room, room_id)
    room.transport = "hub"
    await db.commit()

    requests = [
        (
            "login username",
            client.post(
                "/api/v1/auth/login",
                json={"username": "w80\x00login", "password": "password123"},
            ),
        ),
        ("room path", client.get(f"/api/v1/rooms/{room_id}%00", headers=headers)),
        (
            "invite username",
            client.post(
                f"/api/v1/rooms/{room_id}/invite",
                headers=headers,
                json={"username": "target\x00user", "role": "viewer"},
            ),
        ),
        (
            "role user id",
            client.put(
                f"/api/v1/rooms/{room_id}/role",
                headers=headers,
                json={"user_id": "target\x00user", "role": "viewer"},
            ),
        ),
        (
            "message search query",
            client.get(
                f"/api/v1/rooms/{room_id}/messages/search",
                headers=headers,
                params={"q": "secret\x00query"},
            ),
        ),
        (
            "approval title",
            client.post(
                f"/api/v1/rooms/{room_id}/approvals",
                headers=headers,
                json={"title": "approve\x00this"},
            ),
        ),
        (
            "room settings value",
            client.patch(
                f"/api/v1/rooms/{room_id}/settings",
                headers=headers,
                json={"settings": {"template_key": "template\x00value"}},
            ),
        ),
    ]

    failures = []
    for name, request in requests:
        response = await request
        try:
            _assert_rejected_without_leak(response)
        except AssertionError as exc:
            failures.append(f"{name}: {exc}")
    assert not failures, "\n".join(failures)


async def test_json_boundary_replays_valid_chunked_bodies_in_order():
    chunks = [
        {"type": "http.request", "body": b'{"name":"wave', "more_body": True},
        {"type": "http.request", "body": b'80"}', "more_body": False},
    ]
    received = []

    async def downstream(_scope, receive, send):
        while True:
            message = await receive()
            received.append(message)
            if message["type"] != "http.request" or not message.get("more_body"):
                break
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    async def receive():
        return chunks.pop(0)

    sent = []

    async def send(message):
        sent.append(message)

    scope = {
        "type": "http",
        "method": "POST",
        "path": "/chunked",
        "query_string": b"",
        "headers": [(b"content-type", b"application/json")],
    }
    await EmbeddedNulRejectionMiddleware(downstream)(scope, receive, send)
    assert [message.get("body") for message in received] == [b'{"name":"wave', b'80"}']
    assert sent[0]["status"] == 200


def _assert_no_internal_leak(response, sensitive: tuple[str, ...] = ()) -> None:
    assert response.status_code < 500, response.text
    lowered = response.text.lower()
    assert "traceback" not in lowered
    assert "internal server error" not in lowered
    assert get_settings().auth_secret_key not in response.text
    assert response.headers.get_list("x-content-type-options") == ["nosniff"]
    assert response.headers.get_list("referrer-policy") == ["no-referrer"]
    assert response.headers.get_list("x-frame-options") == ["DENY"]
    for value in sensitive:
        assert value not in response.text


def _forwarded_ip() -> str:
    value = uuid.uuid4().int
    return f"100.{1 + (value >> 8) % 250}.{1 + (value >> 16) % 250}.{1 + (value >> 24) % 250}"


def _user(label: str) -> User:
    suffix = uuid.uuid4().hex[:10]
    return User(
        id=str(uuid.uuid4()),
        username=f"w80{label}{suffix}",
        display_name=f"wave80 {label}",
        user_type="human",
    )


def _headers_for(user: User) -> dict[str, str]:
    return {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}


async def _seed_room_security_fixture(db) -> SimpleNamespace:
    actors = {
        name: _user(name)
        for name in ("owner", "viewer", "member", "outsider", "removed", "crossmember", "invitee")
    }
    db.add_all(actors.values())
    await db.flush()
    marker = f"w80-sensitive-{uuid.uuid4().hex[:10]}"
    room = Room(
        id=str(uuid.uuid4()),
        name=marker,
        description="wave80 cross-room boundary",
        transport="hub",
        created_by=actors["owner"].id,
    )
    other_room = Room(
        id=str(uuid.uuid4()),
        name=f"w80-other-{uuid.uuid4().hex[:10]}",
        transport="hub",
        created_by=actors["owner"].id,
    )
    db.add_all([room, other_room])
    await db.flush()
    db.add_all([
        RoomPermission(room_id=room.id, user_id=actors["owner"].id, role="owner", invited_by=actors["owner"].id),
        RoomPermission(room_id=room.id, user_id=actors["viewer"].id, role="viewer", invited_by=actors["owner"].id),
        RoomPermission(room_id=room.id, user_id=actors["member"].id, role="member", invited_by=actors["owner"].id),
        RoomPermission(room_id=room.id, user_id=actors["removed"].id, role="member", invited_by=actors["owner"].id),
        RoomPermission(room_id=other_room.id, user_id=actors["owner"].id, role="owner", invited_by=actors["owner"].id),
        RoomPermission(room_id=other_room.id, user_id=actors["crossmember"].id, role="member", invited_by=actors["owner"].id),
    ])
    approval = Approval(
        id=str(uuid.uuid4()),
        room_id=room.id,
        requestor_id=actors["member"].id,
        title="wave80 approval boundary",
        status="pending",
        approval_meta={"scope": "calendar:write", "params": {}, "agent_name": "Codex"},
    )
    db.add(approval)
    revocation = RevocationIntent(
        id=str(uuid.uuid4()),
        room_id=room.id,
        target_type="member",
        target_key=f"member:{actors['removed'].id}",
        target_user_id=actors["removed"].id,
        generation=1,
        status="revoking",
        reason="member_removed",
        requested_by=actors["owner"].id,
    )
    db.add(revocation)
    await db.commit()
    return SimpleNamespace(
        actors=actors,
        room=room,
        other_room=other_room,
        approval=approval,
        revocation=revocation,
        marker=marker,
    )


def _room_access_rows(room_id: str, headers: dict[str, str], invitee_username: str, target_user_id: str, approval_id: str, revocation_id: str):
    return [
        ("read room", "GET", f"/api/v1/rooms/{room_id}", {"headers": headers}),
        ("read permissions", "GET", f"/api/v1/rooms/{room_id}/permissions", {"headers": headers}),
        ("read revocations", "GET", f"/api/v1/rooms/{room_id}/revocations", {"headers": headers}),
        ("read messages", "GET", f"/api/v1/rooms/{room_id}/messages", {"headers": headers}),
        ("search messages", "GET", f"/api/v1/rooms/{room_id}/messages/search", {"headers": headers, "params": {"q": "wave80"}}),
        ("read approvals", "GET", f"/api/v1/rooms/{room_id}/approvals", {"headers": headers}),
        ("read bootstrap", "GET", f"/api/v1/rooms/{room_id}/bootstrap", {"headers": headers}),
        ("confirm revocation", "POST", f"/api/v1/rooms/{room_id}/revocations/{revocation_id}/confirm", {"headers": headers, "json": {"confirmed_absent": True, "generation": 1}}),
        ("change settings", "PATCH", f"/api/v1/rooms/{room_id}/settings", {"headers": headers, "json": {"settings": {}}}),
        ("invite member", "POST", f"/api/v1/rooms/{room_id}/invite", {"headers": headers, "json": {"username": invitee_username, "role": "viewer"}}),
        ("change role", "PUT", f"/api/v1/rooms/{room_id}/role", {"headers": headers, "json": {"user_id": target_user_id, "role": "viewer"}}),
        ("remove member", "DELETE", f"/api/v1/rooms/{room_id}/members/{target_user_id}", {"headers": headers}),
        ("create approval", "POST", f"/api/v1/rooms/{room_id}/approvals", {"headers": headers, "json": {"title": "wave80 unauthorized approval"}}),
        ("decide approval", "POST", f"/api/v1/approvals/{approval_id}/approve", {"headers": headers, "json": {"decision": "approved"}}),
        ("delete room", "DELETE", f"/api/v1/rooms/{room_id}", {"headers": headers}),
        ("create share", "POST", f"/api/v1/rooms/{room_id}/share", {"headers": headers, "json": {"expires_hours": 1}}),
        ("revoke share", "DELETE", f"/api/v1/rooms/{room_id}/share/wave80-dummy-token", {"headers": headers}),
        ("revoke all shares", "DELETE", f"/api/v1/rooms/{room_id}/share", {"headers": headers}),
        ("bind xmtp group", "POST", f"/api/v1/rooms/{room_id}/xmtp-binding", {"headers": headers, "json": {"xmtp_group_id": "wave80-unauthorized-group"}}),
    ]


async def _run_rows(client, rows):
    responses = await asyncio.gather(*(
        client.request(method, path, **kwargs)
        for _name, method, path, kwargs in rows
    ))
    return [(row[0], response) for row, response in zip(rows, responses)]


def _protected_session_rows(fixture: SimpleNamespace, headers: dict[str, str]):
    rows = _room_access_rows(
        fixture.room.id,
        headers,
        fixture.actors["invitee"].username,
        fixture.actors["member"].id,
        fixture.approval.id,
        fixture.revocation.id,
    )
    return [
        ("auth me", "GET", "/api/v1/auth/me", {"headers": headers}),
        ("ws ticket", "POST", "/api/v1/auth/ws-ticket", {"headers": headers}),
        ("list rooms", "GET", "/api/v1/rooms", {"headers": headers}),
        ("create room", "POST", "/api/v1/rooms", {"headers": headers, "json": {"name": "wave80 revoked session room"}}),
        ("work states", "GET", f"/api/v1/rooms/{fixture.room.id}/seat-work-states", {"headers": headers}),
        *rows,
    ]


async def test_logout_revokes_the_old_session_across_protected_reads_and_writes(client, db):
    fixture = await _seed_room_security_fixture(db)
    owner = fixture.actors["owner"]
    token = create_access_token(owner.id, owner.user_type)
    headers = {"Authorization": f"Bearer {token}"}

    for path in (
        "/api/v1/auth/me",
        "/api/v1/rooms",
        f"/api/v1/rooms/{fixture.room.id}",
        f"/api/v1/rooms/{fixture.room.id}/messages",
    ):
        response = await client.get(path, headers=headers)
        assert response.status_code == 200, (path, response.text)
    control_write = await client.patch(
        f"/api/v1/rooms/{fixture.room.id}/settings",
        headers=headers,
        json={"settings": {}},
    )
    assert control_write.status_code == 200, control_write.text

    race_responses = await asyncio.gather(
        client.post("/api/v1/auth/logout", headers=headers),
        client.get("/api/v1/auth/me", headers=headers),
        client.get(f"/api/v1/rooms/{fixture.room.id}", headers=headers),
        client.get(f"/api/v1/rooms/{fixture.room.id}/messages", headers=headers),
        client.patch(
            f"/api/v1/rooms/{fixture.room.id}/settings",
            headers=headers,
            json={"settings": {}},
        ),
    )
    revoked = race_responses[0]
    assert revoked.status_code == 200, revoked.text
    for response in race_responses[1:]:
        assert response.status_code in {200, 401}, response.text
        _assert_no_internal_leak(response)
    responses = await _run_rows(client, _protected_session_rows(fixture, headers))
    failures = [
        f"{name} returned {response.status_code}: {response.text[:160]}"
        for name, response in responses
        if response.status_code != 401
    ]
    assert not failures, "\n".join(failures)
    for _name, response in responses:
        _assert_no_internal_leak(response, (fixture.marker,))

    invitee_permission_count = await db.scalar(
        select(func.count()).select_from(RoomPermission).where(
            RoomPermission.room_id == fixture.room.id,
            RoomPermission.user_id == fixture.actors["invitee"].id,
        )
    )
    room_is_active = await db.scalar(select(Room.is_active).where(Room.id == fixture.room.id))
    approval_status = await db.scalar(select(Approval.status).where(Approval.id == fixture.approval.id))
    assert invitee_permission_count == 0
    assert room_is_active is True
    assert approval_status == "pending"


async def test_revoke_other_sessions_invalidates_old_sessions_and_preserves_linearized_new_ones(client, db):
    fixture = await _seed_room_security_fixture(db)
    owner = fixture.actors["owner"]
    other_token = create_access_token(owner.id, owner.user_type)
    other_headers = {"Authorization": f"Bearer {other_token}"}
    await asyncio.sleep(0.02)
    current_token = create_access_token(owner.id, owner.user_type)
    current_headers = {"Authorization": f"Bearer {current_token}"}

    assert (await client.get("/api/v1/auth/me", headers=other_headers)).status_code == 200
    assert (await client.get("/api/v1/auth/me", headers=current_headers)).status_code == 200
    revoked = await client.post("/api/v1/auth/revoke-other-sessions", headers=current_headers)
    assert revoked.status_code == 200, revoked.text

    old_responses = await _run_rows(client, _protected_session_rows(fixture, other_headers))
    old_failures = [
        f"{name} returned {response.status_code}: {response.text[:160]}"
        for name, response in old_responses
        if response.status_code != 401
    ]
    assert not old_failures, "\n".join(old_failures)

    current_reads = await asyncio.gather(
        client.get("/api/v1/auth/me", headers=current_headers),
        client.get("/api/v1/rooms", headers=current_headers),
        client.get(f"/api/v1/rooms/{fixture.room.id}", headers=current_headers),
    )
    assert [response.status_code for response in current_reads] == [200, 200, 200]
    post_revoke_token = create_access_token(owner.id, owner.user_type)
    post_revoke_headers = {"Authorization": f"Bearer {post_revoke_token}"}
    assert (await client.get("/api/v1/auth/me", headers=post_revoke_headers)).status_code == 200


def _signed_token(payload: dict) -> str:
    body = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode()).decode().rstrip("=")
    signature = hmac.new(get_settings().auth_secret_key.encode(), body.encode(), hashlib.sha256).digest()
    encoded_signature = base64.urlsafe_b64encode(signature).decode().rstrip("=")
    return f"{body}.{encoded_signature}"


async def test_expired_tampered_and_malformed_tokens_never_authenticate(client, db):
    fixture = await _seed_room_security_fixture(db)
    owner = fixture.actors["owner"]
    valid_token = create_access_token(owner.id, owner.user_type)
    valid_claims = decode_access_token(valid_token)
    tampered = valid_token[:-1] + ("A" if valid_token[-1] != "A" else "B")
    now = int(time.time())
    tokens = {
        "expired": _signed_token({
            "sub": owner.id,
            "typ": "human",
            "sid": uuid.uuid4().hex,
            "iat": now - 120,
            "exp": now - 60,
        }),
        "tampered signature": tampered,
        "not a token": "not-a-token",
        "bad payload encoding": "%%%.%%%",
        "bad session shape": _signed_token({
            "sub": owner.id,
            "typ": "human",
            "sid": "bad-slug",
            "iat": now,
            "exp": now + 300,
        }),
    }
    assert valid_claims["sid"]

    failures = []
    for label, token in tokens.items():
        headers = {"Authorization": f"Bearer {token}"}
        responses = await asyncio.gather(
            client.get("/api/v1/auth/me", headers=headers),
            client.get("/api/v1/rooms", headers=headers),
            client.get(f"/api/v1/rooms/{fixture.room.id}", headers=headers),
            client.patch(
                f"/api/v1/rooms/{fixture.room.id}/settings",
                headers=headers,
                json={"settings": {}},
            ),
        )
        for response in responses:
            if response.status_code != 401:
                failures.append(f"{label}: {response.status_code} {response.text[:160]}")
            _assert_no_internal_leak(response, (fixture.marker,))
    assert not failures, "\n".join(failures)


@st.composite
def _unicode_identity_pair(draw):
    parts = draw(st.lists(
        st.sampled_from((
            ("ss", "ß"),
            ("fi", "ﬁ"),
            ("s", "ſ"),
            ("k", "K"),
            ("σ", "ς"),
            ("μ", "µ"),
            ("_a", "-a"),
        )),
        min_size=2,
        max_size=4,
    ))
    suffix = draw(st.text(alphabet="abcdefghjkmnpqrstuvwxyz23456789", min_size=6, max_size=10))
    left = "w80" + suffix + "".join(plain for plain, _variant in parts)
    right = "w80" + suffix + "".join(variant for _plain, variant in parts)
    return left, right


async def _register_with_unique_ip(client, username: str, password: str):
    return await client.post(
        "/api/v1/auth/register",
        json={"username": username, "password": password, "display_name": "Wave 80C Identity"},
        headers={"X-Forwarded-For": _forwarded_ip()},
    )


async def _login_with_unique_ip(client, username: str, password: str):
    return await client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
        headers={"X-Forwarded-For": _forwarded_ip()},
    )


@pytest.mark.asyncio
@given(pair=_unicode_identity_pair())
@hypothesis_settings(max_examples=6, **PBT_SETTINGS)
async def test_unicode_equivalent_registration_and_login_races_resolve_to_one_account(client, pair):
    left, right = pair
    run_label = uuid.uuid4().hex[:8]
    left = f"w80{run_label}{left[3:]}"
    right = f"w80{run_label}{right[3:]}"
    password = "wave80-secret-123"
    first, second = await asyncio.gather(
        _register_with_unique_ip(client, left, password),
        _register_with_unique_ip(client, right, password),
    )
    assert sorted([first.status_code, second.status_code]) == [200, 409], (left, right, first.text, second.text)

    key = comparison_identity(left)
    assert key == comparison_identity(right)
    async with _test_session() as check:
        account_count = await check.scalar(
            select(func.count()).select_from(User).where(User.comparison_username == key)
        )
    assert account_count == 1

    login_left, login_right = await asyncio.gather(
        _login_with_unique_ip(client, left, password),
        _login_with_unique_ip(client, right, password),
    )
    assert login_left.status_code == 200, login_left.text
    assert login_right.status_code == 200, login_right.text
    assert login_left.json()["user"]["id"] == login_right.json()["user"]["id"]
    assert decode_access_token(login_left.json()["access_token"])["sid"] != decode_access_token(login_right.json()["access_token"])["sid"]


@pytest.mark.parametrize(("prefix", "suffix_space"), ((" ", ""), ("\t", ""), ("", " "), ("", "\t")))
async def test_username_registration_rejects_outer_whitespace_without_creating_account(client, db, prefix, suffix_space):
    username = f"{prefix}w80space{uuid.uuid4().hex[:8]}{suffix_space}"
    response = await client.post(
        "/api/v1/auth/register",
        json={"username": username, "password": "password123", "display_name": "Wave 80C Space"},
        headers={"X-Forwarded-For": _forwarded_ip()},
    )
    assert response.status_code == 422, response.text
    key = comparison_identity(username)
    count = await db.scalar(select(func.count()).select_from(User).where(User.comparison_username == key))
    assert count == 0


async def test_email_case_and_outer_whitespace_normalize_to_one_login_identity(client, monkeypatch):
    cfg = Settings(
        environment="test",
        auth_secret_key="test-secret-key-with-plenty-of-entropy-123456",
        email_provider="console",
        email_from_address="noreply@example.com",
        email_from_name="MAPR Test",
    )
    monkeypatch.setattr(auth_routes, "get_settings", lambda: cfg)
    local = f"w80mail{uuid.uuid4().hex[:10]}"
    normalized_email = f"{local}@example.com"
    spaced_mixed_email = f"  {local}@Example.COM  "

    sent = await client.post(
        "/api/v1/auth/email/send-code",
        json={"email": spaced_mixed_email, "purpose": "register"},
    )
    assert sent.status_code == 200, sent.text
    code = TEST_EMAIL_OUTBOX[-1]["code"]
    registered = await client.post(
        "/api/v1/auth/email/register",
        json={"email": normalized_email, "code": code, "password": "wave80-email-secret"},
    )
    assert registered.status_code == 200, registered.text
    user_id = registered.json()["user"]["id"]
    assert registered.json()["user"]["email"] == normalized_email

    duplicate = await client.post(
        "/api/v1/auth/email/send-code",
        json={"email": spaced_mixed_email.upper(), "purpose": "register"},
    )
    assert duplicate.status_code == 409, duplicate.text

    password_login = await client.post(
        "/api/v1/auth/login",
        json={"username": spaced_mixed_email, "password": "wave80-email-secret"},
        headers={"X-Forwarded-For": _forwarded_ip()},
    )
    assert password_login.status_code == 200, password_login.text
    assert password_login.json()["user"]["id"] == user_id


async def test_cross_room_viewer_outsider_crossmember_and_removed_member_boundaries(client, db):
    fixture = await _seed_room_security_fixture(db)
    actors = fixture.actors
    owner_headers = _headers_for(actors["owner"])
    read_names = {"read room", "read permissions", "read revocations", "read messages", "search messages", "read approvals", "read bootstrap"}

    def rows_for(user):
        return _room_access_rows(
            fixture.room.id,
            _headers_for(user),
            actors["invitee"].username,
            actors["member"].id,
            fixture.approval.id,
            fixture.revocation.id,
        )

    viewer_results = await _run_rows(client, rows_for(actors["viewer"]))
    for name, response in viewer_results:
        if name in read_names:
            assert response.status_code == 200, (name, response.text)
        else:
            assert response.status_code == 403, (name, response.text)
            _assert_no_internal_leak(response, (fixture.marker,))

    for actor_name in ("outsider", "crossmember"):
        results = await _run_rows(client, rows_for(actors[actor_name]))
        for name, response in results:
            assert response.status_code == 403, (actor_name, name, response.text)
            _assert_no_internal_leak(response, (fixture.marker,))

    crossmember_room_list = await client.get("/api/v1/rooms", headers=_headers_for(actors["crossmember"]))
    assert crossmember_room_list.status_code == 200, crossmember_room_list.text
    visible_ids = {row["id"] for row in crossmember_room_list.json()["rooms"]}
    assert fixture.other_room.id in visible_ids
    assert fixture.room.id not in visible_ids

    removed = await client.delete(
        f"/api/v1/rooms/{fixture.room.id}/members/{actors['removed'].id}",
        headers=owner_headers,
    )
    assert removed.status_code == 200, removed.text
    removed_results = await _run_rows(client, rows_for(actors["removed"]))
    for name, response in removed_results:
        assert response.status_code == 403, (name, response.text)
        _assert_no_internal_leak(response, (fixture.marker,))
    removed_room_list = await client.get("/api/v1/rooms", headers=_headers_for(actors["removed"]))
    assert fixture.room.id not in {row["id"] for row in removed_room_list.json()["rooms"]}


def _json_values():
    scalars = st.one_of(
        st.none(),
        st.booleans(),
        st.integers(min_value=-10_000, max_value=10_000),
        st.floats(allow_nan=False, allow_infinity=False, width=32),
        st.text(max_size=48),
    )
    return st.recursive(
        scalars,
        lambda children: st.one_of(
            st.lists(children, max_size=4),
            st.dictionaries(st.text(max_size=24), children, max_size=4),
        ),
        max_leaves=18,
    )


@pytest.mark.asyncio
@given(settings_value=_json_values())
@hypothesis_settings(max_examples=10, **PBT_SETTINGS)
async def test_room_settings_property_payloads_never_500_or_leak(client, db, settings_value):
    owner = _user("settings")
    db.add(owner)
    await db.flush()
    room = Room(
        id=str(uuid.uuid4()),
        name=f"w80-settings-{uuid.uuid4().hex[:8]}",
        transport="hub",
        created_by=owner.id,
    )
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id))
    await db.commit()

    response = await client.patch(
        f"/api/v1/rooms/{room.id}/settings",
        headers=_headers_for(owner),
        json={"settings": settings_value},
    )
    assert response.status_code in {200, 400, 422}, (response.status_code, response.text)
    _assert_no_internal_leak(response)


async def test_overlong_deep_and_malformed_payloads_are_client_errors_not_500(client, db):
    fixture = await _seed_room_security_fixture(db)
    owner = fixture.actors["owner"]
    headers = _headers_for(owner)
    nested_scopes = []
    for _ in range(30):
        nested_scopes = [nested_scopes]

    responses = [
        ("overlong approval title", await client.post(
            f"/api/v1/rooms/{fixture.room.id}/approvals",
            headers=headers,
            json={"title": "x" * 300},
        )),
        ("overlong invite username", await client.post(
            f"/api/v1/rooms/{fixture.room.id}/invite",
            headers=headers,
            json={"username": "x" * 100, "role": "viewer"},
        )),
        ("oversize settings", await client.patch(
            f"/api/v1/rooms/{fixture.room.id}/settings",
            headers=headers,
            json={"settings": {"template_key": "x" * 9000}},
        )),
        ("deep settings", await client.patch(
            f"/api/v1/rooms/{fixture.room.id}/settings",
            headers=headers,
            json={"settings": {"house_rules": {"scopes": nested_scopes, "notes": ["x"]}}},
        )),
        ("overlong room id", await client.get("/api/v1/rooms/" + "x" * 10000, headers=headers)),
        ("invalid cursor", await client.get("/api/v1/rooms", headers=headers, params={"cursor": "!!!"})),
        ("malformed raw json", await client.post(
            f"/api/v1/rooms/{fixture.room.id}/approvals",
            content=b'{"title":"broken",',
            headers={**headers, "content-type": "application/json"},
        )),
        ("literal NUL raw json", await client.post(
            f"/api/v1/rooms/{fixture.room.id}/approvals",
            content=b'{"title":"broken\x00json"}',
            headers={**headers, "content-type": "application/json"},
        )),
    ]
    for name, response in responses:
        assert 400 <= response.status_code < 500, (name, response.status_code, response.text)
        _assert_no_internal_leak(response, (fixture.marker,))
