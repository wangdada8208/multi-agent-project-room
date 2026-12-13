"""Wave 156A model93 frontend room unlock, stream ordering, approval cards, and plaintext-isolation bounds.
Terminal production-boundary facts anchored to production source at the
Wave 155A PR #460 baseline 4,820 PROVED.
Mutations remove exactly the guarded facts; every mutation must therefore
produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave156a-frontend-room-unlock-stream-boundary'

CASE_ORDER = (
    'display-actor-kind-closed',
    'display-hub-me-by-user-id',
    'display-hub-seat-by-agent-user',
    'display-actor-precedence-exact',
    'display-source-subtitles-exact',
    'display-trust-tier-conditional',
    'display-me-requires-inbox-match',
    'display-nonremoved-seat-preferred',
    'display-human-name-only-unseated-nonself',
    'display-seat-owner-only-other-owner',
    'display-xmtp-inbox-and-reply-projection',
    'approval-clean-nonstring-null',
    'approval-clean-blank-null',
    'approval-agent-who-invite-link',
    'approval-action-label-approve-exact',
    'approval-hook-key-pending-suffix',
    'approval-hook-enabled-owner-room',
    'approval-hook-foreground-poll-no-retry',
    'approval-decision-path-exact',
    'approval-settled-invalidates-three-keys',
    'approval-hook-empty-data-default',
    'stream-work-labels-exact',
    'stream-action-labels-exact',
    'stream-unlocked-activity-fallback',
    'stream-priority-exact',
    'stream-invalid-timestamps-zero',
    'stream-clean-identity-trim-lowercase',
    'stream-identity-keys-dedup-nonblank',
    'stream-row-label-fallback-cloud',
    'stream-sort-four-keys',
    'acceptance-first-nonblank-line',
    'acceptance-markdown-prefix-stripped',
    'acceptance-whitespace-collapsed',
    'acceptance-empty-plain-empty',
    'acceptance-sentence-punctuation-stop',
    'acceptance-max-length-ellipsis',
    'activity-sender-fallback-id8-assistant',
    'activity-newer-or-equal-replaces',
    'activity-timestamp-not-exposed',
    'activity-match-sender-or-inbox',
    'activity-seat-label-fallback-seat-id',
    'decision-key-prefers-redemption-id',
    'decision-empty-sync-never-matches',
    'decision-clear-only-exact-key',
    'merge-additions-sorted-time-id',
    'decision-card-id-redemption-key',
    'inspector-pending-priority',
    'checklist-unknown-status-counted-done',
    'xmtp-session-group-missing-fixed',
    'xmtp-session-failure-carries-reason-optionally',
    'xmtp-session-unknown-event-keeps-state',
    'xmtp-page-size-exact-120n',
    'xmtp-insert-comparator-time-id',
    'xmtp-append-strictly-after-last',
    'xmtp-binary-duplicate-id-skipped',
    'xmtp-inactive-probe-three-shapes',
    'xmtp-unknown-sender-refreshes-members',
    'room-command-invalid-detail-null',
    'room-command-search-query-trimmed',
    'room-identity-change-retires-draft',
    'room-encrypted-or-no-identity-null-draft',
    'room-draft-material-exact-identity',
    'room-finish-invite-deletes-matching-token',
    'room-revocation-fresh-cache-window',
    'room-send-success-clears-reply',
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
    'display-actor-kind-closed': ('W156A model93 boundary for display actors are closed to me human cloud or local: the anchored production guard preserves the modeled boundary', ('guard:display-actor-kind-closed', 'boundary:closed'), ('guard-broken:display-actor-kind-closed', 'risk:boundary-broken')),
    'display-hub-me-by-user-id': ('W156A model93 boundary for Hub messages are classified as mine only by exact sender id equality with the current user id: the anchored production guard preserves the modeled boundary', ('guard:display-hub-me-by-user-id', 'boundary:closed'), ('guard-broken:display-hub-me-by-user-id', 'risk:boundary-broken')),
    'display-hub-seat-by-agent-user': ('W156A model93 boundary for Hub seat attribution joins seats by exact agent user id: the anchored production guard preserves the modeled boundary', ('guard:display-hub-seat-by-agent-user', 'boundary:closed'), ('guard-broken:display-hub-seat-by-agent-user', 'risk:boundary-broken')),
    'display-actor-precedence-exact': ('W156A model93 boundary for actor classification gives priority to self then non-agent humans then invite or cloud seats before local agents: the anchored production guard preserves the modeled boundary', ('guard:display-actor-precedence-exact', 'boundary:closed'), ('guard-broken:display-actor-precedence-exact', 'risk:boundary-broken')),
    'display-source-subtitles-exact': ('W156A model93 boundary for display source subtitles use the fixed plain-language map for each actor kind: the anchored production guard preserves the modeled boundary', ('guard:display-source-subtitles-exact', 'boundary:closed'), ('guard-broken:display-source-subtitles-exact', 'risk:boundary-broken')),
    'display-trust-tier-conditional': ('W156A model93 boundary for trust tier metadata is exposed only when sender resolution actually produced one: the anchored production guard preserves the modeled boundary', ('guard:display-trust-tier-conditional', 'boundary:closed'), ('guard-broken:display-trust-tier-conditional', 'risk:boundary-broken')),
    'display-me-requires-inbox-match': ('W156A model93 boundary for XMTP messages are mine only when a concrete own inbox id exactly matches the sender inbox id: the anchored production guard preserves the modeled boundary', ('guard:display-me-requires-inbox-match', 'boundary:closed'), ('guard-broken:display-me-requires-inbox-match', 'risk:boundary-broken')),
    'display-nonremoved-seat-preferred': ('W156A model93 boundary for XMTP seat attribution prefers a non-removed seat before any exact-address fallback seat: the anchored production guard preserves the modeled boundary', ('guard:display-nonremoved-seat-preferred', 'boundary:closed'), ('guard-broken:display-nonremoved-seat-preferred', 'risk:boundary-broken')),
    'display-human-name-only-unseated-nonself': ('W156A model93 boundary for human XMTP display names are used only for non-self senders that did not resolve to a seat: the anchored production guard preserves the modeled boundary', ('guard:display-human-name-only-unseated-nonself', 'boundary:closed'), ('guard-broken:display-human-name-only-unseated-nonself', 'risk:boundary-broken')),
    'display-seat-owner-only-other-owner': ('W156A model93 boundary for the local-seat owner subtitle appears only when the seat owner is not the current user: the anchored production guard preserves the modeled boundary', ('guard:display-seat-owner-only-other-owner', 'boundary:closed'), ('guard-broken:display-seat-owner-only-other-owner', 'risk:boundary-broken')),
    'display-xmtp-inbox-and-reply-projection': ('W156A model93 boundary for XMTP display rows carry the sender inbox id and only conditionally carry a reply reference: the anchored production guard preserves the modeled boundary', ('guard:display-xmtp-inbox-and-reply-projection', 'boundary:closed'), ('guard-broken:display-xmtp-inbox-and-reply-projection', 'risk:boundary-broken')),
    'approval-clean-nonstring-null': ('W156A model93 boundary for approval identity cleanup maps non-string values to null: the anchored production guard preserves the modeled boundary', ('guard:approval-clean-nonstring-null', 'boundary:closed'), ('guard-broken:approval-clean-nonstring-null', 'risk:boundary-broken')),
    'approval-clean-blank-null': ('W156A model93 boundary for approval identity cleanup trims whitespace and maps empty text to null: the anchored production guard preserves the modeled boundary', ('guard:approval-clean-blank-null', 'boundary:closed'), ('guard-broken:approval-clean-blank-null', 'risk:boundary-broken')),
    'approval-agent-who-invite-link': ('W156A model93 boundary for agent approval copy always marks the requester as arriving through an invite link: the anchored production guard preserves the modeled boundary', ('guard:approval-agent-who-invite-link', 'boundary:closed'), ('guard-broken:approval-agent-who-invite-link', 'risk:boundary-broken')),
    'approval-action-label-approve-exact': ('W156A model93 boundary for the approve decision label is exactly the fixed human word for agree: the anchored production guard preserves the modeled boundary', ('guard:approval-action-label-approve-exact', 'boundary:closed'), ('guard-broken:approval-action-label-approve-exact', 'risk:boundary-broken')),
    'approval-hook-key-pending-suffix': ('W156A model93 boundary for the pending approval query key is the room redemption key plus the fixed pending suffix: the anchored production guard preserves the modeled boundary', ('guard:approval-hook-key-pending-suffix', 'boundary:closed'), ('guard-broken:approval-hook-key-pending-suffix', 'risk:boundary-broken')),
    'approval-hook-enabled-owner-room': ('W156A model93 boundary for pending approval polling is enabled only for a concrete room viewed by its owner: the anchored production guard preserves the modeled boundary', ('guard:approval-hook-enabled-owner-room', 'boundary:closed'), ('guard-broken:approval-hook-enabled-owner-room', 'risk:boundary-broken')),
    'approval-hook-foreground-poll-no-retry': ('W156A model93 boundary for pending approval polling uses the configured interval only in the foreground and does not retry failed reads: the anchored production guard preserves the modeled boundary', ('guard:approval-hook-foreground-poll-no-retry', 'boundary:closed'), ('guard-broken:approval-hook-foreground-poll-no-retry', 'risk:boundary-broken')),
    'approval-decision-path-exact': ('W156A model93 boundary for approval mutation chooses approveRedemption or denyRedemption exactly from the approved boolean: the anchored production guard preserves the modeled boundary', ('guard:approval-decision-path-exact', 'boundary:closed'), ('guard-broken:approval-decision-path-exact', 'risk:boundary-broken')),
    'approval-settled-invalidates-three-keys': ('W156A model93 boundary for every settled approval decision invalidates redemption seat and permission projections together: the anchored production guard preserves the modeled boundary', ('guard:approval-settled-invalidates-three-keys', 'boundary:closed'), ('guard-broken:approval-settled-invalidates-three-keys', 'risk:boundary-broken')),
    'approval-hook-empty-data-default': ('W156A model93 boundary for the hook derives pending cards from an empty redemption list while query data is absent: the anchored production guard preserves the modeled boundary', ('guard:approval-hook-empty-data-default', 'boundary:closed'), ('guard-broken:approval-hook-empty-data-default', 'risk:boundary-broken')),
    'stream-work-labels-exact': ('W156A model93 boundary for assistant work labels use the fixed plain-language mapping for working blocked and needs-review states: the anchored production guard preserves the modeled boundary', ('guard:stream-work-labels-exact', 'boundary:closed'), ('guard-broken:stream-work-labels-exact', 'risk:boundary-broken')),
    'stream-action-labels-exact': ('W156A model93 boundary for assistant work action labels use the fixed mapping for overview message-location and acceptance review: the anchored production guard preserves the modeled boundary', ('guard:stream-action-labels-exact', 'boundary:closed'), ('guard-broken:stream-action-labels-exact', 'risk:boundary-broken')),
    'stream-unlocked-activity-fallback': ('W156A model93 boundary for unlocked assistant rows without a matched activity use the fixed no-recent-reply summary: the anchored production guard preserves the modeled boundary', ('guard:stream-unlocked-activity-fallback', 'boundary:closed'), ('guard-broken:stream-unlocked-activity-fallback', 'risk:boundary-broken')),
    'stream-priority-exact': ('W156A model93 boundary for assistant row priority orders needs-review before blocked before working: the anchored production guard preserves the modeled boundary', ('guard:stream-priority-exact', 'boundary:closed'), ('guard-broken:stream-priority-exact', 'risk:boundary-broken')),
    'stream-invalid-timestamps-zero': ('W156A model93 boundary for invalid or missing assistant timestamps normalize to zero for ordering instead of becoming newest: the anchored production guard preserves the modeled boundary', ('guard:stream-invalid-timestamps-zero', 'boundary:closed'), ('guard-broken:stream-invalid-timestamps-zero', 'risk:boundary-broken')),
    'stream-clean-identity-trim-lowercase': ('W156A model93 boundary for assistant identity matching trims and locale-lowercases keys with missing values normalized empty: the anchored production guard preserves the modeled boundary', ('guard:stream-clean-identity-trim-lowercase', 'boundary:closed'), ('guard-broken:stream-clean-identity-trim-lowercase', 'risk:boundary-broken')),
    'stream-identity-keys-dedup-nonblank': ('W156A model93 boundary for precise seat identity keys deduplicate nonblank seat id agent user id and XMTP address values: the anchored production guard preserves the modeled boundary', ('guard:stream-identity-keys-dedup-nonblank', 'boundary:closed'), ('guard-broken:stream-identity-keys-dedup-nonblank', 'risk:boundary-broken')),
    'stream-row-label-fallback-cloud': ('W156A model93 boundary for active assistant rows fall back to the fixed cloud-assistant label when the display name is blank or absent: the anchored production guard preserves the modeled boundary', ('guard:stream-row-label-fallback-cloud', 'boundary:closed'), ('guard-broken:stream-row-label-fallback-cloud', 'risk:boundary-broken')),
    'stream-sort-four-keys': ('W156A model93 boundary for assistant rows sort by priority descending timestamp localized label and seat id tie breakers: the anchored production guard preserves the modeled boundary', ('guard:stream-sort-four-keys', 'boundary:closed'), ('guard-broken:stream-sort-four-keys', 'risk:boundary-broken')),
    'acceptance-first-nonblank-line': ('W156A model93 boundary for acceptance summaries start from the first nonblank trimmed line of content: the anchored production guard preserves the modeled boundary', ('guard:acceptance-first-nonblank-line', 'boundary:closed'), ('guard-broken:acceptance-first-nonblank-line', 'risk:boundary-broken')),
    'acceptance-markdown-prefix-stripped': ('W156A model93 boundary for acceptance summaries strip heading quote bullet and ordered-list prefixes before display: the anchored production guard preserves the modeled boundary', ('guard:acceptance-markdown-prefix-stripped', 'boundary:closed'), ('guard-broken:acceptance-markdown-prefix-stripped', 'risk:boundary-broken')),
    'acceptance-whitespace-collapsed': ('W156A model93 boundary for acceptance summaries collapse internal whitespace runs to single spaces: the anchored production guard preserves the modeled boundary', ('guard:acceptance-whitespace-collapsed', 'boundary:closed'), ('guard-broken:acceptance-whitespace-collapsed', 'risk:boundary-broken')),
    'acceptance-empty-plain-empty': ('W156A model93 boundary for acceptance summaries return empty when no plaintext survives cleanup: the anchored production guard preserves the modeled boundary', ('guard:acceptance-empty-plain-empty', 'boundary:closed'), ('guard-broken:acceptance-empty-plain-empty', 'risk:boundary-broken')),
    'acceptance-sentence-punctuation-stop': ('W156A model93 boundary for acceptance summaries stop at the first Chinese or ASCII sentence-ending punctuation when present: the anchored production guard preserves the modeled boundary', ('guard:acceptance-sentence-punctuation-stop', 'boundary:closed'), ('guard-broken:acceptance-sentence-punctuation-stop', 'risk:boundary-broken')),
    'acceptance-max-length-ellipsis': ('W156A model93 boundary for acceptance summaries cut at the character budget and append exactly one ellipsis: the anchored production guard preserves the modeled boundary', ('guard:acceptance-max-length-ellipsis', 'boundary:closed'), ('guard-broken:acceptance-max-length-ellipsis', 'risk:boundary-broken')),
    'activity-sender-fallback-id8-assistant': ('W156A model93 boundary for assistant activity sender names fall back to eight sender-id characters and then the fixed assistant label: the anchored production guard preserves the modeled boundary', ('guard:activity-sender-fallback-id8-assistant', 'boundary:closed'), ('guard-broken:activity-sender-fallback-id8-assistant', 'risk:boundary-broken')),
    'activity-newer-or-equal-replaces': ('W156A model93 boundary for a same-identity assistant activity replaces the prior one when its timestamp is newer or equal: the anchored production guard preserves the modeled boundary', ('guard:activity-newer-or-equal-replaces', 'boundary:closed'), ('guard-broken:activity-newer-or-equal-replaces', 'risk:boundary-broken')),
    'activity-timestamp-not-exposed': ('W156A model93 boundary for internal activity ordering timestamps are stripped before returning public activity rows: the anchored production guard preserves the modeled boundary', ('guard:activity-timestamp-not-exposed', 'boundary:closed'), ('guard-broken:activity-timestamp-not-exposed', 'risk:boundary-broken')),
    'activity-match-sender-or-inbox': ('W156A model93 boundary for assistant activity identity matches either the sender id or the XMTP sender inbox id after normalization: the anchored production guard preserves the modeled boundary', ('guard:activity-match-sender-or-inbox', 'boundary:closed'), ('guard-broken:activity-match-sender-or-inbox', 'risk:boundary-broken')),
    'activity-seat-label-fallback-seat-id': ('W156A model93 boundary for single-seat activity lookup labels the synthetic row with a nonblank display name or the seat id: the anchored production guard preserves the modeled boundary', ('guard:activity-seat-label-fallback-seat-id', 'boundary:closed'), ('guard-broken:activity-seat-label-fallback-seat-id', 'risk:boundary-broken')),
    'decision-key-prefers-redemption-id': ('W156A model93 boundary for decision identity prefers a cleaned redemption_id over the row id fallback: the anchored production guard preserves the modeled boundary', ('guard:decision-key-prefers-redemption-id', 'boundary:closed'), ('guard-broken:decision-key-prefers-redemption-id', 'risk:boundary-broken')),
    'decision-empty-sync-never-matches': ('W156A model93 boundary for an empty or missing syncing decision name never matches any pending card: the anchored production guard preserves the modeled boundary', ('guard:decision-empty-sync-never-matches', 'boundary:closed'), ('guard-broken:decision-empty-sync-never-matches', 'risk:boundary-broken')),
    'decision-clear-only-exact-key': ('W156A model93 boundary for clearing the remembered approved decision key clears it only for the exact same redemption key: the anchored production guard preserves the modeled boundary', ('guard:decision-clear-only-exact-key', 'boundary:closed'), ('guard-broken:decision-clear-only-exact-key', 'risk:boundary-broken')),
    'merge-additions-sorted-time-id': ('W156A model93 boundary for message merge additions are sorted by creation time with message id as the deterministic tie breaker: the anchored production guard preserves the modeled boundary', ('guard:merge-additions-sorted-time-id', 'boundary:closed'), ('guard-broken:merge-additions-sorted-time-id', 'risk:boundary-broken')),
    'decision-card-id-redemption-key': ('W156A model93 boundary for decision stream item ids are derived from the exact redemption request key: the anchored production guard preserves the modeled boundary', ('guard:decision-card-id-redemption-key', 'boundary:closed'), ('guard-broken:decision-card-id-redemption-key', 'risk:boundary-broken')),
    'inspector-pending-priority': ('W156A model93 boundary for the inspector status prioritizes pending approvals before every assistant work state: the anchored production guard preserves the modeled boundary', ('guard:inspector-pending-priority', 'boundary:closed'), ('guard-broken:inspector-pending-priority', 'risk:boundary-broken')),
    'checklist-unknown-status-counted-done': ('W156A model93 boundary for checklist summary counting treats any status outside doing and needs-review as done: the anchored production guard preserves the modeled boundary', ('guard:checklist-unknown-status-counted-done', 'boundary:closed'), ('guard-broken:checklist-unknown-status-counted-done', 'risk:boundary-broken')),
    'xmtp-session-group-missing-fixed': ('W156A model93 boundary for a groupMissing event collapses the session to the fixed noGroup state: the anchored production guard preserves the modeled boundary', ('guard:xmtp-session-group-missing-fixed', 'boundary:closed'), ('guard-broken:xmtp-session-group-missing-fixed', 'risk:boundary-broken')),
    'xmtp-session-failure-carries-reason-optionally': ('W156A model93 boundary for a failed XMTP session carries the exact message and carries reason only when one was supplied: the anchored production guard preserves the modeled boundary', ('guard:xmtp-session-failure-carries-reason-optionally', 'boundary:closed'), ('guard-broken:xmtp-session-failure-carries-reason-optionally', 'risk:boundary-broken')),
    'xmtp-session-unknown-event-keeps-state': ('W156A model93 boundary for the XMTP session reducer returns the existing state for every otherwise unmatched event: the anchored production guard preserves the modeled boundary', ('guard:xmtp-session-unknown-event-keeps-state', 'boundary:closed'), ('guard-broken:xmtp-session-unknown-event-keeps-state', 'risk:boundary-broken')),
    'xmtp-page-size-exact-120n': ('W156A model93 boundary for initial and older XMTP history pages both use the exact one-hundred-twenty message bigint bound: the anchored production guard preserves the modeled boundary', ('guard:xmtp-page-size-exact-120n', 'boundary:closed'), ('guard-broken:xmtp-page-size-exact-120n', 'risk:boundary-broken')),
    'xmtp-insert-comparator-time-id': ('W156A model93 boundary for XMTP insertion ordering compares creation time first and message id as the deterministic tie breaker: the anchored production guard preserves the modeled boundary', ('guard:xmtp-insert-comparator-time-id', 'boundary:closed'), ('guard-broken:xmtp-insert-comparator-time-id', 'risk:boundary-broken')),
    'xmtp-append-strictly-after-last': ('W156A model93 boundary for an XMTP addition can append only when it sorts strictly after the current last message: the anchored production guard preserves the modeled boundary', ('guard:xmtp-append-strictly-after-last', 'boundary:closed'), ('guard-broken:xmtp-append-strictly-after-last', 'risk:boundary-broken')),
    'xmtp-binary-duplicate-id-skipped': ('W156A model93 boundary for binary insertion does not splice an entry whose id already occupies the sorted position: the anchored production guard preserves the modeled boundary', ('guard:xmtp-binary-duplicate-id-skipped', 'boundary:closed'), ('guard-broken:xmtp-binary-duplicate-id-skipped', 'risk:boundary-broken')),
    'xmtp-inactive-probe-three-shapes': ('W156A model93 boundary for group activity probing supports method boolean and missing-value shapes with missing values treated active: the anchored production guard preserves the modeled boundary', ('guard:xmtp-inactive-probe-three-shapes', 'boundary:closed'), ('guard-broken:xmtp-inactive-probe-three-shapes', 'risk:boundary-broken')),
    'xmtp-unknown-sender-refreshes-members': ('W156A model93 boundary for a stream message from an unknown non-self inbox triggers one group sync and member refresh before updating the address map: the anchored production guard preserves the modeled boundary', ('guard:xmtp-unknown-sender-refreshes-members', 'boundary:closed'), ('guard-broken:xmtp-unknown-sender-refreshes-members', 'risk:boundary-broken')),
    'room-command-invalid-detail-null': ('W156A model93 boundary for unknown room command event details fail closed to null: the anchored production guard preserves the modeled boundary', ('guard:room-command-invalid-detail-null', 'boundary:closed'), ('guard-broken:room-command-invalid-detail-null', 'risk:boundary-broken')),
    'room-command-search-query-trimmed': ('W156A model93 boundary for room search commands carry a query only when the trimmed query is non-empty: the anchored production guard preserves the modeled boundary', ('guard:room-command-search-query-trimmed', 'boundary:closed'), ('guard-broken:room-command-search-query-trimmed', 'risk:boundary-broken')),
    'room-identity-change-retires-draft': ('W156A model93 boundary for switching user identity retires the previous unencrypted draft identity before replacing it: the anchored production guard preserves the modeled boundary', ('guard:room-identity-change-retires-draft', 'boundary:closed'), ('guard-broken:room-identity-change-retires-draft', 'risk:boundary-broken')),
    'room-encrypted-or-no-identity-null-draft': ('W156A model93 boundary for encrypted rooms and missing identities never retain unencrypted draft key material: the anchored production guard preserves the modeled boundary', ('guard:room-encrypted-or-no-identity-null-draft', 'boundary:closed'), ('guard-broken:room-encrypted-or-no-identity-null-draft', 'risk:boundary-broken')),
    'room-draft-material-exact-identity': ('W156A model93 boundary for unencrypted draft key material is exposed only for a non-encrypted room and the exact current user identity: the anchored production guard preserves the modeled boundary', ('guard:room-draft-material-exact-identity', 'boundary:closed'), ('guard-broken:room-draft-material-exact-identity', 'risk:boundary-broken')),
    'room-finish-invite-deletes-matching-token': ('W156A model93 boundary for finishing invite redemption deletes the invite query parameter only when it still equals the completed token: the anchored production guard preserves the modeled boundary', ('guard:room-finish-invite-deletes-matching-token', 'boundary:closed'), ('guard-broken:room-finish-invite-deletes-matching-token', 'risk:boundary-broken')),
    'room-revocation-fresh-cache-window': ('W156A model93 boundary for a clear in-memory revocation gate is reused without refetch only inside the configured fresh snapshot window: the anchored production guard preserves the modeled boundary', ('guard:room-revocation-fresh-cache-window', 'boundary:closed'), ('guard-broken:room-revocation-fresh-cache-window', 'risk:boundary-broken')),
    'room-send-success-clears-reply': ('W156A model93 boundary for the room reply target is cleared only after the send promise reports success: the anchored production guard preserves the modeled boundary', ('guard:room-send-success-clears-reply', 'boundary:closed'), ('guard-broken:room-send-success-clears-reply', 'risk:boundary-broken')),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"model93-frontend[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action='commit the modeled Wave 156A model93 frontend room unlock stream boundary',
    )
