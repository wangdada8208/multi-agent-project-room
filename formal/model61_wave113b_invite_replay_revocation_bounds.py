"""Model 61 — Wave 113B consumed-invite replay and resurrection boundary.

Grounding: ``backend/app/api/invites_redeem.py`` re-locks and re-reads the
active room row before replaying a consumed redemption.  Rebuilding a missing
human permission is allowed only when exact member revocation history does not
exist; unlike a fresh redemption, a confirmed historical removal still bars
resurrection through the old consumed link.  Fresh redemption uses
``_ensure_member_permission`` from ``invites_support.py`` and therefore blocks
only currently ``revoking`` member/seat debt.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable

from modelcheck import bfs_check

MODEL = "wave113b-consumed-invite-replay-room-lock-revocation-history-boundary"


@dataclass(frozen=True)
class Facts:
    path: str
    actor: str
    room_active: bool
    existing_permission: bool
    history: str
    address_unbound: bool = False


CASES: dict[str, Facts] = {
    "replay-existing-permission": Facts("replay", "human", True, True, "none"),
    "replay-missing-no-history": Facts("replay", "human", True, False, "none"),
    "replay-member-revoking": Facts("replay", "human", True, False, "member-revoking"),
    "replay-member-revoked": Facts("replay", "human", True, False, "member-revoked"),
    "replay-seat-revoking": Facts("replay", "human", True, False, "seat-revoking"),
    "replay-seat-revoked": Facts("replay", "human", True, False, "seat-revoked"),
    "replay-inactive-room": Facts("replay", "human", False, False, "none"),
    "replay-agent": Facts("replay", "agent", True, False, "none"),
    "replay-existing-with-member-history": Facts("replay", "human", True, True, "member-revoked"),
    "human-prior-unbound": Facts("human-prior", "human", True, False, "none", address_unbound=True),
    "fresh-member-revoking": Facts("fresh", "human", True, False, "member-revoking"),
    "fresh-seat-revoking": Facts("fresh", "human", True, False, "seat-revoking"),
    "fresh-member-revoked": Facts("fresh", "human", True, False, "member-revoked"),
    "fresh-no-history": Facts("fresh", "human", True, False, "none"),
    "fresh-inactive-room": Facts("fresh", "human", False, False, "none"),
}


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    status: int = 0
    outcome: str = ""
    inserted_permissions: int = 0
    existing_reused: bool = False
    address_bound: bool = False
    commits: int = 0
    capacity_consumptions: int = 0
    room_locks: int = 0
    room_rechecked_active: bool = False
    member_history_checked: bool = False
    active_debt_checked: bool = False
    revocation_blocked: bool = False
    events: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASES)


def _is_active_debt(history: str) -> bool:
    return history in {"member-revoking", "seat-revoking"}


def _is_member_history(history: str) -> bool:
    return history in {"member-revoking", "member-revoked"}


def steps(state: S, mutation: str) -> Iterable[tuple[str, S]]:
    if state.terminal:
        return
    facts = CASES[state.case]
    events: list[str] = []
    status = 0
    outcome = ""
    inserted = 0
    existing_reused = False
    address_bound = False
    commits = 0
    capacity = 0
    locks = 0
    rechecked = False
    member_history_checked = False
    active_checked = False
    blocked = False

    def lock_active_room() -> bool:
        nonlocal locks, rechecked, status
        if mutation == "skip-replay-room-lock":
            events.append("mutation-replay-room-lock-skipped")
            rechecked = True
            return facts.room_active
        locks += 1
        events.append("select-active-room-for-update")
        rechecked = True
        if not facts.room_active:
            status = 404
            events.append("reject-inactive-room-before-replay-write")
            return False
        events.append("room-rechecked-active-under-lock")
        return True

    def active_check() -> bool:
        nonlocal active_checked
        active_checked = mutation != "skip-active-debt-check"
        if active_checked:
            events.append("active-room-user-revocation-check")
        active = _is_active_debt(facts.history) and active_checked
        if facts.path == "fresh" and facts.history == "member-revoked" and mutation == "fresh-treats-history-as-active":
            events.append("mutation-fresh-confirmed-history-treated-active")
            active = True
        return active

    def ensure_permission(replay: bool) -> bool:
        """Return True when a revocation boundary rejects the permission."""
        nonlocal inserted, existing_reused, member_history_checked, blocked
        if facts.existing_permission:
            existing_reused = True
            events.append("reuse-existing-permission-no-resurrection")
            if mutation == "duplicate-permission-insert":
                inserted = 1
                events.append("mutation-duplicate-permission-alongside-existing")
            return False
        if replay:
            member_history_checked = mutation != "skip-member-history-check"
            if member_history_checked:
                events.append("exact-member-revocation-history-check")
            member_history = _is_member_history(facts.history)
            if mutation == "history-use-room-user-columns" and facts.history.startswith("seat-"):
                member_history = True
                events.append("mutation-seat-history-counted-as-member-history")
            if mutation == "replay-history-only-active" and facts.history == "member-revoked":
                member_history = False
                events.append("mutation-replay-forgets-confirmed-member-history")
            if member_history and member_history_checked:
                blocked = True
                events.append("reject-consumed-replay-member-history")
                return True
        if active_check():
            blocked = True
            events.append("reject-active-revocation-before-permission")
            return True
        if mutation == "skip-permission-insert":
            events.append("mutation-no-permission-inserted")
            return False
        inserted = 2 if mutation == "duplicate-permission-insert" else 1
        events.append("insert-member-permission")
        return False

    if facts.path in {"replay", "human-prior"}:
        if mutation == "lock-after-revocation-check":
            events.append("mutation-revocation-check-before-room-lock")
            member_history_checked = True
        elif not lock_active_room():
            yield "finish consumed replay after the active-room lock rejects the room", replace(
                state, terminal=True, status=status, outcome="error", room_locks=locks,
                room_rechecked_active=rechecked, events=tuple(events),
            )
            return

        if facts.actor == "human":
            if facts.path == "human-prior" and facts.address_unbound:
                if mutation == "skip-human-address-binding":
                    events.append("mutation-human-prior-address-not-bound")
                else:
                    address_bound = True
                    events.append("bind-verified-xmtp-address-to-human-prior")
            rejected = ensure_permission(replay=True)
            if rejected:
                status = 500 if mutation == "replay-conflict-becomes-500" else 409
                yield "finish consumed replay at the revocation boundary", replace(
                    state, terminal=True, status=status, outcome="error",
                    inserted_permissions=inserted, existing_reused=existing_reused,
                    address_bound=address_bound, commits=commits, capacity_consumptions=capacity,
                    room_locks=locks, room_rechecked_active=rechecked,
                    member_history_checked=member_history_checked, active_debt_checked=active_checked,
                    revocation_blocked=blocked, events=tuple(events),
                )
                return
        else:
            events.append("agent-replay-has-no-human-permission-write")
        if mutation == "skip-replay-commit":
            events.append("mutation-consumed-replay-response-uncommitted")
        else:
            commits += 1
            events.append("commit-consumed-replay-response")
        status = 200
        outcome = "consumed"
        if mutation == "consume-capacity-on-replay":
            capacity += 1
            events.append("mutation-replay-consumes-another-invite-slot")
        yield "finish consumed invite replay without consuming new capacity", replace(
            state, terminal=True, status=status, outcome=outcome,
            inserted_permissions=inserted, existing_reused=existing_reused,
            address_bound=address_bound, commits=commits, capacity_consumptions=capacity,
            room_locks=locks, room_rechecked_active=rechecked,
            member_history_checked=member_history_checked, active_debt_checked=active_checked,
            revocation_blocked=blocked, events=tuple(events),
        )
        return

    # First successful human redemption.  Capacity consumption and permission
    # creation are one transaction; active revocation debt rejects before the
    # permission row exists, while confirmed history is not active debt here.
    capacity = 0 if mutation == "skip-capacity-consume" else 1
    events.append("consume-one-invite-capacity" if capacity else "mutation-no-capacity-consumed")
    if not facts.room_active:
        status = 404
        events.append("rollback-capacity-and-reject-inactive-room")
        yield "finish fresh redemption without an inactive-room write", replace(
            state, terminal=True, status=status, outcome="error", commits=0,
            capacity_consumptions=0, events=tuple(events),
        )
        return
    if active_check():
        status = 409
        blocked = True
        events.append("rollback-fresh-permission-for-active-revocation")
        yield "finish fresh redemption at the active revocation boundary", replace(
            state, terminal=True, status=status, outcome="error", inserted_permissions=0,
            commits=0, capacity_consumptions=0, active_debt_checked=active_checked,
            revocation_blocked=True, events=tuple(events),
        )
        return
    if mutation != "skip-permission-insert":
        inserted = 2 if mutation == "duplicate-permission-insert" else 1
        events.append("insert-member-permission")
    commits = 0 if mutation == "skip-fresh-commit" else 1
    events.append("commit-first-consumed-redemption" if commits else "mutation-first-redemption-uncommitted")
    status = 200
    outcome = "consumed"
    yield "finish first invite redemption", replace(
        state, terminal=True, status=status, outcome=outcome,
        inserted_permissions=inserted, existing_reused=existing_reused,
        address_bound=address_bound, commits=commits, capacity_consumptions=capacity,
        room_locks=locks, room_rechecked_active=rechecked,
        member_history_checked=member_history_checked, active_debt_checked=active_checked,
        revocation_blocked=blocked, events=tuple(events),
    )


def fmt(s: S) -> str:
    return (
        f"invite-replay[{s.case}, status={s.status}, rows={s.inserted_permissions}, "
        f"locks={s.room_locks}, commits={s.commits}, cap={s.capacity_consumptions}]"
    )


def replay_locks_active_room_before_revocation_or_write(s: S) -> bool:
    if not s.terminal or not s.case.startswith("replay-") or s.case == "replay-inactive-room":
        return True
    if s.room_locks != 1 or not s.room_rechecked_active:
        return False
    try:
        lock_at = s.events.index("select-active-room-for-update")
    except ValueError:
        return False
    later = [e for e in ("exact-member-revocation-history-check", "insert-member-permission") if e in s.events]
    return all(lock_at < s.events.index(e) for e in later)


def replay_inactive_room_fails_before_writes(s: S) -> bool:
    return not s.terminal or s.case != "replay-inactive-room" or (
        s.status == 404 and s.inserted_permissions == 0 and s.commits == 0 and s.room_locks == 1
    )


def missing_member_without_history_is_rebuilt_once(s: S) -> bool:
    return not s.terminal or s.case != "replay-missing-no-history" or (
        s.status == 200 and s.inserted_permissions == 1 and s.commits == 1
    )


def existing_permission_is_reused_without_duplicate(s: S) -> bool:
    return not s.terminal or s.case != "replay-existing-permission" or (
        s.status == 200 and s.existing_reused and s.inserted_permissions == 0
    )


def active_member_history_blocks_consumed_replay(s: S) -> bool:
    return not s.terminal or s.case != "replay-member-revoking" or (
        s.status == 409 and s.revocation_blocked and s.inserted_permissions == 0 and s.commits == 0
    )


def confirmed_member_history_still_blocks_consumed_replay(s: S) -> bool:
    return not s.terminal or s.case != "replay-member-revoked" or (
        s.status == 409 and s.member_history_checked and s.inserted_permissions == 0
    )


def active_seat_debt_blocks_replayed_permission_rebuild(s: S) -> bool:
    return not s.terminal or s.case != "replay-seat-revoking" or (
        s.status == 409 and s.active_debt_checked and s.inserted_permissions == 0
    )


def confirmed_seat_history_does_not_impersonate_member_history(s: S) -> bool:
    return not s.terminal or s.case != "replay-seat-revoked" or (
        s.status == 200 and s.inserted_permissions == 1
    )


def existing_permission_is_not_turned_into_resurrection(s: S) -> bool:
    return not s.terminal or s.case != "replay-existing-with-member-history" or (
        s.status == 200 and s.existing_reused and s.inserted_permissions == 0
    )


def agent_replay_never_writes_human_membership(s: S) -> bool:
    return not s.terminal or s.case != "replay-agent" or (
        s.status == 200 and s.inserted_permissions == 0 and s.commits == 1
    )


def human_prior_replay_binds_verified_address_before_commit(s: S) -> bool:
    if not s.terminal or s.case != "human-prior-unbound":
        return True
    return (
        s.status == 200 and s.address_bound and s.commits == 1
        and s.events.index("bind-verified-xmtp-address-to-human-prior") < s.events.index("commit-consumed-replay-response")
    )


def replay_never_consumes_another_invite_slot(s: S) -> bool:
    return not s.terminal or not s.case.startswith(("replay-", "human-prior")) or s.capacity_consumptions == 0


def fresh_member_revoking_blocks_first_permission(s: S) -> bool:
    return not s.terminal or s.case != "fresh-member-revoking" or (
        s.status == 409 and s.inserted_permissions == 0 and s.commits == 0
    )


def fresh_seat_revoking_blocks_first_permission(s: S) -> bool:
    return not s.terminal or s.case != "fresh-seat-revoking" or (
        s.status == 409 and s.inserted_permissions == 0 and s.commits == 0
    )


def fresh_confirmed_member_history_does_not_block_new_invite(s: S) -> bool:
    return not s.terminal or s.case != "fresh-member-revoked" or (
        s.status == 200 and s.inserted_permissions == 1 and s.commits == 1
    )


def fresh_success_consumes_capacity_and_commits_once(s: S) -> bool:
    return not s.terminal or s.case != "fresh-no-history" or (
        s.status == 200 and s.capacity_consumptions == 1 and s.inserted_permissions == 1 and s.commits == 1
    )


def replay_revocation_rejection_is_conflict_and_atomic(s: S) -> bool:
    return not s.terminal or s.case not in {"replay-member-revoking", "replay-member-revoked", "replay-seat-revoking"} or (
        s.status == 409 and s.inserted_permissions == 0 and s.commits == 0
    )


SPECS = (
    ("consumed replay locks the active room before revocation checks or writes", replay_locks_active_room_before_revocation_or_write),
    ("consumed replay in an inactive room fails before writes", replay_inactive_room_fails_before_writes),
    ("a missing member without history is rebuilt exactly once", missing_member_without_history_is_rebuilt_once),
    ("an existing permission is reused without duplication", existing_permission_is_reused_without_duplicate),
    ("active member history blocks consumed replay resurrection", active_member_history_blocks_consumed_replay),
    ("confirmed member history still blocks consumed replay resurrection", confirmed_member_history_still_blocks_consumed_replay),
    ("active seat debt blocks replayed permission rebuilding", active_seat_debt_blocks_replayed_permission_rebuild),
    ("confirmed seat history does not impersonate member history", confirmed_seat_history_does_not_impersonate_member_history),
    ("an existing permission is not turned into resurrection", existing_permission_is_not_turned_into_resurrection),
    ("agent replay never writes human membership", agent_replay_never_writes_human_membership),
    ("human-prior replay binds the verified address before commit", human_prior_replay_binds_verified_address_before_commit),
    ("replay never consumes another invite slot", replay_never_consumes_another_invite_slot),
    ("fresh redemption with active member revocation never writes the first permission", fresh_member_revoking_blocks_first_permission),
    ("fresh redemption with active seat revocation never writes the first permission", fresh_seat_revoking_blocks_first_permission),
    ("fresh redemption after confirmed member removal may use a new invite", fresh_confirmed_member_history_does_not_block_new_invite),
    ("a fresh success consumes capacity and commits exactly once", fresh_success_consumes_capacity_and_commits_once),
    ("replay revocation rejection is a conflict and atomically write-free", replay_revocation_rejection_is_conflict_and_atomic),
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
        ("skip-replay-room-lock", "mutation dropping the replay room lock reopens close-versus-revive races", replay_locks_active_room_before_revocation_or_write),
        ("lock-after-revocation-check", "mutation checking revocation before the room lock uses stale lifecycle state", replay_locks_active_room_before_revocation_or_write),
        ("skip-permission-insert", "mutation omitting the rebuild silently returns membership without permission", missing_member_without_history_is_rebuilt_once),
        ("duplicate-permission-insert", "mutation duplicating the rebuilt permission breaks replay idempotency", missing_member_without_history_is_rebuilt_once),
        ("duplicate-permission-insert", "mutation duplicating an existing replay permission breaks idempotent reuse", existing_permission_is_reused_without_duplicate),
        ("skip-member-history-check", "mutation skipping member history resurrects a removed member", confirmed_member_history_still_blocks_consumed_replay),
        ("replay-history-only-active", "mutation forgetting confirmed member history resurrects through an old consumed link", confirmed_member_history_still_blocks_consumed_replay),
        ("skip-active-debt-check", "mutation skipping active seat debt revives a removed agent seat identity", active_seat_debt_blocks_replayed_permission_rebuild),
        ("history-use-room-user-columns", "mutation treating seat history as member history blocks the wrong replay class", confirmed_seat_history_does_not_impersonate_member_history),
        ("skip-human-address-binding", "mutation skipping address binding loses the verified replay identity", human_prior_replay_binds_verified_address_before_commit),
        ("consume-capacity-on-replay", "mutation consuming capacity on replay drains multi-use invitations", replay_never_consumes_another_invite_slot),
        ("skip-replay-commit", "mutation dropping the replay commit loses durable consumed-nonce evidence", missing_member_without_history_is_rebuilt_once),
        ("skip-active-debt-check", "mutation skipping active debt lets first redemption recreate a member", fresh_member_revoking_blocks_first_permission),
        ("skip-active-debt-check", "mutation skipping active seat debt lets first redemption recreate an agent", fresh_seat_revoking_blocks_first_permission),
        ("fresh-treats-history-as-active", "mutation treating confirmed history as active blocks the explicit fresh-invite path", fresh_confirmed_member_history_does_not_block_new_invite),
        ("skip-capacity-consume", "mutation skipping capacity consumption makes fresh invites unlimited", fresh_success_consumes_capacity_and_commits_once),
        ("skip-fresh-commit", "mutation dropping the fresh commit loses the consumed redemption proof", fresh_success_consumes_capacity_and_commits_once),
        ("replay-conflict-becomes-500", "mutation turning replay revocation conflict into 500 hides the deterministic boundary", replay_revocation_rejection_is_conflict_and_atomic),
    )
    return [(_check(inv, pred, mutation), fmt, "counterexample") for mutation, inv, pred in variants]
