"""Bounded contracts for Wave 176B backend and Wave 179C frontend surfaces."""

from collections import defaultdict
from dataclasses import dataclass
from itertools import combinations, product
import math
import re
import unicodedata

from model67util import SourceCase, TransitionCase
from modelcheck import bfs_check

MODEL = "wave187a-backend176b-frontend179c-a2a-files-settings-routines"
A2A = "backend/app/a2a/http_protocol.py"
SEARCH = "backend/app/api/search.py"
FILES = "backend/app/files/routes.py"
SETTINGS = "frontend/src/pages/SettingsPage.tsx"
ROUTINES = "frontend/src/components/panels/RoutinesPanel.tsx"
TEMPLATE = "frontend/src/components/rooms/TemplatePicker.tsx"
FILES_PANEL = "frontend/src/components/panels/FilesPanel.tsx"
ENCRYPTED_FILES = "frontend/src/components/panels/EncryptedFilesPanel.tsx"
ATTACHMENT = "frontend/src/components/room/EncryptedAttachmentMessage.tsx"

CHECKS = []
SOURCE_ANCHORS = defaultdict(list)


@dataclass(frozen=True)
class GuardCase:
    source: SourceCase
    decisions: tuple[tuple[str, str], ...]
    failed: tuple[str, ...]
    expected: str
    success: str

    def run(self, model, *, mutate=False):
        def successors(state):
            index, outcome = state
            if outcome is not None:
                return
            if index == len(self.decisions):
                outcome = self.success
                if mutate and self.source.mutation_outcome == "omit final effect":
                    outcome = "no successful effect"
                yield "finish operation", (index, outcome)
                return
            guard, rejection = self.decisions[index]
            bypass = mutate and guard == self.source.mutation_outcome
            if guard in self.failed and not bypass:
                yield f"{guard}: reject", (index, rejection)
            else:
                yield f"{guard}: continue", (index + 1, None)

        result = bfs_check(
            model=f"{model}/{self.source.name}-mutant" if mutate else model,
            invariant=self.source.invariant,
            initial=((0, None),),
            successors=successors,
            holds=lambda state: state[1] is None or state[1] == self.expected,
        )
        return result, lambda state: state[1] or "continue", "counterexample" if mutate else "proved"


def register(path, family, fragments, rows, step, *, actions=("evaluate",), gap=600):
    for name, initial, expected, fault in rows:
        source = SourceCase(f"{family}-{name}", f"{family} {name} yields {expected!r}", fault, tuple(fragments), gap)

        def transition(state, action, mutate, fault=fault, step=step):
            return step(state, action, fault if mutate else None)

        SOURCE_ANCHORS[path].append(source)
        CHECKS.append(TransitionCase(path, source, initial, actions, transition, expected))


def guard_cases(path, family, start, guards, end, success, *, gap=500, incompatible=()):
    fragments = (start, *(fragment for _, fragment, _ in guards), end)
    decisions = {key: rejection for key, _, rejection in guards}
    rows = [("all-pass", (), success, "omit final effect")]
    for key, rejection in decisions.items():
        rows.append((key, (key,), rejection, key))
    for first, second in combinations(decisions, 2):
        if decisions[first] != decisions[second] and (first, second) not in incompatible:
            rows.append((f"{first}-before-{second}", (second, first), decisions[first], first))

    ordered_decisions = tuple(decisions.items())
    for name, failed, expected, fault in rows:
        source = SourceCase(f"{family}-{name}", f"{family} {name} yields {expected!r}", fault, tuple(fragments), gap)
        SOURCE_ANCHORS[path].append(source)
        CHECKS.append(GuardCase(source, ordered_decisions, failed, expected, success))


def slug(value):
    return re.sub(r"\s+", "_", value.strip().casefold())


def visibility_core(target, user_id, username, candidates, fault):
    if fault == "accept empty target" and not target:
        return True
    if not target:
        return False
    users = {} if fault == "drop self candidate" else {user_id: (user_id, username)}
    for candidate in candidates:
        users[candidate[0]] = candidate
    matches = [
        candidate for candidate in users.values()
        if target == candidate[0] or (target and slug(target) == slug(candidate[1]))
    ]
    if fault == "accept missing target" and not matches:
        return True
    if fault == "accept ambiguous target" and len(matches) > 1:
        return True
    if fault == "accept foreign target" and len(matches) == 1:
        return True
    return len(matches) == 1 and matches[0][0] == user_id


def target_visibility(state, event, fault):
    return visibility_core(*state, fault)


USER = ("agent-1", "Agent One")
FOREIGN = ("agent-2", "Agent Two")
COLLIDER = ("agent-3", "Agent  One")
UNRELATED = ("agent-4", "Quiet Helper")
visibility_scenarios = []
for target in ("agent-1", "Agent One", " agent one "):
    for candidates, suffix in (((), "alone"), ((UNRELATED,), "unrelated")):
        visibility_scenarios.append((f"self-{target.replace(' ', '-')}-{suffix}", target, candidates, True, "drop self candidate"))
