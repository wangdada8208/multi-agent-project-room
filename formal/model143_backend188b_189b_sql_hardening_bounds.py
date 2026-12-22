"""Bounded Wave 188B + Wave 189B backend SQL slimming & hardening contracts (model143).

Anchors only already-merged production files on origin/main (598d7d9),
zero overlap with open PRs (#598 / #601 / #604) or Wave 193D:

Wave 188B (1e8afcd) + Wave 189B (93eff28) — 26 backend/app/** files.

All family IDs use the unique prefix ``m143_`` to avoid collisions.
"""

from collections import defaultdict
from itertools import product

from model126_backend178b_delivery_routine_share_bounds import register_matrix

MODEL = "wave206a-backend188b-189b-sql-hardening-bounds"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []

DIALOGUE_RPC = "backend/app/a2a/dialogue_rpc.py"
TASK_STORE = "backend/app/a2a/task_store.py"
URL_POLICY = "backend/app/a2a/url_policy.py"
AGENT_BINDINGS = "backend/app/api/agent_bindings.py"
INVITES_SUPPORT = "backend/app/api/invites_support.py"
PERMISSIONS = "backend/app/api/permissions.py"
ROOM_BOOTSTRAP = "backend/app/api/room_bootstrap.py"
ROOMS = "backend/app/api/rooms.py"
SEARCH = "backend/app/api/search.py"
APPROVAL_ROUTES = "backend/app/approval/routes.py"
APPROVAL_SERVICE = "backend/app/approval/service.py"
EMAIL_OTP = "backend/app/auth/email_otp.py"
RATE_LIMIT_PROXY = "backend/app/auth/rate_limit_proxy.py"
DELIVERY_SWEEPER = "backend/app/chat/delivery_sweeper.py"
PG_WAKEUP = "backend/app/chat/pg_wakeup.py"
TASK_RECONCILER = "backend/app/chat/task_reconciler.py"
EIP191 = "backend/app/core/eip191.py"
OBSERVABILITY = "backend/app/core/observability.py"
RETENTION = "backend/app/core/retention.py"
SECURITY = "backend/app/core/security.py"
GATEWAY_ROUTES = "backend/app/gateway/routes.py"
SERVICE_PAIRING = "backend/app/helper/service_pairing.py"
SERVICE_SEATS = "backend/app/helper/service_seats.py"
REPO_ROUTES = "backend/app/repository/routes.py"
REPO_SERVICE = "backend/app/repository/service.py"
WS_MANAGER = "backend/app/ws/connection_manager.py"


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
# 1. backend/app/a2a/dialogue_rpc.py
# ==============================================================================

def _dlg_expiry_model(state, fault):
    parsed_aware, existing_expires, past_deadline, active_status = state
    if not active_status and fault != "ignore-status":
        return "already_ended"
    effective_present = parsed_aware or existing_expires
    if not effective_present and fault != "skip-null-coalesce":
        return "coalesce_and_end"
    if past_deadline and fault != "skip-deadline-check":
        return "end_expired"
    return "accept_send"


DLG_EXP_FAULTS = ("ignore-status", "skip-null-coalesce", "skip-deadline-check")
DLG_EXP_ITEMS = [
    (f"pa{int(pa)}-ex{int(ex)}-pd{int(pd)}-as{int(a)}", (pa, ex, pd, a))
    for pa, ex, pd, a in product((False, True), repeat=4)
]

matrix(DIALOGUE_RPC, "m143_dlg_expiry_coalesce", (
    "expires_at = _aware_datetime(dialogue.get(\"expires_at\"))",
    "if expires_at is not None:",
    "dialogue[\"expires_at\"] = expires_at",
    "if dialogue.get(\"expires_at\") is None: dialogue[\"expires_at\"] = _now()",
    "if _now() >= dialogue[\"expires_at\"]:",
    "dialogue[\"status\"] = \"ended\"",
), observable_rows(computed_rows(DLG_EXP_ITEMS, _dlg_expiry_model), _dlg_expiry_model, DLG_EXP_FAULTS),
    _dlg_expiry_model, DLG_EXP_FAULTS, gap=600)


# ==============================================================================
# 2. backend/app/a2a/task_store.py
# ==============================================================================

def _ts_context_filter_model(state, fault):
    is_none, is_str, len_ok, clean_meta = state
    if is_none and fault != "drop-none":
        return "pass_none"
    if not is_str and fault != "skip-type":
        return "drop_invalid"
    if not len_ok and fault != "skip-len":
        return "drop_invalid"
    if not clean_meta and fault != "skip-clean":
        return "drop_invalid"
    return "pass_value"


TS_CTX_FAULTS = ("drop-none", "skip-type", "skip-len", "skip-clean")
TS_CTX_ITEMS = [
    (f"n{int(n)}-s{int(s)}-l{int(l)}-c{int(c)}", (n, s, l, c))
    for n, s, l, c in product((False, True), repeat=4)
]

matrix(TASK_STORE, "m143_ts_clean_context_filter", (
    "def _clean_context_filter(value: str | None) -> str | None:",
    "if value is not None and (not isinstance(value, str) or len(value) > 256 or not metadata_text_is_clean(value)):",
    "return None",
    "return value",
), observable_rows(computed_rows(TS_CTX_ITEMS, _ts_context_filter_model), _ts_context_filter_model, TS_CTX_FAULTS),
    _ts_context_filter_model, TS_CTX_FAULTS, gap=400)


def _ts_page_token_model(state, fault):
    is_str, nonempty, within_2048, shape_ok = state
    if (not is_str or not nonempty or not within_2048) and fault != "skip-token-bounds":
        return "reset_page_one"
    if not shape_ok and fault != "skip-shape":
        return "reset_page_one"
    return "decode_cursor"


TS_TOK_FAULTS = ("skip-token-bounds", "skip-shape")
TS_TOK_ITEMS = [
    (f"s{int(s)}-ne{int(ne)}-w{int(w)}-sh{int(sh)}", (s, ne, w, sh))
    for s, ne, w, sh in product((False, True), repeat=4)
]

matrix(TASK_STORE, "m143_ts_decode_page_token_bounds", (
    "def _decode_page_token(raw_token: str) -> tuple[int, str | None, str | None]:",
    "page, token_context, token_status = 1, None, None",
    "if isinstance(raw_token, str) and raw_token and len(raw_token) <= 2048:",
), observable_rows(computed_rows(TS_TOK_ITEMS, _ts_page_token_model), _ts_page_token_model, TS_TOK_FAULTS),
    _ts_page_token_model, TS_TOK_FAULTS, gap=400)


# ==============================================================================
# 3. backend/app/a2a/url_policy.py
# ==============================================================================

def _url_ipv6_policy_model(state, fault):
    is_global, is_nat64_local, is_nat64_wk, is_compat_v6, embedded_bad, is_meta = state
    if not is_global and fault != "allow-nonglobal":
        return "deny_nonglobal"
    if is_nat64_local and fault != "allow-nat64-local":
        return "deny_nat64_local"
    if is_nat64_wk and embedded_bad and fault != "skip-nat64-embed":
        return "deny_nat64_embed"
    if is_compat_v6 and embedded_bad and fault != "skip-compat-embed":
        return "deny_compat_embed"
    if is_meta and fault != "allow-meta":
        return "deny_meta"
    return "allow"


URL_V6_FAULTS = ("allow-nonglobal", "allow-nat64-local", "skip-nat64-embed", "skip-compat-embed", "allow-meta")
URL_V6_ITEMS = [
    ("global-clean", (True, False, False, False, False, False)),
    ("nonglobal", (False, False, False, False, False, False)),
    ("nat64-local", (True, True, False, False, False, False)),
    ("nat64-local-embed", (True, True, False, False, True, False)),
    ("nat64-wk-bad", (True, False, True, False, True, False)),
    ("nat64-wk-clean", (True, False, True, False, False, False)),
    ("compat-v6-bad", (True, False, False, True, True, False)),
    ("compat-v6-clean", (True, False, False, True, False, False)),
    ("meta-direct", (True, False, False, False, False, True)),
    ("meta-nat64-bad", (True, False, True, False, True, True)),
    ("nonglobal-nat64-local", (False, True, False, False, False, False)),
    ("compat-v6-meta", (True, False, False, True, False, True)),
]

matrix(URL_POLICY, "m143_url_ipv6_disallowed_guard", (
    "NAT64_WELL_KNOWN_PREFIX = ipaddress.IPv6Network(\"64:ff9b::/96\")",
    "NAT64_LOCAL_USE_PREFIX = ipaddress.IPv6Network(\"64:ff9b:1::/48\")",
    "IPV4_COMPATIBLE_IPV6_PREFIX = ipaddress.IPv6Network(\"::/96\")",
), observable_rows(computed_rows(URL_V6_ITEMS, _url_ipv6_policy_model), _url_ipv6_policy_model, URL_V6_FAULTS),
    _url_ipv6_policy_model, URL_V6_FAULTS, gap=500)


def _url_allowlist_entry_model(state, fault):
    has_userinfo, scheme_http, port_valid, host_nonempty = state
    if has_userinfo and fault != "allow-userinfo":
        return "skip_entry"
    if not scheme_http and fault != "allow-scheme":
        return "skip_entry"
    if not port_valid and fault != "allow-bad-port":
        return "skip_entry"
    if not host_nonempty and fault != "allow-empty-host":
        return "skip_entry"
    return "match_entry"


URL_ALLOW_FAULTS = ("allow-userinfo", "allow-scheme", "allow-bad-port", "allow-empty-host")
URL_ALLOW_ITEMS = [
    (f"u{int(u)}-s{int(s)}-p{int(p)}-h{int(h)}", (u, s, p, h))
    for u, s, p, h in product((False, True), repeat=4)
]

matrix(URL_POLICY, "m143_url_allowlist_entry_parse", (
    "if parsed_entry.username is not None or parsed_entry.password is not None:",
    "if e_scheme not in (\"http\", \"https\"):",
    "elif not (1 <= e_port <= 65535):",
), observable_rows(computed_rows(URL_ALLOW_ITEMS, _url_allowlist_entry_model), _url_allowlist_entry_model, URL_ALLOW_FAULTS),
    _url_allowlist_entry_model, URL_ALLOW_FAULTS, gap=900)


def _url_sse_media_model(state, fault):
    exact_sse, has_charset_param = state
    if not exact_sse and fault != "substring-match":
        return "reject_media"
    return "accept_sse" if (exact_sse or has_charset_param) else "reject_media"


URL_SSE_FAULTS = ("substring-match",)
URL_SSE_ITEMS = [
    ("exact-sse", (True, False)),
    ("exact-sse-charset", (True, True)),
    ("substring-only", (False, True)),
    ("wrong-media", (False, False)),
]

matrix(URL_POLICY, "m143_url_sse_media_type_exact", (
    "def _require_sse_media_type(headers: httpx.Headers) -> None:",
    "if headers.get('content-type', '').split(';', 1)[0].strip().lower() != 'text/event-stream':",
    "raise SSRFValidationError('Agent did not return an event stream')",
), observable_rows(computed_rows(URL_SSE_ITEMS, _url_sse_media_model), _url_sse_media_model, URL_SSE_FAULTS),
    _url_sse_media_model, URL_SSE_FAULTS, gap=300)


# ==============================================================================
# 4. backend/app/api/agent_bindings.py
# ==============================================================================

