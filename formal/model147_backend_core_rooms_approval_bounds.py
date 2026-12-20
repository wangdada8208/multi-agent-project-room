"""Bounded Wave 210A backend A2A, activity, rooms, invites, permissions & approval invariants (model147).

Anchors only the 18 zero-overlap already-merged backend/app/** files:
- a2a: http_protocol.py, models.py, task_manager.py, task_store.py
- activity: models.py, routes.py, workstream_models.py, workstream_projection.py
- agent: models.py
- api: invites.py, invites_basic.py, permissions.py, room_bootstrap.py, rooms.py, search.py
- approval: models.py, routes.py, service.py

Zero overlap with open PRs or sibling waves. All family IDs use ``m147_be_``.
No credential literals appear in this model or any counterexample output.
"""

from collections import defaultdict
from itertools import product

from model126_backend178b_delivery_routine_share_bounds import register_matrix

MODEL = "wave210a-backend-core-rooms-approval-bounds"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []

A2A_HTTP = "backend/app/a2a/http_protocol.py"
A2A_MODELS = "backend/app/a2a/models.py"
A2A_TASK_MANAGER = "backend/app/a2a/task_manager.py"
A2A_TASK_STORE = "backend/app/a2a/task_store.py"
ACTIVITY_MODELS = "backend/app/activity/models.py"
ACTIVITY_ROUTES = "backend/app/activity/routes.py"
WORKSTREAM_MODELS = "backend/app/activity/workstream_models.py"
WORKSTREAM_PROJ = "backend/app/activity/workstream_projection.py"
AGENT_MODELS = "backend/app/agent/models.py"
API_INVITES = "backend/app/api/invites.py"
API_INVITES_BASIC = "backend/app/api/invites_basic.py"
API_PERMISSIONS = "backend/app/api/permissions.py"
API_ROOM_BOOTSTRAP = "backend/app/api/room_bootstrap.py"
API_ROOMS = "backend/app/api/rooms.py"
API_SEARCH = "backend/app/api/search.py"
APPROVAL_MODELS = "backend/app/approval/models.py"
APPROVAL_ROUTES = "backend/app/approval/routes.py"
APPROVAL_SERVICE = "backend/app/approval/service.py"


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
# 1. backend/app/a2a/http_protocol.py
# ==============================================================================

def _be_a2a_http_jwt_verify(state, fault):
    alg_hs256, no_crit, sig_match, exp_valid, typ_ok, sub_ok = state
    if (not alg_hs256 or not no_crit) and fault != "skip-alg":
        return "http_401"
    if not sig_match and fault != "skip-sig":
        return "http_401"
    if not exp_valid and fault != "skip-exp":
        return "http_401"
    if not sub_ok and fault != "skip-sub":
        return "http_401"
    if not typ_ok and fault != "skip-typ":
        return "http_401"
    return "claims_ok"


matrix(A2A_HTTP, "m147_be_a2a_http_jwt", (
    "if info.get('alg') != 'HS256' or info.get('crit'):",
    "if not hmac.compare_digest(expected, decode(signature)):",
    "if type(expiration) not in (int, float) or not math.isfinite(expiration) or expiration <= time.time():",
    "if not isinstance(claims.get('sub'), str) or not claims['sub']:",
    "if claims.get('typ') not in ('human', 'agent'):",
    "validate_session_claims(claims)",
), observable_rows(
    computed_rows(bool_items(6), _be_a2a_http_jwt_verify),
    _be_a2a_http_jwt_verify,
    ("skip-alg", "skip-sig", "skip-exp", "skip-sub", "skip-typ"),
), _be_a2a_http_jwt_verify, ("skip-alg", "skip-sig", "skip-exp", "skip-sub", "skip-typ"))


def _be_a2a_http_check_send(state, fault):
    is_human_writer, no_task_cont, text_only, no_push, not_xmtp, target_active_nonviewer = state
    if not is_human_writer and fault != "allow-nonwriter":
        return "http_403"
    if not no_task_cont and fault != "allow-cont":
        return "unsupported_op"
    if not text_only and fault != "allow-binary":
        return "content_type_err"
    if not no_push and fault != "allow-push":
        return "push_unsupported"
    if not not_xmtp and fault != "allow-xmtp-plaintext":
        return "http_400_xmtp"
    if not target_active_nonviewer and fault != "allow-bad-target":
        return "http_403"
    return "send_allowed"


matrix(A2A_HTTP, "m147_be_a2a_http_check_send", (
    "if user.user_type != 'human' or role not in ('owner', 'member'):",
    "if msg.task_id:",
    "if any(p.WhichOneof('content') != 'text' for p in msg.parts):",
    "if params.configuration.HasField('task_push_notification_config'):",
    "if room.transport == 'xmtp':",
    "if target_role == 'viewer' or owner_role == 'viewer':",
), observable_rows(
    computed_rows(bool_items(6), _be_a2a_http_check_send),
    _be_a2a_http_check_send,
    ("allow-nonwriter", "allow-cont", "allow-binary", "allow-push", "allow-xmtp-plaintext", "allow-bad-target"),
), _be_a2a_http_check_send, ("allow-nonwriter", "allow-cont", "allow-binary", "allow-push", "allow-xmtp-plaintext", "allow-bad-target"), gap=4000)


def _be_a2a_http_guarded_json(state, fault):
    within_64k, finite_nums, depth_ok, unicode_ok, valid_json, is_dict = state
    if not within_64k and fault != "allow-oversize":
        return "http_413"
    if not finite_nums and fault != "allow-nonfinite":
        return "http_422"
    if not depth_ok and fault != "allow-deep":
        return "http_400"
    if not unicode_ok and fault != "allow-bad-unicode":
        return "http_422"
    if not valid_json and fault != "allow-bad-json":
        return "json_parse_err"
    if not is_dict and fault != "allow-non-dict":
        return "invalid_req_err"
    return "parsed_body"


matrix(A2A_HTTP, "m147_be_a2a_http_guarded_json", (
    "if len(chunks) > 65536:",
    "if json_text_has_nonfinite_number(raw):",
    "if json_depth_exceeded(raw):",
    "if json_text_has_forbidden_escape(raw):",
    "body = json.loads(raw) if raw else {}",
    "if not isinstance(body, dict):",
), observable_rows(
    computed_rows(bool_items(6), _be_a2a_http_guarded_json),
    _be_a2a_http_guarded_json,
    ("allow-oversize", "allow-nonfinite", "allow-deep", "allow-bad-unicode", "allow-bad-json", "allow-non-dict"),
), _be_a2a_http_guarded_json, ("allow-oversize", "allow-nonfinite", "allow-deep", "allow-bad-unicode", "allow-bad-json", "allow-non-dict"))


def _be_a2a_http_bind_compensation(state, fault):
    bind_ok, is_new_task, has_provenance, cancel_ok = state
    if bind_ok:
        return "stream_bound"
    if not has_provenance and fault != "cancel-unknown":
        return "preserve_existing"
    if not is_new_task and fault != "cancel-existing":
        return "preserve_existing"
    if not cancel_ok and fault != "silent-failure":
        return "mark_failed_durable"
    return "compensated_canceled"


