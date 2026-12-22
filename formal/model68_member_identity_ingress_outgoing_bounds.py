"""Model 68 — member identity cache, room ingress, and outgoing-request boundary.

The cases are terminal production-boundary facts anchored to merged production
source. Mutations remove or reorder exactly the guarded facts; every mutation
must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'member-identity-ingress-outgoing-boundary'

CASE_ORDER = ('identity-limit-safe-positive', 'identity-hit-refreshes-lru', 'identity-empty-lookup-not-cached', 'identity-duplicate-key-refreshed', 'identity-oldest-evicted-at-limit', 'group-env-id-trimmed-priority', 'group-hub-id-fallback', 'group-peers-create-without-ids', 'group-empty-plan-none', 'ingress-seat-unavailable-first', 'ingress-unknown-type-before-channel', 'ingress-nonroom-standalone-by-type', 'ingress-dm-handoff-explicit-enable', 'ingress-dm-handoff-default-drop', 'ingress-missing-bound-group-drop', 'ingress-foreign-conversation-drop', 'ingress-inactive-bound-group-drop', 'ingress-exact-active-bound-group-admit', 'ingress-dm-whitelist-separate-unauthorized-drop', 'outgoing-address-normalized-closed', 'outgoing-self-request-rejected', 'outgoing-scope-closed', 'outgoing-date-range-before-purpose', 'outgoing-purpose-bounded-control-safe', 'outgoing-envelope-uuid-constraints-exact')


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    events: tuple[str, ...] = ()
    facts: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASE_ORDER)


CASES = boundary_cases(CASE_ORDER, {
    'identity-limit-safe-positive': ('the identity cache rejects non-integer zero and negative size limits at construction', ('safe-integer>=1-required', 'invalid-limit-throws'), ('invalid-limit-accepted', 'unbounded-or-broken-cache')),
    'identity-hit-refreshes-lru': ('an identity cache hit deletes and reinserts the key as most recently used before returning it', ('hit', 'delete+set-then-return'), ('hit-without-refresh', 'hot-identity-evicted')),
    'identity-empty-lookup-not-cached': ('an empty identity lookup result is returned without being cached', ('empty-lookup', 'no-cache-write'), ('failure-cached', 'lookup-poisoned')),
    'identity-duplicate-key-refreshed': ('a concurrently resolved duplicate identity key is refreshed before insertion', ('duplicate-key', 'delete-before-set'), ('duplicate-key-stale-order', 'lru-order-corrupt')),
    'identity-oldest-evicted-at-limit': ('identity cache growth evicts oldest entries until size is at most the configured limit', ('size>limit', 'oldest-evicted'), ('size-unbounded', 'memory-growth')),
    'group-env-id-trimmed-priority': ('a nonempty trimmed environment group id wins before Hub or creation fallback', ('env-trimmed', 'source:env-first'), ('whitespace-or-later-source-wins', 'wrong-group-selected')),
    'group-hub-id-fallback': ('a nonempty trimmed Hub group id is used when no environment override exists', ('no-env', 'hub-trimmed-source:hub'), ('hub-id-ignored', 'unnecessary-create-or-none')),
    'group-peers-create-without-ids': ('a peer roster triggers group creation only when neither environment nor Hub group id exists', ('no-env-no-hub', 'peers>0:create'), ('existing-id-or-no-peers-create', 'duplicate-or-empty-group')),
    'group-empty-plan-none': ('with no group ids and no peers the group plan is explicitly none', ('no-ids-no-peers', 'action:none'), ('implicit-create-or-use', 'wrong-room-attached')),
    'ingress-seat-unavailable-first': ('room ingress drops every conversation as seat_unavailable before type or binding evaluation', ('seat-unavailable', 'drop-before-metadata-trust'), ('seat-unavailable-admit', 'paused-or-removed-seat-reads-input')),
    'ingress-unknown-type-before-channel': ('unknown conversation type fails closed before any standalone or room channel is selected', ('isGroup-not-boolean', 'unknown_conversation_type'), ('type-assumed', 'wrong-channel-admitted')),
    'ingress-nonroom-standalone-by-type': ('non-room seats admit only standalone group or DM channels according to exact conversation type', ('not-room-seat', 'standalone-group-or-dm'), ('room-binding-applied', 'foreign-room-input-confused')),
    'ingress-dm-handoff-explicit-enable': ('a room-seat DM is admitted only through the explicit DM handoff enable flag', ('dm+handoff-enabled', 'channel:dm-handoff'), ('dm-admitted-by-default', 'unreviewed-side-channel')),
    'ingress-dm-handoff-default-drop': ('a room-seat DM without the explicit handoff flag drops as dm_handoff_disabled', ('dm+handoff-disabled', 'drop:dm_handoff_disabled'), ('dm-admitted', 'unauthorized-side-channel')),
    'ingress-missing-bound-group-drop': ('a room-seat group drops as no_bound_group when no active group binding exists', ('activeGroupId:null', 'drop:no_bound_group'), ('unbound-group-admitted', 'foreign-group-read')),
    'ingress-foreign-conversation-drop': ('a room-seat group whose conversation id differs from the active binding drops as unbound', ('conversationId!=activeGroupId', 'drop:unbound_conversation'), ('foreign-conversation-admitted', 'cross-room-input')),
    'ingress-inactive-bound-group-drop': ('the exactly bound group must be active true; inactive or unknown activity drops', ('conversationActive!==true', 'drop:inactive_group'), ('inactive-group-admitted', 'removed-seat-input')),
    'ingress-exact-active-bound-group-admit': ('only the exact active bound group is admitted as the bound-group channel', ('same-id+active:true', 'admit:bound-group'), ('loose-id-or-activity', 'wrong-room-admitted')),
    'ingress-dm-whitelist-separate-unauthorized-drop': ('DM handoff authorization uses only its separate sender whitelist and never implicit group membership', ('dm-whitelist-checked', 'unauthorized_dm-on-miss'), ('group-members-authorize-dm', 'lateral-dm-access')),
    'outgoing-address-normalized-closed': ('outgoing request recipients are trimmed lowercased and passed through the closed address validator', ('trim+lowercase', 'isAddress-required'), ('raw-or-invalid-address', 'request-routed-to-wrong-identity')),
    'outgoing-self-request-rejected': ('an outgoing request to the normalized self address is rejected before scope or purpose validation', ('to==self-lowercase', 'self_request'), ('self-request-emitted', 'recursive-or-forged-workflow')),
    'outgoing-scope-closed': ('outgoing request scopes must be members of the closed known-scope enum', ('scope-in-known-scopes', 'otherwise-unknown_scope'), ('arbitrary-scope-emitted', 'capability-confusion')),
    'outgoing-date-range-before-purpose': ('date range validation happens before purpose length or text validation', ('constraints-formed', 'isDateRange-before-purpose'), ('purpose-first-or-range-skipped', 'invalid-calendar-request-emitted')),
    'outgoing-purpose-bounded-control-safe': ('outgoing purposes are trimmed bounded to 280 characters and rejected by the bounded-text control check', ('purpose<=280', 'isBoundedText-required'), ('oversize-or-control-text-emitted', 'wire-or-log-shape-confusion')),
    'outgoing-envelope-uuid-constraints-exact': ('a valid outgoing request envelope carries a fresh UUID exact recipient scope purpose and date constraints', ('randomUUID', 'exact-to-scope-purpose-constraints'), ('reused-or-missing-fields', 'replay-or-cross-request-confusion')),
})


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return f"model68[{s.case}, facts={s.facts}, outcome={s.outcome}]"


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
        action="commit the modeled Wave 125A production boundary",
    )
