"""Wave 185A bounded browser and XMTP-member contracts."""

from collections import defaultdict
from datetime import date
from itertools import product
import json
import re
import unicodedata

from model67util import SourceCase, TransitionCase

MODEL = "wave185a-frontend-login-connect-shared-member-policy"
LOGIN = "frontend/src/pages/LoginPage.tsx"
SHARED = "frontend/src/pages/SharedRoomPage.tsx"
APPROVALS = "frontend/src/pages/ApprovalsPage.tsx"
AGENTS = "frontend/src/pages/AgentsPage.tsx"
PALETTE = "frontend/src/components/layout/CommandPalette.tsx"
ROOM = "frontend/src/components/room/RoomStatusCard.tsx"
POLICY = "workers/xmtp-member/src/policy.ts"
EXECUTOR = "workers/xmtp-member/src/executor.ts"
NOTES = "workers/xmtp-member/src/ownerNote.ts"
NOTES_HTTP = "workers/xmtp-member/src/ownerNotesHttp.ts"
GROUP = "workers/xmtp-member/src/groupPlan.ts"

CHECKS = []
SOURCE_ANCHORS = defaultdict(list)


def register(path, family, fragments, rows, step, *, actions=("evaluate",), gap=400):
    for name, initial, expected, fault in rows:
        source = SourceCase(f"{family}-{name}", f"{family} {name} yields {expected!r}", fault, fragments, gap)

        def transition(state, action, mutate, fault=fault, step=step):
            return step(state, action, fault if mutate else None)

        SOURCE_ANCHORS[path].append(source)
        CHECKS.append(TransitionCase(path, source, initial, actions, transition, expected))


def login_next(raw, action, fault):
    if not raw:
        return "missing" if fault == "lose default" else "/home"
    value = raw if fault == "keep outer whitespace" else raw.strip()
    if fault != "accept relative targets" and not value.startswith("/"):
        return "/home"
    if fault != "accept network-path targets" and value.startswith("//"):
        return "/home"
    if fault != "accept login redirects" and value.startswith("/login"):
        return "/home"
    return "/home" if fault == "discard allowed route" else value


register(LOGIN, "login-next-prefix", (
    "export function resolveSafeNext(", 'if (!raw) return "/home";', "const trimmed = raw.trim();",
    'trimmed.startsWith("/") && !trimmed.startsWith("//") && !trimmed.startsWith("/login")',
    "return trimmed;",
), (
    ("absent", None, "/home", "lose default"),
    ("empty", "", "/home", "lose default"),
    ("relative", "rooms/one", "/home", "accept relative targets"),
    ("absolute-origin", "https://example.test/rooms/one", "/home", "accept relative targets"),
    ("query-only", "?tab=members", "/home", "accept relative targets"),
    ("fragment-only", "#members", "/home", "accept relative targets"),
    ("dot-route", "../rooms/one", "/home", "accept relative targets"),
    ("network-path", "//example.test/rooms/one", "/home", "accept network-path targets"),
    ("trimmed-network-path", "  //example.test ", "/home", "accept network-path targets"),
    ("login-route", "/login", "/home", "accept login redirects"),
    ("login-query", "/login?mode=register", "/home", "accept login redirects"),
    ("login-prefix", "/login-help", "/home", "accept login redirects"),
    ("register-route", "/register", "/register", "discard allowed route"),
    ("root", "/", "/", "discard allowed route"),
    ("room-query", "/rooms/a?tab=members#top", "/rooms/a?tab=members#top", "discard allowed route"),
    ("outer-spaces", "  /rooms/a  ", "/rooms/a", "keep outer whitespace"),
), login_next)


def enter_otp(state, action, fault):
    index, raw = state
    digits = re.sub(r"[^0-9]", "", raw if fault == "skip NFKC" else unicodedata.normalize("NFKC", raw))
    cells = list("123456")
    if raw and not digits and fault != "clear cell on nondigits":
        return "".join(cells), index
    start = 0 if len(digits) >= 6 and fault != "start full paste at current cell" else index
    replacement = digits[:6 - start]
    cells[start:start + (len(replacement) or 1)] = replacement or "-"
    focus = min(5, start + len(replacement)) if replacement else index
    return "".join(cells), focus


