"""Wave 171B A2A/dialogue/file boundary regressions and SQL ratchets.

The fixed-seed properties pin machine-facing Unicode boundaries.  The exact
PostgreSQL SELECT counts are behavior-level ratchets: they count the complete
HTTP path, including bearer-account lookup, so an extra round trip cannot hide
inside a loose upper bound.
"""
from __future__ import annotations

import socket
import unicodedata
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from hypothesis import HealthCheck, example, given, settings as hypothesis_settings, strategies as st
from sqlalchemy import Engine, event, func, select

from app.a2a import dialogue_common
from app.a2a.dialogue_common import DIALOGUES, RUNNING_LOOPS
from app.a2a.models import A2ATask, TaskEvent
from app.a2a.url_policy import SSRFValidationError, build_pinned_request, validate_agent_card_url
from app.core.security import create_access_token
from app.core.text import is_invisible_unicode_modifier, metadata_text_is_clean
from app.files import routes as files_routes
from app.files.models import RoomFile
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User

HYP = dict(
    derandomize=True,
    database=None,
    deadline=None,
    max_examples=40,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)

_VISUALLY_BLANK_CHARS = {"\u115f", "\u1160", "\u2800", "\u3164", "\uffa0"}
_FORBIDDEN_MACHINE_CATEGORIES = {"Cc", "Cf", "Cs", "Zl", "Zp"}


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


def read_statements(statements: list[str]) -> list[str]:
    return [sql for sql in statements if sql.lstrip().upper().startswith(("SELECT", "WITH"))]


def require_postgresql(db) -> None:
    if db.get_bind().dialect.name != "postgresql":
        pytest.skip("SQL shape ratchet requires real PostgreSQL")


def headers(user: User, *, a2a: bool = False) -> dict[str, str]:
    value = {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}
    if a2a:
        value["A2A-Version"] = "1.0"
    return value


def make_user(label: str, *, user_type: str = "human", owner: User | None = None) -> User:
    return User(
        id=str(uuid.uuid4()),
        username=f"w171-{label}-{uuid.uuid4().hex[:12]}",
        display_name=f"wave171 {label}",
        user_type=user_type,
        owner_user_id=owner.id if owner else None,
        is_active=True,
    )


async def seed_room(db, label: str, *, transport: str = "hub"):
    owner = make_user(f"{label}-owner")
    db.add(owner)
    await db.flush()
    room = Room(
        id=str(uuid.uuid4()),
        name=f"wave171 {label} room {uuid.uuid4().hex[:8]}",
        created_by=owner.id,
        transport=transport,
        is_active=True,
        settings_json={},
        settings_version=0,
    )
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id))
    await db.commit()
    return owner, room


async def seed_agent_task(db, label: str):
    owner, room = await seed_room(db, label)
    agent = make_user(f"{label}-agent", user_type="agent", owner=owner)
    db.add(agent)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=agent.id, role="member", invited_by=owner.id))
    task = A2ATask(
        id=str(uuid.uuid4()),
        context_id=str(uuid.uuid4()),
        source_agent=owner.id,
        target_agent=agent.username,
        query=f"wave171 {label} bounded task",
        status="working",
        room_id=room.id,
        event_seq=1,
    )
    db.add(task)
    await db.flush()
    db.add(TaskEvent(
        id=str(uuid.uuid4()),
        task_id=task.id,
        event_seq=1,
        event_type="task_created",
        payload={"status": "working"},
        created_at=datetime.now(timezone.utc),
    ))
    await db.commit()
    return SimpleNamespace(owner=owner, agent=agent, room=room, task=task)


@pytest.fixture(autouse=True)
def clear_dialogue_state():
    DIALOGUES.clear()
    RUNNING_LOOPS.clear()
    yield
    DIALOGUES.clear()
    RUNNING_LOOPS.clear()


# ---------------------------------------------------------------------------
# Fixed-seed boundary properties
# ---------------------------------------------------------------------------


def _fake_public_dns(host, port, *args, **kwargs):
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.215.14", port or 443))]