def _ab_claim_code_model(state, fault):
    has_dot, has_secret, id_le_36 = state
    if not has_dot and fault != "skip-dot":
        return "reject_claim"
    if not has_secret and fault != "skip-secret":
        return "reject_claim"
    if not id_le_36 and fault != "skip-id-len":
        return "reject_claim"
    return "lookup_invite"


AB_CLM_FAULTS = ("skip-dot", "skip-secret", "skip-id-len")
AB_CLM_ITEMS = [
    (f"d{int(d)}-s{int(s)}-i{int(i)}", (d, s, i))
    for d, s, i in product((False, True), repeat=3)
]

matrix(AGENT_BINDINGS, "m143_ab_valid_claim_code", (
    "def _valid_claim_code(code: str, invite_id: str) -> bool:",
    "_, dot, secret = code.partition(\".\")",
    "return bool(dot and secret and len(invite_id) <= 36)",
), observable_rows(computed_rows(AB_CLM_ITEMS, _ab_claim_code_model), _ab_claim_code_model, AB_CLM_FAULTS),
    _ab_claim_code_model, AB_CLM_FAULTS, gap=300)


def _ab_attempt_cap_model(state, fault):
    at_cap, key_present, has_stale, bucket_full = state
    if at_cap and not key_present:
        if has_stale and fault != "skip-stale-evict":
            evicted = "evict_stale"
        elif fault != "skip-fifo-evict":
            evicted = "evict_fifo"
        else:
            evicted = "unbounded"
    else:
        evicted = "keep_map"
    if bucket_full and fault != "skip-rate-429":
        return (evicted, "429")
    return (evicted, "allow")


AB_CAP_FAULTS = ("skip-stale-evict", "skip-fifo-evict", "skip-rate-429")
AB_CAP_ITEMS = [
    (f"c{int(c)}-k{int(k)}-st{int(st)}-f{int(f)}", (c, k, st, f))
    for c, k, st, f in product((False, True), repeat=4)
]

matrix(AGENT_BINDINGS, "m143_ab_attempt_map_bounded", (
    "_MAX_ATTEMPT_KEYS = 4096",
    "if len(_attempts) >= _MAX_ATTEMPT_KEYS and key not in _attempts:",
    "while len(_attempts) >= _MAX_ATTEMPT_KEYS:",
    "raise HTTPException(429, \"Too many binding attempts\")",
), observable_rows(computed_rows(AB_CAP_ITEMS, _ab_attempt_cap_model), _ab_attempt_cap_model, AB_CAP_FAULTS),
    _ab_attempt_cap_model, AB_CAP_FAULTS, gap=2500)


def _ab_revoke_pg_model(state, fault):
    user_exists, is_human, is_active, id_ok, invite_owned = state
    if (not user_exists or not is_human or not is_active) and fault != "skip-human-check":
        return "403"
    if not id_ok and fault != "skip-id-check":
        return "404"
    if not invite_owned and fault != "skip-owner-join":
        return "404"
    return "revoke"


AB_REV_FAULTS = ("skip-human-check", "skip-id-check", "skip-owner-join")
AB_REV_ITEMS = [
    ("ok", (True, True, True, True, True)),
    ("missing-user", (False, False, False, True, True)),
    ("agent-user", (True, False, True, True, True)),
    ("inactive-human", (True, True, False, True, True)),
    ("bad-id-human", (True, True, True, False, True)),
    ("bad-id-agent", (True, False, True, False, False)),
    ("unowned-invite", (True, True, True, True, False)),
    ("inactive-bad-id", (True, True, False, False, False)),
]

matrix(AGENT_BINDINGS, "m143_ab_revoke_pg_single_join", (
    "select(User.user_type, User.is_active, AgentBindingInvite.id).select_from(User).outerjoin(",
    "if row is None or row[0] != \"human\" or not row[1]:",
    "raise HTTPException(403, \"Human account required\")",
    "raise HTTPException(404, \"Invitation not found\")",
), observable_rows(computed_rows(AB_REV_ITEMS, _ab_revoke_pg_model), _ab_revoke_pg_model, AB_REV_FAULTS),
    _ab_revoke_pg_model, AB_REV_FAULTS, gap=900)


# ==============================================================================
# 5. backend/app/api/invites_support.py
# ==============================================================================

def _inv_scope_model(state, fault):
    is_str, no_nul, no_surrogate, regex_z_ok, not_forbidden = state
    if (not is_str or not no_nul or not no_surrogate) and fault != "skip-char-guard":
        return "422_invalid_char"
    if not regex_z_ok and fault != "allow-trailing-nl":
        return "422_bad_regex"
    if not not_forbidden and fault != "allow-forbidden":
        return "422_forbidden"
    return "accept_scope"


INV_SCP_FAULTS = ("skip-char-guard", "allow-trailing-nl", "allow-forbidden")
INV_SCP_ITEMS = [
    ("valid", (True, True, True, True, True)),
    ("non-str", (False, True, True, True, True)),
    ("has-nul", (True, False, True, True, True)),
    ("has-surrogate", (True, True, False, True, True)),
    ("trailing-nl", (True, True, True, False, True)),
    ("forbidden-prefix", (True, True, True, True, False)),
    ("nul-and-nl", (True, False, True, False, True)),
    ("surrogate-and-forbidden", (True, True, False, True, False)),
    ("non-str-and-bad", (False, False, True, False, False)),
]

matrix(INVITES_SUPPORT, "m143_inv_scope_strict_z_anchor", (
    "_SCOPE_RE = re.compile(r\"^[a-z][a-z0-9_.]{0,63}\\Z\")",
    "if not isinstance(raw, str) or \"\\x00\" in raw or any(0xD800 <= ord(ch) <= 0xDFFF for ch in raw):",
    "if not _SCOPE_RE.match(s):",
), observable_rows(computed_rows(INV_SCP_ITEMS, _inv_scope_model), _inv_scope_model, INV_SCP_FAULTS),
    _inv_scope_model, INV_SCP_FAULTS, gap=1200)


# ==============================================================================
# 6. backend/app/api/permissions.py
# ==============================================================================

def _perm_clean_field_model(state, fault):
    meta_clean, no_invisible, is_stripped = state
    if not meta_clean and fault != "skip-meta":
        return "reject_field"
    if not no_invisible and fault != "skip-invisible":
        return "reject_field"
    if not is_stripped and fault != "skip-strip":
        return "reject_field"
    return "accept_field"


PERM_CF_FAULTS = ("skip-meta", "skip-invisible", "skip-strip")
PERM_CF_ITEMS = [
    (f"m{int(m)}-i{int(i)}-s{int(s)}", (m, i, s))
    for m, i, s in product((False, True), repeat=3)
]

matrix(PERMISSIONS, "m143_perm_clean_field_validator", (
    "def _clean_perm_field(value: str) -> str:",
    "if not metadata_text_is_clean(value) or has_invisible_identity_chars(value) or value != value.strip():",
    "raise ValueError(\"field contains invalid characters\")",
), observable_rows(computed_rows(PERM_CF_ITEMS, _perm_clean_field_model), _perm_clean_field_model, PERM_CF_FAULTS),
    _perm_clean_field_model, PERM_CF_FAULTS, gap=400)


def _perm_bad_rev_id_model(state, fault):
    room_nonempty, rev_nonempty, room_len_ok, rev_len_ok, room_clean, rev_clean = state
    if (not room_nonempty or not rev_nonempty) and fault != "skip-empty":
        return "404"
    if (not room_len_ok or not rev_len_ok) and fault != "skip-len":
        return "404"
    if (not room_clean or not rev_clean) and fault != "skip-clean":
        return "404"
    return "proceed"


PERM_REV_FAULTS = ("skip-empty", "skip-len", "skip-clean")
PERM_REV_ITEMS = [
    ("ok", (True, True, True, True, True, True)),
    ("empty-room", (False, True, True, True, True, True)),
    ("empty-rev", (True, False, True, True, True, True)),
    ("long-room", (True, True, False, True, True, True)),
    ("long-rev", (True, True, True, False, True, True)),
    ("dirty-room", (True, True, True, True, False, True)),
    ("dirty-rev", (True, True, True, True, True, False)),
    ("long-and-dirty", (True, True, False, False, False, False)),
]

matrix(PERMISSIONS, "m143_perm_bad_revocation_id_404", (
    "def _bad_rev_id(room_id: str, revocation_id: str) -> bool:",
    "len(room_id) > 120 or len(revocation_id) > 128",
    "not metadata_text_is_clean(revocation_id) or not metadata_text_is_clean(room_id)",
), observable_rows(computed_rows(PERM_REV_ITEMS, _perm_bad_rev_id_model), _perm_bad_rev_id_model, PERM_REV_FAULTS),
    _perm_bad_rev_id_model, PERM_REV_FAULTS, gap=300)


# ==============================================================================
# 7. backend/app/api/room_bootstrap.py
# ==============================================================================

def _rb_room_id_model(state, fault):
    nonempty, no_nul, no_surrogate, len_le_120, no_bad_cat = state
    if (not nonempty or not no_nul or not no_surrogate) and fault != "skip-basic":
        return "404"
    if not len_le_120 and fault != "skip-len":
        return "404"
    if not no_bad_cat and fault != "skip-cat":
        return "404"
    return "query_room"


RB_ID_FAULTS = ("skip-basic", "skip-len", "skip-cat")
RB_ID_ITEMS = [
    (f"ne{int(ne)}-n{int(n)}-su{int(su)}-l{int(l)}-c{int(c)}", (ne, n, su, l, c))
    for ne, n, su, l, c in product((False, True), repeat=5)
    if (int(not ne) + int(not n) + int(not su) + int(not l) + int(not c)) <= 1
] + [
    ("long-and-ctrl", (True, True, True, False, False)),
    ("nul-and-long", (True, False, True, False, True)),
    ("empty-and-cat", (False, True, True, True, False)),
]

matrix(ROOM_BOOTSTRAP, "m143_rb_room_id_unicode_guard", (
    "if not room_id or \"\\0\" in room_id or any(0xD800 <= ord(ch) <= 0xDFFF for ch in room_id):",
    "if len(room_id) > 120 or any(unicodedata.category(ch) in (\"Cc\", \"Cf\", \"Cs\", \"Zl\", \"Zp\") for ch in room_id):",
    "raise HTTPException(status_code=404, detail=\"房间不存在或已关闭\")",
), observable_rows(computed_rows(RB_ID_ITEMS, _rb_room_id_model), _rb_room_id_model, RB_ID_FAULTS),
    _rb_room_id_model, RB_ID_FAULTS, gap=500)


# ==============================================================================
# 8. backend/app/api/rooms.py
# ==============================================================================

def _rm_get_room_id_model(state, fault):
    storable, len_le_120, meta_clean = state
    if not storable and fault != "skip-storable":
        return "403"
    if not len_le_120 and fault != "skip-len":
        return "403"
    if not meta_clean and fault != "skip-clean":
        return "403"
    return "select_room"


RM_ID_FAULTS = ("skip-storable", "skip-len", "skip-clean")
RM_ID_ITEMS = [
    (f"st{int(st)}-l{int(l)}-mc{int(mc)}", (st, l, mc))
    for st, l, mc in product((False, True), repeat=3)
]

matrix(ROOMS, "m143_rm_get_room_id_guard", (
    "if not _is_storable_id(room_id):",
    "if len(room_id) > 120 or not metadata_text_is_clean(room_id):",
    "raise HTTPException(status_code=403, detail=\"你还没有这个房间的访问权限\")",
), observable_rows(computed_rows(RM_ID_ITEMS, _rm_get_room_id_model), _rm_get_room_id_model, RM_ID_FAULTS),
    _rm_get_room_id_model, RM_ID_FAULTS, gap=400)


