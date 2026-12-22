"""Wave 168A model105 frontend Direction C surface security and interaction boundary facts.
Terminal production-boundary facts anchored to production source at the
Wave 167A baseline 6,589 PROVED.
Mutations remove exactly the guarded facts; every mutation must therefore
produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave168a-frontend162c-direction-c-surface-boundary'

CASE_ORDER = (
    'landing-atmosphere-lazy-no-xmtp-static',
    'landing-brand-icons-lazy-null-fallback',
    'landing-preview-decision-single-state',
    'landing-start-target-follows-auth',
    'landing-agents-guide-new-context-noreferrer',
    'landing-privacy-copy-local-e2ee-explicit',
    'login-gis-loader-shared-single-promise',
    'login-gis-existing-script-once-listeners',
    'login-gis-script-fixed-url-async-defer',
    'login-gis-timeout-failure-not-latched',
    'login-next-local-path-no-scheme-or-login-loop',
    'login-google-credential-trim-required',
    'login-google-slot-width-replaced-not-stacked',
    'login-google-slot-disabled-until-ready',
    'login-otp-six-nfkc-digits-only',
    'login-otp-composition-and-keyboard-safe',
    'login-submit-singleflight-session-then-safe-navigation',
    'xmtp-local-unlock-timeout-race-cleared',
    'xmtp-handoff-slow-timeout-single-settle',
    'xmtp-handoff-shape-done-cancel-stage-required',
    'xmtp-draft-ciphertext-detection-prefixed',
    'xmtp-first-draft-encrypted-merge-close-finally',
    'xmtp-existing-vault-finishes-legacy-before-unlock',
    'xmtp-new-password-minimum-before-legacy-validation',
    'xmtp-legacy-key-exact-hex-or-interrupted-fails',
    'xmtp-vault-write-readback-before-migration-finish',
    'xmtp-session-invalidation-scrubs-inputs-and-state',
    'xmtp-unlock-attempt-dedupes-inflight',
    'xmtp-attempt-generation-suppresses-stale-completion',
    'xmtp-password-cleared-after-ready-and-draft-await',
    'xmtp-cancel-generation-cancels-handoff-and-idles',
    'xmtp-reset-requires-trimmed-word-and-disabled-danger',
    'room-visible-search-requires-plaintext',
    'room-search-panel-null-until-plaintext',
    'room-composer-encrypted-unmounted-unless-send-ready',
    'room-pinned-plaintext-gate',
    'room-assistant-activity-locked-until-ready',
    'room-encryption-prop-ready-connecting-lock',
    'room-inspector-default-status-collapsed',
    'room-close-inspector-writes-closed-and-restores-trigger',
    'room-checklist-hidden-behind-inspector',
    'room-mobile-unlock-command-focuses-password',
    'room-deeplink-approval-exact-key-before-focus',
    'room-decision-cache-removes-only-decided-id',
    'room-quiet-sentinel-cleared-once-after-open',
    'room-pending-approval-polls-five-seconds-and-visibility',
    'room-waiting-actions-touch-floor-44',
    'roomshell-composer-clearance-measured',
    'roomshell-checklist-dialog-modal-focus-close',
    'roomheader-mobile-back-control-exists',
    'roomheader-search-disabled-when-unavailable',
    'appshell-room-suppresses-bottom-tabs',
    'inspector-status-level-renders-null',
    'inspector-escape-scoped-composition-safe',
    'inspector-desktop-aside-mobile-sheetdrawer',
    'mobiledeck-empty-actions-render-null',
    'mobiledeck-serializes-one-active-action',
    'mobiledeck-completion-event-timer-cleanup',
    'mobiledeck-touch-floor-and-manipulation',
    'roomshell-mobile-desktop-hidden-controls-44',
    'approvals-success-additions-deduped-by-id',
    'approvals-extra-groups-skip-visible-ids',
    'approvals-selectable-excludes-queued-entry',
    'approvals-batch-focus-skips-processed-and-queued',
    'approvals-card-actions-hidden-once-entry',
    'approvals-reject-confirm-enter-escape-exact',
    'approvals-peek-decision-closes-single-drawer',
    'approvals-trust-receipt-timer-cleaned',
    'home-attention-selectable-excludes-waiting-submitting',
    'home-batch-approval-only-when-every-item-approval',
    'home-attention-highlight-pruned-to-active-first',
    'home-approval-keyboard-actions-exact-kind',
    'agents-fleet-excludes-removed-seats',
    'agents-fleet-priority-sort-zh-name',
    'agents-fleet-deep-links-exact-intent',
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
    'landing-atmosphere-lazy-no-xmtp-static': ('W168A model105 frontend Direction C surface boundary for the landing atmosphere is lazy-loaded and the landing page carries no static XMTP module reference: the anchored production guard preserves the modeled boundary', ('guard:landing-atmosphere-lazy-no-xmtp-static', 'boundary:closed'), ('guard-broken:landing-atmosphere-lazy-no-xmtp-static', 'risk:boundary-broken')),
    'landing-brand-icons-lazy-null-fallback': ('W168A model105 frontend Direction C surface boundary for landing brand color icons load lazily and suspend to an empty fallback instead of blocking the product copy: the anchored production guard preserves the modeled boundary', ('guard:landing-brand-icons-lazy-null-fallback', 'boundary:closed'), ('guard-broken:landing-brand-icons-lazy-null-fallback', 'risk:boundary-broken')),
    'landing-preview-decision-single-state': ('W168A model105 frontend Direction C surface boundary for the landing demo approval strip has one explicit pending allowed or denied state and never keeps both decision buttons after resolution: the anchored production guard preserves the modeled boundary', ('guard:landing-preview-decision-single-state', 'boundary:closed'), ('guard-broken:landing-preview-decision-single-state', 'risk:boundary-broken')),
    'landing-start-target-follows-auth': ('W168A model105 frontend Direction C surface boundary for the landing start action sends authenticated users to home and signed-out users to registration: the anchored production guard preserves the modeled boundary', ('guard:landing-start-target-follows-auth', 'boundary:closed'), ('guard-broken:landing-start-target-follows-auth', 'risk:boundary-broken')),
    'landing-agents-guide-new-context-noreferrer': ('W168A model105 frontend Direction C surface boundary for the landing assistant guide opens in a new browsing context with noreferrer isolation: the anchored production guard preserves the modeled boundary', ('guard:landing-agents-guide-new-context-noreferrer', 'boundary:closed'), ('guard-broken:landing-agents-guide-new-context-noreferrer', 'risk:boundary-broken')),
    'landing-privacy-copy-local-e2ee-explicit': ('W168A model105 frontend Direction C surface boundary for the landing privacy contract states end-to-end encryption and local assistant execution in user-visible copy: the anchored production guard preserves the modeled boundary', ('guard:landing-privacy-copy-local-e2ee-explicit', 'boundary:closed'), ('guard-broken:landing-privacy-copy-local-e2ee-explicit', 'risk:boundary-broken')),
    'login-gis-loader-shared-single-promise': ('W168A model105 frontend Direction C surface boundary for the Google identity loader reuses one shared in-flight promise instead of inserting duplicate scripts: the anchored production guard preserves the modeled boundary', ('guard:login-gis-loader-shared-single-promise', 'boundary:closed'), ('guard-broken:login-gis-loader-shared-single-promise', 'risk:boundary-broken')),
    'login-gis-existing-script-once-listeners': ('W168A model105 frontend Direction C surface boundary for an existing Google identity script is observed with once-only load and error listeners rather than duplicated: the anchored production guard preserves the modeled boundary', ('guard:login-gis-existing-script-once-listeners', 'boundary:closed'), ('guard-broken:login-gis-existing-script-once-listeners', 'risk:boundary-broken')),
    'login-gis-script-fixed-url-async-defer': ('W168A model105 frontend Direction C surface boundary for the only dynamically inserted Google identity script uses the fixed Google client URL with async and defer loading: the anchored production guard preserves the modeled boundary', ('guard:login-gis-script-fixed-url-async-defer', 'boundary:closed'), ('guard-broken:login-gis-script-fixed-url-async-defer', 'risk:boundary-broken')),
    'login-gis-timeout-failure-not-latched': ('W168A model105 frontend Direction C surface boundary for an eight-second Google script failure clears the shared promise so a later attempt can recover: the anchored production guard preserves the modeled boundary', ('guard:login-gis-timeout-failure-not-latched', 'boundary:closed'), ('guard-broken:login-gis-timeout-failure-not-latched', 'risk:boundary-broken')),
    'login-next-local-path-no-scheme-or-login-loop': ('W168A model105 frontend Direction C surface boundary for the post-login next target must be a local slash path and rejects protocol-relative or login-loop destinations: the anchored production guard preserves the modeled boundary', ('guard:login-next-local-path-no-scheme-or-login-loop', 'boundary:closed'), ('guard-broken:login-next-local-path-no-scheme-or-login-loop', 'risk:boundary-broken')),
    'login-google-credential-trim-required': ('W168A model105 frontend Direction C surface boundary for Google login rejects a missing or blank credential before any session or navigation mutation: the anchored production guard preserves the modeled boundary', ('guard:login-google-credential-trim-required', 'boundary:closed'), ('guard-broken:login-google-credential-trim-required', 'risk:boundary-broken')),
    'login-google-slot-width-replaced-not-stacked': ('W168A model105 frontend Direction C surface boundary for the Google button slot is emptied before rerendering and width changes are bounded to the container up to 336 pixels: the anchored production guard preserves the modeled boundary', ('guard:login-google-slot-width-replaced-not-stacked', 'boundary:closed'), ('guard-broken:login-google-slot-width-replaced-not-stacked', 'risk:boundary-broken')),
    'login-google-slot-disabled-until-ready': ('W168A model105 frontend Direction C surface boundary for the strict login slot shows a disabled Google fallback until the verified Google runtime is ready: the anchored production guard preserves the modeled boundary', ('guard:login-google-slot-disabled-until-ready', 'boundary:closed'), ('guard-broken:login-google-slot-disabled-until-ready', 'risk:boundary-broken')),
    'login-otp-six-nfkc-digits-only': ('W168A model105 frontend Direction C surface boundary for the one-time code is exactly six slots and input is normalized with NFKC before non-digits are stripped: the anchored production guard preserves the modeled boundary', ('guard:login-otp-six-nfkc-digits-only', 'boundary:closed'), ('guard-broken:login-otp-six-nfkc-digits-only', 'risk:boundary-broken')),
    'login-otp-composition-and-keyboard-safe': ('W168A model105 frontend Direction C surface boundary for OTP keyboard handling ignores IME composition and moves only inside the six-slot boundary: the anchored production guard preserves the modeled boundary', ('guard:login-otp-composition-and-keyboard-safe', 'boundary:closed'), ('guard-broken:login-otp-composition-and-keyboard-safe', 'risk:boundary-broken')),
    'login-submit-singleflight-session-then-safe-navigation': ('W168A model105 frontend Direction C surface boundary for the credential form submission is single-flight and only a successful payload can write the session then replace navigation to the safe next path: the anchored production guard preserves the modeled boundary', ('guard:login-submit-singleflight-session-then-safe-navigation', 'boundary:closed'), ('guard-broken:login-submit-singleflight-session-then-safe-navigation', 'risk:boundary-broken')),
    'xmtp-local-unlock-timeout-race-cleared': ('W168A model105 frontend Direction C surface boundary for local XMTP unlocking races a three-second timeout and always clears that timer in finally: the anchored production guard preserves the modeled boundary', ('guard:xmtp-local-unlock-timeout-race-cleared', 'boundary:closed'), ('guard-broken:xmtp-local-unlock-timeout-race-cleared', 'risk:boundary-broken')),
    'xmtp-handoff-slow-timeout-single-settle': ('W168A model105 frontend Direction C surface boundary for XMTP handoff waiting uses separate eight-second recovery and twenty-second timeout timers with one settled outcome: the anchored production guard preserves the modeled boundary', ('guard:xmtp-handoff-slow-timeout-single-settle', 'boundary:closed'), ('guard-broken:xmtp-handoff-slow-timeout-single-settle', 'risk:boundary-broken')),
    'xmtp-handoff-shape-done-cancel-stage-required': ('W168A model105 frontend Direction C surface boundary for a handoff is accepted only when done cancel and subscribeStage have the required object and function shape: the anchored production guard preserves the modeled boundary', ('guard:xmtp-handoff-shape-done-cancel-stage-required', 'boundary:closed'), ('guard-broken:xmtp-handoff-shape-done-cancel-stage-required', 'risk:boundary-broken')),
    'xmtp-draft-ciphertext-detection-prefixed': ('W168A model105 frontend Direction C surface boundary for first-draft preservation detects only mapr-draft-v1 ciphertext keys in local storage: the anchored production guard preserves the modeled boundary', ('guard:xmtp-draft-ciphertext-detection-prefixed', 'boundary:closed'), ('guard-broken:xmtp-draft-ciphertext-detection-prefixed', 'risk:boundary-broken')),
    'xmtp-first-draft-encrypted-merge-close-finally': ('W168A model105 frontend Direction C surface boundary for the waiting first draft is merged into an encrypted draft opened for the unlocked identity and always closed: the anchored production guard preserves the modeled boundary', ('guard:xmtp-first-draft-encrypted-merge-close-finally', 'boundary:closed'), ('guard-broken:xmtp-first-draft-encrypted-merge-close-finally', 'risk:boundary-broken')),
    'xmtp-existing-vault-finishes-legacy-before-unlock': ('W168A model105 frontend Direction C surface boundary for an existing encrypted vault finishes legacy migration before normal password unlocking in the single-pass path: the anchored production guard preserves the modeled boundary', ('guard:xmtp-existing-vault-finishes-legacy-before-unlock', 'boundary:closed'), ('guard-broken:xmtp-existing-vault-finishes-legacy-before-unlock', 'risk:boundary-broken')),
    'xmtp-new-password-minimum-before-legacy-validation': ('W168A model105 frontend Direction C surface boundary for creating a new XMTP identity rejects passwords under ten characters before legacy identity validation or key generation: the anchored production guard preserves the modeled boundary', ('guard:xmtp-new-password-minimum-before-legacy-validation', 'boundary:closed'), ('guard-broken:xmtp-new-password-minimum-before-legacy-validation', 'risk:boundary-broken')),
    'xmtp-legacy-key-exact-hex-or-interrupted-fails': ('W168A model105 frontend Direction C surface boundary for legacy XMTP migration accepts only an exact 0x plus 64 hexadecimal key and fails interrupted migration without a legacy key: the anchored production guard preserves the modeled boundary', ('guard:xmtp-legacy-key-exact-hex-or-interrupted-fails', 'boundary:closed'), ('guard-broken:xmtp-legacy-key-exact-hex-or-interrupted-fails', 'risk:boundary-broken')),
    'xmtp-vault-write-readback-before-migration-finish': ('W168A model105 frontend Direction C surface boundary for a newly encrypted vault must read back byte-for-byte before legacy migration is finished or the key is returned: the anchored production guard preserves the modeled boundary', ('guard:xmtp-vault-write-readback-before-migration-finish', 'boundary:closed'), ('guard-broken:xmtp-vault-write-readback-before-migration-finish', 'risk:boundary-broken')),
    'xmtp-session-invalidation-scrubs-inputs-and-state': ('W168A model105 frontend Direction C surface boundary for session invalidation increments the attempt generation and clears password confirmation draft and working state: the anchored production guard preserves the modeled boundary', ('guard:xmtp-session-invalidation-scrubs-inputs-and-state', 'boundary:closed'), ('guard-broken:xmtp-session-invalidation-scrubs-inputs-and-state', 'risk:boundary-broken')),
    'xmtp-unlock-attempt-dedupes-inflight': ('W168A model105 frontend Direction C surface boundary for a repeated unlock submission reuses the same unfinished unlock promise instead of starting parallel decryption work: the anchored production guard preserves the modeled boundary', ('guard:xmtp-unlock-attempt-dedupes-inflight', 'boundary:closed'), ('guard-broken:xmtp-unlock-attempt-dedupes-inflight', 'risk:boundary-broken')),
    'xmtp-attempt-generation-suppresses-stale-completion': ('W168A model105 frontend Direction C surface boundary for every unlock attempt captures a generation and stale completions return before mutating session or UI state: the anchored production guard preserves the modeled boundary', ('guard:xmtp-attempt-generation-suppresses-stale-completion', 'boundary:closed'), ('guard-broken:xmtp-attempt-generation-suppresses-stale-completion', 'risk:boundary-broken')),
    'xmtp-password-cleared-after-ready-and-draft-await': ('W168A model105 frontend Direction C surface boundary for password and confirmation copies are cleared only after the unlock flow reaches ready and the awaited first-draft persistence step returns: the anchored production guard preserves the modeled boundary', ('guard:xmtp-password-cleared-after-ready-and-draft-await', 'boundary:closed'), ('guard-broken:xmtp-password-cleared-after-ready-and-draft-await', 'risk:boundary-broken')),
    'xmtp-cancel-generation-cancels-handoff-and-idles': ('W168A model105 frontend Direction C surface boundary for canceling unlock increments the attempt generation cancels the active handoff and returns the local unlock surface to idle with a cancellation notice: the anchored production guard preserves the modeled boundary', ('guard:xmtp-cancel-generation-cancels-handoff-and-idles', 'boundary:closed'), ('guard-broken:xmtp-cancel-generation-cancels-handoff-and-idles', 'risk:boundary-broken')),
    'xmtp-reset-requires-trimmed-word-and-disabled-danger': ('W168A model105 frontend Direction C surface boundary for resetting the local XMTP identity requires the confirmation word after trimming and keeps the danger action disabled until then: the anchored production guard preserves the modeled boundary', ('guard:xmtp-reset-requires-trimmed-word-and-disabled-danger', 'boundary:closed'), ('guard-broken:xmtp-reset-requires-trimmed-word-and-disabled-danger', 'risk:boundary-broken')),
    'room-visible-search-requires-plaintext': ('W168A model105 frontend Direction C surface boundary for encrypted room search visibility is false until XMTP plaintext is visible: the anchored production guard preserves the modeled boundary', ('guard:room-visible-search-requires-plaintext', 'boundary:closed'), ('guard-broken:room-visible-search-requires-plaintext', 'risk:boundary-broken')),
    'room-search-panel-null-until-plaintext': ('W168A model105 frontend Direction C surface boundary for the encrypted search panel renders null until XMTP plaintext is visible: the anchored production guard preserves the modeled boundary', ('guard:room-search-panel-null-until-plaintext', 'boundary:closed'), ('guard-broken:room-search-panel-null-until-plaintext', 'risk:boundary-broken')),
    'room-composer-encrypted-unmounted-unless-send-ready': ('W168A model105 frontend Direction C surface boundary for an encrypted composer stays unmounted unless the room can send and is never merely editable while locked: the anchored production guard preserves the modeled boundary', ('guard:room-composer-encrypted-unmounted-unless-send-ready', 'boundary:closed'), ('guard-broken:room-composer-encrypted-unmounted-unless-send-ready', 'risk:boundary-broken')),
    'room-pinned-plaintext-gate': ('W168A model105 frontend Direction C surface boundary for the pinned plaintext bar renders only when the room is unencrypted or XMTP plaintext is visible: the anchored production guard preserves the modeled boundary', ('guard:room-pinned-plaintext-gate', 'boundary:closed'), ('guard-broken:room-pinned-plaintext-gate', 'risk:boundary-broken')),
    'room-assistant-activity-locked-until-ready': ('W168A model105 frontend Direction C surface boundary for assistant activity summaries are marked locked whenever an encrypted session is not ready: the anchored production guard preserves the modeled boundary', ('guard:room-assistant-activity-locked-until-ready', 'boundary:closed'), ('guard-broken:room-assistant-activity-locked-until-ready', 'risk:boundary-broken')),
    'room-encryption-prop-ready-connecting-lock': ('W168A model105 frontend Direction C surface boundary for the room encryption model exposes the modeled ready connecting group address and lock fields to header and inspector surfaces: the anchored production guard preserves the modeled boundary', ('guard:room-encryption-prop-ready-connecting-lock', 'boundary:closed'), ('guard-broken:room-encryption-prop-ready-connecting-lock', 'risk:boundary-broken')),
    'room-inspector-default-status-collapsed': ('W168A model105 frontend Direction C surface boundary for the right inspector defaults to the collapsed status level unless a focus panel or explicit peek is open: the anchored production guard preserves the modeled boundary', ('guard:room-inspector-default-status-collapsed', 'boundary:closed'), ('guard-broken:room-inspector-default-status-collapsed', 'risk:boundary-broken')),
    'room-close-inspector-writes-closed-and-restores-trigger': ('W168A model105 frontend Direction C surface boundary for closing the inspector writes the closed panel state and schedules focus restoration to a visible invoking control when focus was lost: the anchored production guard preserves the modeled boundary', ('guard:room-close-inspector-writes-closed-and-restores-trigger', 'boundary:closed'), ('guard-broken:room-close-inspector-writes-closed-and-restores-trigger', 'risk:boundary-broken')),
    'room-checklist-hidden-behind-inspector': ('W168A model105 frontend Direction C surface boundary for the checklist pane cannot remain open behind either inspector level: the anchored production guard preserves the modeled boundary', ('guard:room-checklist-hidden-behind-inspector', 'boundary:closed'), ('guard-broken:room-checklist-hidden-behind-inspector', 'risk:boundary-broken')),
    'room-mobile-unlock-command-focuses-password': ('W168A model105 frontend Direction C surface boundary for the locked mobile command model includes an unlock action targeting the existing XMTP password input rather than rendering plaintext: the anchored production guard preserves the modeled boundary', ('guard:room-mobile-unlock-command-focuses-password', 'boundary:closed'), ('guard-broken:room-mobile-unlock-command-focuses-password', 'risk:boundary-broken')),
    'room-deeplink-approval-exact-key-before-focus': ('W168A model105 frontend Direction C surface boundary for an approval deep link must match the exact redemption id or canonical redemption key before focus moves: the anchored production guard preserves the modeled boundary', ('guard:room-deeplink-approval-exact-key-before-focus', 'boundary:closed'), ('guard-broken:room-deeplink-approval-exact-key-before-focus', 'risk:boundary-broken')),
    'room-decision-cache-removes-only-decided-id': ('W168A model105 frontend Direction C surface boundary for optimistic room approval cache removal filters out only the decided redemption id before submitting the decision: the anchored production guard preserves the modeled boundary', ('guard:room-decision-cache-removes-only-decided-id', 'boundary:closed'), ('guard-broken:room-decision-cache-removes-only-decided-id', 'risk:boundary-broken')),
    'room-quiet-sentinel-cleared-once-after-open': ('W168A model105 frontend Direction C surface boundary for the quiet-until-open sentinel is cleared at most once per room mount and only after preferences are unlocked: the anchored production guard preserves the modeled boundary', ('guard:room-quiet-sentinel-cleared-once-after-open', 'boundary:closed'), ('guard-broken:room-quiet-sentinel-cleared-once-after-open', 'risk:boundary-broken')),
    'room-pending-approval-polls-five-seconds-and-visibility': ('W168A model105 frontend Direction C surface boundary for waiting approval refreshes room and permission queries every five seconds and again when the page becomes visible: the anchored production guard preserves the modeled boundary', ('guard:room-pending-approval-polls-five-seconds-and-visibility', 'boundary:closed'), ('guard-broken:room-pending-approval-polls-five-seconds-and-visibility', 'risk:boundary-broken')),
    'room-waiting-actions-touch-floor-44': ('W168A model105 frontend Direction C surface boundary for the invite waiting actions keep a 44 pixel minimum touch height on compact and wide layouts: the anchored production guard preserves the modeled boundary', ('guard:room-waiting-actions-touch-floor-44', 'boundary:closed'), ('guard-broken:room-waiting-actions-touch-floor-44', 'risk:boundary-broken')),
    'roomshell-composer-clearance-measured': ('W168A model105 frontend Direction C surface boundary for the room shell measures the composer dock and writes the clearance custom property so fixed mobile controls cannot cover input: the anchored production guard preserves the modeled boundary', ('guard:roomshell-composer-clearance-measured', 'boundary:closed'), ('guard-broken:roomshell-composer-clearance-measured', 'risk:boundary-broken')),
    'roomshell-checklist-dialog-modal-focus-close': ('W168A model105 frontend Direction C surface boundary for the drawer-mode checklist dialog opens modally focuses its close control and closes when not requested: the anchored production guard preserves the modeled boundary', ('guard:roomshell-checklist-dialog-modal-focus-close', 'boundary:closed'), ('guard-broken:roomshell-checklist-dialog-modal-focus-close', 'risk:boundary-broken')),
    'roomheader-mobile-back-control-exists': ('W168A model105 frontend Direction C surface boundary for the mobile room header carries an explicit back control: the anchored production guard preserves the modeled boundary', ('guard:roomheader-mobile-back-control-exists', 'boundary:closed'), ('guard-broken:roomheader-mobile-back-control-exists', 'risk:boundary-broken')),
    'roomheader-search-disabled-when-unavailable': ('W168A model105 frontend Direction C surface boundary for the room header disables search and removes its trigger marker when plaintext search is unavailable: the anchored production guard preserves the modeled boundary', ('guard:roomheader-search-disabled-when-unavailable', 'boundary:closed'), ('guard-broken:roomheader-search-disabled-when-unavailable', 'risk:boundary-broken')),
    'appshell-room-suppresses-bottom-tabs': ('W168A model105 frontend Direction C surface boundary for the application shell renders bottom mobile tabs only outside rooms: the anchored production guard preserves the modeled boundary', ('guard:appshell-room-suppresses-bottom-tabs', 'boundary:closed'), ('guard-broken:appshell-room-suppresses-bottom-tabs', 'risk:boundary-broken')),
    'inspector-status-level-renders-null': ('W168A model105 frontend Direction C surface boundary for the inspector component renders nothing at the default status level: the anchored production guard preserves the modeled boundary', ('guard:inspector-status-level-renders-null', 'boundary:closed'), ('guard-broken:inspector-status-level-renders-null', 'risk:boundary-broken')),
    'inspector-escape-scoped-composition-safe': ('W168A model105 frontend Direction C surface boundary for inspector Escape handling ignores composition and closes only when focus is inside the inspector surface: the anchored production guard preserves the modeled boundary', ('guard:inspector-escape-scoped-composition-safe', 'boundary:closed'), ('guard-broken:inspector-escape-scoped-composition-safe', 'risk:boundary-broken')),
    'inspector-desktop-aside-mobile-sheetdrawer': ('W168A model105 frontend Direction C surface boundary for the inspector uses a desktop aside and switches small screens to Sheet or Drawer containers: the anchored production guard preserves the modeled boundary', ('guard:inspector-desktop-aside-mobile-sheetdrawer', 'boundary:closed'), ('guard-broken:inspector-desktop-aside-mobile-sheetdrawer', 'risk:boundary-broken')),
    'mobiledeck-empty-actions-render-null': ('W168A model105 frontend Direction C surface boundary for the mobile command deck renders nothing when every queued action has been completed or removed: the anchored production guard preserves the modeled boundary', ('guard:mobiledeck-empty-actions-render-null', 'boundary:closed'), ('guard-broken:mobiledeck-empty-actions-render-null', 'risk:boundary-broken')),
    'mobiledeck-serializes-one-active-action': ('W168A model105 frontend Direction C surface boundary for the mobile command deck exposes one active action at a time and defers the rest instead of stacking duplicate cards: the anchored production guard preserves the modeled boundary', ('guard:mobiledeck-serializes-one-active-action', 'boundary:closed'), ('guard-broken:mobiledeck-serializes-one-active-action', 'risk:boundary-broken')),
    'mobiledeck-completion-event-timer-cleanup': ('W168A model105 frontend Direction C surface boundary for mobile command completion is event-driven temporary state with all timers removed on unmount: the anchored production guard preserves the modeled boundary', ('guard:mobiledeck-completion-event-timer-cleanup', 'boundary:closed'), ('guard-broken:mobiledeck-completion-event-timer-cleanup', 'risk:boundary-broken')),
    'mobiledeck-touch-floor-and-manipulation': ('W168A model105 frontend Direction C surface boundary for the mobile command deck keeps a 56 pixel primary target 44 pixel footer targets and manipulation touch action: the anchored production guard preserves the modeled boundary', ('guard:mobiledeck-touch-floor-and-manipulation', 'boundary:closed'), ('guard-broken:mobiledeck-touch-floor-and-manipulation', 'risk:boundary-broken')),
    'roomshell-mobile-desktop-hidden-controls-44': ('W168A model105 frontend Direction C surface boundary for mobile room header CSS hides desktop-only actions shows mobile controls and keeps back and icon controls at a 44 pixel floor: the anchored production guard preserves the modeled boundary', ('guard:roomshell-mobile-desktop-hidden-controls-44', 'boundary:closed'), ('guard-broken:roomshell-mobile-desktop-hidden-controls-44', 'risk:boundary-broken')),
    'approvals-success-additions-deduped-by-id': ('W168A model105 frontend Direction C surface boundary for successful approval cards are appended to their matching room group only when that group does not already show the same item id: the anchored production guard preserves the modeled boundary', ('guard:approvals-success-additions-deduped-by-id', 'boundary:closed'), ('guard-broken:approvals-success-additions-deduped-by-id', 'risk:boundary-broken')),
    'approvals-extra-groups-skip-visible-ids': ('W168A model105 frontend Direction C surface boundary for fallback approval groups skip every item id already visible in a real room group: the anchored production guard preserves the modeled boundary', ('guard:approvals-extra-groups-skip-visible-ids', 'boundary:closed'), ('guard-broken:approvals-extra-groups-skip-visible-ids', 'risk:boundary-broken')),
    'approvals-selectable-excludes-queued-entry': ('W168A model105 frontend Direction C surface boundary for an approval becomes nonselectable as soon as the decision queue has any entry for its id: the anchored production guard preserves the modeled boundary', ('guard:approvals-selectable-excludes-queued-entry', 'boundary:closed'), ('guard-broken:approvals-selectable-excludes-queued-entry', 'risk:boundary-broken')),
    'approvals-batch-focus-skips-processed-and-queued': ('W168A model105 frontend Direction C surface boundary for batch approval focus moves to an item that is neither in the processed selection nor already queued: the anchored production guard preserves the modeled boundary', ('guard:approvals-batch-focus-skips-processed-and-queued', 'boundary:closed'), ('guard-broken:approvals-batch-focus-skips-processed-and-queued', 'risk:boundary-broken')),
    'approvals-card-actions-hidden-once-entry': ('W168A model105 frontend Direction C surface boundary for approval approve and reject buttons disappear once any queue entry exists for that card: the anchored production guard preserves the modeled boundary', ('guard:approvals-card-actions-hidden-once-entry', 'boundary:closed'), ('guard-broken:approvals-card-actions-hidden-once-entry', 'risk:boundary-broken')),
    'approvals-reject-confirm-enter-escape-exact': ('W168A model105 frontend Direction C surface boundary for reject confirmation can be confirmed with Enter a second R or the danger button while Escape cancels without deciding: the anchored production guard preserves the modeled boundary', ('guard:approvals-reject-confirm-enter-escape-exact', 'boundary:closed'), ('guard-broken:approvals-reject-confirm-enter-escape-exact', 'risk:boundary-broken')),
    'approvals-peek-decision-closes-single-drawer': ('W168A model105 frontend Direction C surface boundary for a peek approval decision is applied to the matching row and the single peek drawer closes immediately: the anchored production guard preserves the modeled boundary', ('guard:approvals-peek-decision-closes-single-drawer', 'boundary:closed'), ('guard-broken:approvals-peek-decision-closes-single-drawer', 'risk:boundary-broken')),
    'approvals-trust-receipt-timer-cleaned': ('W168A model105 frontend Direction C surface boundary for post-approval trust receipts expire after twelve seconds and all their timers are cleaned on unmount: the anchored production guard preserves the modeled boundary', ('guard:approvals-trust-receipt-timer-cleaned', 'boundary:closed'), ('guard-broken:approvals-trust-receipt-timer-cleaned', 'risk:boundary-broken')),
    'home-attention-selectable-excludes-waiting-submitting': ('W168A model105 frontend Direction C surface boundary for home approval attention items leave batch selection while their decision is waiting or submitting: the anchored production guard preserves the modeled boundary', ('guard:home-attention-selectable-excludes-waiting-submitting', 'boundary:closed'), ('guard-broken:home-attention-selectable-excludes-waiting-submitting', 'risk:boundary-broken')),
    'home-batch-approval-only-when-every-item-approval': ('W168A model105 frontend Direction C surface boundary for home approval batching fires only when every selected triage item is an approval item: the anchored production guard preserves the modeled boundary', ('guard:home-batch-approval-only-when-every-item-approval', 'boundary:closed'), ('guard-broken:home-batch-approval-only-when-every-item-approval', 'risk:boundary-broken')),
    'home-attention-highlight-pruned-to-active-first': ('W168A model105 frontend Direction C surface boundary for the home attention highlight is pruned to a still-active item or falls back to the first active item: the anchored production guard preserves the modeled boundary', ('guard:home-attention-highlight-pruned-to-active-first', 'boundary:closed'), ('guard-broken:home-attention-highlight-pruned-to-active-first', 'risk:boundary-broken')),
    'home-approval-keyboard-actions-exact-kind': ('W168A model105 frontend Direction C surface boundary for outside batch selection home A and R keyboard decisions run only for approval attention items while S snoozes only non-approval items: the anchored production guard preserves the modeled boundary', ('guard:home-approval-keyboard-actions-exact-kind', 'boundary:closed'), ('guard-broken:home-approval-keyboard-actions-exact-kind', 'risk:boundary-broken')),
    'agents-fleet-excludes-removed-seats': ('W168A model105 frontend Direction C surface boundary for the agent fleet excludes removed seats before deriving state and source: the anchored production guard preserves the modeled boundary', ('guard:agents-fleet-excludes-removed-seats', 'boundary:closed'), ('guard-broken:agents-fleet-excludes-removed-seats', 'risk:boundary-broken')),
    'agents-fleet-priority-sort-zh-name': ('W168A model105 frontend Direction C surface boundary for agent fleet rows sort blocked then review then working then paused then idle with Chinese name tie-breaks: the anchored production guard preserves the modeled boundary', ('guard:agents-fleet-priority-sort-zh-name', 'boundary:closed'), ('guard-broken:agents-fleet-priority-sort-zh-name', 'risk:boundary-broken')),
    'agents-fleet-deep-links-exact-intent': ('W168A model105 frontend Direction C surface boundary for agent fleet links carry exact review or assistant focus parameters only for states that need them: the anchored production guard preserves the modeled boundary', ('guard:agents-fleet-deep-links-exact-intent', 'boundary:closed'), ('guard-broken:agents-fleet-deep-links-exact-intent', 'risk:boundary-broken')),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"wave168a-frontend162c-direction-c-surface-boundary[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action='commit the modeled Wave 168A model105 frontend Direction C surface boundary',
    )
