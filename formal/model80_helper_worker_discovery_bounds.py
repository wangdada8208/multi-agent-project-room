"""Model 80 — helper-worker-discovery boundary.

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

MODEL = "wave137a-helper-worker-discovery-boundary"

CASE_ORDER = (
    "helper-worker-discovery-b150-removemanualagent",
    "helper-worker-discovery-b151-splitparam",
    "helper-worker-discovery-b152-syncmessages",
    "helper-worker-discovery-b153-parsexmtpattachmentkey",
    "helper-worker-discovery-b154-deliver-or-raise",
    "helper-worker-discovery-b155-get-jwk-for-kid",
    "helper-worker-discovery-b156-live-pending-releases",
    "helper-worker-discovery-b157-init",
    "helper-worker-discovery-b158-get-current-user",
    "helper-worker-discovery-b160-allowownernotesorigin",
    "helper-worker-discovery-b161-id",
    "helper-worker-discovery-b162-apifetch",
    "helper-worker-discovery-b163-serializechunkedattachmentframe",
    "helper-worker-discovery-b165-listremotemcptokens",
    "helper-worker-discovery-b166-parsexmtpattachmentenvelope",
    "helper-worker-discovery-b167-on-cancel-task",
    "helper-worker-discovery-b168-revoke-invitation",
    "helper-worker-discovery-b170-bind-my-xmtp-address",
    "helper-worker-discovery-b171-expire-locked",
    "helper-worker-discovery-b172-run-once",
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
    "helper-worker-discovery-b150-removemanualagent": ("B150 discovery/join boundary for removeManualAgent: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:helper-worker-discovery-b150-removemanualagent", "boundary:closed"), ("guard-broken:helper-worker-discovery-b150-removemanualagent", "risk:run-once-boundary-broken")),
    "helper-worker-discovery-b151-splitparam": ("B151 consent/grant boundary for splitParam: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:helper-worker-discovery-b151-splitparam", "boundary:closed"), ("guard-broken:helper-worker-discovery-b151-splitparam", "risk:run-once-boundary-broken")),
    "helper-worker-discovery-b152-syncmessages": ("B152 frontend-state-guard boundary for syncMessages: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:helper-worker-discovery-b152-syncmessages", "boundary:closed"), ("guard-broken:helper-worker-discovery-b152-syncmessages", "risk:run-once-boundary-broken")),
    "helper-worker-discovery-b153-parsexmtpattachmentkey": ("B153 E2EE/crypto boundary for parseXmtpAttachmentKey: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:helper-worker-discovery-b153-parsexmtpattachmentkey", "boundary:closed"), ("guard-broken:helper-worker-discovery-b153-parsexmtpattachmentkey", "risk:run-once-boundary-broken")),
    "helper-worker-discovery-b154-deliver-or-raise": ("B154 invite/redeem boundary for _deliver_or_raise: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:helper-worker-discovery-b154-deliver-or-raise", "boundary:closed"), ("guard-broken:helper-worker-discovery-b154-deliver-or-raise", "risk:run-once-boundary-broken")),
    "helper-worker-discovery-b155-get-jwk-for-kid": ("B155 auth/nonce/session boundary for _get_jwk_for_kid: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:helper-worker-discovery-b155-get-jwk-for-kid", "boundary:closed"), ("guard-broken:helper-worker-discovery-b155-get-jwk-for-kid", "risk:run-once-boundary-broken")),
    "helper-worker-discovery-b156-live-pending-releases": ("B156 rate-limit/quota boundary for _live_pending_releases: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:helper-worker-discovery-b156-live-pending-releases", "boundary:closed"), ("guard-broken:helper-worker-discovery-b156-live-pending-releases", "risk:run-once-boundary-broken")),
    "helper-worker-discovery-b157-init": ("B157 a2a/task/wakeup/ws boundary for __init__: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:helper-worker-discovery-b157-init", "boundary:closed"), ("guard-broken:helper-worker-discovery-b157-init", "risk:run-once-boundary-broken")),
    "helper-worker-discovery-b158-get-current-user": ("B158 auth/nonce/session boundary for get_current_user: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:helper-worker-discovery-b158-get-current-user", "boundary:closed"), ("guard-broken:helper-worker-discovery-b158-get-current-user", "risk:run-once-boundary-broken")),
    "helper-worker-discovery-b160-allowownernotesorigin": ("B160 consent/grant boundary for allowOwnerNotesOrigin: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:helper-worker-discovery-b160-allowownernotesorigin", "boundary:closed"), ("guard-broken:helper-worker-discovery-b160-allowownernotesorigin", "risk:run-once-boundary-broken")),
    "helper-worker-discovery-b161-id": ("B161 frontend-state-guard boundary for id: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:helper-worker-discovery-b161-id", "boundary:closed"), ("guard-broken:helper-worker-discovery-b161-id", "risk:run-once-boundary-broken")),
    "helper-worker-discovery-b162-apifetch": ("B162 frontend-state-guard boundary for apiFetch: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:helper-worker-discovery-b162-apifetch", "boundary:closed"), ("guard-broken:helper-worker-discovery-b162-apifetch", "risk:run-once-boundary-broken")),
    "helper-worker-discovery-b163-serializechunkedattachmentframe": ("B163 E2EE/crypto boundary for serializeChunkedAttachmentFrame: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:helper-worker-discovery-b163-serializechunkedattachmentframe", "boundary:closed"), ("guard-broken:helper-worker-discovery-b163-serializechunkedattachmentframe", "risk:run-once-boundary-broken")),
    "helper-worker-discovery-b165-listremotemcptokens": ("B165 consent/grant boundary for listRemoteMcpTokens: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:helper-worker-discovery-b165-listremotemcptokens", "boundary:closed"), ("guard-broken:helper-worker-discovery-b165-listremotemcptokens", "risk:run-once-boundary-broken")),
    "helper-worker-discovery-b166-parsexmtpattachmentenvelope": ("B166 E2EE/crypto boundary for parseXmtpAttachmentEnvelope: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:helper-worker-discovery-b166-parsexmtpattachmentenvelope", "boundary:closed"), ("guard-broken:helper-worker-discovery-b166-parsexmtpattachmentenvelope", "risk:run-once-boundary-broken")),
    "helper-worker-discovery-b167-on-cancel-task": ("B167 a2a/task/wakeup/ws boundary for on_cancel_task: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:helper-worker-discovery-b167-on-cancel-task", "boundary:closed"), ("guard-broken:helper-worker-discovery-b167-on-cancel-task", "risk:run-once-boundary-broken")),
    "helper-worker-discovery-b168-revoke-invitation": ("B168 invite/redeem boundary for revoke_invitation: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:helper-worker-discovery-b168-revoke-invitation", "boundary:closed"), ("guard-broken:helper-worker-discovery-b168-revoke-invitation", "risk:run-once-boundary-broken")),
    "helper-worker-discovery-b170-bind-my-xmtp-address": ("B170 worker-guard boundary for bind_my_xmtp_address: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:helper-worker-discovery-b170-bind-my-xmtp-address", "boundary:closed"), ("guard-broken:helper-worker-discovery-b170-bind-my-xmtp-address", "risk:run-once-boundary-broken")),
    "helper-worker-discovery-b171-expire-locked": ("B171 a2a/task/wakeup/ws boundary for _expire_locked: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:helper-worker-discovery-b171-expire-locked", "boundary:closed"), ("guard-broken:helper-worker-discovery-b171-expire-locked", "risk:run-once-boundary-broken")),
    "helper-worker-discovery-b172-run-once": ("B172 a2a/task/wakeup/ws boundary for run_once: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:helper-worker-discovery-b172-run-once", "boundary:closed"), ("guard-broken:helper-worker-discovery-b172-run-once", "risk:run-once-boundary-broken")),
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
        action="commit the modeled Wave 137A helper-worker-discovery boundary",
    )
