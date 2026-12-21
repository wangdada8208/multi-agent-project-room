"""Bounded Wave 211A desktop helper runtime invariants (model148).

Anchors only the 20 zero-overlap already-merged workers/xmtp-member/src/helper/** files:
- agentScanCache.ts, displayName.ts, errorBoundary.ts, helperHttpError.ts,
  hubClient.ts, hubError.ts, knownAgents.ts, page/body.ts, page/head.ts,
  page/scriptActions.ts, page/scriptCore.ts, pageHtml.ts, pairingInstall.ts,
  reporterLimits.ts, seatLifecycleLock.ts, seats.ts, server.ts,
  serverSeatRoutes.ts, types.ts, up.ts

Zero overlap with open PRs or sibling waves. All family IDs use ``m148_mem_``.
No credential literals appear in this model or any counterexample output.
"""

from collections import defaultdict
from itertools import product

from model126_backend178b_delivery_routine_share_bounds import register_matrix

MODEL = "wave211a-member-helper-runtime-bounds"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []

AGENT_SCAN_CACHE = "workers/xmtp-member/src/helper/agentScanCache.ts"
DISPLAY_NAME = "workers/xmtp-member/src/helper/displayName.ts"
ERROR_BOUNDARY = "workers/xmtp-member/src/helper/errorBoundary.ts"
HELPER_HTTP_ERROR = "workers/xmtp-member/src/helper/helperHttpError.ts"
HUB_CLIENT = "workers/xmtp-member/src/helper/hubClient.ts"
HUB_ERROR = "workers/xmtp-member/src/helper/hubError.ts"
KNOWN_AGENTS = "workers/xmtp-member/src/helper/knownAgents.ts"
PAGE_BODY = "workers/xmtp-member/src/helper/page/body.ts"
PAGE_HEAD = "workers/xmtp-member/src/helper/page/head.ts"
PAGE_SCRIPT_ACTIONS = "workers/xmtp-member/src/helper/page/scriptActions.ts"
PAGE_SCRIPT_CORE = "workers/xmtp-member/src/helper/page/scriptCore.ts"
PAGE_HTML = "workers/xmtp-member/src/helper/pageHtml.ts"
PAIRING_INSTALL = "workers/xmtp-member/src/helper/pairingInstall.ts"
REPORTER_LIMITS = "workers/xmtp-member/src/helper/reporterLimits.ts"
SEAT_LIFECYCLE_LOCK = "workers/xmtp-member/src/helper/seatLifecycleLock.ts"
SEATS = "workers/xmtp-member/src/helper/seats.ts"
SERVER = "workers/xmtp-member/src/helper/server.ts"
SERVER_SEAT_ROUTES = "workers/xmtp-member/src/helper/serverSeatRoutes.ts"
TYPES = "workers/xmtp-member/src/helper/types.ts"
UP = "workers/xmtp-member/src/helper/up.ts"


def matrix(path, family, fragments, rows, evaluate, faults, *, gap=2400):
    register_matrix(CHECKS, SOURCE_ANCHORS, path, family, fragments, rows, evaluate, faults, gap=gap)


def observable_rows(rows, evaluate, faults):
    for name, state, expected in rows:
        if any(evaluate(state, fault) != expected for fault in faults):
            yield name, state, expected


def computed_rows(items, evaluate):
    for name, state in items:
        yield name, state, evaluate(state, None)


def bool_items(bits):
    labels = tuple(f"b{i}" for i in range(bits))
    for vals in product((False, True), repeat=bits):
        yield "-".join(f"{lbl}{int(v)}" for lbl, v in zip(labels, vals)), vals


# ==============================================================================
# 1. workers/xmtp-member/src/helper/agentScanCache.ts
# ==============================================================================

def _mem_scan_cache_read(state, fault):
    ttl_valid, has_snapshot, fresh_ttl, clock_back, same_gen = state
    if not ttl_valid and fault != "allow-bad-ttl":
        return "throw_ttl"
    if clock_back and has_snapshot and fault != "ignore-rollback":
        return "refresh_stale"
    if not has_snapshot and fault != "skip-cold":
        return "start_scan"
    if fresh_ttl and same_gen and fault != "drop-hit":
        return "cache_hit"
    return "stale_while_revalidate"


matrix(AGENT_SCAN_CACHE, "m148_mem_scan_cache_read", (
    'if (!Number.isFinite(ttlMs) || ttlMs < 0) throw new Error("invalid_agent_scan_ttl");',
    "if (t < lastNow && snapshot) snapshot.completedAt = Number.NEGATIVE_INFINITY;",
    "if (inFlight.generation === generation) return inFlight.promise.then((agents) => cloneAgents(agents));",
    "if (!snapshot) return startScan();",
    "if (now() - snapshot.completedAt < ttlMs) return cloneAgents(snapshot.agents);",
), observable_rows(
    computed_rows(bool_items(5), _mem_scan_cache_read),
    _mem_scan_cache_read,
    ("allow-bad-ttl", "ignore-rollback", "skip-cold", "drop-hit"),
), _mem_scan_cache_read, ("allow-bad-ttl", "ignore-rollback", "skip-cold", "drop-hit"), gap=4000)


def _mem_scan_cache_commit(state, fault):
    same_gen, current_inflight, valid_elapsed = state
    commit = "store" if (same_gen and fault != "commit-stale-gen") else "discard"
    clear = "clear" if (current_inflight and fault != "clear-other") else "keep"
    dur = "elapsed" if (valid_elapsed and fault != "allow-neg-dur") else "zero"
    return f"{commit}:{clear}:{dur}"


matrix(AGENT_SCAN_CACHE, "m148_mem_scan_cache_commit", (
    "if (scanGeneration === generation) {",
    "snapshot = { agents, completedAt: now(), generation: scanGeneration };",
    "if (inFlight === current) inFlight = null;",
    "return Number.isFinite(elapsed) && elapsed >= 0 ? elapsed : 0;",
), observable_rows(
    computed_rows(bool_items(3), _mem_scan_cache_commit),
    _mem_scan_cache_commit,
    ("commit-stale-gen", "clear-other", "allow-neg-dur"),
), _mem_scan_cache_commit, ("commit-stale-gen", "clear-other", "allow-neg-dur"))


# ==============================================================================
# 2. workers/xmtp-member/src/helper/displayName.ts
# ==============================================================================

def _mem_display_name_clean(state, fault):
    is_string, has_special_filler, non_empty_after, over_cap = state
    if not is_string and fault != "allow-nonstring":
        return "null"
    if has_special_filler and fault != "skip-filler":
        return "scrubbed_recurse"
    if not non_empty_after and fault != "allow-blank":
        return "null"
    if over_cap and fault != "skip-cap":
        return "truncated"
    return "clean"


matrix(DISPLAY_NAME, "m148_mem_display_name_clean", (
    'if (typeof value !== "string") return null;',
    "const f = sf(value); if (f) return cleanDisplayName(f, maxLength);",
    "const cap = Number.isFinite(maxLength) && maxLength > 0 ? Math.max(1, Math.floor(maxLength)) : 64;",
    "if (!printable) return null;",
    'return [...printable].slice(0, cap).join("");',
), observable_rows(
    computed_rows(bool_items(4), _mem_display_name_clean),
    _mem_display_name_clean,
    ("allow-nonstring", "skip-filler", "allow-blank", "skip-cap"),
), _mem_display_name_clean, ("allow-nonstring", "skip-filler", "allow-blank", "skip-cap"))


# ==============================================================================
# 3. workers/xmtp-member/src/helper/errorBoundary.ts
# ==============================================================================

def _mem_error_status_bound(state, fault):
    allow_zero, is_safe_int, ge_0, ge_400, le_599 = state
    if allow_zero:
        return "pass" if (is_safe_int and ge_0 and le_599 and fault != "drop-zero") else "zero"
    return "pass" if (is_safe_int and ge_400 and le_599 and fault != "drop-400") else "500"


matrix(ERROR_BOUNDARY, "m148_mem_error_status_bound", (
    "export function boundedHttpErrorStatus(status: unknown, options: { allowZero?: boolean } = {}): number {",
    "if (options.allowZero) {",
    "return Number.isSafeInteger(status) && (status as number) >= 0 && (status as number) <= 599 ? status as number : 0;",
    "return Number.isSafeInteger(status) && (status as number) >= 400 && (status as number) <= 599 ? status as number : 500;",
), observable_rows(
    computed_rows(bool_items(5), _mem_error_status_bound),
    _mem_error_status_bound,
    ("drop-zero", "drop-400"),
), _mem_error_status_bound, ("drop-zero", "drop-400"))


def _mem_error_sanitize_segment(state, fault):
    has_cf, joined_more, spaced_more, joined_shorter, empty_msg = state
    if empty_msg and fault != "allow-empty":
        return "safe_fallback"
    if not has_cf:
        return "direct_redact"
    if joined_more and fault != "skip-joined":
        return "joined"
    if spaced_more and fault != "skip-spaced":
        return "spaced"
    if joined_shorter and fault != "skip-shorter":
        return "joined"
    return "spaced"


matrix(ERROR_BOUNDARY, "m148_mem_error_sanitize_segment", (
    "if (!INVISIBLE_FORMAT_RE.test(segment)) return segment;",
    "if (joinedCount > spacedCount) return joined;",
    "if (spacedCount > joinedCount) return spaced;",
    "return joined.length < spaced.length ? joined : spaced;",
    'if (typeof message !== "string" || !message.trim()) return safeFallback;',
), observable_rows(
    computed_rows(bool_items(5), _mem_error_sanitize_segment),
    _mem_error_sanitize_segment,
    ("allow-empty", "skip-joined", "skip-spaced", "skip-shorter"),
), _mem_error_sanitize_segment, ("allow-empty", "skip-joined", "skip-spaced", "skip-shorter"))


# ==============================================================================
# 4. workers/xmtp-member/src/helper/helperHttpError.ts
# ==============================================================================

