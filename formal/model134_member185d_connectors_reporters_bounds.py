"""Bounded Wave 185D xmtp-member connectors, URL policy, configWrite and reporters (model134).

Anchors only already-merged production files on main (b30b6f9), Wave 185D:
- workers/xmtp-member/src/configWrite/mcpTargets.ts
- workers/xmtp-member/src/connectors/gmailReceipt.ts
- workers/xmtp-member/src/connectors/googleCalendar.ts
- workers/xmtp-member/src/engines/httpUrlPolicy.ts
- workers/xmtp-member/src/helper/agentIntegrations.ts
- workers/xmtp-member/src/helper/workStateReporter.ts
- workers/xmtp-member/src/helper/workstreamHeartbeatReporter.ts

All family IDs use the unique prefix ``m134_`` to avoid collisions.
Deliberately excludes all in-flight PR files (#568/#569/#571).
"""

from collections import defaultdict
import math
import re

from model126_backend178b_delivery_routine_share_bounds import register_matrix

MODEL = "wave197a-member185d-connectors-reporters-bounds"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []

MCP_TARGETS_TS = "workers/xmtp-member/src/configWrite/mcpTargets.ts"
GMAIL_RECEIPT_TS = "workers/xmtp-member/src/connectors/gmailReceipt.ts"
GOOGLE_CALENDAR_TS = "workers/xmtp-member/src/connectors/googleCalendar.ts"
HTTP_URL_POLICY_TS = "workers/xmtp-member/src/engines/httpUrlPolicy.ts"
AGENT_INTEGRATIONS_TS = "workers/xmtp-member/src/helper/agentIntegrations.ts"
WORK_STATE_REPORTER_TS = "workers/xmtp-member/src/helper/workStateReporter.ts"
HEARTBEAT_REPORTER_TS = "workers/xmtp-member/src/helper/workstreamHeartbeatReporter.ts"

_SEAT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_MSG_ID_RE = re.compile(r"^[\x21-\x7E]{1,128}$")
_ATTACHMENT_ID_RE = re.compile(r"^[\x21-\x7E]{1,512}$")
_BASE64URL_RE = re.compile(r"^[A-Za-z0-9_-]*={0,2}$")
_ASCII_CTRL_RE = re.compile(r"[\x00-\x1F\x7F]")
_LOOPBACK_HTTP_RE = re.compile(r"^http://(127\.0\.0\.1|localhost|\[::1\])(:|/|$)", re.IGNORECASE)
_DIGITS_ONLY_RE = re.compile(r"^\d+$")
_AUTHORITY_RE = re.compile(r"^https?://([^/?#]+)", re.IGNORECASE)

GMAIL_LIST_MAX_BYTES = 1024 * 1024
GMAIL_MESSAGE_MAX_BYTES = 8 * 1024 * 1024
GMAIL_ATTACHMENT_RESP_MAX_BYTES = 8 * 1024 * 1024
GMAIL_ATTACHMENT_MAX_BYTES = 5 * 1024 * 1024
GMAIL_ENCODED_MAX_LEN = 7 * 1024 * 1024
GMAIL_MAX_SAFE_MS = 8.64e15
CALENDAR_MAX_BYTES = 1024 * 1024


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
# 1. workers/xmtp-member/src/configWrite/mcpTargets.ts
# ==============================================================================

def _mcp_server_name_model(state, fault):
    seat_id = state
    if fault == "skip-seat-regex":
        return f"parlor-{seat_id}"
    if fault == "allow-leading-dash":
        if not re.match(r"^[A-Za-z0-9_-]{1,64}$", seat_id):
            return "invalid_seat_id"
        return f"parlor-{seat_id}"
    if fault == "allow-len-65":
        if not re.match(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,64}$", seat_id):
            return "invalid_seat_id"
        return f"parlor-{seat_id}"
    if fault == "drop-prefix":
        if not _SEAT_ID_RE.match(seat_id):
            return "invalid_seat_id"
        return seat_id
    if not _SEAT_ID_RE.match(seat_id):
        return "invalid_seat_id"
    return f"parlor-{seat_id}"


MCP_SEAT_FAULTS = ("skip-seat-regex", "allow-leading-dash", "allow-len-65", "drop-prefix")
MCP_SEAT_ITEMS = [
    ("simple", "seat1"),
    ("with-dash", "my-seat-01"),
    ("with-underscore", "seat_alpha_9"),
    ("single-char", "a"),
    ("single-digit", "7"),
    ("len-64", "a" * 64),
    ("len-65", "a" * 65),
    ("empty", ""),
    ("leading-dash", "-seat"),
    ("leading-underscore", "_seat"),
    ("has-space", "seat 1"),
    ("has-slash", "seat/1"),
    ("has-dot", "seat.1"),
    ("has-colon", "seat:1"),
    ("has-newline", "seat\n1"),
    ("has-dotdot", ".."),
    ("unicode", "座位1"),
    ("at-sign", "seat@host"),
    ("trailing-space", "seat1 "),
    ("leading-space", " seat1"),
    ("shell-meta", "seat;rm"),
    ("dollar", "seat$1"),
    ("upper-lower", "SeatAZ09"),
    ("backslash", "seat\\1"),
]

matrix(MCP_TARGETS_TS, "m134_mcp_server_name_for_seat", (
    "export function serverNameForSeat(seatId: string): string {",
    "if (!/^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test(seatId)) throw new ConfigWriteError(\"invalid_seat_id\");",
    "return `parlor-${seatId}`;",
), observable_rows(computed_rows(MCP_SEAT_ITEMS, _mcp_server_name_model), _mcp_server_name_model, MCP_SEAT_FAULTS),
    _mcp_server_name_model, MCP_SEAT_FAULTS, gap=300)


def _mcp_json_entry_model(state, fault):
    has_type_field, has_type_val, oauth_false, has_extra = state
    keys = []
    if has_extra:
        keys.append("extra")
    if fault == "always-type":
        keys.append("type")
    elif has_type_field and has_type_val:
        keys.append("type")
    keys.append("url")
    if fault != "drop-auth-header":
        keys.append("Authorization")
    if fault == "invert-oauth":
        if not oauth_false:
            keys.append("oauth=false")
    elif oauth_false:
        keys.append("oauth=false")
    return tuple(keys)


MCP_JSON_FAULTS = ("always-type", "drop-auth-header", "invert-oauth")
MCP_JSON_ITEMS = [
    (f"tf{int(tf)}-tv{int(tv)}-oa{int(oa)}-ex{int(ex)}", (tf, tv, oa, ex))
    for tf in (False, True)
    for tv in (False, True)
    for oa in (False, True)
    for ex in (False, True)
]

matrix(MCP_TARGETS_TS, "m134_mcp_json_entry_shape", (
    "export function jsonEntry(target: JsonConfigTarget, connection: McpConnection): unknown {",
    "if (target.entry.typeField && target.entry.typeValue) out[target.entry.typeField] = target.entry.typeValue;",
    "out[target.entry.urlField] = connection.url;",
    "out.headers = { Authorization: auth(connection) };",
    "if (target.entry.oauthFalse) out.oauth = false;",
), observable_rows(computed_rows(MCP_JSON_ITEMS, _mcp_json_entry_model), _mcp_json_entry_model, MCP_JSON_FAULTS),
    _mcp_json_entry_model, MCP_JSON_FAULTS, gap=400)


def _mcp_yaml_fields_model(state, fault):
    style, server_name = state
    if style == "goose":
        if fault != "skip-goose-validate" and not _SEAT_ID_RE.match(server_name):
            return ("invalid_seat_id",)
        timeout = "timeout: 30" if fault == "wrong-goose-timeout" else "timeout: 60"
        return ("name", "type: streamable_http", "enabled: true", "uri", timeout, "Authorization")
    if fault == "default-uses-uri":
        return ("type: streamable_http", "uri", "Authorization")
    return ("type: streamable_http", "url", "Authorization")


MCP_YAML_FAULTS = ("skip-goose-validate", "wrong-goose-timeout", "default-uses-uri")
MCP_YAML_ITEMS = [
    ("goose-valid", ("goose", "parlor-seat1")),
    ("goose-bad-dash", ("goose", "-bad")),
    ("goose-bad-space", ("goose", "bad name")),
    ("goose-bad-slash", ("goose", "a/b")),
    ("goose-bad-len65", ("goose", "x" * 65)),
    ("goose-empty", ("goose", "")),
    ("goose-bad-colon", ("goose", "a:b")),
    ("default-valid", ("default", "parlor-seat1")),
    ("default-alt", ("standard", "parlor-a")),
    ("default-empty", ("default", "")),
]

matrix(MCP_TARGETS_TS, "m134_mcp_yaml_fields_shape", (
    "export function yamlFields(target: YamlConfigTarget, connection: McpConnection): string[] {",
    "if (target.entryStyle === \"goose\") {",
    "if (!/^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test(connection.serverName)) throw new ConfigWriteError(\"invalid_seat_id\");",
    "\"timeout: 60\",",
    "`  Authorization: ${q(auth(connection))}`,",
), observable_rows(computed_rows(MCP_YAML_ITEMS, _mcp_yaml_fields_model), _mcp_yaml_fields_model, MCP_YAML_FAULTS),
    _mcp_yaml_fields_model, MCP_YAML_FAULTS, gap=500)


def _mcp_toml_fields_model(state, fault):
    style = state
    if style == "codex-table":
        if fault == "codex-uses-header":
            return ("url", "Authorization")
        return ("url", "bearer_token")
    if fault == "default-uses-underscore":
        return ("name", "type = streamable_http", "url", "Authorization")
    return ("name", "type = streamable-http", "url", "Authorization")


MCP_TOML_FAULTS = ("codex-uses-header", "default-uses-underscore")
MCP_TOML_ITEMS = [
    ("codex-table", "codex-table"),
    ("default-table", "default"),
    ("array-style", "array"),
    ("custom-style", "custom"),
    ("empty-style", ""),
]

matrix(MCP_TARGETS_TS, "m134_mcp_toml_fields_shape", (
    "export function tomlFields(target: TomlConfigTarget, connection: McpConnection): string[] {",
    "if (target.style === \"codex-table\") return [",
    "`bearer_token = ${q(connection.token)}`,",
    "`type = \"streamable-http\"`,",
    "`headers = { Authorization = ${q(auth(connection))} }`,",
), observable_rows(computed_rows(MCP_TOML_ITEMS, _mcp_toml_fields_model), _mcp_toml_fields_model, MCP_TOML_FAULTS),
    _mcp_toml_fields_model, MCP_TOML_FAULTS, gap=400)


# ==============================================================================
# 2. workers/xmtp-member/src/connectors/gmailReceipt.ts
# ==============================================================================

def _gmail_ctor_id_model(state, fault):
    account_id = state
    if fault == "drop-account-suffix":
        return ("gmail-receipt", ("email.receipt",))
    cid = f"gmail-receipt:{account_id}" if account_id else "gmail-receipt"
    return (cid, ("email.receipt",))


GMAIL_CTOR_FAULTS = ("drop-account-suffix",)
GMAIL_CTOR_ITEMS = [
    ("acct-work", "work"),
    ("acct-personal", "personal"),
    ("acct-id-1", "acc_1"),
    ("acct-dash", "us-east"),
    ("acct-uuid", "1234-5678"),
]

matrix(GMAIL_RECEIPT_TS, "m134_gmail_constructor_id_and_scope", (
    "readonly scopes = [\"email.receipt\"];",
    "this.id = options.accountId ? `gmail-receipt:${options.accountId}` : \"gmail-receipt\";",
), observable_rows(computed_rows(GMAIL_CTOR_ITEMS, _gmail_ctor_id_model), _gmail_ctor_id_model, GMAIL_CTOR_FAULTS),
    _gmail_ctor_id_model, GMAIL_CTOR_FAULTS, gap=360)


def _gmail_scope_guard_model(state, fault):
    scope = state
    if fault == "allow-any-scope":
        return "ok"
    return "ok" if scope == "email.receipt" else "unsupported"


GMAIL_SCOPE_FAULTS = ("allow-any-scope",)
GMAIL_SCOPE_ITEMS = [
    ("calendar", "calendar.free_busy"),
    ("empty", ""),
    ("upper", "EMAIL.RECEIPT"),
    ("trailing-space", "email.receipt "),
    ("prefix", "email.receipt.all"),
    ("wildcard", "*"),
    ("email-read", "email.read"),
    ("gmail", "gmail"),
]

matrix(GMAIL_RECEIPT_TS, "m134_gmail_scope_guard", (
    "if (scope !== \"email.receipt\") {",
    "throw new Error(`Unsupported scope: ${scope}`);",
), observable_rows(computed_rows(GMAIL_SCOPE_ITEMS, _gmail_scope_guard_model), _gmail_scope_guard_model, GMAIL_SCOPE_FAULTS),
    _gmail_scope_guard_model, GMAIL_SCOPE_FAULTS, gap=240)


def _gmail_query_guard_model(state, fault):
    query, date_ok = state
    if not isinstance(query, str):
        return "reject"
    if fault != "allow-blank-query" and not query.strip():
        return "reject"
    if fault != "allow-len-201" and len(query) > 200:
        return "reject"
    if fault != "allow-ctrl" and _ASCII_CTRL_RE.search(query):
        return "reject"
    if fault != "ignore-date-range" and not date_ok:
        return "reject"
    return "accept"


GMAIL_QUERY_FAULTS = ("allow-blank-query", "allow-len-201", "allow-ctrl", "ignore-date-range")
GMAIL_QUERY_ITEMS = [
    ("empty-query", ("", True)),
    ("spaces-only", ("   \t", True)),
    ("len-200", ("a" * 200, True)),
    ("len-201", ("a" * 201, True)),
    ("len-250", ("r" * 250, True)),
    ("nul-in-query", ("foo\x00bar", True)),
    ("lf-in-query", ("foo\nbar", True)),
    ("cr-in-query", ("foo\rbar", True)),
    ("esc-in-query", ("foo\x1bbar", True)),
    ("del-in-query", ("foo\x7fbar", True)),
    ("bad-date-range", ("receipt", False)),
    ("bad-date-and-spaces", ("   ", False)),
    ("valid-simple", ("invoice 2026", True)),
]

matrix(GMAIL_RECEIPT_TS, "m134_gmail_query_constraints_guard", (
    "if (typeof query !== \"string\" || !query.trim() || query.length > 200 || /[\\x00-\\x1F\\x7F]/.test(query) ||",
    "hasUnicodeControlText(query) || !isDateRange({ date_from, date_to })) {",
    "throw new Error(\"Invalid receipt query constraints\");",
), observable_rows(computed_rows(GMAIL_QUERY_ITEMS, _gmail_query_guard_model), _gmail_query_guard_model, GMAIL_QUERY_FAULTS),
    _gmail_query_guard_model, GMAIL_QUERY_FAULTS, gap=300)


def _gmail_required_size_model(state, fault):
    val = state
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return "invalid"
    if not math.isfinite(val) or (isinstance(val, float) and not val.is_integer()):
        return "invalid"
    ival = int(val)
    if fault != "allow-neg-size" and ival < 0:
        return "invalid"
    if fault != "allow-over-5mb" and ival > GMAIL_ATTACHMENT_MAX_BYTES:
        return "too_large"
    return ival


