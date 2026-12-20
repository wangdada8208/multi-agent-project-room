"""Transactional delivery controls. Caller owns commit and sends only after commit."""
import re
import uuid
import base64
import json
from datetime import datetime, timedelta, timezone
from sqlalchemy import select, update, func
from sqlalchemy.orm import attributes
from app.models.agent_task_delivery import AgentTaskDelivery as Delivery
from app.models.user import User
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.chat.models import Message
from app.a2a.models import A2ATask
from app.a2a.task_service import TaskService, ACTIVE_STATUSES, _append_event, notify_task
from app.core.observability import metrics
from app.core.timestamps import as_utc as aware

LEASE_SECONDS = 60
PAGE_SIZE = 50

class DeliveryDenied(ValueError):
    pass

def slug(value):
    if not isinstance(value, str):
        return ""
    return re.sub(r"\s+", "_", value.strip().casefold())

def now():
    return datetime.now(timezone.utc)

async def _lock_task_row(db, task_id):
    """Lock and return the current task row without a dead-tuple write on PostgreSQL."""
    if db.get_bind().dialect.name == "postgresql":
        return await db.get(A2ATask, task_id, populate_existing=True, with_for_update=True)
    locked = await db.execute(update(A2ATask).where(A2ATask.id == task_id).values(
        event_seq=A2ATask.event_seq))
    if locked.rowcount != 1:
        return None
    return await db.get(A2ATask, task_id, populate_existing=True)

def _validate_loaded_task(task, agent_id, agent, identities, sources, rooms, users, permissions):
    source = sources.get(task.source_message_id) if task and task.source_message_id else None
    room = rooms.get(task.room_id) if task and task.room_id else None
    owner = users.get(source.sender_id) if source else None
    if agent:
        target_slug = slug(agent.username)
        matches = [identity for identity in identities if slug(identity.username) == target_slug]
    else:
        matches = []
    bound_owner = users.get(agent.owner_user_id) if agent and agent.owner_user_id else None
    binding_permission = permissions.get((task.room_id, bound_owner.id)) if task and bound_owner else None
    unambiguous = len(matches) == 1 and matches[0].id == agent_id
    valid_binding = not agent or not agent.owner_user_id or (bound_owner and bound_owner.user_type == "human"
        and bound_owner.is_active and binding_permission and binding_permission.role in {"owner", "member"})
    permission = permissions.get((task.room_id, source.sender_id)) if task and source else None
    if not (agent and agent.user_type == "agent" and agent.is_active and unambiguous and valid_binding and task and task.target_agent
            and slug(task.target_agent) == slug(agent.username)
            and source and source.room_id == task.room_id and source.sender_type == "human"
            and owner and owner.user_type == "human" and permission and permission.role in {"owner", "member"}
            and owner.is_active
            and room and room.is_active and room.transport == "hub"):
        raise DeliveryDenied()
    return agent, source


async def validate_tasks_batch(db, tasks, agent_id, lock_rooms=False):
    """Validate one page with set-based reads instead of per-task lookups."""
    tasks = [task for task in tasks if task is not None]
    if not tasks:
        return {}
    agent = await db.get(User, agent_id, populate_existing=True)
    if agent:
        target_slug = slug(agent.username)
        target_clean = agent.username.strip().lower()
        stmt = select(User).where(
            (func.lower(User.username) == target_clean)
            | (func.lower(func.replace(User.username, " ", "_")) == target_slug)
            | (User.id == agent_id)
        )
        identities = list((await db.execute(stmt)).scalars())
    else:
        identities = []
    source_ids = list({task.source_message_id for task in tasks if task.source_message_id})
    room_ids = list({task.room_id for task in tasks if task.room_id})
    sources = {}
    if source_ids:
        rows = (await db.execute(select(Message).where(Message.id.in_(source_ids)).execution_options(populate_existing=True))).scalars().all()
        sources = {row.id: row for row in rows}
    rooms = {}
    if room_ids:
        stmt = select(Room).where(Room.id.in_(room_ids)).execution_options(populate_existing=True)
        if lock_rooms and db.get_bind().dialect.name == "postgresql":
            stmt = stmt.order_by(Room.id).with_for_update()
        rows = (await db.execute(stmt)).scalars().all()
        rooms = {row.id: row for row in rows}
    user_ids = {source.sender_id for source in sources.values()}
    if agent and agent.owner_user_id:
        user_ids.add(agent.owner_user_id)
    users = {}
    permissions = {}
    if user_ids:
        stmt = select(User, RoomPermission).outerjoin(
            RoomPermission,
            (RoomPermission.user_id == User.id) & RoomPermission.room_id.in_(room_ids),
        ).where(User.id.in_(user_ids)).execution_options(populate_existing=True)
        accounts_and_grants = (await db.execute(stmt)).all()
        users = {user.id: user for user, _ in accounts_and_grants}
        rows = [permission for _, permission in accounts_and_grants if permission is not None]
        permissions = {(row.room_id, row.user_id): row for row in rows}
    validated = {}
    for task in tasks:
        try:
            validated[task.id] = _validate_loaded_task(
                task, agent_id, agent, identities, sources, rooms, users, permissions
            )
        except DeliveryDenied:
            continue
    return validated


