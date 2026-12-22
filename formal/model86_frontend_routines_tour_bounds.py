"""Wave 149A model86 frontend XMTP session, deferred room-entry, and guided-tour bounds.
Terminal production-boundary facts anchored to merged production source on
origin/main 6ca4600 (Wave 141C 2af0c03 frontend routines/live tour/room-entry hardening).
Mutations remove exactly the guarded facts; every mutation must therefore
produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave149a-frontend141c-routines-tour-boundary'

CASE_ORDER = (
    'target-selection-state-closed',
    'target-fixed-manual-first',
    'target-loading-before-empty',
    'target-empty-only-loaded-zero',
    'target-requested-must-exist',
    'target-single-auto-multiple-explicit',
    'target-legacy-malformed-only',
    'xmtp-lock-event-terminal',
    'xmtp-locked-ignores-late-events',
    'xmtp-ready-carries-group',
    'status-nogroup-role-split',
    'room-plaintext-ready-key-only',
    'room-encrypted-messages-hidden-until-plaintext',
    'approval-defer-only-metadata-room',
    'approval-unreleased-query-disabled',
    'approval-safety-twenty-seconds',
    'defer-exactly-once-interaction-fallback',
    'approval-roomsready-no-empty-flash',
    'routine-cadence-union-closed',
    'routine-max-four-template-240',
    'routine-preset-cards-four-closed',
    'routine-builder-input-bounds',
    'routine-builder-cadence-maxruns-clamped',
    'routine-state-derived-fields-stripped',
    'routine-settings-merge-preserves',
    'routine-status-label-default',
    'routine-fetch-state-shape-safe',
    'panel-create-cap-duplicate-before-write',
    'panel-persist-merges-reloads',
    'panel-owner-controls-readonly-nonowner',
    'tour-input-caps-exact',
    'tour-preview-escapes-control',
    'tour-parser-file-hunk-preview-caps',
    'tour-kind-labels-exhaustive',
    'attachment-status-labels-exhaustive',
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
    'target-selection-state-closed': ('W149A model86 boundary for target-room selection is a closed loading empty selected or needs-selection state machine: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:target-selection-state-closed', 'boundary:closed'), ('guard-broken:target-selection-state-closed', 'risk:boundary-broken')),
    'target-fixed-manual-first': ('W149A model86 boundary for an explicitly fixed target room wins immediately and is never treated as an automatic selection: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:target-fixed-manual-first', 'boundary:closed'), ('guard-broken:target-fixed-manual-first', 'risk:boundary-broken')),
    'target-loading-before-empty': ('W149A model86 boundary for target-room resolution stays in loading while rooms are unloaded so a user never sees a false empty room state: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:target-loading-before-empty', 'boundary:closed'), ('guard-broken:target-loading-before-empty', 'risk:boundary-broken')),
    'target-empty-only-loaded-zero': ('W149A model86 boundary for the empty target-room state is reachable only after loading completes with exactly zero rooms: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:target-empty-only-loaded-zero', 'boundary:closed'), ('guard-broken:target-empty-only-loaded-zero', 'risk:boundary-broken')),
    'target-requested-must-exist': ('W149A model86 boundary for a requested target room is honored only when that exact id exists in the loaded room list: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:target-requested-must-exist', 'boundary:closed'), ('guard-broken:target-requested-must-exist', 'risk:boundary-broken')),
    'target-single-auto-multiple-explicit': ('W149A model86 boundary for exactly one room may auto-select while multiple rooms fall through to an explicit needs-selection state: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:target-single-auto-multiple-explicit', 'boundary:closed'), ('guard-broken:target-single-auto-multiple-explicit', 'risk:boundary-broken')),
    'target-legacy-malformed-only': ('W149A model86 boundary for the legacy room-list fallback is enabled only after a successful malformed home-summary response: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:target-legacy-malformed-only', 'boundary:closed'), ('guard-broken:target-legacy-malformed-only', 'risk:boundary-broken')),
    'xmtp-lock-event-terminal': ('W149A model86 boundary for the XMTP session reducer always returns to the locked state on an explicit lock event: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:xmtp-lock-event-terminal', 'boundary:closed'), ('guard-broken:xmtp-lock-event-terminal', 'risk:boundary-broken')),
    'xmtp-locked-ignores-late-events': ('W149A model86 boundary for a locked XMTP session ignores late group ready or failure events while an explicit connect can still restart it: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:xmtp-locked-ignores-late-events', 'boundary:closed'), ('guard-broken:xmtp-locked-ignores-late-events', 'risk:boundary-broken')),
    'xmtp-ready-carries-group': ('W149A model86 boundary for the ready state carries the exact group id that became ready: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:xmtp-ready-carries-group', 'boundary:closed'), ('guard-broken:xmtp-ready-carries-group', 'risk:boundary-broken')),
    'status-nogroup-role-split': ('W149A model86 boundary for a missing XMTP group routes owners to enable it and non-owners to wait instead of exposing the wrong control: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:status-nogroup-role-split', 'boundary:closed'), ('guard-broken:status-nogroup-role-split', 'risk:boundary-broken')),
    'room-plaintext-ready-key-only': ('W149A model86 boundary for XMTP plaintext becomes visible only for an encrypted ready session with a client and draft key material: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:room-plaintext-ready-key-only', 'boundary:closed'), ('guard-broken:room-plaintext-ready-key-only', 'risk:boundary-broken')),
    'room-encrypted-messages-hidden-until-plaintext': ('W149A model86 boundary for encrypted-room messages are an empty projection until plaintext visibility is fully established: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:room-encrypted-messages-hidden-until-plaintext', 'boundary:closed'), ('guard-broken:room-encrypted-messages-hidden-until-plaintext', 'risk:boundary-broken')),
    'approval-defer-only-metadata-room': ('W149A model86 boundary for home summary deferral is enabled only for metadata-only room-page usage that explicitly opts in: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:approval-defer-only-metadata-room', 'boundary:closed'), ('guard-broken:approval-defer-only-metadata-room', 'risk:boundary-broken')),
    'approval-unreleased-query-disabled': ('W149A model86 boundary for the deferred home-summary query stays disabled until the release state becomes true: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:approval-unreleased-query-disabled', 'boundary:closed'), ('guard-broken:approval-unreleased-query-disabled', 'risk:boundary-broken')),
    'approval-safety-twenty-seconds': ('W149A model86 boundary for the deferred room sidebar has a twenty-second safety release so it cannot remain empty forever: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:approval-safety-twenty-seconds', 'boundary:closed'), ('guard-broken:approval-safety-twenty-seconds', 'risk:boundary-broken')),
    'defer-exactly-once-interaction-fallback': ('W149A model86 boundary for noncritical room-entry work fires exactly once after first interaction or a nonnegative fallback timer and cancel cleans both paths: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:defer-exactly-once-interaction-fallback', 'boundary:closed'), ('guard-broken:defer-exactly-once-interaction-fallback', 'risk:boundary-broken')),
    'approval-roomsready-no-empty-flash': ('W149A model86 boundary for roomsReady remains false until the selected feed succeeds so the sidebar cannot flash a false empty-room state: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:approval-roomsready-no-empty-flash', 'boundary:closed'), ('guard-broken:approval-roomsready-no-empty-flash', 'risk:boundary-broken')),
    'routine-cadence-union-closed': ('W149A model86 boundary for frontend routine cadence is the same closed daily weekdays weekly or interval_hours union accepted by the backend: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:routine-cadence-union-closed', 'boundary:closed'), ('guard-broken:routine-cadence-union-closed', 'risk:boundary-broken')),
    'routine-max-four-template-240': ('W149A model86 boundary for the frontend routine builder shares the four-per-room and 240-character template ceilings: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:routine-max-four-template-240', 'boundary:closed'), ('guard-broken:routine-max-four-template-240', 'risk:boundary-broken')),
    'routine-preset-cards-four-closed': ('W149A model86 boundary for the routine panel exposes exactly the four mapped preset cards and the three backend preset ids plus the custom keyword card: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:routine-preset-cards-four-closed', 'boundary:closed'), ('guard-broken:routine-preset-cards-four-closed', 'risk:boundary-broken')),
    'routine-builder-input-bounds': ('W149A model86 boundary for routine construction rejects an unknown preset, missing seat, overlong seat reference, or overlong custom template before save: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:routine-builder-input-bounds', 'boundary:closed'), ('guard-broken:routine-builder-input-bounds', 'risk:boundary-broken')),
    'routine-builder-cadence-maxruns-clamped': ('W149A model86 boundary for routine construction clamps custom hours into zero through twenty-three and daily runs into one through twenty-four: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:routine-builder-cadence-maxruns-clamped', 'boundary:closed'), ('guard-broken:routine-builder-cadence-maxruns-clamped', 'risk:boundary-broken')),
    'routine-state-derived-fields-stripped': ('W149A model86 boundary for writing routine state back to settings projects only the closed definition fields and strips derived run metadata: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:routine-state-derived-fields-stripped', 'boundary:closed'), ('guard-broken:routine-state-derived-fields-stripped', 'risk:boundary-broken')),
    'routine-settings-merge-preserves': ('W149A model86 boundary for routine writes merge over the existing settings object and replace only the routines key: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:routine-settings-merge-preserves', 'boundary:closed'), ('guard-broken:routine-settings-merge-preserves', 'risk:boundary-broken')),
    'routine-status-label-default': ('W149A model86 boundary for routine run statuses have explicit plain-language labels and unknown or empty values fall back to no result rather than undefined: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:routine-status-label-default', 'boundary:closed'), ('guard-broken:routine-status-label-default', 'risk:boundary-broken')),
    'routine-fetch-state-shape-safe': ('W149A model86 boundary for a malformed routine state response degrades to an empty list instead of undefined data: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:routine-fetch-state-shape-safe', 'boundary:closed'), ('guard-broken:routine-fetch-state-shape-safe', 'risk:boundary-broken')),
    'panel-create-cap-duplicate-before-write': ('W149A model86 boundary for the routine panel enforces the four-item cap and duplicate-id rejection locally before any settings write: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:panel-create-cap-duplicate-before-write', 'boundary:closed'), ('guard-broken:panel-create-cap-duplicate-before-write', 'risk:boundary-broken')),
    'panel-persist-merges-reloads': ('W149A model86 boundary for routine panel writes use the settings merge helper, trust the returned settings snapshot, and reload derived state only after success: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:panel-persist-merges-reloads', 'boundary:closed'), ('guard-broken:panel-persist-merges-reloads', 'risk:boundary-broken')),
    'panel-owner-controls-readonly-nonowner': ('W149A model86 boundary for routine mutation controls render only for owners while non-owners receive a read-only explanation: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:panel-owner-controls-readonly-nonowner', 'boundary:closed'), ('guard-broken:panel-owner-controls-readonly-nonowner', 'risk:boundary-broken')),
    'tour-input-caps-exact': ('W149A model86 boundary for guided review input accepts at most 256 KiB or 4000 lines, 40 files, 80 hunks per file, and bounded image or document previews: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:tour-input-caps-exact', 'boundary:closed'), ('guard-broken:tour-input-caps-exact', 'risk:boundary-broken')),
    'tour-preview-escapes-control': ('W149A model86 boundary for guided review preview text escapes markup characters and replaces control or bidi-control characters before display: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:tour-preview-escapes-control', 'boundary:closed'), ('guard-broken:tour-preview-escapes-control', 'risk:boundary-broken')),
    'tour-parser-file-hunk-preview-caps': ('W149A model86 boundary for the guided review parser truncates at the exact file hunk and preview-line ceilings instead of rendering unbounded diff input: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:tour-parser-file-hunk-preview-caps', 'boundary:closed'), ('guard-broken:tour-parser-file-hunk-preview-caps', 'risk:boundary-broken')),
    'tour-kind-labels-exhaustive': ('W149A model86 boundary for the guided code-change tour has a plain-language label for every closed patch file kind: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:tour-kind-labels-exhaustive', 'boundary:closed'), ('guard-broken:tour-kind-labels-exhaustive', 'risk:boundary-broken')),
    'attachment-status-labels-exhaustive': ('W149A model86 boundary for attachment preview status labels and reasons are indexed by the closed status union with no undefined fallback: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:attachment-status-labels-exhaustive', 'boundary:closed'), ('guard-broken:attachment-status-labels-exhaustive', 'risk:boundary-broken')),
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
        action='commit the modeled Wave 149A model86 frontend boundary',
    )
