"""Bounded Wave 187B backend auth, activity, agent, workstream, pagination, and helper contracts (model141).

Anchors only already-merged production files from Wave 187B (9938748) on origin/main,
zero overlap with all open PRs (#585/#588/#591/#596/#597/#598):

- backend/app/activity/service.py
- backend/app/activity/workstream_codec.py
- backend/app/activity/workstream_storage.py
- backend/app/agent/service.py
- backend/app/auth/google_oauth.py
- backend/app/auth/rate_limit_fallback.py
- backend/app/auth/routes.py
- backend/app/core/pagination.py
- backend/app/helper/work_state_routes.py

All family IDs use the unique prefix ``m141_`` to avoid collisions.
"""

from collections import defaultdict
from itertools import product

from model126_backend178b_delivery_routine_share_bounds import register_matrix

MODEL = "wave204a-backend187b-auth-activity-workstream-bounds"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []

ACTIVITY_SVC = "backend/app/activity/service.py"
WORKSTREAM_CODEC = "backend/app/activity/workstream_codec.py"
WORKSTREAM_STORAGE = "backend/app/activity/workstream_storage.py"
AGENT_SVC = "backend/app/agent/service.py"
GOOGLE_OAUTH = "backend/app/auth/google_oauth.py"
RATE_LIMIT_FB = "backend/app/auth/rate_limit_fallback.py"
AUTH_ROUTES = "backend/app/auth/routes.py"
PAGINATION = "backend/app/core/pagination.py"
WORK_STATE_ROUTES = "backend/app/helper/work_state_routes.py"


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
# 1. backend/app/activity/workstream_codec.py
# ==============================================================================

def _wsc_ordering_wire_model(state, fault):
    has_epoch, has_seq, hex_fp, version_ok, updated_gt0, hb_ge1 = state
    if not version_ok and fault != "skip-version":
        return "reject_version"
    if not updated_gt0 and fault != "skip-updated-at":
        return "reject_updated_at"
    if not hb_ge1 and fault != "skip-hb":
        return "reject_hb"
    if (has_epoch != has_seq) and fault != "skip-ordering-pair":
        return "reject_pair"
    if not hex_fp and fault != "skip-hex-fp":
        return "reject_fp"
    return "ordered" if has_epoch else "unordered"


WSC_OW_FAULTS = ("skip-version", "skip-updated-at", "skip-hb", "skip-ordering-pair", "skip-hex-fp")
WSC_OW_ITEMS = [
    (f"e{int(e)}-s{int(s)}-fp{int(fp)}-v{int(v)}-u{int(u)}-h{int(h)}", (e, s, fp, v, u, h))
    for e, s, fp, v, u, h in product((False, True), repeat=6)
    if (int(not v) + int(not u) + int(not h) + int(e != s) + int(not fp)) <= 1
]

matrix(WORKSTREAM_CODEC, "m141_wsc_ordering_pair_and_hex_fp", (
    "class _StoredWire(_Strict):",
    "v: Literal[1]",
    "updated_at: int = Field(strict=True, gt=0, le=2**63 - 1)",
    "collapsed_heartbeats: int = Field(strict=True, ge=1)",
    "if (self.epoch is None) != (self.seq is None):",
    'if any(ch not in "0123456789abcdef" for ch in value):',
), observable_rows(computed_rows(WSC_OW_ITEMS, _wsc_ordering_wire_model), _wsc_ordering_wire_model, WSC_OW_FAULTS),
    _wsc_ordering_wire_model, WSC_OW_FAULTS, gap=1400)


def _wsc_storable_wire_model(state, fault):
    kind, within_cap, has_nul, has_surrogate, nonfinite, seat_match = state
    if kind == "bytes":
        if (not within_cap or has_nul) and fault != "skip-bytes-guard":
            return "reject_wire"
    elif kind == "str":
        if (not within_cap or has_nul or has_surrogate) and fault != "skip-str-guard":
            return "reject_wire"
    else:
        if fault != "skip-non-str":
            return "reject_type"
    if nonfinite and fault != "skip-nonfinite":
        return "reject_nonfinite"
    if not seat_match and fault != "skip-seat-match":
        return "reject_seat"
    return "accept"


WSC_SW_FAULTS = ("skip-bytes-guard", "skip-str-guard", "skip-non-str", "skip-nonfinite", "skip-seat-match")
WSC_SW_ITEMS = [
    (f"{k}-cap{int(cap)}-nul{int(nul)}-sur{int(sur)}-nf{int(nf)}-sm{int(sm)}", (k, cap, nul, sur, nf, sm))
    for k in ("bytes", "str", "other")
    for cap, nul, sur, nf, sm in product((False, True), repeat=5)
    if (k != "bytes" or (not sur and (int(not cap) + int(nul) + int(nf) + int(not sm)) <= 1))
    and (k != "str" or (int(not cap) + int(nul) + int(sur) + int(nf) + int(not sm)) <= 1)
    and (k != "other" or (cap and not nul and not sur and not nf and sm))
]

matrix(WORKSTREAM_CODEC, "m141_wsc_storable_wire_input", (
    "def _is_storable_wire_input(raw: object) -> bool:",
    'return len(raw) <= _MAX_STORED_WIRE_BYTES and b"\\0" not in raw',
    "and not any(0xD800 <= ord(ch) <= 0xDFFF for ch in raw)",
    "if not isinstance(raw, str) or json_text_has_nonfinite_number(raw):",
    'if not isinstance(data, dict) or data.get("seat_id") != seat_id:',
), observable_rows(computed_rows(WSC_SW_ITEMS, _wsc_storable_wire_model), _wsc_storable_wire_model, WSC_SW_FAULTS),
    _wsc_storable_wire_model, WSC_SW_FAULTS, gap=1200)


# ==============================================================================
# 2. backend/app/activity/workstream_storage.py
# ==============================================================================

def _wss_lua_write_model(state, fault):
    has_current, has_ordering, epoch_cmp, seq_cmp, fp_same, ts_cmp = state
    if not has_current:
        return "write_1"
    if has_ordering:
        if epoch_cmp == "lt" and fault != "skip-epoch-lt":
            return "reject_0"
        if epoch_cmp == "eq":
            if seq_cmp == "lt" and fault != "skip-seq-lt":
                return "reject_0"
            if seq_cmp == "eq":
                if fp_same and fault != "skip-fp-dup":
                    return "dup_2"
                if not fp_same and fault != "skip-fp-conflict":
                    return "reject_0"
        return "write_1"
    if ts_cmp == "lt" and fault != "skip-ts-lt":
        return "reject_0"
    return "write_1"


WSS_LW_FAULTS = ("skip-epoch-lt", "skip-seq-lt", "skip-fp-dup", "skip-fp-conflict", "skip-ts-lt")
WSS_LW_ITEMS = [
    (f"cur{int(cur)}-ord{int(ord_)}-e{ec}-s{sc}-fp{int(fp)}-t{tc}", (cur, ord_, ec, sc, fp, tc))
    for cur in (False, True)
    for ord_ in (False, True)
    for ec in ("lt", "eq", "gt")
    for sc in ("lt", "eq", "gt")
    for fp in (False, True)
    for tc in ("lt", "eq", "gt")
    if cur and (
        (ord_ and (
            (ec in ("lt", "gt") and sc == "eq" and not fp and tc == "eq")
            or (ec == "eq" and tc == "eq" and (sc != "eq" or True))
        ))
        or (not ord_ and ec == "eq" and sc == "eq" and not fp)
    )
]

matrix(WORKSTREAM_STORAGE, "m141_wss_lua_write_if_newer", (
    "if candidate_epoch ~= '' and candidate_seq ~= '' and remote_epoch and remote_seq then",
    "if numstr_lt(candidate_epoch, remote_epoch) then",
    "if numstr_lt(candidate_seq, remote_seq) then",
    "if remote_fingerprint == candidate_fingerprint then",
    "if numstr_lt(candidate_updated_at, remote_updated_at) then",
    "return 1",
), observable_rows(computed_rows(WSS_LW_ITEMS, _wss_lua_write_model), _wss_lua_write_model, WSS_LW_FAULTS),
    _wss_lua_write_model, WSS_LW_FAULTS, gap=1400)


def _wss_breaker_allows_model(state, fault):
    is_num, is_bool, is_finite, cb_state, cooloff_elapsed = state
    if (not is_num or is_bool or not is_finite) and fault != "skip-num-guard":
        return "deny"
    if cb_state == "open":
        if not cooloff_elapsed and fault != "skip-cooloff":
            return "deny"
        if fault != "skip-half-open":
            return "allow_half_open"
    return "allow"


WSS_BA_FAULTS = ("skip-num-guard", "skip-cooloff", "skip-half-open")
WSS_BA_ITEMS = [
    (f"n{int(n)}-b{int(b)}-f{int(f)}-{st}-c{int(c)}", (n, b, f, st, c))
    for n, b, f in ((False, False, True), (True, True, True), (True, False, False), (True, False, True))
    for st in ("closed", "open", "half-open")
    for c in (False, True)
    if (n and not b and f) or (st == "closed" and not c)
]

