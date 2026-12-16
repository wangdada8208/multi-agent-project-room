"""Wave 183A bounded database-write and room-composer contracts.

Database inputs classify locked reads and statement outcomes. Browser inputs
classify DOM events and clipboard completions. The models perform no I/O.
"""

from collections import defaultdict
from itertools import product

from model67util import SourceCase, TransitionCase

MODEL = "wave183a-backend174b-frontend176c-cas-knowledge-composer"
TASK = "backend/app/a2a/task_service.py"
ROOM = "backend/app/api/rooms.py"
SEAT = "backend/app/helper/service_seats.py"
WORK = "backend/app/helper/service_work_states.py"
DOC = "backend/app/knowledge/service.py"
COMPOSER = "frontend/src/components/room/Composer.tsx"
COPY = "frontend/src/components/room/useCopyFeedback.ts"


def cases(path, family, fragments, step, rows, *, gap=450):
    for name, initial, actions, expected, fault in rows:
        def transition(state, action, mutate, fault=fault):
            return step(state, action, fault if mutate else None)

        source = SourceCase(
            f"{family}-{name}", f"{family} {name} yields {expected!r}", fault, fragments, gap,
        )
        yield TransitionCase(path, source, initial, actions, transition, expected)


ACTIVE = ("submitted", "working", "input_required", "queued")
TERMINAL = ("completed", "failed", "canceled")
DISCARD = {
    ("completed", "failed"): "late_result_discarded",
    ("completed", "canceled"): "late_result_discarded",
    ("failed", "canceled"): "late_failure_discarded",
}


def terminal_step(state, action, fault):
    status, payload, outcomes = state
    target, supplied = action.split(":")
    if target == "completed" and supplied == "nonfinite" and fault != "skip finite result check":
        return status, payload, (*outcomes, ("nonfinite", None))
    if status is None:
        return status, payload, (*outcomes, ("not_found" if fault != "report missing as invalid" else "invalid_state", None))
    if status in ACTIVE or (fault == "allow terminal overwrite" and status in TERMINAL):
        event = None if fault == "discard returned row" else f"task_{target}"
        if target != "canceled":
            payload = supplied
        return target, payload, (*outcomes, (target, event))
    event = DISCARD.get((target, status))
    if event:
        return status, payload, (*outcomes, (f"{status}_overridden_rejected", event))
    result = f"already_{status}" if status in TERMINAL else f"invalid_state_{status}"
    return status, payload, (*outcomes, (result, None))


def terminal_cases():
    methods = {"completed": "complete", "failed": "fail", "canceled": "cancel"}
    for target, method in methods.items():
        fragments = (
            f"async def {method}_task(", "A2ATask.id == task_id,", "A2ATask.status.in_(ACTIVE_STATUSES),",
            f'status="{target}",', ".returning(A2ATask)", "res = await session.execute(stmt)",
            "task = res.scalars().first()", "if task is not None:", "await session.flush()",
            f'event_type="task_{target}"',
        )
        rows = []
        action = f"{target}:new"
        for status in ACTIVE:
            payload = "old" if target == "canceled" else "new"
            rows.append((status, (status, "old", ()), (action,),
                         (target, payload, ((target, f"task_{target}"),)), "discard returned row"))
        yield from cases(TASK, f"task-{method}-returning", fragments, terminal_step, rows, gap=740)
        fallback = (
            f"async def {method}_task(", "task = res.scalars().first()", f'event_type="task_{target}"',
            "task = await session.get(A2ATask, task_id)", 'return None, None, "not_found"',
        )
        rows = [("missing", (None, "old", ()), (action,),
                 (None, "old", (("not_found", None),)), "report missing as invalid")]
        for status in TERMINAL:
            event = DISCARD.get((target, status))
            end = f"{status}_overridden_rejected" if event else f"already_{status}"
            rows.append((status, (status, "old", ()), (action,),
                         (status, "old", ((end, event),)), "allow terminal overwrite"))
        yield from cases(TASK, f"task-{method}-cas-miss", fallback, terminal_step, rows, gap=1050)
        for loser, losing_method in methods.items():
            losing_event = DISCARD.get((loser, target))
            losing_result = f"{target}_overridden_rejected" if losing_event else f"already_{target}"
            loser_fragments = (
                f"async def {losing_method}_task(", "A2ATask.status.in_(ACTIVE_STATUSES),",
                ".returning(A2ATask)", "task = res.scalars().first()",
                "task = await session.get(A2ATask, task_id)",
                f'return task, {"event" if losing_event else "None"}, "{losing_result}"',
            )
            winner_payload = "old" if target == "canceled" else "first"
            expected = (target, winner_payload, ((target, f"task_{target}"), (losing_result, losing_event)))
            yield from cases(TASK, f"task-{method}-before-{losing_method}", loser_fragments, terminal_step, (
                (status, (status, "old", ()), (f"{target}:first", f"{loser}:second"), expected, "allow terminal overwrite")
                for status in ACTIVE
            ), gap=1550)
    yield from cases(TASK, "task-finite-result-before-execute", (
        "async def complete_task(", "if json_tree_has_nonfinite_number(result_data):",
        'raise ValueError("Task result must contain only finite JSON numbers")', "res = await session.execute(stmt)",
    ), terminal_step, (
        (status, (status, "old", ()), ("completed:nonfinite",),
         (status, "old", (("nonfinite", None),)), "skip finite result check")
        for status in (*ACTIVE, *TERMINAL)
    ), gap=700)


