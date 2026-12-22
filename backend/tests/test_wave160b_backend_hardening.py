"""Wave 160B: knowledge/repository/gateway/files boundary hardening + SQL slimming.

Fixed-seed Hypothesis + real PostgreSQL/Redis regressions. The initial
regression set was first run against the pre-fix tree and failed there; later
review regressions were added with separate failing proofs and directed mutations:

* file-list and repository-log pagination accepted lossy integer spellings
  such as ``01``, ``+1``, whitespace-padded text, decimal text, and
  underscore-separated digits, and duplicate parameters were accepted;
* knowledge titles consisting only of whitespace, invisible joiners, or
  visually blank Unicode characters were persisted as user-visible titles;
* gateway public metadata could redistribute literal whitespace and invisible
  Unicode control characters inside a URL;
* file list/download paths paid separate room-access and file-row SELECT
  statements, and the readiness probe paid three SQL round trips.
"""

from __future__ import annotations

import asyncio
import time
import unicodedata
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
import redis
from hypothesis import HealthCheck, example, given, settings as hyp_settings, strategies as st
from pydantic import ValidationError
from sqlalchemy import Engine, event
from sqlalchemy.exc import OperationalError

from conftest import engine as test_engine

from app.auth import redis_settings
from app.core import database as core_database
from app.core.security import create_access_token
from app.files import routes as files_routes
from app.files.models import RoomFile
from app.gateway import routes as gateway_routes
from app.gateway.routes import _safe_public_url
from app.knowledge.routes import CreateDocRequest
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User

HYP = dict(
    derandomize=True,
    database=None,
    deadline=None,
    max_examples=60,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)

_VISUALLY_BLANK_CHARS = {"\u115f", "\u1160", "\u2800", "\u3164", "\uffa0"}
_URL_FORBIDDEN_CATEGORIES = {"Cc", "Cf", "Cs", "Zl", "Zp"}


