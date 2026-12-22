"""Bounded Wave 190B backend hardening & PG17 SQL slimming contracts (model144).

Anchors only the 16 already-merged backend/app/** files from Wave 190B (504b305)
on origin/main (5199d14). Zero overlap with open PRs or sibling waves.

All family IDs use the unique prefix ``m144_`` to avoid collisions.
"""

from collections import defaultdict
from itertools import product

from model126_backend178b_delivery_routine_share_bounds import register_matrix

MODEL = "wave207a-backend190b-home-invites-a2a-bounds"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []

DIALOGUE_LOOP = "backend/app/a2a/dialogue_loop.py"
TASK_SERVICE = "backend/app/a2a/task_service.py"
ANALYTICS = "backend/app/api/analytics.py"
HOME_SUMMARY = "backend/app/api/home_summary.py"
INVITES = "backend/app/api/invites.py"
INVITES_AGENT = "backend/app/api/invites_agent.py"
INVITES_BASIC = "backend/app/api/invites_basic.py"
INVITES_IDENTITY = "backend/app/api/invites_identity.py"
INVITES_REDEEM = "backend/app/api/invites_redeem.py"
TEMPLATES = "backend/app/api/templates.py"
RATE_LIMIT = "backend/app/auth/rate_limit.py"
RATE_LIMIT_ADAPTERS = "backend/app/auth/rate_limit_adapters.py"
RATE_LIMIT_STATE = "backend/app/auth/rate_limit_state.py"
JSON_BOUNDARY = "backend/app/core/json_boundary.py"
TAGGED_UNION = "backend/app/core/tagged_union.py"
WORK_STATE = "backend/app/helper/work_state.py"


def matrix(path, family, fragments, rows, evaluate, faults, *, gap=2000):
    register_matrix(CHECKS, SOURCE_ANCHORS, path, family, fragments, rows, evaluate, faults, gap=gap)


def observable_rows(rows, evaluate, faults):
    for name, state, expected in rows:
        if any(evaluate(state, fault) != expected for fault in faults):
            yield name, state, expected


def computed_rows(items, evaluate):
    for name, state in items:
        yield name, state, evaluate(state, None)


# ==============================================================================
# 1. backend/app/a2a/dialogue_loop.py
# ==============================================================================

def _dl_agent_name_model(state, fault):
    is_str, nonempty, no_nul, no_surrogate, unique_agent = state
    if (not is_str or not nonempty) and fault != "skip-type-empty":
        return "end_missing"
    if no_nul is False and fault != "skip-nul":
        return "end_missing"
    if no_surrogate is False and fault != "skip-surrogate":
        return "end_missing"
    if not unique_agent and fault != "skip-unique-agent":
        return "end_missing"
    return "run_turn"


DL_NAME_FAULTS = ("skip-type-empty", "skip-nul", "skip-surrogate", "skip-unique-agent")
DL_NAME_ITEMS = [
    (f"s{int(s)}-ne{int(ne)}-nn{int(nn)}-ns{int(ns)}-ua{int(ua)}", (s, ne, nn, ns, ua))
    for s, ne, nn, ns, ua in product((False, True), repeat=5)
]
matrix(DIALOGUE_LOOP, "m144_dl_agent_identity_guard", (
    "not isinstance(agent_name, str)",
    "or not agent_name",
    "or \"\\0\" in agent_name",
    "or any(0xD800 <= ord(ch) <= 0xDFFF for ch in agent_name)",
    "if len(matches) != 1 or matches[0].user_type != \"agent\":",
    "dialogue.update(status=\"ended\", reason=\"agent_identity_missing\", ended_at=_now())",
), observable_rows(computed_rows(DL_NAME_ITEMS, _dl_agent_name_model), _dl_agent_name_model, DL_NAME_FAULTS),
    _dl_agent_name_model, DL_NAME_FAULTS, gap=1400)


def _dl_deadline_persist_model(state, fault):
    active, expired, remaining_pos, persist_code, has_consensus = state
    if not active and fault != "ignore-active":
        return "stop"
    if expired and fault != "ignore-expired":
        return "duration_expired"
    if not remaining_pos and fault != "ignore-remaining":
        return "duration_expired"
    if persist_code != "ok" and fault != "ignore-persist":
        return "encrypted_room" if persist_code == "refused_encrypted" else "persistence_failed"
    if has_consensus and fault != "ignore-consensus":
        return "consensus"
    return "continue"


DL_DP_FAULTS = ("ignore-active", "ignore-expired", "ignore-remaining", "ignore-persist", "ignore-consensus")
DL_DP_ITEMS = [
    (f"a{int(a)}-e{int(e)}-r{int(r)}-p{p}-c{int(c)}", (a, e, r, p, c))
    for a, e, r, p, c in product((False, True), (False, True), (False, True), ("ok", "refused_encrypted", "failed"), (False, True))
]
matrix(DIALOGUE_LOOP, "m144_dl_deadline_and_persist_guard", (
    "if remaining <= 0:",
    "dialogue.update(status=\"expired\", reason=\"duration_expired\", ended_at=_now())",
    "if message_payload.get(\"persistence\"):",
    "reason = \"encrypted_room\" if message_payload[\"persistence\"] == \"refused_encrypted\" else \"persistence_failed\"",
    "if turn_data[\"consensus\"]:",
), observable_rows(computed_rows(DL_DP_ITEMS, _dl_deadline_persist_model), _dl_deadline_persist_model, DL_DP_FAULTS),
    _dl_deadline_persist_model, DL_DP_FAULTS, gap=2500)


def _dl_rpc_run_model(state, fault):
    has_room, has_part, loops_ok, all_part_ok = state
    if not has_room and fault != "skip-room":
        return 400
    if not has_part and fault != "skip-part":
        return 400
    if not loops_ok and fault != "skip-loop-cap":
        return 429
    if not all_part_ok and fault != "skip-part-cap":
        return 400
    return 200


DL_RPC_FAULTS = ("skip-room", "skip-part", "skip-loop-cap", "skip-part-cap")
DL_RPC_ITEMS = [
    (f"r{int(r)}-p{int(p)}-l{int(l)}-ap{int(ap)}", (r, p, l, ap))
    for r, p, l, ap in product((False, True), repeat=4)
]
matrix(DIALOGUE_LOOP, "m144_dl_rpc_capacity_bounds", (
    "if not room_id:",
    "if len(participants) < 1:",
    "if len(RUNNING_LOOPS) >= MAX_RUNNING_LOOPS:",
    "if len(all_participants) > MAX_DIALOGUE_PARTICIPANTS:",
), observable_rows(computed_rows(DL_RPC_ITEMS, _dl_rpc_run_model), _dl_rpc_run_model, DL_RPC_FAULTS),
    _dl_rpc_run_model, DL_RPC_FAULTS, gap=1000)


# ==============================================================================
# 2. backend/app/a2a/task_service.py
# ==============================================================================

def _ts_storable_model(state, fault):
    is_str, nonempty, no_nul, no_surrogate = state
    if not is_str and fault != "skip-str":
        return False
    if not nonempty and fault != "skip-nonempty":
        return False
    if not no_nul and fault != "skip-nul":
        return False
    if not no_surrogate and fault != "skip-surrogate":
        return False
    return True