def room_claim(state, action, fault):
    rooms, history = state
    room_id, group_id = action.split(":")
    transport, active, bound = rooms[int(room_id)]
    if not active:
        return rooms, (*history, "missing")
    if transport != "xmtp":
        return rooms, (*history, "wrong-transport")
    if bound:
        result = "same" if bound == group_id else "conflict"
        return rooms, (*history, "conflict" if result == "same" and fault == "reject same binding" else result)
    for index, (other_transport, other_active, other_group) in enumerate(rooms):
        if str(index) != room_id and other_group == group_id and fault != "ignore live holder":
            if (other_active or fault == "include closed holder") and (
                other_transport == "xmtp" or fault == "include non-xmtp holder"
            ):
                return rooms, (*history, "conflict")
    updated = tuple((transport, active, group_id) if str(i) == room_id else room for i, room in enumerate(rooms))
    return updated, (*history, "written")


def first_claim_race(state, action, fault):
    lock, pending, bindings = state
    room, phase = action.split(":")
    other = "1" if room == "0" else "0"
    if phase == "check":
        if lock is not None and fault != "skip advisory lock":
            return state
        if other in bindings:
            return state
        return room, (*pending, room), bindings
    if room not in pending:
        return state
    return None, tuple(item for item in pending if item != room), (*bindings, room)


def room_cases():
    race_fragments = (
        "async def _xmtp_group_is_unclaimed(", 'if db.get_bind().dialect.name == "postgresql":',
        'text("SELECT pg_advisory_xact_lock(hashtextextended(:group_id, 0))")',
        "holder_id = await db.scalar(", "Room.xmtp_group_id == group_id,", "Room.id != room_id,",
        "return holder_id is None", "if not await _xmtp_group_is_unclaimed(",
        "Room.xmtp_group_id.is_(None),", "if result.rowcount == 1:", "await db.commit()",
    )
    yield from cases(ROOM, "room-group-advisory-lock-before-holder-read", race_fragments, first_claim_race, (
        (f"room-{first}-locks-first", (None, (), ()),
         (f"{first}:check", f"{other}:check", f"{first}:update", f"{other}:check", f"{other}:update"),
         (None, (), (first,)), "skip advisory lock")
        for first, other in (("0", "1"), ("1", "0"))
    ), gap=1100)
    unbound = ("xmtp", True, None)
    for group, first in product(("g1", "g2", "g3"), (0, 1)):
        occupied = ("xmtp", True, group)
        expected = (occupied, unbound) if first == 0 else (unbound, occupied)
        yield from cases(ROOM, "room-group-serialized-live-holder", (
            "async def _xmtp_group_is_unclaimed(", 'if db.get_bind().dialect.name == "postgresql":',
            'text("SELECT pg_advisory_xact_lock(hashtextextended(:group_id, 0))")', "holder_id = await db.scalar(",
            'Room.transport == "xmtp",', "Room.is_active == True,", "Room.xmtp_group_id == group_id,",
            "Room.id != room_id,", "return holder_id is None",
            "if not await _xmtp_group_is_unclaimed(db, payload.xmtp_group_id, room_id):",
            "Room.xmtp_group_id.is_(None),",
        ), room_claim, (
            (f"{group}-room-{first}-wins", ((unbound, unbound), ()), (f"{first}:{group}", f"{1-first}:{group}"),
             (expected, ("written", "conflict")), "ignore live holder"),
        ), gap=1100)
    for group in ("g1", "g2"):
        for label, transport, active, fault in (
            ("closed", "xmtp", False, "include closed holder"),
            ("non-xmtp", "hub", True, "include non-xmtp holder"),
        ):
            holder = (transport, active, group)
            yield from cases(ROOM, "room-group-ignore-nonoccupant", (
                "holder_id = await db.scalar(", 'Room.transport == "xmtp",', "Room.is_active == True,",
                "Room.xmtp_group_id == group_id,", "Room.id != room_id,", "return holder_id is None",
            ), room_claim, (
                (f"{label}-{group}", ((holder, unbound), ()), (f"1:{group}",),
                 ((holder, ("xmtp", True, group)), ("written",)), fault),
            ))
        holder = ("xmtp", True, group)
        yield from cases(ROOM, "room-group-existing-idempotent", (
            "if room.xmtp_group_id:", "if room.xmtp_group_id == payload.xmtp_group_id:", "return room.to_dict()",
            "raise _xmtp_binding_conflict()", "if not await _xmtp_group_is_unclaimed(",
        ), room_claim, ((group, ((holder,), ()), (f"0:{group}",), ((holder,), ("same",)), "reject same binding"),))


