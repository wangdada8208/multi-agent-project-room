"""Bounded Wave 179B backend / Wave 183C frontend contracts (model128).

Wave 179B (#551), Wave 183C (#550) and Wave 182D (#553) are merged on main.
This module anchors only their already-merged production files: the A2A
routes/task service, invite support, message search, file routes and
knowledge routes/service hardened in #551, plus the room inspector panel
surface polished in #550 (KnowledgePanel, TasksPanel, RoomInspector,
roomPanelText, ActivityTab, streamItems).  It deliberately does not anchor any
concurrent-wave target files outside the merged waves named above.
"""

import json
import re
import unicodedata
from collections import defaultdict
from itertools import product

from model126_backend178b_delivery_routine_share_bounds import register_cases, register_matrix

MODEL = "wave191a-backend179b-frontend183c-bounds"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []

ROUTES = "backend/app/a2a/routes.py"
TASK_SERVICE = "backend/app/a2a/task_service.py"
INVITES_SUPPORT = "backend/app/api/invites_support.py"
SEARCH = "backend/app/api/search.py"
FILES = "backend/app/files/routes.py"
KNOW_ROUTES = "backend/app/knowledge/routes.py"
KNOW_SERVICE = "backend/app/knowledge/service.py"


def matrix(path, family, fragments, rows, evaluate, faults, *, gap=900):
    register_matrix(CHECKS, SOURCE_ANCHORS, path, family, fragments, rows, evaluate, faults, gap=gap)


def observable_rows(rows, evaluate, faults):
    """Yield only rows where some single fault changes the outcome."""
    for name, state, expected in rows:
        if any(evaluate(state, fault) != expected for fault in faults):
            yield name, state, expected


def computed_rows(items, evaluate, naming=None):
    """items: iterable of (name, state).  Expected comes from the real model."""
    for name, state in items:
        yield name, state, evaluate(state, None)


# --- A2A routes: list_room_tasks access path (Wave 179B get_room_access) -----

ROLE_RANK = {None: -1, "none": -1, "viewer": 0, "member": 1, "owner": 2}


def list_tasks(state, fault):
    # state: (access_room_present, resolved_room_present, role, transport)
    access_present, resolved_present, role, transport = state
    viewer_ok = ROLE_RANK[role] >= ROLE_RANK["viewer"]
    via_access = access_present and fault != "use fallback when access hit"
    if via_access:
        if viewer_ok and fault != "skip viewer check on access path":
            outcome = ("listed", transport == "xmtp" or fault == "redact hub tasks too")
            return outcome
        if fault == "skip viewer check on access path":
            return ("listed", transport == "xmtp")
        return ("denied", "ensure-viewer")
    if not resolved_present:
        if fault == "ignore missing resolved room":
            return ("listed", transport == "xmtp")
        # require_role(room_id) runs first; only then the 404 is raised.
        return ("404",) if viewer_ok else ("denied", "require-room-id")
    if viewer_ok or fault == "skip viewer check on resolved path":
        redacted = transport == "xmtp" or fault == "redact hub tasks too"
        if fault == "never redact xmtp tasks" and transport == "xmtp":
            redacted = False
        return ("listed", redacted)
    return ("denied", "require-resolved")


LIST_FAULTS = (
    "use fallback when access hit", "skip viewer check on access path",
    "skip viewer check on resolved path", "ignore missing resolved room",
    "never redact xmtp tasks", "redact hub tasks too",
)


def list_rows():
    items = []
    for access_present, resolved_present, role, transport in product(
        (True, False), (True, False), ("owner", "member", "viewer", "none"), ("hub", "xmtp")
    ):
        state = (access_present, resolved_present, role, transport)
        items.append((f"access-{access_present}-resolved-{resolved_present}-{role}-{transport}", state))
    return observable_rows(computed_rows(items, list_tasks), list_tasks, LIST_FAULTS)


matrix(ROUTES, "list-tasks-access-path-and-metadata-redaction", (
    "room, permission = await get_room_access(room_id, current_user, db)",
    "if room is not None:",
    "ensure_room_role(room, permission, min_role=\"viewer\")",
    "room = await chat_service.resolve_room(db, room_id)",
    "if room.transport == \"xmtp\":",
    "tasks = [_metadata_only_task(task) for task in tasks]",
), list_rows(), list_tasks, LIST_FAULTS, gap=900)


# --- A2A routes: _get_accessible_task refetch + redaction --------------------


def accessible_task(state, fault):
    # state: (task_present, room_id_present, resolved, role_ok, expired_contains, transport)
    task_present, room_id_present, resolved, role_ok, expired_contains, transport = state
    if not task_present or not room_id_present:
        if fault == "resolve room without task room id" and resolved and role_ok:
            return ("task", False, transport == "xmtp")
        return ("403", "no-room")
    if not resolved:
        return ("403", "no-room")
    if not role_ok and fault != "skip viewer role check":
        return ("403", "denied")
    refetched = expired_contains
    if fault == "refetch task unconditionally":
        refetched = True
    if fault == "never refetch expired task":
        refetched = False
    redacted = transport == "xmtp"
    if fault == "never redact xmtp task" and transport == "xmtp":
        redacted = False
    if fault == "redact hub task" and transport == "hub":
        redacted = True
    return ("task", refetched, redacted)


ACCESSIBLE_FAULTS = (
    "resolve room without task room id", "skip viewer role check",
    "refetch task unconditionally", "never refetch expired task",
    "never redact xmtp task", "redact hub task",
)


def accessible_rows():
    items = []
    for task_present, room_id_present, resolved, role_ok, expired_contains, transport in product(
        (True, False), (True, False), (True, False), (True, False), (True, False), ("hub", "xmtp")
    ):
        if not task_present and not room_id_present and resolved and not role_ok:
            # Indistinguishable collapses are kept; transition state differs.
            pass
        state = (task_present, room_id_present, resolved, role_ok, expired_contains, transport)
        items.append((
            f"task-{task_present}-roomid-{room_id_present}-resolved-{resolved}"
            f"-role-{role_ok}-expired-{expired_contains}-{transport}", state))
    return observable_rows(computed_rows(items, accessible_task), accessible_task, ACCESSIBLE_FAULTS)


matrix(ROUTES, "accessible-task-refetch-and-redaction", (
    "task_room_id = task.get(\"room_id\") if task else None",
    "room = await chat_service.resolve_room(db, task_room_id) if task_room_id else None",
    "if task_id in expired.get(\"task_ids\", []):",
    "task = await tm.get_task(task_id, expire=False)",
    "task, room = await _get_accessible_task(task_id, db, current_user)",
    "if room.transport == \"xmtp\":",
    "task = _metadata_only_task(task)",
), accessible_rows(), accessible_task, ACCESSIBLE_FAULTS, gap=1600)


# --- A2A task service: pause_task RETURNING room_id (Wave 179B) --------------

PAUSABLE = ("submitted", "queued", "working")


def pause_task(state, fault):
    # state: (status, room_bound, reason)
    status, room_bound, reason = state
    pausable = status in PAUSABLE or fault == "pause any status"
    if fault == "never pause task":
        pausable = False
    if not pausable:
        if fault == "append event when not paused":
            return (status, True, reason, room_bound)
        return (status, False, reason, None)
    return ("input_required", True, reason, room_bound)


PAUSE_FAULTS = (
    "pause any status", "never pause task", "append event when not paused",
)


def pause_rows():
    items = []
    for status, room_bound, reason in product(
        PAUSABLE + ("completed", "failed", "canceled", "input_required", "unknown"),
        (True, False), ("review", ""),
    ):
        items.append((f"{status}-bound-{room_bound}-reason-{reason!r}", (status, room_bound, reason)))
    return observable_rows(computed_rows(items, pause_task), pause_task, PAUSE_FAULTS)


matrix(TASK_SERVICE, "pause-task-returning-room-and-event", (
    "A2ATask.status.in_((\"submitted\", \"queued\", \"working\"))",
    ".values(status=\"input_required\")",
    ".returning(A2ATask.room_id)",
    "if paused is not None:",
    "\"to_status\": \"input_required\", \"reason\": reason}, room_id=paused.room_id)",
), pause_rows(), pause_task, PAUSE_FAULTS, gap=700)


# --- A2A task service: notify_task room resolution chain ---------------------


def notify_chain(state, fault):
    # state: (explicit, info, peek, db_room); values None / "" / a room label.
    explicit, info, peek, db_room = state
    db_lookup = False
    if explicit is None and fault != "ignore explicit room":
        room = info or peek
        if fault == "ignore peeked room":
            room = info or None
        if room is None:
            db_lookup = True
            room = db_room
    elif explicit is not None and fault != "ignore explicit room":
        room = explicit
    else:
        room = info or peek
        if room is None:
            db_lookup = True
            room = db_room
    return (room if room else None, db_lookup)


NOTIFY_FAULTS = ("ignore explicit room", "ignore peeked room", "ignore db lookup")


def _notify_faulted_lookup(state, fault):
    # register_matrix re-evaluates with each fault; route the db fault here.
    if fault == "ignore db lookup":
        explicit, info, peek, db_room = state
        if explicit is None and not (info or peek):
            return (None, True)
    return notify_chain(state, fault)


def notify_rows():
    items = []
    for explicit, info, peek, db_room in product(
        (None, "", "room-explicit"), (None, "", "room-info"),
        (None, "room-peek"), (None, "room-db"),
    ):
        state = (explicit, info, peek, db_room)
        items.append((f"explicit-{explicit!r}-info-{info!r}-peek-{peek!r}-db-{db_room!r}", state))
    faults = NOTIFY_FAULTS
    rows = []
    for name, state, expected in computed_rows(items, notify_chain):
        if any(_notify_faulted_lookup(state, f) != expected for f in faults):
            rows.append((name, state, expected))
    return rows


matrix(TASK_SERVICE, "notify-task-room-resolution-chain", (
    "if room_id is None:",
    "room_id = session.info.get(f\"mapr_room:{task_id}\") or _peek_room_id(session, task_id)",
    "if room_id is None:",
    "room_id = (await session.execute(select(A2ATask.room_id).where(A2ATask.id == task_id))).scalar_one_or_none()",
    "if room_id:",
    "await signal_in_transaction(session, \"room\", room_id)",
), notify_rows(), _notify_faulted_lookup, NOTIFY_FAULTS, gap=1100)


# --- Invites support: active room writer join (Wave 179B) --------------------


def active_writer(state, fault):
    # state: (dialect_postgresql, active_user_flag, user_active, role, min_role)
    pg, active_flag, user_active, role, min_role = state
    if active_flag and fault != "skip active user join":
        stmt_mode = "lateral-lock" if pg else "join-active-user"
        if fault == "lateral lock on sqlite" and not pg:
            stmt_mode = "lateral-lock"
        row_present = user_active
    else:
        stmt_mode = "lateral-lock" if (pg and fault == "lateral lock on sqlite") else "base-join"
        if pg and active_flag and fault == "skip active user join":
            stmt_mode = "base-join"
        row_present = True
    if not row_present:
        return ("denied-no-access", stmt_mode)
    role_ok = ROLE_RANK[role] >= ROLE_RANK[min_role]
    if not role_ok and fault != "ignore role floor":
        return ("denied-role", stmt_mode)
    return ("allowed", stmt_mode, "record-lock" if pg else "no-lock-record")


ACTIVE_WRITER_FAULTS = (
    "skip active user join", "lateral lock on sqlite", "ignore role floor",
)


def active_writer_rows():
    items = []
    for pg, active_flag, user_active, role, min_role in product(
        (True, False), (True, False), (True, False),
        ("owner", "member", "viewer", "none"), ("viewer", "member"),
    ):
        items.append((f"pg-{pg}-active-{active_flag}-useractive-{user_active}-{role}-min-{min_role}",
                      (pg, active_flag, user_active, role, min_role)))
    return observable_rows(computed_rows(items, active_writer), active_writer, ACTIVE_WRITER_FAULTS)


matrix(INVITES_SUPPORT, "active-room-writer-join-and-role-floor", (
    "def _join_active_room_writer(stmt, permission, *, lock: bool):",
    ".lateral(\"active_user_write_lock\")",
    "return stmt.join(active_user, true())",
    "return stmt.join(User, User.id == permission.user_id).where(User.is_active.is_(True))",
    "if active_user:",
    "stmt = _join_active_room_writer(stmt, permission, lock=postgresql)",
), active_writer_rows(), active_writer, ACTIVE_WRITER_FAULTS, gap=6800)


# --- Files routes: upload membership recheck cleanup (Wave 179B flag) --------


def upload_recheck(state, fault):
    # state: (lookup, transport); lookup in ok/denied/error
    lookup, transport = state
    if lookup != "ok":
        if fault == "swallow recheck errors":
            return ("keep-file-swallowed",)
        return ("raise-no-cleanup", lookup) if fault == "drop temp cleanup" else ("cleanup-raise", lookup)
    if transport == "xmtp":
        if fault == "ignore xmtp transport":
            return ("keep-file",)
        if fault == "swallow recheck errors":
            return ("keep-file-swallowed",)
        return ("raise-no-cleanup", "409") if fault == "drop temp cleanup" else ("cleanup-raise", "409")
    return ("keep-file",)


