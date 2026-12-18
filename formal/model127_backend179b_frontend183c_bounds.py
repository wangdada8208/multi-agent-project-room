"""Bounded Wave 179B-adjacent / 183C-adjacent stable-surface contracts.

Wave 179B (PR #551) and Wave 183C (PR #550) were still open when this wave
started, so this module anchors only already-merged stable production code
that those waves build on: the A2A client and routine runner hardened in
#539/#547, the member runtime config hardened in #546, and the merged
frontend rail badge surface. It deliberately does not anchor any file
touched by PR #550, PR #551, or the Wave 182D member targets.
"""

import re
from collections import defaultdict
from itertools import product

from model126_backend178b_delivery_routine_share_bounds import register_cases, register_matrix

MODEL = "wave190a-backend179b-frontend183c-stable-bounds"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []

CLIENT = "backend/app/a2a/client.py"
RUNNER = "backend/app/routines/runner.py"
CONFIG = "workers/xmtp-member/src/runtime/config.ts"
RAIL = "frontend/src/components/layout/railBadges.ts"


def matrix(path, family, fragments, rows, evaluate, faults, *, gap=900):
    register_matrix(CHECKS, SOURCE_ANCHORS, path, family, fragments, rows, evaluate, faults, gap=gap)


def observable_rows(rows, evaluate, faults):
    """Yield only rows where some single fault changes the outcome."""
    for name, state, expected in rows:
        if any(evaluate(state, fault) != expected for fault in faults):
            yield name, state, expected


# --- A2A client: rpc_suffix -------------------------------------------------

RPC_FAULTS = (
    "keep trailing slash", "ignore rpc ending", "ignore a2a ending", "always append a2a rpc",
)


def rpc_suffix(raw_url, fault):
    base = raw_url if fault == "keep trailing slash" else raw_url.rstrip("/")
    if base.endswith("/rpc") and fault != "ignore rpc ending":
        return ""
    if base.endswith("/a2a") and fault != "ignore a2a ending":
        return "/rpc"
    return "/a2a/rpc"


def rpc_rows():
    hosts = ("https://agent-a.example", "https://agent-b.example:8443/v1")
    suffixes = ("/rpc", "/a2a", "", "/other", "/a2a/rpc", "/RPC", "/xa2a")
    for host, suffix, trailing in product(hosts, suffixes, ("", "/", "//")):
        raw = host + suffix + trailing
        yield f"{host}-{suffix or 'root'}-{len(trailing)}", raw, rpc_suffix(raw, None)


matrix(CLIENT, "client-rpc-suffix-and-trailing-slash", (
    "self.base_url = base_url.rstrip(\"/\")",
    "return \"\" if self.base_url.endswith(\"/rpc\") else (\"/rpc\" if self.base_url.endswith(\"/a2a\") else \"/a2a/rpc\")",
), observable_rows(rpc_rows(), rpc_suffix, RPC_FAULTS), rpc_suffix, RPC_FAULTS, gap=350)


# --- A2A client: legacy task projection ------------------------------------


def legacy_task(state, fault):
    # state: (shape, task_id, fallback_id, parts, status_state)
    # status_state: None (string/missing), "missing-dict-state", or a proto state.
    shape, task_id, fallback_id, parts, status_state = state
    if shape == "non-dict":
        return ("synthesized", fallback_id, "completed") if fault == "wrap non-dict value" else None
    if shape == "both-message-and-task":
        return ("task", "working") if fault == "prefer nested task" else None
    if shape == "message-non-dict":
        return ("synthesized", fallback_id, "completed") if fault == "synthesize non-dict message" else None
    if shape == "message":
        resolved = task_id or fallback_id
        if fault == "drop fallback id" and not task_id:
            resolved = task_id
        kept_parts = () if fault == "drop message parts" else parts
        status = "working" if fault == "wrong completed status" else "completed"
        return ("legacy-message", resolved, status, kept_parts)
    # "task" (nested) and "bare" share dict(value.get("task", value)) handling.
    if status_state is None:
        projected = "working"
    elif status_state == "missing-dict-state":
        projected = "unspecified"
    else:
        projected = status_state.removeprefix("TASK_STATE_").lower()
    if fault == "keep proto status verbatim":
        projected = status_state or "working"
    if fault == "drop task status":
        projected = None
    return ("task", projected)


