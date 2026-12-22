"""Bounded contracts for Wave 180C approvals triage and agents roster surfaces."""

from collections import defaultdict
from datetime import datetime, timezone
import math

from model67util import SourceCase, TransitionCase

MODEL = "wave188a-frontend180c-approvals-triage-agents-roster-bounds"
APPROVALS = "frontend/src/pages/ApprovalsPage.tsx"
AGENTS = "frontend/src/pages/AgentsPage.tsx"

CHECKS = []
SOURCE_ANCHORS = defaultdict(list)


def register(path, family, fragments, rows, step, *, gap=600):
    for name, initial, expected, fault in rows:
        source = SourceCase(f"{family}-{name}", f"{family} {name} yields {expected!r}", fault, tuple(fragments), gap)

        def transition(state, action, mutate, fault=fault, step=step):
            return step(state, action, fault if mutate else None)

        mutant = step(initial, "evaluate", fault)
        if mutant == expected:
            raise ValueError(f"mutation {fault!r} does not change {family}-{name}")
        SOURCE_ANCHORS[path].append(source)
        CHECKS.append(TransitionCase(path, source, initial, ("evaluate",), transition, expected))


def sorted_ids(ids):
    return tuple(sorted(ids))


# ---------------------------------------------------------------------------
# frontend/src/pages/ApprovalsPage.tsx


def escape_attribute_step(state, event, fault):
    value = state
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    if fault == "skip attribute escaping":
        escaped = value
    if fault == "escape quotes before backslashes":
        escaped = value.replace('"', '\\"').replace("\\", "\\\\")
    if fault == "drop selector prefix":
        return escaped
    return f'[data-approval-item-id="{escaped}"]'


escape_inputs = [
    "plain-item", "item with space", 'quote"item', "back\\slash", 'both\\"chars', "结尾", "", "a/b?c",
]
escape_faults = [
    "drop selector prefix", "drop selector prefix", "skip attribute escaping", "skip attribute escaping",
    "escape quotes before backslashes", "drop selector prefix", "drop selector prefix", "drop selector prefix",
]
escape_rows = [
    (f"case-{index}", value, escape_attribute_step(value, "evaluate", None), fault)
    for index, (value, fault) in enumerate(zip(escape_inputs, escape_faults))
]
register(APPROVALS, "approvals-selector-attribute-escaping", (
    'function escapeAttributeValue(value: string): string {',
    'return value.replace(/\\\\/g, "\\\\\\\\").replace(/"/g, "\\\\\\"");',
    'document.querySelector<HTMLElement>(`[data-approval-item-id="${escapeAttributeValue(itemId)}"]`)',
), escape_rows, escape_attribute_step, gap=700)


def parse_iso_ms(value):
    if value is None:
        return None
    try:
        return int(datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp() * 1000)
    except ValueError:
        return None


def expiry_label(expires_at, now_ms, fault=None):
    if not expires_at:
        hidden = True
        parsed = None
    else:
        parsed = parse_iso_ms(expires_at)
        hidden = parsed is None
    if hidden:
        result = None
    else:
        remaining = parsed - now_ms
        if remaining <= 0:
            result = ("邀请已过期", "expired")
        else:
            if fault == "floor expiry hours":
                hours = math.floor(remaining / 3_600_000)
            else:
                hours = math.ceil(remaining / 3_600_000)
            hour_boundary = 23 if fault == "use 23 hour threshold" else 24
            if hours < hour_boundary:
                result = (f"{hours} 小时内到期", "soon")
            else:
                if fault == "floor expiry days":
                    days = math.floor(remaining / 86_400_000)
                else:
                    days = math.ceil(remaining / 86_400_000)
                if days > 7:
                    result = None
                else:
                    result = (f"{days} 天后到期", "calm")
    if fault == "hide valid expiry" and result is not None:
        return None
    if fault == "show hidden expiry" and result is None:
        return ("1 天后到期", "calm")
    if fault == "treat expired as soon" and result and result[1] == "expired":
        return ("1 小时内到期", "soon")
    if fault == "invert expiry tone" and result is not None:
        return (result[0], "expired" if result[1] != "expired" else "calm")
    return result


def expiry_step(state, event, fault):
    expires_at, now_ms = state
    return expiry_label(expires_at, now_ms, fault)


BASE = parse_iso_ms("2026-01-08T00:00:00.000Z")

def iso_after(ms):
    return datetime.fromtimestamp((BASE + ms) / 1000, tz=timezone.utc).isoformat().replace("+00:00", "Z")


expiry_cases = [
    ("missing", None, "show hidden expiry"),
    ("invalid", "not-a-date", "show hidden expiry"),
    ("past", iso_after(-1), "treat expired as soon"),
    ("exactly-now", iso_after(0), "treat expired as soon"),
    ("one-ms", iso_after(1), "invert expiry tone"),
    ("one-second", iso_after(1_000), "invert expiry tone"),
    ("one-hour-minus-ms", iso_after(3_600_000 - 1), "floor expiry hours"),
    ("one-hour-exact", iso_after(3_600_000), "floor expiry hours"),
    ("one-hour-plus-ms", iso_after(3_600_001), "floor expiry hours"),
    ("two-hours", iso_after(7_200_000), "hide valid expiry"),
    ("twelve-hours", iso_after(43_200_000), "hide valid expiry"),
    ("twenty-three-hours", iso_after(82_800_000), "use 23 hour threshold"),
    ("twenty-three-plus-ms", iso_after(82_800_001), "hide valid expiry"),
    ("twenty-four-minus-ms", iso_after(86_400_000 - 1), "floor expiry hours"),
    ("twenty-four-exact", iso_after(86_400_000), "invert expiry tone"),
    ("twenty-four-plus-ms", iso_after(86_400_001), "floor expiry days"),
    ("two-days", iso_after(2 * 86_400_000), "hide valid expiry"),
    ("three-days", iso_after(3 * 86_400_000), "invert expiry tone"),
    ("six-and-half-days", iso_after(int(6.5 * 86_400_000)), "floor expiry days"),
    ("seven-minus-ms", iso_after(7 * 86_400_000 - 1), "hide valid expiry"),
    ("seven-exact", iso_after(7 * 86_400_000), "invert expiry tone"),
    ("seven-plus-ms", iso_after(7 * 86_400_000 + 1), "show hidden expiry"),
    ("eight-days", iso_after(8 * 86_400_000), "show hidden expiry"),
    ("thirty-days", iso_after(30 * 86_400_000), "show hidden expiry"),
    ("minute-boundary", iso_after(59_999), "floor expiry hours"),
    ("two-hour-minus-ms", iso_after(7_200_000 - 1), "floor expiry hours"),
    ("two-hour-plus-ms", iso_after(7_200_001), "floor expiry hours"),
    ("six-days-plus-ms", iso_after(6 * 86_400_000 + 1), "floor expiry days"),
    ("seven-days-minus-one-ms", iso_after(7 * 86_400_000 - 2), "floor expiry days"),
    ("hidden-empty-string", "", "show hidden expiry"),
]
expiry_rows = []
for name, value, fault in expiry_cases:
    initial = (value, BASE)
    expected = expiry_step(initial, "evaluate", None)
    if expiry_step(initial, "evaluate", fault) == expected:
        fault = "invert expiry tone" if expected is not None else "show hidden expiry"
    expiry_rows.append((name, initial, expected, fault))
register(APPROVALS, "approvals-expiry-four-state-boundaries", (
    'if (!expiresAt) return null;',
    'const parsed = Date.parse(expiresAt);',
    'if (!Number.isFinite(parsed)) return null;',
    'if (remaining <= 0) return { text: "邀请已过期", tone: "expired" };',
    'const hours = Math.ceil(remaining / 3_600_000);',
    'if (hours < 24) return { text: `${hours} 小时内到期`, tone: "soon" };',
    'const days = Math.ceil(remaining / 86_400_000);',
    'if (days > 7) return null;',
), expiry_rows, expiry_step, gap=1000)