matrix(WORKSTREAM_STORAGE, "m141_wss_breaker_allows_attempt", (
    "def _breaker_allows_attempt(now: float) -> bool:",
    "if not isinstance(now, (int, float)) or isinstance(now, bool) or not math.isfinite(now):",
    "if _redis_state == _STATE_OPEN:",
    "if now - _redis_opened_at < _REDIS_DISABLE_COOLOFF_SECONDS:",
    '_set_redis_state(_STATE_HALF_OPEN, "(probing Redis)")',
), observable_rows(computed_rows(WSS_BA_ITEMS, _wss_breaker_allows_model), _wss_breaker_allows_model, WSS_BA_FAULTS),
    _wss_breaker_allows_model, WSS_BA_FAULTS, gap=600)


def _wss_mirror_lru_model(state, fault):
    op, at_cap, hit = state
    if op == "set":
        evict = at_cap and not hit and fault != "skip-evict"
        touch = fault != "skip-set-touch"
        return f"evict{int(evict)}-touch{int(touch)}"
    touch = hit and fault != "skip-get-touch"
    return f"hit{int(hit)}-touch{int(touch)}"


WSS_ML_FAULTS = ("skip-evict", "skip-set-touch", "skip-get-touch")
WSS_ML_ITEMS = [
    (f"{op}-cap{int(cap)}-hit{int(hit)}", (op, cap, hit))
    for op in ("set", "get")
    for cap in (False, True)
    for hit in (False, True)
    if op == "set" or not cap
]

matrix(WORKSTREAM_STORAGE, "m141_wss_bounded_mirror_lru", (
    "class _BoundedMirror(OrderedDict[str, WorkstreamMetadataRecord]):",
    "self.move_to_end(key)",
    "while len(self) > _MAX_FALLBACK_KEYS:",
    "self.popitem(last=False)",
    "value = super().__getitem__(key)",
), observable_rows(computed_rows(WSS_ML_ITEMS, _wss_mirror_lru_model), _wss_mirror_lru_model, WSS_ML_FAULTS),
    _wss_mirror_lru_model, WSS_ML_FAULTS, gap=600)


# ==============================================================================
# 3. backend/app/activity/service.py
# ==============================================================================

def _act_helper_access_model(state, fault):
    helper_live, owner_role, room_active = state
    if not helper_live and fault != "skip-helper-live":
        return "reject_401"
    if owner_role not in ("owner", "member") and fault != "skip-owner-role":
        return "reject_403"
    if not room_active and fault != "skip-room-active":
        return "reject_404"
    return "allow"


ACT_HA_FAULTS = ("skip-helper-live", "skip-owner-role", "skip-room-active")
ACT_HA_ITEMS = [
    (f"hl{int(hl)}-{role}-ra{int(ra)}", (hl, role, ra))
    for hl in (False, True)
    for role in ("owner", "member", "viewer", "none")
    for ra in (False, True)
]

matrix(ACTIVITY_SVC, "m141_act_helper_room_access", (
    "if locked_helper is None or locked_helper.revoked_at is not None:",
    "_reject_helper()",
    'if perm is None or perm.role not in ("owner", "member"):',
    'raise HTTPException(403, "Helper owner is not a member of this room")',
    "await _active_room(db, room_id)",
), observable_rows(computed_rows(ACT_HA_ITEMS, _act_helper_access_model), _act_helper_access_model, ACT_HA_FAULTS),
    _act_helper_access_model, ACT_HA_FAULTS, gap=2500)


def _act_agent_access_model(state, fault):
    has_perm, has_live_seat, room_active, all_seats_paused, sponsor_live = state
    if (not has_perm and not has_live_seat) and fault != "skip-member-check":
        return "reject_no_member"
    if not room_active and fault != "skip-room-active":
        return "reject_404"
    if has_live_seat and all_seats_paused and fault != "skip-paused-check":
        return "reject_paused"
    if not sponsor_live and fault != "skip-sponsor-check":
        return "reject_sponsor"
    return "allow"


ACT_AA_FAULTS = ("skip-member-check", "skip-room-active", "skip-paused-check", "skip-sponsor-check")
ACT_AA_ITEMS = [
    (f"p{int(p)}-s{int(s)}-ra{int(ra)}-ap{int(ap)}-sp{int(sp)}", (p, s, ra, ap, sp))
    for p, s, ra, ap, sp in product((False, True), repeat=5)
    if (not ap or s)
]

matrix(ACTIVITY_SVC, "m141_act_agent_room_access", (
    "if perm is None and not seats:",
    'raise HTTPException(403, "Agent is not a member of this room")',
    "await _active_room(db, room_id)",
    "if seats and all(s.paused_at is not None for s in seats):",
    'raise HTTPException(403, "Agent seat is paused")',
    "await _require_agent_owner_available(db, agent, room_id)",
), observable_rows(computed_rows(ACT_AA_ITEMS, _act_agent_access_model), _act_agent_access_model, ACT_AA_FAULTS),
    _act_agent_access_model, ACT_AA_FAULTS, gap=600)


def _act_actor_allowed_model(state, fault):
    actor_kind, actor_is_system, in_allowlist = state
    if actor_kind == "system" and actor_is_system and fault != "skip-system-actor":
        return True
    if in_allowlist and fault != "skip-allowlist":
        return True
    return False


ACT_AL_FAULTS = ("skip-system-actor", "skip-allowlist")
ACT_AL_ITEMS = [
    (f"{k}-sys{int(s)}-in{int(a)}", (k, s, a))
    for k in ("system", "human", "agent")
    for s in (False, True)
    for a in (False, True)
]

matrix(ACTIVITY_SVC, "m141_act_actor_allowed", (
    "def _actor_allowed(actor_kind: str, actor_id: str, allowed: set[str]) -> bool:",
    'if actor_kind == "system" and actor_id.lower() == "system":',
    "return True",
    "return actor_id.lower() in allowed",
), observable_rows(computed_rows(ACT_AL_ITEMS, _act_actor_allowed_model), _act_actor_allowed_model, ACT_AL_FAULTS),
    _act_actor_allowed_model, ACT_AL_FAULTS, gap=400)


def _act_ingest_event_model(state, fault):
    in_known, in_db, same_payload, integrity_err = state
    if in_known:
        if not same_payload and fault != "skip-known-conflict":
            return "conflict_409"
        return "dup_false"
    if in_db:
        if not same_payload and fault != "skip-db-conflict":
            return "conflict_409"
        return "dup_false"
    if integrity_err and fault != "skip-integrity-rollback":
        return "rollback_409"
    return "accept_true"


ACT_IE_FAULTS = ("skip-known-conflict", "skip-db-conflict", "skip-integrity-rollback")
ACT_IE_ITEMS = [
    (f"k{int(k)}-d{int(d)}-sp{int(sp)}-ie{int(ie)}", (k, d, sp, ie))
    for k, d, sp, ie in product((False, True), repeat=4)
    if not (k and d) and not ((k or d) and ie)
]

matrix(ACTIVITY_SVC, "m141_act_ingest_event_idempotency", (
    "if known is not None and ev.id in known:",
    "if not known[ev.id].same_payload(_event_from_wire(ev, None)):",
    'raise HTTPException(409, "Event id already used with different content")',
    "existing = await db.get(ActivityEvent, ev.id) if known is None else None",
    "except IntegrityError:",
    "await db.rollback()",
), observable_rows(computed_rows(ACT_IE_ITEMS, _act_ingest_event_model), _act_ingest_event_model, ACT_IE_FAULTS),
    _act_ingest_event_model, ACT_IE_FAULTS, gap=800)


def _act_checkpoint_monotonic_model(state, fault):
    signer_match, seq_cmp, hash_same, meta_same, integrity_err = state
    if not signer_match and fault != "skip-signer-owner":
        return "reject_403"
    if seq_cmp == "lt" and fault != "skip-regression":
        return "reject_409_regress"
    if seq_cmp == "eq":
        if hash_same:
            if not meta_same and fault != "skip-meta-conflict":
                return "reject_409_meta"
            return "dup_false"
        if fault != "skip-hash-conflict":
            return "reject_409_hash"
    if integrity_err and fault != "skip-cp-integrity":
        return "rollback_409"
    return "accept_true"


ACT_CM_FAULTS = ("skip-signer-owner", "skip-regression", "skip-meta-conflict", "skip-hash-conflict", "skip-cp-integrity")
ACT_CM_ITEMS = [
    (f"sm{int(sm)}-{sc}-hs{int(hs)}-ms{int(ms)}-ie{int(ie)}", (sm, sc, hs, ms, ie))
    for sm in (False, True)
    for sc in ("lt", "eq", "gt")
    for hs, ms, ie in product((False, True), repeat=3)
    if (sc == "eq" or (hs and ms))
    and (sc != "eq" or not ie)
    and (sm or (sc == "gt" and hs and ms and not ie))
]

matrix(ACTIVITY_SVC, "m141_act_checkpoint_monotonicity", (
    "if existing_signer is not None and existing_signer.lower() != signer_address.lower():",
    "if latest_seq is not None and cp.head_seq < latest_seq:",
    "if same_seq is not None:",
    "if same_seq.head_hash == cp.head_hash:",
    "_require_same_head_metadata(same_seq, cp)",
    '409, "Conflicting head_hash for the same stream sequence"',
), observable_rows(computed_rows(ACT_CM_ITEMS, _act_checkpoint_monotonic_model), _act_checkpoint_monotonic_model, ACT_CM_FAULTS),
    _act_checkpoint_monotonic_model, ACT_CM_FAULTS, gap=900)


