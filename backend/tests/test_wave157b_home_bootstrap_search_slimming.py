"""Wave 157B: boundary hardening and hot-path SQL slimming.

Fixed-seed Hypothesis + real PostgreSQL/Redis regressions. These regressions
were first run against the pre-fix tree and failed there:

* knowledge and message-search pagination accepted lossy integer spellings
  such as ``01``, ``+1``, whitespace-padded text, decimal text, and underscore
  separators;
* knowledge search accepted blank and control-bearing query text;
* room settings and template metadata accepted terminal/Unicode control
  characters even though this metadata is redistributed to room clients;
* the correction-to-rule flow committed a knowledge document before validating
  the settings write that was supposed to accompany it;
* home-summary pending redemptions relied on PostgreSQL's unspecified outer
  row order instead of ordering by their rank; and
* room detail paid separate room-resolution and permission SELECT statements
  on its hot path.
"""

from __future__ import annotations

import unicodedata
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

import pytest
from hypothesis import HealthCheck, given, settings as hyp_settings, strategies as st
from sqlalchemy import Engine, event, select

from app.core.security import create_access_token
from app.models.room import Room
from app.models.room_invite import RoomInvite
from app.models.room_invite_redemption import RoomInviteRedemption
from app.models.room_permission import RoomPermission
from app.models.user import User
from app.knowledge.models import KnowledgeDoc
from app.api.templates import seed_system_templates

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


async def _seed_room(db, *, prefix="w157", transport="hub"):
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


async def _seed_doc(db, room: Room, owner: User, *, title="guide", content="needle body") -> KnowledgeDoc:
    doc = KnowledgeDoc(room_id=room.id, title=title, content=content, author_id=owner.id)
    db.add(doc)
    await db.commit()
    await db.refresh(doc)
    return doc


# ---------------------------------------------------------------------------
# Fixed-seed boundary properties
# ---------------------------------------------------------------------------

@hyp_settings(**HYP)
@given(
    value=st.one_of(st.text(max_size=80), st.integers(), st.booleans(), st.none()),
    allow_newline=st.booleans(),
)
def test_metadata_text_is_clean_property(value, allow_newline):
    from app.core.text import metadata_text_is_clean

    expected = isinstance(value, str) and all(
        ch in {"\u200c", "\u200d"}
        or (allow_newline and ch in {"\t", "\n", "\r"})
        or unicodedata.category(ch) not in {"Cc", "Cf", "Cs", "Zl", "Zp"}
        for ch in value
    )
    assert metadata_text_is_clean(value, allow_newline=allow_newline) == expected


@hyp_settings(**HYP)
@given(value=st.one_of(st.text(max_size=32), st.integers(-100, 100), st.booleans(), st.none()))
def test_canonical_integer_boundary_property(value):
    from app.core.pagination import canonical_integer_boundary, is_canonical_integer_text

    valid = (type(value) is int) or is_canonical_integer_text(value)
    try:
        parsed = canonical_integer_boundary(value)
    except ValueError:
        assert not valid
    else:
        assert valid
        assert parsed == int(value)


# ---------------------------------------------------------------------------
# Knowledge pagination/search boundaries (real PostgreSQL)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
@pytest.mark.parametrize("field", ["limit", "offset"])
@pytest.mark.parametrize("spelling", ["01", "+1", " 1", "1 ", "1.0", "1_0"])
async def test_docs_reject_noncanonical_integer_spellings_before_document_sql(client, db, field, spelling):
    owner, room = await _seed_room(db, prefix="w157dcanon")
    await _seed_doc(db, room, owner)

    with _capture_sql() as statements:
        response = await client.get(
            f"/api/v1/rooms/{room.id}/docs",
            params={field: spelling},
            headers=_headers(owner),
        )

    assert response.status_code == 422, response.text
    document_statements = [statement for statement in statements if "knowledge_docs" in statement.lower()]
    assert document_statements == [], document_statements


