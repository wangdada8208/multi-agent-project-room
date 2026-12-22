"""Bounded Wave 186B backend a2a, chat, core, and templates contracts (model138).

Anchors only already-merged production files from Wave 186B (ddb5465) on main (91058de),
zero overlap with any open frontend/helper PR (#581/#582/#585/#586/#587/#588/#591):

- backend/app/a2a/dialogue_rpc.py
- backend/app/a2a/routes.py
- backend/app/a2a/sse_global_quota.py
- backend/app/a2a/task_service.py
- backend/app/a2a/task_store.py
- backend/app/a2a/url_policy.py
- backend/app/api/templates.py
- backend/app/chat/delivery_sweeper.py
- backend/app/chat/room_synchronizer.py
- backend/app/chat/routes.py
- backend/app/chat/task_reconciler.py
- backend/app/chat/ws_handler.py
- backend/app/core/retention.py
- backend/app/core/tagged_union.py
- backend/app/core/text.py
- backend/app/core/timestamps.py

All family IDs use the unique prefix ``m138_`` to avoid collisions.
"""

from collections import defaultdict
from itertools import product
import math

from model126_backend178b_delivery_routine_share_bounds import register_matrix

MODEL = "wave201a-backend186b-a2a-chat-core-templates-bounds"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []

DIALOGUE_RPC_PY = "backend/app/a2a/dialogue_rpc.py"
A2A_ROUTES_PY = "backend/app/a2a/routes.py"
SSE_GLOBAL_QUOTA_PY = "backend/app/a2a/sse_global_quota.py"
TASK_SERVICE_PY = "backend/app/a2a/task_service.py"
TASK_STORE_PY = "backend/app/a2a/task_store.py"
URL_POLICY_PY = "backend/app/a2a/url_policy.py"
TEMPLATES_PY = "backend/app/api/templates.py"
DELIVERY_SWEEPER_PY = "backend/app/chat/delivery_sweeper.py"
ROOM_SYNCHRONIZER_PY = "backend/app/chat/room_synchronizer.py"
CHAT_ROUTES_PY = "backend/app/chat/routes.py"
TASK_RECONCILER_PY = "backend/app/chat/task_reconciler.py"
WS_HANDLER_PY = "backend/app/chat/ws_handler.py"
RETENTION_PY = "backend/app/core/retention.py"
TAGGED_UNION_PY = "backend/app/core/tagged_union.py"
TEXT_PY = "backend/app/core/text.py"
TIMESTAMPS_PY = "backend/app/core/timestamps.py"


def matrix(path, family, fragments, rows, evaluate, faults, *, gap=1500):
    register_matrix(CHECKS, SOURCE_ANCHORS, path, family, fragments, rows, evaluate, faults, gap=gap)


def observable_rows(rows, evaluate, faults):
    for name, state, expected in rows:
        if any(evaluate(state, fault) != expected for fault in faults):
            yield name, state, expected


def computed_rows(items, evaluate):
    for name, state in items:
        yield name, state, evaluate(state, None)


def _storable_id(val):
    return (
        isinstance(val, str)
        and bool(val)
        and "\0" not in val
        and not any(0xD800 <= ord(ch) <= 0xDFFF for ch in val)
    )


def _is_finite_real(val):
    return not isinstance(val, bool) and isinstance(val, (int, float)) and math.isfinite(val)


# ==============================================================================
# 1. backend/app/a2a/dialogue_rpc.py
# ==============================================================================

def _dlg_send_expiry_model(state, fault):
    status, has_expiry, expiry_aware, now_ge_expiry = state
    if status != "active":
        return "dialogue_not_active"
    if has_expiry and not expiry_aware and fault == "skip-aware-datetime":
        return "type_error_naive_compare"
    if has_expiry and now_ge_expiry:
        return "ended"
    return "deliver"


DLG_SE_FAULTS = ("skip-aware-datetime",)
DLG_SE_ITEMS = [
    (f"st_{st}-aw{int(aw)}-ge{int(ge)}", (st, True, aw, ge))
    for st in ("active",)
    for aw in (False,)
    for ge in (False, True)
]

matrix(DIALOGUE_RPC_PY, "m138_a2a_dialogue_send_aware_expiry", (
    'expires_at = _aware_datetime(dialogue.get("expires_at"))',
    "if expires_at is not None:",
    'dialogue["expires_at"] = expires_at',
    'if _now() >= dialogue["expires_at"]:',
    'dialogue["status"] = "ended"',
), observable_rows(computed_rows(DLG_SE_ITEMS, _dlg_send_expiry_model), _dlg_send_expiry_model, DLG_SE_FAULTS),
    _dlg_send_expiry_model, DLG_SE_FAULTS, gap=500)


def _dlg_agent_list_cap_model(state, fault):
    cap = state
    if cap is not None and not isinstance(cap, str) and fault != "allow-non-str-cap":
        return "400_bad_capability"
    return "list_agents"


DLG_AL_FAULTS = ("allow-non-str-cap",)
DLG_AL_ITEMS = [
    ("int", 1),
    ("bool", True),
    ("float", 1.5),
    ("list", ("code",)),
    ("dict", (("k", "v"),)),
    ("bytes", b"code"),
]

matrix(DIALOGUE_RPC_PY, "m138_a2a_agent_list_capability_type", (
    'capability = params.get("capability")',
    "if capability is not None and not isinstance(capability, str):",
    'raise HTTPException(status_code=400, detail="capability must be a string")',
), observable_rows(computed_rows(DLG_AL_ITEMS, _dlg_agent_list_cap_model), _dlg_agent_list_cap_model, DLG_AL_FAULTS),
    _dlg_agent_list_cap_model, DLG_AL_FAULTS, gap=400)


def _dlg_agent_register_model(state, fault):
    name, url = state
    if fault == "skip-str-check":
        if not name or not url:
            return "400_required"
        return "register"
    if not isinstance(name, str) or not isinstance(url, str) or not name or not url:
        return "400_required"
    return "register"


DLG_AR_FAULTS = ("skip-str-check",)
DLG_AR_ITEMS = [
    (f"n_{nn}-u_{un}", (nv, uv))
    for nn, nv in (("str", "bot"), ("int", 123), ("tuple", ("bot",)), ("bool", True), ("float", 1.5))
    for un, uv in (("str", "https://a.example"), ("int", 456), ("tuple", ("u",)), ("bool", True))
    if not (nn == "str" and un == "str")
]

matrix(DIALOGUE_RPC_PY, "m138_a2a_agent_register_name_url_str_guard", (
    'name = params.get("name", "")',
    'url = params.get("url", "")',
    "if not isinstance(name, str) or not isinstance(url, str) or not name or not url:",
    'raise HTTPException(status_code=400, detail="name and url are required")',
), observable_rows(computed_rows(DLG_AR_ITEMS, _dlg_agent_register_model), _dlg_agent_register_model, DLG_AR_FAULTS),
    _dlg_agent_register_model, DLG_AR_FAULTS, gap=400)


# ==============================================================================
# 2. backend/app/a2a/routes.py
# ==============================================================================

def _a2a_direct_access_model(state, fault):
    room_id = state
    if not room_id:
        if fault == "query-empty-room-id":
            return "query_db"
        return "none_pair"
    return "query_db"


