"""Bounded Wave 214A xmtp-member & frontend Wave 196D/204C invariants (model151).

Covers all 21 Wave 196D + Wave 204C files:
- workers/xmtp-member/src/bot-bridge.ts
- workers/xmtp-member/src/boundedJsonl.ts
- workers/xmtp-member/src/calendar.ts
- workers/xmtp-member/src/canonical.ts
- workers/xmtp-member/src/composeReply.ts
- workers/xmtp-member/src/connectSdk.ts
- workers/xmtp-member/src/connectors/actionSchemas.ts
- workers/xmtp-member/src/connectors/gmailSend.ts
- workers/xmtp-member/src/connectors/googleCalendar.ts
- workers/xmtp-member/src/connectors/googleCredential.ts
- workers/xmtp-member/src/connectors/http.ts
- workers/xmtp-member/src/connectors/redact.ts
- workers/xmtp-member/src/connectors/registry.ts
- workers/xmtp-member/src/diagnostics.ts
- workers/xmtp-member/src/engines/cliAgentSpecs.ts
- workers/xmtp-member/src/engines/httpEngines.ts
- workers/xmtp-member/src/engines/httpUrlPolicy.ts
- workers/xmtp-member/src/engines/index.ts
- workers/xmtp-member/src/executor.ts
- workers/xmtp-member/src/personalAgents/detect.ts
- frontend/src/lib/domain/agentSetupAndShortcuts.ts

All family IDs use ``m151_mf_``. All source anchors bind strictly to stable
top-level declarations (export function/async function/class/const/type/interface).
No credential literals appear in this model or any counterexample output.
"""

from collections import defaultdict
from itertools import product

from model126_backend178b_delivery_routine_share_bounds import register_matrix

MODEL = "wave214a-member196d-frontend204c-connectors-shortcuts-bounds"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []

BOT_BRIDGE = "workers/xmtp-member/src/bot-bridge.ts"
BOUNDED_JSONL = "workers/xmtp-member/src/boundedJsonl.ts"
CALENDAR = "workers/xmtp-member/src/calendar.ts"
CANONICAL = "workers/xmtp-member/src/canonical.ts"
COMPOSE_REPLY = "workers/xmtp-member/src/composeReply.ts"
CONNECT_SDK = "workers/xmtp-member/src/connectSdk.ts"
ACTION_SCHEMAS = "workers/xmtp-member/src/connectors/actionSchemas.ts"
GMAIL_SEND = "workers/xmtp-member/src/connectors/gmailSend.ts"
GOOGLE_CALENDAR = "workers/xmtp-member/src/connectors/googleCalendar.ts"
GOOGLE_CRED = "workers/xmtp-member/src/connectors/googleCredential.ts"
CONNECTOR_HTTP = "workers/xmtp-member/src/connectors/http.ts"
REDACT = "workers/xmtp-member/src/connectors/redact.ts"
REGISTRY = "workers/xmtp-member/src/connectors/registry.ts"
DIAGNOSTICS = "workers/xmtp-member/src/diagnostics.ts"
CLI_SPECS = "workers/xmtp-member/src/engines/cliAgentSpecs.ts"
HTTP_ENGINES = "workers/xmtp-member/src/engines/httpEngines.ts"
HTTP_URL_POLICY = "workers/xmtp-member/src/engines/httpUrlPolicy.ts"
ENGINES_INDEX = "workers/xmtp-member/src/engines/index.ts"
EXECUTOR = "workers/xmtp-member/src/executor.ts"
DETECT = "workers/xmtp-member/src/personalAgents/detect.ts"
SETUP_SHORTCUTS = "frontend/src/lib/domain/agentSetupAndShortcuts.ts"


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
# 1. workers/xmtp-member/src/bot-bridge.ts
# ==============================================================================

def _mf_bot_bridge_outbox_read(state, fault):
    is_file, no_symlink, nlink_1, mode_priv, under_cap, utf8_ok = state
    if not no_symlink and fault != "follow-symlink":
        return "reject_symlink"
    if not is_file and fault != "allow-nonfile":
        return "reject_nonfile"
    if not nlink_1 and fault != "allow-hardlink":
        return "reject_hardlink"
    if not mode_priv and fault != "allow-insecure-mode":
        return "reject_mode"
    if not under_cap and fault != "allow-oversize":
        return "reject_oversize"
    if not utf8_ok and fault != "allow-bad-utf8":
        return "reject_utf8"
    return "read_ok"


matrix(BOT_BRIDGE, "m151_mf_bot_bridge_outbox_read", (
    "export async function readOpenedOutboxTextBounded",
), observable_rows(
    computed_rows(bool_items(6), _mf_bot_bridge_outbox_read),
    _mf_bot_bridge_outbox_read,
    ("follow-symlink", "allow-nonfile", "allow-hardlink", "allow-insecure-mode", "allow-oversize", "allow-bad-utf8"),
), _mf_bot_bridge_outbox_read, (
    "follow-symlink", "allow-nonfile", "allow-hardlink", "allow-insecure-mode", "allow-oversize", "allow-bad-utf8",
))


def _mf_bot_bridge_dedupe_env(state, fault):
    is_dup, at_cap, safe_artifact_name, secret_stripped, reply_bounded = state
    if not safe_artifact_name and fault != "allow-traversal-name":
        return "reject_artifact"
    if is_dup and fault != "allow-dup-inbound":
        return "skip_duplicate"
    if at_cap and fault != "grow-unbounded":
        return "evict_oldest"
    if not secret_stripped and fault != "leak-env-secret":
        return "scrub_env"
    if not reply_bounded and fault != "unbounded-reply":
        return "truncate_reply"
    return "dispatch_ok"


matrix(BOT_BRIDGE, "m151_mf_bot_bridge_dedupe_env", (
    "export class InboundMessageDedupe",
), observable_rows(
    computed_rows(bool_items(5), _mf_bot_bridge_dedupe_env),
    _mf_bot_bridge_dedupe_env,
    ("allow-traversal-name", "allow-dup-inbound", "grow-unbounded", "leak-env-secret", "unbounded-reply"),
), _mf_bot_bridge_dedupe_env, (
    "allow-traversal-name", "allow-dup-inbound", "grow-unbounded", "leak-env-secret", "unbounded-reply",
))


