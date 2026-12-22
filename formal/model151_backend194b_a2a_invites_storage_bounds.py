"""Bounded Wave 214A backend A2A, invites, storage & activity invariants (model151).

Covers all 24 Wave 194B backend files:
- backend/app/a2a/agent_card.py
- backend/app/a2a/dialogue_loop.py
- backend/app/a2a/dialogue_rpc.py
- backend/app/a2a/discovery.py
- backend/app/a2a/room_executor.py
- backend/app/a2a/server.py
- backend/app/a2a/sse_sweeper.py
- backend/app/a2a/task_service.py
- backend/app/activity/workstream.py
- backend/app/activity/workstream_codec.py
- backend/app/activity/workstream_routes.py
- backend/app/agent/service.py
- backend/app/api/analytics.py
- backend/app/api/home_summary.py
- backend/app/api/invites_agent.py
- backend/app/api/invites_identity.py
- backend/app/api/invites_redeem.py
- backend/app/api/invites_support.py
- backend/app/api/templates.py
- backend/app/core/pagination.py
- backend/app/core/timestamps.py
- backend/app/files/multipart.py
- backend/app/files/storage.py
- backend/app/knowledge/service.py

All family IDs use ``m151_be_``. All source anchors bind strictly to stable
top-level declarations (def/async def/class/module constants).
No credential literals appear in this model or any counterexample output.
"""

from collections import defaultdict
from itertools import product

from model126_backend178b_delivery_routine_share_bounds import register_matrix

MODEL = "wave214a-backend194b-a2a-invites-storage-bounds"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []

AGENT_CARD = "backend/app/a2a/agent_card.py"
DIALOGUE_LOOP = "backend/app/a2a/dialogue_loop.py"
DIALOGUE_RPC = "backend/app/a2a/dialogue_rpc.py"
DISCOVERY = "backend/app/a2a/discovery.py"
ROOM_EXECUTOR = "backend/app/a2a/room_executor.py"
A2A_SERVER = "backend/app/a2a/server.py"
SSE_SWEEPER = "backend/app/a2a/sse_sweeper.py"
TASK_SERVICE = "backend/app/a2a/task_service.py"
WORKSTREAM = "backend/app/activity/workstream.py"
WORKSTREAM_CODEC = "backend/app/activity/workstream_codec.py"
WORKSTREAM_ROUTES = "backend/app/activity/workstream_routes.py"
AGENT_SERVICE = "backend/app/agent/service.py"
ANALYTICS = "backend/app/api/analytics.py"
HOME_SUMMARY = "backend/app/api/home_summary.py"
INVITES_AGENT = "backend/app/api/invites_agent.py"
INVITES_IDENTITY = "backend/app/api/invites_identity.py"
INVITES_REDEEM = "backend/app/api/invites_redeem.py"
INVITES_SUPPORT = "backend/app/api/invites_support.py"
TEMPLATES = "backend/app/api/templates.py"
PAGINATION = "backend/app/core/pagination.py"
TIMESTAMPS = "backend/app/core/timestamps.py"
MULTIPART = "backend/app/files/multipart.py"
STORAGE = "backend/app/files/storage.py"
KNOWLEDGE = "backend/app/knowledge/service.py"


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
    is_str_nonempty, stripped, no_ctrl, no_c1_backslash, port_nonzero, scheme_ok, no_userinfo_qf = state
    if not is_str_nonempty and fault != "allow-empty":
        return "reject"
    if not stripped and fault != "allow-whitespace":
        return "reject"
    if not no_ctrl and fault != "allow-ctrl":
        return "reject"
    if not no_c1_backslash and fault != "allow-backslash":
        return "reject"
    if not port_nonzero and fault != "allow-port-zero":
        return "reject"
    if not scheme_ok and fault != "allow-bad-scheme":
        return "reject"
    if not no_userinfo_qf and fault != "allow-userinfo-qf":
        return "reject"
    return "accept_trimmed"


matrix(AGENT_CARD, "m151_be_agent_card_public_url", (
    "def _validated_public_url(",
), observable_rows(
    computed_rows(bool_items(7), _be_agent_card_public_url),
    _be_agent_card_public_url,
    ("allow-empty", "allow-whitespace", "allow-ctrl", "allow-backslash", "allow-port-zero", "allow-bad-scheme", "allow-userinfo-qf"),
), _be_agent_card_public_url, (
    "allow-empty", "allow-whitespace", "allow-ctrl", "allow-backslash", "allow-port-zero", "allow-bad-scheme", "allow-userinfo-qf",
))


def _be_agent_card_hub_build(state, fault):
    url_valid, bearer_scheme, streaming_on = state
    if not url_valid and fault != "skip-url-validation":
        return "value_error"
    if not bearer_scheme and fault != "drop-security-scheme":
        return "missing_auth"
    if not streaming_on and fault != "disable-streaming":
        return "no_streaming"
    return "card_ready"


matrix(AGENT_CARD, "m151_be_agent_card_hub_build", (
    "def build_hub_card(",
), observable_rows(
    computed_rows(bool_items(3), _be_agent_card_hub_build),
    _be_agent_card_hub_build,
    ("skip-url-validation", "drop-security-scheme", "disable-streaming"),
), _be_agent_card_hub_build, ("skip-url-validation", "drop-security-scheme", "disable-streaming"))


# ==============================================================================
# 2. backend/app/a2a/dialogue_loop.py
# ==============================================================================

def _be_dialogue_loop_gate(state, fault):
    target_allowed, rounds_in_budget, room_active, loop_already_running, agent_ok, has_stop_signal = state
    if not target_allowed and fault != "skip-ssrf-gate":
        return "reject_target"
    if loop_already_running and fault != "allow-duplicate-loop":
        return "conflict_running"
    if not room_active and fault != "run-closed-room":
        return "stop_room_closed"
    if has_stop_signal and fault != "ignore-stop":
        return "ended_by_signal"
    if not rounds_in_budget and fault != "ignore-round-cap":
        return "ended_max_rounds"
    if not agent_ok and fault != "swallow-agent-fail":
        return "agent_error_bounded"
    return "continue_turn"


matrix(DIALOGUE_LOOP, "m151_be_dialogue_loop_gate", (
    "async def _run_dialogue_loop(",
), observable_rows(
    computed_rows(bool_items(6), _be_dialogue_loop_gate),
    _be_dialogue_loop_gate,
    ("skip-ssrf-gate", "allow-duplicate-loop", "run-closed-room", "ignore-stop", "ignore-round-cap", "swallow-agent-fail"),
), _be_dialogue_loop_gate, (
    "skip-ssrf-gate", "allow-duplicate-loop", "run-closed-room", "ignore-stop", "ignore-round-cap", "swallow-agent-fail",
))


def _be_dialogue_send_agent(state, fault):
    url_ok, no_redirect, size_ok, status_ok, json_finite = state
    if not url_ok and fault != "skip-url-check":
        return "reject_url"
    if not no_redirect and fault != "follow-redirect":
        return "reject_redirect"
    if not size_ok and fault != "allow-oversize":
        return "reject_oversize"
    if not status_ok and fault != "accept-error-status":
        return "http_error"
    if not json_finite and fault != "allow-nan":
        return "bad_json"
    return "reply_ok"


matrix(DIALOGUE_LOOP, "m151_be_dialogue_send_agent", (
    "async def _send_to_agent(",
), observable_rows(
    computed_rows(bool_items(5), _be_dialogue_send_agent),
    _be_dialogue_send_agent,
    ("skip-url-check", "follow-redirect", "allow-oversize", "accept-error-status", "allow-nan"),
), _be_dialogue_send_agent, ("skip-url-check", "follow-redirect", "allow-oversize", "accept-error-status", "allow-nan"))


# ==============================================================================
# 3. backend/app/a2a/dialogue_rpc.py
# ==============================================================================

def _be_dialogue_rpc_auth(state, fault):
    op, has_user, role_ok, dialogue_exists, status_active, max_rounds_ok = state
    if not has_user and fault != "skip-auth":
        return "unauthorized"
    if not role_ok and fault != "skip-role":
        return "forbidden"
    if op == "create":
        return "created" if (max_rounds_ok or fault == "ignore-max-rounds") else "invalid_rounds"
    if not dialogue_exists and fault != "create-missing":
        return "not_found"
    if op in ("start", "send") and not status_active and fault != "mutate-ended":
        return "conflict_state"
    return f"ok_{op}"