async def validate_task(db, task, agent_id, lock_rooms=False):
    if task is None:
        raise DeliveryDenied()
    validated = await validate_tasks_batch(db, [task], agent_id, lock_rooms=lock_rooms)
    if task.id not in validated:
        raise DeliveryDenied()
    return validated[task.id]


async def create_delivery(db, task, agent_id):
    await validate_task(db, task, agent_id)
    delivery = Delivery(task_id=task.id, message_id=task.source_message_id,
                        agent_user_id=agent_id, target_room=task.room_id)
    db.add(delivery)
    await db.flush()
    await _append_event(db, task.id, "delivery_created", {"delivery_id": delivery.delivery_id})
    return delivery

async def _offer_locked(db, delivery, task, agent, source):
    if delivery.target_room != task.room_id:
        return None
    if task.status not in ACTIVE_STATUSES:
        metrics.increment("delivery.offer_skipped", reason="inactive")
        return None
    stamp = now()
    prior_attempt = delivery.attempt
    changed = await db.execute(update(Delivery).execution_options(synchronize_session=False).where(
        Delivery.delivery_id == delivery.delivery_id, Delivery.state == "pending",
        Delivery.attempt == delivery.attempt,
    ).values(attempt=Delivery.attempt + 1, delivered_at=stamp, updated_at=stamp))
    if changed.rowcount != 1:
        metrics.increment("delivery.offer_skipped", reason="cas_miss")
        return None
    # The CAS succeeded, so the persisted attempt is exactly prior + 1; avoid a
    # per-row refresh or a second ORM write in page recovery.
    attributes.set_committed_value(delivery, "attempt", prior_attempt + 1)
    attributes.set_committed_value(delivery, "delivered_at", stamp)
    attributes.set_committed_value(delivery, "updated_at", stamp)
    from app.chat.pg_wakeup import signal_in_transaction
    if task.room_id:
        await signal_in_transaction(db, "room", task.room_id)
    metrics.increment("delivery.offered")
    return {"v": 1, "type": "agent_task", "task_id": task.id,
            "delivery_id": delivery.delivery_id, "attempt": delivery.attempt,
            "deadline": (stamp + timedelta(seconds=LEASE_SECONDS)).isoformat(),
            "message_id": source.id, "content": source.content,
            "sender_id": source.sender_id, "sender_name": source.sender_name,
            "origin_room": task.room_id}


async def offer(db, delivery):
    task = await db.get(A2ATask, delivery.task_id, populate_existing=True)
    agent, source = await validate_task(db, task, delivery.agent_user_id)
    # Serialize dispatch with ACK/cancel/finish, then discard pre-lock snapshots.
    task = await _lock_task_row(db, task.id)
    if task is None:
        raise DeliveryDenied()
    await db.refresh(delivery)
    return await _offer_locked(db, delivery, task, agent, source)

