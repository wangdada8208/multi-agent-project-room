"""Model 49 — Wave 104B backend chat/room boundary proofs.

Grounding in the merged Wave 104B source (PR #322):

- ``backend/app/chat/routes.py`` caps REST history ``page`` at
  ``(2**63 - 1) // 200 + 1`` while ``limit`` is capped at 200.  The product of
  the validated pair therefore cannot overflow signed PostgreSQL BIGINT when
  ``backend/app/chat/service.py`` computes ``(page - 1) * limit``.
- ``backend/app/api/search.py`` applies the same message retention cutoff as
  history, and its fallback count uses the same filter list rather than a
  divergent count.  XMTP rooms remain a closed no-body surface.
- ``backend/app/chat/service.py`` and ``backend/app/api/room_bootstrap.py``
  make exact room IDs authoritative and ambiguous active names fail closed.
  A name lookup is only a convenience when exactly one active room matches.
- ``backend/app/chat/task_reconciler.py`` replaces per-task progress SELECTs
  with one windowed batch query, chooses rank one per task, projects only
  ``phase``/``percent``, and keeps one-pass cursor reset/advance semantics.
- ``backend/app/chat/room_synchronizer.py`` uses one grouped SELECT with a
  window count for presence snapshots, preserving the 200 participant cap and
  exact truncation signal.
- ``backend/app/chat/service.py``, ``backend/app/api/rooms.py``,
  ``backend/app/api/templates.py``, and ``backend/app/api/permissions.py`` no
  longer refresh messages, rooms, or permission rows after commit.  Sessions
  use ``expire_on_commit=False``, the flush hook in
  ``backend/app/chat/models.py`` allocates room sequences before commit, and
  model defaults supply ids/timestamps, so returned objects are complete
  without a post-commit ``SELECT``.

Finite scope: these are decision/projection models, not a SQL execution
engine.  They model the exact validated input lattice, row visibility classes,
query shape, selected progress rank, participant cap, and commit-time object
completeness that Wave 104B changed.  Database crashes and query planner
internals are outside the finite model.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

PaginationMutation = Literal["none", "page-cap-removed", "limit-cap-removed"]
SearchMutation = Literal["none", "retention-filter-omitted", "count-filter-diverges"]
ResolutionMutation = Literal["none", "first-name-match-wins", "exact-id-priority-inverted"]
ProgressMutation = Literal["none", "per-task-progress-query", "progress-rank-unconstrained", "partial-page-cursor-retained"]
PresenceMutation = Literal["none", "split-count-query", "participant-cap-removed", "ungrouped-connections"]
WriteMutation = Literal["none", "post-commit-refresh", "precommit-population-removed", "xmtp-plaintext-allowed"]

PAGINATION_MODEL = "wave104b-message-pagination-bigint-boundary"
SEARCH_MODEL = "wave104b-search-retention-parity-boundary"
RESOLUTION_MODEL = "wave104b-room-name-resolution-failclosed-boundary"
PROGRESS_MODEL = "wave104b-room-progress-batched-query-boundary"
PRESENCE_MODEL = "wave104b-presence-snapshot-single-query-boundary"
WRITE_MODEL = "wave104b-write-path-no-refresh-boundary"

BIGINT_MAX = 2**63 - 1
MAX_LIMIT = 200
MAX_PAGE = BIGINT_MAX // MAX_LIMIT + 1


# ── Machine 1: signed BIGINT pagination boundary ─────────────────────────

# case: (page, limit)
PAGE_CASES = {
    "valid-first": (1, 50),
    "valid-max-page": (MAX_PAGE, 200),
    "valid-middle": (3, 200),
    "page-zero": (0, 50),
    "page-overflow": (MAX_PAGE + 1, 200),
    "limit-zero": (1, 0),
    "limit-overflow": (MAX_PAGE, 201),
}


@dataclass(frozen=True)
class PaginationState:
    case: str
    stage: str = "request"  # request / validated / done
    accepted: bool = False
    rejected: bool = False
    db_reached: bool = False
    offset: int = 0


PAGINATION_INITIAL = tuple(PaginationState(case) for case in PAGE_CASES)


def _pagination_valid(case: str, mutation: PaginationMutation) -> bool:
    page, limit = PAGE_CASES[case]
    page_ok = 1 <= page <= MAX_PAGE
    limit_ok = 1 <= limit <= MAX_LIMIT
    if mutation == "page-cap-removed":
        page_ok = page >= 1
    if mutation == "limit-cap-removed":
        limit_ok = limit >= 1
    return page_ok and limit_ok


def pagination_steps(state: PaginationState, mutation: PaginationMutation) -> Iterable[tuple[str, PaginationState]]:
    if state.stage == "request":
        valid = _pagination_valid(state.case, mutation)
        if valid:
            yield "validate page and limit inside the exact REST bounds", replace(state, stage="validated", accepted=True)
        else:
            yield "reject the out-of-range pagination input with 422 before SQL", replace(
                state, stage="done", rejected=True
            )
        return
    if state.stage == "validated":
        page, limit = PAGE_CASES[state.case]
        yield "compose the history query using (page - 1) * limit as OFFSET", replace(
            state,
            stage="done",
            db_reached=True,
            offset=(page - 1) * limit,
        )


def accepted_pagination_inputs_match_the_exact_validated_boundary(state: PaginationState) -> bool:
    if state.stage != "done":
        return True
    expected = state.case in {"valid-first", "valid-max-page", "valid-middle"}
    return state.accepted == expected and state.rejected != expected


def accepted_pagination_never_overflows_signed_bigint_offset(state: PaginationState) -> bool:
    return not state.db_reached or state.offset <= BIGINT_MAX


def fmt_pagination(state: PaginationState) -> str:
    return (
        f"page[{state.case}, accepted={state.accepted}, rejected={state.rejected}, "
        f"db={state.db_reached}, offset={state.offset}]"
    )


# ── Machine 2: search retention parity and closed XMTP surface ───────────

# case: (rows as (name, expired-before-cutoff), offset, transport)
SEARCH_CASES = {
    "fresh-hit": ((("fresh", False),), 0, "hub"),
    "expired-hit": ((("expired", True),), 0, "hub"),
    "mixed-hit": ((("fresh", False), ("expired", True)), 0, "hub"),
    "offset-fallback": ((("fresh", False), ("expired", True)), 1, "hub"),
    "xmtp-hit": ((("fresh", False),), 0, "xmtp"),
}


@dataclass(frozen=True)
class SearchState:
    case: str
    stage: str = "request"  # request / main-done / fallback-done / done
    results: tuple[str, ...] = ()
    result_includes_expired: bool = False
    total: int = 0
    total_includes_expired: bool = False
    select_count: int = 0
    fallback_count_used: bool = False
    reason: str = ""


SEARCH_INITIAL = tuple(SearchState(case) for case in SEARCH_CASES)


def _visible_rows(case: str, include_expired: bool) -> tuple[tuple[str, bool], ...]:
    rows, _offset, _transport = SEARCH_CASES[case]
    return tuple(row for row in rows if include_expired or not row[1])


def search_steps(state: SearchState, mutation: SearchMutation) -> Iterable[tuple[str, SearchState]]:
    rows, offset, transport = SEARCH_CASES[state.case]
    if state.stage == "request":
        if transport == "xmtp":
            yield "return the closed no-body XMTP search surface without reading message bodies", replace(
                state, stage="done", reason="body_not_on_hub"
            )
            return
        include_expired = mutation == "retention-filter-omitted"
        visible = _visible_rows(state.case, include_expired)
        page_rows = visible[offset:offset + 20]
        yield "execute the search SELECT with content or sender match plus the retention cutoff", replace(
            state,
            stage="main-done",
            results=tuple(name for name, _expired in page_rows),
            result_includes_expired=any(expired for _name, expired in page_rows),
            total=len(visible) if page_rows else 0,
            select_count=1,
        )
        return
    if state.stage == "main-done":
        if state.results or offset == 0:
            yield "use the window count from the first filtered search page", replace(state, stage="done")
            return
        count_include_expired = mutation in {"retention-filter-omitted", "count-filter-diverges"}
        countable = _visible_rows(state.case, count_include_expired)
        yield "run the fallback count through the same filter list", replace(
            state,
            stage="done",
            total=len(countable),
            total_includes_expired=any(expired for _name, expired in countable),
            select_count=state.select_count + 1,
            fallback_count_used=True,
        )


def expired_messages_never_appear_in_search_results_or_totals(state: SearchState) -> bool:
    if state.stage != "done" or SEARCH_CASES[state.case][2] == "xmtp":
        return True
    rows, _offset, _transport = SEARCH_CASES[state.case]
    retained = sum(1 for _name, expired in rows if not expired)
    return not state.result_includes_expired and not state.total_includes_expired and state.total == retained


def xmtp_search_is_closed_empty_and_never_reads_message_bodies(state: SearchState) -> bool:
    if state.stage != "done" or SEARCH_CASES[state.case][2] != "xmtp":
        return True
    return state.results == () and state.total == 0 and state.select_count == 0 and state.reason == "body_not_on_hub"


def fmt_search(state: SearchState) -> str:
    return (
        f"search[{state.case}, results={state.results}, total={state.total}, "
        f"selects={state.select_count}, reason={state.reason or '-'}]"
    )


# ── Machine 3: exact-ID priority and ambiguous-name fail closure ─────────

# scenario: (has exact id match, ordered active name matches, has inactive same-name row)
RESOLUTION_SCENARIOS = {
    "exact-only": (True, (), False),
    "unique-name": (False, ("owned",), False),
    "duplicate-owned-first": (False, ("owned", "foreign"), False),
    "duplicate-foreign-first": (False, ("foreign", "owned"), False),
    "exact-plus-duplicate-name": (True, ("owned", "foreign"), False),
    "inactive-name-only": (False, (), True),
}


@dataclass(frozen=True)
class ResolutionState:
    endpoint: str  # service / bootstrap
    scenario: str
    stage: str = "request"  # request / done
    outcome: str = ""  # exact / owned / foreign / none


RESOLUTION_INITIAL = tuple(
    ResolutionState(endpoint, scenario)
    for endpoint in ("service", "bootstrap")
    for scenario in RESOLUTION_SCENARIOS
)


def resolution_steps(state: ResolutionState, mutation: ResolutionMutation) -> Iterable[tuple[str, ResolutionState]]:
    if state.stage != "request":
        return
    exact, active_names, _inactive = RESOLUTION_SCENARIOS[state.scenario]
    if mutation == "exact-id-priority-inverted" and active_names:
        outcome = active_names[0]
    elif exact:
        outcome = "exact"
    elif mutation == "first-name-match-wins" and active_names:
        outcome = active_names[0]
    elif len(active_names) == 1:
        outcome = active_names[0]
    else:
        outcome = "none"
    if outcome == "none":
        action = "fail the ambiguous inactive or missing room name closed"
    elif outcome == "exact":
        action = "resolve the exact room id before considering legacy names"
    else:
        action = "resolve only a unique active legacy room name"
    yield action, replace(state, stage="done", outcome=outcome)


def exact_room_ids_are_never_shadowed_by_legacy_names(state: ResolutionState) -> bool:
    if state.stage != "done":
        return True
    exact, _active, _inactive = RESOLUTION_SCENARIOS[state.scenario]
    return not exact or state.outcome == "exact"


def ambiguous_inactive_or_missing_names_fail_closed_while_unique_names_resolve(state: ResolutionState) -> bool:
    if state.stage != "done":
        return True
    exact, active, _inactive = RESOLUTION_SCENARIOS[state.scenario]
    if exact:
        return True
    expected = active[0] if len(active) == 1 else "none"
    return state.outcome == expected


def fmt_resolution(state: ResolutionState) -> str:
    return f"resolve[{state.endpoint}, {state.scenario}, outcome={state.outcome or '-'}]"


# ── Machine 4: batched task-progress reconciliation ─────────────────────

# Each task has a stale progress event at sequence 1 and latest at 10 + index.
PROGRESS_CASES = {
    "empty-fresh": (0, True),
    "empty-resume": (0, False),
    "one-task-fresh": (1, True),
    "three-tasks-fresh": (3, True),
    "full-batch-fresh": (5, True),
    "three-tasks-resume": (3, False),
    "full-batch-resume": (5, False),
}
PROGRESS_BATCH = 5


@dataclass(frozen=True)
class ProgressState:
    case: str
    stage: str = "start"  # start / rows-read / progress-read / emitting / cursor / done
    task_index: int = 0
    select_count: int = 0
    per_task_selects: int = 0
    batched_progress_select: bool = False
    emitted: tuple[tuple[int, int, tuple[str, ...]], ...] = ()
    cursor: str = "unset"


PROGRESS_INITIAL = tuple(ProgressState(case) for case in PROGRESS_CASES)


def progress_steps(state: ProgressState, mutation: ProgressMutation) -> Iterable[tuple[str, ProgressState]]:
    n, fresh_cursor = PROGRESS_CASES[state.case]
    if state.stage == "start":
        if fresh_cursor:
            yield "read the one-pass task high-water bound", replace(state, stage="rows-read", select_count=1)
        else:
            yield "reuse the existing one-pass cursor without a high-water SELECT", replace(state, stage="rows-read")
        return
    if state.stage == "rows-read":
        yield "read the bounded task page once", replace(state, stage="progress-read", select_count=state.select_count + 1)
        return
    if state.stage == "progress-read":
        if n == 0:
            yield "skip the batch progress query because the task page is empty", replace(state, stage="emitting")
        elif mutation == "per-task-progress-query":
            yield "mutation: skip the windowed batch progress query", replace(state, stage="emitting")
        else:
            yield "read latest progress for every task in one windowed batch query", replace(
                state, stage="emitting", select_count=state.select_count + 1, batched_progress_select=True
            )
        return
    if state.stage == "emitting":
        index = state.task_index
        if index < n:
            selects = state.select_count
            per_task = state.per_task_selects
            action = "emit the rank-one progress frame projected to phase and percent"
            if mutation == "per-task-progress-query":
                selects += 1
                per_task += 1
                action = "mutation: read progress for one task with a per-task SELECT"
            seq = 1 if mutation == "progress-rank-unconstrained" else 10 + index
            emitted = state.emitted + ((index, seq, ("phase", "percent")),)
            next_stage = "cursor" if index + 1 == n else "emitting"
            yield action, replace(
                state,
                stage=next_stage,
                task_index=index + 1,
                select_count=selects,
                per_task_selects=per_task,
                emitted=emitted,
            )
            return
        yield "finish task frame emission", replace(state, stage="cursor")
        return
    if state.stage == "cursor":
        partial_reset = "" if n < PROGRESS_BATCH else f"task-{n}"
        cursor = f"task-{n}" if mutation == "partial-page-cursor-retained" else partial_reset
        yield "reset the cursor after a partial page or retain it only for a full batch", replace(
            state, stage="done", cursor=cursor
        )


def room_progress_scans_keep_bounded_batch_query_shape_without_per_task_selects(state: ProgressState) -> bool:
    if state.stage != "done":
        return True
    _n, fresh_cursor = PROGRESS_CASES[state.case]
    n, fresh_cursor = PROGRESS_CASES[state.case]
    expected_selects = (3 if fresh_cursor else 2) - (1 if n == 0 else 0)
    return state.select_count == expected_selects and state.per_task_selects == 0 and state.batched_progress_select == (n > 0)


def emitted_progress_is_latest_rank_one_and_payload_projection_is_limited_to_phase_percent(state: ProgressState) -> bool:
    return all(seq == 10 + task and keys == ("phase", "percent") for task, seq, keys in state.emitted)


def progress_cursors_reset_after_partial_pages_and_retain_only_full_batches(state: ProgressState) -> bool:
    if state.stage != "done":
        return True
    n, _fresh_cursor = PROGRESS_CASES[state.case]
    expected = f"task-{n}" if n == PROGRESS_BATCH else ""
    return state.cursor == expected


def fmt_progress(state: ProgressState) -> str:
    return (
        f"progress[{state.case}, stage={state.stage}, selects={state.select_count}, "
        f"per-task={state.per_task_selects}, emitted={len(state.emitted)}, cursor={state.cursor}]"
    )


# ── Machine 5: single-query grouped presence snapshots ──────────────────

PRESENCE_CASES = {"empty": 0, "one-participant": 1, "three-participants": 3, "over-cap": 201}
PRESENCE_CAP = 200


@dataclass(frozen=True)
class PresenceState:
    case: str
    stage: str = "start"  # start / count-read / rows-read / done
    select_count: int = 0
    total: int = -1
    participant_rows: int = -1
    duplicate_user_rows: bool = False
    truncated: bool = False


PRESENCE_INITIAL = tuple(PresenceState(case) for case in PRESENCE_CASES)


def presence_steps(state: PresenceState, mutation: PresenceMutation) -> Iterable[tuple[str, PresenceState]]:
    total = PRESENCE_CASES[state.case]
    if state.stage == "start":
        if mutation == "split-count-query":
            yield "mutation: count grouped participants in a separate first SELECT", replace(
                state, stage="count-read", select_count=1, total=total
            )
        else:
            yield "read grouped participants and the window total in one SELECT", replace(
                state, stage="rows-read", select_count=1, total=total
            )
        return
    if state.stage == "count-read":
        yield "mutation: read participant rows with a second SELECT", replace(
            state, stage="rows-read", select_count=state.select_count + 1
        )
        return
    if state.stage == "rows-read":
        uncapped = mutation == "participant-cap-removed"
        rows = total if uncapped else min(total, PRESENCE_CAP)
        duplicates = mutation == "ungrouped-connections" and total > 0
        if duplicates:
            rows = min(rows * 2, total * 2 if uncapped else PRESENCE_CAP)
        yield "build the capped presence snapshot projection", replace(
            state,
            stage="done",
            participant_rows=rows,
            duplicate_user_rows=duplicates,
            truncated=total > rows,
        )


def presence_snapshot_reads_participants_and_total_in_exactly_one_select(state: PresenceState) -> bool:
    return state.stage != "done" or state.select_count == 1


def presence_snapshot_has_exact_total_cap_and_truncation(state: PresenceState) -> bool:
    if state.stage != "done":
        return True
    total = PRESENCE_CASES[state.case]
    return (
        state.total == total
        and 0 <= state.participant_rows <= PRESENCE_CAP
        and state.participant_rows == min(total, PRESENCE_CAP)
        and state.truncated == (total > state.participant_rows)
    )


def presence_participants_are_grouped_once_per_user(state: PresenceState) -> bool:
    return state.stage != "done" or not state.duplicate_user_rows


def fmt_presence(state: PresenceState) -> str:
    return (
        f"presence[{state.case}, selects={state.select_count}, total={state.total}, "
        f"rows={state.participant_rows}, truncated={state.truncated}]"
    )


# ── Machine 6: commit-complete writes without post-commit refresh ────────

# case -> (completeness source, is XMTP message save)
WRITE_CASES = {
    "save-hub-message": ("hook-and-defaults", False),
    "get-or-create-hub-room": ("model-defaults", False),
    "create-room-api": ("model-defaults", False),
    "create-room-template": ("model-defaults", False),
    "invite-member-permission": ("model-defaults", False),
    "update-member-role": ("preloaded-row", False),
    "save-xmtp-message": ("hook-and-defaults", True),
}


@dataclass(frozen=True)
class WriteState:
    case: str
    stage: str = "validate"  # validate / flush / commit / after-commit / done / rejected
    post_commit_select_count: int = 0
    write_committed: bool = False
    generated_fields_known: bool = False
    created_at_known: bool = False
    post_commit_refresh: bool = False
    plaintext_stored: bool = False


WRITE_INITIAL = tuple(WriteState(case) for case in WRITE_CASES)


def write_steps(state: WriteState, mutation: WriteMutation) -> Iterable[tuple[str, WriteState]]:
    completeness_source, is_xmtp_save = WRITE_CASES[state.case]
    if state.stage == "validate":
        if is_xmtp_save and mutation != "xmtp-plaintext-allowed":
            yield "reject XMTP message persistence before any plaintext insert", replace(state, stage="rejected")
            return
        yield "validate the hub write inputs and enter the ORM flush", replace(state, stage="flush")
        return
    if state.stage == "flush":
        fields_known = mutation != "precommit-population-removed" or completeness_source == "preloaded-row"
        if completeness_source == "hook-and-defaults":
            action = "allocate the room sequence and Python timestamp before commit"
        elif completeness_source == "model-defaults":
            action = "materialize id and timestamp defaults before commit"
        else:
            action = "keep the already loaded role row complete through commit"
        yield action, replace(
            state, stage="commit", generated_fields_known=fields_known, created_at_known=True
        )
        return
    if state.stage == "commit":
        yield "commit the write without requiring a refresh to populate returned fields", replace(
            state, stage="after-commit", write_committed=True, plaintext_stored=is_xmtp_save
        )
        return
    if state.stage == "after-commit":
        if mutation == "post-commit-refresh":
            yield "mutation: refresh the committed object with an extra SELECT", replace(
                state, stage="done", post_commit_select_count=state.post_commit_select_count + 1, post_commit_refresh=True
            )
        else:
            yield "return the already complete committed object without a refresh SELECT", replace(state, stage="done")


def successful_writes_return_complete_objects_without_post_commit_selects(state: WriteState) -> bool:
    if state.stage != "done":
        return True
    return state.generated_fields_known and state.created_at_known and state.post_commit_select_count == 0 and not state.post_commit_refresh


def xmtp_message_writes_fail_closed_before_plaintext_is_committed(state: WriteState) -> bool:
    if state.case != "save-xmtp-message" or state.stage not in {"done", "rejected"}:
        return True
    return state.stage == "rejected" and not state.write_committed and not state.plaintext_stored


def fmt_write(state: WriteState) -> str:
    return (
        f"write[{state.case}, stage={state.stage}, post-commit-selects={state.post_commit_select_count}, "
        f"generated={state.generated_fields_known}, created={state.created_at_known}, inserted={state.write_committed}]"
    )


# ── Harness ─────────────────────────────────────────────────────────────


def _pagination_check(invariant: str, predicate, mutation: PaginationMutation = "none"):
    return bfs_check(
        model=PAGINATION_MODEL if mutation == "none" else f"{PAGINATION_MODEL}/{mutation}",
        invariant=invariant,
        initial=PAGINATION_INITIAL,
        successors=lambda state: pagination_steps(state, mutation),
        holds=predicate,
    )


def _search_check(invariant: str, predicate, mutation: SearchMutation = "none"):
    return bfs_check(
        model=SEARCH_MODEL if mutation == "none" else f"{SEARCH_MODEL}/{mutation}",
        invariant=invariant,
        initial=SEARCH_INITIAL,
        successors=lambda state: search_steps(state, mutation),
        holds=predicate,
    )


def _resolution_check(invariant: str, predicate, mutation: ResolutionMutation = "none"):
    return bfs_check(
        model=RESOLUTION_MODEL if mutation == "none" else f"{RESOLUTION_MODEL}/{mutation}",
        invariant=invariant,
        initial=RESOLUTION_INITIAL,
        successors=lambda state: resolution_steps(state, mutation),
        holds=predicate,
    )


def _progress_check(invariant: str, predicate, mutation: ProgressMutation = "none"):
    return bfs_check(
        model=PROGRESS_MODEL if mutation == "none" else f"{PROGRESS_MODEL}/{mutation}",
        invariant=invariant,
        initial=PROGRESS_INITIAL,
        successors=lambda state: progress_steps(state, mutation),
        holds=predicate,
    )


def _presence_check(invariant: str, predicate, mutation: PresenceMutation = "none"):
    return bfs_check(
        model=PRESENCE_MODEL if mutation == "none" else f"{PRESENCE_MODEL}/{mutation}",
        invariant=invariant,
        initial=PRESENCE_INITIAL,
        successors=lambda state: presence_steps(state, mutation),
        holds=predicate,
    )


def _write_check(invariant: str, predicate, mutation: WriteMutation = "none"):
    return bfs_check(
        model=WRITE_MODEL if mutation == "none" else f"{WRITE_MODEL}/{mutation}",
        invariant=invariant,
        initial=WRITE_INITIAL,
        successors=lambda state: write_steps(state, mutation),
        holds=predicate,
    )


PAGINATION_SPECS = (
    ("accepted pagination inputs match the exact validated boundary", accepted_pagination_inputs_match_the_exact_validated_boundary),
    ("accepted pagination never overflows signed bigint offset", accepted_pagination_never_overflows_signed_bigint_offset),
)

SEARCH_SPECS = (
    ("expired messages never appear in search results or totals", expired_messages_never_appear_in_search_results_or_totals),
    ("xmtp search is closed empty and never reads message bodies", xmtp_search_is_closed_empty_and_never_reads_message_bodies),
)

RESOLUTION_SPECS = (
    ("exact room ids are never shadowed by legacy names", exact_room_ids_are_never_shadowed_by_legacy_names),
    ("ambiguous inactive or missing names fail closed while unique names resolve", ambiguous_inactive_or_missing_names_fail_closed_while_unique_names_resolve),
)

PROGRESS_SPECS = (
    ("room progress scans keep bounded batch query shape without per task selects", room_progress_scans_keep_bounded_batch_query_shape_without_per_task_selects),
    ("emitted progress is latest rank one and payload projection is limited to phase percent", emitted_progress_is_latest_rank_one_and_payload_projection_is_limited_to_phase_percent),
    ("progress cursors reset after partial pages and retain only full batches", progress_cursors_reset_after_partial_pages_and_retain_only_full_batches),
)

PRESENCE_SPECS = (
    ("presence snapshot reads participants and total in exactly one select", presence_snapshot_reads_participants_and_total_in_exactly_one_select),
    ("presence snapshot has exact total cap and truncation", presence_snapshot_has_exact_total_cap_and_truncation),
    ("presence participants are grouped once per user", presence_participants_are_grouped_once_per_user),
)

WRITE_SPECS = (
    ("successful writes return complete objects without post commit selects", successful_writes_return_complete_objects_without_post_commit_selects),
    ("xmtp message writes fail closed before plaintext is committed", xmtp_message_writes_fail_closed_before_plaintext_is_committed),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [(_pagination_check(name, predicate), fmt_pagination, "proved") for name, predicate in PAGINATION_SPECS]
        checks.extend((_search_check(name, predicate), fmt_search, "proved") for name, predicate in SEARCH_SPECS)
        checks.extend((_resolution_check(name, predicate), fmt_resolution, "proved") for name, predicate in RESOLUTION_SPECS)
        checks.extend((_progress_check(name, predicate), fmt_progress, "proved") for name, predicate in PROGRESS_SPECS)
        checks.extend((_presence_check(name, predicate), fmt_presence, "proved") for name, predicate in PRESENCE_SPECS)
        checks.extend((_write_check(name, predicate), fmt_write, "proved") for name, predicate in WRITE_SPECS)
        return checks

    pagination_variants = (
        ("page-cap-removed", "mutation removing the page cap overflows the signed bigint offset", accepted_pagination_never_overflows_signed_bigint_offset),
        ("limit-cap-removed", "mutation removing the limit cap invalidates the paired page bound", accepted_pagination_inputs_match_the_exact_validated_boundary),
    )
    search_variants = (
        ("retention-filter-omitted", "mutation omitting search retention returns expired messages", expired_messages_never_appear_in_search_results_or_totals),
        ("count-filter-diverges", "mutation diverging the fallback count leaks expired messages in totals", expired_messages_never_appear_in_search_results_or_totals),
    )
    resolution_variants = (
        ("first-name-match-wins", "mutation choosing the first duplicate name crosses rooms", ambiguous_inactive_or_missing_names_fail_closed_while_unique_names_resolve),
        ("exact-id-priority-inverted", "mutation letting a legacy name shadow an exact id violates exact resolution", exact_room_ids_are_never_shadowed_by_legacy_names),
    )
    progress_variants = (
        ("per-task-progress-query", "mutation restoring per-task progress SELECTs breaks bounded batch query shape", room_progress_scans_keep_bounded_batch_query_shape_without_per_task_selects),
        ("progress-rank-unconstrained", "mutation losing rank-one selection emits stale progress", emitted_progress_is_latest_rank_one_and_payload_projection_is_limited_to_phase_percent),
        ("partial-page-cursor-retained", "mutation retaining a partial-page cursor breaks the one-pass scan boundary", progress_cursors_reset_after_partial_pages_and_retain_only_full_batches),
    )
    presence_variants = (
        ("split-count-query", "mutation splitting the presence count into a second SELECT breaks the single-query shape", presence_snapshot_reads_participants_and_total_in_exactly_one_select),
        ("participant-cap-removed", "mutation removing the participant cap violates snapshot boundedness", presence_snapshot_has_exact_total_cap_and_truncation),
        ("ungrouped-connections", "mutation ungrouping connections duplicates participant rows", presence_participants_are_grouped_once_per_user),
    )
    write_variants = (
        ("post-commit-refresh", "mutation restoring post-commit refresh adds a write-path SELECT", successful_writes_return_complete_objects_without_post_commit_selects),
        ("precommit-population-removed", "mutation removing pre-commit field population returns incomplete objects", successful_writes_return_complete_objects_without_post_commit_selects),
        ("xmtp-plaintext-allowed", "mutation allowing XMTP persistence commits forbidden plaintext", xmtp_message_writes_fail_closed_before_plaintext_is_committed),
    )

    checks = []
    for mutation, invariant, predicate in pagination_variants:
        checks.append((_pagination_check(invariant, predicate, mutation), fmt_pagination, "counterexample"))
    for mutation, invariant, predicate in search_variants:
        checks.append((_search_check(invariant, predicate, mutation), fmt_search, "counterexample"))
    for mutation, invariant, predicate in resolution_variants:
        checks.append((_resolution_check(invariant, predicate, mutation), fmt_resolution, "counterexample"))
    for mutation, invariant, predicate in progress_variants:
        checks.append((_progress_check(invariant, predicate, mutation), fmt_progress, "counterexample"))
    for mutation, invariant, predicate in presence_variants:
        checks.append((_presence_check(invariant, predicate, mutation), fmt_presence, "counterexample"))
    for mutation, invariant, predicate in write_variants:
        checks.append((_write_check(invariant, predicate, mutation), fmt_write, "counterexample"))
    return checks
