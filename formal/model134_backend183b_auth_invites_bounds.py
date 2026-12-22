"""Bounded Wave 183B backend auth, Google OAuth, rate limit adapters and invites (model134).

Anchors only already-merged production files on main (88da4a1), Wave 183B:
- backend/app/api/invites_agent.py
- backend/app/api/invites_basic.py
- backend/app/auth/google_oauth.py
- backend/app/auth/rate_limit_adapters.py
- backend/app/auth/routes.py

All family IDs use the unique prefix ``m134_`` to avoid collisions.
Deliberately excludes all in-flight PR files (#568/#569/#571).
"""

from collections import defaultdict
import re
import unicodedata

from model126_backend178b_delivery_routine_share_bounds import register_matrix

MODEL = "wave197a-backend183b-auth-invites-bounds"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []

INVITES_AGENT_PY = "backend/app/api/invites_agent.py"
INVITES_BASIC_PY = "backend/app/api/invites_basic.py"
GOOGLE_OAUTH_PY = "backend/app/auth/google_oauth.py"
RATE_LIMIT_ADAPTERS_PY = "backend/app/auth/rate_limit_adapters.py"
AUTH_ROUTES_PY = "backend/app/auth/routes.py"

_FORBIDDEN_CLAIM_CATEGORIES = frozenset({"Cc", "Cf", "Cs", "Zl", "Zp"})
_PICTURE_FORBIDDEN_CHARS = frozenset({chr(34), chr(39), "<", ">", "\\", "`"})
_MAX_GOOGLE_JWKS_BYTES = 256 * 1024
_MAX_GOOGLE_JWKS_KEYS = 64
_JWKS_CACHE_TTL_SECONDS = 6 * 3600
_JWKS_FORCE_REFRESH_COOLDOWN = 60.0
_NAME_KEY_MAX_LENGTH = 64
_SAFE_USERNAME_CHAR_RE = re.compile(r"[^a-z0-9_.-]+")


def matrix(path, family, fragments, rows, evaluate, faults, *, gap=900):
    register_matrix(CHECKS, SOURCE_ANCHORS, path, family, fragments, rows, evaluate, faults, gap=gap)


def observable_rows(rows, evaluate, faults):
    for name, state, expected in rows:
        if any(evaluate(state, fault) != expected for fault in faults):
            yield name, state, expected


def computed_rows(items, evaluate):
    for name, state in items:
        yield name, state, evaluate(state, None)


# ==============================================================================
# 1. backend/app/api/invites_agent.py
# ==============================================================================

def _ia_token_guard_model(state, fault):
    is_str, length, canonical = state
    if not is_str:
        return 404
    if length > 64 and fault != "allow-len-65":
        return 404
    if not canonical and fault != "allow-noncanonical":
        return 404
    return 200


IA_TOK_FAULTS = ("allow-len-65", "allow-noncanonical")
IA_TOK_ITEMS = [
    ("len-65-canon", (True, 65, True)),
    ("len-100-canon", (True, 100, True)),
    ("len-64-noncanon", (True, 64, False)),
    ("len-10-noncanon", (True, 10, False)),
    ("len-0-noncanon", (True, 0, False)),
    ("len-65-noncanon", (True, 65, False)),
]

matrix(INVITES_AGENT_PY, "m134_ia_canonical_invite_token_guard", (
    "def _require_canonical_invite_token(token: str) -> None:",
    "if not isinstance(token, str) or len(token) > 64 or not nonce_identifier_is_canonical(token):",
    "raise HTTPException(status_code=404, detail=\"邀请链接不存在或已失效\")",
), observable_rows(computed_rows(IA_TOK_ITEMS, _ia_token_guard_model), _ia_token_guard_model, IA_TOK_FAULTS),
    _ia_token_guard_model, IA_TOK_FAULTS, gap=240)


def _ia_sig_exact_model(state, fault):
    sig, meta_clean = state
    if not isinstance(sig, str):
        return False
    if fault != "skip-min-len" and len(sig) < 10:
        return False
    if fault != "skip-max-len" and len(sig) > 200:
        return False
    if fault != "allow-padding" and sig != sig.strip():
        return False
    if fault != "allow-inner-ws" and any(ch.isspace() for ch in sig):
        return False
    if fault != "allow-dirty-meta" and not meta_clean:
        return False
    return True


IA_SIG_FAULTS = ("skip-min-len", "skip-max-len", "allow-padding", "allow-inner-ws", "allow-dirty-meta")
IA_SIG_ITEMS = [
    ("empty", ("", True)),
    ("len-9", ("a" * 9, True)),
    ("len-10", ("a" * 10, True)),
    ("len-200", ("a" * 200, True)),
    ("len-201", ("a" * 201, True)),
    ("len-256", ("0" * 256, True)),
    ("lead-space", (" " + "a" * 12, True)),
    ("trail-space", ("a" * 12 + " ", True)),
    ("lead-newline", ("\n" + "a" * 12, True)),
    ("trail-tab", ("a" * 12 + "\t", True)),
    ("inner-space", ("aaaaaa bbbbbb", True)),
    ("inner-newline", ("aaaaaa\nbbbbbb", True)),
    ("inner-tab", ("aaaaaa\tbbbbbb", True)),
    ("dirty-meta-1", ("a" * 20, False)),
    ("dirty-meta-2", ("0x" + "f" * 130, False)),
    ("len-9-dirty", ("x" * 9, False)),
]

matrix(INVITES_AGENT_PY, "m134_ia_signature_text_is_exact", (
    "def _signature_text_is_exact(signature: str) -> bool:",
    "and 10 <= len(signature) <= 200",
    "and signature == signature.strip()",
    "and not any(ch.isspace() for ch in signature)",
    "and metadata_text_is_clean(signature)",
), observable_rows(computed_rows(IA_SIG_ITEMS, _ia_sig_exact_model), _ia_sig_exact_model, IA_SIG_FAULTS),
    _ia_sig_exact_model, IA_SIG_FAULTS, gap=300)


def _ia_status_proof_precedence_model(state, fault):
    hdr_addr, qry_addr, hdr_nonce, qry_nonce, hdr_sig, qry_sig = state
    raw_addr = qry_addr if (fault == "query-wins" and qry_addr is not None) else (hdr_addr if hdr_addr is not None else qry_addr)
    raw_nonce = qry_nonce if (fault == "query-wins" and qry_nonce is not None) else (hdr_nonce if hdr_nonce is not None else qry_nonce)
    raw_sig = qry_sig if (fault == "query-wins" and qry_sig is not None) else (hdr_sig if hdr_sig is not None else qry_sig)
    if not raw_addr or len(raw_addr) != 42:
        return (422, "bad_addr")
    if not raw_nonce or len(raw_nonce) > 128:
        return (422, "bad_nonce")
    if not raw_sig or len(raw_sig) < 10 or len(raw_sig) > 200 or any(c.isspace() for c in raw_sig):
        return (422, "bad_sig")
    return (200, (raw_addr, raw_nonce, raw_sig))


IA_PREF_FAULTS = ("query-wins",)
VALID_ADDR_A = "0x" + "a" * 40
VALID_ADDR_B = "0x" + "b" * 40
IA_PREF_ITEMS = [
    ("hdr-addr-beats-qry", (VALID_ADDR_A, VALID_ADDR_B, "nonce1", "nonce1", "0x" + "1" * 20, "0x" + "1" * 20)),
    ("hdr-nonce-beats-qry", (VALID_ADDR_A, VALID_ADDR_A, "hdr_n", "qry_n", "0x" + "1" * 20, "0x" + "1" * 20)),
    ("hdr-sig-beats-qry", (VALID_ADDR_A, VALID_ADDR_A, "nonce1", "nonce1", "0x" + "2" * 20, "0x" + "3" * 20)),
    ("hdr-empty-blocks-qry", ("", VALID_ADDR_B, "nonce1", "nonce1", "0x" + "1" * 20, "0x" + "1" * 20)),
    ("hdr-all-override", (VALID_ADDR_A, VALID_ADDR_B, "n_hdr", "n_qry", "0x" + "4" * 20, "0x" + "5" * 20)),
]

matrix(INVITES_AGENT_PY, "m134_ia_status_header_precedence", (
    "raw_address = x_mapr_address if x_mapr_address is not None else address",
    "raw_nonce = x_mapr_nonce if x_mapr_nonce is not None else nonce",
    "raw_signature = x_mapr_signature if x_mapr_signature is not None else signature",
), observable_rows(computed_rows(IA_PREF_ITEMS, _ia_status_proof_precedence_model), _ia_status_proof_precedence_model, IA_PREF_FAULTS),
    _ia_status_proof_precedence_model, IA_PREF_FAULTS, gap=240)


def _ia_status_proof_validation_model(state, fault):
    addr_len, nonce_len, nonce_canon, sig_exact = state
    if addr_len != 42 and fault != "skip-addr-len":
        return 422
    if (nonce_len == 0 or nonce_len > 128 or not nonce_canon) and fault != "skip-nonce-check":
        return 422
    if not sig_exact and fault != "skip-sig-check":
        return 422
    return 200


IA_PV_FAULTS = ("skip-addr-len", "skip-nonce-check", "skip-sig-check")
IA_PV_ITEMS = [
    ("addr-41", (41, 16, True, True)),
    ("addr-43", (43, 16, True, True)),
    ("addr-0", (0, 16, True, True)),
    ("nonce-0", (42, 0, True, True)),
    ("nonce-129", (42, 129, True, True)),
    ("nonce-noncanon", (42, 16, False, True)),
    ("sig-bad", (42, 16, True, False)),
    ("all-bad", (10, 200, False, False)),
]

matrix(INVITES_AGENT_PY, "m134_ia_status_proof_bounds", (
    "or len(raw_address) != 42",
    "or len(raw_nonce) > 128",
    "or not nonce_identifier_is_canonical(raw_nonce)",
    "or not _signature_text_is_exact(raw_signature)",
    "raise HTTPException(status_code=422, detail=\"Missing or malformed signed proof\")",
), observable_rows(computed_rows(IA_PV_ITEMS, _ia_status_proof_validation_model), _ia_status_proof_validation_model, IA_PV_FAULTS),
    _ia_status_proof_validation_model, IA_PV_FAULTS, gap=300)


def _ia_deliver_status_model(state, fault):
    status, kind, expired, has_seat, agent_ok, seat_removed, room_active = state
    if status == "pending":
        if expired and fault != "allow-expired-pending":
            return (410, "expired")
        return (200, "pending")
    if status == "denied":
        return (410, "denied") if fault == "denied-as-410" else (409, "denied")
    if status == "revoked":
        return (409, "revoked") if fault == "revoked-as-409" else (410, "revoked")
    if status == "expired":
        return (409, "expired") if fault == "expired-as-409" else (410, "expired")
    if kind != "agent":
        return (200, "consumed") if fault == "allow-human-kind" else (409, "not_agent")
    if not has_seat:
        return (409, "unavailable")
    if not agent_ok and fault != "skip-agent-check":
        return (409, "unavailable")
    if seat_removed and fault != "allow-removed-seat":
        return (409, "revoked_seat")
    if not room_active and fault != "allow-closed-room":
        return (404, "room_closed")
    return (200, "consumed")


IA_DEL_FAULTS = (
    "allow-expired-pending",
    "denied-as-410",
    "revoked-as-409",
    "expired-as-409",
    "allow-human-kind",
    "skip-agent-check",
    "allow-removed-seat",
    "allow-closed-room",
)
IA_DEL_ITEMS = [
    ("pending-expired", ("pending", "agent", True, False, False, False, True)),
    ("denied", ("denied", "agent", False, False, False, False, True)),
    ("revoked", ("revoked", "agent", False, False, False, False, True)),
    ("expired", ("expired", "agent", False, False, False, False, True)),
    ("human-kind", ("approved", "human", False, True, True, False, True)),
    ("consumed-human-kind", ("consumed", "human", False, True, True, False, True)),
    ("approved-bad-agent", ("approved", "agent", False, True, False, False, True)),
    ("consumed-bad-agent", ("consumed", "agent", False, True, False, False, True)),
    ("approved-removed-seat", ("approved", "agent", False, True, True, True, True)),
    ("consumed-removed-seat", ("consumed", "agent", False, True, True, True, True)),
    ("approved-closed-room", ("approved", "agent", False, True, True, False, False)),
    ("consumed-closed-room", ("consumed", "agent", False, True, True, False, False)),
]

matrix(INVITES_AGENT_PY, "m134_ia_deliver_or_raise_state_machine", (
    "if status == \"denied\":",
    "raise HTTPException(status_code=409, detail=\"加入申请已被拒绝\")",
    "if status == \"revoked\":",
    "raise HTTPException(status_code=410, detail=\"邀请链接已停用\")",
    "if status == \"expired\":",
    "raise HTTPException(status_code=410, detail=\"加入申请已过期\")",
    "if redemption.kind != \"agent\":",
    "if seat.removed_at is not None:",
    "raise HTTPException(status_code=409, detail=\"Registration revoked\")",
    "if room is None or not room.is_active:",
    "raise HTTPException(status_code=404, detail=\"房间不存在或已关闭\")",
), observable_rows(computed_rows(IA_DEL_ITEMS, _ia_deliver_status_model), _ia_deliver_status_model, IA_DEL_FAULTS),
    _ia_deliver_status_model, IA_DEL_FAULTS, gap=1400)


def _ia_redemption_public_model(state, fault):
    has_deny, has_token, has_seat, has_room, has_agent_user = state
    keys = ["status", "redemption_id", "approved_scopes"]
    if has_deny:
        keys.append("deny_reason")
    if has_token and fault != "drop-token":
        keys.append("agent_token")
    if has_seat:
        keys.extend(["seat_id", "room_id"])
    if has_room:
        keys.extend(["room_id", "xmtp_group_id"])
    if has_agent_user and fault != "drop-agent-uid":
        keys.append("agent_user_id")
    return tuple(keys)


IA_PUB_FAULTS = ("drop-token", "drop-agent-uid")
IA_PUB_ITEMS = [
    (f"d{int(d)}-t{int(t)}-s{int(s)}-r{int(r)}-u{int(u)}", (d, t, s, r, u))
    for d in (False, True)
    for t in (False, True)
    for s in (False, True)
    for r in (False, True)
    for u in (False, True)
]

matrix(INVITES_AGENT_PY, "m134_ia_redemption_public_fields", (
    "if redemption.deny_reason:",
    "if agent_token is not None:",
    "if seat is not None:",
    "if room is not None:",
    "if redemption.agent_user_id:",
), observable_rows(computed_rows(IA_PUB_ITEMS, _ia_redemption_public_model), _ia_redemption_public_model, IA_PUB_FAULTS),
    _ia_redemption_public_model, IA_PUB_FAULTS, gap=240)


def _ia_invite_state_gate_model(state, fault):
    inv_state, requires_approval = state
    if inv_state == "revoked":
        return (200, "pending") if fault == "allow-revoked" else (410, "revoked")
    if inv_state == "expired":
        return (200, "pending") if fault == "allow-expired" else (410, "expired")
    return (200, "pending" if requires_approval else "consumed")


