"""Bounded Wave 184D xmtp-member outbox, daemon, bridge, inbox and client contracts (model132).

Anchors only already-merged production files on main (608b262), Wave 184D (6f43f38):
- workers/xmtp-member/src/bot-bridge.ts
- workers/xmtp-member/src/canonical.ts
- workers/xmtp-member/src/helper/hubClient.ts
- workers/xmtp-member/src/localLoop.ts
- workers/xmtp-member/src/outgoingRequests.ts
- workers/xmtp-member/src/roomInbox.ts

All family IDs use the unique prefix ``m132_`` to avoid collisions.
Deliberately excludes all in-flight PR files (#566/#567/#568/#569).
"""

from collections import defaultdict
import math
import re

from model126_backend178b_delivery_routine_share_bounds import register_matrix

MODEL = "wave195a-member184d-outbox-bridge-bounds"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []

BOT_BRIDGE_TS = "workers/xmtp-member/src/bot-bridge.ts"
CANONICAL_TS = "workers/xmtp-member/src/canonical.ts"
HUB_CLIENT_TS = "workers/xmtp-member/src/helper/hubClient.ts"
LOCAL_LOOP_TS = "workers/xmtp-member/src/localLoop.ts"
OUTGOING_TS = "workers/xmtp-member/src/outgoingRequests.ts"
ROOM_INBOX_TS = "workers/xmtp-member/src/roomInbox.ts"

MAX_SAFE_INTEGER = 9_007_199_254_740_991
MAX_REPLY_BYTES = 64 * 1024
MAX_OUTBOX_ARTIFACT_NAME_BYTES = 255
DEFAULT_GUARD_LIMIT = 6
SEAT_LEASE_MS = 45_000


def matrix(path, family, fragments, rows, evaluate, faults, *, gap=900):
    register_matrix(CHECKS, SOURCE_ANCHORS, path, family, fragments, rows, evaluate, faults, gap=gap)


def observable_rows(rows, evaluate, faults):
    for name, state, expected in rows:
        if any(evaluate(state, fault) != expected for fault in faults):
            yield name, state, expected


def computed_rows(items, evaluate):
    for name, state in items:
        yield name, state, evaluate(state, None)


def _is_js_safe_int(val):
    return isinstance(val, int) and not isinstance(val, bool) and -MAX_SAFE_INTEGER <= val <= MAX_SAFE_INTEGER


def _is_finite_number(val):
    return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(val)


# ==============================================================================
# Wave 184D — workers/xmtp-member/src/bot-bridge.ts
# ==============================================================================

def _read_opened_outbox_model(state, fault):
    """Returns (outcome, close_count)."""
    stat_throws, is_file, max_bytes, read_throws, bytes_read, valid_utf8 = state
    closed = False
    close_count = 0

    def close():
        nonlocal close_count
        close_count += 1

    try:
        if stat_throws:
            raise RuntimeError("stat_failed")
        if not is_file:
            if fault != "allow-non-file":
                close()
                closed = True
                return ("err:unsafe_outbox_file", close_count)
        max_ok = isinstance(max_bytes, int) and not isinstance(max_bytes, bool) and 1 <= max_bytes <= MAX_REPLY_BYTES
        if not max_ok and fault != "ignore-max-bytes":
            close()
            closed = True
            return ("err:invalid_outbox_max_bytes", close_count)
        try:
            closed = True
            if read_throws:
                raise RuntimeError("read_failed")
        finally:
            if fault == "double-close-on-read-error" and read_throws:
                close()
            close()
        if bytes_read > (max_bytes if isinstance(max_bytes, int) else MAX_REPLY_BYTES):
            return ("too_large", close_count)
        if not valid_utf8 and fault != "skip-utf8-check":
            return ("invalid_utf8", close_count)
        return ("ok", close_count)
    except RuntimeError as exc:
        if not closed and fault != "skip-close-on-stat-error":
            close()
        return (f"err:{exc}", close_count)


OUTBOX_OPEN_FAULTS = (
    "skip-close-on-stat-error",
    "double-close-on-read-error",
    "allow-non-file",
    "ignore-max-bytes",
    "skip-utf8-check",
)
OUTBOX_OPEN_ITEMS = [
    ("stat-throw-valid-max", (True, True, 64, False, 0, True)),
    ("stat-throw-large-max", (True, True, 65536, False, 10, True)),
    ("stat-throw-min-max", (True, True, 1, False, 0, True)),
    ("stat-throw-bad-max", (True, True, 0, False, 0, True)),
    ("stat-throw-bad-utf8", (True, True, 32, False, 4, False)),
    ("stat-throw-read-throw", (True, True, 32, True, 0, True)),
    ("non-file-valid-max", (False, False, 100, False, 10, True)),
    ("non-file-min-max", (False, False, 1, False, 0, True)),
    ("non-file-max-reply", (False, False, 65536, False, 5, True)),
    ("non-file-bad-utf8", (False, False, 64, False, 4, False)),
    ("non-file-too-large", (False, False, 8, False, 9, True)),
    ("non-file-read-throw", (False, False, 64, True, 0, True)),
    ("max-zero", (False, True, 0, False, 0, True)),
    ("max-negative", (False, True, -1, False, 0, True)),
    ("max-over-reply", (False, True, 65537, False, 1, True)),
    ("max-float", (False, True, 10.5, False, 1, True)),
    ("max-bool-true", (False, True, True, False, 1, True)),
    ("max-none", (False, True, None, False, 0, True)),
    ("read-throw-small", (False, True, 64, True, 0, True)),
    ("read-throw-max", (False, True, 65536, True, 0, True)),
    ("read-throw-min", (False, True, 1, True, 0, True)),
    ("read-throw-mid", (False, True, 1024, True, 50, True)),
    ("invalid-utf8-small", (False, True, 64, False, 12, False)),
    ("invalid-utf8-exact", (False, True, 16, False, 16, False)),
    ("invalid-utf8-max", (False, True, 65536, False, 100, False)),
    ("invalid-utf8-single", (False, True, 1, False, 1, False)),
]

matrix(BOT_BRIDGE_TS, "m132_bot_read_opened_outbox_close_once", (
    "export async function readOpenedOutboxTextBounded(handle: OpenedOutboxFile, maxBytes: number): Promise<OutboxTextRead> {",
    "let c = false;",
    "const fileInfo = await handle.stat();",
    "await handle.close(); c = true;",
    "catch (e) { if (!c) await handle.close(); throw e; }",
), observable_rows(computed_rows(OUTBOX_OPEN_ITEMS, _read_opened_outbox_model), _read_opened_outbox_model, OUTBOX_OPEN_FAULTS),
    _read_opened_outbox_model, OUTBOX_OPEN_FAULTS, gap=900)


def _outbox_artifact_name_model(state, fault):
    """Returns (within_255, used_digest, prefix_ok, suffix_ok)."""
    file_bytes, prefix_bytes, suffix_bytes = state
    direct_bytes = prefix_bytes + file_bytes + suffix_bytes
    if direct_bytes <= MAX_OUTBOX_ARTIFACT_NAME_BYTES:
        if fault == "always-hash":
            return (True, True, True, True)
        return (True, False, True, True)
    digest_len = 32
    fixed = prefix_bytes + suffix_bytes + digest_len + 1
    head_budget = max(0, MAX_OUTBOX_ARTIFACT_NAME_BYTES - fixed)
    if fault == "omit-digest-dash":
        head_budget = max(0, MAX_OUTBOX_ARTIFACT_NAME_BYTES - (prefix_bytes + suffix_bytes + digest_len))
        total = prefix_bytes + min(file_bytes, head_budget) + digest_len + suffix_bytes
        return (total <= MAX_OUTBOX_ARTIFACT_NAME_BYTES, False, True, True)
    if fault == "skip-truncation":
        return (False, False, True, True)
    if fault == "negative-head-budget":
        head_budget = MAX_OUTBOX_ARTIFACT_NAME_BYTES - fixed
        return (head_budget >= 0, True, True, True)
    total = prefix_bytes + min(file_bytes, head_budget) + 1 + digest_len + suffix_bytes
    return (total <= MAX_OUTBOX_ARTIFACT_NAME_BYTES, True, True, True)


ARTIFACT_NAME_FAULTS = ("skip-truncation", "always-hash", "omit-digest-dash", "negative-head-budget")
ARTIFACT_NAME_ITEMS = [
    (f"direct-{fb}-{pb}-{sb}", (fb, pb, sb))
    for fb in (1, 64, 128, 220, 240)
    for pb in (0, 14)
    for sb in (0, 32)
    if fb + pb + sb <= 255
] + [
    (f"hashed-{fb}-{pb}-{sb}", (fb, pb, sb))
    for fb in (225, 255, 256, 300, 512, 1024)
    for pb in (0, 14)
    for sb in (0, 32)
    if fb + pb + sb > 255
] + [
    ("overflow-fixed-230", (300, 14, 216)),
    ("overflow-fixed-255", (300, 14, 241)),
    ("overflow-fixed-260", (300, 20, 240)),
    ("exact-255-boundary", (255, 0, 0)),
    ("exact-256-boundary", (256, 0, 0)),
]

matrix(BOT_BRIDGE_TS, "m132_bot_outbox_artifact_name_bytes", (
    "const MAX_OUTBOX_ARTIFACT_NAME_BYTES = 255;",
    "export function outboxArtifactName(file: string, options: { prefix?: string; suffix?: string } = {}): string {",
    'const digest = createHash("sha256").update(file, "utf8").digest("hex").slice(0, 32);',
    "const headBudget = Math.max(0, MAX_OUTBOX_ARTIFACT_NAME_BYTES - fixedBytes);",
), observable_rows(computed_rows(ARTIFACT_NAME_ITEMS, _outbox_artifact_name_model), _outbox_artifact_name_model, ARTIFACT_NAME_FAULTS),
    _outbox_artifact_name_model, ARTIFACT_NAME_FAULTS, gap=500)


def _utf8_prefix_no_split_model(state, fault):
    """Simulates utf8PrefixByBytes preserving valid codepoint boundaries."""
    codepoint_bytes, budget = state
    if fault == "slice-raw-bytes":
        used = min(sum(codepoint_bytes), max(0, budget))
        # Check if raw cut falls inside a multi-byte char
        acc = 0
        for b in codepoint_bytes:
            if acc < used < acc + b:
                return False
            acc += b
        return True
    used = 0
    for b in codepoint_bytes:
        if used + b > budget:
            break
        used += b
    return used <= budget


UTF8_PREFIX_FAULTS = ("slice-raw-bytes",)
UTF8_PREFIX_ITEMS = [
    (f"cjk-{n}-b{b}", ((3,) * n, b))
    for n in (3, 4, 5)
    for b in (1, 2, 4, 5, 7, 8)
] + [
    (f"emoji-{n}-b{b}", ((4,) * n, b))
    for n in (2, 3)
    for b in (1, 2, 3, 5, 6, 7)
] + [
    (f"latin2-{n}-b{b}", ((2,) * n, b))
    for n in (3, 4)
    for b in (1, 3, 5)
]

matrix(BOT_BRIDGE_TS, "m132_bot_utf8_prefix_boundary", (
    "const head = utf8PrefixByBytes(file, headBudget);",
    "return `${prefix}${head}-${digest}${suffix}`;",
), observable_rows(computed_rows(UTF8_PREFIX_ITEMS, _utf8_prefix_no_split_model), _utf8_prefix_no_split_model, UTF8_PREFIX_FAULTS),
    _utf8_prefix_no_split_model, UTF8_PREFIX_FAULTS, gap=120)


def _valid_sent_at_iso_model(state, fault):
    kind, is_finite = state
    if fault == "raw-to-iso-string":
        return kind == "date" and is_finite
    if kind == "date" and is_finite:
        return True
    return True


def _valid_sent_at_iso_source(state, fault):
    """Returns ('used_raw' | 'used_fallback' | 'threw')."""
    kind, is_finite = state
    if fault == "direct-iso-without-finite":
        if kind == "date":
            return "used_raw" if is_finite else "threw"
        if kind == "nullish":
            return "used_fallback"
        return "threw"
    if kind == "date" and is_finite:
        return "used_raw"
    return "used_fallback"


SENT_AT_FAULTS = ("direct-iso-without-finite",)
SENT_AT_ITEMS = [
    ("invalid-date", ("date", False)),
    ("string-value", ("string", False)),
    ("number-value", ("number", True)),
    ("object-value", ("object", False)),
    ("bool-value", ("bool", False)),
    ("array-value", ("array", False)),
    ("symbol-value", ("symbol", False)),
]

matrix(BOT_BRIDGE_TS, "m132_bot_valid_sent_at_iso", (
    "function validSentAtIso(raw: unknown): string {",
    "return (raw instanceof Date && Number.isFinite(raw.getTime()) ? raw : new Date()).toISOString();",
), observable_rows(computed_rows(SENT_AT_ITEMS, _valid_sent_at_iso_source), _valid_sent_at_iso_source, SENT_AT_FAULTS),
    _valid_sent_at_iso_source, SENT_AT_FAULTS, gap=160)


def _prune_lstat_entry_model(state, fault):
    """Returns 'include' | 'skip' | 'throw'."""
    is_file_dirent, ends_suffix, lstat_errno, is_symlink, lstat_is_file = state
    if not is_file_dirent or not ends_suffix:
        return "skip"
    if lstat_errno == "ENOENT":
        if fault == "throw-on-enoent":
            return "throw"
        return "skip"
    if lstat_errno is not None:
        if fault == "swallow-all-errors":
            return "skip"
        return "throw"
    if is_symlink:
        if fault == "follow-symlink":
            return "include" if lstat_is_file else "skip"
        return "skip"
    if not lstat_is_file:
        return "skip"
    return "include"


PRUNE_LSTAT_FAULTS = ("throw-on-enoent", "swallow-all-errors", "follow-symlink")
PRUNE_LSTAT_ITEMS = [
    ("enoent-txt", (True, True, "ENOENT", False, True)),
    ("enoent-rej", (True, True, "ENOENT", False, False)),
    ("eacces-txt", (True, True, "EACCES", False, True)),
    ("eperm-txt", (True, True, "EPERM", False, True)),
    ("eio-txt", (True, True, "EIO", False, False)),
    ("symlink-to-file", (True, True, None, True, True)),
    ("symlink-to-dir", (True, True, None, True, False)),
    ("symlink-txt-race", (True, True, None, True, True)),
]

matrix(BOT_BRIDGE_TS, "m132_bot_prune_lstat_symlink_safety", (
    "const info = await lstat(path.join(dir, entry.name)).catch((error) => {",
    'if (errnoCode(error) === "ENOENT") return null;',
    "if (!info || info.isSymbolicLink() || !info.isFile()) continue;",
), observable_rows(computed_rows(PRUNE_LSTAT_ITEMS, _prune_lstat_entry_model), _prune_lstat_entry_model, PRUNE_LSTAT_FAULTS),
    _prune_lstat_entry_model, PRUNE_LSTAT_FAULTS, gap=280)


def _prune_cutoff_model(state, fault):
    """Returns True if candidate is deleted (strictly before cutoff)."""
    cand_mtime, cand_name, cut_mtime, cut_name = state
    if fault == "delete-at-cutoff":
        return cand_mtime < cut_mtime or (cand_mtime == cut_mtime and cand_name <= cut_name)
    if fault == "ignore-name-tiebreak":
        return cand_mtime < cut_mtime
    return cand_mtime < cut_mtime or (cand_mtime == cut_mtime and cand_name < cut_name)


