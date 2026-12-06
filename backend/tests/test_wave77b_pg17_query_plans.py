"""Wave 77B real-PG17 query-plan and buffer ratchets for four hot read paths."""

from __future__ import annotations

import json
import statistics
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest
from sqlalchemy import Engine, event, func, insert, select, text

from conftest import engine as test_engine

from app.a2a.models import A2ATask, TaskEvent
from app.activity.models import ActivityEvent
from app.agent.identity import comparison_identity, normalize_unicode_casefold
from app.approval.models import Approval
from app.chat.models import Message
from app.core.security import create_access_token
from app.helper.models import AgentSeat
from app.models.room import Room
from app.models.room_invite import RoomInvite
from app.models.room_invite_redemption import RoomInviteRedemption
from app.models.room_permission import RoomPermission
from app.models.user import User

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        test_engine.dialect.name != "postgresql",
        reason="Wave 77B query-plan gates require real PostgreSQL",
    ),
]

OWNER_ROOM_COUNT = 60
FOREIGN_ROOM_COUNT = 20
MESSAGE_COUNT = 3000
PENDING_REDEMPTION_COUNT = 150
TERMINAL_REDEMPTION_COUNT = 2400
APPROVAL_COUNT = 180
FOREIGN_APPROVAL_NOISE_COUNT = 1200
FOREIGN_TASKS_PER_ROOM = 100
OWNER_ACTIVITY_PER_ROOM = 60
FOREIGN_ACTIVITY_PER_ROOM = 300


@dataclass(frozen=True)
class SeedSummary:
    owner_id: str
    target_room_id: str
    target_live_seat_count: int
    room_count: int
    message_count: int
    pending_redemption_count: int
    redemption_count: int
    permission_count: int
    approval_count: int
    activity_count: int
    task_count: int
    task_event_count: int
    user_count: int
    seat_count: int


@dataclass(frozen=True)
class StatementAudit:
    sql: str
    buffer_blocks: int
    execution_ms: float
    seq_scans: tuple[dict[str, Any], ...]
    sort_nodes: tuple[dict[str, Any], ...]
    node_types: tuple[str, ...]
    scan_nodes: tuple[dict[str, Any], ...]
    plan: dict[str, Any]


@contextmanager
def capture_sql():
    statements: list[tuple[str, object]] = []

    def capture(conn, cursor, statement, parameters, context, executemany):
        statements.append((statement, parameters))

    event.listen(Engine, "before_cursor_execute", capture)
    try:
        yield statements
    finally:
        event.remove(Engine, "before_cursor_execute", capture)


def read_sql_entries(statements: list[tuple[str, object]]) -> list[tuple[str, object]]:
    return [
        (statement, parameters)
        for statement, parameters in statements
        if statement.lstrip().upper().startswith(("SELECT", "WITH"))
        and "pg_notify" not in statement
    ]


def _headers(user_id: str, user_type: str = "human") -> dict[str, str]:
    return {"Authorization": "Bearer " + create_access_token(user_id, user_type)}


def _address() -> str:
    return "0x" + uuid.uuid4().hex + uuid.uuid4().hex[:8]


def _user_row(username: str, display_name: str, user_type: str, now: datetime, owner_user_id: str | None = None) -> dict[str, Any]:
    return {
        "id": str(uuid.uuid4()),
        "username": username,
        "normalized_username": normalize_unicode_casefold(username),
        "comparison_username": comparison_identity(username),
        "display_name": display_name,
        "user_type": user_type,
        "owner_user_id": owner_user_id,
        "is_online": False,
        "is_active": True,
        "created_at": now,
    }


async def _bulk_insert(db, table, rows: list[dict[str, Any]], *, chunk_size: int = 500) -> None:
    for start in range(0, len(rows), chunk_size):
        await db.execute(insert(table), rows[start:start + chunk_size])