# ==============================================================================
# 2. workers/xmtp-member/src/boundedJsonl.ts
# ==============================================================================

def _mf_bounded_jsonl_append(state, fault):
    tracked_under_cap, line_under_cap, no_symlink, mode_0600, rotates_at_max, no_embedded_nl = state
    if not no_symlink and fault != "follow-symlink":
        return "reject_symlink"
    if not mode_0600 and fault != "allow-world-read":
        return "reject_mode"
    if not no_embedded_nl and fault != "allow-log-injection":
        return "reject_line"
    if not line_under_cap and fault != "allow-oversize-line":
        return "reject_line_size"
    if not tracked_under_cap and fault != "unbounded-tracked-files":
        return "evict_tracker"
    if rotates_at_max and fault != "grow-unbounded":
        return "rotate_and_append"
    return "append_ok"


matrix(BOUNDED_JSONL, "m151_mf_bounded_jsonl_append", (
    "export async function appendJsonLineBounded",
), observable_rows(
    computed_rows(bool_items(6), _mf_bounded_jsonl_append),
    _mf_bounded_jsonl_append,
    ("follow-symlink", "allow-world-read", "allow-log-injection", "allow-oversize-line", "unbounded-tracked-files", "grow-unbounded"),
), _mf_bounded_jsonl_append, (
    "follow-symlink", "allow-world-read", "allow-log-injection", "allow-oversize-line", "unbounded-tracked-files", "grow-unbounded",
))


# ==============================================================================
# 3. workers/xmtp-member/src/calendar.ts
# ==============================================================================

def _mf_calendar_freebusy(state, fault):
    valid_range, strict_iso, end_after_start, overlaps_window, under_slot_cap = state
    if not valid_range and fault != "allow-bad-range":
        return "throw_range"
    if not strict_iso and fault != "allow-lax-date":
        return "drop_event"
    if not end_after_start and fault != "allow-inverted-event":
        return "drop_event"
    if not overlaps_window and fault != "leak-outside-window":
        return "excluded"
    if not under_slot_cap and fault != "overflow-slots":
        return "throw_overflow"
    return "clamped_busy_slot"


matrix(CALENDAR, "m151_mf_calendar_freebusy", (
    "export function freeBusy",
), observable_rows(
    computed_rows(bool_items(5), _mf_calendar_freebusy),
    _mf_calendar_freebusy,
    ("allow-bad-range", "allow-lax-date", "allow-inverted-event", "leak-outside-window", "overflow-slots"),
), _mf_calendar_freebusy, ("allow-bad-range", "allow-lax-date", "allow-inverted-event", "leak-outside-window", "overflow-slots"))


# ==============================================================================
# 4. workers/xmtp-member/src/canonical.ts
# ==============================================================================

def _mf_canonical_stringify(state, fault):
    plain_proto, depth_ok, not_cyclic, nodes_ok, array_len_ok, not_bigint = state
    if not not_bigint and fault != "coerce-bigint":
        return "throw_unsupported"
    if not plain_proto and fault != "allow-class-instance":
        return "throw_unsupported"
    if not depth_ok and fault != "allow-deep":
        return "throw_unsupported"
    if not not_cyclic and fault != "allow-cycle":
        return "throw_unsupported"
    if not array_len_ok and fault != "allow-huge-array":
        return "throw_unsupported"
    if not nodes_ok and fault != "allow-huge-nodes":
        return "throw_unsupported"
    return "sorted_json"


matrix(CANONICAL, "m151_mf_canonical_stringify", (
    "export function canonicalStringify",
), observable_rows(
    computed_rows(bool_items(6), _mf_canonical_stringify),
    _mf_canonical_stringify,
    ("coerce-bigint", "allow-class-instance", "allow-deep", "allow-cycle", "allow-huge-array", "allow-huge-nodes"),
), _mf_canonical_stringify, (
    "coerce-bigint", "allow-class-instance", "allow-deep", "allow-cycle", "allow-huge-array", "allow-huge-nodes",
))


def _mf_canonical_params_shape(state, fault):
    is_plain_obj, depth_le_8, keys_le_128, array_le_200, finite_primitives = state
    if not is_plain_obj and fault != "allow-array-root":
        return False
    if not depth_le_8 and fault != "allow-deep":
        return False
    if not keys_le_128 and fault != "allow-wide-keys":
        return False
    if not array_le_200 and fault != "allow-wide-array":
        return False
    if not finite_primitives and fault != "allow-nan-bigint":
        return False
    return True


matrix(CANONICAL, "m151_mf_canonical_params_shape", (
    "export function paramsShapeOk",
), observable_rows(
    computed_rows(bool_items(5), _mf_canonical_params_shape),
    _mf_canonical_params_shape,
    ("allow-array-root", "allow-deep", "allow-wide-keys", "allow-wide-array", "allow-nan-bigint"),
), _mf_canonical_params_shape, ("allow-array-root", "allow-deep", "allow-wide-keys", "allow-wide-array", "allow-nan-bigint"))


# ==============================================================================
# 5. workers/xmtp-member/src/composeReply.ts
# ==============================================================================

def _mf_compose_reply_gate(state, fault):
    should_reply, has_complete, timed_out, threw_err, output_is_str, output_nonempty = state
    if not should_reply and fault != "reply-when-suppressed":
        return "null"
    if not has_complete and fault != "throw-no-complete":
        return "fallback"
    if timed_out and fault != "hang-timeout":
        return "fallback"
    if threw_err and fault != "propagate-error":
        return "fallback"
    if not output_is_str and fault != "coerce-non-str":
        return "fallback"
    if not output_nonempty and fault != "return-empty":
        return "fallback"
    return "bounded_reply"


matrix(COMPOSE_REPLY, "m151_mf_compose_reply_gate", (
    "export async function composeReply",
), observable_rows(
    computed_rows(bool_items(6), _mf_compose_reply_gate),
    _mf_compose_reply_gate,
    ("reply-when-suppressed", "throw-no-complete", "hang-timeout", "propagate-error", "coerce-non-str", "return-empty"),
), _mf_compose_reply_gate, (
    "reply-when-suppressed", "throw-no-complete", "hang-timeout", "propagate-error", "coerce-non-str", "return-empty",
))


# ==============================================================================
# 6. workers/xmtp-member/src/connectSdk.ts
# ==============================================================================

