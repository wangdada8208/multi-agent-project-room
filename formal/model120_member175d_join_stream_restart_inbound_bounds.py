"""Wave 183A bounded member join, pairing and room-runtime contracts.

The clock, mailbox, SDK and filesystem are finite inputs. Only observable
decisions and their ordering are modeled; no credentials or traffic are used.
"""

from collections import defaultdict
from itertools import product
import re
import unicodedata
from urllib.parse import urlsplit

from model67util import SourceCase, TransitionCase

MODEL = "wave183a-member175d-join-stream-restart-inbound"
CLI = "workers/xmtp-member/src/cli.ts"
JOIN = "workers/xmtp-member/src/cliJoin.ts"
INBOUND = "workers/xmtp-member/src/onInboundText.ts"
PAIRING = "workers/xmtp-member/src/pairingCredentials.ts"
CONNECTION = "workers/xmtp-member/src/runtime/roomConnection.ts"
EVENTS = "workers/xmtp-member/src/runtime/roomEvents.ts"
RESTART = "workers/xmtp-member/src/runtime/streamRestart.ts"


def cases(path, family, fragments, step, rows, *, gap=480):
    for name, initial, actions, expected, fault in rows:
        def transition(state, action, mutate, fault=fault):
            return step(state, action, fault if mutate else None)

        source = SourceCase(
            f"{family}-{name}", f"{family} {name} yields {expected!r}", fault, fragments, gap,
        )
        yield TransitionCase(path, source, initial, actions, transition, expected)


def cli_join(state, action, fault):
    keys, duplicate, missing, positionals = state
    if set(keys) - {"hub", "name", "state-dir", "wait", "poll"} and fault != "ignore join allowlist":
        return "unknown_flag"
    if duplicate and fault != "allow duplicate":
        return "duplicate_flag"
    if missing and fault != "allow valueless flag":
        return "missing_flag_value"
    return "unexpected_positional" if positionals > 1 and fault != "allow multiple invites" else "dispatch"


def cli_cases():
    yield from cases(CLI, "cli-join-dispatch-contract", (
        'join: new Set(["hub", "name", "state-dir", "wait", "poll"]),',
        'throw new Error("unknown_flag");', 'throw new Error("duplicate_flag");',
        'throw new Error("missing_flag_value");', "join: 1,",
        'throw new Error("unexpected_positional");',
        "assertKnownFlags(command, subCommand, flags, valuelessFlags, duplicateFlags);",
        "assertPositionalContract(command, subCommand, positional);", "return await runCliCommand({",
    ), cli_join, (
        ("unrecognized-option", (("extra",), False, False, 1), ("parse",), "unknown_flag", "ignore join allowlist"),
        ("extra-positional", ((), False, False, 2), ("parse",), "unexpected_positional", "allow multiple invites"),
        *((f"{key}-duplicate", ((key,), True, False, 1), ("parse",), "duplicate_flag", "allow duplicate")
          for key in ("hub", "name", "state-dir", "wait", "poll")),
        *((f"{key}-valueless", ((key,), False, True, 1), ("parse",), "missing_flag_value", "allow valueless flag")
          for key in ("hub", "name", "state-dir", "wait", "poll")),
    ), gap=1550)


def join_origin(value, action, fault):
    if fault == "trim before exact validation":
        value = value.strip()
    if len(value) > 2048 and fault != "skip length bound":
        return False
    if any(ch.isspace() or unicodedata.category(ch) in {"Cc", "Cf", "Cs", "Zl", "Zp"} for ch in value):
        if fault != "skip control screening":
            return False
        value = re.sub(r"[\t\n\r]", "", value)
    try:
        url = urlsplit(value)
        port = url.port
        if not url.hostname or any(ch.isspace() or unicodedata.category(ch) == "Cf" for ch in url.hostname):
            return False
        if port is not None and not 0 <= port <= 65535:
            return False
        if url.scheme not in {"http", "https"} and fault != "allow another protocol":
            return False
        if (url.username or url.password) and fault != "allow userinfo":
            return False
        if url.path not in {"", "/"} and fault != "allow path":
            return False
        if url.query and fault != "allow query":
            return False
        if url.fragment and fault != "allow fragment":
            return False
        return True
    except ValueError:
        return False


