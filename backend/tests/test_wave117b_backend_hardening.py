"""Wave 117B regression tests for rooms/agents/approvals/uploads boundaries."""

from __future__ import annotations

import asyncio
import uuid
from types import SimpleNamespace

import pytest
from hypothesis import HealthCheck, given, settings as hypothesis_settings, strategies as st
from sqlalchemy import func, select, text

from conftest import test_session as make_test_session

from app.agent.identity import comparison_identity
from app.agent.service import authorize_agent_registration
from app.approval import service as approval_service
from app.approval.models import ActionGrant, Approval
from app.approval.service import compute_params_hash
from app.core.security import create_access_token
from app.models.agent_card import AgentCardRecord
from app.files.models import RoomFile
from app.files import routes as file_routes
from app.files.storage import stored_name_from_temp, temp_name_for
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User
from app.permissions.service import PermissionDenied, ensure_room_role


def _headers(user: User) -> dict[str, str]:
    return {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}


def _user(label: str, *, user_type: str = "human") -> User:
    return User(
        id=str(uuid.uuid4()),
        username=f"w117b-{label}-{uuid.uuid4().hex[:10]}",
        display_name=f"wave117b {label}",
        user_type=user_type,
    )


async def _seed_room(db, label: str, *, transport: str = "hub") -> SimpleNamespace:
    owner = _user(f"{label}-owner")
    other_owner = _user(f"{label}-other-owner")
    member = _user(f"{label}-member")
    db.add_all([owner, other_owner, member])
    await db.flush()
    room = Room(
        id=str(uuid.uuid4()),
        name=f"wave117b {label}",
        transport=transport,
        created_by=owner.id,
        is_active=True,
    )
    db.add(room)
    await db.flush()
    owner_perm = RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id)
    db.add_all([
        owner_perm,
        RoomPermission(room_id=room.id, user_id=other_owner.id, role="owner", invited_by=owner.id),
        RoomPermission(room_id=room.id, user_id=member.id, role="member", invited_by=owner.id),
    ])
    await db.commit()
    return SimpleNamespace(
        owner=owner,
        other_owner=other_owner,
        member=member,
        room=room,
        owner_perm=owner_perm,
    )


async def _delete_permission_in_new_session(permission_id: str) -> None:
    async with make_test_session() as session:
        permission = await session.get(RoomPermission, permission_id)
        assert permission is not None
        await session.delete(permission)
        await session.commit()


async def _assert_permission_delete_blocks_room_write(
    client,
    db,
    fixture: SimpleNamespace,
    method: str,
    url: str,
    json_body: dict,
) -> None:
    """Hold an uncommitted permission delete and prove the write re-serializes.

    SQLite cannot take PostgreSQL row locks; there the already-revoked boundary
    still must reject. PostgreSQL gets the deterministic race: the writer either
    waits for the permission row lock and then sees the committed delete, or it
    improperly uses the stale pre-lock authorization and completes early.
    """
    permission_id = fixture.owner_perm.id
    if db.get_bind().dialect.name != "postgresql":
        await _delete_permission_in_new_session(permission_id)
        response = await getattr(client, method)(url, headers=_headers(fixture.owner), json=json_body)
        assert response.status_code == 403, response.text
        return

    lock_session = make_test_session()
    task = None
    try:
        await lock_session.begin()
        locked_permission = await lock_session.get(
            RoomPermission, permission_id, with_for_update=True
        )
        assert locked_permission is not None
        await lock_session.delete(locked_permission)
        await lock_session.flush()

        request = getattr(client, method)
        task = asyncio.create_task(
            request(url, headers=_headers(fixture.owner), json=json_body)
        )
        observed_wait = False
        for _ in range(150):
            if task.done():
                response = task.result()
                raise AssertionError(
                    "room write completed on stale authorization while its "
                    f"permission row was locked: HTTP {response.status_code} {response.text}"
                )
            waiting = await lock_session.scalar(
                text("SELECT count(*) FROM pg_locks WHERE NOT granted")
            )
            if waiting:
                observed_wait = True
                break
            await asyncio.sleep(0.02)
        if not observed_wait:
            raise AssertionError("room write did not wait for the member-permission row lock")
        await lock_session.commit()
        response = await asyncio.wait_for(task, 4)
        assert response.status_code == 403, response.text
    finally:
        if lock_session.in_transaction():
            await lock_session.rollback()
        await lock_session.close()
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


