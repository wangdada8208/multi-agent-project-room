"""Wave 105B regression and property tests for knowledge/search/events/core boundaries."""

from __future__ import annotations

import uuid
from contextlib import contextmanager

import pytest
from hypothesis import HealthCheck, given, settings as hypothesis_settings, strategies as st
from sqlalchemy import Engine, event

from app.core.security import create_access_token
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User


def _headers(user: User) -> dict[str, str]:
    return {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}


async def _user(db, prefix: str, *, user_type: str = "human") -> User:
    user = User(
        id=str(uuid.uuid4()),
        username=f"{prefix}-{uuid.uuid4().hex[:10]}",
        display_name=f"{prefix} user",
        user_type=user_type,
    )
    db.add(user)
    await db.flush()
    return user


async def _room(db, owner: User, *, transport: str = "hub") -> Room:
    room = Room(
        id=str(uuid.uuid4()),
        name=f"wave105b {uuid.uuid4().hex[:10]}",
        transport=transport,
        created_by=owner.id,
        is_active=True,
    )
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id))
    await db.flush()
    return room


def _activity_event(room_id: str, actor_id: str, actor_kind: str) -> dict:
    return {
        "id": str(uuid.uuid4()),
        "room_id": room_id,
        "actor_kind": actor_kind,
        "actor_id": actor_id,
        "kind": "request_sent",
        "status": "ok",
        "created_at": "2026-11-20T01:00:00.000Z",
    }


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


@pytest.mark.asyncio
@given(existing_first=st.booleans())
@hypothesis_settings(max_examples=4, deadline=None, derandomize=True, database=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
async def test_search_missing_and_foreign_rooms_share_one_no_access_response(client, db, existing_first):
    owner = await _user(db, "w105-search-owner")
    outsider = await _user(db, "w105-search-outsider")
    room = await _room(db, owner)
    await db.commit()

    cases = [("existing", room.id), ("missing", str(uuid.uuid4()))]
    if not existing_first:
        cases.reverse()
    responses = []
    for _label, target in cases:
        responses.append(await client.get(
            f"/api/v1/rooms/{target}/messages/search",
            params={"q": "needle"},
            headers=_headers(outsider),
        ))

    assert [response.status_code for response in responses] == [403, 403]
    assert responses[0].json() == responses[1].json()


@pytest.mark.asyncio
@given(existing_first=st.booleans())
@hypothesis_settings(max_examples=4, deadline=None, derandomize=True, database=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
async def test_agent_activity_missing_and_foreign_rooms_share_one_no_access_response(client, db, existing_first):
    owner = await _user(db, "w105-activity-owner")
    agent = await _user(db, "w105-activity-agent", user_type="agent")
    room = await _room(db, owner)
    await db.commit()

    cases = [room.id, str(uuid.uuid4())]
    if not existing_first:
        cases.reverse()
    responses = []
    for target in cases:
        responses.append(await client.post(
            f"/api/v1/rooms/{target}/activity",
            json={"events": [_activity_event(target, agent.id, "agent")]},
            headers=_headers(agent),
        ))

    assert [response.status_code for response in responses] == [403, 403]
    assert responses[0].json() == responses[1].json()


@pytest.mark.asyncio
@given(existing_first=st.booleans())
@hypothesis_settings(max_examples=4, deadline=None, derandomize=True, database=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
async def test_helper_activity_missing_and_foreign_rooms_share_one_no_access_response(client, db, existing_first):
    room_owner = await _user(db, "w105-helper-room-owner")
    helper_owner = await _user(db, "w105-helper-owner")
    room = await _room(db, room_owner)
    await db.commit()

    code_response = await client.post("/api/v1/helpers/pairing-codes", headers=_headers(helper_owner))
    assert code_response.status_code == 201, code_response.text
    pair_response = await client.post(
        "/api/v1/helpers/pair",
        json={"code": code_response.json()["code"], "device_name": "wave105b", "platform": "linux"},
    )
    assert pair_response.status_code == 200, pair_response.text
    helper_headers = {"Authorization": "Bearer " + pair_response.json()["helper_token"]}

    cases = [room.id, str(uuid.uuid4())]
    if not existing_first:
        cases.reverse()
    responses = []
    for target in cases:
        responses.append(await client.post(
            "/api/v1/helpers/me/activity",
            json={"events": [_activity_event(target, helper_owner.id, "human")]},
            headers=helper_headers,
        ))

    assert [response.status_code for response in responses] == [403, 403]
    assert responses[0].json() == responses[1].json()


@pytest.mark.asyncio
@pytest.mark.parametrize("endpoint", ["tasks", "approvals"])
@given(page=st.integers(min_value=(2**63 - 1) // 200 + 2, max_value=2**63 + 8))
@hypothesis_settings(max_examples=4, deadline=None, derandomize=True, database=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
async def test_room_event_list_page_boundary_values_never_reach_database(client, db, endpoint, page):
    owner = await _user(db, "w105-page-owner")
    room = await _room(db, owner)
    await db.commit()

    with _capture_sql() as statements:
        response = await client.get(
            f"/api/v1/rooms/{room.id}/{endpoint}",
            params={"page": page, "limit": 200},
            headers=_headers(owner),
        )

    assert response.status_code == 422, response.text
    assert not any("OFFSET" in statement.upper() for statement in statements)


@pytest.mark.asyncio
@pytest.mark.parametrize("endpoint", ["tasks", "approvals"])
async def test_room_event_list_page_upper_bound_remains_valid(client, db, endpoint):
    owner = await _user(db, "w105-page-valid-owner")
    room = await _room(db, owner)
    await db.commit()

    response = await client.get(
        f"/api/v1/rooms/{room.id}/{endpoint}",
        params={"page": (2**63 - 1) // 200 + 1, "limit": 200},
        headers=_headers(owner),
    )

    assert response.status_code == 200, response.text


@pytest.mark.asyncio
@given(author_length=st.integers(min_value=37, max_value=128))
@hypothesis_settings(max_examples=6, deadline=None, derandomize=True, database=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
async def test_knowledge_author_id_is_bounded_before_service_write(client, db, author_length):
    owner = await _user(db, "w105-doc-owner")
    room = await _room(db, owner)
    await db.commit()

    with _capture_sql() as statements:
        response = await client.post(
            f"/api/v1/rooms/{room.id}/docs",
            json={"title": "bounded", "content": "body", "author_id": "x" * author_length},
            headers=_headers(owner),
        )

    assert response.status_code == 422, response.text
    assert not any(statement.lstrip().upper().startswith("INSERT") for statement in statements)


@pytest.mark.asyncio
async def test_create_doc_does_not_pay_post_commit_refresh_roundtrip(client, db):
    owner = await _user(db, "w105-doc-write-owner")
    room = await _room(db, owner)
    await db.commit()

    with _capture_sql() as statements:
        response = await client.post(
            f"/api/v1/rooms/{room.id}/docs",
            json={"title": "write path", "content": "body"},
            headers=_headers(owner),
        )

    assert response.status_code == 200, response.text
    assert response.json()["doc"]["id"]
    assert not any(
        statement.lstrip().upper().startswith("SELECT") and "FROM KNOWLEDGE_DOCS" in statement.upper()
        for statement in statements
    ), statements