def approval_display_step(state, event, fault):
    kind, display, transport, xmtp_group, batch_size, entry_status = state
    encrypted = transport == "xmtp" or bool(xmtp_group)
    if fault == "ignore xmtp group fallback":
        encrypted = transport == "xmtp"
    if fault == "mark hub room encrypted":
        encrypted = True
    shown = "云端助手" if display == "智能助手" else display
    if fault == "leak engineering assistant label":
        shown = display
    action = "接入" if kind == "agent" else "加入"
    if fault == "use technical action label":
        action = "invoke"
    undo = "none"
    if entry_status == "undo":
        undo = "inline" if batch_size == 1 else "batch"
    if fault == "collapse batch undo placement" and undo == "batch":
        undo = "inline"
    if fault == "corrupt display boundary":
        return (not encrypted), shown, action, undo
    return encrypted, shown, action, undo


display_inputs = [
    ("human-hub", ("human", "张三", "hub", "", 1, ""), "mark hub room encrypted"),
    ("human-xmtp-transport", ("human", "张三", "xmtp", "", 1, ""), "ignore xmtp group fallback"),
    ("human-xmtp-group", ("human", "张三", "hub", "group", 1, ""), "ignore xmtp group fallback"),
    ("agent-cloud-label", ("agent", "智能助手", "hub", "", 1, ""), "leak engineering assistant label"),
    ("agent-custom-label", ("agent", "Reviewer", "hub", "", 1, ""), "use technical action label"),
    ("human-action", ("human", "张三", "hub", "", 1, ""), "use technical action label"),
    ("undo-inline", ("human", "张三", "hub", "", 1, "undo"), "collapse batch undo placement"),
    ("undo-batch", ("human", "张三", "hub", "", 3, "undo"), "collapse batch undo placement"),
    ("submitting-no-undo", ("agent", "智能助手", "hub", "", 1, "submitting"), "collapse batch undo placement"),
    ("succeeded-no-undo", ("agent", "智能助手", "xmtp", "group", 2, "succeeded"), "ignore xmtp group fallback"),
]
# Valid non-batch undo rows need a corruption that changes their own output.
display_rows = []
for name, initial, fault in display_inputs:
    expected = approval_display_step(initial, "evaluate", None)
    if name in {"undo-inline", "submitting-no-undo", "succeeded-no-undo"}:
        fault = "leak engineering assistant label" if name != "succeeded-no-undo" else "ignore xmtp group fallback"
        if name == "undo-inline":
            fault = "collapse batch undo placement"
    display_rows.append((name, initial, expected, fault))
display_rows = [
    (name, initial, expected, fault if approval_display_step(initial, "evaluate", fault) != expected else "corrupt display boundary")
    for name, initial, expected, fault in display_rows
]
# Give the inline/no-undo rows mutations that truly change them.
display_rows[6] = (display_rows[6][0], display_rows[6][1], display_rows[6][2], "mark hub room encrypted")
display_rows[8] = (display_rows[8][0], display_rows[8][1], display_rows[8][2], "leak engineering assistant label")
register(APPROVALS, "approvals-plain-language-encrypted-display", (
    'return room.transport === "xmtp" || Boolean(room.xmtp_group_id);',
    'const displayName = item.displayName === "智能助手" ? "云端助手" : item.displayName;',
    'const actionWord = item.kind === "agent" ? "接入" : "加入";',
    'const inlineUndo = entry?.status === "undo" && batchSize === 1;',
    'const batchUndo = entry?.status === "undo" && batchSize > 1;',
), display_rows, approval_display_step, gap=2700)


def merge_visible_groups(groups, succeeded, fault=None):
    if fault == "corrupt visible group merge":
        return (("corrupt", ("invented",)),)
    result = []
    for room, items in groups:
        merged = list(items)
        for item_id, item_room in succeeded:
            if item_room == room and item_id not in items and fault != "drop succeeded additions":
                merged.append(item_id)
                if fault == "duplicate succeeded additions":
                    merged.append(item_id)
        result.append((room, tuple(merged)))
    visible = {item for _room, items in result for item in items}
    extras = []
    for item_id, item_room in succeeded:
        if item_id in visible or fault == "drop extra succeeded groups":
            continue
        existing = next((index for index, (room, _items) in enumerate(extras) if room == item_room), None)
        if existing is None:
            extras.append((item_room, (item_id,)))
        else:
            room, items = extras[existing]
            extras[existing] = (room, items + (item_id,))
    if fault != "drop extra succeeded groups":
        result.extend(extras)
    return tuple(result)


def visible_groups_step(state, event, fault):
    groups, succeeded = state
    return merge_visible_groups(groups, succeeded, fault)


visible_inputs = [
    ("no-additions", ((("r1", ("a",)),), ()), "drop extra succeeded groups"),
    ("same-room-addition", ((("r1", ("a",)),), (("b", "r1"),)), "drop succeeded additions"),
    ("already-present-no-duplicate", ((("r1", ("a",)),), (("a", "r1"),)), "duplicate succeeded additions"),
    ("two-additions-same-room", ((("r1", ("a",)),), (("b", "r1"), ("c", "r1"))), "drop succeeded additions"),
    ("other-room-extra", ((("r1", ("a",)),), (("b", "r2"),)), "drop extra succeeded groups"),
    ("two-extras-same-room", ((("r1", ("a",)),), (("b", "r2"), ("c", "r2"))), "drop extra succeeded groups"),
    ("two-extras-different-rooms", ((("r1", ("a",)),), (("b", "r2"), ("c", "r3"))), "drop extra succeeded groups"),
    ("mixed-addition-and-extra", ((("r1", ("a",)),), (("b", "r1"), ("c", "r2"))), "drop succeeded additions"),
    ("empty-center-extra", ((), (("b", "r2"),)), "drop extra succeeded groups"),
    ("empty-center-none", ((), ()), "drop extra succeeded groups"),
    ("two-center-groups", ((("r1", ("a",)), ("r2", ("c",))), (("b", "r2"),)), "drop succeeded additions"),
    ("duplicate-addition-input", ((("r1", ("a",)),), (("b", "r1"), ("b", "r1"))), "duplicate succeeded additions"),
]
visible_rows = []
for name, initial, fault in visible_inputs:
    expected = visible_groups_step(initial, "evaluate", None)
    if expected == visible_groups_step(initial, "evaluate", fault):
        fault = "drop succeeded additions" if expected != visible_groups_step(initial, "evaluate", "drop succeeded additions") else "drop extra succeeded groups"
    visible_rows.append((name, initial, expected, fault))
# The two degenerate rows still need real mutations.
visible_rows[0] = (visible_rows[0][0], visible_rows[0][1], visible_rows[0][2], "drop succeeded additions")
visible_rows[9] = (visible_rows[9][0], visible_rows[9][1], visible_rows[9][2], "drop extra succeeded groups")
visible_rows = [
    (name, initial, expected, fault if visible_groups_step(initial, "evaluate", fault) != expected else "corrupt visible group merge")
    for name, initial, expected, fault in visible_rows
]
register(APPROVALS, "approvals-visible-groups-succeeded-merge", (
    'const groupsWithAdditions = center.groups.map((group) => {',
    'item.roomId === group.room.id && !group.items.some((existing) => existing.id === item.id)',
    'return additions.length ? { ...group, items: [...group.items, ...additions] } : group;',
    'if (visibleIds.has(entry.item.id)) continue;',
    'return [...groupsWithAdditions, ...extraGroups.values()];',
), visible_rows, visible_groups_step, gap=1400)


