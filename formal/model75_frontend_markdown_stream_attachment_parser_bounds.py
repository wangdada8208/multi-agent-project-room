"""Model 75 — frontend markdown stream privacy and attachment parser boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'frontend-markdown-stream-attachment-parser-boundary'

CASE_ORDER = (
    'safelink-rejects-space-control-backslash',
    'external-links-http-host-required',
    'other-schemes-protocol-relative-rejected',
    'nested-link-label-depth-degrades-text',
    'external-render-noopener-noreferrer',
    'code-renderer-text-node-not-html',
    'locked-activity-summary-fixed-placeholder',
    'active-assistant-idle-excluded',
    'removed-assistant-seat-excluded',
    'activity-only-agent-cloud-local-nonsystem',
    'activity-label-fallback-only-unique',
    'patch-parser-resource-ceilings-fixed',
    'preview-escapes-html-metacharacters',
    'preview-control-bidi-replaced',
    'preview-truncation-codepoint-safe',
    'patch-path-normalized-capped',
    'hunk-header-digits-and-section-capped',
    'patch-input-truncation-explicit',
    'malformed-hunk-marks-truncated',
    'preview-status-priority-ready-only',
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
    'safelink-rejects-space-control-backslash': ('markdown links reject empty whitespace control-character and backslash-bearing hrefs', ('guard:safelink-rejects-space-control-backslash', 'boundary:closed'), ('guard-broken:safelink-rejects-space-control-backslash', 'risk:safelink-rejects-space-control-backslash-boundary-broken')),
    'external-links-http-host-required': ('external markdown links must parse as HTTP or HTTPS with a hostname', ('guard:external-links-http-host-required', 'boundary:closed'), ('guard-broken:external-links-http-host-required', 'risk:external-links-http-host-required-boundary-broken')),
    'other-schemes-protocol-relative-rejected': ('markdown rejects non-HTTP schemes and protocol-relative URLs', ('guard:other-schemes-protocol-relative-rejected', 'boundary:closed'), ('guard-broken:other-schemes-protocol-relative-rejected', 'risk:other-schemes-protocol-relative-rejected-boundary-broken')),
    'nested-link-label-depth-degrades-text': ('markdown nested link labels degrade to plain text at the inline recursion boundary', ('guard:nested-link-label-depth-degrades-text', 'boundary:closed'), ('guard-broken:nested-link-label-depth-degrades-text', 'risk:nested-link-label-depth-degrades-text-boundary-broken')),
    'external-render-noopener-noreferrer': ('rendered external markdown links use blank-target isolation with noopener and noreferrer', ('guard:external-render-noopener-noreferrer', 'boundary:closed'), ('guard-broken:external-render-noopener-noreferrer', 'risk:external-render-noopener-noreferrer-boundary-broken')),
    'code-renderer-text-node-not-html': ('markdown code blocks render through React text children rather than HTML injection', ('guard:code-renderer-text-node-not-html', 'boundary:closed'), ('guard-broken:code-renderer-text-node-not-html', 'risk:code-renderer-text-node-not-html-boundary-broken')),
    'locked-activity-summary-fixed-placeholder': ('locked assistant activity exposes only the fixed unlock placeholder', ('guard:locked-activity-summary-fixed-placeholder', 'boundary:closed'), ('guard-broken:locked-activity-summary-fixed-placeholder', 'risk:locked-activity-summary-fixed-placeholder-boundary-broken')),
    'active-assistant-idle-excluded': ('assistant status rows exclude idle seats before display or counting', ('guard:active-assistant-idle-excluded', 'boundary:closed'), ('guard-broken:active-assistant-idle-excluded', 'risk:active-assistant-idle-excluded-boundary-broken')),
    'removed-assistant-seat-excluded': ('assistant status rows exclude seats whose group status is removed', ('guard:removed-assistant-seat-excluded', 'boundary:closed'), ('guard-broken:removed-assistant-seat-excluded', 'risk:removed-assistant-seat-excluded-boundary-broken')),
    'activity-only-agent-cloud-local-nonsystem': ('assistant activity summaries accept only non-system cloud or local agent messages', ('guard:activity-only-agent-cloud-local-nonsystem', 'boundary:closed'), ('guard-broken:activity-only-agent-cloud-local-nonsystem', 'risk:activity-only-agent-cloud-local-nonsystem-boundary-broken')),
    'activity-label-fallback-only-unique': ('assistant activity falls back to display-name matching only when that label is unique', ('guard:activity-label-fallback-only-unique', 'boundary:closed'), ('guard-broken:activity-label-fallback-only-unique', 'risk:activity-label-fallback-only-unique-boundary-broken')),
    'patch-parser-resource-ceilings-fixed': ('attachment patch parsing has fixed character line preview file and hunk ceilings', ('guard:patch-parser-resource-ceilings-fixed', 'boundary:closed'), ('guard-broken:patch-parser-resource-ceilings-fixed', 'risk:patch-parser-resource-ceilings-fixed-boundary-broken')),
    'preview-escapes-html-metacharacters': ('attachment preview text escapes all HTML metacharacters before display', ('guard:preview-escapes-html-metacharacters', 'boundary:closed'), ('guard-broken:preview-escapes-html-metacharacters', 'risk:preview-escapes-html-metacharacters-boundary-broken')),
    'preview-control-bidi-replaced': ('attachment preview text replaces control and bidi-control code points', ('guard:preview-control-bidi-replaced', 'boundary:closed'), ('guard-broken:preview-control-bidi-replaced', 'risk:preview-control-bidi-replaced-boundary-broken')),
    'preview-truncation-codepoint-safe': ('attachment preview truncation is bounded after escaping and backs off by whole code points', ('guard:preview-truncation-codepoint-safe', 'boundary:closed'), ('guard-broken:preview-truncation-codepoint-safe', 'risk:preview-truncation-codepoint-safe-boundary-broken')),
    'patch-path-normalized-capped': ('attachment patch paths are tab and timestamp stripped unquoted stripped of a/b prefixes and length-capped', ('guard:patch-path-normalized-capped', 'boundary:closed'), ('guard-broken:patch-path-normalized-capped', 'risk:patch-path-normalized-capped-boundary-broken')),
    'hunk-header-digits-and-section-capped': ('attachment patch hunk headers accept only bounded decimal fields and cap section text', ('guard:hunk-header-digits-and-section-capped', 'boundary:closed'), ('guard-broken:hunk-header-digits-and-section-capped', 'risk:hunk-header-digits-and-section-capped-boundary-broken')),
    'patch-input-truncation-explicit': ('attachment patch input truncation is explicit for both characters and lines', ('guard:patch-input-truncation-explicit', 'boundary:closed'), ('guard-broken:patch-input-truncation-explicit', 'risk:patch-input-truncation-explicit-boundary-broken')),
    'malformed-hunk-marks-truncated': ('malformed or unbalanced patch hunks mark their file and result truncated', ('guard:malformed-hunk-marks-truncated', 'boundary:closed'), ('guard-broken:malformed-hunk-marks-truncated', 'risk:malformed-hunk-marks-truncated-boundary-broken')),
    'preview-status-priority-ready-only': ('attachment preview empty oversized and unsupported states take precedence and only ready can preview', ('guard:preview-status-priority-ready-only', 'boundary:closed'), ('guard-broken:preview-status-priority-ready-only', 'risk:preview-status-priority-ready-only-boundary-broken')),
})


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return f"model75[{s.case}, facts={s.facts}, outcome={s.outcome}]"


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
        action='commit the modeled Wave 132A frontend parser privacy boundary',
    )
