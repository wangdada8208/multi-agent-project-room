"""Model 80 — crossrepo-a2a-config boundary.

The cases are terminal production-boundary facts anchored to merged production
source (backlog B101-B200 plus spillover substitutes, re-verified on 9a11eca).
Mutations remove or reorder exactly the guarded facts; every mutation must
therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = "wave137a-crossrepo-a2a-config-boundary"

CASE_ORDER = (
    "crossrepo-a2a-config-b202-signgrant",
    "crossrepo-a2a-config-b203-reconcile",
    "crossrepo-a2a-config-b205-createpairingcode",
    "crossrepo-a2a-config-b206-parsecreatedtoken",
    "crossrepo-a2a-config-b207-createremotemcptoken",
    "crossrepo-a2a-config-b209-create-task",
    "crossrepo-a2a-config-b212-get-invite-room-redemption-or-404",
    "crossrepo-a2a-config-b213-bind-xmtp-group",
    "crossrepo-a2a-config-b215-send-email-code",
    "crossrepo-a2a-config-b217-expire-delivery",
    "crossrepo-a2a-config-b218-init",
    "crossrepo-a2a-config-b220-validate-agent-token-ttl",
    "crossrepo-a2a-config-b221-validate-agent-token-ttl-max",
    "crossrepo-a2a-config-b222-init-db",
    "crossrepo-a2a-config-b224-download-file",
    "crossrepo-a2a-config-b225-agent-seat-token",
    "crossrepo-a2a-config-b228-appendjsonlinebounded",
    "crossrepo-a2a-config-b232-createagentscancache",
    "crossrepo-a2a-config-b233-bindgrouptohub",
    "crossrepo-a2a-config-b234-listagentintegrations",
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
    "crossrepo-a2a-config-b202-signgrant": ("B202 consent/grant boundary for signGrant: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:crossrepo-a2a-config-b202-signgrant", "boundary:closed"), ("guard-broken:crossrepo-a2a-config-b202-signgrant", "risk:listagentintegrations-boundary-broken")),
    "crossrepo-a2a-config-b203-reconcile": ("B203 discovery/join boundary for reconcile: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:crossrepo-a2a-config-b203-reconcile", "boundary:closed"), ("guard-broken:crossrepo-a2a-config-b203-reconcile", "risk:listagentintegrations-boundary-broken")),
    "crossrepo-a2a-config-b205-createpairingcode": ("B205 discovery/join boundary for createPairingCode: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:crossrepo-a2a-config-b205-createpairingcode", "boundary:closed"), ("guard-broken:crossrepo-a2a-config-b205-createpairingcode", "risk:listagentintegrations-boundary-broken")),
    "crossrepo-a2a-config-b206-parsecreatedtoken": ("B206 consent/grant boundary for parseCreatedToken: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:crossrepo-a2a-config-b206-parsecreatedtoken", "boundary:closed"), ("guard-broken:crossrepo-a2a-config-b206-parsecreatedtoken", "risk:listagentintegrations-boundary-broken")),
    "crossrepo-a2a-config-b207-createremotemcptoken": ("B207 consent/grant boundary for createRemoteMcpToken: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:crossrepo-a2a-config-b207-createremotemcptoken", "boundary:closed"), ("guard-broken:crossrepo-a2a-config-b207-createremotemcptoken", "risk:listagentintegrations-boundary-broken")),
    "crossrepo-a2a-config-b209-create-task": ("B209 a2a/task/wakeup/ws boundary for create_task: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:crossrepo-a2a-config-b209-create-task", "boundary:closed"), ("guard-broken:crossrepo-a2a-config-b209-create-task", "risk:listagentintegrations-boundary-broken")),
    "crossrepo-a2a-config-b212-get-invite-room-redemption-or-404": ("B212 invite/redeem boundary for _get_invite_room_redemption_or_404: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:crossrepo-a2a-config-b212-get-invite-room-redemption-or-404", "boundary:closed"), ("guard-broken:crossrepo-a2a-config-b212-get-invite-room-redemption-or-404", "risk:listagentintegrations-boundary-broken")),
    "crossrepo-a2a-config-b213-bind-xmtp-group": ("B213 membership-read-boundary boundary for bind_xmtp_group: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:crossrepo-a2a-config-b213-bind-xmtp-group", "boundary:closed"), ("guard-broken:crossrepo-a2a-config-b213-bind-xmtp-group", "risk:listagentintegrations-boundary-broken")),
    "crossrepo-a2a-config-b215-send-email-code": ("B215 auth/nonce/session boundary for send_email_code: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:crossrepo-a2a-config-b215-send-email-code", "boundary:closed"), ("guard-broken:crossrepo-a2a-config-b215-send-email-code", "risk:listagentintegrations-boundary-broken")),
    "crossrepo-a2a-config-b217-expire-delivery": ("B217 a2a/task/wakeup/ws boundary for expire_delivery: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:crossrepo-a2a-config-b217-expire-delivery", "boundary:closed"), ("guard-broken:crossrepo-a2a-config-b217-expire-delivery", "risk:listagentintegrations-boundary-broken")),
    "crossrepo-a2a-config-b218-init": ("B218 a2a/task/wakeup/ws boundary for __init__: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:crossrepo-a2a-config-b218-init", "boundary:closed"), ("guard-broken:crossrepo-a2a-config-b218-init", "risk:listagentintegrations-boundary-broken")),
    "crossrepo-a2a-config-b220-validate-agent-token-ttl": ("B220 config/db/observability boundary for validate_agent_token_ttl: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:crossrepo-a2a-config-b220-validate-agent-token-ttl", "boundary:closed"), ("guard-broken:crossrepo-a2a-config-b220-validate-agent-token-ttl", "risk:listagentintegrations-boundary-broken")),
    "crossrepo-a2a-config-b221-validate-agent-token-ttl-max": ("B221 config/db/observability boundary for validate_agent_token_ttl_max: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:crossrepo-a2a-config-b221-validate-agent-token-ttl-max", "boundary:closed"), ("guard-broken:crossrepo-a2a-config-b221-validate-agent-token-ttl-max", "risk:listagentintegrations-boundary-broken")),
    "crossrepo-a2a-config-b222-init-db": ("B222 config/db/observability boundary for init_db: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:crossrepo-a2a-config-b222-init-db", "boundary:closed"), ("guard-broken:crossrepo-a2a-config-b222-init-db", "risk:listagentintegrations-boundary-broken")),
    "crossrepo-a2a-config-b224-download-file": ("B224 config/db/observability boundary for download_file: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:crossrepo-a2a-config-b224-download-file", "boundary:closed"), ("guard-broken:crossrepo-a2a-config-b224-download-file", "risk:listagentintegrations-boundary-broken")),
    "crossrepo-a2a-config-b225-agent-seat-token": ("B225 helper/seat/pairing boundary for agent_seat_token: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:crossrepo-a2a-config-b225-agent-seat-token", "boundary:closed"), ("guard-broken:crossrepo-a2a-config-b225-agent-seat-token", "risk:listagentintegrations-boundary-broken")),
    "crossrepo-a2a-config-b228-appendjsonlinebounded": ("B228 ledger/revocation-integrity boundary for appendJsonLineBounded: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:crossrepo-a2a-config-b228-appendjsonlinebounded", "boundary:closed"), ("guard-broken:crossrepo-a2a-config-b228-appendjsonlinebounded", "risk:listagentintegrations-boundary-broken")),
    "crossrepo-a2a-config-b232-createagentscancache": ("B232 discovery/join boundary for createAgentScanCache: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:crossrepo-a2a-config-b232-createagentscancache", "boundary:closed"), ("guard-broken:crossrepo-a2a-config-b232-createagentscancache", "risk:listagentintegrations-boundary-broken")),
    "crossrepo-a2a-config-b233-bindgrouptohub": ("B233 worker-guard boundary for bindGroupToHub: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:crossrepo-a2a-config-b233-bindgrouptohub", "boundary:closed"), ("guard-broken:crossrepo-a2a-config-b233-bindgrouptohub", "risk:listagentintegrations-boundary-broken")),
    "crossrepo-a2a-config-b234-listagentintegrations": ("B234 discovery/join boundary for listAgentIntegrations: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:crossrepo-a2a-config-b234-listagentintegrations", "boundary:closed"), ("guard-broken:crossrepo-a2a-config-b234-listagentintegrations", "risk:listagentintegrations-boundary-broken")),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"model80[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action="commit the modeled Wave 137A crossrepo-a2a-config boundary",
    )
