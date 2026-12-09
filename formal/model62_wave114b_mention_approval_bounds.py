"""Model 62 — Wave 114B mention hot path and approval transport reuse.

Grounding: ``backend/app/chat/ws_handler.py::_check_mentions_and_forward``
returns before any database work when the plaintext has no ``@``.  Mentioned
agents are resolved exactly once, delivery validation precedes task creation,
and ambiguous or denied targets are skipped.  ``backend/app/approval/routes.py``
locks and rereads the room/permission row, rejects XMTP free text before the
service, and passes the already locked ``room.transport`` into
``backend/app/approval/service.py`` so the hot path does not reread it.  A
direct service call that omits transport still performs the legacy fallback
query, and XMTP broadcasts redact free text.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import re
from typing import Iterable

from modelcheck import bfs_check

MODEL = "wave114b-mention-approval-transport-hotpath-boundary"

MENTION_CASES = {
    "mention-no-at": ("plain status update", "Claude", False, False),
    "mention-at-no-match": ("@Nobody please look", "Claude", False, False),
    "mention-exact-one": ("@Claude please look", "Claude", False, False),
    "mention-ambiguous": ("@Claude please look", "Claude", True, False),
    "mention-boundary-suffix": ("@ClaudeX please look", "Claude", False, False),
    "mention-boundary-punctuation": ("@Claude, please look", "Claude", False, False),
    "mention-case-insensitive": ("@claude please look", "Claude", False, False),
    "mention-xmtp-denied": ("@Claude please look", "Claude", False, True),
}
APPROVAL_CASES = (
    "route-hub-postgres",
    "route-xmtp-postgres",
    "route-role-revoked",
    "service-direct-hub-no-transport",
    "service-direct-xmtp-no-transport",
    "service-direct-hub-with-transport",
    "service-cross-room-task",
    "service-invalid-metadata",
)
CASES = tuple(MENTION_CASES) + APPROVAL_CASES


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    active_name_queries: int = 0
    sql_queries: int = 0
    user_queries: int = 0
    task_count: int = 0
    delivery_validations: int = 0
    service_called: bool = False
    route_status: int = 200
    transport_passed: str = ""
    transport_queries: int = 0
    approval_inserted: bool = False
    commits: int = 0
    broadcast_free_text: bool = False
    system_includes_title: bool = False
    metadata_validated: bool = False
    task_lookups: int = 0
    events: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASES)


def _mention_matches(content: str, name: str, mutation: str) -> bool:
    haystack = content if mutation == "case-sensitive-mention" else content.lower()
    needle = name if mutation == "case-sensitive-mention" else name.lower()
    match = re.search("@" + re.escape(needle), haystack)
    if not match:
        return False
    tail = haystack[match.end():]
    if not tail:
        return True
    char = tail[0]
    if mutation == "ascii-suffix-boundary":
        return bool(re.match(r"[a-zA-Z0-9_-]", char))
    if mutation == "punctuation-not-boundary":
        return char not in ",.!?;:" and not bool(re.match(r"[a-zA-Z0-9_-]", char))
    return not bool(re.match(r"[a-zA-Z0-9_-]", char))


def _mention_result(case: str, mutation: str) -> dict:
    content, agent_name, ambiguous, denied = MENTION_CASES[case]
    events: list[str] = []
    active_queries = 0
    sql_queries = 0
    user_queries = 0
    tasks = 0
    validations = 0

    has_at = "@" in content
    if not has_at and mutation != "no-at-still-queries":
        events.append("return-before-active-agent-lookup-no-at")
        if mutation == "no-at-creates-task":
            tasks = 1
            events.append("mutation-no-at-creates-task")
        return {
            "terminal": True, "outcome": "no-mention", "active_name_queries": active_queries,
            "sql_queries": sql_queries, "user_queries": user_queries, "task_count": tasks,
            "events": tuple(events),
        }

    active_queries = 1
    sql_queries = 1
    events.append("query-active-agent-names")
    mentioned = _mention_matches(content, agent_name, mutation)
    if not mentioned:
        if mutation == "unmatched-creates-user-query":
            user_queries = 1
            sql_queries += 1
            events.append("mutation-unmatched-mention-user-query")
        events.append("no-mentioned-agent-return")
        return {
            "terminal": True, "outcome": "no-match", "active_name_queries": active_queries,
            "sql_queries": sql_queries, "user_queries": user_queries, "task_count": tasks,
            "events": tuple(events),
        }

    user_queries = 1
    sql_queries += 1
    events.append("query-mentioned-agent-user-row")
    if ambiguous and mutation != "ambiguous-first-match-wins":
        events.append("ambiguous-agent-match-skipped")
        return {
            "terminal": True, "outcome": "ambiguous", "active_name_queries": active_queries,
            "sql_queries": sql_queries, "user_queries": user_queries, "task_count": 0,
            "events": tuple(events),
        }
    if ambiguous:
        events.append("mutation-ambiguous-first-match-wins")

    if denied and mutation == "delivery-denial-still-creates":
        events.append("mutation-delivery-denial-still-creates-task")
    elif mutation == "skip-delivery-validation":
        events.append("mutation-delivery-validation-skipped")
    else:
        validations = 1
        events.append("validate-delivery-before-task")
        if denied:
            events.append("delivery-denied-skip-task")
            return {
                "terminal": True, "outcome": "delivery-denied", "active_name_queries": active_queries,
                "sql_queries": sql_queries, "user_queries": user_queries,
                "delivery_validations": validations, "task_count": 0,
                "events": tuple(events),
            }
    tasks = 1
    events.append("create-agent-task-after-validation")
    return {
        "terminal": True, "outcome": "forwarded", "active_name_queries": active_queries,
        "sql_queries": sql_queries, "user_queries": user_queries,
        "delivery_validations": validations, "task_count": tasks,
        "events": tuple(events),
    }


def _service_create(
    transport: str | None,
    events: list[str],
    mutation: str,
    *,
    invalid_metadata: bool = False,
    cross_room_task: bool = False,
) -> dict:
    service_called = True
    transport_queries = 0
    inserted = False
    commits = 0
    task_lookups = 0
    metadata_validated = False
    broadcast_free_text = False
    system_includes_title = False

    if mutation == "accept-invalid-task-before-validation":
        inserted = True
        events.append("mutation-insert-before-validation")
    if mutation != "accept-invalid-metadata":
        metadata_validated = True
        events.append("validate-approval-metadata")
    if invalid_metadata and mutation != "accept-invalid-metadata":
        events.append("reject-invalid-metadata-before-task-or-insert")
        return {
            "service_called": service_called, "transport_queries": transport_queries,
            "approval_inserted": False, "commits": 0, "metadata_validated": metadata_validated,
            "task_lookups": task_lookups, "events": events,
        }
    if cross_room_task or not invalid_metadata:
        task_lookups = 1 if cross_room_task else 0
        if cross_room_task:
            events.append("lookup-task-for-cross-room-check")
            if mutation != "accept-invalid-task-before-validation":
                events.append("reject-cross-room-task-before-insert")
                return {
                    "service_called": service_called, "transport_queries": transport_queries,
                    "approval_inserted": False, "commits": 0, "metadata_validated": metadata_validated,
                    "task_lookups": task_lookups, "events": events,
                }

    inserted = True
    events.append("insert-pending-approval")
    effective_transport = transport
    if effective_transport is None:
        if mutation == "service-no-fallback-query":
            events.append("mutation-transport-fallback-query-omitted")
            effective_transport = "hub"
        else:
            transport_queries += 1
            events.append("fallback-select-room-transport")
            effective_transport = "xmtp" if "xmtp" in "-".join(events) else effective_transport
    if mutation == "service-rereads-even-with-transport" and transport is not None:
        transport_queries += 1
        events.append("mutation-reread-room-transport-despite-argument")
    if effective_transport is None:
        effective_transport = "hub"
    commits = 1
    events.append("commit-approval")
    if effective_transport == "xmtp":
        broadcast_free_text = mutation == "xmtp-broadcasts-plaintext"
        system_includes_title = mutation == "xmtp-broadcasts-plaintext"
        events.append("broadcast-xmtp-redacted-approval" if not broadcast_free_text else "mutation-xmtp-broadcasts-free-text")
    else:
        broadcast_free_text = mutation != "hub-redacts-or-omits-title"
        system_includes_title = mutation != "hub-redacts-or-omits-title"
        events.append("broadcast-hub-approval-with-title" if broadcast_free_text else "mutation-hub-title-redacted")
    return {
        "service_called": service_called, "transport_passed": transport or "none",
        "transport_queries": transport_queries, "approval_inserted": inserted, "commits": commits,
        "broadcast_free_text": broadcast_free_text, "system_includes_title": system_includes_title,
        "metadata_validated": metadata_validated, "task_lookups": task_lookups, "events": events,
    }


def _approval_result(case: str, mutation: str) -> dict:
    events: list[str] = []
    if case.startswith("service-"):
        transport = {
            "service-direct-hub-no-transport": None,
            "service-direct-xmtp-no-transport": None,
            "service-direct-hub-with-transport": "hub",
            "service-cross-room-task": "hub",
            "service-invalid-metadata": "hub",
        }[case]
        if case == "service-direct-xmtp-no-transport":
            events.append("direct-service-xmtp-room-fixture")
        result = _service_create(
            transport, events, mutation,
            invalid_metadata=case == "service-invalid-metadata",
            cross_room_task=case == "service-cross-room-task",
        )
        if case == "service-direct-xmtp-no-transport" and mutation != "service-no-fallback-query":
            # The fixture's fallback query returns XMTP.  Mark it explicitly so
            # the redaction branch is independent of the insertion order above.
            if "fallback-select-room-transport" in result["events"]:
                result["broadcast_free_text"] = mutation == "xmtp-broadcasts-plaintext"
                result["system_includes_title"] = mutation == "xmtp-broadcasts-plaintext"
        result.update({"terminal": True, "outcome": "service-create", "events": tuple(result["events"])})
        return result

    events.append("initial-room-access-check")
    if mutation == "skip-route-lock":
        events.append("mutation-route-room-lock-skipped")
    else:
        events.append("lock-room-row-for-write")
    events.append("reread-room-populate-existing")
    if mutation == "skip-permission-reread":
        events.append("mutation-permission-reread-skipped")
    else:
        events.append("reread-permission-populate-existing")
    if mutation != "skip-permission-reread":
        events.append("revalidate-member-role")
    if case == "route-role-revoked":
        events.append("deny-revoked-member-before-service")
        return {
            "terminal": True, "outcome": "denied", "route_status": 403,
            "service_called": False, "events": tuple(events),
        }
    transport = "xmtp" if case == "route-xmtp-postgres" else "hub"
    if transport == "xmtp" and mutation != "xmtp-route-calls-service":
        events.append("reject-xmtp-body-not-on-hub-before-service")
        return {
            "terminal": True, "outcome": "body-not-on-hub", "route_status": 409,
            "service_called": False, "events": tuple(events),
        }

    passed = None if mutation == "omit-route-transport" else transport
    events.append(f"call-service-transport-{passed or 'none'}")
    result = _service_create(passed, events, mutation)
    result.update({"terminal": True, "outcome": "created", "route_status": 200, "events": tuple(result["events"])})
    return result


def steps(state: S, mutation: str) -> Iterable[tuple[str, S]]:
    if state.terminal:
        return
    result = _mention_result(state.case, mutation) if state.case in MENTION_CASES else _approval_result(state.case, mutation)
    yield "evaluate the Wave114B mention or approval boundary", replace(state, **result)


def fmt(s: S) -> str:
    return f"hotpath[{s.case}, out={s.outcome}, sql={s.sql_queries}/tq={s.transport_queries}, tasks={s.task_count}]"


def no_at_short_circuits_before_active_name_query(s: S) -> bool:
    return not s.terminal or s.case != "mention-no-at" or s.active_name_queries == 0


def no_at_does_no_sql_lookup_or_task_work(s: S) -> bool:
    return not s.terminal or s.case != "mention-no-at" or (
        s.sql_queries == 0 and s.user_queries == 0 and s.task_count == 0
    )


def unmatched_at_never_creates_user_lookup_or_task(s: S) -> bool:
    return not s.terminal or s.case != "mention-at-no-match" or (
        s.user_queries == 0 and s.task_count == 0
    )


def unique_mention_validates_delivery_then_creates_one_task(s: S) -> bool:
    if not s.terminal or s.case != "mention-exact-one":
        return True
    try:
        return (
            s.delivery_validations == 1 and s.task_count == 1
            and s.events.index("validate-delivery-before-task") < s.events.index("create-agent-task-after-validation")
        )
    except ValueError:
        return False


def ambiguous_mention_creates_no_task(s: S) -> bool:
    return not s.terminal or s.case != "mention-ambiguous" or s.task_count == 0


def ascii_suffix_is_not_a_mention_boundary(s: S) -> bool:
    return not s.terminal or s.case != "mention-boundary-suffix" or s.task_count == 0


def punctuation_is_a_mention_boundary(s: S) -> bool:
    return not s.terminal or s.case != "mention-boundary-punctuation" or s.task_count == 1


def mention_matching_is_case_insensitive(s: S) -> bool:
    return not s.terminal or s.case != "mention-case-insensitive" or s.task_count == 1


def denied_delivery_suppresses_task_creation(s: S) -> bool:
    return not s.terminal or s.case != "mention-xmtp-denied" or (
        s.delivery_validations == 1 and s.task_count == 0
    )


def route_lock_precedes_room_and_permission_rereads(s: S) -> bool:
    if not s.terminal or not s.case.startswith("route-"):
        return True
    try:
        lock = s.events.index("lock-room-row-for-write")
        room = s.events.index("reread-room-populate-existing")
        permission = s.events.index("reread-permission-populate-existing")
    except ValueError:
        return False
    return lock < room and lock < permission


def fresh_permission_is_revalidated_before_service(s: S) -> bool:
    if not s.terminal or s.case not in {"route-hub-postgres", "route-role-revoked"}:
        return True
    if "reread-permission-populate-existing" not in s.events or "revalidate-member-role" not in s.events:
        return False
    if s.case == "route-role-revoked":
        return not s.service_called and s.route_status == 403
    return s.events.index("revalidate-member-role") < next(i for i, e in enumerate(s.events) if e.startswith("call-service-transport-"))


def xmtp_route_rejects_before_service(s: S) -> bool:
    return not s.terminal or s.case != "route-xmtp-postgres" or (
        s.route_status == 409 and not s.service_called
    )


def route_passes_locked_transport_into_service(s: S) -> bool:
    return not s.terminal or s.case != "route-hub-postgres" or "call-service-transport-hub" in s.events


def supplied_transport_avoids_room_transport_reread(s: S) -> bool:
    return not s.terminal or s.case != "service-direct-hub-with-transport" or s.transport_queries == 0


def omitted_transport_preserves_one_fallback_query(s: S) -> bool:
    return not s.terminal or s.case not in {"service-direct-hub-no-transport", "service-direct-xmtp-no-transport"} or s.transport_queries == 1


def xmtp_broadcast_redacts_free_text_and_system_title(s: S) -> bool:
    return not s.terminal or s.case != "service-direct-xmtp-no-transport" or (
        not s.broadcast_free_text and not s.system_includes_title
    )


def hub_broadcast_keeps_title_and_system_context(s: S) -> bool:
    return not s.terminal or s.case != "service-direct-hub-with-transport" or (
        s.broadcast_free_text and s.system_includes_title
    )


def invalid_task_or_metadata_is_rejected_before_insert_and_commit(s: S) -> bool:
    return not s.terminal or s.case not in {"service-cross-room-task", "service-invalid-metadata"} or (
        not s.approval_inserted and s.commits == 0
    )


SPECS = (
    ("a message without @ short-circuits before the active-name query", no_at_short_circuits_before_active_name_query),
    ("a message without @ does no SQL lookup or task work", no_at_does_no_sql_lookup_or_task_work),
    ("an unmatched @ never creates a user lookup or task", unmatched_at_never_creates_user_lookup_or_task),
    ("a unique mention validates delivery then creates one task", unique_mention_validates_delivery_then_creates_one_task),
    ("an ambiguous mention creates no task", ambiguous_mention_creates_no_task),
    ("an ASCII suffix is not a mention boundary", ascii_suffix_is_not_a_mention_boundary),
    ("punctuation is a mention boundary", punctuation_is_a_mention_boundary),
    ("mention matching is case-insensitive", mention_matching_is_case_insensitive),
    ("denied delivery suppresses task creation", denied_delivery_suppresses_task_creation),
    ("the route lock precedes room and permission rereads", route_lock_precedes_room_and_permission_rereads),
    ("fresh permission is revalidated before service", fresh_permission_is_revalidated_before_service),
    ("the XMTP route rejects before service", xmtp_route_rejects_before_service),
    ("the route passes the locked transport into service", route_passes_locked_transport_into_service),
    ("a supplied transport avoids a room-transport reread", supplied_transport_avoids_room_transport_reread),
    ("an omitted transport preserves exactly one fallback query", omitted_transport_preserves_one_fallback_query),
    ("XMTP broadcast redacts free text and the system title", xmtp_broadcast_redacts_free_text_and_system_title),
    ("Hub broadcast keeps title and system context", hub_broadcast_keeps_title_and_system_context),
    ("invalid task or metadata is rejected before insert and commit", invalid_task_or_metadata_is_rejected_before_insert_and_commit),
)


def _check(name, pred, mutation="none"):
    return bfs_check(
        model=MODEL if mutation == "none" else f"{MODEL}/{mutation}",
        invariant=name,
        initial=INITIAL,
        successors=lambda s: steps(s, mutation),
        holds=pred,
    )


def run_checks(*, mutate: bool = False):
    if not mutate:
        return [(_check(n, p), fmt, "proved") for n, p in SPECS]
    variants = (
        ("no-at-still-queries", "mutation querying active agents for plain text reintroduces the hot-path SQL cost", no_at_short_circuits_before_active_name_query),
        ("no-at-creates-task", "mutation creating work without a mention violates zero-task forwarding", no_at_does_no_sql_lookup_or_task_work),
        ("unmatched-creates-user-query", "mutation resolving an unmatched mention wastes the forwarding hot path", unmatched_at_never_creates_user_lookup_or_task),
        ("skip-delivery-validation", "mutation skipping delivery validation can forward into a revoked or encrypted room", unique_mention_validates_delivery_then_creates_one_task),
        ("ambiguous-first-match-wins", "mutation choosing one ambiguous agent forwards to the wrong recipient", ambiguous_mention_creates_no_task),
        ("ascii-suffix-boundary", "mutation treating an ASCII suffix as a boundary creates a false mention", ascii_suffix_is_not_a_mention_boundary),
        ("punctuation-not-boundary", "mutation rejecting punctuation boundaries drops a real mention", punctuation_is_a_mention_boundary),
        ("case-sensitive-mention", "mutation making mentions case-sensitive drops lowercase user text", mention_matching_is_case_insensitive),
        ("delivery-denial-still-creates", "mutation ignoring delivery denial creates forbidden cross-room work", denied_delivery_suppresses_task_creation),
        ("skip-route-lock", "mutation skipping the route room lock reopens stale-permission races", route_lock_precedes_room_and_permission_rereads),
        ("skip-permission-reread", "mutation skipping the fresh permission read trusts revoked membership", fresh_permission_is_revalidated_before_service),
        ("xmtp-route-calls-service", "mutation calling the service for XMTP free text crosses the Hub plaintext boundary", xmtp_route_rejects_before_service),
        ("omit-route-transport", "mutation omitting the locked transport abandons the route reuse boundary", route_passes_locked_transport_into_service),
        ("service-rereads-even-with-transport", "mutation rereading transport despite the argument restores the hot-path query", supplied_transport_avoids_room_transport_reread),
        ("service-no-fallback-query", "mutation removing the direct-call fallback guesses the room transport", omitted_transport_preserves_one_fallback_query),
        ("xmtp-broadcasts-plaintext", "mutation broadcasting XMTP free text leaks encrypted-room content", xmtp_broadcast_redacts_free_text_and_system_title),
        ("hub-redacts-or-omits-title", "mutation redacting Hub approval titles removes legitimate context", hub_broadcast_keeps_title_and_system_context),
        ("accept-invalid-task-before-validation", "mutation inserting before validation admits cross-room or malformed approval metadata", invalid_task_or_metadata_is_rejected_before_insert_and_commit),
    )
    return [(_check(inv, pred, mutation), fmt, "counterexample") for mutation, inv, pred in variants]