visibility_scenarios.extend([
    ("ambiguous-slug-collision", "Agent One", (COLLIDER,), False, "accept ambiguous target"),
    ("foreign-id", "agent-2", (FOREIGN,), False, "accept foreign target"),
    ("foreign-slug", "Agent Two", (FOREIGN,), False, "accept foreign target"),
    ("foreign-slug-with-unrelated", "Agent Two", (FOREIGN, UNRELATED), False, "accept foreign target"),
    ("empty-target", "", (), False, "accept empty target"),
    ("missing-target", "missing", (), False, "accept missing target"),
    ("missing-target-with-users", "missing", (FOREIGN, UNRELATED), False, "accept missing target"),
    ("mixed-self-and-foreign", "Agent One", (FOREIGN, COLLIDER), False, "accept ambiguous target"),
    ("self-slug-extra-space", "agent   one", (), True, "drop self candidate"),
    ("self-casefolded-slug", "AGENT ONE", (), True, "drop self candidate"),
])
register(A2A, "a2a-agent-target-visibility", (
    "def _agent_identity_match(target_agent: str | None, user: User) -> bool:",
    "return target_agent == user.id or slug(target_agent) == slug(user.username)",
    "users_by_id = {user.id: user}",
    "matches = [",
    "return len(matches) == 1 and matches[0].id == user.id",
), (
    (name, (target, USER[0], USER[1], candidates), expected, fault)
    for name, target, candidates, expected, fault in visibility_scenarios
), target_visibility, gap=1500)


def target_match(state, event, fault):
    existing, username, target_id = state
    exact = bool(existing) and existing in (username, target_id)
    slugged = bool(existing) and slug(existing) == slug(username)
    if fault == "drop exact target matching":
        return False
    if fault == "require exact spelling":
        return exact
    if fault == "accept empty target":
        return not existing or exact or slugged
    if fault == "ignore target mismatch":
        return True
    return bool(existing) and (exact or slugged)


register(A2A, "a2a-idempotency-target-match", (
    "def _target_matches(existing_target: str | None, target_username: str, target_id: str) -> bool:",
    "if not existing_target:",
    "if existing_target in (target_username, target_id):",
    "return slug(existing_target) == slug(target_username)",
), (
    *(
        (f"{kind}-{spacing}", (existing, "Agent One", "agent-1"), expected, fault)
        for kind, existing, expected, fault in (
            ("exact-username", "Agent One", True, "drop exact target matching"),
            ("exact-id", "agent-1", True, "drop exact target matching"),
            ("slug-space", "agent  one", True, "require exact spelling"),
            ("slug-case", "AGENT ONE", True, "require exact spelling"),
            ("different-agent", "Agent Two", False, "ignore target mismatch"),
            ("empty", "", False, "accept empty target"),
            ("missing", None, False, "accept empty target"),
        )
        for spacing in (0, 1)
        if spacing == 0 or expected
    ),
), target_match, gap=800)


guard_cases(A2A, "a2a-check-send-guard-order", "async def check_send(db, params, user, *, for_write=False):", (
    ("caller-not-human-or-writer", "if user.user_type != 'human' or role not in ('owner', 'member'):", "403 caller"),
    ("task-continuation", "if msg.task_id:", "unsupported continuation"),
    ("message-shape", "if not msg.message_id or len(msg.message_id) > 256 or len(msg.context_id) > 36 or msg.role != pb.ROLE_USER or not msg.parts:", "400 invalid message"),
    ("non-text-part", "if any(p.WhichOneof('content') != 'text' for p in msg.parts):", "content type"),
    ("push-config", "if params.configuration.HasField('task_push_notification_config'):", "push unsupported"),
    ("output-mode", "if any(mode not in ('text/plain', 'application/json') for mode in params.configuration.accepted_output_modes):", "content type"),
    ("encrypted-room", "if room.transport == 'xmtp':", "400 encrypted plaintext"),
    ("target-invalid", "if not target or target.user_type != 'agent' or not target.owner_user_id:", "403 target"),
    ("owner-or-target-inactive", "if not owner or owner.user_type != 'human' or not target.is_active or not owner.is_active:", "403 owner"),
    ("viewer-in-target-chain", "if target_role == 'viewer' or owner_role == 'viewer':", "403 viewer"),
), "return room, target", "room and target accepted", gap=650)


def correct_list_page(size, rows, include_artifacts):
    tasks = []
    artifact_visible = []
    next_offset = None
    cursor = 0
    for visible, transport, status in rows:
        start = cursor
        cursor += 1
        if not visible:
            continue
        if len(tasks) == size:
            next_offset = start
            break
        tasks.append(f"task{start}")
        artifact_visible.append(bool(include_artifacts and transport != "xmtp" and status != "failed"))
    return tuple(tasks), next_offset, tuple(artifact_visible)


def list_page(state, event, fault):
    size, rows, include_artifacts = state
    if fault == "emit raw sql window":
        rows = tuple((True, transport, status) for _visible, transport, status in rows)
    tasks, next_offset, artifacts = correct_list_page(size, rows, include_artifacts)
    if fault == "skip visible row" and tasks:
        tasks = tasks[:-1]
        artifacts = artifacts[:-1]
    if fault == "keep protected artifacts":
        artifacts = tuple(True for _ in artifacts)
    return tasks, next_offset, artifacts


list_rows = []
row_shapes = (
    ((True, "hub", "working"), (True, "hub", "completed"), (True, "hub", "working")),
    ((False, "hub", "working"), (True, "hub", "working"), (True, "hub", "completed")),
    ((True, "xmtp", "completed"), (True, "hub", "failed"), (True, "hub", "completed")),
    ((True, "hub", "working"), (False, "xmtp", "completed"), (True, "hub", "completed"), (True, "hub", "completed")),
)
for size, shape_index, include in product((1, 2), range(len(row_shapes)), (False, True)):
    rows = row_shapes[shape_index]
    expected = correct_list_page(size, rows, include)
    if any(not row[0] for row in rows):
        fault = "emit raw sql window"
    elif include and any(row[1] == "xmtp" or row[2] == "failed" for row in rows):
        fault = "keep protected artifacts"
    else:
        fault = "skip visible row"
    list_rows.append((f"size{size}-shape{shape_index}-include{include}", (size, rows, include), expected, fault))
