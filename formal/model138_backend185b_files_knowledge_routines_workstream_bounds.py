"""Bounded Wave 185B backend security, storable-ID, upload, routine, and lock contracts (model138).

Anchors only already-merged production files from Wave 185B (c3dfccf) on main (91058de),
zero overlap with any open frontend/helper PR (#581/#582/#585/#586/#587/#588/#591):

- backend/app/activity/workstream_routes.py
- backend/app/api/rooms.py
- backend/app/api/search.py
- backend/app/files/multipart.py
- backend/app/files/routes.py
- backend/app/files/storage.py
- backend/app/helper/service_pairing.py
- backend/app/helper/service_revocation.py
- backend/app/helper/service_work_states.py
- backend/app/knowledge/service.py
- backend/app/permissions/service.py
- backend/app/routines/engine.py
- backend/app/routines/routes.py
- backend/app/routines/schemas.py

All family IDs use the unique prefix ``m138_`` to avoid collisions.
"""

from collections import defaultdict
from itertools import product
import re

from model126_backend178b_delivery_routine_share_bounds import register_matrix

MODEL = "wave201a-backend185b-files-knowledge-routines-workstream-bounds"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []

WORKSTREAM_ROUTES_PY = "backend/app/activity/workstream_routes.py"
ROOMS_PY = "backend/app/api/rooms.py"
SEARCH_PY = "backend/app/api/search.py"
MULTIPART_PY = "backend/app/files/multipart.py"
FILES_ROUTES_PY = "backend/app/files/routes.py"
FILES_STORAGE_PY = "backend/app/files/storage.py"
SERVICE_PAIRING_PY = "backend/app/helper/service_pairing.py"
SERVICE_REVOCATION_PY = "backend/app/helper/service_revocation.py"
SERVICE_WORK_STATES_PY = "backend/app/helper/service_work_states.py"
KNOWLEDGE_SERVICE_PY = "backend/app/knowledge/service.py"
PERMISSIONS_SERVICE_PY = "backend/app/permissions/service.py"
ROUTINES_ENGINE_PY = "backend/app/routines/engine.py"
ROUTINES_ROUTES_PY = "backend/app/routines/routes.py"
ROUTINES_SCHEMAS_PY = "backend/app/routines/schemas.py"


def matrix(path, family, fragments, rows, evaluate, faults, *, gap=1500):
    register_matrix(CHECKS, SOURCE_ANCHORS, path, family, fragments, rows, evaluate, faults, gap=gap)


def observable_rows(rows, evaluate, faults):
    for name, state, expected in rows:
        if any(evaluate(state, fault) != expected for fault in faults):
            yield name, state, expected


def computed_rows(items, evaluate):
    for name, state in items:
        yield name, state, evaluate(state, None)


_ID_STATES = (
    ("valid", "room-abc"),
    ("empty", ""),
    ("nul", "room\0id"),
    ("high_sur", "room\ud800id"),
    ("low_sur", "room\udfffid"),
    ("non_str", 42),
    ("none", None),
)


def _storable_id(val):
    return (
        isinstance(val, str)
        and bool(val)
        and "\0" not in val
        and not any(0xD800 <= ord(ch) <= 0xDFFF for ch in val)
    )


# ==============================================================================
# 1. backend/app/activity/workstream_routes.py
# ==============================================================================

def _ws_seat_state_guard_model(state, fault):
    removed, paused = state
    if removed and fault != "skip-removed-check":
        return "409_removed"
    if paused and fault != "skip-paused-check":
        return "409_paused"
    return "lock_and_set"


WS_SG_FAULTS = ("skip-removed-check", "skip-paused-check")
WS_SG_ITEMS = [
    (f"rem{int(r)}-pau{int(p)}", (r, p))
    for r, p in product((False, True), repeat=2)
]

matrix(WORKSTREAM_ROUTES_PY, "m138_ws_seat_state_pre_lock_guard", (
    'raise HTTPException(409, "Seat removed")',
    "if seat.paused_at is not None:",
    'raise HTTPException(409, "Seat paused")',
    "await _require_agent_and_sponsor_authority_under_room_lock(db, seat)",
    "await work_state_store.set_seat_work_state(room_id, seat_id, state)",
), observable_rows(computed_rows(WS_SG_ITEMS, _ws_seat_state_guard_model), _ws_seat_state_guard_model, WS_SG_FAULTS),
    _ws_seat_state_guard_model, WS_SG_FAULTS, gap=600)


def _ws_authority_model(state, fault):
    row_present, agent_role, sponsor_type, sponsor_active, sponsor_role = state
    if not row_present:
        if fault == "ignore-missing-row":
            return "allowed"
        return "fallback_locked_checks"
    if agent_role not in ("owner", "member") and fault != "allow-viewer-agent":
        return "403_role"
    if (sponsor_type != "human" or not sponsor_active) and fault != "allow-bad-sponsor":
        return "403_sponsor_unavailable"
    if sponsor_role not in ("owner", "member") and fault != "allow-viewer-sponsor":
        return "403_sponsor_role"
    return "allowed"


WS_AUTH_FAULTS = (
    "ignore-missing-row",
    "allow-viewer-agent",
    "allow-bad-sponsor",
    "allow-viewer-sponsor",
)
WS_AUTH_ITEMS = [
    (f"p{int(p)}-ar_{ar}-st_{st}-sa{int(sa)}-sr_{sr}", (p, ar, st, sa, sr))
    for p, ar, st, sa, sr in product(
        (False, True),
        ("owner", "member", "viewer"),
        ("human", "agent"),
        (False, True),
        ("owner", "member", "viewer"),
    )
    if p or (ar == "owner" and st == "human" and sa and sr == "owner")
]

matrix(WORKSTREAM_ROUTES_PY, "m138_ws_authority_joined_check", (
    "async def _require_agent_and_sponsor_authority_under_room_lock(",
    'if agent_role not in ("owner", "member"):',
    'raise HTTPException(403, "Requires owner or member role")',
    'if sponsor_type != "human" or not sponsor_active:',
    'raise HTTPException(403, "Seat owner unavailable")',
    'if sponsor_role not in ("owner", "member"):',
), observable_rows(computed_rows(WS_AUTH_ITEMS, _ws_authority_model), _ws_authority_model, WS_AUTH_FAULTS),
    _ws_authority_model, WS_AUTH_FAULTS, gap=2500)