async def authorize(db, agent_id, raw):
    if not isinstance(raw, dict):
        raise DeliveryDenied()
    raw_delivery_id = raw.get("delivery_id", "")
    if not isinstance(raw_delivery_id, str) or not raw_delivery_id or len(raw_delivery_id) > 128:
        raise DeliveryDenied()
    delivery_id = raw_delivery_id
    if "\x00" in delivery_id or any(0xD800 <= ord(ch) <= 0xDFFF for ch in delivery_id):
        raise DeliveryDenied()
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in delivery_id):
        raise DeliveryDenied()
    row = (await db.execute(
        select(Delivery, A2ATask)
        .outerjoin(A2ATask, A2ATask.id == Delivery.task_id)
        .where(Delivery.delivery_id == delivery_id)
        .execution_options(populate_existing=True)
    )).first()
    delivery, task = row if row is not None else (None, None)
    if not (delivery and delivery.agent_user_id == agent_id
            and delivery.task_id == raw.get("task_id")
            and delivery.target_room == raw.get("target_room")
            and type(raw.get("attempt")) is int and delivery.attempt == raw["attempt"]):
        raise DeliveryDenied()
    if task is None or task.room_id != delivery.target_room:
        raise DeliveryDenied()
    if raw.get("type") == "task_cancel_ack" and task.status == "canceled":
        # Cleanup attestation contains no output and grants no new execution.
        # Room revocation must not prevent the original executor proving it stopped.
        agent = await db.get(User, agent_id, populate_existing=True)
        if not agent or agent.user_type != "agent":
            raise DeliveryDenied()
    else:
        await validate_task(db, task, agent_id, lock_rooms=True)
    return delivery, task

async def control(db, agent_id, connection_id, raw):
    delivery, task = await authorize(db, agent_id, raw)
    task = await _lock_task_row(db, task.id)
    if task is None:
        raise DeliveryDenied()
    kind = raw["type"]
    if kind not in {"task_ack", "task_lease", "task_progress", "task_cancel_ack"}:
        raise DeliveryDenied()
    if kind != "task_cancel_ack" and (
        not isinstance(connection_id, str) or not connection_id or len(connection_id) > 128
        or any(ord(ch) < 32 or ord(ch) == 127 or 0xD800 <= ord(ch) <= 0xDFFF for ch in connection_id)
    ):
        raise DeliveryDenied()
    progress_event = None
    stamp = now()
    base = (Delivery.delivery_id == delivery.delivery_id, Delivery.attempt == delivery.attempt)
    if kind == "task_cancel_ack":
        # Only the connection that acquired execution can attest its cleanup.
        # A fresh socket cannot prove that a disconnected executor stopped.
        if delivery.ack_at is not None and delivery.lease_owner != connection_id:
            raise DeliveryDenied()
        if task.status != "canceled" or delivery.state not in {"canceled", "cancel_ack"}:
            raise DeliveryDenied()
        if delivery.state != "cancel_ack":
            changed = await db.execute(update(Delivery).execution_options(synchronize_session=False).where(*base, Delivery.state == "canceled").values(state="cancel_ack", updated_at=stamp))
            if changed.rowcount != 1:
                raise DeliveryDenied()
            await _append_event(db, task.id, "delivery_cancel_ack", {"delivery_id": delivery.delivery_id})
        return {"v": 1, "type": "task_cancel_ack_result", "accepted": True, "delivery_id": delivery.delivery_id}
    if task.status not in ACTIVE_STATUSES:
        raise DeliveryDenied()
    if kind == "task_ack" and delivery.state == "pending":
        if not delivery.delivered_at or aware(delivery.delivered_at) + timedelta(seconds=LEASE_SECONDS) <= stamp:
            raise DeliveryDenied()
        lease_until = stamp + timedelta(seconds=LEASE_SECONDS)
        changed = await db.execute(update(Delivery).execution_options(synchronize_session=False).where(*base, Delivery.state == "pending").values(
            state="acked", ack_at=stamp, lease_until=lease_until,
            lease_owner=connection_id, updated_at=stamp))
        if changed.rowcount != 1:
            raise DeliveryDenied()
        await TaskService.start_task(db, task.id)
        metrics.increment("delivery.acked")
        await _append_event(db, task.id, "delivery_acked", {"delivery_id": delivery.delivery_id})
    else:
        if not (delivery.state == "acked" and delivery.lease_owner == connection_id
                and aware(delivery.lease_until) and aware(delivery.lease_until) > stamp):
            raise DeliveryDenied()
        if kind == "task_progress":
            phase = raw.get("phase")
            percent = raw.get("percent")
            if phase not in {"queued", "running", "waiting", "finishing"} or type(percent) is not int or not 0 <= percent <= 100:
                raise DeliveryDenied()
        # Conditional write also serializes with cancellation and result transactions.
        lease_until = stamp + timedelta(seconds=LEASE_SECONDS)
        changed = await db.execute(update(Delivery).execution_options(synchronize_session=False).where(*base, Delivery.state == "acked",
            Delivery.lease_owner == connection_id, Delivery.lease_until > stamp).values(
            updated_at=stamp, lease_until=lease_until))
        if changed.rowcount != 1:
            raise DeliveryDenied()
        metrics.increment("delivery.lease_renewed", kind=kind)
        if kind == "task_progress":
            # Cap audit frequency, independently of client behavior.
            from app.a2a.models import TaskEvent
            recent = (await db.execute(select(TaskEvent.created_at).where(
                TaskEvent.task_id == task.id, TaskEvent.event_type == "task_progress"
            ).order_by(TaskEvent.event_seq.desc()).limit(1))).scalar_one_or_none()
            if not recent or stamp - aware(recent) >= timedelta(seconds=5):
                event = await _append_event(db, task.id, "task_progress", {"phase": phase, "percent": percent})
                progress_event = {"task_id": task.id, "event_seq": event.event_seq,
                                  "phase": phase, "percent": percent}
    attributes.set_committed_value(delivery, "lease_until", lease_until)
    attributes.set_committed_value(delivery, "updated_at", stamp)
    if kind == "task_ack":
        attributes.set_committed_value(delivery, "state", "acked")
        attributes.set_committed_value(delivery, "ack_at", stamp)
        attributes.set_committed_value(delivery, "lease_owner", connection_id)
    await notify_task(db, task.id)
    response = {"v": 1, "type": kind + "_result", "accepted": True,
            "delivery_id": delivery.delivery_id, "task_id": task.id,
            "attempt": delivery.attempt, "deadline": lease_until.isoformat()}
    if progress_event:
        response["event_seq"] = progress_event["event_seq"]
        response["progress"] = progress_event
    return response