register(LOGIN, "otp-cell-entry", (
    "function otpDigits(raw: string)", r'raw.normalize("NFKC").replace(/\D/g, "")',
    "function updateAt(index: number, raw: string)", "if (raw && !digits) return;",
    "const start = digits.length >= OTP_LENGTH ? 0 : index;",
    "const replacement = digits.slice(0, OTP_LENGTH - start);",
    'next.splice(start, replacement.length || 1, ...(replacement || [""]));',
    "if (replacement) focusAt(start + replacement.length);",
), (
    *((f"full-paste-at-{index}", (index, "987654"), ("987654", 5), "start full paste at current cell")
      for index in range(1, 6)),
    *((f"nondigit-at-{index}", (index, "xyz"), ("123456", index), "clear cell on nondigits")
      for index in range(6)),
    *((f"fullwidth-at-{index}", (index, "９"), ("123456"[:index] + "9" + "123456"[index + 1:], min(5, index + 1)), "skip NFKC")
      for index in range(6)),
    ("oversized-paste", (4, "9876543210"), ("987654", 5), "start full paste at current cell"),
    ("mixed-width-paste", (3, " ９-8４ "), ("123984", 5), "skip NFKC"),
), enter_otp, gap=2200)


def switch_login_mode(state, action, fault):
    mode, code, notice, login_wait, register_wait, target, focus = state
    return (target, code if fault == "carry code across modes" else "",
            notice if fault == "carry notice across modes" else "",
            login_wait, register_wait, target, focus)


register(LOGIN, "login-mode-switch", (
    "function switchMode(nextMode: AuthMode, focusForm: boolean)",
    "setFocusFirstField(focusForm);", "setMode(nextMode);", "resetMessages();", "setCode(emptyOtpSlots());",
), (
    (f"{source}-to-{target}-{focus}-{key}", (source, code, notice, 4, 9, target, focus),
     (target, "", "", 4, 9, target, focus), fault)
    for source, target in (("register", "login"), ("login", "register"))
    for focus in (False, True)
    for key, code, notice, fault in (
        ("partial-code", "12", "", "carry code across modes"),
        ("complete-code", "123456", "", "carry code across modes"),
        ("stale-notice", "", "sent", "carry notice across modes"),
    )
), switch_login_mode)


def shared_fetch(state, action, fault):
    cancelled, previous, response, loading, error, messages = state
    if action == "start":
        return cancelled, previous, response, True, "", previous
    if cancelled and fault != "publish cancelled response":
        return state
    if response == "shared-error":
        error = "expired"
    elif response == "network-error":
        error = "network"
    elif fault != "retain messages from old token":
        messages = response
    return cancelled, previous, response, fault == "leave active fetch loading", error, messages


register(SHARED, "shared-token-fetch", (
    "async function fetchShared()", "setLoading(true);", 'setError("");',
    'await fetchSharedRoomMessages(token ?? "")', "if (cancelled) return;", "setMessages(view.messages);",
    "if (cancelled) return;", 'setError(err instanceof SharedLinkError ? err.message : "网络错误");',
    "if (!cancelled) setLoading(false);", "cancelled = true;",
), (
    *((f"obsolete-{index}-{key}", (True, previous, response, False, "previous error", previous),
       (True, previous, response, True, "", previous), "publish cancelled response")
      for index, previous in enumerate(((), ("old",), ("old", "older")))
      for key, response in (("empty", ()), ("new", ("new",)), ("expired", "shared-error"), ("network", "network-error"))),
    ("active-empty", (False, ("old",), (), False, "previous error", ("old",)),
     (False, ("old",), (), False, "", ()), "retain messages from old token"),
    ("active-new", (False, ("old",), ("new",), False, "", ("old",)),
     (False, ("old",), ("new",), False, "", ("new",)), "retain messages from old token"),
    ("active-expired", (False, ("old",), "shared-error", False, "", ("old",)),
     (False, ("old",), "shared-error", False, "expired", ("old",)), "leave active fetch loading"),
    ("active-network-error", (False, (), "network-error", False, "", ()),
     (False, (), "network-error", False, "network", ()), "leave active fetch loading"),
), shared_fetch, actions=("start", "settle"))


def shared_view(state, action, fault):
    loading, error, count = state
    if loading and fault != "show list while loading":
        return "loading"
    if error and fault != "show list on fetch error":
        return "error"
    return "empty" if count == 0 else "readonly-list"