IA_ISG_FAULTS = ("allow-revoked", "allow-expired")
IA_ISG_ITEMS = [
    ("revoked-approval", ("revoked", True)),
    ("revoked-direct", ("revoked", False)),
    ("expired-approval", ("expired", True)),
    ("expired-direct", ("expired", False)),
]

matrix(INVITES_AGENT_PY, "m134_ia_register_invite_state_gate", (
    "state = _invite_state(invite, now)",
    "if state == \"revoked\":",
    "raise HTTPException(status_code=410, detail=\"邀请链接已停用\")",
    "if state == \"expired\":",
    "raise HTTPException(status_code=410, detail=\"邀请链接已过期\")",
), observable_rows(computed_rows(IA_ISG_ITEMS, _ia_invite_state_gate_model), _ia_invite_state_gate_model, IA_ISG_FAULTS),
    _ia_invite_state_gate_model, IA_ISG_FAULTS, gap=240)


def _ia_pending_ttl_cap_model(state, fault):
    invite_exp, now_plus_ttl = state
    if fault == "ignore-invite-exp":
        return now_plus_ttl
    return min(invite_exp, now_plus_ttl)


IA_TTL_FAULTS = ("ignore-invite-exp",)
IA_TTL_ITEMS = [
    ("invite-shorter-1h", (1000, 5000)),
    ("invite-shorter-1s", (999, 1000)),
    ("invite-shorter-1d", (86400, 172800)),
    ("invite-much-shorter", (60, 86400)),
]

matrix(INVITES_AGENT_PY, "m134_ia_pending_redemption_expires_at_bounded", (
    "expires_at=min(as_utc(invite.expires_at), now + PENDING_REDEMPTION_TTL),",
), observable_rows(computed_rows(IA_TTL_ITEMS, _ia_pending_ttl_cap_model), _ia_pending_ttl_cap_model, IA_TTL_FAULTS),
    _ia_pending_ttl_cap_model, IA_TTL_FAULTS, gap=120)


# ==============================================================================
# 2. backend/app/api/invites_basic.py
# ==============================================================================

def _ib_info_guard_model(state, fault):
    is_str, length, canonical, revoked, expired = state
    if not is_str or length > 64 or not canonical:
        return 200 if fault == "skip-token-check" else 404
    if revoked:
        return 200 if fault == "allow-revoked" else 410
    if expired:
        return 200 if fault == "allow-expired" else 410
    return 200


IB_INFO_FAULTS = ("skip-token-check", "allow-revoked", "allow-expired")
IB_INFO_ITEMS = [
    ("non-str", (False, 10, True, False, False)),
    ("len-65", (True, 65, True, False, False)),
    ("non-canonical", (True, 32, False, False, False)),
    ("revoked", (True, 32, True, True, False)),
    ("expired", (True, 32, True, False, True)),
    ("revoked-and-expired", (True, 32, True, True, True)),
]

matrix(INVITES_BASIC_PY, "m134_ib_get_invite_info_guards", (
    "if not isinstance(token, str) or len(token) > 64 or not nonce_identifier_is_canonical(token):",
    "raise HTTPException(status_code=404, detail=\"邀请链接不存在或已失效\")",
    "if invite.revoked_at is not None:",
    "raise HTTPException(status_code=410, detail=\"邀请链接已停用\")",
    "if as_utc(invite.expires_at) <= now:",
    "raise HTTPException(status_code=410, detail=\"邀请链接已过期\")",
), observable_rows(computed_rows(IB_INFO_ITEMS, _ib_info_guard_model), _ib_info_guard_model, IB_INFO_FAULTS),
    _ib_info_guard_model, IB_INFO_FAULTS, gap=300)


def _ib_usage_math_model(state, fault):
    raw_max, raw_count, used_at_set = state
    max_uses = raw_max or 1
    use_count = raw_count or 0
    if max_uses == 1 and used_at_set and use_count == 0 and fault != "skip-legacy-single":
        use_count = 1
    remaining = (max_uses - use_count) if fault == "allow-neg-remaining" else max(max_uses - use_count, 0)
    return (max_uses, use_count, remaining)


IB_USE_FAULTS = ("skip-legacy-single", "allow-neg-remaining")
IB_USE_ITEMS = [
    ("legacy-single-used", (1, 0, True)),
    ("legacy-none-max-used", (None, 0, True)),
    ("legacy-zero-max-used", (0, None, True)),
    ("overused-1-2", (1, 2, True)),
    ("overused-5-8", (5, 8, False)),
    ("overused-10-11", (10, 11, False)),
    ("overused-2-5", (2, 5, True)),
]

matrix(INVITES_BASIC_PY, "m134_ib_invite_usage_and_legacy_single_use", (
    "max_uses = invite.max_uses or 1",
    "use_count = invite.use_count or 0",
    "if max_uses == 1 and invite.used_at is not None and use_count == 0:",
    "use_count = 1",
    "\"remaining_uses\": max(max_uses - use_count, 0),",
), observable_rows(computed_rows(IB_USE_ITEMS, _ib_usage_math_model), _ib_usage_math_model, IB_USE_FAULTS),
    _ib_usage_math_model, IB_USE_FAULTS, gap=480)


def _ib_nonce_target_model(state, fault):
    action, exists = state
    table = "RoomInvite" if action in ("invite_redeem", "agent_register") else "Room"
    if fault == "always-room":
        table = "Room"
    if not exists and fault != "skip-exists":
        return (404, table)
    return (200, table)


IB_NONCE_FAULTS = ("always-room", "skip-exists")
IB_NONCE_ITEMS = [
    ("redeem-found", ("invite_redeem", True)),
    ("redeem-missing", ("invite_redeem", False)),
    ("agent-reg-found", ("agent_register", True)),
    ("agent-reg-missing", ("agent_register", False)),
    ("other-missing", ("room_action", False)),
]

matrix(INVITES_BASIC_PY, "m134_ib_issue_signature_nonce_target_routing", (
    "if payload.action in (ACTION_INVITE_REDEEM, ACTION_AGENT_REGISTER):",
    "resource_exists = (await db.get(RoomInvite, payload.resource)) is not None",
    "resource_exists = (await db.get(Room, payload.resource)) is not None",
    "if not resource_exists:",
    "raise HTTPException(status_code=404, detail=\"签名目标不存在\")",
), observable_rows(computed_rows(IB_NONCE_ITEMS, _ib_nonce_target_model), _ib_nonce_target_model, IB_NONCE_FAULTS),
    _ib_nonce_target_model, IB_NONCE_FAULTS, gap=240)


def _ib_list_invites_join_model(state, fault):
    rows_count, invite_present_count, role = state
    if rows_count == 0:
        return "PermissionDenied"
    if role != "owner" and fault != "allow-non-owner":
        return "PermissionDenied"
    if fault == "include-null-invite":
        return rows_count
    return invite_present_count


IB_LIST_FAULTS = ("allow-non-owner", "include-null-invite")
IB_LIST_ITEMS = [
    ("member-role", (2, 2, "member")),
    ("viewer-role", (1, 0, "viewer")),
    ("owner-empty-room-outerjoin", (1, 0, "owner")),
    ("owner-null-plus-real", (3, 2, "owner")),
]

matrix(INVITES_BASIC_PY, "m134_ib_list_room_invites_single_join_owner_gate", (
    "if not rows:",
    "raise PermissionDenied(\"No access to this room\")",
    "ensure_room_role(room, permission, min_role=\"owner\")",
    "invites = [invite for invite, _, _ in rows if invite is not None]",
), observable_rows(computed_rows(IB_LIST_ITEMS, _ib_list_invites_join_model), _ib_list_invites_join_model, IB_LIST_FAULTS),
    _ib_list_invites_join_model, IB_LIST_FAULTS, gap=240)


# ==============================================================================
# 3. backend/app/auth/google_oauth.py
# ==============================================================================

def _go_claim_clean_model(state, fault):
    text = state
    for ch in text:
        if fault != "allow-space" and ch.isspace():
            return False
        if fault != "allow-cc-cf" and unicodedata.category(ch) in _FORBIDDEN_CLAIM_CATEGORIES:
            return False
    return True


GO_CC_FAULTS = ("allow-space", "allow-cc-cf")
GO_CC_ITEMS = [
    ("space", "a b"),
    ("tab", "a\tb"),
    ("newline", "a\nb"),
    ("cr", "a\rb"),
    ("nbsp", "a\u00a0b"),
    ("nul", "a\x00b"),
    ("bel", "a\x07b"),
    ("esc", "a\x1bb"),
    ("del", "a\x7fb"),
    ("zwsp", "a\u200bb"),
    ("zwnj", "a\u200cb"),
    ("rlo", "a\u202eb"),
    ("lri", "a\u2066b"),
    ("bom", "\ufeffa"),
    ("line-sep", "a\u2028b"),
    ("para-sep", "a\u2029b"),
]

matrix(GOOGLE_OAUTH_PY, "m134_go_claim_text_is_clean", (
    "_FORBIDDEN_CLAIM_CATEGORIES = frozenset({\"Cc\", \"Cf\", \"Cs\", \"Zl\", \"Zp\"})",
    "def _claim_text_is_clean(value: str) -> bool:",
    "not ch.isspace() and unicodedata.category(ch) not in _FORBIDDEN_CLAIM_CATEGORIES",
), observable_rows(computed_rows(GO_CC_ITEMS, _go_claim_clean_model), _go_claim_clean_model, GO_CC_FAULTS),
    _go_claim_clean_model, GO_CC_FAULTS, gap=300)


def _go_exact_text_model(state, fault):
    val, max_len = state
    if not isinstance(val, str):
        return False
    if not val:
        return False
    if fault != "skip-max-len" and len(val) > max_len:
        return False
    if fault != "allow-padded" and val != val.strip():
        return False
    return True


GO_EX_FAULTS = ("skip-max-len", "allow-padded")
GO_EX_ITEMS = [
    ("lead-space-255", (" abc", 255)),
    ("trail-space-255", ("abc ", 255)),
    ("both-space-255", (" abc ", 255)),
    ("lead-tab", ("\tabc", 255)),
    ("trail-nl", ("abc\n", 255)),
    ("over-255", ("a" * 256, 255)),
    ("over-8192", ("t" * 8193, 8192)),
    ("exact-pad-8192", (" " + "t" * 100, 8192)),
]

matrix(GOOGLE_OAUTH_PY, "m134_go_machine_and_transport_text_exact", (
    "def _machine_claim_text_is_exact(value: object, *, max_length: int = 255) -> bool:",
    "and len(value) <= max_length",
    "and value == value.strip()",
), observable_rows(computed_rows(GO_EX_ITEMS, _go_exact_text_model), _go_exact_text_model, GO_EX_FAULTS),
    _go_exact_text_model, GO_EX_FAULTS, gap=240)


def _go_picture_url_model(state, fault):
    pic = state
    if fault != "allow-http" and not pic.startswith("https://"):
        return None
    if fault != "allow-len-513" and len(pic) > 512:
        return None
    if not _go_claim_clean_model(pic, None):
        return None
    if fault != "allow-html-chars" and any(ch in _PICTURE_FORBIDDEN_CHARS for ch in pic):
        return None
    return pic


GO_PIC_FAULTS = ("allow-http", "allow-len-513", "allow-html-chars")
GO_PIC_ITEMS = [
    ("http-pic", "http://lh3.googleusercontent.com/a.png"),
    ("len-513", "https://lh3.googleusercontent.com/" + "a" * 479),
    ("double-quote", 'https://lh3.googleusercontent.com/a"b.png'),
    ("single-quote", "https://lh3.googleusercontent.com/a'b.png"),
    ("lt", "https://lh3.googleusercontent.com/a<b.png"),
    ("gt", "https://lh3.googleusercontent.com/a>b.png"),
    ("backslash", "https://lh3.googleusercontent.com/a\\b.png"),
    ("backtick", "https://lh3.googleusercontent.com/a`b.png"),
]

matrix(GOOGLE_OAUTH_PY, "m134_go_picture_url_strict_sanitization", (
    "_PICTURE_FORBIDDEN_CHARS = frozenset({chr(34), chr(39), \"<\", \">\", \"\\\\\", \"`\"})",
    "def _picture_url_is_clean(value: str) -> bool:",
    "return _claim_text_is_clean(value) and not any(ch in _PICTURE_FORBIDDEN_CHARS for ch in value)",
    "if pic.startswith(\"https://\") and len(pic) <= 512 and _picture_url_is_clean(pic):",
), observable_rows(computed_rows(GO_PIC_ITEMS, _go_picture_url_model), _go_picture_url_model, GO_PIC_FAULTS),
    _go_picture_url_model, GO_PIC_FAULTS, gap=12000)


def _go_jwks_bounds_model(state, fault):
    byte_len, key_count, valid_mapped = state
    max_bytes = _MAX_GOOGLE_JWKS_BYTES * 2 if fault == "double-bytes" else _MAX_GOOGLE_JWKS_BYTES
    max_keys = _MAX_GOOGLE_JWKS_KEYS * 2 if fault == "double-keys" else _MAX_GOOGLE_JWKS_KEYS
    if byte_len > max_bytes:
        return (503, "too_large")
    if key_count > max_keys:
        return (503, "too_many_keys")
    if valid_mapped == 0 and fault != "allow-empty-keys":
        return (503, "empty_keys")
    return (200, "ok")


GO_JWKS_FAULTS = ("double-bytes", "double-keys", "allow-empty-keys")
GO_JWKS_ITEMS = [
    ("bytes-over-1", (_MAX_GOOGLE_JWKS_BYTES + 1, 2, 2)),
    ("bytes-300k", (300 * 1024, 2, 2)),
    ("bytes-512k", (512 * 1024, 2, 2)),
    ("keys-65", (1024, 65, 65)),
    ("keys-80", (1024, 80, 80)),
    ("keys-128", (1024, 128, 128)),
    ("empty-mapped-0", (1024, 0, 0)),
    ("empty-mapped-3-bad", (1024, 3, 0)),
]

matrix(GOOGLE_OAUTH_PY, "m134_go_jwks_size_and_key_bounds", (
    "_MAX_GOOGLE_JWKS_BYTES = 256 * 1024",
    "_MAX_GOOGLE_JWKS_KEYS = 64",
    "if len(body) > _MAX_GOOGLE_JWKS_BYTES:",
    "if not isinstance(keys, list) or len(keys) > _MAX_GOOGLE_JWKS_KEYS:",
    "if not mapped:",
), observable_rows(computed_rows(GO_JWKS_ITEMS, _go_jwks_bounds_model), _go_jwks_bounds_model, GO_JWKS_FAULTS),
    _go_jwks_bounds_model, GO_JWKS_FAULTS, gap=5000)


def _go_jwks_cooldown_model(state, fault):
    elapsed, cooldown = state
    if fault == "no-cooldown":
        return "refresh"
    if elapsed >= cooldown:
        return "refresh"
    return "reject_401"


