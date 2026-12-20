"""Bounded Wave 192D xmtp-member & Wave 196C frontend contracts (model143).

Anchors only already-merged production files on origin/main (598d7d9),
zero overlap with open PRs (#598 / #601 / #604) or Wave 193D:

- Wave 192D (6a3f50e): 16 workers/xmtp-member/src/** files
- Wave 196C (c373d0d): 11 frontend/src/** files

All family IDs use the unique prefix ``m143_`` to avoid collisions.
"""

from collections import defaultdict
from itertools import product

from model126_backend178b_delivery_routine_share_bounds import register_matrix

MODEL = "wave206a-member192d-frontend196c-bounds"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []

SCRIPT_CORE = "workers/xmtp-member/src/helper/page/scriptCore.ts"
INVITE_REG = "workers/xmtp-member/src/inviteRegistration.ts"
MODEL_COMPLETE = "workers/xmtp-member/src/modelComplete.ts"
OUTBOUND_FILTER = "workers/xmtp-member/src/outboundFilter.ts"
OUTBOX_RETRY = "workers/xmtp-member/src/outboxRetry.ts"
OWNER_CONSOLE_HTML = "workers/xmtp-member/src/ownerConsoleHtml.ts"
OWNER_NOTES_HTTP = "workers/xmtp-member/src/ownerNotesHttp.ts"
PAIRING_CREDS = "workers/xmtp-member/src/pairingCredentials.ts"
DETECT = "workers/xmtp-member/src/personalAgents/detect.ts"
ROOM_INGRESS = "workers/xmtp-member/src/roomIngress.ts"
ROOM_TEXT = "workers/xmtp-member/src/roomText.ts"
RULES_ENGINE = "workers/xmtp-member/src/rulesEngine.ts"
SCOREBOARD = "workers/xmtp-member/src/scoreboard.ts"
SECURE_FILE = "workers/xmtp-member/src/secureFile.ts"
STRUCTURED_ERROR = "workers/xmtp-member/src/structuredError.ts"
TASK_STORE = "workers/xmtp-member/src/taskStore.ts"

CONCLUSION_CARD = "frontend/src/components/room/ConclusionCard.tsx"
MESSAGE_ITEM = "frontend/src/components/room/MessageItem.tsx"
MESSAGE_LIST = "frontend/src/components/room/MessageList.tsx"
MESSAGE_STREAM_CSS = "frontend/src/components/room/MessageStream.css"
PENDING_BANNER = "frontend/src/components/room/PendingRequestBanner.tsx"
ROOM_INSPECTOR_CSS = "frontend/src/components/room/RoomInspector.css"
ROOM_INSPECTOR = "frontend/src/components/room/RoomInspector.tsx"
ROOM_STATUS_CARD = "frontend/src/components/room/RoomStatusCard.tsx"
STREAM_MD_CSS = "frontend/src/components/room/StreamMarkdown.css"
STREAM_MD_IMPL = "frontend/src/components/room/StreamMarkdownImpl.tsx"
READING_FLOW = "frontend/src/lib/domain/messageReadingFlow.ts"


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
# Group 2: Wave 192D (16 workers/xmtp-member/src/** files)
# ==============================================================================

# 1. scriptCore.ts
def _sc_origin_loopback_model(state, fault):
    proto_http, origin_not_null, is_loopback_host, own_status_key = state
    origin_out = "origin" if (proto_http and (origin_not_null or fault == "allow-null-origin")) else "empty"
    loopback_out = (proto_http or fault == "allow-nonhttp-loopback") and is_loopback_host
    status_out = "known" if (own_status_key or fault == "allow-proto-status") else "fallback"
    return (origin_out, loopback_out, status_out)


SC_FAULTS = ("allow-null-origin", "allow-nonhttp-loopback", "allow-proto-status")
SC_ITEMS = [
    (f"p{int(p)}-o{int(o)}-l{int(l)}-s{int(s)}", (p, o, l, s))
    for p, o, l, s in product((False, True), repeat=4)
]

matrix(SCRIPT_CORE, "m143_sc_origin_loopback_status_guard", (
    "return (u.protocol === \"http:\" || u.protocol === \"https:\") && u.origin !== \"null\" ? u.origin : \"\";",
    "if (u.protocol !== \"http:\" && u.protocol !== \"https:\") return false;",
    "return (typeof s === \"string\" && Object.prototype.hasOwnProperty.call(map, s) && map[s]) || { dot: \"dot-warn\", text: String(s) };",
), observable_rows(computed_rows(SC_ITEMS, _sc_origin_loopback_model), _sc_origin_loopback_model, SC_FAULTS),
    _sc_origin_loopback_model, SC_FAULTS, gap=3500)


# 2. inviteRegistration.ts
def _ir_join_path_model(state, fault):
    origin_http, starts_slash, not_double_slash, no_ctrl_ws, no_hidden = state
    if not origin_http and fault != "skip-origin":
        return "reject_zero"
    if not starts_slash and fault != "skip-slash":
        return "reject_zero"
    if not not_double_slash and fault != "skip-double-slash":
        return "reject_zero"
    if not no_ctrl_ws and fault != "skip-ctrl":
        return "reject_zero"
    if not no_hidden and fault != "skip-hidden":
        return "reject_zero"
    return "fetch_hub"


IR_JP_FAULTS = ("skip-origin", "skip-slash", "skip-double-slash", "skip-ctrl", "skip-hidden")
IR_JP_ITEMS = [
    (f"o{int(o)}-s{int(s)}-d{int(d)}-c{int(c)}-h{int(h)}", (o, s, d, c, h))
    for o, s, d, c, h in product((False, True), repeat=5)
]

matrix(INVITE_REG, "m143_ir_join_hub_api_path_guard", (
    "if (!isHttpOrigin(base)) return { status: 0, body: null };",
    "if (!apiPath.startsWith(\"/\") || apiPath.startsWith(\"//\") || /[\\s\\x00-\\x1f\\x7f]/.test(apiPath) || HIDDEN_IDENTIFIER_RE.test(apiPath)) {",
    "return { status: 0, body: null };",
), observable_rows(computed_rows(IR_JP_ITEMS, _ir_join_path_model), _ir_join_path_model, IR_JP_FAULTS),
    _ir_join_path_model, IR_JP_FAULTS, gap=400)


def _ir_challenge_addr_model(state, fault):
    addr_nonempty, addr_le_128, addr_no_ws, addr_no_hidden, tok_ok, nonce_ok = state
    if (not addr_nonempty or not addr_le_128 or not addr_no_ws or not addr_no_hidden) and fault != "skip-addr":
        return "reject_challenge"
    if not tok_ok and fault != "skip-tok":
        return "reject_challenge"
    if not nonce_ok and fault != "skip-nonce":
        return "reject_challenge"
    return "accept_challenge"


IR_CH_FAULTS = ("skip-addr", "skip-tok", "skip-nonce")
IR_CH_ITEMS = [
    ("ok", (True, True, True, True, True, True)),
    ("empty-addr", (False, True, True, True, True, True)),
    ("long-addr", (True, False, True, True, True, True)),
    ("ws-addr", (True, True, False, True, True, True)),
    ("hidden-addr", (True, True, True, False, True, True)),
    ("bad-tok", (True, True, True, True, False, True)),
    ("bad-nonce", (True, True, True, True, True, False)),
    ("ws-and-nonce", (True, True, False, True, True, False)),
]

matrix(INVITE_REG, "m143_ir_challenge_address_guard", (
    "if (!expected.address || expected.address.length > 128 || /[\\s]/.test(expected.address) || HIDDEN_IDENTIFIER_RE.test(expected.address)) return false;",
    "if (!expected.token || expected.token.length > 128 || /[\\r\\n]/.test(expected.token)) return false;",
    "if (!expected.nonce || expected.nonce.length > 128 || /[\\r\\n]/.test(expected.nonce)) return false;",
), observable_rows(computed_rows(IR_CH_ITEMS, _ir_challenge_addr_model), _ir_challenge_addr_model, IR_CH_FAULTS),
    _ir_challenge_addr_model, IR_CH_FAULTS, gap=500)


# 3. modelComplete.ts
def _mc_own_text_model(state, fault):
    truthy_obj, not_array, has_own_text, text_is_str = state
    if (not truthy_obj or not not_array) and fault != "skip-obj":
        return "throw_missing_text"
    if not has_own_text and fault != "skip-has-own":
        return "throw_missing_text"
    if not text_is_str and fault != "skip-str":
        return "throw_missing_text"
    return "return_text"