LEGACY_FAULTS = (
    "wrap non-dict value", "prefer nested task", "synthesize non-dict message",
    "drop fallback id", "drop message parts", "wrong completed status",
    "keep proto status verbatim", "drop task status",
)


def legacy_rows():
    for index, payload in enumerate(("plain-string", 42, None)):
        yield f"non-dict-{index}", ("non-dict", None, "fallback-1", (), None), None
    yield "message-and-task", ("both-message-and-task", "t-1", "fallback-1", (), "TASK_STATE_WORKING"), None
    yield "message-non-dict", ("message-non-dict", None, "fallback-1", (), None), None
    message_cases = (
        ("present", "task-9", "fallback-1", (("text", "hello"),)),
        ("missing-id", None, "fallback-1", (("text", "hello"),)),
        ("empty-id", "", "fallback-1", ()),
        ("no-parts", "task-2", "fallback-1", ()),
        ("multi-parts", "task-3", "fallback-1", (("text", "a"), ("text", "b"))),
    )
    for label, task_id, fallback, parts in message_cases:
        yield f"message-{label}", ("message", task_id, fallback, parts, None), legacy_task(("message", task_id, fallback, parts, None), None)
    status_cases = (
        ("working", "TASK_STATE_WORKING"), ("input-required", "TASK_STATE_INPUT_REQUIRED"),
        ("completed", "TASK_STATE_COMPLETED"), ("bare-word", "WORKING"),
        ("missing-state", "missing-dict-state"), ("string-status", None),
    )
    for shape in ("task", "bare"):
        for label, status_state in status_cases:
            state = (shape, "task-1", "fallback-1", (), status_state)
            yield f"{shape}-{label}", state, legacy_task(state, None)


matrix(CLIENT, "client-legacy-task-projection", (
    "if not isinstance(value, dict):",
    "if \"message\" in value:",
    "\"status\":\"completed\", \"artifacts\":[{\"parts\":message.get(\"parts\", [])}]}",
    "task = dict(value.get(\"task\", value))",
    "if isinstance(task.get(\"status\"), dict):",
    "task[\"status\"] = task[\"status\"].get(\"state\", \"TASK_STATE_UNSPECIFIED\").removeprefix(\"TASK_STATE_\").lower()",
), legacy_rows(), legacy_task, LEGACY_FAULTS, gap=900)


# --- A2A client: send_task acceptance ---------------------------------------

REMOTE_STATUSES = ("submitted", "working", "input_required", "completed", "failed", "canceled")
SEND_FAULTS = (
    "accept any status", "ignore nonfinite numbers", "treat exception as invalid task",
    "reject missing-result default", "reject valid remote status",
)


def send_acceptance(state, fault):
    outcome, status = state
    if outcome == "exception":
        if fault == "treat exception as invalid task":
            return ("failed-envelope", "invalid-task")
        return ("failed-envelope", "disallowed")
    if outcome == "nonfinite" and fault != "ignore nonfinite numbers":
        return ("failed-envelope", "invalid-numbers")
    if outcome == "ok" and status == "missing-result":
        if fault == "reject missing-result default":
            return ("failed-envelope", "invalid-task")
        return ("task", "failed")
    if status in REMOTE_STATUSES:
        if fault == "reject valid remote status":
            return ("failed-envelope", "invalid-task")
        return ("task", status)
    if fault == "accept any status":
        return ("task", status)
    return ("failed-envelope", "invalid-task")


def send_rows():
    for status in REMOTE_STATUSES + ("unknown", "", None):
        yield f"exception-{status}", ("exception", status), ("failed-envelope", "disallowed")
        yield f"nonfinite-{status}", ("nonfinite", status), ("failed-envelope", "invalid-numbers")
    for status in REMOTE_STATUSES + ("unknown", "", None, "missing-result"):
        yield f"ok-{status}", ("ok", status), send_acceptance(("ok", status), None)