GO_CD_FAULTS = ("no-cooldown",)
GO_CD_ITEMS = [
    ("elapsed-0", (0.0, _JWKS_FORCE_REFRESH_COOLDOWN)),
    ("elapsed-1", (1.0, _JWKS_FORCE_REFRESH_COOLDOWN)),
    ("elapsed-30", (30.0, _JWKS_FORCE_REFRESH_COOLDOWN)),
    ("elapsed-59-9", (59.9, _JWKS_FORCE_REFRESH_COOLDOWN)),
]

matrix(GOOGLE_OAUTH_PY, "m134_go_jwks_force_refresh_cooldown", (
    "_JWKS_FORCE_REFRESH_COOLDOWN = 60.0",
    "if now - last_forced >= _JWKS_FORCE_REFRESH_COOLDOWN:",
    "raise HTTPException(status_code=401, detail=\"无法识别的 Google 签名密钥\")",
), observable_rows(computed_rows(GO_CD_ITEMS, _go_jwks_cooldown_model), _go_jwks_cooldown_model, GO_CD_FAULTS),
    _go_jwks_cooldown_model, GO_CD_FAULTS, gap=6500)


def _go_verify_token_gates_model(state, fault):
    client_id_ok, cred_exact, cred_clean, alg, kid_ok, sub_ok, email_verified = state
    if not client_id_ok:
        return 503
    if not cred_exact or not cred_clean:
        return 401
    if alg != "RS256" and fault != "allow-hs256":
        return 401
    if not kid_ok and fault != "skip-kid":
        return 401
    if not sub_ok and fault != "skip-sub":
        return 401
    if email_verified is not True and fault != "allow-unverified-email":
        return 401
    return 200


GO_VT_FAULTS = ("allow-hs256", "skip-kid", "skip-sub", "allow-unverified-email")
GO_VT_ITEMS = [
    ("alg-hs256", (True, True, True, "HS256", True, True, True)),
    ("alg-none", (True, True, True, "none", True, True, True)),
    ("alg-es256", (True, True, True, "ES256", True, True, True)),
    ("kid-missing", (True, True, True, "RS256", False, True, True)),
    ("sub-bad", (True, True, True, "RS256", True, False, True)),
    ("email-false", (True, True, True, "RS256", True, True, False)),
    ("email-none", (True, True, True, "RS256", True, True, None)),
    ("email-str-true", (True, True, True, "RS256", True, True, "true")),
    ("email-int-1", (True, True, True, "RS256", True, True, 1)),
]

matrix(GOOGLE_OAUTH_PY, "m134_go_verify_id_token_gates", (
    "if header.get(\"alg\") != \"RS256\":",
    "if not isinstance(kid, str) or not kid:",
    "if claims.get(\"email_verified\") is not True:",
), observable_rows(computed_rows(GO_VT_ITEMS, _go_verify_token_gates_model), _go_verify_token_gates_model, GO_VT_FAULTS),
    _go_verify_token_gates_model, GO_VT_FAULTS, gap=2000)


def _go_constants_model(state, fault):
    key = state
    vals = {
        "ttl": _JWKS_CACHE_TTL_SECONDS,
        "cooldown": _JWKS_FORCE_REFRESH_COOLDOWN,
        "max_bytes": _MAX_GOOGLE_JWKS_BYTES,
        "max_keys": _MAX_GOOGLE_JWKS_KEYS,
    }
    return vals[key] * 2 if fault == "double-const" else vals[key]


GO_C_FAULTS = ("double-const",)
GO_C_ITEMS = [("ttl", "ttl"), ("cooldown", "cooldown"), ("max_bytes", "max_bytes"), ("max_keys", "max_keys")]

matrix(GOOGLE_OAUTH_PY, "m134_go_jwks_constants", (
    "_JWKS_CACHE_TTL_SECONDS = 6 * 3600",
    "_JWKS_FORCE_REFRESH_COOLDOWN = 60.0",
    "_MAX_GOOGLE_JWKS_BYTES = 256 * 1024",
    "_MAX_GOOGLE_JWKS_KEYS = 64",
), observable_rows(computed_rows(GO_C_ITEMS, _go_constants_model), _go_constants_model, GO_C_FAULTS),
    _go_constants_model, GO_C_FAULTS, gap=240)


def _go_display_name_cap_model(state, fault):
    norm_len, email_local_len = state
    cap = 256 if fault == "double-cap" else 128
    if norm_len > 0:
        return min(norm_len, cap)
    return min(email_local_len, cap)


GO_DN_FAULTS = ("double-cap",)
GO_DN_ITEMS = [
    ("name-129", (129, 10)),
    ("name-200", (200, 10)),
    ("local-129", (0, 129)),
    ("local-240", (0, 240)),
]

matrix(GOOGLE_OAUTH_PY, "m134_go_display_name_fallback_and_cap_128", (
    "display_name = normalized_name[:128] if normalized_name else cleaned_email.split(\"@\", 1)[0][:128]",
), observable_rows(computed_rows(GO_DN_ITEMS, _go_display_name_cap_model), _go_display_name_cap_model, GO_DN_FAULTS),
    _go_display_name_cap_model, GO_DN_FAULTS, gap=120)


# ==============================================================================
# 4. backend/app/auth/rate_limit_adapters.py
# ==============================================================================

def _rla_reservation_release_model(state, fault):
    in_redis, client_ok, eval_ok = state
    redis_lost = False
    trips_breaker = False
    if in_redis:
        if not client_ok:
            redis_lost = True
        elif not eval_ok:
            redis_lost = True
            trips_breaker = True
    fallback_released = False if fault == "skip-fallback-release" else True
    recorded_pending = False if fault == "skip-pending-release" else redis_lost
    return (fallback_released, recorded_pending, trips_breaker)


RLA_REL_FAULTS = ("skip-fallback-release", "skip-pending-release")
RLA_REL_ITEMS = [
    ("redis-ok", (True, True, True)),
    ("redis-client-none", (True, False, False)),
    ("redis-eval-fail", (True, True, False)),
    ("fallback-only", (False, False, False)),
]

matrix(RATE_LIMIT_ADAPTERS_PY, "m134_rla_reservation_release_compensation", (
    "rl._fallback_release(self.keys, self.member)",
    "if redis_release_lost:",
    "rl._record_pending_release(self.keys, self.member)",
), observable_rows(computed_rows(RLA_REL_ITEMS, _rla_reservation_release_model), _rla_reservation_release_model, RLA_REL_FAULTS),
    _rla_reservation_release_model, RLA_REL_FAULTS, gap=240)


def _rla_clear_keys_model(state, fault):
    endpoint, identifier, client_ip = state
    if identifier is not None:
        normalized = identifier if fault == "skip-casefold-trim" else identifier.strip().casefold()
        if not normalized:
            return None
        return (f"{endpoint}:acc:{normalized}",)
    return (f"{endpoint}:ip:{client_ip}",)


RLA_CLR_FAULTS = ("skip-casefold-trim",)
RLA_CLR_ITEMS = [
    ("upper-email", ("login", "USER@EXAMPLE.COM", "1.2.3.4")),
    ("padded-user", ("login", "  Alice  ", "1.2.3.4")),
    ("blank-id", ("login", "   ", "1.2.3.4")),
    ("empty-id", ("email_login", "", "1.2.3.4")),
    ("mixed-case", ("password_change", "AbC_123", "5.6.7.8")),
]

matrix(RATE_LIMIT_ADAPTERS_PY, "m134_rla_clear_attempts_key_normalization", (
    "if identifier is not None:",
    "normalized = identifier.strip().casefold()",
    "if not normalized:",
    "return",
    "keys = [f\"{endpoint}:acc:{normalized}\"]",
    "keys = [f\"{endpoint}:ip:{rl._client_ip(request)}\"]",
), observable_rows(computed_rows(RLA_CLR_ITEMS, _rla_clear_keys_model), _rla_clear_keys_model, RLA_CLR_FAULTS),
    _rla_clear_keys_model, RLA_CLR_FAULTS, gap=300)


def _rla_clear_lost_tracking_model(state, fault):
    client_ok, delete_ok = state
    redis_lost = (not client_ok) or (not delete_ok)
    trips_breaker = client_ok and not delete_ok
    fallback_cleared = False if fault == "skip-fallback-clear" else True
    pending_recorded = False if fault == "skip-pending-clear" else redis_lost
    return (fallback_cleared, pending_recorded, trips_breaker)


RLA_CLT_FAULTS = ("skip-fallback-clear", "skip-pending-clear")
RLA_CLT_ITEMS = [
    ("ok", (True, True)),
    ("client-none", (False, False)),
    ("delete-fail", (True, False)),
]

matrix(RATE_LIMIT_ADAPTERS_PY, "m134_rla_clear_attempts_lost_tracking", (
    "rl._fallback_clear(keys)",
    "if redis_clear_lost:",
    "rl._record_pending_clear(keys)",
), observable_rows(computed_rows(RLA_CLT_ITEMS, _rla_clear_lost_tracking_model), _rla_clear_lost_tracking_model, RLA_CLT_FAULTS),
    _rla_clear_lost_tracking_model, RLA_CLT_FAULTS, gap=240)


def _rla_sync_check_fallback_model(state, fault):
    client_ok, eval_outcome, shared_required = state
    if client_ok:
        if eval_outcome == "http_429":
            return ("trip_breaker" if fault == "trip-on-429" else "raise_429")
        if eval_outcome == "ok":
            return "redis_ok"
    if shared_required and fault != "fail-open-shared":
        return "raise_503"
    return "fallback_ok"


RLA_SF_FAULTS = ("trip-on-429", "fail-open-shared")
RLA_SF_ITEMS = [
    ("http-429-no-trip", (True, "http_429", False)),
    ("http-429-shared", (True, "http_429", True)),
    ("redis-down-shared", (False, "err", True)),
    ("redis-err-shared", (True, "err", True)),
]

matrix(RATE_LIMIT_ADAPTERS_PY, "m134_rla_sync_check_fail_closed_and_429", (
    "except HTTPException:",
    "raise",
    "if rl._shared_rate_limit_required():",
    "rl._raise_shared_rate_limit_unavailable()",
), observable_rows(computed_rows(RLA_SF_ITEMS, _rla_sync_check_fallback_model), _rla_sync_check_fallback_model, RLA_SF_FAULTS),
    _rla_sync_check_fallback_model, RLA_SF_FAULTS, gap=300)


# ==============================================================================
# 5. backend/app/auth/routes.py
# ==============================================================================

def _ar_storable_username_model(state, fault):
    has_invis, has_alnum, has_visible_alnum, norm_len, cmp_len = state
    if has_invis and fault != "allow-invis":
        return "reject_invis"
    if not has_alnum and fault != "allow-no-alnum":
        return "reject_no_alnum"
    if not has_visible_alnum and fault != "allow-punct-only":
        return "reject_punct"
    if (norm_len > _NAME_KEY_MAX_LENGTH or cmp_len > _NAME_KEY_MAX_LENGTH) and fault != "allow-over-64":
        return "reject_len"
    return "accept"


AR_UN_FAULTS = ("allow-invis", "allow-no-alnum", "allow-punct-only", "allow-over-64")
AR_UN_ITEMS = [
    ("invis", (True, True, True, 5, 5)),
    ("no-alnum", (False, False, False, 3, 3)),
    ("punct-only", (False, True, False, 3, 3)),
    ("norm-65", (False, True, True, 65, 60)),
    ("cmp-65", (False, True, True, 60, 65)),
    ("both-128", (False, True, True, 128, 128)),
    ("norm-65-cmp-65", (False, True, True, 65, 65)),
    ("invis-and-long", (True, True, True, 70, 70)),
]

matrix(AUTH_ROUTES_PY, "m134_ar_validate_storable_username", (
    "_NAME_KEY_MAX_LENGTH = 64",
    "if has_invisible_identity_chars(value) or has_invisible_identity_chars(canonical):",
    "if not any(ch.isalnum() for ch in value):",
    "if not any(ch.isalnum() and char_has_visible_ink(ch) for ch in canonical):",
    "if len(key) > _NAME_KEY_MAX_LENGTH:",
), observable_rows(computed_rows(AR_UN_ITEMS, _ar_storable_username_model), _ar_storable_username_model, AR_UN_FAULTS),
    _ar_storable_username_model, AR_UN_FAULTS, gap=800)


def _ar_reject_nul_surrogate_model(state, fault):
    text = state
    if fault == "allow-cc-cs":
        return "accept"
    for ch in text:
        if unicodedata.category(ch) in ("Cc", "Cs"):
            return "reject"
    return "accept"


AR_NS_FAULTS = ("allow-cc-cs",)
AR_NS_ITEMS = [
    ("nul", "abc\x00def"),
    ("bel", "abc\x07def"),
    ("bs", "abc\x08def"),
    ("tab", "abc\tdef"),
    ("lf", "abc\ndef"),
    ("cr", "abc\rdef"),
    ("esc", "abc\x1bdef"),
    ("del", "abc\x7fdef"),
    ("c1-85", "abc\x85def"),
    ("c1-9f", "abc\x9fdef"),
    ("surrogate-hi", "abc\ud800def"),
    ("surrogate-lo", "abc\udfffdef"),
]

matrix(AUTH_ROUTES_PY, "m134_ar_reject_nul_or_surrogate", (
    "def _reject_nul_or_surrogate(value: str, *, field_name: str) -> str:",
    "if any(unicodedata.category(ch) in (\"Cc\", \"Cs\") for ch in value):",
    "raise ValueError(f\"{field_name} contains invalid characters\")",
), observable_rows(computed_rows(AR_NS_ITEMS, _ar_reject_nul_surrogate_model), _ar_reject_nul_surrogate_model, AR_NS_FAULTS),
    _ar_reject_nul_surrogate_model, AR_NS_FAULTS, gap=240)


def _ar_pending_oauth_mutation_model(state, fault):
    collection, same_user, same_provider = state
    if collection not in ("new", "dirty", "deleted"):
        return False
    if fault == "skip-deleted" and collection == "deleted":
        return False
    if fault == "ignore-provider":
        return same_user
    return same_user and same_provider


AR_POM_FAULTS = ("skip-deleted", "ignore-provider")
AR_POM_ITEMS = [
    ("deleted-match", ("deleted", True, True)),
    ("new-wrong-provider", ("new", True, False)),
    ("dirty-wrong-provider", ("dirty", True, False)),
    ("deleted-wrong-provider", ("deleted", True, False)),
]

matrix(AUTH_ROUTES_PY, "m134_ar_has_pending_oauth_mutation", (
    "def _has_pending_oauth_mutation(db: AsyncSession, user_id: str, provider: str) -> bool:",
    "for collection in (db.new, db.dirty, db.deleted):",
    "isinstance(obj, UserOAuthAccount)",
    "and obj.user_id == user_id",
    "and obj.provider == provider",
), observable_rows(computed_rows(AR_POM_ITEMS, _ar_pending_oauth_mutation_model), _ar_pending_oauth_mutation_model, AR_POM_FAULTS),
    _ar_pending_oauth_mutation_model, AR_POM_FAULTS, gap=240)