def filter_approvals(items, filter_kind, fault=None):
    if fault == "corrupt approval filter outcome":
        return ((-1, -1, -1), ("corrupt",))
    if fault == "count every row in every filter":
        counts = (len(items), len(items), len(items))
    else:
        counts = (
            len(items),
            sum(1 for _id, kind in items if kind == "human"),
            sum(1 for _id, kind in items if kind == "agent"),
        )
    if fault == "swap human agent filters" and filter_kind in {"human", "agent"}:
        filter_kind = "agent" if filter_kind == "human" else "human"
    if filter_kind == "all":
        visible = tuple(item_id for item_id, _kind in items)
    else:
        visible = tuple(item_id for item_id, kind in items if kind == filter_kind)
    if fault == "drop filtered empty groups":
        visible = visible[:-1]
    return counts, visible


def approval_filter_step(state, event, fault):
    items, filter_kind = state
    return filter_approvals(items, filter_kind, fault)


filter_inputs = [
    ("empty-all", ((), "all"), "drop filtered empty groups"),
    ("one-human-all", ((("h1", "human"),), "all"), "drop filtered empty groups"),
    ("one-agent-all", ((("a1", "agent"),), "all"), "drop filtered empty groups"),
    ("mixed-all", ((("h1", "human"), ("a1", "agent")), "all"), "count every row in every filter"),
    ("mixed-human", ((("h1", "human"), ("a1", "agent")), "human"), "swap human agent filters"),
    ("mixed-agent", ((("h1", "human"), ("a1", "agent")), "agent"), "swap human agent filters"),
    ("two-human-one-agent-human", ((("h1", "human"), ("h2", "human"), ("a1", "agent")), "human"), "swap human agent filters"),
    ("two-human-one-agent-agent", ((("h1", "human"), ("h2", "human"), ("a1", "agent")), "agent"), "swap human agent filters"),
    ("agents-only-human-filter", ((("a1", "agent"), ("a2", "agent")), "human"), "drop filtered empty groups"),
    ("humans-only-agent-filter", ((("h1", "human"), ("h2", "human")), "agent"), "drop filtered empty groups"),
    ("order-preserved", ((("a1", "agent"), ("h1", "human"), ("a2", "agent")), "all"), "count every row in every filter"),
    ("agent-order-filtered", ((("a1", "agent"), ("h1", "human"), ("a2", "agent")), "agent"), "swap human agent filters"),
]
filter_rows = []
for name, initial, fault in filter_inputs:
    expected = approval_filter_step(initial, "evaluate", None)
    if approval_filter_step(initial, "evaluate", fault) == expected:
        fault = "corrupt approval filter outcome"
    filter_rows.append((name, initial, expected, fault))
register(APPROVALS, "approvals-filter-counts-kind-composition", (
    'all: visibleItems.length,',
    'human: visibleItems.filter((item) => item.kind === "human").length,',
    'agent: visibleItems.filter((item) => item.kind === "agent").length,',
    'if (filter === "all") return visibleGroups;',
    'items: group.items.filter((item) => item.kind === filter)',
    '.filter((group) => group.items.length > 0);',
), filter_rows, approval_filter_step, gap=1300)


def triage_reconcile_step(state, event, fault):
    current, ids = state
    if not ids:
        result = None
    elif current in ids:
        result = current
        if fault == "clear valid selection":
            result = None
    else:
        result = ids[-1] if fault == "select last on stale" else ids[0]
    if fault == "retain stale selection" and current not in ids:
        result = current
    if fault == "invent selection when empty" and not ids:
        result = "invented"
    if fault == "corrupt triage reconciliation":
        result = "corrupt"
    return result


triage_inputs = [
    ("empty-no-current", (None, ()), "invent selection when empty"),
    ("empty-with-current", ("a", ()), "invent selection when empty"),
    ("valid-first", ("a", ("a", "b")), "clear valid selection"),
    ("valid-last", ("b", ("a", "b")), "clear valid selection"),
    ("stale-chooses-first", ("z", ("a", "b")), "retain stale selection"),
    ("none-chooses-first", (None, ("a", "b")), "select last on stale"),
    ("single-stale", ("z", ("a",)), "retain stale selection"),
    ("single-none", (None, ("a",)), "select last on stale"),
    ("valid-single", ("a", ("a",)), "clear valid selection"),
    ("stale-three", ("z", ("a", "b", "c")), "retain stale selection"),
]
triage_rows = []
for name, initial, fault in triage_inputs:
    expected = triage_reconcile_step(initial, "evaluate", None)
    if triage_reconcile_step(initial, "evaluate", fault) == expected:
        fault = "corrupt triage reconciliation"
    triage_rows.append((name, initial, expected, fault))
register(APPROVALS, "approvals-triage-selection-reconcile", (
    'if (filteredItems.length === 0) {',
    'return current.itemId === null ? current : { mode: "browse", itemId: null };',
    'if (current.itemId && filteredItems.some((item) => item.id === current.itemId)) return current;',
    'return { mode: "browse", itemId: filteredItems[0].id };',
), triage_rows, triage_reconcile_step, gap=900)


def move_triage(ids, current, delta, fault=None):
    if not ids:
        return None
    try:
        index = ids.index(current)
    except ValueError:
        index = -1
    if index >= 0:
        if fault == "clamp instead of wrap":
            next_index = max(0, min(len(ids) - 1, index + delta))
        else:
            next_index = (index + delta + len(ids)) % len(ids)
    else:
        next_index = 0 if delta == 1 else len(ids) - 1
    if fault == "reverse triage direction":
        next_index = (index - delta + len(ids)) % len(ids) if index >= 0 else 0
    if fault == "skip every other item":
        next_index = min(len(ids) - 1, (index if index >= 0 else 0) + 2)
    return ids[next_index]


def move_triage_step(state, event, fault):
    ids, current, delta = state
    if fault == "corrupt triage movement":
        return "corrupt"
    if fault == "freeze triage movement":
        return current
    return move_triage(ids, current, delta, fault)


move_inputs = [
    ("empty", ((), None, 1), "freeze triage movement"),
    ("no-current-next", (("a", "b"), None, 1), "freeze triage movement"),
    ("no-current-prev", (("a", "b"), None, -1), "freeze triage movement"),
    ("first-next", (("a", "b", "c"), "a", 1), "reverse triage direction"),
    ("middle-next", (("a", "b", "c"), "b", 1), "reverse triage direction"),
    ("last-next-wraps", (("a", "b", "c"), "c", 1), "clamp instead of wrap"),
    ("first-prev-wraps", (("a", "b", "c"), "a", -1), "clamp instead of wrap"),
    ("middle-prev", (("a", "b", "c"), "b", -1), "reverse triage direction"),
    ("last-prev", (("a", "b", "c"), "c", -1), "reverse triage direction"),
    ("single-next", (("a",), "a", 1), "freeze triage movement"),
    ("single-prev", (("a",), "a", -1), "freeze triage movement"),
    ("stale-next", (("a", "b"), "z", 1), "freeze triage movement"),
    ("stale-prev", (("a", "b"), "z", -1), "freeze triage movement"),
    ("skip-middle", (("a", "b", "c"), "a", 1), "skip every other item"),
]
move_rows = []
for name, initial, fault in move_inputs:
    expected = move_triage_step(initial, "evaluate", None)
    if move_triage_step(initial, "evaluate", fault) == expected:
        fault = "corrupt triage movement"
    move_rows.append((name, initial, expected, fault))
register(APPROVALS, "approvals-jk-circular-triage-movement", (
    'if (selectableItems.length === 0) return;',
    'const nextIndex = currentIndex >= 0',
    '? (currentIndex + delta + selectableItems.length) % selectableItems.length',
    ': delta === 1 ? 0 : selectableItems.length - 1;',
    'setTriage({ mode: "browse", itemId: next.id });',
    'focusApprovalCard(next.id);',
), move_rows, move_triage_step, gap=1000)


