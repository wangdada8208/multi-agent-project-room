"""Bounded Wave 183D xmtp-member runtime, helper and ledger contracts (model130).

Anchors only already-merged Wave 183D production files on main (6943a32, #558):
- workers/xmtp-member/src/capabilities.ts
- workers/xmtp-member/src/executor.ts
- workers/xmtp-member/src/helper/activitySync.ts
- workers/xmtp-member/src/helper/discoverAssistants.ts
- workers/xmtp-member/src/helper/up.ts
- workers/xmtp-member/src/ledger.ts
- workers/xmtp-member/src/pairingCredentials.ts
- workers/xmtp-member/src/roomHistorySync.ts
- workers/xmtp-member/src/runtime/config.ts
- workers/xmtp-member/src/runtime/maintenance.ts

Deliberately excludes every in-flight PR (#559/#560/#561/#562) and Wave 187C target file.
"""

import re
from collections import defaultdict
from itertools import product

from model126_backend178b_delivery_routine_share_bounds import register_matrix

MODEL = "wave193a-member183d-runtime-helper-ledger-bounds"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []

CAPS = "workers/xmtp-member/src/capabilities.ts"
EXECUTOR = "workers/xmtp-member/src/executor.ts"
ACTIVITY_SYNC = "workers/xmtp-member/src/helper/activitySync.ts"
DISCOVER = "workers/xmtp-member/src/helper/discoverAssistants.ts"
HELPER_UP = "workers/xmtp-member/src/helper/up.ts"
LEDGER = "workers/xmtp-member/src/ledger.ts"
PAIRING_CRED = "workers/xmtp-member/src/pairingCredentials.ts"
HISTORY_SYNC = "workers/xmtp-member/src/roomHistorySync.ts"
RT_CONFIG = "workers/xmtp-member/src/runtime/config.ts"
RT_MAINT = "workers/xmtp-member/src/runtime/maintenance.ts"

MAX_SAFE_INT = 2**53 - 1
INT32_MAX = 2_147_483_647
MAX_HISTORY_CLOCK_SKEW_MS = 5 * 60_000
MAX_HISTORY_TIE_FETCH_LIMIT = 1_000
MAX_ACTIVITY_EVENTS_PER_SEAT = 50
MAX_PAIRING_ENV_BYTES = 64 * 1024
MAX_VERSION_LENGTH = 32
VALID_CAPS = ("mcp", "watch", "send", "notify")
KNOWN_ASSISTANT_IDS = ("claude", "codex", "gemini", "devin", "cursor")


def matrix(path, family, fragments, rows, evaluate, faults, *, gap=900):
    register_matrix(CHECKS, SOURCE_ANCHORS, path, family, fragments, rows, evaluate, faults, gap=gap)


def observable_rows(rows, evaluate, faults):
    for name, state, expected in rows:
        if any(evaluate(state, fault) != expected for fault in faults):
            yield name, state, expected


def computed_rows(items, evaluate):
    for name, state in items:
        yield name, state, evaluate(state, None)


def _has_hidden_id(text: str) -> bool:
    return bool(re.search(r"[\u0000-\u001f\u007f-\u009f\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180e\u200b-\u200f\u202a-\u202e\u2060-\u206f\u3164\ufeff\uffa0]", text))


def _has_unicode_ctrl(text: str) -> bool:
    return bool(re.search(r"[\u0000-\u001f\u007f-\u009f\u2028\u2029]", text))


def _is_printable_ascii(text: str, max_len: int = 4096) -> bool:
    return isinstance(text, str) and 0 < len(text) <= max_len and all(0x21 <= ord(ch) <= 0x7E for ch in text)


# --- 1. capabilities.ts: memberAccess -----------------------------------------

def member_access(state, fault):
    raw, mode = state
    if not isinstance(raw, str):
        return "ok" if fault == "allow-nonstring-raw" else "err:unknown_capability"
    if _has_hidden_id(raw) and fault != "ignore-hidden-id":
        return "err:unknown_capability"
    caps = set()
    if raw:
        for val in raw.split(","):
            trimmed = val.strip() if fault == "use-unicode-trim" else re.sub(r"^ +| +$", "", val)
            if trimmed not in VALID_CAPS:
                return "err:unknown_capability"
            caps.add(trimmed)
    if mode not in ("active", "watch") and fault != "allow-invalid-mode":
        return "err:invalid_response_mode"
    if mode == "watch" and "watch" not in caps and fault != "allow-watch-without-cap":
        return "err:capability_denied:watch"
    if "send" in caps and "mcp" not in caps and fault != "allow-send-without-mcp":
        return "err:capability_denied:mcp"
    return "ok"


CAP_FAULTS = (
    "allow-nonstring-raw",
    "ignore-hidden-id",
    "use-unicode-trim",
    "allow-invalid-mode",
    "allow-watch-without-cap",
    "allow-send-without-mcp",
)

CAP_ITEMS = [
    ("nonstring-int", (123, "active")),
    ("nonstring-tuple", (("mcp",), "active")),
    ("nonstring-none", (None, "active")),
    ("hidden-zwsp", ("mcp\u200b", "active")),
    ("hidden-bom", ("\ufeffwatch", "watch")),
    ("hidden-filler", ("mcp\u3164", "active")),
    ("non-ascii-nbsp", ("\u00a0mcp", "active")),
    ("non-ascii-ideographic", ("mcp\u3000", "active")),
    ("ascii-space-trimmed-ok", (" mcp , watch ", "watch")),
    ("send-without-mcp", ("send", "active")),
    ("send-with-notify-only", ("send,notify", "active")),
    ("send-with-mcp-ok", ("mcp,send", "active")),
    ("watch-mode-without-cap", ("mcp", "watch")),
    ("watch-mode-empty-caps", ("", "watch")),
    ("watch-mode-with-cap-ok", ("watch", "watch")),
    ("invalid-mode-passive", ("mcp", "passive")),
    ("invalid-mode-empty", ("mcp", "")),
    ("unknown-cap-exec", ("exec", "active")),
    ("unknown-cap-tab", ("\tmcp", "active")),
    ("empty-caps-active-ok", ("", "active")),
    ("all-caps-active-ok", ("mcp,watch,send,notify", "active")),
    ("all-caps-watch-ok", ("mcp,watch,send,notify", "watch")),
    ("dup-caps-ok", ("mcp,mcp,watch", "watch")),
    ("send-watch-mode-no-mcp", ("send,watch", "watch")),
]

matrix(CAPS, "member-capabilities-access-matrix", (
    'export function memberAccess(raw = "", mode = "active"): MemberAccess {',
    'if (typeof raw !== "string") throw new Error("unknown_capability");',
    'if (HIDDEN_IDENTIFIER_RE.test(raw)) throw new Error("unknown_capability");',
    'const trimmed = value.replace(/^ +| +$/g, "");',
    'if (!cap) throw new Error("unknown_capability");',
    'if (mode !== "active" && mode !== "watch") throw new Error("invalid_response_mode");',
    'if (mode === "watch" && !caps.has("watch")) throw new Error("capability_denied:watch");',
    'if (caps.has("send") && !caps.has("mcp")) throw new Error("capability_denied:mcp");',
), observable_rows(computed_rows(CAP_ITEMS, member_access), member_access, CAP_FAULTS),
    member_access, CAP_FAULTS, gap=500)


# --- 2. executor.ts: buildResult recipient & JSON record guards ---------------

ADDR_RE = re.compile(r"^0x[0-9a-f]{40}$")
GOOD_ADDR = "0x" + "a" * 40


def build_result_guard(state, fault):
    to_addr, parsed_kind, evidence_types, summary_len = state
    if not isinstance(to_addr, str):
        return "ok" if fault == "skip-recipient-typeof" else "err:invalid_result_recipient"
    if not ADDR_RE.match(to_addr.lower()) and fault != "skip-addr-regex":
        return "err:invalid_result_recipient"
    if parsed_kind == "array" and fault != "accept-array-record":
        ev_count = 0
        used_summary = "raw"
    elif parsed_kind == "null":
        ev_count = 0
        used_summary = "raw"
    elif parsed_kind == "object":
        used_summary = "parsed"
        valid_ev = [t for t in evidence_types if t == "str"]
        ev_count = len(valid_ev) if fault != "cap-evidence-at-5" else min(len(valid_ev), 5)
        if fault != "no-evidence-cap":
            ev_count = min(ev_count, 10)
    else:
        ev_count = 0
        used_summary = "raw"
    capped_summary = summary_len if fault == "no-summary-cap" else min(summary_len, 2000)
    return (used_summary, capped_summary, ev_count)


EXEC_FAULTS = (
    "skip-recipient-typeof",
    "skip-addr-regex",
    "accept-array-record",
    "no-evidence-cap",
    "no-summary-cap",
)

EXEC_ITEMS = [
    ("recipient-int", (42, "object", ("str",), 10)),
    ("recipient-none", (None, "object", ("str",), 10)),
    ("recipient-object", ((), "object", (), 10)),
    ("recipient-short", ("0x1234", "object", (), 10)),
    ("recipient-bad-hex", ("0x" + "g" * 40, "object", (), 10)),
    ("recipient-upper-ok", ("0x" + "A" * 40, "object", ("str",), 20)),
    ("recipient-padded-bad", (" " + GOOD_ADDR, "object", (), 10)),
    ("json-array-ignored", (GOOD_ADDR, "array", ("str", "str"), 50)),
    ("json-null-ignored", (GOOD_ADDR, "null", (), 50)),
    ("json-object-filters-ev", (GOOD_ADDR, "object", ("str", "int", "null", "str"), 50)),
    ("evidence-capped-10", (GOOD_ADDR, "object", ("str",) * 15, 50)),
    ("evidence-exact-10", (GOOD_ADDR, "object", ("str",) * 10, 50)),
    ("summary-capped-2000", (GOOD_ADDR, "object", (), 3500)),
    ("summary-exact-2000", (GOOD_ADDR, "object", (), 2000)),
    ("raw-text-summary-capped", (GOOD_ADDR, "primitive", (), 2500)),
]

matrix(EXECUTOR, "executor-build-result-guards", (
    "function assertRecipientString(value: unknown): asserts value is string {",
    'if (typeof value !== "string") throw new Error("invalid_result_recipient");',
    "function isResultRecord(value: unknown): value is Record<string, unknown> {",
    'return Boolean(value && typeof value === "object" && !Array.isArray(value));',
    "assertRecipientString(toAddress);",
    "if (isResultRecord(parsed)) {",
    "summary: boundedModelText(summary, 2000),",
    "evidence: evidence.slice(0, 10).map((e) => boundedModelText(e, 500)),",
    'if (!/^0x[0-9a-f]{40}$/.test(toAddress.toLowerCase())) throw new Error("invalid_result_recipient");',
), observable_rows(computed_rows(EXEC_ITEMS, build_result_guard), build_result_guard, EXEC_FAULTS),
    build_result_guard, EXEC_FAULTS, gap=1200)


# --- 3. helper/activitySync.ts: roomId & optionalActivitySubject --------------

SEAT_ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$")
HASH64_RE = re.compile(r"^[0-9a-f]{64}$")


def activity_sync_seat_guard(state, fault):
    room_id, seat_id = state
    if not room_id or len(room_id) > 36 or re.search(r"\s", room_id) or _has_unicode_ctrl(room_id) or not SEAT_ID_RE.match(seat_id):
        return False
    if fault != "allow-dot-room" and room_id in (".", ".."):
        return False
    if fault != "allow-hidden-room" and _has_hidden_id(room_id):
        return False
    return True


ACT_SEAT_FAULTS = ("allow-dot-room", "allow-hidden-room")
ACT_SEAT_ITEMS = [
    ("valid-room-seat", ("room-123", "seat-1")),
    ("dot-room-rejected", (".", "seat-1")),
    ("dotdot-room-rejected", ("..", "seat-1")),
    ("hidden-zwsp-room", ("room\u200b1", "seat-1")),
    ("hidden-cgj-room", ("room\u034f1", "seat-1")),
    ("hidden-hangul-filler", ("room\u31641", "seat-1")),
    ("hidden-bom-room", ("\ufeffroom1", "seat-1")),
    ("hidden-halfwidth-filler", ("room\uffa01", "seat-1")),
    ("too-long-room-37", ("r" * 37, "seat-1")),
    ("space-in-room", ("room 1", "seat-1")),
    ("bad-seat-dot", ("room-1", "../seat")),
    ("exact-36-ok", ("r" * 36, "seat_a1")),
]

matrix(ACTIVITY_SYNC, "activity-sync-room-id-guards", (
    "if (!rec.roomId || rec.roomId.length > 36 || /\\s/u.test(rec.roomId) || hasUnicodeControlText(rec.roomId) || !SEAT_ID_RE.test(rec.seatId)) continue;",
    'if (rec.roomId === "." || rec.roomId === ".." || HIDDEN_IDENTIFIER_RE.test(rec.roomId)) continue;',
), observable_rows(computed_rows(ACT_SEAT_ITEMS, activity_sync_seat_guard), activity_sync_seat_guard, ACT_SEAT_FAULTS),
    activity_sync_seat_guard, ACT_SEAT_FAULTS, gap=250)


def activity_optional_subject(value, fault):
    if not isinstance(value, str) or len(value) == 0:
        return None
    bounded = value if fault == "no-subject-cap" else value[:64]
    if len(bounded) == 0:
        return None
    if fault == "ctrl-only-check":
        return None if _has_unicode_ctrl(bounded) else bounded
    return None if _has_hidden_id(bounded) else bounded


ACT_SUBJ_FAULTS = ("no-subject-cap", "ctrl-only-check")
ACT_SUBJ_ITEMS = [
    ("none", None),
    ("empty", ""),
    ("normal-id", "req-42"),
    ("len-64-ok", "a" * 64),
    ("len-80-capped", "b" * 80),
    ("hidden-zwsp", "req\u200b1"),
    ("hidden-cgj", "req\u034f1"),
    ("hidden-hangul-filler", "req\u115f1"),
    ("hidden-bom", "\ufeffreq"),
    ("hidden-soft-hyphen", "req\u00ad1"),
    ("hidden-halfwidth-filler", "req\uffa01"),
]

matrix(ACTIVITY_SYNC, "activity-sync-optional-subject-hidden-guard", (
    "function optionalActivitySubject(value: unknown): string | null {",
    'if (typeof value !== "string" || value.length === 0) return null;',
    "const bounded = truncateUtf16PreserveSurrogate(value, 64);",
    "return bounded.length > 0 && !HIDDEN_IDENTIFIER_RE.test(bounded) ? bounded : null;",
), observable_rows(computed_rows(ACT_SUBJ_ITEMS, activity_optional_subject), activity_optional_subject, ACT_SUBJ_FAULTS),
    activity_optional_subject, ACT_SUBJ_FAULTS, gap=250)