async def cancel_deliveries(db, task_id):
    rows = list((await db.execute(select(Delivery).where(Delivery.task_id == task_id))).scalars())
    frames = []
    if not rows:
        task = await db.get(A2ATask, task_id)
        if task and task.status == "canceled" and task.target_agent:
            target = task.target_agent
            target_slug = slug(target)
            target_clean = target.strip().lower()
            stmt = select(User).where(
                User.user_type == "agent",
                (
                    (func.lower(User.username) == target_clean)
                    | (func.lower(func.replace(User.username, " ", "_")) == target_slug)
                    | (User.id == target)
                ),
            )
            agents = list((await db.execute(stmt)).scalars())
            matches = [agent for agent in agents if slug(agent.username) == target_slug]
            if len(matches) == 1:
                frames.append(("_agent_" + slug(matches[0].username), {
                    "type": "task_cancel", "task_id": task_id, "origin_room": task.room_id}))
    agent_ids = list({d.agent_user_id for d in rows if d.state != "cancel_ack" and d.agent_user_id})
    agents_by_id = {}
    if agent_ids:
        agents_by_id = {
            agent.id: agent
            for agent in (await db.execute(select(User).where(User.id.in_(agent_ids)))).scalars().all()
        }
    for delivery in rows:
        if delivery.state == "cancel_ack":
            continue
        await db.execute(update(Delivery).execution_options(synchronize_session=False).where(Delivery.delivery_id == delivery.delivery_id).values(
            state="canceled", canceled_at=now(), updated_at=now()))
        agent = agents_by_id.get(delivery.agent_user_id)
        if agent and agent.user_type == "agent":
            frames.append(("_agent_" + slug(agent.username), {
                "v": 1, "type": "task_cancel", "task_id": task_id,
                "delivery_id": delivery.delivery_id, "attempt": delivery.attempt,
                "origin_room": delivery.target_room}))
    if rows:
        await notify_task(db, task_id)
    return frames