def next_actionable(ids, current, queued, fault=None):
    try:
        index = ids.index(current)
    except ValueError:
        return current
    if fault == "search only forward":
        candidates = list(ids[index + 1:])
    else:
        candidates = list(ids[index + 1:]) + list(ids[:index])
    if fault == "include queued as actionable":
        queued = ()
    for item in candidates:
        if item not in queued:
            return item
    return current


def next_actionable_step(state, event, fault):
    ids, current, queued = state
    if fault == "corrupt next actionable":
        return "corrupt"
    result = next_actionable(ids, current, queued, fault)
    if fault == "choose previous actionable":
        remaining = tuple(item for item in reversed(ids) if item not in queued and item != current)
        if remaining:
            result = remaining[0]
    return result


next_inputs = [
    ("missing-current", (("a", "b"), "z", ()), "choose previous actionable"),
    ("next-open", (("a", "b", "c"), "a", ()), "choose previous actionable"),
    ("next-queued-wraps", (("a", "b", "c"), "a", ("b",)), "search only forward"),
    ("all-queued-stays", (("a", "b"), "a", ("b",)), "include queued as actionable"),
    ("last-wraps-first", (("a", "b", "c"), "c", ()), "search only forward"),
    ("middle-tail", (("a", "b", "c"), "b", ()), "choose previous actionable"),
    ("middle-tail-queued", (("a", "b", "c"), "b", ("c",)), "search only forward"),
    ("single-open", (("a",), "a", ()), "choose previous actionable"),
    ("single-queued", (("a",), "a", ("a",)), "include queued as actionable"),
    ("first-two-queued-third-open", (("a", "b", "c", "d"), "a", ("b", "c")), "include queued as actionable"),
]
next_rows = []
for name, initial, fault in next_inputs:
    expected = next_actionable_step(initial, "evaluate", None)
    if next_actionable_step(initial, "evaluate", fault) == expected:
        fault = "corrupt next actionable"
    next_rows.append((name, initial, expected, fault))
register(APPROVALS, "approvals-next-actionable-wrap-scan", (
    'const candidates = [',
    '...filteredItems.slice(currentIndex + 1),',
    '...filteredItems.slice(0, currentIndex),',
    'const next = candidates.find((item) => !decisionQueue.entries[item.id]);',
    'setTriage({ mode: "browse", itemId: next.id });',
), next_rows, next_actionable_step, gap=1000)


def approval_key(step_state, fault=None):
    key, repeat, composing, editable, modal, interactive, modifier, mode, has_current, selectable_count = step_state
    lower = key.lower()
    if composing or editable or modal or interactive or modifier:
        if fault == "allow guarded keyboard context":
            pass
        else:
            return ("ignored",)
    if repeat and lower in {"a", "r", "1", "2"}:
        if fault == "allow repeated decision keys":
            pass
        else:
            return ("swallow", "repeat")
    if mode == "confirm-reject" and lower in {"j", "k", "arrowdown", "arrowup", "a"}:
        if fault == "allow confirm navigation keys":
            pass
        else:
            return ("swallow", "confirm-guard")
    if key == " " and has_current:
        return ("peek",)
    if lower in {"j", "arrowdown"}:
        return ("move", 1)
    if lower in {"k", "arrowup"}:
        return ("move", -1)
    if lower == "a":
        return ("approve",)
    if lower == "r":
        return ("confirm-reject" if mode != "confirm-reject" else "reject",)
    if lower in {"1", "2"} and mode == "browse" and has_current:
        return ("approve" if lower == "1" else "reject",)
    if key == "Escape" and mode == "confirm-reject":
        return ("cancel-reject",)
    return ("ignored",)


def approval_key_step(state, event, fault):
    if fault == "corrupt keyboard outcome":
        return ("corrupt",)
    result = approval_key(state, fault)
    if fault == "invert decision digits" and result in {("approve",), ("reject",)}:
        return ("reject",) if result == ("approve",) else ("approve",)
    if fault == "freeze keyboard movement" and result[0] == "move":
        return ("ignored",)
    return result


key_base = ("j", False, False, False, False, False, False, "browse", True, 2)
def key_case(**kw):
    values = list(key_base)
    mapping = {"key": 0, "repeat": 1, "composing": 2, "editable": 3, "modal": 4, "interactive": 5, "modifier": 6, "mode": 7, "has_current": 8, "selectable_count": 9}
    for name, value in kw.items():
        values[mapping[name]] = value
    return tuple(values)


key_inputs = [
    ("j-moves-next", key_case(key="j"), "freeze keyboard movement"),
    ("arrowdown-moves-next", key_case(key="ArrowDown"), "freeze keyboard movement"),
    ("k-moves-prev", key_case(key="k"), "freeze keyboard movement"),
    ("arrowup-moves-prev", key_case(key="ArrowUp"), "freeze keyboard movement"),
    ("digit1-approves", key_case(key="1"), "invert decision digits"),
    ("digit2-rejects", key_case(key="2"), "invert decision digits"),
    ("a-approves", key_case(key="a"), "freeze keyboard movement"),
    ("r-requests-reject", key_case(key="r"), "invert decision digits"),
    ("space-peeks", key_case(key=" "), "freeze keyboard movement"),
    ("editable-ignored", key_case(editable=True), "allow guarded keyboard context"),
    ("modal-ignored", key_case(modal=True), "allow guarded keyboard context"),
    ("interactive-ignored", key_case(interactive=True), "allow guarded keyboard context"),
    ("composing-ignored", key_case(composing=True), "allow guarded keyboard context"),
    ("modifier-ignored", key_case(modifier=True), "allow guarded keyboard context"),
    ("repeat-decision-swallowed", key_case(key="1", repeat=True), "allow repeated decision keys"),
    ("repeat-j-allowed", key_case(key="j", repeat=True), "freeze keyboard movement"),
    ("confirm-j-swallowed", key_case(key="j", mode="confirm-reject"), "allow confirm navigation keys"),
    ("confirm-k-swallowed", key_case(key="k", mode="confirm-reject"), "allow confirm navigation keys"),
    ("confirm-a-swallowed", key_case(key="a", mode="confirm-reject"), "allow confirm navigation keys"),
    ("confirm-r-confirms", key_case(key="r", mode="confirm-reject"), "invert decision digits"),
    ("escape-cancels-confirm", key_case(key="Escape", mode="confirm-reject"), "allow confirm navigation keys"),
    ("digit2-no-current", key_case(key="2", has_current=False), "invert decision digits"),
    ("unknown-key", key_case(key="x"), "freeze keyboard movement"),
    ("uppercase-j", key_case(key="J"), "freeze keyboard movement"),
]
key_rows = []
for name, initial, fault in key_inputs:
    expected = approval_key_step(initial, "evaluate", None)
    if approval_key_step(initial, "evaluate", fault) == expected:
        fault = "corrupt keyboard outcome"
    key_rows.append((name, initial, expected, fault))
register(APPROVALS, "approvals-keyboard-triage-guard-order", (
    'if (event.isComposing || event.keyCode === 229 || isEditableShortcutTarget(event.target) || hasOpenModalLayer()) return;',
    'if (event.metaKey || event.ctrlKey || event.altKey) return;',
    'if (isInteractiveApprovalTarget(event.target)) return;',
    'if (event.repeat && ["a", "r", "1", "2"].includes(key)) {',
    'if (triage.mode === "confirm-reject" && (key === "j" || key === "k" || key === "arrowdown" || key === "arrowup" || key === "a")) {',
    'if (key === "j" || key === "arrowdown") {',
    '} else if (key === "1" || key === "2") {',
), key_rows, approval_key_step, gap=2400)