@pytest.mark.asyncio
@pytest.mark.parametrize("field", ["limit", "offset"])
async def test_docs_reject_duplicate_integer_parameters_before_document_sql(client, db, field):
    owner, room = await _seed_room(db, prefix="w157ddup")
    await _seed_doc(db, room, owner)

    with _capture_sql() as statements:
        response = await client.get(
            f"/api/v1/rooms/{room.id}/docs",
            params=[(field, "1"), (field, "1")],
            headers=_headers(owner),
        )

    assert response.status_code == 422, response.text
    document_selects = [
        statement for statement in statements
        if "knowledge_docs" in statement.lower() and statement.lstrip().upper().startswith("SELECT")
    ]
    assert document_selects == [], document_selects


@pytest.mark.asyncio
async def test_docs_accept_canonical_integer_spellings(client, db):
    owner, room = await _seed_room(db, prefix="w157dcanok")
    await _seed_doc(db, room, owner)

    response = await client.get(
        f"/api/v1/rooms/{room.id}/docs",
        params={"limit": "1", "offset": "0"},
        headers=_headers(owner),
    )

    assert response.status_code == 200, response.text
    assert response.json()["limit"] == 1
    assert response.json()["offset"] == 0
    assert len(response.json()["docs"]) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("query", ["   ", "bad\u202eterm", "bad\x07term"])
async def test_docs_search_rejects_blank_or_controlled_query_before_document_sql(client, db, query):
    owner, room = await _seed_room(db, prefix="w157dq")
    await _seed_doc(db, room, owner)

    with _capture_sql() as statements:
        response = await client.get(
            f"/api/v1/rooms/{room.id}/docs/search",
            params={"q": query},
            headers=_headers(owner),
        )

    assert response.status_code == 422, response.text
    document_selects = [
        statement for statement in statements
        if "knowledge_docs" in statement.lower() and statement.lstrip().upper().startswith("SELECT")
    ]
    assert document_selects == [], document_selects


