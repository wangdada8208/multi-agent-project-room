"""Bounded Wave 188D xmtp-member helper, server, seats, pairing, discovery, calendar, and consent contracts (model139).

Anchors only already-merged production files from Wave 188D (17837fd) on origin/main,
zero overlap with all open PRs (#581/#585/#586/#587/#588/#591/#593):

- workers/xmtp-member/src/helper/server.ts
- workers/xmtp-member/src/helper/serverSeatRoutes.ts
- workers/xmtp-member/src/helper/seats.ts
- workers/xmtp-member/src/helper/pairingInstall.ts
- workers/xmtp-member/src/helper/discoverAssistants.ts
- workers/xmtp-member/src/helper/activitySync.ts
- workers/xmtp-member/src/connectors/localCalendar.ts
- workers/xmtp-member/src/consentQueue.ts
- workers/xmtp-member/src/consentActions.ts
- workers/xmtp-member/src/consentCardView.ts

All family IDs use the unique prefix ``m139_`` to avoid collisions.
"""

from collections import defaultdict
from itertools import product

from model126_backend178b_delivery_routine_share_bounds import register_matrix

MODEL = "wave202a-member188d-server-seats-consent-bounds"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []

SERVER_TS = "workers/xmtp-member/src/helper/server.ts"
SEAT_ROUTES_TS = "workers/xmtp-member/src/helper/serverSeatRoutes.ts"
SEATS_TS = "workers/xmtp-member/src/helper/seats.ts"
PAIRING_INSTALL_TS = "workers/xmtp-member/src/helper/pairingInstall.ts"
DISCOVER_TS = "workers/xmtp-member/src/helper/discoverAssistants.ts"
ACTIVITY_SYNC_TS = "workers/xmtp-member/src/helper/activitySync.ts"
LOCAL_CALENDAR_TS = "workers/xmtp-member/src/connectors/localCalendar.ts"
CONSENT_QUEUE_TS = "workers/xmtp-member/src/consentQueue.ts"
CONSENT_ACTIONS_TS = "workers/xmtp-member/src/consentActions.ts"
CONSENT_CARD_VIEW_TS = "workers/xmtp-member/src/consentCardView.ts"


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
# 1. workers/xmtp-member/src/helper/server.ts
# ==============================================================================

def _srv_bad_target_model(state, fault):
    starts_slash, starts_double, has_backslash, has_ctrl_ws = state
    if not starts_slash and fault != "allow-non-slash":
        return "400_bad_request_target"
    if starts_double and fault != "allow-double-slash":
        return "400_bad_request_target"
    if has_backslash and fault != "allow-backslash":
        return "400_bad_request_target"
    if has_ctrl_ws and fault != "allow-ctrl-ws":
        return "400_bad_request_target"
    return "accept_target"


SRV_BT_FAULTS = ("allow-non-slash", "allow-double-slash", "allow-backslash", "allow-ctrl-ws")
SRV_BT_ITEMS = [
    (f"s{int(s)}-d{int(d)}-b{int(b)}-c{int(c)}", (s, d, b, c))
    for s, d, b, c in product((False, True), repeat=4)
]

matrix(SERVER_TS, "m139_srv_bad_target_guard", (
    'const badTarget = !target.startsWith("/") || target.startsWith("//") || target.includes("\\\\") || /[\\s\\x00-\\x1f\\x7f]/.test(target);',
    "if (badTarget) {",
    'res.end(JSON.stringify({ ok: false, reason: "bad_request_target" }));',
), observable_rows(computed_rows(SRV_BT_ITEMS, _srv_bad_target_model), _srv_bad_target_model, SRV_BT_FAULTS),
    _srv_bad_target_model, SRV_BT_FAULTS, gap=500)


def _srv_guard_model(state, fault):
    req_class, host_loopback, host_ctrl, origin_kind, owner_hdr = state
    if not host_loopback and fault != "skip-host-loopback":
        return "403"
    if host_ctrl and fault != "skip-host-ctrl":
        return "403"
    loopback_origin = origin_kind in ("loopback_same", "loopback_other")
    hub_ok = origin_kind == "hub"
    if req_class in ("page", "public-read", "owner-read", "ticket-write"):
        if origin_kind == "none" or loopback_origin or hub_ok or fault == "allow-evil-origin":
            return "200"
        return "403"
    if req_class == "seat-mode-write":
        if origin_kind != "none" and not loopback_origin and not hub_ok and fault != "allow-evil-origin":
            return "403"
        if not owner_hdr and fault != "skip-owner-header":
            return "403"
        return "200"
    if origin_kind != "none" and not loopback_origin and fault != "allow-hub-owner-write":
        return "403"
    if not owner_hdr and fault != "skip-owner-header":
        return "403"
    if origin_kind == "loopback_other" and fault != "skip-same-loopback":
        return "403"
    return "200"


SRV_GR_FAULTS = (
    "skip-host-loopback",
    "skip-host-ctrl",
    "allow-evil-origin",
    "skip-owner-header",
    "allow-hub-owner-write",
    "skip-same-loopback",
)
SRV_GR_ITEMS = [
    (f"c_{rc}-hl{int(hl)}-hc{int(hc)}-o_{ok}-oh{int(oh)}", (rc, hl, hc, ok, oh))
    for rc in ("page", "owner-read", "ticket-write", "seat-mode-write", "owner-write")
    for hl, hc in ((True, False), (False, False), (True, True))
    for ok in ("none", "loopback_same", "loopback_other", "hub", "evil")
    for oh in (False, True)
    if (hl and not hc) or (ok == "loopback_same" and oh)
]

matrix(SERVER_TS, "m139_srv_guard_helper_request", (
    "if (!host || !isLoopbackHostname(hostHostname(host))) {",
    "if (/[\\x00-\\x1f\\x7f]/.test(host)) {",
    'case "seat-mode-write":',
    'if (input.ownerHeader !== "1") return { ok: false, status: 403 };',
    'case "owner-write":',
    "if (origin !== null && !isSameLoopbackOrigin(origin, input.host)) return { ok: false, status: 403 };",
), observable_rows(computed_rows(SRV_GR_ITEMS, _srv_guard_model), _srv_guard_model, SRV_GR_FAULTS),
    _srv_guard_model, SRV_GR_FAULTS, gap=2200)


def _srv_pair_model(state, fault):
    code_kind, has_label, label_valid, pairing, already_paired, has_session = state
    if code_kind == "empty" and fault != "allow-empty-code":
        return "400_code_required"
    if code_kind in ("over256", "hidden") and fault != "skip-code-check":
        return "400_code_invalid"
    if has_label and not label_valid and fault != "allow-invalid-label":
        return "400_device_label_invalid"
    if pairing and fault != "skip-pairing-lock":
        return "409_pairing_in_progress"
    if already_paired and not has_session and fault != "skip-repair-session":
        return "403_local_session_required"
    return "200_paired"


SRV_PAIR_FAULTS = (
    "allow-empty-code",
    "skip-code-check",
    "allow-invalid-label",
    "skip-pairing-lock",
    "skip-repair-session",
)
SRV_PAIR_ITEMS = [
    (f"ck_{ck}-hl{int(hl)}-lv{int(lv)}-pr{int(pr)}-ap{int(ap)}-hs{int(hs)}", (ck, hl, lv, pr, ap, hs))
    for ck in ("valid", "empty", "over256", "hidden")
    for hl, lv in ((False, True), (True, True), (True, False))
    for pr in (False, True)
    for ap, hs in ((False, False), (True, False), (True, True))
    if not (ck != "valid" and (pr or ap))
]

matrix(SERVER_TS, "m139_srv_pair_code_label_gate", (
    'if (!code) throw new HelperHttpError(400, "code_required");',
    'if (code.length > 256 || HIDDEN_IDENTIFIER_RE.test(code)) throw new HelperHttpError(400, "code_invalid");',
    "const deviceLabel = hasLabel ? validateDeviceLabel(b.device_label) : undefined;",
    'if (hasLabel && deviceLabel === undefined) throw new HelperHttpError(400, "device_label_invalid");',
    'if (pairing) throw new HelperHttpError(409, "pairing_in_progress");',
    "if (deps.config()?.helperToken) requireLocalSession();",
), observable_rows(computed_rows(SRV_PAIR_ITEMS, _srv_pair_model), _srv_pair_model, SRV_PAIR_FAULTS),
    _srv_pair_model, SRV_PAIR_FAULTS, gap=800)


def _srv_local_session_model(state, fault):
    pairing, same_origin, paired, token_match, has_bootstrap, bootstrap_match = state
    if pairing and fault != "allow-during-pairing":
        return "403"
    if not same_origin and fault != "allow-cross-origin":
        return "403"
    if not paired and fault != "allow-unpaired":
        return "403"
    if not token_match and fault != "allow-stale-token":
        return "403"
    if not has_bootstrap and fault != "allow-missing-bootstrap":
        return "403"
    if not bootstrap_match and fault != "allow-bad-bootstrap":
        return "403"
    return "200_capability"


SRV_LS_FAULTS = (
    "allow-during-pairing",
    "allow-cross-origin",
    "allow-unpaired",
    "allow-stale-token",
    "allow-missing-bootstrap",
    "allow-bad-bootstrap",
)
SRV_LS_ITEMS = [
    ("all_ok", (False, True, True, True, True, True)),
    ("pairing", (True, True, True, True, True, True)),
    ("cross_origin", (False, False, True, True, True, True)),
    ("unpaired", (False, True, False, True, True, True)),
    ("stale_token", (False, True, True, False, True, True)),
    ("no_bootstrap", (False, True, True, True, False, True)),
    ("bad_bootstrap", (False, True, True, True, True, False)),
]

matrix(SERVER_TS, "m139_srv_local_session_bootstrap_gate", (
    'if (method === "POST" && url.pathname === "/api/local-session") {',
    "if (pairing || !sameOrigin || !cfg?.helperToken || deps.config()?.helperToken !== cfg.helperToken ||",
    "!localBootstrap || typeof bootstrap !== \"string\" || !matchesCapability(localBootstrap, bootstrap)) {",
    'throw new HelperHttpError(403, "local_session_required");',
    "localBootstrap = undefined;",
), observable_rows(computed_rows(SRV_LS_ITEMS, _srv_local_session_model), _srv_local_session_model, SRV_LS_FAULTS),
    _srv_local_session_model, SRV_LS_FAULTS, gap=500)


# ==============================================================================
# 2. workers/xmtp-member/src/helper/serverSeatRoutes.ts
# ==============================================================================

def _sr_path_token_model(state, fault):
    is_dot, is_dotdot, has_slash, has_bs = state
    if is_dot and fault != "allow-dot":
        return False
    if is_dotdot and fault != "allow-dotdot":
        return False
    if has_slash and fault != "allow-slash":
        return False
    if has_bs and fault != "allow-backslash":
        return False
    return True


SR_PT_FAULTS = ("allow-dot", "allow-dotdot", "allow-slash", "allow-backslash")
SR_PT_ITEMS = [
    (f"d{int(d)}-dd{int(dd)}-sl{int(sl)}-bs{int(bs)}", (d, dd, sl, bs))
    for d, dd, sl, bs in product((False, True), repeat=4)
    if not (d and dd)
]

matrix(SEAT_ROUTES_TS, "m139_sr_safe_path_token", (
    "function isSafePathToken(value: string): boolean {",
    'return value !== "." && value !== ".." && !value.includes("/") && !value.includes("\\\\");',
), observable_rows(computed_rows(SR_PT_ITEMS, _sr_path_token_model), _sr_path_token_model, SR_PT_FAULTS),
    _sr_path_token_model, SR_PT_FAULTS, gap=300)


def _sr_assert_seat_id_model(state, fault):
    route, id_kind = state
    if id_kind == "empty" and fault != "allow-empty":
        return "400_invalid_seat_id"
    if id_kind == "over64" and fault != "allow-over64":
        return "400_invalid_seat_id"
    if id_kind in ("dot", "dotdot", "slash", "backslash") and fault != "skip-safe-token":
        return "400_invalid_seat_id"
    if id_kind == "ctrl" and fault != "allow-ctrl":
        return "400_invalid_seat_id"
    return f"proceed_{route}"


SR_SID_FAULTS = ("allow-empty", "allow-over64", "skip-safe-token", "allow-ctrl")
SR_SID_ITEMS = [
    (f"{route}-{kind}", (route, kind))
    for route in ("mode", "pause", "resume", "delete")
    for kind in ("empty", "over64", "dot", "dotdot", "slash", "backslash", "ctrl")
]

matrix(SEAT_ROUTES_TS, "m139_sr_assert_valid_seat_id", (
    "function assertValidSeatId(seatId: string): void {",
    "seatId.length === 0 ||",
    "seatId.length > 64 ||",
    "!isSafePathToken(seatId) ||",
    "CONTROL_CHARS.test(seatId)",
    'httpError(400, "invalid_seat_id");',
), observable_rows(computed_rows(SR_SID_ITEMS, _sr_assert_seat_id_model), _sr_assert_seat_id_model, SR_SID_FAULTS),
    _sr_assert_seat_id_model, SR_SID_FAULTS, gap=400)