def _act_merged_feed_privacy_model(state, fault):
    limit_ok, transport, has_app, approval_in_kinds = state
    if not limit_ok and fault != "skip-limit-bound":
        return "reject_limit"
    tasks_on = (not has_app) and fault != "skip-task-app-gate"
    approvals_on = (not has_app and approval_in_kinds) and fault != "skip-approval-gate"
    title_on = approvals_on and (transport != "xmtp") and fault != "skip-xmtp-title-strip"
    return f"t{int(tasks_on)}-a{int(approvals_on)}-title{int(title_on)}"


ACT_MF_FAULTS = ("skip-limit-bound", "skip-task-app-gate", "skip-approval-gate", "skip-xmtp-title-strip")
ACT_MF_ITEMS = [
    (f"l{int(l)}-{tr}-app{int(app)}-ak{int(ak)}", (l, tr, app, ak))
    for l in (False, True)
    for tr in ("hub", "xmtp")
    for app in (False, True)
    for ak in (False, True)
]

matrix(ACTIVITY_SVC, "m141_act_merged_feed_xmtp_privacy", (
    "if type(limit) is not int or not 1 <= limit <= 200:",
    'plaintext_room = room.transport != "xmtp"',
    "if not app:",
    'include_approvals = not app and (kinds is None or "approval" in kinds)',
    "if plaintext_room:",
    'approval_expressions["title"] = Approval.title',
), observable_rows(computed_rows(ACT_MF_ITEMS, _act_merged_feed_privacy_model), _act_merged_feed_privacy_model, ACT_MF_FAULTS),
    _act_merged_feed_privacy_model, ACT_MF_FAULTS, gap=2500)


# ==============================================================================
# 4. backend/app/agent/service.py
# ==============================================================================

def _agt_authorize_reg_model(state, fault):
    stored_present, is_agent, is_active, name_match, unique_match = state
    if not stored_present and fault != "skip-stored-present":
        return "reject_401"
    if not is_agent and fault != "skip-agent-type":
        return "reject_403_type"
    if not is_active and fault != "skip-active":
        return "reject_403_inactive"
    if not name_match and fault != "skip-name-match":
        return "reject_403_name"
    if not unique_match and fault != "skip-unique-match":
        return "reject_403_ambiguous"
    return "allow"


AGT_AR_FAULTS = ("skip-stored-present", "skip-agent-type", "skip-active", "skip-name-match", "skip-unique-match")
AGT_AR_ITEMS = [
    (f"sp{int(sp)}-ag{int(ag)}-ac{int(ac)}-nm{int(nm)}-um{int(um)}", (sp, ag, ac, nm, um))
    for sp, ag, ac, nm, um in product((False, True), repeat=5)
    if (int(not sp) + int(not ag) + int(not ac) + int(not nm) + int(not um)) <= 1
]

matrix(AGENT_SVC, "m141_agt_authorize_registration", (
    "if stored_user is None:",
    'if stored_user.user_type != "agent":',
    "if not stored_user.is_active:",
    "if not isinstance(name, str) or comparison_identity(name) != comparison_identity(stored_user.username):",
    "if len(matches) != 1 or matches[0].id != stored_user.id:",
), observable_rows(computed_rows(AGT_AR_ITEMS, _agt_authorize_reg_model), _agt_authorize_reg_model, AGT_AR_FAULTS),
    _agt_authorize_reg_model, AGT_AR_FAULTS, gap=900)


def _agt_url_and_skills_model(state, fault):
    url_kind, cap_ok, finite_num, bytes_ok, is_dict_clean = state
    if url_kind == "invalid" and fault != "skip-url-policy":
        return "reject_400_url"
    if not cap_ok and fault != "skip-cap-exact":
        return "reject_cap"
    if not finite_num and fault != "skip-skill-finite":
        return "reject_finite"
    if not bytes_ok and fault != "skip-skill-bytes":
        return "reject_size"
    if not is_dict_clean and fault != "skip-skill-clean":
        return "reject_clean"
    return "allow"


AGT_US_FAULTS = ("skip-url-policy", "skip-cap-exact", "skip-skill-finite", "skip-skill-bytes", "skip-skill-clean")
AGT_US_ITEMS = [
    (f"{uk}-c{int(c)}-fn{int(fn)}-b{int(b)}-dc{int(dc)}", (uk, c, fn, b, dc))
    for uk in ("local", "https", "invalid")
    for c, fn, b, dc in product((False, True), repeat=4)
    if (int(uk == "invalid") + int(not c) + int(not fn) + int(not b) + int(not dc)) <= 1
]

matrix(AGENT_SVC, "m141_agt_validate_url_and_skills", (
    'if url == f"local://{name}":',
    "validate_agent_card_url(url)",
    "if not isinstance(capability, str) or len(capability) > 128 or not _metadata_text_is_exact(capability):",
    "if json_tree_has_nonfinite_number(skill):",
    "if len(encoded_bytes) > 1024:",
    "if not isinstance(skill, dict) or _json_tree_has_unclean_metadata_text(json.loads(encoded)):",
), observable_rows(computed_rows(AGT_US_ITEMS, _agt_url_and_skills_model), _agt_url_and_skills_model, AGT_US_FAULTS),
    _agt_url_and_skills_model, AGT_US_FAULTS, gap=3000)


def _agt_ownership_cas_model(state, fault):
    record_exists, has_user_id, preauthorized, cas_rowcount_one = state
    if has_user_id and not preauthorized and fault != "skip-authz":
        pass
    if not record_exists:
        return "insert_new"
    if has_user_id:
        if not cas_rowcount_one and fault != "skip-cas-check":
            return "rollback_403"
        return "update_linked"
    return "update_unlinked"


AGT_OC_FAULTS = ("skip-cas-check",)
AGT_OC_ITEMS = [
    (f"ex{int(ex)}-hu{int(hu)}-pa{int(pa)}-rc{int(rc)}", (ex, hu, pa, rc))
    for ex, hu, pa, rc in product((False, True), repeat=4)
    if ex and hu and not pa
]

matrix(AGENT_SVC, "m141_agt_register_ownership_cas", (
    "if agent_user_id is not None and not preauthorized:",
    "if record is None:",
    "if agent_user_id is not None:",
    "(AgentCardRecord.agent_user_id.is_(None)) | (AgentCardRecord.agent_user_id == agent_user_id),",
    "if linked.rowcount != 1:",
    'raise HTTPException(status_code=403, detail="Agent registry identity conflict")',
), observable_rows(computed_rows(AGT_OC_ITEMS, _agt_ownership_cas_model), _agt_ownership_cas_model, AGT_OC_FAULTS),
    _agt_ownership_cas_model, AGT_OC_FAULTS, gap=1400)


# ==============================================================================
# 5. backend/app/auth/google_oauth.py
# ==============================================================================

def _goauth_jwks_fetch_model(state, fault):
    status_200, cl_ok, body_ok, keys_list_ok, non_empty_clean = state
    if not status_200 and fault != "skip-status":
        return "reject_503_status"
    if not cl_ok and fault != "skip-cl-cap":
        return "reject_503_cl"
    if not body_ok and fault != "skip-body-cap":
        return "reject_503_body"
    if not keys_list_ok and fault != "skip-keys-cap":
        return "reject_503_keys"
    if not non_empty_clean and fault != "skip-empty-keys":
        return "reject_503_empty"
    return "cache_jwks"


GO_JF_FAULTS = ("skip-status", "skip-cl-cap", "skip-body-cap", "skip-keys-cap", "skip-empty-keys")
GO_JF_ITEMS = [
    (f"s{int(s)}-cl{int(cl)}-b{int(b)}-kl{int(kl)}-ne{int(ne)}", (s, cl, b, kl, ne))
    for s, cl, b, kl, ne in product((False, True), repeat=5)
    if (int(not s) + int(not cl) + int(not b) + int(not kl) + int(not ne)) <= 1
]

matrix(GOOGLE_OAUTH, "m141_goauth_jwks_fetch_bounds", (
    "if resp.status_code != 200:",
    "if declared > _MAX_GOOGLE_JWKS_BYTES:",
    "if len(body) > _MAX_GOOGLE_JWKS_BYTES:",
    "if not isinstance(keys, list) or len(keys) > _MAX_GOOGLE_JWKS_KEYS:",
    "if not mapped:",
), observable_rows(computed_rows(GO_JF_ITEMS, _goauth_jwks_fetch_model), _goauth_jwks_fetch_model, GO_JF_FAULTS),
    _goauth_jwks_fetch_model, GO_JF_FAULTS, gap=1400)


def _goauth_jwk_cache_model(state, fault):
    cache_fresh, kid_in_cache, cooldown_elapsed, kid_after_refresh = state
    if cache_fresh:
        if kid_in_cache and fault != "skip-cache-hit":
            return "hit_cached"
    else:
        if kid_after_refresh:
            return "hit_refetched"
    if cooldown_elapsed and fault != "skip-cooldown":
        if kid_after_refresh and fault != "skip-refresh-hit":
            return "hit_forced_refresh"
    return "reject_401"


GO_JC_FAULTS = ("skip-cache-hit", "skip-cooldown", "skip-refresh-hit")
GO_JC_ITEMS = [
    (f"cf{int(cf)}-kc{int(kc)}-cd{int(cd)}-kr{int(kr)}", (cf, kc, cd, kr))
    for cf, kc, cd, kr in product((False, True), repeat=4)
    if cf or not kc
]

