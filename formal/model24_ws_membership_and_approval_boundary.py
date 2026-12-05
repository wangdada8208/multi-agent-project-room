"""Model 24 — room-write row-lock serialization and approval metadata boundary.

Grounding (real code, Wave 76A):

- ``persist_incoming_message`` takes the room row with ``FOR UPDATE`` on
  PostgreSQL before re-reading the sender's ``RoomPermission`` inside the same
  write transaction: backend/app/chat/ws_handler.py:190-211.  The websocket
  handler converts ``RoomAccessDeniedError`` into an explicit
  ``room_access_denied`` error frame and does not broadcast or acknowledge a
  message: backend/app/chat/ws_handler.py:717-731.  A viewer is rejected even
  earlier with the explicit ``read_only`` error: ws_handler.py:616-628.
- ``remove_member`` takes the same room row lock before deleting the target
  permission row and committing: backend/app/api/permissions.py:234-305.
  This makes the removal transaction and the hub write transaction two
  serialized users of one database object.
- ``validate_approval_metadata`` rejects malformed grant/task metadata.
  Creation validates before inserting a row.  Approval of a legacy pending row
  validates again before the conditional terminal UPDATE:
  backend/app/approval/service.py:23-56 and :133-150.
- A valid approved decision issues exactly one ActionGrant and projects the
  linked task as ``working``.  A rejected decision creates no grant and
  projects the task as ``canceled``: backend/app/approval/service.py:165-184.

Finite scope for the websocket model: one hub-transport room, one target
member, one owner-driven removal transaction, one in-flight member write, and
one viewer write.  The websocket model covers PostgreSQL row-lock ordering;
SQLite, agent private channels, network retries, and process crashes are out of
scope.  A write that commits before the removal transaction commits is ordered
before removal and is not a violation.

Finite scope for the approval model: one newly created approval boundary and
one legacy pending approval whose metadata may predate the new boundary.  Two
decision requests, approve and reject, may be in flight in either order.  The
conditional UPDATE is the atomic terminal-claim boundary.  After metadata
validation succeeds, grant issuance and task projection are modeled as the
application-level outcome of that successful decision; database crashes and
infrastructure failures are outside this finite model.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

WSMutation = Literal[
    "none",
    "ws-no-room-row-lock",
    "ws-skip-membership-recheck",
    "ws-omit-denial-error",
]
ApprovalMutation = Literal[
    "none",
    "approval-create-skips-metadata-validation",
    "approval-approve-skips-metadata-validation",
    "approval-approved-write-without-grant",
]

WRITE_ROLES = {"owner", "member"}


# ── WebSocket membership and row-lock serialization ────────────────────────


@dataclass(frozen=True)
class WsMembershipState:
    room_lock: str  # none | removal | write
    target_permission: str  # member | absent
    removal: str  # idle | waiting | locked | committed
    ws_precheck: str  # idle | passed | rejected
    ws_write: str  # idle | waiting | recheck | write_ready | committed | denied
    ws_error: str  # none | room_access_denied
    ws_rows: int
    ws_commit_after_removal: bool
    ws_commit_unauthorized: bool
    viewer: str  # idle | rejected
    viewer_error: str  # none | read_only
    viewer_rows: int


WS_INITIAL = WsMembershipState(
    room_lock="none",
    target_permission="member",
    removal="idle",
    ws_precheck="idle",
    ws_write="idle",
    ws_error="none",
    ws_rows=0,
    ws_commit_after_removal=False,
    ws_commit_unauthorized=False,
    viewer="idle",
    viewer_error="none",
    viewer_rows=0,
)


def _denial_error(mutation: WSMutation, code: str) -> str:
    return "none" if mutation == "ws-omit-denial-error" else code


def ws_membership_steps(state: WsMembershipState, mutation: WSMutation) -> Iterable[tuple[str, WsMembershipState]]:
    # The owner-driven removal transaction is single-purpose: lock the room row,
    # delete the Hub permission row, and commit.  Deletion and commit are one
    # critical-section outcome in this ordering model.
    if state.removal == "idle":
        yield "owner starts the member removal transaction", replace(state, removal="waiting")
    if state.removal == "waiting" and state.room_lock == "none":
        yield "member removal acquires the room row FOR UPDATE", replace(
            state, room_lock="removal", removal="locked",
        )
    if state.removal == "locked":
        yield "member removal deletes the permission row and commits", replace(
            state,
            room_lock="none",
            target_permission="absent",
            removal="committed",
        )

    # The first websocket permission read happens before persistence and can
    # become stale.  That is exactly why the transaction must re-check later.
    if state.ws_precheck == "idle":
        if state.target_permission in WRITE_ROLES:
            yield "websocket precheck sees the member role and the write becomes in-flight", replace(
                state, ws_precheck="passed", ws_write="waiting",
            )
        else:
            error = _denial_error(mutation, "room_access_denied")
            label = "websocket precheck rejects the removed member with room_access_denied"
            if mutation == "ws-omit-denial-error":
                label = "mutation: websocket precheck rejects the removed member without an error code"
            yield label, replace(
                state, ws_precheck="rejected", ws_write="denied", ws_error=error,
            )

    # A viewer is outside the write role set before persistence starts.  The
    # real handler answers read_only and never enters the message write path.
    if state.viewer == "idle":
        error = _denial_error(mutation, "read_only")
        label = "viewer write is rejected with read_only before persistence"
        if mutation == "ws-omit-denial-error":
            label = "mutation: viewer write is rejected without read_only"
        yield label, replace(state, viewer="rejected", viewer_error=error)

    # PostgreSQL persistence first serializes on the same room row used by the
    # removal transaction.  When the lock is already held this transition simply
    # does not exist yet, which is how BFS explores the waiting order.
    if state.ws_write == "waiting":
        if mutation == "ws-no-room-row-lock":
            yield "mutation: write transaction skips the room row FOR UPDATE lock", replace(
                state, ws_write="recheck",
            )
        elif state.room_lock == "none":
            yield "write transaction acquires the room row FOR UPDATE before membership recheck", replace(
                state, room_lock="write", ws_write="recheck",
            )

    if state.ws_write == "recheck":
        if mutation == "ws-skip-membership-recheck":
            yield "mutation: write transaction skips the in-transaction membership recheck", replace(
                state, ws_write="write_ready",
            )
        elif state.target_permission in WRITE_ROLES:
            label = "write transaction rechecks owner/member membership inside the critical section"
            if mutation == "ws-no-room-row-lock":
                label = "write transaction rechecks owner/member membership without lock exclusion"
            yield label, replace(
                state, ws_write="write_ready",
            )
        else:
            error = _denial_error(mutation, "room_access_denied")
            label = "write transaction rejects the removed member with room_access_denied and rolls back"
            if mutation == "ws-omit-denial-error":
                label = "mutation: write transaction rejects the removed member without an error code"
            yield label, replace(
                state,
                room_lock="none",
                ws_write="denied",
                ws_error=error,
            )

    if state.ws_write == "write_ready":
        after_removal = state.removal == "committed"
        unauthorized = state.target_permission not in WRITE_ROLES
        lock_after_commit = "none" if state.room_lock == "write" else state.room_lock
        yield "write transaction commits the message and releases its room row lock", replace(
            state,
            room_lock=lock_after_commit,
            ws_write="committed",
            ws_rows=state.ws_rows + 1,
            ws_commit_after_removal=state.ws_commit_after_removal or after_removal,
            ws_commit_unauthorized=state.ws_commit_unauthorized or unauthorized,
        )


def removed_member_inflight_write_never_lands_after_removal(state: WsMembershipState) -> bool:
    return not state.ws_commit_after_removal


def write_commit_always_holds_write_role_at_commit(state: WsMembershipState) -> bool:
    return not state.ws_commit_unauthorized


def denied_writers_get_explicit_error_and_leave_no_message(state: WsMembershipState) -> bool:
    if state.ws_write == "denied" and state.ws_error != "room_access_denied":
        return False
    if state.viewer == "rejected" and state.viewer_error != "read_only":
        return False
    if state.ws_write == "denied" and state.ws_rows != 0:
        return False
    return state.viewer_rows == 0


def fmt_ws(state: WsMembershipState) -> str:
    return (
        f"lock={state.room_lock}, permission={state.target_permission}, removal={state.removal}, "
        f"precheck={state.ws_precheck}, write={state.ws_write}, wsError={state.ws_error}, "
        f"wsRows={state.ws_rows}, afterRemoval={state.ws_commit_after_removal}, "
        f"unauthorizedCommit={state.ws_commit_unauthorized}, viewer={state.viewer}, "
        f"viewerError={state.viewer_error}, viewerRows={state.viewer_rows}"
    )


def _ws_check(invariant: str, predicate, mutation: WSMutation = "none"):
    model = "ws-membership-write-serialization"
    if mutation != "none":
        model = f"{model}/{mutation}"
    return bfs_check(
        model=model,
        invariant=invariant,
        initial=(WS_INITIAL,),
        successors=lambda state: ws_membership_steps(state, mutation),
        holds=predicate,
    )


# ── Approval metadata and terminal projection boundary ─────────────────────


DECISION_REQUESTS = (
    ("approve", "approved"),
    ("reject", "rejected"),
)
DECISION_BY_REQUEST = dict(DECISION_REQUESTS)


@dataclass(frozen=True)
class ApprovalBoundaryState:
    create_metadata: str  # unset | valid | invalid
    create_stage: str  # idle | created | rejected
    create_rows: int
    create_error: str  # none | invalid_metadata
    legacy_metadata: str  # unset | valid | invalid
    approval_status: str  # pending | approved | rejected
    terminal_history: frozenset[str]
    started: frozenset[str]
    inflight: frozenset[str]
    decision_errors: frozenset[str]
    grant_count: int
    task_status: str  # input_required | working | canceled


APPROVAL_INITIAL = ApprovalBoundaryState(
    create_metadata="unset",
    create_stage="idle",
    create_rows=0,
    create_error="none",
    legacy_metadata="unset",
    approval_status="pending",
    terminal_history=frozenset(),
    started=frozenset(),
    inflight=frozenset(),
    decision_errors=frozenset(),
    grant_count=0,
    task_status="input_required",
)


def approval_boundary_steps(state: ApprovalBoundaryState, mutation: ApprovalMutation) -> Iterable[tuple[str, ApprovalBoundaryState]]:
    # Creation is a boundary for new rows.  Invalid grant/task metadata is
    # rejected before an Approval row exists.
    if state.create_metadata == "unset":
        for validity in ("valid", "invalid"):
            yield f"new approval metadata is {validity}", replace(state, create_metadata=validity)
        return
    if state.create_stage == "idle":
        if state.create_metadata == "invalid" and mutation != "approval-create-skips-metadata-validation":
            yield "create boundary rejects invalid metadata with a client error before insert", replace(
                state, create_stage="rejected", create_error="invalid_metadata",
            )
        else:
            label = "create boundary stores valid metadata as a pending approval"
            if state.create_metadata == "invalid":
                label = "mutation: create boundary stores invalid metadata without validation"
            yield label, replace(state, create_stage="created", create_rows=1)

    # The legacy row is already pending even when its metadata predates the new
    # create-time boundary.  Both shapes must be covered.
    if state.legacy_metadata == "unset":
        for validity in ("valid", "invalid"):
            yield f"legacy pending approval metadata is {validity}", replace(state, legacy_metadata=validity)
        return

    for request, decision in DECISION_REQUESTS:
        if request not in state.started:
            yield f"{request} decision request is sent for the legacy pending approval", replace(
                state,
                started=state.started | {request},
                inflight=state.inflight | {request},
            )

    for request in sorted(state.inflight):
        decision = DECISION_BY_REQUEST[request]
        remaining = state.inflight - {request}

        # Terminal rows are consumed before metadata validation.  This mirrors
        # the implementation's idempotent/conflict boundary for late retries.
        if state.approval_status != "pending":
            if state.approval_status == decision:
                outcome = "observes the same terminal and is idempotent"
                errors = state.decision_errors
            else:
                outcome = "observes the opposite terminal and receives a conflict"
                errors = state.decision_errors | {f"{request}:conflict"}
            yield f"{request} {outcome}", replace(
                state, inflight=remaining, decision_errors=errors,
            )
            continue

        if (
            decision == "approved"
            and state.legacy_metadata == "invalid"
            and mutation != "approval-approve-skips-metadata-validation"
        ):
            yield "approval metadata validation rejects approve before the terminal UPDATE", replace(
                state,
                inflight=remaining,
                decision_errors=state.decision_errors | {"approve:invalid_metadata"},
            )
            continue

        history = state.terminal_history | {decision}
        if decision == "approved":
            if mutation == "approval-approved-write-without-grant":
                yield "mutation: approved terminal commits without issuing the grant or task projection", replace(
                    state,
                    approval_status="approved",
                    terminal_history=history,
                    inflight=remaining,
                )
            else:
                label = "approve wins the pending conditional UPDATE, issues one grant, and projects working"
                if mutation == "approval-approve-skips-metadata-validation" and state.legacy_metadata == "invalid":
                    label = "mutation: approve skips metadata validation and wins the terminal UPDATE"
                yield label, replace(
                    state,
                    approval_status="approved",
                    terminal_history=history,
                    inflight=remaining,
                    grant_count=state.grant_count + 1,
                    task_status="working",
                )
        else:
            yield "reject wins the pending conditional UPDATE, issues no grant, and projects canceled", replace(
                state,
                approval_status="rejected",
                terminal_history=history,
                inflight=remaining,
                task_status="canceled",
            )


def invalid_metadata_never_creates_approval(state: ApprovalBoundaryState) -> bool:
    if state.create_metadata != "invalid":
        return True
    if state.create_rows != 0 or state.create_stage == "created":
        return False
    return state.create_stage != "rejected" or state.create_error == "invalid_metadata"


def invalid_legacy_metadata_never_reaches_approved(state: ApprovalBoundaryState) -> bool:
    return state.legacy_metadata != "invalid" or state.approval_status != "approved"


def terminal_projection_is_never_torn(state: ApprovalBoundaryState) -> bool:
    if len(state.terminal_history) > 1:
        return False
    if state.approval_status == "approved":
        return state.grant_count == 1 and state.task_status == "working"
    if state.approval_status == "rejected":
        return state.grant_count == 0 and state.task_status == "canceled"
    return state.grant_count == 0 and state.task_status == "input_required"


def fmt_approval(state: ApprovalBoundaryState) -> str:
    inflight = ",".join(sorted(state.inflight)) or "none"
    errors = ",".join(sorted(state.decision_errors)) or "none"
    history = ",".join(sorted(state.terminal_history)) or "none"
    return (
        f"createMeta={state.create_metadata}, createStage={state.create_stage}, createRows={state.create_rows}, "
        f"createError={state.create_error}, legacyMeta={state.legacy_metadata}, status={state.approval_status}, "
        f"terminalHistory={history}, inflight={inflight}, errors={errors}, "
        f"grantCount={state.grant_count}, task={state.task_status}"
    )


def _approval_check(invariant: str, predicate, mutation: ApprovalMutation = "none"):
    model = "approval-metadata-terminal-boundary"
    if mutation != "none":
        model = f"{model}/{mutation}"
    return bfs_check(
        model=model,
        invariant=invariant,
        initial=(APPROVAL_INITIAL,),
        successors=lambda state: approval_boundary_steps(state, mutation),
        holds=predicate,
    )


# ── Harness registration ───────────────────────────────────────────────────


WS_SPECS = (
    (
        "a successful member removal never lets an in-flight removed-member write land afterward",
        removed_member_inflight_write_never_lands_after_removal,
    ),
    (
        "every persisted websocket write still has owner or member role at its commit instant",
        write_commit_always_holds_write_role_at_commit,
    ),
    (
        "removed members and viewers receive explicit errors and never pollute the message table",
        denied_writers_get_explicit_error_and_leave_no_message,
    ),
)

APPROVAL_SPECS = (
    (
        "invalid approval metadata is rejected at creation before any approval row exists",
        invalid_metadata_never_creates_approval,
    ),
    (
        "invalid legacy approval metadata never reaches the approved terminal state",
        invalid_legacy_metadata_never_reaches_approved,
    ),
    (
        "approved implies one grant and working task while rejected implies no grant and canceled task",
        terminal_projection_is_never_torn,
    ),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [
            (_ws_check(name, predicate), fmt_ws, "proved")
            for name, predicate in WS_SPECS
        ]
        checks.extend(
            (_approval_check(name, predicate), fmt_approval, "proved")
            for name, predicate in APPROVAL_SPECS
        )
        return checks

    variants = (
        (
            "ws-no-room-row-lock",
            "mutation removing the room-row FOR UPDATE lock serializes nothing and leaks a post-removal write",
            removed_member_inflight_write_never_lands_after_removal,
            "ws",
        ),
        (
            "ws-skip-membership-recheck",
            "mutation removing the in-transaction membership recheck lets a removed member write after removal",
            removed_member_inflight_write_never_lands_after_removal,
            "ws",
        ),
        (
            "ws-omit-denial-error",
            "mutation omitting denial error codes makes a rejected write silent",
            denied_writers_get_explicit_error_and_leave_no_message,
            "ws",
        ),
        (
            "approval-create-skips-metadata-validation",
            "mutation skipping create-time metadata validation stores an invalid approval row",
            invalid_metadata_never_creates_approval,
            "approval",
        ),
        (
            "approval-approve-skips-metadata-validation",
            "mutation skipping pre-terminal metadata validation approves a bad legacy row",
            invalid_legacy_metadata_never_reaches_approved,
            "approval",
        ),
        (
            "approval-approved-write-without-grant",
            "mutation committing approved without grant issuance tears the terminal projection",
            terminal_projection_is_never_torn,
            "approval",
        ),
    )
    checks = []
    for mutation, invariant, predicate, family in variants:
        if family == "ws":
            checks.append((_ws_check(invariant, predicate, mutation), fmt_ws, "counterexample"))
        else:
            checks.append((_approval_check(invariant, predicate, mutation), fmt_approval, "counterexample"))
    return checks