GMAIL_SIZE_FAULTS = ("allow-neg-size", "allow-over-5mb")
GMAIL_SIZE_ITEMS = [
    ("zero", 0),
    ("small-42", 42),
    ("exact-5mb", GMAIL_ATTACHMENT_MAX_BYTES),
    ("over-5mb-1", GMAIL_ATTACHMENT_MAX_BYTES + 1),
    ("over-5mb-1mb", GMAIL_ATTACHMENT_MAX_BYTES + 1024 * 1024),
    ("neg-1", -1),
    ("neg-100", -100),
    ("float-val", 1.5),
    ("nan", float("nan")),
    ("inf", float("inf")),
    ("bool-true", True),
    ("str-10", "10"),
    ("none", None),
]

matrix(GMAIL_RECEIPT_TS, "m134_gmail_required_attachment_size", (
    "const GMAIL_ATTACHMENT_MAX_BYTES = 5 * 1024 * 1024;",
    "function requiredAttachmentSize(value: unknown): number {",
    "if (typeof value !== \"number\" || !Number.isSafeInteger(value) || value < 0) {",
    "if (value > GMAIL_ATTACHMENT_MAX_BYTES) throw new Error(\"Receipt attachment is too large\");",
), observable_rows(computed_rows(GMAIL_SIZE_ITEMS, _gmail_required_size_model), _gmail_required_size_model, GMAIL_SIZE_FAULTS),
    _gmail_required_size_model, GMAIL_SIZE_FAULTS, gap=360)


def _gmail_optional_size_model(state, fault):
    is_undef, val = state
    if is_undef:
        return "invalid" if fault == "reject-undefined" else None
    return _gmail_required_size_model(val, None)


GMAIL_OPT_SIZE_FAULTS = ("reject-undefined",)
GMAIL_OPT_SIZE_ITEMS = [
    ("undef", (True, None)),
    ("undef-alt", (True, 0)),
]

matrix(GMAIL_RECEIPT_TS, "m134_gmail_optional_attachment_size", (
    "function optionalAttachmentSize(value: unknown): number | null {",
    "return value === undefined ? null : requiredAttachmentSize(value);",
), observable_rows(computed_rows(GMAIL_OPT_SIZE_ITEMS, _gmail_optional_size_model), _gmail_optional_size_model, GMAIL_OPT_SIZE_FAULTS),
    _gmail_optional_size_model, GMAIL_OPT_SIZE_FAULTS, gap=240)


def _gmail_strict_b64url_model(state, fault):
    import base64
    encoded = state
    if not _BASE64URL_RE.match(encoded):
        return "invalid"
    unpadded = encoded.rstrip("=")
    pad_len = len(encoded) - len(unpadded)
    expected_pad = (4 - (len(unpadded) % 4)) % 4
    if fault != "skip-len-mod1" and len(unpadded) % 4 == 1:
        return "invalid"
    if fault != "skip-pad-check" and pad_len > 0 and pad_len != expected_pad:
        return "invalid"
    padded = unpadded + ("=" * expected_pad)
    try:
        raw = base64.urlsafe_b64decode(padded)
    except Exception:
        return "invalid"
    roundtrip = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    if fault != "skip-roundtrip" and roundtrip != unpadded:
        return "invalid"
    return len(raw)


GMAIL_B64_FAULTS = ("skip-len-mod1", "skip-pad-check", "skip-roundtrip")
GMAIL_B64_ITEMS = [
    ("empty", ""),
    ("valid-ab", "YWI"),
    ("valid-ab-pad", "YWI="),
    ("valid-a", "YQ"),
    ("valid-a-pad", "YQ=="),
    ("valid-abc", "YWJj"),
    ("mod1-a", "A"),
    ("mod1-abcde", "ABCDE"),
    ("mod1-pad", "A==="),
    ("bad-pad-single", "YQ="),
    ("bad-pad-double-on-3", "YWI=="),
    ("bad-pad-on-4", "YWJj="),
    ("bad-pad-double-on-4", "YWJj=="),
    ("noncanonical-ab", "YR"),
    ("noncanonical-a", "YR=="),
    ("noncanonical-abc", "YWL"),
    ("noncanonical-1", "AB"),
    ("noncanonical-2", "AQ"),
    ("invalid-plus", "ab+c"),
    ("invalid-slash", "ab/c"),
    ("invalid-space", "ab c"),
    ("invalid-triple-eq", "a==="),
    ("urlsafe-dash-under", "-_-_"),
    ("noncanonical-tail-3", "AAAB"),
]

matrix(GMAIL_RECEIPT_TS, "m134_gmail_strict_base64url", (
    "function decodeStrictBase64Url(encoded: string, invalidMessage: string): Buffer {",
    "if (!/^[A-Za-z0-9_-]*={0,2}$/.test(encoded)) throw new Error(invalidMessage);",
    "if (unpadded.length % 4 === 1 || (paddingLength > 0 && paddingLength !== expectedPadding)) {",
    "if (bytes.toString(\"base64url\") !== unpadded) throw new Error(invalidMessage);",
), observable_rows(computed_rows(GMAIL_B64_ITEMS, _gmail_strict_b64url_model), _gmail_strict_b64url_model, GMAIL_B64_FAULTS),
    _gmail_strict_b64url_model, GMAIL_B64_FAULTS, gap=500)


def _gmail_msg_id_model(state, fault):
    msg_id = state
    if not isinstance(msg_id, str):
        return "reject"
    if not _MSG_ID_RE.match(msg_id):
        return "reject"
    if fault != "allow-dots" and msg_id in (".", ".."):
        return "reject"
    return "accept"


GMAIL_MSG_FAULTS = ("allow-dots",)
GMAIL_MSG_ITEMS = [
    ("single-dot", "."),
    ("double-dot", ".."),
]

matrix(GMAIL_RECEIPT_TS, "m134_gmail_msg_id_dot_guard", (
    "const msgId = listData?.messages?.[0]?.id;",
    "if (typeof msgId !== \"string\" || !/^[\\x21-\\x7E]{1,128}$/.test(msgId) || msgId === \".\" || msgId === \"..\") {",
    "throw new Error(\"No matching receipt email found\");",
), observable_rows(computed_rows(GMAIL_MSG_ITEMS, _gmail_msg_id_model), _gmail_msg_id_model, GMAIL_MSG_FAULTS),
    _gmail_msg_id_model, GMAIL_MSG_FAULTS, gap=240)


def _gmail_internal_date_model(state, fault):
    raw = state
    if isinstance(raw, bool):
        return "invalid"
    if isinstance(raw, (int, float)):
        ms = raw
    elif isinstance(raw, str) and _DIGITS_ONLY_RE.match(raw):
        ms = int(raw)
    else:
        return "invalid"
    if not math.isfinite(ms) or (isinstance(ms, float) and not ms.is_integer()):
        return "invalid"
    if fault != "allow-neg-ts" and ms < 0:
        return "invalid"
    if fault != "allow-over-max-ts" and ms > GMAIL_MAX_SAFE_MS:
        return "invalid"
    return int(ms)


GMAIL_TS_FAULTS = ("allow-neg-ts", "allow-over-max-ts")
GMAIL_TS_ITEMS = [
    ("neg-1", -1),
    ("neg-1000", -1000),
    ("over-max-1", int(GMAIL_MAX_SAFE_MS) + 1),
    ("over-max-str", str(int(GMAIL_MAX_SAFE_MS) + 1)),
    ("over-max-big", int(GMAIL_MAX_SAFE_MS) + 10_000),
    ("neg-epoch", -86_400_000),
]

matrix(GMAIL_RECEIPT_TS, "m134_gmail_internal_date_bounds", (
    "const rawInternalDate = msgData?.internalDate;",
    "if (!Number.isSafeInteger(internalMs) || internalMs < 0 || internalMs > 8.64e15) {",
    "throw new Error(\"Gmail receipt timestamp is malformed\");",
), observable_rows(computed_rows(GMAIL_TS_ITEMS, _gmail_internal_date_model), _gmail_internal_date_model, GMAIL_TS_FAULTS),
    _gmail_internal_date_model, GMAIL_TS_FAULTS, gap=360)


def _gmail_mime_tree_model(state, fault):
    depth, count, parts_is_array = state
    if fault != "skip-depth-cap" and depth > 16:
        return "too_large"
    if fault != "skip-count-cap" and count >= 512:
        return "too_large"
    if fault != "skip-array-check" and not parts_is_array:
        return "malformed"
    return "ok"


GMAIL_MIME_FAULTS = ("skip-depth-cap", "skip-count-cap", "skip-array-check")
GMAIL_MIME_ITEMS = [
    ("depth-16-ok", (16, 10, True)),
    ("depth-17-reject", (17, 10, True)),
    ("depth-20-reject", (20, 1, True)),
    ("depth-32-reject", (32, 5, True)),
    ("count-511-ok", (2, 511, True)),
    ("count-512-reject", (2, 512, True)),
    ("count-600-reject", (0, 600, True)),
    ("non-array-d0", (0, 0, False)),
    ("non-array-d5", (5, 50, False)),
    ("depth-17-and-non-array", (17, 10, False)),
    ("count-512-and-non-array", (3, 512, False)),
    ("depth-18-count-513", (18, 513, True)),
]

matrix(GMAIL_RECEIPT_TS, "m134_gmail_mime_tree_bounds", (
    "if (depth > 16 || parts.length >= 512) throw new Error(\"Gmail message MIME tree is too large\");",
    "if (!Array.isArray(part.parts)) throw new Error(\"Gmail message MIME tree is malformed\");",
), observable_rows(computed_rows(GMAIL_MIME_ITEMS, _gmail_mime_tree_model), _gmail_mime_tree_model, GMAIL_MIME_FAULTS),
    _gmail_mime_tree_model, GMAIL_MIME_FAULTS, gap=300)


def _gmail_attachment_check_model(state, fault):
    att_id, enc_len, byte_len, declared_size, resp_size = state
    if att_id is not None:
        if fault != "allow-bad-att-id" and (att_id in (".", "..") or not _ATTACHMENT_ID_RE.match(att_id)):
            return "bad_id"
    if fault != "skip-enc-cap" and enc_len > GMAIL_ENCODED_MAX_LEN:
        return "enc_too_large"
    if fault != "skip-bytes-cap" and byte_len > GMAIL_ATTACHMENT_MAX_BYTES:
        return "bytes_too_large"
    if fault != "skip-declared-match" and byte_len != declared_size:
        return "size_mismatch"
    if fault != "skip-resp-match" and resp_size is not None and byte_len != resp_size:
        return "size_mismatch"
    return "ok"


GMAIL_ATT_FAULTS = ("allow-bad-att-id", "skip-enc-cap", "skip-bytes-cap", "skip-declared-match", "skip-resp-match")
GMAIL_ATT_ITEMS = [
    ("dot-id", (".", 10, 4, 4, None)),
    ("dotdot-id", ("..", 10, 4, 4, None)),
    ("empty-id", ("", 10, 4, 4, None)),
    ("space-id", ("att 1", 10, 4, 4, None)),
    ("id-len-513", ("a" * 513, 10, 4, 4, None)),
    ("ctrl-id", ("att\x001", 10, 4, 4, None)),
    ("enc-over-7mb", ("att1", GMAIL_ENCODED_MAX_LEN + 1, 100, 100, None)),
    ("enc-8mb", ("att1", 8 * 1024 * 1024, 100, 100, None)),
    ("bytes-over-5mb", ("att1", 7 * 1024 * 1024, GMAIL_ATTACHMENT_MAX_BYTES + 1, GMAIL_ATTACHMENT_MAX_BYTES + 1, None)),
    ("bytes-6mb", ("att1", 7 * 1024 * 1024, 6 * 1024 * 1024, 6 * 1024 * 1024, None)),
    ("declared-mismatch-hi", ("att1", 100, 50, 60, None)),
    ("declared-mismatch-lo", ("att1", 100, 50, 40, None)),
    ("resp-mismatch-hi", ("att1", 100, 50, 50, 60)),
    ("resp-mismatch-lo", ("att1", 100, 50, 50, 40)),
    ("inline-declared-mismatch", (None, 20, 10, 11, None)),
    ("inline-enc-over-7mb", (None, GMAIL_ENCODED_MAX_LEN + 5, 10, 10, None)),
    ("inline-bytes-over-5mb", (None, 1000, GMAIL_ATTACHMENT_MAX_BYTES + 10, GMAIL_ATTACHMENT_MAX_BYTES + 10, None)),
    ("valid-att-id-512", ("a" * 512, 100, 50, 50, 50)),
    ("slash-id-ok", ("att/1", 100, 50, 50, 51)),
]

matrix(GMAIL_RECEIPT_TS, "m134_gmail_attachment_integrity_checks", (
    "const GMAIL_ATTACHMENT_ID_RE = /^[\\x21-\\x7E]{1,512}$/;",
    "if (typeof encoded !== \"string\" || encoded.length > 7 * 1024 * 1024) {",
    "if (bytes.length > 5 * 1024 * 1024) throw new Error(\"Receipt attachment is too large\");",
    "if (bytes.length !== declaredSize || (responseSize !== null && bytes.length !== responseSize)) {",
), observable_rows(computed_rows(GMAIL_ATT_ITEMS, _gmail_attachment_check_model), _gmail_attachment_check_model, GMAIL_ATT_FAULTS),
    _gmail_attachment_check_model, GMAIL_ATT_FAULTS, gap=8000)


def _gmail_response_caps_model(state, fault):
    kind, size = state
    limit = GMAIL_LIST_MAX_BYTES if kind == "list" else GMAIL_MESSAGE_MAX_BYTES if kind == "message" else GMAIL_ATTACHMENT_RESP_MAX_BYTES
    if fault == "double-cap":
        limit *= 2
    return "reject" if size > limit else "ok"


GMAIL_CAP_FAULTS = ("double-cap",)
GMAIL_CAP_ITEMS = [
    ("list-over-1", ("list", GMAIL_LIST_MAX_BYTES + 1)),
    ("list-2mb", ("list", 2 * 1024 * 1024)),
    ("msg-over-1", ("message", GMAIL_MESSAGE_MAX_BYTES + 1)),
    ("msg-12mb", ("message", 12 * 1024 * 1024)),
    ("att-over-1", ("attachment", GMAIL_ATTACHMENT_RESP_MAX_BYTES + 1)),
    ("att-10mb", ("attachment", 10 * 1024 * 1024)),
]

matrix(GMAIL_RECEIPT_TS, "m134_gmail_response_byte_caps", (
    "const GMAIL_LIST_RESPONSE_MAX_BYTES = 1024 * 1024;",
    "const GMAIL_MESSAGE_RESPONSE_MAX_BYTES = 8 * 1024 * 1024;",
    "const GMAIL_ATTACHMENT_RESPONSE_MAX_BYTES = 8 * 1024 * 1024;",
), observable_rows(computed_rows(GMAIL_CAP_ITEMS, _gmail_response_caps_model), _gmail_response_caps_model, GMAIL_CAP_FAULTS),
    _gmail_response_caps_model, GMAIL_CAP_FAULTS, gap=240)