def fresh_ledger_activity_filter(state, fault):
    seq, last_seq, entry_hash, max_pg_int = state
    if not isinstance(seq, int) or isinstance(seq, bool):
        return False
    if seq <= last_seq:
        return False
    if seq > max_pg_int and fault != "allow-pg-overflow":
        return False
    if not isinstance(entry_hash, str) or not HASH64_RE.match(entry_hash):
        return False if fault != "allow-bad-hash" else True
    return True


ACT_FRESH_FAULTS = ("allow-pg-overflow", "allow-bad-hash")
GOOD_HASH = "a" * 64
PG_MAX = 2_147_483_647
ACT_FRESH_ITEMS = [
    ("valid-next", (1, 0, GOOD_HASH, PG_MAX)),
    ("equal-last-seq", (5, 5, GOOD_HASH, PG_MAX)),
    ("behind-last-seq", (3, 5, GOOD_HASH, PG_MAX)),
    ("pg-max-ok", (PG_MAX, 0, GOOD_HASH, PG_MAX)),
    ("pg-max-plus-1", (PG_MAX + 1, 0, GOOD_HASH, PG_MAX)),
    ("short-hash", (2, 0, "abc123", PG_MAX)),
    ("upper-hash", (2, 0, "A" * 64, PG_MAX)),
    ("empty-hash", (2, 0, "", PG_MAX)),
    ("bool-seq", (True, 0, GOOD_HASH, PG_MAX)),
]

matrix(ACTIVITY_SYNC, "activity-sync-fresh-entry-bounds", (
    "const MAX_ACTIVITY_EVENTS_PER_SEAT = 50;",
    "function freshLedgerActivityEntries(entries: LedgerEntry[], lastSeq: number) {",
    "e.seq > lastSeq &&",
    "e.seq <= HUB_POSTGRES_INTEGER_MAX &&",
    "LEDGER_ENTRY_HASH_RE.test(e.entry_hash)",
    ".slice(0, MAX_ACTIVITY_EVENTS_PER_SEAT);",
), observable_rows(computed_rows(ACT_FRESH_ITEMS, fresh_ledger_activity_filter), fresh_ledger_activity_filter, ACT_FRESH_FAULTS),
    fresh_ledger_activity_filter, ACT_FRESH_FAULTS, gap=500)


# --- 4. helper/discoverAssistants.ts: semver, sanitize, timeoutFallback -------

SEMVER_NUM = r"(?:0|[1-9]\d*)"
SEMVER_ALNUM = r"(?:\d*[A-Za-z-][0-9A-Za-z-]*)"
SEMVER_PRE_ID = rf"(?:{SEMVER_NUM}|{SEMVER_ALNUM})"
STRICT_SEMVER_RE = re.compile(rf"^{SEMVER_NUM}\.{SEMVER_NUM}\.{SEMVER_NUM}(?:-{SEMVER_PRE_ID}(?:\.{SEMVER_PRE_ID})*)?(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$")
VER_CAND_RE = re.compile(r"(?<![0-9A-Za-z+._-])[vV]?\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?(?![0-9A-Za-z+._-])")


def extract_semver(raw, fault):
    if not isinstance(raw, str) or len(raw) == 0:
        return None
    bounded = raw if fault == "no-output-cap" else raw[:4096]
    for m in VER_CAND_RE.finditer(bounded):
        cand = m.group(0) if fault == "keep-v-prefix" else re.sub(r"^[vV]", "", m.group(0))
        if fault == "no-len-cap" or len(cand) <= MAX_VERSION_LENGTH:
            if fault == "skip-strict-semver" or STRICT_SEMVER_RE.match(cand):
                return cand
    return None


SEMVER_FAULTS = ("no-output-cap", "keep-v-prefix", "no-len-cap", "skip-strict-semver")
SEMVER_ITEMS = [
    ("plain", "1.2.3"),
    ("leading-v", "v2.4.1"),
    ("leading-V", "V0.10.2"),
    ("prerelease", "1.2.3-alpha.1"),
    ("build-meta", "1.2.3+build.42"),
    ("leading-zero-reject", "01.2.3"),
    ("leading-zero-then-valid", "01.2.3 fallback 1.0.0"),
    ("over-32-chars", "1.2.3-" + "a" * 30),
    ("over-4096-ignored", "x" * 4100 + " 1.2.3"),
    ("embedded-cli-banner", "claude-code v1.0.42 (darwin)"),
    ("empty", ""),
    ("no-version", "not installed"),
]

matrix(DISCOVER, "discover-extract-semantic-version", (
    "const VERSION_OUTPUT_LIMIT_BYTES = 4096;",
    "const MAX_VERSION_LENGTH = 32;",
    "export function extractSemanticVersion(rawOutput: unknown): string | undefined {",
    "const bounded = rawOutput.slice(0, VERSION_OUTPUT_LIMIT_BYTES);",
    'const candidate = match[0].replace(/^[vV]/, "");',
    "if (candidate.length <= MAX_VERSION_LENGTH && STRICT_SEMVER_RE.test(candidate)) {",
), observable_rows(computed_rows(SEMVER_ITEMS, extract_semver), extract_semver, SEMVER_FAULTS),
    extract_semver, SEMVER_FAULTS, gap=3500)


def timeout_fallback_model(state, fault):
    timeout_ms, work_outcome = state
    if timeout_ms <= 0:
        if fault == "forget-catch-on-zero":
            return ("fallback", False)
        return ("fallback", True)
    if work_outcome == "reject":
        if fault == "propagate-rejection":
            return ("rejected", False)
        return ("fallback", True)
    if work_outcome == "timeout":
        return ("fallback", True)
    return ("value", True)


TF_FAULTS = ("forget-catch-on-zero", "propagate-rejection")
TF_ITEMS = [
    ("zero-timeout-reject", (0, "reject")),
    ("neg-timeout-reject", (-5, "reject")),
    ("pos-timeout-reject", (100, "reject")),
    ("pos-timeout-value", (100, "value")),
    ("pos-timeout-timeout", (100, "timeout")),
]

matrix(DISCOVER, "discover-timeout-fallback-swallows-rejections", (
    "async function timeoutFallback<T>(work: Promise<T>, timeoutMs: number, fallback: T): Promise<T> {",
    "if (timeoutMs <= 0) {",
    "void work.catch(() => {});",
    "return fallback;",
    "const safeWork = work.catch(() => fallback);",
    "return await Promise.race([safeWork, timeout]);",
    "} finally {",
    "if (timer) clearTimeout(timer);",
), observable_rows(computed_rows(TF_ITEMS, timeout_fallback_model), timeout_fallback_model, TF_FAULTS),
    timeout_fallback_model, TF_FAULTS, gap=500)


def positive_timeout_clamp(state, fault):
    val, fallback = state
    if not isinstance(val, (int, float)) or isinstance(val, bool) or val != val or val in (float("inf"), float("-inf")) or val <= 0:
        return fallback
    if fault == "no-upper-clamp" and val > INT32_MAX:
        return int(val)
    if fault == "no-floor":
        return max(1, min(val, INT32_MAX))
    return int(max(1, min(val, INT32_MAX)))


PT_FAULTS = ("no-upper-clamp", "no-floor")
PT_ITEMS = [
    ("sub-1-clamps-to-1", (0.2, 1500)),
    ("fractional-floors", (123.9, 1500)),
    ("over-int32-clamps", (INT32_MAX + 500, 1500)),
    ("exact-int32", (INT32_MAX, 1500)),
    ("zero-uses-fallback", (0, 1500)),
    ("neg-uses-fallback", (-10, 1500)),
    ("nan-uses-fallback", (float("nan"), 1500)),
    ("inf-uses-fallback", (float("inf"), 1500)),
]

matrix(DISCOVER, "discover-positive-timeout-clamp", (
    "function positiveTimeout(value: number | undefined, fallback: number): number {",
    'if (typeof value !== "number" || !Number.isFinite(value) || value <= 0) return fallback;',
    "value = Math.max(1, Math.min(value, 2_147_483_647));",
    "return Math.floor(value);",
), observable_rows(computed_rows(PT_ITEMS, positive_timeout_clamp), positive_timeout_clamp, PT_FAULTS),
    positive_timeout_clamp, PT_FAULTS, gap=300)


def sanitize_report_assistants(raw_ids, fault):
    seen = []
    for aid in raw_ids:
        if aid in KNOWN_ASSISTANT_IDS and (aid not in seen or fault == "keep-duplicates"):
            seen.append(aid)
    if fault == "drop-missing":
        return tuple(seen)
    return KNOWN_ASSISTANT_IDS


SAN_FAULTS = ("keep-duplicates", "drop-missing")
SAN_ITEMS = [
    ("empty-fills-all-5", ()),
    ("subset-fills-missing", ("claude", "codex")),
    ("unknown-ignored", ("claude", "unknown", "foo")),
    ("duplicates-deduped", ("codex", "codex", "gemini")),
]

matrix(DISCOVER, "discover-sanitize-report-canonical-slots", (
    "export function sanitizeAssistantDiscoveryReport(input: unknown, fallbackCheckedAt: string): AssistantDiscoveryReport {",
    "if (spec && !firstById.has(spec.id)) firstById.set(spec.id, item);",
    "const assistants = ASSISTANT_DISCOVERY_SPECS.map((spec) =>",
    "sanitizeDiscoveredAssistant(firstById.get(spec.id)) ?? notInstalledAssistant(spec)",
), observable_rows(computed_rows(SAN_ITEMS, sanitize_report_assistants), sanitize_report_assistants, SAN_FAULTS),
    sanitize_report_assistants, SAN_FAULTS, gap=500)


# --- 5. helper/up.ts: syncRoomSettings version, normalizeHubOrigin, unpairing -

def room_settings_version_valid(state, fault):
    room_id, version, current_ver = state
    if not isinstance(room_id, str) or not isinstance(version, int) or isinstance(version, bool):
        return "skip"
    if fault != "allow-negative-version" and version < 0:
        return "skip"
    if fault != "allow-overflow-version" and version > INT32_MAX:
        return "skip"
    if current_ver >= version and fault != "allow-rollback":
        return "skip"
    return "write"


RS_VER_FAULTS = ("allow-negative-version", "allow-overflow-version", "allow-rollback")
RS_VER_ITEMS = [
    ("neg-version-skipped", ("r1", -1, -1)),
    ("overflow-version-skipped", ("r1", INT32_MAX + 1, 0)),
    ("int32-max-ok", ("r1", INT32_MAX, 5)),
    ("zero-initial-writes", ("r1", 0, -1)),
    ("equal-version-skipped", ("r1", 3, 3)),
    ("older-version-skipped", ("r1", 2, 5)),
    ("newer-version-writes", ("r1", 6, 5)),
    ("nonstring-room-skipped", (None, 2, 0)),
    ("bool-version-skipped", ("r1", True, -1)),
]

matrix(HELPER_UP, "helper-up-sync-room-settings-version-bounds", (
    "async function syncRoomSettings(rootDir: string, store: SeatStore, rooms: HeartbeatRoom[]): Promise<void> {",
    'if (!room || typeof room.id !== "string" || !Number.isInteger(room.settings_version) || room.settings_version < 0 || room.settings_version > 2147483647) continue;',
    "if (currentVersion >= room.settings_version) continue;",
), observable_rows(computed_rows(RS_VER_ITEMS, room_settings_version_valid), room_settings_version_valid, RS_VER_FAULTS),
    room_settings_version_valid, RS_VER_FAULTS, gap=500)


def normalize_hub_origin(raw, fault):
    trimmed = raw.strip()
    if not re.match(r"^https?://[^/?#\s]+/?$", trimmed, re.IGNORECASE):
        return "err"
    if "\\" in trimmed and fault != "allow-backslash":
        return "err"
    no_slash = trimmed[:-1] if trimmed.endswith("/") else trimmed
    if "@" in no_slash and fault != "allow-userinfo":
        return "err"
    return no_slash.lower()


HUB_ORIGIN_FAULTS = ("allow-backslash", "allow-userinfo")
HUB_ORIGIN_ITEMS = [
    ("https-ok", "https://hub.example"),
    ("https-trailing-slash", "https://hub.example/"),
    ("http-localhost-ok", "http://127.0.0.1:8000"),
    ("backslash-rejected", "https://hub.example\\evil"),
    ("backslash-host-rejected", "https://evil\\@hub.example"),
    ("userinfo-rejected", "https://user:pass@hub.example"),
    ("path-rejected", "https://hub.example/api"),
    ("query-rejected", "https://hub.example?a=1"),
    ("fragment-rejected", "https://hub.example#x"),
    ("ftp-rejected", "ftp://hub.example"),
    ("ws-rejected", "ws://hub.example"),
]

matrix(HELPER_UP, "helper-up-normalize-hub-origin-backslash-guard", (
    'function normalizeHubOrigin(raw: string, reason = "invalid_hub_origin"): string {',
    "const trimmed = raw.trim();",
    "if (!/^https?:\\/\\/[^\\/?#\\s]+\\/?$/i.test(trimmed)) throw new Error(reason);",
    'if (trimmed.includes("\\\\")) throw new Error(reason);',
    'if (url.username || url.password || url.pathname !== "/" || url.search || url.hash) throw new Error(reason);',
), observable_rows(computed_rows(HUB_ORIGIN_ITEMS, normalize_hub_origin), normalize_hub_origin, HUB_ORIGIN_FAULTS),
    normalize_hub_origin, HUB_ORIGIN_FAULTS, gap=500)


def up_unpairing_guard(state, fault):
    same_hub, aborted, unpairing, valid_token, paused, running = state
    if (not same_hub or aborted or (unpairing and fault != "ignore-unpairing-token") or not valid_token):
        return "skip"
    if paused or not running:
        return "save-only"
    if unpairing and fault == "restart-while-unpairing":
        return "save-and-restart"
    return "save-and-restart"


UNPAIR_FAULTS = ("ignore-unpairing-token", "restart-while-unpairing")
UNPAIR_ITEMS = [
    ("unpairing-aborts-refresh", (True, False, True, True, False, True)),
    ("unpairing-aborts-paused", (True, False, True, True, True, False)),
    ("normal-active-restarts", (True, False, False, True, False, True)),
    ("normal-paused-saves-only", (True, False, False, True, True, True)),
    ("normal-stopped-saves-only", (True, False, False, True, False, False)),
    ("hub-swapped-skips", (False, False, False, True, False, True)),
    ("lifetime-aborted-skips", (True, True, False, True, False, True)),
    ("empty-token-skips", (True, False, False, False, False, True)),
]

