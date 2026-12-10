"""Model 78 — member pairing rotation lock boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = "wave135a-member-pairing-rotation-lock-boundary"

CASE_ORDER = (
    "ownership-digest-sha256-not-plaintext",
    "env-read-nofollow-single-handle",
    "env-mode-group-other-rejected",
    "env-size-metadata-and-contents-bounded",
    "atomic-temp-exclusive-owner-private",
    "atomic-write-fsync-close-before-validate",
    "atomic-original-compare-before-rename",
    "atomic-dir-fsync-after-rename",
    "atomic-temp-unlinked-in-finally",
    "lock-identity-device-inode-mtime-token",
    "lock-token-format-lowercase-uuid",
    "lock-token-read-small-nofollow",
    "lock-opened-same-metadata",
    "lock-token-dominates-device-inode",
    "lock-create-exclusive-owner-private",
    "stale-lock-revalidated-before-unlink",
    "lock-wait-bounded-five-second-five-ms",
    "owner-token-written-and-verified",
    "release-unlinks-only-same-owned-lock",
    "rotation-exact-previous-value-in-place",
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
    "ownership-digest-sha256-not-plaintext": ("pairing ownership records only SHA-256 digests of generated wallet and database keys", ("guard:ownership-digest-sha256-not-plaintext", "boundary:closed"), ("guard-broken:ownership-digest-sha256-not-plaintext", "risk:ownership-digest-sha256-not-plaintext-boundary-broken")),
    "env-read-nofollow-single-handle": ("pairing env reads use one no-follow read-only handle for metadata validation and contents", ("guard:env-read-nofollow-single-handle", "boundary:closed"), ("guard-broken:env-read-nofollow-single-handle", "risk:env-read-nofollow-single-handle-boundary-broken")),
    "env-mode-group-other-rejected": ("pairing env metadata rejects non-regular files and every group or other permission bit", ("guard:env-mode-group-other-rejected", "boundary:closed"), ("guard-broken:env-mode-group-other-rejected", "risk:env-mode-group-other-rejected-boundary-broken")),
    "env-size-metadata-and-contents-bounded": ("pairing env size is bounded both by stat metadata and by the UTF-8 content byte length", ("guard:env-size-metadata-and-contents-bounded", "boundary:closed"), ("guard-broken:env-size-metadata-and-contents-bounded", "risk:env-size-metadata-and-contents-bounded-boundary-broken")),
    "atomic-temp-exclusive-owner-private": ("pairing env replacement temporary files use random names exclusive create and owner-only permissions", ("guard:atomic-temp-exclusive-owner-private", "boundary:closed"), ("guard-broken:atomic-temp-exclusive-owner-private", "risk:atomic-temp-exclusive-owner-private-boundary-broken")),
    "atomic-write-fsync-close-before-validate": ("pairing env replacement writes fsyncs and closes the temporary file before validating the original image", ("guard:atomic-write-fsync-close-before-validate", "boundary:closed"), ("guard-broken:atomic-write-fsync-close-before-validate", "risk:atomic-write-fsync-close-before-validate-boundary-broken")),
    "atomic-original-compare-before-rename": ("pairing env rename happens only after the current file still equals the original validated image", ("guard:atomic-original-compare-before-rename", "boundary:closed"), ("guard-broken:atomic-original-compare-before-rename", "risk:atomic-original-compare-before-rename-boundary-broken")),
    "atomic-dir-fsync-after-rename": ("pairing env replacement fsyncs the containing directory after the atomic rename", ("guard:atomic-dir-fsync-after-rename", "boundary:closed"), ("guard-broken:atomic-dir-fsync-after-rename", "risk:atomic-dir-fsync-after-rename-boundary-broken")),
    "atomic-temp-unlinked-in-finally": ("pairing env replacement always attempts temporary-file cleanup in the outer finally path", ("guard:atomic-temp-unlinked-in-finally", "boundary:closed"), ("guard-broken:atomic-temp-unlinked-in-finally", "risk:atomic-temp-unlinked-in-finally-boundary-broken")),
    "lock-identity-device-inode-mtime-token": ("pairing rotation lock identity carries device inode modification time and an optional ownership token", ("guard:lock-identity-device-inode-mtime-token", "boundary:closed"), ("guard-broken:lock-identity-device-inode-mtime-token", "risk:lock-identity-device-inode-mtime-token-boundary-broken")),
    "lock-token-format-lowercase-uuid": ("pairing rotation lock ownership tokens must exactly match lowercase UUID text", ("guard:lock-token-format-lowercase-uuid", "boundary:closed"), ("guard-broken:lock-token-format-lowercase-uuid", "risk:lock-token-format-lowercase-uuid-boundary-broken")),
    "lock-token-read-small-nofollow": ("pairing lock token reads are limited to small regular files and use a no-follow read-only open", ("guard:lock-token-read-small-nofollow", "boundary:closed"), ("guard-broken:lock-token-read-small-nofollow", "risk:lock-token-read-small-nofollow-boundary-broken")),
    "lock-opened-same-metadata": ("a pairing lock token is trusted only when the opened file still has the same device inode modification time and size", ("guard:lock-opened-same-metadata", "boundary:closed"), ("guard-broken:lock-opened-same-metadata", "risk:lock-opened-same-metadata-boundary-broken")),
    "lock-token-dominates-device-inode": ("when either pairing lock identity has a token only token equality defines the same owner", ("guard:lock-token-dominates-device-inode", "boundary:closed"), ("guard-broken:lock-token-dominates-device-inode", "risk:lock-token-dominates-device-inode-boundary-broken")),
    "lock-create-exclusive-owner-private": ("pairing rotation lock creation uses exclusive create with owner-only permissions", ("guard:lock-create-exclusive-owner-private", "boundary:closed"), ("guard-broken:lock-create-exclusive-owner-private", "risk:lock-create-exclusive-owner-private-boundary-broken")),
    "stale-lock-revalidated-before-unlink": ("stale pairing locks are removed only after identity and modification time are revalidated as unchanged", ("guard:stale-lock-revalidated-before-unlink", "boundary:closed"), ("guard-broken:stale-lock-revalidated-before-unlink", "risk:stale-lock-revalidated-before-unlink-boundary-broken")),
    "lock-wait-bounded-five-second-five-ms": ("pairing rotation lock acquisition waits in five millisecond steps and fails closed after five seconds", ("guard:lock-wait-bounded-five-second-five-ms", "boundary:closed"), ("guard-broken:lock-wait-bounded-five-second-five-ms", "risk:lock-wait-bounded-five-second-five-ms-boundary-broken")),
    "owner-token-written-and-verified": ("the pairing lock owner writes a random token closes the lock and verifies the durable token before proceeding", ("guard:owner-token-written-and-verified", "boundary:closed"), ("guard-broken:owner-token-written-and-verified", "risk:owner-token-written-and-verified-boundary-broken")),
    "release-unlinks-only-same-owned-lock": ("pairing lock release unlinks the lock only if the current identity is still the same owned identity", ("guard:release-unlinks-only-same-owned-lock", "boundary:closed"), ("guard-broken:release-unlinks-only-same-owned-lock", "risk:release-unlinks-only-same-owned-lock-boundary-broken")),
    "rotation-exact-previous-value-in-place": ("token rotation replaces only exact previous token values at their original position in matching env lines", ("guard:rotation-exact-previous-value-in-place", "boundary:closed"), ("guard-broken:rotation-exact-previous-value-in-place", "risk:rotation-exact-previous-value-in-place-boundary-broken")),
})


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return f"model78[{s.case}, facts={s.facts}, outcome={s.outcome}]"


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
        action="commit the modeled Wave 135A pairing rotation lock boundary",
    )
