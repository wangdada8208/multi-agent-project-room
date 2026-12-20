"""Bounded Wave 191B backend activity, A2A, files & core hardening contracts (model146).

Anchors only the 19 already-merged backend/app/** files from Wave 191B (a3d038f):
- a2a: agent_card.py, discovery.py, room_executor.py, routes.py, server.py, sse_sweeper.py
- activity: workstream.py, workstream_codec.py, workstream_projection.py, workstream_routes.py
- agent/auth/chat: agent/service.py, auth/redis_settings.py, chat/ws_handler.py
- core/files/knowledge/routines: pagination.py, timestamps.py, multipart.py, storage.py,
  knowledge/service.py, routines/runner.py

Zero overlap with open PRs or sibling waves. All family IDs use ``m146_``.
No credential literals appear in this model or any counterexample output.
"""

from collections import defaultdict
from itertools import product

from model126_backend178b_delivery_routine_share_bounds import register_matrix

MODEL = "wave209a-backend191b-activity-a2a-files-bounds"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []

AGENT_CARD = "backend/app/a2a/agent_card.py"
DISCOVERY = "backend/app/a2a/discovery.py"
ROOM_EXECUTOR = "backend/app/a2a/room_executor.py"
A2A_ROUTES = "backend/app/a2a/routes.py"
A2A_SERVER = "backend/app/a2a/server.py"
SSE_SWEEPER = "backend/app/a2a/sse_sweeper.py"
WORKSTREAM = "backend/app/activity/workstream.py"
WORKSTREAM_CODEC = "backend/app/activity/workstream_codec.py"
WORKSTREAM_PROJ = "backend/app/activity/workstream_projection.py"
WORKSTREAM_ROUTES = "backend/app/activity/workstream_routes.py"
AGENT_SERVICE = "backend/app/agent/service.py"
REDIS_SETTINGS = "backend/app/auth/redis_settings.py"
WS_HANDLER = "backend/app/chat/ws_handler.py"
PAGINATION = "backend/app/core/pagination.py"
TIMESTAMPS = "backend/app/core/timestamps.py"
MULTIPART = "backend/app/files/multipart.py"
STORAGE = "backend/app/files/storage.py"
KNOWLEDGE_SERVICE = "backend/app/knowledge/service.py"
ROUTINES_RUNNER = "backend/app/routines/runner.py"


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
# 1. backend/app/a2a/agent_card.py
# ==============================================================================

def _be_agent_card_public_url(state, fault):
    is_str, non_empty, trimmed, no_ctrl_surrogate, scheme_ok, has_netloc = state
    if not is_str and fault != "skip-type":
        return "value_error"
    if not non_empty and fault != "skip-empty":
        return "value_error"
    if not trimmed and fault != "skip-trim":
        return "value_error"
    if not no_ctrl_surrogate and fault != "skip-ctrl":
        return "value_error"
    if not scheme_ok and fault != "skip-scheme":
        return "value_error"
    if not has_netloc and fault != "skip-netloc":
        return "value_error"
    return "normalized_url"


matrix(AGENT_CARD, "m146_be_agent_card_public_url", (
    "def _validated_public_url(public_url: str) -> str:",
    "not isinstance(public_url, str)",
    "or not public_url",
    "or public_url != public_url.strip()",
    "ord(ch) < 32 or ord(ch) == 127 or 0xD800 <= ord(ch) <= 0xDFFF",
    "parsed.scheme not in (\"http\", \"https\") or not parsed.netloc:",
    "return public_url.rstrip(\"/\")",
    "base_url = _validated_public_url(public_url)",
), observable_rows(
    computed_rows(bool_items(6), _be_agent_card_public_url),
    _be_agent_card_public_url,
    ("skip-type", "skip-empty", "skip-trim", "skip-ctrl", "skip-scheme", "skip-netloc"),
), _be_agent_card_public_url, ("skip-type", "skip-empty", "skip-trim", "skip-ctrl", "skip-scheme", "skip-netloc"))


def _be_agent_card_rstrip_and_build(state, fault):
    valid_url, has_trailing_slash, http_scheme = state
    if not valid_url and fault != "allow-invalid":
        return "raise_value_error"
    if has_trailing_slash and fault != "keep-slash":
        return "card_http_trimmed" if http_scheme else "card_https_trimmed"
    return "card_http_exact" if http_scheme else "card_https_exact"


matrix(AGENT_CARD, "m146_be_agent_card_build_hub_card", (
    "def build_hub_card(public_url: str) -> AgentCard:",
    "base_url = _validated_public_url(public_url)",
    "card.name = \"Parlor Hub\"",
), observable_rows(
    computed_rows(bool_items(3), _be_agent_card_rstrip_and_build),
    _be_agent_card_rstrip_and_build,
    ("allow-invalid", "keep-slash"),
), _be_agent_card_rstrip_and_build, ("allow-invalid", "keep-slash"))


# ==============================================================================
# 2. backend/app/a2a/discovery.py
# ==============================================================================

def _be_discovery_register_actor_gate(state, fault):
    has_user_id, storable_user_id, authorized = state
    if not has_user_id:
        return "skip_user_lookup"
    if not storable_user_id and fault != "query-bad-id":
        return "actor_none_deny"
    return "authorized" if (authorized or fault == "bypass-auth") else "deny"


matrix(DISCOVERY, "m146_be_discovery_register_actor_gate", (
    "if agent_user_id is not None:",
    "actor = await db.get(User, agent_user_id, populate_existing=True) if _is_storable_id(agent_user_id) else None",
    "await authorize_agent_registration(db, actor, agent_name)",
), observable_rows(
    computed_rows(bool_items(3), _be_discovery_register_actor_gate),
    _be_discovery_register_actor_gate,
    ("query-bad-id", "bypass-auth"),
), _be_discovery_register_actor_gate, ("query-bad-id", "bypass-auth"))


def _be_discovery_lookup_and_list_gates(state, fault):
    lookup_storable, cap_present, cap_storable, has_active = state
    if not lookup_storable and fault != "query-bad-name":
        return "none_early"
    if cap_present and not cap_storable and fault != "query-bad-cap":
        return "empty_early"
    return "rows" if has_active else "empty_result"


matrix(DISCOVERY, "m146_be_discovery_lookup_list_gates", (
    "if not _is_storable_id(agent_name):",
    "return None",
    "if capability is not None and not _is_storable_id(capability):",
    "return []",
), observable_rows(
    computed_rows(bool_items(4), _be_discovery_lookup_and_list_gates),
    _be_discovery_lookup_and_list_gates,
    ("query-bad-name", "query-bad-cap"),
), _be_discovery_lookup_and_list_gates, ("query-bad-name", "query-bad-cap"))