UPLOAD_FAULTS = ("ignore xmtp transport", "swallow recheck errors", "drop temp cleanup")


def upload_rows():
    items = []
    for lookup, transport in product(("ok", "denied", "error"), ("hub", "xmtp", "other")):
        items.append((f"{lookup}-{transport}", (lookup, transport)))
    rows = []
    for name, state, expected in computed_rows(items, upload_recheck):
        if any(upload_recheck(state, f) != expected for f in UPLOAD_FAULTS):
            rows.append((name, state, expected))
    # Add a fault that drops cleanup so ok rows stay observable via transport,
    # and denied rows via the swallow fault above.
    return rows


matrix(FILES, "upload-membership-recheck-cleanup", (
    "room, _permission = await _require_role_for_update(",
    "db, room_id, current_user, min_role=\"member\", active_user=True",
    "if room.transport == \"xmtp\":",
    "raise HTTPException(status_code=409, detail=\"body_not_on_hub\")",
    "except Exception:",
    "temp_path.unlink(missing_ok=True)",
), upload_rows(), upload_recheck, UPLOAD_FAULTS, gap=700)


# --- Search: has_hub_access recheck EXISTS (Wave 179B) -----------------------


def hub_access(state, fault):
    # state: (room_active, transport, user_active, role)
    room_active, transport, user_active, role = state
    checks = {
        "room-active": room_active or fault == "drop room-active gate",
        "hub-transport": transport != "xmtp" or fault == "drop transport gate",
        "user-active": user_active or fault == "drop user-active gate",
        "viewer-role": ROLE_RANK[role] >= ROLE_RANK["viewer"] or fault == "drop role gate",
    }
    exists = all(checks.values())
    if fault == "reject valid hub access" and exists:
        return "empty"
    return "exists" if exists else "empty"


HUB_FAULTS = (
    "drop room-active gate", "drop transport gate", "drop user-active gate",
    "drop role gate", "reject valid hub access",
)


def hub_rows():
    items = []
    for room_active, transport, user_active, role in product(
        (True, False), ("hub", "xmtp"), (True, False), ("owner", "member", "viewer", "none")
    ):
        items.append((f"roomactive-{room_active}-{transport}-useractive-{user_active}-{role}",
                      (room_active, transport, user_active, role)))
    return observable_rows(computed_rows(items, hub_access), hub_access, HUB_FAULTS)


matrix(SEARCH, "search-hub-access-recheck-exists", (
    "has_hub_access = (",
    "select(Room.id)",
    ".join(RoomPermission, RoomPermission.room_id == Room.id)",
    "Room.transport != \"xmtp\",",
    "RoomPermission.role.in_(roles_at_least(\"viewer\")),",
    ".exists()",
    "filters = [",
    "has_hub_access,",
), hub_rows(), hub_access, HUB_FAULTS, gap=1200)


# --- Search: clean query gate -------------------------------------------------

_VISUALLY_BLANK = {"\u115f", "\u1160", "\u2800", "\u3164", "\uffa0"}
_FORBIDDEN_CATS = {"Cc", "Cf", "Cs", "Zl", "Zp"}
_JOINERS = {"\u200c", "\u200d"}


def _has_visible(q):
    return any(ch.isprintable() and not ch.isspace() and ch not in _VISUALLY_BLANK for ch in q)


def search_clean(state, fault):
    q = state
    if not q.strip() and fault != "allow blank query":
        return False
    has_visible = _has_visible(q)
    if fault == "ignore visually blank text":
        has_visible = bool(q.strip())
    if not has_visible:
        return False
    if any(ch in _VISUALLY_BLANK for ch in q) and fault != "allow visually blank chars":
        return False
    for ch in q:
        if ch in _JOINERS and fault != "reject joiners":
            continue
        if fault == "reject joiners" and ch in _JOINERS:
            return False
        if unicodedata.category(ch) in _FORBIDDEN_CATS and fault != "allow forbidden categories":
            return False
    return True


SEARCH_CLEAN_FAULTS = (
    "reject joiners", "allow forbidden categories", "allow visually blank chars",
    "allow blank query", "ignore visually blank text",
)

SEARCH_QUERIES = (
    "hello", "", "   ", "\u200d", "a\u200db", "a\u200cb", "\x00a", "a\x7f",
    "\u2028a", "\ufeffa", "\u115fa", "🎉", "café", "a b", "\t混合", "x\u2029y",
)


def search_clean_rows():
    items = [(f"q-{i}", q) for i, q in enumerate(SEARCH_QUERIES)]
    return observable_rows(computed_rows(items, search_clean), search_clean, SEARCH_CLEAN_FAULTS)


matrix(SEARCH, "search-query-cleanliness-gate", (
    "def _search_query_is_clean(q: str) -> bool:",
    "if not q.strip():",
    "return has_visible_text(q) and not has_visually_blank_chars(q) and all(",
    "ch in _SEARCH_ALLOWED_JOINERS or unicodedata.category(ch) not in _SEARCH_FORBIDDEN_CATEGORIES",
), search_clean_rows(), search_clean, SEARCH_CLEAN_FAULTS, gap=450)


# --- Search / knowledge service: LIKE escaping --------------------------------


def like_pattern(state, fault):
    q = state
    if fault == "escape percent before backslash":
        return "%" + q.replace("%", "\\%").replace("_", "\\_").replace("\\", "\\\\") + "%"
    if fault == "do not escape percent":
        return "%" + q.replace("\\", "\\\\").replace("_", "\\_") + "%"
    if fault == "do not escape underscore":
        return "%" + q.replace("\\", "\\\\").replace("%", "\\%") + "%"
    if fault == "do not escape backslash":
        return "%" + q.replace("%", "\\%").replace("_", "\\_") + "%"
    return "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


LIKE_FAULTS = (
    "escape percent before backslash", "do not escape percent",
    "do not escape underscore", "do not escape backslash",
)


def like_rows():
    tokens = ("marker", "100%", "a_b", "\\", "\\%", "字🎉", "", "%_\\")
    items = [(f"like-{i}", q) for i, q in enumerate(tokens)]
    items += [(f"like-pair-{a!r}-{b!r}", a + b) for a, b in product(("%", "_", "\\", "x"), repeat=2)]
    return observable_rows(computed_rows(items, like_pattern), like_pattern, LIKE_FAULTS)


matrix(SEARCH, "search-like-metacharacter-escaping", (
    "escaped = q.replace(\"\\\\\", \"\\\\\\\\\").replace(\"%\", \"\\\\%\").replace(\"_\", \"\\\\_\")",
    "pattern = f\"%{escaped}%\"",
    "Message.content.ilike(pattern, escape=\"\\\\\")",
), like_rows(), like_pattern, LIKE_FAULTS, gap=400)


# --- Knowledge routes: duplicate q rejection order (Wave 179B) ----------------


def doc_search_stage(state, fault):
    # state: (q_count, role_ok, encrypted, clean)
    q_count, role_ok, encrypted, clean = state
    if q_count != 1 and fault != "allow duplicate q":
        return ("422-duplicate",)
    if not role_ok and fault != "skip role check":
        return ("denied-role",)
    if encrypted and fault != "serve encrypted room":
        return ("409-not-on-hub",)
    if not clean and fault != "allow unclean q":
        return ("422-unclean",)
    return ("results",)


DOC_SEARCH_FAULTS = ("allow duplicate q", "skip role check", "serve encrypted room", "allow unclean q")


def doc_search_rows():
    items = []
    for q_count, role_ok, encrypted, clean in product((0, 1, 2, 5), (True, False), (True, False), (True, False)):
        items.append((f"qcount-{q_count}-role-{role_ok}-enc-{encrypted}-clean-{clean}",
                      (q_count, role_ok, encrypted, clean)))
    return observable_rows(computed_rows(items, doc_search_stage), doc_search_stage, DOC_SEARCH_FAULTS)


matrix(KNOW_ROUTES, "doc-search-duplicate-query-rejection-order", (
    "def _reject_duplicate_doc_query(request: Request) -> None:",
    "if len(request.query_params.getlist(\"q\")) != 1:",
    "raise HTTPException(status_code=422, detail=\"Invalid search query\")",
    "_reject_duplicate_doc_query(request)",
    "_perm = await require_role(room_id, current_user, db)",
    "await _reject_encrypted_room(db, room_id)",
    "_reject_unclean_doc_search_query(q)",
), doc_search_rows(), doc_search_stage, DOC_SEARCH_FAULTS, gap=2600)


# --- Knowledge routes: create-doc validators -----------------------------------


def _metadata_clean(value, *, allow_newline=False, fault=None):
    for char in value:
        if char in _JOINERS or (allow_newline and char in {"\t", "\n", "\r"}):
            continue
        if fault == "allow newline in title" and char == "\n":
            continue
        if unicodedata.category(char) in _FORBIDDEN_CATS:
            if fault == "allow forbidden categories":
                continue
            return False
    return True


def _visible_name(value):
    prepared = "".join(" " if ch in _VISUALLY_BLANK else ch for ch in value)
    printable = "".join(
        ch if (ch.isprintable() or ch.isspace() or ch in _JOINERS) else " " for ch in prepared
    )
    cleaned = re.sub(r"\s+", " ", printable).strip()
    if not any(ch.isprintable() and not ch.isspace() for ch in cleaned):
        return None
    if not _has_visible(cleaned):
        return None
    return cleaned


def doc_validator(state, fault):
    # state: (field, text)
    field, text = state
    if field == "title":
        if not _metadata_clean(text, fault=fault):
            return ("error", "title-control")
        if _visible_name(text) is None and fault != "allow invisible title":
            return ("error", "title-visible")
        return ("ok", text)
    if not _metadata_clean(text, allow_newline=True, fault=fault):
        return ("error", "content-control")
    return ("ok", text)


DOC_VALIDATOR_FAULTS = ("allow forbidden categories", "allow invisible title", "allow newline in title")

DOC_TEXTS = (
    "Quarterly plan", "bad\x00title", "line\nbreak", "   ", "\u115f\u1160",
    "🎉 launch", "\ufeffx", "a\u200db", "", "tab\tname", "x\u2028y",
)


def doc_validator_rows():
    items = []
    for field, text in product(("title", "content"), DOC_TEXTS):
        items.append((f"{field}-{DOC_TEXTS.index(text)}", (field, text)))
    return observable_rows(computed_rows(items, doc_validator), doc_validator, DOC_VALIDATOR_FAULTS)


matrix(KNOW_ROUTES, "doc-create-title-content-validators", (
    "def _title_is_clean(cls, value: str) -> str:",
    "if not metadata_text_is_clean(value):",
    "if normalize_visible_name(value) is None:",
    "def _content_is_clean(cls, value: str) -> str:",
    "if not metadata_text_is_clean(value, allow_newline=True):",
), doc_validator_rows(), doc_validator, DOC_VALIDATOR_FAULTS, gap=700)


# --- Knowledge service: snippet window -----------------------------------------


def snippet_model(state, fault):
    # state: (content, query, size)
    content, query, size = state
    index = content.lower().find(query.lower())
    if index < 0:
        window = 60 if fault == "default snippet size 60" else size
        return content[:window]
    before = 20 if fault == "narrow before window" else 40
    after = 40 if fault == "narrow after window" else 80
    start = max(index - before, 0)
    end = min(index + len(query) + after, len(content))
    prefix = "..." if start > 0 and fault != "drop ellipses" else ""
    suffix = "..." if end < len(content) and fault != "drop ellipses" else ""
    return f"{prefix}{content[start:end]}{suffix}"


SNIPPET_FAULTS = (
    "narrow before window", "narrow after window", "drop ellipses", "default snippet size 60",
)


def snippet_rows():
    items = []
    templates = []
    for total, marker_at in ((50, 0), (50, 10), (200, 0), (200, 39), (200, 40), (200, 41),
                             (200, 100), (200, 190), (300, 150), (30, 5)):
        content = ("a" * marker_at) + "MARK" + ("b" * max(total - marker_at - 4, 0))
        templates.append((f"len{total}-at{marker_at}", content))
    templates.append(("nomatch-long", "x" * 200))
    templates.append(("empty-content", ""))
    for label, content in templates:
        for query in ("mark", "MARK", "absent", ""):
            items.append((f"{label}-q-{query!r}", (content, query, 120)))
    return observable_rows(computed_rows(items, snippet_model), snippet_model, SNIPPET_FAULTS)


matrix(KNOW_SERVICE, "knowledge-search-snippet-window", (
    "def _snippet(content: str, query: str, size: int = 120) -> str:",
    "index = content.lower().find(query.lower())",
    "return content[:size]",
    "start = max(index - 40, 0)",
    "end = min(index + len(query) + 80, len(content))",
), snippet_rows(), snippet_model, SNIPPET_FAULTS, gap=500)


# --- Knowledge service: list_docs limit+1 has_more ------------------------------


def list_docs_model(state, fault):
    # state: (available, limit)
    available, limit = state
    fetched = list(range(min(available, limit + 1)))
    shown_limit = limit + 1 if fault == "return lookahead row" else limit
    return (min(len(fetched), shown_limit), len(fetched) > limit)


