"""Bounded Wave 193D xmtp-member connectors, engines, configWrite & helper contracts (model145).

Anchors only the 18 already-merged workers/xmtp-member/src/** files from Wave 193D (ef57c19)
on origin/main. Zero overlap with open PRs or sibling waves.

All family IDs use the unique prefix ``m145_``.
No credential literals appear in this model or any counterexample output.
"""

from collections import defaultdict
from itertools import product

from model126_backend178b_delivery_routine_share_bounds import register_matrix

MODEL = "wave208a-member193d-connectors-engines-bounds"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []

ATOMIC = "workers/xmtp-member/src/configWrite/atomic.ts"
JSON_CFG = "workers/xmtp-member/src/configWrite/jsonConfig.ts"
TOML_CFG = "workers/xmtp-member/src/configWrite/tomlConfig.ts"
YAML_CFG = "workers/xmtp-member/src/configWrite/yamlConfig.ts"
ACTION_SCHEMAS = "workers/xmtp-member/src/connectors/actionSchemas.ts"
GMAIL_SEND = "workers/xmtp-member/src/connectors/gmailSend.ts"
GCAL = "workers/xmtp-member/src/connectors/googleCalendar.ts"
REDACT = "workers/xmtp-member/src/connectors/redact.ts"
REGISTRY = "workers/xmtp-member/src/connectors/registry.ts"
DIAGNOSTICS = "workers/xmtp-member/src/diagnostics.ts"
HTTP_ENGINES = "workers/xmtp-member/src/engines/httpEngines.ts"
HTTP_URL_POLICY = "workers/xmtp-member/src/engines/httpUrlPolicy.ts"
HUB_CLIENT = "workers/xmtp-member/src/helper/hubClient.ts"
PAIRING_INSTALL = "workers/xmtp-member/src/helper/pairingInstall.ts"
POLICY = "workers/xmtp-member/src/policy.ts"
SENDER_POLICY = "workers/xmtp-member/src/senderPolicy.ts"
TURN_POLICY = "workers/xmtp-member/src/turnPolicy.ts"
WS_HEARTBEAT = "workers/xmtp-member/src/workstreamHeartbeat.ts"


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
# 1. configWrite/atomic.ts (3 families, ~48 cases)
# ==============================================================================

def _atomic_validate_regular(state, fault):
    exists, is_symlink, is_file, single_link, within_size = state
    if not exists:
        return "missing"
    if is_symlink and fault != "allow-symlink":
        return "config_symlink_rejected"
    if not is_file and fault != "allow-nonfile":
        return "config_not_regular_file"
    if not single_link and fault != "allow-hardlink":
        return "config_hardlink_rejected"
    if not within_size and fault != "allow-oversize":
        return "config_too_large"
    return "ok"


matrix(ATOMIC, "m145_atomic_validate_regular", (
    "async function validateRegular(file: string)",
    "if (st.isSymbolicLink()) throw new ConfigWriteError(\"config_symlink_rejected\");",
    "if (!st.isFile()) throw new ConfigWriteError(\"config_not_regular_file\");",
    "if (st.nlink !== 1) throw new ConfigWriteError(\"config_hardlink_rejected\");",
    "if (st.size > MAX_CONFIG_BYTES) throw new ConfigWriteError(\"config_too_large\");",
), observable_rows(
    computed_rows(bool_items(5), _atomic_validate_regular),
    _atomic_validate_regular,
    ("allow-symlink", "allow-nonfile", "allow-hardlink", "allow-oversize"),
), _atomic_validate_regular, ("allow-symlink", "allow-nonfile", "allow-hardlink", "allow-oversize"))


def _atomic_read_bounded(state, fault):
    safe_int, non_neg, under_cap, exceeds_mid = state
    if (not safe_int or not non_neg or not under_cap) and fault != "skip-bound-param":
        return "config_too_large"
    if exceeds_mid and fault != "skip-stream-cap":
        return "config_too_large"
    return "buffer"


matrix(ATOMIC, "m145_atomic_read_handle_bounded", (
    "export async function readConfigHandleBounded(handle: FileHandle, maxBytes = MAX_CONFIG_BYTES)",
    "if (!Number.isSafeInteger(maxBytes) || maxBytes < 0 || maxBytes > MAX_CONFIG_BYTES)",
    "const remaining = maxBytes + 1 - total;",
    "if (total > maxBytes) throw new ConfigWriteError(\"config_too_large\");",
), observable_rows(
    computed_rows(bool_items(4), _atomic_read_bounded),
    _atomic_read_bounded,
    ("skip-bound-param", "skip-stream-cap"),
), _atomic_read_bounded, ("skip-bound-param", "skip-stream-cap"))


def _atomic_edit_guards(state, fault):
    parent_valid, same_ver, is_noop, size_ok, rotate_ok = state
    if not parent_valid and fault != "skip-parent":
        return "config_parent_invalid"
    if not same_ver and fault != "skip-version":
        return "config_changed"
    if is_noop:
        return "noop"
    if not size_ok and fault != "skip-size":
        return "config_too_large"
    if not rotate_ok and fault != "skip-backup":
        return "config_backup_failed"
    return "committed"


matrix(ATOMIC, "m145_atomic_edit_commit_guards", (
    "if (st && !(await validateParentDirectory(dir))) throw new ConfigWriteError(\"config_parent_invalid\");",
    "if (!sameFileVersion(st, await validateRegular(file))) throw new ConfigWriteError(\"config_changed\");",
    "if (Buffer.byteLength(decision.text, \"utf8\") > MAX_CONFIG_BYTES) throw new ConfigWriteError(\"config_too_large\");",
    "if (st) await rotateBackups(file);",
    "await writeTempRename(file, decision.text, mode);",
), observable_rows(
    computed_rows(bool_items(5), _atomic_edit_guards),
    _atomic_edit_guards,
    ("skip-parent", "skip-version", "skip-size", "skip-backup"),
), _atomic_edit_guards, ("skip-parent", "skip-version", "skip-size", "skip-backup"))


# ==============================================================================
# 2. configWrite/jsonConfig.ts (2 families, ~40 cases)
# ==============================================================================

def _json_parse_guard(state, fault):
    no_ctrl, under_depth, no_dup_key, consumed_all, is_object = state
    if not no_ctrl and fault != "skip-ctrl":
        return "invalid_json"
    if not under_depth and fault != "skip-depth":
        return "invalid_json"
    if not no_dup_key and fault != "skip-dup":
        return "invalid_json"
    if (not consumed_all or not is_object) and fault != "skip-root":
        return "invalid_json"
    return "parsed"


matrix(JSON_CFG, "m145_json_parse_jsonc_guards", (
    "if (depth > 128) this.fail();",
    "if (keys.has(key.value)) this.fail();",
    "function parseJsonc(text: string): ObjectNode {",
    "if (hasConfigControlChars(text)) throw new ConfigWriteError(\"invalid_json\");",
    "if (p.pos !== text.length || node.type !== \"object\") throw new ConfigWriteError(\"invalid_json\");",
), observable_rows(
    computed_rows(bool_items(5), _json_parse_guard),
    _json_parse_guard,
    ("skip-ctrl", "skip-depth", "skip-dup", "skip-root"),
), _json_parse_guard, ("skip-ctrl", "skip-depth", "skip-dup", "skip-root"))


def _json_upsert_key_safety(state, fault):
    serializable, safe_key, child_is_obj, post_valid = state
    if not serializable and fault != "skip-serializable":
        return "invalid_json_value"
    if not safe_key and fault != "skip-safe-key":
        return "invalid_json_key"
    if not child_is_obj and fault != "skip-shape":
        return "invalid_json_shape"
    if not post_valid and fault != "skip-recheck":
        return "invalid_json"
    return "updated"


matrix(JSON_CFG, "m145_json_safe_key_and_shape", (
    "const UNSAFE_JSON_KEYS = new Set([\"__proto__\", \"constructor\", \"prototype\"]);",
    "function assertSafeJsonKey(key: string): void {",
    "if (JSON.stringify(entry) === undefined) throw new ConfigWriteError(\"invalid_json_value\");",
    "if (child.value.type !== \"object\") throw new ConfigWriteError(\"invalid_json_shape\");",
    "function checked(text: string): string {",
), observable_rows(
    computed_rows(bool_items(4), _json_upsert_key_safety),
    _json_upsert_key_safety,
    ("skip-serializable", "skip-safe-key", "skip-shape", "skip-recheck"),
), _json_upsert_key_safety, ("skip-serializable", "skip-safe-key", "skip-shape", "skip-recheck"))


# ==============================================================================
# 3. configWrite/tomlConfig.ts (2 families, ~40 cases)
# ==============================================================================

def _toml_validate_guards(state, fault):
    has_eol, markers_ok, no_ctrl, no_dup_table, no_dup_key = state
    if not has_eol and fault != "skip-eol":
        return "toml_missing_final_newline"
    if not markers_ok and fault != "skip-markers":
        return "ambiguous_managed_markers"
    if not no_ctrl and fault != "skip-ctrl":
        return "invalid_toml_control"
    if not no_dup_table and fault != "skip-dup-table":
        return "duplicate_toml_table"
    if not no_dup_key and fault != "skip-dup-key":
        return "duplicate_toml_key"
    return "valid"


