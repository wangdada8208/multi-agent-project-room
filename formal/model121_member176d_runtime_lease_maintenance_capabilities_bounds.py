"""Wave 184A bounded XMTP-member startup, lease, maintenance, and consent contracts.

Inputs are environment strings, lease-clock events, maintenance ticks, shutdown
calls, and bounded consent states.  The models perform no I/O; they classify the
ordering and validation behavior implemented by the current TypeScript source.
"""

from collections import defaultdict
from urllib.parse import urlsplit

from model67util import SourceCase, TransitionCase

MODEL = "wave184a-member176d-runtime-lease-maintenance-capabilities"
CONFIG = "workers/xmtp-member/src/runtime/config.ts"
CAPABILITIES = "workers/xmtp-member/src/capabilities.ts"
LOCAL_LOOP = "workers/xmtp-member/src/localLoop.ts"
HUB_CLIENT = "workers/xmtp-member/src/helper/hubClient.ts"
LEASE = "workers/xmtp-member/src/runtime/lease.ts"
MAINTENANCE = "workers/xmtp-member/src/runtime/maintenance.ts"
PROCESS = "workers/xmtp-member/src/runtime/process.ts"
CONSENT_RUNTIME = "workers/xmtp-member/src/runtime/consentRuntime.ts"
CONSENT_ACTIONS = "workers/xmtp-member/src/consentActions.ts"
START_MEMBER = "workers/xmtp-member/src/runtime/startMember.ts"


def cases(path, family, fragments, step, rows, *, gap=450):
    for name, initial, actions, expected, fault in rows:
        def transition(state, action, mutate, fault=fault):
            return step(state, action, fault if mutate else None)

        source = SourceCase(
            f"{family}-{name}", f"{family} {name} yields {expected!r}", fault, fragments, gap,
        )
        yield TransitionCase(path, source, initial, actions, transition, expected)


def row(name, initial, actions, step, fault):
    value = initial
    for action in actions:
        value = step(value, action, None)
    return name, initial, actions, value, fault


def port_step(state, action, fault):
    raw = state
    if raw is None:
        if fault == "reject missing owner notes port":
            return "error"
        text = "8787"
    else:
        text = raw
    digits = text.isdigit() and 1 <= len(text) <= 5
    if not digits:
        return text if fault == "accept nonnumeric owner notes port" else "error"
    port = int(text)
    if not 1 <= port <= 65535:
        return str(port) if fault == "accept out-of-range owner notes port" else "error"
    if fault == "reject boundary owner notes ports" and port in (1, 65535):
        return "error"
    if fault == "preserve leading zeroes":
        return text
    return str(port)


def owner_port_cases():
    fragments = (
        "export function normalizeOwnerNotesPort(raw: string | undefined): string {",
        'const text = raw === undefined ? "8787" : raw;',
        'if (!/^\\d{1,5}$/.test(text)) throw new Error("invalid_owner_notes_port");',
        "if (!Number.isSafeInteger(port) || port < 1 || port > 65_535)",
        "return String(port);",
    )
    rows = [
        ("default", None, "reject missing owner notes port"),
        ("minimum", "1", "reject boundary owner notes ports"),
        ("maximum", "65535", "reject boundary owner notes ports"),
        ("leading-zero", "00080", "preserve leading zeroes"),
        ("zero", "0", "accept out-of-range owner notes port"),
        ("above-max", "65536", "accept out-of-range owner notes port"),
        ("too-long", "123456", "accept nonnumeric owner notes port"),
        ("signed", "+80", "accept nonnumeric owner notes port"),
        ("decimal", "80.0", "accept nonnumeric owner notes port"),
        ("empty", "", "accept nonnumeric owner notes port"),
        ("whitespace", " 80", "accept nonnumeric owner notes port"),
        ("ordinary", "0443", "preserve leading zeroes"),
    ]
    yield from cases(CONFIG, "member-config-owner-notes-port", fragments, port_step, (
        row(name, raw, ("normalize",), port_step, fault) for name, raw, fault in rows
    ), gap=520)


def valid_room_id(value, fault=None):
    if value in (".", "..") and fault != "accept dot hub room ids":
        return False
    if len(value) == 0 or len(value) > 128:
        return fault == "accept empty or long hub room ids"
    if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in value):
        return fault == "accept whitespace or control hub room ids"
    if any(ord(ch) in (0x200B, 0x200C, 0x200D, 0xFEFF) for ch in value):
        return fault == "accept hidden hub room ids"
    if fault == "ascii-only hub room ids" and not value.isascii():
        return False
    return True


def room_id_step(state, action, fault):
    return "valid" if valid_room_id(state, fault) else "invalid"


def room_id_cases():
    fragments = (
        "function validHubRoomId(value: string): boolean {",
        'if (value === "." || value === "..") return false;',
        "return value.length > 0 && value.length <= 128",
        "HIDDEN_IDENTIFIER_RE.test(value)",
        'throw new Error("invalid_hub_room_id");',
    )
    rows = [
        ("dot", ".", "accept dot hub room ids"),
        ("dotdot", "..", "accept dot hub room ids"),
        ("empty", "", "accept empty or long hub room ids"),
        ("long", "r" * 129, "accept empty or long hub room ids"),
        ("space", "room id", "accept whitespace or control hub room ids"),
        ("newline", "room\nid", "accept whitespace or control hub room ids"),
        ("nul", "room\x00id", "accept whitespace or control hub room ids"),
        ("zero-width", "room\u200bid", "accept hidden hub room ids"),
        ("unicode", "房间-甲", "ascii-only hub room ids"),
        ("punctuation", "room_甲-01:west", "ascii-only hub room ids"),
    ]
    yield from cases(CONFIG, "member-config-hub-room-id", fragments, room_id_step, (
        row(name, value, ("validate",), room_id_step, fault) for name, value, fault in rows
    ), gap=2600)


def group_id_step(state, action, fault):
    value = state
    first_ok = bool(value) and value[0].isalnum() and value[0].isascii()
    rest = value[1:] if value else ""
    rest_ok = all(ch.isascii() and (ch.isalnum() or ch in "._:/+=_-") for ch in rest)
    length_ok = len(value) <= 128
    if fault == "allow punctuation-led group ids":
        first_ok = bool(value)
    if fault == "allow oversized group ids":
        length_ok = True
    if fault == "allow empty group ids":
        first_ok = True
        length_ok = True
    if fault == "allow whitespace group ids":
        rest_ok = True
    if fault == "allow unicode group ids":
        first_ok = bool(value)
        rest_ok = True
    valid = first_ok and rest_ok and length_ok
    if fault == "invert group id validation":
        valid = not valid
    return "valid" if valid else "invalid"


def group_id_cases():
    fragments = (
        "const XMTP_GROUP_ID_RE = /^[A-Za-z0-9][A-Za-z0-9._:/+=_-]{0,127}$/;",
        'throw new Error("invalid_xmtp_group_id");',
        "if (!XMTP_GROUP_ID_RE.test(groupId))",
    )
    rows = [
        ("ordinary", "abcDEF012", "invert group id validation"),
        ("all-punctuation", "a._:/+=_-z", "invert group id validation"),
        ("leading-underscore", "_abc", "allow punctuation-led group ids"),
        ("leading-dot", ".abc", "allow punctuation-led group ids"),
        ("empty", "", "allow empty group ids"),
        ("long", "a" * 129, "allow oversized group ids"),
        ("space", "ab cd", "allow whitespace group ids"),
        ("unicode", "abé", "allow unicode group ids"),
    ]
    yield from cases(CONFIG, "member-config-xmtp-group-id", fragments, group_id_step, (
        row(name, value, ("validate",), group_id_step, fault) for name, value, fault in rows
    ), gap=2600)