def _gmail_subject_fallback_model(state, fault):
    raw_subject = state
    if isinstance(raw_subject, str):
        return raw_subject[:200]
    return "" if fault == "empty-subject-fallback" else "无主题"


GMAIL_SUBJ_FAULTS = ("empty-subject-fallback",)
GMAIL_SUBJ_ITEMS = [
    ("missing-none", None),
    ("missing-int", 123),
    ("missing-list", ()),
    ("missing-bool", False),
]

matrix(GMAIL_RECEIPT_TS, "m134_gmail_subject_fallback", (
    "const subject = typeof subjectHeader?.value === \"string\" ? subjectHeader.value : \"无主题\";",
), observable_rows(computed_rows(GMAIL_SUBJ_ITEMS, _gmail_subject_fallback_model), _gmail_subject_fallback_model, GMAIL_SUBJ_FAULTS),
    _gmail_subject_fallback_model, GMAIL_SUBJ_FAULTS, gap=120)


# ==============================================================================
# 3. workers/xmtp-member/src/connectors/googleCalendar.ts
# ==============================================================================

def _cal_ctor_id_model(state, fault):
    account_id = state
    if fault == "drop-account-id":
        return ("google-calendar", ("calendar.free_busy",))
    cid = f"google-calendar:{account_id}" if account_id else "google-calendar"
    return (cid, ("calendar.free_busy",))


CAL_CTOR_FAULTS = ("drop-account-id",)
CAL_CTOR_ITEMS = [
    ("acct-primary", "primary"),
    ("acct-work", "work"),
    ("acct-team", "team-1"),
    ("acct-num", "42"),
    ("acct-empty", ""),
]

matrix(GOOGLE_CALENDAR_TS, "m134_calendar_constructor_id_and_scope", (
    "readonly scopes = [\"calendar.free_busy\"];",
    "this.id = options.accountId ? `google-calendar:${options.accountId}` : \"google-calendar\";",
), observable_rows(computed_rows(CAL_CTOR_ITEMS, _cal_ctor_id_model), _cal_ctor_id_model, CAL_CTOR_FAULTS),
    _cal_ctor_id_model, CAL_CTOR_FAULTS, gap=360)


def _cal_scope_guard_model(state, fault):
    scope = state
    if fault == "allow-any-scope":
        return "ok"
    return "ok" if scope == "calendar.free_busy" else "unsupported"


CAL_SCOPE_FAULTS = ("allow-any-scope",)
CAL_SCOPE_ITEMS = [
    ("email", "email.receipt"),
    ("empty", ""),
    ("upper", "CALENDAR.FREE_BUSY"),
    ("read", "calendar.read"),
    ("events", "calendar.events"),
    ("trailing-space", "calendar.free_busy "),
    ("wildcard", "*"),
]

matrix(GOOGLE_CALENDAR_TS, "m134_calendar_scope_guard", (
    "if (scope !== \"calendar.free_busy\") {",
    "throw new Error(`Unsupported scope: ${scope}`);",
), observable_rows(computed_rows(CAL_SCOPE_ITEMS, _cal_scope_guard_model), _cal_scope_guard_model, CAL_SCOPE_FAULTS),
    _cal_scope_guard_model, CAL_SCOPE_FAULTS, gap=240)


def _cal_day_bounds_model(state, fault):
    date_from, date_to = state
    time_min = f"{date_from}T00:00:00.000Z"
    time_max = f"{date_to}T00:00:00.000Z" if fault == "start-of-day-max" else f"{date_to}T23:59:59.999Z"
    return (time_min, time_max)


CAL_BOUNDS_FAULTS = ("start-of-day-max",)
CAL_BOUNDS_ITEMS = [
    ("same-day", ("2026-12-20", "2026-12-20")),
    ("two-days", ("2026-12-20", "2026-12-21")),
    ("year-end", ("2026-12-31", "2027-01-01")),
    ("leap-day", ("2028-02-28", "2028-02-29")),
    ("week", ("2026-06-01", "2026-06-07")),
]

matrix(GOOGLE_CALENDAR_TS, "m134_calendar_utc_day_bounds", (
    "const timeMin = `${range.date_from}T00:00:00.000Z`;",
    "const timeMax = `${range.date_to}T23:59:59.999Z`;",
), observable_rows(computed_rows(CAL_BOUNDS_ITEMS, _cal_day_bounds_model), _cal_day_bounds_model, CAL_BOUNDS_FAULTS),
    _cal_day_bounds_model, CAL_BOUNDS_FAULTS, gap=160)


def _cal_payload_guard_model(state, fault):
    has_calendar, errors_kind, busy_is_array, busy_count, max_slots = state
    if not has_calendar:
        return "unknown"
    if errors_kind == "nonempty" and fault != "ignore-errors":
        return "unknown"
    if errors_kind == "nonarray" and fault != "ignore-nonarray-errors":
        return "unknown"
    if not busy_is_array and fault != "ignore-bad-busy":
        return "unknown"
    if busy_count > max_slots and fault != "ignore-max-slots":
        return "too_large"
    return "ok"


CAL_PAYLOAD_FAULTS = ("ignore-errors", "ignore-nonarray-errors", "ignore-bad-busy", "ignore-max-slots")
CAL_PAYLOAD_ITEMS = [
    ("has-errors", (True, "nonempty", True, 0, 100)),
    ("has-errors-and-busy", (True, "nonempty", True, 5, 100)),
    ("nonarray-errors-str", (True, "nonarray", True, 0, 100)),
    ("nonarray-errors-obj", (True, "nonarray", True, 2, 100)),
    ("busy-not-array", (True, "none", False, 0, 100)),
    ("busy-not-array-empty-err", (True, "empty", False, 0, 100)),
    ("busy-over-max-1", (True, "none", True, 101, 100)),
    ("busy-over-max-250", (True, "empty", True, 250, 100)),
    ("errors-plus-over-max", (True, "nonempty", True, 101, 100)),
    ("nonarray-plus-over-max", (True, "nonarray", True, 101, 100)),
    ("busy-over-500", (True, "none", True, 501, 500)),
]

matrix(GOOGLE_CALENDAR_TS, "m134_calendar_payload_and_errors_guard", (
    "if (!calendar || calendar.errors?.length || !Array.isArray(calendar.busy)) {",
    "if (calendar.errors != null && !Array.isArray(calendar.errors)) {",
    "if (calendar.busy.length > MAX_BUSY_SLOTS) {",
), observable_rows(computed_rows(CAL_PAYLOAD_ITEMS, _cal_payload_guard_model), _cal_payload_guard_model, CAL_PAYLOAD_FAULTS),
    _cal_payload_guard_model, CAL_PAYLOAD_FAULTS, gap=360)


def _cal_slot_order_model(state, fault):
    start_valid, end_valid, start_ms, end_ms = state
    if fault != "skip-instant-valid" and (not start_valid or not end_valid):
        return "malformed"
    if fault == "allow-zero-duration":
        if end_ms < start_ms:
            return "malformed"
    elif fault == "skip-order-check":
        pass
    else:
        if end_ms <= start_ms:
            return "malformed"
    return "ok"


CAL_SLOT_FAULTS = ("skip-instant-valid", "allow-zero-duration", "skip-order-check")
CAL_SLOT_ITEMS = [
    ("bad-start", (False, True, 1000, 2000)),
    ("bad-end", (True, False, 1000, 2000)),
    ("both-bad", (False, False, 1000, 2000)),
    ("equal-ts", (True, True, 1000, 1000)),
    ("equal-zero", (True, True, 0, 0)),
    ("reversed-1ms", (True, True, 1001, 1000)),
    ("reversed-1h", (True, True, 7200, 3600)),
    ("reversed-1d", (True, True, 86400, 0)),
    ("bad-start-reversed", (False, True, 2000, 1000)),
    ("bad-end-equal", (True, False, 500, 500)),
]

matrix(GOOGLE_CALENDAR_TS, "m134_calendar_busy_slot_validation", (
    "if (!validBusyInstant(b?.start) || !validBusyInstant(b?.end)) {",
    "const startMs = busyInstantMs(b.start);",
    "const endMs = busyInstantMs(b.end);",
    "if (endMs <= startMs) throw new Error(\"Google Calendar busy slot is malformed\");",
), observable_rows(computed_rows(CAL_SLOT_ITEMS, _cal_slot_order_model), _cal_slot_order_model, CAL_SLOT_FAULTS),
    _cal_slot_order_model, CAL_SLOT_FAULTS, gap=300)


def _cal_sort_and_cap_model(state, fault):
    starts = state
    return starts if fault == "skip-sort" else tuple(sorted(starts))


CAL_SORT_FAULTS = ("skip-sort",)
CAL_SORT_ITEMS = [
    ("two-reversed", ("2026-12-20T15:00:00.000Z", "2026-12-20T09:00:00.000Z")),
    ("three-mixed", ("2026-12-20T12:00:00.000Z", "2026-12-20T08:00:00.000Z", "2026-12-20T10:00:00.000Z")),
    ("cross-day", ("2026-12-21T01:00:00.000Z", "2026-12-20T23:00:00.000Z")),
    ("four-items", ("d", "b", "c", "a")),
]

matrix(GOOGLE_CALENDAR_TS, "m134_calendar_busy_sorted_by_start", (
    ".sort((a: { start: string }, b: { start: string }) => a.start.localeCompare(b.start));",
), observable_rows(computed_rows(CAL_SORT_ITEMS, _cal_sort_and_cap_model), _cal_sort_and_cap_model, CAL_SORT_FAULTS),
    _cal_sort_and_cap_model, CAL_SORT_FAULTS, gap=120)


def _cal_response_cap_model(state, fault):
    size = state
    limit = CALENDAR_MAX_BYTES * 2 if fault == "double-cap" else CALENDAR_MAX_BYTES
    return "reject" if size > limit else "ok"


CAL_CAP_FAULTS = ("double-cap",)
CAL_CAP_ITEMS = [
    ("over-1", CALENDAR_MAX_BYTES + 1),
    ("over-512k", CALENDAR_MAX_BYTES + 512 * 1024),
    ("exact-2mb", 2 * CALENDAR_MAX_BYTES),
]

matrix(GOOGLE_CALENDAR_TS, "m134_calendar_response_byte_cap", (
    "const CALENDAR_RESPONSE_MAX_BYTES = 1024 * 1024;",
    "const data: any = await readJsonResponseBounded(res, CALENDAR_RESPONSE_MAX_BYTES);",
), observable_rows(computed_rows(CAL_CAP_ITEMS, _cal_response_cap_model), _cal_response_cap_model, CAL_CAP_FAULTS),
    _cal_response_cap_model, CAL_CAP_FAULTS, gap=2400)


# ==============================================================================
# 4. workers/xmtp-member/src/engines/httpUrlPolicy.ts
# ==============================================================================

def _http_url_policy_model(state, fault):
    from urllib.parse import urlsplit
    raw = state
    trimmed = raw.strip()
    if not trimmed:
        return False
    m = _AUTHORITY_RE.match(trimmed)
    authority = m.group(1) if m else ""
    if fault != "allow-userinfo" and "@" in authority:
        return False
    if fault != "allow-authority-ctrl" and _ASCII_CTRL_RE.search(authority):
        return False
    try:
        parsed = urlsplit(trimmed)
    except ValueError:
        return False
    if not parsed.hostname:
        return False
    if fault != "allow-userinfo" and (parsed.username or parsed.password):
        return False
    scheme = parsed.scheme.lower()
    if scheme == "https":
        if fault != "allow-nonexact-https" and not re.match(r"^https://", trimmed, re.IGNORECASE):
            return False
        return True
    if scheme == "http":
        if fault == "allow-public-http":
            return True
        if fault == "loose-loopback":
            return trimmed.lower().startswith(("http://127.0.0.1", "http://localhost", "http://[::1]"))
        return bool(_LOOPBACK_HTTP_RE.match(trimmed))
    if fault == "allow-ws":
        return scheme in ("ws", "wss")
    return False


URL_FAULTS = ("allow-userinfo", "allow-authority-ctrl", "allow-public-http", "loose-loopback", "allow-ws")
URL_ITEMS = [
    ("https-public", "https://api.example.com/v1"),
    ("https-port", "https://api.example.com:8443/hook"),
    ("https-upper", "HTTPS://EXAMPLE.COM/api"),
    ("https-userinfo", "https://user:pass@example.com/v1"),
    ("https-at-only", "https://evil@example.com/v1"),
    ("https-ctrl-nul", "https://exa\x00mple.com/v1"),
    ("https-ctrl-tab", "https://exa\tmple.com/v1"),
    ("https-ctrl-del", "https://exa\x7fmple.com/v1"),
    ("http-loopback-ip", "http://127.0.0.1:11434/api"),
    ("http-loopback-ip-slash", "http://127.0.0.1/"),
    ("http-loopback-ip-bare", "http://127.0.0.1"),
    ("http-localhost-port", "http://localhost:8000/v1"),
    ("http-localhost-bare", "http://localhost"),
    ("http-localhost-upper", "HTTP://LOCALHOST:3000"),
    ("http-ipv6-loopback", "http://[::1]:11434/v1"),
    ("http-ipv6-bare", "http://[::1]"),
    ("http-public-domain", "http://example.com/v1"),
    ("http-public-ip", "http://8.8.8.8/v1"),
    ("http-private-10", "http://10.0.0.1:8080"),
    ("http-private-192", "http://192.168.1.1/hook"),
    ("http-zero-addr", "http://0.0.0.0:8080"),
    ("http-spoof-localhost", "http://localhost.evil.com/v1"),
    ("http-spoof-127", "http://127.0.0.1.evil.com/v1"),
    ("http-spoof-ipv6", "http://[::1].evil.com/v1"),
    ("http-loopback-userinfo", "http://user@127.0.0.1:8080"),
    ("http-loopback-pass", "http://user:pw@localhost:8080"),
    ("http-loopback-ctrl", "http://local\nhost:8080"),
    ("http-loopback-at-public", "http://127.0.0.1@example.com"),
    ("ws-public", "ws://example.com/socket"),
    ("wss-public", "wss://example.com/socket"),
    ("ws-localhost", "ws://localhost:8080"),
    ("ftp-url", "ftp://example.com/file"),
    ("file-url", "file:///etc/passwd"),
    ("empty", ""),
    ("whitespace", "   "),
    ("no-host", "https:///path"),
]

matrix(HTTP_URL_POLICY_TS, "m134_http_url_policy_https_or_loopback", (
    "const LOOPBACK_HTTP_RE = /^http:\\/\\/(127\\.0\\.0\\.1|localhost|\\[::1\\])(:|\\/|$)/i;",
    "if (authority.includes(\"@\") || /[\\x00-\\x1F\\x7F]/.test(authority)) return false;",
    "if (!parsed.hostname || parsed.username || parsed.password) return false;",
    "if (parsed.protocol === \"https:\") return /^https:\\/\\//i.test(trimmed);",
    "if (parsed.protocol === \"http:\") return LOOPBACK_HTTP_RE.test(trimmed);",
), observable_rows(computed_rows(URL_ITEMS, _http_url_policy_model), _http_url_policy_model, URL_FAULTS),
    _http_url_policy_model, URL_FAULTS, gap=500)


