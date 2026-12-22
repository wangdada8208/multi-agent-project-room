"""Bounded stable backend core contracts: home_summary, analytics, config (model133).

Anchors only already-merged stable production files on main (745039f):
- backend/app/api/home_summary.py
- backend/app/api/analytics.py
- backend/app/config.py

All family IDs use the unique prefix ``m133_`` to avoid collisions.
Deliberately excludes all in-flight PR files (#566/#568/#569/#571/#572).
"""

from collections import defaultdict
import json
import re

from model126_backend178b_delivery_routine_share_bounds import register_matrix

MODEL = "wave196a-backend-home-summary-config-bounds"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []

HOME_PY = "backend/app/api/home_summary.py"
ANALYTICS_PY = "backend/app/api/analytics.py"
CONFIG_PY = "backend/app/config.py"

ACTIVITY_LIMIT = 5
SEATS_PER_ROOM_LIMIT = 20
REDEMPTIONS_PER_ROOM_LIMIT = 20
ROOM_PAGE_SIZE = 50
ANALYTICS_METADATA_MAX = 4096
AGENT_TOKEN_TTL_ABS_MAX = 60 * 24 * 7

DEV_ENVS = ("development", "test", "testing", "dev")
INSECURE_SECRETS = (
    "dev-change-me",
    "change-me-before-production",
    "change-me",
    "changeme",
    "replace-me",
    "replace-with-openssl-rand-hex-32-in-production",
    "your-secret-key",
    "placeholder",
    "secret",
    "admin",
    "password",
    "default",
    "example",
)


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
# 1. backend/app/api/home_summary.py
# ==============================================================================

def _home_cursor_param_guard_model(state, fault):
    count = state
    if count > 1 and fault != "allow-multi-cursor":
        return 422
    return 200


CUR_FAULTS = ("allow-multi-cursor",)
CUR_ITEMS = [(f"cursor-count-{n}", n) for n in (2, 3, 4, 5, 10)]

matrix(HOME_PY, "m133_home_duplicate_cursor_rejected", (
    'if len(request.query_params.getlist("cursor")) > 1:',
    'raise HTTPException(422, "Invalid room cursor")',
), observable_rows(computed_rows(CUR_ITEMS, _home_cursor_param_guard_model), _home_cursor_param_guard_model, CUR_FAULTS),
    _home_cursor_param_guard_model, CUR_FAULTS, gap=240)


def _home_pagination_model(state, fault):
    fetched_count, page_size = state
    has_more = (fetched_count >= page_size) if fault == "ge-has-more" else (fetched_count > page_size)
    returned = fetched_count if fault == "no-slice" else min(fetched_count, page_size)
    has_cursor = True if (fault == "always-cursor") else has_more
    return (has_more, returned, has_cursor)


PAGE_FAULTS = ("ge-has-more", "no-slice", "always-cursor")
PAGE_ITEMS = [
    ("exact-page-50", (50, 50)),
    ("over-page-51", (51, 50)),
    ("exact-page-10", (10, 10)),
    ("over-page-11", (11, 10)),
    ("exact-page-1", (1, 1)),
    ("over-page-2", (2, 1)),
    ("under-page-5", (5, 50)),
    ("empty-page", (0, 50)),
    ("over-page-25", (25, 20)),
    ("exact-page-20", (20, 20)),
]

matrix(HOME_PY, "m133_home_room_pagination", (
    "has_more = len(room_rows) > ROOM_PAGE_SIZE",
    "room_rows = room_rows[:ROOM_PAGE_SIZE]",
    "next_cursor=(",
    "if has_more else None",
), observable_rows(computed_rows(PAGE_ITEMS, _home_pagination_model), _home_pagination_model, PAGE_FAULTS),
    _home_pagination_model, PAGE_FAULTS, gap=8000)


def _home_pending_redemption_gate_model(state, fault):
    role, sort_order, page_size, exists_pending = state
    if not exists_pending:
        return False
    is_owner = True if fault == "allow-non-owner" else (role == "owner")
    in_page = True if fault == "ignore-page-bound" else (sort_order <= page_size)
    return is_owner and in_page


PRG_FAULTS = ("allow-non-owner", "ignore-page-bound")
PRG_ITEMS = [
    (f"{role}-ord{ord_}", (role, ord_, 50, True))
    for role in ("owner", "member", "viewer")
    for ord_ in (1, 25, 50, 51)
]

matrix(HOME_PY, "m133_home_pending_redemptions_owner_page_gate", (
    '"has_pending_redemptions": case((and_(',
    'accessible_room_candidates.c.role == "owner",',
    "accessible_room_candidates.c.sort_order <= ROOM_PAGE_SIZE,",
    "), has_pending_redemptions), else_=False),",
), observable_rows(computed_rows(PRG_ITEMS, _home_pending_redemption_gate_model), _home_pending_redemption_gate_model, PRG_FAULTS),
    _home_pending_redemption_gate_model, PRG_FAULTS, gap=360)


def _home_human_count_filter_model(state, fault):
    user_type = state
    if user_type == "agent" and fault != "include-agents":
        return False
    return True


HCF_FAULTS = ("include-agents",)
HCF_ITEMS = [("agent-excluded", "agent")]

matrix(HOME_PY, "m133_home_human_member_count_excludes_agents", (
    "human_count_select = tagged_select(_HOME_CORE_COLUMNS, \"member_count\", {",
    'User.user_type != "agent",',
), observable_rows(computed_rows(HCF_ITEMS, _home_human_count_filter_model), _home_human_count_filter_model, HCF_FAULTS),
    _home_human_count_filter_model, HCF_FAULTS, gap=400)


def _home_seat_counters_model(state, fault):
    removed_at_set, paused_at_set, group_status = state
    live = 1 if (not removed_at_set or fault == "count-removed-as-live") else 0
    if fault == "count-removed-paused":
        paused_live = 1 if paused_at_set else 0
    else:
        paused_live = 1 if (not removed_at_set and paused_at_set) else 0
    pending = 1 if group_status == "pending" else 0
    added = 1 if group_status == "added" else 0
    removed = 1 if group_status == "removed" else 0
    return (live, paused_live, pending, added, removed)


SC_FAULTS = ("count-removed-as-live", "count-removed-paused")
SC_ITEMS = [
    (f"rem{int(r)}-pau{int(p)}-{gs}", (r, p, gs))
    for r in (True,)
    for p in (False, True)
    for gs in ("pending", "added", "removed")
]

