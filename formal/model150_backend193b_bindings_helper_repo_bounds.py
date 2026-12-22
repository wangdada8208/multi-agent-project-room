"""Bounded Wave 213A backend bindings, helper, repository & security invariants (model150).

Covers all 19 Wave 193B backend files:
- backend/app/a2a/sse_global_quota.py
- backend/app/a2a/url_policy.py
- backend/app/activity/schemas.py
- backend/app/activity/workstream_storage.py
- backend/app/api/agent_bindings.py
- backend/app/api/invite_schemas.py
- backend/app/auth/rate_limit_awaiting.py
- backend/app/auth/rate_limit_proxy.py
- backend/app/auth/rate_limit_state.py
- backend/app/chat/plaintext_guard.py
- backend/app/core/eip191.py
- backend/app/core/observability.py
- backend/app/core/retention.py
- backend/app/gateway/routes.py
- backend/app/helper/routes.py
- backend/app/helper/schemas.py
- backend/app/permissions/schemas.py
- backend/app/repository/routes.py
- backend/app/repository/service.py

All family IDs use ``m150_be_``. All source anchors bind strictly to stable
top-level declarations (def/async def/class/module constants).
No credential literals appear in this model or any counterexample output.
"""

from collections import defaultdict
from itertools import product

from model126_backend178b_delivery_routine_share_bounds import register_matrix

MODEL = "wave213a-backend193b-bindings-helper-repo-bounds"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []

SSE_QUOTA = "backend/app/a2a/sse_global_quota.py"
URL_POLICY = "backend/app/a2a/url_policy.py"
ACT_SCHEMAS = "backend/app/activity/schemas.py"
WS_STORAGE = "backend/app/activity/workstream_storage.py"
AGENT_BINDINGS = "backend/app/api/agent_bindings.py"
INVITE_SCHEMAS = "backend/app/api/invite_schemas.py"
RL_AWAITING = "backend/app/auth/rate_limit_awaiting.py"
RL_PROXY = "backend/app/auth/rate_limit_proxy.py"
RL_STATE = "backend/app/auth/rate_limit_state.py"
PLAINTEXT_GUARD = "backend/app/chat/plaintext_guard.py"
EIP191 = "backend/app/core/eip191.py"
OBSERVABILITY = "backend/app/core/observability.py"
RETENTION = "backend/app/core/retention.py"
GATEWAY_ROUTES = "backend/app/gateway/routes.py"
HELPER_ROUTES = "backend/app/helper/routes.py"
HELPER_SCHEMAS = "backend/app/helper/schemas.py"
PERM_SCHEMAS = "backend/app/permissions/schemas.py"
REPO_ROUTES = "backend/app/repository/routes.py"
REPO_SERVICE = "backend/app/repository/service.py"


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
# 1. backend/app/a2a/sse_global_quota.py
# ==============================================================================

def _be_sse_acquire_gate(state, fault):
    in_tx, is_autocommit, iso_ok, total_ok, user_ok, expired_swept = state
    if in_tx and fault != "allow-nested-tx":
        return "unavailable"
    if is_autocommit and fault != "allow-autocommit":
        return "unavailable"
    if not iso_ok and fault != "skip-isolation":
        return "unavailable"
    if not expired_swept and fault != "skip-sweep":
        return "stale_count"
    if (not total_ok and fault != "skip-total-cap") or (not user_ok and fault != "skip-user-cap"):
        return "quota_exceeded"
    return "admitted"


matrix(SSE_QUOTA, "m150_be_sse_acquire_gate", (
    "async def acquire(",
), observable_rows(
    computed_rows(bool_items(6), _be_sse_acquire_gate),
    _be_sse_acquire_gate,
    ("allow-nested-tx", "allow-autocommit", "skip-isolation", "skip-sweep", "skip-total-cap", "skip-user-cap"),
), _be_sse_acquire_gate, (
    "allow-nested-tx", "allow-autocommit", "skip-isolation", "skip-sweep", "skip-total-cap", "skip-user-cap",
))


def _be_sse_renew_release_bind(state, fault):
    op, id_ok, owner_match, alive = state
    if not id_ok and fault != "skip-id-check":
        return "value_error"
    if op == "release":
        return "deleted" if (owner_match or fault == "ignore-owner") else "noop"
    if op == "bind_task":
        if not owner_match and fault != "ignore-owner":
            return "noop"
        if not alive and fault != "resurrect-expired":
            return "noop"
        return "bound"
    if not owner_match and fault != "ignore-owner":
        return "none"
    if not alive and fault != "resurrect-expired":
        return "none"
    return "renewed"


matrix(SSE_QUOTA, "m150_be_sse_renew_release_bind", (
    "async def renew(",
), observable_rows(
    computed_rows(
        (
            (f"{op}-i{int(i)}-o{int(o)}-a{int(a)}", (op, i, o, a))
            for op in ("renew", "release", "bind_task")
            for i, o, a in product((False, True), repeat=3)
        ),
        _be_sse_renew_release_bind,
    ),
    _be_sse_renew_release_bind,
    ("skip-id-check", "ignore-owner", "resurrect-expired"),
), _be_sse_renew_release_bind, ("skip-id-check", "ignore-owner", "resurrect-expired"))


def _be_sse_timing_and_sweep(state, fault):
    is_bool, is_finite, is_pos, renew_lt_lease, lease_le_day, timeout_le_30, sweep_ok = state
    if is_bool and fault != "allow-bool":
        return "reject_timing"
    if (not is_finite or not is_pos) and fault != "allow-nonpos":
        return "reject_timing"
    if not renew_lt_lease and fault != "allow-bad-renew":
        return "reject_timing"
    if not lease_le_day and fault != "allow-huge-lease":
        return "reject_timing"
    if not timeout_le_30 and fault != "allow-huge-timeout":
        return "reject_timing"
    if not sweep_ok and fault != "allow-bad-sweep":
        return "reject_sweep"
    return "ok"


matrix(SSE_QUOTA, "m150_be_sse_timing_and_sweep", (
    "class SSEGlobalQuota:",
), observable_rows(
    computed_rows(
        (
            (f"b{int(b)}-f{int(f)}-p{int(p)}-r{int(r)}-l{int(l)}-t{int(t)}-s{int(s)}", (b, f, p, r, l, t, s))
            for b, f, p, r, l, t, s in product((False, True), repeat=7)
            if (b and f and p and r and l and t and s) or (not b and (not f or not p or not r or not l or not t or not s or True))
        ),
        _be_sse_timing_and_sweep,
    ),
    _be_sse_timing_and_sweep,
    ("allow-bool", "allow-nonpos", "allow-bad-renew", "allow-huge-lease", "allow-huge-timeout", "allow-bad-sweep"),
), _be_sse_timing_and_sweep, (
    "allow-bool", "allow-nonpos", "allow-bad-renew", "allow-huge-lease", "allow-huge-timeout", "allow-bad-sweep",
))


