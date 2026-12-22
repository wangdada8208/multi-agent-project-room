"""Model 75 — Wave 129D pairing rotation lock and bounded shutdown boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave129d-pairing-rotation-shutdown-boundary'

CASE_ORDER = (
    'lock-stale-and-wait-deadlines-exact',
    'lock-create-exclusive-owner-only',
    'lock-nonexistent-error-only-retried',
    'stale-lock-delete-rechecks-same-inode-mtime',
    'lock-wait-deadline-fails-closed',
    'lock-close-failure-removes-and-fails',
    'acquired-lock-identity-required',
    'release-removes-only-same-lock-identity',
    'invalid-next-token-rejected-before-lock',
    'lock-acquire-enoent-not-applicable',
    'rotation-releases-lock-in-finally',
    'revocation-cleanup-also-locked-and-released',
    'member-shutdown-timeout-fallback-positive',
    'bounded-cleanup-races-unrefed-timeout',
    'stopping-mark-before-shutdown-effects',
    'producers-quiesced-before-cleanup',
    'allsettled-agent-mcp-approvals-inbound',
    'bridge-stop-timeout-positive-validation',
    'bridge-agent-stop-race-clears-timer',
    'bridge-finally-stream-stop-before-agent-stop',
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
    'lock-stale-and-wait-deadlines-exact': ('pairing rotation locks use exact thirty-second stale and five-second wait deadlines', ('guard:lock-stale-and-wait-deadlines-exact', 'boundary:closed'), ('guard-broken:lock-stale-and-wait-deadlines-exact', 'risk:lock-stale-and-wait-deadlines-exact-boundary-broken')),
    'lock-create-exclusive-owner-only': ('pairing rotation lock creation is exclusive and owner-only', ('guard:lock-create-exclusive-owner-only', 'boundary:closed'), ('guard-broken:lock-create-exclusive-owner-only', 'risk:lock-create-exclusive-owner-only-boundary-broken')),
    'lock-nonexistent-error-only-retried': ('pairing lock acquisition propagates non-EEXIST creation errors', ('guard:lock-nonexistent-error-only-retried', 'boundary:closed'), ('guard-broken:lock-nonexistent-error-only-retried', 'risk:lock-nonexistent-error-only-retried-boundary-broken')),
    'stale-lock-delete-rechecks-same-inode-mtime': ('stale pairing lock deletion rechecks device inode and mtime before unlinking', ('guard:stale-lock-delete-rechecks-same-inode-mtime', 'boundary:closed'), ('guard-broken:stale-lock-delete-rechecks-same-inode-mtime', 'risk:stale-lock-delete-rechecks-same-inode-mtime-boundary-broken')),
    'lock-wait-deadline-fails-closed': ('pairing rotation fails closed after the bounded lock wait', ('guard:lock-wait-deadline-fails-closed', 'boundary:closed'), ('guard-broken:lock-wait-deadline-fails-closed', 'risk:lock-wait-deadline-fails-closed-boundary-broken')),
    'lock-close-failure-removes-and-fails': ('pairing lock close failure removes the unusable lock and fails acquisition', ('guard:lock-close-failure-removes-and-fails', 'boundary:closed'), ('guard-broken:lock-close-failure-removes-and-fails', 'risk:lock-close-failure-removes-and-fails-boundary-broken')),
    'acquired-lock-identity-required': ('pairing lock acquisition requires a post-close device and inode identity', ('guard:acquired-lock-identity-required', 'boundary:closed'), ('guard-broken:acquired-lock-identity-required', 'risk:acquired-lock-identity-required-boundary-broken')),
    'release-removes-only-same-lock-identity': ('pairing lock release unlinks only the originally acquired device and inode', ('guard:release-removes-only-same-lock-identity', 'boundary:closed'), ('guard-broken:release-removes-only-same-lock-identity', 'risk:release-removes-only-same-lock-identity-boundary-broken')),
    'invalid-next-token-rejected-before-lock': ('pairing token shape validation runs before lock acquisition', ('guard:invalid-next-token-rejected-before-lock', 'boundary:closed'), ('guard-broken:invalid-next-token-rejected-before-lock', 'risk:invalid-next-token-rejected-before-lock-boundary-broken')),
    'lock-acquire-enoent-not-applicable': ('a missing pairing env parent during lock acquisition is reported as not applicable', ('guard:lock-acquire-enoent-not-applicable', 'boundary:closed'), ('guard-broken:lock-acquire-enoent-not-applicable', 'risk:lock-acquire-enoent-not-applicable-boundary-broken')),
    'rotation-releases-lock-in-finally': ('pairing rotation always releases its file lock in a finally path', ('guard:rotation-releases-lock-in-finally', 'boundary:closed'), ('guard-broken:rotation-releases-lock-in-finally', 'risk:rotation-releases-lock-in-finally-boundary-broken')),
    'revocation-cleanup-also-locked-and-released': ('revoked pairing cleanup uses the same lock and releases it in finally', ('guard:revocation-cleanup-also-locked-and-released', 'boundary:closed'), ('guard-broken:revocation-cleanup-also-locked-and-released', 'risk:revocation-cleanup-also-locked-and-released-boundary-broken')),
    'member-shutdown-timeout-fallback-positive': ('member shutdown accepts only positive finite custom cleanup timeouts and otherwise uses five seconds', ('guard:member-shutdown-timeout-fallback-positive', 'boundary:closed'), ('guard-broken:member-shutdown-timeout-fallback-positive', 'risk:member-shutdown-timeout-fallback-positive-boundary-broken')),
    'bounded-cleanup-races-unrefed-timeout': ('member cleanup is bounded by an unrefed timeout race that is cleared after settlement', ('guard:bounded-cleanup-races-unrefed-timeout', 'boundary:closed'), ('guard-broken:bounded-cleanup-races-unrefed-timeout', 'risk:bounded-cleanup-races-unrefed-timeout-boundary-broken')),
    'stopping-mark-before-shutdown-effects': ('member shutdown marks the lease stopping before emitting or stopping any subsystem', ('guard:stopping-mark-before-shutdown-effects', 'boundary:closed'), ('guard-broken:stopping-mark-before-shutdown-effects', 'risk:stopping-mark-before-shutdown-effects-boundary-broken')),
    'producers-quiesced-before-cleanup': ('member shutdown stops streams triggers polling and the console before waiting for cleanup', ('guard:producers-quiesced-before-cleanup', 'boundary:closed'), ('guard-broken:producers-quiesced-before-cleanup', 'risk:producers-quiesced-before-cleanup-boundary-broken')),
    'allsettled-agent-mcp-approvals-inbound': ('member shutdown waits all-settled across agent MCP approvals and inbound cleanup', ('guard:allsettled-agent-mcp-approvals-inbound', 'boundary:closed'), ('guard-broken:allsettled-agent-mcp-approvals-inbound', 'risk:allsettled-agent-mcp-approvals-inbound-boundary-broken')),
    'bridge-stop-timeout-positive-validation': ('bot bridge validates that XMTP stop timeout configuration is positive and finite', ('guard:bridge-stop-timeout-positive-validation', 'boundary:closed'), ('guard-broken:bridge-stop-timeout-positive-validation', 'risk:bridge-stop-timeout-positive-validation-boundary-broken')),
    'bridge-agent-stop-race-clears-timer': ('bot bridge stopping races agent shutdown with an unrefed timeout and clears that timer', ('guard:bridge-agent-stop-race-clears-timer', 'boundary:closed'), ('guard-broken:bridge-agent-stop-race-clears-timer', 'risk:bridge-agent-stop-race-clears-timer-boundary-broken')),
    'bridge-finally-stream-stop-before-agent-stop': ('bot bridge final cleanup stops stream restarts before bounded agent shutdown', ('guard:bridge-finally-stream-stop-before-agent-stop', 'boundary:closed'), ('guard-broken:bridge-finally-stream-stop-before-agent-stop', 'risk:bridge-finally-stream-stop-before-agent-stop-boundary-broken')),
})


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return f"model75[{s.case}, facts={s.facts}, outcome={s.outcome}]"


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
        action='commit the modeled Wave 132A pairing and shutdown boundary',
    )