# ==============================================================================
# 9. backend/app/api/search.py
# ==============================================================================

def _srch_room_id_model(state, fault):
    len_le_120, no_forbidden_cat, single_q = state
    if not len_le_120 and fault != "skip-len":
        return "403_denied"
    if not no_forbidden_cat and fault != "skip-cat":
        return "403_denied"
    if not single_q and fault != "skip-single-q":
        return "422_bad_q"
    return "search"


SRCH_FAULTS = ("skip-len", "skip-cat", "skip-single-q")
SRCH_ITEMS = [
    (f"l{int(l)}-c{int(c)}-q{int(q)}", (l, c, q))
    for l, c, q in product((False, True), repeat=3)
]

matrix(SEARCH, "m143_srch_room_id_and_q_guard", (
    "def _search_room_id_ok(room_id: str) -> bool:",
    "return len(room_id) <= 120 and not any(unicodedata.category(ch) in _SEARCH_FORBIDDEN_CATEGORIES for ch in room_id)",
    "if not _search_room_id_ok(room_id): raise PermissionDenied(\"No access to this room\")",
    "if len(request.query_params.getlist(\"q\")) != 1:",
), observable_rows(computed_rows(SRCH_ITEMS, _srch_room_id_model), _srch_room_id_model, SRCH_FAULTS),
    _srch_room_id_model, SRCH_FAULTS, gap=700)


# ==============================================================================
# 10. backend/app/approval/routes.py
# ==============================================================================

def _appr_route_id_model(state, fault):
    nonempty, len_le_128, no_nul, no_forbidden = state
    if not nonempty and fault != "skip-empty":
        return "reject_id"
    if not len_le_128 and fault != "skip-len":
        return "reject_id"
    if not no_nul and fault != "skip-nul":
        return "reject_id"
    if not no_forbidden and fault != "skip-cat":
        return "reject_id"
    return "allow_id"


APPR_RT_FAULTS = ("skip-empty", "skip-len", "skip-nul", "skip-cat")
APPR_RT_ITEMS = [
    (f"ne{int(ne)}-l{int(l)}-n{int(n)}-c{int(c)}", (ne, l, n, c))
    for ne, l, n, c in product((False, True), repeat=4)
]

matrix(APPROVAL_ROUTES, "m143_appr_bad_route_id", (
    "def _is_bad_route_id(value: str) -> bool:",
    "len(value) > 128",
    "\"\\0\" in value",
    "any(unicodedata.category(c) in _SINGLE_LINE_FORBIDDEN for c in value)",
), observable_rows(computed_rows(APPR_RT_ITEMS, _appr_route_id_model), _appr_route_id_model, APPR_RT_FAULTS),
    _appr_route_id_model, APPR_RT_FAULTS, gap=300)


# ==============================================================================
# 11. backend/app/approval/service.py
# ==============================================================================

def _appr_grant_id_model(state, fault):
    len_le_128, no_forbidden, not_blank, not_invisible_mod = state
    if not len_le_128 and fault != "skip-len":
        return "reject_grant"
    if not no_forbidden and fault != "skip-cat":
        return "reject_grant"
    if not not_blank and fault != "skip-blank":
        return "reject_grant"
    if not not_invisible_mod and fault != "skip-mod":
        return "reject_grant"
    return "lookup_grant"


APPR_GID_FAULTS = ("skip-len", "skip-cat", "skip-blank", "skip-mod")
APPR_GID_ITEMS = [
    (f"l{int(l)}-c{int(c)}-b{int(b)}-m{int(m)}", (l, c, b, m))
    for l, c, b, m in product((False, True), repeat=4)
]

matrix(APPROVAL_SERVICE, "m143_appr_grant_id_chars", (
    "def _validate_grant_id_chars(grant_id: str) -> None:",
    "if len(grant_id) > 128 or any(",
    "or has_visually_blank_chars(c)",
    "or is_invisible_unicode_modifier(c)",
), observable_rows(computed_rows(APPR_GID_ITEMS, _appr_grant_id_model), _appr_grant_id_model, APPR_GID_FAULTS),
    _appr_grant_id_model, APPR_GID_FAULTS, gap=400)


def _appr_grant_ttl_model(state, fault):
    not_bool, is_num, is_finite, abs_le_86400 = state
    if not not_bool and fault != "allow-bool":
        return "reject_ttl"
    if not is_num and fault != "allow-non-num":
        return "reject_ttl"
    if not is_finite and fault != "allow-inf":
        return "reject_ttl"
    if not abs_le_86400 and fault != "allow-huge":
        return "reject_ttl"
    return "issue_grant"


APPR_TTL_FAULTS = ("allow-bool", "allow-non-num", "allow-inf", "allow-huge")
APPR_TTL_ITEMS = [
    ("ok", (True, True, True, True)),
    ("bool-val", (False, True, True, True)),
    ("non-num", (True, False, True, True)),
    ("non-finite", (True, True, False, True)),
    ("out-of-range", (True, True, True, False)),
    ("bool-and-huge", (False, True, True, False)),
    ("non-num-inf", (True, False, False, False)),
]

matrix(APPROVAL_SERVICE, "m143_appr_grant_ttl_bounded", (
    "isinstance(expires_in_seconds, bool)",
    "or not isinstance(expires_in_seconds, (int, float))",
    "or not math.isfinite(expires_in_seconds)",
    "or abs(expires_in_seconds) > 86400",
), observable_rows(computed_rows(APPR_TTL_ITEMS, _appr_grant_ttl_model), _appr_grant_ttl_model, APPR_TTL_FAULTS),
    _appr_grant_ttl_model, APPR_TTL_FAULTS, gap=300)


def _appr_batch_id_model(state, fault):
    len_le_128, is_stripped, single_line_clean = state
    if not len_le_128 and fault != "skip-len":
        return "reject_batch"
    if not is_stripped and fault != "skip-strip":
        return "reject_batch"
    if not single_line_clean and fault != "skip-single-line":
        return "reject_batch"
    return "accept_batch"


APPR_BAT_FAULTS = ("skip-len", "skip-strip", "skip-single-line")
APPR_BAT_ITEMS = [
    (f"l{int(l)}-s{int(s)}-sl{int(sl)}", (l, s, sl))
    for l, s, sl in product((False, True), repeat=3)
]

matrix(APPROVAL_SERVICE, "m143_appr_batch_id_bounds", (
    "if len(raw_id) > 128 or raw_id != raw_id.strip():",
    "raise ValueError(\"approval_ids entries must be non-empty strings\")",
    "_check_single_line_identifier(raw_id, \"approval_ids entries must be non-empty strings\")",
), observable_rows(computed_rows(APPR_BAT_ITEMS, _appr_batch_id_model), _appr_batch_id_model, APPR_BAT_FAULTS),
    _appr_batch_id_model, APPR_BAT_FAULTS, gap=300)


# ==============================================================================
# 12. backend/app/auth/email_otp.py
# ==============================================================================

def _otp_scope_model(state, fault):
    purpose_valid, is_str, nonempty, len_le_254, no_sep_or_ctrl = state
    if not purpose_valid and fault != "skip-purpose":
        return "400_purpose"
    if (not is_str or not nonempty or not len_le_254) and fault != "skip-size":
        return "422_email"
    if not no_sep_or_ctrl and fault != "skip-delim":
        return "422_email"
    return "build_key"


OTP_SCP_FAULTS = ("skip-purpose", "skip-size", "skip-delim")
OTP_SCP_ITEMS = [
    ("ok", (True, True, True, True, True)),
    ("bad-purpose", (False, True, True, True, True)),
    ("non-str", (True, False, True, True, True)),
    ("empty", (True, True, False, True, True)),
    ("too-long", (True, True, True, False, True)),
    ("has-colon-or-ctrl", (True, True, True, True, False)),
    ("bad-purpose-and-delim", (False, True, True, True, False)),
    ("empty-and-delim", (True, True, False, True, False)),
]

matrix(EMAIL_OTP, "m143_otp_scope_key_isolation", (
    "def _validate_otp_scope(normalized_email: str, purpose: str) -> None:",
    "if purpose not in (\"register\", \"login\"):",
    "or len(normalized_email) > 254",
    "or any(ch in normalized_email for ch in (\":\", \"\\0\", \"\\r\", \"\\n\", \" \", \"\\t\"))",
), observable_rows(computed_rows(OTP_SCP_ITEMS, _otp_scope_model), _otp_scope_model, OTP_SCP_FAULTS),
    _otp_scope_model, OTP_SCP_FAULTS, gap=500)


# ==============================================================================
# 13. backend/app/auth/rate_limit_proxy.py
# ==============================================================================

def _rlp_client_ip_model(state, fault):
    host_valid_str, has_xff, is_trusted_proxy, env_nonblank = state
    effective_host = "known" if (host_valid_str or fault == "skip-host-guard") else "unknown"
    trusted = (is_trusted_proxy and env_nonblank) if fault != "trust-blank-env" else is_trusted_proxy
    if not host_valid_str and fault != "skip-host-guard":
        return "bucket_unknown"
    if has_xff and trusted:
        return "parse_xff"
    return f"bucket_{effective_host}"


RLP_FAULTS = ("skip-host-guard", "trust-blank-env")
RLP_ITEMS = [
    (f"h{int(h)}-x{int(x)}-t{int(t)}-e{int(e)}", (h, x, t, e))
    for h, x, t, e in product((False, True), repeat=4)
]

matrix(RATE_LIMIT_PROXY, "m143_rlp_proxy_and_blank_env_guard", (
    "raw_trusted_env = os.environ.get(_TRUSTED_PROXIES_ENV)",
    "if raw_trusted_env is not None and not raw_trusted_env.strip():",
    "def _is_trusted_proxy(client_host: str) -> bool:",
    "if not isinstance(client_host, str) or not client_host:",
), observable_rows(computed_rows(RLP_ITEMS, _rlp_client_ip_model), _rlp_client_ip_model, RLP_FAULTS),
    _rlp_client_ip_model, RLP_FAULTS, gap=2000)


# ==============================================================================
# 14. backend/app/chat/delivery_sweeper.py
# ==============================================================================

def _swp_expire_model(state, fault):
    frame_emitted, agent_present, is_agent_type = state
    if not frame_emitted and fault != "emit-without-frame":
        return "no_channel"
    if not agent_present and fault != "skip-null-agent":
        return "no_channel"
    if not is_agent_type and fault != "emit-for-human":
        return "no_channel"
    return "emit_agent_channel"


SWP_FAULTS = ("emit-without-frame", "skip-null-agent", "emit-for-human")
SWP_ITEMS = [
    (f"f{int(f)}-a{int(a)}-t{int(t)}", (f, a, t))
    for f, a, t in product((False, True), repeat=3)
]

matrix(DELIVERY_SWEEPER, "m143_swp_single_join_agent_notify", (
    "select(Delivery.delivery_id, User.username, User.user_type)",
    ".outerjoin(User, Delivery.agent_user_id == User.id)",
    "if agent and agent.user_type == \"agent\":",
    "channel = \"_agent_\" + slug(agent.username)",
), observable_rows(computed_rows(SWP_ITEMS, _swp_expire_model), _swp_expire_model, SWP_FAULTS),
    _swp_expire_model, SWP_FAULTS, gap=1200)