def _mem_helper_http_error_ctor(state, fault):
    valid_status, valid_msg = state
    s = "status_kept" if (valid_status and fault != "flip-status") else "status_500"
    m = "msg_bounded" if (valid_msg and fault != "drop-fallback") else "fallback"
    return f"{s}:{m}"


matrix(HELPER_HTTP_ERROR, "m148_mem_helper_http_error_ctor", (
    "export class HelperHttpError extends Error {",
    'super(boundedHttpErrorMessage(message, "helper_error"));',
    "this.status = boundedHttpErrorStatus(status);",
), observable_rows(
    computed_rows(bool_items(2), _mem_helper_http_error_ctor),
    _mem_helper_http_error_ctor,
    ("flip-status", "drop-fallback"),
), _mem_helper_http_error_ctor, ("flip-status", "drop-fallback"))


# ==============================================================================
# 5. workers/xmtp-member/src/helper/hubError.ts
# ==============================================================================

def _mem_hub_error_ctor(state, fault):
    allow_zero_ok, strict_revoked_true = state
    s = "status_kept" if (allow_zero_ok and fault != "flip-status") else "status_0"
    r = "revoked" if (strict_revoked_true and fault != "coerce-revoked") else "not_revoked"
    return f"{s}:{r}"


matrix(HUB_ERROR, "m148_mem_hub_error_ctor", (
    "export class HubError extends Error {",
    'super(boundedHttpErrorMessage(message, "hub_request_failed"));',
    "this.status = boundedHttpErrorStatus(status, { allowZero: true });",
    "this.revoked = revoked === true;",
), observable_rows(
    computed_rows(bool_items(2), _mem_hub_error_ctor),
    _mem_hub_error_ctor,
    ("flip-status", "coerce-revoked"),
), _mem_hub_error_ctor, ("flip-status", "coerce-revoked"))


# ==============================================================================
# 6. workers/xmtp-member/src/helper/hubClient.ts
# ==============================================================================

def _mem_hub_seat_lease_verify(state, fault):
    is_revoked, finite_times, not_future, within_lease, extends_deadline = state
    if is_revoked and fault != "resurrect-revoked":
        return "revoked"
    if not finite_times and fault != "allow-nan":
        return "ignored"
    if (not not_future or not within_lease) and fault != "allow-expired":
        return "ignored"
    if not extends_deadline and fault != "shrink-deadline":
        return "ignored"
    return "online"


matrix(HUB_CLIENT, "m148_mem_hub_seat_lease_verify", (
    'if (state === "revoked") return;',
    "if (!Number.isFinite(verifiedAt) || !Number.isFinite(current)) return;",
    'if (state === "revoked" || verifiedAt > current || verifiedAt + SEAT_LEASE_MS <= current) return;',
    "if (verifiedAt + SEAT_LEASE_MS <= deadline) return;",
    'state = "online";',
), observable_rows(
    computed_rows(bool_items(5), _mem_hub_seat_lease_verify),
    _mem_hub_seat_lease_verify,
    ("resurrect-revoked", "allow-nan", "allow-expired", "shrink-deadline"),
), _mem_hub_seat_lease_verify, ("resurrect-revoked", "allow-nan", "allow-expired", "shrink-deadline"))


def _mem_hub_call_boundary(state, fault):
    authed, has_token, clean_token, network_ok, res_ok, is_204 = state
    if authed and (not has_token or not clean_token) and fault != "skip-auth":
        return "err_401"
    if not network_ok and fault != "leak-net-err":
        return "err_0"
    if not res_ok and fault != "skip-res-ok":
        return "err_status"
    if is_204 and fault != "parse-204":
        return "undefined"
    return "validated"


matrix(HUB_CLIENT, "m148_mem_hub_call_boundary", (
    "if (!helperToken) throw new HubError(401,",
    'if (typeof helperToken !== "string" || /[\\x00-\\x1f\\x7f]/.test(helperToken)) {',
    "throw new HubError(0, `hub request failed: ${method} ${apiPath} network error`);",
    "const revocationBodyExpected = apiPath === \"/api/v1/helpers/me/heartbeat\" &&",
    "if (res.status === 204) return undefined as T;",
    'if (valid === null) throw new Error("hub_response_schema");',
), observable_rows(
    computed_rows(bool_items(6), _mem_hub_call_boundary),
    _mem_hub_call_boundary,
    ("skip-auth", "leak-net-err", "skip-res-ok", "parse-204"),
), _mem_hub_call_boundary, ("skip-auth", "leak-net-err", "skip-res-ok", "parse-204"))


def _mem_hub_valid_heartbeat(state, fault):
    is_record, bool_revoked, valid_stop, valid_pause, valid_rooms = state
    if not is_record and fault != "skip-rec":
        return "null"
    if not bool_revoked and fault != "skip-rev":
        return "null"
    if not valid_stop and fault != "skip-stop":
        return "null"
    if not valid_pause and fault != "skip-pause":
        return "null"
    if not valid_rooms and fault != "skip-rooms":
        return "null"
    return "valid"


matrix(HUB_CLIENT, "m148_mem_hub_valid_heartbeat", (
    'if (!isRecord(value) || typeof value.revoked !== "boolean" || !isStringArray(value.seats_to_stop)) return null;',
    "if (!validSeatIdList(value.seats_to_stop)) return null;",
    "if (value.seats_to_pause !== undefined && !validSeatIdList(value.seats_to_pause)) return null;",
    "if (!Array.isArray(value.rooms) || value.rooms.length > 1024) return null;",
    "if (entry.settings_json !== null && !isRecord(entry.settings_json)) return null;",
), observable_rows(
    computed_rows(bool_items(5), _mem_hub_valid_heartbeat),
    _mem_hub_valid_heartbeat,
    ("skip-rec", "skip-rev", "skip-stop", "skip-pause", "skip-rooms"),
), _mem_hub_valid_heartbeat, ("skip-rec", "skip-rev", "skip-stop", "skip-pause", "skip-rooms"))


def _mem_hub_valid_seat_grant(state, fault):
    valid_seat_id, non_empty_strs, printable_token, valid_senders, bounded_senders = state
    if not non_empty_strs and fault != "skip-empty":
        return "null"
    if not valid_seat_id and fault != "skip-seatid":
        return "null"
    if not printable_token and fault != "skip-token":
        return "null"
    if (not valid_senders or not bounded_senders) and fault != "skip-senders":
        return "null"
    return "valid"


matrix(HUB_CLIENT, "m148_mem_hub_valid_seat_grant", (
    "if (!isNonEmptyString(seatId) || !isNonEmptyString(roomId) || !isNonEmptyString(roomName)) return null;",
    "if (!SEAT_ID_WIRE_RE.test(seatId) || !boundedWireString(roomId, 128) || !boundedWireString(roomName, 4096) ||",
    "isPrintableAsciiText(agentToken, 4096) ||",
    "value.allowed_senders.length > 1024 || !value.allowed_senders.every((sender) => XMTP_ADDRESS_WIRE_RE.test(sender))) return null;",
), observable_rows(
    computed_rows(bool_items(5), _mem_hub_valid_seat_grant),
    _mem_hub_valid_seat_grant,
    ("skip-empty", "skip-seatid", "skip-token", "skip-senders"),
), _mem_hub_valid_seat_grant, ("skip-empty", "skip-seatid", "skip-token", "skip-senders"))


def _mem_hub_valid_pair_and_ingest(state, fault):
    pair_ok, ascii_tok, safe_accepted, non_neg_counts = state
    if not pair_ok and fault != "skip-pair":
        return "pair_null"
    if not ascii_tok and fault != "allow-ctrl-tok":
        return "pair_null"
    if (not safe_accepted or not non_neg_counts) and fault != "allow-bad-ingest":
        return "ingest_null"
    return "ok"


matrix(HUB_CLIENT, "m148_mem_hub_valid_pair_and_ingest", (
    "if (!isNonEmptyString(helperId) || !isNonEmptyString(helperToken) || !isNonEmptyString(ownerUserId) || !isNonEmptyString(ownerDisplayName)) return null;",
    "!isPrintableAsciiText(helperToken, 4096) ||",
    "if (!isRecord(value) || !Number.isSafeInteger(value.accepted) || !Number.isSafeInteger(value.duplicates)) return null;",
    "if ((value.accepted as number) < 0 || (value.duplicates as number) < 0) return null;",
), observable_rows(
    computed_rows(bool_items(4), _mem_hub_valid_pair_and_ingest),
    _mem_hub_valid_pair_and_ingest,
    ("skip-pair", "allow-ctrl-tok", "allow-bad-ingest"),
), _mem_hub_valid_pair_and_ingest, ("skip-pair", "allow-ctrl-tok", "allow-bad-ingest"), gap=6000)


# ==============================================================================
# 7. workers/xmtp-member/src/helper/knownAgents.ts
# ==============================================================================

def _mem_agents_loopback_gateway(state, fault):
    valid_len, no_bad_chars, valid_host, no_leading_zero, valid_port = state
    if (not valid_len or not no_bad_chars) and fault != "allow-bad-chars":
        return "null"
    if not valid_host and fault != "allow-remote":
        return "null"
    if not no_leading_zero and fault != "allow-octal":
        return "null"
    if not valid_port and fault != "allow-bad-port":
        return "null"
    return "loopback_v1"


matrix(KNOWN_AGENTS, "m148_mem_agents_loopback_gateway", (
    "if (!trimmed || trimmed.length > 128 || /[\\s/?#]/.test(trimmed)) return null;",
    'if (ipv4[1].split(".").some((part) => /^0\\d/.test(part))) return null;',
    "if (octets.some((part) => part > 255)) return null;",
    "if (!Number.isInteger(parsed) || parsed < 1 || parsed > 65535) return null;",
    "return `http://${host}${port}/v1`;",
), observable_rows(
    computed_rows(bool_items(5), _mem_agents_loopback_gateway),
    _mem_agents_loopback_gateway,
    ("allow-bad-chars", "allow-remote", "allow-octal", "allow-bad-port"),
), _mem_agents_loopback_gateway, ("allow-bad-chars", "allow-remote", "allow-octal", "allow-bad-port"))


