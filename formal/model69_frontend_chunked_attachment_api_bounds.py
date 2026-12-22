"""Model 69 — frontend chunked attachment and API session boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'frontend-chunked-attachment-api-boundary'

CASE_ORDER = ('chunk-iv-copy-counter-index', 'chunk-aad-binds-id-index-count-digest', 'manifest-v1-kind-exact', 'manifest-metadata-bounds-closed', 'manifest-count-byte-size-exact', 'manifest-digest-length-exact', 'manifest-baseiv-length-exact', 'manifest-envelope-padded-bucket-exact', 'manifest-iv-high-bit-domain-separated', 'chunk-encryption-index-iv-aad', 'manifest-ciphertext-hash-before-decrypt', 'chunk-digest-before-decrypt', 'plaintext-digest-after-reassembly', 'parse-frame-wire-cap-before-json', 'inbound-conflict-marks-poison', 'inbound-copy-and-global-eviction', 'outbound-copy-cap-aborts-oldest', 'send-manifest-before-ordered-chunks', 'cancel-progress-before-abort-singleflight', 'api-401-logout-preserves-current-target')


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    events: tuple[str, ...] = ()
    facts: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASE_ORDER)


CASES = boundary_cases(CASE_ORDER, {
    'chunk-iv-copy-counter-index': ('each chunk initialization vector is a copy of the base IV with only the counter word advanced by the chunk index', ('guard:chunk-iv-copy-counter-index', 'boundary:closed'), ('guard-broken:chunk-iv-copy-counter-index', 'risk:nonce-reuse-across-chunks')),
    'chunk-aad-binds-id-index-count-digest': ('chunk authenticated data binds the attachment id chunk index chunk count and plaintext digest', ('guard:chunk-aad-binds-id-index-count-digest', 'boundary:closed'), ('guard-broken:chunk-aad-binds-id-index-count-digest', 'risk:ciphertext-moved-across-chunk-or-file')),
    'manifest-v1-kind-exact': ('a chunked attachment manifest must have exactly version one and the closed manifest kind', ('guard:manifest-v1-kind-exact', 'boundary:closed'), ('guard-broken:manifest-v1-kind-exact', 'risk:foreign-envelope-accepted-as-manifest')),
    'manifest-metadata-bounds-closed': ('manifest identifiers names MIME types byte size and plaintext hash all use closed bounded shapes', ('guard:manifest-metadata-bounds-closed', 'boundary:closed'), ('guard-broken:manifest-metadata-bounds-closed', 'risk:oversized-or-malformed-manifest-trusted')),
    'manifest-count-byte-size-exact': ('the manifest chunk count must exactly match the declared byte size', ('guard:manifest-count-byte-size-exact', 'boundary:closed'), ('guard-broken:manifest-count-byte-size-exact', 'risk:missing-or-extra-chunk-accepted')),
    'manifest-digest-length-exact': ('the manifest carries exactly one SHA-256 digest for every declared chunk', ('guard:manifest-digest-length-exact', 'boundary:closed'), ('guard-broken:manifest-digest-length-exact', 'risk:chunk-integrity-proof-truncated')),
    'manifest-baseiv-length-exact': ('the manifest base IV must decode to exactly the AES-GCM IV length', ('guard:manifest-baseiv-length-exact', 'boundary:closed'), ('guard-broken:manifest-baseiv-length-exact', 'risk:wrong-nonce-shape-accepted')),
    'manifest-envelope-padded-bucket-exact': ('manifest plaintext is randomized padding magic length and JSON in the exact fixed bucket before encryption', ('guard:manifest-envelope-padded-bucket-exact', 'boundary:closed'), ('guard-broken:manifest-envelope-padded-bucket-exact', 'risk:manifest-size-or-shape-oracle')),
    'manifest-iv-high-bit-domain-separated': ('manifest IVs set the high bit so they cannot collide with chunk IVs derived from the cleared-base counter space', ('guard:manifest-iv-high-bit-domain-separated', 'boundary:closed'), ('guard-broken:manifest-iv-high-bit-domain-separated', 'risk:manifest-chunk-nonce-collision')),
    'chunk-encryption-index-iv-aad': ('each plaintext chunk is encrypted with its index-derived IV and context-bound additional data', ('guard:chunk-encryption-index-iv-aad', 'boundary:closed'), ('guard-broken:chunk-encryption-index-iv-aad', 'risk:chunk-reordered-or-replayed')),
    'manifest-ciphertext-hash-before-decrypt': ('a received manifest ciphertext hash is verified before key import or decryption', ('guard:manifest-ciphertext-hash-before-decrypt', 'boundary:closed'), ('guard-broken:manifest-ciphertext-hash-before-decrypt', 'risk:tampered-manifest-decrypted')),
    'chunk-digest-before-decrypt': ('each received chunk digest matches the manifest before any AES-GCM decryption is attempted', ('guard:chunk-digest-before-decrypt', 'boundary:closed'), ('guard-broken:chunk-digest-before-decrypt', 'risk:tampered-chunk-decrypted')),
    'plaintext-digest-after-reassembly': ('the fully reassembled plaintext must match the manifest plaintext digest before being returned', ('guard:plaintext-digest-after-reassembly', 'boundary:closed'), ('guard-broken:plaintext-digest-after-reassembly', 'risk:partial-or-substituted-file-returned')),
    'parse-frame-wire-cap-before-json': ('chunk frame parsing enforces the wire byte cap before JSON parsing or allocation', ('guard:parse-frame-wire-cap-before-json', 'boundary:closed'), ('guard-broken:parse-frame-wire-cap-before-json', 'risk:oversized-frame-parsed')),
    'inbound-conflict-marks-poison': ('a conflicting ciphertext for an already received chunk poisons the entry and never overwrites the first bytes', ('guard:inbound-conflict-marks-poison', 'boundary:closed'), ('guard-broken:inbound-conflict-marks-poison', 'risk:attacker-overwrites-valid-chunk')),
    'inbound-copy-and-global-eviction': ('inbound ciphertext is copied before storage and global count and byte limits trigger eviction', ('guard:inbound-copy-and-global-eviction', 'boundary:closed'), ('guard-broken:inbound-copy-and-global-eviction', 'risk:mutable-or-unbounded-inbound-buffer')),
    'outbound-copy-cap-aborts-oldest': ('outbound chunks are copied and the bounded outbound cache aborts then evicts the oldest send', ('guard:outbound-copy-cap-aborts-oldest', 'boundary:closed'), ('guard-broken:outbound-copy-cap-aborts-oldest', 'risk:mutable-or-unbounded-outbound-state')),
    'send-manifest-before-ordered-chunks': ('an outbound transfer sends the manifest first then awaits each chunk in index order', ('guard:send-manifest-before-ordered-chunks', 'boundary:closed'), ('guard-broken:send-manifest-before-ordered-chunks', 'risk:receiver-sees-unordered-or-premature-chunks')),
    'cancel-progress-before-abort-singleflight': ('canceling an active send first publishes cancelling progress and then aborts the single active controller', ('guard:cancel-progress-before-abort-singleflight', 'boundary:closed'), ('guard-broken:cancel-progress-before-abort-singleflight', 'risk:lost-cancel-state-or-double-send')),
    'api-401-logout-preserves-current-target': ('an authenticated 401 logs out locally and redirects to login with the full current path query and hash encoded as next', ('guard:api-401-logout-preserves-current-target', 'boundary:closed'), ('guard-broken:api-401-logout-preserves-current-target', 'risk:session-survives-401-or-return-target-lost')),
})


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return f"model69[{s.case}, facts={s.facts}, outcome={s.outcome}]"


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
        action="commit the modeled Wave 126A production boundary",
    )