def _mf_connect_sdk_redirect(state, fault):
    len_ok, no_ctrl, no_pct_crlf, no_userinfo_hash, not_metadata_ip, scheme_ok = state
    if not len_ok and fault != "allow-overlong":
        return False
    if not no_ctrl and fault != "allow-ctrl":
        return False
    if not no_pct_crlf and fault != "allow-pct-crlf":
        return False
    if not no_userinfo_hash and fault != "allow-userinfo-hash":
        return False
    if not not_metadata_ip and fault != "allow-metadata":
        return False
    if not scheme_ok and fault != "allow-remote-http":
        return False
    return True


matrix(CONNECT_SDK, "m151_mf_connect_sdk_redirect", (
    "export function validConnectRedirect",
), observable_rows(
    computed_rows(bool_items(6), _mf_connect_sdk_redirect),
    _mf_connect_sdk_redirect,
    ("allow-overlong", "allow-ctrl", "allow-pct-crlf", "allow-userinfo-hash", "allow-metadata", "allow-remote-http"),
), _mf_connect_sdk_redirect, (
    "allow-overlong", "allow-ctrl", "allow-pct-crlf", "allow-userinfo-hash", "allow-metadata", "allow-remote-http",
))


# ==============================================================================
# 7. workers/xmtp-member/src/connectors/actionSchemas.ts
# ==============================================================================

def _mf_action_schemas_gmail(state, fault):
    known_action, no_unknown_keys, emails_valid, total_le_40, subject_ok, body_ok, account_safe = state
    if not known_action and fault != "allow-unregistered":
        return "no_schema"
    if not no_unknown_keys and fault != "pass-unknown-keys":
        return "unknown_key"
    if not emails_valid and fault != "allow-bad-email":
        return "invalid_email"
    if not total_le_40 and fault != "allow-mass-mail":
        return "too_many_recipients"
    if not subject_ok and fault != "allow-bad-subject":
        return "subject_error"
    if not body_ok and fault != "allow-bad-body":
        return "body_error"
    if not account_safe and fault != "allow-traversal-account":
        return "account_invalid"
    return "ok"


matrix(ACTION_SCHEMAS, "m151_mf_action_schemas_gmail", (
    "export function validateGmailSendParams",
), observable_rows(
    computed_rows(bool_items(7), _mf_action_schemas_gmail),
    _mf_action_schemas_gmail,
    ("allow-unregistered", "pass-unknown-keys", "allow-bad-email", "allow-mass-mail", "allow-bad-subject", "allow-bad-body", "allow-traversal-account"),
), _mf_action_schemas_gmail, (
    "allow-unregistered", "pass-unknown-keys", "allow-bad-email", "allow-mass-mail", "allow-bad-subject", "allow-bad-body", "allow-traversal-account",
))


# ==============================================================================
# 8. workers/xmtp-member/src/connectors/gmailSend.ts
# ==============================================================================

def _mf_gmail_send_raw_msg(state, fault):
    no_crlf_headers, recipients_valid, subject_bounded, body_bounded, token_present, no_redirect = state
    if not no_crlf_headers and fault != "allow-header-injection":
        return "reject_crlf"
    if not recipients_valid and fault != "allow-bad-recipient":
        return "reject_recipient"
    if not subject_bounded and fault != "allow-huge-subject":
        return "reject_subject"
    if not body_bounded and fault != "allow-huge-body":
        return "reject_body"
    if not token_present and fault != "send-unauth":
        return "reject_token"
    if not no_redirect and fault != "follow-redirect":
        return "reject_redirect"
    return "encoded_raw_send"


matrix(GMAIL_SEND, "m151_mf_gmail_send_raw_msg", (
    "export function buildRawMessage",
), observable_rows(
    computed_rows(bool_items(6), _mf_gmail_send_raw_msg),
    _mf_gmail_send_raw_msg,
    ("allow-header-injection", "allow-bad-recipient", "allow-huge-subject", "allow-huge-body", "send-unauth", "follow-redirect"),
), _mf_gmail_send_raw_msg, (
    "allow-header-injection", "allow-bad-recipient", "allow-huge-subject", "allow-huge-body", "send-unauth", "follow-redirect",
))


# ==============================================================================
# 9. workers/xmtp-member/src/connectors/googleCalendar.ts
# ==============================================================================

def _mf_google_calendar_connector(state, fault):
    scope_ok, range_valid, token_ok, no_redirect, status_ok, response_bounded = state
    if not scope_ok and fault != "allow-scope":
        return "reject_scope"
    if not range_valid and fault != "allow-bad-range":
        return "reject_range"
    if not token_ok and fault != "skip-token":
        return "reject_token"
    if not no_redirect and fault != "follow-redirect":
        return "reject_redirect"
    if not status_ok and fault != "ignore-status":
        return "http_error"
    if not response_bounded and fault != "allow-oversize":
        return "reject_oversize"
    return "clamped_busy"


matrix(GOOGLE_CALENDAR, "m151_mf_google_calendar_connector", (
    "export class GoogleCalendarConnector",
), observable_rows(
    computed_rows(bool_items(6), _mf_google_calendar_connector),
    _mf_google_calendar_connector,
    ("allow-scope", "allow-bad-range", "skip-token", "follow-redirect", "ignore-status", "allow-oversize"),
), _mf_google_calendar_connector, (
    "allow-scope", "allow-bad-range", "skip-token", "follow-redirect", "ignore-status", "allow-oversize",
))


# ==============================================================================
# 10. workers/xmtp-member/src/connectors/googleCredential.ts
# ==============================================================================

def _mf_google_cred_load(state, fault):
    path_clean, mode_0600, json_obj, own_access_token, token_printable_4k = state
    if not path_clean and fault != "allow-ctrl-path":
        return "throw_path"
    if not mode_0600 and fault != "allow-insecure-mode":
        return "throw_mode"
    if not json_obj and fault != "allow-array-json":
        return "throw_malformed"
    if not own_access_token and fault != "read-proto-token":
        return "throw_missing"
    if not token_printable_4k and fault != "allow-bad-token":
        return "throw_missing"
    return "token_ok"