LIST_DOCS_FAULTS = ("return lookahead row",)


def list_docs_rows():
    items = []
    for limit in (1, 20, 100):
        for available in (0, 1, limit, limit + 1, limit + 5):
            items.append((f"avail-{available}-limit-{limit}", (available, limit)))
    return observable_rows(computed_rows(items, list_docs_model), list_docs_model, LIST_DOCS_FAULTS)


matrix(KNOW_SERVICE, "knowledge-list-lookahead-has-more", (
    ".order_by(KnowledgeDoc.updated_at.desc(), KnowledgeDoc.id)",
    ".limit(limit + 1)",
    "docs = list(result.scalars().all())",
    "return docs[:limit], len(docs) > limit",
), list_docs_rows(), list_docs_model, LIST_DOCS_FAULTS, gap=500)


# --- Knowledge service: search ordering tie-break (Wave 179B) --------------------


def search_order(state, fault):
    # state: tuple of (doc_id, updated_rank); higher rank is newer.
    docs = list(state)
    ordered = sorted(docs, key=lambda d: (-d[1], d[0]))
    if fault == "drop id tiebreak":
        ordered = sorted(docs, key=lambda d: -d[1])
    if fault == "ascending updated first":
        ordered = sorted(docs, key=lambda d: (d[1], d[0]))
    if fault == "no limit 20":
        return tuple(doc_id for doc_id, _ in ordered)
    return tuple(doc_id for doc_id, _ in ordered[:20])


SEARCH_ORDER_FAULTS = ("drop id tiebreak", "ascending updated first", "no limit 20")


def search_order_rows():
    items = []
    base_ties = (("doc-b", 5), ("doc-a", 5), ("doc-c", 5))
    items.append(("ties-abc", base_ties))
    items.append(("ties-reversed-input", tuple(reversed(base_ties))))
    items.append(("mixed-updates", (("doc-a", 1), ("doc-c", 9), ("doc-b", 9), ("doc-d", 3))))
    many = tuple((f"doc-{i:02d}", 7) for i in range(24, -1, -1))
    items.append(("many-ties-25", many))
    items.append(("single", (("only", 1),)))
    items.append(("empty", ()))
    for suffix in ("x", "y"):
        items.append((f"ties-ids-{suffix}", (("id-b" + suffix, 2), ("id-a" + suffix, 2))))
    return observable_rows(computed_rows(items, search_order), search_order, SEARCH_ORDER_FAULTS)


matrix(KNOW_SERVICE, "knowledge-search-stable-id-tiebreak", (
    "escaped = query.replace(\"\\\\\", \"\\\\\\\\\").replace(\"%\", \"\\\\%\").replace(\"_\", \"\\\\_\")",
    ".order_by(KnowledgeDoc.updated_at.desc())",
    ".order_by(KnowledgeDoc.id)",
    ".limit(20)",
), search_order_rows(), search_order, SEARCH_ORDER_FAULTS, gap=900)

# --- Frontend: roomPanelText / roomPersonLabel (Wave 183C) ---------------------

_ID_RE = re.compile(r"\b(?:[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}|0x[a-f0-9]{40})\b", re.I)
_HIDDEN = "〔编号已隐藏〕"


def room_panel_text_model(state, fault):
    kind, value = state
    if kind != "string":
        if fault == "stringify non-string":
            return str(value)
        return ""
    text = value if fault == "skip trim" else value.strip()
    if re.match(r"^[{[]", text):
        try:
            parsed = json.loads(text)
        except Exception:
            parsed = "__parse_error__"
        if parsed != "__parse_error__" and (parsed is None or isinstance(parsed, (dict, list))):
            if fault == "return machine payload text":
                return text
            return ""
    if fault == "keep identifiers":
        return text
    return _ID_RE.sub(_HIDDEN, text)


def person_label_model(state, fault):
    text = room_panel_text_model(state, fault)
    if fault == "leak hidden placeholder as label":
        return text
    return "" if text == _HIDDEN else text


PANEL_FAULTS = ("skip trim", "return machine payload text", "keep identifiers", "stringify non-string")

PANEL_VALUES = (
    ("string", "  hello  "), ("string", "plain text"), ("string", ""), ("string", "   "),
    ("string", '{"a": 1}'), ("string", "[1, 2]"), ("string", "[not json"), ("string", "{broken"),
    ("string", '"quoted"'), ("string", "123"),
    ("string", "see 01234567-89ab-cdef-0123-456789abcdef end"),
    ("string", "01234567-89AB-CDEF-0123-456789ABCDEF"),
    ("string", "addr 0x0123456789abcdef0123456789abcdef01234567 ok"),
    ("string", "0x0123456789abcdef0123456789abcdef01234567"),
    ("string", "01234567-89ab-cdef-0123-456789abcdef"),
    ("string", "a01234567-89ab-cdef-0123-456789abcdefb"),
    ("string", "two 01234567-89ab-cdef-0123-456789abcdef and 89abcdef-0123-4567-89ab-cdef01234567"),
    ("string", "  padded 01234567-89ab-cdef-0123-456789abcdef  "),
    ("number", 42), ("number", 0), ("boolean", True), ("null", None),
    ("undefined", "undefined"), ("object", "obj"), ("array", "arr"),
    ("string", "[null]"), ("string", "[]"), ("string", "{}"), ("string", "  [1]  "),
)


def panel_rows():
    items = [(f"value-{i}", v) for i, v in enumerate(PANEL_VALUES)]
    return observable_rows(computed_rows(items, room_panel_text_model), room_panel_text_model, PANEL_FAULTS)


matrix("frontend/src/components/panels/roomPanelText.ts", "room-panel-text-scrubbing", (
    "const identifier =",
    "if (typeof value !== \"string\") return \"\";",
    "const text = value.trim();",
    "if (/^[{[]/u.test(text)) {",
    "if (typeof parsed === \"object\") return \"\";",
    "return text.replace(identifier, \"〔编号已隐藏〕\");",
), panel_rows(), room_panel_text_model, PANEL_FAULTS, gap=700)

PERSON_FAULTS = PANEL_FAULTS + ("leak hidden placeholder as label",)


def person_rows():
    items = [(f"person-{i}", v) for i, v in enumerate(PANEL_VALUES)]
    return observable_rows(computed_rows(items, person_label_model), person_label_model, PERSON_FAULTS)


matrix("frontend/src/components/panels/roomPanelText.ts", "room-person-label-placeholder", (
    "export function roomPersonLabel(value: unknown): string {",
    "const text = roomPanelText(value);",
    "return text === \"〔编号已隐藏〕\" ? \"\" : text;",
), person_rows(), person_label_model, PERSON_FAULTS, gap=350)


# --- Frontend: TasksPanel status / progress ------------------------------------

TASK_STATUS_MAP = {
    "input_required": (0, "待确认", "warn"),
    "submitted": (1, "已提交", "info"),
    "queued": (1, "等待开始", "info"),
    "working": (1, "处理中", "info"),
    "completed": (2, "已完成", "ok"),
    "failed": (2, "未完成", "danger"),
    "canceled": (2, "已取消", "neutral"),
}
UNKNOWN_STATUS = (1, "状态待更新", "neutral")


def task_status_model(state, fault):
    value = state
    if fault == "unknown status falls to completed group" and value not in TASK_STATUS_MAP:
        return (2, "状态待更新", "neutral")
    if fault == "input required is in-progress" and value == "input_required":
        return (1, "待确认", "warn")
    return TASK_STATUS_MAP.get(value, UNKNOWN_STATUS)


TASK_STATUS_VALUES = tuple(TASK_STATUS_MAP) + (
    "WORKING", " working", "working ", "", "done", "pending", "Input_Required", "input-required",
)
TASK_STATUS_FAULTS = ("unknown status falls to completed group", "input required is in-progress")


def task_status_rows():
    items = [(f"status-{i}", v) for i, v in enumerate(TASK_STATUS_VALUES)]
    return observable_rows(computed_rows(items, task_status_model), task_status_model, TASK_STATUS_FAULTS)


matrix("frontend/src/components/panels/TasksPanel.tsx", "task-status-group-label-tone", (
    "[\"input_required\", { group: 0, label: \"待确认\", tone: \"warn\" }],",
    "[\"completed\", { group: 2, label: \"已完成\", tone: \"ok\" }],",
    "const unknownStatus = { group: 1, label: \"状态待更新\", tone: \"neutral\" };",
    "return status.get(value) ?? unknownStatus;",
), task_status_rows(), task_status_model, TASK_STATUS_FAULTS, gap=1100)


def task_progress_model(state, fault):
    kind, value = state
    if kind != "number":
        if fault == "accept numeric strings" and kind == "string":
            try:
                return float(value) or None
            except Exception:
                return None
        return None
    import math
    if not math.isfinite(value):
        return None
    if fault == "accept out of range":
        return value
    low_ok = value >= 0 if fault == "include zero progress" else value > 0
    high_ok = value <= 100 if fault == "include complete progress" else value < 100
    return value if (low_ok and high_ok) else None


PROGRESS_FAULTS = ("include zero progress", "include complete progress", "accept out of range", "accept numeric strings")


def progress_rows():
    values = [
        ("number", 0.5), ("number", 1), ("number", 50), ("number", 99.9), ("number", 99),
        ("number", 0), ("number", 100), ("number", -1), ("number", 101),
        ("number", float("nan")), ("number", float("inf")), ("number", float("-inf")),
        ("string", "50"), ("string", ""), ("boolean", True), ("null", None),
        ("undefined", None), ("number", 0.001), ("number", 99.999), ("object", 50),
    ]
    items = [(f"progress-{i}-{v[0]}", v) for i, v in enumerate(values)]
    return observable_rows(computed_rows(items, task_progress_model), task_progress_model, PROGRESS_FAULTS)


matrix("frontend/src/components/panels/TasksPanel.tsx", "task-progress-open-interval", (
    "export function taskProgress(value: unknown): number | null {",
    "return typeof value === \"number\" && Number.isFinite(value) && value > 0 && value < 100 ? value : null;",
), progress_rows(), task_progress_model, PROGRESS_FAULTS, gap=300)


# --- Frontend: pendingApprovals filtering (TasksPanel) --------------------------

def pending_approval_model(state, fault):
    shape, axes = state
    (is_record, id_str, room_str, status_pending, title_str, desc_ok,
     meta_record, task_id_str, risk) = axes
    if shape in ("throw", "ok-notarray"):
        return ("kept",) if fault == "accept malformed envelope" else ("throw",)
    valid = (
        (is_record or fault == "accept non-record row")
        and (id_str or fault == "accept non-string id")
        and (room_str or fault == "accept non-string room")
        and (status_pending or fault == "accept non-pending row")
        and (title_str or fault == "accept non-string title")
        and (desc_ok or fault == "accept bad description")
        and (meta_record or fault == "accept non-record metadata")
        and (task_id_str or fault == "accept non-string task id")
        and (risk in ("low", "medium", "high") or fault == "accept unknown risk")
    )
    if not valid:
        return ("dropped",)
    return ("kept", risk if risk in ("low", "medium", "high") else "low")


PENDING_FAULTS = (
    "accept malformed envelope", "accept non-record row", "accept non-string id",
    "accept non-string room", "accept non-pending row", "accept non-string title",
    "accept bad description", "accept non-record metadata",
    "accept non-string task id", "accept unknown risk",
)


def pending_rows():
    good = (True, True, True, True, True, True, True, True, "low")
    items = [("good-low", ("ok", good))]
    for risk in ("medium", "high"):
        items.append((f"good-{risk}", ("ok", good[:8] + (risk,))))
    axis_names = ("record", "id", "room", "pending", "title", "desc", "meta", "taskid")
    for idx, axis in enumerate(axis_names):
        bad = list(good); bad[idx] = False
        items.append((f"bad-{axis}", ("ok", tuple(bad))))
    items.append(("bad-risk-urgent", ("ok", good[:8] + ("urgent",))))
    items.append(("bad-risk-empty", ("ok", good[:8] + ("",))))
    items.append(("throw-notrecord", ("throw", good)))
    items.append(("throw-notarray", ("ok-notarray", good)))
    for risk in ("medium", "high"):
        for idx, axis in enumerate(axis_names):
            bad = list(good[:8] + (risk,)); bad[idx] = False
            items.append((f"{risk}-bad-{axis}", ("ok", tuple(bad))))
    return observable_rows(computed_rows(items, pending_approval_model), pending_approval_model, PENDING_FAULTS)


matrix("frontend/src/components/panels/TasksPanel.tsx", "pending-approvals-row-filtering", (
    "function pendingApprovals(value: unknown): Approval[] {",
    "if (!isRecord(value) || !Array.isArray(value.approvals)) throw new Error(\"Invalid room approvals\");",
    "if (!isRecord(row) || typeof row.id !== \"string\" || typeof row.room_id !== \"string\"",
    "|| row.status !== \"pending\" || typeof row.title !== \"string\"",
    "|| !isRecord(row.metadata) || typeof row.metadata.task_id !== \"string\"",
    "|| (row.risk_level !== \"low\" && row.risk_level !== \"medium\" && row.risk_level !== \"high\")) return [];",
), pending_rows(), pending_approval_model, PENDING_FAULTS, gap=1100)