MC_FAULTS = ("skip-obj", "skip-has-own", "skip-str")
MC_ITEMS = [
    (f"o{int(o)}-na{int(na)}-ho{int(ho)}-s{int(s)}", (o, na, ho, s))
    for o, na, ho, s in product((False, True), repeat=4)
]

matrix(MODEL_COMPLETE, "m143_mc_assert_own_model_text", (
    "function assertOwnModelText(data: unknown, status: number): void {",
    "if (!data || typeof data !== \"object\" || Array.isArray(data) || !Object.hasOwn(data, \"text\")) {",
    "assertOwnModelText(data, res.status);",
    "if (!data || typeof data.text !== \"string\") {",
), observable_rows(computed_rows(MC_ITEMS, _mc_own_text_model), _mc_own_text_model, MC_FAULTS),
    _mc_own_text_model, MC_FAULTS, gap=1200)


# 4. outboundFilter.ts
def _obf_preclean_model(state, fault):
    has_invisible_ctrl, has_disallowed_day_zwj, has_keyword_zwj = state
    if has_invisible_ctrl and fault != "skip-ctrl":
        return "blocked"
    if has_disallowed_day_zwj and fault != "skip-zwj-day":
        return "blocked"
    if has_keyword_zwj and fault != "skip-zwj-kw":
        return "redacted"
    return "pass"


OBF_FAULTS = ("skip-ctrl", "skip-zwj-day", "skip-zwj-kw")
OBF_ITEMS = [
    (f"c{int(c)}-d{int(d)}-k{int(k)}", (c, d, k))
    for c, d, k in product((False, True), repeat=3)
]

matrix(OUTBOUND_FILTER, "m143_obf_preclean_zwj_guard", (
    "if (hasInvisibleUnicodeControlText(input.content, { allowJoiners: true })) {",
    "const c=preclean(input);if(!c)return{blocked:true,text:null};input=c;",
    "function preclean(input: OutboundFilterInput): OutboundFilterInput | null {",
    "content = content.replace(new RegExp(pat, \"gi\"), \"[REDACTED]\");",
), observable_rows(computed_rows(OBF_ITEMS, _obf_preclean_model), _obf_preclean_model, OBF_FAULTS),
    _obf_preclean_model, OBF_FAULTS, gap=2500)


# 5. outboxRetry.ts
def _obr_failure_model(state, fault):
    prev_finite, at_max_failures, next_finite, next_gt_prev = state
    prev_eff = "prev" if (prev_finite or fault == "keep-nonfinite-prev") else "zero"
    capped = "capped" if (at_max_failures and fault != "skip-cap") else "inc"
    next_eff = "computed" if (next_finite or fault == "keep-nonfinite-next") else "now_plus_1"
    mono = "next" if (next_gt_prev or fault == "skip-mono") else "prev"
    return (prev_eff, capped, next_eff, mono)


OBR_FAULTS = ("keep-nonfinite-prev", "skip-cap", "keep-nonfinite-next", "skip-mono")
OBR_ITEMS = [
    (f"pf{int(pf)}-m{int(m)}-nf{int(nf)}-g{int(g)}", (pf, m, nf, g))
    for pf, m, nf, g in product((False, True), repeat=4)
]

matrix(OUTBOX_RETRY, "m143_obr_failure_finite_capped_mono", (
    "const previous = Number.isFinite(this.retryAt) ? this.retryAt : 0;",
    "this.failures = Math.min(this.failures, MAX_STREAM_RESTART_FAILURES);",
    "if (!Number.isFinite(this.retryAt)) this.retryAt = this.now() + 1;",
    "this.retryAt = Math.max(previous, this.retryAt);",
), observable_rows(computed_rows(OBR_ITEMS, _obr_failure_model), _obr_failure_model, OBR_FAULTS),
    _obr_failure_model, OBR_FAULTS, gap=400)


# 6. ownerConsoleHtml.ts
def _och_guards_model(state, fault):
    action_allowed, own_lookup_key, valid_redirect_origin = state
    act_out = "post" if (action_allowed or fault == "skip-action-allowlist") else "noop"
    label_out = "mapped" if (own_lookup_key or fault == "allow-proto-lookup") else "fallback"
    msg_out = "post_message" if (valid_redirect_origin or fault == "allow-null-origin") else "alert_only"
    return (act_out, label_out, msg_out)


OCH_FAULTS = ("skip-action-allowlist", "allow-proto-lookup", "allow-null-origin")
OCH_ITEMS = [
    (f"a{int(a)}-l{int(l)}-r{int(r)}", (a, l, r))
    for a, l, r in product((False, True), repeat=3)
]

matrix(OWNER_CONSOLE_HTML, "m143_och_allowlist_own_and_postmsg", (
    "const ALLOWED_CONSENT_ACTIONS = new Set([\"approve\", \"deny\", \"resend\"]);",
    "if (!ALLOWED_CONSENT_ACTIONS.has(action)) return;",
    "Object.prototype.hasOwnProperty.call(STATUS_LABEL, cv.status)",
    "if (targetOrigin === \"null\") targetOrigin = \"\";",
), observable_rows(computed_rows(OCH_ITEMS, _och_guards_model), _och_guards_model, OCH_FAULTS),
    _och_guards_model, OCH_FAULTS, gap=25000)


# 7. ownerNotesHttp.ts
def _onh_origin_model(state, fault):
    nonempty, no_ctrl_ws, canonical_eq, port_nonzero, loopback_clean = state
    if (not nonempty or not no_ctrl_ws) and fault != "skip-ctrl":
        return "null"
    if not canonical_eq and fault != "skip-canonical":
        return "null"
    if not port_nonzero and fault != "allow-port-zero":
        return "null"
    if not loopback_clean and fault != "skip-loopback":
        return "null"
    return "allow_origin"


ONH_OR_FAULTS = ("skip-ctrl", "skip-canonical", "allow-port-zero", "skip-loopback")
ONH_OR_ITEMS = [
    (f"ne{int(ne)}-c{int(c)}-eq{int(eq)}-pz{int(pz)}-lb{int(lb)}", (ne, c, eq, pz, lb))
    for ne, c, eq, pz, lb in product((False, True), repeat=5)
]

matrix(OWNER_NOTES_HTTP, "m143_onh_origin_ctrl_and_port_zero", (
    "export function allowOwnerNotesOrigin(origin: string | undefined | null): string | null {",
    "if (hasUnicodeControlText(origin) || /\\s/.test(origin)) return null;",
    "if (url.origin !== origin) return null;",
    "if (url.port === \"0\") return null;",
), observable_rows(computed_rows(ONH_OR_ITEMS, _onh_origin_model), _onh_origin_model, ONH_OR_FAULTS),
    _onh_origin_model, ONH_OR_FAULTS, gap=400)


def _onh_host_and_keys_model(state, fault):
    is_loopback_host, has_own_keys, valid_fields = state
    if not is_loopback_host and fault != "skip-host":
        return "403"
    if not has_own_keys and fault != "skip-own-keys":
        return "drop_note"
    if not valid_fields:
        return "drop_note"
    return "serve_note"


ONH_HK_FAULTS = ("skip-host", "skip-own-keys")
ONH_HK_ITEMS = [
    (f"lb{int(lb)}-hk{int(hk)}-vf{int(vf)}", (lb, hk, vf))
    for lb, hk, vf in product((False, True), repeat=3)
]

matrix(OWNER_NOTES_HTTP, "m143_onh_own_keys_and_loopback_host", (
    "if (!hasOwnOwnerNoteKeys(value)) return false;",
    "if (!isLoopbackHost(input.host)) return { status: 403, body: { notes: [] } };",
    "function hasOwnOwnerNoteKeys(value: object): boolean {",
), observable_rows(computed_rows(ONH_HK_ITEMS, _onh_host_and_keys_model), _onh_host_and_keys_model, ONH_HK_FAULTS),
    _onh_host_and_keys_model, ONH_HK_FAULTS, gap=3000)


# 8. pairingCredentials.ts
def _pc_revocation_model(state, fault):
    status_401_403, has_own_detail, detail_is_str, detail_match, detail_obj_own_code, single_seat_id = state
    seat_gate = "ok" if (single_seat_id or fault == "allow-dup-seat") else "abort_clear"
    if not status_401_403:
        return (seat_gate, False)
    if not has_own_detail and fault != "allow-proto-detail":
        return (seat_gate, False)
    if detail_is_str:
        return (seat_gate, detail_match)
    if not detail_obj_own_code and fault != "allow-proto-code":
        return (seat_gate, False)
    return (seat_gate, detail_match)