matrix(TOML_CFG, "m145_toml_validate_structure", (
    "if (text.length > 0 && !text.endsWith(\"\\n\") && !text.endsWith(\"\\r\")) throw new ConfigWriteError(\"toml_missing_final_newline\");",
    "validateMarkers(lines);",
    "throw new ConfigWriteError(\"invalid_toml_control\");",
    "if (prior) throw new ConfigWriteError(\"duplicate_toml_table\");",
    "if (keys.has(key)) throw new ConfigWriteError(\"duplicate_toml_key\");",
), observable_rows(
    computed_rows(bool_items(5), _toml_validate_guards),
    _toml_validate_guards,
    ("skip-eol", "skip-markers", "skip-ctrl", "skip-dup-table", "skip-dup-key"),
), _toml_validate_guards, ("skip-eol", "skip-markers", "skip-ctrl", "skip-dup-table", "skip-dup-key"))


def _toml_upsert_guards(state, fault):
    valid_name, fields_ok, no_nested, single_match = state
    if not valid_name and fault != "skip-name":
        return "invalid_server_name"
    if not fields_ok and fault != "skip-fields":
        return "toml_field_injection"
    if not no_nested and fault != "skip-nested":
        return "ambiguous_managed_markers"
    if not single_match and fault != "skip-multi":
        return "duplicate_toml_table"
    return "written"


matrix(TOML_CFG, "m145_toml_upsert_injection_and_markers", (
    "if (!/^[A-Za-z0-9_-]+$/.test(serverName)) throw new ConfigWriteError(\"invalid_server_name\");",
    "validateFields(fields);",
    "assertNoNestedTomlMarkers(lines);",
    "if (found.length > 1) throw new ConfigWriteError(\"duplicate_toml_table\");",
), observable_rows(
    computed_rows(bool_items(4), _toml_upsert_guards),
    _toml_upsert_guards,
    ("skip-name", "skip-fields", "skip-nested", "skip-multi"),
), _toml_upsert_guards, ("skip-name", "skip-fields", "skip-nested", "skip-multi"))


# ==============================================================================
# 4. configWrite/yamlConfig.ts (2 families, ~40 cases)
# ==============================================================================

def _yaml_validate_guards(state, fault):
    has_eol, single_doc, markers_ok, no_ctrl, no_ambiguous = state
    if not has_eol and fault != "skip-eol":
        return "yaml_missing_final_newline"
    if not single_doc and fault != "skip-doc":
        return "ambiguous_yaml_document"
    if not markers_ok and fault != "skip-markers":
        return "ambiguous_managed_markers"
    if not no_ctrl and fault != "skip-ctrl":
        return "invalid_yaml_control"
    if not no_ambiguous and fault != "skip-ambig":
        return "ambiguous_yaml"
    return "valid"


matrix(YAML_CFG, "m145_yaml_validate_guards", (
    "if (text.length > 0 && !text.endsWith(\"\\n\") && !text.endsWith(\"\\r\")) throw new ConfigWriteError(\"yaml_missing_final_newline\");",
    "throw new ConfigWriteError(\"ambiguous_yaml_document\");",
    "validateMarkers(lines);",
    "throw new ConfigWriteError(\"invalid_yaml_control\");",
    "throw new ConfigWriteError(\"ambiguous_yaml\");",
), observable_rows(
    computed_rows(bool_items(5), _yaml_validate_guards),
    _yaml_validate_guards,
    ("skip-eol", "skip-doc", "skip-markers", "skip-ctrl", "skip-ambig"),
), _yaml_validate_guards, ("skip-eol", "skip-doc", "skip-markers", "skip-ctrl", "skip-ambig"))


def _yaml_upsert_cleanup(state, fault):
    valid_root, valid_server, fields_ok, unique_server = state
    if not valid_root and fault != "skip-root":
        return "invalid_root_key"
    if not valid_server and fault != "skip-server":
        return "invalid_server_name"
    if not fields_ok and fault != "skip-fields":
        return "yaml_field_injection"
    if not unique_server and fault != "skip-unique":
        return "duplicate_yaml_key"
    return "applied"


matrix(YAML_CFG, "m145_yaml_upsert_validation", (
    "validateRootKey(rootKey);",
    "if (!/^[A-Za-z0-9_-]+$/.test(serverName)) throw new ConfigWriteError(\"invalid_server_name\");",
    "validateFields(fields);",
    "const found = findServer(lines, rootIndex, top.end, top.childIndent, serverName);",
), observable_rows(
    computed_rows(bool_items(4), _yaml_upsert_cleanup),
    _yaml_upsert_cleanup,
    ("skip-root", "skip-server", "skip-fields", "skip-unique"),
), _yaml_upsert_cleanup, ("skip-root", "skip-server", "skip-fields", "skip-unique"))


# ==============================================================================
# 5. connectors/actionSchemas.ts (2 families, ~48 cases)
# ==============================================================================

def _as_gmail_params(state, fault):
    is_obj, no_unknown, valid_to, valid_subject, valid_body = state
    if not is_obj and fault != "skip-obj":
        return "params_not_object"
    if not no_unknown and fault != "skip-unknown":
        return "unknown_key"
    if not valid_to and fault != "skip-to":
        return "to_invalid"
    if not valid_subject and fault != "skip-subject":
        return "subject_invalid"
    if not valid_body and fault != "skip-body":
        return "body_invalid"
    return "ok"


matrix(ACTION_SCHEMAS, "m145_as_gmail_send_params", (
    "export function validateGmailSendParams(params: unknown): ParamCheck {",
    "if (!ALLOWED.has(key)) return fail(\"unknown_key\");",
    "const to = checkEmailList(record.to, \"to\", 1);",
    "if (CONTROL_CHARS.test(record.subject)) return fail(\"subject_control_chars\");",
    "if (BODY_CONTROL_CHARS.test(record.body)) return fail(\"body_control_chars\");",
), observable_rows(
    computed_rows(bool_items(5), _as_gmail_params),
    _as_gmail_params,
    ("skip-obj", "skip-unknown", "skip-to", "skip-subject", "skip-body"),
), _as_gmail_params, ("skip-obj", "skip-unknown", "skip-to", "skip-subject", "skip-body"))


def _as_action_dispatch(state, fault):
    is_str, has_own, valid_account, no_dot_account = state
    if not is_str and fault != "skip-type":
        return "no_schema"
    if not has_own and fault != "skip-own":
        return "no_schema"
    if not valid_account and fault != "skip-acct-re":
        return "account_invalid"
    if not no_dot_account and fault != "skip-dot":
        return "account_invalid"
    return "validated"


matrix(ACTION_SCHEMAS, "m145_as_validate_action_and_account", (
    "if (typeof record.account !== \"string\" || !ACCOUNT_RE.test(record.account)) {",
    "if (record.account === \".\" || record.account === \"..\") return fail(\"account_invalid\");",
    "export function validateActionParams(action: string, params: unknown): ParamCheck {",
    "const normalizedAction = normalizeScope(action);",
    "if (!Object.hasOwn(SCHEMAS, normalizedAction)) return fail(\"no_schema\");",
), observable_rows(
    computed_rows(bool_items(4), _as_action_dispatch),
    _as_action_dispatch,
    ("skip-type", "skip-own", "skip-acct-re", "skip-dot"),
), _as_action_dispatch, ("skip-type", "skip-own", "skip-acct-re", "skip-dot"))


# ==============================================================================
# 6. connectors/gmailSend.ts (2 families, ~48 cases)
# ==============================================================================

def _gmail_exec_preconditions(state, fault):
    action_ok, params_ok, account_match, creds_ok, token_ok = state
    if not action_ok and fault != "skip-action":
        return "unsupported_action"
    if not params_ok and fault != "skip-params":
        return "invalid_params"
    if not account_match and fault != "skip-account":
        return "unknown_account"
    if not creds_ok and fault != "skip-creds":
        return "auth_required"
    if not token_ok and fault != "skip-token":
        return "auth_required"
    return "send_attempt"


matrix(GMAIL_SEND, "m145_gmail_execute_preconditions", (
    "if (action !== \"gmail.send\") return failed(\"unsupported_action\");",
    "const check = validateGmailSendParams(params);",
    "if (requestedAccount !== this.accountId) {",
    "if (!creds) return failed(\"auth_required\");",
    "if (!resolved) return failed(\"auth_required\");",
), observable_rows(
    computed_rows(bool_items(5), _gmail_exec_preconditions),
    _gmail_exec_preconditions,
    ("skip-action", "skip-params", "skip-account", "skip-creds", "skip-token"),
), _gmail_exec_preconditions, ("skip-action", "skip-params", "skip-account", "skip-creds", "skip-token"))