A2A_DA_FAULTS = ("query-empty-room-id",)
A2A_DA_ITEMS = [("none", None), ("empty", "")]

matrix(A2A_ROUTES_PY, "m138_a2a_direct_room_access_gate", (
    "async def _direct_room_access(room_id: str | None, user: User, db: AsyncSession):",
    "return await get_room_access(room_id, user, db) if room_id else (None, None)",
), observable_rows(computed_rows(A2A_DA_ITEMS, _a2a_direct_access_model), _a2a_direct_access_model, A2A_DA_FAULTS),
    _a2a_direct_access_model, A2A_DA_FAULTS, gap=300)


def _a2a_get_task_model(state, fault):
    direct_found, direct_role_ok, alias_found, alias_role_ok = state
    if direct_found:
        if direct_role_ok:
            return "ok_direct_ensure"
        if fault == "allow-direct-role-fail":
            return "ok_direct_ensure"
        return "403_no_access"
    if not alias_found:
        if fault == "skip-alias-missing":
            return "ok_alias_require"
        return "403_no_access"
    if not alias_role_ok and fault != "allow-alias-role-fail":
        return "403_no_access"
    return "ok_alias_require"


A2A_GT_FAULTS = ("allow-direct-role-fail", "skip-alias-missing", "allow-alias-role-fail")
A2A_GT_ITEMS = [
    (f"df{int(df)}-dr{int(dr)}-af{int(af)}-ar{int(ar)}", (df, dr, af, ar))
    for df, dr, af, ar in product((False, True), repeat=4)
    if (not df or (not af and not ar))
]

matrix(A2A_ROUTES_PY, "m138_a2a_get_accessible_task_paths", (
    "room, perm = await _direct_room_access(task_room_id, current_user, db)",
    "room = await chat_service.resolve_room(db, task_room_id) if task_room_id else None",
    'await require_role(room.id, current_user, db, min_role="viewer")',
    'ensure_room_role(room, perm, min_role="viewer")',
    'raise HTTPException(status_code=403, detail="No access to task room") from None',
), observable_rows(computed_rows(A2A_GT_ITEMS, _a2a_get_task_model), _a2a_get_task_model, A2A_GT_FAULTS),
    _a2a_get_task_model, A2A_GT_FAULTS, gap=1400)


# ==============================================================================
# 3. backend/app/a2a/sse_global_quota.py
# ==============================================================================

def _sse_quota_init_model(state, fault):
    lease, renew, timeout = state
    vals = (lease, renew, timeout)
    if fault != "allow-bool-or-type":
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in vals):
            return "value_error"
    else:
        if any(not isinstance(v, (int, float)) for v in vals):
            return "value_error"
    if any(not math.isfinite(v) or v <= 0 for v in vals) and fault != "allow-nonfinite-or-nonpos":
        return "value_error"
    if (renew >= lease or lease > 86400 or timeout > 30) and fault != "allow-bad-bounds":
        return "value_error"
    return "ok"


SSE_QI_FAULTS = ("allow-bool-or-type", "allow-nonfinite-or-nonpos", "allow-bad-bounds")
SSE_QI_ITEMS = [
    ("lease_true", (True, 0.5, 1.0)),
    ("renew_true", (10.0, True, 1.0)),
    ("timeout_true", (10.0, 2.0, True)),
    ("lease_false", (False, 1.0, 1.0)),
    ("renew_false", (10.0, False, 1.0)),
    ("timeout_false", (10.0, 2.0, False)),
    ("lease_nan", (math.nan, 1.0, 1.0)),
    ("renew_nan", (10.0, math.nan, 1.0)),
    ("timeout_nan", (10.0, 2.0, math.nan)),
    ("lease_inf", (math.inf, 1.0, 1.0)),
    ("renew_inf", (10.0, math.inf, 1.0)),
    ("timeout_inf", (10.0, 2.0, math.inf)),
    ("lease_neg", (-1.0, 1.0, 1.0)),
    ("renew_zero", (10.0, 0.0, 1.0)),
    ("timeout_zero", (10.0, 2.0, 0.0)),
    ("renew_eq_lease", (10.0, 10.0, 1.0)),
    ("renew_gt_lease", (10.0, 12.0, 1.0)),
    ("lease_gt_day", (86401, 10.0, 1.0)),
    ("timeout_gt_30", (10.0, 2.0, 30.1)),
]

matrix(SSE_GLOBAL_QUOTA_PY, "m138_a2a_sse_quota_timing_bounds", (
    "isinstance(value, bool) or not isinstance(value, (int, float))",
    "for value in (lease_seconds, renew_seconds, db_timeout)",
    "if any(not math.isfinite(value) or value <= 0 for value in",
    "or renew_seconds >= lease_seconds or lease_seconds > 86400 or db_timeout > 30:",
    'raise ValueError("Invalid quota timing")',
), observable_rows(computed_rows(SSE_QI_ITEMS, _sse_quota_init_model), _sse_quota_init_model, SSE_QI_FAULTS),
    _sse_quota_init_model, SSE_QI_FAULTS, gap=600)


# ==============================================================================
# 4. backend/app/a2a/task_service.py
# ==============================================================================

def _task_sanitize_model(state, fault):
    kind, has_secret = state
    if kind == "sensitive_key":
        return "[REDACTED]" if fault != "skip-redact" else "raw"
    if kind == "dict_key":
        if has_secret and fault != "skip-key-scrub":
            return "scrubbed_key"
        return "raw_key" if has_secret else "clean_key"
    if kind == "fallback_obj":
        if has_secret and fault != "skip-fallback-scrub":
            return "scrubbed_obj"
        return "raw_obj" if has_secret else "clean_obj"
    if kind == "str":
        if has_secret and fault != "skip-str-scrub":
            return "scrubbed_str"
        return "raw_str" if has_secret else "clean_str"
    return "primitive"


TS_SAN_FAULTS = ("skip-redact", "skip-key-scrub", "skip-fallback-scrub", "skip-str-scrub")
TS_SAN_ITEMS = [
    ("sensitive_key_sec", ("sensitive_key", True)),
    ("sensitive_key_no_sec", ("sensitive_key", False)),
    ("dict_key_sec", ("dict_key", True)),
    ("fallback_obj_sec", ("fallback_obj", True)),
    ("str_sec", ("str", True)),
]

matrix(TASK_SERVICE_PY, "m138_a2a_sanitize_payload_scrubs_keys_and_fallback", (
    "if _is_sensitive_key(k):",
    'sanitized[str(k)] = "[REDACTED]"',
    "k = _scrub_text(str(k))",
    "sanitized[str(k)] = sanitize_payload(v, _depth + 1)",
    "return _scrub_text(payload)",
    "return _scrub_text(str(payload))",
), observable_rows(computed_rows(TS_SAN_ITEMS, _task_sanitize_model), _task_sanitize_model, TS_SAN_FAULTS),
    _task_sanitize_model, TS_SAN_FAULTS, gap=800)


# ==============================================================================
# 5. backend/app/a2a/task_store.py
# ==============================================================================