@example(invisible="\ufe0f", prefix="example", suffix="a")
@example(invisible="\u034f", prefix="example", suffix="a")
@example(invisible="\u3164", prefix="ex", suffix="ample")
@hypothesis_settings(**HYP)
@given(
    invisible=st.sampled_from("\ufe0f\u034f\u180b\U000e0100\u3164\u2800"),
    prefix=st.text(alphabet="abcxyz", min_size=1, max_size=8),
    suffix=st.text(alphabet="abcxyz", min_size=1, max_size=8),
)
def test_agent_url_hostname_rejects_invisible_unicode_property(monkeypatch, invisible, prefix, suffix):
    monkeypatch.setattr(socket, "getaddrinfo", _fake_public_dns)
    hostname = prefix + invisible + suffix + ".com"

    with pytest.raises(SSRFValidationError):
        validate_agent_card_url("https://" + hostname + "/")


@hypothesis_settings(**HYP)
@given(
    whitespace=st.sampled_from([" ", "\t", "\n", "\r"]),
    at_start=st.booleans(),
)
def test_agent_url_edge_whitespace_is_never_trimmed_into_acceptance_property(whitespace, at_start):
    url = "https://93.184.215.14/"
    candidate = whitespace + url if at_start else url + whitespace

    with pytest.raises(SSRFValidationError):
        validate_agent_card_url(candidate)


def test_unicode_hostname_is_canonicalized_for_host_header_and_tls_sni(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", _fake_public_dns)
    target = validate_agent_card_url("https://bücher.de/")

    _pinned_url, pinned_headers, extensions = build_pinned_request(target)

    assert target.canonical_host == "xn--bcher-kva.de"
    assert pinned_headers["Host"] == "xn--bcher-kva.de"
    assert extensions["sni_hostname"] == "xn--bcher-kva.de"


def _machine_text_oracle(value: object, max_chars: int = 96) -> bool:
    if not isinstance(value, str) or len(value) > max_chars or value != value.strip():
        return False
    if not metadata_text_is_clean(value):
        return False
    return not any(
        unicodedata.category(ch) in _FORBIDDEN_MACHINE_CATEGORIES
        or ch in _VISUALLY_BLANK_CHARS
        or is_invisible_unicode_modifier(ch)
        for ch in value
    )


@example(value="Agent\ufe0fB")
@example(value="Agent\u034fB")
@example(value="Agent\u3164B")
@example(value="Agent B")
@hypothesis_settings(**HYP)
@given(value=st.text(max_size=110))
def test_dialogue_machine_text_matches_exact_visible_oracle_property(value):
    helper = dialogue_common._bounded_text
    expected = _machine_text_oracle(value)

    try:
        result = helper(value, 96, "participant")
    except HTTPException:
        assert not expected
    else:
        assert expected
        assert result == value


@example(invisible="\ufe0f", prefix="note", suffix=".txt")
@example(invisible="\u3164", prefix="note", suffix=".txt")
@example(invisible="/", prefix="a", suffix="b.txt")
@hypothesis_settings(**HYP)
@given(
    invisible=st.sampled_from("\ufe0f\u034f\u180b\U000e0100\u3164\u2800\u00a0/\\\n"),
    prefix=st.text(alphabet="abcxyz.-_", min_size=1, max_size=8),
    suffix=st.text(alphabet="abcxyz.-_", min_size=1, max_size=8),
)
def test_upload_filename_never_accepts_invisible_or_path_text_property(invisible, prefix, suffix):
    helper = getattr(files_routes, "_validate_upload_filename", None)
    assert helper is not None, "upload filename boundary helper is missing"

    if prefix.startswith(".") or not prefix:
        prefix = "n" + prefix
    with pytest.raises(HTTPException):
        helper(prefix + invisible + suffix)


# ---------------------------------------------------------------------------
# Boundary regressions on real HTTP paths
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "filename",
    [
        "../secret.txt",
        "..\\secret.txt",
        "a/b.txt",
        "a\\b.txt",
        "evil\ufe0f.txt",
        "evil\u034f.txt",
        "evil\u3164.txt",
        "evil\u00a0name.txt",
        " leading.txt",
        "trailing.txt ",
    ],
)
async def test_upload_rejects_forbidden_filename_before_db_or_file_write(client, db, tmp_path, monkeypatch, filename):
    owner, room = await seed_room(db, "upload-boundary")
    monkeypatch.setattr(files_routes, "UPLOAD_DIR", tmp_path)

    response = await client.post(
        f"/api/v1/rooms/{room.id}/files/upload",
        files={"file": (filename, b"must not be stored", "text/plain")},
        headers=headers(owner),
    )

    assert response.status_code == 400, response.text
    stored_rows = await db.scalar(
        select(func.count()).select_from(RoomFile).where(RoomFile.room_id == room.id)
    )
    assert stored_rows == 0
    room_dir = tmp_path / room.id
    assert not room_dir.exists() or list(room_dir.iterdir()) == []