def _gmail_response_classify(state, fault):
    is_2xx, readable, has_id, is_4xx_reject = state
    if is_2xx:
        if not readable and fault != "ignore-unreadable":
            return "uncertain"
        if not has_id and fault != "ignore-missing-id":
            return "uncertain"
        return "executed"
    if is_4xx_reject and fault != "treat-4xx-uncertain":
        return "failed"
    return "uncertain"


matrix(GMAIL_SEND, "m145_gmail_response_outcome_classification", (
    "if (res.status >= 200 && res.status < 300) {",
    "return uncertain(\"unreadable_response\");",
    "if (!messageId) return uncertain(\"missing_message_id\");",
    "if (res.status === 400 || res.status === 401 || res.status === 403) {",
    "return uncertain(`gmail_status_${res.status}`);",
), observable_rows(
    computed_rows(bool_items(4), _gmail_response_classify),
    _gmail_response_classify,
    ("ignore-unreadable", "ignore-missing-id", "treat-4xx-uncertain"),
), _gmail_response_classify, ("ignore-unreadable", "ignore-missing-id", "treat-4xx-uncertain"))


# ==============================================================================
# 7. connectors/googleCalendar.ts (2 families, ~40 cases)
# ==============================================================================

def _gcal_response_guard(state, fault):
    scope_ok, range_ok, has_primary, no_errors, within_slots = state
    if not scope_ok and fault != "skip-scope":
        return "throw_scope"
    if not range_ok and fault != "skip-range":
        return "throw_range"
    if not has_primary and fault != "skip-primary":
        return "throw_unknown"
    if not no_errors and fault != "skip-errors":
        return "throw_unknown"
    if not within_slots and fault != "skip-slots":
        return "throw_too_large"
    return "parse_slots"


matrix(GCAL, "m145_gcal_freebusy_response_guards", (
    "if (scope !== \"calendar.free_busy\") {",
    "if (!isDateRange(constraints)) throw new Error(\"Invalid calendar date constraints\");",
    "const hasOwnPrimary = Boolean(",
    "if (!hasOwnPrimary) throw new Error(\"Google Calendar query failed; availability is unknown\");",
    "if (calendar.busy.length > MAX_BUSY_SLOTS) {",
), observable_rows(
    computed_rows(bool_items(5), _gcal_response_guard),
    _gcal_response_guard,
    ("skip-scope", "skip-range", "skip-primary", "skip-errors", "skip-slots"),
), _gcal_response_guard, ("skip-scope", "skip-range", "skip-primary", "skip-errors", "skip-slots"), gap=3200)


def _gcal_slot_order(state, fault):
    valid_start, valid_end, end_gt_start = state
    if (not valid_start or not valid_end) and fault != "skip-valid":
        return "malformed"
    if not end_gt_start and fault != "skip-order":
        return "malformed"
    return "iso_slot"


matrix(GCAL, "m145_gcal_busy_slot_bounds", (
    "if (!validBusyInstant(b?.start) || !validBusyInstant(b?.end)) {",
    "const startMs = busyInstantMs(b.start);",
    "const endMs = busyInstantMs(b.end);",
    "if (endMs <= startMs) throw new Error(\"Google Calendar busy slot is malformed\");",
), observable_rows(
    computed_rows(bool_items(3), _gcal_slot_order),
    _gcal_slot_order,
    ("skip-valid", "skip-order"),
), _gcal_slot_order, ("skip-valid", "skip-order"))


# ==============================================================================
# 8. connectors/redact.ts (2 families, ~24 cases)
# ==============================================================================

def _redact_pipeline(state, fault):
    has_text, has_userinfo, has_auth_scheme, has_extended = state
    if not has_text:
        return "empty"
    if has_userinfo and fault != "skip-userinfo":
        return "redacted_userinfo"
    if has_auth_scheme and fault != "skip-auth-scheme":
        return "redacted_auth"
    if has_extended and fault != "skip-extended":
        return "redacted_extended"
    return "sanitized"


matrix(REDACT, "m145_redact_secret_pipeline", (
    "const URL_USERINFO_REGEX =",
    "const AUTH_SCHEME_ASSIGNMENT_REGEX =",
    "export function redactSecrets(text: string): string {",
    "return redactExtendedSecrets(redacted);",
    "const EXTENDED_API_TOKEN_REGEX =",
), observable_rows(
    computed_rows(bool_items(4), _redact_pipeline),
    _redact_pipeline,
    ("skip-userinfo", "skip-auth-scheme", "skip-extended"),
), _redact_pipeline, ("skip-userinfo", "skip-auth-scheme", "skip-extended"))


def _redact_excerpt_utf16(state, fault):
    non_empty, finite_max, fits_max, splits_surrogate = state
    if not non_empty:
        return "empty"
    if not finite_max and fault != "ignore-nonfinite":
        return "zero_len"
    if fits_max:
        return "full"
    if splits_surrogate and fault != "cut-surrogate":
        return "backed_off"
    return "truncated"


matrix(REDACT, "m145_redact_excerpt_utf16_boundary", (
    "function safeUtf16End(text: string, end: number): number {",
    "if (last >= 0xd800 && last <= 0xdbff && next >= 0xdc00 && next <= 0xdfff) return end - 1;",
    "export function excerpt(text: string, max: number): string {",
    "max = Number.isFinite(max) ? Math.max(0, Math.floor(max)) : 0;",
    "const end = safeUtf16End(sanitized, sliceLen);",
), observable_rows(
    computed_rows(bool_items(4), _redact_excerpt_utf16),
    _redact_excerpt_utf16,
    ("ignore-nonfinite", "cut-surrogate"),
), _redact_excerpt_utf16, ("ignore-nonfinite", "cut-surrogate"))


# ==============================================================================
# 9. connectors/registry.ts (1 family, ~32 cases)
# ==============================================================================

def _registry_find(state, fault):
    is_array, scope_valid, acct_type_ok, acct_specified, acct_matches = state
    if not is_array and fault != "skip-array":
        return "null"
    if not scope_valid and fault != "skip-scope":
        return "null"
    if not acct_type_ok and fault != "skip-acct-type":
        return "null"
    if not acct_specified:
        return "bound_mismatch" if (acct_matches and fault == "allow-bound-for-unbound") else "unbound_ok"
    if acct_matches:
        return "exact_match"
    return "mismatch_null" if fault != "allow-wrong-account" else "wrong_match"


matrix(REGISTRY, "m145_registry_exact_account_routing", (
    "export function findConnector(",
    "if (!Array.isArray(connectors) || typeof scope !== \"string\") return null;",
    "if (accountId !== undefined && typeof accountId !== \"string\") return null;",
    "if (!scope.trim()) return null;",
    "if (accountId !== undefined && !accountId.trim()) return null;",
    "if (c.accountId === accountId) return c;",
), observable_rows(
    computed_rows(bool_items(5), _registry_find),
    _registry_find,
    ("skip-array", "skip-scope", "skip-acct-type", "allow-bound-for-unbound", "allow-wrong-account"),
), _registry_find, ("skip-array", "skip-scope", "skip-acct-type", "allow-bound-for-unbound", "allow-wrong-account"))


# ==============================================================================
# 10. diagnostics.ts (2 families, ~32 cases)
# ==============================================================================

def _diag_redact_value(state, fault):
    is_error, within_depth, is_private_key, is_sensitive_key = state
    if not within_depth and fault != "skip-depth":
        return "truncated"
    if is_error:
        return "redacted_error"
    if is_private_key and fault != "skip-private":
        return "redacted_field"
    if is_sensitive_key and fault != "skip-sensitive":
        return "redacted_field"
    return "redacted_value"


matrix(DIAGNOSTICS, "m145_diag_redact_value_depth_and_keys", (
    "const MAX_FIELD_CHARS = 1200;",
    "function emptyDict(): Record<string, unknown> { return Object.create(null); }",
    "if (depth >= 3) return \"[truncated]\";",
    "if (PRIVATE_FIELD_RE.test(key)) {",
    "out[key] = SENSITIVE_KEY_RE.test(key) ? \"[redacted]\" : redactValue(item, env, depth + 1);",
), observable_rows(
    computed_rows(bool_items(4), _diag_redact_value),
    _diag_redact_value,
    ("skip-depth", "skip-private", "skip-sensitive"),
), _diag_redact_value, ("skip-depth", "skip-private", "skip-sensitive"), gap=1200)


def _diag_cookie_and_auth(state, fault):
    is_str, has_db_url, has_cookie, has_basic = state
    if not is_str and fault != "skip-str":
        return "empty"
    if has_db_url and fault != "skip-db":
        return "redacted_db"
    if has_cookie and fault != "skip-cookie":
        return "redacted_cookie"
    if has_basic and fault != "skip-basic":
        return "redacted_basic"
    return "cleaned"