register(A2A, "a2a-list-visible-pagination", (
    "while scanned < LIST_TASKS_SCAN_LIMIT and next_offset is None:",
    "if user.user_type == 'agent':",
    "_, room = await check_task(db, row.id, user)",
    "if len(response.tasks) == size:",
    "next_offset = start",
    "if not params.include_artifacts or room_transport == 'xmtp' or row.status == 'failed':",
    "task.ClearField('artifacts')",
    "response.next_page_token = str(next_offset)",
), list_rows, list_page, gap=3600)


SEARCH_ACCESS = (
    'if len(request.query_params.getlist("q")) != 1:',
    '_query_integer_is_canonical(request, "limit", limit)',
    'if room.transport == "xmtp":',
    'if not _search_query_is_clean(q):',
    'cutoff = chat_service.retention_cutoff()',
    'escaped = q.replace("\\\\", "\\\\\\\\").replace("%", "\\\\%").replace("_", "\\\\_")',
    'Message.created_at >= cutoff',
    'total = int(rows[0][1])',
    'total = await db.scalar(select(func.count()).select_from(Message).where(*filters)) or 0',
)


def clean_search_shape(shape):
    return shape in ("visible", "joiner")


def correct_search(q_count, canonical, transport, qshape, rows, offset):
    if q_count != 1:
        return ("422-query",)
    if not canonical:
        return ("422-pagination",)
    if transport == "xmtp":
        return ("body_not_on_hub", 0)
    if not clean_search_shape(qshape):
        return ("422-query",)
    if rows:
        return ("rows", rows, 7)
    return ("empty", 0 if offset == 0 else 9)


def search_boundary(state, event, fault):
    q_count, canonical, transport, qshape, rows, offset = state
    if fault == "accept repeated query" and q_count != 1:
        q_count = 1
    if fault == "accept noncanonical pagination" and not canonical:
        canonical = True
    if fault == "search encrypted plaintext" and transport == "xmtp":
        transport = "hub"
    if fault == "accept hidden query" and not clean_search_shape(qshape):
        qshape = "visible"
    result = correct_search(q_count, canonical, transport, qshape, rows, offset)
    if fault == "lose search results" and result[0] == "rows":
        return ("rows", 0, 0)
    if fault == "invent search results" and result[0] == "empty":
        return ("rows", 1, 1)
    return result


search_rows = []
for transport, qshape, rows, offset in product(("hub", "xmtp"), ("visible", "blank", "hidden", "joiner"), (0, 2), (0, 5)):
    if qshape != "visible" and (rows, offset) != (2, 0):
        continue
    if transport == "xmtp" and (qshape, rows, offset) not in (("visible", 2, 0), ("blank", 2, 0)):
        continue
    expected = correct_search(1, True, transport, qshape, rows, offset)
    if transport == "xmtp":
        fault = "search encrypted plaintext"
    elif not clean_search_shape(qshape):
        fault = "accept hidden query"
    elif rows:
        fault = "lose search results"
    else:
        fault = "accept hidden query" if qshape == "blank" else "invent search results"
    search_rows.append((f"{transport}-{qshape}-{rows}-{offset}", (1, True, transport, qshape, rows, offset), expected, fault))
search_rows.extend([
    ("repeated-query", (2, True, "hub", "visible", 2, 0), correct_search(2, True, "hub", "visible", 2, 0), "accept repeated query"),
    ("missing-query", (0, True, "hub", "visible", 2, 0), correct_search(0, True, "hub", "visible", 2, 0), "accept repeated query"),
    ("noncanonical-limit", (1, False, "hub", "visible", 2, 0), correct_search(1, False, "hub", "visible", 2, 0), "accept noncanonical pagination"),
])
register(SEARCH, "search-access-validation-order", SEARCH_ACCESS, search_rows, search_boundary, gap=2300)


def escape_search(state, event, fault):
    text = state
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    if fault == "omit percent escape":
        escaped = text.replace("\\", "\\\\").replace("_", "\\_")
    if fault == "omit underscore escape":
        escaped = text.replace("\\", "\\\\").replace("%", "\\%")
    if fault == "omit backslash escape":
        escaped = text.replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


register(SEARCH, "search-like-literal-escape", (
    'escaped = q.replace("\\\\", "\\\\\\\\").replace("%", "\\\\%").replace("_", "\\\\_")',
    'pattern = f"%{escaped}%"',
    'Message.content.ilike(pattern, escape="\\\\")',
), (
    (f"escape-{index}", text, f"%{text.replace(chr(92), chr(92) * 2).replace('%', chr(92) + '%').replace('_', chr(92) + '_')}%",
     "omit percent escape" if "%" in text else "omit underscore escape" if "_" in text else "omit backslash escape")
    for index, text in enumerate((
        "100%", "a_b", r"c\\d", "%_%", "a%b_c", "中文%", "👍_",
    ))
), escape_search, gap=700)


FILENAME_FORBIDDEN = {"Cc", "Cf", "Cs", "Zl", "Zp"}


def correct_filename(raw):
    if not isinstance(raw, str) or not raw or raw != raw.strip():
        return "invalid"
    bad = any(
        ch in "/\\" or unicodedata.category(ch) in FILENAME_FORBIDDEN or (ch.isspace() and ch != " ") or ch == "\ufeff"
        for ch in raw
    )
    if bad or any(unicodedata.category(ch) in {"Mn"} and ord(ch) in range(0xFE00, 0xFE10) for ch in raw):
        return "invalid"
    clean = re.sub(r"[^a-zA-Z0-9._\-\u4e00-\u9fff]", "_", raw)
    if not clean or clean.startswith(".") or len(clean.encode("utf-8")) > 128:
        return "invalid"
    return clean


def filename_boundary(state, event, fault):
    clean = correct_filename(state)
    if fault == "accept invalid filename" and clean == "invalid":
        return "accepted-invalid"
    if fault == "reject safe filename" and clean != "invalid":
        return "invalid"
    return clean


