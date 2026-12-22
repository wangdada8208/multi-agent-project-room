"""Model 72 — frontend encrypted room lock focus and zero plaintext boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'frontend-e2ee-lock-focus-zero-plaintext-boundary'

CASE_ORDER = ('plaintext-visible-requires-ready-key-client', 'display-hidden-returns-no-messages', 'raw-history-visible-only-same-group', 'inbox-addresses-visible-only-same-group', 'lock-clears-all-plaintext-caches', 'invalidation-invokes-plaintext-cleanup', 'lock-cleanup-before-key-lock', 'search-blocked-while-plaintext-hidden', 'room-lock-command-uses-composite-lock', 'clear-generation-clears-history-addresses', 'missing-unlock-visibility-clears-history', 'entries-filtered-exact-conversation', 'checklist-envelopes-intercepted-before-display', 'duplicate-message-ids-suppressed', 'attachment-payload-stripped-from-display-text', 'attachment-cache-clear-empties-payloads', 'room-switch-resets-scroll-measurements', 'attachment-focus-requires-room-and-id', 'preview-close-aborts-unsubscribes-revokes', 'download-name-sanitized-url-revoked')


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    events: tuple[str, ...] = ()
    facts: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASE_ORDER)


CASES = boundary_cases(CASE_ORDER, {
    'plaintext-visible-requires-ready-key-client': ('XMTP plaintext visibility requires encryption client key material and ready session together', ('guard:plaintext-visible-requires-ready-key-client', 'boundary:closed'), ('guard-broken:plaintext-visible-requires-ready-key-client', 'risk:plaintext-visible-requires-ready-key-client-boundary-broken')),
    'display-hidden-returns-no-messages': ('encrypted display derivation returns no messages while plaintext is hidden', ('guard:display-hidden-returns-no-messages', 'boundary:closed'), ('guard-broken:display-hidden-returns-no-messages', 'risk:display-hidden-returns-no-messages-boundary-broken')),
    'raw-history-visible-only-same-group': ('raw XMTP history is exposed only while visible and only for its own group', ('guard:raw-history-visible-only-same-group', 'boundary:closed'), ('guard-broken:raw-history-visible-only-same-group', 'risk:raw-history-visible-only-same-group-boundary-broken')),
    'inbox-addresses-visible-only-same-group': ('inbox address maps are exposed only while visible and only for their own group', ('guard:inbox-addresses-visible-only-same-group', 'boundary:closed'), ('guard-broken:inbox-addresses-visible-only-same-group', 'risk:inbox-addresses-visible-only-same-group-boundary-broken')),
    'lock-clears-all-plaintext-caches': ('room lock cleanup clears chunk transfers attachment payloads XMTP history reply target and search', ('guard:lock-clears-all-plaintext-caches', 'boundary:closed'), ('guard-broken:lock-clears-all-plaintext-caches', 'risk:lock-clears-all-plaintext-caches-boundary-broken')),
    'invalidation-invokes-plaintext-cleanup': ('session invalidation subscribes the same plaintext cleanup path', ('guard:invalidation-invokes-plaintext-cleanup', 'boundary:closed'), ('guard-broken:invalidation-invokes-plaintext-cleanup', 'risk:invalidation-invokes-plaintext-cleanup-boundary-broken')),
    'lock-cleanup-before-key-lock': ('the workspace lock clears plaintext copies before locking key material', ('guard:lock-cleanup-before-key-lock', 'boundary:closed'), ('guard-broken:lock-cleanup-before-key-lock', 'risk:lock-cleanup-before-key-lock-boundary-broken')),
    'search-blocked-while-plaintext-hidden': ('encrypted room search cannot be opened while plaintext is hidden', ('guard:search-blocked-while-plaintext-hidden', 'boundary:closed'), ('guard-broken:search-blocked-while-plaintext-hidden', 'risk:search-blocked-while-plaintext-hidden-boundary-broken')),
    'room-lock-command-uses-composite-lock': ('the room.lock composer command uses the composite plaintext-clearing lock path', ('guard:room-lock-command-uses-composite-lock', 'boundary:closed'), ('guard-broken:room-lock-command-uses-composite-lock', 'risk:room-lock-command-uses-composite-lock-boundary-broken')),
    'clear-generation-clears-history-addresses': ('clearing XMTP messages increments the generation and clears attachment history and address state', ('guard:clear-generation-clears-history-addresses', 'boundary:closed'), ('guard-broken:clear-generation-clears-history-addresses', 'risk:clear-generation-clears-history-addresses-boundary-broken')),
    'missing-unlock-visibility-clears-history': ('loss of client group key or plaintext visibility clears retained XMTP history', ('guard:missing-unlock-visibility-clears-history', 'boundary:closed'), ('guard-broken:missing-unlock-visibility-clears-history', 'risk:missing-unlock-visibility-clears-history-boundary-broken')),
    'entries-filtered-exact-conversation': ('decoded XMTP messages are accepted only for the exact active conversation id', ('guard:entries-filtered-exact-conversation', 'boundary:closed'), ('guard-broken:entries-filtered-exact-conversation', 'risk:entries-filtered-exact-conversation-boundary-broken')),
    'checklist-envelopes-intercepted-before-display': ('room checklist envelopes are consumed by checklist state and never enter message display', ('guard:checklist-envelopes-intercepted-before-display', 'boundary:closed'), ('guard-broken:checklist-envelopes-intercepted-before-display', 'risk:checklist-envelopes-intercepted-before-display-boundary-broken')),
    'duplicate-message-ids-suppressed': ('duplicate XMTP message ids are suppressed before entering visible history', ('guard:duplicate-message-ids-suppressed', 'boundary:closed'), ('guard-broken:duplicate-message-ids-suppressed', 'risk:duplicate-message-ids-suppressed-boundary-broken')),
    'attachment-payload-stripped-from-display-text': ('encrypted attachment payloads are removed from display text and retained only by message id', ('guard:attachment-payload-stripped-from-display-text', 'boundary:closed'), ('guard-broken:attachment-payload-stripped-from-display-text', 'risk:attachment-payload-stripped-from-display-text-boundary-broken')),
    'attachment-cache-clear-empties-payloads': ('clearing encrypted attachment messages empties the payload cache', ('guard:attachment-cache-clear-empties-payloads', 'boundary:closed'), ('guard-broken:attachment-cache-clear-empties-payloads', 'risk:attachment-cache-clear-empties-payloads-boundary-broken')),
    'room-switch-resets-scroll-measurements': ('switching rooms resets scroll measurements highlights and unread jump state', ('guard:room-switch-resets-scroll-measurements', 'boundary:closed'), ('guard-broken:room-switch-resets-scroll-measurements', 'risk:room-switch-resets-scroll-measurements-boundary-broken')),
    'attachment-focus-requires-room-and-id': ('attachment focus events open only the matching room and attachment id', ('guard:attachment-focus-requires-room-and-id', 'boundary:closed'), ('guard-broken:attachment-focus-requires-room-and-id', 'risk:attachment-focus-requires-room-and-id-boundary-broken')),
    'preview-close-aborts-unsubscribes-revokes': ('closing attachment preview aborts decryption unsubscribes reception and revokes object URLs', ('guard:preview-close-aborts-unsubscribes-revokes', 'boundary:closed'), ('guard-broken:preview-close-aborts-unsubscribes-revokes', 'risk:preview-close-aborts-unsubscribes-revokes-boundary-broken')),
    'download-name-sanitized-url-revoked': ('attachment downloads use sanitized names and revoke temporary object URLs', ('guard:download-name-sanitized-url-revoked', 'boundary:closed'), ('guard-broken:download-name-sanitized-url-revoked', 'risk:download-name-sanitized-url-revoked-boundary-broken')),
})


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return f"model72[{s.case}, facts={s.facts}, outcome={s.outcome}]"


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
        action="commit the modeled Wave 129A production boundary",
    )
