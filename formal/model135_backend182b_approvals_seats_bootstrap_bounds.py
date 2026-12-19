"""Bounded Wave 182B backend approvals, seats, agent bindings, and bootstrap contracts (model135).

Anchors only already-merged production files on main (227a8c3), Wave 182B (d70837e):
- backend/app/activity/routes.py
- backend/app/agent/routes.py
- backend/app/agent/service.py
- backend/app/api/agent_bindings.py
- backend/app/api/room_bootstrap.py
- backend/app/approval/routes.py
- backend/app/approval/service.py
- backend/app/chat/service.py
- backend/app/helper/service_seats.py

All family IDs use the unique prefix ``m135_`` to avoid collisions.
Deliberately excludes all in-flight PR files (#575/#576).
"""

from collections import defaultdict
from itertools import product
import unicodedata

from model126_backend178b_delivery_routine_share_bounds import register_matrix

MODEL = "wave198a-backend182b-approvals-seats-bootstrap-bounds"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []

ACTIVITY_ROUTES_PY = "backend/app/activity/routes.py"
AGENT_ROUTES_PY = "backend/app/agent/routes.py"
AGENT_SERVICE_PY = "backend/app/agent/service.py"
AGENT_BINDINGS_PY = "backend/app/api/agent_bindings.py"
ROOM_BOOTSTRAP_PY = "backend/app/api/room_bootstrap.py"
APPROVAL_ROUTES_PY = "backend/app/approval/routes.py"
APPROVAL_SERVICE_PY = "backend/app/approval/service.py"
CHAT_SERVICE_PY = "backend/app/chat/service.py"
SERVICE_SEATS_PY = "backend/app/helper/service_seats.py"

_FORBIDDEN_CATS = frozenset({"Cc", "Cf", "Cs", "Zl", "Zp"})
_TEXT_JOINERS = frozenset({"\u200c", "\u200d"})


def matrix(path, family, fragments, rows, evaluate, faults, *, gap=900):
    register_matrix(CHECKS, SOURCE_ANCHORS, path, family, fragments, rows, evaluate, faults, gap=gap)


def observable_rows(rows, evaluate, faults):
    for name, state, expected in rows:
        if any(evaluate(state, fault) != expected for fault in faults):
            yield name, state, expected


def computed_rows(items, evaluate):
    for name, state in items:
        yield name, state, evaluate(state, None)


def _has_bad_id_chars(value: str) -> bool:
    return "\0" in value or any(0xD800 <= ord(ch) <= 0xDFFF for ch in value)


# ==============================================================================
# 1. backend/app/activity/routes.py
# ==============================================================================

def _act_room_guard_model(state, fault):
    endpoint, room_id = state
    is_empty = not room_id
    has_nul = "\0" in room_id
    has_surr = any(0xD800 <= ord(ch) <= 0xDFFF for ch in room_id)
    bad = (
        (is_empty and fault != "allow-empty")
        or (has_nul and fault != "allow-nul")
        or (has_surr and fault != "allow-surrogate")
    )
    if bad:
        detail = "Agent is not a member of this room" if endpoint != "feed" else "No access to this room"
        return (403, detail)
    return (200, "proceed")


ACT_RG_FAULTS = ("allow-empty", "allow-nul", "allow-surrogate")
ACT_RG_IDS = (
    ("empty", ""),
    ("nul-only", "\0"),
    ("nul-mid", "room\0id"),
    ("high-surr-start", chr(0xD800)),
    ("high-surr-end", chr(0xDBFF)),
    ("low-surr-start", chr(0xDC00)),
    ("low-surr-end", chr(0xDFFF)),
    ("surr-mid", "r-" + chr(0xD83D) + "-1"),
    ("bmp-before", chr(0xD7FF)),
    ("bmp-after", chr(0xE000)),
    ("valid-uuid", "550e8400-e29b-41d4-a716-446655440000"),
)
ACT_RG_ITEMS = [
    (f"{ep}-{name}", (ep, rid))
    for ep in ("events", "checkpoints", "feed")
    for name, rid in ACT_RG_IDS
]

matrix(ACTIVITY_ROUTES_PY, "m135_act_room_id_unstorable_guard", (
    'if not room_id or "\\0" in room_id or any(0xD800 <= ord(ch) <= 0xDFFF for ch in room_id):',
    'raise HTTPException(status_code=403, detail="Agent is not a member of this room")',
    'if not room_id or "\\0" in room_id or any(0xD800 <= ord(ch) <= 0xDFFF for ch in room_id):',
    'raise HTTPException(status_code=403, detail="No access to this room")',
), observable_rows(computed_rows(ACT_RG_ITEMS, _act_room_guard_model), _act_room_guard_model, ACT_RG_FAULTS),
    _act_room_guard_model, ACT_RG_FAULTS, gap=3000)


def _act_feed_window_model(state, fault):
    limit_canon, since_dup, until_dup, since_gt_until, filter_clean = state
    if not limit_canon and fault != "skip-limit-canon":
        return 422
    if (since_dup or until_dup) and fault != "skip-dup-window":
        return 422
    if since_gt_until and fault != "skip-order-check":
        return 422
    if not filter_clean and fault != "skip-filter-control":
        return 422
    return 200


ACT_FW_FAULTS = ("skip-limit-canon", "skip-dup-window", "skip-order-check", "skip-filter-control")
ACT_FW_ITEMS = [
    (f"l{int(lc)}-sd{int(sd)}-ud{int(ud)}-gt{int(gt)}-fc{int(fc)}", (lc, sd, ud, gt, fc))
    for lc, sd, ud, gt, fc in product((False, True), repeat=5)
]

matrix(ACTIVITY_ROUTES_PY, "m135_act_feed_pagination_and_window_matrix", (
    'if not canonical_integer_query_value(request.query_params.getlist("limit"), limit):',
    'if any(len(request.query_params.getlist(name)) > 1 for name in ("since", "until")):',
    "if since is not None and until is not None and since > until:",
    "reject_unicode_control_text(_filter_value, field=_filter_name)",
), observable_rows(computed_rows(ACT_FW_ITEMS, _act_feed_window_model), _act_feed_window_model, ACT_FW_FAULTS),
    _act_feed_window_model, ACT_FW_FAULTS, gap=1200)


# ==============================================================================
# 2. backend/app/agent/routes.py
# ==============================================================================

def _agr_agent_id_guard_model(agent_id, fault):
    bad = (
        (not agent_id and fault != "allow-empty")
        or ("\0" in agent_id and fault != "allow-nul")
        or (any(0xD800 <= ord(ch) <= 0xDFFF for ch in agent_id) and fault != "allow-surrogate")
    )
    return 404 if bad else 200


AGR_IG_FAULTS = ("allow-empty", "allow-nul", "allow-surrogate")
AGR_IG_ITEMS = [
    ("empty", ""),
    ("nul", "ag\0id"),
    ("surr-d800", chr(0xD800)),
    ("surr-dc00", chr(0xDC00)),
    ("surr-dfff", chr(0xDFFF)),
    ("surr-mid", "a" + chr(0xDBFF) + "b"),
    ("bmp-d7ff", chr(0xD7FF)),
    ("bmp-e000", chr(0xE000)),
    ("valid-id", "agent-001"),
]

matrix(AGENT_ROUTES_PY, "m135_agr_get_agent_id_guard", (
    'async def get_agent(agent_id: str, db: AsyncSession = Depends(get_db)) -> dict:',
    'if not agent_id or "\\0" in agent_id or any(0xD800 <= ord(ch) <= 0xDFFF for ch in agent_id):',
    'raise HTTPException(status_code=404, detail="Agent not found")',
), observable_rows(computed_rows(AGR_IG_ITEMS, _agr_agent_id_guard_model), _agr_agent_id_guard_model, AGR_IG_FAULTS),
    _agr_agent_id_guard_model, AGR_IG_FAULTS, gap=240)


def _agr_list_slice_model(state, fault):
    limit, fetched = state
    has_more = (fetched > limit) if fault != "gte-has-more" else (fetched >= limit)
    returned = min(fetched, limit) if fault != "return-extra" else fetched
    return (returned, has_more)