async def resume(db, agent_id, cursor=""):
    """One pagination pass only; periodic discovery must restart from empty.

    UUID order is not insertion or commit order. Hub reconciliation never calls this
    method: explicit client resume may deliberately replace a pending offer attempt.
    """
    if not isinstance(cursor, str) or len(cursor) > 512:
        raise DeliveryDenied()
    upper = None
    after = cursor
    if cursor:
        try:
            if cursor.startswith("snap1:"):
                data = json.loads(base64.urlsafe_b64decode(cursor[6:]))
                if set(data) != {"agent", "after", "upper"} or data["agent"] != agent_id:
                    raise ValueError()
                after, upper = data["after"], data["upper"]
                if str(uuid.UUID(upper)) != upper or after > upper:
                    raise ValueError()
            if str(uuid.UUID(after)) != after:
                raise ValueError()
        except (ValueError, TypeError, AttributeError, KeyError):
            raise DeliveryDenied()
    if upper is None:
        max_id_sq = select(func.max(Delivery.delivery_id)).where(
            Delivery.agent_user_id == agent_id
        ).scalar_subquery()
        row = (await db.execute(
            select(User, max_id_sq).where(User.id == agent_id).execution_options(populate_existing=True)
        )).first()
        agent, upper = (row[0], row[1] or "") if row is not None else (None, "")
        if not agent or agent.user_type != "agent":
            raise DeliveryDenied()
    else:
        agent = await db.get(User, agent_id, populate_existing=True)
        if not agent or agent.user_type != "agent":
            raise DeliveryDenied()
    rows = list((await db.execute(select(Delivery).where(
        Delivery.agent_user_id == agent_id, Delivery.delivery_id > after,
        Delivery.delivery_id <= upper
    ).order_by(Delivery.delivery_id).limit(PAGE_SIZE + 1).execution_options(populate_existing=True))).scalars())
    frames = []
    page = rows[:PAGE_SIZE]
    task_ids = sorted({delivery.task_id for delivery in page})
    if task_ids:
        bind = db.get_bind()
        if bind.dialect.name == "postgresql":
            room_ids = sorted(
                (await db.execute(
                    select(A2ATask.room_id).where(
                        A2ATask.id.in_(task_ids), A2ATask.room_id.is_not(None)
                    ).distinct()
                )).scalars().all()
            )
            if room_ids:
                await db.execute(
                    select(Room.id).where(Room.id.in_(room_ids)).order_by(Room.id).with_for_update()
                )
            task_rows = (await db.execute(
                select(A2ATask).where(A2ATask.id.in_(task_ids)).order_by(A2ATask.id)
                .with_for_update().execution_options(populate_existing=True)
            )).scalars().all()
        else:
            # SQLite has no row locks; keep the historical UPDATE fencing there.
            for task_id in task_ids:
                await db.execute(update(A2ATask).where(A2ATask.id == task_id).values(event_seq=A2ATask.event_seq))
            task_rows = (await db.execute(
                select(A2ATask).where(A2ATask.id.in_(task_ids)).execution_options(populate_existing=True)
            )).scalars().all()
        tasks = {task.id: task for task in task_rows}
        fresh_rows = (await db.execute(select(Delivery).where(
            Delivery.delivery_id.in_([delivery.delivery_id for delivery in page])
        ).execution_options(populate_existing=True))).scalars().all()
        deliveries = {delivery.delivery_id: delivery for delivery in fresh_rows}
        page_tasks = [tasks[delivery.task_id] for delivery in page if delivery.task_id in tasks]
        validated = await validate_tasks_batch(db, page_tasks, agent_id, lock_rooms=True)
        for original in page:
            delivery = deliveries.get(original.delivery_id)
            task = tasks.get(original.task_id)
            if not delivery or not task or task.id not in validated or delivery.target_room != task.room_id:
                continue
            agent_row, source = validated[task.id]
            if task.status == "canceled" and delivery.state != "cancel_ack":
                frames.extend(frame for _, frame in await cancel_deliveries(db, task.id))
            elif delivery.state == "pending":
                frame = await _offer_locked(db, delivery, task, agent_row, source)
                if frame:
                    frames.append(frame)
            elif (task.status in ACTIVE_STATUSES and delivery.state == "acked"
                  and aware(delivery.lease_until) <= now()):
                frame = await _expire_locked(db, delivery, task, now())
                if frame:
                    frames.append(frame)
    next_cursor = None
    if len(rows) > PAGE_SIZE:
        data = {"agent": agent_id, "after": rows[PAGE_SIZE - 1].delivery_id, "upper": upper}
        next_cursor = "snap1:" + base64.urlsafe_b64encode(json.dumps(data, separators=(",", ":")).encode()).decode()
    return frames, next_cursor