@pytest.mark.asyncio
async def test_docs_search_allows_meaningful_joiners(client, db):
    owner, room = await _seed_room(db, prefix="w157dqok")
    await _seed_doc(db, room, owner, content="family 👨\u200d👩\u200d👧 note")

    response = await client.get(
        f"/api/v1/rooms/{room.id}/docs/search",
        params={"q": "👨\u200d👩\u200d👧"},
        headers=_headers(owner),
    )

    assert response.status_code == 200, response.text
    assert len(response.json()["results"]) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "payload",
    [
        {"title": "bad\u200btitle", "content": "safe"},
        {"title": "safe", "content": "safe\x1b[31munsafe"},
    ],
)
async def test_docs_create_rejects_controlled_text_before_insert(client, db, payload):
    owner, room = await _seed_room(db, prefix="w157dtxt")

    with _capture_sql() as statements:
        response = await client.post(
            f"/api/v1/rooms/{room.id}/docs",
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
@pytest.mark.parametrize("field", ["limit", "offset"])
@pytest.mark.parametrize("spelling", ["01", "+1", " 1", "1 ", "1.0", "1_0"])
async def test_message_search_rejects_noncanonical_integer_spellings_before_message_sql(client, db, field, spelling):
    owner, room = await _seed_room(db, prefix="w157scanon")

    with _capture_sql() as statements:
        response = await client.get(
            f"/api/v1/rooms/{room.id}/messages/search",
            params={"q": "needle", field: spelling},
            headers=_headers(owner),
        )

    assert response.status_code == 422, response.text
    message_selects = [
        statement for statement in statements
        if "messages" in statement.lower() and statement.lstrip().upper().startswith("SELECT")
    ]
    assert message_selects == [], message_selects


@pytest.mark.asyncio
@pytest.mark.parametrize("field", ["limit", "offset"])
async def test_message_search_rejects_duplicate_integer_parameters(client, db, field):
    owner, room = await _seed_room(db, prefix="w157sdup")

    response = await client.get(
        f"/api/v1/rooms/{room.id}/messages/search",
        params=[("q", "needle"), (field, "1"), (field, "1")],
        headers=_headers(owner),
    )

    assert response.status_code == 422, response.text


@pytest.mark.asyncio
async def test_message_search_accepts_canonical_integer_spellings(client, db):
    owner, room = await _seed_room(db, prefix="w157scanok")

    response = await client.get(
        f"/api/v1/rooms/{room.id}/messages/search",
        params={"q": "needle", "limit": "1", "offset": "0"},
        headers=_headers(owner),
    )

    assert response.status_code == 200, response.text
    assert response.json()["limit"] == 1
    assert response.json()["offset"] == 0


# ---------------------------------------------------------------------------
# Room settings/template Unicode control boundary (real PostgreSQL)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
@pytest.mark.parametrize(
    "settings",
    [
        {"template_key": "bad\u200btemplate"},
        {"team_config_markdown": "safe\x1b[31m unsafe"},
        {"house_rules": ["safe\u202e unsafe"]},
        {"house_rules": {"notes": ["safe\u202e unsafe"]}},
        {"house_rules": {"corrections": [{"title": "bad\u200btitle", "rule_text": "safe", "author_id": "author"}]}},
        {"house_rules": {"corrections": [{"title": "safe", "rule_text": "bad\ufefftext", "author_id": "author"}]}},
    ],
)
async def test_room_settings_reject_control_characters_without_version_bump(client, db, settings):
    owner, room = await _seed_room(db, prefix="w157setbad")

    response = await client.patch(
        f"/api/v1/rooms/{room.id}/settings",
        json={"settings": settings},
        headers=_headers(owner),
    )

    assert response.status_code == 422, response.text
    await db.refresh(room)
    assert room.settings_json == {}
    assert room.settings_version == 0


@pytest.mark.asyncio
async def test_room_settings_allow_multiline_markdown_and_meaningful_joiners(client, db):
    owner, room = await _seed_room(db, prefix="w157setok")
    settings = {
        "team_config_markdown": "# 团队\n\t缩进 family 👨\u200d👩\u200d👧",
        "house_rules": {"notes": ["第一行\n第二行 👨\u200d👩\u200d👧"]},
    }

    response = await client.patch(
        f"/api/v1/rooms/{room.id}/settings",
        json={"settings": settings},
        headers=_headers(owner),
    )

    assert response.status_code == 200, response.text
    await db.refresh(room)
    assert room.settings_json == settings
    assert room.settings_version == 1


@pytest.mark.asyncio
async def test_template_room_creation_rejects_controlled_markdown_before_insert(client, db):
    owner, _unused_room = await _seed_room(db, prefix="w157tmpl")
    await seed_system_templates(db)
    name = f"wave157 template {uuid.uuid4().hex[:8]}"

    response = await client.post(
        "/api/v1/templates/create-room",
        json={
            "template_key": "code_review",
            "name": name,
            "team_config_markdown": "safe\x07unsafe",
        },
        headers=_headers(owner),
    )

    assert response.status_code == 422, response.text
    created = await db.scalar(select(Room).where(Room.name == name).execution_options(populate_existing=True))
    assert created is None


# ---------------------------------------------------------------------------
# Correction write ordering (real PostgreSQL)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
@pytest.mark.parametrize(
    "payload",
    [
        {"title": "bad\u200btitle", "rule_text": "safe"},
        {"title": "safe", "rule_text": "safe\x07unsafe"},
    ],
)
async def test_correction_rejects_controlled_text_before_document_insert(client, db, payload):
    owner, room = await _seed_room(db, prefix="w157corctl")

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
    docs = (await db.execute(select(KnowledgeDoc).where(KnowledgeDoc.room_id == room.id))).scalars().all()
    assert docs == []


@pytest.mark.asyncio
async def test_correction_settings_validation_is_atomic_with_document_insert(client, db):
    owner, room = await _seed_room(db, prefix="w157corcap")
    room.settings_json = {
        "house_rules": {
            "scopes": {},
            "notes": [],
            "corrections": [
                {"title": f"rule {index}", "rule_text": "valid", "author_id": owner.id}
                for index in range(32)
            ],
        }
    }
    room.settings_version = 1
    await db.commit()

    response = await client.post(
        f"/api/v1/rooms/{room.id}/rules/from-correction",
        json={"title": "one too many", "rule_text": "valid"},
        headers=_headers(owner),
    )

    assert response.status_code == 422, response.text
    docs = (await db.execute(select(KnowledgeDoc).where(KnowledgeDoc.room_id == room.id))).scalars().all()
    assert docs == []
    await db.refresh(room)
    assert len(room.settings_json["house_rules"]["corrections"]) == 32
    assert room.settings_version == 1


@pytest.mark.asyncio
async def test_correction_success_uses_two_write_lock_reads(client, db):
    owner, room = await _seed_room(db, prefix="w157corsql")

    with _capture_sql() as statements:
        response = await client.post(
            f"/api/v1/rooms/{room.id}/rules/from-correction",
            json={"title": "keep secrets out", "rule_text": "never repeat message bodies"},
            headers=_headers(owner),
        )

    assert response.status_code == 200, response.text
    write_lock_reads = [
        statement for statement in statements
        if statement.lstrip().upper().startswith("SELECT") and "room_write_lock" in statement
    ]
    assert len(write_lock_reads) == 2, statements
    assert response.json()["doc_id"] is not None


# ---------------------------------------------------------------------------
# Home-summary ordering contract and room-detail SQL ratchet
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_home_summary_pending_redemptions_have_sql_ordered_rank(client, db):
    owner, room = await _seed_room(db, prefix="w157home", transport="xmtp")
    now = datetime.now(timezone.utc)
    invite = RoomInvite(
        token=f"w157-invite-{uuid.uuid4().hex[:12]}",
        room_id=room.id,
        created_by=owner.id,
        proposed_scopes=[],
        expires_at=now + timedelta(days=1),
        max_uses=20,
        use_count=0,
        requires_approval=True,
        role="member",
    )
    db.add(invite)
    redemptions = []
    for index in range(4):
        applicant = await _user(db, f"w157app{index}-{uuid.uuid4().hex[:6]}")
        redemption = RoomInviteRedemption(
            id=str(uuid.uuid4()),
            token=invite.token,
            kind="human",
            status="pending",
            redeemer_user_id=applicant.id,
            expires_at=invite.expires_at,
            created_at=now,
        )
        redemptions.append(redemption)
        db.add(redemption)
    await db.commit()
    expected_ids = sorted(redemption.id for redemption in redemptions)

    with _capture_sql() as statements:
        response = await client.get("/api/v1/home-summary", headers=_headers(owner))

    assert response.status_code == 200, response.text
    rows = response.json()["room_summaries"][room.id]["pending_redemptions"]
    assert [row["id"] for row in rows] == expected_ids
    redemption_selects = [
        statement for statement in statements
        if "home_pending_redemptions" in statement and statement.lstrip().upper().startswith("SELECT")
    ]
    assert redemption_selects, statements
    outer_tails = [
        statement.upper().split("AS HOME_PENDING_REDEMPTIONS", 1)[1]
        for statement in redemption_selects
        if "AS HOME_PENDING_REDEMPTIONS" in statement.upper()
    ]
    assert outer_tails, redemption_selects
    assert any("ORDER BY" in tail and "ROOM_RANK" in tail for tail in outer_tails), redemption_selects


@pytest.mark.asyncio
@pytest.mark.parametrize("lookup", ["id", "name"])
async def test_room_detail_uses_one_joined_access_read(client, db, lookup):
    owner, room = await _seed_room(db, prefix="w157detail")
    identifier = room.id if lookup == "id" else room.name

    with _capture_sql() as statements:
        response = await client.get(f"/api/v1/rooms/{identifier}", headers=_headers(owner))

    assert response.status_code == 200, response.text
    access_reads = [
        statement for statement in statements
        if statement.lstrip().upper().startswith("SELECT")
        and ("rooms" in statement.lower() or "room_permissions" in statement.lower())
    ]
    assert len(access_reads) == 1, statements
    assert "JOIN" in access_reads[0].upper()
    assert response.json()["room"]["id"] == room.id