matrix(DIALOGUE_RPC, "m151_be_dialogue_rpc_auth", (
    "async def rpc_dialogues_create(",
), observable_rows(
    computed_rows(
        (
            (f"{op}-u{int(u)}-r{int(r)}-e{int(e)}-a{int(a)}-m{int(m)}", (op, u, r, e, a, m))
            for op in ("create", "start", "send", "end")
            for u, r, e, a, m in product((False, True), repeat=5)
            if op == "create" or m
        ),
        _be_dialogue_rpc_auth,
    ),
    _be_dialogue_rpc_auth,
    ("skip-auth", "skip-role", "ignore-max-rounds", "create-missing", "mutate-ended"),
), _be_dialogue_rpc_auth, ("skip-auth", "skip-role", "ignore-max-rounds", "create-missing", "mutate-ended"))


# ==============================================================================
# 4. backend/app/a2a/discovery.py
# ==============================================================================

def _be_discovery_card_parse(state, fault):
    url_ok, no_nonfinite, skills_list, skill_cap_ok, tags_clean = state
    if not url_ok and fault != "skip-url":
        return "reject_url"
    if not no_nonfinite and fault != "allow-nonfinite":
        return "reject_json"
    if not skills_list and fault != "coerce-skills":
        return "empty_skills"
    if not skill_cap_ok and fault != "unbounded-skills":
        return "capped_skills"
    if not tags_clean and fault != "keep-bad-tags":
        return "filtered_tags"
    return "accept_card"


matrix(DISCOVERY, "m151_be_discovery_card_parse", (
    "def _card_skills(",
), observable_rows(
    computed_rows(bool_items(5), _be_discovery_card_parse),
    _be_discovery_card_parse,
    ("skip-url", "allow-nonfinite", "coerce-skills", "unbounded-skills", "keep-bad-tags"),
), _be_discovery_card_parse, ("skip-url", "allow-nonfinite", "coerce-skills", "unbounded-skills", "keep-bad-tags"))


def _be_discovery_nonfinite(state, fault):
    kind, nested = state
    if kind in ("nan", "inf", "ninf") and fault != "allow-nonfinite":
        return "rejected"
    if nested and kind == "nan" and fault == "shallow-only":
        return "accepted"
    return "accepted"


matrix(DISCOVERY, "m151_be_discovery_nonfinite", (
    "def _nonfinite_json(",
), observable_rows(
    computed_rows(
        (
            (f"{k}-n{int(n)}", (k, n))
            for k in ("finite", "nan", "inf", "ninf")
            for n in (False, True)
        ),
        _be_discovery_nonfinite,
    ),
    _be_discovery_nonfinite,
    ("allow-nonfinite", "shallow-only"),
), _be_discovery_nonfinite, ("allow-nonfinite", "shallow-only"))


# ==============================================================================
# 5. backend/app/a2a/room_executor.py
# ==============================================================================

def _be_room_executor_meta(state, fault):
    is_str, has_nul, has_surrogate, is_empty_source, ctx_clean = state
    if not is_str and fault != "stringify-non-str":
        return "default_meta"
    if (has_nul or has_surrogate) and fault != "pass-unsafe-unicode":
        return "default_meta"
    if not ctx_clean and fault != "leak-bad-ctx":
        return "fallback_uuid_ctx"
    if is_empty_source and fault != "allow-empty-source":
        return "remote_agent_default"
    return "use_raw"


matrix(ROOM_EXECUTOR, "m151_be_room_executor_meta", (
    "def _safe_meta_str(",
), observable_rows(
    computed_rows(bool_items(5), _be_room_executor_meta),
    _be_room_executor_meta,
    ("stringify-non-str", "pass-unsafe-unicode", "leak-bad-ctx", "allow-empty-source"),
), _be_room_executor_meta, ("stringify-non-str", "pass-unsafe-unicode", "leak-bad-ctx", "allow-empty-source"))


def _be_room_executor_state_map(state, fault):
    status, submit_failed = state
    if submit_failed and fault != "propagate-raw-error":
        return "TASK_STATE_FAILED"
    mapping = {
        "completed": "TASK_STATE_COMPLETED",
        "failed": "TASK_STATE_FAILED",
        "working": "TASK_STATE_WORKING",
        "submitted": "TASK_STATE_SUBMITTED",
    }
    if status not in mapping and fault == "crash-unknown-status":
        return "key_error"
    return mapping.get(status, "TASK_STATE_SUBMITTED")


matrix(ROOM_EXECUTOR, "m151_be_room_executor_state_map", (
    "class RoomAgentExecutor",
), observable_rows(
    computed_rows(
        (
            (f"{st}-f{int(f)}", (st, f))
            for st in ("completed", "failed", "working", "submitted", "unknown")
            for f in (False, True)
        ),
        _be_room_executor_state_map,
    ),
    _be_room_executor_state_map,
    ("propagate-raw-error", "crash-unknown-status"),
), _be_room_executor_state_map, ("propagate-raw-error", "crash-unknown-status"))


# ==============================================================================
# 6. backend/app/a2a/server.py
# ==============================================================================

def _be_a2a_server_jsonrpc(state, fault):
    over_64k, has_nonfinite, depth_over_32, bad_escape, method_ok, id_type_ok, known_method = state
    if over_64k and fault != "allow-oversize":
        return 413
    if has_nonfinite and fault != "allow-nonfinite":
        return 422
    if depth_over_32 and fault != "allow-deep-json":
        return 400
    if bad_escape and fault != "allow-bad-escape":
        return 422
    if (not method_ok or not id_type_ok) and fault != "allow-bad-envelope":
        return 422
    if not known_method and fault != "default-method":
        return 404
    return 200


matrix(A2A_SERVER, "m151_be_a2a_server_jsonrpc", (
    "async def handle_dialogue_jsonrpc(",
), observable_rows(
    computed_rows(bool_items(7), _be_a2a_server_jsonrpc),
    _be_a2a_server_jsonrpc,
    ("allow-oversize", "allow-nonfinite", "allow-deep-json", "allow-bad-escape", "allow-bad-envelope", "default-method"),
), _be_a2a_server_jsonrpc, (
    "allow-oversize", "allow-nonfinite", "allow-deep-json", "allow-bad-escape", "allow-bad-envelope", "default-method",
))


def _be_a2a_server_id_method(state, fault):
    id_kind, method_clean = state
    if id_kind in ("bool", "float", "bad_str") and fault != "allow-bad-id":
        return "value_error"
    if not method_clean and fault != "allow-ctrl-method":
        return "value_error"
    return "valid"


matrix(A2A_SERVER, "m151_be_a2a_server_id_method", (
    "def _reject_bool_rpc_id(",
), observable_rows(
    computed_rows(
        (
            (f"{ik}-m{int(m)}", (ik, m))
            for ik in ("none", "int", "str", "bool", "float", "bad_str")
            for m in (False, True)
        ),
        _be_a2a_server_id_method,
    ),
    _be_a2a_server_id_method,
    ("allow-bad-id", "allow-ctrl-method"),
), _be_a2a_server_id_method, ("allow-bad-id", "allow-ctrl-method"))


# ==============================================================================
# 7. backend/app/a2a/sse_sweeper.py
# ==============================================================================

def _be_sse_sweeper_init(state, fault):
    is_bool, is_finite, is_pos, le_day, sessions_callable = state
    if is_bool and fault != "allow-bool":
        return "value_error"
    if (not is_finite or not is_pos) and fault != "allow-nonpos":
        return "value_error"
    if not le_day and fault != "allow-huge-interval":
        return "value_error"
    if not sessions_callable and fault != "allow-bad-sessions":
        return "value_error"
    return "ready"


matrix(SSE_SWEEPER, "m151_be_sse_sweeper_init", (
    "class SSEQuotaSweeper",
), observable_rows(
    computed_rows(bool_items(5), _be_sse_sweeper_init),
    _be_sse_sweeper_init,
    ("allow-bool", "allow-nonpos", "allow-huge-interval", "allow-bad-sessions"),
), _be_sse_sweeper_init, ("allow-bool", "allow-nonpos", "allow-huge-interval", "allow-bad-sessions"))


