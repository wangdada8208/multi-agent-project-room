"""Wave 144A model84 frozen frontend core bounds.

Terminal production-boundary facts anchored to merged production source on
origin/main 4499c1e (Wave 126B backend invite/bind/remove concurrency,
Wave 143D member hub/discovery hardening, and frozen frontend core).
Mutations remove exactly the guarded facts; every mutation must therefore
produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave144a-frontend-frozen-core-boundary'

CASE_ORDER = (
    'apierror-record-object',
    'apierror-reason-precedence',
    'apierror-fallback-slice',
    'apierror-code-fallback',
    'apierror-message-fallback',
    'inboxmap-skip-empty',
    'inboxmap-eth-only',
    'inboxmap-lowercase',
    'sender-self-human',
    'sender-removed-seat-skip',
    'sender-collaborator-mask',
    'tier-claude-local',
    'tier-webhook-custom',
    'tier-unknown-fallback',
    'tier-label-cloud',
    'theme-stored-whitelist',
    'theme-storage-unavailable',
    'theme-fallback-preferred',
    'theme-storage-other-key',
    'workstate-count-guard',
    'workstate-summary-invalid',
    'workstate-not-ok-empty',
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
    'apierror-record-object': ('W144A frozen frontend core boundary for non-object error payloads decode to an empty record: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:apierror-record-object', 'boundary:closed'), ('guard-broken:apierror-record-object', 'risk:boundary-broken')),
    'apierror-reason-precedence': ('W144A frozen frontend core boundary for local error detail prefers reason then detail then error: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:apierror-reason-precedence', 'boundary:closed'), ('guard-broken:apierror-reason-precedence', 'risk:boundary-broken')),
    'apierror-fallback-slice': ('W144A frozen frontend core boundary for local error text falls back and is capped at two hundred characters: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:apierror-fallback-slice', 'boundary:closed'), ('guard-broken:apierror-fallback-slice', 'risk:boundary-broken')),
    'apierror-code-fallback': ('W144A frozen frontend core boundary for api errors fall back to a synthesized HTTP status code: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:apierror-code-fallback', 'boundary:closed'), ('guard-broken:apierror-code-fallback', 'risk:boundary-broken')),
    'apierror-message-fallback': ('W144A frozen frontend core boundary for api errors fall back to status text when the payload has no message: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:apierror-message-fallback', 'boundary:closed'), ('guard-broken:apierror-message-fallback', 'risk:boundary-broken')),
    'inboxmap-skip-empty': ('W144A frozen frontend core boundary for inbox address mapping skips members without an inbox id: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:inboxmap-skip-empty', 'boundary:closed'), ('guard-broken:inboxmap-skip-empty', 'risk:boundary-broken')),
    'inboxmap-eth-only': ('W144A frozen frontend core boundary for inbox address mapping accepts only Ethereum address identifiers: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:inboxmap-eth-only', 'boundary:closed'), ('guard-broken:inboxmap-eth-only', 'risk:boundary-broken')),
    'inboxmap-lowercase': ('W144A frozen frontend core boundary for inbox addresses are stored lowercased: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:inboxmap-lowercase', 'boundary:closed'), ('guard-broken:inboxmap-lowercase', 'risk:boundary-broken')),
    'sender-self-human': ('W144A frozen frontend core boundary for the local sender resolves to the human self identity: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:sender-self-human', 'boundary:closed'), ('guard-broken:sender-self-human', 'risk:boundary-broken')),
    'sender-removed-seat-skip': ('W144A frozen frontend core boundary for sender resolution prefers a seat that was not removed: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:sender-removed-seat-skip', 'boundary:closed'), ('guard-broken:sender-removed-seat-skip', 'risk:boundary-broken')),
    'sender-collaborator-mask': ('W144A frozen frontend core boundary for unknown addressed senders are masked to a shortened collaborator label: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:sender-collaborator-mask', 'boundary:closed'), ('guard-broken:sender-collaborator-mask', 'risk:boundary-broken')),
    'tier-claude-local': ('W144A frozen frontend core boundary for the claude-code kind maps to the local-cli trust tier: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:tier-claude-local', 'boundary:closed'), ('guard-broken:tier-claude-local', 'risk:boundary-broken')),
    'tier-webhook-custom': ('W144A frozen frontend core boundary for the webhook kind maps to the custom-webhook trust tier: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:tier-webhook-custom', 'boundary:closed'), ('guard-broken:tier-webhook-custom', 'risk:boundary-broken')),
    'tier-unknown-fallback': ('W144A frozen frontend core boundary for unknown agent kinds fall back to the custom-webhook trust tier: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:tier-unknown-fallback', 'boundary:closed'), ('guard-broken:tier-unknown-fallback', 'risk:boundary-broken')),
    'tier-label-cloud': ('W144A frozen frontend core boundary for the cloud-api tier label is the cloud interface label: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:tier-label-cloud', 'boundary:closed'), ('guard-broken:tier-label-cloud', 'risk:boundary-broken')),
    'theme-stored-whitelist': ('W144A frozen frontend core boundary for stored theme values outside the whitelist fall back to system: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:theme-stored-whitelist', 'boundary:closed'), ('guard-broken:theme-stored-whitelist', 'risk:boundary-broken')),
    'theme-storage-unavailable': ('W144A frozen frontend core boundary for unavailable theme storage reports the unavailable variant: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:theme-storage-unavailable', 'boundary:closed'), ('guard-broken:theme-storage-unavailable', 'risk:boundary-broken')),
    'theme-fallback-preferred': ('W144A frozen frontend core boundary for a preferred fallback theme wins over storage reads: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:theme-fallback-preferred', 'boundary:closed'), ('guard-broken:theme-fallback-preferred', 'risk:boundary-broken')),
    'theme-storage-other-key': ('W144A frozen frontend core boundary for storage events for other keys are ignored: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:theme-storage-other-key', 'boundary:closed'), ('guard-broken:theme-storage-other-key', 'risk:boundary-broken')),
    'workstate-count-guard': ('W144A frozen frontend core boundary for work-state summary counts must be non-negative integers: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:workstate-count-guard', 'boundary:closed'), ('guard-broken:workstate-count-guard', 'risk:boundary-broken')),
    'workstate-summary-invalid': ('W144A frozen frontend core boundary for a non-record work-state summary payload is refused: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:workstate-summary-invalid', 'boundary:closed'), ('guard-broken:workstate-summary-invalid', 'risk:boundary-broken')),
    'workstate-not-ok-empty': ('W144A frozen frontend core boundary for a failed summary fetch degrades to the empty summary: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:workstate-not-ok-empty', 'boundary:closed'), ('guard-broken:workstate-not-ok-empty', 'risk:boundary-broken')),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"model84[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action="commit the modeled Wave 144A model84 boundary",
    )