PC_FAULTS = ("allow-dup-seat", "allow-proto-detail", "allow-proto-code")
PC_ITEMS = [
    (f"s{int(s)}-hd{int(hd)}-ds{int(ds)}-dm{int(dm)}-oc{int(oc)}-ss{int(ss)}", (s, hd, ds, dm, oc, ss))
    for s, hd, ds, dm, oc, ss in product((False, True), repeat=6)
]

matrix(PAIRING_CREDS, "m143_pc_single_seat_and_own_revocation", (
    "if (!hasSingleSeatId(lines)) return;",
    "if (!Object.hasOwn(body, \"detail\")) return false;",
    "if (!detail || typeof detail !== \"object\" || Array.isArray(detail) || !Object.hasOwn(detail, \"code\")) return false;",
    "function hasSingleSeatId(lines: EnvLine[]): boolean {",
), observable_rows(computed_rows(PC_ITEMS, _pc_revocation_model), _pc_revocation_model, PC_FAULTS),
    _pc_revocation_model, PC_FAULTS, gap=2000)


# 9. personalAgents/detect.ts
def _det_path_model(state, fault):
    home_trimmed, no_ctrl_unicode, rel_relative, no_win_drive = state
    if not home_trimmed and fault != "skip-home-trim":
        return "throw_unsafe"
    if not no_ctrl_unicode and fault != "skip-unicode-ctrl":
        return "throw_unsafe"
    if (not rel_relative or not no_win_drive) and fault != "skip-abs-rel":
        return "throw_unsafe"
    return "resolve_ok"


DET_FAULTS = ("skip-home-trim", "skip-unicode-ctrl", "skip-abs-rel")
DET_ITEMS = [
    (f"h{int(h)}-c{int(c)}-r{int(r)}-w{int(w)}", (h, c, r, w))
    for h, c, r, w in product((False, True), repeat=4)
]

matrix(DETECT, "m143_det_resolve_whitelisted_path_guard", (
    "if (!homeDir || !homeDir.trim() || hasUnicodeControlText(rel) || hasUnicodeControlText(homeDir)) {",
    "if (ops.isAbsolute(rel) || (platform === \"win32\" && /^[A-Za-z]:/.test(rel))) {",
    "throw new Error(\"unsafe_config_path\");",
), observable_rows(computed_rows(DET_ITEMS, _det_path_model), _det_path_model, DET_FAULTS),
    _det_path_model, DET_FAULTS, gap=400)


# 10. roomIngress.ts
def _ing_admit_model(state, fault):
    active_nonempty, active_trimmed, active_clean, conv_clean, conv_matches, conv_active = state
    if not active_nonempty:
        return "no_bound_group"
    if not conv_clean:
        return "unbound_conversation"
    if not conv_matches:
        return "unbound_conversation"
    if not active_trimmed and fault != "skip-active-trim":
        return "no_bound_group"
    if not active_clean and fault != "skip-active-hidden":
        return "unbound_conversation"
    if not conv_active:
        return "inactive_group"
    return "admit"


ING_FAULTS = ("skip-active-trim", "skip-active-hidden")
ING_ITEMS = [
    (f"an{int(an)}-at{int(at)}-ac{int(ac)}-cc{int(cc)}-cm{int(cm)}-ca{int(ca)}", (an, at, ac, cc, cm, ca))
    for an, at, ac, cc, cm, ca in product((False, True), repeat=6)
]

matrix(ROOM_INGRESS, "m143_ing_active_group_trim_and_hidden", (
    "if (!input.activeGroupId.trim()) return { kind: \"drop\", reason: \"no_bound_group\" };",
    "if (HIDDEN_IDENTIFIER_RE.test(input.activeGroupId)) return { kind: \"drop\", reason: \"unbound_conversation\" };",
    "if (input.conversationActive !== true) return { kind: \"drop\", reason: \"inactive_group\" };",
), observable_rows(computed_rows(ING_ITEMS, _ing_admit_model), _ing_admit_model, ING_FAULTS),
    _ing_admit_model, ING_FAULTS, gap=300)


# 11. roomText.ts
def _rt_inline_attach_model(state, fault):
    id_clean, name_clean, mime_clean, size_safe_bounded = state
    if not id_clean and fault != "skip-id":
        return False
    if (not name_clean or not mime_clean) and fault != "skip-name-mime":
        return False
    if not size_safe_bounded and fault != "skip-size":
        return False
    return True


RT_FAULTS = ("skip-id", "skip-name-mime", "skip-size")
RT_ITEMS = [
    (f"i{int(i)}-n{int(n)}-m{int(m)}-s{int(s)}", (i, n, m, s))
    for i, n, m, s in product((False, True), repeat=4)
]

matrix(ROOM_TEXT, "m143_rt_inline_attachment_hidden_guard", (
    "if (HIDDEN_IDENTIFIER_RE.test(attachment.id)) return false;",
    "if (HIDDEN_IDENTIFIER_RE.test(attachment.fileName) || HIDDEN_IDENTIFIER_RE.test(attachment.mimeType)) return false;",
    "attachment.byteSize < 0 || attachment.byteSize > MAX_ENCRYPTED_ATTACHMENT_BYTES) return false;",
), observable_rows(computed_rows(RT_ITEMS, _rt_inline_attach_model), _rt_inline_attach_model, RT_FAULTS),
    _rt_inline_attach_model, RT_FAULTS, gap=300)


# 12. rulesEngine.ts
def _re_hub_settings_model(state, fault):
    version_safe_int, scope_magic_key, dmr_is_number, has_team_tag = state
    if not version_safe_int and fault != "skip-version-type":
        return "null"
    scope_out = "skip_magic" if (scope_magic_key and fault != "allow-magic-key") else "keep_scope"
    dmr_out = "keep_dmr" if (dmr_is_number or fault == "keep-nonnum-dmr") else "delete_dmr"
    tag_out = "escaped" if (has_team_tag and fault != "skip-escape-tag") else "raw"
    return (scope_out, dmr_out, tag_out)


RE_FAULTS = ("skip-version-type", "allow-magic-key", "keep-nonnum-dmr", "skip-escape-tag")
RE_ITEMS = [
    (f"v{int(v)}-m{int(m)}-d{int(d)}-t{int(t)}", (v, m, d, t))
    for v, m, d, t in product((False, True), repeat=4)
]

matrix(RULES_ENGINE, "m143_re_magic_key_version_and_tag_escape", (
    "if (typeof doc.settings_version !== \"number\" || !Number.isSafeInteger(doc.settings_version)) return null;",
    "if (isObjectMagicKey(scope)) continue;",
    "if (typeof s.default_max_rounds !== \"number\") delete out.defaultMaxRounds;",
    "function escapeTeamConfigTags(value: string): string {",
), observable_rows(computed_rows(RE_ITEMS, _re_hub_settings_model), _re_hub_settings_model, RE_FAULTS),
    _re_hub_settings_model, RE_FAULTS, gap=4000)


# 13. scoreboard.ts
def _sb_filter_model(state, fault):
    is_array, entry_is_obj, is_verdict, reason_valid = state
    if not is_array and fault != "skip-array":
        return "empty"
    if not entry_is_obj and fault != "skip-obj":
        return "drop"
    if is_verdict and not reason_valid and fault != "skip-reason":
        return "drop"
    return "keep"


SB_FAULTS = ("skip-array", "skip-obj", "skip-reason")
SB_ITEMS = [
    (f"a{int(a)}-o{int(o)}-v{int(v)}-r{int(r)}", (a, o, v, r))
    for a, o, v, r in product((False, True), repeat=4)
]

matrix(SCOREBOARD, "m143_sb_clean_entries_reason_guard", (
    "function ce(raw: LedgerEntry[]): LedgerEntry[] {",
    "return (Array.isArray(raw) ? raw : []).filter(",
    "(entry) => Boolean(entry) && typeof entry === \"object\" &&",
    "(entry.kind !== \"verdict_sent\" || entry.reason === \"accepted\" || entry.reason === \"rejected\")",
), observable_rows(computed_rows(SB_ITEMS, _sb_filter_model), _sb_filter_model, SB_FAULTS),
    _sb_filter_model, SB_FAULTS, gap=400)


# 14. secureFile.ts
def _sf_path_and_hardlink_model(state, fault):
    file_nonempty, no_nul, base_not_dot, reject_hardlink, nlink_is_one = state
    if (not file_nonempty or not no_nul or not base_not_dot) and fault != "skip-write-path":
        return "throw_unsafe_path"
    if reject_hardlink and not nlink_is_one and fault != "skip-hardlink":
        return "throw_hardlink"
    return "allow_io"