def seat_authority(state, action, fault):
    role, room, actor, sponsor = state
    if role is None:
        return False
    if (room != "open" or actor != "active") and fault != "trust stale actor or room":
        return False
    return role == "owner" or (role == "member" and (sponsor or fault == "ignore sponsor")) or (
        role == "viewer" and fault == "allow viewer"
    )


def seat_cases():
    fragments = (
        "async def _live_actor_room(", "select(Room.is_active, User.is_active)", ".join(User, User.id == user_id)",
        ".where(Room.id == room_id)", ".with_for_update(of=(Room, User))",
        "return row is not None and bool(row[0]) and bool(row[1])", "async def _can_manage_seat(",
        "await _lock_room_for_seat_lifecycle(db, seat.room_id)",
        "if perm is not None and not await _live_actor_room(db, seat.room_id, user.id):",
        'if perm is not None and perm.role == "owner":',
        '(await _seat_owner_user_id(db, seat)) == user.id',
    )
    rows = (
        (f"{role}-{room}-{actor}", (role, room, actor, True), ("manage",), False, "trust stale actor or room")
        for role, (room, actor) in product(("owner", "member"), (
            ("closed", "active"), ("missing", "active"), ("open", "disabled"), ("open", "missing"),
            ("closed", "disabled"),
        ))
    )
    yield from cases(SEAT, "seat-recheck-locked-actor-and-room", fragments, seat_authority, rows)
    yield from cases(SEAT, "seat-live-role-and-sponsor", fragments, seat_authority, (
        ("member-other-sponsor", ("member", "open", "active", False), ("manage",), False, "ignore sponsor"),
        ("viewer-own-sponsor", ("viewer", "open", "active", True), ("manage",), False, "allow viewer"),
        ("viewer-other-sponsor", ("viewer", "open", "active", False), ("manage",), False, "allow viewer"),
    ))


def work_state_write(state, action, fault):
    room, owner, seat, role = state
    if room != "open" and fault != "skip locked room":
        return "room-403"
    if owner != "active" and fault != "skip locked owner":
        return "owner-403"
    if seat in {"missing", "wrong-room", "wrong-helper"} and fault != "skip seat binding":
        return "seat-404"
    if seat in {"removed", "paused"} and fault != "skip seat lifecycle":
        return f"{seat}-409"
    if role not in {"owner", "member"} and fault != "skip locked role":
        return "role-403"
    return "store"