matrix(A2A_HTTP, "m147_be_a2a_http_bind_comp", (
    "if is_new_task is None:",
    "is_new_task = False",
    "if not bind_ok:",
    "if is_new_task:",
    "await compensate_bind_failure(task_id)",
), observable_rows(
    computed_rows(bool_items(4), _be_a2a_http_bind_compensation),
    _be_a2a_http_bind_compensation,
    ("cancel-unknown", "cancel-existing", "silent-failure"),
), _be_a2a_http_bind_compensation, ("cancel-unknown", "cancel-existing", "silent-failure"))


def _be_a2a_http_idem_conflict(state, fault):
    has_existing_msg, payload_matches, has_existing_task, target_matches, key_exact = state
    if not key_exact and fault != "truncate-key":
        return "http_400_bad_key"
    if not has_existing_msg:
        return "create_new_msg_task"
    if not payload_matches and fault != "ignore-payload-mismatch":
        return "http_409_payload"
    if has_existing_task:
        if not target_matches and fault != "ignore-target-mismatch":
            return "http_409_target"
        return "replay_existing_task"
    return "attach_task_to_existing_msg"


matrix(A2A_HTTP, "m147_be_a2a_http_idem", (
    "if client_msg_id and not _idempotency_key_is_exact(client_msg_id):",
    "if existing_msg.content != text:",
    "raise HTTPException(409, 'Idempotency conflict: payload mismatch')",
    "if not _target_matches(existing_task.target_agent, target_username, target_id):",
    "raise HTTPException(409, 'Idempotency conflict: target mismatch')",
), observable_rows(
    computed_rows(bool_items(5), _be_a2a_http_idem_conflict),
    _be_a2a_http_idem_conflict,
    ("truncate-key", "ignore-payload-mismatch", "ignore-target-mismatch"),
), _be_a2a_http_idem_conflict, ("truncate-key", "ignore-payload-mismatch", "ignore-target-mismatch"))


# ==============================================================================
# 2. backend/app/a2a/models.py
# ==============================================================================

def _be_a2a_models_schema(state, fault):
    has_task_id, has_seq, has_unique_seq, has_cascade, has_created_iso = state
    if not has_task_id and fault != "drop-task-id":
        return "invalid_schema"
    if not has_seq and fault != "drop-seq":
        return "invalid_schema"
    if not has_unique_seq and fault != "drop-unique":
        return "dup_seq_risk"
    if not has_cascade and fault != "drop-cascade":
        return "orphan_events"
    if not has_created_iso and fault != "skip-iso":
        return "raw_datetime"
    return "valid_audit_model"


matrix(A2A_MODELS, "m147_be_a2a_models_audit", (
    "class A2ATask(Base):",
    "event_seq: Mapped[int] = mapped_column(",
    "class TaskEvent(Base):",
    "UniqueConstraint(\"task_id\", \"event_seq\", name=\"uq_task_event_seq\"),",
    "ForeignKey(\"a2a_tasks.id\", ondelete=\"CASCADE\")",
    "\"created_at\": self.created_at.isoformat() if self.created_at else None,",
), observable_rows(
    computed_rows(bool_items(5), _be_a2a_models_schema),
    _be_a2a_models_schema,
    ("drop-task-id", "drop-seq", "drop-unique", "drop-cascade", "skip-iso"),
), _be_a2a_models_schema, ("drop-task-id", "drop-seq", "drop-unique", "drop-cascade", "skip-iso"), gap=4000)


# ==============================================================================
# 3. backend/app/a2a/task_manager.py
# ==============================================================================

def _be_a2a_tm_complete_cas(state, fault):
    found, canceled_rejected, already_done, failed_rejected = state
    if not found and fault != "ignore-missing":
        return "err_not_found"
    if canceled_rejected and fault != "overwrite-canceled":
        return "discard_late_result"
    if (already_done or failed_rejected) and fault != "overwrite-terminal":
        return "already_finalized"
    return "completed_and_broadcast"


matrix(A2A_TASK_MANAGER, "m147_be_a2a_tm_complete_cas", (
    "async def complete_task(task_id: str, result_data: Any) -> dict:",
    "if not db_task:",
    "if res_code == \"canceled_overridden_rejected\":",
    "if res_code in (\"already_completed\", \"failed_overridden_rejected\"):",
    "await _broadcast_task_update(db_task)",
), observable_rows(
    computed_rows(bool_items(4), _be_a2a_tm_complete_cas),
    _be_a2a_tm_complete_cas,
    ("ignore-missing", "overwrite-canceled", "overwrite-terminal"),
), _be_a2a_tm_complete_cas, ("ignore-missing", "overwrite-canceled", "overwrite-terminal"))


def _be_a2a_tm_broadcast_redaction(state, fault):
    has_room_id, is_hub_transport, batch_present = state
    if not has_room_id and fault != "broadcast-no-room":
        return "skip_broadcast"
    if is_hub_transport and fault != "redact-hub":
        return "full_batch_payload" if batch_present else "full_lookup_payload"
    return "metadata_only_payload"


matrix(A2A_TASK_MANAGER, "m147_be_a2a_tm_broadcast_redact", (
    "def _metadata_only_task_dict(task: A2ATask) -> dict:",
    "payload[\"query\"] = \"\"",
    "payload[\"result\"] = None",
    "async def _broadcast_task_update(task: A2ATask) -> None:",
    "if not task.room_id:",
    "payload = task.to_dict() if transport == \"hub\" else _metadata_only_task_dict(task)",
), observable_rows(
    computed_rows(bool_items(3), _be_a2a_tm_broadcast_redaction),
    _be_a2a_tm_broadcast_redaction,
    ("broadcast-no-room", "redact-hub"),
), _be_a2a_tm_broadcast_redaction, ("broadcast-no-room", "redact-hub"))


def _be_a2a_tm_submit_remote(state, fault):
    route_remote, has_target, target_found, send_ok, status_valid = state
    if not (route_remote and has_target):
        return "local_working"
    if not target_found and fault != "ignore-missing-target":
        return "failed_unavailable"
    if not send_ok and fault != "ignore-send-err":
        return "failed_delivery"
    if not status_valid and fault != "accept-invalid-status":
        return "failed_invalid_status"
    return "remote_status_persisted"


matrix(A2A_TASK_MANAGER, "m147_be_a2a_tm_submit_remote", (
    "if route_remote and target_agent and target_agent != \"local\":",
    "if not target or not target.get(\"url\"):",
    "return await fail_task(tid, error)",
    "if remote_status not in REMOTE_TASK_STATUSES:",
    "return await fail_task(tid, \"Agent endpoint returned an invalid task\")",
), observable_rows(
    computed_rows(bool_items(5), _be_a2a_tm_submit_remote),
    _be_a2a_tm_submit_remote,
    ("ignore-missing-target", "ignore-send-err", "accept-invalid-status"),
), _be_a2a_tm_submit_remote, ("ignore-missing-target", "ignore-send-err", "accept-invalid-status"))


# ==============================================================================
# 4. backend/app/a2a/task_store.py
# ==============================================================================