matrix(DIAGNOSTICS, "m145_diag_cookie_basic_and_db_redaction", (
    "out = redactDbUrls(out);",
    "return cleanDiagnosticControlText(out);",
    "export function diagnosticLogPath(env: NodeJS.ProcessEnv = process.env): string | null {",
    "function redactDbUrls(text: string): string {",
), observable_rows(
    computed_rows(bool_items(4), _diag_cookie_and_auth),
    _diag_cookie_and_auth,
    ("skip-str", "skip-db", "skip-cookie", "skip-basic"),
), _diag_cookie_and_auth, ("skip-str", "skip-db", "skip-cookie", "skip-basic"), gap=4800)


# ==============================================================================
# 11. engines/httpEngines.ts (2 families, ~40 cases)
# ==============================================================================

def _http_openai_guards(state, fault):
    base_is_str, key_valid, url_allowed, res_ok, has_own_content = state
    if not base_is_str and fault != "skip-base-type":
        return "throw_url"
    if not key_valid and fault != "skip-key":
        return "throw_key"
    if not url_allowed and fault != "skip-url":
        return "throw_url"
    if not res_ok and fault != "skip-ok":
        return "throw_status"
    if not has_own_content and fault != "skip-own":
        return "throw_missing_content"
    return "truncated_reply"


matrix(HTTP_ENGINES, "m145_http_openai_engine_guards", (
    "function hasOwnOpenAiContent(data: unknown): boolean {",
    "function validOpenAiApiKey(apiKey: unknown): boolean {",
    "if (!isAllowedOpenAiBaseUrl(base)) {",
    "redirect: \"error\",",
    "checkOpenAiContent(data, res.status);",
), observable_rows(
    computed_rows(bool_items(5), _http_openai_guards),
    _http_openai_guards,
    ("skip-base-type", "skip-key", "skip-url", "skip-ok", "skip-own"),
), _http_openai_guards, ("skip-base-type", "skip-key", "skip-url", "skip-ok", "skip-own"))


def _http_webhook_guards(state, fault):
    str_cfg, url_allowed, res_ok, has_own_text = state
    if not str_cfg and fault != "skip-cfg":
        return "throw_cfg"
    if not url_allowed and fault != "skip-url":
        return "throw_url"
    if not res_ok and fault != "skip-ok":
        return "throw_status"
    if not has_own_text and fault != "skip-own":
        return "throw_missing_text"
    return "signed_reply"


matrix(HTTP_ENGINES, "m145_http_webhook_engine_guards", (
    "function hasOwnWebhookText(data: unknown): boolean {",
    "function assertWebhookStrings(config: HttpConfig<\"webhook\">): void {",
    "if (!isAllowedHttpsOrLoopbackHttpUrl(config.url)) {",
    "const signature = createHmac(\"sha256\", config.secret).update(body).digest(\"hex\");",
    "if (!hasOwnWebhookText(data) || !data || typeof data.text !== \"string\") {",
), observable_rows(
    computed_rows(bool_items(4), _http_webhook_guards),
    _http_webhook_guards,
    ("skip-cfg", "skip-url", "skip-ok", "skip-own"),
), _http_webhook_guards, ("skip-cfg", "skip-url", "skip-ok", "skip-own"), gap=3600)


# ==============================================================================
# 12. engines/httpUrlPolicy.ts (1 family, ~32 cases)
# ==============================================================================

def _http_url_policy(state, fault):
    no_userinfo, no_ctrl_bs, not_metadata, is_https, is_loopback_http = state
    if not no_userinfo and fault != "allow-userinfo":
        return False
    if not no_ctrl_bs and fault != "allow-ctrl":
        return False
    if not not_metadata and fault != "allow-metadata":
        return False
    if is_https:
        return True
    if is_loopback_http and fault != "deny-loopback":
        return True
    return False


matrix(HTTP_URL_POLICY, "m145_http_url_policy_ssrf_and_scheme", (
    "if (authority.includes(\"@\") || /[\\x00-\\x1F\\x7F]/.test(authority)) return false;",
    "if (/[\\r\\n\\t]/.test(trimmed) || authority.includes(\"\\\\\")) return false;",
    "if (!parsed.hostname || parsed.username || parsed.password) return false;",
    "if (isMetadataHost(parsed.hostname)) return false;",
    "if (parsed.protocol === \"http:\") return LOOPBACK_HTTP_RE.test(trimmed);",
), observable_rows(
    computed_rows(bool_items(5), _http_url_policy),
    _http_url_policy,
    ("allow-userinfo", "allow-ctrl", "allow-metadata", "deny-loopback"),
), _http_url_policy, ("allow-userinfo", "allow-ctrl", "allow-metadata", "deny-loopback"))


# ==============================================================================
# 13. helper/hubClient.ts (3 families, ~64 cases)
# ==============================================================================

def _hub_lease_verify(state, fault):
    is_revoked, finite_time, not_future, not_expired, extends_deadline = state
    if is_revoked and fault != "revive-revoked":
        return "revoked"
    if not finite_time and fault != "allow-nonfinite":
        return "ignored"
    if not not_future and fault != "allow-future":
        return "ignored"
    if not not_expired and fault != "allow-expired":
        return "ignored"
    if not extends_deadline and fault != "allow-regress":
        return "unchanged"
    return "online"


matrix(HUB_CLIENT, "m145_hub_seat_lease_monotonic", (
    "export const SEAT_LEASE_MS = 45_000;",
    "if (state === \"revoked\") return;",
    "if (!Number.isFinite(verifiedAt) || !Number.isFinite(current)) return;",
    "if (state === \"revoked\" || verifiedAt > current || verifiedAt + SEAT_LEASE_MS <= current) return;",
    "if (verifiedAt + SEAT_LEASE_MS <= deadline) return;",
), observable_rows(
    computed_rows(bool_items(5), _hub_lease_verify),
    _hub_lease_verify,
    ("revive-revoked", "allow-nonfinite", "allow-future", "allow-expired", "allow-regress"),
), _hub_lease_verify, ("revive-revoked", "allow-nonfinite", "allow-future", "allow-expired", "allow-regress"))


def _hub_wire_bounds(state, fault):
    valid_seat_id, valid_token, valid_addrs, valid_version = state
    if not valid_seat_id and fault != "skip-seat-id":
        return "null"
    if not valid_token and fault != "skip-token":
        return "null"
    if not valid_addrs and fault != "skip-addrs":
        return "null"
    if not valid_version and fault != "skip-version":
        return "null"
    return "valid_wire"


matrix(HUB_CLIENT, "m145_hub_wire_schema_bounds", (
    "const SEAT_ID_WIRE_RE = /^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/;",
    "const XMTP_ADDRESS_WIRE_RE = /^0x[0-9a-fA-F]{40}$/;",
    "function validSeatIdList(value: unknown): value is string[] {",
    "if (!boundedWireString(helperId, 256) || !boundedWireString(helperToken, 4096) ||",
    "if (!isRecord(value) || !Number.isSafeInteger(value.accepted) || !Number.isSafeInteger(value.duplicates)) return null;",
), observable_rows(
    computed_rows(bool_items(4), _hub_wire_bounds),
    _hub_wire_bounds,
    ("skip-seat-id", "skip-token", "skip-addrs", "skip-version"),
), _hub_wire_bounds, ("skip-seat-id", "skip-token", "skip-addrs", "skip-version"), gap=4800)


def _hub_call_auth(state, fault):
    authed, has_token, clean_token, res_ok, is_hb_revoke = state
    if authed:
        if not has_token and fault != "skip-missing-token":
            return "hub_401"
        if not clean_token and fault != "skip-ctrl-token":
            return "hub_401"
    if not res_ok:
        if is_hb_revoke and fault != "skip-revoke-flag":
            return "hub_error_revoked"
        return "hub_error"
    return "validated_response"


matrix(HUB_CLIENT, "m145_hub_call_auth_and_revocation", (
    "if (!helperToken) throw new HubError(401, `hub request failed: ${method} ${apiPath} not paired`);",
    "if (typeof helperToken !== \"string\" || /[\\x00-\\x1f\\x7f]/.test(helperToken)) {",
    "const revocationBodyExpected = apiPath === \"/api/v1/helpers/me/heartbeat\" &&",
    "const revoked = revocationBodyExpected && explicitRevocation(res.status, errorBody);",
    "throw new HubError(res.status, `hub request failed: ${method} ${apiPath} -> ${res.status}`, revoked);",
), observable_rows(
    computed_rows(bool_items(5), _hub_call_auth),
    _hub_call_auth,
    ("skip-missing-token", "skip-ctrl-token", "skip-revoke-flag"),
), _hub_call_auth, ("skip-missing-token", "skip-ctrl-token", "skip-revoke-flag"))


# ==============================================================================
# 14. helper/pairingInstall.ts (2 families, ~40 cases)
# ==============================================================================

def _pi_device_label(state, fault):
    is_str, non_empty, under_max, no_ctrl, has_visible = state
    if not is_str and fault != "skip-str":
        return "undefined"
    if not non_empty and fault != "skip-empty":
        return "undefined"
    if not under_max and fault != "skip-max":
        return "undefined"
    if not no_ctrl and fault != "skip-ctrl":
        return "undefined"
    if not has_visible and fault != "skip-visible":
        return "undefined"
    return "label"


