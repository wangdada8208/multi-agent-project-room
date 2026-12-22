"""Model 76 — Wave 128D member bridge and outbound privacy boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = "wave133a-member-bridge-outbound-privacy-boundary"

CASE_ORDER = (
    "hub-origin-root-no-credentials-query-fragment",
    "wake-key-env-requires-wake-url",
    "saved-seat-hub-room-address-mismatch-failclosed",
    "parse-seat-requires-complete-seat-and-binds-current-address",
    "approval-poll-refreshes-proof-each-round",
    "registration-accepts-only-consumed-or-approved",
    "stream-error-intercepted-before-sdk-restart",
    "inbound-frame-capped-32k-before-persistence",
    "stop-agent-timeout-failure-contained",
    "final-stop-aborts-inputs-before-agent-stop",
    "retry-gate-requires-now-reached",
    "retry-failure-uses-bounded-shared-backoff",
    "retry-success-clears-state",
    "structured-errors-closed-catalog",
    "structured-message-fixed-catalog",
    "owner-note-drops-inbound-and-model-text",
    "outbound-unapproved-day-blocks-content",
    "outbound-sensitive-keyword-regex-escaped-redaction",
    "loopguard-notice-bypasses-engine-rewrite",
    "filtered-blocked-reply-never-sent",
)


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    events: tuple[str, ...] = ()
    facts: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASE_ORDER)


CASES = boundary_cases(CASE_ORDER, {
    "hub-origin-root-no-credentials-query-fragment": ("bridge Hub configuration reduces to an HTTP or HTTPS root origin without credentials query or fragment", ("guard:hub-origin-root-no-credentials-query-fragment", "boundary:closed"), ("guard-broken:hub-origin-root-no-credentials-query-fragment", "risk:hub-origin-root-no-credentials-query-fragment-boundary-broken")),
    "wake-key-env-requires-wake-url": ("a bridge wake key environment variable is invalid unless a wake URL is also configured", ("guard:wake-key-env-requires-wake-url", "boundary:closed"), ("guard-broken:wake-key-env-requires-wake-url", "risk:wake-key-env-requires-wake-url-boundary-broken")),
    "saved-seat-hub-room-address-mismatch-failclosed": ("a saved bridge seat whose Hub room or XMTP address mismatches the current identity fails closed and cannot redirect the group", ("guard:saved-seat-hub-room-address-mismatch-failclosed", "boundary:closed"), ("guard-broken:saved-seat-hub-room-address-mismatch-failclosed", "risk:saved-seat-hub-room-address-mismatch-failclosed-boundary-broken")),
    "parse-seat-requires-complete-seat-and-binds-current-address": ("saved bridge seats require room seat and token fields and bind the current XMTP address", ("guard:parse-seat-requires-complete-seat-and-binds-current-address", "boundary:closed"), ("guard-broken:parse-seat-requires-complete-seat-and-binds-current-address", "risk:parse-seat-requires-complete-seat-and-binds-current-address-boundary-broken")),
    "approval-poll-refreshes-proof-each-round": ("bridge approval polling signs a fresh nonce proof for every status round", ("guard:approval-poll-refreshes-proof-each-round", "boundary:closed"), ("guard-broken:approval-poll-refreshes-proof-each-round", "risk:approval-poll-refreshes-proof-each-round-boundary-broken")),
    "registration-accepts-only-consumed-or-approved": ("bridge invite registration accepts only consumed or approved terminal Hub states", ("guard:registration-accepts-only-consumed-or-approved", "boundary:closed"), ("guard-broken:registration-accepts-only-consumed-or-approved", "risk:registration-accepts-only-consumed-or-approved-boundary-broken")),
    "stream-error-intercepted-before-sdk-restart": ("bridge streaming errors are intercepted for the supervisor before the SDK can restart outside it", ("guard:stream-error-intercepted-before-sdk-restart", "boundary:closed"), ("guard-broken:stream-error-intercepted-before-sdk-restart", "risk:stream-error-intercepted-before-sdk-restart-boundary-broken")),
    "inbound-frame-capped-32k-before-persistence": ("bridge inbound trust frames larger than 32 KiB are replaced by a fixed omission marker before JSONL persistence", ("guard:inbound-frame-capped-32k-before-persistence", "boundary:closed"), ("guard-broken:inbound-frame-capped-32k-before-persistence", "risk:inbound-frame-capped-32k-before-persistence-boundary-broken")),
    "stop-agent-timeout-failure-contained": ("bridge XMTP agent stop converts timeout and failure into bounded log outcomes instead of hanging or escaping", ("guard:stop-agent-timeout-failure-contained", "boundary:closed"), ("guard-broken:stop-agent-timeout-failure-contained", "risk:stop-agent-timeout-failure-contained-boundary-broken")),
    "final-stop-aborts-inputs-before-agent-stop": ("bridge final cleanup aborts inputs pollers watchers timers and stream restarts before stopping the XMTP agent", ("guard:final-stop-aborts-inputs-before-agent-stop", "boundary:closed"), ("guard-broken:final-stop-aborts-inputs-before-agent-stop", "risk:final-stop-aborts-inputs-before-agent-stop-boundary-broken")),
    "retry-gate-requires-now-reached": ("outbox retry gates network attempts until the current time reaches the stored retry instant", ("guard:retry-gate-requires-now-reached", "boundary:closed"), ("guard-broken:retry-gate-requires-now-reached", "risk:retry-gate-requires-now-reached-boundary-broken")),
    "retry-failure-uses-bounded-shared-backoff": ("outbox failure increments the failure count and schedules the shared bounded restart backoff", ("guard:retry-failure-uses-bounded-shared-backoff", "boundary:closed"), ("guard-broken:retry-failure-uses-bounded-shared-backoff", "risk:retry-failure-uses-bounded-shared-backoff-boundary-broken")),
    "retry-success-clears-state": ("outbox success clears both the failure count and the retry instant", ("guard:retry-success-clears-state", "boundary:closed"), ("guard-broken:retry-success-clears-state", "risk:retry-success-clears-state-boundary-broken")),
    "structured-errors-closed-catalog": ("browser-visible member errors come from the closed structured error-code catalog", ("guard:structured-errors-closed-catalog", "boundary:closed"), ("guard-broken:structured-errors-closed-catalog", "risk:structured-errors-closed-catalog-boundary-broken")),
    "structured-message-fixed-catalog": ("structured member errors expose fixed safe messages indexed by the closed error code", ("guard:structured-message-fixed-catalog", "boundary:closed"), ("guard-broken:structured-message-fixed-catalog", "risk:structured-message-fixed-catalog-boundary-broken")),
    "owner-note-drops-inbound-and-model-text": ("owner notes carry only metadata and never inbound or model-generated text", ("guard:owner-note-drops-inbound-and-model-text", "boundary:closed"), ("guard-broken:owner-note-drops-inbound-and-model-text", "risk:owner-note-drops-inbound-and-model-text-boundary-broken")),
    "outbound-unapproved-day-blocks-content": ("a weekday mention outside the approved day set blocks the entire outbound reply", ("guard:outbound-unapproved-day-blocks-content", "boundary:closed"), ("guard-broken:outbound-unapproved-day-blocks-content", "risk:outbound-unapproved-day-blocks-content-boundary-broken")),
    "outbound-sensitive-keyword-regex-escaped-redaction": ("sensitive keywords are regex-escaped before global case-insensitive redaction", ("guard:outbound-sensitive-keyword-regex-escaped-redaction", "boundary:closed"), ("guard-broken:outbound-sensitive-keyword-regex-escaped-redaction", "risk:outbound-sensitive-keyword-regex-escaped-redaction-boundary-broken")),
    "loopguard-notice-bypasses-engine-rewrite": ("the loop-guard notice is sent directly and is never rewritten by the engine", ("guard:loopguard-notice-bypasses-engine-rewrite", "boundary:closed"), ("guard-broken:loopguard-notice-bypasses-engine-rewrite", "risk:loopguard-notice-bypasses-engine-rewrite-boundary-broken")),
    "filtered-blocked-reply-never-sent": ("a blocked or empty filtered reply is never sent and becomes a blocked work-state outcome", ("guard:filtered-blocked-reply-never-sent", "boundary:closed"), ("guard-broken:filtered-blocked-reply-never-sent", "risk:filtered-blocked-reply-never-sent-boundary-broken")),
})


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return f"model76[{s.case}, facts={s.facts}, outcome={s.outcome}]"


SPECS = declarative_specs(CASES, CASE_ORDER)


def run_checks(*, mutate: bool = False):
    return run_case_boundary(
        model=MODEL,
        initial=INITIAL,
        simulate=_simulate,
        formatter=fmt,
        specs=SPECS,
        variants=declarative_variants(CASES, CASE_ORDER),
        mutate=mutate,
        action="commit the modeled Wave 133A member bridge and outbound privacy boundary",
    )
