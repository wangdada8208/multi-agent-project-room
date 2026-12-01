"""Model 12 — global approvals cross-room isolation and redemption state machine.

Grounding (real code, commit 7fabb53):

- ``GET /api/v1/approvals`` lives in ``backend/app/api/invites.py``; there is
  no separate ``backend/app/api/approvals.py`` file in this baseline.
- The room list joins the caller's own ``RoomPermission`` row, restricts roles
  to viewer/member/owner, and requires an active room:
  backend/app/api/invites.py:1035-1044.  This is the shipped "all active
  visible rooms" contract.  Viewer metadata visibility is intentional and is
  ratified by backend/tests/test_wave46b_global_approvals_sql.py:263-275.
- The redemption list independently joins the caller's permission row with
  ``role == "owner"`` and requires ``status == "pending"`` plus an active
  room: backend/app/api/invites.py:1046-1065.
- Human member removal deletes the permission row rather than leaving a
  readable tombstone: backend/app/api/permissions.py:149-200.  Therefore the
  model's ``removed`` label means "the row is absent after a prior active
  role"; ``outsider`` means "no row ever existed".
- Pending redemptions are claimed by conditional updates that require the
  current row still be pending, then move to denied/expired/approved/consumed:
  backend/app/api/invites.py:1147-1186 and 1188-1309.

Finite scope: three rooms are enough for the three relevant caller relations:
one room where the caller starts as owner and can be demoted or removed, one
foreign room where the caller is only a member, and one outside room with no
caller row.  Each room carries one redemption.  A second remaining owner is
assumed in the first room, so owner demotion/removal is a legal migration.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

ROOMS = ("owned", "foreign", "outside")
FIXED_ROLES = {
    "foreign": "member",
    "outside": "outsider",
}
VISIBLE_ROLES = ("owner", "member", "viewer")
TERMINAL_REDEMPTION_STATUSES = ("approved", "rejected", "expired", "consumed")

Mutation = Literal["none", "owner-relaxed", "stale-membership", "requeue"]
Status = str


@dataclass(frozen=True)
class ApprovalCenterState:
    owned_role: str  # owner / member / viewer / removed
    owned_prior_role: str  # none / owner / member / viewer
    active: tuple[bool, bool, bool]  # owned, foreign, outside
    status: tuple[Status, Status, Status]
    processed: tuple[bool, bool, bool]


INITIAL = ApprovalCenterState(
    owned_role="owner",
    owned_prior_role="none",
    active=(True, True, True),
    status=("pending", "none", "none"),
    processed=(False, False, False),
)


def role_in_room(state: ApprovalCenterState, room_index: int) -> str:
    if room_index == 0:
        return state.owned_role
    return FIXED_ROLES[ROOMS[room_index]]


def effective_role_in_room(
    state: ApprovalCenterState,
    room_index: int,
    mutation: Mutation,
) -> str:
    role = role_in_room(state, room_index)
    if mutation == "stale-membership" and role == "removed":
        return state.owned_prior_role
    return role


def projected_visible_rooms(state: ApprovalCenterState, mutation: Mutation = "none") -> tuple[str, ...]:
    visible = []
    for index, room in enumerate(ROOMS):
        role = effective_role_in_room(state, index, mutation)
        if state.active[index] and role in VISIBLE_ROLES:
            visible.append(room)
    return tuple(visible)


def projected_pending_redemptions(state: ApprovalCenterState, mutation: Mutation = "none") -> tuple[str, ...]:
    visible = []
    for index, room in enumerate(ROOMS):
        role = effective_role_in_room(state, index, mutation)
        owner_visible = role == "owner"
        if mutation == "owner-relaxed":
            owner_visible = role in VISIBLE_ROLES
        if state.active[index] and state.status[index] == "pending" and owner_visible:
            visible.append(room)
    return tuple(visible)


def successors(
    state: ApprovalCenterState,
    *,
    mutation: Mutation = "none",
) -> Iterable[tuple[str, ApprovalCenterState]]:
    # Owner demotion and member removal are explicit workspace migrations.
    # A removed row keeps its prior role only as history; real projections do
    # not use that prior role because the permission row itself is gone.
    if state.owned_role == "owner":
        for new_role in ("member", "viewer"):
            yield f"another owner demotes the caller from owner to {new_role}", replace(
                state,
                owned_role=new_role,
            )
        yield "another owner removes the caller-owner from the room", replace(
            state,
            owned_role="removed",
            owned_prior_role="owner",
        )
    elif state.owned_role in ("member", "viewer"):
        yield f"an owner removes the caller-{state.owned_role} from the room", replace(
            state,
            owned_role="removed",
            owned_prior_role=state.owned_role,
        )

    # Archiving a room is one-way in this finite model.  Reactivation would
    # only revisit the active=True projection already covered by the initial
    # state, so omission does not weaken the access-control proof.
    for index, room in enumerate(ROOMS):
        if state.active[index]:
            active = list(state.active)
            active[index] = False
            yield f"{room} room is archived", replace(state, active=tuple(active))

    # Approval queues are monotonic: pending can be decided once, and an
    # approved agent registration can later be consumed.  Terminal statuses
    # have no real outgoing edge back to pending.
    for index, room in enumerate(ROOMS):
        status = state.status[index]
        if status == "none":
            statuses = list(state.status)
            statuses[index] = "pending"
            yield f"a new {room} redemption enters pending", replace(
                state,
                status=tuple(statuses),
            )
        elif status == "pending":
            for target in ("approved", "rejected", "expired"):
                statuses = list(state.status)
                processed = list(state.processed)
                statuses[index] = target
                processed[index] = True
                yield f"{room} pending redemption is {target}", replace(
                    state,
                    status=tuple(statuses),
                    processed=tuple(processed),
                )
        elif status == "approved":
            statuses = list(state.status)
            statuses[index] = "consumed"
            yield f"{room} approved redemption is consumed once", replace(
                state,
                status=tuple(statuses),
            )
        elif mutation == "requeue" and status in TERMINAL_REDEMPTION_STATUSES:
            statuses = list(state.status)
            statuses[index] = "pending"
            yield f"mutation: {room} terminal redemption is requeued as pending", replace(
                state,
                status=tuple(statuses),
            )


def redemptions_are_strictly_owner_only(state: ApprovalCenterState, mutation: Mutation = "none") -> bool:
    for room in projected_pending_redemptions(state, mutation):
        index = ROOMS.index(room)
        if not state.active[index] or role_in_room(state, index) != "owner":
            return False
    return True


def removed_outsider_and_archived_rooms_are_invisible(state: ApprovalCenterState, mutation: Mutation = "none") -> bool:
    visible = set(projected_visible_rooms(state, mutation))
    for index, room in enumerate(ROOMS):
        role = role_in_room(state, index)
        if role in ("removed", "outsider") and room in visible:
            return False
        if not state.active[index] and room in visible:
            return False
    return True


def processed_redemptions_never_reenter_pending(state: ApprovalCenterState, mutation: Mutation = "none") -> bool:
    return not any(
        state.processed[index] and state.status[index] == "pending"
        for index in range(len(ROOMS))
    )


def fmt(state: ApprovalCenterState, mutation: Mutation = "none") -> str:
    bits = []
    for index, room in enumerate(ROOMS):
        bits.append(
            f"{room}[role={role_in_room(state, index)}, active={state.active[index]}, "
            f"status={state.status[index]}, processed={state.processed[index]}]"
        )
    return (
        f"ownedPriorRole={state.owned_prior_role}, "
        + ", ".join(bits)
        + f", visibleRooms={projected_visible_rooms(state, mutation) or 'empty'}"
        + f", pendingVisible={projected_pending_redemptions(state, mutation) or 'empty'}"
    )


def _check(model: str, invariant: str, predicate, mutation: Mutation):
    return bfs_check(
        model=model,
        invariant=invariant,
        initial=(INITIAL,),
        successors=lambda s: successors(s, mutation=mutation),
        holds=predicate,
    )


def run_checks(*, mutate: bool = False):
    if not mutate:
        specs = [
            (
                "global-approvals-owner-only-redemptions",
                "pending redemptions never appear for a member, viewer, removed caller, outsider, or archived room",
                redemptions_are_strictly_owner_only,
            ),
            (
                "global-approvals-visible-room-boundary",
                "removed callers, outsiders, and archived rooms never appear in the visible room list",
                removed_outsider_and_archived_rooms_are_invisible,
            ),
            (
                "global-approvals-redemption-monotonicity",
                "approved, rejected, expired, or consumed redemptions never re-enter the pending queue",
                processed_redemptions_never_reenter_pending,
            ),
        ]
        return [(_check(model, invariant, predicate, "none"), fmt, "proved") for model, invariant, predicate in specs]

    variants = [
        (
            "owner-relaxed",
            "global-approvals-owner-only-redemptions",
            "mutation relaxing role == owner leaks a pending redemption to a member",
            redemptions_are_strictly_owner_only,
        ),
        (
            "stale-membership",
            "global-approvals-visible-room-boundary",
            "mutation using a stale removed membership leaks the room after removal",
            removed_outsider_and_archived_rooms_are_invisible,
        ),
        (
            "requeue",
            "global-approvals-redemption-monotonicity",
            "mutation requeueing a terminal redemption makes it pending again",
            processed_redemptions_never_reenter_pending,
        ),
    ]
    checks = []
    for mutation, model, invariant, predicate in variants:
        checks.append((_check(model, invariant, lambda s, mutation=mutation: predicate(s, mutation), mutation), lambda s, mutation=mutation: fmt(s, mutation), "counterexample"))
    return checks