def _be_a2a_store_decode_token(state, fault):
    len_ok, is_dict, page_exact_int_range, ctx_clean, status_valid = state
    if not len_ok and fault != "skip-len":
        return "reset_page_1"
    if not is_dict and fault != "skip-dict":
        return "reset_page_1"
    if not page_exact_int_range and fault != "allow-bad-page":
        return "reset_page_1"
    if not ctx_clean and fault != "allow-dirty-ctx":
        return "reset_page_1"
    if not status_valid and fault != "allow-bad-status":
        return "reset_page_1"
    return "decoded_cursor"


matrix(A2A_TASK_STORE, "m147_be_a2a_store_token", (
    "def _decode_page_token(raw_token: str) -> tuple[int, str | None, str | None]:",
    "if isinstance(raw_token, str) and raw_token and len(raw_token) <= 2048:",
    "if not isinstance(decoded, dict):",
    "if type(raw_page) is not int or not 1 <= raw_page <= 1_000_000:",
    "if token_context is not None and (len(token_context) > 256 or not metadata_text_is_clean(token_context)):",
    "if token_status is not None and token_status not in _VALID_TOKEN_STATUSES:",
), observable_rows(
    computed_rows(bool_items(5), _be_a2a_store_decode_token),
    _be_a2a_store_decode_token,
    ("skip-len", "skip-dict", "allow-bad-page", "allow-dirty-ctx", "allow-bad-status"),
), _be_a2a_store_decode_token, ("skip-len", "skip-dict", "allow-bad-page", "allow-dirty-ctx", "allow-bad-status"))


def _be_a2a_store_list_window(state, fault):
    limit_ge_1, limit_le_1000, has_extra_row, integrity_race = state
    if integrity_race and fault != "fail-on-race":
        return "converge_on_winner"
    if not limit_ge_1 and fault != "allow-zero-limit":
        return "default_100"
    if not limit_le_1000 and fault != "allow-huge-limit":
        return "cap_1000"
    if has_extra_row and fault != "drop-next-token":
        return "page_with_next_token"
    return "final_page"


matrix(A2A_TASK_STORE, "m147_be_a2a_store_list", (
    "except IntegrityError:",
    "winner = await _server_module().TaskService.get_task(session, task.id)",
    "if limit < 1:",
    "limit = min(limit, 1000)",
    "has_more = len(nxt) > 0",
    "resp.next_page_token = base64.urlsafe_b64encode(",
), observable_rows(
    computed_rows(bool_items(4), _be_a2a_store_list_window),
    _be_a2a_store_list_window,
    ("fail-on-race", "allow-zero-limit", "allow-huge-limit", "drop-next-token"),
), _be_a2a_store_list_window, ("fail-on-race", "allow-zero-limit", "allow-huge-limit", "drop-next-token"), gap=4000)


# ==============================================================================
# 5. backend/app/activity/models.py
# ==============================================================================

def _be_activity_models_same_payload(state, fault):
    room_eq, actor_eq, kind_app_eq, status_subj_eq, seq_eq, utc_eq = state
    if not room_eq and fault != "skip-room":
        return "conflict"
    if not actor_eq and fault != "skip-actor":
        return "conflict"
    if not kind_app_eq and fault != "skip-kind":
        return "conflict"
    if not status_subj_eq and fault != "skip-status":
        return "conflict"
    if not seq_eq and fault != "skip-seq":
        return "conflict"
    if not utc_eq and fault != "skip-utc":
        return "conflict"
    return "idempotent_duplicate"


matrix(ACTIVITY_MODELS, "m147_be_activity_models_idem", (
    "def same_payload(self, other: \"ActivityEvent\") -> bool:",
    "self.room_id == other.room_id",
    "and self.actor_kind == other.actor_kind",
    "and self.kind == other.kind",
    "and self.status == other.status",
    "and self.stream_seq == other.stream_seq",
    "and as_utc(self.created_at) == as_utc(other.created_at)",
), observable_rows(
    computed_rows(bool_items(6), _be_activity_models_same_payload),
    _be_activity_models_same_payload,
    ("skip-room", "skip-actor", "skip-kind", "skip-status", "skip-seq", "skip-utc"),
), _be_activity_models_same_payload, ("skip-room", "skip-actor", "skip-kind", "skip-status", "skip-seq", "skip-utc"))


# ==============================================================================
# 6. backend/app/activity/routes.py
# ==============================================================================

def _be_activity_routes_guards(state, fault):
    is_agent_ok, room_id_clean, limit_canonical, single_window, since_le_until, filters_clean = state
    if not is_agent_ok and fault != "allow-human-agent":
        return "http_403_agent_only"
    if not room_id_clean and fault != "allow-bad-room-id":
        return "http_403_no_access"
    if not limit_canonical and fault != "allow-noncanon-limit":
        return "http_422_pagination"
    if not single_window and fault != "allow-dup-window":
        return "http_422_ambiguous"
    if not since_le_until and fault != "allow-inverted-window":
        return "http_422_time"
    if not filters_clean and fault != "allow-ctrl-filter":
        return "http_422_ctrl"
    return "feed_allowed"


matrix(ACTIVITY_ROUTES, "m147_be_activity_routes_guards", (
    "if user.user_type != \"agent\":",
    "if not room_id or \"\\0\" in room_id or any(0xD800 <= ord(ch) <= 0xDFFF for ch in room_id):",
    "if not canonical_integer_query_value(request.query_params.getlist(\"limit\"), limit):",
    "if any(len(request.query_params.getlist(name)) > 1 for name in (\"since\", \"until\")):",
    "if since is not None and until is not None and since > until:",
    "reject_unicode_control_text(_filter_value, field=_filter_name)",
), observable_rows(
    computed_rows(bool_items(6), _be_activity_routes_guards),
    _be_activity_routes_guards,
    ("allow-human-agent", "allow-bad-room-id", "allow-noncanon-limit", "allow-dup-window", "allow-inverted-window", "allow-ctrl-filter"),
), _be_activity_routes_guards, ("allow-human-agent", "allow-bad-room-id", "allow-noncanon-limit", "allow-dup-window", "allow-inverted-window", "allow-ctrl-filter"), gap=6000)


# ==============================================================================
# 7. backend/app/activity/workstream_models.py
# ==============================================================================

def _be_workstream_secret_scan(state, fault):
    has_jwt, has_bearer, has_api_key, has_helper_secret, has_priv_marker, has_cap_tok = state
    if has_jwt and fault != "skip-jwt":
        return "reject_secret"
    if has_bearer and fault != "skip-bearer":
        return "reject_secret"
    if has_api_key and fault != "skip-api-key":
        return "reject_secret"
    if has_helper_secret and fault != "skip-helper-secret":
        return "reject_secret"
    if has_priv_marker and fault != "skip-priv-marker":
        return "reject_secret"
    if has_cap_tok and fault != "skip-cap-tok":
        return "reject_secret"
    return "clean_text"


