"""Model 79 — frontend-discovery boundary.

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

MODEL = "wave136a-frontend-discovery-state-boundary"

CASE_ORDER = (
    "frontend-discovery-useroomdata",
    "frontend-discovery-result",
    "frontend-discovery-parsedetectedassistants",
    "frontend-discovery-register",
    "frontend-discovery-entryparts",
    "frontend-discovery-loadgoogleaccesstoken",
    "frontend-discovery-ownerfetch",
    "frontend-discovery-body",
    "frontend-discovery-homepath",
    "frontend-discovery-readgooglecredentials",
    "frontend-discovery-list",
    "frontend-discovery-evaluatenotificationpayloads",
    "frontend-discovery-parseglobalapprovalredemption",
    "frontend-discovery-loginwithgoogle",
    "frontend-discovery-handle-chat",
    "frontend-discovery-useroomworkspace",
    "frontend-discovery-room-bootstrap",
    "frontend-discovery-buildrawmessage",
    "frontend-discovery-decryptstoredchunkedxmtpattachment",
    "frontend-discovery-isoverflowmarker",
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
    "frontend-discovery-useroomdata": ("B001 frontend-state-guard boundary for useRoomData: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:frontend-discovery-useroomdata", "boundary:closed"), ("guard-broken:frontend-discovery-useroomdata", "risk:frontend-discovery-useroomdata-boundary-broken")),
    "frontend-discovery-result": ("B002 frontend-state-guard boundary for result: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:frontend-discovery-result", "boundary:closed"), ("guard-broken:frontend-discovery-result", "risk:frontend-discovery-result-boundary-broken")),
    "frontend-discovery-parsedetectedassistants": ("B003 discovery/join boundary for parseDetectedAssistants: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:frontend-discovery-parsedetectedassistants", "boundary:closed"), ("guard-broken:frontend-discovery-parsedetectedassistants", "risk:frontend-discovery-parsedetectedassistants-boundary-broken")),
    "frontend-discovery-register": ("B004 a2a/task/wakeup/ws boundary for register: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:frontend-discovery-register", "boundary:closed"), ("guard-broken:frontend-discovery-register", "risk:frontend-discovery-register-boundary-broken")),
    "frontend-discovery-entryparts": ("B005 discovery/join boundary for entryParts: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:frontend-discovery-entryparts", "boundary:closed"), ("guard-broken:frontend-discovery-entryparts", "risk:frontend-discovery-entryparts-boundary-broken")),
    "frontend-discovery-loadgoogleaccesstoken": ("B006 worker-guard boundary for loadGoogleAccessToken: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:frontend-discovery-loadgoogleaccesstoken", "boundary:closed"), ("guard-broken:frontend-discovery-loadgoogleaccesstoken", "risk:frontend-discovery-loadgoogleaccesstoken-boundary-broken")),
    "frontend-discovery-ownerfetch": ("B007 consent/grant boundary for ownerFetch: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:frontend-discovery-ownerfetch", "boundary:closed"), ("guard-broken:frontend-discovery-ownerfetch", "risk:frontend-discovery-ownerfetch-boundary-broken")),
    "frontend-discovery-body": ("B008 consent/grant boundary for body: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:frontend-discovery-body", "boundary:closed"), ("guard-broken:frontend-discovery-body", "risk:frontend-discovery-body-boundary-broken")),
    "frontend-discovery-homepath": ("B009 worker-guard boundary for homePath: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:frontend-discovery-homepath", "boundary:closed"), ("guard-broken:frontend-discovery-homepath", "risk:frontend-discovery-homepath-boundary-broken")),
    "frontend-discovery-readgooglecredentials": ("B010 worker-guard boundary for readGoogleCredentials: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:frontend-discovery-readgooglecredentials", "boundary:closed"), ("guard-broken:frontend-discovery-readgooglecredentials", "risk:frontend-discovery-readgooglecredentials-boundary-broken")),
    "frontend-discovery-list": ("B011 frontend-state-guard boundary for list: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:frontend-discovery-list", "boundary:closed"), ("guard-broken:frontend-discovery-list", "risk:frontend-discovery-list-boundary-broken")),
    "frontend-discovery-evaluatenotificationpayloads": ("B012 frontend-state-guard boundary for evaluateNotificationPayloads: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:frontend-discovery-evaluatenotificationpayloads", "boundary:closed"), ("guard-broken:frontend-discovery-evaluatenotificationpayloads", "risk:frontend-discovery-evaluatenotificationpayloads-boundary-broken")),
    "frontend-discovery-parseglobalapprovalredemption": ("B013 frontend-state-guard boundary for parseGlobalApprovalRedemption: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:frontend-discovery-parseglobalapprovalredemption", "boundary:closed"), ("guard-broken:frontend-discovery-parseglobalapprovalredemption", "risk:frontend-discovery-parseglobalapprovalredemption-boundary-broken")),
    "frontend-discovery-loginwithgoogle": ("B014 frontend-state-guard boundary for loginWithGoogle: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:frontend-discovery-loginwithgoogle", "boundary:closed"), ("guard-broken:frontend-discovery-loginwithgoogle", "risk:frontend-discovery-loginwithgoogle-boundary-broken")),
    "frontend-discovery-handle-chat": ("B015 a2a/task/wakeup/ws boundary for handle_chat: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:frontend-discovery-handle-chat", "boundary:closed"), ("guard-broken:frontend-discovery-handle-chat", "risk:frontend-discovery-handle-chat-boundary-broken")),
    "frontend-discovery-useroomworkspace": ("B016 frontend-state-guard boundary for useRoomWorkspace: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:frontend-discovery-useroomworkspace", "boundary:closed"), ("guard-broken:frontend-discovery-useroomworkspace", "risk:frontend-discovery-useroomworkspace-boundary-broken")),
    "frontend-discovery-room-bootstrap": ("B017 membership-read-boundary boundary for room_bootstrap: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:frontend-discovery-room-bootstrap", "boundary:closed"), ("guard-broken:frontend-discovery-room-bootstrap", "risk:frontend-discovery-room-bootstrap-boundary-broken")),
    "frontend-discovery-buildrawmessage": ("B018 worker-guard boundary for buildRawMessage: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:frontend-discovery-buildrawmessage", "boundary:closed"), ("guard-broken:frontend-discovery-buildrawmessage", "risk:frontend-discovery-buildrawmessage-boundary-broken")),
    "frontend-discovery-decryptstoredchunkedxmtpattachment": ("B019 E2EE/crypto boundary for decryptStoredChunkedXmtpAttachment: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:frontend-discovery-decryptstoredchunkedxmtpattachment", "boundary:closed"), ("guard-broken:frontend-discovery-decryptstoredchunkedxmtpattachment", "risk:frontend-discovery-decryptstoredchunkedxmtpattachment-boundary-broken")),
    "frontend-discovery-isoverflowmarker": ("B020 ledger/revocation-integrity boundary for isOverflowMarker: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:frontend-discovery-isoverflowmarker", "boundary:closed"), ("guard-broken:frontend-discovery-isoverflowmarker", "risk:frontend-discovery-isoverflowmarker-boundary-broken")),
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
        action="commit the modeled Wave 136A frontend-discovery boundary",
    )