def batch_selection_step(state, event, fault):
    kind, selected, selectable, target = state
    if fault == "corrupt batch selection":
        return ("corrupt",)
    selected_set = set(selected)
    selectable_tuple = tuple(selectable)
    if kind == "toggle":
        result = set(selected_set)
        if target in result:
            result.remove(target)
        else:
            result.add(target)
        if fault == "invert item toggle":
            result = set(selected_set)
    elif kind == "all":
        all_selected = bool(selectable_tuple) and all(item in selected_set for item in selectable_tuple)
        if fault == "invert select all":
            all_selected = not all_selected
        result = set() if all_selected else set(selectable_tuple)
    elif kind == "room":
        room_items = tuple(item for item in target if item in selectable_tuple)
        all_room = bool(room_items) and all(item in selected_set for item in room_items)
        result = set(selected_set)
        for item in room_items:
            if all_room:
                result.discard(item)
            else:
                result.add(item)
        if fault == "invert room toggle":
            result = set(selected_set) - set(room_items) if not all_room else set(selected_set) | set(room_items)
    else:
        if not target:
            result = set()
        else:
            result = {item for item in selected_set if item in selectable_tuple}
        if fault == "retain unavailable selections":
            result = set(selected_set)
    return sorted_ids(result)


batch_inputs = [
    ("toggle-add", ("toggle", (), ("a", "b"), "a"), "invert item toggle"),
    ("toggle-remove", ("toggle", ("a",), ("a", "b"), "a"), "invert item toggle"),
    ("toggle-second", ("toggle", ("a",), ("a", "b"), "b"), "invert item toggle"),
    ("all-empty", ("all", (), (), ()), "invert select all"),
    ("all-none-selected", ("all", (), ("a", "b"), ()), "invert select all"),
    ("all-partial-selected", ("all", ("a",), ("a", "b"), ()), "invert select all"),
    ("all-complete-clears", ("all", ("a", "b"), ("a", "b"), ()), "invert select all"),
    ("room-add-partial", ("room", ("a",), ("a", "b", "c"), ("a", "b")), "invert room toggle"),
    ("room-remove-complete", ("room", ("a", "b"), ("a", "b", "c"), ("a", "b")), "invert room toggle"),
    ("room-excludes-unselectable", ("room", (), ("a", "c"), ("a", "b")), "invert room toggle"),
    ("prune-batch-on", ("prune", ("a", "x"), ("a", "b"), True), "retain unavailable selections"),
    ("prune-batch-off", ("prune", ("a",), ("a", "b"), False), "retain unavailable selections"),
    ("prune-all-available", ("prune", ("a", "b"), ("a", "b"), True), "retain unavailable selections"),
    ("prune-none-selected", ("prune", (), ("a", "b"), True), "retain unavailable selections"),
]
batch_rows = []
for name, initial, fault in batch_inputs:
    expected = batch_selection_step(initial, "evaluate", None)
    if batch_selection_step(initial, "evaluate", fault) == expected:
        fault = "corrupt batch selection"
    batch_rows.append((name, initial, expected, fault))
register(APPROVALS, "approvals-batch-selection-state-machine", (
    'if (next.has(item.id)) next.delete(item.id);',
    'else next.add(item.id);',
    'const allSelected = selectableItems.length > 0 && selectableItems.every((item) => selectedIds.has(item.id));',
    'setSelectedIds(allSelected ? new Set() : new Set(selectableItems.map((item) => item.id)));',
    'for (const item of roomItems) {',
    'if (allSelected) next.delete(item.id);',
    'else next.add(item.id);',
), batch_rows, batch_selection_step, gap=1800)


def undo_reject_step(state, event, fault):
    kind, entries, key, target_current = state
    if kind == "batch-ids":
        result = tuple(item for item, batch in entries if batch == key)
        if fault == "mix undo batch membership":
            result = tuple(item for item, _batch in entries)
        return result
    if kind == "reject-key":
        if key == "Enter":
            result = "confirm" if target_current else "ignored"
        elif key == "Escape":
            result = "cancel"
        else:
            result = "ignored"
        if fault == "confirm from child enter" and key == "Enter":
            result = "confirm"
        if fault == "swallow reject escape" and key == "Escape":
            result = "ignored"
        return result
    raise AssertionError(kind)


undo_inputs = [
    ("batch-first-of-two", ("batch-ids", (("a", "b1"), ("b", "b2"), ("c", "b1")), "b1", True), "mix undo batch membership"),
    ("batch-second", ("batch-ids", (("a", "b1"), ("b", "b2"), ("c", "b1")), "b2", True), "mix undo batch membership"),
    ("batch-empty", ("batch-ids", (("a", "b1"),), "missing", True), "mix undo batch membership"),
    ("enter-current-confirms", ("reject-key", (), "Enter", True), "swallow reject escape"),
    ("enter-child-ignored", ("reject-key", (), "Enter", False), "confirm from child enter"),
    ("escape-cancels", ("reject-key", (), "Escape", True), "swallow reject escape"),
]
undo_rows = []
for name, initial, fault in undo_inputs:
    expected = undo_reject_step(initial, "evaluate", None)
    if name == "enter-current-confirms":
        fault = "confirm from child enter"
    if name == "batch-empty":
        fault = "swallow reject escape"
    undo_rows.append((name, initial, expected, fault))
# Degenerate mutations need boundary-specific corrupt behavior.
def undo_reject_checked(state, event, fault):
    result = undo_reject_step(state, event, fault)
    if fault == "corrupt undo reject outcome":
        return "corrupt" if state[0] == "reject-key" else ("corrupt",)
    return result
undo_rows[0] = (undo_rows[0][0], undo_rows[0][1], undo_rows[0][2], "mix undo batch membership")
undo_rows[1] = (undo_rows[1][0], undo_rows[1][1], undo_rows[1][2], "mix undo batch membership")
undo_rows[2] = (undo_rows[2][0], undo_rows[2][1], undo_rows[2][2], "corrupt undo reject outcome")
undo_rows[3] = (undo_rows[3][0], undo_rows[3][1], undo_rows[3][2], "corrupt undo reject outcome")
register(APPROVALS, "approvals-undo-batch-reject-confirm-keys", (
    'return Object.values(entries).filter((entry) => entry.batchId === batchId).map((entry) => entry.item.id);',
    'if (event.key === "Enter") {',
    'if (event.target !== event.currentTarget) return;',
    'if (!event.repeat) onConfirmReject(item);',
    '} else if (event.key === "Escape") {',
    'onCancelReject(item);',
), undo_rows, undo_reject_checked, gap=10200)


# ---------------------------------------------------------------------------
# frontend/src/pages/AgentsPage.tsx

FLEET_ORDER = {"blocked": 0, "needs_review": 1, "working": 2, "paused": 3, "idle": 4}
STATE_COPY = {
    "blocked": "卡住了等你",
    "needs_review": "做完了等你验收",
    "working": "正在干活",
    "paused": "已暂停",
    "idle": "空闲",
}
ACTION_COPY = {
    "blocked": "去处理",
    "needs_review": "去验收",
    "working": "看进度",
    "paused": "进房间",
    "idle": "进房间",
}
DETAIL_COPY = {
    "blocked": "先去看它需要你决定什么",
    "needs_review": "做完了，等你验收",
    "working": "可以进去看进度",
    "paused": "已暂停，恢复后才会继续",
    "idle": "可以派新活",
}