def _ar_cached_google_binding_model(state, fault):
    dialect, provider, has_cached, same_tx, tx_present, pending_mutation = state
    if provider != "google" or dialect != "postgresql":
        return "query_db"
    if not has_cached:
        return "query_db"
    if not same_tx and fault != "ignore-tx-match":
        return "query_db"
    if not tx_present:
        return "query_db"
    if pending_mutation and fault != "ignore-pending-mutation":
        return "query_db"
    return "use_cache"


AR_CGB_FAULTS = ("ignore-tx-match", "ignore-pending-mutation")
AR_CGB_ITEMS = [
    ("diff-tx", ("postgresql", "google", True, False, True, False)),
    ("pending-mut", ("postgresql", "google", True, True, True, True)),
    ("diff-tx-and-mut", ("postgresql", "google", True, False, True, True)),
]

matrix(AUTH_ROUTES_PY, "m134_ar_cached_google_binding_reuse_guards", (
    "if provider == \"google\" and db.get_bind().dialect.name == \"postgresql\":",
    "cached = bindings.pop(user_id, None) if bindings is not None else None",
    "and cached[1] is tx",
    "and tx is not None",
    "and not _has_pending_oauth_mutation(db, user_id, provider)",
), observable_rows(computed_rows(AR_CGB_ITEMS, _ar_cached_google_binding_model), _ar_cached_google_binding_model, AR_CGB_FAULTS),
    _ar_cached_google_binding_model, AR_CGB_FAULTS, gap=300)


def _ar_user_lock_tx_model(state, fault):
    dialect, has_locked, same_tx, tx_present = state
    if dialect != "postgresql" and fault != "trust-sqlite-lock":
        return False
    return bool(has_locked and tx_present and same_tx)


AR_ULT_FAULTS = ("trust-sqlite-lock",)
AR_ULT_ITEMS = [
    ("sqlite-locked", ("sqlite", True, True, True)),
    ("duckdb-locked", ("duckdb", True, True, True)),
]

matrix(AUTH_ROUTES_PY, "m134_ar_user_already_locked_in_tx_pg_only", (
    "def _user_already_locked_in_tx(db: AsyncSession, user: User) -> bool:",
    "if db.get_bind().dialect.name != \"postgresql\":",
    "return False",
    "return bool(locked is not None and tx is not None and locked.get(user.id) is tx)",
), observable_rows(computed_rows(AR_ULT_ITEMS, _ar_user_lock_tx_model), _ar_user_lock_tx_model, AR_ULT_FAULTS),
    _ar_user_lock_tx_model, AR_ULT_FAULTS, gap=240)


def _ar_allocate_username_seed_model(state, fault):
    seed = state
    ascii_seed = unicodedata.normalize("NFKC", seed).strip().lower()
    cleaned = _SAFE_USERNAME_CHAR_RE.sub("_", ascii_seed).strip("._-")
    if not cleaned:
        cleaned = "" if fault == "skip-empty-fallback" else "user"
    if len(cleaned) < 3 and fault != "skip-short-prefix":
        cleaned = f"user_{cleaned}"
    base = cleaned[:48].rstrip("._-") or "user"
    if len(base) < 3:
        base = "user"
    return base


AR_AUS_FAULTS = ("skip-empty-fallback", "skip-short-prefix")
AR_AUS_ITEMS = [
    ("empty", ""),
    ("spaces", "   "),
    ("punct", "!!!---..."),
    ("one-char", "a"),
    ("two-char", "ab"),
    ("single-digit", "9"),
    ("cjk-only", "小明"),
    ("two-char-pad", "  xy  "),
]

matrix(AUTH_ROUTES_PY, "m134_ar_allocate_unique_username_normalization", (
    "ascii_seed = unicodedata.normalize(\"NFKC\", seed).strip().lower()",
    "cleaned = _SAFE_USERNAME_CHAR_RE.sub(\"_\", ascii_seed).strip(\"._-\")",
    "if not cleaned:",
    "cleaned = \"user\"",
    "if len(cleaned) < 3:",
    "cleaned = f\"user_{cleaned}\"",
), observable_rows(computed_rows(AR_AUS_ITEMS, _ar_allocate_username_seed_model), _ar_allocate_username_seed_model, AR_AUS_FAULTS),
    _ar_allocate_username_seed_model, AR_AUS_FAULTS, gap=240)


def _ar_register_agent_secret_model(state, fault):
    user_type, secret_set, key_matches = state
    if user_type != "agent":
        return 200
    if fault == "skip-agent-secret":
        return 200
    if not secret_set or not key_matches:
        return 403
    return 200


AR_RAS_FAULTS = ("skip-agent-secret",)
AR_RAS_ITEMS = [
    ("agent-no-secret", ("agent", False, False)),
    ("agent-wrong-key", ("agent", True, False)),
    ("agent-no-secret-match", ("agent", False, True)),
]

matrix(AUTH_ROUTES_PY, "m134_ar_register_agent_enrollment_secret_gate", (
    "if payload.user_type == \"agent\":",
    "secret = get_settings().agent_enrollment_secret.get_secret_value()",
    "if not secret or not hmac.compare_digest(key.encode(\"utf-8\"), secret.encode(\"utf-8\")):",
    "raise HTTPException(status_code=403, detail=\"Agent enrollment requires administrator authorization\")",
), observable_rows(computed_rows(AR_RAS_ITEMS, _ar_register_agent_secret_model), _ar_register_agent_secret_model, AR_RAS_FAULTS),
    _ar_register_agent_secret_model, AR_RAS_FAULTS, gap=240)


def _ar_send_email_code_model(state, fault):
    configured, purpose, exists, user_type, is_active = state
    if not configured:
        return (503, "unconfigured")
    if purpose == "register":
        if exists and fault != "allow-dup-register":
            return (409, "already_registered")
        return (200, "send_otp")
    if exists and user_type == "human" and is_active:
        return (200, "send_otp")
    if fault == "leak-login-unknown":
        return (404, "not_found")
    return (200, "reserve_cooldown_silent")


AR_SEC_FAULTS = ("allow-dup-register", "leak-login-unknown")
AR_SEC_ITEMS = [
    ("reg-exists-human", (True, "register", True, "human", True)),
    ("reg-exists-agent", (True, "register", True, "agent", True)),
    ("login-unknown", (True, "login", False, "human", True)),
    ("login-agent", (True, "login", True, "agent", True)),
    ("login-inactive", (True, "login", True, "human", False)),
]

matrix(AUTH_ROUTES_PY, "m134_ar_send_email_code_enumeration_safety", (
    "if payload.purpose == \"register\":",
    "if existing is not None:",
    "raise HTTPException(status_code=409, detail=\"该邮箱已注册，请直接登录\")",
    "await check_email_otp_cooldown(normalized_email, \"login\", settings, reserve=True)",
), observable_rows(computed_rows(AR_SEC_ITEMS, _ar_send_email_code_model), _ar_send_email_code_model, AR_SEC_FAULTS),
    _ar_send_email_code_model, AR_SEC_FAULTS, gap=1200)


def _ar_login_outcome_model(state, fault):
    user_found, has_hash, pw_ok, is_active = state
    if not user_found or not has_hash or not pw_ok:
        return (401, False)
    if not is_active and fault != "allow-inactive":
        return (401, False)
    clears_account = False if fault == "skip-clear" else True
    return (200, clears_account)


AR_LOG_FAULTS = ("allow-inactive", "skip-clear")
AR_LOG_ITEMS = [
    ("inactive-valid-pw", (True, True, True, False)),
    ("active-valid-pw", (True, True, True, True)),
]

matrix(AUTH_ROUTES_PY, "m134_ar_login_active_and_clear_account_only", (
    "if not getattr(user, \"is_active\", True):",
    "raise HTTPException(status_code=401, detail=\"Inactive account\")",
    "await clear_attempts(request, \"login\", identifier=rate_identifier)",
), observable_rows(computed_rows(AR_LOG_ITEMS, _ar_login_outcome_model), _ar_login_outcome_model, AR_LOG_FAULTS),
    _ar_login_outcome_model, AR_LOG_FAULTS, gap=400)


def _ar_google_existing_email_model(state, fault):
    user_type, is_active, email_verified, already_bound = state
    if user_type != "human":
        return 409
    if not is_active:
        return 401
    if not email_verified and fault != "allow-unverified-bind":
        return 409
    if already_bound and fault != "allow-rebind":
        return 409
    return 200


AR_GEE_FAULTS = ("allow-unverified-bind", "allow-rebind")
AR_GEE_ITEMS = [
    ("human-unverified", ("human", True, False, False)),
    ("human-unverified-bound", ("human", True, False, True)),
    ("human-verified-bound", ("human", True, True, True)),
]

matrix(AUTH_ROUTES_PY, "m134_ar_google_login_existing_email_takeover_guards", (
    "if existing_user.email_verified_at is None:",
    "status_code=409,",
    "if await _has_provider_binding(db, user_id=existing_user.id, provider=\"google\"):",
    "raise HTTPException(status_code=409, detail=\"该账号已绑定其他 Google 账户\")",
), observable_rows(computed_rows(AR_GEE_ITEMS, _ar_google_existing_email_model), _ar_google_existing_email_model, AR_GEE_FAULTS),
    _ar_google_existing_email_model, AR_GEE_FAULTS, gap=300)


def _ar_session_endpoints_model(state, fault):
    endpoint, user_type, typ, has_sid, store_ok = state
    wrong_status = 403 if endpoint == "ws-ticket" else 400
    if user_type != "human" or typ != "human" or not has_sid:
        return 200 if fault == "allow-agent-session" else wrong_status
    if not store_ok:
        return 200 if fault == "fail-open-store" else 503
    return 200


AR_SE_FAULTS = ("allow-agent-session", "fail-open-store")
AR_SE_ITEMS = [
    (f"{ep}-{ut}-{tp}-s{int(hs)}-st{int(st)}", (ep, ut, tp, hs, st))
    for ep in ("change-password", "logout", "revoke-other-sessions", "ws-ticket")
    for ut, tp, hs, st in (
        ("agent", "agent", True, True),
        ("human", "agent", True, True),
        ("human", "human", False, True),
        ("human", "human", True, False),
    )
]

matrix(AUTH_ROUTES_PY, "m134_ar_human_session_endpoint_guards", (
    "if current_user.user_type != \"human\" or payload.get(\"typ\") != \"human\" or not sid:",
    "raise HTTPException(status_code=503, detail=\"Session revocation store unavailable\")",
), observable_rows(computed_rows(AR_SE_ITEMS, _ar_session_endpoints_model), _ar_session_endpoints_model, AR_SE_FAULTS),
    _ar_session_endpoints_model, AR_SE_FAULTS, gap=300)


def _ar_google_existing_oauth_link_model(state, fault):
    user_exists, user_type, is_active = state
    if not user_exists or user_type != "human":
        return 401
    if not is_active and fault != "allow-inactive-oauth":
        return 401
    return 200


AR_GOL_FAULTS = ("allow-inactive-oauth",)
AR_GOL_ITEMS = [("oauth-inactive", (True, "human", False))]

matrix(AUTH_ROUTES_PY, "m134_ar_google_existing_link_requires_active_human", (
    "if user is None or user.user_type != \"human\":",
    "raise HTTPException(status_code=401, detail=\"关联账号不存在或类型受限\")",
    "if not getattr(user, \"is_active\", True):",
    "raise HTTPException(status_code=401, detail=\"Inactive account\")",
), observable_rows(computed_rows(AR_GOL_ITEMS, _ar_google_existing_oauth_link_model), _ar_google_existing_oauth_link_model, AR_GOL_FAULTS),
    _ar_google_existing_oauth_link_model, AR_GOL_FAULTS, gap=240)


def _ar_bearer_payload_model(state, fault):
    has_creds = state
    if not has_creds and fault != "skip-creds-check":
        return 401
    return 200


AR_BP_FAULTS = ("skip-creds-check",)
AR_BP_ITEMS = [("no-creds", False)]

matrix(AUTH_ROUTES_PY, "m134_ar_bearer_payload_requires_credentials", (
    "def _bearer_payload(credentials: HTTPAuthorizationCredentials | None) -> dict:",
    "if credentials is None:",
    "raise HTTPException(status_code=401, detail=\"Authentication required\")",
), observable_rows(computed_rows(AR_BP_ITEMS, _ar_bearer_payload_model), _ar_bearer_payload_model, AR_BP_FAULTS),
    _ar_bearer_payload_model, AR_BP_FAULTS, gap=200)


def _ar_login_identifier_routing_model(state, fault):
    raw = state
    stripped = raw.strip()
    if "@" in stripped:
        return "username" if fault == "always-username" else "email"
    return "email" if fault == "always-email" else "username"


AR_LIR_FAULTS = ("always-username", "always-email")
AR_LIR_ITEMS = [
    ("email-simple", "alice@example.com"),
    ("email-upper", "ALICE@EXAMPLE.COM"),
    ("email-padded", "  bob@test.org  "),
    ("username-simple", "alice"),
    ("username-dots", "alice.smith"),
    ("username-dash", "alice-01"),
]

matrix(AUTH_ROUTES_PY, "m134_ar_login_identifier_email_vs_username_routing", (
    "raw_identifier = payload.username.strip()",
    "if \"@\" in raw_identifier:",
    "rate_identifier = unicodedata.normalize(\"NFKC\", raw_identifier).lower()",
    "matched = await _find_user_by_email(db, rate_identifier)",
    "rate_identifier = normalize_unicode_casefold(payload.username)",
), observable_rows(computed_rows(AR_LIR_ITEMS, _ar_login_identifier_routing_model), _ar_login_identifier_routing_model, AR_LIR_FAULTS),
    _ar_login_identifier_routing_model, AR_LIR_FAULTS, gap=400)


def _ar_email_login_model(state, fault):
    user_found, user_type, is_active = state
    if not user_found or user_type != "human":
        return 401
    if not is_active and fault != "allow-inactive-email-login":
        return 401
    return 200


AR_EL_FAULTS = ("allow-inactive-email-login",)
AR_EL_ITEMS = [("inactive-email-user", (True, "human", False))]

matrix(AUTH_ROUTES_PY, "m134_ar_email_login_rejects_inactive", (
    "if user is None or user.user_type != \"human\":",
    "raise HTTPException(status_code=401, detail=\"邮箱未注册或验证码无效\")",
    "if not getattr(user, \"is_active\", True):",
    "raise HTTPException(status_code=401, detail=\"Inactive account\")",
), observable_rows(computed_rows(AR_EL_ITEMS, _ar_email_login_model), _ar_email_login_model, AR_EL_FAULTS),
    _ar_email_login_model, AR_EL_FAULTS, gap=240)


def _ar_change_pw_order_model(state, fault):
    user_type, typ, has_sid, active, pw_ok, revoke1_ok, revoke2_ok = state
    if user_type != "human" or typ != "human" or not has_sid:
        return 400
    if not active or not pw_ok:
        return 401
    if not revoke1_ok and fault != "skip-pre-revoke":
        return 503
    if not revoke2_ok and fault != "skip-post-revoke":
        return 503
    return 200


