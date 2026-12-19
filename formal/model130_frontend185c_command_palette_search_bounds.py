"""Bounded Wave 185C frontend contracts: Ctrl+K command palette & local search (model130).

Anchors only already-merged Wave 185C production files on main (9b0a633, #556):
- frontend/src/lib/domain/commandPaletteSearch.ts
- frontend/src/components/layout/CommandPalette.tsx
- frontend/src/components/layout/CommandPalette.css
- frontend/src/components/room/RoomSearch.tsx
- frontend/src/components/rooms/CreateRoomDrawer.tsx
- frontend/src/components/layout/AppShell.tsx
- frontend/src/pages/HomePage.tsx
- frontend/src/stores/workspaceUiStore.ts

Deliberately excludes every in-flight PR (#559/#560/#561/#562) and Wave 187C target file.
"""

import json
import re
import unicodedata
from collections import defaultdict
from itertools import product
from urllib.parse import unquote

from model126_backend178b_delivery_routine_share_bounds import register_matrix

MODEL = "wave193a-frontend185c-command-palette-search-bounds"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []

SEARCH_TS = "frontend/src/lib/domain/commandPaletteSearch.ts"
PALETTE_TSX = "frontend/src/components/layout/CommandPalette.tsx"
PALETTE_CSS = "frontend/src/components/layout/CommandPalette.css"
ROOM_SEARCH = "frontend/src/components/room/RoomSearch.tsx"
CREATE_DRAWER = "frontend/src/components/rooms/CreateRoomDrawer.tsx"
APP_SHELL = "frontend/src/components/layout/AppShell.tsx"
HOME_PAGE = "frontend/src/pages/HomePage.tsx"
UI_STORE = "frontend/src/stores/workspaceUiStore.ts"

RECENTS_LIMIT = 8
EMPTY_STATE_QUERY_LIMIT = 24
SKELETON_ROW_COUNT = 4
PRIVACY_NOTE = "只在这台电脑已解锁的消息里查找，平台看不到聊天内容"

ENGINEERING_TERMS = (
    "xmtp",
    "vault",
    "e2ee",
    "index",
    "payload",
    "token",
    "webhook",
    "rpc",
    "/api/",
    "redemption",
    "scope",
)

ASSISTANT_COMMAND_IDS = frozenset({
    "working-assistants",
    "agents",
    "rescan-assistants",
    "pairing-guide",
})

PALETTE_GROUP_ORDER = ("rooms", "attention", "assistants", "actions")


def matrix(path, family, fragments, rows, evaluate, faults, *, gap=900):
    register_matrix(CHECKS, SOURCE_ANCHORS, path, family, fragments, rows, evaluate, faults, gap=gap)


def observable_rows(rows, evaluate, faults):
    for name, state, expected in rows:
        if any(evaluate(state, fault) != expected for fault in faults):
            yield name, state, expected


def computed_rows(items, evaluate):
    for name, state in items:
        yield name, state, evaluate(state, None)


