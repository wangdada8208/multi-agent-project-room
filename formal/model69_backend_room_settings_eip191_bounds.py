"""Model 69 — backend room settings and EIP-191 challenge boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'backend-room-settings-eip191-boundary'

CASE_ORDER = ('room-cursor-shape-timezone-id-closed', 'room-cursor-created-id-tie-order', 'room-page-stable-order-limit', 'settings-json-serializable-before-size', 'settings-safe-keys-closed', 'settings-max-rounds-int-range', 'settings-depth-bounded', 'settings-scope-lists-strings', 'settings-scope-maps-string-keys-wildcard', 'settings-forbidden-tokens-keys-values', 'settings-plaintext-carrier-tokenized-keys', 'settings-owner-validates-before-write', 'eip-address-exact-lowercase', 'eip-signature-exact-shape', 'eip-nonce-action-closed', 'eip-live-nonce-cap', 'eip-message-canonical-domain-binding', 'eip-stored-row-rebuilds-message', 'eip-signer-exact-before-consume', 'eip-atomic-consume-rowcount-reread')


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    events: tuple[str, ...] = ()
    facts: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASE_ORDER)


CASES = boundary_cases(CASE_ORDER, {
    'room-cursor-shape-timezone-id-closed': ('a room page cursor must decode to exactly a timezone-aware timestamp and a bounded NUL-free room id', ('guard:room-cursor-shape-timezone-id-closed', 'boundary:closed'), ('guard-broken:room-cursor-shape-timezone-id-closed', 'risk:cursor-confusion-or-cross-room-scan')),
    'room-cursor-created-id-tie-order': ('room pagination uses created time with room id as the exact tie breaker', ('guard:room-cursor-created-id-tie-order', 'boundary:closed'), ('guard-broken:room-cursor-created-id-tie-order', 'risk:unstable-or-duplicated-room-page')),
    'room-page-stable-order-limit': ('room pages use stable descending creation order plus one extra row only to detect the next page', ('guard:room-page-stable-order-limit', 'boundary:closed'), ('guard-broken:room-page-stable-order-limit', 'risk:unstable-or-unbounded-room-list')),
    'settings-json-serializable-before-size': ('room settings must be JSON serializable before the UTF-8 byte ceiling is enforced', ('guard:settings-json-serializable-before-size', 'boundary:closed'), ('guard-broken:settings-json-serializable-before-size', 'risk:nonserializable-or-oversized-settings-stored')),
    'settings-safe-keys-closed': ('top-level room settings keys are limited to the closed safe metadata set', ('guard:settings-safe-keys-closed', 'boundary:closed'), ('guard-broken:settings-safe-keys-closed', 'risk:arbitrary-server-side-settings-key')),
    'settings-max-rounds-int-range': ('default_max_rounds must be a real integer inside the closed positive range', ('guard:settings-max-rounds-int-range', 'boundary:closed'), ('guard-broken:settings-max-rounds-int-range', 'risk:boolean-or-unbounded-round-control')),
    'settings-depth-bounded': ('scope traversal in room settings is depth bounded', ('guard:settings-depth-bounded', 'boundary:closed'), ('guard-broken:settings-depth-bounded', 'risk:recursive-settings-exhaustion')),
    'settings-scope-lists-strings': ('every entry in a scope-shaped settings list must be a string', ('guard:settings-scope-lists-strings', 'boundary:closed'), ('guard-broken:settings-scope-lists-strings', 'risk:nonstring-scope-confusion')),
    'settings-scope-maps-string-keys-wildcard': ('scope-shaped settings maps require string keys while the wildcard key is not treated as a scope name', ('guard:settings-scope-maps-string-keys-wildcard', 'boundary:closed'), ('guard-broken:settings-scope-maps-string-keys-wildcard', 'risk:nonstring-or-wildcard-scope-confusion')),
    'settings-forbidden-tokens-keys-values': ('hard-forbidden scope tokens are rejected in both settings values and settings keys', ('guard:settings-forbidden-tokens-keys-values', 'boundary:closed'), ('guard-broken:settings-forbidden-tokens-keys-values', 'risk:forbidden-capability-smuggled-in-metadata')),
    'settings-plaintext-carrier-tokenized-keys': ('plaintext-carrying settings keys are detected both exactly and after punctuation tokenization', ('guard:settings-plaintext-carrier-tokenized-keys', 'boundary:closed'), ('guard-broken:settings-plaintext-carrier-tokenized-keys', 'risk:plaintext-hidden-in-settings-key')),
    'settings-owner-validates-before-write': ('room settings writes require owner authorization and validate the payload before assignment and version increment', ('guard:settings-owner-validates-before-write', 'boundary:closed'), ('guard-broken:settings-owner-validates-before-write', 'risk:invalid-settings-persisted-or-unauthorized-write')),
    'eip-address-exact-lowercase': ('an EIP address must match the exact forty-hex shape and is canonicalized lowercase', ('guard:eip-address-exact-lowercase', 'boundary:closed'), ('guard-broken:eip-address-exact-lowercase', 'risk:address-shape-or-case-confusion')),
    'eip-signature-exact-shape': ('an EIP-191 signature must exactly match the 65-byte hex shape before recovery', ('guard:eip-signature-exact-shape', 'boundary:closed'), ('guard-broken:eip-signature-exact-shape', 'risk:malformed-signature-accepted')),
    'eip-nonce-action-closed': ('only the closed server-side nonce action set can mint a challenge', ('guard:eip-nonce-action-closed', 'boundary:closed'), ('guard-broken:eip-nonce-action-closed', 'risk:cross-action-signature-challenge')),
    'eip-live-nonce-cap': ('each action and address can hold at most the bounded number of live unconsumed challenges', ('guard:eip-live-nonce-cap', 'boundary:closed'), ('guard-broken:eip-live-nonce-cap', 'risk:nonce-table-flooding')),
    'eip-message-canonical-domain-binding': ('the signed challenge text canonically binds domain action resource lowercase address nonce and exact UTC expiry', ('guard:eip-message-canonical-domain-binding', 'boundary:closed'), ('guard-broken:eip-message-canonical-domain-binding', 'risk:signature-rebound-across-context')),
    'eip-stored-row-rebuilds-message': ('verification rebuilds the signed text only from the stored nonce row rather than client-supplied binding fields', ('guard:eip-stored-row-rebuilds-message', 'boundary:closed'), ('guard-broken:eip-stored-row-rebuilds-message', 'risk:client-substituted-action-resource-or-expiry')),
    'eip-signer-exact-before-consume': ('the recovered signer must exactly match the normalized claimed address before nonce consumption', ('guard:eip-signer-exact-before-consume', 'boundary:closed'), ('guard-broken:eip-signer-exact-before-consume', 'risk:signature-from-different-address')),
    'eip-atomic-consume-rowcount-reread': ('nonce consumption is one conditional update checked by rowcount and a lost race is reread as replay or expiry', ('guard:eip-atomic-consume-rowcount-reread', 'boundary:closed'), ('guard-broken:eip-atomic-consume-rowcount-reread', 'risk:concurrent-nonce-replay')),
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