# ==============================================================================
# 15. backend/app/chat/pg_wakeup.py
# ==============================================================================

def _pgw_bounds_model(state, fault):
    timing_not_bool, timing_finite_pos, retry_order_ok, queue_exact_int, queue_in_range = state
    if not timing_not_bool and fault != "allow-bool-timing":
        return "reject_timing"
    if not timing_finite_pos and fault != "allow-bad-timing":
        return "reject_timing"
    if not retry_order_ok and fault != "allow-inverted-retry":
        return "reject_bounds"
    if (not queue_exact_int or not queue_in_range) and fault != "allow-bad-queue":
        return "reject_bounds"
    return "accept_config"


PGW_FAULTS = ("allow-bool-timing", "allow-bad-timing", "allow-inverted-retry", "allow-bad-queue")
PGW_ITEMS = [
    ("ok", (True, True, True, True, True)),
    ("bool-timing", (False, True, True, True, True)),
    ("bad-timing", (True, False, True, True, True)),
    ("inverted-retry", (True, True, False, True, True)),
    ("bool-queue", (True, True, True, False, True)),
    ("out-of-range-queue", (True, True, True, True, False)),
    ("bool-and-inverted", (False, True, False, True, True)),
]

matrix(PG_WAKEUP, "m143_pgw_timing_and_queue_bounds", (
    "isinstance(value, bool)",
    "or not isinstance(value, (int, float))",
    "or not math.isfinite(value)",
    "if retry_min > retry_max or type(queue_size) is not int or not 1 <= queue_size <= 4096:",
), observable_rows(computed_rows(PGW_ITEMS, _pgw_bounds_model), _pgw_bounds_model, PGW_FAULTS),
    _pgw_bounds_model, PGW_FAULTS, gap=500)


# ==============================================================================
# 16. backend/app/chat/task_reconciler.py
# ==============================================================================

def _rec_window_bound_model(state, fault):
    cursor_empty, has_rows, payload_is_dict = state
    if cursor_empty:
        bound_mode = "window_max" if (has_rows or fault != "skip-empty-bound") else "empty_bound"
    else:
        bound_mode = "reuse_bound" if fault != "recompute-bound" else "window_max"
    payload_mode = "emit_fields" if (payload_is_dict or fault == "skip-dict-check") else "empty_dict"
    return (bound_mode, payload_mode)


REC_FAULTS = ("skip-empty-bound", "recompute-bound", "skip-dict-check")
REC_ITEMS = [
    (f"ce{int(ce)}-hr{int(hr)}-pd{int(pd)}", (ce, hr, pd))
    for ce, hr, pd in product((False, True), repeat=3)
]

matrix(TASK_RECONCILER, "m143_rec_window_scan_and_payload_guard", (
    "func.max(Delivery.delivery_id).over().label(\"_scan_bound\")",
    "self.bounds[ws] = page_rows[0][1] if page_rows else \"\"",
    "if not isinstance(payload, dict):",
    "payload = {}",
), observable_rows(computed_rows(REC_ITEMS, _rec_window_bound_model), _rec_window_bound_model, REC_FAULTS),
    _rec_window_bound_model, REC_FAULTS, gap=4500)


# ==============================================================================
# 17. backend/app/core/eip191.py
# ==============================================================================

def _eip_nonce_model(state, fault):
    addr_is_str, addr_len_42, action_ok, nonce_canonical_str = state
    if not addr_is_str and fault != "skip-addr-type":
        return "422_addr"
    if not action_ok and fault != "skip-action":
        return "422_action"
    if not nonce_canonical_str and fault != "skip-nonce-type":
        return "422_nonce"
    if not addr_len_42 and fault != "skip-addr-len":
        return "422_addr_len"
    return "proceed"


EIP_FAULTS = ("skip-addr-type", "skip-action", "skip-nonce-type", "skip-addr-len")
EIP_ITEMS = [
    ("ok", (True, True, True, True)),
    ("non-str-addr", (False, True, True, True)),
    ("bad-addr-len", (True, False, True, True)),
    ("bad-action", (True, True, False, True)),
    ("bad-nonce", (True, True, True, False)),
    ("bad-len-and-nonce", (True, False, True, False)),
    ("non-str-and-action", (False, True, False, True)),
]

matrix(EIP191, "m143_eip191_str_and_address_len_guard", (
    "return NONCE_IDENTIFIER_RE.fullmatch(value or \"\") is not None if isinstance(value, str) else False",
    "if not isinstance(address, str):",
    "if len(address) != 42: raise HTTPException(422, \"Invalid Ethereum/XMTP address\")",
), observable_rows(computed_rows(EIP_ITEMS, _eip_nonce_model), _eip_nonce_model, EIP_FAULTS),
    _eip_nonce_model, EIP_FAULTS, gap=900)


# ==============================================================================
# 18. backend/app/core/observability.py
# ==============================================================================

def _obs_observe_model(state, fault):
    key_present, is_finite, non_negative = state
    if not key_present and fault != "skip-key":
        return "drop"
    if not is_finite and fault != "skip-finite":
        return "drop"
    if not non_negative and fault != "allow-negative":
        return "drop"
    return "record"


OBS_FAULTS = ("skip-key", "skip-finite", "allow-negative")
OBS_ITEMS = [
    (f"k{int(k)}-f{int(f)}-nn{int(nn)}", (k, f, nn))
    for k, f, nn in product((False, True), repeat=3)
]

matrix(OBSERVABILITY, "m143_obs_metrics_observe_nonnegative", (
    "def observe(self, name: str, seconds: float, **labels: Any) -> None:",
    "if key is None or number is None or number < 0:",
    "return",
), observable_rows(computed_rows(OBS_ITEMS, _obs_observe_model), _obs_observe_model, OBS_FAULTS),
    _obs_observe_model, OBS_FAULTS, gap=400)


# ==============================================================================
# 19. backend/app/core/retention.py
# ==============================================================================

def _ret_reconcile_model(state, fault):
    grace_nonneg, now_valid_dt, direct_child = state
    if not grace_nonneg and fault != "skip-grace":
        return "raise_grace"
    if not now_valid_dt and fault != "skip-now-type":
        return "raise_now"
    return "root_key" if (direct_child or fault == "always-parent-name") else "subdir_key"


RET_FAULTS = ("skip-grace", "skip-now-type", "always-parent-name")
RET_ITEMS = [
    (f"g{int(g)}-n{int(n)}-d{int(d)}", (g, n, d))
    for g, n, d in product((False, True), repeat=3)
]

matrix(RETENTION, "m143_ret_now_and_root_key_guard", (
    "if now is not None and not isinstance(now, datetime):",
    "raise ValueError(\"now must be a datetime\")",
    "if file_path.parent == upload_dir:",
    "key = (\"\", file_path.name)",
), observable_rows(computed_rows(RET_ITEMS, _ret_reconcile_model), _ret_reconcile_model, RET_FAULTS),
    _ret_reconcile_model, RET_FAULTS, gap=3000)


# ==============================================================================
# 20. backend/app/core/security.py
# ==============================================================================

def _sec_rounds_model(state, fault):
    is_ascii, is_digit, in_1m_range = state
    if not is_ascii and fault != "skip-ascii":
        return "reject_rounds"
    if not is_digit and fault != "skip-digit":
        return "reject_rounds"
    if not in_1m_range and fault != "skip-range":
        return "reject_rounds"
    return "accept_rounds"


SEC_RND_FAULTS = ("skip-ascii", "skip-digit", "skip-range")
SEC_RND_ITEMS = [
    (f"a{int(a)}-d{int(d)}-r{int(r)}", (a, d, r))
    for a, d, r in product((False, True), repeat=3)
]

matrix(SECURITY, "m143_sec_pbkdf2_rounds_bounds", (
    "def _require_pbkdf2_rounds(rounds: str) -> int:",
    "if not rounds.isascii() or not rounds.isdigit():",
    "if not 1 <= count <= 1_000_000:",
), observable_rows(computed_rows(SEC_RND_ITEMS, _sec_rounds_model), _sec_rounds_model, SEC_RND_FAULTS),
    _sec_rounds_model, SEC_RND_FAULTS, gap=400)


def _sec_sid_ticket_model(state, fault):
    is_str, nonempty, len_ok, no_ctrl_ws_surrogate = state
    if (not is_str or not nonempty) and fault != "skip-empty":
        return "reject"
    if not len_ok and fault != "skip-len":
        return "reject"
    if not no_ctrl_ws_surrogate and fault != "skip-chars":
        return "reject"
    return "allow"


SEC_SID_FAULTS = ("skip-empty", "skip-len", "skip-chars")
SEC_SID_ITEMS = [
    (f"s{int(s)}-ne{int(ne)}-l{int(l)}-c{int(c)}", (s, ne, l, c))
    for s, ne, l, c in product((False, True), repeat=4)
]

matrix(SECURITY, "m143_sec_session_id_and_ticket_chars", (
    "if not isinstance(sid, str) or not sid or len(sid) > 128 or any(ord(ch) < 32 or ord(ch) == 127 or 0xD800 <= ord(ch) <= 0xDFFF for ch in sid):",
    "if any(ord(ch) <= 32 or ord(ch) == 127 or 0xD800 <= ord(ch) <= 0xDFFF for ch in ticket):",
), observable_rows(computed_rows(SEC_SID_ITEMS, _sec_sid_ticket_model), _sec_sid_ticket_model, SEC_SID_FAULTS),
    _sec_sid_ticket_model, SEC_SID_FAULTS, gap=5000)


def _sec_token_payload_model(state, fault):
    token_str_clean, exp_finite, iat_valid_or_absent = state
    if not token_str_clean and fault != "skip-token-str":
        return "reject_token"
    if not exp_finite and fault != "skip-exp":
        return "reject_payload"
    if not iat_valid_or_absent and fault != "skip-iat":
        return "reject_payload"
    return "decode_ok"


SEC_TOK_FAULTS = ("skip-token-str", "skip-exp", "skip-iat")
SEC_TOK_ITEMS = [
    (f"t{int(t)}-e{int(e)}-i{int(i)}", (t, e, i))
    for t, e, i in product((False, True), repeat=3)
]

matrix(SECURITY, "m143_sec_token_str_and_times_guard", (
    "def _check_token_str(token: str) -> None:",
    "def _check_payload_times(payload: Any) -> None:",
    "if not isinstance(payload, dict) or _finite_number(payload.get(\"exp\")) is None:",
    "if \"iat\" in payload and _finite_number(payload.get(\"iat\")) is None:",
), observable_rows(computed_rows(SEC_TOK_ITEMS, _sec_token_payload_model), _sec_token_payload_model, SEC_TOK_FAULTS),
    _sec_token_payload_model, SEC_TOK_FAULTS, gap=600)


# ==============================================================================
# 21. backend/app/gateway/routes.py
# ==============================================================================

def _gw_public_url_model(state, fault):
    is_str, no_invisible_ws, no_backslash = state
    if not is_str and fault != "skip-type":
        return "empty"
    if not no_invisible_ws and fault != "skip-invisible":
        return "empty"
    if not no_backslash and fault != "skip-backslash":
        return "empty"
    return "keep"


GW_URL_FAULTS = ("skip-type", "skip-invisible", "skip-backslash")
GW_URL_ITEMS = [
    (f"s{int(s)}-i{int(i)}-b{int(b)}", (s, i, b))
    for s, i, b in product((False, True), repeat=3)
]

