import asyncio
from datetime import datetime, timezone

import pytest

from app.models.room import Room
from app.models.room_permission import RoomPermission


@pytest.mark.asyncio
async def test_room_pages_keep_tied_timestamps_and_skip_inaccessible_rooms(client, db, auth_headers):
    me = (await client.get("/api/v1/auth/me", headers=auth_headers)).json()["user"]
    created_at = datetime(2026, 12, 1, tzinfo=timezone.utc)
    expected_ids = []
    for index in range(107):
        room_id = f"wave57b-{index:04d}"
        db.add(Room(id=room_id, name=room_id, created_at=created_at, is_active=index != 3))
        if index != 7:
            db.add(RoomPermission(room_id=room_id, user_id=me["id"], role="viewer"))
        if index not in (3, 7):
            expected_ids.append(room_id)
    await db.commit()

    for url in ("/api/v1/rooms", "/api/v1/home-summary"):
        first = await client.get(url, headers=auth_headers)
        assert first.status_code == 200, first.text
        first_page = first.json()
        assert [room["id"] for room in first_page["rooms"]] == expected_ids[:100]
        assert first_page["has_more"] is True
        assert first_page["next_cursor"]
        if url.endswith("home-summary"):
            assert set(first_page["room_summaries"]) == set(expected_ids[:100])

        second = await client.get(url, params={"cursor": first_page["next_cursor"]}, headers=auth_headers)
        assert second.status_code == 200, second.text
        second_page = second.json()
        assert [room["id"] for room in second_page["rooms"]] == expected_ids[100:]
        assert second_page["has_more"] is False
        assert second_page["next_cursor"] is None
        if url.endswith("home-summary"):
            assert set(second_page["room_summaries"]) == set(expected_ids[100:])

        invalid = await client.get(url, params={"cursor": "broken!"}, headers=auth_headers)
        assert invalid.status_code == 422


@pytest.mark.asyncio
async def test_concurrent_settings_edits_use_distinct_versions(client, db, auth_headers):
    if db.bind.dialect.name != "postgresql":
        pytest.skip("requires PostgreSQL row locks")
    created = await client.post("/api/v1/rooms", headers=auth_headers, json={"name": "wave57b-settings"})
    assert created.status_code == 200, created.text
    room_id = created.json()["room"]["id"]
    responses = await asyncio.gather(*[
        client.patch(f"/api/v1/rooms/{room_id}/settings", headers=auth_headers,
                     json={"settings": {"template_key": template_key}})
        for template_key in ("first", "second")
    ])

    assert all(response.status_code == 200 for response in responses)
    assert sorted(response.json()["settings_version"] for response in responses) == [1, 2]