register(SHARED, "shared-readonly-visibility", (
    "只读分享视图 — 仅可浏览工作记录，无法发言", "{loading && (", "{error && (",
    "{!loading && !error && (", "messages.length === 0", "messages.map((msg) =>",
), (
    *((f"loading-{count}", (True, False, count), "loading", "show list while loading") for count in (0, 1, 3)),
    *((f"error-{count}", (False, True, count), "error", "show list on fetch error") for count in (0, 1, 3)),
), shared_view, gap=700)


def approval_filter(state, action, fault):
    groups, kind = state
    if kind == "all" and fault != "filter all as a request kind":
        return groups
    selected = tuple(tuple(item for item in group if item == kind or fault == "retain nonmatching approvals") for group in groups)
    return selected if fault == "keep empty groups" else tuple(group for group in selected if group)


approval_groups = (
    ("interleaved", (("agent", "human", "agent"), ("human",)), (("human",), ("human",)), (("agent", "agent"),)),
    ("separate", (("agent",), ("human", "human")), (("human", "human"),), (("agent",),)),
    ("only-humans", (("human",), ("human",)), (("human",), ("human",)), ()),
    ("only-agents", (("agent",), ("agent", "agent")), (), (("agent",), ("agent", "agent"))),
    ("reversed", (("human", "agent"), ("agent", "human")), (("human",), ("human",)), (("agent",), ("agent",))),
)

register(APPROVALS, "approval-request-filters", (
    "const filteredGroups = useMemo(() =>", 'if (filter === "all") return visibleGroups;',
    "items: group.items.filter((item) => item.kind === filter)",
    ".filter((group) => group.items.length > 0)",
), (
    (f"{name}-{kind}", (groups, kind), expected, fault)
    for name, groups, humans, agents in approval_groups
    for kind, expected, fault in (
        ("all", groups, "filter all as a request kind"),
        ("human", humans, "keep empty groups" if len(humans) != len(groups) else "retain nonmatching approvals"),
        ("agent", agents, "keep empty groups" if len(agents) != len(groups) else "retain nonmatching approvals"),
    )
    if expected != groups or kind == "all"
), approval_filter)


def approval_focus(state, action, fault):
    items, active, mode = state
    if not items:
        return (active, mode) if fault == "keep hidden focus" else (None, "browse")
    if active in items and fault != "reset visible focus":
        return active, mode
    return (active, mode) if fault == "keep hidden focus" else (items[0], "browse")


register(APPROVALS, "approval-filter-focus", (
    "if (filteredItems.length === 0)", 'itemId: null',
    "if (current.itemId && filteredItems.some((item) => item.id === current.itemId)) return current;",
    'return { mode: "browse", itemId: filteredItems[0].id };',
), (
    (f"{name}-{mode}", (items, active, mode), expected if active not in items else (active, mode), fault)
    for mode in ("browse", "confirm-reject")
    for name, items, active, expected, fault in (
        ("empty", (), "one", (None, "browse"), "keep hidden focus"),
        ("selected-filtered-out", ("two", "three"), "one", ("two", "browse"), "keep hidden focus"),
        ("no-selection", ("two",), None, ("two", "browse"), "keep hidden focus"),
        ("retain-selected", ("two", "one"), "one", (), "reset visible focus"),
        ("only-other", ("three",), "two", ("three", "browse"), "keep hidden focus"),
    )
), approval_focus)


def fleet_row(state, action, fault):
    status, paused, work, source, kind = state
    if status == "removed" and fault != "show removed seats":
        return None
    display = "paused" if paused and fault != "use stale work while paused" else work or "idle"
    cloud = (source == "invite" and fault != "ignore invite source") or (kind == "cloud-agent" and fault != "ignore cloud kind")
    return display, "cloud" if cloud else "local"


register(AGENTS, "agent-fleet-seat-projection", (
    "function fleetRowsFrom(", '.filter((seat) => seat.group_status !== "removed")',
    'state: seat.paused_at ? "paused" as const : stateBySeat.get(seat.seat_id) ?? "idle" as const,',
    'source: seat.source === "invite" || seat.kind === "cloud-agent" ? "cloud" as const : "local" as const,',
), (
    (f"{source or 'no-source'}-{kind}-{work or 'no-state'}-{case}", (status, paused, work, source, kind), expected, fault)
    for work in (None, "blocked", "working", "needs_review")
    for source, kind in (("invite", "local-agent"), (None, "cloud-agent"), (None, "local-agent"))
    for case, status, paused, expected, fault in (
        ("removed", "removed", False, None, "show removed seats"),
        ("paused", "added", True, ("paused", "cloud" if source or kind == "cloud-agent" else "local"), "use stale work while paused"),
        *((("cloud", "added", False, (work or "idle", "cloud"), "ignore invite source" if source else "ignore cloud kind"),)
          if source or kind == "cloud-agent" else ()),
    )
), fleet_row, gap=700)


