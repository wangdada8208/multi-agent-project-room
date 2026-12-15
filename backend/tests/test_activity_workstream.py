"""Behavior and property tests for multi-assistant workstream metadata."""
from __future__ import annotations

import json
import re
import unicodedata
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone

import pytest
from conftest import flush_work_states_for_tests, reset_work_state_circuit_for_tests, reset_workstream_redis_circuit_for_tests
import pytest_asyncio
from hypothesis import given, settings, strategies as st
from pydantic import ValidationError
from sqlalchemy import event, select

from app.a2a.models import A2ATask
from app.activity.models import ActivityEvent
from app.activity import workstream
from app.activity import workstream_storage
from app.activity.workstream_models import _contains_secret_like_text
from app.core.security import create_access_token
from app.core.text import normalize_visible_name
from app.helper import work_state as work_state_store
from app.helper.models import AgentSeat
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User

BASE = "/api/v1/helpers"
ROOMS = "/api/v1/rooms"


def headers(user):
    return {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}


def helper_headers(paired):
    return {"Authorization": f"Bearer {paired['helper_token']}"}


class FakeRedis:
    def __init__(self):
        self.store = {}
        self.mget_calls = 0

    async def ping(self):
        return True

    async def get(self, key):
        return self.store.get(key)

    async def set(self, key, value, ex=None):
        self.store[key] = value
        return True

    @staticmethod
    def _numstr_lt(left, right):
        return left < right if len(left) == len(right) else len(left) < len(right)

    async def eval(self, script, key_count, key, updated_at, serialized, ttl, epoch, seq, fingerprint):
        current = self.store.get(key)
        if current:
            try:
                remote = json.loads(current)
            except json.JSONDecodeError:
                remote = {}
            remote_updated_at = str(remote.get("updated_at", ""))
            remote_epoch = str(remote.get("epoch", "")) if "epoch" in remote else None
            remote_seq = str(remote.get("seq", "")) if "seq" in remote else None
            remote_fingerprint = remote.get("fingerprint")
            candidate_epoch = str(epoch)
            candidate_seq = str(seq)
            if candidate_epoch and candidate_seq and remote_epoch and remote_seq:
                if self._numstr_lt(candidate_epoch, remote_epoch):
                    return 0
                if candidate_epoch == remote_epoch:
                    if self._numstr_lt(candidate_seq, remote_seq):
                        return 0
                    if candidate_seq == remote_seq:
                        return 2 if remote_fingerprint == fingerprint else 0
            elif remote_updated_at and self._numstr_lt(str(updated_at), remote_updated_at):
                return 0
        self.store[key] = serialized
        return 1

    async def mget(self, keys):
        self.mget_calls += 1
        return [self.store.get(key) for key in keys]

    async def delete(self, *keys):
        for key in keys:
            self.store.pop(key, None)

    async def scan_iter(self, match=None, count=500):
        prefix = match[:-1] if match and match.endswith("*") else match
        for key in list(self.store):
            if prefix is None or key.startswith(prefix):
                yield key


@pytest.fixture(autouse=True)
def fake_redis(monkeypatch):
    fake = FakeRedis()
    async def get_fake():
        return fake
    monkeypatch.setattr(work_state_store, "_get_redis_async", get_fake)
    monkeypatch.setattr(workstream, "_get_redis_async", get_fake)
    work_state_store._fallback.clear()
    workstream._fallback.clear()
    reset_work_state_circuit_for_tests()
    reset_workstream_redis_circuit_for_tests()
    yield fake
    work_state_store._fallback.clear()
    workstream._fallback.clear()


@pytest_asyncio.fixture
async def room_owner(db):
    owner = User(username="ws_owner", display_name="Owner", user_type="human")
    db.add(owner)
    await db.commit()
    room = Room(name="workstream room", created_by=owner.id, is_active=True)
    db.add(room)
    await db.commit()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id))
    await db.commit()
    return owner, room


@pytest_asyncio.fixture
async def paired(client, room_owner):
    owner, _room = room_owner
    code = (await client.post(f"{BASE}/pairing-codes", headers=headers(owner))).json()["code"]
    resp = await client.post(f"{BASE}/pair", json={"code": code, "device_name": "dev", "platform": "linux"})
    assert resp.status_code == 200, resp.text
    return resp.json()