def _is_invisible_unicode_modifier(ch: str) -> bool:
    cp = ord(ch)
    return (
        cp == 0x034F
        or 0x17B4 <= cp <= 0x17B5
        or 0x180B <= cp <= 0x180D
        or cp == 0x180F
        or 0xFE00 <= cp <= 0xFE0F
        or 0xE0100 <= cp <= 0xE01EF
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


@contextmanager
def _capture_room_file_loads():
    loaded: list[str] = []

    def capture(record, _context):
        loaded.append(record.id)

    event.listen(RoomFile, "load", capture)
    try:
        yield loaded
    finally:
        event.remove(RoomFile, "load", capture)


def _headers(user: User) -> dict[str, str]:
    return {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}


async def _user(db, username: str, *, user_type: str = "human") -> User:
    user = User(
        id=str(uuid.uuid4()),
        username=username,
        display_name=username,
        user_type=user_type,
        is_active=True,
    )
    db.add(user)
    await db.flush()
    return user


async def _seed_room(db, *, prefix="w160", transport="hub"):
    suffix = uuid.uuid4().hex[:8]
    owner = await _user(db, f"{prefix}o-{suffix}")
    room = Room(
        id=str(uuid.uuid4()),
        name=f"{prefix} room {suffix}",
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


async def _seed_files(db, room: Room, owner: User, count: int = 3) -> list[RoomFile]:
    records = []
    for index in range(count):
        record = RoomFile(
            room_id=room.id,
            filename=f"note-{index}.txt",
            stored_name=f"{uuid.uuid4().hex}_note-{index}.txt",
            size=4 + index,
            uploaded_by=owner.username,
        )
        db.add(record)
        records.append(record)
    await db.commit()
    return records


def _select_statements(statements: list[str]) -> list[str]:
    return [statement for statement in statements if statement.lstrip().upper().startswith("SELECT")]


def _room_or_file_selects(statements: list[str]) -> list[str]:
    return [
        statement for statement in _select_statements(statements)
        if "rooms" in statement.lower() or "room_permissions" in statement.lower() or "room_files" in statement.lower()
    ]


# ---------------------------------------------------------------------------
# Fixed-seed boundary properties
# ---------------------------------------------------------------------------


def _doc_title_oracle(value: object) -> bool:
    if not isinstance(value, str) or not 1 <= len(value) <= 256:
        return False
    clean = all(
        ch in {"\u200c", "\u200d"}
        or unicodedata.category(ch) not in {"Cc", "Cf", "Cs", "Zl", "Zp"}
        for ch in value
    )
    visible = any(
        ch.isprintable()
        and not ch.isspace()
        and ch not in _VISUALLY_BLANK_CHARS
        and not _is_invisible_unicode_modifier(ch)
        for ch in value
    )
    return clean and visible


@example(value="   ")
@example(value="\u115f\u1160\u3164\uffa0\u2800")
@example(value="\u200d")
@example(value="\ufe0f")
@example(value="\u034f")
@example(value="\u17b4")
@example(value="visible")
@example(value="❤️")
@hyp_settings(**HYP)
@given(value=st.text(max_size=300))
def test_doc_title_visible_text_boundary_property(value):
    expected = _doc_title_oracle(value)
    try:
        parsed = CreateDocRequest.model_validate({"title": value, "content": "body"})
    except ValidationError:
        assert not expected
    else:
        assert expected
        assert parsed.title == value


def _url_text_has_invisible_or_whitespace(value: str) -> bool:
    return any(
        ch.isspace()
        or ch in _VISUALLY_BLANK_CHARS
        or unicodedata.category(ch) in _URL_FORBIDDEN_CATEGORIES
        or _is_invisible_unicode_modifier(ch)
        for ch in value
    )


@example(value="\u202e")
@example(value="\ufe0f")
@example(value="\u034f")
@example(value="\u17b4")
@example(value="\u115f")
@example(value="a b")
@example(value="safe-path")
@hyp_settings(**HYP)
@given(value=st.text(max_size=96))
def test_gateway_public_url_never_emits_invisible_or_whitespace_text_property(value):
    raw = "https://gateway.example/" + value
    stripped = raw.strip()
    output = _safe_public_url(raw)
    if _url_text_has_invisible_or_whitespace(stripped):
        assert output == ""
    else:
        assert not _url_text_has_invisible_or_whitespace(output)


# ---------------------------------------------------------------------------
# Boundary regressions (real PostgreSQL + real Redis)
# ---------------------------------------------------------------------------


def test_wave160b_infrastructure_is_real_postgresql_and_redis():
    assert test_engine.dialect.name == "postgresql"
    client = redis.Redis.from_url(redis_settings.effective_redis_url(), socket_timeout=1, socket_connect_timeout=1)
    try:
        assert client.ping() is True
    finally:
        client.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("field", ["limit", "offset"])
@pytest.mark.parametrize("spelling", ["01", "+1", " 1", "1 ", "1.0", "1_0"])
async def test_files_reject_noncanonical_integer_spellings_before_room_or_file_sql(client, db, field, spelling):
    owner, room = await _seed_room(db, prefix="w160fcanon")
    await _seed_files(db, room, owner)

    with _capture_sql() as statements:
        response = await client.get(
            f"/api/v1/rooms/{room.id}/files",
            params={field: spelling},
            headers=_headers(owner),
        )

    assert response.status_code == 422, response.text
    assert _room_or_file_selects(statements) == [], statements


@pytest.mark.asyncio
@pytest.mark.parametrize("field", ["limit", "offset"])
async def test_files_reject_duplicate_integer_parameters_before_room_or_file_sql(client, db, field):
    owner, room = await _seed_room(db, prefix="w160fdup")
    await _seed_files(db, room, owner)

    with _capture_sql() as statements:
        response = await client.get(
            f"/api/v1/rooms/{room.id}/files",
            params=[(field, "1"), (field, "1")],
            headers=_headers(owner),
        )

    assert response.status_code == 422, response.text
    assert _room_or_file_selects(statements) == [], statements


@pytest.mark.asyncio
async def test_files_accept_canonical_integer_spellings(client, db):
    owner, room = await _seed_room(db, prefix="w160fcanonok")
    await _seed_files(db, room, owner, count=2)

    response = await client.get(
        f"/api/v1/rooms/{room.id}/files",
        params={"limit": "1", "offset": "0"},
        headers=_headers(owner),
    )

    assert response.status_code == 200, response.text
    assert response.json()["limit"] == 1
    assert response.json()["offset"] == 0
    assert len(response.json()["files"]) == 1
    assert response.json()["has_more"] is True


@pytest.mark.asyncio
@pytest.mark.parametrize("spelling", ["01", "+1", " 1", "1 ", "1.0", "1_0"])
async def test_repository_log_rejects_noncanonical_limit_before_repository_resolution(client, db, spelling):
    owner, room = await _seed_room(db, prefix="w160rcanon")

    response = await client.get(
        f"/api/v1/rooms/{room.id}/git/log",
        params={"limit": spelling},
        headers=_headers(owner),
    )

    assert response.status_code == 422, response.text


@pytest.mark.asyncio
async def test_repository_log_rejects_duplicate_limit_before_repository_resolution(client, db):
    owner, room = await _seed_room(db, prefix="w160rdup")

    response = await client.get(
        f"/api/v1/rooms/{room.id}/git/log",
        params=[("limit", "1"), ("limit", "1")],
        headers=_headers(owner),
    )

    assert response.status_code == 422, response.text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "title",
    [
        "   ",
        "\u115f\u1160\u3164\uffa0\u2800",
        "\u200d",
        "\ufe0f",
        "\u034f",
        "\u17b4",
        "\u17b5",
        " \u200c ",
    ],
)
async def test_docs_create_rejects_invisible_or_blank_title_before_insert(client, db, title):
    owner, room = await _seed_room(db, prefix="w160dt")

    with _capture_sql() as statements:
        response = await client.post(
            f"/api/v1/rooms/{room.id}/docs",
            json={"title": title, "content": "visible body"},
            headers=_headers(owner),
        )

    assert response.status_code == 422, response.text
    document_inserts = [
        statement for statement in statements
        if statement.lstrip().upper().startswith("INSERT") and "knowledge_docs" in statement.lower()
    ]
    assert document_inserts == [], document_inserts


@pytest.mark.asyncio
async def test_docs_create_allows_visible_unicode_joiner_title(client, db):
    owner, room = await _seed_room(db, prefix="w160dtok")
    title = "family 👨\u200d👩\u200d👧 guide"

    response = await client.post(
        f"/api/v1/rooms/{room.id}/docs",
        json={"title": title, "content": "visible body"},
        headers=_headers(owner),
    )

    assert response.status_code == 200, response.text
    assert response.json()["doc"]["title"] == title


@pytest.mark.asyncio
@pytest.mark.parametrize("field", ["title", "rule_text"])
async def test_rule_from_correction_rejects_invisible_text_before_document_insert(client, db, field):
    owner, room = await _seed_room(db, prefix="w160ct")
    payload = {"title": "visible correction", "rule_text": "visible rule"}
    payload[field] = "\u034f"

    with _capture_sql() as statements:
        response = await client.post(
            f"/api/v1/rooms/{room.id}/rules/from-correction",
            json=payload,
            headers=_headers(owner),
        )

    assert response.status_code == 422, response.text
    document_inserts = [
        statement for statement in statements
        if statement.lstrip().upper().startswith("INSERT") and "knowledge_docs" in statement.lower()
    ]
    assert document_inserts == [], document_inserts


@pytest.mark.asyncio
async def test_gateway_health_details_never_redistributes_invisible_url_text(client, monkeypatch):
    bad_url = "https://gateway.example/a\u202eb\u2028"
    monkeypatch.setattr(
        gateway_routes,
        "settings",
        SimpleNamespace(
            a2a_protocol_version=gateway_routes.settings.a2a_protocol_version,
            a2a_public_url=bad_url,
        ),
    )

    response = await client.get("/health/details")

    assert response.status_code == 200, response.text
    assert response.json()["a2a_public_url"] == ""


# ---------------------------------------------------------------------------
# SQL round-trip ratchets (real PostgreSQL)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_file_list_uses_one_joined_access_and_page_read(client, db):
    owner, room = await _seed_room(db, prefix="w160flist")
    records = await _seed_files(db, room, owner, count=3)
    for index, record in enumerate(records):
        record.uploaded_at = datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=index)
    await db.commit()

    with _capture_sql() as statements:
        response = await client.get(
            f"/api/v1/rooms/{room.id}/files",
            params={"limit": "2", "offset": "0"},
            headers=_headers(owner),
        )

    assert response.status_code == 200, response.text
    assert [item["filename"] for item in response.json()["files"]] == ["note-2.txt", "note-1.txt"]
    assert response.json()["has_more"] is True
    selects = _select_statements(statements)
    access_and_file_reads = _room_or_file_selects(statements)
    assert len(selects) == 2, statements
    assert len(access_and_file_reads) == 1, statements
    joined = access_and_file_reads[0].lower()
    assert "rooms" in joined and "room_permissions" in joined and "room_files" in joined
    assert "join" in joined