matrix(GOOGLE_OAUTH, "m141_goauth_jwk_cache_cooldown", (
    "if cached_url != jwks_url or not isinstance(keys_by_kid, dict) or now >= expires_at:",
    "keys_by_kid = await _fetch_google_jwks(settings)",
    "if jwk is not None:",
    "if now - last_forced >= _JWKS_FORCE_REFRESH_COOLDOWN:",
    'raise HTTPException(status_code=401, detail="无法识别的 Google 签名密钥")',
), observable_rows(computed_rows(GO_JC_ITEMS, _goauth_jwk_cache_model), _goauth_jwk_cache_model, GO_JC_FAULTS),
    _goauth_jwk_cache_model, GO_JC_FAULTS, gap=800)


def _goauth_verify_token_model(state, fault):
    has_client_id, token_clean, alg_rs256, kid_clean, sub_clean, email_verified, pic_clean = state
    if not has_client_id and fault != "skip-client-id":
        return "reject_503"
    if not token_clean and fault != "skip-token-clean":
        return "reject_401_tok"
    if not alg_rs256 and fault != "skip-alg":
        return "reject_401_alg"
    if not kid_clean and fault != "skip-kid":
        return "reject_401_kid"
    if not sub_clean and fault != "skip-sub":
        return "reject_401_sub"
    if not email_verified and fault != "skip-email-verified":
        return "reject_401_ev"
    return "identity_pic" if (pic_clean and fault != "drop-pic") else "identity_nopic"


GO_VT_FAULTS = ("skip-client-id", "skip-token-clean", "skip-alg", "skip-kid", "skip-sub", "skip-email-verified", "drop-pic")
GO_VT_ITEMS = [
    (f"ci{int(ci)}-t{int(t)}-a{int(a)}-k{int(k)}-s{int(s)}-ev{int(ev)}-p{int(p)}", (ci, t, a, k, s, ev, p))
    for ci, t, a, k, s, ev, p in product((False, True), repeat=7)
    if (int(not ci) + int(not t) + int(not a) + int(not k) + int(not s) + int(not ev)) <= 1
    and (p or (ci and t and a and k and s and ev))
]

matrix(GOOGLE_OAUTH, "m141_goauth_verify_id_token", (
    "if not client_id:",
    "if not _transport_text_is_exact(credential, max_length=8192):",
    'if header.get("alg") != "RS256":',
    "if len(kid) > 255 or not _claim_text_is_clean(kid):",
    "if not _claim_text_is_clean(sub):",
    'if claims.get("email_verified") is not True:',
    'if pic.startswith("https://") and len(pic) <= 512 and _picture_url_is_clean(pic):',
), observable_rows(computed_rows(GO_VT_ITEMS, _goauth_verify_token_model), _goauth_verify_token_model, GO_VT_FAULTS),
    _goauth_verify_token_model, GO_VT_FAULTS, gap=2500)


# ==============================================================================
# 6. backend/app/auth/rate_limit_fallback.py
# ==============================================================================

def _rlf_result_model(state, fault):
    kind, code = state
    if kind != "int" and fault != "skip-type-check":
        return "value_error"
    if code == 0 and fault != "skip-allow-0":
        return "allow"
    if code == 1 and fault != "skip-429-1":
        return "http_429_rate"
    if code == 2 and fault != "skip-429-2":
        return "http_429_lockout"
    return "value_error"


RLF_RR_FAULTS = ("skip-type-check", "skip-allow-0", "skip-429-1", "skip-429-2")
RLF_RR_ITEMS = [
    (f"{k}-{c}", (k, c))
    for k in ("int", "bool", "str", "none")
    for c in (0, 1, 2, 3, -1)
    if k == "int" or c == 0
]

matrix(RATE_LIMIT_FB, "m141_rlf_raise_for_result", (
    "def _raise_for_result(result: Any) -> None:",
    "if type(result) is not int:",
    "if result == 0:",
    "if result == 1:",
    "if result == 2:",
    'raise ValueError("Unexpected rate-limit admission result")',
), observable_rows(computed_rows(RLF_RR_ITEMS, _rlf_result_model), _rlf_result_model, RLF_RR_FAULTS),
    _rlf_result_model, RLF_RR_FAULTS, gap=600)


def _rlf_entry_ts_model(state, fault):
    kind, finite, parseable = state
    if kind == "bool" and fault != "skip-bool-zero":
        return "zero"
    if kind in ("int", "float"):
        if not finite and fault != "skip-num-finite":
            return "zero"
        return "parsed"
    if parseable and finite and fault != "skip-str-parse":
        return "parsed"
    return "zero"


RLF_ET_FAULTS = ("skip-bool-zero", "skip-num-finite", "skip-str-parse")
RLF_ET_ITEMS = [
    (f"{k}-f{int(f)}-p{int(p)}", (k, f, p))
    for k in ("bool", "int", "float", "str")
    for f in (False, True)
    for p in (False, True)
]

matrix(RATE_LIMIT_FB, "m141_rlf_entry_timestamp_parse", (
    "def _entry_timestamp(entry: object) -> float:",
    "if isinstance(entry, bool):",
    "if isinstance(entry, (int, float)):",
    "return value if math.isfinite(value) else 0.0",
    'value = float(str(entry).split(":", 1)[0])',
), observable_rows(computed_rows(RLF_ET_ITEMS, _rlf_entry_ts_model), _rlf_entry_ts_model, RLF_ET_FAULTS),
    _rlf_entry_ts_model, RLF_ET_FAULTS, gap=400)


def _rlf_dirty_pending_model(state, fault):
    op, version_or_ts_match, ttl_live, already_present = state
    if op == "drop_dirty":
        return "popped" if (version_or_ts_match and fault != "skip-dirty-cas") else "kept"
    if op == "record_rel":
        if not ttl_live and fault != "skip-rel-cutoff":
            return "pruned_then_append"
        return "dedup_keep" if (already_present and fault != "skip-rel-dedup") else "append"
    if op == "live_clear":
        return "clear_ts" if (ttl_live and fault != "skip-clear-ttl") else "expired_pop"
    return "clear_pop" if (version_or_ts_match and fault != "skip-clear-cas") else "clear_kept"


RLF_DP_FAULTS = ("skip-dirty-cas", "skip-rel-cutoff", "skip-rel-dedup", "skip-clear-ttl", "skip-clear-cas")
RLF_DP_ITEMS = [
    (f"{op}-m{int(m)}-t{int(t)}-a{int(a)}", (op, m, t, a))
    for op in ("drop_dirty", "record_rel", "live_clear", "drop_clear")
    for m, t, a in product((False, True), repeat=3)
    if (op in ("drop_dirty", "drop_clear") and t and not a)
    or (op == "record_rel" and not m)
    or (op == "live_clear" and not m and not a)
]

matrix(RATE_LIMIT_FB, "m141_rlf_dirty_and_pending_lifecycle", (
    "if _fallback_dirty_versions.get(key) == version:",
    "entries = [entry for entry in _pending_releases[key] if _entry_timestamp(entry) > cutoff]",
    "if member not in entries:",
    "if timestamp + WINDOW_SECONDS + BLOCK_SECONDS <= _clock().time():",
    "if _pending_clears.get(key) == timestamp:",
), observable_rows(computed_rows(RLF_DP_ITEMS, _rlf_dirty_pending_model), _rlf_dirty_pending_model, RLF_DP_FAULTS),
    _rlf_dirty_pending_model, RLF_DP_FAULTS, gap=3000)


# ==============================================================================
# 7. backend/app/auth/routes.py
# ==============================================================================

def _ar_storable_username_model(state, fault):
    no_invisible, has_alnum, has_visible_ink, keys_le_64 = state
    if not no_invisible and fault != "skip-invisible":
        return "reject_invisible"
    if not has_alnum and fault != "skip-alnum":
        return "reject_alnum"
    if not has_visible_ink and fault != "skip-visible-ink":
        return "reject_ink"
    if not keys_le_64 and fault != "skip-key-len":
        return "reject_len"
    return "accept"


AR_SU_FAULTS = ("skip-invisible", "skip-alnum", "skip-visible-ink", "skip-key-len")
AR_SU_ITEMS = [
    (f"inv{int(i)}-al{int(a)}-ink{int(k)}-len{int(l)}", (i, a, k, l))
    for i, a, k, l in product((False, True), repeat=4)
]

matrix(AUTH_ROUTES, "m141_ar_validate_storable_username", (
    "def _validate_storable_username(value: str) -> str:",
    "if has_invisible_identity_chars(value) or has_invisible_identity_chars(canonical):",
    "if not any(ch.isalnum() for ch in value):",
    "if not any(ch.isalnum() and char_has_visible_ink(ch) for ch in canonical):",
    "if len(key) > _NAME_KEY_MAX_LENGTH:",
), observable_rows(computed_rows(AR_SU_ITEMS, _ar_storable_username_model), _ar_storable_username_model, AR_SU_FAULTS),
    _ar_storable_username_model, AR_SU_FAULTS, gap=700)


def _ar_login_model(state, fault):
    user_found, has_hash, pw_ok, is_active = state
    if (not user_found or not has_hash or not pw_ok) and fault != "skip-pw-verify":
        return "reject_401_creds"
    if not is_active and fault != "skip-active":
        return "reject_401_inactive"
    return "ok_clear_account_only"


AR_LG_FAULTS = ("skip-pw-verify", "skip-active")
AR_LG_ITEMS = [
    (f"uf{int(uf)}-hh{int(hh)}-pw{int(pw)}-ac{int(ac)}", (uf, hh, pw, ac))
    for uf, hh, pw, ac in product((False, True), repeat=4)
]

