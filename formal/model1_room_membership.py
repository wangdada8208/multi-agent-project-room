"""Model 1 — room membership, invite approval, removal, and owner survival.

Grounding (real code, commit 2d1bef3):
- Pending approval creates no permission: backend/app/api/invites.py:571-603,
  744-783 and 924-943.
- Approval atomically consumes capacity and flips only a still-pending row:
  backend/app/api/invites.py:1170-1247; denial uses the same conditional claim
  at 1272-1290; revocation cascades pending rows at 477-488.
- Membership is the Hub access key: backend/app/permissions/service.py:29-38;
  seats and member reads use backend/app/helper/service.py:352-389 and 437-449.
- Owner survival locks the parent Room row before the count and role change or
  removal: backend/app/api/permissions.py:24-33, 135-143 and 177-185.  On
  PostgreSQL that SELECT ... FOR UPDATE serializes concurrent owner transitions
  until each transaction commits or rolls back.
- Frontend honors group-before-Hub removal for a bound XMTP address:
  frontend/src/components/panels/PermissionsPanel.tsx:299-350, but the backend
  DELETE endpoint itself only documents that caller duty at
  backend/app/api/permissions.py:143-151 and deletes at 184-185.
"""
from __future__ import annotations

from typing import Iterable

from modelcheck import bfs_check

OWNERS = ("ownerA", "ownerB")

State = tuple[
    str,  # invite_state: open | revoked
    str,  # redemption: none | pending | approved | consumed | denied | revoked
    int,  # use_count, capacity is one in the smallest meaningful model
    tuple[str, str],  # roles for ownerA and ownerB
    tuple[bool, bool],  # in-flight demotion transaction snapshots for ownerA/B
    str,  # joiner Hub role: none | member | viewer
    str,  # joiner seat: none | live | removed
    bool,  # joiner is still inside the XMTP group
]

INITIAL: State = (
    "open",
    "none",
    0,
    ("owner", "owner"),
    (False, False),
    "none",
    "none",
    False,
)


def owner_count(state: State) -> int:
    return sum(1 for role in state[3] if role == "owner")