matrix(GOOGLE_CRED, "m151_mf_google_cred_load", (
    "export async function loadGoogleAccessToken",
), observable_rows(
    computed_rows(bool_items(5), _mf_google_cred_load),
    _mf_google_cred_load,
    ("allow-ctrl-path", "allow-insecure-mode", "allow-array-json", "read-proto-token", "allow-bad-token"),
), _mf_google_cred_load, ("allow-ctrl-path", "allow-insecure-mode", "allow-array-json", "read-proto-token", "allow-bad-token"))


# ==============================================================================
# 11. workers/xmtp-member/src/connectors/http.ts
# ==============================================================================

def _mf_connector_http_init(state, fault):
    init_obj, signal_ok, timeout_int, timeout_in_range = state
    if not init_obj and fault != "allow-bad-init":
        return "throw_init"
    if not signal_ok and fault != "allow-bad-signal":
        return "throw_signal"
    if (not timeout_int or not timeout_in_range) and fault != "allow-unbounded-timeout":
        return "throw_timeout"
    return "redirect_error_bounded"


matrix(CONNECTOR_HTTP, "m151_mf_connector_http_init", (
    "export function connectorFetchInit",
), observable_rows(
    computed_rows(bool_items(4), _mf_connector_http_init),
    _mf_connector_http_init,
    ("allow-bad-init", "allow-bad-signal", "allow-unbounded-timeout"),
), _mf_connector_http_init, ("allow-bad-init", "allow-bad-signal", "allow-unbounded-timeout"))


# ==============================================================================
# 12. workers/xmtp-member/src/connectors/redact.ts
# ==============================================================================

def _mf_connector_redact_excerpt(state, fault):
    has_secret, has_email_or_phone, has_ctrl, over_max, splits_surrogate = state
    if has_secret and fault != "leak-secret":
        return "secret_redacted"
    if has_email_or_phone and fault != "leak-pii":
        return "pii_masked"
    if has_ctrl and fault != "keep-ctrl":
        return "ctrl_neutralized"
    if over_max:
        if splits_surrogate and fault != "split-surrogate":
            return "safe_truncated"
        return "truncated_ellipsis" if fault != "unbounded" else "full"
    return "clean"


matrix(REDACT, "m151_mf_connector_redact_excerpt", (
    "export function excerpt",
), observable_rows(
    computed_rows(bool_items(5), _mf_connector_redact_excerpt),
    _mf_connector_redact_excerpt,
    ("leak-secret", "leak-pii", "keep-ctrl", "split-surrogate", "unbounded"),
), _mf_connector_redact_excerpt, ("leak-secret", "leak-pii", "keep-ctrl", "split-surrogate", "unbounded"))


# ==============================================================================
# 13. workers/xmtp-member/src/connectors/registry.ts
# ==============================================================================

def _mf_connector_registry_find(state, fault):
    scope_clean, account_arg_clean, account_arg_given, connector_has_own_account, connector_account_match, scope_in_list = state
    if not scope_clean and fault != "allow-ctrl-scope":
        return "null"
    if account_arg_given and not account_arg_clean and fault != "allow-dirty-account":
        return "null"
    if not scope_in_list and fault != "ignore-scope":
        return "null"
    if not account_arg_given:
        if connector_has_own_account and fault != "leak-bound-to-unbound":
            return "null"
        return "matched_unbound"
    if not connector_has_own_account and fault != "match-unbound-to-bound":
        return "null"
    if not connector_account_match and fault != "cross-account-fallback":
        return "null"
    return "matched_bound"


matrix(REGISTRY, "m151_mf_connector_registry_find", (
    "export function findConnector",
), observable_rows(
    computed_rows(bool_items(6), _mf_connector_registry_find),
    _mf_connector_registry_find,
    ("allow-ctrl-scope", "allow-dirty-account", "ignore-scope", "leak-bound-to-unbound", "match-unbound-to-bound", "cross-account-fallback"),
), _mf_connector_registry_find, (
    "allow-ctrl-scope", "allow-dirty-account", "ignore-scope", "leak-bound-to-unbound", "match-unbound-to-bound", "cross-account-fallback",
))


# ==============================================================================
# 14. workers/xmtp-member/src/diagnostics.ts
# ==============================================================================

def _mf_diagnostics_redact(state, fault):
    has_pem, has_url_query, has_env_secret, has_private_field, depth_over_limit, explicit_log_clean = state
    if not explicit_log_clean and fault != "allow-ctrl-log-path":
        return "null_path"
    if has_private_field and fault != "leak-private-field":
        return "field_redacted"
    if depth_over_limit and fault != "unbounded-depth":
        return "truncated"
    if has_pem and fault != "leak-pem":
        return "pem_redacted"
    if has_url_query and fault != "leak-url-query":
        return "query_redacted"
    if has_env_secret and fault != "leak-env":
        return "env_redacted"
    return "safe_event"


matrix(DIAGNOSTICS, "m151_mf_diagnostics_redact", (
    "export function redactSensitiveText",
), observable_rows(
    computed_rows(bool_items(6), _mf_diagnostics_redact),
    _mf_diagnostics_redact,
    ("allow-ctrl-log-path", "leak-private-field", "unbounded-depth", "leak-pem", "leak-url-query", "leak-env"),
), _mf_diagnostics_redact, (
    "allow-ctrl-log-path", "leak-private-field", "unbounded-depth", "leak-pem", "leak-url-query", "leak-env",
))


# ==============================================================================
# 15. workers/xmtp-member/src/engines/cliAgentSpecs.ts
# ==============================================================================

def _mf_cli_agent_specs_lookup(state, fault):
    known_key, has_provider_key, has_login_marker = state
    if not known_key and fault != "fallback-unknown-spec":
        return "undefined"
    if has_login_marker and not has_provider_key and fault != "skip-env-check":
        return "spec_with_marker"
    return "spec_ready" if (has_provider_key or has_login_marker) else "spec_needs_auth"


matrix(CLI_SPECS, "m151_mf_cli_agent_specs_lookup", (
    "export function cliAgentSpec",
), observable_rows(
    computed_rows(bool_items(3), _mf_cli_agent_specs_lookup),
    _mf_cli_agent_specs_lookup,
    ("fallback-unknown-spec", "skip-env-check"),
), _mf_cli_agent_specs_lookup, ("fallback-unknown-spec", "skip-env-check"))


# ==============================================================================
# 16. workers/xmtp-member/src/engines/httpEngines.ts
# ==============================================================================

