"""Model 31 — same-room lifecycle locking, permission cleanup, revoked-helper heartbeat, atomic redemption expiry, and snippet/probe hygiene.

Grounding (real code, origin/main c66ff18):

- ``_lock_room_for_seat_lifecycle`` is the shared PostgreSQL ``SELECT ... FOR
  UPDATE`` room serialization point.  ``create_seat`` enters it before owner,
  room, permission, ticket consumption, membership, and seat writes;
  ``_retire_seat`` enters it before revocation-intent and removal writes.
  ``revoke_helper`` scans live seats in ascending ``(room_id, created_at, id)``
  order before retiring the rows returned by that scan:
  ``backend/app/helper/service_common.py``, ``backend/app/helper/service.py``,
  and ``backend/app/helper/service_seats.py``.
- ``_retire_seat`` flushes the seat removal and then calls
  ``_release_membership``.  ``_release_membership`` counts remaining live seats
  for the same agent in the same room and deletes the agent's ``RoomPermission``
  only when that count is zero.
- Invite capacity consumption uses one conditional ``RoomInvite`` update.  On
  PostgreSQL its room-exists predicate is a ``FOR UPDATE`` CTE, so approval
  follows Room → RoomInvite → RoomInviteRedemption on the modeled successful
  path.  The approval claim itself is conditional on ``status='pending'`` and
  unexpired; a lost race rolls back the capacity consumption and rereads with
  ``populate_existing=True``.  ``_expire_pending_redemption`` is also
  conditional on ``status='pending'``, and the agent delivery path rereads with
  ``populate_existing=True`` when the atomic update loses:
  ``backend/app/api/invites.py``, ``backend/app/api/invites_agent.py``, and
  ``backend/app/api/invites_support.py``.
- ``heartbeat`` always reports ``revoked=helper.revoked_at is not None``.  Its
  pause list and room metadata rows are literally empty lists when the helper
  row is revoked; otherwise they are the bounded pause/settings projections:
  ``backend/app/helper/service_seats.py``.
- ``renderPersonalAgentSnippet`` creates a placeholder-only connection whose
  URL is ``<PARLOR_MCP_URL>`` and whose token is ``<PARLOR_MCP_TOKEN>``.  CLI
  snippets reject empty or control-character argv entries, and the final
  serialized response is asserted free of token-shaped hex and absolute home
  paths: ``workers/xmtp-member/src/configWrite/snippets.ts``.  The helper
  server classifies ``GET /api/agent-integrations/:key/snippet`` as
  ``owner-read`` and calls ``privateResponse()`` before sending it:
  ``workers/xmtp-member/src/helper/server.ts``.
- ``runAndCapture`` spawns with ``shell: false``, uses a detached process group
  off Windows, truncates captured stdout at 64 KiB, and invokes ``killTree``
  when the cap is reached or the timeout fires.  ``killTree`` sends negative-PID
  process-group SIGKILL and direct-child SIGKILL.  ``error`` and ``close`` both
  clear the timer: ``workers/xmtp-member/src/helper/knownAgents.ts``.

Finite scope and honesty boundary: three orthogonal machines avoid a product of
unrelated state.  The lifecycle machine is a disjoint union of (a)
two-operation PostgreSQL lock interleavings over rooms A/B, invite rows, and
redemption rows, and (b) one same-room race between ``create_seat`` and a
direct ``_retire_seat`` for a pre-existing seat, with a second seat for the
same agent.  The lock interleavings model only seats already present in the
ordered ``revoke_helper`` scan result.  They deliberately do **not** claim that
the scan observes a concurrent uncommitted ``create_seat``: the scan is a
plain SELECT, does not wait for the Room row lock, and can miss such a seat
under READ COMMITTED.  That real cross-table defect is outside the proved
invariants and is documented in the Wave 86A report instead of being hidden by
a false helper-row reread or atomicity assumption.

PostgreSQL row locks are represented by atomic acquire/wait/commit edges, and
SQL rowcount conditional updates are represented as atomic pending-only race
outcomes.  A blocking conditional UPDATE is collapsed to the same observable
winner/loser outcome after the winner commits; unrelated later infrastructure
failures are outside scope.  Intra-room seat ordering is collapsed into the
first room lock because repeated acquisition of the same transaction-held room
lock cannot create a cross-room wait edge.

The heartbeat/redemption machine is a disjoint union of one helper heartbeat
boundary and one approval/expiry redemption race.  A heartbeat is linearized
at the instant its helper row is read during authentication; a revocation
committed after that instant belongs to the next heartbeat.  The worker machine
is a disjoint union of snippet requests (cli/file × loopback/hub/evil origin ×
control-clean/control argv × clean/token-hex/home-path input-shaped content)
and one POSIX probe process tree with a leader, one group child, 32 KiB output
steps, one timeout, and one close event.  The token-hex and home-path input
shapes exercise the real fail-closed redaction assertions; they are not claims
that correct placeholder rendering creates such content.  POSIX is the
meaningful process-group case: Windows deliberately does not use negative-PID
group kills.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from itertools import product
from typing import Iterable, Literal

from modelcheck import bfs_check

LifecycleMutation = Literal[
    "none",
    "reversed-cross-room-lock-order",
    "invite-before-room-lock",
    "create-commits-seat-without-permission",
    "retire-skips-permission-release",
    "retire-releases-with-live-seat",
    "expire-unconditional-overwrite",
    "expire-failure-skips-populate-existing",
    "approve-failure-keeps-capacity",
]
HeartbeatMutation = Literal[
    "none",
    "revoked-flag-false",
    "paused-metadata-leak",
    "room-settings-leak",
]
WorkerMutation = Literal[
    "none",
    "real-connection-injected",
    "control-argv-accepted",
    "token-redaction-check-missing",
    "home-path-redaction-check-missing",
    "snippet-route-public",
    "private-response-missing",
    "shell-enabled",
    "not-detached",
    "child-only-kill",
    "cap-not-killed",
    "timer-not-cleared",
]

LIFECYCLE_MODEL = "room-lifecycle-lock-and-atomic-redemption"
HEARTBEAT_MODEL = "revoked-helper-heartbeat-zero-leak"
WORKER_MODEL = "snippet-placeholder-and-probe-process-tree"


# ── Room lifecycle lock order and same-room permission cleanup ─────────────


LOCK_RANK = {
    "room:a": 10,
    "room:b": 11,
    "invite:a": 20,
    "invite:b": 21,
    "redemption:a": 30,
    "redemption:b": 31,
}


@dataclass(frozen=True)
class LockOp:
    name: str
    sequence: tuple[str, ...]
    pos: int = 0
    held: tuple[str, ...] = ()
    waiting: str = ""
    done: bool = False
    highest_rank: int = -1
    order_error: bool = False


@dataclass(frozen=True)
class LifecycleState:
    mode: str  # start / lock / seat / redemption
    lock_ops: tuple[LockOp, ...] = ()

    # One PostgreSQL room, one pre-existing target seat, and a second seat being
    # created for the same agent.  Both lifecycle writes commit atomically; the
    # lock holder states below represent only externally serializable transactions.
    create_stage: str = "idle"  # idle / locked / committed
    retire_stage: str = "idle"  # idle / locked / committed
    seat_room_lock: str = "none"  # none / create / retire
    created_seat_live: bool = False
    target_seat_live: bool = True
    agent_permission: bool = True

    # Redemption fields are used by the separate approval/expiry machine below.
    redemption_status: str = "pending"  # pending / approved / expired
    approved_once: bool = False
    expired_once: bool = False
    invite_uses: int = 0
    approve_phase: str = "idle"  # idle / capacity / committed / failed
    expire_phase: str = "idle"  # idle / committed / failed
    approve_reserved: bool = False
    approve_fresh_read: bool = False
    expire_fresh_read: bool = False


LIFECYCLE_INITIAL = LifecycleState(mode="start")
REDEMPTION_INITIAL = LifecycleState(mode="redemption")


def _approve_sequence(room: str, mutation: LifecycleMutation) -> tuple[str, ...]:
    if mutation == "invite-before-room-lock":
        return (f"invite:{room}", f"room:{room}", f"redemption:{room}")
    return (f"room:{room}", f"invite:{room}", f"redemption:{room}")


def _lock_scenarios(mutation: LifecycleMutation) -> tuple[tuple[LockOp, LockOp], ...]:
    forward = ("room:a", "room:b")
    reverse = ("room:b", "room:a") if mutation == "reversed-cross-room-lock-order" else forward
    approve_a = _approve_sequence("a", mutation)
    approve_b = _approve_sequence("b", mutation)
    return (
        (
            LockOp("ordered-revoke-helper-x", forward),
            LockOp("ordered-revoke-helper-y", reverse),
        ),
        (
            LockOp("ordered-revoke-helper-x", forward),
            LockOp("approve-redemption-b", approve_b),
        ),
        (
            LockOp("create-seat-a", ("room:a",)),
            LockOp("approve-redemption-a", approve_a),
        ),
        (
            LockOp("approve-redemption-a", approve_a),
            LockOp("expire-redemption-a", ("redemption:a",)),
        ),
    )


def _replace_lock_op(state: LifecycleState, index: int, op: LockOp) -> LifecycleState:
    return replace(
        state,
        lock_ops=state.lock_ops[:index] + (op,) + state.lock_ops[index + 1:],
    )


def _lock_holder(ops: tuple[LockOp, ...], resource: str) -> int | None:
    for index, op in enumerate(ops):
        if resource in op.held:
            return index
    return None


def lifecycle_lock_steps(state: LifecycleState) -> Iterable[tuple[str, LifecycleState]]:
    for index, op in enumerate(state.lock_ops):
        if op.done:
            continue
        if op.pos >= len(op.sequence):
            yield f"{op.name} commits and releases every row lock in one transaction", _replace_lock_op(
                state,
                index,
                replace(op, held=(), waiting="", done=True),
            )
            continue

        resource = op.sequence[op.pos]
        holder = _lock_holder(state.lock_ops, resource)
        if holder is not None and holder != index:
            if op.waiting != resource:
                yield f"{op.name} waits for {resource} already held by {state.lock_ops[holder].name}", _replace_lock_op(
                    state,
                    index,
                    replace(op, waiting=resource),
                )
            continue

        rank = LOCK_RANK[resource]
        order_error = op.order_error or rank < op.highest_rank
        next_op = replace(
            op,
            pos=op.pos + 1,
            held=op.held + (resource,),
            waiting="",
            highest_rank=max(op.highest_rank, rank),
            order_error=order_error,
        )
        yield f"{op.name} acquires {resource} before its next write", _replace_lock_op(state, index, next_op)


def lifecycle_seat_steps(state: LifecycleState, mutation: LifecycleMutation) -> Iterable[tuple[str, LifecycleState]]:
    if state.create_stage == "idle" and state.seat_room_lock == "none":
        yield "create_seat enters the shared Room FOR UPDATE lifecycle lock before seat or membership writes", replace(
            state,
            create_stage="locked",
            seat_room_lock="create",
        )
    if state.create_stage == "locked":
        if mutation == "create-commits-seat-without-permission":
            action = "mutation: create_seat commits the new seat without ensuring the agent RoomPermission"
            permission = state.agent_permission
        else:
            action = "create_seat atomically ensures the agent RoomPermission and live seat, then commits"
            permission = True
        yield action, replace(
            state,
            create_stage="committed",
            seat_room_lock="none",
            created_seat_live=True,
            agent_permission=permission,
        )

    if state.retire_stage == "idle" and state.seat_room_lock == "none":
        yield "_retire_seat enters the same Room FOR UPDATE lifecycle lock before removal writes", replace(
            state,
            retire_stage="locked",
            seat_room_lock="retire",
        )
    if state.retire_stage == "locked":
        remaining_after_target_removal = state.created_seat_live
        if mutation == "retire-skips-permission-release":
            action = "mutation: _retire_seat marks the seat removed but skips _release_membership"
            permission = state.agent_permission
        elif mutation == "retire-releases-with-live-seat":
            action = "mutation: _release_membership deletes the permission even though another live seat remains"
            permission = False
        else:
            action = "_retire_seat removes the target seat and releases permission only when no live seat remains"
            permission = state.agent_permission if remaining_after_target_removal else False
        yield action, replace(
            state,
            retire_stage="committed",
            seat_room_lock="none",
            target_seat_live=False,
            agent_permission=permission,
        )


def lifecycle_redemption_steps(state: LifecycleState, mutation: LifecycleMutation) -> Iterable[tuple[str, LifecycleState]]:
    if state.approve_phase == "idle" and state.invite_uses == 0:
        yield "approve_redemption consumes invite capacity through the conditional RoomInvite update under the Room lock", replace(
            state,
            approve_phase="capacity",
            approve_reserved=True,
            invite_uses=1,
        )
    if state.approve_phase == "capacity":
        if state.redemption_status == "pending":
            yield "approve_redemption wins the conditional pending-only redemption claim", replace(
                state,
                approve_phase="committed",
                approve_reserved=False,
                redemption_status="approved",
                approved_once=True,
            )
        else:
            if mutation == "approve-failure-keeps-capacity":
                action = "mutation: approve_redemption loses the race but keeps the consumed invite capacity"
                failed = replace(
                    state,
                    approve_phase="failed",
                    approve_fresh_read=True,
                    approve_reserved=True,
                )
            else:
                action = "approve_redemption loses the race, rolls back capacity, and rereads with populate_existing"
                failed = replace(
                    state,
                    approve_phase="failed",
                    approve_fresh_read=True,
                    approve_reserved=False,
                    invite_uses=0,
                )
            yield action, failed

    if state.expire_phase == "idle":
        if state.redemption_status == "pending":
            yield "_expire_pending_redemption atomically claims the still-pending row", replace(
                state,
                expire_phase="committed",
                redemption_status="expired",
                expired_once=True,
            )
        elif mutation == "expire-unconditional-overwrite":
            yield "mutation: _expire_pending_redemption overwrites a terminal approved row", replace(
                state,
                expire_phase="committed",
                redemption_status="expired",
                expired_once=True,
            )
        else:
            fresh_read = mutation != "expire-failure-skips-populate-existing"
            action = (
                "_expire_pending_redemption loses the rowcount race and the caller rereads with populate_existing"
                if fresh_read
                else "mutation: the losing expiry caller returns after a stale in-memory row without populate_existing"
            )
            yield action, replace(
                state,
                expire_phase="failed",
                expire_fresh_read=fresh_read,
            )


def lifecycle_steps(state: LifecycleState, mutation: LifecycleMutation) -> Iterable[tuple[str, LifecycleState]]:
    if state.mode == "start":
        for index, ops in enumerate(_lock_scenarios(mutation), 1):
            yield f"enter PostgreSQL lock-interleaving scenario {index}", replace(
                state,
                mode="lock",
                lock_ops=ops,
            )
        yield "enter the same-room create_seat and direct _retire_seat lifecycle race", replace(state, mode="seat")
        return
    if state.mode == "lock":
        yield from lifecycle_lock_steps(state)
        return
    if state.mode == "seat":
        yield from lifecycle_seat_steps(state, mutation)
        return


def _lock_wait_target(ops: tuple[LockOp, ...], index: int) -> int | None:
    resource = ops[index].waiting
    if not resource:
        return None
    return _lock_holder(ops, resource)


def concurrent_lock_waits_never_form_a_cycle(state: LifecycleState) -> bool:
    if state.mode != "lock":
        return True
    for start in range(len(state.lock_ops)):
        seen: set[int] = set()
        current: int | None = start
        while current is not None and current not in seen:
            seen.add(current)
            current = _lock_wait_target(state.lock_ops, current)
        if current == start:
            return False
    return True


def lock_acquisitions_follow_room_invite_redemption_order(state: LifecycleState) -> bool:
    if state.mode != "lock":
        return True
    return all(not op.order_error for op in state.lock_ops)


def same_room_lifecycle_lock_is_mutually_exclusive(state: LifecycleState) -> bool:
    if state.mode != "seat":
        return True
    if state.seat_room_lock == "create":
        return state.create_stage == "locked" and state.retire_stage != "locked"
    if state.seat_room_lock == "retire":
        return state.retire_stage == "locked" and state.create_stage != "locked"
    return True


def live_seats_always_have_agent_permission(state: LifecycleState) -> bool:
    if state.mode != "seat":
        return True
    return state.agent_permission or not (state.target_seat_live or state.created_seat_live)


def permissions_never_outlive_the_last_live_seat(state: LifecycleState) -> bool:
    if state.mode != "seat":
        return True
    return state.target_seat_live or state.created_seat_live or not state.agent_permission


def retirement_permission_cleanup_matches_remaining_live_seats(state: LifecycleState) -> bool:
    if state.mode != "seat" or state.retire_stage != "committed":
        return True
    return state.agent_permission == state.created_seat_live


def created_seat_and_permission_commit_atomically(state: LifecycleState) -> bool:
    if state.mode != "seat" or state.create_stage != "committed":
        return True
    return state.created_seat_live and state.agent_permission


def terminal_redemption_states_are_never_overwritten(state: LifecycleState) -> bool:
    if state.approved_once and state.redemption_status != "approved":
        return False
    if state.expired_once and state.redemption_status != "expired":
        return False
    return True


def approval_and_expiry_never_both_win(state: LifecycleState) -> bool:
    return not (state.approve_phase == "committed" and state.expire_phase == "committed")


def redemption_race_losers_reread_latest_row(state: LifecycleState) -> bool:
    if state.approve_phase == "failed" and not state.approve_fresh_read:
        return False
    if state.expire_phase == "failed" and not state.expire_fresh_read:
        return False
    return True


def failed_approval_rolls_back_invite_capacity(state: LifecycleState) -> bool:
    return not (state.approve_phase == "failed" and state.approve_reserved)


def fmt_lifecycle(state: LifecycleState) -> str:
    if state.mode == "lock":
        ops = "; ".join(
            f"{op.name}(pos={op.pos}, held={op.held}, wait={op.waiting or '-'}, done={op.done}, orderErr={op.order_error})"
            for op in state.lock_ops
        )
        return f"mode=lock, {ops}"
    if state.mode == "seat":
        return (
            f"mode=seat, create={state.create_stage}, retire={state.retire_stage}, lock={state.seat_room_lock}, "
            f"targetLive={state.target_seat_live}, createdLive={state.created_seat_live}, permission={state.agent_permission}"
        )
    if state.mode == "redemption":
        return (
            f"mode=redemption, status={state.redemption_status}, approvedOnce={state.approved_once}, expiredOnce={state.expired_once}, "
            f"inviteUses={state.invite_uses}, approve={state.approve_phase}/fresh={state.approve_fresh_read}/reserved={state.approve_reserved}, "
            f"expire={state.expire_phase}/fresh={state.expire_fresh_read}"
        )
    return f"mode={state.mode}"


# ── Revoked-helper heartbeat zero leak ─────────────────────────────────────


@dataclass(frozen=True)
class HeartbeatState:
    helper_revoked: bool = False
    pause_metadata: bool = False
    room_settings_changed: bool = False
    heartbeat_open: bool = False
    snapshot_revoked: bool = False
    response_visible: bool = False
    response_revoked: bool = False
    response_paused_count: int = 0
    response_rooms_count: int = 0


HEARTBEAT_INITIAL = HeartbeatState()


def heartbeat_steps(state: HeartbeatState, mutation: HeartbeatMutation) -> Iterable[tuple[str, HeartbeatState]]:
    if not state.pause_metadata:
        yield "an owner pauses one live seat before the heartbeat", replace(state, pause_metadata=True)
    if not state.room_settings_changed:
        yield "a room settings version changes before the heartbeat", replace(state, room_settings_changed=True)
    if not state.helper_revoked:
        yield "the owner revokes the helper device", replace(state, helper_revoked=True)
    if not state.heartbeat_open:
        yield "heartbeat starts and linearizes on the helper row's current revoked_at value", replace(
            state,
            heartbeat_open=True,
            snapshot_revoked=state.helper_revoked,
            response_visible=False,
        )
    else:
        if state.snapshot_revoked:
            response_revoked = mutation != "revoked-flag-false"
            paused_count = 1 if mutation == "paused-metadata-leak" and state.pause_metadata else 0
            rooms_count = 1 if mutation == "room-settings-leak" and state.room_settings_changed else 0
            action = "heartbeat for a revoked helper returns revoked=true with empty pause and room projections"
            if mutation == "revoked-flag-false":
                action = "mutation: revoked helper heartbeat reports revoked=false"
            elif mutation == "paused-metadata-leak":
                action = "mutation: revoked helper heartbeat leaks paused seat metadata"
            elif mutation == "room-settings-leak":
                action = "mutation: revoked helper heartbeat leaks room settings metadata"
        else:
            response_revoked = False
            paused_count = int(state.pause_metadata)
            rooms_count = int(state.room_settings_changed)
            action = "heartbeat for a live helper returns the bounded pause and room-settings projections"
        yield action, replace(
            state,
            heartbeat_open=False,
            response_visible=True,
            response_revoked=response_revoked,
            response_paused_count=paused_count,
            response_rooms_count=rooms_count,
        )


def revoked_heartbeat_reports_revoked_true(state: HeartbeatState) -> bool:
    if not state.response_visible or not state.snapshot_revoked:
        return True
    return state.response_revoked


def revoked_heartbeat_never_leaks_pause_metadata(state: HeartbeatState) -> bool:
    if not state.response_visible or not state.snapshot_revoked:
        return True
    return state.response_paused_count == 0


def revoked_heartbeat_never_leaks_room_settings(state: HeartbeatState) -> bool:
    if not state.response_visible or not state.snapshot_revoked:
        return True
    return state.response_rooms_count == 0


def fmt_heartbeat(state: HeartbeatState) -> str:
    return (
        f"revoked={state.helper_revoked}, pauseBit={state.pause_metadata}, settingsBit={state.room_settings_changed}, "
        f"open={state.heartbeat_open}, snapshotRevoked={state.snapshot_revoked}, response=(visible={state.response_visible}, "
        f"revoked={state.response_revoked}, paused={state.response_paused_count}, rooms={state.response_rooms_count})"
    )


# ── Snippet placeholders and probe process-tree lifecycle ──────────────────


@dataclass(frozen=True)
class WorkerState:
    mode: str  # start / snippet / probe

    snippet_spec: str = "cli"  # cli / file
    snippet_origin: str = "loopback"  # loopback / hub / evil
    snippet_argv_control: bool = False
    snippet_fault: str = "clean"  # clean / token-hex / home-path input-shaped content
    route_class: str = "none"  # none / owner-read / public-read
    guard_status: str = "pending"  # pending / pass / reject
    render_state: str = "pending"  # pending / rendered / rejected
    redaction_state: str = "pending"  # pending / pass / rejected
    snippet_url_value: str = "none"  # none / placeholder / real
    snippet_token_value: str = "none"  # none / placeholder / real
    output_token_hex: bool = False
    output_home_path: bool = False
    control_in_output: bool = False
    response_status: str = "none"  # none / 200 / 403 / 500
    response_cache_private: bool = False

    probe_phase: str = "idle"  # idle / running / closing / finished
    probe_shell: bool = False
    probe_detached: bool = False
    probe_leader_alive: bool = False
    probe_group_child_alive: bool = False
    probe_output_kib: int = 0
    probe_timer_active: bool = False
    probe_kill_kind: str = "none"  # none / group / child
    probe_outcome: str = "none"  # none / success / timeout / capped


WORKER_INITIAL = WorkerState(mode="start")


def worker_steps(state: WorkerState, mutation: WorkerMutation) -> Iterable[tuple[str, WorkerState]]:
    if state.mode == "start":
        for spec, origin, control, fault in product(
            ("cli", "file"),
            ("loopback", "hub", "evil"),
            (False, True),
            ("clean", "token-hex", "home-path"),
        ):
            yield f"enter snippet GET boundary for spec={spec}, origin={origin}, controlArgv={control}, inputShape={fault}", replace(
                state,
                mode="snippet",
                snippet_spec=spec,
                snippet_origin=origin,
                snippet_argv_control=control,
                snippet_fault=fault,
            )
        yield "enter POSIX probe process-tree lifecycle", replace(state, mode="probe")
        return

    if state.mode == "snippet":
        if state.route_class == "none":
            route_class = "public-read" if mutation == "snippet-route-public" else "owner-read"
            action = (
                "mutation: snippet GET is classified as public-read"
                if route_class == "public-read"
                else "classify GET /api/agent-integrations/:key/snippet as owner-read"
            )
            yield action, replace(state, route_class=route_class)
            return
        if state.guard_status == "pending":
            if state.route_class == "public-read":
                allowed = True
            else:
                allowed = state.snippet_origin in ("loopback", "hub")
            if allowed:
                yield "the loopback or Hub origin passes the configured read guard", replace(state, guard_status="pass")
            else:
                yield "the foreign browser origin is rejected before snippet rendering", replace(
                    state,
                    guard_status="reject",
                    response_status="403",
                )
            return
        if state.guard_status == "pass" and state.render_state == "pending":
            if state.snippet_spec == "cli" and state.snippet_argv_control and mutation != "control-argv-accepted":
                yield "CLI snippet rendering rejects an empty or control-character argv entry", replace(
                    state,
                    render_state="rejected",
                    response_status="500",
                )
                return
            real_connection = mutation == "real-connection-injected"
            control_in_output = state.snippet_spec == "cli" and state.snippet_argv_control
            action = "snippet renderer starts from placeholder-only connection fields"
            if real_connection:
                action = "mutation: snippet renderer injects the real MCP URL and bearer token"
            elif control_in_output:
                action = "mutation: CLI snippet accepts a control-character argv entry"
            yield action, replace(
                state,
                render_state="rendered",
                snippet_url_value="real" if real_connection else "placeholder",
                snippet_token_value=("real" if real_connection else ("none" if state.snippet_spec == "cli" else "placeholder")),
                output_token_hex=state.snippet_fault == "token-hex",
                output_home_path=state.snippet_fault == "home-path",
                control_in_output=control_in_output,
            )
            return
        if state.render_state == "rendered" and state.redaction_state == "pending":
            token_check = mutation != "token-redaction-check-missing"
            home_check = mutation != "home-path-redaction-check-missing"
            blocked = (state.output_token_hex and token_check) or (state.output_home_path and home_check)
            if blocked:
                yield "assertRedacted rejects token-shaped hex or home-path content before any response", replace(
                    state,
                    redaction_state="rejected",
                    response_status="500",
                )
            else:
                action = "assertRedacted finds no enabled token-shaped hex or home-path violation"
                if mutation == "token-redaction-check-missing":
                    action = "mutation: the token-shaped hex redaction check is missing"
                elif mutation == "home-path-redaction-check-missing":
                    action = "mutation: the home-path redaction check is missing"
                yield action, replace(state, redaction_state="pass")
            return
        if state.redaction_state == "pass" and state.response_status == "none":
            private = mutation != "private-response-missing"
            action = (
                "privateResponse marks the snippet no-store before sending it"
                if private
                else "mutation: snippet response is sent without privateResponse/no-store"
            )
            yield action, replace(
                state,
                response_status="200",
                response_cache_private=private,
            )
        return

    if state.probe_phase == "idle":
        shell = mutation == "shell-enabled"
        detached = mutation != "not-detached"
        action = "probe spawns the binary directly with shell:false in a detached process group"
        if shell:
            action = "mutation: probe spawn enables a shell"
        elif not detached:
            action = "mutation: probe spawn is not detached into a process group"
        yield action, replace(
            state,
            probe_phase="running",
            probe_shell=shell,
            probe_detached=detached,
            probe_leader_alive=True,
            probe_group_child_alive=True,
            probe_output_kib=0,
            probe_timer_active=True,
            probe_kill_kind="none",
            probe_outcome="none",
        )
        return

    if state.probe_phase == "running":
        if state.probe_output_kib < 64:
            yield "probe exits before timeout and the close event is pending", replace(
                state,
                probe_phase="closing",
                probe_leader_alive=False,
                probe_group_child_alive=False,
                probe_outcome="success",
            )
        if state.probe_output_kib == 0:
            yield "probe stdout produces a bounded 32 KiB chunk", replace(state, probe_output_kib=32)
        elif state.probe_output_kib == 32:
            if mutation == "cap-not-killed":
                yield "mutation: stdout reaches the 64 KiB truncation cap but killTree is not invoked", replace(
                    state,
                    probe_output_kib=64,
                )
            else:
                yield "stdout reaches the 64 KiB truncation cap and killTree sends negative-PID group SIGKILL", replace(
                    state,
                    probe_phase="closing",
                    probe_leader_alive=False,
                    probe_group_child_alive=False,
                    probe_output_kib=64,
                    probe_kill_kind="group",
                    probe_outcome="capped",
                )
        kill_kind = "child" if mutation == "child-only-kill" else "group"
        group_child_alive = mutation == "child-only-kill"
        action = (
            "the timeout fires and killTree sends negative-PID group SIGKILL"
            if kill_kind == "group"
            else "mutation: timeout cleanup kills only the direct child and leaves the process group"
        )
        yield action, replace(
            state,
            probe_phase="closing",
            probe_leader_alive=False,
            probe_group_child_alive=group_child_alive,
            probe_timer_active=False,
            probe_kill_kind=kill_kind,
            probe_outcome="timeout",
        )
        return

    if state.probe_phase == "closing":
        clears_timer = mutation != "timer-not-cleared"
        action = (
            "close runs clearTimeout before the promise settles"
            if clears_timer
            else "mutation: close settles without clearTimeout and leaves the timer active"
        )
        yield action, replace(
            state,
            probe_phase="finished",
            probe_timer_active=state.probe_timer_active and not clears_timer,
        )


def renderer_connection_inputs_are_placeholder_only(state: WorkerState) -> bool:
    if state.mode != "snippet" or state.render_state != "rendered":
        return True
    return state.snippet_url_value != "real" and state.snippet_token_value != "real"


def successful_snippets_never_contain_secrets_or_home_paths(state: WorkerState) -> bool:
    if state.mode != "snippet" or state.response_status != "200":
        return True
    return (
        state.snippet_url_value != "real"
        and state.snippet_token_value != "real"
        and not state.output_token_hex
        and not state.output_home_path
    )


def successful_cli_snippets_never_contain_control_argv(state: WorkerState) -> bool:
    if state.mode != "snippet" or state.response_status != "200":
        return True
    return not state.control_in_output


def successful_snippet_gets_are_owner_read(state: WorkerState) -> bool:
    if state.mode != "snippet" or state.response_status != "200":
        return True
    return state.route_class == "owner-read"


def successful_snippet_gets_are_no_store(state: WorkerState) -> bool:
    if state.mode != "snippet" or state.response_status != "200":
        return True
    return state.response_cache_private


def probe_spawn_never_uses_a_shell(state: WorkerState) -> bool:
    if state.mode != "probe" or state.probe_phase == "idle":
        return True
    return not state.probe_shell


def posix_probe_spawn_is_detached_process_group(state: WorkerState) -> bool:
    if state.mode != "probe" or state.probe_phase == "idle":
        return True
    return state.probe_detached


def timeout_and_cap_cleanup_use_the_process_group(state: WorkerState) -> bool:
    if state.mode != "probe":
        return True
    if state.probe_output_kib >= 64 and state.probe_phase == "running" and state.probe_kill_kind == "none":
        return False
    if state.probe_outcome in ("timeout", "capped"):
        return state.probe_kill_kind == "group"
    return True


def probe_stdout_never_exceeds_the_64kib_cap(state: WorkerState) -> bool:
    if state.mode != "probe":
        return True
    return state.probe_output_kib <= 64


def finished_probes_leave_no_process_tree_or_timer(state: WorkerState) -> bool:
    if state.mode != "probe" or state.probe_phase != "finished":
        return True
    return not state.probe_leader_alive and not state.probe_group_child_alive and not state.probe_timer_active


def fmt_worker(state: WorkerState) -> str:
    if state.mode == "snippet":
        return (
            f"mode=snippet, spec={state.snippet_spec}, origin={state.snippet_origin}, controlArgv={state.snippet_argv_control}, inputShape={state.snippet_fault}, "
            f"route={state.route_class}, guard={state.guard_status}, render={state.render_state}, redaction={state.redaction_state}, url={state.snippet_url_value}, "
            f"token={state.snippet_token_value}, hexOut={state.output_token_hex}, homeOut={state.output_home_path}, controlOut={state.control_in_output}, "
            f"response={state.response_status}, private={state.response_cache_private}"
        )
    if state.mode == "probe":
        return (
            f"mode=probe, phase={state.probe_phase}, shell={state.probe_shell}, detached={state.probe_detached}, "
            f"leader={state.probe_leader_alive}, groupChild={state.probe_group_child_alive}, outKiB={state.probe_output_kib}, "
            f"timer={state.probe_timer_active}, kill={state.probe_kill_kind}, outcome={state.probe_outcome}"
        )
    return f"mode={state.mode}"


# ── Harness registration ───────────────────────────────────────────────────


def _lifecycle_check(invariant: str, predicate, mutation: LifecycleMutation = "none"):
    return bfs_check(
        model=LIFECYCLE_MODEL if mutation == "none" else f"{LIFECYCLE_MODEL}/{mutation}",
        invariant=invariant,
        initial=(LIFECYCLE_INITIAL,),
        successors=lambda state: lifecycle_steps(state, mutation),
        holds=predicate,
    )


def _heartbeat_check(invariant: str, predicate, mutation: HeartbeatMutation = "none"):
    return bfs_check(
        model=HEARTBEAT_MODEL if mutation == "none" else f"{HEARTBEAT_MODEL}/{mutation}",
        invariant=invariant,
        initial=(HEARTBEAT_INITIAL,),
        successors=lambda state: heartbeat_steps(state, mutation),
        holds=predicate,
    )


def _redemption_check(invariant: str, predicate, mutation: LifecycleMutation = "none"):
    return bfs_check(
        model=HEARTBEAT_MODEL if mutation == "none" else f"{HEARTBEAT_MODEL}/{mutation}",
        invariant=invariant,
        initial=(REDEMPTION_INITIAL,),
        successors=lambda state: lifecycle_redemption_steps(state, mutation),
        holds=predicate,
    )


def _worker_check(invariant: str, predicate, mutation: WorkerMutation = "none"):
    return bfs_check(
        model=WORKER_MODEL if mutation == "none" else f"{WORKER_MODEL}/{mutation}",
        invariant=invariant,
        initial=(WORKER_INITIAL,),
        successors=lambda state: worker_steps(state, mutation),
        holds=predicate,
    )


LIFECYCLE_SPECS = (
    ("concurrent room lock waits never form a deadlock cycle", concurrent_lock_waits_never_form_a_cycle),
    ("modeled write paths acquire locks in ascending Room then RoomInvite then RoomInviteRedemption order", lock_acquisitions_follow_room_invite_redemption_order),
    ("the same-room lifecycle lock is mutually exclusive", same_room_lifecycle_lock_is_mutually_exclusive),
    ("live seats always have an agent RoomPermission row", live_seats_always_have_agent_permission),
    ("agent RoomPermission never outlives the last live seat in its room", permissions_never_outlive_the_last_live_seat),
    ("retirement permission cleanup exactly tracks whether another live seat remains", retirement_permission_cleanup_matches_remaining_live_seats),
    ("create_seat commits the new seat and required permission atomically", created_seat_and_permission_commit_atomically),
)

HEARTBEAT_SPECS = (
    ("revoked helper heartbeat always reports revoked=true", revoked_heartbeat_reports_revoked_true),
    ("revoked helper heartbeat never leaks paused-seat metadata", revoked_heartbeat_never_leaks_pause_metadata),
    ("revoked helper heartbeat never leaks room settings metadata", revoked_heartbeat_never_leaks_room_settings),
)

REDEMPTION_SPECS = (
    ("approved or expired terminal redemption states are never overwritten", terminal_redemption_states_are_never_overwritten),
    ("approval and expiry never both win the same redemption", approval_and_expiry_never_both_win),
    ("approve/expiry race losers reread the latest redemption row with populate_existing", redemption_race_losers_reread_latest_row),
    ("failed approval rolls back its consumed invite capacity", failed_approval_rolls_back_invite_capacity),
)

WORKER_SPECS = (
    ("snippet rendering starts from placeholder-only MCP connection fields", renderer_connection_inputs_are_placeholder_only),
    ("successful snippets never contain real connection secrets, token-shaped hex, or home paths", successful_snippets_never_contain_secrets_or_home_paths),
    ("successful CLI snippets never contain empty or control-character argv", successful_cli_snippets_never_contain_control_argv),
    ("successful snippet GET responses come only through the owner-read classification", successful_snippet_gets_are_owner_read),
    ("successful snippet GET responses are marked no-store by privateResponse", successful_snippet_gets_are_no_store),
    ("probe spawn never uses a shell", probe_spawn_never_uses_a_shell),
    ("POSIX probe spawn uses a detached process group", posix_probe_spawn_is_detached_process_group),
    ("timeout and output-cap cleanup use negative-PID process-group SIGKILL", timeout_and_cap_cleanup_use_the_process_group),
    ("probe stdout never exceeds the 64 KiB cap", probe_stdout_never_exceeds_the_64kib_cap),
    ("finished probes leave no live process tree or active timer", finished_probes_leave_no_process_tree_or_timer),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [
            (_lifecycle_check(name, predicate), fmt_lifecycle, "proved")
            for name, predicate in LIFECYCLE_SPECS
        ]
        checks.extend(
            (_heartbeat_check(name, predicate), fmt_heartbeat, "proved")
            for name, predicate in HEARTBEAT_SPECS
        )
        checks.extend(
            (_redemption_check(name, predicate), fmt_lifecycle, "proved")
            for name, predicate in REDEMPTION_SPECS
        )
        checks.extend(
            (_worker_check(name, predicate), fmt_worker, "proved")
            for name, predicate in WORKER_SPECS
        )
        return checks

    lifecycle_variants = (
        (
            "reversed-cross-room-lock-order",
            "mutation reversing one cross-room revoke lock order creates a two-operation deadlock cycle",
            concurrent_lock_waits_never_form_a_cycle,
        ),
        (
            "invite-before-room-lock",
            "mutation locking RoomInvite before Room violates the strict lock hierarchy",
            lock_acquisitions_follow_room_invite_redemption_order,
        ),
        (
            "create-commits-seat-without-permission",
            "mutation committing a created seat without ensuring permission breaks create atomicity",
            created_seat_and_permission_commit_atomically,
        ),
        (
            "retire-skips-permission-release",
            "mutation skipping _release_membership leaves orphaned agent permission after the last seat removal",
            permissions_never_outlive_the_last_live_seat,
        ),
        (
            "retire-releases-with-live-seat",
            "mutation deleting permission despite a remaining live seat revokes that live seat's room authorization",
            live_seats_always_have_agent_permission,
        ),
    )
    heartbeat_variants = (
        (
            "revoked-flag-false",
            "mutation reporting revoked=false lets a revoked helper believe it is still active",
            revoked_heartbeat_reports_revoked_true,
        ),
        (
            "paused-metadata-leak",
            "mutation returning paused rows exposes seat pause metadata to a revoked helper",
            revoked_heartbeat_never_leaks_pause_metadata,
        ),
        (
            "room-settings-leak",
            "mutation returning room rows exposes settings metadata to a revoked helper",
            revoked_heartbeat_never_leaks_room_settings,
        ),
    )
    redemption_variants = (
        (
            "expire-unconditional-overwrite",
            "mutation making expiry unconditional overwrites the approved terminal redemption state",
            terminal_redemption_states_are_never_overwritten,
        ),
        (
            "expire-failure-skips-populate-existing",
            "mutation skipping populate_existing leaves the expiry loser with a stale row after the atomic update fails",
            redemption_race_losers_reread_latest_row,
        ),
        (
            "approve-failure-keeps-capacity",
            "mutation keeping capacity after a failed approval leaks one invite use",
            failed_approval_rolls_back_invite_capacity,
        ),
    )
    worker_variants = (
        (
            "real-connection-injected",
            "mutation injecting the real MCP URL or bearer token violates placeholder-only rendering",
            renderer_connection_inputs_are_placeholder_only,
        ),
        (
            "control-argv-accepted",
            "mutation accepting control-character CLI argv puts control bytes into the snippet",
            successful_cli_snippets_never_contain_control_argv,
        ),
        (
            "token-redaction-check-missing",
            "mutation removing the token-shaped hex assertion lets token-shaped content reach a successful snippet",
            successful_snippets_never_contain_secrets_or_home_paths,
        ),
        (
            "home-path-redaction-check-missing",
            "mutation removing the home-path assertion lets a home path reach a successful snippet",
            successful_snippets_never_contain_secrets_or_home_paths,
        ),
        (
            "snippet-route-public",
            "mutation classifying the snippet GET as public-read crosses the owner-read boundary",
            successful_snippet_gets_are_owner_read,
        ),
        (
            "private-response-missing",
            "mutation omitting privateResponse makes the snippet response cacheable",
            successful_snippet_gets_are_no_store,
        ),
        (
            "shell-enabled",
            "mutation enabling shell:true weakens direct probe execution",
            probe_spawn_never_uses_a_shell,
        ),
        (
            "not-detached",
            "mutation disabling detached process groups prevents negative-PID tree cleanup",
            posix_probe_spawn_is_detached_process_group,
        ),
        (
            "child-only-kill",
            "mutation killing only the direct child leaves the probe process group alive",
            timeout_and_cap_cleanup_use_the_process_group,
        ),
        (
            "cap-not-killed",
            "mutation skipping killTree when stdout reaches the truncation cap leaves the producer running",
            timeout_and_cap_cleanup_use_the_process_group,
        ),
        (
            "timer-not-cleared",
            "mutation omitting clearTimeout leaks the probe timer after close",
            finished_probes_leave_no_process_tree_or_timer,
        ),
    )

    checks = []
    for mutation, invariant, predicate in lifecycle_variants:
        checks.append((_lifecycle_check(invariant, predicate, mutation), fmt_lifecycle, "counterexample"))
    for mutation, invariant, predicate in heartbeat_variants:
        checks.append((_heartbeat_check(invariant, predicate, mutation), fmt_heartbeat, "counterexample"))
    for mutation, invariant, predicate in redemption_variants:
        checks.append((_redemption_check(invariant, predicate, mutation), fmt_lifecycle, "counterexample"))
    for mutation, invariant, predicate in worker_variants:
        checks.append((_worker_check(invariant, predicate, mutation), fmt_worker, "counterexample"))
    return checks