def _sr_create_validation_model(state, fault):
    via, agent_ok, agent_safe, room_ok, room_safe, paired = state
    if via not in ("ticket", "local") and fault != "allow-bad-via":
        return "400_invalid_via"
    if not agent_ok and fault != "allow-bad-agent":
        return "400_invalid_agent_key"
    if not agent_safe and fault != "skip-agent-safe-token":
        return "400_invalid_agent_key"
    if not paired and fault != "allow-unpaired":
        return "409_not_paired"
    if via == "local":
        if not room_ok and fault != "allow-bad-room":
            return "400_invalid_room_id"
        if not room_safe and fault != "skip-room-safe-token":
            return "400_invalid_room_id"
    return "proceed_create"


SR_CV_FAULTS = (
    "allow-bad-via",
    "allow-bad-agent",
    "skip-agent-safe-token",
    "allow-unpaired",
    "allow-bad-room",
    "skip-room-safe-token",
)
SR_CV_ITEMS = [
    (f"v_{v}-ak{int(ak)}-as{int(as_)}-rk{int(rk)}-rs{int(rs)}-pr{int(pr)}", (v, ak, as_, rk, rs, pr))
    for v in ("local", "ticket", "other")
    for ak, as_ in ((True, True), (False, True), (True, False))
    for rk, rs in ((True, True), (False, True), (True, False))
    for pr in (True, False)
    if (v == "local" or (rk and rs)) and (ak or (rk and rs and pr))
]

matrix(SEAT_ROUTES_TS, "m139_sr_create_seat_path_guard", (
    'if (via !== "ticket" && via !== "local") httpError(400, "invalid_via");',
    'if (!boundedWireText(agentKey, 256)) httpError(400, "invalid_agent_key");',
    'if (!isSafePathToken(agentKey)) httpError(400, "invalid_agent_key");',
    'if (!hub) httpError(409, "not_paired");',
    'if (!boundedWireText(roomId, 128)) httpError(400, "invalid_room_id");',
    'if (!isSafePathToken(roomId)) httpError(400, "invalid_room_id");',
), observable_rows(computed_rows(SR_CV_ITEMS, _sr_create_validation_model), _sr_create_validation_model, SR_CV_FAULTS),
    _sr_create_validation_model, SR_CV_FAULTS, gap=900)


def _sr_delete_model(state, fault):
    rec_exists, has_hub, hub_outcome = state
    if not rec_exists and fault != "skip-missing-check":
        return "404_seat_not_found"
    if has_hub and hub_outcome == "500" and fault != "ignore-hub-error":
        return "502_hub_delete_failed"
    return "local_removed"


SR_DEL_FAULTS = ("skip-missing-check", "ignore-hub-error")
SR_DEL_ITEMS = [
    (f"r{int(r)}-h{int(h)}-o_{o}", (r, h, o))
    for r in (False, True)
    for h in (False, True)
    for o in ("ok", "404", "500")
    if (r or (not h and o == "ok")) and (h or o == "ok")
]

matrix(SEAT_ROUTES_TS, "m139_sr_delete_seat_hub_gate", (
    "assertValidSeatId(seatId);",
    "const rec = await deps.store.get(seatId);",
    'if (!rec) throw new HelperHttpError(404, "seat_not_found");',
    "await hub.deleteSeat(seatId);",
    "if (!(err instanceof HubError && err.status === 404)) {",
    'throw new HelperHttpError(502, "hub_delete_failed");',
), observable_rows(computed_rows(SR_DEL_ITEMS, _sr_delete_model), _sr_delete_model, SR_DEL_FAULTS),
    _sr_delete_model, SR_DEL_FAULTS, gap=600)


# ==============================================================================
# 3. workers/xmtp-member/src/helper/seats.ts
# ==============================================================================

def _seats_path_guard_model(state, fault):
    agent_kind, room_kind = state
    if agent_kind in ("dot", "dotdot", "slash", "backslash") and fault != "skip-agent-path":
        return False
    if room_kind in ("dot", "dotdot", "slash", "backslash") and fault != "skip-room-path":
        return False
    if (agent_kind == "hidden" or room_kind == "hidden") and fault != "skip-hidden":
        return False
    return True


SEATS_PG_FAULTS = ("skip-agent-path", "skip-room-path", "skip-hidden")
SEATS_PG_ITEMS = [
    (f"a_{ak}-r_{rk}", (ak, rk))
    for ak in ("ok", "dot", "dotdot", "slash", "backslash", "hidden")
    for rk in ("ok", "dot", "dotdot", "slash", "backslash", "hidden")
]

matrix(SEATS_TS, "m139_seats_record_shape_path_guard", (
    'if (record.agentKey === "." || record.agentKey === ".." || record.agentKey.includes("/") || record.agentKey.includes("\\\\")) return false;',
    'if (record.roomId === "." || record.roomId === ".." || record.roomId.includes("/") || record.roomId.includes("\\\\")) return false;',
    "if (HIDDEN_IDENTIFIER_RE.test(record.agentKey) || HIDDEN_IDENTIFIER_RE.test(record.roomId) ||",
), observable_rows(computed_rows(SEATS_PG_ITEMS, _seats_path_guard_model), _seats_path_guard_model, SEATS_PG_FAULTS),
    _seats_path_guard_model, SEATS_PG_FAULTS, gap=500)


def _seats_shape_fields_model(state, fault):
    magic_key, seat_ok, port_ok, iso_ok, paused_src_ok = state
    if magic_key and fault != "allow-magic-key":
        return False
    if not seat_ok and fault != "allow-bad-seat-id":
        return False
    if not port_ok and fault != "allow-bad-port":
        return False
    if not iso_ok and fault != "allow-bad-iso":
        return False
    if not paused_src_ok and fault != "allow-bad-paused-source":
        return False
    return True


SEATS_SF_FAULTS = (
    "allow-magic-key",
    "allow-bad-seat-id",
    "allow-bad-port",
    "allow-bad-iso",
    "allow-bad-paused-source",
)
SEATS_SF_ITEMS = [
    ("magic_key", (True, True, True, True, True)),
    ("bad_seat_id", (False, False, True, True, True)),
    ("bad_port", (False, True, False, True, True)),
    ("bad_iso", (False, True, True, False, True)),
    ("bad_paused_src", (False, True, True, True, False)),
    ("magic_and_port", (True, True, False, True, True)),
    ("seat_and_iso", (False, False, True, False, True)),
    ("port_and_src", (False, True, False, True, False)),
    ("magic_and_iso", (True, True, True, False, True)),
    ("iso_and_src", (False, True, True, False, False)),
]

matrix(SEATS_TS, "m139_seats_record_shape_fields", (
    "function isSeatRecordShape(value: unknown): value is SeatRecord {",
    'if (!value || typeof value !== "object" || Array.isArray(value) || hasMagicSeatRecordKey(value)) return false;',
    'if (!SEAT_ID_RE.test(record.seatId || "")) return false;',
    "if (!Number.isInteger(record.consolePort) || (record.consolePort as number) < 1 || (record.consolePort as number) > 65_535) return false;",
    "if (!validIsoDate(record.createdAt)) return false;",
    'if (record.pausedSource !== undefined && record.pausedSource !== null && record.pausedSource !== "hub" && record.pausedSource !== "local") return false;',
), observable_rows(computed_rows(SEATS_SF_ITEMS, _seats_shape_fields_model), _seats_shape_fields_model, SEATS_SF_FAULTS),
    _seats_shape_fields_model, SEATS_SF_FAULTS, gap=1600)


def _seats_mode_model(state, fault):
    grp_r, grp_w, oth_r, oth_w = state
    mode = (0o40 if grp_r else 0) | (0o20 if grp_w else 0) | (0o04 if oth_r else 0) | (0o02 if oth_w else 0)
    mask = 0o007 if fault == "ignore-group-bits" else 0o070 if fault == "ignore-other-bits" else 0o077
    if mode & mask:
        return "refuse"
    return "allow"


SEATS_MD_FAULTS = ("ignore-group-bits", "ignore-other-bits")
SEATS_MD_ITEMS = [
    (f"gr{int(a)}-gw{int(b)}-or{int(c)}-ow{int(d)}", (a, b, c, d))
    for a, b, c, d in product((False, True), repeat=4)
]

matrix(SEATS_TS, "m139_seats_assert_secure_mode", (
    "function assertSecureMode(mode: number, what: string): void {",
    "if (mode & 0o077) {",
    "throw new Error(`refusing to read ${what}: permissions too open`);",
), observable_rows(computed_rows(SEATS_MD_ITEMS, _seats_mode_model), _seats_mode_model, SEATS_MD_FAULTS),
    _seats_mode_model, SEATS_MD_FAULTS, gap=300)


def _seats_restart_delay_model(state, fault):
    missing_id, exhausted, delay_kind = state
    if missing_id and fault != "retry-missing-id":
        return "stop_corrupt"
    if exhausted and fault != "ignore-max-failures":
        return "stop_exhausted"
    if delay_kind in ("nan", "inf", "neg"):
        if fault == "pass-raw-delay":
            return f"raw_{delay_kind}"
        return "fallback_2000"
    return "scheduled_delay"


SEATS_RD_FAULTS = ("retry-missing-id", "ignore-max-failures", "pass-raw-delay")
SEATS_RD_ITEMS = [
    (f"m{int(m)}-e{int(e)}-d_{d}", (m, e, d))
    for m, e in ((False, False), (True, False), (False, True))
    for d in ("valid", "nan", "inf", "neg")
    if not ((m or e) and d != "valid")
]

matrix(SEATS_TS, "m139_seats_restart_delay_finite_guard", (
    "if (MISSING_IDENTITY_UPDATE_RE.test(tail)) {",
    "const exhausted = state.failures >= MAX_FAILURES;",
    "if (exhausted) return;",
    "const delay = delayFor(state.failures);",
    "}, Number.isFinite(delay) && delay >= 0 ? delay : 2000);",
), observable_rows(computed_rows(SEATS_RD_ITEMS, _seats_restart_delay_model), _seats_restart_delay_model, SEATS_RD_FAULTS),
    _seats_restart_delay_model, SEATS_RD_FAULTS, gap=900)


# ==============================================================================
# 4. workers/xmtp-member/src/helper/pairingInstall.ts
# ==============================================================================

def _pair_label_model(state, fault):
    is_str, non_empty, within_24, no_ctrl, no_uctrl, has_visible, has_non_ignorable = state
    if not is_str and fault != "skip-str":
        return "undef"
    if not non_empty and fault != "skip-empty":
        return "undef"
    if not within_24 and fault != "skip-len":
        return "undef"
    if not no_ctrl and fault != "skip-ctrl":
        return "undef"
    if not no_uctrl and fault != "skip-uctrl":
        return "undef"
    if not has_visible and fault != "skip-visible":
        return "undef"
    if not has_non_ignorable and fault != "skip-default-ignorable":
        return "undef"
    return "trimmed"


PAIR_LB_FAULTS = (
    "skip-str",
    "skip-empty",
    "skip-len",
    "skip-ctrl",
    "skip-uctrl",
    "skip-visible",
    "skip-default-ignorable",
)
PAIR_LB_ITEMS = [
    ("non_str", (False, True, True, True, True, True, True)),
    ("empty", (True, False, True, True, True, True, True)),
    ("over_24", (True, True, False, True, True, True, True)),
    ("ctrl", (True, True, True, False, True, True, True)),
    ("unicode_ctrl", (True, True, True, True, False, True, True)),
    ("invisible_ws", (True, True, True, True, True, False, True)),
    ("default_ignorable", (True, True, True, True, True, True, False)),
    ("len_and_ignorable", (True, True, False, True, True, True, False)),
    ("ctrl_and_visible", (True, True, True, False, True, False, True)),
    ("uctrl_and_ignorable", (True, True, True, True, False, True, False)),
]

matrix(PAIRING_INSTALL_TS, "m139_pair_validate_device_label", (
    "export function validateDeviceLabel(raw: unknown): string | undefined {",
    "if ([...trimmed].length > MAX_DEVICE_LABEL_CHARS) return undefined;",
    "if (CONTROL_CHARS.test(trimmed)) return undefined;",
    "if (hasUnicodeControlText(trimmed, { allowJoiners: true })) return undefined;",
    "if (visible.length === 0) return undefined;",
    'if (visible.replace(/\\p{Default_Ignorable_Code_Point}/gu, "").length === 0) return undefined;',
    "return trimmed;",
), observable_rows(computed_rows(PAIR_LB_ITEMS, _pair_label_model), _pair_label_model, PAIR_LB_FAULTS),
    _pair_label_model, PAIR_LB_FAULTS, gap=500)


def _pair_entries_lstat_model(state, fault):
    exists, is_dir, is_symlink, readdir_ok = state
    if not exists:
        return "null"
    if not is_dir and fault != "allow-non-dir":
        return "null"
    if is_symlink and fault != "allow-symlink-dir":
        return "null"
    if not readdir_ok:
        return "null"
    return "entries"


PAIR_EN_FAULTS = ("allow-non-dir", "allow-symlink-dir")
PAIR_EN_ITEMS = [
    ("file_not_dir", (True, False, False, True)),
    ("symlink_dir", (True, True, True, True)),
    ("symlink_file", (True, False, True, True)),
]