@pytest.mark.asyncio
async def test_file_download_uses_one_joined_access_and_record_read(client, db, monkeypatch, tmp_path):
    owner, room = await _seed_room(db, prefix="w160fdown")
    records = await _seed_files(db, room, owner, count=1)
    record = records[0]
    monkeypatch.setattr(files_routes, "UPLOAD_DIR", tmp_path)
    room_dir = tmp_path / room.id
    room_dir.mkdir(parents=True)
    payload = b"wave160b bytes"
    (room_dir / record.stored_name).write_bytes(payload)

    with _capture_sql() as statements:
        response = await client.get(
            f"/api/v1/rooms/{room.id}/files/{record.id}/download",
            headers=_headers(owner),
        )

    assert response.status_code == 200, response.text
    assert response.content == payload
    selects = _select_statements(statements)
    access_and_file_reads = _room_or_file_selects(statements)
    assert len(selects) == 2, statements
    assert len(access_and_file_reads) == 1, statements
    joined = access_and_file_reads[0].lower()
    assert "rooms" in joined and "room_permissions" in joined and "room_files" in joined
    assert "join" in joined


@pytest.mark.asyncio
async def test_file_detail_missing_stays_404_after_access_check(client, db):
    owner, room = await _seed_room(db, prefix="w160f404")
    outsider = await _user(db, f"w160foutdl-{uuid.uuid4().hex[:8]}")
    await db.commit()
    missing_id = uuid.uuid4()

    foreign = await client.get(
        f"/api/v1/rooms/{room.id}/files/{missing_id}/download",
        headers=_headers(outsider),
    )
    response = await client.get(
        f"/api/v1/rooms/{room.id}/files/{missing_id}/download",
        headers=_headers(owner),
    )

    assert foreign.status_code == 403, foreign.text
    assert response.status_code == 404, response.text