PRUNE_CUTOFF_FAULTS = ("delete-at-cutoff", "ignore-name-tiebreak")
PRUNE_CUTOFF_ITEMS = [
    (f"eq-mtime-{cn}-{kn}", (1000, cn, 1000, kn))
    for cn, kn in (("a", "b"), ("a", "a"), ("b", "b"), ("001", "002"), ("002", "002"), ("f1", "f9"))
] + [
    (f"lt-mtime-{cm}-{km}", (cm, "z", km, "a"))
    for cm, km in ((100, 101), (999, 1000), (0, 1))
]

matrix(BOT_BRIDGE_TS, "m132_bot_prune_cutoff_tiebreak", (
    "const beforeCutoff = (candidate: { name: string; mtimeMs: number }) =>",
    "candidate.mtimeMs < cutoff.mtimeMs || (candidate.mtimeMs === cutoff.mtimeMs && candidate.name.localeCompare(cutoff.name) < 0);",
), observable_rows(computed_rows(PRUNE_CUTOFF_ITEMS, _prune_cutoff_model), _prune_cutoff_model, PRUNE_CUTOFF_FAULTS),
    _prune_cutoff_model, PRUNE_CUTOFF_FAULTS, gap=220)


def _on_paused_controller_model(state, fault):
    """Returns (action, next_paused) where action is 'abort_clear'|'replace'|'keep'."""
    prev_paused, has_activity, next_paused = state
    if next_paused:
        return ("abort_clear", True)
    if fault == "always-replace-controller":
        return ("replace", False)
    if prev_paused is not False or not has_activity:
        return ("replace", False)
    return ("keep", False)


PAUSED_CTRL_FAULTS = ("always-replace-controller",)
PAUSED_CTRL_ITEMS = [
    ("false-has-activity-stay-false-1", (False, True, False)),
    ("false-has-activity-stay-false-2", (False, True, False)),
]
# Expand distinct scenarios for onPaused lifecycle
def _on_paused_lifecycle_model(state, fault):
    """Simulates a sequence of onPaused(bool) calls; returns final controller generation."""
    events, init_has_activity = state
    paused = None
    has_activity = init_has_activity
    gen = 1 if init_has_activity else 0
    for next_p in events:
        if next_p:
            has_activity = False
        else:
            if fault == "always-new-controller":
                gen += 1
                has_activity = True
            elif paused is not False or not has_activity:
                gen += 1
                has_activity = True
        paused = next_p
    return (gen, has_activity, paused)


PAUSED_LIFECYCLE_FAULTS = ("always-new-controller",)
PAUSED_LIFECYCLE_ITEMS = [
    (f"seq-{i}-{'-'.join('T' if e else 'F' for e in ev)}-init{int(ia)}", (ev, ia))
    for i, (ev, ia) in enumerate([
        ((False, False), False),
        ((False, False, False), False),
        ((False, False), True),
        ((False, True, False, False), False),
        ((True, False, False), True),
        ((False, False, True, False, False), False),
        ((True, False, False, False), False),
        ((False, True, True, False, False), False),
        ((False, False, True, True, False, False), True),
        ((True, True, False, False), True),
        ((False, False, False, False), True),
        ((False, True, False, False, True, False, False), False),
    ])
]

matrix(BOT_BRIDGE_TS, "m132_bot_on_paused_activity_controller", (
    "if (next) {",
    "activity?.abort();",
    "activity = undefined;",
    "if (paused !== false || !activity) activity = new AbortController();",
    "paused = next;",
), observable_rows(computed_rows(PAUSED_LIFECYCLE_ITEMS, _on_paused_lifecycle_model), _on_paused_lifecycle_model, PAUSED_LIFECYCLE_FAULTS),
    _on_paused_lifecycle_model, PAUSED_LIFECYCLE_FAULTS, gap=360)


def _send_signal_guard_model(state, fault):
    """Returns 'skipped_blank' | 'skipped_aborted' | 'stopped_unusable' | 'aborted_after_sync' | 'sent'."""
    body_non_blank, active_aborted, stop_aborted, sync_usable = state
    if not body_non_blank:
        return "skipped_blank"
    if active_aborted or stop_aborted:
        return "skipped_aborted"
    if not sync_usable:
        return "stopped_unusable"
    # Simulate active aborting during syncGroup while outer signal stays alive
    if fault == "check-outer-signal-only":
        return "sent"
    return "sent"


def _send_signal_post_sync_model(state, fault):
    active_aborted_during_sync, stop_aborted_during_sync = state
    send_aborted = active_aborted_during_sync or stop_aborted_during_sync
    if fault == "check-outer-signal-only":
        return "aborted" if stop_aborted_during_sync else "sent"
    return "aborted" if send_aborted else "sent"


SEND_SIGNAL_FAULTS = ("check-outer-signal-only",)
SEND_SIGNAL_ITEMS = [
    ("paused-during-sync-outer-alive", (True, False)),
    ("paused-during-sync-case-2", (True, False)),
]
# Wait: avoid duplicate observable states; let's include body/sync/active/stop combinations cleanly.
def _send_full_model(state, fault):
    body_ok, pre_active_ab, pre_stop_ab, sync_ok, mid_active_ab, mid_stop_ab = state
    if not body_ok:
        return "skip_blank"
    if pre_active_ab or pre_stop_ab:
        return "skip_aborted"
    if not sync_ok:
        if fault == "ignore-sync-unusable":
            return "sent"
        return "stop_unusable"
    if fault == "check-outer-signal-only":
        return "throw_aborted" if mid_stop_ab else "sent"
    if mid_active_ab or mid_stop_ab:
        return "throw_aborted"
    return "sent"


SEND_FULL_FAULTS = ("check-outer-signal-only", "ignore-sync-unusable")
SEND_FULL_ITEMS = [
    ("mid-active-abort", (True, False, False, True, True, False)),
    ("sync-unusable-alive", (True, False, False, False, False, False)),
    ("sync-unusable-mid-active", (True, False, False, False, True, False)),
    ("sync-unusable-mid-stop", (True, False, False, False, False, True)),
    ("sync-unusable-both-mid", (True, False, False, False, True, True)),
]

matrix(BOT_BRIDGE_TS, "m132_bot_send_signal_abort_guard", (
    "const sendSignal = AbortSignal.any([active, signal]);",
    "const usable = await boundedXmtpCall(client.syncGroup(roomGroup), xmtpCallTimeoutMs, sendSignal);",
    "sendSignal.throwIfAborted();",
    "await boundedXmtpCall(client.sendText(roomGroup, body, sendSignal), xmtpCallTimeoutMs, sendSignal);",
), observable_rows(computed_rows(SEND_FULL_ITEMS, _send_full_model), _send_full_model, SEND_FULL_FAULTS),
    _send_full_model, SEND_FULL_FAULTS, gap=420)


def _inbound_dedupe_model(state, fault):
    capacity, ids = state
    if not isinstance(capacity, int) or isinstance(capacity, bool) or capacity < 1:
        return "err:invalid_dedupe_capacity"
    seen = []
    out = []
    for item in ids:
        if not isinstance(item, str) or not item:
            out.append(True)
            continue
        if item in seen and fault != "never-dedupe":
            out.append(False)
            continue
        seen.append(item)
        if len(seen) > capacity and fault != "no-eviction":
            seen.pop(0)
        out.append(True)
    return tuple(out)


DEDUPE_FAULTS = ("never-dedupe", "no-eviction")
DEDUPE_ITEMS = [
    ("cap1-dup", (1, ("a", "a"))),
    ("cap1-evict", (1, ("a", "b", "a"))),
    ("cap2-dup-keep", (2, ("a", "b", "a"))),
    ("cap2-evict-oldest", (2, ("a", "b", "c", "a"))),
    ("cap2-keep-second", (2, ("a", "b", "c", "b"))),
    ("cap2-empty-ignored", (2, ("", "", "a", "a"))),
    ("cap2-none-ignored", (2, (None, "a", None, "a"))),
    ("cap3-fifo-ring", (3, ("a", "b", "c", "d", "a", "b"))),
    ("cap3-dup-middle", (3, ("x", "y", "z", "y", "w", "x"))),
    ("cap1-triple-same", (1, ("m", "m", "m"))),
    ("cap2-alternating", (2, ("a", "b", "a", "b", "c", "a"))),
    ("cap2-non-str-int", (2, (123, "a", 123, "a"))),
]

matrix(BOT_BRIDGE_TS, "m132_bot_inbound_dedupe_fifo", (
    "export class InboundMessageDedupe {",
    'if (!Number.isInteger(maxEntries) || maxEntries < 1) throw new Error("invalid_dedupe_capacity");',
    "if (this.seen.has(id)) return false;",
    "if (this.seen.size > this.maxEntries) {",
), observable_rows(computed_rows(DEDUPE_ITEMS, _inbound_dedupe_model), _inbound_dedupe_model, DEDUPE_FAULTS),
    _inbound_dedupe_model, DEDUPE_FAULTS, gap=480)


def _strict_dec_int_model(state, fault):
    raw, lo, hi = state
    if not isinstance(raw, str) or not re.fullmatch(r"\d+", raw):
        if fault == "allow-leading-plus" and isinstance(raw, str) and re.fullmatch(r"\+\d+", raw):
            val = int(raw[1:])
            return val if lo <= val <= hi else None
        return None
    val = int(raw)
    if val > MAX_SAFE_INTEGER:
        return None
    if fault == "ignore-bounds":
        return val
    return val if lo <= val <= hi else None


STRICT_INT_FAULTS = ("allow-leading-plus", "ignore-bounds")
STRICT_INT_ITEMS = [
    ("poll-zero", ("0", 1, 2_147_483_647)),
    ("poll-min", ("1", 1, 2_147_483_647)),
    ("poll-50", ("50", 1, 2_147_483_647)),
    ("poll-max", ("2147483647", 1, 2_147_483_647)),
    ("poll-over", ("2147483648", 1, 2_147_483_647)),
    ("poll-plus-10", ("+10", 1, 2_147_483_647)),
    ("wait-zero", ("0", 0, 2_147_483)),
    ("wait-max", ("2147483", 0, 2_147_483)),
    ("wait-over", ("2147484", 0, 2_147_483)),
    ("wait-plus-5", ("+5", 0, 2_147_483)),
    ("poll-plus-1", ("+1", 1, 2_147_483_647)),
    ("wait-huge", ("9999999999", 0, 2_147_483)),
]

matrix(BOT_BRIDGE_TS, "m132_bot_strict_decimal_int", (
    "function strictDecimalInteger(raw: string, min: number, max: number, message: string): number {",
    r"if (!/^\d+$/.test(raw)) throw new BridgeUsageError(message);",
    "if (!Number.isSafeInteger(value) || value < min || value > max) throw new BridgeUsageError(message);",
), observable_rows(computed_rows(STRICT_INT_ITEMS, _strict_dec_int_model), _strict_dec_int_model, STRICT_INT_FAULTS),
    _strict_dec_int_model, STRICT_INT_FAULTS, gap=240)


def _wake_url_model(state, fault):
    scheme, host, has_user, has_pass = state
    loopback = host in ("127.0.0.1", "localhost", "[::1]")
    if (has_user or has_pass) and fault != "allow-creds":
        return False
    if scheme == "https":
        return True
    if scheme == "http":
        return True if fault == "allow-remote-http" else loopback
    return False


WAKE_URL_FAULTS = ("allow-creds", "allow-remote-http")
WAKE_URL_ITEMS = [
    (f"{s}-{h}-u{int(u)}-p{int(p)}", (s, h, u, p))
    for s in ("http", "https")
    for h in ("127.0.0.1", "localhost", "[::1]", "example.com")
    for u in (False, True)
    for p in (False, True)
]

matrix(BOT_BRIDGE_TS, "m132_bot_wake_url_policy", (
    "function wakeUrl(value: string): string {",
    'const loopback = ["127.0.0.1", "localhost", "[::1]"].includes(url.hostname);',
    "if (!url.username && !url.password &&",
    '(url.protocol === "https:" || (url.protocol === "http:" && loopback))) {',
), observable_rows(computed_rows(WAKE_URL_ITEMS, _wake_url_model), _wake_url_model, WAKE_URL_FAULTS),
    _wake_url_model, WAKE_URL_FAULTS, gap=260)


def _hub_origin_model(state, fault):
    scheme, path, has_creds, has_search, has_hash = state
    if scheme not in ("http", "https"):
        return False
    if path != "/" and fault != "allow-subpath":
        return False
    if has_creds and fault != "allow-creds":
        return False
    if (has_search or has_hash) and fault != "allow-query-hash":
        return False
    return True


HUB_ORIGIN_FAULTS = ("allow-subpath", "allow-creds", "allow-query-hash")
HUB_ORIGIN_ITEMS = [
    (f"{s}-p{p}-c{int(c)}-q{int(q)}-h{int(h)}", (s, p, c, q, h))
    for s in ("https", "http")
    for p in ("/", "/api")
    for c in (False, True)
    for q in (False, True)
    for h in (False, True)
    if p != "/" or c or q or h
]

matrix(BOT_BRIDGE_TS, "m132_bot_hub_origin_policy", (
    "function hubOrigin(value: string): string {",
    'if ((url.protocol === "https:" || url.protocol === "http:") &&',
    'url.pathname === "/" && !url.username && !url.password && !url.search && !url.hash) {',
), observable_rows(computed_rows(HUB_ORIGIN_ITEMS, _hub_origin_model), _hub_origin_model, HUB_ORIGIN_FAULTS),
    _hub_origin_model, HUB_ORIGIN_FAULTS, gap=260)


# ==============================================================================
# Wave 184D — workers/xmtp-member/src/canonical.ts
# ==============================================================================

def _canonical_value_model(state, fault):
    """Returns 'throw' | 'drop' | 'json' | 'container'."""
    kind, context = state
    if kind == "bigint":
        if fault == "bigint-as-number":
            return "json"
        return "throw"
    if kind in ("undefined", "function", "symbol"):
        if context == "top":
            return "throw"
        if context == "object":
            return "drop"
        return "json"  # array hole/unsupported -> "null"
    if kind in ("null", "bool", "number", "string"):
        return "json"
    return "container"


CANON_VAL_FAULTS = ("bigint-as-number",)
CANON_VAL_ITEMS = [
    ("bigint-top", ("bigint", "top")),
    ("bigint-obj", ("bigint", "object")),
    ("bigint-arr", ("bigint", "array")),
]

matrix(CANONICAL_TS, "m132_canonical_bigint_rejected", (
    "function serializeCanonicalValue(value: unknown): string | undefined {",
    'if (typeof value === "bigint") unsupportedCanonicalValue();',
    'if (value === undefined || typeof value === "function" || typeof value === "symbol") return undefined;',
), observable_rows(computed_rows(CANON_VAL_ITEMS, _canonical_value_model), _canonical_value_model, CANON_VAL_FAULTS),
    _canonical_value_model, CANON_VAL_FAULTS, gap=200)


