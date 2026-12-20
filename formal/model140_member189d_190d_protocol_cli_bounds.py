"""Bounded Wave 189D & Wave 190D xmtp-member protocol, CLI, configWrite, helper, and inbox contracts (model140).

Anchors only already-merged production files from Wave 189D (d1c2d86) and Wave 190D (f4866ea)
on origin/main, zero overlap with all open PRs (#585/#588/#591/#593):

Wave 189D (14 files):
- workers/xmtp-member/src/envelope.ts
- workers/xmtp-member/src/handleEnvelope.ts
- workers/xmtp-member/src/coordinator.ts
- workers/xmtp-member/src/executor.ts
- workers/xmtp-member/src/grant.ts
- workers/xmtp-member/src/groupMembers.ts
- workers/xmtp-member/src/groupPlan.ts
- workers/xmtp-member/src/groupUpdates.ts
- workers/xmtp-member/src/boundedJsonl.ts
- workers/xmtp-member/src/identityCache.ts
- workers/xmtp-member/src/composeReply.ts
- workers/xmtp-member/src/diagnostics.ts
- workers/xmtp-member/src/engines/cliEngines.ts
- workers/xmtp-member/src/engines/httpEngines.ts

Wave 190D (11 files):
- workers/xmtp-member/src/accounts.ts
- workers/xmtp-member/src/bot-bridge.ts
- workers/xmtp-member/src/cli.ts
- workers/xmtp-member/src/cliCommands.ts
- workers/xmtp-member/src/cliJoin.ts
- workers/xmtp-member/src/configWrite/install.ts
- workers/xmtp-member/src/configWrite/mcpTargets.ts
- workers/xmtp-member/src/configWrite/snippets.ts
- workers/xmtp-member/src/connectors/googleCredential.ts
- workers/xmtp-member/src/helper/probeChildEnv.ts
- workers/xmtp-member/src/inbox.ts

All family IDs use the unique prefix ``m140_`` to avoid collisions.
"""

from collections import defaultdict
from itertools import product

from model126_backend178b_delivery_routine_share_bounds import register_matrix

MODEL = "wave203a-member189d-190d-protocol-cli-bounds"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []

ENVELOPE_TS = "workers/xmtp-member/src/envelope.ts"
HANDLE_ENVELOPE_TS = "workers/xmtp-member/src/handleEnvelope.ts"
COORDINATOR_TS = "workers/xmtp-member/src/coordinator.ts"
EXECUTOR_TS = "workers/xmtp-member/src/executor.ts"
GRANT_TS = "workers/xmtp-member/src/grant.ts"
GROUP_MEMBERS_TS = "workers/xmtp-member/src/groupMembers.ts"
GROUP_PLAN_TS = "workers/xmtp-member/src/groupPlan.ts"
GROUP_UPDATES_TS = "workers/xmtp-member/src/groupUpdates.ts"
BOUNDED_JSONL_TS = "workers/xmtp-member/src/boundedJsonl.ts"
IDENTITY_CACHE_TS = "workers/xmtp-member/src/identityCache.ts"
COMPOSE_REPLY_TS = "workers/xmtp-member/src/composeReply.ts"
DIAGNOSTICS_TS = "workers/xmtp-member/src/diagnostics.ts"
CLI_ENGINES_TS = "workers/xmtp-member/src/engines/cliEngines.ts"
HTTP_ENGINES_TS = "workers/xmtp-member/src/engines/httpEngines.ts"

ACCOUNTS_TS = "workers/xmtp-member/src/accounts.ts"
BOT_BRIDGE_TS = "workers/xmtp-member/src/bot-bridge.ts"
CLI_TS = "workers/xmtp-member/src/cli.ts"
CLI_COMMANDS_TS = "workers/xmtp-member/src/cliCommands.ts"
CLI_JOIN_TS = "workers/xmtp-member/src/cliJoin.ts"
CONFIG_INSTALL_TS = "workers/xmtp-member/src/configWrite/install.ts"
CONFIG_MCP_TARGETS_TS = "workers/xmtp-member/src/configWrite/mcpTargets.ts"
CONFIG_SNIPPETS_TS = "workers/xmtp-member/src/configWrite/snippets.ts"
GOOGLE_CRED_TS = "workers/xmtp-member/src/connectors/googleCredential.ts"
PROBE_CHILD_ENV_TS = "workers/xmtp-member/src/helper/probeChildEnv.ts"
INBOX_TS = "workers/xmtp-member/src/inbox.ts"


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
# 1. workers/xmtp-member/src/envelope.ts
# ==============================================================================

def _env_decode_top_model(state, fault):
    is_obj, is_array, has_magic, has_req_id, to_ok = state
    if (not is_obj or is_array) and fault != "skip-object-check":
        return "null"
    if has_magic and fault != "skip-magic-key":
        return "null"
    if (not has_req_id or not to_ok) and fault != "skip-header-check":
        return "null"
    return "dispatch_kind"


ENV_DT_FAULTS = ("skip-object-check", "skip-magic-key", "skip-header-check")
ENV_DT_ITEMS = [
    (f"o{int(o)}-a{int(a)}-m{int(m)}-r{int(r)}-t{int(t)}", (o, a, m, r, t))
    for o, a, m, r, t in product((False, True), repeat=5)
]

matrix(ENVELOPE_TS, "m140_env_decode_top_guard", (
    "if (!raw || typeof raw !== \"object\" || Array.isArray(raw)) return null;",
    "if (hasMagicOwnKey(raw)) return null;",
    "if (!isShortString(raw.request_id, 64) || !toOk) return null;",
), observable_rows(computed_rows(ENV_DT_ITEMS, _env_decode_top_model), _env_decode_top_model, ENV_DT_FAULTS),
    _env_decode_top_model, ENV_DT_FAULTS, gap=500)


def _env_proto_key_model(state, fault):
    is_obj, over_depth, seen_cycle, is_array, has_magic_key = state
    if not is_obj:
        return False
    if over_depth and fault != "skip-depth-cap":
        return False
    if seen_cycle and fault != "allow-cycle":
        return True
    if is_array:
        return has_magic_key and fault != "skip-array-recurse"
    return has_magic_key and fault != "skip-key-check"


ENV_PK_FAULTS = ("skip-depth-cap", "allow-cycle", "skip-array-recurse", "skip-key-check")
ENV_PK_ITEMS = [
    (f"o{int(o)}-d{int(d)}-c{int(c)}-a{int(a)}-m{int(m)}", (o, d, c, a, m))
    for o, d, c, a, m in product((False, True), repeat=5)
]

matrix(ENVELOPE_TS, "m140_env_proto_pollution_guard", (
    'const PROTO_POLLUTION_KEYS = new Set(["__proto__", "constructor", "prototype"]);',
    "if (!value || typeof value !== \"object\" || depth > 8) return false;",
    "if (seen.has(value)) return true;",
    "if (PROTO_POLLUTION_KEYS.has(key)) return true;",
), observable_rows(computed_rows(ENV_PK_ITEMS, _env_proto_key_model), _env_proto_key_model, ENV_PK_FAULTS),
    _env_proto_key_model, ENV_PK_FAULTS, gap=900)


def _env_build_action_model(state, fault):
    to_valid, self_is_str, is_self, action_valid, params_ok, has_proto = state
    if not to_valid and fault != "skip-addr":
        return "bad_address"
    if (not self_is_str or is_self) and fault != "skip-self":
        return "self_request"
    if not action_valid and fault != "skip-action":
        return "bad_action"
    if (not params_ok or has_proto) and fault != "skip-proto":
        return "bad_params"
    return "ok"


ENV_BA_FAULTS = ("skip-addr", "skip-self", "skip-action", "skip-proto")
ENV_BA_ITEMS = [
    (f"t{int(t)}-ss{int(ss)}-sf{int(sf)}-a{int(a)}-p{int(p)}-pr{int(pr)}", (t, ss, sf, a, p, pr))
    for t, ss, sf, a, p, pr in product((False, True), repeat=6)
    if (t + ss + a + p >= 3) and not (sf and not ss)
]

matrix(ENVELOPE_TS, "m140_env_build_action_guard", (
    'if (!isAddress(to)) return { ok: false, reason: "bad_address" };',
    'if (typeof selfAddress !== "string") return { ok: false, reason: "self_request" };',
    'if (to === selfAddress.toLowerCase()) return { ok: false, reason: "self_request" };',
    'if (!wireParams || hasProtoPollutionKey(wireParams)) return { ok: false, reason: "bad_params" };',
), observable_rows(computed_rows(ENV_BA_ITEMS, _env_build_action_model), _env_build_action_model, ENV_BA_FAULTS),
    _env_build_action_model, ENV_BA_FAULTS, gap=700)


def _env_own_dates_model(state, fault):
    is_array, has_from, has_to, valid_range = state
    if (is_array or not has_from or not has_to) and fault != "skip-own-dates":
        return False
    return valid_range or fault == "skip-range-check"


ENV_OD_FAULTS = ("skip-own-dates", "skip-range-check")
ENV_OD_ITEMS = [
    (f"a{int(a)}-f{int(f)}-t{int(t)}-r{int(r)}", (a, f, t, r))
    for a, f, t, r in product((False, True), repeat=4)
]

matrix(ENVELOPE_TS, "m140_env_date_range_own_dates", (
    "if (!isOwnDates(value)) return false;",
    "const from = parseStrictUtcDate(value.date_from);",
    "const to = parseStrictUtcDate(value.date_to);",
    "return from !== null && to !== null && from <= to;",
), observable_rows(computed_rows(ENV_OD_ITEMS, _env_own_dates_model), _env_own_dates_model, ENV_OD_FAULTS),
    _env_own_dates_model, ENV_OD_FAULTS, gap=400)


def _env_decode_verdict_action_model(state, fault):
    kind, accepted, challenge_empty, challenge_ws, scope_ok, has_proto = state
    if kind == "verdict":
        if accepted:
            return "accept" if (challenge_empty or fault == "allow-accepted-challenge") else "null"
        return "null" if (challenge_ws and fault != "allow-ws-challenge") else "accept"
    if not scope_ok and fault != "allow-blank-scope":
        return "null"
    if has_proto and fault != "allow-params-proto":
        return "null"
    return "accept"


ENV_VA_FAULTS = ("allow-accepted-challenge", "allow-ws-challenge", "allow-blank-scope", "allow-params-proto")
ENV_VA_ITEMS = [
    (f"{k}-acc{int(a)}-ce{int(ce)}-cw{int(cw)}-sc{int(sc)}-pr{int(pr)}", (k, a, ce, cw, sc, pr))
    for k in ("verdict", "action_request")
    for a, ce, cw, sc, pr in product((False, True), repeat=5)
    if (k == "verdict" and sc and not pr) or (k == "action_request" and not a and not ce and not cw)
]