filename_inputs = (
    "report.txt", "设计 文档.md", "a+b final.csv", "under_score.json", "图片📄.txt",
    "", " padded.txt", "padded.txt ", ".hidden", "/", "a/b.txt", "a\\b.txt", "line\nname.txt",
    "tab\tname.txt", "wide\u3000space.txt", "invisible\ufeffname.txt", "name\u200b.txt",
    "." * 2 + "name.txt", "a" * 129, "很" * 43 + ".txt", "snowman☃.txt", "ok.name",
)
register(FILES, "files-upload-filename-boundary", (
    "def _validate_upload_filename(raw_filename: str) -> str:",
    "if not isinstance(raw_filename, str) or not raw_filename or raw_filename != raw_filename.strip():",
    "ch in \"/\\\\\"",
    "unicodedata.category(ch) in _FILENAME_FORBIDDEN_CATEGORIES",
    "or is_invisible_unicode_modifier(ch)",
    "has_visually_blank_chars(raw_filename)",
    'clean_name = _FILENAME_SAFE_OUTPUT_RE.sub("_", raw_filename)',
    "len(clean_name.encode(\"utf-8\")) > MAX_FILENAME_BYTES",
), (
    (f"name-{index}", text, correct_filename(text), "reject safe filename" if correct_filename(text) != "invalid" else "accept invalid filename")
    for index, text in enumerate(filename_inputs)
), filename_boundary, gap=1800)


guard_cases(FILES, "files-upload-write-guard-order", "async def upload_file(", (
    ("member-role", 'await require_role(room_id, current_user, db, min_role="member")', "403 role"),
    ("encrypted-room", "await _reject_encrypted_room(db, room_id)", "409 encrypted"),
    ("unsafe-room-storage", "room_upload_dir = _safe_room_upload_dir(room_id)", "400 storage path"),
    ("no-file-chunk", "except StopAsyncIteration:", "422 no file"),
    ("missing-filename", "if upload_stream.filename is None:", "422 no filename"),
    ("empty-filename", "if not upload_stream.filename:", "400 empty filename"),
    ("unsafe-filename", "_validate_upload_filename(upload_stream.filename)", "400 filename"),
    ("path-traversal", 'if not resolved.startswith(str(room_upload_dir.resolve())):', "400 traversal"),
    ("too-large", "except UploadTooLargeError:", "413 too large"),
    ("membership-recheck", "await _recheck_upload_membership(db, room_id, current_user, temp_path)", "recheck rejects and unlinks"),
), "await finalize_upload(temp_path, file_path, total_size)", "record committed and upload finalized", gap=900)


def correct_download(room_active, role, transport, joined, record_room, symlink, parent_inside, is_file):
    if not room_active or role not in ("owner", "member", "viewer"):
        return "403"
    if transport == "xmtp":
        return "409"
    if not joined or record_room != "room":
        return "404-record"
    if symlink or not parent_inside or not is_file:
        return "404-disk"
    return "file-response"


def download_boundary(state, event, fault):
    room_active, role, transport, joined, record_room, symlink, parent_inside, is_file = state
    if fault in ("authorize inactive room", "authorize stranger", "bypass access policy"):
        room_active = True
        if role not in ("owner", "member", "viewer"):
            role = "viewer"
    if fault == "serve encrypted file" and transport == "xmtp":
        transport = "hub"
    if fault in ("accept cross room record", "accept missing record"):
        joined = True
        record_room = "room"
    if fault == "follow file symlink" and (symlink or not parent_inside or not is_file):
        symlink, parent_inside, is_file = False, True, True
    result = correct_download(room_active, role, transport, joined, record_room, symlink, parent_inside, is_file)
    if fault == "lose existing file" and result == "file-response":
        return "404-disk"
    return result


download_rows = []
for index, values in enumerate(product((True, False), ("viewer", "none"), ("hub", "xmtp"), (True, False), ("room", "other"), (False, True), (True, False), (True, False))):
    room_active, role, transport, joined, record_room, symlink, parent_inside, is_file = values
    if index % 5 not in (0, 3):
        continue
    expected = correct_download(*values)
    if expected == "403":
        fault = "bypass access policy"
    elif expected == "409":
        fault = "serve encrypted file"
    elif expected == "404-record":
        fault = "accept missing record"
    elif expected == "404-disk":
        fault = "follow file symlink"
    else:
        fault = "lose existing file"
    download_rows.append((f"download-{index}", values, expected, fault))
register(FILES, "files-download-strict-access-path", (
    "_ensure_hub_room_access(room, permission)",
    "if joined_record is not None:",
    "record = await db.get(RoomFile, file_id)",
    "if not record or record.room_id != room_id:",
    "resolved_room_dir = room_upload_dir.resolve(strict=True)",
    "resolved_file_path = file_path.resolve(strict=True)",
    "if (room_upload_dir.is_symlink() or file_path.is_symlink()",
    "return FileResponse(resolved_file_path, filename=record.filename)",
), download_rows, download_boundary, gap=1500)


def password_outcome(values, server, fault):
    current, new, confirm = values
    errors = []
    if not current:
        errors.append("current")
    if not new:
        errors.append("next-required")
    elif len(new) < 8:
        errors.append("next-short")
    if not confirm:
        errors.append("confirm-required")
    elif new and new != confirm:
        errors.append("confirm-mismatch")
    first = "current" if "current" in errors else "next" if any(item.startswith("next") for item in errors) else "confirm" if errors else None
    if first:
        if fault == f"skip {first} validation":
            errors = [item for item in errors if not item.startswith(first)]
            first = "current" if "current" in errors else "next" if any(item.startswith("next") for item in errors) else "confirm" if errors else None
            if first:
                return ("client-error", first, tuple(errors), "kept")
        return ("client-error", first, tuple(errors), "kept")
    if server == "success":
        return ("kept", None, (), "kept") if fault == "keep passwords after success" else ("success", None, (), "cleared")
    if "当前密码" in server:
        return ("server-current", "current", (), "kept") if fault != "misroute password error" else ("server-form", None, (), "kept")
    if "密码长度" in server or "至少" in server:
        return ("server-next", "next", (), "kept") if fault != "misroute password error" else ("server-form", None, (), "kept")
    return ("server-form", None, (), "kept") if fault != "drop form error" else ("idle", None, (), "kept")


