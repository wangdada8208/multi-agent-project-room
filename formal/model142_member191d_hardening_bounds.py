"""Bounded Wave 191D xmtp-member hardening contracts (model142).

Anchors only already-merged production files from Wave 191D (9228d72) on origin/main,
zero overlap with open PRs (#597/#598/#600/#601/#602):

- workers/xmtp-member/src/activity.ts
- workers/xmtp-member/src/calendar.ts
- workers/xmtp-member/src/canonical.ts
- workers/xmtp-member/src/capabilities.ts
- workers/xmtp-member/src/configWrite/controlChars.ts
- workers/xmtp-member/src/configWrite/remove.ts
- workers/xmtp-member/src/connectSdk.ts
- workers/xmtp-member/src/helper/agentScanCache.ts
- workers/xmtp-member/src/helper/displayName.ts
- workers/xmtp-member/src/helper/errorBoundary.ts
- workers/xmtp-member/src/helper/knownAgents.ts
- workers/xmtp-member/src/helper/reporterLimits.ts
- workers/xmtp-member/src/helper/up.ts
- workers/xmtp-member/src/hubHttp.ts

All family IDs use the unique prefix ``m142_`` to avoid collisions.
"""

from collections import defaultdict
from itertools import product

from model126_backend178b_delivery_routine_share_bounds import register_matrix

MODEL = "wave205a-member191d-hardening-bounds"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []

ACTIVITY = "workers/xmtp-member/src/activity.ts"
CALENDAR = "workers/xmtp-member/src/calendar.ts"
CANONICAL = "workers/xmtp-member/src/canonical.ts"
CAPABILITIES = "workers/xmtp-member/src/capabilities.ts"
CTRL_CHARS = "workers/xmtp-member/src/configWrite/controlChars.ts"
CFG_REMOVE = "workers/xmtp-member/src/configWrite/remove.ts"
CONNECT_SDK = "workers/xmtp-member/src/connectSdk.ts"
SCAN_CACHE = "workers/xmtp-member/src/helper/agentScanCache.ts"
DISPLAY_NAME = "workers/xmtp-member/src/helper/displayName.ts"
ERROR_BOUNDARY = "workers/xmtp-member/src/helper/errorBoundary.ts"
KNOWN_AGENTS = "workers/xmtp-member/src/helper/knownAgents.ts"
REPORTER_LIMITS = "workers/xmtp-member/src/helper/reporterLimits.ts"
HELPER_UP = "workers/xmtp-member/src/helper/up.ts"
HUB_HTTP = "workers/xmtp-member/src/hubHttp.ts"


def matrix(path, family, fragments, rows, evaluate, faults, *, gap=1500):
    register_matrix(CHECKS, SOURCE_ANCHORS, path, family, fragments, rows, evaluate, faults, gap=gap)


def observable_rows(rows, evaluate, faults):
    for name, state, expected in rows:
        if any(evaluate(state, fault) != expected for fault in faults):
            yield name, state, expected


def computed_rows(items, evaluate):
    for name, state in items:
        yield name, state, evaluate(state, None)


# ==============================================================================
# 1. workers/xmtp-member/src/activity.ts
# ==============================================================================

def _act_checkpoint_payload_model(state, fault):
    now_ok, room_ok, stream_ok, seq_ok, hash_ok, count_ok = state
    if not now_ok and fault != "skip-now":
        return "reject_now"
    if not room_ok and fault != "skip-room":
        return "reject_room"
    if not stream_ok and fault != "skip-stream":
        return "reject_stream"
    if not seq_ok and fault != "skip-seq":
        return "reject_seq"
    if not hash_ok and fault != "skip-hash":
        return "reject_hash"
    if not count_ok and fault != "skip-count":
        return "reject_count"
    return "valid"


ACT_CP_FAULTS = ("skip-now", "skip-room", "skip-stream", "skip-seq", "skip-hash", "skip-count")
ACT_CP_ITEMS = [
    (f"n{int(n)}-r{int(r)}-s{int(s)}-q{int(q)}-h{int(h)}-c{int(c)}", (n, r, s, q, h, c))
    for n, r, s, q, h, c in product((False, True), repeat=6)
    if (int(not n) + int(not r) + int(not s) + int(not q) + int(not h) + int(not c)) <= 1
]
ACT_CP_ITEMS += [
    ("bad-room-and-hash", (True, False, True, True, False, True)),
    ("bad-seq-and-count", (True, True, True, False, True, False)),
]

matrix(ACTIVITY, "m142_act_checkpoint_payload_valid", (
    "export const HUB_POSTGRES_INTEGER_MAX = 2_147_483_647;",
    "function checkpointPayloadInputValid(input: {",
    "(input.now === undefined || (input.now instanceof Date && Number.isFinite(input.now.getTime()))) &&",
    "checkpointTextValid(input.room_id, 36) &&",
    "checkpointTextValid(input.stream_id, 64) &&",
    "checkpointIntegerValid(input.head_seq) &&",
    "/^[0-9a-f]{64}$/.test(input.head_hash) &&",
    "checkpointIntegerValid(input.entry_count)",
), observable_rows(computed_rows(ACT_CP_ITEMS, _act_checkpoint_payload_model), _act_checkpoint_payload_model, ACT_CP_FAULTS),
    _act_checkpoint_payload_model, ACT_CP_FAULTS, gap=900)


def _act_signed_checkpoint_model(state, fault):
    exact_keys, version_one, hash_ok, signer_ok, sig_ok, ts_ok = state
    if not exact_keys and fault != "skip-keys":
        return "malformed_keys"
    if not version_one and fault != "skip-version":
        return "malformed_version"
    if not hash_ok and fault != "skip-hash":
        return "malformed_hash"
    if not signer_ok and fault != "skip-signer":
        return "malformed_signer"
    if not sig_ok and fault != "skip-sig":
        return "malformed_sig"
    if not ts_ok and fault != "skip-ts":
        return "malformed_ts"
    return "signed_ok"


ACT_SC_FAULTS = ("skip-keys", "skip-version", "skip-hash", "skip-signer", "skip-sig", "skip-ts")
ACT_SC_ITEMS = [
    (f"k{int(k)}-v{int(v)}-h{int(h)}-a{int(a)}-g{int(g)}-t{int(t)}", (k, v, h, a, g, t))
    for k, v, h, a, g, t in product((False, True), repeat=6)
    if (int(not k) + int(not v) + int(not h) + int(not a) + int(not g) + int(not t)) <= 1
]

matrix(ACTIVITY, "m142_act_signed_checkpoint_gate", (
    "export function isSignedLedgerCheckpoint(value: unknown): value is SignedLedgerCheckpoint {",
    "Object.keys(v).length === HubSignedCheckpointFields.length &&",
    "v.version === 1 &&",
    "/^[0-9a-f]{64}$/.test(v.head_hash) &&",
    "isAddress(v.signer) &&",
    "/^0x[0-9a-fA-F]{130}$/.test(v.signature) &&",
    "checkpointTimestampValid(v.created_at)",
), observable_rows(computed_rows(ACT_SC_ITEMS, _act_signed_checkpoint_model), _act_signed_checkpoint_model, ACT_SC_FAULTS),
    _act_signed_checkpoint_model, ACT_SC_FAULTS, gap=900)


def _act_verify_checkpoint_model(state, fault):
    is_signed, has_expected, signer_match, sig_valid = state
    if not is_signed and fault != "skip-shape":
        return "malformed"
    if has_expected and not signer_match and fault != "skip-signer":
        return "wrong_signer"
    if not sig_valid and fault != "skip-sig":
        return "bad_signature"
    return "ok"


ACT_VC_FAULTS = ("skip-shape", "skip-signer", "skip-sig")
ACT_VC_ITEMS = [
    (f"s{int(s)}-e{int(e)}-m{int(m)}-v{int(v)}", (s, e, m, v))
    for s, e, m, v in product((False, True), repeat=4)
    if (e or m)
]

matrix(ACTIVITY, "m142_act_verify_checkpoint_outcome", (
    "export async function verifyLedgerCheckpoint(",
    'if (!isSignedLedgerCheckpoint(checkpoint)) return { ok: false, reason: "malformed" };',
    "if (expectedSigner && checkpoint.signer !== expectedSigner.toLowerCase()) {",
    'return { ok: false, reason: "wrong_signer" };',
    'return valid ? { ok: true, signer: checkpoint.signer } : { ok: false, reason: "bad_signature" };',
), observable_rows(computed_rows(ACT_VC_ITEMS, _act_verify_checkpoint_model), _act_verify_checkpoint_model, ACT_VC_FAULTS),
    _act_verify_checkpoint_model, ACT_VC_FAULTS, gap=1200)


def _act_safe_event_redlines_model(state, fault):
    magic_key, forbidden_key, actor_ok, now_ok, bounds_ok = state
    if magic_key and fault != "skip-magic":
        return "reject_magic"
    if forbidden_key and fault != "skip-forbidden":
        return "reject_forbidden"
    if not actor_ok and fault != "skip-actor":
        return "reject_actor"
    if not now_ok and fault != "skip-now":
        return "reject_now"
    if not bounds_ok and fault != "skip-bounds":
        return "reject_bounds"
    return "accept_event"