matrix(AUTH_ROUTES, "m141_ar_login_gates", (
    "has_usable_hash = user is not None and bool(user.password_hash)",
    "password_hash = user.password_hash if has_usable_hash else _timing_dummy_hash()",
    "if not verify_password(payload.password, password_hash) or not has_usable_hash or user is None:",
    'if not getattr(user, "is_active", True):',
    'await clear_attempts(request, "login", identifier=rate_identifier)',
), observable_rows(computed_rows(AR_LG_ITEMS, _ar_login_model), _ar_login_model, AR_LG_FAULTS),
    _ar_login_model, AR_LG_FAULTS, gap=800)


def _ar_google_link_model(state, fault):
    branch, is_human, is_active, email_verified, already_bound = state
    if branch == "linked":
        if not is_human and fault != "skip-linked-human":
            return "reject_401"
        if not is_active and fault != "skip-linked-active":
            return "reject_401_inactive"
        return "ok_linked"
    if not is_human and fault != "skip-email-human":
        return "reject_409_type"
    if not is_active and fault != "skip-email-active":
        return "reject_401_inactive"
    if not email_verified and fault != "skip-email-verified":
        return "reject_409_unverified"
    if already_bound and fault != "skip-already-bound":
        return "reject_409_bound"
    return "ok_bind"


AR_GL_FAULTS = (
    "skip-linked-human", "skip-linked-active",
    "skip-email-human", "skip-email-active", "skip-email-verified", "skip-already-bound",
)
AR_GL_ITEMS = [
    (f"{br}-h{int(h)}-a{int(a)}-ev{int(ev)}-ab{int(ab)}", (br, h, a, ev, ab))
    for br in ("linked", "email")
    for h, a, ev, ab in product((False, True), repeat=4)
    if (br != "linked" or (ev and not ab))
]

matrix(AUTH_ROUTES, "m141_ar_google_link_account_gates", (
    'if user is None or user.user_type != "human":',
    'if existing_user.user_type != "human":',
    "if existing_user.email_verified_at is None:",
    'if await _has_provider_binding(db, user_id=existing_user.id, provider="google"):',
), observable_rows(computed_rows(AR_GL_ITEMS, _ar_google_link_model), _ar_google_link_model, AR_GL_FAULTS),
    _ar_google_link_model, AR_GL_FAULTS, gap=1400)


def _ar_session_mutation_model(state, fault):
    human_user, human_typ, has_sid, store_ok = state
    if (not human_user or not human_typ or not has_sid) and fault != "skip-session-guard":
        return "reject_session_type"
    if not store_ok and fault != "skip-store-503":
        return "reject_503"
    return "ok"


AR_SM_FAULTS = ("skip-session-guard", "skip-store-503")
AR_SM_ITEMS = [
    (f"hu{int(hu)}-ht{int(ht)}-sid{int(sid)}-ok{int(ok)}", (hu, ht, sid, ok))
    for hu, ht, sid, ok in product((False, True), repeat=4)
]

matrix(AUTH_ROUTES, "m141_ar_session_mutation_gates", (
    'if current_user.user_type != "human" or payload.get("typ") != "human" or not sid:',
    "if not revoke_session(str(sid), int(payload.get(\"exp\", 0))):",
    "if not revoke_other_sessions(current_user.id, str(sid)):",
    "if ticket is None:",
), observable_rows(computed_rows(AR_SM_ITEMS, _ar_session_mutation_model), _ar_session_mutation_model, AR_SM_FAULTS),
    _ar_session_mutation_model, AR_SM_FAULTS, gap=2500)


# ==============================================================================
# 8. backend/app/core/pagination.py
# ==============================================================================

def _pg_canonical_int_model(state, fault):
    value_kind, raw_count, raw_canonical, raw_matches = state
    if value_kind != "int" and fault != "skip-int-type":
        return False
    if raw_count == 0:
        return True
    if raw_count != 1 and fault != "skip-single-raw":
        return False
    if not raw_canonical and fault != "skip-canonical-regex":
        return False
    return raw_matches


PG_CI_FAULTS = ("skip-int-type", "skip-single-raw", "skip-canonical-regex")
PG_CI_ITEMS = [
    (f"{vk}-n{rc}-can{int(can)}-m{int(m)}", (vk, rc, can, m))
    for vk in ("int", "bool", "str")
    for rc in (0, 1, 2)
    for can, m in product((False, True), repeat=2)
    if (rc != 0 or (can and m)) and (rc != 2 or m)
]

matrix(PAGINATION, "m141_pg_canonical_integer_bounds", (
    "def canonical_integer_boundary(value: object) -> int:",
    "if type(value) is not int:",
    "if not raw_values:",
    "if len(raw_values) != 1:",
    "return canonical_integer_boundary(raw_values[0]) == value",
), observable_rows(computed_rows(PG_CI_ITEMS, _pg_canonical_int_model), _pg_canonical_int_model, PG_CI_FAULTS),
    _pg_canonical_int_model, PG_CI_FAULTS, gap=800)


# ==============================================================================
# 9. backend/app/helper/work_state_routes.py
# ==============================================================================

def _wsr_actor_path_model(state, fault):
    has_creds, is_helper_prefix, room_id_ok, seat_id_ok = state
    if not has_creds and fault != "skip-creds":
        return "reject_401"
    if not room_id_ok and fault != "skip-room-id-guard":
        return "reject_403_room"
    if not seat_id_ok and fault != "skip-seat-id-guard":
        return "reject_404_seat"
    return "helper_write" if (is_helper_prefix and fault != "skip-helper-branch") else "user_write"


WSR_AP_FAULTS = ("skip-creds", "skip-room-id-guard", "skip-seat-id-guard", "skip-helper-branch")
WSR_AP_ITEMS = [
    (f"c{int(c)}-hp{int(hp)}-r{int(r)}-s{int(s)}", (c, hp, r, s))
    for c, hp, r, s in product((False, True), repeat=4)
]

matrix(WORK_STATE_ROUTES, "m141_wsr_actor_and_path_id_gates", (
    "if credentials is None:",
    "if presented.startswith(service.HELPER_TOKEN_PREFIX):",
    "if not _is_storable_path_id(room_id):",
    'raise HTTPException(403, "No access to this room")',
    "if not _is_storable_path_id(seat_id):",
    'raise HTTPException(404, "Seat not found")',
), observable_rows(computed_rows(WSR_AP_ITEMS, _wsr_actor_path_model), _wsr_actor_path_model, WSR_AP_FAULTS),
    _wsr_actor_path_model, WSR_AP_FAULTS, gap=1400)


def _wsr_error_boundary_model(state, fault):
    kind = state
    if kind == "validation" and fault != "skip-validation-422":
        return "http_422_fixed"
    if kind == "db_error" and fault != "skip-db-503":
        return "rollback_503"
    return "ok_204"


WSR_EB_FAULTS = ("skip-validation-422", "skip-db-503")
WSR_EB_ITEMS = [("validation", "validation"), ("db_error", "db_error")]

matrix(WORK_STATE_ROUTES, "m141_wsr_error_boundary_shapes", (
    "except RequestValidationError:",
    "raise HTTPException(422, [{",
    "except SQLAlchemyError:",
    'await kwargs["db"].rollback()',
    'raise HTTPException(503, "Work-state storage temporarily unavailable") from None',
), observable_rows(computed_rows(WSR_EB_ITEMS, _wsr_error_boundary_model), _wsr_error_boundary_model, WSR_EB_FAULTS),
    _wsr_error_boundary_model, WSR_EB_FAULTS, gap=1400)


# ==============================================================================
# 10. Additional Wave 187B backend branch & lifecycle invariants
# ==============================================================================

def _wsc_parse_stored_full_model(state, fault):
    raw_kind, size_ok, has_nul, has_surrogate, utf8_ok, nonfinite, is_dict, seat_match, schema_ok = state
    if raw_kind == "bytes":
        if (not size_ok or has_nul) and fault != "skip-bytes-storable":
            return "none"
        if not utf8_ok and fault != "skip-utf8-decode":
            return "none"
    elif raw_kind == "str":
        if (not size_ok or has_nul or has_surrogate) and fault != "skip-str-storable":
            return "none"
    else:
        return "none"
    if nonfinite and fault != "skip-nonfinite":
        return "none"
    if (not is_dict or not seat_match) and fault != "skip-seat-check":
        return "none"
    if not schema_ok and fault != "skip-schema-check":
        return "none"
    return "record"


WSC_PS_FAULTS = ("skip-bytes-storable", "skip-utf8-decode", "skip-str-storable", "skip-nonfinite", "skip-seat-check", "skip-schema-check")
WSC_PS_ITEMS = [
    (f"{rk}-sz{int(sz)}-n{int(n)}-su{int(su)}-u{int(u)}-nf{int(nf)}-d{int(d)}-sm{int(sm)}-sc{int(sc)}",
     (rk, sz, n, su, u, nf, d, sm, sc))
    for rk in ("bytes", "str")
    for sz, n, su, u, nf, d, sm, sc in product((False, True), repeat=8)
    if (rk != "bytes" or (not su and (int(not sz) + int(n) + int(not u) + int(nf) + int(not d) + int(not sm) + int(not sc)) <= 2))
    and (rk != "str" or (u and (int(not sz) + int(n) + int(su) + int(nf) + int(not d) + int(not sm) + int(not sc)) <= 2))
]

