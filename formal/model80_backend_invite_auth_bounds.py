"""Model 80 — backend-invite-auth boundary.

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

MODEL = "wave137a-backend-invite-auth-boundary"

CASE_ORDER = (
    "backend-invite-auth-b101-approve-redemption",
    "backend-invite-auth-b102-require-role-for-update",
    "backend-invite-auth-b103-verify-and-consume-grant",
    "backend-invite-auth-b104-authenticate-helper",
    "backend-invite-auth-b105-validatehelperconfig",
    "backend-invite-auth-b106-enginefor",
    "backend-invite-auth-b107-post",
    "backend-invite-auth-b108-promise",
    "backend-invite-auth-b109-init",
    "backend-invite-auth-b110-sweep",
    "backend-invite-auth-b111-list-messages",
    "backend-invite-auth-b113-runbridge",
    "backend-invite-auth-b114-additemtoactiveroomchecklist",
    "backend-invite-auth-b115-unlockorcreateinboxkey",
    "backend-invite-auth-b116-workstream-actor",
    "backend-invite-auth-b118-get-shared-room-messages",
    "backend-invite-auth-b119-verify-and-consume-email-otp",
    "backend-invite-auth-b120-work-state-actor",
    "backend-invite-auth-b121-rawkind",
    "backend-invite-auth-b122-validpairresponse",
    "backend-invite-auth-b123-unlockorcreateinboxkeysinglepass",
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
    "backend-invite-auth-b101-approve-redemption": ("B101 worker-guard boundary for approve_redemption: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:backend-invite-auth-b101-approve-redemption", "boundary:closed"), ("guard-broken:backend-invite-auth-b101-approve-redemption", "risk:unlockorcreateinboxkeysinglepass-boundary-broken")),
    "backend-invite-auth-b102-require-role-for-update": ("B102 invite/redeem boundary for _require_role_for_update: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:backend-invite-auth-b102-require-role-for-update", "boundary:closed"), ("guard-broken:backend-invite-auth-b102-require-role-for-update", "risk:unlockorcreateinboxkeysinglepass-boundary-broken")),
    "backend-invite-auth-b103-verify-and-consume-grant": ("B103 membership-read-boundary boundary for verify_and_consume_grant: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:backend-invite-auth-b103-verify-and-consume-grant", "boundary:closed"), ("guard-broken:backend-invite-auth-b103-verify-and-consume-grant", "risk:unlockorcreateinboxkeysinglepass-boundary-broken")),
    "backend-invite-auth-b104-authenticate-helper": ("B104 helper/seat/pairing boundary for authenticate_helper: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:backend-invite-auth-b104-authenticate-helper", "boundary:closed"), ("guard-broken:backend-invite-auth-b104-authenticate-helper", "risk:unlockorcreateinboxkeysinglepass-boundary-broken")),
    "backend-invite-auth-b105-validatehelperconfig": ("B105 discovery/join boundary for validateHelperConfig: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:backend-invite-auth-b105-validatehelperconfig", "boundary:closed"), ("guard-broken:backend-invite-auth-b105-validatehelperconfig", "risk:unlockorcreateinboxkeysinglepass-boundary-broken")),
    "backend-invite-auth-b106-enginefor": ("B106 discovery/join boundary for engineFor: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:backend-invite-auth-b106-enginefor", "boundary:closed"), ("guard-broken:backend-invite-auth-b106-enginefor", "risk:unlockorcreateinboxkeysinglepass-boundary-broken")),
    "backend-invite-auth-b107-post": ("B107 worker-guard boundary for post: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:backend-invite-auth-b107-post", "boundary:closed"), ("guard-broken:backend-invite-auth-b107-post", "risk:unlockorcreateinboxkeysinglepass-boundary-broken")),
    "backend-invite-auth-b108-promise": ("B108 E2EE/crypto boundary for promise: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:backend-invite-auth-b108-promise", "boundary:closed"), ("guard-broken:backend-invite-auth-b108-promise", "risk:unlockorcreateinboxkeysinglepass-boundary-broken")),
    "backend-invite-auth-b109-init": ("B109 rate-limit/quota boundary for __init__: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:backend-invite-auth-b109-init", "boundary:closed"), ("guard-broken:backend-invite-auth-b109-init", "risk:unlockorcreateinboxkeysinglepass-boundary-broken")),
    "backend-invite-auth-b110-sweep": ("B110 rate-limit/quota boundary for sweep: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:backend-invite-auth-b110-sweep", "boundary:closed"), ("guard-broken:backend-invite-auth-b110-sweep", "risk:unlockorcreateinboxkeysinglepass-boundary-broken")),
    "backend-invite-auth-b111-list-messages": ("B111 worker-guard boundary for list_messages: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:backend-invite-auth-b111-list-messages", "boundary:closed"), ("guard-broken:backend-invite-auth-b111-list-messages", "risk:unlockorcreateinboxkeysinglepass-boundary-broken")),
    "backend-invite-auth-b113-runbridge": ("B113 worker-guard boundary for runBridge: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:backend-invite-auth-b113-runbridge", "boundary:closed"), ("guard-broken:backend-invite-auth-b113-runbridge", "risk:unlockorcreateinboxkeysinglepass-boundary-broken")),
    "backend-invite-auth-b114-additemtoactiveroomchecklist": ("B114 frontend-state-guard boundary for addItemToActiveRoomChecklist: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:backend-invite-auth-b114-additemtoactiveroomchecklist", "boundary:closed"), ("guard-broken:backend-invite-auth-b114-additemtoactiveroomchecklist", "risk:unlockorcreateinboxkeysinglepass-boundary-broken")),
    "backend-invite-auth-b115-unlockorcreateinboxkey": ("B115 E2EE/crypto boundary for unlockOrCreateInboxKey: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:backend-invite-auth-b115-unlockorcreateinboxkey", "boundary:closed"), ("guard-broken:backend-invite-auth-b115-unlockorcreateinboxkey", "risk:unlockorcreateinboxkeysinglepass-boundary-broken")),
    "backend-invite-auth-b116-workstream-actor": ("B116 membership-read-boundary boundary for _workstream_actor: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:backend-invite-auth-b116-workstream-actor", "boundary:closed"), ("guard-broken:backend-invite-auth-b116-workstream-actor", "risk:unlockorcreateinboxkeysinglepass-boundary-broken")),
    "backend-invite-auth-b118-get-shared-room-messages": ("B118 membership-read-boundary boundary for get_shared_room_messages: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:backend-invite-auth-b118-get-shared-room-messages", "boundary:closed"), ("guard-broken:backend-invite-auth-b118-get-shared-room-messages", "risk:unlockorcreateinboxkeysinglepass-boundary-broken")),
    "backend-invite-auth-b119-verify-and-consume-email-otp": ("B119 auth/nonce/session boundary for verify_and_consume_email_otp: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:backend-invite-auth-b119-verify-and-consume-email-otp", "boundary:closed"), ("guard-broken:backend-invite-auth-b119-verify-and-consume-email-otp", "risk:unlockorcreateinboxkeysinglepass-boundary-broken")),
    "backend-invite-auth-b120-work-state-actor": ("B120 helper/seat/pairing boundary for _work_state_actor: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:backend-invite-auth-b120-work-state-actor", "boundary:closed"), ("guard-broken:backend-invite-auth-b120-work-state-actor", "risk:unlockorcreateinboxkeysinglepass-boundary-broken")),
    "backend-invite-auth-b121-rawkind": ("B121 worker-guard boundary for rawKind: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:backend-invite-auth-b121-rawkind", "boundary:closed"), ("guard-broken:backend-invite-auth-b121-rawkind", "risk:unlockorcreateinboxkeysinglepass-boundary-broken")),
    "backend-invite-auth-b122-validpairresponse": ("B122 helper/seat/pairing boundary for validPairResponse: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:backend-invite-auth-b122-validpairresponse", "boundary:closed"), ("guard-broken:backend-invite-auth-b122-validpairresponse", "risk:unlockorcreateinboxkeysinglepass-boundary-broken")),
    "backend-invite-auth-b123-unlockorcreateinboxkeysinglepass": ("B123 frontend-state-guard boundary for unlockOrCreateInboxKeySinglePass: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:backend-invite-auth-b123-unlockorcreateinboxkeysinglepass", "boundary:closed"), ("guard-broken:backend-invite-auth-b123-unlockorcreateinboxkeysinglepass", "risk:unlockorcreateinboxkeysinglepass-boundary-broken")),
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
        action="commit the modeled Wave 137A backend-invite-auth boundary",
    )