password_rows = []
for current, new, confirm in product(("", "old-pass"), ("", "short", "long-enough"), ("", "long-enough", "different")):
    values = (current, new, confirm)
    outcome = password_outcome(values, "success", None)
    invalid = outcome[0] == "client-error"
    fault = "skip current validation" if outcome[1] == "current" else "skip next validation" if outcome[1] == "next" else "skip confirm validation" if outcome[1] == "confirm" else "keep passwords after success"
    password_rows.append((f"client-{current}-{new}-{confirm}".replace("/", "_"), (values, "success"), outcome, fault))
valid_values = ("old-pass", "long-enough", "long-enough")
for label, server in (("server-current", "当前密码不正确"), ("server-length", "密码长度至少 8 位"), ("server-generic", "network down")):
    password_rows.append((label, (valid_values, server), password_outcome(valid_values, server, None), "misroute password error" if label != "server-generic" else "drop form error"))
register(SETTINGS, "settings-password-validation-routing", (
    'if (!currentPassword) errors.current = "请输入当前密码。";',
    'if (!newPassword) errors.next = "请输入新密码。";',
    'else if (newPassword.length < 8) errors.next = "新密码至少需要 8 位字符。";',
    'if (!confirmPassword) errors.confirm = "请再输入一次新密码。";',
    'else if (newPassword && newPassword !== confirmPassword) errors.confirm = "两次输入的新密码不一致。";',
    'const firstError = firstPasswordError(errors);',
    'setPasswordErrors({});',
    'await changePassword({ current_password: currentPassword, new_password: newPassword });',
    'if (message.includes("当前密码"))',
    'else if (message.includes("密码长度") || message.includes("至少"))',
), password_rows, lambda state, event, fault: password_outcome(state[0], state[1], fault), gap=1500)


def reset_confirm(state, event, fault):
    text, key, composing, trigger = state
    exact = text == "重设"
    invoked = (trigger == "enter" and key == "Enter" and not composing) or (trigger == "click" and exact)
    if fault == "enable mismatched reset click" and trigger == "click":
        invoked = True
    if fault == "handle ignored reset key" and trigger == "enter":
        invoked = True
    if not invoked:
        return ("blocked", "open", "")
    if fault == "accept wrong reset word" and text != "重设":
        exact = True
    if fault == "reject exact reset word" and text == "重设":
        exact = False
    if not exact:
        return ("blocked", "open", "error")
    if fault == "keep reset panel open":
        return ("reset", "open", "")
    return ("reset", "closed", "")


def reset_fault(text, key, composing, trigger):
    invoked = (trigger == "enter" and key == "Enter" and not composing) or (trigger == "click" and text == "重设")
    if text != "重设":
        if trigger == "click":
            return "enable mismatched reset click"
        if invoked:
            return "accept wrong reset word"
        return "handle ignored reset key"
    if not invoked:
        return "handle ignored reset key"
    return "reject exact reset word" if key == "Enter" else "keep reset panel open"


reset_rows = []
for text, trigger, key, composing in product(("重设", "重设 ", "reset"), ("enter", "click"), ("Enter", "a"), (False, True)):
    if key == "a" and composing:
        continue
    state = (text, key, composing, trigger)
    reset_rows.append((f"{text}-{trigger}-{key}-{composing}", state, reset_confirm(state, "evaluate", None), reset_fault(text, key, composing, trigger)))

register(SETTINGS, "settings-reset-exact-confirmation", (
    'const RESET_WORD = "重设";',
    'if (resetConfirmation !== RESET_WORD) {',
    'setResetConfirmationError(`请一字不差输入「${RESET_WORD}」。`);',
    'resetLocalXmtpIdentity();',
    'closeResetPanel();',
    'if (event.key !== "Enter" || event.nativeEvent.isComposing || event.nativeEvent.keyCode === 229) return;',
    'disabled={resetConfirmation !== RESET_WORD}',
), reset_rows, reset_confirm, gap=8000)

def routine_create(state, event, fault):
    busy, item_count, duplicate, seat, hour_text, max_runs, cadence_kind = state
    if busy and fault != "create while busy":
        return ("unchanged",)
    if item_count >= 4 and fault != "exceed routine cap":
        return ("error", "cap")
    if not seat and fault != "allow empty seat":
        return ("error", "seat")
    if len(seat) > 64 and fault != "allow long seat":
        return ("error", "seat-long")
    if duplicate and fault != "allow duplicate routine":
        return ("error", "duplicate")
    override = None
    if hour_text.strip():
        try:
            value = float(hour_text)
            if math.isfinite(value):
                override = value
        except ValueError:
            override = None
    hour = None
    if override is not None and cadence_kind != "interval_hours":
        hour = max(0, min(23, round(override)))
    runs = max(1, min(24, round(max_runs) if math.isfinite(max_runs) else 1))
    if fault == "omit max run clamp":
        runs = max_runs
    if fault == "drop creation result":
        return ("unchanged",)
    return ("saved", hour, runs, "interval" if cadence_kind == "interval_hours" else "clock")


