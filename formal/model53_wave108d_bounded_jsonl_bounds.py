"""Model 53 — Wave 108D bounded JSONL cache, write-chain, and compaction bounds.

Grounding in Wave 108D (PR #334) on origin/main:

- ``workers/xmtp-member/src/boundedJsonl.ts`` keeps at most
  ``MAX_BOUNDED_JSONL_TRACKED_FILES = 256`` cached file-size/line-count entries.
  Both cache hits and insertions refresh recency; overflow evicts the oldest
  entry in that recency order.
- Appends for one resolved path are chained through ``writeChains``.  The model
  covers the security-relevant consequence: two appends to the same file cannot
  enter their scan/append/compaction critical section concurrently.
- Each append validates positive bounds, scans and rewrites dirty JSONL when the
  cached byte count is stale, hardens the parent directory, and delegates the
  record append to ``appendStateFileNoFollow``: one no-follow handle is fstat-
  validated, written, fsynced, permission-repaired on that opened inode, and
  closed in ``finally``.  Over-limit files are compacted to the newest valid
  tail within half the configured line/byte budgets.

Finite scope and honesty boundary: filesystem bytes are represented by line and
byte counts, not complete Unicode/JSON content.  The production cache coherence
probe is the file size; a same-size external edit is outside this finite model
because the production code does not claim content hashing or mtime comparison.
Compaction fixtures use uniform representative record sizes.  That abstraction
is sufficient for the boundedness, ordering, cleanup, and cache-mirror safety
properties proved here, but it is not a proof of JSON parsing correctness.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

LRU_MODEL = "wave108d-bounded-jsonl-256-lru-cache-boundary"
CHAIN_MODEL = "wave108d-bounded-jsonl-per-file-write-chain-boundary"
APPEND_MODEL = "wave108d-bounded-jsonl-append-scan-fsync-compaction-boundary"

LruMutation = Literal["none", "capacity-unbounded", "evict-newest", "hit-does-not-refresh"]
ChainMutation = Literal["none", "chain-removed", "tail-not-cleaned"]
AppendMutation = Literal[
    "none",
    "scan-on-mismatch-skipped",
    "invalid-lines-kept",
    "fsync-omitted",
    "close-omitted",
    "compaction-skipped",
    "oldest-tail-kept",
]

MAX_TRACKED_FILES = 256
DEFAULT_MAX_LINES = 1_000
DEFAULT_MAX_BYTES = 1024 * 1024


# ── Machine 1: 256-entry LRU tracked-file cache ─────────────────────────

LRU_CASES = {
    "fill-exact": tuple(f"k{i}" for i in range(1, MAX_TRACKED_FILES + 1)),
    "overflow-cold": tuple(f"k{i}" for i in range(1, MAX_TRACKED_FILES + 2)),
    "hit-refresh-overflow": tuple(f"k{i}" for i in range(1, MAX_TRACKED_FILES + 1)) + ("k1", f"k{MAX_TRACKED_FILES + 1}"),
    "rewrite-existing-no-growth": tuple(f"k{i}" for i in range(1, MAX_TRACKED_FILES + 1)) + ("k100", "k100"),
    "overflow-twice": tuple(f"k{i}" for i in range(1, MAX_TRACKED_FILES + 3)),
}


@dataclass(frozen=True)
class LruState:
    case: str
    step: int = 0
    cache: tuple[str, ...] = ()
    terminal: bool = False
    events: tuple[str, ...] = ()


LRU_INITIAL = tuple(LruState(case) for case in LRU_CASES)


def _remember(cache: tuple[str, ...], key: str, mutation: LruMutation) -> tuple[str, ...]:
    if key in cache and mutation != "hit-does-not-refresh":
        cache = tuple(item for item in cache if item != key) + (key,)
    elif key not in cache:
        cache = cache + (key,)

    if mutation == "capacity-unbounded":
        return cache
    while len(cache) > MAX_TRACKED_FILES:
        if mutation == "evict-newest":
            cache = cache[:-1]
        else:
            cache = cache[1:]
    return cache


def lru_steps(state: LruState, mutation: LruMutation) -> Iterable[tuple[str, LruState]]:
    if state.terminal:
        return
    operations = LRU_CASES[state.case]
    if state.step >= len(operations):
        yield "finish the bounded JSONL cache fixture", replace(state, terminal=True)
        return
    key = operations[state.step]
    before = state.cache
    after = _remember(before, key, mutation)
    action = "refresh existing tracked file in recency order" if key in before else "remember a newly scanned tracked file"
    yield action, replace(
        state,
        step=state.step + 1,
        cache=after,
        terminal=state.step + 1 == len(operations),
        events=state.events + (f"remember:{key}",),
    )


def bounded_jsonl_cache_never_exceeds_256_tracked_files(state: LruState) -> bool:
    return len(state.cache) <= MAX_TRACKED_FILES


def bounded_jsonl_cache_hit_refreshes_recency_before_eviction(state: LruState) -> bool:
    if not state.terminal or state.case != "hit-refresh-overflow":
        return True
    return "k1" in state.cache and "k2" not in state.cache and state.cache[-1] == f"k{MAX_TRACKED_FILES + 1}"


def bounded_jsonl_overflow_evicts_oldest_and_retains_newest(state: LruState) -> bool:
    if not state.terminal:
        return True
    if state.case == "overflow-cold":
        return "k1" not in state.cache and f"k{MAX_TRACKED_FILES + 1}" in state.cache and len(state.cache) == MAX_TRACKED_FILES
    if state.case == "overflow-twice":
        return "k1" not in state.cache and "k2" not in state.cache and f"k{MAX_TRACKED_FILES + 2}" in state.cache and len(state.cache) == MAX_TRACKED_FILES
    return True


def bounded_jsonl_remembering_existing_keys_never_duplicates_or_grows_the_cache(state: LruState) -> bool:
    if not state.terminal or state.case != "rewrite-existing-no-growth":
        return True
    return len(state.cache) == MAX_TRACKED_FILES and len(set(state.cache)) == len(state.cache) and state.cache[-1] == "k100"


def fmt_lru(state: LruState) -> str:
    return f"jsonl-lru[{state.case}, step={state.step}, size={len(state.cache)}, tail={state.cache[-3:]}]"


# ── Machine 2: per-resolved-path write chain serialization ──────────────


@dataclass(frozen=True)
class ChainState:
    stage_a: str = "queued"  # queued / scan / append / compact / done
    stage_b: str = "waiting"  # waiting / queued / scan / append / compact / done
    active_a: bool = False
    active_b: bool = False
    terminal: bool = False
    chain_entry_present: bool = True
    events: tuple[str, ...] = ()


CHAIN_INITIAL = (ChainState(),)
_CHAIN_ORDER = ("scan", "append", "compact", "done")


def _advance_chain(stage: str) -> str:
    return _CHAIN_ORDER[_CHAIN_ORDER.index(stage) + 1]


def chain_steps(state: ChainState, mutation: ChainMutation) -> Iterable[tuple[str, ChainState]]:
    if state.terminal:
        return

    if state.stage_a == "queued":
        yield "first same-path append enters the serialized critical section", replace(
            state,
            stage_a="scan",
            active_a=True,
            events=state.events + ("enter:a",),
        )
        return

    if state.stage_a in {"scan", "append", "compact"}:
        nxt = _advance_chain(state.stage_a)
        yield f"first append advances through {state.stage_a}", replace(
            state,
            stage_a=nxt,
            active_a=nxt != "done",
            events=state.events + ((f"{state.stage_a}:a",) if nxt != "done" else (f"{state.stage_a}:a", "exit:a")),
        )
        if mutation == "chain-removed" and state.stage_b == "waiting":
            yield "mutation: the unchained second append enters while the first is still active", replace(
                state,
                stage_b="scan",
                active_b=True,
                events=state.events + ("overlap-enter:b",),
            )
        return

    if state.stage_b in {"waiting", "queued"} and state.stage_a == "done":
        yield "second same-path append enters only after the first chained append finished", replace(
            state,
            stage_b="scan",
            active_b=True,
            events=state.events + ("enter:b",),
        )
        return

    if state.stage_b in {"scan", "append", "compact"}:
        nxt = _advance_chain(state.stage_b)
        yield f"second append advances through {state.stage_b}", replace(
            state,
            stage_b=nxt,
            active_b=nxt != "done",
            events=state.events + ((f"{state.stage_b}:b",) if nxt != "done" else (f"{state.stage_b}:b", "exit:b")),
        )
        return

    if state.stage_a == "done" and state.stage_b == "done":
        clean = mutation != "tail-not-cleaned"
        yield "the final chained tail removes the per-file write-chain entry", replace(
            state,
            terminal=True,
            chain_entry_present=not clean,
            events=state.events + (("chain-tail-deleted",) if clean else ("mutation-chain-tail-leaked",)),
        )


def same_file_jsonl_append_critical_sections_never_overlap(state: ChainState) -> bool:
    return not (state.active_a and state.active_b)


def chained_second_jsonl_append_starts_only_after_first_finishes(state: ChainState) -> bool:
    if state.stage_b in {"scan", "append", "compact", "done"} and state.stage_a != "done":
        return False
    if "enter:b" in state.events and "exit:a" not in state.events[: state.events.index("enter:b")]:
        return False
    return True


def completed_jsonl_write_chains_do_not_leak_the_per_file_tail_entry(state: ChainState) -> bool:
    if not state.terminal:
        return True
    return state.stage_a == "done" and state.stage_b == "done" and not state.chain_entry_present


def fmt_chain(state: ChainState) -> str:
    return f"jsonl-chain[a={state.stage_a}:{'active' if state.active_a else 'idle'}, b={state.stage_b}:{'active' if state.active_b else 'idle'}, entry={state.chain_entry_present}]"


# ── Machine 3: scan, append, fsync, close, and bounded compaction ───────

# case -> (initial valid lines, initial bytes, cache matches disk, dirty invalid lines,
#          record bytes, outcome, compaction kept lines, compaction kept bytes)
APPEND_CASES = {
    "cache-hit-small": (10, 200, True, False, 20, "success", 0, 0),
    "stale-dirty-invalid": (8, 160, False, True, 20, "success", 0, 0),
    "line-cap-compaction": (DEFAULT_MAX_LINES, 20_000, True, False, 20, "success", 500, 10_000),
    "byte-cap-compaction": (10, DEFAULT_MAX_BYTES - 10, True, False, 32, "success", 5, 300_000),
    "oversize-record-compaction": (1, 20, True, False, DEFAULT_MAX_BYTES, "success", 0, 0),
    "write-error-closes": (10, 200, True, False, 20, "write-error", 0, 0),
    "sync-error-closes": (10, 200, True, False, 20, "sync-error", 0, 0),
}


@dataclass(frozen=True)
class AppendState:
    case: str
    stage: str = "entry"  # entry / prepared / hardened / opened / written / synced / closed / compacting / terminal
    terminal: bool = False
    lines: int = 0
    bytes_count: int = 0
    cache_lines: int = 0
    cache_bytes: int = 0
    invalid_lines_remaining: bool = False
    scan_performed: bool = False
    sanitized_before_append: bool = False
    dir_hardened: bool = False
    file_mode_hardened: bool = False
    handle_open: bool = False
    handle_closed: bool = False
    append_written: bool = False
    fsynced: bool = False
    compacted: bool = False
    kept_newest_tail: bool = False
    outcome: str = ""
    events: tuple[str, ...] = ()


APPEND_INITIAL = tuple(
    AppendState(case, lines=lines, bytes_count=bytes_count, cache_lines=lines if matches else 0, cache_bytes=bytes_count if matches else 0, invalid_lines_remaining=dirty)
    for case, (lines, bytes_count, matches, dirty, _record, _outcome, _kept_lines, _kept_bytes) in APPEND_CASES.items()
)


def append_steps(state: AppendState, mutation: AppendMutation) -> Iterable[tuple[str, AppendState]]:
    if state.terminal:
        return
    _lines, _bytes, matches, dirty, record_bytes, outcome, kept_lines, kept_bytes = APPEND_CASES[state.case]

    if state.stage == "entry":
        scan_needed = (not matches) and mutation != "scan-on-mismatch-skipped"
        invalid_remaining = dirty and (not scan_needed or mutation == "invalid-lines-kept")
        events = state.events + ("validate-positive-bounds", "serialize-json-record", "enter-write-chain")
        if scan_needed:
            events += ("scan-valid-json-lines",)
            if dirty and mutation != "invalid-lines-kept":
                events += ("securely-rewrite-dirty-jsonl-before-append",)
        yield "validate options, scan stale cache state, and sanitize dirty JSONL before appending", replace(
            state,
            stage="prepared",
            scan_performed=scan_needed,
            sanitized_before_append=scan_needed and dirty and mutation != "invalid-lines-kept",
            invalid_lines_remaining=invalid_remaining,
            cache_lines=state.lines if scan_needed else state.cache_lines,
            cache_bytes=state.bytes_count if scan_needed else state.cache_bytes,
            events=events,
        )
        return

    if state.stage == "prepared":
        yield "harden the parent directory and open one no-follow append handle", replace(
            state,
            stage="opened",
            dir_hardened=True,
            handle_open=True,
            events=state.events + ("mkdir-chmod-parent-0700", "open-append-handle-nofollow-0600", "fstat-regular-open-inode"),
        )
        return

    if state.stage == "opened":
        if outcome == "write-error":
            yield "a write failure still enters the finally close path", replace(
                state,
                stage="written",
                append_written=False,
                outcome="write-error",
                events=state.events + ("write-record-error",),
            )
            return
        fsync = mutation != "fsync-omitted"
        events = state.events + ("write-record",)
        if outcome == "sync-error":
            yield "a sync failure still enters the finally close path", replace(
                state,
                stage="written",
                append_written=True,
                fsynced=False,
                outcome="sync-error",
                events=events + ("fsync-error",),
            )
            return
        yield "write the JSON record and fsync the same append handle before close", replace(
            state,
            stage="written",
            append_written=True,
            fsynced=fsync,
            file_mode_hardened=fsync,
            outcome="success",
            events=events + (("fsync-append-handle", "fchmod-open-file-0600") if fsync else ("mutation-fsync-omitted",)),
        )
        return

    if state.stage == "written":
        close = mutation != "close-omitted"
        post_lines = state.cache_lines + (1 if state.append_written else 0)
        post_bytes = state.cache_bytes + (record_bytes if state.append_written else 0)
        yield "close the append handle in finally before considering compaction", replace(
            state,
            stage="closed",
            handle_open=not close,
            handle_closed=close,
            lines=post_lines,
            bytes_count=post_bytes,
            cache_lines=post_lines,
            cache_bytes=post_bytes,
            events=state.events + (("close-append-handle",) if close else ("mutation-close-omitted",)),
        )
        return

    if state.stage == "closed":
        if state.outcome != "success":
            yield "the failed append terminates after finally cleanup without compaction", replace(
                state,
                stage="terminal",
                terminal=True,
                events=state.events + ("propagate-append-error",),
            )
            return
        needs_compaction = state.lines > DEFAULT_MAX_LINES or state.bytes_count > DEFAULT_MAX_BYTES
        if needs_compaction and mutation != "compaction-skipped":
            yield "an over-limit append is compacted to the newest valid half-budget tail", replace(
                state,
                stage="terminal",
                terminal=True,
                lines=kept_lines,
                bytes_count=kept_bytes,
                cache_lines=kept_lines,
                cache_bytes=kept_bytes,
                compacted=True,
                kept_newest_tail=mutation != "oldest-tail-kept",
                invalid_lines_remaining=False,
                events=state.events + ("read-valid-json-lines", "fit-newest-tail", "atomic-compaction-rewrite", "refresh-cache"),
            )
            return
        yield "an in-limit append refreshes the cache and finishes without compaction", replace(
            state,
            stage="terminal",
            terminal=True,
            compacted=False,
            kept_newest_tail=True,
            events=state.events + (("mutation-compaction-skipped",) if needs_compaction else ("no-compaction-needed",)) + ("refresh-cache",),
        )


def jsonl_append_handle_is_closed_on_success_and_error_paths(state: AppendState) -> bool:
    if not state.terminal:
        return True
    return state.handle_closed and not state.handle_open


def successful_jsonl_append_writes_and_fsyncs_before_close(state: AppendState) -> bool:
    if not state.terminal or state.outcome != "success":
        return True
    try:
        write_index = state.events.index("write-record")
        sync_index = state.events.index("fsync-append-handle")
        close_index = state.events.index("close-append-handle")
    except ValueError:
        return False
    return state.append_written and state.fsynced and write_index < sync_index < close_index


def stale_or_dirty_jsonl_state_is_scanned_and_sanitized_before_append(state: AppendState) -> bool:
    _lines, _bytes, matches, dirty, _record, outcome, _kept_lines, _kept_bytes = APPEND_CASES[state.case]
    if not state.terminal or outcome != "success" or (matches and not dirty):
        return True
    if not state.scan_performed or state.invalid_lines_remaining:
        return False
    if dirty and not state.sanitized_before_append:
        return False
    if "write-record" not in state.events:
        return False
    scan_index = state.events.index("scan-valid-json-lines") if "scan-valid-json-lines" in state.events else 10**9
    write_index = state.events.index("write-record")
    return scan_index < write_index


def terminal_jsonl_files_respect_line_byte_and_newest_tail_compaction_bounds(state: AppendState) -> bool:
    if not state.terminal or state.outcome != "success":
        return True
    if state.lines > DEFAULT_MAX_LINES or state.bytes_count > DEFAULT_MAX_BYTES:
        return False
    if state.compacted:
        return (
            state.lines <= max(1, DEFAULT_MAX_LINES // 2)
            and state.bytes_count <= max(1, DEFAULT_MAX_BYTES // 2)
            and state.kept_newest_tail
        )
    return True


def jsonl_cache_mirrors_the_terminal_valid_line_and_byte_counts(state: AppendState) -> bool:
    if not state.terminal or state.outcome != "success":
        return True
    return state.cache_lines == state.lines and state.cache_bytes == state.bytes_count and not state.invalid_lines_remaining


def fmt_append(state: AppendState) -> str:
    return (
        f"jsonl-append[{state.case}/{state.stage}, lines={state.lines}, bytes={state.bytes_count}, "
        f"cache={state.cache_lines}/{state.cache_bytes}, open={state.handle_open}, closed={state.handle_closed}]"
    )


# ── Harness ─────────────────────────────────────────────────────────────


def _lru_check(invariant: str, predicate, mutation: LruMutation = "none"):
    return bfs_check(
        model=LRU_MODEL if mutation == "none" else f"{LRU_MODEL}/{mutation}",
        invariant=invariant,
        initial=LRU_INITIAL,
        successors=lambda state: lru_steps(state, mutation),
        holds=predicate,
    )


def _chain_check(invariant: str, predicate, mutation: ChainMutation = "none"):
    return bfs_check(
        model=CHAIN_MODEL if mutation == "none" else f"{CHAIN_MODEL}/{mutation}",
        invariant=invariant,
        initial=CHAIN_INITIAL,
        successors=lambda state: chain_steps(state, mutation),
        holds=predicate,
    )


def _append_check(invariant: str, predicate, mutation: AppendMutation = "none"):
    return bfs_check(
        model=APPEND_MODEL if mutation == "none" else f"{APPEND_MODEL}/{mutation}",
        invariant=invariant,
        initial=APPEND_INITIAL,
        successors=lambda state: append_steps(state, mutation),
        holds=predicate,
    )


LRU_SPECS = (
    ("bounded JSONL cache never exceeds 256 tracked files", bounded_jsonl_cache_never_exceeds_256_tracked_files),
    ("bounded JSONL cache hit refreshes recency before eviction", bounded_jsonl_cache_hit_refreshes_recency_before_eviction),
    ("bounded JSONL overflow evicts oldest and retains newest", bounded_jsonl_overflow_evicts_oldest_and_retains_newest),
    ("remembering existing JSONL keys never duplicates or grows the cache", bounded_jsonl_remembering_existing_keys_never_duplicates_or_grows_the_cache),
)

CHAIN_SPECS = (
    ("same-file JSONL append critical sections never overlap", same_file_jsonl_append_critical_sections_never_overlap),
    ("chained second JSONL append starts only after first finishes", chained_second_jsonl_append_starts_only_after_first_finishes),
    ("completed JSONL write chains do not leak the per-file tail entry", completed_jsonl_write_chains_do_not_leak_the_per_file_tail_entry),
)

APPEND_SPECS = (
    ("JSONL append handle is closed on success and error paths", jsonl_append_handle_is_closed_on_success_and_error_paths),
    ("successful JSONL append writes and fsyncs before close", successful_jsonl_append_writes_and_fsyncs_before_close),
    ("stale or dirty JSONL state is scanned and sanitized before append", stale_or_dirty_jsonl_state_is_scanned_and_sanitized_before_append),
    ("terminal JSONL files respect line byte and newest-tail compaction bounds", terminal_jsonl_files_respect_line_byte_and_newest_tail_compaction_bounds),
    ("JSONL cache mirrors the terminal valid line and byte counts", jsonl_cache_mirrors_the_terminal_valid_line_and_byte_counts),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [(_lru_check(name, predicate), fmt_lru, "proved") for name, predicate in LRU_SPECS]
        checks.extend((_chain_check(name, predicate), fmt_chain, "proved") for name, predicate in CHAIN_SPECS)
        checks.extend((_append_check(name, predicate), fmt_append, "proved") for name, predicate in APPEND_SPECS)
        return checks

    lru_variants = (
        ("capacity-unbounded", "mutation removing the tracked-file cap grows beyond 256 entries", bounded_jsonl_cache_never_exceeds_256_tracked_files),
        ("evict-newest", "mutation evicting the newest entry breaks oldest-first eviction", bounded_jsonl_overflow_evicts_oldest_and_retains_newest),
        ("hit-does-not-refresh", "mutation not refreshing cache hits evicts a recently used file", bounded_jsonl_cache_hit_refreshes_recency_before_eviction),
    )
    chain_variants = (
        ("chain-removed", "mutation removing the write chain overlaps same-file critical sections", same_file_jsonl_append_critical_sections_never_overlap),
        ("tail-not-cleaned", "mutation retaining the write-chain tail leaks per-file lifecycle state", completed_jsonl_write_chains_do_not_leak_the_per_file_tail_entry),
    )
    append_variants = (
        ("scan-on-mismatch-skipped", "mutation skipping the stale-size scan leaves dirty JSONL state in place", stale_or_dirty_jsonl_state_is_scanned_and_sanitized_before_append),
        ("invalid-lines-kept", "mutation keeping invalid lines defeats pre-append sanitization", stale_or_dirty_jsonl_state_is_scanned_and_sanitized_before_append),
        ("fsync-omitted", "mutation omitting fsync breaks the durable append ordering", successful_jsonl_append_writes_and_fsyncs_before_close),
        ("close-omitted", "mutation omitting finally close leaks the append handle", jsonl_append_handle_is_closed_on_success_and_error_paths),
        ("compaction-skipped", "mutation skipping compaction leaves the JSONL file over budget", terminal_jsonl_files_respect_line_byte_and_newest_tail_compaction_bounds),
        ("oldest-tail-kept", "mutation retaining the oldest tail violates newest-tail compaction", terminal_jsonl_files_respect_line_byte_and_newest_tail_compaction_bounds),
    )

    checks = []
    for mutation, invariant, predicate in lru_variants:
        checks.append((_lru_check(invariant, predicate, mutation), fmt_lru, "counterexample"))
    for mutation, invariant, predicate in chain_variants:
        checks.append((_chain_check(invariant, predicate, mutation), fmt_chain, "counterexample"))
    for mutation, invariant, predicate in append_variants:
        checks.append((_append_check(invariant, predicate, mutation), fmt_append, "counterexample"))
    return checks