async def _expire_locked(db, delivery, task, stamp):
    if task.status not in ACTIVE_STATUSES:
        return None
    changed = await db.execute(update(Delivery).execution_options(synchronize_session=False).where(
        Delivery.delivery_id == delivery.delivery_id, Delivery.state == "acked",
        Delivery.lease_until <= stamp,
    ).values(state="uncertain", updated_at=stamp))
    if changed.rowcount != 1:
        return None
    attributes.set_committed_value(delivery, "state", "uncertain")
    attributes.set_committed_value(delivery, "updated_at", stamp)
    await TaskService.pause_task(db, task.id, "lease_expired")
    await _append_event(db, task.id, "delivery_uncertain", {"reason": "lease_expired"})
    metrics.increment("delivery.expired")
    return {"v": 1, "type": "task_uncertain", "task_id": task.id,
            "delivery_id": delivery.delivery_id, "attempt": delivery.attempt}


async def expire_delivery(db, delivery_id, stamp=None):
    """Caller owns transaction. Parent lock and CAS make concurrent sweepers idempotent.

    Housekeeping intentionally does not require a live runner or current room permissions.
    No output is persisted, no unknown external action is restarted.
    """
    stamp = stamp or now()
    delivery = await db.get(Delivery, delivery_id, populate_existing=True)
    if not delivery:
        return None
    task = await _lock_task_row(db, delivery.task_id)
    if task is None:
        return None
    return await _expire_locked(db, delivery, task, stamp)

async def _finish_sender_and_parent(db, agent_id, message_id):
    if message_id is not None:
        r = (await db.execute(select(User.username, Message).select_from(User).outerjoin(Message, Message.id == message_id).where(User.id == agent_id))).first()
        return (r[0], r[1]) if r is not None else (None, None)
    return await db.scalar(select(User.username).where(User.id == agent_id)), None


async def finish(db, agent_id, connection_id, raw, content, message_kind):
    """Serialize result with cancellation before persisting or broadcasting any body."""
    delivery, task = await authorize(db, agent_id, raw)
    task = await _lock_task_row(db, task.id)
    if task is None:
        raise DeliveryDenied()
    stamp = now()
    changed = await db.execute(update(Delivery).execution_options(synchronize_session=False).where(
        Delivery.delivery_id == delivery.delivery_id, Delivery.state == "acked",
        Delivery.lease_owner == connection_id, Delivery.lease_until > stamp,
        Delivery.attempt == raw["attempt"],
    ).values(state="completed", updated_at=stamp))
    if changed.rowcount != 1:
        raise DeliveryDenied()
    # TaskService obtains the task row write lock in this same transaction.
    _, _, result = await TaskService.complete_task(db, task.id, [{"type": message_kind, "content": content}])
    if result != "completed":
        raise DeliveryDenied()
    sender_name, parent = await _finish_sender_and_parent(db, agent_id, delivery.message_id)
    if sender_name is None:
        raise DeliveryDenied()
    parent_id = delivery.message_id if parent is not None and parent.room_id == task.room_id else None
    message = Message(room_id=task.room_id, sender_id=agent_id, sender_type="agent",
                      sender_name=sender_name, content=content,
                      msg_type=message_kind, parent_id=parent_id)
    db.add(message)
    await db.flush()
    return message

async def finish_legacy(db, agent_id, task_id, target_room, content, message_kind):
    """Unversioned existing tasks retain permissions, but result/body commit is atomic."""
    task = await db.get(A2ATask, task_id, populate_existing=True)
    agent, _source = await validate_task(db, task, agent_id, lock_rooms=True)
    if task.room_id != target_room:
        raise DeliveryDenied()
    _, _, result = await TaskService.complete_task(db, task_id, [{"type": message_kind, "content": content}])
    if result != "completed":
        raise DeliveryDenied()
    message = Message(room_id=task.room_id, sender_id=agent_id, sender_type="agent",
                      sender_name=agent.username,
                      content=content, msg_type=message_kind, parent_id=task.source_message_id)
    db.add(message)
    await db.flush()
    return message