def _mem_agents_sanitize_discovered(state, fault):
    is_string, non_empty, has_abs_path, compacted_redacted = state
    if not is_string and fault != "allow-nonstring":
        return "undef"
    if not non_empty and fault != "allow-empty":
        return "undef"
    if has_abs_path and fault != "leak-path":
        return "undef"
    if compacted_redacted and fault != "drop-compact":
        return "redacted_compact"
    return "clean"


matrix(KNOWN_AGENTS, "m148_mem_agents_sanitize_discovered", (
    'if (typeof input !== "string") return undefined;',
    "if (!cleaned) return undefined;",
    "if (/(^|[^\\p{L}\\p{N}_./\\\\-])(?:\\/+|~[\\\\/]|[A-Za-z]:[\\\\/]|\\\\\\\\)/u.test(cleaned)) return undefined;",
    'const best = compacted !== compactedRaw && compacted.includes("[REDACTED") ? compacted : spaced;',
), observable_rows(
    computed_rows(bool_items(4), _mem_agents_sanitize_discovered),
    _mem_agents_sanitize_discovered,
    ("allow-nonstring", "allow-empty", "leak-path", "drop-compact"),
), _mem_agents_sanitize_discovered, ("allow-nonstring", "allow-empty", "leak-path", "drop-compact"))


def _mem_agents_codex_sandbox(state, fault):
    binary_found, marker_exists, is_codex, sandbox_ready, not_symlink = state
    if not binary_found and fault != "emit-missing-bin":
        return "null"
    if not not_symlink and fault != "follow-symlink":
        return "needs-login"
    if is_codex and not sandbox_ready and fault != "codex-ready-without-sandbox":
        return "unknown"
    if marker_exists and fault != "skip-marker":
        return "likely-ready"
    return "needs-login"


matrix(KNOWN_AGENTS, "m148_mem_agents_codex_sandbox", (
    "if (!binaryPath) return null;",
    'if (spec.kind === "codex") {',
    'if (!sandboxReady) loginState = "unknown";',
    "if (st.isSymbolicLink()) return false;",
), observable_rows(
    computed_rows(bool_items(5), _mem_agents_codex_sandbox),
    _mem_agents_codex_sandbox,
    ("emit-missing-bin", "follow-symlink", "codex-ready-without-sandbox", "skip-marker"),
), _mem_agents_codex_sandbox, ("emit-missing-bin", "follow-symlink", "codex-ready-without-sandbox", "skip-marker"), gap=12000)


def _mem_agents_expanded_path(state, fault):
    has_delim, has_ctrl, is_abs, already_seen = state
    if (has_delim or has_ctrl) and fault != "allow-delim":
        return "skip"
    if not is_abs and fault != "allow-rel":
        return "skip"
    if already_seen and fault != "allow-dup":
        return "skip"
    return "push"


matrix(KNOWN_AGENTS, "m148_mem_agents_expanded_path", (
    "if (cleaned.includes(path.posix.delimiter) || /[\\p{Cc}\\p{Cs}]/u.test(cleaned)) return;",
    "if (!cleaned || !absoluteDir(cleaned) || seen.has(cleaned)) return;",
    "seen.add(cleaned);",
    "entries.push(cleaned);",
), observable_rows(
    computed_rows(bool_items(4), _mem_agents_expanded_path),
    _mem_agents_expanded_path,
    ("allow-delim", "allow-rel", "allow-dup"),
), _mem_agents_expanded_path, ("allow-delim", "allow-rel", "allow-dup"))


def _mem_agents_magpie_dedupe(state, fault):
    has_model, has_gateway, cli_detected, dup_magpie_key = state
    if cli_detected and has_model and fault != "duplicate-cli":
        return "boost_existing_cli"
    if not has_model or not has_gateway:
        return "skip"
    if dup_magpie_key and fault != "emit-dup-magpie":
        return "deduped_skip"
    return "emit_magpie"


matrix(KNOWN_AGENTS, "m148_mem_agents_magpie_dedupe", (
    "if (row.model !== null) {",
    'const a = out.find((x) => x.key === agentKey && x.source === "detected");',
    'if (a && a.loginState === "needs-login") a.loginState = "likely-ready";',
    "if (a) continue;",
    "if (emittedMagpieKeys.has(agent.key)) return false;",
), observable_rows(
    computed_rows(bool_items(4), _mem_agents_magpie_dedupe),
    _mem_agents_magpie_dedupe,
    ("duplicate-cli", "emit-dup-magpie"),
), _mem_agents_magpie_dedupe, ("duplicate-cli", "emit-dup-magpie"))


# ==============================================================================
# 8. workers/xmtp-member/src/helper/page/body.ts
# ==============================================================================

def _mem_page_body_sections(state, fault):
    has_receipt, has_pair, has_agents, has_integrations, has_seats = state
    if not has_receipt and fault != "drop-receipt":
        return "missing_receipt"
    if not has_pair and fault != "drop-pair":
        return "missing_pair"
    if not has_agents and fault != "drop-agents":
        return "missing_agents"
    if not has_integrations and fault != "drop-integrations":
        return "missing_integrations"
    if not has_seats and fault != "drop-seats":
        return "missing_seats"
    return "complete"


matrix(PAGE_BODY, "m148_mem_page_body_sections", (
    'id="permission-receipt-section"',
    'id="pair-section"',
    'id="pair-device-label"',
    'id="agent-integrations-card"',
    'id="m-apikey" type="password" autocomplete="off"',
    'id="seats"',
), observable_rows(
    computed_rows(bool_items(5), _mem_page_body_sections),
    _mem_page_body_sections,
    ("drop-receipt", "drop-pair", "drop-agents", "drop-integrations", "drop-seats"),
), _mem_page_body_sections, ("drop-receipt", "drop-pair", "drop-agents", "drop-integrations", "drop-seats"), gap=4000)


# ==============================================================================
# 9. workers/xmtp-member/src/helper/page/head.ts
# ==============================================================================

def _mem_page_head_tokens(state, fault):
    has_utf8, has_viewport, has_canvas, has_btn_danger = state
    if not has_utf8 and fault != "drop-utf8":
        return "missing"
    if not has_viewport and fault != "drop-viewport":
        return "missing"
    if not has_canvas and fault != "drop-canvas":
        return "missing"
    if not has_btn_danger and fault != "drop-btn":
        return "missing"
    return "ok"


matrix(PAGE_HEAD, "m148_mem_page_head_tokens", (
    '<meta charset="utf-8">',
    '<meta name="viewport" content="width=device-width, initial-scale=1">',
    "--bg-canvas: #f5f5f7;",
    ".btn-danger {",
), observable_rows(
    computed_rows(bool_items(4), _mem_page_head_tokens),
    _mem_page_head_tokens,
    ("drop-utf8", "drop-viewport", "drop-canvas", "drop-btn"),
), _mem_page_head_tokens, ("drop-utf8", "drop-viewport", "drop-canvas", "drop-btn"), gap=7000)


# ==============================================================================
# 10. workers/xmtp-member/src/helper/page/scriptActions.ts
# ==============================================================================

def _mem_page_actions_hash_scrub(state, fault):
    has_hash, has_bootstrap, paired, has_pair_code, has_ticket = state
    if has_hash and fault != "skip-scrub":
        scrubbed = "scrubbed"
    else:
        scrubbed = "none"
    if has_bootstrap and fault != "skip-bootstrap":
        flow = "bootstrap_session"
    elif (not paired) and has_pair_code and fault != "skip-pair":
        flow = "auto_pair"
    elif paired and has_ticket and fault != "skip-ticket":
        flow = "join_ticket"
    else:
        flow = "idle"
    return f"{scrubbed}:{flow}"


matrix(PAGE_SCRIPT_ACTIONS, "m148_mem_page_actions_hash_scrub", (
    'history.replaceState({}, "", location.pathname + location.search);',
    'if (hashIntent && hashIntent.bootstrap) {',
    'if (!paired && hashIntent && hashIntent.pairCode) {',
    "if (pendingTicket) {",
    "await joinTicket(ticketToJoin.ticket, ticketToJoin.agent);",
), observable_rows(
    computed_rows(bool_items(5), _mem_page_actions_hash_scrub),
    _mem_page_actions_hash_scrub,
    ("skip-scrub", "skip-bootstrap", "skip-pair", "skip-ticket"),
), _mem_page_actions_hash_scrub, ("skip-scrub", "skip-bootstrap", "skip-pair", "skip-ticket"), gap=6000)


# ==============================================================================
# 11. workers/xmtp-member/src/helper/page/scriptCore.ts
# ==============================================================================

def _mem_page_core_security(state, fault):
    safe_origin, loopback_url, is_get, has_cap, reason_session_req = state
    if reason_session_req and fault != "keep-cap":
        return "clear_cap"
    if not is_get and has_cap and fault != "drop-cap-hdr":
        return "with_cap"
    if safe_origin and loopback_url:
        return "safe_loopback"
    if safe_origin:
        return "safe_origin"
    return "unsafe"


matrix(PAGE_SCRIPT_CORE, "m148_mem_page_core_security", (
    'return (u.protocol === "http:" || u.protocol === "https:") && u.origin !== "null" ? u.origin : "";',
    'headers: method !== "GET" && localCapability ? { ...H, "X-MAPR-Capability": localCapability } : H,',
    'if (data.reason === "local_session_required") {',
    'setLocalCapability("");',
    'return h === "127.0.0.1" || h === "localhost" || h === "::1" || h === "[::1]";',
), observable_rows(
    computed_rows(bool_items(5), _mem_page_core_security),
    _mem_page_core_security,
    ("keep-cap", "drop-cap-hdr"),
), _mem_page_core_security, ("keep-cap", "drop-cap-hdr"))


# ==============================================================================
# 12. workers/xmtp-member/src/helper/pageHtml.ts
# ==============================================================================

