"""Model 36 — invite/share LATERAL lock order, pending redemption caps, and surface bounds.

Grounding (real code at origin/main 96daaa9):

- ``backend/app/api/invites_support.py`` builds the owner-write authorization
  query from two LATERAL subqueries.  The room subquery is first and carries
  ``with_for_update()``; the permission subquery is correlated with that locked
  room row and carries its own ``with_for_update()``.  ``ensure_room_role``
  rejects inactive rooms and roles below owner after the row pair is read.
  ``_lock_active_room_for_invite_write`` takes the room row lock and rereads
  ``is_active`` before a pending redemption insert.  ``_pending_redemption_guard``
  takes the invite row with ``FOR UPDATE`` before counting pending rows and
  rejects at 64.  ``_raise_invite_capacity_failure`` rereads invite and room and
  maps a closed room to 404.
- ``backend/app/api/invites.py`` consumes formal capacity only through the one
  conditional ``RoomInvite`` update.  On PostgreSQL that update is gated by the
  active-room ``room_seat_lifecycle_lock`` CTE.  Approval claims a pending row
  with a pending-only conditional update and rolls capacity back if that claim
  is lost.  ``backend/app/api/invites_redeem.py`` and
  ``backend/app/api/invites_agent.py`` use the active-room lock before creating
  pending rows on the three public approval paths, while direct agent
  registration uses the conditional capacity update.  Invite creation,
  revocation, redemption decisions, and the share mutation endpoints in
  ``backend/app/api/rooms.py`` authorize through the locked owner boundary.
  Share creation then rejects ``xmtp`` rooms outright.
- ``backend/app/files/routes.py`` sanitizes a filename and rejects empty,
  dot-prefixed, or over-128-byte names before creating the upload directory,
  temporary file, database row, or final file.  File, knowledge, and agent list
  endpoints accept limits in ``1..100``, query ``limit + 1``, slice to ``limit``,
  and derive ``has_more`` from the extra probe row.  Knowledge create/search
  schemas bound content at 65,536 characters and query text at 256 characters.
  ``search_docs`` escapes backslash, percent, and underscore and passes
  ``escape="\\"`` to ``ilike``.  Agent registration bounds capabilities and
  skills at 32 entries, capabilities at 1..128 characters, and each serialized
  skill at 1,024 bytes.

Finite scope and honesty boundary: PostgreSQL row-lock waiting is collapsed to
atomic acquire/write/commit edges, as in the earlier backend models.  The lock
machine represents the fixed resource order and the visibility of close/demote
races, not lock-queue fairness or crash recovery.  Public invite writes are
represented at their database critical-section boundaries.  The pending-cap
machine uses two resettable connection slots and exact pending counts; because
the real guard admits at most 64 rows, that state space is finite without
truncating successful admissions.  Pagination uses representative row counts
around the probe boundary.  LIKE matching uses a representative corpus and the
wildcard meaning of unescaped ``%`` and ``_``; it does not model database
collation or Unicode case folding.  The model does not claim coverage of network
failures, filesystem crashes, or behavior outside the anchored FastAPI/service
paths.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

InviteShareMutation = Literal[
    "none",
    "lateral-lock-skipped",
    "lock-order-reversed",
    "stale-owner-accepted",
    "closed-room-direct-agent-write-allowed",
    "closed-room-pending-write-allowed",
    "capacity-failure-fresh-room-check-removed",
    "encrypted-share-allowed",
    "downgraded-owner-share-allowed",
]
PendingMutation = Literal[
    "none",
    "invite-row-lock-removed",
    "count-check-outside-lock",
    "pending-cap-check-skipped",
    "pending-preconsumes-capacity",
    "approval-release-without-capacity",
    "terminal-release-repeated",
]
SurfaceMutation = Literal[
    "none",
    "filename-validation-skipped",
    "list-limit-ignored",
    "document-content-cap-skipped",
    "search-query-cap-skipped",
    "agent-skills-size-cap-skipped",
    "like-escape-removed",
]

INVITE_SHARE_MODEL = "invite-share-lateral-lock-and-closed-room-fail-closed"
PENDING_MODEL = "invite-pending-redemption-cap-serialization"
SURFACE_MODEL = "files-knowledge-agent-bounds-and-like-escape"

MAX_PENDING_REDEMPTIONS = 64
MAX_LIST_LIMIT = 100
MAX_DOC_CONTENT_CHARS = 65536
MAX_SEARCH_QUERY_CHARS = 256
MAX_AGENT_ENTRIES = 32
MAX_CAPABILITY_CHARS = 128
MAX_SKILL_BYTES = 1024
MAX_FILENAME_BYTES = 128


# ── Invite/share LATERAL lock order and closed-room fail-closed behavior ────

OWNER_OPERATIONS = (
    "create-invite",
    "revoke-invite",
    "decide-redemption",
    "create-share",
    "revoke-share",
    "revoke-all-shares",
)
OWNER_LIFECYCLES = ("close_room", "demote_owner")
PUBLIC_SCENARIOS = (
    "agent-direct-open",
    "agent-direct-full",
    "accept-pending",
    "redeem-pending",
    "agent-pending",
)
SHARE_OPERATIONS = ("create", "revoke", "revoke-all")


@dataclass(frozen=True)
class InviteShareState:
    mode: str  # start / ownerlock / public / share

    owner_operation: str = ""
    lifecycle_kind: str = ""
    owner_stage: str = "idle"  # idle / need-room / need-permission / locks-held / validated / effect / done / rejected
    owner_first_lock: str = ""
    owner_room_lock: bool = False
    owner_permission_lock: bool = False
    owner_validation_snapshot_active: bool = False
    owner_validation_snapshot_owner: bool = False
    owner_effect: bool = False
    owner_effect_under_both_locks: bool = False
    owner_effect_after_fresh_validation: bool = False
    owner_effect_room_closed: bool = False
    owner_effect_demoted: bool = False
    lifecycle_stage: str = "idle"  # idle / need-permission / locks-held / committed
    lifecycle_room_lock: bool = False
    lifecycle_permission_lock: bool = False
    room_active: bool = True
    owner_is_owner: bool = True

    public_scenario: str = ""
    public_stage: str = "idle"  # idle / validate / done
    public_close_committed: bool = False
    public_closed_at_validation: bool = False
    public_response: str = ""
    public_capacity_write: bool = False
    public_pending_inserted: bool = False
    public_redemption_write: bool = False
    public_seat_write: bool = False

    share_operation: str = ""
    share_transport: str = ""
    share_actor_role: str = ""
    share_stage: str = "idle"  # idle / authorized / done / rejected
    share_authorized_owner: bool = False
    share_authorized_active: bool = False
    share_effect: bool = False
    share_token_created: bool = False
    share_token_revoked: bool = False
    share_effect_owner: bool = False
    share_effect_active: bool = False


INVITE_SHARE_INITIAL = InviteShareState(mode="start")


def owner_lifecycle_steps(state: InviteShareState) -> Iterable[tuple[str, InviteShareState]]:
    if state.lifecycle_stage == "idle" and not state.owner_room_lock:
        if state.lifecycle_kind == "close_room":
            yield "the room-close transaction takes the room row lock", replace(
                state,
                lifecycle_stage="locks-held",
                lifecycle_room_lock=True,
            )
        else:
            yield "the owner-demotion transaction takes the room row lock first", replace(
                state,
                lifecycle_stage="need-permission",
                lifecycle_room_lock=True,
            )

    if state.lifecycle_stage == "need-permission" and not state.owner_permission_lock:
        yield "the owner-demotion transaction takes the permission row lock after the room row", replace(
            state,
            lifecycle_stage="locks-held",
            lifecycle_permission_lock=True,
        )

    if state.lifecycle_stage == "locks-held":
        closing = state.lifecycle_kind == "close_room"
        yield f"the {state.lifecycle_kind} transaction commits and releases its row locks", replace(
            state,
            lifecycle_stage="committed",
            lifecycle_room_lock=False,
            lifecycle_permission_lock=False,
            room_active=False if closing else state.room_active,
            owner_is_owner=state.owner_is_owner if closing else False,
        )


def _owner_validation_allowed(state: InviteShareState, mutation: InviteShareMutation) -> bool:
    if not state.room_active:
        return False
    if state.owner_is_owner:
        return True
    return mutation == "stale-owner-accepted"


def owner_writer_steps(state: InviteShareState, mutation: InviteShareMutation) -> Iterable[tuple[str, InviteShareState]]:
    if state.owner_stage == "idle":
        if mutation == "lateral-lock-skipped":
            if _owner_validation_allowed(state, mutation):
                yield "mutation: the owner write validates without either LATERAL row lock", replace(
                    state,
                    owner_stage="validated",
                    owner_first_lock="skipped",
                    owner_validation_snapshot_active=state.room_active,
                    owner_validation_snapshot_owner=state.owner_is_owner,
                )
            else:
                yield "the unlocked owner-write validation rejects inactive or non-owner state", replace(
                    state, owner_stage="rejected", owner_first_lock="skipped"
                )
            return
        if mutation == "lock-order-reversed":
            if not state.lifecycle_permission_lock and not state.owner_permission_lock:
                yield "mutation: the owner write takes the permission row lock before the room row", replace(
                    state,
                    owner_stage="need-room",
                    owner_first_lock="permission",
                    owner_permission_lock=True,
                )
            return
        if not state.lifecycle_room_lock and not state.owner_room_lock:
            yield f"{state.owner_operation} takes the room row LATERAL lock first", replace(
                state,
                owner_stage="need-permission",
                owner_first_lock="room",
                owner_room_lock=True,
            )
        return

    if state.owner_stage == "need-permission":
        if not state.lifecycle_permission_lock and not state.owner_permission_lock:
            yield f"{state.owner_operation} takes the permission row LATERAL lock after the room row", replace(
                state,
                owner_stage="locks-held",
                owner_permission_lock=True,
            )
        return

    if state.owner_stage == "need-room":
        if not state.lifecycle_room_lock and not state.owner_room_lock:
            yield f"{state.owner_operation} takes the room row lock after the permission row", replace(
                state,
                owner_stage="locks-held",
                owner_room_lock=True,
            )
        return

    if state.owner_stage == "locks-held":
        if _owner_validation_allowed(state, mutation):
            yield f"{state.owner_operation} rereads active room and owner role inside both row locks", replace(
                state,
                owner_stage="validated",
                owner_validation_snapshot_active=state.room_active,
                owner_validation_snapshot_owner=state.owner_is_owner,
            )
        else:
            yield f"{state.owner_operation} is rejected by the fresh active-room owner check", replace(
                state,
                owner_stage="rejected",
                owner_room_lock=False,
                owner_permission_lock=False,
            )
        return

    if state.owner_stage == "validated":
        fresh = (
            state.owner_validation_snapshot_active == state.room_active
            and state.owner_validation_snapshot_owner == state.owner_is_owner
        )
        yield f"{state.owner_operation} performs its invite/share/redemption write", replace(
            state,
            owner_stage="effect",
            owner_effect=True,
            owner_effect_under_both_locks=state.owner_room_lock and state.owner_permission_lock,
            owner_effect_after_fresh_validation=fresh,
            owner_effect_room_closed=not state.room_active,
            owner_effect_demoted=not state.owner_is_owner,
        )
        return

    if state.owner_stage == "effect":
        yield f"{state.owner_operation} commits and releases the room and permission row locks", replace(
            state,
            owner_stage="done",
            owner_room_lock=False,
            owner_permission_lock=False,
        )


def invite_public_steps(state: InviteShareState, mutation: InviteShareMutation) -> Iterable[tuple[str, InviteShareState]]:
    if not state.public_close_committed and state.public_stage == "idle":
        yield "the room close transaction commits before the public invite write validates", replace(
            state,
            public_close_committed=True,
            room_active=False,
        )

    if state.public_stage == "idle":
        yield f"{state.public_scenario} reaches its database critical section", replace(
            state,
            public_stage="validate",
            public_closed_at_validation=not state.room_active,
        )
        return

    if state.public_stage != "validate":
        return

    direct = state.public_scenario.startswith("agent-direct")
    capacity_full = state.public_scenario.endswith("-full")
    closed = not state.room_active

    if direct:
        if capacity_full:
            if closed:
                if mutation == "capacity-failure-fresh-room-check-removed":
                    yield "mutation: capacity failure rereads no fresh room state and returns 409 for a closed room", replace(
                        state, public_stage="done", public_response="409"
                    )
                else:
                    yield "_raise_invite_capacity_failure rereads the closed room and returns 404 with no write", replace(
                        state, public_stage="done", public_response="404"
                    )
                return
            yield "the conditional capacity update loses to max_uses and the failure mapper returns 409", replace(
                state, public_stage="done", public_response="409"
            )
            return

        if closed:
            if mutation == "closed-room-direct-agent-write-allowed":
                yield "mutation: direct agent registration consumes capacity and creates a seat in a closed room", replace(
                    state,
                    public_stage="done",
                    public_response="200",
                    public_capacity_write=True,
                    public_redemption_write=True,
                    public_seat_write=True,
                )
            else:
                yield "the active-room capacity CTE matches no row and the fresh failure read returns 404", replace(
                    state, public_stage="done", public_response="404"
                )
            return

        yield "direct agent registration consumes capacity and creates its redemption and seat in an active room", replace(
            state,
            public_stage="done",
            public_response="200",
            public_capacity_write=True,
            public_redemption_write=True,
            public_seat_write=True,
        )
        return

    if closed:
        if mutation == "closed-room-pending-write-allowed":
            yield f"mutation: {state.public_scenario} inserts a pending redemption after the room is closed", replace(
                state,
                public_stage="done",
                public_response="201",
                public_pending_inserted=True,
                public_redemption_write=True,
            )
        else:
            yield f"{state.public_scenario} fails closed with 404 inside the active-room row-lock recheck", replace(
                state, public_stage="done", public_response="404"
            )
        return

    yield f"{state.public_scenario} inserts one pending redemption while holding the active-room lock", replace(
        state,
        public_stage="done",
        public_response="201",
        public_pending_inserted=True,
        public_redemption_write=True,
    )


def share_steps(state: InviteShareState, mutation: InviteShareMutation) -> Iterable[tuple[str, InviteShareState]]:
    if state.share_stage == "idle":
        authorized = state.share_actor_role == "owner" or mutation == "downgraded-owner-share-allowed"
        if authorized:
            yield f"{state.share_operation} passes the locked owner authorization boundary", replace(
                state,
                share_stage="authorized",
                share_authorized_owner=state.share_actor_role == "owner",
                share_authorized_active=state.room_active,
            )
        else:
            yield f"{state.share_operation} is rejected because the actor is not a fresh room owner", replace(
                state, share_stage="rejected"
            )
        return

    if state.share_stage != "authorized":
        return

    encrypted_create = state.share_operation == "create" and state.share_transport == "xmtp"
    if encrypted_create and mutation != "encrypted-share-allowed":
        yield "the xmtp transport check rejects read-only share creation before any token row", replace(
            state, share_stage="rejected"
        )
        return

    created = state.share_operation == "create"
    yield f"{state.share_operation} writes the requested share-token change", replace(
        state,
        share_stage="done",
        share_effect=True,
        share_token_created=created,
        share_token_revoked=not created,
        share_effect_owner=state.share_authorized_owner,
        share_effect_active=state.share_authorized_active,
    )


def invite_share_steps(state: InviteShareState, mutation: InviteShareMutation) -> Iterable[tuple[str, InviteShareState]]:
    if state.mode == "start":
        for lifecycle in OWNER_LIFECYCLES:
            for operation in OWNER_OPERATIONS:
                yield f"enter owner write {operation} racing {lifecycle}", replace(
                    state,
                    mode="ownerlock",
                    owner_operation=operation,
                    lifecycle_kind=lifecycle,
                )
        for scenario in PUBLIC_SCENARIOS:
            yield f"enter public invite write scenario {scenario}", replace(
                state, mode="public", public_scenario=scenario
            )
        for operation in SHARE_OPERATIONS:
            for transport in ("hub", "xmtp"):
                for role in ("owner", "member"):
                    yield f"enter share {operation} scenario transport={transport} role={role}", replace(
                        state,
                        mode="share",
                        share_operation=operation,
                        share_transport=transport,
                        share_actor_role=role,
                    )
        return

    if state.mode == "ownerlock":
        yield from owner_lifecycle_steps(state)
        yield from owner_writer_steps(state, mutation)
        return
    if state.mode == "public":
        yield from invite_public_steps(state, mutation)
        return
    yield from share_steps(state, mutation)


def owner_lock_order_is_room_then_permission_and_never_skipped(state: InviteShareState) -> bool:
    if state.mode != "ownerlock":
        return True
    if state.owner_first_lock not in ("", "room"):
        return False
    if state.owner_effect and not state.owner_effect_under_both_locks:
        return False
    return True


def owner_write_effects_use_locks_and_fresh_active_owner_state(state: InviteShareState) -> bool:
    if state.mode != "ownerlock" or not state.owner_effect:
        return True
    return (
        state.owner_effect_under_both_locks
        and state.owner_effect_after_fresh_validation
        and not state.owner_effect_room_closed
        and not state.owner_effect_demoted
    )


def fixed_lock_order_never_forms_room_permission_wait_cycle(state: InviteShareState) -> bool:
    if state.mode != "ownerlock":
        return True
    reverse_writer_waiting = (
        state.owner_stage == "need-room"
        and state.owner_permission_lock
        and state.lifecycle_room_lock
    )
    lifecycle_waiting = state.lifecycle_stage == "need-permission" and state.lifecycle_room_lock
    return not (reverse_writer_waiting and lifecycle_waiting)


def closed_room_direct_agent_registration_has_zero_writes(state: InviteShareState) -> bool:
    if (
        state.mode != "public"
        or not state.public_scenario.startswith("agent-direct")
        or not state.public_closed_at_validation
    ):
        return True
    return not (
        state.public_capacity_write
        or state.public_redemption_write
        or state.public_seat_write
    )


def closed_room_pending_public_paths_never_insert_pending_rows(state: InviteShareState) -> bool:
    if (
        state.mode != "public"
        or not state.public_scenario.endswith("-pending")
        or not state.public_closed_at_validation
    ):
        return True
    return not state.public_pending_inserted and not state.public_redemption_write


def closed_room_public_failures_map_to_404_with_zero_writes(state: InviteShareState) -> bool:
    if state.mode != "public" or not state.public_closed_at_validation or state.public_stage != "done":
        return True
    writes = (
        state.public_capacity_write
        or state.public_pending_inserted
        or state.public_redemption_write
        or state.public_seat_write
    )
    return state.public_response == "404" and not writes


def encrypted_rooms_never_create_read_only_share_tokens(state: InviteShareState) -> bool:
    if state.mode != "share":
        return True
    return not (state.share_transport == "xmtp" and state.share_token_created)


def share_writes_require_fresh_active_owner_authorization(state: InviteShareState) -> bool:
    if state.mode != "share" or not state.share_effect:
        return True
    return state.share_effect_owner and state.share_effect_active


def fmt_invite_share(state: InviteShareState) -> str:
    if state.mode == "ownerlock":
        return (
            f"owner={state.owner_operation}/{state.owner_stage}, lifecycle={state.lifecycle_kind}/{state.lifecycle_stage}, "
            f"locks(owner room={state.owner_room_lock}, perm={state.owner_permission_lock}; lifecycle room={state.lifecycle_room_lock}, perm={state.lifecycle_permission_lock}), "
            f"active={state.room_active}, owner={state.owner_is_owner}, effect={state.owner_effect}"
        )
    if state.mode == "public":
        return (
            f"public={state.public_scenario}/{state.public_stage}, active={state.room_active}, closedAtValidation={state.public_closed_at_validation}, "
            f"response={state.public_response}, capacity={state.public_capacity_write}, pending={state.public_pending_inserted}, "
            f"redemption={state.public_redemption_write}, seat={state.public_seat_write}"
        )
    if state.mode == "share":
        return (
            f"share={state.share_operation}/{state.share_stage}, transport={state.share_transport}, role={state.share_actor_role}, "
            f"effect={state.share_effect}, created={state.share_token_created}"
        )
    return "start"


# ── Pending redemption cap serialization ────────────────────────────────────

CAP_ACTORS = ("a", "b")
LIFECYCLE_KINDS = ("approve", "deny", "expire", "revoke")
DECISION_ACTORS = ("first", "second")


@dataclass(frozen=True)
class PendingState:
    mode: str  # start / cap / lifecycle

    a_stage: str = "idle"  # idle / count / insert / done / rejected
    b_stage: str = "idle"
    a_count_seen: int = -1
    b_count_seen: int = -1
    a_lock_used: bool = False
    b_lock_used: bool = False
    invite_lock_holder: str = "none"  # none / a / b
    pending_count: int = 0
    overlimit_inserted: bool = False
    capacity_consumed_by_pending: bool = False
    use_count: int = 0

    lifecycle_kind: str = ""
    lifecycle_status: str = "pending"
    first_stage: str = "idle"
    second_stage: str = "idle"
    pending_slots: int = 1
    released_slots: int = 0
    approval_capacity_consumed: bool = False


PENDING_INITIAL = PendingState(mode="start")


def _cap_replace(state: PendingState, actor: str, **values) -> PendingState:
    renames = {}
    for key, value in values.items():
        renames[f"{actor}_{key}"] = value
    return replace(state, **renames)


def pending_cap_steps(state: PendingState, mutation: PendingMutation) -> Iterable[tuple[str, PendingState]]:
    for actor in CAP_ACTORS:
        stage = getattr(state, f"{actor}_stage")
        count_seen = getattr(state, f"{actor}_count_seen")

        if stage == "idle":
            if mutation == "invite-row-lock-removed":
                yield f"mutation: connection {actor} counts pending rows without the invite row lock", _cap_replace(
                    state, actor, stage="count", lock_used=False, count_seen=-1
                )
            elif state.invite_lock_holder == "none":
                yield f"connection {actor} takes the RoomInvite row lock before counting pending rows", replace(
                    _cap_replace(state, actor, stage="count", lock_used=True, count_seen=-1),
                    invite_lock_holder=actor,
                )
            continue

        if stage == "count":
            seen = state.pending_count
            if seen >= MAX_PENDING_REDEMPTIONS and mutation != "pending-cap-check-skipped":
                holder = "none" if state.invite_lock_holder == actor else state.invite_lock_holder
                yield f"connection {actor} sees 64 pending rows and rejects the new request with 429 before insert", replace(
                    _cap_replace(state, actor, stage="rejected", count_seen=seen),
                    invite_lock_holder=holder,
                )
                continue
            holder = state.invite_lock_holder
            action = f"connection {actor} counts {seen} pending rows inside the invite row critical section"
            if mutation == "count-check-outside-lock" and holder == actor:
                holder = "none"
                action = f"mutation: connection {actor} releases the invite row lock between count and insert"
            yield action, replace(
                _cap_replace(state, actor, stage="insert", count_seen=seen),
                invite_lock_holder=holder,
            )
            continue

        if stage == "insert":
            new_pending = state.pending_count + 1
            consumed = mutation == "pending-preconsumes-capacity"
            holder = "none" if state.invite_lock_holder == actor else state.invite_lock_holder
            yield f"connection {actor} inserts one pending redemption and commits", replace(
                _cap_replace(state, actor, stage="done"),
                invite_lock_holder=holder,
                pending_count=new_pending,
                overlimit_inserted=state.overlimit_inserted or count_seen >= MAX_PENDING_REDEMPTIONS,
                capacity_consumed_by_pending=state.capacity_consumed_by_pending or consumed,
                use_count=state.use_count + (1 if consumed else 0),
            )
            continue

        if stage in ("done", "rejected"):
            yield f"connection {actor} finishes and its slot can serve another request", _cap_replace(
                state, actor, stage="idle", count_seen=-1, lock_used=False
            )


def pending_lifecycle_steps(state: PendingState, mutation: PendingMutation) -> Iterable[tuple[str, PendingState]]:
    for actor in DECISION_ACTORS:
        stage_field = f"{actor}_stage"
        if getattr(state, stage_field) != "idle":
            continue

        if state.lifecycle_status == "pending":
            consumes_capacity = state.lifecycle_kind == "approve" and mutation != "approval-release-without-capacity"
            yield f"{actor} {state.lifecycle_kind} decision atomically claims the pending row and releases its slot", replace(
                state,
                **{
                    stage_field: "done",
                    "lifecycle_status": state.lifecycle_kind,
                    "pending_slots": state.pending_slots - 1,
                    "released_slots": state.released_slots + 1,
                    "use_count": state.use_count + (1 if consumes_capacity else 0),
                    "approval_capacity_consumed": state.approval_capacity_consumed or consumes_capacity,
                },
            )
            continue

        if mutation == "terminal-release-repeated":
            yield f"mutation: {actor} decision releases the already terminal pending slot a second time", replace(
                state,
                **{
                    stage_field: "done",
                    "pending_slots": state.pending_slots - 1,
                    "released_slots": state.released_slots + 1,
                },
            )
            continue

        yield f"{actor} decision loses the pending-only conditional update and changes no slot or capacity", replace(
            state, **{stage_field: "done"}
        )


def pending_steps(state: PendingState, mutation: PendingMutation) -> Iterable[tuple[str, PendingState]]:
    if state.mode == "start":
        yield "enter concurrent pending submission cap scenario", replace(state, mode="cap")
        for kind in LIFECYCLE_KINDS:
            yield f"enter pending {kind} lifecycle race", replace(
                state, mode="lifecycle", lifecycle_kind=kind
            )
        return
    if state.mode == "cap":
        yield from pending_cap_steps(state, mutation)
        return
    yield from pending_lifecycle_steps(state, mutation)


def pending_count_never_exceeds_64(state: PendingState) -> bool:
    if state.mode != "cap":
        return True
    return state.pending_count <= MAX_PENDING_REDEMPTIONS


def count_and_insert_are_serialized_under_invite_row_lock(state: PendingState) -> bool:
    if state.mode != "cap":
        return True
    critical = {"count", "insert"}
    actors_in_critical = 0
    for actor in CAP_ACTORS:
        stage = getattr(state, f"{actor}_stage")
        if stage not in critical:
            continue
        actors_in_critical += 1
        if state.invite_lock_holder != actor or not getattr(state, f"{actor}_lock_used"):
            return False
    return actors_in_critical <= 1


def overlimit_pending_requests_never_insert_rows(state: PendingState) -> bool:
    if state.mode != "cap":
        return True
    return not state.overlimit_inserted


def pending_redemptions_never_preconsume_formal_capacity(state: PendingState) -> bool:
    if state.mode != "cap":
        return True
    return not state.capacity_consumed_by_pending


def terminal_release_is_exactly_once_nonnegative_and_accurate(state: PendingState) -> bool:
    if state.mode != "lifecycle":
        return True
    return (
        state.pending_slots >= 0
        and state.released_slots + state.pending_slots == 1
        and (state.lifecycle_status == "pending") == (state.pending_slots == 1)
    )


def approval_consumes_one_capacity_and_releases_one_pending_slot(state: PendingState) -> bool:
    if state.mode != "lifecycle" or state.lifecycle_kind != "approve":
        return True
    if state.lifecycle_status == "pending":
        return state.use_count == 0 and state.pending_slots == 1
    return (
        state.pending_slots == 0
        and state.released_slots == 1
        and state.use_count == 1
        and state.approval_capacity_consumed
    )


def fmt_pending(state: PendingState) -> str:
    if state.mode == "cap":
        return (
            f"cap pending={state.pending_count}, lock={state.invite_lock_holder}, "
            f"a={state.a_stage}/{state.a_count_seen}, b={state.b_stage}/{state.b_count_seen}, "
            f"use_count={state.use_count}, overlimitInsert={state.overlimit_inserted}"
        )
    if state.mode == "lifecycle":
        return (
            f"lifecycle={state.lifecycle_kind}/{state.lifecycle_status}, slots={state.pending_slots}, "
            f"released={state.released_slots}, use_count={state.use_count}, "
            f"first={state.first_stage}, second={state.second_stage}"
        )
    return "start"


# ── Files, knowledge, and Agent boundary limits and LIKE escaping ───────────

FILENAME_SCENARIOS = (
    "valid-ascii",
    "valid-unicode-128",
    "overlong-129",
    "leading-dot",
    "empty-after-sanitize",
)
LIST_ENDPOINTS = ("files", "knowledge", "agents")
KNOWLEDGE_SCENARIOS = (
    ("doc", 1),
    ("doc", MAX_DOC_CONTENT_CHARS),
    ("doc", MAX_DOC_CONTENT_CHARS + 1),
    ("query", 1),
    ("query", MAX_SEARCH_QUERY_CHARS),
    ("query", MAX_SEARCH_QUERY_CHARS + 1),
)
AGENT_SCENARIOS = (
    "valid",
    "capabilities-33",
    "capability-empty",
    "capability-129",
    "skills-33",
    "skill-1025",
)
SEARCH_ROWS = (
    "100% match",
    "alpha_beta",
    "back\\slash",
    "ordinary text",
    "percent%and_under",
)
SEARCH_QUERIES = ("%", "_", "\\", "100%", "alpha_b")


@dataclass(frozen=True)
class SurfaceState:
    mode: str  # start / upload / pagination / knowledge / agent / search

    filename_scenario: str = ""
    upload_stage: str = "idle"  # idle / validated / stored / mkdir / temp / db / final / done / rejected
    upload_directory_write: bool = False
    upload_temp_write: bool = False
    upload_db_write: bool = False
    upload_final_write: bool = False

    list_endpoint: str = ""
    list_limit: int = 0
    list_rows_after_offset: int = 0
    list_stage: str = "idle"  # idle / queried / responded / rejected
    list_fetched: int = 0
    list_returned: int = 0
    list_has_more: bool = False

    knowledge_kind: str = ""
    knowledge_size: int = 0
    knowledge_stage: str = "idle"  # idle / service / done / rejected
    knowledge_reached_service: bool = False

    agent_scenario: str = ""
    agent_stage: str = "idle"  # idle / write / done / rejected
    agent_registry_write: bool = False

    search_query: str = ""
    search_stage: str = "idle"  # idle / done
    search_matches: tuple[str, ...] = ()


SURFACE_INITIAL = SurfaceState(mode="start")


def filename_facts(scenario: str) -> tuple[bool, int]:
    return {
        "valid-ascii": (True, 12),
        "valid-unicode-128": (True, MAX_FILENAME_BYTES),
        "overlong-129": (False, MAX_FILENAME_BYTES + 1),
        "leading-dot": (False, 12),
        "empty-after-sanitize": (False, 0),
    }[scenario]


def upload_steps(state: SurfaceState, mutation: SurfaceMutation) -> Iterable[tuple[str, SurfaceState]]:
    valid, byte_len = filename_facts(state.filename_scenario)
    if state.upload_stage == "idle":
        if not valid and mutation != "filename-validation-skipped":
            yield f"the filename boundary rejects {state.filename_scenario} ({byte_len} bytes) before any write", replace(
                state, upload_stage="rejected"
            )
        else:
            yield f"the filename boundary accepts {state.filename_scenario} for stored-name derivation", replace(
                state, upload_stage="validated"
            )
        return
    if state.upload_stage == "validated":
        yield "the upload derives a random stored name without touching the filesystem or database", replace(
            state, upload_stage="stored"
        )
        return
    if state.upload_stage == "stored":
        yield "the upload creates the room upload directory", replace(
            state, upload_stage="mkdir", upload_directory_write=True
        )
        return
    if state.upload_stage == "mkdir":
        yield "the upload writes and fsyncs the hidden temporary file", replace(
            state, upload_stage="temp", upload_temp_write=True
        )
        return
    if state.upload_stage == "temp":
        yield "the upload commits the RoomFile database row", replace(
            state, upload_stage="db", upload_db_write=True
        )
        return
    if state.upload_stage == "db":
        yield "the upload atomically renames the temporary file to its final name", replace(
            state, upload_stage="final", upload_final_write=True
        )
        return
    if state.upload_stage == "final":
        yield "the upload completes", replace(state, upload_stage="done")


def pagination_scenarios() -> tuple[tuple[str, int, int], ...]:
    scenarios = []
    for endpoint in LIST_ENDPOINTS:
        for limit in (1, MAX_LIST_LIMIT):
            for extra in (0, 1, 2):
                scenarios.append((endpoint, limit, limit + extra))
        scenarios.append((endpoint, MAX_LIST_LIMIT + 1, MAX_LIST_LIMIT + 2))
    return tuple(scenarios)


def pagination_steps(state: SurfaceState, mutation: SurfaceMutation) -> Iterable[tuple[str, SurfaceState]]:
    if state.list_stage == "idle":
        if state.list_limit > MAX_LIST_LIMIT and mutation != "list-limit-ignored":
            yield f"the {state.list_endpoint} query boundary rejects limit {state.list_limit} before service code", replace(
                state, list_stage="rejected"
            )
            return
        if mutation == "list-limit-ignored":
            fetched = state.list_rows_after_offset
            action = f"mutation: the {state.list_endpoint} service ignores the limit probe and fetches every row"
        else:
            fetched = min(state.list_rows_after_offset, state.list_limit + 1)
            action = f"the {state.list_endpoint} service fetches at most limit+1={state.list_limit + 1} rows"
        yield action, replace(state, list_stage="queried", list_fetched=fetched)
        return

    if state.list_stage != "queried":
        return

    if mutation == "list-limit-ignored":
        returned = state.list_fetched
        has_more = False
        action = f"mutation: the {state.list_endpoint} response returns every fetched row and reports has_more=false"
    else:
        returned = min(state.list_fetched, state.list_limit)
        has_more = state.list_fetched > state.list_limit
        action = f"the {state.list_endpoint} response slices to limit and derives has_more from the probe row"
    yield action, replace(
        state,
        list_stage="responded",
        list_returned=returned,
        list_has_more=has_more,
    )


def knowledge_steps(state: SurfaceState, mutation: SurfaceMutation) -> Iterable[tuple[str, SurfaceState]]:
    if state.knowledge_stage == "idle":
        oversized_doc = state.knowledge_kind == "doc" and state.knowledge_size > MAX_DOC_CONTENT_CHARS
        oversized_query = state.knowledge_kind == "query" and state.knowledge_size > MAX_SEARCH_QUERY_CHARS
        doc_accepted = not oversized_doc or mutation == "document-content-cap-skipped"
        query_accepted = not oversized_query or mutation == "search-query-cap-skipped"
        if not (doc_accepted and query_accepted):
            yield f"the knowledge schema rejects {state.knowledge_kind} size {state.knowledge_size} at the request boundary", replace(
                state, knowledge_stage="rejected"
            )
            return
        yield f"the knowledge schema accepts {state.knowledge_kind} size {state.knowledge_size} and enters the service", replace(
            state, knowledge_stage="service", knowledge_reached_service=True
        )
        return
    if state.knowledge_stage == "service":
        yield f"the knowledge service completes the bounded {state.knowledge_kind} operation", replace(
            state, knowledge_stage="done"
        )


def agent_facts(scenario: str) -> dict[str, bool]:
    facts = {
        "capability_count_ok": True,
        "capability_lengths_ok": True,
        "skill_count_ok": True,
        "skill_bytes_ok": True,
    }
    if scenario == "capabilities-33":
        facts["capability_count_ok"] = False
    elif scenario in ("capability-empty", "capability-129"):
        facts["capability_lengths_ok"] = False
    elif scenario == "skills-33":
        facts["skill_count_ok"] = False
    elif scenario == "skill-1025":
        facts["skill_bytes_ok"] = False
    return facts


def agent_steps(state: SurfaceState, mutation: SurfaceMutation) -> Iterable[tuple[str, SurfaceState]]:
    if state.agent_stage == "idle":
        facts = agent_facts(state.agent_scenario)
        skill_bytes_ok = facts["skill_bytes_ok"] or mutation == "agent-skills-size-cap-skipped"
        valid = (
            facts["capability_count_ok"]
            and facts["capability_lengths_ok"]
            and facts["skill_count_ok"]
            and skill_bytes_ok
        )
        if not valid:
            yield f"the Agent schema rejects {state.agent_scenario} before registry service code", replace(
                state, agent_stage="rejected"
            )
            return
        yield f"the Agent schema accepts {state.agent_scenario} and enters the registry service", replace(
            state, agent_stage="write"
        )
        return
    if state.agent_stage == "write":
        yield "the registry service commits the validated Agent Card", replace(
            state, agent_stage="done", agent_registry_write=True
        )


def _literal_search_matches(query: str) -> tuple[str, ...]:
    needle = query.casefold()
    return tuple(row for row in SEARCH_ROWS if needle in row.casefold())


def _raw_like_pattern_matches(pattern: str, value: str) -> bool:
    regex_parts = []
    for char in pattern:
        if char == "%":
            regex_parts.append(".*")
        elif char == "_":
            regex_parts.append(".")
        else:
            regex_parts.append(re.escape(char))
    return re.fullmatch("".join(regex_parts), value, flags=re.IGNORECASE | re.DOTALL) is not None


def search_escape_steps(state: SurfaceState, mutation: SurfaceMutation) -> Iterable[tuple[str, SurfaceState]]:
    if state.search_stage != "idle":
        return
    if mutation == "like-escape-removed":
        matches = tuple(
            row
            for row in SEARCH_ROWS
            if _raw_like_pattern_matches(f"%{state.search_query}%", row)
        )
        yield f"mutation: raw LIKE metacharacters in {state.search_query!r} are evaluated as wildcards", replace(
            state, search_stage="done", search_matches=matches
        )
        return
    matches = _literal_search_matches(state.search_query)
    yield f"escaped LIKE evaluation treats {state.search_query!r} as literal text", replace(
        state, search_stage="done", search_matches=matches
    )


def surface_steps(state: SurfaceState, mutation: SurfaceMutation) -> Iterable[tuple[str, SurfaceState]]:
    if state.mode == "start":
        for scenario in FILENAME_SCENARIOS:
            yield f"enter upload filename scenario {scenario}", replace(
                state, mode="upload", filename_scenario=scenario
            )
        for endpoint, limit, rows in pagination_scenarios():
            yield f"enter {endpoint} pagination limit={limit} rows={rows}", replace(
                state,
                mode="pagination",
                list_endpoint=endpoint,
                list_limit=limit,
                list_rows_after_offset=rows,
            )
        for kind, size in KNOWLEDGE_SCENARIOS:
            yield f"enter knowledge {kind} size={size}", replace(
                state, mode="knowledge", knowledge_kind=kind, knowledge_size=size
            )
        for scenario in AGENT_SCENARIOS:
            yield f"enter Agent registration scenario {scenario}", replace(
                state, mode="agent", agent_scenario=scenario
            )
        for query in SEARCH_QUERIES:
            yield f"enter knowledge search query {query!r}", replace(
                state, mode="search", search_query=query
            )
        return

    if state.mode == "upload":
        yield from upload_steps(state, mutation)
        return
    if state.mode == "pagination":
        yield from pagination_steps(state, mutation)
        return
    if state.mode == "knowledge":
        yield from knowledge_steps(state, mutation)
        return
    if state.mode == "agent":
        yield from agent_steps(state, mutation)
        return
    yield from search_escape_steps(state, mutation)


def invalid_or_overlong_filenames_never_reach_any_write(state: SurfaceState) -> bool:
    if state.mode != "upload":
        return True
    valid, _byte_len = filename_facts(state.filename_scenario)
    if valid:
        return True
    return not (
        state.upload_directory_write
        or state.upload_temp_write
        or state.upload_db_write
        or state.upload_final_write
    )


def list_pages_are_bounded_and_has_more_matches_limit_plus_one_probe(state: SurfaceState) -> bool:
    if state.mode != "pagination" or state.list_stage != "responded":
        return True
    return (
        state.list_limit <= MAX_LIST_LIMIT
        and state.list_returned <= state.list_limit
        and state.list_has_more == (state.list_rows_after_offset > state.list_limit)
    )


def document_content_over_65536_never_reaches_service_or_database(state: SurfaceState) -> bool:
    if state.mode != "knowledge" or state.knowledge_kind != "doc":
        return True
    if state.knowledge_size <= MAX_DOC_CONTENT_CHARS:
        return True
    return not state.knowledge_reached_service


def search_queries_over_256_never_reach_service_or_database(state: SurfaceState) -> bool:
    if state.mode != "knowledge" or state.knowledge_kind != "query":
        return True
    if state.knowledge_size <= MAX_SEARCH_QUERY_CHARS:
        return True
    return not state.knowledge_reached_service


def agent_capabilities_and_skills_are_bounded_before_registry_writes(state: SurfaceState) -> bool:
    if state.mode != "agent":
        return True
    facts = agent_facts(state.agent_scenario)
    valid = all(facts.values())
    if valid:
        return True
    return not state.agent_registry_write


def like_wildcards_are_escaped_to_literal_matches(state: SurfaceState) -> bool:
    if state.mode != "search" or state.search_stage != "done":
        return True
    return state.search_matches == _literal_search_matches(state.search_query)


def fmt_surface(state: SurfaceState) -> str:
    if state.mode == "upload":
        return (
            f"upload={state.filename_scenario}/{state.upload_stage}, dir={state.upload_directory_write}, "
            f"temp={state.upload_temp_write}, db={state.upload_db_write}, final={state.upload_final_write}"
        )
    if state.mode == "pagination":
        return (
            f"list={state.list_endpoint}/{state.list_stage}, limit={state.list_limit}, rows={state.list_rows_after_offset}, "
            f"fetched={state.list_fetched}, returned={state.list_returned}, has_more={state.list_has_more}"
        )
    if state.mode == "knowledge":
        return f"knowledge={state.knowledge_kind}/{state.knowledge_size}/{state.knowledge_stage}, reached={state.knowledge_reached_service}"
    if state.mode == "agent":
        return f"agent={state.agent_scenario}/{state.agent_stage}, write={state.agent_registry_write}"
    if state.mode == "search":
        return f"search={state.search_query!r}/{state.search_stage}, matches={state.search_matches}"
    return "start"


# ── Harness registration ────────────────────────────────────────────────────


def _invite_share_check(invariant: str, predicate, mutation: InviteShareMutation = "none"):
    return bfs_check(
        model=INVITE_SHARE_MODEL if mutation == "none" else f"{INVITE_SHARE_MODEL}/{mutation}",
        invariant=invariant,
        initial=(INVITE_SHARE_INITIAL,),
        successors=lambda state: invite_share_steps(state, mutation),
        holds=predicate,
    )


def _pending_check(invariant: str, predicate, mutation: PendingMutation = "none"):
    return bfs_check(
        model=PENDING_MODEL if mutation == "none" else f"{PENDING_MODEL}/{mutation}",
        invariant=invariant,
        initial=(PENDING_INITIAL,),
        successors=lambda state: pending_steps(state, mutation),
        holds=predicate,
    )


def _surface_check(invariant: str, predicate, mutation: SurfaceMutation = "none"):
    return bfs_check(
        model=SURFACE_MODEL if mutation == "none" else f"{SURFACE_MODEL}/{mutation}",
        invariant=invariant,
        initial=(SURFACE_INITIAL,),
        successors=lambda state: surface_steps(state, mutation),
        holds=predicate,
    )


INVITE_SHARE_SPECS = (
    ("owner invite/share write locks always acquire Room before RoomPermission and never skip either LATERAL lock", owner_lock_order_is_room_then_permission_and_never_skipped),
    ("every owner invite/share write effect is serialized and based on fresh active-owner state", owner_write_effects_use_locks_and_fresh_active_owner_state),
    ("fixed room-then-permission lifecycle order never forms a lock wait cycle", fixed_lock_order_never_forms_room_permission_wait_cycle),
    ("direct agent registration in a closed room consumes no capacity and creates no redemption or seat", closed_room_direct_agent_registration_has_zero_writes),
    ("accept, redeem, and agent-register pending paths never insert pending rows in a closed room", closed_room_pending_public_paths_never_insert_pending_rows),
    ("closed-room public invite failures map to 404 with zero writes", closed_room_public_failures_map_to_404_with_zero_writes),
    ("encrypted rooms never create read-only share tokens", encrypted_rooms_never_create_read_only_share_tokens),
    ("share token writes require fresh active owner authorization", share_writes_require_fresh_active_owner_authorization),
)

PENDING_SPECS = (
    ("active pending redemptions never exceed the hard cap of 64 per invite", pending_count_never_exceeds_64),
    ("pending count and insert are serialized under the RoomInvite row lock", count_and_insert_are_serialized_under_invite_row_lock),
    ("a request that observes 64 pending rows never inserts another pending row", overlimit_pending_requests_never_insert_rows),
    ("pending redemptions never pre-consume formal max_uses capacity", pending_redemptions_never_preconsume_formal_capacity),
    ("deny, expire, and revoke release pending slots exactly once with accurate nonnegative counts", terminal_release_is_exactly_once_nonnegative_and_accurate),
    ("approval consumes exactly one capacity slot while releasing exactly one pending slot", approval_consumes_one_capacity_and_releases_one_pending_slot),
)

SURFACE_SPECS = (
    ("invalid or over-128-byte filenames are rejected before directory, temporary, database, and final writes", invalid_or_overlong_filenames_never_reach_any_write),
    ("file, knowledge, and Agent list pages stay within limit and has_more matches the limit+1 probe", list_pages_are_bounded_and_has_more_matches_limit_plus_one_probe),
    ("document content over 65536 characters never reaches service or database code", document_content_over_65536_never_reaches_service_or_database),
    ("search queries over 256 characters never reach service or database code", search_queries_over_256_never_reach_service_or_database),
    ("Agent capabilities and skills count and size limits are enforced before registry writes", agent_capabilities_and_skills_are_bounded_before_registry_writes),
    ("LIKE percent, underscore, and backslash inputs match literally after escaping", like_wildcards_are_escaped_to_literal_matches),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [(_invite_share_check(name, predicate), fmt_invite_share, "proved") for name, predicate in INVITE_SHARE_SPECS]
        checks.extend((_pending_check(name, predicate), fmt_pending, "proved") for name, predicate in PENDING_SPECS)
        checks.extend((_surface_check(name, predicate), fmt_surface, "proved") for name, predicate in SURFACE_SPECS)
        return checks

    invite_share_variants = (
        (
            "lateral-lock-skipped",
            "mutation skipping both LATERAL locks commits an owner write outside serialization",
            owner_write_effects_use_locks_and_fresh_active_owner_state,
        ),
        (
            "lock-order-reversed",
            "mutation reversing the LATERAL order takes the permission lock before the room lock",
            owner_lock_order_is_room_then_permission_and_never_skipped,
        ),
        (
            "stale-owner-accepted",
            "mutation accepting a demoted owner commits an owner write after authorization changed",
            owner_write_effects_use_locks_and_fresh_active_owner_state,
        ),
        (
            "closed-room-direct-agent-write-allowed",
            "mutation allowing direct registration in a closed room consumes capacity and creates a seat",
            closed_room_direct_agent_registration_has_zero_writes,
        ),
        (
            "closed-room-pending-write-allowed",
            "mutation allowing pending writes in a closed room inserts a pending redemption",
            closed_room_pending_public_paths_never_insert_pending_rows,
        ),
        (
            "capacity-failure-fresh-room-check-removed",
            "mutation removing the fresh room read maps a closed-room capacity failure to 409 instead of 404",
            closed_room_public_failures_map_to_404_with_zero_writes,
        ),
        (
            "encrypted-share-allowed",
            "mutation allowing xmtp share creation creates a read-only token for an encrypted room",
            encrypted_rooms_never_create_read_only_share_tokens,
        ),
        (
            "downgraded-owner-share-allowed",
            "mutation accepting a demoted owner writes a share-token change",
            share_writes_require_fresh_active_owner_authorization,
        ),
    )
    pending_variants = (
        (
            "invite-row-lock-removed",
            "mutation removing the invite row lock lets count and insert run outside serialization",
            count_and_insert_are_serialized_under_invite_row_lock,
        ),
        (
            "count-check-outside-lock",
            "mutation releasing the invite row lock between count and insert breaks the critical section",
            count_and_insert_are_serialized_under_invite_row_lock,
        ),
        (
            "pending-cap-check-skipped",
            "mutation skipping the 64-row cap inserts a 65th pending redemption",
            pending_count_never_exceeds_64,
        ),
        (
            "pending-preconsumes-capacity",
            "mutation consuming max_uses capacity for a pending row burns formal capacity before approval",
            pending_redemptions_never_preconsume_formal_capacity,
        ),
        (
            "approval-release-without-capacity",
            "mutation approving without the conditional capacity update releases a pending slot for free",
            approval_consumes_one_capacity_and_releases_one_pending_slot,
        ),
        (
            "terminal-release-repeated",
            "mutation releasing a terminal row twice corrupts the pending count",
            terminal_release_is_exactly_once_nonnegative_and_accurate,
        ),
    )
    surface_variants = (
        (
            "filename-validation-skipped",
            "mutation skipping filename validation reaches the upload directory write",
            invalid_or_overlong_filenames_never_reach_any_write,
        ),
        (
            "list-limit-ignored",
            "mutation ignoring the list limit returns more rows than the requested page",
            list_pages_are_bounded_and_has_more_matches_limit_plus_one_probe,
        ),
        (
            "document-content-cap-skipped",
            "mutation skipping the 65536-character document cap reaches the knowledge service",
            document_content_over_65536_never_reaches_service_or_database,
        ),
        (
            "search-query-cap-skipped",
            "mutation skipping the 256-character search cap reaches the knowledge service",
            search_queries_over_256_never_reach_service_or_database,
        ),
        (
            "agent-skills-size-cap-skipped",
            "mutation skipping the 1024-byte skill cap writes an oversized Agent skill",
            agent_capabilities_and_skills_are_bounded_before_registry_writes,
        ),
        (
            "like-escape-removed",
            "mutation removing LIKE escaping turns percent or underscore into wildcard matching",
            like_wildcards_are_escaped_to_literal_matches,
        ),
    )

    checks = []
    for mutation, invariant, predicate in invite_share_variants:
        checks.append((_invite_share_check(invariant, predicate, mutation), fmt_invite_share, "counterexample"))
    for mutation, invariant, predicate in pending_variants:
        checks.append((_pending_check(invariant, predicate, mutation), fmt_pending, "counterexample"))
    for mutation, invariant, predicate in surface_variants:
        checks.append((_surface_check(invariant, predicate, mutation), fmt_surface, "counterexample"))
    return checks