@pytest.mark.asyncio
async def test_file_download_cross_room_file_stays_404(client, db, monkeypatch, tmp_path):
    owner, room = await _seed_room(db, prefix="w160fxroom")
    other_owner, other_room = await _seed_room(db, prefix="w160fxother")
    records = await _seed_files(db, other_room, other_owner, count=1)
    foreign_record = records[0]
    monkeypatch.setattr(files_routes, "UPLOAD_DIR", tmp_path)
    other_dir = tmp_path / other_room.id
    other_dir.mkdir(parents=True)
    (other_dir / foreign_record.stored_name).write_bytes(b"foreign bytes")

    response = await client.get(
        f"/api/v1/rooms/{room.id}/files/{foreign_record.id}/download",
        headers=_headers(owner),
    )

    assert response.status_code == 404, response.text


@pytest.mark.asyncio
async def test_file_list_out_of_range_and_foreign_access_keep_existing_denials(client, db):
    owner, room = await _seed_room(db, prefix="w160fedge")
    outsider = await _user(db, f"w160fout-{uuid.uuid4().hex[:8]}")
    await db.commit()
    await _seed_files(db, room, owner, count=1)
    empty_owner, empty_room = await _seed_room(db, prefix="w160fempty")

    out_of_range = await client.get(
        f"/api/v1/rooms/{room.id}/files",
        params={"limit": "1", "offset": "99"},
        headers=_headers(owner),
    )
    foreign = await client.get(
        f"/api/v1/rooms/{room.id}/files",
        params={"limit": "1", "offset": "99"},
        headers=_headers(outsider),
    )
    foreign_in_range = await client.get(
        f"/api/v1/rooms/{room.id}/files",
        params={"limit": "1", "offset": "0"},
        headers=_headers(outsider),
    )
    empty = await client.get(
        f"/api/v1/rooms/{empty_room.id}/files",
        headers=_headers(empty_owner),
    )

    assert out_of_range.status_code == 200, out_of_range.text
    assert out_of_range.json()["files"] == []
    assert out_of_range.json()["has_more"] is False
    assert foreign.status_code == 403, foreign.text
    assert foreign_in_range.status_code == 403, foreign_in_range.text
    assert empty.status_code == 200, empty.text
    assert empty.json()["files"] == []
    assert empty.json()["has_more"] is False