matrix(PAIRING_INSTALL, "m145_pi_device_label_validation", (
    "export function validateDeviceLabel(raw: unknown): string | undefined {",
    "if ([...trimmed].length > MAX_DEVICE_LABEL_CHARS) return undefined;",
    "if (hasUnicodeControlText(trimmed, { allowJoiners: true })) return undefined;",
    "if (visible.replace(/\\p{Default_Ignorable_Code_Point}/gu, \"\").length === 0) return undefined;",
), observable_rows(
    computed_rows(bool_items(5), _pi_device_label),
    _pi_device_label,
    ("skip-str", "skip-empty", "skip-max", "skip-ctrl", "skip-visible"),
), _pi_device_label, ("skip-str", "skip-empty", "skip-max", "skip-ctrl", "skip-visible"))


def _pi_artifact_hash(state, fault):
    is_dir_safe, is_file_safe, size_ok, exact_read = state
    if not is_dir_safe and fault != "skip-dir":
        return "null"
    if not is_file_safe and fault != "skip-file":
        return "skip"
    if not size_ok and fault != "skip-size":
        return "unsafe"
    if not exact_read and fault != "skip-exact":
        return "changed"
    return "meta"


matrix(PAIRING_INSTALL, "m145_pi_install_artifact_integrity", (
    "if (!dirInfo.isDirectory() || dirInfo.isSymbolicLink()) return null;",
    "if (!info.isFile() || info.size <= 0 || info.size > maxBytes) throw new Error(\"install_artifact_unsafe\");",
    "if (offset !== info.size) throw new Error(\"install_artifact_changed\");",
    "if (extra.bytesRead !== 0) throw new Error(\"install_artifact_changed\");",
), observable_rows(
    computed_rows(bool_items(4), _pi_artifact_hash),
    _pi_artifact_hash,
    ("skip-dir", "skip-file", "skip-size", "skip-exact"),
), _pi_artifact_hash, ("skip-dir", "skip-file", "skip-size", "skip-exact"), gap=3000)


# ==============================================================================
# 15. policy.ts (2 families, ~40 cases)
# ==============================================================================

def _policy_normalize(state, fault):
    valid_addr, not_dup, finite_days, under_one, over_max = state
    if not valid_addr and fault != "skip-addr":
        return "skip"
    if not not_dup and fault != "skip-dup":
        return "dropped_ambiguous"
    if not finite_days:
        return "default_14"
    if under_one and fault != "bounce-to-14":
        return "clamp_1"
    if over_max and fault != "allow-over-31":
        return "default_14"
    return "normalized"


matrix(POLICY, "m145_policy_normalize_allow_and_days", (
    "if (!/^0x[0-9a-f]{40}$/.test(actor)) continue;",
    "if (seen.has(actor)) {",
    "delete allow[actor];",
    "const max_range_days = !Number.isFinite(days) ? 14 : days < 1 ? 1 : days <= 31 ? Math.max(1, Math.floor(days)) : 14;",
), observable_rows(
    computed_rows(bool_items(5), _policy_normalize),
    _policy_normalize,
    ("skip-addr", "skip-dup", "bounce-to-14", "allow-over-31"),
), _policy_normalize, ("skip-addr", "skip-dup", "bounce-to-14", "allow-over-31"))


def _policy_constraints(state, fault):
    known_scope, safe_days, valid_dates, within_range = state
    if not known_scope and fault != "skip-scope":
        return "out_of_scope"
    if not safe_days and fault != "skip-days":
        return "out_of_scope"
    if not valid_dates and fault != "skip-dates":
        return "out_of_scope"
    if not within_range and fault != "skip-range":
        return "out_of_scope"
    return "ok"


matrix(POLICY, "m145_policy_scope_constraints", (
    "if (!known) return denied;",
    "if (!Number.isSafeInteger(policy.max_range_days) || policy.max_range_days < 1 || policy.max_range_days > 31) return denied;",
    "if (from === null || to === null || to < from) return denied;",
    "if (days > policy.max_range_days) return denied;",
), observable_rows(
    computed_rows(bool_items(4), _policy_constraints),
    _policy_constraints,
    ("skip-scope", "skip-days", "skip-dates", "skip-range"),
), _policy_constraints, ("skip-scope", "skip-days", "skip-dates", "skip-range"))


# ==============================================================================
# 16. senderPolicy.ts (2 families, ~48 cases)
# ==============================================================================

def _sp_cache_roster(state, fault):
    epoch_match, version_match, non_empty, ttl_ok = state
    if not epoch_match and fault != "skip-epoch":
        return "discarded"
    if not version_match and fault != "skip-version":
        return "discarded"
    if not non_empty and fault != "cache-empty":
        return "not_cached"
    if not ttl_ok and fault != "skip-ttl":
        return "expired"
    return "cached"


matrix(SENDER_POLICY, "m145_sp_group_member_cache_epoch", (
    "if (entry && performance.now() >= (this.rosterExpiry.get(entry.members) ?? 0)) {",
    "this.invalidations.set(groupId, ++this.nextEpoch);",
    "if (this.epoch(key) === gen) {",
    "if (this.refreshVersions.get(key) === version && members.size > 0) {",
    "this.rosterExpiry.set(members, performance.now() + this.ttlMs);",
), observable_rows(
    computed_rows(bool_items(4), _sp_cache_roster),
    _sp_cache_roster,
    ("skip-epoch", "skip-version", "cache-empty", "skip-ttl"),
), _sp_cache_roster, ("skip-epoch", "skip-version", "cache-empty", "skip-ttl"), gap=3200)


def _sp_sender_auth(state, fault):
    valid_eth, is_group, explicit_allow, allow_group, present_now, epoch_stable = state
    if not valid_eth and fault != "skip-eth":
        return False
    if not is_group:
        return explicit_allow
    if not explicit_allow and not allow_group and fault != "allow-stranger":
        return False
    if not present_now and fault != "skip-present":
        return False
    if not epoch_stable and fault != "skip-epoch":
        return False
    return True


matrix(SENDER_POLICY, "m145_sp_is_sender_authorized", (
    "if (typeof input.isGroup !== \"boolean\") return false;",
    "if (!/^0x[0-9a-f]{40}$/.test(sender)) return false;",
    "const wasRevoked = deps.revoked.has(sender, conversationId);",
    "const present = await deps.groupMembers.allows(sender, input.conversation, { forceRefresh: wasRevoked });",
    "if (deps.groupMembers.epoch(conversationId) !== epochBefore) return false;",
), observable_rows(
    computed_rows(bool_items(6), _sp_sender_auth),
    _sp_sender_auth,
    ("skip-eth", "allow-stranger", "skip-present", "skip-epoch"),
), _sp_sender_auth, ("skip-eth", "allow-stranger", "skip-present", "skip-epoch"))


# ==============================================================================
# 17. turnPolicy.ts (2 families, ~28 cases)
# ==============================================================================

def _tp_decide_reply(state, fault):
    has_self, direct_mention, broadcast_mention, safe_turn, turn_match = state
    if has_self and direct_mention and fault != "skip-direct":
        return "mentioned"
    if broadcast_mention and fault != "skip-broadcast":
        return "mentioned"
    if not has_self:
        return "not_this_turn"
    if safe_turn and turn_match and fault != "skip-turn":
        return "turn"
    return "not_this_turn"


matrix(TURN_POLICY, "m145_tp_decide_reply_priority", (
    "if (trimmedSelf.length > 0 && isSelfDirectlyMentioned(text, trimmedSelf, participants, peerNames)) {",
    "if (hasBroadcastMention(text)) {",
    "if (participants.length > 0 && Number.isSafeInteger(turnIndex) && turnIndex >= 0) {",
    "const hit = matchTrimmedTurn(participants[safeTurnIndex % participants.length], trimmedSelf);",
), observable_rows(
    computed_rows(bool_items(5), _tp_decide_reply),
    _tp_decide_reply,
    ("skip-direct", "skip-broadcast", "skip-turn"),
), _tp_decide_reply, ("skip-direct", "skip-broadcast", "skip-turn"))


def _tp_match_trimmed_turn(state, fault):
    is_str, trimmed_match, exact_match = state
    if not is_str and fault != "skip-type":
        return "not_this_turn"
    if trimmed_match and fault != "skip-trim":
        return "turn"
    if exact_match and fault != "skip-exact":
        return "turn"
    return "none"


matrix(TURN_POLICY, "m145_tp_match_trimmed_turn", (
    "function matchTrimmedTurn(raw: unknown, trimmedSelf: string): TurnDecision | null {",
    "if (typeof raw !== \"string\") return { reply: false, reason: \"not_this_turn\" };",
    "return raw.trim().toLowerCase() === trimmedSelf.toLowerCase() ? { reply: true, reason: \"turn\" } : null;",
    "function cleanTurnNames(self: string, participants: unknown[], peers?: unknown[]): string[] {",
), observable_rows(
    computed_rows(bool_items(3), _tp_match_trimmed_turn),
    _tp_match_trimmed_turn,
    ("skip-type", "skip-trim", "skip-exact"),
), _tp_match_trimmed_turn, ("skip-type", "skip-trim", "skip-exact"))