matrix(HOME_PY, "m133_home_seat_live_and_paused_counters", (
    'func.sum(case((AgentSeat.removed_at.is_(None), 1), else_=0)).over(',
    'func.sum(case(((AgentSeat.removed_at.is_(None)) & (AgentSeat.paused_at.is_not(None)), 1), else_=0)).over(',
    'func.sum(case((AgentSeat.group_status == "pending", 1), else_=0)).over(',
    'func.sum(case((AgentSeat.group_status == "added", 1), else_=0)).over(',
    'func.sum(case((AgentSeat.group_status == "removed", 1), else_=0)).over(',
), observable_rows(computed_rows(SC_ITEMS, _home_seat_counters_model), _home_seat_counters_model, SC_FAULTS),
    _home_seat_counters_model, SC_FAULTS, gap=500)


def _home_seat_rank_cap_model(state, fault):
    rank = state
    return True if fault == "ignore-seat-cap" else (rank <= SEATS_PER_ROOM_LIMIT)


SEAT_CAP_FAULTS = ("ignore-seat-cap",)
SEAT_CAP_ITEMS = [(f"rank-{r}", r) for r in (21, 22, 25, 50, 100)]

matrix(HOME_PY, "m133_home_seats_per_room_cap", (
    "_HOME_SEATS_PER_ROOM_LIMIT = 20",
    "seat_candidates.c.seat_room_rank <= _HOME_SEATS_PER_ROOM_LIMIT",
), observable_rows(computed_rows(SEAT_CAP_ITEMS, _home_seat_rank_cap_model), _home_seat_rank_cap_model, SEAT_CAP_FAULTS),
    _home_seat_rank_cap_model, SEAT_CAP_FAULTS, gap=12000)


def _home_redemption_rank_cap_model(state, fault):
    rank = state
    return True if fault == "ignore-redemption-cap" else (rank <= REDEMPTIONS_PER_ROOM_LIMIT)


RED_CAP_FAULTS = ("ignore-redemption-cap",)
RED_CAP_ITEMS = [(f"rank-{r}", r) for r in (21, 22, 25, 50, 100)]

matrix(HOME_PY, "m133_home_redemptions_per_room_cap", (
    "_HOME_REDEMPTIONS_PER_ROOM_LIMIT = 20",
    "ranked_redemptions.c.room_rank <= _HOME_REDEMPTIONS_PER_ROOM_LIMIT",
), observable_rows(computed_rows(RED_CAP_ITEMS, _home_redemption_rank_cap_model), _home_redemption_rank_cap_model, RED_CAP_FAULTS),
    _home_redemption_rank_cap_model, RED_CAP_FAULTS, gap=18000)


def _home_work_state_agg_model(state, fault):
    seat_refs, records, member_room_ids = state
    records_map = dict(records)
    member_set = set(member_room_ids)
    refs = seat_refs if fault == "skip-dedupe" else tuple(dict.fromkeys(seat_refs))
    total = {"working": 0, "blocked": 0, "needs_review": 0}
    per_room = {rid: {"working": 0, "blocked": 0, "needs_review": 0} for rid in member_room_ids}
    seen_order = []
    for rid, sid in refs:
        if rid not in member_set and fault != "include-non-member":
            continue
        ws = records_map.get((rid, sid), "unknown" if fault == "no-idle-default" else "idle")
        seen_order.append((rid, sid, ws))
        if ws in total:
            if rid in per_room:
                per_room[rid][ws] += 1
            total[ws] += 1
    return (tuple(seen_order), tuple(sorted(total.items())))


WSA_FAULTS = ("skip-dedupe", "include-non-member", "no-idle-default")
WSA_ITEMS = [
    ("dedupe-working", ((("r1", "s1"), ("r1", "s1")), ((("r1", "s1"), "working"),), ("r1",))),
    ("dedupe-blocked", ((("r1", "s1"), ("r1", "s1")), ((("r1", "s1"), "blocked"),), ("r1",))),
    ("dedupe-review", ((("r1", "s1"), ("r1", "s1")), ((("r1", "s1"), "needs_review"),), ("r1",))),
    ("non-member-drop", ((("r2", "s9"), ("r1", "s1")), ((("r2", "s9"), "working"), (("r1", "s1"), "idle")), ("r1",))),
    ("non-member-blocked", ((("viewer", "s1"),), ((("viewer", "s1"), "blocked"),), ("owner",))),
    ("missing-defaults-idle", ((("r1", "s2"),), (), ("r1",))),
    ("mixed-dedupe-and-missing", ((("r1", "s1"), ("r1", "s1"), ("r1", "s2")), ((("r1", "s1"), "working"),), ("r1",))),
    ("two-rooms-skip-viewer", ((("o", "s1"), ("v", "s2"), ("m", "s3")), ((("o", "s1"), "working"), (("v", "s2"), "needs_review"), (("m", "s3"), "blocked")), ("o", "m"))),
    ("missing-two-seats", ((("r1", "s1"), ("r1", "s2")), (), ("r1",))),
    ("dup-three-times", ((("r1", "s1"), ("r1", "s1"), ("r1", "s1")), ((("r1", "s1"), "needs_review"),), ("r1",))),
]

matrix(HOME_PY, "m133_home_aggregate_seat_work_states", (
    "def _aggregate_seat_work_states(",
    'idle = SeatWorkStateRecord("idle", None)',
    "for room_id, seat_id in dict.fromkeys(seat_refs):",
    "if room_id not in states_by_room:",
    "record = records.get((room_id, seat_id), idle)",
    "if record.work_state in total_counts:",
), observable_rows(computed_rows(WSA_ITEMS, _home_work_state_agg_model), _home_work_state_agg_model, WSA_FAULTS),
    _home_work_state_agg_model, WSA_FAULTS, gap=650)


def _home_role_projection_model(state, fault):
    role = state
    can_see_work = (role in ("owner", "member", "viewer")) if fault == "viewer-sees-work" else (role in ("owner", "member"))
    can_see_redemptions = (role in ("owner", "member")) if fault == "member-sees-redemptions" else (role == "owner")
    return (can_see_work, can_see_redemptions)


RP_FAULTS = ("viewer-sees-work", "member-sees-redemptions")
RP_ITEMS = [
    ("role-owner", "owner"),
    ("role-member", "member"),
    ("role-viewer", "viewer"),
]

matrix(HOME_PY, "m133_home_role_scoped_projections", (
    "member_room_ids = [",
    'if role_by_room[room_id] in ("owner", "member")',
    'owned_room_ids = [room_id for room_id in room_ids if role_by_room[room_id] == "owner"]',
), observable_rows(computed_rows(RP_ITEMS, _home_role_projection_model), _home_role_projection_model, RP_FAULTS),
    _home_role_projection_model, RP_FAULTS, gap=600)


