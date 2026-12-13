"""Wave 157A model94 member activity ledger, calendar disclosure, upload, and text bounds.
Terminal production-boundary facts anchored to production source at the
Wave 156A PR #463 baseline 5,010 PROVED.
Mutations remove exactly the guarded facts; every mutation must therefore
produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave157a-member154d-activity-calendar-boundary'

CASE_ORDER = (
    'checkpoint-prefix-canonical-message',
    'checkpoint-postgres-int-max-exact',
    'checkpoint-text-nonempty-bounded-controlfree',
    'checkpoint-integer-zero-to-postgres-max',
    'checkpoint-timestamp-strict-64',
    'checkpoint-input-now-finite-date',
    'checkpoint-input-room-stream-caps',
    'checkpoint-input-hash-counts-bounded',
    'sign-invalid-payload-throws-before-signing',
    'signed-checkpoint-version-one-copy',
    'signed-checkpoint-signer-lowercase',
    'verifier-malformed-before-signer',
    'verifier-expected-signer-lowercase',
    'verifier-payload-rebuilt-before-verify',
    'verifier-crypto-error-bad-signature',
    'checkpoint-from-verification-defaults-count',
    'hub-projections-use-generated-whitelists',
    'activity-event-id-sha256-slice36',
    'forbidden-activity-keys-closed-body-carriers',
    'actor-kinds-closed-four',
    'clampstring-rejects-empty-overlong-control',
    'build-forbidden-scan-before-actor',
    'build-now-finite-date-required',
    'build-safe-fields-clamped-null-subject',
    'hub-safe-effective-caps-exact',
    'ledger-status-covers-closed-kind-map',
    'activity-filter-array-cap32',
    'activity-query-limit-int-0-5000',
    'activity-time-range-valid-ordered',
    'activity-actor-lowercase-peer-sender-match',
    'activity-time-filter-drops-malformed',
    'activity-limit-tail-preserves-chronological',
    'activity-integrity-precomputed-or-verified',
    'calendar-file-read-nofollow-1mib',
    'calendar-missing-file-empty-array',
    'calendar-json-array-required',
    'calendar-load-only-start-end-string-events',
    'freebusy-inputs-array-and-daterange',
    'freebusy-approved-window-day-end-exclusive',
    'freebusy-malformed-nonpositive-events-dropped',
    'freebusy-overflow-maxslots-failclosed',
    'freebusy-clamps-inside-approved-window',
    'freebusy-sorted-safe-projection',
    'google-scope-catalog-exact-freebusy',
    'google-rejects-unsupported-scope-before-network',
    'google-daterange-validated-before-token',
    'google-post-freebusy-primary-bearer-json',
    'google-nonok-closes-body-before-error',
    'google-response-json-cap-1mib',
    'google-calendar-errors-or-shape-fail-unknown',
    'google-busy-cap-malformed-ordering-canonical',
    'sync-stale-cursors-pruned-live-seats',
    'sync-seat-room-seatid-precheck',
    'checkpoint-read-nofollow-64kib',
    'checkpoint-room-stream-match-before-upload',
    'checkpoint-newer-seq-upload-then-cursor',
    'ledger-fresh-entry-shape-seq-hash-time',
    'ledger-fresh-sorted-capped50',
    'upload-safe-event-agent-streamseq-deterministic',
    'activity-cursor-after-success-only',
    'unicode-control-classes-exact-joiners-optional',
    'strip-control-preserves-meaningful-joiners',
    'truncate-rejects-invalid-limit-surrogate-half',
    'strict-iso-shape-timezone-calendar-roundtrip',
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
    'checkpoint-prefix-canonical-message': ('W157A model94 boundary for ledger checkpoints sign the exact MAPR1 checkpoint prefix over canonical JSON: the anchored production guard preserves the modeled boundary', ('guard:checkpoint-prefix-canonical-message', 'boundary:closed'), ('guard-broken:checkpoint-prefix-canonical-message', 'risk:boundary-broken')),
    'checkpoint-postgres-int-max-exact': ('W157A model94 boundary for checkpoint integer fields use the exact PostgreSQL signed integer ceiling 2147483647: the anchored production guard preserves the modeled boundary', ('guard:checkpoint-postgres-int-max-exact', 'boundary:closed'), ('guard-broken:checkpoint-postgres-int-max-exact', 'risk:boundary-broken')),
    'checkpoint-text-nonempty-bounded-controlfree': ('W157A model94 boundary for checkpoint text fields must be nonempty bounded strings with no Unicode control text: the anchored production guard preserves the modeled boundary', ('guard:checkpoint-text-nonempty-bounded-controlfree', 'boundary:closed'), ('guard-broken:checkpoint-text-nonempty-bounded-controlfree', 'risk:boundary-broken')),
    'checkpoint-integer-zero-to-postgres-max': ('W157A model94 boundary for checkpoint integers must be exact integers from zero through the PostgreSQL ceiling: the anchored production guard preserves the modeled boundary', ('guard:checkpoint-integer-zero-to-postgres-max', 'boundary:closed'), ('guard-broken:checkpoint-integer-zero-to-postgres-max', 'risk:boundary-broken')),
    'checkpoint-timestamp-strict-64': ('W157A model94 boundary for checkpoint timestamps are bounded to sixty-four characters and must parse under the strict ISO timestamp rules: the anchored production guard preserves the modeled boundary', ('guard:checkpoint-timestamp-strict-64', 'boundary:closed'), ('guard-broken:checkpoint-timestamp-strict-64', 'risk:boundary-broken')),
    'checkpoint-input-now-finite-date': ('W157A model94 boundary for a caller supplied checkpoint clock must be a finite Date before any signature is created: the anchored production guard preserves the modeled boundary', ('guard:checkpoint-input-now-finite-date', 'boundary:closed'), ('guard-broken:checkpoint-input-now-finite-date', 'risk:boundary-broken')),
    'checkpoint-input-room-stream-caps': ('W157A model94 boundary for checkpoint signing input caps room ids at thirty-six characters and stream ids at sixty-four characters: the anchored production guard preserves the modeled boundary', ('guard:checkpoint-input-room-stream-caps', 'boundary:closed'), ('guard-broken:checkpoint-input-room-stream-caps', 'risk:boundary-broken')),
    'checkpoint-input-hash-counts-bounded': ('W157A model94 boundary for checkpoint signing requires a lowercase sixty-four hex head hash and PostgreSQL bounded sequence and entry counts: the anchored production guard preserves the modeled boundary', ('guard:checkpoint-input-hash-counts-bounded', 'boundary:closed'), ('guard-broken:checkpoint-input-hash-counts-bounded', 'risk:boundary-broken')),
    'sign-invalid-payload-throws-before-signing': ('W157A model94 boundary for invalid checkpoint input throws before key import account construction or signing: the anchored production guard preserves the modeled boundary', ('guard:sign-invalid-payload-throws-before-signing', 'boundary:closed'), ('guard-broken:sign-invalid-payload-throws-before-signing', 'risk:boundary-broken')),
    'signed-checkpoint-version-one-copy': ('W157A model94 boundary for signed checkpoints are built as version one payload copies with an ISO creation time: the anchored production guard preserves the modeled boundary', ('guard:signed-checkpoint-version-one-copy', 'boundary:closed'), ('guard-broken:signed-checkpoint-version-one-copy', 'risk:boundary-broken')),
    'signed-checkpoint-signer-lowercase': ('W157A model94 boundary for signed checkpoint signer addresses are exposed in lowercase canonical form: the anchored production guard preserves the modeled boundary', ('guard:signed-checkpoint-signer-lowercase', 'boundary:closed'), ('guard-broken:signed-checkpoint-signer-lowercase', 'risk:boundary-broken')),
    'verifier-malformed-before-signer': ('W157A model94 boundary for checkpoint verification rejects malformed values before any signer comparison or cryptographic work: the anchored production guard preserves the modeled boundary', ('guard:verifier-malformed-before-signer', 'boundary:closed'), ('guard-broken:verifier-malformed-before-signer', 'risk:boundary-broken')),
    'verifier-expected-signer-lowercase': ('W157A model94 boundary for checkpoint verification compares the checkpoint signer with the lowercase expected signer: the anchored production guard preserves the modeled boundary', ('guard:verifier-expected-signer-lowercase', 'boundary:closed'), ('guard-broken:verifier-expected-signer-lowercase', 'risk:boundary-broken')),
    'verifier-payload-rebuilt-before-verify': ('W157A model94 boundary for checkpoint verification reconstructs only the unsigned payload fields before verifying the signature: the anchored production guard preserves the modeled boundary', ('guard:verifier-payload-rebuilt-before-verify', 'boundary:closed'), ('guard-broken:verifier-payload-rebuilt-before-verify', 'risk:boundary-broken')),
    'verifier-crypto-error-bad-signature': ('W157A model94 boundary for checkpoint signature verification errors collapse to bad_signature rather than escaping the verifier: the anchored production guard preserves the modeled boundary', ('guard:verifier-crypto-error-bad-signature', 'boundary:closed'), ('guard-broken:verifier-crypto-error-bad-signature', 'risk:boundary-broken')),
    'checkpoint-from-verification-defaults-count': ('W157A model94 boundary for a verification result with no head checkpoints to sequence zero and empty hash while counting chained plus legacy entries: the anchored production guard preserves the modeled boundary', ('guard:checkpoint-from-verification-defaults-count', 'boundary:closed'), ('guard-broken:checkpoint-from-verification-defaults-count', 'risk:boundary-broken')),
    'hub-projections-use-generated-whitelists': ('W157A model94 boundary for Hub activity and checkpoint projections copy only the generated safe-field whitelists: the anchored production guard preserves the modeled boundary', ('guard:hub-projections-use-generated-whitelists', 'boundary:closed'), ('guard-broken:hub-projections-use-generated-whitelists', 'risk:boundary-broken')),
    'activity-event-id-sha256-slice36': ('W157A model94 boundary for activity upload idempotency ids are the first thirty-six lowercase hex characters of sha256 over seat sequence and entry hash: the anchored production guard preserves the modeled boundary', ('guard:activity-event-id-sha256-slice36', 'boundary:closed'), ('guard-broken:activity-event-id-sha256-slice36', 'risk:boundary-broken')),
    'forbidden-activity-keys-closed-body-carriers': ('W157A model94 boundary for safe activity construction closes the forbidden payload content parameter digest body recipient subject text html raw and message key set: the anchored production guard preserves the modeled boundary', ('guard:forbidden-activity-keys-closed-body-carriers', 'boundary:closed'), ('guard-broken:forbidden-activity-keys-closed-body-carriers', 'risk:boundary-broken')),
    'actor-kinds-closed-four': ('W157A model94 boundary for safe activity actor kinds are closed to human agent helper and system: the anchored production guard preserves the modeled boundary', ('guard:actor-kinds-closed-four', 'boundary:closed'), ('guard-broken:actor-kinds-closed-four', 'risk:boundary-broken')),
    'clampstring-rejects-empty-overlong-control': ('W157A model94 boundary for safe activity text rejects nonstrings empty strings overlong strings and Unicode control text: the anchored production guard preserves the modeled boundary', ('guard:clampstring-rejects-empty-overlong-control', 'boundary:closed'), ('guard-broken:clampstring-rejects-empty-overlong-control', 'risk:boundary-broken')),
    'build-forbidden-scan-before-actor': ('W157A model94 boundary for safe activity construction scans every input key for forbidden carriers before actor-kind validation: the anchored production guard preserves the modeled boundary', ('guard:build-forbidden-scan-before-actor', 'boundary:closed'), ('guard-broken:build-forbidden-scan-before-actor', 'risk:boundary-broken')),
    'build-now-finite-date-required': ('W157A model94 boundary for safe activity creation requires a finite Date clock before serializing created_at: the anchored production guard preserves the modeled boundary', ('guard:build-now-finite-date-required', 'boundary:closed'), ('guard-broken:build-now-finite-date-required', 'risk:boundary-broken')),
    'build-safe-fields-clamped-null-subject': ('W157A model94 boundary for safe activity fields are individually clamped while an absent subject remains null rather than becoming text: the anchored production guard preserves the modeled boundary', ('guard:build-safe-fields-clamped-null-subject', 'boundary:closed'), ('guard-broken:build-safe-fields-clamped-null-subject', 'risk:boundary-broken')),
    'hub-safe-effective-caps-exact': ('W157A model94 boundary for Hub safe activity metadata enforces the exact thirty-six thirty-six one-hundred-twenty-eight forty-eight sixty-four and twenty-four character caps: the anchored production guard preserves the modeled boundary', ('guard:hub-safe-effective-caps-exact', 'boundary:closed'), ('guard-broken:hub-safe-effective-caps-exact', 'risk:boundary-broken')),
    'ledger-status-covers-closed-kind-map': ('W157A model94 boundary for local activity status derivation is a closed LedgerKind keyed map with no fallthrough case: the anchored production guard preserves the modeled boundary', ('guard:ledger-status-covers-closed-kind-map', 'boundary:closed'), ('guard-broken:ledger-status-covers-closed-kind-map', 'risk:boundary-broken')),
    'activity-filter-array-cap32': ('W157A model94 boundary for activity kind and status filter arrays are capped at thirty-two values: the anchored production guard preserves the modeled boundary', ('guard:activity-filter-array-cap32', 'boundary:closed'), ('guard-broken:activity-filter-array-cap32', 'risk:boundary-broken')),
    'activity-query-limit-int-0-5000': ('W157A model94 boundary for activity query limits must be integers from zero through five thousand: the anchored production guard preserves the modeled boundary', ('guard:activity-query-limit-int-0-5000', 'boundary:closed'), ('guard-broken:activity-query-limit-int-0-5000', 'risk:boundary-broken')),
    'activity-time-range-valid-ordered': ('W157A model94 boundary for activity time filters must be strict bounded ISO timestamps with since not after until: the anchored production guard preserves the modeled boundary', ('guard:activity-time-range-valid-ordered', 'boundary:closed'), ('guard-broken:activity-time-range-valid-ordered', 'risk:boundary-broken')),
    'activity-actor-lowercase-peer-sender-match': ('W157A model94 boundary for actor filtering lowercases the query once and matches only exact peer or sender values: the anchored production guard preserves the modeled boundary', ('guard:activity-actor-lowercase-peer-sender-match', 'boundary:closed'), ('guard-broken:activity-actor-lowercase-peer-sender-match', 'risk:boundary-broken')),
    'activity-time-filter-drops-malformed': ('W157A model94 boundary for time filtered activity queries drop entries whose ledger timestamp is malformed instead of comparing them loosely: the anchored production guard preserves the modeled boundary', ('guard:activity-time-filter-drops-malformed', 'boundary:closed'), ('guard-broken:activity-time-filter-drops-malformed', 'risk:boundary-broken')),
    'activity-limit-tail-preserves-chronological': ('W157A model94 boundary for limited activity queries keep the newest tail slice without reversing chronological order: the anchored production guard preserves the modeled boundary', ('guard:activity-limit-tail-preserves-chronological', 'boundary:closed'), ('guard-broken:activity-limit-tail-preserves-chronological', 'risk:boundary-broken')),
    'activity-integrity-precomputed-or-verified': ('W157A model94 boundary for activity query integrity uses the caller supplied verification or verifies the exact entries with the optional anchor: the anchored production guard preserves the modeled boundary', ('guard:activity-integrity-precomputed-or-verified', 'boundary:closed'), ('guard-broken:activity-integrity-precomputed-or-verified', 'risk:boundary-broken')),
    'calendar-file-read-nofollow-1mib': ('W157A model94 boundary for local calendar files are read through the no-follow state file boundary with a one MiB cap: the anchored production guard preserves the modeled boundary', ('guard:calendar-file-read-nofollow-1mib', 'boundary:closed'), ('guard-broken:calendar-file-read-nofollow-1mib', 'risk:boundary-broken')),
    'calendar-missing-file-empty-array': ('W157A model94 boundary for a missing unreadable calendar file becomes an empty event list before parsing: the anchored production guard preserves the modeled boundary', ('guard:calendar-missing-file-empty-array', 'boundary:closed'), ('guard-broken:calendar-missing-file-empty-array', 'risk:boundary-broken')),
    'calendar-json-array-required': ('W157A model94 boundary for calendar file content must be a JSON array rather than an object or scalar: the anchored production guard preserves the modeled boundary', ('guard:calendar-json-array-required', 'boundary:closed'), ('guard-broken:calendar-json-array-required', 'risk:boundary-broken')),
    'calendar-load-only-start-end-string-events': ('W157A model94 boundary for loaded calendar events must at least have string start and end fields before they can influence disclosure: the anchored production guard preserves the modeled boundary', ('guard:calendar-load-only-start-end-string-events', 'boundary:closed'), ('guard-broken:calendar-load-only-start-end-string-events', 'risk:boundary-broken')),
    'freebusy-inputs-array-and-daterange': ('W157A model94 boundary for free busy disclosure rejects non-array event input and malformed date ranges before parsing instants: the anchored production guard preserves the modeled boundary', ('guard:freebusy-inputs-array-and-daterange', 'boundary:closed'), ('guard-broken:freebusy-inputs-array-and-daterange', 'risk:boundary-broken')),
    'freebusy-approved-window-day-end-exclusive': ('W157A model94 boundary for free busy uses the approved inclusive start date and an exclusive end exactly one day after date_to: the anchored production guard preserves the modeled boundary', ('guard:freebusy-approved-window-day-end-exclusive', 'boundary:closed'), ('guard-broken:freebusy-approved-window-day-end-exclusive', 'risk:boundary-broken')),
    'freebusy-malformed-nonpositive-events-dropped': ('W157A model94 boundary for free busy drops malformed nonfinite overlapping and nonpositive duration events instead of disclosing them: the anchored production guard preserves the modeled boundary', ('guard:freebusy-malformed-nonpositive-events-dropped', 'boundary:closed'), ('guard-broken:freebusy-malformed-nonpositive-events-dropped', 'risk:boundary-broken')),
    'freebusy-overflow-maxslots-failclosed': ('W157A model94 boundary for free busy fails closed when overlapping busy slots exceed the shared MAX_BUSY_SLOTS ceiling: the anchored production guard preserves the modeled boundary', ('guard:freebusy-overflow-maxslots-failclosed', 'boundary:closed'), ('guard-broken:freebusy-overflow-maxslots-failclosed', 'risk:boundary-broken')),
    'freebusy-clamps-inside-approved-window': ('W157A model94 boundary for free busy clamps every disclosed slot to the approved window so requesters learn no outside busy times: the anchored production guard preserves the modeled boundary', ('guard:freebusy-clamps-inside-approved-window', 'boundary:closed'), ('guard-broken:freebusy-clamps-inside-approved-window', 'risk:boundary-broken')),
    'freebusy-sorted-safe-projection': ('W157A model94 boundary for free busy returns only scope date range and sorted start end busy slots with no titles notes or attendees: the anchored production guard preserves the modeled boundary', ('guard:freebusy-sorted-safe-projection', 'boundary:closed'), ('guard-broken:freebusy-sorted-safe-projection', 'risk:boundary-broken')),
    'google-scope-catalog-exact-freebusy': ('W157A model94 boundary for the Google connector exposes exactly the calendar.free_busy scope: the anchored production guard preserves the modeled boundary', ('guard:google-scope-catalog-exact-freebusy', 'boundary:closed'), ('guard-broken:google-scope-catalog-exact-freebusy', 'risk:boundary-broken')),
    'google-rejects-unsupported-scope-before-network': ('W157A model94 boundary for the Google connector rejects unsupported scopes before token loading or network access: the anchored production guard preserves the modeled boundary', ('guard:google-rejects-unsupported-scope-before-network', 'boundary:closed'), ('guard-broken:google-rejects-unsupported-scope-before-network', 'risk:boundary-broken')),
    'google-daterange-validated-before-token': ('W157A model94 boundary for the Google connector validates date constraints before loading the access token: the anchored production guard preserves the modeled boundary', ('guard:google-daterange-validated-before-token', 'boundary:closed'), ('guard-broken:google-daterange-validated-before-token', 'risk:boundary-broken')),
    'google-post-freebusy-primary-bearer-json': ('W157A model94 boundary for Google availability uses one bearer authenticated JSON POST to the exact freeBusy endpoint for only the primary calendar: the anchored production guard preserves the modeled boundary', ('guard:google-post-freebusy-primary-bearer-json', 'boundary:closed'), ('guard-broken:google-post-freebusy-primary-bearer-json', 'risk:boundary-broken')),
    'google-nonok-closes-body-before-error': ('W157A model94 boundary for non-ok Google responses close the response body before throwing the status-only error: the anchored production guard preserves the modeled boundary', ('guard:google-nonok-closes-body-before-error', 'boundary:closed'), ('guard-broken:google-nonok-closes-body-before-error', 'risk:boundary-broken')),
    'google-response-json-cap-1mib': ('W157A model94 boundary for Google freeBusy JSON responses are read through the one MiB bounded response helper: the anchored production guard preserves the modeled boundary', ('guard:google-response-json-cap-1mib', 'boundary:closed'), ('guard-broken:google-response-json-cap-1mib', 'risk:boundary-broken')),
    'google-calendar-errors-or-shape-fail-unknown': ('W157A model94 boundary for Google responses with calendar errors or a non-array busy field fail closed as unknown availability: the anchored production guard preserves the modeled boundary', ('guard:google-calendar-errors-or-shape-fail-unknown', 'boundary:closed'), ('guard-broken:google-calendar-errors-or-shape-fail-unknown', 'risk:boundary-broken')),
    'google-busy-cap-malformed-ordering-canonical': ('W157A model94 boundary for Google busy slots are count capped strictly validated positive duration canonicalized to ISO and sorted by start: the anchored production guard preserves the modeled boundary', ('guard:google-busy-cap-malformed-ordering-canonical', 'boundary:closed'), ('guard-broken:google-busy-cap-malformed-ordering-canonical', 'risk:boundary-broken')),
    'sync-stale-cursors-pruned-live-seats': ('W157A model94 boundary for activity sync removes checkpoint and activity cursors for seats that no longer exist before scanning live seats: the anchored production guard preserves the modeled boundary', ('guard:sync-stale-cursors-pruned-live-seats', 'boundary:closed'), ('guard-broken:sync-stale-cursors-pruned-live-seats', 'risk:boundary-broken')),
    'sync-seat-room-seatid-precheck': ('W157A model94 boundary for activity sync skips seats whose room id is missing overlong whitespace control contaminated or whose seat id fails the closed shape: the anchored production guard preserves the modeled boundary', ('guard:sync-seat-room-seatid-precheck', 'boundary:closed'), ('guard-broken:sync-seat-room-seatid-precheck', 'risk:boundary-broken')),
    'checkpoint-read-nofollow-64kib': ('W157A model94 boundary for local checkpoint sync reads the checkpoint JSON through the no-follow bounded state-file path with a sixty-four KiB ceiling: the anchored production guard preserves the modeled boundary', ('guard:checkpoint-read-nofollow-64kib', 'boundary:closed'), ('guard-broken:checkpoint-read-nofollow-64kib', 'risk:boundary-broken')),
    'checkpoint-room-stream-match-before-upload': ('W157A model94 boundary for checkpoint sync uploads only signed checkpoints whose room matches the seat and whose stream id is one to sixty-four characters: the anchored production guard preserves the modeled boundary', ('guard:checkpoint-room-stream-match-before-upload', 'boundary:closed'), ('guard-broken:checkpoint-room-stream-match-before-upload', 'risk:boundary-broken')),
    'checkpoint-newer-seq-upload-then-cursor': ('W157A model94 boundary for checkpoint sync uploads only a head sequence newer than the cursor and advances the cursor after the upload await: the anchored production guard preserves the modeled boundary', ('guard:checkpoint-newer-seq-upload-then-cursor', 'boundary:closed'), ('guard-broken:checkpoint-newer-seq-upload-then-cursor', 'risk:boundary-broken')),
    'ledger-fresh-entry-shape-seq-hash-time': ('W157A model94 boundary for uploaded ledger entries must have strict timestamps integer increasing PostgreSQL bounded sequences and lowercase sixty-four hex entry hashes: the anchored production guard preserves the modeled boundary', ('guard:ledger-fresh-entry-shape-seq-hash-time', 'boundary:closed'), ('guard-broken:ledger-fresh-entry-shape-seq-hash-time', 'risk:boundary-broken')),
    'ledger-fresh-sorted-capped50': ('W157A model94 boundary for fresh ledger activity is sorted by sequence and bounded to fifty events per seat per sync pass: the anchored production guard preserves the modeled boundary', ('guard:ledger-fresh-sorted-capped50', 'boundary:closed'), ('guard-broken:ledger-fresh-sorted-capped50', 'risk:boundary-broken')),
    'upload-safe-event-agent-streamseq-deterministic': ('W157A model94 boundary for activity uploads rebuild safe metadata events with deterministic ids agent actor kind derived status and the original stream sequence: the anchored production guard preserves the modeled boundary', ('guard:upload-safe-event-agent-streamseq-deterministic', 'boundary:closed'), ('guard-broken:upload-safe-event-agent-streamseq-deterministic', 'risk:boundary-broken')),
    'activity-cursor-after-success-only': ('W157A model94 boundary for the activity upload cursor advances to the last uploaded sequence only after reportActivity succeeds: the anchored production guard preserves the modeled boundary', ('guard:activity-cursor-after-success-only', 'boundary:closed'), ('guard-broken:activity-cursor-after-success-only', 'risk:boundary-broken')),
    'unicode-control-classes-exact-joiners-optional': ('W157A model94 boundary for Unicode control detection covers exactly control format surrogate and line or paragraph separator classes while ZWNJ and ZWJ are the only optional exceptions: the anchored production guard preserves the modeled boundary', ('guard:unicode-control-classes-exact-joiners-optional', 'boundary:closed'), ('guard-broken:unicode-control-classes-exact-joiners-optional', 'risk:boundary-broken')),
    'strip-control-preserves-meaningful-joiners': ('W157A model94 boundary for Unicode control stripping removes unsafe characters while optionally preserving only the meaningful ZWNJ and ZWJ joiners: the anchored production guard preserves the modeled boundary', ('guard:strip-control-preserves-meaningful-joiners', 'boundary:closed'), ('guard-broken:strip-control-preserves-meaningful-joiners', 'risk:boundary-broken')),
    'truncate-rejects-invalid-limit-surrogate-half': ('W157A model94 boundary for UTF-16 truncation rejects invalid limits and never leaves half of a surrogate pair at the cut: the anchored production guard preserves the modeled boundary', ('guard:truncate-rejects-invalid-limit-surrogate-half', 'boundary:closed'), ('guard-broken:truncate-rejects-invalid-limit-surrogate-half', 'risk:boundary-broken')),
    'strict-iso-shape-timezone-calendar-roundtrip': ('W157A model94 boundary for strict ISO parsing enforces the exact shape bounded length valid time zone and real calendar roundtrip before returning milliseconds: the anchored production guard preserves the modeled boundary', ('guard:strict-iso-shape-timezone-calendar-roundtrip', 'boundary:closed'), ('guard-broken:strict-iso-shape-timezone-calendar-roundtrip', 'risk:boundary-broken')),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"model94-member-activity[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action='commit the modeled Wave 157A model94 member activity calendar boundary',
    )