def origin_cases():
    fragments = (
        "function strictHubOrigin(raw: string): string {", "raw.length > 2048", "raw !== raw.trim()",
        "let url: URL;", "url = new URL(raw);",
        '(url.protocol !== "https:" && url.protocol !== "http:")',
        'url.username || url.password || url.pathname !== "/" || url.search || url.hash',
        "return url.origin;",
    )
    inputs = (
        ("leading-space", " https://example.com", "trim before exact validation"),
        ("trailing-space", "https://example.com ", "trim before exact validation"),
        ("trailing-linefeed", "https://example.com\n", "trim before exact validation"),
        ("internal-tab", "https://exam\tple.com", "skip control screening"),
        ("overlong", "https://" + "a" * 2041, "skip length bound"),
        ("ftp", "ftp://example.com", "allow another protocol"),
        ("username", "https://user@example.com", "allow userinfo"),
        ("password", "https://:test@example.com", "allow userinfo"),
        ("path", "https://example.com/join", "allow path"),
        ("query", "https://example.com/?key=value", "allow query"),
        ("fragment", "https://example.com/#state", "allow fragment"),
    )
    yield from cases(JOIN, "join-hub-origin", fragments, join_origin, (
        (name, value, ("validate",), False, fault) for name, value, fault in inputs
    ))


def registration(state, action, fault):
    http, status, fields, old_group = state
    if http != 200 and fault != "trust non-200 registration":
        return "http-failed"
    if status == "pending" and fault != "treat pending as approved":
        return "pending"
    if status not in {"consumed", "approved"} and fault not in {"treat pending as approved", "accept unfinished registration"}:
        return "not-completed"
    token, seat, room, group = (value if isinstance(value, str) else "" for value in fields)
    if (not token or not seat) and fault != "accept incomplete registration":
        return "incomplete"
    unsafe_env = any(any(ch in "\r\n\0" for ch in value) for value in (token, seat, room, group))
    if unsafe_env and fault != "defer env validation to writer":
        return "invalid"
    if any(len(value) > 2048 or re.search(r"[^\x21-\x7e]", value) for value in (token, seat, room, group)):
        if fault not in {"skip printable field bound", "defer env validation to writer"}:
            return "invalid"
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", seat) and fault not in {"skip seat shape", "accept incomplete registration"}:
        return "invalid"
    if (not 0 < len(room) <= 128 or room in {".", ".."} or any(ch.isspace() for ch in room)) and fault != "skip room shape":
        return "invalid"
    if group and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/+=_-]{0,127}", group) and fault != "skip group shape":
        return "invalid"
    if unsafe_env:
        return "unsafe_env_value"
    return "written", token, token, seat, room, group or (old_group if fault == "keep old group" else "")