TS_ST_FAULTS = ("skip-str", "skip-nonempty", "skip-nul", "skip-surrogate")
TS_ST_ITEMS = [
    (f"s{int(s)}-ne{int(ne)}-nn{int(nn)}-ns{int(ns)}", (s, ne, nn, ns))
    for s, ne, nn, ns in product((False, True), repeat=4)
]
matrix(TASK_SERVICE, "m144_ts_ok_tid_storable_text", (
    "def _ok_tid(value: object) -> bool:",
    "return bool(value) and _is_storable_task_text(value)",
    "def _is_storable_task_text(value: object) -> bool:",
    "and \"\\0\" not in value",
    "and not any(0xD800 <= ord(ch) <= 0xDFFF for ch in value)",
), observable_rows(computed_rows(TS_ST_ITEMS, _ts_storable_model), _ts_storable_model, TS_ST_FAULTS),
    _ts_storable_model, TS_ST_FAULTS, gap=500)


def _ts_complete_cas_model(state, fault):
    ok_tid, nonfinite, status = state
    if not ok_tid and fault != "skip-tid":
        return "not_found"
    if status in ("submitted", "working", "input_required", "queued"):
        if nonfinite and fault != "allow-nonfinite":
            return "raise_value_error"
        return "completed"
    if status == "canceled" and fault != "overwrite-canceled":
        return "canceled_overridden_rejected"
    if status == "failed" and fault != "overwrite-failed":
        return "failed_overridden_rejected"
    if status == "completed":
        return "already_completed"
    return "completed"


TS_COMP_FAULTS = ("skip-tid", "allow-nonfinite", "overwrite-canceled", "overwrite-failed")
TS_COMP_ITEMS = [
    (f"t{int(t)}-nf{int(nf)}-{st}", (t, nf, st))
    for t, nf, st in product(
        (False, True),
        (False, True),
        ("submitted", "working", "input_required", "queued", "canceled", "failed", "completed"),
    )
]
matrix(TASK_SERVICE, "m144_ts_complete_cas_and_finite_json", (
    "if not _ok_tid(task_id): return None, None, \"not_found\"",
    "if json_tree_has_nonfinite_number(result_data):",
    "raise ValueError(\"Task result must contain only finite JSON numbers\")",
    "return task, event, \"canceled_overridden_rejected\"",
    "return task, event, \"failed_overridden_rejected\"",
), observable_rows(computed_rows(TS_COMP_ITEMS, _ts_complete_cas_model), _ts_complete_cas_model, TS_COMP_FAULTS),
    _ts_complete_cas_model, TS_COMP_FAULTS, gap=2800)


def _ts_link_approval_model(state, fault):
    status_ok, approval_ok, task_id_ok, current_active = state
    if not status_ok and fault != "skip-status":
        return "raise_status"
    if not approval_ok and fault != "skip-approval-id":
        return "raise_approval_id"
    if not task_id_ok and fault != "skip-task-id":
        return "return_none"
    if not current_active and fault != "overwrite-terminal":
        return "unchanged"
    return "linked"


TS_LA_FAULTS = ("skip-status", "skip-approval-id", "skip-task-id", "overwrite-terminal")
TS_LA_ITEMS = [
    (f"st{int(st)}-ap{int(ap)}-ti{int(ti)}-ca{int(ca)}", (st, ap, ti, ca))
    for st, ap, ti, ca in product((False, True), repeat=4)
]
matrix(TASK_SERVICE, "m144_ts_link_approval_guard", (
    "if type(status) is not str or status not in {\"input_required\", \"working\"}:",
    "raise ValueError(\"invalid approval-linked task status\")",
    "if approval_id is not None and (not _is_storable_task_text(approval_id) or not approval_id):",
    "raise ValueError(\"invalid approval_id\")",
    "A2ATask.status.in_((\"submitted\", \"working\", \"input_required\")),",
), observable_rows(computed_rows(TS_LA_ITEMS, _ts_link_approval_model), _ts_link_approval_model, TS_LA_FAULTS),
    _ts_link_approval_model, TS_LA_FAULTS, gap=1000)


def _ts_events_page_model(state, fault):
    task_ok, after_ok, limit_kind = state
    if not task_ok and fault != "skip-task":
        return "empty"
    eff_after = "pos" if (after_ok or fault == "keep-bad-after") else "zero"
    if limit_kind == "bad_type":
        eff_limit = 100 if fault != "keep-bad-limit" else "bad"
    elif limit_kind == "below_1":
        eff_limit = 1 if fault != "no-min-clamp" else 0
    elif limit_kind == "above_100":
        eff_limit = 100 if fault != "no-max-clamp" else 999
    else:
        eff_limit = 50
    return (eff_after, eff_limit)


TS_EP_FAULTS = ("skip-task", "keep-bad-after", "keep-bad-limit", "no-min-clamp", "no-max-clamp")
TS_EP_ITEMS = [
    (f"t{int(t)}-a{int(a)}-{lk}", (t, a, lk))
    for t, a, lk in product((False, True), (False, True), ("bad_type", "below_1", "in_range", "above_100"))
]
matrix(TASK_SERVICE, "m144_ts_get_task_events_clamp", (
    "async def get_task_events(",
    "if not _is_storable_task_text(task_id) or not task_id:",
    "after_seq = after_seq if type(after_seq) is int and after_seq > 0 else 0",
    "limit = limit if type(limit) is int else 100",
    ".order_by(TaskEvent.event_seq.asc()).limit(min(max(limit, 1), 100))",
), observable_rows(computed_rows(TS_EP_ITEMS, _ts_events_page_model), _ts_events_page_model, TS_EP_FAULTS),
    _ts_events_page_model, TS_EP_FAULTS, gap=1000)


def _ts_list_tasks_model(state, fault):
    page_ok, limit_ok, offset_ok, status_storable, ctx_storable = state
    eff_page = "given" if (page_ok or fault == "keep-bad-page") else "1"
    eff_limit = "clamped" if (limit_ok or fault == "keep-bad-limit") else "50"
    eff_offset = "given" if (offset_ok or fault == "keep-neg-offset") else "computed"
    if not status_storable and fault != "skip-status-text":
        return "empty"
    if not ctx_storable and fault != "skip-ctx-text":
        return "empty"
    return (eff_page, eff_limit, eff_offset)


TS_LT_FAULTS = ("keep-bad-page", "keep-bad-limit", "keep-neg-offset", "skip-status-text", "skip-ctx-text")
TS_LT_ITEMS = [
    (f"p{int(p)}-l{int(l)}-o{int(o)}-s{int(s)}-c{int(c)}", (p, l, o, s, c))
    for p, l, o, s, c in product((False, True), repeat=5)
]
matrix(TASK_SERVICE, "m144_ts_list_tasks_window_clamp", (
    "page = page if type(page) is int and page >= 1 else 1",
    "limit = min(limit, 10000) if type(limit) is int and limit >= 1 else 50",
    "if type(offset) is not int or offset < 0:",
    "elif status and not _is_storable_task_text(status):",
    "elif context_id and not _is_storable_task_text(context_id):",
), observable_rows(computed_rows(TS_LT_ITEMS, _ts_list_tasks_model), _ts_list_tasks_model, TS_LT_FAULTS),
    _ts_list_tasks_model, TS_LT_FAULTS, gap=1000)