# ==============================================================================
# 2. backend/app/a2a/url_policy.py
# ==============================================================================

def _be_url_disallowed_ip(state, fault):
    ipv4_mapped, site_local, loopback, private, link_local, is_global, metadata = state
    if ipv4_mapped and fault != "skip-mapped":
        return True
    if site_local and fault != "skip-sitelocal":
        return True
    if loopback and fault != "skip-loopback":
        return True
    if private and fault != "skip-private":
        return True
    if link_local and fault != "skip-linklocal":
        return True
    if not is_global and fault != "skip-nonglobal":
        return True
    if metadata and fault != "skip-metadata":
        return True
    return False


matrix(URL_POLICY, "m150_be_url_disallowed_ip", (
    "def is_disallowed_ip(",
), observable_rows(
    computed_rows(bool_items(7), _be_url_disallowed_ip),
    _be_url_disallowed_ip,
    ("skip-mapped", "skip-sitelocal", "skip-loopback", "skip-private", "skip-linklocal", "skip-nonglobal", "skip-metadata"),
), _be_url_disallowed_ip, (
    "skip-mapped", "skip-sitelocal", "skip-loopback", "skip-private", "skip-linklocal", "skip-nonglobal", "skip-metadata",
))


def _be_url_validate_gate(state, fault):
    stripped, has_ctrl, http_scheme, has_userinfo, has_backslash, port_ok, is_metadata = state
    if not stripped and fault != "skip-strip":
        return "reject"
    if has_ctrl and fault != "allow-ctrl":
        return "reject"
    if not http_scheme and fault != "allow-scheme":
        return "reject"
    if has_userinfo and fault != "allow-userinfo":
        return "reject"
    if has_backslash and fault != "allow-backslash":
        return "reject"
    if not port_ok and fault != "allow-port":
        return "reject"
    if is_metadata and fault != "allow-metadata":
        return "reject"
    return "accept"


matrix(URL_POLICY, "m150_be_url_validate_gate", (
    "def validate_agent_card_url(",
), observable_rows(
    computed_rows(bool_items(7), _be_url_validate_gate),
    _be_url_validate_gate,
    ("skip-strip", "allow-ctrl", "allow-scheme", "allow-userinfo", "allow-backslash", "allow-port", "allow-metadata"),
), _be_url_validate_gate, (
    "skip-strip", "allow-ctrl", "allow-scheme", "allow-userinfo", "allow-backslash", "allow-port", "allow-metadata",
))


def _be_url_allowlist_and_response(state, fault):
    allow_env, is_loopback, scheme_match, port_match, is_redirect, compressed, over_bytes = state
    allowed = (
        (allow_env or fault == "default-allow")
        and (is_loopback or fault == "allow-non-loopback")
        and (scheme_match or fault == "skip-scheme-match")
        and (port_match or fault == "skip-port-match")
    )
    if is_redirect and fault != "follow-redirect":
        return (allowed, "reject_redirect")
    if compressed and fault != "accept-compressed":
        return (allowed, "reject_compression")
    if over_bytes and fault != "allow-oversize":
        return (allowed, "reject_oversize")
    return (allowed, "ok")


matrix(URL_POLICY, "m150_be_url_allowlist_and_response", (
    "def check_local_allowlist(",
), observable_rows(
    computed_rows(bool_items(7), _be_url_allowlist_and_response),
    _be_url_allowlist_and_response,
    ("default-allow", "allow-non-loopback", "skip-scheme-match", "skip-port-match", "follow-redirect", "accept-compressed", "allow-oversize"),
), _be_url_allowlist_and_response, (
    "default-allow", "allow-non-loopback", "skip-scheme-match", "skip-port-match", "follow-redirect", "accept-compressed", "allow-oversize",
))


# ==============================================================================
# 3. backend/app/activity/schemas.py
# ==============================================================================

def _be_activity_event_bounds(state, fault):
    extra_key, actor_ok, seq_is_int, seq_range_ok, has_ctrl, len_ok = state
    if extra_key and fault != "allow-extra":
        return "reject"
    if not actor_ok and fault != "allow-actor":
        return "reject"
    if not seq_is_int and fault != "allow-bool-seq":
        return "reject"
    if not seq_range_ok and fault != "allow-oob-seq":
        return "reject"
    if has_ctrl and fault != "allow-ctrl":
        return "reject"
    if not len_ok and fault != "allow-overlong":
        return "reject"
    return "accept"


matrix(ACT_SCHEMAS, "m150_be_activity_event_bounds", (
    "class SafeActivityEventIn(",
), observable_rows(
    computed_rows(bool_items(6), _be_activity_event_bounds),
    _be_activity_event_bounds,
    ("allow-extra", "allow-actor", "allow-bool-seq", "allow-oob-seq", "allow-ctrl", "allow-overlong"),
), _be_activity_event_bounds, (
    "allow-extra", "allow-actor", "allow-bool-seq", "allow-oob-seq", "allow-ctrl", "allow-overlong",
))


def _be_activity_checkpoint_bounds(state, fault):
    ver_1, hash_hex64, addr_42, sig_132, ints_ok, no_ctrl = state
    if not ver_1 and fault != "allow-ver":
        return "reject"
    if not hash_hex64 and fault != "allow-hash":
        return "reject"
    if not addr_42 and fault != "allow-addr":
        return "reject"
    if not sig_132 and fault != "allow-sig":
        return "reject"
    if not ints_ok and fault != "allow-nonint":
        return "reject"
    if not no_ctrl and fault != "allow-ctrl":
        return "reject"
    return "accept"


matrix(ACT_SCHEMAS, "m150_be_activity_checkpoint_bounds", (
    "class SignedCheckpointIn(",
), observable_rows(
    computed_rows(bool_items(6), _be_activity_checkpoint_bounds),
    _be_activity_checkpoint_bounds,
    ("allow-ver", "allow-hash", "allow-addr", "allow-sig", "allow-nonint", "allow-ctrl"),
), _be_activity_checkpoint_bounds, (
    "allow-ver", "allow-hash", "allow-addr", "allow-sig", "allow-nonint", "allow-ctrl",
))


# ==============================================================================
# 4. backend/app/activity/workstream_storage.py
# ==============================================================================

def _be_workstream_breaker(state, fault):
    br_state, finite_now, cooloff_done, ping_ok = state
    if not finite_now and fault != "allow-nan-now":
        return ("deny", br_state)
    if br_state == "open":
        if not cooloff_done and fault != "skip-cooloff":
            return ("deny", "open")
        return ("allow", "closed" if (ping_ok or fault == "ignore-ping") else "open")
    if br_state == "half-open":
        return ("allow", "closed" if (ping_ok or fault == "ignore-ping") else "open")
    return ("allow", "closed" if (ping_ok or fault == "ignore-ping") else "open")


