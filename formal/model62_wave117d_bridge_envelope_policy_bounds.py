"""Model 62 — Wave 117D member bridge envelope, policy, roster, and outbox bounds.

Grounding: Wave 117D closes disclosure payloads to exact schemas bound to the
grant scope, caps outgoing registries before parsing, rejects object magic keys
in House Rules, refuses oversized group rosters, and reads outbox files through
a checked loop that tolerates short reads without hiding oversize content.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable

from modelcheck import bfs_check

MODEL = "wave117d-bridge-envelope-policy-roster-outbox-boundary"
CASES = (
    "disclosure-busy-valid",
    "disclosure-receipt-valid",
    "disclosure-extra-key",
    "disclosure-scope-mismatch",
    "disclosure-zero-length-slot",
    "disclosure-overcap-busy",
    "receipt-bad-subject",
    "receipt-bad-sha",
    "receipt-invalid-date",
    "outgoing-oversize-json",
    "rules-magic-scope",
    "rules-magic-actor",
    "roster-overcap",
    "outbox-short-read-ok",
    "outbox-short-read-oversize",
    "outbox-unsafe-read-count",
)


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    decoded: bool = False
    accepted: bool = False
    decision: str = ""
    prototype_safe: bool = True
    sender_allowed: bool = False
    text_complete: bool = False
    bytes_read: int = 0
    read_calls: int = 0
    handle_closed: bool = False
    error: str = ""
    events: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASES)


def _disclosure(case: str, mutation: str) -> dict:
    events = ["decode-disclosure-envelope"]
    valid = case in {"disclosure-busy-valid", "disclosure-receipt-valid"}
    if mutation == "drop-valid-freebusy-schema" and case == "disclosure-busy-valid":
        valid = False
        events.append("mutation-valid-freebusy-schema-dropped")
    if mutation == "drop-valid-receipt-schema" and case == "disclosure-receipt-valid":
        valid = False
        events.append("mutation-valid-receipt-schema-dropped")
    if mutation == "allow-extra-disclosure-keys" and case == "disclosure-extra-key":
        valid = True
        events.append("mutation-extra-key-accepted")
    if mutation == "ignore-payload-grant-scope" and case == "disclosure-scope-mismatch":
        valid = True
        events.append("mutation-payload-scope-not-bound-to-grant")
    if mutation == "allow-zero-length-busy-slot" and case == "disclosure-zero-length-slot":
        valid = True
        events.append("mutation-zero-length-slot-accepted")
    if mutation == "ignore-busy-slot-cap" and case == "disclosure-overcap-busy":
        valid = True
        events.append("mutation-overcap-busy-array-accepted")
    if mutation == "accept-malformed-receipt" and case.startswith("receipt-"):
        valid = True
        events.append("mutation-malformed-receipt-accepted")
    return {
        "terminal": True,
        "outcome": "decoded" if valid else "rejected",
        "decoded": valid,
        "accepted": valid,
        "events": tuple(events),
    }


def _simulate(case: str, mutation: str) -> dict:
    if case.startswith("disclosure-") or case.startswith("receipt-"):
        return _disclosure(case, mutation)

    events: list[str] = []
    if case == "outgoing-oversize-json":
        reject = mutation != "ignore-outgoing-byte-cap"
        events.append("read-outgoing-registry-through-one-mib-nofollow-cap")
        if reject:
            events.append("reject-oversize-before-json-parse")
        else:
            events.append("mutation-parse-oversize-registry")
        return {
            "terminal": True, "outcome": "rejected" if reject else "loaded",
            "accepted": not reject, "error": "too-large" if reject else "",
            "events": tuple(events),
        }

    if case == "rules-magic-scope":
        unsafe = mutation == "lookup-magic-rule-keys"
        decision = "allow" if unsafe else "cannot"
        events.append("normalize-scope-and-reject-object-magic-key" if not unsafe else "mutation-prototype-key-lookup")
        return {
            "terminal": True, "outcome": "decided", "decision": decision,
            "prototype_safe": not unsafe, "events": tuple(events),
        }

    if case == "rules-magic-actor":
        unsafe = mutation == "keep-magic-actor-rules"
        events.append("drop-object-magic-actor-key" if not unsafe else "mutation-magic-actor-rule-retained")
        return {
            "terminal": True, "outcome": "normalized", "decision": "cannot",
            "prototype_safe": not unsafe, "events": tuple(events),
        }

    if case == "roster-overcap":
        allow = mutation == "parse-unbounded-roster"
        events.append("roster-size-cap-4096-fails-closed" if not allow else "mutation-unbounded-roster-parsed")
        return {
            "terminal": True, "outcome": "denied" if not allow else "allowed",
            "sender_allowed": allow, "events": tuple(events),
        }

    if case == "outbox-short-read-ok":
        if mutation == "single-read-only":
            complete = False
            calls = 1
            bytes_read = 3
            events.append("mutation-first-short-read-treated-as-eof")
        else:
            complete = True
            calls = 6
            bytes_read = 32
            events.append("loop-short-reads-until-eof")
        return {
            "terminal": True, "outcome": "ok", "text_complete": complete,
            "bytes_read": bytes_read, "read_calls": calls, "handle_closed": True,
            "events": tuple(events),
        }

    if case == "outbox-short-read-oversize":
        if mutation == "single-read-only-oversize":
            outcome = "ok"
            bytes_read = 3
            calls = 1
            events.append("mutation-oversize-hidden-after-first-short-read")
        else:
            outcome = "too_large"
            bytes_read = 9
            calls = 3
            events.append("continued-reads-cross-maxbytes-plus-one")
        return {
            "terminal": True, "outcome": outcome, "bytes_read": bytes_read,
            "read_calls": calls, "handle_closed": True, "events": tuple(events),
        }

    if case == "outbox-unsafe-read-count":
        unsafe_ignored = mutation == "ignore-unsafe-read-count"
        events.append("validate-read-byte-count")
        if unsafe_ignored:
            events.append("mutation-unsafe-read-count-accepted")
        else:
            events.append("throw-unsafe-outbox-read-and-close")
        return {
            "terminal": True, "outcome": "accepted" if unsafe_ignored else "error",
            "accepted": unsafe_ignored, "error": "" if unsafe_ignored else "unsafe_outbox_read",
            "handle_closed": True, "events": tuple(events),
        }
    raise AssertionError(case)


def steps(state: S, mutation: str) -> Iterable[tuple[str, S]]:
    if state.terminal:
        return
    yield "evaluate the Wave117D bridge boundary", replace(state, **_simulate(state.case, mutation))


def fmt(s: S) -> str:
    return f"wave117d[{s.case}, out={s.outcome}, decision={s.decision or '-'}, bytes={s.bytes_read}]"


def valid_free_busy_disclosure_decodes(s: S) -> bool:
    return not s.terminal or s.case != "disclosure-busy-valid" or s.decoded


def valid_email_receipt_disclosure_decodes(s: S) -> bool:
    return not s.terminal or s.case != "disclosure-receipt-valid" or s.decoded


def extra_disclosure_keys_are_rejected(s: S) -> bool:
    return not s.terminal or s.case != "disclosure-extra-key" or not s.decoded


def payload_scope_is_bound_to_grant_scope(s: S) -> bool:
    return not s.terminal or s.case != "disclosure-scope-mismatch" or not s.decoded


def zero_length_busy_slots_are_rejected(s: S) -> bool:
    return not s.terminal or s.case != "disclosure-zero-length-slot" or not s.decoded


def overcap_busy_arrays_are_rejected(s: S) -> bool:
    return not s.terminal or s.case != "disclosure-overcap-busy" or not s.decoded


def malformed_receipt_fields_are_rejected(s: S) -> bool:
    return not s.terminal or not s.case.startswith("receipt-") or not s.decoded


def oversize_outgoing_registry_is_rejected_before_parse(s: S) -> bool:
    return not s.terminal or s.case != "outgoing-oversize-json" or (
        not s.accepted and s.error == "too-large" and "reject-oversize-before-json-parse" in s.events
    )


def object_magic_scope_cannot_be_allowed(s: S) -> bool:
    return not s.terminal or s.case != "rules-magic-scope" or (s.decision == "cannot" and s.prototype_safe)


def object_magic_actor_rules_are_dropped_safely(s: S) -> bool:
    return not s.terminal or s.case != "rules-magic-actor" or (s.decision == "cannot" and s.prototype_safe)


def oversized_group_roster_fails_closed(s: S) -> bool:
    return not s.terminal or s.case != "roster-overcap" or not s.sender_allowed


def short_reads_continue_until_complete_eof(s: S) -> bool:
    return not s.terminal or s.case != "outbox-short-read-ok" or (
        s.text_complete and s.read_calls > 1 and s.handle_closed
    )


def short_reads_cannot_hide_oversize_outbox(s: S) -> bool:
    return not s.terminal or s.case != "outbox-short-read-oversize" or s.outcome == "too_large"


def unsafe_read_counts_fail_closed_and_close(s: S) -> bool:
    return not s.terminal or s.case != "outbox-unsafe-read-count" or (
        not s.accepted and s.error == "unsafe_outbox_read" and s.handle_closed
    )


SPECS = (
    ("a valid free-busy disclosure decodes", valid_free_busy_disclosure_decodes),
    ("a valid email receipt disclosure decodes", valid_email_receipt_disclosure_decodes),
    ("extra disclosure keys are rejected", extra_disclosure_keys_are_rejected),
    ("payload scope is bound to grant scope", payload_scope_is_bound_to_grant_scope),
    ("zero-length busy slots are rejected", zero_length_busy_slots_are_rejected),
    ("over-cap busy arrays are rejected", overcap_busy_arrays_are_rejected),
    ("malformed receipt fields are rejected", malformed_receipt_fields_are_rejected),
    ("an oversize outgoing registry is rejected before parse", oversize_outgoing_registry_is_rejected_before_parse),
    ("an object magic scope cannot become allow", object_magic_scope_cannot_be_allowed),
    ("object magic actor rules are dropped safely", object_magic_actor_rules_are_dropped_safely),
    ("an oversized group roster fails closed", oversized_group_roster_fails_closed),
    ("short reads continue until complete EOF", short_reads_continue_until_complete_eof),
    ("short reads cannot hide an oversize outbox", short_reads_cannot_hide_oversize_outbox),
    ("unsafe read counts fail closed and close", unsafe_read_counts_fail_closed_and_close),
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
        ("drop-valid-freebusy-schema", "mutation dropping the valid free-busy schema rejects legitimate disclosure", valid_free_busy_disclosure_decodes),
        ("drop-valid-receipt-schema", "mutation dropping the valid receipt schema rejects legitimate disclosure", valid_email_receipt_disclosure_decodes),
        ("allow-extra-disclosure-keys", "mutation allowing extra keys smuggles payload data outside the closed schema", extra_disclosure_keys_are_rejected),
        ("ignore-payload-grant-scope", "mutation ignoring scope binding lets one grant disclose another scope", payload_scope_is_bound_to_grant_scope),
        ("allow-zero-length-busy-slot", "mutation allowing zero-length slots corrupts calendar busy semantics", zero_length_busy_slots_are_rejected),
        ("ignore-busy-slot-cap", "mutation ignoring the busy cap admits unbounded disclosure payloads", overcap_busy_arrays_are_rejected),
        ("accept-malformed-receipt", "mutation accepting malformed receipt fields trusts forged evidence", malformed_receipt_fields_are_rejected),
        ("ignore-outgoing-byte-cap", "mutation ignoring the registry byte cap reparses attacker-controlled memory pressure", oversize_outgoing_registry_is_rejected_before_parse),
        ("lookup-magic-rule-keys", "mutation looking up object magic keys can inherit or mutate prototype rules", object_magic_scope_cannot_be_allowed),
        ("keep-magic-actor-rules", "mutation retaining object magic actor keys pollutes the rule map", object_magic_actor_rules_are_dropped_safely),
        ("parse-unbounded-roster", "mutation parsing an unbounded roster admits memory pressure and may allow unauthorized senders", oversized_group_roster_fails_closed),
        ("single-read-only", "mutation treating the first short read as EOF truncates outbox text", short_reads_continue_until_complete_eof),
        ("single-read-only-oversize", "mutation treating the first short read as EOF hides oversize outbox content", short_reads_cannot_hide_oversize_outbox),
        ("ignore-unsafe-read-count", "mutation accepting impossible read counts corrupts bounded file reads", unsafe_read_counts_fail_closed_and_close),
    )
    return [(_check(inv, pred, mutation), fmt, "counterexample") for mutation, inv, pred in variants]