@pytest.mark.asyncio
async def test_file_list_empty_and_out_of_range_keep_one_joined_read(client, db):
    owner, room = await _seed_room(db, prefix="w160fsparse")
    empty_owner, empty_room = await _seed_room(db, prefix="w160fsparempty")
    await _seed_files(db, room, owner, count=1)

    with _capture_sql() as out_of_range_statements:
        out_of_range = await client.get(
            f"/api/v1/rooms/{room.id}/files",
            params={"limit": "1", "offset": "99"},
            headers=_headers(owner),
        )
    with _capture_sql() as empty_statements:
        empty = await client.get(
            f"/api/v1/rooms/{empty_room.id}/files",
            headers=_headers(empty_owner),
        )

    assert out_of_range.status_code == 200, out_of_range.text
    assert empty.status_code == 200, empty.text
    for statements in (out_of_range_statements, empty_statements):
        assert len(_select_statements(statements)) == 2, statements
        assert len(_room_or_file_selects(statements)) == 1, statements


@pytest.mark.asyncio
async def test_file_list_denied_query_carries_access_exists_gate(client, db):
    owner, room = await _seed_room(db, prefix="w160fexists")
    outsider = await _user(db, f"w160fexout-{uuid.uuid4().hex[:8]}")
    await db.commit()

    with _capture_sql() as statements:
        response = await client.get(f"/api/v1/rooms/{room.id}/files", headers=_headers(outsider))

    assert response.status_code == 403, response.text
    access_and_file_reads = _room_or_file_selects(statements)
    assert len(access_and_file_reads) == 1, statements
    assert "exists" in access_and_file_reads[0].lower(), access_and_file_reads[0]


@pytest.mark.asyncio
async def test_file_reads_do_not_materialize_file_rows_before_access_denial(client, db):
    owner, room = await _seed_room(db, prefix="w160fpreauth")
    records = await _seed_files(db, room, owner, count=1)
    record = records[0]
    outsider = await _user(db, f"w160fpreout-{uuid.uuid4().hex[:8]}")
    await db.commit()
    xmtp_owner, xmtp_room = await _seed_room(db, prefix="w160fprexmtp", transport="xmtp")
    xmtp_records = await _seed_files(db, xmtp_room, xmtp_owner, count=1)
    xmtp_record = xmtp_records[0]

    with _capture_room_file_loads() as loaded_file_ids:
        foreign_list = await client.get(f"/api/v1/rooms/{room.id}/files", headers=_headers(outsider))
        foreign_download = await client.get(
            f"/api/v1/rooms/{room.id}/files/{record.id}/download",
            headers=_headers(outsider),
        )
        xmtp_list = await client.get(f"/api/v1/rooms/{xmtp_room.id}/files", headers=_headers(xmtp_owner))
        xmtp_download = await client.get(
            f"/api/v1/rooms/{xmtp_room.id}/files/{xmtp_record.id}/download",
            headers=_headers(xmtp_owner),
        )

    assert foreign_list.status_code == 403, foreign_list.text
    assert foreign_download.status_code == 403, foreign_download.text
    assert xmtp_list.status_code == 409, xmtp_list.text
    assert xmtp_download.status_code == 409, xmtp_download.text
    assert loaded_file_ids == [], loaded_file_ids