ACT_ER_FAULTS = ("skip-magic", "skip-forbidden", "skip-actor", "skip-now", "skip-bounds")
ACT_ER_ITEMS = [
    (f"mg{int(mg)}-fk{int(fk)}-ak{int(ak)}-nw{int(nw)}-bk{int(bk)}", (mg, fk, ak, nw, bk))
    for mg, fk, ak, nw, bk in product((False, True), repeat=5)
]

matrix(ACTIVITY, "m142_act_safe_event_redlines", (
    "assertNoExtraForbiddenKeys(input as unknown as Record<string, unknown>);",
    "if (FORBIDDEN_ACTIVITY_KEYS.has(key)) {",
    "if (!ACTOR_KINDS.has(input.actor_kind)) {",
    "if (!(now instanceof Date) || !Number.isFinite(now.getTime()))",
    "assertHubSafeActivityBounds(event);",
    "function assertNoExtraForbiddenKeys(input: Record<string, unknown>): void {",
), observable_rows(computed_rows(ACT_ER_ITEMS, _act_safe_event_redlines_model), _act_safe_event_redlines_model, ACT_ER_FAULTS),
    _act_safe_event_redlines_model, ACT_ER_FAULTS, gap=8500)


def _act_query_filter_model(state, fault):
    range_ok, actor_ok, array_cap_ok, closed_ok, limit_ok = state
    if not range_ok and fault != "skip-range":
        return "invalid_time_range"
    if not actor_ok and fault != "skip-actor":
        return "invalid_actor"
    if (not array_cap_ok or not closed_ok) and fault != "skip-filter":
        return "invalid_activity_filter"
    if not limit_ok and fault != "skip-limit":
        return "invalid_limit"
    return "query_ok"


ACT_QF_FAULTS = ("skip-range", "skip-actor", "skip-filter", "skip-limit")
ACT_QF_ITEMS = [
    (f"rg{int(rg)}-ak{int(ak)}-ac{int(ac)}-cl{int(cl)}-lm{int(lm)}", (rg, ak, ac, cl, lm))
    for rg, ak, ac, cl, lm in product((False, True), repeat=5)
]

matrix(ACTIVITY, "m142_act_query_filter_bounds", (
    "const MAX_ACTIVITY_FILTER_VALUES = 32;",
    "const MAX_ACTIVITY_QUERY_LIMIT = 5000;",
    'if (sinceMs !== undefined && untilMs !== undefined && sinceMs > untilMs) throw new Error("invalid_time_range");',
    'hasUnicodeControlText(filter.actor)',
    "!activityFilterArrayOk(filter?.kind) ||",
    "!activityFilterValuesOk(filter?.status, LOCAL_ACTIVITY_STATUSES)",
    '(!Number.isInteger(filter.limit) || filter.limit < 0 || filter.limit > MAX_ACTIVITY_QUERY_LIMIT)',
), observable_rows(computed_rows(ACT_QF_ITEMS, _act_query_filter_model), _act_query_filter_model, ACT_QF_FAULTS),
    _act_query_filter_model, ACT_QF_FAULTS, gap=1200)


# ==============================================================================
# 2. workers/xmtp-member/src/calendar.ts
# ==============================================================================

def _cal_valid_event_model(state, fault):
    plain_obj, allowed_keys, ts_ok, end_gt_start, text_clean, attendees_ok = state
    if not plain_obj and fault != "skip-obj":
        return "reject_obj"
    if not allowed_keys and fault != "skip-keys":
        return "reject_keys"
    if (not ts_ok or not end_gt_start) and fault != "skip-range":
        return "reject_range"
    if not text_clean and fault != "skip-text":
        return "reject_text"
    if not attendees_ok and fault != "skip-attendees":
        return "reject_attendees"
    return "event_ok"


CAL_VE_FAULTS = ("skip-obj", "skip-keys", "skip-range", "skip-text", "skip-attendees")
CAL_VE_ITEMS = [
    (f"o{int(o)}-k{int(k)}-t{int(t)}-e{int(e)}-x{int(x)}-a{int(a)}", (o, k, t, e, x, a))
    for o, k, t, e, x, a in product((False, True), repeat=6)
    if (int(not o) + int(not k) + int(not t) + int(not e) + int(not x) + int(not a)) <= 1
    or (o and k and t and not e and not x and a)
]

matrix(CALENDAR, "m142_cal_valid_event_contract", (
    "const CALENDAR_TITLE_MAX_CHARS = 200;",
    "const CALENDAR_NOTES_MAX_CHARS = 500;",
    "const CALENDAR_ATTENDEE_MAX_CHARS = 254;",
    "const CALENDAR_ATTENDEES_MAX_COUNT = 20;",
    "if (!event || typeof event !== \"object\" || Array.isArray(event)) return false;",
    "if (start === null || end === null || end <= start) return false;",
    "if (!Object.hasOwn(record.attendees, i)) return false;",
), observable_rows(computed_rows(CAL_VE_ITEMS, _cal_valid_event_model), _cal_valid_event_model, CAL_VE_FAULTS),
    _cal_valid_event_model, CAL_VE_FAULTS, gap=900)


def _cal_freebusy_model(state, fault):
    events_array, range_valid, overlap_ok, under_cap, before_from, after_to = state
    if not events_array and fault != "skip-array":
        return "err_events"
    if not range_valid and fault != "skip-range":
        return "err_range"
    if not overlap_ok:
        return "empty_busy"
    if not under_cap and fault != "skip-cap":
        return "err_overflow"
    s = "clamped_from" if (before_from and fault != "skip-clamp-from") else "raw_start"
    e = "clamped_to" if (after_to and fault != "skip-clamp-to") else "raw_end"
    return f"{s}:{e}"


CAL_FB_FAULTS = ("skip-array", "skip-range", "skip-cap", "skip-clamp-from", "skip-clamp-to")
CAL_FB_ITEMS = [
    (f"ea{int(ea)}-rv{int(rv)}-ov{int(ov)}-uc{int(uc)}-bf{int(bf)}-at{int(at)}", (ea, rv, ov, uc, bf, at))
    for ea, rv, ov, uc, bf, at in product((False, True), repeat=6)
    if (ea and rv and ov and uc)
    or (not ea and rv and ov and uc and not bf and not at)
    or (ea and not rv and ov and uc and not bf and not at)
    or (ea and rv and ov and not uc and not bf and not at)
]

matrix(CALENDAR, "m142_cal_freebusy_clamp_overflow", (
    'if (!Array.isArray(events)) throw new Error("invalid_calendar_events");',
    'if (!isDateRange(range)) throw new Error("invalid_calendar_range");',
    "if (overlapping.length > MAX_BUSY_SLOTS) throw new Error(\"calendar_busy_overflow\");",
    "Math.max(x.s, from)",
    "Math.min(x.e, to)",
    'scope: "calendar.free_busy",',
), observable_rows(computed_rows(CAL_FB_ITEMS, _cal_freebusy_model), _cal_freebusy_model, CAL_FB_FAULTS),
    _cal_freebusy_model, CAL_FB_FAULTS, gap=900)


# ==============================================================================
# 3. workers/xmtp-member/src/canonical.ts
# ==============================================================================

def _canon_container_model(state, fault):
    depth_ok, not_cyclic, budget_ok, not_bigint, array_cap_ok, defined_root = state
    if not not_bigint and fault != "skip-bigint":
        return "err_bigint"
    if not defined_root and fault != "skip-defined":
        return "err_undefined"
    if not array_cap_ok and fault != "skip-array-cap":
        return "err_array_cap"
    if not depth_ok and fault != "skip-depth":
        return "err_depth"
    if not not_cyclic and fault != "skip-cycle":
        return "err_cycle"
    if not budget_ok and fault != "skip-budget":
        return "err_budget"
    return "serialized"


CANON_C_FAULTS = ("skip-bigint", "skip-defined", "skip-array-cap", "skip-depth", "skip-cycle", "skip-budget")
CANON_C_ITEMS = [
    (f"d{int(d)}-nc{int(nc)}-b{int(b)}-nb{int(nb)}-ac{int(ac)}-dr{int(dr)}", (d, nc, b, nb, ac, dr))
    for d, nc, b, nb, ac, dr in product((False, True), repeat=6)
    if (int(not d) + int(not nc) + int(not b) + int(not nb) + int(not ac) + int(not dr)) <= 1
]

matrix(CANONICAL, "m142_canon_container_guards", (
    "const MAX_CANONICAL_DEPTH = 32;",
    "const MAX_CANONICAL_ARRAY_ITEMS = 4096;",
    "const MAX_CANONICAL_NODES = 8192;",
    "if (depth >= MAX_CANONICAL_DEPTH) unsupportedCanonicalValue();",
    "if (ancestry.has(container)) unsupportedCanonicalValue();",
    "if (budget.nodes < 0) unsupportedCanonicalValue();",
    'if (typeof value === "bigint") unsupportedCanonicalValue();',
    "if (value.length > MAX_CANONICAL_ARRAY_ITEMS) unsupportedCanonicalValue();",
    'if (serialized === undefined) throw new Error("canonical_json_unsupported");',
), observable_rows(computed_rows(CANON_C_ITEMS, _canon_container_model), _canon_container_model, CANON_C_FAULTS),
    _canon_container_model, CANON_C_FAULTS, gap=1400)