def _ts_expire_bounds_model(state, fault):
    is_exact_int, non_neg, under_max, room_ok = state
    if (not is_exact_int or not non_neg) and fault != "skip-timeout-min":
        return "raise_timeout"
    if not under_max and fault != "skip-timeout-max":
        return "raise_timeout"
    if not room_ok and fault != "skip-room":
        return "empty"
    return "query_batch"


TS_EX_FAULTS = ("skip-timeout-min", "skip-timeout-max", "skip-room")
TS_EX_ITEMS = [
    (f"ei{int(ei)}-nn{int(nn)}-um{int(um)}-ro{int(ro)}", (ei, nn, um, ro))
    for ei, nn, um, ro in product((False, True), repeat=4)
]
matrix(TASK_SERVICE, "m144_ts_expire_stale_bounds", (
    "if type(timeout_seconds) is not int or timeout_seconds < 0:",
    "raise ValueError(\"Invalid task expiry timeout\")",
    "if timeout_seconds > MAX_TASK_EXPIRY_TIMEOUT_SECONDS:",
    "if room_id is not None and (not _is_storable_task_text(room_id) or not room_id):",
), observable_rows(computed_rows(TS_EX_ITEMS, _ts_expire_bounds_model), _ts_expire_bounds_model, TS_EX_FAULTS),
    _ts_expire_bounds_model, TS_EX_FAULTS, gap=800)


# ==============================================================================
# 3. backend/app/api/analytics.py
# ==============================================================================

def _an_track_model(state, fault):
    room_present, room_exact, role_ok, meta_utf8_ok = state
    if room_present:
        if not room_exact and fault != "skip-room-exact":
            return 422
        if not role_ok and fault != "skip-role":
            return 403
    if not meta_utf8_ok and fault != "skip-meta-utf8":
        return 400
    return 200


AN_FAULTS = ("skip-room-exact", "skip-role", "skip-meta-utf8")
AN_ITEMS = [
    (f"rp{int(rp)}-re{int(re)}-ro{int(ro)}-mu{int(mu)}", (rp, re, ro, mu))
    for rp, re, ro, mu in product((False, True), repeat=4)
]
matrix(ANALYTICS, "m144_an_track_scope_and_utf8_bound", (
    "if value is not None and not machine_id_text_is_exact(value, max_length=36):",
    "if metadata_json is not None and len(metadata_json.encode(\"utf-8\")) > 4096:",
    "raise HTTPException(status_code=400, detail=\"metadata too large\")",
    "await require_role(payload.room_id, current_user, db, min_role=\"viewer\")",
), observable_rows(computed_rows(AN_ITEMS, _an_track_model), _an_track_model, AN_FAULTS),
    _an_track_model, AN_FAULTS, gap=2000)


# ==============================================================================
# 4. backend/app/api/home_summary.py
# ==============================================================================

def _hs_cursor_model(state, fault):
    count, nonempty, stripped, no_nul, no_surrogate = state
    if count > 1 and fault != "allow-multi":
        return 422
    if count == 1:
        if not nonempty and fault != "allow-empty":
            return 422
        if not stripped and fault != "allow-unstripped":
            return 422
        if not no_nul and fault != "allow-nul":
            return 422
        if not no_surrogate and fault != "allow-surrogate":
            return 422
    return 200


HS_CUR_FAULTS = ("allow-multi", "allow-empty", "allow-unstripped", "allow-nul", "allow-surrogate")
HS_CUR_ITEMS = [
    (f"c{c}-ne{int(ne)}-st{int(st)}-nn{int(nn)}-ns{int(ns)}", (c, ne, st, nn, ns))
    for c, ne, st, nn, ns in product((0, 1, 2), (False, True), (False, True), (False, True), (False, True))
]
matrix(HOME_SUMMARY, "m144_hs_validate_home_cursor", (
    "def _validate_home_cursor(request: Request) -> None:",
    "if len(cursors) > 1:",
    "raise HTTPException(422, \"Invalid room cursor\")",
    "or \"\\0\" in cursors[0]",
    "or any(0xD800 <= ord(c) <= 0xDFFF for c in cursors[0])",
), observable_rows(computed_rows(HS_CUR_ITEMS, _hs_cursor_model), _hs_cursor_model, HS_CUR_FAULTS),
    _hs_cursor_model, HS_CUR_FAULTS, gap=500)


def _hs_role_visibility_model(state, fault):
    role, has_pending, seat_removed = state
    show_pending = (role == "owner" or fault == "leak-pending-nonowner") and has_pending
    show_work_state = (role in ("owner", "member") or fault == "leak-workstate-viewer") and (not seat_removed or fault == "include-removed-seat")
    return (show_pending, show_work_state)


HS_VIS_FAULTS = ("leak-pending-nonowner", "leak-workstate-viewer", "include-removed-seat")
HS_VIS_ITEMS = [
    (f"{r}-p{int(p)}-rm{int(rm)}", (r, p, rm))
    for r, p, rm in product(("owner", "member", "viewer"), (False, True), (False, True))
]
matrix(HOME_SUMMARY, "m144_hs_role_scoped_visibility", (
    "accessible_room_candidates.c.role == \"owner\",",
    "if seat.removed_at is None:",
    "if role_by_room[room_id] in (\"owner\", \"member\")",
    "owned_room_ids = [room_id for room_id in room_ids if role_by_room[room_id] == \"owner\"]",
), observable_rows(computed_rows(HS_VIS_ITEMS, _hs_role_visibility_model), _hs_role_visibility_model, HS_VIS_FAULTS),
    _hs_role_visibility_model, HS_VIS_FAULTS, gap=8000)


def _hs_agg_work_model(state, fault):
    is_dup, is_member_room, has_record, state_kind = state
    if is_dup and fault != "double-count-dup":
        return "skip_dup"
    if not is_member_room and fault != "leak-nonmember-room":
        return "skip_room"
    effective = state_kind if has_record else "idle"
    if effective == "idle":
        return ("append_idle", False)
    return ("append_state", True)


HS_AG_FAULTS = ("double-count-dup", "leak-nonmember-room")
HS_AG_ITEMS = [
    (f"d{int(d)}-m{int(m)}-h{int(h)}-{sk}", (d, m, h, sk))
    for d, m, h, sk in product((False, True), (False, True), (False, True), ("idle", "working", "blocked", "needs_review"))
]
matrix(HOME_SUMMARY, "m144_hs_aggregate_seat_work_states", (
    "for room_id, seat_id in dict.fromkeys(seat_refs):",
    "if room_id not in states_by_room:",
    "record = records.get((room_id, seat_id), idle)",
    "if record.work_state in total_counts:",
), observable_rows(computed_rows(HS_AG_ITEMS, _hs_agg_work_model), _hs_agg_work_model, HS_AG_FAULTS),
    _hs_agg_work_model, HS_AG_FAULTS, gap=800)


# ==============================================================================
# 5. backend/app/api/invites.py
# ==============================================================================

def _inv_consume_model(state, fault):
    under_cap, multi_or_fresh, not_revoked, unexpired = state
    if not under_cap and fault != "skip-cap":
        return False
    if not multi_or_fresh and fault != "skip-legacy-used":
        return False
    if not not_revoked and fault != "skip-revoked":
        return False
    if not unexpired and fault != "skip-expiry":
        return False
    return True