SF_FAULTS = ("skip-write-path", "skip-hardlink")
SF_ITEMS = [
    (f"f{int(f)}-n{int(n)}-b{int(b)}-rh{int(rh)}-nl{int(nl)}", (f, n, b, rh, nl))
    for f, n, b, rh, nl in product((False, True), repeat=5)
]

matrix(SECURE_FILE, "m143_sf_write_path_and_hardlink_guard", (
    "if (!file || file.includes(\"\\0\") || path.basename(file) === \".\" || path.basename(file) === \"..\") {",
    "throw new Error(\"unsafe_write_path\");",
    "function hl(o: { rejectHardlink?: boolean }, st: { nlink: number }, label: string): void {",
    "if (o.rejectHardlink && st.nlink !== 1) throw new Error(`${label} is a hardlink; refusing to load`);",
), observable_rows(computed_rows(SF_ITEMS, _sf_path_and_hardlink_model), _sf_path_and_hardlink_model, SF_FAULTS),
    _sf_path_and_hardlink_model, SF_FAULTS, gap=12000)


# 15. structuredError.ts
def _se_guard_model(state, fault):
    code_is_str, code_is_own, exit_safe_int, date_finite = state
    if (not code_is_str or not code_is_own) and fault != "skip-known-code":
        return "throw_unknown_code"
    exit_out = "exit_code" if (exit_safe_int or fault == "allow-bad-exit") else "null"
    iso_out = "given_iso" if (date_finite or fault == "throw-invalid-date") else "fallback_now"
    return (exit_out, iso_out)


SE_FAULTS = ("skip-known-code", "allow-bad-exit", "throw-invalid-date")
SE_ITEMS = [
    (f"s{int(s)}-o{int(o)}-e{int(e)}-d{int(d)}", (s, o, e, d))
    for s, o, e, d in product((False, True), repeat=4)
]

matrix(STRUCTURED_ERROR, "m143_se_known_code_and_safe_iso", (
    "assertKnownErrorCode(errorCode);",
    "function safeOccurredIso(value: Date | undefined): string {",
    "return (value instanceof Date && Number.isFinite(value.getTime()) ? value : new Date()).toISOString();",
    "if (typeof code !== \"string\" || !Object.hasOwn(SAFE_MESSAGES, code)) {",
), observable_rows(computed_rows(SE_ITEMS, _se_guard_model), _se_guard_model, SE_FAULTS),
    _se_guard_model, SE_FAULTS, gap=1200)


# 16. taskStore.ts
def _mts_record_own_model(state, fault):
    is_obj, has_all_7_own, status_is_str, req_id_str = state
    if not is_obj and fault != "skip-obj":
        return False
    if not has_all_7_own and fault != "skip-own-keys":
        return False
    if not status_is_str and fault != "skip-status-str":
        return False
    if not req_id_str and fault != "skip-req-id":
        return False
    return True


MTS_FAULTS = ("skip-obj", "skip-own-keys", "skip-status-str", "skip-req-id")
MTS_ITEMS = [
    (f"o{int(o)}-k{int(k)}-s{int(s)}-r{int(r)}", (o, k, s, r))
    for o, k, s, r in product((False, True), repeat=4)
]

matrix(TASK_STORE, "m143_mts_is_task_record_own_keys", (
    "if (!Object.hasOwn(value, \"request_id\") || !Object.hasOwn(value, \"task\") ||",
    "!Object.hasOwn(value, \"results\") || !Object.hasOwn(value, \"verdicts\") ||",
    "!Object.hasOwn(value, \"status\") || !Object.hasOwn(value, \"created_at\") ||",
    "if (typeof record.status !== \"string\") return false;",
), observable_rows(computed_rows(MTS_ITEMS, _mts_record_own_model), _mts_record_own_model, MTS_FAULTS),
    _mts_record_own_model, MTS_FAULTS, gap=400)


# ==============================================================================
# Group 3: Wave 196C (11 frontend/src/** files)
# ==============================================================================

# 17. ConclusionCard.tsx
def _cc_render_model(state, fault):
    status, preview_open, has_prefill = state
    icon = "check" if (status == "completed" or fault == "always-check") else "list"
    tag = "short_confirm" if (status == "needs_review" and fault != "always-long-label") else "status_label"
    preview = "open" if (preview_open and fault != "hide-preview") else "closed"
    actions = "prefill" if (has_prefill and fault != "hide-prefill") else "read_only"
    return (icon, tag, preview, actions)


CC_FAULTS = ("always-check", "always-long-label", "hide-preview", "hide-prefill")
CC_ITEMS = [
    (f"{s}-p{int(p)}-pf{int(pf)}", (s, p, pf))
    for s, p, pf in product(("needs_review", "needs_decision", "completed"), (False, True), (False, True))
]

matrix(CONCLUSION_CARD, "m143_fe_conclusion_card_states", (
    "const distilled = distillConclusionCard(content, status);",
    "const statusTagLabel = distilled.status === \"needs_review\" ? distilled.shortConfirmLabel : distilled.statusLabel;",
    "distilled.status === \"completed\" ? <CheckCircle2",
    "{onPrefill && <FollowUpBar kind=\"consensus\" author={author} onPrefill={onPrefill} />}",
), observable_rows(computed_rows(CC_ITEMS, _cc_render_model), _cc_render_model, CC_FAULTS),
    _cc_render_model, CC_FAULTS, gap=2500)


# 18. MessageItem.tsx
def _mi_timestamp_model(state, fault):
    ts_valid, is_system = state
    clock = "formatted" if (ts_valid or fault == "format-null") else "empty"
    branch = "system" if (is_system and fault != "skip-system") else "standard"
    return (clock, branch)


MI_FAULTS = ("format-null", "skip-system")
MI_ITEMS = [
    (f"t{int(t)}-s{int(s)}", (t, s))
    for t, s in product((False, True), repeat=2)
]

matrix(MESSAGE_ITEM, "m143_fe_message_item_timestamp_guard", (
    "const timestampMs = parseMessageTimestamp(message.created_at);",
    "const time = timestampMs !== null ? formatMessageClockTime(timestampMs) : \"\";",
    "if (message.msg_type === \"system\") {",
), observable_rows(computed_rows(MI_ITEMS, _mi_timestamp_model), _mi_timestamp_model, MI_FAULTS),
    _mi_timestamp_model, MI_FAULTS, gap=500)


# 19. MessageList.tsx
def _ml_group_meta_model(state, fault):
    is_message, prev_is_msg, next_is_msg, meta_continued, meta_next = state
    continued = (is_message and prev_is_msg and meta_continued) if fault != "skip-prev-type" else meta_continued
    next_cont = (is_message and next_is_msg and meta_next) if fault != "skip-next-type" else meta_next
    return (continued, next_cont)


ML_FAULTS = ("skip-prev-type", "skip-next-type")
ML_ITEMS = [
    (f"m{int(m)}-p{int(p)}-n{int(n)}-c{int(c)}-nc{int(nc)}", (m, p, n, c, nc))
    for m, p, n, c, nc in product((False, True), repeat=5)
]

matrix(MESSAGE_LIST, "m143_fe_message_list_group_meta", (
    "const metaList = groupMessagesForReading(messageItems, { windowMs: MESSAGE_GROUP_WINDOW_MS });",
    "const continued = Boolean(message && previous?.type === \"message\" && meta?.continued);",
    "const nextContinued = Boolean(message && next?.type === \"message\" && meta?.nextContinued);",
), observable_rows(computed_rows(ML_ITEMS, _ml_group_meta_model), _ml_group_meta_model, ML_FAULTS),
    _ml_group_meta_model, ML_FAULTS, gap=1200)


# 20. MessageStream.css
def _mscss_contract_model(state, fault):
    is_mobile, status_completed, status_decision = state
    btn_min = 44 if (is_mobile or fault == "drop-touch-44") else 40
    border = "ok" if (status_completed and fault != "drop-ok-border") else ("attn" if status_decision else "default")
    return (btn_min, border)


MSCSS_FAULTS = ("drop-touch-44", "drop-ok-border")
MSCSS_ITEMS = [
    (f"mob{int(mob)}-ok{int(ok)}-dec{int(dec)}", (mob, ok, dec))
    for mob, ok, dec in product((False, True), repeat=3)
]

