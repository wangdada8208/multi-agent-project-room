"""Model 73 — attachment cryptography transport and cancellation boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'attachment-crypto-transport-cancel-boundary'

CASE_ORDER = ('first-fitting-bucket-or-too-large', 'attachment-key-decoded-length-exact', 'envelope-string-cap-before-json-parse', 'envelope-iv-ciphertext-lengths-exact', 'encrypt-key-nonextractable-encrypt-only', 'decrypt-overrun-rejected-before-crypto', 'decrypt-consumes-exact-ciphertext', 'payload-boundary-overflow-rejected-before-copy', 'transfer-metadata-shape-bounds', 'transfer-object-deep-frozen-after-validation', 'inline-serialization-cap-before-emission', 'inline-message-cap-before-parse', 'invalid-attachment-placeholder-without-cache', 'chunk-frames-hidden-even-when-malformed', 'identical-duplicate-chunk-no-overwrite-or-poison', 'outbound-registration-validated-before-ingestion', 'send-active-controller-singleflight', 'send-abort-checked-around-network-steps', 'send-success-deletes-outbound-before-sent-progress', 'send-finally-clears-controller-only-same-outbound')


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    events: tuple[str, ...] = ()
    facts: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASE_ORDER)


CASES = boundary_cases(CASE_ORDER, {
    'first-fitting-bucket-or-too-large': ('attachment encryption chooses the first bucket whose plaintext capacity fits or fails too large', ('guard:first-fitting-bucket-or-too-large', 'boundary:closed'), ('guard-broken:first-fitting-bucket-or-too-large', 'risk:first-fitting-bucket-or-too-large-boundary-broken')),
    'attachment-key-decoded-length-exact': ('an attachment key is accepted only when it decodes to exactly thirty-two bytes', ('guard:attachment-key-decoded-length-exact', 'boundary:closed'), ('guard-broken:attachment-key-decoded-length-exact', 'risk:attachment-key-decoded-length-exact-boundary-broken')),
    'envelope-string-cap-before-json-parse': ('encoded attachment envelopes hit the wire-size cap before JSON parsing', ('guard:envelope-string-cap-before-json-parse', 'boundary:closed'), ('guard-broken:envelope-string-cap-before-json-parse', 'risk:envelope-string-cap-before-json-parse-boundary-broken')),
    'envelope-iv-ciphertext-lengths-exact': ('attachment envelope IV and ciphertext decoded lengths exactly match the crypto layout', ('guard:envelope-iv-ciphertext-lengths-exact', 'boundary:closed'), ('guard-broken:envelope-iv-ciphertext-lengths-exact', 'risk:envelope-iv-ciphertext-lengths-exact-boundary-broken')),
    'encrypt-key-nonextractable-encrypt-only': ('attachment encryption imports random key bytes as a nonextractable encrypt-only AES-GCM key', ('guard:encrypt-key-nonextractable-encrypt-only', 'boundary:closed'), ('guard-broken:encrypt-key-nonextractable-encrypt-only', 'risk:encrypt-key-nonextractable-encrypt-only-boundary-broken')),
    'decrypt-overrun-rejected-before-crypto': ('chunk decryption rejects ciphertext overruns before invoking AES-GCM', ('guard:decrypt-overrun-rejected-before-crypto', 'boundary:closed'), ('guard-broken:decrypt-overrun-rejected-before-crypto', 'risk:decrypt-overrun-rejected-before-crypto-boundary-broken')),
    'decrypt-consumes-exact-ciphertext': ('attachment decryption accepts only exact consumption of the declared ciphertext', ('guard:decrypt-consumes-exact-ciphertext', 'boundary:closed'), ('guard-broken:decrypt-consumes-exact-ciphertext', 'risk:decrypt-consumes-exact-ciphertext-boundary-broken')),
    'payload-boundary-overflow-rejected-before-copy': ('protected payload length overflow is rejected before plaintext bytes are copied out', ('guard:payload-boundary-overflow-rejected-before-copy', 'boundary:closed'), ('guard-broken:payload-boundary-overflow-rejected-before-copy', 'risk:payload-boundary-overflow-rejected-before-copy-boundary-broken')),
    'transfer-metadata-shape-bounds': ('inline attachment transfer ids names MIME types sizes and timestamps use closed bounded shapes', ('guard:transfer-metadata-shape-bounds', 'boundary:closed'), ('guard-broken:transfer-metadata-shape-bounds', 'risk:transfer-metadata-shape-bounds-boundary-broken')),
    'transfer-object-deep-frozen-after-validation': ('validated inline attachment transfer objects and envelopes are frozen before use', ('guard:transfer-object-deep-frozen-after-validation', 'boundary:closed'), ('guard-broken:transfer-object-deep-frozen-after-validation', 'risk:transfer-object-deep-frozen-after-validation-boundary-broken')),
    'inline-serialization-cap-before-emission': ('inline attachment messages measure UTF-8 transport bytes and reject oversize before emission', ('guard:inline-serialization-cap-before-emission', 'boundary:closed'), ('guard-broken:inline-serialization-cap-before-emission', 'risk:inline-serialization-cap-before-emission-boundary-broken')),
    'inline-message-cap-before-parse': ('inline attachment messages hit the transport byte cap before JSON parsing', ('guard:inline-message-cap-before-parse', 'boundary:closed'), ('guard-broken:inline-message-cap-before-parse', 'risk:inline-message-cap-before-parse-boundary-broken')),
    'invalid-attachment-placeholder-without-cache': ('invalid inline attachments render a placeholder and are not cached as openable attachment metadata', ('guard:invalid-attachment-placeholder-without-cache', 'boundary:closed'), ('guard-broken:invalid-attachment-placeholder-without-cache', 'risk:invalid-attachment-placeholder-without-cache-boundary-broken')),
    'chunk-frames-hidden-even-when-malformed': ('chunked attachment frames never enter the visible message list even when malformed', ('guard:chunk-frames-hidden-even-when-malformed', 'boundary:closed'), ('guard-broken:chunk-frames-hidden-even-when-malformed', 'risk:chunk-frames-hidden-even-when-malformed-boundary-broken')),
    'identical-duplicate-chunk-no-overwrite-or-poison': ('an identical duplicate chunk returns without overwriting or poisoning the first ciphertext', ('guard:identical-duplicate-chunk-no-overwrite-or-poison', 'boundary:closed'), ('guard-broken:identical-duplicate-chunk-no-overwrite-or-poison', 'risk:identical-duplicate-chunk-no-overwrite-or-poison-boundary-broken')),
    'outbound-registration-validated-before-ingestion': ('outbound attachment id and chunk-count validation happen before chunks are ingested or cached', ('guard:outbound-registration-validated-before-ingestion', 'boundary:closed'), ('guard-broken:outbound-registration-validated-before-ingestion', 'risk:outbound-registration-validated-before-ingestion-boundary-broken')),
    'send-active-controller-singleflight': ('an outbound attachment with an active controller cannot be sent twice concurrently', ('guard:send-active-controller-singleflight', 'boundary:closed'), ('guard-broken:send-active-controller-singleflight', 'risk:send-active-controller-singleflight-boundary-broken')),
    'send-abort-checked-around-network-steps': ('outbound chunk sending checks cancellation before the manifest and before and after every chunk network step', ('guard:send-abort-checked-around-network-steps', 'boundary:closed'), ('guard-broken:send-abort-checked-around-network-steps', 'risk:send-abort-checked-around-network-steps-boundary-broken')),
    'send-success-deletes-outbound-before-sent-progress': ('successful outbound completion removes the outbound payload before publishing terminal sent progress', ('guard:send-success-deletes-outbound-before-sent-progress', 'boundary:closed'), ('guard-broken:send-success-deletes-outbound-before-sent-progress', 'risk:send-success-deletes-outbound-before-sent-progress-boundary-broken')),
    'send-finally-clears-controller-only-same-outbound': ('send cleanup clears the active controller only when the cached outbound object is still the same send', ('guard:send-finally-clears-controller-only-same-outbound', 'boundary:closed'), ('guard-broken:send-finally-clears-controller-only-same-outbound', 'risk:send-finally-clears-controller-only-same-outbound-boundary-broken')),
})


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return f"model73[{s.case}, facts={s.facts}, outcome={s.outcome}]"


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
        action="commit the modeled Wave 130A production boundary",
    )