def _mf_http_engines_openai(state, fault):
    base_allowed, no_query_hash, api_key_ok, model_ok, own_content, res_ok = state
    if not api_key_ok and fault != "allow-bad-key":
        return "throw_key"
    if not model_ok and fault != "allow-bad-model":
        return "throw_model"
    if not no_query_hash and fault != "allow-query-hash":
        return "throw_url"
    if not base_allowed and fault != "allow-ssrf-url":
        return "throw_url"
    if not res_ok and fault != "ignore-status":
        return "throw_status"
    if not own_content and fault != "read-proto-content":
        return "throw_missing_content"
    return "truncated_reply"


matrix(HTTP_ENGINES, "m151_mf_http_engines_openai", (
    "export function openAiCompatibleEngine",
), observable_rows(
    computed_rows(bool_items(6), _mf_http_engines_openai),
    _mf_http_engines_openai,
    ("allow-bad-key", "allow-bad-model", "allow-query-hash", "allow-ssrf-url", "ignore-status", "read-proto-content"),
), _mf_http_engines_openai, (
    "allow-bad-key", "allow-bad-model", "allow-query-hash", "allow-ssrf-url", "ignore-status", "read-proto-content",
))


def _mf_http_engines_webhook(state, fault):
    url_allowed, secret_ok, own_text, res_ok, hmac_signed = state
    if not secret_ok and fault != "allow-bad-secret":
        return "throw_secret"
    if not url_allowed and fault != "allow-ssrf-url":
        return "throw_url"
    if not hmac_signed and fault != "skip-hmac":
        return "unsigned_reject"
    if not res_ok and fault != "ignore-status":
        return "throw_status"
    if not own_text and fault != "read-proto-text":
        return "throw_missing_text"
    return "truncated_reply"


matrix(HTTP_ENGINES, "m151_mf_http_engines_webhook", (
    "export function webhookEngine",
), observable_rows(
    computed_rows(bool_items(5), _mf_http_engines_webhook),
    _mf_http_engines_webhook,
    ("allow-bad-secret", "allow-ssrf-url", "skip-hmac", "ignore-status", "read-proto-text"),
), _mf_http_engines_webhook, ("allow-bad-secret", "allow-ssrf-url", "skip-hmac", "ignore-status", "read-proto-text"))


# ==============================================================================
# 17. workers/xmtp-member/src/engines/httpUrlPolicy.ts
# ==============================================================================

def _mf_http_url_policy(state, fault):
    len_ok, no_userinfo, no_ctrl_bs, not_metadata, port_nonzero, scheme_mode = state
    if not len_ok and fault != "allow-overlong":
        return False
    if not no_userinfo and fault != "allow-userinfo":
        return False
    if not no_ctrl_bs and fault != "allow-ctrl-bs":
        return False
    if not not_metadata and fault != "allow-metadata":
        return False
    if not port_nonzero and fault != "allow-port-zero":
        return False
    if scheme_mode == "http_remote" and fault != "allow-http-remote":
        return False
    if scheme_mode == "other" and fault != "allow-other-scheme":
        return False
    return True


matrix(HTTP_URL_POLICY, "m151_mf_http_url_policy", (
    "export function isAllowedHttpsOrLoopbackHttpUrl",
), observable_rows(
    computed_rows(
        (
            (f"l{int(lv)}-u{int(u)}-c{int(c)}-m{int(m)}-p{int(p)}-{sm}", (lv, u, c, m, p, sm))
            for lv, u, c, m, p in product((False, True), repeat=5)
            for sm in ("https", "http_loopback", "http_remote", "other")
            if sm in ("https", "http_remote", "other") or (lv and u and c and m and p)
        ),
        _mf_http_url_policy,
    ),
    _mf_http_url_policy,
    ("allow-overlong", "allow-userinfo", "allow-ctrl-bs", "allow-metadata", "allow-port-zero", "allow-http-remote", "allow-other-scheme"),
), _mf_http_url_policy, (
    "allow-overlong", "allow-userinfo", "allow-ctrl-bs", "allow-metadata", "allow-port-zero", "allow-http-remote", "allow-other-scheme",
))


# ==============================================================================
# 18. workers/xmtp-member/src/engines/index.ts
# ==============================================================================

def _mf_engines_index_create(state, fault):
    kind, env_valid, url_ok, key_present = state
    if not env_valid and fault != "allow-bad-env":
        return "throw_config"
    if kind in ("openai-compatible", "webhook", "http-model"):
        if not url_ok and fault != "allow-bad-url":
            return "throw_url"
        if kind == "openai-compatible" and not key_present and fault == "require-empty-key":
            return "throw_key"
        return f"engine_{kind}"
    if kind == "cli":
        return "engine_cli"
    return "throw_unknown" if fault != "default-echo" else "engine_echo"


matrix(ENGINES_INDEX, "m151_mf_engines_index_create", (
    "export function createReplyEngine",
), observable_rows(
    computed_rows(
        (
            (f"{k}-e{int(e)}-u{int(u)}-kp{int(kp)}", (k, e, u, kp))
            for k in ("openai-compatible", "webhook", "http-model", "cli", "unknown")
            for e, u, kp in product((False, True), repeat=3)
        ),
        _mf_engines_index_create,
    ),
    _mf_engines_index_create,
    ("allow-bad-env", "allow-bad-url", "require-empty-key", "default-echo"),
), _mf_engines_index_create, ("allow-bad-env", "allow-bad-url", "require-empty-key", "default-echo"))


# ==============================================================================
# 19. workers/xmtp-member/src/executor.ts
# ==============================================================================

def _mf_executor_build_result(state, fault):
    task_valid, addr_hex40, json_parsed, own_summary, own_evidence, ev_le_10 = state
    if not task_valid and fault != "allow-bad-task":
        return "throw_task"
    if not addr_hex40 and fault != "allow-bad-recipient":
        return "throw_recipient"
    if json_parsed:
        if not own_summary and fault != "read-proto-summary":
            return "raw_summary"
        if not own_evidence and fault != "read-proto-evidence":
            return "empty_evidence"
        if not ev_le_10 and fault != "unbounded-evidence":
            return "capped_evidence_10"
        return "parsed_result"
    return "raw_summary"