def _home_redemption_token_stripped_model(state, fault):
    keys = state
    return keys if fault == "leak-invite-token" else tuple(k for k in keys if k != "token")


TOK_FAULTS = ("leak-invite-token",)
TOK_ITEMS = [
    ("dict-with-token", ("id", "token", "status")),
    ("dict-token-only", ("token",)),
    ("dict-with-redeemer", ("id", "redeemer_user_id", "token", "expires_at")),
]

matrix(HOME_PY, "m133_home_redemption_strips_token", (
    "item = redemption.to_dict()",
    'item.pop("token", None)',
    "redemptions_by_room.setdefault(invite_room_id, []).append(HomePendingRedemption(**item))",
), observable_rows(computed_rows(TOK_ITEMS, _home_redemption_token_stripped_model), _home_redemption_token_stripped_model, TOK_FAULTS),
    _home_redemption_token_stripped_model, TOK_FAULTS, gap=360)


def _home_strict_out_forbid_model(state, fault):
    has_extra = state
    if has_extra and fault != "allow-extra-fields":
        return "rejected"
    return "accepted"


EXTRA_FAULTS = ("allow-extra-fields",)
EXTRA_ITEMS = [("extra-field-rejected", True)]

matrix(HOME_PY, "m133_home_strict_out_forbids_extra", (
    "class _StrictOut(BaseModel):",
    'model_config = ConfigDict(extra="forbid")',
), observable_rows(computed_rows(EXTRA_ITEMS, _home_strict_out_forbid_model), _home_strict_out_forbid_model, EXTRA_FAULTS),
    _home_strict_out_forbid_model, EXTRA_FAULTS, gap=240)


def _home_has_pending_short_circuit_model(state, fault):
    has_pending = state
    if fault == "always-query-redemptions":
        return True
    return has_pending


SCQ_FAULTS = ("always-query-redemptions",)
SCQ_ITEMS = [("no-pending-skips-query", False)]

matrix(HOME_PY, "m133_home_pending_query_short_circuit", (
    'has_pending = any(row["has_pending_redemptions"] for row in room_rows)',
    "if has_pending:",
    "ranked_redemptions = select(",
), observable_rows(computed_rows(SCQ_ITEMS, _home_has_pending_short_circuit_model), _home_has_pending_short_circuit_model, SCQ_FAULTS),
    _home_has_pending_short_circuit_model, SCQ_FAULTS, gap=4000)


# ==============================================================================
# 2. backend/app/api/analytics.py
# ==============================================================================

def _analytics_event_schema_model(state, fault):
    event_type, meta_keys, meta_val, extra_field = state
    if extra_field and fault != "allow-extra":
        return "rejected-extra"
    if event_type == "room_enter":
        if meta_keys and fault != "allow-enter-meta":
            return "rejected-meta"
        return "accepted"
    if event_type == "room_create":
        if not meta_keys:
            return "accepted"
        if meta_keys != ("via",):
            return "rejected-meta"
        if meta_val not in ("home_template_drawer", "home_blank_drawer") and fault != "allow-any-via":
            return "rejected-via"
        return "accepted"
    if event_type == "message_send":
        if not meta_keys:
            return "accepted"
        if meta_keys != ("sender_type",):
            return "rejected-meta"
        if meta_val not in ("human", "agent", "system") and fault != "allow-any-sender":
            return "rejected-sender"
        return "accepted"
    return "rejected-type"


ANA_SCHEMA_FAULTS = ("allow-extra", "allow-enter-meta", "allow-any-via", "allow-any-sender")
ANA_SCHEMA_ITEMS = [
    ("enter-extra", ("room_enter", (), None, True)),
    ("enter-meta-body", ("room_enter", ("body",), "secret", False)),
    ("enter-meta-room", ("room_enter", ("name",), "r1", False)),
    ("create-extra", ("room_create", ("via",), "home_blank_drawer", True)),
    ("create-bad-via-api", ("room_create", ("via",), "api", False)),
    ("create-bad-via-cli", ("room_create", ("via",), "cli", False)),
    ("create-bad-via-empty", ("room_create", ("via",), "", False)),
    ("send-extra", ("message_send", ("sender_type",), "human", True)),
    ("send-bad-sender-bot", ("message_send", ("sender_type",), "bot", False)),
    ("send-bad-sender-admin", ("message_send", ("sender_type",), "admin", False)),
    ("send-bad-sender-empty", ("message_send", ("sender_type",), "", False)),
    ("enter-meta-foo", ("room_enter", ("foo",), "bar", False)),
    ("create-bad-via-home", ("room_create", ("via",), "home", False)),
    ("send-bad-sender-unknown", ("message_send", ("sender_type",), "unknown", False)),
]

matrix(ANALYTICS_PY, "m133_analytics_closed_event_schemas", (
    "class EmptyAnalyticsMetadata(BaseModel):",
    'model_config = ConfigDict(extra="forbid")',
    'via: Literal["home_template_drawer", "home_blank_drawer"]',
    'sender_type: Literal["human", "agent", "system"]',
    'Field(discriminator="event_type")',
), observable_rows(computed_rows(ANA_SCHEMA_ITEMS, _analytics_event_schema_model), _analytics_event_schema_model, ANA_SCHEMA_FAULTS),
    _analytics_event_schema_model, ANA_SCHEMA_FAULTS, gap=1400)


def _analytics_room_id_validator_model(state, fault):
    room_id = state
    if room_id is None:
        return "accepted"
    exact = bool(re.fullmatch(r"[A-Za-z0-9_-]{1,36}", room_id))
    if not exact and fault != "skip-exact-machine-id":
        return "rejected"
    return "accepted"


RID_FAULTS = ("skip-exact-machine-id",)
RID_ITEMS = [
    ("empty", ""),
    ("leading-space", " abc"),
    ("trailing-space", "abc "),
    ("newline", "abc\n"),
    ("tab", "a\tb"),
    ("over-36", "a" * 37),
    ("way-over-36", "x" * 64),
    ("slash", "r1/r2"),
    ("dotdot", "../etc"),
    ("space-inside", "r 1"),
    ("ctrl", "r\x001"),
    ("unicode", "房间1"),
    ("quote", "r'1"),
    ("semicolon", "r;1"),
]