# ==============================================================================
# 18. workstreamHeartbeat.ts (2 families, ~44 cases)
# ==============================================================================

def _wsh_normalize_text(state, fault):
    is_str, has_visible, no_secret, no_secret_after_trunc = state
    if not is_str and fault != "skip-str":
        return "null"
    if not has_visible and fault != "skip-visible":
        return "null"
    if not no_secret and fault != "skip-secret":
        return "null"
    if not no_secret_after_trunc and fault != "skip-post-trunc":
        return "null"
    return "cleaned"


matrix(WS_HEARTBEAT, "m145_wsh_normalize_heartbeat_text", (
    "export function normalizeHeartbeatText(value: unknown, maxLength = 120): string | null {",
    "if (!visible) return null;",
    "if (containsHeartbeatSecretLikeText(cleaned)) return null;",
    "const bounded = truncateCodePoints(cleaned, maxLength);",
    "return containsHeartbeatSecretLikeText(bounded) ? null : bounded;",
), observable_rows(
    computed_rows(bool_items(4), _wsh_normalize_text),
    _wsh_normalize_text,
    ("skip-str", "skip-visible", "skip-secret", "skip-post-trunc"),
), _wsh_normalize_text, ("skip-str", "skip-visible", "skip-secret", "skip-post-trunc"))


def _wsh_build_payload(state, fault):
    safe_seat, valid_event, valid_epoch, valid_seq, has_artifact = state
    if not safe_seat and fault != "skip-seat":
        return "null"
    if not valid_event and fault != "skip-event":
        return "null"
    if (not valid_epoch or not valid_seq) and fault != "skip-order":
        return "null"
    if has_artifact:
        return "payload_with_artifact"
    return "payload_no_artifact"


matrix(WS_HEARTBEAT, "m145_wsh_build_heartbeat_payload", (
    "export function buildWorkstreamHeartbeat(input: {",
    "if (!isSafeIdentifier(input.seatId)) return null;",
    "const event = parseWorkstreamEvent(input.event);",
    "if (!isPositiveInteger(input.epoch) || !isPositiveInteger(input.seq)) return null;",
    "artifact_ref: event.artifact === undefined ? null : sanitizeWorkstreamArtifactRef(event.artifact),",
), observable_rows(
    computed_rows(bool_items(5), _wsh_build_payload),
    _wsh_build_payload,
    ("skip-seat", "skip-event", "skip-order"),
), _wsh_build_payload, ("skip-seat", "skip-event", "skip-order"))


# ==============================================================================
# 19. Additional deep Wave 193D security & lifecycle invariants (+~200 cases)
# ==============================================================================

def _atomic_ancestor_no_symlink(state, fault):
    inside_root, rel_nonempty, not_escape, ancestor_symlink, ancestor_dir = state
    if not inside_root:
        return "outside_noop"
    if (not rel_nonempty or not not_escape) and fault != "skip-escape":
        return "unsafe_config_path"
    if ancestor_symlink and fault != "allow-ancestor-symlink":
        return "config_symlink_rejected"
    if not ancestor_dir and fault != "allow-non-dir-ancestor":
        return "config_parent_invalid"
    return "safe_ancestors"


matrix(ATOMIC, "m145_atomic_assert_no_symlink_within", (
    "export async function assertNoSymlinkWithin(rootDir: string, file: string): Promise<void> {",
    "if (!rel || rel.startsWith(\"..\") || path.isAbsolute(rel)) throw new ConfigWriteError(\"unsafe_config_path\");",
    "if (st.isSymbolicLink()) throw new ConfigWriteError(\"config_symlink_rejected\");",
    "if (!st.isDirectory()) throw new ConfigWriteError(\"config_parent_invalid\");",
), observable_rows(
    computed_rows(bool_items(5), _atomic_ancestor_no_symlink),
    _atomic_ancestor_no_symlink,
    ("skip-escape", "allow-ancestor-symlink", "allow-non-dir-ancestor"),
), _atomic_ancestor_no_symlink, ("skip-escape", "allow-ancestor-symlink", "allow-non-dir-ancestor"))


def _atomic_backup_entry_safe(state, fault):
    exists, is_symlink, is_file, nlink_one, within_cap = state
    if not exists:
        return "absent"
    if is_symlink and fault != "allow-backup-symlink":
        return "config_backup_failed"
    if not is_file and fault != "allow-backup-nonfile":
        return "config_backup_failed"
    if not nlink_one and fault != "allow-backup-hardlink":
        return "config_backup_failed"
    if not within_cap and fault != "allow-backup-oversize":
        return "config_backup_failed"
    return "safe_backup"


matrix(ATOMIC, "m145_atomic_backup_entry_safety", (
    "async function backupEntryIsSafe(file: string): Promise<boolean> {",
    "if (err?.code === \"ENOENT\") return false;",
    "if (st.isSymbolicLink() || !st.isFile() || st.nlink !== 1 || st.size > MAX_CONFIG_BYTES) {",
    "throw new ConfigWriteError(\"config_backup_failed\");",
), observable_rows(
    computed_rows(bool_items(5), _atomic_backup_entry_safe),
    _atomic_backup_entry_safe,
    ("allow-backup-symlink", "allow-backup-nonfile", "allow-backup-hardlink", "allow-backup-oversize"),
), _atomic_backup_entry_safe, ("allow-backup-symlink", "allow-backup-nonfile", "allow-backup-hardlink", "allow-backup-oversize"))


def _json_remove_guards(state, fault):
    has_text, valid_root, path_exists, child_is_obj, prop_found = state
    if not has_text:
        return "empty"
    if not valid_root and fault != "skip-parse":
        return "invalid_json"
    if not path_exists:
        return "unchanged"
    if not child_is_obj and fault != "skip-shape":
        return "invalid_json_shape"
    if not prop_found:
        return "unchanged"
    return "removed"


matrix(JSON_CFG, "m145_json_remove_server_guards", (
    "export function removeJsonServer(current: string | null, serverPath: readonly string[], serverName: string): string {",
    "const root = parseJsonc(current);",
    "if (child.value.type !== \"object\") throw new ConfigWriteError(\"invalid_json_shape\");",
    "const index = obj.properties.findIndex((p) => p.key === serverName);",
), observable_rows(
    computed_rows(bool_items(5), _json_remove_guards),
    _json_remove_guards,
    ("skip-parse", "skip-shape"),
), _json_remove_guards, ("skip-parse", "skip-shape"))


def _toml_value_shape(state, fault):
    non_empty, valid_start, balanced_quote, balanced_brackets, no_trailing = state
    if not non_empty and fault != "skip-empty":
        return "invalid_toml"
    if not valid_start and fault != "skip-start":
        return "invalid_toml"
    if not balanced_quote and fault != "skip-quote":
        return "invalid_toml"
    if not balanced_brackets and fault != "skip-brackets":
        return "invalid_toml"
    if not no_trailing and fault != "skip-trailing":
        return "invalid_toml"
    return "valid_value"


matrix(TOML_CFG, "m145_toml_validate_value_shape", (
    "function validateValueShape(line: string): void {",
    "if (!value) throw new ConfigWriteError(\"invalid_toml\");",
    "if (!/^[0-9+\\-[{\"'tfni]/.test(value)) throw new ConfigWriteError(\"invalid_toml\");",
    "if (expectEnd) {",
    "if (quote || escaped || squareDepth !== 0 || curlyDepth !== 0) throw new ConfigWriteError(\"invalid_toml\");",
), observable_rows(
    computed_rows(bool_items(5), _toml_value_shape),
    _toml_value_shape,
    ("skip-empty", "skip-start", "skip-quote", "skip-brackets", "skip-trailing"),
), _toml_value_shape, ("skip-empty", "skip-start", "skip-quote", "skip-brackets", "skip-trailing"))


def _yaml_marker_stack(state, fault):
    is_malformed, is_begin, dup_open, top_matches, stack_empty_end = state
    if is_malformed and fault != "allow-malformed":
        return "ambiguous_managed_markers"
    if is_begin:
        if dup_open and fault != "allow-dup-open":
            return "ambiguous_managed_markers"
        return "pushed"
    if not top_matches and fault != "allow-mismatch":
        return "ambiguous_managed_markers"
    if not stack_empty_end and fault != "allow-unclosed":
        return "ambiguous_managed_markers"
    return "closed"


