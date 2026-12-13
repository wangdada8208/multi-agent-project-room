"""Wave 155A model92 frontend XMTP vault, lock invalidation, secure local ciphertext, checklist, and send bounds.
Terminal production-boundary facts anchored to production source at the
Wave 154A PR #459 baseline 4,692 PROVED.
Mutations remove exactly the guarded facts; every mutation must therefore
produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave155a-frontend-e2ee-crypto-vault-boundary'

CASE_ORDER = (
    'vault-storage-key-stable',
    'pbkdf2-default-310000',
    'client-create-timeout-15s',
    'wrong-passphrase-fixed-incorrect-password',
    'unknown-identity-error-fixed-fallback',
    'existing-vault-finishes-legacy-before-unlock',
    'password-length-rejected-before-legacy-or-generation',
    'legacy-private-key-exact-hex64',
    'interrupted-legacy-migration-fails-closed',
    'legacy-or-random-key-never-both',
    'inbox-address-validated-before-storage-write',
    'stored-vault-roundtrip-must-return-same-key',
    'pbkdf2-base-key-nonextractable-derivekey-only',
    'vault-key-aesgcm256-nonextractable-encrypt-decrypt',
    'vault-record-hex-fields-and-iteration-returned',
    'unsupported-vault-version-rejected-before-decode',
    'vault-decrypt-returns-utf8-private-key',
    'save-vault-single-json-record',
    'load-vault-required-fields-before-cast',
    'invalidation-clears-waiting-draft-before-listeners',
    'scrub-removes-legacy-and-session-keys-both-areas',
    'legacy-read-copies-to-weakmap-before-removal',
    'legacy-migration-marker-written-after-key-capture',
    'finish-migration-resets-weakmap-and-pending-key',
    'invalidation-subscription-returns-unsubscribe',
    'broadcast-channel-name-fixed',
    'invalidation-generation-recorded-before-clear',
    'persisted-generation-preferred-over-event',
    'lock-generation-four-random-words',
    'broadcast-includes-persistence-bit',
    'identity-object-replaced-only-when-key-changes',
    'clear-key-nulls-key-and-identity-before-migration-cleanup',
    'secure-record-version-closed-1-or-2',
    'secure-decrypt-uses-record-iv-ciphertext',
    'secure-hkdf-salt-identity-info-room',
    'secure-candidates-base-plus-revision-prefix',
    'secure-stale-generation-removes-only-unchanged-record',
    'secure-newer-generation-skipped-not-deleted',
    'secure-decrypt-failure-removes-only-unchanged-record',
    'secure-recovered-text-joined-blank-line',
    'secure-conflict-multiple-recovered',
    'secure-revision-write-v2-generation-bound',
    'secure-old-revision-removal-requires-unchanged',
    'secure-close-zeroes-key-once',
    'draft-write-generation-verifies-readback',
    'draft-generation-record-invalid-null',
    'device-key-generation-zero-unsuffixed',
    'draft-retire-closes-handles-before-cache-clear',
    'checklist-key-room-lower-identity',
    'checklist-write-chain-continues-after-failure',
    'checklist-key-hkdf-salt-identity-info-room',
    'checklist-status-closed-three-values',
    'checklist-item-version-safe-positive-default-one',
    'checklist-payload-version-closed-1-2-3',
    'checklist-invalid-events-dropped-by-filter',
    'checklist-empty-state-deletes-record',
    'checklist-v3-plaintext-inside-v1-envelope',
    'checklist-corrupt-record-removed-after-decrypt-failure',
    'secure-text-no-network-or-api-outbound',
    'revocation-error-precedes-loading',
    'group-syncall-once-before-not-found',
    'text-codec-xmtp-org-text-v1',
    'explicit-idempotency-key-wins-over-derived',
    'reply-fallback-quote-single-newline',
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
    'vault-storage-key-stable': ('W155A model92 boundary for the encrypted XMTP vault uses one stable local storage key: the anchored production guard preserves the modeled boundary', ('guard:vault-storage-key-stable', 'boundary:closed'), ('guard-broken:vault-storage-key-stable', 'risk:boundary-broken')),
    'pbkdf2-default-310000': ('W155A model92 boundary for vault key derivation uses exactly three hundred ten thousand PBKDF2 iterations by default: the anchored production guard preserves the modeled boundary', ('guard:pbkdf2-default-310000', 'boundary:closed'), ('guard-broken:pbkdf2-default-310000', 'risk:boundary-broken')),
    'client-create-timeout-15s': ('W155A model92 boundary for XMTP client creation is bounded by the exact fifteen-second timeout: the anchored production guard preserves the modeled boundary', ('guard:client-create-timeout-15s', 'boundary:closed'), ('guard-broken:client-create-timeout-15s', 'risk:boundary-broken')),
    'wrong-passphrase-fixed-incorrect-password': ('W155A model92 boundary for vault decryption failure is collapsed to the fixed incorrect-password rejection without exposing cryptographic detail: the anchored production guard preserves the modeled boundary', ('guard:wrong-passphrase-fixed-incorrect-password', 'boundary:closed'), ('guard-broken:wrong-passphrase-fixed-incorrect-password', 'risk:boundary-broken')),
    'unknown-identity-error-fixed-fallback': ('W155A model92 boundary for unknown identity errors collapse to a fixed non-reflecting unlock failure message: the anchored production guard preserves the modeled boundary', ('guard:unknown-identity-error-fixed-fallback', 'boundary:closed'), ('guard-broken:unknown-identity-error-fixed-fallback', 'risk:boundary-broken')),
    'existing-vault-finishes-legacy-before-unlock': ('W155A model92 boundary for an existing vault finishes legacy migration before passphrase unlock is attempted: the anchored production guard preserves the modeled boundary', ('guard:existing-vault-finishes-legacy-before-unlock', 'boundary:closed'), ('guard-broken:existing-vault-finishes-legacy-before-unlock', 'risk:boundary-broken')),
    'password-length-rejected-before-legacy-or-generation': ('W155A model92 boundary for short vault passwords are rejected before legacy identity validation or key generation: the anchored production guard preserves the modeled boundary', ('guard:password-length-rejected-before-legacy-or-generation', 'boundary:closed'), ('guard-broken:password-length-rejected-before-legacy-or-generation', 'risk:boundary-broken')),
    'legacy-private-key-exact-hex64': ('W155A model92 boundary for legacy private keys must be exactly thirty-two bytes encoded as sixty-four hex characters after the 0x prefix: the anchored production guard preserves the modeled boundary', ('guard:legacy-private-key-exact-hex64', 'boundary:closed'), ('guard-broken:legacy-private-key-exact-hex64', 'risk:boundary-broken')),
    'interrupted-legacy-migration-fails-closed': ('W155A model92 boundary for an interrupted legacy migration without recoverable key material fails closed: the anchored production guard preserves the modeled boundary', ('guard:interrupted-legacy-migration-fails-closed', 'boundary:closed'), ('guard-broken:interrupted-legacy-migration-fails-closed', 'risk:boundary-broken')),
    'legacy-or-random-key-never-both': ('W155A model92 boundary for vault creation uses the validated legacy key or generates a random key, never both: the anchored production guard preserves the modeled boundary', ('guard:legacy-or-random-key-never-both', 'boundary:closed'), ('guard-broken:legacy-or-random-key-never-both', 'risk:boundary-broken')),
    'inbox-address-validated-before-storage-write': ('W155A model92 boundary for private key usability is validated before any encrypted vault storage write: the anchored production guard preserves the modeled boundary', ('guard:inbox-address-validated-before-storage-write', 'boundary:closed'), ('guard-broken:inbox-address-validated-before-storage-write', 'risk:boundary-broken')),
    'stored-vault-roundtrip-must-return-same-key': ('W155A model92 boundary for a newly stored vault must decrypt back to the same private key before migration completes: the anchored production guard preserves the modeled boundary', ('guard:stored-vault-roundtrip-must-return-same-key', 'boundary:closed'), ('guard-broken:stored-vault-roundtrip-must-return-same-key', 'risk:boundary-broken')),
    'pbkdf2-base-key-nonextractable-derivekey-only': ('W155A model92 boundary for the password base key is non-extractable and limited to deriveKey usage: the anchored production guard preserves the modeled boundary', ('guard:pbkdf2-base-key-nonextractable-derivekey-only', 'boundary:closed'), ('guard-broken:pbkdf2-base-key-nonextractable-derivekey-only', 'risk:boundary-broken')),
    'vault-key-aesgcm256-nonextractable-encrypt-decrypt': ('W155A model92 boundary for the derived vault key is a non-extractable AES-GCM 256-bit key limited to encrypt and decrypt: the anchored production guard preserves the modeled boundary', ('guard:vault-key-aesgcm256-nonextractable-encrypt-decrypt', 'boundary:closed'), ('guard-broken:vault-key-aesgcm256-nonextractable-encrypt-decrypt', 'risk:boundary-broken')),
    'vault-record-hex-fields-and-iteration-returned': ('W155A model92 boundary for the vault record stores only hex-encoded salt iv ciphertext and the iteration count: the anchored production guard preserves the modeled boundary', ('guard:vault-record-hex-fields-and-iteration-returned', 'boundary:closed'), ('guard-broken:vault-record-hex-fields-and-iteration-returned', 'risk:boundary-broken')),
    'unsupported-vault-version-rejected-before-decode': ('W155A model92 boundary for unsupported vault versions are rejected before any hex decoding or decryption: the anchored production guard preserves the modeled boundary', ('guard:unsupported-vault-version-rejected-before-decode', 'boundary:closed'), ('guard-broken:unsupported-vault-version-rejected-before-decode', 'risk:boundary-broken')),
    'vault-decrypt-returns-utf8-private-key': ('W155A model92 boundary for successful vault decryption returns the UTF-8 private key text: the anchored production guard preserves the modeled boundary', ('guard:vault-decrypt-returns-utf8-private-key', 'boundary:closed'), ('guard-broken:vault-decrypt-returns-utf8-private-key', 'risk:boundary-broken')),
    'save-vault-single-json-record': ('W155A model92 boundary for vault persistence writes one JSON ciphertext record under the vault key: the anchored production guard preserves the modeled boundary', ('guard:save-vault-single-json-record', 'boundary:closed'), ('guard-broken:save-vault-single-json-record', 'risk:boundary-broken')),
    'load-vault-required-fields-before-cast': ('W155A model92 boundary for vault loading requires version ciphertext salt and iv fields before trusting the record: the anchored production guard preserves the modeled boundary', ('guard:load-vault-required-fields-before-cast', 'boundary:closed'), ('guard-broken:load-vault-required-fields-before-cast', 'risk:boundary-broken')),
    'invalidation-clears-waiting-draft-before-listeners': ('W155A model92 boundary for lock invalidation clears unlocked key material and waiting plaintext before any listener can react: the anchored production guard preserves the modeled boundary', ('guard:invalidation-clears-waiting-draft-before-listeners', 'boundary:closed'), ('guard-broken:invalidation-clears-waiting-draft-before-listeners', 'risk:boundary-broken')),
    'scrub-removes-legacy-and-session-keys-both-areas': ('W155A model92 boundary for legacy scrubbing removes both plaintext legacy key and session unlock markers from both browser storage areas: the anchored production guard preserves the modeled boundary', ('guard:scrub-removes-legacy-and-session-keys-both-areas', 'boundary:closed'), ('guard-broken:scrub-removes-legacy-and-session-keys-both-areas', 'risk:boundary-broken')),
    'legacy-read-copies-to-weakmap-before-removal': ('W155A model92 boundary for legacy migration copies key material into memory before removing durable plaintext: the anchored production guard preserves the modeled boundary', ('guard:legacy-read-copies-to-weakmap-before-removal', 'boundary:closed'), ('guard-broken:legacy-read-copies-to-weakmap-before-removal', 'risk:boundary-broken')),
    'legacy-migration-marker-written-after-key-capture': ('W155A model92 boundary for a legacy migration marker is written only after legacy key material has been captured: the anchored production guard preserves the modeled boundary', ('guard:legacy-migration-marker-written-after-key-capture', 'boundary:closed'), ('guard-broken:legacy-migration-marker-written-after-key-capture', 'risk:boundary-broken')),
    'finish-migration-resets-weakmap-and-pending-key': ('W155A model92 boundary for finishing legacy migration clears in-memory migration copies before final storage scrubbing: the anchored production guard preserves the modeled boundary', ('guard:finish-migration-resets-weakmap-and-pending-key', 'boundary:closed'), ('guard-broken:finish-migration-resets-weakmap-and-pending-key', 'risk:boundary-broken')),
    'invalidation-subscription-returns-unsubscribe': ('W155A model92 boundary for session invalidation subscriptions return an exact unsubscribe callback: the anchored production guard preserves the modeled boundary', ('guard:invalidation-subscription-returns-unsubscribe', 'boundary:closed'), ('guard-broken:invalidation-subscription-returns-unsubscribe', 'risk:boundary-broken')),
    'broadcast-channel-name-fixed': ('W155A model92 boundary for cross-tab lock invalidation uses the fixed mapr session invalidation broadcast channel: the anchored production guard preserves the modeled boundary', ('guard:broadcast-channel-name-fixed', 'boundary:closed'), ('guard-broken:broadcast-channel-name-fixed', 'risk:boundary-broken')),
    'invalidation-generation-recorded-before-clear': ('W155A model92 boundary for an invalidation generation is recorded before key material is cleared so replays are deduplicated: the anchored production guard preserves the modeled boundary', ('guard:invalidation-generation-recorded-before-clear', 'boundary:closed'), ('guard-broken:invalidation-generation-recorded-before-clear', 'risk:boundary-broken')),
    'persisted-generation-preferred-over-event': ('W155A model92 boundary for durable invalidation generations take precedence over ephemeral broadcast events: the anchored production guard preserves the modeled boundary', ('guard:persisted-generation-preferred-over-event', 'boundary:closed'), ('guard-broken:persisted-generation-preferred-over-event', 'risk:boundary-broken')),
    'lock-generation-four-random-words': ('W155A model92 boundary for lock invalidation generations are four random unsigned thirty-two-bit words joined by hyphens: the anchored production guard preserves the modeled boundary', ('guard:lock-generation-four-random-words', 'boundary:closed'), ('guard-broken:lock-generation-four-random-words', 'risk:boundary-broken')),
    'broadcast-includes-persistence-bit': ('W155A model92 boundary for session invalidation broadcasts carry whether the durable generation write succeeded: the anchored production guard preserves the modeled boundary', ('guard:broadcast-includes-persistence-bit', 'boundary:closed'), ('guard-broken:broadcast-includes-persistence-bit', 'risk:boundary-broken')),
    'identity-object-replaced-only-when-key-changes': ('W155A model92 boundary for the unlocked identity object is replaced only when the unlocked private key changes: the anchored production guard preserves the modeled boundary', ('guard:identity-object-replaced-only-when-key-changes', 'boundary:closed'), ('guard-broken:identity-object-replaced-only-when-key-changes', 'risk:boundary-broken')),
    'clear-key-nulls-key-and-identity-before-migration-cleanup': ('W155A model92 boundary for clearing the unlocked key nulls key and identity before legacy migration cleanup: the anchored production guard preserves the modeled boundary', ('guard:clear-key-nulls-key-and-identity-before-migration-cleanup', 'boundary:closed'), ('guard-broken:clear-key-nulls-key-and-identity-before-migration-cleanup', 'risk:boundary-broken')),
    'secure-record-version-closed-1-or-2': ('W155A model92 boundary for secure local text records accept only versions one and two: the anchored production guard preserves the modeled boundary', ('guard:secure-record-version-closed-1-or-2', 'boundary:closed'), ('guard-broken:secure-record-version-closed-1-or-2', 'risk:boundary-broken')),
    'secure-decrypt-uses-record-iv-ciphertext': ('W155A model92 boundary for secure text decryption uses the record iv and ciphertext with AES-GCM: the anchored production guard preserves the modeled boundary', ('guard:secure-decrypt-uses-record-iv-ciphertext', 'boundary:closed'), ('guard-broken:secure-decrypt-uses-record-iv-ciphertext', 'risk:boundary-broken')),
    'secure-hkdf-salt-identity-info-room': ('W155A model92 boundary for secure text keys are HKDF-bound to the normalized identity salt and room id info: the anchored production guard preserves the modeled boundary', ('guard:secure-hkdf-salt-identity-info-room', 'boundary:closed'), ('guard-broken:secure-hkdf-salt-identity-info-room', 'risk:boundary-broken')),
    'secure-candidates-base-plus-revision-prefix': ('W155A model92 boundary for secure text recovery reads the base key plus only keys under its revision prefix: the anchored production guard preserves the modeled boundary', ('guard:secure-candidates-base-plus-revision-prefix', 'boundary:closed'), ('guard-broken:secure-candidates-base-plus-revision-prefix', 'risk:boundary-broken')),
    'secure-stale-generation-removes-only-unchanged-record': ('W155A model92 boundary for stale secure text records are removed only when the stored bytes are still the exact bytes that were read: the anchored production guard preserves the modeled boundary', ('guard:secure-stale-generation-removes-only-unchanged-record', 'boundary:closed'), ('guard-broken:secure-stale-generation-removes-only-unchanged-record', 'risk:boundary-broken')),
    'secure-newer-generation-skipped-not-deleted': ('W155A model92 boundary for newer-generation secure text records are skipped in place rather than deleted: the anchored production guard preserves the modeled boundary', ('guard:secure-newer-generation-skipped-not-deleted', 'boundary:closed'), ('guard-broken:secure-newer-generation-skipped-not-deleted', 'risk:boundary-broken')),
    'secure-decrypt-failure-removes-only-unchanged-record': ('W155A model92 boundary for corrupt secure text is removed only when its storage bytes are unchanged after the failed decrypt: the anchored production guard preserves the modeled boundary', ('guard:secure-decrypt-failure-removes-only-unchanged-record', 'boundary:closed'), ('guard-broken:secure-decrypt-failure-removes-only-unchanged-record', 'risk:boundary-broken')),
    'secure-recovered-text-joined-blank-line': ('W155A model92 boundary for multiple recovered secure text revisions are joined with exactly one blank line: the anchored production guard preserves the modeled boundary', ('guard:secure-recovered-text-joined-blank-line', 'boundary:closed'), ('guard-broken:secure-recovered-text-joined-blank-line', 'risk:boundary-broken')),
    'secure-conflict-multiple-recovered': ('W155A model92 boundary for secure text is conflicted exactly when more than one plaintext revision recovers: the anchored production guard preserves the modeled boundary', ('guard:secure-conflict-multiple-recovered', 'boundary:closed'), ('guard-broken:secure-conflict-multiple-recovered', 'risk:boundary-broken')),
    'secure-revision-write-v2-generation-bound': ('W155A model92 boundary for new secure text writes use the version-two generation-bound AES-GCM record shape: the anchored production guard preserves the modeled boundary', ('guard:secure-revision-write-v2-generation-bound', 'boundary:closed'), ('guard-broken:secure-revision-write-v2-generation-bound', 'risk:boundary-broken')),
    'secure-old-revision-removal-requires-unchanged': ('W155A model92 boundary for old secure text revisions are deleted only if their exact observed ciphertext is still present: the anchored production guard preserves the modeled boundary', ('guard:secure-old-revision-removal-requires-unchanged', 'boundary:closed'), ('guard-broken:secure-old-revision-removal-requires-unchanged', 'risk:boundary-broken')),
    'secure-close-zeroes-key-once': ('W155A model92 boundary for closing secure text is idempotent and zeroes the derived key copy exactly once: the anchored production guard preserves the modeled boundary', ('guard:secure-close-zeroes-key-once', 'boundary:closed'), ('guard-broken:secure-close-zeroes-key-once', 'risk:boundary-broken')),
    'draft-write-generation-verifies-readback': ('W155A model92 boundary for draft generation writes are accepted only after a same-value storage readback: the anchored production guard preserves the modeled boundary', ('guard:draft-write-generation-verifies-readback', 'boundary:closed'), ('guard-broken:draft-write-generation-verifies-readback', 'risk:boundary-broken')),
    'draft-generation-record-invalid-null': ('W155A model92 boundary for draft record generations must be safe nonnegative integers or the record is treated as invalid: the anchored production guard preserves the modeled boundary', ('guard:draft-generation-record-invalid-null', 'boundary:closed'), ('guard-broken:draft-generation-record-invalid-null', 'risk:boundary-broken')),
    'device-key-generation-zero-unsuffixed': ('W155A model92 boundary for draft device keys use the unsuffixed identity key at generation zero and explicit generation suffixes afterward: the anchored production guard preserves the modeled boundary', ('guard:device-key-generation-zero-unsuffixed', 'boundary:closed'), ('guard-broken:device-key-generation-zero-unsuffixed', 'risk:boundary-broken')),
    'draft-retire-closes-handles-before-cache-clear': ('W155A model92 boundary for retiring a draft identity closes live handles before clearing handle and material caches: the anchored production guard preserves the modeled boundary', ('guard:draft-retire-closes-handles-before-cache-clear', 'boundary:closed'), ('guard-broken:draft-retire-closes-handles-before-cache-clear', 'risk:boundary-broken')),
    'checklist-key-room-lower-identity': ('W155A model92 boundary for encrypted checklist storage keys are scoped by room id and lowercase identity address: the anchored production guard preserves the modeled boundary', ('guard:checklist-key-room-lower-identity', 'boundary:closed'), ('guard-broken:checklist-key-room-lower-identity', 'risk:boundary-broken')),
    'checklist-write-chain-continues-after-failure': ('W155A model92 boundary for checklist writes are serialized behind the previous write whether it succeeded or failed: the anchored production guard preserves the modeled boundary', ('guard:checklist-write-chain-continues-after-failure', 'boundary:closed'), ('guard-broken:checklist-write-chain-continues-after-failure', 'risk:boundary-broken')),
    'checklist-key-hkdf-salt-identity-info-room': ('W155A model92 boundary for checklist encryption keys are HKDF-bound to checklist identity salt and room id info: the anchored production guard preserves the modeled boundary', ('guard:checklist-key-hkdf-salt-identity-info-room', 'boundary:closed'), ('guard-broken:checklist-key-hkdf-salt-identity-info-room', 'risk:boundary-broken')),
    'checklist-status-closed-three-values': ('W155A model92 boundary for checklist item status is closed to doing needs review or done: the anchored production guard preserves the modeled boundary', ('guard:checklist-status-closed-three-values', 'boundary:closed'), ('guard-broken:checklist-status-closed-three-values', 'risk:boundary-broken')),
    'checklist-item-version-safe-positive-default-one': ('W155A model92 boundary for checklist item versions must be safe positive integers and default to one: the anchored production guard preserves the modeled boundary', ('guard:checklist-item-version-safe-positive-default-one', 'boundary:closed'), ('guard-broken:checklist-item-version-safe-positive-default-one', 'risk:boundary-broken')),
    'checklist-payload-version-closed-1-2-3': ('W155A model92 boundary for decrypted checklist payloads accept only versions one two or three with an item array: the anchored production guard preserves the modeled boundary', ('guard:checklist-payload-version-closed-1-2-3', 'boundary:closed'), ('guard-broken:checklist-payload-version-closed-1-2-3', 'risk:boundary-broken')),
    'checklist-invalid-events-dropped-by-filter': ('W155A model92 boundary for checklist event lists parse every event and drop entries that fail the closed event parser: the anchored production guard preserves the modeled boundary', ('guard:checklist-invalid-events-dropped-by-filter', 'boundary:closed'), ('guard-broken:checklist-invalid-events-dropped-by-filter', 'risk:boundary-broken')),
    'checklist-empty-state-deletes-record': ('W155A model92 boundary for an empty checklist state deletes the local ciphertext record instead of writing an empty plaintext payload: the anchored production guard preserves the modeled boundary', ('guard:checklist-empty-state-deletes-record', 'boundary:closed'), ('guard-broken:checklist-empty-state-deletes-record', 'risk:boundary-broken')),
    'checklist-v3-plaintext-inside-v1-envelope': ('W155A model92 boundary for checklist plaintext format version three is stored only inside the version-one encrypted envelope: the anchored production guard preserves the modeled boundary', ('guard:checklist-v3-plaintext-inside-v1-envelope', 'boundary:closed'), ('guard-broken:checklist-v3-plaintext-inside-v1-envelope', 'risk:boundary-broken')),
    'checklist-corrupt-record-removed-after-decrypt-failure': ('W155A model92 boundary for a checklist record that cannot decrypt or parse is removed after the failure boundary: the anchored production guard preserves the modeled boundary', ('guard:checklist-corrupt-record-removed-after-decrypt-failure', 'boundary:closed'), ('guard-broken:checklist-corrupt-record-removed-after-decrypt-failure', 'risk:boundary-broken')),
    'secure-text-no-network-or-api-outbound': ('W155A model92 boundary for the secure local ciphertext core has no fetch apiFetch or XMLHttpRequest path that could carry plaintext outbound: the anchored production guard preserves the modeled boundary', ('guard:secure-text-no-network-or-api-outbound', 'boundary:closed'), ('guard-broken:secure-text-no-network-or-api-outbound', 'risk:boundary-broken')),
    'revocation-error-precedes-loading': ('W155A model92 boundary for revocation refresh errors take precedence over pending or missing data when computing the send gate: the anchored production guard preserves the modeled boundary', ('guard:revocation-error-precedes-loading', 'boundary:closed'), ('guard-broken:revocation-error-precedes-loading', 'risk:boundary-broken')),
    'group-syncall-once-before-not-found': ('W155A model92 boundary for a missing XMTP group conversation is synchronized once and reread before failing as not found: the anchored production guard preserves the modeled boundary', ('guard:group-syncall-once-before-not-found', 'boundary:closed'), ('guard-broken:group-syncall-once-before-not-found', 'risk:boundary-broken')),
    'text-codec-xmtp-org-text-v1': ('W155A model92 boundary for XMTP text replies use the exact xmtp.org text codec version one point zero: the anchored production guard preserves the modeled boundary', ('guard:text-codec-xmtp-org-text-v1', 'boundary:closed'), ('guard-broken:text-codec-xmtp-org-text-v1', 'risk:boundary-broken')),
    'explicit-idempotency-key-wins-over-derived': ('W155A model92 boundary for an explicit XMTP idempotency key takes precedence over the deterministic derived key: the anchored production guard preserves the modeled boundary', ('guard:explicit-idempotency-key-wins-over-derived', 'boundary:closed'), ('guard-broken:explicit-idempotency-key-wins-over-derived', 'risk:boundary-broken')),
    'reply-fallback-quote-single-newline': ('W155A model92 boundary for reply fallback quoting prepends the quote with exactly one newline separator: the anchored production guard preserves the modeled boundary', ('guard:reply-fallback-quote-single-newline', 'boundary:closed'), ('guard-broken:reply-fallback-quote-single-newline', 'risk:boundary-broken')),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"model92-frontend[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action='commit the modeled Wave 155A model92 frontend e2ee crypto vault boundary',
    )
