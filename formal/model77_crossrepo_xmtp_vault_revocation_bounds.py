"""Model 77 — cross-repo XMTP vault revocation and zero-plaintext boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = "wave134a-crossrepo-xmtp-vault-revocation-boundary"

CASE_ORDER = (
    "revocation-gate-error-precedence",
    "unclosed-revocation-exact-revoking",
    "assert-gate-fixed-message-recheck",
    "deliver-gate-before-transport-send",
    "non-xmtp-no-send-false",
    "idempotency-deterministic-sha256-fallback",
    "xmtp-text-codec-closed-utf8",
    "reply-codec-or-fallback-quote-order",
    "vault-password-min-before-storage",
    "legacy-key-shape-before-migration",
    "pbkdf2-sha256-aesgcm256-exact",
    "vault-random-salt16-iv12-v1",
    "store-verify-roundtrip-before-migration-finish",
    "decrypt-wrong-password-fixed-error",
    "vault-load-shape-failclosed",
    "cancel-terminates-workers-before-reject",
    "late-cancelled-client-closed-not-resolved",
    "reset-removes-vault-legacy-lock",
    "sign-requires-unlocked-key-local",
    "plaintext-guard-room-id-only",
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
    "revocation-gate-error-precedence": ("revocation send-gate errors take precedence over loading and blocked states", ("guard:revocation-gate-error-precedence", "boundary:closed"), ("guard-broken:revocation-gate-error-precedence", "risk:revocation-gate-error-precedence-boundary-broken")),
    "unclosed-revocation-exact-revoking": ("only rows still in the exact revoking state block encrypted sends", ("guard:unclosed-revocation-exact-revoking", "boundary:closed"), ("guard-broken:unclosed-revocation-exact-revoking", "risk:unclosed-revocation-exact-revoking-boundary-broken")),
    "assert-gate-fixed-message-recheck": ("non-clear revocation gates fail with fixed copy and then recheck revoking rows", ("guard:assert-gate-fixed-message-recheck", "boundary:closed"), ("guard-broken:assert-gate-fixed-message-recheck", "risk:assert-gate-fixed-message-recheck-boundary-broken")),
    "deliver-gate-before-transport-send": ("outgoing delivery evaluates the revocation gate before transport selection or XMTP sending", ("guard:deliver-gate-before-transport-send", "boundary:closed"), ("guard-broken:deliver-gate-before-transport-send", "risk:deliver-gate-before-transport-send-boundary-broken")),
    "non-xmtp-no-send-false": ("non-XMTP or missing-group delivery returns undelivered without network work", ("guard:non-xmtp-no-send-false", "boundary:closed"), ("guard-broken:non-xmtp-no-send-false", "risk:non-xmtp-no-send-false-boundary-broken")),
    "idempotency-deterministic-sha256-fallback": ("default XMTP idempotency keys are deterministic mapr-prefixed digests with deterministic fallback", ("guard:idempotency-deterministic-sha256-fallback", "boundary:closed"), ("guard-broken:idempotency-deterministic-sha256-fallback", "risk:idempotency-deterministic-sha256-fallback-boundary-broken")),
    "xmtp-text-codec-closed-utf8": ("XMTP text uses the closed xmtp.org text content type empty parameters and UTF-8 bytes", ("guard:xmtp-text-codec-closed-utf8", "boundary:closed"), ("guard-broken:xmtp-text-codec-closed-utf8", "risk:xmtp-text-codec-closed-utf8-boundary-broken")),
    "reply-codec-or-fallback-quote-order": ("XMTP replies use the reply codec when available otherwise prepend exactly the fallback quote before content", ("guard:reply-codec-or-fallback-quote-order", "boundary:closed"), ("guard-broken:reply-codec-or-fallback-quote-order", "risk:reply-codec-or-fallback-quote-order-boundary-broken")),
    "vault-password-min-before-storage": ("new XMTP identity vaults reject short passwords before key generation or storage", ("guard:vault-password-min-before-storage", "boundary:closed"), ("guard-broken:vault-password-min-before-storage", "risk:vault-password-min-before-storage-boundary-broken")),
    "legacy-key-shape-before-migration": ("legacy XMTP private keys must match the exact 32-byte hex shape before migration", ("guard:legacy-key-shape-before-migration", "boundary:closed"), ("guard-broken:legacy-key-shape-before-migration", "risk:legacy-key-shape-before-migration-boundary-broken")),
    "pbkdf2-sha256-aesgcm256-exact": ("vault encryption derives PBKDF2 SHA-256 keys for AES-GCM-256 encrypt and decrypt use", ("guard:pbkdf2-sha256-aesgcm256-exact", "boundary:closed"), ("guard-broken:pbkdf2-sha256-aesgcm256-exact", "risk:pbkdf2-sha256-aesgcm256-exact-boundary-broken")),
    "vault-random-salt16-iv12-v1": ("encrypted XMTP vaults use random sixteen-byte salts twelve-byte IVs and version one", ("guard:vault-random-salt16-iv12-v1", "boundary:closed"), ("guard-broken:vault-random-salt16-iv12-v1", "risk:vault-random-salt16-iv12-v1-boundary-broken")),
    "store-verify-roundtrip-before-migration-finish": ("a newly stored XMTP vault must decrypt to the same key before legacy migration is finished", ("guard:store-verify-roundtrip-before-migration-finish", "boundary:closed"), ("guard-broken:store-verify-roundtrip-before-migration-finish", "risk:store-verify-roundtrip-before-migration-finish-boundary-broken")),
    "decrypt-wrong-password-fixed-error": ("vault AES-GCM failure collapses to the closed incorrect-password error", ("guard:decrypt-wrong-password-fixed-error", "boundary:closed"), ("guard-broken:decrypt-wrong-password-fixed-error", "risk:decrypt-wrong-password-fixed-error-boundary-broken")),
    "vault-load-shape-failclosed": ("local vault loading accepts only complete version-one vault objects and otherwise returns null", ("guard:vault-load-shape-failclosed", "boundary:closed"), ("guard-broken:vault-load-shape-failclosed", "risk:vault-load-shape-failclosed-boundary-broken")),
    "cancel-terminates-workers-before-reject": ("cancelling XMTP client creation terminates captured workers before rejecting the task", ("guard:cancel-terminates-workers-before-reject", "boundary:closed"), ("guard-broken:cancel-terminates-workers-before-reject", "risk:cancel-terminates-workers-before-reject-boundary-broken")),
    "late-cancelled-client-closed-not-resolved": ("a client that arrives after cancellation or settlement is closed and never resolved", ("guard:late-cancelled-client-closed-not-resolved", "boundary:closed"), ("guard-broken:late-cancelled-client-closed-not-resolved", "risk:late-cancelled-client-closed-not-resolved-boundary-broken")),
    "reset-removes-vault-legacy-lock": ("local identity reset removes vault and legacy storage then clears the unlocked in-memory identity", ("guard:reset-removes-vault-legacy-lock", "boundary:closed"), ("guard-broken:reset-removes-vault-legacy-lock", "risk:reset-removes-vault-legacy-lock-boundary-broken")),
    "sign-requires-unlocked-key-local": ("XMTP message signing requires an unlocked in-memory key and keeps the private key inside the module", ("guard:sign-requires-unlocked-key-local", "boundary:closed"), ("guard-broken:sign-requires-unlocked-key-local", "risk:sign-requires-unlocked-key-local-boundary-broken")),
    "plaintext-guard-room-id-only": ("the backend plaintext-storage exception carries only the room id and no message content", ("guard:plaintext-guard-room-id-only", "boundary:closed"), ("guard-broken:plaintext-guard-room-id-only", "risk:plaintext-guard-room-id-only-boundary-broken")),
})


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return f"model77[{s.case}, facts={s.facts}, outcome={s.outcome}]"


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
        action="commit the modeled Wave 134A cross-repo XMTP vault revocation and zero-plaintext boundary",
    )