matrix(PAIRING_INSTALL_TS, "m139_pair_read_install_entries_lstat", (
    "async function readInstallEntries(installDir: string): Promise<string[] | null> {",
    "const dirInfo = await lstat(installDir);",
    "if (!dirInfo.isDirectory() || dirInfo.isSymbolicLink()) return null;",
    "return await readdir(installDir);",
), observable_rows(computed_rows(PAIR_EN_ITEMS, _pair_entries_lstat_model), _pair_entries_lstat_model, PAIR_EN_FAULTS),
    _pair_entries_lstat_model, PAIR_EN_FAULTS, gap=300)


def _pair_artifact_model(state, fault):
    is_file, non_empty, is_symlink, within_max = state
    if not is_file and fault != "allow-non-file":
        return "skip"
    if not non_empty and fault != "allow-empty-file":
        return "skip"
    if is_symlink and fault != "allow-symlink-artifact":
        return "skip"
    if not within_max and fault != "allow-oversize":
        return "skip"
    return "hash_and_return"


PAIR_AR_FAULTS = ("allow-non-file", "allow-empty-file", "allow-symlink-artifact", "allow-oversize")
PAIR_AR_ITEMS = [
    (f"f{int(f)}-n{int(n)}-s{int(s)}-w{int(w)}", (f, n, s, w))
    for f, n, s, w in product((False, True), repeat=4)
]

matrix(PAIRING_INSTALL_TS, "m139_pair_resolve_artifact_guards", (
    "const entries = await readInstallEntries(installDir);",
    "if (!entries) return null;",
    "if (!info.isFile() || info.size <= 0) continue;",
    "if (info.isSymbolicLink()) continue;",
    "if (info.size > maxBytes) continue;",
    "const artifact = await hashInstallArtifact(file, maxBytes);",
), observable_rows(computed_rows(PAIR_AR_ITEMS, _pair_artifact_model), _pair_artifact_model, PAIR_AR_FAULTS),
    _pair_artifact_model, PAIR_AR_FAULTS, gap=1100)


def _pair_max_bytes_model(state, fault):
    is_safe_int, positive, over_cap = state
    if (not is_safe_int or not positive) and fault != "skip-invalid-fallback":
        return "default_cap"
    if over_cap and fault != "skip-clamp":
        return "clamped_cap"
    return "requested"


PAIR_MB_FAULTS = ("skip-invalid-fallback", "skip-clamp")
PAIR_MB_ITEMS = [
    ("not_safe_int", (False, True, False)),
    ("zero_or_neg", (True, False, False)),
    ("not_safe_and_neg", (False, False, False)),
    ("over_cap", (True, True, True)),
]

matrix(PAIRING_INSTALL_TS, "m139_pair_artifact_max_bytes_clamp", (
    "function artifactMaxBytes(value: number | undefined): number {",
    "if (!Number.isSafeInteger(value) || !value || value < 1) return INSTALL_ARTIFACT_MAX_BYTES;",
    "return Math.min(value, INSTALL_ARTIFACT_MAX_BYTES);",
), observable_rows(computed_rows(PAIR_MB_ITEMS, _pair_max_bytes_model), _pair_max_bytes_model, PAIR_MB_FAULTS),
    _pair_max_bytes_model, PAIR_MB_FAULTS, gap=300)


# ==============================================================================
# 5. workers/xmtp-member/src/helper/discoverAssistants.ts
# ==============================================================================

def _disc_child_path_model(state, fault):
    platform, has_sep, has_ctrl, empty, dup = state
    if (has_sep or has_ctrl) and fault != "skip-dir-sanitize":
        return "drop"
    if has_sep and fault == "use-wrong-sep":
        return "keep"
    if (empty or dup) and fault != "skip-dedupe":
        return "drop"
    return "keep"


DISC_CP_FAULTS = ("skip-dir-sanitize", "use-wrong-sep", "skip-dedupe")
DISC_CP_ITEMS = [
    (f"p_{p}-s{int(s)}-c{int(c)}-e{int(e)}-d{int(d)}", (p, s, c, e, d))
    for p in ("posix", "win32")
    for s, c, e, d in product((False, True), repeat=4)
    if (s or c or e or d) and not (e and (s or c))
]

matrix(DISCOVER_TS, "m139_disc_child_env_path_filter", (
    'const separator = platform === "win32" ? ";" : ":";',
    "if (dir.includes(separator) || /[\\u0000-\\u001f\\u007f]/.test(dir)) return;",
    "if (!dir || seen.has(dir)) return;",
    "seen.add(dir);",
), observable_rows(computed_rows(DISC_CP_ITEMS, _disc_child_path_model), _disc_child_path_model, DISC_CP_FAULTS),
    _disc_child_path_model, DISC_CP_FAULTS, gap=400)


def _disc_extract_semver_model(state, fault):
    is_str, non_empty, within_32, strict_semver = state
    if (not is_str or not non_empty) and fault != "allow-non-str":
        return "undef"
    if not within_32 and fault != "allow-over-32":
        return "undef"
    if not strict_semver and fault != "allow-loose-ver":
        return "undef"
    return "semver"


DISC_SV_FAULTS = ("allow-non-str", "allow-over-32", "allow-loose-ver")
DISC_SV_ITEMS = [
    (f"s{int(s)}-n{int(n)}-w{int(w)}-v{int(v)}", (s, n, w, v))
    for s, n, w, v in product((False, True), repeat=4)
    if not (s and n and w and v)
]

matrix(DISCOVER_TS, "m139_disc_extract_semver_bounds", (
    "export function extractSemanticVersion(rawOutput: unknown): string | undefined {",
    'if (typeof rawOutput !== "string" || rawOutput.length === 0) return undefined;',
    "const bounded = rawOutput.slice(0, VERSION_OUTPUT_LIMIT_BYTES);",
    "if (candidate.length <= MAX_VERSION_LENGTH && STRICT_SEMVER_RE.test(candidate)) {",
), observable_rows(computed_rows(DISC_SV_ITEMS, _disc_extract_semver_model), _disc_extract_semver_model, DISC_SV_FAULTS),
    _disc_extract_semver_model, DISC_SV_FAULTS, gap=500)


def _disc_sanitize_assistant_model(state, fault):
    is_obj, known_id, installed, valid_ver = state
    if (not is_obj or not known_id) and fault != "allow-unknown":
        return "null"
    if not installed and fault != "mark-ready":
        return "not_installed"
    if not valid_ver and fault != "leak-raw-ver":
        return "ready_no_ver"
    return "ready_with_ver"


DISC_SA_FAULTS = ("allow-unknown", "mark-ready", "leak-raw-ver")
DISC_SA_ITEMS = [
    (f"o{int(o)}-k{int(k)}-i{int(i)}-v{int(v)}", (o, k, i, v))
    for o, k, i, v in product((False, True), repeat=4)
    if (o or (not k and not i))
]

matrix(DISCOVER_TS, "m139_disc_sanitize_assistant", (
    "function sanitizeDiscoveredAssistant(input: unknown): DiscoveredAssistant | null {",
    'if (!input || typeof input !== "object") return null;',
    "const spec = specById(raw.id);",
    "if (!spec) return null;",
    "const installed = raw.installed === true;",
    "if (!installed) return notInstalledAssistant(spec);",
    "return readyAssistant(spec, extractSemanticVersion(raw.version));",
), observable_rows(computed_rows(DISC_SA_ITEMS, _disc_sanitize_assistant_model), _disc_sanitize_assistant_model, DISC_SA_FAULTS),
    _disc_sanitize_assistant_model, DISC_SA_FAULTS, gap=500)


def _disc_timeout_model(state, fault):
    is_num, is_finite, positive, over_max = state
    if (not is_num or not is_finite or not positive) and fault != "skip-invalid":
        return "fallback"
    if over_max and fault != "skip-clamp":
        return "clamped"
    return "floored"


DISC_TM_FAULTS = ("skip-invalid", "skip-clamp")
DISC_TM_ITEMS = [
    ("not_num", (False, True, True, False)),
    ("non_finite", (True, False, True, False)),
    ("non_positive", (True, True, False, False)),
    ("over_max", (True, True, True, True)),
    ("neg_non_finite", (True, False, False, False)),
    ("not_num_over", (False, True, True, True)),
]

matrix(DISCOVER_TS, "m139_disc_positive_timeout_bounds", (
    "function positiveTimeout(value: number | undefined, fallback: number): number {",
    'if (typeof value !== "number" || !Number.isFinite(value) || value <= 0) return fallback;',
    "value = Math.max(1, Math.min(value, 2_147_483_647));",
    "return Math.floor(value);",
), observable_rows(computed_rows(DISC_TM_ITEMS, _disc_timeout_model), _disc_timeout_model, DISC_TM_FAULTS),
    _disc_timeout_model, DISC_TM_FAULTS, gap=300)


# ==============================================================================
# 6. workers/xmtp-member/src/helper/activitySync.ts
# ==============================================================================

def _actsync_cursor_prune_model(state, fault):
    map_kind, seat_live, seq_kind = state
    if not seat_live and fault != "skip-stale-seat-prune":
        return "delete"
    if seq_kind in ("non_num", "float", "neg") and fault != "skip-invalid-seq-prune":
        return "delete"
    return f"keep_{map_kind}"


AS_CP_FAULTS = ("skip-stale-seat-prune", "skip-invalid-seq-prune")
AS_CP_ITEMS = [
    (f"{mk}-l{int(lv)}-{sk}", (mk, lv, sk))
    for mk in ("checkpoint", "activity")
    for lv in (False, True)
    for sk in ("non_num", "float", "neg", "zero", "pos")
    if (not lv and sk == "pos") or (lv and sk in ("non_num", "float", "neg"))
]

matrix(ACTIVITY_SYNC_TS, "m139_actsync_cursor_prune_matrix", (
    "for (const cursors of [progress.checkpointSeq, progress.activitySeq]) {",
    "for (const seatId of cursors.keys()) if (!liveSeatIds.has(seatId)) cursors.delete(seatId);",
    "for (const [seatId, seq] of cursors.entries()) {",
    'if (typeof seq !== "number" || !Number.isInteger(seq) || seq < 0) cursors.delete(seatId);',
), observable_rows(computed_rows(AS_CP_ITEMS, _actsync_cursor_prune_model), _actsync_cursor_prune_model, AS_CP_FAULTS),
    _actsync_cursor_prune_model, AS_CP_FAULTS, gap=400)


def _actsync_room_seat_model(state, fault):
    room_ok, len_ok, no_ws, no_ctrl, seat_ok, not_dot, not_hidden = state
    if (not room_ok or not len_ok or not no_ws or not no_ctrl or not seat_ok) and fault != "skip-room-seat-check":
        return "skip"
    if (not not_dot or not not_hidden) and fault != "skip-dot-hidden-check":
        return "skip"
    return "sync"


AS_RS_FAULTS = ("skip-room-seat-check", "skip-dot-hidden-check")
AS_RS_ITEMS = [
    ("empty_room", (False, True, True, True, True, True, True)),
    ("room_over_36", (True, False, True, True, True, True, True)),
    ("room_ws", (True, True, False, True, True, True, True)),
    ("room_ctrl", (True, True, True, False, True, True, True)),
    ("bad_seat_id", (True, True, True, True, False, True, True)),
    ("dot_room", (True, True, True, True, True, False, True)),
    ("hidden_room", (True, True, True, True, True, True, False)),
    ("dot_and_hidden", (True, True, True, True, True, False, False)),
    ("ws_and_dot", (True, True, False, True, True, False, True)),
    ("ctrl_and_hidden", (True, True, True, False, True, True, False)),
]

matrix(ACTIVITY_SYNC_TS, "m139_actsync_room_seat_guard", (
    "if (!rec.roomId || rec.roomId.length > 36 || /\\s/u.test(rec.roomId) || hasUnicodeControlText(rec.roomId) || !SEAT_ID_RE.test(rec.seatId)) continue;",
    'if (rec.roomId === "." || rec.roomId === ".." || HIDDEN_IDENTIFIER_RE.test(rec.roomId)) continue;',
), observable_rows(computed_rows(AS_RS_ITEMS, _actsync_room_seat_model), _actsync_room_seat_model, AS_RS_FAULTS),
    _actsync_room_seat_model, AS_RS_FAULTS, gap=300)


def _actsync_fresh_ledger_model(state, fault):
    iso_ok, int_seq, above_last, within_pg_max, hash_ok = state
    if not iso_ok and fault != "skip-iso":
        return "drop"
    if not int_seq and fault != "skip-int":
        return "drop"
    if not above_last and fault != "skip-monotonic":
        return "drop"
    if not within_pg_max and fault != "skip-pg-max":
        return "drop"
    if not hash_ok and fault != "skip-hash":
        return "drop"
    return "emit"


AS_FL_FAULTS = ("skip-iso", "skip-int", "skip-monotonic", "skip-pg-max", "skip-hash")
AS_FL_ITEMS = [
    (f"i{int(a)}-n{int(b)}-m{int(c)}-p{int(d)}-h{int(e)}", (a, b, c, d, e))
    for a, b, c, d, e in product((False, True), repeat=5)
    if not (a and b and c and d and e)
]

