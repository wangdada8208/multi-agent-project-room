"""Model 80 — frontend-state-e2ee boundary.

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

MODEL = "wave137a-frontend-state-e2ee-boundary"

CASE_ORDER = (
    "frontend-state-e2ee-b124-loadpersisteddevicekey",
    "frontend-state-e2ee-b126-confirm-revocation",
    "frontend-state-e2ee-b127-send-verification-email",
    "frontend-state-e2ee-b128-revoke-other-browser-sessions",
    "frontend-state-e2ee-b129-readledger",
    "frontend-state-e2ee-b130-buildworkstreamheartbeat",
    "frontend-state-e2ee-b131-commandpalette",
    "frontend-state-e2ee-b132-parsechunkedattachmentframe",
    "frontend-state-e2ee-b133-fetch-google-jwks",
    "frontend-state-e2ee-b134-logout",
    "frontend-state-e2ee-b135-create-ws-ticket",
    "frontend-state-e2ee-b136-validate-agent-token-ttl-relation",
    "frontend-state-e2ee-b138-get-current-helper-for-heartbeat",
    "frontend-state-e2ee-b139-create-doc",
    "frontend-state-e2ee-b140-buildsafeactivityevent",
    "frontend-state-e2ee-b141-upsertyamlserver",
    "frontend-state-e2ee-b142-validbusyinstant",
    "frontend-state-e2ee-b144-boundedrevocationstep",
    "frontend-state-e2ee-b145-serializeencryptedattachmentmessage",
    "frontend-state-e2ee-b146-write-workstream-heartbeat",
    "frontend-state-e2ee-b147-get-invite-info",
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
    "frontend-state-e2ee-b124-loadpersisteddevicekey": ("B124 E2EE/crypto boundary for loadPersistedDeviceKey: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:frontend-state-e2ee-b124-loadpersisteddevicekey", "boundary:closed"), ("guard-broken:frontend-state-e2ee-b124-loadpersisteddevicekey", "risk:get-invite-info-boundary-broken")),
    "frontend-state-e2ee-b126-confirm-revocation": ("B126 worker-guard boundary for confirm_revocation: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:frontend-state-e2ee-b126-confirm-revocation", "boundary:closed"), ("guard-broken:frontend-state-e2ee-b126-confirm-revocation", "risk:get-invite-info-boundary-broken")),
    "frontend-state-e2ee-b127-send-verification-email": ("B127 auth/nonce/session boundary for send_verification_email: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:frontend-state-e2ee-b127-send-verification-email", "boundary:closed"), ("guard-broken:frontend-state-e2ee-b127-send-verification-email", "risk:get-invite-info-boundary-broken")),
    "frontend-state-e2ee-b128-revoke-other-browser-sessions": ("B128 auth/nonce/session boundary for revoke_other_browser_sessions: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:frontend-state-e2ee-b128-revoke-other-browser-sessions", "boundary:closed"), ("guard-broken:frontend-state-e2ee-b128-revoke-other-browser-sessions", "risk:get-invite-info-boundary-broken")),
    "frontend-state-e2ee-b129-readledger": ("B129 ledger/revocation-integrity boundary for readLedger: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:frontend-state-e2ee-b129-readledger", "boundary:closed"), ("guard-broken:frontend-state-e2ee-b129-readledger", "risk:get-invite-info-boundary-broken")),
    "frontend-state-e2ee-b130-buildworkstreamheartbeat": ("B130 worker-guard boundary for buildWorkstreamHeartbeat: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:frontend-state-e2ee-b130-buildworkstreamheartbeat", "boundary:closed"), ("guard-broken:frontend-state-e2ee-b130-buildworkstreamheartbeat", "risk:get-invite-info-boundary-broken")),
    "frontend-state-e2ee-b131-commandpalette": ("B131 frontend-state-guard boundary for CommandPalette: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:frontend-state-e2ee-b131-commandpalette", "boundary:closed"), ("guard-broken:frontend-state-e2ee-b131-commandpalette", "risk:get-invite-info-boundary-broken")),
    "frontend-state-e2ee-b132-parsechunkedattachmentframe": ("B132 E2EE/crypto boundary for parseChunkedAttachmentFrame: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:frontend-state-e2ee-b132-parsechunkedattachmentframe", "boundary:closed"), ("guard-broken:frontend-state-e2ee-b132-parsechunkedattachmentframe", "risk:get-invite-info-boundary-broken")),
    "frontend-state-e2ee-b133-fetch-google-jwks": ("B133 auth/nonce/session boundary for _fetch_google_jwks: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:frontend-state-e2ee-b133-fetch-google-jwks", "boundary:closed"), ("guard-broken:frontend-state-e2ee-b133-fetch-google-jwks", "risk:get-invite-info-boundary-broken")),
    "frontend-state-e2ee-b134-logout": ("B134 auth/nonce/session boundary for logout: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:frontend-state-e2ee-b134-logout", "boundary:closed"), ("guard-broken:frontend-state-e2ee-b134-logout", "risk:get-invite-info-boundary-broken")),
    "frontend-state-e2ee-b135-create-ws-ticket": ("B135 auth/nonce/session boundary for create_ws_ticket: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:frontend-state-e2ee-b135-create-ws-ticket", "boundary:closed"), ("guard-broken:frontend-state-e2ee-b135-create-ws-ticket", "risk:get-invite-info-boundary-broken")),
    "frontend-state-e2ee-b136-validate-agent-token-ttl-relation": ("B136 config/db/observability boundary for validate_agent_token_ttl_relation: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:frontend-state-e2ee-b136-validate-agent-token-ttl-relation", "boundary:closed"), ("guard-broken:frontend-state-e2ee-b136-validate-agent-token-ttl-relation", "risk:get-invite-info-boundary-broken")),
    "frontend-state-e2ee-b138-get-current-helper-for-heartbeat": ("B138 helper/seat/pairing boundary for get_current_helper_for_heartbeat: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:frontend-state-e2ee-b138-get-current-helper-for-heartbeat", "boundary:closed"), ("guard-broken:frontend-state-e2ee-b138-get-current-helper-for-heartbeat", "risk:get-invite-info-boundary-broken")),
    "frontend-state-e2ee-b139-create-doc": ("B139 membership-read-boundary boundary for create_doc: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:frontend-state-e2ee-b139-create-doc", "boundary:closed"), ("guard-broken:frontend-state-e2ee-b139-create-doc", "risk:get-invite-info-boundary-broken")),
    "frontend-state-e2ee-b140-buildsafeactivityevent": ("B140 worker-guard boundary for buildSafeActivityEvent: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:frontend-state-e2ee-b140-buildsafeactivityevent", "boundary:closed"), ("guard-broken:frontend-state-e2ee-b140-buildsafeactivityevent", "risk:get-invite-info-boundary-broken")),
    "frontend-state-e2ee-b141-upsertyamlserver": ("B141 worker-guard boundary for upsertYamlServer: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:frontend-state-e2ee-b141-upsertyamlserver", "boundary:closed"), ("guard-broken:frontend-state-e2ee-b141-upsertyamlserver", "risk:get-invite-info-boundary-broken")),
    "frontend-state-e2ee-b142-validbusyinstant": ("B142 worker-guard boundary for validBusyInstant: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:frontend-state-e2ee-b142-validbusyinstant", "boundary:closed"), ("guard-broken:frontend-state-e2ee-b142-validbusyinstant", "risk:get-invite-info-boundary-broken")),
    "frontend-state-e2ee-b144-boundedrevocationstep": ("B144 discovery/join boundary for boundedRevocationStep: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:frontend-state-e2ee-b144-boundedrevocationstep", "boundary:closed"), ("guard-broken:frontend-state-e2ee-b144-boundedrevocationstep", "risk:get-invite-info-boundary-broken")),
    "frontend-state-e2ee-b145-serializeencryptedattachmentmessage": ("B145 E2EE/crypto boundary for serializeEncryptedAttachmentMessage: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:frontend-state-e2ee-b145-serializeencryptedattachmentmessage", "boundary:closed"), ("guard-broken:frontend-state-e2ee-b145-serializeencryptedattachmentmessage", "risk:get-invite-info-boundary-broken")),
    "frontend-state-e2ee-b146-write-workstream-heartbeat": ("B146 membership-read-boundary boundary for write_workstream_heartbeat: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:frontend-state-e2ee-b146-write-workstream-heartbeat", "boundary:closed"), ("guard-broken:frontend-state-e2ee-b146-write-workstream-heartbeat", "risk:get-invite-info-boundary-broken")),
    "frontend-state-e2ee-b147-get-invite-info": ("B147 invite/redeem boundary for get_invite_info: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:frontend-state-e2ee-b147-get-invite-info", "boundary:closed"), ("guard-broken:frontend-state-e2ee-b147-get-invite-info", "risk:get-invite-info-boundary-broken")),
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
        action="commit the modeled Wave 137A frontend-state-e2ee boundary",
    )