matrix(WORKSTREAM_MODELS, "m147_be_workstream_secrets", (
    "def _contains_secret_like_text(value: str) -> bool:",
    "_JWT_RE.search(value)",
    "or _BEARER_RE.search(value)",
    "or _API_KEY_RE.search(value)",
    "or _HELPER_SECRET_RE.search(value)",
    "or _PRIVATE_KEY_RE.search(value)",
    "return any(_looks_like_capability_token(match.group(0)) for match in _CAPABILITY_TOKEN_RE.finditer(value))",
), observable_rows(
    computed_rows(bool_items(6), _be_workstream_secret_scan),
    _be_workstream_secret_scan,
    ("skip-jwt", "skip-bearer", "skip-api-key", "skip-helper-secret", "skip-priv-marker", "skip-cap-tok"),
), _be_workstream_secret_scan, ("skip-jwt", "skip-bearer", "skip-api-key", "skip-helper-secret", "skip-priv-marker", "skip-cap-tok"))


def _be_workstream_compare_candidate(state, fault):
    both_ordered, key_gt, key_lt, ts_lt, ts_eq, fp_eq = state
    if both_ordered:
        if key_gt and fault != "flip-gt":
            return "newer"
        if key_lt and fault != "flip-lt":
            return "stale"
        if fp_eq and fault != "mark-dup-stale":
            return "duplicate"
        return "stale"
    if ts_lt and fault != "accept-old-ts":
        return "stale"
    if ts_eq and fp_eq and fault != "skip-dup":
        return "duplicate"
    return "newer"


matrix(WORKSTREAM_MODELS, "m147_be_workstream_compare", (
    "def _compare_candidate(",
    "if candidate.ordering is not None and current.ordering is not None:",
    "if candidate_key > current_key:",
    "if candidate_key < current_key:",
    "return \"duplicate\" if candidate.fingerprint == current.fingerprint else \"stale\"",
    "if candidate.updated_at < current.updated_at:",
    "if candidate.updated_at == current.updated_at and candidate.fingerprint == current.fingerprint:",
), observable_rows(
    computed_rows(bool_items(6), _be_workstream_compare_candidate),
    _be_workstream_compare_candidate,
    ("flip-gt", "flip-lt", "mark-dup-stale", "accept-old-ts", "skip-dup"),
), _be_workstream_compare_candidate, ("flip-gt", "flip-lt", "mark-dup-stale", "accept-old-ts", "skip-dup"))


# ==============================================================================
# 8. backend/app/activity/workstream_projection.py
# ==============================================================================

def _be_workstream_proj_build(state, fault):
    has_meta, base_needs_review, has_latest_activity, seat_name_secret, seat_name_blank = state
    if seat_name_secret and fault != "leak-seat-secret":
        return "assistant_redacted"
    if seat_name_blank and fault != "emit-blank-name":
        return "assistant_default"
    if has_meta:
        return "meta_plus_max_ts" if has_latest_activity else "meta_ts"
    if base_needs_review and fault != "keep-internal-state":
        return "public_review_fallback"
    return "base_fallback"


matrix(WORKSTREAM_PROJ, "m147_be_workstream_proj_build", (
    "def build_workstream_view(",
    "if metadata is not None:",
    "\"review\" if base_state.work_state == \"needs_review\" else base_state.work_state",
    "if latest_activity_ns is not None:",
    "updated_ns = max(updated_ns, latest_activity_ns)",
    "clean_seat_name = normalize_visible_name(seat_name) or \"Assistant\"",
    "if _contains_secret_like_text(clean_seat_name):",
), observable_rows(
    computed_rows(bool_items(5), _be_workstream_proj_build),
    _be_workstream_proj_build,
    ("leak-seat-secret", "emit-blank-name", "keep-internal-state"),
), _be_workstream_proj_build, ("leak-seat-secret", "emit-blank-name", "keep-internal-state"))


def _be_workstream_proj_priority(state, fault):
    is_blocked, is_review, is_working, valid_iso_ns = state
    if not valid_iso_ns and fault != "allow-neg-ns":
        return "value_error"
    if is_blocked and fault != "demote-blocked":
        return "prio_0"
    if is_review and fault != "demote-review":
        return "prio_1"
    if is_working and fault != "demote-working":
        return "prio_2"
    return "prio_3"


matrix(WORKSTREAM_PROJ, "m147_be_workstream_proj_prio", (
    "def _iso_ns(value_ns: int) -> str:",
    "if isinstance(value_ns, bool) or not isinstance(value_ns, int) or value_ns < 0:",
    "_WORK_STATE_PRIORITY: dict[str, int] = {\"blocked\": 0, \"review\": 1, \"working\": 2, \"idle\": 3}",
    "def sort_workstreams(views: list[AssistantWorkstream]) -> list[AssistantWorkstream]:",
), observable_rows(
    computed_rows(bool_items(4), _be_workstream_proj_priority),
    _be_workstream_proj_priority,
    ("allow-neg-ns", "demote-blocked", "demote-review", "demote-working"),
), _be_workstream_proj_priority, ("allow-neg-ns", "demote-blocked", "demote-review", "demote-working"), gap=4000)


# ==============================================================================
# 9. backend/app/agent/models.py
# ==============================================================================

def _be_agent_models_alias(state, fault):
    exported_in_all, matches_registry_table = state
    if not exported_in_all and fault != "drop-export":
        return "missing_export"
    if not matches_registry_table and fault != "wrong-table":
        return "wrong_alias"
    return "agent_card_alias_ok"


matrix(AGENT_MODELS, "m147_be_agent_models_alias", (
    "from app.models.agent_card import AgentCardRecord",
    "__all__ = [\"AgentCardRecord\"]",
), observable_rows(
    computed_rows(bool_items(2), _be_agent_models_alias),
    _be_agent_models_alias,
    ("drop-export", "wrong-table"),
), _be_agent_models_alias, ("drop-export", "wrong-table"))


# ==============================================================================
# 10. backend/app/api/invites.py
# ==============================================================================

def _be_invites_consume_use(state, fault):
    has_capacity, legacy_ok, not_revoked, not_expired, room_active = state
    if not has_capacity and fault != "skip-capacity":
        return "rowcount_0"
    if not legacy_ok and fault != "skip-legacy":
        return "rowcount_0"
    if not not_revoked and fault != "skip-revoked":
        return "rowcount_0"
    if not not_expired and fault != "skip-expiry":
        return "rowcount_0"
    if not room_active and fault != "skip-room-active":
        return "rowcount_0"
    return "consumed_1"


matrix(API_INVITES, "m147_be_invites_consume", (
    "async def _consume_invite_use(",
    "RoomInvite.use_count < RoomInvite.max_uses,",
    "RoomInvite.used_at.is_(None),",
    "RoomInvite.revoked_at.is_(None),",
    "RoomInvite.expires_at > now,",
    "Room.is_active.is_(True)",
), observable_rows(
    computed_rows(bool_items(5), _be_invites_consume_use),
    _be_invites_consume_use,
    ("skip-capacity", "skip-legacy", "skip-revoked", "skip-expiry", "skip-room-active"),
), _be_invites_consume_use, ("skip-capacity", "skip-legacy", "skip-revoked", "skip-expiry", "skip-room-active"))


def _be_invites_revoke_guards(state, fault):
    ids_storable, found_same_room, not_already_revoked, is_single_used = state
    if not ids_storable and fault != "skip-id-check":
        return "http_404"
    if not found_same_room and fault != "allow-cross-room":
        return "http_404"
    if not not_already_revoked and fault != "double-revoke":
        return "http_409_revoked"
    if is_single_used and fault != "revoke-consumed-single":
        return "http_409_used"
    return "revoked_and_cascaded"


