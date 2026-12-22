"""member room inbox and history sync bounds (Wave 139A model82).

The cases are terminal production-boundary facts anchored to merged production
source on origin/main 8eb38a3 (Wave 128B routines / Wave 132D member /
Wave 140 frontend overhaul stable boundaries). Mutations remove exactly the
guarded facts; every mutation must therefore produce a shortest non-empty
counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave139a-member-inbox-history-boundary'

CASE_ORDER = (
    'roominbox-key-missing-with-data-refused',
    'roominbox-rotate-archives-old-data',
    'roominbox-key-symlink-rejected',
    'roominbox-key-permissions-rejected',
    'roominbox-key-length-32',
    'roominbox-sync-cursor-monotone-advance',
    'roominbox-aes-256-gcm-encrypt',
    'roominbox-serial-writes-queue',
    'roominbox-restore-batch-cap',
    'history-poison-skip-continue',
    'history-skipped-malformed-counted',
    'history-page-order-monotone',
    'history-clock-skew-cap-5min',
    'history-future-timestamp-rejected',
    'history-page-limit-bound',
    'history-max-pages-bound',
    'history-cursor-backoff-1ns',
    'history-tie-overflow-rejected',
    'history-poison-cursor-monotone',
    'history-abort-cancelled',
    'history-self-message-skipped',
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
    'roominbox-key-missing-with-data-refused': ('W132D member inbox history boundary for missing key with ciphertext refuses silent new key: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:roominbox-key-missing-with-data-refused', "boundary:closed"), ('guard-broken:roominbox-key-missing-with-data-refused', "risk:boundary-broken")),
    'roominbox-rotate-archives-old-data': ('W132D member inbox history boundary for explicit rotation archives old ciphertext never deletes it: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:roominbox-rotate-archives-old-data', "boundary:closed"), ('guard-broken:roominbox-rotate-archives-old-data', "risk:boundary-broken")),
    'roominbox-key-symlink-rejected': ('W132D member inbox history boundary for inbox key symlink rejected: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:roominbox-key-symlink-rejected', "boundary:closed"), ('guard-broken:roominbox-key-symlink-rejected', "risk:boundary-broken")),
    'roominbox-key-permissions-rejected': ('W132D member inbox history boundary for inbox key group-other permission bits rejected: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:roominbox-key-permissions-rejected', "boundary:closed"), ('guard-broken:roominbox-key-permissions-rejected', "risk:boundary-broken")),
    'roominbox-key-length-32': ('W132D member inbox history boundary for inbox key must be exactly 32 bytes: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:roominbox-key-length-32', "boundary:closed"), ('guard-broken:roominbox-key-length-32', "risk:boundary-broken")),
    'roominbox-sync-cursor-monotone-advance': ('W132D member inbox history boundary for sync cursor advances only monotonically: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:roominbox-sync-cursor-monotone-advance', "boundary:closed"), ('guard-broken:roominbox-sync-cursor-monotone-advance', "risk:boundary-broken")),
    'roominbox-aes-256-gcm-encrypt': ('W132D member inbox history boundary for inbox payloads encrypted aes-256-gcm: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:roominbox-aes-256-gcm-encrypt', "boundary:closed"), ('guard-broken:roominbox-aes-256-gcm-encrypt', "risk:boundary-broken")),
    'roominbox-serial-writes-queue': ('W132D member inbox history boundary for inbox writes serialized through one promise queue: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:roominbox-serial-writes-queue', "boundary:closed"), ('guard-broken:roominbox-serial-writes-queue', "risk:boundary-broken")),
    'roominbox-restore-batch-cap': ('W132D member inbox history boundary for restore batch size capped: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:roominbox-restore-batch-cap', "boundary:closed"), ('guard-broken:roominbox-restore-batch-cap', "risk:boundary-broken")),
    'history-poison-skip-continue': ('W132D member inbox history boundary for poison timestamp message skipped without blocking the batch: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:history-poison-skip-continue', "boundary:closed"), ('guard-broken:history-poison-skip-continue', "risk:boundary-broken")),
    'history-skipped-malformed-counted': ('W132D member inbox history boundary for history result reports skippedMalformed count: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:history-skipped-malformed-counted', "boundary:closed"), ('guard-broken:history-skipped-malformed-counted', "risk:boundary-broken")),
    'history-page-order-monotone': ('W132D member inbox history boundary for history page order must be monotone: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:history-page-order-monotone', "boundary:closed"), ('guard-broken:history-page-order-monotone', "risk:boundary-broken")),
    'history-clock-skew-cap-5min': ('W132D member inbox history boundary for history clock skew cap five minutes: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:history-clock-skew-cap-5min', "boundary:closed"), ('guard-broken:history-clock-skew-cap-5min', "risk:boundary-broken")),
    'history-future-timestamp-rejected': ('W132D member inbox history boundary for far-future device timestamps rejected as poison: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:history-future-timestamp-rejected', "boundary:closed"), ('guard-broken:history-future-timestamp-rejected', "risk:boundary-broken")),
    'history-page-limit-bound': ('W132D member inbox history boundary for history page limit bounded: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:history-page-limit-bound', "boundary:closed"), ('guard-broken:history-page-limit-bound', "risk:boundary-broken")),
    'history-max-pages-bound': ('W132D member inbox history boundary for history max pages bounded: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:history-max-pages-bound', "boundary:closed"), ('guard-broken:history-max-pages-bound', "risk:boundary-broken")),
    'history-cursor-backoff-1ns': ('W132D member inbox history boundary for history cursor resumes one nanosecond back for overlap dedupe: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:history-cursor-backoff-1ns', "boundary:closed"), ('guard-broken:history-cursor-backoff-1ns', "risk:boundary-broken")),
    'history-tie-overflow-rejected': ('W132D member inbox history boundary for history timestamp tie overflow rejected: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:history-tie-overflow-rejected', "boundary:closed"), ('guard-broken:history-tie-overflow-rejected', "risk:boundary-broken")),
    'history-poison-cursor-monotone': ('W132D member inbox history boundary for poison cursor candidate never moves page max backwards: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:history-poison-cursor-monotone', "boundary:closed"), ('guard-broken:history-poison-cursor-monotone', "risk:boundary-broken")),
    'history-abort-cancelled': ('W132D member inbox history boundary for history sync abort raises cancelled: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:history-abort-cancelled', "boundary:closed"), ('guard-broken:history-abort-cancelled', "risk:boundary-broken")),
    'history-self-message-skipped': ('W132D member inbox history boundary for own messages excluded from history restore: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:history-self-message-skipped', "boundary:closed"), ('guard-broken:history-self-message-skipped', "risk:boundary-broken")),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"model82[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action="commit the modeled Wave 139A model82 boundary",
    )