matrix(ENVELOPE_TS, "m140_env_verdict_action_decode_guard", (
    'if (raw.challenge.trim().length === 0) return null;',
    'if (!normalizeScope(raw.action)) return null;',
    'if (hasProtoPollutionKey(raw.params)) return null;',
), observable_rows(computed_rows(ENV_VA_ITEMS, _env_decode_verdict_action_model), _env_decode_verdict_action_model, ENV_VA_FAULTS),
    _env_decode_verdict_action_model, ENV_VA_FAULTS, gap=1400)


# ==============================================================================
# 2. workers/xmtp-member/src/handleEnvelope.ts
# ==============================================================================

def _he_broadcast_target_model(state, fault):
    to_kind, env_kind = state
    if to_kind == "star" and env_kind not in ("member_revoked", "pointer_beacon") and fault != "allow-star-non-broadcast":
        return "ignored"
    if to_kind == "other" and fault != "allow-other-target":
        return "ignored"
    return "handle"


HE_BT_FAULTS = ("allow-star-non-broadcast", "allow-other-target")
HE_BT_ITEMS = [
    (f"to_{t}-k_{k}", (t, k))
    for t in ("self", "star", "other")
    for k in ("request", "action_request", "result", "verdict", "member_revoked", "pointer_beacon")
]

matrix(HANDLE_ENVELOPE_TS, "m140_he_wildcard_broadcast_guard", (
    'if (env.to === "*" && env.kind !== "member_revoked" && env.kind !== "pointer_beacon") return "ignored";',
    'if (env.to !== self && env.to !== "*") return "ignored";',
), observable_rows(computed_rows(HE_BT_ITEMS, _he_broadcast_target_model), _he_broadcast_target_model, HE_BT_FAULTS),
    _he_broadcast_target_model, HE_BT_FAULTS, gap=400)


def _he_inherited_account_model(state, fault):
    param_ok, account_defined, has_own_account = state
    if not param_ok and fault != "skip-param-check":
        return "denied_invalid_params"
    if account_defined and not has_own_account and fault != "allow-inherited-account":
        return "denied_inherited_account"
    return "enqueue"


HE_IA_FAULTS = ("skip-param-check", "allow-inherited-account")
HE_IA_ITEMS = [
    (f"p{int(p)}-d{int(d)}-o{int(o)}", (p, d, o))
    for p, d, o in product((False, True), repeat=3)
]

matrix(HANDLE_ENVELOPE_TS, "m140_he_inherited_account_guard", (
    "function hasInheritedAccount(params: Record<string, unknown>): boolean {",
    'return params.account !== undefined && !Object.hasOwn(params, "account");',
    "if (hasInheritedAccount(env.params)) return denyInheritedAccount(deps, input.conversationId, env.request_id, sender);",
), observable_rows(computed_rows(HE_IA_ITEMS, _he_inherited_account_model), _he_inherited_account_model, HE_IA_FAULTS),
    _he_inherited_account_model, HE_IA_FAULTS, gap=14000)


def _he_inflight_result_model(state, fault):
    has_record, sender_ok, status_ok, round_ok, already_claimed, parsed_ok, next_step_kind = state
    if (not has_record or not sender_ok or not status_ok or not round_ok) and fault != "skip-record-guard":
        return "ignored"
    if already_claimed and fault != "allow-dup-inflight":
        return "duplicate"
    if not parsed_ok and fault != "allow-unparsed-next":
        return "escalate"
    return next_step_kind


HE_IR_FAULTS = ("skip-record-guard", "allow-dup-inflight", "allow-unparsed-next")
HE_IR_ITEMS = [
    (f"r{int(r)}-s{int(s)}-st{int(st)}-rn{int(rn)}-c{int(c)}-p{int(p)}-{ns}", (r, s, st, rn, c, p, ns))
    for r, s, st, rn in product((False, True), repeat=4)
    for c in (False, True)
    for p in (False, True)
    for ns in ("done", "retry", "escalate")
    if (r + s + st + rn >= 3) and (not c or (r and s and st and rn and p and ns == "done")) and (ns == "done" or (r and s and st and rn and not c))
]

matrix(HANDLE_ENVELOPE_TS, "m140_he_inflight_result_claim", (
    "const releaseClaim = claimInFlightResult(deps.taskStore, env.request_id, env.round);",
    'if (!releaseClaim) return "duplicate";',
    "const parsedOk = outcome !== null;",
    "const step = parsedOk",
), observable_rows(computed_rows(HE_IR_ITEMS, _he_inflight_result_model), _he_inflight_result_model, HE_IR_FAULTS),
    _he_inflight_result_model, HE_IR_FAULTS, gap=2000)


# ==============================================================================
# 3. workers/xmtp-member/src/coordinator.ts
# ==============================================================================

def _coord_parse_verdict_model(state, fault):
    is_str, within_len, bad_fence, is_obj, exact_keys, has_own, accepted, challenge_ok = state
    if (not is_str or not within_len) and fault != "skip-len-check":
        return "null"
    if bad_fence and fault != "allow-bad-fence":
        return "null"
    if not is_obj or not exact_keys:
        return "null"
    if not has_own and fault != "skip-has-own":
        return "null"
    if accepted:
        return "accept" if challenge_ok else "null"
    return "reject" if challenge_ok else "null"


COORD_PV_FAULTS = ("skip-len-check", "allow-bad-fence", "skip-has-own")
COORD_PV_ITEMS = [
    (f"s{int(s)}-l{int(l)}-f{int(f)}-o{int(o)}-k{int(k)}-ow{int(ow)}-a{int(a)}-c{int(c)}", (s, l, f, o, k, ow, a, c))
    for s, l, f, o, k, ow, a, c in product((False, True), repeat=8)
    if o and k and (s + l + ow >= 2) and c and not a
]

matrix(COORDINATOR_TS, "m140_coord_parse_verdict_guard", (
    "if (typeof modelText !== \"string\" || modelText.length > MAX_VERDICT_MODEL_CHARS) return null;",
    "if (isBadFence(jsonStr)) return null;",
    'if (!Object.hasOwn(parsed, "accepted") || !Object.hasOwn(parsed, "challenge")) return null;',
), observable_rows(computed_rows(COORD_PV_ITEMS, _coord_parse_verdict_model), _coord_parse_verdict_model, COORD_PV_FAULTS),
    _coord_parse_verdict_model, COORD_PV_FAULTS, gap=900)


def _coord_next_step_model(state, fault):
    accepted, round_valid, round_val, cap_val = state
    if accepted and fault != "ignore-accepted":
        return "done"
    if (not round_valid or round_val < 1) and fault != "allow-bad-round":
        return "escalate"
    if round_val < cap_val and fault != "force-escalate":
        return "retry"
    return "escalate"


COORD_NS_FAULTS = ("ignore-accepted", "allow-bad-round", "force-escalate")
COORD_NS_ITEMS = [
    (f"acc{int(a)}-rv{int(rv)}-r{r}-c{c}", (a, rv, r, c))
    for a, rv in product((False, True), repeat=2)
    for r in (0, 1, 2, 3)
    for c in (1, 3)
    if rv or r == 0
]

matrix(COORDINATOR_TS, "m140_coord_next_step_round_guard", (
    "if (!Number.isInteger(task.round) || task.round < 1) {",
    'return "escalate";',
    "if (task.round < cap) {",
    'return "retry";',
), observable_rows(computed_rows(COORD_NS_ITEMS, _coord_next_step_model), _coord_next_step_model, COORD_NS_FAULTS),
    _coord_next_step_model, COORD_NS_FAULTS, gap=300)


# ==============================================================================
# 4. workers/xmtp-member/src/executor.ts
# ==============================================================================

def _exec_own_se_model(state, fault):
    own_summary, own_evidence, raw_is_str, to_valid = state
    if not to_valid and fault != "skip-recipient-check":
        return "throw_invalid_recipient"
    summary_src = "parsed" if (own_summary or fault == "allow-proto-summary") else ("raw" if raw_is_str else "empty")
    evidence_src = "parsed" if (own_evidence or fault == "allow-proto-evidence") else "empty"
    return f"{summary_src}:{evidence_src}"


EXEC_OS_FAULTS = ("skip-recipient-check", "allow-proto-summary", "allow-proto-evidence")
EXEC_OS_ITEMS = [
    (f"os{int(os_)}-oe{int(oe)}-rs{int(rs)}-tv{int(tv)}", (os_, oe, rs, tv))
    for os_, oe, rs, tv in product((False, True), repeat=4)
]

matrix(EXECUTOR_TS, "m140_exec_own_summary_evidence", (
    "({ s: summary, e: evidence } = ownSE(parsed, modelText, summary, evidence));",
    'if (!/^0x[0-9a-f]{40}$/.test(toAddress.toLowerCase())) throw new Error("invalid_result_recipient");',
    "function ownSE(p: Record<string, unknown>, raw: string, s: string, e: string[]) {",
), observable_rows(computed_rows(EXEC_OS_ITEMS, _exec_own_se_model), _exec_own_se_model, EXEC_OS_FAULTS),
    _exec_own_se_model, EXEC_OS_FAULTS, gap=1400)


# ==============================================================================
# 5. workers/xmtp-member/src/grant.ts
# ==============================================================================

def _grant_expiry_model(state, fault):
    is_date, is_finite = state
    if not is_date and fault != "skip-date-instance":
        return "throw_invalid_clock"
    if not is_finite and fault != "skip-finite-check":
        return "throw_invalid_clock"
    return "iso_expiry"


GRANT_EX_FAULTS = ("skip-date-instance", "skip-finite-check")
GRANT_EX_ITEMS = [
    (f"d{int(d)}-f{int(f)}", (d, f))
    for d, f in product((False, True), repeat=2)
]

matrix(GRANT_TS, "m140_grant_expiry_clock_guard", (
    'if (!(now instanceof Date)) throw new Error("invalid_grant_clock");',
    'if (!Number.isFinite(start)) throw new Error("invalid_grant_clock");',
), observable_rows(computed_rows(GRANT_EX_ITEMS, _grant_expiry_model), _grant_expiry_model, GRANT_EX_FAULTS),
    _grant_expiry_model, GRANT_EX_FAULTS, gap=250)


def _grant_empty_range_model(state, fault):
    is_obj, is_array, keys_eq_2, own_from, own_to, both_empty = state
    if (not is_obj or is_array) and fault != "allow-non-plain":
        return False
    if (not keys_eq_2 or not own_from or not own_to) and fault != "skip-own-range-keys":
        return False
    return both_empty or fault == "allow-non-empty"


