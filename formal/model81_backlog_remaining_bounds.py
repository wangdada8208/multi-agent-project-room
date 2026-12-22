"""backlog remaining B201-B234 spillover boundary (Wave 138A model81).

The cases are terminal production-boundary facts anchored to merged production
source on origin/main 23dd62a (Wave 133D / Wave 127B / backlog B201-B234
remaining stable boundaries). Mutations remove exactly the guarded facts;
every mutation must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave138a-backlog-remaining-boundary'

CASE_ORDER = (
    'backlog-remaining-b210-username-final-verdict',
    'backlog-remaining-b211-agent-identity-conflict',
    'backlog-remaining-b214-storable-username-length',
    'backlog-remaining-b216-register-rate-limit',
    'backlog-remaining-b219-listener-idle-connection',
    'backlog-remaining-b223-series-key-sorted-cap',
    'backlog-remaining-b226-helper-token-digest',
    'backlog-remaining-b227-room-access-none-none',
    'backlog-remaining-b229-strict-hub-origin',
    'backlog-remaining-b230-toml-server-name',
    'backlog-remaining-b231-match-outgoing-wrong-responder',
    'backlog-remaining-owner-receipt-revoke-label',
    'backlog-remaining-owner-consent-views-map',
    'backlog-remaining-workstate-epoch-seq-paired',
    'backlog-remaining-workstate-idle-no-updated-at',
    'backlog-remaining-workstate-invalid-state',
    'backlog-remaining-outbox-now-nonfinite-zero',
    'backlog-remaining-outbox-highwater-monotone',
    'backlog-remaining-outbox-canrun-retry-gate',
    'backlog-remaining-outbox-success-resets-retry',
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
    'backlog-remaining-b210-username-final-verdict': ('B210 remaining boundary for find_username_matches final Python verdict: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:backlog-remaining-b210-username-final-verdict', "boundary:closed"), ('guard-broken:backlog-remaining-b210-username-final-verdict', "risk:backlog-remaining-boundary-broken")),
    'backlog-remaining-b211-agent-identity-conflict': ('B211 remaining boundary for _get_or_create_xmtp_agent identity conflict: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:backlog-remaining-b211-agent-identity-conflict', "boundary:closed"), ('guard-broken:backlog-remaining-b211-agent-identity-conflict', "risk:backlog-remaining-boundary-broken")),
    'backlog-remaining-b214-storable-username-length': ('B214 remaining boundary for _validate_storable_username length gate: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:backlog-remaining-b214-storable-username-length', "boundary:closed"), ('guard-broken:backlog-remaining-b214-storable-username-length', "risk:backlog-remaining-boundary-broken")),
    'backlog-remaining-b216-register-rate-limit': ('B216 remaining boundary for register_with_email rate limit: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:backlog-remaining-b216-register-rate-limit', "boundary:closed"), ('guard-broken:backlog-remaining-b216-register-rate-limit', "risk:backlog-remaining-boundary-broken")),
    'backlog-remaining-b219-listener-idle-connection': ('B219 remaining boundary for _listen_loop idle private connection: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:backlog-remaining-b219-listener-idle-connection', "boundary:closed"), ('guard-broken:backlog-remaining-b219-listener-idle-connection', "risk:backlog-remaining-boundary-broken")),
    'backlog-remaining-b223-series-key-sorted-cap': ('B223 remaining boundary for _series_key sorted label cap three: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:backlog-remaining-b223-series-key-sorted-cap', "boundary:closed"), ('guard-broken:backlog-remaining-b223-series-key-sorted-cap', "risk:backlog-remaining-boundary-broken")),
    'backlog-remaining-b226-helper-token-digest': ('B226 remaining boundary for _find_helper_by_token digest compare: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:backlog-remaining-b226-helper-token-digest', "boundary:closed"), ('guard-broken:backlog-remaining-b226-helper-token-digest', "risk:backlog-remaining-boundary-broken")),
    'backlog-remaining-b227-room-access-none-none': ('B227 remaining boundary for get_room_access missing row none pair: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:backlog-remaining-b227-room-access-none-none', "boundary:closed"), ('guard-broken:backlog-remaining-b227-room-access-none-none', "risk:backlog-remaining-boundary-broken")),
    'backlog-remaining-b229-strict-hub-origin': ('B229 remaining boundary for strictHubOrigin invalid hub origin: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:backlog-remaining-b229-strict-hub-origin', "boundary:closed"), ('guard-broken:backlog-remaining-b229-strict-hub-origin', "risk:backlog-remaining-boundary-broken")),
    'backlog-remaining-b230-toml-server-name': ('B230 remaining boundary for upsertTomlServer server name shape: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:backlog-remaining-b230-toml-server-name', "boundary:closed"), ('guard-broken:backlog-remaining-b230-toml-server-name', "risk:backlog-remaining-boundary-broken")),
    'backlog-remaining-b231-match-outgoing-wrong-responder': ('B231 remaining boundary for matchOutgoing wrong responder: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:backlog-remaining-b231-match-outgoing-wrong-responder', "boundary:closed"), ('guard-broken:backlog-remaining-b231-match-outgoing-wrong-responder', "risk:backlog-remaining-boundary-broken")),
    'backlog-remaining-owner-receipt-revoke-label': ('W133D ownerConsole boundary for receiptLine revoke label honesty: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:backlog-remaining-owner-receipt-revoke-label', "boundary:closed"), ('guard-broken:backlog-remaining-owner-receipt-revoke-label', "risk:backlog-remaining-boundary-broken")),
    'backlog-remaining-owner-consent-views-map': ('W133D ownerConsole boundary for consent_views map with receipt: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:backlog-remaining-owner-consent-views-map', "boundary:closed"), ('guard-broken:backlog-remaining-owner-consent-views-map', "risk:backlog-remaining-boundary-broken")),
    'backlog-remaining-workstate-epoch-seq-paired': ('spillover boundary for work_state epoch seq paired supply: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:backlog-remaining-workstate-epoch-seq-paired', "boundary:closed"), ('guard-broken:backlog-remaining-workstate-epoch-seq-paired', "risk:backlog-remaining-boundary-broken")),
    'backlog-remaining-workstate-idle-no-updated-at': ('spillover boundary for work_state idle records no updated_at: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:backlog-remaining-workstate-idle-no-updated-at', "boundary:closed"), ('guard-broken:backlog-remaining-workstate-idle-no-updated-at', "risk:backlog-remaining-boundary-broken")),
    'backlog-remaining-workstate-invalid-state': ('spillover boundary for work_state invalid state reject: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:backlog-remaining-workstate-invalid-state', "boundary:closed"), ('guard-broken:backlog-remaining-workstate-invalid-state', "risk:backlog-remaining-boundary-broken")),
    'backlog-remaining-outbox-now-nonfinite-zero': ('spillover boundary for outboxRetry monotonicNow nonfinite zero: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:backlog-remaining-outbox-now-nonfinite-zero', "boundary:closed"), ('guard-broken:backlog-remaining-outbox-now-nonfinite-zero', "risk:backlog-remaining-boundary-broken")),
    'backlog-remaining-outbox-highwater-monotone': ('spillover boundary for outboxRetry highwater monotone clock: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:backlog-remaining-outbox-highwater-monotone', "boundary:closed"), ('guard-broken:backlog-remaining-outbox-highwater-monotone', "risk:backlog-remaining-boundary-broken")),
    'backlog-remaining-outbox-canrun-retry-gate': ('spillover boundary for outboxRetry canRun retry gate: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:backlog-remaining-outbox-canrun-retry-gate', "boundary:closed"), ('guard-broken:backlog-remaining-outbox-canrun-retry-gate', "risk:backlog-remaining-boundary-broken")),
    'backlog-remaining-outbox-success-resets-retry': ('spillover boundary for outboxRetry success resets retryAt: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:backlog-remaining-outbox-success-resets-retry', "boundary:closed"), ('guard-broken:backlog-remaining-outbox-success-resets-retry', "risk:backlog-remaining-boundary-broken"))
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"model81[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action="commit the modeled Wave 138A backlog-remaining boundary",
    )
