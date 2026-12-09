"""Model 61 — Wave 113B revocation lookup query boundaries.

Grounding: ``backend/app/helper/service_revocation.py`` exposes two different
lookups that must not be conflated.  ``active_revocation_for_room_user`` is a
room+user+``revoking`` lookup used to block direct re-invites while removal is
still being reconciled; it deliberately sees both member and seat intents for
that user.  ``member_revocation_exists`` is an exact historical member
``target_key`` existence test used by consumed-invite replay, and it remains
true even after the intent has been confirmed ``revoked``.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable

from modelcheck import bfs_check

MODEL = "wave113b-revocation-active-and-history-query-exactness-boundary"
ROOM = "room-a"
USER = "user-1"


@dataclass(frozen=True)
class Row:
    target_key: str
    room_id: str
    user_id: str | None
    status: str
    generation: int
    target_type: str


def member_row(room: str, user: str, status: str, generation: int) -> Row:
    return Row(f"member:{room}:{user}", room, user, status, generation, "member")


CASE_ROWS: dict[str, tuple[Row, ...]] = {
    "active-single": (member_row(ROOM, USER, "revoking", 4),),
    "active-multiple-generations": (
        member_row(ROOM, USER, "revoking", 2),
        member_row(ROOM, USER, "revoking", 7),
    ),
    "only-revoked": (member_row(ROOM, USER, "revoked", 4),),
    "wrong-room": (member_row("room-b", USER, "revoking", 5),),
    "wrong-user": (member_row(ROOM, "user-2", "revoking", 5),),
    "seat-active": (Row("seat:seat-1", ROOM, USER, "revoking", 3, "seat"),),
    "member-history-revoked": (member_row(ROOM, USER, "revoked", 8),),
    "member-history-active": (member_row(ROOM, USER, "revoking", 8),),
    "malformed-key-user-columns": (Row("corrupt-key", ROOM, USER, "revoked", 9, "member"),),
    "seat-key-only": (Row("seat:seat-1", ROOM, USER, "revoked", 2, "seat"),),
    "prefix-collision": (member_row(ROOM, "user-11", "revoked", 6),),
    "cross-room-key": (member_row("room-b", USER, "revoked", 6),),
    "empty": (),
}
CASES = tuple(CASE_ROWS)


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    active_found: bool = False
    active_generation: int = 0
    active_target_key: str = ""
    active_error: bool = False
    active_result_type: str = "none"
    member_exists: bool = False
    member_result_type: str = "none"
    events: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASES)


def _active_query(rows: tuple[Row, ...], mutation: str) -> tuple[Row | None, bool, list[str]]:
    events = ["active-select-revocation-intents"]
    candidates = list(rows)
    if mutation != "active-drop-room-filter":
        candidates = [row for row in candidates if row.room_id == ROOM]
        events.append("active-filter-exact-room")
    if mutation != "active-drop-user-filter":
        candidates = [row for row in candidates if row.user_id == USER]
        events.append("active-filter-exact-user")
    if mutation != "active-drop-status-filter":
        candidates = [row for row in candidates if row.status == "revoking"]
        events.append("active-filter-status-revoking")

    if mutation in {"active-order-asc", "active-no-order"}:
        events.append("mutation-active-wrong-or-missing-generation-order")
        if mutation == "active-order-asc":
            candidates.sort(key=lambda row: row.generation)
    else:
        candidates.sort(key=lambda row: row.generation, reverse=True)
        events.append("active-order-generation-desc")

    if mutation == "active-no-limit":
        events.append("mutation-active-scalar-without-limit")
        if len(candidates) > 1:
            return None, True, events
    else:
        events.append("active-limit-1")
        candidates = candidates[:1]
    row = candidates[0] if candidates else None
    if row is not None and mutation == "active-return-bool":
        events.append("mutation-active-collapses-row-to-bool")
    events.append("active-scalar-one-or-none")
    return row, False, events


def _member_exists(rows: tuple[Row, ...], mutation: str) -> tuple[bool, str, list[str]]:
    events = ["history-select-revocation-id"]
    exact_key = f"member:{ROOM}:{USER}"
    if mutation == "history-add-active-status":
        events.append("mutation-history-requires-revoking")
        matched = any(row.target_key == exact_key and row.status == "revoking" for row in rows)
    elif mutation == "history-use-room-user-columns":
        events.append("mutation-history-uses-loose-room-user-columns")
        matched = any(row.room_id == ROOM and row.user_id == USER for row in rows)
    elif mutation == "history-prefix-match":
        events.append("mutation-history-prefix-matches-user")
        matched = any(row.target_key.startswith(f"member:{ROOM}:{USER}") for row in rows)
    elif mutation == "history-ignore-room-in-key":
        events.append("mutation-history-wildcards-room-in-key")
        matched = any(row.target_key.startswith("member:") and row.target_key.endswith(f":{USER}") for row in rows)
    else:
        events.append("history-filter-exact-member-target-key")
        matched = any(row.target_key == exact_key for row in rows)
    events.append("history-limit-1")
    result_type = "row" if mutation == "history-return-row" and matched else "bool"
    if mutation == "history-return-row":
        events.append("mutation-history-returns-row-identity")
    return matched, result_type if matched else "bool", events


def steps(state: S, mutation: str) -> Iterable[tuple[str, S]]:
    if state.terminal:
        return
    rows = CASE_ROWS[state.case]
    active, active_error, active_events = _active_query(rows, mutation)
    exists, member_type, history_events = _member_exists(rows, mutation)
    active_type = "none"
    if active is not None:
        active_type = "bool" if mutation == "active-return-bool" else "row"
    yield "evaluate both revocation lookup contracts over the same durable rows", replace(
        state,
        terminal=True,
        active_found=active is not None,
        active_generation=active.generation if active is not None else 0,
        active_target_key=active.target_key if active is not None else "",
        active_error=active_error,
        active_result_type=active_type,
        member_exists=exists,
        member_result_type=member_type,
        events=tuple(active_events + history_events),
    )


def fmt(s: S) -> str:
    return (
        f"revocation-query[{s.case}, active={s.active_target_key or '-'}@{s.active_generation}, "
        f"history={s.member_exists}, err={s.active_error}]"
    )


def matching_active_member_row_is_returned(s: S) -> bool:
    return not s.terminal or s.case != "active-single" or (
        s.active_found and s.active_generation == 4 and s.active_target_key == f"member:{ROOM}:{USER}"
    )


def highest_generation_wins_among_active_rows(s: S) -> bool:
    return not s.terminal or s.case != "active-multiple-generations" or (
        s.active_found and s.active_generation == 7 and not s.active_error
    )


def revoked_rows_are_invisible_to_active_lookup(s: S) -> bool:
    return not s.terminal or s.case != "only-revoked" or not s.active_found


def active_lookup_is_room_scoped(s: S) -> bool:
    return not s.terminal or s.case != "wrong-room" or not s.active_found


def active_lookup_is_user_scoped(s: S) -> bool:
    return not s.terminal or s.case != "wrong-user" or not s.active_found


def seat_revocation_for_same_user_is_active_reinvite_debt(s: S) -> bool:
    return not s.terminal or s.case != "seat-active" or (
        s.active_found and s.active_target_key == "seat:seat-1" and s.active_generation == 3
    )


def confirmed_member_history_still_exists(s: S) -> bool:
    return not s.terminal or s.case != "member-history-revoked" or s.member_exists


def active_member_history_exists(s: S) -> bool:
    return not s.terminal or s.case != "member-history-active" or s.member_exists


def history_requires_exact_member_target_key_not_loose_columns(s: S) -> bool:
    return not s.terminal or s.case != "malformed-key-user-columns" or not s.member_exists


def seat_history_is_not_member_history(s: S) -> bool:
    return not s.terminal or s.case != "seat-key-only" or not s.member_exists


def user_prefix_collision_does_not_create_member_history(s: S) -> bool:
    return not s.terminal or s.case != "prefix-collision" or not s.member_exists


def cross_room_member_key_does_not_count(s: S) -> bool:
    return not s.terminal or s.case != "cross-room-key" or not s.member_exists


def member_history_result_is_boolean(s: S) -> bool:
    return not s.terminal or s.case not in {"member-history-revoked", "member-history-active"} or s.member_result_type == "bool"


def active_lookup_is_limited_before_scalarization(s: S) -> bool:
    if not s.terminal or s.case != "active-multiple-generations":
        return True
    return (
        not s.active_error
        and "active-order-generation-desc" in s.events
        and s.events.index("active-order-generation-desc") < s.events.index("active-limit-1") < s.events.index("active-scalar-one-or-none")
    )


def active_lookup_returns_the_scoped_row_object(s: S) -> bool:
    return not s.terminal or s.case != "active-single" or s.active_result_type == "row"


SPECS = (
    ("a matching active member row is returned", matching_active_member_row_is_returned),
    ("the highest revocation generation wins among active rows", highest_generation_wins_among_active_rows),
    ("confirmed revoked rows are invisible to the active lookup", revoked_rows_are_invisible_to_active_lookup),
    ("the active lookup is scoped to the exact room", active_lookup_is_room_scoped),
    ("the active lookup is scoped to the exact user", active_lookup_is_user_scoped),
    ("a seat revocation for the same user is still active reinvite debt", seat_revocation_for_same_user_is_active_reinvite_debt),
    ("confirmed member history still exists", confirmed_member_history_still_exists),
    ("active member history exists", active_member_history_exists),
    ("member history requires the exact member target key rather than loose room-user columns", history_requires_exact_member_target_key_not_loose_columns),
    ("seat history is not member history", seat_history_is_not_member_history),
    ("a user-id prefix collision does not create member history", user_prefix_collision_does_not_create_member_history),
    ("a cross-room member key does not count as local history", cross_room_member_key_does_not_count),
    ("member history returns a boolean rather than leaking a row object", member_history_result_is_boolean),
    ("the active lookup orders and limits before scalarization", active_lookup_is_limited_before_scalarization),
    ("the active lookup returns the scoped row object", active_lookup_returns_the_scoped_row_object),
)

# Fifteen proofs in this module; the wave total intentionally exceeds the
# minimum rather than shaving the boundary too closely.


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
        ("active-drop-status-filter", "mutation dropping the revoking filter resurrects confirmed debt", revoked_rows_are_invisible_to_active_lookup),
        ("active-drop-room-filter", "mutation dropping the room filter imports foreign revocation debt", active_lookup_is_room_scoped),
        ("active-drop-user-filter", "mutation dropping the user filter imports another user's debt", active_lookup_is_user_scoped),
        ("active-order-asc", "mutation ordering ascending revives a superseded generation", highest_generation_wins_among_active_rows),
        ("active-no-order", "mutation omitting generation order makes the newest debt nondeterministic", highest_generation_wins_among_active_rows),
        ("active-no-limit", "mutation removing LIMIT 1 makes scalar_one_or_none ambiguous", active_lookup_is_limited_before_scalarization),
        ("history-add-active-status", "mutation requiring revoking erases confirmed member history", confirmed_member_history_still_exists),
        ("history-use-room-user-columns", "mutation using loose room-user columns fabricates member history", history_requires_exact_member_target_key_not_loose_columns),
        ("history-use-room-user-columns", "mutation using loose room-user columns conflates seat and member history", seat_history_is_not_member_history),
        ("history-prefix-match", "mutation prefix matching user ids imports another user's history", user_prefix_collision_does_not_create_member_history),
        ("history-ignore-room-in-key", "mutation wildcarding the room imports cross-room member history", cross_room_member_key_does_not_count),
        ("history-return-row", "mutation returning a row leaks persistence detail instead of a boolean", member_history_result_is_boolean),
        ("active-return-bool", "mutation collapsing the active row to a bool loses generation pinning", active_lookup_returns_the_scoped_row_object),
    )
    return [(_check(inv, pred, mutation), fmt, "counterexample") for mutation, inv, pred in variants]