def _canon_params_shape_model(state, fault):
    is_obj, depth_ok, nodes_ok, array_ok, keys_ok = state
    if not is_obj and fault != "skip-obj":
        return "reject_root"
    if not depth_ok and fault != "skip-depth":
        return "reject_depth"
    if not nodes_ok and fault != "skip-nodes":
        return "reject_nodes"
    if not array_ok and fault != "skip-array":
        return "reject_array"
    if not keys_ok and fault != "skip-keys":
        return "reject_keys"
    return "shape_ok"


CANON_P_FAULTS = ("skip-obj", "skip-depth", "skip-nodes", "skip-array", "skip-keys")
CANON_P_ITEMS = [
    (f"o{int(o)}-d{int(d)}-n{int(n)}-a{int(a)}-k{int(k)}", (o, d, n, a, k))
    for o, d, n, a, k in product((False, True), repeat=5)
]

matrix(CANONICAL, "m142_canon_params_shape_bounds", (
    "export const MAX_PARAM_DEPTH = 8;",
    "export const MAX_PARAM_KEYS = 128;",
    "const MAX_PARAM_ARRAY = 200;",
    "if (!value || typeof value !== \"object\" || Array.isArray(value)) return false;",
    "if (depth > MAX_PARAM_DEPTH) return false;",
    "if (--nodes.left < 0) return false;",
    "if (value.length > MAX_PARAM_ARRAY) return false;",
    "if (budget.keys < 0) return false;",
), observable_rows(computed_rows(CANON_P_ITEMS, _canon_params_shape_model), _canon_params_shape_model, CANON_P_FAULTS),
    _canon_params_shape_model, CANON_P_FAULTS, gap=600)


# ==============================================================================
# 4. workers/xmtp-member/src/capabilities.ts
# ==============================================================================

def _cap_member_access_model(state, fault):
    raw_ok, no_hidden, caps_known, mode_ok, watch_ok, send_ok = state
    if (not raw_ok or not no_hidden or not caps_known) and fault != "skip-cap-parse":
        return "unknown_capability"
    if not mode_ok and fault != "skip-mode":
        return "invalid_response_mode"
    if not watch_ok and fault != "skip-watch":
        return "denied_watch"
    if not send_ok and fault != "skip-send-mcp":
        return "denied_mcp"
    return "access_ok"


CAP_FAULTS = ("skip-cap-parse", "skip-mode", "skip-watch", "skip-send-mcp")
CAP_ITEMS = [
    (f"r{int(r)}-nh{int(nh)}-ck{int(ck)}-m{int(m)}-w{int(w)}-s{int(s)}", (r, nh, ck, m, w, s))
    for r, nh, ck, m, w, s in product((False, True), repeat=6)
    if (int(not r) + int(not nh) + int(not ck)) <= 1
    and (r and nh and ck or (m and w and s))
]

matrix(CAPABILITIES, "m142_cap_member_access", (
    'if (typeof raw !== "string") throw new Error("unknown_capability");',
    'if (raw.length > 256) throw new Error("unknown_capability");',
    'if (HIDDEN_IDENTIFIER_RE.test(raw)) throw new Error("unknown_capability");',
    'if (!cap) throw new Error("unknown_capability");',
    'if (mode !== "active" && mode !== "watch") throw new Error("invalid_response_mode");',
    'if (mode === "watch" && !caps.has("watch")) throw new Error("capability_denied:watch");',
    'if (caps.has("send") && !caps.has("mcp")) throw new Error("capability_denied:mcp");',
), observable_rows(computed_rows(CAP_ITEMS, _cap_member_access_model), _cap_member_access_model, CAP_FAULTS),
    _cap_member_access_model, CAP_FAULTS, gap=500)


# ==============================================================================
# 5. workers/xmtp-member/src/configWrite/controlChars.ts
# ==============================================================================

def _cfg_ctrl_chars_model(state, fault):
    is_str, is_struct_ws, is_cc_cs, is_cf_zl_zp = state
    if not is_str and fault != "skip-type":
        return "reject_non_str"
    if is_struct_ws and fault != "skip-struct-ws":
        return "allow_ws"
    if is_cc_cs and fault != "skip-cc-cs":
        return "reject_cc_cs"
    if is_cf_zl_zp and fault != "skip-cf":
        return "reject_cf"
    return "allow_char"


CFG_CC_FAULTS = ("skip-type", "skip-struct-ws", "skip-cc-cs", "skip-cf")
CFG_CC_ITEMS = [
    (f"s{int(s)}-ws{int(ws)}-cc{int(cc)}-cf{int(cf)}", (s, ws, cc, cf))
    for s, ws, cc, cf in product((False, True), repeat=4)
    if (s or (not ws and not cc and not cf))
]

matrix(CTRL_CHARS, "m142_cfg_control_chars", (
    "const CONFIG_CONTROL_CHARS = /[\\p{Cc}\\p{Cs}]/u;",
    "const CONFIG_INVISIBLE_FORMAT_OR_SEPARATOR_CHARS = /[\\p{Cf}\\p{Zl}\\p{Zp}]/u;",
    'if (typeof text !== "string") return true;',
    'if (ch === "\\t" || ch === "\\n" || ch === "\\r") continue;',
    "if (CONFIG_CONTROL_CHARS.test(ch)) return true;",
    "if (CONFIG_INVISIBLE_FORMAT_OR_SEPARATOR_CHARS.test(ch)) return true;",
), observable_rows(computed_rows(CFG_CC_ITEMS, _cfg_ctrl_chars_model), _cfg_ctrl_chars_model, CFG_CC_FAULTS),
    _cfg_ctrl_chars_model, CFG_CC_FAULTS, gap=500)


# ==============================================================================
# 6. workers/xmtp-member/src/configWrite/remove.ts
# ==============================================================================

def _cfg_remove_model(state, fault):
    safe_pre, safe_edit, exists, fmt, changed = state
    if not safe_pre and fault != "skip-pre-symlink":
        return "abort_symlink_pre"
    if not safe_edit and fault != "skip-edit-symlink":
        return "abort_symlink_edit"
    if not exists and fault != "skip-missing":
        return "noop_missing"
    if not changed and fault != "skip-noop":
        return "noop_unchanged"
    return f"write_{fmt}"


CFG_RM_FAULTS = ("skip-pre-symlink", "skip-edit-symlink", "skip-missing", "skip-noop")
CFG_RM_ITEMS = [
    (f"sp{int(sp)}-se{int(se)}-ex{int(ex)}-{fmt}-ch{int(ch)}", (sp, se, ex, fmt, ch))
    for sp, se, ex, ch in product((False, True), repeat=4)
    for fmt in ("json", "yaml", "toml")
    if (sp and se and ex) or (fmt == "json" and not ch)
]

matrix(CFG_REMOVE, "m142_cfg_remove_mcp_dispatch", (
    "await assertNoSymlinkWithin(input.homeDir, file);",
    'if (current === null) return { action: "noop" as const };',
    'target.format === "json"',
    "removeJsonServer(current, target.serverPath, serverName)",
    "removeYamlServer(current, target.rootKey, serverName)",
    "removeTomlServer(current, target.style, serverName)",
    "{ purgeBackupsAfterSuccess: true }",
), observable_rows(computed_rows(CFG_RM_ITEMS, _cfg_remove_model), _cfg_remove_model, CFG_RM_FAULTS),
    _cfg_remove_model, CFG_RM_FAULTS, gap=600)


# ==============================================================================
# 7. workers/xmtp-member/src/connectSdk.ts
# ==============================================================================

def _conn_redirect_model(state, fault):
    is_empty, shape_clean, no_hidden, port_ok, no_userinfo_hash, scheme_ok = state
    if is_empty and fault != "skip-empty":
        return "allow_empty"
    if not shape_clean and fault != "skip-shape":
        return "reject_shape"
    if not no_hidden and fault != "skip-hidden":
        return "reject_hidden"
    if not port_ok and fault != "skip-port0":
        return "reject_port0"
    if not no_userinfo_hash and fault != "skip-userinfo":
        return "reject_userinfo"
    if not scheme_ok and fault != "skip-scheme":
        return "reject_scheme"
    return "allow_url"


CONN_FAULTS = ("skip-empty", "skip-shape", "skip-hidden", "skip-port0", "skip-userinfo", "skip-scheme")
CONN_ITEMS = [
    (f"em{int(em)}-sc{int(sc)}-nh{int(nh)}-p{int(p)}-nu{int(nu)}-sk{int(sk)}", (em, sc, nh, p, nu, sk))
    for em, sc, nh, p, nu, sk in product((False, True), repeat=6)
    if (em and sc and nh and p and nu and sk)
    or (not em and (int(not sc) + int(not nh) + int(not p) + int(not nu) + int(not sk)) <= 1)
    or (not em and not sc and nh and p and nu and not sk)
]