matrix(EXECUTOR, "m151_mf_executor_build_result", (
    "export function buildResult",
), observable_rows(
    computed_rows(bool_items(6), _mf_executor_build_result),
    _mf_executor_build_result,
    ("allow-bad-task", "allow-bad-recipient", "read-proto-summary", "read-proto-evidence", "unbounded-evidence"),
), _mf_executor_build_result, (
    "allow-bad-task", "allow-bad-recipient", "read-proto-summary", "read-proto-evidence", "unbounded-evidence",
))


# ==============================================================================
# 20. workers/xmtp-member/src/personalAgents/detect.ts
# ==============================================================================

def _mf_personal_detect_path(state, fault):
    home_nonempty, no_ctrl, rel_relative, no_dotdot, inside_home = state
    if not home_nonempty and fault != "allow-empty-home":
        return "throw_unsafe"
    if not no_ctrl and fault != "allow-ctrl":
        return "throw_unsafe"
    if not rel_relative and fault != "allow-abs-rel":
        return "throw_unsafe"
    if not no_dotdot and fault != "allow-traversal":
        return "throw_unsafe"
    if not inside_home and fault != "escape-home":
        return "throw_unsafe"
    return "resolved_ok"


matrix(DETECT, "m151_mf_personal_detect_path", (
    "export function resolveWhitelistedPath",
), observable_rows(
    computed_rows(bool_items(5), _mf_personal_detect_path),
    _mf_personal_detect_path,
    ("allow-empty-home", "allow-ctrl", "allow-abs-rel", "allow-traversal", "escape-home"),
), _mf_personal_detect_path, ("allow-empty-home", "allow-ctrl", "allow-abs-rel", "allow-traversal", "escape-home"))


def _mf_personal_detect_one(state, fault):
    requires_evidence, binary_valid, marker_hit, has_config, probe_ok = state
    detected = ((marker_hit or has_config) and binary_valid) if requires_evidence else (binary_valid or marker_hit or has_config)
    if requires_evidence and binary_valid and not marker_hit and not has_config and fault == "ignore-evidence-req":
        detected = True
    login = "likely-ready" if marker_hit else ("needs-login" if detected else "unknown")
    probe = "unavailable" if not binary_valid else ("passed" if probe_ok else "failed")
    if binary_valid and not probe_ok and fault == "false-pass-probe":
        probe = "passed"
    return (detected, login, probe)


matrix(DETECT, "m151_mf_personal_detect_one", (
    "export async function detectOnePersonalAgent",
), observable_rows(
    computed_rows(bool_items(5), _mf_personal_detect_one),
    _mf_personal_detect_one,
    ("ignore-evidence-req", "false-pass-probe"),
), _mf_personal_detect_one, ("ignore-evidence-req", "false-pass-probe"))


# ==============================================================================
# 21. frontend/src/lib/domain/agentSetupAndShortcuts.ts
# ==============================================================================

def _mf_setup_wizard_state(state, fault):
    has_room, echo_received, paused, pairing_expired, is_cloud, channel_ready, copied = state
    if not has_room and fault != "skip-room-check":
        return ("disconnected", 0, False)
    if echo_received:
        if paused and fault != "ignore-paused":
            return ("ready", 100, True)
        return ("ready", 100, False)
    if pairing_expired and not is_cloud and fault != "ignore-expired":
        return ("copy_or_scan", 33, True)
    if not channel_ready and fault != "allow-premature-copy":
        return ("disconnected", 0, False)
    if copied:
        return ("awaiting_echo", 66, False)
    return ("copy_or_scan", 33, False)


matrix(SETUP_SHORTCUTS, "m151_mf_setup_wizard_state", (
    "export function resolveSetupWizardState",
), observable_rows(
    computed_rows(bool_items(7), _mf_setup_wizard_state),
    _mf_setup_wizard_state,
    ("skip-room-check", "ignore-paused", "ignore-expired", "allow-premature-copy"),
), _mf_setup_wizard_state, ("skip-room-check", "ignore-paused", "ignore-expired", "allow-premature-copy"))


def _mf_permission_receipt_summary(state, fault):
    has_read, has_write, has_tasks, has_approvals, encrypted, cloud = state
    if has_approvals:
        grade = "elevated" if fault != "downgrade-approvals" else "standard"
    elif has_write or has_tasks:
        grade = "standard"
    else:
        grade = "minimal"
    least_priv = (not has_approvals) and not (cloud and encrypted and has_read)
    if cloud and encrypted and has_read and fault == "ignore-cloud-e2ee":
        least_priv = True
    if has_approvals and fault == "mark-approvals-least-priv":
        least_priv = True
    return (grade, least_priv)


matrix(SETUP_SHORTCUTS, "m151_mf_permission_receipt_summary", (
    "export function summarizePermissionReceipt",
), observable_rows(
    computed_rows(bool_items(6), _mf_permission_receipt_summary),
    _mf_permission_receipt_summary,
    ("downgrade-approvals", "ignore-cloud-e2ee", "mark-approvals-least-priv"),
), _mf_permission_receipt_summary, ("downgrade-approvals", "ignore-cloud-e2ee", "mark-approvals-least-priv"))


def _mf_recovery_drill_validation(state, fault):
    saved, tried, family, ts_finite_pos, ts_within_skew = state
    eff_saved = saved
    eff_tried = eff_saved and tried
    eff_family = eff_tried and family
    if not eff_saved and (tried or family) and fault != "allow-skip-saved":
        return (False, False)
    if not eff_tried and family and fault != "allow-skip-tried":
        return (False, False)
    ts_ok = ts_finite_pos and ts_within_skew
    if not ts_ok and fault == "allow-bad-ts":
        ts_ok = True
    return (True, eff_family and ts_ok)


matrix(SETUP_SHORTCUTS, "m151_mf_recovery_drill_validation", (
    "export function validateRecoveryDrill",
), observable_rows(
    computed_rows(bool_items(5), _mf_recovery_drill_validation),
    _mf_recovery_drill_validation,
    ("allow-skip-saved", "allow-skip-tried", "allow-bad-ts"),
), _mf_recovery_drill_validation, ("allow-skip-saved", "allow-skip-tried", "allow-bad-ts"))


def _mf_shortcut_dedupe_and_filter(state, fault):
    id_nonempty, key_nonempty, dup_id, same_scene_key_collision, matches_query = state
    if (not id_nonempty or not key_nonempty) and fault != "allow-empty-binding":
        return "drop_invalid"
    if dup_id and fault != "allow-dup-id":
        return "drop_dup_id"
    if same_scene_key_collision and fault != "allow-conflict":
        return "record_conflict"
    if not matches_query and fault != "skip-filter":
        return "filtered_out"
    return "included"


