"""Finite keyboard, focus, and display models for Wave 170C (#500).

Focus uses stable IDs rather than DOM indexes. The modeled browser events
distinguish a confirmation container from its native child buttons. Count
and copy cases cover the inputs owned by each renderer.
"""

from collections import defaultdict
from dataclasses import dataclass, replace
from functools import partial

from model67util import SourceCase, TransitionCase

MODEL = "wave174a-frontend170c-triage-focus-plainstatus-boundary"

APPROVALS = "frontend/src/pages/ApprovalsPage.tsx"
HOME = "frontend/src/pages/HomePage.tsx"
STATUS = "frontend/src/components/home/plainStatus.ts"
SEARCH = "frontend/src/components/home/roomSearch.ts"
ATTENTION = "frontend/src/components/home/HomeAttention.tsx"
SIDEBAR = "frontend/src/components/layout/ShellSidebar.tsx"
SHELL = "frontend/src/components/layout/AppShell.tsx"
CENTER = "frontend/src/hooks/useApprovalCenter.ts"


def scenario(name, path, fragments, initial, actions, expected, transition, mutation):
    source = SourceCase(name, f"{name}: observed outcome is {expected!r}", mutation, fragments, gap=2400)
    return TransitionCase(path, source, initial, actions, partial(transition, mutation=mutation), expected)


@dataclass(frozen=True)
class ApprovalFocus:
    visible: tuple[str, ...] = ("a", "b", "c")
    focused: str | None = "a"
    queued: tuple[str, ...] = ()
    mode: str = "browse"
    target: str = "card"
    blocked_by: str = ""
    effect: str = ""


def rotated(choices, current, direction, mutation):
    if not choices:
        return current
    if current not in choices:
        return choices[-1 if direction < 0 and mutation != "default-first" else 0]
    index = choices.index(current) + direction
    if mutation == "clamp":
        index = min(max(index, 0), len(choices) - 1)
    return choices[index % len(choices)]


def schedule(state, decision, mutation):
    current = state.focused
    if current not in state.visible or (current in state.queued and mutation != "queue-twice"):
        return state
    index = state.visible.index(current)
    candidates = state.visible[index + 1:] + state.visible[:index]
    if mutation == "no-wrap":
        candidates = state.visible[index + 1:]
    next_id = next((item for item in candidates if item not in state.queued or mutation == "allow-queued"), None)
    return replace(state, queued=(*state.queued, current), focused=next_id or current,
                   mode="browse", effect=decision)


def approval_key(state, key, broken, *, mutation):
    mutant = mutation if broken else ""
    if key == "expire queue receipts":
        visible = tuple(item for item in state.visible if item not in state.queued)
        if mutant == "keep-stale-focus":
            return replace(state, visible=visible)
        focused = state.focused if state.focused in visible else next(iter(visible), None)
        return replace(state, visible=visible, focused=focused, mode="browse",
                       effect="focus empty state" if not visible else "focus surviving card")
    if state.blocked_by and state.blocked_by != mutant:
        return state
    if key in ("j", "k", "ArrowDown", "ArrowUp"):
        if state.mode == "confirm-reject" and mutant != "move-in-confirmation":
            return state
        selectable = tuple(item for item in state.visible if item not in state.queued or mutant == "allow-queued")
        direction = 1 if key in ("j", "ArrowDown") else -1
        return replace(state, focused=rotated(selectable, state.focused, direction, mutant))
    if key in ("1", "2") and (state.mode == "browse" or mutant == "decision-in-confirmation"):
        return schedule(state, "approve" if key == "1" else "reject", mutant)
    if key == "r" and state.mode == "browse":
        return replace(state, mode="confirm-reject")
    if key == "Enter" and state.mode == "confirm-reject":
        if state.target == "cancel" and mutant != "intercept-child-enter":
            return replace(state, mode="browse", effect="cancel")
        if state.target == "confirm" and mutant != "intercept-child-enter":
            return schedule(state, "native reject click", mutant)
        if state.target in ("group", "confirm", "cancel"):
            return schedule(state, "group rejects", mutant)
    if key == "repeat Enter" and state.mode == "confirm-reject" and mutant == "repeat-group-enter":
        return schedule(state, "group rejects", mutant)
    if key == "Escape" and state.mode == "confirm-reject" and mutant != "ignore-escape":
        return replace(state, mode="browse", effect="cancel")
    return state