def _mem_page_html_assembly(state, fault):
    has_head, has_body, has_core, has_render, has_actions = state
    if not has_head and fault != "drop-head":
        return "broken"
    if not has_body and fault != "drop-body":
        return "broken"
    if not has_core and fault != "drop-core":
        return "broken"
    if not has_render and fault != "drop-render":
        return "broken"
    if not has_actions and fault != "drop-actions":
        return "broken"
    return "assembled"


matrix(PAGE_HTML, "m148_mem_page_html_assembly", (
    "export const HELPER_PAGE_HTML = HELPER_PAGE_HEAD",
    "+ HELPER_PAGE_BODY",
    "+ HELPER_PAGE_SCRIPT_CORE",
    "+ HELPER_PAGE_SCRIPT_RENDERING",
    "+ HELPER_PAGE_SCRIPT_ACTIONS;",
), observable_rows(
    computed_rows(bool_items(5), _mem_page_html_assembly),
    _mem_page_html_assembly,
    ("drop-head", "drop-body", "drop-core", "drop-render", "drop-actions"),
), _mem_page_html_assembly, ("drop-head", "drop-body", "drop-core", "drop-render", "drop-actions"))


# ==============================================================================
# 13. workers/xmtp-member/src/helper/pairingInstall.ts
# ==============================================================================

def _mem_pairing_device_label(state, fault):
    is_string, non_empty, le_24, no_ctrl, has_visible = state
    if (not is_string or not non_empty) and fault != "allow-empty":
        return "undef"
    if not le_24 and fault != "allow-long":
        return "undef"
    if not no_ctrl and fault != "allow-ctrl":
        return "undef"
    if not has_visible and fault != "allow-invisible":
        return "undef"
    return "valid"


matrix(PAIRING_INSTALL, "m148_mem_pairing_device_label", (
    "export const MAX_DEVICE_LABEL_CHARS = 24;",
    'if (typeof raw !== "string") return undefined;',
    "if (trimmed.length === 0) return undefined;",
    "if ([...trimmed].length > MAX_DEVICE_LABEL_CHARS) return undefined;",
    "if (CONTROL_CHARS.test(trimmed)) return undefined;",
    "if (hasUnicodeControlText(trimmed, { allowJoiners: true })) return undefined;",
    "if (visible.length === 0) return undefined;",
), observable_rows(
    computed_rows(bool_items(5), _mem_pairing_device_label),
    _mem_pairing_device_label,
    ("allow-empty", "allow-long", "allow-ctrl", "allow-invisible"),
), _mem_pairing_device_label, ("allow-empty", "allow-long", "allow-ctrl", "allow-invisible"))


def _mem_pairing_artifact_resolve(state, fault):
    dir_safe, is_file, not_symlink, size_ok, size_unchanged = state
    if not dir_safe and fault != "follow-dir-link":
        return "null"
    if (not is_file or not not_symlink) and fault != "follow-file-link":
        return "skip"
    if not size_ok and fault != "allow-bad-size":
        return "skip"
    if not size_unchanged and fault != "allow-raced":
        return "throw"
    return "meta"


matrix(PAIRING_INSTALL, "m148_mem_pairing_artifact_resolve", (
    "if (!dirInfo.isDirectory() || dirInfo.isSymbolicLink()) return null;",
    'const noFollow = "O_NOFOLLOW" in constants ? constants.O_NOFOLLOW : 0;',
    'if (!info.isFile() || info.size <= 0 || info.size > maxBytes) throw new Error("install_artifact_unsafe");',
    'if (offset !== info.size) throw new Error("install_artifact_changed");',
    "if (info.isSymbolicLink()) continue;",
), observable_rows(
    computed_rows(bool_items(5), _mem_pairing_artifact_resolve),
    _mem_pairing_artifact_resolve,
    ("follow-dir-link", "follow-file-link", "allow-bad-size", "allow-raced"),
), _mem_pairing_artifact_resolve, ("follow-dir-link", "follow-file-link", "allow-bad-size", "allow-raced"), gap=3500)


# ==============================================================================
# 14. workers/xmtp-member/src/helper/reporterLimits.ts
# ==============================================================================

def _mem_reporter_delay_ms(state, fault):
    defined, finite, ge_min, le_max = state
    if (not defined or not finite or not ge_min) and fault != "use-raw":
        return "fallback"
    if not le_max and fault != "no-clamp":
        return "clamped_max"
    return "floored_value"


matrix(REPORTER_LIMITS, "m148_mem_reporter_delay_ms", (
    "export const MAX_REPORTER_TARGETS = 1024;",
    "const MAX_TIMER_DELAY_MS = 2_147_483_647;",
    "return value !== undefined && Number.isFinite(value) && value >= min",
    "? Math.min(MAX_TIMER_DELAY_MS, Math.floor(value))",
    ": fallback;",
), observable_rows(
    computed_rows(bool_items(4), _mem_reporter_delay_ms),
    _mem_reporter_delay_ms,
    ("use-raw", "no-clamp"),
), _mem_reporter_delay_ms, ("use-raw", "no-clamp"))


# ==============================================================================
# 15. workers/xmtp-member/src/helper/seatLifecycleLock.ts
# ==============================================================================

def _mem_seat_lifecycle_lock(state, fault):
    prev_resolved, prev_rejected = state
    if prev_rejected and fault != "poison-chain":
        return "chain_recovered"
    if prev_resolved and fault != "break-serial":
        return "serialized_next"
    return "waiting"


matrix(SEAT_LIFECYCLE_LOCK, "m148_mem_seat_lifecycle_lock", (
    "const run = seatLifecycleChain.then(operation);",
    "seatLifecycleChain = run.then(() => undefined, () => undefined);",
    "return run;",
), observable_rows(
    computed_rows(bool_items(2), _mem_seat_lifecycle_lock),
    _mem_seat_lifecycle_lock,
    ("poison-chain", "break-serial"),
), _mem_seat_lifecycle_lock, ("poison-chain", "break-serial"))


# ==============================================================================
# 16. workers/xmtp-member/src/helper/seats.ts
# ==============================================================================

def _mem_seats_record_shape(state, fault):
    not_magic, valid_id, valid_keys, safe_paths, valid_port = state
    if not not_magic and fault != "allow-proto":
        return False
    if not valid_id and fault != "allow-bad-id":
        return False
    if not valid_keys and fault != "allow-bad-keys":
        return False
    if not safe_paths and fault != "allow-traversal":
        return False
    if not valid_port and fault != "allow-bad-port":
        return False
    return True


matrix(SEATS, "m148_mem_seats_record_shape", (
    'if (!value || typeof value !== "object" || Array.isArray(value) || hasMagicSeatRecordKey(value)) return false;',
    'if (!SEAT_ID_RE.test(record.seatId || "")) return false;',
    'if (!XMTP_PRIVATE_KEY_RE.test(record.xmtpWalletKey || "") || !XMTP_PRIVATE_KEY_RE.test(record.xmtpDbEncryptionKey || "")) return false;',
    "if (!Number.isInteger(record.consolePort) || (record.consolePort as number) < 1 || (record.consolePort as number) > 65_535) return false;",
    'if (record.agentKey === "." || record.agentKey === ".." || record.agentKey.includes("/") || record.agentKey.includes("\\\\")) return false;',
), observable_rows(
    computed_rows(bool_items(5), _mem_seats_record_shape),
    _mem_seats_record_shape,
    ("allow-proto", "allow-bad-id", "allow-bad-keys", "allow-traversal", "allow-bad-port"),
), _mem_seats_record_shape, ("allow-proto", "allow-bad-id", "allow-bad-keys", "allow-traversal", "allow-bad-port"))


def _mem_seats_read_security(state, fault):
    valid_id, not_symlink, secure_mode, dir_unchanged, id_matches = state
    if not valid_id and fault != "skip-id":
        return "null"
    if not not_symlink and fault != "follow-symlink":
        return "throw_symlink"
    if not secure_mode and fault != "allow-open-mode":
        return "throw_mode"
    if not dir_unchanged and fault != "allow-dir-race":
        return "throw_race"
    if not id_matches and fault != "allow-id-mismatch":
        return "throw_invalid"
    return "record"


matrix(SEATS, "m148_mem_seats_read_security", (
    "if (!SEAT_ID_RE.test(seatId)) return null;",
    "if (st.isSymbolicLink()) throw new Error(`refusing to read seat record ${seatId}: symlink`);",
    "assertSecureMode(dirSt.mode & 0o777, `seat directory ${seatId}`);",
    "assertSecureMode(st.mode & 0o777, `seat record ${seatId}`);",
    "if (dirStAfter.dev !== dirSt.dev || dirStAfter.ino !== dirSt.ino) throw new Error(",
), observable_rows(
    computed_rows(bool_items(5), _mem_seats_read_security),
    _mem_seats_read_security,
    ("skip-id", "follow-symlink", "allow-open-mode", "allow-dir-race", "allow-id-mismatch"),
), _mem_seats_read_security, ("skip-id", "follow-symlink", "allow-open-mode", "allow-dir-race", "allow-id-mismatch"))


def _mem_seats_exit_reconcile(state, fault):
    same_child, stopping, exit_zero, missing_identity, exhausted = state
    if not same_child and fault != "stale-child-overwrite":
        return "ignore"
    if stopping and fault != "restart-when-stopping":
        return "stopped"
    if exit_zero and fault != "crash-on-zero":
        return "stopped_clean"
    if missing_identity and fault != "retry-corrupt":
        return "corrupt_no_retry"
    if exhausted and fault != "retry-exhausted":
        return "exhausted_stop"
    return "schedule_restart"


