"""Model 56 — Wave 109B backend task, dialogue, proxy, and delivery boundaries.

Grounding in Wave 109B (PR #343) on origin/main:

- ``backend/app/a2a/routes.py::_get_accessible_task`` maps a missing task, an
  orphan task, a missing room, and ``PermissionDenied`` to the same generic
  ``403 {"detail": "No access to task room"}``.  Authorized XMTP reads remain
  metadata-only.
- ``backend/app/a2a/task_service.py::TaskService.link_approval`` validates the
  exact string type and the two writable statuses before the conditional
  UPDATE, and the UPDATE itself is limited to active task states.
- ``backend/app/a2a/dialogue_rpc.py`` and ``dialogue_loop.py`` pass room IDs
  through ``_bounded_text(..., MAX_DIALOGUE_ROOM_ID_CHARS=36)`` before room
  permission lookups or room INSERTs.
- ``backend/app/auth/rate_limit_proxy.py`` canonicalizes valid IP literals and
  maps malformed or overlong forwarding hops to a bounded stable ``xff:<hex>``
  bucket.  A trusted proxy chain is walked right-to-left.
- ``backend/app/chat/delivery_service.py::_lock_task_row`` uses PostgreSQL
  ``SELECT ... FOR UPDATE`` while SQLite keeps the historical self-update
  fence.  Offer/control/expiry/finish paths reacquire the parent row before
  their protected delivery or result transitions.

Finite scope: database rows, IP parser internals, and FastAPI serialization are
represented by equality labels and critical-section ordering events.  The point
of this model is response indistinguishability, validation-before-write order,
bounded key shape, and lock-before-work ordering; it is not a SQL type checker
or a network packet model.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

TASK_MODEL = "wave109b-a2a-task-access-oracle-closure-and-xmtp-redaction"
APPROVAL_MODEL = "wave109b-a2a-link-approval-exact-status-gate"
DIALOGUE_MODEL = "wave109b-dialogue-room-id-36-pre-sql-boundary"
PROXY_MODEL = "wave109b-rate-limit-proxy-canonical-bounded-bucket-key"
DELIVERY_MODEL = "wave109b-delivery-postgres-row-lock-no-dead-update-boundary"

TASK_GENERIC_DENIAL = "No access to task room"

# ── Machine 1: task detail/events existence-oracle closure ────────────────

# case -> (endpoint, task exists, room exists, role, transport)
TASK_CASES = {
    "detail-missing-task": ("detail", False, False, "none", "hub"),
    "detail-orphan-task": ("detail", True, False, "none", "hub"),
    "detail-missing-room": ("detail", True, False, "viewer", "hub"),
    "detail-foreign-room": ("detail", True, True, "none", "hub"),
    "detail-viewer-hub": ("detail", True, True, "viewer", "hub"),
    "detail-viewer-xmtp": ("detail", True, True, "viewer", "xmtp"),
    "events-missing-task": ("events", False, False, "none", "hub"),
    "events-orphan-task": ("events", True, False, "none", "hub"),
    "events-foreign-room": ("events", True, True, "none", "hub"),
    "events-viewer-hub": ("events", True, True, "viewer", "hub"),
    "events-viewer-xmtp": ("events", True, True, "viewer", "xmtp"),
}

TaskMutation = Literal[
    "none",
    "missing-task-404",
    "foreign-distinct-detail",
    "events-before-access",
    "xmtp-unredacted",
]


@dataclass(frozen=True)
class TaskAccessState:
    case: str
    terminal: bool = False
    status: int = 0
    detail: str = ""
    permission_checked: bool = False
    access_granted: bool = False
    task_returned: bool = False
    events_returned: bool = False
    query_exposed: bool = False
    result_exposed: bool = False
    payload_exposed: bool = False
    task_redacted: bool = False
    events_redacted: bool = False
    events: tuple[str, ...] = ()


TASK_INITIAL = tuple(TaskAccessState(case) for case in TASK_CASES)


def _task_finish(state: TaskAccessState, **updates) -> TaskAccessState:
    return replace(state, terminal=True, **updates)


def task_access_steps(state: TaskAccessState, mutation: TaskMutation) -> Iterable[tuple[str, TaskAccessState]]:
    if state.terminal:
        return
    endpoint, task_exists, room_exists, role, transport = TASK_CASES[state.case]
    events = ["read-task-row"] if task_exists else ["task-row-missing"]

    if not task_exists or not room_exists:
        if mutation == "missing-task-404":
            yield "mutation: expose a missing or orphan task room as a distinct 404", _task_finish(
                state,
                status=404,
                detail="task-room-existence-oracle",
                events=tuple(events + ["mutation-missing-room-404"]),
            )
            return
        yield "deny missing orphan and roomless tasks through the same generic 403", _task_finish(
            state,
            status=403,
            detail=TASK_GENERIC_DENIAL,
            events=tuple(events + ["generic-no-access-to-task-room"]),
        )
        return

    events.append("room-row-resolved")
    if role == "none":
        if mutation == "events-before-access" and endpoint == "events":
            yield "mutation: read task events before the viewer permission check", _task_finish(
                state,
                status=200,
                detail="task-events",
                events_returned=True,
                payload_exposed=True,
                events=tuple(events + ["mutation-events-before-permission", "return-event-payloads"]),
            )
            return
        detail = "room-exists-but-foreign" if mutation == "foreign-distinct-detail" else TASK_GENERIC_DENIAL
        yield "deny a foreign task room after permission failure without task or event data", _task_finish(
            state,
            status=403,
            detail=detail,
            permission_checked=True,
            events=tuple(events + ["require-viewer-role", "permission-denied-generic-no-access"]),
        )
        return

    events.extend(["require-viewer-role", "permission-established"])
    if endpoint == "detail":
        xmtp = transport == "xmtp"
        unredacted = xmtp and mutation == "xmtp-unredacted"
        yield "return task detail with XMTP plaintext fields redacted", _task_finish(
            state,
            status=200,
            detail="task-detail",
            permission_checked=True,
            access_granted=True,
            task_returned=True,
            query_exposed=unredacted,
            result_exposed=unredacted,
            task_redacted=xmtp and not unredacted,
            events=tuple(events + (["mutation-xmtp-task-unredacted"] if unredacted else ["redact-xmtp-task-query-result"] if xmtp else ["return-hub-task-detail"])),
        )
        return

    xmtp = transport == "xmtp"
    unredacted = xmtp and mutation == "xmtp-unredacted"
    yield "return task events with XMTP event payloads redacted", _task_finish(
        state,
        status=200,
        detail="task-events",
        permission_checked=True,
        access_granted=True,
        events_returned=True,
        payload_exposed=unredacted,
        events_redacted=xmtp and not unredacted,
        events=tuple(events + (["mutation-xmtp-events-unredacted"] if unredacted else ["redact-xmtp-event-payloads"] if xmtp else ["return-hub-task-events"])),
    )


def detail_missing_orphan_and_foreign_task_rooms_are_indistinguishable(state: TaskAccessState) -> bool:
    if not state.terminal or state.case not in {"detail-missing-task", "detail-orphan-task", "detail-missing-room", "detail-foreign-room"}:
        return True
    return state.status == 403 and state.detail == TASK_GENERIC_DENIAL and not state.task_returned


def events_missing_orphan_and_foreign_task_rooms_are_indistinguishable(state: TaskAccessState) -> bool:
    if not state.terminal or state.case not in {"events-missing-task", "events-orphan-task", "events-foreign-room"}:
        return True
    return state.status == 403 and state.detail == TASK_GENERIC_DENIAL and not state.events_returned


def denied_task_reads_return_no_task_events_or_plaintext_fields(state: TaskAccessState) -> bool:
    if not state.terminal or state.status != 403:
        return True
    return (
        not state.task_returned
        and not state.events_returned
        and not state.query_exposed
        and not state.result_exposed
        and not state.payload_exposed
    )


def xmtp_task_detail_is_metadata_only_after_access(state: TaskAccessState) -> bool:
    if not state.terminal or state.case != "detail-viewer-xmtp":
        return True
    return (
        state.status == 200
        and state.permission_checked
        and state.task_returned
        and state.task_redacted
        and not state.query_exposed
        and not state.result_exposed
    )


def xmtp_task_event_history_is_metadata_only_after_access(state: TaskAccessState) -> bool:
    if not state.terminal or state.case != "events-viewer-xmtp":
        return True
    return (
        state.status == 200
        and state.permission_checked
        and state.events_returned
        and state.events_redacted
        and not state.payload_exposed
    )


def authorized_hub_task_reads_remain_functional_positive_control(state: TaskAccessState) -> bool:
    if not state.terminal or state.case not in {"detail-viewer-hub", "events-viewer-hub"}:
        return True
    if state.case == "detail-viewer-hub":
        return state.status == 200 and state.task_returned and state.permission_checked
    return state.status == 200 and state.events_returned and state.permission_checked


def fmt_task_access(state: TaskAccessState) -> str:
    return f"task[{state.case}, status={state.status}, detail={state.detail or '-'}, task={state.task_returned}, events={state.events_returned}]"


# ── Machine 2: exact status gate for approval-linked tasks ────────────────

# case -> (stored status, candidate kind)
APPROVAL_CASES = {
    "submitted-input-required": ("submitted", "input_required"),
    "working-input-required": ("working", "input_required"),
    "input-required-working": ("input_required", "working"),
    "submitted-completed-string": ("submitted", "completed"),
    "submitted-empty-string": ("submitted", "empty"),
    "submitted-none": ("submitted", "none"),
    "submitted-int": ("submitted", "int"),
    "submitted-bool": ("submitted", "bool"),
    "completed-input-required": ("completed", "input_required"),
    "failed-working": ("failed", "working"),
}

ApprovalMutation = Literal[
    "none",
    "accept-any-string",
    "accept-nonstring",
    "write-before-validation",
    "terminal-filter-removed",
]

ACTIVE_STORED_STATUSES = {"submitted", "working", "input_required"}
WRITABLE_LINK_STATUSES = {"input_required", "working"}


@dataclass(frozen=True)
class ApprovalLinkState:
    case: str
    terminal: bool = False
    rejected: bool = False
    wrote: bool = False
    validation_passed: bool = False
    validation_completed: bool = False
    approval_linked: bool = False
    event_appended: bool = False
    final_status: str = ""
    events: tuple[str, ...] = ()


APPROVAL_INITIAL = tuple(ApprovalLinkState(case) for case in APPROVAL_CASES)


def _candidate_valid(kind: str, mutation: ApprovalMutation) -> bool:
    if kind in WRITABLE_LINK_STATUSES:
        return True
    if mutation == "accept-any-string" and kind in {"completed", "empty"}:
        return True
    if mutation == "accept-nonstring" and kind in {"none", "int", "bool"}:
        return True
    return False


def approval_link_steps(state: ApprovalLinkState, mutation: ApprovalMutation) -> Iterable[tuple[str, ApprovalLinkState]]:
    if state.terminal:
        return
    stored, candidate = APPROVAL_CASES[state.case]
    valid = _candidate_valid(candidate, mutation)

    if mutation == "write-before-validation" and not valid:
        yield "mutation: write the approval link before rejecting the invalid candidate status", replace(
            state,
            terminal=True,
            rejected=True,
            wrote=True,
            validation_completed=True,
            approval_linked=True,
            event_appended=True,
            final_status=candidate if candidate in WRITABLE_LINK_STATUSES or candidate == "completed" else "invalid",
            events=("mutation-update-before-validation", "validate-exact-string-status", "reject-invalid-status"),
        )
        return

    if not valid:
        yield "reject a nonexact or nonwritable approval-linked status before any UPDATE", replace(
            state,
            terminal=True,
            rejected=True,
            validation_completed=True,
            final_status=stored,
            events=("validate-exact-string-status", "reject-invalid-status-before-update"),
        )
        return

    active_write = stored in ACTIVE_STORED_STATUSES or mutation == "terminal-filter-removed"
    if not active_write:
        yield "the conditional UPDATE matches no terminal task row and leaves it unchanged", replace(
            state,
            terminal=True,
            validation_passed=True,
            validation_completed=True,
            final_status=stored,
            events=("validate-exact-string-status", "conditional-update-rowcount-zero", "no-approval-event"),
        )
        return

    yield "write approval_id and the validated status in one conditional active-state UPDATE", replace(
        state,
        terminal=True,
        validation_passed=True,
        validation_completed=True,
        wrote=True,
        approval_linked=True,
        event_appended=True,
        final_status=candidate,
        events=("validate-exact-string-status", "conditional-update-active-row", "append-approval-linked-event"),
    )


def invalid_approval_link_statuses_fail_closed_before_any_write(state: ApprovalLinkState) -> bool:
    if not state.terminal:
        return True
    invalid_cases = {"submitted-completed-string", "submitted-empty-string", "submitted-none", "submitted-int", "submitted-bool"}
    if state.case not in invalid_cases:
        return True
    return state.rejected and not state.wrote and not state.approval_linked and not state.event_appended


def only_exact_input_required_or_working_strings_can_be_written(state: ApprovalLinkState) -> bool:
    if not state.terminal or not state.wrote:
        return True
    return APPROVAL_CASES[state.case][1] in WRITABLE_LINK_STATUSES


def active_task_approval_link_is_conditional_and_audited(state: ApprovalLinkState) -> bool:
    active_cases = {"submitted-input-required", "working-input-required", "input-required-working"}
    if not state.terminal or state.case not in active_cases:
        return True
    return (
        state.wrote
        and state.approval_linked
        and state.event_appended
        and state.final_status == APPROVAL_CASES[state.case][1]
        and "conditional-update-active-row" in state.events
    )


def terminal_tasks_never_gain_approval_links_or_resurrect(state: ApprovalLinkState) -> bool:
    if not state.terminal or state.case not in {"completed-input-required", "failed-working"}:
        return True
    stored = APPROVAL_CASES[state.case][0]
    return not state.wrote and not state.approval_linked and not state.event_appended and state.final_status == stored


def approval_status_validation_precedes_update_and_audit_events(state: ApprovalLinkState) -> bool:
    if not state.validation_completed:
        return True
    if "mutation-update-before-validation" in state.events:
        return False
    if "conditional-update-active-row" in state.events:
        return state.events.index("validate-exact-string-status") < state.events.index("conditional-update-active-row")
    return "reject-invalid-status-before-update" in state.events or "conditional-update-rowcount-zero" in state.events


def fmt_approval_link(state: ApprovalLinkState) -> str:
    return f"approval[{state.case}, final={state.final_status or '-'}, wrote={state.wrote}, rejected={state.rejected}]"


# ── Machine 3: 36-character dialogue room ID boundary before SQL ──────────

# case -> (RPC surface, input kind)
DIALOGUE_CASES = {
    f"{surface}-{kind}": (surface, kind)
    for surface in ("create", "run")
    for kind in ("len35", "len36", "len37", "nonstring", "blank")
}

DialogueMutation = Literal[
    "none",
    "ceiling-128",
    "truncate-instead-of-reject",
    "sql-before-validation",
]


@dataclass(frozen=True)
class DialogueRoomState:
    case: str
    terminal: bool = False
    rejected: bool = False
    validation_passed: bool = False
    sql_touched: bool = False
    room_inserted: bool = False
    permission_queried: bool = False
    accepted_length: int = 0
    events: tuple[str, ...] = ()


DIALOGUE_INITIAL = tuple(DialogueRoomState(case) for case in DIALOGUE_CASES)


def dialogue_room_steps(state: DialogueRoomState, mutation: DialogueMutation) -> Iterable[tuple[str, DialogueRoomState]]:
    if state.terminal:
        return
    surface, kind = DIALOGUE_CASES[state.case]
    length = {"len35": 35, "len36": 36, "len37": 37, "nonstring": -1, "blank": 0}[kind]
    too_long = length == 37 and mutation not in {"ceiling-128", "truncate-instead-of-reject"}
    invalid_type = kind == "nonstring"

    if (too_long or invalid_type) and mutation == "sql-before-validation":
        yield "mutation: touch the room table before bounded_text rejects the room id", replace(
            state,
            terminal=True,
            rejected=True,
            sql_touched=True,
            permission_queried=True,
            events=("mutation-sql-before-validation", "validate-room-id", "reject-before-write"),
        )
        return

    if too_long or invalid_type:
        yield "reject an overlong or nonstring room id inside bounded_text before SQL", replace(
            state,
            terminal=True,
            rejected=True,
            events=("validate-room-id-max-36", "reject-before-sql"),
        )
        return

    if kind == "blank":
        yield "reject an empty room id as a required-field error after bounded validation", replace(
            state,
            terminal=True,
            rejected=True,
            validation_passed=True,
            events=("validate-room-id-max-36", "reject-room-id-required-before-sql"),
        )
        return

    accepted = 37 if length == 37 else length
    events = ["validate-room-id-max-36", "permission-or-room-lookup"]
    if mutation == "truncate-instead-of-reject" and length == 37:
        accepted = 36
        events.append("mutation-truncate-room-id")
    if surface == "create":
        events.append("insert-room-and-owner-permission")
    else:
        events.append("require-existing-room-role")
    yield "accept only a bounded nonempty room id into the permission or insert path", replace(
        state,
        terminal=True,
        validation_passed=True,
        sql_touched=True,
        permission_queried=True,
        room_inserted=surface == "create",
        accepted_length=accepted,
        events=tuple(events),
    )


def overlong_or_nonstring_dialogue_room_ids_are_rejected_before_sql(state: DialogueRoomState) -> bool:
    risky = {"create-len37", "run-len37", "create-nonstring", "run-nonstring"}
    if not state.terminal or state.case not in risky:
        return True
    return state.rejected and not state.sql_touched and not state.room_inserted and not state.permission_queried


def dialogue_room_id_36_is_the_inclusive_boundary_and_blank_is_required_error(state: DialogueRoomState) -> bool:
    if not state.terminal:
        return True
    if state.case in {"create-len36", "run-len36"}:
        return state.validation_passed and state.accepted_length == 36 and state.sql_touched
    if state.case in {"create-blank", "run-blank"}:
        return state.rejected and not state.sql_touched
    return True


def dialogue_create_and_run_enforce_the_same_pre_sql_room_id_boundary(state: DialogueRoomState) -> bool:
    if not state.terminal:
        return True
    surface, kind = DIALOGUE_CASES[state.case]
    if kind in {"len37", "nonstring"}:
        return state.rejected and not state.sql_touched
    if kind in {"len35", "len36"}:
        return state.validation_passed and state.sql_touched
    return True


def rejected_dialogue_room_ids_never_insert_room_rows(state: DialogueRoomState) -> bool:
    if not state.terminal or not state.rejected:
        return True
    return not state.room_inserted and "insert-room-and-owner-permission" not in state.events


def fmt_dialogue_room(state: DialogueRoomState) -> str:
    return f"dialogue[{state.case}, len={state.accepted_length}, sql={state.sql_touched}, rejected={state.rejected}]"


# ── Machine 4: canonical bounded rate-limit bucket keys ───────────────────

# case -> (direct host, direct host trusted, forwarded hops, expected class)
PROXY_CASES = {
    "direct-untrusted-xff": ("203.0.113.9", False, ("1.1.1.1",), "direct"),
    "trusted-rightmost-untrusted": ("10.1.0.2", True, ("198.51.100.7", "10.2.0.2", "203.0.113.8"), "rightmost-untrusted"),
    "trusted-all-proxy-origin": ("10.1.0.2", True, ("10.4.0.2", "10.2.0.2", "10.3.0.2"), "all-trusted-origin"),
    "malformed-long-xff": ("10.1.0.2", True, ("not-an-ip-and-much-too-long",), "malformed"),
    "ipv6-canonical": ("2001:0DB8:0000:0000:0000:0000:0000:0001", False, (), "ipv6"),
    "empty-xff-fallback": ("10.1.0.2", True, (), "direct"),
}

ProxyMutation = Literal[
    "none",
    "leftmost-xff",
    "unbounded-malformed-key",
    "trust-all-direct-peers",
]


@dataclass(frozen=True)
class ProxyKeyState:
    case: str
    terminal: bool = False
    key: str = ""
    key_kind: str = ""
    used_forwarded: bool = False
    trusted_walk: bool = False
    canonicalized: bool = False
    digest_bounded: bool = False
    events: tuple[str, ...] = ()


PROXY_INITIAL = tuple(ProxyKeyState(case) for case in PROXY_CASES)


def _canon_ip(label: str) -> str:
    return {
        "2001:0DB8:0000:0000:0000:0000:0000:0001": "2001:db8::1",
        "203.0.113.9": "203.0.113.9",
        "203.0.113.8": "203.0.113.8",
        "198.51.100.7": "198.51.100.7",
        "10.1.0.2": "10.1.0.2",
        "10.2.0.2": "10.2.0.2",
        "10.3.0.2": "10.3.0.2",
        "10.4.0.2": "10.4.0.2",
        "1.1.1.1": "1.1.1.1",
    }.get(label, "")


_CANONICAL_IP_VALUES = {
    "2001:db8::1",
    "203.0.113.8",
    "203.0.113.9",
    "198.51.100.7",
    "10.1.0.2",
    "10.2.0.2",
    "10.3.0.2",
    "10.4.0.2",
    "1.1.1.1",
}

def _is_trusted_hop(label: str) -> bool:
    return label.startswith("10.")


def proxy_key_steps(state: ProxyKeyState, mutation: ProxyMutation) -> Iterable[tuple[str, ProxyKeyState]]:
    if state.terminal:
        return
    direct, direct_trusted, hops, expected = PROXY_CASES[state.case]
    trusted = direct_trusted or mutation == "trust-all-direct-peers"
    use_forwarded = bool(hops) and trusted

    if not use_forwarded:
        key = _canon_ip(direct)
        yield "ignore X-Forwarded-For unless the direct peer is trusted and canonicalize the direct host", replace(
            state,
            terminal=True,
            key=key,
            key_kind="ip",
            canonicalized=True,
            events=("direct-peer-not-trusted-or-no-usable-xff", "canonicalize-direct-ip"),
        )
        return

    events = ["direct-peer-trusted", "walk-xff-right-to-left"]
    if mutation == "leftmost-xff":
        chosen = hops[0]
        events.append("mutation-leftmost-xff")
    else:
        chosen = ""
        for hop in reversed(hops):
            if not _is_trusted_hop(hop):
                chosen = hop
                events.append("choose-rightmost-untrusted-hop")
                break
        if not chosen:
            chosen = hops[0]
            events.append("all-hops-trusted-choose-leftmost-origin")
    canonical = _canon_ip(chosen)
    malformed = not canonical
    if malformed and mutation == "unbounded-malformed-key":
        yield "mutation: use the raw malformed forwarding hop as an unbounded bucket key", replace(
            state,
            terminal=True,
            key=chosen,
            key_kind="raw",
            used_forwarded=True,
            trusted_walk=True,
            events=tuple(events + ["mutation-raw-unbounded-key"]),
        )
        return
    key = f"xff:{abs(hash(chosen)) & 0xffffffff:08x}" if malformed else canonical
    yield "canonicalize valid hops and hash malformed hops into a bounded stable xff bucket", replace(
        state,
        terminal=True,
        key=key,
        key_kind="digest" if malformed else "ip",
        used_forwarded=True,
        trusted_walk=True,
        canonicalized=not malformed,
        digest_bounded=malformed,
        events=tuple(events + ["canonicalize-or-sha256-bounded-key"]),
    )


def valid_ip_rate_limit_keys_are_canonical_and_bounded(state: ProxyKeyState) -> bool:
    if not state.terminal or state.key_kind != "ip":
        return True
    return state.key in set(_CANONICAL_IP_VALUES) and len(state.key) <= 45 and state.canonicalized


def malformed_forwarding_hops_use_digest_shaped_bounded_stable_keys(state: ProxyKeyState) -> bool:
    if not state.terminal or state.case != "malformed-long-xff":
        return True
    return state.key_kind == "digest" and state.key.startswith("xff:") and len(state.key) <= 64 and state.digest_bounded


def untrusted_direct_peers_ignore_x_forwarded_for(state: ProxyKeyState) -> bool:
    if not state.terminal or state.case != "direct-untrusted-xff":
        return True
    return not state.used_forwarded and state.key == "203.0.113.9"


def trusted_proxy_chains_choose_rightmost_untrusted_or_all_trusted_origin(state: ProxyKeyState) -> bool:
    if not state.terminal:
        return True
    if state.case == "trusted-rightmost-untrusted":
        return state.key == "203.0.113.8" and "choose-rightmost-untrusted-hop" in state.events
    if state.case == "trusted-all-proxy-origin":
        return state.key == "10.4.0.2" and "all-hops-trusted-choose-leftmost-origin" in state.events
    return True


def empty_forwarded_headers_fall_back_to_the_direct_peer_key(state: ProxyKeyState) -> bool:
    if not state.terminal or state.case != "empty-xff-fallback":
        return True
    return state.key == "10.1.0.2" and not state.used_forwarded


def fmt_proxy_key(state: ProxyKeyState) -> str:
    return f"proxy[{state.case}, key={state.key or '-'}, kind={state.key_kind or '-'}]"


# ── Machine 5: delivery parent-row lock before protected work ─────────────

# case -> (dialect, operation, task exists)
DELIVERY_CASES = {
    f"{dialect}-{op}-{'exists' if exists else 'missing'}": (dialect, op, exists)
    for dialect in ("postgres", "sqlite")
    for op in ("offer", "control", "expire", "finish")
    for exists in (True, False)
}

DeliveryMutation = Literal[
    "none",
    "postgres-dead-update",
    "work-before-lock",
    "missing-row-continues",
    "sqlite-fence-removed",
]


@dataclass(frozen=True)
class DeliveryLockState:
    case: str
    terminal: bool = False
    lock_method: str = ""
    denied: bool = False
    protected_work: bool = False
    result_persisted: bool = False
    dead_update_used: bool = False
    lock_acquired: bool = False
    events: tuple[str, ...] = ()


DELIVERY_INITIAL = tuple(DeliveryLockState(case) for case in DELIVERY_CASES)


def delivery_lock_steps(state: DeliveryLockState, mutation: DeliveryMutation) -> Iterable[tuple[str, DeliveryLockState]]:
    if state.terminal:
        return
    dialect, op, exists = DELIVERY_CASES[state.case]

    if mutation == "work-before-lock":
        yield "mutation: perform the protected delivery transition before parent task locking", replace(
            state,
            terminal=True,
            protected_work=True,
            result_persisted=op == "finish",
            events=("mutation-protected-work-before-lock", "select-for-update-task-row" if dialect == "postgres" else "sqlite-self-update-fence"),
        )
        return

    if dialect == "postgres" and mutation == "postgres-dead-update":
        method = "dead-update"
        events = ["mutation-dead-tuple-self-assignment-update"]
    elif dialect == "sqlite" and mutation == "sqlite-fence-removed":
        method = "none"
        events = ["mutation-sqlite-fence-removed"]
    elif dialect == "postgres":
        method = "select-for-update"
        events = ["select-for-update-task-row"]
    else:
        method = "sqlite-self-update-fence"
        events = ["sqlite-self-update-fence"]

    lock_acquired = method in {"select-for-update", "sqlite-self-update-fence"}
    if not exists:
        if mutation == "missing-row-continues":
            yield "mutation: continue protected delivery work after the parent task row disappears", replace(
                state,
                terminal=True,
                lock_method=method,
                lock_acquired=lock_acquired,
                protected_work=True,
                result_persisted=op == "finish",
                dead_update_used=method == "dead-update",
                events=tuple(events + ["mutation-missing-row-continues", "protected-delivery-transition"]),
            )
            return
        yield "a missing parent task row denies or skips the operation before protected work", replace(
            state,
            terminal=True,
            lock_method=method,
            lock_acquired=lock_acquired,
            denied=True,
            dead_update_used=method == "dead-update",
            events=tuple(events + ["parent-task-row-missing", "deny-before-protected-work"]),
        )
        return

    yield "perform the operation only after the parent task row lock or dialect fence", replace(
        state,
        terminal=True,
        lock_method=method,
        lock_acquired=lock_acquired,
        protected_work=True,
        result_persisted=op == "finish",
        dead_update_used=method == "dead-update",
        events=tuple(events + ["parent-task-row-lock-held", "protected-delivery-transition"] + (["persist-result-message"] if op == "finish" else [])),
    )


def postgres_delivery_lock_uses_select_for_update_without_dead_tuple_writes(state: DeliveryLockState) -> bool:
    if not state.terminal or DELIVERY_CASES[state.case][0] != "postgres":
        return True
    return state.lock_method == "select-for-update" and not state.dead_update_used and "select-for-update-task-row" in state.events


def sqlite_delivery_paths_keep_the_historical_self_update_fence(state: DeliveryLockState) -> bool:
    if not state.terminal or DELIVERY_CASES[state.case][0] != "sqlite":
        return True
    return state.lock_method == "sqlite-self-update-fence" and "sqlite-self-update-fence" in state.events


def protected_delivery_work_never_precedes_parent_task_locking(state: DeliveryLockState) -> bool:
    if not state.terminal or not state.protected_work:
        return True
    if "mutation-protected-work-before-lock" in state.events:
        return False
    lock_events = ("select-for-update-task-row", "sqlite-self-update-fence")
    try:
        work = state.events.index("protected-delivery-transition")
    except ValueError:
        return True
    return any(event in state.events[:work] for event in lock_events) and "parent-task-row-lock-held" in state.events[:work]


def missing_parent_task_rows_deny_before_delivery_or_result_work(state: DeliveryLockState) -> bool:
    if not state.terminal or not state.case.endswith("-missing"):
        return True
    return state.denied and not state.protected_work and not state.result_persisted


def offer_control_expire_and_finish_share_the_same_parent_lock_boundary(state: DeliveryLockState) -> bool:
    if not state.terminal:
        return True
    op = DELIVERY_CASES[state.case][1]
    if op not in {"offer", "control", "expire", "finish"}:
        return True
    if state.case.endswith("-missing"):
        return state.denied
    return state.protected_work and state.lock_method in {"select-for-update", "sqlite-self-update-fence"}


def fmt_delivery_lock(state: DeliveryLockState) -> str:
    return f"delivery[{state.case}, method={state.lock_method or '-'}, work={state.protected_work}, denied={state.denied}]"


# ── Check wiring ───────────────────────────────────────────────────────────

def _check(model: str, invariant: str, initial, successors, predicate, mutation: str = "none"):
    return bfs_check(
        model=model if mutation == "none" else f"{model}/{mutation}",
        invariant=invariant,
        initial=initial,
        successors=lambda state: successors(state, mutation),
        holds=predicate,
    )


TASK_SPECS = (
    ("detail missing orphan and foreign task rooms are response indistinguishable", detail_missing_orphan_and_foreign_task_rooms_are_indistinguishable),
    ("event missing orphan and foreign task rooms are response indistinguishable", events_missing_orphan_and_foreign_task_rooms_are_indistinguishable),
    ("denied task reads return no task events or plaintext fields", denied_task_reads_return_no_task_events_or_plaintext_fields),
    ("XMTP task detail is metadata only after access", xmtp_task_detail_is_metadata_only_after_access),
    ("XMTP task event history is metadata only after access", xmtp_task_event_history_is_metadata_only_after_access),
    ("authorized hub task reads remain functional positive control", authorized_hub_task_reads_remain_functional_positive_control),
)

APPROVAL_SPECS = (
    ("invalid approval link statuses fail closed before any write", invalid_approval_link_statuses_fail_closed_before_any_write),
    ("only exact input_required or working strings can be written", only_exact_input_required_or_working_strings_can_be_written),
    ("active task approval link is conditional and audited", active_task_approval_link_is_conditional_and_audited),
    ("terminal tasks never gain approval links or resurrect", terminal_tasks_never_gain_approval_links_or_resurrect),
    ("approval status validation precedes update and audit events", approval_status_validation_precedes_update_and_audit_events),
)

DIALOGUE_SPECS = (
    ("overlong or nonstring dialogue room ids are rejected before SQL", overlong_or_nonstring_dialogue_room_ids_are_rejected_before_sql),
    ("dialogue room id 36 is inclusive boundary and blank is required error", dialogue_room_id_36_is_the_inclusive_boundary_and_blank_is_required_error),
    ("dialogue create and run enforce the same pre-SQL room id boundary", dialogue_create_and_run_enforce_the_same_pre_sql_room_id_boundary),
    ("rejected dialogue room ids never insert room rows", rejected_dialogue_room_ids_never_insert_room_rows),
)

PROXY_SPECS = (
    ("valid IP rate limit keys are canonical and bounded", valid_ip_rate_limit_keys_are_canonical_and_bounded),
    ("malformed forwarding hops use digest shaped bounded stable keys", malformed_forwarding_hops_use_digest_shaped_bounded_stable_keys),
    ("untrusted direct peers ignore X-Forwarded-For", untrusted_direct_peers_ignore_x_forwarded_for),
    ("trusted proxy chains choose rightmost untrusted or all trusted origin", trusted_proxy_chains_choose_rightmost_untrusted_or_all_trusted_origin),
    ("empty forwarded headers fall back to the direct peer key", empty_forwarded_headers_fall_back_to_the_direct_peer_key),
)

DELIVERY_SPECS = (
    ("PostgreSQL delivery lock uses SELECT FOR UPDATE without dead tuple writes", postgres_delivery_lock_uses_select_for_update_without_dead_tuple_writes),
    ("SQLite delivery paths keep the historical self update fence", sqlite_delivery_paths_keep_the_historical_self_update_fence),
    ("protected delivery work never precedes parent task locking", protected_delivery_work_never_precedes_parent_task_locking),
    ("missing parent task rows deny before delivery or result work", missing_parent_task_rows_deny_before_delivery_or_result_work),
    ("offer control expire and finish share the same parent lock boundary", offer_control_expire_and_finish_share_the_same_parent_lock_boundary),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [
            (_check(TASK_MODEL, name, TASK_INITIAL, task_access_steps, predicate), fmt_task_access, "proved")
            for name, predicate in TASK_SPECS
        ]
        checks.extend(
            (_check(APPROVAL_MODEL, name, APPROVAL_INITIAL, approval_link_steps, predicate), fmt_approval_link, "proved")
            for name, predicate in APPROVAL_SPECS
        )
        checks.extend(
            (_check(DIALOGUE_MODEL, name, DIALOGUE_INITIAL, dialogue_room_steps, predicate), fmt_dialogue_room, "proved")
            for name, predicate in DIALOGUE_SPECS
        )
        checks.extend(
            (_check(PROXY_MODEL, name, PROXY_INITIAL, proxy_key_steps, predicate), fmt_proxy_key, "proved")
            for name, predicate in PROXY_SPECS
        )
        checks.extend(
            (_check(DELIVERY_MODEL, name, DELIVERY_INITIAL, delivery_lock_steps, predicate), fmt_delivery_lock, "proved")
            for name, predicate in DELIVERY_SPECS
        )
        return checks

    checks = []
    task_variants = (
        ("missing-task-404", "mutation exposing missing task rooms as 404 reopens the task existence oracle", detail_missing_orphan_and_foreign_task_rooms_are_indistinguishable),
        ("foreign-distinct-detail", "mutation giving foreign rooms a distinct detail reopens the room existence oracle", detail_missing_orphan_and_foreign_task_rooms_are_indistinguishable),
        ("events-before-access", "mutation reading events before access leaks event payloads", events_missing_orphan_and_foreign_task_rooms_are_indistinguishable),
        ("xmtp-unredacted", "mutation returning unredacted XMTP task detail leaks query and result", xmtp_task_detail_is_metadata_only_after_access),
    )
    checks.extend(
        (_check(TASK_MODEL, invariant, TASK_INITIAL, task_access_steps, predicate, mutation), fmt_task_access, "counterexample")
        for mutation, invariant, predicate in task_variants
    )
    approval_variants = (
        ("accept-any-string", "mutation accepting arbitrary strings writes an invalid approval status", invalid_approval_link_statuses_fail_closed_before_any_write),
        ("accept-nonstring", "mutation accepting nonstrings weakens the exact type gate", invalid_approval_link_statuses_fail_closed_before_any_write),
        ("write-before-validation", "mutation writing before validation reverses the safety ordering", approval_status_validation_precedes_update_and_audit_events),
        ("terminal-filter-removed", "mutation removing the active-state filter resurrects terminal tasks", terminal_tasks_never_gain_approval_links_or_resurrect),
    )
    checks.extend(
        (_check(APPROVAL_MODEL, invariant, APPROVAL_INITIAL, approval_link_steps, predicate, mutation), fmt_approval_link, "counterexample")
        for mutation, invariant, predicate in approval_variants
    )
    dialogue_variants = (
        ("ceiling-128", "mutation restoring a 128 character ceiling admits overlong room ids", overlong_or_nonstring_dialogue_room_ids_are_rejected_before_sql),
        ("truncate-instead-of-reject", "mutation truncating room ids collides distinct rooms instead of rejecting input", dialogue_create_and_run_enforce_the_same_pre_sql_room_id_boundary),
        ("sql-before-validation", "mutation touching SQL before validation reverses the boundary", overlong_or_nonstring_dialogue_room_ids_are_rejected_before_sql),
    )
    checks.extend(
        (_check(DIALOGUE_MODEL, invariant, DIALOGUE_INITIAL, dialogue_room_steps, predicate, mutation), fmt_dialogue_room, "counterexample")
        for mutation, invariant, predicate in dialogue_variants
    )
    proxy_variants = (
        ("leftmost-xff", "mutation trusting the leftmost forwarded hop allows client spoofing", trusted_proxy_chains_choose_rightmost_untrusted_or_all_trusted_origin),
        ("unbounded-malformed-key", "mutation using raw malformed forwarding text creates an unbounded bucket key", malformed_forwarding_hops_use_digest_shaped_bounded_stable_keys),
        ("trust-all-direct-peers", "mutation trusting every direct peer allows XFF spoofing", untrusted_direct_peers_ignore_x_forwarded_for),
    )
    checks.extend(
        (_check(PROXY_MODEL, invariant, PROXY_INITIAL, proxy_key_steps, predicate, mutation), fmt_proxy_key, "counterexample")
        for mutation, invariant, predicate in proxy_variants
    )
    delivery_variants = (
        ("postgres-dead-update", "mutation replacing PostgreSQL row lock with dead tuple self update reopens write amplification", postgres_delivery_lock_uses_select_for_update_without_dead_tuple_writes),
        ("work-before-lock", "mutation performing delivery work before locking reverses the critical section", protected_delivery_work_never_precedes_parent_task_locking),
        ("missing-row-continues", "mutation continuing after a missing parent row writes orphaned delivery work", missing_parent_task_rows_deny_before_delivery_or_result_work),
        ("sqlite-fence-removed", "mutation removing the SQLite fence leaves the dialect without serialization", sqlite_delivery_paths_keep_the_historical_self_update_fence),
    )
    checks.extend(
        (_check(DELIVERY_MODEL, invariant, DELIVERY_INITIAL, delivery_lock_steps, predicate, mutation), fmt_delivery_lock, "counterexample")
        for mutation, invariant, predicate in delivery_variants
    )
    return checks