async def make_seat(client, paired, room_id, address, agent_key="codex"):
    resp = await client.post(
        f"{BASE}/me/seats", headers=helper_headers(paired),
        json={"via": "local", "room_id": room_id, "agent_key": agent_key, "kind": "codex", "display_name": "Codex", "xmtp_address": address},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def heartbeat(seat_id, state="working", phase="editing", action="整理实现", step="运行测试", seq=1, artifact=None):
    return {
        "seat_id": seat_id,
        "work_state": state,
        "phase_code": phase,
        "current_action": action,
        "next_step": step,
        "artifact_ref": artifact,
        "epoch": 7,
        "seq": seq,
    }


@pytest.mark.asyncio
async def test_heartbeat_roundtrip_collapses_and_updates_existing_seat_state(client, db, room_owner, paired):
    owner, room = room_owner
    seat = await make_seat(client, paired, room.id, "0x" + "1" * 40)
    artifact = {"kind": "checklist_item", "id": "item-1", "label": "验收清单条目"}
    for seq in range(1, 6):
        resp = await client.post(
            f"{ROOMS}/{room.id}/workstreams/heartbeat", headers=helper_headers(paired),
            json=heartbeat(seat["seat_id"], seq=seq, artifact=artifact),
        )
        assert resp.status_code == 204, resp.text

    resp = await client.get(f"{ROOMS}/{room.id}/workstreams", headers=headers(owner))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["count"] == 1
    row = body["workstreams"][0]
    assert row["seat_id"] == seat["seat_id"]
    assert row["seat_name"] == "Codex"
    assert row["work_state"] == "working"
    assert row["phase_code"] == "editing"
    assert row["collapsed_heartbeats"] == 5
    assert row["artifact_ref"] == artifact
    assert row["updated_at"] is not None

    old = await client.get(f"{ROOMS}/{room.id}/seat-work-states", headers=headers(owner))
    assert old.status_code == 200
    assert {row["seat_id"]: row["work_state"] for row in old.json()}[seat["seat_id"]] == "working"


@pytest.mark.asyncio
async def test_importance_order_and_review_mapping(client, db, room_owner, paired):
    owner, room = room_owner
    seats = []
    for index, state in enumerate(("idle", "working", "review", "blocked")):
        seats.append(await make_seat(client, paired, room.id, "0x" + str(index + 2) * 40, agent_key=f"agent-{index}"))
    for seq, (seat, state) in enumerate(zip(seats, ("idle", "working", "review", "blocked")), 1):
        body = heartbeat(seat["seat_id"], state=state, phase="idle" if state == "idle" else "testing", seq=seq)
        if state == "blocked":
            body["blocker_hint"] = "等待主人补充输入"
        resp = await client.post(f"{ROOMS}/{room.id}/workstreams/heartbeat", headers=helper_headers(paired), json=body)
        assert resp.status_code == 204, resp.text
    resp = await client.get(f"{ROOMS}/{room.id}/workstreams", headers=headers(owner))
    assert resp.status_code == 200, resp.text
    assert [row["work_state"] for row in resp.json()["workstreams"]] == ["blocked", "review", "working", "idle"]


@pytest.mark.asyncio
async def test_out_of_order_never_overwrites_and_same_order_duplicate_is_idempotent(client, db, room_owner, paired):
    owner, room = room_owner
    seat = await make_seat(client, paired, room.id, "0x" + "3" * 40)
    first = heartbeat(seat["seat_id"], state="working", seq=5)
    assert (await client.post(f"{ROOMS}/{room.id}/workstreams/heartbeat", headers=helper_headers(paired), json=first)).status_code == 204
    assert (await client.post(f"{ROOMS}/{room.id}/workstreams/heartbeat", headers=helper_headers(paired), json=first)).status_code == 204
    stale = heartbeat(seat["seat_id"], state="blocked", phase="blocked_input", action="等待输入", step="请主人补充", seq=4)
    stale["blocker_hint"] = "缺少输入"
    resp = await client.post(f"{ROOMS}/{room.id}/workstreams/heartbeat", headers=helper_headers(paired), json=stale)
    assert resp.status_code == 409
    conflict = dict(first, current_action="改了动作")
    resp = await client.post(f"{ROOMS}/{room.id}/workstreams/heartbeat", headers=helper_headers(paired), json=conflict)
    assert resp.status_code == 409
    got = await client.get(f"{ROOMS}/{room.id}/workstreams", headers=headers(owner))
    row = got.json()["workstreams"][0]
    assert row["work_state"] == "working"
    assert row["current_action"] == "整理实现"
    assert row["collapsed_heartbeats"] == 1


@pytest.mark.asyncio
async def test_zero_plaintext_boundary_rejects_extra_secret_and_long_text(client, db, room_owner, paired, caplog):
    _owner, room = room_owner
    seat = await make_seat(client, paired, room.id, "0x" + "4" * 40)
    base = heartbeat(seat["seat_id"])
    secret = "sk-abcdefghijklmnop"
    bad_payloads = [
        dict(base, content=secret),
        dict(base, diff="patch text"),
        dict(base, secret=secret),
        dict(base, current_action="x" * 121),
        dict(base, current_action=f"使用 {secret} 调用"),
        dict(base, artifact_ref={"kind": "link_meta", "id": "link-1", "label": secret}),
    ]
    for payload in bad_payloads:
        resp = await client.post(f"{ROOMS}/{room.id}/workstreams/heartbeat", headers=helper_headers(paired), json=payload)
        assert resp.status_code == 422, resp.text
        assert secret not in resp.text
    assert secret not in caplog.text

    clean = dict(base, current_action="第一行\n第二行")
    resp = await client.post(f"{ROOMS}/{room.id}/workstreams/heartbeat", headers=helper_headers(paired), json=clean)
    assert resp.status_code == 204
    got = await client.get(f"{ROOMS}/{room.id}/workstreams", headers=headers(room_owner[0]))
    assert got.json()["workstreams"][0]["current_action"] == "第一行 第二行"
    assert "\n" not in got.text


@pytest.mark.asyncio
async def test_viewer_outsider_and_foreign_helper_are_isolated(client, db, room_owner, paired):
    owner, room = room_owner
    viewer = User(username="ws_viewer", display_name="Viewer", user_type="human")
    outsider = User(username="ws_outsider", display_name="Outsider", user_type="human")
    db.add_all([viewer, outsider])
    await db.commit()
    db.add(RoomPermission(room_id=room.id, user_id=viewer.id, role="viewer", invited_by=owner.id))
    await db.commit()
    seat = await make_seat(client, paired, room.id, "0x" + "5" * 40)
    assert (await client.post(f"{ROOMS}/{room.id}/workstreams/heartbeat", headers=helper_headers(paired), json=heartbeat(seat["seat_id"]))).status_code == 204

    for user in (viewer, outsider):
        resp = await client.get(f"{ROOMS}/{room.id}/workstreams", headers=headers(user))
        assert resp.status_code == 403
        assert seat["seat_id"] not in resp.text
        assert room.name not in resp.text
    resp = await client.get(f"{ROOMS}/not-a-room/workstreams", headers=headers(owner))
    assert resp.status_code in (403, 404)

    other_owner = User(username="ws_other_owner", display_name="Other", user_type="human")
    db.add(other_owner)
    await db.commit()
    code = (await client.post(f"{BASE}/pairing-codes", headers=headers(other_owner))).json()["code"]
    other_pair = (await client.post(f"{BASE}/pair", json={"code": code, "device_name": "dev2", "platform": "linux"})).json()
    resp = await client.post(f"{ROOMS}/{room.id}/workstreams/heartbeat", headers=helper_headers(other_pair), json=heartbeat(seat["seat_id"]))
    assert resp.status_code in (403, 404)
    assert seat["seat_id"] not in resp.text


@pytest.mark.asyncio
async def test_active_task_is_metadata_only_and_never_echoes_query(client, db, room_owner, paired):
    owner, room = room_owner
    seat = await make_seat(client, paired, room.id, "0x" + "6" * 40)
    seat_row = await db.get(AgentSeat, seat["seat_id"])
    agent = await db.get(User, seat_row.agent_user_id)
    secret = "TASK_QUERY_SECRET_MUST_NOT_LEAK"
    db.add(A2ATask(room_id=room.id, source_agent="owner", target_agent=agent.username, query=secret, status="working"))
    await db.commit()
    assert (await client.post(f"{ROOMS}/{room.id}/workstreams/heartbeat", headers=helper_headers(paired), json=heartbeat(seat["seat_id"]))).status_code == 204
    resp = await client.get(f"{ROOMS}/{room.id}/workstreams", headers=headers(owner))
    assert resp.status_code == 200
    row = resp.json()["workstreams"][0]
    assert row["active_task"]["status"] == "working"
    assert row["active_task"]["title"] is None
    assert secret not in resp.text
    assert "query" not in resp.text
    assert "result" not in resp.text


@contextmanager
def capture_sql(sync_engine):
    statements = []
    def before_cursor_execute(conn, cursor, statement, parameters, context, executemany):
        if statement.strip():
            statements.append(statement)
    event.listen(sync_engine, "before_cursor_execute", before_cursor_execute)
    try:
        yield statements
    finally:
        event.remove(sync_engine, "before_cursor_execute", before_cursor_execute)


async def seed_scale_room(db, count):
    owner = User(username=f"scale_owner_{count}", display_name="Scale Owner", user_type="human")
    db.add(owner)
    await db.commit()
    room = Room(name=f"scale room {count}", created_by=owner.id, is_active=True)
    db.add(room)
    await db.commit()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id))
    for index in range(count):
        agent = User(username=f"scale_{count}_{index}", display_name=f"Agent {index}", user_type="agent")
        db.add(agent)
        await db.flush()
        db.add(RoomPermission(room_id=room.id, user_id=agent.id, role="member", invited_by=owner.id))
        db.add(AgentSeat(helper_id=None, agent_user_id=agent.id, room_id=room.id, agent_key=f"agent-{index}", kind="codex", xmtp_address="0x" + f"{index:040x}", source="invite"))
        db.add(A2ATask(room_id=room.id, source_agent="owner", target_agent=agent.username, query="synthetic plaintext not output", status="working"))
        db.add(ActivityEvent(id=str(uuid.uuid4()), room_id=room.id, actor_kind="agent", actor_id=agent.id, kind="task_updated", status="ok", created_at=datetime.now(timezone.utc)))
    await db.commit()
    return owner, room