def _ws_lock_and_join_model(state, fault):
    dialect, has_helper, populate_existing = state
    uses_for_update = dialect == "postgresql"
    if fault == "drop-pg-for-update":
        uses_for_update = False
    if fault == "drop-populate-existing":
        populate_existing = False
    join_kind = "helper_owner" if has_helper else "agent_owner"
    if fault == "wrong-sponsor-join":
        join_kind = "agent_owner" if has_helper else "helper_owner"
    return (uses_for_update, join_kind, populate_existing)


WS_LJ_FAULTS = ("drop-pg-for-update", "drop-populate-existing", "wrong-sponsor-join")
WS_LJ_ITEMS = [
    (f"d_{d}-h{int(h)}-pe{int(pe)}", (d, h, pe))
    for d in ("postgresql", "sqlite")
    for h in (False, True)
    for pe in (True,)
]

matrix(WORKSTREAM_ROUTES_PY, "m138_ws_authority_pg_for_update_lock", (
    "if seat.helper_id is not None:",
    "stmt = stmt.join(HelperDevice, HelperDevice.id == AgentSeat.helper_id).join(",
    "sponsor, sponsor.id == HelperDevice.owner_user_id",
    "sponsor, sponsor.id == agent_user.owner_user_id",
    ".execution_options(populate_existing=True)",
    'if db.get_bind().dialect.name == "postgresql":',
    "stmt = stmt.with_for_update(of=(agent_perm, sponsor_perm))",
), observable_rows(computed_rows(WS_LJ_ITEMS, _ws_lock_and_join_model), _ws_lock_and_join_model, WS_LJ_FAULTS),
    _ws_lock_and_join_model, WS_LJ_FAULTS, gap=1400)


def _ws_fallback_order_model(state, fault):
    agent_ok, sponsor_ok = state
    if not agent_ok and fault != "skip-agent-fallback":
        return "403_agent_membership"
    if not sponsor_ok and fault != "skip-sponsor-fallback":
        return "403_sponsor_authority"
    if fault == "allow-on-empty-join":
        return "allowed"
    return "403_requires_role"


WS_FB_FAULTS = ("skip-agent-fallback", "skip-sponsor-fallback", "allow-on-empty-join")
WS_FB_ITEMS = [
    (f"ao{int(ao)}-so{int(so)}", (ao, so))
    for ao, so in product((False, True), repeat=2)
]

matrix(WORKSTREAM_ROUTES_PY, "m138_ws_authority_fallback_classification", (
    "if row is None:",
    "await service._require_seat_agent_membership(db, seat)",
    "await service._require_seat_sponsor_authority_under_room_lock(db, seat)",
    'raise HTTPException(403, "Requires owner or member role")',
), observable_rows(computed_rows(WS_FB_ITEMS, _ws_fallback_order_model), _ws_fallback_order_model, WS_FB_FAULTS),
    _ws_fallback_order_model, WS_FB_FAULTS, gap=500)


def _ws_select_budget_model(state, fault):
    joined_active_room, lock_mode = state
    if fault == "extra-select":
        return 7
    if joined_active_room and lock_mode == "single_for_update_of":
        return 5
    return 7


WS_SB_FAULTS = ("extra-select",)
WS_SB_ITEMS = [
    ("joined-pg-for-update-of", (True, "single_for_update_of")),
    ("joined-sqlite-single", (True, "single_for_update_of")),
]

matrix(WORKSTREAM_ROUTES_PY, "m138_ws_authority_single_select_slimming", (
    "select(agent_perm.role, sponsor.user_type, sponsor.is_active, sponsor_perm.role)",
    ".join(Room, and_(Room.id == AgentSeat.room_id, Room.is_active.is_(True)))",
    "stmt = stmt.with_for_update(of=(agent_perm, sponsor_perm))",
), observable_rows(computed_rows(WS_SB_ITEMS, _ws_select_budget_model), _ws_select_budget_model, WS_SB_FAULTS),
    _ws_select_budget_model, WS_SB_FAULTS, gap=1800)


# ==============================================================================
# 2. backend/app/api/rooms.py
# ==============================================================================

def _rooms_get_gate_model(state, fault):
    room_id, exists = state
    if not _storable_id(room_id) and fault != "skip-storable-check":
        return "403_no_access"
    return "200_room" if exists else "403_no_access"


ROOMS_GG_FAULTS = ("skip-storable-check",)
ROOMS_GG_ITEMS = [
    (f"id_{nm}-ex{int(ex)}", (val, ex))
    for nm, val in _ID_STATES
    for ex in (False, True)
]

matrix(ROOMS_PY, "m138_rooms_get_storable_id_gate", (
    "async def get_room(",
    "if not _is_storable_id(room_id):",
    'raise HTTPException(status_code=403, detail="你还没有这个房间的访问权限")',
), observable_rows(computed_rows(ROOMS_GG_ITEMS, _rooms_get_gate_model), _rooms_get_gate_model, ROOMS_GG_FAULTS),
    _rooms_get_gate_model, ROOMS_GG_FAULTS, gap=500)


def _rooms_deactivate_gate_model(state, fault):
    room_id, is_owner = state
    if not _storable_id(room_id) and fault != "skip-storable-check":
        return "403_owner_only_early"
    return "200_deactivated" if is_owner else "403_owner_only"


ROOMS_DG_FAULTS = ("skip-storable-check",)
ROOMS_DG_ITEMS = [
    (f"id_{nm}-ow{int(ow)}", (val, ow))
    for nm, val in _ID_STATES
    for ow in (False, True)
]

matrix(ROOMS_PY, "m138_rooms_deactivate_storable_id_gate", (
    "async def deactivate_room(",
    'if not _is_storable_id(room_id): raise HTTPException(403, "只有房主可以执行此操作")',
    "room = await db.get(Room, room_id, populate_existing=True, with_for_update=True)",
), observable_rows(computed_rows(ROOMS_DG_ITEMS, _rooms_deactivate_gate_model), _rooms_deactivate_gate_model, ROOMS_DG_FAULTS),
    _rooms_deactivate_gate_model, ROOMS_DG_FAULTS, gap=500)