matrix(WS_STORAGE, "m150_be_workstream_breaker", (
    "def _breaker_allows_attempt(",
), observable_rows(
    computed_rows(
        (
            (f"{s}-f{int(f)}-c{int(c)}-p{int(p)}", (s, f, c, p))
            for s in ("closed", "open", "half-open")
            for f, c, p in product((False, True), repeat=3)
        ),
        _be_workstream_breaker,
    ),
    _be_workstream_breaker,
    ("allow-nan-now", "skip-cooloff", "ignore-ping"),
), _be_workstream_breaker, ("allow-nan-now", "skip-cooloff", "ignore-ping"))


def _be_workstream_lua_cas(state, fault):
    has_epoch_seq, epoch_cmp, seq_cmp, fp_match, updated_lt = state
    if has_epoch_seq:
        if epoch_cmp == "lt" and fault != "write-stale-epoch":
            return 0
        if epoch_cmp == "eq":
            if seq_cmp == "lt" and fault != "write-stale-seq":
                return 0
            if seq_cmp == "eq":
                if fp_match and fault != "overwrite-same":
                    return 2
                return 0 if fault != "allow-conflict" else 1
        return 1
    if updated_lt and fault != "write-stale-ts":
        return 0
    return 1


matrix(WS_STORAGE, "m150_be_workstream_lua_cas", (
    "WORKSTREAM_TTL_SECONDS =",
), observable_rows(
    computed_rows(
        (
            (f"e{int(e)}-{ec}-{sc}-f{int(f)}-u{int(u)}", (e, ec, sc, f, u))
            for e in (False, True)
            for ec in ("lt", "eq", "gt")
            for sc in ("lt", "eq", "gt")
            for f, u in product((False, True), repeat=2)
            if e or (ec == "eq" and sc == "eq" and not f)
        ),
        _be_workstream_lua_cas,
    ),
    _be_workstream_lua_cas,
    ("write-stale-epoch", "write-stale-seq", "overwrite-same", "allow-conflict", "write-stale-ts"),
), _be_workstream_lua_cas, (
    "write-stale-epoch", "write-stale-seq", "overwrite-same", "allow-conflict", "write-stale-ts",
))


# ==============================================================================
# 5. backend/app/api/agent_bindings.py
# ==============================================================================

def _be_binding_issue_gate(state, fault):
    is_human, active, under_rate, under_db_count, has_target, target_active, unique_match = state
    if (not is_human or not active) and fault != "skip-owner":
        return 403
    if not under_rate and fault != "skip-rate":
        return 429
    if not under_db_count and fault != "skip-db-count":
        return 429
    if has_target:
        if (not target_active or not unique_match) and fault != "skip-target":
            return 403
    return 201


matrix(AGENT_BINDINGS, "m150_be_binding_issue_gate", (
    "async def issue_invitation(",
), observable_rows(
    computed_rows(
        (
            (f"h{int(h)}-a{int(a)}-r{int(r)}-c{int(c)}-t{int(t)}-ta{int(ta)}-u{int(u)}", (h, a, r, c, t, ta, u))
            for h, a, r, c, t, ta, u in product((False, True), repeat=7)
            if t or (ta and u)
        ),
        _be_binding_issue_gate,
    ),
    _be_binding_issue_gate,
    ("skip-owner", "skip-rate", "skip-db-count", "skip-target"),
), _be_binding_issue_gate, ("skip-owner", "skip-rate", "skip-db-count", "skip-target"))


def _be_binding_claim_gate(state, fault):
    code_ok, digest_ok, owner_ok, invite_live, target_ok, agent_unbound = state
    if not code_ok and fault != "skip-code":
        return 409
    if not digest_ok and fault != "skip-digest":
        return 409
    if not owner_ok and fault != "skip-owner":
        return 409
    if not invite_live and fault != "skip-live":
        return 409
    if not target_ok and fault != "skip-target":
        return 409
    if not agent_unbound and fault != "rebind-agent":
        return 409
    return 200


matrix(AGENT_BINDINGS, "m150_be_binding_claim_gate", (
    "async def claim_invitation(",
), observable_rows(
    computed_rows(bool_items(6), _be_binding_claim_gate),
    _be_binding_claim_gate,
    ("skip-code", "skip-digest", "skip-owner", "skip-live", "skip-target", "rebind-agent"),
), _be_binding_claim_gate, (
    "skip-code", "skip-digest", "skip-owner", "skip-live", "skip-target", "rebind-agent",
))


def _be_binding_revoke_gate(state, fault):
    is_human, active, id_ok, found_owner, unconsumed, unrevoked = state
    if (not is_human or not active) and fault != "skip-human":
        return 403
    if (not id_ok or not found_owner) and fault != "skip-owner-match":
        return 404
    if (not unconsumed or not unrevoked) and fault != "double-revoke":
        return 409
    return 200


matrix(AGENT_BINDINGS, "m150_be_binding_revoke_gate", (
    "async def revoke_invitation(",
), observable_rows(
    computed_rows(bool_items(6), _be_binding_revoke_gate),
    _be_binding_revoke_gate,
    ("skip-human", "skip-owner-match", "double-revoke"),
), _be_binding_revoke_gate, ("skip-human", "skip-owner-match", "double-revoke"))


# ==============================================================================
# 6. backend/app/api/invite_schemas.py
# ==============================================================================

def _be_invite_schema_bounds(state, fault):
    max_uses_kind, use_count_kind, scopes_ok, role, has_ts = state
    if max_uses_kind != "nonneg_int" and fault != "allow-bad-max":
        return "reject"
    if use_count_kind != "nonneg_int" and fault != "allow-bad-use":
        return "reject"
    if not scopes_ok and fault != "allow-bad-scopes":
        return "reject"
    if role not in ("member", "viewer") and fault != "allow-owner-role":
        return "reject"
    return "iso" if (has_ts or fault == "empty-ts") else "none"


matrix(INVITE_SCHEMAS, "m150_be_invite_schema_bounds", (
    "class RoomInviteView(",
), observable_rows(
    computed_rows(
        (
            (f"m_{m}-u_{u}-s{int(s)}-r_{r}-t{int(t)}", (m, u, s, r, t))
            for m in ("nonneg_int", "neg", "bool")
            for u in ("nonneg_int", "neg", "bool")
            for s in (False, True)
            for r in ("member", "viewer", "owner")
            for t in (False, True)
        ),
        _be_invite_schema_bounds,
    ),
    _be_invite_schema_bounds,
    ("allow-bad-max", "allow-bad-use", "allow-bad-scopes", "allow-owner-role", "empty-ts"),
), _be_invite_schema_bounds, ("allow-bad-max", "allow-bad-use", "allow-bad-scopes", "allow-owner-role", "empty-ts"))