async def seed_wave77b_fixture(db) -> SeedSummary:
    """Seed a multi-tenant realistic shape, then refresh planner statistics."""
    now = datetime.now(timezone.utc)
    base = now - timedelta(days=1)
    suffix = uuid.uuid4().hex[:8]

    user_rows: list[dict[str, Any]] = []
    owner = _user_row(f"w77b-owner-{suffix}", "Wave77B owner", "human", now)
    foreign_owner = _user_row(f"w77b-foreign-{suffix}", "Wave77B foreign owner", "human", now)
    user_rows.extend([owner, foreign_owner])
    member_ids = []
    for index in range(8):
        row = _user_row(f"w77b-member-{index}-{suffix}", f"Wave77B member {index}", "human", now)
        member_ids.append(row["id"])
        user_rows.append(row)
    applicant_ids = []
    for index in range(150):
        row = _user_row(f"w77b-applicant-{index}-{suffix}", f"Wave77B applicant {index}", "human", now)
        applicant_ids.append(row["id"])
        user_rows.append(row)

    owner_room_ids = [str(uuid.uuid4()) for _ in range(OWNER_ROOM_COUNT)]
    foreign_room_ids = [str(uuid.uuid4()) for _ in range(FOREIGN_ROOM_COUNT)]
    all_room_ids = owner_room_ids + foreign_room_ids
    owner_hub_ids = owner_room_ids[::2]
    foreign_hub_ids = foreign_room_ids[::2]
    message_room_ids = owner_hub_ids + foreign_hub_ids
    target_room_id = owner_room_ids[0]

    base_messages = (MESSAGE_COUNT - 600) // len(message_room_ids)
    message_counts = {room_id: base_messages for room_id in message_room_ids}
    message_counts[target_room_id] += MESSAGE_COUNT - sum(message_counts.values())
    assert sum(message_counts.values()) == MESSAGE_COUNT

    room_rows = []
    for index, room_id in enumerate(owner_room_ids):
        transport = "hub" if index % 2 == 0 else "xmtp"
        room_rows.append({
            "id": room_id,
            "message_seq": message_counts.get(room_id, 0),
            "name": f"w77b owner room {index} {suffix}",
            "description": "Wave77B realistic query-plan fixture",
            "created_by": owner["id"],
            "is_active": True,
            "transport": transport,
            "xmtp_group_id": None if transport == "hub" else f"w77b-group-{index}-{suffix}",
            "settings_json": None,
            "settings_version": 0,
            "created_at": base - timedelta(minutes=index),
        })
    for index, room_id in enumerate(foreign_room_ids):
        transport = "hub" if index % 2 == 0 else "xmtp"
        room_rows.append({
            "id": room_id,
            "message_seq": message_counts.get(room_id, 0),
            "name": f"w77b foreign room {index} {suffix}",
            "description": "Wave77B cross-tenant noise",
            "created_by": foreign_owner["id"],
            "is_active": True,
            "transport": transport,
            "xmtp_group_id": None if transport == "hub" else f"w77b-foreign-group-{index}-{suffix}",
            "settings_json": None,
            "settings_version": 0,
            "created_at": base - timedelta(minutes=100 + index),
        })

    agent_rows: list[dict[str, Any]] = []
    seat_rows: list[dict[str, Any]] = []
    seat_identity_rows: list[dict[str, Any]] = []
    for room_index, room_id in enumerate(all_room_ids):
        owned = room_id in owner_room_ids
        seat_count = 2 if owned else 1
        room_owner_id = owner["id"] if owned else foreign_owner["id"]
        for seat_index in range(seat_count):
            username = f"w77b-agent-{room_index}-{seat_index}-{suffix}"
            agent = _user_row(username, f"Wave77B agent {room_index}-{seat_index}", "agent", now, owner_user_id=room_owner_id)
            agent_rows.append(agent)
            seat = {
                "id": str(uuid.uuid4()),
                "helper_id": None,
                "agent_user_id": agent["id"],
                "room_id": room_id,
                "agent_key": f"wave77b:{uuid.uuid4().hex}",
                "kind": "cloud-agent",
                "xmtp_address": _address(),
                "group_status": "added" if (room_index + seat_index) % 3 else "pending",
                "source": "invite",
                "created_at": base + timedelta(seconds=room_index * 4 + seat_index),
                "group_added_at": None,
                "paused_at": None,
                "removed_at": None,
            }
            seat_rows.append(seat)
            seat_identity_rows.append({**seat, "agent_username": username})
    user_rows.extend(agent_rows)

    permission_rows = []
    for room_index, room_id in enumerate(owner_room_ids):
        permission_rows.append({
            "id": str(uuid.uuid4()),
            "room_id": room_id,
            "user_id": owner["id"],
            "role": "owner",
            "invited_by": owner["id"],
            "xmtp_address": None,
            "created_at": base - timedelta(minutes=room_index),
        })
        for member_index in range(3):
            user_id = member_ids[(room_index + member_index) % len(member_ids)]
            permission_rows.append({
                "id": str(uuid.uuid4()),
                "room_id": room_id,
                "user_id": user_id,
                "role": "member" if member_index < 2 else "viewer",
                "invited_by": owner["id"],
                "xmtp_address": None,
                "created_at": base - timedelta(minutes=room_index),
            })
    for room_index, room_id in enumerate(foreign_room_ids):
        permission_rows.extend([
            {
                "id": str(uuid.uuid4()),
                "room_id": room_id,
                "user_id": foreign_owner["id"],
                "role": "owner",
                "invited_by": foreign_owner["id"],
                "xmtp_address": None,
                "created_at": base - timedelta(minutes=room_index),
            },
            {
                "id": str(uuid.uuid4()),
                "room_id": room_id,
                "user_id": member_ids[room_index % len(member_ids)],
                "role": "member",
                "invited_by": foreign_owner["id"],
                "xmtp_address": None,
                "created_at": base - timedelta(minutes=room_index),
            },
        ])

    message_rows = []
    for room_id in message_room_ids:
        count = message_counts[room_id]
        for sequence in range(1, count + 1):
            sender_id = owner["id"] if sequence % 3 else member_ids[sequence % len(member_ids)]
            message_rows.append({
                "client_message_id": None,
                "room_seq": sequence,
                "id": str(uuid.uuid4()),
                "room_id": room_id,
                "sender_id": sender_id,
                "sender_type": "human",
                "content": f"wave77b message {sequence} " + "x" * 180,
                "msg_type": "text",
                "sender_name": "Wave77B sender",
                "parent_id": None,
                "created_at": now - timedelta(minutes=count - sequence),
            })

    invite_rows = []
    redemption_rows = []
    invite_tokens_by_room: dict[str, list[str]] = {}

    def append_invite(room_id: str, created_by: str, index: int) -> str:
        token = f"w77b{uuid.uuid4().hex}"
        invite_rows.append({
            "token": token,
            "room_id": room_id,
            "created_by": created_by,
            "proposed_scopes": ["calendar.read"],
            "expires_at": now + timedelta(days=2),
            "used_at": None,
            "redeemed_by_address": None,
            "max_uses": 500,
            "use_count": 0,
            "requires_approval": True,
            "role": "member",
            "revoked_at": None,
            "created_at": now - timedelta(days=1, seconds=index),
        })
        invite_tokens_by_room.setdefault(room_id, []).append(token)
        return token

    for room_index, room_id in enumerate(all_room_ids):
        room_owner_id = owner["id"] if room_id in owner_room_ids else foreign_owner["id"]
        for invite_index in range(2):
            append_invite(room_id, room_owner_id, room_index * 2 + invite_index)

    def append_redemption(room_id: str, created_by: str, applicant_id: str, status: str, index: int) -> None:
        tokens = invite_tokens_by_room[room_id]
        token = tokens[index % len(tokens)]
        terminal = status != "pending"
        redemption_rows.append({
            "id": str(uuid.uuid4()),
            "token": token,
            "kind": "human",
            "status": status,
            "redeemer_user_id": applicant_id,
            "redeemer_address": None,
            "agent_user_id": None,
            "seat_id": None,
            "approved_scopes": ["calendar.read"] if status in {"approved", "consumed"} else None,
            "decided_by": created_by if terminal else None,
            "decided_at": now - timedelta(hours=1, seconds=index) if terminal else None,
            "deny_reason": "seeded_terminal_state" if status in {"denied", "expired", "revoked"} else None,
            "expires_at": now + timedelta(hours=10),
            "created_at": now - timedelta(hours=2, seconds=index),
        })

    for index in range(PENDING_REDEMPTION_COUNT):
        append_redemption(
            owner_room_ids[index % len(owner_room_ids)],
            owner["id"],
            applicant_ids[index],
            "pending",
            index,
        )
    terminal_statuses = ["approved", "denied", "expired", "revoked", "consumed"]
    for index in range(TERMINAL_REDEMPTION_COUNT):
        room_id = foreign_room_ids[index % len(foreign_room_ids)] if index % 4 else owner_room_ids[index % len(owner_room_ids)]
        created_by = foreign_owner["id"] if room_id in foreign_room_ids else owner["id"]
        append_redemption(
            room_id,
            created_by,
            applicant_ids[(index + 17) % len(applicant_ids)],
            terminal_statuses[index % len(terminal_statuses)],
            PENDING_REDEMPTION_COUNT + index,
        )

    approval_rows = []
    owner_hub_or_all = owner_hub_ids or owner_room_ids

    def append_approval(room_id: str, requestor_id: str, index: int) -> None:
        status = ("pending", "approved", "rejected")[index % 3]
        approval_rows.append({
            "id": str(uuid.uuid4()),
            "room_id": room_id,
            "requestor_id": requestor_id,
            "title": f"Wave77B approval {index}",
            "description": "approval metadata fixture",
            "status": status,
            "risk_level": ("low", "medium", "high")[index % 3],
            "metadata": {"scope": "calendar:write", "agent_name": "wave77b"},
            "created_at": now - timedelta(minutes=index % 10080, seconds=index),
            "decided_by": owner["id"] if status != "pending" else None,
            "decided_at": now - timedelta(minutes=index % 10080, seconds=index + 30) if status != "pending" else None,
        })

    for index in range(APPROVAL_COUNT):
        append_approval(
            owner_hub_or_all[index % len(owner_hub_or_all)],
            member_ids[index % len(member_ids)],
            index,
        )
    for index in range(FOREIGN_APPROVAL_NOISE_COUNT):
        append_approval(
            foreign_room_ids[index % len(foreign_room_ids)],
            foreign_owner["id"],
            APPROVAL_COUNT + index,
        )

    seats_by_room: dict[str, list[dict[str, Any]]] = {}
    for seat in seat_identity_rows:
        seats_by_room.setdefault(seat["room_id"], []).append(seat)

    task_rows = []
    task_event_rows = []
    for room_index, room_id in enumerate(all_room_ids):
        seats = seats_by_room.get(room_id, [])
        tasks_in_room = (1 if room_index < 10 else 0) if room_id in owner_room_ids else FOREIGN_TASKS_PER_ROOM
        for task_index in range(tasks_in_room):
            seat = seats[task_index % len(seats)]
            active = task_index == 0
            task_id = str(uuid.uuid4())
            task_rows.append({
                "id": task_id,
                "context_id": str(uuid.uuid4()),
                "source_agent": "hub",
                "target_agent": seat["agent_username"],
                "query": "wave77b task metadata",
                "status": "working" if active else "completed",
                "result": None,
                "room_id": room_id,
                "source_message_id": None,
                "approval_id": None,
                "event_seq": 2,
                "created_at": now - timedelta(minutes=room_index, seconds=task_index),
                "completed_at": None if active else now - timedelta(minutes=room_index, seconds=task_index - 1),
            })
            for event_seq in (1, 2):
                task_event_rows.append({
                    "id": str(uuid.uuid4()),
                    "task_id": task_id,
                    "event_seq": event_seq,
                    "event_type": "task_started" if event_seq == 1 else "task_updated",
                    "payload": {"wave": "77b", "seq": event_seq},
                    "created_at": now - timedelta(minutes=room_index, seconds=task_index, microseconds=event_seq),
                })

    activity_rows = []
    for room_index, room_id in enumerate(all_room_ids):
        seats = seats_by_room.get(room_id, [])
        events_in_room = OWNER_ACTIVITY_PER_ROOM if room_id in owner_room_ids else FOREIGN_ACTIVITY_PER_ROOM
        for event_index in range(events_in_room):
            seat = seats[event_index % len(seats)]
            actor_id = (seat["id"], seat["agent_user_id"], seat["agent_key"], seat["xmtp_address"])[event_index % 4]
            activity_rows.append({
                "id": str(uuid.uuid4()),
                "room_id": room_id,
                "actor_kind": "agent",
                "actor_id": actor_id,
                "kind": ("action_started", "action_finished", "heartbeat")[event_index % 3],
                "app": "shell",
                "status": "ok",
                "subject_id": f"wave77b-subject-{room_index}-{event_index}",
                "stream_seq": event_index,
                "reported_by": "wave77b",
                "created_at": now - timedelta(minutes=room_index, seconds=event_index),
            })

    await _bulk_insert(db, User.__table__, user_rows)
    await _bulk_insert(db, Room.__table__, room_rows)
    await _bulk_insert(db, RoomPermission.__table__, permission_rows)
    await _bulk_insert(db, AgentSeat.__table__, seat_rows)
    await _bulk_insert(db, Message.__table__, message_rows)
    await _bulk_insert(db, RoomInvite.__table__, invite_rows)
    await _bulk_insert(db, RoomInviteRedemption.__table__, redemption_rows)
    await _bulk_insert(db, Approval.__table__, approval_rows)
    await _bulk_insert(db, A2ATask.__table__, task_rows)
    await _bulk_insert(db, TaskEvent.__table__, task_event_rows)
    await _bulk_insert(db, ActivityEvent.__table__, activity_rows)
    await db.commit()

    async with test_engine.begin() as connection:
        await connection.execute(text("ANALYZE"))

    return SeedSummary(
        owner_id=owner["id"],
        target_room_id=target_room_id,
        target_live_seat_count=len(seats_by_room[target_room_id]),
        room_count=len(room_rows),
        message_count=len(message_rows),
        pending_redemption_count=PENDING_REDEMPTION_COUNT,
        redemption_count=len(redemption_rows),
        permission_count=len(permission_rows),
        approval_count=len(approval_rows),
        activity_count=len(activity_rows),
        task_count=len(task_rows),
        task_event_count=len(task_event_rows),
        user_count=len(user_rows),
        seat_count=len(seat_rows),
    )