def registration_cases():
    valid = ("token", "seat_1", "room-1", "group/1")
    fragments = (
        "if (!agentToken || !seatId)", "const groupId = typeof body.xmtp_group_id",
        ".every(envTextSafe)", "const registrationFieldBounded =",
        ".every(registrationFieldBounded)", "if (!JOIN_SEAT_ID_RE.test(seatId) || !validJoinRoomId(roomId)",
        'vars.set("HUB_TOKEN", agentToken);', 'vars.set("MAPR_SEAT_ID", seatId);',
        'vars.set("MAPR_AGENT_TOKEN", agentToken);', 'vars.delete("XMTP_GROUP_ID");', "await writeEnvVars(envFile, vars);",
    )
    fields = (
        (0, "empty-token", "", "incomplete", "accept incomplete registration"),
        (0, "typed-token", 5, "incomplete", "accept incomplete registration"),
        (0, "overlong-token", "a" * 2049, "invalid", "skip printable field bound"),
        (0, "token-space", "one two", "invalid", "skip printable field bound"),
        (0, "token-linefeed", "a\nb", "invalid", "defer env validation to writer"),
        (0, "token-carriage-return", "a\rb", "invalid", "defer env validation to writer"),
        (0, "token-nul", "a\0b", "invalid", "defer env validation to writer"),
        (0, "token-nonascii", "咖啡", "invalid", "skip printable field bound"),
        (1, "empty-seat", "", "incomplete", "accept incomplete registration"),
        (1, "typed-seat", 5, "incomplete", "accept incomplete registration"),
        (1, "seat-leading-underscore", "_seat", "invalid", "skip seat shape"),
        (1, "seat-dot", "seat.name", "invalid", "skip seat shape"),
        (1, "seat-slash", "seat/name", "invalid", "skip seat shape"),
        (1, "seat-length-65", "s" * 65, "invalid", "skip seat shape"),
        (2, "empty-room", "", "invalid", "skip room shape"),
        (2, "typed-room", 5, "invalid", "skip room shape"),
        (2, "dot-room", ".", "invalid", "skip room shape"),
        (2, "dot-dot-room", "..", "invalid", "skip room shape"),
        (2, "room-length-129", "r" * 129, "invalid", "skip room shape"),
        (2, "room-unicode", "房间", "invalid", "skip printable field bound"),
        (3, "group-leading-hyphen", "-group", "invalid", "skip group shape"),
        (3, "group-exclamation", "group!", "invalid", "skip group shape"),
        (3, "group-length-129", "g" * 129, "invalid", "skip group shape"),
    )
    yield from cases(JOIN, "join-registration-field-before-persist", fragments, registration, (
        (f"{status}-{label}", (200, status, (*valid[:index], value, *valid[index + 1:]), ""), ("register",), expected, fault)
        for status, (index, label, value, expected, fault) in product(("consumed", "approved"), fields)
    ))
    yield from cases(JOIN, "join-registration-clears-unset-group", fragments, registration, (
        (f"{status}-{label}", (200, status, (*valid[:3], value), "prior-group"), ("register",),
         ("written", "token", "token", "seat_1", "room-1", ""), "keep old group")
        for status, (label, value) in product(("consumed", "approved"), (("empty", ""), ("not-string", None)))
    ))
    yield from cases(JOIN, "join-registration-response-order", (
        "if (res.status !== 200)", 'const status = typeof body.status === "string" ? body.status : "";',
        'if (status === "pending")', 'if (status !== "consumed" && status !== "approved")',
        'reason: "registration_not_completed"', "const agentToken =",
    ), registration, (
        ("pending", (200, "pending", valid, ""), ("register",), "pending", "treat pending as approved"),
        ("unknown-status", (200, "other", valid, ""), ("register",), "not-completed", "accept unfinished registration"),
        ("missing-status", (200, "", valid, ""), ("register",), "not-completed", "accept unfinished registration"),
        ("bad-http", (409, "approved", valid, ""), ("register",), "http-failed", "trust non-200 registration"),
    ))


def join_keys(state, action, fault):
    wallet, database = state
    generated = []
    for kind, value in (("XMTP_WALLET_KEY", wallet), ("XMTP_DB_ENCRYPTION_KEY", database)):
        valid = re.fullmatch("0x[0-9a-fA-F]{64}", value)
        if kind == fault and value:
            valid = True
        if not valid:
            generated.append(kind)
    return tuple(generated)


def key_cases():
    valid = "0x" + "a" * 64
    for index, kind in enumerate(("XMTP_WALLET_KEY", "XMTP_DB_ENCRYPTION_KEY")):
        yield from cases(JOIN, "join-regenerate-invalid-keys", (
            'let walletKey = vars.get("XMTP_WALLET_KEY") ?? "";',
            'if (!/^0x[0-9a-fA-F]{64}$/.test(walletKey))', 'generatedKeys.push("XMTP_WALLET_KEY");',
            'if (!/^0x[0-9a-fA-F]{64}$/.test(vars.get("XMTP_DB_ENCRYPTION_KEY") ?? ""))',
            'generatedKeys.push("XMTP_DB_ENCRYPTION_KEY");',
        ), join_keys, (
            (f"{kind.lower().replace('_', '-')}-{label}", (value, valid) if index == 0 else (valid, value),
             ("prepare-identity",), (kind,), kind)
            for label, value in (("short", "0x1234"), ("nonhex", "0x" + "g" * 64), ("bad-prefix", "0X" + "a" * 64))
        ))