def _ts_page_token_model(state, fault):
    ctx_kind, ctx_len, is_clean = state
    if ctx_kind == "none":
        return "ok"
    if ctx_kind != "str" and fault != "allow-non-str":
        return "invalid_token"
    if ctx_len > 256 and fault != "allow-overlong-ctx":
        return "invalid_token"
    if not is_clean and fault != "allow-unclean-ctx":
        return "invalid_token"
    return "ok"


TS_PT_FAULTS = ("allow-non-str", "allow-overlong-ctx", "allow-unclean-ctx")
TS_PT_ITEMS = [
    (f"k_{k}-l{l}-c{int(c)}", (k, l, c))
    for k in ("str", "int", "list")
    for l in (10, 256, 257, 1024)
    for c in (False, True)
    if not (k == "str" and l <= 256 and c)
]

matrix(TASK_STORE_PY, "m138_a2a_decode_page_token_context_guard", (
    'token_context = decoded.get("context_id")',
    "if token_context is not None and type(token_context) is not str:",
    "raise ValueError",
    "if token_context is not None and (len(token_context) > 256 or not metadata_text_is_clean(token_context)):",
), observable_rows(computed_rows(TS_PT_ITEMS, _ts_page_token_model), _ts_page_token_model, TS_PT_FAULTS),
    _ts_page_token_model, TS_PT_FAULTS, gap=500)


# ==============================================================================
# 6. backend/app/a2a/url_policy.py
# ==============================================================================

def _url_backslash_model(state, fault):
    has_userinfo, netloc_bs, host_bs, host_len = state
    if has_userinfo and fault != "allow-userinfo":
        return "ssrf_error"
    if netloc_bs and fault != "allow-netloc-backslash":
        return "ssrf_error"
    if (host_len == 0 or host_len > 253 or host_bs) and fault != "allow-host-backslash":
        return "ssrf_error"
    return "continue"


URL_BS_FAULTS = ("allow-userinfo", "allow-netloc-backslash", "allow-host-backslash")
URL_BS_ITEMS = [
    (f"ui{int(ui)}-nbs{int(nbs)}-hbs{int(hbs)}-hl{hl}", (ui, nbs, hbs, hl))
    for ui, nbs, hbs in product((False, True), repeat=3)
    for hl in (12, 254)
    if ui or nbs or hbs or hl > 253
]

matrix(URL_POLICY_PY, "m138_a2a_url_policy_backslash_and_userinfo_rejection", (
    'if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:',
    'if "\\\\" in parsed.netloc:',
    'raise SSRFValidationError("Invalid host in card URL")',
    'if not host or len(host) > 253 or "\\\\" in host:',
), observable_rows(computed_rows(URL_BS_ITEMS, _url_backslash_model), _url_backslash_model, URL_BS_FAULTS),
    _url_backslash_model, URL_BS_FAULTS, gap=900)


def _url_obf_ip_model(state, fault):
    host_is_obf, policy_host_is_obf = state
    if host_is_obf:
        return "ip_detected"
    if policy_host_is_obf and fault != "skip-policy-host-obf":
        return "ip_detected"
    return "dns_path"


URL_OI_FAULTS = ("skip-policy-host-obf",)
URL_OI_ITEMS = [
    ("trailing_dot_obf", (False, True)),
    ("trailing_dot_octal", (False, True)),
]

matrix(URL_POLICY_PY, "m138_a2a_url_policy_obfuscated_ip_policy_host", (
    "# Try IPv4 / obfuscated IPv4 (check trailing-dot stripped form too)",
    "parsed_ip = _parse_obfuscated_ipv4(host) or _parse_obfuscated_ipv4(policy_host)",
), observable_rows(computed_rows(URL_OI_ITEMS, _url_obf_ip_model), _url_obf_ip_model, URL_OI_FAULTS),
    _url_obf_ip_model, URL_OI_FAULTS, gap=300)


# ==============================================================================
# 7. backend/app/api/templates.py
# ==============================================================================

def _tpl_created_at_z_model(state, fault):
    created = state
    if created != created.strip():
        return "422_invalid"
    z_count = created.count("Z")
    if fault != "skip-z-check":
        if z_count > 1 or ("Z" in created and not created.endswith("Z")):
            return "422_invalid"
    return "parse_iso"


TPL_CZ_FAULTS = ("skip-z-check",)
TPL_CZ_ITEMS = [
    ("double_z", "2026-01-01T00:00:00ZZ"),
    ("triple_z", "2026-01-01T00:00:00ZZZ"),
    ("interior_z", "2026-01-01Z00:00:00"),
    ("z_with_offset", "2026-01-01T00:00:00Z+00:00"),
    ("z_and_trailing_z", "2026Z-01-01T00:00:00Z"),
    ("leading_z", "Z2026-01-01T00:00:00"),
]

matrix(TEMPLATES_PY, "m138_templates_created_at_z_syntax", (
    'if isinstance(created, str) and (created != created.strip() or not metadata_text_is_clean(created)):',
    'raise HTTPException(status_code=422, detail="correction created_at is invalid")',
    'if created.count("Z") > 1 or ("Z" in created and not created.endswith("Z")):',
), observable_rows(computed_rows(TPL_CZ_ITEMS, _tpl_created_at_z_model), _tpl_created_at_z_model, TPL_CZ_FAULTS),
    _tpl_created_at_z_model, TPL_CZ_FAULTS, gap=500)


def _tpl_clean_key_model(state, fault):
    stripped, clean, vis_blank, invis = state
    if not stripped and fault != "allow-unstripped":
        return "value_error"
    if not clean and fault != "allow-unclean":
        return "value_error"
    if vis_blank and fault != "allow-visually-blank":
        return "value_error"
    if invis and fault != "allow-invisible":
        return "value_error"
    return "accepted"


TPL_CK_FAULTS = ("allow-unstripped", "allow-unclean", "allow-visually-blank", "allow-invisible")
TPL_CK_ITEMS = [
    (f"st{int(st)}-cl{int(cl)}-vb{int(vb)}-iv{int(iv)}", (st, cl, vb, iv))
    for st, cl, vb, iv in product((False, True), repeat=4)
    if not (st and cl and not vb and not iv)
]

matrix(TEMPLATES_PY, "m138_templates_clean_template_key", (
    '@field_validator("template_key")',
    "def _clean_template_key(cls, value: str) -> str:",
    "value != value.strip()",
    "or not metadata_text_is_clean(value)",
    "or has_visually_blank_chars(value)",
    "or has_invisible_metadata_chars(value)",
    'raise ValueError("模板标识包含非法字符")',
), observable_rows(computed_rows(TPL_CK_ITEMS, _tpl_clean_key_model), _tpl_clean_key_model, TPL_CK_FAULTS),
    _tpl_clean_key_model, TPL_CK_FAULTS, gap=500)


# ==============================================================================
# 8. backend/app/chat/delivery_sweeper.py
# ==============================================================================

def _sweeper_init_model(state, fault):
    interval, pass_timeout = state
    if fault == "skip-finite-type-guard":
        if not isinstance(interval, (int, float)) or not isinstance(pass_timeout, (int, float)):
            return "unvalidated_type"
        if not math.isfinite(interval) or not math.isfinite(pass_timeout):
            return "ok"
    elif not _is_finite_real(interval) or not _is_finite_real(pass_timeout):
        return "value_error"
    if (interval <= 0 or pass_timeout <= 0) and fault != "allow-nonpositive":
        return "value_error"
    return "ok"