matrix(ANALYTICS_PY, "m133_analytics_room_id_exact_machine_text", (
    "room_id: Optional[str] = Field(default=None, max_length=36)",
    "if value is not None and not machine_id_text_is_exact(value, max_length=36):",
    'raise ValueError("room_id must be exact machine text")',
), observable_rows(computed_rows(RID_ITEMS, _analytics_room_id_validator_model), _analytics_room_id_validator_model, RID_FAULTS),
    _analytics_room_id_validator_model, RID_FAULTS, gap=360)


def _analytics_track_guard_model(state, fault):
    room_id, has_viewer_role, meta_len = state
    if room_id is not None and not has_viewer_role and fault != "skip-room-authz":
        return 403
    if meta_len is not None and meta_len > ANALYTICS_METADATA_MAX and fault != "skip-meta-cap":
        return 400
    return 200


TRK_FAULTS = ("skip-room-authz", "skip-meta-cap")
TRK_ITEMS = [
    ("no-role-room-ok-meta", ("r1", False, 10)),
    ("no-role-room-no-meta", ("r1", False, None)),
    ("no-role-room-4096", ("r1", False, 4096)),
    ("viewer-meta-4097", ("r1", True, 4097)),
    ("viewer-meta-8192", ("r1", True, 8192)),
    ("global-meta-4097", (None, False, 4097)),
    ("global-meta-5000", (None, False, 5000)),
    ("no-role-meta-4097", ("r1", False, 4097)),
]

matrix(ANALYTICS_PY, "m133_analytics_track_authz_and_size_bound", (
    "if payload.room_id is not None:",
    'await require_role(payload.room_id, current_user, db, min_role="viewer")',
    "if metadata_json is not None and len(metadata_json) > 4096:",
    'raise HTTPException(status_code=400, detail="metadata too large")',
    "user_id=current_user.id,",
    'return {"ok": True}',
), observable_rows(computed_rows(TRK_ITEMS, _analytics_track_guard_model), _analytics_track_guard_model, TRK_FAULTS),
    _analytics_track_guard_model, TRK_FAULTS, gap=500)


# ==============================================================================
# 3. backend/app/config.py
# ==============================================================================

def _config_parse_trusted_proxies_model(state, fault):
    raw = state
    if isinstance(raw, list):
        return tuple(raw)
    v = raw.strip()
    if not v:
        return ()
    if v.startswith("[") and v.endswith("]") and fault != "skip-json-list":
        try:
            parsed = json.loads(v)
            if isinstance(parsed, list):
                return tuple(str(item).strip() for item in parsed if str(item).strip())
        except Exception:
            pass
    if fault == "skip-comma-trim":
        return tuple(v.split(","))
    return tuple(item.strip() for item in v.split(",") if item.strip())


PROXY_FAULTS = ("skip-json-list", "skip-comma-trim")
PROXY_ITEMS = [
    ("json-two", '["127.0.0.1", "10.0.0.0/8"]'),
    ("json-one-padded", '[" ::1 "]'),
    ("json-with-empty", '["127.0.0.1", "", "  "]'),
    ("csv-padded", " 127.0.0.1 , 10.0.0.0/8 "),
    ("csv-trailing-comma", "127.0.0.1, "),
    ("csv-double-comma", "127.0.0.1,,::1"),
    ("csv-single-padded", "  192.168.0.0/16  "),
    ("json-three", '["10.0.0.0/8","172.16.0.0/12","192.168.0.0/16"]'),
    ("json-empty", "[]"),
    ("csv-leading-comma", ",127.0.0.1"),
]

matrix(CONFIG_PY, "m133_config_parse_trusted_proxies", (
    "def parse_trusted_proxies(cls, v: Any) -> list[str]:",
    'if v.startswith("[") and v.endswith("]"):',
    "parsed = json.loads(v)",
    'return [item.strip() for item in v.split(",") if item.strip()]',
), observable_rows(computed_rows(PROXY_ITEMS, _config_parse_trusted_proxies_model), _config_parse_trusted_proxies_model, PROXY_FAULTS),
    _config_parse_trusted_proxies_model, PROXY_FAULTS, gap=500)


def _config_ws_ticket_ttl_model(state, fault):
    val = state
    if fault == "allow-zero-ws-ttl":
        return 0 <= val <= 60
    if fault == "allow-over-60-ws-ttl":
        return 1 <= val <= 120
    return 1 <= val <= 60


WS_TTL_FAULTS = ("allow-zero-ws-ttl", "allow-over-60-ws-ttl")
WS_TTL_ITEMS = [
    ("zero", 0),
    ("val-61", 61),
    ("val-90", 90),
    ("val-120", 120),
]

matrix(CONFIG_PY, "m133_config_ws_ticket_ttl_bounds", (
    "def validate_ws_ticket_ttl(cls, value: int) -> int:",
    "if not 1 <= value <= 60:",
    'raise ValueError("MAPR_AUTH_WS_TICKET_TTL_SECONDS must be between 1 and 60 seconds")',
), observable_rows(computed_rows(WS_TTL_ITEMS, _config_ws_ticket_ttl_model), _config_ws_ticket_ttl_model, WS_TTL_FAULTS),
    _config_ws_ticket_ttl_model, WS_TTL_FAULTS, gap=240)


def _config_agent_token_ttl_model(state, fault):
    val = state
    if val is None:
        return True
    if fault == "allow-zero-agent-ttl":
        return 0 <= val <= AGENT_TOKEN_TTL_ABS_MAX
    if fault == "allow-over-7d-agent-ttl":
        return 1 <= val <= AGENT_TOKEN_TTL_ABS_MAX * 2
    return 1 <= val <= AGENT_TOKEN_TTL_ABS_MAX


ATT_TTL_FAULTS = ("allow-zero-agent-ttl", "allow-over-7d-agent-ttl")
ATT_TTL_ITEMS = [
    ("zero", 0),
    ("over-by-1", AGENT_TOKEN_TTL_ABS_MAX + 1),
    ("over-8d", 60 * 24 * 8),
    ("over-10d", 60 * 24 * 10),
    ("over-14d", 60 * 24 * 14),
]

matrix(CONFIG_PY, "m133_config_agent_token_ttl_bounds", (
    "AGENT_TOKEN_TTL_ABSOLUTE_MAX_MINUTES = 60 * 24 * 7",
    "def validate_agent_token_ttl(cls, value: int | None) -> int | None:",
    "if not 1 <= value <= AGENT_TOKEN_TTL_ABSOLUTE_MAX_MINUTES:",
), observable_rows(computed_rows(ATT_TTL_ITEMS, _config_agent_token_ttl_model), _config_agent_token_ttl_model, ATT_TTL_FAULTS),
    _config_agent_token_ttl_model, ATT_TTL_FAULTS, gap=3800)


