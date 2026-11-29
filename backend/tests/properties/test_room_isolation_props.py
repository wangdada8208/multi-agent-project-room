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

from app.chat.service import save_message
from app.core.security import create_access_token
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
