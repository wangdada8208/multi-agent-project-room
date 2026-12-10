"""Model 76 — member activity and configuration-write zero-leak boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = "wave133a-member-activity-configwrite-zeroleak-boundary"

CASE_ORDER = (
    "checkpoint-message-fixed-prefix-canonical-payload",
    "checkpoint-signing-fixed-payload-lowercase-signer",
    "checkpoint-shape-closed-fields-and-exact-hashes",
    "checkpoint-verify-malformed-before-wrong-signer",
    "checkpoint-verify-rebuilds-fixed-payload-before-signature",
    "checkpoint-from-verification-defaults-and-counts-all",
    "activity-event-id-sha256-seat-seq-hash-36",
    "activity-forbidden-keys-closed-content-catalog",
    "activity-actor-kinds-closed-four",
    "activity-safe-fields-exact-bounds-nullable-subject",
    "json-parser-depth-cap-128",
    "json-duplicate-object-keys-rejected",
    "json-root-single-object-fully-consumed",
    "json-write-output-reparsed-after-splice",
    "toml-server-name-fields-validated-before-write",
    "toml-final-newline-and-control-validation",
    "toml-duplicate-tables-and-keys-rejected",
    "toml-managed-markers-exact-paired-balanced",
    "yaml-ambiguous-syntax-and-controls-rejected",
    "yaml-write-output-revalidated-after-splice",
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
    "checkpoint-message-fixed-prefix-canonical-payload": ("ledger checkpoint signatures use the fixed MAPR1 prefix over canonical payload JSON", ("guard:checkpoint-message-fixed-prefix-canonical-payload", "boundary:closed"), ("guard-broken:checkpoint-message-fixed-prefix-canonical-payload", "risk:checkpoint-message-fixed-prefix-canonical-payload-boundary-broken")),
    "checkpoint-signing-fixed-payload-lowercase-signer": ("checkpoint signing constructs the fixed versioned payload before signing and stores a lowercase signer", ("guard:checkpoint-signing-fixed-payload-lowercase-signer", "boundary:closed"), ("guard-broken:checkpoint-signing-fixed-payload-lowercase-signer", "risk:checkpoint-signing-fixed-payload-lowercase-signer-boundary-broken")),
    "checkpoint-shape-closed-fields-and-exact-hashes": ("signed checkpoint validation requires the closed field shapes exact lowercase head hash and exact signature length", ("guard:checkpoint-shape-closed-fields-and-exact-hashes", "boundary:closed"), ("guard-broken:checkpoint-shape-closed-fields-and-exact-hashes", "risk:checkpoint-shape-closed-fields-and-exact-hashes-boundary-broken")),
    "checkpoint-verify-malformed-before-wrong-signer": ("checkpoint verification classifies malformed input before comparing the expected signer", ("guard:checkpoint-verify-malformed-before-wrong-signer", "boundary:closed"), ("guard-broken:checkpoint-verify-malformed-before-wrong-signer", "risk:checkpoint-verify-malformed-before-wrong-signer-boundary-broken")),
    "checkpoint-verify-rebuilds-fixed-payload-before-signature": ("checkpoint verification rebuilds the fixed payload fields before verifying the signature", ("guard:checkpoint-verify-rebuilds-fixed-payload-before-signature", "boundary:closed"), ("guard-broken:checkpoint-verify-rebuilds-fixed-payload-before-signature", "risk:checkpoint-verify-rebuilds-fixed-payload-before-signature-boundary-broken")),
    "checkpoint-from-verification-defaults-and-counts-all": ("checkpoint projection defaults an absent head to zero and counts chained plus legacy parsed entries", ("guard:checkpoint-from-verification-defaults-and-counts-all", "boundary:closed"), ("guard-broken:checkpoint-from-verification-defaults-and-counts-all", "risk:checkpoint-from-verification-defaults-and-counts-all-boundary-broken")),
    "activity-event-id-sha256-seat-seq-hash-36": ("activity idempotency ids are SHA-256 over exact seat sequence and ledger hash and are truncated to thirty-six characters", ("guard:activity-event-id-sha256-seat-seq-hash-36", "boundary:closed"), ("guard-broken:activity-event-id-sha256-seat-seq-hash-36", "risk:activity-event-id-sha256-seat-seq-hash-36-boundary-broken")),
    "activity-forbidden-keys-closed-content-catalog": ("activity metadata rejects the closed catalog of content payload parameter recipient and message keys", ("guard:activity-forbidden-keys-closed-content-catalog", "boundary:closed"), ("guard-broken:activity-forbidden-keys-closed-content-catalog", "risk:activity-forbidden-keys-closed-content-catalog-boundary-broken")),
    "activity-actor-kinds-closed-four": ("activity actor kinds are closed to human agent helper and system", ("guard:activity-actor-kinds-closed-four", "boundary:closed"), ("guard-broken:activity-actor-kinds-closed-four", "risk:activity-actor-kinds-closed-four-boundary-broken")),
    "activity-safe-fields-exact-bounds-nullable-subject": ("safe activity metadata uses exact field length bounds and a nullable subject rather than free-form content", ("guard:activity-safe-fields-exact-bounds-nullable-subject", "boundary:closed"), ("guard-broken:activity-safe-fields-exact-bounds-nullable-subject", "risk:activity-safe-fields-exact-bounds-nullable-subject-boundary-broken")),
    "json-parser-depth-cap-128": ("JSON configuration parsing fails closed beyond nesting depth 128", ("guard:json-parser-depth-cap-128", "boundary:closed"), ("guard-broken:json-parser-depth-cap-128", "risk:json-parser-depth-cap-128-boundary-broken")),
    "json-duplicate-object-keys-rejected": ("JSON configuration parsing rejects duplicate object keys", ("guard:json-duplicate-object-keys-rejected", "boundary:closed"), ("guard-broken:json-duplicate-object-keys-rejected", "risk:json-duplicate-object-keys-rejected-boundary-broken")),
    "json-root-single-object-fully-consumed": ("JSON configuration input must be one object with no trailing value after whitespace and comments", ("guard:json-root-single-object-fully-consumed", "boundary:closed"), ("guard-broken:json-root-single-object-fully-consumed", "risk:json-root-single-object-fully-consumed-boundary-broken")),
    "json-write-output-reparsed-after-splice": ("JSON configuration upserts and removals reparse the spliced output before returning it", ("guard:json-write-output-reparsed-after-splice", "boundary:closed"), ("guard-broken:json-write-output-reparsed-after-splice", "risk:json-write-output-reparsed-after-splice-boundary-broken")),
    "toml-server-name-fields-validated-before-write": ("TOML server writes validate the closed server-name grammar and reject control-bearing fields before writing", ("guard:toml-server-name-fields-validated-before-write", "boundary:closed"), ("guard-broken:toml-server-name-fields-validated-before-write", "risk:toml-server-name-fields-validated-before-write-boundary-broken")),
    "toml-final-newline-and-control-validation": ("TOML configuration validation requires a final newline and rejects control characters", ("guard:toml-final-newline-and-control-validation", "boundary:closed"), ("guard-broken:toml-final-newline-and-control-validation", "risk:toml-final-newline-and-control-validation-boundary-broken")),
    "toml-duplicate-tables-and-keys-rejected": ("TOML configuration validation rejects duplicate non-array tables and duplicate keys in a table", ("guard:toml-duplicate-tables-and-keys-rejected", "boundary:closed"), ("guard-broken:toml-duplicate-tables-and-keys-rejected", "risk:toml-duplicate-tables-and-keys-rejected-boundary-broken")),
    "toml-managed-markers-exact-paired-balanced": ("TOML managed markers must use exact safe names form balanced pairs and leave no unclosed marker", ("guard:toml-managed-markers-exact-paired-balanced", "boundary:closed"), ("guard-broken:toml-managed-markers-exact-paired-balanced", "risk:toml-managed-markers-exact-paired-balanced-boundary-broken")),
    "yaml-ambiguous-syntax-and-controls-rejected": ("YAML configuration validation rejects multi-document input control characters tabs block scalars anchors and aliases", ("guard:yaml-ambiguous-syntax-and-controls-rejected", "boundary:closed"), ("guard-broken:yaml-ambiguous-syntax-and-controls-rejected", "risk:yaml-ambiguous-syntax-and-controls-rejected-boundary-broken")),
    "yaml-write-output-revalidated-after-splice": ("YAML configuration upserts and removals revalidate the spliced output before returning it", ("guard:yaml-write-output-revalidated-after-splice", "boundary:closed"), ("guard-broken:yaml-write-output-revalidated-after-splice", "risk:yaml-write-output-revalidated-after-splice-boundary-broken")),
})


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return f"model76[{s.case}, facts={s.facts}, outcome={s.outcome}]"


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
        action="commit the modeled Wave 133A member activity and configuration-write boundary",
    )
