"""A2A, upload, and workspace boundaries from Waves 171B and 172C."""

from collections import defaultdict
from dataclasses import dataclass, replace
import re
from unicodedata import category

from model67util import SourceCase, TransitionCase

MODEL = "wave176a-backend171b-frontend172c-a2a-files-agents"
URL = "backend/app/a2a/url_policy.py"
DIALOGUE = "backend/app/a2a/dialogue_common.py"
HTTP = "backend/app/a2a/http_protocol.py"
FILES = "backend/app/files/routes.py"
PERMISSION = "backend/app/models/room_permission.py"
AGENTS = "frontend/src/pages/AgentsPage.tsx"
HELPER = "frontend/src/pages/HelperPage.tsx"
SETTINGS = "frontend/src/pages/SettingsPage.tsx"
GUIDE = "frontend/src/components/agents/PairingGuide.tsx"
SHORTCUTS = "frontend/src/hooks/useGlobalShortcuts.ts"


def case(name, path, fragments, initial, expected, transition, mutation, *, actions=("evaluate",)):
    def step(state, action, broken):
        return transition(state, action, mutation if broken else "")

    source = SourceCase(name, f"{name} yields {expected!r}", mutation, fragments, gap=2400)
    return TransitionCase(path, source, initial, actions, step, expected)


# Classify URL text before parsing. DNS and address classification are modeled
# separately, so these inputs never address a real endpoint.
def url_text(state, _, mutation):
    if state == "edge padding" and mutation != "trim padding":
        return "rejected"
    if state in {"embedded whitespace", "control", "format", "line separator", "paragraph separator",
                 "invisible modifier", "visually blank", "unprintable"} and mutation != "skip raw guard":
        return "rejected"
    return "parse"


def pinned_host(state, _, mutation):
    host, scheme, port, dns_ip_family = state
    canonical = host.encode("idna").decode("ascii").lower().rstrip(".") if ":" not in host else host
    if mutation == "use original host":
        canonical = host
    header = f"[{canonical}]" if ":" in canonical else canonical
    if mutation == "bracket by pinned family" and dns_ip_family == 6:
        header = f"[{canonical}]"
    if port != {"http": 80, "https": 443}[scheme] or mutation == "include default port":
        header = f"{header}:{port}"
    return (header, canonical if scheme == "https" else None)


def address_policy(state, _, mutation):
    family, flags = state
    if family == 6 and "site local" in flags and mutation != "allow site local":
        return False
    disallowed = {"loopback", "private", "link local", "multicast", "reserved", "unspecified", "non-global"}
    return not (flags & (disallowed - {mutation}))


def url_cases():
    for kind in ("edge padding", "embedded whitespace", "control", "format", "line separator",
                 "paragraph separator", "invisible modifier", "visually blank", "unprintable"):
        edge = kind == "edge padding"
        guard = ("if card_url != card_url.strip():",) if edge else (
            'ch.isspace() or unicodedata.category(ch) in {"Cc", "Cf", "Zl", "Zp"}',
            "or has_invisible_metadata_chars(card_url):",
        )
        yield case(f"url-rejects-{kind.replace(' ', '-')}", URL,
                   ("def validate_agent_card_url(", *guard, "raise SSRFValidationError"),
                   kind, "rejected", url_text, "trim padding" if edge else "skip raw guard")
    for family, flag in ((6, "site local"), (6, "reserved"), (6, "non-global"), (6, "multicast"),
                         (4, "reserved"), (4, "non-global")):
        guard = {"site local": "ip in SITE_LOCAL_IPV6_NETWORK", "reserved": "if ip.is_reserved:",
                 "non-global": "if not ip.is_global:", "multicast": "if ip.is_multicast:"}[flag]
        yield case(f"url-ipv{family}-{flag.replace(' ', '-')}-denied", URL,
                   ("def is_disallowed_ip(", guard, "return True,"),
                   (family, frozenset({flag})), False, address_policy,
                   "allow site local" if flag == "site local" else flag)
    for name, state, expected, mutation in (
        ("idna", ("bücher.example", "https", 443, 4), ("xn--bcher-kva.example", "xn--bcher-kva.example"), "use original host"),
        ("idna-custom-port", ("bücher.example", "https", 8443, 6), ("xn--bcher-kva.example:8443", "xn--bcher-kva.example"), "use original host"),
        ("dns-root-dot", ("agent.example.", "https", 443, 4), ("agent.example", "agent.example"), "use original host"),
        ("dns-pinned-to-ipv6", ("agent.example", "https", 443, 6), ("agent.example", "agent.example"), "bracket by pinned family"),
        ("ipv6-default-port", ("2001:db8::1", "https", 443, 6), ("[2001:db8::1]", "2001:db8::1"), "include default port"),
        ("http-default-port", ("agent.example", "http", 80, 4), ("agent.example", None), "include default port"),
    ):
        yield case(f"url-host-header-{name}", URL,
                   ("def build_pinned_request(", "_is_ipv6_literal(target.canonical_host)",
                    "host_header = host_for_header if is_default_port", 'extensions["sni_hostname"]'),
                   state, expected, pinned_host, mutation)