@pytest.mark.asyncio
async def test_workstream_get_sql_is_constant_for_1_and_12_seats(client, db):
    from tests.conftest import engine

    owner1, room1 = await seed_scale_room(db, 1)
    with capture_sql(engine.sync_engine) as small:
        resp = await client.get(f"{ROOMS}/{room1.id}/workstreams", headers=headers(owner1))
    assert resp.status_code == 200, resp.text
    assert resp.json()["count"] == 1

    # Re-create through a second session because the fixture session is populated.
    owner12, room12 = await seed_scale_room(db, 12)
    with capture_sql(engine.sync_engine) as large:
        resp = await client.get(f"{ROOMS}/{room12.id}/workstreams", headers=headers(owner12))
    assert resp.status_code == 200, resp.text
    assert resp.json()["count"] == 12
    assert len(small) == len(large), (len(small), len(large), small, large)
    assert len(small) == 3
    print(f"WORKSTREAM_SQL_COUNTS small={len(small)} large={len(large)}")


# ── Hypothesis properties ────────────────────────────────────────────────

safe_text = st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789 中文-", min_size=1, max_size=20).map(lambda s: s.strip() or "工作")
seat_ids = st.from_regex(r"seat-[a-z0-9]{3,8}", fullmatch=True)
_ARTIFACT_LABELS = {
    "checklist_item": "验收清单条目",
    "encrypted_attachment": "加密附件",
    "link_meta": "链接信息",
}
artifact_strategy = st.sampled_from(list(_ARTIFACT_LABELS)).flatmap(
    lambda kind: st.builds(
        workstream.WorkstreamArtifactRef,
        kind=st.just(kind),
        id=st.from_regex(r"art-[a-z0-9]{3,8}", fullmatch=True),
        label=st.just(_ARTIFACT_LABELS[kind]),
    )
)
heartbeat_strategy = st.builds(
    workstream.WorkstreamHeartbeatIn,
    seat_id=seat_ids,
    work_state=st.sampled_from(["working", "blocked", "review", "idle"]),
    phase_code=st.sampled_from(["analyzing", "editing", "testing", "awaiting_review", "blocked_input", "idle"]),
    current_action=safe_text,
    next_step=safe_text,
    blocker_hint=st.none(),
)