matrix(ACTIVITY_SYNC_TS, "m139_actsync_fresh_ledger_entries", (
    "strictIsoTimestampMs(e.at) !== null &&",
    'typeof e.seq === "number" &&',
    "Number.isInteger(e.seq) &&",
    "e.seq > lastSeq &&",
    "e.seq <= HUB_POSTGRES_INTEGER_MAX &&",
    "LEDGER_ENTRY_HASH_RE.test(e.entry_hash)",
), observable_rows(computed_rows(AS_FL_ITEMS, _actsync_fresh_ledger_model), _actsync_fresh_ledger_model, AS_FL_FAULTS),
    _actsync_fresh_ledger_model, AS_FL_FAULTS, gap=500)


# ==============================================================================
# 7. workers/xmtp-member/src/connectors/localCalendar.ts
# ==============================================================================

def _cal_ctor_model(state, fault):
    is_str, non_blank, has_ctrl = state
    if (not is_str or not non_blank) and fault != "allow-blank":
        return "throw"
    if has_ctrl and fault != "allow-ctrl":
        return "throw"
    return "ok"


CAL_CT_FAULTS = ("allow-blank", "allow-ctrl")
CAL_CT_ITEMS = [
    (f"s{int(s)}-nb{int(nb)}-c{int(c)}", (s, nb, c))
    for s, nb, c in product((False, True), repeat=3)
    if not (s and nb and not c)
]

matrix(LOCAL_CALENDAR_TS, "m139_cal_constructor_path_guard", (
    "constructor(calendarFile: string) {",
    'if (typeof calendarFile !== "string" || calendarFile.trim().length === 0 || hasUnicodeControlText(calendarFile)) {',
    'throw new Error("Invalid calendar file path");',
), observable_rows(computed_rows(CAL_CT_ITEMS, _cal_ctor_model), _cal_ctor_model, CAL_CT_FAULTS),
    _cal_ctor_model, CAL_CT_FAULTS, gap=300)


def _cal_fetch_model(state, fault):
    scope_ok, is_obj, is_array, keys_allowed, is_range = state
    if not scope_ok and fault != "skip-scope":
        return "throw_scope"
    if (not is_obj or is_array) and fault != "skip-object-check":
        return "throw_constraints"
    if not keys_allowed and fault != "allow-extra-key":
        return "throw_constraints"
    if not is_range and fault != "skip-date-range":
        return "throw_constraints"
    return "free_busy"


CAL_FT_FAULTS = ("skip-scope", "skip-object-check", "allow-extra-key", "skip-date-range")
CAL_FT_ITEMS = [
    (f"sc{int(sc)}-ob{int(ob)}-ar{int(ar)}-ka{int(ka)}-dr{int(dr)}", (sc, ob, ar, ka, dr))
    for sc, ob, ar, ka, dr in product((False, True), repeat=5)
    if not (sc and ob and not ar and ka and dr)
]

matrix(LOCAL_CALENDAR_TS, "m139_cal_fetch_scope_and_constraints", (
    'const ALLOWED_CONSTRAINT_KEYS = new Set(["date_from", "date_to", "query"]);',
    'if (scope !== "calendar.free_busy") {',
    "Array.isArray(constraints) ||",
    "!Object.keys(constraints).every((key) => ALLOWED_CONSTRAINT_KEYS.has(key)) ||",
    "!isDateRange(constraints)",
    'throw new Error("Invalid calendar date constraints");',
), observable_rows(computed_rows(CAL_FT_ITEMS, _cal_fetch_model), _cal_fetch_model, CAL_FT_FAULTS),
    _cal_fetch_model, CAL_FT_FAULTS, gap=1400)


# ==============================================================================
# 8. workers/xmtp-member/src/consentQueue.ts
# ==============================================================================

_CQ_TRANSITIONS = {
    "pending": ("approved", "denied", "expired"),
    "approved": ("executing", "awaiting_receipt", "completed", "pending", "denied", "expired", "uncertain"),
    "executing": ("awaiting_receipt", "completed", "uncertain"),
    "awaiting_receipt": ("awaiting_receipt", "completed", "uncertain"),
    "completed": (),
    "denied": (),
    "expired": (),
    "uncertain": (),
}


def _cq_norm_status_model(state, fault):
    kind, status_valid = state
    if status_valid:
        return "keep"
    if kind == "action":
        return "pending" if fault == "action-corrupt-to-pending" else "uncertain"
    return "uncertain" if fault == "data-corrupt-to-uncertain" else "pending"


CQ_NS_FAULTS = ("action-corrupt-to-pending", "data-corrupt-to-uncertain")
CQ_NS_ITEMS = [
    ("action_corrupt", ("action", False)),
    ("data_corrupt", ("data", False)),
]

matrix(CONSENT_QUEUE_TS, "m139_cq_normalize_status_failclosed", (
    "function normalizeStatus(raw: any, kind: ConsentKind): ConsentStatus {",
    'if (typeof raw === "string" && (STATUSES as readonly string[]).includes(raw)) return raw as ConsentStatus;',
    'return kind === "action" ? "uncertain" : "pending";',
), observable_rows(computed_rows(CQ_NS_ITEMS, _cq_norm_status_model), _cq_norm_status_model, CQ_NS_FAULTS),
    _cq_norm_status_model, CQ_NS_FAULTS, gap=300)


def _cq_transition_model(state, fault):
    src, dst = state
    if fault == "allow-terminal-exit" and src in ("completed", "denied", "expired", "uncertain"):
        return True
    if fault == "allow-pending-to-executing" and src == "pending" and dst == "executing":
        return True
    if fault == "allow-executing-to-pending" and src == "executing" and dst == "pending":
        return True
    if fault == "block-approved-to-denied" and src == "approved" and dst == "denied":
        return False
    return dst in _CQ_TRANSITIONS[src]


CQ_TR_FAULTS = (
    "allow-terminal-exit",
    "allow-pending-to-executing",
    "allow-executing-to-pending",
    "block-approved-to-denied",
)
CQ_TR_ITEMS = [
    (f"{s}_to_{d}", (s, d))
    for s in ("completed", "denied", "expired", "uncertain", "pending", "executing", "approved")
    for d in ("pending", "approved", "executing", "denied")
    if (s in ("completed", "denied", "expired", "uncertain") and d in ("pending", "approved", "executing", "denied"))
    or (s == "pending" and d == "executing")
    or (s == "executing" and d == "pending")
    or (s == "approved" and d == "denied")
]

matrix(CONSENT_QUEUE_TS, "m139_cq_transition_table_matrix", (
    "const TRANSITIONS: Record<ConsentStatus, readonly ConsentStatus[]> = {",
    'pending: ["approved", "denied", "expired"],',
    'approved: ["executing", "awaiting_receipt", "completed", "pending", "denied", "expired", "uncertain"],',
    'executing: ["awaiting_receipt", "completed", "uncertain"],',
    'awaiting_receipt: ["awaiting_receipt", "completed", "uncertain"],',
    "completed: [],",
    "denied: [],",
    "expired: [],",
    "uncertain: [],",
), observable_rows(computed_rows(CQ_TR_ITEMS, _cq_transition_model), _cq_transition_model, CQ_TR_FAULTS),
    _cq_transition_model, CQ_TR_FAULTS, gap=500)


def _cq_add_model(state, fault):
    valid_shape, duplicate, global_full, req_full, make_room_ok = state
    if not valid_shape and fault != "skip-shape":
        return "throw"
    if duplicate and fault != "skip-dup":
        return "duplicate"
    if global_full and fault != "skip-global-cap":
        return "full"
    if req_full and fault != "skip-req-cap":
        return "full"
    if not make_room_ok and fault != "skip-make-room":
        return "full"
    return "added"


CQ_ADD_FAULTS = ("skip-shape", "skip-dup", "skip-global-cap", "skip-req-cap", "skip-make-room")
CQ_ADD_ITEMS = [
    ("bad_shape", (False, False, False, False, True)),
    ("duplicate", (True, True, False, False, True)),
    ("global_full", (True, False, True, False, True)),
    ("req_full", (True, False, False, True, True)),
    ("no_room", (True, False, False, False, False)),
    ("bad_and_dup", (False, True, False, False, True)),
    ("dup_and_full", (True, True, True, False, True)),
    ("global_and_req", (True, False, True, True, True)),
    ("req_and_no_room", (True, False, False, True, False)),
    ("global_and_no_room", (True, False, True, False, False)),
]

matrix(CONSENT_QUEUE_TS, "m139_cq_add_admission_bounds", (
    'if (!validConsentShape(item)) throw new Error("invalid_consent_item");',
    'if (this.items.some((i) => i.request_id === item.request_id)) return "duplicate";',
    'if (this.pendingCount() >= MAX_PENDING_ITEMS) return "full";',
    'if (this.pendingCount(item.requester) >= MAX_PENDING_PER_REQUESTER) return "full";',
    'if (!this.makeRoom()) return "full";',
), observable_rows(computed_rows(CQ_ADD_ITEMS, _cq_add_model), _cq_add_model, CQ_ADD_FAULTS),
    _cq_add_model, CQ_ADD_FAULTS, gap=500)


def _cq_patch_uncertain_model(state, fault):
    status, valid_patch = state
    if not valid_patch and fault != "skip-patch-validation":
        return "throw"
    if status != "uncertain" and fault != "allow-non-uncertain":
        return "null"
    return "patched"


CQ_PU_FAULTS = ("skip-patch-validation", "allow-non-uncertain")
CQ_PU_ITEMS = [
    (f"{st}-vp{int(vp)}", (st, vp))
    for st in ("pending", "approved", "executing", "awaiting_receipt", "completed", "denied", "expired", "uncertain")
    for vp in (False, True)
    if st != "uncertain" or not vp
]

matrix(CONSENT_QUEUE_TS, "m139_cq_patch_uncertain_receipt_guard", (
    "async patchUncertainReceipt(",
    'if (!validConsentPatch(patch)) throw new Error("invalid_consent_patch");',
    'if (!found || found.status !== "uncertain") return null;',
    "assertValidConsentClock(now);",
), observable_rows(computed_rows(CQ_PU_ITEMS, _cq_patch_uncertain_model), _cq_patch_uncertain_model, CQ_PU_FAULTS),
    _cq_patch_uncertain_model, CQ_PU_FAULTS, gap=500)


# ==============================================================================
# 9. workers/xmtp-member/src/consentActions.ts
# ==============================================================================

def _ca_approve_precheck_model(state, fault):
    status, revoked, exp_finite, expired = state
    if status == "pending":
        if revoked and fault != "skip-revoked":
            return "requester_revoked"
        if not exp_finite and fault != "skip-non-finite-expiry":
            return "expired"
        if expired and fault != "skip-expired":
            return "expired"
    return "claim"


CA_AP_FAULTS = ("skip-revoked", "skip-non-finite-expiry", "skip-expired")
CA_AP_ITEMS = [
    (f"{st}-rv{int(rv)}-ef{int(ef)}-ex{int(ex)}", (st, rv, ef, ex))
    for st in ("pending",)
    for rv, ef, ex in product((False, True), repeat=3)
    if rv or not ef or ex
]

matrix(CONSENT_ACTIONS_TS, "m139_ca_approve_precheck_guard", (
    'if (pending?.status === "pending" && deps.isRequesterRevoked?.(pending.requester, pending.conversation_id)) {',
    'return { ok: false, reason: "requester_revoked" };',
    'if (pending?.status === "pending" && !Number.isFinite(expiresAt(pending))) {',
    'await denyConsent(requestId, "expired", deps);',
    'if (pending?.status === "pending" && expiresAt(pending) <= checkedAt.getTime()) {',
), observable_rows(computed_rows(CA_AP_ITEMS, _ca_approve_precheck_model), _ca_approve_precheck_model, CA_AP_FAULTS),
    _ca_approve_precheck_model, CA_AP_FAULTS, gap=500)


def _ca_norm_receipt_model(state, fault):
    is_obj, status_ok, ext_ok, summary_ok = state
    if not is_obj and fault != "skip-obj":
        return "malformed"
    if not status_ok and fault != "skip-status":
        return "malformed"
    if not ext_ok and fault != "skip-ext":
        return "malformed"
    if not summary_ok and fault != "skip-summary":
        return "malformed"
    return "valid_receipt"


CA_NR_FAULTS = ("skip-obj", "skip-status", "skip-ext", "skip-summary")
CA_NR_ITEMS = [
    (f"o{int(o)}-st{int(st)}-ex{int(ex)}-sm{int(sm)}", (o, st, ex, sm))
    for o, st, ex, sm in product((False, True), repeat=4)
    if not (o and st and ex and sm)
]

matrix(CONSENT_ACTIONS_TS, "m139_ca_normalize_connector_receipt", (
    "function normalizeConnectorReceipt(raw: unknown): ActionReceipt {",
    'if (!raw || typeof raw !== "object" || Array.isArray(raw)) return malformed;',
    'if (status !== "executed" && status !== "failed" && status !== "uncertain") return malformed;',
    "if (record.external_id !== undefined && !validReceiptText(record.external_id, 200)) return malformed;",
    "if (record.summary !== undefined && (!isBoundedText(record.summary, 500) || record.summary.length === 0)) return malformed;",
), observable_rows(computed_rows(CA_NR_ITEMS, _ca_norm_receipt_model), _ca_norm_receipt_model, CA_NR_FAULTS),
    _ca_norm_receipt_model, CA_NR_FAULTS, gap=500)