# ==============================================================================
# 3. backend/app/a2a/room_executor.py
# ==============================================================================

def _be_executor_safe_meta_str(state, fault):
    has_get, is_str, has_nul, has_surrogate, non_empty = state
    if not has_get and fault != "skip-hasattr":
        return "default"
    if not is_str and fault != "skip-type":
        return "default"
    if has_nul and fault != "allow-nul":
        return "default"
    if has_surrogate and fault != "allow-surrogate":
        return "default"
    return "value" if non_empty else "empty_str"


matrix(ROOM_EXECUTOR, "m146_be_executor_safe_meta_str", (
    "def _safe_meta_str(meta, key: str, default: str = \"\") -> str:",
    "raw = meta.get(key, default) if hasattr(meta, \"get\") else default",
    "if not isinstance(raw, str):",
    "if \"\\0\" in raw or any(0xD800 <= ord(ch) <= 0xDFFF for ch in raw):",
    "return raw",
), observable_rows(
    computed_rows(bool_items(5), _be_executor_safe_meta_str),
    _be_executor_safe_meta_str,
    ("skip-hasattr", "skip-type", "allow-nul", "allow-surrogate"),
), _be_executor_safe_meta_str, ("skip-hasattr", "skip-type", "allow-nul", "allow-surrogate"))


def _be_executor_clean_meta_triple(state, fault):
    room_ok, source_ok, source_empty, target_ok = state
    room = "ok" if (room_ok or fault == "keep-bad-room") else "empty"
    if not source_ok and fault != "keep-bad-source":
        source = "remote-agent"
    elif source_empty and fault != "allow-empty-source":
        source = "remote-agent"
    else:
        source = "custom"
    target = "ok" if (target_ok or fault == "keep-bad-target") else "empty"
    return f"{room}:{source}:{target}"


matrix(ROOM_EXECUTOR, "m146_be_executor_clean_meta_triple", (
    "def _clean_meta_triple(room_id, source_agent, target_agent):",
    "_safe_meta_str({\"v\": source_agent}, \"v\", \"remote-agent\") or \"remote-agent\"",
    "room_id, source_agent, target_agent = _clean_meta_triple(room_id, source_agent, target_agent)",
), observable_rows(
    computed_rows(bool_items(4), _be_executor_clean_meta_triple),
    _be_executor_clean_meta_triple,
    ("keep-bad-room", "keep-bad-source", "allow-empty-source", "keep-bad-target"),
), _be_executor_clean_meta_triple, ("keep-bad-room", "keep-bad-source", "allow-empty-source", "keep-bad-target"))


def _be_executor_task_response_fields(state, fault):
    id_valid_str, ctx_is_str, result_is_list, text_is_str = state
    tid = "provided" if (id_valid_str or fault == "skip-id-check") else "uuid"
    ctx = "provided" if (ctx_is_str or fault == "skip-ctx-check") else "fallback"
    if result_is_list:
        txt = "str" if (text_is_str or fault == "skip-text-coerce") else "coerced"
    else:
        txt = "dict_or_status"
    return f"{tid}:{ctx}:{txt}"


matrix(ROOM_EXECUTOR, "m146_be_executor_task_response_fields", (
    "task.id = raw_id if isinstance(raw_id, str) and raw_id else str(uuid.uuid4())",
    "if not isinstance(getattr(context, 'context_id', ''), str):",
    "context = SimpleNamespace(context_id=\"\")",
    "response_text = raw_text if isinstance(raw_text, str) else str(raw_text)",
    "response_text = raw_err if isinstance(raw_err, str) else str(raw_err)",
), observable_rows(
    computed_rows(bool_items(4), _be_executor_task_response_fields),
    _be_executor_task_response_fields,
    ("skip-id-check", "skip-ctx-check", "skip-text-coerce"),
), _be_executor_task_response_fields, ("skip-id-check", "skip-ctx-check", "skip-text-coerce"))


# ==============================================================================
# 4. backend/app/a2a/routes.py
# ==============================================================================

def _be_a2a_routes_task_access_gate(state, fault):
    task_id_storable, task_exists, room_accessible = state
    if not task_id_storable and fault != "skip-storable":
        return "403_early"
    if not task_exists:
        return "403_no_task"
    return "allow" if (room_accessible or fault == "bypass-room") else "403_no_room"


matrix(A2A_ROUTES, "m146_be_a2a_routes_task_access_gate", (
    "async def _get_accessible_task(",
    "if not _is_storable_id(task_id):",
    "raise HTTPException(status_code=403, detail=\"No access to task room\")",
    "task = await tm.get_task(task_id, expire=False)",
    "room, perm = await _direct_room_access(task_room_id, current_user, db)",
), observable_rows(
    computed_rows(bool_items(3), _be_a2a_routes_task_access_gate),
    _be_a2a_routes_task_access_gate,
    ("skip-storable", "bypass-room"),
), _be_a2a_routes_task_access_gate, ("skip-storable", "bypass-room"))


# ==============================================================================
# 5. backend/app/a2a/server.py
# ==============================================================================

def _be_a2a_server_rpc_method(state, fault):
    no_nul, no_surrogate, trimmed, len_ok = state
    if not no_nul and fault != "allow-nul":
        return "reject"
    if not no_surrogate and fault != "allow-surrogate":
        return "reject"
    if not trimmed and fault != "allow-untrimmed":
        return "reject"
    if not len_ok and fault != "allow-bad-len":
        return "reject"
    return "accept"


matrix(A2A_SERVER, "m146_be_a2a_server_rpc_method", (
    "def _validate_rpc_method(v: str) -> str:",
    "if \"\\0\" in v or any(0xD800 <= ord(c) <= 0xDFFF for c in v) or v != v.strip():",
    "raise ValueError(\"Invalid JSON-RPC method\")",
    "method: str = pydantic.Field(min_length=1, max_length=128)",
), observable_rows(
    computed_rows(bool_items(4), _be_a2a_server_rpc_method),
    _be_a2a_server_rpc_method,
    ("allow-nul", "allow-surrogate", "allow-untrimmed", "allow-bad-len"),
), _be_a2a_server_rpc_method, ("allow-nul", "allow-surrogate", "allow-untrimmed", "allow-bad-len"))


def _be_a2a_server_rpc_envelope(state, fault):
    no_extra, version_20, id_not_bool, method_ok = state
    if not no_extra and fault != "allow-extra":
        return "reject_extra"
    if not version_20 and fault != "allow-version":
        return "reject_version"
    if not id_not_bool and fault != "allow-bool-id":
        return "reject_bool_id"
    if not method_ok and fault != "allow-bad-method":
        return "reject_method"
    return "valid_rpc"