def _nfkc_lower_compact(value: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", value).lower())


def _clean_room_id(value):
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    return cleaned if cleaned else None


def _parse_recents(raw, limit=RECENTS_LIMIT):
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
        except Exception:
            return []
    else:
        parsed = raw
    if not isinstance(parsed, (list, tuple)):
        return []
    seen = set()
    result = []
    for candidate in parsed:
        room_id = _clean_room_id(candidate)
        if room_id is None or room_id in seen:
            continue
        seen.add(room_id)
        result.append(room_id)
        if len(result) >= limit:
            break
    return tuple(result)


# --- commandPaletteSearch.ts: engineering term guard --------------------------

def contains_eng_term(text, fault):
    if fault == "case-sensitive-check":
        lowered = text
    else:
        lowered = text.lower()
    if fault == "skip-api-path":
        terms = tuple(t for t in ENGINEERING_TERMS if t != "/api/")
    elif fault == "always-false":
        return False
    elif fault == "skip-xmtp":
        terms = tuple(t for t in ENGINEERING_TERMS if t != "xmtp")
    else:
        terms = ENGINEERING_TERMS
    return any(term in lowered for term in terms)


ENG_TERM_FAULTS = ("case-sensitive-check", "skip-api-path", "skip-xmtp", "always-false")

ENG_TERM_ITEMS = [
    ("term-xmtp-lower", "xmtp"),
    ("term-xmtp-upper", "XMTP"),
    ("term-vault-mixed", "Local Vault"),
    ("term-e2ee-upper", "E2EE mode"),
    ("term-index", "rebuild index"),
    ("term-payload", "bad Payload"),
    ("term-token", "auth token"),
    ("term-webhook", "Webhook url"),
    ("term-rpc", "JSON-RPC"),
    ("term-api-path", "GET /api/rooms"),
    ("term-redemption", "Redemption ok"),
    ("term-scope", "write scope"),
    ("plain-privacy-note", PRIVACY_NOTE),
    ("plain-empty-title", "没有找到匹配操作"),
    ("plain-clear", "清空搜索词"),
    ("plain-loading", "正在加载房间和常用操作"),
    ("plain-create", "新建房间"),
    ("plain-empty-str", ""),
]

matrix(SEARCH_TS, "palette-engineering-term-guard", (
    "export const ENGINEERING_TERMS: readonly string[] = [",
    '"xmtp",',
    '"vault",',
    '"e2ee",',
    '"/api/",',
    '"redemption",',
    '"scope",',
    "export function containsEngineeringTerm(text: string): boolean {",
    "const lowered = text.toLowerCase();",
    "return ENGINEERING_TERMS.some((term) => lowered.includes(term));",
), observable_rows(computed_rows(ENG_TERM_ITEMS, contains_eng_term), contains_eng_term, ENG_TERM_FAULTS),
    contains_eng_term, ENG_TERM_FAULTS, gap=900)


# --- commandPaletteSearch.ts: normalizePaletteQuery ---------------------------

def normalize_query(value, fault):
    text = value if fault == "skip-nfkc" else unicodedata.normalize("NFKC", value)
    if fault != "skip-lower":
        text = text.lower()
    if fault == "keep-whitespace":
        return text
    if fault == "collapse-to-space":
        return re.sub(r"\s+", " ", text)
    return re.sub(r"\s+", "", text)


NORM_FAULTS = ("skip-nfkc", "skip-lower", "keep-whitespace", "collapse-to-space")

NORM_ITEMS = [
    ("empty", ""),
    ("ascii-upper", "ROOM Search"),
    ("fullwidth-latin", "ＡＢＣ　１２３"),
    ("fullwidth-mixed", "Ｒｏｏｍ　Ａ"),
    ("tabs-newlines", "a\tb\nc\rd"),
    ("ideographic-space", "新建\u3000房间"),
    ("pinyin-spaced", "xin jian fang jian"),
    ("upper-cjk-ascii", "  Ctrl + K 搜索 "),
    ("only-spaces", "   \t\u3000  "),
    ("ligature-fi", "ﬁle room"),
    ("circled-digit", "① 号房"),
    ("halfwidth-katakana", "ｶﾀ ｶﾅ"),
]

matrix(SEARCH_TS, "palette-normalize-query", (
    "export function normalizePaletteQuery(value: string): string {",
    'return value.normalize("NFKC").toLowerCase().replace(/\\s+/gu, "");',
), observable_rows(computed_rows(NORM_ITEMS, normalize_query), normalize_query, NORM_FAULTS),
    normalize_query, NORM_FAULTS, gap=300)


# --- commandPaletteSearch.ts: scorePaletteFuzzyMatch --------------------------

def score_fuzzy(state, fault):
    text, normalized_query = state
    haystack = _nfkc_lower_compact(text)
    needle = normalized_query
    if not needle:
        return 1 if fault == "empty-query-nonzero" else 0
    if haystack == needle and fault != "skip-exact-score":
        return -1
    index = haystack.find(needle)
    if index == 0 and fault != "prefix-as-substring":
        return 0
    if index > 0:
        return 0 if fault == "substring-as-prefix" else 1
    position = 0
    for ch in needle:
        position = haystack.find(ch, position)
        if position < 0:
            return 4 if fault == "miss-as-subseq" else None
        position += 0 if fault == "reuse-same-char" else len(ch)
    return 1 if fault == "subseq-as-substring" else 4


FUZZY_FAULTS = (
    "empty-query-nonzero",
    "skip-exact-score",
    "prefix-as-substring",
    "substring-as-prefix",
    "miss-as-subseq",
    "reuse-same-char",
    "subseq-as-substring",
)

FUZZY_ITEMS = [
    ("empty-query-nonempty-text", ("设计评审", "")),
    ("empty-query-empty-text", ("", "")),
    ("exact-ascii", ("Home", "home")),
    ("exact-fullwidth", ("ＡＢＣ", "abc")),
    ("exact-spaced", ("新 建 房 间", "新建房间")),
    ("exact-cjk", ("设置", "设置")),
    ("prefix-ascii", ("Settings Page", "settings")),
    ("prefix-cjk", ("新建房间", "新建")),
    ("prefix-pinyin", ("xinjianfangjian", "xj")),
    ("prefix-fullwidth", ("ＲｏｏｍAlpha", "room")),
    ("substring-ascii", ("Go to Settings", "setting")),
    ("substring-cjk", ("打开房间规则", "房间")),
    ("substring-mid-digit", ("Room 42 Notes", "42")),
    ("substring-tail", ("assistant-helper", "helper")),
    ("subseq-ascii", ("CommandPalette", "cpl")),
    ("subseq-cjk", ("新建加密房间", "新房")),
    ("subseq-pinyin", ("xinjianfangjian", "xjfj")),
    ("subseq-spaced-haystack", ("a b c d", "ad")),
    ("subseq-nonadjacent", ("alpha-beta-gamma", "abg")),
    ("miss-absent-char", ("设计评审", "审批")),
    ("miss-wrong-order", ("abc", "cba")),
    ("miss-repeated-char", ("ab", "aa")),
    ("miss-empty-haystack", ("", "a")),
    ("miss-extra-tail", ("room", "rooms")),
    ("subseq-repeat-present", ("aabb", "ab")),
    ("miss-double-need-single", ("ax", "xx")),
    ("exact-digit", ("100", "100")),
    ("prefix-digit", ("1000", "10")),
    ("substring-digit", ("v1000", "10")),
    ("subseq-digit", ("v1x0y0", "100")),
]

matrix(SEARCH_TS, "palette-score-fuzzy-match", (
    "export function scorePaletteFuzzyMatch(text: string, normalizedQuery: string): number | null {",
    "if (!needle) return 0;",
    "if (haystack === needle) return -1;",
    "const index = haystack.indexOf(needle);",
    "if (index === 0) return 0;",
    "if (index > 0) return 1;",
    "if (position < 0) return null;",
    "position += character.length;",
    "return 4;",
), observable_rows(computed_rows(FUZZY_ITEMS, score_fuzzy), score_fuzzy, FUZZY_FAULTS),
    score_fuzzy, FUZZY_FAULTS, gap=500)


# --- commandPaletteSearch.ts: cleanRoomId -------------------------------------

def clean_room_id(value, fault):
    if not isinstance(value, str):
        return str(value) if fault == "accept-non-string" else None
    cleaned = value if fault == "skip-trim" else value.strip()
    if fault == "allow-empty":
        return cleaned
    return cleaned if len(cleaned) > 0 else None


CLEAN_ID_FAULTS = ("accept-non-string", "skip-trim", "allow-empty")

CLEAN_ID_ITEMS = [
    ("none", None),
    ("int-123", 123),
    ("bool-true", True),
    ("empty", ""),
    ("spaces-only", "   "),
    ("tabs-newlines", "\t\n "),
    ("plain-id", "room-1"),
    ("padded-id", "  room-2  "),
    ("unicode-id", " 房间-α "),
    ("tuple-val", ("room-1",)),
]

matrix(SEARCH_TS, "palette-clean-room-id", (
    "export function cleanRoomId(value: unknown): string | null {",
    'if (typeof value !== "string") return null;',
    "const cleaned = value.trim();",
    "return cleaned.length > 0 ? cleaned : null;",
), observable_rows(computed_rows(CLEAN_ID_ITEMS, clean_room_id), clean_room_id, CLEAN_ID_FAULTS),
    clean_room_id, CLEAN_ID_FAULTS, gap=300)


# --- commandPaletteSearch.ts: parsePaletteRecentRoomIds -----------------------

def parse_recents(state, fault):
    raw, limit = state
    if isinstance(raw, str):
        if fault == "skip-json-parse":
            return ()
        try:
            parsed = json.loads(raw)
        except Exception:
            return ()
    else:
        parsed = raw
    if not isinstance(parsed, (list, tuple)):
        return ()
    seen = set()
    result = []
    for candidate in parsed:
        room_id = _clean_room_id(candidate)
        if room_id is None:
            continue
        if fault != "allow-duplicates" and room_id in seen:
            continue
        seen.add(room_id)
        result.append(room_id)
        if fault != "ignore-limit" and len(result) >= limit:
            break
    if fault == "reverse-order":
        result.reverse()
    return tuple(result)


PARSE_RECENTS_FAULTS = ("skip-json-parse", "allow-duplicates", "ignore-limit", "reverse-order")

PARSE_RECENTS_ITEMS = [
    ("invalid-json", ("{bad", 8)),
    ("json-object", ('{"a":1}', 8)),
    ("json-number", ("42", 8)),
    ("json-valid-list", ('["r1","r2"]', 8)),
    ("json-padded-dupes", ('[" r1 ","","r1","r2"]', 8)),
    ("list-mixed-types", ((None, 5, "a", True, " b ", ""), 8)),
    ("list-duplicates", (("r1", "r2", "r1", "r3", "r2"), 8)),
    ("list-over-default-limit", (tuple(f"r{i}" for i in range(12)), 8)),
    ("list-exact-default-limit", (tuple(f"r{i}" for i in range(8)), 8)),
    ("list-custom-limit-2", (("r1", "r2", "r3", "r4"), 2)),
    ("list-custom-limit-3-dupes", (("r1", "r1", "r2", "r3", "r4"), 3)),
    ("list-two-ordered", (("first", "second"), 8)),
    ("non-list-dict", ("not-json-list", 8)),
    ("non-list-none", (None, 8)),
]

matrix(SEARCH_TS, "palette-parse-recent-room-ids", (
    "export function parsePaletteRecentRoomIds(raw: unknown, limit = COMMAND_PALETTE_RECENTS_LIMIT): string[] {",
    "if (!Array.isArray(parsed)) return [];",
    "const roomId = cleanRoomId(candidate);",
    "if (!roomId || seen.has(roomId)) continue;",
    "seen.add(roomId);",
    "result.push(roomId);",
    "if (result.length >= limit) break;",
), observable_rows(computed_rows(PARSE_RECENTS_ITEMS, parse_recents), parse_recents, PARSE_RECENTS_FAULTS),
    parse_recents, PARSE_RECENTS_FAULTS, gap=500)


# --- commandPaletteSearch.ts: recordPaletteRecentRoom -------------------------

def record_recent(state, fault):
    current, room_id, limit = state
    cleaned = _clean_room_id(room_id)
    existing = list(_parse_recents(list(current), limit))
    if cleaned is None:
        return tuple(existing)
    if fault == "append-instead-of-prepend":
        return tuple(([x for x in existing if x != cleaned] + [cleaned])[:limit])
    if fault == "keep-duplicate":
        return tuple(([cleaned] + existing)[:limit])
    if fault == "ignore-limit":
        return tuple([cleaned] + [x for x in existing if x != cleaned])
    return tuple(([cleaned] + [x for x in existing if x != cleaned])[:limit])


RECORD_RECENT_FAULTS = ("append-instead-of-prepend", "keep-duplicate", "ignore-limit")

RECORD_RECENT_ITEMS = [
    ("promote-middle", (("r1", "r2", "r3"), "r2", 8)),
    ("promote-last", (("r1", "r2", "r3"), "r3", 8)),
    ("promote-head-dedup", (("r1", "r2"), "r1", 8)),
    ("prepend-new", (("r1", "r2"), "r3", 8)),
    ("prepend-trimmed", (("r1", "r2"), "  r3  ", 8)),
    ("prepend-evicts-oldest", (tuple(f"r{i}" for i in range(8)), "r9", 8)),
    ("prepend-limit-2", (("r1", "r2"), "r3", 2)),
    ("promote-within-limit-2", (("r1", "r2"), "r2", 2)),
    ("empty-current-add", ((), "r1", 8)),
    ("dedup-input-before-add", (("r1", "r1", "r2"), "r3", 3)),
]

matrix(SEARCH_TS, "palette-record-recent-room", (
    "export function recordPaletteRecentRoom(",
    "const cleaned = cleanRoomId(roomId);",
    "const existing = parsePaletteRecentRoomIds(current, limit);",
    "if (!cleaned) return existing;",
    "return [cleaned, ...existing.filter((id) => id !== cleaned)].slice(0, limit);",
), observable_rows(computed_rows(RECORD_RECENT_ITEMS, record_recent), record_recent, RECORD_RECENT_FAULTS),
    record_recent, RECORD_RECENT_FAULTS, gap=350)


# --- commandPaletteSearch.ts: orderRoomsByRecents -----------------------------

def order_rooms(state, fault):
    room_ids, recent_ids, limit = state
    by_id = {}
    for rid in room_ids:
        if rid not in by_id:
            by_id[rid] = rid
    ordered = []
    used = set()
    if fault != "ignore-recents":
        for rid in _parse_recents(list(recent_ids), limit):
            if rid not in by_id:
                if fault == "phantom-unknown-recent":
                    ordered.append(rid)
                continue
            if rid in used:
                continue
            used.add(rid)
            ordered.append(rid)
    for rid in room_ids:
        if fault != "duplicate-remaining" and rid in used:
            continue
        used.add(rid)
        ordered.append(rid)
    return tuple(ordered)


ORDER_ROOMS_FAULTS = ("ignore-recents", "phantom-unknown-recent", "duplicate-remaining")

ORDER_ROOMS_ITEMS = [
    ("single-recent-first", (("a", "b", "c"), ("c",), 8)),
    ("two-recents-order", (("a", "b", "c", "d"), ("d", "b"), 8)),
    ("unknown-recent-ignored", (("a", "b"), ("gone", "b"), 8)),
    ("only-unknown-recent", (("a", "b"), ("gone", "other"), 8)),
    ("respects-limit", (("a", "b", "c", "d"), ("d", "c", "b"), 2)),
    ("duplicate-in-rooms", (("a", "b", "a", "c"), ("c",), 8)),
    ("duplicate-in-recents", (("a", "b", "c"), ("b", "b", "c"), 8)),
    ("no-recents-keeps-order", (("a", "b", "c"), (), 8)),
    ("all-rooms-recent-reversed", (("a", "b", "c"), ("c", "b", "a"), 8)),
    ("trimmed-recent-id", (("a", "b", "c"), (" c ",), 8)),
]

matrix(SEARCH_TS, "palette-order-rooms-by-recents", (
    "export function orderRoomsByRecents<T extends { id: string }>(",
    "for (const roomId of parsePaletteRecentRoomIds(recentRoomIds, limit)) {",
    "if (!room || used.has(room.id)) continue;",
    "used.add(room.id);",
    "ordered.push(room);",
    "for (const room of rooms) {",
    "if (used.has(room.id)) continue;",
), observable_rows(computed_rows(ORDER_ROOMS_ITEMS, order_rooms), order_rooms, ORDER_ROOMS_FAULTS),
    order_rooms, ORDER_ROOMS_FAULTS, gap=500)


# --- commandPaletteSearch.ts: keyboard index arithmetic -----------------------

def move_active(state, fault):
    current, delta, count = state
    if count <= 0:
        return 0 if fault == "zero-count-returns-zero" else -1
    if fault == "clamp-instead-of-wrap":
        base = current if 0 <= current < count else 0
        return max(0, min(count - 1, base + delta))
    base = current if 0 <= current < count else (0 if delta < 0 else -1)
    if fault == "no-negative-wrap":
        return (base + delta) % count if base + delta >= 0 else base + delta
    return ((base + delta) % count + count) % count


MOVE_FAULTS = ("zero-count-returns-zero", "clamp-instead-of-wrap", "no-negative-wrap")

MOVE_ITEMS = [
    ("empty-down", (0, 1, 0)),
    ("empty-up", (0, -1, 0)),
    ("empty-neg", (-1, 1, 0)),
    ("single-down", (0, 1, 1)),
    ("single-up", (0, -1, 1)),
    ("wrap-forward-last", (2, 1, 3)),
    ("wrap-backward-first", (0, -1, 3)),
    ("mid-forward", (1, 1, 4)),
    ("mid-backward", (2, -1, 4)),
    ("out-of-range-neg-down", (-1, 1, 3)),
    ("out-of-range-neg-up", (-1, -1, 3)),
    ("out-of-range-high-down", (5, 1, 3)),
    ("out-of-range-high-up", (5, -1, 3)),
    ("jump-plus-2-wrap", (2, 2, 3)),
    ("jump-minus-2-wrap", (0, -2, 3)),
    ("count-2-toggle-down", (1, 1, 2)),
    ("count-2-toggle-up", (0, -1, 2)),
]

matrix(SEARCH_TS, "palette-move-active-index", (
    "export function movePaletteActiveIndex(currentIndex: number, delta: number, count: number): number {",
    "if (count <= 0) return -1;",
    "const base = currentIndex >= 0 && currentIndex < count ? currentIndex : delta < 0 ? 0 : -1;",
    "return ((base + delta) % count + count) % count;",
), observable_rows(computed_rows(MOVE_ITEMS, move_active), move_active, MOVE_FAULTS),
    move_active, MOVE_FAULTS, gap=300)


def resolve_active(state, fault):
    current, count = state
    if count <= 0:
        return 0 if fault == "zero-count-zero" else -1
    if current < 0:
        return -1 if fault == "keep-negative" else 0
    if fault == "no-upper-clamp":
        return current
    return min(current, count - 1)


RESOLVE_FAULTS = ("zero-count-zero", "keep-negative", "no-upper-clamp")

RESOLVE_ITEMS = [
    ("empty-neg", (-1, 0)),
    ("empty-zero", (0, 0)),
    ("empty-pos", (3, 0)),
    ("neg-with-items", (-1, 4)),
    ("neg-5-with-single", (-5, 1)),
    ("in-range-0", (0, 3)),
    ("in-range-mid", (2, 5)),
    ("in-range-last", (4, 5)),
    ("overflow-by-1", (3, 3)),
    ("overflow-large", (10, 2)),
    ("overflow-single", (2, 1)),
]

matrix(SEARCH_TS, "palette-resolve-active-index", (
    "export function resolvePaletteActiveIndex(currentIndex: number, count: number): number {",
    "if (count <= 0) return -1;",
    "if (currentIndex < 0) return 0;",
    "return Math.min(currentIndex, count - 1);",
), observable_rows(computed_rows(RESOLVE_ITEMS, resolve_active), resolve_active, RESOLVE_FAULTS),
    resolve_active, RESOLVE_FAULTS, gap=300)


def home_end_dom(state, fault):
    count, index = state
    home = (0 if fault == "empty-home-zero" else -1) if count <= 0 else 0
    end = (0 if fault == "empty-end-zero" else -1) if count <= 0 else count - 1
    dom_id = f"command-palette-option-{index}" if (index >= 0 or fault == "neg-dom-id") else None
    return (home, end, dom_id)


HOME_END_FAULTS = ("empty-home-zero", "empty-end-zero", "neg-dom-id")

HOME_END_ITEMS = [
    ("empty-neg", (0, -1)),
    ("empty-0", (0, 0)),
    ("single-0", (1, 0)),
    ("single-neg", (1, -1)),
    ("five-0", (5, 0)),
    ("five-4", (5, 4)),
    ("ten-7", (10, 7)),
    ("ten-neg", (10, -2)),
]

matrix(SEARCH_TS, "palette-home-end-dom-id", (
    "export function paletteHomeIndex(count: number): number {",
    "return count > 0 ? 0 : -1;",
    "export function paletteEndIndex(count: number): number {",
    "return count > 0 ? count - 1 : -1;",
    "export function paletteOptionDomId(index: number): string | null {",
    "return index >= 0 ? `command-palette-option-${index}` : null;",
), observable_rows(computed_rows(HOME_END_ITEMS, home_end_dom), home_end_dom, HOME_END_FAULTS),
    home_end_dom, HOME_END_FAULTS, gap=300)


# --- commandPaletteSearch.ts: group & shortcut mapping ------------------------

def search_group_for(state, fault):
    kind, cmd_id = state
    if kind == "room" and fault != "room-as-actions":
        return "rooms"
    if kind == "attention" and fault != "attention-as-actions":
        return "attention"
    if kind == "command" and cmd_id in ASSISTANT_COMMAND_IDS and fault != "assistants-as-actions":
        return "assistants"
    return "actions"


GROUP_FAULTS = ("room-as-actions", "attention-as-actions", "assistants-as-actions")

ALL_CMD_IDS = (
    "home", "create-room", "agents", "approvals", "needs-you",
    "shortcuts", "working-assistants", "toggle-theme", "rescan-assistants",
    "settings", "pairing-guide",
)

GROUP_ITEMS = (
    [("room-none", ("room", None)), ("attention-none", ("attention", None)),
     ("room-action-none", ("room-action", None)), ("theme-none", ("theme", None))]
    + [(f"cmd-{cid}", ("command", cid)) for cid in ALL_CMD_IDS]
)

matrix(SEARCH_TS, "palette-search-group-mapping", (
    "export function paletteSearchGroupFor(kind: PaletteRowKind, commandId?: string): PaletteSearchGroupId {",
    'if (kind === "room") return "rooms";',
    'if (kind === "attention") return "attention";',
    '["working-assistants", "agents", "rescan-assistants", "pairing-guide"].includes(commandId ?? "")',
    'return "assistants";',
    'return "actions";',
), observable_rows(computed_rows(GROUP_ITEMS, search_group_for), search_group_for, GROUP_FAULTS),
    search_group_for, GROUP_FAULTS, gap=400)


def row_shortcut(state, fault):
    kind, cmd_id = state
    if kind == "command" and cmd_id == "create-room" and fault != "create-room-enter":
        return "N"
    if kind in ("room", "attention", "command", "room-action", "theme"):
        return None if fault == "drop-enter-shortcut" else "↵"
    return None


SHORTCUT_FAULTS = ("create-room-enter", "drop-enter-shortcut")

SHORTCUT_ITEMS = [
    ("create-room", ("command", "create-room")),
    ("home", ("command", "home")),
    ("agents", ("command", "agents")),
    ("settings", ("command", "settings")),
    ("shortcuts", ("command", "shortcuts")),
    ("approvals", ("command", "approvals")),
    ("rescan", ("command", "rescan-assistants")),
    ("pairing", ("command", "pairing-guide")),
    ("working", ("command", "working-assistants")),
    ("toggle-theme", ("command", "toggle-theme")),
    ("needs-you", ("command", "needs-you")),
    ("room", ("room", None)),
    ("attention", ("attention", None)),
    ("room-action", ("room-action", None)),
    ("theme", ("theme", None)),
]

matrix(SEARCH_TS, "palette-row-shortcut-capsule", (
    "export function paletteRowShortcut(kind: PaletteRowKind, commandId?: string): PaletteRowShortcut {",
    'if (kind === "command" && commandId === "create-room") return "N";',
    'if (kind === "room" || kind === "attention" || kind === "command" || kind === "room-action" || kind === "theme") {',
    'return "↵";',
    "return null;",
), observable_rows(computed_rows(SHORTCUT_ITEMS, row_shortcut), row_shortcut, SHORTCUT_FAULTS),
    row_shortcut, SHORTCUT_FAULTS, gap=300)


# --- commandPaletteSearch.ts: empty state & loading skeleton ------------------

def _clean_query_full(value: str, strip_ctrl: bool = True) -> str:
    text = re.sub(r"\s+", " ", unicodedata.normalize("NFKC", value))
    if strip_ctrl:
        text = re.sub(r"[\x00-\x1f\x7f]", "", text)
    return text.strip()


def empty_state_model(query, fault):
    full = _clean_query_full(query, strip_ctrl=(fault != "keep-control-chars"))
    if fault == "no-label-truncation":
        label = full
    else:
        label = full if len(full) <= EMPTY_STATE_QUERY_LIMIT else f"{full[:EMPTY_STATE_QUERY_LIMIT]}…"
    create_label = f"用「{label}」新建房间" if label else "新建房间"
    if fault == "always-create-name":
        create_name = full[:60]
    elif fault == "no-create-name-cap":
        create_name = full if full else None
    else:
        create_name = full[:60] if full else None
    return (label, create_label, create_name)


EMPTY_FAULTS = ("keep-control-chars", "no-label-truncation", "always-create-name", "no-create-name-cap")

EMPTY_ITEMS = [
    ("empty", ""),
    ("whitespace-only", "   \t\n  "),
    ("control-only", "\x00\x07\x1f\x7f"),
    ("short-ascii", "roadmap"),
    ("short-cjk", "季度复盘"),
    ("fullwidth-collapsed", "Ｒｏｏｍ　　Ｎａｍｅ"),
    ("ctrl-mixed", "ab\x00cd\x1fef"),
    ("exact-24", "a" * 24),
    ("len-25-truncated", "a" * 25),
    ("len-60-exact", "b" * 60),
    ("len-80-capped", "c" * 80),
    ("padded-cjk", "  项目计划  "),
]

matrix(SEARCH_TS, "palette-empty-state-model", (
    "const EMPTY_STATE_QUERY_LIMIT = 24;",
    'return value',
    '.replace(/[\\u0000-\\u001f\\u007f]/gu, "")',
    "if (cleaned.length <= EMPTY_STATE_QUERY_LIMIT) return cleaned;",
    "return `${cleaned.slice(0, EMPTY_STATE_QUERY_LIMIT)}…`;",
    "export function commandPaletteEmptyStateModel(query: string): PaletteEmptyStateModel {",
    'title: "没有找到匹配操作",',
    'clearLabel: "清空搜索词",',
    'createLabel: queryLabel ? `用「${queryLabel}」新建房间` : "新建房间",',
    "createRoomName: fullName.length > 0 ? fullName.slice(0, 60) : null,",
), observable_rows(computed_rows(EMPTY_ITEMS, empty_state_model), empty_state_model, EMPTY_FAULTS),
    empty_state_model, EMPTY_FAULTS, gap=500)


def loading_model(state, fault):
    is_loading, entry_count = state
    if fault == "ignore-entry-count":
        show = is_loading
    elif fault == "never-skeleton":
        show = False
    else:
        show = is_loading and entry_count == 0
    rows = SKELETON_ROW_COUNT if show else 0
    if fault == "wrong-skeleton-count" and show:
        rows = 2
    return (show, rows)


LOADING_FAULTS = ("ignore-entry-count", "never-skeleton", "wrong-skeleton-count")

LOADING_ITEMS = [
    (f"loading-{l}-count-{c}", (l, c))
    for l, c in product((True, False), (0, 1, 5, 12))
]

matrix(SEARCH_TS, "palette-loading-skeleton-model", (
    "export const COMMAND_PALETTE_SKELETON_ROW_COUNT = 4;",
    "const showSkeleton = isLoading && entryCount === 0;",
    "showSkeleton,",
    "skeletonRowCount: showSkeleton ? COMMAND_PALETTE_SKELETON_ROW_COUNT : 0,",
    'statusLabel: "正在加载房间和常用操作",',
), observable_rows(computed_rows(LOADING_ITEMS, loading_model), loading_model, LOADING_FAULTS),
    loading_model, LOADING_FAULTS, gap=300)


# --- CommandPalette.tsx: roomIdFromPath & roomActionEntries -------------------

def room_id_from_path(pathname, fault):
    m = re.match(r"^/rooms/([^/]+)", pathname)
    if not m:
        return None
    raw = m.group(1)
    if fault == "skip-decode":
        return raw
    if fault == "throw-on-bad-percent":
        return unquote(raw)
    try:
        decoded = unquote(raw, errors="strict")
    except UnicodeDecodeError:
        return raw
    return decoded


PATH_FAULTS = ("skip-decode", "throw-on-bad-percent")

PATH_ITEMS = [
    ("root", "/"),
    ("home", "/home"),
    ("agents", "/agents"),
    ("approvals", "/approvals"),
    ("simple-room", "/rooms/abc"),
    ("room-subpath", "/rooms/abc/settings"),
    ("encoded-space", "/rooms/my%20room"),
    ("encoded-cjk", "/rooms/%E6%B5%8B%E8%AF%95"),
    ("invalid-utf8-pct", "/rooms/%E0%A4%A"),
]

matrix(PALETTE_TSX, "palette-room-id-from-path", (
    "function roomIdFromPath(pathname: string): string | null {",
    "const match = /^\\/rooms\\/([^/]+)/.exec(pathname);",
    "if (!match) return null;",
    "return decodeURIComponent(match[1]);",
    "return match[1];",
), observable_rows(computed_rows(PATH_ITEMS, room_id_from_path), room_id_from_path, PATH_FAULTS),
    room_id_from_path, PATH_FAULTS, gap=250)


def room_actions(transport, fault):
    base = ("room-search", "room-invite", "room-rules", "room-activity")
    if transport == "xmtp" and fault != "omit-xmtp-lock":
        return ("room-lock",) + base
    if transport != "xmtp" and fault == "lock-on-hub":
        return ("room-lock",) + base
    return base


ROOM_ACTION_FAULTS = ("omit-xmtp-lock", "lock-on-hub")

matrix(PALETTE_TSX, "palette-room-actions-transport", (
    "function roomActionEntries(room: Room): Extract<PaletteEntry, { kind: \"room-action\" }>[] {",
    '"room-search"',
    '"room-invite"',
    '"room-rules"',
    '"room-activity"',
    'if (room.transport === "xmtp") {',
    'entries.unshift({ kind: "room-action", key: "room-action:lock", id: "room-lock"',
), observable_rows(
    computed_rows([("xmtp", "xmtp"), ("hub", "hub"), ("local", "local")], room_actions),
    room_actions, ROOM_ACTION_FAULTS,
), room_actions, ROOM_ACTION_FAULTS, gap=400)


# --- CommandPalette.tsx: entryScore triage boost ------------------------------

def entry_score(state, fault):
    kind, label, keywords, query = state
    if not query:
        return 0
    triage_terms = ("等", "审批", "卡住", "验收")
    triage_query = any((query in t or t in query) for t in triage_terms)
    if kind == "attention" and triage_query and query in keywords and fault != "drop-triage-boost":
        return -2
    if kind != "attention" and triage_query and query in keywords and fault == "boost-non-attention":
        return -2
    candidates = [label] + keywords.split()
    scores = [score_fuzzy((c, query), None) for c in candidates]
    valid = [s for s in scores if s is not None]
    return min(valid) if valid else None


ENTRY_SCORE_FAULTS = ("drop-triage-boost", "boost-non-attention")

ENTRY_SCORE_ITEMS = [
    ("attention-triage-deng", ("attention", "Alice想接入", "等你处理 审批 拍板", "等")),
    ("attention-triage-shenpi", ("attention", "Alice想接入", "等你处理 审批 拍板", "审批")),
    ("attention-triage-kazhu", ("attention", "项目里的助手卡住了", "等你处理 卡住", "卡住")),
    ("attention-triage-yanshou", ("attention", "待验收事项", "等你处理 验收", "验收")),
    ("attention-non-triage", ("attention", "Alice想接入", "等你处理 审批", "alice")),
    ("command-triage-keyword", ("command", "去等你处理", "等你处理 审批 卡住 验收", "审批")),
    ("command-triage-kazhu", ("command", "去等你处理", "等你处理 审批 卡住 验收", "卡住")),
    ("command-triage-yanshou", ("command", "去等你处理", "等你处理 审批 卡住 验收", "验收")),
    ("command-empty-query", ("command", "去首页", "首页", "")),
    ("room-miss", ("room", "Alpha", "房间 进入", "zzz")),
]

matrix(PALETTE_TSX, "palette-entry-score-triage-boost", (
    "function entryScore(entry: PaletteEntry, query: string): number | null {",
    "if (!query) return 0;",
    'const triageQuery = ["等", "审批", "卡住", "验收"].some((term) => query.includes(term) || term.includes(query));',
    'if (entry.kind === "attention" && triageQuery && entry.keywords.includes(query)) return -2;',
    "return scores.length ? Math.min(...scores) : null;",
), observable_rows(computed_rows(ENTRY_SCORE_ITEMS, entry_score), entry_score, ENTRY_SCORE_FAULTS),
    entry_score, ENTRY_SCORE_FAULTS, gap=300)


# --- CommandPalette.tsx: attentionRowState ------------------------------------

def attention_row_state(state, fault):
    kind, entry_status, has_error, selected, primary_label = state
    if kind == "approval":
        if entry_status == "undo":
            return ("已选好 · 可撤销", "undo")
        if entry_status == "submitting":
            return ("正在提交", "working")
        if entry_status == "succeeded" and fault != "hide-succeeded":
            return ("已处理", "done")
        if has_error and fault != "hide-error":
            return ("未成功 · 可重试", "failed")
    if selected and fault != "ignore-selected":
        return ("已选中", "selected")
    return (primary_label, "intent")


ROW_STATE_FAULTS = ("hide-succeeded", "hide-error", "ignore-selected")

ROW_STATE_ITEMS = [
    ("approval-undo", ("approval", "undo", False, False, "去拍板")),
    ("approval-submitting", ("approval", "submitting", False, False, "去拍板")),
    ("approval-succeeded", ("approval", "succeeded", False, False, "去拍板")),
    ("approval-succeeded-overrides-sel", ("approval", "succeeded", False, True, "去拍板")),
    ("approval-error", ("approval", None, True, False, "去拍板")),
    ("approval-error-overrides-sel", ("approval", None, True, True, "去拍板")),
    ("approval-selected", ("approval", None, False, True, "去拍板")),
    ("approval-default", ("approval", None, False, False, "去拍板")),
    ("blocked-selected", ("blocked", None, False, True, "去看看")),
    ("blocked-ignores-err", ("blocked", None, True, False, "去看看")),
    ("review-selected", ("review", None, False, True, "去验收")),
    ("review-default", ("review", None, False, False, "去验收")),
]

matrix(PALETTE_TSX, "palette-attention-row-state", (
    "function attentionRowState(item: AttentionItemVm):",
    'if (entry?.status === "undo") return { label: "已选好 · 可撤销", tone: "undo" };',
    'if (entry?.status === "submitting") return { label: "正在提交", tone: "working" };',
    'if (entry?.status === "succeeded") return { label: "已处理", tone: "done" };',
    'if (approvalDecisionErrors[item.redemptionId]) return { label: "未成功 · 可重试", tone: "failed" };',
    'if (selectedAttentionIds.includes(item.id)) return { label: "已选中", tone: "selected" };',
    'return { label: item.primaryLabel, tone: "intent" };',
), observable_rows(computed_rows(ROW_STATE_ITEMS, attention_row_state), attention_row_state, ROW_STATE_FAULTS),
    attention_row_state, ROW_STATE_FAULTS, gap=300)


# --- CommandPalette.tsx: keyboard dispatch & IME guard ------------------------

def palette_keydown(state, fault):
    key, composing, key_code, count, hotkeys_armed, has_attention, selected_count = state
    if (composing or key_code == 229) and fault != "ignore-ime":
        return "ime-block"
    if key in ("ArrowDown", "ArrowUp"):
        return "move-wrap" if count > 0 else "arm-only"
    if key == "Home":
        return "jump-home" if (count > 0 and fault != "ignore-home-end") else "arm-only"
    if key == "End":
        return "jump-end" if (count > 0 and fault != "ignore-home-end") else "arm-only"
    if key == "Enter":
        return "execute" if count > 0 else "noop"
    if key == "Escape":
        return "close"
    if key == "*" and has_attention:
        return "toggle-select"
    lowered = key.lower()
    can_triage = (selected_count > 0 or has_attention) if fault == "skip-armed-gate" else (hotkeys_armed and (selected_count > 0 or has_attention))
    if not can_triage:
        return "noop"
    if lowered == "a":
        return "approve"
    if lowered == "r":
        return "reject"
    if lowered == "s":
        return "later"
    return "noop"


KEYDOWN_FAULTS = ("ignore-ime", "ignore-home-end", "skip-armed-gate")

KEYDOWN_ITEMS = [
    ("ime-composing-enter", ("Enter", True, 13, 3, True, True, 1)),
    ("ime-keycode-229-a", ("a", False, 229, 3, True, True, 1)),
    ("ime-composing-esc", ("Escape", True, 27, 3, False, False, 0)),
    ("home-with-entries", ("Home", False, 36, 4, False, False, 0)),
    ("end-with-entries", ("End", False, 35, 4, False, False, 0)),
    ("home-empty", ("Home", False, 36, 0, False, False, 0)),
    ("unarmed-a-blocked", ("a", False, 65, 3, False, True, 0)),
    ("unarmed-r-blocked", ("r", False, 82, 3, False, True, 1)),
    ("unarmed-s-blocked", ("s", False, 83, 3, False, True, 0)),
    ("armed-a-approves", ("a", False, 65, 3, True, True, 0)),
    ("armed-A-approves", ("A", False, 65, 3, True, False, 1)),
    ("armed-r-rejects", ("r", False, 82, 3, True, True, 0)),
    ("armed-s-laters", ("s", False, 83, 3, True, True, 0)),
    ("armed-no-target-noop", ("a", False, 65, 3, True, False, 0)),
    ("star-toggles-attention", ("*", False, 56, 3, False, True, 0)),
    ("star-no-attention-noop", ("*", False, 56, 3, True, False, 0)),
    ("arrow-down-wraps", ("ArrowDown", False, 40, 3, False, False, 0)),
    ("escape-closes", ("Escape", False, 27, 3, False, False, 0)),
]

matrix(PALETTE_TSX, "palette-input-keydown-guards", (
    "if (event.nativeEvent.isComposing || event.nativeEvent.keyCode === 229) {",
    'if (event.key === "ArrowDown" || event.key === "ArrowUp") {',
    'if (event.key === "Home" || event.key === "End") {',
    "const targetIndex = event.key === \"Home\" ? paletteHomeIndex(entries.length) : paletteEndIndex(entries.length);",
    'if (event.key === "Enter" && entries[active]) {',
    'if (event.key === "Escape") {',
    'if (event.key === "*" && activeAttentionItem) {',
    "const canUseTriageHotkeys = hotkeysArmed && (selectedAttentionItems.length > 0 || activeAttentionItem !== null);",
), observable_rows(computed_rows(KEYDOWN_ITEMS, palette_keydown), palette_keydown, KEYDOWN_FAULTS),
    palette_keydown, KEYDOWN_FAULTS, gap=900)


# --- CommandPalette.tsx: summary loading, regex extractors, theme toggle ------

def summary_loading_gate(state, fault):
    pathname, is_pending = state
    if fault == "all-paths-loading":
        return is_pending
    if fault == "never-loading":
        return False
    return pathname == "/approvals" and is_pending


SUMMARY_LOAD_FAULTS = ("all-paths-loading", "never-loading")

SUMMARY_LOAD_ITEMS = [
    (f"{p}-pending-{pend}", (p, pend))
    for p, pend in product(("/approvals", "/home", "/agents", "/rooms/r1"), (True, False))
]

matrix(PALETTE_TSX, "palette-approvals-summary-loading-gate", (
    'const summaryLoading = location.pathname === "/approvals" && summaryQuery.isPending;',
    "const loadingModel = commandPaletteLoadingModel({ isLoading: summaryLoading, entryCount: entries.length });",
), observable_rows(computed_rows(SUMMARY_LOAD_ITEMS, summary_loading_gate), summary_loading_gate, SUMMARY_LOAD_FAULTS),
    summary_loading_gate, SUMMARY_LOAD_FAULTS, gap=200)


def extract_title_names(state, fault):
    kind, title = state
    if fault == "return-empty":
        return ""
    if kind == "approval":
        m = re.match(r"^(.+?)(?:想进入|想接入)", title)
        return m.group(1).strip() if m else ""
    m = re.search(r"里的(.+?)卡住了", title)
    return m.group(1).strip() if m else ""


TITLE_NAME_FAULTS = ("return-empty",)

TITLE_NAME_ITEMS = [
    ("approval-enter", ("approval", "Alice想进入设计房")),
    ("approval-connect", ("approval", "Bob想接入项目房")),
    ("blocked-assistant", ("blocked", "设计房里的Codex卡住了")),
    ("blocked-spaced", ("blocked", "发布房里的 Claude 卡住了")),
]

matrix(PALETTE_TSX, "palette-title-name-extractors", (
    "function approvalNameFromTitle(title: string): string {",
    "return /^(.+?)(?:想进入|想接入)/u.exec(title)?.[1]?.trim() ?? \"\";",
    "function blockedNameFromTitle(title: string): string {",
    "return /里的(.+?)卡住了/u.exec(title)?.[1]?.trim() ?? \"\";",
), observable_rows(computed_rows(TITLE_NAME_ITEMS, extract_title_names), extract_title_names, TITLE_NAME_FAULTS),
    extract_title_names, TITLE_NAME_FAULTS, gap=250)


def palette_entry_group_rank(state, fault):
    kind, cmd_id = state
    if kind == "room":
        g = "rooms"
    elif kind == "attention":
        g = "attention"
    elif kind == "command" and cmd_id in ASSISTANT_COMMAND_IDS and fault != "misplace-assistants":
        g = "assistants"
    else:
        g = "actions"
    return (g, PALETTE_GROUP_ORDER.index(g))


GROUP_RANK_FAULTS = ("misplace-assistants",)

GROUP_RANK_ITEMS = [(f"rank-{cid}", ("command", cid)) for cid in ("working-assistants", "agents", "rescan-assistants", "pairing-guide")]

matrix(PALETTE_TSX, "palette-group-rank-order", (
    '{ id: "rooms", title: "快速切房" },',
    '{ id: "attention", title: "等你处理" },',
    '{ id: "assistants", title: "助手总览" },',
    '{ id: "actions", title: "常用操作" },',
    "function paletteGroupRank(entry: PaletteEntry): number {",
    "return PALETTE_GROUPS.findIndex((group) => group.id === paletteGroupId(entry));",
), observable_rows(computed_rows(GROUP_RANK_ITEMS, palette_entry_group_rank), palette_entry_group_rank, GROUP_RANK_FAULTS),
    palette_entry_group_rank, GROUP_RANK_FAULTS, gap=600)


def theme_toggle_and_counts(state, fault):
    current_theme, pending_approvals, working_count = state
    next_theme = ("dark" if fault == "invert-theme" else "light") if current_theme == "dark" else "dark"
    theme_label = "切换到深色外观" if next_theme == "dark" else "切换到浅色外观"
    approval_label = f"待我拍板 {pending_approvals} 条" if (pending_approvals > 0 and fault != "drop-approval-count") else "待我拍板"
    working_label = f"正在干活的助手 {working_count} 位" if (working_count > 0 and fault != "drop-working-count") else "正在干活的助手"
    return (next_theme, theme_label, approval_label, working_label)


THEME_COUNT_FAULTS = ("invert-theme", "drop-approval-count", "drop-working-count")

THEME_COUNT_ITEMS = [
    (f"{t}-a{a}-w{w}", (t, a, w))
    for t, a, w in product(("dark", "light", "system"), (0, 3), (0, 2))
]

matrix(PALETTE_TSX, "palette-command-labels-theme-counts", (
    'const themeLabel = nextTheme === "dark" ? "切换到深色外观" : "切换到浅色外观";',
    'label: pendingApprovalCount > 0 ? `待我拍板 ${pendingApprovalCount} 条` : "待我拍板",',
    'label: workingCount > 0 ? `正在干活的助手 ${workingCount} 位` : "正在干活的助手",',
    'if (typeof document !== "undefined" && document.documentElement.dataset.theme === "dark") return "light";',
    'return "dark";',
), observable_rows(computed_rows(THEME_COUNT_ITEMS, theme_toggle_and_counts), theme_toggle_and_counts, THEME_COUNT_FAULTS),
    theme_toggle_and_counts, THEME_COUNT_FAULTS, gap=25000)


def palette_css_contract(state, fault):
    viewport_w, reduced_motion = state
    if fault == "drop-tablet-height":
        item_min = 40
    elif viewport_w <= 640:
        item_min = 52
    elif viewport_w <= 1023:
        item_min = 44
    else:
        item_min = 40
    skeleton_min = item_min
    if fault == "keep-motion-reduced":
        transition = "active"
    else:
        transition = "none" if reduced_motion else "active"
    empty_btn_min = 44 if (viewport_w <= 1023 and fault != "drop-empty-touch") else 40
    return (item_min, skeleton_min, transition, empty_btn_min)


CSS_FAULTS = ("drop-tablet-height", "keep-motion-reduced", "drop-empty-touch")

CSS_ITEMS = [
    (f"w{w}-rm-{rm}", (w, rm))
    for w, rm in product((375, 640, 768, 1023, 1280), (False, True))
]

matrix(PALETTE_CSS, "palette-css-touch-and-reduced-motion", (
    "@media (max-width: 1023px) {",
    ".command-palette__item { min-height: 44px; }",
    "@media (max-width: 640px) {",
    ".command-palette__item { min-height: 52px;",
    "@media (prefers-reduced-motion: reduce) {",
    ".command-palette__item { transition: none; }",
    ".command-palette__item:active { transform: none; }",
    ".command-palette__skeleton-row { min-height: 44px; }",
    ".command-palette__empty-action { min-height: 44px; }",
    ".command-palette__skeleton-row { min-height: 52px; }",
), observable_rows(computed_rows(CSS_ITEMS, palette_css_contract), palette_css_contract, CSS_FAULTS),
    palette_css_contract, CSS_FAULTS, gap=900)


# --- CommandPalette.tsx: privacy note & skeleton rendering wiring -------------

def palette_privacy_empty_wiring(state, fault):
    entries_len, show_skeleton, query_label = state
    if entries_len > 0 or show_skeleton:
        return "list"
    if query_label and fault != "drop-empty-escapes":
        return "empty-with-escapes"
    return "empty-plain"


WIRING_FAULTS = ("drop-empty-escapes",)

WIRING_ITEMS = [
    ("no-entries-with-query", (0, False, "abc")),
    ("no-entries-cjk-query", (0, False, "不存在")),
    ("no-entries-truncated-query", (0, False, "a" * 24 + "…")),
]

matrix(PALETTE_TSX, "palette-privacy-and-empty-escapes-dom", (
    '<p className="command-palette__privacy">',
    "<span>{COMMAND_PALETTE_PRIVACY_NOTE}</span>",
    "{loadingModel.showSkeleton && (",
    "emptyStateModel.queryLabel ? (",
    "{emptyStateModel.clearLabel}",
    "continueAfterClose(() => onCreateRoom(emptyStateModel.createRoomName ?? undefined));",
    "{emptyStateModel.createLabel}",
), observable_rows(computed_rows(WIRING_ITEMS, palette_privacy_empty_wiring), palette_privacy_empty_wiring, WIRING_FAULTS),
    palette_privacy_empty_wiring, WIRING_FAULTS, gap=8000)


# --- RoomSearch.tsx: encrypted search ran, empty state, privacy note ----------

def room_search_state(state, fault):
    encrypted, current_query, submitted_query, is_searching, has_error, results_len = state
    cur = current_query.strip()
    sub = submitted_query.strip()
    if encrypted:
        ran = bool(cur) if fault != "require-submit-encrypted" else bool(sub and sub == cur)
    else:
        ran = bool(sub and sub == cur) if fault != "auto-run-plaintext" else bool(cur)
    show_empty = ran and not is_searching and not has_error and results_len == 0
    if fault == "empty-on-error" and has_error:
        show_empty = True
    return (ran, show_empty)


ROOM_SEARCH_FAULTS = ("require-submit-encrypted", "auto-run-plaintext", "empty-on-error")

ROOM_SEARCH_ITEMS = [
    ("enc-live-empty", (True, "hi", "", False, False, 0)),
    ("enc-live-results", (True, "hi", "", False, False, 2)),
    ("enc-live-error", (True, "hi", "", False, True, 0)),
    ("enc-live-searching", (True, "hi", "", True, False, 0)),
    ("enc-blank", (True, "   ", "", False, False, 0)),
    ("plain-unsubmitted", (False, "hi", "", False, False, 0)),
    ("plain-mismatch", (False, "hi2", "hi", False, False, 0)),
    ("plain-submitted-empty", (False, "hi", "hi", False, False, 0)),
    ("plain-submitted-error", (False, "hi", "hi", False, True, 0)),
    ("plain-submitted-results", (False, "hi", "hi", False, False, 3)),
]

matrix(ROOM_SEARCH, "room-search-ran-and-empty-state", (
    "const currentQuery = search.searchQuery.trim();",
    "const searchRan = encrypted ? Boolean(currentQuery) : Boolean(submittedQuery && submittedQuery === currentQuery);",
    "const showEmpty = searchRan && !search.isSearching && !search.searchError && search.searchResults.length === 0;",
    "COMMAND_PALETTE_PRIVACY_NOTE",
), observable_rows(computed_rows(ROOM_SEARCH_ITEMS, room_search_state), room_search_state, ROOM_SEARCH_FAULTS),
    room_search_state, ROOM_SEARCH_FAULTS, gap=5500)


def room_search_step_index(state, fault):
    active_index, delta, count = state
    if count == 0:
        return None
    base = active_index if active_index >= 0 else (-1 if delta > 0 else 0)
    if fault == "clamp-step":
        return max(0, min(count - 1, base + delta))
    return (base + delta + count) % count


STEP_FAULTS = ("clamp-step",)

STEP_ITEMS = [
    ("next-from-none", (-1, 1, 3)),
    ("prev-from-none", (-1, -1, 3)),
    ("wrap-next", (2, 1, 3)),
    ("wrap-prev", (0, -1, 3)),
]

matrix(ROOM_SEARCH, "room-search-step-result-wrap", (
    "function stepResult(delta: -1 | 1) {",
    "if (count === 0) return;",
    "const base = activeResultIndex >= 0 ? activeResultIndex : delta > 0 ? -1 : 0;",
    "selectResult((base + delta + count) % count);",
), observable_rows(computed_rows(STEP_ITEMS, room_search_step_index), room_search_step_index, STEP_FAULTS),
    room_search_step_index, STEP_FAULTS, gap=250)


def room_search_coverage(state, fault):
    has_range, count, sender_options_len, encrypted = state
    if not encrypted:
        return ("hidden", False)
    if has_range:
        text = "range+privacy" if fault != "drop-privacy-range" else "range"
    else:
        text = "empty+privacy" if fault != "drop-privacy-empty" else "empty"
    show_sender = sender_options_len > 0 and fault != "hide-sender-filter"
    return (text, show_sender)


COV_FAULTS = ("drop-privacy-range", "drop-privacy-empty", "hide-sender-filter")

COV_ITEMS = [
    ("enc-range-senders", (True, 10, 2, True)),
    ("enc-range-no-senders", (True, 10, 0, True)),
    ("enc-empty-senders", (False, 0, 1, True)),
    ("enc-empty-no-senders", (False, 0, 0, True)),
]

matrix(ROOM_SEARCH, "room-search-encrypted-coverage-privacy", (
    "{encrypted && search.xmtpSenderOptions.length > 0 && <select className=\"input\" aria-label=\"按发送者过滤\"",
    "{encrypted && <p className=\"search-coverage\">",
    "搜索这间房间已加载的 ${range.count} 条消息（${dates}）。${COMMAND_PALETTE_PRIVACY_NOTE}",
    "这间房间暂时没有已加载的消息。${COMMAND_PALETTE_PRIVACY_NOTE}",
), observable_rows(computed_rows(COV_ITEMS, room_search_coverage), room_search_coverage, COV_FAULTS),
    room_search_coverage, COV_FAULTS, gap=600)


# --- CreateRoomDrawer.tsx: placeholder, overrides, initialRoomName preset -----

def drawer_placeholder(state, fault):
    key, name = state
    if key is None:
        return "给这个讨论起个名字"
    normalized = f"{key} {name}".lower()
    if fault == "skip-review":
        pass
    elif any(t in normalized for t in ("code_review", "review", "评审")):
        return "本周代码评审"
    if any(t in normalized for t in ("brainstorm", "头脑", "创意")):
        return "新功能头脑风暴"
    if any(t in normalized for t in ("debate", "辩论")):
        return "方案利弊讨论"
    if fault != "skip-dev" and any(t in normalized for t in ("dev_team", "开发", "架构")):
        return "本周开发协作"
    return "给这个讨论起个名字"


PLACEHOLDER_FAULTS = ("skip-review", "skip-dev")

PLACEHOLDER_ITEMS = [
    ("code-review-key", ("code_review", "通用")),
    ("review-name", ("custom", "代码评审")),
    ("dev-team-key", ("dev_team", "协作")),
    ("arch-name", ("custom", "系统架构")),
    ("dev-cn", ("custom", "后端开发")),
]

matrix(CREATE_DRAWER, "create-drawer-room-name-placeholder", (
    "function roomNamePlaceholder(template: RoomTemplateInfo | null): string {",
    'if (!template) return "给这个讨论起个名字";',
    'return "本周代码评审";',
    'return "新功能头脑风暴";',
    'return "方案利弊讨论";',
    'return "本周开发协作";',
), observable_rows(computed_rows(PLACEHOLDER_ITEMS, drawer_placeholder), drawer_placeholder, PLACEHOLDER_FAULTS),
    drawer_placeholder, PLACEHOLDER_FAULTS, gap=350)


def drawer_preset_name(state, fault):
    initial_name, first_tpl_name = state
    preset = initial_name.strip() if isinstance(initial_name, str) else ""
    if preset and fault != "ignore-initial-room-name":
        return (preset, True)
    if fault == "blank-initial-marks-edited":
        return (f"default:{first_tpl_name}", True)
    return (f"default:{first_tpl_name}", False)


PRESET_FAULTS = ("ignore-initial-room-name", "blank-initial-marks-edited")

PRESET_ITEMS = [
    ("none", (None, "评审模板")),
    ("empty", ("", "评审模板")),
    ("spaces", ("   ", "评审模板")),
    ("preset-ascii", ("Q4 Plan", "评审模板")),
    ("preset-padded", ("  季度复盘  ", "评审模板")),
    ("preset-long", ("a" * 60, "头脑风暴")),
]

matrix(CREATE_DRAWER, "create-drawer-initial-room-name-preset", (
    "initialRoomName?: string | null;",
    'const presetName = initialRoomName?.trim() ?? "";',
    "if (presetName) { setRoomName(presetName); setNameEdited(true); } else { setRoomName(defaultRoomName(first.name)); }",
    "setInitialized(true);",
), observable_rows(computed_rows(PRESET_ITEMS, drawer_preset_name), drawer_preset_name, PRESET_FAULTS),
    drawer_preset_name, PRESET_FAULTS, gap=4500)


def drawer_template_overrides(state, fault):
    scopes, notes, max_rounds = state
    clean_scopes = tuple(
        (k.strip().lower(), v)
        for k, v in scopes
        if k.strip()
    )
    if fault == "keep-empty-scope":
        clean_scopes = tuple((k.strip().lower(), v) for k, v in scopes)
    clean_notes = tuple(n.strip() for n in notes if n.strip()) if fault != "keep-empty-note" else tuple(n.strip() for n in notes)
    rounds = max_rounds if (max_rounds and fault != "drop-max-rounds") else None
    return (clean_scopes, clean_notes, rounds)


OVERRIDE_FAULTS = ("keep-empty-scope", "keep-empty-note", "drop-max-rounds")

OVERRIDE_ITEMS = [
    ("normal", (((" File.Read ", "allow"),), ("note 1",), 5)),
    ("empty-scope-dropped", ((("", "deny"), ("  ", "ask"), ("Net", "allow")), ("ok",), None)),
    ("empty-note-dropped", ((("fs", "allow"),), ("  ", "", "keep"), None)),
    ("all-trimmed-with-rounds", ((("  API  ", "ask"),), ("", " rule "), 3)),
]

matrix(CREATE_DRAWER, "create-drawer-build-template-overrides", (
    "export function buildTemplateOverrides(draft: TemplateOverrideDraft) {",
    ".map(([k, v]) => [k.trim().toLowerCase(), v] as const)",
    ".filter(([k]) => k),",
    "notes: draft.house_rules.notes.map((n) => n.trim()).filter(Boolean),",
    "...(draft.default_max_rounds ? { default_max_rounds: draft.default_max_rounds } : {}),",
), observable_rows(computed_rows(OVERRIDE_ITEMS, drawer_template_overrides), drawer_template_overrides, OVERRIDE_FAULTS),
    drawer_template_overrides, OVERRIDE_FAULTS, gap=300)


def drawer_submit_gate(state, fault):
    room_name, selected_key, customizing, has_draft = state
    trimmed = room_name.strip()
    if not trimmed and fault != "allow-empty-name":
        return "reject-empty"
    if selected_key and customizing and has_draft and fault != "skip-overrides":
        return "create-template-with-overrides"
    if selected_key:
        return "create-template"
    return "create-blank"


SUBMIT_FAULTS = ("allow-empty-name", "skip-overrides")

SUBMIT_ITEMS = [
    ("empty-name", ("", "tpl", False, True)),
    ("spaces-name", ("   ", None, False, False)),
    ("tpl-overrides", ("Room", "tpl", True, True)),
    ("tpl-no-custom", ("Room", "tpl", False, True)),
    ("tpl-no-draft", ("Room", "tpl", True, False)),
    ("blank-room", ("Room", None, False, False)),
]

matrix(CREATE_DRAWER, "create-drawer-submit-gate", (
    "const trimmedName = roomName.trim();",
    "if (!trimmedName) {",
    'setError("请输入房间名称。");',
    "selectedTplKey && customizing && overrideDraft",
    "? buildTemplateOverrides(overrideDraft)",
    "selectedTplKey",
    "? await createRoomFromTemplate(selectedTplKey, trimmedName, overrides)",
    ": await createRoom(trimmedName, roomDesc.trim() || undefined);",
), observable_rows(computed_rows(SUBMIT_ITEMS, drawer_submit_gate), drawer_submit_gate, SUBMIT_FAULTS),
    drawer_submit_gate, SUBMIT_FAULTS, gap=300)


# --- workspaceUiStore.ts, AppShell.tsx, HomePage.tsx --------------------------

def ui_store_transition(state, fault):
    action, initial_name = state
    if action == "close":
        if fault == "close-leaks-name":
            return (False, initial_name)
        return (False, None)
    if fault == "open-accepts-nonstring":
        trimmed = str(initial_name).strip() if initial_name is not None else ""
    else:
        trimmed = initial_name.strip() if isinstance(initial_name, str) else ""
    if fault == "open-keeps-empty-str":
        return (True, trimmed)
    return (True, trimmed if trimmed else None)


STORE_FAULTS = ("close-leaks-name", "open-accepts-nonstring", "open-keeps-empty-str")

STORE_ITEMS = [
    ("open-none", ("open", None)),
    ("open-empty", ("open", "")),
    ("open-whitespace", ("open", "   \t  ")),
    ("open-event-object", ("open", (("type", "click"),))),
    ("open-number", ("open", 123)),
    ("open-valid", ("open", "新房间")),
    ("open-trimmed", ("open", "  季度规划  ")),
    ("close-clears-preset", ("close", "旧预填")),
    ("close-from-none", ("close", None)),
]

matrix(UI_STORE, "workspace-ui-store-create-room-initial-name", (
    "createRoomInitialName: string | null;",
    "openCreateRoom: (initialName?: string | null) => void;",
    'const trimmed = typeof initialName === "string" ? initialName.trim() : "";',
    "set({ createRoomOpen: true, createRoomInitialName: trimmed ? trimmed : null });",
    "closeCreateRoom: () => set({ createRoomOpen: false, createRoomInitialName: null }),",
), observable_rows(computed_rows(STORE_ITEMS, ui_store_transition), ui_store_transition, STORE_FAULTS),
    ui_store_transition, STORE_FAULTS, gap=300)


def appshell_preset_prop(passed_name, fault):
    return None if fault == "drop-initial-prop" else passed_name


APPSHELL_FAULTS = ("drop-initial-prop",)

matrix(APP_SHELL, "app-shell-passes-create-room-initial-name", (
    "const createRoomInitialName = useWorkspaceUiStore((state) => state.createRoomInitialName);",
    "<CreateRoomDrawer open={createRoomOpen} onClose={closeCreateRoom} initialRoomName={createRoomInitialName} />",
), observable_rows(
    computed_rows([("preset-name", "新讨论"), ("null-name", None)], appshell_preset_prop),
    appshell_preset_prop, APPSHELL_FAULTS,
), appshell_preset_prop, APPSHELL_FAULTS, gap=14000)


def home_click_arg(event_obj, fault):
    return event_obj if fault == "leak-click-event" else None


HOME_FAULTS = ("leak-click-event",)

matrix(HOME_PAGE, "home-page-create-room-zero-arg-click", (
    '<button type="button" className="wb-home-ask" onClick={() => openCreateRoom()}>',
    "新建房间",
), observable_rows(
    computed_rows([("click-event", "MouseEvent"), ("touch-event", "PointerEvent")], home_click_arg),
    home_click_arg, HOME_FAULTS,
), home_click_arg, HOME_FAULTS, gap=150)


# --- Extra thorough cross-matrix coverage for Wave 185C pure invariants -------

def recent_order_score_composite(state, fault):
    rooms, recents, query = state
    norm = _nfkc_lower_compact(query)
    if not norm:
        ordered = order_rooms((rooms, recents, RECENTS_LIMIT), None)
        if fault == "ignore-recents-zero-state":
            return rooms
        return ordered
    matched = []
    for r in rooms:
        s = score_fuzzy((r, norm), None)
        if s is not None:
            matched.append((s, r))
    if fault == "skip-fuzzy-sort":
        return tuple(r for _, r in matched)
    matched.sort(key=lambda pair: (pair[0], pair[1]))
    return tuple(r for _, r in matched)


COMP_FAULTS = ("ignore-recents-zero-state", "skip-fuzzy-sort")

COMP_ITEMS = [
    ("zero-promote-c", (("a", "b", "c"), ("c",), "")),
    ("zero-promote-cb", (("a", "b", "c", "d"), ("c", "b"), "")),
    ("zero-drop-deleted", (("a", "b"), ("deleted", "b"), "")),
    ("zero-spaces-query", (("alpha", "beta"), ("beta",), "   ")),
    ("query-exact-beats-prefix", (("room-a", "room"), (), "room")),
    ("query-prefix-beats-sub", (("my-plan", "plan-q4"), (), "plan")),
    ("query-sub-beats-subseq", (("p-l-a-n", "myplan"), (), "plan")),
    ("query-fullwidth-exact", (("abc", "abcdef"), (), "ＡＢＣ")),
    ("query-cjk-rank", (("讨论房间", "房间", "我的房间"), (), "房间")),
    ("query-mixed-spaces", (("x-y-z", "xyz"), (), "X Y Z")),
]

matrix(SEARCH_TS, "palette-zero-state-and-fuzzy-ranking", (
    "export function normalizePaletteQuery(value: string): string {",
    "export function scorePaletteFuzzyMatch(text: string, normalizedQuery: string): number | null {",
    "export function orderRoomsByRecents<T extends { id: string }>(",
), observable_rows(computed_rows(COMP_ITEMS, recent_order_score_composite), recent_order_score_composite, COMP_FAULTS),
    recent_order_score_composite, COMP_FAULTS, gap=3000)


def palette_key_nav_sequence(state, fault):
    start, keys, count = state
    idx = start
    for k in keys:
        if k == "Home":
            idx = 0 if count > 0 else -1
        elif k == "End":
            idx = count - 1 if count > 0 else -1
        elif k == "Down":
            idx = move_active((idx, 1, count), "clamp-instead-of-wrap" if fault == "clamp-down" else None)
        elif k == "Up":
            idx = move_active((idx, -1, count), "no-negative-wrap" if fault == "broken-up" else None)
    return idx


SEQ_FAULTS = ("clamp-down", "broken-up")

SEQ_ITEMS = [
    ("wrap-down-3", (2, ("Down",), 3)),
    ("wrap-up-3", (0, ("Up",), 3)),
    ("home-then-up", (2, ("Home", "Up"), 4)),
    ("end-then-down", (0, ("End", "Down"), 4)),
    ("down-down-wrap", (1, ("Down", "Down"), 3)),
    ("up-up-wrap", (1, ("Up", "Up"), 3)),
    ("down-up-roundtrip", (0, ("Up", "Down"), 5)),
    ("end-down-down", (1, ("End", "Down", "Down"), 3)),
    ("home-up-up", (2, ("Home", "Up", "Up"), 3)),
    ("single-down-up", (0, ("Down", "Up"), 1)),
    ("two-items-down-wrap", (1, ("Down",), 2)),
    ("two-items-up-wrap", (0, ("Up",), 2)),
]

matrix(SEARCH_TS, "palette-keyboard-nav-sequences", (
    "export function movePaletteActiveIndex(currentIndex: number, delta: number, count: number): number {",
    "export function paletteHomeIndex(count: number): number {",
    "export function paletteEndIndex(count: number): number {",
), observable_rows(computed_rows(SEQ_ITEMS, palette_key_nav_sequence), palette_key_nav_sequence, SEQ_FAULTS),
    palette_key_nav_sequence, SEQ_FAULTS, gap=500)


def palette_recent_privacy_roundtrip(state, fault):
    initial, opened_rooms, limit = state
    recents = _parse_recents(list(initial), limit)
    for rid in opened_rooms:
        recents = record_recent((recents, rid, limit), "append-instead-of-prepend" if fault == "append" else None)
    encoded = json.dumps(list(recents), ensure_ascii=False)
    decoded = _parse_recents(encoded, limit)
    return decoded


ROUNDTRIP_FAULTS = ("append",)

ROUNDTRIP_ITEMS = [
    ("open-seq-1", ((), ("a", "b", "c"), 8)),
    ("open-revisit", (("a", "b", "c"), ("c", "b"), 8)),
    ("open-with-blanks", (("a",), ("", "  ", "b", "a"), 8)),
    ("open-evict-limit-3", (("a", "b", "c"), ("d", "e"), 3)),
    ("open-evict-default-8", (tuple(f"r{i}" for i in range(6)), ("r6", "r7", "r8", "r9"), 8)),
    ("open-revisit-no-evict", (("a", "b", "c"), ("c",), 3)),
    ("open-trimmed-dedup", (("a", "b"), (" a ", "b "), 8)),
    ("open-cjk-ids", ((), ("研发", "产品", "设计"), 8)),
]

matrix(SEARCH_TS, "palette-recents-serialize-roundtrip", (
    "export function serializePaletteRecentRoomIds(roomIds: readonly string[]): string {",
    "return JSON.stringify(parsePaletteRecentRoomIds(roomIds));",
    "export function recordPaletteRecentRoom(",
), observable_rows(computed_rows(ROUNDTRIP_ITEMS, palette_recent_privacy_roundtrip), palette_recent_privacy_roundtrip, ROUNDTRIP_FAULTS),
    palette_recent_privacy_roundtrip, ROUNDTRIP_FAULTS, gap=300)


# --- Cross-product checks on pure domain predicates ---------------------------

def palette_kind_group_shortcut(state, fault):
    kind, cmd_id = state
    group = search_group_for((kind, cmd_id), "assistants-as-actions" if fault == "bad-group" else None)
    sc = row_shortcut((kind, cmd_id), "create-room-enter" if fault == "bad-shortcut" else None)
    return (group, sc)


KGS_FAULTS = ("bad-group", "bad-shortcut")

KGS_ITEMS = [
    ("cmd-create-room", ("command", "create-room")),
    ("cmd-working-assistants", ("command", "working-assistants")),
    ("cmd-agents", ("command", "agents")),
    ("cmd-rescan-assistants", ("command", "rescan-assistants")),
    ("cmd-pairing-guide", ("command", "pairing-guide")),
]

matrix(SEARCH_TS, "palette-group-shortcut-combined", (
    "export function paletteSearchGroupFor(kind: PaletteRowKind, commandId?: string): PaletteSearchGroupId {",
    "export function paletteRowShortcut(kind: PaletteRowKind, commandId?: string): PaletteRowShortcut {",
), observable_rows(computed_rows(KGS_ITEMS, palette_kind_group_shortcut), palette_kind_group_shortcut, KGS_FAULTS),
    palette_kind_group_shortcut, KGS_FAULTS, gap=900)


def palette_fuzzy_boundary_pairs(state, fault):
    text, query = state
    norm = _nfkc_lower_compact(query)
    return score_fuzzy((text, norm), "skip-exact-score" if fault == "no-exact" else None)


FBP_FAULTS = ("no-exact",)

FBP_ITEMS = [
    ("pair-home", ("home", "HOME")),
    ("pair-agents", ("agents", "ＡＧＥＮＴＳ")),
    ("pair-settings", ("设置", " 设 置 ")),
    ("pair-approvals", ("待我拍板", "待我拍板")),
    ("pair-theme", ("深色模式", "深色　模式")),
    ("pair-room", ("设计评审", "设 计 评 审")),
    ("pair-create", ("新建房间", "ＮＥＷ".replace("ＮＥＷ", "新建房间"))),
    ("pair-rescan", ("重扫电脑助手", "重扫电脑助手")),
    ("pair-pairing", ("去电脑助手接入", "去电脑助手接入")),
    ("pair-shortcuts", ("打开快捷键说明", "打开快捷键说明")),
    ("pair-light", ("浅色模式", "浅色模式")),
    ("pair-system", ("跟随系统", "跟随系统")),
    ("pair-lock", ("锁上这个房间", "锁上这个房间")),
    ("pair-search", ("搜索这个房间", "搜索这个房间")),
    ("pair-invite", ("邀请进这个房间", "邀请进这个房间")),
    ("pair-rules", ("打开房间规则", "打开房间规则")),
    ("pair-activity", ("打开房间活动", "打开房间活动")),
    ("pair-attention", ("等你处理", " 等 你 处 理 ")),
    ("pair-empty-exact", ("", "")),
]

# Drop empty-exact since empty query returns 0 rather than -1
FBP_ITEMS = [item for item in FBP_ITEMS if item[0] != "pair-empty-exact"]

matrix(SEARCH_TS, "palette-fuzzy-exact-match-commands", (
    "export function normalizePaletteQuery(value: string): string {",
    "export function scorePaletteFuzzyMatch(text: string, normalizedQuery: string): number | null {",
    "if (haystack === needle) return -1;",
), observable_rows(computed_rows(FBP_ITEMS, palette_fuzzy_boundary_pairs), palette_fuzzy_boundary_pairs, FBP_FAULTS),
    palette_fuzzy_boundary_pairs, FBP_FAULTS, gap=900)


def palette_no_eng_terms_in_ui_copy(text, fault):
    if fault == "invert":
        return not contains_eng_term(text, None)
    return contains_eng_term(text, None)


UI_COPY_FAULTS = ("invert",)

UI_COPY_ITEMS = [
    ("group-rooms", "快速切房"),
    ("group-attention", "等你处理"),
    ("group-assistants", "助手总览"),
    ("group-actions", "常用操作"),
    ("privacy-note", PRIVACY_NOTE),
    ("empty-title", "没有找到匹配操作"),
    ("empty-detail", "试试换个说法，或清空搜索词看看常用操作。"),
    ("empty-clear", "清空搜索词"),
    ("empty-create", "新建房间"),
    ("loading-status", "正在加载房间和常用操作"),
    ("cmd-home", "去首页"),
    ("cmd-create", "新建房间"),
    ("cmd-needs-you", "去等你处理"),
    ("cmd-agents", "去助手页"),
    ("cmd-pairing", "去电脑助手接入"),
    ("cmd-settings", "打开设置"),
    ("cmd-shortcuts", "打开快捷键说明"),
    ("cmd-approvals", "待我拍板"),
    ("cmd-working", "正在干活的助手"),
    ("cmd-rescan", "重扫电脑助手"),
    ("action-lock", "锁上这个房间"),
    ("action-search", "搜索这个房间"),
    ("action-invite", "邀请进这个房间"),
    ("action-rules", "打开房间规则"),
    ("action-activity", "打开房间活动"),
    ("theme-light", "浅色模式"),
    ("theme-dark", "深色模式"),
    ("theme-system", "跟随系统"),
    ("room-search-ph", "本机搜索加密消息…"),
    ("room-search-empty", "这台设备已解开的消息里没有找到"),
    ("drawer-privacy", "私密房间"),
]

matrix(SEARCH_TS, "palette-ui-copy-plain-language", (
    "export const COMMAND_PALETTE_PRIVACY_NOTE =",
    '"只在这台电脑已解锁的消息里查找，平台看不到聊天内容";',
    "export function containsEngineeringTerm(text: string): boolean {",
), observable_rows(computed_rows(UI_COPY_ITEMS, palette_no_eng_terms_in_ui_copy), palette_no_eng_terms_in_ui_copy, UI_COPY_FAULTS),
    palette_no_eng_terms_in_ui_copy, UI_COPY_FAULTS, gap=900)


def palette_recent_badge_visibility(state, fault):
    kind, normalized_query, room_id, recents = state
    if fault == "show-while-searching":
        return kind == "room" and (room_id in recents)
    if fault == "show-on-non-room":
        return (not normalized_query) and (room_id in recents)
    return kind == "room" and (not normalized_query) and (room_id in recents)


BADGE_FAULTS = ("show-while-searching", "show-on-non-room")

BADGE_ITEMS = [
    ("room-zero-recent", ("room", "", "r1", ("r1", "r2"))),
    ("room-zero-not-recent", ("room", "", "r3", ("r1", "r2"))),
    ("room-searching-recent", ("room", "r", "r1", ("r1", "r2"))),
    ("cmd-zero-recent-id", ("command", "", "r1", ("r1",))),
    ("attention-zero-recent-id", ("attention", "", "r1", ("r1",))),
    ("theme-zero-recent-id", ("theme", "", "r1", ("r1",))),
    ("room-action-zero-recent-id", ("room-action", "", "r1", ("r1",))),
]

matrix(PALETTE_TSX, "palette-recent-badge-visibility", (
    '{entry.kind === "room" && !normalizedQuery && isRecentRoom(entry.id, recentRoomIds) && (',
    '<span className="command-palette__recent">最近</span>',
), observable_rows(computed_rows(BADGE_ITEMS, palette_recent_badge_visibility), palette_recent_badge_visibility, BADGE_FAULTS),
    palette_recent_badge_visibility, BADGE_FAULTS, gap=150)


def palette_aria_activedescendant(state, fault):
    count, active = state
    if fault == "dangling-on-empty":
        return f"command-palette-option-{active}"
    if count <= 0 or active < 0 or active >= count:
        return None
    return f"command-palette-option-{active}"


ARIA_FAULTS = ("dangling-on-empty",)

ARIA_ITEMS = [
    ("empty-0", (0, 0)),
    ("empty-neg", (0, -1)),
    ("oob-high", (2, 5)),
    ("oob-neg", (2, -1)),
]

matrix(PALETTE_TSX, "palette-aria-activedescendant-bounded", (
    "const activeOptionId = entries[active] ? (paletteOptionDomId(active) ?? undefined) : undefined;",
    'role="combobox"',
    "aria-activedescendant={activeOptionId}",
), observable_rows(computed_rows(ARIA_ITEMS, palette_aria_activedescendant), palette_aria_activedescendant, ARIA_FAULTS),
    palette_aria_activedescendant, ARIA_FAULTS, gap=2500)


# --- CommandPalette.tsx: kind/default ranks, zero-state sort, viewer filter ---

KIND_RANK = {"attention": 0, "command": 1, "room-action": 2, "room": 3, "theme": 4}


def entry_ranks(kind, fault):
    k_rank = KIND_RANK[kind]
    if fault == "swap-room-command":
        if kind == "room":
            d_rank = 0
        elif kind == "command":
            d_rank = -1
        else:
            d_rank = k_rank + 1
    elif fault == "flatten-default-rank":
        d_rank = 0
    else:
        if kind == "room":
            d_rank = -1
        elif kind == "command":
            d_rank = 0
        else:
            d_rank = k_rank + 1
    return (k_rank, d_rank)


RANK_FAULTS = ("swap-room-command", "flatten-default-rank")
RANK_ITEMS = [(f"kind-{k}", k) for k in ("attention", "command", "room-action", "room", "theme")]

matrix(PALETTE_TSX, "palette-entry-kind-and-default-rank", (
    "function entryKindRank(entry: PaletteEntry): number {",
    'case "attention": return 0;',
    'case "command": return 1;',
    'case "room-action": return 2;',
    'case "room": return 3;',
    'case "theme": return 4;',
    "function defaultRank(entry: PaletteEntry): number {",
    'if (entry.kind === "room") return -1;',
    'if (entry.kind === "command") return 0;',
    "return entryKindRank(entry) + 1;",
), observable_rows(computed_rows(RANK_ITEMS, entry_ranks), entry_ranks, RANK_FAULTS),
    entry_ranks, RANK_FAULTS, gap=400)


def working_target_filter(state, fault):
    role, work_state, seat_name = state
    if role == "viewer" and fault != "allow-viewer":
        return None
    if work_state != "working" and fault != "allow-non-working":
        return None
    cleaned = seat_name.strip() if isinstance(seat_name, str) else ""
    if not cleaned:
        return "" if fault == "empty-seat-fallback" else "一位助手"
    return cleaned


WORK_FILTER_FAULTS = ("allow-viewer", "allow-non-working", "empty-seat-fallback")
WORK_FILTER_ITEMS = [
    (f"{r}-{ws}-{label}", (r, ws, name))
    for r, ws, (label, name) in product(
        ("owner", "member", "viewer"),
        ("working", "idle", "blocked", "needs_review"),
        (("named", "Codex"), ("blank", "   ")),
    )
]

matrix(PALETTE_TSX, "palette-working-assistant-viewer-filter", (
    "function workingAssistantTargets(summary: HomeSummaryResponse): WorkingAssistantTarget[] {",
    'if (!roomSummary || roomSummary.role === "viewer") return [];',
    '.filter((state) => state.workState === "working")',
    'seatName: seatNameById.get(state.seatId)?.trim() || "一位助手",',
), observable_rows(computed_rows(WORK_FILTER_ITEMS, working_target_filter), working_target_filter, WORK_FILTER_FAULTS),
    working_target_filter, WORK_FILTER_FAULTS, gap=400)


def zero_state_room_cmp(state, fault):
    l_recent_idx, l_status_rank, r_recent_idx, r_status_rank = state
    l_recent = l_recent_idx >= 0
    r_recent = r_recent_idx >= 0
    if l_recent != r_recent and fault != "ignore-recent-first":
        return -1 if l_recent else 1
    if l_status_rank != r_status_rank and fault != "ignore-status-rank":
        return -1 if l_status_rank < r_status_rank else 1
    if l_recent and r_recent and l_recent_idx != r_recent_idx and fault != "ignore-recent-order":
        return -1 if l_recent_idx < r_recent_idx else 1
    return 0


ZERO_CMP_FAULTS = ("ignore-recent-first", "ignore-status-rank", "ignore-recent-order")
ZERO_CMP_ITEMS = [
    ("recent-beats-nonrecent-same-status", (0, 2, -1, 2)),
    ("recent-beats-nonrecent-even-lower-status", (0, 3, -1, 0)),
    ("nonrecent-loses-to-recent", (-1, 0, 1, 3)),
    ("both-recent-higher-status-wins", (1, 0, 0, 2)),
    ("both-recent-same-status-earlier-wins", (0, 1, 2, 1)),
    ("both-recent-same-status-later-loses", (3, 1, 1, 1)),
    ("both-nonrecent-higher-status-wins", (-1, 0, -1, 1)),
    ("both-nonrecent-lower-status-loses", (-1, 3, -1, 1)),
    ("equal-both-recent", (1, 2, 1, 2)),
    ("both-nonrecent-equal-status", (-1, 2, -1, 2)),
]

matrix(PALETTE_TSX, "palette-zero-state-room-sort-comparator", (
    "const leftRecent = leftRecentIndex >= 0;",
    "const rightRecent = rightRecentIndex >= 0;",
    "if (leftRecent !== rightRecent) return leftRecent ? -1 : 1;",
    "const byStatus = entryPriority(left.entry) - entryPriority(right.entry);",
    "if (byStatus !== 0) return byStatus;",
    "if (leftRecent && rightRecent) return leftRecentIndex - rightRecentIndex;",
    "return left.sourceIndex - right.sourceIndex;",
), observable_rows(computed_rows(ZERO_CMP_ITEMS, zero_state_room_cmp), zero_state_room_cmp, ZERO_CMP_FAULTS),
    zero_state_room_cmp, ZERO_CMP_FAULTS, gap=300)


def scroll_option_delta(state, fault):
    list_top, list_bottom, item_top, item_bottom = state
    padding = 0 if fault == "zero-padding" else 8
    if item_top < list_top + padding:
        return item_top - list_top - padding
    if item_bottom > list_bottom - padding:
        return item_bottom - list_bottom + padding
    return 0


SCROLL_FAULTS = ("zero-padding",)
SCROLL_ITEMS = [
    ("clipped-above", (100, 400, 90, 130)),
    ("inside-top-padding", (100, 400, 104, 144)),
    ("clipped-below", (100, 400, 380, 420)),
    ("inside-bottom-padding", (100, 400, 360, 396)),
    ("touching-top-edge", (100, 400, 100, 140)),
    ("touching-bottom-edge", (100, 400, 360, 400)),
]

matrix(PALETTE_TSX, "palette-scroll-option-into-view", (
    "function scrollCommandOptionIntoView(list: HTMLElement, item: HTMLElement): void {",
    "const padding = 8;",
    "if (itemRect.top < listRect.top + padding) {",
    "list.scrollTop += itemRect.top - listRect.top - padding;",
    "} else if (itemRect.bottom > listRect.bottom - padding) {",
    "list.scrollTop += itemRect.bottom - listRect.bottom + padding;",
), observable_rows(computed_rows(SCROLL_ITEMS, scroll_option_delta), scroll_option_delta, SCROLL_FAULTS),
    scroll_option_delta, SCROLL_FAULTS, gap=250)


def command_palette_execute_route(state, fault):
    cmd_id, pathname, has_working = state
    if cmd_id == "home" or cmd_id == "needs-you":
        return "nav:/home"
    if cmd_id == "agents":
        return "nav:/agents"
    if cmd_id == "settings":
        return "nav:/settings"
    if cmd_id == "approvals":
        return "nav:/approvals"
    if cmd_id == "rescan-assistants":
        return ("stay+rescan" if pathname == "/agents" else "nav:/agents+rescan") if fault != "skip-rescan-nav" else "stay+rescan"
    if cmd_id == "pairing-guide":
        return ("stay+pairing" if pathname == "/agents" else "nav:/agents+pairing") if fault != "skip-pairing-nav" else "stay+pairing"
    if cmd_id == "working-assistants":
        if has_working and fault != "working-always-agents":
            return "nav:/rooms/focus"
        return "nav:/agents"
    if cmd_id == "create-room":
        return "continue:create-room"
    if cmd_id == "shortcuts":
        return "continue:shortcuts"
    if cmd_id == "toggle-theme":
        return "set-theme"
    return "noop"


ROUTE_FAULTS = ("skip-rescan-nav", "skip-pairing-nav", "working-always-agents")
ROUTE_ITEMS = [
    ("rescan-off-agents", ("rescan-assistants", "/home", False)),
    ("rescan-on-agents", ("rescan-assistants", "/agents", False)),
    ("pairing-off-agents", ("pairing-guide", "/rooms/r1", False)),
    ("pairing-on-agents", ("pairing-guide", "/agents", False)),
    ("working-with-target", ("working-assistants", "/home", True)),
    ("working-no-target", ("working-assistants", "/home", False)),
]

matrix(PALETTE_TSX, "palette-command-navigation-routes", (
    'case "rescan-assistants":',
    'if (location.pathname !== "/agents") navigate("/agents");',
    "rescanOnAgentsPage(paletteTimers);",
    'case "pairing-guide":',
    "openPairingGuideOnAgentsPage(paletteTimers);",
    'case "working-assistants": {',
    "const target = workingAssistants[0];",
    'navigate(`/rooms/${encodeURIComponent(target.roomId)}?focus=assistant&seat=${encodeURIComponent(target.seatId)}`);',
    'navigate("/agents");',
), observable_rows(computed_rows(ROUTE_ITEMS, command_palette_execute_route), command_palette_execute_route, ROUTE_FAULTS),
    command_palette_execute_route, ROUTE_FAULTS, gap=500)


def attention_keywords_kind(kind, fault):
    if kind == "approval":
        return "等你处理" if fault == "drop-approval-kw" else "等你处理 审批 拍板 加入 接入 qupaiban qpb"
    if kind == "blocked":
        return "等你处理" if fault == "drop-blocked-kw" else "等你处理 卡住 助手 看看 kankan kk"
    return "等你处理" if fault == "drop-review-kw" else "等你处理 验收 完成 quyanshou qys"


ATT_KW_FAULTS = ("drop-approval-kw", "drop-blocked-kw", "drop-review-kw")
matrix(PALETTE_TSX, "palette-attention-keywords-by-kind", (
    "function attentionKeywords(item: AttentionItemVm): string {",
    'if (item.kind === "approval") return `${common} 审批 拍板 加入 接入 qupaiban qpb`;',
    'if (item.kind === "blocked") return `${common} 卡住 助手 看看 kankan kk`;',
    'return `${common} 验收 完成 quyanshou qys`;',
), observable_rows(
    computed_rows([("approval", "approval"), ("blocked", "blocked"), ("review", "review")], attention_keywords_kind),
    attention_keywords_kind, ATT_KW_FAULTS,
), attention_keywords_kind, ATT_KW_FAULTS, gap=300)


def room_search_result_keydown(state, fault):
    key, shift, index, count = state
    if key == "Escape":
        return "close"
    if key == "Enter":
        if shift and fault != "ignore-shift-enter":
            return f"select:{(index - 1 + count) % count}"
        return f"select:{index}"
    if key == "ArrowDown":
        return f"focus:{index + 1}" if (index + 1 < count or fault == "no-boundary-input-focus") else "focus:input"
    if key == "ArrowUp":
        return f"focus:{index - 1}" if (index > 0 or fault == "no-boundary-input-focus") else "focus:input"
    if key == "Home":
        return "focus:0"
    if key == "End":
        return f"focus:{count - 1}"
    return "noop"


RS_KEY_FAULTS = ("ignore-shift-enter", "no-boundary-input-focus")
RS_KEY_ITEMS = [
    ("shift-enter-first", ("Enter", True, 0, 3)),
    ("shift-enter-mid", ("Enter", True, 2, 3)),
    ("down-last-returns-input", ("ArrowDown", False, 2, 3)),
    ("down-single-returns-input", ("ArrowDown", False, 0, 1)),
    ("up-first-returns-input", ("ArrowUp", False, 0, 3)),
    ("up-single-returns-input", ("ArrowUp", False, 0, 1)),
]

matrix(ROOM_SEARCH, "room-search-result-keydown-nav", (
    "function onResultKeyDown(event: KeyboardEvent<HTMLButtonElement>, index: number) {",
    'if (event.key === "Escape") {',
    'if (event.key === "Enter") {',
    "if (event.shiftKey) selectResult((index - 1 + search.searchResults.length) % search.searchResults.length);",
    'if (event.key === "ArrowDown") {',
    "if (index + 1 < search.searchResults.length) focusResult(index + 1);",
    "else inputRef.current?.focus();",
    'if (event.key === "ArrowUp") {',
    "if (index > 0) focusResult(index - 1);",
), observable_rows(computed_rows(RS_KEY_ITEMS, room_search_result_keydown), room_search_result_keydown, RS_KEY_FAULTS),
    room_search_result_keydown, RS_KEY_FAULTS, gap=300)


def room_search_dates_format(state, fault):
    oldest, newest = state
    if oldest == newest and fault != "always-range":
        return oldest
    return f"{oldest} 至 {newest}"


DATES_FAULTS = ("always-range",)
DATES_ITEMS = [
    ("same-day", ("2026/12/19", "2026/12/19")),
    ("same-day-jan", ("2026/1/1", "2026/1/1")),
]

matrix(ROOM_SEARCH, "room-search-date-range-label", (
    'const oldest = range ? new Date(range.oldest).toLocaleDateString("zh-CN") : "";',
    'const newest = range ? new Date(range.newest).toLocaleDateString("zh-CN") : "";',
    "const dates = oldest === newest ? oldest : `${oldest} 至 ${newest}`;",
), observable_rows(computed_rows(DATES_ITEMS, room_search_dates_format), room_search_dates_format, DATES_FAULTS),
    room_search_dates_format, DATES_FAULTS, gap=150)


def room_search_input_keydown(state, fault):
    key, shift, count = state
    if key == "Escape":
        return "close"
    if key == "Enter":
        if count == 0:
            return "noop"
        return ("step:-1" if shift else "step:+1") if fault != "enter-ignores-shift" else "step:+1"
    if key == "ArrowDown":
        return "focus:0" if (count > 0 and fault != "skip-arrow-focus") else "noop"
    if key == "ArrowUp":
        return f"focus:{count - 1}" if (count > 0 and fault != "skip-arrow-focus") else "noop"
    return "noop"


RSI_FAULTS = ("enter-ignores-shift", "skip-arrow-focus")
RSI_ITEMS = [
    ("shift-enter-3", ("Enter", True, 3)),
    ("shift-enter-1", ("Enter", True, 1)),
    ("down-3", ("ArrowDown", False, 3)),
    ("down-1", ("ArrowDown", False, 1)),
    ("up-3", ("ArrowUp", False, 3)),
    ("up-5", ("ArrowUp", False, 5)),
]

matrix(ROOM_SEARCH, "room-search-input-keydown-nav", (
    "function onInputKeyDown(event: KeyboardEvent<HTMLInputElement>) {",
    'if (event.key === "Escape") {',
    'if (event.key === "Enter" && search.searchResults.length > 0) {',
    "stepResult(event.shiftKey ? -1 : 1);",
    'if (event.key === "ArrowDown" && search.searchResults.length > 0) {',
    "focusResult(0);",
    'if (event.key === "ArrowUp" && search.searchResults.length > 0) {',
    "focusResult(search.searchResults.length - 1);",
), observable_rows(computed_rows(RSI_ITEMS, room_search_input_keydown), room_search_input_keydown, RSI_FAULTS),
    room_search_input_keydown, RSI_FAULTS, gap=250)


def drawer_select_template_name(state, fault):
    tpl_key, tpl_name, name_edited = state
    if name_edited and fault != "overwrite-edited-name":
        return "keep-current"
    if tpl_key is None:
        return "default:null"
    return f"default:{tpl_name}"


SEL_TPL_FAULTS = ("overwrite-edited-name",)
SEL_TPL_ITEMS = [
    ("blank-preserves-edited", (None, None, True)),
    ("tpl-preserves-edited", ("dev_team", "开发协作", True)),
    ("review-preserves-edited", ("code_review", "代码评审", True)),
]

matrix(CREATE_DRAWER, "create-drawer-select-template-preserves-edited-name", (
    "function handleSelectTemplate(tpl: RoomTemplateInfo | null) {",
    "if (!tpl) {",
    "if (!nameEdited) setRoomName(defaultRoomName(null));",
    "if (!nameEdited) setRoomName(defaultRoomName(tpl.name));",
), observable_rows(computed_rows(SEL_TPL_ITEMS, drawer_select_template_name), drawer_select_template_name, SEL_TPL_FAULTS),
    drawer_select_template_name, SEL_TPL_FAULTS, gap=350)


def drawer_container_mode(width, fault):
    if fault == "always-drawer":
        return "Drawer"
    if fault == "wrong-breakpoint":
        return "Sheet" if width < 640 else "Drawer"
    return "Sheet" if width < 768 else "Drawer"


CONT_FAULTS = ("always-drawer", "wrong-breakpoint")
CONT_ITEMS = [
    ("w375", 375),
    ("w639", 639),
    ("w640", 640),
    ("w767", 767),
]

matrix(CREATE_DRAWER, "create-drawer-mobile-sheet-breakpoint", (
    "const mobile = useViewportWidth() < 768;",
    "const Container = mobile ? Sheet : Drawer;",
    "<Container",
    'if (!creating) onClose();',
), observable_rows(computed_rows(CONT_ITEMS, drawer_container_mode), drawer_container_mode, CONT_FAULTS),
    drawer_container_mode, CONT_FAULTS, gap=4500)


def drawer_submit_creating_lock(state, fault):
    creating, wants_close = state
    if creating and wants_close and fault != "allow-close-while-creating":
        return "blocked"
    return "close" if wants_close else "open"


LOCK_FAULTS = ("allow-close-while-creating",)
matrix(CREATE_DRAWER, "create-drawer-close-blocked-while-creating", (
    "onClose={() => {",
    "if (!creating) onClose();",
    "}}",
    'title="新建房间"',
), observable_rows(
    computed_rows([("creating-close", (True, True))], drawer_submit_creating_lock),
    drawer_submit_creating_lock, LOCK_FAULTS,
), drawer_submit_creating_lock, LOCK_FAULTS, gap=200)


# --- CommandPalette.css: backdrop-filter disabled, modal width & kb offset ----

def css_palette_surface(state, fault):
    surface_kind, has_kb = state
    if surface_kind == "desktop":
        return ("none", 560, "calc(100dvh - 36px)") if fault != "reenable-blur" else ("blur", 560, "calc(100dvh - 36px)")
    if fault == "ignore-kb-var" and has_kb:
        return ("none", 560, "calc(100dvh - 48px)")
    return ("none", 560, "calc(100dvh - 48px - var(--kb, 0px))")


SURF_FAULTS = ("reenable-blur", "ignore-kb-var")
SURF_ITEMS = [
    ("desktop-no-kb", ("desktop", False)),
    ("desktop-with-kb", ("desktop", True)),
    ("mobile-with-kb", ("mobile", True)),
]

matrix(PALETTE_CSS, "palette-css-surface-and-mobile-kb", (
    ".command-palette.lg-dialog > .lg-dialog-card.lg-glass {",
    "--lg-modal-width: 560px;",
    "max-height: min(420px, calc(100dvh - 36px));",
    "-webkit-backdrop-filter: none;",
    "backdrop-filter: none;",
    "@media (max-width: 640px) {",
    ".command-palette.lg-dialog { padding-bottom: var(--kb, 0px); }",
    "max-height: min(420px, calc(100dvh - 48px - var(--kb, 0px)));",
), observable_rows(computed_rows(SURF_ITEMS, css_palette_surface), css_palette_surface, SURF_FAULTS),
    css_palette_surface, SURF_FAULTS, gap=12000)


# --- Cross-product checks for fuzzy score ordering invariants -----------------

def fuzzy_monotonic_score_order(state, fault):
    needle, exact_text, prefix_text, sub_text, subseq_text = state
    s_exact = score_fuzzy((exact_text, needle), None)
    s_prefix = score_fuzzy((prefix_text, needle), "prefix-as-substring" if fault == "prefix-not-better" else None)
    s_sub = score_fuzzy((sub_text, needle), "substring-as-prefix" if fault == "sub-equals-prefix" else None)
    s_subseq = score_fuzzy((subseq_text, needle), "subseq-as-substring" if fault == "subseq-equals-sub" else None)
    return s_exact < s_prefix < s_sub < s_subseq


MONO_FAULTS = ("prefix-not-better", "sub-equals-prefix", "subseq-equals-sub")
MONO_ITEMS = [
    ("ascii-room", ("room", "room", "room1", "myroom", "r_o_o_m")),
    ("ascii-plan", ("plan", "plan", "planner", "myplan", "p-l-a-n")),
    ("ascii-home", ("home", "home", "homepage", "gohome", "h_o_m_e")),
    ("ascii-help", ("help", "help", "helper", "myhelp", "h-e-l-p")),
    ("ascii-sync", ("sync", "sync", "syncing", "resync", "s_y_n_c")),
    ("cjk-fangjian", ("房间", "房间", "房间规则", "新建房间", "房a间")),
    ("cjk-zhushou", ("助手", "助手", "助手页", "电脑助手", "助x手")),
    ("cjk-shezhi", ("设置", "设置", "设置页", "打开设置", "设x置")),
    ("cjk-shenpi", ("审批", "审批", "审批中", "待审批", "审x批")),
    ("cjk-yanshou", ("验收", "验收", "验收单", "去验收", "验x收")),
    ("cjk-sousuo", ("搜索", "搜索", "搜索框", "去搜索", "搜x索")),
    ("digit-42", ("42", "42", "420", "x42y", "4a2")),
    ("digit-100", ("100", "100", "1001", "v100", "1x0y0")),
    ("mixed-ab", ("ab", "ab", "abc", "xab", "axb")),
    ("mixed-xy", ("xy", "xy", "xyz", "axy", "x1y")),
]

matrix(SEARCH_TS, "palette-fuzzy-strict-tier-ordering", (
    "if (haystack === needle) return -1;",
    "if (index === 0) return 0;",
    "if (index > 0) return 1;",
    "return 4;",
), observable_rows(computed_rows(MONO_ITEMS, fuzzy_monotonic_score_order), fuzzy_monotonic_score_order, MONO_FAULTS),
    fuzzy_monotonic_score_order, MONO_FAULTS, gap=350)


# --- Cross-product checks for recent room order idempotence & stability -------

def recent_open_idempotent(state, fault):
    initial, rid, limit = state
    once = record_recent((initial, rid, limit), "keep-duplicate" if fault == "dupe-on-reopen" else None)
    twice = record_recent((once, rid, limit), "keep-duplicate" if fault == "dupe-on-reopen" else None)
    return once == twice and twice[0] == rid.strip()


IDEMP_FAULTS = ("dupe-on-reopen",)
IDEMP_ITEMS = [
    (f"idemp-{n}-{target.strip()}-{lim}", (tuple(f"r{i}" for i in range(n)), target, lim))
    for n, target, lim in (
        (0, "r1", 8), (1, "r0", 8), (1, "r2", 8),
        (3, "r0", 8), (3, "r1", 8), (3, "r2", 8), (3, "r9", 8),
        (8, "r0", 8), (8, "r4", 8), (8, "r7", 8), (8, "r99", 8),
        (2, " r1 ", 2), (2, " r5 ", 2),
        (4, "r2", 3), (4, "r9", 3),
    )
]

matrix(SEARCH_TS, "palette-recent-room-reopen-idempotent", (
    "export function recordPaletteRecentRoom(",
    "return [cleaned, ...existing.filter((id) => id !== cleaned)].slice(0, limit);",
), observable_rows(computed_rows(IDEMP_ITEMS, recent_open_idempotent), recent_open_idempotent, IDEMP_FAULTS),
    recent_open_idempotent, IDEMP_FAULTS, gap=350)


def move_active_bounds_invariant(state, fault):
    start, delta, count = state
    nxt = move_active((start, delta, count), "no-negative-wrap" if fault == "out-of-range-neg" else None)
    return (nxt == -1) if count <= 0 else (0 <= nxt < count)


BOUNDS_FAULTS = ("out-of-range-neg",)
BOUNDS_ITEMS = [
    (f"neg-{s}-{d}-{c}", (s, d, c))
    for s, d, c in product((0, 1), (-1, -2, -5), (2, 3, 4, 7))
]

matrix(SEARCH_TS, "palette-move-active-bounds-invariant", (
    "export function movePaletteActiveIndex(currentIndex: number, delta: number, count: number): number {",
    "return ((base + delta) % count + count) % count;",
), observable_rows(computed_rows(BOUNDS_ITEMS, move_active_bounds_invariant), move_active_bounds_invariant, BOUNDS_FAULTS),
    move_active_bounds_invariant, BOUNDS_FAULTS, gap=300)


# --- Cross-product check for cleanPaletteQueryLabel truncation boundary -------

def query_label_truncation_len(length, fault):
    raw = "x" * length
    label, _, create_name = empty_state_model(raw, "no-label-truncation" if fault == "no-trunc" else None)
    expected_label_len = length if length <= 24 else 25
    expected_name_len = min(length, 60)
    return len(label) == expected_label_len and (create_name is not None and len(create_name) == expected_name_len)


TRUNC_FAULTS = ("no-trunc",)
TRUNC_ITEMS = [(f"len-{n}", n) for n in (25, 26, 30, 40, 50, 59, 60, 61, 75, 100)]

matrix(SEARCH_TS, "palette-empty-query-label-truncation-lengths", (
    "const EMPTY_STATE_QUERY_LIMIT = 24;",
    "if (cleaned.length <= EMPTY_STATE_QUERY_LIMIT) return cleaned;",
    "return `${cleaned.slice(0, EMPTY_STATE_QUERY_LIMIT)}…`;",
    "createRoomName: fullName.length > 0 ? fullName.slice(0, 60) : null,",
), observable_rows(computed_rows(TRUNC_ITEMS, query_label_truncation_len), query_label_truncation_len, TRUNC_FAULTS),
    query_label_truncation_len, TRUNC_FAULTS, gap=800)


def run_checks(*, mutate: bool = False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
