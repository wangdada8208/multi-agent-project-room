"""Model 60 — Wave 112B agent-binding invitation issuance lock boundary.

Grounding: ``backend/app/api/agent_bindings.py::issue_invitation`` re-reads the
human owner, rate-limits attempts, then serializes the ten-minute invitation
count under the owner row.  PostgreSQL uses ``SELECT User.id ... WHERE
user_type='human' ... FOR UPDATE``; SQLite keeps the historical self-update
fence.  Cap and target failures roll back without inserting.  Invitations
store a salted digest, expire in ten minutes, and responses are ``no-store``.
The concurrent machine checks two workers starting at count nine.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable

from modelcheck import bfs_check

MODEL = "wave112b-agent-invite-owner-row-lock-count-cap-storage-boundary"
CAP = 10

# case -> (dialect, owner shape, existing count, target shape)
CASES = {
    "pg-open-notarget": ("postgres", "human", 0, "none"),
    "pg-count9-valid-target": ("postgres", "human", 9, "valid-agent"),
    "pg-count10": ("postgres", "human", 10, "none"),
    "sqlite-open": ("sqlite", "human", 0, "none"),
    "owner-agent": ("postgres", "agent", 0, "none"),
    "owner-missing": ("postgres", "missing", 0, "none"),
    "target-missing": ("postgres", "human", 0, "missing"),
    "target-nonagent": ("postgres", "human", 0, "nonagent"),
    "target-ambiguous": ("postgres", "human", 0, "ambiguous"),
    "owner-disappears-after-precheck": ("postgres", "vanish", 0, "none"),
}


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    status: int = 0
    lock_method: str = ""
    dead_update_used: bool = False
    lock_count: int = 0
    count_read: bool = False
    count_value: int = 0
    invite_inserts: int = 0
    rollback: bool = False
    committed: bool = False
    stored_raw_code: bool = False
    stored_hash_salt: bool = False
    expires_minutes: int = 0
    cache_control: str = ""
    events: tuple[str, ...] = ()
    # concurrent fields
    invite_count: int = 9
    a_phase: str = "idle"
    b_phase: str = "idle"
    a_observed_count: int = -1
    b_observed_count: int = -1
    a_status: int = 0
    b_status: int = 0
    lock_holders: tuple[str, ...] = ()


def _initial(case: str) -> S:
    if case == "concurrent-count9":
        return S(case)
    return S(case)


INITIAL = tuple(_initial(case) for case in tuple(CASES) + ("concurrent-count9",))


def _simple_steps(state: S, mutation: str) -> Iterable[tuple[str, S]]:
    dialect, owner, count, target = CASES[state.case]
    events: list[str] = ["fresh-human-owner-precheck", "in-memory-attempt-limit"]
    lock_method = ""
    dead_update = False
    lock_count = 0
    count_read = False
    invite_inserts = 0
    rollback = False
    committed = False
    status = 201
    stored_raw = False
    stored_hash_salt = False
    expires = 10
    cache = "no-store"

    if owner not in {"human", "vanish"}:
        events.append("reject-nonhuman-or-missing-owner-403")
        yield "reject a missing or nonhuman owner before invitation issuance", replace(
            state,
            terminal=True,
            status=403,
            rollback=True,
            events=tuple(events),
        )
        return

    def lock() -> None:
        nonlocal lock_method, dead_update, lock_count
        lock_count = 1
        if dialect == "postgres":
            if mutation == "postgres-dead-update":
                lock_method = "dead-tuple-update"
                dead_update = True
                events.append("mutation-owner-self-update-dead-tuple")
            else:
                lock_method = "select-user-human-for-update"
                events.append("select-owner-human-row-for-update")
        else:
            if mutation == "sqlite-fence-removed":
                lock_method = "none"
                events.append("mutation-sqlite-owner-lock-removed")
            else:
                lock_method = "sqlite-self-update-fence"
                dead_update = True
                events.append("sqlite-owner-self-update-fence")

    def read_count() -> None:
        nonlocal count_read
        count_read = True
        events.append("count-invitations-inside-owner-lock")

    if owner == "vanish" and mutation != "missing-row-continues":
        lock()
        events.append("owner-row-missing-under-lock-403")
        yield "fail closed when the owner row disappears before the locked count", replace(
            state,
            terminal=True,
            status=403,
            lock_method=lock_method,
            dead_update_used=dead_update,
            lock_count=lock_count,
            rollback=True,
            events=tuple(events),
        )
        return

    if mutation == "count-before-lock":
        read_count()
        lock()
    else:
        lock()
        read_count()

    over_cap = count >= CAP
    if mutation == "count-ignore-cap":
        over_cap = False
    if over_cap:
        rollback = True
        status = 429
        events.extend(("cap-hit-rollback", "reject-429-too-many-invitations"))
        yield "roll back invitation issuance at the ten invite cap", replace(
            state,
            terminal=True,
            status=status,
            lock_method=lock_method,
            dead_update_used=dead_update,
            lock_count=lock_count,
            count_read=count_read,
            count_value=count,
            rollback=rollback,
            events=tuple(events),
        )
        return

    target_ok = target in {"none", "valid-agent"}
    if mutation == "target-validation-skipped":
        target_ok = True
    if not target_ok:
        rollback = True
        status = 403
        events.extend(("target-unavailable-rollback", "reject-403-target-unavailable"))
        yield "roll back invitation issuance for an unavailable target", replace(
            state,
            terminal=True,
            status=status,
            lock_method=lock_method,
            dead_update_used=dead_update,
            lock_count=lock_count,
            count_read=count_read,
            count_value=count,
            rollback=rollback,
            events=tuple(events),
        )
        return

    stored_raw = mutation == "raw-token-stored"
    stored_hash_salt = not stored_raw
    if mutation == "expiry-over10":
        expires = 60
    if mutation == "cache-store":
        cache = "max-age=600"
    invite_inserts = 1
    committed = True
    events.extend(("insert-invite-salted-hash", "commit-invite", "response-cache-control-no-store"))
    yield "issue one invitation inside the serialized owner-count boundary", replace(
        state,
        terminal=True,
        status=201,
        lock_method=lock_method,
        dead_update_used=dead_update,
        lock_count=lock_count,
        count_read=count_read,
        count_value=count,
        invite_inserts=invite_inserts,
        rollback=rollback,
        committed=committed,
        stored_raw_code=stored_raw,
        stored_hash_salt=stored_hash_salt,
        expires_minutes=expires,
        cache_control=cache,
        events=tuple(events),
    )


def _replace_actor(state: S, actor: str, **values) -> S:
    prefix = "a_" if actor == "a" else "b_"
    return replace(state, **{prefix + key: value for key, value in values.items()})


def _concurrent_steps(state: S, mutation: str) -> Iterable[tuple[str, S]]:
    no_lock = mutation == "no-lock"
    for actor in ("a", "b"):
        phase = state.a_phase if actor == "a" else state.b_phase
        if phase == "idle":
            if not no_lock and state.lock_holders:
                continue
            observed = state.invite_count
            holders = state.lock_holders if no_lock else (actor,)
            if no_lock:
                holders = tuple(sorted(state.lock_holders + (actor,)))
            nxt = _replace_actor(state, actor, phase="locked", observed_count=observed)
            nxt = replace(
                nxt,
                lock_count=state.lock_count + 1,
                count_read=True,
                lock_holders=holders,
                lock_method="select-user-human-for-update" if not no_lock else "missing-lock",
                events=state.events + (f"{actor}-owner-lock-and-count",),
            )
            yield f"{actor}: lock the owner row and read the count", nxt
            continue
        if phase == "locked":
            observed = state.a_observed_count if actor == "a" else state.b_observed_count
            success = observed < CAP
            inserts = state.invite_inserts + (1 if success else 0)
            count = state.invite_count + (1 if success else 0)
            status = 201 if success else 429
            other = "b" if actor == "a" else "a"
            other_phase = state.b_phase if other == "b" else state.a_phase
            holders = tuple(x for x in state.lock_holders if x != actor)
            nxt = _replace_actor(state, actor, phase="done", status=status)
            nxt = replace(
                nxt,
                terminal=other_phase == "done",
                invite_count=count,
                invite_inserts=inserts,
                committed=state.committed or success,
                rollback=state.rollback or not success,
                lock_holders=holders,
                events=state.events + ((f"{actor}-insert-commit-201",) if success else (f"{actor}-rollback-429",)),
            )
            yield f"{actor}: finish one invitation issuance attempt", nxt


def steps(state: S, mutation: str) -> Iterable[tuple[str, S]]:
    if state.terminal:
        return
    if state.case == "concurrent-count9":
        yield from _concurrent_steps(state, mutation)
        return
    yield from _simple_steps(state, mutation)


def fmt(s: S) -> str:
    if s.case == "concurrent-count9":
        return f"invite[concurrent, a={s.a_status}, b={s.b_status}, count={s.invite_count}, inserts={s.invite_inserts}]"
    return f"invite[{s.case}, status={s.status}, method={s.lock_method or '-'}, inserts={s.invite_inserts}]"


def postgres_owner_lock_is_select_for_update_not_dead_update(s: S) -> bool:
    if not s.terminal or s.case not in {"pg-open-notarget", "pg-count9-valid-target", "pg-count10", "target-missing", "target-nonagent", "target-ambiguous"}:
        return True
    return s.lock_method == "select-user-human-for-update" and not s.dead_update_used


def sqlite_owner_lock_keeps_self_update_fence(s: S) -> bool:
    if not s.terminal or s.case != "sqlite-open":
        return True
    return s.lock_method == "sqlite-self-update-fence"


def owner_lock_precedes_invitation_count(s: S) -> bool:
    if not s.terminal or not s.count_read or s.case == "concurrent-count9":
        return True
    lock_events = ("select-owner-human-row-for-update", "sqlite-owner-self-update-fence")
    try:
        count_index = s.events.index("count-invitations-inside-owner-lock")
    except ValueError:
        return True
    return any(event in s.events[:count_index] for event in lock_events)


def ten_or_more_existing_invitations_roll_back_with_429(s: S) -> bool:
    if not s.terminal or s.case != "pg-count10":
        return True
    return s.status == 429 and s.rollback and s.invite_inserts == 0 and not s.committed


def missing_or_nonhuman_owner_never_issues(s: S) -> bool:
    if not s.terminal or s.case not in {"owner-agent", "owner-missing", "owner-disappears-after-precheck"}:
        return True
    if s.case == "owner-disappears-after-precheck":
        return s.status == 403 and s.invite_inserts == 0 and s.rollback
    return s.status == 403 and s.invite_inserts == 0 and s.lock_count == 0


def unavailable_or_ambiguous_targets_roll_back_without_invite(s: S) -> bool:
    if not s.terminal or s.case not in {"target-missing", "target-nonagent", "target-ambiguous"}:
        return True
    return s.status == 403 and s.rollback and s.invite_inserts == 0


def successful_invite_stores_salted_hash_not_raw_code(s: S) -> bool:
    if not s.terminal or s.status != 201 or s.case == "concurrent-count9":
        return True
    return s.stored_hash_salt and not s.stored_raw_code


def successful_invite_expires_in_ten_minutes_and_is_no_store(s: S) -> bool:
    if not s.terminal or s.status != 201 or s.case == "concurrent-count9":
        return True
    return s.expires_minutes == 10 and s.cache_control == "no-store"


def concurrent_count9_admits_exactly_one_invite(s: S) -> bool:
    if not s.terminal or s.case != "concurrent-count9":
        return True
    return sorted((s.a_status, s.b_status)) == [201, 429] and s.invite_inserts == 1 and s.invite_count == CAP


def failed_issuance_rolls_back_without_partial_insert(s: S) -> bool:
    if not s.terminal or s.status not in {403, 429}:
        return True
    return s.rollback and s.invite_inserts == 0


def count_is_read_inside_every_postgres_lock(s: S) -> bool:
    if not s.terminal or not s.case.startswith("pg-") or s.status == 403 and s.case.startswith("owner"):
        return True
    return s.count_read and s.lock_count == 1


SPECS = (
    ("PostgreSQL owner lock is SELECT FOR UPDATE not a dead update", postgres_owner_lock_is_select_for_update_not_dead_update),
    ("SQLite owner lock keeps the self update fence", sqlite_owner_lock_keeps_self_update_fence),
    ("the owner lock precedes invitation counting", owner_lock_precedes_invitation_count),
    ("ten or more existing invitations roll back with 429", ten_or_more_existing_invitations_roll_back_with_429),
    ("a missing or nonhuman owner never issues", missing_or_nonhuman_owner_never_issues),
    ("unavailable or ambiguous targets roll back without an invite", unavailable_or_ambiguous_targets_roll_back_without_invite),
    ("a successful invite stores a salted hash not raw code", successful_invite_stores_salted_hash_not_raw_code),
    ("a successful invite expires in ten minutes and is no-store", successful_invite_expires_in_ten_minutes_and_is_no_store),
    ("concurrent count-nine issuance admits exactly one invite", concurrent_count9_admits_exactly_one_invite),
    ("failed issuance rolls back without a partial insert", failed_issuance_rolls_back_without_partial_insert),
    ("the count is read inside every PostgreSQL owner lock", count_is_read_inside_every_postgres_lock),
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
        ("postgres-dead-update", "mutation replacing the owner row lock with a self update recreates dead tuples", postgres_owner_lock_is_select_for_update_not_dead_update),
        ("sqlite-fence-removed", "mutation removing the SQLite owner fence leaves count checks unserialized", sqlite_owner_lock_keeps_self_update_fence),
        ("count-before-lock", "mutation counting before locking reopens the issuance race", owner_lock_precedes_invitation_count),
        ("count-ignore-cap", "mutation ignoring the ten invite cap exceeds the owner budget", ten_or_more_existing_invitations_roll_back_with_429),
        ("missing-row-continues", "mutation continuing when the owner lock finds no row issues after ownership vanished", missing_or_nonhuman_owner_never_issues),
        ("target-validation-skipped", "mutation skipping target validation issues invitations to unavailable agents", unavailable_or_ambiguous_targets_roll_back_without_invite),
        ("raw-token-stored", "mutation storing raw invitation codes defeats the salted digest boundary", successful_invite_stores_salted_hash_not_raw_code),
        ("cache-store", "mutation allowing invite responses to cache extends secret lifetime", successful_invite_expires_in_ten_minutes_and_is_no_store),
        ("no-lock", "mutation removing the owner lock lets two count-nine workers both insert", concurrent_count9_admits_exactly_one_invite),
        ("expiry-over10", "mutation extending expiry beyond ten minutes widens the invitation window", successful_invite_expires_in_ten_minutes_and_is_no_store),
    )
    return [(_check(inv, pred, mutation), fmt, "counterexample") for mutation, inv, pred in variants]