matrix(CLIENT, "client-send-task-status-acceptance", (
    "if json_tree_has_nonfinite_number(result):",
    "return {\"id\": tid, \"status\": \"failed\", \"error\": \"Agent endpoint returned invalid JSON numbers\"}",
    "value = result.get(\"result\", {\"id\": tid, \"status\": \"failed\"})",
    "task = self._legacy_task(value, tid)",
    "if task and task.get(\"status\") in REMOTE_TASK_STATUSES:",
    "return {\"id\": tid, \"status\": \"failed\", \"error\": \"Agent endpoint returned an invalid task\"}",
    "except Exception:",
    "return {\"id\": tid, \"status\": \"failed\", \"error\": \"Agent endpoint is disallowed or unavailable\"}",
), observable_rows(send_rows(), send_acceptance, SEND_FAULTS), send_acceptance, SEND_FAULTS, gap=1400)


# --- A2A client pool: LRU transitions ---------------------------------------


def pool_step(state, action, fault):
    max_entries, order = state
    name, url = action.split("@")
    entries = list(order)
    for index, (existing_name, existing_url) in enumerate(entries):
        if existing_name != name:
            continue
        if existing_url == url:
            if fault != "keep stale order on hit":
                entries.append(entries.pop(index))
            return max_entries, tuple(entries)
        if fault == "keep stale client on url change":
            if fault != "keep stale order on hit":
                entries.append(entries.pop(index))
            return max_entries, tuple(entries)
        entries[index] = (name, url)
        entries.append(entries.pop(index))
        return max_entries, tuple(entries)
    if fault == "do not insert new clients":
        return max_entries, tuple(entries)
    entries.append((name, url))
    while len(entries) > max_entries and fault != "never evict":
        entries.pop() if fault == "evict newest instead" else entries.pop(0)
    return max_entries, tuple(entries)


def pool_cases():
    cases = (
        ("hit-moves-to-end", 2, ("a@u1", "b@u1", "a@u1"), (("b", "u1"), ("a", "u1"))),
        ("evict-oldest", 2, ("a@u1", "b@u1", "c@u1"), (("b", "u1"), ("c", "u1"))),
        ("single-slot-replace", 1, ("a@u1", "b@u1"), (("b", "u1"),)),
        ("url-change-replaces", 2, ("a@u1", "a@u2"), (("a", "u2"),)),
        ("url-change-moves-to-end", 2, ("a@u1", "b@u1", "a@u2"), (("b", "u1"), ("a", "u2"))),
        ("hit-saves-from-eviction", 2, ("a@u1", "b@u1", "a@u1", "c@u1"), (("a", "u1"), ("c", "u1"))),
        ("three-keeps-all", 3, ("a@u1", "b@u1", "c@u1"), (("a", "u1"), ("b", "u1"), ("c", "u1"))),
        ("four-evicts-first", 3, ("a@u1", "b@u1", "c@u1", "d@u1"), (("b", "u1"), ("c", "u1"), ("d", "u1"))),
        ("same-name-twice-hits", 3, ("a@u1", "a@u1"), (("a", "u1"),)),
        ("replace-then-evict", 2, ("a@u1", "b@u1", "a@u9", "c@u1"), (("a", "u9"), ("c", "u1"))),
    )
    faults = {
        "hit-moves-to-end": "keep stale order on hit",
        "evict-oldest": "never evict",
        "single-slot-replace": "never evict",
        "url-change-replaces": "keep stale client on url change",
        "url-change-moves-to-end": "keep stale client on url change",
        "hit-saves-from-eviction": "keep stale order on hit",
        "three-keeps-all": "do not insert new clients",
        "four-evicts-first": "never evict",
        "same-name-twice-hits": "do not insert new clients",
        "replace-then-evict": "keep stale client on url change",
    }
    for name, limit, actions, expected_order in cases:
        yield name, (limit, ()), actions, (limit, expected_order), faults[name]


register_cases(CHECKS, SOURCE_ANCHORS, CLIENT, "client-pool-lru-order", (
    "clean_url = url.rstrip(\"/\")",
    "if existing is not None and existing.base_url == clean_url:",
    "self._clients.move_to_end(name)",
    "client = A2AClient(url)",
    "self._clients[name] = client",
    "while len(self._clients) > self._max_entries:",
    "self._clients.popitem(last=False)",
), pool_cases(), pool_step, gap=700)


# --- Routine runner: due / grace expiry -------------------------------------

RUNNER_FAULTS = (
    "process disabled routine", "ignore grace expiry", "treat grace boundary as due",
    "drop due room count", "broadcast before commit",
)