def _rooms_share_get_gate_model(state, fault):
    token, valid_row = state
    if not _storable_id(token) and fault != "skip-token-check":
        return "404_share_missing_early"
    return "200_shared" if valid_row else "404_share_missing"


ROOMS_SG_FAULTS = ("skip-token-check",)
ROOMS_SG_ITEMS = [
    (f"tok_{nm}-v{int(v)}", (val, v))
    for nm, val in _ID_STATES
    for v in (False, True)
]

matrix(ROOMS_PY, "m138_rooms_share_get_storable_token_gate", (
    "async def get_shared_room_messages(",
    "if not _is_storable_id(token):",
    'raise HTTPException(status_code=404, detail="分享链接不存在或已过期")',
), observable_rows(computed_rows(ROOMS_SG_ITEMS, _rooms_share_get_gate_model), _rooms_share_get_gate_model, ROOMS_SG_FAULTS),
    _rooms_share_get_gate_model, ROOMS_SG_FAULTS, gap=600)


def _rooms_share_revoke_gate_model(state, fault):
    is_owner, token, exists = state
    if not is_owner and fault != "skip-owner-lock":
        return "403_not_owner"
    if not _storable_id(token) and fault != "skip-token-check":
        return "404_early"
    return "200_revoked" if exists else "404_missing"


ROOMS_SR_FAULTS = ("skip-owner-lock", "skip-token-check")
ROOMS_SR_ITEMS = [
    (f"ow{int(ow)}-tok_{nm}-ex{int(ex)}", (ow, val, ex))
    for ow in (False, True)
    for nm, val in _ID_STATES
    for ex in (False, True)
]

matrix(ROOMS_PY, "m138_rooms_share_revoke_storable_token_gate", (
    "async def revoke_share_token(",
    'await _require_role_for_update(db, room_id, current_user, min_role="owner")',
    "if not _is_storable_id(token):",
    'raise HTTPException(status_code=404, detail="分享链接不存在")',
), observable_rows(computed_rows(ROOMS_SR_ITEMS, _rooms_share_revoke_gate_model), _rooms_share_revoke_gate_model, ROOMS_SR_FAULTS),
    _rooms_share_revoke_gate_model, ROOMS_SR_FAULTS, gap=600)


# ==============================================================================
# 3. backend/app/api/search.py
# ==============================================================================

def _search_storable_gate_model(state, fault):
    direct_room, room_id = state
    if direct_room:
        return "use_direct_room"
    if not _storable_id(room_id) and fault != "query-unstorable-id":
        return "deny_no_resolve"
    return "resolve_room"


SEARCH_SG_FAULTS = ("query-unstorable-id",)
SEARCH_SG_ITEMS = [
    (f"dr{int(dr)}-id_{nm}", (dr, val))
    for dr in (False, True)
    for nm, val in _ID_STATES
]

matrix(SEARCH_PY, "m138_search_messages_storable_id_gate", (
    "room, permission = await get_room_access(room_id, current_user, db)",
    "if room is None:",
    "if not _is_storable_id(room_id): ensure_room_role(None, None)",
    "room = await chat_service.resolve_room(db, room_id)",
), observable_rows(computed_rows(SEARCH_SG_ITEMS, _search_storable_gate_model), _search_storable_gate_model, SEARCH_SG_FAULTS),
    _search_storable_gate_model, SEARCH_SG_FAULTS, gap=500)


# ==============================================================================
# 4. backend/app/files/multipart.py
# ==============================================================================

def _mp_declared_len_model(state, fault):
    raw_len, max_scan = state
    if raw_len == "non_int":
        return "400_invalid"
    if raw_len > max_scan:
        return "413_too_large"
    if raw_len < 0 and fault != "allow-negative-length":
        return "400_invalid"
    return "ok"


MP_DL_FAULTS = ("allow-negative-length",)
MP_DL_ITEMS = [
    (f"len_{lbl}", (val, 1000))
    for lbl, val in (
        ("neg1", -1),
        ("neg100", -100),
        ("neg_big", -999999),
        ("zero", 0),
        ("ok", 512),
        ("over", 1001),
    )
]

matrix(MULTIPART_PY, "m138_multipart_declared_length_non_negative", (
    "if declared_length > self._max_scan_bytes:",
    'raise HTTPException(status_code=413, detail="File too large (max 50MB)")',
    "if declared_length < 0:",
    'raise HTTPException(status_code=400, detail="Invalid content length")',
), observable_rows(computed_rows(MP_DL_ITEMS, _mp_declared_len_model), _mp_declared_len_model, MP_DL_FAULTS),
    _mp_declared_len_model, MP_DL_FAULTS, gap=400)


def _mp_header_cap_model(state, fault):
    buf_len, chunk_len = state
    cap = 16 * 1024
    if buf_len + chunk_len > cap and fault != "unbounded-header-buf":
        return "400_header_too_large"
    return "appended"


MP_HC_FAULTS = ("unbounded-header-buf",)
MP_HC_ITEMS = [
    (f"b{b}-c{c}", (b, c))
    for b in (0, 8192, 16384, 16385)
    for c in (1, 1024, 8193, 20000)
]

matrix(MULTIPART_PY, "m138_multipart_header_buffer_cap_16k", (
    "_MAX_HEADER_BYTES = 16 * 1024",
    "def _append_header(buf: bytearray, chunk: bytes) -> None:",
    "if len(buf) + len(chunk) > _MAX_HEADER_BYTES:",
    'raise HTTPException(status_code=400, detail="Multipart header too large")',
    "buf += chunk",
), observable_rows(computed_rows(MP_HC_ITEMS, _mp_header_cap_model), _mp_header_cap_model, MP_HC_FAULTS),
    _mp_header_cap_model, MP_HC_FAULTS, gap=6500)