@pytest.mark.asyncio
async def test_file_list_encrypted_room_stays_conflict(client, db):
    owner, room = await _seed_room(db, prefix="w160fxmtp", transport="xmtp")
    await _seed_files(db, room, owner, count=1)

    response = await client.get(f"/api/v1/rooms/{room.id}/files", headers=_headers(owner))

    assert response.status_code == 409, response.text
    assert response.json()["detail"] == "body_not_on_hub"


@pytest.mark.asyncio
async def test_readiness_initial_probe_timeout_does_not_start_unbounded_fallback(monkeypatch):
    monkeypatch.setattr(core_database, "READINESS_QUERY_TIMEOUT_SECONDS", 0.02, raising=False)

    class Session:
        def __init__(self):
            self.calls = 0

        async def execute(self, _statement):
            self.calls += 1
            await asyncio.sleep(10)

        async def rollback(self):
            pass

    probe_session = Session()
    result = await asyncio.wait_for(
        core_database.check_database_readiness(session=probe_session),
        timeout=0.5,
    )

    assert result["status"] == "not_ready"
    assert result["code"] == "DATABASE_TIMEOUT"
    assert probe_session.calls == 1


@pytest.mark.asyncio
async def test_readiness_revision_fallback_is_bounded(monkeypatch):
    monkeypatch.setattr(core_database, "READINESS_QUERY_TIMEOUT_SECONDS", 0.02, raising=False)

    class Session:
        def __init__(self):
            self.calls = 0

        async def execute(self, _statement):
            self.calls += 1
            if self.calls == 1:
                raise RuntimeError("combined schema probe failed")
            await asyncio.sleep(10)

        async def rollback(self):
            pass

    result = await asyncio.wait_for(
        core_database.check_database_readiness(session=Session()),
        timeout=0.5,
    )

    assert result["status"] == "not_ready"
    assert result["code"] == "DATABASE_TIMEOUT"


@pytest.mark.asyncio
async def test_readiness_revision_timeout_is_not_swallowed_by_sqlite_fallback(monkeypatch):
    monkeypatch.setattr(core_database, "READINESS_QUERY_TIMEOUT_SECONDS", 0.02, raising=False)
    monkeypatch.setattr(
        core_database,
        "engine",
        SimpleNamespace(dialect=SimpleNamespace(name="sqlite")),
    )

    class Result:
        def first(self):
            return (1,)

    class Session:
        def __init__(self):
            self.calls = 0

        async def execute(self, _statement):
            self.calls += 1
            if self.calls == 1:
                raise RuntimeError("combined schema probe failed")
            if self.calls == 2:
                await asyncio.sleep(10)
            return Result()

        async def rollback(self):
            pass

    result = await asyncio.wait_for(
        core_database.check_database_readiness(session=Session()),
        timeout=0.5,
    )

    assert result["status"] == "not_ready"
    assert result["code"] == "DATABASE_TIMEOUT"