matrix(HELPER_UP, "helper-up-heartbeat-unpairing-and-rooms-guards", (
    "await syncRoomSettings(rootDir, store, Array.isArray(res.rooms) ? res.rooms : []);",
    "if (hub !== client || lifetime.signal.aborted || unpairing || typeof nextToken !== \"string\" || !nextToken) continue;",
    "if (hub === client && !lifetime.signal.aborted && !unpairing) await supervisor.start(rec.seatId);",
), observable_rows(computed_rows(UNPAIR_ITEMS, up_unpairing_guard), up_unpairing_guard, UNPAIR_FAULTS),
    up_unpairing_guard, UNPAIR_FAULTS, gap=2500)


def up_manual_agent_valid(state, fault):
    key, kind, has_base, has_model, has_url, has_magic_key = state
    if has_magic_key and fault != "allow-proto-key":
        return False
    if not re.match(r"^manual:[A-Za-z0-9][A-Za-z0-9_-]{0,127}$", key):
        return False
    if kind == "openai-compatible":
        return has_base and has_model and (not has_url or fault == "allow-mixed-fields")
    if kind == "webhook":
        return has_url and (not has_base and not has_model or fault == "allow-mixed-fields")
    return False


MANUAL_FAULTS = ("allow-proto-key", "allow-mixed-fields")
MANUAL_ITEMS = [
    ("openai-valid", ("manual:bot1", "openai-compatible", True, True, False, False)),
    ("webhook-valid", ("manual:hook1", "webhook", False, False, True, False)),
    ("magic-proto-rejected", ("manual:bot1", "openai-compatible", True, True, False, True)),
    ("openai-with-url-rejected", ("manual:bot1", "openai-compatible", True, True, True, False)),
    ("webhook-with-base-rejected", ("manual:hook1", "webhook", True, False, True, False)),
    ("webhook-with-model-rejected", ("manual:hook1", "webhook", False, True, True, False)),
    ("bad-key-prefix", ("auto:bot1", "webhook", False, False, True, False)),
    ("bad-kind", ("manual:bot1", "ssh", True, True, False, False)),
]

matrix(HELPER_UP, "helper-up-valid-manual-agent-guards", (
    "function hasMagicObjectKey(value: object): boolean {",
    'return ["__proto__", "constructor", "prototype"].some((key) => Object.prototype.hasOwnProperty.call(value, key));',
    "function validManualAgent(value: unknown): value is ManualAgent {",
    'if (input.kind !== "openai-compatible" && input.kind !== "webhook") return false;',
    'if (input.kind === "openai-compatible") {',
    "isAllowedHttpsOrLoopbackHttpUrl(input.baseUrl) && input.url === undefined;",
    "input.baseUrl === undefined && input.model === undefined;",
), observable_rows(computed_rows(MANUAL_ITEMS, up_manual_agent_valid), up_manual_agent_valid, MANUAL_FAULTS),
    up_manual_agent_valid, MANUAL_FAULTS, gap=500)


# --- 6. ledger.ts: safe integer seq, partial chain fields, verifySequence -----

def ledger_chain_field_classify(state, fault):
    seq_val, prev_val, hash_val, chain_started = state
    is_safe_seq = isinstance(seq_val, int) and not isinstance(seq_val, bool) and abs(seq_val) <= MAX_SAFE_INT
    has_prev = isinstance(prev_val, str)
    has_hash = isinstance(hash_val, str)
    if is_safe_seq and has_prev and has_hash:
        return "chained"
    any_present = (seq_val is not None) or (prev_val is not None) or (hash_val is not None)
    if fault == "ignore-nonstring-partial":
        if is_safe_seq or has_prev or has_hash:
            return "chain_fields_incomplete"
    elif fault == "allow-unsafe-seq":
        if isinstance(seq_val, int) and not isinstance(seq_val, bool) and has_prev and has_hash:
            return "chained"
        if any_present:
            return "chain_fields_incomplete"
    else:
        if is_safe_seq or has_prev or has_hash or any_present:
            return "chain_fields_incomplete"
    return "unchained_after_chain" if chain_started else "legacy"


LEDGER_CLS_FAULTS = ("ignore-nonstring-partial", "allow-unsafe-seq")
LEDGER_CLS_ITEMS = [
    ("valid-chained", (1, "GENESIS", GOOD_HASH, False)),
    ("legacy-before-chain", (None, None, None, False)),
    ("unchained-after-chain", (None, None, None, True)),
    ("unsafe-seq-with-hashes", (MAX_SAFE_INT + 1, "GENESIS", GOOD_HASH, False)),
    ("unsafe-seq-alone", (MAX_SAFE_INT + 1, None, None, False)),
    ("null-prev-hash-partial", (None, 123, None, False)),
    ("null-entry-hash-partial", (None, None, 456, False)),
    ("bool-seq-partial", (True, None, None, False)),
    ("float-seq-partial", (1.5, None, None, False)),
    ("dict-hash-partial", (None, None, (("h", "x"),), True)),
    ("seq-only-partial", (1, None, None, False)),
    ("prev-only-partial", (None, "GENESIS", None, False)),
    ("hash-only-partial", (None, None, GOOD_HASH, False)),
    ("obj-prev-partial", (None, (("p", "x"),), None, False)),
]

matrix(LEDGER, "ledger-has-any-chain-field-and-safe-int", (
    "function hasAnyChainField(record: LedgerEntry): boolean {",
    "return record.seq !== undefined || record.prev_hash !== undefined || record.entry_hash !== undefined;",
    "const hasSeq = Number.isSafeInteger(record.seq);",
    'const hasPrevHash = typeof record.prev_hash === "string";',
    'const hasEntryHash = typeof record.entry_hash === "string";',
    "if (hasSeq || hasPrevHash || hasEntryHash || hasAnyChainField(record)) {",
), observable_rows(computed_rows(LEDGER_CLS_ITEMS, ledger_chain_field_classify), ledger_chain_field_classify, LEDGER_CLS_FAULTS),
    ledger_chain_field_classify, LEDGER_CLS_FAULTS, gap=3000)


def ledger_verify_seq_issue(state, fault):
    seq, expected_seq, prev_hash, expected_hash, hash_ok, at_ms, prev_at_ms = state
    if at_ms is None:
        return "invalid_timestamp"
    if prev_at_ms is not None and at_ms < prev_at_ms and fault != "ignore-ts-regression":
        return "timestamp_regression"
    if seq != expected_seq and fault != "ignore-seq-gap":
        return "sequence_gap"
    if prev_hash != expected_hash and fault != "ignore-prev-mismatch":
        return "prev_link_mismatch"
    if not hash_ok and fault != "ignore-hash-mismatch":
        return "entry_hash_mismatch"
    return "ok"


LSEQ_FAULTS = ("ignore-ts-regression", "ignore-seq-gap", "ignore-prev-mismatch", "ignore-hash-mismatch")
LSEQ_ITEMS = [
    ("valid-link", (2, 2, "h1", "h1", True, 200, 100)),
    ("equal-ts-ok", (2, 2, "h1", "h1", True, 100, 100)),
    ("invalid-ts", (2, 2, "h1", "h1", True, None, 100)),
    ("ts-regression", (2, 2, "h1", "h1", True, 99, 100)),
    ("seq-gap-forward", (4, 2, "h1", "h1", True, 200, 100)),
    ("seq-dup", (1, 2, "h1", "h1", True, 200, 100)),
    ("prev-mismatch", (2, 2, "bad", "h1", True, 200, 100)),
    ("hash-mismatch", (2, 2, "h1", "h1", False, 200, 100)),
]

matrix(LEDGER, "ledger-verify-sequence-integrity-codes", (
    "const hasSeq = Number.isSafeInteger(entry.seq);",
    "if (hasSeq || hasPrev || hasHash || hasAnyChainField(entry)) {",
    'code: "invalid_timestamp"',
    'code: "timestamp_regression"',
    'code: "sequence_gap"',
    'code: "prev_link_mismatch"',
    'code: "entry_hash_mismatch"',
), observable_rows(computed_rows(LSEQ_ITEMS, ledger_verify_seq_issue), ledger_verify_seq_issue, LSEQ_FAULTS),
    ledger_verify_seq_issue, LSEQ_FAULTS, gap=1200)


def ledger_anchor_check(state, fault):
    head_seq, anchor_seq, base_seq, has_entry, hash_matches = state
    if anchor_seq <= 0:
        return "ok"
    if head_seq is None or head_seq < anchor_seq:
        return "ok" if fault == "ignore-truncation" else "anchor_truncated"
    if base_seq is not None and anchor_seq < base_seq:
        return "ok"
    if not has_entry:
        return "ok" if fault == "ignore-missing-anchor" else "anchor_missing"
    if not hash_matches:
        return "ok" if fault == "ignore-anchor-hash" else "anchor_hash_mismatch"
    return "ok"


LANCHOR_FAULTS = ("ignore-truncation", "ignore-missing-anchor", "ignore-anchor-hash")
LANCHOR_ITEMS = [
    ("no-head-truncated", (None, 5, None, False, False)),
    ("behind-anchor-truncated", (4, 5, None, False, False)),
    ("compacted-before-base-ok", (10, 2, 5, False, False)),
    ("missing-at-anchor", (10, 5, None, False, False)),
    ("hash-mismatch-at-anchor", (10, 5, None, True, False)),
    ("valid-anchor", (10, 5, None, True, True)),
    ("zero-anchor-noop", (None, 0, None, False, False)),
]

matrix(LEDGER, "ledger-anchor-checkpoint-verification", (
    "if (anchor && anchor.head_seq > 0) {",
    "if (!head || head.seq < anchor.head_seq) {",
    'code: "anchor_truncated",',
    "} else if (opts?.base && anchor.head_seq < opts.base.seq) {",
    'code: "anchor_missing",',
    'code: "anchor_hash_mismatch",',
), observable_rows(computed_rows(LANCHOR_ITEMS, ledger_anchor_check), ledger_anchor_check, LANCHOR_FAULTS),
    ledger_anchor_check, LANCHOR_FAULTS, gap=500)


def ledger_append_bounds(state, fault):
    max_entries, keep_entries = state
    if not isinstance(max_entries, int) or isinstance(max_entries, bool) or max_entries <= 0:
        return "err:invalid_ledger_max_entries"
    if not isinstance(keep_entries, int) or isinstance(keep_entries, bool) or keep_entries <= 0:
        return "err:invalid_ledger_keep_entries"
    if keep_entries >= max_entries and fault != "allow-keep-ge-max":
        return "err:invalid_ledger_keep_entries"
    return "ok"


LAP_FAULTS = ("allow-keep-ge-max",)
LAP_ITEMS = [
    ("keep-equals-max", (10, 10)),
    ("keep-gt-max", (10, 12)),
    ("default-4096-2048-ok", (4096, 2048)),
]

matrix(LEDGER, "ledger-append-compaction-bounds", (
    "const DEFAULT_LEDGER_MAX_CHAINED_ENTRIES = 4_096;",
    "const DEFAULT_LEDGER_COMPACTION_KEEP = 2_048;",
    'if (!Number.isInteger(maxEntries) || maxEntries <= 0) throw new Error("invalid_ledger_max_entries");',
    'if (!Number.isInteger(keepEntries) || keepEntries <= 0 || keepEntries >= maxEntries) throw new Error("invalid_ledger_keep_entries");',
), observable_rows(computed_rows(LAP_ITEMS, ledger_append_bounds), ledger_append_bounds, LAP_FAULTS),
    ledger_append_bounds, LAP_FAULTS, gap=14000)


# --- 7. pairingCredentials.ts: rotatePairingToken, explicitRevocation ---------

def rotate_token_guard(state, fault):
    seat_id, prev_tok, next_tok, seat_id_lines, current_tokens = state
    if not seat_id or not prev_tok or not next_tok or re.search(r"[\r\n\0]", next_tok):
        return "err:invalid"
    if re.search(r"[\r\n\0]", prev_tok) and fault != "allow-crlf-prev":
        return "err:invalid"
    if not _is_printable_ascii(next_tok, 4096):
        return "err:invalid"
    if re.search(r"['\"`#]", next_tok) and fault != "allow-shell-quote":
        return "err:invalid"
    if len(seat_id_lines) != 1 and fault != "allow-duplicate-seat-id":
        return "not_applicable"
    if seat_id_lines[0] != seat_id:
        return "not_applicable"
    if current_tokens and all(v == next_tok for v in current_tokens):
        return "already_rotated"
    if prev_tok not in current_tokens and fault != "rotate-without-prev":
        return "not_applicable"
    return "rotated"


ROT_FAULTS = ("allow-crlf-prev", "allow-shell-quote", "allow-duplicate-seat-id", "rotate-without-prev")
ROT_ITEMS = [
    ("prev-newline-rejected", ("s1", "old\ntok", "newtok", ("s1",), ("old\ntok",))),
    ("prev-cr-rejected", ("s1", "old\rtok", "newtok", ("s1",), ("old\rtok",))),
    ("prev-nul-rejected", ("s1", "old\x00tok", "newtok", ("s1",), ("old\x00tok",))),
    ("next-single-quote", ("s1", "old", "new'tok", ("s1",), ("old",))),
    ("next-double-quote", ("s1", "old", 'new"tok', ("s1",), ("old",))),
    ("next-backtick", ("s1", "old", "new`tok", ("s1",), ("old",))),
    ("next-hash", ("s1", "old", "new#tok", ("s1",), ("old",))),
    ("duplicate-seat-id-lines", ("s1", "old", "new", ("s1", "s1"), ("old",))),
    ("duplicate-conflicting-seat-id", ("s1", "old", "new", ("s2", "s1"), ("old",))),
    ("zero-seat-id-lines", ("s1", "old", "new", (), ("old",))),
    ("already-rotated-all-match", ("s1", "old", "new", ("s1",), ("new", "new"))),
    ("mixed-old-and-new-rotates", ("s1", "old", "new", ("s1",), ("old", "new"))),
    ("missing-prev-token", ("s1", "old", "new", ("s1",), ("other",))),
    ("happy-rotate", ("s1", "old", "new", ("s1",), ("old",))),
]