matrix(A2A_SERVER, "m146_be_a2a_server_rpc_envelope", (
    "def _reject_bool_rpc_id(v):",
    "if isinstance(v, bool):",
    "raise ValueError(\"Invalid JSON-RPC id\")",
    "model_config = pydantic.ConfigDict(extra=\"forbid\")",
    "jsonrpc: Literal[\"2.0\"] = \"2.0\"",
    "_m = pydantic.field_validator(\"method\")(_validate_rpc_method)",
    "_i = pydantic.field_validator(\"id\", mode=\"before\")(_reject_bool_rpc_id)",
), observable_rows(
    computed_rows(bool_items(4), _be_a2a_server_rpc_envelope),
    _be_a2a_server_rpc_envelope,
    ("allow-extra", "allow-version", "allow-bool-id", "allow-bad-method"),
), _be_a2a_server_rpc_envelope, ("allow-extra", "allow-version", "allow-bool-id", "allow-bad-method"))


# ==============================================================================
# 6. backend/app/a2a/sse_sweeper.py
# ==============================================================================

def _be_sse_sweeper_interval(state, fault):
    not_bool, is_num, is_finite, gt_zero, le_day = state
    if not not_bool and fault != "allow-bool":
        return "value_error"
    if not is_num and fault != "allow-non-num":
        return "value_error"
    if not is_finite and fault != "allow-non-finite":
        return "value_error"
    if not gt_zero and fault != "allow-non-pos":
        return "value_error"
    if not le_day and fault != "allow-over-day":
        return "value_error"
    return "initialized"


matrix(SSE_SWEEPER, "m146_be_sse_sweeper_interval", (
    "class SSEQuotaSweeper:",
    "isinstance(interval, bool)",
    "or not isinstance(interval, (int, float))",
    "or not math.isfinite(interval)",
    "or interval <= 0",
    "or interval > 86400",
    "raise ValueError(\"Invalid sweeper interval\")",
), observable_rows(
    computed_rows(bool_items(5), _be_sse_sweeper_interval),
    _be_sse_sweeper_interval,
    ("allow-bool", "allow-non-num", "allow-non-finite", "allow-non-pos", "allow-over-day"),
), _be_sse_sweeper_interval, ("allow-bool", "allow-non-num", "allow-non-finite", "allow-non-pos", "allow-over-day"))


# ==============================================================================
# 7. backend/app/activity/workstream.py
# ==============================================================================

def _be_workstream_room_id_gate(state, fault):
    room_id_storable, room_exists, role_member = state
    if not room_id_storable and fault != "skip-storable":
        return "deny_member_role"
    if not room_exists:
        return "deny_missing_room"
    return "feed" if (role_member or fault == "bypass-role") else "deny_role"


matrix(WORKSTREAM, "m146_be_workstream_room_id_gate", (
    "async def list_room_workstreams(db: AsyncSession, user: User, room_id: str) -> WorkstreamFeed:",
    "if not _is_storable_id(room_id):",
    "ensure_room_role(None, None, min_role=\"member\")",
    "select(Room, RoomPermission, AgentSeat, User.display_name, User.username)",
), observable_rows(
    computed_rows(bool_items(3), _be_workstream_room_id_gate),
    _be_workstream_room_id_gate,
    ("skip-storable", "bypass-role"),
), _be_workstream_room_id_gate, ("skip-storable", "bypass-role"))


# ==============================================================================
# 8. backend/app/activity/workstream_codec.py
# ==============================================================================

def _be_workstream_codec_wire_guard(state, fault):
    is_supported_type, no_nul, no_surrogate, parse_ok, no_recursion = state
    if not is_supported_type and fault != "default-true":
        return "none_type"
    if not no_nul and fault != "allow-nul":
        return "none_nul"
    if not no_surrogate and fault != "allow-surrogate":
        return "none_surrogate"
    if not no_recursion and fault != "crash-recursion":
        return "none_recursion"
    return "record" if parse_ok else "none_parse"


matrix(WORKSTREAM_CODEC, "m146_be_workstream_codec_wire_guard", (
    "def _is_storable_wire_input(raw: object) -> bool:",
    "and \"\\0\" not in raw",
    "and not any(0xD800 <= ord(ch) <= 0xDFFF for ch in raw)",
    "return False",
    "except RecursionError:",
    "return None",
), observable_rows(
    computed_rows(bool_items(5), _be_workstream_codec_wire_guard),
    _be_workstream_codec_wire_guard,
    ("default-true", "allow-nul", "allow-surrogate", "crash-recursion"),
), _be_workstream_codec_wire_guard, ("default-true", "allow-nul", "allow-surrogate", "crash-recursion"))


# ==============================================================================
# 9. backend/app/activity/workstream_projection.py
# ==============================================================================

def _be_workstream_proj_iso_ns(state, fault):
    not_bool, is_int, non_negative, in_datetime_range = state
    if not not_bool and fault != "allow-bool":
        return "value_error"
    if not is_int and fault != "allow-non-int":
        return "value_error"
    if not non_negative and fault != "allow-negative":
        return "value_error"
    if not in_datetime_range and fault != "raw-overflow":
        return "range_value_error"
    return "iso_utc"


matrix(WORKSTREAM_PROJ, "m146_be_workstream_proj_iso_ns", (
    "def _iso_ns(value_ns: int) -> str:",
    "if isinstance(value_ns, bool) or not isinstance(value_ns, int) or value_ns < 0:",
    "raise ValueError(\"Invalid timestamp nanoseconds\")",
    "except (OverflowError, OSError, ValueError) as exc:",
    "raise ValueError(\"Timestamp nanoseconds out of range\") from exc",
), observable_rows(
    computed_rows(bool_items(4), _be_workstream_proj_iso_ns),
    _be_workstream_proj_iso_ns,
    ("allow-bool", "allow-non-int", "allow-negative", "raw-overflow"),
), _be_workstream_proj_iso_ns, ("allow-bool", "allow-non-int", "allow-negative", "raw-overflow"))


# ==============================================================================
# 10. backend/app/activity/workstream_routes.py
# ==============================================================================

def _be_workstream_routes_heartbeat_gate(state, fault):
    room_id_storable, helper_auth_ok, write_ok = state
    if not room_id_storable and fault != "skip-storable":
        return "403_early"
    if not helper_auth_ok:
        return "deny_actor"
    return "ok" if (write_ok or fault == "ignore-write-err") else "write_error"