# --- Frontend: ApprovalAction confirm + endpoint --------------------------------

def approval_action_model(state, fault):
    risk, confirm, deciding, id_kind = state
    approval_id = {"plain": "ap-1", "slash": "a/b", "space": "a b", "unicode": "审批"}[id_kind]
    if deciding and fault != "ignore in-flight guard":
        return ("blocked",)
    if risk != "low" and not confirm and fault != "skip confirm for non-low risk":
        return ("needs-confirm",)
    if risk == "low":
        if fault == "low risk uses single approve endpoint":
            return ("call", "single", approval_id)
        return ("call", "batch-decide", (approval_id,))
    return ("call", "single", approval_id)


APPROVAL_ACTION_FAULTS = (
    "ignore in-flight guard", "skip confirm for non-low risk", "low risk uses single approve endpoint",
)


def approval_action_rows():
    items = []
    for risk, confirm, deciding, id_kind in product(
        ("low", "medium", "high"), (False, True), (False, True), ("plain", "slash", "space", "unicode")
    ):
        items.append((f"{risk}-confirm-{confirm}-deciding-{deciding}-{id_kind}",
                      (risk, confirm, deciding, id_kind)))
    return observable_rows(
        computed_rows(items, approval_action_model), approval_action_model, APPROVAL_ACTION_FAULTS)


matrix("frontend/src/components/panels/TasksPanel.tsx", "approval-action-confirm-and-endpoint", (
    "const lowRisk = approval.risk_level === \"low\";",
    "mutationFn: () => lowRisk",
    "? apiJson(\"/api/v1/approvals/batch-decide\", {",
    ": apiJson(`/api/v1/approvals/${encodeURIComponent(approval.id)}/approve`, {",
    "function approve() {",
    "if (deciding.current) return;",
    "if (!lowRisk && !confirm) {",
), approval_action_rows(), approval_action_model, APPROVAL_ACTION_FAULTS, gap=1100)


# --- Frontend: approval details dedup --------------------------------------------

def approval_details_model(state, fault):
    title, requested, description_raw, risk_summary = state
    description = "" if description_raw is None else description_raw.strip()
    candidates = [requested, description, risk_summary]
    seen = []
    for text in candidates:
        if not text:
            continue
        if text == title and fault != "keep title-equal details":
            continue
        if text in seen and fault != "keep duplicate details":
            continue
        seen.append(text)
    return tuple(seen)


DETAIL_FAULTS = ("keep duplicate details", "keep title-equal details")


def approval_details_rows():
    items = []
    for requested, description, risk_summary in product(
        ("Do the thing", "Same as title", ""),
        ("Detail text", "Same as title", None),
        ("Risk note", "Do the thing", ""),
    ):
        items.append((f"req-{requested!r}-desc-{description!r}-risk-{risk_summary!r}",
                      ("Same as title", requested, description, risk_summary)))
    items.append(("empty-title", ("", "req", "desc", "risk")))
    return observable_rows(
        computed_rows(items, approval_details_model), approval_details_model, DETAIL_FAULTS)


matrix("frontend/src/components/panels/TasksPanel.tsx", "approval-details-dedup-and-title-filter", (
    "const title = roomPanelText(approval.title);",
    "if (!title) return null;",
    "const details = [...new Set([approval.requestedAction, roomPanelText(approval.description), approval.riskSummary])]",
    ".filter((text) => text && text !== title);",
), approval_details_rows(), approval_details_model, DETAIL_FAULTS, gap=600)


# --- Frontend: task grouping + approval query enable -------------------------------

def task_grouping_model(state, fault):
    counts = [0, 0, 0]
    order = []
    for status in state:
        group = task_status_model(status, fault)[0]
        counts[group] += 1
        order.append(group)
    return (tuple(counts), tuple(order))


GROUP_FAULTS = TASK_STATUS_FAULTS


def grouping_rows():
    representatives = ("input_required", "submitted", "working", "completed", "failed", "mystery")
    items = [(f"single-{s}", (s,)) for s in representatives]
    items += [(f"pair-{a}-{b}", (a, b)) for a in representatives for b in representatives]
    items.append(("empty", ()))
    items.append(("triple-mixed", ("input_required", "working", "completed")))
    items.append(("triple-unknowns", ("x", "y", "working")))
    return observable_rows(computed_rows(items, task_grouping_model), task_grouping_model, GROUP_FAULTS)


matrix("frontend/src/components/panels/TasksPanel.tsx", "task-grouping-by-status", (
    "const sections = groups.map((group) => ({ ...group, tasks: [] as RoomTask[] }));",
    "for (const task of tasks) sections[taskStatus(task.status).group].tasks.push(task);",
), grouping_rows(), task_grouping_model, GROUP_FAULTS, gap=400)


def approvals_enabled_model(state, fault):
    room_id, user_id, can_approve, has_task = state
    enabled = bool(room_id and user_id and can_approve and has_task)
    if fault == "enable without task needing approval" and room_id and user_id and can_approve:
        enabled = True
    if fault == "enable without can-approve" and room_id and user_id and has_task and can_approve:
        enabled = True
    if fault == "enable without can-approve" and room_id and user_id and has_task:
        enabled = True
    if fault == "enable without user" and room_id and can_approve and has_task:
        enabled = True
    return enabled


ENABLED_FAULTS = (
    "enable without task needing approval", "enable without can-approve", "enable without user",
)


def enabled_rows():
    items = []
    for state in product((True, False), repeat=4):
        items.append((f"room-{state[0]}-user-{state[1]}-can-{state[2]}-task-{state[3]}", state))
    return observable_rows(
        computed_rows(items, approvals_enabled_model), approvals_enabled_model, ENABLED_FAULTS)


matrix("frontend/src/components/panels/TasksPanel.tsx", "approvals-query-enable-predicate", (
    "enabled: Boolean(roomId && userId && canApprove && tasks.some((task) => task.status === \"input_required\" && task.approval_id)),",
), enabled_rows(), approvals_enabled_model, ENABLED_FAULTS, gap=200)


# --- Frontend: follow/copy affordances --------------------------------------------

def follow_model(state, fault):
    target, source, named_label, query_text, on_follow = state
    if fault == "ignore names map":
        name = target or source
    elif fault == "use source before target":
        name = named_label or source or target
    else:
        name = named_label or target or source
    if fault == "leak placeholder name":
        pass
    elif name == _HIDDEN:
        name = ""
    summary = query_text
    follow_text = None
    if on_follow:
        follow_text = f"{('@' + name + ' ') if name else ''}请跟进{('这项任务：' + summary) if summary else '这项任务。'}"
    return (name, summary, follow_text, bool(on_follow or summary), bool(summary))


FOLLOW_FAULTS = ("use source before target", "ignore names map", "leak placeholder name")


def follow_rows():
    items = []
    for target, source, named, query_text, on_follow in product(
        ("agent-t", ""), ("agent-s", ""),
        (None, "Named Agent"), ("short query", "", '{"json":true}'),
        (True, False),
    ):
        effective = "" if query_text == '{"json":true}' else (query_text or "")
        state = (target, source, named, effective, on_follow)
        items.append((f"t-{target!r}-s-{source!r}-n-{named!r}-q-{effective!r}-follow-{on_follow}", state))
    items.append(("placeholder-name", ("agent-t", "", _HIDDEN, "q", True)))
    return observable_rows(computed_rows(items, follow_model), follow_model, FOLLOW_FAULTS)


matrix("frontend/src/components/panels/TasksPanel.tsx", "task-follow-copy-affordances", (
    "const name = roomPersonLabel(names?.get(task.target_agent || task.source_agent) || task.target_agent || task.source_agent);",
    "const summary = roomPanelText(task.query);",
    "const approval = canApprove && task.status === \"input_required\" && task.approval_id",
    "{onFollow || summary ? <div className=\"room-panel__actions\">",
    "{summary && <button type=\"button\" onClick={() => void copy(summary)}>",
), follow_rows(), follow_model, FOLLOW_FAULTS, gap=1400)


# --- Frontend: KnowledgePanel draft bounds ----------------------------------------

def knowledge_draft_model(state, fault):
    # state: (title_core_len, title_pad, content_core_len, content_pad)
    title_core, title_pad, content_core, content_pad = state
    title_len = title_core + (0 if fault == "skip title trim" else title_pad) if fault != "skip trim" else title_core + title_pad
    if fault == "skip trim":
        title_len = title_core + title_pad
        content_len = content_core + content_pad
    else:
        title_len = title_core
        content_len = content_core
    title_cap = 1000 if fault == "raise title cap" else 256
    content_cap = 100000 if fault == "raise content cap" else 65536
    title_ok = title_len > 0 or fault == "allow empty title"
    content_ok = content_len > 0 or fault == "allow empty content"
    if title_ok and title_len <= title_cap and content_ok and content_len <= content_cap:
        return (title_len, content_len)
    return None


DRAFT_FAULTS = ("skip trim", "raise title cap", "raise content cap", "allow empty title", "allow empty content")


def draft_rows():
    items = []
    for title_core, title_pad, content_core, content_pad in product(
        (0, 1, 255, 256, 257), (0, 2), (0, 1, 65535, 65536, 65537), (0, 1)
    ):
        state = (title_core, title_pad, content_core, content_pad)
        items.append((f"t{title_core}+{title_pad}-c{content_core}+{content_pad}", state))
    return observable_rows(computed_rows(items, knowledge_draft_model), knowledge_draft_model, DRAFT_FAULTS)


matrix("frontend/src/components/panels/KnowledgePanel.tsx", "knowledge-draft-trim-and-length-bounds", (
    "export function knowledgeDraft(title: string, content: string) {",
    "const draft = { title: title.trim(), content: content.trim() };",
    "return draft.title && draft.title.length <= 256 && draft.content && draft.content.length <= 65536 ? draft : null;",
), draft_rows(), knowledge_draft_model, DRAFT_FAULTS, gap=400)


# --- Frontend: knowledgeDate -------------------------------------------------------

def knowledge_date_model(state, fault):
    # state: (kind,) kind in valid-iso/valid-date/invalid/empty/garbage
    kind = state
    if kind.startswith("valid"):
        return None if fault == "hide valid dates" else "formatted"
    if fault == "return raw invalid dates":
        return "raw"
    return None


DATE_FAULTS = ("hide valid dates", "return raw invalid dates")


def knowledge_date_rows():
    kinds = ("valid-iso", "valid-date", "valid-offset", "invalid-month", "invalid-empty", "invalid-garbage", "invalid-nullish")
    items = [(f"date-{k}", k) for k in kinds]
    return observable_rows(computed_rows(items, knowledge_date_model), knowledge_date_model, DATE_FAULTS)


matrix("frontend/src/components/panels/KnowledgePanel.tsx", "knowledge-date-validity", (
    "export function knowledgeDate(value: string): string | null {",
    "const time = new Date(value);",
    "return Number.isFinite(time.getTime()) ? dateFormat.format(time) : null;",
), knowledge_date_rows(), knowledge_date_model, DATE_FAULTS, gap=300)


# --- Frontend: document summary/page/detail validation ------------------------------

def document_validation_model(state, fault):
    # state: (fn, axes) axes booleans per function (see generators)
    fn, axes = state
    if fn == "summary":
        is_record, id_str, title_str, updated_str = axes
        ok = (is_record and id_str and title_str and updated_str)
        if fault == "accept malformed summary" and is_record:
            ok = True
        return ("summary",) if ok else ("throw", "Invalid room document")
    if fn == "page":
        is_record, docs_array, has_more_bool, docs_wellformed = axes
        ok = is_record and docs_array and has_more_bool and docs_wellformed
        if fault == "accept malformed page" and is_record:
            ok = has_more_bool or docs_array
        return ("page", has_more_bool) if ok else ("throw", "Invalid room document page")
    # detail
    wrapper_record, doc_record, content_str, author_ok, summary_ok = axes
    ok = wrapper_record and doc_record and content_str and author_ok and summary_ok
    if fault == "accept malformed detail" and wrapper_record:
        ok = content_str
    return ("detail",) if ok else ("throw", "Invalid room document detail")


DOC_VAL_FAULTS = ("accept malformed summary", "accept malformed page", "accept malformed detail")


def document_validation_rows():
    items = [("summary-good", ("summary", (True, True, True, True)))]
    for idx, axis in enumerate(("record", "id", "title", "updated")):
        axes = [True] * 4; axes[idx] = False
        items.append((f"summary-bad-{axis}", ("summary", tuple(axes))))
    items.append(("page-good-more", ("page", (True, True, True, True))))
    items.append(("page-good-nomore", ("page", (True, True, False, True))))
    for idx, axis in enumerate(("record", "docs", "hasmore-type", "docs-shape")):
        axes = [True] * 4; axes[idx] = False
        items.append((f"page-bad-{axis}", ("page", tuple(axes))))
    items.append(("detail-good", ("detail", (True, True, True, True, True))))
    for idx, axis in enumerate(("wrapper", "doc", "content", "author", "summary")):
        axes = [True] * 5; axes[idx] = False
        items.append((f"detail-bad-{axis}", ("detail", tuple(axes))))
    return observable_rows(
        computed_rows(items, document_validation_model), document_validation_model, DOC_VAL_FAULTS)