def _mp_parts_and_meta_cap_model(state, fault):
    parts, non_file_bytes = state
    if parts > 8 and fault != "allow-excess-parts":
        return "400_too_many_parts"
    if non_file_bytes > 65536 and fault != "allow-excess-meta":
        return "413_meta_too_large"
    return "ok"


MP_PM_FAULTS = ("allow-excess-parts", "allow-excess-meta")
MP_PM_ITEMS = [
    (f"p{p}-m{m}", (p, m))
    for p in (1, 8, 9, 16)
    for m in (0, 65536, 65537, 131072)
]

matrix(MULTIPART_PY, "m138_multipart_parts_and_metadata_bounds", (
    "_MAX_MULTIPART_PARTS = 8",
    "_MAX_NON_FILE_BYTES = 64 * 1024",
    "if self._part_count > _MAX_MULTIPART_PARTS:",
    "if self._non_file_bytes > _MAX_NON_FILE_BYTES:",
), observable_rows(computed_rows(MP_PM_ITEMS, _mp_parts_and_meta_cap_model), _mp_parts_and_meta_cap_model, MP_PM_FAULTS),
    _mp_parts_and_meta_cap_model, MP_PM_FAULTS, gap=6000)


# ==============================================================================
# 5. backend/app/files/routes.py
# ==============================================================================

def _files_safe_target_model(state, fault):
    is_symlink, same_parent = state
    if is_symlink and fault != "allow-symlink-dir":
        return "400_traversal"
    if not same_parent and fault != "allow-parent-escape":
        return "400_traversal"
    return "safe"


FILES_ST_FAULTS = ("allow-symlink-dir", "allow-parent-escape")
FILES_ST_ITEMS = [
    (f"sym{int(s)}-par{int(p)}", (s, p))
    for s, p in product((False, True), repeat=2)
]

matrix(FILES_ROUTES_PY, "m138_files_safe_upload_target", (
    "def _ensure_safe_upload_target(room_upload_dir: Path, resolved: str) -> None:",
    "if room_upload_dir.is_symlink() or Path(resolved).parent != room_upload_dir.resolve():",
    'raise HTTPException(status_code=400, detail="Path traversal detected")',
    "_ensure_safe_upload_target(room_upload_dir, resolved)",
), observable_rows(computed_rows(FILES_ST_ITEMS, _files_safe_target_model), _files_safe_target_model, FILES_ST_FAULTS),
    _files_safe_target_model, FILES_ST_FAULTS, gap=6000)


def _files_list_gate_model(state, fault):
    room_id, has_rows, role_ok = state
    if not _storable_id(room_id) and fault != "skip-storable-id":
        return "deny_no_select"
    if not has_rows:
        if fault == "second-select-on-empty":
            return "second_select"
        return "deny_no_second_select"
    return "ok" if role_ok else "deny_role"


FILES_LG_FAULTS = ("skip-storable-id", "second-select-on-empty")
FILES_LG_ITEMS = [
    (f"id_{nm}-hr{int(hr)}-ro{int(ro)}", (val, hr, ro))
    for nm, val in _ID_STATES
    for hr in (False, True)
    for ro in (False, True)
]

matrix(FILES_ROUTES_PY, "m138_files_list_storable_and_fail_closed", (
    "if not _is_storable_id(room_id):",
    "_ensure_hub_room_access(None, None)",
    "rows = (await db.execute(stmt)).all()",
    "_ensure_hub_room_access(room, permission)",
    "# Missing room has no joined row at all; fail closed without a second SELECT.",
), observable_rows(computed_rows(FILES_LG_ITEMS, _files_list_gate_model), _files_list_gate_model, FILES_LG_FAULTS),
    _files_list_gate_model, FILES_LG_FAULTS, gap=1000)


def _files_download_gate_model(state, fault):
    room_id, file_id, room_access_ok, file_found = state
    if not _storable_id(room_id) and fault != "skip-room-id-guard":
        return "deny_room_early"
    if not _storable_id(file_id) and fault != "skip-file-id-guard":
        return "check_room_then_404" if room_access_ok else "deny_room"
    if not room_access_ok:
        return "deny_room"
    return "200_file" if file_found else "404_file"


FILES_DG_FAULTS = ("skip-room-id-guard", "skip-file-id-guard")
FILES_DG_ITEMS = [
    (f"r_{rn}-f_{fn}-ra{int(ra)}", (rv, fv, ra, True))
    for rn, rv in (("valid", "r1"), ("empty", ""), ("nul", "r\0"), ("sur", "r\ud800"))
    for fn, fv in (("valid", "f1"), ("empty", ""), ("nul", "f\0"), ("sur", "f\udfff"))
    for ra in (False, True)
]

matrix(FILES_ROUTES_PY, "m138_files_download_storable_order", (
    "async def download_file(",
    "if not _is_storable_id(room_id):",
    "_ensure_hub_room_access(None, None)",
    "if not _is_storable_id(file_id):",
    "await _require_hub_room_access(db, room_id, current_user)",
    'raise HTTPException(status_code=404, detail="File not found")',
), observable_rows(computed_rows(FILES_DG_ITEMS, _files_download_gate_model), _files_download_gate_model, FILES_DG_FAULTS),
    _files_download_gate_model, FILES_DG_FAULTS, gap=900)


# ==============================================================================
# 6. backend/app/files/storage.py
# ==============================================================================

def _storage_temp_suffix_model(state, fault):
    suffix = state
    if not suffix and fault != "allow-empty":
        return False
    if suffix in (".", "..") and fault != "allow-dot":
        return False
    if "/" in suffix and fault != "allow-slash":
        return False
    if "\\" in suffix and fault != "allow-backslash":
        return False
    if "\0" in suffix and fault != "allow-nul":
        return False
    if any(0xD800 <= ord(ch) <= 0xDFFF for ch in suffix) and fault != "allow-surrogate":
        return False
    return True


ST_TS_FAULTS = (
    "allow-empty",
    "allow-dot",
    "allow-slash",
    "allow-backslash",
    "allow-nul",
    "allow-surrogate",
)
ST_TS_ITEMS = [
    ("empty", ""),
    ("dot", "."),
    ("dotdot", ".."),
    ("slash", "a/b.txt"),
    ("leading_slash", "/etc/passwd"),
    ("backslash", "a\\b.txt"),
    ("nul", "a\0b.txt"),
    ("high_sur", "a\ud800.txt"),
    ("low_sur", "a\udfff.txt"),
    ("sur_only", "\udc00"),
    ("dotdot_slash", "../secret"),
]