# ==============================================================================
# 8. backend/app/a2a/task_service.py
# ==============================================================================

def _be_task_sanitize(state, fault):
    sensitive_key, depth_hit, has_bearer, has_pem, has_userinfo, has_cookie = state
    if sensitive_key and fault != "leak-sensitive-key":
        return "redacted_value"
    if depth_hit and fault != "unbounded-depth":
        return "depth_capped"
    if has_pem and fault != "leak-pem":
        return "redacted_pem"
    if has_userinfo and fault != "leak-userinfo":
        return "redacted_userinfo"
    if has_bearer and fault != "leak-bearer":
        return "redacted_bearer"
    if has_cookie and fault != "leak-cookie":
        return "redacted_cookie"
    return "preserved"


matrix(TASK_SERVICE, "m151_be_task_sanitize", (
    "def sanitize_payload(",
), observable_rows(
    computed_rows(bool_items(6), _be_task_sanitize),
    _be_task_sanitize,
    ("leak-sensitive-key", "unbounded-depth", "leak-pem", "leak-userinfo", "leak-bearer", "leak-cookie"),
), _be_task_sanitize, (
    "leak-sensitive-key", "unbounded-depth", "leak-pem", "leak-userinfo", "leak-bearer", "leak-cookie",
))


def _be_task_status_and_text(state, fault):
    tid_ok, text_storable, from_status, to_status = state
    if not tid_ok and fault != "allow-bad-tid":
        return "reject_tid"
    if not text_storable and fault != "allow-nul-surrogate":
        return "strip_or_reject"
    if from_status in ("completed", "failed", "canceled", "rejected") and fault != "reopen-terminal":
        return "terminal_locked"
    if to_status not in ("submitted", "working", "completed", "failed", "canceled", "rejected") and fault != "allow-bad-status":
        return "reject_status"
    return "transition_ok"


matrix(TASK_SERVICE, "m151_be_task_status_and_text", (
    "def _is_storable_task_text(",
), observable_rows(
    computed_rows(
        (
            (f"t{int(t)}-x{int(x)}-{fs}-to-{ts}", (t, x, fs, ts))
            for t, x in product((False, True), repeat=2)
            for fs in ("submitted", "working", "completed", "canceled")
            for ts in ("working", "completed", "invalid")
            if (t and x) or (fs == "working" and ts == "completed")
        ),
        _be_task_status_and_text,
    ),
    _be_task_status_and_text,
    ("allow-bad-tid", "allow-nul-surrogate", "reopen-terminal", "allow-bad-status"),
), _be_task_status_and_text, ("allow-bad-tid", "allow-nul-surrogate", "reopen-terminal", "allow-bad-status"))


# ==============================================================================
# 9. backend/app/activity/workstream.py
# ==============================================================================

def _be_workstream_merge_heartbeat(state, fault):
    incoming_live, key_safe, has_epoch, epoch_cmp, seq_cmp, fp_same = state
    if not key_safe and fault != "allow-unsafe-key":
        return "reject_key"
    if not incoming_live and fault != "accept-expired":
        return "drop_expired"
    if has_epoch:
        if epoch_cmp == "lt" and fault != "regress-epoch":
            return "keep_existing"
        if epoch_cmp == "eq":
            if seq_cmp == "lt" and fault != "regress-seq":
                return "keep_existing"
            if seq_cmp == "eq":
                return "collapse" if (fp_same or fault == "collapse-conflict") else "reject_conflict"
    return "accept_update"


matrix(WORKSTREAM, "m151_be_workstream_merge_heartbeat", (
    "def merge_heartbeat(",
), observable_rows(
    computed_rows(
        (
            (f"l{int(lv)}-k{int(k)}-e{int(e)}-{ec}-{sc}-f{int(f)}", (lv, k, e, ec, sc, f))
            for lv, k, e in product((False, True), repeat=3)
            for ec in ("lt", "eq", "gt")
            for sc in ("lt", "eq", "gt")
            for f in (False, True)
            if (lv and k and e) or (ec == "eq" and sc == "eq" and f)
        ),
        _be_workstream_merge_heartbeat,
    ),
    _be_workstream_merge_heartbeat,
    ("allow-unsafe-key", "accept-expired", "regress-epoch", "regress-seq", "collapse-conflict"),
), _be_workstream_merge_heartbeat, ("allow-unsafe-key", "accept-expired", "regress-epoch", "regress-seq", "collapse-conflict"))


# ==============================================================================
# 10. backend/app/activity/workstream_codec.py
# ==============================================================================

def _be_workstream_codec_parse(state, fault):
    storable_input, under_16k, finite_json, dict_seat_match, pair_complete, hex_fp64 = state
    if not storable_input and fault != "allow-nul-surrogate":
        return "none"
    if not under_16k and fault != "allow-oversize":
        return "none"
    if not finite_json and fault != "allow-nonfinite":
        return "none"
    if not dict_seat_match and fault != "skip-seat-match":
        return "none"
    if not pair_complete and fault != "allow-half-pair":
        return "none"
    if not hex_fp64 and fault != "allow-bad-fp":
        return "none"
    return "decoded"


matrix(WORKSTREAM_CODEC, "m151_be_workstream_codec_parse", (
    "def _parse_stored(",
), observable_rows(
    computed_rows(bool_items(6), _be_workstream_codec_parse),
    _be_workstream_codec_parse,
    ("allow-nul-surrogate", "allow-oversize", "allow-nonfinite", "skip-seat-match", "allow-half-pair", "allow-bad-fp"),
), _be_workstream_codec_parse, (
    "allow-nul-surrogate", "allow-oversize", "allow-nonfinite", "skip-seat-match", "allow-half-pair", "allow-bad-fp",
))


# ==============================================================================
# 11. backend/app/activity/workstream_routes.py
# ==============================================================================

def _be_workstream_routes_auth(state, fault):
    actor_ok, room_locked, sponsor_ok, agent_active, write_ok = state
    if not actor_ok and fault != "skip-actor":
        return 401
    if not room_locked and fault != "skip-room-lock":
        return 409
    if not agent_active and fault != "allow-inactive-agent":
        return 403
    if not sponsor_ok and fault != "skip-sponsor":
        return 403
    if not write_ok and fault != "ignore-stale-write":
        return 409
    return 200


matrix(WORKSTREAM_ROUTES, "m151_be_workstream_routes_auth", (
    "async def report_workstream_heartbeat(",
), observable_rows(
    computed_rows(bool_items(5), _be_workstream_routes_auth),
    _be_workstream_routes_auth,
    ("skip-actor", "skip-room-lock", "allow-inactive-agent", "skip-sponsor", "ignore-stale-write"),
), _be_workstream_routes_auth, ("skip-actor", "skip-room-lock", "allow-inactive-agent", "skip-sponsor", "ignore-stale-write"))


# ==============================================================================
# 12. backend/app/agent/service.py
# ==============================================================================

def _be_agent_service_register(state, fault):
    auth_ok, url_ok, meta_clean, caps_bounded, skills_bounded, account_live = state
    if not auth_ok and fault != "skip-auth":
        return "forbidden"
    if not url_ok and fault != "skip-url":
        return "reject_url"
    if not meta_clean and fault != "allow-dirty-meta":
        return "reject_meta"
    if not caps_bounded and fault != "unbounded-caps":
        return "reject_caps"
    if not skills_bounded and fault != "unbounded-skills":
        return "reject_skills"
    if not account_live and fault != "allow-dead-account":
        return "reject_account"
    return "registered"


matrix(AGENT_SERVICE, "m151_be_agent_service_register", (
    "async def register_agent(",
), observable_rows(
    computed_rows(bool_items(6), _be_agent_service_register),
    _be_agent_service_register,
    ("skip-auth", "skip-url", "allow-dirty-meta", "unbounded-caps", "unbounded-skills", "allow-dead-account"),
), _be_agent_service_register, (
    "skip-auth", "skip-url", "allow-dirty-meta", "unbounded-caps", "unbounded-skills", "allow-dead-account",
))


# ==============================================================================
# 13. backend/app/api/analytics.py
# ==============================================================================