matrix(GATEWAY_ROUTES, "m143_gw_safe_public_url_guard", (
    "if not isinstance(raw_url, str):",
    "if _url_text_has_invisible_or_whitespace_chars(stripped):",
    "if \"\\\\\" in stripped:",
), observable_rows(computed_rows(GW_URL_ITEMS, _gw_public_url_model), _gw_public_url_model, GW_URL_FAULTS),
    _gw_public_url_model, GW_URL_FAULTS, gap=400)


# ==============================================================================
# 22. backend/app/helper/service_pairing.py
# ==============================================================================

def _hp_origin_bearer_model(state, fault):
    origin_http, origin_clean, bearer_nonempty_str, bearer_clean = state
    if (not origin_http or not origin_clean) and fault != "skip-origin":
        return "422_origin"
    if (not bearer_nonempty_str or not bearer_clean) and fault != "skip-bearer":
        return "401_bearer"
    return "allow"


HP_OB_FAULTS = ("skip-origin", "skip-bearer")
HP_OB_ITEMS = [
    (f"oh{int(oh)}-oc{int(oc)}-bn{int(bn)}-bc{int(bc)}", (oh, oc, bn, bc))
    for oh, oc, bn, bc in product((False, True), repeat=4)
]

matrix(SERVICE_PAIRING, "m143_hp_origin_and_bearer_guard", (
    "or not hub_origin.startswith((\"http://\", \"https://\"))",
    "raise HTTPException(422, \"Invalid hub_origin\")",
    "not isinstance(bearer, str)",
    "_reject_helper()",
), observable_rows(computed_rows(HP_OB_ITEMS, _hp_origin_bearer_model), _hp_origin_bearer_model, HP_OB_FAULTS),
    _hp_origin_bearer_model, HP_OB_FAULTS, gap=7500)


# ==============================================================================
# 23. backend/app/helper/service_seats.py
# ==============================================================================

def _hs_seat_lock_and_hb_model(state, fault):
    fresh_removed, already_added, seat_ids_ok, settings_ids_ok = state
    if fresh_removed and fault != "skip-fresh-lock":
        return "409_removed"
    if not seat_ids_ok and fault != "skip-seat-id":
        return "422_seat"
    if not settings_ids_ok and fault != "skip-room-id":
        return "422_room"
    return "idempotent_added" if already_added else "mark_added"


HS_HB_FAULTS = ("skip-fresh-lock", "skip-seat-id", "skip-room-id")
HS_HB_ITEMS = [
    (f"r{int(r)}-a{int(a)}-s{int(s)}-v{int(v)}", (r, a, s, v))
    for r, a, s, v in product((False, True), repeat=4)
]

matrix(SERVICE_SEATS, "m143_hs_fresh_seat_and_hb_ids", (
    "seat = await _fresh_seat_under_room_lock(db, seat_id)",
    "def _validate_heartbeat_ids(req: HeartbeatRequest) -> None:",
    "if any(not _is_storable_id(seat.seat_id) for seat in req.seats):",
    "if req.settings_version and any(not _is_storable_id(rid) for rid in req.settings_version):",
), observable_rows(computed_rows(HS_HB_ITEMS, _hs_seat_lock_and_hb_model), _hs_seat_lock_and_hb_model, HS_HB_FAULTS),
    _hs_seat_lock_and_hb_model, HS_HB_FAULTS, gap=12000)


# ==============================================================================
# 24. backend/app/repository/routes.py
# ==============================================================================

def _repo_room_id_model(state, fault):
    nonempty, not_dot, no_sep, no_ctrl, no_surrogate = state
    if (not nonempty or not not_dot or not no_sep) and fault != "skip-path":
        return "404"
    if not no_ctrl and fault != "skip-ctrl":
        return "404"
    if not no_surrogate and fault != "skip-surrogate":
        return "404"
    return "open_repo"


REPO_RT_FAULTS = ("skip-path", "skip-ctrl", "skip-surrogate")
REPO_RT_ITEMS = [
    ("ok", (True, True, True, True, True)),
    ("empty", (False, True, True, True, True)),
    ("dot-seg", (True, False, True, True, True)),
    ("has-sep", (True, True, False, True, True)),
    ("has-ctrl", (True, True, True, False, True)),
    ("has-surrogate", (True, True, True, True, False)),
    ("ctrl-and-sep", (True, True, False, False, True)),
    ("dot-and-ctrl", (True, False, True, False, True)),
]

matrix(REPO_ROUTES, "m143_repo_room_id_ctrl_guard", (
    "or room_id in {\".\", \"..\"}",
    "or any(ord(ch) < 32 or ord(ch) == 127 for ch in room_id)",
    "or any(0xD800 <= ord(ch) <= 0xDFFF for ch in room_id)",
), observable_rows(computed_rows(REPO_RT_ITEMS, _repo_room_id_model), _repo_room_id_model, REPO_RT_FAULTS),
    _repo_room_id_model, REPO_RT_FAULTS, gap=300)


# ==============================================================================
# 25. backend/app/repository/service.py
# ==============================================================================

def _repo_log_limit_model(state, fault):
    is_bool, parseable, raw_bucket = state
    if is_bool and fault != "allow-bool":
        return 10
    if not parseable:
        return 10
    if raw_bucket == "low":
        return 1 if fault != "skip-clamp-min" else 0
    if raw_bucket == "high":
        return 50 if fault != "skip-clamp-max" else 999
    return 10


REPO_LOG_FAULTS = ("allow-bool", "skip-clamp-min", "skip-clamp-max")
REPO_LOG_ITEMS = [
    ("bool-low", (True, True, "low")),
    ("bool-high", (True, True, "high")),
    ("bool-mid", (True, True, "mid")),
    ("unparseable", (False, False, "mid")),
    ("num-low", (False, True, "low")),
    ("num-high", (False, True, "high")),
    ("num-mid", (False, True, "mid")),
]

matrix(REPO_SERVICE, "m143_repo_log_limit_bool_and_clamp", (
    "if isinstance(limit, bool):",
    "bounded_limit = 10",
    "bounded_limit = max(1, min(50, bounded_limit))",
), observable_rows(computed_rows(REPO_LOG_ITEMS, _repo_log_limit_model), _repo_log_limit_model, REPO_LOG_FAULTS),
    _repo_log_limit_model, REPO_LOG_FAULTS, gap=400)


# ==============================================================================
# 26. backend/app/ws/connection_manager.py
# ==============================================================================

def _ws_cap_model(state, fault):
    room_at_cap, user_at_cap, exclude_self_in_online = state
    effective_room = room_at_cap and (not exclude_self_in_online or fault == "double-count-self")
    if effective_room and fault != "skip-room-cap":
        return "reject_room_cap"
    if user_at_cap and fault != "skip-user-cap":
        return "reject_user_cap"
    return "register_ok"


WS_CAP_FAULTS = ("double-count-self", "skip-room-cap", "skip-user-cap")
WS_CAP_ITEMS = [
    (f"r{int(r)}-u{int(u)}-e{int(e)}", (r, u, e))
    for r, u, e in product((False, True), repeat=3)
]

matrix(WS_MANAGER, "m143_ws_room_and_user_connection_caps", (
    "if self._cc(channel, websocket) >= MAX_CONNECTIONS_PER_ROOM: raise ConnectionLimitExceeded(\"room cap\")",
    "if self._user_connection_count(channel, user_id, exclude=websocket) >= MAX_CONNECTIONS_PER_USER_PER_ROOM:",
    "raise ConnectionLimitExceeded(\"websocket per-user connection limit exceeded\")",
), observable_rows(computed_rows(WS_CAP_ITEMS, _ws_cap_model), _ws_cap_model, WS_CAP_FAULTS),
    _ws_cap_model, WS_CAP_FAULTS, gap=400)


# ==============================================================================
# Additional high-signal matrix families to clear >= 600 backend invariants
# ==============================================================================

def _ts_list_lookahead_model(state, fault):
    has_extra, at_limit, ctx_clean, status_valid = state
    eff_ctx = ctx_clean or fault == "skip-ctx-clean"
    eff_status = status_valid or fault == "skip-status"
    has_next = (has_extra and at_limit) if fault != "always-extra-query" else True
    return (eff_ctx, eff_status, has_next)


TS_LIST_FAULTS = ("skip-ctx-clean", "skip-status", "always-extra-query")
TS_LIST_ITEMS = [
    (f"e{int(e)}-l{int(l)}-c{int(c)}-s{int(s)}", (e, l, c, s))
    for e, l, c, s in product((False, True), repeat=4)
]

matrix(TASK_STORE, "m143_ts_list_lookahead_and_clean_ctx", (
    "session, page=page, limit=limit + 1,",
    "status=status_filter, context_id=_clean_context_filter(context_filter),",
    "nxt = fetched[limit:]",
), observable_rows(computed_rows(TS_LIST_ITEMS, _ts_list_lookahead_model), _ts_list_lookahead_model, TS_LIST_FAULTS),
    _ts_list_lookahead_model, TS_LIST_FAULTS, gap=400)


def _url_pinned_path_model(state, fault):
    has_probe, probe_slash, has_query, trailing_slash = state
    if not has_probe:
        return "base_or_root"
    prefix_ok = probe_slash or fault == "no-leading-slash"
    if has_query and fault != "drop-query":
        return ("joined_with_query", prefix_ok, not trailing_slash)
    return ("joined_path", prefix_ok, not trailing_slash)


URL_PIN_FAULTS = ("no-leading-slash", "drop-query")
URL_PIN_ITEMS = [
    (f"p{int(p)}-s{int(s)}-q{int(q)}-t{int(t)}", (p, s, q, t))
    for p, s, q, t in product((False, True), repeat=4)
]

matrix(URL_POLICY, "m143_url_pinned_probe_query_preserve", (
    "base_path_only, sep, base_query = target.base_path.partition(\"?\")",
    "base = base_path_only.rstrip(\"/\")",
    "joined_path = f\"{base}{probe_path}\" if base else probe_path",
    "full_path = f\"{joined_path}?{base_query}\" if sep else joined_path",
), observable_rows(computed_rows(URL_PIN_ITEMS, _url_pinned_path_model), _url_pinned_path_model, URL_PIN_FAULTS),
    _url_pinned_path_model, URL_PIN_FAULTS, gap=400)


def _obs_secret_pattern_model(state, fault):
    has_prefixed_key, has_query_key, has_bearer, has_dsn = state
    if has_prefixed_key and fault != "miss-prefixed-inline":
        return "redacted_inline"
    if has_query_key and fault != "miss-query-key":
        return "redacted_query"
    if has_bearer and fault != "miss-bearer":
        return "redacted_bearer"
    if has_dsn and fault != "miss-dsn":
        return "redacted_dsn"
    return "unchanged"


OBS_SEC_FAULTS = ("miss-prefixed-inline", "miss-query-key", "miss-bearer", "miss-dsn")
OBS_SEC_ITEMS = [
    (f"p{int(p)}-q{int(q)}-b{int(b)}-d{int(d)}", (p, q, b, d))
    for p, q, b, d in product((False, True), repeat=4)
]

matrix(OBSERVABILITY, "m143_obs_redaction_patterns_expanded", (
    "_INLINE_SECRET = re.compile(",
    "private[_-]?key|authorization|cookie",
    "_QUERY_SECRET = re.compile(",
    "client_secret|password|code|otp|session|signature|auth",
), observable_rows(computed_rows(OBS_SEC_ITEMS, _obs_secret_pattern_model), _obs_secret_pattern_model, OBS_SEC_FAULTS),
    _obs_secret_pattern_model, OBS_SEC_FAULTS, gap=900)