matrix(FILES_STORAGE_PY, "m138_files_temp_suffix_safety", (
    "if not _is_safe_temp_suffix(suffix): return None",
    "def _is_safe_temp_suffix(suffix: str) -> bool:",
    'and suffix not in (".", "..")',
    'and "/" not in suffix',
    'and "\\\\" not in suffix',
    'and "\\0" not in suffix',
    "and not any(0xD800 <= ord(ch) <= 0xDFFF for ch in suffix)",
), observable_rows(computed_rows(ST_TS_ITEMS, _storage_temp_suffix_model), _storage_temp_suffix_model, ST_TS_FAULTS),
    _storage_temp_suffix_model, ST_TS_FAULTS, gap=700)


# ==============================================================================
# 7. backend/app/helper/service_pairing.py
# ==============================================================================

def _pairing_local_session_model(state, fault):
    helper_id, helper_ok, seat_id, seat_ok = state
    if not _storable_id(helper_id) and fault != "skip-helper-id-guard":
        return "404_helper_early"
    if not helper_ok:
        return "404_helper"
    if not _storable_id(seat_id) and fault != "skip-seat-id-guard":
        return "404_seat_early"
    if not seat_ok:
        return "404_seat"
    return "session_issued"


PAIR_LS_FAULTS = ("skip-helper-id-guard", "skip-seat-id-guard")
PAIR_LS_ITEMS = [
    (f"h_{hn}-ho{int(ho)}-s_{sn}-so{int(so)}", (hv, ho, sv, so))
    for hn, hv in (("valid", "h1"), ("empty", ""), ("nul", "h\0"), ("sur", "h\ud800"))
    for ho in (True,)
    for sn, sv in (("valid", "s1"), ("empty", ""), ("nul", "s\0"), ("sur", "s\udfff"))
    for so in (True,)
]

matrix(SERVICE_PAIRING_PY, "m138_helper_local_session_storable_ids", (
    "async def issue_local_helper_session(",
    "if not _is_storable_id(helper_id):",
    'raise HTTPException(404, "Helper not found")',
    "if not _is_storable_id(req.seat_id):",
    'raise HTTPException(404, "Seat not found")',
), observable_rows(computed_rows(PAIR_LS_ITEMS, _pairing_local_session_model), _pairing_local_session_model, PAIR_LS_FAULTS),
    _pairing_local_session_model, PAIR_LS_FAULTS, gap=700)


def _pairing_join_ticket_model(state, fault):
    helper_id, helper_found, helper_revoked, room_id, role_ok = state
    if not _storable_id(helper_id) and fault != "skip-helper-id-guard":
        return "404_helper_early"
    if not helper_found:
        return "404_helper"
    if helper_revoked:
        return "409_revoked"
    if not _storable_id(room_id) and fault != "skip-room-id-guard":
        return "403_role_early"
    return "ticket_issued" if role_ok else "403_role"


PAIR_JT_FAULTS = ("skip-helper-id-guard", "skip-room-id-guard")
PAIR_JT_ITEMS = [
    (f"h_{hn}-r_{rn}-ro{int(ro)}", (hv, True, False, rv, ro))
    for hn, hv in (("valid", "h1"), ("empty", ""), ("nul", "h\0"), ("sur", "h\ud800"))
    for rn, rv in (("valid", "r1"), ("empty", ""), ("nul", "r\0"), ("sur", "r\udfff"))
    for ro in (False, True)
]

matrix(SERVICE_PAIRING_PY, "m138_helper_join_ticket_storable_ids", (
    "async def issue_join_ticket(",
    "if not _is_storable_id(helper_id):",
    'raise HTTPException(404, "Helper not found")',
    "if helper.revoked_at is not None:",
    "if not _is_storable_id(req.room_id):",
    'raise HTTPException(403, "Requires owner or member role")',
), observable_rows(computed_rows(PAIR_JT_ITEMS, _pairing_join_ticket_model), _pairing_join_ticket_model, PAIR_JT_FAULTS),
    _pairing_join_ticket_model, PAIR_JT_FAULTS, gap=700)


# ==============================================================================
# 8. backend/app/helper/service_revocation.py
# ==============================================================================

def _rev_single_key_model(state, fault):
    fn, key = state
    if not _storable_id(key) and fault != "skip-key-guard":
        return 1 if fn == "next_gen" else None
    return "query"


REV_SK_FAULTS = ("skip-key-guard",)
REV_SK_ITEMS = [
    (f"{fn}_{nm}", (fn, val))
    for fn in ("active", "next_gen")
    for nm, val in _ID_STATES
]

matrix(SERVICE_REVOCATION_PY, "m138_helper_revocation_single_key_guard", (
    "async def _active_revocation(db: AsyncSession, target_key: str)",
    "if not _is_storable_id(target_key):",
    "return None",
    "async def next_revocation_generation(db: AsyncSession, target_key: str) -> int:",
    "return 1",
), observable_rows(computed_rows(REV_SK_ITEMS, _rev_single_key_model), _rev_single_key_model, REV_SK_FAULTS),
    _rev_single_key_model, REV_SK_FAULTS, gap=2000)


def _rev_pair_key_model(state, fault):
    fn, room_id, user_id = state
    ok = _storable_id(room_id) and _storable_id(user_id)
    if not ok and fault != "skip-pair-guard":
        return False if fn == "exists" else None
    return "query"


REV_PK_FAULTS = ("skip-pair-guard",)
REV_PK_ITEMS = [
    (f"{fn}-r_{rn}-u_{un}", (fn, rv, uv))
    for fn in ("active_room_user", "exists", "latest")
    for rn, rv in (("valid", "r1"), ("empty", ""), ("nul", "r\0"), ("sur", "r\ud800"))
    for un, uv in (("valid", "u1"), ("empty", ""), ("nul", "u\0"), ("sur", "u\udfff"))
]

