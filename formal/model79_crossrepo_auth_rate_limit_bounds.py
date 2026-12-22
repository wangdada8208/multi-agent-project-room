"""Model 79 — crossrepo-auth-quota boundary.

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

MODEL = "wave136a-crossrepo-auth-quota-boundary"

CASE_ORDER = (
    "crossrepo-auth-quota-validate-production-secrets",
    "crossrepo-auth-quota-decodeenvelope",
    "crossrepo-auth-quota-require-dialogue-room-role",
    "crossrepo-auth-quota-decide-approval",
    "crossrepo-auth-quota-issue-local-helper-session",
    "crossrepo-auth-quota-post",
    "crossrepo-auth-quota-loadencryptedroomchecklist",
    "crossrepo-auth-quota-verify-google-id-token",
    "crossrepo-auth-quota-withxmtpdeadline",
    "crossrepo-auth-quota-executerevocationintent",
    "crossrepo-auth-quota-stop",
    "crossrepo-auth-quota-get-or-create-agent-user",
    "crossrepo-auth-quota-broadcast",
    "crossrepo-auth-quota-flushoutbox",
    "crossrepo-auth-quota-approveconsent",
    "crossrepo-auth-quota-signedproof",
    "crossrepo-auth-quota-restoreinbox",
    "crossrepo-auth-quota-dispatchtext",
    "crossrepo-auth-quota-registeroutboundchunkedattachment",
    "crossrepo-auth-quota-acquire",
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
    "crossrepo-auth-quota-validate-production-secrets": ("B081 config/db/observability boundary for validate_production_secrets: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:crossrepo-auth-quota-validate-production-secrets", "boundary:closed"), ("guard-broken:crossrepo-auth-quota-validate-production-secrets", "risk:crossrepo-auth-quota-validate-production-secrets-boundary-broken")),
    "crossrepo-auth-quota-decodeenvelope": ("B082 ledger/revocation-integrity boundary for decodeEnvelope: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:crossrepo-auth-quota-decodeenvelope", "boundary:closed"), ("guard-broken:crossrepo-auth-quota-decodeenvelope", "risk:crossrepo-auth-quota-decodeenvelope-boundary-broken")),
    "crossrepo-auth-quota-require-dialogue-room-role": ("B083 a2a/task/wakeup/ws boundary for _require_dialogue_room_role: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:crossrepo-auth-quota-require-dialogue-room-role", "boundary:closed"), ("guard-broken:crossrepo-auth-quota-require-dialogue-room-role", "risk:crossrepo-auth-quota-require-dialogue-room-role-boundary-broken")),
    "crossrepo-auth-quota-decide-approval": ("B084 membership-read-boundary boundary for decide_approval: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:crossrepo-auth-quota-decide-approval", "boundary:closed"), ("guard-broken:crossrepo-auth-quota-decide-approval", "risk:crossrepo-auth-quota-decide-approval-boundary-broken")),
    "crossrepo-auth-quota-issue-local-helper-session": ("B085 helper/seat/pairing boundary for issue_local_helper_session: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:crossrepo-auth-quota-issue-local-helper-session", "boundary:closed"), ("guard-broken:crossrepo-auth-quota-issue-local-helper-session", "risk:crossrepo-auth-quota-issue-local-helper-session-boundary-broken")),
    "crossrepo-auth-quota-post": ("B086 helper/seat/pairing boundary for post: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:crossrepo-auth-quota-post", "boundary:closed"), ("guard-broken:crossrepo-auth-quota-post", "risk:crossrepo-auth-quota-post-boundary-broken")),
    "crossrepo-auth-quota-loadencryptedroomchecklist": ("B087 E2EE/crypto boundary for loadEncryptedRoomChecklist: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:crossrepo-auth-quota-loadencryptedroomchecklist", "boundary:closed"), ("guard-broken:crossrepo-auth-quota-loadencryptedroomchecklist", "risk:crossrepo-auth-quota-loadencryptedroomchecklist-boundary-broken")),
    "crossrepo-auth-quota-verify-google-id-token": ("B088 auth/nonce/session boundary for verify_google_id_token: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:crossrepo-auth-quota-verify-google-id-token", "boundary:closed"), ("guard-broken:crossrepo-auth-quota-verify-google-id-token", "risk:crossrepo-auth-quota-verify-google-id-token-boundary-broken")),
    "crossrepo-auth-quota-withxmtpdeadline": ("B089 frontend-state-guard boundary for withXmtpDeadline: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:crossrepo-auth-quota-withxmtpdeadline", "boundary:closed"), ("guard-broken:crossrepo-auth-quota-withxmtpdeadline", "risk:crossrepo-auth-quota-withxmtpdeadline-boundary-broken")),
    "crossrepo-auth-quota-executerevocationintent": ("B090 discovery/join boundary for executeRevocationIntent: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:crossrepo-auth-quota-executerevocationintent", "boundary:closed"), ("guard-broken:crossrepo-auth-quota-executerevocationintent", "risk:crossrepo-auth-quota-executerevocationintent-boundary-broken")),
    "crossrepo-auth-quota-stop": ("B091 a2a/task/wakeup/ws boundary for stop: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:crossrepo-auth-quota-stop", "boundary:closed"), ("guard-broken:crossrepo-auth-quota-stop", "risk:crossrepo-auth-quota-stop-boundary-broken")),
    "crossrepo-auth-quota-get-or-create-agent-user": ("B092 helper/seat/pairing boundary for _get_or_create_agent_user: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:crossrepo-auth-quota-get-or-create-agent-user", "boundary:closed"), ("guard-broken:crossrepo-auth-quota-get-or-create-agent-user", "risk:crossrepo-auth-quota-get-or-create-agent-user-boundary-broken")),
    "crossrepo-auth-quota-broadcast": ("B093 a2a/task/wakeup/ws boundary for broadcast: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:crossrepo-auth-quota-broadcast", "boundary:closed"), ("guard-broken:crossrepo-auth-quota-broadcast", "risk:crossrepo-auth-quota-broadcast-boundary-broken")),
    "crossrepo-auth-quota-flushoutbox": ("B094 worker-guard boundary for flushOutbox: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:crossrepo-auth-quota-flushoutbox", "boundary:closed"), ("guard-broken:crossrepo-auth-quota-flushoutbox", "risk:crossrepo-auth-quota-flushoutbox-boundary-broken")),
    "crossrepo-auth-quota-approveconsent": ("B095 consent/grant boundary for approveConsent: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:crossrepo-auth-quota-approveconsent", "boundary:closed"), ("guard-broken:crossrepo-auth-quota-approveconsent", "risk:crossrepo-auth-quota-approveconsent-boundary-broken")),
    "crossrepo-auth-quota-signedproof": ("B096 worker-guard boundary for signedProof: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:crossrepo-auth-quota-signedproof", "boundary:closed"), ("guard-broken:crossrepo-auth-quota-signedproof", "risk:crossrepo-auth-quota-signedproof-boundary-broken")),
    "crossrepo-auth-quota-restoreinbox": ("B097 worker-guard boundary for restoreInbox: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:crossrepo-auth-quota-restoreinbox", "boundary:closed"), ("guard-broken:crossrepo-auth-quota-restoreinbox", "risk:crossrepo-auth-quota-restoreinbox-boundary-broken")),
    "crossrepo-auth-quota-dispatchtext": ("B098 worker-guard boundary for dispatchText: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:crossrepo-auth-quota-dispatchtext", "boundary:closed"), ("guard-broken:crossrepo-auth-quota-dispatchtext", "risk:crossrepo-auth-quota-dispatchtext-boundary-broken")),
    "crossrepo-auth-quota-registeroutboundchunkedattachment": ("B099 E2EE/crypto boundary for registerOutboundChunkedAttachment: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:crossrepo-auth-quota-registeroutboundchunkedattachment", "boundary:closed"), ("guard-broken:crossrepo-auth-quota-registeroutboundchunkedattachment", "risk:crossrepo-auth-quota-registeroutboundchunkedattachment-boundary-broken")),
    "crossrepo-auth-quota-acquire": ("B100 rate-limit/quota boundary for acquire: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:crossrepo-auth-quota-acquire", "boundary:closed"), ("guard-broken:crossrepo-auth-quota-acquire", "risk:crossrepo-auth-quota-acquire-boundary-broken")),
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
        action="commit the modeled Wave 136A crossrepo-auth-quota boundary",
    )
