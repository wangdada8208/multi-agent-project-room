"""Model 55 — Wave 110D ledger append, compaction, and verification boundaries.

Grounding in Wave 110D (PR #341) on origin/main:

- ``workers/xmtp-member/src/ledger.ts`` serializes same-path ``appendLedger``
  calls by resolved path, strips caller-supplied ``seq``/``prev_hash``/
  ``entry_hash`` fields, and regenerates them from the file's current chained
  head before a no-follow append.
- Compaction first verifies the existing chain, requires the seat base signer,
  writes a signed first-line ``ledger_base`` plus the retained suffix through a
  secure temporary file, renames it into place, and chmods the result.
- ``readLedger`` admits only object entries and excludes base rows; primitive
  valid JSON values are malformed rows rather than legacy entries.
- ``verifyLedger`` preserves physical line numbers across blank and malformed
  rows, accepts a base only as a well-formed first line with the expected signer
  and valid signature, and cleanup removes only inactive matching compaction
  artifacts.

Finite scope: hashes are abstract deterministic labels keyed by writer and
sequence.  The race models two appenders for one resolved path with atomic
read-head/write steps; file bytes, PID reuse, cryptography, and timestamped temp
names are represented by boundary classes rather than OS-dependent detail.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

MODEL = "wave110d-ledger-append-compaction-verification-boundary"

Mutation = Literal[
    "none",
    "queue-removed",
    "caller-chain-fields-accepted",
    "compact-without-verify",
    "compaction-skips-base-or-rename",
    "primitive-as-legacy",
    "base-anywhere-or-unsigned",
    "artifact-delete-active-foreign",
]

GENESIS = "GENESIS"
WRITERS = ("A", "B")

# entry tuple: (writer, seq, prev_hash, entry_hash)
Entry = tuple[str, int, str, str]

CASES = (
    "append-race-two-writers",
    "caller-chain-fields",
    "compact-unverified",
    "compact-valid",
    "lines-mixed",
    "base-valid-first",
    "base-second",
    "base-bad-signer",
    "base-bad-signature",
    "artifacts-cleanup",
)


@dataclass(frozen=True)
class LedgerState:
    case: str
    terminal: bool = False
    pc_a: str = "waiting"
    pc_b: str = "waiting"
    active: tuple[str, ...] = ()
    saw_seq_a: int = 0
    saw_seq_b: int = 0
    saw_hash_a: str = ""
    saw_hash_b: str = ""
    head_seq: int = 0
    head_hash: str = GENESIS
    entries: tuple[Entry, ...] = ()
    accepted: bool = False
    error: str = ""
    rewrite_occurred: bool = False
    base_first: bool = False
    retained_suffix: tuple[str, ...] = ()
    issues: tuple[tuple[str, int], ...] = ()
    entry_lines: tuple[int, ...] = ()
    legacy_entries: int = 0
    artifacts_removed: tuple[str, ...] = ()
    events: tuple[str, ...] = ()


INITIAL = tuple(LedgerState(case) for case in CASES)


def _finish(state: LedgerState, **updates) -> LedgerState:
    return replace(state, terminal=True, **updates)


def _pc(state: LedgerState, writer: str) -> str:
    return state.pc_a if writer == "A" else state.pc_b


def _with_pc(state: LedgerState, writer: str, pc: str, **updates) -> LedgerState:
    if writer == "A":
        return replace(state, pc_a=pc, **updates)
    return replace(state, pc_b=pc, **updates)


def _append_writer_steps(state: LedgerState, writer: str, mutation: Mutation) -> Iterable[tuple[str, LedgerState]]:
    pc = _pc(state, writer)
    if pc == "waiting":
        if mutation != "queue-removed" and state.active:
            return
        yield f"{writer} enters the resolved-path ledger append chain", _with_pc(
            state,
            writer,
            "critical",
            active=tuple(sorted(state.active + (writer,))),
            events=state.events + (f"enter:{writer}",),
        )
        return

    if pc == "critical":
        updates = {
            "events": state.events + (f"read-head:{writer}:seq{state.head_seq}",),
        }
        if writer == "A":
            updates["saw_seq_a"] = state.head_seq
            updates["saw_hash_a"] = state.head_hash
        else:
            updates["saw_seq_b"] = state.head_seq
            updates["saw_hash_b"] = state.head_hash
        yield f"{writer} reads the current chained ledger head inside the serialized append", _with_pc(
            state,
            writer,
            "read",
            **updates,
        )
        return

    if pc != "read":
        return

    saw_seq = state.saw_seq_a if writer == "A" else state.saw_seq_b
    saw_hash = state.saw_hash_a if writer == "A" else state.saw_hash_b
    seq = saw_seq + 1
    entry_hash = f"h-{writer}-{seq}"
    entry = (writer, seq, saw_hash, entry_hash)
    entries = state.entries + (entry,)
    next_state = _with_pc(
        state,
        writer,
        "done",
        active=tuple(item for item in state.active if item != writer),
        entries=entries,
        head_seq=seq,
        head_hash=entry_hash,
        events=state.events + (f"strip-caller-chain-fields:{writer}", f"append-entry:{writer}:seq{seq}", f"exit:{writer}"),
    )
    yield f"{writer} appends regenerated chain fields and releases the same-path ledger chain", replace(
        next_state,
        terminal=next_state.pc_a == "done" and next_state.pc_b == "done" and not next_state.active,
    )


def _caller_chain_case(state: LedgerState, mutation: Mutation) -> Iterable[tuple[str, LedgerState]]:
    if mutation == "caller-chain-fields-accepted":
        entry = ("caller", 99, "attacker-prev", "attacker-hash")
        yield "mutation: trust caller-supplied chain fields instead of regenerating them", _finish(
            state,
            entries=(entry,),
            head_seq=99,
            head_hash="attacker-hash",
            events=("mutation-caller-chain-fields-accepted",),
        )
        return
    entry = ("caller", 1, GENESIS, "h-caller-1")
    yield "discard caller chain fields and regenerate seq prev_hash and entry_hash from the real head", _finish(
        state,
        entries=(entry,),
        head_seq=1,
        head_hash="h-caller-1",
        events=("strip-caller-chain-fields", "append-entry:seq1"),
    )


def _compaction_case(state: LedgerState, mutation: Mutation) -> Iterable[tuple[str, LedgerState]]:
    if state.case == "compact-unverified":
        if mutation == "compact-without-verify":
            yield "mutation: compact an unverified ledger and rewrite it anyway", _finish(
                state,
                rewrite_occurred=True,
                base_first=True,
                events=("mutation-compact-without-verify", "rewrite-ledger"),
            )
            return
        yield "refuse compaction when the pre-compaction chain does not verify", _finish(
            state,
            error="ledger_compaction_refused_unverified_chain",
            events=("verify-ledger-failed", "refuse-before-rewrite"),
        )
        return

    if mutation == "compaction-skips-base-or-rename":
        yield "mutation: compact without a first signed base or atomic rename boundary", _finish(
            state,
            rewrite_occurred=True,
            base_first=False,
            retained_suffix=("r1", "r2"),
            events=("verify-ledger-ok", "mutation-direct-rewrite"),
        )
        return
    yield "verify sign the base write the retained suffix atomically rename and chmod", _finish(
        state,
        rewrite_occurred=True,
        base_first=True,
        retained_suffix=("r1", "r2"),
        events=("verify-ledger-ok", "sign-ledger-base", "write-secure-temp", "rename-temp", "chmod-0600"),
    )


def _lines_case(state: LedgerState, mutation: Mutation) -> Iterable[tuple[str, LedgerState]]:
    if mutation == "primitive-as-legacy":
        yield "mutation: count primitive valid JSON rows as legacy ledger entries", _finish(
            state,
            issues=(("malformed_line", 3),),
            entry_lines=(1, 2, 5),
            legacy_entries=1,
            events=("mutation-primitive-as-legacy",),
        )
        return
    yield "classify corrupt and primitive rows as malformed while preserving physical entry line numbers", _finish(
        state,
        issues=(("malformed_line", 3), ("malformed_line", 4)),
        entry_lines=(1, 5),
        legacy_entries=0,
        events=("line1-object-entry", "line3-malformed", "line4-primitive-malformed", "line5-object-entry"),
    )


def _base_case(state: LedgerState, mutation: Mutation) -> Iterable[tuple[str, LedgerState]]:
    valid = state.case == "base-valid-first"
    if mutation == "base-anywhere-or-unsigned":
        yield "mutation: accept a misplaced unsigned or wrong-signer ledger base", _finish(
            state,
            accepted=True,
            events=("mutation-base-anywhere-or-unsigned",),
        )
        return
    yield "accept ledger base only as a well-formed first line signed by the expected seat", _finish(
        state,
        accepted=valid,
        error="" if valid else "invalid_base",
        events=("base-first-wellformed-accepted" if valid else "base-rejected"),
    )


def _artifacts_case(state: LedgerState, mutation: Mutation) -> Iterable[tuple[str, LedgerState]]:
    removed = ("active-fresh", "stale-dead", "foreign-name") if mutation == "artifact-delete-active-foreign" else ("stale-dead",)
    action = "mutation: delete active and foreign compaction artifacts" if mutation == "artifact-delete-active-foreign" else "remove only inactive matching compaction temp artifacts"
    yield action, _finish(
        state,
        artifacts_removed=removed,
        events=tuple(f"remove:{name}" for name in removed),
    )


def ledger_steps(state: LedgerState, mutation: Mutation) -> Iterable[tuple[str, LedgerState]]:
    if state.terminal:
        return
    if state.case == "append-race-two-writers":
        for writer in WRITERS:
            yield from _append_writer_steps(state, writer, mutation)
        return
    if state.case == "caller-chain-fields":
        yield from _caller_chain_case(state, mutation)
        return
    if state.case.startswith("compact-"):
        yield from _compaction_case(state, mutation)
        return
    if state.case == "lines-mixed":
        yield from _lines_case(state, mutation)
        return
    if state.case.startswith("base-"):
        yield from _base_case(state, mutation)
        return
    yield from _artifacts_case(state, mutation)


def same_path_appends_are_serialized_and_never_fork_chain_sequence(state: LedgerState) -> bool:
    if state.case != "append-race-two-writers":
        return True
    if len(state.active) > 1:
        return False
    seqs = [entry[1] for entry in state.entries]
    if len(seqs) != len(set(seqs)):
        return False
    expected_prev = GENESIS
    expected_seq = 1
    for _writer, seq, prev, _entry_hash in sorted(state.entries, key=lambda item: item[1]):
        if seq != expected_seq or prev != expected_prev:
            return False
        expected_prev = _entry_hash
        expected_seq += 1
    if not state.terminal:
        return True
    return len(state.entries) == 2 and state.head_seq == 2


def caller_supplied_chain_fields_are_discarded_and_regenerated(state: LedgerState) -> bool:
    if not state.terminal or state.case != "caller-chain-fields":
        return True
    return state.entries == (("caller", 1, GENESIS, "h-caller-1"),) and state.head_seq == 1 and state.head_hash == "h-caller-1"


def compaction_refuses_unverified_chain_without_rewrite(state: LedgerState) -> bool:
    if not state.terminal or state.case != "compact-unverified":
        return True
    return state.error == "ledger_compaction_refused_unverified_chain" and not state.rewrite_occurred


def successful_compaction_writes_signed_base_first_retained_suffix_atomically(state: LedgerState) -> bool:
    if not state.terminal or state.case != "compact-valid":
        return True
    required = ("verify-ledger-ok", "sign-ledger-base", "write-secure-temp", "rename-temp", "chmod-0600")
    return (
        state.rewrite_occurred
        and state.base_first
        and state.retained_suffix == ("r1", "r2")
        and state.events == required
    )


def primitive_and_corrupt_rows_are_malformed_and_entry_line_numbers_stay_physical(state: LedgerState) -> bool:
    if not state.terminal or state.case != "lines-mixed":
        return True
    return (
        state.issues == (("malformed_line", 3), ("malformed_line", 4))
        and state.entry_lines == (1, 5)
        and state.legacy_entries == 0
    )


def ledger_base_requires_first_line_expected_signer_and_valid_signature(state: LedgerState) -> bool:
    if not state.terminal or not state.case.startswith("base-"):
        return True
    if state.case == "base-valid-first":
        return state.accepted and not state.error
    return not state.accepted and state.error == "invalid_base"


def compaction_artifact_cleanup_removes_only_inactive_matching_temp_files(state: LedgerState) -> bool:
    if not state.terminal or state.case != "artifacts-cleanup":
        return True
    return state.artifacts_removed == ("stale-dead",)


def fmt_ledger(state: LedgerState) -> str:
    return f"ledger[{state.case}, entries={len(state.entries)}, active={state.active}, err={state.error or '-'}]"


def _check(invariant: str, predicate, mutation: Mutation = "none"):
    return bfs_check(
        model=MODEL if mutation == "none" else f"{MODEL}/{mutation}",
        invariant=invariant,
        initial=INITIAL,
        successors=lambda state: ledger_steps(state, mutation),
        holds=predicate,
    )


SPECS = (
    ("same path appends are serialized and never fork chain sequence", same_path_appends_are_serialized_and_never_fork_chain_sequence),
    ("caller supplied chain fields are discarded and regenerated", caller_supplied_chain_fields_are_discarded_and_regenerated),
    ("compaction refuses unverified chain without rewrite", compaction_refuses_unverified_chain_without_rewrite),
    ("successful compaction writes signed base first retained suffix atomically", successful_compaction_writes_signed_base_first_retained_suffix_atomically),
    ("primitive and corrupt rows are malformed and entry line numbers stay physical", primitive_and_corrupt_rows_are_malformed_and_entry_line_numbers_stay_physical),
    ("ledger base requires first line expected signer and valid signature", ledger_base_requires_first_line_expected_signer_and_valid_signature),
    ("compaction artifact cleanup removes only inactive matching temp files", compaction_artifact_cleanup_removes_only_inactive_matching_temp_files),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        return [(_check(name, predicate), fmt_ledger, "proved") for name, predicate in SPECS]

    variants = (
        ("queue-removed", "mutation removing the same-path append chain forks ledger sequence ownership", same_path_appends_are_serialized_and_never_fork_chain_sequence),
        ("caller-chain-fields-accepted", "mutation trusting caller chain fields lets callers forge ledger history links", caller_supplied_chain_fields_are_discarded_and_regenerated),
        ("compact-without-verify", "mutation compacting an unverified chain launders tampered ledger history", compaction_refuses_unverified_chain_without_rewrite),
        ("compaction-skips-base-or-rename", "mutation skipping signed base or atomic rename breaks compaction crash and anchor boundaries", successful_compaction_writes_signed_base_first_retained_suffix_atomically),
        ("primitive-as-legacy", "mutation treating primitive rows as legacy entries hides malformed ledger data", primitive_and_corrupt_rows_are_malformed_and_entry_line_numbers_stay_physical),
        ("base-anywhere-or-unsigned", "mutation accepting misplaced or unsigned bases forges compaction trust anchors", ledger_base_requires_first_line_expected_signer_and_valid_signature),
        ("artifact-delete-active-foreign", "mutation deleting active or foreign compaction artifacts destroys live recovery evidence", compaction_artifact_cleanup_removes_only_inactive_matching_temp_files),
    )
    return [(_check(invariant, predicate, mutation), fmt_ledger, "counterexample") for mutation, invariant, predicate in variants]