matrix(SEATS, "m148_mem_seats_exit_reconcile", (
    "if (!state || state.child !== child) return;",
    "if (state.stopping) {",
    'if (why === "exit code 0") {',
    "if (MISSING_IDENTITY_UPDATE_RE.test(tail)) {",
    "const exhausted = state.failures >= MAX_FAILURES;",
    "if (exhausted) return;",
), observable_rows(
    computed_rows(bool_items(5), _mem_seats_exit_reconcile),
    _mem_seats_exit_reconcile,
    ("stale-child-overwrite", "restart-when-stopping", "crash-on-zero", "retry-corrupt", "retry-exhausted"),
), _mem_seats_exit_reconcile, ("stale-child-overwrite", "restart-when-stopping", "crash-on-zero", "retry-corrupt", "retry-exhausted"))


def _mem_seats_xmtp_env_and_cancel(state, fault):
    known_env, prod_legacy, ticket_valid, same_gen = state
    env = "allowlisted" if (known_env and fault != "passthrough-env") else "dev"
    if prod_legacy and known_env and fault != "skip-prod-legacy":
        dir_kind = "legacy_root"
    else:
        dir_kind = "env_subdir"
    if (not ticket_valid or not same_gen) and fault != "allow-cancelled-spawn":
        spawn = "abort"
    else:
        spawn = "start"
    return f"{env}:{dir_kind}:{spawn}"


matrix(SEATS, "m148_mem_seats_xmtp_env", (
    'return KNOWN_XMTP_ENVS.has(normalized) ? normalized : "dev";',
    'if (effective === "production" && (await legacyXmtpDbFiles(baseDir)).length) {',
    "return baseDir;",
    "const dir = path.join(baseDir, effective);",
    "await copyLegacyXmtpDb(baseDir, dir);",
), observable_rows(
    computed_rows(bool_items(4), _mem_seats_xmtp_env_and_cancel),
    _mem_seats_xmtp_env_and_cancel,
    ("passthrough-env", "skip-prod-legacy", "allow-cancelled-spawn"),
), _mem_seats_xmtp_env_and_cancel, ("passthrough-env", "skip-prod-legacy", "allow-cancelled-spawn"), gap=7500)


# ==============================================================================
# 17. workers/xmtp-member/src/helper/server.ts
# ==============================================================================

def _mem_server_guard_request(state, fault):
    host_loopback, host_clean, req_owner_write, origin_null, origin_loopback, owner_hdr_1 = state
    if (not host_loopback or not host_clean) and fault != "skip-host":
        return 403
    if req_owner_write:
        if (not origin_null and not origin_loopback) and fault != "allow-hub-write":
            return 403
        if not owner_hdr_1 and fault != "skip-owner-hdr":
            return 403
        return 200
    if (not origin_null and not origin_loopback) and fault != "skip-read-origin":
        return 403
    return 200


matrix(SERVER, "m148_mem_server_guard_request", (
    "if (!host || !isLoopbackHostname(hostHostname(host))) {",
    "if (/[\\x00-\\x1f\\x7f]/.test(host)) {",
    'case "owner-write":',
    "if (origin !== null && !loopbackOrigin) return { ok: false, status: 403 };",
    'if (input.ownerHeader !== "1") return { ok: false, status: 403 };',
    "if (origin !== null && !isSameLoopbackOrigin(origin, input.host)) return { ok: false, status: 403 };",
), observable_rows(
    computed_rows(bool_items(6), _mem_server_guard_request),
    _mem_server_guard_request,
    ("skip-host", "allow-hub-write", "skip-owner-hdr", "skip-read-origin"),
), _mem_server_guard_request, ("skip-host", "allow-hub-write", "skip-owner-hdr", "skip-read-origin"))


def _mem_server_http_framing(state, fault):
    bad_target, bad_cl, over_max, get_has_body, has_te, ambiguous_hdr = state
    if bad_target and fault != "allow-bad-target":
        return 400
    if bad_cl and fault != "allow-bad-cl":
        return 400
    if over_max and fault != "allow-oversize":
        return 413
    if get_has_body and fault != "allow-get-body":
        return 400
    if has_te and fault != "allow-te":
        return 400
    if ambiguous_hdr and fault != "allow-ambiguous":
        return 403
    return 200


matrix(SERVER, "m148_mem_server_http_framing", (
    'const badTarget = !target.startsWith("/") || target.startsWith("//") || target.includes("\\\\") || /[\\s\\x00-\\x1f\\x7f]/.test(target);',
    'rejectBodyAndClose(400, "bad_content_length");',
    'if (declaredLength > MAX_BODY) {',
    'if (["GET", "HEAD", "OPTIONS"].includes(method) && (declaredLength > 0 || hasTransferEncoding)) {',
    'if (hasTransferEncoding) {',
    "if (ambiguousSecurityHeader) {",
), observable_rows(
    computed_rows(bool_items(6), _mem_server_http_framing),
    _mem_server_http_framing,
    ("allow-bad-target", "allow-bad-cl", "allow-oversize", "allow-get-body", "allow-te", "allow-ambiguous"),
), _mem_server_http_framing, ("allow-bad-target", "allow-bad-cl", "allow-oversize", "allow-get-body", "allow-te", "allow-ambiguous"), gap=3500)


def _mem_server_pair_gate(state, fault):
    has_code, valid_code, has_label, valid_label, pairing_busy = state
    if not has_code and fault != "allow-empty-code":
        return 400
    if not valid_code and fault != "allow-bad-code":
        return 400
    if has_label and not valid_label and fault != "truncate-label":
        return 400
    if pairing_busy and fault != "allow-concurrent":
        return 409
    return 200


matrix(SERVER, "m148_mem_server_pair_gate", (
    'if (!code) throw new HelperHttpError(400, "code_required");',
    'if (code.length > 256 || HIDDEN_IDENTIFIER_RE.test(code)) throw new HelperHttpError(400, "code_invalid");',
    'if (hasLabel && deviceLabel === undefined) throw new HelperHttpError(400, "device_label_invalid");',
    'if (pairing) throw new HelperHttpError(409, "pairing_in_progress");',
    "if (deps.config()?.helperToken) requireLocalSession();",
), observable_rows(
    computed_rows(bool_items(5), _mem_server_pair_gate),
    _mem_server_pair_gate,
    ("allow-empty-code", "allow-bad-code", "truncate-label", "allow-concurrent"),
), _mem_server_pair_gate, ("allow-empty-code", "allow-bad-code", "truncate-label", "allow-concurrent"))


def _mem_server_local_session_gate(state, fault):
    not_pairing, has_session, token_match, origin_ok, cap_match = state
    if not not_pairing and fault != "allow-while-pairing":
        return 403
    if not has_session and fault != "skip-session":
        return 403
    if not token_match and fault != "allow-stale-tok":
        return 403
    if not origin_ok and fault != "allow-cross-origin":
        return 403
    if not cap_match and fault != "skip-cap":
        return 403
    return 200


matrix(SERVER, "m148_mem_server_local_session_gate", (
    "!pairing && localSession && cfg?.helperToken && localSession.helperToken === cfg.helperToken",
    "&& deps.config()?.helperToken === cfg.helperToken",
    "&& (sameOrigin || origin === undefined)",
    "&& matchesCapability(localSession.capability, capabilityHeaders[0]),",
    'if (!hasLocalSession()) throw new HelperHttpError(403, "local_session_required");',
), observable_rows(
    computed_rows(bool_items(5), _mem_server_local_session_gate),
    _mem_server_local_session_gate,
    ("allow-while-pairing", "skip-session", "allow-stale-tok", "allow-cross-origin", "skip-cap"),
), _mem_server_local_session_gate, ("allow-while-pairing", "skip-session", "allow-stale-tok", "allow-cross-origin", "skip-cap"))


# ==============================================================================
# 18. workers/xmtp-member/src/helper/serverSeatRoutes.ts
# ==============================================================================

def _mem_seat_routes_create_guard(state, fault):
    valid_via, safe_agent_key, paired, agent_exists, valid_target = state
    if not valid_via and fault != "allow-bad-via":
        return 400
    if not safe_agent_key and fault != "allow-bad-key":
        return 400
    if not paired and fault != "skip-paired":
        return 409
    if not agent_exists and fault != "skip-agent":
        return 404
    if not valid_target and fault != "skip-target":
        return 400
    return 200


matrix(SERVER_SEAT_ROUTES, "m148_mem_seat_routes_create_guard", (
    'if (via !== "ticket" && via !== "local") httpError(400, "invalid_via");',
    'if (!agentKey) httpError(400, "agent_key_required");',
    'if (!isSafePathToken(agentKey)) httpError(400, "invalid_agent_key");',
    'if (!hub) httpError(409, "not_paired");',
    'if (!agent) httpError(404, "agent_not_found");',
), observable_rows(
    computed_rows(bool_items(5), _mem_seat_routes_create_guard),
    _mem_seat_routes_create_guard,
    ("allow-bad-via", "allow-bad-key", "skip-paired", "skip-agent", "skip-target"),
), _mem_seat_routes_create_guard, ("allow-bad-via", "allow-bad-key", "skip-paired", "skip-agent", "skip-target"))


def _mem_seat_routes_save_and_delete(state, fault):
    has_prev, save_ok, hub_del_ok, hub_del_404 = state
    if not save_ok:
        if (not has_prev) and fault != "delete-existing-on-fail":
            return "compensate_delete"
        return "keep_hub_row"
    if not hub_del_ok and not hub_del_404 and fault != "drop-local-on-hub-err":
        return "err_502_keep_local"
    return "ok_removed"


matrix(SERVER_SEAT_ROUTES, "m148_mem_seat_routes_save_and_delete", (
    "if (!prev) await hub.deleteSeat(grant.seat_id).catch(() => {});",
    "if (!(err instanceof HubError && err.status === 404)) {",
    'throw new HelperHttpError(502, "hub_delete_failed");',
), observable_rows(
    computed_rows(bool_items(4), _mem_seat_routes_save_and_delete),
    _mem_seat_routes_save_and_delete,
    ("delete-existing-on-fail", "drop-local-on-hub-err"),
), _mem_seat_routes_save_and_delete, ("delete-existing-on-fail", "drop-local-on-hub-err"), gap=5500)