matrix(WORKSTREAM_CODEC, "m141_wsc_parse_stored_guards", (
    "def _parse_stored(raw: object, seat_id: str) -> WorkstreamMetadataRecord | None:",
    "if not _is_storable_wire_input(raw):",
    'raw = raw.decode("utf-8")',
    "if not isinstance(raw, str) or json_text_has_nonfinite_number(raw):",
    'if not isinstance(data, dict) or data.get("seat_id") != seat_id:',
    "return _record_from_wire(_StoredWire.model_validate(data))",
), observable_rows(computed_rows(WSC_PS_ITEMS, _wsc_parse_stored_full_model), _wsc_parse_stored_full_model, WSC_PS_FAULTS),
    _wsc_parse_stored_full_model, WSC_PS_FAULTS, gap=600)


def _wss_numstr_lt_model(state, fault):
    left_len, right_len, lex_lt = state
    if left_len == right_len:
        return lex_lt if fault != "skip-eq-len-lex" else False
    return (left_len < right_len) if fault != "skip-len-cmp" else lex_lt


WSS_NL_FAULTS = ("skip-eq-len-lex", "skip-len-cmp")
WSS_NL_ITEMS = [
    (f"ll{ll}-rl{rl}-lx{int(lx)}", (ll, rl, lx))
    for ll in (1, 2, 3)
    for rl in (1, 2, 3)
    for lx in (False, True)
]

matrix(WORKSTREAM_STORAGE, "m141_wss_lua_numstr_lt", (
    "local function numstr_lt(left, right)",
    "if #left == #right then",
    "return left < right",
    "return #left < #right",
), observable_rows(computed_rows(WSS_NL_ITEMS, _wss_numstr_lt_model), _wss_numstr_lt_model, WSS_NL_FAULTS),
    _wss_numstr_lt_model, WSS_NL_FAULTS, gap=300)


def _wss_open_redis_async_model(state, fault):
    breaker_ok, cached_fast, breaker_ok_locked, cached_locked, ping_ok = state
    if not breaker_ok and fault != "skip-fast-breaker":
        return "none"
    if cached_fast and fault != "skip-fast-cache":
        return "return_cached_fast"
    if not breaker_ok_locked and fault != "skip-locked-breaker":
        return "none"
    if cached_locked and fault != "skip-locked-cache":
        return "return_cached_locked"
    if not ping_ok and fault != "skip-ping-trip":
        return "trip_none"
    return "connect_closed"


WSS_OR_FAULTS = ("skip-fast-breaker", "skip-fast-cache", "skip-locked-breaker", "skip-locked-cache", "skip-ping-trip")
WSS_OR_ITEMS = [
    (f"b1{int(b1)}-c1{int(c1)}-b2{int(b2)}-c2{int(c2)}-p{int(p)}", (b1, c1, b2, c2, p))
    for b1, c1, b2, c2, p in product((False, True), repeat=5)
]

matrix(WORKSTREAM_STORAGE, "m141_wss_open_redis_async_paths", (
    "async def open_redis_async() -> Any:",
    "if not _breaker_allows_attempt(time.time()):",
    "client = _redis_async_client_for(loop)",
    "async with _redis_async_lock_for(loop):",
    "await client.ping()",
    "_trip_breaker()",
), observable_rows(computed_rows(WSS_OR_ITEMS, _wss_open_redis_async_model), _wss_open_redis_async_model, WSS_OR_FAULTS),
    _wss_open_redis_async_model, WSS_OR_FAULTS, gap=1200)


def _act_first_stream_lock_model(state, fault):
    is_pg, exists, refcount_gt1, same_lock = state
    if is_pg and fault != "skip-pg-noop":
        return "noop_pg"
    acquire = "reuse" if (exists and fault != "skip-reuse") else "create"
    if refcount_gt1 and fault != "skip-ref-dec":
        release = "decrement"
    else:
        release = "pop_lock" if (same_lock and fault != "skip-identity-check") else "pop_ref_only"
    return f"{acquire}-{release}"


ACT_FS_FAULTS = ("skip-pg-noop", "skip-reuse", "skip-ref-dec", "skip-identity-check")
ACT_FS_ITEMS = [
    (f"pg{int(pg)}-ex{int(ex)}-r{int(r)}-sl{int(sl)}", (pg, ex, r, sl))
    for pg, ex, r, sl in product((False, True), repeat=4)
]

matrix(ACTIVITY_SVC, "m141_act_first_stream_lock_refcount", (
    'if db.get_bind().dialect.name == "postgresql":',
    "lock = _first_stream_locks.get(key)",
    "if remaining <= 0:",
    "if _first_stream_locks.get(key) is lock:",
    "_first_stream_locks.pop(key, None)",
), observable_rows(computed_rows(ACT_FS_ITEMS, _act_first_stream_lock_model), _act_first_stream_lock_model, ACT_FS_FAULTS),
    _act_first_stream_lock_model, ACT_FS_FAULTS, gap=1200)


def _act_batched_summaries_model(state, fault):
    has_rooms, limit_bucket, section, transport = state
    if (not has_rooms or limit_bucket == "le0") and fault != "skip-empty-gate":
        return "empty"
    clamped = "cap200" if (limit_bucket == "gt200" and fault != "skip-cap200") else "ok_limit"
    if section == "activity":
        return f"{clamped}:evt"
    if section == "task_event":
        return f"{clamped}:task"
    title = "with_title" if (transport != "xmtp" and fault != "skip-xmtp-strip") else "no_title"
    return f"{clamped}:approval:{title}"


ACT_BS_FAULTS = ("skip-empty-gate", "skip-cap200", "skip-xmtp-strip")
ACT_BS_ITEMS = [
    (f"hr{int(hr)}-{lb}-{sec}-{tr}", (hr, lb, sec, tr))
    for hr in (False, True)
    for lb in ("le0", "mid", "gt200")
    for sec in ("activity", "task_event", "approval")
    for tr in ("hub", "xmtp")
]

matrix(ACTIVITY_SVC, "m141_act_batched_activity_summaries", (
    "if not room_ids or limit <= 0:",
    "limit = min(limit, 200)",
    'if transport != "xmtp"',
    'if row["section"] == "activity":',
    'elif row["section"] == "task_event":',
    'title=row["title"] if plaintext_room else None,',
), observable_rows(computed_rows(ACT_BS_ITEMS, _act_batched_summaries_model), _act_batched_summaries_model, ACT_BS_FAULTS),
    _act_batched_summaries_model, ACT_BS_FAULTS, gap=4600)


def _act_agent_batch_ingest_model(state, fault):
    room_match, actor_ok, is_dup, conflict = state
    if not room_match and fault != "skip-room-match":
        return "reject_403_room"
    if not actor_ok and fault != "skip-actor-check":
        return "reject_403_actor"
    if conflict and fault != "skip-conflict":
        return "reject_409"
    return "dup" if (is_dup and fault != "skip-dup-count") else "accepted"


ACT_AB_FAULTS = ("skip-room-match", "skip-actor-check", "skip-conflict", "skip-dup-count")
ACT_AB_ITEMS = [
    (f"rm{int(rm)}-ao{int(ao)}-dp{int(dp)}-cf{int(cf)}", (rm, ao, dp, cf))
    for rm, ao, dp, cf in product((False, True), repeat=4)
]

matrix(ACTIVITY_SVC, "m141_act_agent_batch_ingest_guards", (
    "if ev.room_id != room_id:",
    'raise HTTPException(403, "Event room_id does not match the request path")',
    "if not _actor_allowed(ev.actor_kind, ev.actor_id, allowed):",
    'raise HTTPException(403, "actor_id does not belong to this agent")',
    "if await _ingest_one_event(db, ev, reported_by=agent.id, known=known):",
), observable_rows(computed_rows(ACT_AB_ITEMS, _act_agent_batch_ingest_model), _act_agent_batch_ingest_model, ACT_AB_FAULTS),
    _act_agent_batch_ingest_model, ACT_AB_FAULTS, gap=500)


def _agt_metadata_exact_model(state, fault):
    is_str, trimmed_eq, visible, clean, no_invis = state
    return (
        is_str
        and (trimmed_eq or fault == "skip-strip")
        and (visible or fault == "skip-visible")
        and (clean or fault == "skip-clean")
        and (no_invis or fault == "skip-invis")
    )


AGT_ME_FAULTS = ("skip-strip", "skip-visible", "skip-clean", "skip-invis")
AGT_ME_ITEMS = [
    (f"s{int(s)}-tr{int(tr)}-v{int(v)}-c{int(c)}-ni{int(ni)}", (s, tr, v, c, ni))
    for s, tr, v, c, ni in product((False, True), repeat=5)
]

matrix(AGENT_SVC, "m141_agt_metadata_text_exact", (
    "def _metadata_text_is_exact(value: object) -> bool:",
    "isinstance(value, str)",
    "and value == value.strip()",
    "and has_visible_text(value)",
    "and metadata_text_is_clean(value)",
    "and not has_invisible_metadata_chars(value)",
), observable_rows(computed_rows(AGT_ME_ITEMS, _agt_metadata_exact_model), _agt_metadata_exact_model, AGT_ME_FAULTS),
    _agt_metadata_exact_model, AGT_ME_FAULTS, gap=500)


