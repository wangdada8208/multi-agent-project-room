"""Wave 148A model85 frontend encrypted local preferences and assistant health bounds.

Terminal production-boundary facts anchored to merged production source on
origin/main 9c2e5b1 (Wave 144C 619a76f frontend local preference/archive/quiet/assistant-health hardening).
Mutations remove exactly the guarded facts; every mutation must therefore
produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave148a-frontend144c-localprefs-health-boundary'

CASE_ORDER = (
    'localprefs-closed-kind-enum',
    'localprefs-forbidden-plaintext-keys',
    'localprefs-clean-id-bound',
    'localprefs-safe-nonnegative-times',
    'localprefs-singleton-key-scoped',
    'localprefs-max-records-200',
    'localprefs-scope-suffix-isolation',
    'localprefs-put-no-material-no-write',
    'localprefs-secure-generation-zero',
    'localprefs-get-no-material-empty',
    'securetext-aesgcm-random-record',
    'securetext-close-zeroes-key',
    'localprefs-no-network',
    'archiveprefs-no-network',
    'archive-plain-material-user-scope',
    'archive-xmtp-unlocked-identity-stable',
    'archive-reads-only-stored-relevant',
    'archive-done-exact-room-kind',
    'archive-write-preserves-other-prefs',
    'archive-write-fails-closed',
    'archive-done-record-minimal',
    'quiet-duration-and-sentinel',
    'quiet-active-strict-future',
    'quiet-mode-label-exhaustive',
    'quiet-open-clear-only-older-sentinel',
    'health-stale-threshold-three-minutes',
    'health-parse-invalid-null',
    'health-online-future-empty',
    'health-online-duration-boundaries',
    'health-fresh-label',
    'health-stale-label',
    'health-no-undefined-fallback',
    'health-join-separator',
    'inspector-health-locked-suppressed',
    'inspector-health-activity-fallback',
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
    'localprefs-closed-kind-enum': ('W148A frontend boundary for local preference kinds are a closed enum that includes quiet and done without accepting arbitrary strings: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:localprefs-closed-kind-enum', 'boundary:closed'), ('guard-broken:localprefs-closed-kind-enum', 'risk:boundary-broken')),
    'localprefs-forbidden-plaintext-keys': ('W148A frontend boundary for local preference records reject every plaintext body, excerpt, content, room-name, and title carrier key: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:localprefs-forbidden-plaintext-keys', 'boundary:closed'), ('guard-broken:localprefs-forbidden-plaintext-keys', 'risk:boundary-broken')),
    'localprefs-clean-id-bound': ('W148A frontend boundary for local preference room and message ids must be non-empty and at most 160 characters: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:localprefs-clean-id-bound', 'boundary:closed'), ('guard-broken:localprefs-clean-id-bound', 'risk:boundary-broken')),
    'localprefs-safe-nonnegative-times': ('W148A frontend boundary for local preference timestamps and due times must be safe non-negative integers: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:localprefs-safe-nonnegative-times', 'boundary:closed'), ('guard-broken:localprefs-safe-nonnegative-times', 'risk:boundary-broken')),
    'localprefs-singleton-key-scoped': ('W148A frontend boundary for pin, home-pin, quiet, and recovery preferences are singleton records scoped to their room: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:localprefs-singleton-key-scoped', 'boundary:closed'), ('guard-broken:localprefs-singleton-key-scoped', 'risk:boundary-broken')),
    'localprefs-max-records-200': ('W148A frontend boundary for local preference normalization caps retained records at two hundred: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:localprefs-max-records-200', 'boundary:closed'), ('guard-broken:localprefs-max-records-200', 'risk:boundary-broken')),
    'localprefs-scope-suffix-isolation': ('W148A frontend boundary for local preferences are encrypted under a room id suffixed with -localprefs so drafts and preferences cannot read each other: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:localprefs-scope-suffix-isolation', 'boundary:closed'), ('guard-broken:localprefs-scope-suffix-isolation', 'risk:boundary-broken')),
    'localprefs-put-no-material-no-write': ('W148A frontend boundary for a local preference write without key material returns before touching storage: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:localprefs-put-no-material-no-write', 'boundary:closed'), ('guard-broken:localprefs-put-no-material-no-write', 'risk:boundary-broken')),
    'localprefs-secure-generation-zero': ('W148A frontend boundary for local preference reads and writes use the secure-text encrypted draft format at preference generation zero: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:localprefs-secure-generation-zero', 'boundary:closed'), ('guard-broken:localprefs-secure-generation-zero', 'risk:boundary-broken')),
    'localprefs-get-no-material-empty': ('W148A frontend boundary for a local preference read without key material returns an empty set rather than plaintext or an error: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:localprefs-get-no-material-empty', 'boundary:closed'), ('guard-broken:localprefs-get-no-material-empty', 'risk:boundary-broken')),
    'securetext-aesgcm-random-record': ('W148A frontend boundary for secure local text writes a random twelve-byte IV and stores only the versioned AES-GCM iv/ciphertext record: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:securetext-aesgcm-random-record', 'boundary:closed'), ('guard-broken:securetext-aesgcm-random-record', 'risk:boundary-broken')),
    'securetext-close-zeroes-key': ('W148A frontend boundary for closing the secure-text handle zeroes the derived encryption key copy: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:securetext-close-zeroes-key', 'boundary:closed'), ('guard-broken:securetext-close-zeroes-key', 'risk:boundary-broken')),
    'localprefs-no-network': ('W148A frontend boundary for the local preference storage module contains no fetch, apiFetch, or XMLHttpRequest path that could send plaintext to the server: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:localprefs-no-network', 'boundary:closed'), ('guard-broken:localprefs-no-network', 'risk:boundary-broken')),
    'archiveprefs-no-network': ('W148A frontend boundary for the home archive preference module contains no network path and therefore cannot leak archive or quiet plaintext: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:archiveprefs-no-network', 'boundary:closed'), ('guard-broken:archiveprefs-no-network', 'risk:boundary-broken')),
    'archive-plain-material-user-scope': ('W148A frontend boundary for unencrypted-room archive preferences use device-derived material scoped to the local user id: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:archive-plain-material-user-scope', 'boundary:closed'), ('guard-broken:archive-plain-material-user-scope', 'risk:boundary-broken')),
    'archive-xmtp-unlocked-identity-stable': ('W148A frontend boundary for encrypted-room archive writes fail closed unless the XMTP identity and key remain unlocked and stable during resolution: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:archive-xmtp-unlocked-identity-stable', 'boundary:closed'), ('guard-broken:archive-xmtp-unlocked-identity-stable', 'risk:boundary-broken')),
    'archive-reads-only-stored-relevant': ('W148A frontend boundary for home archive reads decrypt only rooms that already have a local encrypted preference record: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:archive-reads-only-stored-relevant', 'boundary:closed'), ('guard-broken:archive-reads-only-stored-relevant', 'risk:boundary-broken')),
    'archive-done-exact-room-kind': ('W148A frontend boundary for a room appears in the archive only when its own decrypted done record is present: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:archive-done-exact-room-kind', 'boundary:closed'), ('guard-broken:archive-done-exact-room-kind', 'risk:boundary-broken')),
    'archive-write-preserves-other-prefs': ('W148A frontend boundary for writing one room archive state preserves every unrelated local preference in that room scope: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:archive-write-preserves-other-prefs', 'boundary:closed'), ('guard-broken:archive-write-preserves-other-prefs', 'risk:boundary-broken')),
    'archive-write-fails-closed': ('W148A frontend boundary for home archive writes return false without a user or encryption material so the caller rolls back optimistic state: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:archive-write-fails-closed', 'boundary:closed'), ('guard-broken:archive-write-fails-closed', 'risk:boundary-broken')),
    'archive-done-record-minimal': ('W148A frontend boundary for the archive write stores only version, done kind, room id, and timestamp: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:archive-done-record-minimal', 'boundary:closed'), ('guard-broken:archive-done-record-minimal', 'risk:boundary-broken')),
    'quiet-duration-and-sentinel': ('W148A frontend boundary for quiet mode has exactly the one-hour duration and the far-future until-open sentinel: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:quiet-duration-and-sentinel', 'boundary:closed'), ('guard-broken:quiet-duration-and-sentinel', 'risk:boundary-broken')),
    'quiet-active-strict-future': ('W148A frontend boundary for a quiet room is active only when its due time is strictly in the future: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:quiet-active-strict-future', 'boundary:closed'), ('guard-broken:quiet-active-strict-future', 'risk:boundary-broken')),
    'quiet-mode-label-exhaustive': ('W148A frontend boundary for quiet labels exhaustively cover sentinel, timed, and inactive states without an undefined fallback: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:quiet-mode-label-exhaustive', 'boundary:closed'), ('guard-broken:quiet-mode-label-exhaustive', 'risk:boundary-broken')),
    'quiet-open-clear-only-older-sentinel': ('W148A frontend boundary for until-open quiet is cleared only for a sentinel record written before the current room mount: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:quiet-open-clear-only-older-sentinel', 'boundary:closed'), ('guard-broken:quiet-open-clear-only-older-sentinel', 'risk:boundary-broken')),
    'health-stale-threshold-three-minutes': ('W148A frontend boundary for assistant health uses the exact three-minute stale threshold: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:health-stale-threshold-three-minutes', 'boundary:closed'), ('guard-broken:health-stale-threshold-three-minutes', 'risk:boundary-broken')),
    'health-parse-invalid-null': ('W148A frontend boundary for missing or unparsable health timestamps normalize to null instead of a fabricated time: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:health-parse-invalid-null', 'boundary:closed'), ('guard-broken:health-parse-invalid-null', 'risk:boundary-broken')),
    'health-online-future-empty': ('W148A frontend boundary for a missing or future online timestamp produces no online-duration claim: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:health-online-future-empty', 'boundary:closed'), ('guard-broken:health-online-future-empty', 'risk:boundary-broken')),
    'health-online-duration-boundaries': ('W148A frontend boundary for online duration classification covers sub-minute, minute, hour, and day ranges with explicit bounded branches: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:health-online-duration-boundaries', 'boundary:closed'), ('guard-broken:health-online-duration-boundaries', 'risk:boundary-broken')),
    'health-fresh-label': ('W148A frontend boundary for activity newer than the stale threshold is classified as just reported: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:health-fresh-label', 'boundary:closed'), ('guard-broken:health-fresh-label', 'risk:boundary-broken')),
    'health-stale-label': ('W148A frontend boundary for activity at or beyond the stale threshold is classified as not responding for over three minutes: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:health-stale-label', 'boundary:closed'), ('guard-broken:health-stale-label', 'risk:boundary-broken')),
    'health-no-undefined-fallback': ('W148A frontend boundary for assistant health always returns the joined string classification and has no undefined fallback path: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:health-no-undefined-fallback', 'boundary:closed'), ('guard-broken:health-no-undefined-fallback', 'risk:boundary-broken')),
    'health-join-separator': ('W148A frontend boundary for multiple health facts are joined with the exact middle-dot separator: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:health-join-separator', 'boundary:closed'), ('guard-broken:health-join-separator', 'risk:boundary-broken')),
    'inspector-health-locked-suppressed': ('W148A frontend boundary for a locked room suppresses assistant health text instead of exposing activity timing metadata: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:inspector-health-locked-suppressed', 'boundary:closed'), ('guard-broken:inspector-health-locked-suppressed', 'risk:boundary-broken')),
    'inspector-health-activity-fallback': ('W148A frontend boundary for assistant health prefers the latest activity timestamp and falls back only to the existing row update timestamp: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:inspector-health-activity-fallback', 'boundary:closed'), ('guard-broken:inspector-health-activity-fallback', 'risk:boundary-broken')),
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