matrix(YAML_CFG, "m145_yaml_validate_marker_stack", (
    "function validateMarkers(lines: readonly Line[]): void {",
    "if (marker === \"malformed\") throw new ConfigWriteError(\"ambiguous_managed_markers\");",
    "if (stack.some((open) => open.family === marker.family && open.name === marker.name)) {",
    "if (!open || open.family !== marker.family || open.name !== marker.name) throw new ConfigWriteError(\"ambiguous_managed_markers\");",
    "if (stack.length) throw new ConfigWriteError(\"ambiguous_managed_markers\");",
), observable_rows(
    computed_rows(bool_items(5), _yaml_marker_stack),
    _yaml_marker_stack,
    ("allow-malformed", "allow-dup-open", "allow-mismatch", "allow-unclosed"),
), _yaml_marker_stack, ("allow-malformed", "allow-dup-open", "allow-mismatch", "allow-unclosed"))


def _gmail_401_refresh_once(state, fault):
    got_401, already_refreshed, can_refresh, retry_401 = state
    if not got_401:
        return "non_401"
    if already_refreshed and fault != "retry-after-refresh":
        return "auth_required"
    if not can_refresh and fault != "skip-refresh-check":
        return "auth_required"
    if retry_401 and fault != "ignore-retry-401":
        return "auth_required"
    return "refreshed_response"


matrix(GMAIL_SEND, "m145_gmail_401_single_refresh", (
    "if (res.status === 401) {",
    "if (didRefresh) return failed(\"auth_required\");",
    "const refreshed = await this.refreshAccessToken(creds);",
    "if (!refreshed) return failed(\"auth_required\");",
    "if (res.status === 401) {",
), observable_rows(
    computed_rows(bool_items(4), _gmail_401_refresh_once),
    _gmail_401_refresh_once,
    ("retry-after-refresh", "skip-refresh-check", "ignore-retry-401"),
), _gmail_401_refresh_once, ("retry-after-refresh", "skip-refresh-check", "ignore-retry-401"))


def _gmail_account_id_validation(state, fault):
    is_defined, is_str, is_trimmed, not_dot, no_sep_or_ctrl = state
    if not is_defined:
        return "undefined_ok"
    if (not is_str or not is_trimmed) and fault != "skip-trim":
        return "invalid_account_id"
    if not not_dot and fault != "skip-dot":
        return "invalid_account_id"
    if not no_sep_or_ctrl and fault != "skip-sep":
        return "invalid_account_id"
    return "valid_account"


matrix(GMAIL_SEND, "m145_gmail_account_id_boundary", (
    "function assertValidGmailAccountId(accountId: string | undefined): void {",
    "accountId !== accountId.trim() ||",
    "accountId === \".\" ||",
    "accountId === \"..\" ||",
    "throw new Error(\"invalid_account_id\");",
), observable_rows(
    computed_rows(bool_items(5), _gmail_account_id_validation),
    _gmail_account_id_validation,
    ("skip-trim", "skip-dot", "skip-sep"),
), _gmail_account_id_validation, ("skip-trim", "skip-dot", "skip-sep"))


def _sp_restore_stale_grace(state, fault):
    within_ttl, same_version, monotonic_ok, under_max_groups = state
    if not within_ttl and fault != "skip-ttl":
        return "drop"
    if not same_version and fault != "skip-version":
        return "drop"
    if not monotonic_ok and fault != "skip-monotonic":
        return "drop"
    if not under_max_groups and fault != "skip-evict":
        return "restored_evicted"
    return "restored"


matrix(SENDER_POLICY, "m145_sp_restore_stale_on_failure", (
    "private restoreStaleOnFailure(key: string, stale: { at: number; members: Set<string> }, version: object) {",
    "if (Date.now() - stale.at >= this.ttlMs) return;",
    "if (this.refreshVersions.get(key) !== version) return;",
    "if (monotonicNow >= expiry) return;",
    "while (this.cache.size > this.maxGroups) this.cache.delete(this.cache.keys().next().value as string);",
), observable_rows(
    computed_rows(bool_items(4), _sp_restore_stale_grace),
    _sp_restore_stale_grace,
    ("skip-ttl", "skip-version", "skip-monotonic", "skip-evict"),
), _sp_restore_stale_grace, ("skip-ttl", "skip-version", "skip-monotonic", "skip-evict"))


def _wsh_artifact_sanitize(state, fault):
    is_obj, has_kind, valid_kind, safe_id = state
    if not is_obj and fault != "skip-obj":
        return "null"
    if not has_kind and fault != "skip-kind":
        return "null"
    if not valid_kind and fault != "skip-valid-kind":
        return "null"
    if not safe_id and fault != "skip-safe-id":
        return "null"
    return "artifact_ref"


matrix(WS_HEARTBEAT, "m145_wsh_sanitize_artifact_ref", (
    "export function sanitizeWorkstreamArtifactRef(value: unknown): WorkstreamArtifactRef | null {",
    "if (!(\"kind\" in value) || typeof value.kind !== \"string\") return null;",
    "if (!isWorkstreamArtifactKind(value.kind)) return null;",
    "if (!(\"id\" in value) || !isSafeIdentifier(value.id)) return null;",
), observable_rows(
    computed_rows(bool_items(4), _wsh_artifact_sanitize),
    _wsh_artifact_sanitize,
    ("skip-obj", "skip-kind", "skip-valid-kind", "skip-safe-id"),
), _wsh_artifact_sanitize, ("skip-obj", "skip-kind", "skip-valid-kind", "skip-safe-id"))


def _wsh_secret_detector(state, fault):
    has_common, has_eth_hex, has_assignment, has_userinfo, has_cap_token = state
    if has_common and fault != "skip-common":
        return True
    if has_eth_hex and fault != "skip-hex":
        return True
    if has_assignment and fault != "skip-assign":
        return True
    if has_userinfo and fault != "skip-userinfo":
        return True
    if has_cap_token and fault != "skip-cap":
        return True
    return False


matrix(WS_HEARTBEAT, "m145_wsh_secret_like_text_detector", (
    "export function containsHeartbeatSecretLikeText(value: string): boolean {",
    "COMMON_TOKEN_RE.test(value) ||",
    "ETH_HEX_RE.test(value) ||",
    "SECRET_ASSIGNMENT_RE.test(value) ||",
    "if (EXTENDED_URL_USERINFO_RE.test(value)) return true;",
    "if (looksLikeCapabilityToken(match[0])) return true;",
), observable_rows(
    computed_rows(bool_items(5), _wsh_secret_detector),
    _wsh_secret_detector,
    ("skip-common", "skip-hex", "skip-assign", "skip-userinfo", "skip-cap"),
), _wsh_secret_detector, ("skip-common", "skip-hex", "skip-assign", "skip-userinfo", "skip-cap"))


def _hub_valid_rooms_and_seat(state, fault):
    is_array, under_limit, valid_id_name, valid_group_id, valid_role = state
    if not is_array and fault != "skip-array":
        return "null"
    if not under_limit and fault != "skip-limit":
        return "null"
    if not valid_id_name and fault != "skip-id-name":
        return "null"
    if not valid_group_id and fault != "skip-group-id":
        return "null"
    if not valid_role and fault != "skip-role":
        return "null"
    return "rooms"


matrix(HUB_CLIENT, "m145_hub_valid_rooms_contract", (
    "function validRooms(value: unknown): HubRoom[] | null {",
    "if (value.length > 1024) return null;",
    "if (!boundedWireString(entry.id, 128) || !boundedWireString(entry.name, 4096)) return null;",
    "if (entry.role !== \"owner\" && entry.role !== \"member\" && entry.role !== \"viewer\") return null;",
), observable_rows(
    computed_rows(bool_items(5), _hub_valid_rooms_and_seat),
    _hub_valid_rooms_and_seat,
    ("skip-array", "skip-limit", "skip-id-name", "skip-group-id", "skip-role"),
), _hub_valid_rooms_and_seat, ("skip-array", "skip-limit", "skip-id-name", "skip-group-id", "skip-role"))


def _hub_valid_heartbeat_rooms(state, fault):
    is_rec, rev_bool, stop_list_ok, pause_list_ok, rooms_ok = state
    if not is_rec and fault != "skip-rec":
        return "null"
    if not rev_bool and fault != "skip-rev":
        return "null"
    if not stop_list_ok and fault != "skip-stop":
        return "null"
    if not pause_list_ok and fault != "skip-pause":
        return "null"
    if not rooms_ok and fault != "skip-rooms":
        return "null"
    return "heartbeat"


matrix(HUB_CLIENT, "m145_hub_valid_heartbeat_contract", (
    "function validHeartbeat(value: unknown): HeartbeatResponse | null {",
    "if (!validSeatIdList(value.seats_to_stop)) return null;",
    "if (value.seats_to_pause !== undefined && !validSeatIdList(value.seats_to_pause)) return null;",
    "if (!Array.isArray(value.rooms) || value.rooms.length > 1024) return null;",
    "if (entry.settings_json !== null && !isRecord(entry.settings_json)) return null;",
), observable_rows(
    computed_rows(bool_items(5), _hub_valid_heartbeat_rooms),
    _hub_valid_heartbeat_rooms,
    ("skip-rec", "skip-rev", "skip-stop", "skip-pause", "skip-rooms"),
), _hub_valid_heartbeat_rooms, ("skip-rec", "skip-rev", "skip-stop", "skip-pause", "skip-rooms"))