matrix(WORKSTREAM_ROUTES, "m146_be_workstream_routes_heartbeat_gate", (
    "async def report_workstream_heartbeat(",
    "if not _is_storable_id(room_id):",
    "raise HTTPException(403, \"No access to this room\")",
    "helper, user = await _workstream_actor(credentials, db)",
), observable_rows(
    computed_rows(bool_items(3), _be_workstream_routes_heartbeat_gate),
    _be_workstream_routes_heartbeat_gate,
    ("skip-storable", "ignore-write-err"),
), _be_workstream_routes_heartbeat_gate, ("skip-storable", "ignore-write-err"))


# ==============================================================================
# 11. backend/app/agent/service.py
# ==============================================================================

def _be_agent_service_reg_url(state, fault):
    is_str, non_empty, trimmed, no_ctrl_surrogate, is_local = state
    if not is_str and fault != "skip-type":
        return "http_400"
    if not non_empty and fault != "skip-empty":
        return "http_400"
    if not trimmed and fault != "skip-trim":
        return "http_400"
    if not no_ctrl_surrogate and fault != "skip-ctrl":
        return "http_400"
    return "allow_local" if is_local else "validate_http_policy"


matrix(AGENT_SERVICE, "m146_be_agent_service_reg_url", (
    "def validate_registration_url(name: str, url: str) -> None:",
    "not isinstance(url, str)",
    "or not url",
    "or url != url.strip()",
    "ord(ch) < 32 or ord(ch) == 127 or 0xD800 <= ord(ch) <= 0xDFFF",
    "raise HTTPException(status_code=400, detail=\"Invalid or disallowed agent URL\")",
    "if url == f\"local://{name}\":",
), observable_rows(
    computed_rows(bool_items(5), _be_agent_service_reg_url),
    _be_agent_service_reg_url,
    ("skip-type", "skip-empty", "skip-trim", "skip-ctrl"),
), _be_agent_service_reg_url, ("skip-type", "skip-empty", "skip-trim", "skip-ctrl"))


def _be_agent_service_list_and_get_bounds(state, fault):
    offset_exact_int, offset_non_neg, limit_is_none, limit_exact_pos, agent_id_storable = state
    if (not offset_exact_int or not offset_non_neg) and fault != "skip-offset":
        return "offset_error"
    if not limit_is_none and not limit_exact_pos and fault != "skip-limit":
        return "limit_error"
    if not agent_id_storable and fault != "skip-id":
        return "get_none"
    return "ok"


matrix(AGENT_SERVICE, "m146_be_agent_service_list_get_bounds", (
    "if type(offset) is not int or offset < 0:",
    "raise ValueError(\"offset must be a non-negative integer\")",
    "if limit is not None and (type(limit) is not int or limit < 1):",
    "raise ValueError(\"limit must be a positive integer\")",
    "async def get_agent(db: AsyncSession, agent_id: str) -> dict | None:",
    "if not _is_storable_id(agent_id):",
    "return None",
), observable_rows(
    computed_rows(bool_items(5), _be_agent_service_list_and_get_bounds),
    _be_agent_service_list_and_get_bounds,
    ("skip-offset", "skip-limit", "skip-id"),
), _be_agent_service_list_and_get_bounds, ("skip-offset", "skip-limit", "skip-id"))


# ==============================================================================
# 12. backend/app/auth/redis_settings.py
# ==============================================================================

def _be_redis_settings_test_db(state, fault):
    is_ascii, is_digit, in_0_15, leading_zero = state
    if not is_ascii and fault != "allow-unicode-digit":
        return "value_error"
    if not is_digit and fault != "allow-non-digit":
        return "value_error"
    if not in_0_15 and fault != "allow-out-of-range":
        return "value_error"
    return "canonicalized" if (leading_zero and fault != "keep-leading-zero") else "exact_db"


matrix(REDIS_SETTINGS, "m146_be_redis_settings_test_db", (
    "test_db = os.environ.get(\"MAPR_TEST_REDIS_DB\", \"15\")",
    "if not (test_db.isascii() and test_db.isdigit()) or not 0 <= int(test_db) <= 15:",
    "raise ValueError(\"MAPR_TEST_REDIS_DB must be an integer between 0 and 15\")",
    "test_db = str(int(test_db))",
), observable_rows(
    computed_rows(bool_items(4), _be_redis_settings_test_db),
    _be_redis_settings_test_db,
    ("allow-unicode-digit", "allow-non-digit", "allow-out-of-range", "keep-leading-zero"),
), _be_redis_settings_test_db, ("allow-unicode-digit", "allow-non-digit", "allow-out-of-range", "keep-leading-zero"))


# ==============================================================================
# 13. backend/app/chat/ws_handler.py
# ==============================================================================

def _be_ws_cancel_input_and_outerjoin(state, fault):
    ids_valid_str, ids_clean, is_pg, source_same_room, room_active = state
    if not ids_valid_str and fault != "skip-id-type":
        return "denied_early"
    if not ids_clean and fault != "skip-id-clean":
        return "denied_early"
    lock_mode = "for_update" if (is_pg or fault == "always-lock") else "plain_get"
    source_scope = "kept" if (source_same_room or fault == "leak-cross-room-source") else "cleared"
    outcome = "check_perms" if room_active else "denied_inactive"
    return f"{lock_mode}:{source_scope}:{outcome}"


matrix(WS_HANDLER, "m146_be_ws_cancel_input_outerjoin", (
    "async def _load_cancel_actor_and_task(db, room_id: str, actor_user_id: str, task_id: str):",
    "select(User, RoomPermission).outerjoin(RoomPermission, and_(RoomPermission.room_id == room_id, RoomPermission.user_id == User.id))",
    "select(A2ATask, Message).outerjoin(Message, Message.id == A2ATask.source_message_id)",
    "if not all(isinstance(v, str) and v and \"\\0\" not in v and not any(0xD800 <= ord(c) <= 0xDFFF for c in v) for v in (room_id, actor_user_id, task_id)):",
    "raise ds.DeliveryDenied()",
    "if source is not None and source.room_id != room_id:",
    "source = None",
), observable_rows(
    computed_rows(bool_items(5), _be_ws_cancel_input_and_outerjoin),
    _be_ws_cancel_input_and_outerjoin,
    ("skip-id-type", "skip-id-clean", "always-lock", "leak-cross-room-source"),
), _be_ws_cancel_input_and_outerjoin, ("skip-id-type", "skip-id-clean", "always-lock", "leak-cross-room-source"))


def _be_ws_cancel_lock_and_source(state, fault):
    ar_present, tr_present, source_matches_room = state
    actor_state = "loaded" if ar_present else "none"
    task_state = "loaded" if tr_present else "none"
    if not tr_present:
        return f"{actor_state}:{task_state}:no_source"
    src = "kept" if (source_matches_room or fault == "keep-foreign-source") else "nulled"
    return f"{actor_state}:{task_state}:{src}"