APPROVAL_GUARDS = (
    ("ime", "event.isComposing"),
    ("ime-229", "event.keyCode === 229"),
    ("editable", "isEditableShortcutTarget(event.target)"),
    ("modal", "hasOpenModalLayer()"),
    ("meta", "event.metaKey"),
    ("control", "event.ctrlKey"),
    ("alt", "event.altKey"),
    ("button", "if (isInteractiveApprovalTarget(event.target)) return;"),
    ("repeat", 'if (event.repeat && ["a", "r", "1", "2"].includes(key))'),
)

APPROVAL_MOVE = 'function moveTriage(delta: -1 | 1)'
APPROVAL_CYCLE = "(currentIndex + delta + selectableItems.length) % selectableItems.length"
APPROVAL_SHORTCUT = 'if (triage.mode === "browse" && current) handleDecide(current, key === "1" ? "approve" : "reject");'
REJECT_TARGET = "if (event.target !== event.currentTarget) return;"


def approval_cases():
    for blocked_by, guard in APPROVAL_GUARDS:
        for key in ("1", "2"):
            state = ApprovalFocus(blocked_by=blocked_by)
            yield scenario(f"approval-{blocked_by}-blocks-{key}", APPROVALS,
                           ("function handleKeyDown(event: KeyboardEvent)", guard, APPROVAL_SHORTCUT),
                           state, (key,), state, approval_key, blocked_by)
    for key in ("1", "2"):
        state = ApprovalFocus(mode="confirm-reject")
        yield scenario(f"approval-confirmation-blocks-{key}", APPROVALS,
                       ('} else if (key === "1" || key === "2") {', APPROVAL_SHORTCUT),
                       state, (key,), state, approval_key, "decision-in-confirmation")
    for key, current, expected in (
        ("j", "c", "a"), ("ArrowDown", "c", "a"), ("k", "a", "c"), ("ArrowUp", "a", "c"),
    ):
        yield scenario(f"approval-{key.lower()}-wraps", APPROVALS, (APPROVAL_MOVE, APPROVAL_CYCLE),
                       ApprovalFocus(focused=current), (key,), ApprovalFocus(focused=expected),
                       approval_key, "clamp")
    state = ApprovalFocus(focused=None)
    yield scenario("approval-backward-without-focus-starts-at-end", APPROVALS,
                   (APPROVAL_MOVE, ": delta === 1 ? 0 : selectableItems.length - 1;"),
                   state, ("k",), replace(state, focused="c"), approval_key, "default-first")
    state = ApprovalFocus(queued=("b",))
    yield scenario("approval-navigation-skips-queued-item", APPROVALS,
                   ("const selectableItems = useMemo", "!decisionQueue.entries[item.id]", APPROVAL_MOVE),
                   state, ("j",), replace(state, focused="c"), approval_key, "allow-queued")
    state = ApprovalFocus(focused="b", queued=("c",))
    yield scenario("approval-advance-skips-queued-candidate", APPROVALS,
                   ("function moveToNextActionableAfter", "...filteredItems.slice(currentIndex + 1),",
                    "candidates.find((item) => !decisionQueue.entries[item.id])"),
                   state, ("1",), replace(state, focused="a", queued=("c", "b"), effect="approve"),
                   approval_key, "allow-queued")
    state = ApprovalFocus(focused="c")
    yield scenario("approval-advance-searches-before-current", APPROVALS,
                   ("function moveToNextActionableAfter", "...filteredItems.slice(0, currentIndex),", "focusApprovalCard(next.id);"),
                   state, ("2",), replace(state, focused="a", queued=("c",), effect="reject"),
                   approval_key, "no-wrap")
    state = ApprovalFocus(visible=("a",))
    yield scenario("approval-last-decision-retains-receipt-then-focuses-empty-state", APPROVALS,
                   ('document.querySelector<HTMLElement>(".approvals-empty")?.focus', "function handleDecide(",
                    "function moveToNextActionableAfter",
                    "setTriage({ mode: \"browse\", itemId });"),
                   state, (("1", "2"), "expire queue receipts"),
                   replace(state, visible=(), focused=None, queued=("a",), effect="focus empty state"),
                   approval_key, "keep-stale-focus")
    state = ApprovalFocus(queued=("a",))
    yield scenario("approval-scheduling-failure-does-not-advance-focus", APPROVALS,
                   ("if (!decisionQueue.schedule(item, action)) return;", "moveToNextActionableAfter(item.id);"),
                   state, ("1",), state, approval_key, "queue-twice")
    state = ApprovalFocus(mode="confirm-reject")
    yield scenario("approval-confirmation-owns-navigation", APPROVALS,
                   ('if (triage.mode === "confirm-reject" && (key === "j"', "swallow(event);", "return;"),
                   state, ("j",), state, approval_key, "move-in-confirmation")
    for target, expected in (("cancel", "cancel"), ("confirm", "native reject click")):
        state = ApprovalFocus(target=target)
        finish = replace(state, effect=expected, mode="browse")
        if target == "confirm":
            finish = replace(finish, queued=("a",), focused="b")
        yield scenario(f"approval-confirmation-{target}-button-owns-enter", APPROVALS,
                       ('if (event.key === "Enter")', REJECT_TARGET,
                        "onCancelReject(item)}>取消" if target == "cancel" else "onConfirmReject(item)}>确认拒绝"),
                       state, ("r", "Enter"), finish, approval_key, "intercept-child-enter")
    state = ApprovalFocus(target="group")
    yield scenario("approval-confirmation-repeated-enter-does-not-queue", APPROVALS,
                   (REJECT_TARGET, "if (!event.repeat) onConfirmReject(item);"),
                   state, ("r", "repeat Enter"), replace(state, mode="confirm-reject"),
                   approval_key, "repeat-group-enter")
    yield scenario("approval-confirmation-escape-cancels", APPROVALS,
                   ('} else if (event.key === "Escape")', "event.stopPropagation();", "onCancelReject(item);"),
                   state, ("r", "Escape"), replace(state, effect="cancel"), approval_key, "ignore-escape")