def filename(raw, _, mutation):
    if not isinstance(raw, str) or not raw:
        return "_" if mutation == "accept empty value" else None
    if raw != raw.strip() and mutation != "sanitize padding":
        return None
    guards = (
        ("path separator", any(ch in "/\\" for ch in raw)),
        ("control category", any(category(ch) in {"Cc", "Cf", "Cs", "Zl", "Zp"} for ch in raw)),
        ("non-ascii space", any(ch.isspace() and ch != " " for ch in raw)),
        ("invisible modifier", any(ch in "\u034f\u180f\ufe0f\U000e0100" for ch in raw)),
        ("blank glyph", any(ch in "\u115f\u1160\u2800\u3164\uffa0" for ch in raw)),
    )
    if any(found and guard != mutation for guard, found in guards):
        return None
    clean = re.sub(r"[^a-zA-Z0-9._\-\u4e00-\u9fff]", "_", raw)
    if clean.startswith(".") and mutation != "allow leading dot":
        return None
    size = len(clean) if mutation == "count characters" else len(clean.encode("utf-8"))
    if size > 128 and mutation != "ignore byte cap":
        return None
    if mutation == "reject at byte cap" and size == 128:
        return None
    return raw if mutation == "keep raw filename" else clean


def filename_cases():
    for label, raw, mutation, guard in (
        ("empty", "", "accept empty value", "not raw_filename"),
        ("non-string", 7, "accept empty value", "not isinstance(raw_filename, str)"),
        ("leading-space", " note.txt", "sanitize padding", "raw_filename != raw_filename.strip()"),
        ("trailing-space", "note.txt ", "sanitize padding", "raw_filename != raw_filename.strip()"),
        ("forward-separator", "a/b", "path separator", r'ch in "/\\"'),
        ("back-separator", "a\\b", "path separator", r'ch in "/\\"'),
        ("control", "a\x00b", "control category", "unicodedata.category(ch) in _FILENAME_FORBIDDEN_CATEGORIES"),
        ("format", "a\u200db", "control category", "unicodedata.category(ch) in _FILENAME_FORBIDDEN_CATEGORIES"),
        ("surrogate", "a\ud800b", "control category", "unicodedata.category(ch) in _FILENAME_FORBIDDEN_CATEGORIES"),
        ("non-ascii-space", "a\u00a0b", "non-ascii space", '(ch.isspace() and ch != " ")'),
        ("variation-selector", "a\ufe0fb", "invisible modifier", "is_invisible_unicode_modifier(ch)"),
        ("blank-glyph", "a\u2800b", "blank glyph", "has_visually_blank_chars(raw_filename)"),
        ("hidden", ".notes", "allow leading dot", 'clean_name.startswith(".")'),
        ("ascii-over-limit", "a" * 129, "ignore byte cap", 'len(clean_name.encode("utf-8")) > MAX_FILENAME_BYTES'),
        ("cjk-over-limit", "界" * 43, "count characters", 'len(clean_name.encode("utf-8")) > MAX_FILENAME_BYTES'),
    ):
        yield case(f"filename-rejects-{label}", FILES, ("def _validate_upload_filename(", guard),
                   raw, None, filename, mutation)
    for label, raw, expected, mutation in (
        ("ascii-byte-limit", "a" * 128, "a" * 128, "reject at byte cap"),
        ("mixed-byte-limit", "界" * 42 + ".a", "界" * 42 + ".a", "reject at byte cap"),
        ("interior-space", "a b.txt", "a_b.txt", "keep raw filename"),
        ("fallback-character", "café.txt", "caf_.txt", "keep raw filename"),
    ):
        yield case(f"filename-keeps-{label}", FILES, ("def _validate_upload_filename(",
                   '_FILENAME_SAFE_OUTPUT_RE.sub("_", raw_filename)', 'len(clean_name.encode("utf-8")) > MAX_FILENAME_BYTES'),
                   raw, expected, filename, mutation)


