"""Model 65 — Wave 117B agent activity ingest, checkpoint, and merged-read bounds.

Grounding: ``backend/app/activity/service.py`` authorizes agent event ingest by
membership or live unpaused seat, constrains actor aliases to identities the
agent controls, enforces path room equality, and keeps idempotency conflicts
atomic.  The checkpoint path verifies exact signatures, admits only live seat
or owner/member-controlled XMTP signers, and rejects foreign signers before
writes.  The merged and batched readers deduplicate room inputs, cap work,
project safe metadata only, preserve transport-specific approval-title
boundaries, apply exact filters, and rank only the latest checkpoint per
stream.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants

MODEL = "wave117b-agent-activity-merged-read-boundary"
CASE_ORDER = (
    "agent-no-authority-fails-before-room-write",
    "agent-all-seats-paused-denied",
    "agent-removed-seat-not-authority",
    "agent-live-seat-positive",
    "agent-event-room-path-exact",
    "agent-actor-aliases-lowercase-exact",
    "agent-foreign-actor-no-write",
    "agent-event-duplicate-idempotent",
    "agent-event-write-conflicts-atomic",
    "agent-checkpoint-room-path-before-signature",
    "agent-checkpoint-forged-signature-422-no-write",
    "agent-checkpoint-live-seat-signer-accepted",
    "agent-checkpoint-paused-seat-signer-excluded",
    "agent-checkpoint-member-viewer-signer-boundary",
    "agent-checkpoint-owner-and-helper-owner-signers",
    "agent-checkpoint-foreign-signer-no-write",
    "batched-room-ids-deduplicated",
    "batched-empty-rooms-no-query",
    "batched-nonpositive-limit-no-query",
    "batched-limit-capped-200",
    "batched-source-rank-partition-order",
    "batched-input-rooms-present-even-empty",
    "merged-projection-safe-metadata-only",
    "merged-approval-title-transport-boundary",
    "merged-viewer-access-before-read",
    "merged-time-filters-utc-all-branches",
    "merged-actor-filter-cross-branch-exact",
    "merged-app-kind-branch-selection-exact",
    "merged-checkpoint-latest-rank-exact",
    "merged-checkpoint-sort-and-count-consistent",
    "activity-post-validation-errors-sanitized",
    "activity-database-errors-rollback-503",
    "activity-agent-endpoints-require-agent-account",
    "activity-feed-query-bounds-exact",
    "merged-sql-limit-applied-before-materialization",
    "merged-feed-order-created-prefixed-id-desc",
    "merged-checkpoint-room-scoped-before-rank",
    "merged-time-window-inclusive-boundaries",
    "merged-status-filter-cross-branch-exact",
    "merged-split-filter-normalizes-comma-whitespace",
)


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    events: tuple[str, ...] = ()
    writes: int = 0
    rejected: bool = False
    status: int = 0
    error: str = ""
    authority_checked: bool = False
    active_probe_after_authority: bool = False
    access_granted: bool = False
    path_exact: bool = False
    actor_aliases: tuple[str, ...] = ()
    accepted: int = 0
    duplicates: int = 0
    conflict_vector: tuple[str, ...] = ()
    signature_verified: bool = False
    signer_vector: tuple[str, ...] = ()
    rooms: tuple[str, ...] = ()
    query_count: int = 0
    limit: int = 0
    result: tuple[str, ...] = ()
    rank: tuple[str, ...] = ()
    order: tuple[str, ...] = ()
    projection_safe: bool = False
    title_vector: tuple[str, ...] = ()
    access_enforced: bool = False
    filters: tuple[str, ...] = ()
    branches: tuple[str, ...] = ()
    checkpoint_rank: tuple[str, ...] = ()
    checkpoint_order: tuple[str, ...] = ()
    count_consistent: bool = False


INITIAL = tuple(S(case) for case in CASE_ORDER)

CASES = {
    "agent-no-authority-fails-before-room-write": {
        "invariant": "agent ingest without membership or a live seat fails before room probing or writes",
        "mutation": "agent-no-authority-probes-or-writes",
        "mutation_why": "mutation probing or writing before authority leaks room existence and forges activity",
        "expect": {"authority_checked": True, "active_probe_after_authority": True, "rejected": True, "status": 403, "writes": 0},
        "normal": {"authority_checked": True, "active_probe_after_authority": True, "rejected": True, "status": 403, "writes": 0, "events": ("authority-first-no-write",)},
        "mutant": {"active_probe_after_authority": False, "rejected": False, "status": 0, "writes": 1, "events": ("mutation-unauthorized-write",)},
    },
    "agent-all-seats-paused-denied": {
        "invariant": "an agent whose seats are all paused cannot ingest activity",
        "mutation": "agent-all-seats-paused-allowed",
        "mutation_why": "mutation allowing all-paused seats revives a paused assistant's write access",
        "expect": {"access_granted": False, "rejected": True, "status": 403, "writes": 0},
        "normal": {"access_granted": False, "rejected": True, "status": 403, "writes": 0, "events": ("all-paused-seats-denied",)},
        "mutant": {"access_granted": True, "rejected": False, "status": 0, "writes": 1, "events": ("mutation-paused-agent-writes",)},
    },
    "agent-removed-seat-not-authority": {
        "invariant": "a removed seat does not authorize agent activity ingest",
        "mutation": "agent-removed-seat-authorizes",
        "mutation_why": "mutation treating removed seats as authority resurrects revoked room access",
        "expect": {"access_granted": False, "rejected": True, "status": 403, "writes": 0},
        "normal": {"access_granted": False, "rejected": True, "status": 403, "writes": 0, "events": ("removed-seat-not-authority",)},
        "mutant": {"access_granted": True, "rejected": False, "writes": 1, "events": ("mutation-removed-seat-authorizes",)},
    },
    "agent-live-seat-positive": {
        "invariant": "one live unpaused seat remains a positive agent ingest authority",
        "mutation": "agent-live-seat-rejected",
        "mutation_why": "mutation rejecting a live unpaused seat breaks legitimate assistant activity recovery",
        "expect": {"access_granted": True, "rejected": False, "writes": 1},
        "normal": {"access_granted": True, "rejected": False, "writes": 1, "events": ("live-seat-positive-access",)},
        "mutant": {"access_granted": False, "rejected": True, "status": 403, "writes": 0, "events": ("mutation-live-seat-denied",)},
    },
    "agent-event-room-path-exact": {
        "invariant": "agent event room ids must exactly match the request path before any write",
        "mutation": "agent-event-cross-room-write",
        "mutation_why": "mutation accepting a different event room id writes cross-room activity under one authorized path",
        "expect": {"path_exact": False, "rejected": True, "status": 403, "writes": 0},
        "normal": {"path_exact": False, "rejected": True, "status": 403, "writes": 0, "events": ("cross-room-event-rejected-before-write",)},
        "mutant": {"rejected": False, "status": 0, "writes": 1, "events": ("mutation-cross-room-event-written",)},
    },
    "agent-actor-aliases-lowercase-exact": {
        "invariant": "agent actor aliases include only lowercase agent username permission and non-removed seat identities",
        "mutation": "agent-actor-aliases-case-sensitive-or-foreign",
        "mutation_why": "mutation widening or case-confusing actor aliases permits identity substitution in activity",
        "expect": {"actor_aliases": ("agent-id", "agent-username", "permission-xmtp", "seat-id", "seat-agent-user", "seat-agent-key", "seat-xmtp")},
        "normal": {"actor_aliases": ("agent-id", "agent-username", "permission-xmtp", "seat-id", "seat-agent-user", "seat-agent-key", "seat-xmtp"), "writes": 1, "events": ("agent-actor-aliases-exact-lowercase",)},
        "mutant": {"actor_aliases": ("Agent-ID", "foreign-user", "removed-seat-xmtp"), "events": ("mutation-agent-actor-aliases-wide",)},
    },
    "agent-foreign-actor-no-write": {
        "invariant": "a foreign agent actor id is rejected before any activity write",
        "mutation": "agent-foreign-actor-written",
        "mutation_why": "mutation accepting a foreign actor id forges another user or seat in the activity ledger",
        "expect": {"rejected": True, "status": 403, "writes": 0},
        "normal": {"rejected": True, "status": 403, "writes": 0, "events": ("foreign-actor-rejected-before-write",)},
        "mutant": {"rejected": False, "status": 0, "writes": 1, "events": ("mutation-foreign-actor-written",)},
    },
    "agent-event-duplicate-idempotent": {
        "invariant": "an identical agent activity event retry is an idempotent duplicate",
        "mutation": "agent-event-duplicate-rewritten",
        "mutation_why": "mutation rewriting an identical retry breaks safe client retry semantics",
        "expect": {"accepted": 0, "duplicates": 1, "writes": 0},
        "normal": {"accepted": 0, "duplicates": 1, "writes": 0, "events": ("identical-event-idempotent-duplicate",)},
        "mutant": {"accepted": 1, "duplicates": 0, "writes": 1, "events": ("mutation-identical-event-rewritten",)},
    },
    "agent-event-write-conflicts-atomic": {
        "invariant": "agent event id conflicts and concurrent insert conflicts are atomic without partial writes",
        "mutation": "agent-event-conflict-partial-write",
        "mutation_why": "mutation committing partial conflict state destroys event idempotency evidence",
        "expect": {"conflict_vector": ("same-id-different:409-no-write", "concurrent-insert:409-rollback-no-write"), "writes": 0},
        "normal": {"conflict_vector": ("same-id-different:409-no-write", "concurrent-insert:409-rollback-no-write"), "writes": 0, "rejected": True, "status": 409, "events": ("event-conflicts-atomic",)},
        "mutant": {"conflict_vector": ("same-id-different:overwrite", "concurrent-insert:partial-commit"), "writes": 1, "rejected": False, "status": 0, "events": ("mutation-event-conflict-partial-write",)},
    },
    "agent-checkpoint-room-path-before-signature": {
        "invariant": "agent checkpoint room mismatch is rejected before signature verification or writes",
        "mutation": "agent-checkpoint-cross-room-verified-or-written",
        "mutation_why": "mutation verifying or writing a cross-room checkpoint can anchor a foreign ledger under one authorized path",
        "expect": {"path_exact": False, "signature_verified": False, "rejected": True, "status": 403, "writes": 0},
        "normal": {"path_exact": False, "signature_verified": False, "rejected": True, "status": 403, "writes": 0, "events": ("checkpoint-room-mismatch-before-signature",)},
        "mutant": {"signature_verified": True, "rejected": False, "status": 0, "writes": 1, "events": ("mutation-cross-room-checkpoint-written",)},
    },
    "agent-checkpoint-forged-signature-422-no-write": {
        "invariant": "a forged agent checkpoint signature is a 422 before any write",
        "mutation": "agent-checkpoint-forged-signature-written",
        "mutation_why": "mutation accepting a forged checkpoint signature anchors attacker-controlled ledger history",
        "expect": {"signature_verified": False, "rejected": True, "status": 422, "writes": 0},
        "normal": {"signature_verified": False, "rejected": True, "status": 422, "writes": 0, "events": ("forged-signature-422-no-write",)},
        "mutant": {"signature_verified": True, "rejected": False, "status": 0, "writes": 1, "events": ("mutation-forged-signature-written",)},
    },
    "agent-checkpoint-live-seat-signer-accepted": {
        "invariant": "a live agent seat XMTP signer remains valid for checkpoints",
        "mutation": "agent-checkpoint-live-seat-signer-rejected",
        "mutation_why": "mutation rejecting a live seat signer breaks legitimate checkpoint recovery",
        "expect": {"signer_vector": ("live-seat-xmtp:accepted",), "writes": 1, "rejected": False},
        "normal": {"signer_vector": ("live-seat-xmtp:accepted",), "writes": 1, "rejected": False, "events": ("live-seat-signer-accepted",)},
        "mutant": {"signer_vector": ("live-seat-xmtp:rejected",), "writes": 0, "rejected": True, "status": 403, "events": ("mutation-live-seat-signer-rejected",)},
    },
    "agent-checkpoint-paused-seat-signer-excluded": {
        "invariant": "a paused agent seat XMTP signer cannot sign checkpoints",
        "mutation": "agent-checkpoint-paused-seat-signer-accepted",
        "mutation_why": "mutation accepting paused seat signers bypasses the operator's pause control",
        "expect": {"signer_vector": ("paused-seat-xmtp:excluded",), "rejected": True, "status": 403, "writes": 0},
        "normal": {"signer_vector": ("paused-seat-xmtp:excluded",), "rejected": True, "status": 403, "writes": 0, "events": ("paused-seat-signer-excluded",)},
        "mutant": {"signer_vector": ("paused-seat-xmtp:accepted",), "rejected": False, "status": 0, "writes": 1, "events": ("mutation-paused-seat-signs",)},
    },
    "agent-checkpoint-member-viewer-signer-boundary": {
        "invariant": "controlled owner and member permission addresses sign agent checkpoints while viewer addresses do not",
        "mutation": "agent-checkpoint-viewer-signs-or-member-denied",
        "mutation_why": "mutation inverting this boundary either escalates read-only viewers or blocks legitimate members",
        "expect": {"signer_vector": ("owner-permission:accepted", "member-permission:accepted", "viewer-permission:excluded")},
        "normal": {"signer_vector": ("owner-permission:accepted", "member-permission:accepted", "viewer-permission:excluded"), "events": ("member-viewer-signer-boundary-exact",)},
        "mutant": {"signer_vector": ("owner-permission:excluded", "member-permission:excluded", "viewer-permission:accepted"), "events": ("mutation-member-viewer-inverted",)},
    },
    "agent-checkpoint-owner-and-helper-owner-signers": {
        "invariant": "agent owner and helper-owner permission addresses are included as checkpoint signers",
        "mutation": "agent-checkpoint-owner-signers-omitted",
        "mutation_why": "mutation omitting owner signers rejects valid recovery anchors for the controlling users",
        "expect": {"signer_vector": ("agent-owner-permission:included", "helper-owner-permission:included")},
        "normal": {"signer_vector": ("agent-owner-permission:included", "helper-owner-permission:included"), "events": ("owner-signers-included",)},
        "mutant": {"signer_vector": ("agent-owner-permission:omitted", "helper-owner-permission:omitted"), "events": ("mutation-owner-signers-omitted",)},
    },
    "agent-checkpoint-foreign-signer-no-write": {
        "invariant": "a foreign checkpoint signer is rejected before any checkpoint write",
        "mutation": "agent-checkpoint-foreign-signer-written",
        "mutation_why": "mutation accepting a foreign signer forges checkpoint anchors for the room ledger",
        "expect": {"rejected": True, "status": 403, "writes": 0},
        "normal": {"rejected": True, "status": 403, "writes": 0, "events": ("foreign-signer-rejected-before-write",)},
        "mutant": {"rejected": False, "status": 0, "writes": 1, "events": ("mutation-foreign-signer-written",)},
    },
    "batched-room-ids-deduplicated": {
        "invariant": "batched activity room ids are deduplicated before the constant-query read",
        "mutation": "batched-room-ids-duplicated",
        "mutation_why": "mutation duplicating room ids multiplies SQL input rows and breaks constant-query scaling",
        "expect": {"rooms": ("room-a", "room-b"), "query_count": 1},
        "normal": {"rooms": ("room-a", "room-b"), "query_count": 1, "events": ("room-ids-deduplicated-one-query",)},
        "mutant": {"rooms": ("room-a", "room-a", "room-b"), "query_count": 2, "events": ("mutation-room-ids-duplicated",)},
    },
    "batched-empty-rooms-no-query": {
        "invariant": "empty batched activity input returns an empty result without SQL",
        "mutation": "batched-empty-rooms-query",
        "mutation_why": "mutation querying for an empty room set wastes the constant-query boundary",
        "expect": {"result": (), "query_count": 0},
        "normal": {"result": (), "query_count": 0, "events": ("empty-input-no-query",)},
        "mutant": {"query_count": 1, "events": ("mutation-empty-input-query",)},
    },
    "batched-nonpositive-limit-no-query": {
        "invariant": "a nonpositive batched activity limit returns empty per-room results without SQL",
        "mutation": "batched-nonpositive-limit-queries",
        "mutation_why": "mutation querying with a nonpositive limit can produce unbounded or invalid row windows",
        "expect": {"result": ("room-a:empty",), "query_count": 0, "limit": 0},
        "normal": {"result": ("room-a:empty",), "query_count": 0, "limit": 0, "events": ("nonpositive-limit-no-query",)},
        "mutant": {"result": ("room-a:rows",), "query_count": 1, "events": ("mutation-nonpositive-limit-queries",)},
    },
    "batched-limit-capped-200": {
        "invariant": "the batched activity per-source limit is capped at 200",
        "mutation": "batched-limit-uncapped",
        "mutation_why": "mutation removing the cap makes home activity reads unbounded",
        "expect": {"limit": 200, "query_count": 1},
        "normal": {"limit": 200, "query_count": 1, "events": ("limit-capped-at-200",)},
        "mutant": {"limit": 100000, "events": ("mutation-limit-uncapped",)},
    },
    "batched-source-rank-partition-order": {
        "invariant": "batched activity ranks each room/source partition by created time and item id descending",
        "mutation": "batched-source-rank-wrong-partition-or-order",
        "mutation_why": "mutation changing rank partitioning or tie order mixes sources and hides fresh activity",
        "expect": {"rank": ("partition:section+room", "created_at:desc", "item_id:desc", "source_rank<=limit")},
        "normal": {"rank": ("partition:section+room", "created_at:desc", "item_id:desc", "source_rank<=limit"), "events": ("source-rank-exact",)},
        "mutant": {"rank": ("partition:room-only", "created_at:asc", "item_id:asc", "source_rank-unbounded"), "events": ("mutation-source-rank-wrong",)},
    },
    "batched-input-rooms-present-even-empty": {
        "invariant": "batched activity results contain every deduplicated input room even when it has no rows",
        "mutation": "batched-empty-room-key-omitted",
        "mutation_why": "mutation omitting empty room keys makes callers mistake an authorized empty room for a missing room",
        "expect": {"rooms": ("room-a", "room-b"), "result": ("room-a:empty", "room-b:empty")},
        "normal": {"rooms": ("room-a", "room-b"), "result": ("room-a:empty", "room-b:empty"), "events": ("all-input-room-keys-present",)},
        "mutant": {"result": ("room-a:empty",), "events": ("mutation-empty-room-key-omitted",)},
    },
    "merged-projection-safe-metadata-only": {
        "invariant": "merged activity projects safe metadata and never task queries results payloads or approval descriptions",
        "mutation": "merged-projection-includes-body-fields",
        "mutation_why": "mutation projecting body fields leaks encrypted-room plaintext into the Hub activity feed",
        "expect": {"projection_safe": True},
        "normal": {"projection_safe": True, "events": ("safe-metadata-projection-only",)},
        "mutant": {"projection_safe": False, "events": ("mutation-body-fields-projected",)},
    },
    "merged-approval-title-transport-boundary": {
        "invariant": "approval titles are emitted only for plaintext rooms and withheld for XMTP rooms",
        "mutation": "merged-approval-title-transport-inverted",
        "mutation_why": "mutation inverting the transport boundary leaks XMTP plaintext metadata or hides legitimate plaintext metadata",
        "expect": {"title_vector": ("xmtp:none", "plaintext:title")},
        "normal": {"title_vector": ("xmtp:none", "plaintext:title"), "events": ("approval-title-transport-boundary-exact",)},
        "mutant": {"title_vector": ("xmtp:title", "plaintext:none"), "events": ("mutation-title-boundary-inverted",)},
    },
    "merged-viewer-access-before-read": {
        "invariant": "merged activity requires at least viewer access before reading any branch",
        "mutation": "merged-activity-read-without-viewer",
        "mutation_why": "mutation reading before viewer authorization exposes cross-room metadata",
        "expect": {"access_enforced": True, "rejected": True, "status": 403, "query_count": 0},
        "normal": {"access_enforced": True, "rejected": True, "status": 403, "query_count": 0, "events": ("viewer-access-before-read",)},
        "mutant": {"access_enforced": False, "rejected": False, "status": 0, "query_count": 1, "events": ("mutation-unauthorized-activity-read",)},
    },
    "merged-time-filters-utc-all-branches": {
        "invariant": "merged activity applies UTC-normalized since and until filters to every included branch",
        "mutation": "merged-time-filters-naive-or-branch-missing",
        "mutation_why": "mutation skipping UTC normalization or one branch can reintroduce revoked or out-of-window activity",
        "expect": {"filters": ("since:utc", "until:utc", "activity:both", "task_event:both", "approval:both")},
        "normal": {"filters": ("since:utc", "until:utc", "activity:both", "task_event:both", "approval:both"), "events": ("time-filters-utc-all-branches",)},
        "mutant": {"filters": ("since:naive", "until:naive", "activity:both", "task_event:none", "approval:none"), "events": ("mutation-time-filters-broken",)},
    },
    "merged-actor-filter-cross-branch-exact": {
        "invariant": "merged actor filtering is case-insensitive for activity and tasks and matches approval requestor or decider",
        "mutation": "merged-actor-filter-case-sensitive-or-branch-wrong",
        "mutation_why": "mutation narrowing actor filtering incorrectly hides accountable activity or matches the wrong identity",
        "expect": {"filters": ("activity:actor-lower", "task:source-agent-lower", "approval:requestor-or-decided-by-lower")},
        "normal": {"filters": ("activity:actor-lower", "task:source-agent-lower", "approval:requestor-or-decided-by-lower"), "events": ("actor-filter-cross-branch-exact",)},
        "mutant": {"filters": ("activity:actor-case-sensitive", "task:missing", "approval:requestor-only"), "events": ("mutation-actor-filter-broken",)},
    },
    "merged-app-kind-branch-selection-exact": {
        "invariant": "merged app and kind filters include task and approval branches only under exact branch rules",
        "mutation": "merged-app-kind-branch-selection-wrong",
        "mutation_why": "mutation widening branch selection can expose approvals or task metadata the caller filtered out",
        "expect": {"branches": ("app-set:activity-only", "kinds-without-approval:no-approval", "default:activity-task-approval")},
        "normal": {"branches": ("app-set:activity-only", "kinds-without-approval:no-approval", "default:activity-task-approval"), "events": ("branch-selection-exact",)},
        "mutant": {"branches": ("app-set:all-branches", "kinds-without-approval:approval", "default:activity-only"), "events": ("mutation-branch-selection-wrong",)},
    },
    "merged-checkpoint-latest-rank-exact": {
        "invariant": "merged checkpoints rank each stream by head sequence creation time and id descending",
        "mutation": "merged-checkpoint-rank-wrong",
        "mutation_why": "mutation choosing the wrong checkpoint can present a regressed or forked ledger head as latest",
        "expect": {"checkpoint_rank": ("partition:stream", "head_seq:desc", "created_at:desc", "id:desc", "rank:1")},
        "normal": {"checkpoint_rank": ("partition:stream", "head_seq:desc", "created_at:desc", "id:desc", "rank:1"), "events": ("checkpoint-rank-exact",)},
        "mutant": {"checkpoint_rank": ("partition:room", "head_seq:asc", "created_at:asc", "id:asc", "rank:any"), "events": ("mutation-checkpoint-rank-wrong",)},
    },
    "merged-checkpoint-sort-and-count-consistent": {
        "invariant": "merged checkpoint output is sorted by stream id and the feed count matches emitted items",
        "mutation": "merged-checkpoint-sort-or-count-inconsistent",
        "mutation_why": "mutation scrambling checkpoint order or count makes clients disagree about ledger and feed completeness",
        "expect": {"checkpoint_order": ("stream-a", "stream-b"), "count_consistent": True},
        "normal": {"checkpoint_order": ("stream-a", "stream-b"), "count_consistent": True, "events": ("checkpoint-order-and-count-consistent",)},
        "mutant": {"checkpoint_order": ("stream-b", "stream-a"), "count_consistent": False, "events": ("mutation-checkpoint-order-count-broken",)},
    },
    "activity-post-validation-errors-sanitized": {
        "invariant": "activity POST validation failures return the fixed metadata error without echoed input or unknown keys",
        "mutation": "activity-post-validation-error-echoes-input",
        "mutation_why": "mutation echoing validation input leaks attacker-controlled activity metadata back through API errors",
        "expect": {"rejected": True, "status": 422, "error": "invalid-activity-metadata-fixed", "writes": 0},
        "normal": {"rejected": True, "status": 422, "error": "invalid-activity-metadata-fixed", "writes": 0, "events": ("post-validation-error-sanitized",)},
        "mutant": {"error": "echoed-input-and-unknown-keys", "events": ("mutation-validation-error-echoes-input",)},
    },
    "activity-database-errors-rollback-503": {
        "invariant": "activity database errors roll back the session and become a fixed 503 without SQL details",
        "mutation": "activity-database-error-partial-commit-or-details",
        "mutation_why": "mutation skipping rollback or exposing SQL details can leak parameters and preserve partial writes",
        "expect": {"conflict_vector": ("rollback-attempted", "503-fixed", "sql-details:withheld"), "status": 503, "writes": 0},
        "normal": {"conflict_vector": ("rollback-attempted", "503-fixed", "sql-details:withheld"), "status": 503, "writes": 0, "events": ("database-error-rollback-fixed-503",)},
        "mutant": {"conflict_vector": ("rollback-skipped", "500-sql-details", "sql-details:exposed"), "status": 500, "writes": 1, "events": ("mutation-database-error-exposed",)},
    },
    "activity-agent-endpoints-require-agent-account": {
        "invariant": "room-scoped activity ingest endpoints reject non-agent accounts before service access",
        "mutation": "activity-agent-endpoint-accepts-member-account",
        "mutation_why": "mutation accepting ordinary member accounts bypasses the agent-only ingest boundary",
        "expect": {"rejected": True, "status": 403, "access_granted": False, "writes": 0},
        "normal": {"rejected": True, "status": 403, "access_granted": False, "writes": 0, "events": ("non-agent-rejected-before-service",)},
        "mutant": {"rejected": False, "status": 0, "access_granted": True, "writes": 1, "events": ("mutation-member-account-ingests",)},
    },
    "activity-feed-query-bounds-exact": {
        "invariant": "activity feed query parameters use the exact actor app kind status and limit bounds",
        "mutation": "activity-feed-query-bounds-widened",
        "mutation_why": "mutation widening query bounds turns filter parameters into oversized or unbounded read controls",
        "expect": {"filters": ("actor:max128", "app:max32", "kind:max200", "status:max200", "limit:ge1-leMAX_LIMIT"), "limit": 200},
        "normal": {"filters": ("actor:max128", "app:max32", "kind:max200", "status:max200", "limit:ge1-leMAX_LIMIT"), "limit": 200, "events": ("feed-query-bounds-exact",)},
        "mutant": {"filters": ("actor:unbounded", "app:unbounded", "kind:unbounded", "status:unbounded", "limit:unbounded"), "limit": 100000, "events": ("mutation-feed-query-bounds-widened",)},
    },
    "merged-sql-limit-applied-before-materialization": {
        "invariant": "merged activity SQL applies the requested limit before rows are materialized",
        "mutation": "merged-sql-limit-removed",
        "mutation_why": "mutation removing the SQL limit materializes unbounded merged activity rows in memory",
        "expect": {"limit": 100, "query_count": 1, "result": ("sql-window:bounded",)},
        "normal": {"limit": 100, "query_count": 1, "result": ("sql-window:bounded",), "events": ("sql-limit-before-materialization",)},
        "mutant": {"limit": 0, "result": ("sql-window:unbounded",), "events": ("mutation-sql-limit-removed",)},
    },
    "merged-feed-order-created-prefixed-id-desc": {
        "invariant": "merged feed rows sort by created time descending and source-prefixed item id descending",
        "mutation": "merged-feed-order-created-or-id-ascending",
        "mutation_why": "mutation changing feed ordering can hide fresh activity or make tie order client-dependent",
        "expect": {"order": ("created_at:desc", "prefixed_item_id:desc", "evt:z9", "evt:m5")},
        "normal": {"order": ("created_at:desc", "prefixed_item_id:desc", "evt:z9", "evt:m5"), "events": ("merged-feed-order-exact",)},
        "mutant": {"order": ("created_at:asc", "raw_item_id:asc", "evt:m5", "evt:z9"), "events": ("mutation-merged-feed-order-wrong",)},
    },
    "merged-checkpoint-room-scoped-before-rank": {
        "invariant": "merged checkpoint ranking is scoped to the requested room before choosing stream heads",
        "mutation": "merged-checkpoint-cross-room-ranked",
        "mutation_why": "mutation ranking checkpoints across rooms can expose or select a foreign room ledger head",
        "expect": {"rooms": ("room-a",), "checkpoint_rank": ("room-scoped", "partition:stream", "rank:1")},
        "normal": {"rooms": ("room-a",), "checkpoint_rank": ("room-scoped", "partition:stream", "rank:1"), "events": ("checkpoint-room-scoped-before-rank",)},
        "mutant": {"rooms": ("room-a", "room-b"), "checkpoint_rank": ("cross-room", "partition:stream", "rank:any"), "events": ("mutation-checkpoint-cross-room-ranked",)},
    },
    "merged-time-window-inclusive-boundaries": {
        "invariant": "merged activity since and until filters are inclusive exact time-window boundaries",
        "mutation": "merged-time-window-exclusive-boundaries",
        "mutation_why": "mutation making boundaries exclusive drops events exactly at the requested window edge",
        "expect": {"filters": ("activity:>=since<=until", "task_event:>=since<=until", "approval:>=since<=until")},
        "normal": {"filters": ("activity:>=since<=until", "task_event:>=since<=until", "approval:>=since<=until"), "events": ("time-window-inclusive-all-branches",)},
        "mutant": {"filters": ("activity:>since<until", "task_event:>since<until", "approval:>since<until"), "events": ("mutation-time-window-exclusive",)},
    },
    "merged-status-filter-cross-branch-exact": {
        "invariant": "merged status filtering applies to activity status task status and approval status in their branches",
        "mutation": "merged-status-filter-branch-missing",
        "mutation_why": "mutation skipping one branch status filter can reintroduce activity the caller excluded",
        "expect": {"filters": ("activity:status-in", "task:task-status-in", "approval:approval-status-in")},
        "normal": {"filters": ("activity:status-in", "task:task-status-in", "approval:approval-status-in"), "events": ("status-filter-cross-branch-exact",)},
        "mutant": {"filters": ("activity:status-in", "task:missing", "approval:missing"), "events": ("mutation-status-filter-missing",)},
    },
    "merged-split-filter-normalizes-comma-whitespace": {
        "invariant": "comma filters trim whitespace discard empty parts and treat all-empty input as absent",
        "mutation": "merged-split-filter-preserves-empty-or-whitespace",
        "mutation_why": "mutation preserving whitespace or empty terms makes exact filters mismatch valid values or hide all activity",
        "expect": {"filters": ("input:' approval, ,task ':{'approval','task'}", "input:' , ,':absent")},
        "normal": {"filters": ("input:' approval, ,task ':{'approval','task'}", "input:' , ,':absent"), "events": ("split-filter-normalized",)},
        "mutant": {"filters": ("input:' approval, ,task ':{' approval','','task '}", "input:' , ,':empty-set"), "events": ("mutation-split-filter-unnormalized",)},
    },
}


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return (
        f"backend65[{s.case}, status={s.status}, writes={s.writes}, rooms={s.rooms}, "
        f"limit={s.limit}, outcome={s.outcome}]"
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
        action="evaluate the Wave 117B agent activity checkpoint and merged read boundary",
    )