# ==============================================================================
# 5. workers/xmtp-member/src/helper/agentIntegrations.ts
# ==============================================================================

def _ai_format_of_model(state, fault):
    mode, first_format = state
    if mode == "copy-only" and fault != "ignore-copy-only-mode":
        return "copy-only"
    if first_format is None:
        return "json" if fault == "fallback-json" else "copy-only"
    return first_format


AI_FMT_FAULTS = ("ignore-copy-only-mode", "fallback-json")
AI_FMT_ITEMS = [
    ("copy-only-json", ("copy-only", "json")),
    ("copy-only-yaml", ("copy-only", "yaml")),
    ("copy-only-toml", ("copy-only", "toml")),
    ("file-first-missing", ("file-first", None)),
    ("copy-only-missing", ("copy-only", None)),
]

matrix(AGENT_INTEGRATIONS_TS, "m134_ai_format_of", (
    "function formatOf(spec: PersonalAgentSpec): ConfigFormat {",
    "if (spec.registration.mode === \"copy-only\") return \"copy-only\";",
    "return spec.configTargets[0]?.format ?? \"copy-only\";",
), observable_rows(computed_rows(AI_FMT_ITEMS, _ai_format_of_model), _ai_format_of_model, AI_FMT_FAULTS),
    _ai_format_of_model, AI_FMT_FAULTS, gap=240)


def _ai_actions_of_model(state, fault):
    mode = state
    if mode == "file-first":
        return ("copy-config",) if fault == "omit-install-remove" else ("install-mcp", "remove-mcp", "copy-config")
    return ("install-mcp", "remove-mcp", "copy-config") if fault == "allow-write-copy-only" else ("copy-config",)


AI_ACT_FAULTS = ("omit-install-remove", "allow-write-copy-only")
AI_ACT_ITEMS = [
    ("file-first", "file-first"),
    ("copy-only", "copy-only"),
    ("unknown-mode", "other"),
]

matrix(AGENT_INTEGRATIONS_TS, "m134_ai_actions_of", (
    "function actionsOf(spec: PersonalAgentSpec): AgentIntegrationView[\"supportedActions\"] {",
    "return spec.registration.mode === \"file-first\" ? [\"install-mcp\", \"remove-mcp\", \"copy-config\"] : [\"copy-config\"];",
), observable_rows(computed_rows(AI_ACT_ITEMS, _ai_actions_of_model), _ai_actions_of_model, AI_ACT_FAULTS),
    _ai_actions_of_model, AI_ACT_FAULTS, gap=200)


def _ai_seat_id_body_model(state, fault):
    kind, val = state
    if kind != "dict":
        return (400, "seat_id_required")
    if fault != "skip-has-own" and val == "__missing__":
        return (400, "seat_id_required")
    if not isinstance(val, str):
        return (400, "seat_id_required")
    if fault != "skip-regex" and not _SEAT_ID_RE.match(val):
        return (400, "invalid_seat_id")
    return (200, val)


AI_SEAT_FAULTS = ("skip-has-own", "skip-regex")
AI_SEAT_ITEMS = [
    ("missing-key", ("dict", "__missing__")),
    ("empty", ("dict", "")),
    ("leading-dash", ("dict", "-seat")),
    ("leading-underscore", ("dict", "_seat")),
    ("space", ("dict", "seat 1")),
    ("slash", ("dict", "seat/1")),
    ("dot", ("dict", "seat.1")),
    ("len-65", ("dict", "a" * 65)),
    ("unicode", ("dict", "席位")),
    ("newline", ("dict", "seat\n1")),
]

matrix(AGENT_INTEGRATIONS_TS, "m134_ai_seat_id_from_body", (
    "function seatIdFromBody(body: unknown): string {",
    "if (!body || typeof body !== \"object\" || Array.isArray(body) || !Object.hasOwn(body, \"seatId\") || typeof (body as any).seatId !== \"string\") throw new HelperHttpError(400, \"seat_id_required\");",
    "if (!/^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test(seatId)) throw new HelperHttpError(400, \"invalid_seat_id\");",
), observable_rows(computed_rows(AI_SEAT_ITEMS, _ai_seat_id_body_model), _ai_seat_id_body_model, AI_SEAT_FAULTS),
    _ai_seat_id_body_model, AI_SEAT_FAULTS, gap=300)


def _ai_confirm_model(state, fault):
    is_obj, has_confirm, confirm_val, has_method, method_val = state
    if not is_obj or not has_confirm:
        return (400, "confirmation_required")
    if fault == "truthy-confirm":
        if not confirm_val:
            return (400, "confirmation_required")
    else:
        if confirm_val is not True:
            return (400, "confirmation_required")
    if fault != "ignore-method" and has_method and method_val != "auto":
        return (400, "unsupported_method")
    return (200, "ok")


AI_CONF_FAULTS = ("truthy-confirm", "ignore-method")
AI_CONF_ITEMS = [
    ("confirm-str-true", (True, True, "true", False, None)),
    ("confirm-int-1", (True, True, 1, False, None)),
    ("confirm-nonempty-str", (True, True, "yes", False, None)),
    ("method-manual", (True, True, True, True, "manual")),
    ("method-copy", (True, True, True, True, "copy")),
    ("method-empty", (True, True, True, True, "")),
    ("method-none", (True, True, True, True, None)),
    ("method-upper", (True, True, True, True, "AUTO")),
    ("method-shell", (True, True, True, True, "cli")),
]

matrix(AGENT_INTEGRATIONS_TS, "m134_ai_require_confirmation", (
    "function requireConfirmation(body: unknown): void {",
    "if (!body || typeof body !== \"object\" || !Object.hasOwn(body, \"confirm\") || (body as any).confirm !== true) throw new HelperHttpError(400, \"confirmation_required\");",
    "if (\"method\" in body && (body as any).method !== \"auto\") throw new HelperHttpError(400, \"unsupported_method\");",
), observable_rows(computed_rows(AI_CONF_ITEMS, _ai_confirm_model), _ai_confirm_model, AI_CONF_FAULTS),
    _ai_confirm_model, AI_CONF_FAULTS, gap=300)


def _ai_config_error_status_model(state, fault):
    is_config_err, code = state
    if not is_config_err:
        return (500, "agent_integration_failed")
    if code in ("copy_only", "unsupported_agent"):
        return (422, code) if fault == "collapse-to-422" else (409, code)
    if code == "mcp_connection_unavailable":
        return (422, code) if fault == "collapse-to-422" else (409, code)
    return (500, code) if fault == "default-500" else (422, code)


AI_ERR_FAULTS = ("collapse-to-422", "default-500")
AI_ERR_ITEMS = [
    ("copy-only", (True, "copy_only")),
    ("unsupported-agent", (True, "unsupported_agent")),
    ("mcp-unavailable", (True, "mcp_connection_unavailable")),
    ("invalid-seat-id", (True, "invalid_seat_id")),
    ("parse-failed", (True, "parse_failed")),
    ("symlink-detected", (True, "symlink_detected")),
]

matrix(AGENT_INTEGRATIONS_TS, "m134_ai_config_error_status_mapping", (
    "function configError(err: unknown): never {",
    "if (err instanceof ConfigWriteError) {",
    "const status = err.code === \"copy_only\" || err.code === \"unsupported_agent\" ? 409 : err.code === \"mcp_connection_unavailable\" ? 409 : 422;",
    "throw new HelperHttpError(500, \"agent_integration_failed\");",
), observable_rows(computed_rows(AI_ERR_ITEMS, _ai_config_error_status_model), _ai_config_error_status_model, AI_ERR_FAULTS),
    _ai_config_error_status_model, AI_ERR_FAULTS, gap=300)


def _ai_integration_state_model(state, fault):
    copy_only, has_config, probe_state = state
    if copy_only:
        return "not-configured" if fault == "hide-copy-only" else "copy-only"
    if not has_config:
        return "not-configured"
    if probe_state == "failed":
        return "configured" if fault == "hide-probe-failure" else "configured-but-probe-failed"
    return "configured"


AI_STATE_FAULTS = ("hide-copy-only", "hide-probe-failure")
AI_STATE_ITEMS = [
    ("copy-only-noconf-pass", (True, False, "passed")),
    ("copy-only-conf-fail", (True, True, "failed")),
    ("copy-only-noconf-unavail", (True, False, "unavailable")),
    ("file-conf-failed", (False, True, "failed")),
    ("file-conf-passed-alt", (True, False, "passed")),
]

matrix(AGENT_INTEGRATIONS_TS, "m134_ai_integration_state_matrix", (
    "const integrationState = copyOnly ? \"copy-only\" : hasConfig",
    "? det.probeState === \"failed\" ? \"configured-but-probe-failed\" : \"configured\"",
    ": \"not-configured\";",
), observable_rows(computed_rows(AI_STATE_ITEMS, _ai_integration_state_model), _ai_integration_state_model, AI_STATE_FAULTS),
    _ai_integration_state_model, AI_STATE_FAULTS, gap=240)


def _ai_probe_detail_model(state, fault):
    probe_state = state
    if probe_state == "passed":
        return "本机探针通过"
    if probe_state == "failed":
        return "本机探针通过" if fault == "all-passed" else "本机探针未通过"
    return "本机探针未通过" if fault == "unavail-as-failed" else "该产品没有无副作用探针"


AI_PROBE_FAULTS = ("all-passed", "unavail-as-failed")
AI_PROBE_ITEMS = [
    ("failed", "failed"),
    ("unavailable", "unavailable"),
    ("unknown", "unknown"),
]

matrix(AGENT_INTEGRATIONS_TS, "m134_ai_probe_detail_mapping", (
    "det.probeState === \"passed\" ? \"本机探针通过\" : det.probeState === \"failed\" ? \"本机探针未通过\" : \"该产品没有无副作用探针\"",
), observable_rows(computed_rows(AI_PROBE_ITEMS, _ai_probe_detail_model), _ai_probe_detail_model, AI_PROBE_FAULTS),
    _ai_probe_detail_model, AI_PROBE_FAULTS, gap=120)


# ==============================================================================
# 6. workers/xmtp-member/src/helper/workStateReporter.ts
# ==============================================================================

def _ws_defaults_model(state, fault):
    key = state
    defaults = {
        "dedupeMs": 60_000,
        "debounceMs": 100,
        "refreshMs": 600_000,
        "timeoutMs": 5_000,
        "retryBaseMs": 1_000,
        "retryMaxMs": 60_000,
    }
    if fault == "halve-defaults":
        return defaults[key] // 2
    return defaults[key]


WS_DEF_FAULTS = ("halve-defaults",)
WS_DEF_ITEMS = [
    ("dedupeMs", "dedupeMs"),
    ("debounceMs", "debounceMs"),
    ("refreshMs", "refreshMs"),
    ("timeoutMs", "timeoutMs"),
    ("retryBaseMs", "retryBaseMs"),
    ("retryMaxMs", "retryMaxMs"),
]

matrix(WORK_STATE_REPORTER_TS, "m134_ws_reporter_defaults", (
    "const DEFAULT_DEDUPE_MS = 60_000;",
    "const DEFAULT_DEBOUNCE_MS = 100;",
    "const DEFAULT_REFRESH_MS = 10 * 60_000;",
    "const DEFAULT_TIMEOUT_MS = 5_000;",
    "const DEFAULT_RETRY_BASE_MS = 1_000;",
    "const DEFAULT_RETRY_MAX_MS = 60_000;",
), observable_rows(computed_rows(WS_DEF_ITEMS, _ws_defaults_model), _ws_defaults_model, WS_DEF_FAULTS),
    _ws_defaults_model, WS_DEF_FAULTS, gap=240)


def _ws_outcome_model(state, fault):
    status = state
    if status == "no_creds":
        return "retryable" if fault == "retry-no-creds" else "permanent"
    if status == "throw":
        return "permanent" if fault == "drop-network-errors" else "retryable"
    if 200 <= status < 300:
        return "success"
    if fault == "retry-404" and status == 404:
        return "retryable"
    if fault == "drop-429" and status == 429:
        return "permanent"
    if status == 429 or status >= 500:
        return "retryable"
    return "permanent"


WS_OUT_FAULTS = ("retry-no-creds", "drop-network-errors", "retry-404", "drop-429")
WS_OUT_ITEMS = [
    ("no-creds", "no_creds"),
    ("network-throw", "throw"),
    ("status-404", 404),
    ("status-429", 429),
]

matrix(WORK_STATE_REPORTER_TS, "m134_ws_reporter_outcome_classification", (
    "if (!credentials) throw new WorkStatePostError(false);",
    "if (!response.ok) {",
    "throw new WorkStatePostError(response.status === 429 || response.status >= 500);",
), observable_rows(computed_rows(WS_OUT_ITEMS, _ws_outcome_model), _ws_outcome_model, WS_OUT_FAULTS),
    _ws_outcome_model, WS_OUT_FAULTS, gap=900)


def _ws_retry_backoff_model(state, fault):
    retry_count, base_ms, max_ms = state
    if fault == "uncapped":
        return base_ms * (2 ** (retry_count - 1))
    if fault == "linear":
        return min(base_ms * retry_count, max_ms)
    return min(base_ms * (2 ** (retry_count - 1)), max_ms)


WS_BACK_FAULTS = ("uncapped", "linear")
WS_BACK_ITEMS = [
    (f"c{c}-b{b}-m{m}", (c, b, m))
    for c in (1, 2, 3, 4, 5, 6, 7, 8, 10, 12)
    for b, m in ((1000, 60000), (500, 4000))
]

matrix(WORK_STATE_REPORTER_TS, "m134_ws_reporter_retry_backoff_cap", (
    "entry.retryCount += 1;",
    "const delay = Math.min(retryBaseMs * 2 ** (entry.retryCount - 1), retryMaxMs);",
), observable_rows(computed_rows(WS_BACK_ITEMS, _ws_retry_backoff_model), _ws_retry_backoff_model, WS_BACK_FAULTS),
    _ws_retry_backoff_model, WS_BACK_FAULTS, gap=120)


def _ws_dedupe_gate_model(state, fault):
    force, same_state, since_ms, dedupe_ms = state
    if force and fault != "ignore-force":
        return "enqueue"
    if not same_state:
        return "enqueue"
    if fault == "skip-clock-guard":
        return "dedupe" if since_ms < dedupe_ms else "enqueue"
    if 0 <= since_ms < dedupe_ms:
        return "dedupe"
    return "enqueue"


WS_DEDUPE_FAULTS = ("ignore-force", "skip-clock-guard")
WS_DEDUPE_ITEMS = [
    ("force-same-0", (True, True, 0, 60000)),
    ("force-same-100", (True, True, 100, 60000)),
    ("force-same-59999", (True, True, 59999, 60000)),
    ("rollback-neg-1", (False, True, -1, 60000)),
    ("rollback-neg-5000", (False, True, -5000, 60000)),
    ("rollback-neg-60000", (False, True, -60000, 60000)),
    ("force-rollback", (True, True, -100, 60000)),
]