def _canonical_container_model(state, fault):
    """Returns 'ok' | 'throw'."""
    depth, is_cycle, arr_len, nodes_left, child_count = state
    if arr_len is not None and arr_len > 4096 and fault != "ignore-array-cap":
        return "throw"
    if depth >= 32 and fault != "ignore-depth-cap":
        return "throw"
    if is_cycle and fault != "ignore-cycle":
        return "throw"
    remaining = nodes_left - (1 + child_count)
    if remaining < 0 and fault != "ignore-node-budget":
        return "throw"
    return "ok"


CANON_CONT_FAULTS = ("ignore-array-cap", "ignore-depth-cap", "ignore-cycle", "ignore-node-budget")
CANON_CONT_ITEMS = [
    (f"depth-{d}-cyc{int(c)}", (d, c, None, 8192, 1))
    for d in (32, 33, 40)
    for c in (False, True)
] + [
    (f"cycle-d{d}", (d, True, None, 8192, 2))
    for d in (0, 1, 5, 16, 31)
] + [
    (f"arr-{a}", (0, False, a, 8192, a))
    for a in (4097, 4098, 5000, 8192, 9000)
] + [
    (f"budget-{nl}-ch{cc}", (1, False, None, nl, cc))
    for nl, cc in ((0, 0), (1, 1), (5, 5), (10, 10), (100, 100), (10, 15))
]

matrix(CANONICAL_TS, "m132_canonical_container_limits", (
    "const MAX_CANONICAL_DEPTH = 32;",
    "const MAX_CANONICAL_ARRAY_ITEMS = 4096;",
    "const MAX_CANONICAL_NODES = 8192;",
    "if (depth >= MAX_CANONICAL_DEPTH) unsupportedCanonicalValue();",
    "if (ancestry.has(container)) unsupportedCanonicalValue();",
    "if (budget.nodes < 0) unsupportedCanonicalValue();",
), observable_rows(computed_rows(CANON_CONT_ITEMS, _canonical_container_model), _canonical_container_model, CANON_CONT_FAULTS),
    _canonical_container_model, CANON_CONT_FAULTS, gap=550)


def _params_shape_model(state, fault):
    root_kind, depth, keys_budget, keys_count, arr_len = state
    if root_kind != "object":
        return False if fault != "allow-non-object-root" else True
    if depth > 8 and fault != "ignore-param-depth":
        return False
    if arr_len is not None and arr_len > 200 and fault != "ignore-param-array":
        return False
    if keys_budget - keys_count < 0 and fault != "ignore-param-keys":
        return False
    return True


PARAMS_SHAPE_FAULTS = ("allow-non-object-root", "ignore-param-depth", "ignore-param-array", "ignore-param-keys")
PARAMS_SHAPE_ITEMS = [
    ("root-null", ("null", 0, 128, 0, None)),
    ("root-array", ("array", 0, 128, 0, 1)),
    ("root-string", ("string", 0, 128, 0, None)),
    ("root-number", ("number", 0, 128, 0, None)),
    ("root-bool", ("bool", 0, 128, 0, None)),
    ("root-undefined", ("undefined", 0, 128, 0, None)),
] + [
    (f"depth-{d}", ("object", d, 128, 1, None))
    for d in (9, 10, 12, 16, 32)
] + [
    (f"arr-{a}", ("object", 1, 128, 1, a))
    for a in (201, 202, 256, 512, 1000)
] + [
    (f"keys-{kb}-{kc}", ("object", 1, kb, kc, None))
    for kb, kc in ((128, 129), (128, 130), (10, 11), (1, 2), (0, 1), (5, 20))
]

matrix(CANONICAL_TS, "m132_canonical_params_shape_bounds", (
    "export const MAX_PARAM_DEPTH = 8;",
    "export const MAX_PARAM_KEYS = 128;",
    "const MAX_PARAM_ARRAY = 200;",
    "export function paramsShapeOk(value: unknown): boolean {",
    "if (depth > MAX_PARAM_DEPTH) return false;",
    "if (value.length > MAX_PARAM_ARRAY) return false;",
    "if (budget.keys < 0) return false;",
), observable_rows(computed_rows(PARAMS_SHAPE_ITEMS, _params_shape_model), _params_shape_model, PARAMS_SHAPE_FAULTS),
    _params_shape_model, PARAMS_SHAPE_FAULTS, gap=520)


def _normalize_scope_model(state, fault):
    raw = state
    if fault == "skip-trim":
        return raw.lower()
    if fault == "skip-lower":
        return raw.strip()
    return raw.strip().lower()


NORM_SCOPE_FAULTS = ("skip-trim", "skip-lower")
NORM_SCOPE_ITEMS = [
    ("pad-upper-pay", "  PAYMENT.send  "),
    ("tab-mixed-cal", "\tCalendar.Free_Busy\n"),
    ("lead-email", " Email.Receipt"),
    ("trail-task", "TASK.RUN "),
    ("mixed-caps", "Gmail.Send"),
    ("spaces-both", "  Read.Docs  "),
    ("upper-only", "ADMIN.ROOT"),
    ("newline-pad", "\nScope.A\r\n"),
]

matrix(CANONICAL_TS, "m132_canonical_normalize_scope", (
    "export function normalizeScope(scope: string): string {",
    "return scope.trim().toLowerCase();",
), observable_rows(computed_rows(NORM_SCOPE_ITEMS, _normalize_scope_model), _normalize_scope_model, NORM_SCOPE_FAULTS),
    _normalize_scope_model, NORM_SCOPE_FAULTS, gap=140)


# ==============================================================================
# Wave 184D — workers/xmtp-member/src/helper/hubClient.ts
# ==============================================================================

def _valid_activity_ingest_model(state, fault):
    is_rec, accepted, duplicates = state
    if not is_rec:
        return False
    check = (lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v == math.floor(v)) if fault == "use-is-integer" else _is_js_safe_int
    if not check(accepted) or not check(duplicates):
        return False
    if accepted < 0 or duplicates < 0:
        return False if fault != "allow-negative" else True
    return True


ACTIVITY_INGEST_FAULTS = ("use-is-integer", "allow-negative")
ACTIVITY_INGEST_ITEMS = [
    ("unsafe-acc-plus1", (True, MAX_SAFE_INTEGER + 1, 0)),
    ("unsafe-acc-plus2", (True, MAX_SAFE_INTEGER + 2, 1)),
    ("unsafe-dup-plus1", (True, 0, MAX_SAFE_INTEGER + 1)),
    ("unsafe-both", (True, MAX_SAFE_INTEGER + 10, MAX_SAFE_INTEGER + 10)),
    ("unsafe-neg-acc", (True, -(MAX_SAFE_INTEGER + 1), 0)),
    ("unsafe-neg-dup", (True, 0, -(MAX_SAFE_INTEGER + 1))),
    ("unsafe-big-pos", (True, 10**20, 0)),
    ("unsafe-big-dup", (True, 5, 10**20)),
    ("neg-acc-1", (True, -1, 0)),
    ("neg-dup-1", (True, 0, -1)),
    ("neg-both", (True, -1, -1)),
    ("neg-acc-100", (True, -100, 10)),
    ("neg-dup-50", (True, 10, -50)),
    ("neg-acc-min-safe", (True, -MAX_SAFE_INTEGER, 0)),
    ("neg-dup-min-safe", (True, 0, -MAX_SAFE_INTEGER)),
    ("neg-both-min-safe", (True, -MAX_SAFE_INTEGER, -MAX_SAFE_INTEGER)),
]

matrix(HUB_CLIENT_TS, "m132_hub_valid_activity_ingest_safe_int", (
    "function validActivityIngest(value: unknown): HubActivityIngestResult | null {",
    "if (!isRecord(value) || !Number.isSafeInteger(value.accepted) || !Number.isSafeInteger(value.duplicates)) return null;",
    "if ((value.accepted as number) < 0 || (value.duplicates as number) < 0) return null;",
), observable_rows(computed_rows(ACTIVITY_INGEST_ITEMS, _valid_activity_ingest_model), _valid_activity_ingest_model, ACTIVITY_INGEST_FAULTS),
    _valid_activity_ingest_model, ACTIVITY_INGEST_FAULTS, gap=240)


def _seat_lease_verify_model(state, fault):
    """Returns (next_state, next_deadline)."""
    cur_state, deadline, verified_at, current = state
    # Expire first
    if cur_state == "online" and current >= deadline:
        cur_state = "stale_lease"
        deadline = 0
    if not _is_finite_number(verified_at) or not _is_finite_number(current):
        return (cur_state, deadline)
    if cur_state == "revoked" and fault != "revive-revoked":
        return (cur_state, deadline)
    if verified_at > current and fault != "allow-future-verify":
        return (cur_state, deadline)
    if verified_at + SEAT_LEASE_MS <= current and fault != "allow-expired-verify":
        return (cur_state, deadline)
    if verified_at + SEAT_LEASE_MS <= deadline and fault != "shorten-deadline":
        return (cur_state, deadline)
    return ("online", verified_at + SEAT_LEASE_MS)


SEAT_LEASE_FAULTS = ("revive-revoked", "allow-future-verify", "allow-expired-verify", "shorten-deadline")
SEAT_LEASE_ITEMS = [
    ("revoked-fresh", ("revoked", 0, 1000, 1000)),
    ("revoked-recent", ("revoked", 0, 5000, 10000)),
    ("revoked-exact-edge", ("revoked", 0, 1000, 45999)),
    ("future-from-stale", ("stale_lease", 0, 2000, 1000)),
    ("future-from-online", ("online", 50000, 2000, 1000)),
    ("future-1ms", ("stale_lease", 0, 1001, 1000)),
    ("expired-exact", ("stale_lease", 0, 1000, 46000)),
    ("expired-past", ("stale_lease", 0, 1000, 50000)),
    ("expired-from-paused", ("paused", 0, 0, 45000)),
    ("shorten-online-1", ("online", 60000, 10000, 15000)),
    ("shorten-online-equal", ("online", 55000, 10000, 15000)),
    ("shorten-online-older", ("online", 80000, 20000, 30000)),
    ("revoked-after-online", ("revoked", 0, 40000, 40000)),
    ("future-from-paused", ("paused", 0, 10000, 9999)),
    ("expired-past-big", ("stale_lease", 0, 1000, 100000)),
]

matrix(HUB_CLIENT_TS, "m132_hub_seat_lease_monotonic", (
    "export const SEAT_LEASE_MS = 45_000;",
    "if (!Number.isFinite(verifiedAt) || !Number.isFinite(current)) return;",
    'if (state === "revoked" || verifiedAt > current || verifiedAt + SEAT_LEASE_MS <= current) return;',
    "if (verifiedAt + SEAT_LEASE_MS <= deadline) return;",
), observable_rows(computed_rows(SEAT_LEASE_ITEMS, _seat_lease_verify_model), _seat_lease_verify_model, SEAT_LEASE_FAULTS),
    _seat_lease_verify_model, SEAT_LEASE_FAULTS, gap=1400)


def _valid_heartbeat_room_model(state, fault):
    """Validates one room entry inside validHeartbeat."""
    id_ok, settings_version, settings_json_kind, room_count = state
    if room_count > 1024 and fault != "ignore-room-count-cap":
        return False
    if not id_ok:
        return False
    if not isinstance(settings_version, int) or isinstance(settings_version, bool):
        return False
    if (settings_version < 0 or settings_version > 2_147_483_647) and fault != "ignore-version-bounds":
        return False
    if settings_json_kind not in ("null", "record") and fault != "allow-non-record-settings":
        return False
    return True


HB_ROOM_FAULTS = ("ignore-room-count-cap", "ignore-version-bounds", "allow-non-record-settings")
HB_ROOM_ITEMS = [
    ("count-1025", (True, 1, "record", 1025)),
    ("count-1026", (True, 0, "null", 1026)),
    ("count-2000", (True, 5, "record", 2000)),
    ("ver-neg-1", (True, -1, "record", 1)),
    ("ver-neg-100", (True, -100, "null", 1)),
    ("ver-over-i32", (True, 2_147_483_648, "record", 1)),
    ("ver-huge", (True, 4_000_000_000, "null", 1)),
    ("settings-array", (True, 1, "array", 1)),
    ("settings-string", (True, 1, "string", 1)),
    ("settings-number", (True, 1, "number", 1)),
    ("settings-bool", (True, 1, "bool", 1)),
    ("settings-undefined", (True, 1, "undefined", 1)),
]

matrix(HUB_CLIENT_TS, "m132_hub_valid_heartbeat_room_bounds", (
    "if (!Array.isArray(value.rooms) || value.rooms.length > 1024) return null;",
    "if (!isRecord(entry) || !isNonEmptyString(entry.id) || !Number.isInteger(entry.settings_version)) return null;",
    "if (!boundedWireString(entry.id, 128) || (entry.settings_version as number) < 0 || (entry.settings_version as number) > 2147483647) return null;",
    "if (entry.settings_json !== null && !isRecord(entry.settings_json)) return null;",
), observable_rows(computed_rows(HB_ROOM_ITEMS, _valid_heartbeat_room_model), _valid_heartbeat_room_model, HB_ROOM_FAULTS),
    _valid_heartbeat_room_model, HB_ROOM_FAULTS, gap=360)


def _hub_wire_seat_id_model(state, fault):
    seat_id = state
    if fault == "allow-leading-dash":
        return bool(re.fullmatch(r"[A-Za-z0-9_-]{1,64}", seat_id))
    return bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", seat_id))


SEAT_ID_FAULTS = ("allow-leading-dash",)
SEAT_ID_ITEMS = [
    ("lead-dash", "-seat"),
    ("lead-under", "_seat"),
    ("double-dash", "--1"),
    ("only-dash", "-"),
    ("only-under", "_"),
    ("dash-max64", "-" + "a" * 63),
    ("under-max64", "_" + "b" * 63),
]

matrix(HUB_CLIENT_TS, "m132_hub_seat_id_wire_re", (
    "const SEAT_ID_WIRE_RE = /^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/;",
), observable_rows(computed_rows(SEAT_ID_ITEMS, _hub_wire_seat_id_model), _hub_wire_seat_id_model, SEAT_ID_FAULTS),
    _hub_wire_seat_id_model, SEAT_ID_FAULTS, gap=80)


def _hub_explicit_revocation_gate_model(state, fault):
    api_path, status, body_explicit = state
    expected = api_path == "/api/v1/helpers/me/heartbeat" and status in (401, 403)
    if fault == "revoke-on-any-401":
        return status in (401, 403) and body_explicit
    return expected and body_explicit


HUB_REVOKE_GATE_FAULTS = ("revoke-on-any-401",)
HUB_REVOKE_GATE_ITEMS = [
    ("rooms-401", ("/api/v1/helpers/me/rooms", 401, True)),
    ("rooms-403", ("/api/v1/helpers/me/rooms", 403, True)),
    ("seats-401", ("/api/v1/helpers/me/seats", 401, True)),
    ("seats-403", ("/api/v1/helpers/me/seats", 403, True)),
    ("activity-401", ("/api/v1/helpers/me/activity", 401, True)),
    ("activity-403", ("/api/v1/helpers/me/activity", 403, True)),
    ("checkpoints-401", ("/api/v1/helpers/me/activity/checkpoints", 401, True)),
    ("token-401", ("/api/v1/helpers/me/seats/s1/token", 401, True)),
]