INV_CON_FAULTS = ("skip-cap", "skip-legacy-used", "skip-revoked", "skip-expiry")
INV_CON_ITEMS = [
    (f"uc{int(uc)}-mf{int(mf)}-nr{int(nr)}-ue{int(ue)}", (uc, mf, nr, ue))
    for uc, mf, nr, ue in product((False, True), repeat=4)
]
matrix(INVITES, "m144_inv_consume_use_cas", (
    "RoomInvite.use_count < RoomInvite.max_uses,",
    "RoomInvite.max_uses > 1,",
    "RoomInvite.use_count > 0,",
    "RoomInvite.used_at.is_(None),",
    "RoomInvite.revoked_at.is_(None),",
    "RoomInvite.expires_at > now,",
), observable_rows(computed_rows(INV_CON_ITEMS, _inv_consume_model), _inv_consume_model, INV_CON_FAULTS),
    _inv_consume_model, INV_CON_FAULTS, gap=500)


def _inv_revoke_model(state, fault):
    ids_ok, already_revoked, single_used = state
    if not ids_ok and fault != "skip-ids":
        return 404
    if already_revoked and fault != "skip-already-revoked":
        return 409
    if single_used and fault != "skip-consumed-single":
        return 409
    return 200


INV_REV_FAULTS = ("skip-ids", "skip-already-revoked", "skip-consumed-single")
INV_REV_ITEMS = [
    (f"id{int(i)}-ar{int(ar)}-su{int(su)}", (i, ar, su))
    for i, ar, su in product((False, True), repeat=3)
]
matrix(INVITES, "m144_inv_revoke_guards", (
    "if not (_is_storable_id(room_id) and _is_storable_id(token)):",
    "if invite.revoked_at is not None:",
    "if invite.max_uses <= 1 and ((invite.use_count or 0) > 0 or invite.used_at is not None):",
    "RoomInviteRedemption.status == \"pending\",",
), observable_rows(computed_rows(INV_REV_ITEMS, _inv_revoke_model), _inv_revoke_model, INV_REV_FAULTS),
    _inv_revoke_model, INV_REV_FAULTS, gap=2000)


def _inv_redemption_filter_model(state, fault):
    room_ok, status_none, status_allowed, nonce_storable, nonce_stripped = state
    list_out = 200
    if not room_ok and fault != "skip-room":
        list_out = 403
    elif (not status_none and not status_allowed) and fault != "skip-status-enum":
        list_out = 422
    nonce_out = 404 if ((not nonce_storable or not nonce_stripped) and fault != "skip-nonce-guard") else 200
    return (list_out, nonce_out)


INV_RF_FAULTS = ("skip-room", "skip-status-enum", "skip-nonce-guard")
INV_RF_ITEMS = [
    (f"r{int(r)}-sn{int(sn)}-sa{int(sa)}-ns{int(ns)}-np{int(np)}", (r, sn, sa, ns, np))
    for r, sn, sa, ns, np in product((False, True), repeat=5)
]
matrix(INVITES, "m144_inv_guarded_filters_and_nonce", (
    "async def list_redemptions_guarded(",
    "if not _is_storable_id(room_id):",
    "if status is not None and (not isinstance(status, str) or status not in _ALLOWED_REDEMPTION_STATUSES):",
    "def _require_storable_nonce_resource(payload: NonceRequest) -> None:",
    "if not _is_storable_id(payload.resource) or payload.resource != payload.resource.strip():",
), observable_rows(computed_rows(INV_RF_ITEMS, _inv_redemption_filter_model), _inv_redemption_filter_model, INV_RF_FAULTS),
    _inv_redemption_filter_model, INV_RF_FAULTS, gap=1000)


def _inv_approve_cas_model(state, fault):
    is_due, is_human, human_active, consumed_ok, claimed_one = state
    if is_due and fault != "skip-due":
        return "410_expired"
    if is_human and not human_active and fault != "burn-slot-dead-human":
        return "409_denied_no_slot"
    if not consumed_ok and fault != "skip-consume":
        return "409_closed"
    if not claimed_one and fault != "skip-claim-rollback":
        return "rollback_409"
    return "consumed" if is_human else "approved"


INV_AP_FAULTS = ("skip-due", "burn-slot-dead-human", "skip-consume", "skip-claim-rollback")
INV_AP_ITEMS = [
    (f"d{int(d)}-h{int(h)}-ha{int(ha)}-co{int(co)}-cl{int(cl)}", (d, h, ha, co, cl))
    for d, h, ha, co, cl in product((False, True), repeat=5)
]
matrix(INVITES, "m144_inv_approve_redemption_cas", (
    "if _pending_redemption_is_due(redemption, now):",
    "if redemption.kind == \"human\":",
    "if human_grantee is None or not human_grantee.is_active:",
    "target_status = \"consumed\" if redemption.kind == \"human\" else \"approved\"",
    "if claimed.rowcount != 1:",
), observable_rows(computed_rows(INV_AP_ITEMS, _inv_approve_cas_model), _inv_approve_cas_model, INV_AP_FAULTS),
    _inv_approve_cas_model, INV_AP_FAULTS, gap=3000)


# ==============================================================================
# 6. backend/app/api/invites_agent.py
# ==============================================================================

def _ia_deliver_model(state, fault):
    status, expired, is_agent_kind, seat_live, user_active, room_active = state
    if status == "pending":
        return "410_expired" if (expired and fault != "skip-pending-exp") else "pending"
    if status == "denied":
        return "409_denied"
    if status in ("revoked", "expired"):
        return "410_gone"
    if not is_agent_kind and fault != "skip-kind":
        return "409_kind"
    if not user_active and fault != "skip-user-active":
        return "409_unavailable"
    if not seat_live and fault != "skip-seat-live":
        return "409_revoked"
    if not room_active and fault != "skip-room-active":
        return "404_room"
    return "deliver_token"


IA_DEL_FAULTS = ("skip-pending-exp", "skip-kind", "skip-user-active", "skip-seat-live", "skip-room-active")
IA_DEL_ITEMS = [
    (f"{st}-e{int(e)}-k{int(k)}-sl{int(sl)}-ua{int(ua)}-ra{int(ra)}", (st, e, k, sl, ua, ra))
    for st, e, k, sl, ua, ra in product(("pending", "approved", "consumed", "denied", "revoked", "expired"), (False, True), (False, True), (False, True), (False, True), (False, True))
]
matrix(INVITES_AGENT, "m144_ia_deliver_or_raise_state_machine", (
    "if status == \"pending\":",
    "if redemption.kind != \"agent\":",
    "or not getattr(agent_user, \"is_active\", True)",
    "if seat.removed_at is not None:",
    "if room is None or not room.is_active:",
), observable_rows(computed_rows(IA_DEL_ITEMS, _ia_deliver_model), _ia_deliver_model, IA_DEL_FAULTS),
    _ia_deliver_model, IA_DEL_FAULTS, gap=2500)


def _ia_sig_exact_model(state, fault):
    tok_canon, len_ok, stripped_no_ws, clean_no_invis = state
    if not tok_canon and fault != "skip-tok":
        return 404
    if not len_ok and fault != "skip-len":
        return 422
    if not stripped_no_ws and fault != "skip-ws":
        return 422
    if not clean_no_invis and fault != "skip-clean":
        return 422
    return 200