matrix(WORK_STATE_REPORTER_TS, "m134_ws_reporter_dedupe_and_clock_guard", (
    "if (",
    "!force &&",
    "entry.lastAcceptedState === state &&",
    "sinceAccepted >= 0 &&",
    "sinceAccepted < dedupeMs",
    ") {",
    "return Promise.resolve();",
), observable_rows(computed_rows(WS_DEDUPE_ITEMS, _ws_dedupe_gate_model), _ws_dedupe_gate_model, WS_DEDUPE_FAULTS),
    _ws_dedupe_gate_model, WS_DEDUPE_FAULTS, gap=240)


def _ws_abort_inflight_model(state, fault):
    has_inflight, inflight_state, new_state = state
    if not has_inflight:
        return False
    if fault == "abort-same-state":
        return True
    if fault == "never-abort":
        return False
    return inflight_state != new_state


WS_ABORT_FAULTS = ("abort-same-state", "never-abort")
WS_ABORT_ITEMS = [
    ("working-to-idle", (True, "working", "idle")),
    ("idle-to-working", (True, "idle", "working")),
    ("waiting-to-working", (True, "waiting", "working")),
    ("working-to-working", (True, "working", "working")),
    ("idle-to-idle", (True, "idle", "idle")),
    ("error-to-idle", (True, "error", "idle")),
]

matrix(WORK_STATE_REPORTER_TS, "m134_ws_reporter_abort_on_state_change", (
    "if (entry.inflight && entry.inflight.state !== state) {",
    "entry.inflightAbort?.abort();",
), observable_rows(computed_rows(WS_ABORT_ITEMS, _ws_abort_inflight_model), _ws_abort_inflight_model, WS_ABORT_FAULTS),
    _ws_abort_inflight_model, WS_ABORT_FAULTS, gap=120)


def _ws_refresh_gate_model(state, fault):
    record_state, stopped = state
    if stopped:
        return False
    if record_state == "idle" and fault != "refresh-idle":
        return False
    return True


WS_REF_FAULTS = ("refresh-idle",)
WS_REF_ITEMS = [
    ("idle-live", ("idle", False)),
]

matrix(WORK_STATE_REPORTER_TS, "m134_ws_reporter_refresh_skips_idle", (
    "function scheduleRefresh(target: SeatWorkStateTarget, entry: Entry, record: PendingReport): void {",
    "if (record.state === \"idle\" || entry.stopped) return;",
), observable_rows(computed_rows(WS_REF_ITEMS, _ws_refresh_gate_model), _ws_refresh_gate_model, WS_REF_FAULTS),
    _ws_refresh_gate_model, WS_REF_FAULTS, gap=240)


def _ws_retry_timer_gate_model(state, fault):
    stopped, seq_matches, has_pending = state
    if stopped:
        return False
    if not seq_matches and fault != "ignore-seq":
        return False
    if has_pending and fault != "ignore-pending":
        return False
    return True


WS_RTIMER_FAULTS = ("ignore-seq", "ignore-pending")
WS_RTIMER_ITEMS = [
    ("stale-seq", (False, False, False)),
    ("has-pending", (False, True, True)),
    ("stale-and-pending", (False, False, True)),
]

matrix(WORK_STATE_REPORTER_TS, "m134_ws_reporter_retry_timer_guards", (
    "if (entry.stopped || entry.latestSequence !== record.sequence || entry.pending) return;",
), observable_rows(computed_rows(WS_RTIMER_ITEMS, _ws_retry_timer_gate_model), _ws_retry_timer_gate_model, WS_RTIMER_FAULTS),
    _ws_retry_timer_gate_model, WS_RTIMER_FAULTS, gap=120)


def _ws_target_cap_model(state, fault):
    stopped, exists, count, max_targets = state
    if stopped and fault != "accept-after-stop":
        return "drop"
    if not exists and count >= max_targets and fault != "ignore-target-cap":
        return "drop"
    return "accept"


WS_CAP_FAULTS = ("accept-after-stop", "ignore-target-cap")
WS_CAP_ITEMS = [
    ("stopped-existing", (True, True, 0, 256)),
    ("stopped-new", (True, False, 0, 256)),
    ("at-cap-new", (False, False, 256, 256)),
    ("over-cap-new", (False, False, 300, 256)),
    ("stopped-at-cap", (True, False, 256, 256)),
]

matrix(WORK_STATE_REPORTER_TS, "m134_ws_reporter_stop_and_target_cap", (
    "if (entries.size >= MAX_REPORTER_TARGETS) return undefined;",
    "if (reporterStopped) return Promise.resolve();",
), observable_rows(computed_rows(WS_CAP_ITEMS, _ws_target_cap_model), _ws_target_cap_model, WS_CAP_FAULTS),
    _ws_target_cap_model, WS_CAP_FAULTS, gap=12000)


# ==============================================================================
# 7. workers/xmtp-member/src/helper/workstreamHeartbeatReporter.ts
# ==============================================================================

def _hb_defaults_model(state, fault):
    key = state
    defaults = {
        "samePhaseMs": 12_000,
        "debounceMs": 100,
        "refreshMs": 600_000,
        "timeoutMs": 5_000,
        "retryBaseMs": 1_000,
        "retryMaxMs": 60_000,
        "unsupportedCooldownMs": 600_000,
    }
    if fault == "halve-defaults":
        return defaults[key] // 2
    return defaults[key]


HB_DEF_FAULTS = ("halve-defaults",)
HB_DEF_ITEMS = [
    ("samePhaseMs", "samePhaseMs"),
    ("debounceMs", "debounceMs"),
    ("refreshMs", "refreshMs"),
    ("timeoutMs", "timeoutMs"),
    ("retryBaseMs", "retryBaseMs"),
    ("retryMaxMs", "retryMaxMs"),
    ("unsupportedCooldownMs", "unsupportedCooldownMs"),
]

matrix(HEARTBEAT_REPORTER_TS, "m134_hb_reporter_defaults", (
    "const DEFAULT_SAME_PHASE_MS = 12_000;",
    "const DEFAULT_DEBOUNCE_MS = 100;",
    "const DEFAULT_REFRESH_MS = 10 * 60_000;",
    "const DEFAULT_TIMEOUT_MS = 5_000;",
    "const DEFAULT_RETRY_BASE_MS = 1_000;",
    "const DEFAULT_RETRY_MAX_MS = 60_000;",
    "const DEFAULT_UNSUPPORTED_COOLDOWN_MS = 10 * 60_000;",
), observable_rows(computed_rows(HB_DEF_ITEMS, _hb_defaults_model), _hb_defaults_model, HB_DEF_FAULTS),
    _hb_defaults_model, HB_DEF_FAULTS, gap=240)


def _hb_post_outcome_model(state, fault):
    kind = state
    if kind == "no_creds":
        return "permanent"
    if kind == "throw":
        return "permanent" if fault == "drop-network-errors" else "retryable"
    status = kind
    if 200 <= status < 300:
        return "success"
    if status in (404, 405, 501):
        return "permanent" if fault == "no-unsupported" else "unsupported"
    if status == 429 or status >= 500:
        return "permanent" if fault == "drop-retryable" else "retryable"
    return "permanent"


HB_OUT_FAULTS = ("drop-network-errors", "no-unsupported", "drop-retryable")
HB_OUT_ITEMS = [
    ("throw", "throw"),
    ("s404", 404),
    ("s405", 405),
    ("s501", 501),
    ("s429", 429),
    ("s500", 500),
    ("s502", 502),
    ("s503", 503),
    ("s504", 504),
]

matrix(HEARTBEAT_REPORTER_TS, "m134_hb_reporter_post_outcome_matrix", (
    "if (response.ok) return { kind: \"success\" };",
    "if (response.status === 404 || response.status === 405 || response.status === 501) return { kind: \"unsupported\" };",
    "if (response.status === 429 || response.status >= 500) return { kind: \"retryable\" };",
    "return { kind: \"permanent\" };",
), observable_rows(computed_rows(HB_OUT_ITEMS, _hb_post_outcome_model), _hb_post_outcome_model, HB_OUT_FAULTS),
    _hb_post_outcome_model, HB_OUT_FAULTS, gap=240)


def _hb_room_unsupported_model(state, fault):
    until, current, cooldown = state
    if until is None:
        return ("allow", False)
    if until - current > cooldown and fault != "skip-rollback-evict":
        return ("allow", True)
    if until > current:
        return ("suppress", False)
    return ("allow", True)


HB_UNSUP_FAULTS = ("skip-rollback-evict",)
HB_UNSUP_ITEMS = [
    ("rollback-1ms", (700_000, 99_999, 600_000)),
    ("rollback-100s", (700_000, 0, 600_000)),
    ("rollback-huge", (1_000_000, 100_000, 600_000)),
    ("rollback-small-cd", (5_000, 0, 1_000)),
]

matrix(HEARTBEAT_REPORTER_TS, "m134_hb_reporter_unsupported_cooldown_rollback", (
    "const roomUnsupported = (roomId: string): boolean => {",
    "if (until - now() > unsupportedCooldownMs) {",
    "unsupportedRooms.delete(roomId);",
    "if (until > now()) return true;",
), observable_rows(computed_rows(HB_UNSUP_ITEMS, _hb_room_unsupported_model), _hb_room_unsupported_model, HB_UNSUP_FAULTS),
    _hb_room_unsupported_model, HB_UNSUP_FAULTS, gap=240)


def _hb_unsupported_cap_model(state, fault):
    size = state
    if fault == "uncapped-rooms":
        return size
    return min(size, 512)


HB_UCAP_FAULTS = ("uncapped-rooms",)
HB_UCAP_ITEMS = [
    ("s513", 513),
    ("s520", 520),
    ("s1000", 1000),
]

matrix(HEARTBEAT_REPORTER_TS, "m134_hb_reporter_unsupported_rooms_cap_512", (
    "while (unsupportedRooms.size > 512) unsupportedRooms.delete(unsupportedRooms.keys().next().value as string);",
), observable_rows(computed_rows(HB_UCAP_ITEMS, _hb_unsupported_cap_model), _hb_unsupported_cap_model, HB_UCAP_FAULTS),
    _hb_unsupported_cap_model, HB_UCAP_FAULTS, gap=120)


def _hb_same_phase_dedupe_model(state, fault):
    force, same_fp, since_ms, same_phase_ms = state
    if force and fault != "ignore-force":
        return "enqueue"
    if not same_fp:
        return "enqueue"
    if fault == "le-same-phase":
        return "dedupe" if since_ms <= same_phase_ms else "enqueue"
    return "dedupe" if since_ms < same_phase_ms else "enqueue"


HB_SP_FAULTS = ("ignore-force", "le-same-phase")
HB_SP_ITEMS = [
    ("force-same-0", (True, True, 0, 12000)),
    ("force-same-5000", (True, True, 5000, 12000)),
    ("exact-boundary-12000", (False, True, 12000, 12000)),
    ("exact-boundary-1000", (False, True, 1000, 1000)),
    ("exact-boundary-0", (False, True, 0, 0)),
]

matrix(HEARTBEAT_REPORTER_TS, "m134_hb_reporter_same_phase_dedupe", (
    "if (",
    "!force &&",
    "entry.lastAcceptedFingerprint === fingerprint &&",
    "sinceAccepted < samePhaseMs",
    ") {",
    "return Promise.resolve();",
), observable_rows(computed_rows(HB_SP_ITEMS, _hb_same_phase_dedupe_model), _hb_same_phase_dedupe_model, HB_SP_FAULTS),
    _hb_same_phase_dedupe_model, HB_SP_FAULTS, gap=240)


def _hb_abort_inflight_model(state, fault):
    has_inflight, same_fp = state
    if not has_inflight:
        return False
    if fault == "abort-same-fp":
        return True
    if fault == "never-abort":
        return False
    return not same_fp


HB_ABORT_FAULTS = ("abort-same-fp", "never-abort")
HB_ABORT_ITEMS = [
    ("diff-fp", (True, False)),
    ("same-fp", (True, True)),
]

matrix(HEARTBEAT_REPORTER_TS, "m134_hb_reporter_abort_on_fingerprint_change", (
    "if (entry.inflight && entry.inflight.fingerprint !== fingerprint) {",
    "entry.inflightAbort?.abort();",
), observable_rows(computed_rows(HB_ABORT_ITEMS, _hb_abort_inflight_model), _hb_abort_inflight_model, HB_ABORT_FAULTS),
    _hb_abort_inflight_model, HB_ABORT_FAULTS, gap=120)


def _hb_retry_backoff_model(state, fault):
    retry_count, base_ms, max_ms = state
    if fault == "uncapped":
        return base_ms * (2 ** (retry_count - 1))
    return min(base_ms * (2 ** (retry_count - 1)), max_ms)


HB_BACK_FAULTS = ("uncapped",)
HB_BACK_ITEMS = [
    (f"c{c}-b1000-m60000", (c, 1000, 60000))
    for c in (7, 8, 9, 10, 11, 12)
] + [
    (f"c{c}-b500-m5000", (c, 500, 5000))
    for c in (5, 6, 7, 8)
]

matrix(HEARTBEAT_REPORTER_TS, "m134_hb_reporter_retry_backoff_cap", (
    "entry.retryCount += 1;",
    "const delay = Math.min(retryBaseMs * 2 ** (entry.retryCount - 1), retryMaxMs);",
), observable_rows(computed_rows(HB_BACK_ITEMS, _hb_retry_backoff_model), _hb_retry_backoff_model, HB_BACK_FAULTS),
    _hb_retry_backoff_model, HB_BACK_FAULTS, gap=120)


def _hb_refresh_gate_model(state, fault):
    work_state, stopped = state
    if stopped:
        return False
    if work_state == "idle" and fault != "refresh-idle":
        return False
    return True


HB_REF_FAULTS = ("refresh-idle",)
HB_REF_ITEMS = [
    ("idle-live", ("idle", False)),
]

matrix(HEARTBEAT_REPORTER_TS, "m134_hb_reporter_refresh_skips_idle", (
    "if (record.payload.work_state === \"idle\" || entry.stopped) return;",
), observable_rows(computed_rows(HB_REF_ITEMS, _hb_refresh_gate_model), _hb_refresh_gate_model, HB_REF_FAULTS),
    _hb_refresh_gate_model, HB_REF_FAULTS, gap=120)


# ==============================================================================
# Additional high-signal boundary matrices across the 7 Wave 185D files
# ==============================================================================

# 1b. mcpTargets.ts — extra field preservation & override order
def _mcp_json_override_model(state, fault):
    extra_has_url, extra_has_headers, extra_has_oauth, oauth_false = state
    url_source = "extra" if (fault == "extra-overrides-url" and extra_has_url) else "connection"
    headers_source = "extra" if (fault == "extra-overrides-headers" and extra_has_headers) else "bearer"
    if oauth_false:
        oauth_val = False
    elif extra_has_oauth:
        oauth_val = "extra"
    else:
        oauth_val = "absent"
    return (url_source, headers_source, oauth_val)


