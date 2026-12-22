"""Model 74 — Wave 127D member attachment group-membership and JSONL boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave127d-member-attachment-group-jsonl-boundary'

CASE_ORDER = (
    'roomtext-base64url-mod4-one-rejected',
    'roomtext-decoded-length-exact',
    'roomtext-utf16-high-surrogate-requires-low',
    'roomtext-utf16-lone-low-surrogate-rejected',
    'roomtext-ciphertext-decoded-before-digest',
    'roomtext-ciphertext-sha256-recomputed-exact',
    'roomtext-payload-valid-before-version-kind',
    'roomtext-version-kind-before-text-exposure',
    'group-self-removal-malformed-failclosed',
    'membership-mutation-requires-nonempty-list',
    'cache-invalidation-active-group-exact',
    'startmember-invalidation-before-terminal-check',
    'refresh-deletes-old-cache-before-roster-fetch',
    'refresh-stale-epoch-returns-empty',
    'latest-nonempty-refresh-alone-writes-cache',
    'sender-epoch-recheck-after-presence',
    'jsonl-directory-lstat-symlink-rejected',
    'jsonl-mkdir-private-before-validation',
    'jsonl-chmod-before-append',
    'jsonl-write-chain-tail-delete-same-path',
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
    'roomtext-base64url-mod4-one-rejected': ('member attachment decoding rejects impossible base64url lengths modulo four before allocation', ('guard:roomtext-base64url-mod4-one-rejected', 'boundary:closed'), ('guard-broken:roomtext-base64url-mod4-one-rejected', 'risk:roomtext-base64url-mod4-one-rejected-boundary-broken')),
    'roomtext-decoded-length-exact': ('member attachment base64url bytes are accepted only when decoded length exactly matches the length calculation', ('guard:roomtext-decoded-length-exact', 'boundary:closed'), ('guard-broken:roomtext-decoded-length-exact', 'risk:roomtext-decoded-length-exact-boundary-broken')),
    'roomtext-utf16-high-surrogate-requires-low': ('member attachment text rejects a high surrogate unless a low surrogate immediately follows it', ('guard:roomtext-utf16-high-surrogate-requires-low', 'boundary:closed'), ('guard-broken:roomtext-utf16-high-surrogate-requires-low', 'risk:roomtext-utf16-high-surrogate-requires-low-boundary-broken')),
    'roomtext-utf16-lone-low-surrogate-rejected': ('member attachment text rejects an unpaired low surrogate', ('guard:roomtext-utf16-lone-low-surrogate-rejected', 'boundary:closed'), ('guard-broken:roomtext-utf16-lone-low-surrogate-rejected', 'risk:roomtext-utf16-lone-low-surrogate-rejected-boundary-broken')),
    'roomtext-ciphertext-decoded-before-digest': ('member attachment ciphertext is fully decoded before its digest is recomputed', ('guard:roomtext-ciphertext-decoded-before-digest', 'boundary:closed'), ('guard-broken:roomtext-ciphertext-decoded-before-digest', 'risk:roomtext-ciphertext-decoded-before-digest-boundary-broken')),
    'roomtext-ciphertext-sha256-recomputed-exact': ('member attachment control text is hidden unless recomputed ciphertext SHA-256 exactly matches the declared lowercase digest', ('guard:roomtext-ciphertext-sha256-recomputed-exact', 'boundary:closed'), ('guard-broken:roomtext-ciphertext-sha256-recomputed-exact', 'risk:roomtext-ciphertext-sha256-recomputed-exact-boundary-broken')),
    'roomtext-payload-valid-before-version-kind': ('member attachment payload schema validation runs before version and kind acceptance', ('guard:roomtext-payload-valid-before-version-kind', 'boundary:closed'), ('guard-broken:roomtext-payload-valid-before-version-kind', 'risk:roomtext-payload-valid-before-version-kind-boundary-broken')),
    'roomtext-version-kind-before-text-exposure': ('only an exact v1 encrypted-attachment frame can expose its human text field', ('guard:roomtext-version-kind-before-text-exposure', 'boundary:closed'), ('guard-broken:roomtext-version-kind-before-text-exposure', 'risk:roomtext-version-kind-before-text-exposure-boundary-broken')),
    'group-self-removal-malformed-failclosed': ('malformed group updates or empty local inbox ids never count as self removal', ('guard:group-self-removal-malformed-failclosed', 'boundary:closed'), ('guard-broken:group-self-removal-malformed-failclosed', 'risk:group-self-removal-malformed-failclosed-boundary-broken')),
    'membership-mutation-requires-nonempty-list': ('cache invalidation treats only non-empty added or removed inbox arrays as membership mutations', ('guard:membership-mutation-requires-nonempty-list', 'boundary:closed'), ('guard-broken:membership-mutation-requires-nonempty-list', 'risk:membership-mutation-requires-nonempty-list-boundary-broken')),
    'cache-invalidation-active-group-exact': ('membership invalidation runs only for the exact active physical group id', ('guard:cache-invalidation-active-group-exact', 'boundary:closed'), ('guard-broken:cache-invalidation-active-group-exact', 'risk:cache-invalidation-active-group-exact-boundary-broken')),
    'startmember-invalidation-before-terminal-check': ('the member runtime invalidates membership cache before evaluating whether the update was self removal', ('guard:startmember-invalidation-before-terminal-check', 'boundary:closed'), ('guard-broken:startmember-invalidation-before-terminal-check', 'risk:startmember-invalidation-before-terminal-check-boundary-broken')),
    'refresh-deletes-old-cache-before-roster-fetch': ('a membership refresh removes any old cache entry before awaiting the untrusted roster read', ('guard:refresh-deletes-old-cache-before-roster-fetch', 'boundary:closed'), ('guard-broken:refresh-deletes-old-cache-before-roster-fetch', 'risk:refresh-deletes-old-cache-before-roster-fetch-boundary-broken')),
    'refresh-stale-epoch-returns-empty': ('a roster read that finishes after invalidation returns an empty set rather than resurrecting membership', ('guard:refresh-stale-epoch-returns-empty', 'boundary:closed'), ('guard-broken:refresh-stale-epoch-returns-empty', 'risk:refresh-stale-epoch-returns-empty-boundary-broken')),
    'latest-nonempty-refresh-alone-writes-cache': ('only the latest non-empty roster refresh may populate the membership cache', ('guard:latest-nonempty-refresh-alone-writes-cache', 'boundary:closed'), ('guard-broken:latest-nonempty-refresh-alone-writes-cache', 'risk:latest-nonempty-refresh-alone-writes-cache-boundary-broken')),
    'sender-epoch-recheck-after-presence': ('group sender authorization re-reads the invalidation epoch after membership presence and fails closed on change', ('guard:sender-epoch-recheck-after-presence', 'boundary:closed'), ('guard-broken:sender-epoch-recheck-after-presence', 'risk:sender-epoch-recheck-after-presence-boundary-broken')),
    'jsonl-directory-lstat-symlink-rejected': ('JSONL appends lstat the containing directory and reject symlinked or non-directory state paths', ('guard:jsonl-directory-lstat-symlink-rejected', 'boundary:closed'), ('guard-broken:jsonl-directory-lstat-symlink-rejected', 'risk:jsonl-directory-lstat-symlink-rejected-boundary-broken')),
    'jsonl-mkdir-private-before-validation': ('JSONL creation uses private directory mode before validating the final directory object', ('guard:jsonl-mkdir-private-before-validation', 'boundary:closed'), ('guard-broken:jsonl-mkdir-private-before-validation', 'risk:jsonl-mkdir-private-before-validation-boundary-broken')),
    'jsonl-chmod-before-append': ('the JSONL directory is tightened to owner-only permissions before the no-follow record append', ('guard:jsonl-chmod-before-append', 'boundary:closed'), ('guard-broken:jsonl-chmod-before-append', 'risk:jsonl-chmod-before-append-boundary-broken')),
    'jsonl-write-chain-tail-delete-same-path': ('JSONL writes chain per resolved file and remove the chain entry only when it is still the same tail', ('guard:jsonl-write-chain-tail-delete-same-path', 'boundary:closed'), ('guard-broken:jsonl-write-chain-tail-delete-same-path', 'risk:jsonl-write-chain-tail-delete-same-path-boundary-broken')),
})


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return f"model74[{s.case}, facts={s.facts}, outcome={s.outcome}]"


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
        action='commit the modeled Wave 131A member runtime boundary',
    )
