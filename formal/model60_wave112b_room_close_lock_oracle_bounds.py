"""Model 60 — Wave 112B room close row-lock and existence-oracle boundary.

Grounding: ``backend/app/api/rooms.py::deactivate_room`` first reads the
candidate ``Room`` with ``populate_existing=True, with_for_update=True``, then
reads the caller's ``RoomPermission``.  Missing and foreign rooms both produce
the same 403 for non-owners.  Only after owner authorization does a missing or
inactive room become a 404.  A successful close flips ``is_active`` once and
commits.  The concurrent machine interleaves two owner close attempts to prove
the row lock admits one success and one inactive-room 404.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable

from modelcheck import bfs_check

MODEL = "wave112b-room-close-lock-before-owner-oracle-indistinguishability"

# case -> (room exists, room active, caller role, caller created row)
CASES = {
    "owner-active": (True, True, "owner", True),
    "owner-inactive": (True, False, "owner", True),
    "owner-missing": (False, False, "owner", True),
    "member-active": (True, True, "member", False),
    "viewer-active": (True, True, "viewer", False),
    "foreign-active": (True, True, "none", False),
    "foreign-missing": (False, False, "none", False),
    "created-by-without-permission": (True, True, "none", True),
}
FORBIDDEN = "只有房主可以执行此操作"
NOT_FOUND = "房间不存在或已关闭"


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    room_exists: bool = True
    room_active: bool = True
    status: int = 0
    detail: str = ""
    closed: bool = False
    close_writes: int = 0
    commits: int = 0
    lock_reads: int = 0
    permission_reads: int = 0
    events: tuple[str, ...] = ()
    # Concurrent two-owner machine fields.
    a_phase: str = "idle"
    b_phase: str = "idle"
    a_observed_active: bool = False
    b_observed_active: bool = False
    a_status: int = 0
    b_status: int = 0
    lock_holders: tuple[str, ...] = ()


def _initial(case: str) -> S:
    if case == "concurrent":
        return S(case)
    exists, active, _role, _created = CASES[case]
    return S(case, room_exists=exists, room_active=active)


INITIAL = tuple(_initial(case) for case in tuple(CASES) + ("concurrent",))


def _simple_steps(state: S, mutation: str) -> Iterable[tuple[str, S]]:
    exists0, active0, role, created = CASES[state.case]
    events: list[str] = []
    lock_reads = 0
    permission_reads = 0
    closed = False
    close_writes = 0
    commits = 0

    def lock() -> None:
        nonlocal lock_reads
        lock_reads += 1
        events.append("select-room-row-for-update-populate-existing")

    def auth() -> None:
        nonlocal permission_reads
        permission_reads += 1
        events.append("select-caller-room-permission")

    if mutation == "auth-before-lock":
        auth()
        lock()
    else:
        lock()
        auth()

    effective_role = role
    if mutation == "created-by-authorizes" and created and effective_role == "none":
        effective_role = "owner"
        events.append("mutation-created-by-authorizes-without-permission")

    if mutation == "close-before-auth":
        closed = state.room_exists and state.room_active
        close_writes += 1 if closed else 0
        events.append("mutation-close-before-authorization")

    if effective_role != "owner":
        if mutation == "missing-404-for-foreign" and not state.room_exists:
            status, detail = 404, NOT_FOUND
            events.append("mutation-foreign-missing-404")
        else:
            status = 403
            if mutation == "foreign-distinct-detail" and state.room_exists:
                detail = "room-exists-but-not-yours"
                events.append("mutation-foreign-distinct-detail")
            else:
                detail = FORBIDDEN
                events.append("uniform-owner-only-403")
        yield "deny a non-owner after the locked candidate read", replace(
            state,
            terminal=True,
            status=status,
            detail=detail,
            closed=closed,
            close_writes=close_writes,
            commits=commits,
            lock_reads=lock_reads,
            permission_reads=permission_reads,
            events=tuple(events),
        )
        return

    fresh_active = state.room_active
    if mutation == "stale-copy" and state.case == "owner-inactive":
        fresh_active = True
        events.append("mutation-stale-copy-observes-active")
    if not state.room_exists or not fresh_active:
        if mutation == "inactive-200-repeat" and state.case == "owner-inactive":
            events.append("mutation-repeat-close-200")
            closed = True
            close_writes = 1
            commits = 1
            yield "mutation: repeat close as a success", replace(
                state,
                terminal=True,
                status=200,
                detail="ok",
                closed=closed,
                close_writes=close_writes,
                commits=commits,
                lock_reads=lock_reads,
                permission_reads=permission_reads,
                events=tuple(events),
            )
            return
        events.append("authorized-owner-missing-or-inactive-404")
        yield "return 404 only after owner authorization", replace(
            state,
            terminal=True,
            status=404,
            detail=NOT_FOUND,
            closed=closed,
            close_writes=close_writes,
            commits=commits,
            lock_reads=lock_reads,
            permission_reads=permission_reads,
            events=tuple(events),
        )
        return

    closed = True
    close_writes = 1
    events.append("set-room-inactive")
    if mutation != "deny-commit":
        commits = 1
        events.append("commit-room-close")
    else:
        events.append("mutation-success-without-commit")
    yield "close the active room under the row lock and commit", replace(
        state,
        terminal=True,
        status=200,
        detail="ok",
        closed=closed,
        close_writes=close_writes,
        commits=commits,
        lock_reads=lock_reads,
        permission_reads=permission_reads,
        events=tuple(events),
    )


def _actor_fields(state: S, actor: str) -> tuple[str, bool, int]:
    return (
        state.a_phase if actor == "a" else state.b_phase,
        state.a_observed_active if actor == "a" else state.b_observed_active,
        state.a_status if actor == "a" else state.b_status,
    )


def _replace_actor(state: S, actor: str, **values) -> S:
    prefix = "a_" if actor == "a" else "b_"
    return replace(state, **{prefix + key: value for key, value in values.items()})


def _concurrent_steps(state: S, mutation: str) -> Iterable[tuple[str, S]]:
    no_lock = mutation == "no-lock"
    for actor in ("a", "b"):
        phase, observed, _status = _actor_fields(state, actor)
        if phase == "done":
            continue
        if phase == "idle":
            if not no_lock and state.lock_holders:
                continue
            if no_lock or len(state.lock_holders) < 2:
                holders = state.lock_holders if no_lock else (actor,)
                if no_lock:
                    holders = tuple(sorted(state.lock_holders + (actor,)))
                nxt = _replace_actor(
                    state,
                    actor,
                    phase="locked",
                    observed_active=state.room_active,
                )
                nxt = replace(
                    nxt,
                    lock_holders=holders,
                    lock_reads=state.lock_reads + 1,
                    events=state.events + (f"{actor}-row-lock-fresh-read",),
                )
                yield f"{actor}: acquire the room row lock and read fresh state", nxt
            continue
        if phase == "locked":
            nxt = _replace_actor(state, actor, phase="authed")
            nxt = replace(
                nxt,
                permission_reads=state.permission_reads + 1,
                events=state.events + (f"{actor}-owner-permission-authorized",),
            )
            yield f"{actor}: authorize the owner while holding the row lock", nxt
            continue
        if phase == "authed":
            success = observed
            status = 200 if success else 404
            close_writes = state.close_writes + (1 if success else 0)
            commits = state.commits + (1 if success else 0)
            nxt = _replace_actor(state, actor, phase="done", status=status)
            other = "b" if actor == "a" else "a"
            other_phase = state.b_phase if other == "b" else state.a_phase
            holders = tuple(x for x in state.lock_holders if x != actor)
            nxt = replace(
                nxt,
                terminal=other_phase == "done",
                room_active=state.room_active and not success,
                closed=state.closed or success,
                close_writes=close_writes,
                commits=commits,
                lock_holders=holders,
                events=state.events + ((f"{actor}-close-commit-200",) if success else (f"{actor}-fresh-inactive-404",)),
            )
            yield f"{actor}: finish the serialized close attempt", nxt


def steps(state: S, mutation: str) -> Iterable[tuple[str, S]]:
    if state.terminal:
        return
    if state.case == "concurrent":
        yield from _concurrent_steps(state, mutation)
        return
    yield from _simple_steps(state, mutation)


def fmt(s: S) -> str:
    if s.case == "concurrent":
        return f"close[concurrent, a={s.a_status}, b={s.b_status}, writes={s.close_writes}, commits={s.commits}]"
    return f"close[{s.case}, status={s.status}, detail={s.detail or '-'}, writes={s.close_writes}, commits={s.commits}]"


def candidate_row_lock_precedes_owner_authorization(s: S) -> bool:
    if not s.terminal or s.case == "concurrent":
        return True
    try:
        lock = s.events.index("select-room-row-for-update-populate-existing")
        perm = s.events.index("select-caller-room-permission")
    except ValueError:
        return False
    return lock < perm


def foreign_missing_and_foreign_active_share_one_403_response(s: S) -> bool:
    if not s.terminal or s.case not in {"foreign-active", "foreign-missing"}:
        return True
    return s.status == 403 and s.detail == FORBIDDEN


def denial_never_discloses_existence_through_status_or_detail(s: S) -> bool:
    if not s.terminal or s.case not in {"foreign-active", "foreign-missing"}:
        return True
    return s.status == 403 and "exists" not in s.detail and s.detail != NOT_FOUND


def non_owner_close_attempts_have_no_side_effects(s: S) -> bool:
    if not s.terminal or s.case not in {"member-active", "viewer-active", "foreign-active", "foreign-missing", "created-by-without-permission"}:
        return True
    return s.status == 403 and not s.closed and s.close_writes == 0 and s.commits == 0


def owner_missing_or_inactive_is_404_only_after_owner_auth(s: S) -> bool:
    if not s.terminal or s.case not in {"owner-missing", "owner-inactive"}:
        return True
    return s.status == 404 and s.detail == NOT_FOUND and s.permission_reads == 1 and s.close_writes == 0


def successful_close_writes_once_and_commits_once(s: S) -> bool:
    if not s.terminal or s.case != "owner-active":
        return True
    return s.status == 200 and s.close_writes == 1 and s.commits == 1 and s.closed


def created_by_never_substitutes_for_owner_permission(s: S) -> bool:
    if not s.terminal or s.case != "created-by-without-permission":
        return True
    return s.status == 403 and s.close_writes == 0


def concurrent_owner_closes_have_exactly_one_success(s: S) -> bool:
    if not s.terminal or s.case != "concurrent":
        return True
    return sorted((s.a_status, s.b_status)) == [200, 404]


def concurrent_close_commits_exactly_one_inactive_write(s: S) -> bool:
    if not s.terminal or s.case != "concurrent":
        return True
    return s.close_writes == 1 and s.commits == 1 and not s.room_active


def close_uses_fresh_locked_row_not_stale_active_copy(s: S) -> bool:
    if not s.terminal or s.case != "owner-inactive":
        return True
    return s.status == 404 and "mutation-stale-copy-observes-active" not in s.events


def denied_close_never_commits_a_partial_transition(s: S) -> bool:
    if not s.terminal or s.status not in {403, 404}:
        return True
    return s.commits == 0


SPECS = (
    ("the candidate row lock precedes owner authorization", candidate_row_lock_precedes_owner_authorization),
    ("foreign missing and foreign active rooms share one 403 response", foreign_missing_and_foreign_active_share_one_403_response),
    ("denial never discloses existence through status or detail", denial_never_discloses_existence_through_status_or_detail),
    ("non-owner close attempts have no side effects", non_owner_close_attempts_have_no_side_effects),
    ("owner missing or inactive is 404 only after owner authorization", owner_missing_or_inactive_is_404_only_after_owner_auth),
    ("a successful close writes once and commits once", successful_close_writes_once_and_commits_once),
    ("created_by never substitutes for owner permission", created_by_never_substitutes_for_owner_permission),
    ("concurrent owner closes have exactly one success", concurrent_owner_closes_have_exactly_one_success),
    ("concurrent close commits exactly one inactive write", concurrent_close_commits_exactly_one_inactive_write),
    ("close uses the fresh locked row not a stale active copy", close_uses_fresh_locked_row_not_stale_active_copy),
    ("denied close never commits a partial transition", denied_close_never_commits_a_partial_transition),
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
        ("auth-before-lock", "mutation authorizing before locking reverses the close critical section", candidate_row_lock_precedes_owner_authorization),
        ("missing-404-for-foreign", "mutation returning 404 for foreign missing rooms reopens the existence oracle", foreign_missing_and_foreign_active_share_one_403_response),
        ("foreign-distinct-detail", "mutation changing detail for existing foreign rooms discloses existence", denial_never_discloses_existence_through_status_or_detail),
        ("close-before-auth", "mutation closing before authorization gives non-owners a side effect", non_owner_close_attempts_have_no_side_effects),
        ("inactive-200-repeat", "mutation repeating close with 200 hides the inactive state", owner_missing_or_inactive_is_404_only_after_owner_auth),
        ("deny-commit", "mutation reporting success without commit loses the close transition", successful_close_writes_once_and_commits_once),
        ("created-by-authorizes", "mutation treating creator as permission bypasses owner authorization", created_by_never_substitutes_for_owner_permission),
        ("no-lock", "mutation removing the row lock lets concurrent closes both succeed", concurrent_owner_closes_have_exactly_one_success),
        ("no-lock", "mutation removing the row lock duplicates close writes", concurrent_close_commits_exactly_one_inactive_write),
        ("stale-copy", "mutation trusting a stale active copy repeats close on an inactive room", close_uses_fresh_locked_row_not_stale_active_copy),
    )
    return [(_check(inv, pred, mutation), fmt, "counterexample") for mutation, inv, pred in variants]