@pytest.mark.asyncio
async def test_upload_rejects_raw_control_filename_before_db_or_file_write(client, db, tmp_path, monkeypatch):
    owner, room = await seed_room(db, "upload-control")
    monkeypatch.setattr(files_routes, "UPLOAD_DIR", tmp_path)
    boundary = "wave171-boundary"
    body = (
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="file"; filename="evil\x01.txt"\r\n'
        "Content-Type: text/plain\r\n\r\n"
        "must not be stored\r\n"
        f"--{boundary}--\r\n"
    ).encode()

    response = await client.post(
        f"/api/v1/rooms/{room.id}/files/upload",
        content=body,
        headers={**headers(owner), "Content-Type": f"multipart/form-data; boundary={boundary}"},
    )

    assert response.status_code == 400, response.text
    stored_rows = await db.scalar(
        select(func.count()).select_from(RoomFile).where(RoomFile.room_id == room.id)
    )
    assert stored_rows == 0
    room_dir = tmp_path / room.id
    assert not room_dir.exists() or list(room_dir.iterdir()) == []


@pytest.mark.asyncio
async def test_upload_still_accepts_safe_unicode_filename_and_empty_file(client, db, tmp_path, monkeypatch):
    owner, room = await seed_room(db, "upload-allowed")
    monkeypatch.setattr(files_routes, "UPLOAD_DIR", tmp_path)

    response = await client.post(
        f"/api/v1/rooms/{room.id}/files/upload",
        files={"file": ("笔记-01.txt", b"", "text/plain")},
        headers=headers(owner),
    )

    assert response.status_code == 200, response.text
    assert response.json()["file"]["filename"] == "笔记-01.txt"
    assert response.json()["file"]["size"] == 0
    record = (await db.execute(
        select(RoomFile).where(RoomFile.room_id == room.id)
    )).scalar_one()
    assert (tmp_path / room.id / record.stored_name).read_bytes() == b""


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_name", ["Agent\ufe0fB", "Agent\u034fB", "Agent\u3164B"])
async def test_dialogue_create_rejects_invisible_unicode_machine_identity(client, db, bad_name):
    owner, room = await seed_room(db, "dialogue-invisible")

    response = await client.post(
        "/a2a/dialogue-rpc",
        headers=headers(owner),
        json={
            "jsonrpc": "2.0",
            "method": "dialogues/create",
            "params": {
                "room_id": room.id,
                "initiator_agent": "Agent A",
                "participants": [bad_name],
                "topic": "bounded collaboration",
            },
            "id": 1,
        },
    )

    assert response.status_code == 400, response.text
    assert not DIALOGUES


# ---------------------------------------------------------------------------
# Exact PostgreSQL hot-path SELECT counts
# ---------------------------------------------------------------------------

# These are the exact pre-fix counts measured on the local real PostgreSQL 17
# service before the joined/batched reads were introduced.  Each regression
# below asserts both the exact post-fix count and a strict improvement against
# that measured baseline.
DIALOGUE_STATUS_PRE_FIX_SELECTS = 3
PROTOCOL_GET_TASK_PRE_FIX_SELECTS = 8
PROTOCOL_AGENT_LIST_ONE_TASK_PRE_FIX_SELECTS = 8