AGR_LS_FAULTS = ("gte-has-more", "return-extra")
AGR_LS_ITEMS = [
    (f"lim{l}-f{f}", (l, f))
    for l in (1, 10, 100)
    for f in sorted({0, 1, max(0, l - 1), l, l + 1})
]

matrix(AGENT_ROUTES_PY, "m135_agr_list_agents_has_more_slice", (
    "agents = await agent_service.list_agents(db, limit=limit + 1, offset=offset)",
    "has_more = len(agents) > limit",
    '"agents": agents[:limit],',
    '"has_more": has_more,',
), observable_rows(computed_rows(AGR_LS_ITEMS, _agr_list_slice_model), _agr_list_slice_model, AGR_LS_FAULTS),
    _agr_list_slice_model, AGR_LS_FAULTS, gap=240)


def _agr_register_bounds_model(state, fault):
    cap_len, skill_bytes = state
    cap_ok = (1 <= cap_len <= 128) if fault != "allow-cap-129" else (1 <= cap_len <= 129)
    skill_ok = (skill_bytes <= 1024) if fault != "allow-skill-1025" else (skill_bytes <= 1025)
    return (cap_ok, skill_ok)


AGR_RB_FAULTS = ("allow-cap-129", "allow-skill-1025")
AGR_RB_ITEMS = [
    (f"c{c}-s{s}", (c, s))
    for c in (0, 1, 128, 129)
    for s in (100, 1024, 1025, 2048)
]

matrix(AGENT_ROUTES_PY, "m135_agr_register_capability_and_skill_bounds", (
    "if not capability or len(capability) > 128:",
    'if len(encoded.encode("utf-8")) > 1024:',
), observable_rows(computed_rows(AGR_RB_ITEMS, _agr_register_bounds_model), _agr_register_bounds_model, AGR_RB_FAULTS),
    _agr_register_bounds_model, AGR_RB_FAULTS, gap=600)


# ==============================================================================
# 3. backend/app/agent/service.py
# ==============================================================================

def _ags_preauth_delegate_model(state, fault):
    has_uid, preauthorized = state
    calls_auth = (has_uid and not preauthorized) if fault != "skip-auth-call" else False
    passes_namespace = calls_auth if fault != "redundant-db-get" else False
    return (calls_auth, passes_namespace)


AGS_PD_FAULTS = ("skip-auth-call", "redundant-db-get")
AGS_PD_ITEMS = [
    (f"u{int(u)}-p{int(p)}", (u, p)) for u, p in product((False, True), repeat=2)
]

matrix(AGENT_SERVICE_PY, "m135_ags_register_preauthorized_namespace_delegate", (
    "if agent_user_id is not None and not preauthorized:",
    "await authorize_agent_registration(db, SimpleNamespace(id=agent_user_id), name)",
), observable_rows(computed_rows(AGS_PD_ITEMS, _ags_preauth_delegate_model), _ags_preauth_delegate_model, AGS_PD_FAULTS),
    _ags_preauth_delegate_model, AGS_PD_FAULTS, gap=240)


def _ags_identity_conflict_model(state, fault):
    record_exists, existing_uid, caller_uid = state
    if not record_exists:
        return "insert"
    if caller_uid is None:
        return "update-unlinked"
    if existing_uid is None or existing_uid == caller_uid:
        return "update-linked"
    if fault == "allow-hijack":
        return "update-linked"
    return "403-conflict"


AGS_IC_FAULTS = ("allow-hijack",)
AGS_IC_ITEMS = [
    ("new-none", (False, None, None)),
    ("new-caller", (False, None, "u1")),
    ("exists-none-caller-none", (True, None, None)),
    ("exists-u1-caller-none", (True, "u1", None)),
    ("exists-none-caller-u1", (True, None, "u1")),
    ("exists-u1-caller-u1", (True, "u1", "u1")),
    ("exists-u1-caller-u2", (True, "u1", "u2")),
    ("exists-u2-caller-u1", (True, "u2", "u1")),
]

matrix(AGENT_SERVICE_PY, "m135_ags_register_identity_conflict_cas", (
    "if agent_user_id is not None:",
    "(AgentCardRecord.agent_user_id.is_(None)) | (AgentCardRecord.agent_user_id == agent_user_id),",
    "if linked.rowcount != 1:",
    'raise HTTPException(status_code=403, detail="Agent registry identity conflict")',
), observable_rows(computed_rows(AGS_IC_ITEMS, _ags_identity_conflict_model), _ags_identity_conflict_model, AGS_IC_FAULTS),
    _ags_identity_conflict_model, AGS_IC_FAULTS, gap=480)


def _ags_cap_skill_model(state, fault):
    is_str, length, exact, is_finite, size_bytes = state
    cap_ok = is_str and (length <= 128 if fault != "allow-cap-129" else length <= 129) and exact
    skill_ok = is_finite and (size_bytes <= 1024 if fault != "allow-skill-1025" else size_bytes <= 1025) and exact
    return (cap_ok, skill_ok)


AGS_CS_FAULTS = ("allow-cap-129", "allow-skill-1025")
AGS_CS_ITEMS = [
    (f"s{int(s)}-l{l}-e{int(e)}-f{int(f)}-b{b}", (s, l, e, f, b))
    for s in (True,)
    for l in (128, 129)
    for e in (False, True)
    for f in (False, True)
    for b in (1024, 1025)
]

matrix(AGENT_SERVICE_PY, "m135_ags_validate_capabilities_and_skills_matrix", (
    "def validate_capability_entries(value: list[str]) -> list[str]:",
    "if not isinstance(capability, str) or len(capability) > 128 or not _metadata_text_is_exact(capability):",
    "def validate_skill_entries(value: list[dict]) -> list[dict]:",
    "if json_tree_has_nonfinite_number(skill):",
    "if len(encoded_bytes) > 1024:",
), observable_rows(computed_rows(AGS_CS_ITEMS, _ags_cap_skill_model), _ags_cap_skill_model, AGS_CS_FAULTS),
    _ags_cap_skill_model, AGS_CS_FAULTS, gap=600)


# ==============================================================================
# 4. backend/app/api/agent_bindings.py
# ==============================================================================

def _ab_bad_text_model(value, fault):
    has_nul = "\0" in value
    has_surr = any(0xD800 <= ord(ch) <= 0xDFFF for ch in value)
    if fault == "ignore-nul":
        return has_surr
    if fault == "ignore-surrogate":
        return has_nul
    return has_nul or has_surr


AB_BT_FAULTS = ("ignore-nul", "ignore-surrogate")
AB_BT_ITEMS = [
    ("empty", ""),
    ("ascii", "invite-123.secret"),
    ("nul-only", "\0"),
    ("nul-lead", "\0abc"),
    ("nul-trail", "abc\0"),
    ("high-d800", chr(0xD800)),
    ("high-dbff", chr(0xDBFF)),
    ("low-dc00", chr(0xDC00)),
    ("low-dfff", chr(0xDFFF)),
    ("bmp-d7ff", chr(0xD7FF)),
    ("bmp-e000", chr(0xE000)),
    ("both-bad", "a\0" + chr(0xD800)),
    ("cjk-clean", "助手绑定"),
]

matrix(AGENT_BINDINGS_PY, "m135_ab_bad_text_boundary", (
    "def _bad_text(value: str) -> bool:",
    'return "\\0" in value or any(0xD800 <= ord(ch) <= 0xDFFF for ch in value)',
), observable_rows(computed_rows(AB_BT_ITEMS, _ab_bad_text_model), _ab_bad_text_model, AB_BT_FAULTS),
    _ab_bad_text_model, AB_BT_FAULTS, gap=120)


def _ab_claim_code_guard_model(code, fault):
    if len(code) > 128 and fault != "allow-len-129":
        return 409
    invite_id = code.partition(".")[0]
    if not invite_id and fault != "allow-empty-prefix":
        return 409
    if _has_bad_id_chars(code) and fault != "allow-bad-text":
        return 409
    return 200


