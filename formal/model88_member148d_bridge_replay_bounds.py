"""Wave 151A model88 bot-bridge bounded state reads and inbound replay bounds.
Terminal production-boundary facts anchored to merged production source on
origin/main dfbb7cb (Wave 148D 80da5d7 member boundary hardening plus Wave 150A PR #451).
Mutations remove exactly the guarded facts; every mutation must therefore
produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave151a-member148d-bridge-replay-boundary'

CASE_ORDER = (
    'bridge-state-open-nofollow',
    'bridge-state-fstat-regular-required',
    'bridge-state-private-mode-required',
    'bridge-state-fstat-size-cap-64kib',
    'bridge-state-read-buffer-max-plus-one',
    'bridge-state-positioned-chunk-read-same-fd',
    'bridge-state-read-count-type-and-bound-validated',
    'bridge-state-zero-read-eof-break',
    'bridge-state-total-actual-bytes',
    'bridge-state-growth-over-64kib-rejected',
    'bridge-state-parse-actual-read-window',
    'bridge-state-json-array-not-trusted',
    'bridge-state-parse-error-stable-no-partial-state',
    'bridge-state-close-finally',
    'bridge-identity-requires-two-private-keys',
    'bridge-identity-invalid-existing-refuses-before-create',
    'bridge-identity-create-exclusive-write',
    'bridge-identity-eexist-reloads-winner',
    'outbox-stat-regular-before-read',
    'outbox-nonfile-close-before-throw',
    'outbox-buffer-max-plus-one',
    'outbox-loop-remaining-bound',
    'outbox-read-count-validated',
    'outbox-close-finally',
    'outbox-over-cap-too-large-status',
    'outbox-ok-text-actual-byte-slice',
    'outbox-open-nofollow',
    'outbox-too-large-quarantined-rejected',
    'dedupe-default-capacity-2048',
    'dedupe-capacity-positive-integer',
    'dedupe-nonstring-empty-id-pass-through',
    'dedupe-repeat-id-rejected',
    'dedupe-first-id-accepted-and-stored',
    'dedupe-eviction-only-over-capacity',
    'dedupe-oldest-id-evicted-fifo',
    'dedupe-insert-then-bound-enforced',
    'dedupe-wired-before-inbound-side-effects',
    'dedupe-duplicate-return-precedes-persist-wake-exec',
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
    'bridge-state-open-nofollow': ('W151A model88 boundary for bridge state files are opened read-only with O_NOFOLLOW: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:bridge-state-open-nofollow', 'boundary:closed'), ('guard-broken:bridge-state-open-nofollow', 'risk:boundary-broken')),
    'bridge-state-fstat-regular-required': ('W151A model88 boundary for bridge state validation requires the opened inode to be a regular file: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:bridge-state-fstat-regular-required', 'boundary:closed'), ('guard-broken:bridge-state-fstat-regular-required', 'risk:boundary-broken')),
    'bridge-state-private-mode-required': ('W151A model88 boundary for bridge state validation rejects any group or other permission bits: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:bridge-state-private-mode-required', 'boundary:closed'), ('guard-broken:bridge-state-private-mode-required', 'risk:boundary-broken')),
    'bridge-state-fstat-size-cap-64kib': ('W151A model88 boundary for bridge state files over sixty-four KiB at fstat time are rejected: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:bridge-state-fstat-size-cap-64kib', 'boundary:closed'), ('guard-broken:bridge-state-fstat-size-cap-64kib', 'risk:boundary-broken')),
    'bridge-state-read-buffer-max-plus-one': ('W151A model88 boundary for bridge state reads allocate exactly sixty-four KiB plus one byte so overflow is observable: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:bridge-state-read-buffer-max-plus-one', 'boundary:closed'), ('guard-broken:bridge-state-read-buffer-max-plus-one', 'risk:boundary-broken')),
    'bridge-state-positioned-chunk-read-same-fd': ('W151A model88 boundary for bridge state bytes are read in bounded positioned chunks on the already validated file handle: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:bridge-state-positioned-chunk-read-same-fd', 'boundary:closed'), ('guard-broken:bridge-state-positioned-chunk-read-same-fd', 'risk:boundary-broken')),
    'bridge-state-read-count-type-and-bound-validated': ('W151A model88 boundary for every bridge state chunk byte count must be an integer within the remaining buffer bound: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:bridge-state-read-count-type-and-bound-validated', 'boundary:closed'), ('guard-broken:bridge-state-read-count-type-and-bound-validated', 'risk:boundary-broken')),
    'bridge-state-zero-read-eof-break': ('W151A model88 boundary for a zero-byte bridge state read ends the bounded chunk loop as end-of-file: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:bridge-state-zero-read-eof-break', 'boundary:closed'), ('guard-broken:bridge-state-zero-read-eof-break', 'risk:boundary-broken')),
    'bridge-state-total-actual-bytes': ('W151A model88 boundary for bridge state loading counts only bytes actually returned by the file-handle reads: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:bridge-state-total-actual-bytes', 'boundary:closed'), ('guard-broken:bridge-state-total-actual-bytes', 'risk:boundary-broken')),
    'bridge-state-growth-over-64kib-rejected': ('W151A model88 boundary for a bridge state file that grows after fstat is still rejected once actual bytes exceed sixty-four KiB: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:bridge-state-growth-over-64kib-rejected', 'boundary:closed'), ('guard-broken:bridge-state-growth-over-64kib-rejected', 'risk:boundary-broken')),
    'bridge-state-parse-actual-read-window': ('W151A model88 boundary for bridge state JSON parsing uses exactly the actual read window rather than the fstat size: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:bridge-state-parse-actual-read-window', 'boundary:closed'), ('guard-broken:bridge-state-parse-actual-read-window', 'risk:boundary-broken')),
    'bridge-state-json-array-not-trusted': ('W151A model88 boundary for bridge state JSON arrays and non-objects degrade to an empty object instead of trusted state: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:bridge-state-json-array-not-trusted', 'boundary:closed'), ('guard-broken:bridge-state-json-array-not-trusted', 'risk:boundary-broken')),
    'bridge-state-parse-error-stable-no-partial-state': ('W151A model88 boundary for bridge state parse and read errors collapse to the stable state-read failure rather than partial trusted state: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:bridge-state-parse-error-stable-no-partial-state', 'boundary:closed'), ('guard-broken:bridge-state-parse-error-stable-no-partial-state', 'risk:boundary-broken')),
    'bridge-state-close-finally': ('W151A model88 boundary for the opened bridge state handle closes in a finally path after validation reading and parsing: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:bridge-state-close-finally', 'boundary:closed'), ('guard-broken:bridge-state-close-finally', 'risk:boundary-broken')),
    'bridge-identity-requires-two-private-keys': ('W151A model88 boundary for a persisted bridge identity is reused only when both wallet and database encryption keys have private-key shape: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:bridge-identity-requires-two-private-keys', 'boundary:closed'), ('guard-broken:bridge-identity-requires-two-private-keys', 'risk:boundary-broken')),
    'bridge-identity-invalid-existing-refuses-before-create': ('W151A model88 boundary for an invalid existing bridge identity fails closed before any replacement identity can be generated: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:bridge-identity-invalid-existing-refuses-before-create', 'boundary:closed'), ('guard-broken:bridge-identity-invalid-existing-refuses-before-create', 'risk:boundary-broken')),
    'bridge-identity-create-exclusive-write': ('W151A model88 boundary for a new bridge identity is written with the secure exclusive-create primitive: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:bridge-identity-create-exclusive-write', 'boundary:closed'), ('guard-broken:bridge-identity-create-exclusive-write', 'risk:boundary-broken')),
    'bridge-identity-eexist-reloads-winner': ('W151A model88 boundary for an exclusive-create EEXIST race reloads the winning identity instead of overwriting it: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:bridge-identity-eexist-reloads-winner', 'boundary:closed'), ('guard-broken:bridge-identity-eexist-reloads-winner', 'risk:boundary-broken')),
    'outbox-stat-regular-before-read': ('W151A model88 boundary for outbox reading validates the opened handle as a regular file before reading bytes: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:outbox-stat-regular-before-read', 'boundary:closed'), ('guard-broken:outbox-stat-regular-before-read', 'risk:boundary-broken')),
    'outbox-nonfile-close-before-throw': ('W151A model88 boundary for a non-file outbox handle is closed before the unsafe-file error escapes: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:outbox-nonfile-close-before-throw', 'boundary:closed'), ('guard-broken:outbox-nonfile-close-before-throw', 'risk:boundary-broken')),
    'outbox-buffer-max-plus-one': ('W151A model88 boundary for outbox reads allocate maxBytes plus one so overflow is observable: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:outbox-buffer-max-plus-one', 'boundary:closed'), ('guard-broken:outbox-buffer-max-plus-one', 'risk:boundary-broken')),
    'outbox-loop-remaining-bound': ('W151A model88 boundary for each outbox chunk read is bounded by the remaining capacity in the preallocated buffer: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:outbox-loop-remaining-bound', 'boundary:closed'), ('guard-broken:outbox-loop-remaining-bound', 'risk:boundary-broken')),
    'outbox-read-count-validated': ('W151A model88 boundary for every outbox chunk byte count must be an integer within the remaining buffer bound: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:outbox-read-count-validated', 'boundary:closed'), ('guard-broken:outbox-read-count-validated', 'risk:boundary-broken')),
    'outbox-close-finally': ('W151A model88 boundary for the opened outbox handle closes in a finally path even when a chunk read fails: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:outbox-close-finally', 'boundary:closed'), ('guard-broken:outbox-close-finally', 'risk:boundary-broken')),
    'outbox-over-cap-too-large-status': ('W151A model88 boundary for an outbox file whose actual bytes exceed maxBytes returns the explicit too_large status: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:outbox-over-cap-too-large-status', 'boundary:closed'), ('guard-broken:outbox-over-cap-too-large-status', 'risk:boundary-broken')),
    'outbox-ok-text-actual-byte-slice': ('W151A model88 boundary for a successful bounded outbox read decodes only the actual byte count returned by the reads: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:outbox-ok-text-actual-byte-slice', 'boundary:closed'), ('guard-broken:outbox-ok-text-actual-byte-slice', 'risk:boundary-broken')),
    'outbox-open-nofollow': ('W151A model88 boundary for outbox files are opened read-only with O_NOFOLLOW: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:outbox-open-nofollow', 'boundary:closed'), ('guard-broken:outbox-open-nofollow', 'risk:boundary-broken')),
    'outbox-too-large-quarantined-rejected': ('W151A model88 boundary for an over-cap outbox artifact is renamed into quarantine instead of being sent: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:outbox-too-large-quarantined-rejected', 'boundary:closed'), ('guard-broken:outbox-too-large-quarantined-rejected', 'risk:boundary-broken')),
    'dedupe-default-capacity-2048': ('W151A model88 boundary for the inbound protocol-message dedupe window defaults to exactly 2048 entries: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:dedupe-default-capacity-2048', 'boundary:closed'), ('guard-broken:dedupe-default-capacity-2048', 'risk:boundary-broken')),
    'dedupe-capacity-positive-integer': ('W151A model88 boundary for custom inbound dedupe capacity must be a positive integer: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:dedupe-capacity-positive-integer', 'boundary:closed'), ('guard-broken:dedupe-capacity-positive-integer', 'risk:boundary-broken')),
    'dedupe-nonstring-empty-id-pass-through': ('W151A model88 boundary for missing empty or non-string message ids pass through because they cannot be deduplicated: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:dedupe-nonstring-empty-id-pass-through', 'boundary:closed'), ('guard-broken:dedupe-nonstring-empty-id-pass-through', 'risk:boundary-broken')),
    'dedupe-repeat-id-rejected': ('W151A model88 boundary for an already retained inbound protocol message id is rejected as a duplicate: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:dedupe-repeat-id-rejected', 'boundary:closed'), ('guard-broken:dedupe-repeat-id-rejected', 'risk:boundary-broken')),
    'dedupe-first-id-accepted-and-stored': ('W151A model88 boundary for the first occurrence of an inbound protocol message id is stored and accepted: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:dedupe-first-id-accepted-and-stored', 'boundary:closed'), ('guard-broken:dedupe-first-id-accepted-and-stored', 'risk:boundary-broken')),
    'dedupe-eviction-only-over-capacity': ('W151A model88 boundary for inbound dedupe eviction runs only after the retained set exceeds its configured capacity: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:dedupe-eviction-only-over-capacity', 'boundary:closed'), ('guard-broken:dedupe-eviction-only-over-capacity', 'risk:boundary-broken')),
    'dedupe-oldest-id-evicted-fifo': ('W151A model88 boundary for inbound dedupe evicts the oldest inserted protocol message id first: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:dedupe-oldest-id-evicted-fifo', 'boundary:closed'), ('guard-broken:dedupe-oldest-id-evicted-fifo', 'risk:boundary-broken')),
    'dedupe-insert-then-bound-enforced': ('W151A model88 boundary for every new inbound id insertion is immediately followed by the bounded-window eviction check: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:dedupe-insert-then-bound-enforced', 'boundary:closed'), ('guard-broken:dedupe-insert-then-bound-enforced', 'risk:boundary-broken')),
    'dedupe-wired-before-inbound-side-effects': ('W151A model88 boundary for the live inbound path constructs the dedupe window and consults it before any message side effect: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:dedupe-wired-before-inbound-side-effects', 'boundary:closed'), ('guard-broken:dedupe-wired-before-inbound-side-effects', 'risk:boundary-broken')),
    'dedupe-duplicate-return-precedes-persist-wake-exec': ('W151A model88 boundary for a duplicate inbound id returns before persistence wake callbacks or exec side effects can run: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:dedupe-duplicate-return-precedes-persist-wake-exec', 'boundary:closed'), ('guard-broken:dedupe-duplicate-return-precedes-persist-wake-exec', 'risk:boundary-broken')),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"model88[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action='commit the modeled Wave 151A model88 bridge replay boundary',
    )