AR_CP_FAULTS = ("skip-pre-revoke", "skip-post-revoke")
AR_CP_ITEMS = [
    ("pre-revoke-fail", ("human", "human", True, True, True, False, True)),
    ("post-revoke-fail", ("human", "human", True, True, True, True, False)),
    ("both-revoke-fail", ("human", "human", True, True, True, False, False)),
]

matrix(AUTH_ROUTES_PY, "m134_ar_change_password_double_revoke_guard", (
    "if not revoke_other_sessions(current_user.id, str(sid)):",
    "current_user.password_hash = hash_password(payload.new_password)",
    "await db.commit()",
    "if not revoke_other_sessions(current_user.id, str(sid)):",
), observable_rows(computed_rows(AR_CP_ITEMS, _ar_change_pw_order_model), _ar_change_pw_order_model, AR_CP_FAULTS),
    _ar_change_pw_order_model, AR_CP_FAULTS, gap=400)


# ==============================================================================
# Additional high-signal boundary matrices for Wave 183B (bringing total >= 460)
# ==============================================================================

# invites_agent.py — extra status/delivery/proof combinations
def _ia_deliver_approved_transitions_model(state, fault):
    initial_status = state
    if initial_status == "approved":
        return "approved" if fault == "skip-consume" else "consumed"
    return "consumed"


IA_APP_FAULTS = ("skip-consume",)
IA_APP_ITEMS = [("approved-becomes-consumed", "approved")]

matrix(INVITES_AGENT_PY, "m134_ia_approved_transitions_to_consumed", (
    "if status == \"approved\":",
    "redemption.status = \"consumed\"",
), observable_rows(computed_rows(IA_APP_ITEMS, _ia_deliver_approved_transitions_model), _ia_deliver_approved_transitions_model, IA_APP_FAULTS),
    _ia_deliver_approved_transitions_model, IA_APP_FAULTS, gap=120)


def _ia_pending_redemption_field_bounds_model(state, fault):
    has_agent_user, has_seat, agent_matches, agent_type, agent_active = state
    if not has_agent_user or not has_seat:
        return 409
    if not agent_matches and fault != "skip-id-match":
        return 409
    if agent_type != "agent" and fault != "skip-type-check":
        return 409
    if not agent_active and fault != "skip-active-check":
        return 409
    return 200


IA_ID_FAULTS = ("skip-id-match", "skip-type-check", "skip-active-check")
IA_ID_ITEMS = [
    ("id-mismatch", (True, True, False, "agent", True)),
    ("type-human", (True, True, True, "human", True)),
    ("type-system", (True, True, True, "system", True)),
    ("inactive-agent", (True, True, True, "agent", False)),
    ("mismatch-and-inactive", (True, True, False, "agent", False)),
    ("human-and-inactive", (True, True, True, "human", False)),
]

matrix(INVITES_AGENT_PY, "m134_ia_agent_identity_liveness_checks", (
    "or agent_user.id != redemption.agent_user_id",
    "or agent_user.user_type != \"agent\"",
    "or not getattr(agent_user, \"is_active\", True)",
), observable_rows(computed_rows(IA_ID_ITEMS, _ia_pending_redemption_field_bounds_model), _ia_pending_redemption_field_bounds_model, IA_ID_FAULTS),
    _ia_pending_redemption_field_bounds_model, IA_ID_FAULTS, gap=240)


# google_oauth.py — extra claim/picture/transport/header matrices
def _go_email_and_sub_model(state, fault):
    sub_val, sub_clean, email_ok = state
    if not isinstance(sub_val, str) or not sub_val.strip() or len(sub_val.strip()) > 255 or sub_val != sub_val.strip():
        return 401
    if not sub_clean and fault != "skip-sub-clean":
        return 401
    if not email_ok and fault != "skip-email-check":
        return 401
    return 200


GO_ES_FAULTS = ("skip-sub-clean", "skip-email-check")
GO_ES_ITEMS = [
    ("sub-nul", ("123\x00456", False, True)),
    ("sub-zwsp", ("123\u200b456", False, True)),
    ("sub-space-inside", ("123 456", False, True)),
    ("sub-tab-inside", ("123\t456", False, True)),
    ("email-invalid-1", ("123456", True, False)),
    ("email-invalid-2", ("google-sub-99", True, False)),
    ("both-bad", ("123\x00", False, False)),
]

matrix(GOOGLE_OAUTH_PY, "m134_go_sub_clean_and_email_required", (
    "if not _claim_text_is_clean(sub):",
    "cleaned_email, normalized_email = normalize_and_validate_email(claims.get(\"email\", \"\"))",
    "raise HTTPException(status_code=401, detail=\"Google 账号缺少有效邮箱\") from None",
), observable_rows(computed_rows(GO_ES_ITEMS, _go_email_and_sub_model), _go_email_and_sub_model, GO_ES_FAULTS),
    _go_email_and_sub_model, GO_ES_FAULTS, gap=600)


def _go_jwt_decode_options_model(state, fault):
    has_exp, has_sub, has_aud, has_iss, issuer = state
    required = ("exp", "sub", "aud", "iss")
    present = {"exp": has_exp, "sub": has_sub, "aud": has_aud, "iss": has_iss}
    for key in required:
        if not present[key] and fault != f"drop-{key}":
            return 401
    if issuer not in ("https://accounts.google.com", "accounts.google.com"):
        return 401
    return 200


GO_OPT_FAULTS = ("drop-exp", "drop-sub", "drop-aud", "drop-iss")
GO_OPT_ITEMS = [
    ("missing-exp", (False, True, True, True, "https://accounts.google.com")),
    ("missing-sub", (True, False, True, True, "https://accounts.google.com")),
    ("missing-aud", (True, True, False, True, "accounts.google.com")),
    ("missing-iss", (True, True, True, False, "accounts.google.com")),
]

matrix(GOOGLE_OAUTH_PY, "m134_go_jwt_required_claims_and_issuers", (
    "_GOOGLE_ISSUERS = (\"https://accounts.google.com\", \"accounts.google.com\")",
    "algorithms=[\"RS256\"],",
    "options={\"require\": [\"exp\", \"sub\", \"aud\", \"iss\"]},",
), observable_rows(computed_rows(GO_OPT_ITEMS, _go_jwt_decode_options_model), _go_jwt_decode_options_model, GO_OPT_FAULTS),
    _go_jwt_decode_options_model, GO_OPT_FAULTS, gap=9000)


def _go_jwks_content_length_model(state, fault):
    header_val = state
    try:
        declared = int(header_val)
    except ValueError:
        declared = _MAX_GOOGLE_JWKS_BYTES + 1
    if fault == "ignore-content-length":
        return 200
    if declared > _MAX_GOOGLE_JWKS_BYTES:
        return 503
    return 200


GO_CL_FAULTS = ("ignore-content-length",)
GO_CL_ITEMS = [
    ("non-numeric", "abc"),
    ("float-str", "123.45"),
    ("over-by-1", str(_MAX_GOOGLE_JWKS_BYTES + 1)),
    ("over-1mb", str(1024 * 1024)),
    ("over-10mb", str(10 * 1024 * 1024)),
]

matrix(GOOGLE_OAUTH_PY, "m134_go_jwks_declared_content_length_bound", (
    "content_length = resp.headers.get(\"content-length\")",
    "declared = _MAX_GOOGLE_JWKS_BYTES + 1",
    "if declared > _MAX_GOOGLE_JWKS_BYTES:",
    "raise HTTPException(status_code=503, detail=\"Google 登录公钥响应过大\")",
), observable_rows(computed_rows(GO_CL_ITEMS, _go_jwks_content_length_model), _go_jwks_content_length_model, GO_CL_FAULTS),
    _go_jwks_content_length_model, GO_CL_FAULTS, gap=300)


def _go_kid_bounds_model(state, fault):
    kid = state
    if not isinstance(kid, str) or not kid:
        return 401
    if len(kid) > 255 and fault != "allow-len-256":
        return 401
    if not _go_claim_clean_model(kid, None) and fault != "allow-dirty-kid":
        return 401
    return 200


GO_KID_FAULTS = ("allow-len-256", "allow-dirty-kid")
GO_KID_ITEMS = [
    ("len-256", "k" * 256),
    ("len-512", "k" * 512),
    ("kid-space", "kid 1"),
    ("kid-nul", "kid\x001"),
    ("kid-nl", "kid\n1"),
    ("kid-zwsp", "kid\u200b1"),
]

matrix(GOOGLE_OAUTH_PY, "m134_go_kid_length_and_clean_check", (
    "if len(kid) > 255 or not _claim_text_is_clean(kid):",
    "raise HTTPException(status_code=401, detail=\"无效的 Google 签名密钥标识\")",
), observable_rows(computed_rows(GO_KID_ITEMS, _go_kid_bounds_model), _go_kid_bounds_model, GO_KID_FAULTS),
    _go_kid_bounds_model, GO_KID_FAULTS, gap=200)


# auth/routes.py — extra schema bounds & oauth/provider checks
def _ar_register_schema_bounds_model(state, fault):
    uname_len, pw_len, dname_len, utype = state
    if fault != "skip-bounds":
        if not (3 <= uname_len <= 64):
            return 422
        if not (8 <= pw_len <= 128):
            return 422
        if not (1 <= dname_len <= 128):
            return 422
        if utype not in ("human", "agent"):
            return 422
    return 200


AR_RSB_FAULTS = ("skip-bounds",)
AR_RSB_ITEMS = [
    ("uname-2", (2, 8, 4, "human")),
    ("uname-65", (65, 8, 4, "human")),
    ("pw-7", (5, 7, 4, "human")),
    ("pw-129", (5, 129, 4, "human")),
    ("dname-0", (5, 8, 0, "human")),
    ("dname-129", (5, 8, 129, "human")),
    ("utype-admin", (5, 8, 4, "admin")),
    ("utype-system", (5, 8, 4, "system")),
]

matrix(AUTH_ROUTES_PY, "m134_ar_register_request_field_bounds", (
    "username: str = Field(min_length=3, max_length=64, pattern=r\"^[\\w.-]+$\")",
    "password: str = Field(min_length=8, max_length=128)",
    "display_name: str = Field(min_length=1, max_length=128)",
    "user_type: str = Field(default=\"human\", pattern=\"^(human|agent)$\")",
), observable_rows(computed_rows(AR_RSB_ITEMS, _ar_register_schema_bounds_model), _ar_register_schema_bounds_model, AR_RSB_FAULTS),
    _ar_register_schema_bounds_model, AR_RSB_FAULTS, gap=240)


def _ar_change_pw_extra_forbid_model(state, fault):
    extra_key, cur_len, new_len = state
    if extra_key and fault != "allow-extra":
        return 422
    if cur_len < 1 or cur_len > 128:
        return 422
    if new_len < 8 or new_len > 128:
        return 422
    return 200


AR_CPE_FAULTS = ("allow-extra",)
AR_CPE_ITEMS = [
    ("extra-user-id", (True, 8, 10)),
    ("extra-role", (True, 12, 12)),
    ("extra-force", (True, 1, 8)),
]

matrix(AUTH_ROUTES_PY, "m134_ar_change_password_forbids_extra_fields", (
    "class ChangePasswordRequest(BaseModel):",
    "model_config = ConfigDict(extra=\"forbid\")",
    "current_password: str = Field(min_length=1, max_length=128)",
    "new_password: str = Field(min_length=8, max_length=128)",
), observable_rows(computed_rows(AR_CPE_ITEMS, _ar_change_pw_extra_forbid_model), _ar_change_pw_extra_forbid_model, AR_CPE_FAULTS),
    _ar_change_pw_extra_forbid_model, AR_CPE_FAULTS, gap=240)


def _ar_find_user_email_lock_model(state, fault):
    for_update, dialect, row_found, tx_present = state
    locks = False if fault == "skip-pg-lock" else (for_update and dialect == "postgresql")
    stores_cache = bool(locks and row_found and tx_present)
    return (locks, stores_cache)


AR_FUL_FAULTS = ("skip-pg-lock",)
AR_FUL_ITEMS = [
    ("pg-fu-found", (True, "postgresql", True, True)),
    ("pg-fu-found-notx", (True, "postgresql", True, False)),
    ("pg-fu-missing", (True, "postgresql", False, True)),
]

matrix(AUTH_ROUTES_PY, "m134_ar_find_user_by_email_pg_for_update_cache", (
    "postgresql = db.get_bind().dialect.name == \"postgresql\"",
    "if for_update and postgresql:",
    "stmt = stmt.with_for_update(of=User).execution_options(populate_existing=True)",
    "db.info.setdefault(\"mapr_user_cred_locks\", {})[user.id] = tx",
    "db.info.setdefault(\"mapr_user_google_bindings\", {})[user.id] = (",
), observable_rows(computed_rows(AR_FUL_ITEMS, _ar_find_user_email_lock_model), _ar_find_user_email_lock_model, AR_FUL_FAULTS),
    _ar_find_user_email_lock_model, AR_FUL_FAULTS, gap=360)


def _ar_providers_enabled_model(state, fault):
    email_cfg, google_cid = state
    cid = google_cid.strip()
    google_enabled = False if fault == "invert-google" else bool(cid)
    return (email_cfg, google_enabled, cid)


AR_PRV_FAULTS = ("invert-google",)
AR_PRV_ITEMS = [
    ("email-and-google", (True, "client-123")),
    ("email-only-blank", (True, "   ")),
    ("neither", (False, "")),
    ("google-only-padded", (False, "  abc.apps.googleusercontent.com  ")),
]

matrix(AUTH_ROUTES_PY, "m134_ar_auth_providers_flags", (
    "google_client_id = (settings.google_client_id or \"\").strip()",
    "\"email_enabled\": email_is_configured(settings),",
    "\"google_enabled\": bool(google_client_id),",
), observable_rows(computed_rows(AR_PRV_ITEMS, _ar_providers_enabled_model), _ar_providers_enabled_model, AR_PRV_FAULTS),
    _ar_providers_enabled_model, AR_PRV_FAULTS, gap=240)


def _ar_ws_ticket_response_shape_model(state, fault):
    ticket_ok, ttl = state
    if not ticket_ok:
        return (503, None)
    token_type = "bearer" if fault == "wrong-token-type" else "websocket_ticket"
    return (200, (token_type, ttl))


AR_WST_FAULTS = ("wrong-token-type",)
AR_WST_ITEMS = [
    ("ttl-30", (True, 30)),
    ("ttl-60", (True, 60)),
    ("ttl-120", (True, 120)),
]

matrix(AUTH_ROUTES_PY, "m134_ar_ws_ticket_type_and_ttl", (
    "if ticket is None:",
    "raise HTTPException(status_code=503, detail=\"WebSocket ticket store unavailable\")",
    "\"token_type\": \"websocket_ticket\",",
    "\"expires_in\": int(get_settings().auth_ws_ticket_ttl_seconds),",
), observable_rows(computed_rows(AR_WST_ITEMS, _ar_ws_ticket_response_shape_model), _ar_ws_ticket_response_shape_model, AR_WST_FAULTS),
    _ar_ws_ticket_response_shape_model, AR_WST_FAULTS, gap=240)