# Guard empty seat_id_lines safely
def rotate_token_guard_safe(state, fault):
    seat_id, prev_tok, next_tok, seat_id_lines, current_tokens = state
    if not seat_id or not prev_tok or not next_tok or re.search(r"[\r\n\0]", next_tok):
        return "err:invalid"
    if re.search(r"[\r\n\0]", prev_tok) and fault != "allow-crlf-prev":
        return "err:invalid"
    if not _is_printable_ascii(next_tok, 4096):
        return "err:invalid"
    if re.search(r"['\"`#]", next_tok) and fault != "allow-shell-quote":
        return "err:invalid"
    if len(seat_id_lines) != 1 and fault != "allow-duplicate-seat-id":
        return "not_applicable"
    if not seat_id_lines or seat_id_lines[-1] != seat_id:
        return "not_applicable"
    if current_tokens and all(v == next_tok for v in current_tokens):
        return "already_rotated"
    if prev_tok not in current_tokens and fault != "rotate-without-prev":
        return "not_applicable"
    return "rotated"


matrix(PAIRING_CRED, "pairing-rotate-token-guards", (
    "if (!seatId || !previousToken || !nextToken || /[\\r\\n\\0]/.test(nextToken)) throw new Error(\"invalid_pairing_token_rotation\");",
    "if (/[\\r\\n\\0]/.test(previousToken)) throw new Error(\"invalid_pairing_token_rotation\");",
    "if (!isPrintableAsciiText(nextToken, 4096)) throw new Error(\"invalid_pairing_token_rotation\");",
    "if (/['\"`#]/.test(nextToken)) throw new Error(\"invalid_pairing_token_rotation\");",
    "const seatIds = lines.filter((l) => l.key === \"MAPR_SEAT_ID\" && l.value !== undefined).map((l) => l.value);",
    "if (seatIds.length !== 1) return \"not_applicable\";",
    "if (values.get(\"MAPR_SEAT_ID\") !== seatId) return \"not_applicable\";",
    "if (currentTokens.length > 0 && currentTokens.every((value) => value === nextToken)) return \"already_rotated\";",
    "if (!currentTokens.includes(previousToken)) return \"not_applicable\";",
), observable_rows(computed_rows(ROT_ITEMS, rotate_token_guard_safe), rotate_token_guard_safe, ROT_FAULTS),
    rotate_token_guard_safe, ROT_FAULTS, gap=900)


EXPLICIT_REV_STRINGS = frozenset({
    "Helper token invalid",
    "Invalid token",
    "Inactive account",
    "User not found",
    "Account type mismatch",
    "revoked",
    "invalidated",
})


def explicit_revocation_guard(state, fault):
    status, body_kind, detail = state
    if status not in (401, 403):
        return True if fault == "allow-500" else False
    if body_kind == "array" and fault != "allow-array-body":
        return False
    if body_kind != "object":
        return False
    if isinstance(detail, str):
        return detail in EXPLICIT_REV_STRINGS
    if isinstance(detail, dict):
        return detail.get("code") in ("revoked", "invalidated")
    if isinstance(detail, tuple) and len(detail) == 2 and detail[0] == "code":
        return detail[1] in ("revoked", "invalidated")
    return False


EREV_FAULTS = ("allow-500", "allow-array-body")
EREV_ITEMS = [
    ("401-revoked", (401, "object", "revoked")),
    ("403-invalidated", (403, "object", "invalidated")),
    ("401-helper-invalid", (401, "object", "Helper token invalid")),
    ("401-code-revoked", (401, "object", ("code", "revoked"))),
    ("403-code-invalidated", (403, "object", ("code", "invalidated"))),
    ("401-array-body", (401, "array", "revoked")),
    ("403-array-body", (403, "array", "Invalid token")),
    ("500-revoked-not-explicit", (500, "object", "revoked")),
    ("429-revoked-not-explicit", (429, "object", "revoked")),
    ("401-unknown-detail", (401, "object", "temporary error")),
]

matrix(PAIRING_CRED, "pairing-explicit-revocation-array-guard", (
    "export function explicitRevocation(status: number, body: unknown): boolean {",
    'if ((status !== 401 && status !== 403) || !body || typeof body !== "object" || Array.isArray(body) || !("detail" in body)) return false;',
    'return ["Helper token invalid", "Invalid token", "Inactive account", "User not found", "Account type mismatch",',
    '(detail.code === "revoked" || detail.code === "invalidated"));',
), observable_rows(computed_rows(EREV_ITEMS, explicit_revocation_guard), explicit_revocation_guard, EREV_FAULTS),
    explicit_revocation_guard, EREV_FAULTS, gap=500)


# --- 8. roomHistorySync.ts: poisonCursorNs, bounds, tie fetch doubling --------

