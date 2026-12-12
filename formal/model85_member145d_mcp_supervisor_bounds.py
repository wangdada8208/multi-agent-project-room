"""Wave 148A model85 member MCP, supervisor, and console bounds.

Terminal production-boundary facts anchored to merged production source on
origin/main 9c2e5b1 (Wave 145D 12c55bb member MCP/supervisor/console hardening).
Mutations remove exactly the guarded facts; every mutation must therefore
produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave148a-member145d-mcp-supervisor-boundary'

CASE_ORDER = (
    'mcp-roomid-shape',
    'mcp-send-text-control',
    'mcp-approval-expiry-window',
    'mcp-approval-private-mode',
    'mcp-approval-hardlink-claim',
    'mcp-approval-exact-room-text',
    'mcp-approval-unlink-success',
    'mcp-inbox-cursor-limit',
    'mcp-wait-timeout-cap',
    'mcp-strict-tool-arguments',
    'mcp-batch-max32',
    'mcp-send-capability-denied',
    'supervisor-failure-floor',
    'supervisor-base-positive-fallback',
    'supervisor-cap-fallback',
    'supervisor-random-throw-fallback',
    'supervisor-jitter-clamped',
    'supervisor-exponential-capped-result-floor',
    'supervisor-stablems-int32-cap',
    'supervisor-waitbackoff-cancellable',
    'supervisor-stop-sync-throw-notify',
    'supervisor-sleep-rejection-waits-backoff',
    'supervisor-stopfailed-queued-no-start',
    'supervisor-startfailed-queued-retry',
    'supervisor-stopped-after-start-restop',
    'supervisor-noteerror-single-flight-queue',
    'cli-unknown-command-sanitized',
    'cli-flags-null-prototype',
    'cli-unknown-flag-failclosed',
    'console-purpose-control-address-scope',
    'console-purpose-length-cap',
    'console-secret-mask-controls',
    'owner-sensitive-keys-length-only',
    'owner-state-redaction-triple',
    'owner-output-textcontent',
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
    'mcp-roomid-shape': ('W148A member boundary for MCP room ids are non-empty, capped at 128 characters, and free of control characters: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:mcp-roomid-shape', 'boundary:closed'), ('guard-broken:mcp-roomid-shape', 'risk:boundary-broken')),
    'mcp-send-text-control': ('W148A member boundary for MCP send text is bounded to 4000 characters and rejects control characters other than tab or newline: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:mcp-send-text-control', 'boundary:closed'), ('guard-broken:mcp-send-text-control', 'risk:boundary-broken')),
    'mcp-approval-expiry-window': ('W148A member boundary for an MCP approval is plausible only inside the five-minute future expiry window: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:mcp-approval-expiry-window', 'boundary:closed'), ('guard-broken:mcp-approval-expiry-window', 'risk:boundary-broken')),
    'mcp-approval-private-mode': ('W148A member boundary for an MCP approval file with any group or other permission bit is never consumed: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:mcp-approval-private-mode', 'boundary:closed'), ('guard-broken:mcp-approval-private-mode', 'risk:boundary-broken')),
    'mcp-approval-hardlink-claim': ('W148A member boundary for MCP approval consumption first claims the approval with an atomic hard link: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:mcp-approval-hardlink-claim', 'boundary:closed'), ('guard-broken:mcp-approval-hardlink-claim', 'risk:boundary-broken')),
    'mcp-approval-exact-room-text': ('W148A member boundary for an approval can execute only for the exact room id and exact text that the owner approved: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:mcp-approval-exact-room-text', 'boundary:closed'), ('guard-broken:mcp-approval-exact-room-text', 'risk:boundary-broken')),
    'mcp-approval-unlink-success': ('W148A member boundary for a successful MCP approval is unlinked before execution so it cannot be replayed: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:mcp-approval-unlink-success', 'boundary:closed'), ('guard-broken:mcp-approval-unlink-success', 'risk:boundary-broken')),
    'mcp-inbox-cursor-limit': ('W148A member boundary for MCP inbox cursors are non-negative integers and page limits stay inside 1 through 100: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:mcp-inbox-cursor-limit', 'boundary:closed'), ('guard-broken:mcp-inbox-cursor-limit', 'risk:boundary-broken')),
    'mcp-wait-timeout-cap': ('W148A member boundary for MCP wait calls cap caller-controlled waiting at thirty seconds: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:mcp-wait-timeout-cap', 'boundary:closed'), ('guard-broken:mcp-wait-timeout-cap', 'risk:boundary-broken')),
    'mcp-strict-tool-arguments': ('W148A member boundary for every MCP tool call is preflighted against its closed argument schema before reaching the tool implementation: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:mcp-strict-tool-arguments', 'boundary:closed'), ('guard-broken:mcp-strict-tool-arguments', 'risk:boundary-broken')),
    'mcp-batch-max32': ('W148A member boundary for one MCP JSON-RPC batch cannot contain more than thirty-two messages: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:mcp-batch-max32', 'boundary:closed'), ('guard-broken:mcp-batch-max32', 'risk:boundary-broken')),
    'mcp-send-capability-denied': ('W148A member boundary for a seat without the send capability rejects parlor_reply during preflight before schema execution: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:mcp-send-capability-denied', 'boundary:closed'), ('guard-broken:mcp-send-capability-denied', 'risk:boundary-broken')),
    'supervisor-failure-floor': ('W148A member boundary for the restart failure count is normalized to a finite positive floor before exponentiation: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:supervisor-failure-floor', 'boundary:closed'), ('guard-broken:supervisor-failure-floor', 'risk:boundary-broken')),
    'supervisor-base-positive-fallback': ('W148A member boundary for an invalid restart base delay falls back to one millisecond instead of zero, NaN, or a negative timer: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:supervisor-base-positive-fallback', 'boundary:closed'), ('guard-broken:supervisor-base-positive-fallback', 'risk:boundary-broken')),
    'supervisor-cap-fallback': ('W148A member boundary for an invalid restart cap falls back to at least the positive base delay: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:supervisor-cap-fallback', 'boundary:closed'), ('guard-broken:supervisor-cap-fallback', 'risk:boundary-broken')),
    'supervisor-random-throw-fallback': ('W148A member boundary for a throwing jitter source cannot escape the restart calculation and falls back to the midpoint: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:supervisor-random-throw-fallback', 'boundary:closed'), ('guard-broken:supervisor-random-throw-fallback', 'risk:boundary-broken')),
    'supervisor-jitter-clamped': ('W148A member boundary for restart jitter is clamped inside the half-open unit interval with a finite fallback: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:supervisor-jitter-clamped', 'boundary:closed'), ('guard-broken:supervisor-jitter-clamped', 'risk:boundary-broken')),
    'supervisor-exponential-capped-result-floor': ('W148A member boundary for the exponential restart delay is capped before jitter and the returned timer remains at least one millisecond: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:supervisor-exponential-capped-result-floor', 'boundary:closed'), ('guard-broken:supervisor-exponential-capped-result-floor', 'risk:boundary-broken')),
    'supervisor-stablems-int32-cap': ('W148A member boundary for the stable-reset timer is positive and clamped to the maximum platform timer delay: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:supervisor-stablems-int32-cap', 'boundary:closed'), ('guard-broken:supervisor-stablems-int32-cap', 'risk:boundary-broken')),
    'supervisor-waitbackoff-cancellable': ('W148A member boundary for every supervisor backoff timer can be cancelled without leaving a pending sleep: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:supervisor-waitbackoff-cancellable', 'boundary:closed'), ('guard-broken:supervisor-waitbackoff-cancellable', 'risk:boundary-broken')),
    'supervisor-stop-sync-throw-notify': ('W148A member boundary for even a synchronous stop exception is folded into the stop-failed restart branch and reported through the guarded observer: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:supervisor-stop-sync-throw-notify', 'boundary:closed'), ('guard-broken:supervisor-stop-sync-throw-notify', 'risk:boundary-broken')),
    'supervisor-sleep-rejection-waits-backoff': ('W148A member boundary for a rejected injected sleep cannot skip the required backoff wait: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:supervisor-sleep-rejection-waits-backoff', 'boundary:closed'), ('guard-broken:supervisor-sleep-rejection-waits-backoff', 'risk:boundary-broken')),
    'supervisor-stopfailed-queued-no-start': ('W148A member boundary for when stopping the old stream fails the supervisor queues another backoff cycle instead of starting over it: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:supervisor-stopfailed-queued-no-start', 'boundary:closed'), ('guard-broken:supervisor-stopfailed-queued-no-start', 'risk:boundary-broken')),
    'supervisor-startfailed-queued-retry': ('W148A member boundary for when start fails before a stream exists the supervisor itself queues the next bounded retry: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:supervisor-startfailed-queued-retry', 'boundary:closed'), ('guard-broken:supervisor-startfailed-queued-retry', 'risk:boundary-broken')),
    'supervisor-stopped-after-start-restop': ('W148A member boundary for a stream that starts after the supervisor is stopped is immediately stopped again: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:supervisor-stopped-after-start-restop', 'boundary:closed'), ('guard-broken:supervisor-stopped-after-start-restop', 'risk:boundary-broken')),
    'supervisor-noteerror-single-flight-queue': ('W148A member boundary for concurrent stream errors share one restart flight and only queue a follow-up while start is in progress: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:supervisor-noteerror-single-flight-queue', 'boundary:closed'), ('guard-broken:supervisor-noteerror-single-flight-queue', 'risk:boundary-broken')),
    'cli-unknown-command-sanitized': ('W148A member boundary for CLI unknown-command output strips control characters and caps the echoed command at sixty-four characters: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:cli-unknown-command-sanitized', 'boundary:closed'), ('guard-broken:cli-unknown-command-sanitized', 'risk:boundary-broken')),
    'cli-flags-null-prototype': ('W148A member boundary for CLI flag storage uses a null-prototype object so attacker-controlled flag names cannot collide with object methods: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:cli-flags-null-prototype', 'boundary:closed'), ('guard-broken:cli-flags-null-prototype', 'risk:boundary-broken')),
    'cli-unknown-flag-failclosed': ('W148A member boundary for CLI commands reject flags outside their closed allowlist: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:cli-unknown-flag-failclosed', 'boundary:closed'), ('guard-broken:cli-unknown-flag-failclosed', 'risk:boundary-broken')),
    'console-purpose-control-address-scope': ('W148A member boundary for default consent-card purpose output strips control characters, hides bare addresses, and hides the raw scope text: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:console-purpose-control-address-scope', 'boundary:closed'), ('guard-broken:console-purpose-control-address-scope', 'risk:boundary-broken')),
    'console-purpose-length-cap': ('W148A member boundary for default consent-card purpose output is capped at the 280-character envelope: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:console-purpose-length-cap', 'boundary:closed'), ('guard-broken:console-purpose-length-cap', 'risk:boundary-broken')),
    'console-secret-mask-controls': ('W148A member boundary for secret masking strips control characters and never reveals prefixes or suffixes when too little clean entropy remains: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:console-secret-mask-controls', 'boundary:closed'), ('guard-broken:console-secret-mask-controls', 'risk:boundary-broken')),
    'owner-sensitive-keys-length-only': ('W148A member boundary for owner-console state collapses values under sensitive parameter keys to lengths rather than previews: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:owner-sensitive-keys-length-only', 'boundary:closed'), ('guard-broken:owner-sensitive-keys-length-only', 'risk:boundary-broken')),
    'owner-state-redaction-triple': ('W148A member boundary for unauthenticated owner-console state applies consent, inbox, and ledger redaction projections together: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:owner-state-redaction-triple', 'boundary:closed'), ('guard-broken:owner-state-redaction-triple', 'risk:boundary-broken')),
    'owner-output-textcontent': ('W148A member boundary for owner-console dynamic values are written through textContent rather than HTML interpolation: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:owner-output-textcontent', 'boundary:closed'), ('guard-broken:owner-output-textcontent', 'risk:boundary-broken')),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"model85[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action="commit the modeled Wave 148A model85 boundary",
    )