IA_SIG_FAULTS = ("skip-tok", "skip-len", "skip-ws", "skip-clean")
IA_SIG_ITEMS = [
    (f"tc{int(tc)}-l{int(l)}-ws{int(ws)}-cl{int(cl)}", (tc, l, ws, cl))
    for tc, l, ws, cl in product((False, True), repeat=4)
]
matrix(INVITES_AGENT, "m144_ia_token_and_signature_exact", (
    "def _require_canonical_invite_token(token: str) -> None:",
    "def _signature_text_is_exact(signature: str) -> bool:",
    "and 10 <= len(signature) <= 200",
    "and signature == signature.strip()",
    "and not any(ch.isspace() for ch in signature)",
    "and not has_invisible_metadata_chars(signature)",
), observable_rows(computed_rows(IA_SIG_ITEMS, _ia_sig_exact_model), _ia_sig_exact_model, IA_SIG_FAULTS),
    _ia_sig_exact_model, IA_SIG_FAULTS, gap=600)


# ==============================================================================
# 7. backend/app/api/invites_basic.py
# ==============================================================================

def _ib_info_model(state, fault):
    room_ok, tok_canon, revoked, expired, legacy_used = state
    guard = 403 if (not room_ok and fault != "skip-room-g") else 200
    if not tok_canon and fault != "skip-tok":
        info = 404
    elif revoked and fault != "skip-revoked":
        info = 410
    elif expired and fault != "skip-expired":
        info = 410
    elif legacy_used and fault != "skip-legacy-count":
        info = "used_1"
    else:
        info = "ok"
    return (guard, info)


IB_FAULTS = ("skip-room-g", "skip-tok", "skip-revoked", "skip-expired", "skip-legacy-count")
IB_ITEMS = [
    (f"r{int(r)}-t{int(t)}-rv{int(rv)}-ex{int(ex)}-lu{int(lu)}", (r, t, rv, ex, lu))
    for r, t, rv, ex, lu in product((False, True), repeat=5)
]
matrix(INVITES_BASIC, "m144_ib_room_guard_and_invite_info", (
    "def _g(room_id: str) -> None:",
    "if not _is_storable_id(room_id):",
    "if not isinstance(token, str) or len(token) > 64 or not nonce_identifier_is_canonical(token):",
    "if invite.revoked_at is not None:",
    "if as_utc(invite.expires_at) <= now:",
    "if max_uses == 1 and invite.used_at is not None and use_count == 0:",
), observable_rows(computed_rows(IB_ITEMS, _ib_info_model), _ib_info_model, IB_FAULTS),
    _ib_info_model, IB_FAULTS, gap=3500)


# ==============================================================================
# 8. backend/app/api/invites_identity.py
# ==============================================================================

def _ii_agent_identity_model(state, fault):
    addr_ok, owner_ok, existing_agent, active_agent, seat_revoking = state
    if not addr_ok and fault != "skip-addr":
        return "value_error"
    if not owner_ok and fault != "skip-owner":
        return "409_owner"
    if not existing_agent and fault != "skip-type":
        return "409_conflict"
    if not active_agent and fault != "skip-active":
        return "409_inactive"
    if seat_revoking and fault != "skip-revoking":
        return "409_revoking"
    return "grant_seat"


II_FAULTS = ("skip-addr", "skip-owner", "skip-type", "skip-active", "skip-revoking")
II_ITEMS = [
    (f"a{int(a)}-o{int(o)}-ea{int(ea)}-aa{int(aa)}-sr{int(sr)}", (a, o, ea, aa, sr))
    for a, o, ea, aa, sr in product((False, True), repeat=5)
]
matrix(INVITES_IDENTITY, "m144_ii_agent_identity_and_seat_guards", (
    "if not _is_storable_id(address) or address != address.strip() or any(ch.isspace() for ch in address):",
    "if not _is_storable_id(owner_id):",
    "if existing.user_type != \"agent\":",
    "if seat.removed_at is not None and await active_revocation_for_seat(db, seat) is not None:",
    "if not agent.is_active:",
), observable_rows(computed_rows(II_ITEMS, _ii_agent_identity_model), _ii_agent_identity_model, II_FAULTS),
    _ii_agent_identity_model, II_FAULTS, gap=3500)


# ==============================================================================
# 9. backend/app/api/invites_redeem.py
# ==============================================================================

def _ir_accept_model(state, fault):
    expired, revoked, has_perm, room_active, active_rev, old_invite_post_rev = state
    if expired and fault != "skip-exp":
        return 410
    if revoked and fault != "skip-rev":
        return 410
    if has_perm:
        return 404 if (not room_active and fault != "skip-room") else "existing_role"
    if active_rev and fault != "skip-active-rev":
        return 409
    if old_invite_post_rev and fault != "skip-stale-invite":
        return 409
    return "grant"


IR_ACC_FAULTS = ("skip-exp", "skip-rev", "skip-room", "skip-active-rev", "skip-stale-invite")
IR_ACC_ITEMS = [
    (f"ex{int(ex)}-rv{int(rv)}-hp{int(hp)}-ra{int(ra)}-ar{int(ar)}-oi{int(oi)}", (ex, rv, hp, ra, ar, oi))
    for ex, rv, hp, ra, ar, oi in product((False, True), repeat=6)
]
matrix(INVITES_REDEEM, "m144_ir_accept_invite_revocation_guards", (
    "if as_utc(now) >= as_utc(invite.expires_at):",
    "if invite.revoked_at is not None:",
    "if room is None or not room.is_active:",
    "if await active_revocation_for_room_user(db, invite.room_id, current_user.id) is not None:",
    "if latest_revocation is not None and as_utc(invite.created_at) <= as_utc(latest_revocation.created_at):",
), observable_rows(computed_rows(IR_ACC_ITEMS, _ir_accept_model), _ir_accept_model, IR_ACC_FAULTS),
    _ir_accept_model, IR_ACC_FAULTS, gap=3000)


def _ir_replay_model(state, fault):
    existing_perm, revocation_exists, room_active = state
    if not existing_perm and revocation_exists and fault != "allow-replayed-removed":
        return 409
    if not room_active and fault != "skip-room":
        return 404
    return "allow"


IR_REP_FAULTS = ("allow-replayed-removed", "skip-room")
IR_REP_ITEMS = [
    (f"ep{int(ep)}-re{int(re)}-ra{int(ra)}", (ep, re, ra))
    for ep, re, ra in product((False, True), repeat=3)
]
matrix(INVITES_REDEEM, "m144_ir_replay_blocks_removed_member", (
    "async def _ensure_replayed_member_permission(",
    "if existing is None and await member_revocation_exists(db, room_id, user.id):",
    "raise HTTPException(status_code=409, detail=\"该成员已被移出房间，请等房主重新邀请\")",
), observable_rows(computed_rows(IR_REP_ITEMS, _ir_replay_model), _ir_replay_model, IR_REP_FAULTS),
    _ir_replay_model, IR_REP_FAULTS, gap=800)


# ==============================================================================
# 10. backend/app/api/templates.py
# ==============================================================================

def _tpl_house_rules_model(state, fault):
    is_dict, no_extra, scope_clean, decision_ok, no_dup = state
    if not is_dict and fault != "skip-dict":
        return 422
    if not no_extra and fault != "skip-extra":
        return 422
    if not scope_clean and fault != "skip-scope-clean":
        return 422
    if not decision_ok and fault != "allow-decision-auto":
        return 422
    if not no_dup and fault != "skip-dup":
        return 422
    return 200