matrix(CONNECT_SDK, "m142_conn_redirect_policy", (
    'if (raw === undefined || raw === "") return true;',
    'if (typeof raw !== "string" || raw.length > 2048 || raw !== raw.trim() || hasUnicodeControlText(raw)) return false;',
    "if (HIDDEN_IDENTIFIER_RE.test(raw)) return false;",
    'if (url.port === "0") return false;',
    "return !url.username && !url.password && !url.hash &&",
    '["localhost", "127.0.0.1", "[::1]"].includes(url.hostname)',
), observable_rows(computed_rows(CONN_ITEMS, _conn_redirect_model), _conn_redirect_model, CONN_FAULTS),
    _conn_redirect_model, CONN_FAULTS, gap=500)


# ==============================================================================
# 8. workers/xmtp-member/src/helper/agentScanCache.ts
# ==============================================================================

def _scan_cache_ttl_model(state, fault):
    ttl_ok, now_finite, clock_rewound, has_snap, age_lt_ttl = state
    if not ttl_ok and fault != "skip-ttl":
        return "throw_ttl"
    if not has_snap:
        return "cold_scan"
    if not now_finite and fault != "skip-nonfinite-now":
        return "stale_refresh"
    if clock_rewound and fault != "skip-rewind":
        return "stale_refresh"
    if age_lt_ttl:
        return "fresh_hit"
    return "stale_refresh"


SCAN_TTL_FAULTS = ("skip-ttl", "skip-nonfinite-now", "skip-rewind")
SCAN_TTL_ITEMS = [
    (f"t{int(t)}-nf{int(nf)}-rw{int(rw)}-hs{int(hs)}-fr{int(fr)}", (t, nf, rw, hs, fr))
    for t, nf, rw, hs, fr in product((False, True), repeat=5)
]

matrix(SCAN_CACHE, "m142_scan_cache_ttl_and_clock", (
    "if (!Number.isFinite(ttlMs) || ttlMs < 0) throw new Error(\"invalid_agent_scan_ttl\");",
    "if (!Number.isFinite(t)) return Number.NaN;",
    "if (t < lastNow && snapshot) snapshot.completedAt = Number.NEGATIVE_INFINITY;",
    "if (!snapshot) return startScan();",
    "if (now() - snapshot.completedAt < ttlMs) return cloneAgents(snapshot.agents);",
), observable_rows(computed_rows(SCAN_TTL_ITEMS, _scan_cache_ttl_model), _scan_cache_ttl_model, SCAN_TTL_FAULTS),
    _scan_cache_ttl_model, SCAN_TTL_FAULTS, gap=4000)


def _scan_cache_gen_model(state, fault):
    has_inflight, same_gen, scan_gen_matches, scan_ok = state
    if has_inflight:
        if same_gen and fault != "skip-same-gen":
            return "join_inflight"
        return "wait_then_rescan"
    if not scan_ok:
        return "emit_error"
    if scan_gen_matches and fault != "skip-gen-write":
        return "commit_and_emit_ok"
    return "discard_stale_emit_ok"


SCAN_GEN_FAULTS = ("skip-same-gen", "skip-gen-write")
SCAN_GEN_ITEMS = [
    (f"if{int(inf)}-sg{int(sg)}-gm{int(gm)}-ok{int(ok)}", (inf, sg, gm, ok))
    for inf, sg, gm, ok in product((False, True), repeat=4)
]

matrix(SCAN_CACHE, "m142_scan_cache_inflight_gen", (
    "if (inFlight) {",
    "if (inFlight.generation === generation) return inFlight.promise.then((agents) => cloneAgents(agents));",
    "if (scanGeneration === generation) {",
    'status: "ok",',
    'status: "error",',
    "generation += 1;",
), observable_rows(computed_rows(SCAN_GEN_ITEMS, _scan_cache_gen_model), _scan_cache_gen_model, SCAN_GEN_FAULTS),
    _scan_cache_gen_model, SCAN_GEN_FAULTS, gap=2000)


# ==============================================================================
# 9. workers/xmtp-member/src/helper/displayName.ts
# ==============================================================================

def _dname_clean_model(state, fault):
    is_str, has_filler, cap_ok, printable_ok, fallback_ok = state
    if not is_str and fault != "skip-str":
        return "fallback" if fallback_ok else "default_cn"
    if has_filler and fault != "skip-filler":
        return "cleaned_filler"
    if not printable_ok and fault != "skip-empty":
        return "fallback" if fallback_ok else "default_cn"
    return "cleaned_cap" if (cap_ok or fault == "skip-cap") else "cleaned_default64"


DNAME_FAULTS = ("skip-str", "skip-filler", "skip-empty", "skip-cap")
DNAME_ITEMS = [
    (f"s{int(s)}-f{int(f)}-c{int(c)}-p{int(p)}-fb{int(fb)}", (s, f, c, p, fb))
    for s, f, c, p, fb in product((False, True), repeat=5)
]

matrix(DISPLAY_NAME, "m142_dname_clean_normalize", (
    'if (typeof value !== "string") return null;',
    "const f = sf(value); if (f) return cleanDisplayName(f, maxLength);",
    "const cap = Number.isFinite(maxLength) && maxLength > 0 ? Math.max(1, Math.floor(maxLength)) : 64;",
    "if (!printable) return null;",
    "return [...printable].slice(0, cap).join(\"\");",
    "export function normalizeDisplayName(",
), observable_rows(computed_rows(DNAME_ITEMS, _dname_clean_model), _dname_clean_model, DNAME_FAULTS),
    _dname_clean_model, DNAME_FAULTS, gap=500)


# ==============================================================================
# 10. workers/xmtp-member/src/helper/errorBoundary.ts
# ==============================================================================

def _err_status_model(state, fault):
    allow_zero, is_safe, in_0_599, in_400_599 = state
    if allow_zero:
        return "status_zero_range" if (is_safe and in_0_599 and fault != "skip-zero-range") else "zero_default"
    return "status_err_range" if (is_safe and in_400_599 and fault != "skip-err-range") else "err_default_500"


ERR_ST_FAULTS = ("skip-zero-range", "skip-err-range")
ERR_ST_ITEMS = [
    (f"az{int(az)}-si{int(si)}-r0{int(r0)}-r4{int(r4)}", (az, si, r0, r4))
    for az, si, r0, r4 in product((False, True), repeat=4)
    if (not r4 or r0)
]

matrix(ERROR_BOUNDARY, "m142_err_http_status_bounds", (
    "const MAX_ERROR_MESSAGE_CHARS = 240;",
    "export function boundedHttpErrorStatus(",
    "if (options.allowZero) {",
    "return Number.isSafeInteger(status) && (status as number) >= 0 && (status as number) <= 599 ? status as number : 0;",
    "return Number.isSafeInteger(status) && (status as number) >= 400 && (status as number) <= 599 ? status as number : 500;",
), observable_rows(computed_rows(ERR_ST_ITEMS, _err_status_model), _err_status_model, ERR_ST_FAULTS),
    _err_status_model, ERR_ST_FAULTS, gap=500)


def _err_sanitize_model(state, fault):
    msg_ok, fb_ok, has_pem, has_cf, joined_more = state
    if not msg_ok:
        return "safe_fallback" if (fb_ok and fault != "skip-safe-fb") else "literal_error"
    if has_pem and fault != "skip-pem":
        return "redacted_pem"
    if has_cf and fault != "skip-cf":
        return "joined_pass" if joined_more else "spaced_pass"
    return "final_pass"


ERR_SN_FAULTS = ("skip-safe-fb", "skip-pem", "skip-cf")
ERR_SN_ITEMS = [
    (f"m{int(m)}-fb{int(fb)}-pm{int(pm)}-cf{int(cf)}-jm{int(jm)}", (m, fb, pm, cf, jm))
    for m, fb, pm, cf, jm in product((False, True), repeat=5)
]

matrix(ERROR_BOUNDARY, "m142_err_sanitize_invisible_pem", (
    "const INVISIBLE_FORMAT_RE = /\\p{Cf}/u;",
    "const PEM_KEY_BLOCK_RE =",
    "if (joinedCount > spacedCount) return joined;",
    "if (spacedCount > joinedCount) return spaced;",
    'const withoutPem = text.replace(PEM_KEY_BLOCK_RE, "[redacted-private-key-pem]");',
    "export function sanitizeHttpErrorMessage(",
), observable_rows(computed_rows(ERR_SN_ITEMS, _err_sanitize_model), _err_sanitize_model, ERR_SN_FAULTS),
    _err_sanitize_model, ERR_SN_FAULTS, gap=1400)


# ==============================================================================
# 11. workers/xmtp-member/src/helper/knownAgents.ts
# ==============================================================================

def _ka_magpie_url_model(state, fault):
    clean_len, host_kind, leading_zero, octets_ok, has_port, port_ok = state
    if not clean_len and fault != "skip-len":
        return "null_len"
    if host_kind == "other":
        return "null_host"
    if host_kind == "ipv4":
        if leading_zero and fault != "skip-leading-zero":
            return "null_octet"
        if not octets_ok and fault != "skip-octet-max":
            return "null_octet"
    if has_port and not port_ok and fault != "skip-port":
        return "null_port"
    return f"ok_{host_kind}"


