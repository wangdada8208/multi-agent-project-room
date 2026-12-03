"""Model 18 — concurrent room writes and monotone message cursors.

Grounding (real code, Wave 62C review head):

- Every ORM ``Message`` insert passes through ``allocate_room_sequences``.
  For an existing room the hook executes one transactional
  ``UPDATE rooms SET message_seq = message_seq + 1 ... RETURNING`` per message.
  The row lock is held until commit or rollback, so a later same-room writer
  cannot commit a larger sequence before an earlier allocated smaller sequence;
  a rollback also rolls the counter back: backend/app/chat/models.py.
- The database enforces ``(room_id, room_seq)`` with the unique index
  ``uq_message_room_seq``.  Because the sequence component is unique, ordering
  by the tuple ``(room_seq, id)`` is total and equivalent to ordering by
  ``room_seq`` for application-written rows.
- Stable REST pagination validates ``after_seq`` against the room high water,
  filters ``Message.room_seq > after_seq``, orders by ``room_seq``, reads
  ``limit + 1`` for ``has_more``, and returns the last returned ``room_seq`` as
  ``next_cursor``: backend/app/chat/routes.py.
- ``RoomSynchronizer`` uses the same ``room_seq`` order for websocket replay
  and advances a socket cursor only after ``send_checked`` succeeds:
  backend/app/chat/room_synchronizer.py.
- The legacy ISO/offset history endpoint is explicitly a conservative overlap
  snapshot, not a commit cursor.  It is outside this model.  Explicit client
  cursor rewinds are also outside: a rewind is an intentional replay request.
  Retention is inside the model as an irreversible disclosed boundary: once a
  committed row crosses that boundary, later pagination need not return it,
  but a row already delivered before expiry is not retroactively a loss.

Finite scope: one Hub room, three concurrent one-message writers, rollback or
commit for each writer, one reader following the stable cursor with page size
one, one irreversible retention-expiry transition per committed message, and at
most five page reads.  One message per writer is enough for the
reverse-commit race; the page bound is enough to cover all three messages plus
an empty terminating read.  The model covers application ORM writes only, the
same contract stated in ``allocate_room_sequences``.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

Mutation = Literal["none", "sequence-at-start", "inclusive-cursor", "highwater-cursor"]
WRITER_NAMES = ("writer-a", "writer-b", "writer-c")
PAGE_LIMIT = 1
MAX_PAGES = 5


@dataclass(frozen=True)
class MessageRec:
    seq: int
    ident: str
    writer: str
    retained: bool = True

    def key(self) -> tuple[int, str]:
        return (self.seq, self.ident)


@dataclass(frozen=True)
class WriterState:
    name: str
    phase: str  # idle / allocated / done
    seq: int


@dataclass(frozen=True)
class MessageOrderState:
    counter: int
    issued_seq: int
    lock_holder: str
    writers: tuple[WriterState, ...]
    committed: tuple[MessageRec, ...]
    reader_cursor: int
    reader_read: tuple[MessageRec, ...]
    reader_pages: int
    reader_started: bool
    reader_has_more: bool
    reader_done: bool
    finish_snapshot: tuple[str, ...]


INITIAL = MessageOrderState(
    counter=0,
    issued_seq=0,
    lock_holder="",
    writers=tuple(WriterState(name, "idle", 0) for name in WRITER_NAMES),
    committed=(),
    reader_cursor=0,
    reader_read=(),
    reader_pages=0,
    reader_started=False,
    reader_has_more=False,
    reader_done=False,
    finish_snapshot=(),
)


def _writer_index(state: MessageOrderState, name: str) -> int:
    return next(index for index, writer in enumerate(state.writers) if writer.name == name)


def _replace_writer(state: MessageOrderState, name: str, writer: WriterState, **changes) -> MessageOrderState:
    writers = list(state.writers)
    writers[_writer_index(state, name)] = writer
    return replace(state, writers=tuple(writers), **changes)


def order_steps(state: MessageOrderState, mutation: Mutation) -> Iterable[tuple[str, MessageOrderState]]:
    for writer in state.writers:
        if writer.phase != "idle":
            continue
        if mutation == "sequence-at-start":
            seq = state.issued_seq + 1
            yield f"mutation: {writer.name} is assigned room_seq {seq} at transaction start without the room row lock", _replace_writer(
                state,
                writer.name,
                WriterState(writer.name, "allocated", seq),
                issued_seq=seq,
            )
        elif not state.lock_holder:
            seq = state.counter + 1
            yield f"{writer.name} allocates room_seq {seq} inside the transactional room row lock", _replace_writer(
                state,
                writer.name,
                WriterState(writer.name, "allocated", seq),
                issued_seq=max(state.issued_seq, seq),
                lock_holder=writer.name,
            )

    for writer in state.writers:
        if writer.phase != "allocated":
            continue
        can_commit = mutation == "sequence-at-start" or state.lock_holder == writer.name
        if can_commit:
            ident = writer.name + "-message"
            record = MessageRec(writer.seq, ident, writer.name)
            yield f"{writer.name} commits room_seq {writer.seq}; counter and message become visible atomically", _replace_writer(
                state,
                writer.name,
                WriterState(writer.name, "done", writer.seq),
                counter=max(state.counter, writer.seq),
                lock_holder="" if state.lock_holder == writer.name else state.lock_holder,
                committed=state.committed + (record,),
            )
        can_rollback = mutation == "sequence-at-start" or state.lock_holder == writer.name
        if can_rollback:
            yield f"{writer.name} rolls back; the transactional counter allocation is rolled back too", _replace_writer(
                state,
                writer.name,
                WriterState(writer.name, "done", writer.seq),
                lock_holder="" if state.lock_holder == writer.name else state.lock_holder,
            )

    for index, row in enumerate(state.committed):
        if row.retained:
            committed = list(state.committed)
            committed[index] = replace(row, retained=False)
            yield f"{row.ident} crosses the disclosed retention boundary; later pagination no longer owes it", replace(
                state,
                committed=tuple(committed),
            )

    if not state.reader_done and state.reader_pages < MAX_PAGES:
        if mutation == "inclusive-cursor":
            visible_unsorted = tuple(row for row in state.committed if row.retained and row.seq >= state.reader_cursor)
        else:
            visible_unsorted = tuple(row for row in state.committed if row.retained and row.seq > state.reader_cursor)
        visible = tuple(sorted(visible_unsorted, key=MessageRec.key))
        page = visible[:PAGE_LIMIT]
        has_more = len(visible) > PAGE_LIMIT
        if page and mutation == "highwater-cursor":
            next_cursor = state.counter
            cursor_action = f"mutation: next_cursor jumps to the room high water {state.counter}"
        elif page:
            next_cursor = page[-1].seq
            cursor_action = f"next_cursor becomes the last returned room_seq {next_cursor}"
        else:
            next_cursor = state.reader_cursor
            cursor_action = "the empty page leaves next_cursor unchanged"
        page_text = ",".join(f"{row.seq}/{row.ident}" for row in page) or "empty"
        yield (
            f"stable pagination reads page {page_text}; {cursor_action}",
            replace(
                state,
                reader_cursor=next_cursor,
                reader_read=state.reader_read + page,
                reader_pages=state.reader_pages + 1,
                reader_started=True,
                reader_has_more=has_more,
                reader_done=not has_more,
                # The final query's database snapshot is the coverage boundary.
                # Later commits belong to a later reader session, not this one.
                finish_snapshot=tuple(row.ident for row in state.committed if row.retained) if not has_more else state.finish_snapshot,
            ),
        )


def commit_order_never_overtakes_room_seq(state: MessageOrderState) -> bool:
    seqs = [row.seq for row in state.committed]
    return all(left < right for left, right in zip(seqs, seqs[1:]))


def reader_log_is_strictly_monotonic_without_duplicates(state: MessageOrderState) -> bool:
    keys = [row.key() for row in state.reader_read]
    return all(left < right for left, right in zip(keys, keys[1:]))


def finished_pagination_covers_every_message_in_its_snapshot(state: MessageOrderState) -> bool:
    if not state.reader_done:
        return True
    return set(state.finish_snapshot) <= {row.ident for row in state.reader_read}


def fmt_state(state: MessageOrderState) -> str:
    committed = ",".join(f"{row.seq}/{row.ident}" for row in state.committed) or "none"
    read = ",".join(f"{row.seq}/{row.ident}" for row in state.reader_read) or "none"
    writers = ",".join(f"{writer.name}:{writer.phase}:{writer.seq}" for writer in state.writers)
    return (
        f"counter={state.counter}, lock={state.lock_holder or 'free'}, writers={writers}, "
        f"committed={committed}, cursor={state.reader_cursor}, read={read}, "
        f"pages={state.reader_pages}, hasMore={state.reader_has_more}, done={state.reader_done}, "
        f"snapshot={','.join(state.finish_snapshot) or 'none'}"
    )


def _check(model: str, invariant: str, mutation: Mutation, predicate):
    return bfs_check(
        model=model,
        invariant=invariant,
        initial=(INITIAL,),
        successors=lambda state: order_steps(state, mutation),
        holds=predicate,
    )


def run_checks(*, mutate: bool = False):
    if not mutate:
        specs = (
            (
                "message-order-commit-causality",
                "same-room commits never overtake the transactional (room_seq, id) order",
                commit_order_never_overtakes_room_seq,
            ),
            (
                "message-order-pagination-monotone",
                "stable pagination emits a strictly monotone duplicate-free (room_seq, id) stream",
                reader_log_is_strictly_monotonic_without_duplicates,
            ),
            (
                "message-order-pagination-coverage",
                "a completed stable pagination session has zero silent loss for messages committed before its final page",
                finished_pagination_covers_every_message_in_its_snapshot,
            ),
        )
        return [(
            _check(model, invariant, "none", predicate),
            fmt_state,
            "proved",
        ) for model, invariant, predicate in specs]

    variants = (
        (
            "message-order-commit-causality/sequence-at-start",
            "mutation assigning sequence numbers at transaction start allows reverse commit order",
            "sequence-at-start",
            commit_order_never_overtakes_room_seq,
        ),
        (
            "message-order-pagination-monotone/inclusive-cursor",
            "mutation using an inclusive cursor comparison duplicates the page boundary message",
            "inclusive-cursor",
            reader_log_is_strictly_monotonic_without_duplicates,
        ),
        (
            "message-order-pagination-coverage/highwater-cursor",
            "mutation advancing next_cursor to the room high water silently skips unconsumed page rows",
            "highwater-cursor",
            finished_pagination_covers_every_message_in_its_snapshot,
        ),
        (
            "message-order-pagination-coverage/sequence-at-start",
            "mutation assigning sequence numbers at transaction start silently loses a late smaller sequence after an early reader cursor",
            "sequence-at-start",
            finished_pagination_covers_every_message_in_its_snapshot,
        ),
    )
    return [(
        _check(model, invariant, mutation, predicate),
        fmt_state,
        "counterexample",
    ) for model, invariant, mutation, predicate in variants]