# ==============================================================================
# 7. backend/app/auth/rate_limit_awaiting.py
# ==============================================================================

def _be_rl_awaiting_detect(state, fault):
    has_frame, valid_lasti, cache_full, next_op = state
    if not has_frame and fault != "crash-no-frame":
        return False
    if not valid_lasti and fault != "allow-bad-lasti":
        return False
    if next_op == "END" and fault != "overflow-index":
        return False
    if cache_full and fault == "keep-unbounded-cache":
        return "unbounded"
    return next_op in ("GET_AWAITABLE", "SEND") if fault != "always-false" else False


matrix(RL_AWAITING, "m150_be_rl_awaiting_detect", (
    "def _caller_is_awaiting(",
), observable_rows(
    computed_rows(
        (
            (f"f{int(f)}-l{int(l)}-c{int(c)}-{op}", (f, l, c, op))
            for f, l, c in product((False, True), repeat=3)
            for op in ("GET_AWAITABLE", "SEND", "POP_TOP", "END")
        ),
        _be_rl_awaiting_detect,
    ),
    _be_rl_awaiting_detect,
    ("crash-no-frame", "allow-bad-lasti", "overflow-index", "keep-unbounded-cache", "always-false"),
), _be_rl_awaiting_detect, (
    "crash-no-frame", "allow-bad-lasti", "overflow-index", "keep-unbounded-cache", "always-false",
))


# ==============================================================================
# 8. backend/app/auth/rate_limit_proxy.py
# ==============================================================================

def _be_rl_proxy_trust(state, fault):
    is_prod, env_blank, env_set, is_private_default, ipv4_mapped = state
    if not is_prod:
        return True if (not ipv4_mapped or fault != "miss-mapped") else False
    if env_blank and is_private_default and fault != "trust-default-in-prod":
        return False
    if not env_set and is_private_default and fault != "trust-default-in-prod":
        return False
    if ipv4_mapped and fault == "miss-mapped":
        return False
    return True


matrix(RL_PROXY, "m150_be_rl_proxy_trust", (
    "def _effective_trusted_proxies(",
), observable_rows(
    computed_rows(bool_items(5), _be_rl_proxy_trust),
    _be_rl_proxy_trust,
    ("trust-default-in-prod", "miss-mapped"),
), _be_rl_proxy_trust, ("trust-default-in-prod", "miss-mapped"))


def _be_rl_client_ip_walk(state, fault):
    direct_trusted, has_xff, hops_clean, all_trusted, untrusted_valid = state
    if (not has_xff or not direct_trusted) and fault != "trust-untrusted-xff":
        return "client_host"
    if not hops_clean and fault != "allow-ctrl-hop":
        return "client_host"
    if all_trusted:
        return "leftmost_hop" if fault != "return-rightmost" else "rightmost_hop"
    if not untrusted_valid and fault != "accept-invalid-hop":
        return "client_host"
    return "rightmost_untrusted" if fault != "take-leftmost-forged" else "leftmost_hop"


matrix(RL_PROXY, "m150_be_rl_client_ip_walk", (
    "def _client_ip(",
), observable_rows(
    computed_rows(bool_items(5), _be_rl_client_ip_walk),
    _be_rl_client_ip_walk,
    ("trust-untrusted-xff", "allow-ctrl-hop", "return-rightmost", "accept-invalid-hop", "take-leftmost-forged"),
), _be_rl_client_ip_walk, (
    "trust-untrusted-xff", "allow-ctrl-hop", "return-rightmost", "accept-invalid-hop", "take-leftmost-forged",
))


# ==============================================================================
# 9. backend/app/auth/rate_limit_state.py
# ==============================================================================

def _be_rl_lru_bounds(state, fault):
    max_keys_ok, existing, at_cap, op = state
    if not max_keys_ok and fault != "allow-bool-max":
        return "value_error"
    if op == "set":
        if existing:
            return "move_to_end" if fault != "skip-lru-touch" else "keep_order"
        if at_cap and fault != "skip-evict":
            return "evict_oldest_and_insert"
        return "insert"
    if existing:
        return "move_to_end" if fault != "skip-lru-touch" else "keep_order"
    return "missing"


matrix(RL_STATE, "m150_be_rl_lru_bounds", (
    "class _BoundedLRUDict(",
), observable_rows(
    computed_rows(
        (
            (f"k{int(k)}-e{int(e)}-c{int(c)}-{op}", (k, e, c, op))
            for k, e, c in product((False, True), repeat=3)
            for op in ("set", "get")
        ),
        _be_rl_lru_bounds,
    ),
    _be_rl_lru_bounds,
    ("allow-bool-max", "skip-lru-touch", "skip-evict"),
), _be_rl_lru_bounds, ("allow-bool-max", "skip-lru-touch", "skip-evict"))


# ==============================================================================
# 10. backend/app/chat/plaintext_guard.py
# ==============================================================================

def _be_plaintext_guard_display(state, fault):
    has_nonprint, over_128, is_empty = state
    if is_empty:
        return "empty"
    sanitized = "masked" if (has_nonprint and fault != "leak-ctrl") else "raw"
    bounded = "clipped_128" if (over_128 and fault != "unbounded") else "full"
    return (sanitized, bounded)


matrix(PLAINTEXT_GUARD, "m150_be_plaintext_guard_display", (
    "class PlaintextStorageForbidden(",
), observable_rows(
    computed_rows(bool_items(3), _be_plaintext_guard_display),
    _be_plaintext_guard_display,
    ("leak-ctrl", "unbounded"),
), _be_plaintext_guard_display, ("leak-ctrl", "unbounded"))


# ==============================================================================
# 11. backend/app/core/eip191.py
# ==============================================================================

def _be_eip191_issue_gate(state, fault):
    addr_len42, action_ok, resource_ok, under_cap, has_newline = state
    if not action_ok and fault != "skip-action":
        return 422
    if not resource_ok and fault != "skip-resource":
        return 422
    if not addr_len42 and fault != "skip-addr-len":
        return 422
    if has_newline and fault != "allow-crlf":
        return 422
    if not under_cap and fault != "skip-cap":
        return 429
    return 200


matrix(EIP191, "m150_be_eip191_issue_gate", (
    "async def issue_nonce(",
), observable_rows(
    computed_rows(bool_items(5), _be_eip191_issue_gate),
    _be_eip191_issue_gate,
    ("skip-action", "skip-resource", "skip-addr-len", "allow-crlf", "skip-cap"),
), _be_eip191_issue_gate, ("skip-action", "skip-resource", "skip-addr-len", "allow-crlf", "skip-cap"))