def _mem_seat_routes_mode_and_pause(state, fault):
    valid_seat_id, valid_mode, rec_exists, is_paused, is_running = state
    if not valid_seat_id and fault != "allow-bad-seatid":
        return 400
    if not valid_mode and fault != "allow-bad-mode":
        return 400
    if not rec_exists and fault != "skip-404":
        return 404
    if (not is_paused) and is_running and fault != "skip-restart":
        return "restart"
    return "save_only"


matrix(SERVER_SEAT_ROUTES, "m148_mem_seat_routes_mode_and_pause", (
    "assertValidSeatId(seatId);",
    'if (mode !== "active" && mode !== "watch") throw new HelperHttpError(400, "invalid_response_mode");',
    'if (!rec) throw new HelperHttpError(404, "seat_not_found");',
    'const shouldRestart = !rec.pausedAt && current && current.status !== "stopped";',
    "if (shouldRestart) {",
), observable_rows(
    computed_rows(bool_items(5), _mem_seat_routes_mode_and_pause),
    _mem_seat_routes_mode_and_pause,
    ("allow-bad-seatid", "allow-bad-mode", "skip-404", "skip-restart"),
), _mem_seat_routes_mode_and_pause, ("allow-bad-seatid", "allow-bad-mode", "skip-404", "skip-restart"))


# ==============================================================================
# 19. workers/xmtp-member/src/helper/types.ts
# ==============================================================================

def _mem_types_domain_variants(state, fault):
    has_login, has_seat_status, has_response_mode, has_pause_source, has_create_req = state
    if not has_login and fault != "drop-login":
        return "missing"
    if not has_seat_status and fault != "drop-status":
        return "missing"
    if not has_response_mode and fault != "drop-mode":
        return "missing"
    if not has_pause_source and fault != "drop-pause":
        return "missing"
    if not has_create_req and fault != "drop-req":
        return "missing"
    return "valid"


matrix(TYPES, "m148_mem_types_domain_variants", (
    'export type LoginState = "likely-ready" | "needs-login" | "unknown";',
    'export type SeatStatus = "starting" | "running" | "crashed" | "stopped";',
    'export type SeatResponseMode = "active" | "watch";',
    'pausedSource?: "hub" | "local" | null;',
    'export type CreateSeatRequest =',
), observable_rows(
    computed_rows(bool_items(5), _mem_types_domain_variants),
    _mem_types_domain_variants,
    ("drop-login", "drop-status", "drop-mode", "drop-pause", "drop-req"),
), _mem_types_domain_variants, ("drop-login", "drop-status", "drop-mode", "drop-pause", "drop-req"), gap=6500)


# ==============================================================================
# 20. workers/xmtp-member/src/helper/up.ts
# ==============================================================================

def _mem_up_origin_normalize(state, fault):
    matches_http, no_backslash, valid_url, no_userinfo, clean_root = state
    if (not matches_http or not no_backslash or not valid_url) and fault != "allow-bad-origin":
        return "throw"
    if (not no_userinfo or not clean_root) and fault != "allow-path-or-auth":
        return "throw"
    return "origin"


matrix(UP, "m148_mem_up_origin_normalize", (
    "if (!/^https?:\\/\\/[^\\/?#\\s]+\\/?$/i.test(trimmed)) throw new Error(reason);",
    'if (trimmed.includes("\\\\")) throw new Error(reason);',
    'if (url.username || url.password || url.pathname !== "/" || url.search || url.hash) throw new Error(reason);',
    "return url.origin;",
), observable_rows(
    computed_rows(bool_items(5), _mem_up_origin_normalize),
    _mem_up_origin_normalize,
    ("allow-bad-origin", "allow-path-or-auth"),
), _mem_up_origin_normalize, ("allow-bad-origin", "allow-path-or-auth"))


def _mem_up_config_validate(state, fault):
    not_magic, texts_ok, manual_ok, origin_ok = state
    if not not_magic and fault != "allow-proto":
        return "throw"
    if not texts_ok and fault != "allow-bad-text":
        return "throw"
    if not manual_ok and fault != "allow-bad-manual":
        return "throw"
    if not origin_ok and fault != "allow-bad-origin":
        return "throw"
    return "config"


matrix(UP, "m148_mem_up_config_validate", (
    'if (!raw || typeof raw !== "object" || Array.isArray(raw) || hasMagicObjectKey(raw)) throw new Error("helper_config_malformed");',
    "!Array.isArray(c.manualAgents) || c.manualAgents.length > 64 || !c.manualAgents.every(validManualAgent)) {",
    'throw new Error("helper_config_malformed");',
    'c.hubOrigin = normalizeHubOrigin(c.hubOrigin, "helper_config_malformed");',
), observable_rows(
    computed_rows(bool_items(4), _mem_up_config_validate),
    _mem_up_config_validate,
    ("allow-proto", "allow-bad-text", "allow-bad-manual", "allow-bad-origin"),
), _mem_up_config_validate, ("allow-proto", "allow-bad-text", "allow-bad-manual", "allow-bad-origin"))


def _mem_up_manual_agent_policy(state, fault):
    paired, not_magic, under_limit, url_ok, has_secret = state
    if not paired and fault != "skip-paired":
        return 409
    if not not_magic and fault != "allow-proto":
        return 400
    if not under_limit and fault != "allow-overflow":
        return 409
    if not url_ok and fault != "allow-http":
        return 400
    if not has_secret and fault != "allow-no-secret":
        return 400
    return 201


matrix(UP, "m148_mem_up_manual_agent_policy", (
    'if (!cfg?.helperToken) throw new HelperHttpError(409, "not_paired");',
    'if (!input || typeof input !== "object" || Array.isArray(input) || hasMagicObjectKey(input)) {',
    'if (cfg.manualAgents.length >= 64) throw new HelperHttpError(409, "manual_agent_limit_reached");',
    'if (!isAllowedOpenAiBaseUrl(baseUrl)) {',
    'if (!apiKey) throw new HelperHttpError(400, "api_key_required");',
    'if (!isAllowedHttpsOrLoopbackHttpUrl(url)) {',
    'if (!secret) throw new HelperHttpError(400, "secret_required");',
), observable_rows(
    computed_rows(bool_items(5), _mem_up_manual_agent_policy),
    _mem_up_manual_agent_policy,
    ("skip-paired", "allow-proto", "allow-overflow", "allow-http", "allow-no-secret"),
), _mem_up_manual_agent_policy, ("skip-paired", "allow-proto", "allow-overflow", "allow-http", "allow-no-secret"))


def _mem_up_reconcile_pause_stop(state, fault):
    in_stop, in_pause, local_paused, hub_paused = state
    if in_stop and fault != "pause-instead-of-stop":
        return "remove_seat"
    if in_pause:
        return "local_pause_kept" if (local_paused and fault != "overwrite-local") else "hub_pause_set"
    if hub_paused and fault != "keep-hub-pause":
        return "hub_resume_start"
    if local_paused and fault != "auto-resume-local":
        return "local_pause_kept"
    return "running"


matrix(UP, "m148_mem_up_reconcile_pause_stop", (
    "const pauseSet = new Set(res.seats_to_pause ?? []);",
    "const removed = new Set(res.seats_to_stop);",
    "for (const seatId of removed) pauseSet.delete(seatId);",
    'if (rec.pausedSource !== "local") rec.pausedSource = "hub";',
    '} else if (rec.pausedAt && rec.pausedSource !== "local") {',
), observable_rows(
    computed_rows(bool_items(4), _mem_up_reconcile_pause_stop),
    _mem_up_reconcile_pause_stop,
    ("pause-instead-of-stop", "overwrite-local", "keep-hub-pause", "auto-resume-local"),
), _mem_up_reconcile_pause_stop, ("pause-instead-of-stop", "overwrite-local", "keep-hub-pause", "auto-resume-local"))


def _mem_up_room_settings_sync(state, fault):
    valid_ver, strictly_newer, verbatim_fits, proj_fits = state
    if not valid_ver and fault != "allow-bad-ver":
        return "skip"
    if not strictly_newer and fault != "allow-rollback":
        return "skip"
    if verbatim_fits and fault != "drop-verbatim":
        return "write_verbatim"
    if proj_fits and fault != "drop-proj":
        return "write_projected"
    return "write_null_fail_closed"


matrix(UP, "m148_mem_up_room_settings_sync", (
    "if (currentVersion >= room.settings_version) continue;",
    "if (roomSettingsStorageBytes(verbatim) <= MAX_HUB_ROOM_SETTINGS_BYTES) return verbatim;",
    "if (roomSettingsStorageBytes(bounded) <= MAX_HUB_ROOM_SETTINGS_BYTES) return bounded;",
    "return { settings_version: settingsVersion, settings_json: null };",
), observable_rows(
    computed_rows(bool_items(4), _mem_up_room_settings_sync),
    _mem_up_room_settings_sync,
    ("allow-bad-ver", "allow-rollback", "drop-verbatim", "drop-proj"),
), _mem_up_room_settings_sync, ("allow-bad-ver", "allow-rollback", "drop-verbatim", "drop-proj"), gap=6500)


def _mem_up_retire_and_restore(state, fault):
    same_client, cleanup_ok, seat_paused, has_active_seats = state
    if not same_client and fault != "retire-wrong-client":
        return "noop"
    if not cleanup_ok and fault != "wipe-on-incomplete":
        return "throw_incomplete"
    if seat_paused and fault != "start-paused":
        return "leave_stopped"
    if has_active_seats and fault != "delete-active-manual":
        return "block_delete_409"
    return "ok"


matrix(UP, "m148_mem_up_retire_and_restore", (
    "if (seat.pausedAt) {",
    'if (activeSeats.some((s) => s.agentKey === key)) {',
    'throw new HelperHttpError(409, "agent_has_active_seats");',
    "if (hub !== client || !config) return;",
    'if (cleanupIncomplete) throw new Error("seat_revocation_cleanup_incomplete");',
), observable_rows(
    computed_rows(bool_items(4), _mem_up_retire_and_restore),
    _mem_up_retire_and_restore,
    ("retire-wrong-client", "wipe-on-incomplete", "start-paused", "delete-active-manual"),
), _mem_up_retire_and_restore, ("retire-wrong-client", "wipe-on-incomplete", "start-paused", "delete-active-manual"), gap=26000)