@pytest.mark.asyncio
async def test_readiness_fallbacks_share_one_total_time_budget(monkeypatch):
    monkeypatch.setattr(core_database, "READINESS_QUERY_TIMEOUT_SECONDS", 0.2, raising=False)

    class Session:
        def __init__(self):
            self.calls = 0

        async def execute(self, _statement):
            self.calls += 1
            if self.calls == 1:
                raise RuntimeError("combined schema probe failed")
            await asyncio.sleep(10)

        async def rollback(self):
            await asyncio.sleep(0.12)

    started = time.monotonic()
    result = await asyncio.wait_for(
        core_database.check_database_readiness(session=Session()),
        timeout=0.5,
    )
    elapsed = time.monotonic() - started

    assert result["status"] == "not_ready"
    assert result["code"] == "DATABASE_TIMEOUT"
    assert elapsed < 0.28, elapsed


@pytest.mark.asyncio
async def test_readiness_sqlite_malformed_revision_table_is_not_reported_ready(monkeypatch):
    monkeypatch.setattr(core_database, "READINESS_QUERY_TIMEOUT_SECONDS", 0.02, raising=False)
    monkeypatch.setattr(
        core_database,
        "engine",
        SimpleNamespace(dialect=SimpleNamespace(name="sqlite")),
    )

    class Result:
        def first(self):
            return (1,)

    class Session:
        async def execute(self, statement):
            sql = str(statement)
            if "version_num" in sql:
                raise RuntimeError("no such column: version_num")
            return Result()

        async def rollback(self):
            pass

    result = await core_database.check_database_readiness(session=Session())

    assert result["status"] == "not_ready"
    assert result["code"] != "DATABASE_TIMEOUT"
    assert result["reason"] != "Alembic version table not found"


@pytest.mark.asyncio
async def test_readiness_missing_alembic_uses_session_dialect_for_sqlite_fallback(monkeypatch):
    monkeypatch.setattr(core_database.settings, "environment", "production")
    monkeypatch.setattr(core_database, "READINESS_QUERY_TIMEOUT_SECONDS", 0.02, raising=False)

    class Result:
        def first(self):
            return (1,)

    class Session:
        def __init__(self):
            self.calls = 0

        def get_bind(self):
            return SimpleNamespace(dialect=SimpleNamespace(name="sqlite"))

        async def execute(self, _statement):
            self.calls += 1
            if self.calls in {1, 2}:
                raise RuntimeError("no such table: alembic_version")
            return Result()

        async def rollback(self):
            pass

    result = await core_database.check_database_readiness(session=Session())

    assert result["status"] == "ready"


@pytest.mark.asyncio
async def test_readiness_rollback_after_probe_failure_is_bounded(monkeypatch):
    monkeypatch.setattr(core_database, "READINESS_QUERY_TIMEOUT_SECONDS", 0.02, raising=False)

    class Session:
        async def execute(self, _statement):
            raise RuntimeError("combined schema probe failed")

        async def rollback(self):
            await asyncio.sleep(10)

    result = await asyncio.wait_for(
        core_database.check_database_readiness(session=Session()),
        timeout=0.5,
    )

    assert result["status"] == "not_ready"
    assert result["code"] == "DATABASE_TIMEOUT"


@pytest.mark.asyncio
async def test_readiness_connection_failure_is_not_misreported_as_missing_alembic(monkeypatch):
    monkeypatch.setattr(core_database.settings, "environment", "production")
    error = OperationalError("SELECT", {}, Exception("connection refused"))

    class Session:
        def __init__(self):
            self.rollbacks = 0

        async def execute(self, _statement):
            raise error

        async def rollback(self):
            self.rollbacks += 1

    probe_session = Session()
    result = await core_database.check_database_readiness(session=probe_session)

    assert result["status"] == "not_ready"
    assert result["code"] == "DATABASE_CONNECTION_ERROR"
    assert "Alembic version table not found" not in result["reason"]
    assert probe_session.rollbacks >= 1


@pytest.mark.asyncio
async def test_readiness_uses_one_combined_sql_probe(client):
    with _capture_sql() as statements:
        response = await client.get("/ready")

    assert response.status_code == 200, response.text
    selects = _select_statements(statements)
    assert len(selects) == 1, statements
    probe = selects[0].lower()
    assert "alembic_version" in probe
    assert "users" in probe
