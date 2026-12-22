"""Model 65 — Wave 112C frontend auth recovery, cloud invite, fleet, and approval triage bounds.

Grounding: ``frontend/src/App.tsx`` keeps protected routes behind an encoded
post-login target and remounts room/login state on identity or search changes.
``hooks/agents/useCloudInvite.ts`` revokes a live replaced invite, creates a
single-use bounded invite, polls only while needed, matches exact redemptions,
and cleans up expiry timers.  ``AgentsPage.tsx`` derives a permission-safe fleet
overview with deterministic ordering, exact room links, keyboard movement, and
non-blocking error recovery.  ``ApprovalsPage.tsx`` requires reject confirmation,
gates global shortcuts, constrains batch selection, bounds undo/trust timers,
and recovers focus as items leave the list.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants

MODEL = "wave112c-frontend-auth-recovery-fleet-approval-boundary"
CASE_ORDER = (
    "fleet-groups-local-cloud-order-nonempty",
    "fleet-summary-order-exact",
    "approval-aria-facts-described",
    "approval-triage-levels-exact",
    "approval-position-live-exact",
    "approval-keyboard-decision-no-premature-advance",
    "cloud-invite-live-token-revoked-before-regenerate",
    "cloud-invite-create-exact-bounds",
    "cloud-invite-command-and-name-exact",
    "cloud-invite-polling-token-gated-foreground",
    "cloud-invite-seat-filter-exact",
    "cloud-invite-redemption-decision-exact",
    "cloud-invite-expiry-timer-bounded-cleaned",
    "cloud-invite-copy-dispatches-exact-token",
    "fleet-removed-seats-excluded",
    "fleet-paused-and-idle-precedence",
    "fleet-source-classification-exact",
    "fleet-order-severity-then-zh-name",
    "fleet-href-focus-and-seat-exact",
    "fleet-keyboard-navigation-wraps",
    "fleet-return-focus-exact-and-storage-safe",
    "fleet-error-retry-nonblocking",
    "approval-selector-attribute-escaped",
    "approval-reject-requires-confirmation",
    "approval-confirm-mode-keys-and-escape",
    "approval-shortcuts-gated-by-context",
    "approval-batch-unqueued-and-pruned",
    "approval-batch-submit-clears-and-undo-cancels",
    "approval-trust-receipt-timer-cleaned",
    "approval-removed-item-focus-recovery",
)


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    events: tuple[str, ...] = ()
    redirect: str = ""
    replace: bool = False
    content_rendered: bool = False
    next_target: str = ""
    key: str = ""
    revoke_before_create: bool = False
    create_params: tuple[str, ...] = ()
    token_remembered: bool = False
    command: tuple[str, ...] = ()
    polling: tuple[str, ...] = ()
    filtered_seats: tuple[str, ...] = ()
    seat_exact: bool = False
    decision_exact: bool = False
    expiry_timer: bool = False
    timer_cleanup: bool = False
    copied_dispatch: bool = False
    fleet_rows: tuple[str, ...] = ()
    excludes_removed: bool = False
    classification: tuple[str, ...] = ()
    ordering: tuple[str, ...] = ()
    href_vector: tuple[str, ...] = ()
    navigation: tuple[str, ...] = ()
    return_focus: bool = False
    storage_safe: bool = False
    error_nonblocking: bool = False
    retry_available: bool = False
    selector_vector: tuple[str, ...] = ()
    decision_vector: tuple[str, ...] = ()
    keys_swallowed: tuple[str, ...] = ()
    escape_cancel: bool = False
    focus_restored: bool = False
    shortcut_gates: tuple[str, ...] = ()
    batch_vector: tuple[str, ...] = ()
    selection_cleared: bool = False
    undo_cancels: bool = False
    receipt_timer: bool = False
    timers_cleaned: bool = False
    succeeded_visible: bool = False
    focus_recovery: str = ""
    focus_only_when_outside_page: bool = False


INITIAL = tuple(S(case) for case in CASE_ORDER)

CASES = {
    "fleet-groups-local-cloud-order-nonempty": {
        "invariant": 'fleet groups render local before cloud and omit empty source groups',
        "mutation": 'fleet-groups-order-or-empty-wrong',
        "mutation_why": 'mutation changing group order or rendering empty groups makes the fleet harder to scan and confusing to keyboard users',
        "expect": {'fleet_rows': ('local:2', 'cloud:1', 'empty-groups:omitted'), 'ordering': ('local', 'cloud')},
        "normal": {'fleet_rows': ('local:2', 'cloud:1', 'empty-groups:omitted'), 'ordering': ('local', 'cloud'), 'events': ('fleet-groups-local-cloud-order-nonempty-ok',)},
        "mutant": {'fleet_rows': ('cloud:1', 'local:2', 'empty-groups:rendered'), 'ordering': ('cloud', 'local'), 'events': ('mutation-fleet-groups-local-cloud-order-nonempty-bad',)},
    },
    "fleet-summary-order-exact": {
        "invariant": 'fleet summary chips use the exact blocked review working paused idle order',
        "mutation": 'fleet-summary-order-wrong',
        "mutation_why": 'mutation using arbitrary summary order can hide blocked assistants below lower-priority counts',
        "expect": {'ordering': ('blocked', 'needs_review', 'working', 'paused', 'idle')},
        "normal": {'ordering': ('blocked', 'needs_review', 'working', 'paused', 'idle'), 'events': ('fleet-summary-order-exact-ok',)},
        "mutant": {'ordering': ('idle', 'paused', 'working', 'needs_review', 'blocked'), 'events': ('mutation-fleet-summary-order-exact-bad',)},
    },
    "approval-aria-facts-described": {
        "invariant": 'approval cards connect aria-describedby to the exact facts container',
        "mutation": 'approval-aria-facts-mislinked',
        "mutation_why": 'mutation breaking the description link hides decision facts from screen-reader users',
        "expect": {'selector_vector': ('article:aria-describedby=approval-id-facts', 'dl:id=approval-id-facts')},
        "normal": {'selector_vector': ('article:aria-describedby=approval-id-facts', 'dl:id=approval-id-facts'), 'events': ('approval-aria-facts-described-ok',)},
        "mutant": {'selector_vector': ('article:no-description', 'dl:no-id'), 'events': ('mutation-approval-aria-facts-described-bad',)},
    },
    "approval-triage-levels-exact": {
        "invariant": 'approval scan structure exposes status scan focus and decision triage levels in order',
        "mutation": 'approval-triage-levels-missing',
        "mutation_why": 'mutation removing the scan levels makes dense approval facts indistinguishable from decision controls',
        "expect": {'ordering': ('status', 'scan', 'focus', 'decision')},
        "normal": {'ordering': ('status', 'scan', 'focus', 'decision'), 'events': ('approval-triage-levels-exact-ok',)},
        "mutant": {'ordering': ('decision', 'focus', 'scan', 'status'), 'events': ('mutation-approval-triage-levels-exact-bad',)},
    },
    "approval-position-live-exact": {
        "invariant": 'approval keyboard position is announced live as the exact current index and total',
        "mutation": 'approval-position-live-wrong',
        "mutation_why": 'mutation announcing the wrong position or omitting live updates disorients keyboard approval triage',
        "expect": {'selector_vector': ('aria-live:polite', 'position:2/5')},
        "normal": {'selector_vector': ('aria-live:polite', 'position:2/5'), 'events': ('approval-position-live-exact-ok',)},
        "mutant": {'selector_vector': ('aria-live:missing', 'position:0/0'), 'events': ('mutation-approval-position-live-exact-bad',)},
    },
    "approval-keyboard-decision-no-premature-advance": {
        "invariant": "after a keyboard decision focus advances to the next unqueued approval or stays when none remains",
        "mutation": "approval-keyboard-decision-focus-queued-or-lost",
        "mutation_why": "mutation moving focus to an already queued approval or losing fallback focus breaks keyboard triage",
        "expect": {"decision_vector": ("skip-queued", "focus-next-unqueued", "fallback:focus-current"), "focus_only_when_outside_page": True},
        "normal": {"decision_vector": ("skip-queued", "focus-next-unqueued", "fallback:focus-current"), "focus_only_when_outside_page": True, "events": ("decision-focus-next-unqueued",)},
        "mutant": {"decision_vector": ("focus-queued", "fallback:lost"), "focus_only_when_outside_page": False, "events": ("mutation-decision-focus-queued-or-lost",)},
    },
    "cloud-invite-live-token-revoked-before-regenerate": {
        "invariant": "regenerating a cloud invite revokes the live prior token before creating its replacement",
        "mutation": "cloud-invite-live-token-left-active",
        "mutation_why": "mutation leaving the prior live token active keeps an old cloud-agent join capability valid",
        "expect": {"revoke_before_create": True},
        "normal": {"revoke_before_create": True, "events": ("revoke-prior-token", "create-replacement")},
        "mutant": {"revoke_before_create": False, "events": ("mutation-create-replacement-without-revoke",)},
    },
    "cloud-invite-create-exact-bounds": {
        "invariant": "cloud invite creation uses the exact bounded single-use member parameters",
        "mutation": "cloud-invite-create-bounds-widened",
        "mutation_why": "mutation widening invite lifetime uses or scopes turns a cloud setup link into a reusable capability",
        "expect": {"create_params": ("expires_hours:72", "max_uses:1", "role:member", "approval:selected", "scopes:empty")},
        "normal": {"create_params": ("expires_hours:72", "max_uses:1", "role:member", "approval:selected", "scopes:empty"), "events": ("cloud-invite-exact-create-params",)},
        "mutant": {"create_params": ("expires_hours:720", "max_uses:99", "role:owner", "approval:off", "scopes:wildcard"), "events": ("mutation-cloud-invite-widened",)},
    },
    "cloud-invite-command-and-name-exact": {
        "invariant": "the generated cloud command carries the encoded invite URL environment and remembered preset name",
        "mutation": "cloud-invite-command-or-name-confused",
        "mutation_why": "mutation confusing the command or remembered name can connect the wrong agent identity to the room",
        "expect": {"token_remembered": True, "command": ("encoded-invite-url", "hub-origin", "xmtp-env", "preset-title")},
        "normal": {"token_remembered": True, "command": ("encoded-invite-url", "hub-origin", "xmtp-env", "preset-title"), "events": ("cloud-command-and-name-exact",)},
        "mutant": {"token_remembered": False, "command": ("raw-token", "wrong-origin", "wrong-env", "wrong-title"), "events": ("mutation-cloud-command-confused",)},
    },
    "cloud-invite-polling-token-gated-foreground": {
        "invariant": "cloud invite polling is token gated foreground only and does not retry errors",
        "mutation": "cloud-invite-polling-unscoped-background-retry",
        "mutation_why": "mutation polling without a token or in background leaks timing and wastes permissioned room queries",
        "expect": {"polling": ("pending:token", "seats:token", "redemptions:token-and-needed", "foreground-only", "retry:false")},
        "normal": {"polling": ("pending:token", "seats:token", "redemptions:token-and-needed", "foreground-only", "retry:false"), "events": ("cloud-polling-exactly-scoped",)},
        "mutant": {"polling": ("pending:always", "seats:always", "redemptions:always", "background", "retry:forever"), "events": ("mutation-cloud-polling-unscoped",)},
    },
    "cloud-invite-seat-filter-exact": {
        "invariant": "cloud invite seats are filtered to same-room live invite or cloud-agent seats",
        "mutation": "cloud-invite-seat-filter-admits-foreign-removed-local",
        "mutation_why": "mutation admitting foreign removed or local seats can mark the wrong agent as approved",
        "expect": {"filtered_seats": ("same-room-invite-live", "same-room-cloud-agent-live")},
        "normal": {"filtered_seats": ("same-room-invite-live", "same-room-cloud-agent-live"), "events": ("cloud-seat-filter-exact",)},
        "mutant": {"filtered_seats": ("foreign-room", "removed-seat", "local-seat"), "events": ("mutation-cloud-seat-filter-wide",)},
    },
    "cloud-invite-redemption-decision-exact": {
        "invariant": "cloud invite status requires exact token kind seat and redemption decision matches",
        "mutation": "cloud-invite-redemption-decision-loose",
        "mutation_why": "mutation loosely matching redemptions can approve or deny a different token or seat",
        "expect": {"seat_exact": True, "decision_exact": True},
        "normal": {"seat_exact": True, "decision_exact": True, "events": ("token-kind-seat-status-matched-exactly",)},
        "mutant": {"seat_exact": False, "decision_exact": False, "events": ("mutation-redemption-loose-match",)},
    },
    "cloud-invite-expiry-timer-bounded-cleaned": {
        "invariant": "cloud invite expiry uses a finite bounded timer that is cleaned up",
        "mutation": "cloud-invite-expiry-timer-unbounded-or-leaked",
        "mutation_why": "mutation leaking or overflowing the expiry timer can expire a replacement token or never expire the old one",
        "expect": {"expiry_timer": True, "timer_cleanup": True},
        "normal": {"expiry_timer": True, "timer_cleanup": True, "events": ("expiry-timer-bounded-and-cleaned",)},
        "mutant": {"expiry_timer": False, "timer_cleanup": False, "events": ("mutation-expiry-timer-leaked",)},
    },
    "cloud-invite-copy-dispatches-exact-token": {
        "invariant": "copying the cloud invite dispatches copied state only for the exact current token",
        "mutation": "cloud-invite-copy-dispatches-stale-token",
        "mutation_why": "mutation copying state onto a stale token hides that the replacement invite was never copied",
        "expect": {"copied_dispatch": True},
        "normal": {"copied_dispatch": True, "events": ("copied-exact-current-token",)},
        "mutant": {"copied_dispatch": False, "events": ("mutation-copied-stale-token",)},
    },
    "fleet-removed-seats-excluded": {
        "invariant": "the agent fleet excludes removed seats",
        "mutation": "fleet-removed-seats-included",
        "mutation_why": "mutation showing removed seats can route the user into revoked assistant access",
        "expect": {"excludes_removed": True, "fleet_rows": ("live-seat",)},
        "normal": {"excludes_removed": True, "fleet_rows": ("live-seat",), "events": ("removed-seats-excluded",)},
        "mutant": {"excludes_removed": False, "fleet_rows": ("live-seat", "removed-seat"), "events": ("mutation-removed-seat-visible",)},
    },
    "fleet-paused-and-idle-precedence": {
        "invariant": "paused seats override work state and missing work state remains idle",
        "mutation": "fleet-workstate-overrides-paused-or-missing-busy",
        "mutation_why": "mutation overriding pause or inventing work state misrepresents whether revoked control is active",
        "expect": {"fleet_rows": ("paused-seat:paused", "no-workstate:idle")},
        "normal": {"fleet_rows": ("paused-seat:paused", "no-workstate:idle"), "events": ("paused-precedes-workstate-idle-default",)},
        "mutant": {"fleet_rows": ("paused-seat:working", "no-workstate:working"), "events": ("mutation-pause-and-idle-broken",)},
    },
    "fleet-source-classification-exact": {
        "invariant": "fleet source classification is cloud only for invite or cloud-agent seats",
        "mutation": "fleet-source-classification-loose",
        "mutation_why": "mutation misclassifying source can send users to the wrong trust and recovery path",
        "expect": {"classification": ("invite:cloud", "cloud-agent:cloud", "local:local")},
        "normal": {"classification": ("invite:cloud", "cloud-agent:cloud", "local:local"), "events": ("source-classification-exact",)},
        "mutant": {"classification": ("invite:local", "cloud-agent:local", "local:cloud"), "events": ("mutation-source-confused",)},
    },
    "fleet-order-severity-then-zh-name": {
        "invariant": "fleet rows sort by decision severity then Chinese locale name",
        "mutation": "fleet-order-arbitrary",
        "mutation_why": "mutation using arbitrary order can hide blocked assistants below idle rows",
        "expect": {"ordering": ("blocked", "needs_review", "working", "paused", "idle", "tie:zh-CN-name")},
        "normal": {"ordering": ("blocked", "needs_review", "working", "paused", "idle", "tie:zh-CN-name"), "events": ("fleet-deterministic-order",)},
        "mutant": {"ordering": ("idle", "paused", "working", "needs_review", "blocked", "tie:insertion"), "events": ("mutation-fleet-order-arbitrary",)},
    },
    "fleet-href-focus-and-seat-exact": {
        "invariant": "fleet links encode the room and use exact review or assistant focus targets",
        "mutation": "fleet-href-focus-or-seat-confused",
        "mutation_why": "mutation confusing focus targets can open the wrong room or seat while a decision is pending",
        "expect": {"href_vector": ("needs_review:/rooms/r?focus=review", "blocked:/rooms/r?focus=assistant&seat=s%2F1", "working:/rooms/r?focus=assistant&seat=s%2F1", "plain:/rooms/r")},
        "normal": {"href_vector": ("needs_review:/rooms/r?focus=review", "blocked:/rooms/r?focus=assistant&seat=s%2F1", "working:/rooms/r?focus=assistant&seat=s%2F1", "plain:/rooms/r"), "events": ("fleet-hrefs-exact",)},
        "mutant": {"href_vector": ("needs_review:/rooms/r?focus=assistant", "blocked:/rooms/r", "working:/rooms/r", "plain:/rooms/r?focus=review"), "events": ("mutation-fleet-hrefs-confused",)},
    },
    "fleet-keyboard-navigation-wraps": {
        "invariant": "fleet keyboard navigation wraps arrows and honors home and end",
        "mutation": "fleet-keyboard-navigation-broken",
        "mutation_why": "mutation breaking keyboard navigation traps keyboard users outside the fleet overview",
        "expect": {"navigation": ("down:next", "right:next", "j:next", "up:previous", "left:previous", "k:previous", "wrap:yes", "home:first", "end:last")},
        "normal": {"navigation": ("down:next", "right:next", "j:next", "up:previous", "left:previous", "k:previous", "wrap:yes", "home:first", "end:last"), "events": ("fleet-keyboard-navigation-exact",)},
        "mutant": {"navigation": ("down:previous", "up:next", "wrap:no", "home:last", "end:first"), "events": ("mutation-fleet-keyboard-broken",)},
    },
    "fleet-return-focus-exact-and-storage-safe": {
        "invariant": "fleet return focus matches the exact seat key consumes it once and tolerates storage failure",
        "mutation": "fleet-return-focus-loose-or-storage-fatal",
        "mutation_why": "mutation loose focus matching or storage failure can hijack focus or break the fleet page",
        "expect": {"return_focus": True, "storage_safe": True},
        "normal": {"return_focus": True, "storage_safe": True, "events": ("exact-return-focus-consumed-storage-safe",)},
        "mutant": {"return_focus": False, "storage_safe": False, "events": ("mutation-return-focus-broken",)},
    },
    "fleet-error-retry-nonblocking": {
        "invariant": "fleet summary errors expose retry without blocking agent setup",
        "mutation": "fleet-error-blocks-setup-or-no-retry",
        "mutation_why": "mutation blocking setup or omitting retry turns a transient summary failure into loss of access management",
        "expect": {"error_nonblocking": True, "retry_available": True},
        "normal": {"error_nonblocking": True, "retry_available": True, "events": ("fleet-error-retry-setup-available",)},
        "mutant": {"error_nonblocking": False, "retry_available": False, "events": ("mutation-fleet-error-blocking",)},
    },
    "approval-selector-attribute-escaped": {
        "invariant": "approval DOM selectors escape backslashes and quotes in item ids",
        "mutation": "approval-selector-attribute-unescaped",
        "mutation_why": "mutation using unescaped ids breaks focus recovery and can select the wrong approval card",
        "expect": {"selector_vector": ("backslash:doubled", "quote:escaped")},
        "normal": {"selector_vector": ("backslash:doubled", "quote:escaped"), "events": ("approval-selectors-escaped",)},
        "mutant": {"selector_vector": ("backslash:raw", "quote:raw"), "events": ("mutation-approval-selector-unescaped",)},
    },
    "approval-reject-requires-confirmation": {
        "invariant": "keyboard approval rejection enters confirmation before scheduling",
        "mutation": "approval-reject-schedules-immediately",
        "mutation_why": "mutation scheduling keyboard rejection immediately removes the protection against destructive keypresses",
        "expect": {"decision_vector": ("first:confirmation-only", "second:scheduled-reject")},
        "normal": {"decision_vector": ("first:confirmation-only", "second:scheduled-reject"), "events": ("reject-confirmed-before-schedule",)},
        "mutant": {"decision_vector": ("first:scheduled-reject",), "events": ("mutation-reject-immediate",)},
    },
    "approval-confirm-mode-keys-and-escape": {
        "invariant": "reject confirmation swallows decision/navigation keys and Escape cancels back to the card",
        "mutation": "approval-confirm-mode-keys-leak-or-escape-lost",
        "mutation_why": "mutation leaking keys or losing Escape can approve while confirming rejection or strand focus",
        "expect": {"keys_swallowed": ("j", "k", "arrowdown", "arrowup", "a"), "escape_cancel": True, "focus_restored": True},
        "normal": {"keys_swallowed": ("j", "k", "arrowdown", "arrowup", "a"), "escape_cancel": True, "focus_restored": True, "events": ("confirm-mode-keys-exact",)},
        "mutant": {"keys_swallowed": (), "escape_cancel": False, "focus_restored": False, "events": ("mutation-confirm-mode-keys-leak",)},
    },
    "approval-shortcuts-gated-by-context": {
        "invariant": "approval shortcuts are disabled for editable composing modal and modified key contexts",
        "mutation": "approval-shortcuts-fire-in-protected-context",
        "mutation_why": "mutation firing in protected contexts can decide approvals while the user types or uses a dialog",
        "expect": {"shortcut_gates": ("editable:off", "composing:off", "modal:off", "modifier:off", "plain:on")},
        "normal": {"shortcut_gates": ("editable:off", "composing:off", "modal:off", "modifier:off", "plain:on"), "events": ("shortcut-context-gates-exact",)},
        "mutant": {"shortcut_gates": ("editable:on", "composing:on", "modal:on", "modifier:on", "plain:on"), "events": ("mutation-shortcuts-protected-context",)},
    },
    "approval-batch-unqueued-and-pruned": {
        "invariant": "batch mode selects only unqueued items and prunes selections that become unselectable",
        "mutation": "approval-batch-admits-queued-or-stale-selection",
        "mutation_why": "mutation batching queued or stale selections can submit one approval twice",
        "expect": {"batch_vector": ("minimum:two-unqueued", "queued:excluded", "stale:pruned")},
        "normal": {"batch_vector": ("minimum:two-unqueued", "queued:excluded", "stale:pruned"), "events": ("batch-selection-exact-and-pruned",)},
        "mutant": {"batch_vector": ("minimum:one", "queued:included", "stale:retained"), "events": ("mutation-batch-stale-or-duplicate",)},
    },
    "approval-batch-submit-clears-and-undo-cancels": {
        "invariant": "batch submission clears selection and undo cancels the pending batch before submit",
        "mutation": "approval-batch-selection-or-undo-broken",
        "mutation_why": "mutation retaining selection or broken undo can repeat a batch or remove the promised escape hatch",
        "expect": {"selection_cleared": True, "undo_cancels": True},
        "normal": {"selection_cleared": True, "undo_cancels": True, "events": ("batch-submit-clear-undo-cancel",)},
        "mutant": {"selection_cleared": False, "undo_cancels": False, "events": ("mutation-batch-repeat-or-no-undo",)},
    },
    "approval-trust-receipt-timer-cleaned": {
        "invariant": "approval trust receipts remain visible for the bounded timer and are cleaned up",
        "mutation": "approval-trust-receipt-timer-leaked",
        "mutation_why": "mutation leaking trust timers can resurrect stale receipts or hide the encrypted-room next step",
        "expect": {"succeeded_visible": True, "receipt_timer": True, "timers_cleaned": True},
        "normal": {"succeeded_visible": True, "receipt_timer": True, "timers_cleaned": True, "events": ("trust-receipt-visible-bounded-cleaned",)},
        "mutant": {"succeeded_visible": False, "receipt_timer": False, "timers_cleaned": False, "events": ("mutation-trust-receipt-lost-or-leaked",)},
    },
    "approval-removed-item-focus-recovery": {
        "invariant": "when an approval leaves the list focus recovers only if it was outside the page",
        "mutation": "approval-removed-item-focus-hijacked-or-lost",
        "mutation_why": "mutation hijacking in-page focus or losing outside focus breaks keyboard approval triage",
        "expect": {"focus_recovery": "next-actionable-or-empty", "focus_only_when_outside_page": True},
        "normal": {"focus_recovery": "next-actionable-or-empty", "focus_only_when_outside_page": True, "events": ("removed-item-focus-recovered-safely",)},
        "mutant": {"focus_recovery": "always-first-or-nowhere", "focus_only_when_outside_page": False, "events": ("mutation-focus-hijacked-or-lost",)},
    },
}


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return (
        f"frontend65[{s.case}, redirect={s.redirect}, rows={s.fleet_rows}, "
        f"decisions={s.decision_vector}, outcome={s.outcome}]"
    )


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
        action="evaluate the Wave 112C frontend auth recovery fleet and approval boundary",
    )