def valid_origin(value, fault=None):
    if len(value) > 2048 or value != value.strip() or any(ch.isspace() for ch in value):
        return fault == "allow whitespace around hub origin"
    try:
        parsed = urlsplit(value)
    except ValueError:
        return False
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return fault == "allow non-http hub origin"
    if (parsed.username or parsed.password) and fault != "allow hub origin credentials":
        return False
    if parsed.path not in ("", "/") and fault != "allow hub origin path":
        return False
    if parsed.query and fault != "allow hub origin query":
        return False
    if parsed.fragment and fault != "allow hub origin fragment":
        return False
    if fault == "reject valid hub origins":
        return False
    if fault == "require pathless hub origin" and parsed.path == "/":
        return False
    return True


def origin_step(state, action, fault):
    return "valid" if valid_origin(state, fault) else "invalid"


def hub_origin_cases():
    fragments = (
        "function validHubBindingOrigin(value: string): boolean {",
        "value.length > 2048 ||",
        "value !== value.trim() ||",
        "if (!isHttpOrigin(value)) return false;",
        "!url.username &&",
        "!url.password &&",
        '(url.pathname === "/" || url.pathname === "") &&',
        "!url.search &&",
        "!url.hash",
    )
    rows = [
        ("https", "https://hub.example.com", "reject valid hub origins"),
        ("loopback-http", "http://127.0.0.1:8787", "reject valid hub origins"),
        ("trailing-space", "https://hub.example.com ", "allow whitespace around hub origin"),
        ("inner-space", "https://hub exam.com", "allow whitespace around hub origin"),
        ("ftp", "ftp://hub.example.com", "allow non-http hub origin"),
        ("userinfo", "https://user:pw@hub.example.com", "allow hub origin credentials"),
        ("path", "https://hub.example.com/api", "allow hub origin path"),
        ("query", "https://hub.example.com/?x=1", "allow hub origin query"),
        ("fragment", "https://hub.example.com/#frag", "allow hub origin fragment"),
        ("root-slash", "https://hub.example.com/", "require pathless hub origin"),
    ]
    yield from cases(CONFIG, "member-config-hub-origin", fragments, origin_step, (
        row(name, value, ("validate",), origin_step, fault) for name, value, fault in rows
    ), gap=760)


def model_url_step(state, action, fault):
    value = state
    stripped = value.strip()
    if len(stripped) > 2048 or any(ch.isspace() or ch == "\\" for ch in stripped):
        return "valid" if fault == "allow bounded model url whitespace" else "invalid"
    try:
        parsed = urlsplit(stripped)
    except ValueError:
        return "invalid"
    host = parsed.hostname or ""
    loopback = host in ("localhost", "127.0.0.1", "::1") or host.endswith(".localhost")
    allowed = parsed.scheme == "https" or (parsed.scheme == "http" and loopback)
    if fault == "allow plaintext remote model url" and parsed.scheme == "http" and not loopback:
        allowed = True
    if fault == "allow non-http model url" and parsed.scheme not in ("http", "https"):
        allowed = True
    if fault == "require default model host" and host != "api.openai.com":
        allowed = False
    return "valid" if allowed else "invalid"


def model_url_cases():
    fragments = (
        "const memberModelUrl = env.MEMBER_MODEL_URL?.trim();",
        "memberModelUrl.length > 2048 || /[\\s\\\\]/u.test(memberModelUrl) ||",
        "HIDDEN_IDENTIFIER_RE.test(env.MEMBER_MODEL_URL ?? \"\") ||",
        "!isAllowedHttpsOrLoopbackHttpUrl(memberModelUrl)",
        'throw new Error("invalid_member_model_url");',
    )
    rows = [
        ("https", "https://api.example.com/v1", "require default model host"),
        ("loopback", "http://127.0.0.1:11434/v1", "require default model host"),
        ("remote-http", "http://model.example.com/v1", "allow plaintext remote model url"),
        ("ftp", "ftp://model.example.com/v1", "allow non-http model url"),
        ("whitespace", "https://api.example.com/v 1", "allow bounded model url whitespace"),
    ]
    yield from cases(CONFIG, "member-config-model-url", fragments, model_url_step, (
        row(name, value, ("validate",), model_url_step, fault) for name, value, fault in rows
    ), gap=520)


def capability_step(state, action, fault):
    raw, mode = state
    allowed = ("mcp", "watch", "send", "notify")
    hidden_chars = (0x200B, 0x200C, 0x200D, 0xFEFF)
    hidden = any(ord(ch) in hidden_chars for ch in raw)
    if hidden and fault != "ignore hidden capability input":
        return "unknown_capability"
    if hidden and fault == "ignore hidden capability input":
        raw = "".join(ch for ch in raw if ord(ch) not in hidden_chars)
    caps = []
    unknown = False
    for part in raw.split(",") if raw else ():
        cap = part.strip()
        if fault == "casefold capability names":
            cap = cap.lower()
        if cap in allowed:
            if cap not in caps:
                caps.append(cap)
        else:
            unknown = True
    if unknown and fault != "allow unknown capabilities":
        return "unknown_capability"
    if mode not in ("active", "watch") and fault != "accept invalid response mode":
        return "invalid_response_mode"
    if mode == "watch" and "watch" not in caps and fault != "skip watch capability requirement":
        return "capability_denied:watch"
    if fault == "drop mcp capability" and "mcp" in caps:
        caps.remove("mcp")
    if fault == "drop notify capability" and "notify" in caps:
        caps.remove("notify")
    if fault == "forbid watch capability" and "watch" in caps:
        return "unknown_capability"
    if fault == "require at least one capability" and not caps:
        return "unknown_capability"
    if "send" in caps and "mcp" not in caps and fault != "skip send requires mcp":
        return "capability_denied:mcp"
    if fault == "invert send dependency" and "send" in caps and "mcp" in caps:
        return "capability_denied:mcp"
    if fault == "preserve duplicate capabilities":
        raw_caps = []
        for part in raw.split(",") if raw else ():
            cap = part.strip()
            if cap in allowed:
                raw_caps.append(cap)
        return tuple(sorted(raw_caps)), mode
    return tuple(sorted(caps)), mode


def capability_cases():
    fragments = (
        'const capabilities = ["mcp", "watch", "send", "notify"] as const;',
        'if (HIDDEN_IDENTIFIER_RE.test(raw)) throw new Error("unknown_capability");',
        'if (!cap) throw new Error("unknown_capability");',
        'if (mode !== "active" && mode !== "watch") throw new Error("invalid_response_mode");',
        'if (mode === "watch" && !caps.has("watch")) throw new Error("capability_denied:watch");',
        'if (caps.has("send") && !caps.has("mcp")) throw new Error("capability_denied:mcp");',
    )
    rows = [
        ("empty-active", ("", "active"), "require at least one capability"),
        ("mcp-active", ("mcp", "active"), "drop mcp capability"),
        ("watch-mode", ("watch", "watch"), "forbid watch capability"),
        ("watch-mcp-mode", ("watch,mcp", "watch"), "forbid watch capability"),
        ("send-with-mcp", ("send,mcp", "active"), "invert send dependency"),
        ("mcp-send-spaced", (" mcp , send ", "active"), "invert send dependency"),
        ("notify", ("notify", "active"), "drop notify capability"),
        ("duplicate", ("mcp,mcp,notify", "active"), "preserve duplicate capabilities"),
        ("unknown", ("bogus", "active"), "allow unknown capabilities"),
        ("mixed-unknown", ("mcp,bogus", "active"), "allow unknown capabilities"),
        ("hidden", ("mcp\u200b", "active"), "ignore hidden capability input"),
        ("uppercase", ("MCP", "active"), "casefold capability names"),
        ("watch-missing", ("mcp", "watch"), "skip watch capability requirement"),
        ("watch-empty", ("", "watch"), "skip watch capability requirement"),
        ("send-alone", ("send", "active"), "skip send requires mcp"),
        ("send-notify", ("send,notify", "active"), "skip send requires mcp"),
        ("invalid-mode", ("mcp", "respond"), "accept invalid response mode"),
        ("empty-watch-send", ("send,watch", "watch"), "skip send requires mcp"),
        ("order-independent", ("notify,watch,mcp,send", "watch"), "invert send dependency"),
        ("blank-entry", ("mcp,,notify", "active"), "allow unknown capabilities"),
        ("space-only", ("   ", "active"), "allow unknown capabilities"),
        ("all-active", ("mcp,watch,send,notify", "active"), "invert send dependency"),
        ("watch-first", ("watch,send,mcp", "watch"), "invert send dependency"),
        ("watch-unknown", ("watch,bogus", "watch"), "allow unknown capabilities"),
        ("hidden-empty", ("\u200b", "active"), "ignore hidden capability input"),
    ]
    yield from cases(CAPABILITIES, "member-capability-whitelist", fragments, capability_step, (
        row(name, state, ("parse",), capability_step, fault) for name, state, fault in rows
    ), gap=620)