SWP_INIT_FAULTS = ("skip-finite-type-guard", "allow-nonpositive")
SWP_INIT_ITEMS = [
    ("int_bool_true", (True, 5.0)),
    ("pt_bool_true", (10.0, True)),
    ("int_bool_false", (False, 5.0)),
    ("pt_bool_false", (10.0, False)),
    ("int_str", ("10", 5.0)),
    ("pt_none", (10.0, None)),
    ("int_nan", (math.nan, 5.0)),
    ("pt_nan", (10.0, math.nan)),
    ("int_inf", (math.inf, 5.0)),
    ("pt_inf", (10.0, math.inf)),
    ("int_ninf", (-math.inf, 5.0)),
    ("pt_ninf", (10.0, -math.inf)),
    ("int_zero", (0, 5.0)),
    ("pt_zero", (10.0, 0)),
    ("int_neg", (-1.0, 5.0)),
    ("pt_neg", (10.0, -0.5)),
]

matrix(DELIVERY_SWEEPER_PY, "m138_chat_delivery_sweeper_timing_bounds", (
    "isinstance(interval, bool) or isinstance(pass_timeout, bool)",
    "or not isinstance(interval, (int, float)) or not isinstance(pass_timeout, (int, float))",
    "or not math.isfinite(interval) or not math.isfinite(pass_timeout)",
    "if interval <= 0 or pass_timeout <= 0:",
    'raise ValueError("Positive sweeper timings required")',
), observable_rows(computed_rows(SWP_INIT_ITEMS, _sweeper_init_model), _sweeper_init_model, SWP_INIT_FAULTS),
    _sweeper_init_model, SWP_INIT_FAULTS, gap=500)


# ==============================================================================
# 9. backend/app/chat/room_synchronizer.py
# ==============================================================================

def _rs_stale_single_select_model(state, fault):
    stale_count, departed_count = state
    if stale_count > 0 and fault == "extra-stale-room-select":
        return 2
    return 1


RS_SS_FAULTS = ("extra-stale-room-select",)
RS_SS_ITEMS = [
    (f"stale{sc}-dep{dc}", (sc, dc))
    for sc in (1, 5, 50, 100)
    for dc in (0, 1, 10)
]

matrix(ROOM_SYNCHRONIZER_PY, "m138_chat_room_sync_stale_single_select", (
    "stale_rows = (await db.execute(select(Presence.connection_id, Presence.room_id).where(",
    "Presence.lease_until <= stamp).limit(100))).all()",
    "stale = [cid for cid, _rid in stale_rows]",
    "rooms.update(rid for _cid, rid in stale_rows)",
), observable_rows(computed_rows(RS_SS_ITEMS, _rs_stale_single_select_model), _rs_stale_single_select_model, RS_SS_FAULTS),
    _rs_stale_single_select_model, RS_SS_FAULTS, gap=900)


def _rs_access_outerjoin_model(state, fault):
    room_exists, room_active, has_perm = state
    if (not room_exists or not room_active) and fault != "ignore-inactive-room":
        return "expired"
    return "active_with_role" if has_perm else "active_no_role"


RS_AO_FAULTS = ("ignore-inactive-room",)
RS_AO_ITEMS = [
    (f"ex{int(ex)}-ac{int(ac)}-pm{int(pm)}", (ex, ac, pm))
    for ex, ac, pm in product((False, True), repeat=3)
    if not (ex and ac)
]

matrix(ROOM_SYNCHRONIZER_PY, "m138_chat_room_sync_access_outerjoin", (
    "select(Room, Permission)",
    ".outerjoin(",
    "(Permission.room_id == Room.id) & (Permission.user_id == user_id),",
    ".execution_options(populate_existing=True)",
    "room, permission = access_row if access_row is not None else (None, None)",
    "if not room or not room.is_active:",
    "expired = True",
), observable_rows(computed_rows(RS_AO_ITEMS, _rs_access_outerjoin_model), _rs_access_outerjoin_model, RS_AO_FAULTS),
    _rs_access_outerjoin_model, RS_AO_FAULTS, gap=800)


# ==============================================================================
# 10. backend/app/chat/routes.py
# ==============================================================================

def _chat_list_storable_model(state, fault):
    room_id = state
    if not room_id and fault != "allow-empty":
        return "permission_denied"
    if "\0" in room_id and fault != "allow-nul":
        return "permission_denied"
    if any(0xD800 <= ord(ch) <= 0xDFFF for ch in room_id) and fault != "allow-surrogate":
        return "permission_denied"
    return "ok"


CHAT_LS_FAULTS = ("allow-empty", "allow-nul", "allow-surrogate")
CHAT_LS_ITEMS = [
    ("empty", ""),
    ("nul", "room\0id"),
    ("high_sur", "room\ud800"),
    ("low_sur", "\udfffroom"),
    ("sur_only", "\ud900"),
]

matrix(CHAT_ROUTES_PY, "m138_chat_list_messages_storable_id", (
    "if not room_id or \"\\0\" in room_id or any(0xD800 <= ord(ch) <= 0xDFFF for ch in room_id):",
    'raise PermissionDenied("No access to this room")',
), observable_rows(computed_rows(CHAT_LS_ITEMS, _chat_list_storable_model), _chat_list_storable_model, CHAT_LS_FAULTS),
    _chat_list_storable_model, CHAT_LS_FAULTS, gap=300)


def _chat_require_role_reuse_model(state, fault):
    direct_ok, has_access_room, alias_exists, alias_differs, alias_role_ok = state
    if direct_ok:
        if has_access_room:
            return "fast_reuse" if fault != "skip-access-room-reuse" else "extra_resolve"
        return "resolve_fallback" if alias_exists else "denied"
    if not alias_exists or (not alias_differs and fault != "recheck-same-id"):
        return "denied"
    return "alias_allowed" if alias_role_ok else "denied"


CHAT_RR_FAULTS = ("skip-access-room-reuse", "recheck-same-id")
CHAT_RR_ITEMS = [
    (f"do{int(do)}-hr{int(hr)}-ae{int(ae)}-ad{int(ad)}-ar{int(ar)}", (do, hr, ae, ad, ar))
    for do, hr, ae, ad, ar in product((False, True), repeat=5)
    if (do and hr) or (not do and ae and not ad)
]

matrix(CHAT_ROUTES_PY, "m138_chat_list_messages_require_role_reuse", (
    'permission = await require_role(room_id, current_user, db, min_role="viewer")',
    'room = getattr(permission, "_access_room", None)',
    "except PermissionDenied:",
    "room = await chat_service.resolve_room(db, room_id)",
    "if room is None or room.id == room_id:",
    'await require_role(room.id, current_user, db, min_role="viewer")',
), observable_rows(computed_rows(CHAT_RR_ITEMS, _chat_require_role_reuse_model), _chat_require_role_reuse_model, CHAT_RR_FAULTS),
    _chat_require_role_reuse_model, CHAT_RR_FAULTS, gap=800)


def _chat_hub_active_guard_model(state, fault):
    is_active, transport, after_seq_gt_msg = state
    if not is_active and fault != "ignore-inactive":
        return "404_not_found"
    if transport == "xmtp" and fault != "query-xmtp-messages":
        return "empty_xmtp"
    if after_seq_gt_msg and fault != "ignore-cursor-bound":
        return "400_bad_cursor"
    return "hub_active_select"