def poison_cursor_ns(state, fault):
    candidate_ns, page_max_ns, now_ms = state
    if not isinstance(now_ms, (int, float)) or now_ms != now_ms or now_ms in (float("inf"), float("-inf")):
        return "unsafe-advance" if (fault == "ignore-nonfinite-now" and candidate_ns is not None) else page_max_ns
    if candidate_ns is None:
        return page_max_ns
    if (candidate_ns // 1_000_000) - now_ms > MAX_HISTORY_CLOCK_SKEW_MS and fault != "ignore-future-skew":
        return page_max_ns
    if page_max_ns is None or candidate_ns >= page_max_ns:
        return candidate_ns
    return page_max_ns


POISON_FAULTS = ("ignore-nonfinite-now", "ignore-future-skew")
BASE_NOW_MS = 1_700_000_000_000
BASE_NOW_NS = BASE_NOW_MS * 1_000_000
POISON_ITEMS = [
    ("nan-now-holds-cursor", (BASE_NOW_NS + 1_000_000, BASE_NOW_NS, float("nan"))),
    ("inf-now-holds-cursor", (BASE_NOW_NS + 1_000_000, BASE_NOW_NS, float("inf"))),
    ("neginf-now-holds-cursor", (BASE_NOW_NS + 1_000_000, BASE_NOW_NS, float("-inf"))),
    ("nan-now-from-none", (BASE_NOW_NS, None, float("nan"))),
    ("future-skew-rejected", (BASE_NOW_NS + (MAX_HISTORY_CLOCK_SKEW_MS + 1) * 1_000_000, BASE_NOW_NS, BASE_NOW_MS)),
    ("exact-skew-accepted", (BASE_NOW_NS + MAX_HISTORY_CLOCK_SKEW_MS * 1_000_000, BASE_NOW_NS, BASE_NOW_MS)),
    ("in-range-advances", (BASE_NOW_NS + 10_000_000, BASE_NOW_NS, BASE_NOW_MS)),
    ("older-keeps-max", (BASE_NOW_NS - 10_000_000, BASE_NOW_NS, BASE_NOW_MS)),
    ("none-candidate-keeps", (None, BASE_NOW_NS, BASE_NOW_MS)),
]

matrix(HISTORY_SYNC, "history-sync-poison-cursor-nonfinite-now-guard", (
    "function poisonCursorNs(item: HistoryMessageLike, pageMaxNs: bigint | null, nowMs: number): bigint | null {",
    "if (!Number.isFinite(nowMs)) return pageMaxNs;",
    "const candidate = historyTimestampCandidateNs(item);",
    "if (candidate !== null && Number(candidate / 1_000_000n) - nowMs > MAX_HISTORY_CLOCK_SKEW_MS) return pageMaxNs;",
    "if (candidate === null) return pageMaxNs;",
    "return pageMaxNs === null || candidate >= pageMaxNs ? candidate : pageMaxNs;",
), observable_rows(computed_rows(POISON_ITEMS, poison_cursor_ns), poison_cursor_ns, POISON_FAULTS),
    poison_cursor_ns, POISON_FAULTS, gap=300)


def history_page_bounds(state, fault):
    page_limit, max_pages = state
    if not isinstance(page_limit, int) or isinstance(page_limit, bool) or page_limit < 1 or (page_limit > 500 and fault != "allow-huge-page"):
        return "err:invalid_history_page_limit"
    if not isinstance(max_pages, int) or isinstance(max_pages, bool) or max_pages < 1 or (max_pages > 100 and fault != "allow-huge-max-pages"):
        return "err:invalid_history_max_pages"
    return "ok"


HPB_FAULTS = ("allow-huge-page", "allow-huge-max-pages")
HPB_ITEMS = [
    ("limit-501", (501, 20)),
    ("limit-1000", (1000, 20)),
    ("pages-101", (200, 101)),
    ("pages-500", (200, 500)),
]

matrix(HISTORY_SYNC, "history-sync-page-bounds", (
    "function validateHistoryPageBounds(pageLimit: number, maxPages: number): void {",
    'if (!Number.isSafeInteger(pageLimit) || pageLimit < 1 || pageLimit > 500) throw new Error("invalid_history_page_limit");',
    'if (!Number.isSafeInteger(maxPages) || maxPages < 1 || maxPages > 100) throw new Error("invalid_history_max_pages");',
), observable_rows(computed_rows(HPB_ITEMS, history_page_bounds), history_page_bounds, HPB_FAULTS),
    history_page_bounds, HPB_FAULTS, gap=250)


def history_tie_fetch_step(state, fault):
    fetch_limit, page_limit, same_max = state
    if not same_max:
        return page_limit
    if fetch_limit >= MAX_HISTORY_TIE_FETCH_LIMIT:
        return "err:history_timestamp_tie_overflow" if fault != "wrap-overflow" else MAX_HISTORY_TIE_FETCH_LIMIT
    if fault == "linear-only":
        return min(MAX_HISTORY_TIE_FETCH_LIMIT, fetch_limit + 1)
    return min(MAX_HISTORY_TIE_FETCH_LIMIT, max(fetch_limit + 1, fetch_limit * 2))


HTIE_FAULTS = ("wrap-overflow", "linear-only")
HTIE_ITEMS = [
    ("double-200", (200, 200, True)),
    ("double-400", (400, 200, True)),
    ("cap-800-to-1000", (800, 200, True)),
    ("overflow-at-1000", (1000, 200, True)),
    ("double-10", (10, 10, True)),
]

matrix(HISTORY_SYNC, "history-sync-tie-fetch-doubling-overflow", (
    "const MAX_HISTORY_TIE_FETCH_LIMIT = 1_000;",
    "if (pageMaxNs !== null && prevMax === pageMaxNs) {",
    'if (fetchLimit >= MAX_HISTORY_TIE_FETCH_LIMIT) throw new Error("history_timestamp_tie_overflow");',
    "fetchLimit = Math.min(MAX_HISTORY_TIE_FETCH_LIMIT, Math.max(fetchLimit + 1, fetchLimit * 2));",
    "} else { fetchLimit = pageLimit; }",
), observable_rows(computed_rows(HTIE_ITEMS, history_tie_fetch_step), history_tie_fetch_step, HTIE_FAULTS),
    history_tie_fetch_step, HTIE_FAULTS, gap=14000)


# --- 9. runtime/config.ts: port, model URL whitespace, empty HUB_ROOM_ID ------

def normalize_owner_port(raw, fault):
    text = "8787" if raw is None else raw
    if not isinstance(text, str) or not re.match(r"^\d{1,5}$", text):
        return "err"
    port = int(text)
    if port < 1 or (port > 65_535 and fault != "allow-port-overflow"):
        return "err"
    if port == 0 and fault == "allow-port-zero":
        return "0"
    return str(port)


PORT_FAULTS = ("allow-port-overflow",)
PORT_ITEMS = [
    ("65536-rejected", "65536"),
    ("99999-rejected", "99999"),
    ("70000-rejected", "70000"),
]

matrix(RT_CONFIG, "runtime-config-owner-notes-port-bounds", (
    "export function normalizeOwnerNotesPort(raw: string | undefined): string {",
    'const text = raw === undefined ? "8787" : raw;',
    'if (!/^\\d{1,5}$/.test(text)) throw new Error("invalid_owner_notes_port");',
    "if (!Number.isSafeInteger(port) || port < 1 || port > 65_535) throw new Error(\"invalid_owner_notes_port\");",
), observable_rows(computed_rows(PORT_ITEMS, normalize_owner_port), normalize_owner_port, PORT_FAULTS),
    normalize_owner_port, PORT_FAULTS, gap=300)


def member_model_url_ws_guard(state, fault):
    raw_url, hub_room_id = state
    if raw_url:
        ascii_trimmed = re.sub(r"^ +| +$", "", raw_url)
        if raw_url.strip() != ascii_trimmed and fault != "use-unicode-trim":
            return "err:invalid_member_model_url"
        cleaned_url = raw_url.strip()
        if len(cleaned_url) > 2048 or re.search(r"[\s\\]", cleaned_url) or _has_hidden_id(raw_url):
            return "err:invalid_member_model_url"
    if fault == "keep-empty-room-id":
        resolved_room = hub_room_id
    else:
        resolved_room = hub_room_id if hub_room_id else None
    return ("ok", resolved_room)


CFG_FAULTS = ("use-unicode-trim", "keep-empty-room-id")
CFG_ITEMS = [
    ("nbsp-prefix-model-url", ("\u00a0https://api.example", "r1")),
    ("nbsp-suffix-model-url", ("https://api.example\u00a0", "r1")),
    ("ideographic-space-model-url", ("\u3000https://api.example", "r1")),
    ("tab-prefix-model-url", ("\thttps://api.example", "r1")),
    ("newline-suffix-model-url", ("https://api.example\n", "r1")),
    ("empty-hub-room-id-undef", ("https://api.example", "")),
    ("empty-hub-room-id-no-url", (None, "")),
    ("ascii-space-padded-ok", (" https://api.example ", "r1")),
]

matrix(RT_CONFIG, "runtime-config-model-url-and-hub-room-id-guards", (
    "if (env.MEMBER_MODEL_URL && env.MEMBER_MODEL_URL.trim() !== env.MEMBER_MODEL_URL.replace(/^ +| +$/g, \"\")) {",
    'throw new Error("invalid_member_model_url");',
    "HIDDEN_IDENTIFIER_RE.test(env.MEMBER_MODEL_URL ?? \"\")",
    "hubRoomId: env.HUB_ROOM_ID || undefined,",
), observable_rows(computed_rows(CFG_ITEMS, member_model_url_ws_guard), member_model_url_ws_guard, CFG_FAULTS),
    member_model_url_ws_guard, CFG_FAULTS, gap=1400)


# --- 10. runtime/maintenance.ts: dynamic auth signal, monotonic cp, timer -----

def reconciler_auth_abort_flow(state, fault):
    initial_aborted, after_expire_aborted, after_resend_aborted, changed, state_differs = state
    if initial_aborted:
        return "stop-before-expire"
    if after_expire_aborted and fault != "ignore-auth-after-expire":
        return "stop-after-expire"
    if after_resend_aborted and fault != "ignore-auth-after-resend":
        return "stop-after-resend"
    if changed > 0 and state_differs:
        return "emit-settled"
    return "done-silent"


REC_FAULTS = ("ignore-auth-after-expire", "ignore-auth-after-resend")
REC_ITEMS = [
    ("revoked-during-expire-emits", (False, True, False, 1, True)),
    ("revoked-during-expire-silent", (False, True, False, 0, False)),
    ("revoked-during-resend-emits", (False, False, True, 1, True)),
    ("revoked-during-resend-silent", (False, False, True, 0, False)),
]

matrix(RT_MAINT, "runtime-maint-consent-reconciler-auth-signal", (
    "const signal = deps.authorizationSignal?.();",
    "if (signal?.aborted) return;",
    "changed += await expireDue(deps.actionDeps);",
    "if (deps.authorizationSignal?.().aborted) return;",
    "changed += await resendPendingReceipts(deps.actionDeps);",
    "if (deps.authorizationSignal?.().aborted) return;",
    "if (changed > 0 && before !== deps.consentWorkState()) deps.emitConsentSettledWorkState();",
), observable_rows(computed_rows(REC_ITEMS, reconciler_auth_abort_flow), reconciler_auth_abort_flow, REC_FAULTS),
    reconciler_auth_abort_flow, REC_FAULTS, gap=500)


def checkpoint_seq_monotonic(state, fault):
    head_seq, last_uploaded, res_ok = state
    if not res_ok:
        return last_uploaded
    if fault == "overwrite-with-stale-seq":
        return head_seq
    if head_seq > last_uploaded:
        return head_seq
    return last_uploaded


CP_FAULTS = ("overwrite-with-stale-seq",)
CP_ITEMS = [
    ("stale-response-ignored", (3, 5, True)),
    ("older-seq-2-vs-10", (2, 10, True)),
    ("zero-vs-five", (0, 5, True)),
]

matrix(RT_MAINT, "runtime-maint-ledger-checkpoint-monotonic-seq", (
    "if (cloudSeatId && hubOrigin && deps.hubRoomId && currentHubToken && checkpoint.head_seq > lastUploadedCheckpointSeq) {",
    "if (checkpoint.head_seq > lastUploadedCheckpointSeq) {",
    "if (res.ok) lastUploadedCheckpointSeq = checkpoint.head_seq;",
), observable_rows(computed_rows(CP_ITEMS, checkpoint_seq_monotonic), checkpoint_seq_monotonic, CP_FAULTS),
    checkpoint_seq_monotonic, CP_FAULTS, gap=1400)


def maintenance_timer_lifetime(state, fault):
    has_signal, already_aborted, tick_while_aborted = state
    if has_signal and already_aborted and fault != "skip-initial-abort-clear":
        return "cleared-immediately"
    if has_signal and tick_while_aborted and fault != "skip-tick-abort-clear":
        return "cleared-on-tick"
    return "running"


TIMER_FAULTS = ("skip-initial-abort-clear", "skip-tick-abort-clear")
TIMER_ITEMS = [
    ("already-aborted-clears", (True, True, False)),
    ("already-aborted-with-tick", (True, True, True)),
    ("abort-before-tick-clears", (True, False, True)),
]

matrix(RT_MAINT, "runtime-maint-timer-lifetime-clear-interval", (
    "const timer = setInterval(() => {",
    "if (deps.lifetimeSignal?.aborted) {",
    "clearInterval(timer);",
    "return;",
    "if (deps.lifetimeSignal) {",
    "if (deps.lifetimeSignal.aborted) clearInterval(timer);",
    'else deps.lifetimeSignal.addEventListener("abort", () => clearInterval(timer), { once: true });',
), observable_rows(computed_rows(TIMER_ITEMS, maintenance_timer_lifetime), maintenance_timer_lifetime, TIMER_FAULTS),
    maintenance_timer_lifetime, TIMER_FAULTS, gap=1400)


# --- Cross-product invariants across Wave 183D modules ------------------------

def valid_hub_room_id(value, fault):
    if not isinstance(value, str):
        return False
    if value in (".", "..") and fault != "allow-dot":
        return False
    if len(value) == 0 or len(value) > 128:
        return False
    if re.search(r"[\x00-\x1f\x7f\s]", value):
        return False
    if _has_hidden_id(value) and fault != "allow-hidden":
        return False
    return True


VHR_FAULTS = ("allow-dot", "allow-hidden")
VHR_ITEMS = [
    ("dot", "."),
    ("dotdot", ".."),
    ("zwsp", "room\u200b1"),
    ("bom", "\ufeffroom"),
    ("cgj", "room\u034f"),
    ("hangul", "room\u3164"),
    ("soft-hyphen", "room\u00ad1"),
    ("halfwidth-filler", "room\uffa0"),
]

matrix(RT_CONFIG, "runtime-config-valid-hub-room-id", (
    "function validHubRoomId(value: string): boolean {",
    'if (value === "." || value === "..") return false;',
    "return value.length > 0 && value.length <= 128 && !/[\\x00-\\x1F\\x7F\\s]/u.test(value) && !HIDDEN_IDENTIFIER_RE.test(value);",
), observable_rows(computed_rows(VHR_ITEMS, valid_hub_room_id), valid_hub_room_id, VHR_FAULTS),
    valid_hub_room_id, VHR_FAULTS, gap=300)


def capabilities_cross_product(state, fault):
    has_mcp, has_watch, has_send, has_notify, mode = state
    raw = ",".join(c for c, on in (("mcp", has_mcp), ("watch", has_watch), ("send", has_send), ("notify", has_notify)) if on)
    return member_access((raw, mode), fault)


CPROD_FAULTS = ("allow-watch-without-cap", "allow-send-without-mcp")
CPROD_ITEMS = [
    (f"m{int(m)}-w{int(w)}-s{int(s)}-n{int(n)}-{mode}", (m, w, s, n, mode))
    for m, w, s, n, mode in product((False, True), (False, True), (False, True), (False, True), ("active", "watch"))
]

matrix(CAPS, "member-capabilities-full-boolean-lattice", (
    'const capabilities = ["mcp", "watch", "send", "notify"] as const;',
    'if (mode === "watch" && !caps.has("watch")) throw new Error("capability_denied:watch");',
    'if (caps.has("send") && !caps.has("mcp")) throw new Error("capability_denied:mcp");',
), observable_rows(computed_rows(CPROD_ITEMS, capabilities_cross_product), capabilities_cross_product, CPROD_FAULTS),
    capabilities_cross_product, CPROD_FAULTS, gap=1400)


def ledger_pair_invariant(state, fault):
    has_seq, has_prev, has_hash, chain_started = state
    seq = 1 if has_seq else None
    prev = "GENESIS" if has_prev else None
    ehash = GOOD_HASH if has_hash else None
    res = ledger_chain_field_classify((seq, prev, ehash, chain_started), None)
    if fault == "treat-partial-as-legacy" and res == "chain_fields_incomplete":
        return "legacy"
    return res


LPAIR_FAULTS = ("treat-partial-as-legacy",)
LPAIR_ITEMS = [
    (f"s{int(s)}-p{int(p)}-h{int(h)}-c{int(c)}", (s, p, h, c))
    for s, p, h, c in product((False, True), (False, True), (False, True), (False, True))
]

matrix(LEDGER, "ledger-chain-field-completeness-lattice", (
    "const hasSeq = Number.isSafeInteger(entry.seq);",
    'const hasPrev = typeof entry.prev_hash === "string";',
    'const hasHash = typeof entry.entry_hash === "string";',
    "if (hasSeq || hasPrev || hasHash || hasAnyChainField(entry)) {",
    'issues.push({ code: "chain_fields_incomplete", line, detail: "entry has some but not all chain fields" });',
), observable_rows(computed_rows(LPAIR_ITEMS, ledger_pair_invariant), ledger_pair_invariant, LPAIR_FAULTS),
    ledger_pair_invariant, LPAIR_FAULTS, gap=400)


def history_valid_message_id(state, fault):
    is_str, byte_len, has_hidden = state
    if not is_str:
        return False
    if byte_len <= 0 or (byte_len > 256 and fault != "allow-oversize-id"):
        return False
    if has_hidden and fault != "allow-hidden-id":
        return False
    return True


HVID_FAULTS = ("allow-oversize-id", "allow-hidden-id")
HVID_ITEMS = [
    (f"s{int(s)}-b{b}-h{int(h)}", (s, b, h))
    for s, b, h in product((True,), (1, 128, 256, 257, 512), (False, True))
]

matrix(HISTORY_SYNC, "history-sync-message-id-lattice", (
    "const MAX_HISTORY_MESSAGE_ID_BYTES = 256;",
    "function validHistoryMessageId(value: unknown): value is string {",
    'return typeof value === "string" && value.length > 0 &&',
    'Buffer.byteLength(value, "utf8") <= MAX_HISTORY_MESSAGE_ID_BYTES &&',
    "!HIDDEN_IDENTIFIER_RE.test(value);",
), observable_rows(computed_rows(HVID_ITEMS, history_valid_message_id), history_valid_message_id, HVID_FAULTS),
    history_valid_message_id, HVID_FAULTS, gap=300)


def pairing_explicit_revocation_lattice(state, fault):
    status, body_kind, detail = state
    return explicit_revocation_guard((status, body_kind, detail), fault)


PEREV_FAULTS = ("allow-500", "allow-array-body")
PEREV_ITEMS = [
    (f"st{st}-{bk}-{dname}", (st, bk, dval))
    for st, bk, (dname, dval) in product(
        (200, 400, 401, 403, 404, 429, 500, 503),
        ("object", "array"),
        (("revoked", "revoked"), ("invalidated", "invalidated"), ("helper", "Helper token invalid")),
    )
]

matrix(PAIRING_CRED, "pairing-explicit-revocation-status-lattice", (
    "export function explicitRevocation(status: number, body: unknown): boolean {",
    'if ((status !== 401 && status !== 403) || !body || typeof body !== "object" || Array.isArray(body) || !("detail" in body)) return false;',
), observable_rows(computed_rows(PEREV_ITEMS, pairing_explicit_revocation_lattice), pairing_explicit_revocation_lattice, PEREV_FAULTS),
    pairing_explicit_revocation_lattice, PEREV_FAULTS, gap=300)


def helper_up_parse_args_caps(state, fault):
    has_no_browser, browser_flag, has_caps, mode = state
    open_browser = (not has_no_browser) and (browser_flag != "false")
    if fault == "ignore-browser-false" and browser_flag == "false":
        open_browser = True
    pass_access = has_caps or (mode is not None)
    if fault == "drop-access" and pass_access:
        pass_access = False
    return (open_browser, pass_access)


UP_ARGS_FAULTS = ("ignore-browser-false", "drop-access")
UP_ARGS_ITEMS = [
    (f"nb{int(nb)}-bf-{bf}-cap{int(cap)}-m-{m}", (nb, bf, cap, m))
    for nb, bf, cap, m in product((False, True), ("true", "false"), (False, True), (None, "active", "watch"))
]

matrix(HELPER_UP, "helper-up-parse-args-browser-and-access", (
    "export function parseUpArgs(flags: Record<string, string>, env: NodeJS.ProcessEnv, homeDir: string): UpOptions {",
    'const openBrowser = flags["no-browser"] === undefined && flags.browser !== "false";',
    "...(caps !== undefined || mode !== undefined ? { access: memberAccess(caps, mode) } : {}) };",
), observable_rows(computed_rows(UP_ARGS_ITEMS, helper_up_parse_args_caps), helper_up_parse_args_caps, UP_ARGS_FAULTS),
    helper_up_parse_args_caps, UP_ARGS_FAULTS, gap=600)


def discover_checked_at_and_ready(state, fault):
    installed, has_version, version_valid = state
    if not installed:
        return ("not_installed", "未安装", None)
    if has_version and version_valid:
        return ("ready", "已安装，可直接接入", None if fault == "drop-valid-version" else "1.2.3")
    return ("ready", "已安装，可直接接入", "bad" if fault == "keep-bad-version" else None)


DREADY_FAULTS = ("drop-valid-version", "keep-bad-version")
DREADY_ITEMS = [
    (f"inst{int(i)}-hv{int(h)}-vv{int(v)}", (i, h, v))
    for i, h, v in product((True,), (True,), (True, False))
]

matrix(DISCOVER, "discover-sanitize-assistant-version-contract", (
    "function sanitizeDiscoveredAssistant(input: unknown): DiscoveredAssistant | null {",
    "const installed = raw.installed === true;",
    "if (!installed) return notInstalledAssistant(spec);",
    "return readyAssistant(spec, extractSemanticVersion(raw.version));",
), observable_rows(computed_rows(DREADY_ITEMS, discover_checked_at_and_ready), discover_checked_at_and_ready, DREADY_FAULTS),
    discover_checked_at_and_ready, DREADY_FAULTS, gap=300)


def executor_bounded_evidence_lattice(state, fault):
    num_str, num_non_str = state
    kept = min(num_str, 10) if fault != "uncapped-evidence" else num_str
    if fault == "keep-non-str-evidence":
        kept += num_non_str
    return kept


EBE_FAULTS = ("uncapped-evidence", "keep-non-str-evidence")
EBE_ITEMS = [
    (f"str{s}-non{n}", (s, n))
    for s, n in product((0, 3, 10, 11, 15), (1, 2))
]

matrix(EXECUTOR, "executor-evidence-type-and-count-lattice", (
    "if (Array.isArray(parsed.evidence)) {",
    'evidence = parsed.evidence.filter((item: any): item is string => typeof item === "string");',
    "evidence: evidence.slice(0, 10).map((e) => boundedModelText(e, 500)),",
), observable_rows(computed_rows(EBE_ITEMS, executor_bounded_evidence_lattice), executor_bounded_evidence_lattice, EBE_FAULTS),
    executor_bounded_evidence_lattice, EBE_FAULTS, gap=1200)


def maintenance_exclusive_lane(state, fault):
    lane_busy, aborted, access_mode, seat_unavail, rev_ready = state
    runs = []
    if access_mode == "active" and not seat_unavail and (not lane_busy or fault == "overlap-busy") and not aborted:
        runs.append("consent")
    if not lane_busy and not aborted:
        runs.append("ledger")
        runs.append("room-settings")
        if rev_ready:
            runs.append("revocations")
    return tuple(runs)


MLANE_FAULTS = ("overlap-busy",)
MLANE_ITEMS = [
    (f"busy-m-{m}-u{int(u)}-r{int(r)}", (True, False, m, u, r))
    for m, u, r in product(("active",), (False,), (False, True))
]

matrix(RT_MAINT, "runtime-maint-exclusive-lane-guard", (
    "const runExclusive = (lane: string, operation: () => Promise<void>, onError: (error: unknown) => void): void => {",
    "if (running.has(lane)) return;",
    "running.add(lane);",
    "if (!deps.lifetimeSignal?.aborted) return operation();",
    "running.delete(lane);",
), observable_rows(computed_rows(MLANE_ITEMS, maintenance_exclusive_lane), maintenance_exclusive_lane, MLANE_FAULTS),
    maintenance_exclusive_lane, MLANE_FAULTS, gap=600)


# --- Deep Wave 183D invariant matrices (same 10 allowed files) ---------------

# pairingCredentials.ts: assertSecurePairingEnvInfo
def pairing_env_info_guard(state, fault):
    is_file, mode_bits, size = state
    if not is_file:
        return "err:insecure_pairing_file"
    if (mode_bits & 0o077) != 0 and fault != "ignore-mode-bits":
        return "err:insecure_pairing_file"
    if size > MAX_PAIRING_ENV_BYTES and fault != "ignore-size-cap":
        return "err:pairing_file_too_large"
    return "ok"


PENV_FAULTS = ("ignore-mode-bits", "ignore-size-cap")
PENV_ITEMS = [
    (f"f{int(f)}-m{oct(m)}-s{s}", (f, m, s))
    for f, m, s in product((True,), (0o600, 0o640, 0o604, 0o644, 0o777), (0, MAX_PAIRING_ENV_BYTES, MAX_PAIRING_ENV_BYTES + 1))
]

matrix(PAIRING_CRED, "pairing-assert-secure-env-info", (
    "function assertSecurePairingEnvInfo(info: { isFile(): boolean; mode: number; size: number }): void {",
    'if (!info.isFile() || (info.mode & 0o077)) throw new Error("insecure_pairing_file");',
    'if (info.size > MAX_PAIRING_ENV_BYTES) throw new Error("pairing_file_too_large");',
), observable_rows(computed_rows(PENV_ITEMS, pairing_env_info_guard), pairing_env_info_guard, PENV_FAULTS),
    pairing_env_info_guard, PENV_FAULTS, gap=250)


# pairingCredentials.ts: samePairingEnvLock
def same_env_lock(state, fault):
    ltok, ldev, lino, rtok, rdev, rino = state
    if (ltok or rtok) and fault != "ignore-lock-token":
        return ltok == rtok
    if fault == "ignore-ino":
        return ldev == rdev
    return ldev == rdev and lino == rino


SLOCK_FAULTS = ("ignore-lock-token", "ignore-ino")
SLOCK_ITEMS = [
    ("tok-match", ("t1", 1, 2, "t1", 9, 9)),
    ("tok-mismatch-same-inode", ("t1", 1, 2, "t2", 1, 2)),
    ("one-tok-none-same-inode", ("t1", 1, 2, None, 1, 2)),
    ("no-tok-same-dev-ino", (None, 1, 2, None, 1, 2)),
    ("no-tok-diff-ino", (None, 1, 2, None, 1, 3)),
    ("no-tok-diff-dev", (None, 1, 2, None, 2, 2)),
]

matrix(PAIRING_CRED, "pairing-same-env-lock-identity", (
    "function samePairingEnvLock(left: PairingEnvLockIdentity, right: PairingEnvLockIdentity): boolean {",
    "if (left.token || right.token) return left.token === right.token;",
    "return left.dev === right.dev && left.ino === right.ino;",
), observable_rows(computed_rows(SLOCK_ITEMS, same_env_lock), same_env_lock, SLOCK_FAULTS),
    same_env_lock, SLOCK_FAULTS, gap=250)


# pairingCredentials.ts: clearRevokedPairing line filter
def clear_revoked_keep_line(state, fault):
    key, value_matches, owned_hash_matches = state
    if key in ("MAPR_SEAT_ID", "MAPR_AGENT_TOKEN", "HUB_TOKEN"):
        return False
    if key in ("HUB_ROOM_ID", "XMTP_GROUP_ID", "XMTP_ALLOW_GROUP_MEMBERS"):
        return True if fault == "keep-room-binding" else False
    if key in ("XMTP_WALLET_KEY", "XMTP_DB_ENCRYPTION_KEY"):
        if owned_hash_matches:
            return True if fault == "keep-owned-key" else False
        return False if fault == "drop-user-key" else True
    return True


CR_FAULTS = ("keep-room-binding", "keep-owned-key", "drop-user-key")
CR_ITEMS = [
    ("hub-room-id", ("HUB_ROOM_ID", True, False)),
    ("xmtp-group-id", ("XMTP_GROUP_ID", True, False)),
    ("xmtp-allow-members", ("XMTP_ALLOW_GROUP_MEMBERS", True, False)),
    ("owned-wallet-key", ("XMTP_WALLET_KEY", True, True)),
    ("user-wallet-key", ("XMTP_WALLET_KEY", True, False)),
    ("owned-db-key", ("XMTP_DB_ENCRYPTION_KEY", True, True)),
    ("user-db-key", ("XMTP_DB_ENCRYPTION_KEY", True, False)),
]

matrix(PAIRING_CRED, "pairing-clear-revoked-line-filter", (
    'const ownedKeys = ["XMTP_WALLET_KEY", "XMTP_DB_ENCRYPTION_KEY"];',
    'if (key === "HUB_ROOM_ID" || key === "XMTP_GROUP_ID" || key === "XMTP_ALLOW_GROUP_MEMBERS") return false;',
    "return !ownedKeys.includes(key) || ownedHash !== digest(value);",
    'key !== "MAPR_SEAT_ID" && key !== "MAPR_AGENT_TOKEN" && key !== "HUB_TOKEN"',
), observable_rows(computed_rows(CR_ITEMS, clear_revoked_keep_line), clear_revoked_keep_line, CR_FAULTS),
    clear_revoked_keep_line, CR_FAULTS, gap=25000)


# runtime/config.ts: validHubBindingOrigin
def valid_hub_binding_origin(state, fault):
    proto, has_user, has_pass, path_ok, has_query, has_hash, has_ws = state
    if proto not in ("https:", "http:") and fault != "allow-non-http":
        return False
    if (has_user or has_pass) and fault != "allow-userinfo":
        return False
    if not path_ok and fault != "allow-subpath":
        return False
    if (has_query or has_hash) and fault != "allow-query-hash":
        return False
    if has_ws:
        return False
    return True


VHBO_FAULTS = ("allow-non-http", "allow-userinfo", "allow-subpath", "allow-query-hash")
VHBO_ITEMS = [
    (f"{p}-u{int(u)}-pa{int(pa)}-po{int(po)}-q{int(q)}-h{int(h)}", (p, u, pa, po, q, h, False))
    for p, u, pa, po, q, h in product(
        ("https:", "ftp:"), (False, True), (False, True), (True, False), (False, True), (False,)
    )
]

matrix(RT_CONFIG, "runtime-config-valid-hub-binding-origin", (
    "function validHubBindingOrigin(value: string): boolean {",
    '(url.protocol === "https:" || url.protocol === "http:") &&',
    "!url.username &&",
    "!url.password &&",
    '(url.pathname === "/" || url.pathname === "") &&',
    "!url.search &&",
    "!url.hash",
), observable_rows(computed_rows(VHBO_ITEMS, valid_hub_binding_origin), valid_hub_binding_origin, VHBO_FAULTS),
    valid_hub_binding_origin, VHBO_FAULTS, gap=600)


# runtime/config.ts: XMTP_GROUP_ID_RE & participants fallback
GROUP_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/+=_-]{0,127}$")