def parse_guard_step(state, action, fault):
    raw = state
    if raw is None:
        return "error" if fault == "reject missing guard limit" else "undefined"
    if raw == "":
        if fault == "treat empty guard limit as zero":
            return 0
        return "undefined"
    digits = raw.isdigit()
    if fault == "accept signed guard limits" and raw.lstrip("+-").isdigit():
        digits = True
    if not digits:
        return raw if fault == "accept malformed guard limits" else "undefined"
    value = int(raw)
    in_range = 0 <= value <= 1000
    if fault == "accept oversized guard limits":
        in_range = value >= 0
    if fault == "accept signed guard limits":
        in_range = True
    if fault == "reject zero guard limit" and value == 0:
        return "undefined"
    if fault == "reject upper guard boundary" and value == 1000:
        return "undefined"
    if not in_range:
        return "undefined"
    if fault == "increment parsed guard limit":
        return value + 1
    return value


def loop_parse_cases():
    fragments = (
        "export function parseLoopGuardLimit(raw: string | undefined): number | undefined {",
        'if (raw === undefined || raw === "") return undefined;',
        'if (!/^\\d+$/.test(raw)) return undefined;',
        "if (!Number.isSafeInteger(value) || value < 0 || value > 1_000) return undefined;",
        "return value;",
    )
    rows = [
        ("undefined", None, "reject missing guard limit"),
        ("empty", "", "treat empty guard limit as zero"),
        ("zero", "0", "reject zero guard limit"),
        ("one", "1", "increment parsed guard limit"),
        ("six", "6", "increment parsed guard limit"),
        ("thousand", "1000", "reject upper guard boundary"),
        ("thousand-one", "1001", "accept oversized guard limits"),
        ("negative", "-1", "accept signed guard limits"),
        ("plus", "+6", "accept signed guard limits"),
        ("decimal", "6.0", "accept malformed guard limits"),
    ]
    yield from cases(LOCAL_LOOP, "member-loop-guard-limit-parse", fragments, parse_guard_step, (
        row(name, raw, ("parse",), parse_guard_step, fault) for name, raw, fault in rows
    ), gap=520)


def decide_controlled(text, turn_index):
    if "@codex" in text.lower() or "@all" in text.lower() or "@全体" in text:
        return True, "mentioned"
    if turn_index % 2 == 0:
        return True, "turn"
    return False, "not_this_turn"


def loop_ingest_step(state, action, fault):
    turn_index, turns_seen, chain = state[:3]
    sender, text, limit = action.split("|", 2)
    limit = int(limit)
    is_agent = sender == "agent"
    prev_chain = chain
    if fault == "invert agent chain update":
        next_chain = 0 if is_agent else prev_chain + 1
    else:
        next_chain = prev_chain + 1 if is_agent else 0
    guard_active = limit > 0 and next_chain >= limit
    if fault == "guard only above limit":
        guard_active = limit > 0 and next_chain > limit
    reply, reason = decide_controlled(text, turn_index)
    outbound = "none"
    if guard_active:
        if reply:
            reason = "loop_guard"
            crossing = prev_chain < limit
            if fault == "notice every guarded turn":
                crossing = True
            if fault == "reply through loop guard":
                reason = "mentioned" if "@codex" in text.lower() else "turn"
                outbound = "ack"
            elif crossing:
                outbound = "notice"
        else:
            reason = "not_this_turn"
    elif reply:
        outbound = "ack"
    safe_index = turn_index + 1
    if safe_index >= 2**53 - 1:
        safe_index %= 2
    return (safe_index, min(turns_seen + 1, 2**53 - 1), min(next_chain, 2**53 - 1), reason, outbound)


def loop_ingest_cases():
    fragments = (
        "const prevChain = state.agentChain;",
        "const agentChain = senderIsAgent ? prevChain + 1 : 0;",
        "const guardActive = guardLimit > 0 && agentChain >= guardLimit;",
        'reason = "loop_guard";',
        "if (prevChain < guardLimit) {",
        'outbound = `连续 ${guardLimit} 轮只有 Agent 在说话，我先停一下；人类发任意消息即恢复。`;',
        "turnIndex: state.turnIndex + 1,",
        "next.turnsSeen = Math.min(next.turnsSeen, Number.MAX_SAFE_INTEGER);",
    )
    specs = [
        ("crossing-mention", (0, 0, 1), ("agent|@Codex hi|2",), "reply through loop guard"),
        ("crossing-turn", (0, 0, 1), ("agent|plain|2",), "reply through loop guard"),
        ("not-crossing-yet", (0, 0, 0), ("agent|@Codex hi|2",), "invert agent chain update"),
        ("second-guarded-notice", (0, 0, 1), ("agent|@Codex hi|2", "agent|@Codex again|2"), "notice every guarded turn"),
        ("human-resets", (0, 0, 3), ("human|@Codex hi|2",), "invert agent chain update"),
        ("human-after-agent", (0, 0, 1), ("agent|plain|3", "human|@Codex hi|3"), "invert agent chain update"),
        ("guard-disabled-zero", (0, 0, 5), ("agent|@Codex hi|0",), "invert agent chain update"),
        ("guard-one", (0, 0, 0), ("agent|plain|1",), "guard only above limit"),
        ("not-turn-no-notice", (1, 0, 1), ("agent|plain|2",), "invert agent chain update"),
        ("broadcast-crossing", (1, 0, 1), ("agent|@all hello|2",), "reply through loop guard"),
        ("turn-alternates", (1, 0, 0), ("agent|plain|4",), "invert agent chain update"),
        ("counter-increments", (2, 4, 0), ("human|plain|6",), "invert agent chain update"),
        ("safe-turn-turn", (0, 9, 2), ("agent|plain|3",), "invert agent chain update"),
        ("stale-guard-silent", (0, 0, 3), ("agent|@Codex hi|2",), "notice every guarded turn"),
        ("mention-after-reset", (0, 0, 2), ("human|@Codex hi|1",), "invert agent chain update"),
    ]
    yield from cases(LOCAL_LOOP, "member-loop-guard-ingest", fragments, loop_ingest_step, (
        row(name, initial, actions, loop_ingest_step, fault) for name, initial, actions, fault in specs
    ), gap=760)


