"""Model 37 — room search pagination, bootstrap pending caps, and Agent binding bounds.

Grounding (real code at origin/main 9b998d3):

- ``backend/app/api/search.py`` validates ``q`` in ``1..256`` characters,
  ``limit`` in ``1..100``, and ``offset`` in ``0..1_000_000`` at the FastAPI
  boundary.  It resolves the room and requires at least viewer access before
  the XMTP gate.  XMTP rooms return an empty result set with
  ``reason == "body_not_on_hub"`` before any message scan.  Hub search scopes
  rows to the current room, escapes backslash, percent, and underscore before
  passing ``escape="\\"`` to ``ilike``, counts all matches separately from the
  page query, orders by ``(Message.created_at.desc(), Message.id)``, and then
  applies offset and limit.
- ``backend/app/api/room_bootstrap.py`` rejects inactive rooms and callers
  without owner/member/viewer roles before aggregate construction.  Only an
  owner adds the pending-redemption branch to the tail statement.  That branch
  joins through ``RoomInvite``, filters the current room and ``pending``
  status, ranks by ``(created_at.desc(), id)``, keeps ``sort_order <= 50``, and
  is combined with the task branch in one ``union_all`` tail query.  XMTP task
  query/result fields are blanked at response construction.
- ``backend/app/api/agent_bindings.py`` uses strict request schemas.
  ``InvitationRequest`` forbids unknown extra keys, caps target ids at 36 and
  usernames at 64 characters, rejects non-printable control characters, and
  rejects simultaneous id/username targets.  Omitted targets are intentionally
  valid undirected invitations, as confirmed for this wave; the endpoint stores
  ``target_agent_user_id is None`` for those.  ``ClaimRequest`` forbids extras
  and caps ``code`` at 128 characters, with a defense-in-depth length check
  before hashing.  The claim transition is a conditional single-row update that
  requires an unconsumed, unrevoked, unexpired invite and either no target or
  the claimant's exact agent id, and the ownership update requires the agent to
  be currently unowned.

Finite scope and honesty boundary: SQL execution is represented by deterministic
set and list operations over a representative finite corpus.  The search corpus
contains tie timestamps, wildcard decoys, another room's matching row, and more
rows than one page; it does not model collation, query planning, or concurrent
message insertion.  Bootstrap uses 60 current-room pending rows plus cross-room
and decided rows because 60 is the smallest representative population beyond the
50-row cap.  The Agent claim machine uses two claimants and atomic CAS edges for
the single-row database update; it proves mutual exclusion and subject binding,
not lock-queue fairness or crash recovery.  The model does not claim coverage of
network failures or behavior outside the anchored FastAPI paths.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace
from itertools import product
from typing import Iterable, Literal

from modelcheck import bfs_check

SearchMutation = Literal[
    "none",
    "q-length-bound-removed",
    "limit-offset-upper-bounds-removed",
    "total-uses-page-length",
    "offset-skipped",
    "like-escape-removed",
    "xmtp-search-allowed",
    "access-gate-removed",
    "room-filter-removed",
]
BootstrapMutation = Literal[
    "none",
    "pending-cap-removed",
    "nonowner-pending-leak",
    "room-filter-removed",
    "status-filter-removed",
    "nplus1-tail-queries",
    "xmtp-plaintext-returned",
    "access-bypassed",
]
BindingMutation = Literal[
    "none",
    "control-validation-removed",
    "length-extra-validation-removed",
    "exclusive-target-removed",
    "code-cap-removed",
    "repeat-claim-allowed",
    "terminal-invite-accepted",
    "wrong-target-accepted",
]

SEARCH_MODEL = "room-search-pagination-escape-and-xmtp-zero-plaintext"
BOOTSTRAP_MODEL = "room-bootstrap-pending-cap-and-role-visibility"
BINDING_MODEL = "agent-binding-input-bounds-and-one-time-claim"

MAX_SEARCH_QUERY_CHARS = 256
MAX_SEARCH_LIMIT = 100
MAX_SEARCH_OFFSET = 1_000_000
BOOTSTRAP_PENDING_CAP = 50
MAX_BINDING_TARGET_ID_CHARS = 36
MAX_BINDING_TARGET_USERNAME_CHARS = 64
MAX_BINDING_CLAIM_CODE_CHARS = 128


# ── Room search pagination, LIKE escaping, and zero plaintext ───────────────


@dataclass(frozen=True)
class SearchRow:
    id: str
    room: str
    created_rank: int
    content: str
    sender_name: str


SEARCH_ROWS = (
    SearchRow("m01", "room", 100, "needle alpha", "owner"),
    SearchRow("m02", "room", 90, "xxneedlexx", "owner"),
    SearchRow("m03", "room", 80, "needle tie high id", "owner"),
    SearchRow("m04", "room", 80, "plain body", "needle sender"),
    SearchRow("m05", "room", 70, "literal 100% match", "owner"),
    SearchRow("m06", "room", 69, "literal under_score", "owner"),
    SearchRow("m07", "room", 68, "literal back\\slash", "owner"),
    SearchRow("m08", "room", 67, "decoy 100X match", "owner"),
    SearchRow("m09", "room", 66, "decoy underXscore", "owner"),
    SearchRow("m10", "room", 65, "decoy backZslash", "owner"),
    SearchRow("o01", "other", 110, "needle other room", "owner"),
)


@dataclass(frozen=True)
class SearchState:
    scenario: str
    query: str
    limit: int
    offset: int
    role: str
    room_active: bool
    transport: str
    stage: str = "idle"  # idle / validated / authorized / scanned / page1 / responded / rejected
    response_status: str = "none"  # none / 200 / 403 / 404 / 422
    reached_scan: bool = False
    matched_ids: tuple[str, ...] = ()
    page1_ids: tuple[str, ...] = ()
    page2_ids: tuple[str, ...] = ()
    page1_total: int = -1
    page2_total: int = -1
    plaintext_returned: bool = False


def _search_state(
    scenario: str,
    query: str,
    limit: int,
    offset: int,
    *,
    role: str = "viewer",
    active: bool = True,
    transport: str = "hub",
) -> SearchState:
    return SearchState(
        scenario=scenario,
        query=query,
        limit=limit,
        offset=offset,
        role=role,
        room_active=active,
        transport=transport,
    )


def _search_initial_states() -> tuple[SearchState, ...]:
    states = [
        _search_state("pagination-needle", "needle", 2, 0),
        _search_state("q-max-boundary", "x" * MAX_SEARCH_QUERY_CHARS, 1, 0),
        _search_state("limit-max-boundary", "needle", MAX_SEARCH_LIMIT, 0),
        _search_state("offset-max-boundary", "needle", 1, MAX_SEARCH_OFFSET),
        _search_state("wildcard-percent", "%", 100, 0),
        _search_state("wildcard-underscore", "_", 100, 0),
        _search_state("wildcard-backslash", "\\", 100, 0),
        _search_state("wildcard-percent-in-text", "100%", 100, 0),
        _search_state("wildcard-underscore-in-text", "under_score", 100, 0),
        _search_state("wildcard-backslash-in-text", "back\\slash", 100, 0),
        _search_state("q-empty", "", 20, 0),
        _search_state("q-overlong", "x" * (MAX_SEARCH_QUERY_CHARS + 1), 20, 0),
        _search_state("limit-zero", "needle", 0, 0),
        _search_state("limit-overlong", "needle", MAX_SEARCH_LIMIT + 1, 0),
        _search_state("offset-negative", "needle", 20, -1),
        _search_state("offset-overlong", "needle", 20, MAX_SEARCH_OFFSET + 1),
        _search_state("nonmember", "needle", 2, 0, role="none"),
        _search_state("inactive-member", "needle", 2, 0, active=False),
        _search_state("xmtp-viewer", "needle", 2, 0, transport="xmtp"),
        _search_state("xmtp-owner", "needle", 2, 0, role="owner", transport="xmtp"),
    ]
    return tuple(states)


SEARCH_INITIAL = _search_initial_states()


def _stable_rows(rows: Iterable[SearchRow]) -> tuple[SearchRow, ...]:
    return tuple(sorted(rows, key=lambda row: (-row.created_rank, row.id)))


def _literal_text_matches(query: str, row: SearchRow) -> bool:
    folded = query.casefold()
    return folded in row.content.casefold() or folded in row.sender_name.casefold()


def _literal_match_ids(query: str, *, include_other_rooms: bool = False) -> tuple[str, ...]:
    return tuple(
        row.id
        for row in _stable_rows(SEARCH_ROWS)
        if (include_other_rooms or row.room == "room") and _literal_text_matches(query, row)
    )


def _sql_like_pattern_matches(pattern: str, value: str) -> bool:
    """Small SQL-LIKE interpreter for the mutation model.

    Percent and underscore are wildcards.  Backslash escapes the next character,
    matching the escape semantics the real query explicitly selects.  The real
    implementation escapes user input before constructing the surrounding
    pattern; this interpreter exists only to show what happens when it does not.
    """
    pattern = pattern.casefold()
    regex = []
    index = 0
    while index < len(pattern):
        char = pattern[index]
        if char == "%":
            regex.append(".*")
        elif char == "_":
            regex.append(".")
        elif char == "\\" and index + 1 < len(pattern):
            index += 1
            regex.append(re.escape(pattern[index]))
        else:
            regex.append(re.escape(char))
        index += 1
    return re.fullmatch("".join(regex), value.casefold(), flags=re.DOTALL) is not None


def _raw_like_match_ids(query: str, *, include_other_rooms: bool) -> tuple[str, ...]:
    pattern = f"%{query}%"
    return tuple(
        row.id
        for row in _stable_rows(SEARCH_ROWS)
        if (include_other_rooms or row.room == "room")
        and (
            _sql_like_pattern_matches(pattern, row.content.casefold())
            or _sql_like_pattern_matches(pattern, row.sender_name.casefold())
        )
    )


def _valid_search_inputs(state: SearchState, mutation: SearchMutation) -> bool:
    query_valid = 1 <= len(state.query) <= MAX_SEARCH_QUERY_CHARS
    if mutation == "q-length-bound-removed":
        query_valid = bool(state.query)
    limit_valid = 1 <= state.limit and (state.limit <= MAX_SEARCH_LIMIT or mutation == "limit-offset-upper-bounds-removed")
    offset_valid = 0 <= state.offset and (state.offset <= MAX_SEARCH_OFFSET or mutation == "limit-offset-upper-bounds-removed")
    return query_valid and limit_valid and offset_valid


def _scan_matches(state: SearchState, mutation: SearchMutation) -> tuple[str, ...]:
    if mutation == "like-escape-removed":
        return _raw_like_match_ids(state.query, include_other_rooms=False)
    if mutation == "room-filter-removed":
        return _literal_match_ids(state.query, include_other_rooms=True)
    return _literal_match_ids(state.query)


def _search_page(
    matches: tuple[str, ...],
    *,
    limit: int,
    offset: int,
    mutation: SearchMutation,
) -> tuple[tuple[str, ...], int]:
    effective_offset = 0 if mutation == "offset-skipped" else offset
    page = matches[effective_offset:effective_offset + limit]
    total = len(page) if mutation == "total-uses-page-length" else len(matches)
    return page, total


def search_steps(state: SearchState, mutation: SearchMutation) -> Iterable[tuple[str, SearchState]]:
    if state.stage == "idle":
        if not _valid_search_inputs(state, mutation):
            yield "the FastAPI boundary rejects out-of-range query or pagination input before any scan", replace(
                state,
                stage="rejected",
                response_status="422",
            )
        else:
            action = "the FastAPI boundary accepts in-range query and pagination input"
            if not _valid_search_inputs(state, "none"):
                action = "mutation: the boundary accepts out-of-range query or pagination input"
            yield action, replace(
                state,
                stage="validated",
            )
        return

    if state.stage == "validated":
        forbidden = not state.room_active or state.role == "none"
        if forbidden and mutation != "access-gate-removed":
            status = "404" if not state.room_active else "403"
            yield "room resolution and viewer authorization fail closed before search execution", replace(
                state,
                stage="rejected",
                response_status=status,
            )
        else:
            action = "room resolution and viewer authorization admit the search request"
            if forbidden:
                action = "mutation: the room activity or membership gate is bypassed"
            yield action, replace(
                state,
                stage="authorized",
            )
        return

    if state.stage == "authorized":
        if state.transport == "xmtp" and mutation != "xmtp-search-allowed":
            yield "the XMTP gate returns body_not_on_hub with zero rows before any message scan", replace(
                state,
                stage="responded",
                response_status="200",
                matched_ids=(),
                page1_ids=(),
                page2_ids=(),
                page1_total=0,
                page2_total=0,
                plaintext_returned=False,
            )
            return
        matches = _scan_matches(state, mutation)
        action = "the Hub search scans only current-room rows after LIKE escaping"
        if state.transport == "xmtp":
            action = "mutation: the XMTP zero-plaintext gate is skipped and Hub rows are scanned"
        elif mutation == "like-escape-removed":
            action = "mutation: the Hub search scans with unescaped LIKE wildcards"
        elif mutation == "room-filter-removed":
            action = "mutation: the Hub search scans without the current-room predicate"
        yield action, replace(
            state,
            stage="scanned",
            reached_scan=True,
            matched_ids=matches,
        )
        return

    if state.stage == "scanned":
        page, total = _search_page(state.matched_ids, limit=state.limit, offset=state.offset, mutation=mutation)
        yield "the first search page applies the count query, stable ordering, offset, and limit", replace(
            state,
            stage="page1",
            response_status="200",
            page1_ids=page,
            page1_total=total,
            plaintext_returned=bool(page),
        )
        return

    if state.stage == "page1":
        page, total = _search_page(
            state.matched_ids,
            limit=state.limit,
            offset=state.offset + state.limit,
            mutation=mutation,
        )
        yield "the adjacent search page starts exactly after the first page in the same stable ordering", replace(
            state,
            stage="responded",
            response_status="200",
            page2_ids=page,
            page2_total=total,
            plaintext_returned=state.plaintext_returned or bool(page),
        )
        return


def invalid_search_text_never_reaches_scan_or_results(state: SearchState) -> bool:
    if 1 <= len(state.query) <= MAX_SEARCH_QUERY_CHARS:
        return True
    return not state.reached_scan and not state.page1_ids and not state.page2_ids and state.response_status != "200"


def invalid_pagination_input_never_reaches_scan_or_results(state: SearchState) -> bool:
    if 1 <= state.limit <= MAX_SEARCH_LIMIT and 0 <= state.offset <= MAX_SEARCH_OFFSET:
        return True
    return not state.reached_scan and not state.page1_ids and not state.page2_ids and state.response_status != "200"


def successful_pages_are_bounded_and_total_counts_every_match(state: SearchState) -> bool:
    if state.transport != "hub" or state.response_status != "200":
        return True
    if not (1 <= state.limit <= MAX_SEARCH_LIMIT and 0 <= state.offset <= MAX_SEARCH_OFFSET):
        return False
    expected_total = len(_literal_match_ids(state.query))
    return (
        len(state.page1_ids) <= state.limit
        and len(state.page2_ids) <= state.limit
        and (state.page1_total in (-1, expected_total))
        and (state.page2_total in (-1, expected_total))
    )


def adjacent_pages_are_disjoint_contiguous_and_stably_ordered(state: SearchState) -> bool:
    if state.scenario != "pagination-needle" or state.stage != "responded" or state.transport != "hub":
        return True
    expected = _literal_match_ids(state.query)
    first = expected[state.offset:state.offset + state.limit]
    second_offset = state.offset + state.limit
    second = expected[second_offset:second_offset + state.limit]
    return (
        state.matched_ids == expected
        and state.page1_ids == first
        and state.page2_ids == second
        and set(state.page1_ids).isdisjoint(state.page2_ids)
        and state.page1_ids + state.page2_ids == expected[state.offset:second_offset + state.limit]
    )


def search_results_are_literal_and_scoped_to_the_current_room(state: SearchState) -> bool:
    if state.transport != "hub" or not state.reached_scan:
        return True
    return state.matched_ids == _literal_match_ids(state.query)


def xmtp_search_returns_zero_plaintext_without_scanning(state: SearchState) -> bool:
    if state.transport != "xmtp" or state.stage != "responded":
        return True
    return (
        not state.reached_scan
        and not state.page1_ids
        and not state.page2_ids
        and state.page1_total == 0
        and not state.plaintext_returned
    )


def inactive_or_nonmember_search_fails_closed_without_plaintext(state: SearchState) -> bool:
    if state.room_active and state.role != "none":
        return True
    return (
        state.response_status != "200"
        and not state.reached_scan
        and not state.page1_ids
        and not state.page2_ids
        and not state.plaintext_returned
    )


def fmt_search(state: SearchState) -> str:
    return (
        f"{state.scenario}/{state.stage}, qLen={len(state.query)}, limit={state.limit}, offset={state.offset}, "
        f"role={state.role}, active={state.room_active}, transport={state.transport}, status={state.response_status}, "
        f"scan={state.reached_scan}, matches={state.matched_ids}, p1={state.page1_ids}/{state.page1_total}, "
        f"p2={state.page2_ids}/{state.page2_total}, plaintext={state.plaintext_returned}"
    )


# ── Bootstrap pending cap, role visibility, and tail-query budget ───────────


@dataclass(frozen=True)
class BootstrapRedemptionRow:
    id: str
    room: str
    status: str
    created_rank: int


def _bootstrap_rows() -> tuple[BootstrapRedemptionRow, ...]:
    current = tuple(
        BootstrapRedemptionRow(f"r{index:02d}", "room", "pending", 1_000 - index)
        for index in range(60)
    )
    return current + (
        BootstrapRedemptionRow("xroom", "other", "pending", 2_000),
        BootstrapRedemptionRow("approved", "room", "approved", 1_999),
        BootstrapRedemptionRow("denied", "room", "denied", 1_998),
    )


BOOTSTRAP_REDEMPTIONS = _bootstrap_rows()
BOOTSTRAP_TASKS = (
    ("t01", "plaintext task query", "plaintext task result"),
    ("t02", "second plaintext query", "second plaintext result"),
)


@dataclass(frozen=True)
class BootstrapState:
    role: str  # owner / member / viewer / none
    room_active: bool
    transport: str  # hub / xmtp
    stage: str = "idle"  # idle / authorized / tail-built / executed / responded / rejected
    response_status: str = "none"  # none / 200 / 403 / 404
    payload_returned: bool = False
    redemption_branch_built: bool = False
    selected_redemptions: tuple[BootstrapRedemptionRow, ...] = ()
    tail_queries: int = 0
    per_row_queries: int = 0
    response_pending_ids: tuple[str, ...] = ()
    response_tasks: tuple[tuple[str, str, str | None], ...] = ()
    plaintext_leaked: bool = False


BOOTSTRAP_INITIAL = tuple(
    BootstrapState(role=role, room_active=active, transport=transport)
    for role, active, transport in product(
        ("owner", "member", "viewer", "none"),
        (True, False),
        ("hub", "xmtp"),
    )
)
BOOTSTRAP_ROLES = {"owner", "member", "viewer"}


def _stable_bootstrap_rows(rows: Iterable[BootstrapRedemptionRow]) -> tuple[BootstrapRedemptionRow, ...]:
    return tuple(sorted(rows, key=lambda row: (-row.created_rank, row.id)))


def _current_pending_rows() -> tuple[BootstrapRedemptionRow, ...]:
    return _stable_bootstrap_rows(
        row for row in BOOTSTRAP_REDEMPTIONS if row.room == "room" and row.status == "pending"
    )


def _expected_pending_ids() -> tuple[str, ...]:
    return tuple(row.id for row in _current_pending_rows()[:BOOTSTRAP_PENDING_CAP])


def _selected_bootstrap_redemptions(role: str, mutation: BootstrapMutation) -> tuple[tuple[BootstrapRedemptionRow, ...], bool]:
    if role != "owner" and mutation != "nonowner-pending-leak":
        return (), False
    rows = BOOTSTRAP_REDEMPTIONS
    if mutation != "room-filter-removed":
        rows = tuple(row for row in rows if row.room == "room")
    if mutation != "status-filter-removed":
        rows = tuple(row for row in rows if row.status == "pending")
    rows = _stable_bootstrap_rows(rows)
    if mutation != "pending-cap-removed":
        rows = rows[:BOOTSTRAP_PENDING_CAP]
    return rows, True


def bootstrap_steps(state: BootstrapState, mutation: BootstrapMutation) -> Iterable[tuple[str, BootstrapState]]:
    if state.stage == "idle":
        forbidden = not state.room_active or state.role not in BOOTSTRAP_ROLES
        if forbidden and mutation != "access-bypassed":
            status = "404" if not state.room_active else "403"
            yield "bootstrap rejects inactive rooms and nonmembers before aggregate construction", replace(
                state,
                stage="rejected",
                response_status=status,
            )
        else:
            action = "bootstrap admits an active owner member or viewer"
            if forbidden:
                action = "mutation: bootstrap bypasses room activity or membership validation"
            yield action, replace(state, stage="authorized")
        return

    if state.stage == "authorized":
        selected, branch_built = _selected_bootstrap_redemptions(state.role, mutation)
        if branch_built and state.role == "owner":
            action = "the owner-only redemption branch is ranked, filtered, capped, and combined with tasks in one union tail"
        elif branch_built:
            action = "mutation: a non-owner response builds the pending-redemption branch"
        else:
            action = "a non-owner tail statement contains only the task branch"
        yield action, replace(
            state,
            stage="tail-built",
            redemption_branch_built=branch_built,
            selected_redemptions=selected,
        )
        return

    if state.stage == "tail-built":
        per_row = len(state.selected_redemptions) if mutation == "nplus1-tail-queries" else 0
        action = "bootstrap executes the redemption/task tail once through union_all"
        if mutation == "nplus1-tail-queries":
            action = "mutation: bootstrap executes one tail query plus one query per redemption row"
        yield action, replace(
            state,
            stage="executed",
            tail_queries=1,
            per_row_queries=per_row,
        )
        return

    if state.stage == "executed":
        encrypted = state.transport == "xmtp"
        if encrypted and mutation != "xmtp-plaintext-returned":
            tasks = tuple((task_id, "", None) for task_id, _query, _result in BOOTSTRAP_TASKS)
        else:
            tasks = tuple((task_id, query, result) for task_id, query, result in BOOTSTRAP_TASKS)
        pending = tuple(row.id for row in state.selected_redemptions) if state.redemption_branch_built else ()
        leaked = encrypted and any(bool(query) or result is not None for _task_id, query, result in tasks)
        action = "bootstrap serializes the transport-aware aggregate response"
        if leaked:
            action = "mutation: encrypted bootstrap serializes plaintext task query or result fields"
        yield action, replace(
            state,
            stage="responded",
            response_status="200",
            payload_returned=True,
            response_pending_ids=pending,
            response_tasks=tasks,
            plaintext_leaked=leaked,
        )
        return


def bootstrap_payloads_require_active_authorized_access(state: BootstrapState) -> bool:
    if not state.payload_returned:
        return not state.response_tasks and not state.response_pending_ids
    return state.room_active and state.role in BOOTSTRAP_ROLES and state.response_status == "200"


def owner_pending_redemptions_are_newest_stable_and_capped_at_50(state: BootstrapState) -> bool:
    if state.role != "owner" or not state.payload_returned:
        return True
    return len(state.response_pending_ids) <= BOOTSTRAP_PENDING_CAP and state.response_pending_ids == _expected_pending_ids()


def nonowner_roles_never_query_or_receive_pending_redemptions(state: BootstrapState) -> bool:
    if state.role not in ("member", "viewer"):
        return True
    return not state.redemption_branch_built and not state.response_pending_ids


def pending_redemptions_are_current_room_and_pending_only(state: BootstrapState) -> bool:
    valid_ids = {row.id for row in _current_pending_rows()}
    return all(row_id in valid_ids for row_id in state.response_pending_ids)


def bootstrap_tail_stays_one_union_query_without_nplus1(state: BootstrapState) -> bool:
    if state.stage not in ("executed", "responded"):
        return True
    return state.tail_queries == 1 and state.per_row_queries == 0


def encrypted_bootstrap_tasks_carry_zero_plaintext(state: BootstrapState) -> bool:
    if state.transport != "xmtp" or not state.payload_returned:
        return True
    return all(query == "" and result is None for _task_id, query, result in state.response_tasks) and not state.plaintext_leaked


def fmt_bootstrap(state: BootstrapState) -> str:
    return (
        f"role={state.role}, active={state.room_active}, transport={state.transport}, stage={state.stage}, "
        f"status={state.response_status}, branch={state.redemption_branch_built}, "
        f"selected={len(state.selected_redemptions)}, tail={state.tail_queries}+{state.per_row_queries}, "
        f"pending={state.response_pending_ids}, tasks={state.response_tasks}, leaked={state.plaintext_leaked}"
    )


# ── Agent binding input bounds and one-time claim ───────────────────────────


@dataclass(frozen=True)
class BindingState:
    mode: str  # invite-input / claim-boundary / claim-race
    scenario: str
    target_agent_user_id: str | None = None
    target_agent_username: str | None = None
    extra_present: bool = False
    claim_code: str = ""
    stage: str = "idle"
    response_status: str = "none"  # none / 201 / 200 / 409 / 422
    boundary_accepted: bool = False
    endpoint_processing_reached: bool = False
    invite_written: bool = False
    untargeted_invite_written: bool = False
    digest_computed: bool = False
    invite_status: str = ""  # active / consumed / revoked / expired
    target_agent: str = ""  # none / one
    claimed_by: str = ""
    agent_one_stage: str = "idle"  # idle / hashed / cas / done
    agent_two_stage: str = "idle"
    agent_one_result: str = ""
    agent_two_result: str = ""
    agent_one_bound: bool = False
    agent_two_bound: bool = False


def _invite_state(
    scenario: str,
    target_id: str | None,
    target_username: str | None,
    *,
    extra: bool = False,
) -> BindingState:
    return BindingState(
        mode="invite-input",
        scenario=scenario,
        target_agent_user_id=target_id,
        target_agent_username=target_username,
        extra_present=extra,
    )


def _binding_initial_states() -> tuple[BindingState, ...]:
    valid_id = "a" * MAX_BINDING_TARGET_ID_CHARS
    valid_username = "binding-agent"
    states = [
        _invite_state("valid-neither", None, None),
        _invite_state("valid-id", valid_id, None),
        _invite_state("valid-username", None, valid_username),
        _invite_state("both-targets", valid_id, valid_username),
        _invite_state("control-nul-id", "agent\x00id", None),
        _invite_state("control-newline-username", None, "agent\nname"),
        _invite_state("control-escape-username", None, "agent\x1bname"),
        _invite_state("overlong-id", "x" * (MAX_BINDING_TARGET_ID_CHARS + 1), None),
        _invite_state("overlong-username", None, "x" * (MAX_BINDING_TARGET_USERNAME_CHARS + 1)),
        _invite_state("unknown-extra", None, None, extra=True),
        BindingState(mode="claim-boundary", scenario="valid-code", claim_code="x" * 68),
        BindingState(mode="claim-boundary", scenario="overlong-code", claim_code="x" * (MAX_BINDING_CLAIM_CODE_CHARS + 1)),
        BindingState(mode="claim-race", scenario="active-untargeted", invite_status="active", target_agent="none"),
        BindingState(mode="claim-race", scenario="active-target-one", invite_status="active", target_agent="one"),
        BindingState(mode="claim-race", scenario="revoked-untargeted", invite_status="revoked", target_agent="none"),
        BindingState(mode="claim-race", scenario="expired-target-one", invite_status="expired", target_agent="one"),
    ]
    return tuple(states)


BINDING_INITIAL = _binding_initial_states()


def _contains_control_characters(value: str | None) -> bool:
    return value is not None and any(not char.isprintable() for char in value)


def invite_input_facts(state: BindingState) -> dict[str, bool]:
    return {
        "both": state.target_agent_user_id is not None and state.target_agent_username is not None,
        "control": _contains_control_characters(state.target_agent_user_id) or _contains_control_characters(state.target_agent_username),
        "overlong_id": state.target_agent_user_id is not None and len(state.target_agent_user_id) > MAX_BINDING_TARGET_ID_CHARS,
        "overlong_username": state.target_agent_username is not None and len(state.target_agent_username) > MAX_BINDING_TARGET_USERNAME_CHARS,
        "extra": state.extra_present,
        "neither": state.target_agent_user_id is None and state.target_agent_username is None,
    }


def invite_input_is_valid(state: BindingState, mutation: BindingMutation) -> bool:
    facts = invite_input_facts(state)
    valid = True
    if facts["control"] and mutation != "control-validation-removed":
        valid = False
    if (facts["overlong_id"] or facts["overlong_username"] or facts["extra"]) and mutation != "length-extra-validation-removed":
        valid = False
    if facts["both"] and mutation != "exclusive-target-removed":
        valid = False
    return valid


def invite_input_steps(state: BindingState, mutation: BindingMutation) -> Iterable[tuple[str, BindingState]]:
    if state.stage == "idle":
        if not invite_input_is_valid(state, mutation):
            yield "the strict invitation schema rejects invalid target shape before endpoint work", replace(
                state,
                stage="rejected",
                response_status="422",
            )
        else:
            action = "the strict invitation schema accepts the target shape"
            if not invite_input_is_valid(state, "none"):
                action = "mutation: the invitation schema accepts an invalid target shape"
            yield action, replace(
                state,
                stage="boundary-accepted",
                boundary_accepted=True,
            )
        return
    if state.stage == "boundary-accepted":
        yield "the endpoint starts target resolution or the undirected-invite path only after schema validation", replace(
            state,
            stage="endpoint-processing",
            endpoint_processing_reached=True,
        )
        return
    if state.stage == "endpoint-processing":
        untargeted = invite_input_facts(state)["neither"]
        yield "the endpoint commits a directed or intentionally undirected binding invitation", replace(
            state,
            stage="done",
            response_status="201",
            invite_written=True,
            untargeted_invite_written=untargeted,
        )
        return


def claim_code_steps(state: BindingState, mutation: BindingMutation) -> Iterable[tuple[str, BindingState]]:
    overlong = len(state.claim_code) > MAX_BINDING_CLAIM_CODE_CHARS
    if state.stage == "idle":
        if overlong and mutation != "code-cap-removed":
            yield "the claim schema rejects a code over 128 characters before hashing", replace(
                state,
                stage="rejected",
                response_status="422",
            )
        else:
            action = "the claim schema accepts the bounded code shape"
            if overlong:
                action = "mutation: the claim schema accepts a code over 128 characters"
            yield action, replace(
                state,
                stage="boundary-accepted",
                boundary_accepted=True,
            )
        return
    if state.stage == "boundary-accepted":
        yield "the claim endpoint computes the salted comparison digest only after the length boundary", replace(
            state,
            stage="digested",
            digest_computed=True,
        )
        return


def _claimant_state_name(claimant: str) -> str:
    return "agent_one" if claimant == "one" else "agent_two"


def _claimant_stage(state: BindingState, claimant: str) -> str:
    return state.agent_one_stage if claimant == "one" else state.agent_two_stage


def _claimant_bound(state: BindingState, claimant: str) -> bool:
    return state.agent_one_bound if claimant == "one" else state.agent_two_bound


def _replace_claimant(
    state: BindingState,
    claimant: str,
    *,
    stage: str | None = None,
    result: str | None = None,
    bound: bool | None = None,
) -> BindingState:
    prefix = _claimant_state_name(claimant)
    values = {}
    if stage is not None:
        values[f"{prefix}_stage"] = stage
    if result is not None:
        values[f"{prefix}_result"] = result
    if bound is not None:
        values[f"{prefix}_bound"] = bound
    return replace(state, **values)


def _claim_cas_succeeds(state: BindingState, claimant: str, mutation: BindingMutation) -> bool:
    if state.invite_status == "active":
        status_ok = True
    elif state.invite_status == "consumed":
        status_ok = mutation == "repeat-claim-allowed"
    else:
        status_ok = mutation == "terminal-invite-accepted"
    target_ok = state.target_agent == "none" or state.target_agent == claimant or mutation == "wrong-target-accepted"
    return status_ok and target_ok and not _claimant_bound(state, claimant)


def binding_race_steps(state: BindingState, mutation: BindingMutation) -> Iterable[tuple[str, BindingState]]:
    for claimant in ("one", "two"):
        stage = _claimant_stage(state, claimant)
        if stage == "idle":
            yield f"claimant {claimant} authenticates as an agent and reaches the bounded code check", _replace_claimant(
                state,
                claimant,
                stage="hashed",
            )
            continue
        if stage == "hashed":
            yield f"claimant {claimant} hashes the presented code and reads the persisted invitation", _replace_claimant(
                state,
                claimant,
                stage="cas",
            )
            continue
        if stage == "cas":
            success = _claim_cas_succeeds(state, claimant, mutation)
            if success:
                next_state = replace(state, invite_status="consumed", claimed_by=state.claimed_by or claimant)
                next_state = _replace_claimant(next_state, claimant, stage="done", result="success", bound=True)
                yield f"claimant {claimant} wins the atomic unconsumed/unrevoked/unexpired invitation update", next_state
            else:
                yield f"claimant {claimant} loses the conditional invitation or ownership update and receives 409", _replace_claimant(
                    state,
                    claimant,
                    stage="done",
                    result="rejected",
                )


def binding_steps(state: BindingState, mutation: BindingMutation) -> Iterable[tuple[str, BindingState]]:
    if state.mode == "invite-input":
        yield from invite_input_steps(state, mutation)
    elif state.mode == "claim-boundary":
        yield from claim_code_steps(state, mutation)
    else:
        yield from binding_race_steps(state, mutation)


def control_characters_never_reach_target_resolution_or_invite_write(state: BindingState) -> bool:
    if state.mode != "invite-input" or not invite_input_facts(state)["control"]:
        return True
    return not state.endpoint_processing_reached and not state.invite_written and state.response_status != "201"


def overlong_or_extra_invitation_fields_never_reach_target_resolution_or_write(state: BindingState) -> bool:
    if state.mode != "invite-input":
        return True
    facts = invite_input_facts(state)
    if not (facts["overlong_id"] or facts["overlong_username"] or facts["extra"]):
        return True
    return not state.endpoint_processing_reached and not state.invite_written and state.response_status != "201"


def simultaneous_targets_are_rejected_while_undirected_invitations_remain_valid(state: BindingState) -> bool:
    if state.mode != "invite-input":
        return True
    facts = invite_input_facts(state)
    if facts["both"] and state.invite_written:
        return False
    if facts["neither"] and not facts["extra"] and state.stage == "done":
        return state.invite_written and state.untargeted_invite_written
    return True


def overlong_claim_codes_never_reach_digest_or_hashing(state: BindingState) -> bool:
    if state.mode != "claim-boundary" or len(state.claim_code) <= MAX_BINDING_CLAIM_CODE_CHARS:
        return True
    return not state.digest_computed


def one_invitation_is_successfully_claimed_at_most_once(state: BindingState) -> bool:
    if state.mode != "claim-race":
        return True
    winners = sum(result == "success" for result in (state.agent_one_result, state.agent_two_result))
    return winners <= 1


def revoked_or_expired_invitations_are_never_claimed(state: BindingState) -> bool:
    if state.mode != "claim-race" or not state.scenario.startswith(("revoked", "expired")):
        return True
    return state.agent_one_result != "success" and state.agent_two_result != "success"


def targeted_invitations_are_claimable_only_by_the_matching_agent(state: BindingState) -> bool:
    if state.mode != "claim-race" or state.target_agent != "one":
        return True
    return state.agent_two_result != "success" and not state.agent_two_bound


def fmt_binding(state: BindingState) -> str:
    if state.mode == "invite-input":
        return (
            f"invite={state.scenario}/{state.stage}, status={state.response_status}, boundary={state.boundary_accepted}, "
            f"resolution={state.endpoint_processing_reached}, written={state.invite_written}, undirected={state.untargeted_invite_written}"
        )
    if state.mode == "claim-boundary":
        return f"claim-input={state.scenario}/{state.stage}, status={state.response_status}, digest={state.digest_computed}"
    return (
        f"race={state.scenario}, invite={state.invite_status}, target={state.target_agent}, claimedBy={state.claimed_by}, "
        f"one={state.agent_one_stage}/{state.agent_one_result}/bound{state.agent_one_bound}, "
        f"two={state.agent_two_stage}/{state.agent_two_result}/bound{state.agent_two_bound}"
    )


# ── Harness registration ────────────────────────────────────────────────────


def _search_check(invariant: str, predicate, mutation: SearchMutation = "none"):
    return bfs_check(
        model=SEARCH_MODEL if mutation == "none" else f"{SEARCH_MODEL}/{mutation}",
        invariant=invariant,
        initial=SEARCH_INITIAL,
        successors=lambda state: search_steps(state, mutation),
        holds=predicate,
    )


def _bootstrap_check(invariant: str, predicate, mutation: BootstrapMutation = "none"):
    return bfs_check(
        model=BOOTSTRAP_MODEL if mutation == "none" else f"{BOOTSTRAP_MODEL}/{mutation}",
        invariant=invariant,
        initial=BOOTSTRAP_INITIAL,
        successors=lambda state: bootstrap_steps(state, mutation),
        holds=predicate,
    )


def _binding_check(invariant: str, predicate, mutation: BindingMutation = "none"):
    return bfs_check(
        model=BINDING_MODEL if mutation == "none" else f"{BINDING_MODEL}/{mutation}",
        invariant=invariant,
        initial=BINDING_INITIAL,
        successors=lambda state: binding_steps(state, mutation),
        holds=predicate,
    )


SEARCH_SPECS = (
    ("search text outside 1..256 characters never reaches scan or results", invalid_search_text_never_reaches_scan_or_results),
    ("pagination input outside limit 1..100 or offset 0..1000000 never reaches scan or results", invalid_pagination_input_never_reaches_scan_or_results),
    ("successful search pages stay bounded and total counts every match rather than page length", successful_pages_are_bounded_and_total_counts_every_match),
    ("adjacent search pages are disjoint contiguous and stably ordered", adjacent_pages_are_disjoint_contiguous_and_stably_ordered),
    ("LIKE metacharacters match literally and search results stay scoped to the current room", search_results_are_literal_and_scoped_to_the_current_room),
    ("XMTP search returns zero plaintext rows without scanning Hub storage", xmtp_search_returns_zero_plaintext_without_scanning),
    ("inactive rooms and nonmembers fail closed without plaintext search results", inactive_or_nonmember_search_fails_closed_without_plaintext),
)

BOOTSTRAP_SPECS = (
    ("bootstrap payloads require an active room and owner member or viewer access", bootstrap_payloads_require_active_authorized_access),
    ("owner pending redemptions are newest-first stable and strictly capped at 50", owner_pending_redemptions_are_newest_stable_and_capped_at_50),
    ("member and viewer roles never query or receive pending redemption metadata", nonowner_roles_never_query_or_receive_pending_redemptions),
    ("pending redemptions include only current-room rows with pending status", pending_redemptions_are_current_room_and_pending_only),
    ("the redemption/task tail remains one union_all query without N+1 amplification", bootstrap_tail_stays_one_union_query_without_nplus1),
    ("encrypted bootstrap tasks carry zero plaintext query or result fields", encrypted_bootstrap_tasks_carry_zero_plaintext),
)

BINDING_SPECS = (
    ("control characters in invitation targets never reach target resolution or invite writes", control_characters_never_reach_target_resolution_or_invite_write),
    ("overlong or unknown extra invitation fields never reach target resolution or invite writes", overlong_or_extra_invitation_fields_never_reach_target_resolution_or_write),
    ("simultaneous target id and username are rejected while undirected invitations remain valid", simultaneous_targets_are_rejected_while_undirected_invitations_remain_valid),
    ("claim codes over 128 characters never reach digest or hashing work", overlong_claim_codes_never_reach_digest_or_hashing),
    ("one binding invitation is successfully claimed at most once", one_invitation_is_successfully_claimed_at_most_once),
    ("revoked or expired binding invitations are never claimed", revoked_or_expired_invitations_are_never_claimed),
    ("a targeted binding invitation is claimable only by the matching target agent", targeted_invitations_are_claimable_only_by_the_matching_agent),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [(_search_check(name, predicate), fmt_search, "proved") for name, predicate in SEARCH_SPECS]
        checks.extend((_bootstrap_check(name, predicate), fmt_bootstrap, "proved") for name, predicate in BOOTSTRAP_SPECS)
        checks.extend((_binding_check(name, predicate), fmt_binding, "proved") for name, predicate in BINDING_SPECS)
        return checks

    search_variants = (
        (
            "q-length-bound-removed",
            "mutation removing the search text length bound reaches the message scan",
            invalid_search_text_never_reaches_scan_or_results,
        ),
        (
            "limit-offset-upper-bounds-removed",
            "mutation removing pagination upper bounds reaches the message scan",
            invalid_pagination_input_never_reaches_scan_or_results,
        ),
        (
            "total-uses-page-length",
            "mutation using len(results) as total undercounts a multi-page match set",
            successful_pages_are_bounded_and_total_counts_every_match,
        ),
        (
            "offset-skipped",
            "mutation skipping offset returns the first page again as the adjacent page",
            adjacent_pages_are_disjoint_contiguous_and_stably_ordered,
        ),
        (
            "like-escape-removed",
            "mutation removing LIKE escaping turns percent or underscore into wildcard matches",
            search_results_are_literal_and_scoped_to_the_current_room,
        ),
        (
            "xmtp-search-allowed",
            "mutation allowing XMTP search scans and returns plaintext rows",
            xmtp_search_returns_zero_plaintext_without_scanning,
        ),
        (
            "access-gate-removed",
            "mutation bypassing room or membership validation returns search plaintext",
            inactive_or_nonmember_search_fails_closed_without_plaintext,
        ),
        (
            "room-filter-removed",
            "mutation removing the room predicate returns another room's matching message",
            search_results_are_literal_and_scoped_to_the_current_room,
        ),
    )
    bootstrap_variants = (
        (
            "pending-cap-removed",
            "mutation removing sort_order <= 50 returns more than 50 pending redemptions",
            owner_pending_redemptions_are_newest_stable_and_capped_at_50,
        ),
        (
            "nonowner-pending-leak",
            "mutation leaking the pending branch lets a member receive approval metadata",
            nonowner_roles_never_query_or_receive_pending_redemptions,
        ),
        (
            "room-filter-removed",
            "mutation removing the room filter leaks another room's pending redemption",
            pending_redemptions_are_current_room_and_pending_only,
        ),
        (
            "status-filter-removed",
            "mutation removing the pending status filter includes decided redemptions",
            pending_redemptions_are_current_room_and_pending_only,
        ),
        (
            "nplus1-tail-queries",
            "mutation adding per-row redemption queries exceeds the single tail-query budget",
            bootstrap_tail_stays_one_union_query_without_nplus1,
        ),
        (
            "xmtp-plaintext-returned",
            "mutation returning task plaintext leaks query or result content for an encrypted room",
            encrypted_bootstrap_tasks_carry_zero_plaintext,
        ),
        (
            "access-bypassed",
            "mutation bypassing activity or membership validation returns an aggregate payload",
            bootstrap_payloads_require_active_authorized_access,
        ),
    )
    binding_variants = (
        (
            "control-validation-removed",
            "mutation removing no_control_characters lets a control-character target reach invite writing",
            control_characters_never_reach_target_resolution_or_invite_write,
        ),
        (
            "length-extra-validation-removed",
            "mutation removing length or extra-key validation lets an invalid target shape reach invite writing",
            overlong_or_extra_invitation_fields_never_reach_target_resolution_or_write,
        ),
        (
            "exclusive-target-removed",
            "mutation removing exclusive_target writes an invitation with both target forms",
            simultaneous_targets_are_rejected_while_undirected_invitations_remain_valid,
        ),
        (
            "code-cap-removed",
            "mutation removing the 128-character claim cap reaches digest computation",
            overlong_claim_codes_never_reach_digest_or_hashing,
        ),
        (
            "repeat-claim-allowed",
            "mutation allowing a consumed invitation lets two claimants win the same invitation",
            one_invitation_is_successfully_claimed_at_most_once,
        ),
        (
            "terminal-invite-accepted",
            "mutation accepting a revoked or expired invitation produces a successful claim",
            revoked_or_expired_invitations_are_never_claimed,
        ),
        (
            "wrong-target-accepted",
            "mutation accepting the wrong subject lets a non-target agent claim a targeted invitation",
            targeted_invitations_are_claimable_only_by_the_matching_agent,
        ),
    )

    checks = []
    for mutation, invariant, predicate in search_variants:
        checks.append((_search_check(invariant, predicate, mutation), fmt_search, "counterexample"))
    for mutation, invariant, predicate in bootstrap_variants:
        checks.append((_bootstrap_check(invariant, predicate, mutation), fmt_bootstrap, "counterexample"))
    for mutation, invariant, predicate in binding_variants:
        checks.append((_binding_check(invariant, predicate, mutation), fmt_binding, "counterexample"))
    return checks