def _config_agent_token_ttl_max_model(state, fault):
    val = state
    if fault == "allow-zero-max":
        return 0 <= val <= AGENT_TOKEN_TTL_ABS_MAX
    if fault == "allow-over-max":
        return 1 <= val <= AGENT_TOKEN_TTL_ABS_MAX * 2
    return 1 <= val <= AGENT_TOKEN_TTL_ABS_MAX


ATTM_FAULTS = ("allow-zero-max", "allow-over-max")
ATTM_ITEMS = [
    ("zero", 0),
    ("over-by-1", AGENT_TOKEN_TTL_ABS_MAX + 1),
    ("over-8d", 60 * 24 * 8),
    ("over-14d", 60 * 24 * 14),
]

matrix(CONFIG_PY, "m133_config_agent_token_ttl_max_bounds", (
    "def validate_agent_token_ttl_max(cls, value: int) -> int:",
    "if not 1 <= value <= AGENT_TOKEN_TTL_ABSOLUTE_MAX_MINUTES:",
), observable_rows(computed_rows(ATTM_ITEMS, _config_agent_token_ttl_max_model), _config_agent_token_ttl_max_model, ATTM_FAULTS),
    _config_agent_token_ttl_max_model, ATTM_FAULTS, gap=240)


def _config_agent_ttl_relation_model(state, fault):
    ttl, ttl_max = state
    if ttl is not None and ttl > ttl_max and fault != "skip-relation-check":
        return "rejected"
    return "accepted"


REL_FAULTS = ("skip-relation-check",)
REL_ITEMS = [
    (f"t{t}-m{m}", (t, m))
    for t, m in ((61, 60), (1440, 60), (10080, 1440), (2, 1), (500, 499), (120, 60))
]

matrix(CONFIG_PY, "m133_config_agent_token_ttl_relation", (
    "def validate_agent_token_ttl_relation(self) -> \"Settings\":",
    "self.agent_token_ttl_minutes is not None",
    "and self.agent_token_ttl_minutes > self.agent_token_ttl_max_minutes",
), observable_rows(computed_rows(REL_ITEMS, _config_agent_ttl_relation_model), _config_agent_ttl_relation_model, REL_FAULTS),
    _config_agent_ttl_relation_model, REL_FAULTS, gap=240)


def _config_orphan_grace_model(state, fault):
    val = state
    if val < 0 and fault != "allow-negative-grace":
        return "rejected"
    return "accepted"


GRACE_FAULTS = ("allow-negative-grace",)
GRACE_ITEMS = [(f"neg-{v}", -v) for v in (1, 10, 60, 3600)]

matrix(CONFIG_PY, "m133_config_file_orphan_grace_non_negative", (
    "def validate_file_orphan_grace_seconds(cls, value: int) -> int:",
    "if value < 0:",
    'raise ValueError("MAPR_FILE_ORPHAN_GRACE_SECONDS must be non-negative")',
), observable_rows(computed_rows(GRACE_ITEMS, _config_orphan_grace_model), _config_orphan_grace_model, GRACE_FAULTS),
    _config_orphan_grace_model, GRACE_FAULTS, gap=240)


def _config_prod_secrets_model(state, fault):
    env_raw, key, email_provider = state
    env = env_raw.strip().lower()
    if env in DEV_ENVS and fault != "enforce-in-dev":
        return "accepted"
    stripped = key.strip()
    if (not stripped or key != stripped) and fault != "skip-whitespace-check":
        return "rejected-whitespace"
    if len(stripped) < 32 and fault != "skip-length-check":
        return "rejected-length"
    if stripped.lower() in INSECURE_SECRETS and fault != "skip-blacklist-check":
        return "rejected-blacklist"
    if len(set(stripped)) < 4 and fault != "skip-entropy-check":
        return "rejected-entropy"
    if email_provider.strip().lower() == "console" and fault != "allow-console-email":
        return "rejected-console-email"
    return "accepted"


SEC_FAULTS = (
    "enforce-in-dev",
    "skip-whitespace-check",
    "skip-length-check",
    "skip-blacklist-check",
    "skip-entropy-check",
    "allow-console-email",
)
STRONG_KEY = "a1b2c3d4e5f6g7h8i9j0k1l2m3n4o5p6"
SEC_ITEMS = (
    [(f"dev-exempt-{e}", (e, "dev-change-me", "console")) for e in ("development", "DEVELOPMENT", " test ", "testing", "dev")]
    + [(f"prod-bl-{i}", ("production", s, "resend")) for i, s in enumerate(INSECURE_SECRETS)]
    + [
        ("prod-empty", ("production", "", "resend")),
        ("prod-spaces", ("production", "   ", "resend")),
        ("prod-leading-ws", ("production", " " + STRONG_KEY, "resend")),
        ("prod-trailing-ws", ("production", STRONG_KEY + " ", "resend")),
        ("prod-len-31", ("production", "a1b2c3d4" * 3 + "e5f6g7h", "resend")),
        ("prod-len-16", ("production", "a1b2c3d4e5f6g7h8", "resend")),
        ("prod-len-1", ("production", "x", "resend")),
        ("prod-entropy-1", ("production", "a" * 32, "resend")),
        ("prod-entropy-2", ("production", "ab" * 16, "resend")),
        ("prod-entropy-3", ("production", "abc" * 11, "resend")),
        ("prod-console-lower", ("production", STRONG_KEY, "console")),
        ("prod-console-upper", ("production", STRONG_KEY, " CONSOLE ")),
        ("staging-console", ("staging", STRONG_KEY, "console")),
        ("staging-short", ("staging", "short-key", "resend")),
        ("staging-entropy-2", ("staging", "xy" * 20, "resend")),
        ("staging-leading-ws", ("staging", "\t" + STRONG_KEY, "resend")),
        ("prod-bl-upper-placeholder", ("production", "REPLACE-WITH-OPENSSL-RAND-HEX-32-IN-PRODUCTION", "resend")),
        ("prod-bl-mixed-placeholder", ("production", "Replace-With-OpenSSL-Rand-Hex-32-In-Production", "resend")),
        ("prod-len-31-staging", ("staging", "0123456789abcdef0123456789abcde", "resend")),
        ("prod-entropy-3-staging", ("staging", "123" * 12, "resend")),
        ("prod-trailing-nl", ("production", STRONG_KEY + "\n", "resend")),
        ("custom-env-console", ("canary", STRONG_KEY, "console")),
    ]
)