matrix(WS_HANDLER, "m146_be_ws_cancel_outerjoin_unpack", (
    "actor, permission = ar if ar else (None, None)",
    "task, source = tr if tr else (None, None)",
    "return actor, permission, task, source",
    "actor, permission, task, source = await _load_cancel_actor_and_task(db, room_id, actor_user_id, task_id)",
), observable_rows(
    computed_rows(bool_items(3), _be_ws_cancel_lock_and_source),
    _be_ws_cancel_lock_and_source,
    ("keep-foreign-source",),
), _be_ws_cancel_lock_and_source, ("keep-foreign-source",))


# ==============================================================================
# 14. backend/app/core/pagination.py
# ==============================================================================

def _be_pagination_max_str_digits(state, fault):
    is_str, is_canonical, limit_enabled, within_max_digits, is_negative = state
    if not is_str or not is_canonical:
        return "non_canonical"
    if limit_enabled and not within_max_digits and fault != "skip-digit-guard":
        return "value_error"
    return "int_neg" if is_negative else "int_pos"


matrix(PAGINATION, "m146_be_pagination_max_str_digits", (
    "def canonical_integer_boundary(value: object) -> int:",
    "max_digits = sys.get_int_max_str_digits()",
    "if max_digits and len(value) - (1 if value.startswith(\"-\") else 0) > max_digits:",
    "raise ValueError(\"integer exceeds maximum digit length\")",
    "return int(value)",
), observable_rows(
    computed_rows(bool_items(5), _be_pagination_max_str_digits),
    _be_pagination_max_str_digits,
    ("skip-digit-guard",),
), _be_pagination_max_str_digits, ("skip-digit-guard",))


# ==============================================================================
# 15. backend/app/core/timestamps.py
# ==============================================================================

def _be_timestamps_validate_client(state, fault):
    is_datetime, utcoffset_safe, has_tzinfo, utcoffset_non_none = state
    if not is_datetime and fault != "skip-isinstance":
        return "value_error_type"
    if not utcoffset_safe and fault != "skip-offset-try":
        return "value_error_range"
    if (not has_tzinfo or not utcoffset_non_none) and fault != "skip-tz-check":
        return "value_error_tz"
    return "proceed_utc_check"


matrix(TIMESTAMPS, "m146_be_timestamps_validate_client", (
    "def validate_client_timestamp(",
    "if not isinstance(value, datetime):",
    "raise ValueError(f\"{field} must be a datetime\")",
    "value.utcoffset()",
    "except (OverflowError, ValueError):",
    "raise ValueError(f\"{field} is outside the supported datetime range\") from None",
    "if value.tzinfo is None or value.utcoffset() is None:",
), observable_rows(
    computed_rows(bool_items(4), _be_timestamps_validate_client),
    _be_timestamps_validate_client,
    ("skip-isinstance", "skip-offset-try", "skip-tz-check"),
), _be_timestamps_validate_client, ("skip-isinstance", "skip-offset-try", "skip-tz-check"))


# ==============================================================================
# 16. backend/app/files/multipart.py
# ==============================================================================

def _be_multipart_content_length_and_boundary(state, fault):
    has_cl, cl_ascii_digit, media_ok, boundary_present, boundary_len_ok, boundary_no_crlfnul = state
    if has_cl and not cl_ascii_digit and fault != "skip-cl-ascii":
        return "http_400"
    if (not media_ok or not boundary_present) and fault != "skip-media":
        return "http_422"
    if (not boundary_len_ok or not boundary_no_crlfnul) and fault != "skip-boundary-guard":
        return "http_422_bad_boundary"
    return "stream_ready"


matrix(MULTIPART, "m146_be_multipart_cl_boundary", (
    "if not (content_length.isascii() and content_length.isdigit()):",
    "raise HTTPException(status_code=400, detail=\"Invalid content length\")",
    "if media_type != b\"multipart/form-data\" or not boundary:",
    "if len(boundary) > 200 or any(b in boundary for b in b\"\\r\\n\\0\"): raise HTTPException(422, \"No file provided\")",
), observable_rows(
    computed_rows(bool_items(6), _be_multipart_content_length_and_boundary),
    _be_multipart_content_length_and_boundary,
    ("skip-cl-ascii", "skip-media", "skip-boundary-guard"),
), _be_multipart_content_length_and_boundary, ("skip-cl-ascii", "skip-media", "skip-boundary-guard"))


def _be_multipart_headers_finished(state, fault):
    has_cd, has_name = state
    if not has_cd and fault != "crash-none-cd":
        return "http_400_missing_name"
    if not has_name:
        return "http_400_no_name"
    return "parse_part"


matrix(MULTIPART, "m146_be_multipart_headers_finished", (
    "def _on_headers_finished(self) -> None:",
    "if self._content_disposition is None:",
    "raise HTTPException(status_code=400, detail=\"Multipart part is missing a name\")",
    "_, options = parse_options_header(self._content_disposition)",
), observable_rows(
    computed_rows(bool_items(2), _be_multipart_headers_finished),
    _be_multipart_headers_finished,
    ("crash-none-cd",),
), _be_multipart_headers_finished, ("crash-none-cd",))


# ==============================================================================
# 17. backend/app/files/storage.py
# ==============================================================================

def _be_storage_temp_and_max_bytes(state, fault):
    name_is_str, starts_prefix, suffix_safe, max_exact_int, max_non_neg = state
    if not name_is_str and fault != "skip-name-type":
        return "temp_none"
    if not starts_prefix:
        return "temp_none"
    if not suffix_safe and fault != "allow-unsafe-suffix":
        return "temp_none"
    if (not max_exact_int or not max_non_neg) and fault != "skip-max-bytes":
        return "max_bytes_error"
    return "write_allowed"


matrix(STORAGE, "m146_be_storage_temp_max_bytes", (
    "def stored_name_from_temp(name: str) -> str | None:",
    "if not isinstance(name, str): return None",
    "bool(suffix) and suffix not in (\".\", \"..\")",
    "and \"/\" not in suffix and \"\\\\\" not in suffix and \"\\0\" not in suffix",
    "_check_upload_max_bytes(max_bytes)",
    "if type(max_bytes) is not int or max_bytes < 0:",
    "raise ValueError(\"max_bytes must be a non-negative integer\")",
), observable_rows(
    computed_rows(bool_items(5), _be_storage_temp_and_max_bytes),
    _be_storage_temp_and_max_bytes,
    ("skip-name-type", "allow-unsafe-suffix", "skip-max-bytes"),
), _be_storage_temp_and_max_bytes, ("skip-name-type", "allow-unsafe-suffix", "skip-max-bytes"))


