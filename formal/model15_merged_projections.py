"""Model 15: Wave 50A activity UNION ALL and room seat JOIN projections.

Grounded at 39dc89b in merged_activity_feed, batched_activity_summaries,
list_room_seats, _seat_view, and list_seat_peers. Each query observes one
committed snapshot. Activity rows carry field provenance instead of real text.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from itertools import product
from typing import Iterable, Literal

from modelcheck import bfs_check

Transport = Literal["xmtp", "hub"]
Branch = Literal["activity", "task_event", "approval"]
Field = Literal["message body", "task payload", "approval title"]
Feed = Literal["merged", "batched", "merged (app filter)"]
FeedMutation = Literal[
    "none", "merged-title-in-sql", "batched-title-in-sql", "task-payload", "message-body",
]

TRANSPORTS: tuple[Transport, ...] = ("xmtp", "hub")
BRANCHES: tuple[Branch, ...] = ("activity", "task_event", "approval")
FEEDS: tuple[Feed, ...] = ("merged", "batched", "merged (app filter)")


@dataclass(frozen=True)
class ActivityRow:
    room: Transport
    branch: Branch
    sql: Field | None
    wire: Field | None


@dataclass(frozen=True)
class ActivityRead:
    feed: Feed
    rows: tuple[ActivityRow, ...]


def project_activity_row(
    room: Transport, branch: Branch, feed: Feed, mutation: FeedMutation,
) -> ActivityRow:
    # Omitted UNION columns become typed NULLs. The app-filtered path only
    # selects activity rows. Approval titles have a second mask on the wire.
    if branch == "approval":
        if room == "hub":
            return ActivityRow(room, branch, "approval title", "approval title")
        if (feed, mutation) in (
            ("merged", "merged-title-in-sql"), ("batched", "batched-title-in-sql"),
        ):
            return ActivityRow(room, branch, "approval title", None)
    if branch == "task_event" and mutation == "task-payload":
        return ActivityRow(room, branch, "task payload", "task payload")
    if branch == "activity" and mutation == "message-body":
        return ActivityRow(room, branch, "message body", "message body")
    return ActivityRow(room, branch, None, None)


def activity_steps(
    state: ActivityRead | None, mutation: FeedMutation,
) -> Iterable[tuple[str, ActivityRead]]:
    if state is not None:
        return
    # Each room has a candidate for each branch and private source content.
    # SQL filtering, sorting and limiting can only remove candidate rows.
    for feed in FEEDS:
        targets = (TRANSPORTS,) if feed == "batched" else tuple((room,) for room in TRANSPORTS)
        branches = ("activity",) if feed == "merged (app filter)" else BRANCHES
        for rooms in targets:
            rows = tuple(project_activity_row(room, branch, feed, mutation)
                         for room, branch in product(rooms, branches))
            yield f"Read {feed} activity for {', '.join(rooms)}", ActivityRead(feed, rows)


def activity_is_metadata_only(state: ActivityRead | None) -> bool:
    return state is None or all(
        field is None or (row.room == "hub" and row.branch == "approval" and field == "approval title")
        for row in state.rows
        for field in (row.sql, row.wire)
    )


HumanRole = Literal["viewer", "member", "owner", "none", "unknown"]
Caller = Literal["viewer", "member", "owner", "none", "unknown", "agent with seat", "agent without seat"]
SeatEndpoint = Literal["room seats", "seat peers"]
SeatResult = Literal["denied", "empty", "live", "removed tombstone"]
SeatMutation = Literal["none", "skip-peer-removed-filter", "skip-permission-join"]

MEMBER_ROLES: tuple[HumanRole, ...] = ("viewer", "member", "owner")


@dataclass(frozen=True)
class SeatRead:
    endpoint: SeatEndpoint
    result: SeatResult


@dataclass(frozen=True)
class Seats:
    caller: Caller
    room_active: bool
    seat_present: bool
    seat_removed: bool = False
    last_read: SeatRead | None = None


def seat_steps(state: Seats, mutation: SeatMutation) -> Iterable[tuple[str, Seats]]:
    if state.last_read is not None:
        return
    if state.seat_present and not state.seat_removed:
        yield "Remove the target seat (set removed_at)", replace(state, seat_removed=True)
    if state.caller == "agent with seat":
        yield "Remove the caller's own seat", replace(state, caller="agent without seat")
    if state.caller in MEMBER_ROLES:
        yield "Revoke the caller's room permission", replace(state, caller="none")
    if state.room_active:
        yield "Archive the room", replace(state, room_active=False)

    room_seats: SeatResult = "denied"
    if state.room_active and (
        state.caller in MEMBER_ROLES
        or (mutation == "skip-permission-join" and state.caller == "none")
    ):
        if not state.seat_present:
            room_seats = "empty"
        elif state.seat_removed:
            room_seats = "removed tombstone"
        else:
            room_seats = "live"
    yield f"Read room seats -> {room_seats}", replace(state, last_read=SeatRead("room seats", room_seats))

    peers: SeatResult = "denied"
    if state.caller == "agent with seat" or (state.room_active and state.caller in MEMBER_ROLES):
        peers = "empty"
        if state.seat_present and (not state.seat_removed or mutation == "skip-peer-removed-filter"):
            peers = "live"
    yield f"Read seat peers -> {peers}", replace(state, last_read=SeatRead("seat peers", peers))


def no_ghost_seats(state: Seats) -> bool:
    return state.last_read is None or state.last_read.result != "live" or (
        state.seat_present and not state.seat_removed
    )


def unauthorized_seat_read_denied(state: Seats) -> bool:
    if state.last_read is None:
        return True
    human_member = state.room_active and state.caller in MEMBER_ROLES
    agent_peer = state.last_read.endpoint == "seat peers" and state.caller == "agent with seat"
    return human_member or agent_peer or state.last_read.result == "denied"


def format_activity(state: ActivityRead | None) -> str:
    if state is None:
        return "before query"
    return "; ".join(f"{row.room}/{row.branch}: SQL={row.sql}, response={row.wire}" for row in state.rows)


def run_checks(*, mutate: bool = False):
    checks = []
    feed_mutations = (
        "merged-title-in-sql", "batched-title-in-sql", "task-payload", "message-body",
    )
    for mutation in feed_mutations if mutate else ("none",):
        result = bfs_check(
            model="activity-union-projection" if mutation == "none" else f"activity-union-projection/{mutation}",
            invariant="activity UNION and response exclude private fields (including approval titles in XMTP)",
            initial=(None,),
            successors=lambda state: activity_steps(state, mutation),
            holds=activity_is_metadata_only,
        )
        checks.append((result, format_activity, "counterexample" if mutate else "proved"))

    callers = (*MEMBER_ROLES, "none", "unknown", "agent with seat", "agent without seat")
    initial = tuple(Seats(caller, True, present) for caller, present in product(callers, (True, False)))
    rules = (
        ("removed seats never appear as live", no_ghost_seats, ("skip-peer-removed-filter",)),
        ("unauthorized callers cannot read seats", unauthorized_seat_read_denied, ("skip-permission-join",)),
    )
    for invariant, holds, mutations in rules:
        for mutation in mutations if mutate else ("none",):
            result = bfs_check(
                model="room-seat-projection" if mutation == "none" else f"room-seat-projection/{mutation}",
                invariant=invariant,
                initial=initial,
                successors=lambda state: seat_steps(state, mutation),
                holds=holds,
            )
            checks.append((result, str, "counterexample" if mutate else "proved"))
    return checks