def work_cases():
    fragments = (
        "async def set_seat_work_state_by_helper(", "await _lock_room_for_seat_lifecycle(db, room_id)",
        "room = await db.get(Room, room_id, populate_existing=True)", "if room is None or not room.is_active:",
        "owner = await db.get(User, locked_helper.owner_user_id, populate_existing=True, with_for_update=True)",
        "if owner is None or not owner.is_active:", 'raise HTTPException(403, "Seat owner unavailable")',
        "seat = await db.get(AgentSeat, seat_id, populate_existing=True)",
        "seat.room_id != room_id or seat.helper_id != locked_helper.id",
        "if seat.removed_at is not None:", "if seat.paused_at is not None:",
        'locked_permission.role not in ("owner", "member")', "await work_state_store.set_seat_work_state(room_id, seat_id, state)",
    )
    inputs = (
        ("room-closed", ("closed", "active", "ready"), "room-403", "skip locked room"),
        ("room-missing", ("missing", "disabled", "wrong-room"), "room-403", "skip locked room"),
        ("owner-disabled", ("open", "disabled", "ready"), "owner-403", "skip locked owner"),
        ("owner-missing", ("open", "missing", "wrong-helper"), "owner-403", "skip locked owner"),
        ("seat-missing", ("open", "active", "missing"), "seat-404", "skip seat binding"),
        ("seat-moved", ("open", "active", "wrong-room"), "seat-404", "skip seat binding"),
        ("seat-transferred", ("open", "active", "wrong-helper"), "seat-404", "skip seat binding"),
        ("seat-paused", ("open", "active", "paused"), "paused-409", "skip seat lifecycle"),
        ("seat-removed", ("open", "active", "removed"), "removed-409", "skip seat lifecycle"),
    )
    yield from cases(WORK, "work-state-locked-write-recheck", fragments, work_state_write, (
        (f"{name}-{role}", (*state, role), ("report",), expected, fault)
        for (name, state, expected, fault), role in product(inputs, ("owner", "member"))
    ), gap=1000)
    yield from cases(WORK, "work-state-revalidate-permission", fragments, work_state_write, (
        (role, ("open", "active", "ready", role), ("report",), "role-403", "skip locked role")
        for role in ("viewer", "missing")
    ), gap=1000)


def knowledge_write(state, action, fault):
    author, role, transport, locked, commit = state
    if author in {"unspecified", "missing"} and fault != "skip initial author":
        return f"author-{author}"
    if role not in {"owner", "member"} and fault != "skip room role":
        return "denied"
    if transport == "xmtp" and fault != "allow hub copy of ciphertext-room body":
        return "409-body_not_on_hub"
    if locked != "active" and fault != "trust stale author":
        return "denied"
    return "commit" if commit or fault == "commit caller-owned transaction" else "flush"


def knowledge_cases():
    fragments = (
        "async def _enforce_doc_write_boundaries(", 'if room.transport == "xmtp":',
        'raise HTTPException(status_code=409, detail="body_not_on_hub")',
        "locked_author = await db.get(User, author_id, populate_existing=True, with_for_update=True)",
        "if locked_author is None or not locked_author.is_active:", 'raise PermissionDenied("No access to this room")',
        "async def create_doc(", "if author_id is None:", "if author is None:",
        'await _require_role_for_update(db, room_id, author, min_role="member")',
        "await _enforce_doc_write_boundaries(db, room, author_id)", "db.add(doc)", "if commit:", "await db.commit()", "await db.flush()",
    )
    for role in ("owner", "member"):
        rows = (
            ("encrypted-active", ("existing", role, "xmtp", "active", True), "409-body_not_on_hub", "allow hub copy of ciphertext-room body"),
            ("encrypted-inactive", ("existing", role, "xmtp", "inactive", True), "409-body_not_on_hub", "allow hub copy of ciphertext-room body"),
            ("locked-inactive", ("existing", role, "hub", "inactive", True), "denied", "trust stale author"),
            ("locked-missing", ("existing", role, "hub", "missing", False), "denied", "trust stale author"),
            ("flush-only", ("existing", role, "hub", "active", False), "flush", "commit caller-owned transaction"),
            ("no-author-id", ("unspecified", role, "hub", "active", True), "author-unspecified", "skip initial author"),
            ("no-author-row", ("missing", role, "hub", "active", True), "author-missing", "skip initial author"),
        )
        yield from cases(DOC, "knowledge-document-locked-write", fragments, knowledge_write, (
            (f"{role}-{name}", state, ("create-doc",), expected, fault)
            for name, state, expected, fault in rows
        ), gap=650)


def composer_keyboard(state, action, fault):
    intent, composing, prevented, modifiers = state
    if (composing or prevented) and fault != "ignore keyboard guard":
        return intent, False
    if action == "KeyM" and (modifiers == "alt" or fault == "ignore shortcut modifiers"):
        return ("handoff" if intent == "chat" else "chat"), True
    return intent, False


def composer_radio(state, action, fault):
    intent, focus = state
    if action not in {"ArrowLeft", "ArrowRight", "Home", "End"}:
        return intent, focus
    target = "chat" if action in {"Home", "ArrowLeft"} else "handoff"
    return target, focus if fault == "leave focus on original radio" else target