def _walk_plan(node: dict[str, Any]):
    yield node
    for child in node.get("Plans", []):
        yield from _walk_plan(child)


def _scan_nodes(plan: dict[str, Any]) -> tuple[dict[str, Any], ...]:
    rows = []
    for node in _walk_plan(plan):
        if node.get("Relation Name"):
            rows.append({
                "node_type": node.get("Node Type"),
                "relation": node.get("Relation Name"),
                "index": node.get("Index Name"),
                "rows": node.get("Actual Rows"),
                "loops": node.get("Actual Loops"),
                "shared_hit": node.get("Shared Hit Blocks"),
                "shared_read": node.get("Shared Read Blocks"),
            })
    return tuple(rows)


def _plan_summary(statement: str, payload: dict[str, Any]) -> StatementAudit:
    plan = payload["Plan"]
    nodes = list(_walk_plan(plan))
    seq_scans = tuple(
        {
            "relation": node.get("Relation Name"),
            "rows": node.get("Actual Rows"),
            "loops": node.get("Actual Loops"),
            "shared_hit": node.get("Shared Hit Blocks"),
            "shared_read": node.get("Shared Read Blocks"),
        }
        for node in nodes
        if node.get("Node Type") == "Seq Scan" and node.get("Relation Name")
    )
    sort_nodes = tuple(
        {
            "rows": node.get("Actual Rows"),
            "loops": node.get("Actual Loops"),
            "method": node.get("Sort Method"),
            "space_used": node.get("Sort Space Used"),
        }
        for node in nodes
        if node.get("Node Type") == "Sort"
    )
    return StatementAudit(
        sql=statement,
        buffer_blocks=int(plan.get("Shared Hit Blocks", 0) or 0) + int(plan.get("Shared Read Blocks", 0) or 0),
        execution_ms=float(payload.get("Execution Time", 0.0) or 0.0),
        seq_scans=seq_scans,
        sort_nodes=sort_nodes,
        node_types=tuple(node.get("Node Type", "?") for node in nodes),
        scan_nodes=_scan_nodes(plan),
        plan=payload,
    )