def room_access(state, _, mutation):
    role, viewer_allowed, room = state
    allowed = {"owner", "member", "viewer"} if viewer_allowed or mutation == "allow viewer" else {"owner", "member"}
    if role not in allowed and mutation != "look up before permission":
        return (403, False)
    if room == "absent":
        return (404, True)
    if room != "active hub" and mutation != "ignore room state":
        return (403, True)
    return (200, True)


def room_navigation(loaded, _, mutation):
    return "room" if loaded else ("implicit query" if mutation else "raise")


def dialogue_identity(state, _, mutation):
    field, text_class = state
    machine_fields = {"room_id", "initiator_agent", "participant", "dialogue_id",
                      "sender_id", "sender_name", "target_agent"}
    if field in machine_fields and text_class in {"blank glyph", "invisible modifier"}:
        return "accepted" if mutation else "rejected"
    return "accepted"


def stream(state, action, mutation):
    cursor, last, frames, closed = state
    if closed:
        return state
    if action == "snapshot":
        return (cursor, last, (*frames, cursor if mutation == "give snapshot id" else None), False)
    if action == "disconnect":
        return (cursor, last, frames, mutation != "ignore disconnect")
    if action == "authorization lost":
        return state if mutation == "skip reauthorization" else (cursor, last, (*frames, "error"), True)
    if action == "terminal check":
        return (cursor, last, frames, cursor >= last or mutation == "close before drain")
    seq = cursor + 1
    return (seq, last, (*frames, seq - 1 if mutation == "emit stale sequence" else seq), False)


def replay_cursor(state, _, mutation):
    header, query = state
    raw = {"prefer query": query, "require header": header}.get(mutation, header or query)
    if not re.fullmatch(r"0|[1-9][0-9]*", raw):
        if mutation != "coerce cursor":
            return (400, False)
    after = int(raw)
    if after > 2**31 - 1 and mutation != "skip upper bound":
        return (400, False)
    if after == 2**31 - 1 and mutation == "exclusive upper bound":
        return (400, False)
    return (after, True)


def lease_frame(state, _, mutation):
    has_lease, now, valid_until = state
    expired = now > valid_until if mutation == "inclusive deadline" else now >= valid_until
    return "fenced" if has_lease and expired and mutation != "ignore lease" else "sent"


def get_task(state, _, mutation):
    requested, snapshot, live, transport, status = state
    task = snapshot if snapshot == requested or mutation == "reuse other task" else live
    if not task:
        return "denied"
    redact = (transport == "xmtp" or status == "failed") and mutation != "keep artifacts"
    return (task, not redact)