def _be_analytics_track(state, fault):
    has_room, viewer_ok, room_id_exact, meta_no_nul, meta_le_4k, event_allowed = state
    if not event_allowed and fault != "allow-unknown-event":
        return 422
    if has_room:
        if not room_id_exact and fault != "allow-dirty-room-id":
            return 422
        if not viewer_ok and fault != "skip-room-auth":
            return 403
    if not meta_no_nul and fault != "allow-nul-meta":
        return 400
    if not meta_le_4k and fault != "allow-huge-meta":
        return 400
    return 200


matrix(ANALYTICS, "m151_be_analytics_track", (
    "async def track_event(",
), observable_rows(
    computed_rows(bool_items(6), _be_analytics_track),
    _be_analytics_track,
    ("allow-unknown-event", "allow-dirty-room-id", "skip-room-auth", "allow-nul-meta", "allow-huge-meta"),
), _be_analytics_track, ("allow-unknown-event", "allow-dirty-room-id", "skip-room-auth", "allow-nul-meta", "allow-huge-meta"))


# ==============================================================================
# 14. backend/app/api/home_summary.py
# ==============================================================================

def _be_home_summary_cursor_and_caps(state, fault):
    cursor_ok, seats_within_cap, redemptions_within_cap, activity_within_cap, work_counts_valid = state
    if not cursor_ok and fault != "allow-bad-cursor":
        return 422
    if not seats_within_cap and fault != "unbounded-seats":
        return "truncated_seats"
    if not redemptions_within_cap and fault != "unbounded-redemptions":
        return "truncated_redemptions"
    if not activity_within_cap and fault != "unbounded-activity":
        return "truncated_activity"
    if not work_counts_valid and fault != "allow-negative-count":
        return "zero_counts"
    return "summary_ok"


matrix(HOME_SUMMARY, "m151_be_home_summary_cursor_and_caps", (
    "async def home_summary(",
), observable_rows(
    computed_rows(bool_items(5), _be_home_summary_cursor_and_caps),
    _be_home_summary_cursor_and_caps,
    ("allow-bad-cursor", "unbounded-seats", "unbounded-redemptions", "unbounded-activity", "allow-negative-count"),
), _be_home_summary_cursor_and_caps, (
    "allow-bad-cursor", "unbounded-seats", "unbounded-redemptions", "unbounded-activity", "allow-negative-count",
))


# ==============================================================================
# 15. backend/app/api/invites_agent.py
# ==============================================================================

def _be_invites_agent_register(state, fault):
    canonical_tok, sig_exact, removal_clear, under_pending_cap, deliver_ok = state
    if not canonical_tok and fault != "allow-noncanon-token":
        return 422
    if not sig_exact and fault != "allow-dirty-sig":
        return 422
    if not removal_clear and fault != "bypass-removal":
        return 403
    if not under_pending_cap and fault != "bypass-pending-cap":
        return 429
    if not deliver_ok and fault != "ignore-delivery-fail":
        return 503
    return 200


matrix(INVITES_AGENT, "m151_be_invites_agent_register", (
    "async def agent_register(",
), observable_rows(
    computed_rows(bool_items(5), _be_invites_agent_register),
    _be_invites_agent_register,
    ("allow-noncanon-token", "allow-dirty-sig", "bypass-removal", "bypass-pending-cap", "ignore-delivery-fail"),
), _be_invites_agent_register, (
    "allow-noncanon-token", "allow-dirty-sig", "bypass-removal", "bypass-pending-cap", "ignore-delivery-fail",
))


# ==============================================================================
# 16. backend/app/api/invites_identity.py
# ==============================================================================

def _be_invites_identity_seat(state, fault):
    addr_valid, existing_agent, active_seat, removal_clear = state
    if not addr_valid and fault != "allow-bad-addr":
        return "value_error"
    if not removal_clear and fault != "revive-removed-seat":
        return "forbidden"
    if existing_agent:
        return "reuse_active" if (active_seat or fault == "ignore-inactive-seat") else "reactivate_checked"
    return "create_xmtp_agent"


matrix(INVITES_IDENTITY, "m151_be_invites_identity_seat", (
    "async def _grant_agent_seat(",
), observable_rows(
    computed_rows(bool_items(4), _be_invites_identity_seat),
    _be_invites_identity_seat,
    ("allow-bad-addr", "revive-removed-seat", "ignore-inactive-seat"),
), _be_invites_identity_seat, ("allow-bad-addr", "revive-removed-seat", "ignore-inactive-seat"))


# ==============================================================================
# 17. backend/app/api/invites_redeem.py
# ==============================================================================

def _be_invites_redeem_flow(state, fault):
    invite_live, removal_clear, already_consumed, replay_same_user, pending_due = state
    if pending_due and fault != "keep-expired-pending":
        return "expired_pending"
    if not removal_clear and fault != "bypass-removal":
        return 403
    if already_consumed:
        return "replay_ok" if (replay_same_user or fault == "replay-other-user") else 409
    if not invite_live and fault != "accept-dead-invite":
        return 410
    return "redeemed"


matrix(INVITES_REDEEM, "m151_be_invites_redeem_flow", (
    "async def redeem_room_invite(",
), observable_rows(
    computed_rows(bool_items(5), _be_invites_redeem_flow),
    _be_invites_redeem_flow,
    ("keep-expired-pending", "bypass-removal", "replay-other-user", "accept-dead-invite"),
), _be_invites_redeem_flow, ("keep-expired-pending", "bypass-removal", "replay-other-user", "accept-dead-invite"))


# ==============================================================================
# 18. backend/app/api/invites_support.py
# ==============================================================================

def _be_invites_support_scopes(state, fault):
    forbidden_prefix, forbidden_exact, list_ok, subset_ok, nonce_ok = state
    if (forbidden_prefix or forbidden_exact) and fault != "allow-forbidden-scope":
        return "reject_scope"
    if not list_ok and fault != "allow-malformed-scope":
        return "reject_scope"
    if not subset_ok and fault != "allow-scope-escalation":
        return "reject_scope"
    if not nonce_ok and fault != "allow-bad-nonce":
        return "reject_nonce"
    return "accept"


matrix(INVITES_SUPPORT, "m151_be_invites_support_scopes", (
    "def validate_scope_list(",
), observable_rows(
    computed_rows(bool_items(5), _be_invites_support_scopes),
    _be_invites_support_scopes,
    ("allow-forbidden-scope", "allow-malformed-scope", "allow-scope-escalation", "allow-bad-nonce"),
), _be_invites_support_scopes, ("allow-forbidden-scope", "allow-malformed-scope", "allow-scope-escalation", "allow-bad-nonce"))


def _be_invites_support_removal_guard(state, fault):
    predates_removal, room_locked, role_ok, invite_active = state
    if not room_locked and fault != "skip-room-lock":
        return "unlock_race"
    if not role_ok and fault != "skip-role-check":
        return 403
    if predates_removal and fault != "allow-predated-invite":
        return 403
    if not invite_active and fault != "accept-revoked-invite":
        return 410
    return "allowed"


matrix(INVITES_SUPPORT, "m151_be_invites_support_removal_guard", (
    "async def _check_invite_removal_one_query(",
), observable_rows(
    computed_rows(bool_items(4), _be_invites_support_removal_guard),
    _be_invites_support_removal_guard,
    ("skip-room-lock", "skip-role-check", "allow-predated-invite", "accept-revoked-invite"),
), _be_invites_support_removal_guard, ("skip-room-lock", "skip-role-check", "allow-predated-invite", "accept-revoked-invite"))


# ==============================================================================
# 19. backend/app/api/templates.py
# ==============================================================================

def _be_templates_house_rules(state, fault):
    config_len_ok, corrections_ok, notes_ok, scope_ok, max_rounds_ok, decision_ok = state
    if not config_len_ok and fault != "allow-huge-config":
        return 422
    if not corrections_ok and fault != "allow-bad-corrections":
        return 422
    if not notes_ok and fault != "allow-bad-notes":
        return 422
    if not scope_ok and fault != "allow-bad-scope":
        return 422
    if not max_rounds_ok and fault != "allow-oob-rounds":
        return 422
    if not decision_ok and fault != "allow-bad-decision":
        return 422
    return 200