def hub_lease_step(state, action, fault):
    lease_state, deadline, now, epoch, verifies = state

    def expire(status, end, clock):
        if status == "online" and clock >= end and fault != "skip lease expiry":
            return "stale_lease", 0
        return status, end

    kind, _, arg = action.partition(":")
    if kind == "tick":
        now = int(arg)
        lease_state, deadline = expire(lease_state, deadline, now)
    elif kind == "suspend":
        target = arg
        if lease_state == "revoked":
            if fault == "revoked lease obeys later pause" and target == "paused":
                lease_state = "paused"
            return lease_state, deadline, now, epoch, verifies
        if fault == "ignore revocation" and target == "revoked":
            return lease_state, deadline, now, epoch, verifies
        if fault == "keep deadline across suspend":
            pass
        else:
            deadline = 0
        if lease_state == target and fault == "restart suspended lease controller":
            epoch += 1
        lease_state = target
    elif kind == "verify":
        verified = int(arg)
        lease_state, deadline = expire(lease_state, deadline, now)
        if fault == "ignore verification":
            return lease_state, deadline, now, epoch, verifies
        valid = True
        if verified > now and fault != "accept future verification":
            valid = False
        if verified + 45000 <= now and fault != "accept stale verification":
            valid = False
        if lease_state == "revoked" and fault != "resurrect revoked lease":
            valid = False
        if valid:
            nonincreasing = verified + 45000 <= deadline
            if not nonincreasing or fault == "accept nonincreasing verification":
                if not nonincreasing or fault == "accept nonincreasing verification":
                    deadline = verified + 45000
                verifies += 1
                if lease_state != "online":
                    epoch += 1
                lease_state = "online"
    return lease_state, deadline, now, epoch, verifies


def hub_lease_cases():
    fragments = (
        "export const SEAT_LEASE_MS = 45_000;",
        'let state: LeaseState = "stale_lease";',
        'if (state === "revoked") return;',
        'if (state === "online" && now() >= deadline) suspend("stale_lease");',
        'if (state === "revoked" || verifiedAt > current || verifiedAt + SEAT_LEASE_MS <= current) return;',
        "if (verifiedAt + SEAT_LEASE_MS <= deadline) return;",
        "deadline = verifiedAt + SEAT_LEASE_MS;",
        'state = "online";',
    )
    init = ("stale_lease", 0, 1000, 0, 0)
    specs = [
        ("fresh-verification", init, ("verify:1000",), "ignore verification"),
        ("future-rejected", init, ("verify:1001",), "accept future verification"),
        ("edge-accepted", init, ("verify:1000",), "ignore verification"),
        ("stale-boundary-rejected", ("stale_lease", 0, 46000, 0, 0), ("verify:1000",), "accept stale verification"),
        ("stale-inside-accepted", ("stale_lease", 0, 45999, 0, 0), ("verify:1000",), "ignore verification"),
        ("newer-extends", init, ("verify:1000", "tick:2000", "verify:2000"), "ignore verification"),
        ("older-ignored", ("stale_lease", 0, 2000, 0, 0), ("verify:2000", "tick:3000", "verify:1500"), "accept nonincreasing verification"),
        ("equal-ignored", ("stale_lease", 0, 2000, 0, 0), ("verify:2000", "verify:2000"), "accept nonincreasing verification"),
        ("expires-at-deadline", init, ("verify:1000", "tick:46000"), "skip lease expiry"),
        ("before-deadline-online", init, ("verify:1000", "tick:45999"), "ignore verification"),
        ("pause-clears-deadline", init, ("verify:1000", "suspend:paused"), "keep deadline across suspend"),
        ("pause-idempotent", init, ("verify:1000", "suspend:paused", "suspend:paused"), "restart suspended lease controller"),
        ("revoke-terminal", init, ("verify:1000", "suspend:revoked", "verify:1000"), "resurrect revoked lease"),
        ("revoke-ignores-pause", init, ("suspend:revoked", "suspend:paused"), "revoked lease obeys later pause"),
        ("stale-reverify", init, ("verify:1000", "tick:46000", "verify:46000"), "ignore verification"),
        ("clock-backwards-keeps-monotonic-deadline", init, ("verify:1000", "tick:0", "verify:0"), "ignore verification"),
        ("paused-not-expired", init, ("verify:1000", "suspend:paused", "tick:99999"), "keep deadline across suspend"),
        ("online-refresh-keeps", init, ("verify:1000", "verify:1500"), "ignore verification"),
        ("zero-clock-valid", ("stale_lease", 0, 0, 0, 0), ("verify:0",), "ignore verification"),
        ("negative-stale", ("stale_lease", 0, 50000, 0, 0), ("verify:0",), "accept stale verification"),
        ("large-fresh", ("stale_lease", 0, 100000, 0, 0), ("verify:60000",), "ignore verification"),
        ("suspend-before-online", init, ("suspend:paused", "verify:1000"), "ignore verification"),
        ("revoke-after-pause", init, ("suspend:paused", "suspend:revoked"), "ignore revocation"),
        ("expiry-then-observed", init, ("verify:1000", "tick:46000"), "skip lease expiry"),
        ("future-one-ms", init, ("verify:1001",), "accept future verification"),
    ]
    yield from cases(HUB_CLIENT, "member-hub-seat-lease-clock", fragments, hub_lease_step, (
        row(name, initial, actions, hub_lease_step, fault) for name, initial, actions, fault in specs
    ), gap=780)

def lease_fetch_step(state, action, fault):
    managed, stopping, seat_online, operation_aborted, caller_signal = state
    events = []
    if stopping:
        if fault != "check caller before stopping":
            return (*events, "lifetime-abort")
        events.append("stopping-seen")
    seat_aborted = managed and not seat_online
    if seat_aborted and fault != "skip stale seat check":
        return (*events, "seat-abort")
    combined = managed or operation_aborted
    if caller_signal and fault != "drop caller signal":
        events.append("caller-combined")
    if operation_aborted and fault != "skip operation abort check":
        return (*events, "operation-abort")
    if caller_signal and fault == "ignore caller cancellation":
        return (*events, "uncancellable-dispatch")
    return (*events, "dispatch")


def lease_fetch_cases():
    fragments = (
        "if (stopping) lifetime.signal.throwIfAborted();",
        "if (init?.signal === undefined && input instanceof Request)",
        "const current = seatSignal();",
        "current.throwIfAborted();",
        "if (managedSeatId || operation.getStore() && operation.getStore() !== current) {",
        "if (init?.signal) signals.push(init.signal);",
        "init = { ...init, signal: AbortSignal.any(signals) };",
        "const signal = operationSignal();",
        "signal.throwIfAborted();",
        "return fetch(input, { ...init, signal: init?.signal ? AbortSignal.any([signal, init.signal]) : signal });",
    )
    bools = (False, True)
    specs = []
    index = 0
    for managed in bools:
        for stopping in bools:
            for seat_online in bools:
                for op_aborted in bools:
                    if len(specs) >= 14:
                        break
                    caller = (index % 2 == 0)
                    if stopping:
                        fault = "check caller before stopping"
                    elif managed and not seat_online:
                        fault = "skip stale seat check"
                    elif op_aborted:
                        fault = "skip operation abort check"
                    elif caller:
                        fault = "drop caller signal"
                    else:
                        fault = "ignore caller cancellation"
                    specs.append((f"matrix-{index}", (managed, stopping, seat_online, op_aborted, caller), ("fetch",), fault))
                    index += 1
    extras = [
        ("caller-combined-managed", (True, False, True, False, True), ("fetch",), "drop caller signal"),
        ("caller-ignored-unmanaged", (False, False, True, False, True), ("fetch",), "ignore caller cancellation"),
        ("online-managed", (True, False, True, False, True), ("fetch",), "drop caller signal"),
        ("stopping-precedes-seat", (True, True, False, False, False), ("fetch",), "check caller before stopping"),
    ]
    yield from cases(LEASE, "member-runtime-guarded-fetch", fragments, lease_fetch_step, (
        row(name, initial, actions, lease_fetch_step, fault) for name, initial, actions, fault in (*specs, *extras)
    ), gap=900)