matrix("frontend/src/components/panels/KnowledgePanel.tsx", "document-summary-page-detail-validation", (
    "function documentSummary(value: unknown): DocumentSummary {",
    "if (!isRecord(value) || typeof value.id !== \"string\" || typeof value.title !== \"string\" || typeof value.updated_at !== \"string\") {",
    "throw new Error(\"Invalid room document\");",
    "function documentPage(value: unknown): DocumentPage {",
    "if (!isRecord(value) || !Array.isArray(value.docs) || typeof value.has_more !== \"boolean\") {",
    "function documentDetail(value: unknown): RoomDocument {",
    "|| (value.doc.author_id !== null && typeof value.doc.author_id !== \"string\")) {",
), document_validation_rows(), document_validation_model, DOC_VAL_FAULTS, gap=1800)


# --- Frontend: next page param + document dedup -------------------------------------

def next_page_model(state, fault):
    # state: (has_more, pages_loaded)
    has_more, pages = state
    if fault == "always request next page":
        has_more = True
    if fault == "page param off by one":
        return (pages + 1) * 10 if has_more else None
    return pages * 10 if has_more else None


NEXT_PAGE_FAULTS = ("always request next page", "page param off by one")


def next_page_rows():
    items = []
    for has_more, pages in product((True, False), (1, 2, 3, 5)):
        items.append((f"more-{has_more}-pages-{pages}", (has_more, pages)))
    return observable_rows(computed_rows(items, next_page_model), next_page_model, NEXT_PAGE_FAULTS)


matrix("frontend/src/components/panels/KnowledgePanel.tsx", "knowledge-next-page-param", (
    "const pageSize = 10;",
    "getNextPageParam: (lastPage, pages) => lastPage.has_more ? pages.length * pageSize : undefined,",
), next_page_rows(), next_page_model, NEXT_PAGE_FAULTS, gap=1800)


def dedup_docs_model(state, fault):
    # state: tuple of (doc_id, version) in arrival order across pages.
    result = {}
    order = []
    for doc_id, version in state:
        if doc_id in result and fault != "keep first version":
            result[doc_id] = version
            if fault == "move duplicate to end":
                order.remove(doc_id); order.append(doc_id)
            continue
        if doc_id in result:
            continue
        result[doc_id] = version
        order.append(doc_id)
    if fault == "do not dedup":
        return tuple(state)
    return tuple((doc_id, result[doc_id]) for doc_id in order)


DEDUP_FAULTS = ("keep first version", "move duplicate to end", "do not dedup")


def dedup_rows():
    items = [
        ("empty", ()),
        ("single", (("a", 1),)),
        ("dup-same-id-newer", (("a", 1), ("b", 1), ("a", 2))),
        ("dup-first-page", (("a", 1), ("a", 2), ("b", 1))),
        ("three-ids", (("a", 1), ("b", 1), ("c", 1))),
        ("all-same", (("a", 1), ("a", 2), ("a", 3))),
        ("interleaved", (("a", 1), ("b", 1), ("a", 2), ("b", 2), ("c", 1))),
        ("two-pages", (("a", 1), ("b", 1), ("c", 1), ("b", 2), ("d", 1))),
    ]
    return observable_rows(computed_rows(items, dedup_docs_model), dedup_docs_model, DEDUP_FAULTS)


matrix("frontend/src/components/panels/KnowledgePanel.tsx", "knowledge-documents-dedup-by-id", (
    "const documents = [...new Map(knowledge.data?.pages.flatMap((page) => page.docs).map((doc) => [doc.id, doc])).values()];",
), dedup_rows(), dedup_docs_model, DEDUP_FAULTS, gap=200)


# --- Frontend: KnowledgeCard perform --------------------------------------------

def knowledge_perform_model(state, fault):
    # state: (action, inflight_start, fetch_ok, mounted, clipboard_ok)
    action, inflight, fetch_ok, mounted, clipboard_ok = state
    if inflight and fault != "ignore in-flight guard":
        return ("ignored", "", False, False)
    if not fetch_ok:
        feedback = ""
        if mounted or fault == "feedback after unmount":
            feedback = "copy-failed" if action == "copy" else "open-failed"
            if fault == "copy failure uses open message" and action == "copy":
                feedback = "open-failed"
        return ("fetch-failed", feedback, False, False)
    if not mounted and fault != "apply after unmount":
        return ("dropped-unmounted", "", False, False)
    expanded = action == "open"
    quoted = action == "quote"
    feedback = ""
    if action == "copy":
        if clipboard_ok:
            feedback = "copied"
        else:
            feedback = "copy-failed"
            if fault == "copy failure uses open message":
                feedback = "open-failed"
    return ("done", feedback, expanded, quoted)


PERFORM_FAULTS = (
    "ignore in-flight guard", "feedback after unmount", "apply after unmount",
    "copy failure uses open message",
)


def perform_rows():
    items = []
    for action, inflight, fetch_ok, mounted, clipboard_ok in product(
        ("open", "copy", "quote"), (False, True), (True, False), (True, False), (True, False)
    ):
        items.append((f"{action}-inflight-{inflight}-fetch-{fetch_ok}-mounted-{mounted}-clip-{clipboard_ok}",
                      (action, inflight, fetch_ok, mounted, clipboard_ok)))
    return observable_rows(
        computed_rows(items, knowledge_perform_model), knowledge_perform_model, PERFORM_FAULTS)


matrix("frontend/src/components/panels/KnowledgePanel.tsx", "knowledge-card-perform-actions", (
    "async function perform(action: \"open\" | \"copy\" | \"quote\") {",
    "if (inFlight.current) return;",
    "inFlight.current = true;",
    "if (!mounted.current) return;",
    "if (action === \"quote\") onQuote?.(`引用《${title}》\\n${detail.content}`);",
    "if (mounted.current) onFeedback(action === \"copy\" ? \"未能复制资料，请重试。\" : \"暂时无法打开资料，请重试。\");",
), perform_rows(), knowledge_perform_model, PERFORM_FAULTS, gap=1500)


# --- Frontend: KnowledgePanel submit guard + visible sections ----------------------

def knowledge_submit_model(state, fault):
    # state: (can_create, submitting, draft_valid)
    can_create, submitting, draft_valid = state
    if (not can_create or submitting) and fault != "submit while pending":
        if fault == "block only when submitting" and submitting:
            return ("blocked-submitting",)
        return ("blocked",)
    if fault == "submit while pending" and submitting:
        return ("mutate",) if draft_valid else ("input-error",)
    if not can_create and fault == "submit while pending":
        return ("mutate",) if draft_valid else ("input-error",)
    return ("mutate",) if draft_valid else ("input-error",)


SUBMIT_FAULTS = ("submit while pending", "block only when submitting")


def submit_rows():
    items = []
    for state in product((True, False), repeat=3):
        items.append((f"can-{state[0]}-submitting-{state[1]}-valid-{state[2]}", state))
    return observable_rows(
        computed_rows(items, knowledge_submit_model), knowledge_submit_model, SUBMIT_FAULTS)


matrix("frontend/src/components/panels/KnowledgePanel.tsx", "knowledge-panel-submit-guard", (
    "function submit(event: FormEvent<HTMLFormElement>) {",
    "if (!canCreate || submitting.current) return;",
    "const draft = knowledgeDraft(String(fields.get(\"title\") ?? \"\"), String(fields.get(\"content\") ?? \"\"));",
    "if (!draft) {",
    "submitting.current = true;",
    "create.mutate(draft);",
), submit_rows(), knowledge_submit_model, SUBMIT_FAULTS, gap=800)


def knowledge_sections_model(state, fault):
    # state: (encrypted, is_pending, is_error, has_docs, can_create, editing)
    encrypted, is_pending, is_error, has_docs, can_create, editing = state
    if encrypted and fault != "show hub sections in encrypted room":
        return ("encrypted-empty",)
    visible = []
    if has_docs:
        visible.append("intro")
    if not is_pending and not is_error and not has_docs:
        visible.append("empty")
    if is_pending and fault != "hide loading note":
        visible.append("loading")
    if is_error:
        visible.append("error-retry")
    if can_create and not editing:
        visible.append("create-button")
    if can_create and editing:
        visible.append("create-form")
    if not can_create and editing and fault == "show form without create permission":
        visible.append("create-form")
    if has_docs:
        visible.append("doc-list")
    return tuple(visible)


SECTIONS_FAULTS = (
    "show hub sections in encrypted room", "hide loading note", "show form without create permission",
)


def sections_rows():
    items = []
    for state in product((True, False), repeat=6):
        items.append((f"enc-{state[0]}-pend-{state[1]}-err-{state[2]}-docs-{state[3]}-can-{state[4]}-editing-{state[5]}", state))
    return observable_rows(
        computed_rows(items, knowledge_sections_model), knowledge_sections_model, SECTIONS_FAULTS)


matrix("frontend/src/components/panels/KnowledgePanel.tsx", "knowledge-panel-visible-sections", (
    "if (encrypted) return <div className=\"room-panel\">",
    "{documents.length > 0 && <p className=\"room-panel__intro\">{intro}</p>}",
    "{!knowledge.isPending && !knowledge.isError && documents.length === 0 && <section",
    "{knowledge.isPending && <p role=\"status\"",
    "{canCreate && !editing && <button type=\"button\" ref={createTrigger}",
    "{canCreate && editing && <form className=\"room-panel__card room-panel__form\" onSubmit={submit}>",
), sections_rows(), knowledge_sections_model, SECTIONS_FAULTS, gap=2200)


# --- Frontend: RoomInspector tab lookup / shortcuts --------------------------------

INSPECTOR_TABS = ("members", "invite", "rules", "activity", "tasks", "knowledge")
WORK_TABS = ("activity", "tasks", "knowledge")


def inspector_tab_model(state, fault):
    value = state
    if fault == "case-insensitive tab lookup" and isinstance(value, str):
        lowered = value.lower()
        return lowered if lowered in INSPECTOR_TABS else None
    if fault == "trim tab lookup" and isinstance(value, str):
        trimmed = value.strip()
        return trimmed if trimmed in INSPECTOR_TABS else None
    return value if value in INSPECTOR_TABS else None


TAB_FAULTS = ("case-insensitive tab lookup", "trim tab lookup")


def inspector_tab_rows():
    values = INSPECTOR_TABS + (None, "", "Tasks", " tasks", "tasks ", "unknown", "member")
    items = [(f"tab-{i}", v) for i, v in enumerate(values)]
    return observable_rows(
        computed_rows(items, inspector_tab_model), inspector_tab_model, TAB_FAULTS)


matrix("frontend/src/components/room/RoomInspector.tsx", "inspector-tab-lookup", (
    "const tabs = [",
    "{ id: \"members\", label: \"成员\" }, { id: \"invite\", label: \"邀请\" },",
    "{ id: \"tasks\", label: \"任务\" }, { id: \"knowledge\", label: \"资料\" },",
    "export function inspectorTab(value: string | null): InspectorTab | undefined {",
    "return tabs.find(({ id }) => id === value)?.id;",
), inspector_tab_rows(), inspector_tab_model, TAB_FAULTS, gap=800)


def shortcut_model(state, fault):
    # state: (tab_id, count_present)
    tab_id, count_present = state
    in_work = tab_id in WORK_TABS
    if fault == "every tab is a shortcut":
        in_work = tab_id in INSPECTOR_TABS
    if fault == "members is a shortcut" and tab_id == "members":
        in_work = True
    return (in_work, bool(in_work and count_present))


SHORTCUT_FAULTS = ("every tab is a shortcut", "members is a shortcut")


def shortcut_rows():
    items = []
    for tab_id, count_present in product(INSPECTOR_TABS, (True, False)):
        items.append((f"{tab_id}-count-{count_present}", (tab_id, count_present)))
    return observable_rows(computed_rows(items, shortcut_model), shortcut_model, SHORTCUT_FAULTS)


matrix("frontend/src/components/room/RoomInspector.tsx", "inspector-work-shortcuts", (
    "const workTabs = tabs.filter(({ id }) => id === \"tasks\" || id === \"knowledge\" || id === \"activity\");",
    "{workTabs.map(({ id, label }) => <button key={id} type=\"button\" onClick={() => onTab(id)}>",
    "{label}{counts[id] !== undefined && <span className=\"wb-inspector__count\">{counts[id]}</span>}",
), shortcut_rows(), shortcut_model, SHORTCUT_FAULTS, gap=600)


# --- Frontend: PeekContent slices / empty -------------------------------------------

def peek_model(state, fault):
    # state: (pending_count, pending_names_len, assistant_len, checklist_total_or_none)
    pending_count, names_len, assistants, checklist_total = state
    checklist_empty = checklist_total is None or checklist_total == 0
    empty = pending_count == 0 and assistants == 0 and checklist_empty
    if fault == "ignore checklist in empty check" and pending_count == 0 and assistants == 0:
        empty = True
    shown_names = min(names_len, 3)
    if fault == "show all pending names":
        shown_names = names_len
    overflow = pending_count > 3 or (fault == "overflow by names length" and names_len > 3)
    shown_assistants = min(assistants, 3)
    if fault == "show all assistants":
        shown_assistants = assistants
    hidden_assistants = assistants - shown_assistants
    return (empty, shown_names, overflow, shown_assistants, hidden_assistants)


