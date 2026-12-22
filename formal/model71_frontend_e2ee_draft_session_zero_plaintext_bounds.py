"""Model 71 — frontend e2ee draft session zero plaintext boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'frontend-e2ee-draft-session-zero-plaintext-boundary'

CASE_ORDER = ('legacy-startup-scrub-both-storages', 'legacy-migration-memory-only', 'legacy-migration-finish-scrubs', 'lock-generation-fresh-random', 'lock-persisted-generation-before-broadcast', 'invalidation-generation-deduplicated', 'invalidation-clears-key-before-listeners', 'cross-tab-legacy-write-rescrubbed', 'visible-pageshow-reconciles-durable-generations', 'clear-key-nulls-identity-and-migration', 'draft-generation-key-encoded-identity', 'draft-generation-safe-nonnegative', 'device-entropy-zeroed-after-import', 'device-key-first-write-winner-reread', 'device-key-delete-all-generations-close', 'identity-generation-max-memory-durable', 'device-key-waits-deletion-rechecks-active-generation', 'draft-hkdf-binds-identity-generation', 'fallback-material-random-zeroed', 'retire-closes-handles-clears-keys')


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    events: tuple[str, ...] = ()
    facts: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASE_ORDER)


CASES = boundary_cases(CASE_ORDER, {
    'legacy-startup-scrub-both-storages': ('module startup removes legacy XMTP keys from both browser storage areas', ('guard:legacy-startup-scrub-both-storages', 'boundary:closed'), ('guard-broken:legacy-startup-scrub-both-storages', 'risk:legacy-startup-scrub-both-storages-boundary-broken')),
    'legacy-migration-memory-only': ('legacy migration keeps key material only in page memory or a WeakMap', ('guard:legacy-migration-memory-only', 'boundary:closed'), ('guard-broken:legacy-migration-memory-only', 'risk:legacy-migration-memory-only-boundary-broken')),
    'legacy-migration-finish-scrubs': ('finishing legacy migration clears memory copies and scrubs durable storage', ('guard:legacy-migration-finish-scrubs', 'boundary:closed'), ('guard-broken:legacy-migration-finish-scrubs', 'risk:legacy-migration-finish-scrubs-boundary-broken')),
    'lock-generation-fresh-random': ('lock invalidation generations use fresh random values', ('guard:lock-generation-fresh-random', 'boundary:closed'), ('guard-broken:lock-generation-fresh-random', 'risk:lock-generation-fresh-random-boundary-broken')),
    'lock-persisted-generation-before-broadcast': ('lock writes the durable generation before broadcasting invalidation', ('guard:lock-persisted-generation-before-broadcast', 'boundary:closed'), ('guard-broken:lock-persisted-generation-before-broadcast', 'risk:lock-persisted-generation-before-broadcast-boundary-broken')),
    'invalidation-generation-deduplicated': ('already-delivered invalidation generations are not replayed', ('guard:invalidation-generation-deduplicated', 'boundary:closed'), ('guard-broken:invalidation-generation-deduplicated', 'risk:invalidation-generation-deduplicated-boundary-broken')),
    'invalidation-clears-key-before-listeners': ('session invalidation clears key material and waiting draft before listeners run', ('guard:invalidation-clears-key-before-listeners', 'boundary:closed'), ('guard-broken:invalidation-clears-key-before-listeners', 'risk:invalidation-clears-key-before-listeners-boundary-broken')),
    'cross-tab-legacy-write-rescrubbed': ('cross-tab writes of legacy key storage are scrubbed again', ('guard:cross-tab-legacy-write-rescrubbed', 'boundary:closed'), ('guard-broken:cross-tab-legacy-write-rescrubbed', 'risk:cross-tab-legacy-write-rescrubbed-boundary-broken')),
    'visible-pageshow-reconciles-durable-generations': ('pageshow and visibility restoration reconcile durable lock and logout generations', ('guard:visible-pageshow-reconciles-durable-generations', 'boundary:closed'), ('guard-broken:visible-pageshow-reconciles-durable-generations', 'risk:visible-pageshow-reconciles-durable-generations-boundary-broken')),
    'clear-key-nulls-identity-and-migration': ('clearing the unlocked key also clears identity and pending migration material', ('guard:clear-key-nulls-identity-and-migration', 'boundary:closed'), ('guard-broken:clear-key-nulls-identity-and-migration', 'risk:clear-key-nulls-identity-and-migration-boundary-broken')),
    'draft-generation-key-encoded-identity': ('draft generation keys lowercase and URL-encode the identity', ('guard:draft-generation-key-encoded-identity', 'boundary:closed'), ('guard-broken:draft-generation-key-encoded-identity', 'risk:draft-generation-key-encoded-identity-boundary-broken')),
    'draft-generation-safe-nonnegative': ('stored draft generations must be safe nonnegative integers', ('guard:draft-generation-safe-nonnegative', 'boundary:closed'), ('guard-broken:draft-generation-safe-nonnegative', 'risk:draft-generation-safe-nonnegative-boundary-broken')),
    'device-entropy-zeroed-after-import': ('device HKDF entropy is zeroed after import attempt', ('guard:device-entropy-zeroed-after-import', 'boundary:closed'), ('guard-broken:device-entropy-zeroed-after-import', 'risk:device-entropy-zeroed-after-import-boundary-broken')),
    'device-key-first-write-winner-reread': ('device key persistence uses add and rereads the first-write winner after conflict', ('guard:device-key-first-write-winner-reread', 'boundary:closed'), ('guard-broken:device-key-first-write-winner-reread', 'risk:device-key-first-write-winner-reread-boundary-broken')),
    'device-key-delete-all-generations-close': ('device key deletion removes every generation-prefixed key and closes the database', ('guard:device-key-delete-all-generations-close', 'boundary:closed'), ('guard-broken:device-key-delete-all-generations-close', 'risk:device-key-delete-all-generations-close-boundary-broken')),
    'identity-generation-max-memory-durable': ('identity generation is the maximum of memory and durable generations', ('guard:identity-generation-max-memory-durable', 'boundary:closed'), ('guard-broken:identity-generation-max-memory-durable', 'risk:identity-generation-max-memory-durable-boundary-broken')),
    'device-key-waits-deletion-rechecks-active-generation': ('device key loading waits for deletion and rejects stale inactive generations', ('guard:device-key-waits-deletion-rechecks-active-generation', 'boundary:closed'), ('guard-broken:device-key-waits-deletion-rechecks-active-generation', 'risk:device-key-waits-deletion-rechecks-active-generation-boundary-broken')),
    'draft-hkdf-binds-identity-generation': ('draft key derivation binds lowercase identity and generation in HKDF info', ('guard:draft-hkdf-binds-identity-generation', 'boundary:closed'), ('guard-broken:draft-hkdf-binds-identity-generation', 'risk:draft-hkdf-binds-identity-generation-boundary-broken')),
    'fallback-material-random-zeroed': ('fallback draft material is random thirty-two bytes and the source bytes are zeroed', ('guard:fallback-material-random-zeroed', 'boundary:closed'), ('guard-broken:fallback-material-random-zeroed', 'risk:fallback-material-random-zeroed-boundary-broken')),
    'retire-closes-handles-clears-keys': ('retiring an identity closes handles clears key material caches and queues device deletion', ('guard:retire-closes-handles-clears-keys', 'boundary:closed'), ('guard-broken:retire-closes-handles-clears-keys', 'risk:retire-closes-handles-clears-keys-boundary-broken')),
})


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return f"model71[{s.case}, facts={s.facts}, outcome={s.outcome}]"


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
        action="commit the modeled Wave 128A production boundary",
    )