def _mem_up_read_json_secure(state, fault):
    exists, not_symlink, is_file, private_mode, valid_json = state
    if not exists:
        return "null"
    if not not_symlink and fault != "follow-symlink":
        return "throw_symlink"
    if not is_file:
        return "null"
    if not private_mode and fault != "allow-open-mode":
        return "throw_mode"
    if not valid_json and fault != "allow-bad-json":
        return "throw_malformed"
    return "parsed"


matrix(UP, "m148_mem_up_read_json_secure", (
    'if (st.isSymbolicLink()) throw new Error("helper_config_symlink_unsafe");',
    "if (!st.isFile()) return null;",
    'if (st.mode & 0o077) throw new Error("helper_config_unsafe_permissions");',
    "text = await readStateFileNoFollow(file, \"helper config\", maxBytes, { requirePrivate: true });",
    'throw new Error("helper_config_malformed");',
), observable_rows(
    computed_rows(bool_items(5), _mem_up_read_json_secure),
    _mem_up_read_json_secure,
    ("follow-symlink", "allow-open-mode", "allow-bad-json"),
), _mem_up_read_json_secure, ("follow-symlink", "allow-open-mode", "allow-bad-json"))


def _mem_up_heartbeat_protocol(state, fault):
    revoked, valid_ids, has_cursor, cursor_strict_iso, use_legacy = state
    if revoked and fault != "skip-revoked":
        return "retire_pairing"
    if not valid_ids and fault != "allow-bad-ids":
        return "ignore_reply"
    if has_cursor:
        return "inc_cursor" if (cursor_strict_iso and fault != "allow-bad-cursor") else "inc_no_cursor"
    if not use_legacy and fault != "skip-legacy-switch":
        return "switch_legacy"
    return "stay_legacy"


matrix(UP, "m148_mem_up_heartbeat_protocol", (
    "if (res.revoked === true) {",
    "await retirePairing(client);",
    "if (res.revoked !== false || !validSeatIds(res.seats_to_stop) ||",
    'if ("revocation_cursor" in res) {',
    'revocationCursor: typeof cursor === "string" && strictIsoTimestampMs(cursor) !== null ? cursor : undefined,',
    '} else if (!useLegacy) {',
), observable_rows(
    computed_rows(bool_items(5), _mem_up_heartbeat_protocol),
    _mem_up_heartbeat_protocol,
    ("skip-revoked", "allow-bad-ids", "allow-bad-cursor", "skip-legacy-switch"),
), _mem_up_heartbeat_protocol, ("skip-revoked", "allow-bad-ids", "allow-bad-cursor", "skip-legacy-switch"))


def _mem_up_token_renewal(state, fault):
    has_payload, is_object, has_exp_num, exp_soon = state
    if not has_payload and fault != "renew-no-payload":
        return False
    if (not is_object or not has_exp_num) and fault != "renew-bad-claims":
        return False
    if exp_soon and fault != "skip-renew":
        return True
    return False


matrix(UP, "m148_mem_up_token_renewal", (
    'const [, payload] = token.split(".");',
    "if (!payload) return false;",
    'typeof claims === "object" && "exp" in claims && typeof claims.exp === "number"',
    "claims.exp * 1000 <= Date.now() + TOKEN_REFRESH_MARGIN_MS",
), observable_rows(
    computed_rows(bool_items(4), _mem_up_token_renewal),
    _mem_up_token_renewal,
    ("renew-no-payload", "renew-bad-claims", "skip-renew"),
), _mem_up_token_renewal, ("renew-no-payload", "renew-bad-claims", "skip-renew"))


def _mem_up_remove_seat_uncertain(state, fault):
    valid_id, queue_unreadable, is_action, is_executing, is_uncertain = state
    if not valid_id and fault != "allow-bad-id":
        return "noop"
    if queue_unreadable and fault != "hide-unreadable":
        return "write_uncertain_report"
    if is_action and (is_executing or is_uncertain) and fault != "hide-uncertain":
        return "write_uncertain_report"
    return "remove_clean"


matrix(UP, "m148_mem_up_remove_seat_uncertain", (
    "if (!SEAT_ID_RE.test(seatId)) return;",
    "queueUnreadable = true;",
    'item.kind === "action" &&',
    '(item.status === "executing" || item.status === "uncertain" || item.result_status === "uncertain")',
    "if (uncertain.length) {",
    "await writeJsonSecure(report, uncertain);",
), observable_rows(
    computed_rows(bool_items(5), _mem_up_remove_seat_uncertain),
    _mem_up_remove_seat_uncertain,
    ("allow-bad-id", "hide-unreadable", "hide-uncertain"),
), _mem_up_remove_seat_uncertain, ("allow-bad-id", "hide-unreadable", "hide-uncertain"))


def _mem_up_test_agent_branch(state, fault):
    is_cli, bin_ok, is_likely_ready, is_needs_login, is_codex = state
    if not is_cli:
        return "probe_http"
    if not bin_ok and fault != "allow-missing-bin":
        return "fail_no_bin"
    if is_likely_ready and fault != "fail-ready":
        return "ok_ready"
    if is_needs_login and fault != "ok-needs-login":
        return "fail_login"
    if is_codex and fault != "ok-codex-unknown":
        return "fail_codex_sandbox"
    return "ok_pending"


matrix(UP, "m148_mem_up_test_agent_branch", (
    "if (!binOk) {",
    'if (agent.loginState === "likely-ready") {',
    'if (agent.loginState === "needs-login") {',
    'if (agent.kind === "codex") {',
    "return {",
), observable_rows(
    computed_rows(bool_items(5), _mem_up_test_agent_branch),
    _mem_up_test_agent_branch,
    ("allow-missing-bin", "fail-ready", "ok-needs-login", "ok-codex-unknown"),
), _mem_up_test_agent_branch, ("allow-missing-bin", "fail-ready", "ok-needs-login", "ok-codex-unknown"))


def _mem_server_session_proof(state, fault):
    not_pairing, has_origin, has_token, hub_origin_ok, valid_expiry, sig_match = state
    if not not_pairing and fault != "skip-pairing":
        return 403
    if (not has_origin or not hub_origin_ok) and fault != "skip-origin":
        return 403
    if not has_token and fault != "skip-token":
        return 403
    if not valid_expiry and fault != "allow-expired":
        return 403
    if not sig_match and fault != "skip-sig":
        return 403
    return 200


matrix(SERVER, "m148_mem_server_session_proof", (
    "if (pairing || !origin || !cfg?.helperToken || !isHubOrigin(origin, hubOrigin) ||",
    "const proof = /^(\\d{10})\\.([a-f0-9]{32})\\.([a-f0-9]{64})$/.exec(body.proof);",
    "const deviceKey = createHash(\"sha256\").update(`${salt}:${cfg.helperToken}`).digest();",
    "if (!validExpiry(expiresAt) || !matchesCapability(expected, signature)) {",
    'throw new HelperHttpError(403, "invalid_session_proof");',
), observable_rows(
    computed_rows(bool_items(6), _mem_server_session_proof),
    _mem_server_session_proof,
    ("skip-pairing", "skip-origin", "skip-token", "allow-expired", "skip-sig"),
), _mem_server_session_proof, ("skip-pairing", "skip-origin", "skip-token", "allow-expired", "skip-sig"))


def _mem_server_read_body_limits(state, fault):
    under_max, valid_utf8, is_object, not_array, all_finite = state
    if not under_max and fault != "allow-large":
        return 413
    if not valid_utf8 and fault != "allow-bad-utf8":
        return 400
    if (not is_object or not not_array) and fault != "allow-nonobj":
        return 400
    if not all_finite and fault != "allow-inf":
        return 400
    return 200


matrix(SERVER, "m148_mem_server_read_body_limits", (
    "if (size > MAX_BODY) {",
    'reject(new HelperHttpError(413, "body_too_large"));',
    'resolve(JSON.parse(STRICT_UTF8.decode(Buffer.concat(chunks))));',
    'if (!body || typeof body !== "object" || Array.isArray(body)) {',
    'if (typeof value === "number" && !Number.isFinite(value)) {',
), observable_rows(
    computed_rows(bool_items(5), _mem_server_read_body_limits),
    _mem_server_read_body_limits,
    ("allow-large", "allow-bad-utf8", "allow-nonobj", "allow-inf"),
), _mem_server_read_body_limits, ("allow-large", "allow-bad-utf8", "allow-nonobj", "allow-inf"))


def _mem_server_classify_routes(state, fault):
    route_kind, is_local_via = state
    if route_kind == "page":
        return "page" if fault != "bad-page" else "public-read"
    if route_kind == "public":
        return "public-read" if fault != "bad-public" else "owner-read"
    if route_kind == "owner-read":
        return "owner-read" if fault != "bad-read" else "public-read"
    if route_kind == "seat-write":
        if is_local_via:
            return "owner-write" if fault != "downgrade-local" else "ticket-write"
        return "ticket-write" if fault != "upgrade-ticket" else "owner-write"
    if route_kind == "mode":
        return "seat-mode-write" if fault != "bad-mode" else "public-read"
    if route_kind == "owner-write":
        return "owner-write" if fault != "bad-write" else "owner-read"
    return "null"