def config_group_id_valid(val, fault):
    if not isinstance(val, str):
        return False
    if fault == "allow-leading-dot" and val.startswith("."):
        return True
    if fault == "no-len-cap" and len(val) > 128:
        return True
    return bool(GROUP_ID_RE.match(val))


GID_FAULTS = ("allow-leading-dot", "no-len-cap")
GID_ITEMS = [
    ("leading-dot", ".group1"),
    ("leading-dotdot", "..group"),
    ("len-129", "g" * 129),
    ("len-200", "a" * 200),
]

matrix(RT_CONFIG, "runtime-config-xmtp-group-id-regex", (
    "const XMTP_GROUP_ID_RE = /^[A-Za-z0-9][A-Za-z0-9._:/+=_-]{0,127}$/;",
    'if (env.XMTP_GROUP_ID && !XMTP_GROUP_ID_RE.test(env.XMTP_GROUP_ID)) throw new Error("invalid_xmtp_group_id");',
), observable_rows(computed_rows(GID_ITEMS, config_group_id_valid), config_group_id_valid, GID_FAULTS),
    config_group_id_valid, GID_FAULTS, gap=3000)


def config_participants_default(state, fault):
    has_list, mention_only = state
    if has_list:
        return "explicit"
    if mention_only and fault != "ignore-mention-only":
        return "empty"
    return "default-pair"


CPART_FAULTS = ("ignore-mention-only",)
matrix(RT_CONFIG, "runtime-config-participants-mention-only", (
    'const mentionOnly = env.XMTP_MENTION_ONLY === "1";',
    'participants: participants.length > 0 ? participants : mentionOnly ? [] : ["Codex", "Claude"],',
), observable_rows(
    computed_rows([("empty-mention-only", (False, True))], config_participants_default),
    config_participants_default, CPART_FAULTS,
), config_participants_default, CPART_FAULTS, gap=1400)


# helper/activitySync.ts: checkpoint upload gate
def activity_cp_upload_gate(state, fault):
    signed_ok, room_matches, signer_matches, stream_len_ok, seq_advances = state
    if not signed_ok:
        return False
    if not room_matches and fault != "skip-room-match":
        return False
    if not signer_matches and fault != "skip-signer-match":
        return False
    if not stream_len_ok and fault != "skip-stream-len":
        return False
    if not seq_advances and fault != "skip-seq-advance":
        return False
    return True


ACP_FAULTS = ("skip-room-match", "skip-signer-match", "skip-stream-len", "skip-seq-advance")
ACP_ITEMS = [
    (f"s{int(s)}-r{int(r)}-sg{int(sg)}-l{int(l)}-sq{int(sq)}", (s, r, sg, l, sq))
    for s, r, sg, l, sq in product((True,), (False, True), (False, True), (False, True), (False, True))
]

matrix(ACTIVITY_SYNC, "activity-sync-checkpoint-upload-gate", (
    "checkpointVerification.ok &&",
    "rawCp.room_id === rec.roomId &&",
    "rawCp.stream_id === ledgerSigner &&",
    "rawCp.stream_id.length > 0 &&",
    "rawCp.stream_id.length <= 64",
    "if (rawCp.head_seq > prevSeq) {",
), observable_rows(computed_rows(ACP_ITEMS, activity_cp_upload_gate), activity_cp_upload_gate, ACP_FAULTS),
    activity_cp_upload_gate, ACP_FAULTS, gap=300)


# helper/discoverAssistants.ts: validCheckedAt
CHECKED_AT_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,3})?Z$")


def discover_checked_at_valid(val, fault):
    if not isinstance(val, str):
        return False
    if len(val) > 32 and fault != "no-len-cap":
        return False
    if not CHECKED_AT_RE.match(val) and fault != "skip-regex":
        return False
    return True


CAT_FAULTS = ("no-len-cap", "skip-regex")
CAT_ITEMS = [
    ("valid-sec", "2026-12-19T00:00:00Z"),
    ("valid-ms", "2026-12-19T00:00:00.123Z"),
    ("offset-rejected", "2026-12-19T00:00:00+08:00"),
    ("nanos-rejected", "2026-12-19T00:00:00.123456Z"),
    ("space-sep-rejected", "2026-12-19 00:00:00Z"),
    ("empty-rejected", ""),
]

matrix(DISCOVER, "discover-valid-checked-at-format", (
    "const CHECKED_AT_RE = /^\\d{4}-\\d{2}-\\d{2}T\\d{2}:\\d{2}:\\d{2}(?:\\.\\d{1,3})?Z$/;",
    "function validCheckedAt(value: unknown): string | null {",
    'if (typeof value !== "string" || value.length > 32 || !CHECKED_AT_RE.test(value)) return null;',
), observable_rows(computed_rows(CAT_ITEMS, discover_checked_at_valid), discover_checked_at_valid, CAT_FAULTS),
    discover_checked_at_valid, CAT_FAULTS, gap=2500)


# helper/discoverAssistants.ts: childEnvPath separator & dedupe
def discover_env_path(state, fault):
    dirs, platform = state
    out = []
    seen = set()
    for d in dirs:
        if not d:
            continue
        if d in seen and fault != "keep-dupes":
            continue
        seen.add(d)
        out.append(d)
    if platform != "win32" and fault != "omit-unix-defaults":
        for d in ("/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin"):
            if d not in seen:
                seen.add(d)
                out.append(d)
    sep = ";" if platform == "win32" else ":"
    return sep.join(out)


CEP_FAULTS = ("keep-dupes", "omit-unix-defaults")
CEP_ITEMS = [
    ("linux-dedup", (("/usr/bin", "/usr/bin", "/custom/bin"), "linux")),
    ("darwin-empty", ((), "darwin")),
    ("win32-dedup", (("C:\\a", "C:\\a", "C:\\b"), "win32")),
    ("linux-skip-empty", (("", "/custom"), "linux")),
]

matrix(DISCOVER, "discover-child-env-path-dedupe", (
    "function childEnvPath(searchDirs: readonly string[], platform: NodeJS.Platform): string {",
    "if (!dir || seen.has(dir)) return;",
    'if (platform !== "win32") {',
    'for (const dir of ["/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin"]) push(dir);',
    'return dirs.join(platform === "win32" ? ";" : ":");',
), observable_rows(computed_rows(CEP_ITEMS, discover_env_path), discover_env_path, CEP_FAULTS),
    discover_env_path, CEP_FAULTS, gap=500)


# helper/up.ts: boundedConfigText
def bounded_config_text(state, fault):
    val, max_len, allow_empty = state
    if not isinstance(val, str):
        return False
    if not allow_empty and len(val) == 0 and fault != "allow-empty-always":
        return False
    if len(val) > max_len and fault != "ignore-max-len":
        return False
    if re.search(r"[\x00-\x1f\x7f]", val) and fault != "allow-ctrl":
        return False
    return True


BCT_FAULTS = ("allow-empty-always", "ignore-max-len", "allow-ctrl")
BCT_ITEMS = [
    ("empty-disallowed", ("", 64, False)),
    ("empty-allowed", ("", 64, True)),
    ("exact-max", ("a" * 64, 64, False)),
    ("over-max", ("a" * 65, 64, False)),
    ("ctrl-nul", ("a\x00b", 64, False)),
    ("ctrl-lf", ("a\nb", 64, False)),
    ("ctrl-del", ("a\x7fb", 64, False)),
    ("valid-text", ("hello", 64, False)),
]

