"""Model 72 — frontend chunked attachment integrity and cancellation boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'frontend-chunked-attachment-integrity-cancellation-boundary'

CASE_ORDER = ('plaintext-size-ceiling-before-encrypt', 'key-and-iv-random-lengths', 'base-iv-high-bit-clamped', 'per-chunk-iv-indexed', 'chunk-aad-binds-context', 'chunk-ciphertext-digest-recorded', 'manifest-encrypted-fixed-bucket', 'manifest-ciphertext-hash-verified', 'manifest-magic-length-checked', 'manifest-byte-size-validated', 'manifest-chunk-count-matches-size', 'manifest-digest-vector-length-exact', 'baseiv-decoded-length-exact', 'conflicted-inbound-fails-integrity', 'missing-chunk-incomplete', 'chunk-ciphertext-length-exact', 'chunk-digest-verified-before-decrypt', 'final-plaintext-sha256-verified', 'inbound-conflict-marks-reception', 'cancel-aborts-controller-and-marks-cancelling')


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    events: tuple[str, ...] = ()
    facts: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASE_ORDER)


CASES = boundary_cases(CASE_ORDER, {
    'plaintext-size-ceiling-before-encrypt': ('chunked attachment encryption rejects oversize plaintext before key use', ('guard:plaintext-size-ceiling-before-encrypt', 'boundary:closed'), ('guard-broken:plaintext-size-ceiling-before-encrypt', 'risk:plaintext-size-ceiling-before-encrypt-boundary-broken')),
    'key-and-iv-random-lengths': ('chunked attachments use fresh random thirty-two byte keys and twelve byte base IVs', ('guard:key-and-iv-random-lengths', 'boundary:closed'), ('guard-broken:key-and-iv-random-lengths', 'risk:key-and-iv-random-lengths-boundary-broken')),
    'base-iv-high-bit-clamped': ('chunked attachment base IVs clamp the high bit before per-chunk derivation', ('guard:base-iv-high-bit-clamped', 'boundary:closed'), ('guard-broken:base-iv-high-bit-clamped', 'risk:base-iv-high-bit-clamped-boundary-broken')),
    'per-chunk-iv-indexed': ('each chunk IV is derived by adding the chunk index to the final counter word', ('guard:per-chunk-iv-indexed', 'boundary:closed'), ('guard-broken:per-chunk-iv-indexed', 'risk:per-chunk-iv-indexed-boundary-broken')),
    'chunk-aad-binds-context': ('chunk AEAD additional data binds attachment id chunk index chunk count and plaintext hash', ('guard:chunk-aad-binds-context', 'boundary:closed'), ('guard-broken:chunk-aad-binds-context', 'risk:chunk-aad-binds-context-boundary-broken')),
    'chunk-ciphertext-digest-recorded': ('every encrypted chunk digest is recorded in the signed manifest data', ('guard:chunk-ciphertext-digest-recorded', 'boundary:closed'), ('guard-broken:chunk-ciphertext-digest-recorded', 'risk:chunk-ciphertext-digest-recorded-boundary-broken')),
    'manifest-encrypted-fixed-bucket': ('chunked manifests are accepted only in the fixed sixteen kilobyte ciphertext bucket', ('guard:manifest-encrypted-fixed-bucket', 'boundary:closed'), ('guard-broken:manifest-encrypted-fixed-bucket', 'risk:manifest-encrypted-fixed-bucket-boundary-broken')),
    'manifest-ciphertext-hash-verified': ('manifest ciphertext hash verification happens before decryption', ('guard:manifest-ciphertext-hash-verified', 'boundary:closed'), ('guard-broken:manifest-ciphertext-hash-verified', 'risk:manifest-ciphertext-hash-verified-boundary-broken')),
    'manifest-magic-length-checked': ('manifest plaintext must match the fixed length and magic prefix', ('guard:manifest-magic-length-checked', 'boundary:closed'), ('guard-broken:manifest-magic-length-checked', 'risk:manifest-magic-length-checked-boundary-broken')),
    'manifest-byte-size-validated': ('manifest byte size is a safe nonnegative integer within the attachment ceiling', ('guard:manifest-byte-size-validated', 'boundary:closed'), ('guard-broken:manifest-byte-size-validated', 'risk:manifest-byte-size-validated-boundary-broken')),
    'manifest-chunk-count-matches-size': ('manifest chunk count exactly matches the declared byte size', ('guard:manifest-chunk-count-matches-size', 'boundary:closed'), ('guard-broken:manifest-chunk-count-matches-size', 'risk:manifest-chunk-count-matches-size-boundary-broken')),
    'manifest-digest-vector-length-exact': ('manifest digest vectors decode to exactly thirty-two bytes per chunk', ('guard:manifest-digest-vector-length-exact', 'boundary:closed'), ('guard-broken:manifest-digest-vector-length-exact', 'risk:manifest-digest-vector-length-exact-boundary-broken')),
    'baseiv-decoded-length-exact': ('manifest base IVs decode to exactly twelve bytes', ('guard:baseiv-decoded-length-exact', 'boundary:closed'), ('guard-broken:baseiv-decoded-length-exact', 'risk:baseiv-decoded-length-exact-boundary-broken')),
    'conflicted-inbound-fails-integrity': ('conflicting inbound chunks fail closed as integrity mismatches', ('guard:conflicted-inbound-fails-integrity', 'boundary:closed'), ('guard-broken:conflicted-inbound-fails-integrity', 'risk:conflicted-inbound-fails-integrity-boundary-broken')),
    'missing-chunk-incomplete': ('missing chunks fail as incomplete before plaintext assembly', ('guard:missing-chunk-incomplete', 'boundary:closed'), ('guard-broken:missing-chunk-incomplete', 'risk:missing-chunk-incomplete-boundary-broken')),
    'chunk-ciphertext-length-exact': ('each chunk ciphertext length must equal expected plaintext length plus the AEAD tag', ('guard:chunk-ciphertext-length-exact', 'boundary:closed'), ('guard-broken:chunk-ciphertext-length-exact', 'risk:chunk-ciphertext-length-exact-boundary-broken')),
    'chunk-digest-verified-before-decrypt': ('each chunk digest is verified before authenticated decryption is attempted', ('guard:chunk-digest-verified-before-decrypt', 'boundary:closed'), ('guard-broken:chunk-digest-verified-before-decrypt', 'risk:chunk-digest-verified-before-decrypt-boundary-broken')),
    'final-plaintext-sha256-verified': ('assembled plaintext is accepted only when its final SHA-256 matches the manifest', ('guard:final-plaintext-sha256-verified', 'boundary:closed'), ('guard-broken:final-plaintext-sha256-verified', 'risk:final-plaintext-sha256-verified-boundary-broken')),
    'inbound-conflict-marks-reception': ('same-index differing ciphertext marks the inbound reception conflicted', ('guard:inbound-conflict-marks-reception', 'boundary:closed'), ('guard-broken:inbound-conflict-marks-reception', 'risk:inbound-conflict-marks-reception-boundary-broken')),
    'cancel-aborts-controller-and-marks-cancelling': ('canceling an outbound send marks progress canceling and aborts its controller', ('guard:cancel-aborts-controller-and-marks-cancelling', 'boundary:closed'), ('guard-broken:cancel-aborts-controller-and-marks-cancelling', 'risk:cancel-aborts-controller-and-marks-cancelling-boundary-broken')),
})


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return f"model72[{s.case}, facts={s.facts}, outcome={s.outcome}]"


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
        action="commit the modeled Wave 129A production boundary",
    )