def fleet_row_map(row, fault=None):
    seat_id, room, name, group_status, paused, work_state, source, kind, health = row
    if group_status == "removed" and fault != "include removed seats":
        return None
    state = "paused" if paused else (work_state or "idle")
    if fault == "let work state override paused" and paused and work_state:
        state = work_state
    if fault == "missing work state becomes working" and not paused and not work_state:
        state = "working"
    source_out = "cloud" if source == "invite" or kind == "cloud-agent" else "local"
    if fault == "invert assistant source":
        source_out = "local" if source_out == "cloud" else "cloud"
    if fault == "drop health timestamp":
        health = None
    return seat_id, room, name, state, source_out, health


def fleet_rows_step(state, event, fault):
    rows = state
    if fault == "corrupt fleet row mapping":
        return (("corrupt",),)
    mapped = []
    for row in rows:
        item = fleet_row_map(row, fault)
        if item is not None:
            mapped.append(item)
    if fault != "preserve input order":
        mapped.sort(key=lambda item: (FLEET_ORDER[item[3]], item[2].casefold()))
    return tuple(mapped)


def seat(seat_id, state="idle", source="local", kind="local-agent", paused=False, group="active", health="2026-01-01", name=None, room="room"):
    return (seat_id, room, name or seat_id, group, paused, state, source, kind, health)


fleet_inputs = [
    ("working-local", (seat("s1", "working"),), "drop health timestamp"),
    ("blocked-local", (seat("s1", "blocked"),), "drop health timestamp"),
    ("review-local", (seat("s1", "needs_review"),), "drop health timestamp"),
    ("idle-local", (seat("s1", "idle"),), "drop health timestamp"),
    ("missing-state-idle", (seat("s1", ""),), "missing work state becomes working"),
    ("paused-over-working", (seat("s1", "working", paused=True),), "let work state override paused"),
    ("paused-no-state", (seat("s1", "", paused=True),), "let work state override paused"),
    ("removed-filtered", (seat("s1", "working", group="removed"),), "include removed seats"),
    ("invite-source-cloud", (seat("s1", "working", source="invite"),), "invert assistant source"),
    ("cloud-kind-cloud", (seat("s1", "working", kind="cloud-agent"),), "invert assistant source"),
    ("local-source-local", (seat("s1", "working"),), "invert assistant source"),
    ("empty-summary", (), "include removed seats"),
    ("two-priority-order", (seat("working", "working"), seat("blocked", "blocked")), "preserve input order"),
    ("review-before-working", (seat("working", "working"), seat("review", "needs_review")), "preserve input order"),
    ("paused-before-idle", (seat("idle", "idle"), seat("paused", "", paused=True)), "preserve input order"),
    ("same-state-name-order", (seat("b", "working", name="Beta"), seat("a", "working", name="Alpha")), "preserve input order"),
    ("removed-among-active", (seat("gone", "working", group="removed"), seat("live", "idle")), "include removed seats"),
    ("cloud-and-local", (seat("cloud", "working", source="invite"), seat("local", "working")), "invert assistant source"),
    ("health-null", (seat("s1", "working", health=None),), "drop health timestamp"),
    ("idle-cloud", (seat("s1", "idle", kind="cloud-agent"),), "invert assistant source"),
    ("blocked-cloud", (seat("s1", "blocked", source="invite"),), "invert assistant source"),
    ("review-local-name", (seat("s1", "needs_review", name="审稿助手"),), "drop health timestamp"),
    ("working-priority-after-review", (seat("review", "needs_review"), seat("working", "working")), "preserve input order"),
    ("idle-last", (seat("idle", "idle"), seat("working", "working")), "preserve input order"),
    ("paused-priority", (seat("paused", "", paused=True), seat("working", "working")), "preserve input order"),
    ("multi-mixed", (seat("i", "idle"), seat("b", "blocked"), seat("w", "working"), seat("r", "needs_review")), "preserve input order"),
    ("kind-local-even-invite-missing", (seat("s1", "working", source="oauth", kind="cloud-agent"),), "invert assistant source"),
    ("source-invite-even-local-kind", (seat("s1", "working", source="invite", kind="local-agent"),), "invert assistant source"),
    ("blocked-health-kept", (seat("s1", "blocked", health="2026-01-02"),), "drop health timestamp"),
    ("ordinary-agent", (seat("s1", "idle", name="小助手"),), "drop health timestamp"),
]
fleet_rows = []
for name, initial, fault in fleet_inputs:
    expected = fleet_rows_step(initial, "evaluate", None)
    if fleet_rows_step(initial, "evaluate", fault) == expected:
        fault = "corrupt fleet row mapping"
    fleet_rows.append((name, initial, expected, fault))
register(AGENTS, "agents-fleet-rows-state-source-mapping", (
    '.filter((seat) => seat.group_status !== "removed")',
    'state: seat.paused_at ? "paused" as const : stateBySeat.get(seat.seat_id) ?? "idle" as const,',
    'source: seat.source === "invite" || seat.kind === "cloud-agent" ? "cloud" as const : "local" as const,',
    'healthAt: updatedAtBySeat.get(seat.seat_id) ?? null,',
    '.sort((left, right) => fleetStateOrder[left.state] - fleetStateOrder[right.state] || left.name.localeCompare(right.name, "zh-CN"));',
), fleet_rows, fleet_rows_step, gap=1600)


def fleet_order_step(state, event, fault):
    rows = state
    if fault == "corrupt fleet ordering":
        return (("corrupt", "corrupt"),)
    if fault == "reverse fleet priority":
        order = {"blocked": 4, "needs_review": 3, "working": 2, "paused": 1, "idle": 0}
    elif fault == "preserve fleet input order":
        return tuple(rows)
    else:
        order = FLEET_ORDER
    return tuple(sorted(rows, key=lambda row: (order[row[0]], row[1].casefold())))


order_inputs = []
state_sets = [
    ("all-five-reverse", ("idle", "paused", "working", "needs_review", "blocked")),
    ("blocked-first", ("blocked", "working", "idle")),
    ("review-before-blocked", ("needs_review", "blocked", "working")),
    ("working-before-review", ("working", "needs_review", "idle")),
    ("paused-before-working", ("paused", "working", "blocked")),
    ("idle-only", ("idle",)),
    ("same-state-alpha", ("working", "working", "working")),
    ("two-state-mixed", ("idle", "blocked", "idle", "blocked")),
    ("review-working-paused", ("paused", "working", "needs_review")),
    ("empty", ()),
]
for index, (name, states) in enumerate(state_sets):
    rows = tuple((state, chr(98 - i) if state == "working" else f"n{i}") for i, state in enumerate(states))
    fault = "preserve fleet input order" if index % 2 == 0 else "reverse fleet priority"
    order_inputs.append((name, rows, fault))
order_rows = []
for name, initial, fault in order_inputs:
    expected = fleet_order_step(initial, "evaluate", None)
    if fleet_order_step(initial, "evaluate", fault) == expected:
        fault = "corrupt fleet ordering"
    order_rows.append((name, initial, expected, fault))
register(AGENTS, "agents-fleet-priority-ordering", (
    'const fleetStateOrder: Record<FleetState, number> = {',
    'blocked: 0,',
    'needs_review: 1,',
    'working: 2,',
    'paused: 3,',
    'idle: 4,',
    'fleetStateOrder[left.state] - fleetStateOrder[right.state] || left.name.localeCompare(right.name, "zh-CN")',
), order_rows, fleet_order_step, gap=2700)


def fleet_counts_step(state, event, fault):
    states = state
    if fault == "corrupt fleet counts":
        return ((("corrupt", -1),), ("corrupt",))
    counts = {"working": 0, "blocked": 0, "needs_review": 0, "idle": 0}
    for item in states:
        key = "idle" if item == "paused" else item
        if fault == "count paused separately" and item == "paused":
            key = "paused"
        counts[key] = counts.get(key, 0) + 1
    order = ["blocked", "needs_review", "working", "idle"]
    if fault == "drop needs review summary state":
        order.remove("needs_review")
    visible = tuple(item for item in order if counts.get(item, 0))
    return tuple((key, counts.get(key, 0)) for key in sorted(counts)), visible