def _be_eip191_require_gate(state, fault):
    row_match, sig_len132, signer_match, rowcount_1, consumed, expired = state
    if not row_match and fault != "skip-binding":
        return 422
    if not sig_len132 and fault != "skip-sig-len":
        return 422
    if not signer_match and fault != "skip-signer":
        return 422
    if rowcount_1 and fault != "replay-accept":
        return 200
    if consumed and fault != "skip-consumed":
        return 409
    if expired and fault != "skip-expired":
        return 410
    return 409


matrix(EIP191, "m150_be_eip191_require_gate", (
    "async def require_signed_nonce(",
), observable_rows(
    computed_rows(bool_items(6), _be_eip191_require_gate),
    _be_eip191_require_gate,
    ("skip-binding", "skip-sig-len", "skip-signer", "replay-accept", "skip-consumed", "skip-expired"),
), _be_eip191_require_gate, (
    "skip-binding", "skip-sig-len", "skip-signer", "replay-accept", "skip-consumed", "skip-expired",
))


# ==============================================================================
# 12. backend/app/core/observability.py
# ==============================================================================

def _be_obs_scrub_and_args(state, fault):
    sensitive_key, template_masked, args_kind, has_slots, depth_hit = state
    if sensitive_key and fault != "leak-sensitive-key":
        return "redacted"
    if depth_hit and fault != "ignore-depth":
        return "redacted"
    if args_kind == "dict":
        if template_masked and fault != "keep-dict-args":
            return "cleared_args"
        return "deep_scrub_dict"
    if args_kind == "tuple":
        if template_masked:
            if has_slots and fault != "keep-slots":
                return "collapsed_prefix_redacted"
            return "cleared_args"
        return "deep_scrub_tuple"
    return "pass"


matrix(OBSERVABILITY, "m150_be_obs_scrub_and_args", (
    "def _scrub_record_args(",
), observable_rows(
    computed_rows(
        (
            (f"k{int(k)}-t{int(t)}-{ak}-s{int(s)}-d{int(d)}", (k, t, ak, s, d))
            for k, t, s, d in product((False, True), repeat=4)
            for ak in ("dict", "tuple", "other")
        ),
        _be_obs_scrub_and_args,
    ),
    _be_obs_scrub_and_args,
    ("leak-sensitive-key", "ignore-depth", "keep-dict-args", "keep-slots"),
), _be_obs_scrub_and_args, ("leak-sensitive-key", "ignore-depth", "keep-dict-args", "keep-slots"))


def _be_obs_metrics_bounds(state, fault):
    is_bool, finite, non_neg, exists, at_max = state
    if is_bool and fault != "allow-bool":
        return "drop"
    if not finite and fault != "allow-nan":
        return "drop"
    if not non_neg and fault != "allow-neg":
        return "drop"
    if exists:
        return "update_existing"
    if at_max and fault != "grow-unbounded":
        return "drop_cardinality"
    return "insert"


matrix(OBSERVABILITY, "m150_be_obs_metrics_bounds", (
    "class Metrics:",
), observable_rows(
    computed_rows(bool_items(5), _be_obs_metrics_bounds),
    _be_obs_metrics_bounds,
    ("allow-bool", "allow-nan", "allow-neg", "grow-unbounded"),
), _be_obs_metrics_bounds, ("allow-bool", "allow-nan", "allow-neg", "grow-unbounded"))


# ==============================================================================
# 13. backend/app/core/retention.py
# ==============================================================================

def _be_retention_temp_file(state, fault):
    stored_ok, in_active, final_exists, size_match, stale, dry_run = state
    if not stored_ok:
        if stale:
            return "would_delete_temp" if dry_run else ("delete_temp" if fault != "delete-in-dryrun" else "would_delete_temp")
        return "keep_grace"
    if in_active:
        if final_exists:
            return "would_delete_temp" if dry_run else "delete_temp"
        if size_match:
            if fault == "skip-finalize":
                return "delete_temp"
            return "would_complete" if dry_run else "complete_upload"
        if stale:
            return "would_delete_temp" if dry_run else "delete_temp"
        return "keep_grace"
    if stale:
        if fault == "delete-fresh":
            return "keep_grace"
        return "would_delete_temp" if dry_run else "delete_temp"
    return "keep_grace" if fault != "delete-fresh" else "delete_temp"


matrix(RETENTION, "m150_be_retention_temp_file", (
    "async def reconcile_orphan_files(",
), observable_rows(
    computed_rows(bool_items(6), _be_retention_temp_file),
    _be_retention_temp_file,
    ("delete-in-dryrun", "skip-finalize", "delete-fresh"),
), _be_retention_temp_file, ("delete-in-dryrun", "skip-finalize", "delete-fresh"))


def _be_retention_regular_and_dangling(state, fault):
    in_active, stale, dry_run, path_safe, completed = state
    if not path_safe and fault != "ignore-unsafe-path":
        return "error_unsafe"
    if in_active:
        if completed:
            return "kept_active"
        return "kept_active" if fault != "report-dangling-active" else "dangling"
    if stale:
        if dry_run and fault == "delete-in-dryrun":
            return "delete_orphan"
        return "would_delete_orphan" if dry_run else "delete_orphan"
    return "keep_grace" if fault != "delete-fresh" else "delete_orphan"


matrix(RETENTION, "m150_be_retention_regular_and_dangling", (
    "class FileReconciliationReport:",
), observable_rows(
    computed_rows(bool_items(5), _be_retention_regular_and_dangling),
    _be_retention_regular_and_dangling,
    ("ignore-unsafe-path", "report-dangling-active", "delete-in-dryrun", "delete-fresh"),
), _be_retention_regular_and_dangling, (
    "ignore-unsafe-path", "report-dangling-active", "delete-in-dryrun", "delete-fresh",
))


# ==============================================================================
# 14. backend/app/gateway/routes.py
# ==============================================================================

def _be_gateway_safe_url(state, fault):
    is_str, has_invis, len_ok, has_bs, http_scheme, has_host, has_secret_part = state
    if not is_str and fault != "allow-nonstr":
        return "empty"
    if has_invis and fault != "allow-invis":
        return "empty"
    if not len_ok and fault != "allow-overlong":
        return "empty"
    if has_bs and fault != "allow-bs":
        return "empty"
    if (not http_scheme or not has_host) and fault != "allow-bad-scheme":
        return "empty"
    if has_secret_part and fault != "leak-query-creds":
        return "stripped_origin_path"
    return "origin_path"


matrix(GATEWAY_ROUTES, "m150_be_gateway_safe_url", (
    "def _safe_public_url(",
), observable_rows(
    computed_rows(bool_items(7), _be_gateway_safe_url),
    _be_gateway_safe_url,
    ("allow-nonstr", "allow-invis", "allow-overlong", "allow-bs", "allow-bad-scheme", "leak-query-creds"),
), _be_gateway_safe_url, (
    "allow-nonstr", "allow-invis", "allow-overlong", "allow-bs", "allow-bad-scheme", "leak-query-creds",
))


