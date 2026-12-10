"""Model 74 — cross-repo zero-leak heartbeat and attachment cancellation boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'crossrepo-zeroleak-attachment-cancel-boundary'

CASE_ORDER = (
    'heartbeat-work-state-enum-closed',
    'heartbeat-event-kind-enum-closed',
    'heartbeat-blocked-copy-requires-blocker',
    'heartbeat-idle-fixed-no-blocker',
    'heartbeat-control-chars-replaced-except-joiners',
    'heartbeat-invisible-text-null',
    'heartbeat-secret-scan-before-truncation',
    'heartbeat-truncation-codepoints-not-units',
    'heartbeat-post-truncation-secret-rescan',
    'heartbeat-capability-token-mixed-shape',
    'heartbeat-safe-identifier-secret-scanned',
    'heartbeat-artifact-label-fixed-catalog',
    'heartbeat-epoch-seq-positive-integers',
    'heartbeat-fingerprint-fixed-safe-fields',
    'inbound-chunk-index-length-bounds',
    'inbound-ciphertext-copied-before-storage',
    'inbound-global-eviction-count-and-bytes',
    'cancel-requires-active-sending-controller',
    'send-terminal-progress-before-rethrow',
    'clear-state-aborts-controllers-before-clear',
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
    'heartbeat-work-state-enum-closed': ('workstream heartbeat work states are the closed four-state enum', ('guard:heartbeat-work-state-enum-closed', 'boundary:closed'), ('guard-broken:heartbeat-work-state-enum-closed', 'risk:heartbeat-work-state-enum-closed-boundary-broken')),
    'heartbeat-event-kind-enum-closed': ('workstream heartbeat event kinds are a closed enum ending in processing failure and idle', ('guard:heartbeat-event-kind-enum-closed', 'boundary:closed'), ('guard-broken:heartbeat-event-kind-enum-closed', 'risk:heartbeat-event-kind-enum-closed-boundary-broken')),
    'heartbeat-blocked-copy-requires-blocker': ('blocked heartbeat states carry fixed blocker text while non-blocked states carry null', ('guard:heartbeat-blocked-copy-requires-blocker', 'boundary:closed'), ('guard-broken:heartbeat-blocked-copy-requires-blocker', 'risk:heartbeat-blocked-copy-requires-blocker-boundary-broken')),
    'heartbeat-idle-fixed-no-blocker': ('the idle heartbeat projection is exactly idle work and phase with no blocker hint', ('guard:heartbeat-idle-fixed-no-blocker', 'boundary:closed'), ('guard-broken:heartbeat-idle-fixed-no-blocker', 'risk:heartbeat-idle-fixed-no-blocker-boundary-broken')),
    'heartbeat-control-chars-replaced-except-joiners': ('heartbeat normalization replaces Unicode control characters while preserving only meaningful joiners', ('guard:heartbeat-control-chars-replaced-except-joiners', 'boundary:closed'), ('guard-broken:heartbeat-control-chars-replaced-except-joiners', 'risk:heartbeat-control-chars-replaced-except-joiners-boundary-broken')),
    'heartbeat-invisible-text-null': ('heartbeat text that has no visible non-control character is rejected', ('guard:heartbeat-invisible-text-null', 'boundary:closed'), ('guard-broken:heartbeat-invisible-text-null', 'risk:heartbeat-invisible-text-null-boundary-broken')),
    'heartbeat-secret-scan-before-truncation': ('heartbeat text is scanned for secret-like content before bounded truncation', ('guard:heartbeat-secret-scan-before-truncation', 'boundary:closed'), ('guard-broken:heartbeat-secret-scan-before-truncation', 'risk:heartbeat-secret-scan-before-truncation-boundary-broken')),
    'heartbeat-truncation-codepoints-not-units': ('heartbeat truncation counts Unicode code points rather than UTF-16 code units', ('guard:heartbeat-truncation-codepoints-not-units', 'boundary:closed'), ('guard-broken:heartbeat-truncation-codepoints-not-units', 'risk:heartbeat-truncation-codepoints-not-units-boundary-broken')),
    'heartbeat-post-truncation-secret-rescan': ('bounded heartbeat text is scanned again after truncation before it can be emitted', ('guard:heartbeat-post-truncation-secret-rescan', 'boundary:closed'), ('guard-broken:heartbeat-post-truncation-secret-rescan', 'risk:heartbeat-post-truncation-secret-rescan-boundary-broken')),
    'heartbeat-capability-token-mixed-shape': ('capability-token detection requires bounded length URL-safe shape and at least two character classes', ('guard:heartbeat-capability-token-mixed-shape', 'boundary:closed'), ('guard-broken:heartbeat-capability-token-mixed-shape', 'risk:heartbeat-capability-token-mixed-shape-boundary-broken')),
    'heartbeat-safe-identifier-secret-scanned': ('heartbeat identifiers must match the closed identifier grammar and also survive secret scanning', ('guard:heartbeat-safe-identifier-secret-scanned', 'boundary:closed'), ('guard-broken:heartbeat-safe-identifier-secret-scanned', 'risk:heartbeat-safe-identifier-secret-scanned-boundary-broken')),
    'heartbeat-artifact-label-fixed-catalog': ('heartbeat artifact labels come only from the fixed artifact-kind catalog rather than untrusted input', ('guard:heartbeat-artifact-label-fixed-catalog', 'boundary:closed'), ('guard-broken:heartbeat-artifact-label-fixed-catalog', 'risk:heartbeat-artifact-label-fixed-catalog-boundary-broken')),
    'heartbeat-epoch-seq-positive-integers': ('heartbeat epoch and sequence are positive safe integers', ('guard:heartbeat-epoch-seq-positive-integers', 'boundary:closed'), ('guard-broken:heartbeat-epoch-seq-positive-integers', 'risk:heartbeat-epoch-seq-positive-integers-boundary-broken')),
    'heartbeat-fingerprint-fixed-safe-fields': ('heartbeat fingerprints serialize only fixed safe projection fields and the sanitized artifact triple', ('guard:heartbeat-fingerprint-fixed-safe-fields', 'boundary:closed'), ('guard-broken:heartbeat-fingerprint-fixed-safe-fields', 'risk:heartbeat-fingerprint-fixed-safe-fields-boundary-broken')),
    'inbound-chunk-index-length-bounds': ('inbound chunk ciphertext is rejected unless its index and ciphertext length are inside closed bounds', ('guard:inbound-chunk-index-length-bounds', 'boundary:closed'), ('guard-broken:inbound-chunk-index-length-bounds', 'risk:inbound-chunk-index-length-bounds-boundary-broken')),
    'inbound-ciphertext-copied-before-storage': ('accepted inbound chunk ciphertext is copied before entering the reception cache', ('guard:inbound-ciphertext-copied-before-storage', 'boundary:closed'), ('guard-broken:inbound-ciphertext-copied-before-storage', 'risk:inbound-ciphertext-copied-before-storage-boundary-broken')),
    'inbound-global-eviction-count-and-bytes': ('inbound attachment caches evict oldest state while either attachment count or total ciphertext bytes exceed their caps', ('guard:inbound-global-eviction-count-and-bytes', 'boundary:closed'), ('guard-broken:inbound-global-eviction-count-and-bytes', 'risk:inbound-global-eviction-count-and-bytes-boundary-broken')),
    'cancel-requires-active-sending-controller': ('cancellation is a no-op unless the same outbound send is actively sending, then progress flips before abort', ('guard:cancel-requires-active-sending-controller', 'boundary:closed'), ('guard-broken:cancel-requires-active-sending-controller', 'risk:cancel-requires-active-sending-controller-boundary-broken')),
    'send-terminal-progress-before-rethrow': ('failed or cancelled attachment sends publish their terminal progress state before rethrowing', ('guard:send-terminal-progress-before-rethrow', 'boundary:closed'), ('guard-broken:send-terminal-progress-before-rethrow', 'risk:send-terminal-progress-before-rethrow-boundary-broken')),
    'clear-state-aborts-controllers-before-clear': ('global attachment cleanup aborts every outbound controller before clearing outbound and progress state', ('guard:clear-state-aborts-controllers-before-clear', 'boundary:closed'), ('guard-broken:clear-state-aborts-controllers-before-clear', 'risk:clear-state-aborts-controllers-before-clear-boundary-broken')),
})


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return f"model74[{s.case}, facts={s.facts}, outcome={s.outcome}]"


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
        action='commit the modeled Wave 131A zero-leak and attachment cancellation boundary',
    )