TPL_HR_FAULTS = ("skip-dict", "skip-extra", "skip-scope-clean", "allow-decision-auto", "skip-dup")
TPL_HR_ITEMS = [
    (f"d{int(d)}-ex{int(ex)}-sc{int(sc)}-dk{int(dk)}-nd{int(nd)}", (d, ex, sc, dk, nd))
    for d, ex, sc, dk, nd in product((False, True), repeat=5)
]
matrix(TEMPLATES, "m144_tpl_house_rules_never_allow", (
    "def _ck_scope(scope: str) -> None:",
    "if not isinstance(value, dict):",
    "if extra:",
    "if decision not in _HOUSE_RULE_DECISIONS:",
    "if s in cleaned:",
), observable_rows(computed_rows(TPL_HR_ITEMS, _tpl_house_rules_model), _tpl_house_rules_model, TPL_HR_FAULTS),
    _tpl_house_rules_model, TPL_HR_FAULTS, gap=2000)


def _tpl_build_settings_model(state, fault):
    md_is_str, md_len_ok, md_clean, rounds_strict_int, rounds_in_range = state
    if not md_is_str and fault != "skip-md-str":
        return 422
    if not md_len_ok and fault != "skip-md-len":
        return 422
    if not rounds_strict_int and fault != "allow-bool-rounds":
        return 422
    if not rounds_in_range and fault != "skip-rounds-range":
        return 422
    if not md_clean and fault != "skip-md-clean":
        return 422
    return 200


TPL_BS_FAULTS = ("skip-md-str", "skip-md-len", "allow-bool-rounds", "skip-rounds-range", "skip-md-clean")
TPL_BS_ITEMS = [
    (f"ms{int(ms)}-ml{int(ml)}-mc{int(mc)}-rs{int(rs)}-rr{int(rr)}", (ms, ml, mc, rs, rr))
    for ms, ml, mc, rs, rr in product((False, True), repeat=5)
]
matrix(TEMPLATES, "m144_tpl_build_settings_bounds", (
    "if not isinstance(team_config_markdown, str):",
    "if len(team_config_markdown) > _MAX_TEAM_CONFIG_CHARS:",
    "or isinstance(default_max_rounds, bool)",
    "or not 1 <= default_max_rounds <= _MAX_DEFAULT_MAX_ROUNDS",
    "if team_config_markdown is not None and not metadata_text_is_clean(team_config_markdown, allow_newline=True):",
), observable_rows(computed_rows(TPL_BS_ITEMS, _tpl_build_settings_model), _tpl_build_settings_model, TPL_BS_FAULTS),
    _tpl_build_settings_model, TPL_BS_FAULTS, gap=1200)


def _tpl_correction_model(state, fault):
    keys_ok, title_ok, rule_ok, author_ok, created_ok = state
    if not keys_ok and fault != "skip-keys":
        return 422
    if not title_ok and fault != "skip-title":
        return 422
    if not rule_ok and fault != "skip-rule":
        return 422
    if not author_ok and fault != "skip-author":
        return 422
    if not created_ok and fault != "skip-created-z":
        return 422
    return 200


TPL_CR_FAULTS = ("skip-keys", "skip-title", "skip-rule", "skip-author", "skip-created-z")
TPL_CR_ITEMS = [
    (f"k{int(k)}-t{int(t)}-r{int(r)}-a{int(a)}-c{int(c)}", (k, t, r, a, c))
    for k, t, r, a, c in product((False, True), repeat=5)
]
matrix(TEMPLATES, "m144_tpl_correction_entry_bounds", (
    "if not isinstance(entry, dict) or set(entry) - _CORRECTION_KEYS:",
    "or len(title) > _MAX_CORRECTION_TITLE_CHARS",
    "or len(rule_text) > _MAX_CORRECTION_TEXT_CHARS",
    "if not isinstance(author_id, str) or not author_id.strip() or len(author_id) > 36:",
    "if created.count(\"Z\") > 1 or (\"Z\" in created and not created.endswith(\"Z\")):",
), observable_rows(computed_rows(TPL_CR_ITEMS, _tpl_correction_model), _tpl_correction_model, TPL_CR_FAULTS),
    _tpl_correction_model, TPL_CR_FAULTS, gap=3000)


# ==============================================================================
# 11. backend/app/auth/rate_limit.py
# ==============================================================================

def _rl_breaker_model(state, fault):
    now_finite, breaker_state, cooloff_elapsed = state
    if not now_finite and fault != "allow-nonfinite":
        return (False, "503_block")
    if breaker_state == "open":
        if not cooloff_elapsed and fault != "skip-cooloff":
            return (False, "stay_open")
        return (True, "half_open")
    return (True, breaker_state)


RL_BR_FAULTS = ("allow-nonfinite", "skip-cooloff")
RL_BR_ITEMS = [
    (f"f{int(f)}-{bs}-c{int(c)}", (f, bs, c))
    for f, bs, c in product((False, True), ("closed", "open", "half-open"), (False, True))
]
matrix(RATE_LIMIT, "m144_rl_finite_and_breaker_cooloff", (
    "def _fin(now: float) -> bool:",
    "return math.isfinite(now)",
    "if not _fin(now): raise HTTPException(503)",
    "if not _fin(now): return False",
    "if now - _redis_opened_at < _REDIS_DISABLE_COOLOFF_SECONDS:",
    "_set_redis_state(_STATE_HALF_OPEN, \"(probing Redis)\")",
), observable_rows(computed_rows(RL_BR_ITEMS, _rl_breaker_model), _rl_breaker_model, RL_BR_FAULTS),
    _rl_breaker_model, RL_BR_FAULTS, gap=500)


def _rl_fallback_admission_model(state, fault):
    now_finite, locked_out, count_plus_inflight_full, shared_required, redis_up = state
    if redis_up:
        return "redis_check"
    if shared_required and fault != "allow-fallback-prod":
        return 503
    if not now_finite and fault != "allow-nonfinite-fb":
        return 503
    if locked_out and fault != "skip-lockout":
        return 429
    if count_plus_inflight_full and fault != "skip-inflight-cap":
        return 429
    return "admit_fallback"


RL_FB_FAULTS = ("allow-fallback-prod", "allow-nonfinite-fb", "skip-lockout", "skip-inflight-cap")
RL_FB_ITEMS = [
    (f"f{int(f)}-lo{int(lo)}-cf{int(cf)}-sr{int(sr)}-ru{int(ru)}", (f, lo, cf, sr, ru))
    for f, lo, cf, sr, ru in product((False, True), repeat=5)
]
matrix(RATE_LIMIT, "m144_rl_fallback_window_and_fail_closed", (
    "if now < _blocked_until.get(key, 0.0):",
    "local_count = len(_attempts.get(key, [])) + int(_inflight_counts.get(key, 0))",
    "if local_count >= MAX_ATTEMPTS:",
    "if _shared_rate_limit_required():",
    "_raise_shared_rate_limit_unavailable()",
), observable_rows(computed_rows(RL_FB_ITEMS, _rl_fallback_admission_model), _rl_fallback_admission_model, RL_FB_FAULTS),
    _rl_fallback_admission_model, RL_FB_FAULTS, gap=3000)