AB_CC_FAULTS = ("allow-len-129", "allow-empty-prefix", "allow-bad-text")
AB_CC_ITEMS = [
    ("len-128", "a" * 36 + "." + "b" * 91),
    ("len-129", "a" * 36 + "." + "b" * 92),
    ("empty", ""),
    ("dot-prefix", ".secret"),
    ("nul-prefix", "id\0.secret"),
    ("nul-secret", "id.sec\0ret"),
    ("surr-prefix", chr(0xD800) + ".secret"),
    ("surr-secret", "id." + chr(0xDFFF)),
    ("valid", "inv-1.secret"),
]

matrix(AGENT_BINDINGS_PY, "m135_ab_claim_invitation_code_guard", (
    "if len(code) > 128:",
    'invite_id = code.partition(".")[0]',
    "if not invite_id or _bad_text(code): _reject_claim()",
), observable_rows(computed_rows(AB_CC_ITEMS, _ab_claim_code_guard_model), _ab_claim_code_guard_model, AB_CC_FAULTS),
    _ab_claim_code_guard_model, AB_CC_FAULTS, gap=240)


def _ab_revoke_id_guard_model(invite_id, fault):
    bad = (
        (not invite_id and fault != "allow-empty")
        or (len(invite_id) > 36 and fault != "allow-len-37")
        or (_has_bad_id_chars(invite_id) and fault != "allow-bad-text")
    )
    return 404 if bad else 200


AB_RI_FAULTS = ("allow-empty", "allow-len-37", "allow-bad-text")
AB_RI_ITEMS = [
    ("empty", ""),
    ("len-36", "a" * 36),
    ("len-37", "a" * 37),
    ("nul", "inv\0id"),
    ("high-surr", "inv" + chr(0xD800)),
    ("low-surr", "inv" + chr(0xDC00)),
    ("valid-uuid", "550e8400-e29b-41d4-a716-446655440000"),
]

matrix(AGENT_BINDINGS_PY, "m135_ab_revoke_invitation_id_guard", (
    "async def revoke_invitation(invite_id: str, db: AsyncSession = Depends(get_db),",
    "if not invite_id or len(invite_id) > 36 or _bad_text(invite_id):",
    'raise HTTPException(404, "Invitation not found")',
), observable_rows(computed_rows(AB_RI_ITEMS, _ab_revoke_id_guard_model), _ab_revoke_id_guard_model, AB_RI_FAULTS),
    _ab_revoke_id_guard_model, AB_RI_FAULTS, gap=240)


def _ab_claim_cas_model(state, fault):
    owner_human, owner_active, unconsumed, unrevoked, unexpired, target_ok, agent_unbound = state
    if not (owner_human and owner_active) and fault != "skip-owner-check":
        return 409
    if not (unconsumed and unrevoked and unexpired and target_ok) and fault != "skip-invite-cas":
        return 409
    if not agent_unbound and fault != "allow-rebind":
        return 409
    return 200


AB_CAS_FAULTS = ("skip-owner-check", "skip-invite-cas", "allow-rebind")
AB_CAS_ITEMS = [
    (f"oh{int(oh)}-oa{int(oa)}-uc{int(uc)}-ur{int(ur)}-ux{int(ux)}-tk{int(tk)}-au{int(au)}",
     (oh, oa, uc, ur, ux, tk, au))
    for oh, oa, uc, ur, ux, tk, au in product((False, True), repeat=7)
    if (oh and oa and uc and ur and ux and tk and au)
    or sum(not x for x in (oh, oa, uc, ur, ux, tk, au)) == 1
]

matrix(AGENT_BINDINGS_PY, "m135_ab_claim_owner_and_atomic_bind_cas", (
    'if owner is None or owner.user_type != "human" or not owner.is_active:',
    "AgentBindingInvite.consumed_at.is_(None), AgentBindingInvite.revoked_at.is_(None),",
    "AgentBindingInvite.expires_at > now,",
    "User.id == agent_id, User.user_type == \"agent\", User.owner_user_id.is_(None)",
), observable_rows(computed_rows(AB_CAS_ITEMS, _ab_claim_cas_model), _ab_claim_cas_model, AB_CAS_FAULTS),
    _ab_claim_cas_model, AB_CAS_FAULTS, gap=900)


# ==============================================================================
# 5. backend/app/api/room_bootstrap.py
# ==============================================================================

def _rb_room_id_guard_model(room_id, fault):
    bad = (
        (not room_id and fault != "allow-empty")
        or ("\0" in room_id and fault != "allow-nul")
        or (any(0xD800 <= ord(ch) <= 0xDFFF for ch in room_id) and fault != "allow-surrogate")
    )
    return 404 if bad else 200


RB_RG_FAULTS = ("allow-empty", "allow-nul", "allow-surrogate")
RB_RG_ITEMS = [
    ("empty", ""),
    ("nul-only", "\0"),
    ("nul-mid", "room\0one"),
    ("high-d800", chr(0xD800)),
    ("high-dbff", chr(0xDBFF)),
    ("low-dc00", chr(0xDC00)),
    ("low-dfff", chr(0xDFFF)),
    ("bmp-d7ff", chr(0xD7FF)),
    ("bmp-e000", chr(0xE000)),
    ("valid-id", "room-alpha"),
]

matrix(ROOM_BOOTSTRAP_PY, "m135_rb_room_id_unstorable_404", (
    "async def room_bootstrap(",
    'if not room_id or "\\0" in room_id or any(0xD800 <= ord(ch) <= 0xDFFF for ch in room_id):',
    'raise HTTPException(status_code=404, detail="房间不存在或已关闭")',
), observable_rows(computed_rows(RB_RG_ITEMS, _rb_room_id_guard_model), _rb_room_id_guard_model, RB_RG_FAULTS),
    _rb_room_id_guard_model, RB_RG_FAULTS, gap=240)


def _rb_resolution_and_role_model(state, fault):
    exact_match, name_matches, is_active, role, pending = state
    if exact_match:
        found = True
    elif name_matches == 1:
        found = True
    elif name_matches >= 2 and fault == "pick-first-ambiguous":
        found = True
    else:
        found = False
    if not found or (not is_active and fault != "allow-inactive"):
        return 404
    if role is None:
        return "403-pending" if pending else "403-denied"
    if role not in ("owner", "member", "viewer") and fault != "allow-unknown-role":
        return "403-denied"
    return (200, role)


RB_RR_FAULTS = ("pick-first-ambiguous", "allow-inactive", "allow-unknown-role")
RB_RR_ITEMS = [
    (f"ex{int(ex)}-nm{nm}-ac{int(ac)}-r{ri}-pd{int(pd)}", (ex, nm, ac, role, pd))
    for ex in (False, True)
    for nm in (0, 1, 2)
    for ac in (False, True)
    for ri, role in enumerate((None, "owner", "member", "viewer", "guest"))
    for pd in (False, True)
    if (not ex or nm == 0) and (role is None or not pd)
]

matrix(ROOM_BOOTSTRAP_PY, "m135_rb_resolution_and_role_matrix", (
    "if room_rows and room_rows[0][0].id == room_id:",
    "elif len(room_rows) == 1:",
    "if room is None or not room.is_active:",
    "if permission is None:",
    'if permission.role not in ("owner", "member", "viewer"):',
), observable_rows(computed_rows(RB_RR_ITEMS, _rb_resolution_and_role_model), _rb_resolution_and_role_model, RB_RR_FAULTS),
    _rb_resolution_and_role_model, RB_RR_FAULTS, gap=360)


# ==============================================================================
# 6. backend/app/approval/routes.py
# ==============================================================================

def _apr_forbidden_text_model(state, fault):
    text, multiline = state
    if "\0" in text and fault != "allow-nul":
        return False
    for ch in text:
        if ch in _TEXT_JOINERS:
            if fault == "forbid-joiner":
                return False
            continue
        if multiline and ch in "\t\n\r":
            if fault == "forbid-multiline-nl":
                return False
            continue
        if unicodedata.category(ch) in _FORBIDDEN_CATS:
            if fault == "allow-surrogate" and unicodedata.category(ch) == "Cs":
                continue
            return False
    return True


