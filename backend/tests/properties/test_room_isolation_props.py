"""Properties for room/member permission boundaries and cross-room isolation.

Historical sources: room authorization hardening in the audit series and
c574de6's member/viewer/owner permission matrix.  Rights are room-scoped: a
role in one room must never become any right in another room.
"""

from __future__ import annotations

import uuid

import pytest
from hypothesis import HealthCheck, given, settings, strategies as st
from properties.db_utils import reset_database

from app.a2a.models import A2ATask
from app.approval.models import Approval
from app.chat.service import save_message
from app.core.security import create_access_token
from app.helper.models import AgentSeat
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User


@pytest.mark.asyncio
@given(
    role_in_first=st.one_of(st.none(), st.sampled_from(("viewer", "member", "owner"))),
    target_index=st.integers(min_value=0, max_value=1),
    endpoint=st.sampled_from(("messages", "docs")),
)
@settings(
    max_examples=12,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
async def test_room_rights_never_leak_across_rooms(client, db, role_in_first, target_index, endpoint):
    await reset_database(db)
    owner = User(
        id=str(uuid.uuid4()),
        username=f"pbt-owner-{uuid.uuid4().hex[:10]}",
        display_name="Owner",
        user_type="human",
    )
    actor = User(
        id=str(uuid.uuid4()),
        username=f"pbt-actor-{uuid.uuid4().hex[:10]}",
        display_name="Actor",
        user_type="human",
    )
    db.add_all([owner, actor])
    await db.flush()
    rooms = []
    for index in range(2):
        room = Room(
            id=str(uuid.uuid4()),
            name=f"pbt isolated {index} {uuid.uuid4().hex[:6]}",
            transport="hub",
            created_by=owner.id,
        )
        db.add(room)
        rooms.append(room)
    await db.flush()
    for room in rooms:
        db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id))
    if role_in_first is not None:
        db.add(RoomPermission(room_id=rooms[0].id, user_id=actor.id, role=role_in_first, invited_by=owner.id))
    await db.commit()

    marker = f"marker-{uuid.uuid4().hex}"
    for room in rooms:
        await save_message(
            db=db,
            room_id=room.id,
            sender_id=owner.id,
            content=marker,
            msg_type="text",
        )

    target = rooms[target_index]
    headers = {"Authorization": f"Bearer {create_access_token(actor.id, actor.user_type)}"}
    response = await client.get(f"/api/v1/rooms/{target.id}/{endpoint}", headers=headers)
    should_have_access = target_index == 0 and role_in_first is not None
    if should_have_access:
        assert response.status_code == 200, response.text
    else:
        assert response.status_code == 403, response.text
        assert marker not in response.text


REMOVAL_READ_ENDPOINTS = (
    "home-summary",
    "bootstrap",
    "workstreams",
    "approvals",
    "tasks",
    "room",
    "permissions",
    "seats",
    "seat-work-states",
    "redemptions",
    "activity",
)


def _read_endpoint_path(room_id: str, endpoint: str) -> str:
    if endpoint == "home-summary":
        return "/api/v1/home-summary"
    if endpoint == "room":
        return f"/api/v1/rooms/{room_id}"
    return f"/api/v1/rooms/{room_id}/{endpoint}"


def _expected_read_status(endpoint: str, role: str | None) -> int:
    if endpoint == "home-summary":
        return 200
    if role is None:
        return 403
    if endpoint in {"room", "bootstrap", "permissions", "seats", "activity", "approvals", "tasks"}:
        return 200
    if endpoint in {"workstreams", "seat-work-states"}:
        return 200 if role in {"owner", "member"} else 403
    if endpoint == "redemptions":
        return 200 if role == "owner" else 403
    raise AssertionError(f"unknown endpoint {endpoint}")


