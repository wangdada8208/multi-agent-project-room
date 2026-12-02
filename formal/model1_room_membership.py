"""Model 1 — room membership, invite approval, dual-domain revocation, owner survival.

The revocation contract modeled here is deliberately small but exact:
Hub authorization ends immediately; an encrypted-room target then owes a durable
``revoking`` intent.  Only a client re-read that finds the target absent may
confirm the pinned generation as ``revoked``.  While ``revoking`` exists, new
plaintext sends into the old group are gated.  The mutation harness can skip
the group-absence confirmation or send anyway, and both must produce witnesses.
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
    str,  # dual-domain revocation: none | revoking | revoked
    bool,  # a new plaintext send occurred since this revocation generation began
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
    "none",
    False,
)


def owner_count(state: State) -> int:
    return sum(1 for role in state[3] if role == "owner")


def successors(state: State, *, mutate: bool = False) -> Iterable[tuple[str, State]]:
    invite, redemption, uses, roles, demoting, joiner_role, seat, in_group, revocation, sent = state

    # An approval-gated request is only a request. It creates no permission.
    if invite == "open" and redemption == "none" and joiner_role == "none":
        yield "joiner files a pending join request", (
            invite, "pending", uses, roles, demoting, joiner_role, seat, in_group, revocation, sent,
        )

    if redemption == "pending":
        yield "owner denies the pending request", (
            invite, "denied", uses, roles, demoting, joiner_role, seat, in_group, revocation, sent,
        )

    if mutate and redemption == "pending" and joiner_role == "none":
        yield "mutation: approval writes membership without claiming the pending row", (
            invite, "pending", uses, roles, demoting, "member", "live", in_group, revocation, sent,
        )

    # Capacity, approval, Hub membership and seat creation are one atomic commit.
    if invite == "open" and redemption == "pending" and uses == 0:
        yield "owner approves: capacity, membership, and seat commit atomically", (
            invite, "approved", 1, roles, demoting, "member", "live", in_group, revocation, sent,
        )

    if redemption == "approved":
        yield "approved joiner collects the seat credential", (
            invite, "consumed", uses, roles, demoting, joiner_role, seat, in_group, revocation, sent,
        )

    if invite == "open":
        cascaded = "revoked" if redemption == "pending" else redemption
        yield "owner revokes the invite link", (
            "revoked", cascaded, uses, roles, demoting, joiner_role, seat, in_group, revocation, sent,
        )

    # Group addition remains a separate client/XMTP step after admission.
    if joiner_role in ("member", "viewer") and not in_group and revocation == "none":
        yield "client adds admitted joiner to the encrypted XMTP group", (
            invite, redemption, uses, roles, demoting, joiner_role, seat, True, revocation, sent,
        )

    # Wave 56A: Hub authorization terminates first.  If the target is still in
    # the physical group, that fact is not hidden; it becomes explicit debt in
    # the persistent revoking generation and the send gate closes immediately.
    if joiner_role in ("member", "viewer") and revocation == "none":
        yield "backend terminates Hub authorization and writes a revoking intent", (
            invite, redemption, uses, roles, demoting, "none",
            "removed" if seat == "live" else seat, in_group, "revoking", False,
        )

    # The executor must mutate XMTP and then re-read it.  This transition is
    # deliberately not confirmation: it only records the verified-absent fact.
    if revocation == "revoking" and in_group:
        yield "managing client removes target from XMTP and re-reads the roster", (
            invite, redemption, uses, roles, demoting, joiner_role, seat, False, "revoking", sent,
        )

    # Confirmation is pinned to the same target/group/generation and is legal
    # only after the re-read says the target is absent.
    if revocation == "revoking" and not in_group:
        yield "managing client confirms the pinned revocation generation", (
            invite, redemption, uses, roles, demoting, joiner_role, seat, False, "revoked", sent,
        )

    if mutate and revocation == "revoking":
        yield "mutation: confirmation is recorded without removing the group member", (
            invite, redemption, uses, roles, demoting, joiner_role, seat, in_group, "revoked", sent,
        )
        yield "mutation: client sends new plaintext into the gated old group", (
            invite, redemption, uses, roles, demoting, joiner_role, seat, in_group, revocation, True,
        )

    # New plaintext sends are allowed only outside an open revocation generation.
    # The flag is reset when a generation starts, so it means "sent since then".
    if revocation != "revoking":
        yield "a current authorized member sends a new encrypted-room message", (
            invite, redemption, uses, roles, demoting, joiner_role, seat, in_group, revocation, True,
        )

    # Owner survival critical section.  The real implementation locks the room
    # row before re-reading operator/target/owner state; mutation reopens the
    # stale snapshot interleaving.
    for index, actor in enumerate(OWNERS):
        target = 1 - index
        if not mutate:
            if roles[index] == "owner" and roles[target] == "owner" and owner_count(state) > 1:
                new_roles = list(roles)
                new_roles[target] = "member"
                yield f"{actor} demotes the other owner inside the room-row lock", (
                    invite, redemption, uses, tuple(new_roles), demoting, joiner_role, seat, in_group, revocation, sent,
                )
            continue
        if roles[index] == "owner" and roles[target] == "owner" and not demoting[index]:
            if owner_count(state) > 1:
                new_demoting = list(demoting)
                new_demoting[index] = True
                yield f"mutation: {actor} reads owner count without the room-row lock", (
                    invite, redemption, uses, roles, tuple(new_demoting), joiner_role, seat, in_group, revocation, sent,
                )
        if demoting[index] and roles[target] == "owner":
            new_roles = list(roles)
            new_roles[target] = "member"
            new_demoting = list(demoting)
            new_demoting[index] = False
            yield f"mutation: {actor} commits the demotion using its earlier snapshot", (
                invite, redemption, uses, tuple(new_roles), tuple(new_demoting), joiner_role, seat, in_group, revocation, sent,
            )


def pending_is_not_membership(state: State) -> bool:
    _invite, redemption, _uses, _roles, _demoting, joiner_role, seat, _in_group, _revocation, _sent = state
    if redemption in ("pending", "denied", "revoked"):
        return joiner_role == "none" and seat == "none"
    return True


def owner_survival(state: State) -> bool:
    return owner_count(state) >= 1


def revoked_completion_excludes_old_group_member(state: State) -> bool:
    _invite, _redemption, _uses, _roles, _demoting, joiner_role, _seat, in_group, revocation, _sent = state
    return not (revocation == "revoked" and joiner_role == "none" and in_group)


def revoking_generation_blocks_new_sends(state: State) -> bool:
    _invite, _redemption, _uses, _roles, _demoting, _joiner_role, _seat, _in_group, revocation, sent = state
    return not (revocation == "revoking" and sent)


def fmt(state: State) -> str:
    invite, redemption, uses, roles, demoting, joiner_role, seat, in_group, revocation, sent = state
    return (
        f"invite={invite}, redemption={redemption}, uses={uses}, owners={roles[0]}/{roles[1]}, "
        f"demotionSnapshots={demoting[0]}/{demoting[1]}, joiner={joiner_role}, seat={seat}, "
        f"inXmtpGroup={in_group}, revocation={revocation}, sentSinceRevocation={sent}"
    )


def run_checks(*, mutate: bool = False):
    expectation = "counterexample" if mutate else "proved"
    specs = [
        (
            "pending/denied/revoked requester never holds Hub membership or a seat",
            pending_is_not_membership,
            expectation,
        ),
        (
            "at least one room owner always remains",
            owner_survival,
            expectation,
        ),
        (
            "revoked completion never coexists with the old XMTP group member",
            revoked_completion_excludes_old_group_member,
            expectation,
        ),
        (
            "a revoking generation never carries a new plaintext send",
            revoking_generation_blocks_new_sends,
            expectation,
        ),
    ]
    out = []
    for name, predicate, expected in specs:
        result = bfs_check(
            model="room-membership-invite-approval",
            invariant=name,
            initial=(INITIAL,),
            successors=lambda s: successors(s, mutate=mutate),
            holds=predicate,
        )
        out.append((result, fmt, expected))
    return out