@dataclass(frozen=True)
class RoomFocus:
    rooms: tuple[str, ...] = ("one", "two", "three")
    highlighted: str | None = "two"
    focused_room: str | None = None
    attention: bool = False
    blocked_by: str = ""
    opened: str | None = None
    handled: bool = False


def room_key(state, key, broken, *, mutation):
    mutant = mutation if broken else ""
    if key == "filter":
        remaining = tuple(room for room in state.rooms if room != "two")
        current = state.highlighted
        if current not in remaining and mutant != "leave-filtered-highlight":
            current = None
        return replace(state, rooms=remaining, highlighted=current)
    if state.blocked_by and state.blocked_by != mutant:
        return state
    if key == "Enter":
        if state.highlighted in state.rooms:
            opened = state.highlighted
        elif state.highlighted is None and state.attention:
            opened = "attention"
        elif state.rooms and mutant != "require-highlight":
            opened = state.rooms[0]
        else:
            return state
        return replace(state, opened=opened, handled=True)
    if key in ("ArrowDown", "ArrowUp") and not state.rooms:
        return replace(state, handled=True) if mutant == "swallow-empty-arrow" else state
    if key in ("j", "k") and state.focused_room is None and state.highlighted is None and state.attention:
        return replace(state, highlighted=state.rooms[0] if mutant == "skip-attention" else None, handled=True)
    current = state.focused_room or state.highlighted
    if mutant == "ignore-focused-card":
        current = state.highlighted
    direction = 1 if key in ("j", "ArrowDown") else -1
    next_room = rotated(state.rooms, current, direction, mutant)
    return replace(state, highlighted=next_room, focused_room=next_room, handled=True)


