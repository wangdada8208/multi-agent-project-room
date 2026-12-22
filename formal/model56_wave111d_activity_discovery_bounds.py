"""Model 56 — Wave 111D activity-sync, discovery-cache, and redaction bounds.

Grounding in Wave 111D (PR #344) on origin/main:

- ``helper/activitySync.ts`` removes cursors for seats that disappeared before
  each sync round, reads ledger checkpoints through ``readStateFileNoFollow``
  with a 64 KiB cap, and advances cursors only after successful Hub uploads.
  Activity batches are sorted, integer-sequenced, hash-carrying, and capped at
  50 entries per seat.
- ``secureFile.ts`` opens state files with ``O_NOFOLLOW``, validates the opened
  object with ``fstat``, rejects non-regular files and over-cap bytes, and
  returns ``null`` only for a missing file.
- ``helper/agentScanCache.ts`` rejects NaN, infinite, and negative TTLs, uses a
  monotonic clock, deduplicates same-generation scans, and prevents stale scan
  generations from overwriting invalidated state.
- ``helper/discoverAssistants.ts`` computes remaining probe budget from
  ``performance.now`` and fails unresolved slots closed as not installed.
- ``helper/knownAgents.ts`` redacts secrets and drops absolute-path-bearing
  discovery text while preserving bounded relative model names.

Finite scope: file contents, Hub responses, TTL values, and clock readings are
finite labels.  The model checks ordering and fail-closed ownership boundaries;
it does not parse real ledger signatures or execute local CLI probes.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

SYNC_MODEL = "wave111d-activity-sync-retired-cursor-upload-cursor-boundary"
CHECKPOINT_MODEL = "wave111d-ledger-checkpoint-nofollow-64k-read-boundary"
SCAN_CACHE_MODEL = "wave111d-agent-scan-cache-ttl-generation-inflight-boundary"
DISCOVERY_MODEL = "wave111d-assistant-discovery-monotonic-budget-failclosed-boundary"
SANITIZE_MODEL = "wave111d-discovered-text-secret-and-absolute-path-redaction"

# ── Machine 1: activity/checkpoint sync cursors and bounded safe batches ──

# case -> kind
SYNC_CASES = {
    "retired-cursor-cleaned": "retired",
    "checkpoint-fresh-success": "cp-success",
    "checkpoint-upload-fails": "cp-failure",
    "checkpoint-stale": "cp-stale",
    "checkpoint-invalid-shape": "cp-invalid",
    "activity-55-success": "act-success-55",
    "activity-upload-fails": "act-failure",
    "activity-malformed-skipped": "act-malformed",
}

SyncMutation = Literal[
    "none",
    "retired-cursors-retained",
    "cursor-advances-before-upload",
    "activity-batch-unbounded",
    "params-included",
    "invalid-checkpoint-reported",
]


@dataclass(frozen=True)
class SyncState:
    case: str
    terminal: bool = False
    cleanup_done: bool = False
    retired_checkpoint_cursor_present: bool = True
    retired_activity_cursor_present: bool = True
    checkpoint_reported: bool = False
    checkpoint_cursor: int = 5
    activity_reported_count: int = 0
    activity_cursor: int = 0
    batch_sorted: bool = True
    malformed_excluded: bool = True
    metadata_only: bool = True
    events: tuple[str, ...] = ()


SYNC_INITIAL = tuple(SyncState(case) for case in SYNC_CASES)


def sync_steps(state: SyncState, mutation: SyncMutation) -> Iterable[tuple[str, SyncState]]:
    if state.terminal:
        return
    kind = SYNC_CASES[state.case]
    cleanup = mutation != "retired-cursors-retained"
    events = ["list-live-seats"]
    if cleanup:
        events.append("delete-retired-seat-cursors-before-sync")
    else:
        events.append("mutation-retired-cursors-retained")

    checkpoint_reported = False
    checkpoint_cursor = 5
    activity_count = 0
    activity_cursor = 0
    sorted_batch = True
    malformed_excluded = True
    metadata_only = mutation != "params-included"

    if kind == "cp-success":
        valid = mutation != "invalid-checkpoint-reported"
        checkpoint_reported = valid
        events.append("read-nofollow-checkpoint-64k")
        if valid:
            events.append("report-checkpoint-upload-success")
            if mutation == "cursor-advances-before-upload":
                events.insert(len(events) - 1, "mutation-checkpoint-cursor-before-upload")
            checkpoint_cursor = 10
        else:
            events.append("mutation-invalid-checkpoint-reported")
            checkpoint_cursor = 10 if mutation == "cursor-advances-before-upload" else 5
    elif kind == "cp-failure":
        events.extend(["read-nofollow-checkpoint-64k", "report-checkpoint-upload-failure"])
        checkpoint_reported = True
        checkpoint_cursor = 10 if mutation == "cursor-advances-before-upload" else 5
    elif kind == "cp-stale":
        events.extend(["read-nofollow-checkpoint-64k", "checkpoint-head-seq-not-newer-no-upload"])
    elif kind == "cp-invalid":
        if mutation == "invalid-checkpoint-reported":
            checkpoint_reported = True
            checkpoint_cursor = 10
            events.append("mutation-invalid-checkpoint-reported")
        else:
            events.extend(["read-nofollow-checkpoint-64k", "invalid-checkpoint-shape-no-upload"])

    if kind.startswith("act-"):
        events.append("read-ledgerEntries")
        if kind == "act-success-55":
            activity_count = 55 if mutation == "activity-batch-unbounded" else 50
            events.append("sort-integer-seq-and-require-entry-hash")
            events.append("cap-activity-batch-50" if mutation != "activity-batch-unbounded" else "mutation-activity-batch-unbounded")
            events.append("report-activity-upload-success")
            if mutation == "cursor-advances-before-upload":
                events.insert(len(events) - 1, "mutation-activity-cursor-before-upload")
            activity_cursor = activity_count
        elif kind == "act-failure":
            activity_count = 3
            events.extend(["sort-integer-seq-and-require-entry-hash", "report-activity-upload-failure"])
            activity_cursor = 3 if mutation == "cursor-advances-before-upload" else 0
        elif kind == "act-malformed":
            activity_count = 2
            activity_cursor = 2
            malformed_excluded = True
            events.extend(["skip-noninteger-or-hashless-ledger-entries", "report-activity-upload-success"])
        if not metadata_only:
            events.append("mutation-params-or-body-included")
        else:
            events.append("safe-activity-metadata-only")

    yield "finish one activity sync round independently per seat", replace(
        state,
        terminal=True,
        cleanup_done=cleanup,
        retired_checkpoint_cursor_present=not cleanup,
        retired_activity_cursor_present=not cleanup,
        checkpoint_reported=checkpoint_reported,
        checkpoint_cursor=checkpoint_cursor,
        activity_reported_count=activity_count,
        activity_cursor=activity_cursor,
        batch_sorted=sorted_batch,
        malformed_excluded=malformed_excluded,
        metadata_only=metadata_only,
        events=tuple(events),
    )


def retired_seat_cursors_are_deleted_before_each_sync_round(state: SyncState) -> bool:
    if not state.terminal:
        return True
    return state.cleanup_done and not state.retired_checkpoint_cursor_present and not state.retired_activity_cursor_present


def checkpoint_cursor_advances_only_after_successful_hub_upload(state: SyncState) -> bool:
    if not state.terminal:
        return True
    if SYNC_CASES[state.case] == "cp-failure":
        return state.checkpoint_cursor == 5
    if SYNC_CASES[state.case] == "cp-success":
        return state.checkpoint_cursor == 10 and "report-checkpoint-upload-success" in state.events and "mutation-checkpoint-cursor-before-upload" not in state.events
    return True


def invalid_or_stale_checkpoints_are_not_reported_and_do_not_advance(state: SyncState) -> bool:
    if not state.terminal or SYNC_CASES[state.case] not in {"cp-stale", "cp-invalid"}:
        return True
    return not state.checkpoint_reported and state.checkpoint_cursor == 5


def activity_cursor_advances_only_after_successful_hub_upload(state: SyncState) -> bool:
    if not state.terminal:
        return True
    if SYNC_CASES[state.case] == "act-failure":
        return state.activity_cursor == 0
    if SYNC_CASES[state.case] == "act-success-55":
        return state.activity_cursor == 50 and "report-activity-upload-success" in state.events and "mutation-activity-cursor-before-upload" not in state.events
    return True


def activity_batches_are_sorted_integer_hashed_and_capped_at_50(state: SyncState) -> bool:
    if not state.terminal or not SYNC_CASES[state.case].startswith("act-"):
        return True
    return state.activity_reported_count <= 50 and state.batch_sorted and state.malformed_excluded


def activity_uploads_contain_safe_metadata_without_params_or_bodies(state: SyncState) -> bool:
    if not state.terminal or not SYNC_CASES[state.case].startswith("act-"):
        return True
    return state.metadata_only and "safe-activity-metadata-only" in state.events


def fmt_sync(state: SyncState) -> str:
    return f"sync[{state.case}, cp={state.checkpoint_cursor}, act={state.activity_cursor}/{state.activity_reported_count}]"


# ── Machine 2: no-follow bounded checkpoint reads ─────────────────────────

# case -> object kind
CHECKPOINT_CASES = {
    "missing-file": "missing",
    "regular-small": "regular-small",
    "regular-oversize": "regular-oversize",
    "symlink": "symlink",
    "fifo": "fifo",
    "directory": "directory",
}

CheckpointMutation = Literal[
    "none",
    "follows-symlink",
    "skips-fstat",
    "unbounded-read",
]


@dataclass(frozen=True)
class CheckpointReadState:
    case: str
    terminal: bool = False
    outcome: str = ""
    opened_nofollow: bool = False
    fstat_checked: bool = False
    content_read: bool = False
    parsed_checkpoint: bool = False
    rejected: bool = False
    events: tuple[str, ...] = ()


CHECKPOINT_INITIAL = tuple(CheckpointReadState(case) for case in CHECKPOINT_CASES)


def checkpoint_read_steps(state: CheckpointReadState, mutation: CheckpointMutation) -> Iterable[tuple[str, CheckpointReadState]]:
    if state.terminal:
        return
    kind = CHECKPOINT_CASES[state.case]
    if kind == "missing":
        yield "return null for an absent checkpoint without treating it as corruption", replace(
            state,
            terminal=True,
            outcome="null",
            opened_nofollow=True,
            events=("open-no-follow-enoent", "return-null"),
        )
        return
    if kind == "symlink" and mutation != "follows-symlink":
        yield "reject a symlink checkpoint at open time through O_NOFOLLOW", replace(
            state,
            terminal=True,
            outcome="error",
            opened_nofollow=True,
            rejected=True,
            events=("open-no-follow-eloop", "reject-symlink-before-read"),
        )
        return

    events = ["open-no-follow" if mutation != "follows-symlink" else "mutation-follow-symlink"]
    nonregular = kind in {"fifo", "directory"}
    oversize = kind == "regular-oversize"
    fstat = mutation != "skips-fstat"
    events.append("fstat-opened-object" if fstat else "mutation-skip-fstat")
    if nonregular and fstat:
        yield "reject a nonregular checkpoint object before reading content", replace(
            state,
            terminal=True,
            outcome="error",
            opened_nofollow=mutation != "follows-symlink",
            fstat_checked=True,
            rejected=True,
            events=tuple(events + ["reject-nonregular-before-read"]),
        )
        return
    if oversize and mutation != "unbounded-read":
        yield "reject an over-cap checkpoint before parsing or uploading it", replace(
            state,
            terminal=True,
            outcome="error",
            opened_nofollow=mutation != "follows-symlink",
            fstat_checked=fstat,
            rejected=True,
            events=tuple(events + ["size-exceeds-64k", "reject-before-content-parse"]),
        )
        return

    events.append("read-content")
    if oversize:
        events.append("mutation-unbounded-read")
    yield "read only a regular bounded checkpoint file after no-follow open and fstat", replace(
        state,
        terminal=True,
        outcome="object",
        opened_nofollow=mutation != "follows-symlink",
        fstat_checked=fstat,
        content_read=True,
        parsed_checkpoint=True,
        events=tuple(events),
    )


def checkpoint_symlinks_and_nonregular_objects_fail_before_content_read(state: CheckpointReadState) -> bool:
    if not state.terminal or CHECKPOINT_CASES[state.case] not in {"symlink", "fifo", "directory"}:
        return True
    return state.rejected and not state.content_read and not state.parsed_checkpoint


def checkpoint_oversize_files_fail_closed_before_parse_or_upload(state: CheckpointReadState) -> bool:
    if not state.terminal or state.case != "regular-oversize":
        return True
    return state.rejected and not state.content_read and not state.parsed_checkpoint


def missing_checkpoint_is_null_not_a_sync_failure_or_object(state: CheckpointReadState) -> bool:
    if not state.terminal or state.case != "missing-file":
        return True
    return state.outcome == "null" and not state.content_read and not state.parsed_checkpoint and not state.rejected


def checkpoint_content_read_requires_nofollow_open_and_fstat(state: CheckpointReadState) -> bool:
    if not state.terminal or not state.content_read:
        return True
    return state.opened_nofollow and state.fstat_checked


def fmt_checkpoint(state: CheckpointReadState) -> str:
    return f"checkpoint[{state.case}, outcome={state.outcome or '-'}, read={state.content_read}, rejected={state.rejected}]"


# ── Machine 3: scan-cache TTL validation, generation, and in-flight reuse ──

SCAN_CASES = {
    "ttl-negative": "invalid-ttl",
    "ttl-nan": "invalid-ttl",
    "ttl-infinity": "invalid-ttl",
    "ttl-zero": "valid-ttl",
    "ttl-positive": "valid-ttl",
    "fresh-cache": "fresh",
    "stale-cache": "stale",
    "invalidate-during-flight": "invalidate",
    "concurrent-read": "concurrent",
}

ScanCacheMutation = Literal[
    "none",
    "invalid-ttl-accepted",
    "stale-generation-overwrites",
    "duplicate-inflight-scan",
    "stale-read-blocks",
]


@dataclass(frozen=True)
class ScanCacheState:
    case: str
    terminal: bool = False
    constructor_rejected: bool = False
    cache_created: bool = False
    scan_count: int = 0
    returned_snapshot: bool = False
    background_refresh: bool = False
    stale_write_blocked: bool = False
    shared_inflight: bool = False
    blocked_on_refresh: bool = False
    events: tuple[str, ...] = ()


SCAN_INITIAL = tuple(ScanCacheState(case) for case in SCAN_CASES)


def scan_cache_steps(state: ScanCacheState, mutation: ScanCacheMutation) -> Iterable[tuple[str, ScanCacheState]]:
    if state.terminal:
        return
    kind = SCAN_CASES[state.case]
    events: list[str] = []
    if kind == "invalid-ttl":
        if mutation == "invalid-ttl-accepted":
            yield "mutation: accept NaN infinite or negative TTL into the scan cache", replace(
                state,
                terminal=True,
                cache_created=True,
                events=("mutation-invalid-ttl-accepted",),
            )
            return
        yield "reject invalid scan-cache TTL before any cache state or scan is created", replace(
            state,
            terminal=True,
            constructor_rejected=True,
            events=("validate-finite-nonnegative-ttl", "throw-invalid-agent-scan-ttl"),
        )
        return
    if kind == "valid-ttl":
        yield "accept finite nonnegative TTL including zero and create the cache", replace(
            state,
            terminal=True,
            cache_created=True,
            events=("validate-finite-nonnegative-ttl", "create-agent-scan-cache"),
        )
        return

    events.append("validate-finite-nonnegative-ttl")
    scan_count = 0
    returned_snapshot = False
    background = False
    stale_blocked = False
    shared = False
    blocked = False
    if kind == "fresh":
        returned_snapshot = True
        events.append("fresh-snapshot-within-ttl-returned-without-scan")
    elif kind == "stale":
        scan_count = 1
        returned_snapshot = True
        background = True
        blocked = mutation == "stale-read-blocks"
        events.append("stale-snapshot-returned" if not blocked else "mutation-stale-read-blocks")
        events.append("background-refresh-started")
    elif kind == "invalidate":
        scan_count = 1
        stale_blocked = mutation != "stale-generation-overwrites"
        events.append("invalidate-increments-generation")
        events.append("stale-generation-completion-discarded" if stale_blocked else "mutation-stale-generation-overwrites")
    elif kind == "concurrent":
        scan_count = 2 if mutation == "duplicate-inflight-scan" else 1
        shared = scan_count == 1
        events.append("same-generation-inflight-shared" if shared else "mutation-duplicate-inflight-scan")

    yield "run the scan-cache lifecycle scenario", replace(
        state,
        terminal=True,
        cache_created=True,
        scan_count=scan_count,
        returned_snapshot=returned_snapshot,
        background_refresh=background,
        stale_write_blocked=stale_blocked,
        shared_inflight=shared,
        blocked_on_refresh=blocked,
        events=tuple(events),
    )


def invalid_scan_cache_ttls_fail_before_cache_creation(state: ScanCacheState) -> bool:
    if not state.terminal or SCAN_CASES[state.case] != "invalid-ttl":
        return True
    return state.constructor_rejected and not state.cache_created and state.scan_count == 0


def finite_nonnegative_scan_cache_ttls_are_accepted(state: ScanCacheState) -> bool:
    if not state.terminal or SCAN_CASES[state.case] != "valid-ttl":
        return True
    return state.cache_created and not state.constructor_rejected


def fresh_scan_snapshots_do_not_restart_scans(state: ScanCacheState) -> bool:
    if not state.terminal or state.case != "fresh-cache":
        return True
    return state.returned_snapshot and state.scan_count == 0


def stale_scan_snapshots_return_immediately_with_one_background_refresh(state: ScanCacheState) -> bool:
    if not state.terminal or state.case != "stale-cache":
        return True
    return state.returned_snapshot and state.background_refresh and state.scan_count == 1 and not state.blocked_on_refresh


def invalidated_scan_generations_cannot_overwrite_new_cache_state(state: ScanCacheState) -> bool:
    if not state.terminal or state.case != "invalidate-during-flight":
        return True
    return state.stale_write_blocked and "stale-generation-completion-discarded" in state.events


def same_generation_scan_reads_share_one_inflight_scan(state: ScanCacheState) -> bool:
    if not state.terminal or state.case != "concurrent-read":
        return True
    return state.scan_count == 1 and state.shared_inflight


def fmt_scan_cache(state: ScanCacheState) -> str:
    return f"scancache[{state.case}, scans={state.scan_count}, snapshot={state.returned_snapshot}, created={state.cache_created}]"


# ── Machine 4: monotonic discovery budgets and fail-closed slots ──────────

# case -> kind
DISCOVERY_CASES = {
    "fast-probe": "fast",
    "scan-timeout-no-executable": "scan-timeout",
    "near-budget-boundary": "near-budget",
    "negative-probe-timeout-config": "invalid-config",
    "nan-probe-timeout-config": "invalid-config",
    "total-timeout-unresolved": "total-timeout",
}

DiscoveryMutation = Literal[
    "none",
    "wall-clock-rollback",
    "negative-remaining-budget",
    "invalid-timeout-accepted",
    "total-budget-unbounded",
]


@dataclass(frozen=True)
class DiscoveryState:
    case: str
    terminal: bool = False
    probe_timeout: int = 0
    elapsed: int = 0
    version_budget: int = 0
    monotonic_clock: bool = True
    outcome: str = ""
    total_wait_bounded: bool = True
    events: tuple[str, ...] = ()


DISCOVERY_INITIAL = tuple(DiscoveryState(case) for case in DISCOVERY_CASES)


def discovery_steps(state: DiscoveryState, mutation: DiscoveryMutation) -> Iterable[tuple[str, DiscoveryState]]:
    if state.terminal:
        return
    kind = DISCOVERY_CASES[state.case]
    if kind == "invalid-config":
        if mutation == "invalid-timeout-accepted":
            yield "mutation: accept a negative or nonfinite probe timeout", replace(
                state,
                terminal=True,
                probe_timeout=-5,
                outcome="invalid-timeout-used",
                events=("mutation-invalid-timeout-accepted",),
            )
            return
        yield "fall back to the positive default probe timeout for invalid config", replace(
            state,
            terminal=True,
            probe_timeout=1500,
            outcome="default-timeout",
            events=("positiveTimeout-fallback-1500ms",),
        )
        return

    probe_timeout = 1500
    scan_elapsed = {"fast": 200, "scan-timeout": 1500, "near-budget": 1499, "total-timeout": 800}[kind]
    if mutation == "wall-clock-rollback":
        scan_elapsed = -100
    remaining = probe_timeout - scan_elapsed
    if mutation == "negative-remaining-budget":
        version_budget = 0
    else:
        version_budget = max(1, remaining)
    monotonic = mutation != "wall-clock-rollback"
    events = [
        "performance-now-start" if monotonic else "mutation-date-now-rollback",
        "find-executable-with-probe-budget",
        "performance-now-elapsed" if monotonic else "mutation-negative-elapsed",
    ]
    outcome = "ready"
    if kind == "scan-timeout":
        outcome = "not-installed"
        events.append("find-executable-timeout-fallback-null")
    elif kind == "total-timeout":
        outcome = "not-installed"
        if mutation == "total-budget-unbounded":
            outcome = "pending"
            events.append("mutation-total-budget-unbounded")
        else:
            events.append("total-timeout-unresolved-slot-fails-closed")
    else:
        events.append("version-probe-uses-remaining-budget")
    yield "finish one bounded assistant discovery probe", replace(
        state,
        terminal=True,
        probe_timeout=probe_timeout,
        elapsed=scan_elapsed,
        version_budget=version_budget,
        monotonic_clock=monotonic,
        outcome=outcome,
        total_wait_bounded=mutation != "total-budget-unbounded",
        events=tuple(events),
    )


def discovery_probe_timeouts_fall_back_to_positive_finite_defaults(state: DiscoveryState) -> bool:
    if not state.terminal or DISCOVERY_CASES[state.case] != "invalid-config":
        return True
    return state.probe_timeout == 1500 and state.outcome == "default-timeout"


def discovery_remaining_version_budget_is_positive_and_never_exceeds_probe_budget(state: DiscoveryState) -> bool:
    if not state.terminal or DISCOVERY_CASES[state.case] in {"invalid-config", "scan-timeout", "total-timeout"}:
        return True
    return 1 <= state.version_budget <= state.probe_timeout


def discovery_budget_uses_monotonic_performance_clock(state: DiscoveryState) -> bool:
    if not state.terminal or DISCOVERY_CASES[state.case] == "invalid-config":
        return True
    return state.monotonic_clock and "performance-now-start" in state.events and state.elapsed >= 0


def discovery_total_timeout_fails_unresolved_slots_closed_as_not_installed(state: DiscoveryState) -> bool:
    if not state.terminal or state.case != "total-timeout-unresolved":
        return True
    return state.total_wait_bounded and state.outcome == "not-installed" and "total-timeout-unresolved-slot-fails-closed" in state.events


def fmt_discovery(state: DiscoveryState) -> str:
    return f"discovery[{state.case}, budget={state.version_budget}/{state.probe_timeout}, outcome={state.outcome or '-'}]"


# ── Machine 5: discovered text secret and absolute-path redaction ─────────

# case -> (input kind, length)
SANITIZE_CASES = {
    "relative-model": ("relative", 32),
    "unix-path-middle": ("unix-absolute", 48),
    "unix-path-start": ("unix-absolute", 32),
    "home-path": ("home-absolute", 32),
    "windows-path": ("windows-absolute", 40),
    "secret-token": ("secret", 70),
    "control-text": ("control", 90),
    "long-relative-model": ("relative", 120),
}

SanitizeMutation = Literal[
    "none",
    "absolute-path-preserved",
    "secret-unredacted",
    "unbounded-text",
]


@dataclass(frozen=True)
class SanitizeState:
    case: str
    terminal: bool = False
    output_present: bool = False
    output_length: int = 0
    absolute_dropped: bool = False
    secret_redacted: bool = False
    cleaned: bool = False
    events: tuple[str, ...] = ()


SANITIZE_INITIAL = tuple(SanitizeState(case) for case in SANITIZE_CASES)


def sanitize_steps(state: SanitizeState, mutation: SanitizeMutation) -> Iterable[tuple[str, SanitizeState]]:
    if state.terminal:
        return
    kind, length = SANITIZE_CASES[state.case]
    events = ["redact-secrets", "clean-display-name"]
    secret_redacted = mutation != "secret-unredacted"
    if kind == "secret" and not secret_redacted:
        events.append("mutation-secret-unredacted")
    absolute = kind in {"unix-absolute", "home-absolute", "windows-absolute"}
    if absolute and mutation == "absolute-path-preserved":
        output_present = True
        absolute_dropped = False
        events.append("mutation-absolute-path-preserved")
    elif absolute:
        output_present = False
        absolute_dropped = True
        events.append("absolute-path-bearing-text-dropped")
    else:
        output_present = True
        absolute_dropped = False
        events.append("relative-model-name-preserved")
    output_length = length if mutation == "unbounded-text" else min(length, 80)
    if mutation == "unbounded-text":
        events.append("mutation-unbounded-text")
    yield "sanitize discovered text before local display or Hub heartbeat", replace(
        state,
        terminal=True,
        output_present=output_present,
        output_length=output_length if output_present else 0,
        absolute_dropped=absolute_dropped,
        secret_redacted=secret_redacted,
        cleaned=True,
        events=tuple(events),
    )


def discovered_absolute_path_text_is_dropped_entirely(state: SanitizeState) -> bool:
    if not state.terminal or SANITIZE_CASES[state.case][0] not in {"unix-absolute", "home-absolute", "windows-absolute"}:
        return True
    return not state.output_present and state.absolute_dropped


def discovered_relative_model_names_survive_bounded_to_80_chars(state: SanitizeState) -> bool:
    if not state.terminal or SANITIZE_CASES[state.case][0] != "relative":
        return True
    return state.output_present and 0 < state.output_length <= 80


def discovered_secret_bearing_text_is_redacted_before_output(state: SanitizeState) -> bool:
    if not state.terminal or state.case != "secret-token":
        return True
    return state.secret_redacted and "mutation-secret-unredacted" not in state.events


def discovered_control_and_long_text_is_cleaned_and_bounded(state: SanitizeState) -> bool:
    if not state.terminal or state.case not in {"control-text", "long-relative-model"}:
        return True
    return state.cleaned and state.output_length <= 80


def fmt_sanitize(state: SanitizeState) -> str:
    return f"sanitize[{state.case}, present={state.output_present}, len={state.output_length}]"


# ── Check wiring ───────────────────────────────────────────────────────────

def _check(model: str, invariant: str, initial, successors, predicate, mutation: str = "none"):
    return bfs_check(
        model=model if mutation == "none" else f"{model}/{mutation}",
        invariant=invariant,
        initial=initial,
        successors=lambda state: successors(state, mutation),
        holds=predicate,
    )


SYNC_SPECS = (
    ("retired seat cursors are deleted before each sync round", retired_seat_cursors_are_deleted_before_each_sync_round),
    ("checkpoint cursor advances only after successful Hub upload", checkpoint_cursor_advances_only_after_successful_hub_upload),
    ("invalid or stale checkpoints are not reported and do not advance", invalid_or_stale_checkpoints_are_not_reported_and_do_not_advance),
    ("activity cursor advances only after successful Hub upload", activity_cursor_advances_only_after_successful_hub_upload),
    ("activity batches are sorted integer hashed and capped at 50", activity_batches_are_sorted_integer_hashed_and_capped_at_50),
    ("activity uploads contain safe metadata without params or bodies", activity_uploads_contain_safe_metadata_without_params_or_bodies),
)

CHECKPOINT_SPECS = (
    ("checkpoint symlinks and nonregular objects fail before content read", checkpoint_symlinks_and_nonregular_objects_fail_before_content_read),
    ("checkpoint oversize files fail closed before parse or upload", checkpoint_oversize_files_fail_closed_before_parse_or_upload),
    ("missing checkpoint is null not a sync failure or object", missing_checkpoint_is_null_not_a_sync_failure_or_object),
    ("checkpoint content read requires nofollow open and fstat", checkpoint_content_read_requires_nofollow_open_and_fstat),
)

SCAN_SPECS = (
    ("invalid scan cache TTLs fail before cache creation", invalid_scan_cache_ttls_fail_before_cache_creation),
    ("finite nonnegative scan cache TTLs are accepted", finite_nonnegative_scan_cache_ttls_are_accepted),
    ("fresh scan snapshots do not restart scans", fresh_scan_snapshots_do_not_restart_scans),
    ("stale scan snapshots return immediately with one background refresh", stale_scan_snapshots_return_immediately_with_one_background_refresh),
    ("invalidated scan generations cannot overwrite new cache state", invalidated_scan_generations_cannot_overwrite_new_cache_state),
    ("same generation scan reads share one inflight scan", same_generation_scan_reads_share_one_inflight_scan),
)

DISCOVERY_SPECS = (
    ("discovery probe timeouts fall back to positive finite defaults", discovery_probe_timeouts_fall_back_to_positive_finite_defaults),
    ("discovery remaining version budget is positive and never exceeds probe budget", discovery_remaining_version_budget_is_positive_and_never_exceeds_probe_budget),
    ("discovery budget uses monotonic performance clock", discovery_budget_uses_monotonic_performance_clock),
    ("discovery total timeout fails unresolved slots closed as not installed", discovery_total_timeout_fails_unresolved_slots_closed_as_not_installed),
)

SANITIZE_SPECS = (
    ("discovered absolute path text is dropped entirely", discovered_absolute_path_text_is_dropped_entirely),
    ("discovered relative model names survive bounded to 80 chars", discovered_relative_model_names_survive_bounded_to_80_chars),
    ("discovered secret bearing text is redacted before output", discovered_secret_bearing_text_is_redacted_before_output),
    ("discovered control and long text is cleaned and bounded", discovered_control_and_long_text_is_cleaned_and_bounded),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [
            (_check(SYNC_MODEL, name, SYNC_INITIAL, sync_steps, predicate), fmt_sync, "proved")
            for name, predicate in SYNC_SPECS
        ]
        checks.extend(
            (_check(CHECKPOINT_MODEL, name, CHECKPOINT_INITIAL, checkpoint_read_steps, predicate), fmt_checkpoint, "proved")
            for name, predicate in CHECKPOINT_SPECS
        )
        checks.extend(
            (_check(SCAN_CACHE_MODEL, name, SCAN_INITIAL, scan_cache_steps, predicate), fmt_scan_cache, "proved")
            for name, predicate in SCAN_SPECS
        )
        checks.extend(
            (_check(DISCOVERY_MODEL, name, DISCOVERY_INITIAL, discovery_steps, predicate), fmt_discovery, "proved")
            for name, predicate in DISCOVERY_SPECS
        )
        checks.extend(
            (_check(SANITIZE_MODEL, name, SANITIZE_INITIAL, sanitize_steps, predicate), fmt_sanitize, "proved")
            for name, predicate in SANITIZE_SPECS
        )
        return checks

    checks = []
    sync_variants = (
        ("retired-cursors-retained", "mutation retaining retired seat cursors leaks stale lifecycle state", retired_seat_cursors_are_deleted_before_each_sync_round),
        ("cursor-advances-before-upload", "mutation advancing cursors before upload loses activity after failure", checkpoint_cursor_advances_only_after_successful_hub_upload),
        ("activity-batch-unbounded", "mutation removing the 50 entry cap makes sync batches unbounded", activity_batches_are_sorted_integer_hashed_and_capped_at_50),
        ("params-included", "mutation including params or bodies violates safe activity metadata", activity_uploads_contain_safe_metadata_without_params_or_bodies),
        ("invalid-checkpoint-reported", "mutation reporting invalid checkpoints corrupts the signed checkpoint stream", invalid_or_stale_checkpoints_are_not_reported_and_do_not_advance),
    )
    checks.extend(
        (_check(SYNC_MODEL, invariant, SYNC_INITIAL, sync_steps, predicate, mutation), fmt_sync, "counterexample")
        for mutation, invariant, predicate in sync_variants
    )
    checkpoint_variants = (
        ("follows-symlink", "mutation following symlinks reopens checkpoint file substitution", checkpoint_symlinks_and_nonregular_objects_fail_before_content_read),
        ("skips-fstat", "mutation skipping fstat accepts nonregular checkpoint objects", checkpoint_symlinks_and_nonregular_objects_fail_before_content_read),
        ("unbounded-read", "mutation reading unbounded checkpoints defeats the 64 KiB cap", checkpoint_oversize_files_fail_closed_before_parse_or_upload),
    )
    checks.extend(
        (_check(CHECKPOINT_MODEL, invariant, CHECKPOINT_INITIAL, checkpoint_read_steps, predicate, mutation), fmt_checkpoint, "counterexample")
        for mutation, invariant, predicate in checkpoint_variants
    )
    scan_variants = (
        ("invalid-ttl-accepted", "mutation accepting invalid TTL corrupts cache aging", invalid_scan_cache_ttls_fail_before_cache_creation),
        ("stale-generation-overwrites", "mutation letting stale generations write cache resurrects invalidated scans", invalidated_scan_generations_cannot_overwrite_new_cache_state),
        ("duplicate-inflight-scan", "mutation duplicating same-generation scans multiplies local probe load", same_generation_scan_reads_share_one_inflight_scan),
        ("stale-read-blocks", "mutation blocking stale reads removes the cache availability boundary", stale_scan_snapshots_return_immediately_with_one_background_refresh),
    )
    checks.extend(
        (_check(SCAN_CACHE_MODEL, invariant, SCAN_INITIAL, scan_cache_steps, predicate, mutation), fmt_scan_cache, "counterexample")
        for mutation, invariant, predicate in scan_variants
    )
    discovery_variants = (
        ("wall-clock-rollback", "mutation using wall clock rollback corrupts remaining probe budget", discovery_budget_uses_monotonic_performance_clock),
        ("negative-remaining-budget", "mutation allowing nonpositive remaining budget breaks timeout semantics", discovery_remaining_version_budget_is_positive_and_never_exceeds_probe_budget),
        ("invalid-timeout-accepted", "mutation accepting invalid timeout config removes the positive fallback", discovery_probe_timeouts_fall_back_to_positive_finite_defaults),
        ("total-budget-unbounded", "mutation unbounding total discovery leaves unresolved slots pending", discovery_total_timeout_fails_unresolved_slots_closed_as_not_installed),
    )
    checks.extend(
        (_check(DISCOVERY_MODEL, invariant, DISCOVERY_INITIAL, discovery_steps, predicate, mutation), fmt_discovery, "counterexample")
        for mutation, invariant, predicate in discovery_variants
    )
    sanitize_variants = (
        ("absolute-path-preserved", "mutation preserving absolute paths leaks local filesystem layout", discovered_absolute_path_text_is_dropped_entirely),
        ("secret-unredacted", "mutation preserving secrets leaks credentials into discovery text", discovered_secret_bearing_text_is_redacted_before_output),
        ("unbounded-text", "mutation removing the text bound admits overlong discovery output", discovered_control_and_long_text_is_cleaned_and_bounded),
    )
    checks.extend(
        (_check(SANITIZE_MODEL, invariant, SANITIZE_INITIAL, sanitize_steps, predicate, mutation), fmt_sanitize, "counterexample")
        for mutation, invariant, predicate in sanitize_variants
    )
    return checks