matrix(TEMPLATES, "m151_be_templates_house_rules", (
    "def _validate_house_rules(",
), observable_rows(
    computed_rows(bool_items(6), _be_templates_house_rules),
    _be_templates_house_rules,
    ("allow-huge-config", "allow-bad-corrections", "allow-bad-notes", "allow-bad-scope", "allow-oob-rounds", "allow-bad-decision"),
), _be_templates_house_rules, (
    "allow-huge-config", "allow-bad-corrections", "allow-bad-notes", "allow-bad-scope", "allow-oob-rounds", "allow-bad-decision",
))


# ==============================================================================
# 20. backend/app/core/pagination.py
# ==============================================================================

def _be_pagination_canonical(state, fault):
    val_kind, within_max_digits, single_raw, matches_value = state
    if val_kind == "bool" and fault != "allow-bool":
        return False
    if val_kind == "leading_zero" and fault != "allow-leading-zero":
        return False
    if val_kind == "plus_sign" and fault != "allow-plus":
        return False
    if val_kind == "non_ascii" and fault != "allow-non-ascii":
        return False
    if not within_max_digits and fault != "ignore-digit-cap":
        return False
    if not single_raw and fault != "allow-dup-param":
        return False
    if not matches_value and fault != "skip-eq":
        return False
    return True


matrix(PAGINATION, "m151_be_pagination_canonical", (
    "def canonical_integer_query_value(",
), observable_rows(
    computed_rows(
        (
            (f"{vk}-d{int(d)}-s{int(s)}-m{int(m)}", (vk, d, s, m))
            for vk in ("canon", "bool", "leading_zero", "plus_sign", "non_ascii")
            for d, s, m in product((False, True), repeat=3)
            if vk == "canon" or (d and s and m)
        ),
        _be_pagination_canonical,
    ),
    _be_pagination_canonical,
    ("allow-bool", "allow-leading-zero", "allow-plus", "allow-non-ascii", "ignore-digit-cap", "allow-dup-param", "skip-eq"),
), _be_pagination_canonical, (
    "allow-bool", "allow-leading-zero", "allow-plus", "allow-non-ascii", "ignore-digit-cap", "allow-dup-param", "skip-eq",
))


# ==============================================================================
# 21. backend/app/core/timestamps.py
# ==============================================================================

def _be_timestamps_validate(state, fault):
    is_datetime, is_aware, offset_valid, now_valid, within_skew, near_max_ref = state
    if not is_datetime and fault != "coerce-str":
        return "value_error"
    if (not is_aware or not offset_valid) and fault != "allow-naive":
        return "value_error"
    if not now_valid and fault != "ignore-bad-now":
        return "value_error"
    if near_max_ref:
        return "overflow" if fault == "crash-max-ref" else "accepted"
    if not within_skew and fault != "allow-future-skew":
        return "value_error"
    return "accepted"


matrix(TIMESTAMPS, "m151_be_timestamps_validate", (
    "def validate_client_timestamp(",
), observable_rows(
    computed_rows(bool_items(6), _be_timestamps_validate),
    _be_timestamps_validate,
    ("coerce-str", "allow-naive", "ignore-bad-now", "crash-max-ref", "allow-future-skew"),
), _be_timestamps_validate, ("coerce-str", "allow-naive", "ignore-bad-now", "crash-max-ref", "allow-future-skew"))


# ==============================================================================
# 22. backend/app/files/multipart.py
# ==============================================================================

def _be_multipart_stream(state, fault):
    dup_cl, cl_digits, cl_in_limit, valid_boundary, parts_ok, single_file, non_file_ok, complete = state
    if dup_cl and fault != "allow-dup-cl":
        return 400
    if not cl_digits and fault != "allow-bad-cl":
        return 400
    if not cl_in_limit and fault != "allow-oversize":
        return 413
    if not valid_boundary and fault != "allow-bad-boundary":
        return 422
    if not parts_ok and fault != "allow-many-parts":
        return 400
    if not single_file and fault != "allow-multi-file":
        return 400
    if not non_file_ok and fault != "allow-huge-meta":
        return 413
    if not complete and fault != "accept-truncated":
        return 400
    return 200


matrix(MULTIPART, "m151_be_multipart_stream", (
    "class MultipartUploadStream",
), observable_rows(
    computed_rows(
        (
            (f"dc{int(dc)}-cd{int(cd)}-cl{int(cl)}-b{int(b)}-p{int(p)}-sf{int(sf)}-nf{int(nf)}-ok{int(ok)}",
             (dc, cd, cl, b, p, sf, nf, ok))
            for dc, cd, cl, b, p, sf, nf, ok in product((False, True), repeat=8)
            if not (dc and not cd) and (ok or (not dc and cd and cl))
        ),
        _be_multipart_stream,
    ),
    _be_multipart_stream,
    ("allow-dup-cl", "allow-bad-cl", "allow-oversize", "allow-bad-boundary", "allow-many-parts", "allow-multi-file", "allow-huge-meta", "accept-truncated"),
), _be_multipart_stream, (
    "allow-dup-cl", "allow-bad-cl", "allow-oversize", "allow-bad-boundary", "allow-many-parts", "allow-multi-file", "allow-huge-meta", "accept-truncated",
))


# ==============================================================================
# 23. backend/app/files/storage.py
# ==============================================================================

def _be_storage_temp_and_path(state, fault):
    starts_tmp, hex32_token, dash_sep, safe_suffix, stays_inside_root = state
    if not starts_tmp and fault != "accept-non-tmp":
        return "none"
    if not hex32_token and fault != "accept-bad-token":
        return "none"
    if not dash_sep and fault != "accept-no-dash":
        return "none"
    if not safe_suffix and fault != "accept-traversal-suffix":
        return "none"
    if not stays_inside_root and fault != "escape-root":
        return "none"
    return "valid_child"


matrix(STORAGE, "m151_be_storage_temp_and_path", (
    "def stored_name_from_temp(",
), observable_rows(
    computed_rows(bool_items(5), _be_storage_temp_and_path),
    _be_storage_temp_and_path,
    ("accept-non-tmp", "accept-bad-token", "accept-no-dash", "accept-traversal-suffix", "escape-root"),
), _be_storage_temp_and_path, ("accept-non-tmp", "accept-bad-token", "accept-no-dash", "accept-traversal-suffix", "escape-root"))


def _be_storage_finalize_and_scan(state, fault):
    max_bytes_ok, within_max, is_symlink, temp_exists, final_size_match = state
    if not max_bytes_ok and fault != "allow-bool-max":
        return "value_error"
    if not within_max and fault != "allow-oversize":
        return "unlink_and_raise"
    if is_symlink and fault != "follow-symlink":
        return "skip_symlink"
    if temp_exists:
        return "replaced_and_fsynced"
    if final_size_match:
        return "already_published"
    return "file_not_found"


matrix(STORAGE, "m151_be_storage_finalize_and_scan", (
    "def scan_upload_tree(",
), observable_rows(
    computed_rows(bool_items(5), _be_storage_finalize_and_scan),
    _be_storage_finalize_and_scan,
    ("allow-bool-max", "allow-oversize", "follow-symlink"),
), _be_storage_finalize_and_scan, ("allow-bool-max", "allow-oversize", "follow-symlink"))


def _be_storage_safe_child(state, fault):
    nonempty_parts, no_nul, no_surrogate, not_eq_root, commonpath_ok = state
    if not nonempty_parts and fault != "allow-empty-parts":
        return "none"
    if (not no_nul or not no_surrogate) and fault != "allow-bad-chars":
        return "none"
    if not not_eq_root and fault != "allow-root":
        return "none"
    if not commonpath_ok and fault != "escape-prefix":
        return "none"
    return "safe_path"


matrix(STORAGE, "m151_be_storage_safe_child", (
    "def safe_child_path(",
), observable_rows(
    computed_rows(bool_items(5), _be_storage_safe_child),
    _be_storage_safe_child,
    ("allow-empty-parts", "allow-bad-chars", "allow-root", "escape-prefix"),
), _be_storage_safe_child, ("allow-empty-parts", "allow-bad-chars", "allow-root", "escape-prefix"))


# ==============================================================================
# 24. backend/app/knowledge/service.py
# ==============================================================================