async def explain_entries(entries: list[tuple[str, object]]) -> list[StatementAudit]:
    audits = []
    seen = set()
    async with test_engine.connect() as connection:
        for statement, parameters in entries:
            if statement in seen:
                continue
            seen.add(statement)
            result = await connection.exec_driver_sql(
                "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + statement,
                parameters,
            )
            payload = result.scalar_one()
            if isinstance(payload, str):
                payload = json.loads(payload)
            audits.append(_plan_summary(statement, payload[0]))
    return audits


async def measure_get(client, url: str, headers: dict[str, str]) -> dict[str, Any]:
    for _ in range(2):
        response = await client.get(url, headers=headers)
        assert response.status_code == 200, response.text

    latencies = []
    sql_counts = []
    captured_entries = []
    payload = None
    for round_index in range(5):
        with capture_sql() as statements:
            started = time.perf_counter()
            response = await client.get(url, headers=headers)
            elapsed_ms = (time.perf_counter() - started) * 1000
        assert response.status_code == 200, response.text
        entries = read_sql_entries(statements)
        latencies.append(elapsed_ms)
        sql_counts.append(len(entries))
        if round_index == 0:
            captured_entries = entries
            payload = response.json()

    return {
        "payload": payload,
        "entries": captured_entries,
        "latencies_ms": latencies,
        "median_ms": statistics.median(latencies),
        "sql_counts": sql_counts,
    }