routine_rows = []
for combination_index, (item_count, duplicate, seat, hour_text, max_runs, cadence) in enumerate(product((0, 3, 4), (False, True), ("seat-1", "", "x" * 65), ("", "0", "23", "24", "abc"), (0, 1, 24, 25), ("daily", "interval_hours"))):
    if combination_index % 23 not in (0, 1, 2):
        continue
    state = (False, item_count, duplicate, seat, hour_text, max_runs, cadence)
    expected = routine_create(state, "evaluate", None)
    if item_count >= 4:
        fault = "exceed routine cap"
    elif not seat:
        fault = "allow empty seat"
    elif len(seat) > 64:
        fault = "allow long seat"
    elif duplicate:
        fault = "allow duplicate routine"
    else:
        fault = "omit max run clamp" if max_runs in (0, 25) else "drop creation result"
    routine_rows.append((f"create-{len(routine_rows)}", state, expected, fault))
routine_rows.append(("busy-create", (True, 0, False, "seat-1", "", 1, "daily"), ("unchanged",), "create while busy"))
register(ROUTINES, "routines-create-input-boundary", (
    'if (items.length >= MAX_ROUTINES_PER_ROOM) {',
    'const hourOverride = hourText.trim() === "" ? undefined : Number(hourText);',
    '...(hourOverride !== undefined && Number.isFinite(hourOverride) ? { hourOverride } : {})',
    'if (existing.some((item) => item.id === definition.id)) {',
    'setMaxRuns(Math.max(1, Math.min(24, Number(e.target.value) || 1)))}',
    'disabled={busy || !roomId || assistants.length === 0}',
), routine_rows, routine_create, gap=9000)


def routine_toggle(state, event, fault):
    enabled, save_ok, busy, confirmed_delete, action = state
    if busy and fault != "toggle while busy":
        return ("unchanged", enabled, confirmed_delete)
    if action == "toggle":
        if not save_ok:
            if fault == "report failed toggle as saved":
                return ("saved", not enabled, confirmed_delete)
            return ("error", enabled, confirmed_delete)
        if fault == "drop toggle effect":
            return ("unchanged", enabled, confirmed_delete)
        return ("saved", not enabled, confirmed_delete)
    if action == "delete":
        if not confirmed_delete and fault != "delete without confirmation":
            return ("unchanged", enabled, confirmed_delete)
        if not save_ok:
            if fault == "report failed delete as saved":
                return ("deleted", enabled, None)
            return ("error", enabled, confirmed_delete)
        if fault == "drop delete effect":
            return ("unchanged", enabled, confirmed_delete)
        return ("deleted", enabled, None)
    if action == "run":
        if not save_ok:
            if fault == "report failed run as success":
                return ("ran-reloaded", enabled, confirmed_delete)
            return ("error", enabled, confirmed_delete)
        if fault == "skip refresh after run":
            return ("ran-no-reload", enabled, confirmed_delete)
        return ("ran-reloaded", enabled, confirmed_delete)
    return ("unchanged", enabled, confirmed_delete)


def routine_action_fault(action, enabled, save, busy, confirm):
    if busy:
        return "toggle while busy"
    if action == "toggle":
        return "report failed toggle as saved" if not save else "drop toggle effect"
    if action == "delete":
        if not confirm:
            return "delete without confirmation"
        return "report failed delete as saved" if not save else "drop delete effect"
    return "report failed run as success" if not save else "skip refresh after run"


register(ROUTINES, "routines-owner-action-atomicity", (
    'const next = items.map((entry) => entry.id === item.id',
    'enabled: entry.enabled === false',
    'const next = items.filter((entry) => entry.id !== item.id).map(toRoutineDefinition);',
    'setConfirmDeleteId(null);',
    'const result = await runRoutineNow(roomId, item.id);',
    'await reload();',
    'disabled={busy}',
    '{confirmDeleteId === item.id ? (',
), (
    (f"{action}-{enabled}-{save}-{busy}-{confirm}", (enabled, save, busy, confirm, action), routine_toggle((enabled, save, busy, confirm, action), "evaluate", None),
     routine_action_fault(action, enabled, save, busy, confirm))
    for action, enabled, save, busy, confirm in product(("toggle", "delete", "run"), (False, True), (False, True), (False, True), (False, True))
    if (action != "run" or confirm) and (not busy or action == "toggle")
), routine_toggle, gap=1900)

def template_language(state, event, fault):
    text = state
    if fault == "overmatch agent substring":
        out = re.sub(r"\s*agent\s*", "助手", text, flags=re.I)
    elif fault == "omit agent wording":
        out = text
    else:
        out = re.sub(r"\s*\bAgents?\b\s*", "助手", text, flags=re.I)
    if fault != "omit xmtp wording":
        out = re.sub(r"\s*\bXMTP\b\s*", "加密聊天", out, flags=re.I)
    if fault != "omit hub wording":
        out = re.sub(r"\s*\bHub\b\s*", "服务中心", out, flags=re.I)
    if fault != "omit scope wording":
        out = re.sub(r"\s*\bscopes?\b\s*", "权限", out, flags=re.I)
    if fault == "collapse whitespace":
        out = re.sub(r"\s+", " ", out)
    return out.strip()


template_texts = (
    "Agents review code", "XMTP encrypted room", "Hub routing", "scopes calendar", "Agent Hub scope XMTP",
    "agents", "AGENT", "agentless", "Scope", "two  spaces", "XMTP Hub",
)
register(TEMPLATE, "template-plain-language", (
    'export function plainTemplateLanguage(value: string): string {',
    '.replace(/\\s*\\bAgents?\\b\\s*/giu, "助手")',
    '.replace(/\\s*\\bXMTP\\b\\s*/giu, "加密聊天")',
    '.replace(/\\s*\\bHub\\b\\s*/giu, "服务中心")',
    '.replace(/\\s*\\bscopes?\\b\\s*/giu, "权限")',
), (
    (f"text-{index}", text, template_language(text, "evaluate", None),
     "omit xmtp wording" if "XMTP" in text else "omit hub wording" if "Hub" in text else "omit scope wording" if "scope" in text.lower() else "omit agent wording" if re.search(r"\bAgents?\b", text, re.I) else "overmatch agent substring" if "agentless" in text else "collapse whitespace")
    for index, text in enumerate(template_texts)
), template_language, gap=900)


