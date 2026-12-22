"""Model 78 — frontend theme navigation and locked-room boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = "wave135a-frontend-theme-navigation-lock-boundary"

CASE_ORDER = (
    "theme-invalid-stored-falls-back-system",
    "theme-storage-unavailable-failsoft",
    "theme-fallback-memory-only-without-storage",
    "theme-system-resolves-concrete-dark-light",
    "theme-cross-tab-key-closed",
    "theme-storagearea-must-be-localstorage",
    "theme-subscription-listener-balanced",
    "theme-set-persists-before-fallback-clear",
    "theme-system-media-change-only",
    "theme-initialize-cleanup-removes-listener",
    "room-id-malformed-uri-fallback-raw",
    "current-room-pending-overrides-cache",
    "attention-sort-rank-stable-index",
    "room-navigation-wraps-modulo-encoded",
    "theme-menu-radio-state-exposed",
    "resolved-dark-system-media-exact",
    "theme-toggle-explicit-opposite",
    "room-route-keyed-user-and-room",
    "nonencrypted-revocation-gate-clear",
    "revocations-query-encrypted-bounded-no-retry",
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
    "theme-invalid-stored-falls-back-system": ("stored theme values outside light dark and system are normalized to system before use", ("guard:theme-invalid-stored-falls-back-system", "boundary:closed"), ("guard-broken:theme-invalid-stored-falls-back-system", "risk:theme-invalid-stored-falls-back-system-boundary-broken")),
    "theme-storage-unavailable-failsoft": ("theme storage read failures are contained and reported as unavailable rather than throwing during shell startup", ("guard:theme-storage-unavailable-failsoft", "boundary:closed"), ("guard-broken:theme-storage-unavailable-failsoft", "risk:theme-storage-unavailable-failsoft-boundary-broken")),
    "theme-fallback-memory-only-without-storage": ("in-memory theme fallback wins only after storage failure while readable storage remains authoritative", ("guard:theme-fallback-memory-only-without-storage", "boundary:closed"), ("guard-broken:theme-fallback-memory-only-without-storage", "risk:theme-fallback-memory-only-without-storage-boundary-broken")),
    "theme-system-resolves-concrete-dark-light": ("the document theme dataset always resolves system preference to concrete dark or light rather than leaking system", ("guard:theme-system-resolves-concrete-dark-light", "boundary:closed"), ("guard-broken:theme-system-resolves-concrete-dark-light", "risk:theme-system-resolves-concrete-dark-light-boundary-broken")),
    "theme-cross-tab-key-closed": ("cross-tab theme synchronization ignores every storage event whose key is neither mapr-theme nor the all-keys null reset", ("guard:theme-cross-tab-key-closed", "boundary:closed"), ("guard-broken:theme-cross-tab-key-closed", "risk:theme-cross-tab-key-closed-boundary-broken")),
    "theme-storagearea-must-be-localstorage": ("cross-tab theme synchronization ignores events from any storage area other than localStorage", ("guard:theme-storagearea-must-be-localstorage", "boundary:closed"), ("guard-broken:theme-storagearea-must-be-localstorage", "risk:theme-storagearea-must-be-localstorage-boundary-broken")),
    "theme-subscription-listener-balanced": ("the first theme subscriber adds the storage listener and the last unsubscription removes exactly that listener", ("guard:theme-subscription-listener-balanced", "boundary:closed"), ("guard-broken:theme-subscription-listener-balanced", "risk:theme-subscription-listener-balanced-boundary-broken")),
    "theme-set-persists-before-fallback-clear": ("theme writes attempt durable localStorage persistence clear fallback mode only after success and then apply and notify", ("guard:theme-set-persists-before-fallback-clear", "boundary:closed"), ("guard-broken:theme-set-persists-before-fallback-clear", "risk:theme-set-persists-before-fallback-clear-boundary-broken")),
    "theme-system-media-change-only": ("operating-system theme changes restyle the page only while the current preference is exactly system", ("guard:theme-system-media-change-only", "boundary:closed"), ("guard-broken:theme-system-media-change-only", "risk:theme-system-media-change-only-boundary-broken")),
    "theme-initialize-cleanup-removes-listener": ("theme initialization returns a cleanup function that removes the exact media change listener it registered", ("guard:theme-initialize-cleanup-removes-listener", "boundary:closed"), ("guard-broken:theme-initialize-cleanup-removes-listener", "risk:theme-initialize-cleanup-removes-listener-boundary-broken")),
    "room-id-malformed-uri-fallback-raw": ("room navigation falls back to the raw path segment when percent-decoding the room id throws", ("guard:room-id-malformed-uri-fallback-raw", "boundary:closed"), ("guard-broken:room-id-malformed-uri-fallback-raw", "risk:room-id-malformed-uri-fallback-raw-boundary-broken")),
    "current-room-pending-overrides-cache": ("the live current-room pending count replaces stale approval-cache membership for that room", ("guard:current-room-pending-overrides-cache", "boundary:closed"), ("guard-broken:current-room-pending-overrides-cache", "risk:current-room-pending-overrides-cache-boundary-broken")),
    "attention-sort-rank-stable-index": ("room rail attention ordering sorts by priority rank and uses original index as a stable tie breaker", ("guard:attention-sort-rank-stable-index", "boundary:closed"), ("guard-broken:attention-sort-rank-stable-index", "risk:attention-sort-rank-stable-index-boundary-broken")),
    "room-navigation-wraps-modulo-encoded": ("previous and next room shortcuts wrap modulo the visible room list and URI-encode the destination id", ("guard:room-navigation-wraps-modulo-encoded", "boundary:closed"), ("guard-broken:room-navigation-wraps-modulo-encoded", "risk:room-navigation-wraps-modulo-encoded-boundary-broken")),
    "theme-menu-radio-state-exposed": ("production theme menu entries expose menuitemradio state and selecting an entry writes exactly that theme preference", ("guard:theme-menu-radio-state-exposed", "boundary:closed"), ("guard-broken:theme-menu-radio-state-exposed", "risk:theme-menu-radio-state-exposed-boundary-broken")),
    "resolved-dark-system-media-exact": ("the shell resolves dark mode only for explicit dark or system preference with a current dark media match", ("guard:resolved-dark-system-media-exact", "boundary:closed"), ("guard-broken:resolved-dark-system-media-exact", "risk:resolved-dark-system-media-exact-boundary-broken")),
    "theme-toggle-explicit-opposite": ("the rail theme toggle writes the opposite explicit light or dark preference and renders the matching sun or moon icon", ("guard:theme-toggle-explicit-opposite", "boundary:closed"), ("guard-broken:theme-toggle-explicit-opposite", "risk:theme-toggle-explicit-opposite-boundary-broken")),
    "room-route-keyed-user-and-room": ("the room page remount key contains both authenticated user id and room id so neither dimension can reuse state across the other", ("guard:room-route-keyed-user-and-room", "boundary:closed"), ("guard-broken:room-route-keyed-user-and-room", "risk:room-route-keyed-user-and-room-boundary-broken")),
    "nonencrypted-revocation-gate-clear": ("non-encrypted rooms bypass revocation blocking with an exact clear empty revocation gate snapshot", ("guard:nonencrypted-revocation-gate-clear", "boundary:closed"), ("guard-broken:nonencrypted-revocation-gate-clear", "risk:nonencrypted-revocation-gate-clear-boundary-broken")),
    "revocations-query-encrypted-bounded-no-retry": ("revocation polling is enabled only for ready encrypted rooms uses bounded freshness intervals foreground-only polling and no retry loop", ("guard:revocations-query-encrypted-bounded-no-retry", "boundary:closed"), ("guard-broken:revocations-query-encrypted-bounded-no-retry", "risk:revocations-query-encrypted-bounded-no-retry-boundary-broken")),
})


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return f"model78[{s.case}, facts={s.facts}, outcome={s.outcome}]"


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
        action="commit the modeled Wave 135A frontend theme navigation and locked-room boundary",
    )