# ==============================================================================
# 15. backend/app/helper/routes.py
# ==============================================================================

def _be_helper_auth_gate(state, fault):
    kind, has_bearer, prefix_ok, user_type, active = state
    if kind == "helper":
        if (not has_bearer or not prefix_ok) and fault != "skip-prefix":
            return 401
        return 200
    if kind == "heartbeat":
        if (not has_bearer or not prefix_ok) and fault != "skip-prefix":
            return 401
        return "allow_revoked" if fault != "deny-revoked-hb" else 401
    if user_type != "human" and fault != "skip-human":
        return 403
    if not active and fault != "skip-active":
        return 401
    return 200


matrix(HELPER_ROUTES, "m150_be_helper_auth_gate", (
    "async def get_current_helper(",
), observable_rows(
    computed_rows(
        (
            (f"{k}-b{int(b)}-p{int(p)}-{ut}-a{int(a)}", (k, b, p, ut, a))
            for k in ("helper", "heartbeat", "human")
            for b, p, a in product((False, True), repeat=3)
            for ut in ("human", "agent")
            if k == "human" or (ut == "human" and a)
        ),
        _be_helper_auth_gate,
    ),
    _be_helper_auth_gate,
    ("skip-prefix", "deny-revoked-hb", "skip-human", "skip-active"),
), _be_helper_auth_gate, ("skip-prefix", "deny-revoked-hb", "skip-human", "skip-active"))


def _be_helper_seat_route_gate(state, fault):
    op, is_human, is_agent, write_room = state
    if op in ("pause", "resume", "remove", "group_added"):
        if not is_human and fault != "skip-human":
            return 403
        if not write_room and fault != "skip-write-room":
            return 403
        return "no_content_pause" if op == "pause" else "no_content"
    if op in ("agent_status", "agent_token"):
        if not is_agent and fault != "skip-agent":
            return 403
        if op == "agent_token":
            return "no_store_token" if fault != "drop-no-store" else "cached_token"
        return "readable_status"
    return "no_store" if fault != "drop-no-store" else "cached"


matrix(HELPER_ROUTES, "m150_be_helper_seat_route_gate", (
    "async def pause_room_seat(",
), observable_rows(
    computed_rows(
        (
            (f"{op}-h{int(h)}-ag{int(ag)}-w{int(w)}", (op, h, ag, w))
            for op in ("pause", "resume", "remove", "group_added", "agent_status", "agent_token", "pair")
            for h, ag, w in product((False, True), repeat=3)
        ),
        _be_helper_seat_route_gate,
    ),
    _be_helper_seat_route_gate,
    ("skip-human", "skip-write-room", "skip-agent", "drop-no-store"),
), _be_helper_seat_route_gate, ("skip-human", "skip-write-room", "skip-agent", "drop-no-store"))


# ==============================================================================
# 16. backend/app/helper/schemas.py
# ==============================================================================

def _be_helper_trust_and_key(state, fault):
    kind, key_shape, key_len_ok, addr_ok = state
    if kind in ("claude-code", "codex", "gemini-cli", "cli-agent"):
        tier = "local-cli"
    elif kind in ("openai-compatible", "http-model", "cloud-agent"):
        tier = "cloud-api"
    else:
        tier = "custom-webhook" if fault != "default-local-cli" else "local-cli"
    key_ok = (key_shape in ("bare", "magpie", "manual")) and (key_len_ok or fault == "allow-long-key")
    valid_addr = addr_ok or fault == "skip-addr"
    return (tier, key_ok and valid_addr)


matrix(HELPER_SCHEMAS, "m150_be_helper_trust_and_key", (
    "def trust_tier(",
), observable_rows(
    computed_rows(
        (
            (f"{k}-{ks}-l{int(kl)}-a{int(ao)}", (k, ks, kl, ao))
            for k in ("claude-code", "openai-compatible", "webhook", "unknown")
            for ks in ("bare", "magpie", "manual", "traversal")
            for kl, ao in product((False, True), repeat=2)
        ),
        _be_helper_trust_and_key,
    ),
    _be_helper_trust_and_key,
    ("default-local-cli", "allow-long-key", "skip-addr"),
), _be_helper_trust_and_key, ("default-local-cli", "allow-long-key", "skip-addr"))


def _be_helper_heartbeat_gate(state, fault):
    dup_seat, dup_agent, ver_invis, room_id_ok, seat_id_ok = state
    if dup_seat and fault != "allow-dup-seat":
        return "reject"
    if dup_agent and fault != "allow-dup-agent":
        return "reject"
    if ver_invis and fault != "allow-invis-ver":
        return "reject"
    if not room_id_ok and fault != "allow-bad-room":
        return "reject"
    if not seat_id_ok and fault != "allow-bad-seat":
        return "reject"
    return "accept"


matrix(HELPER_SCHEMAS, "m150_be_helper_heartbeat_gate", (
    "class HeartbeatRequest(",
), observable_rows(
    computed_rows(bool_items(5), _be_helper_heartbeat_gate),
    _be_helper_heartbeat_gate,
    ("allow-dup-seat", "allow-dup-agent", "allow-invis-ver", "allow-bad-room", "allow-bad-seat"),
), _be_helper_heartbeat_gate, (
    "allow-dup-seat", "allow-dup-agent", "allow-invis-ver", "allow-bad-room", "allow-bad-seat",
))


# ==============================================================================
# 17. backend/app/permissions/schemas.py
# ==============================================================================

def _be_perm_created_at(state, fault):
    val_kind, non_empty, has_ctrl, has_surrogate = state
    if val_kind == "datetime":
        return "iso"
    if val_kind != "str":
        return "reject" if fault != "allow-nonstr" else "iso"
    if not non_empty and fault != "allow-empty":
        return "reject"
    if (has_ctrl or has_surrogate) and fault != "allow-ctrl":
        return "reject"
    return "ok"


matrix(PERM_SCHEMAS, "m150_be_perm_created_at", (
    "class RoomPermissionView(",
), observable_rows(
    computed_rows(
        (
            (f"{vk}-n{int(n)}-c{int(c)}-s{int(s)}", (vk, n, c, s))
            for vk in ("datetime", "str", "other")
            for n, c, s in product((False, True), repeat=3)
            if vk == "str" or (n and not c and not s)
        ),
        _be_perm_created_at,
    ),
    _be_perm_created_at,
    ("allow-nonstr", "allow-empty", "allow-ctrl"),
), _be_perm_created_at, ("allow-nonstr", "allow-empty", "allow-ctrl"))


# ==============================================================================
# 18. backend/app/repository/routes.py
# ==============================================================================