def _ca_verified_outbox_model(state, fault):
    kind_match, binding_match, grant_sig_ok, payload_hash_ok, result_sig_ok = state
    if not kind_match and fault != "skip-kind":
        return "throw_malformed"
    if not binding_match and fault != "skip-binding":
        return "throw_binding_mismatch"
    if not grant_sig_ok and fault != "skip-grant-sig":
        return "throw_tampered"
    if not payload_hash_ok and fault != "skip-payload-hash":
        return "throw_tampered"
    if not result_sig_ok and fault != "skip-result-sig":
        return "throw_tampered"
    return "verified"


CA_VO_FAULTS = ("skip-kind", "skip-binding", "skip-grant-sig", "skip-payload-hash", "skip-result-sig")
CA_VO_ITEMS = [
    (f"k{int(k)}-b{int(b)}-g{int(g)}-p{int(p)}-r{int(r)}", (k, b, g, p, r))
    for k, b, g, p, r in product((False, True), repeat=5)
    if not (k and b and g and p and r)
]

matrix(CONSENT_ACTIONS_TS, "m139_ca_verified_outbox_envelope", (
    "if (env.kind !== expectedKind) throw new Error(\"receipt_outbox_malformed\");",
    "if (env.request_id !== item.request_id || env.to !== item.requester) {",
    'throw new Error("receipt_outbox_binding_mismatch");',
    'if (!await verifyGrantSignature(grant, env.signature)) throw new Error("receipt_outbox_tampered");',
    'if (env.params_hash !== grant.payload_hash) throw new Error("receipt_outbox_tampered");',
    'if (!resultSigned) throw new Error("receipt_outbox_tampered");',
), observable_rows(computed_rows(CA_VO_ITEMS, _ca_verified_outbox_model), _ca_verified_outbox_model, CA_VO_FAULTS),
    _ca_verified_outbox_model, CA_VO_FAULTS, gap=1400)


# ==============================================================================
# 10. workers/xmtp-member/src/consentCardView.ts
# ==============================================================================

_KNOWN_SCOPES = {
    "calendar.free_busy": "low",
    "task.run": "medium",
    "gmail.send": "high",
    "email.receipt": "low",
}
_PROTO_KEYS = ("valueOf", "toString", "constructor", "__proto__", "hasOwnProperty")


def _ccv_proto_immunity_model(state, fault):
    scope, risk_override = state
    if scope in _PROTO_KEYS:
        if fault == "skip-has-own-property":
            return "proto_leak"
        base_risk = "high"
    elif scope in _KNOWN_SCOPES:
        base_risk = _KNOWN_SCOPES[scope]
    else:
        base_risk = "high"
    risk = risk_override if risk_override in ("low", "medium", "high") else base_risk
    allow_bulk = risk != "high"
    if fault == "allow-bulk-high" and risk == "high":
        allow_bulk = True
    return (risk, allow_bulk)


CCV_PI_FAULTS = ("skip-has-own-property", "allow-bulk-high")
CCV_PI_ITEMS = [
    (f"sc_{sc}-ro_{ro}", (sc, ro))
    for sc in ("calendar.free_busy", "task.run", "gmail.send", "email.receipt", "unknown.scope", *_PROTO_KEYS)
    for ro in ("none", "low", "medium", "high", "bogus")
    if (sc in _PROTO_KEYS) or (ro in ("none", "bogus") and sc in ("gmail.send", "unknown.scope")) or (ro == "high")
]

matrix(CONSENT_CARD_VIEW_TS, "m139_ccv_scope_prototype_immunity", (
    "const translation = SCOPE_TRANSLATIONS[record.scope] ?? FALLBACK_TRANSLATION;",
    "const safeTranslation = Object.prototype.hasOwnProperty.call(SCOPE_TRANSLATIONS, record.scope) ? translation : FALLBACK_TRANSLATION;",
    "const riskLevel = normalizeRisk(record.risk_level, safeTranslation.riskLevel);",
    'allowBulk: riskLevel !== "high",',
), observable_rows(computed_rows(CCV_PI_ITEMS, _ccv_proto_immunity_model), _ccv_proto_immunity_model, CCV_PI_FAULTS),
    _ccv_proto_immunity_model, CCV_PI_FAULTS, gap=1100)


def _ccv_purpose_redaction_model(state, fault):
    has_ctrl, has_addr, has_trailing_hex, has_scope_ci, over_280 = state
    leaks = []
    if has_ctrl and fault == "skip-ctrl-strip":
        leaks.append("ctrl")
    if has_addr and fault == "skip-addr-redact":
        leaks.append("addr")
    if has_trailing_hex and fault == "skip-trailing-hex":
        leaks.append("hex_tail")
    if has_scope_ci and fault == "skip-scope-ci":
        leaks.append("scope_ci")
    if over_280 and fault == "skip-truncate":
        leaks.append("unbounded")
    return "clean" if not leaks else "leak:" + ",".join(leaks)


CCV_PR_FAULTS = ("skip-ctrl-strip", "skip-addr-redact", "skip-trailing-hex", "skip-scope-ci", "skip-truncate")
CCV_PR_ITEMS = [
    (f"c{int(c)}-a{int(a)}-h{int(h)}-s{int(s)}-o{int(o)}", (c, a, h, s, o))
    for c, a, h, s, o in product((False, True), repeat=5)
    if (c or a or h or s or o) and not (h and not a)
]

matrix(CONSENT_CARD_VIEW_TS, "m139_ccv_purpose_redaction_extras", (
    'let cleaned = rawPurpose.replace(CONTROL_CHARS_RE, " ").replace(BARE_ADDRESS_RE, "（已隐藏地址）");',
    "cleaned = redactPurposeExtras(cleaned, scope).replace(/ {2,}/g, \" \").trim();",
    "if (cleaned.length > PURPOSE_MAX_CHARS) cleaned = `${cleaned.slice(0, PURPOSE_MAX_CHARS - 1)}…`;",
    "cleaned = cleaned.replace(/[\\uD800-\\uDBFF](?=…$)/u, \"\");",
), observable_rows(computed_rows(CCV_PR_ITEMS, _ccv_purpose_redaction_model), _ccv_purpose_redaction_model, CCV_PR_FAULTS),
    _ccv_purpose_redaction_model, CCV_PR_FAULTS, gap=600)


def _ccv_mask_secret_model(state, fault):
    is_str, raw_len_gt8, clean_len_gt8 = state
    if not is_str and fault != "skip-str":
        return "masked_all"
    if not raw_len_gt8 and fault != "skip-raw-len":
        return "masked_all"
    if not clean_len_gt8 and fault != "skip-clean-len":
        return "masked_all"
    return "head2_tail2_len"


CCV_MS_FAULTS = ("skip-str", "skip-raw-len", "skip-clean-len")
CCV_MS_ITEMS = [
    (f"s{int(s)}-r{int(r)}-c{int(c)}", (s, r, c))
    for s, r, c in product((False, True), repeat=3)
    if not (s and r and c)
]

matrix(CONSENT_CARD_VIEW_TS, "m139_ccv_mask_secret_value", (
    "export function maskSecretValue(value: string): string {",
    'if (typeof value !== "string") return "••••••";',
    "const clean = value.replace(CONTROL_CHARS_RE, \"\");",
    'if (value.length <= 8) return "••••••";',
    'if (clean.length <= 8) return "••••••";',
), observable_rows(computed_rows(CCV_MS_ITEMS, _ccv_mask_secret_model), _ccv_mask_secret_model, CCV_MS_FAULTS),
    _ccv_mask_secret_model, CCV_MS_FAULTS, gap=400)


def _ccv_humanize_expiry_model(state, fault):
    has_exp, is_finite, bucket = state
    if not has_exp:
        return "once"
    if not is_finite and fault != "skip-finite":
        return "once"
    if bucket == "expired" and fault != "skip-expired":
        return "expired"
    if bucket == "le60s":
        return "once"
    if bucket == "lt1h":
        return "minutes"
    return "hours"


CCV_HE_FAULTS = ("skip-finite", "skip-expired")
CCV_HE_ITEMS = [
    ("non_finite", (True, False, "expired")),
    ("expired", (True, True, "expired")),
    ("non_finite_lt1h", (True, False, "lt1h")),
]

matrix(CONSENT_CARD_VIEW_TS, "m139_ccv_humanize_expiry_bounds", (
    "function humanizeExpiry(expiresAt: string | undefined, now: Date): string {",
    'if (!Number.isFinite(ms)) return "只用这一次";',
    'if (ms <= 0) return "已经过期了";',
    'if (ms <= 60_000) return "只用这一次";',
    "if (ms < 3_600_000) return `${Math.max(1, Math.round(ms / 60_000))} 分钟内有效`;",
), observable_rows(computed_rows(CCV_HE_ITEMS, _ccv_humanize_expiry_model), _ccv_humanize_expiry_model, CCV_HE_FAULTS),
    _ccv_humanize_expiry_model, CCV_HE_FAULTS, gap=400)


def _srv_decode_identifier_model(state, fault):
    uri_ok, has_hidden, has_slash, has_bs = state
    if not uri_ok:
        return "400_bad_uri"
    if has_hidden and fault != "skip-hidden":
        return "400_bad_uri"
    if has_slash and fault != "skip-slash":
        return "400_bad_uri"
    if has_bs and fault != "skip-bs":
        return "400_bad_uri"
    return "decoded"


SRV_DI_FAULTS = ("skip-hidden", "skip-slash", "skip-bs")
SRV_DI_ITEMS = [
    (f"h{int(h)}-sl{int(sl)}-bs{int(bs)}", (True, h, sl, bs))
    for h, sl, bs in product((False, True), repeat=3)
    if h or sl or bs
]

matrix(SERVER_TS, "m139_srv_decode_identifier_guard", (
    "function decodeIdentifier(raw: string): string {",
    "const value = decodeSegment(raw);",
    'if (HIDDEN_IDENTIFIER_RE.test(value)) throw new HelperHttpError(400, "bad_uri_segment");',
    'if (value.includes("/") || value.includes("\\\\")) throw new HelperHttpError(400, "bad_uri_segment");',
    "return value;",
), observable_rows(computed_rows(SRV_DI_ITEMS, _srv_decode_identifier_model), _srv_decode_identifier_model, SRV_DI_FAULTS),
    _srv_decode_identifier_model, SRV_DI_FAULTS, gap=300)


def _srv_mode_auth_model(state, fault):
    pairing, token_match, hub_origin_ok, cap_format_ok, expiry_ok, cap_match, local_session_ok = state
    hub_session = (
        (not pairing or fault == "allow-pairing-hub")
        and (token_match or fault == "allow-stale-token")
        and (hub_origin_ok or fault == "allow-non-hub-origin")
        and (cap_format_ok or fault == "skip-cap-format")
        and (expiry_ok or fault == "allow-expired-cap")
        and (cap_match or fault == "skip-cap-hmac")
    )
    if hub_session:
        return "allow_hub"
    if local_session_ok:
        return "allow_local"
    return "403_local_session_required"


SRV_MA_FAULTS = (
    "allow-pairing-hub",
    "allow-stale-token",
    "allow-non-hub-origin",
    "skip-cap-format",
    "allow-expired-cap",
    "skip-cap-hmac",
)
SRV_MA_ITEMS = [
    ("pairing", (True, True, True, True, True, True, False)),
    ("stale_token", (False, False, True, True, True, True, False)),
    ("non_hub_origin", (False, True, False, True, True, True, False)),
    ("bad_cap_format", (False, True, True, False, True, True, False)),
    ("expired_cap", (False, True, True, True, False, True, False)),
    ("bad_cap_hmac", (False, True, True, True, True, False, False)),
    ("pairing_and_exp", (True, True, True, True, False, True, False)),
    ("origin_and_hmac", (False, True, False, True, True, False, False)),
]

matrix(SERVER_TS, "m139_srv_seat_mode_auth_gate", (
    "const hubSession = !pairing && cfg?.helperToken && deps.config()?.helperToken === cfg.helperToken &&",
    "origin !== undefined && isHubOrigin(origin, hubOrigin) && capability &&",
    "validExpiry(Number(capability[1])) &&",
    "matchesCapability(modeCapability(cfg.helperId, seatId, Number(capability[1])), capability[2]);",
    "if (!hubSession) requireLocalSession();",
), observable_rows(computed_rows(SRV_MA_ITEMS, _srv_mode_auth_model), _srv_mode_auth_model, SRV_MA_FAULTS),
    _srv_mode_auth_model, SRV_MA_FAULTS, gap=500)


def _srv_classify_matrix_model(state, fault):
    method, route = state
    if route == "/api/helper/install" and method == "GET":
        return "public-read"
    if route in ("/api/local-session", "/api/unpair") and method == "POST":
        return "ticket-write" if fault == "downgrade-unpair" else "owner-write"
    if route == "/api/seats" and method == "POST":
        return "owner-write" if fault == "skip-seat-write" else "seat-write"
    if route == "/api/seats/:id/pause" and method == "POST":
        return "public-read" if fault == "downgrade-pause" else "owner-write"
    if route == "/api/seats/:id/mode" and method == "POST":
        return "public-read" if fault == "downgrade-mode" else "seat-mode-write"
    return "none"


