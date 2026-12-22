"""Model 34 — room-lock write serialization, XMTP/WS zero-plaintext and caps, and auth-only route prefetch.

Grounding (real code at origin/main 2915484):

- The backend implementation is split across real modules rather than the stale
  paths ``backend/app/api/a2a.py`` and ``backend/app/api/approval.py``.  A2A
  cancellation enters ``check_task(..., cancel=True)``, takes the room row with
  ``SELECT ... FOR UPDATE`` on PostgreSQL, and rereads room and permission rows
  with ``populate_existing=True`` before the conditional task cancellation.
  The WebSocket cancellation path uses the same room row serialization point
  and validates that the task belongs to the connected room.  Approval creation
  takes the same room lock before rereading room and permission state.  The
  approval decision path uses ordered CTEs to lock the room row and then the
  decider permission row, rejects inactive rooms and inactive/non-human/stale
  deciders, and uses one conditional ``UPDATE ... WHERE status='pending'`` as
  the terminal claim.  See ``backend/app/a2a/http_protocol.py``,
  ``backend/app/a2a/task_service.py``, ``backend/app/approval/routes.py``,
  ``backend/app/approval/service.py``, ``backend/app/chat/ws_handler.py``, and
  ``backend/app/chat/delivery_service.py``.
- XMTP plaintext never has a Hub message body to serialize: the chat flush hook
  and ``save_message`` reject XMTP persistence, and the REST message endpoint
  returns an empty list for XMTP rooms.  Task and approval reads/broadcasts are
  metadata-only for XMTP rooms: task ``query``/``result``, event ``payload``,
  approval ``title``/``description``/``metadata`` and free-text system content
  are blanked or omitted.  The WebSocket write path rejects inactive rooms and
  foreign ``parent_id`` references, and inactive rooms are rejected before a
  subscription is registered.  Connection state is bounded at 512 sockets per
  room and 16 sockets per user per room; over-limit sockets are closed with
  4029, while normal errors, send failures and handler exit all funnel through
  the idempotent ``disconnect`` cleanup.  See ``backend/app/chat/routes.py``,
  ``backend/app/chat/service.py``, ``backend/app/chat/models.py``,
  ``backend/app/a2a/routes.py``, ``backend/app/a2a/task_manager.py``,
  ``backend/app/approval/service.py``, ``backend/app/chat/ws_handler.py``, and
  ``backend/app/ws/connection_manager.py``.
- ``prefetchAuthenticatedRoute`` reads the auth store synchronously, returns
  ``null`` while signed out, and stores the first loader promise in a route-keyed
  ``Map`` before returning it.  Pointer-enter and focus handlers in the protected
  shell share those loaders with React.lazy route definitions.  The public `/`
  route is the standalone lazy ``LandingPage`` outside ``RequireAuth``; protected
  pages are the only routes that mount ``AppShell`` and its query client.  The
  Vite chunk boundary isolates ``@tanstack`` in ``vendor-query`` and keeps XMTP
  packages out of the eager dependency graph.  See ``frontend/src/lib/routePrefetch.ts``,
  ``frontend/src/lib/routeLoaders.ts``, ``frontend/src/App.tsx``,
  ``frontend/src/components/layout/AppShell.tsx``, ``frontend/src/pages/LandingPage.tsx``,
  and ``frontend/vite.config.ts``.

Finite scope and honesty boundary: three orthogonal machines avoid a product of
unrelated state.  The backend machine is a disjoint union of a two-transaction
room-lock race, one cancellation/completion CAS race, one double-decision race,
foreign-reference attempts, and representative approval payload sizes.  PostgreSQL
row-lock waiting is collapsed to atomic acquire/write/commit edges; the model does
not claim anything about crashes, unrelated infrastructure failure, or lock queue
fairness.  A writer effect is judged by the room/member state visible at the effect
step, so an effect committed before a close remains legitimate while a stale write
after the close commits is not.

The XMTP machine models representative REST and WebSocket output carriers.  The
current source has no literal ``content_json`` or ``reply_content_excerpt`` symbol;
those names are modeled as possible plaintext carrier keys because the required
property quantifies over response shape.  The concrete anchored carriers in this
codebase are message ``content``, task ``query``/``result``, event ``payload``, and
approval ``title``/``description``/``metadata``.  The cap machine uses distinct-user
and same-user scenarios so the 512-room and 16-per-user boundaries are both reached
without multiplying their independent state.

The frontend machine models the synchronous prefetch gate/cache and the public
landing static surface.  It does not model browser module-loader internals; the
proved dedupe fact is the one explicit in the source, namely repeat calls to
``prefetchAuthenticatedRoute``.  The public-surface facts are structural: landing
does not mount the protected shell, and its static graph has no query/XMTP edge.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

BackendMutation = Literal[
    "none",
    "writer-skips-room-lock",
    "closed-room-write-allowed",
    "stale-permission-accepted",
    "terminal-task-cas-removed",
    "approval-conditional-claim-removed",
    "approval-terminal-conflict-ignored",
    "cross-room-owner-check-removed",
    "approval-size-cap-removed",
]
XmtpMutation = Literal[
    "none",
    "rest-leaks-content-json",
    "ws-leaks-metadata",
    "cross-room-parent-accepted",
    "inactive-room-accepted",
    "room-cap-removed",
    "user-cap-removed",
    "overlimit-close-missing",
    "disconnect-not-reclaimed",
]
FrontendMutation = Literal[
    "none",
    "auth-gate-removed",
    "dedupe-map-removed",
    "route-key-collapsed",
    "public-shell-mounted",
    "vendor-query-in-public-graph",
    "xmtp-wasm-in-public-graph",
]

BACKEND_MODEL = "backend-room-lock-approval-task-serialization"
XMTP_MODEL = "xmtp-rest-ws-zero-plaintext-and-ws-caps"
FRONTEND_MODEL = "frontend-auth-only-prefetch-and-public-surface"


# ── Backend room-lock serialization, terminal CAS, ownership, and bounds ────

WRITER_KINDS = ("cancel_task", "create_approval", "decide_approval", "delivery")
DISRUPTERS = ("close_room", "remove_member")
CROSS_SCENARIOS = ("create-with-foreign-task", "cancel-foreign-task", "decide-foreign-approval", "finish-crossroom-delivery")
BOUND_SHAPES = ("valid-small", "valid-at-4096", "oversize-description", "oversize-metadata")
APPROVAL_TEXT_CAP = 4096


@dataclass(frozen=True)
class BackendState:
    mode: str  # start / lock / taskcas / approvalrace / crossroom / bounds

    writer_kind: str = ""
    disrupter: str = ""
    writer_stage: str = "idle"  # idle / locked / read / validated / effect / done / rejected
    writer_used_lock: bool = False
    disrupter_stage: str = "idle"  # idle / locked / committed
    room_lock_holder: str = "none"  # none / writer / disrupter
    room_active: bool = True
    member_present: bool = True
    writer_effect: bool = False
    writer_effect_under_lock: bool = False
    writer_effect_room_inactive: bool = False
    writer_effect_member_missing: bool = False
    approval_created: bool = False
    delivery_completed: bool = False
    task_status: str = "working"
    approval_status: str = "pending"

    cancel_stage: str = "idle"
    complete_stage: str = "idle"
    terminal_history: tuple[str, ...] = ()
    terminal_overwritten: bool = False
    late_terminal_write_rejected: bool = False

    race_kind: str = ""
    first_stage: str = "idle"
    second_stage: str = "idle"
    successful_claims: int = 0
    decision_conflict_observed: bool = False
    approval_terminal_overwritten: bool = False

    cross_scenario: str = ""
    cross_stage: str = "idle"  # idle / accepted / rejected
    foreign_accepted: bool = False
    target_room_modified: bool = False

    bound_shape: str = ""
    bound_stage: str = "idle"  # idle / accepted / rejected
    approval_row_created: bool = False
    description_bytes: int = 0
    metadata_bytes: int = 0


BACKEND_INITIAL = BackendState(mode="start")


def backend_lock_steps(state: BackendState, mutation: BackendMutation) -> Iterable[tuple[str, BackendState]]:
    if state.disrupter_stage == "idle" and state.room_lock_holder == "none":
        yield f"{state.disrupter} acquires the room row lock before changing room authorization", replace(
            state, disrupter_stage="locked", room_lock_holder="disrupter"
        )
    elif state.disrupter_stage == "locked":
        close = state.disrupter == "close_room"
        yield f"{state.disrupter} commits and releases the room row lock", replace(
            state,
            disrupter_stage="committed",
            room_lock_holder="none",
            room_active=False if close else state.room_active,
            member_present=state.member_present if close else False,
        )

    if state.writer_stage == "idle":
        if mutation == "writer-skips-room-lock":
            yield "mutation: the writer reads authorization without taking the room row lock", replace(
                state, writer_stage="read", writer_used_lock=False
            )
        elif state.room_lock_holder == "none":
            yield f"{state.writer_kind} takes the room row lock before rereading authorization", replace(
                state,
                writer_stage="locked",
                writer_used_lock=True,
                room_lock_holder="writer",
            )
        return

    if state.writer_stage == "locked":
        yield f"{state.writer_kind} rereads room, permission, and ownership inside the lock", replace(
            state, writer_stage="read"
        )
        return

    if state.writer_stage == "read":
        allowed = state.room_active and state.member_present
        if not state.room_active and mutation == "closed-room-write-allowed":
            allowed = state.member_present
        if not state.member_present and mutation == "stale-permission-accepted":
            allowed = state.room_active
        if not allowed:
            yield f"{state.writer_kind} is rejected by the fresh closed-room or permission check", replace(
                state,
                writer_stage="rejected",
                room_lock_holder="none" if state.room_lock_holder == "writer" else state.room_lock_holder,
            )
            return
        yield f"{state.writer_kind} validation passes the fresh room and permission snapshot", replace(
            state, writer_stage="validated"
        )
        return

    if state.writer_stage == "validated":
        task_status = state.task_status
        approval_created = state.approval_created
        approval_status = state.approval_status
        delivery_completed = state.delivery_completed
        if state.writer_kind == "cancel_task":
            task_status = "canceled" if state.task_status == "working" else state.task_status
        elif state.writer_kind == "create_approval":
            approval_created = True
        elif state.writer_kind == "decide_approval":
            approval_status = "approved" if state.approval_status == "pending" else state.approval_status
        elif state.writer_kind == "delivery":
            delivery_completed = True
        yield f"{state.writer_kind} performs its conditional write in the serialized transaction", replace(
            state,
            writer_stage="effect",
            writer_effect=True,
            writer_effect_under_lock=state.room_lock_holder == "writer",
            writer_effect_room_inactive=not state.room_active,
            writer_effect_member_missing=not state.member_present,
            task_status=task_status,
            approval_created=approval_created,
            approval_status=approval_status,
            delivery_completed=delivery_completed,
        )
        return

    if state.writer_stage == "effect":
        yield f"{state.writer_kind} commits and releases the room row lock", replace(
            state,
            writer_stage="done",
            room_lock_holder="none" if state.room_lock_holder == "writer" else state.room_lock_holder,
        )


def backend_taskcas_steps(state: BackendState, mutation: BackendMutation) -> Iterable[tuple[str, BackendState]]:
    for operation, stage_field, terminal in (
        ("cancel", "cancel_stage", "canceled"),
        ("complete", "complete_stage", "completed"),
    ):
        stage = getattr(state, stage_field)
        if stage != "idle":
            continue
        active = state.task_status in ("submitted", "working", "input_required", "queued")
        if active:
            yield f"TaskService.{operation}_task atomically claims the active task as {terminal}", replace(
                state,
                **{
                    stage_field: "done",
                    "task_status": terminal,
                    "terminal_history": state.terminal_history + (terminal,),
                },
            )
            continue
        if mutation == "terminal-task-cas-removed":
            yield f"mutation: TaskService.{operation}_task overwrites terminal {state.task_status} with {terminal}", replace(
                state,
                **{
                    stage_field: "done",
                    "task_status": terminal,
                    "terminal_history": state.terminal_history + (terminal,),
                    "terminal_overwritten": True,
                },
            )
            continue
        yield f"TaskService.{operation}_task loses the active-status CAS and records no terminal overwrite", replace(
            state,
            **{stage_field: "done", "late_terminal_write_rejected": True},
        )


def _race_decision(race_kind: str, actor: str) -> str:
    if actor == "first":
        return "approved"
    return "approved" if race_kind == "same-decision" else "rejected"


def backend_approvalrace_steps(state: BackendState, mutation: BackendMutation) -> Iterable[tuple[str, BackendState]]:
    for actor, stage_field in (("first", "first_stage"), ("second", "second_stage")):
        if getattr(state, stage_field) != "idle":
            continue
        decision = _race_decision(state.race_kind, actor)
        other_fields = {stage_field: "done"}
        if state.approval_status == "pending":
            yield f"{actor} decision atomically claims the pending approval as {decision}", replace(
                state,
                **other_fields,
                approval_status=decision,
                successful_claims=state.successful_claims + 1,
            )
            continue
        if mutation == "approval-conditional-claim-removed":
            yield f"mutation: {actor} decision rewrites terminal {state.approval_status} as {decision}", replace(
                state,
                **other_fields,
                approval_status=decision,
                successful_claims=state.successful_claims + 1,
                approval_terminal_overwritten=state.approval_status != decision,
            )
            continue
        if mutation == "approval-terminal-conflict-ignored":
            yield f"mutation: {actor} decision treats the lost terminal race as another successful claim", replace(
                state,
                **other_fields,
                successful_claims=state.successful_claims + 1,
            )
            continue
        conflict = state.approval_status != decision
        yield f"{actor} decision loses the pending-only claim and gets the terminal-or-conflict outcome", replace(
            state,
            **other_fields,
            decision_conflict_observed=state.decision_conflict_observed or conflict,
        )


def backend_crossroom_steps(state: BackendState, mutation: BackendMutation) -> Iterable[tuple[str, BackendState]]:
    if state.cross_stage != "idle":
        return
    if mutation == "cross-room-owner-check-removed":
        yield f"mutation: {state.cross_scenario} accepts a foreign room reference and mutates the target room", replace(
            state,
            cross_stage="accepted",
            foreign_accepted=True,
            target_room_modified=True,
        )
        return
    yield f"{state.cross_scenario} compares the object room with the authorized room and rejects before writing", replace(
        state, cross_stage="rejected"
    )


def _bound_sizes(shape: str) -> tuple[int, int]:
    return {
        "valid-small": (100, 100),
        "valid-at-4096": (APPROVAL_TEXT_CAP, APPROVAL_TEXT_CAP),
        "oversize-description": (APPROVAL_TEXT_CAP + 1, 100),
        "oversize-metadata": (100, APPROVAL_TEXT_CAP + 1),
    }[shape]


def backend_bounds_steps(state: BackendState, mutation: BackendMutation) -> Iterable[tuple[str, BackendState]]:
    if state.bound_stage != "idle":
        return
    description, metadata = _bound_sizes(state.bound_shape)
    oversized = description > APPROVAL_TEXT_CAP or metadata > APPROVAL_TEXT_CAP
    if oversized and mutation != "approval-size-cap-removed":
        yield "the approval write boundary rejects the over-4-KiB free text or metadata before a row exists", replace(
            state,
            bound_stage="rejected",
            description_bytes=description,
            metadata_bytes=metadata,
        )
        return
    action = "the bounded approval payload passes validation and creates one row"
    if oversized:
        action = "mutation: the approval size cap is removed and an over-4-KiB payload creates a row"
    yield action, replace(
        state,
        bound_stage="accepted",
        approval_row_created=True,
        description_bytes=description,
        metadata_bytes=metadata,
    )


def backend_steps(state: BackendState, mutation: BackendMutation) -> Iterable[tuple[str, BackendState]]:
    if state.mode == "start":
        for writer in WRITER_KINDS:
            for disrupter in DISRUPTERS:
                yield f"enter {writer} versus {disrupter} room-lock race", replace(
                    state, mode="lock", writer_kind=writer, disrupter=disrupter
                )
        yield "enter cancellation versus completion terminal-CAS race", replace(state, mode="taskcas")
        for race_kind in ("same-decision", "opposite-decision"):
            yield f"enter double approval decision race {race_kind}", replace(
                state, mode="approvalrace", race_kind=race_kind
            )
        for scenario in CROSS_SCENARIOS:
            yield f"enter foreign-reference scenario {scenario}", replace(
                state, mode="crossroom", cross_scenario=scenario
            )
        for shape in BOUND_SHAPES:
            yield f"enter approval payload shape {shape}", replace(
                state, mode="bounds", bound_shape=shape
            )
        return
    if state.mode == "lock":
        yield from backend_lock_steps(state, mutation)
        return
    if state.mode == "taskcas":
        yield from backend_taskcas_steps(state, mutation)
        return
    if state.mode == "approvalrace":
        yield from backend_approvalrace_steps(state, mutation)
        return
    if state.mode == "crossroom":
        yield from backend_crossroom_steps(state, mutation)
        return
    yield from backend_bounds_steps(state, mutation)


def writer_effects_stay_inside_room_lock(state: BackendState) -> bool:
    if state.mode != "lock" or not state.writer_effect:
        return True
    return state.writer_effect_under_lock


def closed_room_never_produces_new_backend_write(state: BackendState) -> bool:
    if state.mode != "lock":
        return True
    return not state.writer_effect_room_inactive


def removed_member_permission_never_produces_backend_write(state: BackendState) -> bool:
    if state.mode != "lock":
        return True
    return not state.writer_effect_member_missing


def terminal_task_identity_is_never_overwritten(state: BackendState) -> bool:
    if state.mode != "taskcas":
        return True
    return not state.terminal_overwritten


def approval_pending_claim_succeeds_at_most_once(state: BackendState) -> bool:
    if state.mode != "approvalrace":
        return True
    return state.successful_claims <= 1


def approval_terminal_state_is_never_overwritten(state: BackendState) -> bool:
    if state.mode != "approvalrace":
        return True
    return not state.approval_terminal_overwritten


def cross_room_references_are_never_accepted(state: BackendState) -> bool:
    if state.mode != "crossroom":
        return True
    return not state.foreign_accepted


def cross_room_attempts_never_modify_target_room(state: BackendState) -> bool:
    if state.mode != "crossroom":
        return True
    return not state.target_room_modified


def approval_rows_never_exceed_four_kib_text_or_metadata(state: BackendState) -> bool:
    if state.mode != "bounds" or not state.approval_row_created:
        return True
    return state.description_bytes <= APPROVAL_TEXT_CAP and state.metadata_bytes <= APPROVAL_TEXT_CAP


def fmt_backend(state: BackendState) -> str:
    if state.mode == "lock":
        return (
            f"mode=lock, writer={state.writer_kind}/{state.writer_stage}, disrupter={state.disrupter}/{state.disrupter_stage}, "
            f"holder={state.room_lock_holder}, roomActive={state.room_active}, member={state.member_present}, "
            f"effect={state.writer_effect}, underLock={state.writer_effect_under_lock}, "
            f"inactiveAtEffect={state.writer_effect_room_inactive}, missingMemberAtEffect={state.writer_effect_member_missing}"
        )
    if state.mode == "taskcas":
        return (
            f"mode=taskcas, status={state.task_status}, cancel={state.cancel_stage}, complete={state.complete_stage}, "
            f"history={state.terminal_history}, overwritten={state.terminal_overwritten}"
        )
    if state.mode == "approvalrace":
        return (
            f"mode=approvalrace, kind={state.race_kind}, status={state.approval_status}, "
            f"claims={state.successful_claims}, stages=({state.first_stage},{state.second_stage}), "
            f"overwritten={state.approval_terminal_overwritten}, conflict={state.decision_conflict_observed}"
        )
    if state.mode == "crossroom":
        return (
            f"mode=crossroom, scenario={state.cross_scenario}, stage={state.cross_stage}, "
            f"accepted={state.foreign_accepted}, targetModified={state.target_room_modified}"
        )
    if state.mode == "bounds":
        return (
            f"mode=bounds, shape={state.bound_shape}, stage={state.bound_stage}, row={state.approval_row_created}, "
            f"description={state.description_bytes}, metadata={state.metadata_bytes}"
        )
    return f"mode={state.mode}"


# ── XMTP zero-plaintext REST/WS, room write access, and connection caps ─────

XMTP_SURFACES = (
    "rest-messages",
    "rest-task",
    "rest-task-events",
    "rest-approvals",
    "ws-task-update",
    "ws-approval-update",
    "ws-task-events",
    "ws-message",
)
ACCESS_SCENARIOS = ("cross-room-parent-write", "inactive-room-write", "inactive-room-subscribe")
ROOM_CAP = 512
USER_ROOM_CAP = 16


@dataclass(frozen=True)
class XmtpState:
    mode: str  # start / xmtpout / access / caps

    surface: str = ""
    emitted: bool = False
    output_present: bool = True
    plaintext_carriers: tuple[str, ...] = ()

    access_scenario: str = ""
    access_stage: str = "idle"  # idle / accepted / rejected
    cross_parent_accepted: bool = False
    inactive_accepted: bool = False
    message_persisted: bool = False
    subscription_active: bool = False

    caps_scenario: str = ""
    room_conns: int = 0
    user_conns: int = 0
    overlimit_attempted: bool = False
    overlimit_close_code: int = 0
    overlimit_active: bool = False
    disconnect_step: int = 0
    leaked_disconnect_entries: int = 0


XMTP_INITIAL = XmtpState(mode="start")


def xmtp_output_steps(state: XmtpState, mutation: XmtpMutation) -> Iterable[tuple[str, XmtpState]]:
    if state.emitted:
        return
    carriers: tuple[str, ...] = ()
    output_present = state.surface != "ws-message"
    action = f"{state.surface} emits the anchored metadata-only XMTP boundary"
    if mutation == "rest-leaks-content-json" and state.surface.startswith("rest-"):
        carriers = ("content_json", "reply_content_excerpt")
        output_present = True
        action = "mutation: REST emits plaintext content_json and reply_content_excerpt for an XMTP room"
    elif mutation == "ws-leaks-metadata" and state.surface.startswith("ws-"):
        carriers = ("content", "metadata")
        output_present = True
        action = "mutation: WebSocket fanout emits plaintext content and unredacted metadata for an XMTP room"
    yield action, replace(
        state,
        emitted=True,
        output_present=output_present,
        plaintext_carriers=carriers,
    )


def xmtp_access_steps(state: XmtpState, mutation: XmtpMutation) -> Iterable[tuple[str, XmtpState]]:
    if state.access_stage != "idle":
        return
    cross = state.access_scenario == "cross-room-parent-write"
    inactive = state.access_scenario in ("inactive-room-write", "inactive-room-subscribe")
    if cross and mutation == "cross-room-parent-accepted":
        yield "mutation: a foreign parent_id is accepted and the cross-room message persists", replace(
            state,
            access_stage="accepted",
            cross_parent_accepted=True,
            message_persisted=True,
        )
        return
    if inactive and mutation == "inactive-room-accepted":
        subscribe = state.access_scenario == "inactive-room-subscribe"
        yield "mutation: the inactive-room check is skipped and the write or subscription is accepted", replace(
            state,
            access_stage="accepted",
            inactive_accepted=True,
            message_persisted=not subscribe,
            subscription_active=subscribe,
        )
        return
    yield f"{state.access_scenario} is rejected before persistence or subscription registration", replace(
        state, access_stage="rejected"
    )


def xmtp_caps_steps(state: XmtpState, mutation: XmtpMutation) -> Iterable[tuple[str, XmtpState]]:
    if state.caps_scenario == "room-cap":
        if state.room_conns < ROOM_CAP:
            yield "a distinct-user WebSocket connection is accepted inside the room cap", replace(
                state, room_conns=state.room_conns + 1
            )
            return
        if not state.overlimit_attempted:
            if mutation == "room-cap-removed":
                yield "mutation: the 512-room connection cap is removed and socket 513 becomes active", replace(
                    state,
                    room_conns=state.room_conns + 1,
                    overlimit_attempted=True,
                    overlimit_active=True,
                )
                return
            close = 1000 if mutation == "overlimit-close-missing" else 4029
            action = "socket 513 is rejected and closed with 4029"
            if mutation == "overlimit-close-missing":
                action = "mutation: socket 513 is rejected without the 4029 close code"
            yield action, replace(
                state,
                overlimit_attempted=True,
                overlimit_close_code=close,
                overlimit_active=False,
            )
        return

    if state.caps_scenario == "user-cap":
        if state.user_conns < USER_ROOM_CAP:
            yield "a same-user WebSocket connection is accepted inside the per-user room cap", replace(
                state,
                room_conns=state.room_conns + 1,
                user_conns=state.user_conns + 1,
            )
            return
        if not state.overlimit_attempted:
            if mutation == "user-cap-removed":
                yield "mutation: the 16-per-user connection cap is removed and socket 17 becomes active", replace(
                    state,
                    room_conns=state.room_conns + 1,
                    user_conns=state.user_conns + 1,
                    overlimit_attempted=True,
                    overlimit_active=True,
                )
                return
            close = 1000 if mutation == "overlimit-close-missing" else 4029
            action = "same-user socket 17 is rejected and closed with 4029"
            if mutation == "overlimit-close-missing":
                action = "mutation: same-user socket 17 is rejected without the 4029 close code"
            yield action, replace(
                state,
                overlimit_attempted=True,
                overlimit_close_code=close,
                overlimit_active=False,
            )
        return

    if state.caps_scenario == "disconnect":
        if state.disconnect_step == 0:
            leaked = state.leaked_disconnect_entries + (1 if mutation == "disconnect-not-reclaimed" else 0)
            reclaimed = mutation != "disconnect-not-reclaimed"
            action = "a normal WebSocket disconnect removes the connection registration exactly once"
            if not reclaimed:
                action = "mutation: a normal disconnect leaves the connection registration behind"
            yield action, replace(
                state,
                disconnect_step=1,
                room_conns=state.room_conns - (1 if reclaimed else 0),
                user_conns=state.user_conns - (1 if reclaimed else 0),
                leaked_disconnect_entries=leaked,
            )
            return
        if state.disconnect_step == 1:
            yield "an exceptional handler exit removes the remaining connection registration through the same cleanup", replace(
                state,
                disconnect_step=2,
                room_conns=state.room_conns - 1,
                user_conns=state.user_conns - 1,
            )
            return
        if state.disconnect_step == 2:
            yield "the finally cleanup runs a second time; discard/pop cleanup is idempotent and never drives counts negative", replace(
                state,
                disconnect_step=3,
            )


def xmtp_steps(state: XmtpState, mutation: XmtpMutation) -> Iterable[tuple[str, XmtpState]]:
    if state.mode == "start":
        for surface in XMTP_SURFACES:
            yield f"enter XMTP output surface {surface}", replace(state, mode="xmtpout", surface=surface)
        for scenario in ACCESS_SCENARIOS:
            yield f"enter WebSocket access scenario {scenario}", replace(state, mode="access", access_scenario=scenario)
        yield "enter the 512-connection room cap scenario", replace(state, mode="caps", caps_scenario="room-cap")
        yield "enter the 16-connection same-user room cap scenario", replace(state, mode="caps", caps_scenario="user-cap")
        yield "enter normal, exceptional, and duplicated disconnect cleanup", replace(
            state,
            mode="caps",
            caps_scenario="disconnect",
            room_conns=2,
            user_conns=2,
        )
        return
    if state.mode == "xmtpout":
        yield from xmtp_output_steps(state, mutation)
        return
    if state.mode == "access":
        yield from xmtp_access_steps(state, mutation)
        return
    yield from xmtp_caps_steps(state, mutation)


def xmtp_rest_never_carries_plaintext_content_or_metadata(state: XmtpState) -> bool:
    if state.mode != "xmtpout" or not state.surface.startswith("rest-") or not state.emitted:
        return True
    return not state.output_present or not state.plaintext_carriers


def xmtp_ws_never_carries_plaintext_content_or_metadata(state: XmtpState) -> bool:
    if state.mode != "xmtpout" or not state.surface.startswith("ws-") or not state.emitted:
        return True
    return not state.output_present or not state.plaintext_carriers


def cross_room_parent_never_persists_message(state: XmtpState) -> bool:
    if state.mode != "access":
        return True
    return not state.cross_parent_accepted and not (
        state.access_scenario == "cross-room-parent-write" and state.message_persisted
    )


def inactive_room_never_accepts_write_or_subscription(state: XmtpState) -> bool:
    if state.mode != "access":
        return True
    return not state.inactive_accepted and not (
        state.access_scenario == "inactive-room-write" and state.message_persisted
    ) and not (
        state.access_scenario == "inactive-room-subscribe" and state.subscription_active
    )


def room_websocket_connections_never_exceed_512(state: XmtpState) -> bool:
    if state.mode != "caps" or state.caps_scenario != "room-cap":
        return True
    return state.room_conns <= ROOM_CAP


def user_room_websocket_connections_never_exceed_16(state: XmtpState) -> bool:
    if state.mode != "caps" or state.caps_scenario != "user-cap":
        return True
    return state.user_conns <= USER_ROOM_CAP


def overlimit_websocket_is_inactive_and_closed_with_4029(state: XmtpState) -> bool:
    if state.mode != "caps" or state.caps_scenario not in ("room-cap", "user-cap") or not state.overlimit_attempted:
        return True
    return not state.overlimit_active and state.overlimit_close_code == 4029


def websocket_disconnect_reclaims_exactly_once_without_negative_counts(state: XmtpState) -> bool:
    if state.mode != "caps" or state.caps_scenario != "disconnect":
        return True
    return (
        state.leaked_disconnect_entries == 0
        and state.room_conns >= 0
        and state.user_conns >= 0
    )


def fmt_xmtp(state: XmtpState) -> str:
    if state.mode == "xmtpout":
        return (
            f"mode=xmtpout, surface={state.surface}, emitted={state.emitted}, present={state.output_present}, "
            f"plaintextCarriers={state.plaintext_carriers}"
        )
    if state.mode == "access":
        return (
            f"mode=access, scenario={state.access_scenario}, stage={state.access_stage}, "
            f"crossAccepted={state.cross_parent_accepted}, inactiveAccepted={state.inactive_accepted}, "
            f"message={state.message_persisted}, subscription={state.subscription_active}"
        )
    if state.mode == "caps":
        return (
            f"mode=caps, scenario={state.caps_scenario}, room={state.room_conns}, user={state.user_conns}, "
            f"overlimit={state.overlimit_attempted}/{state.overlimit_close_code}/{state.overlimit_active}, "
            f"disconnectStep={state.disconnect_step}, leaked={state.leaked_disconnect_entries}"
        )
    return f"mode={state.mode}"


# ── Frontend auth-only prefetch and public landing surface ──────────────────

PREFETCH_PLANS = {
    "same-route-repeat": (("approvals", "pointer"), ("approvals", "pointer"), ("approvals", "focus")),
    "distinct-routes": (("approvals", "pointer"), ("agents", "pointer")),
    "unauth-pointer": (("room", "pointer"),),
    "unauth-focus": (("approvals", "focus"),),
}
ROUTE_INDEX = {"approvals": 0, "agents": 1, "room": 2}


@dataclass(frozen=True)
class FrontendState:
    mode: str  # start / prefetch / public

    authenticated: bool = False
    plan: str = ""
    intent_index: int = 0
    loader_calls: tuple[int, int, int] = (0, 0, 0)  # approvals / agents / room
    cache_keys: tuple[str, ...] = ()
    unauth_pointer_loader_called: bool = False
    unauth_focus_loader_called: bool = False

    public_stage: str = "idle"  # idle / landing-loaded / graph-walked
    appshell_mounted: bool = False
    prefetch_surface_mounted: bool = False
    vendor_query_loaded: bool = False
    xmtp_wasm_loaded: bool = False


FRONTEND_INITIAL = FrontendState(mode="start")


def frontend_prefetch_steps(state: FrontendState, mutation: FrontendMutation) -> Iterable[tuple[str, FrontendState]]:
    plan = PREFETCH_PLANS[state.plan]
    if state.intent_index >= len(plan):
        return
    route, event = plan[state.intent_index]
    route_index = ROUTE_INDEX[route]
    calls = state.loader_calls
    cache_keys = state.cache_keys
    pointer_call = state.unauth_pointer_loader_called
    focus_call = state.unauth_focus_loader_called

    if not state.authenticated and mutation != "auth-gate-removed":
        yield f"{event} intent for {route} returns null at the synchronous signed-out gate", replace(
            state, intent_index=state.intent_index + 1
        )
        return

    key = "shared" if mutation == "route-key-collapsed" else route
    cache_hit = mutation != "dedupe-map-removed" and key in cache_keys
    if cache_hit:
        yield f"{event} intent for {route} reuses the existing route prefetch promise", replace(
            state, intent_index=state.intent_index + 1
        )
        return

    calls = calls[:route_index] + (calls[route_index] + 1,) + calls[route_index + 1:]
    cache_keys = tuple(sorted(cache_keys + (key,)))
    if not state.authenticated:
        if event == "pointer":
            pointer_call = True
        else:
            focus_call = True
    action = f"{event} intent for {route} invokes the shared route loader once and stores the pending promise"
    if mutation == "auth-gate-removed" and not state.authenticated:
        action = f"mutation: signed-out {event} intent for {route} bypasses the auth gate and invokes the loader"
    elif mutation == "dedupe-map-removed":
        action = f"mutation: {event} intent for {route} bypasses the dedupe map and invokes the loader again"
    elif mutation == "route-key-collapsed":
        action = f"mutation: {event} intent for {route} is stored under one collapsed route key"
    yield action, replace(
        state,
        intent_index=state.intent_index + 1,
        loader_calls=calls,
        cache_keys=cache_keys,
        unauth_pointer_loader_called=pointer_call,
        unauth_focus_loader_called=focus_call,
    )


def frontend_public_steps(state: FrontendState, mutation: FrontendMutation) -> Iterable[tuple[str, FrontendState]]:
    if state.public_stage == "idle":
        yield "the public / route resolves to the standalone lazy LandingPage outside RequireAuth", replace(
            state, public_stage="landing-loaded"
        )
        return
    if state.public_stage == "landing-loaded":
        shell = mutation == "public-shell-mounted"
        query = mutation == "vendor-query-in-public-graph"
        wasm = mutation == "xmtp-wasm-in-public-graph"
        action = "walking the landing static graph reaches only the public shell dependencies"
        if shell:
            action = "mutation: the public landing route mounts AppShell and its prefetch surface"
        elif query:
            action = "mutation: the public landing static graph imports the vendor-query chunk"
        elif wasm:
            action = "mutation: the public landing static graph imports the XMTP WASM module"
        yield action, replace(
            state,
            public_stage="graph-walked",
            appshell_mounted=shell,
            prefetch_surface_mounted=shell,
            vendor_query_loaded=query,
            xmtp_wasm_loaded=wasm,
        )


def frontend_steps(state: FrontendState, mutation: FrontendMutation) -> Iterable[tuple[str, FrontendState]]:
    if state.mode == "start":
        for authenticated in (False, True):
            for plan in PREFETCH_PLANS:
                yield f"enter prefetch plan {plan} with authenticated={authenticated}", replace(
                    state, mode="prefetch", authenticated=authenticated, plan=plan
                )
        yield "enter the unauthenticated public landing surface", replace(state, mode="public")
        return
    if state.mode == "prefetch":
        yield from frontend_prefetch_steps(state, mutation)
        return
    yield from frontend_public_steps(state, mutation)


def unauthenticated_pointer_never_invokes_route_loader(state: FrontendState) -> bool:
    if state.mode != "prefetch" or state.authenticated:
        return True
    return not state.unauth_pointer_loader_called


def unauthenticated_focus_never_invokes_route_loader(state: FrontendState) -> bool:
    if state.mode != "prefetch" or state.authenticated:
        return True
    return not state.unauth_focus_loader_called


def repeated_same_route_prefetch_invokes_loader_at_most_once(state: FrontendState) -> bool:
    if state.mode != "prefetch" or not state.authenticated or state.plan != "same-route-repeat":
        return True
    return state.loader_calls[0] <= 1


def distinct_routes_have_independent_prefetch_cache_entries(state: FrontendState) -> bool:
    if state.mode != "prefetch" or not state.authenticated or state.plan != "distinct-routes":
        return True
    if state.intent_index < len(PREFETCH_PLANS[state.plan]):
        return True
    return state.loader_calls[0] == 1 and state.loader_calls[1] == 1


def public_landing_never_mounts_prefetching_protected_shell(state: FrontendState) -> bool:
    if state.mode != "public":
        return True
    return not state.appshell_mounted and not state.prefetch_surface_mounted


def public_landing_never_loads_vendor_query(state: FrontendState) -> bool:
    if state.mode != "public":
        return True
    return not state.vendor_query_loaded


def public_landing_never_loads_xmtp_wasm(state: FrontendState) -> bool:
    if state.mode != "public":
        return True
    return not state.xmtp_wasm_loaded


def fmt_frontend(state: FrontendState) -> str:
    if state.mode == "prefetch":
        return (
            f"mode=prefetch, auth={state.authenticated}, plan={state.plan}, index={state.intent_index}, "
            f"calls={state.loader_calls}, keys={state.cache_keys}, "
            f"unauthPointerCall={state.unauth_pointer_loader_called}, unauthFocusCall={state.unauth_focus_loader_called}"
        )
    if state.mode == "public":
        return (
            f"mode=public, stage={state.public_stage}, appShell={state.appshell_mounted}, "
            f"prefetchSurface={state.prefetch_surface_mounted}, vendorQuery={state.vendor_query_loaded}, wasm={state.xmtp_wasm_loaded}"
        )
    return f"mode={state.mode}"


# ── Harness registration ────────────────────────────────────────────────────


def _backend_check(invariant: str, predicate, mutation: BackendMutation = "none", label: str | None = None):
    mutation_label = label or mutation
    return bfs_check(
        model=BACKEND_MODEL if mutation == "none" else f"{BACKEND_MODEL}/{mutation_label}",
        invariant=invariant,
        initial=(BACKEND_INITIAL,),
        successors=lambda state: backend_steps(state, mutation),
        holds=predicate,
    )


def _xmtp_check(invariant: str, predicate, mutation: XmtpMutation = "none"):
    return bfs_check(
        model=XMTP_MODEL if mutation == "none" else f"{XMTP_MODEL}/{mutation}",
        invariant=invariant,
        initial=(XMTP_INITIAL,),
        successors=lambda state: xmtp_steps(state, mutation),
        holds=predicate,
    )


def _frontend_check(invariant: str, predicate, mutation: FrontendMutation = "none", label: str | None = None):
    mutation_label = label or mutation
    return bfs_check(
        model=FRONTEND_MODEL if mutation == "none" else f"{FRONTEND_MODEL}/{mutation_label}",
        invariant=invariant,
        initial=(FRONTEND_INITIAL,),
        successors=lambda state: frontend_steps(state, mutation),
        holds=predicate,
    )


BACKEND_SPECS = (
    ("cancel/create/decide/delivery writes stay inside the room-row serialization critical section", writer_effects_stay_inside_room_lock),
    ("a closed room never produces a new approval, delivery, decision, or cancellation write", closed_room_never_produces_new_backend_write),
    ("a removed member permission never produces a backend write after the serialized reread", removed_member_permission_never_produces_backend_write),
    ("a terminal task identity is never overwritten by cancellation or completion", terminal_task_identity_is_never_overwritten),
    ("a pending approval terminal claim succeeds at most once under concurrent decisions", approval_pending_claim_succeeds_at_most_once),
    ("an approval terminal state is never overwritten by a later decision", approval_terminal_state_is_never_overwritten),
    ("cross-room task, approval, and delivery references are never accepted", cross_room_references_are_never_accepted),
    ("cross-room attempts never modify target-room state", cross_room_attempts_never_modify_target_room),
    ("approval rows never exceed the 4 KiB free-text or serialized-metadata boundary", approval_rows_never_exceed_four_kib_text_or_metadata),
)

XMTP_SPECS = (
    ("XMTP REST responses never carry plaintext content, content_json, reply excerpts, or unredacted metadata", xmtp_rest_never_carries_plaintext_content_or_metadata),
    ("XMTP WebSocket broadcasts never carry plaintext content, content_json, reply excerpts, or unredacted metadata", xmtp_ws_never_carries_plaintext_content_or_metadata),
    ("a cross-room parent_id never persists a message in the connected room", cross_room_parent_never_persists_message),
    ("an inactive room never accepts a message write or WebSocket subscription", inactive_room_never_accepts_write_or_subscription),
    ("active WebSocket connections never exceed 512 per room", room_websocket_connections_never_exceed_512),
    ("active WebSocket connections never exceed 16 per user per room", user_room_websocket_connections_never_exceed_16),
    ("an over-limit WebSocket never becomes active and is closed with 4029", overlimit_websocket_is_inactive_and_closed_with_4029),
    ("normal, exceptional, and duplicated disconnect cleanup reclaims exactly once without negative counts", websocket_disconnect_reclaims_exactly_once_without_negative_counts),
)

FRONTEND_SPECS = (
    ("signed-out pointer intent never invokes a protected route loader", unauthenticated_pointer_never_invokes_route_loader),
    ("signed-out focus intent never invokes a protected route loader", unauthenticated_focus_never_invokes_route_loader),
    ("repeated same-route prefetch invokes its loader at most once", repeated_same_route_prefetch_invokes_loader_at_most_once),
    ("distinct protected routes have independent prefetch cache entries", distinct_routes_have_independent_prefetch_cache_entries),
    ("the public landing route never mounts the protected shell or its prefetch surface", public_landing_never_mounts_prefetching_protected_shell),
    ("the public landing static surface never loads the vendor-query chunk", public_landing_never_loads_vendor_query),
    ("the public landing static surface never loads the XMTP WASM module", public_landing_never_loads_xmtp_wasm),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [(_backend_check(name, predicate), fmt_backend, "proved") for name, predicate in BACKEND_SPECS]
        checks.extend((_xmtp_check(name, predicate), fmt_xmtp, "proved") for name, predicate in XMTP_SPECS)
        checks.extend((_frontend_check(name, predicate), fmt_frontend, "proved") for name, predicate in FRONTEND_SPECS)
        return checks

    backend_variants = (
        (
            "writer-skips-room-lock",
            "mutation skipping the room row lock lets a backend write leave the serialization critical section",
            writer_effects_stay_inside_room_lock,
        ),
        (
            "closed-room-write-allowed",
            "mutation allowing closed-room writes creates a backend effect after deactivation",
            closed_room_never_produces_new_backend_write,
        ),
        (
            "stale-permission-accepted",
            "mutation accepting stale permission creates a backend effect after member removal",
            removed_member_permission_never_produces_backend_write,
        ),
        (
            "terminal-task-cas-removed",
            "mutation removing the active-status CAS overwrites a terminal task",
            terminal_task_identity_is_never_overwritten,
        ),
        (
            "approval-conditional-claim-removed",
            "mutation removing the pending-only approval claim overwrites a terminal approval",
            approval_terminal_state_is_never_overwritten,
        ),
        (
            "approval-terminal-conflict-ignored",
            "mutation ignoring a lost approval decision race records a second successful terminal claim",
            approval_pending_claim_succeeds_at_most_once,
        ),
        (
            "cross-room-owner-check-removed",
            "mutation removing room ownership checks accepts a foreign-room reference",
            cross_room_references_are_never_accepted,
        ),
        (
            "cross-room-owner-check-removed/target-write",
            "mutation removing room ownership checks modifies target-room state",
            cross_room_attempts_never_modify_target_room,
        ),
        (
            "approval-size-cap-removed",
            "mutation removing approval size validation persists over-4-KiB text or metadata",
            approval_rows_never_exceed_four_kib_text_or_metadata,
        ),
    )
    xmtp_variants = (
        (
            "rest-leaks-content-json",
            "mutation leaking content_json and reply excerpts breaks the XMTP REST zero-plaintext boundary",
            xmtp_rest_never_carries_plaintext_content_or_metadata,
        ),
        (
            "ws-leaks-metadata",
            "mutation leaking content and metadata breaks the XMTP WebSocket zero-plaintext boundary",
            xmtp_ws_never_carries_plaintext_content_or_metadata,
        ),
        (
            "cross-room-parent-accepted",
            "mutation accepting a foreign parent_id persists a cross-room message",
            cross_room_parent_never_persists_message,
        ),
        (
            "inactive-room-accepted",
            "mutation skipping the inactive-room check accepts a write or subscription",
            inactive_room_never_accepts_write_or_subscription,
        ),
        (
            "room-cap-removed",
            "mutation removing the room cap activates WebSocket connection 513",
            room_websocket_connections_never_exceed_512,
        ),
        (
            "user-cap-removed",
            "mutation removing the per-user cap activates same-user WebSocket connection 17",
            user_room_websocket_connections_never_exceed_16,
        ),
        (
            "overlimit-close-missing",
            "mutation omitting the 4029 close hides the over-limit rejection signal",
            overlimit_websocket_is_inactive_and_closed_with_4029,
        ),
        (
            "disconnect-not-reclaimed",
            "mutation leaking disconnect cleanup leaves a stale connection registration",
            websocket_disconnect_reclaims_exactly_once_without_negative_counts,
        ),
    )
    frontend_variants = (
        (
            "auth-gate-removed",
            "mutation removing the auth gate lets signed-out intent invoke a protected loader",
            unauthenticated_pointer_never_invokes_route_loader,
        ),
        (
            "auth-gate-removed/focus",
            "mutation removing the auth gate lets signed-out focus invoke a protected loader",
            unauthenticated_focus_never_invokes_route_loader,
        ),
        (
            "dedupe-map-removed",
            "mutation removing the route promise map repeats a same-route loader invocation",
            repeated_same_route_prefetch_invokes_loader_at_most_once,
        ),
        (
            "route-key-collapsed",
            "mutation collapsing route cache keys suppresses an independent route prefetch",
            distinct_routes_have_independent_prefetch_cache_entries,
        ),
        (
            "public-shell-mounted",
            "mutation mounting AppShell on the public landing route exposes the protected prefetch surface",
            public_landing_never_mounts_prefetching_protected_shell,
        ),
        (
            "vendor-query-in-public-graph",
            "mutation adding vendor-query to the landing graph breaks public-route isolation",
            public_landing_never_loads_vendor_query,
        ),
        (
            "xmtp-wasm-in-public-graph",
            "mutation adding XMTP WASM to the landing graph breaks public-route isolation",
            public_landing_never_loads_xmtp_wasm,
        ),
    )

    checks = []
    for mutation, invariant, predicate in backend_variants:
        backend_mutation = mutation.split("/", 1)[0]
        checks.append((_backend_check(invariant, predicate, backend_mutation, mutation), fmt_backend, "counterexample"))
    for mutation, invariant, predicate in xmtp_variants:
        checks.append((_xmtp_check(invariant, predicate, mutation), fmt_xmtp, "counterexample"))
    for mutation, invariant, predicate in frontend_variants:
        frontend_mutation = mutation.split("/", 1)[0]
        checks.append((_frontend_check(invariant, predicate, frontend_mutation, mutation), fmt_frontend, "counterexample"))
    return checks