def successors(state: State, *, mutate: bool = False) -> Iterable[tuple[str, State]]:
    invite, redemption, uses, roles, demoting, joiner_role, seat, in_group = state

    # An approval-gated request is only a request.  It creates no permission.
    if invite == "open" and redemption == "none" and joiner_role == "none":
        yield "joiner files a pending join request", (
            invite, "pending", uses, roles, demoting, joiner_role, seat, in_group,
        )

    if redemption == "pending":
        yield "owner denies the pending request", (
            invite, "denied", uses, roles, demoting, joiner_role, seat, in_group,
        )

    if mutate and redemption == "pending" and joiner_role == "none":
        # Mutation witness: break the conditional pending-row claim/atomicity,
        # so access is written while the redemption is still pending.  The
        # checker must reject the previously proved pending-isolation invariant.
        yield "mutation: approval writes membership without claiming the pending row", (
            invite, "pending", uses, roles, demoting, "member", "live", in_group,
        )

    # approve_redemption's capacity UPDATE and pending-row claim are one
    # transaction.  Modeling it as one linearizable atomic transition is the
    # faithful database interleaving: either approval or revocation wins.
    if invite == "open" and redemption == "pending" and uses == 0:
        yield "owner approves: capacity, membership, and seat commit atomically", (
            invite, "approved", 1, roles, demoting, "member", "live", in_group,
        )

    if redemption == "approved":
        yield "approved joiner collects the seat credential", (
            invite, "consumed", uses, roles, demoting, joiner_role, seat, in_group,
        )

    if invite == "open":
        cascaded = "revoked" if redemption == "pending" else redemption
        yield "owner revokes the invite link", (
            "revoked", cascaded, uses, roles, demoting, joiner_role, seat, in_group,
        )

    # Group addition is a separate client/XMTP step after admission.  The Hub
    # approval itself does not and cannot remove old group membership later.
    if joiner_role in ("member", "viewer") and not in_group:
        yield "client adds admitted joiner to the encrypted XMTP group", (
            invite, redemption, uses, roles, demoting, joiner_role, seat, True,
        )

    # Correct client choreography for a bound address: group first, Hub second.
    if joiner_role in ("member", "viewer") and in_group:
        yield "owner client removes joiner from the XMTP group first", (
            invite, redemption, uses, roles, demoting, joiner_role, seat, False,
        )

    # The Hub API can also be called directly.  Its implementation deletes the
    # Hub row regardless of whether XMTP removal already succeeded.
    if joiner_role in ("member", "viewer"):
        yield "caller invokes backend member removal directly", (
            invite, redemption, uses, roles, demoting, "none",
            "removed" if seat == "live" else seat, in_group,
        )

    # In the real endpoint the parent room row lock makes the count+write one
    # serialized critical section.  Mutation removes that lock and returns to
    # the old snapshot interleaving: a boolean means "this actor has already
    # read a snapshot count > 1 but has not committed yet".
    for index, actor in enumerate(OWNERS):
        target = 1 - index
        if not mutate:
            if roles[index] == "owner" and roles[target] == "owner" and owner_count(state) > 1:
                new_roles = list(roles)
                new_roles[target] = "member"
                yield f"{actor} demotes the other owner inside the room-row lock", (
                    invite, redemption, uses, tuple(new_roles), demoting, joiner_role, seat, in_group,
                )
            continue
        if roles[index] == "owner" and roles[target] == "owner" and not demoting[index]:
            if owner_count(state) > 1:
                new_demoting = list(demoting)
                new_demoting[index] = True
                yield f"mutation: {actor} reads owner count without the room-row lock", (
                    invite, redemption, uses, roles, tuple(new_demoting), joiner_role, seat, in_group,
                )
        if demoting[index] and roles[target] == "owner":
            new_roles = list(roles)
            new_roles[target] = "member"
            new_demoting = list(demoting)
            new_demoting[index] = False
            yield f"mutation: {actor} commits the demotion using its earlier snapshot", (
                invite, redemption, uses, tuple(new_roles), tuple(new_demoting), joiner_role, seat, in_group,
            )


def pending_is_not_membership(state: State) -> bool:
    _invite, redemption, _uses, _roles, _demoting, joiner_role, seat, _in_group = state
    if redemption in ("pending", "denied", "revoked"):
        return joiner_role == "none" and seat == "none"
    return True


def owner_survival(state: State) -> bool:
    return owner_count(state) >= 1


def no_orphan_group_secret_access(state: State) -> bool:
    _invite, _redemption, _uses, _roles, _demoting, joiner_role, _seat, in_group = state
    return not (joiner_role == "none" and in_group)


def fmt(state: State) -> str:
    invite, redemption, uses, roles, demoting, joiner_role, seat, in_group = state
    return (
        f"invite={invite}, redemption={redemption}, uses={uses}, owners={roles[0]}/{roles[1]}, "
        f"demotionSnapshots={demoting[0]}/{demoting[1]}, joiner={joiner_role}, seat={seat}, inXmtpGroup={in_group}"
    )


def run_checks(*, mutate: bool = False):
    specs = [
        (
            "pending/denied/revoked requester never holds Hub membership or a seat",
            pending_is_not_membership,
            "counterexample" if mutate else "proved",
        ),
        (
            "at least one room owner always remains",
            owner_survival,
            "counterexample" if mutate else "proved",
        ),
        (
            "a removed member is never left inside the encrypted group",
            no_orphan_group_secret_access,
            "counterexample",
        ),
    ]
    out = []
    for name, predicate, expectation in specs:
        result = bfs_check(
            model="room-membership-invite-approval",
            invariant=name,
            initial=(INITIAL,),
            successors=lambda s: successors(s, mutate=mutate),
            holds=predicate,
        )
        out.append((result, fmt, expectation))
    return out