GRANT_ER_FAULTS = ("allow-non-plain", "skip-own-range-keys", "allow-non-empty")
GRANT_ER_ITEMS = [
    (f"o{int(o)}-a{int(a)}-k{int(k)}-f{int(f)}-t{int(t)}-e{int(e)}", (o, a, k, f, t, e))
    for o, a, k, f, t, e in product((False, True), repeat=6)
    if (o or (not a and not k and not f and not t and e)) and (k + f + t >= 2 or not o)
]

matrix(GRANT_TS, "m140_grant_empty_range_guard", (
    "if (!value || typeof value !== \"object\" || Array.isArray(value)) return false;",
    'if (Object.keys(value).length !== 2 || !Object.hasOwn(value, "date_from") || !Object.hasOwn(value, "date_to")) return false;',
), observable_rows(computed_rows(GRANT_ER_ITEMS, _grant_empty_range_model), _grant_empty_range_model, GRANT_ER_FAULTS),
    _grant_empty_range_model, GRANT_ER_FAULTS, gap=300)


def _grant_result_sig_model(state, fault):
    owner_addr, status_ok, sig_is_str, sig_hex_len_ok = state
    if not owner_addr and fault != "skip-owner":
        return False
    if not status_ok and fault != "skip-status":
        return False
    if (not sig_is_str or not sig_hex_len_ok) and fault != "skip-sig-format":
        return False
    return True


GRANT_RS_FAULTS = ("skip-owner", "skip-status", "skip-sig-format")
GRANT_RS_ITEMS = [
    (f"o{int(o)}-st{int(st)}-ss{int(ss)}-sh{int(sh)}", (o, st, ss, sh))
    for o, st, ss, sh in product((False, True), repeat=4)
]

matrix(GRANT_TS, "m140_grant_result_sig_input_guard", (
    "function validResultSigInput(input: { owner: string; status: string; signature?: string }): boolean {",
    '(input.status === "executed" || input.status === "failed" || input.status === "uncertain") &&',
    "/^0x[0-9a-fA-F]{130,}$/.test(input.signature);",
), observable_rows(computed_rows(GRANT_RS_ITEMS, _grant_result_sig_model), _grant_result_sig_model, GRANT_RS_FAULTS),
    _grant_result_sig_model, GRANT_RS_FAULTS, gap=400)


def _grant_verify_model(state, fault):
    owner_str, aud_str, now_date, hash_ok, sig_nonempty = state
    if not owner_str and fault != "skip-owner-str":
        return "wrong_owner"
    if not aud_str and fault != "skip-aud-str":
        return "wrong_audience"
    if not now_date and fault != "skip-now-date":
        return "expired"
    if not hash_ok and fault != "skip-hash-catch":
        return "payload_mismatch"
    if not sig_nonempty and fault != "skip-sig-nonempty":
        return "bad_signature"
    return "verify_sig"


GRANT_VF_FAULTS = ("skip-owner-str", "skip-aud-str", "skip-now-date", "skip-hash-catch", "skip-sig-nonempty")
GRANT_VF_ITEMS = [
    (f"o{int(o)}-a{int(a)}-n{int(n)}-h{int(h)}-s{int(s)}", (o, a, n, h, s))
    for o, a, n, h, s in product((False, True), repeat=5)
]

matrix(GRANT_TS, "m140_grant_verify_boundary_guards", (
    'if (typeof input.expectedOwner !== "string") return { ok: false, reason: "wrong_owner" };',
    'if (typeof input.expectedAudience !== "string") return { ok: false, reason: "wrong_audience" };',
    'if (!(input.now instanceof Date)) return { ok: false, reason: "expired" };',
    'if (typeof input.signature !== "string" || input.signature.length === 0) {',
), observable_rows(computed_rows(GRANT_VF_ITEMS, _grant_verify_model), _grant_verify_model, GRANT_VF_FAULTS),
    _grant_verify_model, GRANT_VF_FAULTS, gap=1000)


# ==============================================================================
# 6. workers/xmtp-member/src/groupMembers.ts
# ==============================================================================

def _gm_missing_model(state, fault):
    present_arr, wanted_arr, all_valid = state
    if (not present_arr or not wanted_arr) and fault != "skip-array-guard":
        return "throw_invalid_peer"
    if not all_valid and fault != "skip-peer-valid":
        return "throw_invalid_peer"
    return "diff_ok"


GM_MS_FAULTS = ("skip-array-guard", "skip-peer-valid")
GM_MS_ITEMS = [
    (f"p{int(p)}-w{int(w)}-v{int(v)}", (p, w, v))
    for p, w, v in product((False, True), repeat=3)
]

matrix(GROUP_MEMBERS_TS, "m140_gm_missing_members_guard", (
    'if (!Array.isArray(present) || !Array.isArray(wanted)) throw new Error("invalid_xmtp_peer_address");',
    "for (const peer of [...present, ...wanted]) normalizePeerAddress(peer);",
), observable_rows(computed_rows(GM_MS_ITEMS, _gm_missing_model), _gm_missing_model, GM_MS_FAULTS),
    _gm_missing_model, GM_MS_FAULTS, gap=250)


# ==============================================================================
# 7. workers/xmtp-member/src/groupPlan.ts
# ==============================================================================

def _gp_resolve_types_model(state, fault):
    env_type_ok, hub_type_ok, env_nonempty, env_valid = state
    if not env_type_ok and fault != "skip-env-type":
        return "throw_invalid_group_id"
    if not hub_type_ok and fault != "skip-hub-type":
        return "throw_invalid_group_id"
    if env_nonempty:
        return "use_env" if (env_valid or fault == "skip-env-format") else "throw_invalid_group_id"
    return "fallback_hub"


GP_RT_FAULTS = ("skip-env-type", "skip-hub-type", "skip-env-format")
GP_RT_ITEMS = [
    (f"et{int(et)}-ht{int(ht)}-en{int(en)}-ev{int(ev)}", (et, ht, en, ev))
    for et, ht, en, ev in product((False, True), repeat=4)
]

matrix(GROUP_PLAN_TS, "m140_gp_resolve_group_plan_types", (
    'if (input.envGroupId !== undefined && typeof input.envGroupId !== "string") throw new Error("invalid_xmtp_group_id");',
    'if (input.hubGroupId !== undefined && input.hubGroupId !== null && typeof input.hubGroupId !== "string") throw new Error("invalid_xmtp_group_id");',
    'if (envId) return { action: "use", groupId: envId, source: "env" };',
), observable_rows(computed_rows(GP_RT_ITEMS, _gp_resolve_types_model), _gp_resolve_types_model, GP_RT_FAULTS),
    _gp_resolve_types_model, GP_RT_FAULTS, gap=400)


def _gp_seat_peers_model(state, fault):
    url_ok, token_ok, own_dense, own_fields = state
    if not url_ok and fault != "skip-url-type":
        return "null"
    if not token_ok and fault != "skip-token-ctrl":
        return "null"
    if (not own_dense or not own_fields) and fault != "skip-own-peer-fields":
        return "null"
    return "peers_ok"


GP_SP_FAULTS = ("skip-url-type", "skip-token-ctrl", "skip-own-peer-fields")
GP_SP_ITEMS = [
    (f"u{int(u)}-t{int(t)}-d{int(d)}-f{int(f)}", (u, t, d, f))
    for u, t, d, f in product((False, True), repeat=4)
]

matrix(GROUP_PLAN_TS, "m140_gp_fetch_seat_peers_guards", (
    "function validSeatPeerOwnFields(data: unknown[]): boolean {",
    'if (typeof input.hubToken !== "string" || /[\\r\\n\\0]/.test(input.hubToken)) return null;',
    "if (!validSeatPeerOwnFields(data)) return null;",
), observable_rows(computed_rows(GP_SP_ITEMS, _gp_seat_peers_model), _gp_seat_peers_model, GP_SP_FAULTS),
    _gp_seat_peers_model, GP_SP_FAULTS, gap=1800)


def _gp_fetch_group_id_model(state, fault):
    url_ok, token_ok, own_room, id_is_null, id_valid = state
    if not url_ok and fault != "skip-origin":
        return "throw_origin"
    if not token_ok and fault != "skip-token":
        return "throw_token"
    if not own_room and fault != "skip-own-room":
        return "throw_room_response"
    if id_is_null:
        return "null"
    return "group_id" if (id_valid or fault == "skip-id-valid") else "throw_group_id"


GP_FG_FAULTS = ("skip-origin", "skip-token", "skip-own-room", "skip-id-valid")
GP_FG_ITEMS = [
    (f"u{int(u)}-t{int(t)}-r{int(r)}-n{int(n)}-v{int(v)}", (u, t, r, n, v))
    for u, t, r, n, v in product((False, True), repeat=5)
    if (u + t + r >= 2)
]

matrix(GROUP_PLAN_TS, "m140_gp_fetch_hub_group_id_guards", (
    'if (typeof input.hubBaseUrl !== "string" || !isHttpOrigin(input.hubBaseUrl)) throw new Error("invalid_hub_origin");',
    'if (typeof input.hubToken !== "string" || /[\\r\\n\\0]/.test(input.hubToken)) throw new Error("invalid_hub_token");',
    'const room = ownHubRoom(data, data?.room) ? data?.room : null;',
    'return Boolean(d && typeof d === "object" && Object.hasOwn(d, "room") && r && typeof r === "object" && Object.hasOwn(r, "xmtp_group_id"));',
), observable_rows(computed_rows(GP_FG_ITEMS, _gp_fetch_group_id_model), _gp_fetch_group_id_model, GP_FG_FAULTS),
    _gp_fetch_group_id_model, GP_FG_FAULTS, gap=2500)


# ==============================================================================
# 8. workers/xmtp-member/src/groupUpdates.ts
# ==============================================================================

def _gu_membership_model(state, fault):
    self_id_ok, has_ctx, is_active, not_array, has_own_list = state
    if not self_id_ok and fault != "skip-self-id":
        return "ignore_self_removal"
    if not has_ctx and fault != "skip-ctx-guard":
        return "noop"
    if not is_active:
        return "noop"
    if not not_array and fault != "allow-array":
        return "noop"
    if not has_own_list and fault != "allow-inherited-list":
        return "noop"
    return "invalidate"


GU_MB_FAULTS = ("skip-self-id", "skip-ctx-guard", "allow-array", "allow-inherited-list")
GU_MB_ITEMS = [
    (f"s{int(s)}-c{int(c)}-a{int(a)}-na{int(na)}-ol{int(ol)}", (s, c, a, na, ol))
    for s, c, a, na, ol in product((False, True), repeat=5)
    if (a or (not s)) and (na or (c and a))
]