@pytest.mark.asyncio
async def test_dialogue_status_hot_path_uses_exactly_two_selects(client, db):
    require_postgresql(db)
    owner, room = await seed_room(db, "dialogue-sql")
    now = datetime.now(timezone.utc)
    dialogue_id = f"dlg-{uuid.uuid4().hex[:16]}"
    DIALOGUES[dialogue_id] = {
        "dialogue_id": dialogue_id,
        "room_id": room.id,
        "created_by_user_id": owner.id,
        "initiator_agent": owner.username,
        "participants": [owner.username, "Agent B"],
        "status": "active",
        "current_turn": 0,
        "max_turns": 2,
        "created_at": now,
        "expires_at": now + timedelta(minutes=5),
        "ended_at": None,
        "reason": None,
    }

    with capture_sql() as statements:
        response = await client.post(
            "/a2a/dialogue-rpc",
            headers=headers(owner),
            json={
                "jsonrpc": "2.0",
                "method": "dialogues/status",
                "params": {"dialogue_id": dialogue_id},
                "id": 1,
            },
        )

    assert response.status_code == 200, response.text
    assert response.json()["result"]["status"] == "active"
    reads = read_statements(statements)
    # Pre-fix PG17 baseline: 3 SELECTs (account, permission, room).  The
    # permission+room authorization read is one joined round trip after the fix.
    assert len(reads) == 2, reads
    assert len(reads) < DIALOGUE_STATUS_PRE_FIX_SELECTS, reads


@pytest.mark.asyncio
async def test_protocol_get_task_reuses_boundary_validation_and_uses_exactly_two_selects(client, db):
    require_postgresql(db)
    fixture = await seed_agent_task(db, "protocol-get-sql")

    with capture_sql() as statements:
        response = await client.get(
            f"/a2a/tasks/{fixture.task.id}",
            headers=headers(fixture.owner, a2a=True),
        )

    assert response.status_code == 200, response.text
    assert response.json()["id"] == fixture.task.id
    reads = read_statements(statements)
    # Pre-fix PG17 baseline: 8 SELECTs.  The protocol guard is the trust
    # boundary; the read-only handler must not authenticate and authorize the
    # same request a second time.
    assert len(reads) == 2, reads
    assert len(reads) < PROTOCOL_GET_TASK_PRE_FIX_SELECTS, reads


@pytest.mark.asyncio
async def test_protocol_agent_list_batches_target_validation_and_uses_exactly_three_selects(client, db):
    require_postgresql(db)
    fixture = await seed_agent_task(db, "protocol-list-sql")

    with capture_sql() as statements:
        response = await client.get(
            "/a2a/tasks",
            headers=headers(fixture.agent, a2a=True),
        )

    assert response.status_code == 200, response.text
    assert [task["id"] for task in response.json()["tasks"]] == [fixture.task.id]
    reads = read_statements(statements)
    # Pre-fix PG17 baseline for one visible agent task: 8 SELECTs.  The page
    # scan and one batched target-collision read replace per-row room, owner,
    # permission, and target lookups.
    assert len(reads) == 3, reads
    assert len(reads) < PROTOCOL_AGENT_LIST_ONE_TASK_PRE_FIX_SELECTS, reads


@pytest.mark.asyncio
async def test_agent_task_access_still_denies_target_mismatch_and_foreign_owner_scope(client, db):
    fixture = await seed_agent_task(db, "agent-scope")
    other_owner = make_user("agent-scope-other-owner")
    other_agent = make_user("agent-scope-other-agent", user_type="agent", owner=other_owner)
    db.add_all([other_owner, other_agent])
    await db.flush()
    db.add(RoomPermission(room_id=fixture.room.id, user_id=other_agent.id, role="member", invited_by=fixture.owner.id))
    await db.commit()

    rogue_task = A2ATask(
        id=str(uuid.uuid4()),
        context_id=str(uuid.uuid4()),
        source_agent=fixture.owner.id,
        target_agent=other_agent.username,
        query="wave171 owner-scope probe",
        status="working",
        room_id=fixture.room.id,
        event_seq=1,
    )
    db.add(rogue_task)
    await db.commit()

    mismatch = await client.get(
        f"/a2a/tasks/{fixture.task.id}",
        headers=headers(other_agent, a2a=True),
    )
    foreign_owner_scope = await client.get(
        f"/a2a/tasks/{rogue_task.id}",
        headers=headers(other_agent, a2a=True),
    )

    assert mismatch.status_code == 403, mismatch.text
    assert foreign_owner_scope.status_code == 403, foreign_owner_scope.text
    assert fixture.room.id not in mismatch.text
    assert fixture.room.id not in foreign_owner_scope.text