@pytest.mark.asyncio
@given(
    removed_role=st.sampled_from(("owner", "member", "viewer")),
    other_room_role=st.one_of(st.none(), st.sampled_from(("owner", "member", "viewer"))),
    attacker=st.sampled_from(("collaborator", "viewer", "outsider")),
    endpoint_order=st.permutations(REMOVAL_READ_ENDPOINTS),
    other_probe_mask=st.lists(st.booleans(), min_size=len(REMOVAL_READ_ENDPOINTS), max_size=len(REMOVAL_READ_ENDPOINTS)),
)
@settings(
    max_examples=12,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
async def test_removed_member_immediately_loses_cross_route_room_access(
    client,
    db,
    removed_role,
    other_room_role,
    attacker,
    endpoint_order,
    other_probe_mask,
):
    await reset_database(db)
    label = uuid.uuid4().hex[:10]
    users = {}
    for kind in ("owner", "collaborator", "viewer", "outsider", "removed_member"):
        users[kind] = User(
            id=str(uuid.uuid4()),
            username=f"w44-{kind}-{label}-{uuid.uuid4().hex[:6]}",
            display_name=f"w44 {kind} {label}",
            user_type="human",
        )
    db.add_all(users.values())
    await db.flush()

    room_marker = f"W44ROOMSECRET{label}"
    target = Room(
        id=str(uuid.uuid4()),
        name=f"{room_marker} target",
        description=f"metadata {room_marker}",
        transport="hub",
        created_by=users["owner"].id,
    )
    other = Room(
        id=str(uuid.uuid4()),
        name=f"w44 other room {label}",
        transport="hub",
        created_by=users["owner"].id,
    )
    db.add_all([target, other])
    await db.flush()
    db.add_all([
        RoomPermission(room_id=target.id, user_id=users["owner"].id, role="owner", invited_by=users["owner"].id),
        RoomPermission(room_id=other.id, user_id=users["owner"].id, role="owner", invited_by=users["owner"].id),
        RoomPermission(room_id=target.id, user_id=users["collaborator"].id, role="member", invited_by=users["owner"].id),
        RoomPermission(room_id=target.id, user_id=users["viewer"].id, role="viewer", invited_by=users["owner"].id),
        RoomPermission(room_id=target.id, user_id=users["removed_member"].id, role=removed_role, invited_by=users["owner"].id),
    ])
    if other_room_role is not None:
        db.add(RoomPermission(
            room_id=other.id,
            user_id=users["removed_member"].id,
            role=other_room_role,
            invited_by=users["owner"].id,
        ))

    db.add(Approval(
        id=str(uuid.uuid4()),
        room_id=target.id,
        requestor_id=users["owner"].id,
        title=f"approval {room_marker}",
        description="metadata-only fixture",
        status="pending",
    ))
    db.add(A2ATask(
        id=str(uuid.uuid4()),
        context_id=f"w44-context-{label}",
        source_agent="hub",
        target_agent="w44-agent",
        query=f"task query {room_marker}",
        status="completed",
        result={"marker": room_marker},
        room_id=target.id,
    ))
    agent = User(
        id=str(uuid.uuid4()),
        username=f"w44-agent-{label}",
        display_name=f"w44 agent {label}",
        user_type="agent",
        owner_user_id=users["owner"].id,
    )
    db.add(agent)
    await db.flush()
    db.add(AgentSeat(
        id=str(uuid.uuid4()),
        helper_id=None,
        agent_user_id=agent.id,
        room_id=target.id,
        agent_key=f"manual:{uuid.uuid4()}",
        kind="cloud-agent",
        xmtp_address="0x" + uuid.uuid4().hex + uuid.uuid4().hex[:8],
        group_status="added",
        source="invite",
    ))
    await db.commit()

    def headers(user: User) -> dict[str, str]:
        return {"Authorization": f"Bearer {create_access_token(user.id, user.user_type)}"}

    removed_headers = headers(users["removed_member"])
    before_home = await client.get("/api/v1/home-summary", headers=removed_headers)
    assert before_home.status_code == 200, before_home.text
    assert target.id in {room["id"] for room in before_home.json()["rooms"]}
    before_bootstrap = await client.get(f"/api/v1/rooms/{target.id}/bootstrap", headers=removed_headers)
    assert before_bootstrap.status_code == 200, before_bootstrap.text

    blocked_remove = await client.delete(
        f"/api/v1/rooms/{target.id}/members/{users['removed_member'].id}",
        headers=headers(users[attacker]),
    )
    assert blocked_remove.status_code in {403, 404}, blocked_remove.text
    still_member = await client.get(f"/api/v1/rooms/{target.id}/bootstrap", headers=removed_headers)
    assert still_member.status_code == 200, still_member.text

    removed = await client.delete(
        f"/api/v1/rooms/{target.id}/members/{users['removed_member'].id}",
        headers=headers(users["owner"]),
    )
    assert removed.status_code == 200, removed.text

    for endpoint, probe_other in zip(endpoint_order, other_probe_mask):
        response = await client.get(_read_endpoint_path(target.id, endpoint), headers=removed_headers)
        assert response.status_code == _expected_read_status(endpoint, None), (endpoint, response.text)
        assert target.id not in response.text
        assert room_marker not in response.text
        if endpoint == "home-summary":
            assert target.id not in {room["id"] for room in response.json()["rooms"]}
            assert target.id not in response.json()["room_summaries"]

        if probe_other:
            other_response = await client.get(_read_endpoint_path(other.id, endpoint), headers=removed_headers)
            assert other_response.status_code == _expected_read_status(endpoint, other_room_role), (
                endpoint,
                other_room_role,
                other_response.text,
            )
            assert target.id not in other_response.text
            assert room_marker not in other_response.text
            if endpoint == "home-summary":
                visible_other = {room["id"] for room in other_response.json()["rooms"]}
                assert (other.id in visible_other) is (other_room_role is not None)
