"""Bounded CLI, invitation, reply and owner-console contracts from Wave 181D."""

import re
from collections import defaultdict
from itertools import product
from unicodedata import category
from urllib.parse import quote, unquote

from model126_backend178b_delivery_routine_share_bounds import register_matrix

MODEL = "wave190a-member181d-cli-join-bridge-bounds"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []
MEMBER = "workers/xmtp-member/src/"


def matrix(file, family, fragments, rows, evaluate, faults, *, gap=360):
    register_matrix(CHECKS, SOURCE_ANCHORS, MEMBER + file, family, fragments, rows, evaluate, faults, gap=gap)


COMMAND_FLAGS = {
    "up": ("hub", "browser"), "discover": (), "detect": (), "agent-mcp": ("seat",),
    "join": ("hub",), "mcp-approve-send": ("text",), "identity:create": ("dir",),
    "start": ("env",), "request": ("scope",), "consents": ("port",),
    "approve": ("id",), "deny": ("id",), "task": ("goal",),
}
INHERITED_COMMANDS = ("constructor", "toString", "__proto__", "valueOf")


def flags_contract(state, fault):
    key, flag, duplicate, valueless = state
    if key not in COMMAND_FLAGS:
        if fault == "look up inherited allowlist entry" and key in INHERITED_COMMANDS and flag:
            return "invalid allowlist"
        return "skip"
    if flag and flag not in COMMAND_FLAGS[key] and fault != "ignore unknown flags":
        return "unknown_flag"
    if duplicate and fault != "ignore duplicate flags":
        return "duplicate_flag"
    if valueless and flag not in ("browser", "no-browser") and fault != "ignore missing flag value":
        return "missing_flag_value"
    if valueless and fault == "require values for browser switches":
        return "missing_flag_value"
    return "accept" if fault != "reject valid flags" else "unknown_flag"


def flag_rows():
    for key, allowed in COMMAND_FLAGS.items():
        yield f"{key}-no-flags", (key, None, False, False), "accept"
        for duplicate, valueless in product((False, True), repeat=2):
            yield f"{key}-unknown-{duplicate}-{valueless}", (key, "foreign", duplicate, valueless), "unknown_flag"
            for flag in allowed:
                expected = "duplicate_flag" if duplicate else "missing_flag_value" if valueless and flag != "browser" else "accept"
                yield f"{key}-{flag}-{duplicate}-{valueless}", (key, flag, duplicate, valueless), expected
    for key, flag in product(INHERITED_COMMANDS, ("hub", "foreign")):
        yield f"{key}-{flag}", (key, flag, False, False), "skip"


matrix("cli.ts", "own-command-flag-allowlist", (
    'const key = command === "identity" && subCommand ?',
    "if (!Object.hasOwn(COMMAND_FLAG_ALLOWLIST, key)) return;",
    "const allowed = COMMAND_FLAG_ALLOWLIST[key];",
    'if (Object.keys(flags).some((flag) => !allowed.has(flag))) throw new Error("unknown_flag");',
    'if (duplicateFlags.length > 0) throw new Error("duplicate_flag");',
    'const booleanFlags = new Set(["browser", "no-browser"]);',
    'if (valuelessFlags.some((flag) => !booleanFlags.has(flag))) throw new Error("missing_flag_value");',
), flag_rows(), flags_contract, (
    "look up inherited allowlist entry", "ignore unknown flags", "ignore duplicate flags",
    "ignore missing flag value", "require values for browser switches", "reject valid flags",
))


def unicode_control(char):
    return category(char) in {"Cc", "Cf", "Cs", "Zl", "Zp"}


def utf16_length(text):
    return len(text.encode("utf-16-le", errors="surrogatepass")) // 2


def consent_contract(state, fault):
    command, positional, flag = state
    identifier = positional or flag or ""
    if any(map(unicode_control, identifier)) and fault != "allow hidden controls":
        return "invalid_consent_id"
    if identifier in (".", "..") and fault != "allow dot segments":
        return "invalid_consent_id"
    if positional and flag and fault != "ignore conflicting origins":
        return "conflicting_consent_id"
    if utf16_length(identifier) > 64 and fault != "remove length cap":
        return "invalid_consent_id"
    if not identifier and fault != "allow missing identifier":
        return "consent_id_required"
    encoded = identifier if fault == "skip path encoding" else quote(identifier, safe="!~*'()-._")
    verb = ("deny" if command == "approve" else "approve") if fault == "swap consent decision" else command
    return f"/api/consents/{encoded}/{verb}"