@given(st.lists(heartbeat_strategy, min_size=0, max_size=8))
@settings(max_examples=30, deadline=None)
def test_property_output_is_always_importance_ordered(payloads):
    views = []
    for index, payload in enumerate(payloads):
        merged = None
        now = 1_000_000_000 + index * 1000
        merged = workstream.merge_heartbeat(merged, payload, now).record
        views.append(workstream.build_workstream_view(
            seat_id=payload.seat_id,
            seat_name=f"seat {index}",
            base_state=work_state_store.SeatWorkStateRecord("idle", None),
            metadata=merged,
            active_task=None,
            latest_activity_ns=None,
        ))
    ordered = workstream.sort_workstreams(views)
    priority = {"blocked": 0, "review": 1, "working": 2, "idle": 3}
    assert [priority[row.work_state] for row in ordered] == sorted(priority[row.work_state] for row in ordered)


@given(
    seat_ids,
    st.integers(min_value=1, max_value=8),
    st.lists(artifact_strategy, min_size=8, max_size=8),
)
@settings(max_examples=30, deadline=None)
def test_property_repeats_collapse_and_keep_latest_artifact(seat_id, count, artifacts):
    artifacts = artifacts[:count]
    existing = None
    latest = None
    for index in range(count):
        payload = workstream.WorkstreamHeartbeatIn(
            seat_id=seat_id,
            work_state="working",
            phase_code="editing",
            current_action="同一动作",
            next_step="继续",
            artifact_ref=artifacts[index],
        )
        latest = workstream.merge_heartbeat(existing, payload, 1_000_000_000 + index + 1).record
        existing = latest
    assert existing.collapsed_heartbeats == count
    assert existing.artifact_ref == artifacts[-1]
    assert existing.updated_at == 1_000_000_000 + count


