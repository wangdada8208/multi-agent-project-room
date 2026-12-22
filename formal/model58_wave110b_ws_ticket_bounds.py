"""Model 58 — Wave 110B WebSocket ticket lifecycle boundaries.

Grounding in Wave 110B on origin/main:

- ``issue_ws_ticket`` in ``backend/app/core/security.py`` registers the human
  session before writing a server-held, single-use ticket payload.  Production
  fails closed when the shared ticket store is unavailable.
- ``consume_ws_ticket`` uses Redis ``GETDEL`` (or the serialized development
  memory fallback) so consumption is atomic.  Empty/overlong inputs are rejected
  before lookup, malformed or non-finite timestamps fail closed, ticket and
  session expiry fail closed, and revoke-before/session revocation checks are
  part of validation.
- ``MAPR_AUTH_WS_TICKET_TTL_SECONDS`` is constrained to 1..60 seconds in
  ``backend/app/config.py``.

Finite scope: wall-clock time is collapsed to small integers and ticket bytes to
one opaque capability.  The two-consumer interleaving is modeled exactly: a
consumer atomically removes the server-held payload before validating it.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

TICKET_MODEL = "wave110b-ws-ticket-single-use-failclosed-revocation-boundary"

TicketMutation = Literal[
    "none",
    "return-before-write",
    "ttl-over-60",
    "reuse-ticket",
    "accept-malformed",
    "ignore-ticket-expiry",
    "ignore-session-expiry",
    "ignore-revoke-before",
    "drop-keep-exception",
    "issue-despite-store-down",
    "consume-invalid-input",
]

NOW = 50
TICKET_TTL = 45

TICKET_CASES = (
    "valid-race",
    "malformed-payload",
    "nonfinite-payload",
    "expired-ticket",
    "expired-session",
    "revoked-old",
    "revoked-keep",
    "production-store-down",
    "bad-input",
)


@dataclass(frozen=True)
class TicketPayload:
    sub: str
    typ: str
    sid: str
    iat: int | None
    exp: int | None
    session_exp: int | None


@dataclass(frozen=True)
class TicketState:
    case: str
    phase: str = "issue"
    terminal: bool = False
    store: TicketPayload | None = None
    ticket_returned: bool = False
    issued_ttl: int | None = None
    pc_c1: str = "waiting"
    pc_c2: str = "waiting"
    results: tuple[tuple[str, bool], ...] = ()
    upgrades: tuple[str, ...] = ()
    revoke_cutoff: int | None = None
    keep_sid: str = ""
    events: tuple[str, ...] = ()


def _initial(case: str) -> TicketState:
    if case == "revoked-old":
        return TicketState(case, revoke_cutoff=30, keep_sid="snew")
    if case == "revoked-keep":
        return TicketState(case, revoke_cutoff=30, keep_sid="sold")
    return TicketState(case)


TICKET_INITIAL = tuple(_initial(case) for case in TICKET_CASES)


def _payload_for_case(case: str, ttl: int) -> TicketPayload:
    if case == "malformed-payload":
        return TicketPayload("user", "agent", "sold", 10, NOW + ttl, 100)
    if case == "nonfinite-payload":
        return TicketPayload("user", "human", "sold", None, NOW + ttl, 100)
    if case == "expired-ticket":
        return TicketPayload("user", "human", "sold", 10, NOW - 1, 100)
    if case == "expired-session":
        return TicketPayload("user", "human", "sold", 10, NOW + ttl, NOW - 1)
    return TicketPayload("user", "human", "sold", 10, NOW + ttl, 100)


def _valid_payload(payload: TicketPayload | None, state: TicketState, mutation: TicketMutation) -> bool:
    if payload is None:
        return False
    if mutation != "accept-malformed":
        if not payload.sub or payload.typ != "human" or not payload.sid:
            return False
        if payload.iat is None or payload.exp is None or payload.session_exp is None:
            return False
    if mutation != "ignore-ticket-expiry" and (payload.exp is not None and payload.exp <= NOW):
        return False
    if mutation != "ignore-session-expiry" and (payload.session_exp is not None and payload.session_exp <= NOW):
        return False
    if state.revoke_cutoff is not None and mutation != "ignore-revoke-before":
        exact_keep = payload.sid == state.keep_sid and mutation != "drop-keep-exception"
        if not exact_keep and payload.iat is not None and payload.iat <= state.revoke_cutoff:
            return False
    return True


def _with_pc(state: TicketState, consumer: str, pc: str, **updates) -> TicketState:
    if consumer == "c1":
        return replace(state, pc_c1=pc, **updates)
    return replace(state, pc_c2=pc, **updates)


def _pc(state: TicketState, consumer: str) -> str:
    return state.pc_c1 if consumer == "c1" else state.pc_c2


def ticket_steps(state: TicketState, mutation: TicketMutation) -> Iterable[tuple[str, TicketState]]:
    if state.terminal:
        return

    if state.phase == "issue":
        if state.case == "production-store-down":
            if mutation == "issue-despite-store-down":
                yield "mutation: production shared-store outage still returns a ticket", replace(
                    state,
                    phase="ready",
                    ticket_returned=True,
                    events=("mutation-store-down-ticket-returned",),
                )
            else:
                yield "production shared-store outage closes issuance without returning a ticket", replace(
                    state,
                    phase="ready",
                    ticket_returned=False,
                    events=("ticket-store-unavailable", "return-503-no-ticket"),
                )
            return

        ttl = 3600 if mutation == "ttl-over-60" else TICKET_TTL
        payload = _payload_for_case(state.case, ttl)
        if mutation == "return-before-write":
            yield "mutation: return the ticket capability before the server-held payload is written", replace(
                state,
                phase="ready",
                ticket_returned=True,
                issued_ttl=ttl,
                events=("mutation-return-ticket",),
            )
            return
        yield "write the bounded server-held ticket payload before returning its capability", replace(
            state,
            phase="ready",
            store=payload,
            ticket_returned=True,
            issued_ttl=ttl,
            events=("ticket-payload-write", "ticket-return"),
        )
        return

    made_progress = False
    for consumer in ("c1", "c2"):
        if _pc(state, consumer) != "waiting":
            continue
        made_progress = True
        invalid_input = state.case == "bad-input"
        if invalid_input and mutation != "consume-invalid-input":
            yield f"{consumer} rejects an empty or overlong ticket before store lookup", _with_pc(
                state,
                consumer,
                "done",
                results=state.results + ((consumer, False),),
                events=state.events + (f"reject-input-before-store:{consumer}",),
            )
            continue

        removed = state.store
        next_store = state.store if mutation == "reuse-ticket" else None
        valid = _valid_payload(removed, state, mutation)
        events = state.events + (f"atomic-getdel:{consumer}",)
        if mutation == "reuse-ticket":
            events += (f"mutation-reuse-ticket:{consumer}",)
        events += (f"validate-{'accept' if valid else 'reject'}:{consumer}",)
        upgrades = state.upgrades
        if valid:
            events += (f"websocket-upgrade:{consumer}",)
            upgrades += (consumer,)
        yield f"{consumer} atomically consumes then validates the ticket payload", _with_pc(
            state,
            consumer,
            "done",
            store=next_store,
            results=state.results + ((consumer, valid),),
            upgrades=upgrades,
            events=events,
        )

    if not made_progress and state.pc_c1 == state.pc_c2 == "done":
        yield "both ticket consumers have settled", replace(state, terminal=True)


def issued_ticket_payload_is_durable_before_capability_return(state: TicketState) -> bool:
    if not state.terminal or not state.ticket_returned or state.case == "production-store-down":
        return True
    return "ticket-payload-write" in state.events and "ticket-return" in state.events and state.events.index("ticket-payload-write") < state.events.index("ticket-return")


def issued_ticket_ttl_is_positive_and_within_the_sixty_second_ceiling(state: TicketState) -> bool:
    if not state.terminal or not state.ticket_returned or state.case == "production-store-down":
        return True
    return state.issued_ttl is not None and 1 <= state.issued_ttl <= 60


def racing_consumers_can_succeed_at_most_once(state: TicketState) -> bool:
    if not state.terminal or state.case != "valid-race":
        return True
    return sum(1 for _consumer, ok in state.results if ok) <= 1


def malformed_or_nonfinite_ticket_payloads_fail_closed(state: TicketState) -> bool:
    if not state.terminal or state.case not in {"malformed-payload", "nonfinite-payload"}:
        return True
    return not state.upgrades and all(not ok for _consumer, ok in state.results)


def expired_ticket_payloads_fail_closed(state: TicketState) -> bool:
    if not state.terminal or state.case != "expired-ticket":
        return True
    return not state.upgrades and all(not ok for _consumer, ok in state.results)


def expired_session_payloads_fail_closed_even_when_ticket_expiry_is_live(state: TicketState) -> bool:
    if not state.terminal or state.case != "expired-session":
        return True
    return not state.upgrades and all(not ok for _consumer, ok in state.results)


def tickets_issued_before_revoke_before_fail_closed(state: TicketState) -> bool:
    if not state.terminal or state.case != "revoked-old":
        return True
    return not state.upgrades and all(not ok for _consumer, ok in state.results)


def exact_keep_sid_ticket_survives_revoke_before_once(state: TicketState) -> bool:
    if not state.terminal or state.case != "revoked-keep":
        return True
    return sum(1 for _consumer, ok in state.results if ok) == 1 and len(state.upgrades) == 1


def production_shared_store_outage_never_returns_a_ticket(state: TicketState) -> bool:
    if not state.terminal or state.case != "production-store-down":
        return True
    return not state.ticket_returned and "return-503-no-ticket" in state.events


def invalid_ticket_input_never_consumes_or_upgrades_a_stored_payload(state: TicketState) -> bool:
    if not state.terminal or state.case != "bad-input":
        return True
    return state.store is not None and not state.upgrades and all(not ok for _consumer, ok in state.results)


def fmt_ticket(state: TicketState) -> str:
    return f"ticket[{state.case}, returned={state.ticket_returned}, store={'present' if state.store else 'empty'}, results={state.results}]"


def _check(invariant: str, predicate, mutation: TicketMutation = "none"):
    return bfs_check(
        model=TICKET_MODEL if mutation == "none" else f"{TICKET_MODEL}/{mutation}",
        invariant=invariant,
        initial=TICKET_INITIAL,
        successors=lambda state: ticket_steps(state, mutation),
        holds=predicate,
    )


SPECS = (
    ("issued ticket payload is durable before capability return", issued_ticket_payload_is_durable_before_capability_return),
    ("issued ticket ttl is positive and within the sixty second ceiling", issued_ticket_ttl_is_positive_and_within_the_sixty_second_ceiling),
    ("racing consumers can succeed at most once", racing_consumers_can_succeed_at_most_once),
    ("malformed or nonfinite ticket payloads fail closed", malformed_or_nonfinite_ticket_payloads_fail_closed),
    ("expired ticket payloads fail closed", expired_ticket_payloads_fail_closed),
    ("expired session payloads fail closed even when ticket expiry is live", expired_session_payloads_fail_closed_even_when_ticket_expiry_is_live),
    ("tickets issued before revoke before fail closed", tickets_issued_before_revoke_before_fail_closed),
    ("exact keep sid ticket survives revoke before once", exact_keep_sid_ticket_survives_revoke_before_once),
    ("production shared store outage never returns a ticket", production_shared_store_outage_never_returns_a_ticket),
    ("invalid ticket input never consumes or upgrades a stored payload", invalid_ticket_input_never_consumes_or_upgrades_a_stored_payload),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        return [(_check(name, predicate), fmt_ticket, "proved") for name, predicate in SPECS]

    variants = (
        ("return-before-write", "mutation returning before the ticket write creates an undurable capability", issued_ticket_payload_is_durable_before_capability_return),
        ("ttl-over-60", "mutation exceeding the ticket TTL ceiling widens the replay window", issued_ticket_ttl_is_positive_and_within_the_sixty_second_ceiling),
        ("reuse-ticket", "mutation leaving a consumed ticket in the store permits replay", racing_consumers_can_succeed_at_most_once),
        ("accept-malformed", "mutation accepting malformed ticket payloads bypasses fail-closed validation", malformed_or_nonfinite_ticket_payloads_fail_closed),
        ("ignore-ticket-expiry", "mutation ignoring ticket expiry revives dead credentials", expired_ticket_payloads_fail_closed),
        ("ignore-session-expiry", "mutation ignoring session expiry detaches tickets from their human session", expired_session_payloads_fail_closed_even_when_ticket_expiry_is_live),
        ("ignore-revoke-before", "mutation ignoring revoke-before accepts pre-rotation sessions", tickets_issued_before_revoke_before_fail_closed),
        ("drop-keep-exception", "mutation dropping the exact keep-session exception revokes the current browser session", exact_keep_sid_ticket_survives_revoke_before_once),
        ("issue-despite-store-down", "mutation issuing despite a production store outage creates untracked tickets", production_shared_store_outage_never_returns_a_ticket),
        ("consume-invalid-input", "mutation looking up invalid ticket input can consume or upgrade stored payloads", invalid_ticket_input_never_consumes_or_upgrades_a_stored_payload),
    )
    return [(_check(invariant, predicate, mutation), fmt_ticket, "counterexample") for mutation, invariant, predicate in variants]