def backend_access_cases():
    for field in ("room_id", "initiator_agent", "participant", "dialogue_id", "sender_id", "sender_name", "target_agent"):
        yield case(f"dialogue-rejects-invisible-{field}", DIALOGUE,
                   ("def _bounded_text(", "if field in _MACHINE_IDENTITY_FIELDS:",
                    "_reject_invisible_machine_text(clean, field)"),
                   (field, "invisible modifier"), "rejected", dialogue_identity, "omit machine-field guard")
    for name, state, result, mutation in (
        ("unknown-room-without-permission", (None, False, "absent"), (403, False), "look up before permission"),
        ("existing-room-without-permission", (None, False, "active hub"), (403, False), "look up before permission"),
        ("viewer-write", ("viewer", False, "active hub"), (403, False), "allow viewer"),
        ("inactive-room", ("owner", False, "inactive hub"), (403, True), "ignore room state"),
        ("xmtp-room", ("member", True, "active xmtp"), (403, True), "ignore room state"),
    ):
        yield case(f"dialogue-{name}", DIALOGUE,
                   ("async def _require_dialogue_room_role(", "joinedload(RoomPermission.room)",
                    "if permission is None or permission.role not in allowed_roles:", "room = await db.get(Room, room_id)",
                    'if not room.is_active or room.transport != "hub":'),
                   state, result, room_access, mutation)
    yield case("permission-unloaded-room-raises", PERMISSION,
               ("class RoomPermission(", 'room = relationship("Room", lazy="raise")'),
               False, "raise", room_navigation, "allow implicit query")
    for cursor in (0, 4, 127):
        yield case(f"sse-idless-snapshot-at-{cursor}", HTTP,
                   ("async def persisted_events(", "yield {'data':json.dumps(sanitize_payload(data))}"),
                   (cursor, cursor + 1, (), False), (cursor, cursor + 1, (None,), False),
                   stream, "give snapshot id", actions=("snapshot",))
        yield case(f"sse-persisted-frame-id-at-{cursor}", HTTP,
                   ("batch.append({'id':str(event.event_seq)", "yield frame", "after = int(frame['id'])"),
                   (cursor, cursor + 1, (), False), (cursor + 1, cursor + 1, (cursor + 1,), False),
                   stream, "emit stale sequence", actions=("event",))
    for action, guard, mutation, frames in (
        ("disconnect", "if await request.is_disconnected():", "ignore disconnect", ()),
        ("authorization lost", "user, task, room = await stream_access(request, db, task_id)",
         "skip reauthorization", ("error",)),
    ):
        yield case(f"sse-{action.replace(' ', '-')}-stops-replay", HTTP,
                   ("while time.monotonic() < deadline:", guard),
                   (3, 4, (), False), (3, 4, frames, True), stream, mutation, actions=(action, "event"))
    yield case("sse-drains-terminal-sequence", HTTP,
               ("after = int(frame['id'])", "if terminal and after >= end_seq:", "return"),
               (3, 4, (), False), (4, 4, (4,), True), stream, "close before drain",
               actions=("terminal check", "event", "terminal check"))
    for name, state, outcome, mutation in (
        ("header-precedes-query", ("2", "1"), (2, True), "prefer query"),
        ("empty-header-falls-back", ("", "4"), (4, True), "require header"),
        ("noncanonical-decimal", ("01", "0"), (400, False), "coerce cursor"),
        ("int32-max", ("2147483647", "0"), (2147483647, True), "exclusive upper bound"),
        ("int32-overflow", ("2147483648", "0"), (400, False), "skip upper bound"),
    ):
        yield case(f"sse-cursor-{name}", HTTP,
                   ("raw_after = request.headers.get('last-event-id') or request.query_params.get('after_seq', '0')",
                    "if not is_canonical_integer_text(raw_after):", "if not 0 <= after <= 2**31 - 1:",
                    "lease = await quota_policy.acquire("),
                   state, outcome, replay_cursor, mutation)
    for name, state, mutation in (
        ("at-expiry", (True, 100, 100), "inclusive deadline"),
        ("after-expiry", (True, 101, 100), "ignore lease"),
    ):
        yield case(f"sse-fences-send-{name}", HTTP,
                   ("async def fenced_send(frame):", "self.lease is not None and time.monotonic() >= self.valid_until",
                    "raise QuotaUnavailable()", "await send(frame)"),
                   state, "fenced", lease_frame, mutation)
    for name, state, expected, mutation in (
        ("snapshot-wrong-id-refused", ("b", "a", None, "hub", "completed"), "denied", "reuse other task"),
        ("snapshot-wrong-id-uses-live", ("b", "a", "b", "hub", "completed"), ("b", True), "reuse other task"),
        ("xmtp-artifacts-redacted", ("a", "a", None, "xmtp", "completed"), ("a", False), "keep artifacts"),
        ("failed-artifacts-redacted", ("a", "a", None, "hub", "failed"), ("a", False), "keep artifacts"),
    ):
        yield case(f"get-task-{name}", HTTP,
                   ("async def on_get_task(", "prevalidated[0] == params.id", "await check_task(db, params.id, user)",
                    "if room.transport == 'xmtp' or task.status == 'failed':", "result.ClearField('artifacts')"),
                   state, expected, get_task, mutation)


