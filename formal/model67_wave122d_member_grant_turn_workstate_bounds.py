"""Model 67 — Wave 122D member grant, turn-taking, and work-state IPC boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave122d-member-grant-turn-workstate-boundary'

CASE_ORDER = ('grant-message-binds-all-fields', 'sign-grant-owner-key-exact', 'action-result-binds-outcome-fields', 'action-result-empty-signature-false', 'action-result-verify-error-false', 'grant-audience-shape-exact', 'grant-text-control-free-bounded', 'grant-empty-range-exact-pair', 'grant-build-lowercases-owner-audience', 'mention-at-inside-word-ignored', 'mention-candidates-deduplicated-casefold', 'mention-longest-candidate-wins', 'mention-other-candidate-scan-continues', 'broadcast-mention-nonword-boundary', 'broadcast-mention-all-or-chinese-casefold', 'empty-self-never-direct-mentioned', 'turn-index-modulo-participants', 'turn-comparison-case-insensitive', 'ipc-type-exact-required', 'ipc-state-closed-four-enum', 'workstream-invalid-falls-back-state', 'workstream-artifact-omitted-unless-defined', 'ipc-send-failure-contained', 'complete-starts-working-before-await', 'complete-error-blocked-rethrows')


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    events: tuple[str, ...] = ()
    facts: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASE_ORDER)


CASES = boundary_cases(CASE_ORDER, {
    'grant-message-binds-all-fields': ('grant signatures bind every issued authorization field in one canonical message', ('id-owner-audience-request-scope', 'dates-hash-expiry-maxuses'), ('partial-message', 'authorization-field-substituted')),
    'sign-grant-owner-key-exact': ('grant signing rejects a private key whose address does not exactly match the grant owner', ('signing-key-address', 'owner-match-required'), ('foreign-key-signs', 'grant-impersonated')),
    'action-result-binds-outcome-fields': ('action result signatures bind status receipt and summary rather than only the grant parameters hash', ('status-receipt-summary-signed', 'result-substitution-detected'), ('params-hash-only', 'executed-failed-or-receipt-swapped')),
    'action-result-empty-signature-false': ('missing or empty action-result signatures fail closed before verification', ('empty-signature', 'return-false-before-verify'), ('empty-signature-verified', 'unsigned-result-accepted')),
    'action-result-verify-error-false': ('signature verifier exceptions are contained and reported as verification failure', ('verify-throws', 'catch-return-false'), ('verify-throws-propagates', 'result-processing-crashes')),
    'grant-audience-shape-exact': ('grant audiences must be either an address or a bounded safe identifier', ('address-or-safe-label', 'max64'), ('arbitrary-audience', 'cross-audience-confusion')),
    'grant-text-control-free-bounded': ('grant text fields reject empty overlong and control-character-bearing values', ('nonempty', 'bounded', 'control-free'), ('control-or-overlong-accepted', 'canonicalization-confusion')),
    'grant-empty-range-exact-pair': ('the empty write-action date range is accepted only when both endpoints are exactly empty strings', ('date-from-empty', 'date-to-empty'), ('partial-empty-range', 'data-window-widened')),
    'grant-build-lowercases-owner-audience': ('grant issuance canonicalizes owner and audience to lowercase before signing or verification', ('owner-lowercase', 'audience-lowercase'), ('mixed-case-retained', 'same-party-comparison-split')),
    'mention-at-inside-word-ignored': ('an at sign embedded in a word is not treated as a mention delimiter', ('at-after-word-char', 'scan-skips-mention'), ('email-or-word-at-parsed', 'false-positive-reply')),
    'mention-candidates-deduplicated-casefold': ('mention candidates are trimmed and deduplicated case-insensitively before scanning', ('trim', 'lowercase-dedupe'), ('duplicate-or-empty-candidates', 'mention-scan-ambiguous')),
    'mention-longest-candidate-wins': ('overlapping mention names are scanned longest-first so a longer participant name wins', ('sort-length-descending', 'longest-match-first'), ('shortest-prefix-wins', 'wrong-member-mentioned')),
    'mention-other-candidate-scan-continues': ('matching another participant does not end the scan before a later direct self mention', ('other-candidate-matched', 'pos-advances-scan-continues'), ('other-candidate-matched', 'scan-stops-self-missed')),
    'broadcast-mention-nonword-boundary': ('broadcast mentions require a nonword trailing boundary rather than a prefix inside another name', ('negative-word-lookahead', 'broadcast-boundary-exact'), ('prefix-counts', 'allergy-or-all2-triggers-everyone')),
    'broadcast-mention-all-or-chinese-casefold': ('broadcast detection covers @all and the Chinese broadcast word case-insensitively', ('@all-or-@全体', 'case-insensitive'), ('only-english-lowercase', 'broadcast-missed')),
    'empty-self-never-direct-mentioned': ('an empty self name can never satisfy the direct-mention branch', ('trimmed-self', 'length-guard-before-scan'), ('empty-self-scanned', 'blank-name-causes-reply')),
    'turn-index-modulo-participants': ('turn ownership uses the safe turn index modulo the participant roster length', ('safe-index', 'modulo-roster'), ('raw-index', 'out-of-range-or-skipped-turn')),
    'turn-comparison-case-insensitive': ('turn ownership compares participant and self names case-insensitively', ('participant-lowercase', 'self-lowercase'), ('case-sensitive-turn', 'same-member-turn-missed')),
    'ipc-type-exact-required': ('seat work-state IPC requires the exact mapr-seat-work-state type marker', ('type-present', 'exact-type-required'), ('wrong-type-accepted', 'hostile-ipc-confusion')),
    'ipc-state-closed-four-enum': ('seat work-state IPC accepts only the four closed Hub work-state enum values', ('enum:idle-working-blocked-needs_review', 'other-state-null'), ('arbitrary-state-forwarded', 'plaintext-or-error-reaches-hub')),
    'workstream-invalid-falls-back-state': ('invalid or missing workstream payloads fall back to the event mapped from the validated seat state', ('invalid-workstream', 'fallback-from-valid-state'), ('invalid-workstream-forwarded', 'untrusted-artifact-or-kind')),
    'workstream-artifact-omitted-unless-defined': ('workstream normalization omits the artifact field unless it was explicitly defined', ('undefined-artifact', 'kind-only-object'), ('undefined-artifact-serialized', 'schema-shape-confusion')),
    'ipc-send-failure-contained': ('IPC send failures are swallowed because work-state reporting must not break encrypted message processing', ('send-throws', 'catch-contained'), ('send-throws-propagates', 'main-message-path-interrupted')),
    'complete-starts-working-before-await': ('execution wrapping emits working assistant_started before awaiting the protected completion', ('emit-working-assistant_started', 'then-await-complete'), ('await-complete-first', 'missing-working-state')),
    'complete-error-blocked-rethrows': ('execution failure emits the blocked processing_failed state and then rethrows the original error', ('complete-rejects', 'emit-blocked-processing_failed', 'throw-original'), ('complete-rejects', 'success-or-swallowed-error')),
})


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return f"model67[{s.case}, facts={s.facts}, outcome={s.outcome}]"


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
        action="commit the modeled Wave 124A production boundary",
    )