matrix(HELPER_UP, "helper-up-bounded-config-text", (
    "function boundedConfigText(value: unknown, maxLength: number, allowEmpty = false): value is string {",
    'return typeof value === "string" && (allowEmpty || value.length > 0) && value.length <= maxLength && !/[\\u0000-\\u001f\\u007f]/.test(value);',
), observable_rows(computed_rows(BCT_ITEMS, bounded_config_text), bounded_config_text, BCT_FAULTS),
    bounded_config_text, BCT_FAULTS, gap=250)


# helper/up.ts: boundedRoomSettingsPayload
def bounded_room_settings_payload(state, fault):
    verbatim_ok, projected_exists, projected_ok = state
    if verbatim_ok:
        return "verbatim"
    if projected_exists and projected_ok and fault != "skip-projection":
        return "projected"
    return "error" if fault == "no-null-fallback" else "null"


BRSP_FAULTS = ("skip-projection", "no-null-fallback")
BRSP_ITEMS = [
    ("fits-verbatim", (True, True, True)),
    ("too-big-projected-fits", (False, True, True)),
    ("too-big-projected-too-big", (False, True, False)),
    ("too-big-no-projection", (False, False, False)),
]

matrix(HELPER_UP, "helper-up-bounded-room-settings-payload", (
    "if (roomSettingsStorageBytes(verbatim) <= MAX_HUB_ROOM_SETTINGS_BYTES) return verbatim;",
    "const projected = normalizedRoomSettingsProjection(settingsVersion, settingsJson);",
    "if (roomSettingsStorageBytes(bounded) <= MAX_HUB_ROOM_SETTINGS_BYTES) return bounded;",
    "return { settings_version: settingsVersion, settings_json: null };",
), observable_rows(computed_rows(BRSP_ITEMS, bounded_room_settings_payload), bounded_room_settings_payload, BRSP_FAULTS),
    bounded_room_settings_payload, BRSP_FAULTS, gap=300)


# helper/up.ts: restoreSeats & pause reconciliation
def helper_seat_pause_reconcile(state, fault):
    paused_at, paused_source, in_pause_set = state
    if in_pause_set:
        return ("paused", "local" if paused_source == "local" else "hub")
    if paused_at and paused_source == "local" and fault != "resume-local-pause":
        return ("paused", "local")
    if paused_at and paused_source != "local":
        return ("resumed", None)
    return ("running", None)


HPR_FAULTS = ("resume-local-pause",)
HPR_ITEMS = [
    ("local-pause-stays-paused", (True, "local", False)),
    ("local-pause-even-after-hub-clear", ("2026", "local", False)),
]

matrix(HELPER_UP, "helper-up-hub-resume-preserves-local-pause", (
    'if (!rec.pausedAt) rec.pausedAt = new Date().toISOString();',
    'if (rec.pausedSource !== "local") rec.pausedSource = "hub";',
    '} else if (rec.pausedAt && rec.pausedSource !== "local") {',
    "rec.pausedAt = null;",
    "rec.pausedSource = null;",
), observable_rows(computed_rows(HPR_ITEMS, helper_seat_pause_reconcile), helper_seat_pause_reconcile, HPR_FAULTS),
    helper_seat_pause_reconcile, HPR_FAULTS, gap=300)


# ledger.ts: parseLedgerBase
def parse_ledger_base_valid(state, fault):
    version, seq, hash_ok, signer_ok, sig_ok = state
    if version != 1 and fault != "allow-v2":
        return False
    if not isinstance(seq, int) or isinstance(seq, bool) or seq <= 0 or (seq > MAX_SAFE_INT and fault != "allow-unsafe-seq"):
        return False
    if not hash_ok and fault != "allow-bad-hash":
        return False
    if not signer_ok and fault != "allow-bad-signer":
        return False
    if not sig_ok and fault != "allow-bad-sig":
        return False
    return True


PLB_FAULTS = ("allow-v2", "allow-unsafe-seq", "allow-bad-hash", "allow-bad-signer", "allow-bad-sig")
PLB_ITEMS = [
    ("valid", (1, 10, True, True, True)),
    ("bad-version-2", (2, 10, True, True, True)),
    ("seq-zero", (1, 0, True, True, True)),
    ("seq-neg", (1, -1, True, True, True)),
    ("seq-unsafe", (1, MAX_SAFE_INT + 1, True, True, True)),
    ("bad-hash", (1, 10, False, True, True)),
    ("bad-signer", (1, 10, True, False, True)),
    ("bad-sig", (1, 10, True, True, False)),
]

matrix(LEDGER, "ledger-parse-base-signature-shape", (
    "function parseLedgerBase(value: unknown): LedgerBase | null {",
    "if (record.version !== 1 || !Number.isSafeInteger(seq) || (seq as number) <= 0",
    '|| typeof hash !== "string" || !/^[0-9a-f]{64}$/.test(hash)',
    '|| typeof signer !== "string" || !/^0x[0-9a-f]{40}$/.test(signer)',
    '|| typeof signature !== "string" || !/^0x[0-9a-f]+$/i.test(signature)) return null;',
), observable_rows(computed_rows(PLB_ITEMS, parse_ledger_base_valid), parse_ledger_base_valid, PLB_FAULTS),
    parse_ledger_base_valid, PLB_FAULTS, gap=500)


# ledger.ts: validLedgerEventShape
def valid_ledger_event_shape(state, fault):
    ts_ok, kind_len, all_nullable_ok = state
    if not ts_ok and fault != "allow-bad-ts":
        return False
    if (kind_len <= 0 or kind_len > 64) and fault != "allow-bad-kind-len":
        return False
    if not all_nullable_ok and fault != "allow-nonstring-field":
        return False
    return True


VLES_FAULTS = ("allow-bad-ts", "allow-bad-kind-len", "allow-nonstring-field")
VLES_ITEMS = [
    (f"ts{int(t)}-k{k}-f{int(f)}", (t, k, f))
    for t, k, f in product((False, True), (0, 1, 64, 65), (False, True))
]

matrix(LEDGER, "ledger-valid-event-shape-bounds", (
    "function validLedgerEventShape(record: LedgerEntry): boolean {",
    "if (strictIsoTimestampMs(record.at) === null) return false;",
    'if (typeof record.kind !== "string" || record.kind.length === 0 || record.kind.length > 64) return false;',
    'const nullableText = (value: unknown) => value === null || value === undefined || typeof value === "string";',
), observable_rows(computed_rows(VLES_ITEMS, valid_ledger_event_shape), valid_ledger_event_shape, VLES_FAULTS),
    valid_ledger_event_shape, VLES_FAULTS, gap=300)


# ledger.ts: processAlive
def ledger_process_alive(state, fault):
    pid, kill_outcome = state
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0 or pid > MAX_SAFE_INT:
        return False
    if kill_outcome == "ok":
        return True
    if kill_outcome == "EPERM":
        return False if fault == "eperm-as-dead" else True
    return False


PA_FAULTS = ("eperm-as-dead",)
PA_ITEMS = [
    ("pid-1-eperm", (1, "EPERM")),
    ("pid-999-eperm", (999, "EPERM")),
]

matrix(LEDGER, "ledger-process-alive-eperm", (
    "function processAlive(pid: number): boolean {",
    "if (!Number.isSafeInteger(pid) || pid <= 0) return false;",
    "process.kill(pid, 0);",
    'return Boolean(error && typeof error === "object" && "code" in error && error.code === "EPERM");',
), observable_rows(computed_rows(PA_ITEMS, ledger_process_alive), ledger_process_alive, PA_FAULTS),
    ledger_process_alive, PA_FAULTS, gap=300)


# roomHistorySync.ts: sentAtNs consistency & skew
def history_sent_at_ns_valid(state, fault):
    raw_kind, ms_matches, now_finite, skew_ms = state
    if raw_kind not in ("bigint", "safe_int", "digit_str", "undef"):
        return False
    if not ms_matches and fault != "ignore-ms-mismatch":
        return False
    if not now_finite and fault != "ignore-nonfinite-now":
        return False
    if skew_ms > MAX_HISTORY_CLOCK_SKEW_MS and fault != "ignore-skew":
        return False
    return True


HSNS_FAULTS = ("ignore-ms-mismatch", "ignore-nonfinite-now", "ignore-skew")
HSNS_ITEMS = [
    (f"{rk}-mm{int(mm)}-nf{int(nf)}-sk{sk}", (rk, mm, nf, sk))
    for rk, mm, nf, sk in product(
        ("bigint", "safe_int", "digit_str", "undef"),
        (False, True),
        (False, True),
        (0, MAX_HISTORY_CLOCK_SKEW_MS, MAX_HISTORY_CLOCK_SKEW_MS + 1),
    )
]

matrix(HISTORY_SYNC, "history-sync-sent-at-ns-consistency-lattice", (
    "function sentAtNs(item: HistoryMessageLike, nowMs: number): bigint {",
    "if (!Number.isFinite(ms) || ms < 0 || !Number.isFinite(nowMs) || BigInt(ms) !== wholeMs) {",
    'throw new Error("invalid_history_message_timestamp");',
    'if (Number(wholeMs) - nowMs > MAX_HISTORY_CLOCK_SKEW_MS) throw new Error("invalid_history_message_timestamp");',
), observable_rows(computed_rows(HSNS_ITEMS, history_sent_at_ns_valid), history_sent_at_ns_valid, HSNS_FAULTS),
    history_sent_at_ns_valid, HSNS_FAULTS, gap=1200)


# roomHistorySync.ts: checkHistoryPageOrder
def history_page_order_valid(state, fault):
    prev_ns, cur_ns = state
    if prev_ns is not None and cur_ns < prev_ns and fault != "allow-regression":
        return "err:invalid_history_message_order"
    return cur_ns


HPO_FAULTS = ("allow-regression",)
HPO_ITEMS = [
    ("regression-1", (100, 99)),
    ("regression-large", (1000, 0)),
    ("regression-neg", (1, 0)),
]

matrix(HISTORY_SYNC, "history-sync-check-page-order-monotonic", (
    "function checkHistoryPageOrder(previous: bigint | null, current: bigint): bigint {",
    'if (previous !== null && current < previous) throw new Error("invalid_history_message_order");',
    "return current;",
), observable_rows(computed_rows(HPO_ITEMS, history_page_order_valid), history_page_order_valid, HPO_FAULTS),
    history_page_order_valid, HPO_FAULTS, gap=200)


# capabilities.ts: non-ASCII whitespace & default-ignorable rejection
def cap_whitespace_reject(ch_repr, fault):
    ch = ch_repr
    if fault == "use-unicode-trim":
        return "ok" if ch.strip() == "" else "err"
    if _has_hidden_id(ch) and fault != "skip-hidden":
        return "err"
    trimmed = re.sub(r"^ +| +$", "", ch + "mcp")
    return "ok" if trimmed == "mcp" else "err"


CW_FAULTS = ("use-unicode-trim", "skip-hidden")
CW_ITEMS = [
    ("nbsp", "\u00a0"),
    ("bom", "\ufeff"),
    ("line-sep", "\u2028"),
    ("para-sep", "\u2029"),
    ("en-quad", "\u2000"),
    ("ideographic", "\u3000"),
    ("cgj", "\u034f"),
    ("hangul-choseong", "\u115f"),
    ("hangul-jungseong", "\u1160"),
    ("hangul-filler", "\u3164"),
    ("halfwidth-filler", "\uffa0"),
    ("tab", "\t"),
    ("cr", "\r"),
    ("lf", "\n"),
    ("vtab", "\x0b"),
    ("ff", "\x0c"),
]

matrix(CAPS, "member-capabilities-non-ascii-space-and-ignorable-reject", (
    'if (HIDDEN_IDENTIFIER_RE.test(raw)) throw new Error("unknown_capability");',
    'const trimmed = value.replace(/^ +| +$/g, "");',
    'if (!cap) throw new Error("unknown_capability");',
), observable_rows(computed_rows(CW_ITEMS, cap_whitespace_reject), cap_whitespace_reject, CW_FAULTS),
    cap_whitespace_reject, CW_FAULTS, gap=300)


# executor.ts: buildTaskPrompt round & teamConfig framing
def build_task_prompt_flags(state, fault):
    has_team_cfg, has_source, round_num = state
    parts = ["header"]
    if has_team_cfg and fault != "drop-team-block":
        parts.append("team")
    parts.append(f"round:{round_num}")
    parts.append("trustFrame:source" if (has_source or fault == "omit-default-source") else "trustFrame:unknown")
    return tuple(parts)


BTP_FAULTS = ("drop-team-block", "omit-default-source")
BTP_ITEMS = [
    ("team-with-source", (True, True, 1)),
    ("team-no-source", (True, False, 2)),
    ("no-team-no-source", (False, False, 3)),
]

matrix(EXECUTOR, "executor-build-task-prompt-trust-frame", (
    "export function buildTaskPrompt(task: TaskEnvelope, options?: {",
    "const teamBlock = teamConfigPromptBlock(options?.teamConfigMarkdown);",
    "...(teamBlock ? [teamBlock] : []),",
    "trustFrame(`任务目标：${task.goal}\\n验收标准：\\n${criteria}`,",
    'options?.source ?? { sender: "", role: "unknown", roomId: "", sentAt: "" }, options?.verifiedOwner),',
), observable_rows(computed_rows(BTP_ITEMS, build_task_prompt_flags), build_task_prompt_flags, BTP_FAULTS),
    build_task_prompt_flags, BTP_FAULTS, gap=500)


# --- Final Wave 183D cross-product invariant matrices ------------------------

# runtime/config.ts: bindGroupToHub preflight validation lattice
def bind_group_preflight(state, fault):
    room_ok, group_ok, token_ok, origin_ok = state
    if not room_ok and fault != "skip-room":
        return "err:invalid_hub_room_id"
    if not group_ok and fault != "skip-group":
        return "err:invalid_xmtp_group_id"
    if not token_ok and fault != "skip-token":
        return "err:invalid_hub_token"
    if not origin_ok and fault != "skip-origin":
        return "err:invalid_hub_base_url"
    return "post"


BGP_FAULTS = ("skip-room", "skip-group", "skip-token", "skip-origin")
BGP_ITEMS = [
    (f"r{int(r)}-g{int(g)}-t{int(t)}-o{int(o)}", (r, g, t, o))
    for r, g, t, o in product((False, True), (False, True), (False, True), (False, True))
]

