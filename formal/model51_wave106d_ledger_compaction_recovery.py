"""Model 51 — Wave 106D ledger compaction orphan cleanup and append ordering.

Grounding in Wave 106D (PR #328): ``workers/xmtp-member/src/ledger.ts`` names
compaction temporary files ``<ledger>.compact-<pid>-<timestamp>``.  Before every
chained append it removes a matching temporary name unless the encoded process
is alive and the encoded timestamp is inside the 60 second active window.  The
cleanup is best-effort, ordered before ``lastChainedEntry`` and before the
max-entry compaction decision.  Partial temporary bytes are never chain input.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

CLEAN_MODEL = "wave106d-ledger-compaction-owner-window-artifact-cleanup"
APPEND_MODEL = "wave106d-ledger-cleanup-before-head-compaction-append-order"

CleanMutation = Literal["none", "cleanup-deletes-live-fresh", "cleanup-keeps-dead-stale"]
AppendMutation = Literal["none", "cleanup-after-append", "temp-content-in-chain"]

ACTIVE_MS = 60_000


# ── Machine 1: exact owner/time-window artifact classifier ──


@dataclass(frozen=True)
class TempArtifact:
    key: str
    matching: bool
    pid_alive: bool
    age_ms: int


CLEAN_FIXTURE = (
    TempArtifact("dead-fresh", True, False, 1_000),
    TempArtifact("dead-stale", True, False, 120_000),
    TempArtifact("live-fresh", True, True, 1_000),
    TempArtifact("live-stale", True, True, 120_000),
    TempArtifact("bad-suffix", False, False, 120_000),
    TempArtifact("unrelated", False, False, 120_000),
)
EXPECTED_REMOVED = frozenset(("dead-fresh", "dead-stale", "live-stale"))


@dataclass(frozen=True)
class CleanState:
    remaining: tuple[TempArtifact, ...] = CLEAN_FIXTURE
    removed: frozenset[str] = frozenset()
    terminal: bool = False


CLEAN_INITIAL = (CleanState(),)


def _clean_real(item: TempArtifact) -> bool:
    return item.matching and not (item.pid_alive and item.age_ms <= ACTIVE_MS)


def _clean_steps(state: CleanState, mutation: CleanMutation) -> Iterable[tuple[str, CleanState]]:
    if state.terminal:
        return
    if not state.remaining:
        yield "finish best-effort compaction artifact cleanup", replace(state, terminal=True)
        return
    item = state.remaining[0]
    remove = _clean_real(item)
    if mutation == "cleanup-deletes-live-fresh" and item.key == "live-fresh":
        remove = True
    if mutation == "cleanup-keeps-dead-stale" and item.key in {"dead-fresh", "dead-stale", "live-stale"}:
        remove = False
    yield ("remove" if remove else "preserve") + f" {item.key} by pid liveness and the 60 second window", replace(
        state,
        remaining=state.remaining[1:],
        removed=state.removed | ({item.key} if remove else frozenset()),
    )


def compaction_cleanup_exactly_preserves_live_fresh_and_unrelated_but_removes_dead_or_old(state: CleanState) -> bool:
    if "live-fresh" in state.removed or "bad-suffix" in state.removed or "unrelated" in state.removed:
        return False
    return not state.terminal or state.removed == EXPECTED_REMOVED


def fmt_clean(state: CleanState) -> str:
    return f"ledgerclean[remaining={len(state.remaining)}, removed={sorted(state.removed)}]"


# ── Machine 2: cleanup/head/compaction/append ordering ──


@dataclass(frozen=True)
class AppendFixture:
    chained_before: int
    max_entries: int
    keep_entries: int


APPEND_CASES = {
    "below-limit": AppendFixture(2, 4, 2),
    "compaction-needed": AppendFixture(4, 4, 2),
}


@dataclass(frozen=True)
class AppendState:
    scenario: str
    stage: str = "cleanup"  # cleanup / head / append / terminal
    terminal: bool = False
    events: tuple[str, ...] = ()
    dead_temp_present: bool = True
    live_temp_present: bool = True
    cleanup_done: bool = False
    head_read: bool = False
    compacted: bool = False
    appended: bool = False
    chain_entries: tuple[str, ...] = ()
    chain_seqs: tuple[int, ...] = ()
    temp_bytes_in_chain: bool = False
    verified_before_compaction: bool = False


def _append_initial() -> tuple[AppendState, ...]:
    out = []
    for case, fixture in APPEND_CASES.items():
        out.append(AppendState(
            scenario=case,
            chain_entries=tuple(f"e{i}" for i in range(fixture.chained_before)),
            chain_seqs=tuple(range(1, fixture.chained_before + 1)),
        ))
    return tuple(out)


APPEND_INITIAL = _append_initial()


def _append_steps(state: AppendState, mutation: AppendMutation) -> Iterable[tuple[str, AppendState]]:
    if state.terminal:
        return
    fixture = APPEND_CASES[state.scenario]

    if mutation == "cleanup-after-append" and not state.appended:
        yield "mutation: append before orphan cleanup", replace(
            state,
            stage="cleanup",
            appended=True,
            chain_entries=state.chain_entries + ("new",),
            chain_seqs=state.chain_seqs + (state.chain_seqs[-1] + 1,),
            events=state.events + ("append-before-cleanup",),
        )
        return

    if state.stage == "cleanup":
        yield "remove dead or old compaction orphans while preserving the live fresh temporary file", replace(
            state,
            stage="head",
            cleanup_done=True,
            dead_temp_present=False,
            events=state.events + ("cleanup-compaction-artifacts", "remove-dead-or-old-temp", "preserve-live-fresh-temp"),
        )
        return

    if state.stage == "head":
        yield "read the last chained entry only after orphan cleanup", replace(
            state,
            stage="append",
            head_read=True,
            events=state.events + ("lastChainedEntry-after-cleanup",),
        )
        return

    if state.stage == "append":
        needs_compaction = len(state.chain_entries) + 1 > fixture.max_entries
        entries = state.chain_entries
        seqs = state.chain_seqs
        events = state.events
        compacted = state.compacted
        verified = state.verified_before_compaction
        if needs_compaction and not compacted:
            keep = fixture.keep_entries
            base_seq = seqs[-keep - 1]
            entries = (f"base@{base_seq}",) + entries[-keep:]
            seqs = seqs[-keep:]
            events += ("verify-chain-before-compaction", "write-complete-compact-temp", "atomic-rename-compaction")
            compacted = True
            verified = True
        poison = mutation == "temp-content-in-chain"
        new_entry = "partial-temp-bytes" if poison else "new"
        yield "append exactly one newly chained entry after cleanup and any verified compaction", replace(
            state,
            stage="terminal",
            terminal=True,
            compacted=compacted,
            verified_before_compaction=verified,
            appended=True,
            chain_entries=entries + (new_entry,),
            chain_seqs=seqs + (seqs[-1] + 1,),
            temp_bytes_in_chain=poison,
            events=events + ("append-new-chained-entry",),
        )


def cleanup_runs_before_head_read_compaction_decision_and_append(state: AppendState) -> bool:
    events = state.events
    if "lastChainedEntry-after-cleanup" in events and "cleanup-compaction-artifacts" not in events[:events.index("lastChainedEntry-after-cleanup")]:
        return False
    if "append-new-chained-entry" in events and "cleanup-compaction-artifacts" not in events[:events.index("append-new-chained-entry")]:
        return False
    return "append-before-cleanup" not in events


def orphan_partial_compaction_temp_bytes_never_enter_the_chained_ledger(state: AppendState) -> bool:
    return not state.temp_bytes_in_chain and "partial-temp-bytes" not in state.chain_entries


def post_append_chain_is_sequential_bounded_and_compaction_is_verified_before_rewrite(state: AppendState) -> bool:
    if not state.terminal:
        return True
    fixture = APPEND_CASES[state.scenario]
    if len(state.chain_entries) > fixture.max_entries:
        return False
    if any(left >= right for left, right in zip(state.chain_seqs, state.chain_seqs[1:])):
        return False
    if state.compacted and not state.verified_before_compaction:
        return False
    return state.appended and state.chain_seqs[-1] == fixture.chained_before + 1


def dead_or_old_orphans_are_removed_while_live_fresh_temp_survives_append(state: AppendState) -> bool:
    if not state.terminal:
        return True
    return not state.dead_temp_present and state.live_temp_present


def fmt_append(state: AppendState) -> str:
    return (
        f"ledgerappend[{state.scenario}/{state.stage}, n={len(state.chain_entries)}, seq={state.chain_seqs[-1] if state.chain_seqs else 0}, "
        f"compact={state.compacted}, tempchain={state.temp_bytes_in_chain}]"
    )


# ── Harness ──


def _clean_check(invariant: str, predicate, mutation: CleanMutation = "none"):
    return bfs_check(
        model=CLEAN_MODEL if mutation == "none" else f"{CLEAN_MODEL}/{mutation}",
        invariant=invariant,
        initial=CLEAN_INITIAL,
        successors=lambda state: _clean_steps(state, mutation),
        holds=predicate,
    )


def _append_check(invariant: str, predicate, mutation: AppendMutation = "none"):
    return bfs_check(
        model=APPEND_MODEL if mutation == "none" else f"{APPEND_MODEL}/{mutation}",
        invariant=invariant,
        initial=APPEND_INITIAL,
        successors=lambda state: _append_steps(state, mutation),
        holds=predicate,
    )


CLEAN_SPECS = (
    ("compaction cleanup exactly preserves live fresh and unrelated but removes dead or old", compaction_cleanup_exactly_preserves_live_fresh_and_unrelated_but_removes_dead_or_old),
)

APPEND_SPECS = (
    ("cleanup runs before head read compaction decision and append", cleanup_runs_before_head_read_compaction_decision_and_append),
    ("orphan partial compaction temp bytes never enter the chained ledger", orphan_partial_compaction_temp_bytes_never_enter_the_chained_ledger),
    ("post append chain is sequential bounded and compaction is verified before rewrite", post_append_chain_is_sequential_bounded_and_compaction_is_verified_before_rewrite),
    ("dead or old orphans are removed while live fresh temp survives append", dead_or_old_orphans_are_removed_while_live_fresh_temp_survives_append),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [(_clean_check(name, predicate), fmt_clean, "proved") for name, predicate in CLEAN_SPECS]
        checks.extend((_append_check(name, predicate), fmt_append, "proved") for name, predicate in APPEND_SPECS)
        return checks
    checks = []
    for mutation, invariant in (
        ("cleanup-deletes-live-fresh", "mutation deleting a live fresh compaction temp races its active writer"),
        ("cleanup-keeps-dead-stale", "mutation preserving dead or old compaction temps fails crash recovery"),
    ):
        checks.append((_clean_check(invariant, compaction_cleanup_exactly_preserves_live_fresh_and_unrelated_but_removes_dead_or_old, mutation), fmt_clean, "counterexample"))
    for mutation, invariant, predicate in (
        ("cleanup-after-append", "mutation appending before cleanup breaks the crash-recovery ordering", cleanup_runs_before_head_read_compaction_decision_and_append),
        ("temp-content-in-chain", "mutation treating temp bytes as chain input corrupts the ledger", orphan_partial_compaction_temp_bytes_never_enter_the_chained_ledger),
    ):
        checks.append((_append_check(invariant, predicate, mutation), fmt_append, "counterexample"))
    return checks