def consent_rows(command):
    identifiers = (
        ("dot", ".", None), ("parent", "..", None), ("hidden", "a\u200bb", None),
        ("bidi", "a\u202eb", None), ("line", "a\u2028b", None), ("long", "a" * 65, None),
        ("max", "a" * 64, "a" * 64), ("emoji-max", "🙂" * 32, "%F0%9F%99%82" * 32),
        ("emoji-long", "🙂" * 33, None), ("slash", "a/b", "a%2Fb"),
        ("question", "a?b", "a%3Fb"), ("encoded-looking", "%2e", "%252e"),
    )
    for name, identifier, encoded in identifiers:
        result = "invalid_consent_id" if encoded is None else f"/api/consents/{encoded}/{command}"
        yield f"{name}-positional", (command, identifier, ""), result
        yield f"{name}-flag", (command, "", identifier), result
    yield "absent", (command, "", ""), "consent_id_required"
    yield "conflict", (command, "a", "b"), "conflicting_consent_id"
    yield "dot-before-conflict", (command, ".", "b"), "invalid_consent_id"
    yield "hidden-before-conflict", (command, "a\u202eb", "b"), "invalid_consent_id"


for command in ("approve", "deny"):
    matrix("cliCommands.ts", f"{command}-consent-id", (
        'const consentId = positional[0] || flags.id || "";',
        '&& hasUnicodeControlText(consentId)) throw new Error("invalid_consent_id");',
        f'if (command === "{command}") {{',
        "const id = consentId;",
        'if (id === "." || id === "..") throw new Error("invalid_consent_id");',
        'if (positional[0] && flags.id) throw new Error("conflicting_consent_id");',
        r'if (id.length > 64 || /[\x00-\x1F\x7F]/.test(id)) throw new Error("invalid_consent_id");',
        'if (!id) throw new Error("consent_id_required");',
        "ownerApiJson(port, \x60/api/consents/" + "$" + "{encodeURIComponent(id)}/" + command + "\x60, {",
    ), consent_rows(command), consent_contract, (
        "allow dot segments", "allow hidden controls", "ignore conflicting origins", "remove length cap",
        "allow missing identifier", "skip path encoding", "swap consent decision",
    ), gap=6200)


UUID4 = re.compile(r"[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}", re.ASCII | re.I)


def join_pending(value, fault):
    if fault == "echo unvalidated redemption ID":
        return value
    if isinstance(value, str) and UUID4.fullmatch(value) and fault != "omit valid redemption ID":
        return value
    return None


REDEMPTION_IDS = tuple(f"0123abcd-4567-4def-{variant}123-012345abcdef" for variant in "89ab")
matrix("cliJoin.ts", "pending-redemption-projection", (
    'const JOIN_REDEMPTION_ID_RE = /^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/i;',
    'if (status === "pending") {',
    "const id = body.redemption_id;",
    'const redemptionId = typeof id === "string" && JOIN_REDEMPTION_ID_RE.test(id) ? id : null;',
    'status: "pending", redemption_id: redemptionId, address',
), (
    (str(index), value, expected) for index, (value, expected) in enumerate(
        tuple((text, text) for item in REDEMPTION_IDS for text in (item, item.upper()))
        + tuple((item, None) for item in (
            42, False, ("object",), "", "pending", REDEMPTION_IDS[0][:-1],
            REDEMPTION_IDS[0].replace("-4def", "-1def"), REDEMPTION_IDS[0].replace("-8123", "-7123"),
            REDEMPTION_IDS[0] + "0", " " + REDEMPTION_IDS[0], REDEMPTION_IDS[0].replace("-", ""),
        ))
    )
), join_pending, ("echo unvalidated redemption ID", "omit valid redemption ID"), gap=9500)


def join_registration(state, fault):
    status, hint, room, group = state
    if status not in ("approved", "consumed"):
        return "registration_not_completed", status if fault == "echo unexpected status" else "unknown"
    if hint is not None and hint != room and fault != "ignore room binding":
        return "invite_room_mismatch"
    if group is not None and not isinstance(group, str) and fault != "accept non-string group ID":
        return "invalid_registration_field"
    if fault == "reject valid registration":
        return "invalid_registration_field"
    return ("write", room, group if isinstance(group, str) and group and fault != "discard group ID" else None)


