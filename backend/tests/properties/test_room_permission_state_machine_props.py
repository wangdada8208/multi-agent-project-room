"""Wave 50A room/member/seat/invite permission state-machine properties.

The oracle is a small Python state machine. Every step drives the real HTTP
API and immediately checks cross-room visibility, owner-only mutations and
safe failure envelopes; no private implementation hook is used as the oracle.
"""

from __future__ import annotations

import json
import uuid

import pytest
from hypothesis import HealthCheck, given, settings, strategies as st
from sqlalchemy import select

from properties.db_utils import reset_database
from app.auth.rate_limit import _attempts, _blocked_until, _flush_redis_state
from app.core.security import create_access_token
from app.helper.models import AgentSeat
from app.models.room_permission import RoomPermission
from app.models.user import User

BASE = "/api/v1/helpers"
ROOMS = "/api/v1/rooms"
ROLES = ("viewer", "member", "owner")


def _headers(user: User) -> dict[str, str]:
    return {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}


def _helper_headers(helper: dict) -> dict[str, str]:
    return {"Authorization": "Bearer " + helper["helper_token"]}


def _address(seed: int) -> str:
    return "0x" + f"{seed:040x}"[-40:]


async def _pair_helper(client, owner: User) -> dict:
    code_response = await client.post(f"{BASE}/pairing-codes", headers=_headers(owner))
    assert code_response.status_code == 201, code_response.text
    paired = await client.post(
        f"{BASE}/pair",
        json={
            "code": code_response.json()["code"],
            "device_name": "wave50a-state-machine",
            "platform": "linux",
        },
    )
    assert paired.status_code == 200, paired.text
    return paired.json()