# ==============================================================================
# 12. backend/app/auth/rate_limit_adapters.py
# ==============================================================================

def _rla_clear_token_model(state, fault):
    endpoint_safe, has_identifier, id_safe, redis_ok = state
    if not endpoint_safe and fault != "skip-endpoint-check":
        return "abort"
    if has_identifier and not id_safe and fault != "skip-id-check":
        return "abort"
    if not redis_ok and fault != "drop-pending-clear":
        return "clear_local_and_record_pending"
    return "clear_redis_and_local"


RLA_FAULTS = ("skip-endpoint-check", "skip-id-check", "drop-pending-clear")
RLA_ITEMS = [
    (f"es{int(es)}-hi{int(hi)}-is{int(is_)}-ro{int(ro)}", (es, hi, is_, ro))
    for es, hi, is_, ro in product((False, True), repeat=4)
]
matrix(RATE_LIMIT_ADAPTERS, "m144_rla_safe_clear_token_and_pending", (
    "def _is_safe_clear_token(value: str) -> bool:",
    "return bool(value) and \"\\0\" not in value and not any(0xD800 <= ord(ch) <= 0xDFFF for ch in value)",
    "if not isinstance(endpoint, str) or not _is_safe_clear_token(endpoint.strip()) or (identifier is not None and not _is_safe_clear_token(normalized)):",
    "if redis_clear_lost:",
    "rl._record_pending_clear(keys)",
), observable_rows(computed_rows(RLA_ITEMS, _rla_clear_token_model), _rla_clear_token_model, RLA_FAULTS),
    _rla_clear_token_model, RLA_FAULTS, gap=1200)


# ==============================================================================
# 13. backend/app/auth/rate_limit_state.py
# ==============================================================================

def _rls_lru_model(state, fault):
    is_bool, is_int, max_pos, over_cap = state
    if (is_bool or not is_int) and fault != "allow-bad-max":
        return "raise_value_error"
    cap = 1 if (not max_pos and fault != "no-min-one") else "bounded"
    evicted = over_cap and fault != "skip-evict"
    return (cap, evicted)


RLS_FAULTS = ("allow-bad-max", "no-min-one", "skip-evict")
RLS_ITEMS = [
    (f"b{int(b)}-i{int(i)}-mp{int(mp)}-oc{int(oc)}", (b, i, mp, oc))
    for b, i, mp, oc in product((False, True), repeat=4)
]
matrix(RATE_LIMIT_STATE, "m144_rls_bounded_lru_dict", (
    "if isinstance(max_keys, bool) or not isinstance(max_keys, int):",
    "raise ValueError(\"max_keys must be an integer\")",
    "self._max_keys = max(1, max_keys)",
    "while len(self) > self._max_keys:",
    "self.popitem(last=False)",
), observable_rows(computed_rows(RLS_ITEMS, _rls_lru_model), _rls_lru_model, RLS_FAULTS),
    _rls_lru_model, RLS_FAULTS, gap=800)


# ==============================================================================
# 14. backend/app/core/json_boundary.py
# ==============================================================================

def _jb_depth_model(state, fault):
    max_ok, in_string, depth_over = state
    if not max_ok and fault != "allow-bad-depth":
        return "raise_value_error"
    if in_string and fault != "count-inside-string":
        return False
    if depth_over and fault != "skip-depth-limit":
        return True
    return False


JB_D_FAULTS = ("allow-bad-depth", "count-inside-string", "skip-depth-limit")
JB_D_ITEMS = [
    (f"mo{int(mo)}-is{int(is_)}-do{int(do)}", (mo, is_, do))
    for mo, is_, do in product((False, True), repeat=3)
]
matrix(JSON_BOUNDARY, "m144_jb_json_depth_exceeded", (
    "def _check_max_depth(max_depth: int) -> None:",
    "if isinstance(max_depth, bool) or not isinstance(max_depth, int) or max_depth < 0:",
    "if in_string:",
    "if depth > max_depth:",
), observable_rows(computed_rows(JB_D_ITEMS, _jb_depth_model), _jb_depth_model, JB_D_FAULTS),
    _jb_depth_model, JB_D_FAULTS, gap=1200)


def _jb_escape_model(state, fault):
    raw_nul, raw_surrogate, escaped_nul, paired_surrogate, unpaired_surrogate = state
    if raw_nul and fault != "skip-raw-nul":
        return True
    if raw_surrogate and fault != "skip-raw-surrogate":
        return True
    if escaped_nul and fault != "skip-escaped-nul":
        return True
    if unpaired_surrogate and fault != "skip-unpaired-surrogate":
        return True
    if paired_surrogate and fault == "reject-paired-surrogate":
        return True
    return False


JB_E_FAULTS = ("skip-raw-nul", "skip-raw-surrogate", "skip-escaped-nul", "skip-unpaired-surrogate", "reject-paired-surrogate")
JB_E_ITEMS = [
    (f"rn{int(rn)}-rs{int(rs)}-en{int(en)}-ps{int(ps)}-us{int(us)}", (rn, rs, en, ps, us))
    for rn, rs, en, ps, us in product((False, True), repeat=5)
]
matrix(JSON_BOUNDARY, "m144_jb_forbidden_escape_guard", (
    "if b\"\\x00\" in data:",
    "if isinstance(source, str) and any(0xD800 <= ord(ch) <= 0xDFFF for ch in source):",
    "if value == 0:",
    "if 0xD800 <= value <= 0xDBFF:",
    "if 0xDC00 <= value <= 0xDFFF:",
), observable_rows(computed_rows(JB_E_ITEMS, _jb_escape_model), _jb_escape_model, JB_E_FAULTS),
    _jb_escape_model, JB_E_FAULTS, gap=1800)


def _jb_nonfinite_model(state, fault):
    outside_const, signed_const, float_overflow, cycle_present, tree_nonfinite = state
    text_bad = (
        (outside_const and fault != "skip-const")
        or (signed_const and fault != "skip-signed")
        or (float_overflow and fault != "skip-overflow")
    )
    tree_bad = tree_nonfinite and fault != "skip-tree-nonfinite"
    return (text_bad, tree_bad)


JB_NF_FAULTS = ("skip-const", "skip-signed", "skip-overflow", "skip-tree-nonfinite")
JB_NF_ITEMS = [
    (f"oc{int(oc)}-sc{int(sc)}-fo{int(fo)}-cp{int(cp)}-tn{int(tn)}", (oc, sc, fo, cp, tn))
    for oc, sc, fo, cp, tn in product((False, True), repeat=5)
]
matrix(JSON_BOUNDARY, "m144_jb_nonfinite_number_guard", (
    "if _JSON_NONDECIMAL_CONSTANT_RE.search(outside):",
    "if _JSON_SIGNED_NONDECIMAL_RE.search(outside):",
    "if not math.isfinite(float(token)):",
    "def json_tree_has_nonfinite_number(value: object) -> bool:",
    "if identity in seen_containers:",
), observable_rows(computed_rows(JB_NF_ITEMS, _jb_nonfinite_model), _jb_nonfinite_model, JB_NF_FAULTS),
    _jb_nonfinite_model, JB_NF_FAULTS, gap=1600)


# ==============================================================================
# 15. backend/app/core/tagged_union.py
# ==============================================================================