ROOM_MOVE = "function moveRoomHighlight(delta: 1 | -1, currentRoomId = highlightedRoomId)"
ROOM_GUARDS = (
    ("composition", "event.isComposing"),
    ("legacy-ime", "event.keyCode === 229"),
    ("editable", "isEditableShortcutTarget(event.target)"),
    ("dialog", "homeDialogIsOpen()"),
    ("meta", "event.metaKey"),
    ("ctrl", "event.ctrlKey"),
    ("alt", "event.altKey"),
)


def room_cases():
    for blocker, guard in ROOM_GUARDS:
        for key in ("j", "k", "Enter"):
            dispatch = 'if (key === "enter")' if key == "Enter" else 'if (key === "j" || key === "k")'
            state = RoomFocus(blocked_by=blocker)
            yield scenario(f"home-{blocker}-preserves-{key.lower()}", HOME,
                           ("function handleKeyDown(event: KeyboardEvent)", guard, dispatch),
                           state, (key,), state, room_key, blocker)
    for key in ("j", "ArrowDown"):
        state = RoomFocus(focused_room="three")
        yield scenario(f"home-{key.lower()}-starts-from-focused-room", HOME,
                       (ROOM_MOVE, "filteredRooms.findIndex((room) => room.id === currentRoomId)",
                        "const focusedRoomId = event.target instanceof HTMLElement", 'if (key === "enter")',
                        "moveRoomHighlight(delta, focusedRoomId)" if key == "j" else 'moveRoomHighlight(key === "arrowdown" ? 1 : -1, focusedRoomId)'),
                       state, (key,), replace(state, highlighted="one", focused_room="one", handled=True),
                       room_key, "ignore-focused-card")
    state = RoomFocus()
    yield scenario("home-filter-clears-removed-highlight", HOME,
                   ("setHighlightedRoomId((current) => (", "current && filteredRooms.some((room) => room.id === current) ? current : null"),
                   state, ("filter",), replace(state, rooms=("one", "three"), highlighted=None),
                   room_key, "leave-filtered-highlight")
    yield scenario("home-enter-after-filter-opens-first-visible-room", HOME,
                   ("function openRoomFromKeyboard()", "?? filteredRooms[0];",
                    'if (key === "enter")', 'if (key === "j" || key === "k")',
                    "current && filteredRooms.some((room) => room.id === current) ? current : null"),
                   state, ("filter", "Enter"),
                   replace(state, rooms=("one", "three"), highlighted=None, opened="one", handled=True),
                   room_key, "require-highlight")
    state = RoomFocus(blocked_by="interactive-enter")
    yield scenario("home-enter-belongs-to-focused-interactive-target", HOME,
                   ('if (key === "enter")', "if (interactiveEnterTarget(event.target)) return;"),
                   state, ("Enter",), state, room_key, "interactive-enter")
    state = RoomFocus(rooms=(), highlighted=None)
    yield scenario("home-empty-room-list-does-not-consume-arrow", HOME,
                   ('if (key === "arrowdown" || key === "arrowup")', "if (filteredRooms.length === 0) return;"),
                   state, ("ArrowDown",), state, room_key, "swallow-empty-arrow")
    state = RoomFocus(highlighted=None, attention=True)
    yield scenario("home-j-navigates-attention-before-a-room-is-highlighted", HOME,
                   ('if (key === "j" || key === "k")', "if (focusedRoomId || highlightedRoomId || activeAttentionItems.length === 0)",
                    "else moveAttentionHighlight(delta);"),
                   state, ("j",), replace(state, handled=True), room_key, "skip-attention")


STATUS_LABELS = {
    "decide": "等你拍板",
    "review": "已完成",
    "working": "正在处理",
    "idle": "空闲",
}


def plain_status(value, _, broken, *, mutation):
    kind, count = value
    normalized = "decide" if kind == "blocked" and not (broken and mutation == "raw-kind") else kind
    label = kind if broken and mutation == "raw-label" else STATUS_LABELS.get(normalized)
    return normalized, label, 0 if normalized == "idle" and not (broken and mutation == "idle-count") else count