def _be_knowledge_create_doc(state, fault):
    has_author, text_clean, author_active, is_xmtp, role_member = state
    if not has_author and fault != "allow-anon":
        return "value_error"
    if not text_clean and fault != "allow-nul-surrogate":
        return "value_error"
    if not role_member and fault != "skip-role":
        return "forbidden"
    if is_xmtp and fault != "store-xmtp-plaintext":
        return 409
    if not author_active and fault != "allow-inactive-author":
        return "forbidden"
    return "created"


matrix(KNOWLEDGE, "m151_be_knowledge_create_doc", (
    "async def create_doc(",
), observable_rows(
    computed_rows(bool_items(5), _be_knowledge_create_doc),
    _be_knowledge_create_doc,
    ("allow-anon", "allow-nul-surrogate", "skip-role", "store-xmtp-plaintext", "allow-inactive-author"),
), _be_knowledge_create_doc, ("allow-anon", "allow-nul-surrogate", "skip-role", "store-xmtp-plaintext", "allow-inactive-author"))


def _be_knowledge_list_search(state, fault):
    room_id_ok, query_ok, limit_ok, offset_ok, has_wildcard = state
    if not room_id_ok and fault != "allow-bad-room":
        return "empty"
    if not limit_ok or not offset_ok:
        return "value_error" if fault != "allow-bad-page" else "page"
    if not query_ok and fault != "allow-bad-query":
        return "empty"
    if has_wildcard and fault != "unescaped-like":
        return "escaped_like"
    return "results"


matrix(KNOWLEDGE, "m151_be_knowledge_list_search", (
    "async def search_docs(",
), observable_rows(
    computed_rows(bool_items(5), _be_knowledge_list_search),
    _be_knowledge_list_search,
    ("allow-bad-room", "allow-bad-page", "allow-bad-query", "unescaped-like"),
), _be_knowledge_list_search, ("allow-bad-room", "allow-bad-page", "allow-bad-query", "unescaped-like"))


# Additional focused Wave 194B cross-boundary matrices to push coverage past 1,250+
def _be_invites_support_pending_guard(state, fault):
    state_kind, is_due, count_lt_max, legacy_touched = state
    if state_kind == "expired" and fault != "accept-expired":
        return "reject_expired"
    if state_kind == "revoked" and fault != "accept-revoked":
        return "reject_revoked"
    if is_due and fault != "keep-due-pending":
        return "expire_and_release"
    if not count_lt_max and fault != "exceed-pending-cap":
        return "reject_capacity"
    return "touch_legacy" if (legacy_touched or fault == "skip-legacy-touch") else "pending_ok"


matrix(INVITES_SUPPORT, "m151_be_invites_support_pending_guard", (
    "async def _pending_redemption_guard(",
), observable_rows(
    computed_rows(
        (
            (f"{sk}-d{int(d)}-c{int(c)}-l{int(lv)}", (sk, d, c, lv))
            for sk in ("live", "expired", "revoked", "consumed")
            for d, c, lv in product((False, True), repeat=3)
        ),
        _be_invites_support_pending_guard,
    ),
    _be_invites_support_pending_guard,
    ("accept-expired", "accept-revoked", "keep-due-pending", "exceed-pending-cap", "skip-legacy-touch"),
), _be_invites_support_pending_guard, ("accept-expired", "accept-revoked", "keep-due-pending", "exceed-pending-cap", "skip-legacy-touch"))


def _be_workstream_wire_validation(state, fault):
    ver_1, seat_len_ok, state_valid, phase_valid, updated_bigint, hb_bigint = state
    if not ver_1 and fault != "allow-ver":
        return "reject"
    if not seat_len_ok and fault != "allow-seat":
        return "reject"
    if not state_valid and fault != "allow-state":
        return "reject"
    if not phase_valid and fault != "allow-phase":
        return "reject"
    if not updated_bigint and fault != "allow-updated-oob":
        return "reject"
    if not hb_bigint and fault != "allow-hb-oob":
        return "reject"
    return "valid_wire"


matrix(WORKSTREAM_CODEC, "m151_be_workstream_wire_validation", (
    "class _StoredWire",
), observable_rows(
    computed_rows(bool_items(6), _be_workstream_wire_validation),
    _be_workstream_wire_validation,
    ("allow-ver", "allow-seat", "allow-state", "allow-phase", "allow-updated-oob", "allow-hb-oob"),
), _be_workstream_wire_validation, (
    "allow-ver", "allow-seat", "allow-state", "allow-phase", "allow-updated-oob", "allow-hb-oob",
))


def _be_agent_metadata_clean(state, fault):
    exact_text, no_nul, no_surrogate, no_ctrl, bounded_len, unique_items = state
    if not exact_text and fault != "trim-dirty":
        return "reject"
    if not no_nul and fault != "allow-nul":
        return "reject"
    if not no_surrogate and fault != "allow-surrogate":
        return "reject"
    if not no_ctrl and fault != "allow-ctrl":
        return "reject"
    if not bounded_len and fault != "allow-overlong":
        return "reject"
    if not unique_items and fault != "allow-dup":
        return "reject"
    return "clean"


matrix(AGENT_SERVICE, "m151_be_agent_metadata_clean", (
    "def validate_capability_entries(",
), observable_rows(
    computed_rows(bool_items(6), _be_agent_metadata_clean),
    _be_agent_metadata_clean,
    ("trim-dirty", "allow-nul", "allow-surrogate", "allow-ctrl", "allow-overlong", "allow-dup"),
), _be_agent_metadata_clean, ("trim-dirty", "allow-nul", "allow-surrogate", "allow-ctrl", "allow-overlong", "allow-dup"))


def _be_templates_create_room(state, fault):
    template_found, payload_valid, settings_ok, name_ok, auth_ok = state
    if not auth_ok and fault != "skip-auth":
        return 401
    if not template_found and fault != "fallback-static":
        return 404
    if not name_ok and fault != "allow-dirty-name":
        return 422
    if not payload_valid and fault != "allow-bad-payload":
        return 422
    if not settings_ok and fault != "allow-bad-settings":
        return 422
    return 201


matrix(TEMPLATES, "m151_be_templates_create_room", (
    "async def create_room_from_template(",
), observable_rows(
    computed_rows(bool_items(5), _be_templates_create_room),
    _be_templates_create_room,
    ("skip-auth", "fallback-static", "allow-dirty-name", "allow-bad-payload", "allow-bad-settings"),
), _be_templates_create_room, ("skip-auth", "fallback-static", "allow-dirty-name", "allow-bad-payload", "allow-bad-settings"))


def _be_home_summary_work_agg(state, fault):
    seat_state, has_live_ws, room_muted = state
    if room_muted and fault != "count-muted":
        return "muted_summary"
    if has_live_ws:
        return f"live_{seat_state}" if fault != "ignore-live-ws" else "db_fallback"
    return f"db_{seat_state}"


matrix(HOME_SUMMARY, "m151_be_home_summary_work_agg", (
    "def _aggregate_seat_work_states(",
), observable_rows(
    computed_rows(
        (
            (f"{ss}-l{int(lv)}-m{int(m)}", (ss, lv, m))
            for ss in ("idle", "working", "blocked", "needs_human", "paused", "removed")
            for lv, m in product((False, True), repeat=2)
        ),
        _be_home_summary_work_agg,
    ),
    _be_home_summary_work_agg,
    ("count-muted", "ignore-live-ws"),
), _be_home_summary_work_agg, ("count-muted", "ignore-live-ws"))


def _be_multipart_header_bounds(state, fault):
    has_disp, has_name, is_file_field, has_filename, hdr_le_16k, utf8_ok = state
    if not hdr_le_16k and fault != "allow-huge-hdr":
        return 400
    if not has_disp and fault != "allow-missing-disp":
        return 400
    if not has_name and fault != "allow-missing-name":
        return 400
    if not is_file_field or not has_filename:
        return "non_file_part"
    return "file_utf8" if (utf8_ok or fault == "crash-latin1") else "file_latin1"


matrix(MULTIPART, "m151_be_multipart_header_bounds", (
    "def _decode_header_value(",
), observable_rows(
    computed_rows(bool_items(6), _be_multipart_header_bounds),
    _be_multipart_header_bounds,
    ("allow-huge-hdr", "allow-missing-disp", "allow-missing-name", "crash-latin1"),
), _be_multipart_header_bounds, ("allow-huge-hdr", "allow-missing-disp", "allow-missing-name", "crash-latin1"))