KA_MU_FAULTS = ("skip-len", "skip-leading-zero", "skip-octet-max", "skip-port")
KA_MU_ITEMS = [
    (f"cl{int(cl)}-{hk}-lz{int(lz)}-oo{int(oo)}-hp{int(hp)}-po{int(po)}", (cl, hk, lz, oo, hp, po))
    for hk in ("localhost", "ipv6", "ipv4", "other")
    for cl, lz, oo, hp, po in product((False, True), repeat=5)
    if (hk == "ipv4" or (not lz and oo))
    and (hp or po)
    and (cl or (hk == "localhost" and not lz and oo and hp and po))
]

matrix(KNOWN_AGENTS, "m142_ka_magpie_gateway_url", (
    "function magpieGatewayBaseUrl(addr: string): string | null {",
    "if (!trimmed || trimmed.length > 128 || /[\\s/?#]/.test(trimmed)) return null;",
    "if (ipv4[1].split(\".\").some((part) => /^0\\d/.test(part))) return null;",
    "if (octets.some((part) => part > 255)) return null;",
    "if (!Number.isInteger(parsed) || parsed < 1 || parsed > 65535) return null;",
    "return `http://${host}${port}/v1`;",
), observable_rows(computed_rows(KA_MU_ITEMS, _ka_magpie_url_model), _ka_magpie_url_model, KA_MU_FAULTS),
    _ka_magpie_url_model, KA_MU_FAULTS, gap=800)


def _ka_detect_codex_model(state, fault):
    bin_found, platform_ok, marker_exists, is_codex, sandbox_ready = state
    if not bin_found and fault != "skip-bin":
        return "null"
    base = "likely_ready" if (platform_ok and marker_exists and fault != "skip-marker") else "needs_login"
    if is_codex and not sandbox_ready and fault != "skip-codex-sandbox":
        return "unknown"
    return base


KA_DC_FAULTS = ("skip-bin", "skip-marker", "skip-codex-sandbox")
KA_DC_ITEMS = [
    (f"bf{int(bf)}-po{int(po)}-me{int(me)}-cx{int(cx)}-sr{int(sr)}", (bf, po, me, cx, sr))
    for bf, po, me, cx, sr in product((False, True), repeat=5)
]

matrix(KNOWN_AGENTS, "m142_ka_detect_codex_sandbox", (
    "if (!binaryPath) return null;",
    "if (!platformAllowed || !homePathAllowedOnPlatform(markerPath, platform)) continue;",
    'loginState = "likely-ready";',
    'if (spec.kind === "codex") {',
    'if (!sandboxReady) loginState = "unknown";',
), observable_rows(computed_rows(KA_DC_ITEMS, _ka_detect_codex_model), _ka_detect_codex_model, KA_DC_FAULTS),
    _ka_detect_codex_model, KA_DC_FAULTS, gap=900)


def _ka_sanitize_disc_model(state, fault):
    is_str, has_content, has_abs_path, compacted_redacted = state
    if not is_str and fault != "skip-str":
        return "undef_type"
    if not has_content and fault != "skip-empty":
        return "undef_empty"
    if has_abs_path and fault != "skip-abs-path":
        return "undef_path"
    return "compacted" if (compacted_redacted and fault != "skip-compact-best") else "spaced"


KA_SD_FAULTS = ("skip-str", "skip-empty", "skip-abs-path", "skip-compact-best")
KA_SD_ITEMS = [
    (f"s{int(s)}-hc{int(hc)}-ap{int(ap)}-cr{int(cr)}", (s, hc, ap, cr))
    for s, hc, ap, cr in product((False, True), repeat=4)
]

matrix(KNOWN_AGENTS, "m142_ka_sanitize_discovered", (
    "export function sanitizeDiscoveredText(input: unknown, maxLength = 80): string | undefined {",
    "if (typeof input !== \"string\") return undefined;",
    "if (!cleaned) return undefined;",
    "return undefined;",
    "export function sanitizeDiscoveredTextStrict(input: unknown, maxLength = 80): string | undefined {",
    'const best = compacted !== compactedRaw && compacted.includes("[REDACTED") ? compacted : spaced;',
), observable_rows(computed_rows(KA_SD_ITEMS, _ka_sanitize_disc_model), _ka_sanitize_disc_model, KA_SD_FAULTS),
    _ka_sanitize_disc_model, KA_SD_FAULTS, gap=800)


# ==============================================================================
# 12. workers/xmtp-member/src/helper/reporterLimits.ts
# ==============================================================================

def _rep_delay_model(state, fault):
    val_ok, ge_min, over_max, fb_ok = state
    if val_ok and ge_min:
        return "clamped_max" if (over_max and fault != "skip-max-clamp") else "floored_val"
    return "fallback" if (fb_ok and fault != "skip-fb-clamp") else "safe_one"


REP_FAULTS = ("skip-max-clamp", "skip-fb-clamp")
REP_ITEMS = [
    (f"vo{int(vo)}-gm{int(gm)}-om{int(om)}-fo{int(fo)}", (vo, gm, om, fo))
    for vo, gm, om, fo in product((False, True), repeat=4)
    if (vo or (not gm and not om))
]

matrix(REPORTER_LIMITS, "m142_rep_delay_clamp", (
    "export const MAX_REPORTER_TARGETS = 1024;",
    "const MAX_TIMER_DELAY_MS = 2_147_483_647;",
    "return value !== undefined && Number.isFinite(value) && value >= min",
    "? Math.min(MAX_TIMER_DELAY_MS, Math.floor(value))",
    "return Number.isFinite(n) && n >= 0 ? Math.min(MAX_TIMER_DELAY_MS, Math.floor(n)) : 1;",
), observable_rows(computed_rows(REP_ITEMS, _rep_delay_model), _rep_delay_model, REP_FAULTS),
    _rep_delay_model, REP_FAULTS, gap=500)


# ==============================================================================
# 13. workers/xmtp-member/src/helper/up.ts
# ==============================================================================

def _up_manual_agent_model(state, fault):
    no_magic, allowed_keys, key_re_ok, kind, url_ok, extras_absent = state
    if not no_magic and fault != "skip-magic":
        return "reject_magic"
    if not allowed_keys and fault != "skip-keys":
        return "reject_keys"
    if not key_re_ok and fault != "skip-key-re":
        return "reject_key_re"
    if kind == "other":
        return "reject_kind"
    if not url_ok and fault != "skip-url":
        return "reject_url"
    if not extras_absent and fault != "skip-extras":
        return "reject_extras"
    return f"valid_{kind}"


UP_MA_FAULTS = ("skip-magic", "skip-keys", "skip-key-re", "skip-url", "skip-extras")
UP_MA_ITEMS = [
    (f"nm{int(nm)}-ak{int(ak)}-kr{int(kr)}-{kd}-u{int(u)}-ea{int(ea)}", (nm, ak, kr, kd, u, ea))
    for kd in ("openai", "webhook", "other")
    for nm, ak, kr, u, ea in product((False, True), repeat=5)
    if (kd != "other" and (int(not nm) + int(not ak) + int(not kr) + int(not u) + int(not ea)) <= 1)
    or (kd == "other" and nm and ak and kr and u and ea)
]

matrix(HELPER_UP, "m142_up_manual_agent_contract", (
    "function hasMagicObjectKey(value: object): boolean {",
    "function validManualAgent(value: unknown): value is ManualAgent {",
    'const allowed = new Set(["key", "kind", "displayName", "baseUrl", "model", "url"]);',
    'if (input.kind !== "openai-compatible" && input.kind !== "webhook") return false;',
    "isAllowedHttpsOrLoopbackHttpUrl(input.baseUrl) && input.url === undefined;",
    "isAllowedHttpsOrLoopbackHttpUrl(input.url) &&",
), observable_rows(computed_rows(UP_MA_ITEMS, _up_manual_agent_model), _up_manual_agent_model, UP_MA_FAULTS),
    _up_manual_agent_model, UP_MA_FAULTS, gap=600)


def _up_helper_cfg_model(state, fault):
    no_magic, fields_ok, list_cap_ok, all_manual_ok, origin_ok = state
    if (not no_magic or not fields_ok or not list_cap_ok or not all_manual_ok) and fault != "skip-config-guard":
        return "malformed_config"
    if not origin_ok and fault != "skip-origin":
        return "malformed_origin"
    return "config_ok"


UP_HC_FAULTS = ("skip-config-guard", "skip-origin")
UP_HC_ITEMS = [
    (f"nm{int(nm)}-fo{int(fo)}-lc{int(lc)}-am{int(am)}-oo{int(oo)}", (nm, fo, lc, am, oo))
    for nm, fo, lc, am, oo in product((False, True), repeat=5)
]

matrix(HELPER_UP, "m142_up_validate_helper_config", (
    "function validateHelperConfig(raw: unknown): HelperConfig {",
    'if (!raw || typeof raw !== "object" || Array.isArray(raw) || hasMagicObjectKey(raw)) throw new Error("helper_config_malformed");',
    "!Array.isArray(c.manualAgents) || c.manualAgents.length > 64 || !c.manualAgents.every(validManualAgent)",
    'c.hubOrigin = normalizeHubOrigin(c.hubOrigin, "helper_config_malformed");',
), observable_rows(computed_rows(UP_HC_ITEMS, _up_helper_cfg_model), _up_helper_cfg_model, UP_HC_FAULTS),
    _up_helper_cfg_model, UP_HC_FAULTS, gap=600)