def search_status(value, query, broken, *, mutation):
    kind, source = value
    kind = {"needs_review": "review", "blocked": "decide"}.get(kind, kind)
    phrases = {
        "review": ("刚刚完成", "等你验收", "验收", "待处理", "review", "needs review"),
        "working": ("正在干活", "干活中", "干活", "working"),
        "idle": ("空闲待命", "空闲", "idle"),
        "decide": ("等你拍板", "待审批", "approval"),
    }[kind]
    if kind in ("review", "working") and not (broken and mutation == "drop-shared-label"):
        phrases = (STATUS_LABELS[kind], *phrases)
    if broken and mutation == "drop-state-phrases" and source == "seat":
        phrases = ()
    if broken and mutation == "drop-legacy-phrases":
        phrases = (STATUS_LABELS[kind],)
    return any(query.strip().lower() in phrase.lower() for phrase in phrases)


def triage_dot(value, _, broken, *, mutation):
    waiting, working, completed = value
    if waiting == working == completed == 0 and not (broken and mutation == "render-empty"):
        return None
    return ("working" if working or broken and mutation == "always-working" else "idle",
            "正在干活" if broken and mutation == "obsolete-label" else STATUS_LABELS["working"],
            min(working, 2) if broken and mutation == "count-preview" else working)


def status_cases():
    for kind in ("decide", "blocked", "review", "working", "idle"):
        normalized = "decide" if kind == "blocked" else kind
        yield scenario(f"plain-status-label-for-{kind}", STATUS,
                       (f'case "{kind}":', f"label: HOME_STATUS_LABELS.{normalized},"),
                       (kind, 3), ("render room status",), (normalized, STATUS_LABELS[normalized], 0 if kind == "idle" else 3),
                       plain_status, "raw-kind" if kind == "blocked" else "raw-label")
    yield scenario("plain-idle-count-is-zero", STATUS, ('case "idle":', "label: HOME_STATUS_LABELS.idle,", "count: 0,"),
                   ("idle", 3), ("render room status",), ("idle", "空闲", 0), plain_status, "idle-count")
    for kind, seat_kind, legacy in (("review", "needs_review", "刚刚完成"), ("working", "working", "正在干活")):
        yield scenario(f"search-{kind}-accepts-visible-label", SEARCH,
                       ("function attentionStatusPhrases", f'case "{kind}":', f"return [HOME_STATUS_LABELS.{kind},"),
                       (kind, "attention"), (STATUS_LABELS[kind],), True, search_status, "drop-shared-label")
        yield scenario(f"search-{kind}-retains-legacy-label", SEARCH,
                       (f"return [HOME_STATUS_LABELS.{kind},", f'"{legacy}"'),
                       (kind, "attention"), (legacy,), True, search_status, "drop-legacy-phrases")
        yield scenario(f"search-seat-{seat_kind}-reuses-status-phrases", SEARCH,
                       ("function workStatePhrases", f'case "{seat_kind}":', f'return attentionStatusPhrases("{kind}");'),
                       (seat_kind, "seat"), (STATUS_LABELS[kind],), True, search_status, "drop-state-phrases")
    for name, value, expected, mutation, fragments in (
        ("empty-pulse-is-absent", (0, 0, 0), None, "render-empty",
         ("export function HomeTriagePulse", "if (waitingCount === 0 && workingItems.length === 0 && completedItems.length === 0) return null;")),
        ("empty-working-lane-uses-idle-dot", (1, 0, 0), ("idle", "正在处理", 0), "always-working",
         ('aria-label="正在处理的助手"', 'kind={workingItems.length ? "working" : "idle"}')),
        ("working-lane-uses-shared-label", (0, 1, 0), ("working", "正在处理", 1), "obsolete-label",
         ('kind={workingItems.length ? "working" : "idle"}', "{HOME_STATUS_LABELS.working}")),
        ("working-count-includes-items-outside-preview", (0, 3, 0), ("working", "正在处理", 3), "count-preview",
         ("{HOME_STATUS_LABELS.working}", "<strong>{workingItems.length}</strong>", "workingItems.slice(0, 2)")),
    ):
        yield scenario(name, ATTENTION, fragments, value, ("render triage pulse",), expected, triage_dot, mutation)