matrix(GROUP_UPDATES_TS, "m140_gu_membership_update_guards", (
    'if (typeof selfInboxId !== "string" || selfInboxId.trim().length === 0) return false;',
    'if (!ownList(content, "leftInboxes") && !ownList(content, "addedInboxes") && !ownList(content, "removedInboxes")) return false;',
    "if (!ctx?.conversation || !ctx?.message) return;",
    "function ownList(c: object, k: string): boolean { const v = Object.hasOwn(c, k) ? Reflect.get(c, k) : null; return Array.isArray(v) && v.length > 0; }",
), observable_rows(computed_rows(GU_MB_ITEMS, _gu_membership_model), _gu_membership_model, GU_MB_FAULTS),
    _gu_membership_model, GU_MB_FAULTS, gap=2500)


# ==============================================================================
# 9. workers/xmtp-member/src/boundedJsonl.ts
# ==============================================================================

def _bj_append_model(state, fault):
    path_ok, max_bytes_ok, is_plain_obj, json_ok = state
    if not path_ok and fault != "skip-path-guard":
        return "throw_path"
    if not max_bytes_ok and fault != "skip-max-bytes":
        return "throw_max_bytes"
    if not is_plain_obj and fault != "skip-obj-guard":
        return "throw_value"
    if not json_ok and fault != "skip-json-catch":
        return "throw_value"
    return "append"


BJ_AP_FAULTS = ("skip-path-guard", "skip-max-bytes", "skip-obj-guard", "skip-json-catch")
BJ_AP_ITEMS = [
    (f"p{int(p)}-b{int(b)}-o{int(o)}-j{int(j)}", (p, b, o, j))
    for p, b, o, j in product((False, True), repeat=4)
]

matrix(BOUNDED_JSONL_TS, "m140_bj_append_jsonl_guards", (
    'if (typeof filePath !== "string" || filePath.trim().length === 0 || filePath.includes("\\0")) {',
    'if (maxBytes > DEFAULT_STATE_FILE_MAX_BYTES) throw new Error("invalid_bounded_jsonl_max_bytes");',
    'if (!value || typeof value !== "object" || Array.isArray(value)) throw new Error("invalid_bounded_jsonl_value");',
    'if (typeof serialized !== "string") throw new Error("invalid_bounded_jsonl_value");',
), observable_rows(computed_rows(BJ_AP_ITEMS, _bj_append_model), _bj_append_model, BJ_AP_FAULTS),
    _bj_append_model, BJ_AP_FAULTS, gap=900)


# ==============================================================================
# 10. workers/xmtp-member/src/identityCache.ts
# ==============================================================================

def _ic_resolve_model(state, fault):
    key_trimmed, value_valid, same_window, within_size = state
    if not key_trimmed and fault != "allow-ws-key":
        return "empty"
    if not value_valid and fault != "allow-ctrl-value":
        return "empty"
    if not same_window and fault != "cache-stale-window":
        return "empty"
    if not within_size and fault != "store-oversize":
        return "return_uncached"
    return "cache_and_return"


IC_RS_FAULTS = ("allow-ws-key", "allow-ctrl-value", "cache-stale-window", "store-oversize")
IC_RS_ITEMS = [
    (f"k{int(k)}-v{int(v)}-w{int(w)}-s{int(s)}", (k, v, w, s))
    for k, v, w, s in product((False, True), repeat=4)
]

matrix(IDENTITY_CACHE_TS, "m140_ic_resolve_window_guard", (
    'if (!inboxId.trim()) return "";',
    "if (typeof value !== \"string\" || hasIdentityControlText(value)) return \"\";",
    'if (window !== this.currentWindow()) return "";',
    "if (keyBytes > IDENTITY_CACHE_MAX_KEY_BYTES || valueBytes > IDENTITY_CACHE_MAX_VALUE_BYTES) return value;",
), observable_rows(computed_rows(IC_RS_ITEMS, _ic_resolve_model), _ic_resolve_model, IC_RS_FAULTS),
    _ic_resolve_model, IC_RS_FAULTS, gap=500)


# ==============================================================================
# 11. workers/xmtp-member/src/composeReply.ts
# ==============================================================================

def _cr_input_model(state, fault):
    is_obj, has_complete = state
    if not is_obj and fault != "skip-input-obj":
        return "null"
    return "run_complete" if has_complete else "null"


CR_IN_FAULTS = ("skip-input-obj",)
CR_IN_ITEMS = [
    (f"o{int(o)}-c{int(c)}", (o, c))
    for o, c in product((False, True), repeat=2)
]

matrix(COMPOSE_REPLY_TS, "m140_cr_compose_reply_input_guard", (
    "export async function composeReply(originalInput: ComposeReplyInput): Promise<string | null> {",
    'if (!originalInput || typeof originalInput !== "object") return null;',
), observable_rows(computed_rows(CR_IN_ITEMS, _cr_input_model), _cr_input_model, CR_IN_FAULTS),
    _cr_input_model, CR_IN_FAULTS, gap=200)


# ==============================================================================
# 12. workers/xmtp-member/src/diagnostics.ts
# ==============================================================================

def _diag_redact_model(state, fault):
    input_is_str, has_db_url, has_json_secret, is_dict_obj = state
    if not input_is_str and fault != "skip-str-guard":
        return "empty"
    if has_db_url and fault != "skip-db-redact":
        return "redacted_db"
    if has_json_secret and fault != "skip-json-redact":
        return "redacted_json"
    if is_dict_obj and fault != "allow-proto-dict":
        return "null_proto_dict"
    return "clean"


DIAG_RD_FAULTS = ("skip-str-guard", "skip-db-redact", "skip-json-redact", "allow-proto-dict")
DIAG_RD_ITEMS = [
    (f"s{int(s)}-d{int(d)}-j{int(j)}-o{int(o)}", (s, d, j, o))
    for s, d, j, o in product((False, True), repeat=4)
]

matrix(DIAGNOSTICS_TS, "m140_diag_redact_guards", (
    'if (typeof input !== "string") return "";',
    "out = redactDbUrls(out);",
    "function emptyDict(): Record<string, unknown> { return Object.create(null); }",
    "const out = emptyDict();",
), observable_rows(computed_rows(DIAG_RD_ITEMS, _diag_redact_model), _diag_redact_model, DIAG_RD_FAULTS),
    _diag_redact_model, DIAG_RD_FAULTS, gap=4200)


# ==============================================================================
# 13. workers/xmtp-member/src/engines/cliEngines.ts
# ==============================================================================

def _cli_validate_model_arg_model(state, fault):
    is_str, starts_dash, has_ctrl = state
    if not is_str and fault != "skip-type":
        return "throw_invalid_arg"
    if starts_dash and fault != "allow-leading-dash":
        return "throw_invalid_arg"
    if has_ctrl and fault != "allow-ctrl":
        return "throw_invalid_arg"
    return "ok"


CLI_VM_FAULTS = ("skip-type", "allow-leading-dash", "allow-ctrl")
CLI_VM_ITEMS = [
    (f"s{int(s)}-d{int(d)}-c{int(c)}", (s, d, c))
    for s, d, c in product((False, True), repeat=3)
]

matrix(CLI_ENGINES_TS, "m140_cli_validate_model_arg", (
    "function validateModelArg(model: string): void {",
    'if (typeof model !== "string" || model.startsWith("-") || hasUnicodeControlText(model)) throw new Error("invalid_cli_argument");',
), observable_rows(computed_rows(CLI_VM_ITEMS, _cli_validate_model_arg_model), _cli_validate_model_arg_model, CLI_VM_FAULTS),
    _cli_validate_model_arg_model, CLI_VM_FAULTS, gap=250)


def _cli_validate_run_model(state, fault):
    argv_ok, cwd_ok, env_ok, max_bytes_ok, kill_timer_set = state
    if (not argv_ok or not cwd_ok) and fault != "skip-argv-cwd":
        return "throw_invalid_arg"
    if not env_ok and fault != "skip-env-guard":
        return "throw_invalid_env"
    if not max_bytes_ok and fault != "skip-max-bytes":
        return "throw_invalid_limit"
    if kill_timer_set and fault != "dup-kill-timer":
        return "reuse_timer"
    return "spawn_ok"


CLI_VR_FAULTS = ("skip-argv-cwd", "skip-env-guard", "skip-max-bytes", "dup-kill-timer")
CLI_VR_ITEMS = [
    (f"a{int(a)}-c{int(c)}-e{int(e)}-m{int(m)}-k{int(k)}", (a, c, e, m, k))
    for a, c, e, m, k in product((False, True), repeat=5)
]

matrix(CLI_ENGINES_TS, "m140_cli_validate_run_guards", (
    "if (killTimer) return;",
    "function validateCliRun(run: CliRun): void {",
    'throw new Error("invalid_cli_argument");',
    'throw new Error("invalid_cli_environment");',
    'if (!Number.isSafeInteger(maxBytes) || maxBytes < 0) throw new Error("invalid_cli_output_limit");',
), observable_rows(computed_rows(CLI_VR_ITEMS, _cli_validate_run_model), _cli_validate_run_model, CLI_VR_FAULTS),
    _cli_validate_run_model, CLI_VR_FAULTS, gap=6500)


# ==============================================================================
# 14. workers/xmtp-member/src/engines/httpEngines.ts
# ==============================================================================

def _http_openai_guards_model(state, fault):
    base_str, key_valid, url_allowed, has_own_content = state
    if not base_str and fault != "skip-base-str":
        return "throw_base"
    if not key_valid and fault != "skip-key-valid":
        return "throw_key"
    if not url_allowed and fault != "skip-url-policy":
        return "throw_base"
    if not has_own_content and fault != "allow-proto-content":
        return "throw_missing_content"
    return "reply_ok"


HTTP_OA_FAULTS = ("skip-base-str", "skip-key-valid", "skip-url-policy", "allow-proto-content")
HTTP_OA_ITEMS = [
    (f"b{int(b)}-k{int(k)}-u{int(u)}-c{int(c)}", (b, k, u, c))
    for b, k, u, c in product((False, True), repeat=4)
]

matrix(HTTP_ENGINES_TS, "m140_http_openai_guards", (
    "function hasOwnOpenAiContent(data: unknown): boolean {",
    "function validOpenAiApiKey(apiKey: unknown): boolean {",
    'if (!validOpenAiApiKey(config.apiKey)) throw new Error("invalid_openai_api_key");',
    "checkOpenAiContent(data, res.status);",
), observable_rows(computed_rows(HTTP_OA_ITEMS, _http_openai_guards_model), _http_openai_guards_model, HTTP_OA_FAULTS),
    _http_openai_guards_model, HTTP_OA_FAULTS, gap=2500)


def _http_webhook_guards_model(state, fault):
    url_str, secret_str, url_allowed, has_own_text = state
    if not url_str and fault != "skip-url-str":
        return "throw_url"
    if not secret_str and fault != "skip-secret-str":
        return "throw_secret"
    if not url_allowed and fault != "skip-url-policy":
        return "throw_url"
    if not has_own_text and fault != "allow-proto-text":
        return "throw_missing_text"
    return "reply_ok"