def correct_template_move(count, selected, key):
    options = count + 1
    match = selected if 0 <= selected < count else count
    if key in ("ArrowRight", "ArrowDown"):
        nxt = match + 1
    elif key in ("ArrowLeft", "ArrowUp"):
        nxt = match - 1
    elif key == "Home":
        nxt = 0
    elif key == "End":
        nxt = options - 1
    else:
        return match, None, False
    bounded = max(0, min(options - 1, nxt))
    return bounded, None if bounded == count else f"template{bounded}", True


def template_move(state, event, fault):
    count, selected, key = state
    bounded, chosen, handled = correct_template_move(count, selected, key)
    if fault == "drop keyboard handling":
        handled = False
    if fault == "handle unknown key" and key == "x":
        handled = True
        bounded = 0
        chosen = "template0" if count else None
    if fault == "allow out of range selection":
        if key in ("ArrowRight", "ArrowDown"):
            bounded = min(count + 1, bounded + 1)
        elif key in ("ArrowLeft", "ArrowUp"):
            bounded = max(-1, bounded - 1)
    if fault == "omit blank option" and bounded == count:
        chosen = "template0"
    return bounded, chosen, handled


register(TEMPLATE, "template-keyboard-selection", (
    'const options: readonly (RoomTemplateInfo | null)[] = [...templates, null];',
    'const match = templates.findIndex((template) => template.key === selectedKey);',
    'const bounded = Math.max(0, Math.min(options.length - 1, nextIndex));',
    'moveSelection(selectedIndex + 1);',
    'moveSelection(selectedIndex - 1);',
    'moveSelection(0);',
    'moveSelection(options.length - 1);',
    'tabIndex={index === selectedIndex ? 0 : -1}',
), (
    (f"{count}-{selected}-{key}", (count, selected, key), correct_template_move(count, selected, key),
     "allow out of range selection" if key.startswith("Arrow") else "handle unknown key" if key == "x" else "drop keyboard handling")
    for count, selected, key in product((0, 1, 3), (-1, 0, 2), ("ArrowRight", "ArrowLeft", "Home", "End", "x"))
    if selected < count or selected == -1
), template_move, gap=1300)


def panel_format_size(state, event, fault):
    num = state
    if fault == "collapse size units":
        return "size"
    if num < 1024:
        return f"{num} B"
    if num < 1024 * 1024:
        return f"{num / 1024:.1f} KB"
    return f"{num / (1024 * 1024):.1f} MB"


register(FILES_PANEL, "files-panel-size-label", (
    "function formatSize(bytes: number): string {",
    'if (bytes < 1024) return `${bytes} B`;',
    'if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;',
    'return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;',
), (
    (str(size), size, panel_format_size(size, "evaluate", None), "collapse size units")
    for size in (0, 1, 1023, 1024, 1536, 1048575, 1048576, 2621440)
), panel_format_size, gap=600)


def preview_transition(state, event, fault):
    open_id, cached, markdown, length, outcome = state
    file_id = "f1"
    if open_id == file_id:
        if fault == "reopen closing preview":
            return (file_id, cached, "reopened")
        return (None, cached, "closed")
    open_id = file_id
    if cached:
        if fault == "refetch cached preview":
            return (open_id, "refetched", "loaded")
        return (open_id, cached, "cache-hit")
    if outcome != "ok":
        if fault == "treat preview error as ready":
            return (open_id, "ready:pre:0:False", "loaded")
        return (open_id, "error", "error")
    truncated = length > 20000
    text_len = 20000 if truncated else length
    if fault == "ignore preview character cap":
        text_len = length
        truncated = False
    if fault == "drop preview text":
        text_len = 0
    kind = "markdown" if markdown else "pre"
    if fault == "render markdown as pre":
        kind = "pre"
    return open_id, f"ready:{kind}:{text_len}:{truncated}", "loaded"


def preview_fault(open_id, cached, markdown, length, outcome):
    if open_id == "f1":
        return "reopen closing preview"
    if cached:
        return "refetch cached preview"
    if outcome != "ok":
        return "treat preview error as ready"
    if length > 20000:
        return "ignore preview character cap"
    if markdown:
        return "render markdown as pre"
    return "drop preview text"


preview_cases = []
for cached, markdown in product((False, True), repeat=2):
    preview_cases.append(("f1", cached, markdown, 10, "ok"))
for markdown in (False, True):
    preview_cases.extend((
        (None, True, markdown, 10, "ok"),
        (None, False, markdown, 10, "fail"),
    ))
for markdown, length in product((False, True), (10, 20000, 20001)):
    preview_cases.append((None, False, markdown, length, "ok"))

register(FILES_PANEL, "files-panel-preview-cache-cap", (
    'if (openPreviewId === file.id) {',
    'if (previews.has(file.id)) return;',
    'status: "loading"',
    'const truncated = full.length > ARTIFACT_PREVIEW_MAX_CHARS;',
    'text: truncated ? full.slice(0, ARTIFACT_PREVIEW_MAX_CHARS) : full,',
    'status: "error"',
    ') : isMarkdownArtifact(f.filename) ? (',
    '{preview.truncated && <p className="file-preview__note">只预览前一部分，完整内容请下载。</p>}',
), (
    (f"{open_id}-{cached}-{md}-{length}-{outcome}", (open_id, cached, md, length, outcome),
     preview_transition((open_id, cached, md, length, outcome), "evaluate", None), preview_fault(open_id, cached, md, length, outcome))
    for open_id, cached, md, length, outcome in preview_cases
), preview_transition, gap=4500)