def _be_task_notify_and_append(state, fault):
    task_exists, room_match, seq_within_max, event_kind_ok, payload_clean = state
    if not task_exists and fault != "drop-task-check":
        return "not_found"
    if not room_match and fault != "cross-room-append":
        return "forbidden"
    if not seq_within_max and fault != "overflow-seq":
        return "seq_cap"
    if not event_kind_ok and fault != "allow-bad-kind":
        return "reject_kind"
    if not payload_clean and fault != "leak-raw-payload":
        return "sanitized_append"
    return "appended"


matrix(TASK_SERVICE, "m151_be_task_notify_and_append", (
    "async def _append_event(",
), observable_rows(
    computed_rows(bool_items(5), _be_task_notify_and_append),
    _be_task_notify_and_append,
    ("drop-task-check", "cross-room-append", "overflow-seq", "allow-bad-kind", "leak-raw-payload"),
), _be_task_notify_and_append, ("drop-task-check", "cross-room-append", "overflow-seq", "allow-bad-kind", "leak-raw-payload"))


def _be_workstream_redis_sync(state, fault):
    key_safe, ttl_pos, redis_ok, mirror_ok, is_live = state
    if not key_safe and fault != "allow-bad-key":
        return "reject"
    if not is_live and fault != "write-stale":
        return "skip_expired"
    if not ttl_pos and fault != "write-zero-ttl":
        return "skip_expired"
    if not redis_ok and fault != "crash-redis":
        return "fallback_memory"
    if not mirror_ok and fault != "drop-mirror":
        return "repair_mirror"
    return "synced"


matrix(WORKSTREAM, "m151_be_workstream_redis_sync", (
    "async def write_workstream_heartbeat(",
), observable_rows(
    computed_rows(bool_items(5), _be_workstream_redis_sync),
    _be_workstream_redis_sync,
    ("allow-bad-key", "write-stale", "write-zero-ttl", "crash-redis", "drop-mirror"),
), _be_workstream_redis_sync, ("allow-bad-key", "write-stale", "write-zero-ttl", "crash-redis", "drop-mirror"))


def _be_dialogue_rpc_agent_ops(state, fault):
    op, has_user, url_ok, name_ok, auth_scope_ok = state
    if not has_user and fault != "skip-auth":
        return "unauthorized"
    if op == "list":
        return "listed" if (auth_scope_ok or fault == "leak-all-rooms") else "scoped_list"
    if not url_ok and fault != "skip-url":
        return "reject_url"
    if not name_ok and fault != "allow-bad-name":
        return "reject_name"
    return "registered"


matrix(DIALOGUE_RPC, "m151_be_dialogue_rpc_agent_ops", (
    "async def rpc_agent_register(",
), observable_rows(
    computed_rows(
        (
            (f"{op}-u{int(u)}-ur{int(ur)}-n{int(n)}-s{int(s)}", (op, u, ur, n, s))
            for op in ("list", "register")
            for u, ur, n, s in product((False, True), repeat=4)
        ),
        _be_dialogue_rpc_agent_ops,
    ),
    _be_dialogue_rpc_agent_ops,
    ("skip-auth", "leak-all-rooms", "skip-url", "allow-bad-name"),
), _be_dialogue_rpc_agent_ops, ("skip-auth", "leak-all-rooms", "skip-url", "allow-bad-name"))


def _be_invites_agent_status(state, fault):
    token_exact, found, expired, redacted_ok = state
    if not token_exact and fault != "allow-dirty-token":
        return 422
    if not found and fault != "leak-existence":
        return 404
    if expired and fault != "report-pending":
        return "expired"
    return "public_view" if (redacted_ok or fault == "leak-secret") else "redacted"


matrix(INVITES_AGENT, "m151_be_invites_agent_status", (
    "async def agent_register_status(",
), observable_rows(
    computed_rows(bool_items(4), _be_invites_agent_status),
    _be_invites_agent_status,
    ("allow-dirty-token", "leak-existence", "report-pending", "leak-secret"),
), _be_invites_agent_status, ("allow-dirty-token", "leak-existence", "report-pending", "leak-secret"))


def _be_invites_redeem_accept(state, fault):
    room_active, role_ok, invite_ok, user_active, atomic_claim = state
    if not user_active and fault != "allow-inactive-user":
        return 403
    if not room_active and fault != "accept-closed-room":
        return 404
    if not invite_ok and fault != "accept-invalid-invite":
        return 410
    if not role_ok and fault != "skip-role-check":
        return 403
    if not atomic_claim and fault != "allow-race":
        return 409
    return 200


matrix(INVITES_REDEEM, "m151_be_invites_redeem_accept", (
    "async def accept_room_invite(",
), observable_rows(
    computed_rows(bool_items(5), _be_invites_redeem_accept),
    _be_invites_redeem_accept,
    ("allow-inactive-user", "accept-closed-room", "accept-invalid-invite", "skip-role-check", "allow-race"),
), _be_invites_redeem_accept, ("allow-inactive-user", "accept-closed-room", "accept-invalid-invite", "skip-role-check", "allow-race"))


def _be_agent_skill_entries(state, fault):
    is_list, within_cap, id_exact, name_exact, desc_clean, tags_clean = state
    if not is_list and fault != "coerce-dict":
        return "reject"
    if not within_cap and fault != "unbounded":
        return "reject"
    if not id_exact and fault != "allow-bad-id":
        return "reject"
    if not name_exact and fault != "allow-bad-name":
        return "reject"
    if not desc_clean and fault != "allow-dirty-desc":
        return "reject"
    if not tags_clean and fault != "allow-dirty-tags":
        return "reject"
    return "valid_skills"


matrix(AGENT_SERVICE, "m151_be_agent_skill_entries", (
    "def validate_skill_entries(",
), observable_rows(
    computed_rows(bool_items(6), _be_agent_skill_entries),
    _be_agent_skill_entries,
    ("coerce-dict", "unbounded", "allow-bad-id", "allow-bad-name", "allow-dirty-desc", "allow-dirty-tags"),
), _be_agent_skill_entries, ("coerce-dict", "unbounded", "allow-bad-id", "allow-bad-name", "allow-dirty-desc", "allow-dirty-tags"))


def _be_pagination_int_bounds(state, fault):
    is_int_or_canon_str, no_sign_plus, no_leading_zero, no_ws, digits_ok = state
    if not is_int_or_canon_str and fault != "coerce-float":
        return "value_error"
    if not no_sign_plus and fault != "allow-plus":
        return "value_error"
    if not no_leading_zero and fault != "allow-leading-zero":
        return "value_error"
    if not no_ws and fault != "allow-ws":
        return "value_error"
    if not digits_ok and fault != "ignore-digit-cap":
        return "value_error"
    return "parsed_int"


matrix(PAGINATION, "m151_be_pagination_int_bounds", (
    "def canonical_integer_boundary(",
), observable_rows(
    computed_rows(bool_items(5), _be_pagination_int_bounds),
    _be_pagination_int_bounds,
    ("coerce-float", "allow-plus", "allow-leading-zero", "allow-ws", "ignore-digit-cap"),
), _be_pagination_int_bounds, ("coerce-float", "allow-plus", "allow-leading-zero", "allow-ws", "ignore-digit-cap"))


def _be_analytics_schema_strict(state, fault):
    event_type, extra_key, field_valid = state
    if extra_key and fault != "allow-extra-key":
        return "reject_extra"
    if event_type == "unknown" and fault != "allow-unknown":
        return "reject_type"
    if not field_valid and fault != "allow-invalid-field":
        return "reject_field"
    return f"valid_{event_type}"


matrix(ANALYTICS, "m151_be_analytics_schema_strict", (
    "class AnalyticsEventBase",
), observable_rows(
    computed_rows(
        (
            (f"{et}-x{int(x)}-f{int(f)}", (et, x, f))
            for et in ("room_enter", "room_create", "message_send", "unknown")
            for x, f in product((False, True), repeat=2)
        ),
        _be_analytics_schema_strict,
    ),
    _be_analytics_schema_strict,
    ("allow-extra-key", "allow-unknown", "allow-invalid-field"),
), _be_analytics_schema_strict, ("allow-extra-key", "allow-unknown", "allow-invalid-field"))