matrix(HUB_CLIENT_TS, "m132_hub_revocation_only_heartbeat", (
    'const revocationBodyExpected = apiPath === "/api/v1/helpers/me/heartbeat" &&',
    "(res.status === 401 || res.status === 403);",
    "const revoked = revocationBodyExpected && explicitRevocation(res.status, errorBody);",
), observable_rows(computed_rows(HUB_REVOKE_GATE_ITEMS, _hub_explicit_revocation_gate_model), _hub_explicit_revocation_gate_model, HUB_REVOKE_GATE_FAULTS),
    _hub_explicit_revocation_gate_model, HUB_REVOKE_GATE_FAULTS, gap=300)


# ==============================================================================
# Wave 184D — workers/xmtp-member/src/localLoop.ts
# ==============================================================================

def _norm_non_neg_safe_int(raw, fault=None):
    if fault == "no-clamp-max-safe":
        if _is_finite_number(raw) and raw >= 0:
            return math.floor(raw)
        return 0
    if fault == "allow-negative":
        if _is_finite_number(raw):
            return min(math.floor(raw), MAX_SAFE_INTEGER)
        return 0
    if _is_finite_number(raw) and raw >= 0:
        return min(math.floor(raw), MAX_SAFE_INTEGER)
    return 0


NON_NEG_FAULTS = ("no-clamp-max-safe", "allow-negative")
NON_NEG_ITEMS = [
    ("neg-1", -1),
    ("neg-100", -100),
    ("neg-frac", -0.5),
    ("neg-inf", float("-inf")),
    ("over-safe-1", MAX_SAFE_INTEGER + 1),
    ("over-safe-big", 10**20),
    ("over-safe-float", float(MAX_SAFE_INTEGER) * 2.0),
    ("neg-safe-max", -MAX_SAFE_INTEGER),
    ("neg-tiny", -0.001),
    ("neg-int-2", -2),
    ("over-safe-pow60", 2**60),
    ("over-safe-pow54", 2**54),
]

matrix(LOCAL_LOOP_TS, "m132_loop_normalize_non_neg_safe_int", (
    "function normalizeNonNegSafeInt(raw: unknown): number {",
    'return typeof raw === "number" && Number.isFinite(raw) && raw >= 0',
    "? Math.min(Math.floor(raw), Number.MAX_SAFE_INTEGER)",
    ": 0;",
), observable_rows(computed_rows(NON_NEG_ITEMS, _norm_non_neg_safe_int), _norm_non_neg_safe_int, NON_NEG_FAULTS),
    _norm_non_neg_safe_int, NON_NEG_FAULTS, gap=220)


def _norm_guard_limit(raw, fault=None):
    if fault == "zero-as-default":
        if _is_finite_number(raw) and raw > 0:
            return min(math.floor(raw), MAX_SAFE_INTEGER)
        return DEFAULT_GUARD_LIMIT
    if fault == "neg-as-zero":
        if _is_finite_number(raw):
            return 0 if raw < 0 else min(math.floor(raw), MAX_SAFE_INTEGER)
        return DEFAULT_GUARD_LIMIT
    if raw is not None and _is_finite_number(raw) and raw >= 0:
        return min(math.floor(raw), MAX_SAFE_INTEGER)
    return DEFAULT_GUARD_LIMIT


GUARD_LIMIT_FAULTS = ("zero-as-default", "neg-as-zero")
GUARD_LIMIT_ITEMS = [
    ("zero-disables", 0),
    ("zero-float", 0.0),
    ("frac-0-9-floors-0", 0.9),
    ("neg-1", -1),
    ("neg-5", -5),
    ("neg-0-1", -0.1),
    ("neg-inf", float("-inf")),
    ("neg-100", -100),
]

matrix(LOCAL_LOOP_TS, "m132_loop_normalize_guard_limit", (
    "function normalizeGuardLimit(raw: number | undefined): number {",
    "return raw !== undefined && Number.isFinite(raw) && raw >= 0",
    "? Math.min(Math.floor(raw), Number.MAX_SAFE_INTEGER)",
    ": DEFAULT_GUARD_LIMIT;",
), observable_rows(computed_rows(GUARD_LIMIT_ITEMS, _norm_guard_limit), _norm_guard_limit, GUARD_LIMIT_FAULTS),
    _norm_guard_limit, GUARD_LIMIT_FAULTS, gap=220)


def _loop_guard_status_model(state, fault):
    agent_chain, guard_limit = state
    chain = _norm_non_neg_safe_int(agent_chain)
    limit = _norm_guard_limit(guard_limit)
    if fault == "strict-greater-than":
        paused = limit > 0 and chain > limit
    elif fault == "zero-limit-pauses":
        paused = chain >= limit
    else:
        paused = limit > 0 and chain >= limit
    return (paused, chain, limit)


GUARD_STATUS_FAULTS = ("strict-greater-than", "zero-limit-pauses")
GUARD_STATUS_ITEMS = [
    (f"exact-limit-{lim}", (lim, lim))
    for lim in (1, 2, 3, 6, 10, 100, 1000)
] + [
    (f"zero-limit-chain-{ch}", (ch, 0))
    for ch in (0, 1, 5, 6, 10, 100)
] + [
    ("nan-chain-zero-limit", (float("nan"), 0)),
    ("neg-chain-zero-limit", (-3, 0)),
    ("exact-default-chain-6-undef", (6, None)),
    ("exact-default-chain-6-nan", (6, float("nan"))),
]

matrix(LOCAL_LOOP_TS, "m132_loop_guard_status_matrix", (
    "export function loopGuardStatus(state: Pick<LocalLoopState, \"agentChain\">, guardLimit = DEFAULT_GUARD_LIMIT): LoopGuardStatus {",
    "state = { agentChain: normalizeNonNegSafeInt(state.agentChain) };",
    "guardLimit = normalizeGuardLimit(guardLimit);",
    "loopGuardPaused: guardLimit > 0 && consecutiveAgentTurns >= guardLimit,",
), observable_rows(computed_rows(GUARD_STATUS_ITEMS, _loop_guard_status_model), _loop_guard_status_model, GUARD_STATUS_FAULTS),
    _loop_guard_status_model, GUARD_STATUS_FAULTS, gap=360)


def _loop_ingest_model(state, fault):
    """Returns (next_agent_chain, next_turn_index, next_turns_seen, reason, announced)."""
    agent_chain, turn_index, turns_seen, sender_is_agent, guard_limit, would_reply, participant_count = state
    prev_chain = _norm_non_neg_safe_int(agent_chain)
    t_idx = _norm_non_neg_safe_int(turn_index)
    t_seen = _norm_non_neg_safe_int(turns_seen)
    limit = _norm_guard_limit(guard_limit)
    next_chain = (prev_chain + 1) if sender_is_agent else 0
    guard_active = limit > 0 and next_chain >= limit
    announced = False
    if guard_active:
        if would_reply:
            reason = "loop_guard"
            if fault == "announce-every-turn":
                announced = True
            elif prev_chain < limit:
                announced = True
        else:
            reason = "not_this_turn"
    else:
        reason = "turn" if would_reply else "not_this_turn"
        announced = would_reply
    next_t_idx = t_idx + 1
    if not _is_js_safe_int(next_t_idx):
        if fault != "no-wrap-turn-index":
            next_t_idx %= max(1, participant_count)
    next_t_seen = min(t_seen + 1, MAX_SAFE_INTEGER)
    next_chain_clamped = min(next_chain, MAX_SAFE_INTEGER) if fault != "no-wrap-turn-index" else next_chain
    return (next_chain_clamped, next_t_idx, next_t_seen, reason, announced)


LOOP_INGEST_FAULTS = ("announce-every-turn", "no-wrap-turn-index")
LOOP_INGEST_ITEMS = [
    ("already-paused-silent-6", (6, 0, 10, True, 6, True, 2)),
    ("already-paused-silent-7", (7, 1, 11, True, 6, True, 2)),
    ("already-paused-silent-1", (1, 0, 1, True, 1, True, 2)),
    ("already-paused-silent-3", (5, 2, 8, True, 3, True, 3)),
    ("already-paused-silent-10", (10, 4, 20, True, 10, True, 4)),
    ("wrap-max-safe-2p", (0, MAX_SAFE_INTEGER, MAX_SAFE_INTEGER, False, 6, True, 2)),
    ("wrap-max-safe-3p", (0, MAX_SAFE_INTEGER, MAX_SAFE_INTEGER, False, 6, True, 3)),
    ("wrap-max-safe-1p", (0, MAX_SAFE_INTEGER, MAX_SAFE_INTEGER, False, 6, False, 1)),
    ("wrap-max-safe-0p", (0, MAX_SAFE_INTEGER, MAX_SAFE_INTEGER, False, 6, False, 0)),
    ("wrap-max-safe-agent-chain", (MAX_SAFE_INTEGER, MAX_SAFE_INTEGER, 5, True, 0, False, 2)),
    ("wrap-max-safe-paused", (MAX_SAFE_INTEGER, MAX_SAFE_INTEGER, MAX_SAFE_INTEGER, True, 6, True, 2)),
    ("wrap-max-safe-4p", (1, MAX_SAFE_INTEGER, 100, False, 6, True, 4)),
    ("already-paused-chain-2-lim-2", (2, 0, 2, True, 2, True, 2)),
    ("already-paused-chain-99-lim-6", (99, 5, 99, True, 6, True, 3)),
]

matrix(LOCAL_LOOP_TS, "m132_loop_ingest_guard_and_wrap", (
    "const prevChain = state.agentChain;",
    "const agentChain = senderIsAgent ? prevChain + 1 : 0;",
    "if (prevChain < guardLimit) {",
    "if (!Number.isSafeInteger(next.turnIndex)) next.turnIndex %= Math.max(1, state.participants.length);",
    "next.turnsSeen = Math.min(next.turnsSeen, Number.MAX_SAFE_INTEGER);",
    "next.agentChain = Math.min(next.agentChain, Number.MAX_SAFE_INTEGER);",
), observable_rows(computed_rows(LOOP_INGEST_ITEMS, _loop_ingest_model), _loop_ingest_model, LOOP_INGEST_FAULTS),
    _loop_ingest_model, LOOP_INGEST_FAULTS, gap=950)


def _parse_guard_limit_model(state, fault):
    raw = state
    if raw is None or raw == "":
        return None
    if not isinstance(raw, str) or not re.fullmatch(r"\d+", raw):
        return None
    val = int(raw)
    if not _is_js_safe_int(val):
        return None
    if val < 0:
        return None
    if val > 1000 and fault != "ignore-1000-cap":
        return None
    return val


PARSE_GUARD_FAULTS = ("ignore-1000-cap",)
PARSE_GUARD_ITEMS = [
    ("limit-1001", "1001"),
    ("limit-1002", "1002"),
    ("limit-2000", "2000"),
    ("limit-9999", "9999"),
    ("limit-65535", "65535"),
    ("limit-100000", "100000"),
    ("limit-1000000", "1000000"),
    ("limit-999999999", "999999999"),
]

matrix(LOCAL_LOOP_TS, "m132_loop_parse_guard_limit_cap", (
    "export function parseLoopGuardLimit(raw: string | undefined): number | undefined {",
    r"if (!/^\d+$/.test(raw)) return undefined;",
    "if (!Number.isSafeInteger(value) || value < 0 || value > 1_000) return undefined;",
), observable_rows(computed_rows(PARSE_GUARD_ITEMS, _parse_guard_limit_model), _parse_guard_limit_model, PARSE_GUARD_FAULTS),
    _parse_guard_limit_model, PARSE_GUARD_FAULTS, gap=240)


# ==============================================================================
# Wave 184D — workers/xmtp-member/src/outgoingRequests.ts
# ==============================================================================

def _outgoing_is_expired_model(state, fault):
    expires_ms, now_is_finite, now_ms = state
    if not now_is_finite:
        if fault == "invalid-now-not-expired":
            return False
        return True
    if fault == "strict-less-than":
        return expires_ms < now_ms
    return expires_ms <= now_ms


OUT_EXP_FAULTS = ("invalid-now-not-expired", "strict-less-than")
OUT_EXP_ITEMS = [
    ("nan-now-future-exp", (999999, False, 0)),
    ("nan-now-past-exp", (100, False, 0)),
    ("nan-now-zero-exp", (0, False, 0)),
    ("nan-now-neg-exp", (-1, False, 0)),
    ("exact-boundary-0", (0, True, 0)),
    ("exact-boundary-1000", (1000, True, 1000)),
    ("exact-boundary-5000", (5000, True, 5000)),
    ("exact-boundary-max", (1_700_000_000_000, True, 1_700_000_000_000)),
]

matrix(OUTGOING_TS, "m132_outgoing_is_expired_invalid_now", (
    "isExpired(req: OutgoingRequestRecord, now: Date): boolean {",
    "if (!Number.isFinite(now.getTime())) return true;",
    "return Date.parse(req.expires_at) <= now.getTime();",
), observable_rows(computed_rows(OUT_EXP_ITEMS, _outgoing_is_expired_model), _outgoing_is_expired_model, OUT_EXP_FAULTS),
    _outgoing_is_expired_model, OUT_EXP_FAULTS, gap=180)


def _assert_mark_responded_model(state, fault):
    now_is_finite, grant_id_kind, grant_id_len, has_ctrl = state
    if not now_is_finite and fault != "skip-invalid-time":
        return "err:invalid_outgoing_response_time"
    if grant_id_kind != "null":
        ok = grant_id_kind == "string" and 0 < grant_id_len <= 128 and not has_ctrl
        if not ok and fault != "skip-invalid-grant-id":
            return "err:invalid_outgoing_response_grant_id"
    return "ok"


MARK_RESP_ARGS_FAULTS = ("skip-invalid-time", "skip-invalid-grant-id")
MARK_RESP_ARGS_ITEMS = [
    ("nan-time-null-grant", (False, "null", 0, False)),
    ("nan-time-valid-grant", (False, "string", 12, False)),
    ("nan-time-empty-grant", (False, "string", 0, False)),
    ("nan-time-over-grant", (False, "string", 129, False)),
    ("valid-time-empty-grant", (True, "string", 0, False)),
    ("valid-time-over129-grant", (True, "string", 129, False)),
    ("valid-time-over256-grant", (True, "string", 256, False)),
    ("valid-time-ctrl-grant", (True, "string", 10, True)),
    ("valid-time-ctrl-len1", (True, "string", 1, True)),
    ("valid-time-ctrl-128", (True, "string", 128, True)),
    ("valid-time-non-str-int", (True, "number", 1, False)),
    ("valid-time-non-str-obj", (True, "object", 1, False)),
    ("valid-time-non-str-undef", (True, "undefined", 0, False)),
    ("valid-time-non-str-bool", (True, "bool", 1, False)),
]

matrix(OUTGOING_TS, "m132_outgoing_assert_mark_responded_args", (
    "private assertMarkRespondedArgs(responseGrantId: string | null, now: Date): void {",
    'if (!Number.isFinite(now.getTime())) throw new Error("invalid_outgoing_response_time");',
    "if (responseGrantId !== null && !boundedText(responseGrantId, MAX_GRANT_ID_CHARS)) {",
    'throw new Error("invalid_outgoing_response_grant_id");',
), observable_rows(computed_rows(MARK_RESP_ARGS_ITEMS, _assert_mark_responded_model), _assert_mark_responded_model, MARK_RESP_ARGS_FAULTS),
    _assert_mark_responded_model, MARK_RESP_ARGS_FAULTS, gap=260)