CHAT_HA_FAULTS = ("ignore-inactive", "query-xmtp-messages", "ignore-cursor-bound")
CHAT_HA_ITEMS = [
    (f"ac{int(ac)}-t_{t}-gt{int(gt)}", (ac, t, gt))
    for ac in (False, True)
    for t in ("hub", "xmtp")
    for gt in (False, True)
    if (not ac) or (t == "xmtp") or gt
]

matrix(CHAT_ROUTES_PY, "m138_chat_list_messages_hub_active_dual_guard", (
    "if not room.is_active:",
    'raise HTTPException(status_code=404, detail="Room not found")',
    'if room.transport == "xmtp":',
    "if after_seq > room.message_seq:",
    'Message.room_id == room.id, Room.transport == "hub", Room.is_active.is_(True),',
), observable_rows(computed_rows(CHAT_HA_ITEMS, _chat_hub_active_guard_model), _chat_hub_active_guard_model, CHAT_HA_FAULTS),
    _chat_hub_active_guard_model, CHAT_HA_FAULTS, gap=1400)


# ==============================================================================
# 11. backend/app/chat/task_reconciler.py
# ==============================================================================

def _rec_init_model(state, fault):
    interval, batch = state
    if fault == "skip-type-finite-guard":
        if not isinstance(interval, (int, float)) or not isinstance(batch, int):
            return "unvalidated_type"
        if not math.isfinite(interval):
            return "ok"
    elif not _is_finite_real(interval) or type(batch) is not int:
        return "value_error"
    if (interval <= 0 or not 1 <= batch <= 50) and fault != "allow-bad-bounds":
        return "value_error"
    return "ok"


REC_INIT_FAULTS = ("skip-type-finite-guard", "allow-bad-bounds")
REC_INIT_ITEMS = [
    ("int_bool_true", (True, 10)),
    ("int_bool_false", (False, 10)),
    ("int_str", ("1", 10)),
    ("int_nan", (math.nan, 10)),
    ("int_inf", (math.inf, 10)),
    ("int_ninf", (-math.inf, 10)),
    ("int_zero", (0, 10)),
    ("int_neg", (-0.1, 10)),
    ("batch_bool_true", (1.0, True)),
    ("batch_bool_false", (1.0, False)),
    ("batch_float", (1.0, 10.0)),
    ("batch_str", (1.0, "10")),
    ("batch_zero", (1.0, 0)),
    ("batch_neg", (1.0, -5)),
    ("batch_51", (1.0, 51)),
    ("batch_100", (1.0, 100)),
]

matrix(TASK_RECONCILER_PY, "m138_chat_task_reconciler_bounds", (
    "isinstance(interval, bool) or not isinstance(interval, (int, float))",
    "or not math.isfinite(interval) or type(batch) is not int",
    "if interval <= 0 or not 1 <= batch <= 50:",
    'raise ValueError("Invalid reconciliation bounds")',
), observable_rows(computed_rows(REC_INIT_ITEMS, _rec_init_model), _rec_init_model, REC_INIT_FAULTS),
    _rec_init_model, REC_INIT_FAULTS, gap=400)


# ==============================================================================
# 12. backend/app/chat/ws_handler.py
# ==============================================================================

def _ws_hist_access_model(state, fault):
    task_match, room_active, role = state
    if not task_match and fault != "ignore-task-room":
        return "delivery_denied"
    if not room_active and fault != "ignore-inactive-room":
        return "delivery_denied"
    if role not in ("viewer", "member", "owner") and fault != "ignore-role":
        return "delivery_denied"
    return "allowed"


WS_HA_FAULTS = ("ignore-task-room", "ignore-inactive-room", "ignore-role")
WS_HA_ITEMS = [
    (f"tm{int(tm)}-ra{int(ra)}-r_{r}", (tm, ra, r))
    for tm in (False, True)
    for ra in (False, True)
    for r in (None, "guest", "viewer", "member", "owner")
    if not (tm and ra and r in ("viewer", "member", "owner"))
]

matrix(WS_HANDLER_PY, "m138_chat_ws_history_joined_access", (
    "select(Room, RoomPermission, A2ATask)",
    ".outerjoin(A2ATask, A2ATask.id == requested_task_id)",
    ".execution_options(populate_existing=True)",
    "room, permission, task = access_row if access_row is not None else (None, None, None)",
    "if not (task and task.room_id == room_id and room and room.is_active",
    'and permission and permission.role in {"viewer", "member", "owner"}):',
), observable_rows(computed_rows(WS_HA_ITEMS, _ws_hist_access_model), _ws_hist_access_model, WS_HA_FAULTS),
    _ws_hist_access_model, WS_HA_FAULTS, gap=900)


def _ws_handoff_alias_model(state, fault):
    task_exists, target_direct_found = state
    if task_exists and not target_direct_found:
        return "fallback_resolve_room" if fault != "skip-alias-fallback" else "target_none"
    return "no_fallback"


WS_HF_FAULTS = ("skip-alias-fallback",)
WS_HF_ITEMS = [
    ("task_present_target_alias", (True, False)),
]

matrix(WS_HANDLER_PY, "m138_chat_ws_handoff_joined_alias_fallback", (
    "select(A2ATask, Room, Message, RoomPermission).select_from(A2ATask)",
    ".outerjoin(Room, Room.id == target_room)",
    ".outerjoin(Message, Message.id == A2ATask.source_message_id)",
    "task, target, source_message, source_permission = row if row else (None, None, None, None)",
    "if task is not None and target is None:",
    "target = await chat_service.resolve_room(db, target_room)",
), observable_rows(computed_rows(WS_HF_ITEMS, _ws_handoff_alias_model), _ws_handoff_alias_model, WS_HF_FAULTS),
    _ws_handoff_alias_model, WS_HF_FAULTS, gap=800)


# ==============================================================================
# 13. backend/app/core/retention.py
# ==============================================================================

def _retention_grace_model(state, fault):
    grace = state
    if fault == "skip-finite-type-guard":
        if not isinstance(grace, (int, float)):
            return "unvalidated_type"
        if not math.isfinite(grace):
            return "ok"
    elif not _is_finite_real(grace):
        return "value_error"
    if grace < 0 and fault != "allow-negative":
        return "value_error"
    return "ok"


RET_GR_FAULTS = ("skip-finite-type-guard", "allow-negative")
RET_GR_ITEMS = [
    ("bool_true", True),
    ("bool_false", False),
    ("str", "10"),
    ("nan", math.nan),
    ("inf", math.inf),
    ("ninf", -math.inf),
    ("neg_one", -1),
    ("neg_frac", -0.01),
]

matrix(RETENTION_PY, "m138_core_retention_grace_seconds_bounds", (
    "if isinstance(grace, bool) or not isinstance(grace, (int, float)) or not math.isfinite(grace):",
    'raise ValueError("grace_seconds must be non-negative")',
    "if grace < 0:",
), observable_rows(computed_rows(RET_GR_ITEMS, _retention_grace_model), _retention_grace_model, RET_GR_FAULTS),
    _retention_grace_model, RET_GR_FAULTS, gap=300)