def audit_json(statement_audits: list[StatementAudit]) -> list[dict[str, Any]]:
    return [
        {
            "sql": audit.sql,
            "buffer_blocks": audit.buffer_blocks,
            "execution_ms": audit.execution_ms,
            "seq_scans": list(audit.seq_scans),
            "sort_nodes": list(audit.sort_nodes),
            "node_types": list(audit.node_types),
            "scan_nodes": list(audit.scan_nodes),
            "plan": audit.plan,
        }
        for audit in statement_audits
    ]


async def test_wave77b_pg17_hot_paths_query_plans_buffers_and_latency(client, db, tmp_path):
    version = await db.scalar(select(func.version()))
    version_parts = version.split()
    assert version_parts[0].lower() == "postgresql", version
    postgresql_major = int(version_parts[1].split(".", 1)[0])
    assert postgresql_major >= 16, version

    seed = await seed_wave77b_fixture(db)
    assert seed.room_count >= 60
    assert seed.message_count >= 3000
    assert seed.pending_redemption_count >= 120
    assert seed.permission_count >= 200

    headers = _headers(seed.owner_id)
    endpoints = {
        "home-summary": "/api/v1/home-summary",
        "global-pending-approvals": "/api/v1/approvals",
        "room-workstreams": f"/api/v1/rooms/{seed.target_room_id}/workstreams",
        "room-messages": f"/api/v1/rooms/{seed.target_room_id}/messages?limit=50",
    }
    expected_sql_counts = {
        "home-summary": 4,
        "global-pending-approvals": 3,
        "room-workstreams": 3,
        "room-messages": 4,
    }
    buffer_budgets = {
        "home-summary": 300,
        "global-pending-approvals": 450,
        "room-workstreams": 60,
        "room-messages": 25,
    }

    measurements = {}
    for name, url in endpoints.items():
        measurement = await measure_get(client, url, headers)
        measurement["statement_audits"] = await explain_entries(measurement["entries"])
        measurements[name] = measurement

    large_tables = {
        "messages",
        "room_invite_redemptions",
        "activity_events",
        "task_events",
        "a2a_tasks",
        "approvals",
    }
    violations = []
    for name, measurement in measurements.items():
        assert measurement["sql_counts"] == [expected_sql_counts[name]] * 5, (
            name,
            measurement["sql_counts"],
        )
        total_buffers = sum(audit.buffer_blocks for audit in measurement["statement_audits"])
        assert total_buffers <= buffer_budgets[name], (name, total_buffers)
        for audit in measurement["statement_audits"]:
            for scan in audit.seq_scans:
                if scan["relation"] in large_tables:
                    violations.append({
                        "endpoint": name,
                        "relation": scan["relation"],
                        "rows": scan["rows"],
                        "sql": audit.sql[:500],
                    })
    home = measurements["home-summary"]["payload"]
    assert len(home["rooms"]) == OWNER_ROOM_COUNT
    assert set(home["room_summaries"]) == {room["id"] for room in home["rooms"]}

    approvals = measurements["global-pending-approvals"]["payload"]
    assert approvals["count"] == PENDING_REDEMPTION_COUNT
    assert len(approvals["redemptions"]) == PENDING_REDEMPTION_COUNT
    assert len(approvals["rooms"]) == OWNER_ROOM_COUNT

    workstreams = measurements["room-workstreams"]["payload"]
    assert workstreams["room_id"] == seed.target_room_id
    assert workstreams["count"] == seed.target_live_seat_count
    assert len(workstreams["workstreams"]) == seed.target_live_seat_count

    messages = measurements["room-messages"]["payload"]
    assert len(messages["messages"]) == 50
    assert messages["next_cursor"] > 0
    assert [row["room_seq"] for row in messages["messages"]] == sorted(row["room_seq"] for row in messages["messages"])

    artifact = {
        "postgresql_version": version,
        "seed": seed.__dict__,
        "endpoints": {
            name: {
                "path": endpoints[name],
                "sql_counts": measurement["sql_counts"],
                "latencies_ms": measurement["latencies_ms"],
                "median_ms": measurement["median_ms"],
                "statements": audit_json(measurement["statement_audits"]),
            }
            for name, measurement in measurements.items()
        },
    }
    artifact_path = tmp_path / "wave77b-pg17-plan-artifact.json"
    artifact_path.write_text(json.dumps(artifact, indent=2, sort_keys=True), encoding="utf-8")

    print("wave77b artifact:", artifact_path)
    for name, measurement in measurements.items():
        total_buffers = sum(audit.buffer_blocks for audit in measurement["statement_audits"])
        total_execution_ms = sum(audit.execution_ms for audit in measurement["statement_audits"])
        print(
            "wave77b",
            name,
            "sql", measurement["sql_counts"][0],
            "median_ms", round(measurement["median_ms"], 3),
            "explain_ms", round(total_execution_ms, 3),
            "buffers", total_buffers,
        )
        for index, audit in enumerate(measurement["statement_audits"]):
            print(
                "wave77b statement",
                name,
                index,
                "ms", round(audit.execution_ms, 3),
                "buffers", audit.buffer_blocks,
                "seq_scans", list(audit.seq_scans),
                "scan_nodes", list(audit.scan_nodes),
            )

    assert violations == []