HTTP_WH_FAULTS = ("skip-url-str", "skip-secret-str", "skip-url-policy", "allow-proto-text")
HTTP_WH_ITEMS = [
    (f"us{int(us)}-ss{int(ss)}-ua{int(ua)}-ht{int(ht)}", (us, ss, ua, ht))
    for us, ss, ua, ht in product((False, True), repeat=4)
]

matrix(HTTP_ENGINES_TS, "m140_http_webhook_guards", (
    "function hasOwnWebhookText(data: unknown): boolean {",
    "function assertWebhookStrings(config: HttpConfig<\"webhook\">): void {",
    'if (typeof config.secret !== "string") throw new Error("invalid_webhook_secret");',
    'if (!hasOwnWebhookText(data) || !data || typeof data.text !== "string") {',
), observable_rows(computed_rows(HTTP_WH_ITEMS, _http_webhook_guards_model), _http_webhook_guards_model, HTTP_WH_FAULTS),
    _http_webhook_guards_model, HTTP_WH_FAULTS, gap=3500)


# ==============================================================================
# 15. workers/xmtp-member/src/accounts.ts
# ==============================================================================

def _acct_id_model(state, fault):
    is_str, is_magic, matches_re = state
    if not is_str:
        return False
    if is_magic and fault != "allow-magic-id":
        return False
    return matches_re or fault == "skip-regex"


ACCT_ID_FAULTS = ("allow-magic-id", "skip-regex")
ACCT_ID_ITEMS = [
    (f"s{int(s)}-m{int(m)}-r{int(r)}", (s, m, r))
    for s, m, r in product((False, True), repeat=3)
    if s
]

matrix(ACCOUNTS_TS, "m140_acct_id_magic_guard", (
    'const MAGIC_ACCOUNT_IDS = new Set([".", "..", "__proto__", "constructor", "prototype"]);',
    "if (typeof value === \"string\" && MAGIC_ACCOUNT_IDS.has(value)) return false;",
    "return typeof value === \"string\" && ACCOUNT_ID_RE.test(value);",
), observable_rows(computed_rows(ACCT_ID_ITEMS, _acct_id_model), _acct_id_model, ACCT_ID_FAULTS),
    _acct_id_model, ACCT_ID_FAULTS, gap=250)


# ==============================================================================
# 16. workers/xmtp-member/src/bot-bridge.ts
# ==============================================================================

def _bb_exec_env_model(state, fault):
    has_wake_key, extra_reintroduces_exact, extra_reintroduces_upper = state
    if not has_wake_key:
        return "keep_extra"
    if (extra_reintroduces_exact or extra_reintroduces_upper) and fault != "allow-wake-key-via-extra":
        return "strip_wake_key"
    return "clean_env"


BB_EE_FAULTS = ("allow-wake-key-via-extra",)
BB_EE_ITEMS = [
    (f"w{int(w)}-e{int(e)}-u{int(u)}", (w, e, u))
    for w, e, u in product((False, True), repeat=3)
]

matrix(BOT_BRIDGE_TS, "m140_bb_bridge_exec_env_strip", (
    "const merged: NodeJS.ProcessEnv = { ...out, ...extra };",
    "const denied = wakeKeyEnv.toUpperCase();",
    "if (key.toUpperCase() === denied) delete merged[key];",
), observable_rows(computed_rows(BB_EE_ITEMS, _bb_exec_env_model), _bb_exec_env_model, BB_EE_FAULTS),
    _bb_exec_env_model, BB_EE_FAULTS, gap=300)


# ==============================================================================
# 17. workers/xmtp-member/src/cli.ts
# ==============================================================================

def _cli_positional_model(state, fault):
    has_own_key, exceeds_max = state
    if not has_own_key and fault != "allow-inherited-max":
        return "allow_no_cap"
    if has_own_key and exceeds_max and fault != "skip-max-check":
        return "throw_unexpected"
    return "ok"


CLI_PS_FAULTS = ("allow-inherited-max", "skip-max-check")
CLI_PS_ITEMS = [
    (f"o{int(o)}-e{int(e)}", (o, e))
    for o, e in product((False, True), repeat=2)
]

matrix(CLI_TS, "m140_cli_positional_own_guard", (
    "const maximum = Object.hasOwn(maxPositional, key) ? maxPositional[key] : undefined;",
    'if (maximum !== undefined && positional.length > maximum) throw new Error("unexpected_positional");',
), observable_rows(computed_rows(CLI_PS_ITEMS, _cli_positional_model), _cli_positional_model, CLI_PS_FAULTS),
    _cli_positional_model, CLI_PS_FAULTS, gap=200)


# ==============================================================================
# 18. workers/xmtp-member/src/cliCommands.ts
# ==============================================================================

def _cc_path_flags_model(state, fault):
    cmd, dir_ctrl, env_ctrl, consents_arr, child_error = state
    if cmd == "identity_create" and dir_ctrl and fault != "skip-dir-ctrl":
        return "throw_invalid_dir"
    if cmd == "start" and env_ctrl and fault != "skip-env-ctrl":
        return "throw_invalid_env"
    if child_error and fault != "hang-on-error":
        return "exit_1"
    if not consents_arr and fault != "allow-non-array-consents":
        return "empty_consents"
    return "ok"


CC_PF_FAULTS = ("skip-dir-ctrl", "skip-env-ctrl", "hang-on-error", "allow-non-array-consents")
CC_PF_ITEMS = [
    (f"{cmd}-d{int(d)}-e{int(e)}-a{int(a)}-er{int(er)}", (cmd, d, e, a, er))
    for cmd in ("identity_create", "start", "list")
    for d, e, a, er in product((False, True), repeat=4)
    if (cmd == "identity_create" and not e) or (cmd == "start" and not d) or (cmd == "list" and not d and not e)
]

matrix(CLI_COMMANDS_TS, "m140_cc_path_flags_and_consents", (
    "function safeConsentsList(data: unknown): unknown[] {",
    "function assertSafeCliPathFlags(command: string, subCommand: string | undefined, flags: Record<string, string>): void {",
    'child.once("error", () => resolve(1));',
    "io.stdout(JSON.stringify(safeConsentsList(data)));",
), observable_rows(computed_rows(CC_PF_ITEMS, _cc_path_flags_model), _cc_path_flags_model, CC_PF_FAULTS),
    _cc_path_flags_model, CC_PF_FAULTS, gap=5500)


# ==============================================================================
# 19. workers/xmtp-member/src/cliJoin.ts
# ==============================================================================

def _cj_scope_room_model(state, fault):
    room_magic, room_ctrl, scope_magic, scope_ctrl, scope_exists = state
    if room_magic and fault != "allow-magic-room":
        return "reject_room"
    if room_ctrl and fault != "allow-ctrl-room":
        return "reject_room"
    if (scope_magic or scope_ctrl) and fault != "allow-bad-scope":
        return "skip_scope"
    if scope_exists and fault != "overwrite-local-rule":
        return "keep_local_rule"
    return "insert_ask"


CJ_SR_FAULTS = ("allow-magic-room", "allow-ctrl-room", "allow-bad-scope", "overwrite-local-rule")
CJ_SR_ITEMS = [
    (f"rm{int(rm)}-rc{int(rc)}-sm{int(sm)}-sc{int(sc)}-se{int(se)}", (rm, rc, sm, sc, se))
    for rm, rc, sm, sc, se in product((False, True), repeat=5)
]

matrix(CLI_JOIN_TS, "m140_cj_join_magic_scope_guard", (
    'const MAGIC_JOIN_SCOPE_KEYS = new Set(["__proto__", "constructor", "prototype"]);',
    'if (value === "." || value === ".." || MAGIC_JOIN_SCOPE_KEYS.has(value)) return false;',
    "if (MAGIC_JOIN_SCOPE_KEYS.has(scope) || UNICODE_SCOPE_CONTROL_RE.test(scope)) continue;",
    'if (!(scope in actorRules)) actorRules[scope] = "ask";',
), observable_rows(computed_rows(CJ_SR_ITEMS, _cj_scope_room_model), _cj_scope_room_model, CJ_SR_FAULTS),
    _cj_scope_room_model, CJ_SR_FAULTS, gap=14000)


# ==============================================================================
# 20. workers/xmtp-member/src/configWrite/install.ts
# ==============================================================================

def _cwi_read_conn_model(state, fault):
    is_file, mode_safe, size_ok, nlink_one, loopback_url = state
    if (not is_file or not mode_safe or not size_ok) and fault != "skip-stat":
        return "throw_unsafe"
    if not nlink_one and fault != "allow-hardlink":
        return "throw_unsafe"
    if not loopback_url and fault != "allow-remote-url":
        return "throw_bad"
    return "ok"


CWI_RC_FAULTS = ("skip-stat", "allow-hardlink", "allow-remote-url")
CWI_RC_ITEMS = [
    (f"f{int(f)}-m{int(m)}-s{int(s)}-n{int(n)}-l{int(l)}", (f, m, s, n, l))
    for f, m, s, n, l in product((False, True), repeat=5)
    if (f + m + s >= 2)
]

matrix(CONFIG_INSTALL_TS, "m140_cwi_read_mcp_conn_nlink", (
    'if (!st.isFile() || (st.mode & 0o077) || st.size > 4096) throw new Error("unsafe");',
    'if (st.nlink !== 1) throw new Error("unsafe");',
    'if (!parsed.success || !/^http:\\/\\/(?:127\\.0\\.0\\.1|localhost|\\[::1\\]):\\d+\\/mcp$/.test(parsed.data.url)) throw new Error("bad");',
), observable_rows(computed_rows(CWI_RC_ITEMS, _cwi_read_conn_model), _cwi_read_conn_model, CWI_RC_FAULTS),
    _cwi_read_conn_model, CWI_RC_FAULTS, gap=400)


# ==============================================================================
# 21. workers/xmtp-member/src/configWrite/mcpTargets.ts
# ==============================================================================

def _cwm_targets_model(state, fault):
    seat_unsafe, seat_re_ok, field_unsafe, extra_has_unsafe = state
    if seat_unsafe and fault != "allow-unsafe-seat":
        return "throw_seat"
    if not seat_re_ok and fault != "skip-seat-re":
        return "throw_seat"
    if field_unsafe and fault != "allow-unsafe-field":
        return "throw_target"
    if extra_has_unsafe and fault != "keep-extra-magic":
        return "strip_extra_magic"
    return "ok"


CWM_TG_FAULTS = ("allow-unsafe-seat", "skip-seat-re", "allow-unsafe-field", "keep-extra-magic")
CWM_TG_ITEMS = [
    (f"su{int(su)}-sr{int(sr)}-fu{int(fu)}-eu{int(eu)}", (su, sr, fu, eu))
    for su, sr, fu, eu in product((False, True), repeat=4)
]

