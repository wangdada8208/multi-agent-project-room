"""Model 73 — backend activity checkpoint safe metadata and upload attachment boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave123b-backend-activity-checkpoint-attachment-boundary'

CASE_ORDER = ('checkpoint-prefix-exact', 'checkpoint-canonical-json-worker-compatible', 'checkpoint-prefix-prepended-before-recovery', 'signer-normalized-before-recovery-comparison', 'same-head-metadata-before-idempotent-duplicate', 'helper-checkpoints-verify-all-before-write', 'agent-checkpoints-verify-all-before-write', 'signed-payload-excludes-signer-and-signature', 'temp-token-shape-exact', 'temp-name-empty-suffix-rejected', 'empty-upload-chunks-skipped-before-write', 'upload-mtime-refreshed-after-each-write', 'upload-flush-before-fsync', 'controlled-upload-failure-close-unlink-rethrows', 'successful-upload-close-before-directory-fsync', 'finalize-upload-replace-before-crash-fallback', 'upload-crash-final-size-exact-before-accept', 'scan-missing-upload-root-empty', 'upload-scan-skips-symlink-rooms-files', 'safe-child-resolved-commonpath-failclosed')


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    events: tuple[str, ...] = ()
    facts: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASE_ORDER)


CASES = boundary_cases(CASE_ORDER, {
    'checkpoint-prefix-exact': ('checkpoint signatures cover the exact MAPR1 ledger prefix', ('guard:checkpoint-prefix-exact', 'boundary:closed'), ('guard-broken:checkpoint-prefix-exact', 'risk:checkpoint-prefix-exact-boundary-broken')),
    'checkpoint-canonical-json-worker-compatible': ('checkpoint canonical JSON uses sorted keys compact separators and UTF-8 text', ('guard:checkpoint-canonical-json-worker-compatible', 'boundary:closed'), ('guard-broken:checkpoint-canonical-json-worker-compatible', 'risk:checkpoint-canonical-json-worker-compatible-boundary-broken')),
    'checkpoint-prefix-prepended-before-recovery': ('the exact ledger prefix is prepended to canonical JSON before signer recovery', ('guard:checkpoint-prefix-prepended-before-recovery', 'boundary:closed'), ('guard-broken:checkpoint-prefix-prepended-before-recovery', 'risk:checkpoint-prefix-prepended-before-recovery-boundary-broken')),
    'signer-normalized-before-recovery-comparison': ('checkpoint signer normalization happens before recovered-signer comparison', ('guard:signer-normalized-before-recovery-comparison', 'boundary:closed'), ('guard-broken:signer-normalized-before-recovery-comparison', 'risk:signer-normalized-before-recovery-comparison-boundary-broken')),
    'same-head-metadata-before-idempotent-duplicate': ('same-head checkpoint metadata is validated before idempotent deduplication', ('guard:same-head-metadata-before-idempotent-duplicate', 'boundary:closed'), ('guard-broken:same-head-metadata-before-idempotent-duplicate', 'risk:same-head-metadata-before-idempotent-duplicate-boundary-broken')),
    'helper-checkpoints-verify-all-before-write': ('helper checkpoint batches verify every signature before the write phase', ('guard:helper-checkpoints-verify-all-before-write', 'boundary:closed'), ('guard-broken:helper-checkpoints-verify-all-before-write', 'risk:helper-checkpoints-verify-all-before-write-boundary-broken')),
    'agent-checkpoints-verify-all-before-write': ('agent checkpoint batches verify every signature before the write phase', ('guard:agent-checkpoints-verify-all-before-write', 'boundary:closed'), ('guard-broken:agent-checkpoints-verify-all-before-write', 'risk:agent-checkpoints-verify-all-before-write-boundary-broken')),
    'signed-payload-excludes-signer-and-signature': ('the signed checkpoint payload is the seven-field metadata object without signer or signature', ('guard:signed-payload-excludes-signer-and-signature', 'boundary:closed'), ('guard-broken:signed-payload-excludes-signer-and-signature', 'risk:signed-payload-excludes-signer-and-signature-boundary-broken')),
    'temp-token-shape-exact': ('upload temporary names require exactly thirty-two lowercase hexadecimal token characters', ('guard:temp-token-shape-exact', 'boundary:closed'), ('guard-broken:temp-token-shape-exact', 'risk:temp-token-shape-exact-boundary-broken')),
    'temp-name-empty-suffix-rejected': ('upload temporary names must carry a non-empty stored-name suffix after the token separator', ('guard:temp-name-empty-suffix-rejected', 'boundary:closed'), ('guard-broken:temp-name-empty-suffix-rejected', 'risk:temp-name-empty-suffix-rejected-boundary-broken')),
    'empty-upload-chunks-skipped-before-write': ('empty upload chunks are skipped before size accounting or file writes', ('guard:empty-upload-chunks-skipped-before-write', 'boundary:closed'), ('guard-broken:empty-upload-chunks-skipped-before-write', 'risk:empty-upload-chunks-skipped-before-write-boundary-broken')),
    'upload-mtime-refreshed-after-each-write': ('every accepted upload chunk refreshes the temporary file modification time after its write', ('guard:upload-mtime-refreshed-after-each-write', 'boundary:closed'), ('guard-broken:upload-mtime-refreshed-after-each-write', 'risk:upload-mtime-refreshed-after-each-write-boundary-broken')),
    'upload-flush-before-fsync': ('upload temporary bytes are flushed before the file is fsynced', ('guard:upload-flush-before-fsync', 'boundary:closed'), ('guard-broken:upload-flush-before-fsync', 'risk:upload-flush-before-fsync-boundary-broken')),
    'controlled-upload-failure-close-unlink-rethrows': ('controlled upload write failures close and unlink the temporary file before rethrowing', ('guard:controlled-upload-failure-close-unlink-rethrows', 'boundary:closed'), ('guard-broken:controlled-upload-failure-close-unlink-rethrows', 'risk:controlled-upload-failure-close-unlink-rethrows-boundary-broken')),
    'successful-upload-close-before-directory-fsync': ('successful upload temporary files are closed before the containing directory is fsynced', ('guard:successful-upload-close-before-directory-fsync', 'boundary:closed'), ('guard-broken:successful-upload-close-before-directory-fsync', 'risk:successful-upload-close-before-directory-fsync-boundary-broken')),
    'finalize-upload-replace-before-crash-fallback': ('upload finalization attempts the atomic replace before any crash-recovery fallback', ('guard:finalize-upload-replace-before-crash-fallback', 'boundary:closed'), ('guard-broken:finalize-upload-replace-before-crash-fallback', 'risk:finalize-upload-replace-before-crash-fallback-boundary-broken')),
    'upload-crash-final-size-exact-before-accept': ('crash recovery accepts an already-final upload only when its size is exact', ('guard:upload-crash-final-size-exact-before-accept', 'boundary:closed'), ('guard-broken:upload-crash-final-size-exact-before-accept', 'risk:upload-crash-final-size-exact-before-accept-boundary-broken')),
    'scan-missing-upload-root-empty': ('upload reconciliation treats a missing upload root as an empty scan', ('guard:scan-missing-upload-root-empty', 'boundary:closed'), ('guard-broken:scan-missing-upload-root-empty', 'risk:scan-missing-upload-root-empty-boundary-broken')),
    'upload-scan-skips-symlink-rooms-files': ('upload scans skip symlinked room directories and symlinked files', ('guard:upload-scan-skips-symlink-rooms-files', 'boundary:closed'), ('guard-broken:upload-scan-skips-symlink-rooms-files', 'risk:upload-scan-skips-symlink-rooms-files-boundary-broken')),
    'safe-child-resolved-commonpath-failclosed': ('upload child paths resolve root and candidate and fail closed unless the common path is exactly the root', ('guard:safe-child-resolved-commonpath-failclosed', 'boundary:closed'), ('guard-broken:safe-child-resolved-commonpath-failclosed', 'risk:safe-child-resolved-commonpath-failclosed-boundary-broken')),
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