def composer_surface(state, action, fault):
    intent, sending, text, attachment, disabled, online = state
    surface = "wb-composer--handoff" if intent == "handoff" else "wb-composer"
    if fault == "use generic composer class":
        surface = "wb-composer"
    can_send = bool(text.strip() or attachment)
    if fault == "ignore attachment-only submission":
        can_send = bool(text.strip())
    send_state = "sending" if sending else "ready" if can_send else "empty"
    if sending and fault == "label sending with intent":
        send_state = "ready"
    return surface, send_state, disabled or not online or sending or not can_send


def submit(state, action, fault):
    visible, attachment, disabled, sending, online, command, encrypted = state
    if not (visible.strip() or attachment) and fault != "allow empty submission":
        return "ignored"
    if disabled and fault != "allow disabled submission":
        return "ignored"
    if sending and fault != "allow second send":
        return "ignored"
    if not online and fault != "skip offline recovery":
        return "offline"
    if command and fault != "send a local command":
        return "intent-toggle-and-cleanup" if command == "handoff" else "local-command"
    if attachment and not encrypted and fault != "allow attachment without encrypted connection":
        return "attachment-error"
    return "encrypted-attachment" if attachment else "send-text"


def composer_cases():
    yield from cases(COMPOSER, "composer-intent-surface-and-send-state", (
        "const canSend = Boolean(text.trim() || pendingAttachment);",
        'const sendState = sending ? "sending" : canSend ? "ready" : "empty";',
        '<div className={`wb-composer${intent === "handoff" ? " wb-composer--handoff" : ""}`}>',
        'className={`wb-send wb-send--${sendState}${intent === "handoff" ? " wb-send--handoff" : ""}`}',
        "data-state={sendState}", "disabled={disabled || !online || sending || !canSend}",
    ), composer_surface, (
        ("handoff-empty", ("handoff", False, "", False, False, True), ("render",),
         ("wb-composer--handoff", "empty", True), "use generic composer class"),
        ("handoff-ready", ("handoff", False, "text", False, False, True), ("render",),
         ("wb-composer--handoff", "ready", False), "use generic composer class"),
        ("handoff-disabled", ("handoff", False, "text", False, True, True), ("render",),
         ("wb-composer--handoff", "ready", True), "use generic composer class"),
        ("chat-attachment-only", ("chat", False, " ", True, False, True), ("render",),
         ("wb-composer", "ready", False), "ignore attachment-only submission"),
        ("chat-sending", ("chat", True, "text", False, False, True), ("render",),
         ("wb-composer", "sending", True), "label sending with intent"),
        ("handoff-sending", ("handoff", True, "text", False, False, True), ("render",),
         ("wb-composer--handoff", "sending", True), "label sending with intent"),
    ), gap=10500)
    yield from cases(COMPOSER, "composer-alt-m-input", (
        "if (e.defaultPrevented || composing || e.nativeEvent.isComposing || e.keyCode === 229) return;",
        'if (e.code === "KeyM" && e.altKey && !e.ctrlKey && !e.metaKey && !e.shiftKey)',
        "e.preventDefault();", 'setIntent((current) => current === "chat" ? "handoff" : "chat");',
    ), composer_keyboard, (
        (f"{intent}-{label}", (intent, composing, prevented, modifiers), ("KeyM",), (intent, False), fault)
        for intent, (label, composing, prevented, modifiers, fault) in product(("chat", "handoff"), (
            ("composing", True, False, "alt", "ignore keyboard guard"),
            ("prevented", False, True, "alt", "ignore keyboard guard"),
            ("no-alt", False, False, "none", "ignore shortcut modifiers"),
            ("alt-shift", False, False, "alt-shift", "ignore shortcut modifiers"),
            ("alt-control", False, False, "alt-control", "ignore shortcut modifiers"),
            ("alt-meta", False, False, "alt-meta", "ignore shortcut modifiers"),
        ))
    ))
    yield from cases(COMPOSER, "composer-radio-focus", (
        'role="radiogroup"', 'event.key !== "ArrowLeft" && event.key !== "ArrowRight"',
        'event.key === "Home" || event.key === "ArrowLeft" ? "chat" : "handoff"',
        "setIntent(next);", '`[data-intent="${next}"]`', 'aria-checked={intent === "chat"}', 'aria-checked={intent === "handoff"}',
    ), composer_radio, (
        (key, (other, other), (key,), (target, target), "leave focus on original radio")
        for key, target, other in (("Home", "chat", "handoff"), ("ArrowLeft", "chat", "handoff"),
                                   ("End", "handoff", "chat"), ("ArrowRight", "handoff", "chat"))
    ))
    yield from cases(COMPOSER, "composer-visible-submission", (
        "const visibleText = inputRef.current?.value ?? text;", "const attachment = pendingAttachment;",
        "if ((!visibleText.trim() && !attachment) || disabled || sendInFlight.current) return;",
        'if (!navigator.onLine)', 'setRecovery({ kind: "offline" });',
        'if (commandMatch.command.type === "intent.handoff")', "cleanup();", "runLocalCommand({",
        "serializeComposerSubmission({ text: visibleText.trim(), intent, recipients })",
        "if (attachment)", "if (!encrypted)", "serializeEncryptedAttachmentMessage({ text: serialized, attachment })",
    ), submit, (
        ("blank", ("  ", False, False, False, True, None, False), ("submit",), "ignored", "allow empty submission"),
        ("disabled", ("text", False, True, False, True, None, False), ("submit",), "ignored", "allow disabled submission"),
        ("already-sending", ("text", False, False, True, False, None, True), ("submit",), "ignored", "allow second send"),
        ("offline", ("text", False, False, False, False, None, False), ("submit",), "offline", "skip offline recovery"),
        ("intent-command", ("/handoff", False, False, False, True, "handoff", False), ("submit",), "intent-toggle-and-cleanup", "send a local command"),
        ("local-command", ("/later", False, False, False, True, "local", False), ("submit",), "local-command", "send a local command"),
        ("attachment-with-text", ("text", True, False, False, True, None, False), ("submit",), "attachment-error", "allow attachment without encrypted connection"),
        ("attachment-only", ("", True, False, False, True, None, False), ("submit",), "attachment-error", "allow attachment without encrypted connection"),
    ), gap=800)