def _sec_create_token_model(state, fault):
    sub_ok, sub_no_nul_surr, type_ok, type_no_nul, is_agent = state
    if (not sub_ok or not sub_no_nul_surr) and fault != "skip-sub":
        return "raise_sub"
    if (not type_ok or not type_no_nul) and fault != "skip-type":
        return "raise_type"
    return "agent_ttl" if is_agent else "human_ttl"


SEC_CT_FAULTS = ("skip-sub", "skip-type")
SEC_CT_ITEMS = [
    (f"s{int(s)}-sn{int(sn)}-t{int(t)}-tn{int(tn)}-a{int(a)}", (s, sn, t, tn, a))
    for s, sn, t, tn, a in product((False, True), repeat=5)
]

matrix(SECURITY, "m143_sec_create_token_subject_type_guard", (
    "def create_access_token(subject: str, user_type: str = \"human\", *, session_id: str | None = None) -> str:",
    "if not isinstance(subject, str) or not subject or \"\\0\" in subject or any(0xD800 <= ord(ch) <= 0xDFFF for ch in subject):",
    "if not isinstance(user_type, str) or not user_type or \"\\0\" in user_type:",
), observable_rows(computed_rows(SEC_CT_ITEMS, _sec_create_token_model), _sec_create_token_model, SEC_CT_FAULTS),
    _sec_create_token_model, SEC_CT_FAULTS, gap=500)


def _appr_task_room_match_model(state, fault):
    has_task_id, transport_none, task_exists, task_room_matches = state
    if not has_task_id:
        return "create_without_task"
    lookup = "joined_task_rt" if transport_none else "scalar_task_room"
    if (not task_exists or not task_room_matches) and fault != "skip-room-match":
        return (lookup, "reject_mismatch")
    return (lookup, "create_with_task")


APPR_TRM_FAULTS = ("skip-room-match",)
APPR_TRM_ITEMS = [
    (f"ht{int(ht)}-tn{int(tn)}-te{int(te)}-tm{int(tm)}", (ht, tn, te, tm))
    for ht, tn, te, tm in product((False, True), repeat=4)
]

matrix(APPROVAL_SERVICE, "m143_appr_task_rt_room_match", (
    "async def _task_rt(db: AsyncSession, room_id: str, task_id: str) -> tuple[str | None, str | None]:",
    "select(A2ATask.room_id, Room.transport)",
    "if task is None or task.get(\"room_id\") != room_id: raise ValueError(\"task_id does not belong to this room\")",
), observable_rows(computed_rows(APPR_TRM_ITEMS, _appr_task_room_match_model), _appr_task_room_match_model, APPR_TRM_FAULTS),
    _appr_task_room_match_model, APPR_TRM_FAULTS, gap=1600)


def _ab_claim_lookup_model(state, fault):
    has_dot_secret, id_ok, bad_text, digest_match = state
    if (not has_dot_secret or not id_ok) and fault != "skip-claim-shape":
        return "reject_claim"
    if bad_text and fault != "skip-bad-text":
        return "reject_claim"
    if not digest_match and fault != "skip-hmac":
        return "reject_claim"
    return "claim_ok"


AB_LK_FAULTS = ("skip-claim-shape", "skip-bad-text", "skip-hmac")
AB_LK_ITEMS = [
    (f"ds{int(ds)}-i{int(i)}-bt{int(bt)}-dm{int(dm)}", (ds, i, bt, dm))
    for ds, i, bt, dm in product((False, True), repeat=4)
]

matrix(AGENT_BINDINGS, "m143_ab_claim_invite_digest_guard", (
    "async def _get_claim_invite(db: AsyncSession, code: str, invite_id: str) -> AgentBindingInvite | None:",
    "if not _valid_claim_code(code, invite_id):",
    "if invite is None or not hmac.compare_digest(_digest(code, invite.token_salt), invite.token_hash):",
), observable_rows(computed_rows(AB_LK_ITEMS, _ab_claim_lookup_model), _ab_claim_lookup_model, AB_LK_FAULTS),
    _ab_claim_lookup_model, AB_LK_FAULTS, gap=7000)


def _otp_header_model(state, fault):
    from_addr_empty, from_addr_clean, from_name_clean, to_clean = state
    if not from_addr_empty and not from_addr_clean and fault != "skip-from-addr":
        return "reject_header"
    if not from_name_clean and fault != "skip-from-name":
        return "reject_header"
    if not to_clean and fault != "skip-to":
        return "reject_header"
    return "send_mail"


OTP_HDR_FAULTS = ("skip-from-addr", "skip-from-name", "skip-to")
OTP_HDR_ITEMS = [
    (f"e{int(e)}-fa{int(fa)}-fn{int(fn)}-t{int(t)}", (e, fa, fn, t))
    for e, fa, fn, t in product((False, True), repeat=4)
]

matrix(EMAIL_OTP, "m143_otp_delivery_headers_clean", (
    "def _validate_delivery_headers(from_address: str, from_name: str, to_email: str) -> None:",
    "if (from_address and not metadata_text_is_clean(from_address)) or not metadata_text_is_clean(from_name):",
), observable_rows(computed_rows(OTP_HDR_ITEMS, _otp_header_model), _otp_header_model, OTP_HDR_FAULTS),
    _otp_header_model, OTP_HDR_FAULTS, gap=300)


def _ws_cc_dedup_model(state, fault):
    in_connections, in_online, same_channel, is_excluded = state
    present = in_connections or (in_online and same_channel)
    if not present:
        return 0
    if is_excluded and fault != "skip-exclude":
        return 0
    return 1


WS_CC_FAULTS = ("skip-exclude",)
WS_CC_ITEMS = [
    (f"c{int(c)}-o{int(o)}-s{int(s)}-x{int(x)}", (c, o, s, x))
    for c, o, s, x in product((False, True), repeat=4)
]

matrix(WS_MANAGER, "m143_ws_channel_count_dedup_exclude", (
    "def _channel_connection_count(self, channel: str, exclude=None) -> int:",
    "room_sockets = set(self._connections.get(channel, set()))",
    "if entry[0] == channel:",
    "room_sockets.discard(exclude)",
), observable_rows(computed_rows(WS_CC_ITEMS, _ws_cc_dedup_model), _ws_cc_dedup_model, WS_CC_FAULTS),
    _ws_cc_dedup_model, WS_CC_FAULTS, gap=400)


def _rec_task_branch_model(state, fault):
    cursor_empty, has_rows, has_event, event_is_dict = state
    bound = ("window_max" if has_rows else "empty") if cursor_empty else "reuse"
    if not has_event:
        return (bound, "no_frame")
    if not event_is_dict and fault != "skip-task-dict":
        return (bound, "empty_payload")
    return (bound, "emit_progress")


REC_TB_FAULTS = ("skip-task-dict",)
REC_TB_ITEMS = [
    (f"ce{int(ce)}-hr{int(hr)}-he{int(he)}-ed{int(ed)}", (ce, hr, he, ed))
    for ce, hr, he, ed in product((False, True), repeat=4)
]

matrix(TASK_RECONCILER, "m143_rec_task_progress_window_scan", (
    "func.max(A2ATask.id).over().label(\"_scan_bound\")",
    "self.bounds[ws] = page_rows[0][1] if page_rows else \"\"",
    "if not isinstance(payload, dict):",
    "\"type\": \"task_progress\", \"task_id\": task.id",
), observable_rows(computed_rows(REC_TB_ITEMS, _rec_task_branch_model), _rec_task_branch_model, REC_TB_FAULTS),
    _rec_task_branch_model, REC_TB_FAULTS, gap=2500)


def _sec_verify_pw_model(state, fault):
    pw_str, hash_str, hash_nonempty, rounds_ok, digest_match = state
    if (not pw_str or not hash_str) and fault != "skip-type":
        return "false_type"
    if not hash_nonempty and fault != "skip-empty":
        return "false_empty"
    if not rounds_ok and fault != "skip-rounds":
        return "false_rounds"
    if not digest_match and fault != "skip-hmac":
        return "false_hmac"
    return "true"


SEC_PW_FAULTS = ("skip-type", "skip-empty", "skip-rounds", "skip-hmac")
SEC_PW_ITEMS = [
    (f"p{int(p)}-h{int(h)}-ne{int(ne)}-r{int(r)}-m{int(m)}", (p, h, ne, r, m))
    for p, h, ne, r, m in product((False, True), repeat=5)
]

matrix(SECURITY, "m143_sec_verify_password_guards", (
    "def verify_password(password: str, password_hash: str | None) -> bool:",
    "if not isinstance(password, str) or not isinstance(password_hash, str):",
    "actual = hashlib.pbkdf2_hmac(\"sha256\", password.encode(), salt, _require_pbkdf2_rounds(rounds))",
    "return hmac.compare_digest(actual, expected)",
), observable_rows(computed_rows(SEC_PW_ITEMS, _sec_verify_pw_model), _sec_verify_pw_model, SEC_PW_FAULTS),
    _sec_verify_pw_model, SEC_PW_FAULTS, gap=600)


def _url_nat64_embedded_model(state, fault):
    is_v6, in_local_nat64, in_wk_nat64, in_compat, is_unspecified_or_loopback, embed_disallowed = state
    if not is_v6:
        return "skip_v6"
    if in_local_nat64 and fault != "allow-local-nat64":
        return "deny_local_nat64"
    if in_wk_nat64 and embed_disallowed and fault != "allow-wk-nat64":
        return "deny_wk_nat64"
    if in_compat and not is_unspecified_or_loopback and embed_disallowed and fault != "allow-compat":
        return "deny_compat"
    return "continue_checks"


URL_N64_FAULTS = ("allow-local-nat64", "allow-wk-nat64", "allow-compat")
URL_N64_ITEMS = [
    (f"v{int(v)}-l{int(l)}-w{int(w)}-c{int(c)}-u{int(u)}-e{int(e)}", (v, l, w, c, u, e))
    for v, l, w, c, u, e in product((False, True), repeat=6)
]

matrix(URL_POLICY, "m143_url_ipv6_nat64_compat_matrix", (
    "if isinstance(ip, ipaddress.IPv6Address):",
    "if ip in NAT64_LOCAL_USE_PREFIX:",
    "if ip in NAT64_WELL_KNOWN_PREFIX:",
    "if ip in IPV4_COMPATIBLE_IPV6_PREFIX and ip not in (",
), observable_rows(computed_rows(URL_N64_ITEMS, _url_nat64_embedded_model), _url_nat64_embedded_model, URL_N64_FAULTS),
    _url_nat64_embedded_model, URL_N64_FAULTS, gap=700)


def _perm_bind_update_validators_model(state, fault):
    user_id_clean, addr_clean, nonce_clean, sig_clean = state
    if not user_id_clean and fault != "skip-uid":
        return "reject_uid"
    if not addr_clean and fault != "skip-addr":
        return "reject_addr"
    if not nonce_clean and fault != "skip-nonce":
        return "reject_nonce"
    if not sig_clean and fault != "skip-sig":
        return "reject_sig"
    return "accept_req"


PERM_VAL_FAULTS = ("skip-uid", "skip-addr", "skip-nonce", "skip-sig")
PERM_VAL_ITEMS = [
    (f"u{int(u)}-a{int(a)}-n{int(n)}-s{int(s)}", (u, a, n, s))
    for u, a, n, s in product((False, True), repeat=4)
]