APR_FT_FAULTS = ("allow-nul", "forbid-joiner", "forbid-multiline-nl", "allow-surrogate")
APR_FT_ITEMS = [
    ("single-clean", ("审批标题", False)),
    ("single-nul", ("a\0b", False)),
    ("single-nl", ("a\nb", False)),
    ("single-tab", ("a\tb", False)),
    ("single-surr", (chr(0xD800), False)),
    ("single-zwnj", ("a\u200cb", False)),
    ("single-zwj", ("a\u200db", False)),
    ("single-zl", ("a\u2028b", False)),
    ("single-zp", ("a\u2029b", False)),
    ("single-bidi", ("a\u202eb", False)),
    ("multi-clean", ("line1\nline2", True)),
    ("multi-tab-cr", ("a\tb\r\nc", True)),
    ("multi-nul", ("line1\0line2", True)),
    ("multi-surr", ("ok" + chr(0xDC00), True)),
    ("multi-zwj", ("👨\u200d💻", True)),
    ("multi-zl", ("a\u2028b", True)),
]

matrix(APPROVAL_ROUTES_PY, "m135_apr_reject_forbidden_text_modes", (
    "def _reject_forbidden_text(value: str, *, multiline: bool) -> str:",
    'if "\\0" in value:',
    'if char in _TEXT_JOINERS or (multiline and char in "\\t\\n\\r"):',
    "unicodedata.category(char) in forbidden",
), observable_rows(computed_rows(APR_FT_ITEMS, _apr_forbidden_text_model), _apr_forbidden_text_model, APR_FT_FAULTS),
    _apr_forbidden_text_model, APR_FT_FAULTS, gap=240)


def _apr_batch_id_model(item, fault):
    if not isinstance(item, str) or not item.strip() or len(item) > 36:
        return False
    if item != item.strip() and fault != "allow-padding":
        return False
    if "\0" in item and fault != "allow-nul":
        return False
    if any(unicodedata.category(ch) in _FORBIDDEN_CATS for ch in item):
        if fault != "allow-cs" or any(unicodedata.category(ch) != "Cs" for ch in item):
            return False
    return True


APR_BI_FAULTS = ("allow-padding", "allow-nul", "allow-cs")
APR_BI_ITEMS = [
    ("valid-uuid", "550e8400-e29b-41d4-a716-446655440000"),
    ("lead-space", " abc"),
    ("trail-space", "abc "),
    ("lead-tab", "\tabc"),
    ("trail-nl", "abc\n"),
    ("nul-mid", "a\0b"),
    ("surr-high", "a" + chr(0xD800)),
    ("surr-low", "a" + chr(0xDFFF)),
    ("len-36", "x" * 36),
    ("len-37", "x" * 37),
    ("empty", ""),
    ("ws-only", "   "),
]

matrix(APPROVAL_ROUTES_PY, "m135_apr_batch_decide_ids_strict_guard", (
    "if not isinstance(item, str) or not item.strip() or len(item) > 36:",
    "if item != item.strip():",
    "_reject_forbidden_text(item, multiline=False)",
), observable_rows(computed_rows(APR_BI_ITEMS, _apr_batch_id_model), _apr_batch_id_model, APR_BI_FAULTS),
    _apr_batch_id_model, APR_BI_FAULTS, gap=240)


def _apr_path_id_guard_model(state, fault):
    endpoint, ident = state
    bad = (
        (not ident and fault != "allow-empty")
        or ("\0" in ident and fault != "allow-nul")
        or (any(unicodedata.category(c) == "Cs" for c in ident) and fault != "allow-surrogate")
    )
    if bad:
        return 404 if endpoint == "approve" else 403
    return 200


APR_PI_FAULTS = ("allow-empty", "allow-nul", "allow-surrogate")
APR_PI_ITEMS = [
    (f"{ep}-{name}", (ep, val))
    for ep in ("create", "list", "approve")
    for name, val in (
        ("empty", ""),
        ("nul", "id\0x"),
        ("high-surr", chr(0xD800)),
        ("low-surr", chr(0xDFFF)),
        ("valid", "apr-123"),
    )
]

matrix(APPROVAL_ROUTES_PY, "m135_apr_path_id_unstorable_guards", (
    'if not room_id or "\\0" in room_id or any(unicodedata.category(c) == "Cs" for c in room_id):',
    'raise HTTPException(status_code=403, detail="No access to this room")',
    'if not room_id or "\\0" in room_id or any(unicodedata.category(c) == "Cs" for c in room_id):',
    'raise HTTPException(status_code=403, detail="No access to this room")',
    'if not approval_id or "\\0" in approval_id or any(unicodedata.category(c) == "Cs" for c in approval_id):',
    'raise HTTPException(status_code=404, detail="Approval not found")',
), observable_rows(computed_rows(APR_PI_ITEMS, _apr_path_id_guard_model), _apr_path_id_guard_model, APR_PI_FAULTS),
    _apr_path_id_guard_model, APR_PI_FAULTS, gap=3000)


def _apr_xmtp_mask_model(state, fault):
    transport, op = state
    if op == "create":
        if transport == "xmtp" and fault != "allow-xmtp-create":
            return (409, "body_not_on_hub")
        return (200, "created")
    if transport == "xmtp" and fault != "leak-xmtp-body":
        return ("", None, None)
    return ("title", "desc", (("k", "v"),))


APR_XM_FAULTS = ("allow-xmtp-create", "leak-xmtp-body")
APR_XM_ITEMS = [
    (f"{t}-{op}", (t, op))
    for t in ("hub", "xmtp")
    for op in ("create", "list")
]

matrix(APPROVAL_ROUTES_PY, "m135_apr_xmtp_zero_plaintext_boundary", (
    'if room.transport == "xmtp":',
    'payload["title"] = ""',
    'payload["description"] = None',
    'payload["metadata"] = None',
    'if room.transport == "xmtp":',
    'raise HTTPException(status_code=409, detail="body_not_on_hub")',
), observable_rows(computed_rows(APR_XM_ITEMS, _apr_xmtp_mask_model), _apr_xmtp_mask_model, APR_XM_FAULTS),
    _apr_xmtp_mask_model, APR_XM_FAULTS, gap=1500)


# ==============================================================================
# 7. backend/app/approval/service.py
# ==============================================================================

def _aps_batch_validation_model(state, fault):
    decision, is_seq, has_blank, has_unstorable, has_high_risk = state
    if decision not in ("approved", "rejected") and fault != "allow-bad-decision":
        return "ValueError-decision"
    if not is_seq and fault != "allow-non-list":
        return "ValueError-list"
    if has_blank and fault != "allow-blank":
        return "ValueError-blank"
    if has_unstorable and fault != "allow-unstorable":
        return "ValueError-unstorable"
    if has_high_risk and fault != "allow-high-risk":
        return "HighRiskBatchForbidden"
    return "commit-ordered"


APS_BV_FAULTS = ("allow-bad-decision", "allow-non-list", "allow-blank", "allow-unstorable", "allow-high-risk")
APS_BV_ITEMS = [
    (f"d{di}-sq{int(sq)}-bl{int(bl)}-un{int(un)}-hr{int(hr)}", (dec, sq, bl, un, hr))
    for di, dec in enumerate(("approved", "rejected", "pending"))
    for sq in (False, True)
    for bl in (False, True)
    for un in (False, True)
    for hr in (False, True)
]

matrix(APPROVAL_SERVICE_PY, "m135_aps_decide_batch_input_and_risk_guards", (
    'if decision not in ("approved", "rejected"):',
    "if not isinstance(approval_ids, (list, tuple)):",
    "if not isinstance(raw_id, str) or not raw_id.strip():",
    '_require_storable_text(raw_id, "approval_id")',
    "if high_risk_ids:",
    "raise HighRiskBatchForbidden(high_risk_ids)",
), observable_rows(computed_rows(APS_BV_ITEMS, _aps_batch_validation_model), _aps_batch_validation_model, APS_BV_FAULTS),
    _aps_batch_validation_model, APS_BV_FAULTS, gap=900)


def _aps_grant_consume_model(state, fault):
    id_ok, found, unconsumed, unexpired, scope_ok, agent_ok, hash_ok, cas_won = state
    if not id_ok and fault != "skip-id-guard":
        return "ValueError-not-found"
    if not found:
        return "ValueError-not-found"
    if not unconsumed:
        return "ValueError-consumed"
    if not unexpired and fault != "skip-expiry":
        return "ValueError-expired"
    if not scope_ok:
        return "ValueError-scope"
    if not agent_ok:
        return "ValueError-recipient"
    if not hash_ok:
        return "ValueError-hash"
    if not cas_won and fault != "ignore-cas-loss":
        return "ValueError-cas-lost"
    return "consumed-committed"