def checkpoint_step(state, action, fault):
    cloud, hub, room, token, head, last, auth_aborted, lifetime_aborted = state
    write = fault != "skip local checkpoint write"
    gate = bool(cloud and hub and room and token and head > last)
    if fault == "upload duplicate checkpoint seq":
        gate = bool(cloud and hub and room and token)
    if fault == "upload without full cloud binding":
        gate = head > last
    upload = gate and not auth_aborted and not lifetime_aborted
    if fault == "use stale authorization signal" and gate:
        upload = not lifetime_aborted
    if fault == "use stale lifetime signal" and gate:
        upload = not auth_aborted
    if upload:
        new_last = head if fault != "forget uploaded checkpoint seq" else last
        return (write, True, new_last)
    return (write, False, last)


def checkpoint_cases():
    fragments = (
        "let lastUploadedCheckpointSeq = -1;",
        "if (!result.ok || !result.head) return;",
        "await writeJsonSecure(deps.checkpointPath, checkpoint);",
        'const cloudSeatId = (process.env.MAPR_SEAT_ID || "").trim();',
        'const hubOrigin = (deps.hubBaseUrl || "").trim().replace(/\\/+$/, "");',
        "if (cloudSeatId && hubOrigin && deps.hubRoomId && currentHubToken && checkpoint.head_seq > lastUploadedCheckpointSeq) {",
        "const authorization = deps.authorizationSignal?.();",
        "AbortSignal.any([deps.lifetimeSignal, authorization])",
        "if (res.ok) lastUploadedCheckpointSeq = checkpoint.head_seq;",
    )
    specs = [
        ("first-upload", ("seat", "hub", "room", "token", 7, -1, False, False), "skip local checkpoint write"),
        ("duplicate-skipped", ("seat", "hub", "room", "token", 7, 7, False, False), "upload duplicate checkpoint seq"),
        ("newer-upload", ("seat", "hub", "room", "token", 8, 7, False, False), "forget uploaded checkpoint seq"),
        ("missing-seat", ("", "hub", "room", "token", 7, -1, False, False), "upload without full cloud binding"),
        ("missing-hub", ("seat", "", "room", "token", 7, -1, False, False), "upload without full cloud binding"),
        ("missing-room", ("seat", "hub", "", "token", 7, -1, False, False), "upload without full cloud binding"),
        ("missing-token", ("seat", "hub", "room", "", 7, -1, False, False), "upload without full cloud binding"),
        ("auth-aborted", ("seat", "hub", "room", "token", 7, -1, True, False), "use stale authorization signal"),
        ("lifetime-aborted", ("seat", "hub", "room", "token", 7, -1, False, True), "use stale lifetime signal"),
        ("zero-head-upload", ("seat", "hub", "room", "token", 0, -1, False, False), "skip local checkpoint write"),
    ]
    yield from cases(MAINTENANCE, "member-maintenance-checkpoint-upload", fragments, checkpoint_step, (
        row(name, initial, ("write",), checkpoint_step, fault) for name, initial, fault in specs
    ), gap=900)


def maintenance_tick_step(state, action, fault):
    access, seat_unavailable, lifetime_aborted, revocation_ready, running = state
    lanes = []
    consent_gate = access == "active" and not seat_unavailable
    if fault == "run consent in watch mode":
        consent_gate = not seat_unavailable
    if fault == "run consent while seat unavailable":
        consent_gate = access == "active"
    if fault == "skip consent maintenance lane":
        consent_gate = False
    if consent_gate:
        lanes.append("consent")
    if fault != "skip ledger maintenance lane":
        lanes.append("ledger")
    lanes.append("room-settings")
    if revocation_ready or fault == "run revocations before ready":
        lanes.append("revocations")
    started = []
    for lane in lanes:
        already = lane in running
        if already and fault != "reenter running maintenance lane":
            continue
        started.append(lane)
    applied = "settings-deferred" if lifetime_aborted and fault != "apply settings after lifetime abort" else "settings-applied"
    return tuple(started), applied


def maintenance_timer_cases():
    fragments = (
        "const running = new Set<string>();",
        "if (running.has(lane)) return;",
        "running.add(lane);",
        "if (!deps.lifetimeSignal?.aborted) return operation();",
        'if (deps.accessMode === "active" && !deps.seatUnavailable()) {',
        'runExclusive("consent", deps.reconcileConsentLifecycle',
        'runExclusive("ledger", deps.writeLedgerCheckpoint',
        "if (!deps.lifetimeSignal?.aborted) deps.applyHubRoomSettings(settings);",
        "if (deps.revocationReady())",
        "}, 30_000);",
        "timer.unref();",
    )
    specs = [
        ("active-ready", ("active", False, False, True, ()), "skip consent maintenance lane"),
        ("watch-no-consent", ("watch", False, False, True, ()), "run consent in watch mode"),
        ("seat-stale-no-consent", ("active", True, False, True, ()), "run consent while seat unavailable"),
        ("not-ready-no-revocations", ("active", False, False, False, ()), "run revocations before ready"),
        ("consent-running-skipped", ("active", False, False, True, ("consent",)), "reenter running maintenance lane"),
        ("ledger-running-skipped", ("active", False, False, True, ("ledger",)), "reenter running maintenance lane"),
        ("revocations-running-skipped", ("active", False, False, True, ("revocations",)), "reenter running maintenance lane"),
        ("lifetime-abort-defers-settings", ("active", False, True, True, ()), "apply settings after lifetime abort"),
        ("watch-still-ledger", ("watch", True, False, False, ()), "skip ledger maintenance lane"),
        ("active-empty-running", ("active", False, False, True, ("room-settings",)), "reenter running maintenance lane"),
        ("all-lanes-running", ("active", False, False, True, ("consent", "ledger", "room-settings", "revocations")), "reenter running maintenance lane"),
        ("watch-ready", ("watch", False, False, True, ()), "run consent in watch mode"),
    ]
    yield from cases(MAINTENANCE, "member-maintenance-timer-lanes", fragments, maintenance_tick_step, (
        row(name, initial, ("tick",), maintenance_tick_step, fault) for name, initial, fault in specs
    ), gap=900)


def shutdown_timeout_step(state, action, fault):
    configured = state
    if configured is None and fault == "missing shutdown timeout becomes zero":
        return 0
    valid = isinstance(configured, int) and not isinstance(configured, bool) and configured > 0
    if fault == "accept fractional shutdown timeout" and isinstance(configured, float) and configured > 0:
        valid = True
    if fault == "accept nonpositive shutdown timeout" and isinstance(configured, int):
        valid = True
    if not valid:
        return 5000
    if fault == "increment shutdown timeout":
        return configured + 1
    if fault == "do not clamp shutdown timeout":
        return configured
    return min(configured, 2_147_483_647)


def shutdown_timeout_cases():
    fragments = (
        "const configuredTimeout = deps.shutdownTimeoutMs;",
        "typeof configuredTimeout === \"number\" && Number.isFinite(configuredTimeout) && configuredTimeout > 0 &&",
        "Number.isInteger(configuredTimeout)",
        "? Math.min(configuredTimeout, 2_147_483_647)",
        ": MEMBER_SHUTDOWN_TIMEOUT_MS;",
    )
    specs = [
        ("undefined", None, "missing shutdown timeout becomes zero"),
        ("default-invalid-zero", 0, "accept nonpositive shutdown timeout"),
        ("negative", -1, "accept nonpositive shutdown timeout"),
        ("fraction", 100.5, "accept fractional shutdown timeout"),
        ("one", 1, "increment shutdown timeout"),
        ("ordinary", 5000, "increment shutdown timeout"),
        ("max", 2_147_483_647, "increment shutdown timeout"),
        ("above-max", 2_147_483_648, "do not clamp shutdown timeout"),
    ]
    yield from cases(PROCESS, "member-shutdown-timeout-bound", fragments, shutdown_timeout_step, (
        row(name, value, ("select",), shutdown_timeout_step, fault) for name, value, fault in specs
    ), gap=520)