def join_clock(state, action, fault):
    start, high, budget, fallback, polls, ended = state
    if ended:
        return state
    if action == "settled":
        return start, high, budget, fallback, polls, True
    raw = fallback if action in {"throw", "nonfinite"} else int(action)
    if action in {"throw", "nonfinite"} and fault == "skip fallback":
        raw = high
    high = raw if high is None or fault == "allow clock rollback" else max(raw, high)
    if start is None:
        return high, high, budget, fallback, polls, False
    if high - start < budget or (high - start == budget and fault == "poll at deadline"):
        return start, high, budget, fallback, polls + 1, False
    return start, high, budget, fallback, polls, True


def clock_cases():
    yield from cases(JOIN, "join-poll-monotonic-deadline", (
        "const monotonicNow = (() =>", "raw = deps.now ? deps.now() : performance.now();",
        "raw = performance.now();", "if (!Number.isFinite(raw)) raw = performance.now();",
        "if (highWater === undefined || raw > highWater) highWater = raw;",
        "const waitStartedAt = monotonicNow();", "const waitMs = waitSec * 1000;",
        'res.body?.status === "pending" && monotonicNow() - waitStartedAt < waitMs', "await sleep(pollMs);",
        "const proof = await signedProof(", 'method: "GET",',
    ), join_clock, (
        ("rollback-after-progress", (None, None, 100, 0, 0, False), ("1000", "1099", "900"),
         (1000, 1099, 100, 0, 2, False), "allow clock rollback"),
        ("rollback-before-start", (None, None, 100, 0, 0, False), ("1000", "900"),
         (1000, 1000, 100, 0, 1, False), "allow clock rollback"),
        ("exact-expiry", (None, None, 1000, 0, 0, False), ("1000", "1999", "2000"),
         (1000, 2000, 1000, 0, 1, True), "poll at deadline"),
        ("zero-wait", (None, None, 0, 0, 0, False), ("1000", "1000"),
         (1000, 1000, 0, 0, 0, True), "poll at deadline"),
        *((label, (None, None, 1000, 2000, 0, False), ("1000", event),
           (1000, 2000, 1000, 2000, 0, True), "skip fallback")
          for label, event in (("throw-fallback-expiry", "throw"), ("nan-fallback-expiry", "nonfinite"))),
    ))


ALIASES = {"MAPR_SEAT_ID", "MAPR_AGENT_TOKEN", "HUB_TOKEN"}
BINDINGS = {"HUB_ROOM_ID", "XMTP_GROUP_ID", "XMTP_ALLOW_GROUP_MEMBERS"}


def clear_revoked(state, action, fault):
    lines, seat, token, owned = state
    final = dict(lines)
    if not seat or not token:
        return lines
    if final.get("MAPR_SEAT_ID") != seat and fault != "ignore final seat":
        return lines
    if token not in (final.get("MAPR_AGENT_TOKEN"), final.get("HUB_TOKEN")) and fault != "ignore final token":
        return lines
    result = []
    for key, value in lines:
        if key in ALIASES and fault != "retain stale aliases":
            continue
        if value and (key in BINDINGS or (key, value) in owned or (
            key in ALIASES and value == (seat if key == "MAPR_SEAT_ID" else token)
        )):
            continue
        result.append((key, value))
    return tuple(result)


def pairing_cases():
    fragments = (
        "export async function clearRevokedPairing(", "release = await acquirePairingEnvLock(envFile);",
        "const stored = await readSecureEnvFile(envFile);", "const values = envValues(lines);",
        'valueOf("MAPR_SEAT_ID") !== seatId', 'valueOf("MAPR_AGENT_TOKEN") !== token && valueOf("HUB_TOKEN") !== token',
        'key === "HUB_ROOM_ID" || key === "XMTP_GROUP_ID" || key === "XMTP_ALLOW_GROUP_MEMBERS"',
        "ownedHash !== digest(value);", 'key !== "MAPR_SEAT_ID" && key !== "MAPR_AGENT_TOKEN" && key !== "HUB_TOKEN"',
        "await replaceEnvFileAtomic(envFile, stored.contents, contents);",
    )
    keep = (("XMTP_WALLET_KEY", "manual"), ("COMMENT", "keep"))
    for token_key, other_key in (("MAPR_AGENT_TOKEN", "HUB_TOKEN"), ("HUB_TOKEN", "MAPR_AGENT_TOKEN")):
        for old_seat, old_token in product(("", "old"), repeat=2):
            lines = (("MAPR_SEAT_ID", old_seat), ("MAPR_SEAT_ID", "seat"), (other_key, old_token),
                     (token_key, "token"), ("XMTP_GROUP_ID", "group"), *keep)
            yield from cases(PAIRING, "revoke-clear-all-aliases", fragments, clear_revoked, (
                (f"{token_key.lower()}-seat-{old_seat or 'empty'}-token-{old_token or 'empty'}",
                 (lines, "seat", "token", ()), ("revoke",), keep, "retain stale aliases"),
            ), gap=1000)
    for token_key in ("MAPR_AGENT_TOKEN", "HUB_TOKEN"):
        for label, seat, token, fault in (
            ("other-seat", "new-seat", "token", "ignore final seat"),
            ("other-token", "seat", "new-token", "ignore final token"),
        ):
            lines = (("MAPR_SEAT_ID", "seat"), (token_key, "token"), *keep)
            yield from cases(PAIRING, "revoke-match-current-pairing", fragments, clear_revoked, (
                (f"{token_key.lower()}-{label}", (lines, seat, token, ()), ("revoke",), lines, fault),
            ), gap=1000)