APS_GC_FAULTS = ("skip-id-guard", "skip-expiry", "ignore-cas-loss")
APS_GC_ITEMS = [
    ("all-ok", (True, True, True, True, True, True, True, True)),
    ("bad-id", (False, True, True, True, True, True, True, True)),
    ("expired-before-cas", (True, True, True, False, True, True, True, True)),
    ("cas-lost-race", (True, True, True, True, True, True, True, False)),
    ("bad-id-expired", (False, True, True, False, True, True, True, True)),
    ("expired-cas-lost", (True, True, True, False, True, True, True, False)),
]

matrix(APPROVAL_SERVICE_PY, "m135_aps_verify_and_consume_grant_cas", (
    "if not isinstance(grant_id, str) or not grant_id:",
    '_require_storable_text(grant_id, "grant_id")',
    "ActionGrant.consumed_at.is_(None),",
    "ActionGrant.expires_at > now,",
    ".execution_options(synchronize_session=False)",
    'set_committed_value(grant, "consumed_at", now)',
), observable_rows(computed_rows(APS_GC_ITEMS, _aps_grant_consume_model), _aps_grant_consume_model, APS_GC_FAULTS),
    _aps_grant_consume_model, APS_GC_FAULTS, gap=1200)


# ==============================================================================
# 8. backend/app/chat/service.py
# ==============================================================================

def _cs_resolve_room_model(state, fault):
    identifier, exact_id, active_name_matches = state
    if not identifier and fault != "allow-empty":
        return None
    if _has_bad_id_chars(identifier) and fault != "allow-bad-text":
        return None
    if exact_id:
        return "by-id"
    if active_name_matches == 1:
        return "by-name"
    if active_name_matches >= 2 and fault == "pick-first-ambiguous":
        return "by-name"
    return None


CS_RR_FAULTS = ("allow-empty", "allow-bad-text", "pick-first-ambiguous")
CS_RR_ITEMS = [
    ("empty", ("", False, 0)),
    ("nul", ("room\0a", True, 0)),
    ("high-surr", ("room" + chr(0xD800), True, 0)),
    ("low-surr", ("room" + chr(0xDC00), True, 0)),
    ("exact-id", ("room-1", True, 0)),
    ("exact-beats-ambig", ("room-1", True, 2)),
    ("unique-name", ("alpha", False, 1)),
    ("ambig-name-2", ("dup", False, 2)),
    ("ambig-name-5", ("dup", False, 5)),
    ("no-match", ("missing", False, 0)),
]

matrix(CHAT_SERVICE_PY, "m135_cs_resolve_room_guard_and_ambiguity", (
    "async def resolve_room(db: AsyncSession, identifier: str) -> Room | None:",
    'if not identifier or "\\0" in identifier or any(0xD800 <= ord(ch) <= 0xDFFF for ch in identifier):',
    "return None",
    "stmt = select(Room).where(Room.name == identifier, Room.is_active == True).limit(2)",
    "return matches[0] if len(matches) == 1 else None",
), observable_rows(computed_rows(CS_RR_ITEMS, _cs_resolve_room_model), _cs_resolve_room_model, CS_RR_FAULTS),
    _cs_resolve_room_model, CS_RR_FAULTS, gap=360)


def _cs_agent_channel_flags_model(room_id, fault):
    is_agent = room_id.startswith("_agent_")
    if fault == "invert-active":
        return (is_agent, "hub" if is_agent else "xmtp")
    if fault == "force-xmtp":
        return (not is_agent, "xmtp")
    return (not is_agent, "hub" if is_agent else "xmtp")


CS_AC_FAULTS = ("invert-active", "force-xmtp")
CS_AC_ITEMS = [
    ("agent-room", "_agent_bot1"),
    ("normal-room", "room-123"),
    ("underscore-only", "_room"),
    ("prefix-mid", "r_agent_1"),
]

matrix(CHAT_SERVICE_PY, "m135_cs_get_or_create_agent_channel_flags", (
    'is_agent_channel = room_id.startswith("_agent_")',
    "is_active=not is_agent_channel,",
    'transport="hub" if is_agent_channel else "xmtp",',
), observable_rows(computed_rows(CS_AC_ITEMS, _cs_agent_channel_flags_model), _cs_agent_channel_flags_model, CS_AC_FAULTS),
    _cs_agent_channel_flags_model, CS_AC_FAULTS, gap=180)


# ==============================================================================
# 9. backend/app/helper/service_seats.py
# ==============================================================================

def _ss_is_storable_id_model(value, fault):
    if not value and fault != "allow-empty":
        return False
    if "\0" in value and fault != "allow-nul":
        return False
    if any(0xD800 <= ord(ch) <= 0xDFFF for ch in value) and fault != "allow-surrogate":
        return False
    return True


SS_IS_FAULTS = ("allow-empty", "allow-nul", "allow-surrogate")
SS_IS_ITEMS = [
    ("empty", ""),
    ("nul", "s\0t"),
    ("high-d800", chr(0xD800)),
    ("low-dfff", chr(0xDFFF)),
    ("bmp-d7ff", chr(0xD7FF)),
    ("bmp-e000", chr(0xE000)),
    ("valid", "seat-abc"),
]

matrix(SERVICE_SEATS_PY, "m135_ss_is_storable_id", (
    "def _is_storable_id(value: str) -> bool:",
    'return bool(value) and "\\0" not in value and not any(0xD800 <= ord(ch) <= 0xDFFF for ch in value)',
), observable_rows(computed_rows(SS_IS_ITEMS, _ss_is_storable_id_model), _ss_is_storable_id_model, SS_IS_FAULTS),
    _ss_is_storable_id_model, SS_IS_FAULTS, gap=120)


def _ss_room_seat_or_404_model(state, fault):
    room_ok, seat_ok, exists, same_room = state
    if not (room_ok and seat_ok) and fault != "skip-storable":
        return 404
    if not exists:
        return 404
    if not same_room and fault != "skip-room-match":
        return 404
    return 200


SS_RS_FAULTS = ("skip-storable", "skip-room-match")
SS_RS_ITEMS = [
    (f"r{int(r)}-s{int(s)}-e{int(e)}-m{int(m)}", (r, s, e, m))
    for r, s, e, m in product((False, True), repeat=4)
]

matrix(SERVICE_SEATS_PY, "m135_ss_room_seat_or_404", (
    "async def _room_seat_or_404(db: AsyncSession, room_id: str, seat_id: str) -> AgentSeat:",
    "if not (_is_storable_id(seat_id) and _is_storable_id(room_id)):",
    'raise HTTPException(404, "Seat not found")',
    "if seat is None or seat.room_id != room_id:",
), observable_rows(computed_rows(SS_RS_ITEMS, _ss_room_seat_or_404_model), _ss_room_seat_or_404_model, SS_RS_FAULTS),
    _ss_room_seat_or_404_model, SS_RS_FAULTS, gap=240)


def _ss_sponsor_authority_model(state, fault):
    has_helper, owner_found, owner_type, owner_active, member_role_ok = state
    path = "helper-join" if has_helper else "agent-alias-join"
    if not owner_found:
        return 403
    if owner_type != "human" and fault != "allow-agent-owner":
        return 403
    if not owner_active and fault != "allow-inactive-owner":
        return 403
    if not member_role_ok and fault != "skip-room-role":
        return 403
    return (200, path)


SS_SA_FAULTS = ("allow-agent-owner", "allow-inactive-owner", "skip-room-role")
SS_SA_ITEMS = [
    (f"h{int(h)}-f{int(f)}-t{ti}-a{int(a)}-m{int(m)}", (h, f, ot, a, m))
    for h in (False, True)
    for f in (False, True)
    for ti, ot in enumerate(("human", "agent"))
    for a in (False, True)
    for m in (False, True)
]