def _ar_timing_equalizer_model(state, fault):
    user_exists, has_pw_hash = state
    usable = user_exists and has_pw_hash
    if fault == "skip-dummy-hash":
        return usable
    return True


AR_TE_FAULTS = ("skip-dummy-hash",)
AR_TE_ITEMS = [
    ("unknown-user", (False, False)),
    ("passwordless-google-user", (True, False)),
]

matrix(AUTH_ROUTES_PY, "m134_ar_login_always_runs_password_verify", (
    "has_usable_hash = user is not None and bool(user.password_hash)",
    "password_hash = user.password_hash if has_usable_hash else _timing_dummy_hash()",
    "if not verify_password(payload.password, password_hash) or not has_usable_hash or user is None:",
), observable_rows(computed_rows(AR_TE_ITEMS, _ar_timing_equalizer_model), _ar_timing_equalizer_model, AR_TE_FAULTS),
    _ar_timing_equalizer_model, AR_TE_FAULTS, gap=200)


# rate_limit_adapters.py — extra redis key prefix & sync/async parity
def _rla_redis_key_prefix_model(state, fault):
    keys = state
    if fault == "drop-attempts-segment":
        return tuple(f"mapr:rl:{k}" for k in keys)
    return tuple(f"mapr:rl:attempts:{k}" for k in keys)


RLA_KP_FAULTS = ("drop-attempts-segment",)
RLA_KP_ITEMS = [
    ("single-ip", ("login:ip:1.2.3.4",)),
    ("single-acc", ("login:acc:alice",)),
    ("pair", ("login:ip:1.2.3.4", "login:acc:alice")),
    ("email-login", ("email_login:acc:a@b.com",)),
]

matrix(RATE_LIMIT_ADAPTERS_PY, "m134_rla_reservation_redis_attempts_keys", (
    "def _redis_attempts_keys(self) -> list[str]:",
    "return [f\"{_KEY_PREFIX}attempts:{key}\" for key in self.keys]",
), observable_rows(computed_rows(RLA_KP_ITEMS, _rla_redis_key_prefix_model), _rla_redis_key_prefix_model, RLA_KP_FAULTS),
    _rla_redis_key_prefix_model, RLA_KP_FAULTS, gap=160)


def _rla_async_sync_clear_parity_model(state, fault):
    endpoint, identifier, ip = state
    if identifier is not None:
        norm = identifier.strip().casefold()
        if not norm:
            return None
        return f"{endpoint}:acc:{norm}"
    if fault == "sync-uses-acc-for-ip":
        return f"{endpoint}:acc:{ip}"
    return f"{endpoint}:ip:{ip}"


RLA_PAR_FAULTS = ("sync-uses-acc-for-ip",)
RLA_PAR_ITEMS = [
    ("google-ip-v4", ("google_login", None, "10.0.0.1")),
    ("google-ip-v6", ("google_login", None, "::1")),
    ("login-ip", ("login", None, "203.0.113.5")),
]

matrix(RATE_LIMIT_ADAPTERS_PY, "m134_rla_clear_attempts_sync_ip_key_format", (
    "def _clear_attempts_sync(request: Request, endpoint: str, identifier: str | None) -> None:",
    "keys = [f\"{endpoint}:ip:{rl._client_ip(request)}\"]",
), observable_rows(computed_rows(RLA_PAR_ITEMS, _rla_async_sync_clear_parity_model), _rla_async_sync_clear_parity_model, RLA_PAR_FAULTS),
    _rla_async_sync_clear_parity_model, RLA_PAR_FAULTS, gap=360)


# ==============================================================================
# Extended Wave 183B coverage (ensuring >= 430 unique invariants with zero noise)
# ==============================================================================

# 1b. invites_agent.py
def _ia_race_replay_model(state, fault):
    stage, winner_found = state
    if winner_found and fault != "always-409-on-race":
        return "replay_winner"
    if fault == "raise-500":
        return "500"
    return "409_conflict"


IA_RACE_FAULTS = ("always-409-on-race", "raise-500")
IA_RACE_ITEMS = [
    ("grant-winner-found", ("grant", True)),
    ("grant-no-winner", ("grant", False)),
    ("commit-winner-found", ("commit", True)),
    ("commit-no-winner", ("commit", False)),
]

matrix(INVITES_AGENT_PY, "m134_ia_register_integrity_race_replay", (
    "except IntegrityError:",
    "await db.rollback()",
    "winner = await _find_redemption(db, token, address=address)",
    "if winner is not None:",
    "return await _deliver_or_raise(db, invite, winner)",
    "raise HTTPException(status_code=409, detail=\"Agent registration conflict\") from None",
), observable_rows(computed_rows(IA_RACE_ITEMS, _ia_race_replay_model), _ia_race_replay_model, IA_RACE_FAULTS),
    _ia_race_replay_model, IA_RACE_FAULTS, gap=240)


def _ia_expire_race_reload_model(state, fault):
    expire_won, reloaded_status = state
    if expire_won:
        return (410, "expired")
    if reloaded_status is None:
        return (500, "crash") if fault == "skip-none-check" else (404, "missing")
    if reloaded_status == "pending":
        return (410, "expired") if fault == "force-410" else (200, "pending")
    return (200, "continue")


IA_EXP_FAULTS = ("skip-none-check", "force-410")
IA_EXP_ITEMS = [
    ("lost-race-deleted", (False, None)),
    ("lost-race-still-pending", (False, "pending")),
    ("lost-race-approved", (False, "approved")),
]

matrix(INVITES_AGENT_PY, "m134_ia_pending_expire_race_reload", (
    "if await _expire_pending_redemption(db, redemption.id, now):",
    "raise HTTPException(status_code=410, detail=\"加入申请已过期\")",
    "if redemption is None:",
    "raise HTTPException(status_code=404, detail=\"加入申请不存在\")",
    "if status == \"pending\":",
    "return {\"status\": \"pending\", \"redemption_id\": redemption.id}",
), observable_rows(computed_rows(IA_EXP_ITEMS, _ia_expire_race_reload_model), _ia_expire_race_reload_model, IA_EXP_FAULTS),
    _ia_expire_race_reload_model, IA_EXP_FAULTS, gap=300)


def _ia_sig_whitespace_model(state, fault):
    sig = state
    if not isinstance(sig, str) or not (10 <= len(sig) <= 200):
        return False
    if fault == "allow-unicode-ws":
        return sig == sig.strip(" ")
    if sig != sig.strip() or any(ch.isspace() for ch in sig):
        return False
    return True


IA_SWS_FAULTS = ("allow-unicode-ws",)
IA_SWS_ITEMS = [
    ("inner-cr", "aaaaa\rbbbbb"),
    ("inner-vt", "aaaaa\vbbbbb"),
    ("inner-ff", "aaaaa\fbbbbb"),
    ("inner-nbsp", "aaaaa\u00a0bbbbb"),
    ("inner-emspace", "aaaaa\u2003bbbbb"),
    ("lead-nbsp", "\u00a0" + "a" * 12),
    ("trail-emspace", "a" * 12 + "\u2003"),
    ("lead-cr", "\r" + "a" * 12),
    ("trail-ff", "a" * 12 + "\f"),
    ("inner-ideographic-sp", "aaaaa\u3000bbbbb"),
]

matrix(INVITES_AGENT_PY, "m134_ia_signature_rejects_all_whitespace", (
    "and signature == signature.strip()",
    "and not any(ch.isspace() for ch in signature)",
), observable_rows(computed_rows(IA_SWS_ITEMS, _ia_sig_whitespace_model), _ia_sig_whitespace_model, IA_SWS_FAULTS),
    _ia_sig_whitespace_model, IA_SWS_FAULTS, gap=120)


def _ia_status_missing_proof_model(state, fault):
    has_addr, has_nonce, has_sig = state
    if (not has_addr or not has_nonce or not has_sig) and fault != "allow-partial-proof":
        return 422
    return 200


IA_MP_FAULTS = ("allow-partial-proof",)
IA_MP_ITEMS = [
    (f"a{int(a)}-n{int(n)}-s{int(s)}", (a, n, s))
    for a in (False, True)
    for n in (False, True)
    for s in (False, True)
    if not (a and n and s)
]

matrix(INVITES_AGENT_PY, "m134_ia_status_requires_complete_signed_proof", (
    "if (",
    "not raw_address",
    "or not raw_nonce",
    "or not raw_signature",
    "raise HTTPException(status_code=422, detail=\"Missing or malformed signed proof\")",
), observable_rows(computed_rows(IA_MP_ITEMS, _ia_status_missing_proof_model), _ia_status_missing_proof_model, IA_MP_FAULTS),
    _ia_status_missing_proof_model, IA_MP_FAULTS, gap=300)


def _ia_auto_consume_failure_model(state, fault):
    requires_approval, consume_ok = state
    if requires_approval:
        return ("pending", False)
    if not consume_ok:
        rolled_back = False if fault == "skip-rollback" else True
        return ("capacity_error", rolled_back)
    return ("consumed", False)


IA_ACF_FAULTS = ("skip-rollback",)
IA_ACF_ITEMS = [
    ("consume-exhausted", (False, False)),
]

matrix(INVITES_AGENT_PY, "m134_ia_auto_consume_failure_rolls_back", (
    "if not await _consume_invite_use(db, token, room_id=invite.room_id, legacy_address=address, legacy_now=now):",
    "await db.rollback()",
    "await _raise_invite_capacity_failure(db, token, now, \"邀请链接使用次数已用完\")",
), observable_rows(computed_rows(IA_ACF_ITEMS, _ia_auto_consume_failure_model), _ia_auto_consume_failure_model, IA_ACF_FAULTS),
    _ia_auto_consume_failure_model, IA_ACF_FAULTS, gap=240)


def _ia_room_liveness_model(state, fault):
    room_exists, room_active = state
    if not room_exists or not room_active:
        return 200 if fault == "skip-room-active" else 404
    return 200


IA_RL_FAULTS = ("skip-room-active",)
IA_RL_ITEMS = [
    ("room-none", (False, False)),
    ("room-inactive", (True, False)),
]

matrix(INVITES_AGENT_PY, "m134_ia_deliver_requires_active_room", (
    "if room is None or not room.is_active:",
    "raise HTTPException(status_code=404, detail=\"房间不存在或已关闭\")",
), observable_rows(computed_rows(IA_RL_ITEMS, _ia_room_liveness_model), _ia_room_liveness_model, IA_RL_FAULTS),
    _ia_room_liveness_model, IA_RL_FAULTS, gap=120)


# 2b. invites_basic.py
def _ib_create_owner_and_token_model(state, fault):
    role, expires_hours, max_uses = state
    if role != "owner" and fault != "allow-member-create":
        return (403, None)
    token_bytes = 16 if fault == "shrink-token-entropy" else 32
    return (200, (token_bytes, expires_hours, max_uses))


IB_CR_FAULTS = ("allow-member-create", "shrink-token-entropy")
IB_CR_ITEMS = [
    ("owner-24h-1", ("owner", 24, 1)),
    ("owner-1h-5", ("owner", 1, 5)),
    ("owner-168h-10", ("owner", 168, 10)),
    ("member-denied", ("member", 24, 1)),
    ("viewer-denied", ("viewer", 24, 1)),
]

matrix(INVITES_BASIC_PY, "m134_ib_create_invite_owner_and_token_entropy", (
    "await _require_role_for_update(db, room_id, current_user, min_role=\"owner\")",
    "scopes = validate_scope_list(payload.proposed_scopes)",
    "token = secrets.token_urlsafe(32)",
    "expires_at = now + timedelta(hours=payload.expires_hours)",
), observable_rows(computed_rows(IB_CR_ITEMS, _ib_create_owner_and_token_model), _ib_create_owner_and_token_model, IB_CR_FAULTS),
    _ib_create_owner_and_token_model, IB_CR_FAULTS, gap=240)


def _ib_usage_full_matrix_model(state, fault):
    raw_max, raw_count, used_at = state
    max_uses = raw_max or 1
    use_count = raw_count or 0
    if max_uses == 1 and used_at and use_count == 0 and fault != "drop-legacy-fix":
        use_count = 1
    rem = max_uses - use_count if fault == "no-zero-clamp" else max(max_uses - use_count, 0)
    return (max_uses, use_count, rem)


IB_UFM_FAULTS = ("drop-legacy-fix", "no-zero-clamp")
IB_UFM_ITEMS = [
    (f"m{m}-c{c}-u{int(u)}", (m, c, u))
    for m in (None, 0, 1, 3, 5)
    for c in (None, 0, 1, 4, 6)
    for u in (False, True)
]

matrix(INVITES_BASIC_PY, "m134_ib_usage_matrix_remaining_never_negative", (
    "max_uses = invite.max_uses or 1",
    "use_count = invite.use_count or 0",
    "\"remaining_uses\": max(max_uses - use_count, 0),",
), observable_rows(computed_rows(IB_UFM_ITEMS, _ib_usage_full_matrix_model), _ib_usage_full_matrix_model, IB_UFM_FAULTS),
    _ib_usage_full_matrix_model, IB_UFM_FAULTS, gap=480)


def _ib_nonce_action_matrix_model(state, fault):
    action, exists = state
    target = "RoomInvite" if action in ("invite_redeem", "agent_register") else "Room"
    if fault == "swap-table":
        target = "Room" if target == "RoomInvite" else "RoomInvite"
    if not exists:
        return (404, target)
    return (200, target)


IB_NAM_FAULTS = ("swap-table",)
IB_NAM_ITEMS = [
    (f"{act}-e{int(ex)}", (act, ex))
    for act in ("invite_redeem", "agent_register", "room_join", "seat_revoke", "approval_decide")
    for ex in (False, True)
]

matrix(INVITES_BASIC_PY, "m134_ib_nonce_action_table_mapping", (
    "if payload.action in (ACTION_INVITE_REDEEM, ACTION_AGENT_REGISTER):",
    "resource_exists = (await db.get(RoomInvite, payload.resource)) is not None",
    "resource_exists = (await db.get(Room, payload.resource)) is not None",
), observable_rows(computed_rows(IB_NAM_ITEMS, _ib_nonce_action_matrix_model), _ib_nonce_action_matrix_model, IB_NAM_FAULTS),
    _ib_nonce_action_matrix_model, IB_NAM_FAULTS, gap=240)


# 3b. google_oauth.py
def _go_jwks_fetch_errors_model(state, fault):
    outcome = state
    if outcome == "ok":
        return 200
    if fault == "return-500-instead":
        return 500
    return 503


GO_FE_FAULTS = ("return-500-instead",)
GO_FE_ITEMS = [
    ("network-exc", "network_exc"),
    ("http-404", "http_404"),
    ("http-429", "http_429"),
    ("http-500", "http_500"),
    ("http-502", "http_502"),
    ("bad-json", "bad_json"),
    ("keys-not-list", "keys_not_list"),
    ("keys-empty", "keys_empty"),
]