# ==============================================================================
# 14. backend/app/core/tagged_union.py
# ==============================================================================

def _tagged_select_model(state, fault):
    section, has_dup_cols, has_unknown_expr = state
    bad_section = (
        not isinstance(section, str)
        or not section
        or len(section) > 16
        or section != section.strip()
    )
    if bad_section and fault != "allow-bad-section":
        return "value_error_section"
    if has_dup_cols and fault != "allow-dup-cols":
        return "value_error_dup"
    if has_unknown_expr and fault != "allow-unknown-expr":
        return "value_error_unknown"
    return "ok"


TU_TS_FAULTS = ("allow-bad-section", "allow-dup-cols", "allow-unknown-expr")
TU_TS_ITEMS = [
    (f"s_{sn}-d{int(d)}-u{int(u)}", (sv, d, u))
    for sn, sv in (("ok", "msg"), ("empty", ""), ("ws", " msg"), ("len17", "a" * 17), ("int", 1))
    for d in (False, True)
    for u in (False, True)
    if not (sn == "ok" and not d and not u)
]

matrix(TAGGED_UNION_PY, "m138_core_tagged_select_validation", (
    "if not isinstance(section, str) or not section or len(section) > 16 or section != section.strip():",
    'raise ValueError("invalid tagged union section")',
    "if len(column_names) != len(set(column_names)):",
    'raise ValueError("duplicate tagged union columns")',
    "if unknown:",
), observable_rows(computed_rows(TU_TS_ITEMS, _tagged_select_model), _tagged_select_model, TU_TS_FAULTS),
    _tagged_select_model, TU_TS_FAULTS, gap=600)


# ==============================================================================
# 15. backend/app/core/text.py
# ==============================================================================

def _xmtp_group_id_type_model(state, fault):
    val = state
    if not isinstance(val, str) and fault != "skip-isinstance-str":
        return "value_error"
    return "regex_check"


TXT_XG_FAULTS = ("skip-isinstance-str",)
TXT_XG_ITEMS = [
    ("none", None),
    ("int", 42),
    ("bytes", b"abc"),
    ("list", ("abc",)),
    ("dict", (("id", "abc"),)),
    ("bool", True),
]

matrix(TEXT_PY, "m138_core_validate_xmtp_group_id_type", (
    "def validate_xmtp_group_id(value: str) -> str:",
    "if not isinstance(value, str):",
    'raise ValueError("invalid xmtp_group_id")',
    "if not _XMTP_GROUP_ID_RE.fullmatch(value):",
), observable_rows(computed_rows(TXT_XG_ITEMS, _xmtp_group_id_type_model), _xmtp_group_id_type_model, TXT_XG_FAULTS),
    _xmtp_group_id_type_model, TXT_XG_FAULTS, gap=500)


# ==============================================================================
# 16. backend/app/core/timestamps.py
# ==============================================================================

def _ts_max_safe_model(state, fault):
    ref_over_safe, future_skew_exceeded = state
    if ref_over_safe:
        if fault == "overflow-on-add":
            return "overflow_error"
        return "return_value"
    if future_skew_exceeded:
        return "value_error_future"
    return "return_value"


TS_MS_FAULTS = ("overflow-on-add",)
TS_MS_ITEMS = [
    ("near_max_ok", (True, False)),
    ("near_max_skew", (True, True)),
]

matrix(TIMESTAMPS_PY, "m138_core_validate_client_timestamp_max_safe", (
    "_MAX_SAFE_REFERENCE = datetime.max.replace(tzinfo=timezone.utc) - CLIENT_TIMESTAMP_FUTURE_SKEW",
    "now = as_utc(now) if now else None",
    "if reference > _MAX_SAFE_REFERENCE:",
    "return value",
    "if utc_value > reference + CLIENT_TIMESTAMP_FUTURE_SKEW:",
), observable_rows(computed_rows(TS_MS_ITEMS, _ts_max_safe_model), _ts_max_safe_model, TS_MS_FAULTS),
    _ts_max_safe_model, TS_MS_FAULTS, gap=900)


# ==============================================================================
# 17. Deeper Wave 186B boundary matrices (dialogue, task_store, url_policy,
#     sse_global_quota, chat/routes, core/text)
# ==============================================================================

def _dlg_send_gates_model(state, fault):
    id_ok, name_ok, active, expired, over_turns, sender_member, target_member = state
    if (not id_ok or not name_ok) and fault != "allow-impersonation":
        return "403_impersonation"
    if not active and fault != "allow-inactive":
        return "error_not_active"
    if expired and fault != "ignore-expired":
        return "ended_expired"
    if over_turns and fault != "ignore-max-turns":
        return "ended_max_turns"
    if not sender_member and fault != "allow-nonmember-sender":
        return "error_sender_not_member"
    if not target_member and fault != "allow-nonmember-target":
        return "error_target_not_member"
    return "deliver"


DLG_SG_FAULTS = (
    "allow-impersonation",
    "allow-inactive",
    "ignore-expired",
    "ignore-max-turns",
    "allow-nonmember-sender",
    "allow-nonmember-target",
)
DLG_SG_ITEMS = [
    (f"id{int(i)}-nm{int(n)}-ac{int(a)}-ex{int(e)}-ot{int(o)}-sm{int(s)}-tm{int(t)}", (i, n, a, e, o, s, t))
    for i, n, a, e, o, s, t in product((False, True), repeat=7)
    if not (i and n and a and not e and not o and s and t)
]

matrix(DIALOGUE_RPC_PY, "m138_a2a_dialogue_send_identity_and_limits", (
    "if sender_id != user.id and sender_id.casefold() != composite_id:",
    'raise HTTPException(status_code=403, detail="Impersonation of another user is prohibited")',
    "if sender_name.casefold() != caller_name:",
    'if not dialogue or dialogue["status"] != "active":',
    'if _now() >= dialogue["expires_at"]:',
    'if dialogue["current_turn"] >= dialogue["max_turns"]:',
    'if sender_name.lower() not in {p.lower() for p in dialogue["participants"]}:',
    'if target_agent.lower() not in {p.lower() for p in dialogue["participants"]}:',
), observable_rows(computed_rows(DLG_SG_ITEMS, _dlg_send_gates_model), _dlg_send_gates_model, DLG_SG_FAULTS),
    _dlg_send_gates_model, DLG_SG_FAULTS, gap=1400)


def _ts_full_token_model(state, fault):
    is_dict, page_is_int, page_in_range, ctx_valid, status_valid = state
    if not is_dict and fault != "allow-non-dict":
        return "reset_page_1"
    if (not page_is_int or not page_in_range) and fault != "allow-bad-page":
        return "reset_page_1"
    if not ctx_valid and fault != "allow-bad-ctx":
        return "reset_page_1"
    if not status_valid and fault != "allow-bad-status":
        return "reset_page_1"
    return "accept"


TS_FT_FAULTS = ("allow-non-dict", "allow-bad-page", "allow-bad-ctx", "allow-bad-status")
TS_FT_ITEMS = [
    (f"d{int(d)}-pi{int(pi)}-pr{int(pr)}-cv{int(cv)}-sv{int(sv)}", (d, pi, pr, cv, sv))
    for d, pi, pr, cv, sv in product((False, True), repeat=5)
    if not (d and pi and pr and cv and sv)
]

