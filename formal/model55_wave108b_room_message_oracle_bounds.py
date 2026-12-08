"""Model 55 — Wave 108B room-detail and message-history oracle boundaries.

Grounding in Wave 108B (PR #339) on origin/main:

- ``backend/app/api/rooms.py`` makes ``GET /api/v1/rooms/{room}`` return the
  same generic 403 for a missing room and for an existing room the caller may
  not access.  A pending join approval remains a distinct structured 403 only
  for that applicant, while an inactive room is a 404 only after permission is
  established.
- ``backend/app/chat/routes.py`` resolves ``GET /rooms/{room}/messages`` through
  the same no-access denial for missing rooms, then calls ``require_role``.
  The current ``require_role``/``ensure_room_role`` implementation itself fails
  closed for inactive rooms, so the later inactive-room 404 branch in
  ``chat/routes.py`` is unreachable in the real control flow; this model follows
  the real behavior rather than the apparent intent.
- ``backend/app/main.py`` renders ``PermissionDenied`` as status 403 with the
  exception text as the response detail.

Finite scope: responses are reduced to status/detail tuples and security-relevant
ordering events.  FastAPI serialization, pagination arithmetic, and database row
content are outside this finite model.  The pending-approval applicant is modeled
as a caller who already knows the room because they submitted an application;
that applicant is not an outsider oracle.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

MODEL = "wave108b-room-detail-message-history-oracle-closure-boundary"

Mutation = Literal[
    "none",
    "detail-missing-404",
    "messages-missing-404",
    "permission-after-cursor",
    "pending-flattened",
    "inactive-treated-as-foreign",
    "xmtp-before-permission",
]

GENERIC_DETAIL_DENIAL = "你还没有这个房间的访问权限"
GENERIC_MESSAGES_DENIAL = "No access to this room"

# case -> (endpoint, room exists, active, role, pending approval, transport,
#          invalid after cursor)
CASES = {
    "detail-missing-outsider": ("detail", False, False, "none", False, "hub", False),
    "detail-active-foreign": ("detail", True, True, "none", False, "hub", False),
    "detail-inactive-foreign": ("detail", True, False, "none", False, "hub", False),
    "detail-inactive-member": ("detail", True, False, "member", False, "hub", False),
    "detail-inactive-pending-applicant": ("detail", True, False, "none", True, "hub", False),
    "detail-pending-applicant": ("detail", True, True, "none", True, "hub", False),
    "detail-active-viewer": ("detail", True, True, "viewer", False, "hub", False),
    "detail-active-member": ("detail", True, True, "member", False, "hub", False),
    "messages-missing-outsider": ("messages", False, False, "none", False, "hub", False),
    "messages-active-foreign": ("messages", True, True, "none", False, "hub", True),
    "messages-inactive-foreign": ("messages", True, False, "none", False, "hub", True),
    "messages-inactive-member": ("messages", True, False, "member", False, "hub", False),
    "messages-active-viewer-invalid-after": ("messages", True, True, "viewer", False, "hub", True),
    "messages-active-viewer-valid": ("messages", True, True, "viewer", False, "hub", False),
    "messages-xmtp-viewer": ("messages", True, True, "viewer", False, "xmtp", False),
    "messages-xmtp-foreign-invalid-after": ("messages", True, True, "none", False, "xmtp", True),
}


@dataclass(frozen=True)
class RouteState:
    case: str
    terminal: bool = False
    status: int = 0
    detail: str = ""
    pending_structured: bool = False
    permission_checked: bool = False
    metadata_returned: bool = False
    cursor_validated: bool = False
    messages_read: bool = False
    xmtp_short_circuit: bool = False
    events: tuple[str, ...] = ()


INITIAL = tuple(RouteState(case) for case in CASES)


def _finish(state: RouteState, **updates) -> RouteState:
    return replace(state, terminal=True, **updates)


def _detail_steps(state: RouteState, mutation: Mutation, exists: bool, active: bool, role: str, pending: bool) -> Iterable[tuple[str, RouteState]]:
    if not exists:
        if mutation == "detail-missing-404":
            yield "mutation: expose whether the room row exists before applying the outsider denial", _finish(
                state,
                status=404,
                detail="room-exists-oracle",
                events=("resolve-room", "oracle-404"),
            )
            return
        yield "deny the missing room with the same generic 403 as a foreign room", _finish(
            state,
            status=403,
            detail=GENERIC_DETAIL_DENIAL,
            events=("resolve-room", "generic-no-access"),
        )
        return

    events = ["resolve-room", "load-permission"]
    if not active:
        if role == "none":
            yield "deny an inactive foreign room with the generic 403 before any pending-application lookup", _finish(
                state,
                status=403,
                detail=GENERIC_DETAIL_DENIAL,
                permission_checked=True,
                events=tuple(events + ["inactive-without-permission-generic-no-access"]),
            )
            return
        if mutation == "inactive-treated-as-foreign":
            yield "mutation: hide the authorized inactive-room state behind the outsider denial", _finish(
                state,
                status=403,
                detail=GENERIC_DETAIL_DENIAL,
                permission_checked=True,
                events=tuple(events + ["mutation-inactive-foreign"]),
            )
            return
        yield "only after permission is established, report the inactive room as closed", _finish(
            state,
            status=404,
            detail="房间不存在或已关闭",
            permission_checked=True,
            events=tuple(events + ["permission-established", "inactive-room-404"]),
        )
        return

    if role == "none":
        if pending:
            if mutation == "pending-flattened":
                yield "mutation: flatten the applicant's structured pending-approval response into the foreign-room denial", _finish(
                    state,
                    status=403,
                    detail=GENERIC_DETAIL_DENIAL,
                    permission_checked=True,
                    events=tuple(events + ["pending-query", "mutation-pending-flattened"]),
                )
                return
            yield "keep the applicant's pending approval as a structured 403 without returning room metadata", _finish(
                state,
                status=403,
                detail="pending_approval",
                pending_structured=True,
                permission_checked=True,
                events=tuple(events + ["pending-query", "structured-pending-approval"]),
            )
            return
        yield "deny the existing foreign room with the same generic 403 as a missing room", _finish(
            state,
            status=403,
            detail=GENERIC_DETAIL_DENIAL,
            permission_checked=True,
            events=tuple(events + ["generic-no-access"]),
        )
        return

    yield "return room metadata only to an established viewer member or owner", _finish(
        state,
        status=200,
        detail="room-metadata",
        permission_checked=True,
        metadata_returned=True,
        events=tuple(events + ["permission-established", "return-room-metadata"]),
    )


def _messages_steps(state: RouteState, mutation: Mutation, exists: bool, active: bool, role: str, transport: str, invalid_after: bool) -> Iterable[tuple[str, RouteState]]:
    if not exists:
        if mutation == "messages-missing-404":
            yield "mutation: expose a missing message-history room as a 404 before the shared denial", _finish(
                state,
                status=404,
                detail="room-exists-oracle",
                events=("resolve-room", "oracle-404"),
            )
            return
        yield "route the missing message-history room through the shared PermissionDenied boundary", _finish(
            state,
            status=403,
            detail=GENERIC_MESSAGES_DENIAL,
            events=("resolve-room", "permission-denied-no-access"),
        )
        return

    events = ["resolve-room"]
    if mutation == "xmtp-before-permission" and transport == "xmtp" and role == "none":
        yield "mutation: return the XMTP empty page before checking viewer permission", _finish(
            state,
            status=200,
            detail="empty-xmtp-page",
            xmtp_short_circuit=True,
            events=tuple(events + ["mutation-xmtp-before-permission", "return-empty-page"]),
        )
        return
    if mutation == "permission-after-cursor" and invalid_after and role == "none":
        yield "mutation: validate the user-controlled cursor before checking viewer permission", _finish(
            state,
            status=400,
            detail="Invalid after timestamp",
            cursor_validated=True,
            events=tuple(events + ["mutation-cursor-before-permission", "reject-invalid-cursor"]),
        )
        return

    events.append("require-viewer-role")
    if role == "none":
        yield "deny the foreign message-history room before cursor validation, transport behavior, or message reads", _finish(
            state,
            status=403,
            detail=GENERIC_MESSAGES_DENIAL,
            permission_checked=True,
            events=tuple(events + ["permission-denied-no-access"]),
        )
        return

    if not active:
        yield "deny the inactive message-history room inside require_role before transport cursor or message-read behavior", _finish(
            state,
            status=403,
            detail=GENERIC_MESSAGES_DENIAL,
            permission_checked=True,
            events=tuple(events + ["require-role-inactive-denial"]),
        )
        return

    events.append("permission-established")
    if transport == "xmtp":
        yield "return the XMTP empty history page only after viewer permission", _finish(
            state,
            status=200,
            detail="empty-xmtp-page",
            permission_checked=True,
            xmtp_short_circuit=True,
            events=tuple(events + ["xmtp-empty-page-no-hub-read"]),
        )
        return
    if invalid_after:
        yield "validate the cursor only after viewer permission and transport handling", _finish(
            state,
            status=400,
            detail="Invalid after timestamp",
            permission_checked=True,
            cursor_validated=True,
            events=tuple(events + ["validate-cursor", "reject-invalid-cursor"]),
        )
        return
    yield "read the bounded message history only after permission and cursor validation", _finish(
        state,
        status=200,
        detail="message-history",
        permission_checked=True,
        cursor_validated=True,
        messages_read=True,
        events=tuple(events + ["validate-cursor", "read-message-history"]),
    )


def route_steps(state: RouteState, mutation: Mutation) -> Iterable[tuple[str, RouteState]]:
    if state.terminal:
        return
    endpoint, exists, active, role, pending, transport, invalid_after = CASES[state.case]
    if endpoint == "detail":
        yield from _detail_steps(state, mutation, exists, active, role, pending)
    else:
        yield from _messages_steps(state, mutation, exists, active, role, transport, invalid_after)


def room_detail_missing_and_foreign_are_response_indistinguishable(state: RouteState) -> bool:
    if not state.terminal or state.case not in {"detail-missing-outsider", "detail-active-foreign", "detail-inactive-foreign"}:
        return True
    return state.status == 403 and state.detail == GENERIC_DETAIL_DENIAL and not state.metadata_returned


def message_history_missing_and_foreign_are_response_indistinguishable(state: RouteState) -> bool:
    if not state.terminal or state.case not in {"messages-missing-outsider", "messages-active-foreign", "messages-inactive-foreign", "messages-xmtp-foreign-invalid-after"}:
        return True
    return state.status == 403 and state.detail == GENERIC_MESSAGES_DENIAL and not state.messages_read


def denied_room_and_message_reads_never_touch_metadata_cursors_or_messages(state: RouteState) -> bool:
    if not state.terminal or state.status != 403:
        return True
    if state.pending_structured:
        return not state.metadata_returned and not state.cursor_validated and not state.messages_read
    return not state.metadata_returned and not state.cursor_validated and not state.messages_read and not state.xmtp_short_circuit


def inactive_detail_404_is_post_permission_and_inactive_messages_fail_closed(state: RouteState) -> bool:
    if not state.terminal:
        return True
    if state.case == "detail-inactive-member":
        return state.status == 404 and state.permission_checked and "permission-established" in state.events
    if state.case == "messages-inactive-member":
        return (
            state.status == 403
            and state.detail == GENERIC_MESSAGES_DENIAL
            and state.permission_checked
            and "require-role-inactive-denial" in state.events
            and not state.xmtp_short_circuit
            and not state.cursor_validated
            and not state.messages_read
        )
    if state.case in {"detail-inactive-foreign", "detail-inactive-pending-applicant"}:
        return (
            state.status == 403
            and state.detail == GENERIC_DETAIL_DENIAL
            and not state.pending_structured
            and not state.metadata_returned
        )
    return True


def pending_join_detail_is_structured_without_metadata_or_success(state: RouteState) -> bool:
    if not state.terminal or state.case != "detail-pending-applicant":
        return True
    return state.status == 403 and state.pending_structured and state.detail == "pending_approval" and not state.metadata_returned


def xmtp_pages_and_cursor_validation_are_reached_only_after_viewer_authorization(state: RouteState) -> bool:
    if not state.terminal or CASES[state.case][0] != "messages":
        return True
    if state.xmtp_short_circuit or state.cursor_validated or state.messages_read:
        return state.permission_checked and "require-viewer-role" in state.events and state.events.index("require-viewer-role") < len(state.events)
    if state.case in {"messages-xmtp-viewer", "messages-active-viewer-invalid-after", "messages-active-viewer-valid"}:
        return state.permission_checked
    return True


def fmt_route(state: RouteState) -> str:
    return f"route[{state.case}, status={state.status}, detail={state.detail or '-'}, meta={state.metadata_returned}, read={state.messages_read}]"


def _check(invariant: str, predicate, mutation: Mutation = "none"):
    return bfs_check(
        model=MODEL if mutation == "none" else f"{MODEL}/{mutation}",
        invariant=invariant,
        initial=INITIAL,
        successors=lambda state: route_steps(state, mutation),
        holds=predicate,
    )


SPECS = (
    ("room detail missing and foreign responses are indistinguishable", room_detail_missing_and_foreign_are_response_indistinguishable),
    ("message history missing and foreign responses are indistinguishable", message_history_missing_and_foreign_are_response_indistinguishable),
    ("denied room and message reads never touch metadata cursors or messages", denied_room_and_message_reads_never_touch_metadata_cursors_or_messages),
    ("inactive detail 404 is post-permission while inactive messages fail closed", inactive_detail_404_is_post_permission_and_inactive_messages_fail_closed),
    ("pending join detail is structured without metadata or success", pending_join_detail_is_structured_without_metadata_or_success),
    ("XMTP pages and cursor validation are reached only after viewer authorization", xmtp_pages_and_cursor_validation_are_reached_only_after_viewer_authorization),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        return [(_check(name, predicate), fmt_route, "proved") for name, predicate in SPECS]

    variants = (
        ("detail-missing-404", "mutation exposing missing room details as 404 reopens the room existence oracle", room_detail_missing_and_foreign_are_response_indistinguishable),
        ("messages-missing-404", "mutation exposing missing message rooms as 404 reopens the history existence oracle", message_history_missing_and_foreign_are_response_indistinguishable),
        ("permission-after-cursor", "mutation validating cursors before permission gives foreign callers a distinct response", message_history_missing_and_foreign_are_response_indistinguishable),
        ("pending-flattened", "mutation flattening pending approval removes the explicit applicant feedback boundary", pending_join_detail_is_structured_without_metadata_or_success),
        ("inactive-treated-as-foreign", "mutation treating authorized inactive rooms as foreign denials breaks the post-permission closed-room boundary", inactive_detail_404_is_post_permission_and_inactive_messages_fail_closed),
        ("xmtp-before-permission", "mutation returning XMTP empty pages before permission leaks endpoint behavior to outsiders", xmtp_pages_and_cursor_validation_are_reached_only_after_viewer_authorization),
    )
    return [(_check(invariant, predicate, mutation), fmt_route, "counterexample") for mutation, invariant, predicate in variants]