@pytest.mark.asyncio
@pytest.mark.parametrize("write_kind", ["settings", "xmtp-binding"])
async def test_room_write_revalidates_owner_permission_at_serialization_point(
    client, db, write_kind
):
    fixture = await _seed_room(db, f"room-write-{write_kind}", transport="xmtp")
    if write_kind == "settings":
        url = f"/api/v1/rooms/{fixture.room.id}/settings"
        payload = {"settings": {"template_key": "code_review"}}
    else:
        url = f"/api/v1/rooms/{fixture.room.id}/xmtp-binding"
        payload = {"xmtp_group_id": f"wave117b-group-{uuid.uuid4().hex[:12]}"}

    await _assert_permission_delete_blocks_room_write(
        client, db, fixture, "patch" if write_kind == "settings" else "post", url, payload
    )

    await db.refresh(fixture.room)
    assert fixture.room.settings_version == 0
    assert fixture.room.xmtp_group_id is None


@pytest.mark.asyncio
@given(write_kind=st.sampled_from(["settings", "xmtp-binding"]))
@hypothesis_settings(
    max_examples=4,
    derandomize=True,
    database=None,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
async def test_room_write_revocation_property_cannot_complete_on_stale_owner_seat(
    client, db, write_kind
):
    fixture = await _seed_room(db, f"room-property-{write_kind}", transport="xmtp")
    if write_kind == "settings":
        method = "patch"
        url = f"/api/v1/rooms/{fixture.room.id}/settings"
        payload = {"settings": {"template_key": "code_review"}}
    else:
        method = "post"
        url = f"/api/v1/rooms/{fixture.room.id}/xmtp-binding"
        payload = {"xmtp_group_id": f"wave117b-prop-{uuid.uuid4().hex[:12]}"}

    await _assert_permission_delete_blocks_room_write(
        client, db, fixture, method, url, payload
    )

    await db.refresh(fixture.room)
    assert fixture.room.settings_version == 0
    assert fixture.room.xmtp_group_id is None


async def _run_upload_membership_revocation_case(
    client,
    db,
    payload: bytes,
    *,
    revoke_during_stream: bool,
) -> None:
    fixture = await _seed_room(db, f"upload-case-{uuid.uuid4().hex[:8]}", transport="hub")
    uploader = fixture.member
    uploader_perm = (await db.execute(
        select(RoomPermission).where(
            RoomPermission.room_id == fixture.room.id,
            RoomPermission.user_id == uploader.id,
        )
    )).scalar_one()

    boundary = f"wave117b-{uuid.uuid4().hex}"
    opening = (
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="file"; filename="race.txt"\r\n'
        "Content-Type: application/octet-stream\r\n\r\n"
    ).encode()
    closing = f"\r\n--{boundary}--\r\n".encode()

    async def revoke_permission() -> None:
        async with make_test_session() as session:
            permission = await session.get(RoomPermission, uploader_perm.id)
            assert permission is not None
            await session.delete(permission)
            await session.commit()

    race_mid_stream = (
        revoke_during_stream and db.get_bind().dialect.name == "postgresql"
    )
    revoked = False
    if race_mid_stream:
        async def multipart_body():
            nonlocal revoked
            yield opening + payload
            await revoke_permission()
            revoked = True
            yield closing
    else:
        await revoke_permission()
        revoked = True

        async def multipart_body():
            yield opening + payload + closing

    headers = {
        **_headers(uploader),
        "content-type": f"multipart/form-data; boundary={boundary}",
    }
    response = await client.post(
        f"/api/v1/rooms/{fixture.room.id}/files/upload",
        headers=headers,
        content=multipart_body(),
    )

    assert revoked is True
    assert response.status_code == 403, response.text
    rows = (await db.execute(
        select(RoomFile).where(RoomFile.room_id == fixture.room.id)
    )).scalars().all()
    assert rows == []


@pytest.mark.asyncio
async def test_upload_revalidates_membership_after_streaming_before_commit(
    client, db, tmp_path, monkeypatch
):
    monkeypatch.setattr(file_routes, "UPLOAD_DIR", tmp_path)
    await _run_upload_membership_revocation_case(
        client, db, b"head-tail", revoke_during_stream=True
    )
    assert [path for path in tmp_path.rglob("*") if path.is_file()] == []


@pytest.mark.asyncio
@given(
    payload=st.binary(min_size=0, max_size=24),
    revoke_during_stream=st.booleans(),
)
@hypothesis_settings(
    max_examples=4,
    derandomize=True,
    database=None,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
async def test_upload_membership_revocation_property_never_commits_file(
    client, db, tmp_path, monkeypatch, payload, revoke_during_stream
):
    monkeypatch.setattr(file_routes, "UPLOAD_DIR", tmp_path)
    await _run_upload_membership_revocation_case(
        client,
        db,
        payload,
        revoke_during_stream=revoke_during_stream,
    )
    assert [path for path in tmp_path.rglob("*") if path.is_file()] == []


async def _run_agent_registration_lock_case(
    client,
    db,
    *,
    key_share: bool,
    capability: str,
) -> None:
    agent = _user(f"registry-case-{uuid.uuid4().hex[:8]}", user_type="agent")
    db.add(agent)
    await db.commit()
    payload = {
        "name": agent.username,
        "url": f"local://{agent.username}",
        "capabilities": [capability],
        "skills": [{"id": capability}],
    }

    if db.get_bind().dialect.name != "postgresql":
        response = await client.post(
            "/api/v1/agents/register", headers=_headers(agent), json=payload
        )
        assert response.status_code == 200, response.text
        return

    lock_session = make_test_session()
    task = None
    try:
        await lock_session.begin()
        lock_query = select(User.id).where(User.id == agent.id)
        lock_query = (
            lock_query.with_for_update(key_share=True)
            if key_share
            else lock_query.with_for_update()
        )
        locked = await lock_session.execute(lock_query)
        assert locked.scalar_one() == agent.id
        task = asyncio.create_task(
            client.post("/api/v1/agents/register", headers=_headers(agent), json=payload)
        )
        observed_wait = False
        for _ in range(150):
            if task.done():
                response = task.result()
                raise AssertionError(
                    "agent registration completed without the account serialization "
                    f"lock: HTTP {response.status_code} {response.text}"
                )
            waiting = await lock_session.scalar(
                text("SELECT count(*) FROM pg_locks WHERE NOT granted")
            )
            if waiting:
                observed_wait = True
                break
            await asyncio.sleep(0.02)
        if not observed_wait:
            raise AssertionError("agent registration did not wait for the account row lock")
    finally:
        await lock_session.rollback()
        await lock_session.close()

    response = await asyncio.wait_for(task, 4)
    assert response.status_code == 200, response.text
    count = await db.scalar(
        select(func.count())
        .select_from(AgentCardRecord)
        .where(AgentCardRecord.agent_user_id == agent.id)
    )
    assert count == 1


@pytest.mark.asyncio
async def test_agent_registration_waits_for_agent_account_row_lock(client, db):
    await _run_agent_registration_lock_case(
        client, db, key_share=True, capability="review"
    )


@pytest.mark.asyncio
@given(
    key_share=st.booleans(),
    capability=st.text(alphabet="abcdefgh", min_size=1, max_size=8),
)
@hypothesis_settings(
    max_examples=4,
    derandomize=True,
    database=None,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
async def test_agent_registration_property_serializes_on_account_row(
    client, db, key_share, capability
):
    await _run_agent_registration_lock_case(
        client, db, key_share=key_share, capability=capability
    )


@pytest.mark.asyncio
async def test_agent_registration_authorization_uses_postgresql_row_lock(db):
    agent = _user("registry-lock-shape", user_type="agent")
    db.add(agent)
    await db.commit()
    if db.get_bind().dialect.name != "postgresql":
        canonical = await authorize_agent_registration(db, agent, agent.username)
        assert canonical == agent.username
        return

    from sqlalchemy import event
    from sqlalchemy.engine import Engine

    statements: list[str] = []

    def capture(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    event.listen(Engine, "before_cursor_execute", capture)
    try:
        await authorize_agent_registration(db, agent, agent.username)
    finally:
        event.remove(Engine, "before_cursor_execute", capture)

    user_locks = [
        statement for statement in statements
        if statement.lstrip().upper().startswith("SELECT")
        and "from users" in statement.lower()
        and "FOR UPDATE" in statement.upper()
    ]
    assert user_locks, statements


@pytest.mark.asyncio
async def test_action_grant_insert_crash_rolls_back_approval_terminal_state(db, monkeypatch):
    fixture = await _seed_room(db, "approval-atomicity", transport="hub")
    approval = Approval(
        id=str(uuid.uuid4()),
        room_id=fixture.room.id,
        requestor_id=fixture.member.id,
        title="wave117b atomic approval",
        status="pending",
        approval_meta={
            "scope": "calendar:write",
            "params": {"day": "Wed"},
            "agent_name": "Codex",
        },
    )
    db.add(approval)
    await db.commit()
    approval_id = approval.id

    async def simulated_crash(**kwargs):
        raise RuntimeError("simulated grant insertion crash")

    monkeypatch.setattr(approval_service, "issue_action_grant", simulated_crash)
    with pytest.raises(RuntimeError, match="simulated grant insertion crash"):
        await approval_service.decide_approval(
            db=db,
            approval=approval.id,
            decider_id=fixture.owner.id,
            decision="approved",
            decider_permission=None,
        )
    await db.rollback()

    fresh = await db.get(Approval, approval_id, populate_existing=True)
    grant_count = await db.scalar(
        select(func.count()).select_from(ActionGrant).where(ActionGrant.approval_id == approval_id)
    )
    assert fresh.status == "pending"
    assert grant_count == 0


@pytest.mark.asyncio
@given(
    decision=st.sampled_from(["approved", "rejected"]),
    crash=st.booleans(),
    param_key=st.text(alphabet="abcdefghijklmnopqrstuvwxyz", min_size=1, max_size=8),
    param_value=st.integers(min_value=-1000, max_value=1000),
)
@hypothesis_settings(
    max_examples=6,
    derandomize=True,
    database=None,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
async def test_approval_decision_property_terminal_state_and_grant_are_atomic(
    db, monkeypatch, decision, crash, param_key, param_value
):
    fixture = await _seed_room(
        db, f"approval-property-{uuid.uuid4().hex[:8]}", transport="hub"
    )
    approval = Approval(
        id=str(uuid.uuid4()),
        room_id=fixture.room.id,
        requestor_id=fixture.member.id,
        title="wave117b approval property",
        status="pending",
        approval_meta={
            "scope": "calendar:write",
            "params": {param_key: param_value},
            "agent_name": "Codex",
        },
    )
    db.add(approval)
    await db.commit()
    approval_id = approval.id

    async def simulated_crash(**kwargs):
        raise RuntimeError("simulated grant insertion crash")

    with monkeypatch.context() as patcher:
        if crash:
            patcher.setattr(approval_service, "issue_action_grant", simulated_crash)
        if decision == "approved" and crash:
            with pytest.raises(RuntimeError, match="simulated grant insertion crash"):
                await approval_service.decide_approval(
                    db=db,
                    approval=approval_id,
                    decider_id=fixture.owner.id,
                    decision=decision,
                    decider_permission=None,
                )
            await db.rollback()
        else:
            decided = await approval_service.decide_approval(
                db=db,
                approval=approval_id,
                decider_id=fixture.owner.id,
                decision=decision,
                decider_permission=None,
            )
            assert decided is not None

    fresh = await db.get(Approval, approval_id, populate_existing=True)
    grant_count = await db.scalar(
        select(func.count()).select_from(ActionGrant).where(ActionGrant.approval_id == approval_id)
    )
    if decision == "approved" and crash:
        assert fresh.status == "pending"
        assert grant_count == 0
    elif decision == "approved":
        assert fresh.status == "approved"
        assert grant_count == 1
    else:
        assert fresh.status == "rejected"
        assert grant_count == 0


@given(
    keys=st.lists(
        st.text(alphabet="abcdefghijklmnopqrstuvwxyz", min_size=1, max_size=8),
        min_size=1,
        max_size=8,
        unique=True,
    ),
    values=st.lists(st.integers(min_value=-1000, max_value=1000), min_size=1, max_size=8),
)
@hypothesis_settings(max_examples=20, derandomize=True, database=None, deadline=None)
def test_approval_params_hash_is_independent_of_json_key_order(keys, values):
    values = values[: len(keys)]
    forward = dict(zip(keys, values))
    backward = dict(reversed(list(forward.items())))
    assert compute_params_hash(forward) == compute_params_hash(backward)

@given(
    room_active=st.booleans(),
    role=st.sampled_from(["viewer", "member", "owner", "outsider"]),
    min_role=st.sampled_from(["viewer", "member", "owner"]),
)
@hypothesis_settings(max_examples=12, derandomize=True, database=None, deadline=None)
def test_room_role_boundary_is_fail_closed(room_active, role, min_role):
    hierarchy = {"viewer": 0, "member": 1, "owner": 2}
    room = Room(name="wave117b role property", is_active=room_active)
    permission = RoomPermission(room_id=room.id, user_id="user", role=role)
    should_allow = room_active and role in hierarchy and hierarchy[role] >= hierarchy[min_role]

    try:
        result = ensure_room_role(room, permission, min_role)
    except PermissionDenied:
        assert should_allow is False
    else:
        assert should_allow is True
        assert result is permission


@given(
    stored_name=st.text(
        alphabet="abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-",
        min_size=1,
        max_size=32,
    )
)
@hypothesis_settings(max_examples=12, derandomize=True, database=None, deadline=None)
def test_upload_temporary_name_roundtrips_without_exposing_final_name(stored_name):
    temporary = temp_name_for(stored_name)
    assert temporary.startswith(".tmp-")
    assert stored_name_from_temp(temporary) == stored_name


@given(
    left_part=st.text(alphabet="abcdefgh", min_size=1, max_size=8),
    right_part=st.text(alphabet="abcdefgh", min_size=1, max_size=8),
    first_separator=st.sampled_from(["_", "-", ".", "·", "・"]),
    second_separator=st.sampled_from(["_", "-", ".", "·", "・"]),
)
@hypothesis_settings(max_examples=16, derandomize=True, database=None, deadline=None)
def test_agent_comparison_identity_folds_separator_spellings(
    left_part, right_part, first_separator, second_separator
):
    first = f"{left_part}{first_separator}{right_part}"
    second = f"{left_part.upper()}{second_separator}{right_part.upper()}"
    assert comparison_identity(first) == comparison_identity(second)