def _be_storage_safe_child_path(state, fault):
    has_parts, parts_valid_str, no_nul_surrogate, not_eq_root, inside_commonpath = state
    if not has_parts and fault != "allow-empty-parts":
        return "none"
    if not parts_valid_str and fault != "allow-bad-part":
        return "none"
    if not no_nul_surrogate and fault != "allow-nul-surrogate":
        return "none"
    if not not_eq_root and fault != "allow-root-eq":
        return "none"
    if not inside_commonpath and fault != "allow-escape":
        return "none"
    return "candidate_path"


matrix(STORAGE, "m146_be_storage_safe_child_path", (
    "def safe_child_path(root: Path, *parts: str) -> Path | None:",
    "if not parts or any(",
    "not isinstance(part, str) or not part or \"\\0\" in part or any(0xD800 <= ord(ch) <= 0xDFFF for ch in part)",
    "if candidate == root_resolved:",
    "return None",
    "if os.path.commonpath((str(root_resolved), str(candidate))) != str(root_resolved):",
), observable_rows(
    computed_rows(bool_items(5), _be_storage_safe_child_path),
    _be_storage_safe_child_path,
    ("allow-empty-parts", "allow-bad-part", "allow-nul-surrogate", "allow-root-eq", "allow-escape"),
), _be_storage_safe_child_path, ("allow-empty-parts", "allow-bad-part", "allow-nul-surrogate", "allow-root-eq", "allow-escape"))


# ==============================================================================
# 18. backend/app/knowledge/service.py
# ==============================================================================

def _be_knowledge_list_docs_bounds(state, fault):
    room_id_storable, limit_exact_int, limit_ge_1, offset_exact_int, offset_ge_0 = state
    if not room_id_storable and fault != "skip-room-id":
        return "empty_false"
    if (not limit_exact_int or not limit_ge_1) and fault != "skip-limit":
        return "value_error"
    if (not offset_exact_int or not offset_ge_0) and fault != "skip-offset":
        return "value_error"
    return "query_docs"


matrix(KNOWLEDGE_SERVICE, "m146_be_knowledge_list_docs_bounds", (
    "async def list_docs(",
    "if not _is_storable_id(room_id):",
    "return [], False",
    "if type(limit) is not int or limit < 1 or type(offset) is not int or offset < 0:",
    "raise ValueError(\"limit must be >= 1 and offset must be >= 0\")",
), observable_rows(
    computed_rows(bool_items(5), _be_knowledge_list_docs_bounds),
    _be_knowledge_list_docs_bounds,
    ("skip-room-id", "skip-limit", "skip-offset"),
), _be_knowledge_list_docs_bounds, ("skip-room-id", "skip-limit", "skip-offset"))


# ==============================================================================
# 19. backend/app/routines/runner.py
# ==============================================================================

def _be_routines_runner_init_bounds(state, fault):
    timings_not_bool_num_finite, timings_positive, limit_exact_int, limit_in_range, room_storable = state
    if not timings_not_bool_num_finite and fault != "skip-finite":
        return "value_error_timing"
    if not timings_positive and fault != "skip-positive":
        return "value_error_timing"
    if (not limit_exact_int or not limit_in_range) and fault != "skip-limit":
        return "value_error_limit"
    if not room_storable and fault != "skip-room-storable":
        return "load_none"
    return "ready"


matrix(ROUTINES_RUNNER, "m146_be_routines_runner_init_bounds", (
    "class RoutineRunner:",
    "isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value)",
    "if interval <= 0 or pass_timeout <= 0:",
    "if type(discovery_limit) is not int or not 1 <= discovery_limit <= 10000:",
    "raise ValueError(\"Invalid routine runner discovery limit\")",
    "async def _load_room(self, db: AsyncSession, room_id: str) -> Room | None:",
    "if not _is_storable_id(room_id):",
    "return None",
), observable_rows(
    computed_rows(bool_items(5), _be_routines_runner_init_bounds),
    _be_routines_runner_init_bounds,
    ("skip-finite", "skip-positive", "skip-limit", "skip-room-storable"),
), _be_routines_runner_init_bounds, ("skip-finite", "skip-positive", "skip-limit", "skip-room-storable"), gap=4500)


# ==============================================================================
# Secondary fine-grained state matrices (raising coverage to >= 700 unique cases)
# ==============================================================================

def _be_agent_card_url_scheme_matrix(state, fault):
    http_ok, https_ok, empty_netloc, has_ctrl, has_surr, trailing_ws = state
    if has_ctrl and fault != "allow-ctrl":
        return "reject_ctrl"
    if has_surr and fault != "allow-surr":
        return "reject_surr"
    if trailing_ws and fault != "allow-ws":
        return "reject_ws"
    if empty_netloc and fault != "allow-no-host":
        return "reject_host"
    if not (http_ok or https_ok) and fault != "allow-other-scheme":
        return "reject_scheme"
    return "ok"


matrix(AGENT_CARD, "m146_be_agent_card_scheme_matrix", (
    "parsed = urlsplit(public_url)",
    "if parsed.scheme not in (\"http\", \"https\") or not parsed.netloc:",
    "raise ValueError(\"Invalid A2A public URL\")",
), observable_rows(
    computed_rows(bool_items(6), _be_agent_card_url_scheme_matrix),
    _be_agent_card_url_scheme_matrix,
    ("allow-ctrl", "allow-surr", "allow-ws", "allow-no-host", "allow-other-scheme"),
), _be_agent_card_url_scheme_matrix, ("allow-ctrl", "allow-surr", "allow-ws", "allow-no-host", "allow-other-scheme"))


def _be_discovery_dedupe_and_live(state, fault):
    name_ok, cap_none, cap_ok, is_active = state
    if not name_ok and fault != "skip-name-ok":
        return "drop_name"
    if not cap_none and not cap_ok and fault != "skip-cap-ok":
        return "drop_cap"
    return "active" if (is_active or fault == "include-inactive") else "inactive"


matrix(DISCOVERY, "m146_be_discovery_active_filter", (
    "if capability is not None and not _is_storable_id(capability):",
    "stmt = select(AgentCardRecord).where(",
    "AgentCardRecord.is_active == True,",
), observable_rows(
    computed_rows(bool_items(4), _be_discovery_dedupe_and_live),
    _be_discovery_dedupe_and_live,
    ("skip-name-ok", "skip-cap-ok", "include-inactive"),
), _be_discovery_dedupe_and_live, ("skip-name-ok", "skip-cap-ok", "include-inactive"))


def _be_executor_result_text_branches(state, fault):
    is_list, list_non_empty, first_is_dict, text_is_str, is_dict, err_is_str = state
    if is_list and list_non_empty:
        if not first_is_dict:
            return "status_fallback"
        return "text_raw" if (text_is_str or fault == "no-str-text") else "text_str"
    if is_dict:
        return "err_raw" if (err_is_str or fault == "no-str-err") else "err_str"
    return "status_text"