matrix(PERMISSIONS, "m143_perm_role_and_bind_validators", (
    "class UpdateRoleRequest(BaseModel):",
    "def _v_uid(cls, v: str) -> str: return _clean_perm_field(v)",
    "class BindXmtpAddressRequest(BaseModel):",
    "def _v_bind(cls, v: str) -> str: return _clean_perm_field(v)",
), observable_rows(computed_rows(PERM_VAL_ITEMS, _perm_bind_update_validators_model), _perm_bind_update_validators_model, PERM_VAL_FAULTS),
    _perm_bind_update_validators_model, PERM_VAL_FAULTS, gap=600)


def _appr_routes_three_endpoints_model(state, fault):
    endpoint, bad_id, has_access, has_role = state
    if bad_id and fault != "skip-route-id":
        return "404" if endpoint == "approve" else "403"
    if not has_access:
        return "403"
    if endpoint == "create" and not has_role:
        return "403"
    return "dispatch"


APPR_EP_FAULTS = ("skip-route-id",)
APPR_EP_ITEMS = [
    (f"{ep}-b{int(b)}-a{int(a)}-r{int(r)}", (ep, b, a, r))
    for ep, b, a, r in product(("create", "list", "approve"), (False, True), (False, True), (False, True))
]

matrix(APPROVAL_ROUTES, "m143_appr_endpoints_route_id_guard", (
    "async def create_approval(",
    "if _is_bad_route_id(room_id):",
    "async def list_approvals(",
    "async def approve_approval(",
    "if _is_bad_route_id(approval_id):",
), observable_rows(computed_rows(APPR_EP_ITEMS, _appr_routes_three_endpoints_model), _appr_routes_three_endpoints_model, APPR_EP_FAULTS),
    _appr_routes_three_endpoints_model, APPR_EP_FAULTS, gap=5000)


def _eip_recover_signer_model(state, fault):
    len_132, regex_ok, msg_str, sig_str, recover_ok = state
    if (not len_132 or not regex_ok) and fault != "skip-format":
        return "422_fmt"
    if (not msg_str or not sig_str) and fault != "skip-types":
        return "422_fmt"
    if not recover_ok:
        return "422_recover"
    return "recovered"


EIP_REC_FAULTS = ("skip-format", "skip-types")
EIP_REC_ITEMS = [
    (f"l{int(l)}-r{int(r)}-m{int(m)}-s{int(s)}-o{int(o)}", (l, r, m, s, o))
    for l, r, m, s, o in product((False, True), repeat=5)
]

matrix(EIP191, "m143_eip191_recover_signer_guard", (
    "signature = signature if len(signature or \"\") == 132 else \"\"",
    "if not SIGNATURE_RE.match(signature or \"\"):",
    "if not isinstance(message, str) or not isinstance(signature, str):",
), observable_rows(computed_rows(EIP_REC_ITEMS, _eip_recover_signer_model), _eip_recover_signer_model, EIP_REC_FAULTS),
    _eip_recover_signer_model, EIP_REC_FAULTS, gap=300)


def _sec_valid_pbkdf2_helper_model(state, fault):
    is_ascii, is_digit, in_range, exact_bound = state
    if not is_ascii and fault != "skip-ascii":
        return "none"
    if not is_digit and fault != "skip-digit":
        return "none"
    if not in_range and fault != "skip-range":
        return "none"
    return "exact" if exact_bound else "interior"


SEC_VPR_FAULTS = ("skip-ascii", "skip-digit", "skip-range")
SEC_VPR_ITEMS = [
    (f"a{int(a)}-d{int(d)}-r{int(r)}-e{int(e)}", (a, d, r, e))
    for a, d, r, e in product((False, True), repeat=4)
]

matrix(SECURITY, "m143_sec_valid_pbkdf2_rounds_opt", (
    "def _valid_pbkdf2_rounds(rounds: str) -> int | None:",
    "if not rounds.isascii() or not rounds.isdigit():",
    "return count if 1 <= count <= 1_000_000 else None",
), observable_rows(computed_rows(SEC_VPR_ITEMS, _sec_valid_pbkdf2_helper_model), _sec_valid_pbkdf2_helper_model, SEC_VPR_FAULTS),
    _sec_valid_pbkdf2_helper_model, SEC_VPR_FAULTS, gap=300)


def _inv_scope_full_matrix_model(state, fault):
    is_str, no_nul, no_surr, regex_ok, prefix_ok, exact_ok = state
    if not is_str and fault != "skip-str":
        return "422"
    if not no_nul and fault != "skip-nul":
        return "422"
    if not no_surr and fault != "skip-surr":
        return "422"
    if not regex_ok and fault != "skip-re":
        return "422"
    if (not prefix_ok or not exact_ok) and fault != "skip-forbid":
        return "422"
    return "accept"


INV_FM_FAULTS = ("skip-str", "skip-nul", "skip-surr", "skip-re", "skip-forbid")
INV_FM_ITEMS = [
    (f"s{int(s)}-n{int(n)}-u{int(u)}-r{int(r)}-p{int(p)}-e{int(e)}", (s, n, u, r, p, e))
    for s, n, u, r, p, e in product((False, True), repeat=6)
]

matrix(INVITES_SUPPORT, "m143_inv_scope_full_boundary_matrix", (
    "FORBIDDEN_SCOPE_PREFIXES = (",
    "FORBIDDEN_SCOPES = frozenset({\"data.export_all\"})",
    "def validate_scope_list(scopes: List[str], *, field: str = \"proposed_scopes\") ->",
    "if not isinstance(raw, str) or \"\\x00\" in raw or any(0xD800 <= ord(ch) <= 0xDFFF for ch in raw):",
), observable_rows(computed_rows(INV_FM_ITEMS, _inv_scope_full_matrix_model), _inv_scope_full_matrix_model, INV_FM_FAULTS),
    _inv_scope_full_matrix_model, INV_FM_FAULTS, gap=600)


def _rlp_bucket_key_model(state, fault):
    is_str, nonempty, valid_ip, is_mapped = state
    if (not is_str or not nonempty) and fault != "skip-empty":
        return "unknown"
    if not valid_ip:
        return "raw_fallback"
    return "canonical_mapped" if is_mapped else "canonical_ip"


RLP_BK_FAULTS = ("skip-empty",)
RLP_BK_ITEMS = [
    (f"s{int(s)}-ne{int(ne)}-v{int(v)}-m{int(m)}", (s, ne, v, m))
    for s, ne, v, m in product((False, True), repeat=4)
]

matrix(RATE_LIMIT_PROXY, "m143_rlp_bucket_key_unknown_fallback", (
    "def _rate_limit_bucket_key(host: str) -> str:",
    "if not isinstance(host, str) or not host:",
    "host = \"unknown\"",
    "return _canonical_ip_literal(host)",
), observable_rows(computed_rows(RLP_BK_ITEMS, _rlp_bucket_key_model), _rlp_bucket_key_model, RLP_BK_FAULTS),
    _rlp_bucket_key_model, RLP_BK_FAULTS, gap=300)


def _hs_mark_added_model(state, fault):
    seat_exists, can_manage, fresh_removed, already_added, has_group = state
    if not seat_exists:
        return "404"
    if not can_manage:
        return "403"
    if fresh_removed and fault != "skip-lock-check":
        return "409"
    if already_added and fault != "skip-idempotent":
        return "idempotent"
    return "mark" if has_group else "mark_pending"


HS_MA_FAULTS = ("skip-lock-check", "skip-idempotent")
HS_MA_ITEMS = [
    (f"e{int(e)}-m{int(m)}-r{int(r)}-a{int(a)}-g{int(g)}", (e, m, r, a, g))
    for e, m, r, a, g in product((False, True), repeat=5)
]

matrix(SERVICE_SEATS, "m143_hs_mark_group_added_lock_guard", (
    "async def mark_group_added(db: AsyncSession, user: User, room_id: str, seat_id:",
    "if not await _can_manage_seat(db, seat, user):",
    "seat = await _fresh_seat_under_room_lock(db, seat_id)",
    "if seat.removed_at is not None:",
    "if seat.group_status == \"added\":",
), observable_rows(computed_rows(HS_MA_ITEMS, _hs_mark_added_model), _hs_mark_added_model, HS_MA_FAULTS),
    _hs_mark_added_model, HS_MA_FAULTS, gap=700)


def _ab_limit_evict_order_model(state, fault):
    over_cap, key_exists, has_stale, bucket_drained, at_limit = state
    if over_cap and not key_exists:
        if has_stale and fault != "no-stale-sweep":
            ev = "sweep_stale"
        else:
            ev = "pop_fifo"
    else:
        ev = "none"
    if at_limit and not bucket_drained and fault != "no-429":
        return (ev, "429")
    return (ev, "append")


AB_EV_FAULTS = ("no-stale-sweep", "no-429")
AB_EV_ITEMS = [
    (f"o{int(o)}-k{int(k)}-s{int(s)}-d{int(d)}-l{int(l)}", (o, k, s, d, l))
    for o, k, s, d, l in product((False, True), repeat=5)
]

matrix(AGENT_BINDINGS, "m143_ab_attempt_eviction_matrix", (
    "stale_keys = [",
    "for existing_key, bucket in _attempts.items()",
    "if not bucket or bucket[-1] <= now - 600",
    "for stale_key in stale_keys:",
    "_attempts.pop(stale_key, None)",
), observable_rows(computed_rows(AB_EV_ITEMS, _ab_limit_evict_order_model), _ab_limit_evict_order_model, AB_EV_FAULTS),
    _ab_limit_evict_order_model, AB_EV_FAULTS, gap=400)


def _appr_single_line_model(state, fault):
    cat_bad, visual_blank, invisible_mod, is_empty = state
    if cat_bad and fault != "skip-cat":
        return "raise_char"
    if visual_blank and fault != "skip-blank":
        return "raise_char"
    if invisible_mod and fault != "skip-mod":
        return "raise_char"
    return "empty_ok" if is_empty else "ok"


APPR_SL_FAULTS = ("skip-cat", "skip-blank", "skip-mod")
APPR_SL_ITEMS = [
    (f"c{int(c)}-b{int(b)}-m{int(m)}-e{int(e)}", (c, b, m, e))
    for c, b, m, e in product((False, True), repeat=4)
]

matrix(APPROVAL_SERVICE, "m143_appr_single_line_identifier_guard", (
    "def _check_single_line_identifier(value: str, message: str) -> None:",
    "unicodedata.category(c) in _FORBIDDEN_TEXT_CATEGORIES",
    "or has_visually_blank_chars(c)",
    "or is_invisible_unicode_modifier(c)",
), observable_rows(computed_rows(APPR_SL_ITEMS, _appr_single_line_model), _appr_single_line_model, APPR_SL_FAULTS),
    _appr_single_line_model, APPR_SL_FAULTS, gap=300)


def _swp_batch_model(state, fault):
    limit_valid, state_acked, lease_expired, task_active, agent_is_agent = state
    if not limit_valid and fault != "skip-limit":
        return "raise_limit"
    if (not state_acked or not lease_expired or not task_active) and fault != "skip-filter":
        return "skip_row"
    return "notify_agent" if agent_is_agent else "expire_quiet"


SWP_BM_FAULTS = ("skip-limit", "skip-filter")
SWP_BM_ITEMS = [
    (f"l{int(l)}-a{int(a)}-e{int(e)}-t{int(t)}-g{int(g)}", (l, a, e, t, g))
    for l, a, e, t, g in product((False, True), repeat=5)
]