matrix(API_INVITES, "m147_be_invites_revoke", (
    "def _ck(room_id: str, token: str) -> None:",
    "if invite is None or invite.room_id != room_id:",
    "if invite.revoked_at is not None:",
    "if invite.max_uses <= 1 and ((invite.use_count or 0) > 0 or invite.used_at is not None):",
    "RoomInviteRedemption.status == \"pending\",",
    ".values(status=\"revoked\", decided_at=now, deny_reason=\"invite_revoked\")",
), observable_rows(
    computed_rows(bool_items(4), _be_invites_revoke_guards),
    _be_invites_revoke_guards,
    ("skip-id-check", "allow-cross-room", "double-revoke", "revoke-consumed-single"),
), _be_invites_revoke_guards, ("skip-id-check", "allow-cross-room", "double-revoke", "revoke-consumed-single"))


def _be_invites_approve_race(state, fault):
    is_due, is_human, grantee_active, capacity_ok, claim_rowcount_1 = state
    if is_due and fault != "approve-expired":
        return "http_410_expired"
    if is_human and not grantee_active and fault != "burn-slot-dead-user":
        return "deny_before_consume_409"
    if not capacity_ok and fault != "approve-exhausted":
        return "deny_invite_closed_409"
    if not claim_rowcount_1 and fault != "skip-rollback":
        return "rollback_409_or_410"
    return "consumed_human" if is_human else "approved_agent"


matrix(API_INVITES, "m147_be_invites_approve", (
    "async def approve_redemption(",
    "if _pending_redemption_is_due(redemption, now):",
    "if human_grantee is None or not human_grantee.is_active:",
    "if not await _consume_invite_use(",
    "target_status = \"consumed\" if redemption.kind == \"human\" else \"approved\"",
    "if claimed.rowcount != 1:",
    "await db.rollback()",
), observable_rows(
    computed_rows(bool_items(5), _be_invites_approve_race),
    _be_invites_approve_race,
    ("approve-expired", "burn-slot-dead-user", "approve-exhausted", "skip-rollback"),
), _be_invites_approve_race, ("approve-expired", "burn-slot-dead-user", "approve-exhausted", "skip-rollback"), gap=4000)


def _be_invites_status_filter(state, fault):
    room_ok, status_none, status_allowed, token_canon, not_expired = state
    if not room_ok and fault != "skip-room":
        return "perm_denied"
    if not status_none and not status_allowed and fault != "allow-bad-status":
        return "http_422"
    if not token_canon and fault != "skip-token-canon":
        return "http_404"
    if not not_expired and fault != "accept-expired":
        return "http_410"
    return "allowed"


matrix(API_INVITES, "m147_be_invites_guards", (
    "def _check_canonical_tok(token: str) -> None:",
    "if as_utc(invite.expires_at) <= datetime.now(timezone.utc):",
    "if not _is_storable_id(room_id):",
    "if status is not None and (not isinstance(status, str) or status not in _ALLOWED_REDEMPTION_STATUSES):",
    "raise HTTPException(status_code=422, detail=\"Invalid redemption status filter\")",
), observable_rows(
    computed_rows(bool_items(5), _be_invites_status_filter),
    _be_invites_status_filter,
    ("skip-room", "allow-bad-status", "skip-token-canon", "accept-expired"),
), _be_invites_status_filter, ("skip-room", "allow-bad-status", "skip-token-canon", "accept-expired"))


# ==============================================================================
# 11. backend/app/api/invites_basic.py
# ==============================================================================

def _be_invites_basic_info(state, fault):
    canon_tok, not_revoked, not_expired, legacy_used = state
    if not canon_tok and fault != "skip-canon":
        return "http_404"
    if not not_revoked and fault != "skip-revoked":
        return "http_410_revoked"
    if not not_expired and fault != "skip-expired":
        return "http_410_expired"
    if legacy_used and fault != "ignore-legacy-used":
        return "remaining_zero"
    return "info_ok"


matrix(API_INVITES_BASIC, "m147_be_invites_basic_info", (
    "async def get_invite_info(",
    "if not isinstance(token, str) or len(token) > 64 or not nonce_identifier_is_canonical(token):",
    "if invite.revoked_at is not None:",
    "if as_utc(invite.expires_at) <= now:",
    "if max_uses == 1 and invite.used_at is not None and use_count == 0:",
    "\"remaining_uses\": max(max_uses - use_count, 0),",
), observable_rows(
    computed_rows(bool_items(4), _be_invites_basic_info),
    _be_invites_basic_info,
    ("skip-canon", "skip-revoked", "skip-expired", "ignore-legacy-used"),
), _be_invites_basic_info, ("skip-canon", "skip-revoked", "skip-expired", "ignore-legacy-used"))


def _be_invites_basic_nonce(state, fault):
    is_invite_action, invite_exists, room_exists = state
    if is_invite_action:
        if not invite_exists and fault != "issue-missing-invite":
            return "http_404"
        return "nonce_for_invite"
    if not room_exists and fault != "issue-missing-room":
        return "http_404"
    return "nonce_for_room"


matrix(API_INVITES_BASIC, "m147_be_invites_basic_nonce", (
    "async def issue_signature_nonce(",
    "if payload.action in (ACTION_INVITE_REDEEM, ACTION_AGENT_REGISTER):",
    "resource_exists = (await db.get(RoomInvite, payload.resource)) is not None",
    "resource_exists = (await db.get(Room, payload.resource)) is not None",
    "if not resource_exists:",
    "raise HTTPException(status_code=404, detail=\"签名目标不存在\")",
), observable_rows(
    computed_rows(bool_items(3), _be_invites_basic_nonce),
    _be_invites_basic_nonce,
    ("issue-missing-invite", "issue-missing-room"),
), _be_invites_basic_nonce, ("issue-missing-invite", "issue-missing-room"))


# ==============================================================================
# 12. backend/app/api/permissions.py
# ==============================================================================

def _be_perms_confirm_revocation(state, fault):
    bad_id, found_same_room, gen_ok, group_ok, addr_ok, already_revoked = state
    if bad_id and fault != "skip-bad-id":
        return "http_404"
    if not found_same_room and fault != "allow-cross-room":
        return "http_404"
    if (not gen_ok or not group_ok or not addr_ok) and fault != "allow-stale-confirm":
        return "http_409"
    if already_revoked and fault != "overwrite-confirm":
        return "idempotent_ok"
    return "confirmed_revoked"


matrix(API_PERMISSIONS, "m147_be_perms_confirm_rev", (
    "async def confirm_revocation(",
    "if _bad_rev_id(room_id, revocation_id): raise HTTPException(404, \"没有找到这条撤权记录\")",
    "if row is None or row.room_id != room_id:",
    "row.generation != payload.generation",
    "or row.xmtp_group_id != payload.xmtp_group_id",
    "or expected_address != supplied_address",
    "if row.status == \"revoked\":",
), observable_rows(
    computed_rows(bool_items(6), _be_perms_confirm_revocation),
    _be_perms_confirm_revocation,
    ("skip-bad-id", "allow-cross-room", "allow-stale-confirm", "overwrite-confirm"),
), _be_perms_confirm_revocation, ("skip-bad-id", "allow-cross-room", "allow-stale-confirm", "overwrite-confirm"))