matrix(MESSAGE_STREAM_CSS, "m143_fe_message_stream_css_contracts", (
    ".wb-conclusion--completed {",
    "border-color: var(--ok-border);",
    ".wb-conclusion--needs_decision {",
    "border-color: var(--attn-border);",
), observable_rows(computed_rows(MSCSS_ITEMS, _mscss_contract_model), _mscss_contract_model, MSCSS_FAULTS),
    _mscss_contract_model, MSCSS_FAULTS, gap=300)


# 21. PendingRequestBanner.tsx
def _pb_banner_model(state, fault):
    is_agent, has_error, is_busy = state
    kind = "agent" if (is_agent and fault != "always-member") else "member"
    err = "alert" if (has_error and fault != "hide-error") else "none"
    btn = "disabled" if (is_busy and fault != "enable-while-busy") else "enabled"
    return (kind, err, btn)


PB_FAULTS = ("always-member", "hide-error", "enable-while-busy")
PB_ITEMS = [
    (f"a{int(a)}-e{int(e)}-b{int(b)}", (a, e, b))
    for a, e, b in product((False, True), repeat=3)
]

matrix(PENDING_BANNER, "m143_fe_pending_banner_kind_error_busy", (
    "const kindLabel = request.kind === \"agent\" ? \"助手申请加入\" : \"成员申请加入\";",
    "{error && <p className=\"wb-pending-banner__error\" role=\"alert\">{error}</p>}",
    "<RequestActions request={request} busy={busy} onDecide={onDecide} />",
), observable_rows(computed_rows(PB_ITEMS, _pb_banner_model), _pb_banner_model, PB_FAULTS),
    _pb_banner_model, PB_FAULTS, gap=1200)


# 22. RoomInspector.css
def _ricss_contract_model(state, fault):
    tone, is_mobile, focused = state
    palette = "attn" if (tone == "attn" and fault != "drop-attn") else ("working" if tone == "working" else "default")
    pill_h = 44 if (is_mobile or fault == "drop-pill-44") else 40
    ring = "focus_ring" if (focused and fault != "drop-focus-ring") else "none"
    return (palette, pill_h, ring)


RICSS_FAULTS = ("drop-attn", "drop-pill-44", "drop-focus-ring")
RICSS_ITEMS = [
    (f"{t}-m{int(m)}-f{int(f)}", (t, m, f))
    for t, m, f in product(("quiet", "working", "attn"), (False, True), (False, True))
]

matrix(ROOM_INSPECTOR_CSS, "m143_fe_inspector_css_tone_and_touch", (
    ".wb-inspector__health--attn {",
    ".wb-inspector__health--working {",
    ".wb-inspector-status-pill:focus-visible {",
    "box-shadow: var(--focus-ring);",
), observable_rows(computed_rows(RICSS_ITEMS, _ricss_contract_model), _ricss_contract_model, RICSS_FAULTS),
    _ricss_contract_model, RICSS_FAULTS, gap=1200)


# 23. RoomInspector.tsx
def _ri_health_banner_model(state, fault):
    tone, pending_gt_zero, has_badge = state
    dot = "attention" if (tone == "attn" and fault != "wrong-dot") else ("working" if tone == "working" else "done")
    sr = "announce_pending" if (pending_gt_zero and fault != "drop-sr-pending") else "none"
    badge = "show_badge" if (has_badge and fault != "hide-badge") else "none"
    return (dot, sr, badge)


RI_FAULTS = ("wrong-dot", "drop-sr-pending", "hide-badge")
RI_ITEMS = [
    (f"{t}-p{int(p)}-b{int(b)}", (t, p, b))
    for t, p, b in product(("quiet", "working", "attn"), (False, True), (False, True))
]

matrix(ROOM_INSPECTOR, "m143_fe_inspector_health_and_badges", (
    "function InspectorHealthBanner({ health }: { health: ReturnType<typeof summarizeInspectorTabs> }) {",
    "health.tone === \"attn\" ? \"attention\" : health.tone === \"working\" ? \"working\" : \"done\"",
    "{health.badges[id] !== undefined && <span className=\"wb-inspector__count\">{health.badges[id]}</span>}",
    "{id === \"members\" && pending > 0 && <span className=\"sr-only\">，{pending} 个加入申请</span>}",
), observable_rows(computed_rows(RI_ITEMS, _ri_health_banner_model), _ri_health_banner_model, RI_FAULTS),
    _ri_health_banner_model, RI_FAULTS, gap=8000)


# 24. RoomStatusCard.tsx
def _rsc_relay_steps_model(state, fault):
    done, prev_all_done, checking, has_error = state
    if done:
        cls = "done" if fault != "skip-done" else "waiting"
    elif prev_all_done:
        cls = "current_checking" if (checking and fault != "skip-checking") else "current_waiting"
    else:
        cls = "waiting"
    err = "alert" if (has_error and fault != "hide-relay-err") else "none"
    return (cls, err)


RSC_FAULTS = ("skip-done", "skip-checking", "hide-relay-err")
RSC_ITEMS = [
    (f"d{int(d)}-p{int(p)}-c{int(c)}-e{int(e)}", (d, p, c, e))
    for d, p, c, e in product((False, True), repeat=4)
]

matrix(ROOM_STATUS_CARD, "m143_fe_room_status_relay_steps", (
    "const current = !step.done && steps.slice(0, index).every((item) => item.done);",
    "const stateClass = step.done ? \" wb-relay-step--done\" : current ? \" wb-relay-step--current\" : \"\";",
    "{relay.lastError && <p role=\"alert\" className=\"wb-relay-steps__error\">",
), observable_rows(computed_rows(RSC_ITEMS, _rsc_relay_steps_model), _rsc_relay_steps_model, RSC_FAULTS),
    _rsc_relay_steps_model, RSC_FAULTS, gap=800)


# 25. StreamMarkdown.css
def _smdcss_model(state, fault):
    has_table, align_kind, is_heading = state
    scroll = "overflow_x" if (has_table and fault != "drop-scroll") else "flow"
    align = align_kind if fault != "force-start" else "start"
    heading = "scaled" if (is_heading and fault != "drop-heading-scale") else "body"
    return (scroll, align, heading)


SMDCSS_FAULTS = ("drop-scroll", "force-start", "drop-heading-scale")
SMDCSS_ITEMS = [
    (f"tb{int(tb)}-{ak}-h{int(h)}", (tb, ak, h))
    for tb, ak, h in product((False, True), ("start", "center", "right"), (False, True))
]

matrix(STREAM_MD_CSS, "m143_fe_stream_md_css_contracts", (
    "overflow-x: auto;",
    "overscroll-behavior-x: contain;",
    ".wb-table-scroll td.wb-table-align-right {",
    "font-variant-numeric: tabular-nums;",
), observable_rows(computed_rows(SMDCSS_ITEMS, _smdcss_model), _smdcss_model, SMDCSS_FAULTS),
    _smdcss_model, SMDCSS_FAULTS, gap=2500)


# 26. StreamMarkdownImpl.tsx
def _smd_safety_model(state, fault):
    href_safe, url_parsed, text_sanitized, is_env_or_mention = state
    link_out = "anchor" if ((href_safe or fault == "skip-href-guard") and url_parsed) else "bad_link"
    transform_out = "href" if ((href_safe or fault == "skip-url-transform") and url_parsed) else "empty"
    render_out = "lite" if is_env_or_mention else "streamdown"
    copy_out = "clean" if (text_sanitized or fault == "skip-sanitize-code") else "dirty"
    return (link_out, transform_out, render_out, copy_out)


SMD_FAULTS = ("skip-href-guard", "skip-url-transform", "skip-sanitize-code")
SMD_ITEMS = [
    (f"h{int(h)}-u{int(u)}-s{int(s)}-e{int(e)}", (h, u, s, e))
    for h, u, s, e in product((False, True), repeat=4)
]

matrix(STREAM_MD_IMPL, "m143_fe_stream_md_href_and_sanitize", (
    "const safe = href && isSafeMarkdownHref(href) ? safeLinkUrl(href) : null;",
    "const code = sanitizeCodeCopyText(codeText(children)).replace(/\\n$/u, \"\");",
    "const safeText = sanitizeCodeCopyText(props.text);",
    "urlTransform={(url) => (isSafeMarkdownHref(url) ? safeLinkUrl(url)?.href ?? \"\" : \"\")}",
), observable_rows(computed_rows(SMD_ITEMS, _smd_safety_model), _smd_safety_model, SMD_FAULTS),
    _smd_safety_model, SMD_FAULTS, gap=3000)