def runner_due(state, fault):
    enabled, delta, outcome = state
    # Returns (summary_key_or_none, rooms_delta, broadcast_timing_or_none).
    if enabled is False and fault != "process disabled routine":
        return (None, 0, None)
    expired = delta >= 0 and not (fault == "treat grace boundary as due" and delta == 0)
    if expired and fault != "ignore grace expiry":
        return ("expired", 0, None)
    rooms = 0 if fault == "drop due room count" else 1
    timing = "before-commit" if fault == "broadcast before commit" else "after-commit"
    return (outcome, rooms, timing if outcome is not None else None)


def runner_rows():
    rows = []
    for enabled in (None, True, False):
        for delta in (-30, -1, 0, 1, 30):
            for outcome in ("dispatched", "quiet", "capped", "custom-status"):
                state = (enabled, delta, outcome)
                rows.append((f"enabled-{enabled}-delta-{delta}-{outcome}", state, runner_due(state, None)))
    return observable_rows(rows, runner_due, RUNNER_FAULTS)


matrix(RUNNER, "runner-enabled-grace-expiry-due", (
    "if not routine.get(\"enabled\", True):",
    "slot = prev_slot(routine[\"cadence\"], stamp)",
    "if stamp >= slot + GRACE:",
    "summary[\"expired\"] += 1",
    "outcome = await process_routine(",
    "await db.commit()",
    "if due_any:",
    "summary[\"rooms\"] += 1",
), runner_rows(), runner_due, RUNNER_FAULTS, gap=1600)


# --- Routine runner: discovery cache eviction -------------------------------


def cache_evict(state, fault):
    cache_keys, seen = state
    if fault == "keep stale cache entries":
        return cache_keys
    if fault == "evict seen entries":
        return tuple(key for key in cache_keys if key not in seen)
    if fault == "clear entire cache":
        return ()
    return tuple(key for key in cache_keys if key in seen)


CACHE_FAULTS = ("keep stale cache entries", "evict seen entries", "clear entire cache")


def cache_rows():
    combos = (
        ((), ()),
        (("a",), ("a",)),
        (("a",), ("b",)),
        (("a", "b"), ("a",)),
        (("a", "b"), ("b", "c")),
        (("a", "b", "c"), ("c", "a")),
        (("a", "b"), ("a", "b", "z")),
        (("room-1", "room-2", "room-3"), ("room-2",)),
    )
    for cache_keys, seen in combos:
        state = (cache_keys, seen)
        yield f"{'-'.join(cache_keys) or 'empty'}-seen-{'-'.join(seen) or 'none'}", state, cache_evict(state, None)


matrix(RUNNER, "runner-discovery-cache-eviction", (
    "seen = {room_id for room_id, _v in rows}",
    "for stale in [rid for rid in self._cache if rid not in seen]:",
    "del self._cache[stale]",
), observable_rows(cache_rows(), cache_evict, CACHE_FAULTS), cache_evict, CACHE_FAULTS, gap=250)


# --- Routine runner: PostgreSQL locked-row version reuse --------------------


def locked_row(state, fault):
    # state: (cached_version_or_none, version_row_present, row_version)
    cached, row_present, row_version = state
    if cached is None:
        return "missing" if fault == "reject valid locked row" else "full-row"
    if not row_present:
        return "cached-row" if fault == "ignore version-row miss" else "missing"
    if row_version == cached:
        return "full-row" if fault == "ignore cached version match" else "cached-definitions"
    return "cached-definitions" if fault == "reuse cache on version mismatch" else "full-row"


LOCKED_FAULTS = (
    "ignore version-row miss", "ignore cached version match",
    "reuse cache on version mismatch", "reject valid locked row",
)


def locked_rows():
    rows = []
    for cached in (None, 0, 2):
        for row_version in (0, 2, 7):
            rows.append((f"cached-{cached}-row-{row_version}", (cached, True, row_version), locked_row((cached, True, row_version), None)))
        rows.append((f"cached-{cached}-row-absent", (cached, False, None), locked_row((cached, False, None), None)))
    return observable_rows(rows, locked_row, LOCKED_FAULTS)