def inbound(state, action, fault):
    chars = "".join(char * count for char, count in state)
    raw = chars.encode("utf-8")
    limit = 16 * 1024
    if len(raw) <= limit or fault == "skip byte cap" or (fault == "count characters" and len(chars) <= limit):
        text = chars
    else:
        marker = " [truncated]"
        text = raw[:limit - len(marker)].decode("utf-8", errors="ignore") + marker
    checked = chars if fault == "check before truncating" else text
    controls_in_input = any(
        ch not in "\t\n\r\u200c\u200d" and unicodedata.category(ch) in {"Cc", "Cf", "Cs", "Zl", "Zp"}
        for ch in checked
    )
    if controls_in_input and fault != "skip invisible control input check":
        return "unchanged", 0, False
    if fault == "strip meaningful joiner":
        text = text.replace("\u200d", "")
    size = len(text.encode("utf-8"))
    return "ingest-save-and-frame", size, text.endswith(" [truncated]")


def inbound_cases():
    fragments = (
        "export const MAX_INBOUND_TEXT_BYTES = 16 * 1024;",
        "text: boundedUtf8(rawInput.text, MAX_INBOUND_TEXT_BYTES)",
        "if (hasInvisibleUnicodeControlText(input.text, { allowJoiners: true })) return input.state;",
        "const result = ingest(input.state, input.text, {", "await input.saveState(result.state);",
        "inbound: trustFrame(input.text, input.source ?? {",
    )
    rows = []
    for label, char, width in (("ascii", "a", 1), ("two-byte", "é", 2), ("three-byte", "界", 3), ("four-byte", "🌱", 4)):
        count = 16384 // width
        for excess in (1, 2, 33):
            kept_size = ((16384 - len(" [truncated]")) // width) * width + len(" [truncated]")
            fault = "skip byte cap" if width == 1 else "count characters"
            rows.append((f"{label}-overflow-{excess}", ((char, count + excess),),
                         ("handle-inbound",), ("ingest-save-and-frame", kept_size, True), fault))
    rows.extend((
        ("control-retained", (("a", 8), ("\u200b", 1)), ("handle-inbound",),
         ("unchanged", 0, False), "skip invisible control input check"),
        ("control-outside-bound", (("a", 16500), ("\u200b", 1)), ("handle-inbound",),
         ("ingest-save-and-frame", 16384, True), "check before truncating"),
        ("allowed-joiner", (("a", 1), ("\u200d", 1), ("b", 1)), ("handle-inbound",),
         ("ingest-save-and-frame", 5, False), "strip meaningful joiner"),
    ))
    yield from cases(INBOUND, "inbound-prefix-before-ingest", fragments, inbound, rows, gap=1350)


def dispatch(state, action, fault):
    channel, phase, exposed = state
    if phase == "dropped" or phase == "done":
        return state
    stage, condition = action.split(":")
    if stage == "after-auth":
        if condition in {"missing-binding", "changed-binding", "inactive", "seat-lost", "terminal-bound"} and fault != "skip post-auth check":
            return channel, "dropped", exposed
        return channel, "in-inbox", True
    if condition in {"missing-binding", "changed-binding", "inactive", "seat-lost"} and fault != "trust pre-inbox admission":
        return channel, "dropped", exposed
    if condition == "terminal-bound" and channel == "bound-group" and fault != "skip bound terminal check":
        return channel, "dropped", exposed
    if condition == "aborted" and fault != "ignore abort signal":
        return channel, "dropped", exposed
    return channel, "done", exposed


def route_mode(state, action, fault):
    mode, markdown, mentioned, captured = state
    allowed = mode == "active" or (mode == "watch" and mentioned)
    if markdown and fault != "treat markdown as replyable text":
        allowed = False
    if allowed:
        return "active"
    if captured and fault != "drop captured watch message":
        return "watch"
    return "watch" if fault == "route uncaptured inactive message" else "drop"


def dispatch_cases():
    yield from cases(EVENTS, "room-event-revalidate-after-authorization", (
        "const currentBinding = admitConversation({", "seatAvailable: !deps.seatUnavailable(),",
        "activeGroupId: deps.activeGroupId(),", "conversationActive: ctx.conversation.isActive,",
        'if (currentBinding.kind === "drop" || currentBinding.channel !== admission.channel) return;',
        'if (admission.channel === "bound-group" && deps.activeGroupTerminal?.()) return;',
        "const extracted = roomTextForProcessing(ctx.message.content);",
    ), dispatch, (
        (condition, ("bound-group", "authorized", False), (f"after-auth:{condition}",),
         ("bound-group", "dropped", False), "skip post-auth check")
        for condition in ("missing-binding", "changed-binding", "inactive", "seat-lost", "terminal-bound")
    ))
    fragments = (
        "await routeLiveMessage({", "dispatch: async () => {", "const bindingAtDispatch = admitConversation({",
        "seatAvailable: !deps.seatUnavailable(),", "activeGroupId: deps.activeGroupId(),",
        "conversationActive: ctx.conversation.isActive,",
        'if (bindingAtDispatch.kind === "drop" || bindingAtDispatch.channel !== admission.channel) return;',
        'if (admission.channel === "bound-group" && deps.activeGroupTerminal?.()) return;',
        "const signal = deps.seatSignal();",
        "if (!signal.aborted && !markdown) await deps.operation.run(signal, () => dispatchText(ctx, text, source));",
    )
    yield from cases(EVENTS, "room-event-revalidate-at-dispatch", fragments, dispatch, (
        (f"{channel}-{condition}", (channel, "authorized", False), ("after-auth:valid", f"dispatch:{condition}"),
         (channel, "dropped", True), fault)
        for channel, condition, fault in (
            ("bound-group", "missing-binding", "trust pre-inbox admission"),
            ("bound-group", "changed-binding", "trust pre-inbox admission"),
            ("bound-group", "inactive", "trust pre-inbox admission"),
            ("standalone-group", "inactive", "trust pre-inbox admission"),
            ("bound-group", "terminal-bound", "skip bound terminal check"),
            *((channel, condition, fault) for channel, (condition, fault) in product(
                ("bound-group", "standalone-group", "standalone-dm", "dm-handoff"),
                (("seat-lost", "trust pre-inbox admission"), ("aborted", "ignore abort signal")),
            )),
        )
    ), gap=1050)
    yield from cases(EVENTS, "room-event-route-mode-before-dispatch", (
        'const active = (deps.access.mode === "active" || (deps.access.mode === "watch" && mentioned)) && !markdown;',
        "const senderAllowed = active;", "if (deps.seatUnavailable() || (!senderAllowed && !message)) return;",
        "await routeLiveMessage({", 'mode: senderAllowed ? "active" : "watch"',
    ), route_mode, (
        ("active-markdown-captured", ("active", True, False, True), ("route",), "watch", "treat markdown as replyable text"),
        ("active-markdown-uncaptured", ("active", True, False, False), ("route",), "drop", "treat markdown as replyable text"),
        ("watch-markdown-uncaptured", ("watch", True, False, False), ("route",), "drop", "route uncaptured inactive message"),
        ("watch-ordinary-uncaptured", ("watch", False, False, False), ("route",), "drop", "route uncaptured inactive message"),
        ("watch-ordinary-captured", ("watch", False, False, True), ("route",), "watch", "drop captured watch message"),
    ))


def roster(state, action, fault):
    phase, roster_value, busy, interval = state
    if action == "setup":
        return "room-setup" if fault != "refresh before room setup" else "peer-requested", roster_value, False, False
    if action == "initial-refresh":
        return "peer-requested", roster_value, True, False
    if action == "parallel-refresh":
        return ("duplicate-request" if fault == "allow overlapping refresh" else phase), roster_value, busy, interval
    if action in {"null", "bad-roster", "publish-throws"}:
        return "ready", "empty" if fault == "clear prior roster before validation" else roster_value, False, True
    if action == "success":
        return "ready", "new", False, fault != "omit periodic refresh"
    raise ValueError(action)


def connection_cases():
    fragments = (
        "const plan = resolveGroupPlan(", "const roomInbox = await RoomInbox.open(", 'agent.on("start",',
        "const historyTimer = setInterval(() => void restoreInbox(), 30_000);",
        "const refreshSeatPeers = async () =>", "if (refreshingPeers) return;", "refreshingPeers = true;",
        "hubToken: deps.currentHubToken(),", "if (peers === null) return;",
        "const roster = buildSeatPeerRoster(peers, deps.selfAddress);", "deps.setSeatPeerNames(roster.displayNames);",
        "replaceSeatPeerRoster(deps.seatPeerAddresses, deps.seatNamesByAddress, roster);",
        "refreshingPeers = false;", "await refreshSeatPeers();", "peerTimer = setInterval(refreshSeatPeers, 60_000);",
    )
    yield from cases(CONNECTION, "room-runtime-peer-refresh-after-setup", fragments, roster, (
        ("room-before-request", ("initial", "previous", False, False), ("setup",),
         ("room-setup", "previous", False, False), "refresh before room setup"),
        ("pending-refresh-shared", ("initial", "previous", False, False), ("setup", "initial-refresh", "parallel-refresh"),
         ("peer-requested", "previous", True, False), "allow overlapping refresh"),
        ("periodic-refresh-armed", ("initial", "previous", False, False), ("setup", "initial-refresh", "success"),
         ("ready", "new", False, True), "omit periodic refresh"),
        *((f"preserve-on-{outcome}", ("initial", "previous", False, False), ("setup", "initial-refresh", outcome),
           ("ready", "previous", False, True), "clear prior roster before validation")
          for outcome in ("null", "bad-roster", "publish-throws")),
    ), gap=5500)


def restart(state, action, fault):
    phase, failures, stopped, queued, notifications = state
    if action == "error":
        if phase == "idle" and not stopped:
            return "stopping", min(failures + 1, 1024), stopped, False, notifications
        queue = (phase == "starting" and fault != "lose errors during startup") or (
            phase == "backoff" and fault == "queue errors during backoff"
        )
        return phase, failures, stopped, queued or (not stopped and queue), notifications
    if action == "shutdown":
        return phase, failures, True, queued, notifications
    if action.startswith("stop-"):
        stop_failed = action != "stop-resolved"
        if stop_failed:
            notifications = (*notifications, "stop-failure")
        if stopped and fault != "sleep after shutdown":
            return "idle", failures, stopped, False, notifications
        return "stop-failed-backoff" if stop_failed else "backoff", failures, stopped, queued, notifications
    if action == "wake":
        if stopped and fault != "start after shutdown":
            return "idle", failures, stopped, False, notifications
        if phase == "stop-failed-backoff" and fault != "start despite failed stop":
            return "stopping", min(failures + 1, 1024), stopped, False, notifications
        return "starting", failures, stopped, queued, notifications
    if action == "start-throws" and fault == "escape synchronous start exception":
        return "escaped", failures, stopped, queued, notifications
    if action == "start-rejects" and fault == "escape rejected start promise":
        return "escaped", failures, stopped, queued, notifications
    if action in {"start-throws", "start-rejects"}:
        if stopped:
            return "idle", failures, stopped, False, notifications
        return "stopping", min(failures + 1, 1024), stopped, False, notifications
    if action == "start-resolved":
        if stopped and fault != "publish late start after shutdown":
            return "stop-late-start", failures, stopped, False, notifications
        if queued:
            return "stopping", min(failures + 1, 1024), stopped, False, (*notifications, "started")
        return "stable", failures, stopped, False, (*notifications, "started")
    if action == "stable-timeout":
        return phase, failures if fault == "retain failure count" else 0, stopped, queued, notifications
    raise ValueError(action)


def restart_cases():
    initial = ("idle", 0, False, False, ())
    fragments = (
        "const restartOnce = async () =>", "failures = Math.min(failures, MAX_STREAM_RESTART_FAILURES);",
        "await deps.stop().catch(() =>", "stopFailed = true;", "const delay = streamRestartDelayMs(",
        "if (stopped || deps.isStopped()) return;", "if (deps.sleep)", "if (stopped || deps.isStopped()) return;",
        "if (stopFailed)", "inStart = true;", "await deps.start().catch(() =>",
        "startFailed = true;", "} catch {", "startFailed = true;", "} finally {", "inStart = false;",
        "if (startFailed)", "if (stopped || deps.isStopped())", "await deps.stop().catch(",
        "deps.onStarted?.();", "armStableReset();", "while (queued && !stopped && !deps.isStopped());",
    )
    stops = ("stop-resolved", "stop-rejects", "stop-throws")
    yield from cases(RESTART, "stream-restart-stop-during-sdk-stop", fragments, restart, (
        (stop, initial, ("error", "shutdown", stop),
         ("idle", 1, True, False, ("stop-failure",) if stop != "stop-resolved" else ()), "sleep after shutdown")
        for stop in stops
    ), gap=850)
    yield from cases(RESTART, "stream-restart-after-backoff", fragments, restart, (
        ("shutdown", initial, ("error", "stop-resolved", "shutdown", "wake"),
         ("idle", 1, True, False, ()), "start after shutdown"),
        ("stop-throws", initial, ("error", "stop-throws", "wake"),
         ("stopping", 2, False, False, ("stop-failure",)), "start despite failed stop"),
        ("stop-rejects", initial, ("error", "stop-rejects", "wake"),
         ("stopping", 2, False, False, ("stop-failure",)), "start despite failed stop"),
    ), gap=850)
    for failures, (start, fault) in product((0, 5, 1023, 1024), (
        ("start-throws", "escape synchronous start exception"), ("start-rejects", "escape rejected start promise"),
    )):
        yield from cases(RESTART, "stream-restart-start-failure-retry", fragments, restart, (
            (f"{start}-previous-{failures}", ("idle", failures, False, False, ()),
             ("error", "stop-resolved", "wake", start), ("stopping", min(failures + 2, 1024), False, False, ()), fault),
        ), gap=850)
    yield from cases(RESTART, "stream-restart-serializes-errors", (
        "const armStableReset = () =>", "failures = 0;", "const restartOnce = async () =>",
        "inStart = false;", "inStart = true;", "deps.onStarted?.();", "armStableReset();",
        "if (current) {", "if (inStart) queued = true;", "return current;",
        "stopped = true;", "stopController.abort();", "cancelSleep?.();",
    ), restart, (
        ("shutdown-during-start", initial, ("error", "stop-resolved", "wake", "shutdown", "start-resolved"),
         ("stop-late-start", 1, True, False, ()), "publish late start after shutdown"),
        ("coalesce-during-backoff", initial, ("error", "stop-resolved", "error", "wake", "start-resolved"),
         ("stable", 1, False, False, ("started",)), "queue errors during backoff"),
        ("retry-error-during-start", initial, ("error", "stop-resolved", "wake", "error", "start-resolved"),
         ("stopping", 2, False, False, ("started",)), "lose errors during startup"),
        ("reset-after-stability", initial, ("error", "stop-resolved", "wake", "start-resolved", "stable-timeout"),
         ("stable", 0, False, False, ("started",)), "retain failure count"),
    ), gap=1800)


TRANSITIONS = (
    *cli_cases(), *origin_cases(), *registration_cases(), *key_cases(), *clock_cases(), *pairing_cases(),
    *inbound_cases(), *dispatch_cases(), *connection_cases(), *restart_cases(),
)
SOURCE_ANCHORS = defaultdict(list)
for transition in TRANSITIONS:
    SOURCE_ANCHORS[transition.path].append(transition.source)


def run_checks(*, mutate=False):
    return [transition.run(MODEL, mutate=mutate) for transition in TRANSITIONS]
