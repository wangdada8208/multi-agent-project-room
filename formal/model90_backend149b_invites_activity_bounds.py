"""Wave 153A model90 backend room invite helper activity wire, timestamp, and ledger bounds.
Terminal production-boundary facts anchored to production source at the
Wave 152A dispatch baseline f58bd60 (PR #455, baseline 4,438 PROVED).
Mutations remove exactly the guarded facts; every mutation must therefore
produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave153a-backend149b-invites-activity-boundary'

CASE_ORDER = (
    'timestamp-future-skew-five-minutes',
    'timestamp-aware-required',
    'timestamp-utc-conversion-before-range-check',
    'timestamp-overflow-fails-closed',
    'timestamp-reference-aware-utc-now',
    'timestamp-far-future-rejected',
    'timestamp-original-value-returned',
    'visible-blank-chars-space-normalized',
    'visible-meaningful-joiners-preserved',
    'visible-whitespace-collapsed-single-line',
    'visible-empty-after-normalization-none',
    'xmtp-group-id-ascii-fullmatch',
    'activity-strict-extra-forbid',
    'activity-max-batch-exact-100',
    'activity-postgres-int32-max',
    'activity-iso-z-normalized',
    'activity-iso-malformed-fails-closed',
    'activity-iso-naive-treated-utc',
    'activity-control-categories-closed',
    'activity-stream-seq-bounded-int32',
    'activity-stream-seq-strict-int',
    'activity-created-at-naive-utc-before-validate',
    'activity-metadata-control-validator-covers-fields',
    'activity-event-batch-capped',
    'checkpoint-version-literal-one',
    'checkpoint-head-seq-bounded',
    'checkpoint-entry-count-bounded',
    'checkpoint-strict-int-before-coercion',
    'checkpoint-hash-lowercase64-fullmatch',
    'checkpoint-signer-address-fullmatch',
    'checkpoint-signature-65byte-fullmatch',
    'checkpoint-created-at-validated-future-bound',
    'helper-strict-extra-forbid',
    'helper-address-canonical-lowercase',
    'helper-agent-key-shape-closed',
    'helper-agent-key-fullmatch',
    'helper-agent-key-max45',
    'join-ticket-agent-key-validated',
    'join-ticket-owner-address-validated',
    'heartbeat-agent-key-validated',
    'heartbeat-kind-token-fullmatch',
    'heartbeat-version-invisible-rejected',
    'heartbeat-seat-id-shape-closed',
    'heartbeat-seat-id-fullmatch',
    'heartbeat-agent-list-capped-32',
    'heartbeat-seat-list-capped-256',
    'heartbeat-since-aware-client-timestamp',
    'heartbeat-settings-version-strict-int32',
    'heartbeat-settings-version-map-capped',
    'heartbeat-settings-room-id-fullmatch',
    'heartbeat-duplicate-seat-ids-rejected',
    'heartbeat-duplicate-agent-keys-rejected',
    'room-cursor-aware-timestamp-required',
    'room-cursor-overflow-converges-422',
    'room-cursor-room-id-bounded-no-nul',
    'invite-expires-hours-strict-int',
    'invite-max-uses-strict-int',
    'revocation-generation-strict-int',
    'checkpoint-prefix-exact',
    'checkpoint-canonical-json-compact-sorted',
    'checkpoint-signer-mismatch-422',
    'same-head-metadata-entrycount-and-time',
    'same-sequence-identical-head-idempotent-duplicate',
    'same-sequence-different-hash-conflict',
    'preloaded-state-row-update-same-batch',
    'preload-one-query-room-stream-triples',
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
    'timestamp-future-skew-five-minutes': ('W153A model90 boundary for client timestamp future skew is exactly five minutes: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:timestamp-future-skew-five-minutes', 'boundary:closed'), ('guard-broken:timestamp-future-skew-five-minutes', 'risk:boundary-broken')),
    'timestamp-aware-required': ('W153A model90 boundary for client timestamps without timezone or UTC offset are rejected before conversion: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:timestamp-aware-required', 'boundary:closed'), ('guard-broken:timestamp-aware-required', 'risk:boundary-broken')),
    'timestamp-utc-conversion-before-range-check': ('W153A model90 boundary for client timestamps are converted to UTC before the future ordering check: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:timestamp-utc-conversion-before-range-check', 'boundary:closed'), ('guard-broken:timestamp-utc-conversion-before-range-check', 'risk:boundary-broken')),
    'timestamp-overflow-fails-closed': ('W153A model90 boundary for overflow or invalid UTC conversion is fail closed as unsupported datetime range: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:timestamp-overflow-fails-closed', 'boundary:closed'), ('guard-broken:timestamp-overflow-fails-closed', 'risk:boundary-broken')),
    'timestamp-reference-aware-utc-now': ('W153A model90 boundary for the default comparison reference is the current aware UTC time: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:timestamp-reference-aware-utc-now', 'boundary:closed'), ('guard-broken:timestamp-reference-aware-utc-now', 'risk:boundary-broken')),
    'timestamp-far-future-rejected': ('W153A model90 boundary for timestamps beyond reference plus skew are rejected as too far future: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:timestamp-far-future-rejected', 'boundary:closed'), ('guard-broken:timestamp-far-future-rejected', 'risk:boundary-broken')),
    'timestamp-original-value-returned': ('W153A model90 boundary for validated client timestamps return the original input value unchanged: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:timestamp-original-value-returned', 'boundary:closed'), ('guard-broken:timestamp-original-value-returned', 'risk:boundary-broken')),
    'visible-blank-chars-space-normalized': ('W153A model90 boundary for visually blank characters are replaced with spaces before visibility normalization: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:visible-blank-chars-space-normalized', 'boundary:closed'), ('guard-broken:visible-blank-chars-space-normalized', 'risk:boundary-broken')),
    'visible-meaningful-joiners-preserved': ('W153A model90 boundary for meaningful joiners survive printable text normalization: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:visible-meaningful-joiners-preserved', 'boundary:closed'), ('guard-broken:visible-meaningful-joiners-preserved', 'risk:boundary-broken')),
    'visible-whitespace-collapsed-single-line': ('W153A model90 boundary for whitespace is collapsed and stripped so visible names are single-line: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:visible-whitespace-collapsed-single-line', 'boundary:closed'), ('guard-broken:visible-whitespace-collapsed-single-line', 'risk:boundary-broken')),
    'visible-empty-after-normalization-none': ('W153A model90 boundary for names with no printable non-whitespace character normalize to None: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:visible-empty-after-normalization-none', 'boundary:closed'), ('guard-broken:visible-empty-after-normalization-none', 'risk:boundary-broken')),
    'xmtp-group-id-ascii-fullmatch': ('W153A model90 boundary for xmtp group identifiers use the exact ASCII token shape with fullmatch: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:xmtp-group-id-ascii-fullmatch', 'boundary:closed'), ('guard-broken:xmtp-group-id-ascii-fullmatch', 'risk:boundary-broken')),
    'activity-strict-extra-forbid': ('W153A model90 boundary for strict activity schema models forbid unexpected keys: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:activity-strict-extra-forbid', 'boundary:closed'), ('guard-broken:activity-strict-extra-forbid', 'risk:boundary-broken')),
    'activity-max-batch-exact-100': ('W153A model90 boundary for activity batches have an exact one hundred item ceiling constant: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:activity-max-batch-exact-100', 'boundary:closed'), ('guard-broken:activity-max-batch-exact-100', 'risk:boundary-broken')),
    'activity-postgres-int32-max': ('W153A model90 boundary for trust boundary integer fields use the exact Postgres signed int32 maximum: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:activity-postgres-int32-max', 'boundary:closed'), ('guard-broken:activity-postgres-int32-max', 'risk:boundary-broken')),
    'activity-iso-z-normalized': ('W153A model90 boundary for ISO parser normalizes terminal Z to an explicit UTC offset: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:activity-iso-z-normalized', 'boundary:closed'), ('guard-broken:activity-iso-z-normalized', 'risk:boundary-broken')),
    'activity-iso-malformed-fails-closed': ('W153A model90 boundary for malformed ISO timestamp input fails closed as a schema error: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:activity-iso-malformed-fails-closed', 'boundary:closed'), ('guard-broken:activity-iso-malformed-fails-closed', 'risk:boundary-broken')),
    'activity-iso-naive-treated-utc': ('W153A model90 boundary for naive ISO timestamps are treated as UTC before use: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:activity-iso-naive-treated-utc', 'boundary:closed'), ('guard-broken:activity-iso-naive-treated-utc', 'risk:boundary-broken')),
    'activity-control-categories-closed': ('W153A model90 boundary for activity metadata rejects Unicode Cc Cf Cs Zl and Zp control categories: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:activity-control-categories-closed', 'boundary:closed'), ('guard-broken:activity-control-categories-closed', 'risk:boundary-broken')),
    'activity-stream-seq-bounded-int32': ('W153A model90 boundary for activity stream sequence is bounded from zero to the Postgres int32 maximum: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:activity-stream-seq-bounded-int32', 'boundary:closed'), ('guard-broken:activity-stream-seq-bounded-int32', 'risk:boundary-broken')),
    'activity-stream-seq-strict-int': ('W153A model90 boundary for activity stream sequence requires exact int type before coercion: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:activity-stream-seq-strict-int', 'boundary:closed'), ('guard-broken:activity-stream-seq-strict-int', 'risk:boundary-broken')),
    'activity-created-at-naive-utc-before-validate': ('W153A model90 boundary for activity created_at naive values are UTC tagged before client timestamp validation: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:activity-created-at-naive-utc-before-validate', 'boundary:closed'), ('guard-broken:activity-created-at-naive-utc-before-validate', 'risk:boundary-broken')),
    'activity-metadata-control-validator-covers-fields': ('W153A model90 boundary for the activity metadata control validator covers every identifier and metadata field: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:activity-metadata-control-validator-covers-fields', 'boundary:closed'), ('guard-broken:activity-metadata-control-validator-covers-fields', 'risk:boundary-broken')),
    'activity-event-batch-capped': ('W153A model90 boundary for activity event batches are capped by the shared MAX_BATCH constant: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:activity-event-batch-capped', 'boundary:closed'), ('guard-broken:activity-event-batch-capped', 'risk:boundary-broken')),
    'checkpoint-version-literal-one': ('W153A model90 boundary for checkpoint version is exactly literal one: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:checkpoint-version-literal-one', 'boundary:closed'), ('guard-broken:checkpoint-version-literal-one', 'risk:boundary-broken')),
    'checkpoint-head-seq-bounded': ('W153A model90 boundary for checkpoint head sequence is bounded from zero to the Postgres int32 maximum: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:checkpoint-head-seq-bounded', 'boundary:closed'), ('guard-broken:checkpoint-head-seq-bounded', 'risk:boundary-broken')),
    'checkpoint-entry-count-bounded': ('W153A model90 boundary for checkpoint entry count is bounded from zero to the Postgres int32 maximum: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:checkpoint-entry-count-bounded', 'boundary:closed'), ('guard-broken:checkpoint-entry-count-bounded', 'risk:boundary-broken')),
    'checkpoint-strict-int-before-coercion': ('W153A model90 boundary for checkpoint integer fields require exact int type before coercion: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:checkpoint-strict-int-before-coercion', 'boundary:closed'), ('guard-broken:checkpoint-strict-int-before-coercion', 'risk:boundary-broken')),
    'checkpoint-hash-lowercase64-fullmatch': ('W153A model90 boundary for checkpoint head hash is exactly sixty-four lowercase hex chars under fullmatch: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:checkpoint-hash-lowercase64-fullmatch', 'boundary:closed'), ('guard-broken:checkpoint-hash-lowercase64-fullmatch', 'risk:boundary-broken')),
    'checkpoint-signer-address-fullmatch': ('W153A model90 boundary for checkpoint signer is exactly a 0x prefixed forty hex character address under fullmatch: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:checkpoint-signer-address-fullmatch', 'boundary:closed'), ('guard-broken:checkpoint-signer-address-fullmatch', 'risk:boundary-broken')),
    'checkpoint-signature-65byte-fullmatch': ('W153A model90 boundary for checkpoint signature is exactly a 0x prefixed one hundred thirty hex character value under fullmatch: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:checkpoint-signature-65byte-fullmatch', 'boundary:closed'), ('guard-broken:checkpoint-signature-65byte-fullmatch', 'risk:boundary-broken')),
    'checkpoint-created-at-validated-future-bound': ('W153A model90 boundary for checkpoint created_at is parsed and future bounded while returned verbatim for signature fidelity: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:checkpoint-created-at-validated-future-bound', 'boundary:closed'), ('guard-broken:checkpoint-created-at-validated-future-bound', 'risk:boundary-broken')),
    'helper-strict-extra-forbid': ('W153A model90 boundary for helper schema models forbid unexpected keys: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:helper-strict-extra-forbid', 'boundary:closed'), ('guard-broken:helper-strict-extra-forbid', 'risk:boundary-broken')),
    'helper-address-canonical-lowercase': ('W153A model90 boundary for helper addresses must fullmatch before being canonicalized lowercase: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:helper-address-canonical-lowercase', 'boundary:closed'), ('guard-broken:helper-address-canonical-lowercase', 'risk:boundary-broken')),
    'helper-agent-key-shape-closed': ('W153A model90 boundary for agent keys are closed to bare keys magpie keys or manual UUID-shaped keys: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:helper-agent-key-shape-closed', 'boundary:closed'), ('guard-broken:helper-agent-key-shape-closed', 'risk:boundary-broken')),
    'helper-agent-key-fullmatch': ('W153A model90 boundary for agent key validation uses fullmatch rather than prefix matching: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:helper-agent-key-fullmatch', 'boundary:closed'), ('guard-broken:helper-agent-key-fullmatch', 'risk:boundary-broken')),
    'helper-agent-key-max45': ('W153A model90 boundary for agent keys longer than forty-five characters are rejected for username fit: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:helper-agent-key-max45', 'boundary:closed'), ('guard-broken:helper-agent-key-max45', 'risk:boundary-broken')),
    'join-ticket-agent-key-validated': ('W153A model90 boundary for join ticket agent keys pass through the shared agent key validator: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:join-ticket-agent-key-validated', 'boundary:closed'), ('guard-broken:join-ticket-agent-key-validated', 'risk:boundary-broken')),
    'join-ticket-owner-address-validated': ('W153A model90 boundary for join ticket owner XMTP addresses pass through the shared address validator: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:join-ticket-owner-address-validated', 'boundary:closed'), ('guard-broken:join-ticket-owner-address-validated', 'risk:boundary-broken')),
    'heartbeat-agent-key-validated': ('W153A model90 boundary for heartbeat agent keys pass through the shared agent key validator: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:heartbeat-agent-key-validated', 'boundary:closed'), ('guard-broken:heartbeat-agent-key-validated', 'risk:boundary-broken')),
    'heartbeat-kind-token-fullmatch': ('W153A model90 boundary for heartbeat agent kind tokens use their closed token regex under fullmatch: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:heartbeat-kind-token-fullmatch', 'boundary:closed'), ('guard-broken:heartbeat-kind-token-fullmatch', 'risk:boundary-broken')),
    'heartbeat-version-invisible-rejected': ('W153A model90 boundary for heartbeat agent versions reject invisible identity characters: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:heartbeat-version-invisible-rejected', 'boundary:closed'), ('guard-broken:heartbeat-version-invisible-rejected', 'risk:boundary-broken')),
    'heartbeat-seat-id-shape-closed': ('W153A model90 boundary for heartbeat seat identifiers use the closed alphanumeric underscore hyphen shape: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:heartbeat-seat-id-shape-closed', 'boundary:closed'), ('guard-broken:heartbeat-seat-id-shape-closed', 'risk:boundary-broken')),
    'heartbeat-seat-id-fullmatch': ('W153A model90 boundary for heartbeat seat identifier validation uses fullmatch rather than prefix matching: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:heartbeat-seat-id-fullmatch', 'boundary:closed'), ('guard-broken:heartbeat-seat-id-fullmatch', 'risk:boundary-broken')),
    'heartbeat-agent-list-capped-32': ('W153A model90 boundary for heartbeat agent lists are capped at thirty-two entries: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:heartbeat-agent-list-capped-32', 'boundary:closed'), ('guard-broken:heartbeat-agent-list-capped-32', 'risk:boundary-broken')),
    'heartbeat-seat-list-capped-256': ('W153A model90 boundary for heartbeat seat lists are capped at two hundred fifty-six entries: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:heartbeat-seat-list-capped-256', 'boundary:closed'), ('guard-broken:heartbeat-seat-list-capped-256', 'risk:boundary-broken')),
    'heartbeat-since-aware-client-timestamp': ('W153A model90 boundary for heartbeat since revocation timestamps are aware datetimes checked as client timestamps: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:heartbeat-since-aware-client-timestamp', 'boundary:closed'), ('guard-broken:heartbeat-since-aware-client-timestamp', 'risk:boundary-broken')),
    'heartbeat-settings-version-strict-int32': ('W153A model90 boundary for heartbeat settings versions are strict integers bounded from minus one to int32 max: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:heartbeat-settings-version-strict-int32', 'boundary:closed'), ('guard-broken:heartbeat-settings-version-strict-int32', 'risk:boundary-broken')),
    'heartbeat-settings-version-map-capped': ('W153A model90 boundary for heartbeat settings version maps are capped at two hundred fifty-six rooms: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:heartbeat-settings-version-map-capped', 'boundary:closed'), ('guard-broken:heartbeat-settings-version-map-capped', 'risk:boundary-broken')),
    'heartbeat-settings-room-id-fullmatch': ('W153A model90 boundary for heartbeat settings version room ids are validated with fullmatch: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:heartbeat-settings-room-id-fullmatch', 'boundary:closed'), ('guard-broken:heartbeat-settings-room-id-fullmatch', 'risk:boundary-broken')),
    'heartbeat-duplicate-seat-ids-rejected': ('W153A model90 boundary for duplicate heartbeat seat ids are rejected: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:heartbeat-duplicate-seat-ids-rejected', 'boundary:closed'), ('guard-broken:heartbeat-duplicate-seat-ids-rejected', 'risk:boundary-broken')),
    'heartbeat-duplicate-agent-keys-rejected': ('W153A model90 boundary for duplicate heartbeat agent keys are rejected: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:heartbeat-duplicate-agent-keys-rejected', 'boundary:closed'), ('guard-broken:heartbeat-duplicate-agent-keys-rejected', 'risk:boundary-broken')),
    'room-cursor-aware-timestamp-required': ('W153A model90 boundary for room cursors require aware ISO timestamps before ordering use: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:room-cursor-aware-timestamp-required', 'boundary:closed'), ('guard-broken:room-cursor-aware-timestamp-required', 'risk:boundary-broken')),
    'room-cursor-overflow-converges-422': ('W153A model90 boundary for room cursor type value and overflow failures converge to a stable 422: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:room-cursor-overflow-converges-422', 'boundary:closed'), ('guard-broken:room-cursor-overflow-converges-422', 'risk:boundary-broken')),
    'room-cursor-room-id-bounded-no-nul': ('W153A model90 boundary for room cursor room ids are bounded strings without NUL injection: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:room-cursor-room-id-bounded-no-nul', 'boundary:closed'), ('guard-broken:room-cursor-room-id-bounded-no-nul', 'risk:boundary-broken')),
    'invite-expires-hours-strict-int': ('W153A model90 boundary for invite expiry hours reject implicit bool float and string coercion through strict integer validation: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:invite-expires-hours-strict-int', 'boundary:closed'), ('guard-broken:invite-expires-hours-strict-int', 'risk:boundary-broken')),
    'invite-max-uses-strict-int': ('W153A model90 boundary for invite maximum uses reject implicit bool float and string coercion through strict integer validation: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:invite-max-uses-strict-int', 'boundary:closed'), ('guard-broken:invite-max-uses-strict-int', 'risk:boundary-broken')),
    'revocation-generation-strict-int': ('W153A model90 boundary for revocation confirmation generations reject implicit bool float and string coercion before database comparison: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:revocation-generation-strict-int', 'boundary:closed'), ('guard-broken:revocation-generation-strict-int', 'risk:boundary-broken')),
    'checkpoint-prefix-exact': ('W153A model90 boundary for checkpoint EIP191 messages use the exact MAPR1 ledger checkpoint prefix: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:checkpoint-prefix-exact', 'boundary:closed'), ('guard-broken:checkpoint-prefix-exact', 'risk:boundary-broken')),
    'checkpoint-canonical-json-compact-sorted': ('W153A model90 boundary for checkpoint canonical JSON is sorted compact and UTF8 faithful: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:checkpoint-canonical-json-compact-sorted', 'boundary:closed'), ('guard-broken:checkpoint-canonical-json-compact-sorted', 'risk:boundary-broken')),
    'checkpoint-signer-mismatch-422': ('W153A model90 boundary for recovered signer mismatch converges to a 422 proof failure: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:checkpoint-signer-mismatch-422', 'boundary:closed'), ('guard-broken:checkpoint-signer-mismatch-422', 'risk:boundary-broken')),
    'same-head-metadata-entrycount-and-time': ('W153A model90 boundary for same ledger head metadata compares both entry count and UTC checkpoint time: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:same-head-metadata-entrycount-and-time', 'boundary:closed'), ('guard-broken:same-head-metadata-entrycount-and-time', 'risk:boundary-broken')),
    'same-sequence-identical-head-idempotent-duplicate': ('W153A model90 boundary for identical same-sequence checkpoint heads dedupe only after metadata comparison: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:same-sequence-identical-head-idempotent-duplicate', 'boundary:closed'), ('guard-broken:same-sequence-identical-head-idempotent-duplicate', 'risk:boundary-broken')),
    'same-sequence-different-hash-conflict': ('W153A model90 boundary for same-sequence checkpoints with different head hashes conflict with 409: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:same-sequence-different-hash-conflict', 'boundary:closed'), ('guard-broken:same-sequence-different-hash-conflict', 'risk:boundary-broken')),
    'preloaded-state-row-update-same-batch': ('W153A model90 boundary for newly inserted checkpoint rows update preloaded same-batch state by sequence: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:preloaded-state-row-update-same-batch', 'boundary:closed'), ('guard-broken:preloaded-state-row-update-same-batch', 'risk:boundary-broken')),
    'preload-one-query-room-stream-triples': ('W153A model90 boundary for checkpoint preload uses one room-stream summary query joined to max or candidate triples: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:preload-one-query-room-stream-triples', 'boundary:closed'), ('guard-broken:preload-one-query-room-stream-triples', 'risk:boundary-broken')),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"model90[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action='commit the modeled Wave 153A model90 backend invite helper activity boundary',
    )