def _be_perms_last_owner_and_invite(state, fault):
    is_owner_target, demote_or_remove, owner_count_gt_1, target_active, has_active_rev = state
    if not target_active and not demote_or_remove and fault != "promote-inactive":
        return "http_409_inactive"
    if has_active_rev and fault != "reinvite-revoking":
        return "http_409_revoking"
    if is_owner_target and demote_or_remove and not owner_count_gt_1 and fault != "remove-last-owner":
        return "http_400_last_owner"
    return "transition_allowed"


matrix(API_PERMISSIONS, "m147_be_perms_owner_transition", (
    "def _owner_count_for_transition(room_id: str, target_user_id: str):",
    "async def _reject_inactive_owner_target(db: AsyncSession, user_id: str) -> None:",
    "if await active_revocation_for_room_user(db, room_id, target_user.id) is not None:",
    "if perm.role == \"owner\" and payload.role != \"owner\":",
    "if owner_count <= 1:",
    "raise HTTPException(status_code=400, detail=\"至少需要保留一名房主\")",
), observable_rows(
    computed_rows(bool_items(5), _be_perms_last_owner_and_invite),
    _be_perms_last_owner_and_invite,
    ("promote-inactive", "reinvite-revoking", "remove-last-owner"),
), _be_perms_last_owner_and_invite, ("promote-inactive", "reinvite-revoking", "remove-last-owner"), gap=12000)


def _be_perms_bind_xmtp_addr(state, fault):
    perm_exists, role_ok, nonce_ok, already_bound_diff = state
    if not perm_exists and fault != "resurrect-deleted":
        return "http_404"
    if not role_ok and fault != "skip-role":
        return "http_403"
    if not nonce_ok and fault != "skip-nonce":
        return "nonce_rejected"
    if already_bound_diff and fault != "overwrite-addr":
        return "http_409_diff_addr"
    return "addr_bound"


matrix(API_PERMISSIONS, "m147_be_perms_bind_addr", (
    "async def bind_my_xmtp_address(",
    "if perm is None:",
    "perm = ensure_room_role(room, perm, min_role=\"viewer\")",
    "await require_signed_nonce(db, action=ACTION_BIND_ADDRESS, resource=room_id, address=normalized, nonce=payload.nonce, signature=payload.signature)",
    "if perm.xmtp_address and perm.xmtp_address.lower() != normalized:",
    "await db.rollback(); raise HTTPException(status_code=409, detail=\"已绑定其他地址，请先移出再重邀\")",
), observable_rows(
    computed_rows(bool_items(4), _be_perms_bind_xmtp_addr),
    _be_perms_bind_xmtp_addr,
    ("resurrect-deleted", "skip-role", "skip-nonce", "overwrite-addr"),
), _be_perms_bind_xmtp_addr, ("resurrect-deleted", "skip-role", "skip-nonce", "overwrite-addr"))


# ==============================================================================
# 13. backend/app/api/room_bootstrap.py
# ==============================================================================

def _be_bootstrap_access_and_redaction(state, fault):
    room_id_clean, room_active, has_perm, pending_approval, is_owner, is_xmtp = state
    if not room_id_clean and fault != "skip-id-clean":
        return "http_404"
    if not room_active and fault != "serve-inactive":
        return "http_404"
    if not has_perm:
        if pending_approval and fault != "hide-pending":
            return "http_403_pending"
        return "http_403_denied"
    if is_xmtp and fault != "leak-xmtp-tasks":
        return "owner_redacted" if is_owner else "member_redacted"
    return "owner_full" if is_owner else "member_no_redemptions"


matrix(API_ROOM_BOOTSTRAP, "m147_be_bootstrap_redact", (
    "if not room_id or \"\\0\" in room_id or any(0xD800 <= ord(ch) <= 0xDFFF for ch in room_id):",
    "if room is None or not room.is_active:",
    "if permission is None:",
    "encrypted_transport = room.transport == \"xmtp\"",
    "if role == \"owner\":",
    "\"query\": \"\" if encrypted_transport else row[\"task_query\"],",
    "\"result\": None if encrypted_transport else row[\"task_result\"],",
), observable_rows(
    computed_rows(bool_items(6), _be_bootstrap_access_and_redaction),
    _be_bootstrap_access_and_redaction,
    ("skip-id-clean", "serve-inactive", "hide-pending", "leak-xmtp-tasks"),
), _be_bootstrap_access_and_redaction, ("skip-id-clean", "serve-inactive", "hide-pending", "leak-xmtp-tasks"), gap=12000)


# ==============================================================================
# 14. backend/app/api/rooms.py
# ==============================================================================

def _be_rooms_cursor_decode(state, fault):
    is_list_2, room_id_clean, tz_aware, id_len_ok, no_nul = state
    if not is_list_2 and fault != "skip-shape":
        return "http_422"
    if not room_id_clean and fault != "skip-clean":
        return "http_422"
    if not tz_aware and fault != "allow-naive-tz":
        return "http_422"
    if (not id_len_ok or not no_nul) and fault != "allow-bad-id":
        return "http_422"
    return "cursor_predicate"


matrix(API_ROOMS, "m147_be_rooms_cursor", (
    "def room_page_after(cursor: str | None):",
    "if not isinstance(values, list) or len(values) != 2:",
    "if not metadata_text_is_clean(room_id) or has_invisible_metadata_chars(room_id):",
    "if created_at.tzinfo is None or created_at.utcoffset() is None:",
    "if not isinstance(room_id, str) or not 1 <= len(room_id) <= 36 or \"\\0\" in room_id:",
    "raise HTTPException(422, \"Invalid room cursor\") from None",
), observable_rows(
    computed_rows(bool_items(5), _be_rooms_cursor_decode),
    _be_rooms_cursor_decode,
    ("skip-shape", "skip-clean", "allow-naive-tz", "allow-bad-id"),
), _be_rooms_cursor_decode, ("skip-shape", "skip-clean", "allow-naive-tz", "allow-bad-id"))


def _be_rooms_settings_validate(state, fault):
    json_ok, under_8k, keys_safe, no_plaintext_key, scopes_ok, no_forbidden_tok = state
    if not json_ok and fault != "skip-json":
        return "http_422"
    if not under_8k and fault != "allow-oversize":
        return "http_422"
    if not keys_safe and fault != "allow-unknown-key":
        return "http_422"
    if not no_plaintext_key and fault != "allow-plaintext-key":
        return "http_422"
    if not scopes_ok and fault != "skip-scope-list":
        return "http_422"
    if not no_forbidden_tok and fault != "allow-forbidden-tok":
        return "http_422"
    return "settings_valid"


matrix(API_ROOMS, "m147_be_rooms_settings", (
    "def validate_room_settings_payload(settings: dict) -> dict:",
    "if len(serialized.encode(\"utf-8\")) > _MAX_SETTINGS_BYTES:",
    "_validate_safe_settings_schema(settings, validate_scope_list)",
    "_reject_plaintext_carrier_keys(settings)",
    "validate_scope_list(scoped, field=\"settings scopes\")",
    "_walk_forbidden_settings_tokens(settings, scope_is_forbidden)",
), observable_rows(
    computed_rows(bool_items(6), _be_rooms_settings_validate),
    _be_rooms_settings_validate,
    ("skip-json", "allow-oversize", "allow-unknown-key", "allow-plaintext-key", "skip-scope-list", "allow-forbidden-tok"),
), _be_rooms_settings_validate, ("skip-json", "allow-oversize", "allow-unknown-key", "allow-plaintext-key", "skip-scope-list", "allow-forbidden-tok"))