PEEK_FAULTS = (
    "ignore checklist in empty check", "show all pending names",
    "overflow by names length", "show all assistants",
)


def peek_rows():
    items = []
    for pending_count, names_len, assistants, checklist_total in product(
        (0, 1, 3, 4, 7), (0, 2, 5), (0, 2, 3, 5), (None, 0, 4)
    ):
        state = (pending_count, names_len, assistants, checklist_total)
        items.append((f"p{pending_count}-n{names_len}-a{assistants}-c{checklist_total}", state))
    return observable_rows(computed_rows(items, peek_model), peek_model, PEEK_FAULTS)


matrix("frontend/src/components/room/RoomInspector.tsx", "peek-content-slices-and-empty-state", (
    "const assistantRows = activity.rows.slice(0, 3);",
    "const hiddenAssistants = activity.rows.length - assistantRows.length;",
    "const empty = model.pendingCount === 0 && model.assistantRows.length === 0 && (!model.checklist || model.checklist.total === 0);",
    "{model.pendingNames.length > 0 && <p>{model.pendingNames.slice(0, 3).join(\"、\")}{model.pendingCount > 3 ? ` 等 ${model.pendingCount} 位` : \"\"}</p>}",
), peek_rows(), peek_model, PEEK_FAULTS, gap=2400)


# --- Frontend: tab keyboard navigation ----------------------------------------------

def tab_key_model(state, fault):
    # state: (index, key)
    index, key = state
    tabs = INSPECTOR_TABS
    if key == "Home":
        return ("handled-select", tabs[-1] if fault == "home goes to last tab" else tabs[0])
    if key == "End":
        return ("handled-select", tabs[0] if fault == "end goes to first tab" else tabs[-1])
    if key in ("ArrowRight", "ArrowLeft"):
        delta = 1 if key == "ArrowRight" else -1
        if fault == "arrow keys do not wrap":
            nxt = min(max(index + delta, 0), len(tabs) - 1)
        else:
            nxt = (index + delta + len(tabs)) % len(tabs)
        return ("handled-tab-focus", tabs[nxt])
    if fault == "any key navigates tabs":
        return ("handled-tab-focus", tabs[index])
    return ("ignored",)


TAB_KEY_FAULTS = (
    "home goes to last tab", "end goes to first tab", "arrow keys do not wrap", "any key navigates tabs",
)


def tab_key_rows():
    items = []
    for index, key in product(range(6), ("ArrowRight", "ArrowLeft", "Home", "End", "Enter", "a", "ArrowDown")):
        items.append((f"index-{index}-key-{key}", (index, key)))
    return observable_rows(computed_rows(items, tab_key_model), tab_key_model, TAB_KEY_FAULTS)


matrix("frontend/src/components/room/RoomInspector.tsx", "inspector-tab-keyboard-navigation", (
    "function onTabKeyDown(event: ReactKeyboardEvent<HTMLButtonElement>, index: number) {",
    "const delta = event.key === \"ArrowRight\" ? 1 : event.key === \"ArrowLeft\" ? -1 : 0;",
    "if (!delta && event.key !== \"Home\" && event.key !== \"End\") return;",
    "onSelect(tabs[event.key === \"Home\" ? 0 : tabs.length - 1].id);",
    "const next = tabs[(index + delta + tabs.length) % tabs.length].id;",
    "onTab(next);",
), tab_key_rows(), tab_key_model, TAB_KEY_FAULTS, gap=900)


# --- Frontend: RoomInspector level / security / shell ---------------------------------

def inspector_shell_model(state, fault):
    # state: (level, tab, encryption_present, width_band)
    level, tab, encryption_present, width_band = state
    if level == "status" and fault != "render status level":
        return ("null",)
    security = bool(encryption_present and (
        level == "peek" or tab in ("members", "invite", "activity") or fault == "security on every tab"))
    content = "peek" if level == "peek" else "sections"
    if width_band == "desktop":
        shell = "aside"
    elif width_band == "phone":
        shell = "sheet"
    else:
        shell = "drawer"
    if fault == "always desktop shell":
        shell = "aside"
    title = "现在" if level == "peek" else "房间信息"
    return (shell, security, content, title)


SHELL_FAULTS = ("render status level", "security on every tab", "always desktop shell")


def shell_rows():
    items = []
    for level, tab, encryption_present, width_band in product(
        ("status", "peek", "focus"), INSPECTOR_TABS, (True, False), ("desktop", "tablet", "phone")
    ):
        items.append((f"{level}-{tab}-enc-{encryption_present}-{width_band}",
                      (level, tab, encryption_present, width_band)))
    return observable_rows(
        computed_rows(items, inspector_shell_model), inspector_shell_model, SHELL_FAULTS)


matrix("frontend/src/components/room/RoomInspector.tsx", "inspector-level-security-and-shell", (
    "if (level === \"status\") return null;",
    "const security = encryption && (level === \"peek\" || tab === \"members\" || tab === \"invite\" || tab === \"activity\")",
    "const content = level === \"peek\" ? <PeekContent",
    "const title = level === \"peek\" ? \"现在\" : \"房间信息\";",
    "const Panel = width < 768 ? Sheet : Drawer;",
), shell_rows(), inspector_shell_model, SHELL_FAULTS, gap=2600)


# --- Frontend: ActivityTab filter visibility ---------------------------------------------

ACTIVITY_FILTERS = ("all", "approvals", "dialogue", "files")


def activity_model(state, fault):
    # state: (selected, encrypted, attachments_present)
    selected, encrypted, attachments_present = state
    files_available = (not encrypted) or attachments_present
    if fault == "files always available":
        files_available = True

    def visible(filter_id):
        if filter_id == "files":
            return files_available
        # filterVisibleInRoom: all, or not(encrypted && files) -> True for non-files.
        return True

    effective = selected if visible(selected) else "all"
    if fault == "keep requested filter even when hidden":
        effective = selected
    if effective == "files":
        panel = "encrypted-files" if encrypted else "hub-files"
    elif effective == "approvals":
        panel = "owner-approvals"
    elif effective == "dialogue":
        panel = "dialogue"
    else:
        panel = "none"
    shown = tuple(f for f in ACTIVITY_FILTERS if visible(f))
    return (effective, panel, effective != "all", shown)


ACTIVITY_FAULTS = ("files always available", "keep requested filter even when hidden")


def activity_rows():
    items = []
    for state in product(ACTIVITY_FILTERS, (True, False), (True, False)):
        items.append((f"{state[0]}-enc-{state[1]}-att-{state[2]}", state))
    return observable_rows(computed_rows(items, activity_model), activity_model, ACTIVITY_FAULTS)


matrix("frontend/src/components/room/tabs/ActivityTab.tsx", "activity-filter-visibility-and-panel", (
    "const filesAvailable = !encrypted || attachmentMessages !== undefined;",
    "const isVisible = (id: (typeof filters)[number][\"id\"]) =>",
    "id === \"files\" ? filesAvailable : filterVisibleInRoom(id, encrypted);",
    "const filter = isVisible(selected) ? selected : \"all\";",
    "<ActivityPanel roomId={roomId} integrityOnly={filter !== \"all\"} />",
    "{filter === \"files\" && (encrypted",
), activity_rows(), activity_model, ACTIVITY_FAULTS, gap=1000)


# --- Frontend: streamItems activity summary / health --------------------------------

STREAM = "frontend/src/lib/domain/streamItems.ts"
LOCKED_SUMMARY = "解锁后查看助手成果摘要"


def activity_summary_model(state, fault):
    # state: (locked, activity_state) activity_state: none / text / empty-string
    locked, activity_state = state
    if locked and fault != "show activity when locked":
        return LOCKED_SUMMARY
    if activity_state == "text":
        return "最新回复摘要"
    if activity_state == "empty-string" and fault != "empty summary uses default":
        return ""
    return "还没有看到它的最近回复"


ACTIVITY_SUMMARY_FAULTS = ("show activity when locked", "empty summary uses default")


def activity_summary_rows():
    items = []
    for locked, activity_state in product((True, False), ("none", "text", "empty-string")):
        items.append((f"locked-{locked}-{activity_state}", (locked, activity_state)))
    return observable_rows(
        computed_rows(items, activity_summary_model), activity_summary_model, ACTIVITY_SUMMARY_FAULTS)


matrix(STREAM, "assistant-activity-summary-locked-default", (
    "export const lockedAssistantActivitySummary = \"解锁后查看助手成果摘要\";",
    "export function assistantActivitySummaryText(row: Pick<AssistantStatusRow, \"activity\">, locked: boolean): string {",
    "if (locked) return lockedAssistantActivitySummary;",
    "return row.activity?.summary ?? \"还没有看到它的最近回复\";",
), activity_summary_rows(), activity_summary_model, ACTIVITY_SUMMARY_FAULTS, gap=600)