def _be_repo_route_guard(state, fault):
    extra_qp, canon_limit, room_id_ok, is_symlink, parent_ok, git_dir_ok = state
    if extra_qp and fault != "allow-extra-qp":
        return 422
    if not canon_limit and fault != "allow-noncanon-limit":
        return 422
    if not room_id_ok and fault != "allow-bad-roomid":
        return 404
    if is_symlink and fault != "follow-symlink":
        return 404
    if not parent_ok and fault != "allow-escape":
        return 404
    if not git_dir_ok and fault != "allow-git-symlink":
        return 404
    return 200


matrix(REPO_ROUTES, "m150_be_repo_route_guard", (
    "def _service(",
), observable_rows(
    computed_rows(bool_items(6), _be_repo_route_guard),
    _be_repo_route_guard,
    ("allow-extra-qp", "allow-noncanon-limit", "allow-bad-roomid", "follow-symlink", "allow-escape", "allow-git-symlink"),
), _be_repo_route_guard, (
    "allow-extra-qp", "allow-noncanon-limit", "allow-bad-roomid", "follow-symlink", "allow-escape", "allow-git-symlink",
))


# ==============================================================================
# 19. backend/app/repository/service.py
# ==============================================================================

def _be_repo_git_proc_bounds(state, fault):
    timed_out, truncated, rc_nz, ends_nl, over_entries = state
    if timed_out and fault != "ignore-timeout":
        return "kill_and_raise"
    if rc_nz and not truncated and fault != "ignore-rc":
        return "raise_err"
    drop_tail = truncated and not ends_nl and fault != "keep-partial-line"
    capped = over_entries and fault != "unbounded-lines"
    return (drop_tail, capped)


matrix(REPO_SERVICE, "m150_be_repo_git_proc_bounds", (
    "class _GitOutput:",
), observable_rows(
    computed_rows(bool_items(5), _be_repo_git_proc_bounds),
    _be_repo_git_proc_bounds,
    ("ignore-timeout", "ignore-rc", "keep-partial-line", "unbounded-lines"),
), _be_repo_git_proc_bounds, ("ignore-timeout", "ignore-rc", "keep-partial-line", "unbounded-lines"))


def _be_repo_log_parse(state, fault):
    limit_kind, has_term, has_hash, complete_fields = state
    if limit_kind in ("bool", "float", "invalid"):
        eff_limit = 10 if fault != "crash-limit" else -1
    else:
        eff_limit = 50 if limit_kind == "gt50" else (1 if limit_kind == "lt1" else 10)
    if (not complete_fields or not has_term or not has_hash) and fault != "emit-truncated-commit":
        return (eff_limit, "stop")
    return (eff_limit, "emit")


matrix(REPO_SERVICE, "m150_be_repo_log_parse", (
    "class GitService:",
), observable_rows(
    computed_rows(
        (
            (f"{lk}-t{int(t)}-h{int(h)}-c{int(c)}", (lk, t, h, c))
            for lk in ("bool", "float", "invalid", "gt50", "lt1", "ok")
            for t, h, c in product((False, True), repeat=3)
        ),
        _be_repo_log_parse,
    ),
    _be_repo_log_parse,
    ("crash-limit", "emit-truncated-commit"),
), _be_repo_log_parse, ("crash-limit", "emit-truncated-commit"))


# ==============================================================================
# Extended Wave 193B backend invariants (DNS pinning, redaction, schemas, helper)
# ==============================================================================

def _be_url_dns_and_pinned_request(state, fault):
    addrinfo_empty, any_disallowed, is_ipv6, is_https, default_port, has_probe_path = state
    if addrinfo_empty and fault != "allow-empty-dns":
        return "reject_no_records"
    if any_disallowed and fault != "allow-mixed-dns":
        return "reject_rebinding"
    bracketed = "ipv6_bracket" if (is_ipv6 and fault != "omit-v6-bracket") else "plain_host"
    sni = "with_sni" if (is_https and fault != "drop-sni") else "no_sni"
    host_port = "host_only" if (default_port and fault != "force-port") else "host_port"
    path_mode = "joined" if has_probe_path else "base"
    return (bracketed, sni, host_port, path_mode)


matrix(URL_POLICY, "m150_be_url_dns_and_pinned_request", (
    "def build_pinned_request(",
), observable_rows(
    computed_rows(bool_items(6), _be_url_dns_and_pinned_request),
    _be_url_dns_and_pinned_request,
    ("allow-empty-dns", "allow-mixed-dns", "omit-v6-bracket", "drop-sni", "force-port"),
), _be_url_dns_and_pinned_request, (
    "allow-empty-dns", "allow-mixed-dns", "omit-v6-bracket", "drop-sni", "force-port",
))


def _be_url_egress_headers_and_sse(state, fault):
    has_host_hdr, has_ae_hdr, has_custom_hdr, is_sse_ct, is_redirect, is_compressed = state
    strip_host = has_host_hdr and fault != "forward-caller-host"
    strip_ae = has_ae_hdr and fault != "forward-caller-ae"
    keep_custom = has_custom_hdr
    if is_redirect and fault != "allow-sse-redirect":
        return "reject_redirect"
    if is_compressed and fault != "allow-sse-compressed":
        return "reject_compression"
    if not is_sse_ct and fault != "allow-non-sse":
        return "reject_content_type"
    return (strip_host, strip_ae, keep_custom)


matrix(URL_POLICY, "m150_be_url_egress_headers_and_sse", (
    "def _egress_headers(",
), observable_rows(
    computed_rows(bool_items(6), _be_url_egress_headers_and_sse),
    _be_url_egress_headers_and_sse,
    ("forward-caller-host", "forward-caller-ae", "allow-sse-redirect", "allow-sse-compressed", "allow-non-sse"),
), _be_url_egress_headers_and_sse, (
    "forward-caller-host", "forward-caller-ae", "allow-sse-redirect", "allow-sse-compressed", "allow-non-sse",
))


def _be_obs_deep_scrub_and_token(state, fault):
    len_ok, charset_ok, has_upper, has_lower, has_digit, is_partial, is_opaque = state
    mix_count = sum((has_upper, has_lower, has_digit))
    looks_token = (
        len_ok and charset_ok and mix_count >= 2
        if fault != "mask-pure-hex"
        else (len_ok and charset_ok)
    )
    if is_partial and fault != "skip-partial":
        return ("scrub_partial", looks_token)
    if is_opaque and fault != "skip-opaque":
        return ("scrub_opaque", looks_token)
    return ("plain", looks_token)