matrix(CONFIG_MCP_TARGETS_TS, "m140_cwm_unsafe_target_keys", (
    'const UNSAFE_TARGET_KEYS = new Set(["__proto__", "constructor", "prototype"]);',
    'if (UNSAFE_TARGET_KEYS.has(seatId)) throw new ConfigWriteError("invalid_seat_id");',
    'if (UNSAFE_TARGET_KEYS.has(target.entry.urlField) || (target.entry.typeField && UNSAFE_TARGET_KEYS.has(target.entry.typeField))) {',
    "for (const key of UNSAFE_TARGET_KEYS) if (Object.hasOwn(out, key)) delete out[key];",
), observable_rows(computed_rows(CWM_TG_ITEMS, _cwm_targets_model), _cwm_targets_model, CWM_TG_FAULTS),
    _cwm_targets_model, CWM_TG_FAULTS, gap=1200)


# ==============================================================================
# 22. workers/xmtp-member/src/configWrite/snippets.ts
# ==============================================================================

def _cws_snippets_model(state, fault):
    server_unsafe, path_unsafe, argv_ctrl_ascii, argv_ctrl_unicode = state
    if (server_unsafe or path_unsafe) and fault != "allow-unsafe-json-key":
        return "throw_unsafe_key"
    if argv_ctrl_ascii and fault != "skip-ascii-ctrl":
        return "throw_unsafe_cli"
    if argv_ctrl_unicode and fault != "skip-unicode-ctrl":
        return "throw_unsafe_cli"
    return "render"


CWS_SN_FAULTS = ("allow-unsafe-json-key", "skip-ascii-ctrl", "skip-unicode-ctrl")
CWS_SN_ITEMS = [
    (f"sn{int(sn)}-pn{int(pn)}-ac{int(ac)}-uc{int(uc)}", (sn, pn, ac, uc))
    for sn, pn, ac, uc in product((False, True), repeat=4)
]

matrix(CONFIG_SNIPPETS_TS, "m140_cws_snippet_guards", (
    'const UNSAFE_JSON_CONFIG_KEYS = new Set(["__proto__", "constructor", "prototype"]);',
    'throw new Error("unsafe_config_key");',
    "if (argv.some(hasConfigControlChars)) throw new Error(\"unsafe_cli_snippet\");",
), observable_rows(computed_rows(CWS_SN_ITEMS, _cws_snippets_model), _cws_snippets_model, CWS_SN_FAULTS),
    _cws_snippets_model, CWS_SN_FAULTS, gap=2500)


# ==============================================================================
# 23. workers/xmtp-member/src/connectors/googleCredential.ts
# ==============================================================================

def _gc_load_token_model(state, fault):
    json_ok, is_plain_obj, has_own_token, token_usable = state
    if not json_ok and fault != "skip-json-catch":
        return "throw_malformed"
    if not is_plain_obj and fault != "skip-obj-check":
        return "throw_malformed"
    if not has_own_token and fault != "allow-inherited-token":
        return "throw_missing"
    if not token_usable and fault != "allow-unusable-token":
        return "throw_missing"
    return "token_ok"


GC_LT_FAULTS = ("skip-json-catch", "skip-obj-check", "allow-inherited-token", "allow-unusable-token")
GC_LT_ITEMS = [
    (f"j{int(j)}-o{int(o)}-h{int(h)}-u{int(u)}", (j, o, h, u))
    for j, o, h, u in product((False, True), repeat=4)
]

matrix(GOOGLE_CRED_TS, "m140_gc_load_access_token_guard", (
    "raw = JSON.parse(text);",
    'throw new Error("Malformed credential file");',
    'if (!Object.hasOwn(raw, "access_token")) throw new Error("Missing access_token in credential file");',
    'if (!usableToken(raw.access_token)) throw new Error("Missing access_token in credential file");',
), observable_rows(computed_rows(GC_LT_ITEMS, _gc_load_token_model), _gc_load_token_model, GC_LT_FAULTS),
    _gc_load_token_model, GC_LT_FAULTS, gap=800)


# ==============================================================================
# 24. workers/xmtp-member/src/helper/probeChildEnv.ts
# ==============================================================================

def _pce_env_model(state, fault):
    path_is_str, path_has_nul, val_is_nonempty, val_has_nul = state
    if (not path_is_str or path_has_nul) and fault != "skip-path-nul":
        return "throw_invalid_path"
    if val_is_nonempty and not val_has_nul:
        return "copy_var"
    if val_is_nonempty and val_has_nul and fault == "allow-val-nul":
        return "copy_var"
    return "omit_var"


PCE_EV_FAULTS = ("skip-path-nul", "allow-val-nul")
PCE_EV_ITEMS = [
    (f"ps{int(ps)}-pn{int(pn)}-vn{int(vn)}-vz{int(vz)}", (ps, pn, vn, vz))
    for ps, pn, vn, vz in product((False, True), repeat=4)
]

matrix(PROBE_CHILD_ENV_TS, "m140_pce_probe_child_env_nul_guard", (
    'if (typeof searchPath !== "string" || searchPath.includes("\\0")) throw new Error("invalid_probe_search_path");',
    'if (typeof value === "string" && value && !value.includes("\\0")) childEnv[key] = value;',
), observable_rows(computed_rows(PCE_EV_ITEMS, _pce_env_model), _pce_env_model, PCE_EV_FAULTS),
    _pce_env_model, PCE_EV_FAULTS, gap=400)


# ==============================================================================
# 25. workers/xmtp-member/src/inbox.ts
# ==============================================================================

def _inb_action_result_model(state, fault):
    keys_ok, status_is_str, status_valid = state
    if not keys_ok:
        return "null"
    if not status_is_str and fault != "coerce-status-to-string":
        return "null"
    if not status_valid and fault != "skip-status-allowlist":
        return "null"
    return "accept"


INB_AR_FAULTS = ("coerce-status-to-string", "skip-status-allowlist")
INB_AR_ITEMS = [
    (f"k{int(k)}-ss{int(ss)}-sv{int(sv)}", (k, ss, sv))
    for k, ss, sv in product((False, True), repeat=3)
    if k
]

matrix(INBOX_TS, "m140_inb_action_result_status_type", (
    'if (typeof raw.status !== "string") return null;',
    'if (raw.kind !== "action_result" || !["executed", "failed", "uncertain"].includes(String(raw.status))) return null;',
), observable_rows(computed_rows(INB_AR_ITEMS, _inb_action_result_model), _inb_action_result_model, INB_AR_FAULTS),
    _inb_action_result_model, INB_AR_FAULTS, gap=250)


# ==============================================================================
# 26. Extended Wave 189D/190D boundary matrices
# ==============================================================================

def _env_task_result_model(state, fault):
    kind, round_ok, text_ok, list_len_ok, list_items_ok = state
    if kind == "task":
        if not text_ok and fault != "skip-goal-text":
            return "null"
        if (not list_len_ok or not list_items_ok) and fault != "skip-acceptance":
            return "null"
        if not round_ok and fault != "skip-round-bound":
            return "null"
        return "task_ok"
    if not round_ok and fault != "skip-round-bound":
        return "null"
    if not text_ok and fault != "skip-summary-text":
        return "null"
    if (not list_len_ok or not list_items_ok) and fault != "skip-evidence":
        return "null"
    return "result_ok"


ENV_TR_FAULTS = ("skip-goal-text", "skip-acceptance", "skip-round-bound", "skip-summary-text", "skip-evidence")
ENV_TR_ITEMS = [
    (f"{k}-r{int(r)}-t{int(t)}-l{int(ll)}-i{int(i)}", (k, r, t, ll, i))
    for k in ("task", "result")
    for r, t, ll, i in product((False, True), repeat=4)
]

matrix(ENVELOPE_TS, "m140_env_task_result_bounds", (
    'case "task": {',
    "if (!isShortText(raw.goal, 500)) return null;",
    "if (!Number.isInteger(raw.round) || raw.round < 1 || raw.round > MAX_TASK_ROUNDS) return null;",
    'case "result": {',
    "if (!isShortText(raw.summary, 2000)) return null;",
), observable_rows(computed_rows(ENV_TR_ITEMS, _env_task_result_model), _env_task_result_model, ENV_TR_FAULTS),
    _env_task_result_model, ENV_TR_FAULTS, gap=900)


def _env_pointer_beacon_model(state, fault):
    kind_ok, msg_id_ok, seq_ok, is_reaction, glyph_ok, exact_keys = state
    if not kind_ok and fault != "skip-beacon-kind":
        return "null"
    if not msg_id_ok and fault != "skip-msg-id":
        return "null"
    if not seq_ok and fault != "skip-conv-seq":
        return "null"
    if is_reaction:
        if not glyph_ok and fault != "skip-glyph-allowlist":
            return "null"
        return "accept_reaction" if (exact_keys or fault == "allow-extra-keys") else "null"
    if not glyph_ok and fault != "allow-non-reaction-glyph":
        return "null"
    return "accept_pin" if (exact_keys or fault == "allow-extra-keys") else "null"


ENV_PB_FAULTS = ("skip-beacon-kind", "skip-msg-id", "skip-conv-seq", "skip-glyph-allowlist", "allow-non-reaction-glyph", "allow-extra-keys")
ENV_PB_ITEMS = [
    (f"k{int(k)}-m{int(m)}-s{int(s)}-r{int(r)}-g{int(g)}-e{int(e)}", (k, m, s, r, g, e))
    for k, m, s, r, g, e in product((False, True), repeat=6)
    if (k + m + s >= 2)
]

matrix(ENVELOPE_TS, "m140_env_pointer_beacon_closed_keys", (
    'case "pointer_beacon": {',
    'if (beaconKind !== "reaction" && beaconKind !== "room_pin" && beaconKind !== "room_unpin") return null;',
    "if (!Number.isInteger(raw.conv_seq) || raw.conv_seq < 1 || raw.conv_seq > 2 ** 31 - 1) return null;",
    'if (!hasExactKeys(raw, ["kind", "request_id", "to", "beacon_kind", "message_id", "conv_seq"])) return null;',
), observable_rows(computed_rows(ENV_PB_ITEMS, _env_pointer_beacon_model), _env_pointer_beacon_model, ENV_PB_FAULTS),
    _env_pointer_beacon_model, ENV_PB_FAULTS, gap=900)


def _he_data_request_flow_model(state, fault):
    rule_cannot, scope_ok, queue_state = state
    if rule_cannot and fault != "skip-rule-cannot":
        return "denied_cannot"
    if not scope_ok and fault != "skip-scope-check":
        return "denied_out_of_scope"
    if queue_state == "duplicate" and fault != "allow-dup-queue":
        return "duplicate"
    if queue_state == "full" and fault != "skip-full-denial":
        return "denied_busy"
    return "pending"