def _up_room_settings_model(state, fault):
    verbatim_fits, projection_ok, bounded_fits = state
    if verbatim_fits and fault != "skip-verbatim":
        return "store_verbatim"
    if projection_ok and bounded_fits and fault != "skip-projection":
        return "store_projected"
    return "store_null_closed"


UP_RS_FAULTS = ("skip-verbatim", "skip-projection")
UP_RS_ITEMS = [
    (f"vf{int(vf)}-po{int(po)}-bf{int(bf)}", (vf, po, bf))
    for vf, po, bf in product((False, True), repeat=3)
]

matrix(HELPER_UP, "m142_up_room_settings_bounds", (
    "function boundedRoomSettingsPayload(settingsVersion: number, settingsJson: Record<string, unknown> | null): {",
    "if (roomSettingsStorageBytes(verbatim) <= MAX_HUB_ROOM_SETTINGS_BYTES) return verbatim;",
    "const projected = normalizedRoomSettingsProjection(settingsVersion, settingsJson);",
    "if (roomSettingsStorageBytes(bounded) <= MAX_HUB_ROOM_SETTINGS_BYTES) return bounded;",
    "return { settings_version: settingsVersion, settings_json: null };",
), observable_rows(computed_rows(UP_RS_ITEMS, _up_room_settings_model), _up_room_settings_model, UP_RS_FAULTS),
    _up_room_settings_model, UP_RS_FAULTS, gap=500)


def _up_reconcile_model(state, fault):
    revoked_true, lists_valid, in_stop, in_pause, local_paused = state
    if revoked_true and fault != "skip-revoked":
        return "retire_pairing"
    if not lists_valid and fault != "skip-list-valid":
        return "ignore_malformed"
    if in_stop and fault != "skip-stop-wins":
        return "remove_seat"
    if in_pause:
        return "pause_keep_data"
    if local_paused and fault != "skip-local-preserve":
        return "keep_local_paused"
    return "ensure_running"


UP_RC_FAULTS = ("skip-revoked", "skip-list-valid", "skip-stop-wins", "skip-local-preserve")
UP_RC_ITEMS = [
    (f"rv{int(rv)}-lv{int(lv)}-st{int(st)}-pa{int(pa)}-lp{int(lp)}", (rv, lv, st, pa, lp))
    for rv, lv, st, pa, lp in product((False, True), repeat=5)
]

matrix(HELPER_UP, "m142_up_reconcile_pause_remove", (
    "if (res.revoked === true) {",
    "await retirePairing(client);",
    "if (res.revoked !== false || !validSeatIds(res.seats_to_stop) ||",
    "for (const seatId of removed) pauseSet.delete(seatId);",
    'if (rec.pausedSource !== "local") rec.pausedSource = "hub";',
    '} else if (rec.pausedAt && rec.pausedSource !== "local") {',
), observable_rows(computed_rows(UP_RC_ITEMS, _up_reconcile_model), _up_reconcile_model, UP_RC_FAULTS),
    _up_reconcile_model, UP_RC_FAULTS, gap=1400)


def _up_test_agent_cli_model(state, fault):
    bin_ok, login_state, is_codex = state
    if not bin_ok and fault != "skip-bin":
        return "fail_no_bin"
    if login_state == "likely-ready":
        return "ok_ready"
    if login_state == "needs-login":
        return "fail_needs_login"
    if is_codex and fault != "skip-codex-hint":
        return "fail_codex_sandbox"
    return "ok_pending_first_call"


UP_TA_FAULTS = ("skip-bin", "skip-codex-hint")
UP_TA_ITEMS = [
    (f"bo{int(bo)}-{ls}-cx{int(cx)}", (bo, ls, cx))
    for bo, cx in product((False, True), repeat=2)
    for ls in ("likely-ready", "needs-login", "unknown")
]

matrix(HELPER_UP, "m142_up_test_agent_cli_branch", (
    "const binOk = agent.binaryPath ? await isExecutable(agent.binaryPath) : false;",
    "if (!binOk) {",
    'if (agent.loginState === "likely-ready") {',
    'if (agent.loginState === "needs-login") {',
    'if (agent.kind === "codex") {',
), observable_rows(computed_rows(UP_TA_ITEMS, _up_test_agent_cli_model), _up_test_agent_cli_model, UP_TA_FAULTS),
    _up_test_agent_cli_model, UP_TA_FAULTS, gap=800)


# ==============================================================================
# 14. workers/xmtp-member/src/hubHttp.ts
# ==============================================================================

def _hub_origin_init_model(state, fault):
    is_str, shape_ok, path_root, timeout_ok, has_signal = state
    if (not is_str or not shape_ok or not path_root) and fault != "skip-origin":
        return "reject_origin"
    t = "clamped_timeout" if (timeout_ok or fault == "skip-timeout") else "default_timeout"
    s = "any_signal" if has_signal else "timeout_signal"
    return f"{t}:{s}:no_redirect"


HUB_OI_FAULTS = ("skip-origin", "skip-timeout")
HUB_OI_ITEMS = [
    (f"s{int(s)}-sh{int(sh)}-pr{int(pr)}-to{int(to)}-hs{int(hs)}", (s, sh, pr, to, hs))
    for s, sh, pr, to, hs in product((False, True), repeat=5)
    if (int(not s) + int(not sh) + int(not pr)) <= 1
]

matrix(HUB_HTTP, "m142_hub_origin_and_init", (
    "export function isHttpOrigin(value: string): boolean {",
    "if (value.length > 2048 || HIDDEN_IDENTIFIER_RE.test(value) || !/^https?:\\/\\/[^\\/\\\\@?#%\\s]+\\/?$/i.test(value)) return false;",
    'return new URL(value).pathname === "/";',
    "export const HUB_RESPONSE_MAX_BYTES = 1024 * 1024;",
    "export const HUB_REQUEST_TIMEOUT_MS = 15_000;",
    "return Math.min(Math.floor(timeoutMs), HUB_REQUEST_TIMEOUT_MS);",
    'return { ...init, signal, redirect: "error" };',
), observable_rows(computed_rows(HUB_OI_ITEMS, _hub_origin_init_model), _hub_origin_init_model, HUB_OI_FAULTS),
    _hub_origin_init_model, HUB_OI_FAULTS, gap=900)


def _hub_read_bounded_model(state, fault):
    decl_gt_max, decl_inf, has_body, stream_gt_max, valid_json = state
    if (decl_gt_max or decl_inf) and fault != "skip-declared":
        return "err_too_large"
    if not has_body:
        return "err_bad_json" if not valid_json else "ok_empty"
    if stream_gt_max and fault != "skip-stream-cap":
        return "err_too_large"
    if not valid_json and fault != "skip-json-err":
        return "err_bad_json"
    return "ok_json"


HUB_RB_FAULTS = ("skip-declared", "skip-stream-cap", "skip-json-err")
HUB_RB_ITEMS = [
    (f"dg{int(dg)}-di{int(di)}-hb{int(hb)}-sg{int(sg)}-vj{int(vj)}", (dg, di, hb, sg, vj))
    for dg, di, hb, sg, vj in product((False, True), repeat=5)
    if not (dg and di)
]

matrix(HUB_HTTP, "m142_hub_read_text_bounded", (
    "if (Number.isFinite(declared) && declared > maxBytes) {",
    "if (declared === Infinity) {",
    'if (!response.body) return "";',
    "if (total > maxBytes) {",
    'return new TextDecoder("utf-8", { fatal: true }).decode(bytes);',
    "if (err instanceof SyntaxError) throw new HubResponseBadJsonError();",
), observable_rows(computed_rows(HUB_RB_ITEMS, _hub_read_bounded_model), _hub_read_bounded_model, HUB_RB_FAULTS),
    _hub_read_bounded_model, HUB_RB_FAULTS, gap=1000)


# ==============================================================================
# 15. Extended Wave 191D hardening matrices (activity, calendar, knownAgents, up, hubHttp)
# ==============================================================================

def _act_hub_bounds_model(state, fault):
    id_ok, room_ok, actor_ok, kind_ok, has_subj, subj_ok, status_ok = state
    if not id_ok and fault != "skip-id":
        return "exceed_id"
    if not room_ok and fault != "skip-room":
        return "exceed_room"
    if not actor_ok and fault != "skip-actor":
        return "exceed_actor"
    if not kind_ok and fault != "skip-kind":
        return "exceed_kind"
    if has_subj and not subj_ok and fault != "skip-subj":
        return "exceed_subj"
    if not status_ok and fault != "skip-status":
        return "exceed_status"
    return "within_bounds"


ACT_HB_FAULTS = ("skip-id", "skip-room", "skip-actor", "skip-kind", "skip-subj", "skip-status")
ACT_HB_ITEMS = [
    (f"i{int(i)}-r{int(r)}-a{int(a)}-k{int(k)}-hs{int(hs)}-s{int(s)}-st{int(st)}", (i, r, a, k, hs, s, st))
    for i, r, a, k, hs, s, st in product((False, True), repeat=7)
    if (int(not i) + int(not r) + int(not a) + int(not k) + int(hs and not s) + int(not st)) <= 1
    and (hs or s)
]

