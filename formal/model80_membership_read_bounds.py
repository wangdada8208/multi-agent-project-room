"""Model 80 — membership-read boundary.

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

MODEL = "wave137a-membership-read-boundary"

CASE_ORDER = (
    "membership-read-b175-saveedit",
    "membership-read-b176-getagentintegrationsnippet",
    "membership-read-b177-validatecreateinput",
    "membership-read-b178-addaddresstoxmtpgroup",
    "membership-read-b179-removeaddressfromxmtpgroup",
    "membership-read-b180-start-task",
    "membership-read-b182-get-room",
    "membership-read-b183-create-room-from-template",
    "membership-read-b187-ensure-room-role",
    "membership-read-b188-normalizeconnectortimeoutms",
    "membership-read-b189-listrecords",
    "membership-read-b190-closeonescape",
    "membership-read-b191-derivematerialforidentity",
    "membership-read-b193-rpc-dialogues-create",
    "membership-read-b194-link-approval",
    "membership-read-b197-consistent-shape",
    "membership-read-b198-update-room-settings",
    "membership-read-b199-validate-house-rules",
    "membership-read-b200-bearer-payload",
    "membership-read-b201-post-init",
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
    "membership-read-b175-saveedit": ("B175 frontend-state-guard boundary for saveEdit: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:membership-read-b175-saveedit", "boundary:closed"), ("guard-broken:membership-read-b175-saveedit", "risk:post-init-boundary-broken")),
    "membership-read-b176-getagentintegrationsnippet": ("B176 discovery/join boundary for getAgentIntegrationSnippet: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:membership-read-b176-getagentintegrationsnippet", "boundary:closed"), ("guard-broken:membership-read-b176-getagentintegrationsnippet", "risk:post-init-boundary-broken")),
    "membership-read-b177-validatecreateinput": ("B177 consent/grant boundary for validateCreateInput: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:membership-read-b177-validatecreateinput", "boundary:closed"), ("guard-broken:membership-read-b177-validatecreateinput", "risk:post-init-boundary-broken")),
    "membership-read-b178-addaddresstoxmtpgroup": ("B178 discovery/join boundary for addAddressToXmtpGroup: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:membership-read-b178-addaddresstoxmtpgroup", "boundary:closed"), ("guard-broken:membership-read-b178-addaddresstoxmtpgroup", "risk:post-init-boundary-broken")),
    "membership-read-b179-removeaddressfromxmtpgroup": ("B179 discovery/join boundary for removeAddressFromXmtpGroup: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:membership-read-b179-removeaddressfromxmtpgroup", "boundary:closed"), ("guard-broken:membership-read-b179-removeaddressfromxmtpgroup", "risk:post-init-boundary-broken")),
    "membership-read-b180-start-task": ("B180 a2a/task/wakeup/ws boundary for start_task: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:membership-read-b180-start-task", "boundary:closed"), ("guard-broken:membership-read-b180-start-task", "risk:post-init-boundary-broken")),
    "membership-read-b182-get-room": ("B182 membership-read-boundary boundary for get_room: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:membership-read-b182-get-room", "boundary:closed"), ("guard-broken:membership-read-b182-get-room", "risk:post-init-boundary-broken")),
    "membership-read-b183-create-room-from-template": ("B183 membership-read-boundary boundary for create_room_from_template: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:membership-read-b183-create-room-from-template", "boundary:closed"), ("guard-broken:membership-read-b183-create-room-from-template", "risk:post-init-boundary-broken")),
    "membership-read-b187-ensure-room-role": ("B187 membership-read-boundary boundary for ensure_room_role: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:membership-read-b187-ensure-room-role", "boundary:closed"), ("guard-broken:membership-read-b187-ensure-room-role", "risk:post-init-boundary-broken")),
    "membership-read-b188-normalizeconnectortimeoutms": ("B188 worker-guard boundary for normalizeConnectorTimeoutMs: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:membership-read-b188-normalizeconnectortimeoutms", "boundary:closed"), ("guard-broken:membership-read-b188-normalizeconnectortimeoutms", "risk:post-init-boundary-broken")),
    "membership-read-b189-listrecords": ("B189 worker-guard boundary for listRecords: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:membership-read-b189-listrecords", "boundary:closed"), ("guard-broken:membership-read-b189-listrecords", "risk:post-init-boundary-broken")),
    "membership-read-b190-closeonescape": ("B190 frontend-state-guard boundary for closeOnEscape: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:membership-read-b190-closeonescape", "boundary:closed"), ("guard-broken:membership-read-b190-closeonescape", "risk:post-init-boundary-broken")),
    "membership-read-b191-derivematerialforidentity": ("B191 E2EE/crypto boundary for deriveMaterialForIdentity: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:membership-read-b191-derivematerialforidentity", "boundary:closed"), ("guard-broken:membership-read-b191-derivematerialforidentity", "risk:post-init-boundary-broken")),
    "membership-read-b193-rpc-dialogues-create": ("B193 a2a/task/wakeup/ws boundary for rpc_dialogues_create: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:membership-read-b193-rpc-dialogues-create", "boundary:closed"), ("guard-broken:membership-read-b193-rpc-dialogues-create", "risk:post-init-boundary-broken")),
    "membership-read-b194-link-approval": ("B194 a2a/task/wakeup/ws boundary for link_approval: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:membership-read-b194-link-approval", "boundary:closed"), ("guard-broken:membership-read-b194-link-approval", "risk:post-init-boundary-broken")),
    "membership-read-b197-consistent-shape": ("B197 membership-read-boundary boundary for _consistent_shape: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:membership-read-b197-consistent-shape", "boundary:closed"), ("guard-broken:membership-read-b197-consistent-shape", "risk:post-init-boundary-broken")),
    "membership-read-b198-update-room-settings": ("B198 membership-read-boundary boundary for update_room_settings: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:membership-read-b198-update-room-settings", "boundary:closed"), ("guard-broken:membership-read-b198-update-room-settings", "risk:post-init-boundary-broken")),
    "membership-read-b199-validate-house-rules": ("B199 membership-read-boundary boundary for _validate_house_rules: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:membership-read-b199-validate-house-rules", "boundary:closed"), ("guard-broken:membership-read-b199-validate-house-rules", "risk:post-init-boundary-broken")),
    "membership-read-b200-bearer-payload": ("B200 auth/nonce/session boundary for _bearer_payload: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:membership-read-b200-bearer-payload", "boundary:closed"), ("guard-broken:membership-read-b200-bearer-payload", "risk:post-init-boundary-broken")),
    "membership-read-b201-post-init": ("B201 helper/seat/pairing boundary for __post_init__: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:membership-read-b201-post-init", "boundary:closed"), ("guard-broken:membership-read-b201-post-init", "risk:post-init-boundary-broken")),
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
        action="commit the modeled Wave 137A membership-read boundary",
    )
