"""Model 61 — Wave 113B WebSocket room-lock/idempotency integration.

Grounding: ``backend/app/chat/ws_handler.py::persist_incoming_message`` takes
one PostgreSQL room row lock before membership authorization when
``enforce_membership`` is true, and passes ``room_lock_held=True`` into
``chat.service.save_message``.  ``save_message`` therefore must not issue a
second PostgreSQL ``SELECT ... FOR UPDATE`` for its idempotency critical
section.  Callers that do not hold the room lock still self-lock on PostgreSQL;
SQLite keeps the legacy self-update fence.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable

from modelcheck import bfs_check

MODEL = "wave113b-ws-membership-room-lock-idempotency-single-lock-boundary"


@dataclass(frozen=True)
class Facts:
    dialect: str
    enforce: bool
    room: str
    role: str
    parent: str
    client_key: bool
    duplicate: str = "none"


CASES: dict[str, Facts] = {
    "pg-enforce-member-new": Facts("postgres", True, "active-hub", "member", "none", True),
    "pg-enforce-owner-new": Facts("postgres", True, "active-hub", "owner", "none", True),
    "pg-enforce-viewer": Facts("postgres", True, "active-hub", "viewer", "none", True),
    "pg-enforce-outsider": Facts("postgres", True, "active-hub", "none", "none", True),
    "pg-enforce-inactive": Facts("postgres", True, "inactive-hub", "member", "none", True),
    "pg-enforce-xmtp": Facts("postgres", True, "active-xmtp", "member", "none", True),
    "pg-enforce-cross-room-parent": Facts("postgres", True, "active-hub", "member", "cross-room", True),
    "pg-noenforce-member-new": Facts("postgres", False, "active-hub", "member", "none", True),
    "sqlite-enforce-member-new": Facts("sqlite", True, "active-hub", "member", "none", True),
    "sqlite-noenforce-member-new": Facts("sqlite", False, "active-hub", "member", "none", True),
    "pg-enforce-no-key": Facts("postgres", True, "active-hub", "member", "none", False),
    "pg-noenforce-no-key": Facts("postgres", False, "active-hub", "member", "none", False),
    "pg-enforce-unknown-room": Facts("postgres", True, "missing", "member", "none", True),
    "pg-enforce-duplicate-same": Facts("postgres", True, "active-hub", "member", "none", True, "same"),
    "pg-enforce-duplicate-conflict": Facts("postgres", True, "active-hub", "member", "none", True, "conflict"),
}


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    save_called: bool = False
    room_lock_held_value: bool = False
    outer_pg_locks: int = 0
    inner_pg_locks: int = 0
    sqlite_fences: int = 0
    permission_checked: bool = False
    duplicate_lookup: bool = False
    inserted_messages: int = 0
    replayed_existing: bool = False
    overwritten_existing: bool = False
    commits: int = 0
    events: tuple[str, ...] = ()

    @property
    def pg_locks(self) -> int:
        return self.outer_pg_locks + self.inner_pg_locks


INITIAL = tuple(S(case) for case in CASES)


def steps(state: S, mutation: str) -> Iterable[tuple[str, S]]:
    if state.terminal:
        return
    facts = CASES[state.case]
    events: list[str] = []
    outcome = ""
    save_called = False
    held_value = False
    outer_locks = 0
    inner_locks = 0
    sqlite_fences = 0
    permission_checked = False
    duplicate_lookup = False
    inserted = 0
    replayed = False
    overwritten = False
    commits = 0

    enforce_pg = facts.enforce and facts.dialect == "postgres"
    if enforce_pg and mutation != "skip-outer-membership-lock":
        outer_locks += 1
        events.append("outer-select-room-for-update")
    elif enforce_pg:
        events.append("mutation-outer-membership-lock-skipped")

    room = facts.room
    if room == "missing":
        room = "active-xmtp"
        events.append("materialize-unknown-room-as-xmtp")
    if mutation == "materialize-unknown-as-hub" and facts.room == "missing":
        room = "active-hub"
        events.append("mutation-unknown-room-materializes-hub")

    if room == "inactive-hub":
        outcome = "denied-inactive-room"
        events.append("deny-inactive-room-before-save")
        if mutation == "save-after-inactive-room":
            events.append("mutation-save-after-inactive-room")
        else:
            yield "finish websocket persistence at inactive room boundary", replace(
                state, terminal=True, outcome=outcome, outer_pg_locks=outer_locks,
                events=tuple(events),
            )
            return

    if room == "active-xmtp":
        outcome = "xmtp-no-hub-plaintext"
        events.append("return-before-permission-or-save-for-xmtp")
        if mutation == "save-after-xmtp-room":
            events.append("mutation-save-after-xmtp-room")
        else:
            yield "finish websocket persistence at encrypted-room boundary", replace(
                state, terminal=True, outcome=outcome, outer_pg_locks=outer_locks,
                events=tuple(events),
            )
            return

    if facts.enforce:
        permission_checked = mutation != "skip-permission-check"
        if permission_checked:
            events.append("membership-permission-check-under-room-lock")
        role_ok = facts.role in {"owner", "member"}
        if mutation == "allow-viewer-to-post" and facts.role == "viewer":
            role_ok = True
        if mutation == "skip-permission-check":
            role_ok = True
        if not role_ok:
            outcome = "denied-membership"
            events.append("deny-non-writing-member-before-save")
            yield "finish websocket persistence at membership boundary", replace(
                state, terminal=True, outcome=outcome, outer_pg_locks=outer_locks,
                permission_checked=permission_checked, events=tuple(events),
            )
            return

    if facts.parent == "cross-room":
        outcome = "denied-cross-room-parent"
        events.append("deny-cross-room-parent-before-save")
        if mutation == "save-after-cross-room-parent":
            events.append("mutation-save-after-cross-room-parent")
        else:
            yield "finish websocket persistence at parent boundary", replace(
                state, terminal=True, outcome=outcome, outer_pg_locks=outer_locks,
                permission_checked=permission_checked, events=tuple(events),
            )
            return

    save_called = True
    held_value = enforce_pg
    if mutation == "thread-false-lock-held":
        held_value = False
        events.append("mutation-room-lock-held-threaded-false")
    if mutation == "thread-true-lock-held-on-sqlite" and facts.dialect == "sqlite":
        held_value = True
        events.append("mutation-room-lock-held-true-on-sqlite")
    events.append("call-save-message-with-room-lock-held")

    if facts.client_key:
        def lock_for_idempotency() -> None:
            nonlocal inner_locks, sqlite_fences
            if facts.dialect == "postgres":
                extra = mutation == "extra-inner-lock-when-held"
                if mutation == "skip-inner-lock-unheld" and not held_value:
                    events.append("mutation-inner-lock-skipped-unheld-caller")
                elif not held_value or extra:
                    inner_locks += 2 if mutation == "double-inner-lock-unheld" and not held_value else 1
                    events.append("inner-select-room-for-update")
                else:
                    events.append("reuse-caller-held-room-lock")
            else:
                if mutation == "sqlite-uses-select-for-update":
                    inner_locks += 1
                    events.append("mutation-sqlite-select-for-update")
                elif mutation == "remove-sqlite-fence":
                    events.append("mutation-sqlite-fence-removed")
                else:
                    sqlite_fences += 1
                    events.append("sqlite-self-update-fence")

        def lookup() -> None:
            nonlocal duplicate_lookup
            duplicate_lookup = True
            events.append("lookup-duplicate-scoped-room-sender-key")

        if mutation == "lookup-before-idempotency-lock":
            lookup()
            lock_for_idempotency()
        else:
            lock_for_idempotency()
            lookup()

        if facts.duplicate == "same":
            if mutation == "duplicate-blind-insert":
                inserted += 1
                events.append("mutation-insert-duplicate-message")
            else:
                replayed = True
                events.append("mark-and-return-existing-idempotent-message")
        elif facts.duplicate == "conflict":
            if mutation == "overwrite-conflicting-message":
                overwritten = True
                inserted += 1
                commits += 1
                events.append("mutation-overwrite-conflicting-message")
            else:
                outcome = "idempotency-conflict"
                events.append("raise-idempotency-conflict-no-write")
                yield "finish websocket persistence at idempotency conflict", replace(
                    state, terminal=True, outcome=outcome, save_called=save_called,
                    room_lock_held_value=held_value, outer_pg_locks=outer_locks,
                    inner_pg_locks=inner_locks, sqlite_fences=sqlite_fences,
                    permission_checked=permission_checked, duplicate_lookup=duplicate_lookup,
                    inserted_messages=inserted, replayed_existing=replayed,
                    overwritten_existing=overwritten, commits=commits, events=tuple(events),
                )
                return
        else:
            inserted += 2 if mutation == "double-insert-new-message" else 1
            events.append("insert-new-message")
        commits += 1
        outcome = "replayed" if replayed else "saved"
    else:
        if mutation == "lock-even-without-client-key":
            inner_locks += 1 if facts.dialect == "postgres" else 0
            sqlite_fences += 1 if facts.dialect == "sqlite" else 0
            events.append("mutation-idempotency-lock-without-key")
        inserted += 1
        commits += 1
        outcome = "saved"
        events.append("insert-no-key-message-without-idempotency-lock")

    yield "finish websocket message persistence", replace(
        state, terminal=True, outcome=outcome, save_called=save_called,
        room_lock_held_value=held_value, outer_pg_locks=outer_locks,
        inner_pg_locks=inner_locks, sqlite_fences=sqlite_fences,
        permission_checked=permission_checked, duplicate_lookup=duplicate_lookup,
        inserted_messages=inserted, replayed_existing=replayed,
        overwritten_existing=overwritten, commits=commits, events=tuple(events),
    )


def fmt(s: S) -> str:
    return (
        f"ws-lock[{s.case}, out={s.outcome}, pg-locks={s.pg_locks}, "
        f"sqlite={s.sqlite_fences}, rows={s.inserted_messages}]"
    )


def enforced_postgres_write_uses_exactly_one_room_lock(s: S) -> bool:
    return not s.terminal or s.case != "pg-enforce-member-new" or (
        s.pg_locks == 1 and s.outer_pg_locks == 1 and s.inner_pg_locks == 0
    )


def outer_lock_precedes_membership_authorization(s: S) -> bool:
    if not s.terminal or not s.case.startswith("pg-enforce-"):
        return True
    if s.case in {"pg-enforce-inactive", "pg-enforce-xmtp", "pg-enforce-unknown-room"}:
        return s.outer_pg_locks == 1
    if not s.permission_checked:
        return False
    try:
        return s.events.index("outer-select-room-for-update") < s.events.index("membership-permission-check-under-room-lock")
    except ValueError:
        return False


def held_lock_is_threaded_into_save_message(s: S) -> bool:
    return not s.terminal or s.case != "pg-enforce-member-new" or (
        s.save_called and s.room_lock_held_value and "reuse-caller-held-room-lock" in s.events
    )


def unheld_postgres_caller_self_locks_once(s: S) -> bool:
    return not s.terminal or s.case != "pg-noenforce-member-new" or (
        s.outer_pg_locks == 0 and s.inner_pg_locks == 1 and s.pg_locks == 1
    )


def sqlite_enforced_write_uses_self_update_fence_not_pg_lock(s: S) -> bool:
    return not s.terminal or s.case != "sqlite-enforce-member-new" or (
        s.sqlite_fences == 1 and s.pg_locks == 0 and not s.room_lock_held_value
    )


def viewer_or_outside_sender_never_reaches_save(s: S) -> bool:
    return not s.terminal or s.case not in {"pg-enforce-viewer", "pg-enforce-outsider"} or (
        s.outcome == "denied-membership" and not s.save_called and s.inserted_messages == 0
    )


def inactive_room_never_reaches_save(s: S) -> bool:
    return not s.terminal or s.case != "pg-enforce-inactive" or (
        s.outcome == "denied-inactive-room" and not s.save_called and s.inserted_messages == 0
    )


def xmtp_room_returns_before_permission_or_hub_write(s: S) -> bool:
    return not s.terminal or s.case != "pg-enforce-xmtp" or (
        s.outcome == "xmtp-no-hub-plaintext" and not s.permission_checked and not s.save_called
    )


def cross_room_parent_never_reaches_save(s: S) -> bool:
    return not s.terminal or s.case != "pg-enforce-cross-room-parent" or (
        s.outcome == "denied-cross-room-parent" and not s.save_called
    )


def unknown_room_materializes_encrypted_and_stores_no_plaintext(s: S) -> bool:
    return not s.terminal or s.case != "pg-enforce-unknown-room" or (
        s.outcome == "xmtp-no-hub-plaintext" and not s.save_called and "materialize-unknown-room-as-xmtp" in s.events
    )


def enforced_no_key_write_has_outer_lock_but_no_inner_idempotency_lock(s: S) -> bool:
    return not s.terminal or s.case != "pg-enforce-no-key" or (
        s.outer_pg_locks == 1 and s.inner_pg_locks == 0 and not s.duplicate_lookup
    )


def unheld_no_key_write_needs_no_idempotency_lock(s: S) -> bool:
    return not s.terminal or s.case != "pg-noenforce-no-key" or (
        s.pg_locks == 0 and s.sqlite_fences == 0 and not s.duplicate_lookup and s.inserted_messages == 1
    )


def valid_new_message_inserts_exactly_once(s: S) -> bool:
    return not s.terminal or s.case != "pg-enforce-member-new" or (
        s.outcome == "saved" and s.inserted_messages == 1 and s.commits == 1
    )


def duplicate_lookup_happens_after_the_idempotency_fence(s: S) -> bool:
    if not s.terminal or not s.duplicate_lookup:
        return True
    try:
        lookup = s.events.index("lookup-duplicate-scoped-room-sender-key")
    except ValueError:
        return False
    fences = ("inner-select-room-for-update", "reuse-caller-held-room-lock", "sqlite-self-update-fence")
    return any(event in s.events[:lookup] for event in fences)


def duplicate_same_payload_replays_without_a_new_message(s: S) -> bool:
    return not s.terminal or s.case != "pg-enforce-duplicate-same" or (
        s.replayed_existing and s.inserted_messages == 0 and s.commits == 1
    )


def conflicting_duplicate_never_overwrites_or_commits_success(s: S) -> bool:
    return not s.terminal or s.case != "pg-enforce-duplicate-conflict" or (
        s.outcome == "idempotency-conflict" and s.inserted_messages == 0 and not s.overwritten_existing and s.commits == 0
    )


SPECS = (
    ("an enforced PostgreSQL write uses exactly one room lock", enforced_postgres_write_uses_exactly_one_room_lock),
    ("the outer room lock precedes membership authorization", outer_lock_precedes_membership_authorization),
    ("the held room lock is threaded into save_message", held_lock_is_threaded_into_save_message),
    ("an unheld PostgreSQL caller self-locks exactly once", unheld_postgres_caller_self_locks_once),
    ("SQLite enforced writes use the self-update fence rather than a PostgreSQL lock", sqlite_enforced_write_uses_self_update_fence_not_pg_lock),
    ("viewer or outside senders never reach save", viewer_or_outside_sender_never_reaches_save),
    ("an inactive room never reaches save", inactive_room_never_reaches_save),
    ("an XMTP room returns before permission or Hub plaintext write", xmtp_room_returns_before_permission_or_hub_write),
    ("a cross-room parent never reaches save", cross_room_parent_never_reaches_save),
    ("an unknown room materializes encrypted and stores no plaintext", unknown_room_materializes_encrypted_and_stores_no_plaintext),
    ("an enforced no-key write has the outer lock but no inner idempotency lock", enforced_no_key_write_has_outer_lock_but_no_inner_idempotency_lock),
    ("an unheld no-key write needs no idempotency lock", unheld_no_key_write_needs_no_idempotency_lock),
    ("a valid new message inserts exactly once", valid_new_message_inserts_exactly_once),
    ("duplicate lookup happens after the idempotency fence", duplicate_lookup_happens_after_the_idempotency_fence),
    ("a same-payload duplicate replays without a new message", duplicate_same_payload_replays_without_a_new_message),
    ("a conflicting duplicate never overwrites or commits success", conflicting_duplicate_never_overwrites_or_commits_success),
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
        ("extra-inner-lock-when-held", "mutation taking a second PostgreSQL lock recreates redundant lock traffic", enforced_postgres_write_uses_exactly_one_room_lock),
        ("thread-false-lock-held", "mutation threading false for a caller-held lock recreates the duplicate lock", held_lock_is_threaded_into_save_message),
        ("skip-outer-membership-lock", "mutation skipping the membership write lock authorizes outside serialization", outer_lock_precedes_membership_authorization),
        ("skip-outer-membership-lock", "mutation skipping the outer lock also loses the exact-one-lock shape", enforced_postgres_write_uses_exactly_one_room_lock),
        ("skip-inner-lock-unheld", "mutation skipping the unheld caller self-lock reopens retry races", unheld_postgres_caller_self_locks_once),
        ("double-inner-lock-unheld", "mutation double-locking an unheld caller wastes database lock traffic", unheld_postgres_caller_self_locks_once),
        ("remove-sqlite-fence", "mutation removing the SQLite fence leaves retry checks unserialized", sqlite_enforced_write_uses_self_update_fence_not_pg_lock),
        ("sqlite-uses-select-for-update", "mutation using PostgreSQL locking on SQLite breaks the legacy fence semantics", sqlite_enforced_write_uses_self_update_fence_not_pg_lock),
        ("thread-true-lock-held-on-sqlite", "mutation claiming a held PostgreSQL lock on SQLite removes the needed fence", sqlite_enforced_write_uses_self_update_fence_not_pg_lock),
        ("allow-viewer-to-post", "mutation allowing viewers crosses the membership write boundary", viewer_or_outside_sender_never_reaches_save),
        ("skip-permission-check", "mutation skipping permission checks admits outside senders", viewer_or_outside_sender_never_reaches_save),
        ("save-after-inactive-room", "mutation saving after close writes to an inactive room", inactive_room_never_reaches_save),
        ("save-after-xmtp-room", "mutation saving after the XMTP guard writes encrypted-room plaintext to Hub", xmtp_room_returns_before_permission_or_hub_write),
        ("save-after-cross-room-parent", "mutation saving with a foreign parent crosses room threading", cross_room_parent_never_reaches_save),
        ("materialize-unknown-as-hub", "mutation materializing unknown rooms as Hub stores plaintext that must stay encrypted", unknown_room_materializes_encrypted_and_stores_no_plaintext),
        ("lock-even-without-client-key", "mutation locking without a client key wastes the idempotency critical section", unheld_no_key_write_needs_no_idempotency_lock),
        ("lookup-before-idempotency-lock", "mutation looking up before the fence reopens the duplicate retry race", duplicate_lookup_happens_after_the_idempotency_fence),
        ("duplicate-blind-insert", "mutation inserting duplicate retries duplicates a chat message", duplicate_same_payload_replays_without_a_new_message),
        ("overwrite-conflicting-message", "mutation overwriting a conflicting retry destroys idempotency evidence", conflicting_duplicate_never_overwrites_or_commits_success),
        ("double-insert-new-message", "mutation double-inserting a new message violates one-write persistence", valid_new_message_inserts_exactly_once),
    )
    return [(_check(inv, pred, mutation), fmt, "counterexample") for mutation, inv, pred in variants]