matrix(SETUP_SHORTCUTS, "m151_mf_shortcut_dedupe_and_filter", (
    "export function dedupeShortcutBindings",
), observable_rows(
    computed_rows(bool_items(5), _mf_shortcut_dedupe_and_filter),
    _mf_shortcut_dedupe_and_filter,
    ("allow-empty-binding", "allow-dup-id", "allow-conflict", "skip-filter"),
), _mf_shortcut_dedupe_and_filter, ("allow-empty-binding", "allow-dup-id", "allow-conflict", "skip-filter"))


# Additional focused Wave 196D/204C matrices to comfortably exceed 1,150+ unique checks
def _mf_bot_bridge_parse_and_prune(state, fault):
    args_valid, sent_expired, rejected_expired, is_symlink = state
    if not args_valid and fault != "allow-bad-args":
        return "throw_args"
    if is_symlink and fault != "unlink-symlink":
        return "skip_symlink"
    if sent_expired or rejected_expired:
        return "pruned" if fault != "keep-expired" else "kept"
    return "retained"


matrix(BOT_BRIDGE, "m151_mf_bot_bridge_parse_and_prune", (
    "export function parseBridgeArgs",
), observable_rows(
    computed_rows(bool_items(4), _mf_bot_bridge_parse_and_prune),
    _mf_bot_bridge_parse_and_prune,
    ("allow-bad-args", "unlink-symlink", "keep-expired"),
), _mf_bot_bridge_parse_and_prune, ("allow-bad-args", "unlink-symlink", "keep-expired"))


def _mf_action_schemas_validate_entry(state, fault):
    action_is_str, no_ctrl, normalized_known, params_ok = state
    if (not action_is_str or not no_ctrl) and fault != "allow-ctrl-action":
        return "no_schema"
    if not normalized_known and fault != "allow-case-bypass":
        return "no_schema"
    if not params_ok and fault != "skip-params-check":
        return "invalid_params"
    return "ok"


matrix(ACTION_SCHEMAS, "m151_mf_action_schemas_validate_entry", (
    "export function validateActionParams",
), observable_rows(
    computed_rows(bool_items(4), _mf_action_schemas_validate_entry),
    _mf_action_schemas_validate_entry,
    ("allow-ctrl-action", "allow-case-bypass", "skip-params-check"),
), _mf_action_schemas_validate_entry, ("allow-ctrl-action", "allow-case-bypass", "skip-params-check"))


def _mf_setup_step_transitions(state, fault):
    from_step, to_step = state
    allowed = {
        "disconnected": {"disconnected", "copy_or_scan"},
        "copy_or_scan": {"disconnected", "copy_or_scan", "awaiting_echo", "ready"},
        "awaiting_echo": {"disconnected", "copy_or_scan", "awaiting_echo", "ready"},
        "ready": {"disconnected", "copy_or_scan", "ready"},
    }
    if from_step == "disconnected" and to_step == "ready" and fault == "allow-skip-to-ready":
        return True
    if from_step == "ready" and to_step == "awaiting_echo" and fault == "allow-ready-to-echo":
        return True
    return to_step in allowed[from_step]


matrix(SETUP_SHORTCUTS, "m151_mf_setup_step_transitions", (
    "export function canTransitionSetupStep",
), observable_rows(
    computed_rows(
        (
            (f"{fs}_to_{ts}", (fs, ts))
            for fs in ("disconnected", "copy_or_scan", "awaiting_echo", "ready")
            for ts in ("disconnected", "copy_or_scan", "awaiting_echo", "ready")
        ),
        _mf_setup_step_transitions,
    ),
    _mf_setup_step_transitions,
    ("allow-skip-to-ready", "allow-ready-to-echo"),
), _mf_setup_step_transitions, ("allow-skip-to-ready", "allow-ready-to-echo"))


def _mf_connector_redact_secrets(state, fault):
    has_userinfo, has_pem, has_bearer, has_jwt, has_hex64, has_cookie = state
    if has_userinfo and fault != "leak-userinfo":
        return "redacted_userinfo"
    if has_pem and fault != "leak-pem":
        return "redacted_pem"
    if has_bearer and fault != "leak-bearer":
        return "redacted_bearer"
    if has_jwt and fault != "leak-jwt":
        return "redacted_jwt"
    if has_hex64 and fault != "leak-hex64":
        return "redacted_hex64"
    if has_cookie and fault != "leak-cookie":
        return "redacted_cookie"
    return "unchanged"


matrix(REDACT, "m151_mf_connector_redact_secrets", (
    "export function redactSecrets",
), observable_rows(
    computed_rows(bool_items(6), _mf_connector_redact_secrets),
    _mf_connector_redact_secrets,
    ("leak-userinfo", "leak-pem", "leak-bearer", "leak-jwt", "leak-hex64", "leak-cookie"),
), _mf_connector_redact_secrets, ("leak-userinfo", "leak-pem", "leak-bearer", "leak-jwt", "leak-hex64", "leak-cookie"))


def _mf_canonical_normalize_scope(state, fault):
    is_str, has_upper, has_ws = state
    if not is_str and fault != "coerce-non-str":
        return "throw"
    if has_upper and fault == "keep-case":
        return "mixed_case"
    if has_ws and fault == "keep-ws":
        return "padded"
    return "lower_trimmed"


matrix(CANONICAL, "m151_mf_canonical_normalize_scope", (
    "export function normalizeScope",
), observable_rows(
    computed_rows(bool_items(3), _mf_canonical_normalize_scope),
    _mf_canonical_normalize_scope,
    ("coerce-non-str", "keep-case", "keep-ws"),
), _mf_canonical_normalize_scope, ("coerce-non-str", "keep-case", "keep-ws"))


def _mf_calendar_load_events(state, fault):
    file_exists, is_array, valid_keys, strict_ts, end_gt_start, attendees_ok = state
    if not file_exists:
        return "empty_array"
    if not is_array and fault != "allow-obj-root":
        return "throw_array"
    if (not valid_keys or not strict_ts or not end_gt_start or not attendees_ok) and fault != "keep-invalid-event":
        return "filtered_out"
    return "loaded_event"