def online_duration_model(state, fault):
    # state: delta_ms category label encoded as (kind, minutes_bucket_source_ms)
    kind, delta_ms = state
    if kind in ("missing", "invalid"):
        return ""
    if delta_ms < 0:
        return "已在线 0 分钟" if fault == "show future online duration" else ""
    minutes = int(delta_ms // 60_000)
    if fault == "round minutes instead of floor":
        minutes = int(round(delta_ms / 60_000))
    if minutes < 1:
        return "已在线不到 1 分钟"
    if minutes < 60:
        return f"已在线 {minutes} 分钟"
    hours = minutes // 60
    if fault == "day threshold at twelve hours":
        if hours < 12:
            return f"已在线 {hours} 小时"
        return f"已在线 {hours // 24} 天"
    if hours < 24:
        return f"已在线 {hours} 小时"
    return f"已在线 {hours // 24} 天"


ONLINE_FAULTS = ("show future online duration", "round minutes instead of floor", "day threshold at twelve hours")


def online_rows():
    deltas = [
        ("missing", None), ("invalid", None),
        ("future", -1000), ("now", 0), ("23s", 23_000), ("59s", 59_000),
        ("60s", 60_000), ("119s", 119_000), ("90s-round", 90_000),
        ("59m", 59 * 60_000), ("60m", 60 * 60_000), ("23h59m", (23 * 60 + 59) * 60_000),
        ("24h", 24 * 3600_000), ("47h", 47 * 3600_000), ("48h", 48 * 3600_000), ("30d", 30 * 86400_000),
    ]
    fixed = []
    for label, delta in deltas:
        kind = label if label in ("missing", "invalid") else "delta"
        fixed.append((f"online-{label}", (kind, delta)))
    return observable_rows(computed_rows(fixed, online_duration_model), online_duration_model, ONLINE_FAULTS)


matrix(STREAM, "online-duration-label-buckets", (
    "export function onlineDurationLabel(onlineSinceAt: string | null | undefined, nowMs: number): string {",
    "const since = parseHealthTime(onlineSinceAt);",
    "if (since === null || since > nowMs) return \"\";",
    "const minutes = Math.floor((nowMs - since) / 60_000);",
    "if (minutes < 1) return \"已在线不到 1 分钟\";",
    "if (hours < 24) return `已在线 ${hours} 小时`;",
), online_rows(), online_duration_model, ONLINE_FAULTS, gap=900)


def health_label_model(state, fault):
    # state: (online_delta_kind, last_delta_ms_or_kind)
    online_delta, last = state
    parts = []
    online = online_duration_model(online_delta, fault if fault == "show future online duration" else None)
    if online:
        parts.append(online)
    last_kind, last_ms = last
    if last_kind == "valid" and last_ms is not None and last_ms >= 0:
        fresh = last_ms < 180_000
        if fault == "stale boundary inclusive":
            fresh = last_ms <= 180_000
        parts.append("刚刚汇报过" if fresh else "超过 3 分钟未响应")
    elif last_kind == "valid" and fault == "include future last activity":
        parts.append("刚刚汇报过")
    sep = ", " if fault == "comma joins health parts" else " · "
    return sep.join(parts)


HEALTH_FAULTS = (
    "stale boundary inclusive", "include future last activity",
    "comma joins health parts", "show future online duration",
)


def health_rows():
    online_options = [
        ("missing", None), ("delta", 30_000), ("delta", 5 * 60_000), ("delta", 3 * 3600_000),
    ]
    last_options = [
        ("invalid", None), ("valid", -1000), ("valid", 0), ("valid", 179_999),
        ("valid", 180_000), ("valid", 180_001), ("valid", 600_000),
    ]
    items = []
    for oi, online_delta in enumerate(online_options):
        for li, last in enumerate(last_options):
            items.append((f"online-{oi}-last-{li}", (online_delta, last)))
    return observable_rows(computed_rows(items, health_label_model), health_label_model, HEALTH_FAULTS)


matrix(STREAM, "assistant-health-label-parts", (
    "export function assistantHealthLabel(input: {",
    "const online = onlineDurationLabel(input.onlineSinceAt, now);",
    "if (online) parts.push(online);",
    "const last = parseHealthTime(input.lastActivityAt);",
    "if (last !== null && last <= now) {",
    "parts.push(now - last < ASSISTANT_HEALTH_STALE_MS ? \"刚刚汇报过\" : \"超过 3 分钟未响应\");",
    "return parts.join(\" · \");",
), health_rows(), health_label_model, HEALTH_FAULTS, gap=1200)


# --- Frontend: activeAssistantStatusRows ---------------------------------------------

STATUS_PRIORITY = {"needs_review": 0, "blocked": 1, "working": 2}


def active_rows_model(state, fault):
    # state: tuple of entries (seat_id, work_state, ts, seat_present, group_status, label)
    # seats are keyed by seat_id; entries without a seat get the default label.
    kept = []
    for seat_id, work_state, ts, seat_present, group_status, label in state:
        if work_state == "idle" and fault != "include idle seats":
            continue
        if seat_present and group_status == "removed" and fault != "include removed seats":
            continue
        if not seat_present and fault == "drop seats without source row":
            continue
        effective_label = label if seat_present else "云端助手"
        if fault == "missing seat keeps blank label" and not seat_present:
            effective_label = label or ""
        kept.append((seat_id, work_state, ts, effective_label))
    if fault == "sort by timestamp only":
        kept.sort(key=lambda e: (-e[2], e[0]))
    elif fault == "sort by seat id only":
        kept.sort(key=lambda e: e[0])
    else:
        kept.sort(key=lambda e: (STATUS_PRIORITY.get(e[1], 9), -e[2], e[3], e[0]))
    return tuple((e[0], e[1], e[3]) for e in kept)


ACTIVE_ROWS_FAULTS = (
    "include idle seats", "include removed seats", "drop seats without source row",
    "missing seat keeps blank label", "sort by timestamp only", "sort by seat id only",
)

_ROW_POOL = (
    ("s1", "working", 100, True, "active", "Alpha"),
    ("s2", "blocked", 50, True, "active", "Beta"),
    ("s3", "needs_review", 10, True, "active", "Gamma"),
    ("s4", "idle", 999, True, "active", "IdleOne"),
    ("s5", "working", 200, True, "removed", "Gone"),
    ("s6", "working", 300, False, "active", ""),
    ("s7", "blocked", 400, True, "active", "Beta"),
)


def active_rows_cases():
    items = [(f"single-{i}", (entry,)) for i, entry in enumerate(_ROW_POOL)]
    items += [(f"pair-{i}-{j}", (_ROW_POOL[i], _ROW_POOL[j]))
              for i in range(len(_ROW_POOL)) for j in range(len(_ROW_POOL)) if i != j]
    items.append(("empty", ()))
    items.append(("all-pool", _ROW_POOL))
    return observable_rows(
        computed_rows(items, active_rows_model), active_rows_model, ACTIVE_ROWS_FAULTS)


matrix(STREAM, "active-assistant-status-rows-filter-sort", (
    "export function activeAssistantStatusRows(",
    ".filter((state): state is { seatId: string; workState: ActiveSeatWorkState; updatedAt: string | null } => state.workState !== \"idle\")",
    ".filter((state) => seatsById.get(state.seatId)?.group_status !== \"removed\")",
    "label: seat?.agent_display_name?.trim() || \"云端助手\",",
    ".sort((left, right) =>",
    "assistantStatusPriority[left.workState] - assistantStatusPriority[right.workState]",
), active_rows_cases(), active_rows_model, ACTIVE_ROWS_FAULTS, gap=1700)


# --- Frontend: acceptanceSummaryFromContent ---------------------------------------------

_MD_PREFIX = re.compile(r"^(?:#+\s*|>\s*|[-*+]\s+|\d+[.)]\s*)")


def acceptance_model(state, fault):
    # state: (content, max_length)
    content, max_length = state
    lines = content.split("\n")
    if fault == "summarize all lines":
        first = content
    else:
        first = ""
        for line in lines:
            if line.strip():
                first = line
                break
    plain = first.strip()
    if fault != "keep markdown prefix":
        plain = _MD_PREFIX.sub("", plain, count=1)
    plain = re.sub(r"\s+", " ", plain).strip()
    if not plain:
        return ""
    match = re.search(r"[。！？!?]", plain)
    sentence = plain[:match.end()] if match else plain
    if fault == "truncate one character early":
        limit = max_length - 1
    else:
        limit = max_length
    chars = list(sentence)
    if len(chars) > limit:
        if fault == "truncate without ellipsis":
            return "".join(chars[:limit])
        return "".join(chars[:limit]) + "…"
    return sentence


ACCEPTANCE_FAULTS = (
    "summarize all lines", "keep markdown prefix", "truncate without ellipsis",
    "truncate one character early",
)


def acceptance_rows():
    contents = (
        "", "   \n\t\n", "Hello world.", "# Heading here", "## Sub heading",
        "> quoted line", "- bullet point", "* star point", "+ plus point",
        "1. numbered item", "12) paren item", "First line.\nSecond line here.",
        "\n\n  Real content  ", "no punctuation at all",
        "这是一个句子。第二句不取。", "Wow! Next sentence.", "x" * 70,
        "短句", "a" * 61, "🎉" * 65, "word   gap\ttext",
    )
    items = []
    for i, content in enumerate(contents):
        items.append((f"content-{i}", (content, 60)))
    items.append(("short-max-5", ("abcdefghij", 5)))
    items.append(("short-max-10-exact", ("abcdefghij", 10)))
    items.append(("sentence-before-max", ("Hello world. More text here.", 5)))
    return observable_rows(
        computed_rows(items, acceptance_model), acceptance_model, ACCEPTANCE_FAULTS)


matrix(STREAM, "acceptance-summary-first-sentence", (
    "const firstLine = content",
    ".find(Boolean) ?? \"\";",
    ".replace(/^(?:#+\\s*|>\\s*|[-*+]\\s+|\\d+[.)]\\s*)/u, \"\")",
    "const sentenceEnd = plain.search(/[。！？!?]/u);",
    "const characters = [...sentence];",
    "return characters.length > maxLength",
), acceptance_rows(), acceptance_model, ACCEPTANCE_FAULTS, gap=1000)


# --- Frontend: latestAssistantActivities -------------------------------------------------

def _clean_identity(value):
    return (value or "").strip().lower()


def latest_activities_model(state, fault):
    # state: tuple of (msg_id, sender_type, actor, msg_type, content, sender_id, sender_name, ts)
    latest = {}
    for msg_id, sender_type, actor, msg_type, content, sender_id_raw, sender_name_raw, ts in state:
        if sender_type != "agent" and fault != "accept human senders":
            continue
        if actor not in ("cloud", "local") and fault != "accept other actors":
            continue
        if msg_type == "system" and fault != "accept system messages":
            continue
        summary = acceptance_model((content, 60), None)
        if not summary and fault != "accept empty summaries":
            continue
        sender_id = sender_id_raw.strip()
        sender_name = (sender_name_raw or "").strip() or sender_id[:8] or "助手"
        key = _clean_identity(sender_id or sender_name)
        if not key and fault != "accept keyless activities":
            continue
        previous = latest.get(key)
        replaces = previous is None or ts >= previous[1]
        if fault == "first activity wins ties":
            replaces = previous is None or ts > previous[1]
        if replaces:
            latest[key] = (msg_id, ts)
    return tuple(sorted((key, msg_id) for key, (msg_id, _ts) in latest.items()))


LATEST_FAULTS = (
    "accept human senders", "accept other actors", "accept system messages",
    "accept empty summaries", "first activity wins ties", "accept keyless activities",
)

_MSG_POOL = (
    ("m1", "agent", "cloud", "text", "Alpha summary", "user-a", "Alpha", 100),
    ("m2", "agent", "cloud", "text", "Alpha newer", "USER-A", "Alpha", 200),
    ("m3", "agent", "local", "text", "Beta summary", "user-b", "Beta", 150),
    ("m4", "human", "cloud", "text", "Human text", "user-a", "Alpha", 300),
    ("m5", "agent", "system-actor", "text", "Other actor", "user-c", "Gamma", 100),
    ("m6", "agent", "cloud", "system", "Sys text", "user-d", "Delta", 100),
    ("m7", "agent", "cloud", "text", "", "user-e", "Echo", 100),
    ("m8", "agent", "cloud", "text", "Tie later", "user-a", "Alpha", 200),
)


def latest_rows():
    items = [(f"single-{i}", (entry,)) for i, entry in enumerate(_MSG_POOL)]
    items += [(f"pair-{i}-{j}", (_MSG_POOL[i], _MSG_POOL[j]))
              for i in range(len(_MSG_POOL)) for j in range(len(_MSG_POOL)) if i != j]
    items.append(("empty", ()))
    return observable_rows(
        computed_rows(items, latest_activities_model), latest_activities_model, LATEST_FAULTS)


matrix(STREAM, "latest-assistant-activities-per-sender", (
    "export function latestAssistantActivities(messages: readonly AssistantActivityMessage[]): AssistantActivity[] {",
    "if (message.sender_type !== \"agent\" || (message.actor !== \"cloud\" && message.actor !== \"local\")) continue;",
    "if (message.msg_type === \"system\") continue;",
    "const senderId = message.sender_id.trim();",
    "const key = cleanIdentity(senderId || senderName);",
    "if (!previous || timestamp >= previous.timestamp) latestBySender.set(key, activity);",
), latest_rows(), latest_activities_model, LATEST_FAULTS, gap=1900)


# --- Frontend: assistantRowsWithActivity ----------------------------------------------------

def rows_activity_model(state, fault):
    # state: (rows, activities)
    # rows: tuple of (row_id, label, identity_keys_tuple)
    # activities: tuple of (act_id, sender_id, inbox_id, sender_name)
    rows, activities = state
    label_counts = {}
    for _row_id, label, _keys in rows:
        key = _clean_identity(label)
        if key:
            label_counts[key] = label_counts.get(key, 0) + 1

    def matches_key(activity, key):
        normalized = _clean_identity(key)
        if not normalized:
            return False
        _aid, sender_id, inbox_id, _name = activity
        return _clean_identity(sender_id) == normalized or _clean_identity(inbox_id) == normalized

    outcome = []
    for row_id, label, keys in rows:
        found = None
        via = "none"
        for activity in activities:
            if any(matches_key(activity, k) for k in keys):
                found = activity[0]; via = "identity"; break
        label_key = _clean_identity(label)
        if found is None and label_key:
            unique = label_counts.get(label_key, 0) == 1
            if unique or fault == "label fallback for duplicate labels":
                for activity in activities:
                    if _clean_identity(activity[3]) == label_key:
                        found = activity[0]; via = "label"; break
        outcome.append((row_id, found, via))
    return tuple(outcome)


ROWS_ACTIVITY_FAULTS = ("label fallback for duplicate labels",)


def rows_activity_rows():
    activities_id = (("act-seat", "seat-1", "", "Someone"),)
    activities_inbox = (("act-inbox", "other", "inbox-9", "Someone"),)
    activities_name = (("act-name", "zzz", "", "Alpha"),)
    items = [
        ("identity-by-seat", ((("r1", "Alpha", ("seat-1",)),), activities_id)),
        ("identity-by-inbox", ((("r1", "Alpha", ("inbox-9",)),), activities_inbox)),
        ("identity-case-trim", ((("r1", "Alpha", (" SEAT-1 ",)),), activities_id)),
        ("label-unique", ((("r1", "Alpha", ()),), activities_name)),
        ("label-duplicate", ((("r1", "Alpha", ()), ("r2", "Alpha", ())), activities_name)),
        ("no-match", ((("r1", "Alpha", ("seat-x",)),), activities_name)),
        ("empty-keys-and-label", ((("r1", "", ()),), activities_name)),
        ("identity-beats-label", ((("r1", "Alpha", ("seat-1",)),), activities_name + activities_id)),
    ]
    return observable_rows(
        computed_rows(items, rows_activity_model), rows_activity_model, ROWS_ACTIVITY_FAULTS)


matrix(STREAM, "assistant-rows-activity-identity-or-unique-label", (
    "export function assistantRowsWithActivity(",
    "let activity = activities.find((candidate) => keys.some((key) => activityMatchesKey(candidate, key)));",
    "if (!activity && labelKey && (labelCounts.get(labelKey) ?? 0) === 1) {",
    "activity = activities.find((candidate) => cleanIdentity(candidate.senderName) === labelKey);",
), rows_activity_rows(), rows_activity_model, ROWS_ACTIVITY_FAULTS, gap=1300)


# --- Frontend: redemption key / decision syncing ----------------------------------------------

def redemption_key_model(state, fault):
    # state: (has_redemption_field, redemption_value, request_id)
    has_field, redemption_value, request_id = state
    candidate = redemption_value if has_field else None
    if fault == "ignore redemption id":
        candidate = None
    if isinstance(candidate, str) and (candidate.strip() if fault != "keep untrimmed redemption id" else candidate):
        return candidate.strip() if fault != "keep untrimmed redemption id" else candidate
    if fault == "keep whitespace redemption id" and isinstance(candidate, str) and candidate.strip() == "" and candidate:
        return candidate
    return request_id


KEY_FAULTS = ("ignore redemption id", "keep untrimmed redemption id", "keep whitespace redemption id")


def redemption_key_rows():
    items = []
    for has_field, value, request_id in product(
        (True, False), ("red-1", " red-1 ", "", "   ", None, 42), ("req-1",),
    ):
        items.append((f"has-{has_field}-val-{value!r}", (has_field, value, request_id)))
    return observable_rows(
        computed_rows(items, redemption_key_model), redemption_key_model, KEY_FAULTS)


matrix(STREAM, "redemption-request-key-preference", (
    "function cleanRedemptionValue(value: unknown): string | null {",
    "return typeof value === \"string\" && value.trim() ? value.trim() : null;",
    "const candidate = \"redemption_id\" in request ? request.redemption_id : null;",
    "return cleanRedemptionValue(candidate) ?? request.id;",
), redemption_key_rows(), redemption_key_model, KEY_FAULTS, gap=700)


def decision_sync_model(state, fault):
    # state: (request, syncing_name) request: (has_redemption_field, redemption, req_id, display_name)
    request, syncing_name = state
    key = redemption_key_model(request[:3], "keep untrimmed redemption id" if fault == "untrimmed syncing comparison" else None)
    syncing = (syncing_name or "").strip()
    if not syncing:
        return False
    if syncing == key or syncing == request[2]:
        return True
    if fault == "ignore display name syncing":
        return False
    return syncing == request[3]


SYNC_FAULTS = ("ignore display name syncing", "untrimmed syncing comparison")


def decision_sync_rows():
    request = (True, "red-1", "req-1", "Alice")
    items = [
        ("match-redemption", (request, "red-1")),
        ("match-id", (request, "req-1")),
        ("match-display", (request, "Alice")),
        ("padded-redemption", (request, "  red-1  ")),
        ("no-match", (request, "Bob")),
        ("empty-syncing", (request, "")),
        ("none-syncing", (request, None)),
        ("case-differs", (request, "RED-1")),
    ]
    request_no_red = (False, None, "req-9", "Alice")
    items.append(("no-redemption-match-id", (request_no_red, "req-9")))
    items.append(("no-redemption-match-display", (request_no_red, "Alice")))
    ws_request = (True, "   ", "req-2", "Carol")
    items.append(("ws-redemption-match-display", (ws_request, "Carol")))
    items.append(("ws-redemption-match-id", (ws_request, "req-2")))
    return observable_rows(
        computed_rows(items, decision_sync_model), decision_sync_model, SYNC_FAULTS)


matrix(STREAM, "decision-syncing-name-matching", (
    "export function decisionSyncingMatches(request: PendingRequest, syncingName: string | undefined): boolean {",
    "const syncing = syncingName?.trim();",
    "if (!syncing) return false;",
    "return syncing === redemptionRequestKey(request)",
), decision_sync_rows(), decision_sync_model, SYNC_FAULTS, gap=800)


# --- Frontend: mergeMessagesByCreatedAt --------------------------------------------------------

def merge_messages_model(state, fault):
    # state: (existing_ids_times, additions_ids_times) each entry (id, ts)
    existing, additions = state
    merged = list(existing)
    ordered = sorted(additions, key=lambda e: (e[1], e[0]))
    if fault == "keep addition input order":
        ordered = list(additions)
    for entry in ordered:
        idx = next((i for i, cur in enumerate(merged) if cur[1] > entry[1]), len(merged))
        if fault == "insert before equal timestamps" and entry[1] in [c[1] for c in merged]:
            idx = next((i for i, cur in enumerate(merged) if cur[1] >= entry[1]), len(merged))
        merged.insert(idx, entry)
    if fault == "drop duplicate message ids":
        seen = set(); deduped = []
        for entry in merged:
            if entry[0] in seen:
                continue
            seen.add(entry[0]); deduped.append(entry)
        merged = deduped
    return tuple(entry[0] for entry in merged)


MERGE_FAULTS = ("keep addition input order", "insert before equal timestamps", "drop duplicate message ids")


def merge_rows():
    items = [
        ("empty-existing", ((), (("a", 10), ("b", 20)))),
        ("empty-additions", ((("a", 10), ("b", 20)), ())),
        ("both-empty", ((), ())),
        ("append-later", ((("a", 10),), (("b", 20),))),
        ("prepend-earlier", ((("b", 20),), (("a", 10),))),
        ("middle", ((("a", 10), ("c", 30)), (("b", 20),))),
        ("equal-times", ((("a", 10), ("b", 10)), (("c", 10), ("d", 10)))),
        ("additions-unsorted", ((("x", 15),), (("c", 30), ("a", 5), ("b", 20)))),
        ("duplicate-id-addition", ((("a", 10),), (("a", 20),))),
        ("same-time-id-order", ((("m", 5),), (("z", 5), ("a", 5)))),
        ("interleaved", ((("a", 1), ("d", 4)), (("c", 3), ("b", 2)))),
    ]
    return observable_rows(
        computed_rows(items, merge_messages_model), merge_messages_model, MERGE_FAULTS)


matrix(STREAM, "merge-messages-by-created-at", (
    "export function mergeMessagesByCreatedAt(",
    "const orderedAdditions = [...additions].sort((left, right) =>",
    "Date.parse(left.created_at) - Date.parse(right.created_at) || left.id.localeCompare(right.id));",
    "const index = merged.findIndex((message) => Date.parse(message.created_at) > additionTime);",
    "else merged.splice(index, 0, addition);",
), merge_rows(), merge_messages_model, MERGE_FAULTS, gap=1000)


# --- Frontend: streamItemsWithDecisions syncing ----------------------------------------------------

def stream_decisions_model(state, fault):
    # state: (requests, syncing_request_present, syncing_name_value, approved_key_or_none)
    # requests: tuple of (key, req_id, display_name); syncing_request: key or None sentinel in requests?
    # Simplify to a single-request view plus duplicate/unique display-name context.
    requests, syncing_request, syncing_name, approved_key = state
    # decisionRequests = requests + syncing_request if its key is new
    decision = list(requests)
    if syncing_request and all(req[0] != syncing_request for req in decision):
        if fault != "never append syncing request":
            decision.append((syncing_request, syncing_request, "Syncing Req"))
    syncing_key = approved_key if approved_key else (syncing_request or "")
    if fault == "ignore approved decision key":
        syncing_key = syncing_request or ""
    name_counts = {}
    for _key, _rid, display in decision:
        name_counts[display] = name_counts.get(display, 0) + 1
    outcome = []
    for key, req_id, display in decision:
        exact = bool(syncing_key) and key == syncing_key
        legacy = bool(syncing_name) and syncing_name == display and name_counts.get(display, 0) == 1
        if fault == "legacy name syncs even when duplicated":
            legacy = bool(syncing_name) and syncing_name == display
        syncing_match = syncing_name in (key, req_id, display) if syncing_name else False
        syncing = exact or (
            not syncing_request and syncing_match
            and (syncing_name != display or legacy)
        )
        if fault == "syncing requires a syncing request":
            syncing = exact
        outcome.append((key, bool(syncing and syncing_name)))
    return tuple(outcome)


DECISION_STREAM_FAULTS = (
    "ignore approved decision key", "legacy name syncs even when duplicated",
    "never append syncing request", "syncing requires a syncing request",
)


def stream_decisions_rows():
    single = (("red-1", "req-1", "Alice"),)
    duplicate_names = (("red-1", "req-1", "Alice"), ("red-2", "req-2", "Alice"))
    items = [
        ("approved-key-syncs", (single, "red-9", "red-1", "red-1")),
        ("syncing-request-exact", (single, "red-2", None, None)),
        ("syncing-request-appended", (single, "red-2", "red-2", None)),
        ("no-syncing-name-only", (single, None, "Alice", None)),
        ("dup-name-legacy-blocked", (duplicate_names, None, "Alice", None)),
        ("unique-name-legacy", (single, None, "Alice", None)),
        ("approved-overrides-name", (duplicate_names, None, "Alice", "red-2")),
        ("key-match-by-id-name", (single, None, "req-1", None)),
        ("nothing-syncing", (single, None, None, None)),
        ("syncing-req-present-name-differs", (single, "red-1", "Alice", None)),
    ]
    return observable_rows(
        computed_rows(items, stream_decisions_model), stream_decisions_model, DECISION_STREAM_FAULTS)


matrix(STREAM, "stream-decisions-syncing-resolution", (
    "if (syncingRequest && !decisionRequests.some((request) => redemptionRequestKey(request) === redemptionRequestKey(syncingRequest))) {",
    "decisionRequests.push(syncingRequest);",
    "const syncingKey = approvedDecisionKey ?? (syncingRequest ? redemptionRequestKey(syncingRequest) : \"\");",
    "const exactSync = Boolean(syncingKey) && redemptionRequestKey(request) === syncingKey;",
    "const legacyUnambiguousName = Boolean(syncingName)",
    "const syncing = exactSync || (!syncingRequest && decisionSyncingMatches(request, syncingName)",
), stream_decisions_rows(), stream_decisions_model, DECISION_STREAM_FAULTS, gap=2000)


# --- Frontend: inspector status text + checklist ---------------------------------------------------

def inspector_status_model(state, fault):
    # state: (pending_count, states_tuple)
    pending_count, states = state
    counts = {"working": 0, "blocked": 0, "needs_review": 0}
    for work_state in states:
        counts[work_state] = counts.get(work_state, 0) + 1
    if pending_count > 0 and fault != "assistants outrank pending":
        return f"{pending_count} 件等你处理"
    if counts["needs_review"] > 0 and fault != "blocked outranks review":
        return f"{counts['needs_review']} 件待验收"
    if counts["blocked"] > 0:
        return f"{counts['blocked']} 位卡住了"
    if counts["working"] > 0:
        return f"{counts['working']} 位正在干活"
    if fault == "assistants outrank pending" and pending_count > 0:
        return f"{pending_count} 件等你处理"
    return None


INSPECTOR_STATUS_FAULTS = ("assistants outrank pending", "blocked outranks review")


def inspector_status_rows():
    sequences = [
        (), ("working",), ("blocked",), ("needs_review",),
        ("working", "working"), ("blocked", "needs_review"),
        ("working", "blocked", "needs_review"), ("needs_review", "needs_review"),
        ("working", "blocked"),
    ]
    items = []
    for pending in (0, 1, 4):
        for si, seq in enumerate(sequences):
            items.append((f"pending-{pending}-seq-{si}", (pending, seq)))
    return observable_rows(
        computed_rows(items, inspector_status_model), inspector_status_model, INSPECTOR_STATUS_FAULTS)


matrix(STREAM, "inspector-status-text-precedence", (
    "export function inspectorStatusText({ pendingCount, assistantRows }: InspectorNowInput): string | null {",
    "if (pendingCount > 0) return `${pendingCount} 件等你处理`;",
    "if (counts.needs_review > 0) return `${counts.needs_review} 件待验收`;",
    "if (counts.blocked > 0) return `${counts.blocked} 位卡住了`;",
    "if (counts.working > 0) return `${counts.working} 位正在干活`;",
), inspector_status_rows(), inspector_status_model, INSPECTOR_STATUS_FAULTS, gap=900)


def checklist_model(state, fault):
    # state: tuple of item statuses
    doing = sum(1 for s in state if s == "doing")
    review = sum(1 for s in state if s == "needs_review")
    if fault == "unknown statuses are not done":
        done = sum(1 for s in state if s == "done")
    else:
        done = len(state) - doing - review
    total = len(state)
    if total == 0:
        text = "清单是空的"
    else:
        parts = []
        if doing > 0:
            parts.append(f"{doing} 进行中")
        if review > 0:
            parts.append(f"{review} 等你验收")
        if done > 0:
            parts.append(f"{done} 已通过")
        text = " · ".join(parts)
    return (total, doing, review, done, text)


CHECKLIST_FAULTS = ("unknown statuses are not done",)


def checklist_rows():
    items = [
        ("empty", ()),
        ("one-doing", ("doing",)),
        ("one-review", ("needs_review",)),
        ("one-done", ("done",)),
        ("one-unknown", ("archived",)),
        ("mixed-all", ("doing", "needs_review", "done")),
        ("unknowns", ("archived", "skipped")),
        ("two-doing", ("doing", "doing")),
        ("review-and-unknown", ("needs_review", "weird")),
    ]
    # all length-2 sequences over canonical statuses
    for a in ("doing", "needs_review", "done"):
        for b in ("doing", "needs_review", "done"):
            items.append((f"pair-{a}-{b}", (a, b)))
    return observable_rows(
        computed_rows(items, checklist_model), checklist_model, CHECKLIST_FAULTS)


matrix(STREAM, "checklist-summary-buckets-and-text", (
    "export function checklistSummaryFrom(items: readonly Pick<RoomChecklistItem, \"status\">[]): ChecklistSummary {",
    "if (item.status === \"doing\") summary.doing += 1;",
    "else if (item.status === \"needs_review\") summary.needsReview += 1;",
    "else summary.done += 1;",
    "if (summary.total === 0) return \"清单是空的\";",
), checklist_rows(), checklist_model, CHECKLIST_FAULTS, gap=1100)


def run_checks(*, mutate=False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