def palette_key(state, action, fault):
    key, active, length, composing = state
    if composing and fault != "process composing keys":
        return "unchanged"
    if key == "Escape":
        return "close"
    if key == "Enter":
        return ("execute", active) if 0 <= active < length else "unchanged"
    if length == 0:
        return "unchanged"
    direction = 1 if key == "ArrowDown" else -1
    index = active + direction
    return index if fault == "omit wrapping" else (index + length) % length


register(PALETTE, "palette-input-keyboard", (
    "function handleInputKeyDown(", "event.nativeEvent.isComposing || event.nativeEvent.keyCode === 229",
    'event.key === "ArrowDown" || event.key === "ArrowUp"',
    "entries[(active + direction + entries.length) % entries.length].key",
    'event.key === "Enter" && entries[active]', "execute(entries[active]);", 'event.key === "Escape"', "onClose();",
), (
    (f"{length}-{key}-{scenario}", (key, active, length, composing), expected, fault)
    for length in (1, 2, 3, 5)
    for key, scenario, active, composing, expected, fault in (
        ("ArrowDown", "end", length - 1, False, 0, "omit wrapping"),
        ("ArrowUp", "start", 0, False, length - 1, "omit wrapping"),
        ("ArrowDown", "ime", 0, True, "unchanged", "process composing keys"),
        ("ArrowUp", "ime", 0, True, "unchanged", "process composing keys"),
        ("Enter", "ime", 0, True, "unchanged", "process composing keys"),
        ("Escape", "ime", 0, True, "unchanged", "process composing keys"),
    )
), palette_key)


def unlock_card(state, action, fault):
    kind, accepted, binding, can_bind = state
    if kind == "locked":
        return "unlock", accepted and fault != "hide accepted notice"
    if kind == "connecting":
        return "status", False
    if kind == "waitForGroup" and fault != "allow group enable while waiting":
        return "wait", binding
    return ("starting", True) if binding and fault != "show enable while binding" else (
        "enable", can_bind or fault == "ignore bind capability",
    )


register(ROOM, "room-unlock-and-group-controls", (
    'case "locked":', "{accepted &&", "<XmtpUnlock onUnlock={onUnlock} />",
    'case "connecting":', 'case "enableGroup":', 'case "waitForGroup":',
    'role={binding ? "status" : undefined}', 'view.kind === "enableGroup" && (binding ?',
    "disabled={!canBind} onClick={onBind}",
), (
    (f"{kind}-{accepted}-{binding}-{can_bind}", (kind, accepted, binding, can_bind), expected, fault)
    for accepted, binding, can_bind in product((False, True), repeat=3)
    for kind, expected, fault in (
        *((("locked", ("unlock", True), "hide accepted notice"),) if accepted else ()),
        ("waitForGroup", ("wait", binding), "allow group enable while waiting"),
        *((("enableGroup", ("starting", True), "show enable while binding"),) if binding else ()),
        *((("enableGroup", ("enable", False), "ignore bind capability"),) if not binding and not can_bind else ()),
    )
), unlock_card)


def js_length(value):
    return len(value.encode("utf-16-le", errors="surrogatepass")) // 2


def has_control(value):
    return any(unicodedata.category(char) in {"Cc", "Cf", "Cs", "Zl", "Zp"} for char in value)