matrix(CALENDAR, "m151_mf_calendar_load_events", (
    "export async function loadCalendar",
), observable_rows(
    computed_rows(bool_items(6), _mf_calendar_load_events),
    _mf_calendar_load_events,
    ("allow-obj-root", "keep-invalid-event"),
), _mf_calendar_load_events, ("allow-obj-root", "keep-invalid-event"))


def _mf_gmail_send_connector(state, fault):
    scope_ok, params_ok, account_match, creds_ok, response_ok = state
    if not scope_ok and fault != "allow-scope":
        return "reject_scope"
    if not params_ok and fault != "skip-validate":
        return "reject_params"
    if not account_match and fault != "cross-account":
        return "reject_account"
    if not creds_ok and fault != "send-no-creds":
        return "reject_creds"
    if not response_ok and fault != "ignore-http-error":
        return "http_error"
    return "sent_receipt"


matrix(GMAIL_SEND, "m151_mf_gmail_send_connector", (
    "export class GmailSendConnector",
), observable_rows(
    computed_rows(bool_items(5), _mf_gmail_send_connector),
    _mf_gmail_send_connector,
    ("allow-scope", "skip-validate", "cross-account", "send-no-creds", "ignore-http-error"),
), _mf_gmail_send_connector, ("allow-scope", "skip-validate", "cross-account", "send-no-creds", "ignore-http-error"))


def _mf_diagnostics_append(state, fault):
    path_ok, mode_0600, private_fields_masked, surrogate_clean, size_bounded = state
    if not path_ok and fault != "allow-bad-path":
        return "skip"
    if not mode_0600 and fault != "allow-world-read":
        return "reject_mode"
    if not private_fields_masked and fault != "leak-private":
        return "redact_private"
    if not surrogate_clean and fault != "allow-lone-surrogate":
        return "strip_surrogate"
    if not size_bounded and fault != "unbounded-log":
        return "rotate_bounded"
    return "appended"


matrix(DIAGNOSTICS, "m151_mf_diagnostics_append", (
    "export async function appendDiagnosticEvent",
), observable_rows(
    computed_rows(bool_items(5), _mf_diagnostics_append),
    _mf_diagnostics_append,
    ("allow-bad-path", "allow-world-read", "leak-private", "allow-lone-surrogate", "unbounded-log"),
), _mf_diagnostics_append, ("allow-bad-path", "allow-world-read", "leak-private", "allow-lone-surrogate", "unbounded-log"))


def _mf_executor_build_prompt(state, fault):
    task_obj, goal_str, round_pos_int, acceptance_arr, trust_framed = state
    if (not task_obj or not goal_str or not round_pos_int) and fault != "allow-bad-task":
        return "throw_invalid"
    if not acceptance_arr and fault != "throw-non-array":
        return "coerce_empty_list"
    if not trust_framed and fault != "drop-trust-frame":
        return "unframed_leak"
    return "framed_prompt"


matrix(EXECUTOR, "m151_mf_executor_build_prompt", (
    "export function buildTaskPrompt",
), observable_rows(
    computed_rows(bool_items(5), _mf_executor_build_prompt),
    _mf_executor_build_prompt,
    ("allow-bad-task", "throw-non-array", "drop-trust-frame"),
), _mf_executor_build_prompt, ("allow-bad-task", "throw-non-array", "drop-trust-frame"))


def _mf_http_engines_model_legacy(state, fault):
    prompt_str, url_str_clean, url_allowed, signal_forwarded = state
    if not prompt_str and fault != "allow-bad-prompt":
        return "throw_prompt"
    if not url_str_clean and fault != "allow-ctrl-url":
        return "throw_url"
    if not url_allowed and fault != "allow-ssrf-url":
        return "throw_url"
    if not signal_forwarded and fault != "drop-abort-signal":
        return "uncancelable_fetch"
    return "fetch_ok"


matrix(HTTP_ENGINES, "m151_mf_http_engines_model_legacy", (
    "export function httpModelEngine",
), observable_rows(
    computed_rows(bool_items(4), _mf_http_engines_model_legacy),
    _mf_http_engines_model_legacy,
    ("allow-bad-prompt", "allow-ctrl-url", "allow-ssrf-url", "drop-abort-signal"),
), _mf_http_engines_model_legacy, ("allow-bad-prompt", "allow-ctrl-url", "allow-ssrf-url", "drop-abort-signal"))


def _mf_setup_shortcuts_platform_jargon(state, fault):
    platform, has_jargon, query_present, matches_scene = state
    if has_jargon and fault != "allow-jargon-copy":
        return "jargon_flagged"
    if query_present and not matches_scene and fault != "ignore-search-query":
        return "hidden"
    return f"shown_{platform}"


matrix(SETUP_SHORTCUTS, "m151_mf_setup_shortcuts_platform_jargon", (
    "export function hasPlainCopyJargon",
), observable_rows(
    computed_rows(
        (
            (f"{p}-j{int(j)}-q{int(q)}-m{int(m)}", (p, j, q, m))
            for p in ("mac", "windows", "linux")
            for j, q, m in product((False, True), repeat=3)
        ),
        _mf_setup_shortcuts_platform_jargon,
    ),
    _mf_setup_shortcuts_platform_jargon,
    ("allow-jargon-copy", "ignore-search-query"),
), _mf_setup_shortcuts_platform_jargon, ("allow-jargon-copy", "ignore-search-query"))


def _mf_setup_sanitize_ts(state, fault):
    raw_present, finite_pos, now_pos, within_skew = state
    if not raw_present:
        return "null"
    if not finite_pos and fault != "allow-nan-neg":
        return "null"
    if not now_pos and fault != "allow-bad-now":
        return "null"
    if not within_skew and fault != "allow-future-ts":
        return "null"
    return "floored_ms"


matrix(SETUP_SHORTCUTS, "m151_mf_setup_sanitize_ts", (
    "export function sanitizePassedTimestamp",
), observable_rows(
    computed_rows(bool_items(4), _mf_setup_sanitize_ts),
    _mf_setup_sanitize_ts,
    ("allow-nan-neg", "allow-bad-now", "allow-future-ts"),
), _mf_setup_sanitize_ts, ("allow-nan-neg", "allow-bad-now", "allow-future-ts"))


def run_checks(*, mutate: bool = False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