@dataclass(frozen=True)
class KeyEvent:
    key: str
    focus: str = "body"
    size: int = 3
    index: int = 0
    guard: str = ""


def fleet_key(event, _, mutation):
    if event.guard and event.guard != mutation:
        return None
    key = event.key.lower()
    if event.focus != "fleet":
        if key == "/":
            return "search"
        if event.focus == "body" and event.size:
            return 0 if key == "j" else event.size - 1
        return None
    delta = 1 if key in {"j", "arrowdown", "arrowright"} else -1
    next_index = event.index + delta
    clamp = key in {"j", "k"}
    if mutation == "swap edge behavior":
        clamp = not clamp
    return max(0, min(event.size - 1, next_index)) if clamp else next_index % event.size


def global_key(state, _, mutation):
    page, key = state
    if key == "/":
        return "room search" if page == "workspace" or mutation else None
    return ("previous room" if key == "k" else "next room") if page != "agents" or mutation else None


def shortcut_cases():
    guards = ("event.defaultPrevented", "event.isComposing", "event.keyCode === 229",
              "event.ctrlKey", "event.altKey", "event.metaKey", "managing", "hasOpenModalLayer()",
              "isEditableShortcutTarget(event.target)", "isEditableShortcutTarget(active)",
              """active?.closest('[role="menu"], [role="listbox"], [inert]')""")
    for guard in guards:
        for key in ("/", "j", "k"):
            name = {"/": "search", "j": "first", "k": "last"}[key]
            label = re.sub(r"[^a-z0-9]+", "-", guard.lower()).strip("-")
            yield case(f"agents-{name}-ignores-{label}", AGENTS,
                       ("function handleQuickSearch(", guard, 'if (event.key === "/")'),
                       KeyEvent(key, guard=guard), None, fleet_key, guard)
    for key, index, result in (("j", 2, 2), ("k", 0, 0), ("arrowdown", 2, 0), ("arrowup", 0, 2)):
        yield case(f"agents-{key}-at-list-edge", AGENTS,
                   ("function handleFleetKeyDown(", "Math.max(0, Math.min(links.length - 1, index + delta))",
                    "(index + delta + links.length) % links.length"),
                   KeyEvent(key, "fleet", index=index), result, fleet_key, "swap edge behavior")
    for key, guard in (("j", 'key === "j" && page !== "agents"'), ("k", 'key === "k" && page !== "agents"'),
                       ("/", 'event.key === "/" && page === "workspace"')):
        yield case(f"global-agents-{key if key != '/' else 'slash'}-keeps-local-scope", SHORTCUTS,
                   ("function handleKeyDown(", guard), ("agents", key), None, global_key, "ignore page")


def pairing_page(state, _, mutation):
    width, mobile_browser, available, paired = state
    mobile = width < 768 or mobile_browser
    if mutation == "ignore mobile agent":
        mobile = width < 768
    elif mutation == "inclusive breakpoint":
        mobile = width <= 768
    stage = 3 if paired else 2 if available else 1
    view = "phone" if mobile else "ready" if paired else "guide"
    generate = (not mobile or mutation == "generate on phone") and not paired
    return (stage, view, generate)


def pairing_guide(state, _, mutation):
    seconds, running, error = state
    if seconds is None:
        return ("retry" if error and mutation != "ignore issue failure" else "pending", False, False)
    expired = seconds == 0 and mutation != "copy expired code"
    return ("replace" if expired else "countdown", not expired, running)