HE_DR_FAULTS = ("skip-rule-cannot", "skip-scope-check", "allow-dup-queue", "skip-full-denial")
HE_DR_ITEMS = [
    (f"rc{int(rc)}-sc{int(sc)}-q_{qs}", (rc, sc, qs))
    for rc, sc in product((False, True), repeat=2)
    for qs in ("added", "duplicate", "full")
]

matrix(HANDLE_ENVELOPE_TS, "m140_he_data_request_decision_flow", (
    'if (hit.decision === "cannot") {',
    "const check = checkScopeConstraints(deps.policy, env);",
    "if (!check.ok) {",
    'if (added === "duplicate") return "duplicate";',
    'if (added === "full") {',
), observable_rows(computed_rows(HE_DR_ITEMS, _he_data_request_flow_model), _he_data_request_flow_model, HE_DR_FAULTS),
    _he_data_request_flow_model, HE_DR_FAULTS, gap=1400)


def _grant_verify_sig_only_model(state, fault):
    is_grant, sig_is_str, sig_nonempty, crypto_ok = state
    if not is_grant and fault != "skip-is-grant":
        return False
    if (not sig_is_str or not sig_nonempty) and fault != "skip-sig-check":
        return False
    return crypto_ok or fault == "ignore-crypto-fail"


GRANT_VS_FAULTS = ("skip-is-grant", "skip-sig-check", "ignore-crypto-fail")
GRANT_VS_ITEMS = [
    (f"g{int(g)}-ss{int(ss)}-sn{int(sn)}-c{int(c)}", (g, ss, sn, c))
    for g, ss, sn, c in product((False, True), repeat=4)
]

matrix(GRANT_TS, "m140_grant_verify_sig_only_guard", (
    "export async function verifyGrantSignature(grant: unknown, signature: unknown): Promise<boolean> {",
    'if (!isGrant(grant) || typeof signature !== "string" || signature.length === 0) return false;',
    "return await verifyMessage({",
), observable_rows(computed_rows(GRANT_VS_ITEMS, _grant_verify_sig_only_model), _grant_verify_sig_only_model, GRANT_VS_FAULTS),
    _grant_verify_sig_only_model, GRANT_VS_FAULTS, gap=300)


def _cwi_writable_target_model(state, fault):
    is_copy_only, has_target, is_file_first, path_ok = state
    if is_copy_only and fault != "allow-copy-only":
        return "throw_copy_only"
    if (not has_target or not is_file_first) and fault != "allow-non-file-first":
        return "throw_unsupported"
    if not path_ok and fault != "skip-target-path":
        return "throw_path"
    return "target_ok"


CWI_WT_FAULTS = ("allow-copy-only", "allow-non-file-first", "skip-target-path")
CWI_WT_ITEMS = [
    (f"co{int(co)}-ht{int(ht)}-ff{int(ff)}-po{int(po)}", (co, ht, ff, po))
    for co, ht, ff, po in product((False, True), repeat=4)
]

matrix(CONFIG_INSTALL_TS, "m140_cwi_writable_target_guard", (
    "export function writableTarget(spec: PersonalAgentSpec, platform: NodeJS.Platform): ConfigTarget {",
    'if (spec.registration.mode === "copy-only") throw new ConfigWriteError("copy_only");',
    'if (!target || spec.registration.mode !== "file-first") throw new ConfigWriteError("unsupported_agent");',
    "targetPathFor(target, platform);",
), observable_rows(computed_rows(CWI_WT_ITEMS, _cwi_writable_target_model), _cwi_writable_target_model, CWI_WT_FAULTS),
    _cwi_writable_target_model, CWI_WT_FAULTS, gap=300)


def _inb_entry_guard_model(state, fault):
    plain_obj, has_req_fields, exact_keys, ts_and_addr_ok, id_bounds_ok, payload_ok = state
    if not plain_obj and fault != "skip-obj":
        return "null"
    if (not has_req_fields or not exact_keys) and fault != "skip-keys":
        return "null"
    if (not ts_and_addr_ok or not id_bounds_ok) and fault != "skip-id-ts":
        return "null"
    if not payload_ok and fault != "skip-payload":
        return "null"
    return "entry_ok"


INB_EG_FAULTS = ("skip-obj", "skip-keys", "skip-id-ts", "skip-payload")
INB_EG_ITEMS = [
    (f"o{int(o)}-rf{int(rf)}-ek{int(ek)}-ta{int(ta)}-ib{int(ib)}-p{int(p)}", (o, rf, ek, ta, ib, p))
    for o, rf, ek, ta, ib, p in product((False, True), repeat=6)
    if (o + rf + ek + ta + ib >= 4)
]

matrix(INBOX_TS, "m140_inb_normalize_inbox_entry", (
    "function normalizeInboxEntry(value: unknown): InboxEntry | null {",
    'if (!hasInboxRequiredFields(entry) || !hasOnlyKeys(entry, ["received_at", "from", "request_id", "grant_id", "payload"])) return null;',
    "if (strictIsoTimestampMs(entry.received_at) === null || !isAddress(entry.from)",
    "if (!isDisclosurePayload(payload, scope)) return null;",
), observable_rows(computed_rows(INB_EG_ITEMS, _inb_entry_guard_model), _inb_entry_guard_model, INB_EG_FAULTS),
    _inb_entry_guard_model, INB_EG_FAULTS, gap=1400)


def _cli_minimal_env_model(state, fault):
    is_win32, has_binary, has_home, path_is_abs, is_dup = state
    if is_win32:
        if has_binary and path_is_abs and fault != "skip-win-bin":
            return "win_bin_path"
        return "win_env"
    if not path_is_abs and fault != "allow-rel-path":
        return "drop_rel_dir"
    if is_dup and fault != "allow-dup-dir":
        return "dedupe_dir"
    return "posix_home" if has_home else "posix_path"


CLI_ME_FAULTS = ("skip-win-bin", "allow-rel-path", "allow-dup-dir")
CLI_ME_ITEMS = [
    (f"w{int(w)}-b{int(b)}-h{int(h)}-a{int(a)}-d{int(d)}", (w, b, h, a, d))
    for w, b, h, a, d in product((False, True), repeat=5)
]

matrix(CLI_ENGINES_TS, "m140_cli_minimal_env_path_policy", (
    'if (platform === "win32") {',
    "const add = (dir: string | undefined) => {",
    "if (!cleaned || !path.posix.isAbsolute(cleaned) || seen.has(cleaned)) return;",
    "if (parent.HOME) {",
), observable_rows(computed_rows(CLI_ME_ITEMS, _cli_minimal_env_model), _cli_minimal_env_model, CLI_ME_FAULTS),
    _cli_minimal_env_model, CLI_ME_FAULTS, gap=900)


def _acct_cred_open_model(state, fault):
    pre_symlink, pre_file, fd_file, mode_0600, nlink_one, size_ok = state
    if pre_symlink and fault != "skip-lstat-symlink":
        return "throw_symlink"
    if not pre_file and fault != "skip-lstat-file":
        return "throw_not_file"
    if not fd_file and fault != "skip-fstat-file":
        return "throw_not_file"
    if not mode_0600 and fault != "skip-mode-0600":
        return "throw_mode"
    if not nlink_one and fault != "skip-nlink":
        return "throw_hardlink"
    if not size_ok and fault != "skip-size":
        return "throw_large"
    return "open_ok"


ACCT_CO_FAULTS = ("skip-lstat-symlink", "skip-lstat-file", "skip-fstat-file", "skip-mode-0600", "skip-nlink", "skip-size")
ACCT_CO_ITEMS = [
    (f"sl{int(sl)}-pf{int(pf)}-ff{int(ff)}-m{int(m)}-n{int(n)}-sz{int(sz)}", (sl, pf, ff, m, n, sz))
    for sl, pf, ff, m, n, sz in product((False, True), repeat=6)
    if (not sl or (pf and ff and m and n and sz)) and (pf + ff + m + n + sz >= 4)
]

matrix(ACCOUNTS_TS, "m140_acct_open_cred_nofollow_fstat", (
    'if (precheck.isSymbolicLink()) throw new Error("cred_symlink");',
    'if (!precheck.isFile()) throw new Error("cred_not_file");',
    'if ((st.mode & 0o777) !== 0o600) throw new Error("cred_insecure_mode");',
    'if (st.nlink !== 1) throw new Error("cred_hardlink");',
    'if (st.size > CREDENTIAL_FILE_MAX_BYTES) throw new Error("cred_too_large");',
), observable_rows(computed_rows(ACCT_CO_ITEMS, _acct_cred_open_model), _acct_cred_open_model, ACCT_CO_FAULTS),
    _acct_cred_open_model, ACCT_CO_FAULTS, gap=900)


def _acct_normalize_entry_model(state, fault):
    is_obj, id_svc_ok, label_ok, cred_re_ok = state
    if not is_obj and fault != "skip-obj":
        return "null"
    if not id_svc_ok and fault != "skip-id-svc":
        return "null"
    if not label_ok and fault != "skip-label":
        return "null"
    if not cred_re_ok and fault != "skip-cred-re":
        return "null"
    return "stripped_four_fields"


ACCT_NE_FAULTS = ("skip-obj", "skip-id-svc", "skip-label", "skip-cred-re")
ACCT_NE_ITEMS = [
    (f"o{int(o)}-is{int(is_)}-l{int(l)}-c{int(c)}", (o, is_, l, c))
    for o, is_, l, c in product((False, True), repeat=4)
]

matrix(ACCOUNTS_TS, "m140_acct_normalize_entry_whitelist", (
    "function normalizeEntry(raw: any): AccountEntry | null {",
    "if (!isAccountId(raw.id) || !isAccountService(raw.service)) return null;",
    "if (typeof raw.cred_path !== \"string\" || !CRED_FILE_RE.test(raw.cred_path)) return null;",
    "return { id: raw.id, service: raw.service, label: raw.label, cred_path: raw.cred_path };",
), observable_rows(computed_rows(ACCT_NE_ITEMS, _acct_normalize_entry_model), _acct_normalize_entry_model, ACCT_NE_FAULTS),
    _acct_normalize_entry_model, ACCT_NE_FAULTS, gap=600)


def _diag_redact_value_model(state, fault):
    kind, depth_ge_3, depth_ge_5, private_key, sensitive_key = state
    if kind == "string":
        return "redacted_str"
    if kind == "primitive":
        return "passthrough"
    if kind == "array":
        return "truncated" if (depth_ge_3 and fault != "skip-array-depth") else "map_array"
    if kind == "object":
        if depth_ge_3 and fault != "skip-obj-depth":
            return "truncated"
        if private_key and fault != "skip-private-key":
            return "redacted_field"
        if sensitive_key and fault != "skip-sensitive-key":
            return "redacted_field"
        return "recurse_obj"
    return "truncated" if (depth_ge_5 and fault != "skip-err-depth") else "redact_err"