def shutdown_step(state, action, fault):
    calls, events = state
    if calls > 0 and fault != "repeat shutdown cleanup":
        return calls, events
    calls += 1
    ordered = [
        "mark-stopping", "emit-idle", "clear-expiry", "clear-history", "clear-peer",
        "stop-stream-restarts", "stop-triggers", "stop-poller", "close-console",
        "cleanup-all-settled", "uninstall-parent", "disconnect-ipc",
    ]
    if fault == "uninstall before bounded cleanup":
        ordered.remove("uninstall-parent")
        ordered.insert(9, "uninstall-parent")
    if fault == "stop at first cleanup failure":
        ordered = ordered[:5]
    if fault == "skip stopping fence":
        ordered.remove("mark-stopping")
    return calls, (*events, *ordered)


def shutdown_cases():
    fragments = (
        "let completion: Promise<void> | undefined;",
        "if (deps.lease.stopping()) return;",
        "deps.lease.markStopping();",
        'deps.emitWorkState("idle", "idle")',
        "clearInterval(deps.expiryTimer);",
        "deps.streamRestarts?.stop();",
        "deps.triggerEngine.stop();",
        "deps.lease.poller()?.stop();",
        "deps.consoleServer.close();",
        "Promise.allSettled([",
        "deps.uninstallParentShutdown?.();",
        "if (process.connected) process.disconnect?.();",
        "if (!completion) {",
        "return completion;",
    )
    specs = [
        ("single", (0, ()), ("stop",), "stop at first cleanup failure"),
        ("twice-idempotent", (0, ()), ("stop", "stop"), "repeat shutdown cleanup"),
        ("thrice-idempotent", (0, ()), ("stop", "stop", "stop"), "repeat shutdown cleanup"),
        ("failure-continues", (0, ()), ("stop",), "stop at first cleanup failure"),
        ("uninstall-after-cleanup", (0, ()), ("stop",), "uninstall before bounded cleanup"),
        ("fence-first", (0, ()), ("stop",), "skip stopping fence"),
        ("repeat-after-failure", (0, ()), ("stop", "stop"), "repeat shutdown cleanup"),
        ("single-order", (0, ()), ("stop",), "uninstall before bounded cleanup"),
        ("twice-order", (0, ()), ("stop", "stop"), "repeat shutdown cleanup"),
    ]
    yield from cases(PROCESS, "member-shutdown-order-idempotence", fragments, shutdown_step, (
        row(name, initial, actions, shutdown_step, fault) for name, initial, actions, fault in specs
    ), gap=1100)


def managed_lease_step(state, action, fault):
    mode, connected, cloud_owned, state_event, confirmed = state
    events = []
    if state_event == "online":
        if connected and mode == "active":
            if fault != "skip online reconciliation":
                events.extend(("reconcile", "trigger-refresh"))
        elif fault == "refresh triggers in watch mode":
            events.extend(("reconcile", "trigger-refresh"))
    else:
        if fault != "keep triggers running while lease offline":
            events.extend(("trigger-stop", "emit-idle"))
    if state_event == "removed":
        events.append("stop")
        if confirmed and cloud_owned:
            events.append("clear-revoked-pairing")
        elif confirmed and fault == "clear local pairing too":
            events.append("clear-revoked-pairing")
        elif not confirmed and fault == "clear unconfirmed revoked pairing":
            events.append("clear-revoked-pairing")
        if fault != "skip exit after seat removal":
            events.append("exit")
    return tuple(events)


def managed_lease_cases():
    fragments = (
        'if (!deps.managedSeatId || !deps.seatHubOrigin || !deps.currentHubToken) return undefined;',
        'console.info("[member] authorization lease: stale_lease");',
        "if (rotation === \"not_applicable\") throw new Error(\"pairing_token_rotation_not_durable\");",
        'if (state === "online") {',
        'if (deps.connected() && deps.accessMode === "active") {',
        "void deps.reconcileConsentLifecycle();",
        "deps.triggerEngine.refresh();",
        "deps.triggerEngine.stop();",
        'deps.emitWorkState("idle", "idle");',
        "await deps.stop();",
        "if (confirmed && deps.cloudSeatId && !deps.localSeatId) {",
        "await clearRevokedPairing({",
        "process.exit(0);",
    )
    specs = [
        ("online-active-connected", ("active", True, True, "online", False), "skip online reconciliation"),
        ("online-watch-connected", ("watch", True, True, "online", False), "refresh triggers in watch mode"),
        ("online-active-disconnected", ("active", False, True, "online", False), "refresh triggers in watch mode"),
        ("stale-stops-work", ("active", True, True, "stale_lease", False), "keep triggers running while lease offline"),
        ("paused-stops-work", ("watch", True, True, "paused", False), "keep triggers running while lease offline"),
        ("removed-cloud-confirmed", ("active", True, True, "removed", True), "skip exit after seat removal"),
        ("removed-local-not-cleared", ("active", True, False, "removed", True), "clear local pairing too"),
        ("removed-unconfirmed-not-cleared", ("active", True, True, "removed", False), "clear unconfirmed revoked pairing"),
    ]
    yield from cases(PROCESS, "member-managed-seat-lease-events", fragments, managed_lease_step, (
        row(name, initial, ("event",), managed_lease_step, fault) for name, initial, fault in specs
    ), gap=980)


def consent_runtime_step(state, action, fault):
    approvals, was_pending, queue_active, outcome, op_aborted = state
    if op_aborted and fault != "approve despite aborted operation":
        return "operation-abort", approvals
    cap = 8 if fault != "approval cap off by one" else 7
    if fault == "disable approval concurrency cap":
        cap = 10**9
    if approvals >= cap:
        return "approval_busy", approvals
    if fault == "drop approval from in-flight set":
        next_approvals = approvals
    else:
        next_approvals = approvals + 1
    if fault == "do not track originally pending item":
        was_pending = False
    if not was_pending:
        return outcome, next_approvals
    blocked_result = outcome in ("uncertain", "failed", "auth_required")
    if fault in ("map uncertain execution to review", "map blocked execution to review") and outcome in ("uncertain", "failed", "auth_required"):
        blocked_result = False
    if outcome != "not_pending" and blocked_result:
        return "blocked:approval_execution_blocked", next_approvals
    if outcome != "not_pending":
        if queue_active:
            return "working:approval_execution_started", next_approvals
        return "needs_review:approval_execution_finished", next_approvals
    if queue_active:
        return "blocked:owner_confirmation_needed", next_approvals
    return "blocked:approval_execution_blocked", next_approvals


