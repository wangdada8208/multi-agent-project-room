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
    "history-per-page-restore-before-next-fetch",
    "history-page-cursor-uses-page-max-even-filtered",
    "ledger-hash-covers-chain-position",
    "ledger-invalid-max-entries-rejected",
    "ledger-invalid-keep-entries-rejected",
    "history-tie-fetch-doubles-and-resets",
    "ledger-uncommitted-tail-discarded",
    "ledger-nonregular-file-refused",
    "history-tie-overflow-fails-before-refetch",
    "history-full-page-compare-uses-current-fetch-limit",
    "history-captured-counts-restored-pages-only",
    "ledger-chain-integrity-issues-exact",
    "ledger-anchor-and-base-issues-exact",
    "inbox-key-private-nofollow",
    "inbox-key-create-race-adopts-winner",
    "pairing-env-size-capped-before-after-read",
    "pairing-env-missing-reread-is-changed",
    "pairing-rotation-compares-original-before-rename",
    "inbox-claim-before-dispatch-and-dedupe",
    "pairing-directory-sync-after-rename",
    "inbox-read-validation-before-mutation",
    "restart-inputs-normalized",
    "restart-jitter-clamped-and-defaulted",
    "inbox-restore-batch-capped-1000",
    "inbox-options-upper-bounds-exact",
    "inbox-snapshot-segment-bounded-private-reads",
    "inbox-key-bounded-private-nofollow-read",
    "secure-file-read-detects-growth-race",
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
    "history-per-page-restore-before-next-fetch": {
        "invariant": 'history restore is durable for each page before the next conversation fetch',
        "mutation": 'history-next-page-before-restore',
        "mutation_why": 'mutation fetching the next page before restoring the current page loses scanned history across a crash',
        "expect": {'chain': ('fetch:page1', 'restore:page1', 'fetch:page2'), 'writes': 1},
        "normal": {'chain': ('fetch:page1', 'restore:page1', 'fetch:page2'), 'writes': 1, 'events': ('per-page-restore-before-next-fetch',)},
        "mutant": {'chain': ('fetch:page1', 'fetch:page2', 'restore:page1'), 'events': ('mutation-next-page-before-restore',)},
    },
    "history-page-cursor-uses-page-max-even-filtered": {
        "invariant": 'the page sync cursor uses the page maximum scanned message even when that message is filtered',
        "mutation": 'history-filtered-max-not-in-cursor',
        "mutation_why": 'mutation ignoring a filtered maximum message rewinds the cursor and repeatedly restores overlapping history',
        "expect": {'chain': ('page-max:scanned-before-filter', 'cursor:id-of-page-max'), 'cursor_monotonic': True},
        "normal": {'chain': ('page-max:scanned-before-filter', 'cursor:id-of-page-max'), 'cursor_monotonic': True, 'events': ('page-max-cursor-before-filter-skip',)},
        "mutant": {'chain': ('page-max:last-restored-only', 'cursor:rewound'), 'cursor_monotonic': False, 'events': ('mutation-filtered-max-cursor-missing',)},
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
    "history-tie-fetch-doubles-and-resets": {
        "invariant": 'equal page-max timestamps widen the next fetch toward 1000 and progress resets the fetch limit',
        "mutation": 'history-tie-limit-not-widened-or-not-reset',
        "mutation_why": 'mutation failing to widen timestamp ties can loop forever while failing to reset oversized windows wastes later scans',
        "expect": {'chain': ('tie:100->200', 'progress-reset:100'), 'writes': 0},
        "normal": {'chain': ('tie:100->200', 'progress-reset:100'), 'writes': 0, 'events': ('tie-widens-progress-resets',)},
        "mutant": {'chain': ('tie:100->100', 'progress-reset:1000'), 'events': ('mutation-tie-limit-wrong',)},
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
    "history-tie-overflow-fails-before-refetch": {
        "invariant": 'a timestamp tie at the 1000 message fetch cap fails closed before another fetch',
        "mutation": 'history-tie-overflow-refetches',
        "mutation_why": 'mutation refetching beyond the tie cap makes history synchronization unbounded',
        "expect": {'rejected': True, 'error': 'history_timestamp_tie_overflow', 'writes': 0},
        "normal": {'rejected': True, 'error': 'history_timestamp_tie_overflow', 'writes': 0, 'events': ('tie-overflow-before-refetch',)},
        "mutant": {'rejected': False, 'error': '', 'writes': 1, 'events': ('mutation-tie-overflow-refetch',)},
    },
    "history-full-page-compare-uses-current-fetch-limit": {
        "invariant": 'history full-page detection compares the batch with the current widened fetch limit',
        "mutation": 'history-full-page-compare-fixed-limit',
        "mutation_why": 'mutation comparing with the original page limit misreads widened pages and can stop before tied history is drained',
        "expect": {'chain': ('batch:200', 'fetchLimit:200', 'continue'), 'writes': 0},
        "normal": {'chain': ('batch:200', 'fetchLimit:200', 'continue'), 'writes': 0, 'events': ('current-fetch-limit-full-page-compare',)},
        "mutant": {'chain': ('batch:200', 'fetchLimit:100', 'stop'), 'events': ('mutation-fixed-limit-full-page-compare',)},
    },
    "history-captured-counts-restored-pages-only": {
        "invariant": 'history captured counts only messages actually restored from each page',
        "mutation": 'history-captured-counts-scanned-or-skipped',
        "mutation_why": 'mutation counting scanned or skipped messages misreports recovery completeness',
        "expect": {'chain': ('scanned:6', 'restored:2', 'captured:2'), 'writes': 1},
        "normal": {'chain': ('scanned:6', 'restored:2', 'captured:2'), 'writes': 1, 'events': ('captured-counts-restored-only',)},
        "mutant": {'chain': ('scanned:6', 'restored:2', 'captured:6'), 'events': ('mutation-captured-counts-scanned',)},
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
    "pairing-env-size-capped-before-after-read": {
        "invariant": 'pairing env files are rejected over 64 KiB both by metadata and after the exact bytes are read',
        "mutation": 'pairing-env-size-only-precheck',
        "mutation_why": 'mutation checking only metadata or only post-read bytes leaves a file-size race or oversized secret file in use',
        "expect": {'chain': ('stat<=64K', 'postread<=64K'), 'rejected': False, 'writes': 0},
        "normal": {'chain': ('stat<=64K', 'postread<=64K'), 'rejected': False, 'writes': 0, 'events': ('pairing-env-size-capped-twice',)},
        "mutant": {'chain': ('stat-unbounded', 'postread-unbounded'), 'writes': 1, 'events': ('mutation-pairing-env-unbounded',)},
    },
    "pairing-env-missing-reread-is-changed": {
        "invariant": 'a pairing env file missing on the atomic reread is a pairing_changed conflict',
        "mutation": 'pairing-env-missing-reread-original',
        "mutation_why": 'mutation treating a missing reread as unchanged lets rotation replace a concurrently removed credential file',
        "expect": {'rejected': True, 'error': 'pairing_changed', 'writes': 0},
        "normal": {'rejected': True, 'error': 'pairing_changed', 'writes': 0, 'events': ('missing-reread-pairing-changed',)},
        "mutant": {'rejected': False, 'error': '', 'writes': 1, 'events': ('mutation-missing-reread-original',)},
    },
    "pairing-rotation-compares-original-before-rename": {
        "invariant": 'pairing token rotation compares the current env bytes with the original snapshot before rename',
        "mutation": 'pairing-rotation-renames-without-compare',
        "mutation_why": 'mutation renaming without the byte comparison overwrites concurrent pairing credential changes',
        "expect": {'chain': ('write-temp', 'reread-current', 'compare-original', 'rename'), 'writes': 1},
        "normal": {'chain': ('write-temp', 'reread-current', 'compare-original', 'rename'), 'writes': 1, 'events': ('rotation-compares-before-rename',)},
        "mutant": {'chain': ('write-temp', 'rename'), 'events': ('mutation-rotation-no-compare',)},
    },
    "inbox-claim-before-dispatch-and-dedupe": {
        "invariant": "a live message claim is durable before dispatch and duplicates never dispatch",
        "mutation": "inbox-dispatch-before-claim-or-duplicate-dispatches",
        "mutation_why": "mutation dispatching before a durable claim or after duplication can repeat irreversible automatic actions",
        "expect": {"claim_before_dispatch": True, "deduped": True, "dispatch_count": 1},
        "normal": {"claim_before_dispatch": True, "deduped": True, "dispatch_count": 1, "events": ("claim-durable-then-dispatch-once",)},
        "mutant": {"claim_before_dispatch": False, "deduped": False, "dispatch_count": 2, "events": ("mutation-duplicate-auto-dispatch",)},
    },
    "pairing-directory-sync-after-rename": {
        "invariant": 'pairing env rotation syncs the containing directory after rename before success',
        "mutation": 'pairing-directory-sync-skipped',
        "mutation_why": 'mutation skipping the directory sync can lose the rotated credential rename across a crash',
        "expect": {'chain': ('rename', 'directory-fsync', 'success'), 'fsynced': True},
        "normal": {'chain': ('rename', 'directory-fsync', 'success'), 'fsynced': True, 'events': ('directory-sync-after-rename',)},
        "mutant": {'chain': ('rename', 'success'), 'fsynced': False, 'events': ('mutation-directory-sync-skipped',)},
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
    "inbox-restore-batch-capped-1000": {
        "invariant": 'room inbox restore rejects more than 1000 messages before normalization or durable writes',
        "mutation": 'inbox-restore-batch-unbounded',
        "mutation_why": 'mutation accepting unbounded restore batches turns history recovery into a memory and write amplification surface',
        "expect": {'rejected': True, 'error': 'invalid_room_inbox_restore_batch', 'writes': 0},
        "normal": {'rejected': True, 'error': 'invalid_room_inbox_restore_batch', 'writes': 0, 'events': ('restore-batch-cap-before-write',)},
        "mutant": {'rejected': False, 'error': '', 'writes': 1, 'events': ('mutation-restore-batch-unbounded',)},
    },
    "inbox-options-upper-bounds-exact": {
        "invariant": 'room inbox retention dedupe compaction and day options enforce their exact upper bounds',
        "mutation": 'inbox-options-upper-bounds-missing',
        "mutation_why": 'mutation removing upper bounds allows unbounded retained plaintext metadata and compaction work',
        "expect": {'normalized': ('retention<=2000', 'dedupe<=4096', 'compaction<=1024', 'days<=3650'), 'rejected': True, 'error': 'invalid_room_inbox_options'},
        "normal": {'normalized': ('retention<=2000', 'dedupe<=4096', 'compaction<=1024', 'days<=3650'), 'rejected': True, 'error': 'invalid_room_inbox_options', 'events': ('inbox-option-upper-bounds-exact',)},
        "mutant": {'normalized': ('retention:unbounded', 'dedupe:unbounded', 'compaction:unbounded', 'days:unbounded'), 'rejected': False, 'error': '', 'events': ('mutation-inbox-options-unbounded',)},
    },
    "inbox-snapshot-segment-bounded-private-reads": {
        "invariant": 'inbox snapshots and segments are private no-follow reads bounded at 64 MiB and 32 MiB',
        "mutation": 'inbox-snapshot-segment-unbounded-read',
        "mutation_why": 'mutation reading unbounded inbox files turns corrupted local state into memory exhaustion',
        "expect": {'chain': ('snapshot:nofollow-private-64MiB', 'segment:nofollow-private-32MiB'), 'rejected': True, 'error': 'too large'},
        "normal": {'chain': ('snapshot:nofollow-private-64MiB', 'segment:nofollow-private-32MiB'), 'rejected': True, 'error': 'too large', 'events': ('snapshot-segment-bounded-private-reads',)},
        "mutant": {'chain': ('snapshot:unbounded', 'segment:unbounded'), 'rejected': False, 'error': '', 'events': ('mutation-inbox-read-unbounded',)},
    },
    "inbox-key-bounded-private-nofollow-read": {
        "invariant": 'inbox key content is a private no-follow read capped at 128 bytes before base64 decoding',
        "mutation": 'inbox-key-unbounded-follow-read',
        "mutation_why": 'mutation using an unbounded or following read reopens key-file substitution and memory exhaustion',
        "expect": {'chain': ('lstat-private-regular', 'nofollow-read<=128', 'decode-base64'), 'key_no_follow': True, 'key_private': True},
        "normal": {'chain': ('lstat-private-regular', 'nofollow-read<=128', 'decode-base64'), 'key_no_follow': True, 'key_private': True, 'events': ('key-content-bounded-private-nofollow',)},
        "mutant": {'chain': ('follow-read-unbounded', 'decode-base64'), 'key_no_follow': False, 'events': ('mutation-key-read-unbounded',)},
    },
    "secure-file-read-detects-growth-race": {
        "invariant": 'bounded secure-file reads detect bytes growing beyond the validated file size',
        "mutation": 'secure-file-read-growth-race-missed',
        "mutation_why": 'mutation missing the growth race accepts bytes that were not covered by the size check',
        "expect": {'rejected': True, 'error': 'too large', 'chain': ('stat-size', 'read-bytes', 'bytesRead>size:reject')},
        "normal": {'rejected': True, 'error': 'too large', 'chain': ('stat-size', 'read-bytes', 'bytesRead>size:reject'), 'events': ('secure-read-growth-race-rejected',)},
        "mutant": {'rejected': False, 'error': '', 'chain': ('stat-size', 'read-bytes', 'growth-accepted'), 'events': ('mutation-growth-race-accepted',)},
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
