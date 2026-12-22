"""Model 54 — Wave 109D revocation, room-inbox snapshot, and no-follow JSONL bounds.

Grounding in Wave 109D (PR #337) on origin/main:

- ``workers/xmtp-member/src/revocations.ts`` rejects duplicate persisted
  conversation/address keys and restores the exact revoked entry when removal's
  durable write fails.  Overflow eviction remains fail-closed through explicit
  conversation or global overflow markers.
- ``workers/xmtp-member/src/roomInbox.ts`` rejects v2/v3 snapshots whose cursor
  ordering is impossible, whose message sequence numbers are duplicated or outside
  the retained cursor window, or whose numeric fields are not safe non-negative
  integers.
- ``workers/xmtp-member/src/boundedJsonl.ts`` uses ``lstat`` and the no-follow
  state-file helpers.  Symlink and permission/read failures propagate instead of
  being interpreted as an empty file that can be rewritten or appended through.

Finite scope: file contents are labels and line tuples, not full Unicode JSONL
payloads.  Permission errors, symlink replacement, and append failure points are
represented at the exact security boundaries changed by Wave 109D.  The inode
itself is an equality label; OS-level race windows narrower than the modeled
open/fstat/write sequence are outside this finite-state proof.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

REVOCATION_MODEL = "wave109d-revocation-load-duplicate-remove-rollback-overflow-boundary"
INBOX_MODEL = "wave109d-room-inbox-v2-v3-cursor-seq-safe-integer-boundary"
JSONL_MODEL = "wave109d-bounded-jsonl-lstat-nofollow-error-propagation-boundary"

RevocationMutation = Literal[
    "none",
    "load-accepts-invalid-or-duplicates",
    "remove-rollback-missing",
    "eviction-drops-silently",
    "exact-entry-applies-globally",
]
InboxMutation = Literal[
    "none",
    "ordering-unchecked",
    "duplicate-seq-accepted",
    "unsafe-seq-accepted",
    "idseq-unchecked",
]
JsonlMutation = Literal[
    "none",
    "follows-symlink",
    "swallow-read-errors",
    "append-protocol-skipped",
    "scan-skipped-on-mismatch",
]

ADDR_A = "0x" + "a" * 40
ADDR_B = "0x" + "b" * 40


# ── Revocation store ──────────────────────────────────────────────────

# exact entry: (conversation_id, lowercase_address)
RevocationEntry = tuple[str, str]

REVOCATION_CASES = (
    "load-valid-overflow",
    "load-duplicate",
    "load-invalid-address",
    "remove-write-error",
    "remove-missing",
    "eviction-overflow",
    "scope-isolation",
)


@dataclass(frozen=True)
class RevocationState:
    case: str
    step: int = 0
    terminal: bool = False
    entries: tuple[RevocationEntry, ...] = ()
    overflow_conversations: tuple[str, ...] = ()
    overflow_all: bool = False
    loaded: bool = False
    error: str = ""
    write_attempts: int = 0
    cross_scope_visible: bool = False
    events: tuple[str, ...] = ()


def _revocation_initial(case: str) -> RevocationState:
    if case in {"remove-write-error", "scope-isolation"}:
        return RevocationState(case, entries=(("group-1", ADDR_A),), loaded=True)
    if case == "remove-missing":
        return RevocationState(case, entries=(("group-1", ADDR_B),), loaded=True)
    if case == "eviction-overflow":
        return RevocationState(case, entries=(("group-1", ADDR_A), ("group-2", ADDR_B)), loaded=True)
    return RevocationState(case)


REVOCATION_INITIAL = tuple(_revocation_initial(case) for case in REVOCATION_CASES)


def _finish_revocation(state: RevocationState, **updates) -> RevocationState:
    return replace(state, terminal=True, **updates)


def revocation_steps(state: RevocationState, mutation: RevocationMutation) -> Iterable[tuple[str, RevocationState]]:
    if state.terminal:
        return

    if state.case.startswith("load-"):
        malformed = state.case != "load-valid-overflow"
        accepted = not malformed or mutation == "load-accepts-invalid-or-duplicates"
        if accepted:
            if state.case == "load-valid-overflow":
                entries = (("group-1", ADDR_A),)
                overflow = ("group-9",)
            elif state.case == "load-duplicate":
                entries = (("group-1", ADDR_A), ("group-1", ADDR_A))
                overflow = ()
            else:
                entries = (("group-1", "not-an-address"),)
                overflow = ()
            yield "validate and commit the persisted revocation rows and overflow markers", _finish_revocation(
                state,
                entries=entries,
                overflow_conversations=overflow,
                loaded=True,
                events=state.events + ("load-validated", "entries-committed"),
            )
        else:
            yield "reject malformed or duplicate persisted revocation keys before exposing partial entries", _finish_revocation(
                state,
                error="corrupt",
                events=state.events + ("load-rejected",),
            )
        return

    if state.case == "remove-write-error":
        original = _revocation_initial(state.case).entries
        if state.step == 0:
            yield "delete the exact conversation-scoped revocation key in memory before the durable write", replace(
                state,
                step=1,
                entries=(),
                write_attempts=1,
                events=state.events + ("remove-exact-key", "write-attempt"),
            )
            return
        restored = mutation != "remove-rollback-missing"
        yield "the failed revocation removal write restores the exact key so unrevocation stays fail-closed", _finish_revocation(
            state,
            step=2,
            entries=original if restored else state.entries,
            error="write-failed",
            events=state.events + (("write-failed", "rollback-exact-key") if restored else ("write-failed", "mutation-unrevoked-memory-only")),
        )
        return

    if state.case == "remove-missing":
        yield "treat removal of an absent exact revocation key as a no-op without a durable write", _finish_revocation(
            state,
            events=state.events + ("missing-remove-noop",),
        )
        return

    if state.case == "eviction-overflow":
        if state.step == 0:
            marks_overflow = mutation != "eviction-drops-silently"
            entries = state.entries[1:] + (("group-3", ADDR_A),)
            yield "evict the oldest exact revocation row before inserting beyond the bounded exact-entry window", replace(
                state,
                step=1,
                entries=entries,
                overflow_conversations=("group-1",) if marks_overflow else (),
                events=state.events + (("evict-oldest-exact", "mark-conversation-overflow") if marks_overflow else ("evict-oldest-exact", "mutation-drop-without-overflow")),
            )
            return
        yield "persist exact rows plus the conservative overflow marker", _finish_revocation(
            state,
            step=2,
            write_attempts=1,
            events=state.events + ("persist-revocation-store",),
        )
        return

    if state.case == "scope-isolation":
        cross = mutation == "exact-entry-applies-globally"
        yield "answer revocation membership for the same address in a different conversation", _finish_revocation(
            state,
            cross_scope_visible=cross,
            events=state.events + (("mutation-exact-key-global",) if cross else ("cross-conversation-denied",)),
        )
        return


def malformed_or_duplicate_revocation_rows_fail_closed(state: RevocationState) -> bool:
    if not state.terminal or state.case not in {"load-duplicate", "load-invalid-address"}:
        return True
    return state.error == "corrupt" and not state.loaded and state.entries == ()


def failed_revocation_removal_restores_the_exact_key_before_error_propagation(state: RevocationState) -> bool:
    if not state.terminal or state.case != "remove-write-error":
        return True
    return state.error == "write-failed" and state.entries == (("group-1", ADDR_A),)


def revocation_eviction_remains_fail_closed_through_overflow_markers(state: RevocationState) -> bool:
    if not state.terminal or state.case != "eviction-overflow":
        return True
    evicted_still_revoked = state.overflow_all or "group-1" in state.overflow_conversations or ("group-1", ADDR_A) in state.entries
    return len(state.entries) <= 2 and evicted_still_revoked


def exact_revocation_rows_do_not_cross_conversation_scope_without_overflow(state: RevocationState) -> bool:
    if not state.terminal or state.case != "scope-isolation":
        return True
    exact_present = ("group-1", ADDR_A) in state.entries
    cross_visible = state.overflow_all or "group-2" in state.overflow_conversations or ("group-2", ADDR_A) in state.entries or state.cross_scope_visible
    return exact_present and not cross_visible


def fmt_revocation(state: RevocationState) -> str:
    return f"revocation[{state.case}, entries={len(state.entries)}, overflow={state.overflow_conversations}, err={state.error or '-'}]"


# ── Room inbox snapshot validation ────────────────────────────────────

INBOX_CASES = (
    "valid-v2",
    "valid-v3",
    "ack-after-delivered",
    "delivered-after-next",
    "base-after-next",
    "duplicate-message-seq",
    "seq-below-base",
    "seq-at-next",
    "negative-seq",
    "fractional-seq",
    "negative-id-seq",
)

# case -> (version, base, next, acknowledged, delivered, message_seqs, id_message_seqs)
INBOX_SHAPES = {
    "valid-v2": (2, 1, 4, 1, 3, (1, 2, 3), (1, 2)),
    "valid-v3": (3, 1, 4, 1, 3, (1, 2, 3), (1, 2)),
    "ack-after-delivered": (3, 1, 4, 3, 2, (1, 2, 3), (1, 2)),
    "delivered-after-next": (3, 1, 4, 1, 5, (1, 2, 3), (1, 2)),
    "base-after-next": (3, 5, 4, 1, 3, (1, 2, 3), (1, 2)),
    "duplicate-message-seq": (3, 1, 4, 1, 3, (1, 2, 2), (1, 2)),
    "seq-below-base": (3, 1, 4, 1, 3, (0, 2, 3), (1, 2)),
    "seq-at-next": (3, 1, 4, 1, 3, (1, 2, 4), (1, 2)),
    "negative-seq": (3, 1, 4, 1, 3, (1, 2, -1), (1, 2)),
    "fractional-seq": (3, 1, 4, 1, 3, (1, 2, 2.5), (1, 2)),
    "negative-id-seq": (3, 1, 4, 1, 3, (1, 2, 3), (1, -2)),
}


@dataclass(frozen=True)
class InboxState:
    case: str
    terminal: bool = False
    loaded: bool = False
    plaintext_migration: bool = False
    error: str = ""
    base_cursor: int = 0
    next_cursor: int = 0
    acknowledged: int = 0
    delivered: int = 0
    message_seqs: tuple[int | float, ...] = ()
    id_message_seqs: tuple[int | float, ...] = ()
    events: tuple[str, ...] = ()


INBOX_INITIAL = tuple(InboxState(case) for case in INBOX_CASES)


def _safe_nonnegative_integer(value: int | float) -> bool:
    return isinstance(value, int) and value >= 0


def _validate_inbox_shape(case: str, mutation: InboxMutation) -> bool:
    version, base, nxt, acknowledged, delivered, seqs, idseqs = INBOX_SHAPES[case]
    if version not in {2, 3}:
        return False
    if mutation != "ordering-unchecked" and (base > nxt or acknowledged > delivered or delivered > nxt):
        return False
    if mutation not in {"duplicate-seq-accepted", "unsafe-seq-accepted"}:
        if any(not _safe_nonnegative_integer(seq) for seq in seqs):
            return False
        if len(set(seqs)) != len(seqs):
            return False
        if any(seq < base or seq >= nxt for seq in seqs):
            return False
    elif mutation == "duplicate-seq-accepted":
        if any(not _safe_nonnegative_integer(seq) for seq in seqs):
            return False
        if any(seq < base or seq >= nxt for seq in seqs):
            return False
    elif mutation == "unsafe-seq-accepted":
        if len(set(seqs)) != len(seqs):
            return False
        if any(isinstance(seq, int) and (seq < base or seq >= nxt) for seq in seqs):
            return False
    if mutation != "idseq-unchecked" and any(not _safe_nonnegative_integer(seq) for seq in idseqs):
        return False
    return True


def inbox_steps(state: InboxState, mutation: InboxMutation) -> Iterable[tuple[str, InboxState]]:
    if state.terminal:
        return
    version, base, nxt, acknowledged, delivered, seqs, idseqs = INBOX_SHAPES[state.case]
    valid = _validate_inbox_shape(state.case, mutation)
    if valid:
        yield "validate and load the room inbox snapshot cursor, id, and message windows", replace(
            state,
            terminal=True,
            loaded=True,
            plaintext_migration=version == 2,
            base_cursor=base,
            next_cursor=nxt,
            acknowledged=acknowledged,
            delivered=delivered,
            message_seqs=seqs,
            id_message_seqs=idseqs,
            events=("snapshot-validated", "plaintext-v2-marked-for-compaction") if version == 2 else ("snapshot-validated",),
        )
    else:
        yield "reject the impossible room inbox snapshot as corrupt before exposing messages", replace(
            state,
            terminal=True,
            error="corrupt_room_inbox",
            events=("snapshot-rejected",),
        )


def inbox_cursor_ordering_is_enforced_for_v2_and_v3_snapshots(state: InboxState) -> bool:
    if not state.terminal or state.case not in {"ack-after-delivered", "delivered-after-next", "base-after-next"}:
        return True
    return state.error == "corrupt_room_inbox" and not state.loaded


def inbox_message_sequences_are_unique_inside_the_retained_cursor_window(state: InboxState) -> bool:
    if not state.terminal or state.case not in {"duplicate-message-seq", "seq-below-base", "seq-at-next"}:
        return True
    return state.error == "corrupt_room_inbox" and not state.loaded


def inbox_numeric_sequence_fields_are_safe_nonnegative_integers(state: InboxState) -> bool:
    if not state.terminal or state.case not in {"negative-seq", "fractional-seq", "negative-id-seq"}:
        return True
    return state.error == "corrupt_room_inbox" and not state.loaded


def valid_inbox_snapshots_load_exactly_and_plaintext_v2_is_marked_for_compaction(state: InboxState) -> bool:
    if not state.terminal or state.case not in {"valid-v2", "valid-v3"}:
        return True
    expected = INBOX_SHAPES[state.case]
    exact = (
        state.loaded
        and state.base_cursor == expected[1]
        and state.next_cursor == expected[2]
        and state.acknowledged == expected[3]
        and state.delivered == expected[4]
        and state.message_seqs == expected[5]
        and state.id_message_seqs == expected[6]
    )
    return exact and state.plaintext_migration == (state.case == "valid-v2")


def fmt_inbox(state: InboxState) -> str:
    return f"inbox[{state.case}, loaded={state.loaded}, cursors={state.base_cursor}/{state.acknowledged}/{state.delivered}/{state.next_cursor}]"


# ── Bounded JSONL no-follow/error boundary ────────────────────────────

JSONL_CASES = (
    "regular-fresh",
    "regular-stale-dirty",
    "target-symlink",
    "scan-permission-error",
    "compaction-read-error",
    "compaction-success",
    "append-write-error",
)


@dataclass(frozen=True)
class JsonlState:
    case: str
    step: int = 0
    terminal: bool = False
    victim_lines: tuple[str, ...] = ()
    target_lines: tuple[str, ...] = ()
    cache_matches_disk: bool = True
    scan_performed: bool = False
    dirty_sanitized: bool = False
    append_attempted: bool = False
    error: str = ""
    truncated_to_empty: bool = False
    compacted: bool = False
    kept_lines: tuple[str, ...] = ()
    events: tuple[str, ...] = ()


def _jsonl_initial(case: str) -> JsonlState:
    if case == "target-symlink":
        return JsonlState(case, victim_lines=("original",), cache_matches_disk=False)
    if case == "regular-stale-dirty":
        return JsonlState(case, target_lines=("valid-old", "invalid"), cache_matches_disk=False)
    if case == "scan-permission-error":
        return JsonlState(case, target_lines=("secret",), cache_matches_disk=False)
    if case in {"compaction-read-error", "compaction-success"}:
        return JsonlState(case, target_lines=("old-1", "old-2"), cache_matches_disk=True)
    return JsonlState(case, target_lines=("existing",), cache_matches_disk=True)


JSONL_INITIAL = tuple(_jsonl_initial(case) for case in JSONL_CASES)


def _finish_jsonl(state: JsonlState, **updates) -> JsonlState:
    return replace(state, terminal=True, **updates)


def _append_protocol_events(mutation: JsonlMutation, write_error: bool = False) -> tuple[str, ...]:
    if mutation == "append-protocol-skipped":
        return ("open-follow", "write-record", "mutation-close-omitted") if write_error else ("open-follow", "write-record", "mutation-fstat-chmod-close-omitted")
    events = ["open-nofollow", "fstat-regular-file", "write-record"]
    if write_error:
        events.extend(["write-failed", "close-in-finally"])
    else:
        events.extend(["fsync-opened-inode", "fchmod-0600-opened-inode", "close-in-finally"])
    return tuple(events)


def jsonl_steps(state: JsonlState, mutation: JsonlMutation) -> Iterable[tuple[str, JsonlState]]:
    if state.terminal:
        return

    if state.case == "target-symlink":
        if mutation == "follows-symlink":
            yield "mutation: path-based stat follows the symlink and the append modifies the victim file", _finish_jsonl(
                state,
                victim_lines=state.victim_lines + ("attacker-record",),
                append_attempted=True,
                events=state.events + ("lstat-notes-link", "mutation-follow-symlink", "append-through-victim"),
            )
            return
        yield "the no-follow scan rejects the symlink before any append can modify the victim file", _finish_jsonl(
            state,
            error="symlink-refused",
            events=state.events + ("lstat-notes-link", "read-nofollow-ELOOP", "append-not-started"),
        )
        return

    if state.case == "scan-permission-error":
        if mutation == "swallow-read-errors":
            yield "mutation: a permission failure is swallowed as an empty scan and the file is rewritten", _finish_jsonl(
                state,
                scan_performed=True,
                truncated_to_empty=True,
                target_lines=(),
                error="",
                events=state.events + ("cache-mismatch", "mutation-read-error-as-empty", "rewrite-empty", "append-after-empty-scan"),
            )
            return
        yield "the no-follow read permission error propagates instead of becoming an empty JSONL scan", _finish_jsonl(
            state,
            scan_performed=False,
            error="permission-denied",
            events=state.events + ("cache-mismatch", "read-nofollow-permission-error", "append-not-started"),
        )
        return

    if state.case == "regular-stale-dirty":
        scan = mutation != "scan-skipped-on-mismatch"
        events = ("cache-mismatch",)
        if scan:
            events += ("scan-valid-json-lines", "sanitize-dirty-lines", "rewrite-scanned-text")
        else:
            events += ("mutation-cache-hit-without-scan",)
        protocol = _append_protocol_events(mutation)
        yield "refresh the stale cache by scanning and sanitizing valid JSON lines before the no-follow append", _finish_jsonl(
            state,
            scan_performed=scan,
            dirty_sanitized=scan,
            target_lines=("valid-old", "new-record"),
            append_attempted=True,
            events=state.events + events + protocol,
        )
        return

    if state.case in {"compaction-read-error", "compaction-success"}:
        if state.step == 0:
            yield "append the record that crosses the configured JSONL line bound", replace(
                state,
                step=1,
                target_lines=state.target_lines + ("new-record",),
                append_attempted=True,
                events=state.events + _append_protocol_events(mutation) + ("line-bound-crossed",),
            )
            return
        if state.case == "compaction-read-error":
            if mutation == "swallow-read-errors":
                yield "mutation: a compaction read failure is swallowed and the file is compacted to empty", _finish_jsonl(
                    state,
                    step=2,
                    target_lines=(),
                    truncated_to_empty=True,
                    compacted=True,
                    events=state.events + ("mutation-read-error-as-empty", "rewrite-empty"),
                )
                return
            yield "the compaction read failure propagates after the append without rewriting the file to empty", _finish_jsonl(
                state,
                step=2,
                error="read-failed",
                events=state.events + ("read-nofollow-error", "compaction-not-started"),
            )
            return
        yield "successful compaction keeps only the newest bounded tail and refreshes the cache mirror", _finish_jsonl(
            state,
            step=2,
            target_lines=("new-record",),
            compacted=True,
            kept_lines=("new-record",),
            events=state.events + ("read-nofollow-after-append", "fit-newest-tail", "writeTextSecure-compaction", "cache-mirror-refreshed"),
        )
        return

    if state.case == "append-write-error":
        yield "a write failure still closes the opened no-follow append handle in finally", _finish_jsonl(
            state,
            append_attempted=True,
            error="write-failed",
            events=state.events + _append_protocol_events(mutation, write_error=True),
        )
        return

    if state.case == "regular-fresh":
        yield "append a fresh valid record through the no-follow opened-inode protocol", _finish_jsonl(
            state,
            target_lines=state.target_lines + ("new-record",),
            append_attempted=True,
            events=state.events + ("cache-hit-size-matches",) + _append_protocol_events(mutation),
        )
        return


def jsonl_symlinks_are_never_appended_through_or_allowed_to_modify_the_victim(state: JsonlState) -> bool:
    if not state.terminal or state.case != "target-symlink":
        return True
    return state.error == "symlink-refused" and not state.append_attempted and state.victim_lines == ("original",) and "append-through-victim" not in state.events


def jsonl_read_errors_propagate_instead_of_becoming_empty_files(state: JsonlState) -> bool:
    if not state.terminal or state.case not in {"scan-permission-error", "compaction-read-error"}:
        return True
    return state.error != "" and not state.truncated_to_empty and "rewrite-empty" not in state.events


def jsonl_append_uses_nofollow_fstat_write_fsync_chmod_and_finally_close(state: JsonlState) -> bool:
    if not state.terminal or not state.append_attempted or state.case == "target-symlink":
        return True
    required = ["open-nofollow", "fstat-regular-file", "write-record"]
    if state.case != "append-write-error":
        required.extend(["fsync-opened-inode", "fchmod-0600-opened-inode"])
    required.append("close-in-finally")
    positions = []
    for event in required:
        if event not in state.events:
            return False
        positions.append(state.events.index(event))
    return positions == sorted(positions)


def stale_jsonl_cache_scans_before_append_and_compaction_keeps_the_newest_tail(state: JsonlState) -> bool:
    if not state.terminal:
        return True
    if state.case == "regular-stale-dirty":
        if not state.scan_performed or not state.dirty_sanitized or "scan-valid-json-lines" not in state.events or "write-record" not in state.events:
            return False
        return state.events.index("scan-valid-json-lines") < state.events.index("write-record")
    if state.case == "compaction-success":
        return state.compacted and state.kept_lines == ("new-record",) and state.target_lines == ("new-record",) and "cache-mirror-refreshed" in state.events
    return True


def fmt_jsonl(state: JsonlState) -> str:
    return f"jsonl-nofollow[{state.case}, step={state.step}, lines={len(state.target_lines)}, err={state.error or '-'}]"


# ── Harness ─────────────────────────────────────────────────────────────


def _revocation_check(invariant: str, predicate, mutation: RevocationMutation = "none"):
    return bfs_check(
        model=REVOCATION_MODEL if mutation == "none" else f"{REVOCATION_MODEL}/{mutation}",
        invariant=invariant,
        initial=REVOCATION_INITIAL,
        successors=lambda state: revocation_steps(state, mutation),
        holds=predicate,
    )


def _inbox_check(invariant: str, predicate, mutation: InboxMutation = "none"):
    return bfs_check(
        model=INBOX_MODEL if mutation == "none" else f"{INBOX_MODEL}/{mutation}",
        invariant=invariant,
        initial=INBOX_INITIAL,
        successors=lambda state: inbox_steps(state, mutation),
        holds=predicate,
    )


def _jsonl_check(invariant: str, predicate, mutation: JsonlMutation = "none"):
    return bfs_check(
        model=JSONL_MODEL if mutation == "none" else f"{JSONL_MODEL}/{mutation}",
        invariant=invariant,
        initial=JSONL_INITIAL,
        successors=lambda state: jsonl_steps(state, mutation),
        holds=predicate,
    )


REVOCATION_SPECS = (
    ("malformed or duplicate revocation rows fail closed", malformed_or_duplicate_revocation_rows_fail_closed),
    ("failed revocation removal restores the exact key before error propagation", failed_revocation_removal_restores_the_exact_key_before_error_propagation),
    ("revocation eviction remains fail closed through overflow markers", revocation_eviction_remains_fail_closed_through_overflow_markers),
    ("exact revocation rows do not cross conversation scope without overflow", exact_revocation_rows_do_not_cross_conversation_scope_without_overflow),
)

INBOX_SPECS = (
    ("inbox cursor ordering is enforced for v2 and v3 snapshots", inbox_cursor_ordering_is_enforced_for_v2_and_v3_snapshots),
    ("inbox message sequences are unique inside the retained cursor window", inbox_message_sequences_are_unique_inside_the_retained_cursor_window),
    ("inbox numeric sequence fields are safe nonnegative integers", inbox_numeric_sequence_fields_are_safe_nonnegative_integers),
    ("valid inbox snapshots load exactly and plaintext v2 is marked for compaction", valid_inbox_snapshots_load_exactly_and_plaintext_v2_is_marked_for_compaction),
)

JSONL_SPECS = (
    ("JSONL symlinks are never appended through or allowed to modify the victim", jsonl_symlinks_are_never_appended_through_or_allowed_to_modify_the_victim),
    ("JSONL read errors propagate instead of becoming empty files", jsonl_read_errors_propagate_instead_of_becoming_empty_files),
    ("JSONL append uses nofollow fstat write fsync chmod and finally close", jsonl_append_uses_nofollow_fstat_write_fsync_chmod_and_finally_close),
    ("stale JSONL cache scans before append and compaction keeps the newest tail", stale_jsonl_cache_scans_before_append_and_compaction_keeps_the_newest_tail),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [(_revocation_check(name, predicate), fmt_revocation, "proved") for name, predicate in REVOCATION_SPECS]
        checks.extend((_inbox_check(name, predicate), fmt_inbox, "proved") for name, predicate in INBOX_SPECS)
        checks.extend((_jsonl_check(name, predicate), fmt_jsonl, "proved") for name, predicate in JSONL_SPECS)
        return checks

    revocation_variants = (
        ("load-accepts-invalid-or-duplicates", "mutation accepting malformed or duplicate revocation rows breaks fail-closed loading", malformed_or_duplicate_revocation_rows_fail_closed),
        ("remove-rollback-missing", "mutation omitting revocation removal rollback silently unrevokes a member", failed_revocation_removal_restores_the_exact_key_before_error_propagation),
        ("eviction-drops-silently", "mutation dropping evicted revocation rows silently reopens exact-member access", revocation_eviction_remains_fail_closed_through_overflow_markers),
        ("exact-entry-applies-globally", "mutation applying exact revocation rows globally over-revokes other conversations", exact_revocation_rows_do_not_cross_conversation_scope_without_overflow),
    )
    inbox_variants = (
        ("ordering-unchecked", "mutation disabling cursor ordering accepts impossible inbox snapshots", inbox_cursor_ordering_is_enforced_for_v2_and_v3_snapshots),
        ("duplicate-seq-accepted", "mutation accepting duplicate inbox sequence numbers replays cursor positions", inbox_message_sequences_are_unique_inside_the_retained_cursor_window),
        ("unsafe-seq-accepted", "mutation accepting unsafe inbox sequence numbers breaks exact cursor arithmetic", inbox_numeric_sequence_fields_are_safe_nonnegative_integers),
        ("idseq-unchecked", "mutation accepting unsafe id-record sequence references corrupts dedupe replay", inbox_numeric_sequence_fields_are_safe_nonnegative_integers),
    )
    jsonl_variants = (
        ("follows-symlink", "mutation following symlinks appends attacker-controlled JSONL into the victim", jsonl_symlinks_are_never_appended_through_or_allowed_to_modify_the_victim),
        ("swallow-read-errors", "mutation swallowing JSONL read errors rewrites real state as empty", jsonl_read_errors_propagate_instead_of_becoming_empty_files),
        ("append-protocol-skipped", "mutation skipping the no-follow append protocol reopens inode and handle hygiene gaps", jsonl_append_uses_nofollow_fstat_write_fsync_chmod_and_finally_close),
        ("scan-skipped-on-mismatch", "mutation trusting a stale JSONL cache appends on top of unscanned dirty state", stale_jsonl_cache_scans_before_append_and_compaction_keeps_the_newest_tail),
    )

    checks = []
    for mutation, invariant, predicate in revocation_variants:
        checks.append((_revocation_check(invariant, predicate, mutation), fmt_revocation, "counterexample"))
    for mutation, invariant, predicate in inbox_variants:
        checks.append((_inbox_check(invariant, predicate, mutation), fmt_inbox, "counterexample"))
    for mutation, invariant, predicate in jsonl_variants:
        checks.append((_jsonl_check(invariant, predicate, mutation), fmt_jsonl, "counterexample"))
    return checks