@pytest.mark.asyncio
@given(data=st.data())
@settings(
    max_examples=4,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
async def test_room_seat_invite_permission_random_sequences_never_leak_or_escalate(client, db, data):
    await reset_database(db)
    _attempts.clear()
    _blocked_until.clear()
    _flush_redis_state()
    label = uuid.uuid4().hex[:8]
    owner = User(username=f"w50sm-owner-{label}", display_name=f"W50 owner {label}", user_type="human")
    people = [owner]
    for index in range(3):
        people.append(User(
            username=f"w50sm-user-{label}-{index}",
            display_name=f"W50 user {label} {index}",
            user_type="human",
        ))
    db.add_all(people)
    await db.commit()
    helper = await _pair_helper(client, owner)
    headers = {user.id: _headers(user) for user in people}
    helper_auth = _helper_headers(helper)

    rooms: dict[str, dict] = {}
    sensitive: set[str] = {owner.display_name}
    seat_sequence = 0

    def model_role(room_id: str, user_id: str) -> str | None:
        return rooms.get(room_id, {}).get("members", {}).get(user_id)

    def assert_safe_error(response) -> None:
        assert response.status_code != 500, response.text
        lowered = response.text.lower()
        assert "traceback" not in lowered
        assert "secret" not in lowered
        assert "private_key" not in lowered
        for value in sensitive:
            assert value not in response.text

    async def probe(room_id: str, user: User) -> None:
        role = model_role(room_id, user.id)
        room = rooms[room_id]
        list_response = await client.get("/api/v1/rooms", headers=headers[user.id])
        assert list_response.status_code == 200, list_response.text
        visible_ids = {row["id"] for row in list_response.json()["rooms"]}
        assert (room_id in visible_ids) is (role is not None)

        seats_response = await client.get(f"{ROOMS}/{room_id}/seats", headers=headers[user.id])
        activity_response = await client.get(f"{ROOMS}/{room_id}/activity", headers=headers[user.id])
        invites_response = await client.get(f"{ROOMS}/{room_id}/invites", headers=headers[user.id])
        audit_response = await client.get(f"{ROOMS}/{room_id}/audit", headers=headers[user.id])
        assert audit_response.status_code == 404, audit_response.text
        assert_safe_error(audit_response)

        if role is None:
            assert seats_response.status_code == 403, seats_response.text
            assert activity_response.status_code == 403, activity_response.text
            assert invites_response.status_code == 403, invites_response.text
            assert_safe_error(seats_response)
            assert_safe_error(activity_response)
            assert_safe_error(invites_response)
            return

        assert seats_response.status_code == 200, seats_response.text
        assert activity_response.status_code == 200, activity_response.text
        assert invites_response.status_code == (200 if role == "owner" else 403), invites_response.text
        rows = seats_response.json()
        assert len({row["seat_id"] for row in rows}) == len(rows)
        for row in rows:
            seat = room["seats"].get(row["seat_id"])
            assert seat is not None
            if seat["live"]:
                assert row["group_status"] in {"pending", "added"}
            else:
                assert row["group_status"] == "removed"
        if role != "owner":
            assert_safe_error(invites_response)
        else:
            visible_tokens = {row["token"] for row in invites_response.json()["invites"]}
            assert visible_tokens == set(room["invites"])

    async def create_room() -> str:
        marker = f"W50ROOM{label}{len(rooms)}"
        sensitive.add(marker)
        response = await client.post(
            "/api/v1/rooms",
            headers=headers[owner.id],
            json={"name": f"{marker} room", "description": "metadata"},
        )
        assert response.status_code == 200, response.text
        room_id = response.json()["room"]["id"]
        rooms[room_id] = {"members": {owner.id: "owner"}, "seats": {}, "invites": {}}
        return room_id

    first_room = await create_room()

    async def assert_member_cutoff(room_id: str, user: User) -> None:
        assert model_role(room_id, user.id) is None
        for suffix in ("seats", "activity", "invites"):
            response = await client.get(f"{ROOMS}/{room_id}/{suffix}", headers=headers[user.id])
            assert response.status_code == 403, (suffix, response.text)
            assert_safe_error(response)
        room_list = await client.get("/api/v1/rooms", headers=headers[user.id])
        assert room_id not in {row["id"] for row in room_list.json()["rooms"]}

    async def assert_agent_cutoff(room_id: str, seat: dict) -> None:
        token = seat.get("agent_token")
        if token:
            agent_auth = {"Authorization": "Bearer " + token}
            peers = await client.get(f"{ROOMS}/{room_id}/seat-peers", headers=agent_auth)
            activity = await client.get(f"{ROOMS}/{room_id}/activity", headers=agent_auth)
            assert peers.status_code == 403, peers.text
            assert activity.status_code == 403, activity.text
            assert_safe_error(peers)
            assert_safe_error(activity)
        permission = (await db.execute(select(RoomPermission).where(
            RoomPermission.room_id == room_id,
            RoomPermission.user_id == seat["agent_user_id"],
        ))).scalar_one_or_none()
        live_elsewhere = (await db.execute(select(AgentSeat).where(
            AgentSeat.room_id == room_id,
            AgentSeat.agent_user_id == seat["agent_user_id"],
            AgentSeat.removed_at.is_(None),
        ))).scalars().first()
        if live_elsewhere is None:
            assert permission is None

    operation_names = (
        "create_room", "grant_role", "revoke_member", "register_seat", "remove_seat",
        "create_invite", "revoke_invite", "probe", "boundary_probe",
    )
    for step in range(12):
        operation = data.draw(st.sampled_from(operation_names), label=f"operation {step}")
        room_ids = list(rooms)
        room_id = room_ids[data.draw(st.integers(min_value=0, max_value=len(room_ids) - 1), label="room index")]
        actor = people[data.draw(st.integers(min_value=0, max_value=len(people) - 1), label="actor index")]

        if operation == "create_room":
            await create_room()
            continue

        room = rooms[room_id]
        if operation == "grant_role":
            target = people[data.draw(st.integers(min_value=1, max_value=len(people) - 1), label="target user")]
            role = data.draw(st.sampled_from(ROLES), label="role")
            existing = model_role(room_id, target.id)
            path = f"{ROOMS}/{room_id}/invite" if existing is None else f"{ROOMS}/{room_id}/role"
            body = {"username": target.username, "role": role} if existing is None else {"user_id": target.id, "role": role}
            response = await client.post(path, headers=headers[actor.id], json=body) if existing is None else await client.put(path, headers=headers[actor.id], json=body)
            if model_role(room_id, actor.id) == "owner":
                assert response.status_code == 200, response.text
                room["members"][target.id] = role
            else:
                assert response.status_code == 403, response.text
                assert_safe_error(response)

        elif operation == "revoke_member":
            targets = [user_id for user_id, role in room["members"].items() if role != "owner" and user_id != owner.id]
            if not targets:
                continue
            target_id = targets[data.draw(st.integers(min_value=0, max_value=len(targets) - 1), label="member index")]
            target = next(user for user in people if user.id == target_id)
            response = await client.delete(f"{ROOMS}/{room_id}/members/{target_id}", headers=headers[actor.id])
            if model_role(room_id, actor.id) == "owner":
                assert response.status_code == 200, response.text
                del room["members"][target_id]
                await assert_member_cutoff(room_id, target)
            else:
                assert response.status_code == 403, response.text
                assert_safe_error(response)

        elif operation == "register_seat":
            seat_sequence += 1
            xmtp_address = _address(seat_sequence)
            sensitive.add(xmtp_address)
            response = await client.post(
                f"{BASE}/me/seats",
                headers=helper_auth,
                json={
                    "via": "local",
                    "room_id": room_id,
                    "agent_key": f"w50seat{seat_sequence}",
                    "kind": "codex",
                    "display_name": f"W50 seat {seat_sequence}",
                    "xmtp_address": xmtp_address,
                },
            )
            assert response.status_code == 201, response.text
            grant = response.json()
            room["seats"][grant["seat_id"]] = {
                "live": True,
                "agent_user_id": grant["agent_user_id"],
                "agent_token": grant["agent_token"],
                "xmtp_address": xmtp_address,
            }

        elif operation == "remove_seat":
            live_ids = [seat_id for seat_id, seat in room["seats"].items() if seat["live"]]
            if not live_ids:
                continue
            seat_id = live_ids[data.draw(st.integers(min_value=0, max_value=len(live_ids) - 1), label="seat index")]
            response = await client.delete(f"{ROOMS}/{room_id}/seats/{seat_id}", headers=headers[actor.id])
            seat = room["seats"][seat_id]
            if model_role(room_id, actor.id) == "owner":
                assert response.status_code == 204, response.text
                seat["live"] = False
                await assert_agent_cutoff(room_id, seat)
                rows = (await client.get(f"{ROOMS}/{room_id}/seats", headers=headers[owner.id])).json()
                assert sum(1 for row in rows if row["seat_id"] == seat_id) == 1
                assert [row for row in rows if row["seat_id"] == seat_id][0]["group_status"] == "removed"
            else:
                assert response.status_code == 403, response.text
                assert_safe_error(response)
                assert seat["live"] is True

        elif operation == "create_invite":
            response = await client.post(
                f"{ROOMS}/{room_id}/invites",
                headers=headers[actor.id],
                json={"proposed_scopes": ["calendar.read"], "max_uses": 3, "requires_approval": True, "role": "member"},
            )
            if model_role(room_id, actor.id) == "owner":
                assert response.status_code == 200, response.text
                token = response.json()["invite"]["token"]
                room["invites"][token] = "open"
                sensitive.add(token)
            else:
                assert response.status_code == 403, response.text
                assert_safe_error(response)

        elif operation == "revoke_invite":
            open_tokens = [token for token, state in room["invites"].items() if state == "open"]
            if not open_tokens:
                continue
            token = open_tokens[data.draw(st.integers(min_value=0, max_value=len(open_tokens) - 1), label="invite index")]
            response = await client.delete(f"{ROOMS}/{room_id}/invites/{token}", headers=headers[actor.id])
            if model_role(room_id, actor.id) == "owner":
                assert response.status_code == 200, response.text
                room["invites"][token] = "revoked"
            else:
                assert response.status_code == 403, response.text
                assert_safe_error(response)
                assert room["invites"][token] == "open"

        elif operation == "probe":
            probe_user = people[data.draw(st.integers(min_value=0, max_value=len(people) - 1), label="probe user")]
            await probe(room_id, probe_user)

        else:
            bad_room = data.draw(st.one_of(
                st.just(""),
                st.just("not-a-room"),
                st.just("../" + first_room),
                st.text(alphabet=st.characters(min_codepoint=32, max_codepoint=126), max_size=180),
            ), label="malformed room id")
            malformed = await client.get(f"{ROOMS}/{bad_room}/seats", headers=headers[owner.id])
            assert malformed.status_code < 500, malformed.text
            assert_safe_error(malformed)
            bad_invite = await client.delete(
                f"{ROOMS}/{room_id}/invites/{data.draw(st.text(alphabet=st.characters(min_codepoint=32, max_codepoint=126), max_size=160), label='bad invite token')}",
                headers=headers[owner.id],
            )
            assert bad_invite.status_code < 500, bad_invite.text
            assert_safe_error(bad_invite)


    assert rooms
    assert json.dumps({"rooms": sorted(rooms)}, sort_keys=True)