SRV_CL_FAULTS = ("downgrade-unpair", "skip-seat-write", "downgrade-pause", "downgrade-mode")
SRV_CL_ITEMS = [
    ("local_session", ("POST", "/api/local-session")),
    ("unpair", ("POST", "/api/unpair")),
    ("create_seat", ("POST", "/api/seats")),
    ("pause_seat", ("POST", "/api/seats/:id/pause")),
    ("mode_seat", ("POST", "/api/seats/:id/mode")),
]

matrix(SERVER_TS, "m139_srv_route_classify_matrix", (
    'if (method === "POST" && ["/api/local-session", "/api/unpair"].includes(pathname)) return "owner-write";',
    'if (method === "POST" && pathname === "/api/session") return "seat-mode-write";',
    'if (method === "POST" && pathname === "/api/seats") return "seat-write";',
    'if (method === "DELETE" && /^\\/api\\/seats\\/[^/]+$/.test(pathname)) return "owner-write";',
    'if (method === "POST" && /^\\/api\\/seats\\/[^/]+\\/(pause|resume)$/.test(pathname)) return "owner-write";',
    'if (method === "POST" && /^\\/api\\/seats\\/[^/]+\\/mode$/.test(pathname)) return "seat-mode-write";',
), observable_rows(computed_rows(SRV_CL_ITEMS, _srv_classify_matrix_model), _srv_classify_matrix_model, SRV_CL_FAULTS),
    _srv_classify_matrix_model, SRV_CL_FAULTS, gap=500)


def _sr_local_existing_model(state, fault):
    hub_status, has_local_group, has_hub_group, paused = state
    if hub_status in ("removed", "404") and fault != "skip-gone-cleanup":
        return "stop_and_remove_recreate"
    if not has_local_group and has_hub_group and fault != "skip-group-backfill":
        return "save_group_and_view"
    if not paused and fault != "start-when-paused":
        return "start_and_view"
    if paused and fault == "start-when-paused":
        return "start_and_view"
    return "return_view_paused"


SR_LE_FAULTS = ("skip-gone-cleanup", "skip-group-backfill", "start-when-paused")
SR_LE_ITEMS = [
    ("removed", ("removed", True, True, False)),
    ("removed_paused", ("removed", False, False, True)),
    ("hub_404", ("404", True, True, False)),
    ("backfill_active", ("ok", False, True, False)),
    ("backfill_paused", ("ok", False, True, True)),
    ("existing_paused", ("ok", True, True, True)),
    ("existing_active", ("ok", True, True, False)),
    ("existing_no_group_paused", ("ok", False, False, True)),
]

matrix(SEAT_ROUTES_TS, "m139_sr_local_existing_reconcile", (
    'if (st.group_status === "removed") {',
    "gone = true;",
    "} else if (!existing.xmtpGroupId && st.xmtp_group_id) {",
    "gone = err instanceof HubError && err.status === 404;",
    "await deps.supervisor.stop(existing.seatId);",
    "await deps.store.remove(existing.seatId);",
    "if (!existing.pausedAt) await deps.supervisor.start(existing.seatId);",
), observable_rows(computed_rows(SR_LE_ITEMS, _sr_local_existing_model), _sr_local_existing_model, SR_LE_FAULTS),
    _sr_local_existing_model, SR_LE_FAULTS, gap=600)


def _sr_response_mode_model(state, fault):
    mode_valid, rec_exists, changed, paused, running = state
    if not mode_valid and fault != "allow-bad-mode":
        return "400_invalid_response_mode"
    if not rec_exists and fault != "skip-404":
        return "404_seat_not_found"
    if not changed:
        return "noop_view"
    if not paused and running and fault != "skip-restart":
        return "save_and_restart"
    return "save_only"


SR_RM_FAULTS = ("allow-bad-mode", "skip-404", "skip-restart")
SR_RM_ITEMS = [
    ("bad_mode", (False, True, True, False, True)),
    ("missing_rec", (True, False, True, False, True)),
    ("changed_running", (True, True, True, False, True)),
    ("changed_paused", (True, True, True, True, True)),
    ("changed_stopped", (True, True, True, False, False)),
    ("bad_mode_missing", (False, False, True, False, True)),
]

matrix(SEAT_ROUTES_TS, "m139_sr_set_response_mode_gate", (
    'if (mode !== "active" && mode !== "watch") throw new HelperHttpError(400, "invalid_response_mode");',
    "const rec = await deps.store.get(seatId);",
    'if (!rec) throw new HelperHttpError(404, "seat_not_found");',
    "const shouldRestart = !rec.pausedAt && current && current.status !== \"stopped\";",
    "await deps.supervisor.stop(seatId);",
), observable_rows(computed_rows(SR_RM_ITEMS, _sr_response_mode_model), _sr_response_mode_model, SR_RM_FAULTS),
    _sr_response_mode_model, SR_RM_FAULTS, gap=500)


def _seats_read_record_model(state, fault):
    id_ok, file_symlink, is_file, dir_symlink, dir_is_dir, dir_secure, file_secure, dev_ino_same = state
    if not id_ok and fault != "skip-id-re":
        return "null"
    if file_symlink and fault != "allow-file-symlink":
        return "throw_symlink"
    if not is_file:
        return "null"
    if (dir_symlink or not dir_is_dir) and fault != "allow-dir-symlink":
        return "throw_dir"
    if not dir_secure and fault != "skip-dir-mode":
        return "throw_mode"
    if not file_secure and fault != "skip-file-mode":
        return "throw_mode"
    if not dev_ino_same and fault != "skip-toctou":
        return "throw_changed"
    return "parse"


SEATS_RR_FAULTS = (
    "skip-id-re",
    "allow-file-symlink",
    "allow-dir-symlink",
    "skip-dir-mode",
    "skip-file-mode",
    "skip-toctou",
)
SEATS_RR_ITEMS = [
    ("bad_id", (False, False, True, False, True, True, True, True)),
    ("file_symlink", (True, True, True, False, True, True, True, True)),
    ("dir_symlink", (True, False, True, True, True, True, True, True)),
    ("dir_not_dir", (True, False, True, False, False, True, True, True)),
    ("dir_open_mode", (True, False, True, False, True, False, True, True)),
    ("file_open_mode", (True, False, True, False, True, True, False, True)),
    ("dir_changed", (True, False, True, False, True, True, True, False)),
    ("dir_sym_and_mode", (True, False, True, True, True, False, True, True)),
    ("bad_id_and_file_mode", (False, False, True, False, True, True, False, True)),
]

matrix(SEATS_TS, "m139_seats_read_record_nofollow_toctou", (
    "if (!SEAT_ID_RE.test(seatId)) return null;",
    "if (st.isSymbolicLink()) throw new Error(`refusing to read seat record ${seatId}: symlink`);",
    "if (dirSt.isSymbolicLink() || !dirSt.isDirectory()) {",
    "assertSecureMode(dirSt.mode & 0o777, `seat directory ${seatId}`);",
    "assertSecureMode(st.mode & 0o777, `seat record ${seatId}`);",
    "if (dirStAfter.dev !== dirSt.dev || dirStAfter.ino !== dirSt.ino) throw new Error(`refusing to read seat directory ${seatId}: directory changed`);",
), observable_rows(computed_rows(SEATS_RR_ITEMS, _seats_read_record_model), _seats_read_record_model, SEATS_RR_FAULTS),
    _seats_read_record_model, SEATS_RR_FAULTS, gap=500)


def _seats_onexit_model(state, fault):
    same_child, stopping, exit_zero, missing_id, exhausted = state
    if not same_child and fault != "allow-stale-exit":
        return "ignore"
    if stopping and fault != "restart-when-stopping":
        return "stopped_idle"
    if exit_zero and fault != "restart-on-zero":
        return "stopped_clean"
    if missing_id and fault != "retry-missing-id":
        return "crashed_corrupt"
    if exhausted and fault != "ignore-exhausted":
        return "crashed_exhausted"
    return "schedule_restart"


SEATS_OE_FAULTS = ("allow-stale-exit", "restart-when-stopping", "restart-on-zero", "retry-missing-id", "ignore-exhausted")
SEATS_OE_ITEMS = [
    ("stale_child", (False, False, False, False, False)),
    ("stopping", (True, True, False, False, False)),
    ("exit_zero", (True, False, True, False, False)),
    ("missing_id", (True, False, False, True, False)),
    ("exhausted", (True, False, False, False, True)),
    ("stale_and_stopping", (False, True, False, False, False)),
    ("missing_and_exhausted", (True, False, False, True, True)),
]

matrix(SEATS_TS, "m139_seats_supervisor_onexit_sm", (
    "if (!state || state.child !== child) return;",
    "if (state.stopping) {",
    'if (why === "exit code 0") {',
    "if (MISSING_IDENTITY_UPDATE_RE.test(tail)) {",
    "const exhausted = state.failures >= MAX_FAILURES;",
    "if (exhausted) return;",
), observable_rows(computed_rows(SEATS_OE_ITEMS, _seats_onexit_model), _seats_onexit_model, SEATS_OE_FAULTS),
    _seats_onexit_model, SEATS_OE_FAULTS, gap=600)


def _cq_constraints_model(state, fault):
    is_obj, is_arr, allowed_keys, has_from_to, query_ok, empty_pair, is_range = state
    if (not is_obj or is_arr) and fault != "skip-obj":
        return False
    if not allowed_keys and fault != "allow-extra-key":
        return False
    if not has_from_to and fault != "skip-own-from-to":
        return False
    if not query_ok and fault != "skip-query-check":
        return False
    if empty_pair:
        return True
    if not is_range and fault != "skip-date-range":
        return False
    return True


CQ_CN_FAULTS = ("skip-obj", "allow-extra-key", "skip-own-from-to", "skip-query-check", "skip-date-range")
CQ_CN_ITEMS = [
    ("not_obj", (False, False, True, True, True, False, True)),
    ("array", (True, True, True, True, True, False, True)),
    ("extra_key", (True, False, False, True, True, False, True)),
    ("missing_from_to", (True, False, True, False, True, False, True)),
    ("bad_query", (True, False, True, True, False, False, True)),
    ("bad_range", (True, False, True, True, True, False, False)),
    ("extra_and_bad_range", (True, False, False, True, True, False, False)),
    ("bad_query_empty_pair", (True, False, True, True, False, True, True)),
]

matrix(CONSENT_QUEUE_TS, "m139_cq_valid_constraints_guard", (
    "function validConsentConstraints(value: unknown): value is DateRange {",
    'if (!keys.every((key) => key === "date_from" || key === "date_to" || key === "query")) return false;',
    'if (!Object.prototype.hasOwnProperty.call(value, "date_from") || !Object.prototype.hasOwnProperty.call(value, "date_to")) return false;',
    'if (range.date_from === "" && range.date_to === "") return true;',
    "return isDateRange(range);",
), observable_rows(computed_rows(CQ_CN_ITEMS, _cq_constraints_model), _cq_constraints_model, CQ_CN_FAULTS),
    _cq_constraints_model, CQ_CN_FAULTS, gap=500)


def _cq_exact_json_model(state, fault):
    is_finite_num, is_cycle, sparse_array, custom_proto = state
    if not is_finite_num and fault != "allow-nan-inf":
        return False
    if is_cycle and fault != "allow-cycle":
        return False
    if sparse_array and fault != "allow-sparse-array":
        return False
    if custom_proto and fault != "allow-custom-proto":
        return False
    return True


CQ_EJ_FAULTS = ("allow-nan-inf", "allow-cycle", "allow-sparse-array", "allow-custom-proto")
CQ_EJ_ITEMS = [
    (f"f{int(f)}-c{int(c)}-s{int(s)}-p{int(p)}", (f, c, s, p))
    for f, c, s, p in product((False, True), repeat=4)
    if not (f and not c and not s and not p)
]

matrix(CONSENT_QUEUE_TS, "m139_cq_exact_json_value_guard", (
    "function exactJsonValue(value: unknown, seen = new Set<object>()): boolean {",
    'if (typeof value === "number") return Number.isFinite(value);',
    'if (!value || typeof value !== "object" || seen.has(value)) return false;',
    "if (Object.keys(value).length !== value.length) return false;",
    "if (prototype !== Object.prototype && prototype !== null) return false;",
), observable_rows(computed_rows(CQ_EJ_ITEMS, _cq_exact_json_model), _cq_exact_json_model, CQ_EJ_FAULTS),
    _cq_exact_json_model, CQ_EJ_FAULTS, gap=500)


def _cq_valid_patch_model(state, fault):
    key_allowed, time_ok, outbox_ok, resend_ok, status_ok, receipt_ok, summary_ok = state
    if not key_allowed and fault != "allow-extra-patch-key":
        return False
    if not time_ok and fault != "skip-time":
        return False
    if not outbox_ok and fault != "skip-outbox":
        return False
    if not resend_ok and fault != "skip-resend-bound":
        return False
    if not status_ok and fault != "skip-status":
        return False
    if not receipt_ok and fault != "skip-receipt":
        return False
    if not summary_ok and fault != "skip-summary":
        return False
    return True