def _be_rooms_share_guards(state, fault):
    is_create, is_xmtp, creator_active_writer, room_active = state
    if is_create:
        if is_xmtp and fault != "share-xmtp-room":
            return "http_409_no_xmtp_share"
        return "share_created"
    if not creator_active_writer and fault != "serve-revoked-creator":
        return "http_404"
    if not room_active and fault != "serve-closed-room":
        return "http_404"
    if is_xmtp and fault != "leak-xmtp-share":
        return "redacted_empty_share"
    return "hub_messages_share"


matrix(API_ROOMS, "m147_be_rooms_share", (
    "if room.transport == \"xmtp\":",
    "detail=\"加密房间不能生成只读分享链接\",",
    "async def get_shared_room_messages(",
    "if creator_active is not True or not creator_perm or creator_perm.role not in (\"owner\", \"member\"):",
    "if room is None or not room.is_active:",
    "messages = [] if room.transport == \"xmtp\" else await list_messages(db, share.room_id, page=1, limit=100)",
    "\"room_name\": \"Room\" if room.transport == \"xmtp\" else room.name,",
), observable_rows(
    computed_rows(bool_items(4), _be_rooms_share_guards),
    _be_rooms_share_guards,
    ("share-xmtp-room", "serve-revoked-creator", "serve-closed-room", "leak-xmtp-share"),
), _be_rooms_share_guards, ("share-xmtp-room", "serve-revoked-creator", "serve-closed-room", "leak-xmtp-share"), gap=4000)


def _be_rooms_xmtp_binding(state, fault):
    is_xmtp_room, already_bound, matches_req, group_unclaimed, claim_rowcount_1 = state
    if not is_xmtp_room and fault != "bind-hub-room":
        return "http_409_not_xmtp"
    if already_bound:
        if matches_req and fault != "conflict-idempotent":
            return "idempotent_ok"
        return "http_409_conflict"
    if not group_unclaimed and fault != "steal-claimed-group":
        return "http_409_conflict"
    if not claim_rowcount_1 and fault != "skip-reread":
        return "rollback_reread"
    return "bound_ok"


matrix(API_ROOMS, "m147_be_rooms_xmtp_bind", (
    "async def bind_xmtp_group(",
    "if room.transport != \"xmtp\":",
    "if room.xmtp_group_id:",
    "if room.xmtp_group_id == payload.xmtp_group_id:",
    "if not await _xmtp_group_is_unclaimed(db, payload.xmtp_group_id, room_id):",
    "Room.xmtp_group_id.is_(None),",
    "if result.rowcount == 1:",
), observable_rows(
    computed_rows(bool_items(5), _be_rooms_xmtp_binding),
    _be_rooms_xmtp_binding,
    ("bind-hub-room", "conflict-idempotent", "steal-claimed-group", "skip-reread"),
), _be_rooms_xmtp_binding, ("bind-hub-room", "conflict-idempotent", "steal-claimed-group", "skip-reread"))


# ==============================================================================
# 15. backend/app/api/search.py
# ==============================================================================

def _be_search_guards(state, fault):
    room_id_ok, single_q, canon_page, is_xmtp, query_clean = state
    if not room_id_ok and fault != "skip-room-id":
        return "perm_denied"
    if not single_q and fault != "allow-dup-q":
        return "http_422_q"
    if not canon_page and fault != "allow-noncanon-page":
        return "http_422_page"
    if is_xmtp and fault != "search-xmtp":
        return "empty_body_not_on_hub"
    if not query_clean and fault != "allow-dirty-q":
        return "http_422_q"
    return "hub_search_ok"


matrix(API_SEARCH, "m147_be_search_guards", (
    "def _search_query_is_clean(q: str) -> bool:",
    "if not _search_room_id_ok(room_id): raise PermissionDenied(\"No access to this room\")",
    "if len(request.query_params.getlist(\"q\")) != 1:",
    "if room.transport == \"xmtp\":",
    "\"reason\": \"body_not_on_hub\",",
    "if not _search_query_is_clean(q):",
    "escaped = q.replace(\"\\\\\", \"\\\\\\\\\").replace(\"%\", \"\\\\%\").replace(\"_\", \"\\\\_\")",
), observable_rows(
    computed_rows(bool_items(5), _be_search_guards),
    _be_search_guards,
    ("skip-room-id", "allow-dup-q", "allow-noncanon-page", "search-xmtp", "allow-dirty-q"),
), _be_search_guards, ("skip-room-id", "allow-dup-q", "allow-noncanon-page", "search-xmtp", "allow-dirty-q"), gap=4000)


# ==============================================================================
# 16. backend/app/approval/models.py
# ==============================================================================

def _be_approval_models_fields(state, fault):
    has_approval_fk, has_params_hash, has_expires, has_consumed, has_iso = state
    if not has_approval_fk and fault != "drop-fk":
        return "orphan_grant"
    if not has_params_hash and fault != "drop-hash":
        return "unbound_params"
    if not has_expires and fault != "drop-exp":
        return "immortal_grant"
    if not has_consumed and fault != "drop-consumed":
        return "reusable_grant"
    if not has_iso and fault != "skip-iso":
        return "raw_dt"
    return "grant_model_ok"


matrix(APPROVAL_MODELS, "m147_be_approval_models", (
    "class Approval(Base):",
    "class ActionGrant(Base):",
    "ForeignKey(\"approvals.id\", ondelete=\"CASCADE\")",
    "params_hash: Mapped[str] = mapped_column(String(64), nullable=False)",
    "expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)",
    "consumed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)",
), observable_rows(
    computed_rows(bool_items(5), _be_approval_models_fields),
    _be_approval_models_fields,
    ("drop-fk", "drop-hash", "drop-exp", "drop-consumed", "skip-iso"),
), _be_approval_models_fields, ("drop-fk", "drop-hash", "drop-exp", "drop-consumed", "skip-iso"), gap=4000)


# ==============================================================================
# 17. backend/app/approval/routes.py
# ==============================================================================

def _be_approval_routes_create_and_list(state, fault):
    bad_route_id, is_create, is_xmtp, meta_clean, meta_finite, meta_under_4k = state
    if bad_route_id and fault != "skip-bad-id":
        return "http_403"
    if not is_create:
        return "redacted_list" if is_xmtp else "full_list"
    if is_xmtp and fault != "create-xmtp-approval":
        return "http_409_body_not_on_hub"
    if (not meta_clean or not meta_finite or not meta_under_4k) and fault != "allow-bad-meta":
        return "value_error_422"
    return "created_hub_approval"