matrix(SERVICE_SEATS_PY, "m135_ss_sponsor_authority_single_join_matrix", (
    "async def _require_seat_sponsor_authority_under_room_lock(db: AsyncSession, seat: AgentSeat) -> None:",
    "if seat.helper_id is not None:",
    ".join(HelperDevice, HelperDevice.owner_user_id == User.id)",
    "agent_user = aliased(User)",
    ".join(agent_user, agent_user.owner_user_id == User.id)",
    'if owner is None or owner.user_type != "human" or not owner.is_active:',
    'raise HTTPException(403, "Seat owner unavailable")',
    "await _check_owner_member_role_under_room_lock(db, seat.room_id, owner.id)",
), observable_rows(computed_rows(SS_SA_ITEMS, _ss_sponsor_authority_model), _ss_sponsor_authority_model, SS_SA_FAULTS),
    _ss_sponsor_authority_model, SS_SA_FAULTS, gap=600)


def _ss_endpoint_guards_model(state, fault):
    endpoint, helper_ok, id_ok, removed, paused = state
    if endpoint in ("get_seat", "refresh_agent_token") and not helper_ok:
        return 401
    if not id_ok and fault != "skip-id-guard":
        return 404
    if endpoint == "get_agent_seat_status":
        return "removed" if removed else "live"
    if endpoint in ("refresh_agent_seat_token", "refresh_agent_token"):
        if removed and fault != "allow-refresh-removed":
            return 409
        if paused and fault != "allow-refresh-paused":
            return 409
        return 200
    return 409 if removed else 200


SS_EG_FAULTS = ("skip-id-guard", "allow-refresh-removed", "allow-refresh-paused")
SS_EG_ITEMS = [
    (f"{ep}-h{int(h)}-i{int(i)}-r{int(r)}-p{int(p)}", (ep, h, i, r, p))
    for ep in ("mark_group_added", "get_agent_seat_status", "refresh_agent_seat_token", "get_seat", "refresh_agent_token")
    for h in (True,)
    for i in (False, True)
    for r in (False, True)
    for p in (False, True)
]

matrix(SERVICE_SEATS_PY, "m135_ss_seat_endpoints_unstorable_and_state_guards", (
    'if not (_is_storable_id(seat_id) and _is_storable_id(room_id)): raise HTTPException(404, "Seat not found")',
    'if not _is_storable_id(seat_id): raise HTTPException(404, "Seat not found")',
    'if not _is_storable_id(seat_id): raise HTTPException(404, "Seat not found")',
    'if not _is_storable_id(seat_id): raise HTTPException(404, "Seat not found")',
    'if not _is_storable_id(seat_id): raise HTTPException(404, "Seat not found")',
), observable_rows(computed_rows(SS_EG_ITEMS, _ss_endpoint_guards_model), _ss_endpoint_guards_model, SS_EG_FAULTS),
    _ss_endpoint_guards_model, SS_EG_FAULTS, gap=9000)


def _ss_heartbeat_matrix_model(state, fault):
    helper_revoked, seat_removed, seat_paused, versions_empty = state
    stop = seat_removed
    pause = (not helper_revoked) and (not seat_removed) and seat_paused
    if fault == "pause-when-removed" and seat_paused and seat_removed:
        pause = True
    if fault == "pause-when-revoked" and helper_revoked and seat_paused and not seat_removed:
        pause = True
    rooms = (not helper_revoked) and (not versions_empty)
    if fault == "rooms-when-revoked" and helper_revoked and not versions_empty:
        rooms = True
    return (stop, pause, rooms)


SS_HB_FAULTS = ("pause-when-removed", "pause-when-revoked", "rooms-when-revoked")
SS_HB_ITEMS = [
    (f"hr{int(hr)}-sr{int(sr)}-sp{int(sp)}-ve{int(ve)}", (hr, sr, sp, ve))
    for hr, sr, sp, ve in product((False, True), repeat=4)
]

matrix(SERVICE_SEATS_PY, "m135_ss_heartbeat_stop_pause_rooms_matrix", (
    "if helper.revoked_at is None:",
    "AgentSeat.paused_at.isnot(None),",
    "AgentSeat.removed_at.is_(None),",
    "paused = [] if helper.revoked_at is not None else [",
    "if removed_at is None and paused_at is not None",
    "room_rows = [] if helper.revoked_at is not None else (",
), observable_rows(computed_rows(SS_HB_ITEMS, _ss_heartbeat_matrix_model), _ss_heartbeat_matrix_model, SS_HB_FAULTS),
    _ss_heartbeat_matrix_model, SS_HB_FAULTS, gap=1200)


# ==============================================================================
# Additional high-signal boundary matrices (bring backend182b >= 500 checks)
# ==============================================================================

def _apr_metadata_and_risk_matrix_model(state, fault):
    risk_valid, has_nonfinite, size_bytes, node_count = state
    if not risk_valid and fault != "allow-bad-risk":
        return "422-risk"
    if node_count > 10000 and fault != "allow-huge-tree":
        return "422-tree"
    if has_nonfinite and fault != "allow-nonfinite":
        return "422-nonfinite"
    if size_bytes > 4096 and fault != "allow-huge-bytes":
        return "422-bytes"
    return "ok"


APR_MR_FAULTS = ("allow-bad-risk", "allow-huge-tree", "allow-nonfinite", "allow-huge-bytes")
APR_MR_ITEMS = [
    (f"rk{int(rk)}-nf{int(nf)}-b{sb}-n{nc}", (rk, nf, sb, nc))
    for rk in (False, True)
    for nf in (False, True)
    for sb in (100, 4096, 4097)
    for nc in (10, 10001)
]

matrix(APPROVAL_ROUTES_PY, "m135_apr_metadata_and_risk_level_matrix", (
    "if seen > 10000:",
    'raise ValueError("metadata payload too large")',
    'risk_level: str = Field(default="low", pattern="^(low|medium|high)$")',
    "if json_tree_has_nonfinite_number(value):",
    'if len(serialized.encode("utf-8")) > 4096:',
), observable_rows(computed_rows(APR_MR_ITEMS, _apr_metadata_and_risk_matrix_model), _apr_metadata_and_risk_matrix_model, APR_MR_FAULTS),
    _apr_metadata_and_risk_matrix_model, APR_MR_FAULTS, gap=2500)


def _ab_invite_target_matrix_model(state, fault):
    has_uid, has_uname, printable, exact_visible, has_invis = state
    if not printable and fault != "allow-control":
        return "422-control"
    if (not exact_visible or has_invis) and fault != "allow-invisible":
        return "422-visible"
    if has_uid and has_uname and fault != "allow-both-targets":
        return "422-exclusive"
    return "ok"


AB_IT_FAULTS = ("allow-control", "allow-invisible", "allow-both-targets")
AB_IT_ITEMS = [
    (f"u{int(u)}-n{int(n)}-pr{int(pr)}-ex{int(ex)}-iv{int(iv)}", (u, n, pr, ex, iv))
    for u in (False, True)
    for n in (False, True)
    for pr in (False, True)
    for ex in (False, True)
    for iv in (False, True)
]

matrix(AGENT_BINDINGS_PY, "m135_ab_invitation_target_validation_matrix", (
    'if value is not None and any(not ch.isprintable() for ch in value):',
    'if value is not None and (not value or value != value.strip() or has_invisible_metadata_chars(value)):',
    "if self.target_agent_user_id is not None and self.target_agent_username is not None:",
), observable_rows(computed_rows(AB_IT_ITEMS, _ab_invite_target_matrix_model), _ab_invite_target_matrix_model, AB_IT_FAULTS),
    _ab_invite_target_matrix_model, AB_IT_FAULTS, gap=600)


# ==============================================================================
# Additional Wave 182B state-machine & boundary matrices (target >= 500 checks)
# ==============================================================================

# ActivityRoute POST validation wrapper + _database_errors + _current_agent
def _act_route_errors_model(state, fault):
    method, validation_err, db_err, user_type = state
    if method == "POST" and validation_err and fault != "echo-default-422":
        return (422, "Invalid activity metadata")
    if user_type != "agent" and method == "POST" and fault != "allow-human-agent-ingest":
        return (403, "Agent account required")
    if db_err and fault != "leak-sql-error":
        return (503, "Activity storage temporarily unavailable")
    return (200, "ok")


