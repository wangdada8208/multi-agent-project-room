"""Wave 156A model93 backend chat permissions, realtime routing, delivery, and role-transition bounds.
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

MODEL = 'wave156a-backend-chat-permissions-boundary'

CASE_ORDER = (
    'invite-username-wire-cap',
    'update-role-closed-wire',
    'bind-extra-keys-forbidden',
    'bind-address-exact-42',
    'bind-nonce-cap-128',
    'bind-signature-cap-10-200',
    'confirm-extra-keys-forbidden',
    'confirm-target-address-cap-42',
    'confirm-group-validator-called',
    'revocation-view-confirm-time-iso-or-null',
    'list-permissions-requires-viewer',
    'list-permissions-stable-member-order',
    'list-permissions-user-projection',
    'list-revocations-requires-viewer',
    'list-revocations-stable-order',
    'confirm-room-lock-before-owner',
    'confirm-owner-before-row-load',
    'confirm-attestation-before-commit',
    'invite-missing-user-404',
    'invite-row-records-inviter',
    'role-missing-member-404',
    'owner-count-only-owner-demotion',
    'remove-live-seats-only',
    'remove-intent-collection-before-delete',
    'bind-normalize-before-signed-nonce',
    'bind-conflict-rollback-409',
    'permission-role-hierarchy-exact',
    'room-access-outerjoin-user-scoped',
    'permission-created-at-iso-projection',
    'delivery-denied-attempt-echo-bounded',
    'receive-unicode-error-invalid-frame',
    'agent-slug-whitespace-casefold',
    'active-presence-lease-and-role',
    'active-agent-names-three-sources',
    'hidden-task-marker-ids-only',
    'agent-channel-created-inactive-hub',
    'mention-broadcast-after-commit',
    'cancel-owner-or-source-member',
    'cancel-frames-after-commit',
    'cancel-terminal-already-finalized',
    'authenticated-sender-name-by-type',
    'batch-human-session-id-required',
    'batch-room-transport-pinned',
    'identify-authenticated-identity',
    'typing-owner-member-only',
    'agent-reply-requires-task-target',
    'agent-valid-source-human-member',
    'agent-message-kind-report-fallback',
    'message-ack-key-id-room-seq',
    'replayed-message-no-mention',
    'ws-error-details-suppressed',
    'delivery-lease-seconds-exact-60',
    'delivery-page-size-exact-50',
    'delivery-batch-drops-null-tasks',
    'delivery-empty-batch-no-reads',
    'delivery-permission-map-room-user',
    'validate-missing-task-denied',
    'create-delivery-binds-source-room-agent',
    'create-delivery-appends-event',
    'offer-cas-increments-attempt',
    'offer-frame-carries-lease-body-source',
    'progress-payload-closed-phase-percent',
    'progress-audit-five-second-cap',
    'finish-parent-only-same-room',
    'finish-message-flushed-before-return',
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
    'invite-username-wire-cap': ('W156A model93 boundary for direct room invitations bound usernames to the exact one-to-sixty-four wire shape: the anchored production guard preserves the modeled boundary', ('guard:invite-username-wire-cap', 'boundary:closed'), ('guard-broken:invite-username-wire-cap', 'risk:boundary-broken')),
    'update-role-closed-wire': ('W156A model93 boundary for room role updates admit only the closed owner member viewer wire values: the anchored production guard preserves the modeled boundary', ('guard:update-role-closed-wire', 'boundary:closed'), ('guard-broken:update-role-closed-wire', 'risk:boundary-broken')),
    'bind-extra-keys-forbidden': ('W156A model93 boundary for XMTP address binding requests forbid extra keys at the schema boundary: the anchored production guard preserves the modeled boundary', ('guard:bind-extra-keys-forbidden', 'boundary:closed'), ('guard-broken:bind-extra-keys-forbidden', 'risk:boundary-broken')),
    'bind-address-exact-42': ('W156A model93 boundary for XMTP binding addresses have the exact forty-two character wire length: the anchored production guard preserves the modeled boundary', ('guard:bind-address-exact-42', 'boundary:closed'), ('guard-broken:bind-address-exact-42', 'risk:boundary-broken')),
    'bind-nonce-cap-128': ('W156A model93 boundary for XMTP binding nonces are nonempty and bounded to one hundred twenty-eight characters: the anchored production guard preserves the modeled boundary', ('guard:bind-nonce-cap-128', 'boundary:closed'), ('guard-broken:bind-nonce-cap-128', 'risk:boundary-broken')),
    'bind-signature-cap-10-200': ('W156A model93 boundary for XMTP binding signatures are bounded to the exact ten-to-two-hundred character wire envelope: the anchored production guard preserves the modeled boundary', ('guard:bind-signature-cap-10-200', 'boundary:closed'), ('guard-broken:bind-signature-cap-10-200', 'risk:boundary-broken')),
    'confirm-extra-keys-forbidden': ('W156A model93 boundary for revocation confirmation requests forbid extra keys at the schema boundary: the anchored production guard preserves the modeled boundary', ('guard:confirm-extra-keys-forbidden', 'boundary:closed'), ('guard-broken:confirm-extra-keys-forbidden', 'risk:boundary-broken')),
    'confirm-target-address-cap-42': ('W156A model93 boundary for revocation confirmation target addresses are bounded to the forty-two character address shape: the anchored production guard preserves the modeled boundary', ('guard:confirm-target-address-cap-42', 'boundary:closed'), ('guard-broken:confirm-target-address-cap-42', 'risk:boundary-broken')),
    'confirm-group-validator-called': ('W156A model93 boundary for a non-null revocation confirmation group id passes through the strict XMTP group validator: the anchored production guard preserves the modeled boundary', ('guard:confirm-group-validator-called', 'boundary:closed'), ('guard-broken:confirm-group-validator-called', 'risk:boundary-broken')),
    'revocation-view-confirm-time-iso-or-null': ('W156A model93 boundary for revocation wire views expose confirmed_at as an ISO timestamp or null and never as a raw datetime object: the anchored production guard preserves the modeled boundary', ('guard:revocation-view-confirm-time-iso-or-null', 'boundary:closed'), ('guard-broken:revocation-view-confirm-time-iso-or-null', 'risk:boundary-broken')),
    'list-permissions-requires-viewer': ('W156A model93 boundary for listing room permissions requires at least current viewer access: the anchored production guard preserves the modeled boundary', ('guard:list-permissions-requires-viewer', 'boundary:closed'), ('guard-broken:list-permissions-requires-viewer', 'risk:boundary-broken')),
    'list-permissions-stable-member-order': ('W156A model93 boundary for room permission listings use the stable created-at then user-id ordering: the anchored production guard preserves the modeled boundary', ('guard:list-permissions-stable-member-order', 'boundary:closed'), ('guard-broken:list-permissions-stable-member-order', 'risk:boundary-broken')),
    'list-permissions-user-projection': ('W156A model93 boundary for permission member projections carry username display name avatar and user type from the joined user row: the anchored production guard preserves the modeled boundary', ('guard:list-permissions-user-projection', 'boundary:closed'), ('guard-broken:list-permissions-user-projection', 'risk:boundary-broken')),
    'list-revocations-requires-viewer': ('W156A model93 boundary for listing durable revocations requires at least current viewer access: the anchored production guard preserves the modeled boundary', ('guard:list-revocations-requires-viewer', 'boundary:closed'), ('guard-broken:list-revocations-requires-viewer', 'risk:boundary-broken')),
    'list-revocations-stable-order': ('W156A model93 boundary for revocation listings use the stable created-at then id ordering: the anchored production guard preserves the modeled boundary', ('guard:list-revocations-stable-order', 'boundary:closed'), ('guard-broken:list-revocations-stable-order', 'risk:boundary-broken')),
    'confirm-room-lock-before-owner': ('W156A model93 boundary for revocation confirmation takes the room transition lock before owner authorization: the anchored production guard preserves the modeled boundary', ('guard:confirm-room-lock-before-owner', 'boundary:closed'), ('guard-broken:confirm-room-lock-before-owner', 'risk:boundary-broken')),
    'confirm-owner-before-row-load': ('W156A model93 boundary for revocation confirmation proves owner access before loading the mutable revocation row: the anchored production guard preserves the modeled boundary', ('guard:confirm-owner-before-row-load', 'boundary:closed'), ('guard-broken:confirm-owner-before-row-load', 'risk:boundary-broken')),
    'confirm-attestation-before-commit': ('W156A model93 boundary for a successful revocation confirmation writes status confirmer and timestamp before committing the attestation: the anchored production guard preserves the modeled boundary', ('guard:confirm-attestation-before-commit', 'boundary:closed'), ('guard-broken:confirm-attestation-before-commit', 'risk:boundary-broken')),
    'invite-missing-user-404': ('W156A model93 boundary for direct invitation of a username with no unique account fails as not found instead of creating a guessed identity: the anchored production guard preserves the modeled boundary', ('guard:invite-missing-user-404', 'boundary:closed'), ('guard-broken:invite-missing-user-404', 'risk:boundary-broken')),
    'invite-row-records-inviter': ('W156A model93 boundary for a direct permission row records the requested role and the current inviter in the same insert: the anchored production guard preserves the modeled boundary', ('guard:invite-row-records-inviter', 'boundary:closed'), ('guard-broken:invite-row-records-inviter', 'risk:boundary-broken')),
    'role-missing-member-404': ('W156A model93 boundary for updating a role for a user without a permission row fails as not found: the anchored production guard preserves the modeled boundary', ('guard:role-missing-member-404', 'boundary:closed'), ('guard-broken:role-missing-member-404', 'risk:boundary-broken')),
    'owner-count-only-owner-demotion': ('W156A model93 boundary for the owner survival count is read only when an existing owner is being demoted to a non-owner role: the anchored production guard preserves the modeled boundary', ('guard:owner-count-only-owner-demotion', 'boundary:closed'), ('guard-broken:owner-count-only-owner-demotion', 'risk:boundary-broken')),
    'remove-live-seats-only': ('W156A model93 boundary for member removal retires only seats whose removed_at marker is still null: the anchored production guard preserves the modeled boundary', ('guard:remove-live-seats-only', 'boundary:closed'), ('guard-broken:remove-live-seats-only', 'risk:boundary-broken')),
    'remove-intent-collection-before-delete': ('W156A model93 boundary for member removal collects durable revocation intents before deleting and committing the Hub permission row: the anchored production guard preserves the modeled boundary', ('guard:remove-intent-collection-before-delete', 'boundary:closed'), ('guard-broken:remove-intent-collection-before-delete', 'risk:boundary-broken')),
    'bind-normalize-before-signed-nonce': ('W156A model93 boundary for XMTP binding normalizes the address before requiring the signed single-use nonce: the anchored production guard preserves the modeled boundary', ('guard:bind-normalize-before-signed-nonce', 'boundary:closed'), ('guard-broken:bind-normalize-before-signed-nonce', 'risk:boundary-broken')),
    'bind-conflict-rollback-409': ('W156A model93 boundary for a conflicting replacement XMTP binding rolls back before returning the fixed conflict response: the anchored production guard preserves the modeled boundary', ('guard:bind-conflict-rollback-409', 'boundary:closed'), ('guard-broken:bind-conflict-rollback-409', 'risk:boundary-broken')),
    'permission-role-hierarchy-exact': ('W156A model93 boundary for the shared room role lattice is exactly viewer below member below owner: the anchored production guard preserves the modeled boundary', ('guard:permission-role-hierarchy-exact', 'boundary:closed'), ('guard-broken:permission-role-hierarchy-exact', 'risk:boundary-broken')),
    'room-access-outerjoin-user-scoped': ('W156A model93 boundary for the shared room access row outer-joins only the current user permission for the exact room: the anchored production guard preserves the modeled boundary', ('guard:room-access-outerjoin-user-scoped', 'boundary:closed'), ('guard-broken:room-access-outerjoin-user-scoped', 'risk:boundary-broken')),
    'permission-created-at-iso-projection': ('W156A model93 boundary for permission wire projections serialize datetime created_at values to ISO strings while preserving already-string values: the anchored production guard preserves the modeled boundary', ('guard:permission-created-at-iso-projection', 'boundary:closed'), ('guard-broken:permission-created-at-iso-projection', 'risk:boundary-broken')),
    'delivery-denied-attempt-echo-bounded': ('W156A model93 boundary for delivery_denied echoes only exact positive int32 attempt values: the anchored production guard preserves the modeled boundary', ('guard:delivery-denied-attempt-echo-bounded', 'boundary:closed'), ('guard-broken:delivery-denied-attempt-echo-bounded', 'risk:boundary-broken')),
    'receive-unicode-error-invalid-frame': ('W156A model93 boundary for a Unicode encoding failure while sizing a raw WebSocket frame is collapsed to invalid_frame: the anchored production guard preserves the modeled boundary', ('guard:receive-unicode-error-invalid-frame', 'boundary:closed'), ('guard-broken:receive-unicode-error-invalid-frame', 'risk:boundary-broken')),
    'agent-slug-whitespace-casefold': ('W156A model93 boundary for private agent channel slugs strip casefold and collapse whitespace runs to underscores: the anchored production guard preserves the modeled boundary', ('guard:agent-slug-whitespace-casefold', 'boundary:closed'), ('guard-broken:agent-slug-whitespace-casefold', 'risk:boundary-broken')),
    'active-presence-lease-and-role': ('W156A model93 boundary for active room agent discovery requires an unexpired presence lease and a member-visible room role: the anchored production guard preserves the modeled boundary', ('guard:active-presence-lease-and-role', 'boundary:closed'), ('guard-broken:active-presence-lease-and-role', 'risk:boundary-broken')),
    'active-agent-names-three-sources': ('W156A model93 boundary for mention resolution unions socket-online agents room-presence agents and active agent cards: the anchored production guard preserves the modeled boundary', ('guard:active-agent-names-three-sources', 'boundary:closed'), ('guard-broken:active-agent-names-three-sources', 'risk:boundary-broken')),
    'hidden-task-marker-ids-only': ('W156A model93 boundary for the hidden agent-channel task marker carries only task delivery original message and origin room identifiers: the anchored production guard preserves the modeled boundary', ('guard:hidden-task-marker-ids-only', 'boundary:closed'), ('guard-broken:hidden-task-marker-ids-only', 'risk:boundary-broken')),
    'agent-channel-created-inactive-hub': ('W156A model93 boundary for a missing private agent channel is materialized as an inactive Hub transport room: the anchored production guard preserves the modeled boundary', ('guard:agent-channel-created-inactive-hub', 'boundary:closed'), ('guard-broken:agent-channel-created-inactive-hub', 'risk:boundary-broken')),
    'mention-broadcast-after-commit': ('W156A model93 boundary for an agent mention task offer is broadcast only after the database transaction commits: the anchored production guard preserves the modeled boundary', ('guard:mention-broadcast-after-commit', 'boundary:closed'), ('guard-broken:mention-broadcast-after-commit', 'risk:boundary-broken')),
    'cancel-owner-or-source-member': ('W156A model93 boundary for task cancellation admits an owner or the member who sent the source message and denies every other role shape: the anchored production guard preserves the modeled boundary', ('guard:cancel-owner-or-source-member', 'boundary:closed'), ('guard-broken:cancel-owner-or-source-member', 'risk:boundary-broken')),
    'cancel-frames-after-commit': ('W156A model93 boundary for delivery cancellation frames are broadcast only after the cancellation transaction commits: the anchored production guard preserves the modeled boundary', ('guard:cancel-frames-after-commit', 'boundary:closed'), ('guard-broken:cancel-frames-after-commit', 'risk:boundary-broken')),
    'cancel-terminal-already-finalized': ('W156A model93 boundary for canceling an already terminal task returns the fixed already-finalized informational result: the anchored production guard preserves the modeled boundary', ('guard:cancel-terminal-already-finalized', 'boundary:closed'), ('guard-broken:cancel-terminal-already-finalized', 'risk:boundary-broken')),
    'authenticated-sender-name-by-type': ('W156A model93 boundary for the authenticated sender display uses the agent username but the human display name: the anchored production guard preserves the modeled boundary', ('guard:authenticated-sender-name-by-type', 'boundary:closed'), ('guard-broken:authenticated-sender-name-by-type', 'risk:boundary-broken')),
    'batch-human-session-id-required': ('W156A model93 boundary for batch outbound authorization drops human claims that have no session id before any room fanout: the anchored production guard preserves the modeled boundary', ('guard:batch-human-session-id-required', 'boundary:closed'), ('guard-broken:batch-human-session-id-required', 'risk:boundary-broken')),
    'batch-room-transport-pinned': ('W156A model93 boundary for batch outbound authorization requires the live room to remain active on the authenticated transport: the anchored production guard preserves the modeled boundary', ('guard:batch-room-transport-pinned', 'boundary:closed'), ('guard-broken:batch-room-transport-pinned', 'risk:boundary-broken')),
    'identify-authenticated-identity': ('W156A model93 boundary for presence identify frames cannot choose identity fields and always use the authenticated account snapshot: the anchored production guard preserves the modeled boundary', ('guard:identify-authenticated-identity', 'boundary:closed'), ('guard-broken:identify-authenticated-identity', 'risk:boundary-broken')),
    'typing-owner-member-only': ('W156A model93 boundary for typing indicators are emitted only for current owner or member roles: the anchored production guard preserves the modeled boundary', ('guard:typing-owner-member-only', 'boundary:closed'), ('guard-broken:typing-owner-member-only', 'risk:boundary-broken')),
    'agent-reply-requires-task-target': ('W156A model93 boundary for agent channel replies require both a task id and target room before any task lookup: the anchored production guard preserves the modeled boundary', ('guard:agent-reply-requires-task-target', 'boundary:closed'), ('guard-broken:agent-reply-requires-task-target', 'risk:boundary-broken')),
    'agent-valid-source-human-member': ('W156A model93 boundary for an agent result is valid only when its source message is a same-room human message whose sender still has owner or member permission: the anchored production guard preserves the modeled boundary', ('guard:agent-valid-source-human-member', 'boundary:closed'), ('guard-broken:agent-valid-source-human-member', 'risk:boundary-broken')),
    'agent-message-kind-report-fallback': ('W156A model93 boundary for agent channel message kinds outside the report-or-text set are collapsed to report: the anchored production guard preserves the modeled boundary', ('guard:agent-message-kind-report-fallback', 'boundary:closed'), ('guard-broken:agent-message-kind-report-fallback', 'risk:boundary-broken')),
    'message-ack-key-id-room-seq': ('W156A model93 boundary for successful client-key writes acknowledge the exact client key with the persisted message id and room sequence: the anchored production guard preserves the modeled boundary', ('guard:message-ack-key-id-room-seq', 'boundary:closed'), ('guard-broken:message-ack-key-id-room-seq', 'risk:boundary-broken')),
    'replayed-message-no-mention': ('W156A model93 boundary for an idempotently replayed message does not trigger another mention-forwarding task: the anchored production guard preserves the modeled boundary', ('guard:replayed-message-no-mention', 'boundary:closed'), ('guard-broken:replayed-message-no-mention', 'risk:boundary-broken')),
    'ws-error-details-suppressed': ('W156A model93 boundary for unexpected WebSocket failures log only the truncated room id with details suppressed: the anchored production guard preserves the modeled boundary', ('guard:ws-error-details-suppressed', 'boundary:closed'), ('guard-broken:ws-error-details-suppressed', 'risk:boundary-broken')),
    'delivery-lease-seconds-exact-60': ('W156A model93 boundary for reliable delivery leases last exactly sixty seconds: the anchored production guard preserves the modeled boundary', ('guard:delivery-lease-seconds-exact-60', 'boundary:closed'), ('guard-broken:delivery-lease-seconds-exact-60', 'risk:boundary-broken')),
    'delivery-page-size-exact-50': ('W156A model93 boundary for reliable delivery resume pages hold at most fifty rows: the anchored production guard preserves the modeled boundary', ('guard:delivery-page-size-exact-50', 'boundary:closed'), ('guard-broken:delivery-page-size-exact-50', 'risk:boundary-broken')),
    'delivery-batch-drops-null-tasks': ('W156A model93 boundary for batch delivery validation drops null task entries before any database reads: the anchored production guard preserves the modeled boundary', ('guard:delivery-batch-drops-null-tasks', 'boundary:closed'), ('guard-broken:delivery-batch-drops-null-tasks', 'risk:boundary-broken')),
    'delivery-empty-batch-no-reads': ('W156A model93 boundary for an empty delivery validation batch returns an empty result before identity or permission queries: the anchored production guard preserves the modeled boundary', ('guard:delivery-empty-batch-no-reads', 'boundary:closed'), ('guard-broken:delivery-empty-batch-no-reads', 'risk:boundary-broken')),
    'delivery-permission-map-room-user': ('W156A model93 boundary for batch delivery validation indexes fresh permission rows by exact room and user pair: the anchored production guard preserves the modeled boundary', ('guard:delivery-permission-map-room-user', 'boundary:closed'), ('guard-broken:delivery-permission-map-room-user', 'risk:boundary-broken')),
    'validate-missing-task-denied': ('W156A model93 boundary for delivery validation denies a missing task before batch validation: the anchored production guard preserves the modeled boundary', ('guard:validate-missing-task-denied', 'boundary:closed'), ('guard-broken:validate-missing-task-denied', 'risk:boundary-broken')),
    'create-delivery-binds-source-room-agent': ('W156A model93 boundary for created deliveries are bound to the task source message target room and target agent: the anchored production guard preserves the modeled boundary', ('guard:create-delivery-binds-source-room-agent', 'boundary:closed'), ('guard-broken:create-delivery-binds-source-room-agent', 'risk:boundary-broken')),
    'create-delivery-appends-event': ('W156A model93 boundary for creating a delivery appends the delivery_created audit event before returning the row: the anchored production guard preserves the modeled boundary', ('guard:create-delivery-appends-event', 'boundary:closed'), ('guard-broken:create-delivery-appends-event', 'risk:boundary-broken')),
    'offer-cas-increments-attempt': ('W156A model93 boundary for offering a pending delivery uses a one-winner conditional update that increments the exact persisted attempt: the anchored production guard preserves the modeled boundary', ('guard:offer-cas-increments-attempt', 'boundary:closed'), ('guard-broken:offer-cas-increments-attempt', 'risk:boundary-broken')),
    'offer-frame-carries-lease-body-source': ('W156A model93 boundary for a delivery offer frame carries the lease deadline source body sender and origin room needed for exactly one authorized execution: the anchored production guard preserves the modeled boundary', ('guard:offer-frame-carries-lease-body-source', 'boundary:closed'), ('guard-broken:offer-frame-carries-lease-body-source', 'risk:boundary-broken')),
    'progress-payload-closed-phase-percent': ('W156A model93 boundary for progress control accepts only the closed phase set with an exact integer percent from zero through one hundred: the anchored production guard preserves the modeled boundary', ('guard:progress-payload-closed-phase-percent', 'boundary:closed'), ('guard-broken:progress-payload-closed-phase-percent', 'risk:boundary-broken')),
    'progress-audit-five-second-cap': ('W156A model93 boundary for task progress audit events are written at most once every five seconds per task: the anchored production guard preserves the modeled boundary', ('guard:progress-audit-five-second-cap', 'boundary:closed'), ('guard-broken:progress-audit-five-second-cap', 'risk:boundary-broken')),
    'finish-parent-only-same-room': ('W156A model93 boundary for an agent result is threaded under the source delivery message only when that parent still belongs to the task room: the anchored production guard preserves the modeled boundary', ('guard:finish-parent-only-same-room', 'boundary:closed'), ('guard-broken:finish-parent-only-same-room', 'risk:boundary-broken')),
    'finish-message-flushed-before-return': ('W156A model93 boundary for the agent result message is added and flushed inside the same transaction before finish returns it: the anchored production guard preserves the modeled boundary', ('guard:finish-message-flushed-before-return', 'boundary:closed'), ('guard-broken:finish-message-flushed-before-return', 'risk:boundary-broken')),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"model93-backend[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action='commit the modeled Wave 156A model93 backend chat permissions boundary',
    )
