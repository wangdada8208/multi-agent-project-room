"""Bounded routine, workstream, and websocket contracts from Wave 177A."""

from collections import defaultdict
from dataclasses import dataclass, replace
import json
import math

from model67util import SourceCase, TransitionCase

MODEL = "wave177a-backend-routines-workstream-ws"
ENGINE = "backend/app/routines/engine.py"
RUNNER = "backend/app/routines/runner.py"
ROUTES = "backend/app/routines/routes.py"
SCHEMAS = "backend/app/routines/schemas.py"
ROOM_SETTINGS = "backend/app/api/rooms.py"
CODEC = "backend/app/activity/workstream_codec.py"
PROJECTION = "backend/app/activity/workstream_projection.py"
STORAGE = "backend/app/activity/workstream_storage.py"
WS = "backend/app/ws/connection_manager.py"


def cases(path, fragments, step, rows, *, actions=("evaluate",), gap=350):
    for name, initial, expected, mutation in rows:
        def transition(state, action, broken, mutation=mutation):
            return step(state, action, mutation if broken else "")

        source = SourceCase(name, f"{name} yields {expected!r}", mutation, fragments, gap)
        yield TransitionCase(path, source, initial, actions, transition, expected)


DAY = 1440


def next_slot(state, action, mutation):
    period, offset, weekday_only, minute, previous, monotonic = state
    minute += int(action)
    slot = offset + ((minute - offset) // period) * period
    if slot < minute or (slot == minute and mutation != "inclusive next slot"):
        slot += period
    while weekday_only and (slot // DAY) % 7 >= 5 and mutation != "include weekends":
        slot += period
    return period, offset, weekday_only, minute, slot, monotonic and (previous is None or slot >= previous)


def schedule_cases():
    for kind, period, offset, fragments in (
        ("daily", DAY, 9 * 60, ('if kind == "daily":', "candidate = after.replace(hour=hour, minute=0)", "candidate > after else candidate + timedelta(days=1)")),
        ("weekly", 7 * DAY, 4 * DAY + 9 * 60, ("delta = (weekday - after.weekday()) % 7", "candidate > after else candidate + timedelta(days=7)")),
        ("interval", 13 * 60, 0, ('if kind == "interval_hours":', "k = (after - _EPOCH) // step", "if candidate <= after:", "candidate += step")),
    ):
        # Three clocks on either side of a slot all cross the same boundary.
        for elapsed, first in ((0, 2), (1, 1), (2, 0)):
            start = offset + 3 * period - 2
            boundary = start + 2
            yield from cases(ENGINE, ("def next_slot(", *fragments), next_slot, (
                (f"{kind}-slot-crossing-{elapsed}", (period, offset, False, start, None, True),
                 (period, offset, False, boundary, boundary + period, True), "inclusive next slot"),
            ), actions=(str(first), str(elapsed)), gap=1500)
    for day, next_day in ((4, 7), (5, 7), (6, 7), (11, 14), (12, 14), (13, 14)):
        start = day * DAY + 9 * 60 - (day % 7 != 4)
        yield from cases(ENGINE, ('if kind == "weekdays":', "for delta in range(8):",
                                  "if candidate > after and candidate.weekday() < 5:"),
                         next_slot, (
            (f"weekdays-skip-weekend-day-{day}", (DAY, 540, True, start - 1, None, True),
             (DAY, 540, True, start, next_day * DAY + 540, True), "include weekends"),
        ), actions=("0", "1"))


def cadence_schema(value, _, mutation):
    if value is None:
        return "rejected" if mutation != "object" else "accepted"
    value = dict(value)
    if value.keys() - {"kind", "hour", "weekday", "interval_hours"} and mutation != "keys":
        return "rejected"
    kind = value.get("kind")
    if kind not in ("daily", "weekdays", "weekly", "interval_hours"):
        return "rejected" if mutation != "kind" else "accepted"
    for field, required, low, high in (
        ("hour", kind != "interval_hours", 0, 23),
        ("weekday", kind == "weekly", 0, 6),
        ("interval_hours", kind == "interval_hours", 1, 168),
    ):
        item = value.get(field)
        if required:
            if mutation == "exclusive edge" and type(item) is int and item in (low, high):
                return "rejected"
            if (type(item) is not int or not low <= item <= high) and mutation != field:
                return "rejected"
        elif item is not None and mutation != field:
            return "rejected"
    return "accepted"


def schema_cases():
    yield from cases(SCHEMAS, ("def validate_cadence(", "if not isinstance(value, dict):"),
                     cadence_schema, (("cadence-requires-object", None, "rejected", "object"),))
    daily = {"kind": "daily", "hour": 9}
    for name, changes, guard, mutation in (
        ("extra-key", {"repeat": True}, "k not in _CADENCE_KEYS", "keys"),
        ("unknown-kind", {"kind": "hourly"}, "kind not in CADENCE_KINDS", "kind"),
        ("day-hour-boolean", {"hour": True}, "not _is_int(hour) or not 0 <= hour <= 23", "hour"),
        ("day-hour-negative", {"hour": -1}, "not _is_int(hour) or not 0 <= hour <= 23", "hour"),
        ("day-hour-over", {"hour": 24}, "not _is_int(hour) or not 0 <= hour <= 23", "hour"),
        ("day-with-weekday", {"weekday": 0}, "elif weekday is not None:", "weekday"),
        ("day-with-interval", {"interval_hours": 2}, "elif interval is not None:", "interval_hours"),
        ("weekly-weekday-missing", {"kind": "weekly"}, "not _is_int(weekday) or not 0 <= weekday <= 6", "weekday"),
        ("weekly-weekday-over", {"kind": "weekly", "weekday": 7}, "not _is_int(weekday) or not 0 <= weekday <= 6", "weekday"),
        ("weekly-weekday-string", {"kind": "weekly", "weekday": "2"}, "not _is_int(weekday) or not 0 <= weekday <= 6", "weekday"),
        ("interval-with-hour", {"kind": "interval_hours", "interval_hours": 1}, "elif hour is not None:", "hour"),
        ("interval-below-one", {"kind": "interval_hours", "hour": None, "interval_hours": 0}, "not _is_int(interval) or not 1 <= interval <= 168", "interval_hours"),
        ("interval-over-week", {"kind": "interval_hours", "hour": None, "interval_hours": 169}, "not _is_int(interval) or not 1 <= interval <= 168", "interval_hours"),
        ("interval-missing", {"kind": "interval_hours", "hour": None}, "not _is_int(interval) or not 1 <= interval <= 168", "interval_hours"),
    ):
        yield from cases(SCHEMAS, ("def validate_cadence(", guard, "raise _reject("), cadence_schema, (
            (f"cadence-{name}", tuple((daily | changes).items()), "rejected", mutation),
        ), gap=1600)
    for field, kind, edge, guard in (
        ("hour", "daily", 0, "0 <= hour <= 23"),
        ("hour", "weekdays", 23, "0 <= hour <= 23"),
        ("weekday", "weekly", 0, "0 <= weekday <= 6"),
        ("weekday", "weekly", 6, "0 <= weekday <= 6"),
        ("interval_hours", "interval_hours", 1, "1 <= interval <= 168"),
        ("interval_hours", "interval_hours", 168, "1 <= interval <= 168"),
    ):
        value = {"kind": kind, "hour": None if kind == "interval_hours" else 9, field: edge}
        yield from cases(SCHEMAS, (guard, "return value"), cadence_schema, (
            (f"cadence-{kind}-{field}-allows-{edge}", tuple(value.items()), "accepted", "exclusive edge"),
        ), gap=1050)


def enabled_step(state, action, mutation):
    enabled, version, observations = state
    if action in ("pause", "resume"):
        enabled = action == "resume" if mutation != "toggle on write" else not enabled
        return enabled, version + 1, observations
    scheduled = enabled is not False or mutation == "ignore disabled"
    return enabled, version, (*observations, scheduled)


@dataclass(frozen=True)
class RoomRun:
    slot_age: int = 0
    owner: str | None = None
    ledger: bool = False
    pending: bool = False
    dispatched: tuple[str, ...] = ()
    notice: tuple[str, ...] = ()


def room_tick(state, action, mutation):
    actor, event = action.split(":")
    if event == "enter":
        if state.owner is not None and mutation != "omit lock":
            return state
        return replace(state, owner=actor)
    if state.owner != actor:
        return state
    if event == "run":
        if state.slot_age >= (11 if mutation == "inclusive grace" else 10):
            return state
        if state.ledger and mutation != "skip ledger check":
            return state
        notice = (*state.notice, actor) if mutation == "notify before commit" else state.notice
        return replace(state, pending=True, notice=notice)
    if event == "rollback":
        return replace(state, owner=None, pending=False)
    if state.pending:
        notice = state.notice if mutation == "notify before commit" else (*state.notice, actor)
        return replace(state, owner=None, pending=False, ledger=True,
                       dispatched=(*state.dispatched, actor), notice=notice)
    return replace(state, owner=None)


def routine_cases():
    yield from cases(ROUTES, ('"next_run_at": (', 'next_slot(routine["cadence"], now).isoformat()',
                              'if routine.get("enabled", True) else None'), enabled_step, (
        ("paused-next-time-null", (False, 1, ()), (False, 1, (False,)), "ignore disabled"),
    ))
    yield from cases(RUNNER, ('if not routine.get("enabled", True):', "continue", "slot = prev_slot"), enabled_step, (
        ("runner-does-not-attempt-paused", (False, 1, ()), (False, 1, (False,)), "ignore disabled"),
    ))
    settings_write = ("validate_room_settings_payload(payload.settings)", "room.settings_json = payload.settings",
                      "room.settings_version += 1", "await db.commit()")
    yield from cases(ROOM_SETTINGS, settings_write,
                     enabled_step, (
        ("writing-paused-definition-twice-keeps-paused", (True, 1, ()), (False, 3, (False,)), "toggle on write"),
    ), actions=("pause", "pause", "tick"))
    yield from cases(ROOM_SETTINGS, settings_write,
                     enabled_step, (
        ("writing-enabled-definition-twice-keeps-enabled", (False, 1, ()), (True, 3, (True,)), "toggle on write"),
    ), actions=("resume", "resume", "tick"))
    # Same-room contention blocks only the second entry while the first owns the lock.
    for first, second in (("a", "b"), ("b", "a")):
        yield from cases(RUNNER, ("async with self._lock_for(room_id):", "room = await self._load_room",
                                  "await db.commit()"), room_tick, (
            (f"room-lock-preserves-{first}-commit", RoomRun(), RoomRun(ledger=True, dispatched=(first,), notice=(first,)), "omit lock"),
        ), actions=(f"{first}:enter", f"{first}:run", f"{second}:enter", f"{first}:commit"), gap=1800)
        yield from cases(ENGINE, ("existing = await db.get(ActivityEvent, event_id, populate_existing=True)",
                                  "if existing is not None:", 'return RoutineOutcome(status="duplicate"'), room_tick, (
            (f"scheduled-slot-deduplicates-{second}-after-{first}", RoomRun(),
             RoomRun(ledger=True, dispatched=(first,), notice=(first,)), "skip ledger check"),
        ), actions=(f"{first}:enter", f"{first}:run", f"{first}:commit",
                    f"{second}:enter", f"{second}:run", f"{second}:commit"))
    yield from cases(RUNNER, ("if stamp >= slot + GRACE:", 'summary["expired"] += 1', "continue"), room_tick, (
        ("ten-minute-grace-is-exclusive", RoomRun(slot_age=10), RoomRun(slot_age=10), "inclusive grace"),
    ), actions=("a:enter", "a:run", "a:commit"))
    for actor in ("a", "b"):
        yield from cases(RUNNER, ("await db.commit()", "except Exception:", "continue", "for channel, frame in frames:",
                                  "await connection_manager.broadcast(channel, frame)"), room_tick, (
            (f"failed-room-{actor}-commit-discards-frames", RoomRun(), RoomRun(), "notify before commit"),
        ), actions=(f"{actor}:enter", f"{actor}:run", f"{actor}:rollback"), gap=1100)
    yield from cases(RUNNER, ('if db.get_bind().dialect.name == "postgresql":', "select(Room.id, Room.settings_version)",
                             ".with_for_update()", ".with_for_update()"), room_tick, (
        ("postgres-room-row-lock-serializes-runner", RoomRun(), RoomRun(ledger=True, dispatched=("a",), notice=("a",)), "omit lock"),
    ), actions=("a:enter", "b:enter", "b:run", "a:run", "a:commit"), gap=850)


@dataclass(frozen=True)
class Dispatch:
    manual: bool = False
    exists: bool = False
    count: int = 0
    cap: int = 3
    monitoring: bool = False
    baseline: bool = True
    changed: bool = True
    seat: bool = True
    transport: str = "hub"
    sender: bool = True
    denied: bool = False


def run_outcome(state, _, mutation):
    if state.exists and mutation != "ignore existing":
        return "duplicate", ()
    if (not state.manual or mutation == "cap manual") and state.count >= state.cap and mutation != "skip cap":
        return "capped", ()
    if state.monitoring and (not state.baseline or not state.changed) and mutation != "dispatch quiet":
        return "quiet", ()
    if not state.seat and mutation != "ignore missing seat":
        return "skipped", ()
    if state.transport != "xmtp" and not state.sender and mutation != "ignore missing sender":
        return "skipped", ()
    if state.transport == "xmtp":
        return "dispatched", ("empty-task",) if mutation != "include body" else ("prompt-task",)
    if state.denied and mutation != "commit denied":
        return "skipped", ()
    return "dispatched", ("message", "prompt-task", "delivery")


def dispatch_cases():
    for name, state, expected, mutation, fragments in (
        ("existing-slot", Dispatch(exists=True), ("duplicate", ()), "ignore existing",
         ("if existing is not None:", 'return RoutineOutcome(status="duplicate"')),
        ("count-at-cap", Dispatch(count=3), ("capped", ()), "skip cap",
         ("if await _runs_today(db, room.id, routine_id, day_start) >= cap:", 'return RoutineOutcome(status="capped"')),
        ("count-above-cap", Dispatch(count=4), ("capped", ()), "skip cap",
         ("if await _runs_today(db, room.id, routine_id, day_start) >= cap:", 'return RoutineOutcome(status="capped"')),
        ("manual-bypasses-cap", Dispatch(manual=True, count=3), ("dispatched", ("message", "prompt-task", "delivery")), "cap manual",
         ("if not manual:", "if await _runs_today", 'return RoutineOutcome(status="capped"')),
        ("monitor-without-baseline", Dispatch(monitoring=True, baseline=False), ("quiet", ()), "dispatch quiet",
         ("if baseline is None:", 'return RoutineOutcome(status="quiet"')),
        ("monitor-counts-unchanged", Dispatch(monitoring=True, changed=False), ("quiet", ()), "dispatch quiet",
         ("if counts_now == baseline_counts:", 'return RoutineOutcome(status="quiet"')),
        ("missing-seat", Dispatch(seat=False), ("skipped", ()), "ignore missing seat",
         ("if seat is None or agent is None", 'return RoutineOutcome(status="skipped"')),
        ("hub-without-sender", Dispatch(sender=False), ("skipped", ()), "ignore missing sender",
         ("if sender is None:", 'return RoutineOutcome(status="skipped"')),
        ("xmtp-empty-task", Dispatch(transport="xmtp", sender=False), ("dispatched", ("empty-task",)), "include body",
         ('if room.transport == "xmtp":', 'db, query="", target_agent=agent.username')),
        ("delivery-denied-rolls-back-savepoint", Dispatch(denied=True), ("skipped", ()), "commit denied",
         ("async with db.begin_nested():", "except ds.DeliveryDenied:", 'event.status = "skipped"', "frames=[]")),
    ):
        yield from cases(ENGINE, fragments, run_outcome, (
            (f"dispatch-{name}", state, expected, mutation),
        ), gap=1850)


def redis_write(state, action, mutation):
    current, candidate, _ = state
    epoch, seq, stamp, fingerprint = candidate
    prev_epoch, prev_seq, prev_stamp, prev_fingerprint = current
    if epoch is not None and prev_epoch is not None and mutation != "prefer time":
        order = (epoch, seq)
        previous = (prev_epoch, prev_seq)
        if mutation == "compare strings":
            order = tuple(map(str, order))
            previous = tuple(map(str, previous))
        if order < previous and mutation != "allow stale":
            return current, candidate, 0
        if order == previous and mutation != "rewrite duplicate":
            return current, candidate, 2 if fingerprint == prev_fingerprint or mutation == "ignore conflict" else 0
    elif stamp < prev_stamp or (stamp == prev_stamp and mutation == "require newer timestamp"):
        return current, candidate, 0
    return candidate, candidate, 1


def storage_cases():
    for name, current, candidate, result, mutation, fragments in (
        ("older-epoch", (2, 1, 3, "a"), (1, 99, 4, "a"), 0, "allow stale", ("if numstr_lt(candidate_epoch, remote_epoch) then", "return 0")),
        ("older-seq", (2, 3, 3, "a"), (2, 2, 4, "a"), 0, "allow stale", ("if numstr_lt(candidate_seq, remote_seq) then", "return 0")),
        ("newer-epoch", (2, 99, 3, "a"), (3, 1, 2, "a"), 1, "prefer time", ("if candidate_epoch == remote_epoch then", "elseif remote_updated_at then")),
        ("newer-seq", (2, 1, 3, "a"), (2, 2, 2, "a"), 1, "prefer time", ("if numstr_lt(candidate_seq, remote_seq) then", "elseif remote_updated_at then")),
        ("idempotent", (2, 1, 3, "a"), (2, 1, 4, "a"), 2, "rewrite duplicate", ("if remote_fingerprint == candidate_fingerprint then", "return 2")),
        ("fingerprint-conflict", (2, 1, 3, "a"), (2, 1, 4, "b"), 0, "ignore conflict", ("if candidate_seq == remote_seq then", "if remote_fingerprint == candidate_fingerprint then", "return 0")),
        ("epoch-decimal-width", (9, 100, 3, "a"), (10, 1, 2, "b"), 1, "compare strings", ("return #left < #right", "if numstr_lt(candidate_epoch, remote_epoch) then")),
        ("sequence-decimal-width", (1, 99, 3, "a"), (1, 100, 2, "b"), 1, "compare strings", ("return #left < #right", "if numstr_lt(candidate_seq, remote_seq) then")),
        ("legacy-candidate-timestamp-tie", (2, 1, 3, "a"), (None, None, 3, "b"), 1, "require newer timestamp", ("elseif remote_updated_at then", "if numstr_lt(candidate_updated_at, remote_updated_at) then", "redis.call('SET'")),
        ("legacy-remote-timestamp-tie", (None, None, 3, "a"), (1, 1, 3, "b"), 1, "require newer timestamp", ("elseif remote_updated_at then", "if numstr_lt(candidate_updated_at, remote_updated_at) then", "redis.call('SET'")),
        ("both-legacy-timestamp-tie", (None, None, 3, "a"), (None, None, 3, "b"), 1, "require newer timestamp", ("elseif remote_updated_at then", "if numstr_lt(candidate_updated_at, remote_updated_at) then", "redis.call('SET'")),
    ):
        yield from cases(STORAGE, fragments, redis_write, (
            (f"redis-{name}", (current, candidate, None), (candidate if result == 1 else current, candidate, result), mutation),
        ), gap=1450)


def _reject_nonfinite(value):
    raise ValueError(value)


def stored_wire(state, _, mutation):
    raw, seat = state
    try:
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8", errors="replace" if mutation == "replace unicode" else "strict")
        data = json.loads(raw, parse_constant=lambda value: float(value) if mutation == "accept nonfinite" else _reject_nonfinite(value))
    except (ValueError, TypeError):
        return None
    if not isinstance(data, dict) or (data.get("seat_id") != seat and mutation != "ignore seat"):
        return None
    version, stamp, count, epoch, seq, fingerprint = (
        data.get(key) for key in ("v", "updated_at", "collapsed_heartbeats", "epoch", "seq", "fingerprint")
    )
    if (version != 1 and mutation != "accept version"
        or (type(stamp) is not int or not 0 < stamp < 2**63) and mutation != "accept timestamp"
        or (type(count) is not int or count < 1) and mutation != "accept count"
        or len(fingerprint) != 64 and mutation != "accept fingerprint"
        or (epoch is None) != (seq is None) and mutation != "accept half pair"):
        return None
    return data["seat_id"]


def codec_cases():
    wire = {"v": 1, "seat_id": "seat", "work_state": "working", "phase_code": "editing",
            "current_action": "Working", "next_step": "Review", "updated_at": 1,
            "collapsed_heartbeats": 1, "fingerprint": "a" * 64}
    for name, changes, fragment, mutation in (
        ("wrong-version", {"v": 2}, "v: Literal[1]", "accept version"),
        ("time-zero", {"updated_at": 0}, "updated_at: int = Field(strict=True, gt=0, le=2**63 - 1)", "accept timestamp"),
        ("time-overflow", {"updated_at": 2**63}, "updated_at: int = Field(strict=True, gt=0, le=2**63 - 1)", "accept timestamp"),
        ("time-boolean", {"updated_at": True}, "updated_at: int = Field(strict=True, gt=0, le=2**63 - 1)", "accept timestamp"),
        ("heartbeat-zero", {"collapsed_heartbeats": 0}, "collapsed_heartbeats: int = Field(strict=True, ge=1)", "accept count"),
        ("heartbeat-string", {"collapsed_heartbeats": "1"}, "collapsed_heartbeats: int = Field(strict=True, ge=1)", "accept count"),
        ("fingerprint-short", {"fingerprint": "a" * 63}, "fingerprint: str = Field(min_length=64, max_length=64)", "accept fingerprint"),
        ("fingerprint-long", {"fingerprint": "a" * 65}, "fingerprint: str = Field(min_length=64, max_length=64)", "accept fingerprint"),
        ("epoch-without-seq", {"epoch": 1}, "if (self.epoch is None) != (self.seq is None):", "accept half pair"),
        ("seq-without-epoch", {"seq": 1}, "if (self.epoch is None) != (self.seq is None):", "accept half pair"),
        ("foreign-seat", {"seat_id": "other"}, 'data.get("seat_id") != seat_id', "ignore seat"),
    ):
        yield from cases(CODEC, (fragment,), stored_wire, (
            (f"codec-rejects-{name}", (json.dumps(wire | changes), "seat"), None, mutation),
        ))
    raw = '{"updated_at": Infinity,' + json.dumps(wire)[1:]
    yield from cases(CODEC, ("json_text_has_nonfinite_number(raw)", "data = json.loads(raw)"), stored_wire, (
        ("codec-rejects-infinite-json", (raw, "seat"), None, "accept nonfinite"),
    ))
    wire_with_invalid_utf8 = json.dumps(wire).encode().replace(b"Working", b"Working\xff")
    yield from cases(CODEC, ('raw = raw.decode("utf-8")', "except (TypeError, ValueError, UnicodeDecodeError, json.JSONDecodeError):"),
                     stored_wire, (("codec-rejects-invalid-utf8", (wire_with_invalid_utf8, "seat"), None, "replace unicode"),))


def project(state, _, mutation):
    base, metadata, activity, seat_name = state
    if metadata and mutation != "drop metadata":
        status, phase, stamp, count = metadata
    else:
        status, stamp = base
        status = "review" if status == "needs_review" and mutation != "keep internal state" else status
        phase = {"blocked": "blocked_input", "review": "awaiting_review", "idle": "idle"}.get(status)
        if mutation == "default phase":
            phase = "idle" if phase is None else None
        count = 0
    if activity is not None:
        stamp = activity if mutation == "overwrite timestamp" else max(stamp, activity)
    seat_name = seat_name or ("Assistant" if mutation != "leave name blank" else "")
    return status, phase, stamp, count, seat_name


def sort_views(state, _, mutation):
    priority = {"blocked": 0, "review": 1, "working": 2, "idle": 3}
    return tuple(view[0] for view in sorted(state, key=lambda view: (
        0 if mutation == "sort by time first" else priority[view[1]],
        (view[2] or 0) * (1 if mutation == "oldest first" else -1),
        "" if mutation == "omit seat tie breaker" else view[0],
    )))


def projection_cases():
    for public, internal, phase in (("blocked", "blocked", "blocked_input"), ("review", "needs_review", "awaiting_review"),
                                   ("idle", "idle", "idle"), ("working", "working", None)):
        yield from cases(PROJECTION, ("def _fallback_phase(", "def build_workstream_view(",
                                      "phase = _fallback_phase(state)"), project, (
            (f"projection-fallback-{public}", ((internal, 4), None, None, "A"), (public, phase, 4, 0, "A"),
             "keep internal state" if public == "review" else "default phase"),
        ), gap=1650)
    yield from cases(PROJECTION, ("if metadata is not None:", "phase = metadata.phase_code",
                                  "collapsed = metadata.collapsed_heartbeats"), project, (
        ("projection-uses-metadata-over-base", (("idle", 1), ("working", "editing", 3, 2), None, "A"),
         ("working", "editing", 3, 2, "A"), "drop metadata"),
    ), gap=600)
    for source in ("base", "metadata"):
        yield from cases(PROJECTION, ("if latest_activity_ns is not None:", "updated_ns = max(updated_ns, latest_activity_ns)"), project, (
            (f"projection-older-activity-preserves-{source}-time",
             (("idle", 4), ("idle", "idle", 4, 0) if source == "metadata" else None, 2, "A"),
             ("idle", "idle", 4, 0, "A"), "overwrite timestamp"),
        ))
    yield from cases(PROJECTION, ('clean_seat_name = normalize_visible_name(seat_name) or "Assistant"',), project, (
        ("projection-blank-name-fallback", (("idle", 0), None, None, ""), ("idle", "idle", 0, 0, "Assistant"), "leave name blank"),
    ))
    sort_fragments = ("_WORK_STATE_PRIORITY[view.work_state], -timestamp, view.seat_id", "return sorted(views, key=key)")
    for earlier, later in (("blocked", "review"), ("blocked", "working"), ("blocked", "idle"),
                           ("review", "working"), ("review", "idle"), ("working", "idle")):
        yield from cases(PROJECTION, sort_fragments, sort_views, (
            (f"sort-{earlier}-before-{later}", (("b", later, 3), ("a", earlier, 1)), ("a", "b"), "sort by time first"),
        ))
    for state in ("blocked", "review", "working", "idle"):
        yield from cases(PROJECTION, sort_fragments, sort_views, (
            (f"sort-{state}-newest-first", (("a", state, None), ("b", state, 3)), ("b", "a"), "oldest first"),
            (f"sort-{state}-equal-timestamp-by-id", (("b", state, 3), ("a", state, 3)), ("a", "b"), "omit seat tie breaker"),
        ))


@dataclass(frozen=True)
class SocketRegistries:
    socket_fields: frozenset[str]
    rooms: tuple[tuple[str, tuple[str, ...], tuple[str, ...], bool], ...]
    participant: str | None = None


def disconnect(state, action, mutation):
    named_room = action
    socket_fields = frozenset(field for field in state.socket_fields if field == mutation)
    rooms = []
    removed = None
    # The named room supplies the return participant before the other rooms.
    for room, sockets, participants, batch in sorted(state.rooms, key=lambda room: room[0] != named_room):
        if room == named_room or ("target" in sockets and mutation != "skip other room"):
            if "target" in participants and removed is None:
                removed = room
            sockets = tuple(item for item in sockets if item != "target" or mutation == "retain socket")
            participants = tuple(item for item in participants if item != "target" or mutation == "retain participant")
            if not sockets and mutation != "retain room":
                continue
        rooms.append((room, sockets, participants, batch))
    return SocketRegistries(socket_fields, tuple(sorted(rooms)), removed)


def encode_socket(state, _, mutation):
    def finite(value):
        if isinstance(value, float):
            return math.isfinite(value)
        if isinstance(value, tuple):
            return all(finite(item) for item in value)
        return True
    return "encoded" if finite(state) or mutation == "allow nonfinite" else "rejected"


def websocket_cases():
    fields = frozenset({"online", "authorization", "credential", "identity"})
    room = ("real", ("target",), ("target",), True)
    for field, fragment in (
        ("online", "self.online.pop(websocket, None)"),
        ("authorization", "self._authorization_checks.pop(websocket, None)"),
        ("credential", "self._credential_contexts.pop(websocket, None)"),
        ("identity", "self._connection_identities.pop(websocket, None)"),
    ):
        yield from cases(WS, ("def disconnect(", fragment), disconnect, (
            (f"disconnect-reaps-{field}", SocketRegistries(fields, (room,)), SocketRegistries(frozenset(), (), "real"), field),
        ), actions=("real",))
    yield from cases(WS, ("self._connections[room_id].discard(websocket)", "if not self._connections[room_id]:",
                          "self._connections.pop(room_id, None)", "self._participants.pop(room_id, None)",
                          "self._batch_authorization_checks.pop(room_id, None)"), disconnect, (
        ("disconnect-last-prunes-room-registries", SocketRegistries(fields, (room,)), SocketRegistries(frozenset(), (), "real"), "retain room"),
    ), actions=("real",))
    shared = ("real", ("target", "peer"), ("target", "peer"), True)
    remaining = ("real", ("peer",), ("peer",), True)
    for named in ("real", "wrong"):
        wrong = named == "wrong"
        fragments = ("for other_room_id in list(self._connections):", "self._connections[other_room_id].discard(websocket)",
                     "other_participant = self._participants[other_room_id].pop(websocket, None)") if wrong else (
                         "self._connections[room_id].discard(websocket)", "participant = self._participants[room_id].pop(websocket, None)")
        yield from cases(WS, fragments, disconnect, (
            (f"disconnect-{named}-keeps-peer-and-batch-hook", SocketRegistries(fields, (shared,)),
             SocketRegistries(frozenset(), (remaining,), "real"), "skip other room" if wrong else "retain participant"),
        ), actions=(named,))
    yield from cases(WS, ("if not self._connections[other_room_id]:", "self._batch_authorization_checks.pop(other_room_id, None)"),
                     disconnect, (
        ("wrong-room-last-peer-prunes-real-room", SocketRegistries(fields, (room,)), SocketRegistries(frozenset(), (), "real"), "retain room"),
    ), actions=("wrong",))
    yield from cases(WS, ("self._connections[room_id].discard(websocket)", "if not self._connections[room_id]:"),
                     disconnect, (
        ("disconnect-replay-has-no-participant", SocketRegistries(fields, (room,)), SocketRegistries(frozenset(), ()), "retain socket"),
    ), actions=("real", "real"))
    for label, value in (("nan", math.nan), ("infinity", math.inf), ("negative-infinity", -math.inf)):
        for shape, payload in (("flat", (value,)), ("nested", ((value,),))):
            yield from cases(WS, ("def _encode_payload(", "if json_tree_has_nonfinite_number(payload):",
                                  'raise ValueError("non-finite JSON number")', "return json.dumps(payload"),
                             encode_socket, ((f"ws-rejects-{shape}-{label}", payload, "rejected", "allow nonfinite"),))


TRANSITIONS = (
    *schedule_cases(), *schema_cases(), *routine_cases(), *dispatch_cases(),
    *storage_cases(), *codec_cases(), *projection_cases(), *websocket_cases(),
)
SOURCE_CASES = defaultdict(list)
for transition in TRANSITIONS:
    SOURCE_CASES[transition.path].append(transition.source)


def run_checks(*, mutate=False):
    return [transition.run(MODEL, mutate=mutate) for transition in TRANSITIONS]
