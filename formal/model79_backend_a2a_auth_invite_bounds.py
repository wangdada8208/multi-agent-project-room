"""Model 79 — backend-a2a-auth boundary.

The cases are terminal production-boundary facts anchored to merged production
source (backlog B001-B100, re-verified on a267895). Mutations remove or reorder
exactly the guarded facts; every mutation must therefore produce a shortest
non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = "wave136a-backend-a2a-auth-boundary"

CASE_ORDER = (
    "backend-a2a-auth-useremotemcptokens",
    "backend-a2a-auth-dir-const-block-in-clijoin",
    "backend-a2a-auth-redeem-room-invite",
    "backend-a2a-auth-encryptchunkedxmtpattachment",
    "backend-a2a-auth-seatenv",
    "backend-a2a-auth-issue-nonce",
    "backend-a2a-auth-postsessionrevocation",
    "backend-a2a-auth-guarded-const-block-in-http-protocol",
    "backend-a2a-auth-entry-const-block-in-http-protocol",
    "backend-a2a-auth-sendtoconversation",
    "backend-a2a-auth-ononline",
    "backend-a2a-auth-startmanagedseatlease",
    "backend-a2a-auth-readchunkedattachmentmanifest",
    "backend-a2a-auth-validate-agent-card-url",
    "backend-a2a-auth-usepermissionsmembership",
    "backend-a2a-auth-probe-const-block-in-up",
    "backend-a2a-auth-tick-const-block-in-usegroupsync",
    "backend-a2a-auth-names-const-block-in-roominbox",
    "backend-a2a-auth-require-signed-nonce",
    "backend-a2a-auth-validoptionaltime",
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
    "backend-a2a-auth-useremotemcptokens": ("B021 consent/grant boundary for useRemoteMcpTokens: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:backend-a2a-auth-useremotemcptokens", "boundary:closed"), ("guard-broken:backend-a2a-auth-useremotemcptokens", "risk:backend-a2a-auth-useremotemcptokens-boundary-broken")),
    "backend-a2a-auth-dir-const-block-in-clijoin": ("B022 discovery/join boundary for dir (const/block in cliJoin): the anchored production guard fails closed so the modeled boundary stays closed", ("guard:backend-a2a-auth-dir-const-block-in-clijoin", "boundary:closed"), ("guard-broken:backend-a2a-auth-dir-const-block-in-clijoin", "risk:backend-a2a-auth-dir-const-block-in-clijoin-boundary-broken")),
    "backend-a2a-auth-redeem-room-invite": ("B023 invite/redeem boundary for redeem_room_invite: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:backend-a2a-auth-redeem-room-invite", "boundary:closed"), ("guard-broken:backend-a2a-auth-redeem-room-invite", "risk:backend-a2a-auth-redeem-room-invite-boundary-broken")),
    "backend-a2a-auth-encryptchunkedxmtpattachment": ("B024 E2EE/crypto boundary for encryptChunkedXmtpAttachment: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:backend-a2a-auth-encryptchunkedxmtpattachment", "boundary:closed"), ("guard-broken:backend-a2a-auth-encryptchunkedxmtpattachment", "risk:backend-a2a-auth-encryptchunkedxmtpattachment-boundary-broken")),
    "backend-a2a-auth-seatenv": ("B025 worker-guard boundary for seatEnv: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:backend-a2a-auth-seatenv", "boundary:closed"), ("guard-broken:backend-a2a-auth-seatenv", "risk:backend-a2a-auth-seatenv-boundary-broken")),
    "backend-a2a-auth-issue-nonce": ("B026 auth/nonce/session boundary for issue_nonce: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:backend-a2a-auth-issue-nonce", "boundary:closed"), ("guard-broken:backend-a2a-auth-issue-nonce", "risk:backend-a2a-auth-issue-nonce-boundary-broken")),
    "backend-a2a-auth-postsessionrevocation": ("B027 auth/nonce/session boundary for postSessionRevocation: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:backend-a2a-auth-postsessionrevocation", "boundary:closed"), ("guard-broken:backend-a2a-auth-postsessionrevocation", "risk:backend-a2a-auth-postsessionrevocation-boundary-broken")),
    "backend-a2a-auth-guarded-const-block-in-http-protocol": ("B028 a2a/task/wakeup/ws boundary for guarded (const/block in http_protocol): the anchored production guard fails closed so the modeled boundary stays closed", ("guard:backend-a2a-auth-guarded-const-block-in-http-protocol", "boundary:closed"), ("guard-broken:backend-a2a-auth-guarded-const-block-in-http-protocol", "risk:backend-a2a-auth-guarded-const-block-in-http-protocol-boundary-broken")),
    "backend-a2a-auth-entry-const-block-in-http-protocol": ("B029 a2a/task/wakeup/ws boundary for entry (const/block in http_protocol): the anchored production guard fails closed so the modeled boundary stays closed", ("guard:backend-a2a-auth-entry-const-block-in-http-protocol", "boundary:closed"), ("guard-broken:backend-a2a-auth-entry-const-block-in-http-protocol", "risk:backend-a2a-auth-entry-const-block-in-http-protocol-boundary-broken")),
    "backend-a2a-auth-sendtoconversation": ("B030 worker-guard boundary for sendToConversation: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:backend-a2a-auth-sendtoconversation", "boundary:closed"), ("guard-broken:backend-a2a-auth-sendtoconversation", "risk:backend-a2a-auth-sendtoconversation-boundary-broken")),
    "backend-a2a-auth-ononline": ("B031 frontend-state-guard boundary for onOnline: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:backend-a2a-auth-ononline", "boundary:closed"), ("guard-broken:backend-a2a-auth-ononline", "risk:backend-a2a-auth-ononline-boundary-broken")),
    "backend-a2a-auth-startmanagedseatlease": ("B032 worker-guard boundary for startManagedSeatLease: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:backend-a2a-auth-startmanagedseatlease", "boundary:closed"), ("guard-broken:backend-a2a-auth-startmanagedseatlease", "risk:backend-a2a-auth-startmanagedseatlease-boundary-broken")),
    "backend-a2a-auth-readchunkedattachmentmanifest": ("B033 E2EE/crypto boundary for readChunkedAttachmentManifest: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:backend-a2a-auth-readchunkedattachmentmanifest", "boundary:closed"), ("guard-broken:backend-a2a-auth-readchunkedattachmentmanifest", "risk:backend-a2a-auth-readchunkedattachmentmanifest-boundary-broken")),
    "backend-a2a-auth-validate-agent-card-url": ("B034 SSRF/URL-egress boundary for validate_agent_card_url: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:backend-a2a-auth-validate-agent-card-url", "boundary:closed"), ("guard-broken:backend-a2a-auth-validate-agent-card-url", "risk:backend-a2a-auth-validate-agent-card-url-boundary-broken")),
    "backend-a2a-auth-usepermissionsmembership": ("B035 frontend-state-guard boundary for usePermissionsMembership: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:backend-a2a-auth-usepermissionsmembership", "boundary:closed"), ("guard-broken:backend-a2a-auth-usepermissionsmembership", "risk:backend-a2a-auth-usepermissionsmembership-boundary-broken")),
    "backend-a2a-auth-probe-const-block-in-up": ("B036 discovery/join boundary for probe (const/block in up): the anchored production guard fails closed so the modeled boundary stays closed", ("guard:backend-a2a-auth-probe-const-block-in-up", "boundary:closed"), ("guard-broken:backend-a2a-auth-probe-const-block-in-up", "risk:backend-a2a-auth-probe-const-block-in-up-boundary-broken")),
    "backend-a2a-auth-tick-const-block-in-usegroupsync": ("B037 frontend-state-guard boundary for tick (const/block in useGroupSync): the anchored production guard fails closed so the modeled boundary stays closed", ("guard:backend-a2a-auth-tick-const-block-in-usegroupsync", "boundary:closed"), ("guard-broken:backend-a2a-auth-tick-const-block-in-usegroupsync", "risk:backend-a2a-auth-tick-const-block-in-usegroupsync-boundary-broken")),
    "backend-a2a-auth-names-const-block-in-roominbox": ("B038 ledger/revocation-integrity boundary for names (const/block in roomInbox): the anchored production guard fails closed so the modeled boundary stays closed", ("guard:backend-a2a-auth-names-const-block-in-roominbox", "boundary:closed"), ("guard-broken:backend-a2a-auth-names-const-block-in-roominbox", "risk:backend-a2a-auth-names-const-block-in-roominbox-boundary-broken")),
    "backend-a2a-auth-require-signed-nonce": ("B039 auth/nonce/session boundary for require_signed_nonce: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:backend-a2a-auth-require-signed-nonce", "boundary:closed"), ("guard-broken:backend-a2a-auth-require-signed-nonce", "risk:backend-a2a-auth-require-signed-nonce-boundary-broken")),
    "backend-a2a-auth-validoptionaltime": ("B040 consent/grant boundary for validOptionalTime: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:backend-a2a-auth-validoptionaltime", "boundary:closed"), ("guard-broken:backend-a2a-auth-validoptionaltime", "risk:backend-a2a-auth-validoptionaltime-boundary-broken")),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"model79[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action="commit the modeled Wave 136A backend-a2a-auth boundary",
    )
