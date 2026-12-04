"""Model 20 — composite home-room cursors under bounded concurrent writes.

Grounding (real code, Wave 65C review head):

- ``room_page_after`` decodes ``(created_at, room_id)`` and applies the strict
  composite successor predicate ``created_at < cursor_created OR
  (created_at = cursor_created AND room_id > cursor_room_id)``:
  backend/app/api/rooms.py.
- ``home_summary`` uses the same total order ``ORDER BY created_at DESC,
  room.id`` for the window and page rows, reads ``ROOM_PAGE_SIZE + 1`` as a
  lookahead, and derives ``next_cursor`` only from the last returned row:
  backend/app/api/home_summary.py.
- A page query sees one committed database snapshot.  Committed creates,
  archive/deactivation, permission revocation, renames, and approval decisions
  therefore interleave with reads as atomic write transitions; uncommitted
  intermediate states are invisible to the reader.  Visibility means an active
  room plus a current owner/member/viewer permission row.  The
  ``uq_room_user`` constraint makes that permission row unique for one user and
  room, so the composite room order cannot collapse into duplicate rows.

Finite scope: five initially visible rooms whose timestamps tie across a page
boundary, page size two, at most two committed creates, one archive, one
permission revoke, one rename, one approval decision, and at most five reads.
Two creates are enough to cover both a newer row before the cursor and a tied
row after it.  One hide of each visibility class is enough because archive and
permission revoke have the same read-path effect: the row is no longer visible.
A created row that commits before the first read is part of the pre-pagination
stable set; a row created after that read is not owed by this session.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from itertools import permutations, product
from typing import Iterable, Literal

from modelcheck import bfs_check

Mutation = Literal["none", "inclusive-cursor", "timestamp-only-cursor", "no-tie-breaker"]
PAGE_SIZE = 2
MAX_PAGES = 5
WRITE_ACTIONS = (
    "create-high",
    "create-tie",
    "archive-d",
    "revoke-e",
    "rename-c",
    "approve-a",
)


@dataclass(frozen=True)
class CursorRoom:
    ident: str
    tick: int
    visible: bool
    stable: bool

    def order_key(self) -> tuple[int, str]:
        # SQL ORDER BY created_at DESC, id ASC, represented as one ascending key.
        return (-self.tick, self.ident)


@dataclass(frozen=True)
class HomeCursorState:
    rooms: tuple[CursorRoom, ...]
    writes_done: frozenset[str]
    cursor: tuple[int, str] | None  # (created tick, room id), not the transformed key
    emitted: tuple[str, ...]
    pages: int
    started: bool
    done: bool


INITIAL = HomeCursorState(
    rooms=(
        CursorRoom("room-a", 10, True, True),
        CursorRoom("room-b", 9, True, True),
        CursorRoom("room-c", 9, True, True),
        CursorRoom("room-d", 8, True, True),
        CursorRoom("room-e", 8, True, True),
    ),
    writes_done=frozenset(),
    cursor=None,
    emitted=(),
    pages=0,
    started=False,
    done=False,
)


def _cursor_order_key(cursor: tuple[int, str]) -> tuple[int, str]:
    return (-cursor[0], cursor[1])


def _strictly_after_cursor(room: CursorRoom, cursor: tuple[int, str]) -> bool:
    return room.order_key() > _cursor_order_key(cursor)


def _passes_cursor(room: CursorRoom, cursor: tuple[int, str] | None, mutation: Mutation) -> bool:
    if cursor is None:
        return True
    if mutation == "inclusive-cursor":
        return room.order_key() >= _cursor_order_key(cursor)
    if mutation == "timestamp-only-cursor":
        return room.tick < cursor[0]
    return _strictly_after_cursor(room, cursor)


def _replace_room(state: HomeCursorState, ident: str, **changes) -> HomeCursorState:
    return replace(
        state,
        rooms=tuple(replace(room, **changes) if room.ident == ident else room for room in state.rooms),
    )


def _apply_write(state: HomeCursorState, write: str) -> HomeCursorState:
    writes_done = state.writes_done | {write}
    if write == "create-high":
        room = CursorRoom("room-f", 11, True, not state.started)
        return replace(state, rooms=state.rooms + (room,), writes_done=writes_done)
    if write == "create-tie":
        # room-bb sorts inside the initial timestamp-9 tie, immediately after room-b.
        room = CursorRoom("room-bb", 9, True, not state.started)
        return replace(state, rooms=state.rooms + (room,), writes_done=writes_done)
    if write == "archive-d":
        return _replace_room(
            replace(state, writes_done=writes_done),
            "room-d",
            visible=False,
            stable=False,
        )
    if write == "revoke-e":
        return _replace_room(
            replace(state, writes_done=writes_done),
            "room-e",
            visible=False,
            stable=False,
        )
    if write in {"rename-c", "approve-a"}:
        return replace(state, writes_done=writes_done)
    raise AssertionError(f"unknown write {write}")


def _tie_orders(rows: tuple[CursorRoom, ...]) -> tuple[tuple[CursorRoom, ...], ...]:
    """Every SQL tie order when ORDER BY omits the id tie-breaker."""
    ticks = sorted({room.tick for room in rows}, reverse=True)
    per_tick = []
    for tick in ticks:
        group = tuple(room for room in rows if room.tick == tick)
        per_tick.append(tuple(permutations(group)))
    return tuple(
        tuple(room for group in combo for room in group)
        for combo in product(*per_tick)
    )


def _read_orders(rows: tuple[CursorRoom, ...], mutation: Mutation) -> tuple[tuple[CursorRoom, ...], ...]:
    if mutation == "no-tie-breaker":
        return _tie_orders(rows)
    return (tuple(sorted(rows, key=CursorRoom.order_key)),)


def cursor_steps(state: HomeCursorState, mutation: Mutation) -> Iterable[tuple[str, HomeCursorState]]:
    for write in WRITE_ACTIONS:
        if write not in state.writes_done:
            yield f"concurrent write commits: {write}", _apply_write(state, write)

    if state.done or state.pages >= MAX_PAGES:
        return

    visible_rows = tuple(room for room in state.rooms if room.visible)
    for ordering in _read_orders(visible_rows, mutation):
        visible_after_cursor = tuple(
            room for room in ordering
            if _passes_cursor(room, state.cursor, mutation)
        )
        page = visible_after_cursor[:PAGE_SIZE]
        has_more = len(visible_after_cursor) > PAGE_SIZE
        next_cursor = (
            (page[-1].tick, page[-1].ident)
            if page and has_more
            else state.cursor
        )
        page_text = ",".join(room.ident for room in page) or "empty"
        ordering_note = ""
        if mutation == "no-tie-breaker":
            ordering_note = " using one database-chosen tie order " + "/".join(room.ident for room in ordering)
        yield (
            f"home-summary reads page {page_text}{ordering_note}; has_more={has_more}",
            replace(
                state,
                cursor=next_cursor,
                emitted=state.emitted + tuple(room.ident for room in page),
                pages=state.pages + 1,
                started=True,
                done=not has_more,
            ),
        )


def pagination_has_no_duplicate_room_ids(state: HomeCursorState) -> bool:
    return len(state.emitted) == len(set(state.emitted))


def pagination_stream_follows_the_composite_order(state: HomeCursorState) -> bool:
    rooms_by_id = {room.ident: room for room in state.rooms}
    keys = [rooms_by_id[ident].order_key() for ident in state.emitted]
    return all(left < right for left, right in zip(keys, keys[1:]))


def completed_pagination_covers_every_stable_preexisting_room(state: HomeCursorState) -> bool:
    if not state.done:
        return True
    owed = {room.ident for room in state.rooms if room.stable}
    return owed <= set(state.emitted)


def fmt_state(state: HomeCursorState) -> str:
    rooms = ",".join(
        f"{room.ident}:t{room.tick}:{'visible' if room.visible else 'hidden'}:"
        f"{'stable' if room.stable else 'unstable'}"
        for room in state.rooms
    )
    cursor = "none" if state.cursor is None else f"{state.cursor[0]}/{state.cursor[1]}"
    return (
        f"rooms={rooms}, writes={','.join(sorted(state.writes_done)) or 'none'}, "
        f"cursor={cursor}, emitted={','.join(state.emitted) or 'none'}, "
        f"pages={state.pages}, started={state.started}, done={state.done}"
    )


def _check(model: str, invariant: str, mutation: Mutation, predicate):
    return bfs_check(
        model=model,
        invariant=invariant,
        initial=(INITIAL,),
        successors=lambda state: cursor_steps(state, mutation),
        holds=predicate,
    )


def run_checks(*, mutate: bool = False):
    specs = (
        (
            "home-cursor-no-duplicates",
            "composite cursor pagination never emits the same room id twice",
            pagination_has_no_duplicate_room_ids,
        ),
        (
            "home-cursor-composite-order",
            "emitted rooms strictly follow the ORDER BY created_at DESC, room.id sequence",
            pagination_stream_follows_the_composite_order,
        ),
        (
            "home-cursor-stable-coverage",
            "a completed pagination session omits zero rooms that existed visibly before it and stayed visible",
            completed_pagination_covers_every_stable_preexisting_room,
        ),
    )
    if not mutate:
        return [(
            _check(model, invariant, "none", predicate),
            fmt_state,
            "proved",
        ) for model, invariant, predicate in specs]

    predicates = dict((model, predicate) for model, _invariant, predicate in specs)
    variants = (
        (
            "home-cursor-no-duplicates/inclusive-cursor",
            "mutation using an inclusive cursor comparison duplicates the page boundary room",
            "inclusive-cursor",
            predicates["home-cursor-no-duplicates"],
        ),
        (
            "home-cursor-stable-coverage/timestamp-only-cursor",
            "mutation comparing only created_at skips tied rooms after the cursor",
            "timestamp-only-cursor",
            predicates["home-cursor-stable-coverage"],
        ),
        (
            "home-cursor-stable-coverage/no-tie-breaker",
            "mutation omitting the id tie-breaker can order ties inconsistently with the cursor and lose a stable room",
            "no-tie-breaker",
            predicates["home-cursor-stable-coverage"],
        ),
    )
    return [(
        _check(model, invariant, mutation, predicate),
        fmt_state,
        "counterexample",
    ) for model, invariant, mutation, predicate in variants]