ACT_RE_FAULTS = ("echo-default-422", "allow-human-agent-ingest", "leak-sql-error")
ACT_RE_ITEMS = [
    (f"{m}-v{int(ve)}-d{int(de)}-{ut}", (m, ve, de, ut))
    for m in ("GET", "POST")
    for ve in (False, True)
    for de in (False, True)
    for ut in ("agent", "human")
]

matrix(ACTIVITY_ROUTES_PY, "m135_act_route_error_and_agent_gate_matrix", (
    'if "POST" not in self.methods:',
    '"msg": "Invalid activity metadata",',
    "except SQLAlchemyError:",
    'raise HTTPException(503, "Activity storage temporarily unavailable") from None',
    'if user.user_type != "agent":',
    'raise HTTPException(403, "Agent account required")',
), observable_rows(computed_rows(ACT_RE_ITEMS, _act_route_errors_model), _act_route_errors_model, ACT_RE_FAULTS),
    _act_route_errors_model, ACT_RE_FAULTS, gap=1500)


# Agent bindings: issue_invitation quota + revoke CAS matrix
def _ab_issue_revoke_model(state, fault):
    op, owner_human, owner_active, count, exists, unconsumed, unrevoked = state
    if not (owner_human and owner_active) and fault != "skip-owner-active":
        return 403
    if op == "issue":
        if count >= 10 and fault != "allow-11th-invite":
            return 429
        return 201
    if not exists:
        return 404
    if not (unconsumed and unrevoked) and fault != "allow-revoke-used":
        return 409
    return 200


AB_IR_FAULTS = ("skip-owner-active", "allow-11th-invite", "allow-revoke-used")
AB_IR_ITEMS = [
    (f"{op}-h{int(h)}-a{int(a)}-c{c}-e{int(e)}-u{int(u)}-r{int(r)}", (op, h, a, c, e, u, r))
    for op in ("issue", "revoke")
    for h in (False, True)
    for a in (False, True)
    for c in (9, 10)
    for e in (False, True)
    for u in (False, True)
    for r in (False, True)
    if (op == "issue" and e and u and r) or (op == "revoke" and c == 9)
]

matrix(AGENT_BINDINGS_PY, "m135_ab_issue_quota_and_revoke_cas_matrix", (
    "if count >= 10:",
    'raise HTTPException(429, "Too many invitations")',
    "AgentBindingInvite.consumed_at.is_(None), AgentBindingInvite.revoked_at.is_(None)",
    "if changed.rowcount != 1:",
    'raise HTTPException(409, "Invitation unavailable")',
), observable_rows(computed_rows(AB_IR_ITEMS, _ab_issue_revoke_model), _ab_issue_revoke_model, AB_IR_FAULTS),
    _ab_issue_revoke_model, AB_IR_FAULTS, gap=5500)


# Approval service: decide_batch dedupe, ascending (room_id, approval_id) lock order, rollback
def _aps_batch_order_matrix_model(state, fault):
    ids, room_pairs, missing_id, fail_idx = state
    room_map = dict(room_pairs)
    ordered = list(dict.fromkeys(ids)) if fault != "skip-dedupe" else list(ids)
    if missing_id:
        return ("ApprovalNotFound", 0)
    process = sorted(ordered, key=lambda aid: (room_map[aid], aid))
    if fault == "lock-input-order":
        process = ordered
    if fail_idx is not None:
        return ("rollback-all", 0)
    return ("commit", tuple(process), tuple(ordered))


APS_BO_FAULTS = ("skip-dedupe", "lock-input-order")
APS_BO_ITEMS = [
    ("two-rooms-rev", (("a2", "a1"), (("a1", "r2"), ("a2", "r1")), False, None)),
    ("two-rooms-swap", (("b1", "a1"), (("a1", "r2"), ("b1", "r1")), False, None)),
    ("same-room-rev", (("b", "a"), (("a", "r1"), ("b", "r1")), False, None)),
    ("dup-two-rooms", (("b", "a", "b"), (("a", "r2"), ("b", "r1")), False, None)),
    ("dup-same-room", (("x", "x", "a"), (("a", "r1"), ("x", "r1")), False, None)),
    ("three-unsorted", (("c", "a", "b"), (("a", "r2"), ("b", "r1"), ("c", "r1")), False, None)),
    ("four-with-dup", (("d", "b", "c", "b", "a"), (("a", "r3"), ("b", "r1"), ("c", "r2"), ("d", "r1")), False, None)),
]

matrix(APPROVAL_SERVICE_PY, "m135_aps_decide_batch_dedupe_and_lock_order", (
    "ordered_ids = list(dict.fromkeys(str(a) for a in approval_ids))",
    "process_ids = sorted(ordered_ids, key=lambda aid: (room_by_id[aid], aid))",
    "await db.commit()",
    "await db.rollback()",
), observable_rows(computed_rows(APS_BO_ITEMS, _aps_batch_order_matrix_model), _aps_batch_order_matrix_model, APS_BO_FAULTS),
    _aps_batch_order_matrix_model, APS_BO_FAULTS, gap=2000)


# Approval service: verify_and_consume_grant exhaustive single-use & recipient matrix
def _aps_grant_full_matrix_model(state, fault):
    found, consumed, expired, scope_match, agent_name_given, agent_match, hash_match, cas_won = state
    if not found:
        return "not-found"
    if consumed and fault != "allow-reuse":
        return "already-consumed"
    if expired and fault != "allow-expired":
        return "expired"
    if not scope_match and fault != "allow-wrong-scope":
        return "scope-mismatch"
    if agent_name_given and not agent_match and fault != "allow-wrong-agent":
        return "recipient-mismatch"
    if not hash_match and fault != "allow-tampered-hash":
        return "hash-mismatch"
    if not cas_won and fault != "ignore-cas":
        return "cas-conflict"
    return "consumed"


APS_GF_FAULTS = ("allow-reuse", "allow-expired", "allow-wrong-scope", "allow-wrong-agent", "allow-tampered-hash", "ignore-cas")
APS_GF_ITEMS = [
    (f"f{int(f)}-c{int(c)}-x{int(x)}-s{int(s)}-ag{int(ag)}-am{int(am)}-h{int(h)}-cw{int(cw)}",
     (f, c, x, s, ag, am, h, cw))
    for f in (True,)
    for c in (False, True)
    for x in (False, True)
    for s in (False, True)
    for ag in (False, True)
    for am in (False, True)
    for h in (False, True)
    for cw in (False, True)
    if (not ag and am) or ag
]

matrix(APPROVAL_SERVICE_PY, "m135_aps_grant_full_verification_matrix", (
    "if grant.consumed_at is not None:",
    "if now > expires_at:",
    "if grant.scope != scope:",
    "if agent_name and grant.granted_to_agent.lower() != agent_name.lower():",
    "if grant.params_hash != expected_hash:",
    "if claim.rowcount != 1:",
    'set_committed_value(grant, "consumed_at", now)',
), observable_rows(computed_rows(APS_GF_ITEMS, _aps_grant_full_matrix_model), _aps_grant_full_matrix_model, APS_GF_FAULTS),
    _aps_grant_full_matrix_model, APS_GF_FAULTS, gap=1200)


# Service seats: mark_group_added & set_seat_paused lifecycle matrices
def _ss_group_and_pause_model(state, fault):
    op, can_manage, removed, current_status, paused_at_set, target_paused = state
    if not can_manage and fault != "skip-manage-gate":
        return 403
    if removed and fault != "allow-removed-mutate":
        return 409
    if op == "mark_added":
        return "noop-added" if current_status == "added" else "cas-to-added"
    if target_paused and not paused_at_set:
        return "set-paused"
    if not target_paused and paused_at_set:
        return "clear-paused"
    return "noop"


SS_GP_FAULTS = ("skip-manage-gate", "allow-removed-mutate")
SS_GP_ITEMS = [
    (f"{op}-m{int(m)}-r{int(r)}-{st}-pa{int(pa)}-tp{int(tp)}", (op, m, r, st, pa, tp))
    for op in ("mark_added", "set_paused")
    for m in (False, True)
    for r in (False, True)
    for st in ("pending", "added")
    for pa in (False, True)
    for tp in (False, True)
    if (op == "mark_added" and not pa and not tp) or (op == "set_paused" and st == "pending")
]