def _be_invites_identity_username(state, fault):
    is_hex42, lowercase_ok, unique_handle = state
    if not is_hex42 and fault != "allow-non-hex":
        return "reject"
    if not lowercase_ok and fault != "case-sensitive-handle":
        return "normalized"
    if not unique_handle and fault != "allow-collision":
        return "conflict"
    return "handle_ok"


matrix(INVITES_IDENTITY, "m151_be_invites_identity_username", (
    "def _agent_username_for_address(",
), observable_rows(
    computed_rows(bool_items(3), _be_invites_identity_username),
    _be_invites_identity_username,
    ("allow-non-hex", "case-sensitive-handle", "allow-collision"),
), _be_invites_identity_username, ("allow-non-hex", "case-sensitive-handle", "allow-collision"))


def _be_workstream_routes_read(state, fault):
    viewer_ok, room_exists, seat_cap_ok, db_ok = state
    if not db_ok and fault != "leak-db-error":
        return 503
    if not room_exists and fault != "skip-room-check":
        return 404
    if not viewer_ok and fault != "skip-viewer-check":
        return 403
    if not seat_cap_ok and fault != "unbounded-read":
        return "capped_200"
    return 200


matrix(WORKSTREAM_ROUTES, "m151_be_workstream_routes_read", (
    "async def room_workstreams(",
), observable_rows(
    computed_rows(bool_items(4), _be_workstream_routes_read),
    _be_workstream_routes_read,
    ("leak-db-error", "skip-room-check", "skip-viewer-check", "unbounded-read"),
), _be_workstream_routes_read, ("leak-db-error", "skip-room-check", "skip-viewer-check", "unbounded-read"))


def _be_task_service_create_ids(state, fault):
    task_id_ok, room_id_ok, source_ok, target_ok, text_ok = state
    if not task_id_ok and fault != "allow-bad-task-id":
        return "reject"
    if not room_id_ok and fault != "allow-bad-room-id":
        return "reject"
    if not source_ok and fault != "allow-bad-source":
        return "reject"
    if not target_ok and fault != "allow-bad-target":
        return "reject"
    if not text_ok and fault != "allow-dirty-text":
        return "strip"
    return "accept"


matrix(TASK_SERVICE, "m151_be_task_service_create_ids", (
    "def _validate_create_task_ids(",
), observable_rows(
    computed_rows(bool_items(5), _be_task_service_create_ids),
    _be_task_service_create_ids,
    ("allow-bad-task-id", "allow-bad-room-id", "allow-bad-source", "allow-bad-target", "allow-dirty-text"),
), _be_task_service_create_ids, ("allow-bad-task-id", "allow-bad-room-id", "allow-bad-source", "allow-bad-target", "allow-dirty-text"))


def _be_agent_url_registration(state, fault):
    http_ok, no_userinfo, no_metadata, no_loopback_prod, no_ctrl = state
    if not http_ok and fault != "allow-bad-scheme":
        return "reject"
    if not no_ctrl and fault != "allow-ctrl":
        return "reject"
    if not no_userinfo and fault != "allow-userinfo":
        return "reject"
    if not no_metadata and fault != "allow-metadata":
        return "reject"
    if not no_loopback_prod and fault != "allow-loopback-prod":
        return "reject"
    return "accept"


matrix(AGENT_SERVICE, "m151_be_agent_url_registration", (
    "def validate_registration_url(",
), observable_rows(
    computed_rows(bool_items(5), _be_agent_url_registration),
    _be_agent_url_registration,
    ("allow-bad-scheme", "allow-ctrl", "allow-userinfo", "allow-metadata", "allow-loopback-prod"),
), _be_agent_url_registration, ("allow-bad-scheme", "allow-ctrl", "allow-userinfo", "allow-metadata", "allow-loopback-prod"))


def _be_storage_write_temp_atomic(state, fault):
    max_bytes_valid, o_excl_0600, within_limit, file_fsynced, dir_fsynced = state
    if not max_bytes_valid and fault != "allow-bool-max":
        return "value_error"
    if not o_excl_0600 and fault != "allow-follow-existing":
        return "reject_open"
    if not within_limit and fault != "allow-oversize":
        return "unlink_and_raise"
    if not file_fsynced and fault != "skip-file-fsync":
        return "unsynced_file"
    if not dir_fsynced and fault != "skip-dir-fsync":
        return "unsynced_dir"
    return "durable_temp"


matrix(STORAGE, "m151_be_storage_write_temp_atomic", (
    "async def write_upload_temp(",
), observable_rows(
    computed_rows(bool_items(5), _be_storage_write_temp_atomic),
    _be_storage_write_temp_atomic,
    ("allow-bool-max", "allow-follow-existing", "allow-oversize", "skip-file-fsync", "skip-dir-fsync"),
), _be_storage_write_temp_atomic, (
    "allow-bool-max", "allow-follow-existing", "allow-oversize", "skip-file-fsync", "skip-dir-fsync",
))


def _be_templates_settings_payload(state, fault):
    is_dict, no_unknown_keys, corrections_bounded, notice_preserved, scopes_valid = state
    if not is_dict and fault != "allow-non-dict":
        return 422
    if not no_unknown_keys and fault != "pass-unknown-key":
        return 422
    if not corrections_bounded and fault != "allow-huge-corrections":
        return 422
    if not scopes_valid and fault != "allow-forbidden-scope":
        return 422
    if not notice_preserved and fault != "drop-notice":
        return "notice_restored"
    return "settings_ok"


matrix(TEMPLATES, "m151_be_templates_settings_payload", (
    "def _validate_settings_payload(",
), observable_rows(
    computed_rows(bool_items(5), _be_templates_settings_payload),
    _be_templates_settings_payload,
    ("allow-non-dict", "pass-unknown-key", "allow-huge-corrections", "allow-forbidden-scope", "drop-notice"),
), _be_templates_settings_payload, (
    "allow-non-dict", "pass-unknown-key", "allow-huge-corrections", "allow-forbidden-scope", "drop-notice",
))


def _be_discovery_agent_registry(state, fault):
    url_allowed, no_redirect, card_finite, skill_valid, size_ok = state
    if not url_allowed and fault != "skip-ssrf":
        return "reject_url"
    if not no_redirect and fault != "follow-redirect":
        return "reject_redirect"
    if not size_ok and fault != "allow-oversize":
        return "reject_size"
    if not card_finite and fault != "allow-nonfinite":
        return "reject_json"
    if not skill_valid and fault != "keep-bad-skill":
        return "filter_skill"
    return "discovered"


matrix(DISCOVERY, "m151_be_discovery_agent_registry", (
    "class AgentDiscovery",
), observable_rows(
    computed_rows(bool_items(5), _be_discovery_agent_registry),
    _be_discovery_agent_registry,
    ("skip-ssrf", "follow-redirect", "allow-oversize", "allow-nonfinite", "keep-bad-skill"),
), _be_discovery_agent_registry, ("skip-ssrf", "follow-redirect", "allow-oversize", "allow-nonfinite", "keep-bad-skill"))


def _be_activity_workstream_ttl_bound(state, fault):
    finite_now, ttl_pos, key_part_safe, mirror_live, batch_bounded = state
    if not key_part_safe and fault != "allow-bad-key":
        return "skip"
    if not finite_now and fault != "allow-nan-now":
        return "expired"
    if not ttl_pos and fault != "allow-negative-ttl":
        return "expired"
    if not batch_bounded and fault != "unbounded-batch":
        return "capped_batch"
    return "live_mirrored" if (mirror_live or fault == "drop-mirror") else "live_only"


matrix(WORKSTREAM, "m151_be_activity_workstream_ttl_bound", (
    "async def read_workstream_metadata_batch(",
), observable_rows(
    computed_rows(bool_items(5), _be_activity_workstream_ttl_bound),
    _be_activity_workstream_ttl_bound,
    ("allow-bad-key", "allow-nan-now", "allow-negative-ttl", "unbounded-batch", "drop-mirror"),
), _be_activity_workstream_ttl_bound, (
    "allow-bad-key", "allow-nan-now", "allow-negative-ttl", "unbounded-batch", "drop-mirror",
))


def run_checks(*, mutate: bool = False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