def _agt_dict_and_live_model(state, fault):
    caps_present, skills_present, card_is_active, linked_user, linked_live = state
    if linked_user and not linked_live and fault != "skip-linked-live":
        return "hidden"
    status = "online" if (card_is_active and fault != "skip-active-status") else "offline"
    caps = "explicit" if caps_present else ("from_skills" if (skills_present and fault != "skip-skills-fallback") else "empty")
    return f"{status}:{caps}"


AGT_DL_FAULTS = ("skip-linked-live", "skip-active-status", "skip-skills-fallback")
AGT_DL_ITEMS = [
    (f"cp{int(cp)}-sp{int(sp)}-ac{int(ac)}-lu{int(lu)}-ll{int(ll)}", (cp, sp, ac, lu, ll))
    for cp, sp, ac, lu, ll in product((False, True), repeat=5)
]

matrix(AGENT_SVC, "m141_agt_to_dict_and_live_filter", (
    "if not capabilities and skills:",
    '"status": "online" if record.is_active else "offline",',
    "def agent_card_account_is_live():",
    'User.user_type == "agent",',
    "User.is_active.is_(True),",
    "return or_(AgentCardRecord.agent_user_id.is_(None), linked_account_is_live)",
), observable_rows(computed_rows(AGT_DL_ITEMS, _agt_dict_and_live_model), _agt_dict_and_live_model, AGT_DL_FAULTS),
    _agt_dict_and_live_model, AGT_DL_FAULTS, gap=1400)


def _goauth_display_pic_model(state, fault):
    has_name, name_gt_128, pic_is_str, pic_https, pic_len_ok, pic_clean = state
    if has_name and fault != "skip-name-norm":
        name_src = "norm_trunc" if (name_gt_128 and fault != "skip-name-trunc") else "norm_full"
    else:
        name_src = "email_local"
    pic_ok = pic_is_str and pic_https and pic_len_ok and pic_clean and fault != "skip-pic-check"
    return f"{name_src}-p{int(pic_ok)}"


GO_DP_FAULTS = ("skip-name-norm", "skip-name-trunc", "skip-pic-check")
GO_DP_ITEMS = [
    (f"hn{int(hn)}-gt{int(gt)}-ps{int(ps)}-ph{int(ph)}-pl{int(pl)}-pc{int(pc)}", (hn, gt, ps, ph, pl, pc))
    for hn, gt, ps, ph, pl, pc in product((False, True), repeat=6)
    if (hn or not gt)
    and (ps or (not ph and not pl and not pc))
]

matrix(GOOGLE_OAUTH, "m141_goauth_display_name_and_picture", (
    "normalized_name = normalize_visible_name(raw_name) if isinstance(raw_name, str) else None",
    'display_name = normalized_name[:128] if normalized_name else cleaned_email.split("@", 1)[0][:128]',
    'if pic.startswith("https://") and len(pic) <= 512 and _picture_url_is_clean(pic):',
), observable_rows(computed_rows(GO_DP_ITEMS, _goauth_display_pic_model), _goauth_display_pic_model, GO_DP_FAULTS),
    _goauth_display_pic_model, GO_DP_FAULTS, gap=800)


def _rlf_fallback_release_model(state, fault):
    has_entries, member_found, remaining_nonempty, dirty_key = state
    if not has_entries:
        return "noop_empty"
    if not member_found and fault != "skip-member-eq":
        return f"kept-dt{int(dirty_key)}"
    popped = not remaining_nonempty and fault != "skip-pop-empty"
    touch = dirty_key and fault != "skip-touch-dirty"
    return f"del-p{int(popped)}-dt{int(touch)}"


RLF_FR_FAULTS = ("skip-member-eq", "skip-pop-empty", "skip-touch-dirty")
RLF_FR_ITEMS = [
    (f"he{int(he)}-mf{int(mf)}-rn{int(rn)}-dk{int(dk)}", (he, mf, rn, dk))
    for he, mf, rn, dk in product((False, True), repeat=4)
    if he or (not mf and not rn)
]

matrix(RATE_LIMIT_FB, "m141_rlf_fallback_release_exact", (
    "def _fallback_release(keys: list[str], member: str) -> None:",
    "if entries[index] == member:",
    "if not entries:",
    "_attempts.pop(key, None)",
    "_touch_fallback_dirty_locked(keys)",
), observable_rows(computed_rows(RLF_FR_ITEMS, _rlf_fallback_release_model), _rlf_fallback_release_model, RLF_FR_FAULTS),
    _rlf_fallback_release_model, RLF_FR_FAULTS, gap=600)


def _ar_register_gates_model(state, fault):
    user_type, secret_set, digest_ok, name_exists, integrity_err = state
    if user_type == "agent":
        if (not secret_set or not digest_ok) and fault != "skip-agent-enroll":
            return "reject_403_enroll"
    if name_exists and fault != "skip-exists-409":
        return "reject_409_exists"
    if integrity_err and fault != "skip-integrity-409":
        return "rollback_409"
    return "created"


AR_RG_FAULTS = ("skip-agent-enroll", "skip-exists-409", "skip-integrity-409")
AR_RG_ITEMS = [
    (f"{ut}-ss{int(ss)}-do{int(do)}-ne{int(ne)}-ie{int(ie)}", (ut, ss, do, ne, ie))
    for ut in ("human", "agent")
    for ss, do, ne, ie in product((False, True), repeat=4)
    if ut == "agent" or (ss and do)
]

matrix(AUTH_ROUTES, "m141_ar_register_gates", (
    'if payload.user_type == "agent":',
    "if not secret or not hmac.compare_digest(key.encode(\"utf-8\"), secret.encode(\"utf-8\")):",
    "if await find_username_matches(db, username):",
    "except IntegrityError:",
    "await db.rollback()",
), observable_rows(computed_rows(AR_RG_ITEMS, _ar_register_gates_model), _ar_register_gates_model, AR_RG_FAULTS),
    _ar_register_gates_model, AR_RG_FAULTS, gap=1400)


def _ar_email_send_code_model(state, fault):
    email_cfg, purpose, existing, human_active, send_ok = state
    if not email_cfg and fault != "skip-email-cfg":
        return "reject_503"
    if purpose == "register":
        if existing and fault != "skip-reg-exists":
            return "reject_409"
        return "sent" if (send_ok or fault == "skip-reg-revoke") else "revoke_raise"
    if existing and human_active:
        return "sent" if (send_ok or fault == "skip-login-revoke") else "revoke_raise"
    return "reserve_cooldown_ok" if fault != "skip-cooldown-reserve" else "silent_noop"


AR_ES_FAULTS = ("skip-email-cfg", "skip-reg-exists", "skip-reg-revoke", "skip-login-revoke", "skip-cooldown-reserve")
AR_ES_ITEMS = [
    (f"ec{int(ec)}-{p}-ex{int(ex)}-ha{int(ha)}-so{int(so)}", (ec, p, ex, ha, so))
    for ec in (False, True)
    for p in ("register", "login")
    for ex, ha, so in product((False, True), repeat=3)
    if (p == "login" or ha)
]

matrix(AUTH_ROUTES, "m141_ar_email_send_code_gates", (
    "if not email_is_configured(settings):",
    'if payload.purpose == "register":',
    "if existing is not None:",
    "await revoke_email_otp(normalized_email, \"register\", settings)",
    "await check_email_otp_cooldown(normalized_email, \"login\", settings, reserve=True)",
), observable_rows(computed_rows(AR_ES_ITEMS, _ar_email_send_code_model), _ar_email_send_code_model, AR_ES_FAULTS),
    _ar_email_send_code_model, AR_ES_FAULTS, gap=1400)


def _ar_change_password_model(state, fault):
    human_typ_sid, is_active, has_hash_pw_ok, revoke_pre, revoke_post = state
    if not human_typ_sid and fault != "skip-session-check":
        return "reject_400"
    if not is_active and fault != "skip-active":
        return "reject_401_inactive"
    if not has_hash_pw_ok and fault != "skip-pw":
        return "reject_401_pw"
    if not revoke_pre and fault != "skip-revoke-pre":
        return "reject_503_pre"
    if not revoke_post and fault != "skip-revoke-post":
        return "reject_503_post"
    return "changed"


AR_CP_FAULTS = ("skip-session-check", "skip-active", "skip-pw", "skip-revoke-pre", "skip-revoke-post")
AR_CP_ITEMS = [
    (f"hs{int(hs)}-ac{int(ac)}-pw{int(pw)}-r1{int(r1)}-r2{int(r2)}", (hs, ac, pw, r1, r2))
    for hs, ac, pw, r1, r2 in product((False, True), repeat=5)
]

matrix(AUTH_ROUTES, "m141_ar_change_password_gates", (
    'if current_user.user_type != "human" or token_payload.get("typ") != "human" or not sid:',
    "if not current_user.is_active:",
    "if not current_user.password_hash or not verify_password(payload.current_password, current_user.password_hash):",
    "if not revoke_other_sessions(current_user.id, str(sid)):",
    "await db.commit()",
    "if not revoke_other_sessions(current_user.id, str(sid)):",
), observable_rows(computed_rows(AR_CP_ITEMS, _ar_change_password_model), _ar_change_password_model, AR_CP_FAULTS),
    _ar_change_password_model, AR_CP_FAULTS, gap=900)


def _pg_boundary_type_model(state, fault):
    kind, regex_ok = state
    if kind == "str":
        return "int" if (regex_ok and fault != "skip-str-regex") else "value_error"
    if kind == "int":
        return "int" if fault != "skip-exact-int" else "value_error"
    return "value_error"