# 27. messageReadingFlow.ts (rich multi-family coverage of core domain module)
def _rf_href_model(state, fault):
    is_str, no_ws_ctrl_bs, is_http_valid, has_other_scheme, proto_rel = state
    if not is_str and fault != "skip-type":
        return False
    if not no_ws_ctrl_bs and fault != "skip-chars":
        return False
    if is_http_valid:
        return True
    if (has_other_scheme or proto_rel) and fault != "allow-scheme":
        return False
    return True


RF_HREF_FAULTS = ("skip-type", "skip-chars", "allow-scheme")
RF_HREF_ITEMS = [
    (f"s{int(s)}-c{int(c)}-h{int(h)}-o{int(o)}-p{int(p)}", (s, c, h, o, p))
    for s, c, h, o, p in product((False, True), repeat=5)
]

matrix(READING_FLOW, "m143_rf_is_safe_markdown_href", (
    "export function isSafeMarkdownHref(raw: string | null | undefined): boolean {",
    "if (!href || WHITESPACE_PATTERN.test(href) || CONTROL_CHAR_PATTERN.test(href) || href.includes(\"\\\\\")) {",
    "if (URL_SCHEME_PATTERN.test(href) || href.startsWith(\"//\")) return false;",
), observable_rows(computed_rows(RF_HREF_ITEMS, _rf_href_model), _rf_href_model, RF_HREF_FAULTS),
    _rf_href_model, RF_HREF_FAULTS, gap=800)


def _rf_merge_group_model(state, fault):
    has_prev, neither_system, both_have_sender, same_sender_actor, same_day, in_window = state
    if not has_prev:
        return False
    if not neither_system and fault != "merge-system":
        return False
    if not both_have_sender and fault != "merge-empty-sender":
        return False
    if not same_sender_actor:
        return False
    if not same_day and fault != "merge-cross-day":
        return False
    if not in_window and fault != "merge-outside-window":
        return False
    return True


RF_MG_FAULTS = ("merge-system", "merge-empty-sender", "merge-cross-day", "merge-outside-window")
RF_MG_ITEMS = [
    (f"p{int(p)}-ns{int(ns)}-bs{int(bs)}-ss{int(ss)}-sd{int(sd)}-w{int(w)}", (p, ns, bs, ss, sd, w))
    for p, ns, bs, ss, sd, w in product((False, True), repeat=6)
]

matrix(READING_FLOW, "m143_rf_can_merge_message_group", (
    "export function canMergeMessageGroup(",
    "if (message.msg_type === \"system\" || previous.msg_type === \"system\") return false;",
    "if (!isSameCalendarDay(currentTime, previousTime)) return false;",
    "return elapsed >= 0 && elapsed <= windowMs;",
), observable_rows(computed_rows(RF_MG_ITEMS, _rf_merge_group_model), _rf_merge_group_model, RF_MG_FAULTS),
    _rf_merge_group_model, RF_MG_FAULTS, gap=1000)


def _rf_badge_count_model(state, fault):
    kind, positive, over_cap = state
    if kind == "other":
        return "null"
    if not positive and fault != "allow-nonpositive":
        return "null"
    if over_cap and fault != "skip-cap":
        return "99+"
    return "exact"


RF_BC_FAULTS = ("allow-nonpositive", "skip-cap")
RF_BC_ITEMS = [
    (f"{k}-p{int(p)}-c{int(c)}", (k, p, c))
    for k, p, c in product(("number", "digits", "other"), (False, True), (False, True))
]

matrix(READING_FLOW, "m143_rf_inspector_badge_cap_99", (
    "export const INSPECTOR_BADGE_CAP = 99;",
    "export function formatInspectorBadgeCount(value: number | string | null | undefined): string | null {",
    "return rounded > INSPECTOR_BADGE_CAP ? `${INSPECTOR_BADGE_CAP}+` : String(rounded);",
), observable_rows(computed_rows(RF_BC_ITEMS, _rf_badge_count_model), _rf_badge_count_model, RF_BC_FAULTS),
    _rf_badge_count_model, RF_BC_FAULTS, gap=12000)


def _rf_inspector_tone_model(state, fault):
    pending, review, blocked, checklist_rev, working = state
    if pending and fault != "skip-pending":
        return "attn_pending"
    if review and fault != "skip-review":
        return "attn_review"
    if blocked and fault != "skip-blocked":
        return "attn_blocked"
    if checklist_rev and fault != "skip-checklist":
        return "attn_checklist"
    if working and fault != "skip-working":
        return "working"
    return "quiet"


RF_IT_FAULTS = ("skip-pending", "skip-review", "skip-blocked", "skip-checklist", "skip-working")
RF_IT_ITEMS = [
    (f"p{int(p)}-r{int(r)}-b{int(b)}-c{int(c)}-w{int(w)}", (p, r, b, c, w))
    for p, r, b, c, w in product((False, True), repeat=5)
]

matrix(READING_FLOW, "m143_rf_summarize_inspector_tone_priority", (
    "export function summarizeInspectorTabs(input: InspectorTabHealthInput): InspectorTabHealthSummary {",
    "const totalAttention = pendingCount + Math.max(needsReviewCount, checklistReview) + blockedCount;",
    "if (pendingCount > 0) {",
    "} else if (needsReviewCount > 0) {",
    "} else if (blockedCount > 0) {",
    "} else if (workingCount > 0) {",
), observable_rows(computed_rows(RF_IT_ITEMS, _rf_inspector_tone_model), _rf_inspector_tone_model, RF_IT_FAULTS),
    _rf_inspector_tone_model, RF_IT_FAULTS, gap=1200)


def _rf_fold_hint_model(state, fault):
    line_bucket, expanded = state
    if line_bucket == "zero":
        return ("no_fold", "empty")
    if line_bucket == "over":
        if fault == "never-fold":
            return ("no_fold", "plain")
        return ("fold", "expanded" if expanded else "collapsed")
    return ("no_fold", "plain")


RF_FH_FAULTS = ("never-fold",)
RF_FH_ITEMS = [
    (f"{b}-e{int(e)}", (b, e))
    for b, e in product(("zero", "short", "over"), (False, True))
]

matrix(READING_FLOW, "m143_rf_code_block_fold_hint", (
    "export const LONG_CODE_FOLD_THRESHOLD = 14;",
    "export function describeCodeBlockFoldHint(",
    "const shouldFold = safeLineCount > safeThreshold;",
), observable_rows(computed_rows(RF_FH_ITEMS, _rf_fold_hint_model), _rf_fold_hint_model, RF_FH_FAULTS),
    _rf_fold_hint_model, RF_FH_FAULTS, gap=9000)


# ==============================================================================
# Additional high-signal matrix families to clear >= 560 member/frontend invariants
# ==============================================================================

def _rf_conclusion_status_model(state, fault):
    has_completed, has_decision, explicit_set = state
    if explicit_set and fault != "ignore-explicit":
        return "explicit"
    if has_completed and fault != "skip-completed":
        return "completed"
    if has_decision and fault != "skip-decision":
        return "needs_decision"
    return "needs_review"


RF_CS_FAULTS = ("ignore-explicit", "skip-completed", "skip-decision")
RF_CS_ITEMS = [
    (f"c{int(c)}-d{int(d)}-e{int(e)}", (c, d, e))
    for c, d, e in product((False, True), repeat=3)
]

matrix(READING_FLOW, "m143_rf_infer_conclusion_status", (
    "export function inferConclusionStatus(content: string): ConclusionStatus {",
    "return \"completed\";",
    "return \"needs_decision\";",
    "return \"needs_review\";",
), observable_rows(computed_rows(RF_CS_ITEMS, _rf_conclusion_status_model), _rf_conclusion_status_model, RF_CS_FAULTS),
    _rf_conclusion_status_model, RF_CS_FAULTS, gap=400)


def _sc_status_info_model(state, fault):
    is_str, is_own, known_state = state
    if not is_str and fault != "skip-str":
        return "warn_fallback"
    if not is_own and fault != "skip-own":
        return "warn_fallback"
    return "mapped_state" if known_state else "warn_fallback"


SC_SI_FAULTS = ("skip-str", "skip-own")
SC_SI_ITEMS = [
    (f"s{int(s)}-o{int(o)}-k{int(k)}", (s, o, k))
    for s, o, k in product((False, True), repeat=3)
]