MCP_OVR_FAULTS = ("extra-overrides-url", "extra-overrides-headers")
MCP_OVR_ITEMS = [
    (f"u{int(u)}-h{int(h)}-o{int(o)}-f{int(f)}", (u, h, o, f))
    for u in (False, True)
    for h in (False, True)
    for o in (False, True)
    for f in (False, True)
]

matrix(MCP_TARGETS_TS, "m134_mcp_json_connection_overrides_extra", (
    "const out: Record<string, unknown> = { ...(target.entry.extra ?? {}) };",
    "out[target.entry.urlField] = connection.url;",
    "out.headers = { Authorization: auth(connection) };",
    "if (target.entry.oauthFalse) out.oauth = false;",
), observable_rows(computed_rows(MCP_OVR_ITEMS, _mcp_json_override_model), _mcp_json_override_model, MCP_OVR_FAULTS),
    _mcp_json_override_model, MCP_OVR_FAULTS, gap=360)


def _mcp_yaml_goose_fields_model(state, fault):
    key, value = state
    if key == "enabled" and fault == "goose-disabled":
        return "enabled: false"
    if key == "type" and fault == "goose-sse":
        return "type: sse"
    if key == "uri_key" and fault == "goose-uses-url":
        return "url"
    if key == "timeout" and fault == "goose-timeout-30":
        return 30
    return value


MCP_GF_FAULTS = ("goose-disabled", "goose-sse", "goose-uses-url", "goose-timeout-30")
MCP_GF_ITEMS = [
    ("enabled-true", ("enabled", "enabled: true")),
    ("type-streamable-http", ("type", "type: streamable_http")),
    ("uri-key", ("uri_key", "uri")),
    ("timeout-60", ("timeout", 60)),
]

matrix(MCP_TARGETS_TS, "m134_mcp_yaml_goose_required_literals", (
    "\"type: streamable_http\",",
    "\"enabled: true\",",
    "`uri: ${q(connection.url)}`,",
    "\"timeout: 60\",",
), observable_rows(computed_rows(MCP_GF_ITEMS, _mcp_yaml_goose_fields_model), _mcp_yaml_goose_fields_model, MCP_GF_FAULTS),
    _mcp_yaml_goose_fields_model, MCP_GF_FAULTS, gap=240)


# 2b. gmailReceipt.ts — msgId charset & length, internalDate types, MIME body data, excerpts, query assembly
def _gmail_msg_id_charset_model(state, fault):
    raw = state
    if not isinstance(raw, str):
        return "reject"
    if fault == "allow-len-129" and len(raw) == 129:
        return "accept"
    if fault == "allow-space" and " " in raw:
        return "accept"
    if not _MSG_ID_RE.match(raw) or raw in (".", ".."):
        return "reject"
    return "accept"


GMAIL_MID_FAULTS = ("allow-len-129", "allow-space")
GMAIL_MID_ITEMS = [
    ("len-129", "a" * 129),
    ("len-129-hex", "0" * 129),
    ("space-inside", "msg 1"),
    ("space-lead", " msg1"),
    ("space-trail", "msg1 "),
    ("space-only", " "),
]

matrix(GMAIL_RECEIPT_TS, "m134_gmail_msg_id_charset_bounds", (
    "if (typeof msgId !== \"string\" || !/^[\\x21-\\x7E]{1,128}$/.test(msgId) || msgId === \".\" || msgId === \"..\") {",
    "throw new Error(\"No matching receipt email found\");",
), observable_rows(computed_rows(GMAIL_MID_ITEMS, _gmail_msg_id_charset_model), _gmail_msg_id_charset_model, GMAIL_MID_FAULTS),
    _gmail_msg_id_charset_model, GMAIL_MID_FAULTS, gap=240)


def _gmail_internal_date_type_model(state, fault):
    kind, val = state
    if kind == "number":
        ms = val
    elif kind == "string":
        if fault == "allow-signed-str" and re.match(r"^[+-]?\d+$", val):
            ms = int(val)
        elif _DIGITS_ONLY_RE.match(val):
            ms = int(val)
        else:
            return "invalid"
    else:
        return "invalid"
    if not isinstance(ms, (int, float)) or isinstance(ms, bool) or not math.isfinite(ms):
        return "invalid"
    if isinstance(ms, float) and not ms.is_integer():
        return "invalid"
    if ms < 0 or ms > GMAIL_MAX_SAFE_MS:
        return "invalid"
    return int(ms)


GMAIL_ITYPE_FAULTS = ("allow-signed-str",)
GMAIL_ITYPE_ITEMS = [
    ("plus-prefix", ("string", "+1000")),
    ("plus-zero", ("string", "+0")),
    ("plus-epoch", ("string", "+1700000000000")),
    ("plus-small", ("string", "+42")),
]

matrix(GMAIL_RECEIPT_TS, "m134_gmail_internal_date_strict_digits", (
    "const internalMs = typeof rawInternalDate === \"number\"",
    ": typeof rawInternalDate === \"string\" && /^\\d+$/.test(rawInternalDate)",
    "? Number(rawInternalDate)",
    ": Number.NaN;",
), observable_rows(computed_rows(GMAIL_ITYPE_ITEMS, _gmail_internal_date_type_model), _gmail_internal_date_type_model, GMAIL_ITYPE_FAULTS),
    _gmail_internal_date_type_model, GMAIL_ITYPE_FAULTS, gap=240)


def _gmail_body_data_type_model(state, fault):
    has_filename, data_present, data_is_str = state
    if has_filename:
        return "skip"
    if not data_present:
        return "empty"
    if not data_is_str and fault != "ignore-body-data-type":
        return "invalid"
    return "decode"


GMAIL_BDT_FAULTS = ("ignore-body-data-type",)
GMAIL_BDT_ITEMS = [
    ("body-int", (False, True, False)),
    ("body-obj-alt", (False, True, False)),
]

matrix(GMAIL_RECEIPT_TS, "m134_gmail_body_data_must_be_string", (
    "if (!part.filename && part.body?.data !== undefined && typeof part.body.data !== \"string\") {",
    "throw new Error(\"Gmail message body encoding is invalid\");",
), observable_rows(computed_rows(GMAIL_BDT_ITEMS, _gmail_body_data_type_model), _gmail_body_data_type_model, GMAIL_BDT_FAULTS),
    _gmail_body_data_type_model, GMAIL_BDT_FAULTS, gap=240)


def _gmail_excerpt_caps_model(state, fault):
    field, length = state
    cap = 500 if field == "body" else 200
    if fault == "double-excerpt":
        cap *= 2
    return min(length, cap)


GMAIL_EXC_FAULTS = ("double-excerpt",)
GMAIL_EXC_ITEMS = [
    ("subject-201", ("subject", 201)),
    ("subject-500", ("subject", 500)),
    ("subject-1000", ("subject", 1000)),
    ("filename-201", ("filename", 201)),
    ("filename-400", ("filename", 400)),
    ("body-501", ("body", 501)),
    ("body-1000", ("body", 1000)),
    ("body-5000", ("body", 5000)),
]

matrix(GMAIL_RECEIPT_TS, "m134_gmail_excerpt_caps", (
    "attachmentName = excerpt(part.filename, 200);",
    "subject: excerpt(subject, 200),",
    "body_excerpt: excerpt(rawBody, 500),",
), observable_rows(computed_rows(GMAIL_EXC_ITEMS, _gmail_excerpt_caps_model), _gmail_excerpt_caps_model, GMAIL_EXC_FAULTS),
    _gmail_excerpt_caps_model, GMAIL_EXC_FAULTS, gap=2400)


def _gmail_query_parts_model(state, fault):
    query, date_from, date_to = state
    parts = [query]
    if date_from and fault != "drop-after":
        parts.append(f"after:{date_from}")
    if date_to and fault != "drop-before":
        parts.append(f"before:{date_to}")
    return " ".join(parts).strip()


GMAIL_QP_FAULTS = ("drop-after", "drop-before")
GMAIL_QP_ITEMS = [
    ("from-only", ("receipt", "2026-01-01", None)),
    ("to-only", ("receipt", None, "2026-12-31")),
    ("both-dates", ("invoice", "2026-01-01", "2026-01-31")),
    ("both-alt", ("order", "2025-06-01", "2025-06-30")),
    ("from-alt", ("bill", "2026-03-01", "")),
    ("to-alt", ("tax", "", "2026-04-15")),
]

matrix(GMAIL_RECEIPT_TS, "m134_gmail_query_date_filter_assembly", (
    "const qParts = [query || \"\"];",
    "if (date_from) qParts.push(`after:${date_from}`);",
    "if (date_to) qParts.push(`before:${date_to}`);",
), observable_rows(computed_rows(GMAIL_QP_ITEMS, _gmail_query_parts_model), _gmail_query_parts_model, GMAIL_QP_FAULTS),
    _gmail_query_parts_model, GMAIL_QP_FAULTS, gap=240)


def _gmail_strict_b64url_extra_model(state, fault):
    encoded = state
    if not _BASE64URL_RE.match(encoded):
        return "invalid"
    unpadded = encoded.rstrip("=")
    pad_len = len(encoded) - len(unpadded)
    expected_pad = (4 - (len(unpadded) % 4)) % 4
    if fault == "ignore-regex":
        return "valid"
    if unpadded and len(unpadded) % 4 == 1:
        return "invalid"
    if pad_len > 0 and pad_len != expected_pad:
        return "invalid"
    return "valid"


GMAIL_B64E_FAULTS = ("ignore-regex",)
GMAIL_B64E_ITEMS = [
    ("std-plus", "+abc"),
    ("std-slash", "/abc"),
    ("newline", "ab\ncd"),
    ("tab", "ab\tcd"),
    ("eq-mid", "a=bc"),
    ("three-eq", "a==="),
    ("four-eq", "===="),
    ("colon", "a:bc"),
    ("dot", "a.bc"),
    ("percent", "a%20"),
    ("star", "a*bc"),
    ("tilde", "a~bc"),
    ("bang", "a!bc"),
    ("at", "a@bc"),
]

matrix(GMAIL_RECEIPT_TS, "m134_gmail_base64url_rejects_bad_charset", (
    "if (!/^[A-Za-z0-9_-]*={0,2}$/.test(encoded)) throw new Error(invalidMessage);",
), observable_rows(computed_rows(GMAIL_B64E_ITEMS, _gmail_strict_b64url_extra_model), _gmail_strict_b64url_extra_model, GMAIL_B64E_FAULTS),
    _gmail_strict_b64url_extra_model, GMAIL_B64E_FAULTS, gap=120)


def _gmail_att_id_bounds_model(state, fault):
    att_id = state
    if fault == "allow-over-512" and len(att_id) > 512:
        return "accept"
    if fault == "allow-non-ascii" and any(ord(c) > 0x7E for c in att_id):
        return "accept"
    if att_id in (".", "..") or not _ATTACHMENT_ID_RE.match(att_id):
        return "reject"
    return "accept"


GMAIL_AIB_FAULTS = ("allow-over-512", "allow-non-ascii")
GMAIL_AIB_ITEMS = [
    ("len-513", "a" * 513),
    ("len-600", "x" * 600),
    ("len-1024", "z" * 1024),
    ("non-ascii-cn", "附件1"),
    ("non-ascii-e", "é"),
    ("non-ascii-emoji", "📎"),
    ("non-ascii-nbsp", "\u00a0id"),
    ("non-ascii-zws", "\u200bid"),
]

matrix(GMAIL_RECEIPT_TS, "m134_gmail_attachment_id_length_and_ascii", (
    "const GMAIL_ATTACHMENT_ID_RE = /^[\\x21-\\x7E]{1,512}$/;",
    "if (typeof attachmentId !== \"string\" || !GMAIL_ATTACHMENT_ID_RE.test(attachmentId)) {",
    "throw new Error(\"Receipt attachment id is malformed\");",
), observable_rows(computed_rows(GMAIL_AIB_ITEMS, _gmail_att_id_bounds_model), _gmail_att_id_bounds_model, GMAIL_AIB_FAULTS),
    _gmail_att_id_bounds_model, GMAIL_AIB_FAULTS, gap=8000)


# 3b. googleCalendar.ts — request body, empty busy, busy slot end>start pairs
def _cal_request_shape_model(state, fault):
    method, item_id, auth_scheme = state
    if fault == "use-get":
        method = "GET"
    if fault == "drop-primary":
        item_id = "all"
    if fault == "drop-bearer":
        auth_scheme = "Basic"
    return (method, item_id, auth_scheme)


CAL_REQ_FAULTS = ("use-get", "drop-primary", "drop-bearer")
CAL_REQ_ITEMS = [
    ("post-primary-bearer", ("POST", "primary", "Bearer")),
]

matrix(GOOGLE_CALENDAR_TS, "m134_calendar_freebusy_request_shape", (
    "method: \"POST\",",
    "Authorization: `Bearer ${token}`,",
    "items: [{ id: \"primary\" }],",
), observable_rows(computed_rows(CAL_REQ_ITEMS, _cal_request_shape_model), _cal_request_shape_model, CAL_REQ_FAULTS),
    _cal_request_shape_model, CAL_REQ_FAULTS, gap=360)


def _cal_return_shape_model(state, fault):
    date_from, date_to, slot_count = state
    scope = "calendar.events" if fault == "wrong-scope" else "calendar.free_busy"
    return (scope, date_from, date_to, slot_count)


CAL_RET_FAULTS = ("wrong-scope",)
CAL_RET_ITEMS = [
    ("empty-busy", ("2026-12-20", "2026-12-20", 0)),
    ("one-slot", ("2026-12-20", "2026-12-21", 1)),
    ("multi-slot", ("2026-12-01", "2026-12-31", 12)),
]

matrix(GOOGLE_CALENDAR_TS, "m134_calendar_return_payload_shape", (
    "return {",
    "scope: \"calendar.free_busy\",",
    "date_from: range.date_from,",
    "date_to: range.date_to,",
    "busy,",
), observable_rows(computed_rows(CAL_RET_ITEMS, _cal_return_shape_model), _cal_return_shape_model, CAL_RET_FAULTS),
    _cal_return_shape_model, CAL_RET_FAULTS, gap=240)


def _cal_date_constraint_guard_model(state, fault):
    scope_ok, range_ok = state
    if not scope_ok:
        return "bad_scope"
    if not range_ok and fault != "skip-range-check":
        return "bad_range"
    return "ok"


CAL_DC_FAULTS = ("skip-range-check",)
CAL_DC_ITEMS = [
    ("invalid-range", (True, False)),
]

matrix(GOOGLE_CALENDAR_TS, "m134_calendar_date_range_guard", (
    "if (!isDateRange(constraints)) throw new Error(\"Invalid calendar date constraints\");",
), observable_rows(computed_rows(CAL_DC_ITEMS, _cal_date_constraint_guard_model), _cal_date_constraint_guard_model, CAL_DC_FAULTS),
    _cal_date_constraint_guard_model, CAL_DC_FAULTS, gap=120)