matrix(APPROVAL_ROUTES, "m147_be_approval_routes", (
    "if json_tree_has_nonfinite_number(value):",
    "if len(serialized.encode(\"utf-8\")) > 4096:",
    "def _approval_response_dict(approval: Approval, room: Room) -> dict:",
    "if _is_bad_route_id(room_id):",
    "if room.transport == \"xmtp\":",
    "raise HTTPException(status_code=409, detail=\"body_not_on_hub\")",
), observable_rows(
    computed_rows(bool_items(6), _be_approval_routes_create_and_list),
    _be_approval_routes_create_and_list,
    ("skip-bad-id", "create-xmtp-approval", "allow-bad-meta"),
), _be_approval_routes_create_and_list, ("skip-bad-id", "create-xmtp-approval", "allow-bad-meta"), gap=4000)


def _be_approval_routes_batch(state, fault):
    high_risk, not_found, perm_denied, transport_conflict, decision_conflict = state
    if high_risk and fault != "allow-high-batch":
        return "http_422_high_risk"
    if not_found and fault != "skip-404":
        return "http_404"
    if perm_denied and fault != "skip-403":
        return "http_403"
    if transport_conflict and fault != "skip-409-xmtp":
        return "http_409"
    if decision_conflict and fault != "skip-409-dec":
        return "http_409"
    return "batch_decided"


matrix(APPROVAL_ROUTES, "m147_be_approval_routes_batch", (
    "async def batch_decide_approvals(",
    "except HighRiskBatchForbidden as exc:",
    "\"code\": \"high_risk_needs_individual_confirm\",",
    "except ApprovalNotFound as exc:",
    "except ApprovalPermissionDenied as exc:",
    "except ApprovalTransportConflict as exc:",
    "except ApprovalDecisionConflict as exc:",
), observable_rows(
    computed_rows(bool_items(5), _be_approval_routes_batch),
    _be_approval_routes_batch,
    ("allow-high-batch", "skip-404", "skip-403", "skip-409-xmtp", "skip-409-dec"),
), _be_approval_routes_batch, ("allow-high-batch", "skip-404", "skip-403", "skip-409-xmtp", "skip-409-dec"))


# ==============================================================================
# 18. backend/app/approval/service.py
# ==============================================================================

def _be_approval_service_decide(state, fault):
    valid_decision, decider_active_human_writer, enforce_hub, is_xmtp, is_pending, same_decision = state
    if not valid_decision and fault != "allow-bad-decision":
        return "value_error"
    if not decider_active_human_writer and fault != "allow-bad-decider":
        return "permission_denied"
    if enforce_hub and is_xmtp and fault != "decide-xmtp-on-hub":
        return "transport_conflict"
    if not is_pending:
        if same_decision and fault != "conflict-idempotent":
            return "idempotent_terminal"
        return "decision_conflict"
    return "cas_claim_and_grant"


matrix(APPROVAL_SERVICE, "m147_be_approval_decide", (
    "if decision not in (\"approved\", \"rejected\"):",
    "and decider and getattr(decider, \"is_active\", True) and decider.user_type == \"human\"",
    "if enforce_hub_transport and room.transport == \"xmtp\":",
    "if approval.status == decision:",
    "raise ApprovalDecisionConflict(",
    ".where(Approval.id == approval.id, Approval.status == \"pending\")",
), observable_rows(
    computed_rows(bool_items(6), _be_approval_service_decide),
    _be_approval_service_decide,
    ("allow-bad-decision", "allow-bad-decider", "decide-xmtp-on-hub", "conflict-idempotent"),
), _be_approval_service_decide, ("allow-bad-decision", "allow-bad-decider", "decide-xmtp-on-hub", "conflict-idempotent"), gap=4000)


def _be_approval_service_verify_grant(state, fault):
    exists, not_consumed, not_expired, scope_match, agent_match, hash_match = state
    if not exists and fault != "skip-exists":
        return "value_error"
    if not not_consumed and fault != "allow-replay":
        return "value_error"
    if not not_expired and fault != "allow-expired":
        return "value_error"
    if not scope_match and fault != "skip-scope":
        return "value_error"
    if not agent_match and fault != "skip-agent":
        return "value_error"
    if not hash_match and fault != "skip-hash":
        return "value_error"
    return "grant_consumed_cas"


matrix(APPROVAL_SERVICE, "m147_be_approval_grant", (
    "async def verify_and_consume_grant(",
    "if grant.consumed_at is not None:",
    "if now > expires_at:",
    "if grant.scope != scope:",
    "if agent_name and grant.granted_to_agent.lower() != agent_name.lower():",
    "if grant.params_hash != expected_hash:",
    "ActionGrant.consumed_at.is_(None),",
    "ActionGrant.expires_at > now,",
), observable_rows(
    computed_rows(bool_items(6), _be_approval_service_verify_grant),
    _be_approval_service_verify_grant,
    ("skip-exists", "allow-replay", "allow-expired", "skip-scope", "skip-agent", "skip-hash"),
), _be_approval_service_verify_grant, ("skip-exists", "allow-replay", "allow-expired", "skip-scope", "skip-agent", "skip-hash"))


def _be_approval_service_decide_batch(state, fault):
    ids_valid, all_exist, no_high_risk, all_items_ok = state
    if not ids_valid and fault != "skip-ids":
        return "value_error"
    if not all_exist and fault != "skip-missing":
        return "not_found"
    if not no_high_risk and fault != "allow-high-risk":
        return "high_risk_forbidden_zero_writes"
    if not all_items_ok and fault != "partial-commit":
        return "rollback_all"
    return "commit_sorted_return_input_order"


matrix(APPROVAL_SERVICE, "m147_be_approval_batch_svc", (
    "async def decide_batch(",
    "if missing:",
    "high_risk_ids = [aid for aid in ordered_ids if risk_by_id.get(aid) == \"high\"]",
    "if high_risk_ids:",
    "process_ids = sorted(ordered_ids, key=lambda aid: (room_by_id[aid], aid))",
    "await db.rollback()",
), observable_rows(
    computed_rows(bool_items(4), _be_approval_service_decide_batch),
    _be_approval_service_decide_batch,
    ("skip-ids", "skip-missing", "allow-high-risk", "partial-commit"),
), _be_approval_service_decide_batch, ("skip-ids", "skip-missing", "allow-high-risk", "partial-commit"), gap=4000)


def _be_approval_service_issue_grant(state, fault):
    not_bool, is_number, is_finite, within_day, params_finite = state
    if (not not_bool or not is_number or not is_finite or not within_day) and fault != "allow-bad-ttl":
        return "value_error"
    if not params_finite and fault != "allow-nan-params":
        return "value_error"
    return "grant_issued"


matrix(APPROVAL_SERVICE, "m147_be_approval_issue_grant", (
    "async def issue_action_grant(",
    "isinstance(expires_in_seconds, bool)",
    "or not isinstance(expires_in_seconds, (int, float))",
    "or not math.isfinite(expires_in_seconds)",
    "or abs(expires_in_seconds) > 86400",
    "p_hash = compute_params_hash(params)",
), observable_rows(
    computed_rows(bool_items(5), _be_approval_service_issue_grant),
    _be_approval_service_issue_grant,
    ("allow-bad-ttl", "allow-nan-params"),
), _be_approval_service_issue_grant, ("allow-bad-ttl", "allow-nan-params"))


def run_checks(*, mutate: bool = False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