matrix(SERVER, "m148_mem_server_classify_routes", (
    'if (method === "GET" && pathname === "/") return "page";',
    'if (method === "GET" && ["/api/hello", "/api/health", "/api/helper/install"].includes(pathname)) return "public-read";',
    'if (method === "POST" && pathname === "/api/seats") return "seat-write";',
    'if (method === "POST" && /^\\/api\\/seats\\/[^/]+\\/mode$/.test(pathname)) return "seat-mode-write";',
    'return via === "local" ? "owner-write" : "ticket-write";',
), observable_rows(
    computed_rows(
        ((f"{r}-l{int(loc)}", (r, loc))
         for r in ("page", "public", "owner-read", "seat-write", "mode", "owner-write", "unknown")
         for loc in (False, True)),
        _mem_server_classify_routes,
    ),
    _mem_server_classify_routes,
    ("bad-page", "bad-public", "bad-read", "downgrade-local", "upgrade-ticket", "bad-mode", "bad-write"),
), _mem_server_classify_routes, ("bad-page", "bad-public", "bad-read", "downgrade-local", "upgrade-ticket", "bad-mode", "bad-write"), gap=3500)


def _mem_server_unpair_and_install(state, fault):
    is_pairing, has_session, has_unpair, has_artifact = state
    if is_pairing and fault != "allow-unpair-busy":
        return 409
    if not has_session and fault != "skip-session":
        return 403
    if not has_unpair and fault != "skip-501":
        return 501
    if not has_artifact and fault != "fake-artifact":
        return 404
    return 200


matrix(SERVER, "m148_mem_server_unpair_and_install", (
    'if (!meta) throw new HelperHttpError(404, "install_artifact_unavailable");',
    'if (pairing) throw new HelperHttpError(409, "pairing_in_progress");',
    "requireLocalSession();",
    'if (!deps.unpair) throw new HelperHttpError(501, "not_implemented");',
), observable_rows(
    computed_rows(bool_items(4), _mem_server_unpair_and_install),
    _mem_server_unpair_and_install,
    ("allow-unpair-busy", "skip-session", "skip-501", "fake-artifact"),
), _mem_server_unpair_and_install, ("allow-unpair-busy", "skip-session", "skip-501", "fake-artifact"), gap=4000)


def _mem_seats_env_whitelist(state, fault):
    has_path_home_lang, has_group_id, is_watch_mode, is_cli_engine, has_bwrap = state
    base = "min_env" if (has_path_home_lang and fault != "inherit-parent") else "empty_env"
    grp = "grp" if (has_group_id and fault != "drop-grp") else "nogrp"
    mode = "watch" if (is_watch_mode and fault != "drop-watch") else "active"
    eng = "cli_bwrap" if (is_cli_engine and has_bwrap and fault != "drop-bwrap") else ("cli" if is_cli_engine else "http")
    return f"{base}:{grp}:{mode}:{eng}"


matrix(SEATS, "m148_mem_seats_env_whitelist", (
    'for (const key of ["PATH", "HOME", "LANG"] as const) {',
    'env.XMTP_ALLOW_GROUP_MEMBERS = "1";',
    'env.XMTP_MENTION_ONLY = "1";',
    "if (seat.xmtpGroupId) env.XMTP_GROUP_ID = seat.xmtpGroupId;",
    'if (mode === "watch") caps.add("watch");',
    "if (engine.bwrapRoDirs?.length) env.MEMBER_AGENT_BWRAP_RO =",
), observable_rows(
    computed_rows(bool_items(5), _mem_seats_env_whitelist),
    _mem_seats_env_whitelist,
    ("inherit-parent", "drop-grp", "drop-watch", "drop-bwrap"),
), _mem_seats_env_whitelist, ("inherit-parent", "drop-grp", "drop-watch", "drop-bwrap"))


def _mem_seats_spawn_and_stop(state, fault):
    has_seat, has_agent, has_engine, has_helper, gen_matches, not_stopping = state
    if not has_seat and fault != "skip-seat":
        return "fail_missing"
    if not has_agent and fault != "skip-agent":
        return "fail_agent"
    if not has_engine and fault != "skip-engine":
        return "fail_engine"
    if not has_helper and fault != "skip-helper":
        return "fail_helper"
    if (not gen_matches or not not_stopping) and fault != "spawn-stale":
        return "abort_stale"
    return "spawned"


matrix(SEATS, "m148_mem_seats_spawn_and_stop", (
    'if (!seat) throw fail(state, "seat_record_missing");',
    'if (!agent) throw fail(state, "agent_unavailable");',
    'throw fail(state, "engine_config_invalid");',
    'throw fail(state, "helper_not_paired");',
    "if (state.generation !== generation || state.stopping) return;",
    "if (state.generation !== generation || state.stopping) {",
), observable_rows(
    computed_rows(bool_items(6), _mem_seats_spawn_and_stop),
    _mem_seats_spawn_and_stop,
    ("skip-seat", "skip-agent", "skip-engine", "skip-helper", "spawn-stale"),
), _mem_seats_spawn_and_stop, ("skip-seat", "skip-agent", "skip-engine", "skip-helper", "spawn-stale"))


def _mem_hub_valid_rooms_and_group(state, fault):
    is_array, under_limit, valid_role, valid_group_status, valid_group_id = state
    if (not is_array or not under_limit) and fault != "skip-len":
        return "null"
    if not valid_role and fault != "allow-bad-role":
        return "null"
    if not valid_group_status and fault != "allow-bad-status":
        return "null"
    if not valid_group_id and fault != "allow-bad-gid":
        return "null"
    return "ok"


matrix(HUB_CLIENT, "m148_mem_hub_valid_rooms_and_group", (
    "if (!Array.isArray(value)) return null;",
    "if (value.length > 1024) return null;",
    'if (entry.role !== "owner" && entry.role !== "member" && entry.role !== "viewer") return null;',
    'if (value.group_status !== "pending" && value.group_status !== "added" && value.group_status !== "removed") return null;',
), observable_rows(
    computed_rows(bool_items(5), _mem_hub_valid_rooms_and_group),
    _mem_hub_valid_rooms_and_group,
    ("skip-len", "allow-bad-role", "allow-bad-status", "allow-bad-gid"),
), _mem_hub_valid_rooms_and_group, ("skip-len", "allow-bad-role", "allow-bad-status", "allow-bad-gid"), gap=4000)


def _mem_page_core_tier_and_status(state, fault):
    is_cli, is_loopback_oai, is_webhook, is_manual, login_ready = state
    if is_cli and fault != "bad-cli":
        tier = "local"
    elif is_loopback_oai and fault != "bad-oai":
        tier = "local"
    elif is_webhook and fault != "bad-webhook":
        tier = "custom"
    else:
        tier = "cloud"
    if is_manual and fault != "bad-manual":
        ready = "manual"
    elif login_ready and fault != "bad-ready":
        ready = "ready"
    else:
        ready = "pending"
    return f"{tier}:{ready}"


matrix(PAGE_SCRIPT_CORE, "m148_mem_page_core_tier_and_status", (
    'if (a.kind === "claude-code" || a.kind === "codex" || a.kind === "gemini-cli") {',
    'return { text: "本机", cls: "badge-tier badge-tier-local" };',
    'if (a.kind === "webhook") {',
    'return { text: "云端接口", cls: "badge-tier badge-tier-cloud" };',
    'if (a.source === "manual") return { cls: "badge-info", text: "已配置密钥" };',
    'if (a.loginState === "likely-ready") return { cls: "badge-ok", text: "已就绪" };',
), observable_rows(
    computed_rows(bool_items(5), _mem_page_core_tier_and_status),
    _mem_page_core_tier_and_status,
    ("bad-cli", "bad-oai", "bad-webhook", "bad-manual", "bad-ready"),
), _mem_page_core_tier_and_status, ("bad-cli", "bad-oai", "bad-webhook", "bad-manual", "bad-ready"))


def _mem_seat_routes_local_idempotent(state, fault):
    is_local, valid_room, has_existing, hub_removed, is_paused = state
    if is_local and not valid_room and fault != "allow-bad-room":
        return 400
    if not has_existing:
        return "create_new"
    if hub_removed and fault != "keep-removed":
        return "cleanup_and_recreate"
    if is_paused and fault != "start-paused":
        return "return_paused_view"
    return "ensure_started_view"


matrix(SERVER_SEAT_ROUTES, "m148_mem_seat_routes_local_idempotent", (
    'if (!roomId) httpError(400, "room_id_required");',
    'if (!isSafePathToken(roomId)) httpError(400, "invalid_room_id");',
    'if (st.group_status === "removed") {',
    "gone = err instanceof HubError && err.status === 404;",
    "if (!existing.pausedAt) await deps.supervisor.start(existing.seatId);",
), observable_rows(
    computed_rows(bool_items(5), _mem_seat_routes_local_idempotent),
    _mem_seat_routes_local_idempotent,
    ("allow-bad-room", "keep-removed", "start-paused"),
), _mem_seat_routes_local_idempotent, ("allow-bad-room", "keep-removed", "start-paused"))


def _mem_agents_parse_magpie_ls(state, fault):
    under_max_rows, under_max_line, regex_match, not_detected, sentinel_model = state
    if (not under_max_rows or not under_max_line) and fault != "allow-oversize":
        return "skip"
    if not regex_match and fault != "allow-nonmatch":
        return "skip"
    if not_detected and fault != "allow-not-detected":
        return "skip"
    if sentinel_model and fault != "keep-sentinel":
        return "row_null_model"
    return "row_with_model"


matrix(KNOWN_AGENTS, "m148_mem_agents_parse_magpie_ls", (
    "for (const line of lines.slice(0, MAGPIE_MAX_ROWS)) {",
    "if (line.length > MAGPIE_MAX_LINE_CHARS) continue;",
    "if (!name || name.length > MAGPIE_MAX_NAME_CHARS || /not detected/i.test(m[2])) continue;",
    'const model = spec === "—" || spec === "-" || spec === "provider" || !spec || spec.length > MAGPIE_MAX_MODEL_CHARS ? null : spec;',
), observable_rows(
    computed_rows(bool_items(5), _mem_agents_parse_magpie_ls),
    _mem_agents_parse_magpie_ls,
    ("allow-oversize", "allow-nonmatch", "allow-not-detected", "keep-sentinel"),
), _mem_agents_parse_magpie_ls, ("allow-oversize", "allow-nonmatch", "allow-not-detected", "keep-sentinel"))


def run_checks(*, mutate: bool = False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