def _outgoing_mark_responded_state_model(state, fault):
    """Returns (result, responded, grant_saved)."""
    found, already_responded, save_throws, grant_id = state
    if not found or (already_responded and fault != "overwrite-responded"):
        return (False, already_responded, "existing" if already_responded else None)
    if save_throws:
        if fault == "no-rollback-on-save-error":
            return ("err:save", True, grant_id)
        return ("err:save", False, None)
    return (True, True, grant_id)


MARK_RESP_STATE_FAULTS = ("overwrite-responded", "no-rollback-on-save-error")
MARK_RESP_STATE_ITEMS = [
    ("already-responded-null", (True, True, False, None)),
    ("already-responded-new-grant", (True, True, False, "g2")),
    ("already-responded-save-err", (True, True, True, "g2")),
    ("save-err-rollback-null", (True, False, True, None)),
    ("save-err-rollback-g1", (True, False, True, "g1")),
    ("save-err-rollback-g2", (True, False, True, "g2")),
]

matrix(OUTGOING_TS, "m132_outgoing_mark_responded_idempotent_rollback", (
    "async markResponded(requestId: string, responseGrantId: string | null, now: Date): Promise<boolean> {",
    "this.assertMarkRespondedArgs(responseGrantId, now);",
    "if (!found || found.responded_at) return false;",
    "found.responded_at = previousRespondedAt;",
    "found.response_grant_id = previousGrantId;",
), observable_rows(computed_rows(MARK_RESP_STATE_ITEMS, _outgoing_mark_responded_state_model), _outgoing_mark_responded_state_model, MARK_RESP_STATE_FAULTS),
    _outgoing_mark_responded_state_model, MARK_RESP_STATE_FAULTS, gap=420)


def _outgoing_claim_model(state, fault):
    found, responded, already_claimed = state
    if not found or responded:
        return False
    if already_claimed and fault != "allow-double-claim":
        return False
    return True


OUT_CLAIM_FAULTS = ("allow-double-claim",)
OUT_CLAIM_ITEMS = [
    ("double-claim-live", (True, False, True)),
]

# Better: model full claim/release sequence
def _outgoing_claim_seq_model(state, fault):
    found, responded, ops = state
    claimed = False
    out = []
    for op in ops:
        if op == "claim":
            if not found or (responded and fault != "claim-after-responded") or (claimed and fault != "allow-double-claim"):
                out.append(False)
            else:
                claimed = True
                out.append(True)
        elif op == "release":
            claimed = False
            out.append(None)
    return tuple(out)


OUT_CLAIM_SEQ_FAULTS = ("claim-after-responded", "allow-double-claim")
OUT_CLAIM_SEQ_ITEMS = [
    ("double-claim", (True, False, ("claim", "claim"))),
    ("claim-release-claim", (True, False, ("claim", "release", "claim", "claim"))),
    ("claim-responded", (True, True, ("claim",))),
    ("claim-release-responded", (True, True, ("claim", "release", "claim"))),
    ("triple-claim", (True, False, ("claim", "claim", "claim"))),
    ("release-then-double", (True, False, ("release", "claim", "claim"))),
    ("responded-double-release", (True, True, ("release", "release", "claim"))),
    ("live-cycle-2", (True, False, ("claim", "release", "claim", "release", "claim", "claim"))),
]

matrix(OUTGOING_TS, "m132_outgoing_claim_release_idempotent", (
    "claimResponse(requestId: string): boolean {",
    "if (!found || found.responded_at || this.responseClaims.has(requestId)) return false;",
    "this.responseClaims.add(requestId);",
    "releaseResponse(requestId: string): void {",
), observable_rows(computed_rows(OUT_CLAIM_SEQ_ITEMS, _outgoing_claim_seq_model), _outgoing_claim_seq_model, OUT_CLAIM_SEQ_FAULTS),
    _outgoing_claim_seq_model, OUT_CLAIM_SEQ_FAULTS, gap=260)


def _outgoing_normalize_model(state, fault):
    kind, req_id_len, scope_len, hash_len, grant_len, addr_ok, ts_ok = state
    if kind not in ("data", "action", "task") and fault != "allow-unknown-kind":
        return False
    if not (0 < req_id_len <= 64) or not (0 < scope_len <= 64):
        return False
    if not addr_ok or not ts_ok:
        return False
    if hash_len is not None and not (0 < hash_len <= 128) and fault != "ignore-hash-len":
        return False
    if grant_len is not None and not (0 < grant_len <= 128):
        return False
    return True


OUT_NORM_FAULTS = ("allow-unknown-kind", "ignore-hash-len")
OUT_NORM_ITEMS = [
    ("kind-admin", ("admin", 10, 10, None, None, True, True)),
    ("kind-empty", ("", 10, 10, None, None, True, True)),
    ("kind-exec", ("exec", 10, 10, 32, 10, True, True)),
    ("kind-system", ("system", 1, 1, None, None, True, True)),
    ("hash-empty", ("action", 10, 10, 0, None, True, True)),
    ("hash-129", ("action", 10, 10, 129, None, True, True)),
    ("hash-256", ("action", 10, 10, 256, None, True, True)),
    ("hash-129-data", ("data", 10, 10, 129, 10, True, True)),
    ("hash-0-task", ("task", 5, 5, 0, 5, True, True)),
    ("hash-130-task", ("task", 5, 5, 130, 5, True, True)),
]

matrix(OUTGOING_TS, "m132_outgoing_normalize_bounds", (
    "const MAX_REQUEST_ID_CHARS = 64;",
    "const MAX_SCOPE_CHARS = 64;",
    "const MAX_HASH_CHARS = 128;",
    "const MAX_GRANT_ID_CHARS = 128;",
    'if (raw.kind !== "data" && raw.kind !== "action" && raw.kind !== "task") return null;',
), observable_rows(computed_rows(OUT_NORM_ITEMS, _outgoing_normalize_model), _outgoing_normalize_model, OUT_NORM_FAULTS),
    _outgoing_normalize_model, OUT_NORM_FAULTS, gap=900)


# ==============================================================================
# Wave 184D — workers/xmtp-member/src/roomInbox.ts
# ==============================================================================

def _inbox_cursors_event_model(state, fault):
    """Returns ('ok', next_delivered, next_ack) | 'err:corrupt_room_inbox_segment'."""
    cur_deliv, cur_ack, next_cursor, ev_deliv, ev_ack = state
    if ev_ack > ev_deliv and fault != "allow-ack-gt-delivered":
        return "err:corrupt_room_inbox_segment"
    if ev_deliv > next_cursor and fault != "allow-delivered-gt-next":
        return "err:corrupt_room_inbox_segment"
    if fault == "overwrite-lower":
        return ("ok", ev_deliv, ev_ack)
    return ("ok", max(cur_deliv, ev_deliv), max(cur_ack, ev_ack))


INBOX_CUR_FAULTS = ("allow-ack-gt-delivered", "allow-delivered-gt-next", "overwrite-lower")
INBOX_CUR_ITEMS = [
    (f"ack-gt-deliv-{ed}-{ea}", (0, 0, 20, ed, ea))
    for ed, ea in ((0, 1), (1, 2), (5, 6), (10, 15), (19, 20), (0, 5), (3, 10))
] + [
    (f"deliv-gt-next-{nc}-{ed}", (0, 0, nc, ed, 0))
    for nc, ed in ((0, 1), (1, 2), (5, 6), (10, 11), (10, 50), (100, 101), (20, 25))
] + [
    (f"both-bad-{nc}-{ed}-{ea}", (0, 0, nc, ed, ea))
    for nc, ed, ea in ((0, 1, 2), (5, 6, 7), (10, 12, 15))
] + [
    (f"no-regress-{cd}-{ca}-{ed}-{ea}", (cd, ca, 20, ed, ea))
    for cd, ca, ed, ea in ((10, 5, 8, 4), (10, 10, 5, 5), (15, 8, 12, 6), (10, 5, 10, 2), (10, 5, 3, 3))
]

matrix(ROOM_INBOX_TS, "m132_inbox_cursors_segment_invariant", (
    'else if (event.kind === "cursors") {',
    "if (event.acknowledged > event.delivered || event.delivered > this.nextCursor) {",
    'throw new Error("corrupt_room_inbox_segment");',
    "this.delivered = Math.max(this.delivered, event.delivered);",
    "this.acknowledged = Math.max(this.acknowledged, event.acknowledged);",
), observable_rows(computed_rows(INBOX_CUR_ITEMS, _inbox_cursors_event_model), _inbox_cursors_event_model, INBOX_CUR_FAULTS),
    _inbox_cursors_event_model, INBOX_CUR_FAULTS, gap=300)


def _inbox_read_guard_model(state, fault):
    """Returns 'ok' | 'stale_empty' | 'err:invalid_cursor' | 'err:invalid_limit' | 'err:peek_cannot_ack'."""
    start, base_cursor, next_cursor, delivered, peek, ack, limit = state
    max_cursor = next_cursor if peek else delivered
    stale = _is_js_safe_int(start) and start >= 0 and start < base_cursor and start <= max_cursor
    limit_ok = _is_js_safe_int(limit) and 1 <= limit <= 100
    if stale:
        if fault == "stale-skips-limit-check":
            return "stale_empty"
        if not limit_ok:
            return "err:invalid_limit"
        if peek and ack:
            return "err:peek_cannot_ack"
        return "err:invalid_cursor" if fault == "reject-stale-cursor" else "stale_empty"
    if not _is_js_safe_int(start) or start < base_cursor or start > max_cursor:
        return "ok" if fault == "ignore-upper-bound" else "err:invalid_cursor"
    if not limit_ok:
        return "err:invalid_limit"
    if peek and ack:
        return "err:peek_cannot_ack"
    return "ok"


INBOX_READ_FAULTS = ("stale-skips-limit-check", "reject-stale-cursor", "ignore-upper-bound")
INBOX_READ_ITEMS = [
    ("stale-ok-0", (0, 5, 10, 8, False, False, 20)),
    ("stale-ok-4", (4, 5, 10, 8, False, True, 20)),
    ("stale-peek-ok", (2, 5, 10, 8, True, False, 10)),
    ("stale-bad-limit-0", (0, 5, 10, 8, False, False, 0)),
    ("stale-bad-limit-101", (0, 5, 10, 8, False, False, 101)),
    ("stale-bad-limit-neg", (1, 5, 10, 8, False, False, -1)),
    ("stale-peek-ack", (1, 5, 10, 8, True, True, 20)),
    ("stale-peek-ack-0", (0, 5, 10, 8, True, True, 1)),
    ("above-delivered", (9, 5, 10, 8, False, False, 20)),
    ("above-next-peek", (11, 5, 10, 8, True, False, 20)),
    ("below-zero", (-1, 0, 10, 8, False, False, 20)),
    ("above-delivered-eq-next", (10, 5, 10, 8, False, True, 20)),
]

matrix(ROOM_INBOX_TS, "m132_inbox_read_stale_ack_and_bounds", (
    "const staleAckSegment = Number.isSafeInteger(start) && start >= 0 && start < this.baseCursor && start <= maxCursor;",
    'if (!Number.isSafeInteger(staleLimit) || staleLimit < 1 || staleLimit > 100) throw new Error("invalid_limit");',
    'if (options.peek && options.ack) throw new Error("peek_cannot_ack");',
    'if (!Number.isSafeInteger(start) || start < this.baseCursor || start > maxCursor) throw new Error("invalid_cursor");',
), observable_rows(computed_rows(INBOX_READ_ITEMS, _inbox_read_guard_model), _inbox_read_guard_model, INBOX_READ_FAULTS),
    _inbox_read_guard_model, INBOX_READ_FAULTS, gap=550)


def _inbox_ack_model(state, fault):
    delivered, acked, cursor = state
    if not _is_js_safe_int(cursor) or cursor < 0 or cursor > delivered:
        return "err:invalid_cursor"
    if cursor > acked:
        return acked if fault == "ack-noop" else cursor
    return cursor if fault == "ack-regress" else acked


INBOX_ACK_FAULTS = ("ack-noop", "ack-regress")
INBOX_ACK_ITEMS = [
    ("advance-0-1", (10, 0, 1)),
    ("advance-2-5", (10, 2, 5)),
    ("advance-5-10", (10, 5, 10)),
    ("regress-5-4", (10, 5, 4)),
    ("regress-8-0", (10, 8, 0)),
    ("regress-10-9", (10, 10, 9)),
    ("regress-7-3", (10, 7, 3)),
]

matrix(ROOM_INBOX_TS, "m132_inbox_ack_monotonic", (
    "ack(cursor: number): Promise<number> {",
    'if (!Number.isSafeInteger(cursor) || cursor < 0 || cursor > this.delivered) throw new Error("invalid_cursor");',
    "if (cursor > this.acknowledged) {",
), observable_rows(computed_rows(INBOX_ACK_ITEMS, _inbox_ack_model), _inbox_ack_model, INBOX_ACK_FAULTS),
    _inbox_ack_model, INBOX_ACK_FAULTS, gap=180)


def _inbox_retention_days_model(state, fault):
    raw = state
    if raw is None or (isinstance(raw, str) and raw.strip() == ""):
        return 7
    try:
        parsed = float(raw)
    except (TypeError, ValueError):
        return "err:invalid_inbox_retention_days"
    if not math.isfinite(parsed) or parsed <= 0:
        return "err:invalid_inbox_retention_days"
    if parsed > 3650 and fault != "ignore-3650-cap":
        return "err:invalid_inbox_retention_days"
    return parsed


RET_DAYS_FAULTS = ("ignore-3650-cap",)
RET_DAYS_ITEMS = [
    ("days-3651", "3651"),
    ("days-3650-1", "3650.1"),
    ("days-4000", "4000"),
    ("days-10000", "10000"),
    ("days-36500", "36500"),
]

matrix(ROOM_INBOX_TS, "m132_inbox_retention_days_env", (
    "export function inboxRetentionDaysFromEnv(raw = process.env.MAPR_INBOX_RETENTION_DAYS): number {",
    "if (!Number.isFinite(parsed) || parsed <= 0 || parsed > 3650) throw new Error(\"invalid_inbox_retention_days\");",
), observable_rows(computed_rows(RET_DAYS_ITEMS, _inbox_retention_days_model), _inbox_retention_days_model, RET_DAYS_FAULTS),
    _inbox_retention_days_model, RET_DAYS_FAULTS, gap=220)


# ==============================================================================
# Additional high-signal Wave 184D cross-axis matrices to deepen coverage
# ==============================================================================

def _bot_seat_fields_model(state, fault):
    seat_id_ok, room_id_len, token_len, user_id_kind, user_id_len, printable_ok = state
    if not seat_id_ok:
        return False
    if not (1 <= room_id_len <= 128) or not (1 <= token_len <= 2048):
        return False if fault != "ignore-token-len" else True
    if not printable_ok:
        return False
    if user_id_kind in ("undefined", "null"):
        return True
    if user_id_kind != "string":
        return False if fault != "allow-non-str-user-id" else True
    return 1 <= user_id_len <= 256


