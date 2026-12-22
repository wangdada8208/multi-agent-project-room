"""Model 60 — Wave 112B chat idempotency row-lock boundary.

Grounding: ``backend/app/chat/service.py::save_message`` validates
``client_message_id`` as an exact fullmatch string of 1..128 characters from
``[A-Za-z0-9_.:-]``.  On PostgreSQL the duplicate check is serialized either
by a caller-held room row lock (the Wave 113B membership write path) or by a
new ``SELECT ... FOR UPDATE`` rather than a dead-tuple self update; SQLite keeps
the legacy self-update fence.  The duplicate lookup happens only after that
lock and is scoped by room, sender, and key.  Equal duplicates replay the old
row; different payloads conflict without a new write.  XMTP plaintext is
rejected before the idempotency path.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable

from modelcheck import bfs_check

MODEL = "wave112b-chat-idempotency-postgres-select-for-update-lock-boundary"
MAX_KEY = 128

# case -> (dialect, scenario, key kind, key text, xmtp room)
CASES = {
    "pg-new-valid": ("postgres", "new", "str", "client-1", False),
    "pg-duplicate-same": ("postgres", "duplicate-same", "str", "client-1", False),
    "pg-duplicate-conflict": ("postgres", "duplicate-conflict", "str", "client-1", False),
    "sqlite-new-valid": ("sqlite", "new", "str", "client-1", False),
    "sqlite-duplicate-same": ("sqlite", "duplicate-same", "str", "client-1", False),
    "pg-invalid-space": ("postgres", "invalid", "str", " client-1 ", False),
    "pg-invalid-slash": ("postgres", "invalid", "str", "a/b", False),
    "pg-invalid-overlong": ("postgres", "invalid", "str", "a" * (MAX_KEY + 1), False),
    "pg-valid-max128": ("postgres", "new", "str", "a" * MAX_KEY, False),
    "pg-nonstring": ("postgres", "invalid", "int", "123", False),
    "xmtp-valid-key": ("postgres", "new", "str", "client-1", True),
    "pg-no-key": ("postgres", "no-key", "none", "", False),
    "pg-external-lock-valid": ("postgres", "new", "str", "client-1", False),
}
EXTERNAL_LOCK_CASES = {"pg-external-lock-valid"}


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    accepted: bool = False
    rejected: bool = False
    conflict: bool = False
    replayed: bool = False
    returned_existing: bool = False
    new_rows: int = 0
    overwritten: bool = False
    committed: bool = False
    lock_method: str = ""
    dead_update_used: bool = False
    lock_count: int = 0
    duplicate_lookup: bool = False
    scoped_lookup: bool = False
    plaintext_rejected: bool = False
    events: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASES)


def _valid_key(kind: str, text: str, mutation: str) -> bool:
    if mutation == "coerce-nonstring" and kind != "str":
        kind = "str"
    if mutation == "strip-key":
        text = text.strip()
    if mutation == "truncate-key":
        text = text[:MAX_KEY]
    if mutation == "reject-max-boundary" and len(text) == MAX_KEY:
        return False
    if mutation == "accept-invalid":
        return True
    return kind == "str" and 1 <= len(text) <= MAX_KEY and all(
        ch.isascii() and (ch.isalnum() or ch in "_.:-") for ch in text
    )


def steps(state: S, mutation: str) -> Iterable[tuple[str, S]]:
    if state.terminal:
        return
    dialect, scenario, kind, text, xmtp = CASES[state.case]
    external_lock = state.case in EXTERNAL_LOCK_CASES
    events: list[str] = []
    lock_method = ""
    dead_update = False
    lock_count = 0
    duplicate_lookup = False
    committed = False
    new_rows = 0
    overwritten = False
    replayed = False
    returned_existing = False

    if xmtp and mutation != "xmtp-after-idempotency":
        events.append("reject-xmtp-plaintext-before-idempotency")
        yield "reject XMTP plaintext before idempotency locking or writes", replace(
            state,
            terminal=True,
            rejected=True,
            plaintext_rejected=True,
            events=tuple(events),
        )
        return

    has_key = scenario != "no-key"
    valid = True
    if has_key:
        valid = _valid_key(kind, text, mutation)
        events.append("validate-idempotency-key-fullmatch")
    if has_key and not valid:
        events.append("reject-invalid-message-idempotency-key")
        yield "reject an invalid idempotency key before locking or storage", replace(
            state,
            terminal=True,
            rejected=True,
            events=tuple(events),
        )
        return

    def lock() -> None:
        nonlocal lock_method, dead_update, lock_count
        if not has_key:
            return
        lock_count = 1
        if dialect == "postgres":
            if external_lock:
                if mutation == "external-lock-ignored":
                    lock_method = "none"
                    events.append("mutation-ignore-caller-held-lock")
                else:
                    lock_method = "caller-held-select-for-update"
                    events.append("caller-holds-room-row-lock")
            elif mutation == "postgres-dead-update":
                lock_method = "dead-tuple-update"
                dead_update = True
                events.append("mutation-update-room-message-seq-itself")
            else:
                lock_method = "select-for-update"
                events.append("select-room-row-for-update")
        else:
            if mutation == "sqlite-fence-removed":
                lock_method = "none"
                events.append("mutation-sqlite-lock-removed")
            else:
                lock_method = "sqlite-self-update-fence"
                dead_update = True
                events.append("sqlite-self-update-fence")

    def lookup() -> None:
        nonlocal duplicate_lookup
        if has_key:
            duplicate_lookup = True
            events.append("lookup-duplicate-scoped-room-sender-key")

    if mutation == "lookup-before-lock":
        lookup()
        lock()
    else:
        lock()
        lookup()

    if scenario == "duplicate-same":
        if mutation == "duplicate-blind-insert":
            new_rows = 1
            committed = True
            events.append("mutation-insert-duplicate-anyway")
        else:
            replayed = True
            returned_existing = True
            committed = True
            events.extend(("existing-row-payload-matches", "commit-replay-mark"))
    elif scenario == "duplicate-conflict":
        if mutation == "conflict-overwrite":
            overwritten = True
            committed = True
            events.append("mutation-overwrite-conflicting-message")
        else:
            events.append("raise-idempotency-conflict-no-write")
            yield "raise an idempotency conflict without a new write", replace(
                state,
                terminal=True,
                conflict=True,
                lock_method=lock_method,
                dead_update_used=dead_update,
                lock_count=lock_count,
                duplicate_lookup=duplicate_lookup,
                scoped_lookup=duplicate_lookup,
                events=tuple(events),
            )
            return
    else:
        new_rows = 1
        committed = True
        events.append("insert-new-message-and-commit")

    if xmtp and mutation == "xmtp-after-idempotency":
        events.append("mutation-xmtp-check-after-write")
    yield "finish message persistence inside the idempotency boundary", replace(
        state,
        terminal=True,
        accepted=True,
        replayed=replayed,
        returned_existing=returned_existing,
        new_rows=new_rows,
        overwritten=overwritten,
        committed=committed,
        lock_method=lock_method,
        dead_update_used=dead_update,
        lock_count=lock_count,
        duplicate_lookup=duplicate_lookup,
        scoped_lookup=duplicate_lookup,
        events=tuple(events),
    )


def fmt(s: S) -> str:
    return f"chat-idem[{s.case}, method={s.lock_method or '-'}, rows={s.new_rows}, replay={s.replayed}, conflict={s.conflict}]"


def invalid_keys_reject_before_lock_lookup_or_write(s: S) -> bool:
    if not s.terminal or s.case not in {"pg-invalid-space", "pg-invalid-slash", "pg-invalid-overlong", "pg-nonstring"}:
        return True
    return s.rejected and s.lock_count == 0 and not s.duplicate_lookup and s.new_rows == 0


def postgres_uses_select_for_update_without_dead_tuple_write(s: S) -> bool:
    if not s.terminal or not s.case.startswith("pg-") or s.case == "pg-no-key" or s.rejected:
        return True
    return s.lock_method in {"select-for-update", "caller-held-select-for-update"} and not s.dead_update_used


def sqlite_keeps_the_legacy_self_update_fence(s: S) -> bool:
    if not s.terminal or not s.case.startswith("sqlite-") or s.rejected:
        return True
    return s.lock_method == "sqlite-self-update-fence"


def lock_precedes_duplicate_lookup(s: S) -> bool:
    if not s.terminal or not s.duplicate_lookup:
        return True
    lock_events = ("select-room-row-for-update", "caller-holds-room-row-lock", "sqlite-self-update-fence")
    try:
        lookup = s.events.index("lookup-duplicate-scoped-room-sender-key")
    except ValueError:
        return True
    return any(event in s.events[:lookup] for event in lock_events)


def duplicate_same_payload_replays_without_a_new_row(s: S) -> bool:
    if not s.terminal or s.case not in {"pg-duplicate-same", "sqlite-duplicate-same"}:
        return True
    return s.replayed and s.returned_existing and s.new_rows == 0 and s.committed


def conflicting_duplicate_never_writes_or_commits_success(s: S) -> bool:
    if not s.terminal or s.case != "pg-duplicate-conflict":
        return True
    return s.conflict and s.new_rows == 0 and not s.overwritten and not s.committed


def max128_key_is_inclusive_and_exact(s: S) -> bool:
    if not s.terminal or s.case != "pg-valid-max128":
        return True
    return s.accepted and not s.rejected


def keys_are_not_trimmed_or_truncated_into_validity(s: S) -> bool:
    if not s.terminal or s.case not in {"pg-invalid-space", "pg-invalid-overlong"}:
        return True
    return s.rejected and s.new_rows == 0


def xmtp_plaintext_guard_precedes_idempotency_work(s: S) -> bool:
    if not s.terminal or s.case != "xmtp-valid-key":
        return True
    return s.plaintext_rejected and s.lock_count == 0 and s.new_rows == 0


def no_key_messages_insert_without_idempotency_lock(s: S) -> bool:
    if not s.terminal or s.case != "pg-no-key":
        return True
    return s.accepted and s.new_rows == 1 and s.lock_count == 0 and not s.duplicate_lookup


def duplicate_lookup_is_scoped_by_room_sender_and_key(s: S) -> bool:
    if not s.terminal or not s.duplicate_lookup:
        return True
    return s.scoped_lookup and "lookup-duplicate-scoped-room-sender-key" in s.events


SPECS = (
    ("invalid keys reject before lock lookup or write", invalid_keys_reject_before_lock_lookup_or_write),
    ("PostgreSQL duplicate lookup is serialized by caller-held or newly acquired SELECT FOR UPDATE", postgres_uses_select_for_update_without_dead_tuple_write),
    ("SQLite keeps the legacy self update fence", sqlite_keeps_the_legacy_self_update_fence),
    ("the row lock precedes duplicate lookup", lock_precedes_duplicate_lookup),
    ("a duplicate same payload replays without a new row", duplicate_same_payload_replays_without_a_new_row),
    ("a conflicting duplicate never writes or commits success", conflicting_duplicate_never_writes_or_commits_success),
    ("the max128 key boundary is inclusive and exact", max128_key_is_inclusive_and_exact),
    ("keys are not trimmed or truncated into validity", keys_are_not_trimmed_or_truncated_into_validity),
    ("the XMTP plaintext guard precedes idempotency work", xmtp_plaintext_guard_precedes_idempotency_work),
    ("no-key messages insert without the idempotency lock", no_key_messages_insert_without_idempotency_lock),
    ("duplicate lookup is scoped by room sender and key", duplicate_lookup_is_scoped_by_room_sender_and_key),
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
        ("accept-invalid", "mutation accepting invalid keys admits unsafe idempotency identities", invalid_keys_reject_before_lock_lookup_or_write),
        ("coerce-nonstring", "mutation coercing nonstring keys weakens the exact type gate", invalid_keys_reject_before_lock_lookup_or_write),
        ("postgres-dead-update", "mutation restoring the PostgreSQL self update recreates dead tuples", postgres_uses_select_for_update_without_dead_tuple_write),
        ("external-lock-ignored", "mutation ignoring the caller-held room lock leaves the membership write path unserialized", lock_precedes_duplicate_lookup),
        ("sqlite-fence-removed", "mutation removing the SQLite fence leaves retries unserialized", sqlite_keeps_the_legacy_self_update_fence),
        ("lookup-before-lock", "mutation looking up duplicates before locking reopens the retry race", lock_precedes_duplicate_lookup),
        ("duplicate-blind-insert", "mutation inserting duplicate retries creates duplicate messages", duplicate_same_payload_replays_without_a_new_row),
        ("conflict-overwrite", "mutation overwriting conflicting payloads destroys idempotency evidence", conflicting_duplicate_never_writes_or_commits_success),
        ("reject-max-boundary", "mutation rejecting the exact max key breaks valid clients", max128_key_is_inclusive_and_exact),
        ("strip-key", "mutation trimming keys changes client supplied idempotency identity", keys_are_not_trimmed_or_truncated_into_validity),
        ("truncate-key", "mutation truncating keys collides distinct client retries", keys_are_not_trimmed_or_truncated_into_validity),
        ("xmtp-after-idempotency", "mutation checking XMTP after idempotency writes plaintext before the guard", xmtp_plaintext_guard_precedes_idempotency_work),
    )
    return [(_check(inv, pred, mutation), fmt, "counterexample") for mutation, inv, pred in variants]