CQ_VP_FAULTS = (
    "allow-extra-patch-key",
    "skip-time",
    "skip-outbox",
    "skip-resend-bound",
    "skip-status",
    "skip-receipt",
    "skip-summary",
)
CQ_VP_ITEMS = [
    ("extra_key", (False, True, True, True, True, True, True)),
    ("bad_time", (True, False, True, True, True, True, True)),
    ("bad_outbox", (True, True, False, True, True, True, True)),
    ("bad_resend", (True, True, True, False, True, True, True)),
    ("bad_status", (True, True, True, True, False, True, True)),
    ("bad_receipt", (True, True, True, True, True, False, True)),
    ("bad_summary", (True, True, True, True, True, True, False)),
    ("bad_resend_and_status", (True, True, True, False, False, True, True)),
]

matrix(CONSENT_QUEUE_TS, "m139_cq_valid_patch_guard", (
    "function validConsentPatch(patch: Record<string, unknown>): boolean {",
    "if (!CONSENT_PATCH_KEYS.has(key)) return false;",
    'if (key === "outbox" && !validOutboxText(value)) return false;',
    'if (key === "resend_count" && (!Number.isInteger(value) || (value as number) < 0 || (value as number) > MAX_RECEIPT_RESEND_COUNT)) return false;',
    'if (key === "result_status" && value !== "executed" && value !== "failed" && value !== "uncertain") return false;',
    'if (key === "result_receipt" && !validReceiptText(value, RESULT_RECEIPT_MAX_CHARS)) return false;',
    'if (key === "result_summary" && !isBoundedText(value, RESULT_SUMMARY_MAX_CHARS)) return false;',
), observable_rows(computed_rows(CQ_VP_ITEMS, _cq_valid_patch_model), _cq_valid_patch_model, CQ_VP_FAULTS),
    _cq_valid_patch_model, CQ_VP_FAULTS, gap=500)


def _cq_shape_whitelist_model(state, fault):
    keys_ok, kind_ok, params_hash_ok, source_ok, account_ok = state
    if not keys_ok and fault != "allow-unknown-key":
        return False
    if not kind_ok and fault != "allow-bad-kind":
        return False
    if not params_hash_ok and fault != "allow-bad-hash":
        return False
    if not source_ok and fault != "allow-bad-source":
        return False
    if not account_ok and fault != "allow-bad-account":
        return False
    return True


CQ_SW_FAULTS = ("allow-unknown-key", "allow-bad-kind", "allow-bad-hash", "allow-bad-source", "allow-bad-account")
CQ_SW_ITEMS = [
    (f"k{int(k)}-ki{int(ki)}-h{int(h)}-so{int(so)}-ac{int(ac)}", (k, ki, h, so, ac))
    for k, ki, h, so, ac in product((False, True), repeat=5)
    if not (k and ki and h and so and ac)
]

matrix(CONSENT_QUEUE_TS, "m139_cq_valid_shape_whitelist", (
    "if (Object.keys(raw).some((key) => !CONSENT_KEYS.has(key))) return false;",
    'if (raw.kind !== undefined && raw.kind !== "data" && raw.kind !== "action") return false;',
    'if (raw.params_hash !== undefined && (typeof raw.params_hash !== "string" || !/^[0-9a-f]{64}$/.test(raw.params_hash))) return false;',
    'if (raw.source !== undefined && raw.source !== "envelope" && raw.source !== "trigger") return false;',
    'if (raw.account_id !== undefined && (typeof raw.account_id !== "string" || !/^[a-zA-Z0-9._-]{1,64}$/.test(raw.account_id))) return false;',
), observable_rows(computed_rows(CQ_SW_ITEMS, _cq_shape_whitelist_model), _cq_shape_whitelist_model, CQ_SW_FAULTS),
    _cq_shape_whitelist_model, CQ_SW_FAULTS, gap=1400)


def _ca_action_binding_model(state, fault):
    hash_match, account_match, has_connector, exec_threw, is_local = state
    if not hash_match and fault != "skip-params-hash":
        return "denied_tampered"
    if not account_match and fault != "skip-account-bind":
        return "denied_tampered"
    if not has_connector and fault != "skip-connector-check":
        return "no_connector"
    if exec_threw and fault != "treat-throw-as-failed":
        return "uncertain_terminal"
    if is_local:
        return "closed_locally"
    return "send_and_close"


CA_AB_FAULTS = ("skip-params-hash", "skip-account-bind", "skip-connector-check", "treat-throw-as-failed")
CA_AB_ITEMS = [
    ("hash_mismatch", (False, True, True, False, False)),
    ("account_mismatch", (True, False, True, False, False)),
    ("no_connector", (True, True, False, False, False)),
    ("exec_threw", (True, True, True, True, False)),
    ("exec_threw_local", (True, True, True, True, True)),
    ("hash_and_account", (False, False, True, False, False)),
    ("account_and_conn", (True, False, False, False, False)),
    ("no_conn_local", (True, True, False, False, True)),
]

matrix(CONSENT_ACTIONS_TS, "m139_ca_action_params_account_binding", (
    "if (item.params_hash !== hashPayload(params)) return tampered();",
    "if (boundAccount !== item.account_id) return tampered();",
    "if (!connector?.execute) {",
    'receipt = { status: "uncertain" };',
    'const terminal = receipt.status === "uncertain" ? "uncertain" : "completed";',
), observable_rows(computed_rows(CA_AB_ITEMS, _ca_action_binding_model), _ca_action_binding_model, CA_AB_FAULTS),
    _ca_action_binding_model, CA_AB_FAULTS, gap=2200)


def _ca_resend_gate_model(state, fault):
    has_outbox, status_ok, revoked, under_cap, is_local = state
    if (not has_outbox or not status_ok) and fault != "skip-outbox-status":
        return "no_outbox"
    if revoked and fault != "skip-revoked":
        return "requester_revoked"
    if not under_cap and fault != "skip-resend-cap":
        return "resend_cap"
    if is_local:
        return "clear_local"
    return "refresh_and_send"


CA_RG_FAULTS = ("skip-outbox-status", "skip-revoked", "skip-resend-cap")
CA_RG_ITEMS = [
    (f"o{int(o)}-s{int(s)}-r{int(r)}-u{int(u)}-l{int(l)}", (o, s, r, u, l))
    for o, s, r, u, l in product((False, True), repeat=5)
    if (not o or not s or r or not u) and not (not o and not s)
]

matrix(CONSENT_ACTIONS_TS, "m139_ca_resend_receipt_gate", (
    'typeof item.outbox !== "string" ||',
    '(item.status !== "awaiting_receipt" && item.status !== "uncertain")',
    'return { ok: false, reason: "no_outbox" };',
    'if (deps.isRequesterRevoked?.(item.requester, item.conversation_id)) return { ok: false, reason: "requester_revoked" };',
    "if ((item.resend_count ?? 0) >= MAX_RECEIPT_RESENDS) {",
    'return { ok: false, reason: "resend_cap" };',
), observable_rows(computed_rows(CA_RG_ITEMS, _ca_resend_gate_model), _ca_resend_gate_model, CA_RG_FAULTS),
    _ca_resend_gate_model, CA_RG_FAULTS, gap=500)


def _actsync_checkpoint_model(state, fault):
    is_signed, verify_ok, room_match, stream_match, seq_newer = state
    if (not is_signed or not verify_ok) and fault != "skip-sig-verify":
        return "skip"
    if not room_match and fault != "skip-room-match":
        return "skip"
    if not stream_match and fault != "skip-stream-match":
        return "skip"
    if not seq_newer and fault != "skip-seq-monotonic":
        return "skip"
    return "report_checkpoint"


AS_CK_FAULTS = ("skip-sig-verify", "skip-room-match", "skip-stream-match", "skip-seq-monotonic")
AS_CK_ITEMS = [
    (f"sg{int(a)}-v{int(b)}-r{int(c)}-st{int(d)}-n{int(e)}", (a, b, c, d, e))
    for a, b, c, d, e in product((False, True), repeat=5)
    if (not a or not b or not c or not d or not e) and not (not a and not b)
]

matrix(ACTIVITY_SYNC_TS, "m139_actsync_checkpoint_verification_gate", (
    "isSignedLedgerCheckpoint(rawCp) &&",
    "checkpointVerification.ok &&",
    "rawCp.room_id === rec.roomId &&",
    "rawCp.stream_id === ledgerSigner &&",
    "if (rawCp.head_seq > prevSeq) {",
    "await client.reportCheckpoints([rawCp]);",
), observable_rows(computed_rows(AS_CK_ITEMS, _actsync_checkpoint_model), _actsync_checkpoint_model, AS_CK_FAULTS),
    _actsync_checkpoint_model, AS_CK_FAULTS, gap=400)


def _actsync_optional_subject_model(state, fault):
    is_str, non_empty, has_hidden = state
    if (not is_str or not non_empty) and fault != "allow-empty":
        return "null"
    if has_hidden and fault != "allow-hidden":
        return "null"
    return "bounded"


AS_OS_FAULTS = ("allow-empty", "allow-hidden")
AS_OS_ITEMS = [
    (f"s{int(s)}-n{int(n)}-h{int(h)}", (s, n, h))
    for s, n, h in product((False, True), repeat=3)
    if not (s and n and not h)
]

matrix(ACTIVITY_SYNC_TS, "m139_actsync_optional_subject_guard", (
    "function optionalActivitySubject(value: unknown): string | null {",
    'if (typeof value !== "string" || value.length === 0) return null;',
    "const bounded = truncateUtf16PreserveSurrogate(value, 64);",
    "return bounded.length > 0 && !HIDDEN_IDENTIFIER_RE.test(bounded) ? bounded : null;",
), observable_rows(computed_rows(AS_OS_ITEMS, _actsync_optional_subject_model), _actsync_optional_subject_model, AS_OS_FAULTS),
    _actsync_optional_subject_model, AS_OS_FAULTS, gap=300)


def _ccv_card_view_fields_model(state, fault):
    status, source, purpose_non_empty = state
    can_revoke = (status == "approved") if fault != "allow-revoke-any" else True
    who = "trigger" if source == "trigger" else "assistant"
    if fault == "ignore-trigger-source" and source == "trigger":
        who = "assistant"
    purpose = "shown" if purpose_non_empty else "fallback_empty"
    if fault == "leak-empty-purpose" and not purpose_non_empty:
        purpose = ""
    return (can_revoke, who, purpose)


CCV_CV_FAULTS = ("allow-revoke-any", "ignore-trigger-source", "leak-empty-purpose")
CCV_CV_ITEMS = [
    (f"{st}-{src}-p{int(p)}", (st, src, p))
    for st in ("pending", "approved", "denied", "expired", "completed", "uncertain")
    for src in ("envelope", "trigger")
    for p in (False, True)
    if st != "approved" or src == "trigger" or not p
]

matrix(CONSENT_CARD_VIEW_TS, "m139_ccv_card_view_semantic_fields", (
    'const isTrigger = record.source === "trigger";',
    'whoLabel: isTrigger ? "你设的自动提醒想请你拍板" : "房间里的一位助手想请你拍板",',
    'canRevoke: status === "approved",',
    'purposeLabel: purpose.length > 0 ? purpose : "（没写用途）",',
), observable_rows(computed_rows(CCV_CV_ITEMS, _ccv_card_view_fields_model), _ccv_card_view_fields_model, CCV_CV_FAULTS),
    _ccv_card_view_fields_model, CCV_CV_FAULTS, gap=600)


def _ca_crash_recovery_model(state, fault):
    status, kind, has_outbox, is_local, revoked = state
    if (status != "uncertain" or kind != "action") and fault != "skip-status-kind":
        return "skip"
    if has_outbox and fault != "overwrite-outbox":
        return "skip"
    if is_local and fault != "sign-local-only":
        return "skip"
    if revoked and fault != "sign-for-revoked":
        return "skip"
    return "persist_uncertain_receipt"


CA_CR_FAULTS = ("skip-status-kind", "overwrite-outbox", "sign-local-only", "sign-for-revoked")
CA_CR_ITEMS = [
    (f"{st}-{ki}-o{int(o)}-l{int(l)}-r{int(r)}", (st, ki, o, l, r))
    for st in ("uncertain", "executing", "completed")
    for ki in ("action", "data")
    for o, l, r in product((False, True), repeat=3)
    if ((st != "uncertain" or ki != "action") and not o and not l and not r)
    or (st == "uncertain" and ki == "action" and (o or l or r))
]

matrix(CONSENT_ACTIONS_TS, "m139_ca_crash_recovery_receipts", (
    'if (item.status !== "uncertain" || item.kind !== "action") continue;',
    'if (typeof item.outbox === "string") continue;',
    'if (item.conversation_id === "") continue;',
    "if (deps.isRequesterRevoked?.(item.requester, item.conversation_id)) continue;",
    "const grant: Grant = { ...base, payload_hash: item.params_hash ?? base.payload_hash };",
), observable_rows(computed_rows(CA_CR_ITEMS, _ca_crash_recovery_model), _ca_crash_recovery_model, CA_CR_FAULTS),
    _ca_crash_recovery_model, CA_CR_FAULTS, gap=500)


def _cq_revoke_all_model(state, fault):
    status, same_requester, same_conv = state
    if status not in ("pending", "approved"):
        if fault == "deny-in-flight" and status in ("executing", "awaiting_receipt"):
            return "denied"
        return "unchanged"
    if not same_requester and fault != "ignore-requester":
        return "unchanged"
    if not same_conv and fault != "ignore-conv":
        return "unchanged"
    return "denied"