matrix(GOOGLE_OAUTH_PY, "m134_go_jwks_fetch_failures_map_to_503", (
    "except Exception as exc:",
    "raise HTTPException(status_code=503, detail=\"Google 登录公钥获取失败，请稍后重试\") from None",
    "if resp.status_code != 200:",
    "raise HTTPException(status_code=503, detail=\"Google 登录公钥获取失败，请稍后重试\")",
), observable_rows(computed_rows(GO_FE_ITEMS, _go_jwks_fetch_errors_model), _go_jwks_fetch_errors_model, GO_FE_FAULTS),
    _go_jwks_fetch_errors_model, GO_FE_FAULTS, gap=360)


def _go_jwks_test_double_size_model(state, fault):
    serializable, byte_len = state
    if not serializable:
        return 503
    limit = _MAX_GOOGLE_JWKS_BYTES * 4 if fault == "skip-double-bound" else _MAX_GOOGLE_JWKS_BYTES
    if byte_len > limit:
        return 503
    return 200


GO_TD_FAULTS = ("skip-double-bound",)
GO_TD_ITEMS = [
    ("double-over-1", (True, _MAX_GOOGLE_JWKS_BYTES + 1)),
    ("double-300k", (True, 300 * 1024)),
    ("double-512k", (True, 512 * 1024)),
    ("double-1mb", (True, 1024 * 1024)),
]

matrix(GOOGLE_OAUTH_PY, "m134_go_jwks_non_httpx_double_bounded", (
    "if not isinstance(resp, httpx.Response):",
    "estimated_size = len(json.dumps(payload, separators=(\",\", \":\")).encode(\"utf-8\"))",
    "if estimated_size > _MAX_GOOGLE_JWKS_BYTES:",
    "raise HTTPException(status_code=503, detail=\"Google 登录公钥响应过大\")",
), observable_rows(computed_rows(GO_TD_ITEMS, _go_jwks_test_double_size_model), _go_jwks_test_double_size_model, GO_TD_FAULTS),
    _go_jwks_test_double_size_model, GO_TD_FAULTS, gap=360)


def _go_jwk_cache_refresh_decision_model(state, fault):
    url_match, cache_valid, not_expired, kid_hit, cooldown_ok = state
    needs_fetch = (not url_match) or (not cache_valid) or (not not_expired)
    if needs_fetch:
        return "fetch"
    if kid_hit:
        return "hit"
    if fault == "ignore-cooldown":
        return "force_fetch"
    if cooldown_ok:
        return "force_fetch"
    return "reject_401"


GO_CR_FAULTS = ("ignore-cooldown",)
GO_CR_ITEMS = [
    ("miss-cooldown-blocked", (True, True, True, False, False)),
]

matrix(GOOGLE_OAUTH_PY, "m134_go_jwk_cache_lookup_and_forced_refresh", (
    "if cached_url != jwks_url or not isinstance(keys_by_kid, dict) or now >= expires_at:",
    "jwk = keys_by_kid.get(kid)",
    "if jwk is not None:",
    "if now - last_forced >= _JWKS_FORCE_REFRESH_COOLDOWN:",
), observable_rows(computed_rows(GO_CR_ITEMS, _go_jwk_cache_refresh_decision_model), _go_jwk_cache_refresh_decision_model, GO_CR_FAULTS),
    _go_jwk_cache_refresh_decision_model, GO_CR_FAULTS, gap=480)


def _go_transport_text_exact_model(state, fault):
    val, max_len = state
    if not isinstance(val, str) or not val:
        return False
    if fault != "allow-over-max" and len(val) > max_len:
        return False
    if fault != "allow-pad" and val != val.strip():
        return False
    return True


GO_TT_FAULTS = ("allow-over-max", "allow-pad")
GO_TT_ITEMS = [
    ("cred-8193", ("x" * 8193, 8192)),
    ("cred-10000", ("x" * 10000, 8192)),
    ("cred-lead-sp", (" jwt.tok.sig", 8192)),
    ("cred-trail-sp", ("jwt.tok.sig ", 8192)),
    ("cred-both-sp", (" jwt.tok.sig ", 8192)),
    ("cred-lead-nl", ("\njwt.tok.sig", 8192)),
    ("cred-trail-cr", ("jwt.tok.sig\r", 8192)),
    ("cred-lead-tab", ("\tjwt.tok.sig", 8192)),
]

matrix(GOOGLE_OAUTH_PY, "m134_go_transport_text_is_exact_8192", (
    "def _transport_text_is_exact(value: object, *, max_length: int) -> bool:",
    "and len(value) <= max_length",
    "and value == value.strip()",
    "if not _transport_text_is_exact(credential, max_length=8192):",
), observable_rows(computed_rows(GO_TT_ITEMS, _go_transport_text_exact_model), _go_transport_text_exact_model, GO_TT_FAULTS),
    _go_transport_text_exact_model, GO_TT_FAULTS, gap=8000)


def _go_picture_extra_rejects_model(state, fault):
    pic = state
    if not isinstance(pic, str):
        return None
    stripped = pic.strip()
    if fault == "allow-non-https":
        if not stripped:
            return None
    elif not stripped.startswith("https://"):
        return None
    if len(stripped) > 512 or not _go_claim_clean_model(stripped, None):
        return None
    if any(ch in _PICTURE_FORBIDDEN_CHARS for ch in stripped):
        return None
    return stripped


GO_PE_FAULTS = ("allow-non-https",)
GO_PE_ITEMS = [
    ("ftp", "ftp://example.com/a.png"),
    ("javascript", "javascript:alert(1)"),
    ("data-img", "data:image/png;base64,abc"),
    ("protocol-rel", "//lh3.googleusercontent.com/a.png"),
    ("http-upper", "HTTP://lh3.googleusercontent.com/a.png"),
    ("https-upper", "HTTPS://lh3.googleusercontent.com/a.png"),
    ("empty", ""),
    ("ws-only", "   "),
]

matrix(GOOGLE_OAUTH_PY, "m134_go_picture_requires_lowercase_https", (
    "pic = raw_picture.strip()",
    "if pic.startswith(\"https://\") and len(pic) <= 512 and _picture_url_is_clean(pic):",
), observable_rows(computed_rows(GO_PE_ITEMS, _go_picture_extra_rejects_model), _go_picture_extra_rejects_model, GO_PE_FAULTS),
    _go_picture_extra_rejects_model, GO_PE_FAULTS, gap=160)


def _go_jwks_kid_filter_model(state, fault):
    items = state
    mapped = {}
    for item in items:
        is_dict, kid = item
        if is_dict and isinstance(kid, str) and (kid or fault == "keep-empty-kid"):
            mapped[kid] = True
    return len(mapped)


GO_KF_FAULTS = ("keep-empty-kid",)
GO_KF_ITEMS = [
    ("one-empty-kid", ((True, ""), (True, "k1"))),
    ("only-empty-kid", ((True, ""),)),
    ("mixed-empty-and-valid", ((True, "k1"), (True, ""), (True, "k2"))),
]

matrix(GOOGLE_OAUTH_PY, "m134_go_jwks_skips_empty_kid_entries", (
    "for item in keys:",
    "if isinstance(item, dict) and isinstance(item.get(\"kid\"), str) and item[\"kid\"]:",
    "mapped[item[\"kid\"]] = item",
), observable_rows(computed_rows(GO_KF_ITEMS, _go_jwks_kid_filter_model), _go_jwks_kid_filter_model, GO_KF_FAULTS),
    _go_jwks_kid_filter_model, GO_KF_FAULTS, gap=240)


# 4b. rate_limit_adapters.py
def _rla_get_redis_sync_model(state, fault):
    breaker_allows, cached, ping_ok = state
    if not breaker_allows and fault != "bypass-breaker":
        return ("none", False)
    if cached:
        return ("cached", False)
    if not ping_ok:
        trips = False if fault == "skip-trip" else True
        return ("none", trips)
    return ("new_client", False)


RLA_GRS_FAULTS = ("bypass-breaker", "skip-trip")
RLA_GRS_ITEMS = [
    ("breaker-open-cached", (False, True, True)),
    ("breaker-open-uncached", (False, False, True)),
    ("ping-fail", (True, False, False)),
]

matrix(RATE_LIMIT_ADAPTERS_PY, "m134_rla_get_redis_sync_breaker_guards", (
    "if not rl._breaker_allows_attempt(rl.time.time()):",
    "return None",
    "client.ping()",
    "except Exception:",
    "rl._trip_breaker()",
), observable_rows(computed_rows(RLA_GRS_ITEMS, _rla_get_redis_sync_model), _rla_get_redis_sync_model, RLA_GRS_FAULTS),
    _rla_get_redis_sync_model, RLA_GRS_FAULTS, gap=800)


def _rla_lua_release_model(state, fault):
    keys = state
    ops = []
    for k in keys:
        if fault == "skip-last-key" and k == keys[-1]:
            continue
        ops.append(("ZREM", k))
    ret = 1 if fault == "wrong-return" else 0
    return (tuple(ops), ret)


RLA_LUA_FAULTS = ("skip-last-key", "wrong-return")
RLA_LUA_ITEMS = [
    ("one-key", ("k1",)),
    ("two-keys", ("k1", "k2")),
    ("three-keys", ("k1", "k2", "k3")),
    ("four-keys", ("ip", "acc", "global", "extra")),
]

matrix(RATE_LIMIT_ADAPTERS_PY, "m134_rla_lua_release_removes_all_keys", (
    "LUA_RELEASE_RESERVATION = \"\"\"",
    "for i = 1, #KEYS do",
    "redis.call('ZREM', KEYS[i], member)",
    "return 0",
), observable_rows(computed_rows(RLA_LUA_ITEMS, _rla_lua_release_model), _rla_lua_release_model, RLA_LUA_FAULTS),
    _rla_lua_release_model, RLA_LUA_FAULTS, gap=240)


def _rla_clear_matrix_model(state, fault):
    endpoint, identifier, client_ip = state
    if identifier is not None:
        norm = identifier.strip().casefold()
        if not norm:
            return None if fault != "clear-empty-acc" else (f"{endpoint}:acc:",)
        return (f"{endpoint}:acc:{norm}",)
    return (f"{endpoint}:ip:{client_ip}",)


RLA_CM_FAULTS = ("clear-empty-acc",)
RLA_CM_ITEMS = [
    (f"{ep}-{repr(ident)}", (ep, ident, "127.0.0.1"))
    for ep in ("login", "email_login", "password_change", "google_login")
    for ident in ("", "   ", "\t\n")
]

matrix(RATE_LIMIT_ADAPTERS_PY, "m134_rla_clear_attempts_ignores_blank_identifier", (
    "normalized = identifier.strip().casefold()",
    "if not normalized:",
    "return",
), observable_rows(computed_rows(RLA_CM_ITEMS, _rla_clear_matrix_model), _rla_clear_matrix_model, RLA_CM_FAULTS),
    _rla_clear_matrix_model, RLA_CM_FAULTS, gap=160)


def _rla_sync_check_full_model(state, fault):
    client_ok, eval_outcome, shared_required = state
    if client_ok:
        if eval_outcome == "ok":
            recorded = False if fault == "skip-fallback-record" else True
            return ("redis_ok", recorded, True, False)
        if eval_outcome == "http_429":
            return ("raise_429", False, False, False)
        trips = False if fault == "skip-trip-on-err" else True
        if shared_required:
            return ("raise_503", False, False, trips)
        return ("fallback_ok", True, False, trips)
    if shared_required:
        return ("raise_503", False, False, False)
    return ("fallback_ok", True, False, False)


RLA_SCF_FAULTS = ("skip-fallback-record", "skip-trip-on-err")
RLA_SCF_ITEMS = [
    ("redis-ok-local", (True, "ok", False)),
    ("redis-ok-shared", (True, "ok", True)),
    ("redis-err-local", (True, "err", False)),
    ("redis-err-shared", (True, "err", True)),
]

matrix(RATE_LIMIT_ADAPTERS_PY, "m134_rla_sync_check_records_fallback_and_trips_breaker", (
    "rl._fallback_record(keys, now, member)",
    "return _Reservation(keys, now, member, True)",
    "except Exception:",
    "rl._trip_breaker()",
), observable_rows(computed_rows(RLA_SCF_ITEMS, _rla_sync_check_full_model), _rla_sync_check_full_model, RLA_SCF_FAULTS),
    _rla_sync_check_full_model, RLA_SCF_FAULTS, gap=240)


# 5b. auth/routes.py
def _ar_login_request_model(state, fault):
    username, password = state
    stripped = username.strip()
    if not stripped and fault != "allow-blank-user":
        return 422
    for ch in stripped:
        if unicodedata.category(ch) in ("Cc", "Cs") and fault != "allow-bad-user-char":
            return 422
    for ch in password:
        if unicodedata.category(ch) in ("Cc", "Cs") and fault != "allow-bad-pw-char":
            return 422
    return 200


AR_LR_FAULTS = ("allow-blank-user", "allow-bad-user-char", "allow-bad-pw-char")
AR_LR_ITEMS = [
    ("blank-empty", ("", "password1")),
    ("blank-spaces", ("   ", "password1")),
    ("blank-tabs", ("\t\n", "password1")),
    ("user-nul", ("alice\x00", "password1")),
    ("user-esc", ("ali\x1bce", "password1")),
    ("user-surrogate", ("ali\ud800ce", "password1")),
    ("pw-nul", ("alice", "pass\x00word")),
    ("pw-del", ("alice", "pass\x7fword")),
    ("pw-cr", ("alice", "pass\rword")),
    ("pw-surrogate", ("alice", "pass\udfffword")),
]

matrix(AUTH_ROUTES_PY, "m134_ar_login_request_validators", (
    "class LoginRequest(BaseModel):",
    "if not stripped:",
    "raise ValueError(\"username must not be blank\")",
    "_reject_nul_or_surrogate(stripped, field_name=\"username\")",
    "return _reject_nul_or_surrogate(value, field_name=\"password\")",
), observable_rows(computed_rows(AR_LR_ITEMS, _ar_login_request_model), _ar_login_request_model, AR_LR_FAULTS),
    _ar_login_request_model, AR_LR_FAULTS, gap=500)


def _ar_email_register_guards_model(state, fault):
    email_exists, explicit_username, username_exists, commit_conflict = state
    if email_exists and fault != "allow-dup-email":
        return 409
    if explicit_username and username_exists and fault != "allow-dup-username":
        return 409
    if commit_conflict and fault != "crash-on-integrity":
        return 409
    return 200


AR_ERG_FAULTS = ("allow-dup-email", "allow-dup-username", "crash-on-integrity")
AR_ERG_ITEMS = [
    ("dup-email", (True, False, False, False)),
    ("dup-email-with-uname", (True, True, False, False)),
    ("dup-explicit-uname", (False, True, True, False)),
    ("commit-race", (False, False, False, True)),
    ("commit-race-explicit", (False, True, False, True)),
]