def strict_date(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def scope_constraints(state, action, fault):
    scope, limit, constraints = state
    if scope == "task.run" and fault != "require constraints for task":
        return True
    if scope not in ("calendar.free_busy", "email.receipt", "task.run") and fault != "allow unknown scope":
        return False
    if (type(limit) is not int or not 1 <= limit <= 31) and fault != "ignore invalid limit":
        return False
    if constraints is None:
        return fault == "allow missing constraints"
    query, start, end = constraints
    if scope == "email.receipt":
        if not isinstance(query, str):
            return fault == "accept nonstring query"
        if not query and fault != "accept empty query":
            return False
        if js_length(query) > 200 and fault != "ignore query length":
            return False
        if has_control(query) and fault != "allow query controls":
            return False
    first, last = strict_date(start), strict_date(end)
    if first is None or last is None:
        return fault == "allow malformed dates"
    if last < first:
        return fault == "allow reversed dates"
    span = (last - first).days
    return span + (0 if fault == "omit inclusive endpoint" else 1) <= limit


register(POLICY, "member-scope-constraints", (
    "export function checkScopeConstraints(", "if (!known) return denied;",
    'if (scope === "task.run")', "Number.isSafeInteger(policy.max_range_days)",
    "if (!request.constraints) return denied;", 'if (scope === "email.receipt")',
    'typeof request.constraints.query !== "string"', "request.constraints.query.length === 0",
    "request.constraints.query.length > 200", "hasUnicodeControlText(request.constraints.query)",
    "const from = parseStrictUtcDate(request.constraints.date_from);",
    "if (from === null || to === null || to < from) return denied;", "const days = (to - from) / DAY_MS + 1;",
), (
    *((f"{scope}-{key}", (scope, limit, constraints), False, fault)
      for scope in ("calendar.free_busy", "email.receipt")
      for key, limit, constraints, fault in (
          ("no-constraints", 14, None, "allow missing constraints"),
          ("above-max-limit", 32, ("invoice", "2024-02-29", "2024-02-29"), "ignore invalid limit"),
          ("fractional-limit", 2.5, ("invoice", "2024-02-29", "2024-02-29"), "ignore invalid limit"),
          ("non-leap-date", 14, ("invoice", "2025-02-29", "2025-03-02"), "allow malformed dates"),
          ("unpadded-date", 14, ("invoice", "2024-2-29", "2024-03-02"), "allow malformed dates"),
          ("timestamp-date", 14, ("invoice", "2024-02-29T00:00:00Z", "2024-03-02"), "allow malformed dates"),
          ("reversed", 14, ("invoice", "2024-03-01", "2024-02-29"), "allow reversed dates"),
          ("one-day-beyond", 1, ("invoice", "2024-02-29", "2024-03-01"), "omit inclusive endpoint"),
          ("month-beyond", 31, ("invoice", "2024-01-01", "2024-02-01"), "omit inclusive endpoint"),
      )),
    *((f"email-query-{key}", ("email.receipt", 14, (query, "2024-02-29", "2024-03-01")), False, fault)
      for key, query, fault in (
          ("numeric", 42, "accept nonstring query"), ("null", None, "accept nonstring query"),
          ("empty", "", "accept empty query"), ("oversized", "x" * 201, "ignore query length"),
          ("utf16-oversized", "😀" * 101, "ignore query length"), ("tab", "a\tb", "allow query controls"),
          ("format-control", "a\u200bb", "allow query controls"), ("line-separator", "a\u2028b", "allow query controls"),
      )),
    ("unknown-scope", ("email.send", 14, ("invoice", "2024-02-29", "2024-03-01")), False, "allow unknown scope"),
    ("unconstrained-task", ("task.run", 14, None), True, "require constraints for task"),
), scope_constraints, gap=650)


def bounded_text(value, limit, fault):
    filtered = "".join(c for c in value if c in "\t\r\n\u200c\u200d" or not has_control(c) or fault == "retain hidden text")
    if fault == "omit text cap":
        return filtered
    prefix = filtered.encode("utf-16-le")[:limit * 2]
    return prefix.decode("utf-16-le", errors="ignore")


def result_projection(state, action, fault):
    recipient, raw = state
    summary, evidence = raw, []
    try:
        decoded = json.loads(raw)
    except ValueError:
        decoded = None
    if isinstance(decoded, dict):
        if isinstance(decoded.get("summary"), str):
            summary = decoded["summary"]
        if isinstance(decoded.get("evidence"), list):
            evidence = [value for value in decoded["evidence"] if isinstance(value, str) or fault == "coerce evidence values"]
    address = recipient if fault == "preserve recipient case" else recipient.lower()
    if not re.fullmatch(r"0x[0-9a-f]{40}", recipient.lower()) and fault != "skip recipient validation":
        return "invalid recipient"
    if fault != "omit evidence count cap":
        evidence = evidence[:10]
    return address, bounded_text(summary, 2000, fault), tuple(bounded_text(str(e), 500, fault) for e in evidence)


ADDRESS = "0x" + "a" * 40
register(EXECUTOR, "member-result-projection", (
    "function boundedModelText(", "stripInvisibleUnicodeControlText(value, { allowJoiners: true })",
    "export function buildResult(", "if (typeof parsed.summary", "evidence = parsed.evidence.filter",
    "to: toAddress.toLowerCase(),", "summary: boundedModelText(summary, 2000),",
    "evidence: evidence.slice(0, 10).map((e) => boundedModelText(e, 500)),",
    'throw new Error("invalid_result_recipient")',
), (
    *((f"invalid-{key}", (address, "plain"), "invalid recipient", "skip recipient validation")
      for key, address in (("empty", ""), ("short", "0xa"), ("nonhex", "0x" + "z" * 40), ("space", ADDRESS + " "), ("no-prefix", ADDRESS[2:]))),
    ("uppercase", (ADDRESS.upper(), "plain"), (ADDRESS, "plain", ()), "preserve recipient case"),
    *((f"summary-bound-{extra}", (ADDRESS, "x" * 2000 + extra), (ADDRESS, "x" * 2000, ()), "omit text cap")
      for extra in ("x", "xyz", "😀")),
    *((f"hidden-{index}", (ADDRESS, f"pre{control}post"), (ADDRESS, "prepost", ()), "retain hidden text")
      for index, control in enumerate(("\x00", "\x7f", "\u200b", "\u2028", "\u2029", "\ufeff"))),
    *((f"evidence-count-{count}", (ADDRESS, json.dumps({"summary": "ok", "evidence": ["item"] * count})),
       (ADDRESS, "ok", ("item",) * 10), "omit evidence count cap") for count in (11, 12, 20)),
    *((f"evidence-type-{index}", (ADDRESS, json.dumps({"summary": "ok", "evidence": [value, "keep"]})),
       (ADDRESS, "ok", ("keep",)), "coerce evidence values") for index, value in enumerate((7, None, {}, [], True))),
    ("evidence-utf16-edge", (ADDRESS, json.dumps({"summary": "ok", "evidence": ["x" * 499 + "😀"]})),
     (ADDRESS, "ok", ("x" * 499,)), "omit text cap"),
), result_projection, gap=850)


def build_note(state, action, fault):
    label, turns, reason, inbound, model_text = state
    if label not in ("sent", "blocked", "silent", "guard") and fault != "keep unknown action":
        label = "silent"
    safe_turns = min(2**53 - 1, max(0, int(turns))) if fault != "skip turn clamp" else turns
    blocked_reason = reason if label == "blocked" or fault == "expose nonblocked reason" else None
    record = (label, safe_turns, blocked_reason)
    return (*record, inbound, model_text) if fault == "retain message content" else record


register(NOTES, "member-owner-note-projection", (
    "export function buildOwnerNote(", "const input = normalizeOwnerNoteInput(rawInput);",
    'block_reason: input.action === "blocked" ? (input.blockReason ?? null) : null,',
    "Math.min(Number.MAX_SAFE_INTEGER, Math.max(0, Math.floor(value)))",
    'if (typeof note.action !== "string" || !OWNER_NOTE_ACTIONS.includes(note.action)) note.action = "silent";',
), (
    *((f"{label}-private-reason", (label, 2, "reason", "inbound", "result"), (label, 2, None), "expose nonblocked reason")
      for label in ("sent", "silent", "guard")),
    *((f"{label}-private-content", (label, 2, None, "inbound", "result"), (label, 2, None), "retain message content")
      for label in ("sent", "silent", "guard", "blocked")),
    *((f"unknown-{index}", (label, 0, None, "", ""), ("silent", 0, None), "keep unknown action")
      for index, label in enumerate(("", "unknown", "Sent", None, 0))),
    *((f"turn-{index}", ("blocked", turns, "reason", "", ""), ("blocked", expected, "reason"), "skip turn clamp")
      for index, (turns, expected) in enumerate(((-1, 0), (-10, 0), (1.5, 1), (2.9, 2), (2**53, 2**53 - 1)))),
), build_note, gap=1100)


def owner_note_valid(state, action, fault):
    name, turns, label, reason = state
    if (not isinstance(name, str) or not 1 <= js_length(name) <= 128 or has_control(name)) and fault != "skip name validation":
        return False
    if (type(turns) is not int or not 0 <= turns <= 2**53 - 1) and fault != "skip turns validation":
        return False
    if label not in ("sent", "blocked", "silent", "guard") and fault != "skip action validation":
        return False
    if reason is None or fault == "skip reason validation":
        return True
    return label == "blocked" and isinstance(reason, str) and 1 <= js_length(reason) <= 160 and not has_control(reason)


register(NOTES_HTTP, "member-owner-notes-read-boundary", (
    "function validOwnerNote(", "if (!boundedVisibleText(note.self_name, OWNER_NOTE_NAME_MAX_CHARS))",
    "if (!Number.isSafeInteger(note.turns_seen)", "!OWNER_NOTE_ACTIONS.has(note.action)",
    'if (note.action === "blocked")', "note.block_reason === null || boundedVisibleText",
    "return note.block_reason === null;",
), (
    (key, state, False, fault) for key, state, fault in (
        ("empty-name", ("", 0, "sent", None), "skip name validation"),
        ("long-name", ("😀" * 65, 0, "sent", None), "skip name validation"),
        ("control-name", ("x\u200b", 0, "sent", None), "skip name validation"),
        ("negative-turn", ("x", -1, "sent", None), "skip turns validation"),
        ("fractional-turn", ("x", 1.1, "sent", None), "skip turns validation"),
        ("large-turn", ("x", 2**53, "sent", None), "skip turns validation"),
        ("unknown-action", ("x", 0, "other", None), "skip action validation"),
        ("blocked-empty-reason", ("x", 0, "blocked", ""), "skip reason validation"),
        ("blocked-long-reason", ("x", 0, "blocked", "r" * 161), "skip reason validation"),
        ("blocked-hidden-reason", ("x", 0, "blocked", "r\u200b"), "skip reason validation"),
        ("reason-on-guard", ("x", 0, "guard", "r"), "skip reason validation"),
        ("reason-on-sent", ("x", 0, "sent", "r"), "skip reason validation"),
    )
), owner_note_valid)


def group_plan(state, action, fault):
    env, hub, peers = state
    if (peers is None or any(not re.fullmatch(r"0x[0-9a-f]{40}", peer) for peer in peers)) and fault != "skip peer validation":
        return "bad peer"
    sources = (("env", env), ("hub", hub))
    if fault == "prefer Hub":
        sources = tuple(reversed(sources))
    for origin, value in sources:
        group = (value or "").strip()
        if not group:
            continue
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/+=_-]{0,127}", group) and fault != "skip group ID validation":
            return "bad group"
        return origin, group
    if peers:
        return "none" if fault == "discard available peers" else "create"
    return "create" if fault == "create with no peers" else "none"