matrix(RUNNER, "runner-postgres-locked-version-reuse", (
    "if db.get_bind().dialect.name == \"postgresql\":",
    "select(Room.id, Room.settings_version).where(Room.id == room_id).with_for_update()",
    "if version_row is None:",
    "if version_row[1] == cached[0]:",
    "return await db.get(Room, room_id, populate_existing=True)",
    "select(Room).where(Room.id == room_id).with_for_update()",
), locked_rows(), locked_row, LOCKED_FAULTS, gap=1100)


# --- Member runtime config: owner-notes port --------------------------------

PORT_FAULTS = (
    "accept zero port", "remove upper bound", "remove digit cap",
    "keep leading zeros", "reject missing port", "allow surrounding whitespace", "shift valid port",
)


def owner_port(raw, fault):
    if raw is None:
        return "invalid" if fault == "reject missing port" else "8787"
    text = raw.strip() if fault == "allow surrounding whitespace" else raw
    pattern = r"\d+" if fault == "remove digit cap" else r"\d{1,5}"
    if re.fullmatch(pattern, text) is None:
        return "invalid"
    port = int(text)
    if port == 0 and fault != "accept zero port":
        return "invalid"
    if port > 65_535 and fault != "remove upper bound":
        return "invalid"
    if fault == "shift valid port":
        return str(port + 1)
    return text if fault == "keep leading zeros" else str(port)


def port_rows():
    values = (
        None, "1", "8787", "65535", "0", "65536", "99999", "123456", "008787",
        "00001", "00000", " 8787", "8787 ", "+8787", "-1", "87a", "", "65_535",
    )
    for raw in values:
        state = raw if raw is not None else "missing"
        label = raw if raw else "empty-or-missing"
        yield f"port-{label!r}", (raw,), owner_port(raw, None)


matrix(CONFIG, "owner-notes-port-normalization", (
    "const text = raw === undefined ? \"8787\" : raw;",
    "if (!/^\\d{1,5}$/.test(text)) throw new Error(\"invalid_owner_notes_port\");",
    "const port = Number(text);",
    "if (!Number.isSafeInteger(port) || port < 1 || port > 65_535) throw new Error(\"invalid_owner_notes_port\");",
    "return String(port);",
), observable_rows(((name, state[0], expected) for name, state, expected in port_rows()), lambda raw, fault: owner_port(raw, fault), PORT_FAULTS), lambda raw, fault: owner_port(raw, fault), PORT_FAULTS, gap=450)


# --- Member runtime config: hub binding origin ------------------------------

ORIGIN_FAULTS = (
    "allow non-http protocol", "allow credentials", "allow non-root path",
    "allow query", "allow fragment", "remove origin length cap",
    "allow whitespace", "allow untrimmed origin", "reject valid origin",
)


def hub_origin(state, fault):
    protocol, has_credentials, pathname, has_query, has_fragment, overlong, has_whitespace, untrimmed = state
    valid = (
        (protocol in ("https:", "http:") or fault == "allow non-http protocol")
        and (not has_credentials or fault == "allow credentials")
        and (pathname in ("/", "") or fault == "allow non-root path")
        and (not has_query or fault == "allow query")
        and (not has_fragment or fault == "allow fragment")
        and (not overlong or fault == "remove origin length cap")
        and (not has_whitespace or fault == "allow whitespace")
        and (not untrimmed or fault == "allow untrimmed origin")
    )
    if fault == "reject valid origin" and valid:
        return False
    return bool(valid)


def origin_rows():
    good = ("https:", False, "/", False, False, False, False, False)
    singles = (
        ("http", ("http:", False, "", False, False, False, False, False)),
        ("ftp", ("ftp:", False, "/", False, False, False, False, False)),
        ("credentials", ("https:", True, "/", False, False, False, False, False)),
        ("room-path", ("https:", False, "/rooms/a", False, False, False, False, False)),
        ("empty-path", ("https:", False, "", False, False, False, False, False)),
        ("query", ("https:", False, "/", True, False, False, False, False)),
        ("fragment", ("https:", False, "/", False, True, False, False, False)),
        ("overlong", ("https:", False, "/", False, False, True, False, False)),
        ("whitespace", ("https:", False, "/", False, False, False, True, False)),
        ("untrimmed", ("https:", False, "/", False, False, False, False, True)),
        ("two-faults", ("ftp:", True, "/rooms", True, False, False, False, False)),
    )
    states = [("good", good)] + list(singles)
    for label, state in states:
        yield label, state, hub_origin(state, None)