def pending_count(value, _, broken, *, mutation):
    rooms, current, hint = value
    mutant = mutation if broken else ""
    counts = {
        room: sum(
            (status == "pending" or mutant == "include-terminal")
            and (kind in ("human", "agent") or mutant == "include-other-kind")
            for status, kind in items
        )
        for room, owned, items in rooms
        if owned or mutant == "include-unowned"
    }
    total = sum(counts.values())
    if current and hint is not None:
        if mutant == "add-override":
            return total + hint
        return max(0, total - counts.get(current, 0) + hint)
    return total


def badge(value, _, broken, *, mutation):
    pending, unread, layout = value
    count = unread if layout == "room" else pending
    if broken and mutation == "use-other-count":
        count = pending if layout == "room" else unread
    if count <= 0:
        return "0" if broken and mutation == "show-zero" else None
    if layout != "desktop" and count > 99 and not (broken and mutation == "omit-cap"):
        return "99+"
    return str(count)


def count_cases():
    rooms = (
        ("a", True, (("pending", "human"), ("pending", "agent"), ("accepted", "human"), ("pending", "share"))),
        ("b", True, (("pending", "human"),)),
        ("c", False, (("pending", "agent"),)),
    )
    for name, current, hint, expected, mutation, fragments in (
        ("pending-only-counts-visible-requests", None, None, 3, "include-terminal",
         ("const groups: ApprovalCenterGroup[] = ownedRooms.map", "row.status === \"pending\"")),
        ("pending-count-filters-other-request-kinds", None, None, 3, "include-other-kind",
         ("const countByRoom = new Map(ownedRooms.map", "row.status === \"pending\" && isApprovalRequestKind(row.kind)")),
        ("pending-count-is-limited-to-owned-rooms", None, None, 3, "include-unowned",
         ("const ownedRooms = rooms.filter((room) => Boolean(userId && room.created_by === userId));",
          "const countByRoom = new Map(ownedRooms.map")),
        ("pending-room-hint-replaces-fetched-count", "a", 4, 5, "add-override",
         ("const totalCount = currentRoomId && currentRoomPendingCount !== undefined", "fetchedCount - (countByRoom.get(currentRoomId) ?? 0) + currentRoomPendingCount")),
        ("zero-pending-room-hint-is-an-override", "a", 0, 1, "add-override",
         ("const fetchedCount = [...countByRoom.values()].reduce", "Math.max(0, fetchedCount -")),
    ):
        yield scenario(name, CENTER, fragments, (rooms, current, hint), ("derive approval count",),
                       expected, pending_count, mutation)
    for name, path, value, expected, mutation, fragments in (
        ("desktop-approval-badge-uses-center-count", SHELL, (2, 5, "desktop"), "2", "use-other-count",
         ('title="等你处理"', "count > 0 && <b className=", "{count}</b>")),
        ("zero-approval-count-hides-desktop-badge", SHELL, (0, 5, "desktop"), None, "show-zero",
         ('title="等你处理"', 'count > 0 && <b className="app-nav-badge"')),
        ("mobile-approval-badge-caps-visible-copy", SHELL, (100, 2, "mobile"), "99+", "omit-cap",
         ('count > 0 && <span className="app-nav-badge"', 'count > 99 ? "99+" : count')),
        ("room-unread-remains-independent-of-pending", SIDEBAR, (4, 2, "room"), "2", "use-other-count",
         ("rooms.map(({ room, status, pinned, unread })", "unread > 0 && <span aria-label=")),
        ("room-unread-hides-zero", SIDEBAR, (4, 0, "room"), None, "show-zero",
         ("<span>{badge.pillLabel}</span>", "unread > 0 && <span aria-label=")),
        ("room-unread-caps-visible-number", SIDEBAR, (1, 100, "room"), "99+", "omit-cap",
         ("unread > 0 && <span aria-label=", 'unread > 99 ? "99+" : unread')),
    ):
        yield scenario(name, path, fragments, value, ("render count badge",), expected, badge, mutation)


CASES = (*approval_cases(), *room_cases(), *status_cases(), *count_cases())
SOURCE_CASES = defaultdict(list)
for case in CASES:
    SOURCE_CASES[case.path].append(case.source)


def run_checks(*, mutate: bool = False):
    return [case.run(MODEL, mutate=mutate) for case in CASES]