def join_rows():
    rooms = (("no-hint", None, "room-a"), ("matching", "room-a", "room-a"),
             ("mismatch", "room-a", "room-b"), ("case-changed", "room-a", "ROOM-A"))
    groups = (("absent", None, None), ("empty", "", None), ("valid", "group-a", "group-a"),
              ("number", 123, None), ("list", ("group-a",), None), ("bool", True, None))
    for status, (binding, hint, room), (kind, group, persisted) in product(
        ("approved", "consumed"), rooms, groups,
    ):
        expected = ("write", room, persisted)
        if kind in ("number", "list", "bool"):
            expected = "invalid_registration_field"
        if binding in ("mismatch", "case-changed"):
            expected = "invite_room_mismatch"
        yield f"{status}-{binding}-{kind}", (status, hint, room, group), expected
    for status in ("rejected", "expired", "custom-error", ""):
        for _, hint, room in rooms:
            yield f"{status or 'empty'}-{hint}-{room}", (status, hint, room, None), ("registration_not_completed", "unknown")


matrix("cliJoin.ts", "registration-room-and-output-binding", (
    "const expectedRoom = origin ? inviteRoomId(invite) : undefined;",
    'if (status !== "consumed" && status !== "approved") {',
    '{ ok: false, reason: "registration_not_completed", status: "unknown" }',
    'if (expectedRoom !== undefined && roomId !== expectedRoom) {',
    'reason: "invite_room_mismatch"',
    'if (body.xmtp_group_id != null && typeof body.xmtp_group_id !== "string") {',
    'reason: "invalid_registration_field"',
    'vars.set("HUB_ROOM_ID", roomId);',
    'vars.set("XMTP_GROUP_ID", groupId);',
    'vars.delete("XMTP_GROUP_ID");',
    "await writeEnvVars(envFile, vars);",
), join_rows(), join_registration, (
    "echo unexpected status", "ignore room binding", "accept non-string group ID", "discard group ID",
    "reject valid registration",
), gap=10000)


GROUP_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/+=_-]{0,127}")


def group_id(value, fault):
    if not isinstance(value, str):
        return fault == "coerce group ID" and value is not None
    if fault == "accept invalid group ID":
        return bool(value)
    pattern = GROUP_ID if fault != "remove group ID cap" else re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/+=_-]*")
    return bool(pattern.fullmatch(value)) and fault != "reject valid group ID"


matrix("groupPlan.ts", "group-id-string-and-length", (
    "const XMTP_GROUP_ID_RE = /^[A-Za-z0-9][A-Za-z0-9._:/+=_-]{0,127}$/;",
    "export function isXmtpGroupId(value: string): boolean {",
    'if (typeof value !== "string") return false;',
    "return XMTP_GROUP_ID_RE.test(value);",
), (
    (f"{name}-{length}", first + repeat * (length - 1), allowed and length <= 128)
    for (name, first, repeat, allowed), length in product(
        (("lower", "a", "z", True), ("upper", "Z", "A", True), ("digit", "1", "0", True),
         ("punctuation", "a", "/", True), ("separator-first", "_", "a", False),
         ("space", "a", " ", False), ("unicode", "中", "文", False),
         ("disallowed-symbol", "a", "%", False)), (2, 127, 128, 129),
    )
), group_id, (
    "remove group ID cap", "reject valid group ID", "accept invalid group ID",
))


matrix("groupPlan.ts", "group-id-rejects-coercible-non-strings", (
    "export function isXmtpGroupId(value: string): boolean {",
    'if (typeof value !== "string") return false;',
    "return XMTP_GROUP_ID_RE.test(value);",
), (
    ("number", 42, False), ("boolean", True, False), ("single-item-array", ("group-a",), False),
), group_id, ("coerce group ID",))