matrix(CONFIG_PY, "m133_config_production_secret_guards", (
    "def validate_production_secrets(self) -> \"Settings\":",
    'if env not in ("development", "test", "testing", "dev"):',
    "if not stripped or key != stripped:",
    "if len(stripped) < 32:",
    "if stripped.lower() in INSECURE_SECRET_BLACKLIST:",
    "if len(set(stripped)) < 4:",
    'if (self.email_provider or "").strip().lower() == "console":',
), observable_rows(computed_rows(SEC_ITEMS, _config_prod_secrets_model), _config_prod_secrets_model, SEC_FAULTS),
    _config_prod_secrets_model, SEC_FAULTS, gap=500)


# Extra cross-product matrices on config.py, analytics.py, and home_summary.py
def _config_blacklist_exact_model(state, fault):
    candidate = state
    if fault == "drop-blacklist-casefold":
        return candidate in INSECURE_SECRETS
    return candidate.lower() in INSECURE_SECRETS


BL_FAULTS = ("drop-blacklist-casefold",)
BL_ITEMS = [(f"upper-{i}", s.upper()) for i, s in enumerate(INSECURE_SECRETS)] + [
    (f"title-{i}", s.title()) for i, s in enumerate(INSECURE_SECRETS)
]

matrix(CONFIG_PY, "m133_config_secret_blacklist_casefold", (
    "INSECURE_SECRET_BLACKLIST = {",
    "if stripped.lower() in INSECURE_SECRET_BLACKLIST:",
), observable_rows(computed_rows(BL_ITEMS, _config_blacklist_exact_model), _config_blacklist_exact_model, BL_FAULTS),
    _config_blacklist_exact_model, BL_FAULTS, gap=5500)


def _config_default_posture_model(state, fault):
    field = state
    defaults = {
        "auth_ws_allow_legacy_bearer": False,
        "auth_ws_ticket_ttl_seconds": 45,
        "auth_token_ttl_minutes": 1440,
        "message_retention_days": 15,
        "email_otp_ttl_seconds": 600,
        "email_otp_cooldown_seconds": 60,
        "smtp_use_ssl": True,
        "environment": "development",
        "env_prefix": "MAPR_",
    }
    if fault == "flip-legacy-bearer":
        defaults["auth_ws_allow_legacy_bearer"] = True
    elif fault == "disable-smtp-ssl":
        defaults["smtp_use_ssl"] = False
    return defaults[field]


DEF_FAULTS = ("flip-legacy-bearer", "disable-smtp-ssl")
DEF_ITEMS = [
    ("legacy-bearer-off", "auth_ws_allow_legacy_bearer"),
    ("smtp-ssl-on", "smtp_use_ssl"),
]

matrix(CONFIG_PY, "m133_config_default_security_posture", (
    "auth_ws_ticket_ttl_seconds: int = 45",
    "auth_ws_allow_legacy_bearer: bool = False",
    "smtp_use_ssl: bool = True",
    'model_config = {"env_file": ".env", "env_prefix": "MAPR_"}',
), observable_rows(computed_rows(DEF_ITEMS, _config_default_posture_model), _config_default_posture_model, DEF_FAULTS),
    _config_default_posture_model, DEF_FAULTS, gap=1200)


def _home_empty_response_model(state, fault):
    room_count, has_cursor = state
    if room_count == 0:
        if fault == "non-zero-empty-work":
            return (0, 0, 1, "model" if has_cursor else "json")
        return (0, 0, 0, "model" if has_cursor else "json")
    return (room_count, room_count, 0, "model")


EMP_FAULTS = ("non-zero-empty-work",)
EMP_ITEMS = [
    ("empty-no-cursor", (0, False)),
    ("empty-with-cursor", (0, True)),
]

matrix(HOME_PY, "m133_home_empty_response_zeroed", (
    "if not room_ids:",
    "empty = HomeSummaryResponse(",
    "rooms=[], room_summaries={}, work_state_summary=WorkStateSummary(working=0, blocked=0, needs_review=0)",
    "return empty if cursor is not None else JSONResponse(empty.model_dump(exclude_unset=True))",
), observable_rows(computed_rows(EMP_ITEMS, _home_empty_response_model), _home_empty_response_model, EMP_FAULTS),
    _home_empty_response_model, EMP_FAULTS, gap=240)


def _home_viewer_no_work_state_model(state, fault):
    role, has_live_seat = state
    in_work_map = (role in ("owner", "member", "viewer")) if fault == "leak-work-to-viewer" else (role in ("owner", "member"))
    if in_work_map:
        return ("summary-present", "states-present" if has_live_seat else "states-empty")
    return (None, None)


VW_FAULTS = ("leak-work-to-viewer",)
VW_ITEMS = [
    ("viewer-with-seat", ("viewer", True)),
    ("viewer-no-seat", ("viewer", False)),
]

matrix(HOME_PY, "m133_home_viewer_omits_work_states", (
    "work_summary = None",
    "work_states = None",
    "if room.id in work_counts_by_room:",
    "work_summary = WorkStateSummary(**work_counts_by_room[room.id])",
    "work_states = work_states_by_room.get(room.id, [])",
), observable_rows(computed_rows(VW_ITEMS, _home_viewer_no_work_state_model), _home_viewer_no_work_state_model, VW_FAULTS),
    _home_viewer_no_work_state_model, VW_FAULTS, gap=240)


def _home_activity_count_matches_items_model(state, fault):
    n = state
    return (n + 1) if fault == "off-by-one-count" else n


ACT_CNT_FAULTS = ("off-by-one-count",)
ACT_CNT_ITEMS = [(f"items-{n}", n) for n in (0, 1, 2, 3, 4, 5)]

matrix(HOME_PY, "m133_home_activity_summary_count_exact", (
    "activity_summary=HomeActivitySummary(",
    "room_id=room.id,",
    "items=activity_items,",
    "count=len(activity_items),",
), observable_rows(computed_rows(ACT_CNT_ITEMS, _home_activity_count_matches_items_model), _home_activity_count_matches_items_model, ACT_CNT_FAULTS),
    _home_activity_count_matches_items_model, ACT_CNT_FAULTS, gap=240)


def _analytics_exclude_none_model(state, fault):
    payload = state
    if payload is None:
        return None
    if fault == "keep-none-values":
        return json.dumps(dict(payload))
    return json.dumps({k: v for k, v in payload if v is not None})