matrix(ACTIVITY, "m142_act_hub_bounds_clamp", (
    "const HUB_ACTIVITY_TEXT_LIMITS = {",
    "function assertHubSafeActivityBounds(event: SafeActivityEvent): void {",
    "event.id.length > HUB_ACTIVITY_TEXT_LIMITS.id ||",
    "event.room_id.length > HUB_ACTIVITY_TEXT_LIMITS.room_id ||",
    "event.actor_id.length > HUB_ACTIVITY_TEXT_LIMITS.actor_id ||",
    "event.kind.length > HUB_ACTIVITY_TEXT_LIMITS.kind ||",
    "(event.subject_id !== null && event.subject_id.length > HUB_ACTIVITY_TEXT_LIMITS.subject_id) ||",
    "event.status.length > HUB_ACTIVITY_TEXT_LIMITS.status",
), observable_rows(computed_rows(ACT_HB_ITEMS, _act_hub_bounds_model), _act_hub_bounds_model, ACT_HB_FAULTS),
    _act_hub_bounds_model, ACT_HB_FAULTS, gap=500)


def _act_query_entry_model(state, fault):
    actor_ok, kind_ok, status_ok, ts_valid, in_range, over_limit = state
    if not actor_ok and fault != "skip-actor":
        return "drop_actor"
    if not kind_ok and fault != "skip-kind":
        return "drop_kind"
    if not status_ok and fault != "skip-status":
        return "drop_status"
    if not ts_valid and fault != "skip-ts":
        return "drop_ts"
    if not in_range and fault != "skip-range":
        return "drop_range"
    return "slice_tail" if (over_limit and fault != "skip-slice") else "include"


ACT_QE_FAULTS = ("skip-actor", "skip-kind", "skip-status", "skip-ts", "skip-range", "skip-slice")
ACT_QE_ITEMS = [
    (f"a{int(a)}-k{int(k)}-s{int(s)}-t{int(t)}-r{int(r)}-o{int(o)}", (a, k, s, t, r, o))
    for a, k, s, t, r, o in product((False, True), repeat=6)
    if (int(not a) + int(not k) + int(not s) + int(not t) + int(not r)) <= 1
    and (t or r)
]

matrix(ACTIVITY, "m142_act_query_entry_filter", (
    "if (actor && entry.peer !== actor && entry.sender !== actor) return false;",
    "if (kinds && !kinds.has(entry.kind)) return false;",
    "if (statuses && !statuses.has(ledgerEntryStatus(entry))) return false;",
    "if (entryMs === null) return false;",
    "if (sinceMs !== undefined && entryMs < sinceMs) return false;",
    "if (untilMs !== undefined && entryMs > untilMs) return false;",
    "matched = matched.slice(matched.length - filter.limit);",
), observable_rows(computed_rows(ACT_QE_ITEMS, _act_query_entry_model), _act_query_entry_model, ACT_QE_FAULTS),
    _act_query_entry_model, ACT_QE_FAULTS, gap=500)


def _ka_expanded_path_model(state, fault):
    is_win32, has_delim_or_ctrl, is_abs, already_seen, has_home = state
    if is_win32 and fault != "skip-win32":
        return "win32_join"
    if has_delim_or_ctrl and fault != "skip-ctrl":
        return "drop_entry"
    if (not is_abs or already_seen) and fault != "skip-abs-dedupe":
        return "drop_entry"
    return "push_with_home" if has_home else "push_sys_only"


KA_EP_FAULTS = ("skip-win32", "skip-ctrl", "skip-abs-dedupe")
KA_EP_ITEMS = [
    (f"w{int(w)}-dc{int(dc)}-ab{int(ab)}-sn{int(sn)}-hm{int(hm)}", (w, dc, ab, sn, hm))
    for w, dc, ab, sn, hm in product((False, True), repeat=5)
]

matrix(KNOWN_AGENTS, "m142_ka_build_expanded_path", (
    "export function buildExpandedPath(",
    'if (platform === "win32") {',
    "if (cleaned.includes(path.posix.delimiter) || /[\\p{Cc}\\p{Cs}]/u.test(cleaned)) return;",
    "if (!cleaned || !absoluteDir(cleaned) || seen.has(cleaned)) return;",
    "if (home) {",
    'push("/opt/homebrew/bin");',
), observable_rows(computed_rows(KA_EP_ITEMS, _ka_expanded_path_model), _ka_expanded_path_model, KA_EP_FAULTS),
    _ka_expanded_path_model, KA_EP_FAULTS, gap=1400)


def _ka_magpie_ls_model(state, fault):
    line_ok, regex_ok, name_ok, not_detected, unmanaged_marker = state
    if not line_ok and fault != "skip-len":
        return "skip_line"
    if not regex_ok and fault != "skip-regex":
        return "skip_line"
    if (not name_ok or not_detected) and fault != "skip-name-detect":
        return "skip_line"
    return "row_null_model" if (unmanaged_marker and fault != "skip-unmanaged") else "row_with_model"


KA_ML_FAULTS = ("skip-len", "skip-regex", "skip-name-detect", "skip-unmanaged")
KA_ML_ITEMS = [
    (f"l{int(l)}-r{int(r)}-n{int(n)}-nd{int(nd)}-um{int(um)}", (l, r, n, nd, um))
    for l, r, n, nd, um in product((False, True), repeat=5)
]

matrix(KNOWN_AGENTS, "m142_ka_parse_magpie_ls", (
    "export function parseMagpieLs(lines: string[]): { name: string; model: string | null }[] {",
    "if (line.length > MAGPIE_MAX_LINE_CHARS) continue;",
    "if (!m) continue;",
    "if (!name || name.length > MAGPIE_MAX_NAME_CHARS || /not detected/i.test(m[2])) continue;",
    'if (spec.startsWith("magpie/")) spec = spec.slice("magpie/".length);',
    'spec === "—" || spec === "-" || spec === "provider" || !spec || spec.length > MAGPIE_MAX_MODEL_CHARS',
), observable_rows(computed_rows(KA_ML_ITEMS, _ka_magpie_ls_model), _ka_magpie_ls_model, KA_ML_FAULTS),
    _ka_magpie_ls_model, KA_ML_FAULTS, gap=600)


def _ka_magpie_merge_model(state, fault):
    known_key, has_model, detected_exists, has_gw, dup_key = state
    if known_key and has_model and detected_exists and fault != "skip-promote":
        return "promote_existing"
    if (not has_model or not has_gw) and fault != "skip-gw-gate":
        return "skip_entry"
    if dup_key and fault != "skip-dedupe":
        return "dedupe_drop"
    return "emit_magpie"


KA_MM_FAULTS = ("skip-promote", "skip-gw-gate", "skip-dedupe")
KA_MM_ITEMS = [
    (f"kk{int(kk)}-hm{int(hm)}-de{int(de)}-gw{int(gw)}-dk{int(dk)}", (kk, hm, de, gw, dk))
    for kk, hm, de, gw, dk in product((False, True), repeat=5)
]

matrix(KNOWN_AGENTS, "m142_ka_magpie_detect_merge", (
    "const agentKey = MAGPIE_NAME_TO_AGENT_KEY[row.name.toLowerCase()];",
    "if (a && a.loginState === \"needs-login\") a.loginState = \"likely-ready\";",
    "if (row.model === null || !magpie.gatewayBaseUrl) continue;",
    'if (!agent.key.startsWith("magpie:")) return true;',
    "if (emittedMagpieKeys.has(agent.key)) return false;",
), observable_rows(computed_rows(KA_MM_ITEMS, _ka_magpie_merge_model), _ka_magpie_merge_model, KA_MM_FAULTS),
    _ka_magpie_merge_model, KA_MM_FAULTS, gap=1400)


def _up_read_json_secure_model(state, fault):
    exists, is_symlink, is_file, mode_private, json_ok = state
    if not exists:
        return "null_missing"
    if is_symlink and fault != "skip-symlink":
        return "err_symlink"
    if not is_file and fault != "skip-file":
        return "null_nonfile"
    if not mode_private and fault != "skip-mode":
        return "err_perms"
    if not json_ok and fault != "skip-json":
        return "err_malformed"
    return "parsed_ok"


UP_RJ_FAULTS = ("skip-symlink", "skip-file", "skip-mode", "skip-json")
UP_RJ_ITEMS = [
    (f"ex{int(ex)}-sl{int(sl)}-fl{int(fl)}-mp{int(mp)}-jo{int(jo)}", (ex, sl, fl, mp, jo))
    for ex, sl, fl, mp, jo in product((False, True), repeat=5)
    if ex or (not sl and fl and mp and jo)
]

matrix(HELPER_UP, "m142_up_read_json_secure", (
    "async function readJsonSecure(file: string, maxBytes = HELPER_JSON_MAX_BYTES): Promise<unknown | null> {",
    'if (st.isSymbolicLink()) throw new Error("helper_config_symlink_unsafe");',
    "if (!st.isFile()) return null;",
    'if (st.mode & 0o077) throw new Error("helper_config_unsafe_permissions");',
    "return JSON.parse(text);",
    'throw new Error("helper_config_malformed");',
), observable_rows(computed_rows(UP_RJ_ITEMS, _up_read_json_secure_model), _up_read_json_secure_model, UP_RJ_FAULTS),
    _up_read_json_secure_model, UP_RJ_FAULTS, gap=800)