count_inputs = [
    ("empty", (), "count paused separately"),
    ("working-one", ("working",), "count paused separately"),
    ("blocked-one", ("blocked",), "drop needs review summary state"),
    ("review-one", ("needs_review",), "drop needs review summary state"),
    ("idle-one", ("idle",), "count paused separately"),
    ("paused-folds-idle", ("paused",), "count paused separately"),
    ("all-attention", ("blocked", "needs_review"), "drop needs review summary state"),
    ("all-four", ("blocked", "needs_review", "working", "idle"), "drop needs review summary state"),
    ("duplicates", ("working", "working", "blocked"), "count paused separately"),
    ("paused-and-idle", ("paused", "idle"), "count paused separately"),
    ("many-paused", ("paused", "paused", "paused"), "count paused separately"),
    ("mixed-order", ("idle", "working", "needs_review", "blocked"), "drop needs review summary state"),
]
count_rows = []
for name, initial, fault in count_inputs:
    expected = fleet_counts_step(initial, "evaluate", None)
    if fleet_counts_step(initial, "evaluate", fault) == expected:
        fault = "corrupt fleet counts"
    count_rows.append((name, initial, expected, fault))
register(AGENTS, "agents-fleet-four-state-summary-counts", (
    'result[row.state === "paused" ? "idle" : row.state] += 1;',
    'const fleetDisplayStates = fleetSummaryOrder.map((state) => state === "paused" ? "idle" : state)',
    '.filter((state, index, all) => all.indexOf(state) === index);',
    '{fleetDisplayStates.map((state) => counts[state] ? (',
), count_rows, fleet_counts_step, gap=3200)


def fleet_search(rows, term, fault=None):
    needle = term.strip() if fault != "do not trim search" else term
    if fault != "case sensitive search":
        needle = needle.casefold()
    result = []
    for key, name, room, state in rows:
        haystacks = (name, room, STATE_COPY[state]) if fault != "search only assistant name" else (name,)
        matched = False
        for value in haystacks:
            hay = value if fault == "case sensitive search" else value.casefold()
            if needle in hay:
                matched = True
        if matched or fault == "match every search":
            result.append(key)
    return tuple(result)


def fleet_search_step(state, event, fault):
    rows, term = state
    if fault == "corrupt fleet search":
        return ("corrupt",)
    return fleet_search(rows, term, fault)


search_rows_data = (
    ("a", "Alpha", "厨房", "working"),
    ("b", "Beta", "书房", "blocked"),
    ("c", "小助手", "团队", "idle"),
)
search_inputs = [
    ("empty-search", (search_rows_data, ""), "match every search"),
    ("space-search", (search_rows_data, "   "), "do not trim search"),
    ("name-exact", (search_rows_data, "Alpha"), "search only assistant name"),
    ("name-casefold", (search_rows_data, "alpha"), "case sensitive search"),
    ("room-match", (search_rows_data, "厨房"), "search only assistant name"),
    ("state-match", (search_rows_data, "正在干活"), "search only assistant name"),
    ("blocked-state-match", (search_rows_data, "卡住了"), "search only assistant name"),
    ("partial-name", (search_rows_data, "lph"), "case sensitive search"),
    ("partial-room", (search_rows_data, "书"), "search only assistant name"),
    ("chinese-name", (search_rows_data, "小助"), "search only assistant name"),
    ("no-match", (search_rows_data, "不存在"), "match every search"),
    ("trimmed-match", (search_rows_data, "  Alpha  "), "do not trim search"),
    ("mixed-case-beta", (search_rows_data, "bEtA"), "case sensitive search"),
    ("empty-rows", ((), "Alpha"), "match every search"),
    ("empty-rows-empty-search", ((), ""), "match every search"),
    ("state-idle", (search_rows_data, "空闲"), "search only assistant name"),
    ("room-team", (search_rows_data, "团队"), "search only assistant name"),
    ("uppercase-state-copy-noeffect", (search_rows_data, "ALPHA "), "do not trim search"),
]
search_rows = []
for name, initial, fault in search_inputs:
    expected = fleet_search_step(initial, "evaluate", None)
    if fleet_search_step(initial, "evaluate", fault) == expected:
        fault = "corrupt fleet search"
    search_rows.append((name, initial, expected, fault))
register(AGENTS, "agents-search-name-room-state-combination", (
    'const term = search.trim().toLocaleLowerCase();',
    'return rows.filter((row) => [row.name, row.roomName, fleetStateCopy[row.state]].some((value) => value.toLocaleLowerCase().includes(term)));',
), search_rows, fleet_search_step, gap=600)


def fleet_status_match(state, filter_kind, fault=None):
    if filter_kind == "all":
        result = True
    elif filter_kind == "attention":
        result = state in {"blocked", "needs_review"}
        if fault == "attention excludes review":
            result = state == "blocked"
    elif filter_kind == "working":
        result = state == "working"
    else:
        result = state in {"idle", "paused"}
        if fault == "idle excludes paused":
            result = state == "idle"
    if fault == "invert status filter":
        result = not result
    return result


def fleet_status_step(state, event, fault):
    row_state, filter_kind = state
    return fleet_status_match(row_state, filter_kind, fault)


status_inputs = []
for filter_kind in ("all", "attention", "working", "idle"):
    for row_state in ("blocked", "needs_review", "working", "paused", "idle"):
        status_inputs.append((f"{filter_kind}-{row_state}", (row_state, filter_kind)))
# Keep fourteen representative combinations.
selected_status = [
    ("all-blocked", ("blocked", "all"), "invert status filter"),
    ("attention-blocked", ("blocked", "attention"), "invert status filter"),
    ("attention-review", ("needs_review", "attention"), "attention excludes review"),
    ("attention-working", ("working", "attention"), "invert status filter"),
    ("attention-paused", ("paused", "attention"), "invert status filter"),
    ("working-working", ("working", "working"), "invert status filter"),
    ("working-blocked", ("blocked", "working"), "invert status filter"),
    ("working-idle", ("idle", "working"), "invert status filter"),
    ("idle-idle", ("idle", "idle"), "invert status filter"),
    ("idle-paused", ("paused", "idle"), "idle excludes paused"),
    ("idle-working", ("working", "idle"), "invert status filter"),
    ("idle-review", ("needs_review", "idle"), "invert status filter"),
    ("attention-idle", ("idle", "attention"), "invert status filter"),
    ("all-paused", ("paused", "all"), "invert status filter"),
]
status_rows = [
    (name, initial, fleet_status_step(initial, "evaluate", None), fault)
    for name, initial, fault in selected_status
]
register(AGENTS, "agents-status-filter-four-state-map", (
    'if (filter === "all") return true;',
    'if (filter === "attention") return row.state === "blocked" || row.state === "needs_review";',
    'if (filter === "working") return row.state === "working";',
    'return row.state === "idle" || row.state === "paused";',
), status_rows, fleet_status_step, gap=800)


def fleet_group_step(state, event, fault):
    rows = state
    order = ("local", "cloud") if fault != "cloud before local" else ("cloud", "local")
    groups = []
    for source in order:
        items = tuple(row for row in rows if row[1] == source)
        if items or fault == "show empty source groups":
            groups.append((source, items))
    if fault == "merge local cloud groups":
        return (("merged", tuple(rows)),)
    return tuple(groups)