matrix(OBSERVABILITY, "m150_be_obs_deep_scrub_and_token", (
    "def _looks_like_capability_token(",
), observable_rows(
    computed_rows(
        (
            (f"l{int(l)}-c{int(c)}-u{int(u)}-lo{int(lo)}-d{int(d)}-p{int(p)}-o{int(o)}", (l, c, u, lo, d, p, o))
            for l, c, u, lo, d, p, o in product((False, True), repeat=7)
            if not (p and o) and (l or c)
        ),
        _be_obs_deep_scrub_and_token,
    ),
    _be_obs_deep_scrub_and_token,
    ("mask-pure-hex", "skip-partial", "skip-opaque"),
), _be_obs_deep_scrub_and_token, ("mask-pure-hex", "skip-partial", "skip-opaque"))


def _be_obs_redact_record(state, fault):
    already_redacted, msg_is_str, msg_is_dict, has_sensitive_extra, has_exc_info, has_exc_text = state
    if already_redacted and fault != "double-redact":
        return "noop_idempotent"
    msg_op = "scrub_str" if msg_is_str else ("redact_struct" if msg_is_dict else "keep_msg")
    extra_op = "mask_extra" if (has_sensitive_extra and fault != "leak-extra") else "keep_extra"
    exc_op = "format_scrub_clear" if (has_exc_info and not has_exc_text and fault != "leak-exc") else (
        "scrub_text" if has_exc_text else "no_exc"
    )
    return (msg_op, extra_op, exc_op)


matrix(OBSERVABILITY, "m150_be_obs_redact_record", (
    "def _redact_record(",
), observable_rows(
    computed_rows(
        (
            (f"ar{int(ar)}-ms{int(ms)}-md{int(md)}-se{int(se)}-ei{int(ei)}-et{int(et)}", (ar, ms, md, se, ei, et))
            for ar, ms, md, se, ei, et in product((False, True), repeat=6)
            if not (ms and md)
        ),
        _be_obs_redact_record,
    ),
    _be_obs_redact_record,
    ("double-redact", "leak-extra", "leak-exc"),
), _be_obs_redact_record, ("double-redact", "leak-extra", "leak-exc"))


def _be_eip191_normalize_and_recover(state, fault):
    is_str, len_42, hex_ok, has_ctrl, sig_len_132, sig_hex_ok = state
    if (not is_str or has_ctrl) and fault != "skip-vm":
        return "reject_field"
    if (not len_42 or not hex_ok) and fault != "allow-bad-addr":
        return "reject_addr"
    if (not sig_len_132 or not sig_hex_ok) and fault != "allow-bad-sig":
        return "reject_sig"
    return "lowercase_recovered" if fault != "preserve-case" else "mixed_case"


matrix(EIP191, "m150_be_eip191_normalize_and_recover", (
    "def recover_signer(",
), observable_rows(
    computed_rows(bool_items(6), _be_eip191_normalize_and_recover),
    _be_eip191_normalize_and_recover,
    ("skip-vm", "allow-bad-addr", "allow-bad-sig", "preserve-case"),
), _be_eip191_normalize_and_recover, ("skip-vm", "allow-bad-addr", "allow-bad-sig", "preserve-case"))


def _be_act_parse_iso_and_ctrl(state, fault):
    is_str, non_empty, len_le64, has_low_ctrl, has_surrogate, has_visually_blank, is_naive = state
    if (not is_str or not non_empty or not len_le64) and fault != "allow-bad-ts":
        return "reject_ts"
    if (has_low_ctrl or has_surrogate) and fault != "allow-ctrl-ts":
        return "reject_ts"
    if has_visually_blank and fault != "allow-blank-text":
        return "reject_text"
    return "utc_attached" if (is_naive and fault != "keep-naive") else "aware_ts"


matrix(ACT_SCHEMAS, "m150_be_act_parse_iso_and_ctrl", (
    "def parse_iso_datetime(",
), observable_rows(
    computed_rows(bool_items(7), _be_act_parse_iso_and_ctrl),
    _be_act_parse_iso_and_ctrl,
    ("allow-bad-ts", "allow-ctrl-ts", "allow-blank-text", "keep-naive"),
), _be_act_parse_iso_and_ctrl, ("allow-bad-ts", "allow-ctrl-ts", "allow-blank-text", "keep-naive"))


def _be_helper_seat_create_and_pair(state, fault):
    via, name_ok, addr_ok, key_ok, platform_ok, extra_field = state
    if extra_field and fault != "allow-extra":
        return "reject"
    if not name_ok and fault != "allow-blank-name":
        return "reject"
    if via == "pair":
        return "accept" if (platform_ok or fault == "allow-platform") else "reject"
    if (not addr_ok or not key_ok) and fault != "skip-seat-id-checks":
        return "reject"
    return "accept"


matrix(HELPER_SCHEMAS, "m150_be_helper_seat_create_and_pair", (
    "class PairRequest(",
), observable_rows(
    computed_rows(
        (
            (f"{v}-n{int(n)}-a{int(a)}-k{int(k)}-p{int(p)}-x{int(x)}", (v, n, a, k, p, x))
            for v in ("ticket", "local", "pair")
            for n, a, k, p, x in product((False, True), repeat=5)
        ),
        _be_helper_seat_create_and_pair,
    ),
    _be_helper_seat_create_and_pair,
    ("allow-extra", "allow-blank-name", "allow-platform", "skip-seat-id-checks"),
), _be_helper_seat_create_and_pair, ("allow-extra", "allow-blank-name", "allow-platform", "skip-seat-id-checks"))


def _be_sse_sweep_and_dialect(state, fault):
    limit_is_int, limit_in_range, dialect, in_tx, has_expired = state
    if (not limit_is_int or not limit_in_range) and fault != "allow-bad-sweep-limit":
        return "value_error"
    if in_tx and fault != "allow-nested-tx":
        return "unavailable"
    if dialect not in ("postgresql", "sqlite") and fault != "allow-unknown-dialect":
        return "unavailable"
    if dialect == "postgresql":
        return "pg_advisory_sweep" if (has_expired or fault != "skip-empty-sweep") else "pg_advisory_noop"
    return "sqlite_immediate_sweep" if (has_expired or fault != "skip-empty-sweep") else "sqlite_immediate_noop"


matrix(SSE_QUOTA, "m150_be_sse_sweep_and_dialect", (
    "async def sweep(",
), observable_rows(
    computed_rows(
        (
            (f"i{int(i)}-r{int(r)}-{d}-t{int(t)}-e{int(e)}", (i, r, d, t, e))
            for i, r, t, e in product((False, True), repeat=4)
            for d in ("postgresql", "sqlite", "mysql")
        ),
        _be_sse_sweep_and_dialect,
    ),
    _be_sse_sweep_and_dialect,
    ("allow-bad-sweep-limit", "allow-nested-tx", "allow-unknown-dialect", "skip-empty-sweep"),
), _be_sse_sweep_and_dialect, (
    "allow-bad-sweep-limit", "allow-nested-tx", "allow-unknown-dialect", "skip-empty-sweep",
))


def run_checks(*, mutate: bool = False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