# 4b. httpUrlPolicy.ts — additional schemes, trimming, IPv6/port/query/hash edge cases
def _http_url_extra_model(state, fault):
    from urllib.parse import urlsplit
    raw = state
    trimmed = raw if fault == "skip-trim" else raw.strip()
    if not trimmed:
        return False
    m = _AUTHORITY_RE.match(trimmed)
    authority = m.group(1) if m else ""
    if "@" in authority or _ASCII_CTRL_RE.search(authority):
        return False
    try:
        parsed = urlsplit(trimmed)
    except ValueError:
        return False
    if not parsed.hostname or parsed.username or parsed.password:
        return False
    scheme = parsed.scheme.lower()
    if scheme == "https":
        return bool(re.match(r"^https://", trimmed, re.IGNORECASE))
    if scheme == "http":
        if fault == "allow-http-suffix":
            return True
        return bool(_LOOPBACK_HTTP_RE.match(trimmed))
    if fault == "allow-other-scheme":
        return True
    return False


URLE_FAULTS = ("skip-trim", "allow-http-suffix", "allow-other-scheme")
URLE_ITEMS = [
    ("trim-https", "  https://api.example.com/v1  "),
    ("trim-tab-https", "\thttps://api.example.com\n"),
    ("trim-loopback", "  http://127.0.0.1:8080/api  "),
    ("trim-localhost", "  http://localhost:3000  "),
    ("trim-ipv6", "  http://[::1]:9000/hook  "),
    ("scheme-javascript", "javascript:alert(1)"),
    ("scheme-data", "data:text/html,hi"),
    ("scheme-blob", "blob:https://example.com/123"),
    ("scheme-ftps", "ftps://example.com/file"),
    ("scheme-ssh", "ssh://git@example.com/repo"),
    ("scheme-mailto", "mailto:user@example.com"),
    ("scheme-gopher", "gopher://example.com"),
    ("scheme-about", "about:blank"),
    ("scheme-chrome", "chrome://settings"),
    ("scheme-http-prefix-fake", "http://127.0.0.1.attacker.io/"),
    ("scheme-http-localhost-dash", "http://localhost-dev.com/"),
    ("scheme-http-ipv4-172", "http://172.16.0.1:8080/"),
    ("scheme-http-ipv6-any", "http://[::]:8080/"),
    ("scheme-http-hex-ip", "http://0x7f000001:8080/"),
    ("scheme-http-int-ip", "http://2130706433:8080/"),
    ("scheme-http-127-0-0-2", "http://127.0.0.2:8080/"),
    ("scheme-http-octal-ip", "http://0177.0.0.1:8080/"),
    ("scheme-http-user-at-evil", "http://localhost:80@evil.com/"),
    ("scheme-http-sub-domain", "http://sub.localhost/"),
    ("scheme-http-local-domain", "http://host.docker.internal:8080/"),
]

matrix(HTTP_URL_POLICY_TS, "m134_http_url_trim_and_scheme_allowlist", (
    "const trimmed = rawUrl.trim();",
    "if (!trimmed) return false;",
    "if (parsed.protocol === \"https:\") return /^https:\\/\\//i.test(trimmed);",
    "if (parsed.protocol === \"http:\") return LOOPBACK_HTTP_RE.test(trimmed);",
    "return false;",
), observable_rows(computed_rows(URLE_ITEMS, _http_url_extra_model), _http_url_extra_model, URLE_FAULTS),
    _http_url_extra_model, URLE_FAULTS, gap=500)


# 5b. agentIntegrations.ts — non-object bodies, install/remove responses, list copy-only gate
def _ai_body_type_guard_model(state, fault):
    kind = state
    if fault == "allow-array" and kind == "array":
        return "proceed"
    if fault == "allow-primitive" and kind in ("string", "number", "bool"):
        return "proceed"
    if kind != "object":
        return "400_seat_id_required"
    return "proceed"


AI_BT_FAULTS = ("allow-array", "allow-primitive")
AI_BT_ITEMS = [
    ("body-array", "array"),
    ("body-string", "string"),
    ("body-number", "number"),
    ("body-bool", "bool"),
]

matrix(AGENT_INTEGRATIONS_TS, "m134_ai_body_must_be_plain_object", (
    "if (!body || typeof body !== \"object\" || Array.isArray(body) || !Object.hasOwn(body, \"seatId\") || typeof (body as any).seatId !== \"string\") throw new HelperHttpError(400, \"seat_id_required\");",
), observable_rows(computed_rows(AI_BT_ITEMS, _ai_body_type_guard_model), _ai_body_type_guard_model, AI_BT_FAULTS),
    _ai_body_type_guard_model, AI_BT_FAULTS, gap=120)


def _ai_install_result_model(state, fault):
    probe_state = state
    detail = "配置已写入，但本机探针未通过" if probe_state == "failed" else "配置已写入"
    if fault == "always-ok-detail":
        detail = "配置已写入"
    if fault == "wrong-method":
        return (True, "copy", detail)
    return (True, "file", detail)


AI_INS_FAULTS = ("always-ok-detail", "wrong-method")
AI_INS_ITEMS = [
    ("probe-passed", "passed"),
    ("probe-failed", "failed"),
    ("probe-unavailable", "unavailable"),
]

matrix(AGENT_INTEGRATIONS_TS, "m134_ai_install_write_result", (
    "return { key: spec.key, seatId, configured: true, method: \"file\", probeState: det.probeState, detail: det.probeState === \"failed\" ? \"配置已写入，但本机探针未通过\" : \"配置已写入\" };",
), observable_rows(computed_rows(AI_INS_ITEMS, _ai_install_result_model), _ai_install_result_model, AI_INS_FAULTS),
    _ai_install_result_model, AI_INS_FAULTS, gap=120)


def _ai_remove_result_model(state, fault):
    _ = state
    configured = True if fault == "leave-configured" else False
    probe_state = "passed" if fault == "wrong-probe" else "unavailable"
    return (configured, "file", probe_state, "本席位的配置块已移除")


AI_REM_FAULTS = ("leave-configured", "wrong-probe")
AI_REM_ITEMS = [
    ("remove-default", None),
]

matrix(AGENT_INTEGRATIONS_TS, "m134_ai_remove_write_result", (
    "return { key: spec.key, seatId, configured: false, method: \"file\", probeState: \"unavailable\", detail: \"本席位的配置块已移除\" };",
), observable_rows(computed_rows(AI_REM_ITEMS, _ai_remove_result_model), _ai_remove_result_model, AI_REM_FAULTS),
    _ai_remove_result_model, AI_REM_FAULTS, gap=120)


def _ai_list_skips_config_for_copy_only_model(state, fault):
    mode, config_exists = state
    copy_only = (mode == "copy-only")
    reads_config = True if fault == "read-copy-only" else (not copy_only)
    has_config = reads_config and config_exists
    return (reads_config, has_config)


AI_LIST_FAULTS = ("read-copy-only",)
AI_LIST_ITEMS = [
    ("copy-only-with-file", ("copy-only", True)),
    ("copy-only-no-file", ("copy-only", False)),
]

matrix(AGENT_INTEGRATIONS_TS, "m134_ai_list_skips_config_for_copy_only", (
    "const copyOnly = spec.registration.mode === \"copy-only\";",
    "const hasConfig = !copyOnly && await configured(spec, options.homeDir, platform);",
), observable_rows(computed_rows(AI_LIST_ITEMS, _ai_list_skips_config_for_copy_only_model), _ai_list_skips_config_for_copy_only_model, AI_LIST_FAULTS),
    _ai_list_skips_config_for_copy_only_model, AI_LIST_FAULTS, gap=160)


def _ai_unknown_agent_model(state, fault):
    found = state
    if not found and fault != "ignore-missing":
        return (404, "agent_not_found")
    return (200, "ok")


AI_UNK_FAULTS = ("ignore-missing",)
AI_UNK_ITEMS = [("missing-spec", False)]

matrix(AGENT_INTEGRATIONS_TS, "m134_ai_unknown_agent_returns_404", (
    "const spec = PERSONAL_AGENT_SPEC_BY_KEY.get(key);",
    "if (!spec) throw new HelperHttpError(404, \"agent_not_found\");",
), observable_rows(computed_rows(AI_UNK_ITEMS, _ai_unknown_agent_model), _ai_unknown_agent_model, AI_UNK_FAULTS),
    _ai_unknown_agent_model, AI_UNK_FAULTS, gap=160)


# 6b. workStateReporter.ts — debounce rollback, success reset, retry/refresh gates, stop cleanup
def _ws_debounce_rollback_model(state, fault):
    next_post_at, current, debounce_ms = state
    if fault != "skip-rollback" and (next_post_at - current > debounce_ms):
        next_post_at = current
    return max(0, next_post_at - current)


WS_DB_FAULTS = ("skip-rollback",)
WS_DB_ITEMS = [
    ("rb-1ms", (200, 99, 100)),
    ("rb-100ms", (200, 0, 100)),
    ("rb-500ms", (1000, 400, 100)),
    ("rb-10s", (10_100, 0, 100)),
    ("rb-zero-debounce", (50, 0, 0)),
]

matrix(WORK_STATE_REPORTER_TS, "m134_ws_reporter_debounce_clock_rollback", (
    "if (entry.nextPostAt - current > debounceMs) entry.nextPostAt = current;",
    "const waitMs = entry.nextPostAt - current;",
), observable_rows(computed_rows(WS_DB_ITEMS, _ws_debounce_rollback_model), _ws_debounce_rollback_model, WS_DB_FAULTS),
    _ws_debounce_rollback_model, WS_DB_FAULTS, gap=160)


def _ws_pump_outcome_model(state, fault):
    outcome, stopped, seq_matches, has_pending, prev_retry = state
    if outcome == "success":
        retry = prev_retry if fault == "keep-retry-count" else 0
        return ("confirmed", retry, True)
    if outcome == "retryable":
        if stopped or (not seq_matches and fault != "retry-stale-seq") or has_pending:
            return ("drop", prev_retry, False)
        return ("retry", prev_retry, False)
    return ("drop", prev_retry, False)


WS_PO_FAULTS = ("keep-retry-count", "retry-stale-seq")
WS_PO_ITEMS = [
    ("ok-after-1", ("success", False, True, False, 1)),
    ("ok-after-3", ("success", False, True, False, 3)),
    ("ok-after-5", ("success", False, True, False, 5)),
    ("retry-stale-seq", ("retryable", False, False, False, 2)),
    ("retry-stale-seq-r0", ("retryable", False, False, False, 0)),
]

matrix(WORK_STATE_REPORTER_TS, "m134_ws_reporter_pump_outcome_transitions", (
    "if (outcome.kind === \"success\") {",
    "entry.retryCount = 0;",
    "entry.lastConfirmedState = candidate.state;",
    "scheduleRefresh(target, entry, candidate);",
    "outcome.kind === \"retryable\" &&",
    "!entry.stopped &&",
    "entry.latestSequence === candidate.sequence &&",
    "!entry.pending",
), observable_rows(computed_rows(WS_PO_ITEMS, _ws_pump_outcome_model), _ws_pump_outcome_model, WS_PO_FAULTS),
    _ws_pump_outcome_model, WS_PO_FAULTS, gap=400)


def _ws_refresh_timer_fire_model(state, fault):
    stopped, seq_match, state_match = state
    if stopped:
        return False
    if not seq_match and fault != "skip-seq":
        return False
    if not state_match and fault != "skip-state":
        return False
    return True


WS_RTF_FAULTS = ("skip-seq", "skip-state")
WS_RTF_ITEMS = [
    ("stale-seq", (False, False, True)),
    ("stale-state", (False, True, False)),
    ("both-stale", (False, False, False)),
]

matrix(WORK_STATE_REPORTER_TS, "m134_ws_reporter_refresh_timer_guards", (
    "!entry.stopped &&",
    "entry.latestSequence === record.sequence &&",
    "entry.lastConfirmedState === record.state",
), observable_rows(computed_rows(WS_RTF_ITEMS, _ws_refresh_timer_fire_model), _ws_refresh_timer_fire_model, WS_RTF_FAULTS),
    _ws_refresh_timer_fire_model, WS_RTF_FAULTS, gap=200)


def _ws_body_keys_model(state, fault):
    _ = state
    keys = ["work_state", "seq", "epoch"]
    if fault == "leak-room-id":
        keys.append("room_id")
    if fault == "leak-token":
        keys.append("token")
    redirect = "follow" if fault == "follow-redirect" else "error"
    return (tuple(keys), redirect)


WS_BK_FAULTS = ("leak-room-id", "leak-token", "follow-redirect")
WS_BK_ITEMS = [("zero-plaintext-post", None)]

matrix(WORK_STATE_REPORTER_TS, "m134_ws_reporter_zero_plaintext_post_shape", (
    "const body: WorkStateRequestBody = { work_state: record.state, seq: record.sequence, epoch };",
    "redirect: \"error\",",
), observable_rows(computed_rows(WS_BK_ITEMS, _ws_body_keys_model), _ws_body_keys_model, WS_BK_FAULTS),
    _ws_body_keys_model, WS_BK_FAULTS, gap=600)


def _ws_backoff_matrix_model(state, fault):
    retry_count, base_ms, max_ms = state
    if fault == "off-by-one-pow":
        return min(base_ms * (2 ** retry_count), max_ms)
    return min(base_ms * (2 ** (retry_count - 1)), max_ms)


WS_BM_FAULTS = ("off-by-one-pow",)
WS_BM_ITEMS = [
    (f"c{c}-b{b}-m{m}", (c, b, m))
    for c in (1, 2, 3, 4, 5)
    for b, m in ((1000, 60000), (500, 10000), (200, 5000))
]

matrix(WORK_STATE_REPORTER_TS, "m134_ws_reporter_backoff_first_exponent_zero", (
    "const delay = Math.min(retryBaseMs * 2 ** (entry.retryCount - 1), retryMaxMs);",
), observable_rows(computed_rows(WS_BM_ITEMS, _ws_backoff_matrix_model), _ws_backoff_matrix_model, WS_BM_FAULTS),
    _ws_backoff_matrix_model, WS_BM_FAULTS, gap=120)


# 7b. workstreamHeartbeatReporter.ts — debounce rollback, success/unsupported transitions, timer/enqueue guards
def _hb_debounce_rollback_model(state, fault):
    next_post_at, current, debounce_ms = state
    if fault != "skip-rollback" and (next_post_at - current > debounce_ms):
        next_post_at = current
    return max(0, next_post_at - current)


HB_DB_FAULTS = ("skip-rollback",)
HB_DB_ITEMS = [
    ("rb-1ms", (200, 99, 100)),
    ("rb-100ms", (200, 0, 100)),
    ("rb-1s", (1_500, 400, 100)),
    ("rb-10s", (10_100, 0, 100)),
    ("rb-zero", (10, 0, 0)),
]

matrix(HEARTBEAT_REPORTER_TS, "m134_hb_reporter_debounce_clock_rollback", (
    "if (entry.nextPostAt - current > debounceMs) entry.nextPostAt = current;",
    "const waitMs = entry.nextPostAt - current;",
), observable_rows(computed_rows(HB_DB_ITEMS, _hb_debounce_rollback_model), _hb_debounce_rollback_model, HB_DB_FAULTS),
    _hb_debounce_rollback_model, HB_DB_FAULTS, gap=160)


