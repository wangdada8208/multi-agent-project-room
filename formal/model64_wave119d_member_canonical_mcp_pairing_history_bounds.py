"""Model 64 — Wave 119D member canonicalization, MCP approval, pairing, and history bounds.

Grounding: ``workers/xmtp-member/src/canonical.ts`` fails closed on cyclic,
over-deep, over-wide, or node-exhausting canonical values while preserving
stable key order and ordinary shared references.  ``mcp.ts`` reads approval
state only through bounded private no-follow handles, serializes issuance per
state directory, and consumes approvals exactly once.  ``pairingCredentials``
uses the same bounded private read for ownership metadata so malformed or
oversized metadata cannot authorize deletion of generated secrets.
``roomHistorySync.ts`` rejects malformed paging and timestamp input before
trust or paging work, while ``secureFile.ts`` validates bounds before opening.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary

MODEL = "wave119d-member-canonical-mcp-pairing-history-boundary"
CASES = (
    "canonical-cycle-rejected",
    "canonical-depth-exhaustion-rejected",
    "canonical-array-exact-cap-accepted",
    "canonical-array-over-cap-rejected",
    "canonical-node-budget-rejected",
    "canonical-key-order-deterministic",
    "canonical-undefined-shape",
    "canonical-shared-noncycle-accepted",
    "mcp-valid-private-approval-read",
    "mcp-malformed-approval-pruned",
    "mcp-oversize-approval-pruned",
    "mcp-loose-mode-approval-pruned",
    "mcp-symlink-victim-preserved",
    "mcp-prune-before-write-cap",
    "mcp-issue-chain-serialized",
    "mcp-consume-exact-single-use",
    "mcp-consume-mismatch-retained",
    "mcp-expired-approval-unlinked",
    "pairing-ownership-private-bounded-read",
    "pairing-oversize-ownership-no-key-delete",
    "pairing-wrong-seat-no-delete-or-unlink",
    "secure-invalid-maxbytes-before-open",
    "secure-private-requires-maxbytes",
    "secure-symlink-read-refused",
    "history-invalid-maxpages-before-conversation",
    "history-unsafe-number-rejected",
    "history-nondigit-string-rejected",
    "history-negative-bigint-rejected",
    "history-invalid-fallback-date-rejected",
    "history-zero-cursor-overlap-deduped",
)


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    rejected: bool = False
    error: str = ""
    accepted: bool = False
    canonical: str = ""
    array_items: int = 0
    max_bytes: int = 0
    require_private: bool = False
    nofollow: bool = False
    retained: bool = False
    victim_preserved: bool = False
    files_after: int = 0
    prune_before_write: bool = False
    serialized: bool = False
    consumed: bool = False
    original_unlinked: bool = False
    claim_removed: bool = False
    ownership_read: bool = False
    key_deleted: bool = False
    ownership_unlinked: bool = False
    open_attempted: bool = False
    conversation_called: bool = False
    after_ns: int = -1
    deduped: bool = False
    scanned: int = 0
    captured: int = 0
    events: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASES)


def _simulate(case: str, mutation: str) -> dict:
    events: list[str] = []
    base = {"terminal": True, "outcome": "done", "events": ()}

    if case == "canonical-cycle-rejected":
        bad = mutation == "canonical-cycle-serializes"
        events.append("canonical-cycle-fails-closed" if not bad else "mutation-cycle-serialized")
        base.update(rejected=not bad, error="" if bad else "canonical_json_unsupported", canonical="{}" if bad else "")
    elif case == "canonical-depth-exhaustion-rejected":
        bad = mutation == "canonical-depth-unbounded"
        events.append("canonical-depth-exhaustion-fails-closed" if not bad else "mutation-depth-unbounded")
        base.update(rejected=not bad, error="" if bad else "canonical_json_unsupported")
    elif case == "canonical-array-exact-cap-accepted":
        bad = mutation == "canonical-array-cap-off-by-one"
        events.append("canonical-array-exact-cap-accepted" if not bad else "mutation-exact-cap-rejected")
        base.update(accepted=not bad, rejected=bad, array_items=4096, canonical="[0,0]")
    elif case == "canonical-array-over-cap-rejected":
        bad = mutation == "canonical-array-over-cap-accepted"
        events.append("canonical-array-over-cap-rejected" if not bad else "mutation-over-cap-accepted")
        base.update(rejected=not bad, accepted=bad, array_items=4097, error="" if bad else "canonical_json_unsupported")
    elif case == "canonical-node-budget-rejected":
        bad = mutation == "canonical-node-budget-unbounded"
        events.append("canonical-node-budget-fails-closed" if not bad else "mutation-node-budget-unbounded")
        base.update(rejected=not bad, error="" if bad else "canonical_json_unsupported")
    elif case == "canonical-key-order-deterministic":
        bad = mutation == "canonical-key-order-unstable"
        normal = '{"a":1,"b":2}'
        events.append("canonical-object-keys-are-sorted" if not bad else "mutation-key-order-unstable")
        base.update(accepted=True, canonical='{"b":2,"a":1}' if bad else normal)
    elif case == "canonical-undefined-shape":
        bad = mutation == "canonical-undefined-shape-changed"
        normal = '{"arr":[null]}'
        events.append("undefined-object-fields-drop-array-items-become-null" if not bad else "mutation-undefined-shape-changed")
        base.update(accepted=True, canonical='{"arr":[]}' if bad else normal)
    elif case == "canonical-shared-noncycle-accepted":
        bad = mutation == "canonical-shared-reference-rejected"
        normal = '{"left":{"x":1},"right":{"x":1}}'
        events.append("shared-noncyclic-reference-is-not-a-cycle" if not bad else "mutation-shared-reference-rejected")
        base.update(accepted=not bad, rejected=bad, canonical="" if bad else normal, error="canonical_json_unsupported" if bad else "")
    elif case == "mcp-valid-private-approval-read":
        bad = mutation == "mcp-approval-unbounded-follow-read"
        events.append("approval-read-is-private-bounded-and-nofollow" if not bad else "mutation-unbounded-follow-read")
        base.update(accepted=True, max_bytes=0 if bad else 4096, require_private=not bad, nofollow=not bad)
    elif case == "mcp-malformed-approval-pruned":
        bad = mutation == "mcp-malformed-approval-retained"
        events.append("malformed-approval-is-not-trusted-or-retained" if not bad else "mutation-malformed-retained")
        base.update(retained=bad, files_after=2 if bad else 1)
    elif case == "mcp-oversize-approval-pruned":
        bad = mutation == "mcp-oversize-approval-retained"
        events.append("oversize-approval-is-pruned" if not bad else "mutation-oversize-retained")
        base.update(retained=bad, files_after=2 if bad else 1)
    elif case == "mcp-loose-mode-approval-pruned":
        bad = mutation == "mcp-loose-mode-approval-retained"
        events.append("loose-mode-approval-is-pruned" if not bad else "mutation-loose-mode-retained")
        base.update(retained=bad, files_after=2 if bad else 1)
    elif case == "mcp-symlink-victim-preserved":
        bad = mutation == "mcp-symlink-victim-deleted"
        events.append("symlink-approval-entry-removed-victim-preserved" if not bad else "mutation-symlink-victim-deleted")
        base.update(victim_preserved=not bad, retained=False)
    elif case == "mcp-prune-before-write-cap":
        bad = mutation == "mcp-write-before-prune-over-cap"
        events.append("approval-prune-runs-before-write-and-caps-at-64" if not bad else "mutation-write-before-prune")
        base.update(prune_before_write=not bad, files_after=65 if bad else 64)
    elif case == "mcp-issue-chain-serialized":
        bad = mutation == "mcp-issue-chain-parallel"
        events.append("approval-issuance-is-serialized-per-state-directory" if not bad else "mutation-parallel-issuance")
        base.update(serialized=not bad)
    elif case == "mcp-consume-exact-single-use":
        bad = mutation == "mcp-consume-replayable"
        events.append("exact-approval-consumes-once-and-removes-claim" if not bad else "mutation-approval-replayable")
        base.update(consumed=True, original_unlinked=not bad, claim_removed=True)
    elif case == "mcp-consume-mismatch-retained":
        bad = mutation == "mcp-consume-mismatch-consumes"
        events.append("room-or-text-mismatch-does-not-consume-approval" if not bad else "mutation-mismatch-consumes")
        base.update(consumed=bad, original_unlinked=bad, claim_removed=True)
    elif case == "mcp-expired-approval-unlinked":
        bad = mutation == "mcp-expired-approval-retained-or-accepted"
        events.append("expired-or-implausible-approval-unlinks-and-fails" if not bad else "mutation-expired-accepted")
        base.update(consumed=bad, original_unlinked=not bad, claim_removed=True)
    elif case == "pairing-ownership-private-bounded-read":
        bad = mutation == "pairing-ownership-unbounded-follow-read"
        events.append("pairing-ownership-read-is-private-bounded-and-nofollow" if not bad else "mutation-pairing-ownership-unsafe-read")
        base.update(ownership_read=True, max_bytes=0 if bad else 16 * 1024, require_private=not bad, nofollow=not bad)
    elif case == "pairing-oversize-ownership-no-key-delete":
        bad = mutation == "pairing-oversize-ownership-deletes-key"
        events.append("oversize-ownership-cannot-authorize-key-deletion" if not bad else "mutation-oversize-deletes-key")
        base.update(key_deleted=bad)
    elif case == "pairing-wrong-seat-no-delete-or-unlink":
        bad = mutation == "pairing-wrong-seat-deletes-key"
        events.append("wrong-seat-ownership-authorizes-no-cleanup" if not bad else "mutation-wrong-seat-deletes")
        base.update(key_deleted=bad, ownership_unlinked=bad)
    elif case == "secure-invalid-maxbytes-before-open":
        bad = mutation == "secure-invalid-maxbytes-opens"
        events.append("invalid-state-file-maxbytes-rejects-before-open" if not bad else "mutation-invalid-maxbytes-opens")
        base.update(rejected=not bad, error="" if bad else "invalid_state_file_max_bytes", open_attempted=bad)
    elif case == "secure-private-requires-maxbytes":
        bad = mutation == "secure-private-without-maxbytes-opens"
        events.append("private-state-read-requires-a-byte-cap-before-open" if not bad else "mutation-private-read-unbounded")
        base.update(rejected=not bad, error="" if bad else "invalid_state_file_max_bytes", open_attempted=bad)
    elif case == "secure-symlink-read-refused":
        bad = mutation == "secure-symlink-read-followed"
        events.append("state-file-symlink-is-refused-with-label" if not bad else "mutation-symlink-followed")
        base.update(rejected=not bad, error="" if bad else "MCP approval is a symlink; refusing to load", accepted=bad)
    elif case == "history-invalid-maxpages-before-conversation":
        bad = mutation == "history-invalid-maxpages-calls-conversation"
        events.append("invalid-history-maxpages-rejected-before-conversation" if not bad else "mutation-invalid-maxpages-pages")
        base.update(rejected=not bad, error="" if bad else "invalid_history_max_pages", conversation_called=bad)
    elif case == "history-unsafe-number-rejected":
        bad = mutation == "history-unsafe-number-coerced"
        events.append("unsafe-history-number-timestamp-rejected" if not bad else "mutation-unsafe-number-coerced")
        base.update(rejected=not bad, error="" if bad else "invalid_history_message_timestamp")
    elif case == "history-nondigit-string-rejected":
        bad = mutation == "history-nondigit-string-coerced"
        events.append("nondigit-history-string-timestamp-rejected" if not bad else "mutation-nondigit-string-coerced")
        base.update(rejected=not bad, error="" if bad else "invalid_history_message_timestamp")
    elif case == "history-negative-bigint-rejected":
        bad = mutation == "history-negative-bigint-accepted"
        events.append("negative-history-bigint-timestamp-rejected" if not bad else "mutation-negative-bigint-accepted")
        base.update(rejected=not bad, error="" if bad else "invalid_history_message_timestamp")
    elif case == "history-invalid-fallback-date-rejected":
        bad = mutation == "history-invalid-date-fallback"
        events.append("invalid-fallback-date-rejected" if not bad else "mutation-invalid-date-fallback")
        base.update(rejected=not bad, error="" if bad else "invalid_history_message_timestamp")
    elif case == "history-zero-cursor-overlap-deduped":
        bad = mutation == "history-zero-cursor-underflows-or-duplicates"
        events.append("zero-cursor-clamps-and-overlap-is-deduped" if not bad else "mutation-zero-cursor-underflow")
        base.update(after_ns=-1 if bad else 0, deduped=not bad, scanned=1, captured=1 if bad else 0)
    else:
        raise AssertionError(case)
    base["events"] = tuple(events)
    return base


def fmt(s: S) -> str:
    return f"member64[{s.case}, rejected={s.rejected}, error={s.error or '-'}, files={s.files_after}, after={s.after_ns}]"


def canonical_cycles_fail_closed(s: S) -> bool:
    return not s.terminal or s.case != "canonical-cycle-rejected" or (s.rejected and s.error == "canonical_json_unsupported" and not s.canonical)


def canonical_depth_exhaustion_fails_closed(s: S) -> bool:
    return not s.terminal or s.case != "canonical-depth-exhaustion-rejected" or (s.rejected and s.error == "canonical_json_unsupported")


def canonical_array_exact_cap_is_accepted(s: S) -> bool:
    return not s.terminal or s.case != "canonical-array-exact-cap-accepted" or (s.accepted and not s.rejected and s.array_items == 4096)


def canonical_array_over_cap_is_rejected(s: S) -> bool:
    return not s.terminal or s.case != "canonical-array-over-cap-rejected" or (s.rejected and not s.accepted and s.array_items == 4097)


def canonical_node_budget_exhaustion_is_rejected(s: S) -> bool:
    return not s.terminal or s.case != "canonical-node-budget-rejected" or (s.rejected and s.error == "canonical_json_unsupported")


def canonical_object_keys_are_deterministically_sorted(s: S) -> bool:
    return not s.terminal or s.case != "canonical-key-order-deterministic" or s.canonical == '{"a":1,"b":2}'


def canonical_undefined_object_fields_drop_and_array_items_become_null(s: S) -> bool:
    return not s.terminal or s.case != "canonical-undefined-shape" or s.canonical == '{"arr":[null]}'


def shared_noncyclic_references_are_not_false_cycles(s: S) -> bool:
    return not s.terminal or s.case != "canonical-shared-noncycle-accepted" or (s.accepted and not s.rejected and s.canonical == '{"left":{"x":1},"right":{"x":1}}')


def mcp_approval_reads_are_private_bounded_and_nofollow(s: S) -> bool:
    return not s.terminal or s.case != "mcp-valid-private-approval-read" or (
        s.accepted and s.max_bytes == 4096 and s.require_private and s.nofollow
    )


def malformed_mcp_approvals_are_not_trusted_or_retained(s: S) -> bool:
    return not s.terminal or s.case != "mcp-malformed-approval-pruned" or (not s.retained and s.files_after == 1)


def oversize_mcp_approvals_are_pruned(s: S) -> bool:
    return not s.terminal or s.case != "mcp-oversize-approval-pruned" or (not s.retained and s.files_after == 1)


def loose_mode_mcp_approvals_are_pruned(s: S) -> bool:
    return not s.terminal or s.case != "mcp-loose-mode-approval-pruned" or (not s.retained and s.files_after == 1)


def symlinked_mcp_approval_victims_are_preserved(s: S) -> bool:
    return not s.terminal or s.case != "mcp-symlink-victim-preserved" or (s.victim_preserved and not s.retained)


def mcp_approval_pruning_precedes_writes_and_caps_at_64(s: S) -> bool:
    return not s.terminal or s.case != "mcp-prune-before-write-cap" or (s.prune_before_write and s.files_after == 64)


def mcp_approval_issuance_is_serialized_per_state_directory(s: S) -> bool:
    return not s.terminal or s.case != "mcp-issue-chain-serialized" or s.serialized


def exact_mcp_approval_consumes_once_and_removes_the_claim(s: S) -> bool:
    return not s.terminal or s.case != "mcp-consume-exact-single-use" or (s.consumed and s.original_unlinked and s.claim_removed)


def mismatched_mcp_approval_is_not_consumed(s: S) -> bool:
    return not s.terminal or s.case != "mcp-consume-mismatch-retained" or (not s.consumed and not s.original_unlinked and s.claim_removed)


def expired_or_implausible_mcp_approval_unlinks_and_fails(s: S) -> bool:
    return not s.terminal or s.case != "mcp-expired-approval-unlinked" or (not s.consumed and s.original_unlinked and s.claim_removed)


def pairing_ownership_reads_are_private_bounded_and_nofollow(s: S) -> bool:
    return not s.terminal or s.case != "pairing-ownership-private-bounded-read" or (
        s.ownership_read and s.max_bytes == 16 * 1024 and s.require_private and s.nofollow
    )


def oversize_pairing_ownership_cannot_authorize_key_deletion(s: S) -> bool:
    return not s.terminal or s.case != "pairing-oversize-ownership-no-key-delete" or not s.key_deleted


def wrong_seat_pairing_ownership_authorizes_no_cleanup(s: S) -> bool:
    return not s.terminal or s.case != "pairing-wrong-seat-no-delete-or-unlink" or (not s.key_deleted and not s.ownership_unlinked)


def invalid_state_file_maxbytes_rejects_before_open(s: S) -> bool:
    return not s.terminal or s.case != "secure-invalid-maxbytes-before-open" or (
        s.rejected and s.error == "invalid_state_file_max_bytes" and not s.open_attempted
    )


def private_state_reads_require_a_byte_cap_before_open(s: S) -> bool:
    return not s.terminal or s.case != "secure-private-requires-maxbytes" or (
        s.rejected and s.error == "invalid_state_file_max_bytes" and not s.open_attempted
    )


def state_file_symlinks_are_refused_with_their_label(s: S) -> bool:
    return not s.terminal or s.case != "secure-symlink-read-refused" or (
        s.rejected and s.error == "MCP approval is a symlink; refusing to load" and not s.accepted
    )


def invalid_history_maxpages_rejects_before_conversation(s: S) -> bool:
    return not s.terminal or s.case != "history-invalid-maxpages-before-conversation" or (
        s.rejected and s.error == "invalid_history_max_pages" and not s.conversation_called
    )


def unsafe_history_number_timestamps_are_rejected(s: S) -> bool:
    return not s.terminal or s.case != "history-unsafe-number-rejected" or (s.rejected and s.error == "invalid_history_message_timestamp")


def nondigit_history_string_timestamps_are_rejected(s: S) -> bool:
    return not s.terminal or s.case != "history-nondigit-string-rejected" or (s.rejected and s.error == "invalid_history_message_timestamp")


def negative_history_bigint_timestamps_are_rejected(s: S) -> bool:
    return not s.terminal or s.case != "history-negative-bigint-rejected" or (s.rejected and s.error == "invalid_history_message_timestamp")


def invalid_history_fallback_dates_are_rejected(s: S) -> bool:
    return not s.terminal or s.case != "history-invalid-fallback-date-rejected" or (s.rejected and s.error == "invalid_history_message_timestamp")


def zero_history_cursors_clamp_and_overlap_is_deduped(s: S) -> bool:
    return not s.terminal or s.case != "history-zero-cursor-overlap-deduped" or (
        s.after_ns == 0 and s.deduped and s.scanned == 1 and s.captured == 0
    )


SPECS = (
    ("canonical cycles fail closed", canonical_cycles_fail_closed),
    ("canonical depth exhaustion fails closed", canonical_depth_exhaustion_fails_closed),
    ("a canonical array at the exact cap is accepted", canonical_array_exact_cap_is_accepted),
    ("a canonical array over the cap is rejected", canonical_array_over_cap_is_rejected),
    ("canonical node-budget exhaustion is rejected", canonical_node_budget_exhaustion_is_rejected),
    ("canonical object keys are deterministically sorted", canonical_object_keys_are_deterministically_sorted),
    ("undefined object fields drop and array items become null", canonical_undefined_object_fields_drop_and_array_items_become_null),
    ("shared noncyclic references are not false cycles", shared_noncyclic_references_are_not_false_cycles),
    ("MCP approval reads are private bounded and no-follow", mcp_approval_reads_are_private_bounded_and_nofollow),
    ("malformed MCP approvals are not trusted or retained", malformed_mcp_approvals_are_not_trusted_or_retained),
    ("oversize MCP approvals are pruned", oversize_mcp_approvals_are_pruned),
    ("loose-mode MCP approvals are pruned", loose_mode_mcp_approvals_are_pruned),
    ("symlinked MCP approval victims are preserved", symlinked_mcp_approval_victims_are_preserved),
    ("MCP approval pruning precedes writes and caps at 64", mcp_approval_pruning_precedes_writes_and_caps_at_64),
    ("MCP approval issuance is serialized per state directory", mcp_approval_issuance_is_serialized_per_state_directory),
    ("an exact MCP approval consumes once and removes the claim", exact_mcp_approval_consumes_once_and_removes_the_claim),
    ("a mismatched MCP approval is not consumed", mismatched_mcp_approval_is_not_consumed),
    ("an expired or implausible MCP approval unlinks and fails", expired_or_implausible_mcp_approval_unlinks_and_fails),
    ("pairing ownership reads are private bounded and no-follow", pairing_ownership_reads_are_private_bounded_and_nofollow),
    ("oversize pairing ownership cannot authorize key deletion", oversize_pairing_ownership_cannot_authorize_key_deletion),
    ("wrong-seat pairing ownership authorizes no cleanup", wrong_seat_pairing_ownership_authorizes_no_cleanup),
    ("invalid state-file maxBytes rejects before open", invalid_state_file_maxbytes_rejects_before_open),
    ("private state reads require a byte cap before open", private_state_reads_require_a_byte_cap_before_open),
    ("state-file symlinks are refused with their label", state_file_symlinks_are_refused_with_their_label),
    ("invalid history maxPages rejects before conversation", invalid_history_maxpages_rejects_before_conversation),
    ("unsafe history number timestamps are rejected", unsafe_history_number_timestamps_are_rejected),
    ("nondigit history string timestamps are rejected", nondigit_history_string_timestamps_are_rejected),
    ("negative history bigint timestamps are rejected", negative_history_bigint_timestamps_are_rejected),
    ("invalid history fallback dates are rejected", invalid_history_fallback_dates_are_rejected),
    ("zero history cursors clamp and overlap is deduplicated", zero_history_cursors_clamp_and_overlap_is_deduped),
)


def run_checks(*, mutate: bool = False):
    variants = (
        ("canonical-cycle-serializes", "mutation serializing a cyclic value makes hashing depend on stack-overflow behavior", canonical_cycles_fail_closed),
        ("canonical-depth-unbounded", "mutation removing the depth budget lets hostile input exhaust the serializer stack", canonical_depth_exhaustion_fails_closed),
        ("canonical-array-cap-off-by-one", "mutation rejecting the exact cap breaks valid canonical payloads at the boundary", canonical_array_exact_cap_is_accepted),
        ("canonical-array-over-cap-accepted", "mutation accepting over-cap arrays turns canonicalization into a memory delivery surface", canonical_array_over_cap_is_rejected),
        ("canonical-node-budget-unbounded", "mutation removing the node budget lets structurally exhausting values through", canonical_node_budget_exhaustion_is_rejected),
        ("canonical-key-order-unstable", "mutation unstable key ordering breaks cross-party hash agreement", canonical_object_keys_are_deterministically_sorted),
        ("canonical-undefined-shape-changed", "mutation changing undefined canonical shape breaks JSON-compatible canonicalization", canonical_undefined_object_fields_drop_and_array_items_become_null),
        ("canonical-shared-reference-rejected", "mutation treating shared noncyclic references as cycles rejects valid payloads", shared_noncyclic_references_are_not_false_cycles),
        ("mcp-approval-unbounded-follow-read", "mutation reading approvals through unbounded symlink-following IO reopens file substitution attacks", mcp_approval_reads_are_private_bounded_and_nofollow),
        ("mcp-malformed-approval-retained", "mutation retaining malformed approvals lets bad files consume the approval cap", malformed_mcp_approvals_are_not_trusted_or_retained),
        ("mcp-oversize-approval-retained", "mutation retaining oversize approvals defeats the bounded state-file contract", oversize_mcp_approvals_are_pruned),
        ("mcp-loose-mode-approval-retained", "mutation retaining world-readable approvals trusts secrets exposed to other users", loose_mode_mcp_approvals_are_pruned),
        ("mcp-symlink-victim-deleted", "mutation deleting through a symlink destroys a victim approval outside the state directory", symlinked_mcp_approval_victims_are_preserved),
        ("mcp-write-before-prune-over-cap", "mutation writing before pruning exceeds the approval-file cap", mcp_approval_pruning_precedes_writes_and_caps_at_64),
        ("mcp-issue-chain-parallel", "mutation parallel issuance races pruning and writes in one state directory", mcp_approval_issuance_is_serialized_per_state_directory),
        ("mcp-consume-replayable", "mutation replayable approval consumption permits duplicate sends", exact_mcp_approval_consumes_once_and_removes_the_claim),
        ("mcp-consume-mismatch-consumes", "mutation consuming on room or text mismatch burns another approval", mismatched_mcp_approval_is_not_consumed),
        ("mcp-expired-approval-retained-or-accepted", "mutation accepting or retaining expired approvals resurrects stale authorization", expired_or_implausible_mcp_approval_unlinks_and_fails),
        ("pairing-ownership-unbounded-follow-read", "mutation unsafe ownership reads let substituted metadata authorize private-key deletion", pairing_ownership_reads_are_private_bounded_and_nofollow),
        ("pairing-oversize-ownership-deletes-key", "mutation deleting keys on oversize ownership metadata destroys wallet recovery material", oversize_pairing_ownership_cannot_authorize_key_deletion),
        ("pairing-wrong-seat-deletes-key", "mutation honoring wrong-seat ownership deletes another seat's generated keys", wrong_seat_pairing_ownership_authorizes_no_cleanup),
        ("secure-invalid-maxbytes-opens", "mutation opening before maxBytes validation performs IO for an invalid boundary", invalid_state_file_maxbytes_rejects_before_open),
        ("secure-private-without-maxbytes-opens", "mutation allowing private reads without a cap removes the bounded-read invariant", private_state_reads_require_a_byte_cap_before_open),
        ("secure-symlink-read-followed", "mutation following a state-file symlink reads attacker-selected local files", state_file_symlinks_are_refused_with_their_label),
        ("history-invalid-maxpages-calls-conversation", "mutation paging with invalid maxPages reaches the XMTP conversation boundary", invalid_history_maxpages_rejects_before_conversation),
        ("history-unsafe-number-coerced", "mutation coercing unsafe timestamp numbers corrupts nanosecond cursors", unsafe_history_number_timestamps_are_rejected),
        ("history-nondigit-string-coerced", "mutation coercing nondigit timestamp strings corrupts history ordering", nondigit_history_string_timestamps_are_rejected),
        ("history-negative-bigint-accepted", "mutation accepting negative bigint timestamps moves cursors before valid history", negative_history_bigint_timestamps_are_rejected),
        ("history-invalid-date-fallback", "mutation accepting invalid fallback dates stores poisoned sync cursors", invalid_history_fallback_dates_are_rejected),
        ("history-zero-cursor-underflows-or-duplicates", "mutation underflowing a zero cursor or duplicating overlap rewrites history recovery", zero_history_cursors_clamp_and_overlap_is_deduped),
    )
    return run_case_boundary(
        model=MODEL,
        initial=INITIAL,
        simulate=_simulate,
        formatter=fmt,
        specs=SPECS,
        variants=variants,
        mutate=mutate,
        action="evaluate the Wave 119D member canonical secure-file and history boundary",
    )