def _toml_remove_and_managed(state, fault):
    valid_name, has_current, valid_doc, no_nested, has_marker = state
    if not valid_name and fault != "skip-name":
        return "invalid_server_name"
    if not has_current:
        return "empty"
    if not valid_doc and fault != "skip-validate":
        return "invalid_toml"
    if not no_nested and fault != "skip-nested":
        return "ambiguous_managed_markers"
    if has_marker:
        return "removed_marked"
    return "removed_table"


matrix(TOML_CFG, "m145_toml_remove_and_nested_guard", (
    "export function removeTomlServer(current: string | null, style: \"codex-table\" | \"zeroclaw-array\", serverName: string): string {",
    "if (!/^[A-Za-z0-9_-]+$/.test(serverName)) throw new ConfigWriteError(\"invalid_server_name\");",
    "const lines = validate(current);",
    "assertNoNestedTomlMarkers(lines);",
    "const marked = markedRanges(lines, serverName);",
), observable_rows(
    computed_rows(bool_items(5), _toml_remove_and_managed),
    _toml_remove_and_managed,
    ("skip-name", "skip-validate", "skip-nested"),
), _toml_remove_and_managed, ("skip-name", "skip-validate", "skip-nested"))


def _yaml_cleanup_owned_root(state, fault):
    has_ranges, has_root_line, only_root_line = state
    if not has_ranges:
        return "unchanged"
    if not has_root_line and fault != "skip-root-missing":
        return "ambiguous_managed_markers"
    if not only_root_line and fault != "remove-nonempty-root":
        return "keep_root"
    return "remove_root"


matrix(YAML_CFG, "m145_yaml_cleanup_owned_root", (
    "function cleanupOwnedRoot(text: string, rootKey: string): string {",
    "const ranges = markedRanges(lines, \"root\", rootKey, \"ambiguous_managed_markers\");",
    "if (rootLine < 0) throw new ConfigWriteError(\"ambiguous_managed_markers\");",
    "if (index !== rootLine) return text;",
    "return removeMarkedRange(text, lines, range);",
), observable_rows(
    computed_rows(bool_items(3), _yaml_cleanup_owned_root),
    _yaml_cleanup_owned_root,
    ("skip-root-missing", "remove-nonempty-root"),
), _yaml_cleanup_owned_root, ("skip-root-missing", "remove-nonempty-root"))


def _http_openai_base_url(state, fault):
    is_str, no_query, no_hash, policy_ok = state
    if not is_str and fault != "skip-str":
        return False
    if not no_query and fault != "allow-query":
        return False
    if not no_hash and fault != "allow-hash":
        return False
    if not policy_ok and fault != "skip-policy":
        return False
    return True


matrix(HTTP_ENGINES, "m145_http_openai_base_url_policy", (
    "export function isAllowedOpenAiBaseUrl(rawUrl: string): boolean {",
    "if (typeof rawUrl !== \"string\") return false;",
    "if (trimmed.includes(\"?\") || trimmed.includes(\"#\")) return false;",
    "return isAllowedHttpsOrLoopbackHttpUrl(trimmed);",
), observable_rows(
    computed_rows(bool_items(4), _http_openai_base_url),
    _http_openai_base_url,
    ("skip-str", "allow-query", "allow-hash", "skip-policy"),
), _http_openai_base_url, ("skip-str", "allow-query", "allow-hash", "skip-policy"))


def _hub_valid_seat_grant(state, fault):
    is_rec, has_ids, valid_group, valid_token, valid_senders = state
    if not is_rec and fault != "skip-rec":
        return "null"
    if not has_ids and fault != "skip-ids":
        return "null"
    if not valid_group and fault != "skip-group":
        return "null"
    if not valid_token and fault != "skip-token":
        return "null"
    if not valid_senders and fault != "skip-senders":
        return "null"
    return "grant"


matrix(HUB_CLIENT, "m145_hub_valid_seat_grant_contract", (
    "function validSeatGrant(value: unknown): SeatGrant | null {",
    "if (!isNonEmptyString(seatId) || !isNonEmptyString(roomId) || !isNonEmptyString(roomName)) return null;",
    "if (!boundedNullableWireString(value.xmtp_group_id, 512) || !isStringArray(value.allowed_senders)) return null;",
    "!boundedWireString(agentToken, 4096) || !isPrintableAsciiText(agentToken, 4096) ||",
    "value.allowed_senders.length > 1024 || !value.allowed_senders.every((sender) => XMTP_ADDRESS_WIRE_RE.test(sender))) return null;",
), observable_rows(
    computed_rows(bool_items(5), _hub_valid_seat_grant),
    _hub_valid_seat_grant,
    ("skip-rec", "skip-ids", "skip-group", "skip-token", "skip-senders"),
), _hub_valid_seat_grant, ("skip-rec", "skip-ids", "skip-group", "skip-token", "skip-senders"))


def _policy_email_receipt_query(state, fault):
    is_str, non_blank, within_len, no_ctrl = state
    if not is_str and fault != "skip-type":
        return "out_of_scope"
    if not non_blank and fault != "skip-blank":
        return "out_of_scope"
    if not within_len and fault != "skip-len":
        return "out_of_scope"
    if not no_ctrl and fault != "skip-ctrl":
        return "out_of_scope"
    return "query_ok"


matrix(POLICY, "m145_policy_email_receipt_query_bounds", (
    "if (scope === \"email.receipt\") {",
    "typeof request.constraints.query !== \"string\" ||",
    "request.constraints.query.trim().length === 0 ||",
    "request.constraints.query.length > 200 ||",
    "hasUnicodeControlText(request.constraints.query)",
), observable_rows(
    computed_rows(bool_items(4), _policy_email_receipt_query),
    _policy_email_receipt_query,
    ("skip-type", "skip-blank", "skip-len", "skip-ctrl"),
), _policy_email_receipt_query, ("skip-type", "skip-blank", "skip-len", "skip-ctrl"))


def _pi_safe_install_dir(state, fault):
    is_str, no_nul, non_blank = state
    if not is_str and fault != "skip-str":
        return "default"
    if not no_nul and fault != "allow-nul":
        return "default"
    if not non_blank and fault != "allow-blank":
        return "default"
    return "override"


matrix(PAIRING_INSTALL, "m145_pi_safe_install_dir", (
    "function safeInstallDir(raw: string | undefined, rootDir: string): string {",
    "return (typeof raw === \"string\" && !raw.includes(\"\\0\") && raw.trim()) || path.join(rootDir, \"install\");",
), observable_rows(
    computed_rows(bool_items(3), _pi_safe_install_dir),
    _pi_safe_install_dir,
    ("skip-str", "allow-nul", "allow-blank"),
), _pi_safe_install_dir, ("skip-str", "allow-nul", "allow-blank"))


def _diag_error_redaction(state, fault):
    is_error, within_depth, has_cause, is_aggregate = state
    if not is_error:
        return "other"
    if not within_depth and fault != "skip-err-depth":
        return "truncated"
    if is_aggregate and fault != "skip-aggregate":
        return "error_with_errors"
    if has_cause and fault != "skip-cause":
        return "error_with_cause"
    return "error_basic"


matrix(DIAGNOSTICS, "m145_diag_error_and_aggregate_redaction", (
    "if (value instanceof Error) {",
    "if (depth >= 5) return \"[truncated]\";",
    "if (\"cause\" in value) out.cause = redactValue(value.cause, env, depth + 1);",
    "if (value instanceof AggregateError) out.errors = redactValue(value.errors, env, depth + 1);",
), observable_rows(
    computed_rows(bool_items(4), _diag_error_redaction),
    _diag_error_redaction,
    ("skip-err-depth", "skip-aggregate", "skip-cause"),
), _diag_error_redaction, ("skip-err-depth", "skip-aggregate", "skip-cause"))


def _gcal_errors_array_type(state, fault):
    has_cal, errors_nonempty, errors_not_array, busy_not_array = state
    if not has_cal and fault != "skip-cal":
        return "unknown"
    if errors_nonempty and fault != "skip-err-len":
        return "unknown"
    if busy_not_array and fault != "skip-busy-arr":
        return "unknown"
    if errors_not_array and fault != "skip-err-arr":
        return "unknown"
    return "ok"


matrix(GCAL, "m145_gcal_calendar_shape_and_errors", (
    "const calendar = data?.calendars?.primary;",
    "if (!calendar || calendar.errors?.length || !Array.isArray(calendar.busy)) {",
    "if (calendar.errors != null && !Array.isArray(calendar.errors)) {",
    "throw new Error(\"Google Calendar query failed; availability is unknown\");",
), observable_rows(
    computed_rows(bool_items(4), _gcal_errors_array_type),
    _gcal_errors_array_type,
    ("skip-cal", "skip-err-len", "skip-busy-arr", "skip-err-arr"),
), _gcal_errors_array_type, ("skip-cal", "skip-err-len", "skip-busy-arr", "skip-err-arr"))


def run_checks(*, mutate: bool = False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