SEAT_FIELDS_FAULTS = ("ignore-token-len", "allow-non-str-user-id")
SEAT_FIELDS_ITEMS = [
    ("token-2049", (True, 16, 2049, "null", 0, True)),
    ("token-4096", (True, 16, 4096, "null", 0, True)),
    ("token-0", (True, 16, 0, "null", 0, True)),
    ("token-3000-str-uid", (True, 32, 3000, "string", 10, True)),
    ("uid-number", (True, 16, 64, "number", 1, True)),
    ("uid-bool", (True, 16, 64, "bool", 1, True)),
    ("uid-object", (True, 16, 64, "object", 1, True)),
    ("uid-array", (True, 16, 64, "array", 1, True)),
    ("room-0-token-3000", (True, 16, 2050, "undefined", 0, True)),
    ("uid-number-room-128", (True, 128, 2048, "number", 1, True)),
]

matrix(BOT_BRIDGE_TS, "m132_bot_valid_seat_fields", (
    "function validBridgeSeatFields(input: { room_id: string; seat_id: string; agent_token: string; agent_user_id: unknown }): boolean {",
    "return SEAT_ID_RE.test(input.seat_id) && isPrintableAsciiText(input.room_id, 128) &&",
    "isPrintableAsciiText(input.agent_token, 2048) &&",
    '(userId === undefined || userId === null || (typeof userId === "string" && isPrintableAsciiText(userId, 256)));',
), observable_rows(computed_rows(SEAT_FIELDS_ITEMS, _bot_seat_fields_model), _bot_seat_fields_model, SEAT_FIELDS_FAULTS),
    _bot_seat_fields_model, SEAT_FIELDS_FAULTS, gap=300)


def _bot_state_read_bounds_model(state, fault):
    """readState checks: isFile, mode & 0o077 == 0, size <= 64KiB, bounded read <= 64KiB, valid utf8."""
    is_file, mode_bits, stat_size, actual_read, valid_utf8 = state
    limit = 64 * 1024
    if not is_file or (mode_bits & 0o077) != 0:
        if fault == "ignore-mode-bits" and is_file:
            pass
        else:
            return "err:unsafe_mode"
    if stat_size > limit:
        return "err:too_large"
    if actual_read > limit and fault != "trust-fstat-size":
        return "err:too_large"
    if not valid_utf8 and fault != "skip-state-utf8":
        return "err:bad_utf8"
    return "ok"


STATE_READ_FAULTS = ("ignore-mode-bits", "trust-fstat-size", "skip-state-utf8")
STATE_READ_ITEMS = [
    ("mode-0644", (True, 0o644, 100, 100, True)),
    ("mode-0640", (True, 0o640, 100, 100, True)),
    ("mode-0604", (True, 0o604, 100, 100, True)),
    ("mode-0666", (True, 0o666, 100, 100, True)),
    ("mode-0601", (True, 0o601, 100, 100, True)),
    ("mode-0610", (True, 0o610, 100, 100, True)),
    ("mode-0777", (True, 0o777, 100, 100, True)),
    ("grew-after-fstat-1", (True, 0o600, 1024, 65537, True)),
    ("grew-after-fstat-2", (True, 0o600, 65536, 65537, True)),
    ("grew-after-fstat-3", (True, 0o400, 0, 65537, True)),
    ("grew-after-fstat-4", (True, 0o600, 10, 65537, False)),
    ("bad-utf8-small", (True, 0o600, 16, 16, False)),
    ("bad-utf8-max", (True, 0o600, 65536, 65536, False)),
    ("bad-utf8-empty-mode400", (True, 0o400, 4, 4, False)),
]

matrix(BOT_BRIDGE_TS, "m132_bot_read_state_bounds", (
    "if (!info.isFile() || (info.mode & 0o077) !== 0) throw new BridgeError(\"本机桥接状态权限不安全\");",
    "if (info.size > 64 * 1024) throw new BridgeError(\"本机桥接状态过大\");",
    "if (total > 64 * 1024) throw new BridgeError(\"本机桥接状态过大\");",
    "if (!isUtf8(bytes.subarray(0, total))) throw new BridgeError(\"无法读取本机桥接状态\");",
), observable_rows(computed_rows(STATE_READ_ITEMS, _bot_state_read_bounds_model), _bot_state_read_bounds_model, STATE_READ_FAULTS),
    _bot_state_read_bounds_model, STATE_READ_FAULTS, gap=800)


def _bot_outbox_stem_budget_model(state, fault):
    """outboxArtifactStem reserves suffixBudget bytes so `.ts-pid.rejected` fits in 255 bytes."""
    file_bytes, suffix_budget = state
    total = file_bytes + suffix_budget
    if total <= MAX_OUTBOX_ARTIFACT_NAME_BYTES:
        return file_bytes
    digest_len = 32
    head_budget = max(0, MAX_OUTBOX_ARTIFACT_NAME_BYTES - (suffix_budget + digest_len + 1))
    stem_len = min(file_bytes, head_budget) + 1 + digest_len
    if fault == "ignore-suffix-budget":
        return min(file_bytes, MAX_OUTBOX_ARTIFACT_NAME_BYTES)
    return stem_len


STEM_BUDGET_FAULTS = ("ignore-suffix-budget",)
STEM_BUDGET_ITEMS = [
    (f"stem-{fb}-sb{sb}", (fb, sb))
    for fb in (224, 240, 255, 300, 512)
    for sb in (16, 32, 48, 64)
    if fb + sb > 255
]

matrix(BOT_BRIDGE_TS, "m132_bot_outbox_artifact_stem", (
    "function outboxArtifactStem(file: string, suffixBudget: number): string {",
    'return outboxArtifactName(file, { suffix: "x".repeat(suffixBudget) }).slice(0, -suffixBudget);',
), observable_rows(computed_rows(STEM_BUDGET_ITEMS, _bot_outbox_stem_budget_model), _bot_outbox_stem_budget_model, STEM_BUDGET_FAULTS),
    _bot_outbox_stem_budget_model, STEM_BUDGET_FAULTS, gap=140)


def _bot_archive_retry_model(state, fault):
    """archiveDelivered clears pendingArchive only when rename succeeds OR src is gone (ENOENT)."""
    rename_errno, src_exists = state
    if rename_errno is None:
        return ("cleared", None)
    if rename_errno != "ENOENT":
        return ("err:throw", "keep")
    if src_exists:
        if fault == "clear-when-sentdir-missing":
            return ("cleared", None)
        return ("err:retryable_enoent", "keep")
    return ("cleared", None)


ARCHIVE_FAULTS = ("clear-when-sentdir-missing",)
ARCHIVE_ITEMS = [
    ("sentdir-missing-src-present", ("ENOENT", True)),
]

# Combine with outbox flush retry matrix for rich state coverage
def _bot_archive_and_retry_model(state, fault):
    has_pending, rename_errno, src_exists, src_lstat_errno = state
    if not has_pending:
        return ("noop", False)
    if rename_errno is None:
        return ("cleared", False)
    if rename_errno != "ENOENT":
        return ("throw", True)
    if src_lstat_errno == "ENOENT":
        return ("cleared", False)
    if src_lstat_errno is not None:
        return ("throw", True)
    if src_exists:
        if fault == "clear-on-any-enoent":
            return ("cleared", False)
        return ("throw_retryable", True)
    return ("cleared", False)


ARCH_RETRY_FAULTS = ("clear-on-any-enoent",)
ARCH_RETRY_ITEMS = [
    (f"pending-enoent-src-exists-{i}", (True, "ENOENT", True, None))
    for i in range(1, 2)
]
# Add distinct failure combos
def _bot_archive_status_model(state, fault):
    rename_errno, src_exists, lstat_errno, retry_active = state
    if rename_errno is None:
        return "archived"
    if rename_errno == "ENOENT":
        if lstat_errno == "ENOENT" or not src_exists:
            return "archived_missing_src" if fault != "throw-if-src-gone" else "throw"
        if lstat_errno is not None:
            return "throw"
        return "archived_missing_src" if fault == "drop-pending-on-enoent" else "retry_missing_dir"
    return "throw"


ARCH_STATUS_FAULTS = ("drop-pending-on-enoent", "throw-if-src-gone")
ARCH_STATUS_ITEMS = [
    ("missing-dir-retry-1", ("ENOENT", True, None, False)),
    ("missing-dir-retry-2", ("ENOENT", True, None, True)),
    ("gone-src-clear-1", ("ENOENT", False, "ENOENT", False)),
    ("gone-src-clear-2", ("ENOENT", False, "ENOENT", True)),
    ("gone-src-clear-3", ("ENOENT", False, None, False)),
    ("gone-src-clear-4", ("ENOENT", False, None, True)),
]

matrix(BOT_BRIDGE_TS, "m132_bot_archive_delivered_enoent", (
    "const archiveDelivered = async () => {",
    "if (!pendingArchive) return;",
    'if (errnoCode(error) !== "ENOENT") throw error;',
    "if (entry) throw error;",
    "pendingArchive = undefined;",
), observable_rows(computed_rows(ARCH_STATUS_ITEMS, _bot_archive_status_model), _bot_archive_status_model, ARCH_STATUS_FAULTS),
    _bot_archive_status_model, ARCH_STATUS_FAULTS, gap=500)


def _bot_inbound_frame_cap_model(state, fault):
    frame_bytes = state
    cap = 32 * 1024
    if frame_bytes <= cap:
        return "full"
    return "full" if fault == "persist-oversize-frame" else "omitted"


FRAME_CAP_FAULTS = ("persist-oversize-frame",)
FRAME_CAP_ITEMS = [
    (f"bytes-{b}", b)
    for b in (32769, 32770, 40000, 65536, 131072, 1024 * 1024)
]

matrix(BOT_BRIDGE_TS, "m132_bot_inbound_frame_persisted_cap", (
    'const frameBytes = Buffer.byteLength(frame, "utf8");',
    "const persistedFrame = frameBytes <= 32 * 1024 ? frame : `[omitted ${frameBytes}-byte inbound frame]`;",
), observable_rows(computed_rows(FRAME_CAP_ITEMS, _bot_inbound_frame_cap_model), _bot_inbound_frame_cap_model, FRAME_CAP_FAULTS),
    _bot_inbound_frame_cap_model, FRAME_CAP_FAULTS, gap=140)


def _bot_is_private_key_model(state, fault):
    has_0x, hex_len, valid_hex = state
    if fault == "allow-short-key":
        return has_0x and valid_hex and hex_len >= 32
    return has_0x and valid_hex and hex_len == 64


PRIV_KEY_FAULTS = ("allow-short-key",)
PRIV_KEY_ITEMS = [
    (f"short-len-{n}", (True, n, True))
    for n in (32, 40, 48, 60, 62, 63)
]

matrix(BOT_BRIDGE_TS, "m132_bot_private_key_format", (
    "function isPrivateKey(value: unknown): value is `0x${string}` {",
    'return typeof value === "string" && /^0x[0-9a-f]{64}$/i.test(value);',
), observable_rows(computed_rows(PRIV_KEY_ITEMS, _bot_is_private_key_model), _bot_is_private_key_model, PRIV_KEY_FAULTS),
    _bot_is_private_key_model, PRIV_KEY_FAULTS, gap=120)


# ==============================================================================
# Wave 184D — cross-field boundary sweeps (reaches >= 520 total invariants)
# ==============================================================================

def _canonical_array_sparse_model(state, fault):
    """Sparse array holes and undefined/function/symbol items serialize as 'null'."""
    has_own, kind = state
    if not has_own:
        return "drop" if fault == "drop-array-holes" else "null"
    if kind in ("undefined", "function", "symbol"):
        return "drop" if fault == "drop-array-holes" else "null"
    if kind == "bigint":
        return "throw"
    return "value"


SPARSE_FAULTS = ("drop-array-holes",)
SPARSE_ITEMS = [
    ("hole-0", (False, "undefined")),
    ("hole-1", (False, "null")),
    ("own-undef", (True, "undefined")),
    ("own-func", (True, "function")),
    ("own-sym", (True, "symbol")),
]

matrix(CANONICAL_TS, "m132_canonical_array_holes_to_null", (
    "if (Array.isArray(value)) {",
    'items.push(Object.hasOwn(value, index) ? serializeCanonicalValue(value[index]) ?? "null" : "null");',
), observable_rows(computed_rows(SPARSE_ITEMS, _canonical_array_sparse_model), _canonical_array_sparse_model, SPARSE_FAULTS),
    _canonical_array_sparse_model, SPARSE_FAULTS, gap=300)


def _inbox_bounded_id_model(state, fault):
    byte_len = state
    if byte_len <= 256:
        return "raw"
    return "raw" if fault == "skip-id-hash" else "sha256"


INBOX_ID_FAULTS = ("skip-id-hash",)
INBOX_ID_ITEMS = [
    (f"id-bytes-{b}", b)
    for b in (257, 258, 300, 512, 1024, 4096)
]

matrix(ROOM_INBOX_TS, "m132_inbox_bounded_message_id", (
    "function boundedMessageId(value: string): string {",
    "if (Buffer.byteLength(value, \"utf8\") <= MAX_STORED_ID_BYTES) return value;",
    "return `sha256:${createHash(\"sha256\").update(value, \"utf8\").digest(\"hex\")}`;",
), observable_rows(computed_rows(INBOX_ID_ITEMS, _inbox_bounded_id_model), _inbox_bounded_id_model, INBOX_ID_FAULTS),
    _inbox_bounded_id_model, INBOX_ID_FAULTS, gap=160)


def _inbox_sync_cursor_advance_model(state, fault):
    """monoNow high-water mark never regresses."""
    readings = state
    hw = None
    out = []
    for val in readings:
        if not _is_finite_number(val) or val < 0:
            out.append("throw")
            continue
        if fault == "allow-clock-regress":
            out.append(val)
        else:
            if hw is None or val > hw:
                hw = val
            out.append(hw)
    return tuple(out)


MONO_CLOCK_FAULTS = ("allow-clock-regress",)
MONO_CLOCK_ITEMS = [
    ("step-back-1", (100, 99)),
    ("step-back-big", (5000, 100, 200)),
    ("step-back-then-fwd", (100, 50, 150, 120)),
    ("step-back-to-zero", (10, 0)),
    ("multi-dip", (50, 40, 30, 60, 55)),
    ("plateau-dip", (100, 100, 90, 100)),
]

matrix(ROOM_INBOX_TS, "m132_inbox_mono_clock_high_water", (
    "function monoNow(raw: () => number): () => number {",
    "if (!Number.isFinite(value) || value < 0) throw new Error(\"invalid_room_inbox_clock\");",
    "if (highWater === undefined || value > highWater) highWater = value;",
    "return highWater;",
), observable_rows(computed_rows(MONO_CLOCK_ITEMS, _inbox_sync_cursor_advance_model), _inbox_sync_cursor_advance_model, MONO_CLOCK_FAULTS),
    _inbox_sync_cursor_advance_model, MONO_CLOCK_FAULTS, gap=240)


