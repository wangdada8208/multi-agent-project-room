"""Model 13 — removed-member revocation across batched read paths and O(1) query shape.

Grounding (real code, commit 7fabb53):

- Human member removal deletes the ``RoomPermission`` row in the Hub.  Seat
  removal is separate and uses ``AgentSeat.removed_at``:
  backend/app/api/permissions.py:149-200.
- ``home-summary`` starts from the caller's current permission row, excludes
  removed seats from live work-state references, restricts work states to
  owner/member rooms, and restricts pending redemptions to owner rooms:
  backend/app/api/home_summary.py:175-195, 281-321 and 321-343.
- ``GET /api/v1/rooms/{id}/workstreams`` requires owner/member access and its
  seat join contains ``AgentSeat.removed_at.is_(None)``:
  backend/app/activity/workstream.py:872-939.
- Room bootstrap rejects a missing permission row, returns work states only
  for owner/member, projects a removed seat as idle, and queries pending
  redemptions only for owners:
  backend/app/api/room_bootstrap.py:186-218, 297-308 and 341-370.
- Global approvals uses the same current-permission boundary:
  backend/app/api/invites.py:1035-1065.
- Constant-shape SQL is ratified by backend/tests/test_wave46b_global_approvals_sql.py:196-234,
  backend/tests/test_home_summary_work_states_properties.py:676-703,
  backend/tests/test_room_bootstrap_properties.py:566-605, and
  backend/tests/test_activity_workstream.py:308-321.

Finite scope: one room, one caller in each owner/member/viewer role, one seat
with one live heartbeat fact, and one pending redemption.  Presence is the
worst case for leakage; absence only makes the boundary easier.  Removed seat
metadata may still be listed as a tombstone by bootstrap/home-summary, so the
modeled ghost is a *live non-idle heartbeat/work-state row*, not the existence
of historical metadata.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Literal

from modelcheck import bfs_check

VISIBLE_ROLES = ("owner", "member", "viewer")
WORK_ROLES = ("owner", "member")
Mutation = Literal["none", "stale-member", "seat-filter-missing", "fanout"]


# ---------------------------------------------------------------------------
# Cross-endpoint revocation visibility
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RevocationState:
    role: str  # unset / owner / member / viewer
    member_removed: bool
    seat_removed: bool
    room_active: bool
    heartbeat_present: bool
    redemption_pending: bool


REVOCATION_INITIAL = RevocationState(
    role="unset",
    member_removed=False,
    seat_removed=False,
    room_active=True,
    heartbeat_present=True,
    redemption_pending=True,
)


def _member_effective_active(state: RevocationState, mutation: Mutation) -> bool:
    if mutation == "stale-member":
        return True
    return not state.member_removed


def revocation_projection(state: RevocationState, mutation: Mutation = "none") -> dict[str, bool]:
    member_active = _member_effective_active(state, mutation)
    role = state.role
    room_visible = member_active and state.room_active and role in VISIBLE_ROLES
    member_work_access = room_visible and role in WORK_ROLES
    seat_live = not state.seat_removed or mutation == "seat-filter-missing"
    live_heartbeat = state.heartbeat_present and seat_live

    return {
        "home_room": room_visible,
        "home_heartbeat": member_work_access and live_heartbeat,
        "home_redemption": room_visible and role == "owner" and state.redemption_pending,
        "workstream_access": member_work_access,
        "workstream_heartbeat": member_work_access and live_heartbeat,
        "bootstrap_access": room_visible,
        "bootstrap_heartbeat": member_work_access and live_heartbeat,
        "bootstrap_redemption": room_visible and role == "owner" and state.redemption_pending,
        "approvals_room": room_visible,
        "approvals_redemption": room_visible and role == "owner" and state.redemption_pending,
    }


def revocation_successors(state: RevocationState, *, mutation: Mutation = "none") -> Iterable[tuple[str, RevocationState]]:
    if state.role == "unset":
        for role in VISIBLE_ROLES:
            yield f"caller is an active {role}", RevocationState(
                role=role,
                member_removed=state.member_removed,
                seat_removed=state.seat_removed,
                room_active=state.room_active,
                heartbeat_present=state.heartbeat_present,
                redemption_pending=state.redemption_pending,
            )
        return
    if not state.member_removed:
        yield "owner removes the caller permission row", RevocationState(
            role=state.role,
            member_removed=True,
            seat_removed=state.seat_removed,
            room_active=state.room_active,
            heartbeat_present=state.heartbeat_present,
            redemption_pending=state.redemption_pending,
        )
    if not state.seat_removed:
        yield "owner retires the assistant seat with removed_at set", RevocationState(
            role=state.role,
            member_removed=state.member_removed,
            seat_removed=True,
            room_active=state.room_active,
            heartbeat_present=state.heartbeat_present,
            redemption_pending=state.redemption_pending,
        )
    if state.room_active:
        yield "owner archives the room", RevocationState(
            role=state.role,
            member_removed=state.member_removed,
            seat_removed=state.seat_removed,
            room_active=False,
            heartbeat_present=state.heartbeat_present,
            redemption_pending=state.redemption_pending,
        )


def removed_member_has_zero_cross_endpoint_visibility(state: RevocationState, mutation: Mutation = "none") -> bool:
    if not state.member_removed:
        return True
    projection = revocation_projection(state, mutation)
    return not any(projection.values())


def removed_seat_has_no_live_heartbeat(state: RevocationState, mutation: Mutation = "none") -> bool:
    if not state.seat_removed:
        return True
    projection = revocation_projection(state, mutation)
    return not (
        projection["home_heartbeat"]
        or projection["workstream_heartbeat"]
        or projection["bootstrap_heartbeat"]
    )


def pending_redemptions_stay_owner_only_across_read_paths(state: RevocationState, mutation: Mutation = "none") -> bool:
    projection = revocation_projection(state, mutation)
    if state.role == "owner" and not state.member_removed:
        return True
    return not (
        projection["home_redemption"]
        or projection["bootstrap_redemption"]
        or projection["approvals_redemption"]
    )


def fmt_revocation(state: RevocationState, mutation: Mutation = "none") -> str:
    projection = revocation_projection(state, mutation)
    visible = ",".join(name for name, value in sorted(projection.items()) if value) or "none"
    return (
        f"role={state.role}, memberRemoved={state.member_removed}, seatRemoved={state.seat_removed}, "
        f"roomActive={state.room_active}, heartbeat={state.heartbeat_present}, "
        f"redemptionPending={state.redemption_pending}, visible={visible}"
    )


# ---------------------------------------------------------------------------
# Constant-query shape across room counts
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class QueryShapeState:
    phase: str  # choose-rooms / choose-endpoint / projected
    room_count: int
    endpoint: str
    query_count: int


QUERY_INITIAL = QueryShapeState("choose-rooms", 0, "unset", 0)
ENDPOINTS = ("approvals", "home-summary", "room-bootstrap", "workstreams")
REAL_QUERY_COUNT = {
    "approvals": 3,
    "home-summary": 4,
    "room-bootstrap": 4,
    "workstreams": 3,
}
CONSTANT_QUERY_BOUND = 4


def query_successors(state: QueryShapeState, *, mutation: Mutation = "none") -> Iterable[tuple[str, QueryShapeState]]:
    if state.phase == "choose-rooms":
        for count in (1, 2, 4, 8, 12, 25):
            yield f"caller has {count} visible rooms or seats in the scale fixture", QueryShapeState(
                "choose-endpoint", count, state.endpoint, state.query_count,
            )
        return
    if state.phase == "choose-endpoint":
        for endpoint in ENDPOINTS:
            if mutation == "fanout":
                query_count = 3 + state.room_count
                action = f"mutation: {endpoint} fans out one extra SQL query per room"
            else:
                query_count = REAL_QUERY_COUNT[endpoint]
                action = f"{endpoint} uses its batched constant-shape SQL plan"
            yield action, QueryShapeState("projected", state.room_count, endpoint, query_count)


def aggregate_queries_stay_constant_under_scale(state: QueryShapeState, mutation: Mutation = "none") -> bool:
    if state.phase != "projected":
        return True
    return state.query_count <= CONSTANT_QUERY_BOUND


def fmt_query(state: QueryShapeState) -> str:
    return (
        f"phase={state.phase}, roomCount={state.room_count}, endpoint={state.endpoint}, "
        f"queryCount={state.query_count}, bound={CONSTANT_QUERY_BOUND}"
    )


def _check(model: str, invariant: str, initial, successors, predicate):
    return bfs_check(
        model=model,
        invariant=invariant,
        initial=(initial,),
        successors=successors,
        holds=predicate,
    )


def run_checks(*, mutate: bool = False):
    if not mutate:
        revocation_specs = [
            (
                "removed-member-zero-cross-endpoint-visibility",
                "after permission-row removal, home-summary, workstreams, bootstrap, and approvals expose no room, heartbeat, or redemption residue",
                removed_member_has_zero_cross_endpoint_visibility,
            ),
            (
                "removed-seat-zero-live-heartbeat",
                "after AgentSeat.removed_at is set, no read path exposes a live assistant heartbeat or non-idle work state",
                removed_seat_has_no_live_heartbeat,
            ),
            (
                "cross-endpoint-owner-only-redemptions",
                "home-summary, bootstrap, and global approvals never expose pending redemptions to non-owner or removed callers",
                pending_redemptions_stay_owner_only_across_read_paths,
            ),
        ]
        checks = []
        for model, invariant, predicate in revocation_specs:
            checks.append((_check(
                model,
                invariant,
                REVOCATION_INITIAL,
                lambda s: revocation_successors(s, mutation="none"),
                predicate,
            ), lambda s: fmt_revocation(s), "proved"))
        checks.append((_check(
            "aggregate-read-query-shape-bound",
            "approvals, home-summary, bootstrap, and workstreams keep constant SQL shape as room/seat count grows",
            QUERY_INITIAL,
            lambda s: query_successors(s, mutation="none"),
            aggregate_queries_stay_constant_under_scale,
        ), fmt_query, "proved"))
        return checks

    variants = [
        (
            "stale-member",
            "removed-member-zero-cross-endpoint-visibility",
            "mutation trusting a stale permission row leaks every read path after member removal",
            REVOCATION_INITIAL,
            lambda s, mutation="stale-member": revocation_successors(s, mutation=mutation),
            lambda s, mutation="stale-member": removed_member_has_zero_cross_endpoint_visibility(s, mutation),
            lambda s, mutation="stale-member": fmt_revocation(s, mutation),
        ),
        (
            "seat-filter-missing",
            "removed-seat-zero-live-heartbeat",
            "mutation omitting the removed_at filter resurrects a ghost assistant heartbeat across endpoints",
            REVOCATION_INITIAL,
            lambda s, mutation="seat-filter-missing": revocation_successors(s, mutation=mutation),
            lambda s, mutation="seat-filter-missing": removed_seat_has_no_live_heartbeat(s, mutation),
            lambda s, mutation="seat-filter-missing": fmt_revocation(s, mutation),
        ),
        (
            "fanout",
            "aggregate-read-query-shape-bound",
            "mutation restoring per-room fanout exceeds the constant SQL bound as room count grows",
            QUERY_INITIAL,
            lambda s, mutation="fanout": query_successors(s, mutation=mutation),
            lambda s, mutation="fanout": aggregate_queries_stay_constant_under_scale(s, mutation),
            fmt_query,
        ),
    ]
    checks = []
    for _name, model, invariant, initial, successor_fn, predicate, formatter in variants:
        checks.append((_check(model, invariant, initial, successor_fn, predicate), formatter, "counterexample"))
    return checks