EX_NONE_FAULTS = ("keep-none-values",)
EX_NONE_ITEMS = [
    ("via-with-none", (("via", "home_blank_drawer"), ("extra", None))),
    ("sender-with-none", (("sender_type", "human"), ("extra", None))),
    ("only-none", (("a", None),)),
]

matrix(ANALYTICS_PY, "m133_analytics_metadata_excludes_none", (
    "metadata_json = (",
    "json.dumps(payload.metadata.model_dump(exclude_none=True))",
    "if payload.metadata is not None",
    "else None",
), observable_rows(computed_rows(EX_NONE_ITEMS, _analytics_exclude_none_model), _analytics_exclude_none_model, EX_NONE_FAULTS),
    _analytics_exclude_none_model, EX_NONE_FAULTS, gap=240)


def _home_seat_status_cross_model(state, fault):
    role, has_seat, removed, paused, status = state
    can_work = (role in ("owner", "member")) if fault != "viewer-work" else True
    live = (has_seat and not removed) if fault != "dead-live" else has_seat
    paused_live = (has_seat and not removed and paused) if fault != "dead-paused" else (has_seat and paused)
    return (can_work, live, paused_live, status if has_seat else None)


SS_CROSS_FAULTS = ("viewer-work", "dead-live", "dead-paused")
SS_CROSS_ITEMS = [
    (f"{r}-h{int(h)}-rm{int(rm)}-p{int(p)}-{st}", (r, h, rm, p, st))
    for r in ("owner", "member", "viewer")
    for h in (True,)
    for rm in (False, True)
    for p in (False, True)
    for st in ("pending", "added", "removed")
]

matrix(HOME_PY, "m133_home_role_seat_status_matrix", (
    "seat_count=totals[\"live\"],",
    "total_seat_count=totals[\"total\"],",
    "seat_status_counts=SeatStatusCounts(**status_counts),",
    "paused_seat_count=totals[\"paused_live\"],",
), observable_rows(computed_rows(SS_CROSS_ITEMS, _home_seat_status_cross_model), _home_seat_status_cross_model, SS_CROSS_FAULTS),
    _home_seat_status_cross_model, SS_CROSS_FAULTS, gap=280)


def _config_env_secret_cross_model(state, fault):
    env, key_kind, provider = state
    is_dev = env in DEV_ENVS
    if is_dev:
        return "allowed"
    if key_kind == "weak" and fault != "allow-weak":
        return "blocked-weak"
    if key_kind == "short" and fault != "allow-short":
        return "blocked-short"
    if key_kind == "ws" and fault != "allow-ws":
        return "blocked-ws"
    if provider == "console" and fault != "allow-console":
        return "blocked-console"
    return "allowed"


ENV_CROSS_FAULTS = ("allow-weak", "allow-short", "allow-ws", "allow-console")
ENV_CROSS_ITEMS = [
    (f"{e}-{k}-{p}", (e, k, p))
    for e in ("production", "staging", "prod", "preview", "canary")
    for k in ("strong", "weak", "short", "ws")
    for p in ("resend", "smtp", "console")
]

matrix(CONFIG_PY, "m133_config_non_dev_env_secret_matrix", (
    'if env not in ("development", "test", "testing", "dev"):',
    "stripped = key.strip()",
    "if len(stripped) < 32:",
    'if (self.email_provider or "").strip().lower() == "console":',
), observable_rows(computed_rows(ENV_CROSS_ITEMS, _config_env_secret_cross_model), _config_env_secret_cross_model, ENV_CROSS_FAULTS),
    _config_env_secret_cross_model, ENV_CROSS_FAULTS, gap=700)


def _home_room_access_role_filter_model(state, fault):
    role, is_active = state
    role_ok = role in ("viewer", "member", "owner") if fault != "allow-unknown-role" else True
    active_ok = is_active if fault != "allow-inactive-room" else True
    return role_ok and active_ok


ACC_FAULTS = ("allow-unknown-role", "allow-inactive-room")
ACC_ITEMS = [
    (f"{r}-act{int(a)}", (r, a))
    for r in ("owner", "member", "viewer", "guest", "none", "")
    for a in (False, True)
]

matrix(HOME_PY, "m133_home_room_access_active_role_filter", (
    'RoomPermission.role.in_(("viewer", "member", "owner")),',
    "Room.is_active == True,  # noqa: E712",
    "room_page_after(cursor),",
), observable_rows(computed_rows(ACC_ITEMS, _home_room_access_role_filter_model), _home_room_access_role_filter_model, ACC_FAULTS),
    _home_room_access_role_filter_model, ACC_FAULTS, gap=240)


def _analytics_full_event_matrix_model(state, fault):
    event_type, room_id_ok, role_ok, meta_state = state
    if not room_id_ok and fault != "skip-rid":
        return 422
    if not role_ok and fault != "skip-role":
        return 403
    if meta_state == "oversized" and fault != "skip-size":
        return 400
    if meta_state == "bad-value" and fault != "skip-enum":
        return 422
    return 200


ANA_FULL_FAULTS = ("skip-rid", "skip-role", "skip-size", "skip-enum")
ANA_FULL_ITEMS = [
    (f"{et}-rid{int(rk)}-ro{int(rl)}-{ms}", (et, rk, rl, ms))
    for et in ("room_enter", "room_create", "message_send")
    for rk in (False, True)
    for rl in (False, True)
    for ms in ("none", "ok", "bad-value", "oversized")
]

matrix(ANALYTICS_PY, "m133_analytics_full_pipeline_matrix", (
    '@router.post("/track")',
    "async def track_event(",
    "if payload.room_id is not None:",
    'await require_role(payload.room_id, current_user, db, min_role="viewer")',
    "if metadata_json is not None and len(metadata_json) > 4096:",
    "db.add(event)",
    "await db.commit()",
), observable_rows(computed_rows(ANA_FULL_ITEMS, _analytics_full_event_matrix_model), _analytics_full_event_matrix_model, ANA_FULL_FAULTS),
    _analytics_full_event_matrix_model, ANA_FULL_FAULTS, gap=500)


def _config_ttl_full_cross_model(state, fault):
    ws_ttl, agent_ttl, agent_max, grace = state
    if not (1 <= ws_ttl <= 60) and fault != "skip-ws":
        return "bad-ws"
    if not (1 <= agent_max <= AGENT_TOKEN_TTL_ABS_MAX) and fault != "skip-max":
        return "bad-max"
    if agent_ttl is not None and not (1 <= agent_ttl <= AGENT_TOKEN_TTL_ABS_MAX) and fault != "skip-agent":
        return "bad-agent"
    if agent_ttl is not None and agent_ttl > agent_max and fault != "skip-rel":
        return "bad-rel"
    if grace < 0 and fault != "skip-grace":
        return "bad-grace"
    return "ok"