matrix(ROOM_EXECUTOR, "m146_be_executor_result_text_branches", (
    "if isinstance(result_data, list) and result_data:",
    "first = result_data[0] if isinstance(result_data[0], dict) else {}",
    "raw_text = first.get(\"text\", str(task_data.get(\"status\", \"\")))",
    "elif isinstance(result_data, dict):",
    "raw_err = result_data.get(\"error\", str(task_data.get(\"status\", \"\")))",
), observable_rows(
    computed_rows(bool_items(6), _be_executor_result_text_branches),
    _be_executor_result_text_branches,
    ("no-str-text", "no-str-err"),
), _be_executor_result_text_branches, ("no-str-text", "no-str-err"))


def _be_a2a_server_dialogue_limits(state, fault):
    is_post, has_user, bytes_ok, depth_ok, method_clean, id_clean = state
    if not is_post:
        return "ignored"
    if not has_user and fault != "bypass-auth":
        return "401"
    if not bytes_ok and fault != "skip-bytes":
        return "413"
    if not depth_ok and fault != "skip-depth":
        return "400_depth"
    if not method_clean and fault != "skip-method":
        return "422_method"
    if not id_clean and fault != "skip-id":
        return "422_id"
    return "dispatch"


matrix(A2A_SERVER, "m146_be_a2a_server_dialogue_limits", (
    "DIALOGUE_RPC_MAX_BYTES = 65536",
    "DIALOGUE_RPC_MAX_JSON_DEPTH = 32",
    "@router.post(\"/dialogue-rpc\")",
    "async def handle_dialogue_jsonrpc(raw_request: Request, current_user: User = Depends(get_current_user)):",
), observable_rows(
    computed_rows(bool_items(6), _be_a2a_server_dialogue_limits),
    _be_a2a_server_dialogue_limits,
    ("bypass-auth", "skip-bytes", "skip-depth", "skip-method", "skip-id"),
), _be_a2a_server_dialogue_limits, ("bypass-auth", "skip-bytes", "skip-depth", "skip-method", "skip-id"))


def _be_sse_sweeper_bounds_detail(state, fault):
    is_bool, is_int_float, is_nan, is_inf, is_zero_neg, is_over_86400 = state
    if is_bool and fault != "allow-bool":
        return "reject_bool"
    if not is_int_float and fault != "allow-type":
        return "reject_type"
    if (is_nan or is_inf) and fault != "allow-nonfinite":
        return "reject_nonfinite"
    if is_zero_neg and fault != "allow-nonpos":
        return "reject_nonpos"
    if is_over_86400 and fault != "allow-huge":
        return "reject_huge"
    return "accept"


matrix(SSE_SWEEPER, "m146_be_sse_sweeper_bounds_detail", (
    "def __init__(self, sessions, interval=10.0):",
    "not math.isfinite(interval)",
    "interval > 86400",
    "self.policy = SSEGlobalQuota()",
), observable_rows(
    computed_rows(bool_items(6), _be_sse_sweeper_bounds_detail),
    _be_sse_sweeper_bounds_detail,
    ("allow-bool", "allow-type", "allow-nonfinite", "allow-nonpos", "allow-huge"),
), _be_sse_sweeper_bounds_detail, ("allow-bool", "allow-type", "allow-nonfinite", "allow-nonpos", "allow-huge"))


def _be_workstream_codec_parse_errors(state, fault):
    wire_ok, type_ok, val_ok, utf8_ok, json_ok, no_rec = state
    if not wire_ok and fault != "skip-wire":
        return "none"
    if not type_ok:
        return "none"
    if not val_ok:
        return "none"
    if not utf8_ok:
        return "none"
    if not json_ok:
        return "none"
    if not no_rec and fault != "bubble-rec":
        return "none"
    return "record"


matrix(WORKSTREAM_CODEC, "m146_be_workstream_codec_parse_errors", (
    "def _parse_stored(raw: object, seat_id: str) -> WorkstreamMetadataRecord | None:",
    "return _record_from_wire(_StoredWire.model_validate(data))",
    "except (TypeError, ValueError, UnicodeDecodeError, json.JSONDecodeError):",
    "except RecursionError:",
), observable_rows(
    computed_rows(bool_items(6), _be_workstream_codec_parse_errors),
    _be_workstream_codec_parse_errors,
    ("skip-wire", "bubble-rec"),
), _be_workstream_codec_parse_errors, ("skip-wire", "bubble-rec"))


def _be_workstream_proj_edge_cases(state, fault):
    is_bool, is_int, is_neg, is_overflow, is_oserror = state
    if is_bool and fault != "allow-bool":
        return "invalid_ns"
    if not is_int and fault != "allow-type":
        return "invalid_ns"
    if is_neg and fault != "allow-neg":
        return "invalid_ns"
    if (is_overflow or is_oserror) and fault != "bubble-os":
        return "out_of_range"
    return "utc_iso"


matrix(WORKSTREAM_PROJ, "m146_be_workstream_proj_edge_cases", (
    "def internal_work_state(state: PublicWorkState) -> work_state_store.WorkState:",
    "def _iso_ns(value_ns: int) -> str:",
    "datetime.fromtimestamp(value_ns / 1_000_000_000, timezone.utc).isoformat()",
), observable_rows(
    computed_rows(bool_items(5), _be_workstream_proj_edge_cases),
    _be_workstream_proj_edge_cases,
    ("allow-bool", "allow-type", "allow-neg", "bubble-os"),
), _be_workstream_proj_edge_cases, ("allow-bool", "allow-type", "allow-neg", "bubble-os"))


def _be_agent_service_pagination_detail(state, fault):
    offset_is_bool, offset_neg, limit_present, limit_is_bool, limit_zero_neg, id_clean = state
    if (offset_is_bool or offset_neg) and fault != "skip-offset":
        return "bad_offset"
    if limit_present and (limit_is_bool or limit_zero_neg) and fault != "skip-limit":
        return "bad_limit"
    if not id_clean and fault != "skip-id":
        return "no_agent"
    return "ok"


matrix(AGENT_SERVICE, "m146_be_agent_service_pagination_detail", (
    "async def list_agents(",
    "if type(offset) is not int or offset < 0:",
    "if limit is not None and (type(limit) is not int or limit < 1):",
    "AgentCardRecord.is_active.desc(),",
    "AgentCardRecord.last_seen_at.desc().nullslast(),",
), observable_rows(
    computed_rows(bool_items(6), _be_agent_service_pagination_detail),
    _be_agent_service_pagination_detail,
    ("skip-offset", "skip-limit", "skip-id"),
), _be_agent_service_pagination_detail, ("skip-offset", "skip-limit", "skip-id"))


