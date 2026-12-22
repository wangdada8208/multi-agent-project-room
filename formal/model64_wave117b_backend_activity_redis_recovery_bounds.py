"""Model 64 — Wave 117B backend activity ingest and Redis loop-recovery bounds.

Grounding: ``backend/app/activity/service.py`` reuses the authorized helper
permission row for actor and checkpoint-signer allowlists, pins checkpoint
stream ownership and monotonic heads, serializes first-stream claims on room
rows, keeps batched activity tie order aligned with room feeds, and withholds
XMTP approval titles.  ``backend/app/activity/workstream_storage.py``,
``backend/app/auth/email_otp.py``, and ``backend/app/helper/work_state.py``
isolate asynchronous Redis clients per event loop, single-flight creation with
per-loop locks, and clear every loop-owned client when a breaker trips.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary

MODEL = "wave117b-backend-activity-checkpoint-redis-recovery-boundary"
CASES = (
    "missing-permission-rejected",
    "viewer-permission-rejected",
    "inactive-room-rejected",
    "permission-row-reused-once",
    "actor-base-identities-lowercase",
    "owner-xmtp-actor-lowercase",
    "seat-actor-identities-lowercase",
    "foreign-actor-no-write",
    "system-actor-exact-positive",
    "system-id-not-blanket",
    "active-seat-signer-accepted",
    "paused-seat-signer-excluded",
    "removed-seat-signer-excluded",
    "owner-xmtp-signer-included",
    "foreign-signer-no-write",
    "stream-owner-pinned-case-insensitive",
    "checkpoint-head-regression-conflict",
    "same-head-duplicate-idempotent",
    "same-head-conflict",
    "concurrent-insert-rollback-conflict",
    "checkpoint-room-lock-order",
    "batched-tie-item-id-desc",
    "grouped-feed-sort-limit",
    "xmtp-title-omitted-plaintext-retained",
    "hyphenated-capability-token-rejected",
    "redis-same-loop-reused",
    "redis-distinct-loops-isolated",
    "redis-trip-clears-every-loop",
    "redis-same-loop-singleflight",
    "email-breaker-clears-sync-and-async",
)


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    rejected: bool = False
    status: int = 0
    writes: int = 0
    accepted: int = 0
    duplicates: int = 0
    permission_reads: int = 0
    same_permission_reused: bool = False
    allowed: tuple[str, ...] = ()
    signer_allowed: bool = False
    signers: tuple[str, ...] = ()
    rollback: bool = False
    lock_order: tuple[str, ...] = ()
    lock_before_write: bool = False
    order: tuple[str, ...] = ()
    limit: int = 0
    xmtp_title: str | None = None
    plaintext_title: str | None = None
    secret_rejected: bool = False
    clients_created: int = 0
    same_loop_same_client: bool = False
    loop_clients_distinct: bool = False
    registry_clients: int = 0
    sync_client_present: bool = False
    async_clients_present: int = 0
    lock_singleflight: bool = False
    events: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASES)


def _simulate(case: str, mutation: str) -> dict:
    events: list[str] = []
    base = {"terminal": True, "outcome": "done", "events": ()}

    if case == "missing-permission-rejected":
        bad = mutation == "missing-permission-allows-ingest"
        events.append("missing-permission-fails-closed" if not bad else "mutation-missing-permission-ingests")
        base.update(rejected=not bad, status=0 if bad else 403, writes=1 if bad else 0, permission_reads=1)
    elif case == "viewer-permission-rejected":
        bad = mutation == "viewer-permission-allows-ingest"
        events.append("viewer-role-cannot-report-helper-events" if not bad else "mutation-viewer-reports")
        base.update(rejected=not bad, status=0 if bad else 403, writes=1 if bad else 0, permission_reads=1)
    elif case == "inactive-room-rejected":
        bad = mutation == "inactive-room-allows-ingest"
        events.append("inactive-room-is-not-an-ingest-target" if not bad else "mutation-inactive-room-ingests")
        base.update(rejected=not bad, status=0 if bad else 404, writes=1 if bad else 0, permission_reads=1)
    elif case == "permission-row-reused-once":
        bad = mutation == "permission-row-read-twice"
        events.append("permission-row-read-once-and-reused" if not bad else "mutation-permission-row-reread")
        base.update(permission_reads=2 if bad else 1, same_permission_reused=not bad, allowed=("owner", "helper", "0xabc"))
    elif case == "actor-base-identities-lowercase":
        bad = mutation == "actor-base-identities-case-sensitive"
        events.append("owner-and-helper-ids-are-lowercase-actors" if not bad else "mutation-base-identities-case-sensitive")
        base.update(allowed=("Owner123", "Helper456") if bad else ("owner123", "helper456"))
    elif case == "owner-xmtp-actor-lowercase":
        bad = mutation == "owner-xmtp-actor-case-sensitive"
        events.append("owner-xmtp-address-joins-actors-lowercase" if not bad else "mutation-owner-xmtp-case-sensitive")
        base.update(allowed=("owner", "helper", "0xABC") if bad else ("owner", "helper", "0xabc"))
    elif case == "seat-actor-identities-lowercase":
        bad = mutation == "seat-actor-identities-case-sensitive"
        normal = ("seat1", "agent1", "agentkey", "0xseat")
        mutated = ("Seat1", "Agent1", "AgentKey", "0xSEAT")
        events.append("seat-identity-aliases-are-lowercase-actors" if not bad else "mutation-seat-identities-case-sensitive")
        base.update(allowed=mutated if bad else normal)
    elif case == "foreign-actor-no-write":
        bad = mutation == "foreign-actor-accepted"
        events.append("foreign-actor-rejected-before-event-write" if not bad else "mutation-foreign-actor-written")
        base.update(rejected=not bad, status=0 if bad else 403, writes=1 if bad else 0)
    elif case == "system-actor-exact-positive":
        bad = mutation == "system-actor-rejected"
        events.append("exact-system-actor-remains-valid" if not bad else "mutation-system-actor-rejected")
        base.update(accepted=0 if bad else 1, rejected=bad, status=403 if bad else 0)
    elif case == "system-id-not-blanket":
        bad = mutation == "system-kind-blanket-acceptance"
        events.append("system-kind-does-not-authorize-other-ids" if not bad else "mutation-system-kind-blanket")
        base.update(rejected=not bad, status=0 if bad else 403, writes=1 if bad else 0)
    elif case == "active-seat-signer-accepted":
        bad = mutation == "active-seat-signer-rejected"
        events.append("live-seat-xmtp-address-is-a-checkpoint-signer" if not bad else "mutation-active-seat-signer-rejected")
        base.update(signer_allowed=not bad, signers=("0xseat",), rejected=bad, status=403 if bad else 0)
    elif case == "paused-seat-signer-excluded":
        bad = mutation == "paused-seat-signer-allowed"
        events.append("paused-seat-cannot-sign-new-checkpoints" if not bad else "mutation-paused-seat-signs")
        base.update(signer_allowed=bad, signers=("0xpaused",) if bad else (), rejected=not bad, status=0 if bad else 403, writes=1 if bad else 0)
    elif case == "removed-seat-signer-excluded":
        bad = mutation == "removed-seat-signer-allowed"
        events.append("removed-seat-cannot-sign-new-checkpoints" if not bad else "mutation-removed-seat-signs")
        base.update(signer_allowed=bad, signers=("0xremoved",) if bad else (), rejected=not bad, status=0 if bad else 403, writes=1 if bad else 0)
    elif case == "owner-xmtp-signer-included":
        bad = mutation == "owner-xmtp-signer-omitted"
        events.append("owner-xmtp-address-is-a-checkpoint-signer" if not bad else "mutation-owner-signer-omitted")
        base.update(signer_allowed=not bad, signers=() if bad else ("0xowner",), rejected=bad, status=403 if bad else 0)
    elif case == "foreign-signer-no-write":
        bad = mutation == "foreign-signer-accepted"
        events.append("foreign-checkpoint-signer-rejected-before-write" if not bad else "mutation-foreign-signer-written")
        base.update(rejected=not bad, status=0 if bad else 403, writes=1 if bad else 0)
    elif case == "stream-owner-pinned-case-insensitive":
        bad = mutation == "stream-owner-case-sensitive-or-rebindable"
        events.append("stream-owner-comparison-is-pinned-case-insensitively" if not bad else "mutation-stream-owner-rebound")
        base.update(rejected=not bad, status=0 if bad else 403, writes=1 if bad else 0)
    elif case == "checkpoint-head-regression-conflict":
        bad = mutation == "checkpoint-head-regression-accepted"
        events.append("checkpoint-head-cannot-regress" if not bad else "mutation-head-regression-written")
        base.update(rejected=not bad, status=0 if bad else 409, writes=1 if bad else 0)
    elif case == "same-head-duplicate-idempotent":
        bad = mutation == "same-head-duplicate-writes"
        events.append("identical-checkpoint-head-is-an-idempotent-duplicate" if not bad else "mutation-identical-head-rewritten")
        base.update(accepted=0, duplicates=0 if bad else 1, writes=1 if bad else 0)
    elif case == "same-head-conflict":
        bad = mutation == "same-head-conflict-overwrites"
        events.append("same-sequence-different-hash-conflicts" if not bad else "mutation-same-sequence-overwritten")
        base.update(rejected=not bad, status=0 if bad else 409, writes=1 if bad else 0)
    elif case == "concurrent-insert-rollback-conflict":
        bad = mutation == "concurrent-insert-without-rollback"
        events.append("concurrent-checkpoint-insert-rolls-back-and-conflicts" if not bad else "mutation-concurrent-insert-no-rollback")
        base.update(rejected=True, status=409, rollback=not bad, writes=0 if not bad else 1)
    elif case == "checkpoint-room-lock-order":
        bad = mutation == "checkpoint-room-lock-after-write"
        events.append("checkpoint-room-locks-are-sorted-deduped-and-first" if not bad else "mutation-room-lock-after-write")
        base.update(lock_order=("room-b", "room-a") if bad else ("room-a", "room-b"), lock_before_write=not bad, writes=1)
    elif case == "batched-tie-item-id-desc":
        bad = mutation == "batched-tie-item-id-asc"
        events.append("batched-activity-ties-use-descending-item-id" if not bad else "mutation-tie-order-ascending")
        base.update(order=("evt:a1", "evt:z9") if bad else ("evt:z9", "evt:m5"), limit=2)
    elif case == "grouped-feed-sort-limit":
        bad = mutation == "grouped-feed-sort-ascending"
        normal = ("new-b", "new-a")
        mutated = ("old", "new-a")
        events.append("grouped-feed-sorted-newest-and-capped" if not bad else "mutation-feed-oldest-first")
        base.update(order=mutated if bad else normal, limit=2)
    elif case == "xmtp-title-omitted-plaintext-retained":
        bad = mutation == "xmtp-approval-title-leaks"
        events.append("xmtp-title-withheld-plaintext-title-retained" if not bad else "mutation-xmtp-title-leaks")
        base.update(xmtp_title="secret title" if bad else None, plaintext_title="plain title")
    elif case == "hyphenated-capability-token-rejected":
        bad = mutation == "hyphenated-capability-token-missed"
        events.append("hyphenated-capability-shaped-token-is-secret" if not bad else "mutation-hyphen-token-missed")
        base.update(secret_rejected=not bad)
    elif case == "redis-same-loop-reused":
        bad = mutation == "redis-same-loop-recreates"
        events.append("same-event-loop-reuses-one-redis-client" if not bad else "mutation-same-loop-recreates")
        base.update(clients_created=2 if bad else 1, same_loop_same_client=not bad, registry_clients=1)
    elif case == "redis-distinct-loops-isolated":
        bad = mutation == "redis-loops-share-client"
        events.append("distinct-event-loops-own-distinct-redis-clients" if not bad else "mutation-loops-share-client")
        base.update(clients_created=1 if bad else 2, loop_clients_distinct=not bad, registry_clients=1 if bad else 2)
    elif case == "redis-trip-clears-every-loop":
        bad = mutation == "redis-trip-keeps-stale-loop-clients"
        events.append("breaker-trip-clears-every-loop-client" if not bad else "mutation-stale-loop-clients-survive")
        base.update(registry_clients=2 if bad else 0, clients_created=2)
    elif case == "redis-same-loop-singleflight":
        bad = mutation == "redis-concurrent-create-not-singleflight"
        events.append("per-loop-lock-single-flights-redis-creation" if not bad else "mutation-concurrent-creation-races")
        base.update(clients_created=2 if bad else 1, lock_singleflight=not bad, registry_clients=1)
    elif case == "email-breaker-clears-sync-and-async":
        bad = mutation == "email-breaker-keeps-sync-client"
        events.append("email-breaker-clears-sync-and-all-async-clients" if not bad else "mutation-email-sync-client-survives")
        base.update(sync_client_present=bad, async_clients_present=2 if bad else 0)
    else:
        raise AssertionError(case)
    base["events"] = tuple(events)
    return base


def fmt(s: S) -> str:
    return f"backend64[{s.case}, status={s.status}, writes={s.writes}, clients={s.clients_created}, order={s.order}]"


def missing_permission_fails_closed_before_ingest(s: S) -> bool:
    return not s.terminal or s.case != "missing-permission-rejected" or (s.rejected and s.status == 403 and s.writes == 0)


def viewer_permission_cannot_ingest_helper_events(s: S) -> bool:
    return not s.terminal or s.case != "viewer-permission-rejected" or (s.rejected and s.status == 403 and s.writes == 0)


def inactive_room_is_rejected_before_ingest(s: S) -> bool:
    return not s.terminal or s.case != "inactive-room-rejected" or (s.rejected and s.status == 404 and s.writes == 0)


def helper_permission_row_is_read_once_and_reused(s: S) -> bool:
    return not s.terminal or s.case != "permission-row-reused-once" or (
        s.permission_reads == 1 and s.same_permission_reused and "0xabc" in s.allowed
    )


def helper_base_actor_identities_are_lowercase(s: S) -> bool:
    return not s.terminal or s.case != "actor-base-identities-lowercase" or s.allowed == ("owner123", "helper456")


def owner_xmtp_actor_identity_is_lowercase(s: S) -> bool:
    return not s.terminal or s.case != "owner-xmtp-actor-lowercase" or "0xabc" in s.allowed


def seat_actor_identity_aliases_are_lowercase(s: S) -> bool:
    return not s.terminal or s.case != "seat-actor-identities-lowercase" or s.allowed == ("seat1", "agent1", "agentkey", "0xseat")


def foreign_actor_is_rejected_before_any_event_write(s: S) -> bool:
    return not s.terminal or s.case != "foreign-actor-no-write" or (s.rejected and s.status == 403 and s.writes == 0)


def exact_system_actor_remains_valid(s: S) -> bool:
    return not s.terminal or s.case != "system-actor-exact-positive" or (s.accepted == 1 and not s.rejected)


def system_actor_kind_does_not_authorize_other_ids(s: S) -> bool:
    return not s.terminal or s.case != "system-id-not-blanket" or (s.rejected and s.status == 403 and s.writes == 0)


def active_seat_xmtp_address_can_sign_checkpoints(s: S) -> bool:
    return not s.terminal or s.case != "active-seat-signer-accepted" or (s.signer_allowed and "0xseat" in s.signers and not s.rejected)


def paused_seat_cannot_sign_checkpoints(s: S) -> bool:
    return not s.terminal or s.case != "paused-seat-signer-excluded" or (not s.signer_allowed and s.rejected and s.status == 403 and s.writes == 0)


def removed_seat_cannot_sign_checkpoints(s: S) -> bool:
    return not s.terminal or s.case != "removed-seat-signer-excluded" or (not s.signer_allowed and s.rejected and s.status == 403 and s.writes == 0)


def owner_xmtp_address_is_a_checkpoint_signer(s: S) -> bool:
    return not s.terminal or s.case != "owner-xmtp-signer-included" or (s.signer_allowed and "0xowner" in s.signers and not s.rejected)


def foreign_checkpoint_signer_is_rejected_before_write(s: S) -> bool:
    return not s.terminal or s.case != "foreign-signer-no-write" or (s.rejected and s.status == 403 and s.writes == 0)


def checkpoint_stream_owner_is_pinned_case_insensitively(s: S) -> bool:
    return not s.terminal or s.case != "stream-owner-pinned-case-insensitive" or (s.rejected and s.status == 403 and s.writes == 0)


def checkpoint_head_regression_conflicts_without_write(s: S) -> bool:
    return not s.terminal or s.case != "checkpoint-head-regression-conflict" or (s.rejected and s.status == 409 and s.writes == 0)


def identical_checkpoint_head_is_idempotent_duplicate(s: S) -> bool:
    return not s.terminal or s.case != "same-head-duplicate-idempotent" or (s.accepted == 0 and s.duplicates == 1 and s.writes == 0)


def same_sequence_different_hash_conflicts_without_write(s: S) -> bool:
    return not s.terminal or s.case != "same-head-conflict" or (s.rejected and s.status == 409 and s.writes == 0)


def concurrent_checkpoint_insert_rolls_back_before_conflict(s: S) -> bool:
    return not s.terminal or s.case != "concurrent-insert-rollback-conflict" or (s.rejected and s.status == 409 and s.rollback and s.writes == 0)


def checkpoint_room_locks_are_sorted_deduped_and_before_writes(s: S) -> bool:
    return not s.terminal or s.case != "checkpoint-room-lock-order" or (
        s.lock_order == ("room-a", "room-b") and s.lock_before_write and s.writes == 1
    )


def batched_activity_ties_use_descending_item_id(s: S) -> bool:
    return not s.terminal or s.case != "batched-tie-item-id-desc" or s.order == ("evt:z9", "evt:m5")


def grouped_activity_feed_is_newest_first_and_capped(s: S) -> bool:
    return not s.terminal or s.case != "grouped-feed-sort-limit" or (s.order == ("new-b", "new-a") and s.limit == 2)


def xmtp_approval_title_is_withheld_while_plaintext_title_is_retained(s: S) -> bool:
    return not s.terminal or s.case != "xmtp-title-omitted-plaintext-retained" or (s.xmtp_title is None and s.plaintext_title == "plain title")


def hyphenated_capability_shaped_token_is_rejected(s: S) -> bool:
    return not s.terminal or s.case != "hyphenated-capability-token-rejected" or s.secret_rejected


def same_event_loop_reuses_one_redis_client(s: S) -> bool:
    return not s.terminal or s.case != "redis-same-loop-reused" or (s.clients_created == 1 and s.same_loop_same_client)


def distinct_event_loops_own_distinct_redis_clients(s: S) -> bool:
    return not s.terminal or s.case != "redis-distinct-loops-isolated" or (
        s.clients_created == 2 and s.loop_clients_distinct and s.registry_clients == 2
    )


def breaker_trip_clears_every_loop_owned_redis_client(s: S) -> bool:
    return not s.terminal or s.case != "redis-trip-clears-every-loop" or (s.registry_clients == 0 and s.clients_created == 2)


def same_loop_redis_creation_is_singleflighted(s: S) -> bool:
    return not s.terminal or s.case != "redis-same-loop-singleflight" or (s.clients_created == 1 and s.lock_singleflight)


def email_breaker_clears_sync_and_all_async_clients(s: S) -> bool:
    return not s.terminal or s.case != "email-breaker-clears-sync-and-async" or (not s.sync_client_present and s.async_clients_present == 0)


SPECS = (
    ("missing helper permission fails closed before ingest", missing_permission_fails_closed_before_ingest),
    ("a viewer permission cannot ingest helper events", viewer_permission_cannot_ingest_helper_events),
    ("an inactive room is rejected before ingest", inactive_room_is_rejected_before_ingest),
    ("the helper permission row is read once and reused", helper_permission_row_is_read_once_and_reused),
    ("helper base actor identities are lowercase", helper_base_actor_identities_are_lowercase),
    ("owner XMTP actor identity is lowercase", owner_xmtp_actor_identity_is_lowercase),
    ("seat actor identity aliases are lowercase", seat_actor_identity_aliases_are_lowercase),
    ("a foreign actor is rejected before any event write", foreign_actor_is_rejected_before_any_event_write),
    ("the exact system actor remains valid", exact_system_actor_remains_valid),
    ("system actor kind does not authorize other ids", system_actor_kind_does_not_authorize_other_ids),
    ("an active seat XMTP address can sign checkpoints", active_seat_xmtp_address_can_sign_checkpoints),
    ("a paused seat cannot sign checkpoints", paused_seat_cannot_sign_checkpoints),
    ("a removed seat cannot sign checkpoints", removed_seat_cannot_sign_checkpoints),
    ("owner XMTP address is a checkpoint signer", owner_xmtp_address_is_a_checkpoint_signer),
    ("a foreign checkpoint signer is rejected before write", foreign_checkpoint_signer_is_rejected_before_write),
    ("checkpoint stream ownership is pinned case-insensitively", checkpoint_stream_owner_is_pinned_case_insensitively),
    ("checkpoint head regression conflicts without a write", checkpoint_head_regression_conflicts_without_write),
    ("an identical checkpoint head is an idempotent duplicate", identical_checkpoint_head_is_idempotent_duplicate),
    ("same sequence with a different hash conflicts without a write", same_sequence_different_hash_conflicts_without_write),
    ("a concurrent checkpoint insert rolls back before conflict", concurrent_checkpoint_insert_rolls_back_before_conflict),
    ("checkpoint room locks are sorted deduplicated and before writes", checkpoint_room_locks_are_sorted_deduped_and_before_writes),
    ("batched activity ties use descending item id", batched_activity_ties_use_descending_item_id),
    ("the grouped activity feed is newest-first and capped", grouped_activity_feed_is_newest_first_and_capped),
    ("XMTP approval titles are withheld while plaintext titles are retained", xmtp_approval_title_is_withheld_while_plaintext_title_is_retained),
    ("a hyphenated capability-shaped token is rejected", hyphenated_capability_shaped_token_is_rejected),
    ("the same event loop reuses one Redis client", same_event_loop_reuses_one_redis_client),
    ("distinct event loops own distinct Redis clients", distinct_event_loops_own_distinct_redis_clients),
    ("a breaker trip clears every loop-owned Redis client", breaker_trip_clears_every_loop_owned_redis_client),
    ("same-loop Redis creation is single-flighted", same_loop_redis_creation_is_singleflighted),
    ("the email breaker clears sync and all async clients", email_breaker_clears_sync_and_all_async_clients),
)


def run_checks(*, mutate: bool = False):
    variants = (
        ("missing-permission-allows-ingest", "mutation allowing a missing helper permission ingests cross-room activity", missing_permission_fails_closed_before_ingest),
        ("viewer-permission-allows-ingest", "mutation allowing a viewer to ingest escalates read-only membership", viewer_permission_cannot_ingest_helper_events),
        ("inactive-room-allows-ingest", "mutation writing into an inactive room resurrects a closed activity surface", inactive_room_is_rejected_before_ingest),
        ("permission-row-read-twice", "mutation rereading the permission row reintroduces the hot-path duplicate query", helper_permission_row_is_read_once_and_reused),
        ("actor-base-identities-case-sensitive", "mutation case-sensitive base identities either rejects the owner or admits a case-variant", helper_base_actor_identities_are_lowercase),
        ("owner-xmtp-actor-case-sensitive", "mutation case-sensitive owner XMTP matching admits or rejects the wrong actor", owner_xmtp_actor_identity_is_lowercase),
        ("seat-actor-identities-case-sensitive", "mutation case-sensitive seat aliases break the helper actor boundary", seat_actor_identity_aliases_are_lowercase),
        ("foreign-actor-accepted", "mutation accepting a foreign actor forges another identity in the activity ledger", foreign_actor_is_rejected_before_any_event_write),
        ("system-actor-rejected", "mutation rejecting the exact system actor breaks legitimate system activity", exact_system_actor_remains_valid),
        ("system-kind-blanket-acceptance", "mutation treating system kind as blanket authorization forges arbitrary actors", system_actor_kind_does_not_authorize_other_ids),
        ("active-seat-signer-rejected", "mutation rejecting a live seat signer prevents legitimate checkpoint recovery", active_seat_xmtp_address_can_sign_checkpoints),
        ("paused-seat-signer-allowed", "mutation letting a paused seat sign revokes the pause boundary", paused_seat_cannot_sign_checkpoints),
        ("removed-seat-signer-allowed", "mutation letting a removed seat sign resurrects revoked access", removed_seat_cannot_sign_checkpoints),
        ("owner-xmtp-signer-omitted", "mutation omitting the owner signer rejects valid recovery anchors", owner_xmtp_address_is_a_checkpoint_signer),
        ("foreign-signer-accepted", "mutation accepting a foreign checkpoint signer forges ledger anchors", foreign_checkpoint_signer_is_rejected_before_write),
        ("stream-owner-case-sensitive-or-rebindable", "mutation rebinding stream ownership lets a case-variant hijack the ledger", checkpoint_stream_owner_is_pinned_case_insensitively),
        ("checkpoint-head-regression-accepted", "mutation accepting a regressing head rewinds the checkpoint chain", checkpoint_head_regression_conflicts_without_write),
        ("same-head-duplicate-writes", "mutation rewriting an identical checkpoint breaks idempotent retry semantics", identical_checkpoint_head_is_idempotent_duplicate),
        ("same-head-conflict-overwrites", "mutation overwriting a conflicting same-sequence head destroys fork evidence", same_sequence_different_hash_conflicts_without_write),
        ("concurrent-insert-without-rollback", "mutation skipping rollback after an insert race poisons the batch transaction", concurrent_checkpoint_insert_rolls_back_before_conflict),
        ("checkpoint-room-lock-after-write", "mutation taking room locks after writes races first-stream ownership claims", checkpoint_room_locks_are_sorted_deduped_and_before_writes),
        ("batched-tie-item-id-asc", "mutation ascending tie order makes home and room feeds disagree", batched_activity_ties_use_descending_item_id),
        ("grouped-feed-sort-ascending", "mutation oldest-first ordering hides fresh activity behind the cap", grouped_activity_feed_is_newest_first_and_capped),
        ("xmtp-approval-title-leaks", "mutation retaining XMTP approval titles leaks encrypted-room plaintext metadata", xmtp_approval_title_is_withheld_while_plaintext_title_is_retained),
        ("hyphenated-capability-token-missed", "mutation missing a hyphenated capability token stores a live secret in workstream metadata", hyphenated_capability_shaped_token_is_rejected),
        ("redis-same-loop-recreates", "mutation recreating clients on one loop multiplies connections and loses single ownership", same_event_loop_reuses_one_redis_client),
        ("redis-loops-share-client", "mutation sharing one Redis client across loops reintroduces cross-loop invalidation", distinct_event_loops_own_distinct_redis_clients),
        ("redis-trip-keeps-stale-loop-clients", "mutation retaining stale loop clients after a breaker trip reuses broken connections", breaker_trip_clears_every_loop_owned_redis_client),
        ("redis-concurrent-create-not-singleflight", "mutation racing same-loop creation leaks duplicate Redis clients", same_loop_redis_creation_is_singleflighted),
        ("email-breaker-keeps-sync-client", "mutation keeping the sync OTP client after a trip reuses a broken Redis connection", email_breaker_clears_sync_and_all_async_clients),
    )
    return run_case_boundary(
        model=MODEL,
        initial=INITIAL,
        simulate=_simulate,
        formatter=fmt,
        specs=SPECS,
        variants=variants,
        mutate=mutate,
        action="evaluate the Wave 117B backend activity and Redis recovery boundary",
    )