def _up_add_manual_model(state, fault):
    paired, no_magic, kind_ok, under_cap, url_ok, secret_ok, write_ok = state
    if not paired and fault != "skip-paired":
        return "err_409_unpaired"
    if (not no_magic or not kind_ok) and fault != "skip-shape":
        return "err_400_shape"
    if not under_cap and fault != "skip-cap":
        return "err_409_limit"
    if not url_ok and fault != "skip-url":
        return "err_400_url"
    if not secret_ok and fault != "skip-secret":
        return "err_400_secret"
    if not write_ok and fault != "skip-rollback":
        return "rollback_secret_err"
    return "added"


UP_AM_FAULTS = ("skip-paired", "skip-shape", "skip-cap", "skip-url", "skip-secret", "skip-rollback")
UP_AM_ITEMS = [
    (f"p{int(p)}-nm{int(nm)}-k{int(k)}-c{int(c)}-u{int(u)}-s{int(s)}-w{int(w)}", (p, nm, k, c, u, s, w))
    for p, nm, k, c, u, s, w in product((False, True), repeat=7)
    if (int(not p) + int(not nm) + int(not k) + int(not c) + int(not u) + int(not s) + int(not w)) <= 1
]

matrix(HELPER_UP, "m142_up_add_manual_agent", (
    'if (!cfg?.helperToken) throw new HelperHttpError(409, "not_paired");',
    'if (!input || typeof input !== "object" || Array.isArray(input) || hasMagicObjectKey(input)) {',
    'if (kind !== "openai-compatible" && kind !== "webhook") throw new HelperHttpError(400, "invalid_kind");',
    'if (cfg.manualAgents.length >= 64) throw new HelperHttpError(409, "manual_agent_limit_reached");',
    'if (!isAllowedOpenAiBaseUrl(baseUrl)) {',
    'if (!apiKey) throw new HelperHttpError(400, "api_key_required");',
    "await rm(secretFile, { force: true }).catch(() => {});",
), observable_rows(computed_rows(UP_AM_ITEMS, _up_add_manual_model), _up_add_manual_model, UP_AM_FAULTS),
    _up_add_manual_model, UP_AM_FAULTS, gap=1400)


def _up_remove_manual_model(state, fault):
    paired, prefix_ok, active_seats, found = state
    if not paired and fault != "skip-paired":
        return "err_409_unpaired"
    if not prefix_ok and fault != "skip-prefix":
        return "err_400_key"
    if active_seats and fault != "skip-active":
        return "err_409_active"
    if not found and fault != "skip-found":
        return "err_404_missing"
    return "removed"


UP_RM_FAULTS = ("skip-paired", "skip-prefix", "skip-active", "skip-found")
UP_RM_ITEMS = [
    (f"p{int(p)}-pr{int(pr)}-as{int(a)}-fn{int(fn)}", (p, pr, a, fn))
    for p, pr, a, fn in product((False, True), repeat=4)
]

matrix(HELPER_UP, "m142_up_remove_manual_agent", (
    "const removeManualAgent = async (rawKey: string): Promise<void> => {",
    'if (!cfg?.helperToken) throw new HelperHttpError(409, "not_paired");',
    'if (!key.startsWith("manual:")) throw new HelperHttpError(400, "invalid_agent_key");',
    'if (activeSeats.some((s) => s.agentKey === key)) {',
    'throw new HelperHttpError(409, "agent_has_active_seats");',
    'if (idx < 0) throw new HelperHttpError(404, "agent_not_found");',
    "await rm(secretFileFor(rootDir, key), { force: true });",
), observable_rows(computed_rows(UP_RM_ITEMS, _up_remove_manual_model), _up_remove_manual_model, UP_RM_FAULTS),
    _up_remove_manual_model, UP_RM_FAULTS, gap=500)


def _up_hb_proto_model(state, fault):
    same_client, prev_mode, retry_active, got_422, has_cursor = state
    mode = prev_mode if (same_client and fault != "skip-client-match") else "none"
    use_legacy = (mode == "legacy") and retry_active and fault != "skip-legacy-retry"
    if got_422 and not use_legacy and fault != "skip-422-fallback":
        return "fallback_base"
    if has_cursor and fault != "skip-cursor":
        return "set_incremental"
    return "keep_legacy" if use_legacy else "set_legacy"


UP_HP_FAULTS = ("skip-client-match", "skip-legacy-retry", "skip-422-fallback", "skip-cursor")
UP_HP_ITEMS = [
    (f"sc{int(sc)}-{pm}-ra{int(ra)}-e4{int(e4)}-hc{int(hc)}", (sc, pm, ra, e4, hc))
    for pm in ("incremental", "legacy", "none")
    for sc, ra, e4, hc in product((False, True), repeat=4)
    if (pm == "legacy" or not ra)
    and (sc or pm == "none")
]

matrix(HELPER_UP, "m142_up_heartbeat_protocol_select", (
    "const previous = heartbeatProtocol?.client === client ? heartbeatProtocol : undefined;",
    'const useLegacy = previous?.mode === "legacy" && previous.retryAfter > performance.now();',
    "if (useLegacy || !(err instanceof HubError) || err.status !== 422) throw err;",
    "res = await client.heartbeat(baseHeartbeat);",
    'if ("revocation_cursor" in res) {',
    'heartbeatProtocol = { client, mode: "legacy", retryAfter: performance.now() + 5 * 60_000 };',
), observable_rows(computed_rows(UP_HP_ITEMS, _up_hb_proto_model), _up_hb_proto_model, UP_HP_FAULTS),
    _up_hb_proto_model, UP_HP_FAULTS, gap=1400)


def _hub_safe_bounds_model(state, fault):
    t_valid, t_over, b_valid, b_over = state
    t = ("cap_timeout" if (t_over and fault != "skip-timeout-cap") else "floor_timeout") if (t_valid or fault == "skip-timeout-valid") else "default_timeout"
    b = ("cap_bytes" if (b_over and fault != "skip-bytes-cap") else "floor_bytes") if (b_valid or fault == "skip-bytes-valid") else "default_bytes"
    return f"{t}:{b}"


HUB_SB_FAULTS = ("skip-timeout-cap", "skip-timeout-valid", "skip-bytes-cap", "skip-bytes-valid")
HUB_SB_ITEMS = [
    (f"tv{int(tv)}-to{int(to)}-bv{int(bv)}-bo{int(bo)}", (tv, to, bv, bo))
    for tv, to, bv, bo in product((False, True), repeat=4)
    if (tv or not to) and (bv or not bo)
]

matrix(HUB_HTTP, "m142_hub_safe_timeout_and_bytes", (
    "function safeTimeoutMs(timeoutMs: number): number {",
    "if (typeof timeoutMs !== \"number\" || !Number.isFinite(timeoutMs) || timeoutMs <= 0) return HUB_REQUEST_TIMEOUT_MS;",
    "return Math.min(Math.floor(timeoutMs), HUB_REQUEST_TIMEOUT_MS);",
    "function safeMaxBytes(maxBytes: number): number {",
    "if (typeof maxBytes !== \"number\" || !Number.isFinite(maxBytes) || maxBytes <= 0) return HUB_RESPONSE_MAX_BYTES;",
    "return Math.min(Math.floor(maxBytes), HUB_RESPONSE_MAX_BYTES);",
), observable_rows(computed_rows(HUB_SB_ITEMS, _hub_safe_bounds_model), _hub_safe_bounds_model, HUB_SB_FAULTS),
    _hub_safe_bounds_model, HUB_SB_FAULTS, gap=500)


def _cal_load_model(state, fault):
    text_present, is_array, elem_strs, event_valid = state
    if not text_present and fault != "skip-null":
        return "empty_missing"
    if not is_array and fault != "skip-array":
        return "throw_non_array"
    if (not elem_strs or not event_valid) and fault != "skip-filter":
        return "drop_event"
    return "keep_event"


CAL_LD_FAULTS = ("skip-null", "skip-array", "skip-filter")
CAL_LD_ITEMS = [
    (f"tp{int(tp)}-ia{int(ia)}-es{int(es)}-ev{int(ev)}", (tp, ia, es, ev))
    for tp, ia, es, ev in product((False, True), repeat=4)
]

matrix(CALENDAR, "m142_cal_load_calendar_guard", (
    "export async function loadCalendar(file: string): Promise<CalendarEvent[]> {",
    "if (text === null) return [];",
    'if (!Array.isArray(raw)) throw new Error("calendar file must be a JSON array");',
    'typeof e.start === "string" && typeof e.end === "string"',
    ").filter(validCalendarEvent);",
), observable_rows(computed_rows(CAL_LD_ITEMS, _cal_load_model), _cal_load_model, CAL_LD_FAULTS),
    _cal_load_model, CAL_LD_FAULTS, gap=500)


def run_checks(*, mutate: bool = False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