def _be_ws_cancel_room_checks(state, fault):
    room_ok, room_active, is_pg, actor_ok, perm_ok, task_ok = state
    if not room_ok and fault != "skip-room":
        return "denied"
    if not room_active and fault != "skip-active":
        return "denied"
    if not (actor_ok and perm_ok and task_ok):
        return "denied"
    return "cancel_pg" if is_pg else "cancel_other"


matrix(WS_HANDLER, "m146_be_ws_cancel_room_checks", (
    "async def cancel_task_for_authorized_room(room_id: str, actor_user_id: str, task_id: str) -> dict:",
    "if db.get_bind().dialect.name == \"postgresql\":",
    ".with_for_update().execution_options(populate_existing=True)",
    "room = await db.get(Room, room_id, populate_existing=True)",
    "if not (room and room.is_active",
), observable_rows(
    computed_rows(bool_items(6), _be_ws_cancel_room_checks),
    _be_ws_cancel_room_checks,
    ("skip-room", "skip-active"),
), _be_ws_cancel_room_checks, ("skip-room", "skip-active"))


def _be_storage_temp_suffix_safety(state, fault):
    non_empty, not_dot, not_dotdot, no_slash, no_backslash, no_nul, no_surr = state
    if not non_empty and fault != "allow-empty":
        return "unsafe"
    if (not not_dot or not not_dotdot) and fault != "allow-dots":
        return "unsafe"
    if (not no_slash or not no_backslash) and fault != "allow-sep":
        return "unsafe"
    if (not no_nul or not no_surr) and fault != "allow-ctrl":
        return "unsafe"
    return "safe"


matrix(STORAGE, "m146_be_storage_temp_suffix_safety", (
    "def _is_safe_temp_suffix(suffix: str) -> bool:",
    "bool(suffix) and suffix not in (\".\", \"..\")",
    "and \"/\" not in suffix and \"\\\\\" not in suffix and \"\\0\" not in suffix",
    "and not any(0xD800 <= ord(ch) <= 0xDFFF for ch in suffix)",
), observable_rows(
    computed_rows(bool_items(7), _be_storage_temp_suffix_safety),
    _be_storage_temp_suffix_safety,
    ("allow-empty", "allow-dots", "allow-sep", "allow-ctrl"),
), _be_storage_temp_suffix_safety, ("allow-empty", "allow-dots", "allow-sep", "allow-ctrl"))


def _be_routines_runner_timings_detail(state, fault):
    interval_bool, interval_finite, interval_pos, timeout_bool, timeout_finite, timeout_pos = state
    if (interval_bool or not interval_finite or not interval_pos) and fault != "skip-interval":
        return "reject"
    if (timeout_bool or not timeout_finite or not timeout_pos) and fault != "skip-timeout":
        return "reject"
    return "accept"


matrix(ROUTINES_RUNNER, "m146_be_routines_runner_timings_detail", (
    "def __init__(self, session_factory, interval=30.0, pass_timeout=5.0, *, discovery_limit=500):",
    "for value in (interval, pass_timeout)",
    "raise ValueError(\"Positive routine runner timings required\")",
), observable_rows(
    computed_rows(bool_items(6), _be_routines_runner_timings_detail),
    _be_routines_runner_timings_detail,
    ("skip-interval", "skip-timeout"),
), _be_routines_runner_timings_detail, ("skip-interval", "skip-timeout"))


def _be_a2a_routes_task_room_detail(state, fault):
    task_id_valid, task_found, task_has_room, user_in_room, role_ok = state
    if not task_id_valid and fault != "skip-id":
        return "403_invalid_id"
    if not task_found:
        return "403_missing_task"
    if not task_has_room:
        return "403_no_room_id"
    if not (user_in_room and role_ok) and fault != "bypass-perm":
        return "403_denied"
    return "task_and_room"


matrix(A2A_ROUTES, "m146_be_a2a_routes_task_room_detail", (
    "if not _is_storable_id(task_id):",
    "task = await tm.get_task(task_id, expire=False)",
    "task_room_id = task.get(\"room_id\") if task else None",
    "room, perm = await _direct_room_access(task_room_id, current_user, db)",
), observable_rows(
    computed_rows(bool_items(5), _be_a2a_routes_task_room_detail),
    _be_a2a_routes_task_room_detail,
    ("skip-id", "bypass-perm"),
), _be_a2a_routes_task_room_detail, ("skip-id", "bypass-perm"))


def _be_workstream_routes_heartbeat_detail(state, fault):
    room_id_valid, helper_present, user_present, base_write_ok, publish_ok = state
    if not room_id_valid and fault != "skip-room":
        return "403_bad_room"
    if not (helper_present and user_present) and fault != "bypass-actor":
        return "401_actor"
    if not base_write_ok:
        return "fail_base_write"
    return "ok" if publish_ok else "fail_publish"


matrix(WORKSTREAM_ROUTES, "m146_be_workstream_routes_hb_detail", (
    "if not _is_storable_id(room_id):",
    "raise HTTPException(403, \"No access to this room\")",
    "helper, user = await _workstream_actor(credentials, db)",
    "await _write_base_work_state(db, helper, user, room_id, payload)",
), observable_rows(
    computed_rows(bool_items(5), _be_workstream_routes_heartbeat_detail),
    _be_workstream_routes_heartbeat_detail,
    ("skip-room", "bypass-actor"),
), _be_workstream_routes_heartbeat_detail, ("skip-room", "bypass-actor"))


def _be_redis_settings_env_detail(state, fault):
    is_test_mode, has_override, is_ascii, is_digits, ge_zero, le_15 = state
    if not is_test_mode:
        return "base_url"
    if not has_override:
        return "default_db_15"
    if (not is_ascii or not is_digits) and fault != "allow-non-digit":
        return "value_error"
    if (not ge_zero or not le_15) and fault != "allow-range":
        return "value_error"
    return "rewritten_url"


matrix(REDIS_SETTINGS, "m146_be_redis_settings_env_detail", (
    "test_db = os.environ.get(\"MAPR_TEST_REDIS_DB\", \"15\")",
    "if not (test_db.isascii() and test_db.isdigit()) or not 0 <= int(test_db) <= 15:",
    "test_db = str(int(test_db))",
    "parsed = urlsplit(base_url)",
), observable_rows(
    computed_rows(bool_items(6), _be_redis_settings_env_detail),
    _be_redis_settings_env_detail,
    ("allow-non-digit", "allow-range"),
), _be_redis_settings_env_detail, ("allow-non-digit", "allow-range"))


def run_checks(*, mutate: bool = False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