matrix(SERVICE_REVOCATION_PY, "m138_helper_revocation_pair_key_guards", (
    "async def active_revocation_for_room_user(",
    "if not (_is_storable_id(room_id) and _is_storable_id(user_id)): return None",
    "async def member_revocation_exists(",
    "if not (_is_storable_id(room_id) and _is_storable_id(user_id)): return False",
    "async def latest_member_revocation(",
    "if not _ids_ok(room_id, user_id): return None",
    "def _ids_ok(room_id: str, user_id: str) -> bool:",
), observable_rows(computed_rows(REV_PK_ITEMS, _rev_pair_key_model), _rev_pair_key_model, REV_PK_FAULTS),
    _rev_pair_key_model, REV_PK_FAULTS, gap=1400)


# ==============================================================================
# 9. backend/app/helper/service_work_states.py
# ==============================================================================

def _ws_seat_in_room_model(state, fault):
    room_id, seat_id, found_match = state
    if not (_storable_id(room_id) and _storable_id(seat_id)) and fault != "skip-id-guard":
        return "404_early"
    return "seat" if found_match else "404_missing"


WS_SIR_FAULTS = ("skip-id-guard",)
WS_SIR_ITEMS = [
    (f"r_{rn}-s_{sn}", (rv, sv, True))
    for rn, rv in (("valid", "r1"), ("empty", ""), ("nul", "r\0"), ("sur", "r\ud800"))
    for sn, sv in (("valid", "s1"), ("empty", ""), ("nul", "s\0"), ("sur", "s\udfff"))
]

matrix(SERVICE_WORK_STATES_PY, "m138_helper_seat_in_room_storable_gate", (
    "async def _seat_in_room(db: AsyncSession, room_id: str, seat_id: str) -> AgentSeat:",
    "if not (_is_storable_id(room_id) and _is_storable_id(seat_id)):",
    'raise HTTPException(404, "Seat not found")',
), observable_rows(computed_rows(WS_SIR_ITEMS, _ws_seat_in_room_model), _ws_seat_in_room_model, WS_SIR_FAULTS),
    _ws_seat_in_room_model, WS_SIR_FAULTS, gap=400)


# ==============================================================================
# 10. backend/app/knowledge/service.py
# ==============================================================================

def _know_create_author_model(state, fault):
    author_id = state
    if author_id is None:
        return "value_error_none"
    if not _storable_id(author_id) and fault != "query-unstorable-author":
        return "skip_get_value_error"
    return "db_get_author"


KNOW_CA_FAULTS = ("query-unstorable-author",)
KNOW_CA_ITEMS = [
    (f"a_{nm}", val)
    for nm, val in _ID_STATES
    if val is not None
]

matrix(KNOWLEDGE_SERVICE_PY, "m138_knowledge_create_doc_author_gate", (
    "if author_id is None:",
    'raise ValueError("knowledge documents require an authenticated author")',
    "author = await db.get(User, author_id) if _is_storable_id(author_id) else None",
    'raise ValueError("knowledge document author does not exist")',
), observable_rows(computed_rows(KNOW_CA_ITEMS, _know_create_author_model), _know_create_author_model, KNOW_CA_FAULTS),
    _know_create_author_model, KNOW_CA_FAULTS, gap=400)


def _know_read_gates_model(state, fault):
    fn, room_id, second = state
    if fn == "list_docs":
        ok = _storable_id(room_id)
        if not ok and fault != "skip-list-guard":
            return "empty_pair"
        return "query"
    ok = _storable_id(room_id) and _storable_id(second)
    if not ok and fault != "skip-pair-guard":
        return "none" if fn == "get_doc" else "empty_list"
    return "query"


KNOW_RG_FAULTS = ("skip-list-guard", "skip-pair-guard")
KNOW_RG_ITEMS = [
    (f"{fn}-r_{rn}-x_{xn}", (fn, rv, xv))
    for fn in ("list_docs", "get_doc", "search_docs")
    for rn, rv in (("valid", "r1"), ("empty", ""), ("nul", "r\0"), ("sur", "r\ud800"))
    for xn, xv in (("valid", "q"), ("empty", ""), ("nul", "q\0"), ("sur", "q\udfff"))
    if fn != "list_docs" or xn == "valid"
]

matrix(KNOWLEDGE_SERVICE_PY, "m138_knowledge_read_search_storable_gates", (
    "async def list_docs(",
    "if not _is_storable_id(room_id):",
    "return [], False",
    "async def get_doc(db: AsyncSession, room_id: str, doc_id: str)",
    "if not _is_storable_id(room_id) or not _is_storable_id(doc_id):",
    "return None",
    "async def search_docs(db: AsyncSession, room_id: str, query: str)",
    "if not _is_storable_id(room_id) or not _is_storable_id(query):",
    "return []",
), observable_rows(computed_rows(KNOW_RG_ITEMS, _know_read_gates_model), _know_read_gates_model, KNOW_RG_FAULTS),
    _know_read_gates_model, KNOW_RG_FAULTS, gap=1400)


# ==============================================================================
# 11. backend/app/permissions/service.py
# ==============================================================================

def _perm_is_storable_model(state, fault):
    val = state
    if not isinstance(val, str) and fault != "allow-non-str":
        return False
    if not isinstance(val, str):
        return True
    if not val and fault != "allow-empty":
        return False
    if "\0" in val and fault != "allow-nul":
        return False
    if any(0xD800 <= ord(ch) <= 0xDFFF for ch in val) and fault != "allow-surrogate":
        return False
    return True


PERM_IS_FAULTS = ("allow-non-str", "allow-empty", "allow-nul", "allow-surrogate")
PERM_IS_ITEMS = [
    ("none", None),
    ("int", 123),
    ("bytes", b"abc"),
    ("list", ("a",)),
    ("empty", ""),
    ("nul", "a\0b"),
    ("nul_only", "\0"),
    ("high_sur", "\ud800"),
    ("mid_sur", "x\ud9ffx"),
    ("low_sur", "\udfff"),
]