matrix(TASK_STORE_PY, "m138_a2a_task_store_page_token_full_matrix", (
    "if not isinstance(decoded, dict):",
    "if type(raw_page) is not int or not 1 <= raw_page <= 1_000_000:",
    "if token_context is not None and type(token_context) is not str:",
    "if token_context is not None and (len(token_context) > 256 or not metadata_text_is_clean(token_context)):",
    "if token_status is not None and token_status not in _VALID_TOKEN_STATUSES:",
), observable_rows(computed_rows(TS_FT_ITEMS, _ts_full_token_model), _ts_full_token_model, TS_FT_FAULTS),
    _ts_full_token_model, TS_FT_FAULTS, gap=800)


def _url_scheme_port_meta_model(state, fault):
    scheme, port_ok, is_meta, allowlisted, disallowed_ip = state
    if scheme not in ("http", "https") and fault != "allow-bad-scheme":
        return "ssrf_scheme"
    if not port_ok and fault != "allow-bad-port":
        return "ssrf_port"
    if is_meta and fault != "allow-metadata-host":
        return "ssrf_metadata"
    if allowlisted:
        return "allowed_local"
    if disallowed_ip and fault != "allow-disallowed-ip":
        return "ssrf_ip"
    return "allowed"


URL_SPM_FAULTS = (
    "allow-bad-scheme",
    "allow-bad-port",
    "allow-metadata-host",
    "allow-disallowed-ip",
)
URL_SPM_ITEMS = [
    (f"sc_{sc}-po{int(po)}-mt{int(mt)}-al{int(al)}-di{int(di)}", (sc, po, mt, al, di))
    for sc in ("http", "https", "file", "gopher")
    for po, mt, al, di in product((False, True), repeat=4)
    if not (sc in ("http", "https") and po and not mt and not di)
]

matrix(URL_POLICY_PY, "m138_a2a_url_policy_scheme_port_metadata_ip", (
    'if scheme not in ("http", "https"):',
    "elif not (1 <= port <= 65535):",
    "if policy_host in CLOUD_METADATA_HOSTNAMES:",
    "if check_local_allowlist(scheme, host, port, parsed_ip):",
    "disallowed, reason = is_disallowed_ip(parsed_ip)",
    "if disallowed:",
), observable_rows(computed_rows(URL_SPM_ITEMS, _url_scheme_port_meta_model), _url_scheme_port_meta_model, URL_SPM_FAULTS),
    _url_scheme_port_meta_model, URL_SPM_FAULTS, gap=1400)


def _sse_tx_guard_model(state, fault):
    in_tx, autocommit, dialect, iso_rc = state
    if in_tx and fault != "allow-in-tx":
        return "quota_unavailable"
    if autocommit and fault != "allow-autocommit":
        return "quota_unavailable"
    if dialect == "postgresql" and not iso_rc and fault != "allow-non-rc":
        return "quota_unavailable"
    return "ok"


SSE_TX_FAULTS = ("allow-in-tx", "allow-autocommit", "allow-non-rc")
SSE_TX_ITEMS = [
    (f"it{int(it)}-ac{int(ac)}-d_{d}-rc{int(rc)}", (it, ac, d, rc))
    for it, ac in product((False, True), repeat=2)
    for d in ("postgresql", "sqlite")
    for rc in (False, True)
    if it or ac or (d == "postgresql" and not rc)
]

matrix(SSE_GLOBAL_QUOTA_PY, "m138_a2a_sse_quota_transaction_guards", (
    "if db.in_transaction():",
    "raise QuotaUnavailable()",
    "if connection.sync_connection._is_autocommit_isolation():",
    'if dialect == "postgresql":',
    'if await connection.get_isolation_level() != "READ COMMITTED":',
), observable_rows(computed_rows(SSE_TX_ITEMS, _sse_tx_guard_model), _sse_tx_guard_model, SSE_TX_FAULTS),
    _sse_tx_guard_model, SSE_TX_FAULTS, gap=900)


def _chat_pagination_after_model(state, fault):
    after_present, after_tz_ok, page_canon, limit_canon, seq_canon = state
    if after_present and not after_tz_ok and fault != "allow-naive-after":
        return "400_bad_after"
    if not (page_canon and limit_canon and seq_canon) and fault != "allow-noncanonical-int":
        return "422_bad_param"
    return "ok"


CHAT_PA_FAULTS = ("allow-naive-after", "allow-noncanonical-int")
CHAT_PA_ITEMS = [
    (f"af{int(af)}-tz{int(tz)}-p{int(p)}-l{int(l)}-s{int(s)}", (af, tz, p, l, s))
    for af, tz, p, l, s in product((False, True), repeat=5)
    if (af and not tz) or not (p and l and s)
]

matrix(CHAT_ROUTES_PY, "m138_chat_routes_after_and_canonical_pagination", (
    "if after is not None:",
    "if parsed.tzinfo is None:",
    'raise HTTPException(status_code=400, detail="Invalid after timestamp") from None',
    'for key, value in (("page", page), ("limit", limit), ("after_seq", after_seq)):',
    "if value is not None and not canonical_integer_query_value(request.query_params.getlist(key), value):",
), observable_rows(computed_rows(CHAT_PA_ITEMS, _chat_pagination_after_model), _chat_pagination_after_model, CHAT_PA_FAULTS),
    _chat_pagination_after_model, CHAT_PA_FAULTS, gap=900)


def _core_text_machine_id_model(state, fault):
    is_str, non_empty, len_ok, stripped, vis_clean = state
    if not is_str and fault != "allow-non-str":
        return False
    if not non_empty and fault != "allow-empty":
        return False
    if not len_ok and fault != "allow-overlong":
        return False
    if not stripped and fault != "allow-unstripped":
        return False
    if not vis_clean and fault != "allow-invisible":
        return False
    return True


TXT_MI_FAULTS = ("allow-non-str", "allow-empty", "allow-overlong", "allow-unstripped", "allow-invisible")
TXT_MI_ITEMS = [
    (f"s{int(s)}-ne{int(ne)}-l{int(l)}-st{int(st)}-vc{int(vc)}", (s, ne, l, st, vc))
    for s, ne, l, st, vc in product((False, True), repeat=5)
    if not (s and ne and l and st and vc)
]

matrix(TEXT_PY, "m138_core_text_machine_id_exact_matrix", (
    "def machine_id_text_is_exact(value: object, *, max_length: int = 36) -> bool:",
    "isinstance(value, str)",
    "and bool(value)",
    "and len(value) <= max_length",
    "and value == value.strip()",
    "char_has_visible_ink(ch)",
    "and unicodedata.category(ch) not in _METADATA_TEXT_FORBIDDEN_CATEGORIES",
), observable_rows(computed_rows(TXT_MI_ITEMS, _core_text_machine_id_model), _core_text_machine_id_model, TXT_MI_FAULTS),
    _core_text_machine_id_model, TXT_MI_FAULTS, gap=700)


def _core_text_clean_model(state, fault):
    fn, is_str, joiner, ws, vis_blank, forbidden_cat = state
    if not is_str and fault != "allow-non-str":
        return False
    if joiner:
        return True
    if ws:
        if fn == "meta_strict":
            return False if fault != "allow-strict-ws" else True
        return True
    if fn == "message" and vis_blank and fault != "allow-msg-blank":
        return False
    if forbidden_cat and fault != "allow-forbidden-cat":
        return False
    return True