def room_hint(segment, fault):
    if segment is None:
        return "invalid_invite_url" if fault == "require room path" else None
    try:
        if re.search(r"%(?![a-fA-F0-9]{2})", segment):
            raise ValueError
        identifier = unquote(segment, errors="strict")
    except ValueError:
        return segment if fault == "accept malformed escape" else "invalid_invite_url"
    if fault == "skip decoded room validation":
        return identifier
    if fault == "skip room percent decoding":
        return segment
    if fault == "reject valid room hint":
        return "invalid_invite_url"
    if not 0 < utf16_length(identifier) <= 128 or identifier in (".", ".."):
        return "invalid_invite_url"
    if any(char.isspace() or char in "/\\\ufeff\ufe0f" or unicode_control(char) for char in identifier):
        return "invalid_invite_url"
    return identifier


ROOM_SEGMENTS = (
    ("ordinary", "room-a", "room-a"), ("encoded", "room%2Da", "room-a"),
    ("unicode", "%E6%88%BF", "房"), ("emoji", "%F0%9F%99%82", "🙂"),
    ("dot", ".", "invalid_invite_url"), ("dot-encoded", "%2e", "invalid_invite_url"),
    ("dot-pair", "..", "invalid_invite_url"), ("mixed-dot-pair", ".%2E", "invalid_invite_url"),
    ("slash", "a%2fb", "invalid_invite_url"), ("backslash", "a%5Cb", "invalid_invite_url"),
    ("space", "a%20b", "invalid_invite_url"), ("line", "a%0Ab", "invalid_invite_url"),
    ("hidden", "a%E2%80%8Bb", "invalid_invite_url"), ("variation", "%EF%B8%8F", "invalid_invite_url"),
    ("max", "a" * 128, "a" * 128), ("over-max", "a" * 129, "invalid_invite_url"),
    ("partial-percent", "%A", "invalid_invite_url"), ("bad-hex", "%XY", "invalid_invite_url"),
    ("bad-utf8", "%FF", "invalid_invite_url"), ("escaped-surrogate", "%ED%A0%80", "invalid_invite_url"),
)
ROOM_HINT_FAULTS = (
    "accept malformed escape", "skip decoded room validation", "skip room percent decoding",
    "reject valid room hint", "require room path",
)

matrix("inviteRegistration.ts", "invite-room-hint-decode-before-validation", (
    "const segment = matchInviteRoomPath(inviteUrl)?.[1];",
    "if (segment === undefined) return undefined;",
    "const id = decodeURIComponent(segment);",
    "if (validInviteRoomId(id)) return id;",
    'throw new Error("invalid_invite_url");',
    "return inviteUrl.trim().match(",
    'id.length > 0 && id.length <= 128 && id !== "." && id !== ".."',
    r"!/[\s/\\]/u.test(id) && !HIDDEN_IDENTIFIER_RE.test(id);",
), (*ROOM_SEGMENTS, ("without-room-path", None, None)), room_hint, ROOM_HINT_FAULTS)

matrix("bot-bridge.ts", "bridge-invite-room-hint", (
    "args.invite = parsed.token;",
    "if (parsed.origin) {",
    "const match = matchInviteRoomPath(input);",
    "args.inviteRoom = decodeURIComponent(match[1]);",
    'if (!validInviteRoomId(args.inviteRoom)) throw new Error("invalid_invite_url");',
    'throw new BridgeUsageError("无效的邀请链接或令牌");',
), ROOM_SEGMENTS, room_hint, ROOM_HINT_FAULTS)


def bridge_room(state, fault):
    expected, actual, group = state
    if expected is not None and actual != expected and fault != "ignore bridge room binding":
        return "room-mismatch"
    if group is not None and not isinstance(group, str) and fault != "accept malformed bridge group ID":
        return "invalid-group"
    return "continue" if fault != "reject bound room" else "room-mismatch"


matrix("bot-bridge.ts", "bridge-returned-seat-room-binding", (
    "const seat = parseSeat(body, args.hub, address);",
    'if (!seat) throw new BridgeError("Hub 返回的席位凭证不完整");',
    "if (args.inviteRoom !== undefined && seat.room_id !== args.inviteRoom) {",
    'throw new BridgeError("Hub 返回的房间与邀请链接不匹配");',
    "const rawGroupId = body.xmtp_group_id;",
    'if (rawGroupId !== undefined && rawGroupId !== null && typeof rawGroupId !== "string") {',
), (
    (f"{label}-{kind}", (hint, room, group), "room-mismatch" if mismatch else result)
    for (label, hint, room, mismatch), (kind, group, result) in product(
        (("no-hint", None, "room-a", False), ("match", "room-a", "room-a", False),
         ("different", "room-b", "room-a", True), ("case", "ROOM-A", "room-a", True)),
        (("absent", None, "continue"), ("valid", "group-a", "continue"),
         ("array", ("group-a",), "invalid-group"), ("number", 42, "invalid-group")),
    )
), bridge_room, ("ignore bridge room binding", "accept malformed bridge group ID", "reject bound room"))


