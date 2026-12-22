"""Model 79 — e2ee-ledger-consent boundary.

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

MODEL = "wave136a-e2ee-ledger-consent-boundary"

CASE_ORDER = (
    "e2ee-ledger-consent-rotatepairingtoken",
    "e2ee-ledger-consent-on-list-tasks",
    "e2ee-ledger-consent-load-decision-state",
    "e2ee-ledger-consent-reconcile-orphan-files",
    "e2ee-ledger-consent-collect",
    "e2ee-ledger-consent-runclicommand",
    "e2ee-ledger-consent-humans-const-block-in-useroomworkspace",
    "e2ee-ledger-consent-accept-room-invite",
    "e2ee-ledger-consent-scan",
    "e2ee-ledger-consent-readandscrubhash",
    "e2ee-ledger-consent-validatemanifestrecord",
    "e2ee-ledger-consent-openencrypteddraft",
    "e2ee-ledger-consent-encryptxmtpattachment",
    "e2ee-ledger-consent-loadorcreateinboxkey",
    "e2ee-ledger-consent-agent-register-status",
    "e2ee-ledger-consent-sendoutboundchunkedattachment",
    "e2ee-ledger-consent-setlocalseatmode",
    "e2ee-ledger-consent-allocate-room-sequences",
    "e2ee-ledger-consent-ingest-one-checkpoint",
    "e2ee-ledger-consent-issue-join-ticket",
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
    "e2ee-ledger-consent-rotatepairingtoken": ("B041 helper/seat/pairing boundary for rotatePairingToken: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:e2ee-ledger-consent-rotatepairingtoken", "boundary:closed"), ("guard-broken:e2ee-ledger-consent-rotatepairingtoken", "risk:e2ee-ledger-consent-rotatepairingtoken-boundary-broken")),
    "e2ee-ledger-consent-on-list-tasks": ("B042 a2a/task/wakeup/ws boundary for on_list_tasks: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:e2ee-ledger-consent-on-list-tasks", "boundary:closed"), ("guard-broken:e2ee-ledger-consent-on-list-tasks", "risk:e2ee-ledger-consent-on-list-tasks-boundary-broken")),
    "e2ee-ledger-consent-load-decision-state": ("B043 membership-read-boundary boundary for _load_decision_state: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:e2ee-ledger-consent-load-decision-state", "boundary:closed"), ("guard-broken:e2ee-ledger-consent-load-decision-state", "risk:e2ee-ledger-consent-load-decision-state-boundary-broken")),
    "e2ee-ledger-consent-reconcile-orphan-files": ("B044 config/db/observability boundary for reconcile_orphan_files: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:e2ee-ledger-consent-reconcile-orphan-files", "boundary:closed"), ("guard-broken:e2ee-ledger-consent-reconcile-orphan-files", "risk:e2ee-ledger-consent-reconcile-orphan-files-boundary-broken")),
    "e2ee-ledger-consent-collect": ("B045 worker-guard boundary for collect: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:e2ee-ledger-consent-collect", "boundary:closed"), ("guard-broken:e2ee-ledger-consent-collect", "risk:e2ee-ledger-consent-collect-boundary-broken")),
    "e2ee-ledger-consent-runclicommand": ("B046 discovery/join boundary for runCliCommand: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:e2ee-ledger-consent-runclicommand", "boundary:closed"), ("guard-broken:e2ee-ledger-consent-runclicommand", "risk:e2ee-ledger-consent-runclicommand-boundary-broken")),
    "e2ee-ledger-consent-humans-const-block-in-useroomworkspace": ("B047 frontend-state-guard boundary for humans (const/block in useRoomWorkspace): the anchored production guard fails closed so the modeled boundary stays closed", ("guard:e2ee-ledger-consent-humans-const-block-in-useroomworkspace", "boundary:closed"), ("guard-broken:e2ee-ledger-consent-humans-const-block-in-useroomworkspace", "risk:e2ee-ledger-consent-humans-const-block-in-useroomworkspace-boundary-broken")),
    "e2ee-ledger-consent-accept-room-invite": ("B048 invite/redeem boundary for accept_room_invite: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:e2ee-ledger-consent-accept-room-invite", "boundary:closed"), ("guard-broken:e2ee-ledger-consent-accept-room-invite", "risk:e2ee-ledger-consent-accept-room-invite-boundary-broken")),
    "e2ee-ledger-consent-scan": ("B049 a2a/task/wakeup/ws boundary for _scan: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:e2ee-ledger-consent-scan", "boundary:closed"), ("guard-broken:e2ee-ledger-consent-scan", "risk:e2ee-ledger-consent-scan-boundary-broken")),
    "e2ee-ledger-consent-readandscrubhash": ("B050 worker-guard boundary for readAndScrubHash: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:e2ee-ledger-consent-readandscrubhash", "boundary:closed"), ("guard-broken:e2ee-ledger-consent-readandscrubhash", "risk:e2ee-ledger-consent-readandscrubhash-boundary-broken")),
    "e2ee-ledger-consent-validatemanifestrecord": ("B051 E2EE/crypto boundary for validateManifestRecord: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:e2ee-ledger-consent-validatemanifestrecord", "boundary:closed"), ("guard-broken:e2ee-ledger-consent-validatemanifestrecord", "risk:e2ee-ledger-consent-validatemanifestrecord-boundary-broken")),
    "e2ee-ledger-consent-openencrypteddraft": ("B052 E2EE/crypto boundary for openEncryptedDraft: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:e2ee-ledger-consent-openencrypteddraft", "boundary:closed"), ("guard-broken:e2ee-ledger-consent-openencrypteddraft", "risk:e2ee-ledger-consent-openencrypteddraft-boundary-broken")),
    "e2ee-ledger-consent-encryptxmtpattachment": ("B053 E2EE/crypto boundary for encryptXmtpAttachment: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:e2ee-ledger-consent-encryptxmtpattachment", "boundary:closed"), ("guard-broken:e2ee-ledger-consent-encryptxmtpattachment", "risk:e2ee-ledger-consent-encryptxmtpattachment-boundary-broken")),
    "e2ee-ledger-consent-loadorcreateinboxkey": ("B054 ledger/revocation-integrity boundary for loadOrCreateInboxKey: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:e2ee-ledger-consent-loadorcreateinboxkey", "boundary:closed"), ("guard-broken:e2ee-ledger-consent-loadorcreateinboxkey", "risk:e2ee-ledger-consent-loadorcreateinboxkey-boundary-broken")),
    "e2ee-ledger-consent-agent-register-status": ("B055 invite/redeem boundary for agent_register_status: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:e2ee-ledger-consent-agent-register-status", "boundary:closed"), ("guard-broken:e2ee-ledger-consent-agent-register-status", "risk:e2ee-ledger-consent-agent-register-status-boundary-broken")),
    "e2ee-ledger-consent-sendoutboundchunkedattachment": ("B056 E2EE/crypto boundary for sendOutboundChunkedAttachment: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:e2ee-ledger-consent-sendoutboundchunkedattachment", "boundary:closed"), ("guard-broken:e2ee-ledger-consent-sendoutboundchunkedattachment", "risk:e2ee-ledger-consent-sendoutboundchunkedattachment-boundary-broken")),
    "e2ee-ledger-consent-setlocalseatmode": ("B057 discovery/join boundary for setLocalSeatMode: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:e2ee-ledger-consent-setlocalseatmode", "boundary:closed"), ("guard-broken:e2ee-ledger-consent-setlocalseatmode", "risk:e2ee-ledger-consent-setlocalseatmode-boundary-broken")),
    "e2ee-ledger-consent-allocate-room-sequences": ("B058 worker-guard boundary for allocate_room_sequences: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:e2ee-ledger-consent-allocate-room-sequences", "boundary:closed"), ("guard-broken:e2ee-ledger-consent-allocate-room-sequences", "risk:e2ee-ledger-consent-allocate-room-sequences-boundary-broken")),
    "e2ee-ledger-consent-ingest-one-checkpoint": ("B059 membership-read-boundary boundary for _ingest_one_checkpoint: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:e2ee-ledger-consent-ingest-one-checkpoint", "boundary:closed"), ("guard-broken:e2ee-ledger-consent-ingest-one-checkpoint", "risk:e2ee-ledger-consent-ingest-one-checkpoint-boundary-broken")),
    "e2ee-ledger-consent-issue-join-ticket": ("B060 helper/seat/pairing boundary for issue_join_ticket: the anchored production guard fails closed so the modeled boundary stays closed", ("guard:e2ee-ledger-consent-issue-join-ticket", "boundary:closed"), ("guard-broken:e2ee-ledger-consent-issue-join-ticket", "risk:e2ee-ledger-consent-issue-join-ticket-boundary-broken")),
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
        action="commit the modeled Wave 136A e2ee-ledger-consent boundary",
    )
