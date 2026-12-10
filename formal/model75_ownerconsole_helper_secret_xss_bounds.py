"""Model 75 — owner console and helper page DOM secret and navigation boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'ownerconsole-helper-secret-xss-boundary'

CASE_ORDER = (
    'owner-header-exact-local-console',
    'text-helper-writes-textcontent',
    'consent-action-id-encoded',
    'action-detail-id-encoded-owner-header',
    'action-body-preview-text-node',
    'unknown-action-params-json-text-node',
    'observer-hides-mutation-sections',
    'accounts-fetch-owner-header',
    'triggers-fetch-owner-header',
    'scoreboard-peer-rendered-as-text',
    'approved-consent-revocable-before-execution',
    'inbox-fetch-owner-header',
    'inbox-rows-rendered-as-text',
    'ledger-render-bounded-last-thirty',
    'connect-fields-textcontent',
    'connect-postmessage-target-exact-origin',
    'helper-hash-scrubbed-before-use',
    'helper-secrets-cleared-after-save',
    'helper-install-remove-require-confirm-true',
    'helper-room-link-noopener-encoded-room',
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
    'owner-header-exact-local-console': ('the owner console shared privileged API header is exactly the local owner marker', ('guard:owner-header-exact-local-console', 'boundary:closed'), ('guard-broken:owner-header-exact-local-console', 'risk:owner-header-exact-local-console-boundary-broken')),
    'text-helper-writes-textcontent': ('the owner console shared text helper writes textContent rather than HTML', ('guard:text-helper-writes-textcontent', 'boundary:closed'), ('guard-broken:text-helper-writes-textcontent', 'risk:text-helper-writes-textcontent-boundary-broken')),
    'consent-action-id-encoded': ('owner console consent action paths percent-encode the request id', ('guard:consent-action-id-encoded', 'boundary:closed'), ('guard-broken:consent-action-id-encoded', 'risk:consent-action-id-encoded-boundary-broken')),
    'action-detail-id-encoded-owner-header': ('owner console action detail fetches encode the id and require the owner header', ('guard:action-detail-id-encoded-owner-header', 'boundary:closed'), ('guard-broken:action-detail-id-encoded-owner-header', 'risk:action-detail-id-encoded-owner-header-boundary-broken')),
    'action-body-preview-text-node': ('owner console action bodies render inside text-assigned preview nodes', ('guard:action-body-preview-text-node', 'boundary:closed'), ('guard-broken:action-body-preview-text-node', 'risk:action-body-preview-text-node-boundary-broken')),
    'unknown-action-params-json-text-node': ('owner console unknown action parameters are JSON-serialized inside text nodes', ('guard:unknown-action-params-json-text-node', 'boundary:closed'), ('guard-broken:unknown-action-params-json-text-node', 'risk:unknown-action-params-json-text-node-boundary-broken')),
    'observer-hides-mutation-sections': ('observer role hides task request action account and trigger mutation sections', ('guard:observer-hides-mutation-sections', 'boundary:closed'), ('guard-broken:observer-hides-mutation-sections', 'risk:observer-hides-mutation-sections-boundary-broken')),
    'accounts-fetch-owner-header': ('owner console account metadata is fetched only with the owner header', ('guard:accounts-fetch-owner-header', 'boundary:closed'), ('guard-broken:accounts-fetch-owner-header', 'risk:accounts-fetch-owner-header-boundary-broken')),
    'triggers-fetch-owner-header': ('owner console trigger metadata is fetched only with the owner header', ('guard:triggers-fetch-owner-header', 'boundary:closed'), ('guard-broken:triggers-fetch-owner-header', 'risk:triggers-fetch-owner-header-boundary-broken')),
    'scoreboard-peer-rendered-as-text': ('owner console scoreboard member addresses render through text content even inside the table', ('guard:scoreboard-peer-rendered-as-text', 'boundary:closed'), ('guard-broken:scoreboard-peer-rendered-as-text', 'risk:scoreboard-peer-rendered-as-text-boundary-broken')),
    'approved-consent-revocable-before-execution': ('owner console offers approval revocation only while the consent is still approved and not executing', ('guard:approved-consent-revocable-before-execution', 'boundary:closed'), ('guard-broken:approved-consent-revocable-before-execution', 'risk:approved-consent-revocable-before-execution-boundary-broken')),
    'inbox-fetch-owner-header': ('owner console inbox data is fetched only with the owner header', ('guard:inbox-fetch-owner-header', 'boundary:closed'), ('guard-broken:inbox-fetch-owner-header', 'risk:inbox-fetch-owner-header-boundary-broken')),
    'inbox-rows-rendered-as-text': ('owner console inbox payload fields are appended through text nodes', ('guard:inbox-rows-rendered-as-text', 'boundary:closed'), ('guard-broken:inbox-rows-rendered-as-text', 'risk:inbox-rows-rendered-as-text-boundary-broken')),
    'ledger-render-bounded-last-thirty': ('owner console ledger rendering is bounded to the latest thirty entries', ('guard:ledger-render-bounded-last-thirty', 'boundary:closed'), ('guard-broken:ledger-render-bounded-last-thirty', 'risk:ledger-render-bounded-last-thirty-boundary-broken')),
    'connect-fields-textcontent': ('Connect with Parlor app scope and purpose render through textContent', ('guard:connect-fields-textcontent', 'boundary:closed'), ('guard-broken:connect-fields-textcontent', 'risk:connect-fields-textcontent-boundary-broken')),
    'connect-postmessage-target-exact-origin': ('Connect with Parlor posts the response only to the exact redirect origin', ('guard:connect-postmessage-target-exact-origin', 'boundary:closed'), ('guard-broken:connect-postmessage-target-exact-origin', 'risk:connect-postmessage-target-exact-origin-boundary-broken')),
    'helper-hash-scrubbed-before-use': ('helper page removes sensitive hash parameters from browser history before consuming them', ('guard:helper-hash-scrubbed-before-use', 'boundary:closed'), ('guard-broken:helper-hash-scrubbed-before-use', 'risk:helper-hash-scrubbed-before-use-boundary-broken')),
    'helper-secrets-cleared-after-save': ('helper page clears API key and webhook secret inputs after a successful save', ('guard:helper-secrets-cleared-after-save', 'boundary:closed'), ('guard-broken:helper-secrets-cleared-after-save', 'risk:helper-secrets-cleared-after-save-boundary-broken')),
    'helper-install-remove-require-confirm-true': ('helper MCP install and removal requests both carry explicit confirm true', ('guard:helper-install-remove-require-confirm-true', 'boundary:closed'), ('guard-broken:helper-install-remove-require-confirm-true', 'risk:helper-install-remove-require-confirm-true-boundary-broken')),
    'helper-room-link-noopener-encoded-room': ('helper room links percent-encode room ids and use noopener noreferrer blank-target isolation', ('guard:helper-room-link-noopener-encoded-room', 'boundary:closed'), ('guard-broken:helper-room-link-noopener-encoded-room', 'risk:helper-room-link-noopener-encoded-room-boundary-broken')),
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
        action='commit the modeled Wave 132A owner console boundary',
    )