DIAG_RV_FAULTS = ("skip-array-depth", "skip-obj-depth", "skip-private-key", "skip-sensitive-key", "skip-err-depth")
DIAG_RV_ITEMS = [
    (f"{k}-d3{int(d3)}-d5{int(d5)}-pk{int(pk)}-sk{int(sk)}", (k, d3, d5, pk, sk))
    for k in ("array", "object", "error")
    for d3, d5, pk, sk in product((False, True), repeat=4)
    if (k == "array" and not d5 and not pk and not sk)
    or (k == "object" and not d5)
    or (k == "error" and not d3 and not pk and not sk)
]

matrix(DIAGNOSTICS_TS, "m140_diag_redact_value_depth_keys", (
    "function redactValue(value: unknown, env: NodeJS.ProcessEnv, depth = 0): unknown {",
    'if (Array.isArray(value)) return depth >= 3 ? "[truncated]" : value.slice(0, 20).map((item) => redactValue(item, env, depth + 1));',
    "if (PRIVATE_FIELD_RE.test(key)) {",
    "out[key] = SENSITIVE_KEY_RE.test(key) ? \"[redacted]\" : redactValue(item, env, depth + 1);",
    'if (depth >= 5) return "[truncated]";',
), observable_rows(computed_rows(DIAG_RV_ITEMS, _diag_redact_value_model), _diag_redact_value_model, DIAG_RV_FAULTS),
    _diag_redact_value_model, DIAG_RV_FAULTS, gap=800)


def _cc_valid_request_model(state, fault):
    addr_ok, scope_ok, range_ok, purpose_len_ok, purpose_bound_ok = state
    if not addr_ok and fault != "skip-addr":
        return "throw_bad_address"
    if not scope_ok and fault != "skip-scope":
        return "throw_unknown_scope"
    if not range_ok and fault != "skip-range":
        return "throw_bad_range"
    if not purpose_len_ok and fault != "skip-purpose-len":
        return "throw_purpose_too_long"
    if not purpose_bound_ok and fault != "skip-purpose-bound":
        return "throw_bad_purpose"
    return "request_ok"


CC_VR_FAULTS = ("skip-addr", "skip-scope", "skip-range", "skip-purpose-len", "skip-purpose-bound")
CC_VR_ITEMS = [
    (f"a{int(a)}-s{int(s)}-r{int(r)}-pl{int(pl)}-pb{int(pb)}", (a, s, r, pl, pb))
    for a, s, r, pl, pb in product((False, True), repeat=5)
]

matrix(CLI_COMMANDS_TS, "m140_cc_valid_request_fields", (
    'if (!isAddress(to)) throw new Error("bad_address");',
    'if (!(KNOWN_SCOPES as readonly string[]).includes(scope)) throw new Error("unknown_scope");',
    'if (!isDateRange({ date_from, date_to })) throw new Error("bad_range");',
    'if (purpose.length > 280) throw new Error("purpose_too_long");',
    'if (!isBoundedText(purpose, 280)) throw new Error("bad_purpose");',
), observable_rows(computed_rows(CC_VR_ITEMS, _cc_valid_request_model), _cc_valid_request_model, CC_VR_FAULTS),
    _cc_valid_request_model, CC_VR_FAULTS, gap=400)


def _cc_valid_task_model(state, fault):
    to_ok, goal_ok, acc_len_ok, acc_items_ok = state
    if not to_ok and fault != "skip-to":
        return "throw_invalid_to"
    if not goal_ok and fault != "skip-goal":
        return "throw_invalid_goal"
    if (not acc_len_ok or not acc_items_ok) and fault != "skip-acceptance":
        return "throw_invalid_acceptance"
    return "task_ok"


CC_VT_FAULTS = ("skip-to", "skip-goal", "skip-acceptance")
CC_VT_ITEMS = [
    (f"t{int(t)}-g{int(g)}-al{int(al)}-ai{int(ai)}", (t, g, al, ai))
    for t, g, al, ai in product((False, True), repeat=4)
]

matrix(CLI_COMMANDS_TS, "m140_cc_valid_task_fields", (
    'if (!isAddress(to)) throw new Error("invalid_to");',
    'if (!goal || goalInput.length > 500 || !isBoundedText(goal, 500)) throw new Error("invalid_goal");',
    'throw new Error("invalid_acceptance");',
), observable_rows(computed_rows(CC_VT_ITEMS, _cc_valid_task_model), _cc_valid_task_model, CC_VT_FAULTS),
    _cc_valid_task_model, CC_VT_FAULTS, gap=500)


def _env_action_result_model(state, fault):
    is_wire, sig_ok, hash_re_ok, status_ok, opt_fields_ok = state
    if not is_wire and fault != "skip-wire-grant":
        return "null"
    if not sig_ok and fault != "skip-sig":
        return "null"
    if not hash_re_ok and fault != "skip-hash-re":
        return "null"
    if not status_ok and fault != "skip-status":
        return "null"
    if not opt_fields_ok and fault != "skip-opt-fields":
        return "null"
    return "action_result_ok"


ENV_AR_FAULTS = ("skip-wire-grant", "skip-sig", "skip-hash-re", "skip-status", "skip-opt-fields")
ENV_AR_ITEMS = [
    (f"w{int(w)}-s{int(s)}-h{int(h)}-st{int(st)}-o{int(o)}", (w, s, h, st, o))
    for w, s, h, st, o in product((False, True), repeat=5)
]

matrix(ENVELOPE_TS, "m140_env_action_result_decode_guard", (
    'case "action_result": {',
    "if (!isWireGrant(raw.grant)) return null;",
    "if (typeof raw.params_hash !== \"string\" || !GRANT_PAYLOAD_HASH_RE.test(raw.params_hash)) return null;",
    "if (!ACTION_RESULT_STATUSES.includes(raw.status)) return null;",
), observable_rows(computed_rows(ENV_AR_ITEMS, _env_action_result_model), _env_action_result_model, ENV_AR_FAULTS),
    _env_action_result_model, ENV_AR_FAULTS, gap=500)


def _cc_owner_port_model(state, fault):
    matches_digits, is_int, ge_1, le_65535 = state
    if not matches_digits and fault != "skip-regex":
        return "throw_invalid_port"
    if (not is_int or not ge_1 or not le_65535) and fault != "skip-range":
        return "throw_invalid_port"
    return "port_str"


CC_OP_FAULTS = ("skip-regex", "skip-range")
CC_OP_ITEMS = [
    (f"d{int(d)}-i{int(i)}-g{int(g)}-l{int(l)}", (d, i, g, l))
    for d, i, g, l in product((False, True), repeat=4)
]

matrix(CLI_COMMANDS_TS, "m140_cc_normalize_owner_api_port", (
    "export function normalizeOwnerApiPort(port: string): string {",
    'if (!/^\\d{1,5}$/.test(port)) throw new Error("invalid_owner_port");',
    'if (!Number.isInteger(value) || value < 1 || value > 65535) throw new Error("invalid_owner_port");',
), observable_rows(computed_rows(CC_OP_ITEMS, _cc_owner_port_model), _cc_owner_port_model, CC_OP_FAULTS),
    _cc_owner_port_model, CC_OP_FAULTS, gap=300)


def _bj_valid_json_line_model(state, fault):
    parses_ok, not_null, is_obj, not_array = state
    if not parses_ok:
        return False
    if (not not_null or not is_obj) and fault != "skip-obj":
        return False
    if not not_array and fault != "allow-array":
        return False
    return True


BJ_JL_FAULTS = ("skip-obj", "allow-array")
BJ_JL_ITEMS = [
    (f"p{int(p)}-n{int(n)}-o{int(o)}-a{int(a)}", (p, n, o, a))
    for p, n, o, a in product((False, True), repeat=4)
    if p
]

matrix(BOUNDED_JSONL_TS, "m140_bj_is_valid_json_line", (
    "function isValidJsonLine(line: string): boolean {",
    "const value = JSON.parse(line);",
    'return value !== null && typeof value === "object" && !Array.isArray(value);',
), observable_rows(computed_rows(BJ_JL_ITEMS, _bj_valid_json_line_model), _bj_valid_json_line_model, BJ_JL_FAULTS),
    _bj_valid_json_line_model, BJ_JL_FAULTS, gap=250)


def _env_member_revoked_model(state, fault):
    addr_ok, reason_undef, reason_short_ok = state
    if not addr_ok and fault != "skip-addr":
        return "null"
    if not reason_undef and not reason_short_ok and fault != "skip-reason-bound":
        return "null"
    return "member_revoked_ok"


ENV_MR_FAULTS = ("skip-addr", "skip-reason-bound")
ENV_MR_ITEMS = [
    (f"a{int(a)}-ru{int(ru)}-rs{int(rs)}", (a, ru, rs))
    for a, ru, rs in product((False, True), repeat=3)
]

matrix(ENVELOPE_TS, "m140_env_member_revoked_decode", (
    'case "member_revoked": {',
    "if (!isAddress(raw.address)) return null;",
    "if (raw.reason !== undefined && !isShortString(raw.reason, 64)) return null;",
), observable_rows(computed_rows(ENV_MR_ITEMS, _env_member_revoked_model), _env_member_revoked_model, ENV_MR_FAULTS),
    _env_member_revoked_model, ENV_MR_FAULTS, gap=250)


def _cj_valid_room_id_model(state, fault):
    is_dot, is_magic, len_ok, no_ws, no_ctrl = state
    if (is_dot or is_magic) and fault != "allow-dot-magic":
        return False
    if not len_ok and fault != "skip-len":
        return False
    if not no_ws and fault != "allow-ws":
        return False
    if not no_ctrl and fault != "allow-ctrl":
        return False
    return True


CJ_VR_FAULTS = ("allow-dot-magic", "skip-len", "allow-ws", "allow-ctrl")
CJ_VR_ITEMS = [
    (f"d{int(d)}-m{int(m)}-l{int(l)}-w{int(w)}-c{int(c)}", (d, m, l, w, c))
    for d, m, l, w, c in product((False, True), repeat=5)
]

matrix(CLI_JOIN_TS, "m140_cj_valid_join_room_id_full", (
    "function validJoinRoomId(value: string): boolean {",
    'if (value === "." || value === ".." || MAGIC_JOIN_SCOPE_KEYS.has(value)) return false;',
    "return value.length > 0 && value.length <= 128 && !/\\s/u.test(value) && !/[\\x00-\\x1F\\x7F\\p{Cc}\\p{Cf}\\p{Cs}\\p{Zl}\\p{Zp}]/u.test(value);",
), observable_rows(computed_rows(CJ_VR_ITEMS, _cj_valid_room_id_model), _cj_valid_room_id_model, CJ_VR_FAULTS),
    _cj_valid_room_id_model, CJ_VR_FAULTS, gap=300)


def run_checks(*, mutate: bool = False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