matrix(RT_CONFIG, "runtime-config-bind-group-preflight-lattice", (
    "export async function bindGroupToHub(",
    'if (!validHubRoomId(hubRoomId)) throw new Error("invalid_hub_room_id");',
    'if (!XMTP_GROUP_ID_RE.test(groupId)) throw new Error("invalid_xmtp_group_id");',
    'if (!validHubBindingToken(hubToken)) throw new Error("invalid_hub_token");',
    'if (!validHubBindingOrigin(hubBaseUrl)) throw new Error("invalid_hub_base_url");',
), observable_rows(computed_rows(BGP_ITEMS, bind_group_preflight), bind_group_preflight, BGP_FAULTS),
    bind_group_preflight, BGP_FAULTS, gap=300)


# runtime/maintenance.ts: 30s tick dispatch lattice
def maint_tick_lanes(state, fault):
    aborted, access_mode, seat_unavail, rev_ready = state
    if aborted:
        return ("clear",) if fault != "tick-after-abort" else ("clear", "ledger", "room-settings")
    lanes = []
    if access_mode == "active" and not seat_unavail and fault != "skip-consent":
        lanes.append("consent")
    lanes.append("ledger")
    lanes.append("room-settings")
    if rev_ready and fault != "skip-revocations":
        lanes.append("revocations")
    return tuple(lanes)


MTICK_FAULTS = ("tick-after-abort", "skip-consent", "skip-revocations")
MTICK_ITEMS = [
    (f"ab{int(ab)}-m-{m}-u{int(u)}-r{int(r)}", (ab, m, u, r))
    for ab, m, u, r in product((False, True), ("active", "watch"), (False, True), (False, True))
]

matrix(RT_MAINT, "runtime-maint-timer-tick-dispatch-lattice", (
    "if (deps.lifetimeSignal?.aborted) {",
    "clearInterval(timer);",
    'if (deps.accessMode === "active" && !deps.seatUnavailable()) {',
    'runExclusive("consent",',
    'runExclusive("ledger",',
    '"room-settings",',
    'if (deps.revocationReady()) runExclusive("revocations",',
), observable_rows(computed_rows(MTICK_ITEMS, maint_tick_lanes), maint_tick_lanes, MTICK_FAULTS),
    maint_tick_lanes, MTICK_FAULTS, gap=700)


# ledger.ts: verifySequence full issue lattice
def ledger_seq_issue_lattice(state, fault):
    at_ok, at_mono, seq_ok, prev_ok, hash_ok = state
    issues = []
    if not at_ok:
        issues.append("invalid_timestamp")
    elif not at_mono and fault != "drop-ts-reg":
        issues.append("timestamp_regression")
    if not seq_ok and fault != "drop-seq-gap":
        issues.append("sequence_gap")
    if not prev_ok and fault != "drop-prev-mismatch":
        issues.append("prev_link_mismatch")
    if not hash_ok and fault != "drop-hash-mismatch":
        issues.append("entry_hash_mismatch")
    return tuple(issues)


LSIL_FAULTS = ("drop-ts-reg", "drop-seq-gap", "drop-prev-mismatch", "drop-hash-mismatch")
LSIL_ITEMS = [
    (f"at{int(a)}-mo{int(m)}-sq{int(s)}-pv{int(p)}-hs{int(h)}", (a, m, s, p, h))
    for a, m, s, p, h in product((False, True), (False, True), (False, True), (False, True), (False, True))
]

matrix(LEDGER, "ledger-verify-sequence-issue-lattice", (
    "if (atMs === null) {",
    'code: "invalid_timestamp"',
    'code: "timestamp_regression"',
    'code: "sequence_gap"',
    'code: "prev_link_mismatch"',
    'code: "entry_hash_mismatch"',
), observable_rows(computed_rows(LSIL_ITEMS, ledger_seq_issue_lattice), ledger_seq_issue_lattice, LSIL_FAULTS),
    ledger_seq_issue_lattice, LSIL_FAULTS, gap=500)


# ledger.ts: appendChainedLocked timestamp clamp & chain field stripping
def ledger_append_ts_clamp(state, fault):
    prev_at_ms, entry_at_ms = state
    if entry_at_ms is None:
        return "err:ledger_invalid_timestamp"
    if prev_at_ms is not None and entry_at_ms < prev_at_ms and fault != "allow-backwards-at":
        return prev_at_ms
    return entry_at_ms


LATC_FAULTS = ("allow-backwards-at",)
LATC_ITEMS = [
    ("backwards-1ms", (1000, 999)),
    ("backwards-1hr", (3600_000, 0)),
    ("backwards-10s", (50_000, 40_000)),
    ("backwards-day", (86_400_000, 1000)),
]

matrix(LEDGER, "ledger-append-monotonic-timestamp-clamp", (
    "const entryAtMs = strictIsoTimestampMs(entry.at);",
    "if (entryAtMs === null) {",
    'throw new Error("ledger_invalid_timestamp");',
    "if (prev.atMs !== undefined && entryAtMs < prev.atMs) {",
    "base.at = new Date(prev.atMs).toISOString();",
), observable_rows(computed_rows(LATC_ITEMS, ledger_append_ts_clamp), ledger_append_ts_clamp, LATC_FAULTS),
    ledger_append_ts_clamp, LATC_FAULTS, gap=500)


# roomHistorySync.ts: initial cursor rewind & 1ns overlap clamping
def history_after_ns_rewind(prior_ns, fault):
    if prior_ns is None:
        return None
    if fault == "no-rewind":
        return prior_ns
    rewound = prior_ns - 1
    if rewound < 0 and fault != "allow-negative-after-ns":
        return 0
    return rewound


HRW_FAULTS = ("no-rewind", "allow-negative-after-ns")
HRW_ITEMS = [
    ("zero-clamps-to-zero", 0),
    ("one-rewinds-to-zero", 1),
    ("ten-rewinds-to-9", 10),
    ("large-rewinds-by-1", 1_700_000_000_000_000_000),
]

matrix(HISTORY_SYNC, "history-sync-cursor-rewind-overlap-clamp", (
    "const prior = deps.inbox.syncCursor;",
    "let afterNs = prior ? BigInt(prior.sentAtNs) - 1n : undefined;",
    "if (afterNs !== undefined && afterNs < 0n) afterNs = 0n;",
), observable_rows(computed_rows(HRW_ITEMS, history_after_ns_rewind), history_after_ns_rewind, HRW_FAULTS),
    history_after_ns_rewind, HRW_FAULTS, gap=250)


# roomHistorySync.ts: skippedMalformed + restore gating
def history_item_outcome(state, fault):
    valid_id, poison_ts, already_seen, is_self, is_str, is_env, attach_only = state
    if poison_ts:
        return "skip-poison" if fault != "drop-poison-count" else "continue"
    if not valid_id:
        return "skip-bad-id" if fault != "drop-bad-id-count" else "continue"
    if already_seen:
        return "dedup"
    if is_self or not is_str or is_env or attach_only:
        return "ignore"
    return "restore"


HIO_FAULTS = ("drop-poison-count", "drop-bad-id-count")
HIO_ITEMS = [
    (f"id{int(v)}-p{int(p)}-s{int(s)}-self{int(sf)}", (v, p, s, sf, True, False, False))
    for v, p, s, sf in product((False, True), (False, True), (False, True), (False, True))
]

matrix(HISTORY_SYNC, "history-sync-item-skip-and-restore-lattice", (
    "if(!isPoisonTs(e))throw e;({pageMaxNs,pageMaxId}=notePoison(item,seenIds,pageMaxNs,pageMaxId,nowMs));skipped+=1;continue;",
    "if (!validMessageId) { skipped += 1; continue; }",
    "if (seenIds.has(item.id)) continue; seenIds.add(item.id);",
    'if (item.senderInboxId === deps.selfInboxId || typeof item.content !== "string" || deps.isEnvelope(item.content)) continue;',
    "if (extracted.hasAttachment && extracted.text.length === 0) continue;",
), observable_rows(computed_rows(HIO_ITEMS, history_item_outcome), history_item_outcome, HIO_FAULTS),
    history_item_outcome, HIO_FAULTS, gap=600)


# helper/up.ts: tokenNeedsRenewal 10-minute margin
TOKEN_MARGIN_MS = 10 * 60_000


def token_needs_renewal(state, fault):
    has_payload, has_exp_num, exp_ms, now_ms = state
    if not has_payload or not has_exp_num:
        return False
    margin = 0 if fault == "drop-margin" else TOKEN_MARGIN_MS
    return exp_ms <= now_ms + margin


TNR_FAULTS = ("drop-margin",)
TNR_ITEMS = [
    ("within-10m-renews", (True, True, 1_000_000 + 60_000, 1_000_000)),
    ("exact-10m-renews", (True, True, 1_000_000 + TOKEN_MARGIN_MS, 1_000_000)),
    ("at-9m59s-renews", (True, True, 1_000_000 + TOKEN_MARGIN_MS - 1_000, 1_000_000)),
    ("at-5m-renews", (True, True, 1_000_000 + 300_000, 1_000_000)),
    ("at-1ms-renews", (True, True, 1_000_000 + 1, 1_000_000)),
]

matrix(HELPER_UP, "helper-up-token-renewal-margin", (
    "const TOKEN_REFRESH_MARGIN_MS = 10 * 60_000;",
    "function tokenNeedsRenewal(token: string): boolean {",
    "claims.exp * 1000 <= Date.now() + TOKEN_REFRESH_MARGIN_MS);",
), observable_rows(computed_rows(TNR_ITEMS, token_needs_renewal), token_needs_renewal, TNR_FAULTS),
    token_needs_renewal, TNR_FAULTS, gap=1200)


# helper/up.ts: validateHelperConfig required fields & manualAgents cap
def validate_helper_cfg(state, fault):
    has_magic, fields_ok, manual_count, all_manual_ok = state
    if has_magic and fault != "allow-magic":
        return False
    if not fields_ok:
        return False
    if manual_count > 64 and fault != "no-manual-cap":
        return False
    if not all_manual_ok:
        return False
    return True


VHC_FAULTS = ("allow-magic", "no-manual-cap")
VHC_ITEMS = [
    ("magic-key-rejected", (True, True, 0, True)),
    ("magic-key-with-agents", (True, True, 5, True)),
    ("65-agents-rejected", (False, True, 65, True)),
    ("100-agents-rejected", (False, True, 100, True)),
]

matrix(HELPER_UP, "helper-up-validate-helper-config-caps", (
    "function validateHelperConfig(raw: unknown): HelperConfig {",
    'if (!raw || typeof raw !== "object" || Array.isArray(raw) || hasMagicObjectKey(raw)) throw new Error("helper_config_malformed");',
    "!Array.isArray(c.manualAgents) || c.manualAgents.length > 64 || !c.manualAgents.every(validManualAgent)) {",
), observable_rows(computed_rows(VHC_ITEMS, validate_helper_cfg), validate_helper_cfg, VHC_FAULTS),
    validate_helper_cfg, VHC_FAULTS, gap=500)


# pairingCredentials.ts: env lock UUID regex
LOCK_UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


def lock_token_valid(tok, fault):
    if fault == "accept-upper":
        return bool(re.match(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$", tok))
    if fault == "accept-empty":
        return tok == "" or bool(LOCK_UUID_RE.match(tok))
    return bool(LOCK_UUID_RE.match(tok))


LT_FAULTS = ("accept-upper", "accept-empty")
LT_ITEMS = [
    ("empty", ""),
    ("upper-uuid", "12345678-1234-1234-1234-1234567890AB"),
    ("mixed-uuid", "12345678-1234-abcd-1234-1234567890Ab"),
]

matrix(PAIRING_CRED, "pairing-env-lock-token-uuid-regex", (
    "const PAIRING_ENV_LOCK_TOKEN_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;",
    "if (PAIRING_ENV_LOCK_TOKEN_RE.test(text)) token = text;",
), observable_rows(computed_rows(LT_ITEMS, lock_token_valid), lock_token_valid, LT_FAULTS),
    lock_token_valid, LT_FAULTS, gap=900)


# helper/discoverAssistants.ts: formatAssistantDiscoveryReport version formatting
def format_report_line(state, fault):
    name, installed, version = state
    if not installed:
        return f"{name}：未安装"
    if version and fault != "omit-version":
        return f"{name}：已安装，可直接接入，版本 {version}"
    return f"{name}：已安装，可直接接入"


FRL_FAULTS = ("omit-version",)
FRL_ITEMS = [
    ("claude-ver", ("Claude Code", True, "1.0.0")),
    ("codex-ver", ("Codex", True, "2.3.4")),
    ("gemini-ver", ("Gemini CLI", True, "0.5.1")),
    ("devin-ver", ("Devin CLI", True, "3.0.0-beta.1")),
    ("cursor-ver", ("Cursor CLI", True, "1.2.3+build.9")),
]

matrix(DISCOVER, "discover-format-report-version-lines", (
    "export function formatAssistantDiscoveryReport(report: AssistantDiscoveryReport): string {",
    "const version = item.installed && item.version ? `，版本 ${item.version}` : \"\";",
    "lines.push(`${item.displayName}：${item.statusLabel}${version}`);",
), observable_rows(computed_rows(FRL_ITEMS, format_report_line), format_report_line, FRL_FAULTS),
    format_report_line, FRL_FAULTS, gap=300)


# helper/activitySync.ts: seatLedgerSigner key regex
PK_RE = re.compile(r"^0x[0-9a-fA-F]{64}$")


def signer_key_shape(key, fault):
    if fault == "allow-short":
        return isinstance(key, str) and key.startswith("0x")
    return isinstance(key, str) and bool(PK_RE.match(key))


SKS_FAULTS = ("allow-short",)
SKS_ITEMS = [
    ("short-hex", "0x1234"),
    ("len-63", "0x" + "a" * 63),
    ("len-65", "0x" + "a" * 65),
    ("missing-0x", "0" + "a" * 64),
]

matrix(ACTIVITY_SYNC, "activity-sync-seat-ledger-signer-key-format", (
    "const XMTP_PRIVATE_KEY_RE = /^0x[0-9a-fA-F]{64}$/;",
    "function seatLedgerSigner(seat: SeatRecord): string | null {",
    "if (!XMTP_PRIVATE_KEY_RE.test(seat.xmtpWalletKey)) return null;",
), observable_rows(computed_rows(SKS_ITEMS, signer_key_shape), signer_key_shape, SKS_FAULTS),
    signer_key_shape, SKS_FAULTS, gap=200)


def run_checks(*, mutate: bool = False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