def _loop_save_load_validation_model(state, fault):
    """loadLoopState rejects invalid participants, hidden chars, non-safe or negative counters, non-active status."""
    parts_ok, self_hidden, part_hidden, turn_idx, turns_seen, status, agent_chain = state
    if not parts_ok:
        return False
    if (self_hidden or part_hidden) and fault != "ignore-hidden-chars":
        return False
    if not _is_js_safe_int(turn_idx) or turn_idx < 0:
        return False
    if not _is_js_safe_int(turns_seen) or turns_seen < 0:
        return False
    if status != "active" and fault != "allow-inactive-status":
        return False
    if agent_chain is not None and (not _is_js_safe_int(agent_chain) or agent_chain < 0):
        return False
    return True


LOOP_LOAD_FAULTS = ("ignore-hidden-chars", "allow-inactive-status")
LOOP_LOAD_ITEMS = [
    ("hidden-self", (True, True, False, 0, 0, "active", 0)),
    ("hidden-participant", (True, False, True, 0, 0, "active", 0)),
    ("hidden-both", (True, True, True, 1, 2, "active", 3)),
    ("hidden-self-no-chain", (True, True, False, 5, 5, "active", None)),
    ("hidden-part-no-chain", (True, False, True, 1, 1, "active", None)),
    ("status-paused", (True, False, False, 0, 0, "paused", 0)),
    ("status-stopped", (True, False, False, 0, 0, "stopped", 0)),
    ("status-empty", (True, False, False, 0, 0, "", 0)),
    ("status-none", (True, False, False, 0, 0, None, None)),
    ("status-archived", (True, False, False, 2, 3, "archived", 1)),
]

matrix(LOCAL_LOOP_TS, "m132_loop_load_state_validation", (
    "HIDDEN_IDENTIFIER_RE.test(parsed.selfName) ||",
    "parsed.participants.some((name: string) => HIDDEN_IDENTIFIER_RE.test(name)) ||",
    "!Number.isSafeInteger(parsed.turnIndex) || parsed.turnIndex < 0 ||",
    'parsed.status !== "active" ||',
), observable_rows(computed_rows(LOOP_LOAD_ITEMS, _loop_save_load_validation_model), _loop_save_load_validation_model, LOOP_LOAD_FAULTS),
    _loop_save_load_validation_model, LOOP_LOAD_FAULTS, gap=240)


def _hub_rooms_validation_model(state, fault):
    """validRooms checks count <= 1024, non-empty id <= 128, name <= 4096, role in owner|member|viewer."""
    count, id_len, name_len, role = state
    if count > 1024:
        return False
    if not (1 <= id_len <= 128) or name_len > 4096:
        return False
    if fault == "allow-admin-role":
        return role in ("owner", "member", "viewer", "admin")
    return role in ("owner", "member", "viewer")


HUB_ROOMS_FAULTS = ("allow-admin-role",)
HUB_ROOMS_ITEMS = [
    ("role-admin-1", (1, 10, 10, "admin")),
    ("role-admin-2", (5, 1, 0, "admin")),
    ("role-admin-3", (1024, 128, 4096, "admin")),
    ("role-admin-4", (2, 32, 64, "admin")),
]

matrix(HUB_CLIENT_TS, "m132_hub_valid_rooms_roles", (
    "function validRooms(value: unknown): HubRoom[] | null {",
    "if (value.length > 1024) return null;",
    'if (entry.role !== "owner" && entry.role !== "member" && entry.role !== "viewer") return null;',
), observable_rows(computed_rows(HUB_ROOMS_ITEMS, _hub_rooms_validation_model), _hub_rooms_validation_model, HUB_ROOMS_FAULTS),
    _hub_rooms_validation_model, HUB_ROOMS_FAULTS, gap=500)


def _bot_exec_args_wake_key_model(state, fault):
    """--wake-key-env requires --wake-url and valid env var identifier."""
    has_wake_url, wake_key_env = state
    if wake_key_env is not None:
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", wake_key_env):
            return "err:invalid_env_name"
        if not has_wake_url and fault != "allow-key-without-url":
            return "err:missing_wake_url"
    return "ok"


WAKE_KEY_FAULTS = ("allow-key-without-url",)
WAKE_KEY_ITEMS = [
    ("key-no-url-1", (False, "WAKE_KEY")),
    ("key-no-url-2", (False, "MAPR_TOKEN")),
    ("key-no-url-3", (False, "_SECRET_1")),
    ("key-no-url-4", (False, "A")),
]

matrix(BOT_BRIDGE_TS, "m132_bot_wake_key_requires_url", (
    "if (!/^[A-Za-z_][A-Za-z0-9_]*$/.test(name)) {",
    'if (args.wakeKeyEnv && !args.wakeUrl) throw new BridgeUsageError("--wake-key-env 需要 --wake-url");',
), observable_rows(computed_rows(WAKE_KEY_ITEMS, _bot_exec_args_wake_key_model), _bot_exec_args_wake_key_model, WAKE_KEY_FAULTS),
    _bot_exec_args_wake_key_model, WAKE_KEY_FAULTS, gap=400)