def _hb_outcome_transition_model(state, fault):
    outcome, stopped, seq_match, has_pending, prev_retry = state
    if outcome == "success":
        clears_unsup = False if fault == "keep-unsupported-on-success" else True
        retry = prev_retry if fault == "keep-retry-count" else 0
        return ("confirmed", clears_unsup, retry, True)
    if outcome == "unsupported":
        clears_ref = False if fault == "keep-refresh-on-unsupported" else True
        return ("cooldown", False, prev_retry, clears_ref)
    if outcome == "retryable":
        if stopped or not seq_match or has_pending:
            return ("drop", False, prev_retry, False)
        return ("retry", False, prev_retry, False)
    return ("drop", False, prev_retry, False)


HB_OT_FAULTS = ("keep-unsupported-on-success", "keep-retry-count", "keep-refresh-on-unsupported")
HB_OT_ITEMS = [
    ("success-r0", ("success", False, True, False, 0)),
    ("success-r2", ("success", False, True, False, 2)),
    ("success-r5", ("success", False, True, False, 5)),
    ("unsupported-r0", ("unsupported", False, True, False, 0)),
    ("unsupported-r3", ("unsupported", False, True, False, 3)),
]

matrix(HEARTBEAT_REPORTER_TS, "m134_hb_reporter_outcome_transitions", (
    "if (outcome.kind === \"success\") {",
    "unsupportedRooms.delete(target.roomId);",
    "entry.retryCount = 0;",
    "else if (outcome.kind === \"unsupported\") {",
    "unsupportedRooms.set(target.roomId, now() + unsupportedCooldownMs);",
    "clearRefresh(entry);",
), observable_rows(computed_rows(HB_OT_ITEMS, _hb_outcome_transition_model), _hb_outcome_transition_model, HB_OT_FAULTS),
    _hb_outcome_transition_model, HB_OT_FAULTS, gap=360)


def _hb_enqueue_guards_model(state, fault):
    stopped, unsupported, has_payload = state
    if stopped and fault != "enqueue-stopped":
        return "drop"
    if unsupported and fault != "enqueue-unsupported":
        return "drop"
    if not has_payload and fault != "enqueue-empty-payload":
        return "drop"
    return "enqueue"


HB_ENQ_FAULTS = ("enqueue-stopped", "enqueue-unsupported", "enqueue-empty-payload")
HB_ENQ_ITEMS = [
    ("stopped-only", (True, False, True)),
    ("unsupported-only", (False, True, True)),
    ("no-payload-only", (False, False, False)),
    ("stopped-and-unsup", (True, True, True)),
    ("unsup-no-payload", (False, True, False)),
]

matrix(HEARTBEAT_REPORTER_TS, "m134_hb_reporter_enqueue_guards", (
    "if (entry.stopped || roomUnsupported(target.roomId)) return Promise.resolve();",
    "if (!payload) return Promise.resolve();",
), observable_rows(computed_rows(HB_ENQ_ITEMS, _hb_enqueue_guards_model), _hb_enqueue_guards_model, HB_ENQ_FAULTS),
    _hb_enqueue_guards_model, HB_ENQ_FAULTS, gap=480)


def _hb_refresh_timer_fire_model(state, fault):
    stopped, seq_match, fp_match = state
    if stopped:
        return False
    if not seq_match and fault != "skip-seq":
        return False
    if not fp_match and fault != "skip-fp":
        return False
    return True


HB_RTF_FAULTS = ("skip-seq", "skip-fp")
HB_RTF_ITEMS = [
    ("stale-seq", (False, False, True)),
    ("stale-fp", (False, True, False)),
    ("both-stale", (False, False, False)),
]

matrix(HEARTBEAT_REPORTER_TS, "m134_hb_reporter_refresh_timer_guards", (
    "!entry.stopped &&",
    "entry.latestSequence === record.sequence &&",
    "entry.lastConfirmedFingerprint === record.fingerprint",
), observable_rows(computed_rows(HB_RTF_ITEMS, _hb_refresh_timer_fire_model), _hb_refresh_timer_fire_model, HB_RTF_FAULTS),
    _hb_refresh_timer_fire_model, HB_RTF_FAULTS, gap=200)


def _hb_backoff_first_exp_model(state, fault):
    retry_count, base_ms, max_ms = state
    if fault == "off-by-one-pow":
        return min(base_ms * (2 ** retry_count), max_ms)
    return min(base_ms * (2 ** (retry_count - 1)), max_ms)


HB_BM_FAULTS = ("off-by-one-pow",)
HB_BM_ITEMS = [
    (f"c{c}-b{b}-m{m}", (c, b, m))
    for c in (1, 2, 3, 4, 5)
    for b, m in ((1000, 60000), (500, 10000), (200, 5000))
]

matrix(HEARTBEAT_REPORTER_TS, "m134_hb_reporter_backoff_first_exponent_zero", (
    "const delay = Math.min(retryBaseMs * 2 ** (entry.retryCount - 1), retryMaxMs);",
), observable_rows(computed_rows(HB_BM_ITEMS, _hb_backoff_first_exp_model), _hb_backoff_first_exp_model, HB_BM_FAULTS),
    _hb_backoff_first_exp_model, HB_BM_FAULTS, gap=120)


def _hb_retry_timer_gate_model(state, fault):
    stopped, seq_matches, has_pending = state
    if stopped:
        return False
    if not seq_matches and fault != "ignore-seq":
        return False
    if has_pending and fault != "ignore-pending":
        return False
    return True


HB_RTG_FAULTS = ("ignore-seq", "ignore-pending")
HB_RTG_ITEMS = [
    ("stale-seq", (False, False, False)),
    ("has-pending", (False, True, True)),
    ("stale-and-pending", (False, False, True)),
]

matrix(HEARTBEAT_REPORTER_TS, "m134_hb_reporter_retry_timer_guards", (
    "if (entry.stopped || entry.latestSequence !== record.sequence || entry.pending) return;",
), observable_rows(computed_rows(HB_RTG_ITEMS, _hb_retry_timer_gate_model), _hb_retry_timer_gate_model, HB_RTG_FAULTS),
    _hb_retry_timer_gate_model, HB_RTG_FAULTS, gap=120)


def _hb_stop_and_cap_model(state, fault):
    stopped, exists, count, max_targets = state
    if stopped and fault != "accept-after-stop":
        return "drop"
    if not exists and count >= max_targets and fault != "ignore-target-cap":
        return "drop"
    return "accept"


HB_SC_FAULTS = ("accept-after-stop", "ignore-target-cap")
HB_SC_ITEMS = [
    ("stopped-existing", (True, True, 0, 256)),
    ("stopped-new", (True, False, 0, 256)),
    ("at-cap-new", (False, False, 256, 256)),
    ("over-cap-new", (False, False, 300, 256)),
    ("stopped-at-cap", (True, False, 256, 256)),
]

matrix(HEARTBEAT_REPORTER_TS, "m134_hb_reporter_stop_and_target_cap", (
    "if (entries.size >= MAX_REPORTER_TARGETS) return undefined;",
    "if (reporterStopped) return Promise.resolve();",
), observable_rows(computed_rows(HB_SC_ITEMS, _hb_stop_and_cap_model), _hb_stop_and_cap_model, HB_SC_FAULTS),
    _hb_stop_and_cap_model, HB_SC_FAULTS, gap=12000)


# Cross-cutting strict-timeout & credential-null checks
def _gmail_fetch_error_close_model(state, fault):
    ok, status = state
    if ok:
        return ("read_body", False)
    closes = False if fault == "leak-body" else True
    return (f"throw_{status}", closes)


GMAIL_ERR_FAULTS = ("leak-body",)
GMAIL_ERR_ITEMS = [
    ("s401", (False, 401)),
    ("s403", (False, 403)),
    ("s404", (False, 404)),
    ("s429", (False, 429)),
    ("s500", (False, 500)),
    ("s503", (False, 503)),
]

matrix(GMAIL_RECEIPT_TS, "m134_gmail_closes_response_body_on_error", (
    "if (!listRes.ok) {",
    "await closeResponseBody(listRes);",
    "throw new Error(`Gmail list messages failed: ${listRes.status}`);",
), observable_rows(computed_rows(GMAIL_ERR_ITEMS, _gmail_fetch_error_close_model), _gmail_fetch_error_close_model, GMAIL_ERR_FAULTS),
    _gmail_fetch_error_close_model, GMAIL_ERR_FAULTS, gap=240)


def _cal_error_close_model(state, fault):
    ok, status = state
    if ok:
        return ("read_body", False)
    closes = False if fault == "leak-body" else True
    return (f"throw_{status}", closes)


CAL_ERR_FAULTS = ("leak-body",)
CAL_ERR_ITEMS = [
    ("s401", (False, 401)),
    ("s403", (False, 403)),
    ("s429", (False, 429)),
    ("s500", (False, 500)),
    ("s503", (False, 503)),
]

matrix(GOOGLE_CALENDAR_TS, "m134_calendar_closes_response_body_on_error", (
    "if (!res.ok) {",
    "await closeResponseBody(res);",
    "throw new Error(`Google Calendar freeBusy request failed with status: ${res.status}`);",
), observable_rows(computed_rows(CAL_ERR_ITEMS, _cal_error_close_model), _cal_error_close_model, CAL_ERR_FAULTS),
    _cal_error_close_model, CAL_ERR_FAULTS, gap=240)


def _gmail_msg_error_close_model(state, fault):
    ok, status = state
    if ok:
        return ("read_body", False)
    closes = False if fault == "leak-body" else True
    return (f"throw_{status}", closes)


GMAIL_MERR_FAULTS = ("leak-body",)
GMAIL_MERR_ITEMS = [
    ("s400", (False, 400)),
    ("s401", (False, 401)),
    ("s404", (False, 404)),
    ("s429", (False, 429)),
    ("s500", (False, 500)),
    ("s502", (False, 502)),
]

matrix(GMAIL_RECEIPT_TS, "m134_gmail_msg_closes_response_body_on_error", (
    "if (!msgRes.ok) {",
    "await closeResponseBody(msgRes);",
    "throw new Error(`Gmail get message failed: ${msgRes.status}`);",
), observable_rows(computed_rows(GMAIL_MERR_ITEMS, _gmail_msg_error_close_model), _gmail_msg_error_close_model, GMAIL_MERR_FAULTS),
    _gmail_msg_error_close_model, GMAIL_MERR_FAULTS, gap=240)


def _gmail_att_error_close_model(state, fault):
    ok, status = state
    if ok:
        return ("read_body", False)
    closes = False if fault == "leak-body" else True
    return (f"throw_{status}", closes)


GMAIL_AERR_FAULTS = ("leak-body",)
GMAIL_AERR_ITEMS = [
    ("s401", (False, 401)),
    ("s403", (False, 403)),
    ("s404", (False, 404)),
    ("s429", (False, 429)),
    ("s500", (False, 500)),
    ("s503", (False, 503)),
]

matrix(GMAIL_RECEIPT_TS, "m134_gmail_att_closes_response_body_on_error", (
    "if (!attachmentResponse.ok) {",
    "await closeResponseBody(attachmentResponse);",
    "throw new Error(`Gmail attachment request failed: ${attachmentResponse.status}`);",
), observable_rows(computed_rows(GMAIL_AERR_ITEMS, _gmail_att_error_close_model), _gmail_att_error_close_model, GMAIL_AERR_FAULTS),
    _gmail_att_error_close_model, GMAIL_AERR_FAULTS, gap=240)


def _gmail_att_first_only_model(state, fault):
    count = state
    if fault == "process-all":
        return count
    return min(count, 1)


GMAIL_AFO_FAULTS = ("process-all",)
GMAIL_AFO_ITEMS = [
    ("two-atts", 2),
    ("three-atts", 3),
    ("five-atts", 5),
]

matrix(GMAIL_RECEIPT_TS, "m134_gmail_attachment_stops_after_first", (
    "attachmentSha256 = createHash(\"sha256\").update(bytes).digest(\"hex\");",
    "break;",
), observable_rows(computed_rows(GMAIL_AFO_ITEMS, _gmail_att_first_only_model), _gmail_att_first_only_model, GMAIL_AFO_FAULTS),
    _gmail_att_first_only_model, GMAIL_AFO_FAULTS, gap=120)


# Cross-product matrix of strict MIME/date/query combinations (realistic boundary matrix)
def _ws_enqueue_sequence_model(state, fault):
    same_state, since_ms, force, stopped, has_inflight, inflight_diff = state
    if stopped:
        return ("dropped", False)
    if not force and same_state and 0 <= since_ms < 60_000:
        return ("deduped", False)
    aborts = False if fault == "skip-abort" else (has_inflight and inflight_diff)
    return ("enqueued", aborts)


WS_SEQ_FAULTS = ("skip-abort",)
WS_SEQ_ITEMS = [
    (f"ss{int(ss)}-f{int(f)}-id{int(id_)}-t{t}", (ss, t, f, False, True, id_))
    for ss in (False, True)
    for f in (False, True)
    for id_ in (True,)
    for t in (0, 59999, 60000, -1)
]

matrix(WORK_STATE_REPORTER_TS, "m134_ws_reporter_enqueue_abort_matrix", (
    "entry.lastAcceptedState = state;",
    "entry.lastAcceptedAt = acceptedAt;",
    "if (entry.inflight && entry.inflight.state !== state) {",
    "entry.inflightAbort?.abort();",
), observable_rows(computed_rows(WS_SEQ_ITEMS, _ws_enqueue_sequence_model), _ws_enqueue_sequence_model, WS_SEQ_FAULTS),
    _ws_enqueue_sequence_model, WS_SEQ_FAULTS, gap=240)


def _hb_enqueue_abort_matrix_model(state, fault):
    same_fp, since_ms, force, stopped, unsup, has_inflight, inflight_diff = state
    if stopped or unsup:
        return ("dropped", False)
    if not force and same_fp and since_ms < 12_000:
        return ("deduped", False)
    aborts = False if fault == "skip-abort" else (has_inflight and inflight_diff)
    return ("enqueued", aborts)


HB_EA_FAULTS = ("skip-abort",)
HB_EA_ITEMS = [
    (f"sf{int(sf)}-f{int(f)}-t{t}", (sf, t, f, False, False, True, True))
    for sf in (False, True)
    for f in (False, True)
    for t in (0, 11999, 12000, 30000)
]

matrix(HEARTBEAT_REPORTER_TS, "m134_hb_reporter_enqueue_abort_matrix", (
    "entry.lastAcceptedFingerprint = fingerprint;",
    "entry.lastAcceptedAt = acceptedAt;",
    "if (entry.inflight && entry.inflight.fingerprint !== fingerprint) {",
    "entry.inflightAbort?.abort();",
), observable_rows(computed_rows(HB_EA_ITEMS, _hb_enqueue_abort_matrix_model), _hb_enqueue_abort_matrix_model, HB_EA_FAULTS),
    _hb_enqueue_abort_matrix_model, HB_EA_FAULTS, gap=240)


def run_checks(*, mutate: bool = False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