def password(state, _, mutation):
    current, new, confirm = state
    errors = []
    if not current and mutation != "allow empty current":
        errors.append("current")
    length = len(new) if mutation == "count code points" else len(new.encode("utf-16-le")) // 2
    if (not new or length < 8) and mutation != "allow short new":
        errors.append("next")
    if (not confirm or (new and confirm != new)) and mutation != "ignore confirmation":
        errors.append("confirm")
    if errors:
        return (tuple(errors), errors[-1] if mutation == "focus last error" else errors[0])
    return ("submit", current, new)


def theme(state, action, mutation):
    return state if mutation else action


def setup_cases():
    for label, state, expected, mutation in (
        ("mobile-browser-wide", (1024, True, False, False), (1, "phone", False), "ignore mobile agent"),
        ("under-breakpoint", (767, False, False, False), (1, "phone", False), "generate on phone"),
        ("at-breakpoint", (768, False, False, False), (1, "guide", True), "inclusive breakpoint"),
        ("running-awaits-confirmation", (768, False, True, False), (2, "guide", True), "inclusive breakpoint"),
        ("paired-shows-room-action", (768, False, True, True), (3, "ready", False), "inclusive breakpoint"),
    ):
        yield case(f"helper-{label}", HELPER,
                   ("const mobile = useViewportWidth() < 768 || isMobileBrowser();",
                    "if (!mobile && !paired) ensurePairing(false);", 'aria-label={paired ? "接入进度：进房帮忙"',
                    '<PairingPhone url=', '<PairingGuide', 'to="/agents"'),
                   state, expected, pairing_page, mutation)
    for running in (False, True):
        yield case(f"pairing-expired-code-copy-disabled-{running}", GUIDE,
                   ("const expired = pairing?.remainingSeconds === 0;", "if (guided) {",
                    '<CopyButton text={pairing.code} label="复制配对码" disabled={expired}', "expired ?"),
                   (0, running, False), ("replace", False, running), pairing_guide, "copy expired code")
    yield case("pairing-issue-error-offers-retry", GUIDE,
               ("if (guided) {", ") : error ? <div", "onClick={onGenerate}>重新生成配对码"),
               (None, False, True), ("retry", False, False), pairing_guide, "ignore issue failure")
    for name, state, expected, mutation in (
        ("empty-current", ("", "abcdefgh", "abcdefgh"), (("current",), "current"), "allow empty current"),
        ("short-new", ("old", "1234567", "1234567"), (("next",), "next"), "allow short new"),
        ("empty-confirm", ("old", "abcdefgh", ""), (("confirm",), "confirm"), "ignore confirmation"),
        ("mismatch", ("old", "abcdefgh", "abcdefgH"), (("confirm",), "confirm"), "ignore confirmation"),
        ("multiple-errors", ("", "short", "different"), (("current", "next", "confirm"), "current"), "focus last error"),
        ("utf16-minimum", ("old", "😀" * 4, "😀" * 4), ("submit", "old", "😀" * 4), "count code points"),
    ):
        yield case(f"settings-password-{name}", SETTINGS,
                   ("function validatePasswordForm()", "if (!currentPassword)", "newPassword.length < 8",
                    "newPassword !== confirmPassword", "const firstError = firstPasswordError(errors);",
                    "focusPasswordField(firstError);"),
                   state, expected, password, mutation)
    for before, after in (("system", "light"), ("light", "dark"), ("dark", "system")):
        yield case(f"settings-selects-{after}-appearance", SETTINGS,
                   ('role="radiogroup"', 'name="settings-theme"', "checked={theme === choice.value}",
                    "onChange={() => setThemePreference(choice.value)}"),
                   before, after, theme, "ignore selected preference", actions=(after,))


CASES = (*url_cases(), *filename_cases(), *backend_access_cases(), *shortcut_cases(), *setup_cases())
SOURCE_CASES = defaultdict(list)
for item in CASES:
    SOURCE_CASES[item.path].append(item.source)


def run_checks(*, mutate=False):
    return [item.run(MODEL, mutate=mutate) for item in CASES]