def feedback_step(state, action, fault):
    generation, feedback, timeout, duration = state
    if action == "copy":
        return generation + 1, feedback, timeout, duration
    if action == "unmount":
        return generation if fault == "keep generation on unmount" else generation + 1, feedback, None, duration
    if action == "expire":
        return generation, None, None, duration
    attempt, result = action.split(":")
    if int(attempt) != generation and fault != "accept stale completion":
        return state
    if result == "copied" and fault != "apply failure timeout to success":
        delay = duration
    else:
        delay = duration if fault == "apply success timeout to failure" else 3000
    return generation, result, delay, duration


def feedback_cases():
    fragments = (
        "export function useCopyFeedback(", "const attempt = useRef(0);", "attempt.current += 1;",
        "window.clearTimeout(timer.current);", "const current = ++attempt.current;",
        "await navigator.clipboard.writeText(text);", 'result = "copied";', 'result = "failed";',
        "if (current !== attempt.current) return;", "window.clearTimeout(timer.current);", "setFeedback(result);",
        'result === "copied" ? successDuration : 3000',
    )
    for duration, (result, other) in product((1500, 2000), (("copied", "failed"), ("failed", "copied"))):
        initial = (0, None, None, duration)
        delay = duration if result == "copied" else 3000
        timeout_fault = f"apply {'failure' if result == 'copied' else 'success'} timeout to {'success' if result == 'copied' else 'failure'}"
        yield from cases(COPY, "copy-feedback-attempt-order", fragments, feedback_step, (
            (f"{duration}-{result}-timeout", initial, ("copy", f"1:{result}"),
             (1, result, delay, duration), timeout_fault),
            (f"{duration}-{result}-late", initial, ("copy", "copy", f"2:{result}", f"1:{other}"),
             (2, result, delay, duration), "accept stale completion"),
            (f"{duration}-{result}-unmounted", initial, ("copy", "unmount", f"1:{result}"),
             (2, None, None, duration), "keep generation on unmount"),
        ))


TRANSITIONS = (
    *terminal_cases(), *room_cases(), *seat_cases(), *work_cases(), *knowledge_cases(),
    *composer_cases(), *feedback_cases(),
)
SOURCE_ANCHORS = defaultdict(list)
for transition in TRANSITIONS:
    SOURCE_ANCHORS[transition.path].append(transition.source)


def run_checks(*, mutate=False):
    return [transition.run(MODEL, mutate=mutate) for transition in TRANSITIONS]