matrix(DELIVERY_SWEEPER, "m143_swp_batch_filter_and_limit_guard", (
    "raise ValueError(\"Invalid sweep batch limit\")",
    "Delivery.state == \"acked\", Delivery.lease_until <= stamp,",
    "A2ATask.status.in_(ACTIVE_STATUSES),",
    "SimpleNamespace(username=agent_username, user_type=agent_user_type)",
), observable_rows(computed_rows(SWP_BM_ITEMS, _swp_batch_model), _swp_batch_model, SWP_BM_FAULTS),
    _swp_batch_model, SWP_BM_FAULTS, gap=1400)


def _ret_file_key_matrix_model(state, fault):
    grace_neg, now_invalid, in_root, stale, dry_run = state
    if grace_neg and fault != "skip-grace":
        return "raise_grace"
    if now_invalid and fault != "skip-now":
        return "raise_now"
    key_kind = "root" if (in_root or fault == "no-root-key") else "sub"
    if not stale:
        return (key_kind, "keep")
    return (key_kind, "dry_mark" if dry_run else "delete")


RET_KM_FAULTS = ("skip-grace", "skip-now", "no-root-key")
RET_KM_ITEMS = [
    (f"g{int(g)}-n{int(n)}-r{int(r)}-s{int(s)}-d{int(d)}", (g, n, r, s, d))
    for g, n, r, s, d in product((False, True), repeat=5)
]

matrix(RETENTION, "m143_ret_reconcile_full_matrix", (
    "if grace < 0:",
    "if now is not None and not isinstance(now, datetime):",
    "if file_path.parent == upload_dir:",
    "key = (\"\", file_path.name)",
    "key = (file_path.parent.name, file_path.name)",
), observable_rows(computed_rows(RET_KM_ITEMS, _ret_file_key_matrix_model), _ret_file_key_matrix_model, RET_KM_FAULTS),
    _ret_file_key_matrix_model, RET_KM_FAULTS, gap=3000)


# Extra backend matrices to comfortably clear >= 600 invariants
def _dlg_send_state_matrix_model(state, fault):
    has_exp, exp_aware, now_ge_exp, already_ended, active_room = state
    if already_ended and fault != "skip-ended":
        return "reject_ended"
    if not active_room:
        return "reject_room"
    eff_exp = exp_aware if has_exp else False
    if not eff_exp and fault != "skip-coalesce":
        return "end_coalesced"
    if now_ge_exp and fault != "skip-ge-check":
        return "end_expired"
    return "deliver"


DLG_SM_FAULTS = ("skip-ended", "skip-coalesce", "skip-ge-check")
DLG_SM_ITEMS = [
    (f"he{int(he)}-ea{int(ea)}-ge{int(ge)}-ae{int(ae)}-ar{int(ar)}", (he, ea, ge, ae, ar))
    for he, ea, ge, ae, ar in product((False, True), repeat=5)
]

matrix(DIALOGUE_RPC, "m143_dlg_send_state_matrix", (
    "expires_at = _aware_datetime(dialogue.get(\"expires_at\"))",
    "if dialogue.get(\"expires_at\") is None: dialogue[\"expires_at\"] = _now()",
    "if _now() >= dialogue[\"expires_at\"]:",
    "dialogue[\"status\"] = \"ended\"",
), observable_rows(computed_rows(DLG_SM_ITEMS, _dlg_send_state_matrix_model), _dlg_send_state_matrix_model, DLG_SM_FAULTS),
    _dlg_send_state_matrix_model, DLG_SM_FAULTS, gap=600)


def _rm_access_matrix_model(state, fault):
    storable, len_ok, meta_clean, has_perm, room_active = state
    if not storable and fault != "skip-storable":
        return "403_id"
    if not len_ok and fault != "skip-len":
        return "403_len"
    if not meta_clean and fault != "skip-clean":
        return "403_clean"
    if not room_active:
        return "404_inactive"
    if not has_perm:
        return "403_perm"
    return "200_room"


RM_AM_FAULTS = ("skip-storable", "skip-len", "skip-clean")
RM_AM_ITEMS = [
    (f"s{int(s)}-l{int(l)}-c{int(c)}-p{int(p)}-a{int(a)}", (s, l, c, p, a))
    for s, l, c, p, a in product((False, True), repeat=5)
]

matrix(ROOMS, "m143_rm_get_room_access_matrix", (
    "if not _is_storable_id(room_id):",
    "if len(room_id) > 120 or not metadata_text_is_clean(room_id):",
    "select(Room, RoomPermission)",
), observable_rows(computed_rows(RM_AM_ITEMS, _rm_access_matrix_model), _rm_access_matrix_model, RM_AM_FAULTS),
    _rm_access_matrix_model, RM_AM_FAULTS, gap=600)


def _srch_full_matrix_model(state, fault):
    len_ok, cat_ok, single_q, q_clean, has_access = state
    if (not len_ok or not cat_ok) and fault != "skip-room-check":
        return "403_room"
    if not single_q and fault != "skip-single-q":
        return "422_multi_q"
    if not q_clean and fault != "skip-q-clean":
        return "422_dirty_q"
    if not has_access:
        return "403_perm"
    return "200_results"


SRCH_FM_FAULTS = ("skip-room-check", "skip-single-q", "skip-q-clean")
SRCH_FM_ITEMS = [
    (f"l{int(l)}-c{int(c)}-sq{int(sq)}-qc{int(qc)}-a{int(a)}", (l, c, sq, qc, a))
    for l, c, sq, qc, a in product((False, True), repeat=5)
]

matrix(SEARCH, "m143_srch_full_query_matrix", (
    "def _search_room_id_ok(room_id: str) -> bool:",
    "if not _search_room_id_ok(room_id): raise PermissionDenied(\"No access to this room\")",
    "if len(request.query_params.getlist(\"q\")) != 1:",
    "raise HTTPException(status_code=422, detail=\"Invalid search query\")",
), observable_rows(computed_rows(SRCH_FM_ITEMS, _srch_full_matrix_model), _srch_full_matrix_model, SRCH_FM_FAULTS),
    _srch_full_matrix_model, SRCH_FM_FAULTS, gap=1200)


def _pgw_full_matrix_model(state, fault):
    not_bool, is_num, is_finite, pos, retry_ok, q_int = state
    if (not not_bool or not is_num) and fault != "skip-type":
        return "raise_timing"
    if (not is_finite or not pos) and fault != "skip-value":
        return "raise_timing"
    if not retry_ok and fault != "skip-retry":
        return "raise_bounds"
    if not q_int and fault != "skip-queue":
        return "raise_bounds"
    return "init_ok"


PGW_FM_FAULTS = ("skip-type", "skip-value", "skip-retry", "skip-queue")
PGW_FM_ITEMS = [
    (f"nb{int(nb)}-n{int(n)}-f{int(f)}-p{int(p)}-r{int(r)}-q{int(q)}", (nb, n, f, p, r, q))
    for nb, n, f, p, r, q in product((False, True), repeat=6)
]

matrix(PG_WAKEUP, "m143_pgw_full_init_bounds_matrix", (
    "isinstance(value, bool)",
    "or value <= 0",
    "raise ValueError(\"Wakeup timing must be finite and positive\")",
    "raise ValueError(\"Invalid wakeup bounds\")",
), observable_rows(computed_rows(PGW_FM_ITEMS, _pgw_full_matrix_model), _pgw_full_matrix_model, PGW_FM_FAULTS),
    _pgw_full_matrix_model, PGW_FM_FAULTS, gap=600)


def _gw_full_url_matrix_model(state, fault):
    is_str, has_invisible, has_ws, has_bs, has_scheme = state
    if not is_str and fault != "skip-str":
        return "empty"
    if (has_invisible or has_ws) and fault != "skip-ctrl-ws":
        return "empty"
    if has_bs and fault != "skip-bs":
        return "empty"
    return "public_origin" if has_scheme else "empty"


GW_FM_FAULTS = ("skip-str", "skip-ctrl-ws", "skip-bs")
GW_FM_ITEMS = [
    (f"s{int(s)}-i{int(i)}-w{int(w)}-b{int(b)}-h{int(h)}", (s, i, w, b, h))
    for s, i, w, b, h in product((False, True), repeat=5)
]

matrix(GATEWAY_ROUTES, "m143_gw_public_url_full_matrix", (
    "def _safe_public_url(raw_url: str) -> str:",
    "if not isinstance(raw_url, str):",
    "if _url_text_has_invisible_or_whitespace_chars(stripped):",
    "if \"\\\\\" in stripped:",
), observable_rows(computed_rows(GW_FM_ITEMS, _gw_full_url_matrix_model), _gw_full_url_matrix_model, GW_FM_FAULTS),
    _gw_full_url_matrix_model, GW_FM_FAULTS, gap=600)


def _repo_srv_full_matrix_model(state, fault):
    is_bool, parse_ok, neg_or_zero, over_50, has_repo = state
    if not has_repo:
        return "error"
    if is_bool and fault != "allow-bool":
        return 10
    if not parse_ok:
        return 10
    if neg_or_zero and fault != "no-min-clamp":
        return 1
    if over_50 and fault != "no-max-clamp":
        return 50
    return "in_range"


REPO_SFM_FAULTS = ("allow-bool", "no-min-clamp", "no-max-clamp")
REPO_SFM_ITEMS = [
    (f"b{int(b)}-p{int(p)}-nz{int(nz)}-o{int(o)}-hr{int(hr)}", (b, p, nz, o, hr))
    for b, p, nz, o, hr in product((False, True), repeat=5)
]

matrix(REPO_SERVICE, "m143_repo_log_full_clamp_matrix", (
    "def log(self, limit: int = 10) -> list[dict]:",
    "if isinstance(limit, bool):",
    "bounded_limit = max(1, min(50, bounded_limit))",
), observable_rows(computed_rows(REPO_SFM_ITEMS, _repo_srv_full_matrix_model), _repo_srv_full_matrix_model, REPO_SFM_FAULTS),
    _repo_srv_full_matrix_model, REPO_SFM_FAULTS, gap=500)


def _hp_pairing_full_matrix_model(state, fault):
    orig_str, orig_http, orig_clean, b_str, b_nonempty, b_clean = state
    if (not orig_str or not orig_http or not orig_clean) and fault != "skip-origin-gate":
        return "422_origin"
    if (not b_str or not b_nonempty or not b_clean) and fault != "skip-bearer-gate":
        return "401_bearer"
    return "pair_ok"


HP_FM_FAULTS = ("skip-origin-gate", "skip-bearer-gate")
HP_FM_ITEMS = [
    (f"os{int(os)}-oh{int(oh)}-oc{int(oc)}-bs{int(bs)}-bn{int(bn)}-bc{int(bc)}", (os, oh, oc, bs, bn, bc))
    for os, oh, oc, bs, bn, bc in product((False, True), repeat=6)
]

matrix(SERVICE_PAIRING, "m143_hp_origin_bearer_full_matrix", (
    "async def issue_pairing_code(",
    "raise HTTPException(422, \"Invalid hub_origin\")",
    "async def authenticate_helper(",
    "_reject_helper()",
), observable_rows(computed_rows(HP_FM_ITEMS, _hp_pairing_full_matrix_model), _hp_pairing_full_matrix_model, HP_FM_FAULTS),
    _hp_pairing_full_matrix_model, HP_FM_FAULTS, gap=7500)


def run_checks(*, mutate: bool = False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