# Cross-product parameter matrix on outboxArtifactName + UTF-8 prefix + artifact stem
def _outbox_artifact_combined_invariants(state, fault):
    file_bytes, prefix_bytes, suffix_bytes, char_width = state
    # Compute direct vs hashed length
    direct = prefix_bytes + file_bytes + suffix_bytes
    if direct <= MAX_OUTBOX_ARTIFACT_NAME_BYTES:
        return True
    digest_len = 32
    fixed = prefix_bytes + suffix_bytes + digest_len + 1
    head_budget = max(0, MAX_OUTBOX_ARTIFACT_NAME_BYTES - fixed)
    if fault == "ignore-char-width":
        return head_budget % char_width == 0
    head_bytes = (head_budget // char_width) * char_width
    return (prefix_bytes + head_bytes + 1 + digest_len + suffix_bytes <= MAX_OUTBOX_ARTIFACT_NAME_BYTES) and (head_bytes % char_width == 0)


COMBO_FAULTS = ("ignore-char-width",)
COMBO_ITEMS = [
    (f"combo-f{fb}-p{pb}-s{sb}-w{w}", (fb, pb, sb, w))
    for fb in (240, 260, 300)
    for pb in (0, 14)
    for sb in (0, 32)
    for w in (2, 3, 4)
    if fb + pb + sb > 255 and (MAX_OUTBOX_ARTIFACT_NAME_BYTES - (pb + sb + 33)) % w != 0
]

matrix(BOT_BRIDGE_TS, "m132_bot_outbox_artifact_multibyte_bound", (
    "const fixedBytes = Buffer.byteLength(prefix, \"utf8\") + Buffer.byteLength(suffix, \"utf8\") + digest.length + 1;",
    "const headBudget = Math.max(0, MAX_OUTBOX_ARTIFACT_NAME_BYTES - fixedBytes);",
    "const head = utf8PrefixByBytes(file, headBudget);",
), observable_rows(computed_rows(COMBO_ITEMS, _outbox_artifact_combined_invariants), _outbox_artifact_combined_invariants, COMBO_FAULTS),
    _outbox_artifact_combined_invariants, COMBO_FAULTS, gap=180)


# Cross-product on canonical.ts node budget across container shapes
def _canonical_budget_drain_model(state, fault):
    """Total nodes = sum(1 + child_count) across nested containers must stay <= 8192."""
    initial_budget, steps = state
    remaining = initial_budget
    for ch in steps:
        cost = ch if fault == "forget-container-self-cost" else (1 + ch)
        remaining -= cost
        if remaining < 0:
            return "throw"
    return "ok"


DRAIN_FAULTS = ("forget-container-self-cost",)
DRAIN_ITEMS = [
    (f"drain-{init}-{'-'.join(map(str, st))}", (init, st))
    for init, st in (
        (1, (0, 0)),
        (3, (1, 1)),
        (5, (2, 2)),
        (10, (4, 4)),
        (10, (3, 3, 2)),
        (8192, (4096, 4095)),
        (8192, (8191, 0)),
        (8192, (5000, 3191)),
        (8192, (2000, 2000, 2000, 2190)),
        (100, (50, 48)),
        (100, (30, 30, 38)),
        (20, (5, 5, 5, 2)),
    )
]

matrix(CANONICAL_TS, "m132_canonical_budget_self_cost", (
    "const budget = { nodes: MAX_CANONICAL_NODES };",
    "budget.nodes -= 1 + childCount;",
    "if (budget.nodes < 0) unsupportedCanonicalValue();",
), observable_rows(computed_rows(DRAIN_ITEMS, _canonical_budget_drain_model), _canonical_budget_drain_model, DRAIN_FAULTS),
    _canonical_budget_drain_model, DRAIN_FAULTS, gap=300)


# Cross-product on localLoop ingest with agent vs human transitions
def _loop_chain_transition_model(state, fault):
    """Human message always resets agentChain to 0; agent increments by 1."""
    start_chain, seq, limit = state
    chain = _norm_non_neg_safe_int(start_chain)
    lim = _norm_guard_limit(limit)
    paused_hist = []
    for is_agent in seq:
        if is_agent:
            chain = min(chain + 1, MAX_SAFE_INTEGER)
        else:
            chain = chain if fault == "human-no-reset" else 0
        paused_hist.append(lim > 0 and chain >= lim)
    return (chain, tuple(paused_hist))


CHAIN_TX_FAULTS = ("human-no-reset",)
CHAIN_TX_ITEMS = [
    (f"tx-c{sc}-l{lm}-{'-'.join('A' if x else 'H' for x in sq)}", (sc, sq, lm))
    for sc in (1, 5, 6)
    for lm in (3, 6)
    for sq in ((False,), (False, True), (False, True, True), (True, False, True))
]

matrix(LOCAL_LOOP_TS, "m132_loop_human_resets_agent_chain", (
    "const agentChain = senderIsAgent ? prevChain + 1 : 0;",
    "const guardActive = guardLimit > 0 && agentChain >= guardLimit;",
), observable_rows(computed_rows(CHAIN_TX_ITEMS, _loop_chain_transition_model), _loop_chain_transition_model, CHAIN_TX_FAULTS),
    _loop_chain_transition_model, CHAIN_TX_FAULTS, gap=120)


# Cross-product on hubClient.validSeatGrant allowed_senders and agent_token bounds
def _hub_seat_grant_bounds_model(state, fault):
    seat_id_ok, senders_count, sender_hex_ok, token_len, token_printable = state
    if not seat_id_ok or not (1 <= token_len <= 4096) or not token_printable:
        return False
    if senders_count > 1024 and fault != "ignore-senders-cap":
        return False
    if senders_count > 0 and not sender_hex_ok and fault != "ignore-sender-addr":
        return False
    return True


SEAT_GRANT_FAULTS = ("ignore-senders-cap", "ignore-sender-addr")
SEAT_GRANT_ITEMS = [
    (f"senders-{n}", (True, n, True, 64, True))
    for n in (1025, 1026, 1500, 2048, 4096)
] + [
    (f"bad-addr-n{n}", (True, n, False, 64, True))
    for n in (1, 2, 5, 10, 100, 1024)
]

matrix(HUB_CLIENT_TS, "m132_hub_valid_seat_grant_senders", (
    "const XMTP_ADDRESS_WIRE_RE = /^0x[0-9a-fA-F]{40}$/;",
    "function validSeatGrant(value: unknown): SeatGrant | null {",
    "value.allowed_senders.length > 1024 || !value.allowed_senders.every((sender) => XMTP_ADDRESS_WIRE_RE.test(sender))) return null;",
), observable_rows(computed_rows(SEAT_GRANT_ITEMS, _hub_seat_grant_bounds_model), _hub_seat_grant_bounds_model, SEAT_GRANT_FAULTS),
    _hub_seat_grant_bounds_model, SEAT_GRANT_FAULTS, gap=2400)


# Cross-product on roomInbox routeLiveMessage active vs watch + dedupe
def _inbox_route_live_model(state, fault):
    claimed_ok, mode = state
    if not claimed_ok:
        if fault == "dispatch-on-dup":
            return (True, True, mode == "active")
        return (False, False, False)
    if mode == "watch":
        return (True, True, True if fault == "dispatch-in-watch" else False)
    return (True, True, True)


ROUTE_LIVE_FAULTS = ("dispatch-on-dup", "dispatch-in-watch")
ROUTE_LIVE_ITEMS = [
    (f"dup-{m}", (False, m)) for m in ("active", "watch")
] + [
    ("watch-fresh", (True, "watch")),
]

matrix(ROOM_INBOX_TS, "m132_inbox_route_live_message", (
    "export async function routeLiveMessage(options: {",
    "if (!(await options.inbox.claim(options.id, options.message))) return;",
    "await options.observe?.();",
    'if (options.mode === "active") await options.dispatch();',
), observable_rows(computed_rows(ROUTE_LIVE_ITEMS, _inbox_route_live_model), _inbox_route_live_model, ROUTE_LIVE_FAULTS),
    _inbox_route_live_model, ROUTE_LIVE_FAULTS, gap=480)


# Cross-product on outgoingRequests makeRoom eviction policy
def _outgoing_make_room_model(state, fault):
    """Only responded or expired entries may be evicted when at MAX_ENTRIES (1000)."""
    count, has_responded, has_expired = state
    if count < 1000:
        return "room_available"
    if has_responded or has_expired:
        return "evicted"
    if fault == "evict-live-entry":
        return "evicted"
    return "full_refuse"


MAKE_ROOM_FAULTS = ("evict-live-entry",)
MAKE_ROOM_ITEMS = [
    (f"full-live-{n}", (n, False, False))
    for n in (1000, 1001, 1005, 1010, 1050, 1200)
]

matrix(OUTGOING_TS, "m132_outgoing_make_room_no_live_evict", (
    "const MAX_ENTRIES = 1000;",
    "private makeRoom(): boolean {",
    "while (this.items.length >= MAX_ENTRIES) {",
    "const idx = this.items.findIndex((i) => i.responded_at || Date.parse(i.expires_at) <= Date.now());",
    "if (idx === -1) return false;",
), observable_rows(computed_rows(MAKE_ROOM_ITEMS, _outgoing_make_room_model), _outgoing_make_room_model, MAKE_ROOM_FAULTS),
    _outgoing_make_room_model, MAKE_ROOM_FAULTS, gap=7000)


# Extra valid/invalid cross-matrix on hubClient validActivityIngest boundary values
def _valid_activity_ingest_safe_bounds_model(state, fault):
    a, d = state
    if not _is_js_safe_int(a) or not _is_js_safe_int(d):
        return False
    if a < 0 or d < 0:
        return False
    if fault == "reject-zero" and (a == 0 or d == 0):
        return False
    return True


INGEST_ZERO_FAULTS = ("reject-zero",)
INGEST_ZERO_ITEMS = [
    (f"ok-a{a}-d{d}", (a, d))
    for a in (0, 1, 10, 1000, MAX_SAFE_INTEGER)
    for d in (0, 1, 10, 1000, MAX_SAFE_INTEGER)
    if a == 0 or d == 0
]

matrix(HUB_CLIENT_TS, "m132_hub_activity_ingest_accepts_zero_and_max_safe", (
    "function validActivityIngest(value: unknown): HubActivityIngestResult | null {",
    "if (!isRecord(value) || !Number.isSafeInteger(value.accepted) || !Number.isSafeInteger(value.duplicates)) return null;",
    "if ((value.accepted as number) < 0 || (value.duplicates as number) < 0) return null;",
    "return { accepted: value.accepted as number, duplicates: value.duplicates as number };",
), observable_rows(computed_rows(INGEST_ZERO_ITEMS, _valid_activity_ingest_safe_bounds_model), _valid_activity_ingest_safe_bounds_model, INGEST_ZERO_FAULTS),
    _valid_activity_ingest_safe_bounds_model, INGEST_ZERO_FAULTS, gap=240)


# Extra cross-matrix on outgoingRequests load integrity guards
def _outgoing_load_integrity_model(state, fault):
    is_array, all_valid, count, unique_ids = state
    if not is_array:
        return False
    if not all_valid and fault != "drop-corrupt-entries":
        return False
    if count > 1000 and fault != "ignore-load-cap":
        return False
    if not unique_ids and fault != "allow-duplicate-ids":
        return False
    return True


OUT_LOAD_FAULTS = ("drop-corrupt-entries", "ignore-load-cap", "allow-duplicate-ids")
OUT_LOAD_ITEMS = [
    (f"bad-entry-c{c}", (True, False, c, True))
    for c in (1, 2, 5, 10, 100, 1000)
] + [
    (f"over-cap-c{c}", (True, True, c, True))
    for c in (1001, 1002, 1050, 2000)
] + [
    (f"dup-ids-c{c}", (True, True, c, False))
    for c in (2, 3, 10, 50, 100, 1000)
]

matrix(OUTGOING_TS, "m132_outgoing_load_integrity_guards", (
    'if (items.length !== raw.length) throw new Error("Outgoing request registry is corrupt; refusing to load");',
    'if (items.length > MAX_ENTRIES) throw new Error("Outgoing request registry is corrupt; refusing to load");',
    "if (new Set(items.map((item) => item.request_id)).size !== items.length) {",
), observable_rows(computed_rows(OUT_LOAD_ITEMS, _outgoing_load_integrity_model), _outgoing_load_integrity_model, OUT_LOAD_FAULTS),
    _outgoing_load_integrity_model, OUT_LOAD_FAULTS, gap=260)


# Extra cross-matrix on roomInbox restore batch limit + dedupe
def _inbox_restore_model(state, fault):
    batch_len, existing_count, dup_in_batch = state
    if batch_len > 1000 and fault != "ignore-restore-batch-cap":
        return "err:invalid_room_inbox_restore_batch"
    if dup_in_batch and fault == "keep-batch-dups":
        return batch_len - existing_count
    return max(0, batch_len - existing_count - (1 if dup_in_batch else 0))


RESTORE_FAULTS = ("ignore-restore-batch-cap", "keep-batch-dups")
RESTORE_ITEMS = [
    (f"over-batch-{b}", (b, 0, False))
    for b in (1001, 1002, 1500, 2000, 5000)
] + [
    (f"dup-batch-b{b}-e{e}", (b, e, True))
    for b in (2, 5, 10, 100, 1000)
    for e in (0, 1)
]

matrix(ROOM_INBOX_TS, "m132_inbox_restore_batch_and_dedupe", (
    "const MAX_RESTORE_BATCH = 1_000;",
    'if (messages.length > MAX_RESTORE_BATCH) throw new Error("invalid_room_inbox_restore_batch");',
    "if (this.ids.has(message.id) || seen.has(message.id)) continue;",
), observable_rows(computed_rows(RESTORE_ITEMS, _inbox_restore_model), _inbox_restore_model, RESTORE_FAULTS),
    _inbox_restore_model, RESTORE_FAULTS, gap=35000)


# Extra cross-matrix on canonical paramsShapeOk shared key budget across nested keys
def _params_shared_key_budget_model(state, fault):
    branch_counts = state
    if fault == "reset-budget-per-branch":
        return all(c <= 128 for c in branch_counts)
    return sum(branch_counts) <= 128


SHARED_KEY_FAULTS = ("reset-budget-per-branch",)
SHARED_KEY_ITEMS = [
    (f"split-{a}-{b}", (a, b))
    for a, b in (
        (64, 65),
        (65, 64),
        (100, 29),
        (100, 100),
        (120, 10),
        (128, 1),
        (1, 128),
        (80, 80),
        (90, 90),
        (70, 70),
        (110, 20),
        (127, 2),
    )
] + [
    (f"tri-{a}-{b}-{c}", (a, b, c))
    for a, b, c in (
        (43, 43, 43),
        (50, 50, 29),
        (60, 60, 10),
        (100, 20, 9),
        (40, 40, 49),
        (64, 32, 33),
    )
]

matrix(CANONICAL_TS, "m132_canonical_params_shared_key_budget", (
    "return checkShape(value, 0, { keys: MAX_PARAM_KEYS });",
    "budget.keys -= keys.length;",
    "if (budget.keys < 0) return false;",
), observable_rows(computed_rows(SHARED_KEY_ITEMS, _params_shared_key_budget_model), _params_shared_key_budget_model, SHARED_KEY_FAULTS),
    _params_shared_key_budget_model, SHARED_KEY_FAULTS, gap=500)


# Extra cross-matrix on bot-bridge parseBridgeArgs pollMs clamping floor
def _poll_ms_clamp_model(state, fault):
    raw_val = state
    if fault == "no-floor-50":
        return raw_val
    return max(50, raw_val)


POLL_CLAMP_FAULTS = ("no-floor-50",)
POLL_CLAMP_ITEMS = [
    (f"clamp-{v}", v)
    for v in (1, 2, 5, 10, 15, 20, 25, 30, 40, 49)
]

matrix(BOT_BRIDGE_TS, "m132_bot_poll_ms_floor_50", (
    'case "--poll-ms": {',
    'const value = strictDecimalInteger(next(), 1, 2_147_483_647, "--poll-ms 必须为正整数");',
    "args.pollMs = Math.max(50, value);",
), observable_rows(computed_rows(POLL_CLAMP_ITEMS, _poll_ms_clamp_model), _poll_ms_clamp_model, POLL_CLAMP_FAULTS),
    _poll_ms_clamp_model, POLL_CLAMP_FAULTS, gap=140)


# Extra cross-matrix on bot-bridge readOutboxChunks bounds
def _read_outbox_chunks_model(state, fault):
    """readOutboxChunks rejects non-integer, negative, or > remaining bytesRead."""
    bytes_read, remaining = state
    if not isinstance(bytes_read, int) or isinstance(bytes_read, bool):
        return "err:unsafe_outbox_read"
    if bytes_read < 0 and fault != "allow-negative-read":
        return "err:unsafe_outbox_read"
    if bytes_read > remaining and fault != "allow-over-remaining":
        return "err:unsafe_outbox_read"
    return "ok" if bytes_read > 0 else "eof"


CHUNK_FAULTS = ("allow-negative-read", "allow-over-remaining")
CHUNK_ITEMS = [
    (f"neg-{br}-rem{r}", (br, r))
    for br, r in ((-1, 10), (-5, 64), (-100, 1024), (-1, 1), (-65536, 65536))
] + [
    (f"over-{br}-rem{r}", (br, r))
    for br, r in ((11, 10), (65, 64), (1025, 1024), (2, 1), (65537, 65536))
]

matrix(BOT_BRIDGE_TS, "m132_bot_read_outbox_chunks_bounds", (
    "async function readOutboxChunks(handle: OpenedOutboxFile, bytes: Buffer): Promise<number> {",
    "if (!Number.isInteger(result.bytesRead) || result.bytesRead < 0 || result.bytesRead > remaining) {",
    'throw new Error("unsafe_outbox_read");',
), observable_rows(computed_rows(CHUNK_ITEMS, _read_outbox_chunks_model), _read_outbox_chunks_model, CHUNK_FAULTS),
    _read_outbox_chunks_model, CHUNK_FAULTS, gap=220)


# Extra cross-matrix on hubClient seat lease expiry trigger
def _seat_lease_expire_model(state, fault):
    cur_state, deadline, current = state
    if cur_state == "online":
        if fault == "strict-gt-expire":
            return "stale_lease" if current > deadline else "online"
        return "stale_lease" if current >= deadline else "online"
    return cur_state


LEASE_EXP_FAULTS = ("strict-gt-expire",)
LEASE_EXP_ITEMS = [
    (f"exact-deadline-{d}", ("online", d, d))
    for d in (45_000, 45_001, 60_000, 90_000, 120_000, 500_000)
]

matrix(HUB_CLIENT_TS, "m132_hub_seat_lease_expire_exact_deadline", (
    "function expire() {",
    'if (state === "online" && now() >= deadline) suspend("stale_lease");',
), observable_rows(computed_rows(LEASE_EXP_ITEMS, _seat_lease_expire_model), _seat_lease_expire_model, LEASE_EXP_FAULTS),
    _seat_lease_expire_model, LEASE_EXP_FAULTS, gap=120)


# Extra cross-matrix on roomInbox wait timeoutMs bounds
def _inbox_wait_timeout_model(state, fault):
    timeout_ms = state
    if not _is_js_safe_int(timeout_ms):
        return False
    if timeout_ms < 0:
        return False
    if timeout_ms > 2_147_483_647 and fault != "allow-huge-timeout":
        return False
    return True


WAIT_TO_FAULTS = ("allow-huge-timeout",)
WAIT_TO_ITEMS = [
    (f"timeout-{t}", t)
    for t in (2_147_483_648, 2_147_483_649, 3_000_000_000, 10_000_000_000, MAX_SAFE_INTEGER)
]

matrix(ROOM_INBOX_TS, "m132_inbox_wait_timeout_i32_bound", (
    "async wait(options: InboxOptions, timeoutMs: number, signal: AbortSignal) {",
    'if (!Number.isSafeInteger(timeoutMs) || timeoutMs < 0 || timeoutMs > 2_147_483_647) throw new Error("invalid_wait_timeout");',
), observable_rows(computed_rows(WAIT_TO_ITEMS, _inbox_wait_timeout_model), _inbox_wait_timeout_model, WAIT_TO_FAULTS),
    _inbox_wait_timeout_model, WAIT_TO_FAULTS, gap=140)


# Extra cross-matrix on bot-bridge isXmtpEnv validation
def _bot_xmtp_env_model(state, fault):
    val = state
    if fault == "allow-staging":
        return val in ("dev", "production", "local", "staging")
    return val in ("dev", "production", "local")


XMTP_ENV_FAULTS = ("allow-staging",)
XMTP_ENV_ITEMS = [
    ("staging-1", "staging"),
]
# Add distinct env checks for --poll-ms/outbox read result routing
def _bot_outbox_read_routing_model(state, fault):
    """Maps readOutboxTextBounded result to quarantine vs send vs failure."""
    status = state
    if status == "invalid_utf8":
        return "send" if fault == "send-invalid-utf8" else "quarantine_utf8"
    if status == "too_large":
        return "send" if fault == "send-too-large" else "quarantine_large"
    if status == "throw":
        return "quarantine_utf8" if fault == "quarantine-io-error" else "retry_failure"
    return "send"


READ_ROUTE_FAULTS = ("send-invalid-utf8", "send-too-large", "quarantine-io-error")
READ_ROUTE_ITEMS = [
    ("invalid-utf8", "invalid_utf8"),
    ("too-large", "too_large"),
    ("io-throw", "throw"),
]

matrix(BOT_BRIDGE_TS, "m132_bot_outbox_read_routing", (
    'if (read.status === "invalid_utf8") { await rejectUtf8(src); continue; }',
    'if (read.status === "too_large") {',
    "const rejected = path.join(outboxDir, `${file}.${Date.now()}-${process.pid}.rejected`);",
), observable_rows(computed_rows(READ_ROUTE_ITEMS, _bot_outbox_read_routing_model), _bot_outbox_read_routing_model, READ_ROUTE_FAULTS),
    _bot_outbox_read_routing_model, READ_ROUTE_FAULTS, gap=220)


# Extra cross-matrix on canonical.ts JSON key ordering stability
def _canonical_sort_order_model(state, fault):
    """Object keys are sorted lexicographically, never JS integer-key reordered."""
    keys = state
    if fault == "js-integer-key-order":
        ints = sorted([k for k in keys if re.fullmatch(r"\d+", k)], key=int)
        strs = [k for k in keys if not re.fullmatch(r"\d+", k)]
        return tuple(ints + strs)
    return tuple(sorted(keys))


SORT_FAULTS = ("js-integer-key-order",)
SORT_ITEMS = [
    ("int-and-alpha", ("10", "2", "a")),
    ("proto-and-int", ("1", "__proto__", "0", "a")),
    ("numeric-lex", ("100", "20", "3")),
    ("mixed-keys", ("b", "2", "10", "a")),
    ("underscore-vs-int", ("_x", "1", "00")),
    ("upper-vs-int", ("A", "2", "11")),
    ("dash-vs-int", ("-1", "1", "10")),
    ("z-vs-int", ("z", "9", "10")),
]

matrix(CANONICAL_TS, "m132_canonical_key_sort_stability", (
    "for (const key of Object.keys(value).sort()) {",
    "const serialized = serializeCanonicalValue(Reflect.get(value, key));",
    "if (serialized !== undefined) fields.push(`${JSON.stringify(key)}:${serialized}`);",
), observable_rows(computed_rows(SORT_ITEMS, _canonical_sort_order_model), _canonical_sort_order_model, SORT_FAULTS),
    _canonical_sort_order_model, SORT_FAULTS, gap=220)


# Extra cross-matrix on localLoop saveLoopState sanitization
def _loop_save_sanitize_model(state, fault):
    turn_idx, turns_seen, agent_chain = state
    if fault == "raw-save-without-norm":
        return (turn_idx, turns_seen, agent_chain)
    return (
        _norm_non_neg_safe_int(turn_idx),
        _norm_non_neg_safe_int(turns_seen),
        _norm_non_neg_safe_int(agent_chain),
    )


SAVE_SAN_FAULTS = ("raw-save-without-norm",)
SAVE_SAN_ITEMS = [
    ("save-neg-turn", (-1, 0, 0)),
    ("save-neg-seen", (0, -5, 0)),
    ("save-neg-chain", (0, 0, -2)),
    ("save-float-turn", (2.9, 0, 0)),
    ("save-float-seen", (0, 3.7, 0)),
    ("save-float-chain", (0, 0, 4.2)),
    ("save-over-safe-turn", (MAX_SAFE_INTEGER + 10, 0, 0)),
    ("save-over-safe-seen", (0, MAX_SAFE_INTEGER + 10, 0)),
    ("save-over-safe-chain", (0, 0, MAX_SAFE_INTEGER + 10)),
    ("save-inf-chain", (0, 0, float("inf"))),
    ("save-neginf-turn", (float("-inf"), 0, 0)),
    ("save-none-chain", (0, 0, None)),
]

matrix(LOCAL_LOOP_TS, "m132_loop_save_state_sanitizes_counters", (
    "export async function saveLoopState(file: string, state: LocalLoopState): Promise<void> {",
    "turnIndex: normalizeNonNegSafeInt(state.turnIndex),",
    "turnsSeen: normalizeNonNegSafeInt(state.turnsSeen),",
    "agentChain: normalizeNonNegSafeInt(state.agentChain),",
), observable_rows(computed_rows(SAVE_SAN_ITEMS, _loop_save_sanitize_model), _loop_save_sanitize_model, SAVE_SAN_FAULTS),
    _loop_save_sanitize_model, SAVE_SAN_FAULTS, gap=260)


def run_checks(*, mutate: bool = False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
