"""Model 65 — Wave 120D member sync ledger, encrypted inbox, and stream restart bounds.

Grounding: ``workers/xmtp-member/src/ledger.ts`` serializes same-path appends,
discards uncommitted JSONL tails, generates chain fields itself, refuses unsafe
files, verifies before compaction, and anchors compacted history with a signed
base.  ``roomInbox.ts`` keeps inbox keys private, ciphertext and event AADs
bound to their exact position, migrates plaintext through snapshot-first
compaction, and persists claims before automatic dispatch.  ``runtime/
streamRestart.ts`` normalizes retry inputs, bounds jittered backoff, serializes
restart attempts, requeues stop/start failures, and aborts sleeping restarts
when the owner stops the stream.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants

MODEL = "wave120d-member-sync-ledger-restart-boundary"
CASE_ORDER = (
    "ledger-peer-sender-lowercase",
    "ledger-caller-chain-fields-stripped",
    "ledger-chain-position-generated",
    "ledger-hash-covers-chain-position",
    "ledger-invalid-max-entries-rejected",
    "ledger-invalid-keep-entries-rejected",
    "ledger-same-path-appends-serialized",
    "ledger-uncommitted-tail-discarded",
    "ledger-nonregular-file-refused",
    "ledger-compaction-requires-signer",
    "ledger-compaction-verifies-before-rewrite",
    "ledger-compaction-signed-base-retained-suffix",
    "ledger-chain-integrity-issues-exact",
    "ledger-anchor-and-base-issues-exact",
    "inbox-key-private-nofollow",
    "inbox-key-create-race-adopts-winner",
    "inbox-ciphertext-aad-at-rest",
    "inbox-segment-aad-binds-position",
    "inbox-plaintext-migration-snapshot-first",
    "inbox-claim-before-dispatch-and-dedupe",
    "inbox-restore-dedupe-cursor-monotone",
    "inbox-read-validation-before-mutation",
    "restart-inputs-normalized",
    "restart-jitter-clamped-and-defaulted",
    "restart-delay-bounded-by-cap",
    "restart-stop-failure-requeues-without-start",
    "restart-start-failure-requeues-serially",
    "restart-concurrent-errors-singleflight-followup",
    "restart-stop-aborts-sleep-before-start",
    "restart-post-start-stop-cleans-up",
)


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    events: tuple[str, ...] = ()
    writes: int = 0
    rejected: bool = False
    error: str = ""
    normalized: tuple[str, ...] = ()
    chain_fields_stripped: bool = False
    seq: int = 0
    prev_linked: bool = False
    hash_scope: tuple[str, ...] = ()
    serialized: bool = False
    chain: tuple[str, ...] = ()
    tail_truncated: bool = False
    fsynced: bool = False
    nofollow: bool = False
    regular_file_required: bool = False
    signer_required: bool = False
    verified_before_rewrite: bool = False
    rewrite: bool = False
    base_first: bool = False
    signature_valid: bool = False
    retained_entries: int = 0
    issues: tuple[str, ...] = ()
    anchor_enforced: bool = False
    base_signature_enforced: bool = False
    key_private: bool = False
    key_no_follow: bool = False
    key_race_winner: bool = False
    ciphertext_at_rest: bool = False
    aad_bound: bool = False
    migration_snapshot_first: bool = False
    segment_delete_after_snapshot: bool = False
    claim_before_dispatch: bool = False
    dispatch_count: int = 0
    deduped: bool = False
    cursor_monotonic: bool = False
    validation_before_mutation: bool = False
    failure_normalized: bool = False
    base_normalized: bool = False
    cap_normalized: bool = False
    jitter_vector: tuple[str, ...] = ()
    delay_ms: int = 0
    delay_capped: bool = False
    stop_calls: int = 0
    start_calls: int = 0
    queued: bool = False
    serial: bool = False
    aborted: bool = False
    cleanup_stopped: bool = False


INITIAL = tuple(S(case) for case in CASE_ORDER)

CASES = {
    "ledger-peer-sender-lowercase": {
        "invariant": "ledger peer and sender identities are lowercase",
        "mutation": "ledger-peer-sender-case-preserved",
        "mutation_why": "mutation preserving peer or sender case splits ledger attribution across case variants",
        "expect": {"normalized": ("peer:0xabc", "sender:0xdef"), "writes": 1},
        "normal": {"normalized": ("peer:0xabc", "sender:0xdef"), "writes": 1, "events": ("peer-and-sender-lowercased",)},
        "mutant": {"normalized": ("peer:0xABC", "sender:0xDEF"), "events": ("mutation-identity-case-preserved",)},
    },
    "ledger-caller-chain-fields-stripped": {
        "invariant": "caller-supplied ledger chain fields are stripped before append",
        "mutation": "ledger-caller-chain-fields-trusted",
        "mutation_why": "mutation trusting caller chain fields lets an uploader forge sequence links",
        "expect": {"chain_fields_stripped": True, "seq": 7, "prev_linked": True, "writes": 1},
        "normal": {"chain_fields_stripped": True, "seq": 7, "prev_linked": True, "writes": 1, "events": ("caller-chain-fields-discarded",)},
        "mutant": {"chain_fields_stripped": False, "seq": 999, "prev_linked": False, "events": ("mutation-caller-chain-fields-trusted",)},
    },
    "ledger-chain-position-generated": {
        "invariant": "the ledger append derives the next sequence and previous link from the file head",
        "mutation": "ledger-chain-position-restarted",
        "mutation_why": "mutation restarting sequence or links forks the append-only ledger",
        "expect": {"seq": 8, "prev_linked": True, "writes": 1},
        "normal": {"seq": 8, "prev_linked": True, "writes": 1, "events": ("next-seq-and-prev-hash-derived",)},
        "mutant": {"seq": 1, "prev_linked": False, "events": ("mutation-chain-position-restarted",)},
    },
    "ledger-hash-covers-chain-position": {
        "invariant": "the entry hash covers sequence and previous hash while excluding only entry_hash",
        "mutation": "ledger-hash-omits-seq-or-covers-entry-hash",
        "mutation_why": "mutation weakening hash coverage lets sequence edits or self-referential hashes pass verification",
        "expect": {"hash_scope": ("seq", "prev_hash", "canonical_body_without_entry_hash")},
        "normal": {"hash_scope": ("seq", "prev_hash", "canonical_body_without_entry_hash"), "writes": 1, "events": ("hash-covers-chain-position",)},
        "mutant": {"hash_scope": ("prev_hash", "canonical_body_with_entry_hash"), "events": ("mutation-hash-scope-weakened",)},
    },
    "ledger-invalid-max-entries-rejected": {
        "invariant": "invalid ledger max entries are rejected before file mutation",
        "mutation": "ledger-invalid-max-entries-accepted",
        "mutation_why": "mutation accepting a non-positive ledger cap disables the compaction bound",
        "expect": {"rejected": True, "error": "invalid_ledger_max_entries", "writes": 0},
        "normal": {"rejected": True, "error": "invalid_ledger_max_entries", "writes": 0, "events": ("invalid-max-entries-rejected",)},
        "mutant": {"rejected": False, "error": "", "writes": 1, "events": ("mutation-invalid-max-entries-accepted",)},
    },
    "ledger-invalid-keep-entries-rejected": {
        "invariant": "invalid ledger keep entries are rejected before file mutation",
        "mutation": "ledger-invalid-keep-entries-accepted",
        "mutation_why": "mutation accepting keepEntries outside the max bound breaks bounded compaction",
        "expect": {"rejected": True, "error": "invalid_ledger_keep_entries", "writes": 0},
        "normal": {"rejected": True, "error": "invalid_ledger_keep_entries", "writes": 0, "events": ("invalid-keep-entries-rejected",)},
        "mutant": {"rejected": False, "error": "", "writes": 1, "events": ("mutation-invalid-keep-entries-accepted",)},
    },
    "ledger-same-path-appends-serialized": {
        "invariant": "same-resolved-path ledger appends are serialized in chain order",
        "mutation": "ledger-same-path-appends-concurrent",
        "mutation_why": "mutation racing same-path appends can fork sequence allocation in the ledger",
        "expect": {"serialized": True, "writes": 2, "chain": ("first:seq1", "second:seq2")},
        "normal": {"serialized": True, "writes": 2, "chain": ("first:seq1", "second:seq2"), "events": ("same-path-chain-serialized",)},
        "mutant": {"serialized": False, "chain": ("first:seq1", "second:seq1"), "events": ("mutation-concurrent-chain-fork",)},
    },
    "ledger-uncommitted-tail-discarded": {
        "invariant": "an uncommitted JSONL tail is truncated and synced before the next append",
        "mutation": "ledger-uncommitted-tail-preserved",
        "mutation_why": "mutation preserving a partial tail corrupts the following ledger line",
        "expect": {"tail_truncated": True, "fsynced": True, "writes": 1},
        "normal": {"tail_truncated": True, "fsynced": True, "writes": 1, "events": ("partial-tail-truncated-and-synced",)},
        "mutant": {"tail_truncated": False, "fsynced": False, "events": ("mutation-partial-tail-preserved",)},
    },
    "ledger-nonregular-file-refused": {
        "invariant": "ledger append opens no-follow and refuses non-regular files before writing",
        "mutation": "ledger-nonregular-file-appended",
        "mutation_why": "mutation following a symlink or device file can write ledger entries outside the state directory",
        "expect": {"nofollow": True, "regular_file_required": True, "rejected": True, "writes": 0},
        "normal": {"nofollow": True, "regular_file_required": True, "rejected": True, "writes": 0, "events": ("nonregular-ledger-refused",)},
        "mutant": {"nofollow": False, "regular_file_required": False, "rejected": False, "writes": 1, "events": ("mutation-nonregular-ledger-appended",)},
    },
    "ledger-compaction-requires-signer": {
        "invariant": "ledger compaction at the cap requires a base signer before rewriting",
        "mutation": "ledger-compaction-unsigned-base",
        "mutation_why": "mutation compacting without a signer destroys the trust anchor for retained history",
        "expect": {"signer_required": True, "rejected": True, "error": "ledger_base_signer_required", "rewrite": False},
        "normal": {"signer_required": True, "rejected": True, "error": "ledger_base_signer_required", "rewrite": False, "events": ("compaction-signer-required",)},
        "mutant": {"signer_required": False, "rejected": False, "error": "", "rewrite": True, "events": ("mutation-unsigned-compaction",)},
    },
    "ledger-compaction-verifies-before-rewrite": {
        "invariant": "ledger compaction verifies the existing chain before rewriting it",
        "mutation": "ledger-compaction-rewrites-before-verify",
        "mutation_why": "mutation rewriting before verification can hide a tampered chain behind a fresh base",
        "expect": {"verified_before_rewrite": True, "rewrite": True},
        "normal": {"verified_before_rewrite": True, "rewrite": True, "events": ("verify-precedes-compaction",)},
        "mutant": {"verified_before_rewrite": False, "events": ("mutation-rewrite-before-verify",)},
    },
    "ledger-compaction-signed-base-retained-suffix": {
        "invariant": "ledger compaction writes a valid signed base first and retains only the bounded suffix",
        "mutation": "ledger-compaction-base-or-retention-broken",
        "mutation_why": "mutation corrupting the signed base or retention bound makes compacted history unverifiable or unbounded",
        "expect": {"base_first": True, "signature_valid": True, "retained_entries": 2048, "rewrite": True},
        "normal": {"base_first": True, "signature_valid": True, "retained_entries": 2048, "rewrite": True, "events": ("signed-base-first-bounded-suffix",)},
        "mutant": {"base_first": False, "signature_valid": False, "retained_entries": 4096, "events": ("mutation-compaction-shape-broken",)},
    },
    "ledger-chain-integrity-issues-exact": {
        "invariant": "ledger verification reports sequence gaps link mismatches and hash mismatches",
        "mutation": "ledger-chain-integrity-issues-hidden",
        "mutation_why": "mutation hiding chain integrity failures lets reordered or rewritten entries pass as verified",
        "expect": {"issues": ("sequence_gap", "prev_link_mismatch", "entry_hash_mismatch"), "rejected": True},
        "normal": {"issues": ("sequence_gap", "prev_link_mismatch", "entry_hash_mismatch"), "rejected": True, "events": ("chain-integrity-issues-reported",)},
        "mutant": {"issues": (), "rejected": False, "events": ("mutation-chain-integrity-hidden",)},
    },
    "ledger-anchor-and-base-issues-exact": {
        "invariant": "ledger verification enforces checkpoint anchors and signed compaction bases",
        "mutation": "ledger-anchor-and-base-issues-hidden",
        "mutation_why": "mutation hiding anchor or base failures lets truncated or wrongly signed history pass recovery",
        "expect": {"issues": ("anchor_truncated", "anchor_hash_mismatch", "invalid_base"), "anchor_enforced": True, "base_signature_enforced": True, "rejected": True},
        "normal": {"issues": ("anchor_truncated", "anchor_hash_mismatch", "invalid_base"), "anchor_enforced": True, "base_signature_enforced": True, "rejected": True, "events": ("anchor-and-base-enforced",)},
        "mutant": {"issues": (), "anchor_enforced": False, "base_signature_enforced": False, "rejected": False, "events": ("mutation-anchor-base-hidden",)},
    },
    "inbox-key-private-nofollow": {
        "invariant": "room inbox keys are regular private no-follow files",
        "mutation": "inbox-key-symlink-or-insecure-accepted",
        "mutation_why": "mutation accepting a symlink or permissive key exposes the inbox encryption key",
        "expect": {"key_no_follow": True, "key_private": True, "rejected": True, "writes": 0},
        "normal": {"key_no_follow": True, "key_private": True, "rejected": True, "writes": 0, "events": ("inbox-key-private-nofollow",)},
        "mutant": {"key_no_follow": False, "key_private": False, "rejected": False, "writes": 1, "events": ("mutation-insecure-inbox-key-accepted",)},
    },
    "inbox-key-create-race-adopts-winner": {
        "invariant": "a concurrent inbox key creation race adopts the existing winner key",
        "mutation": "inbox-key-create-race-overwrites-winner",
        "mutation_why": "mutation overwriting the winner key makes existing inbox ciphertext unreadable",
        "expect": {"key_race_winner": True, "writes": 1},
        "normal": {"key_race_winner": True, "writes": 1, "events": ("eexist-race-adopts-winner",)},
        "mutant": {"key_race_winner": False, "writes": 2, "events": ("mutation-key-winner-overwritten",)},
    },
    "inbox-ciphertext-aad-at-rest": {
        "invariant": "room inbox snapshots and segments are AES-GCM ciphertext bound to their AAD",
        "mutation": "inbox-plaintext-or-unbound-aad-at-rest",
        "mutation_why": "mutation storing plaintext or unbound ciphertext exposes message bodies or enables relocation",
        "expect": {"ciphertext_at_rest": True, "aad_bound": True},
        "normal": {"ciphertext_at_rest": True, "aad_bound": True, "writes": 1, "events": ("snapshot-and-segments-encrypted-with-aad",)},
        "mutant": {"ciphertext_at_rest": False, "aad_bound": False, "events": ("mutation-inbox-plaintext-at-rest",)},
    },
    "inbox-segment-aad-binds-position": {
        "invariant": "inbox segment event decryption binds the exact segment name and event index",
        "mutation": "inbox-segment-aad-position-unbound",
        "mutation_why": "mutation unbinding event position allows replay or reordering inside encrypted segments",
        "expect": {"aad_bound": True, "issues": ("corrupt_room_inbox_segment",), "rejected": True},
        "normal": {"aad_bound": True, "issues": ("corrupt_room_inbox_segment",), "rejected": True, "events": ("segment-position-aad-enforced",)},
        "mutant": {"aad_bound": False, "issues": (), "rejected": False, "events": ("mutation-segment-reorder-accepted",)},
    },
    "inbox-plaintext-migration-snapshot-first": {
        "invariant": "plaintext inbox migration writes the encrypted snapshot before deleting replayable segments",
        "mutation": "inbox-migration-deletes-before-snapshot",
        "mutation_why": "mutation deleting segments before the encrypted snapshot can lose un replayed inbox state after a crash",
        "expect": {"migration_snapshot_first": True, "segment_delete_after_snapshot": True, "ciphertext_at_rest": True},
        "normal": {"migration_snapshot_first": True, "segment_delete_after_snapshot": True, "ciphertext_at_rest": True, "events": ("snapshot-first-then-segment-delete",)},
        "mutant": {"migration_snapshot_first": False, "segment_delete_after_snapshot": False, "events": ("mutation-delete-before-snapshot",)},
    },
    "inbox-claim-before-dispatch-and-dedupe": {
        "invariant": "a live message claim is durable before dispatch and duplicates never dispatch",
        "mutation": "inbox-dispatch-before-claim-or-duplicate-dispatches",
        "mutation_why": "mutation dispatching before a durable claim or after duplication can repeat irreversible automatic actions",
        "expect": {"claim_before_dispatch": True, "deduped": True, "dispatch_count": 1},
        "normal": {"claim_before_dispatch": True, "deduped": True, "dispatch_count": 1, "events": ("claim-durable-then-dispatch-once",)},
        "mutant": {"claim_before_dispatch": False, "deduped": False, "dispatch_count": 2, "events": ("mutation-duplicate-auto-dispatch",)},
    },
    "inbox-restore-dedupe-cursor-monotone": {
        "invariant": "history restore deduplicates messages and only advances the sync cursor",
        "mutation": "inbox-restore-duplicates-or-cursor-regresses",
        "mutation_why": "mutation duplicating restore or regressing the cursor rewrites history and re-reads old messages",
        "expect": {"deduped": True, "cursor_monotonic": True, "writes": 1},
        "normal": {"deduped": True, "cursor_monotonic": True, "writes": 1, "events": ("restore-deduped-cursor-advanced",)},
        "mutant": {"deduped": False, "cursor_monotonic": False, "writes": 2, "events": ("mutation-restore-duplicated-cursor-regressed",)},
    },
    "inbox-read-validation-before-mutation": {
        "invariant": "inbox read cursor limit and peek/ack validation happen before cursor mutation",
        "mutation": "inbox-read-mutates-before-validation",
        "mutation_why": "mutation mutating cursors before validation can acknowledge messages never legally read",
        "expect": {"validation_before_mutation": True, "rejected": True, "writes": 0},
        "normal": {"validation_before_mutation": True, "rejected": True, "writes": 0, "events": ("read-validation-before-cursor-write",)},
        "mutant": {"validation_before_mutation": False, "rejected": False, "writes": 1, "events": ("mutation-cursor-mutated-before-validation",)},
    },
    "restart-inputs-normalized": {
        "invariant": "stream restart failure base and cap inputs are normalized before backoff",
        "mutation": "restart-inputs-not-normalized",
        "mutation_why": "mutation trusting invalid backoff inputs can produce zero negative or runaway retry delays",
        "expect": {"failure_normalized": True, "base_normalized": True, "cap_normalized": True},
        "normal": {"failure_normalized": True, "base_normalized": True, "cap_normalized": True, "events": ("restart-inputs-normalized",)},
        "mutant": {"failure_normalized": False, "base_normalized": False, "cap_normalized": False, "events": ("mutation-restart-inputs-raw",)},
    },
    "restart-jitter-clamped-and-defaulted": {
        "invariant": "stream restart jitter clamps random output and defaults non-finite randomness",
        "mutation": "restart-jitter-unclamped",
        "mutation_why": "mutation accepting unclamped jitter can exceed the documented backoff interval",
        "expect": {"jitter_vector": ("nan:0.5", "negative:0.0", "high:0.999999")},
        "normal": {"jitter_vector": ("nan:0.5", "negative:0.0", "high:0.999999"), "events": ("jitter-clamped-and-defaulted",)},
        "mutant": {"jitter_vector": ("nan:nan", "negative:-0.25", "high:1.5"), "events": ("mutation-jitter-unclamped",)},
    },
    "restart-delay-bounded-by-cap": {
        "invariant": "stream restart exponential delay never exceeds the configured cap",
        "mutation": "restart-delay-exceeds-cap",
        "mutation_why": "mutation exceeding the cap can stall stream recovery after repeated failures",
        "expect": {"delay_ms": 3000, "delay_capped": True},
        "normal": {"delay_ms": 3000, "delay_capped": True, "events": ("delay-capped",)},
        "mutant": {"delay_ms": 8000, "delay_capped": False, "events": ("mutation-delay-over-cap",)},
    },
    "restart-stop-failure-requeues-without-start": {
        "invariant": "a failed old-stream stop does not start a replacement and is requeued",
        "mutation": "restart-stop-failure-starts-or-drops",
        "mutation_why": "mutation starting after a failed stop can overlap two XMTP streams while dropping retry recovery",
        "expect": {"stop_calls": 1, "start_calls": 0, "queued": True},
        "normal": {"stop_calls": 1, "start_calls": 0, "queued": True, "events": ("stop-failure-requeued-no-start",)},
        "mutant": {"start_calls": 1, "queued": False, "events": ("mutation-stop-failure-start-overlap",)},
    },
    "restart-start-failure-requeues-serially": {
        "invariant": "a failed stream start is requeued by the supervisor without overlapping restarts",
        "mutation": "restart-start-failure-dropped-or-overlapped",
        "mutation_why": "mutation dropping start failure strands the stream while overlapping retries multiply connections",
        "expect": {"start_calls": 1, "queued": True, "serial": True},
        "normal": {"start_calls": 1, "queued": True, "serial": True, "events": ("start-failure-serial-requeue",)},
        "mutant": {"queued": False, "serial": False, "events": ("mutation-start-failure-dropped",)},
    },
    "restart-concurrent-errors-singleflight-followup": {
        "invariant": "concurrent stream errors single-flight the current restart and queue one follow-up",
        "mutation": "restart-concurrent-errors-fanout",
        "mutation_why": "mutation fanning out concurrent stream errors creates dense overlapping XMTP reconnects",
        "expect": {"serial": True, "queued": True, "start_calls": 2},
        "normal": {"serial": True, "queued": True, "start_calls": 2, "events": ("current-singleflight-one-followup",)},
        "mutant": {"serial": False, "queued": False, "start_calls": 4, "events": ("mutation-concurrent-restart-fanout",)},
    },
    "restart-stop-aborts-sleep-before-start": {
        "invariant": "stopping the supervisor aborts restart sleep and suppresses the pending start",
        "mutation": "restart-stop-sleep-still-starts",
        "mutation_why": "mutation letting a stopped sleep complete starts a stream after its owner shut it down",
        "expect": {"aborted": True, "stop_calls": 1, "start_calls": 0},
        "normal": {"aborted": True, "stop_calls": 1, "start_calls": 0, "events": ("stop-abort-suppresses-start",)},
        "mutant": {"aborted": False, "start_calls": 1, "events": ("mutation-stopped-sleep-starts",)},
    },
    "restart-post-start-stop-cleans-up": {
        "invariant": "a stop observed after a successful start stops the replacement stream",
        "mutation": "restart-post-start-stop-leaks-stream",
        "mutation_why": "mutation leaking the replacement stream leaves a listener running after shutdown",
        "expect": {"start_calls": 1, "stop_calls": 2, "cleanup_stopped": True},
        "normal": {"start_calls": 1, "stop_calls": 2, "cleanup_stopped": True, "events": ("post-start-stop-cleans-replacement",)},
        "mutant": {"cleanup_stopped": False, "events": ("mutation-replacement-stream-leaked",)},
    },
}


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return (
        f"member65[{s.case}, writes={s.writes}, seq={s.seq}, issues={s.issues}, "
        f"starts={s.start_calls}, stops={s.stop_calls}, outcome={s.outcome}]"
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
        action="evaluate the Wave 120D member sync ledger inbox and stream restart boundary",
    )