def encrypted_file_filter(state, event, fault):
    rows = state
    out = tuple(message_id for message_id, room, has_attachment in rows if room == "room" and has_attachment)
    if fault == "include foreign room":
        out = tuple(message_id for message_id, _room, has_attachment in rows if has_attachment)
    if fault == "include plaintext message":
        out = tuple(message_id for message_id, room, _has in rows if room == "room")
    if fault == "drop encrypted attachment" and out:
        out = out[:-1]
    if fault == "invent encrypted file" and not out:
        out = ("m0",)
    return out


register(ENCRYPTED_FILES, "encrypted-files-room-isolation", (
    'const files = messages.filter((message) => message.room_id === roomId && resolveAttachment(message));',
    '{files.length > 0 ? (',
    '<EncryptedAttachmentMessage message={message} senderLabel={message.sender_name || "房间成员"} inFileList />',
    '还没有收到附件。用聊天输入框旁的回形针分享文件。',
), (
    (f"filter-{index}", rows, encrypted_file_filter(rows, "evaluate", None),
     "invent encrypted file" if not rows else "include foreign room" if any(room != "room" and has for _, room, has in rows) else "include plaintext message" if any(room == "room" and not has for _, room, has in rows) else "drop encrypted attachment")
    for index, rows in enumerate((
        (("m1", "room", True), ("m2", "other", True), ("m3", "room", False)),
        (("m1", "room", True), ("m2", "room", True)),
        (("m1", "other", True), ("m2", "other", False)),
        (("m1", "room", False),),
        (("m1", "room", True), ("m2", "other", True), ("m3", "room", True)),
        (),
    ))
), encrypted_file_filter, gap=800)


def attachment_label(state, event, fault):
    filename, mime = state
    name = filename.lower()
    kind = mime.lower()
    if name.endswith(".diff") or name.endswith(".patch"):
        label = "代码变更"
    elif kind.startswith("image/") and fault != "misclassify image":
        label = "图片"
    elif kind == "application/pdf" or name.endswith(".pdf"):
        label = "PDF 文档"
    elif kind.startswith("text/") or re.search(r"\.(?:md|txt|json|csv|log)$", name):
        label = "文档"
    else:
        label = "附件"
    icon = "git" if label == "代码变更" else "image" if label == "图片" else "paperclip" if label == "附件" else "text"
    if fault == "use generic attachment label":
        return ("附件", "paperclip") if label != "附件" else ("文档", "text")
    return label, icon


register(ATTACHMENT, "encrypted-attachment-type-icon", (
    'if (fileName.endsWith(".diff") || fileName.endsWith(".patch")) return "代码变更";',
    'if (mimeType.startsWith("image/")) return "图片";',
    'if (mimeType === "application/pdf" || fileName.endsWith(".pdf")) return "PDF 文档";',
    'if (mimeType.startsWith("text/") || /\\.(?:md|txt|json|csv|log)$/u.test(fileName)) return "文档";',
    'return "附件";',
    'if (label === "代码变更") return <GitCompareArrows',
    'if (label === "图片") return <FileImage',
    'if (label === "附件") return <Paperclip',
), (
    (f"{filename}-{mime}", (filename, mime), attachment_label((filename, mime), "evaluate", None),
     "misclassify image" if mime.startswith("image/") else "use generic attachment label")
    for filename, mime in (
        ("fix.diff", "text/plain"), ("fix.patch", "application/octet-stream"), ("photo.png", "image/png"),
        ("photo.png", "application/octet-stream"), ("doc.pdf", "application/pdf"), ("doc.pdf", "text/plain"),
        ("notes.md", "text/markdown"), ("data.json", "application/json"), ("table.csv", "text/csv"),
        ("run.log", "text/plain"), ("archive.zip", "application/zip"), ("UPPER.PATCH", "text/plain"),
    )
), attachment_label, gap=1100)


def attachment_focus(state, event, fault):
    in_file_list, event_room, event_attachment, own_room, own_attachment = state
    subscribes = not in_file_list
    if fault == "subscribe in file list":
        subscribes = True
    if fault == "drop focus subscription":
        subscribes = False
    if fault == "ignore attachment focus guard":
        matched = subscribes
    else:
        matched = subscribes and event_room == own_room and event_attachment == own_attachment
    return subscribes, matched, "open" if matched else "closed"


register(ATTACHMENT, "encrypted-attachment-focus-isolation", (
    'if (!attachment || inFileList) return undefined;',
    'if (detail?.roomId !== message.room_id || detail.attachmentId !== attachment.id) return;',
    'rootRef.current?.scrollIntoView?.({ behavior: "smooth", block: "center" });',
    'setOpen(true);',
    'window.addEventListener(ROOM_ATTACHMENT_FOCUS_EVENT, onFocus);',
    'return () => window.removeEventListener(ROOM_ATTACHMENT_FOCUS_EVENT, onFocus);',
), (
    (f"{inlist}-{eroom}-{eatt}", (inlist, eroom, eatt, "room", "a1"), attachment_focus((inlist, eroom, eatt, "room", "a1"), "evaluate", None),
     "subscribe in file list" if inlist else "drop focus subscription" if (eroom, eatt) == ("room", "a1") else "ignore attachment focus guard")
    for inlist, eroom, eatt in product((False, True), ("room", "other"), ("a1", "a2"))
), attachment_focus, gap=1100)


def run_checks(*, mutate=False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