TTL_CROSS_FAULTS = ("skip-ws", "skip-max", "skip-agent", "skip-rel", "skip-grace")
TTL_CROSS_ITEMS = [
    ("bad-ws-0", (0, 60, 120, 0)),
    ("bad-ws-61", (61, 60, 120, 0)),
    ("bad-ws-neg", (-1, 60, 120, 0)),
    ("bad-max-0", (45, None, 0, 0)),
    ("bad-max-over", (45, None, 10081, 0)),
    ("bad-max-neg", (45, None, -5, 0)),
    ("bad-agent-0", (45, 0, 120, 0)),
    ("bad-agent-over", (45, 10081, 10080, 0)),
    ("bad-agent-neg", (45, -1, 120, 0)),
    ("bad-rel-1", (45, 121, 120, 0)),
    ("bad-rel-2", (45, 1440, 60, 0)),
    ("bad-rel-3", (45, 10080, 1440, 0)),
    ("bad-grace-1", (45, 60, 120, -1)),
    ("bad-grace-2", (45, None, 120, -3600)),
    ("bad-ws-and-grace", (0, 60, 120, -1)),
    ("bad-agent-and-rel", (45, 20000, 120, 0)),
    ("bad-max-and-rel", (45, 60, 0, 0)),
    ("bad-ws-and-max", (99, None, 0, 0)),
]

matrix(CONFIG_PY, "m133_config_ttl_and_grace_cross", (
    "def validate_ws_ticket_ttl(cls, value: int) -> int:",
    "def validate_agent_token_ttl(cls, value: int | None) -> int | None:",
    "def validate_agent_token_ttl_max(cls, value: int) -> int:",
    "def validate_agent_token_ttl_relation(self) -> \"Settings\":",
    "def validate_file_orphan_grace_seconds(cls, value: int) -> int:",
), observable_rows(computed_rows(TTL_CROSS_ITEMS, _config_ttl_full_cross_model), _config_ttl_full_cross_model, TTL_CROSS_FAULTS),
    _config_ttl_full_cross_model, TTL_CROSS_FAULTS, gap=500)


def _home_seat_owner_coalesce_model(state, fault):
    helper_owner, user_owner = state
    if fault == "ignore-helper-owner":
        return user_owner
    return helper_owner if helper_owner is not None else user_owner


COAL_FAULTS = ("ignore-helper-owner",)
COAL_ITEMS = [
    ("helper-wins-both", ("h1", "u1")),
    ("helper-wins-over-none", ("h1", None)),
    ("helper-wins-diff", ("owner-a", "owner-b")),
]

matrix(HOME_PY, "m133_home_seat_owner_coalesce", (
    'func.coalesce(HelperDevice.owner_user_id, User.owner_user_id).label("seat_owner_user_id"),',
), observable_rows(computed_rows(COAL_ITEMS, _home_seat_owner_coalesce_model), _home_seat_owner_coalesce_model, COAL_FAULTS),
    _home_seat_owner_coalesce_model, COAL_FAULTS, gap=240)


def _home_activity_limit_model(state, fault):
    return 10 if fault == "double-activity-limit" else ACTIVITY_LIMIT


ACTL_FAULTS = ("double-activity-limit",)
ACTL_ITEMS = [("limit-5", 5)]

matrix(HOME_PY, "m133_home_activity_limit_constant", (
    "_ACTIVITY_LIMIT = 5",
    "activity_by_room = await activity_service.batched_activity_summaries(",
    "db, transport_by_room, limit=_ACTIVITY_LIMIT",
), observable_rows(computed_rows(ACTL_ITEMS, _home_activity_limit_model), _home_activity_limit_model, ACTL_FAULTS),
    _home_activity_limit_model, ACTL_FAULTS, gap=19000)


def _home_core_union_sections_model(state, fault):
    sections = state
    if fault == "drop-member-count":
        return tuple(s for s in sections if s != "member_count")
    return sections


SEC_UNION_FAULTS = ("drop-member-count",)
SEC_UNION_ITEMS = [("three-sections", ("room", "member_count", "seat"))]

matrix(HOME_PY, "m133_home_core_union_all_sections", (
    "core_rows = (await db.execute(",
    "union_all(room_select, human_count_select, seat_select)",
    ")).mappings().all()",
), observable_rows(computed_rows(SEC_UNION_ITEMS, _home_core_union_sections_model), _home_core_union_sections_model, SEC_UNION_FAULTS),
    _home_core_union_sections_model, SEC_UNION_FAULTS, gap=240)


def _config_otp_defaults_model(state, fault):
    key = state
    if key == "ttl":
        return 60 if fault == "shrink-otp-ttl" else 600
    if key == "cooldown":
        return 0 if fault == "drop-otp-cooldown" else 60
    return 0


OTP_FAULTS = ("shrink-otp-ttl", "drop-otp-cooldown")
OTP_ITEMS = [("otp-ttl", "ttl"), ("otp-cooldown", "cooldown")]

matrix(CONFIG_PY, "m133_config_email_otp_defaults", (
    "email_otp_ttl_seconds: int = 600",
    "email_otp_cooldown_seconds: int = 60",
), observable_rows(computed_rows(OTP_ITEMS, _config_otp_defaults_model), _config_otp_defaults_model, OTP_FAULTS),
    _config_otp_defaults_model, OTP_FAULTS, gap=240)


def _home_seat_non_negative_schema_model(state, fault):
    val = state
    if val < 0 and fault != "allow-neg-count":
        return "rejected"
    return "accepted"


NN_FAULTS = ("allow-neg-count",)
NN_ITEMS = [("neg-pending", -1), ("neg-added", -2), ("neg-removed", -3)]

matrix(HOME_PY, "m133_home_seat_status_counts_non_negative", (
    "class SeatStatusCounts(_StrictOut):",
    "pending: int = Field(default=0, ge=0)",
    "added: int = Field(default=0, ge=0)",
    "removed: int = Field(default=0, ge=0)",
), observable_rows(computed_rows(NN_ITEMS, _home_seat_non_negative_schema_model), _home_seat_non_negative_schema_model, NN_FAULTS),
    _home_seat_non_negative_schema_model, NN_FAULTS, gap=240)


def run_checks(*, mutate: bool = False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