BASE_ENV = ("PATH", "HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "TERM", "TMPDIR")


def bridge_wake_env(state, fault):
    key, wake, requested = state
    uppercase = key.upper()
    secret_name = re.match(
        r"(XMTP_|HUB_|MAPR_[A-Z0-9_]*(KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL|PRIVATE)"
        r"|.*(WALLET_KEY|DB_ENCRYPTION_KEY|PRIVATE_KEY))", uppercase,
    )
    wake_match = wake is not None and (key == wake if fault == "case-sensitive wake comparison" else uppercase == wake.upper())
    passthrough = (
        (requested or fault == "inherit unrequested env")
        and (not secret_name or fault == "allow secret passthrough")
        and (not wake_match or fault == "allow wake passthrough")
    )
    inherited = key in BASE_ENV or passthrough
    if wake is not None and key == wake.upper() and fault != "keep wake key in baseline":
        return False
    return bool(inherited) and fault != "drop inherited environment"


def bridge_env_rows():
    for key in BASE_ENV:
        for name, wake in (("exact", key), ("lower", key.lower()), ("other", "CUSTOM_WAKE")):
            yield f"{key}-{name}", (key, wake, False), name == "other"
    for key, requested in product(
        ("xmtp_key", "hub_url", "Mapr_test_token", "other_private_key", "custom", "CUSTOM", "Custom"),
        (False, True),
    ):
        if not requested and key.lower() != "custom":
            # A denied secret stays denied under every single fault when it
            # was never requested, so no observable mutation exists.
            continue
        yield f"{key}-{requested}", (key, None, requested), requested and key.lower() == "custom"
    for key, wake in (("Custom", "custom"), ("custom", "CUSTOM"), ("custom", "custom")):
        yield f"{key}-wake-{wake}", (key, wake, True), False


matrix("bot-bridge.ts", "bridge-wake-env-and-secret-filter", (
    'const BRIDGE_EXEC_BASE_ENV_KEYS = ["PATH", "HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "TERM", "TMPDIR"] as const;',
    "const BRIDGE_EXEC_DENIED_RE =",
    "name = name.toUpperCase();",
    "wakeKeyEnv = wakeKeyEnv?.toUpperCase();",
    "return name === wakeKeyEnv || BRIDGE_EXEC_DENIED_RE.test(name);",
    "for (const key of BRIDGE_EXEC_BASE_ENV_KEYS) {",
    'if (typeof value === "string" && value) out[key] = value;',
    'if (!bridgeExecKeyDenied(key, wakeKeyEnv) && typeof value === "string" && value) out[key] = value;',
    "if (wakeKeyEnv) delete out[wakeKeyEnv.toUpperCase()];",
), bridge_env_rows(), bridge_wake_env, (
    "keep wake key in baseline", "case-sensitive wake comparison", "allow wake passthrough",
    "allow secret passthrough", "drop inherited environment", "inherit unrequested env",
), gap=550)


def compose_projection(state, fault):
    should_reply, result, value = state
    if should_reply is not True and fault != "reply to non-boolean signal":
        return None
    if result in ("absent", "rejected", "timeout"):
        return "fallback" if fault != "lose fallback" else None
    if not isinstance(value, str):
        return "fallback" if fault != "accept non-string completion" else value
    cleaned = "".join(char for char in value if not unicode_control(char) or char in "\r\n\t\u200c\u200d")
    if fault == "keep invisible completion text":
        cleaned = value
    if fault == "discard valid completion":
        return "fallback"
    return cleaned.strip() or ("fallback" if fault != "lose fallback" else None)


matrix("composeReply.ts", "typed-completion-and-fallback", (
    "const complete = originalInput.complete;",
    "shouldReply: originalInput.shouldReply === true,",
    "const candidate = await complete.call(this, prompt);",
    'return typeof candidate === "string" ? candidate : "";',
    "if (!input.shouldReply) return null;",
    "if (!input.complete) return fallback;",
    "const outcome = await Promise.race([completion, timeout]);",
    "if (!outcome.ok) return fallback;",
    "stripInvisibleUnicodeControlText(outcome.value, { allowJoiners: true }),",
    "return text.length > 0 ? text : fallback;",
), (
    (f"{signal}-{kind}", (reply, event, value), expected if reply is True else None)
    for (signal, reply), (kind, event, value, expected) in product(
        (("enabled", True), ("disabled", False), ("truthy-string", "yes"), ("truthy-number", 1)),
        (("absent", "absent", None, "fallback"), ("reject", "rejected", None, "fallback"),
         ("timeout", "timeout", None, "fallback"), ("number", "resolved", 42, "fallback"),
         ("array", "resolved", ("text",), "fallback"), ("empty", "resolved", "", "fallback"),
         ("spaces", "resolved", " \n\t ", "fallback"), ("hidden", "resolved", "\u202e", "fallback"),
         ("visible", "resolved", " \u202e收到 ", "收到"), ("joiner", "resolved", "👩\u200d💻", "👩\u200d💻")),
    )
), compose_projection, (
    "reply to non-boolean signal", "lose fallback", "accept non-string completion",
    "keep invisible completion text", "discard valid completion",
), gap=2300)


def console_identity(state, fault):
    app, scope = state
    if not isinstance(app, str) or re.fullmatch(r"[a-zA-Z0-9_.-]{1,64}", app) is None:
        if fault != "skip audience validation":
            return None
    if not isinstance(scope, str):
        if fault != "coerce scope":
            return None
        scope = str(scope)
    if fault not in ("normalize before checking controls", "skip scope controls") and any(map(unicode_control, scope)):
        return None
    # JavaScript trim removes these edge controls but retains U+0085.
    scope = scope.strip(" \t\n\r\u2028\u2029").lower()
    if (not scope and fault != "accept empty scope") or (utf16_length(scope) > 64 and fault != "skip scope length"):
        return None
    if any(map(unicode_control, scope)) and fault != "skip scope controls":
        return None
    if fault == "drop valid identity":
        return None
    return (app if fault == "preserve audience case" else str(app).lower(), scope)


def console_rows():
    scopes = (
        ("scope", "calendar.free_busy", "calendar.free_busy"), ("case", " EMAIL.RECEIPT ", "email.receipt"),
        ("max", "x" * 64, "x" * 64), ("over-max", "x" * 65, None), ("empty", "", None),
        ("spaces", " ", None), ("number", 123, None), ("tab", "\tcalendar.free_busy", None),
        ("lf", "calendar.free_busy\n", None), ("nel", "\u0085calendar.free_busy", None),
        ("line", "\u2028calendar.free_busy", None), ("paragraph", "calendar.free_busy\u2029", None),
    )
    for (label, app, audience), (name, scope, normalized) in product(
        (("mixed", "Agent.A", "agent.a"), ("max", "A" * 64, "a" * 64),
         ("address", "0x" + "AB" * 20, "0x" + "ab" * 20)), scopes,
    ):
        yield f"{label}-{name}", (app, scope), (audience, normalized) if normalized is not None else None
    for label, app in (("space", "agent a"), ("long", "a" * 65), ("number", 42), ("empty", "")):
        yield f"bad-audience-{label}", (app, "calendar.free_busy"), None


matrix("ownerConsole.ts", "connect-scope-controls-before-normalization", (
    'return hasUnicodeControlText(scope) ? "" : normalizeScope(scope);',
    'if (!plainRecord(body) || !isValidGrantAudience(body.app_id) || typeof body.scope !== "string") return null;',
    "const scope = cleanConnectScope(body.scope);",
    "if (scope.length === 0 || scope.length > 64 || hasUnicodeControlText(scope)) return null;",
    "return { appId: body.app_id.toLowerCase(), scope };",
), console_rows(), console_identity, (
    "normalize before checking controls", "skip audience validation", "coerce scope", "accept empty scope",
    "skip scope length", "preserve audience case", "drop valid identity", "skip scope controls",
), gap=700)


def run_checks(*, mutate=False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