def consent_runtime_cases():
    fragments = (
        "const MAX_CONCURRENT_APPROVALS = 8;",
        "const signal = deps.lease.operationSignal();",
        "signal.throwIfAborted();",
        "if (deps.lease.approvals.size >= MAX_CONCURRENT_APPROVALS) {",
        'return { ok: false, reason: "approval_busy" };',
        'const wasPending = deps.queue.get(id)?.status === "pending";',
        'if (wasPending) emitWorkState("working", "approval_execution_started");',
        'item?.status === "uncertain" || item?.result_status === "failed" || item?.result_summary === "auth_required"',
        "deps.lease.approvals.add(approval);",
        "deps.lease.approvals.delete(approval)",
        'emitWorkState("blocked", "approval_execution_blocked");',
        'emitWorkState(result.ok ? "needs_review" : "blocked"',
    )
    specs = [
        ("cap-full", (8, True, False, "executed", False), "disable approval concurrency cap"),
        ("cap-seven", (7, True, False, "executed", False), "approval cap off by one"),
        ("cap-nine", (9, True, False, "executed", False), "disable approval concurrency cap"),
        ("executed-clean", (0, True, False, "executed", False), "drop approval from in-flight set"),
        ("uncertain-blocked", (0, True, False, "uncertain", False), "map uncertain execution to review"),
        ("failed-blocked", (0, True, False, "failed", False), "map blocked execution to review"),
        ("auth-required-blocked", (0, True, False, "auth_required", False), "map blocked execution to review"),
        ("queue-still-working", (0, True, True, "executed", False), "drop approval from in-flight set"),
        ("not-pending-no-initial-event", (0, False, False, "not_pending", False), "drop approval from in-flight set"),
        ("was-pending-not-found", (0, True, False, "not_pending", False), "do not track originally pending item"),
        ("aborted-before-cap", (8, True, False, "executed", True), "approve despite aborted operation"),
        ("aborted-open", (0, True, False, "executed", True), "approve despite aborted operation"),
        ("cap-zero", (0, True, False, "executed", False), "drop approval from in-flight set"),
        ("uncertain-queue-active", (0, True, True, "uncertain", False), "map uncertain execution to review"),
        ("failed-queue-active", (0, True, True, "failed", False), "map blocked execution to review"),
    ]
    yield from cases(CONSENT_RUNTIME, "member-consent-runtime-approval-workstate", fragments, consent_runtime_step, (
        row(name, initial, ("approve",), consent_runtime_step, fault) for name, initial, fault in specs
    ), gap=3500)


def receipt_normalize_step(state, action, fault):
    status, external_len, summary_len, empty_summary, control = state
    malformed = False
    if status not in ("executed", "failed", "uncertain") and fault != "accept malformed receipt status":
        malformed = True
    if external_len > 200 and fault != "accept oversized receipt id":
        malformed = True
    if summary_len > 500 and fault != "accept oversized receipt summary":
        malformed = True
    if empty_summary and fault != "accept empty receipt summary":
        malformed = True
    if control and fault != "accept control receipt text":
        malformed = True
    if fault == "mark valid receipt malformed":
        malformed = True
    if malformed:
        return "uncertain", "connector_receipt_malformed"
    return status, "preserved"


def receipt_normalize_cases():
    fragments = (
        'const malformed = { status: "uncertain" as const, summary: "connector_receipt_malformed" };',
        'if (status !== "executed" && status !== "failed" && status !== "uncertain") return malformed;',
        "if (record.external_id !== undefined && !validReceiptText(record.external_id, 200)) return malformed;",
        "if (record.summary !== undefined && (!isBoundedText(record.summary, 500) || record.summary.length === 0)) return malformed;",
        "return {",
        "status,",
    )
    specs = [
        ("executed", ("executed", 10, 20, False, False), "mark valid receipt malformed"),
        ("failed", ("failed", 10, 20, False, False), "mark valid receipt malformed"),
        ("uncertain", ("uncertain", 10, 20, False, False), "mark valid receipt malformed"),
        ("bad-status", ("done", 10, 20, False, False), "accept malformed receipt status"),
        ("external-200", ("executed", 200, 20, False, False), "mark valid receipt malformed"),
        ("external-201", ("executed", 201, 20, False, False), "accept oversized receipt id"),
        ("summary-500", ("executed", 10, 500, False, False), "mark valid receipt malformed"),
        ("summary-501", ("executed", 10, 501, False, False), "accept oversized receipt summary"),
        ("empty-summary", ("executed", 10, 0, True, False), "accept empty receipt summary"),
        ("control-text", ("executed", 10, 20, False, True), "accept control receipt text"),
    ]
    yield from cases(CONSENT_ACTIONS, "member-consent-receipt-normalization", fragments, receipt_normalize_step, (
        row(name, initial, ("normalize",), receipt_normalize_step, fault) for name, initial, fault in specs
    ), gap=680)


def receipt_backoff_step(state, action, fault):
    count = state
    if fault == "do not floor resend count":
        exponent = max(0, min(20, count - 1))
    else:
        exponent = max(0, min(20, int(count) - 1))
    delay = 30000 * (2 ** exponent)
    if fault == "add one millisecond to receipt backoff":
        delay += 1
    if fault == "do not cap receipt backoff":
        return delay
    return min(delay, 600000)


def receipt_backoff_cases():
    fragments = (
        "const RECEIPT_RESEND_BASE_BACKOFF_MS = 30_000;",
        "const RECEIPT_RESEND_MAX_BACKOFF_MS = 10 * 60_000;",
        "const exponent = Math.max(0, Math.min(20, Math.floor(resendCount) - 1));",
        "return Math.min(RECEIPT_RESEND_BASE_BACKOFF_MS * 2 ** exponent, RECEIPT_RESEND_MAX_BACKOFF_MS);",
    )
    specs = [
        ("negative", -1, "add one millisecond to receipt backoff"),
        ("zero", 0, "add one millisecond to receipt backoff"),
        ("one", 1, "add one millisecond to receipt backoff"),
        ("two", 2, "add one millisecond to receipt backoff"),
        ("three", 3, "add one millisecond to receipt backoff"),
        ("ten", 10, "do not cap receipt backoff"),
        ("twenty-one", 21, "do not cap receipt backoff"),
        ("hundred", 100, "do not cap receipt backoff"),
    ]
    yield from cases(CONSENT_ACTIONS, "member-consent-receipt-backoff", fragments, receipt_backoff_step, (
        row(name, count, ("delay",), receipt_backoff_step, fault) for name, count, fault in specs
    ), gap=520)


def resend_step(state, action, fault):
    status, has_outbox, resend_count, send_fails, local = state
    eligible = status in ("awaiting_receipt", "uncertain") and has_outbox
    if fault == "resend without persisted outbox":
        eligible = status in ("awaiting_receipt", "uncertain")
    if fault == "resend nonreceipt state":
        eligible = has_outbox
    if not eligible:
        return "no_outbox", resend_count, status, has_outbox
    cap = 10
    if fault == "receipt resend cap one too low":
        cap = 9
    if fault == "receipt resend cap one too high":
        cap = 11
    if resend_count >= cap:
        return "resend_cap", resend_count, status, has_outbox
    if local:
        terminal = "uncertain" if status == "uncertain" else "completed"
        return "ok:local_only", resend_count, terminal, fault == "keep outbox after receipt delivery"
    if send_fails:
        next_count = resend_count if fault == "do not increment receipt resend count" else resend_count + 1
        return "send_failed", next_count, status, True
    terminal = "uncertain" if status == "uncertain" else "completed"
    clear = fault != "keep outbox after receipt delivery"
    return "ok", resend_count, terminal, has_outbox and not clear


def resend_cases():
    fragments = (
        'item.status !== "awaiting_receipt" && item.status !== "uncertain"',
        'return { ok: false, reason: "no_outbox" };',
        'if ((item.resend_count ?? 0) >= MAX_RECEIPT_RESENDS) {',
        'return { ok: false, reason: "resend_cap" };',
        'if (item.conversation_id === "") {',
        "await markDelivered();",
        "resend_count: (item.resend_count ?? 0) + 1",
        'return { ok: false, reason: "send_failed" };',
    )
    specs = [
        ("awaiting-delivered", ("awaiting_receipt", True, 0, False, False), "keep outbox after receipt delivery"),
        ("uncertain-delivered", ("uncertain", True, 0, False, False), "keep outbox after receipt delivery"),
        ("local-only", ("awaiting_receipt", True, 0, False, True), "keep outbox after receipt delivery"),
        ("send-failure-increments", ("awaiting_receipt", True, 2, True, False), "do not increment receipt resend count"),
        ("cap-ten", ("awaiting_receipt", True, 10, False, False), "receipt resend cap one too high"),
        ("cap-nine", ("awaiting_receipt", True, 9, False, False), "receipt resend cap one too low"),
        ("missing-outbox", ("awaiting_receipt", False, 0, False, False), "resend without persisted outbox"),
        ("pending-not-eligible", ("pending", True, 0, False, False), "resend nonreceipt state"),
        ("uncertain-local", ("uncertain", True, 4, False, True), "keep outbox after receipt delivery"),
        ("uncertain-send-failure", ("uncertain", True, 4, True, False), "do not increment receipt resend count"),
    ]
    yield from cases(CONSENT_ACTIONS, "member-consent-receipt-resend", fragments, resend_step, (
        row(name, initial, ("resend",), resend_step, fault) for name, initial, fault in specs
    ), gap=1800)


