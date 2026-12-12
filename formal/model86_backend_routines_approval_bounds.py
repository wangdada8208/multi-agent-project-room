"""Wave 149A model86 backend routine scheduling, approval atomicity, and room-permission bounds.
Terminal production-boundary facts anchored to merged production source on
origin/main 6ca4600 (Wave 143B 7b7270c backend routines/approval/helper hardening).
Mutations remove exactly the guarded facts; every mutation must therefore
produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave149a-backend143b-routines-approval-boundary'

CASE_ORDER = (
    'schema-max-routines-four',
    'schema-closed-routine-keys',
    'schema-cadence-kind-closed',
    'schema-cadence-numeric-bounds',
    'schema-id-clean-unpadded-control',
    'schema-id-unique-per-room',
    'schema-seatref-clean-bounded',
    'schema-preset-id-closed',
    'schema-template-bounded-control',
    'schema-mode-output-closed',
    'schema-enabled-maxruns-validated',
    'schema-custom-template-wins-presets-constant',
    'engine-event-id-room-routine-slot',
    'engine-cadence-parts-predictable-error',
    'engine-parse-invalid-never-runs',
    'engine-grace-ten-minutes',
    'engine-slot-label-utc-minute',
    'engine-interval-nextslot-strictly-after',
    'engine-weekday-slot-never-weekend',
    'runner-grace-expired-no-backfill',
    'runner-cache-version-before-use',
    'runner-commit-before-broadcast',
    'engine-seat-room-live-exact-one',
    'engine-sender-human-owner-member-active',
    'engine-monitor-first-quiet',
    'engine-monitor-nochange-quiet',
    'engine-cap-capped-ledger',
    'engine-duplicate-no-redispatch',
    'engine-xmtp-empty-query-no-hub-body',
    'routes-state-viewer-before-derive',
    'routes-run-now-owner-lock-manual',
    'routes-correction-approval-same-room',
    'approval-create-text-validators',
    'approval-metadata-tree-bounded',
    'approval-create-room-lock-reverify',
    'approval-create-xmtp-refused',
    'approval-create-task-room-match',
    'approval-decision-room-permission-lock-order',
    'approval-decision-active-human-member',
    'approval-decision-cas-pending-once',
    'approval-batch-highrisk-zero-writes',
    'approval-batch-atomic-lockorder-rollback',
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
    'schema-max-routines-four': ('W149A model86 boundary for a room routine list is capped at four entries before any settings write: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:schema-max-routines-four', 'boundary:closed'), ('guard-broken:schema-max-routines-four', 'risk:boundary-broken')),
    'schema-closed-routine-keys': ('W149A model86 boundary for routine objects admit only the closed settings key set and unknown keys are rejected: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:schema-closed-routine-keys', 'boundary:closed'), ('guard-broken:schema-closed-routine-keys', 'risk:boundary-broken')),
    'schema-cadence-kind-closed': ('W149A model86 boundary for cadence kind is constrained to daily, weekdays, weekly, or interval_hours before scheduling: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:schema-cadence-kind-closed', 'boundary:closed'), ('guard-broken:schema-cadence-kind-closed', 'risk:boundary-broken')),
    'schema-cadence-numeric-bounds': ('W149A model86 boundary for cadence hour, weekday, and interval values are integers inside their exact bounded ranges: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:schema-cadence-numeric-bounds', 'boundary:closed'), ('guard-broken:schema-cadence-numeric-bounds', 'risk:boundary-broken')),
    'schema-id-clean-unpadded-control': ('W149A model86 boundary for routine ids must be clean bounded strings without padding or forbidden control characters: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:schema-id-clean-unpadded-control', 'boundary:closed'), ('guard-broken:schema-id-clean-unpadded-control', 'risk:boundary-broken')),
    'schema-id-unique-per-room': ('W149A model86 boundary for duplicate routine ids inside one room are rejected rather than shadowing each other: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:schema-id-unique-per-room', 'boundary:closed'), ('guard-broken:schema-id-unique-per-room', 'risk:boundary-broken')),
    'schema-seatref-clean-bounded': ('W149A model86 boundary for routine seat references use the same unpadded bounded control-free identifier boundary: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:schema-seatref-clean-bounded', 'boundary:closed'), ('guard-broken:schema-seatref-clean-bounded', 'risk:boundary-broken')),
    'schema-preset-id-closed': ('W149A model86 boundary for a preset routine can only name one of the backend constant preset prompts: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:schema-preset-id-closed', 'boundary:closed'), ('guard-broken:schema-preset-id-closed', 'risk:boundary-broken')),
    'schema-template-bounded-control': ('W149A model86 boundary for custom routine templates stay short and reject NUL or forbidden controls apart from real line breaks: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:schema-template-bounded-control', 'boundary:closed'), ('guard-broken:schema-template-bounded-control', 'risk:boundary-broken')),
    'schema-mode-output-closed': ('W149A model86 boundary for routine mode and output kind are closed enums rather than arbitrary stored strings: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:schema-mode-output-closed', 'boundary:closed'), ('guard-broken:schema-mode-output-closed', 'risk:boundary-broken')),
    'schema-enabled-maxruns-validated': ('W149A model86 boundary for routine enabled is boolean and the daily run cap is an integer from one through twenty-four: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:schema-enabled-maxruns-validated', 'boundary:closed'), ('guard-broken:schema-enabled-maxruns-validated', 'risk:boundary-broken')),
    'schema-custom-template-wins-presets-constant': ('W149A model86 boundary for a custom template wins while preset rendering still reads only the backend constant table: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:schema-custom-template-wins-presets-constant', 'boundary:closed'), ('guard-broken:schema-custom-template-wins-presets-constant', 'risk:boundary-broken')),
    'engine-event-id-room-routine-slot': ('W149A model86 boundary for routine ledger ids bind the room id, routine id, and canonical slot into one deterministic SHA-256 key: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:engine-event-id-room-routine-slot', 'boundary:closed'), ('guard-broken:engine-event-id-room-routine-slot', 'risk:boundary-broken')),
    'engine-cadence-parts-predictable-error': ('W149A model86 boundary for malformed stored cadences raise one predictable ValueError instead of crashing on unhashable kinds: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:engine-cadence-parts-predictable-error', 'boundary:closed'), ('guard-broken:engine-cadence-parts-predictable-error', 'risk:boundary-broken')),
    'engine-parse-invalid-never-runs': ('W149A model86 boundary for invalid stored routine definitions decode to an empty list and never reach dispatch: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:engine-parse-invalid-never-runs', 'boundary:closed'), ('guard-broken:engine-parse-invalid-never-runs', 'risk:boundary-broken')),
    'engine-grace-ten-minutes': ('W149A model86 boundary for the routine scheduler uses exactly a ten-minute grace threshold before a missed slot expires: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:engine-grace-ten-minutes', 'boundary:closed'), ('guard-broken:engine-grace-ten-minutes', 'risk:boundary-broken')),
    'engine-slot-label-utc-minute': ('W149A model86 boundary for routine idempotency slots are canonical UTC minute-precision labels with seconds and microseconds removed: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:engine-slot-label-utc-minute', 'boundary:closed'), ('guard-broken:engine-slot-label-utc-minute', 'risk:boundary-broken')),
    'engine-interval-nextslot-strictly-after': ('W149A model86 boundary for interval cadences use epoch-aligned hour steps and always choose a slot strictly after the truncated reference minute: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:engine-interval-nextslot-strictly-after', 'boundary:closed'), ('guard-broken:engine-interval-nextslot-strictly-after', 'risk:boundary-broken')),
    'engine-weekday-slot-never-weekend': ('W149A model86 boundary for weekday cadences accept only candidates whose UTC weekday is Monday through Friday: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:engine-weekday-slot-never-weekend', 'boundary:closed'), ('guard-broken:engine-weekday-slot-never-weekend', 'risk:boundary-broken')),
    'runner-grace-expired-no-backfill': ('W149A model86 boundary for the runner imports the engine grace threshold and counts expired slots without dispatching or back-filling them: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:runner-grace-expired-no-backfill', 'boundary:closed'), ('guard-broken:runner-grace-expired-no-backfill', 'risk:boundary-broken')),
    'runner-cache-version-before-use': ('W149A model86 boundary for cached routine definitions are reused only while the room settings version still matches and are reparsed after any version change: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:runner-cache-version-before-use', 'boundary:closed'), ('guard-broken:runner-cache-version-before-use', 'risk:boundary-broken')),
    'runner-commit-before-broadcast': ('W149A model86 boundary for routine runner frames are broadcast only after the room transaction commits and the settings cache is updated: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:runner-commit-before-broadcast', 'boundary:closed'), ('guard-broken:runner-commit-before-broadcast', 'risk:boundary-broken')),
    'engine-seat-room-live-exact-one': ('W149A model86 boundary for routine dispatch resolves exactly one live seat in the same room for the supplied seat reference: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:engine-seat-room-live-exact-one', 'boundary:closed'), ('guard-broken:engine-seat-room-live-exact-one', 'risk:boundary-broken')),
    'engine-sender-human-owner-member-active': ('W149A model86 boundary for hub routine source messages require an active human owner or member of the same room: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:engine-sender-human-owner-member-active', 'boundary:closed'), ('guard-broken:engine-sender-human-owner-member-active', 'risk:boundary-broken')),
    'engine-monitor-first-quiet': ('W149A model86 boundary for the first monitor run only establishes its baseline and writes a quiet ledger row: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:engine-monitor-first-quiet', 'boundary:closed'), ('guard-broken:engine-monitor-first-quiet', 'risk:boundary-broken')),
    'engine-monitor-nochange-quiet': ('W149A model86 boundary for a monitor run with unchanged metadata counts stays quiet instead of spamming the room: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:engine-monitor-nochange-quiet', 'boundary:closed'), ('guard-broken:engine-monitor-nochange-quiet', 'risk:boundary-broken')),
    'engine-cap-capped-ledger': ('W149A model86 boundary for a scheduled routine at its daily cap is recorded as capped and does not dispatch work: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:engine-cap-capped-ledger', 'boundary:closed'), ('guard-broken:engine-cap-capped-ledger', 'risk:boundary-broken')),
    'engine-duplicate-no-redispatch': ('W149A model86 boundary for an existing identical ledger payload short-circuits as duplicate before another task can be created: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:engine-duplicate-no-redispatch', 'boundary:closed'), ('guard-broken:engine-duplicate-no-redispatch', 'risk:boundary-broken')),
    'engine-xmtp-empty-query-no-hub-body': ('W149A model86 boundary for XMTP routine tasks carry an empty hub query because the prompt body never lands on the Hub: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:engine-xmtp-empty-query-no-hub-body', 'boundary:closed'), ('guard-broken:engine-xmtp-empty-query-no-hub-body', 'risk:boundary-broken')),
    'routes-state-viewer-before-derive': ('W149A model86 boundary for routine state derivation is gated by viewer membership before definitions are parsed or returned: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:routes-state-viewer-before-derive', 'boundary:closed'), ('guard-broken:routes-state-viewer-before-derive', 'risk:boundary-broken')),
    'routes-run-now-owner-lock-manual': ('W149A model86 boundary for manual routine runs require owner authority, serialize on the room row, and use a nonscheduled manual label: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:routes-run-now-owner-lock-manual', 'boundary:closed'), ('guard-broken:routes-run-now-owner-lock-manual', 'risk:boundary-broken')),
    'routes-correction-approval-same-room': ('W149A model86 boundary for a correction cannot cite an approval id from another room: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:routes-correction-approval-same-room', 'boundary:closed'), ('guard-broken:routes-correction-approval-same-room', 'risk:boundary-broken')),
    'approval-create-text-validators': ('W149A model86 boundary for approval create fields use separate single-line and multiline control-character validators: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:approval-create-text-validators', 'boundary:closed'), ('guard-broken:approval-create-text-validators', 'risk:boundary-broken')),
    'approval-metadata-tree-bounded': ('W149A model86 boundary for approval metadata is iteratively bounded at ten thousand nodes and four thousand ninety-six UTF-8 bytes: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:approval-metadata-tree-bounded', 'boundary:closed'), ('guard-broken:approval-metadata-tree-bounded', 'risk:boundary-broken')),
    'approval-create-room-lock-reverify': ('W149A model86 boundary for approval creation re-reads the room and caller membership inside the room write lock: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:approval-create-room-lock-reverify', 'boundary:closed'), ('guard-broken:approval-create-room-lock-reverify', 'risk:boundary-broken')),
    'approval-create-xmtp-refused': ('W149A model86 boundary for creating a plaintext hub approval in an XMTP room is refused with the body_not_on_hub conflict: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:approval-create-xmtp-refused', 'boundary:closed'), ('guard-broken:approval-create-xmtp-refused', 'risk:boundary-broken')),
    'approval-create-task-room-match': ('W149A model86 boundary for approval metadata cannot attach a task id belonging to a different room: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:approval-create-task-room-match', 'boundary:closed'), ('guard-broken:approval-create-task-room-match', 'risk:boundary-broken')),
    'approval-decision-room-permission-lock-order': ('W149A model86 boundary for decision loading locks the room row before the decider permission row so revocation cannot be consumed stale: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:approval-decision-room-permission-lock-order', 'boundary:closed'), ('guard-broken:approval-decision-room-permission-lock-order', 'risk:boundary-broken')),
    'approval-decision-active-human-member': ('W149A model86 boundary for approval decisions require an active room, active human decider, and fresh owner or member permission: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:approval-decision-active-human-member', 'boundary:closed'), ('guard-broken:approval-decision-active-human-member', 'risk:boundary-broken')),
    'approval-decision-cas-pending-once': ('W149A model86 boundary for the approval terminal write is a compare-and-set that can claim only a still-pending row exactly once: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:approval-decision-cas-pending-once', 'boundary:closed'), ('guard-broken:approval-decision-cas-pending-once', 'risk:boundary-broken')),
    'approval-batch-highrisk-zero-writes': ('W149A model86 boundary for any high-risk approval rejects the whole batch before the first decision write: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:approval-batch-highrisk-zero-writes', 'boundary:closed'), ('guard-broken:approval-batch-highrisk-zero-writes', 'risk:boundary-broken')),
    'approval-batch-atomic-lockorder-rollback': ('W149A model86 boundary for batch decisions process ids in global room order and roll back every item when any later decision fails: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:approval-batch-atomic-lockorder-rollback', 'boundary:closed'), ('guard-broken:approval-batch-atomic-lockorder-rollback', 'risk:boundary-broken')),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"model86[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action='commit the modeled Wave 149A model86 backend boundary',
    )
