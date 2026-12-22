"""Model 50 — Wave 105B backend permission-first and write boundary proofs.

Grounding in the merged Wave 105B source (PR #326):

- ``backend/app/api/search.py`` resolves a missing room into the same
  ``require_role`` denial path before raising 404, so an outsider receives the
  same 403 response for missing and existing foreign rooms.
- ``backend/app/activity/service.py`` checks helper-owner or agent membership
  and seat authority before ``_active_room``.  Missing and existing foreign
  rooms therefore share the endpoint's no-access 403 for unauthorized callers.
  Authorized stale room rows may still reach the explicit active-room probe;
  that is not an outsider oracle and is modeled distinctly.
- ``backend/app/core/pagination.py`` supplies ``MAX_PAGE_AT_LIMIT_200``, and
  both ``backend/app/a2a/routes.py`` and ``backend/app/approval/routes.py``
  validate ``page <= MAX_PAGE_AT_LIMIT_200`` while ``limit <= 200``.  Invalid
  pages are rejected by FastAPI validation before service/database work and
  valid offsets cannot overflow signed PostgreSQL BIGINT.
- ``backend/app/knowledge/routes.py`` bounds ``CreateDocRequest.author_id`` at
  36 characters before the route body runs.  The route then requires member
  access, rejects XMTP document bodies, rejects author impersonation, and passes
  ``current_user.id`` rather than trusting the payload author.  Defaults in
  ``backend/app/knowledge/models.py`` populate id and timestamps before commit,
  while ``backend/app/knowledge/service.py`` commits without ``db.refresh``.

Finite scope: this models route/service decision order, response equivalence,
validation boundaries, and write-path query shape.  It is not a SQL engine,
FastAPI exception middleware, or a concurrent database scheduler.  Actor-id and
checkpoint signer allowlists are covered by their pre-existing models and are
not re-proved here.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

AccessMutation = Literal["none", "search-existence-first", "activity-existence-first"]
PaginationMutation = Literal["none", "tasks-page-cap-removed", "approvals-page-cap-removed"]
KnowledgeMutation = Literal[
    "none",
    "author-cap-removed",
    "payload-author-trusted",
    "post-commit-refresh",
    "xmtp-write-allowed",
    "precommit-defaults-removed",
]

ACCESS_MODEL = "wave105b-backend-no-access-oracle-closure-boundary"
PAGINATION_MODEL = "wave105b-backend-shared-pagination-bigint-boundary"
KNOWLEDGE_MODEL = "wave105b-knowledge-author-validation-write-boundary"

BIGINT_MAX = 2**63 - 1
MAX_LIMIT = 200
MAX_PAGE = BIGINT_MAX // MAX_LIMIT + 1
ROLE_RANK = {"viewer": 0, "member": 1, "owner": 2}


# ── Machine 1: permission-first closure of room-existence oracles ───────

# case -> (endpoint, room exists, room active, caller role, seat present,
#          seat paused, no-access denial class)
ACCESS_CASES = {
    "search-missing-foreign": ("search", False, False, "none", False, False, "search"),
    "search-active-foreign": ("search", True, True, "none", False, False, "search"),
    "search-inactive-foreign": ("search", True, False, "none", False, False, "search"),
    "search-inactive-member": ("search", True, False, "member", False, False, "search"),
    "search-active-viewer": ("search", True, True, "viewer", False, False, None),
    "search-active-member": ("search", True, True, "member", False, False, None),
    "agent-missing-no-identity": ("agent-activity", False, False, "none", False, False, "agent"),
    "agent-active-no-identity": ("agent-activity", True, True, "none", False, False, "agent"),
    "agent-inactive-no-identity": ("agent-activity", True, False, "none", False, False, "agent"),
    "agent-active-member": ("agent-activity", True, True, "member", False, False, None),
    "agent-active-live-seat": ("agent-activity", True, True, "none", True, False, None),
    "agent-active-paused-seat": ("agent-activity", True, True, "none", True, True, None),
    "helper-missing-owner-none": ("helper-activity", False, False, "none", False, False, "helper"),
    "helper-active-owner-none": ("helper-activity", True, True, "none", False, False, "helper"),
    "helper-inactive-owner-member": ("helper-activity", True, False, "member", False, False, None),
    "helper-active-owner-member": ("helper-activity", True, True, "member", False, False, None),
    "helper-active-owner-viewer": ("helper-activity", True, True, "viewer", False, False, "helper"),
}

NO_ACCESS_DETAIL = {
    "search": "No access to this room",
    "agent": "Agent is not a member of this room",
    "helper": "Helper owner is not a member of this room",
}


@dataclass(frozen=True)
class AccessState:
    case: str
    stage: str = "request"  # request / done
    status: int = 0
    detail: str = ""
    existence_probe_count: int = 0
    authorization_first: bool = False
    rows_touched: bool = False
    ingest_committed: bool = False


ACCESS_INITIAL = tuple(AccessState(case) for case in ACCESS_CASES)


def _access_decision(case: str, mutation: AccessMutation) -> tuple[int, str, bool, int]:
    endpoint, exists, active, role, seat_present, seat_paused, _denial = ACCESS_CASES[case]
    room_active = exists and active
    existence_first = (
        endpoint == "search" and mutation == "search-existence-first"
    ) or (
        endpoint != "search" and mutation == "activity-existence-first"
    )
    if existence_first and not room_active:
        return 404, "Room not found", False, 1

    if endpoint == "search":
        role_ok = role in ROLE_RANK and room_active
        if not role_ok:
            return 403, NO_ACCESS_DETAIL["search"], True, 0
        return 200, "search-results", True, 0

    if endpoint == "agent-activity":
        member_or_seat = role in ROLE_RANK or seat_present
        if not member_or_seat:
            return 403, NO_ACCESS_DETAIL["agent"], True, 0
        if not room_active:
            return 404, "Room not found", True, 1
        if seat_present and seat_paused:
            return 403, "Agent seat is paused", True, 1
        return 200, "activity-ingested", True, 1

    write_role = role in {"owner", "member"}
    if not write_role:
        return 403, NO_ACCESS_DETAIL["helper"], True, 0
    if not room_active:
        return 404, "Room not found", True, 1
    return 200, "activity-ingested", True, 1


def access_steps(state: AccessState, mutation: AccessMutation) -> Iterable[tuple[str, AccessState]]:
    if state.stage != "request":
        return
    endpoint = ACCESS_CASES[state.case][0]
    status, detail, authorization_first, existence_probes = _access_decision(state.case, mutation)
    if status == 200:
        action = "authorize first, then perform the room-scoped search or activity ingest"
    elif status == 403:
        action = "deny access before disclosing whether the target room exists"
    else:
        action = "probe room activity only after caller authority has been established"
    yield action, replace(
        state,
        stage="done",
        status=status,
        detail=detail,
        existence_probe_count=existence_probes,
        authorization_first=authorization_first,
        rows_touched=status == 200 and endpoint == "search",
        ingest_committed=status == 200 and endpoint != "search",
    )


def no_access_responses_are_uniform_across_room_existence(state: AccessState) -> bool:
    if state.stage != "done":
        return True
    denial = ACCESS_CASES[state.case][6]
    if denial is None:
        return True
    return (
        state.status == 403
        and state.detail == NO_ACCESS_DETAIL[denial]
        and state.existence_probe_count == 0
        and state.authorization_first
    )


def denied_requests_never_touch_or_commit_room_data(state: AccessState) -> bool:
    if state.stage != "done":
        return True
    denial = ACCESS_CASES[state.case][6]
    if denial is not None:
        return not state.rows_touched and not state.ingest_committed
    endpoint = ACCESS_CASES[state.case][0]
    if state.status != 200:
        return not state.rows_touched and not state.ingest_committed
    if endpoint == "search":
        return state.rows_touched and not state.ingest_committed
    return state.ingest_committed and not state.rows_touched


def fmt_access(state: AccessState) -> str:
    return (
        f"access[{state.case}, status={state.status}, detail={state.detail or '-'}, "
        f"probes={state.existence_probe_count}, rows={state.rows_touched}, ingest={state.ingest_committed}]"
    )


# ── Machine 2: shared task/approval pagination BIGINT boundary ──────────

# case -> (endpoint, page, limit)
EVENT_PAGE_CASES = {
    "tasks-valid-first": ("tasks", 1, 50),
    "tasks-valid-max-page": ("tasks", MAX_PAGE, 200),
    "tasks-page-overflow": ("tasks", MAX_PAGE + 1, 200),
    "tasks-page-huge": ("tasks", 2**63 + 8, 200),
    "tasks-page-zero": ("tasks", 0, 50),
    "tasks-limit-overflow": ("tasks", 1, 201),
    "approvals-valid-first": ("approvals", 1, 50),
    "approvals-valid-max-page": ("approvals", MAX_PAGE, 200),
    "approvals-page-overflow": ("approvals", MAX_PAGE + 1, 200),
    "approvals-page-huge": ("approvals", 2**63 + 8, 200),
    "approvals-page-zero": ("approvals", 0, 50),
    "approvals-limit-overflow": ("approvals", 1, 201),
}


@dataclass(frozen=True)
class EventPageState:
    case: str
    stage: str = "request"  # request / validated / done
    accepted: bool = False
    rejected: bool = False
    service_reached: bool = False
    offset: int = 0


EVENT_PAGE_INITIAL = tuple(EventPageState(case) for case in EVENT_PAGE_CASES)


def _event_page_valid(case: str, mutation: PaginationMutation) -> bool:
    endpoint, page, limit = EVENT_PAGE_CASES[case]
    page_ok = 1 <= page <= MAX_PAGE
    if mutation == "tasks-page-cap-removed" and endpoint == "tasks":
        page_ok = page >= 1
    if mutation == "approvals-page-cap-removed" and endpoint == "approvals":
        page_ok = page >= 1
    return page_ok and 1 <= limit <= MAX_LIMIT


def event_page_steps(state: EventPageState, mutation: PaginationMutation) -> Iterable[tuple[str, EventPageState]]:
    if state.stage == "request":
        if _event_page_valid(state.case, mutation):
            yield "validate page and limit against the shared exact bounds", replace(
                state, stage="validated", accepted=True
            )
        else:
            yield "reject the out-of-range page or limit with 422 before service code", replace(
                state, stage="done", rejected=True
            )
        return
    if state.stage == "validated":
        _endpoint, page, limit = EVENT_PAGE_CASES[state.case]
        yield "enter the list service and compute (page - 1) * limit", replace(
            state,
            stage="done",
            service_reached=True,
            offset=(page - 1) * limit,
        )


def accepted_event_pages_match_the_exact_shared_boundary(state: EventPageState) -> bool:
    if state.stage != "done":
        return True
    _endpoint, page, limit = EVENT_PAGE_CASES[state.case]
    expected = 1 <= page <= MAX_PAGE and 1 <= limit <= MAX_LIMIT
    return state.accepted == expected and state.rejected != expected and state.service_reached == expected


def accepted_event_pages_never_overflow_signed_bigint_offsets(state: EventPageState) -> bool:
    return not state.service_reached or state.offset <= BIGINT_MAX


def fmt_event_page(state: EventPageState) -> str:
    return (
        f"event-page[{state.case}, accepted={state.accepted}, rejected={state.rejected}, "
        f"service={state.service_reached}, offset={state.offset}]"
    )


# ── Machine 3: knowledge author validation and complete write path ──────

# case -> (author length or None, payload author, transport)
KNOWLEDGE_CASES = {
    "valid-no-author": (None, None, "hub"),
    "valid-own-author-36": (36, "current-user", "hub"),
    "too-long-37-self": (37, "current-user", "hub"),
    "too-long-128-other": (128, "other-user", "hub"),
    "foreign-author-36": (36, "other-user", "hub"),
    "xmtp-valid": (None, None, "xmtp"),
}


@dataclass(frozen=True)
class KnowledgeState:
    case: str
    stage: str = "request"  # request / route / service / after-commit / done
    status: int = 0
    validation_rejected: bool = False
    role_checked: bool = False
    encrypted_rejected: bool = False
    impersonation_rejected: bool = False
    insert_reached: bool = False
    write_committed: bool = False
    stored_author: str = ""
    generated_id_known: bool = False
    timestamps_known: bool = False
    post_commit_selects: int = 0


KNOWLEDGE_INITIAL = tuple(KnowledgeState(case) for case in KNOWLEDGE_CASES)


def knowledge_steps(state: KnowledgeState, mutation: KnowledgeMutation) -> Iterable[tuple[str, KnowledgeState]]:
    author_len, payload_author, transport = KNOWLEDGE_CASES[state.case]
    if state.stage == "request":
        too_long = author_len is not None and author_len > 36
        if too_long and mutation != "author-cap-removed":
            yield "reject the overlong author_id in request validation before entering the route", replace(
                state, stage="done", status=422, validation_rejected=True
            )
            return
        yield "enter the route only after the bounded schema validates", replace(
            state, stage="route", role_checked=True
        )
        return

    if state.stage == "route":
        if transport == "xmtp" and mutation != "xmtp-write-allowed":
            yield "reject encrypted-room document bodies before any knowledge insert", replace(
                state, stage="done", status=409, encrypted_rejected=True
            )
            return
        foreign_author = payload_author is not None and payload_author != "current-user"
        if foreign_author and mutation != "payload-author-trusted":
            yield "reject author impersonation before calling the knowledge service", replace(
                state, stage="done", status=403, impersonation_rejected=True
            )
            return
        stored_author = payload_author if mutation == "payload-author-trusted" and payload_author else "current-user"
        yield "call create_doc with the authenticated current user as author", replace(
            state, stage="service", insert_reached=True, stored_author=stored_author
        )
        return

    if state.stage == "service":
        fields_known = mutation != "precommit-defaults-removed"
        yield "flush and commit the document using model defaults without a refresh", replace(
            state,
            stage="after-commit",
            write_committed=True,
            generated_id_known=fields_known,
            timestamps_known=fields_known,
        )
        return

    if state.stage == "after-commit":
        if mutation == "post-commit-refresh":
            yield "mutation: refresh the committed knowledge document with another SELECT", replace(
                state, stage="done", status=200, post_commit_selects=1
            )
        else:
            yield "return the committed document representation without a post-commit SELECT", replace(
                state, stage="done", status=200
            )


def overlong_knowledge_authors_stop_before_route_and_write(state: KnowledgeState) -> bool:
    if state.stage != "done":
        return True
    author_len, _payload, _transport = KNOWLEDGE_CASES[state.case]
    if author_len is None or author_len <= 36:
        return not state.validation_rejected
    return (
        state.status == 422
        and state.validation_rejected
        and not state.role_checked
        and not state.insert_reached
        and not state.write_committed
    )


def successful_knowledge_writes_use_current_user_and_complete_defaults(state: KnowledgeState) -> bool:
    if state.stage != "done" or state.status != 200:
        return True
    return (
        state.stored_author == "current-user"
        and state.generated_id_known
        and state.timestamps_known
        and state.write_committed
        and state.post_commit_selects == 0
    )


def encrypted_or_impersonating_knowledge_requests_never_write(state: KnowledgeState) -> bool:
    if state.stage != "done":
        return True
    _author_len, payload_author, transport = KNOWLEDGE_CASES[state.case]
    if transport == "xmtp":
        return state.status == 409 and state.encrypted_rejected and not state.insert_reached and not state.write_committed
    if payload_author is not None and payload_author != "current-user":
        return state.status in {403, 422} and not state.insert_reached and not state.write_committed
    return True


def fmt_knowledge(state: KnowledgeState) -> str:
    return (
        f"knowledge[{state.case}, status={state.status}, insert={state.insert_reached}, "
        f"author={state.stored_author or '-'}, refresh-selects={state.post_commit_selects}]"
    )


# ── Harness ─────────────────────────────────────────────────────────────


def _access_check(invariant: str, predicate, mutation: AccessMutation = "none"):
    return bfs_check(
        model=ACCESS_MODEL if mutation == "none" else f"{ACCESS_MODEL}/{mutation}",
        invariant=invariant,
        initial=ACCESS_INITIAL,
        successors=lambda state: access_steps(state, mutation),
        holds=predicate,
    )


def _event_page_check(invariant: str, predicate, mutation: PaginationMutation = "none"):
    return bfs_check(
        model=PAGINATION_MODEL if mutation == "none" else f"{PAGINATION_MODEL}/{mutation}",
        invariant=invariant,
        initial=EVENT_PAGE_INITIAL,
        successors=lambda state: event_page_steps(state, mutation),
        holds=predicate,
    )


def _knowledge_check(invariant: str, predicate, mutation: KnowledgeMutation = "none"):
    return bfs_check(
        model=KNOWLEDGE_MODEL if mutation == "none" else f"{KNOWLEDGE_MODEL}/{mutation}",
        invariant=invariant,
        initial=KNOWLEDGE_INITIAL,
        successors=lambda state: knowledge_steps(state, mutation),
        holds=predicate,
    )


ACCESS_SPECS = (
    ("unauthorized missing and existing rooms share one no access response", no_access_responses_are_uniform_across_room_existence),
    ("denied requests never touch or commit room data", denied_requests_never_touch_or_commit_room_data),
)

EVENT_PAGE_SPECS = (
    ("accepted task and approval pages match the exact shared boundary", accepted_event_pages_match_the_exact_shared_boundary),
    ("accepted task and approval pages never overflow signed bigint offsets", accepted_event_pages_never_overflow_signed_bigint_offsets),
)

KNOWLEDGE_SPECS = (
    ("overlong knowledge authors stop before route and write", overlong_knowledge_authors_stop_before_route_and_write),
    ("successful knowledge writes use current user and complete defaults", successful_knowledge_writes_use_current_user_and_complete_defaults),
    ("encrypted or impersonating knowledge requests never write", encrypted_or_impersonating_knowledge_requests_never_write),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [(_access_check(name, predicate), fmt_access, "proved") for name, predicate in ACCESS_SPECS]
        checks.extend((_event_page_check(name, predicate), fmt_event_page, "proved") for name, predicate in EVENT_PAGE_SPECS)
        checks.extend((_knowledge_check(name, predicate), fmt_knowledge, "proved") for name, predicate in KNOWLEDGE_SPECS)
        return checks

    access_variants = (
        ("search-existence-first", "mutation checking search existence before permission reopens the room oracle", no_access_responses_are_uniform_across_room_existence),
        ("activity-existence-first", "mutation checking activity room existence before authority reopens the room oracle", no_access_responses_are_uniform_across_room_existence),
    )
    pagination_variants = (
        ("tasks-page-cap-removed", "mutation removing the task page cap overflows the signed bigint offset", accepted_event_pages_never_overflow_signed_bigint_offsets),
        ("approvals-page-cap-removed", "mutation removing the approval page cap overflows the signed bigint offset", accepted_event_pages_never_overflow_signed_bigint_offsets),
    )
    knowledge_variants = (
        ("author-cap-removed", "mutation removing the author length cap reaches the write path", overlong_knowledge_authors_stop_before_route_and_write),
        ("payload-author-trusted", "mutation trusting the payload author violates authenticated authorship", successful_knowledge_writes_use_current_user_and_complete_defaults),
        ("post-commit-refresh", "mutation restoring knowledge refresh adds a post-commit SELECT", successful_knowledge_writes_use_current_user_and_complete_defaults),
        ("xmtp-write-allowed", "mutation allowing XMTP knowledge writes commits encrypted-room bodies", encrypted_or_impersonating_knowledge_requests_never_write),
        ("precommit-defaults-removed", "mutation removing model defaults returns incomplete committed documents", successful_knowledge_writes_use_current_user_and_complete_defaults),
    )

    checks = []
    for mutation, invariant, predicate in access_variants:
        checks.append((_access_check(invariant, predicate, mutation), fmt_access, "counterexample"))
    for mutation, invariant, predicate in pagination_variants:
        checks.append((_event_page_check(invariant, predicate, mutation), fmt_event_page, "counterexample"))
    for mutation, invariant, predicate in knowledge_variants:
        checks.append((_knowledge_check(invariant, predicate, mutation), fmt_knowledge, "counterexample"))
    return checks
