"""Model 77 — Wave 129D CLI and atomic configuration-write boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = "wave134a-cli-config-atomic-boundary"

CASE_ORDER = (
    "positional-before-side-effects",
    "discover-sanitized-before-output",
    "discover-failure-fixed-closed",
    "request-local-validation-before-network",
    "request-purpose-controlfree-280",
    "task-acceptance-count-item-bounds",
    "consent-id-required-before-network",
    "agent-action-closed",
    "agent-install-remove-explicit-confirm",
    "mcp-approval-input-order",
    "mcp-approval-error-collapsed",
    "atomic-read-nofollow-open",
    "atomic-postopen-fstat-shape",
    "atomic-config-error-preserved",
    "atomic-backup-entry-failclosed",
    "atomic-backup-copy-not-live-rename",
    "atomic-chmod-nofollow-fstat",
    "atomic-output-byte-cap-before-write",
    "mcptarget-seat-server-name-exact",
    "json-target-authoritative-url-auth-headers",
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
    "positional-before-side-effects": ("CLI positional arity is rejected before any command dispatch can start network or filesystem side effects", ("guard:positional-before-side-effects", "boundary:closed"), ("guard-broken:positional-before-side-effects", "risk:positional-before-side-effects-boundary-broken")),
    "discover-sanitized-before-output": ("assistant discovery output is passed through the safe report sanitizer before JSON or human rendering", ("guard:discover-sanitized-before-output", "boundary:closed"), ("guard-broken:discover-sanitized-before-output", "risk:discover-sanitized-before-output-boundary-broken")),
    "discover-failure-fixed-closed": ("assistant discovery failure collapses to the closed discover_failed reason and fixed human copy", ("guard:discover-failure-fixed-closed", "boundary:closed"), ("guard-broken:discover-failure-fixed-closed", "risk:discover-failure-fixed-closed-boundary-broken")),
    "request-local-validation-before-network": ("owner request fields are fully validated locally before the loopback owner API call", ("guard:request-local-validation-before-network", "boundary:closed"), ("guard-broken:request-local-validation-before-network", "risk:request-local-validation-before-network-boundary-broken")),
    "request-purpose-controlfree-280": ("request purpose is capped at 280 visible characters and rejects control text", ("guard:request-purpose-controlfree-280", "boundary:closed"), ("guard-broken:request-purpose-controlfree-280", "risk:request-purpose-controlfree-280-boundary-broken")),
    "task-acceptance-count-item-bounds": ("task acceptance criteria are capped at five nonempty control-free items of at most 200 characters", ("guard:task-acceptance-count-item-bounds", "boundary:closed"), ("guard-broken:task-acceptance-count-item-bounds", "risk:task-acceptance-count-item-bounds-boundary-broken")),
    "consent-id-required-before-network": ("approve and deny require exactly one consent id before any owner API call", ("guard:consent-id-required-before-network", "boundary:closed"), ("guard-broken:consent-id-required-before-network", "risk:consent-id-required-before-network-boundary-broken")),
    "agent-action-closed": ("agent MCP actions are limited to status snippet install and remove", ("guard:agent-action-closed", "boundary:closed"), ("guard-broken:agent-action-closed", "risk:agent-action-closed-boundary-broken")),
    "agent-install-remove-explicit-confirm": ("agent MCP install and remove require explicit seat selection and confirmed auto consent", ("guard:agent-install-remove-explicit-confirm", "boundary:closed"), ("guard-broken:agent-install-remove-explicit-confirm", "risk:agent-install-remove-explicit-confirm-boundary-broken")),
    "mcp-approval-input-order": ("MCP send approval validates seat id room and text before reading local approval state", ("guard:mcp-approval-input-order", "boundary:closed"), ("guard-broken:mcp-approval-input-order", "risk:mcp-approval-input-order-boundary-broken")),
    "mcp-approval-error-collapsed": ("MCP send approval failures collapse to the closed invalid_send_approval error", ("guard:mcp-approval-error-collapsed", "boundary:closed"), ("guard-broken:mcp-approval-error-collapsed", "risk:mcp-approval-error-collapsed-boundary-broken")),
    "atomic-read-nofollow-open": ("existing configuration files are opened read-only with O_NOFOLLOW before content is trusted", ("guard:atomic-read-nofollow-open", "boundary:closed"), ("guard-broken:atomic-read-nofollow-open", "risk:atomic-read-nofollow-open-boundary-broken")),
    "atomic-postopen-fstat-shape": ("opened configuration files are fstat-revalidated as regular single-link files within the byte cap", ("guard:atomic-postopen-fstat-shape", "boundary:closed"), ("guard-broken:atomic-postopen-fstat-shape", "risk:atomic-postopen-fstat-shape-boundary-broken")),
    "atomic-config-error-preserved": ("safe configuration read errors keep their closed security reason instead of being mislabeled as UTF-8 failures", ("guard:atomic-config-error-preserved", "boundary:closed"), ("guard-broken:atomic-config-error-preserved", "risk:atomic-config-error-preserved-boundary-broken")),
    "atomic-backup-entry-failclosed": ("backup rotation rejects symlink non-regular hardlinked and oversized backup entries", ("guard:atomic-backup-entry-failclosed", "boundary:closed"), ("guard-broken:atomic-backup-entry-failclosed", "risk:atomic-backup-entry-failclosed-boundary-broken")),
    "atomic-backup-copy-not-live-rename": ("the live configuration is copied into the newest backup rather than renamed away before replacement", ("guard:atomic-backup-copy-not-live-rename", "boundary:closed"), ("guard-broken:atomic-backup-copy-not-live-rename", "risk:atomic-backup-copy-not-live-rename-boundary-broken")),
    "atomic-chmod-nofollow-fstat": ("backup permission repair reopens with O_NOFOLLOW and fstat-validates the inode before chmod", ("guard:atomic-chmod-nofollow-fstat", "boundary:closed"), ("guard-broken:atomic-chmod-nofollow-fstat", "risk:atomic-chmod-nofollow-fstat-boundary-broken")),
    "atomic-output-byte-cap-before-write": ("replacement configuration text is byte-capped before directory creation backup rotation or writing", ("guard:atomic-output-byte-cap-before-write", "boundary:closed"), ("guard-broken:atomic-output-byte-cap-before-write", "risk:atomic-output-byte-cap-before-write-boundary-broken")),
    "mcptarget-seat-server-name-exact": ("MCP server names are derived only from shape-valid seat ids under the parlor prefix", ("guard:mcptarget-seat-server-name-exact", "boundary:closed"), ("guard-broken:mcptarget-seat-server-name-exact", "risk:mcptarget-seat-server-name-exact-boundary-broken")),
    "json-target-authoritative-url-auth-headers": ("JSON MCP entries preserve extra metadata but authoritative URL and authorization headers cannot be overridden", ("guard:json-target-authoritative-url-auth-headers", "boundary:closed"), ("guard-broken:json-target-authoritative-url-auth-headers", "risk:json-target-authoritative-url-auth-headers-boundary-broken")),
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
        action="commit the modeled Wave 134A CLI and atomic configuration-write boundary",
    )