@given(
    seat_ids,
    st.integers(min_value=2, max_value=100),
    st.integers(min_value=1, max_value=99),
)
@settings(max_examples=30, deadline=None)
def test_property_older_epoch_seq_never_replaces_newer(seat_id, newer_seq, age):
    newer_seq = max(newer_seq, 2)
    older_seq = max(1, newer_seq - (age % newer_seq) - 1)
    newer = workstream.WorkstreamHeartbeatIn(
        seat_id=seat_id, work_state="working", phase_code="editing", current_action="新动作", next_step="继续", epoch=3, seq=newer_seq,
    )
    stored = workstream.merge_heartbeat(None, newer, 1_000_000_000).record
    older = workstream.WorkstreamHeartbeatIn(
        seat_id=seat_id, work_state="blocked", phase_code="blocked_input", current_action="旧动作", next_step="等待", blocker_hint="旧输入", epoch=3, seq=older_seq,
    )
    if older_seq < newer_seq:
        with pytest.raises(workstream.StaleHeartbeatError):
            workstream.merge_heartbeat(stored, older, 1_000_000_001)
    conflict = workstream.WorkstreamHeartbeatIn(
        seat_id=seat_id, work_state="working", phase_code="editing", current_action="同序号不同动作", next_step="继续", epoch=3, seq=newer_seq,
    )
    with pytest.raises(workstream.StaleHeartbeatError):
        workstream.merge_heartbeat(stored, conflict, 1_000_000_001)
    duplicate = workstream.merge_heartbeat(stored, newer, 1_000_000_002)
    assert duplicate.duplicate is True
    assert duplicate.record == stored


@given(st.text(min_size=0, max_size=180))
@settings(max_examples=40, deadline=None, derandomize=True)
def test_property_text_boundary_never_preserves_controls_or_oversize(raw):
    data = {
        "seat_id": "seat-prop",
        "work_state": "working",
        "phase_code": "editing",
        "current_action": raw,
        "next_step": "继续",
    }
    forbidden = any(
        char in "\u115f\u1160\u2800\u3164\uffa0"
        or (
            char not in "\t\n\r\u200c\u200d"
            and unicodedata.category(char) in {"Cc", "Cf", "Cs", "Zl", "Zp"}
        )
        for char in raw
    )
    if forbidden:
        with pytest.raises(ValidationError):
            workstream.WorkstreamHeartbeatIn.model_validate(data)
        return
    try:
        parsed = workstream.WorkstreamHeartbeatIn.model_validate(data)
    except ValidationError:
        assert len(raw) > 120 or normalize_visible_name(raw) is None or _contains_secret_like_text(normalize_visible_name(raw) or "")
        return
    assert len(parsed.current_action) <= 120
    assert re.search(r"[\x00-\x1f\x7f-\x9f]", parsed.current_action) is None
    assert not _contains_secret_like_text(parsed.current_action)


@given(st.text(min_size=1, max_size=40))
@settings(max_examples=30, deadline=None)
def test_property_unknown_fields_are_never_accepted(extra_value):
    data = {
        "seat_id": "seat-prop",
        "work_state": "working",
        "phase_code": "editing",
        "current_action": "动作",
        "next_step": "继续",
        "content": extra_value,
    }
    with pytest.raises(ValidationError):
        workstream.WorkstreamHeartbeatIn.model_validate(data)