TXT_CL_FAULTS = ("allow-non-str", "allow-strict-ws", "allow-msg-blank", "allow-forbidden-cat")
TXT_CL_ITEMS = [
    (f"{fn}-s{int(s)}-j{int(j)}-w{int(w)}-vb{int(vb)}-fc{int(fc)}", (fn, s, j, w, vb, fc))
    for fn in ("meta_strict", "meta_multiline", "message")
    for s, j, w, vb, fc in product((False, True), repeat=5)
    if (not s) or (not j and (fc or (fn == "meta_strict" and w) or (fn == "message" and vb)))
]

matrix(TEXT_PY, "m138_core_text_metadata_and_message_clean_matrix", (
    "def metadata_text_is_clean(value: object, *, allow_newline: bool = False) -> bool:",
    "if char in _MEANINGFUL_JOINERS or (allow_newline and char in _METADATA_TEXT_WHITESPACE):",
    "if unicodedata.category(char) in _METADATA_TEXT_FORBIDDEN_CATEGORIES:",
    "def message_text_is_clean(value: object) -> bool:",
    "if char in _VISUALLY_BLANK_CHARS:",
    "if unicodedata.category(char) in _MESSAGE_TEXT_FORBIDDEN_CATEGORIES:",
), observable_rows(computed_rows(TXT_CL_ITEMS, _core_text_clean_model), _core_text_clean_model, TXT_CL_FAULTS),
    _core_text_clean_model, TXT_CL_FAULTS, gap=1400)


def _tpl_correction_author_and_opt_model(state, fault):
    is_str, stripped, len_ok, clean, vis_blank, invis = state
    if (not is_str or not stripped or not len_ok) and fault != "allow-shape":
        return "422_invalid"
    if (not clean or vis_blank or invis) and fault != "allow-invisible":
        return "422_invalid"
    return "accepted"


TPL_CA_FAULTS = ("allow-shape", "allow-invisible")
TPL_CA_ITEMS = [
    (f"s{int(s)}-st{int(st)}-l{int(l)}-cl{int(cl)}-vb{int(vb)}-iv{int(iv)}", (s, st, l, cl, vb, iv))
    for s, st, l, cl, vb, iv in product((False, True), repeat=6)
    if not (s and st and l and cl and not vb and not iv)
]

matrix(TEMPLATES_PY, "m138_templates_correction_author_id_matrix", (
    "if not isinstance(author_id, str) or not author_id.strip() or len(author_id) > 36:",
    'raise HTTPException(status_code=422, detail="correction author_id is invalid")',
    "author_id != author_id.strip()",
    "or not metadata_text_is_clean(author_id)",
    "or has_visually_blank_chars(author_id)",
    "or has_invisible_metadata_chars(author_id)",
), observable_rows(computed_rows(TPL_CA_ITEMS, _tpl_correction_author_and_opt_model), _tpl_correction_author_and_opt_model, TPL_CA_FAULTS),
    _tpl_correction_author_and_opt_model, TPL_CA_FAULTS, gap=700)


def _tpl_build_settings_bounds_model(state, fault):
    md_kind, md_len_ok, rounds_kind, rounds_range_ok = state
    if md_kind != "none":
        if md_kind != "str" and fault != "allow-non-str-md":
            return "422_md_type"
        if not md_len_ok and fault != "allow-overlong-md":
            return "422_md_len"
    if rounds_kind != "none":
        if rounds_kind != "int" and fault != "allow-bad-rounds-type":
            return "422_rounds"
        if not rounds_range_ok and fault != "allow-bad-rounds-range":
            return "422_rounds"
    return "ok"


TPL_BS_FAULTS = ("allow-non-str-md", "allow-overlong-md", "allow-bad-rounds-type", "allow-bad-rounds-range")
TPL_BS_ITEMS = [
    (f"md_{mk}-ml{int(ml)}-rk_{rk}-rr{int(rr)}", (mk, ml, rk, rr))
    for mk in ("none", "str", "int")
    for ml in (False, True)
    for rk in ("none", "int", "bool", "float")
    for rr in (False, True)
    if (mk == "none" or ml or mk == "str") and not (mk in ("none", "str") and (mk == "none" or ml) and rk in ("none", "int") and (rk == "none" or rr))
]

matrix(TEMPLATES_PY, "m138_templates_build_settings_bounds", (
    "if team_config_markdown is not None:",
    "if not isinstance(team_config_markdown, str):",
    "if len(team_config_markdown) > _MAX_TEAM_CONFIG_CHARS:",
    "if default_max_rounds is not None:",
    "not isinstance(default_max_rounds, int)",
    "or isinstance(default_max_rounds, bool)",
    "or not 1 <= default_max_rounds <= _MAX_DEFAULT_MAX_ROUNDS",
), observable_rows(computed_rows(TPL_BS_ITEMS, _tpl_build_settings_bounds_model), _tpl_build_settings_bounds_model, TPL_BS_FAULTS),
    _tpl_build_settings_bounds_model, TPL_BS_FAULTS, gap=800)


def _tpl_correction_opt_id_model(state, fault):
    field_name, is_str, len_ok, stripped, clean, vis_blank, invis, non_empty = state
    if (not is_str or not len_ok) and fault != "allow-shape":
        return "422_opt_invalid"
    if (not stripped or not clean or vis_blank or invis or not non_empty) and fault != "allow-dirty":
        return "422_opt_invalid"
    return "accepted"


TPL_OI_FAULTS = ("allow-shape", "allow-dirty")
TPL_OI_ITEMS = [
    (f"{fn}-s{int(s)}-l{int(l)}-st{int(st)}-cl{int(cl)}-vb{int(vb)}-iv{int(iv)}-ne{int(ne)}", (fn, s, l, st, cl, vb, iv, ne))
    for fn in ("source_approval_id", "doc_id")
    for s, l, st, cl, vb, iv, ne in (
        (False, True, True, True, False, False, True),
        (True, False, True, True, False, False, True),
        (True, True, False, True, False, False, True),
        (True, True, True, False, False, False, True),
        (True, True, True, True, True, False, True),
        (True, True, True, True, False, True, True),
        (True, True, True, True, False, False, False),
        (True, True, False, False, False, False, True),
        (True, True, True, False, True, False, True),
        (True, True, True, True, True, True, True),
    )
]

matrix(TEMPLATES_PY, "m138_templates_correction_optional_id_matrix", (
    'for optional in ("source_approval_id", "doc_id"):',
    "if opt is not None and (not isinstance(opt, str) or len(opt) > 36):",
    "opt != opt.strip()",
    "or not metadata_text_is_clean(opt)",
    "or has_visually_blank_chars(opt)",
    "or has_invisible_metadata_chars(opt)",
    "or not opt",
), observable_rows(computed_rows(TPL_OI_ITEMS, _tpl_correction_opt_id_model), _tpl_correction_opt_id_model, TPL_OI_FAULTS),
    _tpl_correction_opt_id_model, TPL_OI_FAULTS, gap=700)


def run_checks(*, mutate: bool = False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