matrix(PERMISSIONS_SERVICE_PY, "m138_perms_is_storable_id_boundary", (
    "def _is_storable_id(value: object) -> bool:",
    "isinstance(value, str)",
    "and bool(value)",
    'and "\\0" not in value',
    "and not any(0xD800 <= ord(ch) <= 0xDFFF for ch in value)",
), observable_rows(computed_rows(PERM_IS_ITEMS, _perm_is_storable_model), _perm_is_storable_model, PERM_IS_FAULTS),
    _perm_is_storable_model, PERM_IS_FAULTS, gap=500)


def _perm_lookup_shortcircuit_model(state, fault):
    fn, room_id, user_id = state
    ok = _storable_id(room_id) and _storable_id(user_id)
    if not ok and fault != "skip-ids-ok":
        return "none_pair" if fn == "get_room_access" else "none"
    return "query"


PERM_LS_FAULTS = ("skip-ids-ok",)
PERM_LS_ITEMS = [
    (f"{fn}-r_{rn}-u_{un}", (fn, rv, uv))
    for fn in ("get_room_permission", "get_room_access")
    for rn, rv in (("valid", "r1"), ("empty", ""), ("nul", "r\0"), ("sur", "r\ud800"))
    for un, uv in (("valid", "u1"), ("empty", ""), ("nul", "u\0"), ("sur", "u\udfff"))
]

matrix(PERMISSIONS_SERVICE_PY, "m138_perms_lookup_ids_ok_shortcircuit", (
    "async def get_room_permission(",
    "if not _ids_ok(room_id, user.id): return None",
    "async def get_room_access(",
    "if not _ids_ok(room_id, user.id): return None, None",
    "def _ids_ok(room_id: object, user_id: object) -> bool:",
    "return _is_storable_id(room_id) and _is_storable_id(user_id)",
), observable_rows(computed_rows(PERM_LS_ITEMS, _perm_lookup_shortcircuit_model), _perm_lookup_shortcircuit_model, PERM_LS_FAULTS),
    _perm_lookup_shortcircuit_model, PERM_LS_FAULTS, gap=3800)


_ROLE_RANK = {"viewer": 0, "member": 1, "owner": 2}


def _perm_ensure_role_model(state, fault):
    room_active, role, min_role = state
    if (role not in _ROLE_RANK or not room_active) and fault != "ignore-active-or-role":
        return "denied_no_access"
    if _ROLE_RANK.get(role, -1) < _ROLE_RANK[min_role] and fault != "skip-rank-check":
        return "denied_min_role"
    return "ok_with_access_room"


PERM_ER_FAULTS = ("ignore-active-or-role", "skip-rank-check")
PERM_ER_ITEMS = [
    (f"ra{int(ra)}-r_{r}-m_{m}", (ra, r, m))
    for ra in (False, True)
    for r in (None, "guest", "viewer", "member", "owner")
    for m in ("viewer", "member", "owner")
]

matrix(PERMISSIONS_SERVICE_PY, "m138_perms_ensure_room_role_matrix", (
    '_ROLE_HIERARCHY = {"viewer": 0, "member": 1, "owner": 2}',
    "if permission is None or permission.role not in _ROLE_HIERARCHY or not room or not room.is_active:",
    'raise PermissionDenied("No access to this room")',
    "if _ROLE_HIERARCHY[permission.role] < _ROLE_HIERARCHY.get(min_role, 0):",
    "permission._access_room = room",
), observable_rows(computed_rows(PERM_ER_ITEMS, _perm_ensure_role_model), _perm_ensure_role_model, PERM_ER_FAULTS),
    _perm_ensure_role_model, PERM_ER_FAULTS, gap=2600)


# ==============================================================================
# 12. backend/app/routines/engine.py
# ==============================================================================

def _routines_resolve_seats_model(state, fault):
    room_id, refs = state
    if not refs:
        return "empty"
    query_refs = [r for r in refs if _storable_id(r)] if fault != "skip-ref-filter" else list(refs)
    if (not _storable_id(room_id) or not query_refs) and fault != "skip-early-prime":
        return "primed_none"
    return ("query", len(query_refs))


RT_RS_FAULTS = ("skip-ref-filter", "skip-early-prime")
RT_RS_ITEMS = [
    ("bad_room_good_ref", ("r\0", ("s1",))),
    ("bad_room_sur_ref", ("r\ud800", ("s1",))),
    ("good_room_bad_refs", ("r1", ("", "s\0", "s\udfff"))),
    ("good_room_mixed_1", ("r1", ("s1", "s\0"))),
    ("good_room_mixed_2", ("r1", ("s1", "", "s2", "s\ud800"))),
    ("empty_room_good_ref", ("", ("s1", "s2"))),
    ("good_room_empty_ref", ("r1", ("",))),
]

matrix(ROUTINES_ENGINE_PY, "m138_routines_resolve_seats_filter_and_prime", (
    "query_refs = [ref for ref in refs if _is_storable_id(ref)]",
    "if not _is_storable_id(room_id) or not query_refs:",
    "resolved = {ref: None for ref in refs}",
    "_prime_seat_resolution(db, room_id, resolved)",
    "return resolved",
), observable_rows(computed_rows(RT_RS_ITEMS, _routines_resolve_seats_model), _routines_resolve_seats_model, RT_RS_FAULTS),
    _routines_resolve_seats_model, RT_RS_FAULTS, gap=500)


def _routines_helpers_guard_model(state, fault):
    fn, room_id, other_id = state
    ok = _storable_id(room_id) and _storable_id(other_id)
    if not ok and fault != "skip-guard":
        return {"seat_agent": "none_pair", "baseline": "none", "runs_today": 0}[fn]
    return "query"


RT_HG_FAULTS = ("skip-guard",)
RT_HG_ITEMS = [
    (f"{fn}-r_{rn}-o_{on}", (fn, rv, ov))
    for fn in ("seat_agent", "baseline", "runs_today")
    for rn, rv in (("valid", "r1"), ("empty", ""), ("nul", "r\0"), ("sur", "r\ud800"))
    for on, ov in (("valid", "x1"), ("empty", ""), ("nul", "x\0"), ("sur", "x\udfff"))
]