matrix(SERVICE_SEATS_PY, "m135_ss_mark_added_and_set_paused_matrix", (
    "async def mark_group_added(db: AsyncSession, user: User, room_id: str, seat_id: str) -> None:",
    "if not await _can_manage_seat(db, seat, user):",
    "if seat.removed_at is not None:",
    'if seat.group_status == "added":',
    "async def set_seat_paused(db: AsyncSession, user: User, room_id: str, seat_id: str, paused: bool) -> None:",
    "seat = await _room_seat_or_404(db, room_id, seat_id)",
    "if paused and seat.paused_at is None:",
    "elif not paused and seat.paused_at is not None:",
), observable_rows(computed_rows(SS_GP_ITEMS, _ss_group_and_pause_model), _ss_group_and_pause_model, SS_GP_FAULTS),
    _ss_group_and_pause_model, SS_GP_FAULTS, gap=1200)


# Service seats: _can_manage_seat role x live_actor_room x owner match matrix
def _ss_can_manage_matrix_model(state, fault):
    role, live_actor_room, is_seat_owner = state
    if role is None:
        return False
    if not live_actor_room and fault != "skip-live-check":
        return False
    if role == "owner":
        return True
    if role == "member" and is_seat_owner:
        return True
    if fault == "allow-member-other" and role == "member":
        return True
    return False


SS_CM_FAULTS = ("skip-live-check", "allow-member-other")
SS_CM_ITEMS = [
    (f"r{ri}-l{int(la)}-o{int(ow)}", (role, la, ow))
    for ri, role in enumerate((None, "viewer", "member", "owner"))
    for la in (False, True)
    for ow in (False, True)
]

matrix(SERVICE_SEATS_PY, "m135_ss_can_manage_seat_matrix", (
    "async def _can_manage_seat(db: AsyncSession, seat: AgentSeat, user: User) -> bool:",
    "if perm is not None and not await _live_actor_room(db, seat.room_id, user.id):",
    'if perm is not None and perm.role == "owner":',
    'return perm is not None and perm.role == "member" and (await _seat_owner_user_id(db, seat)) == user.id',
), observable_rows(computed_rows(SS_CM_ITEMS, _ss_can_manage_matrix_model), _ss_can_manage_matrix_model, SS_CM_FAULTS),
    _ss_can_manage_matrix_model, SS_CM_FAULTS, gap=360)


# Room bootstrap: full (id_kind x exact_match x name_matches x is_active x role) matrix
def _rb_full_guard_and_access_model(state, fault):
    id_kind, exact_id, name_matches, active, role, pending = state
    if id_kind != "valid" and fault != "skip-id-guard":
        return 404
    resolved = exact_id or name_matches == 1
    if not resolved and name_matches >= 2 and fault == "allow-ambiguous":
        resolved = True
    if not resolved or not active:
        return 404
    if role is None:
        return "403-pending" if pending else "403-no-access"
    if role not in ("owner", "member", "viewer"):
        return "403-no-access"
    return (200, role)


RB_FG_FAULTS = ("skip-id-guard", "allow-ambiguous")
RB_FG_ITEMS = [
    (f"{ik}-ex{int(ex)}-nm{nm}-ac{int(ac)}-r{ri}-pd{int(pd)}", (ik, ex, nm, ac, role, pd))
    for ik in ("empty", "nul", "surr-high", "surr-low", "valid")
    for ex, nm in ((True, 0), (False, 1), (False, 2))
    for ac in (True,)
    for ri, role in enumerate((None, "owner"))
    for pd in (False, True)
    if (role is None or not pd) and (ik != "valid" or (not ex and nm == 2))
]

matrix(ROOM_BOOTSTRAP_PY, "m135_rb_unstorable_id_and_ambiguity_matrix", (
    'if not room_id or "\\0" in room_id or any(0xD800 <= ord(ch) <= 0xDFFF for ch in room_id):',
    'raise HTTPException(status_code=404, detail="房间不存在或已关闭")',
    "if room_rows and room_rows[0][0].id == room_id:",
    "elif len(room_rows) == 1:",
    "if room is None or not room.is_active:",
    "if permission is None:",
), observable_rows(computed_rows(RB_FG_ITEMS, _rb_full_guard_and_access_model), _rb_full_guard_and_access_model, RB_FG_FAULTS),
    _rb_full_guard_and_access_model, RB_FG_FAULTS, gap=1200)


# Service seats: refresh_agent_seat_token & refresh_agent_token double-check under room lock
def _ss_refresh_double_check_model(state, fault):
    endpoint, owner_ok, removed_pre, paused_pre, removed_post, paused_post, membership_ok = state
    if not owner_ok:
        return 404
    if (removed_pre or paused_pre) and fault != "skip-pre-check":
        return 409
    if (removed_post or paused_post) and fault != "skip-locked-recheck":
        return 409
    if not membership_ok and fault != "skip-membership-check":
        return 403
    return (200, endpoint)


SS_RD_FAULTS = ("skip-pre-check", "skip-locked-recheck", "skip-membership-check")
SS_RD_ITEMS = [
    (f"{ep}-rp{int(rp)}-pp{int(pp)}-rq{int(rq)}-pq{int(pq)}-m{int(m)}", (ep, True, rp, pp, rq, pq, m))
    for ep in ("cloud_refresh", "helper_refresh")
    for rp, pp, rq, pq, m in (
        (True, False, False, False, True),
        (False, True, False, False, True),
        (False, False, True, False, True),
        (False, False, False, True, True),
        (False, False, False, False, False),
        (False, False, False, False, True),
        (True, True, False, False, True),
        (False, False, True, True, True),
        (False, False, True, False, False),
        (False, False, False, True, False),
    )
]

matrix(SERVICE_SEATS_PY, "m135_ss_refresh_token_double_lock_matrix", (
    "async def refresh_agent_seat_token(db: AsyncSession, user: User, seat_id: str) -> str:",
    "await _lock_room_for_seat_lifecycle(db, seat.room_id)",
    "seat = await _fresh_seat_under_room_lock(db, seat_id)",
    "await _require_seat_agent_membership(db, seat)",
    "await _require_seat_sponsor_authority_under_room_lock(db, seat)",
    "async def refresh_agent_token(db: AsyncSession, helper: HelperDevice, seat_id: str) -> str:",
    "await _check_owner_member_role_under_room_lock(db, seat.room_id, locked_helper.owner_user_id)",
), observable_rows(computed_rows(SS_RD_ITEMS, _ss_refresh_double_check_model), _ss_refresh_double_check_model, SS_RD_FAULTS),
    _ss_refresh_double_check_model, SS_RD_FAULTS, gap=9000)


# Agent service: register_agent metadata cleanliness cross matrix
def _ags_metadata_exact_model(state, fault):
    is_str, trimmed, visible, clean, no_invis = state
    ok = is_str and (trimmed if fault != "allow-padded" else True) and visible and clean and (no_invis if fault != "allow-invis" else True)
    return ok


AGS_ME_FAULTS = ("allow-padded", "allow-invis")
AGS_ME_ITEMS = [
    (f"s{int(s)}-t{int(t)}-v{int(v)}-c{int(c)}-i{int(i)}", (s, t, v, c, i))
    for s in (True,)
    for t in (False, True)
    for v in (False, True)
    for c in (False, True)
    for i in (False, True)
]

matrix(AGENT_SERVICE_PY, "m135_ags_metadata_text_exact_matrix", (
    "def _metadata_text_is_exact(value: object) -> bool:",
    "isinstance(value, str)",
    "and value == value.strip()",
    "and has_visible_text(value)",
    "and metadata_text_is_clean(value)",
    "and not has_invisible_metadata_chars(value)",
), observable_rows(computed_rows(AGS_ME_ITEMS, _ags_metadata_exact_model), _ags_metadata_exact_model, AGS_ME_FAULTS),
    _ags_metadata_exact_model, AGS_ME_FAULTS, gap=120)


def run_checks(*, mutate: bool = False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