register(GROUP, "member-group-plan-precedence", (
    "export function resolveGroupPlan(", "if (!Array.isArray(input.peerAddresses))",
    "if (!isXmtpPeerAddress(peer))", 'const envId = (input.envGroupId || "").trim();',
    "if (envId && !isXmtpGroupId(envId))", 'groupId: envId, source: "env"',
    'const hubId = (input.hubGroupId || "").trim();',
    "if (hubId && !isXmtpGroupId(hubId))", 'groupId: hubId, source: "hub"',
    'if (input.peerAddresses.length > 0) return { action: "create" };',
    'return { action: "none" };',
), (
    *((f"peer-validation-{env or 'noenv'}-{hub or 'nohub'}-{key}", (env, hub, peers), "bad peer", "skip peer validation")
      for env, hub in product((None, "env-id"), (None, "hub-id"))
      for key, peers in (("missing", None), ("short", ("0xa",)), ("nonhex", (ADDRESS, "0x" + "z" * 40)))),
    *((f"invalid-{origin}-{key}", (value, None, ()) if origin == "env" else (None, value, ()), "bad group", "skip group ID validation")
      for origin in ("env", "hub")
      for key, value in (("dot", ".abc"), ("slash", "/abc"), ("whitespace", "foo bar"), ("long", "a" * 129), ("unicode", "房间"))),
    *((f"env-wins-{key}", (" env-id ", hub, peers), ("env", "env-id"), "prefer Hub")
      for key, hub, peers in (("valid-empty", "hub-id", ()), ("valid-peers", "hub-id", (ADDRESS,)), ("invalid", "/", ()))),
    ("create-from-peers", (None, None, (ADDRESS,)), "create", "discard available peers"),
    ("create-when-ids-blank", (" ", " ", (ADDRESS,)), "create", "discard available peers"),
    ("no-peers", (None, None, ()), "none", "create with no peers"),
    ("no-peers-with-blank-ids", (" ", " ", ()), "none", "create with no peers"),
), group_plan)


def run_checks(*, mutate=False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