matrix(ROUTINES_ENGINE_PY, "m138_routines_helpers_storable_gates", (
    "async def _resolve_room_seat_agent(",
    "if not _is_storable_id(room_id) or not _is_storable_id(seat_ref):",
    "return None, None",
    "async def _latest_baseline_event(",
    "if not _is_storable_id(room_id) or not _is_storable_id(routine_id):",
    "return None",
    "async def _runs_today(",
    "return 0",
), observable_rows(computed_rows(RT_HG_ITEMS, _routines_helpers_guard_model), _routines_helpers_guard_model, RT_HG_FAULTS),
    _routines_helpers_guard_model, RT_HG_FAULTS, gap=5500)


# ==============================================================================
# 13. backend/app/routines/routes.py
# ==============================================================================

def _rt_routes_storable_model(state, fault):
    fn, target_id, found = state
    if not _storable_id(target_id) and fault != "skip-id-guard":
        return "404_early" if fn == "run_now" else "422_early"
    if not found:
        return "404" if fn == "run_now" else "422"
    return "ok"


RT_RR_FAULTS = ("skip-id-guard",)
RT_RR_ITEMS = [
    (f"{fn}-id_{nm}-f{int(f)}", (fn, val, f))
    for fn in ("run_now", "correction")
    for nm, val in _ID_STATES
    for f in (False, True)
]

matrix(ROUTINES_ROUTES_PY, "m138_routines_routes_storable_id_guards", (
    "async def run_routine_now(",
    "if not _is_storable_id(routine_id):",
    'raise HTTPException(status_code=404, detail="例行不存在")',
    "async def rule_from_correction(",
    "if not _is_storable_id(payload.source_approval_id):",
    'raise HTTPException(status_code=422, detail="source_approval_id does not belong to this room")',
), observable_rows(computed_rows(RT_RR_ITEMS, _rt_routes_storable_model), _rt_routes_storable_model, RT_RR_FAULTS),
    _rt_routes_storable_model, RT_RR_FAULTS, gap=3500)


# ==============================================================================
# 14. backend/app/routines/schemas.py
# ==============================================================================

_PLACEHOLDER_RE = re.compile(r"\{(?:room_name|date)\}")


def _render_prompt_model(state, fault):
    template, room_name, slot_date = state
    if fault == "two-pass-replace":
        return template.replace("{room_name}", room_name).replace("{date}", slot_date)
    repl = {"{room_name}": room_name, "{date}": slot_date}
    return _PLACEHOLDER_RE.sub(lambda m: repl[m.group(0)], template)


RT_RP_FAULTS = ("two-pass-replace",)
RT_RP_ITEMS = [
    ("room_injects_date", ("{room_name} / {date}", "R-{date}", "2026-12-20")),
    ("room_only_injects_date", ("Report: {room_name}", "{date}", "2026-12-20")),
    ("nested_placeholder", ("[{room_name}] ({date})", "A{date}B", "D-01")),
    ("double_room_injects_date", ("{room_name}-{room_name}", "{date}", "TODAY")),
    ("unknown_brace_plus_inject", ("{other}:{room_name}", "{date}", "2026")),
    ("literal_date_after_room", ("{room_name} @ {date}", "proj_{date}_x", "99")),
]

matrix(ROUTINES_SCHEMAS_PY, "m138_routines_render_prompt_single_pass", (
    '_PROMPT_PLACEHOLDER_RE = re.compile(r"\\{(?:room_name|date)\\}")',
    "def render_prompt(template: str, *, room_name: str, slot_date: str) -> str:",
    'replacements = {"{room_name}": room_name, "{date}": slot_date}',
    "return _PROMPT_PLACEHOLDER_RE.sub(lambda m: replacements[m.group(0)], template)",
), observable_rows(computed_rows(RT_RP_ITEMS, _render_prompt_model), _render_prompt_model, RT_RP_FAULTS),
    _render_prompt_model, RT_RP_FAULTS, gap=500)


def _rt_cadence_model(state, fault):
    kind, hour_ok, weekday_set, weekday_ok, interval_set, interval_ok = state
    if kind in ("daily", "weekdays", "weekly"):
        if not hour_ok and fault != "skip-hour-bound":
            return "422_hour"
    elif hour_ok and fault != "allow-interval-hour":
        return "422_unexpected_hour"
    if kind == "weekly":
        if (not weekday_set or not weekday_ok) and fault != "skip-weekday-bound":
            return "422_weekday"
    elif weekday_set and fault != "allow-nonweekly-weekday":
        return "422_unexpected_weekday"
    if kind == "interval_hours":
        if (not interval_set or not interval_ok) and fault != "skip-interval-bound":
            return "422_interval"
    elif interval_set and fault != "allow-noninterval-field":
        return "422_unexpected_interval"
    return "valid"


RT_CAD_FAULTS = (
    "skip-hour-bound",
    "allow-interval-hour",
    "skip-weekday-bound",
    "allow-nonweekly-weekday",
    "skip-interval-bound",
    "allow-noninterval-field",
)
RT_CAD_ITEMS = [
    (f"k_{k}-h{int(h)}-ws{int(ws)}-wo{int(wo)}-is{int(is_)}-io{int(io)}", (k, h, ws, wo, is_, io))
    for k in ("daily", "weekdays", "weekly", "interval_hours")
    for h, ws, wo, is_, io in product((False, True), repeat=5)
    if (ws or not wo) and (is_ or not io)
]

matrix(ROUTINES_SCHEMAS_PY, "m138_routines_validate_cadence_matrix", (
    'if kind in ("daily", "weekdays", "weekly"):',
    "if not _is_int(hour) or not 0 <= hour <= 23:",
    "elif hour is not None:",
    'if kind == "weekly":',
    "if not _is_int(weekday) or not 0 <= weekday <= 6:",
    "elif weekday is not None:",
    'if kind == "interval_hours":',
    "if not _is_int(interval) or not 1 <= interval <= 168:",
    "elif interval is not None:",
), observable_rows(computed_rows(RT_CAD_ITEMS, _rt_cadence_model), _rt_cadence_model, RT_CAD_FAULTS),
    _rt_cadence_model, RT_CAD_FAULTS, gap=1000)


def run_checks(*, mutate: bool = False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