CQ_RA_FAULTS = ("deny-in-flight", "ignore-requester", "ignore-conv")
CQ_RA_ITEMS = [
    (f"{st}-rq{int(rq)}-cv{int(cv)}", (st, rq, cv))
    for st in ("pending", "approved", "executing", "awaiting_receipt")
    for rq, cv in ((True, True), (False, True), (True, False))
    if (st in ("pending", "approved") and not (rq and cv))
    or (st in ("executing", "awaiting_receipt") and rq and cv)
]

matrix(CONSENT_QUEUE_TS, "m139_cq_deny_all_pending_for_requester", (
    "async denyAllPendingForRequester(requester: string, conversationId: string, now: Date): Promise<string[]> {",
    'if ((item.status === "pending" || item.status === "approved")',
    "&& item.requester === requester && item.conversation_id === conversationId) {",
    'item.status = "denied";',
), observable_rows(computed_rows(CQ_RA_ITEMS, _cq_revoke_all_model), _cq_revoke_all_model, CQ_RA_FAULTS),
    _cq_revoke_all_model, CQ_RA_FAULTS, gap=400)


def _cq_recover_load_model(state, fault):
    status = state[0]
    if status == "executing":
        return "executing" if fault == "keep-executing" else "uncertain"
    if status == "awaiting_receipt" and fault == "wipe-awaiting":
        return "uncertain"
    return status


CQ_RL_FAULTS = ("keep-executing", "wipe-awaiting")
CQ_RL_ITEMS = [
    ("executing", ("executing",)),
    ("awaiting_receipt", ("awaiting_receipt",)),
]

matrix(CONSENT_QUEUE_TS, "m139_cq_recover_after_load", (
    "async recoverAfterLoad(): Promise<PendingConsent[]> {",
    'if (item.status === "executing") {',
    'item.status = "uncertain";',
), observable_rows(computed_rows(CQ_RL_ITEMS, _cq_recover_load_model), _cq_recover_load_model, CQ_RL_FAULTS),
    _cq_recover_load_model, CQ_RL_FAULTS, gap=400)


def _srv_session_proof_model(state, fault):
    pairing, origin_hub, token_same, seat_id_ok, proof_format_ok, expiry_ok, sig_ok = state
    if (pairing or not origin_hub or not token_same or not seat_id_ok) and fault != "skip-precondition":
        return "403_invalid_session_proof"
    if not proof_format_ok and fault != "skip-proof-format":
        return "403_invalid_session_proof"
    if not expiry_ok and fault != "skip-expiry":
        return "403_invalid_session_proof"
    if not sig_ok and fault != "skip-hmac":
        return "403_invalid_session_proof"
    return "200_mode_capability"


SRV_SP_FAULTS = ("skip-precondition", "skip-proof-format", "skip-expiry", "skip-hmac")
SRV_SP_ITEMS = [
    ("pairing", (True, True, True, True, True, True, True)),
    ("non_hub", (False, False, True, True, True, True, True)),
    ("stale_token", (False, True, False, True, True, True, True)),
    ("bad_seat_id", (False, True, True, False, True, True, True)),
    ("bad_proof_fmt", (False, True, True, True, False, True, True)),
    ("expired", (False, True, True, True, True, False, True)),
    ("bad_sig", (False, True, True, True, True, True, False)),
    ("expired_and_bad_sig", (False, True, True, True, True, False, False)),
]

matrix(SERVER_TS, "m139_srv_hub_session_proof_gate", (
    'if (method === "POST" && url.pathname === "/api/session") {',
    "if (pairing || !origin || !cfg?.helperToken || !isHubOrigin(origin, hubOrigin) ||",
    "!/^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test(body.seat_id)) {",
    "const proof = /^(\\d{10})\\.([a-f0-9]{32})\\.([a-f0-9]{64})$/.exec(body.proof);",
    "if (!validExpiry(expiresAt) || !matchesCapability(expected, signature)) {",
    'throw new HelperHttpError(403, "invalid_session_proof");',
), observable_rows(computed_rows(SRV_SP_ITEMS, _srv_session_proof_model), _srv_session_proof_model, SRV_SP_FAULTS),
    _srv_session_proof_model, SRV_SP_FAULTS, gap=600)


def _srv_content_length_model(state, fault):
    all_digits, over_max_digits = state
    if not all_digits and fault != "allow-non-digits":
        return "null"
    if over_max_digits and fault != "skip-digit-cap":
        return "over_max"
    return "parsed"


SRV_CLN_FAULTS = ("allow-non-digits", "skip-digit-cap")
SRV_CLN_ITEMS = [
    ("non_digits", (False, False)),
    ("huge_digits", (True, True)),
    ("non_digits_huge", (False, True)),
]

matrix(SERVER_TS, "m139_srv_parse_content_length_bounds", (
    "function parseContentLength(value: string): number | null {",
    "if (!/^\\d+$/.test(trimmed)) return null;",
    'const digits = trimmed.replace(/^0+/, "") || "0";',
    "return digits.length > String(MAX_BODY).length ? MAX_BODY + 1 : Number(digits);",
), observable_rows(computed_rows(SRV_CLN_ITEMS, _srv_content_length_model), _srv_content_length_model, SRV_CLN_FAULTS),
    _srv_content_length_model, SRV_CLN_FAULTS, gap=300)


def _disc_report_sanitize_model(state, fault):
    is_arr, has_dup_id, checked_at_ok, fallback_ok = state
    if not is_arr and fault != "throw-non-array":
        raw_count = 0
    else:
        raw_count = 1
    deduped = raw_count if not has_dup_id else (2 if fault == "allow-dup-id" else 1)
    if checked_at_ok:
        ts = "raw_ts"
    elif fallback_ok:
        ts = "fallback_ts"
    else:
        ts = "bad_ts" if fault == "allow-bad-ts" else "epoch"
    return (deduped, ts)


DISC_RS_FAULTS = ("throw-non-array", "allow-dup-id", "allow-bad-ts")
DISC_RS_ITEMS = [
    ("non_array", (False, False, True, True)),
    ("dup_id", (True, True, True, True)),
    ("bad_ts_fallback_bad", (True, False, False, False)),
    ("non_arr_bad_ts", (False, False, False, False)),
    ("dup_id_bad_ts", (True, True, False, False)),
]

matrix(DISCOVER_TS, "m139_disc_sanitize_discovery_report", (
    "export function sanitizeAssistantDiscoveryReport(input: unknown, fallbackCheckedAt: string): AssistantDiscoveryReport {",
    "const rawAssistants = Array.isArray(raw.assistants) ? raw.assistants : [];",
    "if (spec && !firstById.has(spec.id)) firstById.set(spec.id, item);",
    'checkedAt: validCheckedAt(raw.checkedAt) ?? validCheckedAt(fallbackCheckedAt) ?? "1970-01-01T00:00:00.000Z",',
), observable_rows(computed_rows(DISC_RS_ITEMS, _disc_report_sanitize_model), _disc_report_sanitize_model, DISC_RS_FAULTS),
    _disc_report_sanitize_model, DISC_RS_FAULTS, gap=600)


def _seats_next_port_model(state, fault):
    base_used, next_used, at_max = state
    if at_max and fault != "overflow-65536":
        return "throw_exhausted"
    if base_used and next_used:
        return "base" if fault == "return-used-port" else "base_plus_2"
    if base_used:
        return "base" if fault == "return-used-port" else "base_plus_1"
    return "base"


SEATS_NP_FAULTS = ("overflow-65536", "return-used-port")
SEATS_NP_ITEMS = [
    ("exhausted", (True, True, True)),
    ("base_and_next", (True, True, False)),
    ("base_only", (True, False, False)),
]

matrix(SEATS_TS, "m139_seats_next_free_console_port", (
    "export function nextFreeConsolePort(usedPorts: Iterable<number>): number {",
    "while (used.has(port)) {",
    'if (port === 65_535) throw new Error("seat_console_port_exhausted");',
    "port += 1;",
), observable_rows(computed_rows(SEATS_NP_ITEMS, _seats_next_port_model), _seats_next_port_model, SEATS_NP_FAULTS),
    _seats_next_port_model, SEATS_NP_FAULTS, gap=300)


def _sr_pause_resume_model(state, fault):
    op, rec_exists, currently_paused, has_paused_source = state
    if not rec_exists and fault != "skip-404":
        return "404_seat_not_found"
    if op == "pause":
        if not currently_paused and fault != "skip-pause-save":
            return "mark_local_and_stop"
        return "stop_idempotent"
    if (currently_paused or has_paused_source) and fault != "skip-resume-clear":
        return "clear_and_start"
    return "start_idempotent"


SR_PR_FAULTS = ("skip-404", "skip-pause-save", "skip-resume-clear")
SR_PR_ITEMS = [
    ("pause_missing", ("pause", False, False, False)),
    ("pause_active", ("pause", True, False, False)),
    ("resume_missing", ("resume", False, True, True)),
    ("resume_paused", ("resume", True, True, False)),
    ("resume_source_only", ("resume", True, False, True)),
    ("resume_both", ("resume", True, True, True)),
]

matrix(SEAT_ROUTES_TS, "m139_sr_pause_resume_lifecycle", (
    "async function pauseSeatUnlocked(deps: HelperServerDeps, seatId: string): Promise<SeatView> {",
    'rec.pausedSource = "local";',
    "await deps.supervisor.stop(seatId);",
    "async function resumeSeatUnlocked(deps: HelperServerDeps, seatId: string): Promise<SeatView> {",
    "if (rec.pausedAt || rec.pausedSource) {",
    "rec.pausedAt = null;",
    "rec.pausedSource = null;",
), observable_rows(computed_rows(SR_PR_ITEMS, _sr_pause_resume_model), _sr_pause_resume_model, SR_PR_FAULTS),
    _sr_pause_resume_model, SR_PR_FAULTS, gap=600)


def _ccv_advanced_text_model(state, fault):
    is_str, has_ctrl, over_max, trail_high_sur = state
    if not is_str and fault != "allow-non-str":
        return "empty"
    if has_ctrl and fault != "allow-ctrl":
        return "replaced"
    if over_max and fault != "skip-truncate":
        return "sliced_no_lone_sur" if not trail_high_sur or fault != "keep-lone-sur" else "sliced_lone_sur"
    if over_max and trail_high_sur and fault == "keep-lone-sur":
        return "sliced_lone_sur"
    return "ok"


CCV_AT_FAULTS = ("allow-non-str", "allow-ctrl", "skip-truncate", "keep-lone-sur")
CCV_AT_ITEMS = [
    ("non_str", (False, False, False, False)),
    ("ctrl", (True, True, False, False)),
    ("over_max", (True, False, True, False)),
    ("over_max_sur", (True, False, True, True)),
    ("ctrl_over_max", (True, True, True, False)),
    ("ctrl_over_max_sur", (True, True, True, True)),
]

matrix(CONSENT_CARD_VIEW_TS, "m139_ccv_bounded_visible_advanced_text", (
    "function boundedVisibleAdvancedText(value: unknown, maxChars: number): string {",
    'if (typeof value !== "string") return "";',
    'let cleaned = value.replace(CONTROL_CHARS_RE, "�");',
    "if (cleaned.length > maxChars) {",
    'cleaned = cleaned.slice(0, maxChars).replace(/[\\uD800-\\uDBFF]$/u, "");',
), observable_rows(computed_rows(CCV_AT_ITEMS, _ccv_advanced_text_model), _ccv_advanced_text_model, CCV_AT_FAULTS),
    _ccv_advanced_text_model, CCV_AT_FAULTS, gap=300)


def _pair_hash_guards_model(state, fault):
    is_file, non_empty, within_max, exact_size, no_trailing = state
    if (not is_file or not non_empty or not within_max) and fault != "skip-stat-guard":
        return "throw_unsafe"
    if not exact_size and fault != "skip-size-check":
        return "throw_changed"
    if not no_trailing and fault != "skip-trailing-check":
        return "throw_changed"
    return "ok"


PAIR_HG_FAULTS = ("skip-stat-guard", "skip-size-check", "skip-trailing-check")
PAIR_HG_ITEMS = [
    (f"f{int(f)}-n{int(n)}-w{int(w)}-e{int(e)}-t{int(t)}", (f, n, w, e, t))
    for f, n, w, e, t in product((False, True), repeat=5)
    if not (f and n and w and e and t) and (f + n + w >= 2)
]

matrix(PAIRING_INSTALL_TS, "m139_pair_hash_artifact_integrity", (
    "async function hashInstallArtifact(file: string, maxBytes: number): Promise<{ sha256: string; size: number }> {",
    'const noFollow = "O_NOFOLLOW" in constants ? constants.O_NOFOLLOW : 0;',
    'if (!info.isFile() || info.size <= 0 || info.size > maxBytes) throw new Error("install_artifact_unsafe");',
    'if (offset !== info.size) throw new Error("install_artifact_changed");',
    'if (extra.bytesRead !== 0) throw new Error("install_artifact_changed");',
), observable_rows(computed_rows(PAIR_HG_ITEMS, _pair_hash_guards_model), _pair_hash_guards_model, PAIR_HG_FAULTS),
    _pair_hash_guards_model, PAIR_HG_FAULTS, gap=800)


def run_checks(*, mutate: bool = False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
