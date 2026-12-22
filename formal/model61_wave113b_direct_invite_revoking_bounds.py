"""Model 61 — Wave 113B direct room-invite revocation boundary.

Grounding: ``backend/app/api/permissions.py::invite_member`` takes the room
owner-transition lock, requires owner authority, resolves the canonical
username, refuses an existing member, and then refuses to create a new Hub
permission while any ``revoking`` member or seat intent still names that target
user in the same room.  A confirmed ``revoked`` intent is not active debt, so a
fresh owner invitation is the explicit re-admission path.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable

from modelcheck import bfs_check

MODEL = "wave113b-direct-invite-active-revocation-owner-lock-boundary"


@dataclass(frozen=True)
class Facts:
    actor_role: str
    target: str
    existing: bool
    debt: str
    requested_role: str
    room_active: bool = True


CASES: dict[str, Facts] = {
    "owner-new-member": Facts("owner", "one", False, "none", "member"),
    "owner-active-member-debt": Facts("owner", "one", False, "member-revoking", "member"),
    "owner-active-seat-debt": Facts("owner", "one", False, "seat-revoking", "member"),
    "owner-confirmed-member-debt": Facts("owner", "one", False, "member-revoked", "member"),
    "owner-cross-room-debt": Facts("owner", "one", False, "cross-room-revoking", "member"),
    "owner-other-user-debt": Facts("owner", "one", False, "other-user-revoking", "member"),
    "owner-existing-member": Facts("owner", "one", True, "none", "member"),
    "owner-ambiguous-user": Facts("owner", "ambiguous", False, "none", "member"),
    "owner-missing-user": Facts("owner", "missing", False, "none", "member"),
    "member-actor-active-debt": Facts("member", "one", False, "member-revoking", "member"),
    "viewer-actor": Facts("viewer", "one", False, "none", "member"),
    "outsider-actor": Facts("none", "one", False, "none", "member"),
    "owner-inactive-room": Facts("owner", "one", False, "none", "member", room_active=False),
    "owner-invalid-role": Facts("owner", "one", False, "none", "superuser"),
}


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    status: int = 0
    inserted_rows: int = 0
    committed: bool = False
    target_lookups: int = 0
    lock_count: int = 0
    active_check: bool = False
    active_check_before_insert: bool = False
    permission_role: str = ""
    events: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASES)


def _debt_is_active(debt: str, mutation: str) -> bool:
    if mutation == "skip-active-revocation-check":
        return False
    if debt == "member-revoking":
        return True
    if debt == "seat-revoking":
        return mutation != "member-only-active-check"
    if debt == "member-revoked":
        return mutation == "treat-confirmed-revoked-as-active"
    if debt == "cross-room-revoking":
        return mutation == "cross-room-debt-blocks"
    if debt == "other-user-revoking":
        return mutation == "other-user-debt-blocks"
    return False


def steps(state: S, mutation: str) -> Iterable[tuple[str, S]]:
    if state.terminal:
        return
    facts = CASES[state.case]
    events: list[str] = []
    status = 0
    inserted = 0
    committed = False
    lookups = 0
    locks = 0
    active_check = False
    active_before_insert = False
    permission_role = ""

    schema_valid = facts.requested_role in {"owner", "member", "viewer"}
    events.append("validate-invite-role-schema")
    if not schema_valid and mutation != "accept-invalid-role":
        events.append("reject-invalid-role-before-handler")
        yield "reject an invalid direct invite role before locking or writes", replace(
            state, terminal=True, status=422, events=tuple(events),
        )
        return

    def lock() -> None:
        nonlocal locks
        if mutation == "skip-owner-transition-lock":
            events.append("mutation-owner-lock-skipped")
            return
        locks += 1
        events.append("lock-room-owner-transition")

    def insert() -> None:
        nonlocal inserted, committed, permission_role
        count = 2 if mutation == "duplicate-permission-insert" else 1
        inserted += count
        committed = True
        permission_role = facts.requested_role
        events.append("insert-room-permission-and-commit")

    if mutation not in {"lock-after-authorization", "lock-after-write"}:
        lock()

    authorized = facts.actor_role == "owner" and facts.room_active
    if mutation == "skip-owner-authorization":
        authorized = True
        events.append("mutation-owner-authorization-skipped")
    else:
        events.append("require-current-owner-and-active-room")
    if mutation == "lock-after-authorization":
        lock()

    if not authorized:
        status = 403
        events.append("deny-nonowner-or-inactive-room")
        if mutation == "write-on-authorization-failure":
            events.append("mutation-write-despite-authorization-denial")
            insert()
        yield "finish direct invitation after the authorization boundary", replace(
            state, terminal=True, status=status, inserted_rows=inserted, committed=committed,
            target_lookups=lookups, lock_count=locks, active_check=active_check,
            active_check_before_insert=active_before_insert, permission_role=permission_role,
            events=tuple(events),
        )
        return

    lookups = 1
    events.append("canonical-username-lookup")
    if facts.target == "ambiguous":
        if mutation == "ambiguous-pick-first":
            events.append("mutation-ambiguous-username-picks-first")
        else:
            status = 409
            events.append("reject-ambiguous-username")
            yield "finish direct invitation without choosing among ambiguous users", replace(
                state, terminal=True, status=status, inserted_rows=0, committed=False,
                target_lookups=lookups, lock_count=locks, active_check=active_check,
                active_check_before_insert=active_before_insert, events=tuple(events),
            )
            return
    elif facts.target == "missing" and mutation != "missing-user-insert":
        status = 404
        events.append("reject-missing-target-user")
        yield "finish direct invitation for a missing target without a write", replace(
            state, terminal=True, status=status, inserted_rows=0, committed=False,
            target_lookups=lookups, lock_count=locks, active_check=active_check,
            active_check_before_insert=active_before_insert, events=tuple(events),
        )
        return
    elif facts.target == "missing":
        events.append("mutation-create-permission-for-missing-user")

    events.append("existing-permission-check")
    if facts.existing and mutation != "skip-existing-member-check":
        status = 409
        events.append("reject-existing-member-before-revocation-check")
        yield "finish direct invitation for an existing member without duplication", replace(
            state, terminal=True, status=status, inserted_rows=0, committed=False,
            target_lookups=lookups, lock_count=locks, active_check=active_check,
            active_check_before_insert=active_before_insert, events=tuple(events),
        )
        return
    if facts.existing:
        events.append("mutation-existing-member-check-skipped")

    if mutation == "insert-before-active-check":
        events.append("mutation-insert-before-active-revocation-check")
        insert()
        active_before_insert = False
    active_check = mutation != "skip-active-revocation-check"
    if active_check:
        events.append("active-room-user-revocation-check")
        active_before_insert = inserted == 0
    active_debt = _debt_is_active(facts.debt, mutation)
    if active_debt:
        status = 500 if mutation == "active-conflict-becomes-500" else 409
        events.append("reject-active-revocation-debt")
        yield "finish direct invitation while revocation debt is active", replace(
            state, terminal=True, status=status, inserted_rows=inserted, committed=committed,
            target_lookups=lookups, lock_count=locks, active_check=active_check,
            active_check_before_insert=active_before_insert, permission_role=permission_role,
            events=tuple(events),
        )
        return

    if inserted == 0:
        insert()
    if mutation == "lock-after-write":
        events.append("mutation-lock-after-write")
        lock()
    status = 200
    events.append("return-created-permission")
    yield "finish direct invitation inside the owner-transition critical section", replace(
        state, terminal=True, status=status, inserted_rows=inserted, committed=committed,
        target_lookups=lookups, lock_count=locks, active_check=active_check,
        active_check_before_insert=active_before_insert, permission_role=permission_role,
        events=tuple(events),
    )


def fmt(s: S) -> str:
    return f"direct-invite[{s.case}, status={s.status}, rows={s.inserted_rows}, locks={s.lock_count}]"


def valid_owner_invite_writes_exactly_once(s: S) -> bool:
    return not s.terminal or s.case != "owner-new-member" or (
        s.status == 200 and s.inserted_rows == 1 and s.committed and s.permission_role == "member"
    )


def active_member_revocation_blocks_reinvite(s: S) -> bool:
    return not s.terminal or s.case != "owner-active-member-debt" or (
        s.status == 409 and s.inserted_rows == 0 and not s.committed and s.active_check
    )


def active_seat_revocation_blocks_user_reinvite(s: S) -> bool:
    return not s.terminal or s.case != "owner-active-seat-debt" or (
        s.status == 409 and s.inserted_rows == 0 and not s.committed
    )


def confirmed_revocation_does_not_block_fresh_owner_invite(s: S) -> bool:
    return not s.terminal or s.case != "owner-confirmed-member-debt" or (
        s.status == 200 and s.inserted_rows == 1 and s.committed
    )


def cross_room_debt_does_not_block_local_invite(s: S) -> bool:
    return not s.terminal or s.case != "owner-cross-room-debt" or s.status == 200


def other_user_debt_does_not_block_this_invite(s: S) -> bool:
    return not s.terminal or s.case != "owner-other-user-debt" or s.status == 200


def existing_member_conflicts_without_duplicate_write(s: S) -> bool:
    return not s.terminal or s.case != "owner-existing-member" or (
        s.status == 409 and s.inserted_rows == 0 and not s.committed
    )


def ambiguous_username_never_picks_a_target(s: S) -> bool:
    return not s.terminal or s.case != "owner-ambiguous-user" or (
        s.status == 409 and s.inserted_rows == 0 and "mutation-ambiguous-username-picks-first" not in s.events
    )


def missing_user_never_gets_a_permission_row(s: S) -> bool:
    return not s.terminal or s.case != "owner-missing-user" or (
        s.status == 404 and s.inserted_rows == 0 and not s.committed
    )


def nonowner_denied_before_target_lookup_and_write(s: S) -> bool:
    return not s.terminal or s.case not in {"member-actor-active-debt", "viewer-actor", "outsider-actor"} or (
        s.status == 403 and s.target_lookups == 0 and s.inserted_rows == 0
    )


def inactive_room_denies_owner_write(s: S) -> bool:
    return not s.terminal or s.case != "owner-inactive-room" or (
        s.status == 403 and s.inserted_rows == 0 and not s.committed
    )


def invalid_role_rejected_before_handler_lock_or_write(s: S) -> bool:
    return not s.terminal or s.case != "owner-invalid-role" or (
        s.status == 422 and s.lock_count == 0 and s.inserted_rows == 0
    )


def owner_transition_lock_precedes_authorization(s: S) -> bool:
    if not s.terminal or s.case == "owner-invalid-role":
        return True
    if s.lock_count != 1:
        return False
    try:
        return s.events.index("lock-room-owner-transition") < s.events.index("require-current-owner-and-active-room")
    except ValueError:
        return False


def active_revocation_check_precedes_permission_insert(s: S) -> bool:
    if not s.terminal or s.case not in {"owner-new-member", "owner-active-member-debt", "owner-active-seat-debt"}:
        return True
    if s.case == "owner-new-member":
        return s.active_check and s.active_check_before_insert
    return s.active_check and s.inserted_rows == 0


SPECS = (
    ("a valid owner invite writes exactly one requested-role permission", valid_owner_invite_writes_exactly_once),
    ("active member revocation blocks direct reinvite with 409 and no write", active_member_revocation_blocks_reinvite),
    ("active seat revocation blocks direct user reinvite", active_seat_revocation_blocks_user_reinvite),
    ("confirmed revocation does not block a fresh owner invitation", confirmed_revocation_does_not_block_fresh_owner_invite),
    ("cross-room revocation debt does not block a local invite", cross_room_debt_does_not_block_local_invite),
    ("another user's revocation debt does not block this invite", other_user_debt_does_not_block_this_invite),
    ("an existing member conflicts without a duplicate write", existing_member_conflicts_without_duplicate_write),
    ("an ambiguous username never picks a target", ambiguous_username_never_picks_a_target),
    ("a missing user never gets a permission row", missing_user_never_gets_a_permission_row),
    ("nonowners are denied before target lookup or writes", nonowner_denied_before_target_lookup_and_write),
    ("an inactive room denies the owner write", inactive_room_denies_owner_write),
    ("an invalid role is rejected before handler locking or writes", invalid_role_rejected_before_handler_lock_or_write),
    ("the owner-transition lock precedes authorization", owner_transition_lock_precedes_authorization),
    ("the active revocation check precedes permission insertion", active_revocation_check_precedes_permission_insert),
)


def _check(name, pred, mutation="none"):
    return bfs_check(
        model=MODEL if mutation == "none" else f"{MODEL}/{mutation}",
        invariant=name,
        initial=INITIAL,
        successors=lambda s: steps(s, mutation),
        holds=pred,
    )


def run_checks(*, mutate: bool = False):
    if not mutate:
        return [(_check(n, p), fmt, "proved") for n, p in SPECS]
    variants = (
        ("duplicate-permission-insert", "mutation inserting twice duplicates direct membership", valid_owner_invite_writes_exactly_once),
        ("skip-active-revocation-check", "mutation skipping active revocation resurrects a member during removal", active_member_revocation_blocks_reinvite),
        ("member-only-active-check", "mutation ignoring seat debt lets a removed agent user straight back in", active_seat_revocation_blocks_user_reinvite),
        ("treat-confirmed-revoked-as-active", "mutation treating confirmed debt as active blocks the explicit owner re-admission path", confirmed_revocation_does_not_block_fresh_owner_invite),
        ("cross-room-debt-blocks", "mutation ignoring room scope imports foreign revocation debt", cross_room_debt_does_not_block_local_invite),
        ("other-user-debt-blocks", "mutation ignoring user scope imports another user's debt", other_user_debt_does_not_block_this_invite),
        ("skip-existing-member-check", "mutation skipping the existing-member check duplicates membership", existing_member_conflicts_without_duplicate_write),
        ("ambiguous-pick-first", "mutation choosing the first ambiguous username invites the wrong account", ambiguous_username_never_picks_a_target),
        ("missing-user-insert", "mutation inserting for a missing target fabricates a dangling permission", missing_user_never_gets_a_permission_row),
        ("write-on-authorization-failure", "mutation writing after authorization failure crosses the owner boundary", nonowner_denied_before_target_lookup_and_write),
        ("skip-owner-authorization", "mutation skipping owner authorization lets nonowners write membership", nonowner_denied_before_target_lookup_and_write),
        ("accept-invalid-role", "mutation accepting an invalid role breaks the bounded role schema", invalid_role_rejected_before_handler_lock_or_write),
        ("skip-owner-transition-lock", "mutation skipping the owner-transition lock reopens concurrent membership races", owner_transition_lock_precedes_authorization),
        ("lock-after-authorization", "mutation locking after authorization validates stale owner state", owner_transition_lock_precedes_authorization),
        ("lock-after-write", "mutation locking after the write serializes nothing", owner_transition_lock_precedes_authorization),
        ("insert-before-active-check", "mutation inserting before the revocation check makes the block too late", active_revocation_check_precedes_permission_insert),
        ("active-conflict-becomes-500", "mutation converting active-debt conflict to 500 hides a deterministic client boundary", active_member_revocation_blocks_reinvite),
    )
    return [(_check(inv, pred, mutation), fmt, "counterexample") for mutation, inv, pred in variants]