matrix(AUTH_ROUTES_PY, "m134_ar_email_register_uniqueness_guards", (
    "if await _find_user_by_email(db, normalized_email) is not None:",
    "raise HTTPException(status_code=409, detail=\"该邮箱已注册，请直接登录\")",
    "if await find_username_matches(db, username):",
    "raise HTTPException(status_code=409, detail=\"Username already exists\")",
    "except IntegrityError:",
    "await db.rollback()",
    "raise HTTPException(status_code=409, detail=\"邮箱或用户名已被占用\") from None",
), observable_rows(computed_rows(AR_ERG_ITEMS, _ar_email_register_guards_model), _ar_email_register_guards_model, AR_ERG_FAULTS),
    _ar_email_register_guards_model, AR_ERG_FAULTS, gap=1200)


def _ar_google_create_race_recovery_model(state, fault):
    winner_found, winner_type, winner_active, second_conflict = state
    if not winner_found or winner_type != "human":
        return 409
    if not winner_active and fault != "allow-inactive-winner":
        return 401
    if second_conflict and fault != "crash-second-conflict":
        return 409
    return 200


AR_GCR_FAULTS = ("allow-inactive-winner", "crash-second-conflict")
AR_GCR_ITEMS = [
    ("inactive-winner", (True, "human", False, False)),
    ("second-conflict", (True, "human", True, True)),
    ("inactive-and-conflict", (True, "human", False, True)),
]

matrix(AUTH_ROUTES_PY, "m134_ar_google_create_race_recovery", (
    "winner_user = await db.get(User, winner_link.user_id) if winner_link is not None else None",
    "if winner_user is not None and winner_user.user_type == \"human\":",
    "if not getattr(winner_user, \"is_active\", True):",
    "raise HTTPException(status_code=401, detail=\"Inactive account\") from None",
    "raise HTTPException(status_code=409, detail=\"Google 账号绑定冲突，请重试\") from None",
), observable_rows(computed_rows(AR_GCR_ITEMS, _ar_google_create_race_recovery_model), _ar_google_create_race_recovery_model, AR_GCR_FAULTS),
    _ar_google_create_race_recovery_model, AR_GCR_FAULTS, gap=480)


def _ar_register_conflict_model(state, fault):
    uname_exists, commit_integrity = state
    if uname_exists and fault != "skip-precheck":
        return 409
    if commit_integrity and fault != "skip-integrity-catch":
        return 409
    return 200


AR_RC_FAULTS = ("skip-precheck", "skip-integrity-catch")
AR_RC_ITEMS = [
    ("existing-uname", (True, False)),
    ("race-integrity", (False, True)),
    ("both", (True, True)),
]

matrix(AUTH_ROUTES_PY, "m134_ar_register_username_conflict_and_race", (
    "if await find_username_matches(db, username):",
    "raise HTTPException(status_code=409, detail=\"Username already exists\")",
    "comparison_username=comparison_identity(username),",
    "except IntegrityError:",
    "await db.rollback()",
), observable_rows(computed_rows(AR_RC_ITEMS, _ar_register_conflict_model), _ar_register_conflict_model, AR_RC_FAULTS),
    _ar_register_conflict_model, AR_RC_FAULTS, gap=900)


def _ar_allocate_username_base_cap_model(state, fault):
    seed = state
    ascii_seed = unicodedata.normalize("NFKC", seed).strip().lower()
    cleaned = _SAFE_USERNAME_CHAR_RE.sub("_", ascii_seed).strip("._-")
    if not cleaned:
        cleaned = "user"
    if len(cleaned) < 3:
        cleaned = f"user_{cleaned}"
    if fault == "no-base-cap":
        return cleaned
    base = cleaned[:48].rstrip("._-") or "user"
    if len(base) < 3:
        base = "user"
    return base


AR_ABC_FAULTS = ("no-base-cap",)
AR_ABC_ITEMS = [
    ("len-49", "a" * 49),
    ("len-60", "b" * 60),
    ("len-100", "x" * 100),
    ("len-48-dot-tail", "a" * 47 + ".z"),
    ("len-50-dash-tail", "c" * 47 + "-xy"),
]

matrix(AUTH_ROUTES_PY, "m134_ar_allocate_username_base_capped_48", (
    "base = cleaned[:48].rstrip(\"._-\") or \"user\"",
    "if len(base) < 3:",
    "base = \"user\"",
), observable_rows(computed_rows(AR_ABC_ITEMS, _ar_allocate_username_base_cap_model), _ar_allocate_username_base_cap_model, AR_ABC_FAULTS),
    _ar_allocate_username_base_cap_model, AR_ABC_FAULTS, gap=160)


def _ar_email_login_request_model(state, fault):
    email_len, code_len = state
    if fault != "skip-email-bounds" and not (5 <= email_len <= 254):
        return 422
    if fault != "skip-code-bounds" and not (6 <= code_len <= 12):
        return 422
    return 200


AR_ELR_FAULTS = ("skip-email-bounds", "skip-code-bounds")
AR_ELR_ITEMS = [
    ("email-4", (4, 6)),
    ("email-255", (255, 6)),
    ("code-5", (10, 5)),
    ("code-13", (10, 13)),
    ("both-bad", (2, 20)),
]

matrix(AUTH_ROUTES_PY, "m134_ar_email_login_request_field_bounds", (
    "class EmailLoginRequest(BaseModel):",
    "email: str = Field(min_length=5, max_length=254)",
    "code: str = Field(min_length=6, max_length=12)",
), observable_rows(computed_rows(AR_ELR_ITEMS, _ar_email_login_request_model), _ar_email_login_request_model, AR_ELR_FAULTS),
    _ar_email_login_request_model, AR_ELR_FAULTS, gap=200)


def _ar_google_login_request_model(state, fault):
    cred_len = state
    if fault != "skip-cred-bounds" and not (10 <= cred_len <= 8192):
        return 422
    return 200


AR_GLR_FAULTS = ("skip-cred-bounds",)
AR_GLR_ITEMS = [
    ("cred-0", 0),
    ("cred-9", 9),
    ("cred-8193", 8193),
    ("cred-16384", 16384),
]

matrix(AUTH_ROUTES_PY, "m134_ar_google_login_request_credential_bounds", (
    "class GoogleLoginRequest(BaseModel):",
    "credential: str = Field(min_length=10, max_length=8192)",
), observable_rows(computed_rows(AR_GLR_ITEMS, _ar_google_login_request_model), _ar_google_login_request_model, AR_GLR_FAULTS),
    _ar_google_login_request_model, AR_GLR_FAULTS, gap=160)


def _ar_email_send_purpose_model(state, fault):
    purpose = state
    if purpose not in ("register", "login"):
        return 200 if fault == "allow-any-purpose" else 422
    return 200


AR_ESP_FAULTS = ("allow-any-purpose",)
AR_ESP_ITEMS = [
    ("reset", "reset"),
    ("delete", "delete"),
    ("admin", "admin"),
    ("empty", ""),
    ("upper", "LOGIN"),
]

matrix(AUTH_ROUTES_PY, "m134_ar_email_send_code_purpose_literal", (
    "class EmailSendCodeRequest(BaseModel):",
    "purpose: Literal[\"register\", \"login\"] = \"register\"",
), observable_rows(computed_rows(AR_ESP_ITEMS, _ar_email_send_purpose_model), _ar_email_send_purpose_model, AR_ESP_FAULTS),
    _ar_email_send_purpose_model, AR_ESP_FAULTS, gap=160)


def _ar_register_display_name_clean_model(state, fault):
    cleaned_is_none = state
    if cleaned_is_none and fault != "allow-invisible-display":
        return 422
    return 200


AR_DNC_FAULTS = ("allow-invisible-display",)
AR_DNC_ITEMS = [("invisible-only", True)]

matrix(AUTH_ROUTES_PY, "m134_ar_register_display_name_rejects_invisible", (
    "cleaned = normalize_visible_name(value)",
    "if cleaned is None:",
    "raise ValueError(\"显示名不能为空白或不可见字符\")",
), observable_rows(computed_rows(AR_DNC_ITEMS, _ar_register_display_name_clean_model), _ar_register_display_name_clean_model, AR_DNC_FAULTS),
    _ar_register_display_name_clean_model, AR_DNC_FAULTS, gap=160)


def _ar_email_send_unconfigured_model(state, fault):
    configured = state
    if not configured and fault != "ignore-unconfigured":
        return 503
    return 200


AR_ESU_FAULTS = ("ignore-unconfigured",)
AR_ESU_ITEMS = [("email-disabled", False)]

matrix(AUTH_ROUTES_PY, "m134_ar_email_send_unconfigured_returns_503", (
    "if not email_is_configured(settings):",
    "raise HTTPException(status_code=503, detail=\"邮件服务尚未配置\")",
), observable_rows(computed_rows(AR_ESU_ITEMS, _ar_email_send_unconfigured_model), _ar_email_send_unconfigured_model, AR_ESU_FAULTS),
    _ar_email_send_unconfigured_model, AR_ESU_FAULTS, gap=160)


def _ar_email_send_revoke_on_fail_model(state, fault):
    purpose, send_ok = state
    if send_ok:
        return ("sent", False)
    revoked = False if fault == "leak-otp" else True
    return ("raised", revoked)


AR_ESR_FAULTS = ("leak-otp",)
AR_ESR_ITEMS = [
    ("register-send-fail", ("register", False)),
    ("login-send-fail", ("login", False)),
]

matrix(AUTH_ROUTES_PY, "m134_ar_email_send_revokes_otp_on_delivery_error", (
    "await send_verification_email(cleaned_email, code, \"register\", settings)",
    "await revoke_email_otp(normalized_email, \"register\", settings)",
    "await send_verification_email(cleaned_email, code, \"login\", settings)",
    "await revoke_email_otp(normalized_email, \"login\", settings)",
), observable_rows(computed_rows(AR_ESR_ITEMS, _ar_email_send_revoke_on_fail_model), _ar_email_send_revoke_on_fail_model, AR_ESR_FAULTS),
    _ar_email_send_revoke_on_fail_model, AR_ESR_FAULTS, gap=900)


def _ar_google_unconfigured_503_model(state, fault):
    client_id = state
    if not client_id.strip() and fault != "ignore-missing-client-id":
        return 503
    return 200


AR_GU_FAULTS = ("ignore-missing-client-id",)
AR_GU_ITEMS = [("empty", ""), ("spaces", "   ")]

matrix(AUTH_ROUTES_PY, "m134_ar_google_login_unconfigured_returns_503", (
    "if not (settings.google_client_id or \"\").strip():",
    "raise HTTPException(status_code=503, detail=\"Google 登录尚未配置\")",
), observable_rows(computed_rows(AR_GU_ITEMS, _ar_google_unconfigured_503_model), _ar_google_unconfigured_503_model, AR_GU_FAULTS),
    _ar_google_unconfigured_503_model, AR_GU_FAULTS, gap=160)


def _ar_change_pw_full_matrix_model(state, fault):
    user_type, typ, has_sid, active, has_hash, pw_ok = state
    if user_type != "human" or typ != "human" or not has_sid:
        return 400
    if not active and fault != "skip-active":
        return 401
    if (not has_hash or not pw_ok) and fault != "skip-pw-verify":
        return 401
    return 200


AR_CPM_FAULTS = ("skip-active", "skip-pw-verify")
AR_CPM_ITEMS = [
    ("inactive", ("human", "human", True, False, True, True)),
    ("no-hash", ("human", "human", True, True, False, False)),
    ("wrong-pw", ("human", "human", True, True, True, False)),
    ("no-hash-pw-true", ("human", "human", True, True, False, True)),
]

matrix(AUTH_ROUTES_PY, "m134_ar_change_password_active_and_current_pw_check", (
    "if not current_user.is_active:",
    "raise HTTPException(status_code=401, detail=\"Inactive account\")",
    "if not current_user.password_hash or not verify_password(payload.current_password, current_user.password_hash):",
    "raise HTTPException(status_code=401, detail=\"当前密码不正确\")",
), observable_rows(computed_rows(AR_CPM_ITEMS, _ar_change_pw_full_matrix_model), _ar_change_pw_full_matrix_model, AR_CPM_FAULTS),
    _ar_change_pw_full_matrix_model, AR_CPM_FAULTS, gap=240)


def _ar_ws_ticket_non_human_403_model(state, fault):
    user_type, typ, has_sid = state
    if user_type != "human" or typ != "human" or not has_sid:
        return 400 if fault == "return-400-not-403" else 403
    return 200


AR_WT403_FAULTS = ("return-400-not-403",)
AR_WT403_ITEMS = [
    ("agent-user", ("agent", "agent", True)),
    ("agent-typ", ("human", "agent", True)),
    ("missing-sid", ("human", "human", False)),
]

matrix(AUTH_ROUTES_PY, "m134_ar_ws_ticket_denies_non_human_with_403", (
    "if current_user.user_type != \"human\" or payload.get(\"typ\") != \"human\" or not sid:",
    "raise HTTPException(status_code=403, detail=\"WebSocket tickets are only available for human sessions\")",
), observable_rows(computed_rows(AR_WT403_ITEMS, _ar_ws_ticket_non_human_403_model), _ar_ws_ticket_non_human_403_model, AR_WT403_FAULTS),
    _ar_ws_ticket_non_human_403_model, AR_WT403_FAULTS, gap=200)


def _ar_logout_vs_revoke_status_model(state, fault):
    endpoint, store_ok = state
    if not store_ok and fault != "ignore-store-failure":
        return 503
    return 200


AR_LVR_FAULTS = ("ignore-store-failure",)
AR_LVR_ITEMS = [
    ("logout-down", ("logout", False)),
    ("revoke-other-down", ("revoke_other", False)),
]

matrix(AUTH_ROUTES_PY, "m134_ar_logout_and_revoke_fail_closed_503", (
    "if not revoke_session(str(sid), int(payload.get(\"exp\", 0))):",
    "raise HTTPException(status_code=503, detail=\"Session revocation store unavailable\")",
    "if not revoke_other_sessions(current_user.id, str(sid)):",
    "raise HTTPException(status_code=503, detail=\"Session revocation store unavailable\")",
), observable_rows(computed_rows(AR_LVR_ITEMS, _ar_logout_vs_revoke_status_model), _ar_logout_vs_revoke_status_model, AR_LVR_FAULTS),
    _ar_logout_vs_revoke_status_model, AR_LVR_FAULTS, gap=900)


def _ar_email_login_release_and_clear_model(state, fault):
    has_reservation = state
    released = has_reservation if fault != "skip-release" else False
    cleared = True if fault != "skip-clear" else False
    return (released, cleared)


AR_ELRC_FAULTS = ("skip-release", "skip-clear")
AR_ELRC_ITEMS = [
    ("with-reservation", True),
    ("without-reservation", False),
]

matrix(AUTH_ROUTES_PY, "m134_ar_email_login_releases_reservation_and_clears", (
    "if reservation is not None:",
    "await reservation.release()",
    "await clear_attempts(request, \"email_login\", identifier=normalized_email)",
), observable_rows(computed_rows(AR_ELRC_ITEMS, _ar_email_login_release_and_clear_model), _ar_email_login_release_and_clear_model, AR_ELRC_FAULTS),
    _ar_email_login_release_and_clear_model, AR_ELRC_FAULTS, gap=240)


def run_checks(*, mutate: bool = False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