group_inputs = [
    ("both-sources", (("a", "local"), ("b", "cloud")), "cloud before local"),
    ("local-only", (("a", "local"),), "show empty source groups"),
    ("cloud-only", (("b", "cloud"),), "show empty source groups"),
    ("empty", (), "show empty source groups"),
    ("two-local-one-cloud", (("a", "local"), ("b", "local"), ("c", "cloud")), "merge local cloud groups"),
    ("two-cloud-one-local", (("a", "cloud"), ("b", "cloud"), ("c", "local")), "merge local cloud groups"),
    ("order-preserved-in-source", (("z", "local"), ("a", "local"), ("c", "cloud")), "cloud before local"),
    ("single-local", (("a", "local"),), "merge local cloud groups"),
]
group_rows = [
    (name, initial, fleet_group_step(initial, "evaluate", None), fault)
    for name, initial, fault in group_inputs
]
register(AGENTS, "agents-local-cloud-two-column-grouping", (
    'return (["local", "cloud"] as const).map((source) => ({',
    'rows: rows.filter((row) => row.source === source),',
    '{fleetGroups.map((group) => group.rows.length > 0 && (',
    '<h3 id={`agent-fleet-group-${group.source}`}>{fleetSourceCopy[group.source]}</h3>',
), group_rows, fleet_group_step, gap=6200)


def fleet_href(row, fault=None):
    key, room, state, source = row
    base = f"/rooms/{room}"
    if fault == "drop room encoding":
        base = f"/rooms/{room}"
    if state == "needs_review":
        result = f"{base}?focus=review"
        if fault == "drop review focus":
            result = base
    elif state in {"blocked", "working"}:
        result = f"{base}?focus=assistant&seat={key}"
        if fault == "drop assistant seat focus":
            result = f"{base}?focus=assistant"
    else:
        result = base
        if fault == "add focus to calm row":
            result = f"{base}?focus=assistant&seat={key}"
    action = ACTION_COPY[state]
    detail = DETAIL_COPY[state]
    if fault == "use engineering action copy":
        action = state
    if fault == "omit next action":
        action = ""
    health_visible = state in {"working", "blocked", "needs_review"}
    if fault == "show health on idle":
        health_visible = True
    if fault == "hide health on active":
        health_visible = False
    return result, action, detail, health_visible, source


def fleet_href_step(state, event, fault):
    if fault == "corrupt fleet href outcome":
        return ("corrupt", "", "", False, "corrupt")
    return fleet_href(state, fault)


href_inputs = []
for state in ("blocked", "needs_review", "working", "paused", "idle"):
    for source in ("local", "cloud"):
        href_inputs.append((f"{state}-{source}", (f"seat-{state}", "room%20one", state, source)))
# eighteen representative rows
href_inputs = href_inputs[:9] + [
    ("blocked-special-room", ("seat/slash", "room%20one", "blocked", "local")),
    ("working-special-seat", ("seat slash", "room%20one", "working", "cloud")),
    ("review-long-room", ("r1", "room%20one", "needs_review", "local")),
    ("paused-cloud-second", ("p2", "room%20one", "paused", "cloud")),
    ("idle-local-second", ("i2", "room%20one", "idle", "local")),
    ("blocked-cloud-second", ("b2", "room%20one", "blocked", "cloud")),
    ("working-local-second", ("w2", "room%20one", "working", "local")),
    ("review-cloud-second", ("rv2", "room%20one", "needs_review", "cloud")),
    ("idle-cloud-second", ("ic2", "room%20one", "idle", "cloud")),
]
href_fault_cycle = [
    "drop assistant seat focus", "drop review focus", "drop assistant seat focus", "add focus to calm row",
    "add focus to calm row", "use engineering action copy", "omit next action", "hide health on active", "show health on idle",
    "drop assistant seat focus", "drop assistant seat focus", "drop review focus", "add focus to calm row", "add focus to calm row",
    "drop assistant seat focus", "drop assistant seat focus", "drop review focus", "show health on idle",
]
href_rows = []
for (name, initial), fault in zip(href_inputs, href_fault_cycle):
    expected = fleet_href_step(initial, "evaluate", None)
    if fleet_href_step(initial, "evaluate", fault) == expected:
        fault = "corrupt fleet href outcome"
    href_rows.append((name, initial, expected, fault))
register(AGENTS, "agents-row-href-action-health-boundary", (
    'const fleetActionCopy: Record<FleetState, string> = {',
    'if (row.state === "needs_review") return `${base}?focus=review`;',
    'if (row.state === "blocked" || row.state === "working") {',
    'return `${base}?focus=assistant&seat=${encodeURIComponent(row.key)}`;',
    '(row.state === "working" || row.state === "blocked" || row.state === "needs_review") && assistantHealthLabel',
), href_rows, fleet_href_step, gap=10500)


def fleet_keyboard_step(state, event, fault):
    key, index, length, shortcuts_enabled, modifier, editable = state
    if fault == "corrupt fleet keyboard outcome":
        return -99
    if length <= 0 or index < 0 or index >= length:
        return None
    lower = key.lower()
    if modifier or editable:
        if fault != "allow guarded fleet context":
            return None
    if not shortcuts_enabled and lower in {"j", "k"}:
        if fault != "ignore disabled shortcuts":
            return None
    if lower in {"j", "arrowdown", "arrowright"}:
        delta = 1
    elif lower in {"k", "arrowup", "arrowleft"}:
        delta = -1
    elif lower == "home":
        return length - 1 if fault == "invert home end" else 0
    elif lower == "end":
        return 0 if fault == "invert home end" else length - 1
    else:
        return None
    if lower in {"j", "k"}:
        if fault == "wrap jk navigation":
            return (index + delta + length) % length
        return max(0, min(length - 1, index + delta))
    if fault == "clamp arrow navigation":
        return max(0, min(length - 1, index + delta))
    return (index + delta + length) % length


fleet_key_inputs = [
    ("j-middle", ("j", 1, 4, True, False, False), "wrap jk navigation"),
    ("j-end-clamped", ("j", 3, 4, True, False, False), "wrap jk navigation"),
    ("k-start-clamped", ("k", 0, 4, True, False, False), "wrap jk navigation"),
    ("arrowdown-end-wraps", ("ArrowDown", 3, 4, True, False, False), "clamp arrow navigation"),
    ("arrowup-start-wraps", ("ArrowUp", 0, 4, True, False, False), "clamp arrow navigation"),
    ("home", ("Home", 2, 4, True, False, False), "invert home end"),
    ("end", ("End", 2, 4, True, False, False), "invert home end"),
    ("j-disabled", ("j", 1, 4, False, False, False), "ignore disabled shortcuts"),
    ("arrow-still-enabled", ("ArrowDown", 1, 4, False, False, False), "clamp arrow navigation"),
    ("modifier-ignored", ("j", 1, 4, True, True, False), "allow guarded fleet context"),
]
fleet_key_rows = []
for name, initial, fault in fleet_key_inputs:
    expected = fleet_keyboard_step(initial, "evaluate", None)
    if fleet_keyboard_step(initial, "evaluate", fault) == expected:
        fault = "corrupt fleet keyboard outcome"
    fleet_key_rows.append((name, initial, expected, fault))
register(AGENTS, "agents-fleet-keyboard-navigation-bounds", (
    'if (!shortcutsEnabled && (key === "j" || key === "k")) return;',
    'const next = key === "j" || key === "k"',
    '? Math.max(0, Math.min(links.length - 1, index + delta))',
    ': (index + delta + links.length) % links.length;',
    'if (key === "arrowdown" || key === "arrowright" || key === "j") move(1);',
    'else if (key === "home" || key === "end") {',
), fleet_key_rows, fleet_keyboard_step, gap=1400)


def run_checks(*, mutate=False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]


assert len(CHECKS) == 270, len(CHECKS)
assert len({case.source.name for case in CHECKS}) == len(CHECKS)
assert sum(len(cases) for cases in SOURCE_ANCHORS.values()) == len(CHECKS)