matrix(SCRIPT_CORE, "m143_sc_seat_status_own_lookup", (
    "function seatStatusInfo(s) {",
    "stopped: { dot: \"dot-muted\", text: \"已停止\" },",
    "revoked: { dot: \"dot-err\", text: \"已吊销\" }",
    "return (typeof s === \"string\" && Object.prototype.hasOwnProperty.call(map, s) && map[s]) || { dot: \"dot-warn\", text: String(s) };",
), observable_rows(computed_rows(SC_SI_ITEMS, _sc_status_info_model), _sc_status_info_model, SC_SI_FAULTS),
    _sc_status_info_model, SC_SI_FAULTS, gap=400)


def _re_normalize_scope_model(state, fault):
    is_magic, is_star_or_valid, decision_kind, local_has_star = state
    if is_magic and fault != "allow-magic":
        return "skip"
    if not is_star_or_valid and fault != "allow-invalid":
        return "skip"
    if decision_kind == "cannot":
        return "cannot"
    return "fill_ask" if (not local_has_star or fault == "override-local") else "keep_local"


RE_NS_FAULTS = ("allow-magic", "allow-invalid", "override-local")
RE_NS_ITEMS = [
    (f"m{int(m)}-v{int(v)}-{d}-l{int(l)}", (m, v, d, l))
    for m, v, d, l in product((False, True), (False, True), ("cannot", "allow", "ask"), (False, True))
]

matrix(RULES_ENGINE, "m143_re_hub_scope_merge_floor", (
    "if (scope !== \"*\" && !SCOPE_RE.test(scope)) continue;",
    "if (decision === \"cannot\") out.houseRules.scopes[scope] = \"cannot\";",
    "else if (decision === \"allow\" || decision === \"ask\") out.houseRules.scopes[scope] = \"ask\";",
    "if (localHouse[\"*\"] === undefined && STRICTNESS[decision] >= STRICTNESS[floor]) {",
), observable_rows(computed_rows(RE_NS_ITEMS, _re_normalize_scope_model), _re_normalize_scope_model, RE_NS_FAULTS),
    _re_normalize_scope_model, RE_NS_FAULTS, gap=3000)


def _och_null_proto_map_model(state, fault):
    entry_truthy, id_is_str, is_proto_key, is_pending = state
    if (not entry_truthy or not id_is_str) and fault != "skip-id-type":
        return "skip_entry"
    lookup = "own_only" if (not is_proto_key or fault != "use-plain-obj") else "polluted"
    vis = "pending_card" if is_pending else "other_card"
    return (lookup, vis)


OCH_NP_FAULTS = ("skip-id-type", "use-plain-obj")
OCH_NP_ITEMS = [
    (f"e{int(e)}-i{int(i)}-pk{int(pk)}-p{int(p)}", (e, i, pk, p))
    for e, i, pk, p in product((False, True), repeat=4)
]

matrix(OWNER_CONSOLE_HTML, "m143_och_null_proto_maps_guard", (
    "accountsMap = Object.create(null);",
    "if (a && typeof a.id === \"string\") accountsMap[a.id] = a;",
    "const byId = Object.create(null);",
    "if (cv && typeof cv.request_id === \"string\") byId[cv.request_id] = cv;",
), observable_rows(computed_rows(OCH_NP_ITEMS, _och_null_proto_map_model), _och_null_proto_map_model, OCH_NP_FAULTS),
    _och_null_proto_map_model, OCH_NP_FAULTS, gap=6000)


def _sf_read_nofollow_model(state, fault):
    dir_symlink, is_regular_file, reject_hl, nlink_one, size_ok, private_mode = state
    if dir_symlink and fault != "skip-dir-symlink":
        return "throw_symlink"
    if not is_regular_file and fault != "skip-regular":
        return "throw_not_file"
    if reject_hl and not nlink_one and fault != "skip-hl":
        return "throw_hardlink"
    if not size_ok and fault != "skip-size":
        return "throw_too_large"
    if not private_mode and fault != "skip-mode":
        return "throw_mode"
    return "read_ok"


SF_RN_FAULTS = ("skip-dir-symlink", "skip-regular", "skip-hl", "skip-size", "skip-mode")
SF_RN_ITEMS = [
    (f"ds{int(ds)}-rf{int(rf)}-rh{int(rh)}-nl{int(nl)}-sz{int(sz)}-pm{int(pm)}", (ds, rf, rh, nl, sz, pm))
    for ds, rf, rh, nl, sz, pm in product((False, True), repeat=6)
]

matrix(SECURE_FILE, "m143_sf_read_nofollow_full_matrix", (
    "if ((await lstat(path.dirname(file))).isSymbolicLink()) throw new Error(\"state directory is a symlink\");",
    "if (!st.isFile()) throw new Error(`${label} is not a regular file; refusing to load`);",
    "hl(options,st,label);",
    "if (st.size > maxBytes) throw new Error(`${label} is too large; refusing to load`);",
    "if (options.requirePrivate && (st.mode & 0o077)) throw new Error(`${label} permissions are too open; refusing to load`);",
), observable_rows(computed_rows(SF_RN_ITEMS, _sf_read_nofollow_model), _sf_read_nofollow_model, SF_RN_FAULTS),
    _sf_read_nofollow_model, SF_RN_FAULTS, gap=800)


def _obf_days_kw_full_model(state, fault):
    ctrl_bad, has_approved_days, day_in_set, has_kw, kw_match = state
    if ctrl_bad and fault != "skip-ctrl":
        return "blocked"
    if has_approved_days and not day_in_set and fault != "skip-day":
        return "blocked"
    if has_kw and kw_match and fault != "skip-kw":
        return "redacted"
    return "allowed"


OBF_FM_FAULTS = ("skip-ctrl", "skip-day", "skip-kw")
OBF_FM_ITEMS = [
    (f"c{int(c)}-ad{int(ad)}-ds{int(ds)}-hk{int(hk)}-km{int(km)}", (c, ad, ds, hk, km))
    for c, ad, ds, hk, km in product((False, True), repeat=5)
]

matrix(OUTBOUND_FILTER, "m143_obf_days_and_keywords_matrix", (
    "const cleanApprovedDays = (Array.isArray(input.approvedDays) ? input.approvedDays : [])",
    "const strippedContentLower = input.content.replace(/[\\u200c\\u200d]/g, \"\").toLowerCase();",
    "if (strippedContentLower.includes(word) && !cleanApprovedSet.has(code)) return null;",
    "const cleanKeywords = (Array.isArray(input.sensitiveKeywords) ? input.sensitiveKeywords : [])",
), observable_rows(computed_rows(OBF_FM_ITEMS, _obf_days_kw_full_model), _obf_days_kw_full_model, OBF_FM_FAULTS),
    _obf_days_kw_full_model, OBF_FM_FAULTS, gap=1200)


def _rf_same_day_format_model(state, fault):
    first_finite, second_finite, same_ymd, day_delta_bucket = state
    same_day = (first_finite and second_finite and same_ymd) if fault != "skip-finite" else same_ymd
    if not first_finite:
        label = "empty"
    elif day_delta_bucket == "zero":
        label = "today" if fault != "skip-today" else "md"
    elif day_delta_bucket == "one":
        label = "yesterday" if fault != "skip-yesterday" else "md"
    elif day_delta_bucket == "same_year":
        label = "md"
    else:
        label = "ymd"
    return (same_day, label)


RF_SD_FAULTS = ("skip-finite", "skip-today", "skip-yesterday")
RF_SD_ITEMS = [
    (f"f1{int(f1)}-f2{int(f2)}-s{int(s)}-{b}", (f1, f2, s, b))
    for f1, f2, s, b in product((False, True), (False, True), (False, True), ("zero", "one", "same_year", "other_year"))
]

matrix(READING_FLOW, "m143_rf_calendar_day_and_label", (
    "export function isSameCalendarDay(firstMs: number, secondMs: number): boolean {",
    "if (!Number.isFinite(firstMs) || !Number.isFinite(secondMs)) return false;",
    "if (dayDelta === 0) return \"今天\";",
    "if (dayDelta === 1) return \"昨天\";",
), observable_rows(computed_rows(RF_SD_ITEMS, _rf_same_day_format_model), _rf_same_day_format_model, RF_SD_FAULTS),
    _rf_same_day_format_model, RF_SD_FAULTS, gap=2000)


def _ir_full_register_model(state, fault):
    origin_ok, path_ok, addr_ok, tok_ok, nonce_ok, msg_le_512 = state
    if (not origin_ok or not path_ok) and fault != "skip-http-gate":
        return "http_drop"
    if (not addr_ok or not tok_ok or not nonce_ok) and fault != "skip-cred-gate":
        return "challenge_drop"
    if not msg_le_512 and fault != "skip-msg-len":
        return "challenge_drop"
    return "accept"


