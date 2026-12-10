"""Model 79 — helper-worker-discovery boundary.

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

MODEL = "wave136a-helper-worker-discovery-boundary"

CASE_ORDER = (
    "helper-worker-discovery-failures-const-block-in-triggers",
    "helper-worker-discovery-issue-invitation",
    "helper-worker-discovery-encryptmanifest",
    "helper-worker-discovery-on-message-send",
    "helper-worker-discovery-validate-loaded-task",
    "helper-worker-discovery-init",
    "helper-worker-discovery-issue-ws-ticket",
    "helper-worker-discovery-change-password",
    "helper-worker-discovery-useapprovaldecisionqueue",
    "helper-worker-discovery-encryptpayloadchunks",
    "helper-worker-discovery-check-rate-limit-async",
    "helper-worker-discovery-check-rate-limit-sync",
    "helper-worker-discovery-login-with-google",
    "helper-worker-discovery-resume",
    "helper-worker-discovery-decode-access-token",
    "helper-worker-discovery-executionblocked",
    "helper-worker-discovery-validatetransfer",
    "helper-worker-discovery-sanitizetaskpatch",
    "helper-worker-discovery-agent-register",
    "helper-worker-discovery-raw",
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
    "helper-worker-discovery-failures-const-block-in-triggers": ("B061 worker-guard boundary for failures (const/block in triggers): the anchored production guard fails closed so the modeled boundary stays closed", ("guard:helper-worker-discovery-failures-const-block-in-triggers", "boundary:closed"), ("guard-broken:helper-worker-discovery-failures-const-block-in-triggers", "risk:helper-worker-discovery-failures-const-block-in-triggers-boundary-broken")),
    "helper-worker-discovery-issue-invitation": ("B062 invite/redeem boundary for issue_invitation: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:helper-worker-discovery-issue-invitation", "boundary:closed"), ("guard-broken:helper-worker-discovery-issue-invitation", "risk:helper-worker-discovery-issue-invitation-boundary-broken")),
    "helper-worker-discovery-encryptmanifest": ("B063 E2EE/crypto boundary for encryptManifest: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:helper-worker-discovery-encryptmanifest", "boundary:closed"), ("guard-broken:helper-worker-discovery-encryptmanifest", "risk:helper-worker-discovery-encryptmanifest-boundary-broken")),
    "helper-worker-discovery-on-message-send": ("B064 a2a/task/wakeup/ws boundary for on_message_send: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:helper-worker-discovery-on-message-send", "boundary:closed"), ("guard-broken:helper-worker-discovery-on-message-send", "risk:helper-worker-discovery-on-message-send-boundary-broken")),
    "helper-worker-discovery-validate-loaded-task": ("B065 a2a/task/wakeup/ws boundary for _validate_loaded_task: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:helper-worker-discovery-validate-loaded-task", "boundary:closed"), ("guard-broken:helper-worker-discovery-validate-loaded-task", "risk:helper-worker-discovery-validate-loaded-task-boundary-broken")),
    "helper-worker-discovery-init": ("B066 a2a/task/wakeup/ws boundary for __init__: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:helper-worker-discovery-init", "boundary:closed"), ("guard-broken:helper-worker-discovery-init", "risk:helper-worker-discovery-init-boundary-broken")),
    "helper-worker-discovery-issue-ws-ticket": ("B067 auth/nonce/session boundary for issue_ws_ticket: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:helper-worker-discovery-issue-ws-ticket", "boundary:closed"), ("guard-broken:helper-worker-discovery-issue-ws-ticket", "risk:helper-worker-discovery-issue-ws-ticket-boundary-broken")),
    "helper-worker-discovery-change-password": ("B068 auth/nonce/session boundary for change_password: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:helper-worker-discovery-change-password", "boundary:closed"), ("guard-broken:helper-worker-discovery-change-password", "risk:helper-worker-discovery-change-password-boundary-broken")),
    "helper-worker-discovery-useapprovaldecisionqueue": ("B069 frontend-state-guard boundary for useApprovalDecisionQueue: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:helper-worker-discovery-useapprovaldecisionqueue", "boundary:closed"), ("guard-broken:helper-worker-discovery-useapprovaldecisionqueue", "risk:helper-worker-discovery-useapprovaldecisionqueue-boundary-broken")),
    "helper-worker-discovery-encryptpayloadchunks": ("B070 E2EE/crypto boundary for encryptPayloadChunks: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:helper-worker-discovery-encryptpayloadchunks", "boundary:closed"), ("guard-broken:helper-worker-discovery-encryptpayloadchunks", "risk:helper-worker-discovery-encryptpayloadchunks-boundary-broken")),
    "helper-worker-discovery-check-rate-limit-async": ("B071 rate-limit/quota boundary for _check_rate_limit_async: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:helper-worker-discovery-check-rate-limit-async", "boundary:closed"), ("guard-broken:helper-worker-discovery-check-rate-limit-async", "risk:helper-worker-discovery-check-rate-limit-async-boundary-broken")),
    "helper-worker-discovery-check-rate-limit-sync": ("B072 rate-limit/quota boundary for _check_rate_limit_sync: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:helper-worker-discovery-check-rate-limit-sync", "boundary:closed"), ("guard-broken:helper-worker-discovery-check-rate-limit-sync", "risk:helper-worker-discovery-check-rate-limit-sync-boundary-broken")),
    "helper-worker-discovery-login-with-google": ("B073 auth/nonce/session boundary for login_with_google: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:helper-worker-discovery-login-with-google", "boundary:closed"), ("guard-broken:helper-worker-discovery-login-with-google", "risk:helper-worker-discovery-login-with-google-boundary-broken")),
    "helper-worker-discovery-resume": ("B074 a2a/task/wakeup/ws boundary for resume: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:helper-worker-discovery-resume", "boundary:closed"), ("guard-broken:helper-worker-discovery-resume", "risk:helper-worker-discovery-resume-boundary-broken")),
    "helper-worker-discovery-decode-access-token": ("B075 auth/nonce/session boundary for decode_access_token: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:helper-worker-discovery-decode-access-token", "boundary:closed"), ("guard-broken:helper-worker-discovery-decode-access-token", "risk:helper-worker-discovery-decode-access-token-boundary-broken")),
    "helper-worker-discovery-executionblocked": ("B076 consent/grant boundary for executionBlocked: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:helper-worker-discovery-executionblocked", "boundary:closed"), ("guard-broken:helper-worker-discovery-executionblocked", "risk:helper-worker-discovery-executionblocked-boundary-broken")),
    "helper-worker-discovery-validatetransfer": ("B077 E2EE/crypto boundary for validateTransfer: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:helper-worker-discovery-validatetransfer", "boundary:closed"), ("guard-broken:helper-worker-discovery-validatetransfer", "risk:helper-worker-discovery-validatetransfer-boundary-broken")),
    "helper-worker-discovery-sanitizetaskpatch": ("B078 frontend-state-guard boundary for sanitizeTaskPatch: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:helper-worker-discovery-sanitizetaskpatch", "boundary:closed"), ("guard-broken:helper-worker-discovery-sanitizetaskpatch", "risk:helper-worker-discovery-sanitizetaskpatch-boundary-broken")),
    "helper-worker-discovery-agent-register": ("B079 invite/redeem boundary for _agent_register: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:helper-worker-discovery-agent-register", "boundary:closed"), ("guard-broken:helper-worker-discovery-agent-register", "risk:helper-worker-discovery-agent-register-boundary-broken")),
    "helper-worker-discovery-raw": ("B080 worker-guard boundary for raw: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:helper-worker-discovery-raw", "boundary:closed"), ("guard-broken:helper-worker-discovery-raw", "risk:helper-worker-discovery-raw-boundary-broken")),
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
        action="commit the modeled Wave 136A helper-worker-discovery boundary",
    )