def _tu_select_model(state, fault):
    section_ok, section_ascii, cols_nonempty, cols_unique, no_unknown = state
    if not section_ok and fault != "skip-section":
        return "raise_section"
    if not section_ascii and fault != "skip-ascii":
        return "raise_section"
    if not cols_nonempty and fault != "skip-empty-cols":
        return "raise_cols"
    if not cols_unique and fault != "skip-dup-cols":
        return "raise_dup"
    if not no_unknown and fault != "skip-unknown":
        return "raise_unknown"
    return "select_ok"


TU_FAULTS = ("skip-section", "skip-ascii", "skip-empty-cols", "skip-dup-cols", "skip-unknown")
TU_ITEMS = [
    (f"so{int(so)}-sa{int(sa)}-cn{int(cn)}-cu{int(cu)}-nu{int(nu)}", (so, sa, cn, cu, nu))
    for so, sa, cn, cu, nu in product((False, True), repeat=5)
]
matrix(TAGGED_UNION, "m144_tu_tagged_select_shape_guard", (
    "if not isinstance(section, str) or not section or len(section) > 16 or section != section.strip():",
    "if not section.isascii() or any(ord(ch) < 32 or ord(ch) == 127 for ch in section):",
    "if not columns:",
    "if len(column_names) != len(set(column_names)):",
    "if unknown:",
), observable_rows(computed_rows(TU_ITEMS, _tu_select_model), _tu_select_model, TU_FAULTS),
    _tu_select_model, TU_FAULTS, gap=1000)


# ==============================================================================
# 16. backend/app/helper/work_state.py
# ==============================================================================

def _ws_ordering_pair_model(state, fault):
    epoch_present, seq_present, epoch_valid, seq_valid = state
    if (epoch_present != seq_present) and fault != "allow-half-pair":
        return "raise_pair"
    if epoch_present and (not epoch_valid or not seq_valid) and fault != "allow-bad-int":
        return "raise_int"
    return "ok"


WS_ORD_FAULTS = ("allow-half-pair", "allow-bad-int")
WS_ORD_ITEMS = [
    (f"ep{int(ep)}-sp{int(sp)}-ev{int(ev)}-sv{int(sv)}", (ep, sp, ev, sv))
    for ep, sp, ev, sv in product((False, True), repeat=4)
]
matrix(WORK_STATE, "m144_ws_ordering_pair_and_js_safe_int", (
    "if type(self.epoch) is not int or self.epoch <= 0 or self.epoch > MAX_ORDERING_INTEGER:",
    "if type(value) is not int or value <= 0 or value > MAX_ORDERING_INTEGER:",
    "if (self.epoch is None) != (self.seq is None):",
    "raise ValueError(\"epoch and seq must be supplied together\")",
), observable_rows(computed_rows(WS_ORD_ITEMS, _ws_ordering_pair_model), _ws_ordering_pair_model, WS_ORD_FAULTS),
    _ws_ordering_pair_model, WS_ORD_FAULTS, gap=1200)


def _ws_record_select_model(state, fault):
    both_ordered, cand_epoch_gt, cand_epoch_eq, cand_seq_gt, cand_ts_ge = state
    if both_ordered:
        if cand_epoch_gt:
            return True if fault != "invert-epoch" else False
        if cand_epoch_eq:
            return cand_seq_gt if fault != "allow-equal-seq" else True
        return False if fault != "ignore-older-epoch" else True
    return cand_ts_ge if fault != "invert-ts" else (not cand_ts_ge)


WS_WA_FAULTS = ("invert-epoch", "allow-equal-seq", "ignore-older-epoch", "invert-ts")
WS_WA_ITEMS = [
    (f"bo{int(bo)}-eg{int(eg)}-ee{int(ee)}-sg{int(sg)}-tg{int(tg)}", (bo, eg, ee, sg, tg))
    for bo, eg, ee, sg, tg in product((False, True), repeat=5)
]
matrix(WORK_STATE, "m144_ws_write_accepted_monotonic", (
    "def _write_accepted(candidate: _StoredRecord, current: _StoredRecord) -> bool:",
    "if candidate.ordering is not None and current.ordering is not None:",
    "if candidate.ordering.epoch != current.ordering.epoch:",
    "return candidate.ordering.epoch > current.ordering.epoch",
    "return candidate.ordering.seq > current.ordering.seq",
    "return candidate.updated_at >= current.updated_at",
), observable_rows(computed_rows(WS_WA_ITEMS, _ws_record_select_model), _ws_record_select_model, WS_WA_FAULTS),
    _ws_record_select_model, WS_WA_FAULTS, gap=600)


def _ws_select_clean_mirror_model(state, fault):
    remote_auth, remote_live, mirror_live, mirror_dirty = state
    if not remote_live:
        if remote_auth and mirror_live and not mirror_dirty and fault != "keep-clean-mirror":
            return "evicted_idle"
        return "mirror" if mirror_live else "idle"
    return "remote_or_newer"


WS_CM_FAULTS = ("keep-clean-mirror",)
WS_CM_ITEMS = [
    (f"ra{int(ra)}-rl{int(rl)}-ml{int(ml)}-md{int(md)}", (ra, rl, ml, md))
    for ra, rl, ml, md in product((False, True), repeat=4)
]
matrix(WORK_STATE, "m144_ws_clean_mirror_eviction", (
    "def _select_record(",
    "if remote_authoritative and remote is None and mirrored is not None and not mirrored.dirty:",
    "_fallback.pop(key, None)",
    "mirrored = None",
), observable_rows(computed_rows(WS_CM_ITEMS, _ws_select_clean_mirror_model), _ws_select_clean_mirror_model, WS_CM_FAULTS),
    _ws_select_clean_mirror_model, WS_CM_FAULTS, gap=800)


def _ws_parse_stored_model(state, fault):
    is_dict, exact_keys, state_valid, ts_valid, ord_valid = state
    if not is_dict and fault != "skip-dict":
        return "none"
    if not exact_keys and fault != "skip-keys":
        return "none"
    if not state_valid and fault != "skip-state":
        return "none"
    if not ts_valid and fault != "skip-ts":
        return "none"
    if not ord_valid and fault != "skip-ord":
        return "none"
    return "parsed"


WS_PS_FAULTS = ("skip-dict", "skip-keys", "skip-state", "skip-ts", "skip-ord")
WS_PS_ITEMS = [
    (f"d{int(d)}-k{int(k)}-s{int(s)}-t{int(t)}-o{int(o)}", (d, k, s, t, o))
    for d, k, s, t, o in product((False, True), repeat=5)
]
matrix(WORK_STATE, "m144_ws_parse_stored_exact_shape", (
    "def _parse_stored(raw: object) -> _StoredRecord | None:",
    "if keys not in ({\"work_state\", \"updated_at\"}, {\"work_state\", \"updated_at\", \"epoch\", \"seq\"}):",
    "state = _validate_work_state(data[\"work_state\"])",
    "if type(updated_at) is not int or not 0 < updated_at <= _MAX_TIMESTAMP_NS:",
    "ordering = WorkStateOrdering(epoch=data[\"epoch\"], seq=data[\"seq\"])",
), observable_rows(computed_rows(WS_PS_ITEMS, _ws_parse_stored_model), _ws_parse_stored_model, WS_PS_FAULTS),
    _ws_parse_stored_model, WS_PS_FAULTS, gap=1000)


def run_checks(*, mutate: bool = False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