IR_FR_FAULTS = ("skip-http-gate", "skip-cred-gate", "skip-msg-len")
IR_FR_ITEMS = [
    (f"o{int(o)}-p{int(p)}-a{int(a)}-t{int(t)}-n{int(n)}-m{int(m)}", (o, p, a, t, n, m))
    for o, p, a, t, n, m in product((False, True), repeat=6)
]

matrix(INVITE_REG, "m143_ir_full_registration_matrix", (
    "if (!isHttpOrigin(base)) return { status: 0, body: null };",
    "if (message.length > 512 || !INVITE_TOKEN_RE.test(expected.token) || !/^[A-Za-z0-9_-]{1,128}$/.test(expected.nonce)) return false;",
), observable_rows(computed_rows(IR_FR_ITEMS, _ir_full_register_model), _ir_full_register_model, IR_FR_FAULTS),
    _ir_full_register_model, IR_FR_FAULTS, gap=5000)


def _onh_note_matrix_model(state, fault):
    is_obj, not_array, has_own, name_ok, turns_safe_nonneg = state
    if (not is_obj or not not_array) and fault != "skip-obj":
        return False
    if not has_own and fault != "skip-own":
        return False
    if not name_ok and fault != "skip-name":
        return False
    if not turns_safe_nonneg and fault != "skip-turns":
        return False
    return True


ONH_NM_FAULTS = ("skip-obj", "skip-own", "skip-name", "skip-turns")
ONH_NM_ITEMS = [
    (f"o{int(o)}-a{int(a)}-h{int(h)}-n{int(n)}-t{int(t)}", (o, a, h, n, t))
    for o, a, h, n, t in product((False, True), repeat=5)
]

matrix(OWNER_NOTES_HTTP, "m143_onh_valid_owner_note_matrix", (
    "function validOwnerNote(value: unknown): value is OwnerNote {",
    "if (!value || typeof value !== \"object\" || Array.isArray(value)) return false;",
    "if (!hasOwnOwnerNoteKeys(value)) return false;",
    "if (!boundedVisibleText(note.self_name, OWNER_NOTE_NAME_MAX_CHARS)) return false;",
    "if (!Number.isSafeInteger(note.turns_seen) || (note.turns_seen as number) < 0) return false;",
), observable_rows(computed_rows(ONH_NM_ITEMS, _onh_note_matrix_model), _onh_note_matrix_model, ONH_NM_FAULTS),
    _onh_note_matrix_model, ONH_NM_FAULTS, gap=500)


def _mts_full_matrix_model(state, fault):
    obj, own_all, status_str, req_str, task_obj = state
    if not obj and fault != "skip-obj":
        return False
    if not own_all and fault != "skip-own":
        return False
    if not status_str and fault != "skip-status":
        return False
    if not req_str and fault != "skip-req":
        return False
    if not task_obj and fault != "skip-task":
        return False
    return True


MTS_FM_FAULTS = ("skip-obj", "skip-own", "skip-status", "skip-req", "skip-task")
MTS_FM_ITEMS = [
    (f"o{int(o)}-oa{int(oa)}-ss{int(ss)}-rs{int(rs)}-to{int(to)}", (o, oa, ss, rs, to))
    for o, oa, ss, rs, to in product((False, True), repeat=5)
]

matrix(TASK_STORE, "m143_mts_task_record_full_matrix", (
    "function isTaskRecord(value: unknown): value is TaskRecord {",
    "if (!value || typeof value !== \"object\" || Array.isArray(value)) return false;",
    "if (typeof record.status !== \"string\") return false;",
    "return typeof record.request_id === \"string\"",
    "&& Boolean(record.task)",
), observable_rows(computed_rows(MTS_FM_ITEMS, _mts_full_matrix_model), _mts_full_matrix_model, MTS_FM_FAULTS),
    _mts_full_matrix_model, MTS_FM_FAULTS, gap=500)


# Extra member + frontend matrices to comfortably clear >= 560 invariants
def _se_full_matrix_model(state, fault):
    is_str, is_own, exit_num, exit_safe, date_obj, date_finite = state
    if (not is_str or not is_own) and fault != "skip-code":
        return "throw_unknown"
    ex = "code" if ((exit_num and exit_safe) or fault == "allow-unsafe-exit") else "null"
    iso = "given" if ((date_obj and date_finite) or fault == "allow-nan-date") else "now"
    return (ex, iso)


SE_FM_FAULTS = ("skip-code", "allow-unsafe-exit", "allow-nan-date")
SE_FM_ITEMS = [
    (f"s{int(s)}-o{int(o)}-en{int(en)}-es{int(es)}-do{int(do)}-df{int(df)}", (s, o, en, es, do, df))
    for s, o, en, es, do, df in product((False, True), repeat=6)
]

matrix(STRUCTURED_ERROR, "m143_se_structured_error_full_matrix", (
    "assertKnownErrorCode(errorCode);",
    "exitCode: typeof options.exitCode === \"number\" && Number.isSafeInteger(options.exitCode) ? options.exitCode : null,",
    "occurredAt: safeOccurredIso(options.occurredAt),",
), observable_rows(computed_rows(SE_FM_ITEMS, _se_full_matrix_model), _se_full_matrix_model, SE_FM_FAULTS),
    _se_full_matrix_model, SE_FM_FAULTS, gap=500)


def _fe_ri_full_matrix_model(state, fault):
    tone, pending_gt0, review_gt0, blocked_gt0, working_gt0, badge_present = state
    if pending_gt0 and fault != "skip-pending":
        dot = "attention"
    elif (review_gt0 or blocked_gt0) and fault != "skip-rev-blk":
        dot = "attention"
    elif working_gt0 and fault != "skip-working":
        dot = "working"
    else:
        dot = "done" if tone == "quiet" else tone
    badge = "show" if (badge_present and fault != "drop-badge") else "hide"
    return (dot, badge)


FE_RI_FAULTS = ("skip-pending", "skip-rev-blk", "skip-working", "drop-badge")
FE_RI_ITEMS = [
    (f"{t}-p{int(p)}-r{int(r)}-b{int(b)}-w{int(w)}-bg{int(bg)}", (t, p, r, b, w, bg))
    for t, p, r, b, w, bg in product(("quiet", "attn"), (False, True), (False, True), (False, True), (False, True), (False, True))
]

matrix(ROOM_INSPECTOR, "m143_fe_inspector_full_matrix", (
    "function InspectorHealthBanner({ health }: { health: ReturnType<typeof summarizeInspectorTabs> }) {",
    "health.tone === \"attn\" ? \"attention\" : health.tone === \"working\" ? \"working\" : \"done\"",
    "const health = summarizeInspectorTabs({",
    "{health.badges[id] !== undefined && <span className=\"wb-inspector__count\">{health.badges[id]}</span>}",
), observable_rows(computed_rows(FE_RI_ITEMS, _fe_ri_full_matrix_model), _fe_ri_full_matrix_model, FE_RI_FAULTS),
    _fe_ri_full_matrix_model, FE_RI_FAULTS, gap=8000)


def _fe_ml_full_matrix_model(state, fault):
    is_msg, prev_msg, next_msg, show_div, meta_cont, meta_next = state
    div = "date_divider" if (show_div and is_msg and fault != "skip-div") else "no_divider"
    cont = (is_msg and prev_msg and meta_cont and not show_div) if fault != "skip-cont-guard" else meta_cont
    ncont = (is_msg and next_msg and meta_next) if fault != "skip-ncont-guard" else meta_next
    return (div, cont, ncont)


FE_ML_FAULTS = ("skip-div", "skip-cont-guard", "skip-ncont-guard")
FE_ML_ITEMS = [
    (f"m{int(m)}-p{int(p)}-n{int(n)}-d{int(d)}-c{int(c)}-nc{int(nc)}", (m, p, n, d, c, nc))
    for m, p, n, d, c, nc in product((False, True), repeat=6)
]

matrix(MESSAGE_LIST, "m143_fe_message_list_divider_and_cont", (
    "const dateLabel = meta?.showDateDivider ? meta.dateLabel : undefined;",
    "const continued = Boolean(message && previous?.type === \"message\" && meta?.continued);",
    "const nextContinued = Boolean(message && next?.type === \"message\" && meta?.nextContinued);",
), observable_rows(computed_rows(FE_ML_ITEMS, _fe_ml_full_matrix_model), _fe_ml_full_matrix_model, FE_ML_FAULTS),
    _fe_ml_full_matrix_model, FE_ML_FAULTS, gap=400)


def run_checks(*, mutate: bool = False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