PG_BT_FAULTS = ("skip-str-regex", "skip-exact-int")
PG_BT_ITEMS = [
    (f"{k}-rx{int(rx)}", (k, rx))
    for k in ("str", "int", "bool", "float", "none")
    for rx in (False, True)
    if k == "str" or rx
]

matrix(PAGINATION, "m141_pg_boundary_type_strict", (
    "def is_canonical_integer_text(value: object) -> bool:",
    "if isinstance(value, str) and is_canonical_integer_text(value):",
    "if type(value) is int:",
    'raise ValueError("integer must be canonical base-10 text")',
), observable_rows(computed_rows(PG_BT_ITEMS, _pg_boundary_type_model), _pg_boundary_type_model, PG_BT_FAULTS),
    _pg_boundary_type_model, PG_BT_FAULTS, gap=600)


def _wsr_path_id_model(state, fault):
    non_empty, no_nul, no_surrogate = state
    return (
        (non_empty or fault == "skip-empty")
        and (no_nul or fault == "skip-nul")
        and (no_surrogate or fault == "skip-surrogate")
    )


WSR_PI_FAULTS = ("skip-empty", "skip-nul", "skip-surrogate")
WSR_PI_ITEMS = [
    (f"ne{int(ne)}-nn{int(nn)}-ns{int(ns)}", (ne, nn, ns))
    for ne, nn, ns in product((False, True), repeat=3)
]

matrix(WORK_STATE_ROUTES, "m141_wsr_is_storable_path_id", (
    "def _is_storable_path_id(value: str) -> bool:",
    'return bool(value) and "\\0" not in value and not any(0xD800 <= ord(ch) <= 0xDFFF for ch in value)',
), observable_rows(computed_rows(WSR_PI_ITEMS, _wsr_path_id_model), _wsr_path_id_model, WSR_PI_FAULTS),
    _wsr_path_id_model, WSR_PI_FAULTS, gap=400)


def _ar_email_login_model(state, fault):
    user_exists, is_human, is_active, verified_none, has_res = state
    if (not user_exists or not is_human) and fault != "skip-user-human":
        return "reject_401"
    if not is_active and fault != "skip-active":
        return "reject_401_inactive"
    rel = "rel" if (has_res and fault != "skip-release") else "norel"
    backfill = "set_ver" if (verified_none and fault != "skip-verify-backfill") else "keep_ver"
    return f"ok-{rel}-{backfill}"


AR_EL_FAULTS = ("skip-user-human", "skip-active", "skip-release", "skip-verify-backfill")
AR_EL_ITEMS = [
    (f"ue{int(ue)}-h{int(h)}-a{int(a)}-vn{int(vn)}-hr{int(hr)}", (ue, h, a, vn, hr))
    for ue, h, a, vn, hr in product((False, True), repeat=5)
]

matrix(AUTH_ROUTES, "m141_ar_email_login_gates", (
    'if user is None or user.user_type != "human":',
    'if not getattr(user, "is_active", True):',
    "if reservation is not None:",
    "await reservation.release()",
    "if user.email_verified_at is None:",
    "user.email_verified_at = now",
), observable_rows(computed_rows(AR_EL_ITEMS, _ar_email_login_model), _ar_email_login_model, AR_EL_FAULTS),
    _ar_email_login_model, AR_EL_FAULTS, gap=800)


def _ar_google_race_model(state, fault):
    winner_found, is_human, is_active, avatar_backfill, commit_ok = state
    if (not winner_found or not is_human) and fault != "skip-winner-human":
        return "reject_409_race"
    if not is_active and fault != "skip-winner-active":
        return "reject_401_inactive"
    if not commit_ok and fault != "skip-retry-conflict":
        return "rollback_409"
    return "ok_avatar" if (avatar_backfill and fault != "skip-avatar-backfill") else "ok_plain"


AR_GR_FAULTS = ("skip-winner-human", "skip-winner-active", "skip-retry-conflict", "skip-avatar-backfill")
AR_GR_ITEMS = [
    (f"wf{int(wf)}-h{int(h)}-a{int(a)}-av{int(av)}-co{int(co)}", (wf, h, a, av, co))
    for wf, h, a, av, co in product((False, True), repeat=5)
]

matrix(AUTH_ROUTES, "m141_ar_google_new_user_race_recovery", (
    'if winner_user is not None and winner_user.user_type == "human":',
    'if not getattr(winner_user, "is_active", True):',
    "if not winner_user.avatar_url and identity.picture:",
    "except IntegrityError:",
    'raise HTTPException(status_code=409, detail="账号创建并发冲突，请重试") from None',
), observable_rows(computed_rows(AR_GR_ITEMS, _ar_google_race_model), _ar_google_race_model, AR_GR_FAULTS),
    _ar_google_race_model, AR_GR_FAULTS, gap=1200)


def _ar_alloc_username_model(state, fault):
    cleaned_empty, len_lt_3, base_taken, retry_hit = state
    if cleaned_empty and fault != "skip-empty-user":
        src = "default_user"
    elif len_lt_3 and fault != "skip-prefix-short":
        src = "prefixed"
    else:
        src = "cleaned"
    if not base_taken and fault != "skip-base-free":
        return f"{src}:base"
    if retry_hit and fault != "skip-retry-hit":
        return f"{src}:hex3"
    return f"{src}:hex6"


AR_AU_FAULTS = ("skip-empty-user", "skip-prefix-short", "skip-base-free", "skip-retry-hit")
AR_AU_ITEMS = [
    (f"ce{int(ce)}-lt{int(lt)}-bt{int(bt)}-rh{int(rh)}", (ce, lt, bt, rh))
    for ce, lt, bt, rh in product((False, True), repeat=4)
    if not (ce and lt) and (bt or not rh)
]

matrix(AUTH_ROUTES, "m141_ar_allocate_unique_username", (
    "if not cleaned:",
    'cleaned = "user"',
    "if len(cleaned) < 3:",
    'cleaned = f"user_{cleaned}"',
    "if not await find_username_matches(db, base):",
    'candidate = f"{base}_{secrets.token_hex(3)}"',
    'return f"user_{secrets.token_hex(6)}"',
), observable_rows(computed_rows(AR_AU_ITEMS, _ar_alloc_username_model), _ar_alloc_username_model, AR_AU_FAULTS),
    _ar_alloc_username_model, AR_AU_FAULTS, gap=700)


def _act_signer_eligibility_model(state, fault):
    is_removed, is_paused, has_addr, role = state
    seat_signer = (not is_removed and not is_paused and has_addr) and fault != "skip-seat-filter"
    perm_signer = (role in ("owner", "member") and has_addr) and fault != "skip-role-filter"
    return f"s{int(seat_signer)}-p{int(perm_signer)}"


ACT_SE_FAULTS = ("skip-seat-filter", "skip-role-filter")
ACT_SE_ITEMS = [
    (f"rm{int(rm)}-ps{int(ps)}-ha{int(ha)}-{r}", (rm, ps, ha, r))
    for rm, ps, ha in product((False, True), repeat=3)
    for r in ("owner", "member", "viewer", "none")
]

matrix(ACTIVITY_SVC, "m141_act_checkpoint_signer_eligibility", (
    "active_seats = [s for s in seats if s.paused_at is None]",
    "if s.xmtp_address:",
    'RoomPermission.role.in_(("owner", "member")),',
), observable_rows(computed_rows(ACT_SE_ITEMS, _act_signer_eligibility_model), _act_signer_eligibility_model, ACT_SE_FAULTS),
    _act_signer_eligibility_model, ACT_SE_FAULTS, gap=1400)


def _goauth_jwks_resp_branch_model(state, fault):
    is_httpx, has_cl, cl_ok, body_ok, json_ok = state
    if is_httpx:
        if has_cl and not cl_ok and fault != "skip-declared-cl":
            return "reject_cl_503"
        if not body_ok and fault != "skip-aread-cap":
            return "reject_body_503"
        return "parse_ok" if (json_ok or fault == "skip-json-err") else "reject_json_503"
    if not json_ok and fault != "skip-json-err":
        return "reject_json_503"
    if not body_ok and fault != "skip-est-cap":
        return "reject_est_503"
    return "parse_ok"


GO_RB_FAULTS = ("skip-declared-cl", "skip-aread-cap", "skip-json-err", "skip-est-cap")
GO_RB_ITEMS = [
    (f"hx{int(hx)}-hc{int(hc)}-co{int(co)}-bo{int(bo)}-jo{int(jo)}", (hx, hc, co, bo, jo))
    for hx, hc, co, bo, jo in product((False, True), repeat=5)
    if (hx or (not hc and co))
    and (hc or co)
]

matrix(GOOGLE_OAUTH, "m141_goauth_jwks_response_branch", (
    "if isinstance(resp, httpx.Response):",
    'content_length = resp.headers.get("content-length")',
    "if declared > _MAX_GOOGLE_JWKS_BYTES:",
    "body = await resp.aread()",
    "if len(body) > _MAX_GOOGLE_JWKS_BYTES:",
    "payload = resp.json()",
    "if estimated_size > _MAX_GOOGLE_JWKS_BYTES:",
), observable_rows(computed_rows(GO_RB_ITEMS, _goauth_jwks_resp_branch_model), _goauth_jwks_resp_branch_model, GO_RB_FAULTS),
    _goauth_jwks_resp_branch_model, GO_RB_FAULTS, gap=900)


def run_checks(*, mutate: bool = False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