def action_execution_step(state, action, fault):
    params_match, account_match, connector, send_fails, receipt_status, local = state
    if not params_match or not account_match:
        if fault == "execute despite tampered params":
            pass
        else:
            return "denied", "action_tampered", "no-execute"
    if not connector and fault != "execute without connector":
        return "approved", "no_connector", "no-execute"
    if receipt_status == "exception":
        receipt_status = "uncertain" if fault != "treat connector exception as failed" else "failed"
    if send_fails and not local:
        if fault == "reexecute after receipt send failure":
            return "awaiting_receipt", "send_failed", "reexecuted"
        return "awaiting_receipt", "send_failed", "executed-once"
    terminal = "uncertain" if receipt_status == "uncertain" else "completed"
    reason = "auth_required" if receipt_status == "auth_required" else receipt_status
    if fault == "flip completed action terminal" and receipt_status in ("executed", "failed", "auth_required"):
        terminal = "uncertain"
    if fault == "flip uncertain action terminal" and receipt_status == "uncertain":
        terminal = "completed"
    executions = "executed-once"
    if fault == "reexecute local receipt" and local:
        executions = "reexecuted"
    return terminal, reason, executions


def action_execution_cases():
    fragments = (
        "async function runApprovedAction(item: PendingConsent, deps: ConsentActionDeps): Promise<ActionResult> {",
        'return { ok: false, reason: "params_tampered" };',
        "if (item.params_hash !== hashPayload(params)) return tampered();",
        "if (boundAccount !== item.account_id) return tampered();",
        'receipt = { status: "uncertain" };',
        "receipt = normalizeConnectorReceipt(receipt);",
        'const terminal = receipt.status === "uncertain" ? "uncertain" : "completed";',
        'return { ok: false, reason: "send_failed" };',
    )
    specs = [
        ("executed", (True, True, True, False, "executed", False), "flip completed action terminal"),
        ("failed", (True, True, True, False, "failed", False), "flip completed action terminal"),
        ("uncertain", (True, True, True, False, "uncertain", False), "flip uncertain action terminal"),
        ("exception-uncertain", (True, True, True, False, "exception", False), "treat connector exception as failed"),
        ("auth-required-completed", (True, True, True, False, "auth_required", False), "flip completed action terminal"),
        ("params-tampered", (False, True, True, False, "executed", False), "execute despite tampered params"),
        ("account-tampered", (True, False, True, False, "executed", False), "execute despite tampered params"),
        ("missing-connector", (True, True, False, False, "executed", False), "execute without connector"),
        ("send-failure-no-reexecute", (True, True, True, True, "executed", False), "reexecute after receipt send failure"),
        ("local-terminal-without-send", (True, True, True, False, "executed", True), "reexecute local receipt"),
    ]
    yield from cases(CONSENT_ACTIONS, "member-consent-action-execution", fragments, action_execution_step, (
        row(name, initial, ("approve",), action_execution_step, fault) for name, initial, fault in specs
    ), gap=2500)


def startup_step(state, action, fault):
    allowed_empty, allow_group_members, wallet, failure_stage = state
    events = []
    if not wallet and fault == "check wallet before sender whitelist":
        return (*events, "throw-missing-wallet")
    if allowed_empty and not allow_group_members and fault != "start with empty sender whitelist":
        return (*events, "throw-empty-whitelist")
    events.append("senders-accepted")
    if not wallet and fault != "start without wallet key":
        return (*events, "throw-missing-wallet")
    events.extend(("wallet-accepted", "agent-created", "shutdown-registered"))
    failure_order = ("state-load", "connect-room", "agent-start", "console-listen")
    if failure_stage in failure_order:
        events.append(f"throw-{failure_stage}")
        if fault != "skip terminal cleanup after startup failure":
            events.append("terminal-shutdown")
        if fault != "leave signal listeners installed":
            events.append("remove-signal-listeners")
        return tuple(events)
    events.append("started")
    if fault != "skip seat poller startup":
        events.append("poller-started")
    return tuple(events)


def startup_cases():
    fragments = (
        'if (config.allowedSenders.length === 0 && process.env.XMTP_ALLOW_GROUP_MEMBERS !== "1") {',
        'throw new Error("XMTP_ALLOWED_SENDERS is empty; refusing to start");',
        'throw new Error("XMTP_WALLET_KEY is required");',
        "setShutdown(createMemberShutdown({ lease, agent, inbound: () => undefined }));",
        'process.off("SIGINT", beginTerminalShutdown);',
        'process.off("SIGTERM", beginTerminalShutdown);',
        'process.on("SIGINT", beginTerminalShutdown);',
        "lease.setPoller(startManagedSeatLease({",
    )
    specs = [
        ("empty-whitelist", (True, False, True, None), "start with empty sender whitelist"),
        ("empty-whitelist-override", (True, True, True, None), "skip seat poller startup"),
        ("missing-wallet", (False, False, False, None), "start without wallet key"),
        ("normal", (False, False, True, None), "skip seat poller startup"),
        ("state-load-failure", (False, False, True, "state-load"), "skip terminal cleanup after startup failure"),
        ("connect-failure", (False, False, True, "connect-room"), "skip terminal cleanup after startup failure"),
        ("agent-start-failure", (False, False, True, "agent-start"), "leave signal listeners installed"),
        ("listen-failure", (False, False, True, "console-listen"), "leave signal listeners installed"),
        ("wallet-precedence", (True, False, False, None), "check wallet before sender whitelist"),
        ("override-missing-wallet", (True, True, False, None), "start without wallet key"),
    ]
    yield from cases(START_MEMBER, "member-startup-validation-cleanup", fragments, startup_step, (
        row(name, initial, ("start",), startup_step, fault) for name, initial, fault in specs
    ), gap=23000)


def config_cases():
    yield from owner_port_cases()
    yield from room_id_cases()
    yield from group_id_cases()
    yield from hub_origin_cases()
    yield from model_url_cases()


def loop_cases():
    yield from loop_parse_cases()
    yield from loop_ingest_cases()


def maintenance_cases():
    yield from checkpoint_cases()
    yield from maintenance_timer_cases()


def process_cases():
    yield from shutdown_timeout_cases()
    yield from shutdown_cases()
    yield from managed_lease_cases()


def consent_action_cases():
    yield from receipt_normalize_cases()
    yield from receipt_backoff_cases()
    yield from resend_cases()
    yield from action_execution_cases()


TRANSITIONS = tuple((
    *config_cases(),
    *capability_cases(),
    *loop_cases(),
    *hub_lease_cases(),
    *lease_fetch_cases(),
    *maintenance_cases(),
    *process_cases(),
    *consent_runtime_cases(),
    *consent_action_cases(),
    *startup_cases(),
))

SOURCE_ANCHORS = defaultdict(list)
for transition in TRANSITIONS:
    SOURCE_ANCHORS[transition.path].append(transition.source)


def run_checks(*, mutate=False):
    return [transition.run(MODEL, mutate=mutate) for transition in TRANSITIONS]