matrix(CONFIG, "hub-binding-origin-shape", (
    "value.length > 2048 ||",
    "value !== value.trim() ||",
    "!isHttpOrigin(value)) return false;",
    "const url = new URL(value);",
    "(url.protocol === \"https:\" || url.protocol === \"http:\") &&",
    "!url.username &&",
    "!url.password &&",
    "(url.pathname === \"/\" || url.pathname === \"\") &&",
    "!url.search &&",
    "!url.hash",
), observable_rows(origin_rows(), hub_origin, ORIGIN_FAULTS), hub_origin, ORIGIN_FAULTS, gap=1100)


# --- Member runtime config: participants default ----------------------------

PARTICIPANT_FAULTS = (
    "keep empty segments", "skip trimming segments",
    "default participants when mention only", "no default participants", "ignore mention only",
)


def split_list(raw, fault):
    segments = (raw or "").split(",")
    trimmed = segments if fault == "skip trimming segments" else [segment.strip() for segment in segments]
    return tuple(segment for segment in trimmed if segment or fault == "keep empty segments")


def participants(state, fault):
    raw, mention_only = state
    parsed = split_list(raw, fault)
    if parsed:
        return parsed
    effective_mention = False if fault == "ignore mention only" else mention_only
    if effective_mention:
        return ("Codex", "Claude") if fault == "default participants when mention only" else ()
    return () if fault == "no default participants" else ("Codex", "Claude")


def participant_rows():
    raws = (None, "", "Codex", " Codex , Claude ", "a,,b,", ",,,", " , x, ", "solo")
    for raw in raws:
        for mention_only in (False, True):
            state = (raw, mention_only)
            yield f"{raw!r}-mention-{mention_only}", state, participants(state, None)


matrix(CONFIG, "participants-split-and-default", (
    ".split(\",\")",
    ".map((s) => s.trim())",
    ".filter(Boolean);",
    "participants: participants.length > 0 ? participants : mentionOnly ? [] : [\"Codex\", \"Claude\"],",
), observable_rows(participant_rows(), participants, PARTICIPANT_FAULTS), participants, PARTICIPANT_FAULTS, gap=8000)


# --- Frontend rail badges ----------------------------------------------------

RAIL_LABELS = {"decide": "等你拍板", "review": "已完成", "working": "正在处理", "idle": "空闲"}
RAIL_DOTS = {"decide": "attention", "review": "done", "working": "working", "idle": "idle"}
RAIL_FAULTS = (
    "pinned before decide", "ignore pinned", "ignore unread",
    "decide falls through to status", "dot follows tone", "baseline tone forced idle",
)


def rail_badge(state, fault):
    status, pinned, unread = state
    if status == "decide" and fault != "decide falls through to status":
        tone = "pinned" if fault == "pinned before decide" and pinned else "attention"
    elif pinned and fault != "ignore pinned":
        tone = "pinned"
    elif unread > 0 and fault != "ignore unread":
        tone = "unread"
    else:
        tone = "idle" if fault == "baseline tone forced idle" else status
    dot = tone if fault == "dot follows tone" else RAIL_DOTS[status]
    return RAIL_LABELS[status], tone, dot


def rail_rows():
    rows = []
    for status in ("decide", "review", "working", "idle"):
        for pinned in (False, True):
            for unread in (-1, 0, 1, 5):
                state = (status, pinned, unread)
                rows.append((f"{status}-pinned-{pinned}-unread-{unread}", state, rail_badge(state, None)))
    return observable_rows(rows, rail_badge, RAIL_FAULTS)


matrix(RAIL, "rail-badge-tone-precedence", (
    "const statusDots: Record<HomePlainStatusKind, StatusKind> = {",
    "decide: \"attention\",",
    "review: \"done\",",
    "export function railBadgeFor(status: HomePlainStatusKind, pinned: boolean, unread: number) {",
    "const tone = status === \"decide\" ? \"attention\" : pinned ? \"pinned\" : unread > 0 ? \"unread\" : status;",
    "return { pillLabel: HOME_STATUS_LABELS[status], tone, dotKind: statusDots[status] };",
), rail_rows(), rail_badge, RAIL_FAULTS, gap=450)


def run_checks(*, mutate=False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
