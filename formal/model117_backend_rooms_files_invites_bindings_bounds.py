"""Wave 180A bounded models of Hub file, room, and invitation boundaries."""

from collections import defaultdict
import re
from typing import NamedTuple
import unicodedata

from model67util import SourceCase, TransitionCase

MODEL = "wave180a-backend-rooms-files-invites-bindings"
FILES = "backend/app/files/routes.py"
STORAGE = "backend/app/files/storage.py"
MULTIPART = "backend/app/files/multipart.py"
ROOMS = "backend/app/api/rooms.py"
ROLES = "backend/app/permissions/service.py"
PERMISSIONS = "backend/app/api/permissions.py"
INVITES = "backend/app/api/invites.py"
REDEEM = "backend/app/api/invites_redeem.py"
BINDINGS = "backend/app/api/agent_bindings.py"
MAX_FILE = 50 * 1024 * 1024
MAX_SCAN = MAX_FILE + 1024 * 1024


def cases(path, family, step, fragments, rows, *, gap=450):
    for name, initial, actions, expected, mutation in rows:
        def transition(state, action, broken, mutation=mutation):
            return step(state, action, mutation if broken else "")

        source = SourceCase(
            f"{family}-{name}", f"{family} {name} yields {expected!r}", mutation, fragments, gap,
        )
        yield TransitionCase(path, source, initial, actions, transition, expected)


def samples(rows, action):
    for name, initial, expected, mutation in rows:
        yield name, initial, (action,), expected, mutation


def filename(raw, _action, mutation):
    if not isinstance(raw, str) or not raw:
        return "_" if mutation == "accept absent filename" else None
    if raw != raw.strip() and mutation != "allow padded edges":
        return None
    for ch in raw:
        cp = ord(ch)
        if ch in "/\\" and mutation != "allow path separators":
            return None
        disallowed_category = unicodedata.category(ch) in {"Cc", "Cf", "Cs", "Zl", "Zp"}
        disallowed_space = ch.isspace() and ch != " "
        if disallowed_category and mutation != "allow forbidden category":
            return None
        if disallowed_space and not disallowed_category and mutation != "allow non-ASCII whitespace":
            return None
        if ch in "\u115f\u1160\u2800\u3164\uffa0" and mutation != "allow visually blank glyph":
            return None
        if (
            cp in (0x034F, 0x180F) or 0x17B4 <= cp <= 0x17B5 or 0x180B <= cp <= 0x180D
            or 0xFE00 <= cp <= 0xFE0F or 0xE0100 <= cp <= 0xE01EF
        ) and mutation != "allow invisible modifier":
            return None
    clean = raw if mutation == "omit output substitution" else re.sub(r"[^a-zA-Z0-9._\-\u4e00-\u9fff]", "_", raw)
    if clean.startswith(".") and mutation != "allow leading dot":
        return None
    length = len(clean) if mutation == "count characters instead of bytes" else len(clean.encode("utf-8"))
    if length > (127 if mutation == "lower byte cap" else 128):
        return None
    return clean


def filename_cases():
    yield from cases(FILES, "file-name", filename, (
        'if not isinstance(raw_filename, str) or not raw_filename or raw_filename != raw_filename.strip():',
        r'ch in "/\\"', 'or unicodedata.category(ch) in _FILENAME_FORBIDDEN_CATEGORIES',
        'or (ch.isspace() and ch != " ")', 'or is_invisible_unicode_modifier(ch)',
        'or has_visually_blank_chars(raw_filename):', 'clean_name = _FILENAME_SAFE_OUTPUT_RE.sub("_", raw_filename)',
        'or clean_name.startswith(".")', 'or len(clean_name.encode("utf-8")) > MAX_FILENAME_BYTES',
    ), samples((
        ("null", None, None, "accept absent filename"),
        ("empty", "", None, "accept absent filename"),
        ("leading-space", " report.pdf", None, "allow padded edges"),
        ("trailing-space", "report.pdf ", None, "allow padded edges"),
        ("forward-slash", "folder/report.pdf", None, "allow path separators"),
        ("backslash", "folder\\report.pdf", None, "allow path separators"),
        ("control-character", "file\x00.txt", None, "allow forbidden category"),
        ("format-character", "file\u200b.txt", None, "allow forbidden category"),
        ("line-separator", "file\u2028.txt", None, "allow forbidden category"),
        ("paragraph-separator", "file\u2029.txt", None, "allow forbidden category"),
        ("non-ascii-interior-space", "red\u00a0book.pdf", None, "allow non-ASCII whitespace"),
        ("visually-blank-glyph", "file\u2800.pdf", None, "allow visually blank glyph"),
        ("filler-glyph", "file\u3164.pdf", None, "allow visually blank glyph"),
        ("variation-selector", "file\ufe0f.pdf", None, "allow invisible modifier"),
        ("combining-grapheme-joiner", "file\u034f.pdf", None, "allow invisible modifier"),
        ("ideographic-variation-selector", "file\U000e0100.pdf", None, "allow invisible modifier"),
        ("hidden-basename", ".report", None, "allow leading dot"),
        ("dot-only", "..", None, "allow leading dot"),
        ("ordinary-space-substitution", "a b.txt", "a_b.txt", "omit output substitution"),
        ("outside-output-alphabet-substitution", "café", "caf_", "omit output substitution"),
        ("ascii-exact-byte-cap", "a" * 128, "a" * 128, "lower byte cap"),
        ("mixed-exact-byte-cap", "文" * 42 + "ab", "文" * 42 + "ab", "lower byte cap"),
        ("mixed-over-byte-cap", "文" * 43, None, "count characters instead of bytes"),
    ), "validate"), gap=250)


class Access(NamedTuple):
    room: str = "hub"
    role: str = "member"
    same_room: bool = True
    storage_ok: bool = True


RANK = {"viewer": 0, "member": 1, "owner": 2}
FILE_OPERATIONS = ("list", "download", "upload")


def file_access(state, action, mutation):
    minimum = "member" if action == "upload" else "viewer"
    if state.role not in RANK and mutation != "allow missing or unknown role":
        return 403
    if RANK.get(state.role, 0) < RANK[minimum] and mutation != "lower upload floor":
        return 403
    if state.room in ("missing", "inactive") and mutation != "allow closed or missing room":
        return 403
    if state.room == "xmtp" and mutation != "allow encrypted room bytes on Hub":
        return 409
    if action == "download":
        if not state.same_room and mutation != "ignore record room":
            return 404
        if not state.storage_ok and mutation != "ignore storage gate":
            return 404
    return 200


def access_cases():
    route_anchors = {
        "list": (
            'select(RoomFile)', '.where(RoomFile.room_id == room_id)',
            '.where(_hub_file_read_access_exists(room_id, current_user))',
            '_ensure_hub_room_access(room, permission)',
        ),
        "download": (
            'RoomFile.room_id == Room.id,', 'RoomFile.id == file_id,',
            'Room.is_active.is_(True),', 'Room.transport != "xmtp",',
            '_ensure_hub_room_access(room, permission)', 'if not record or record.room_id != room_id:',
        ),
        "upload": (
            'await require_role(room_id, current_user, db, min_role="member")',
            'await _reject_encrypted_room(db, room_id)',
            'upload_stream = MultipartUploadStream(request, max_file_bytes=MAX_FILE_SIZE)',
        ),
    }
    for operation in FILE_OPERATIONS:
        yield from cases(FILES, f"file-{operation}-access", file_access, route_anchors[operation], samples((
            ("encrypted-owner", Access("xmtp", "owner"), 409, "allow encrypted room bytes on Hub"),
            ("encrypted-member", Access("xmtp", "member"), 409, "allow encrypted room bytes on Hub"),
            ("inactive-member", Access("inactive"), 403, "allow closed or missing room"),
            ("inactive-owner", Access("inactive", "owner"), 403, "allow closed or missing room"),
        ), operation), gap=2200)
    for operation in ("list", "download"):
        yield from cases(FILES, f"file-{operation}-access", file_access, route_anchors[operation], samples((
            ("encrypted-viewer", Access("xmtp", "viewer"), 409, "allow encrypted room bytes on Hub"),
            ("foreign-room", Access(role="none"), 403, "allow missing or unknown role"),
            ("unknown-role", Access(role="unknown"), 403, "allow missing or unknown role"),
            ("missing-room", Access("missing"), 403, "allow closed or missing room"),
        ), operation), gap=2200)
    yield from cases(FILES, "file-upload-access", file_access, route_anchors["upload"], samples((
        ("viewer-below-member-floor", Access(role="viewer"), 403, "lower upload floor"),
    ), "upload"))
    yield from cases(FILES, "file-download-record", file_access, route_anchors["download"], samples((
        ("foreign-record-for-viewer", Access(role="viewer", same_room=False), 404, "ignore record room"),
        ("foreign-record-for-owner", Access(role="owner", same_room=False), 404, "ignore record room"),
    ), "download"), gap=650)
    yield from cases(FILES, "file-download-storage", file_access, (
        'resolved_room_dir = room_upload_dir.resolve(strict=True)',
        'resolved_file_path = file_path.resolve(strict=True)',
        'if (room_upload_dir.is_symlink() or file_path.is_symlink()',
        'or resolved_file_path.parent != resolved_room_dir or not resolved_file_path.is_file()):',
        'return FileResponse(resolved_file_path, filename=record.filename)',
    ), samples((
        ("viewer-denied-unsafe-storage", Access(role="viewer", storage_ok=False), 404, "ignore storage gate"),
        ("member-denied-unsafe-storage", Access(role="member", storage_ok=False), 404, "ignore storage gate"),
        ("owner-denied-unsafe-storage", Access(role="owner", storage_ok=False), 404, "ignore storage gate"),
    ), "download"))


class Upload(NamedTuple):
    size: int = 0
    stage: str = "new"
    status: int = 0


def upload(state, action, mutation):
    if state.status or state.stage == "published":
        return state
    if action == "open":
        return state._replace(stage="temp")
    if action.startswith("chunk:"):
        size = state.size + int(action.partition(":")[2])
        cap = MAX_FILE - 1 if mutation == "reject exact file limit" else MAX_FILE
        if size > cap and mutation != "skip file size cap":
            return Upload(0, "absent", 413)
        return state._replace(size=size)
    if action in ("revoked", "closed", "encrypted", "commit-failed", "stream-failed"):
        status = {"revoked": 403, "closed": 403, "encrypted": 409, "commit-failed": 500, "stream-failed": 400}[action]
        return state._replace(status=status) if mutation == "retain temp on failure" else Upload(0, "absent", status)
    if action == "commit":
        return state._replace(stage="committed")
    if state.stage == "committed" or mutation == "publish before commit":
        return state._replace(stage="published", status=200)
    return state


def upload_cases():
    cap = f"chunk:{MAX_FILE}"
    near = f"chunk:{MAX_FILE - 1}"
    yield from cases(STORAGE, "file-upload-size", upload, (
        'MAX_FILE_SIZE = 50 * 1024 * 1024', 'max_bytes: int = MAX_FILE_SIZE,',
        'if not chunk:', 'total += len(chunk)', 'if total > max_bytes:',
        'await asyncio.to_thread(handle.write, chunk)',
    ), (
        ("one-chunk-at-cap", Upload(), ("open", cap), Upload(MAX_FILE, "temp"), "reject exact file limit"),
        ("two-chunks-at-cap", Upload(), ("open", near, "chunk:1"), Upload(MAX_FILE, "temp"), "reject exact file limit"),
        ("empty-chunk-at-cap", Upload(), ("open", cap, "chunk:0"), Upload(MAX_FILE, "temp"), "reject exact file limit"),
        ("one-chunk-over-cap", Upload(), ("open", f"chunk:{MAX_FILE + 1}"), Upload(0, "absent", 413), "skip file size cap"),
        ("overflow-after-cap", Upload(), ("open", cap, "chunk:1"), Upload(0, "absent", 413), "skip file size cap"),
        ("overflow-accumulates-across-chunks", Upload(), ("open", near, "chunk:2"), Upload(0, "absent", 413), "skip file size cap"),
    ), gap=1600)
    yield from cases(FILES, "file-upload-recheck", upload, (
        'room, _permission = await _require_role_for_update(',
        'db, room_id, current_user, min_role="member"',
        'if room.transport == "xmtp":', 'temp_path.unlink(missing_ok=True)',
    ), (
        ("revoked-after-stream", Upload(), ("open", "chunk:4", "revoked"), Upload(0, "absent", 403), "retain temp on failure"),
        ("closed-after-stream", Upload(), ("open", "chunk:3", "closed"), Upload(0, "absent", 403), "retain temp on failure"),
        ("locked-transport-gate-removes-temp", Upload(), ("open", "chunk:3", "encrypted"), Upload(0, "absent", 409), "retain temp on failure"),
    ))
    yield from cases(FILES, "file-upload-commit", upload, (
        'await _recheck_upload_membership(db, room_id, current_user, temp_path)', 'db.add(record)',
        'await db.commit()', 'await db.rollback()', 'temp_path.unlink(missing_ok=True)',
        'await finalize_upload(temp_path, file_path, total_size)',
    ), (
        ("commit-failure-unlinks-temp", Upload(), ("open", "chunk:3", "commit-failed"), Upload(0, "absent", 500), "retain temp on failure"),
        ("empty-stream-commit-failure-unlinks-temp", Upload(), ("open", "commit-failed"), Upload(0, "absent", 500), "retain temp on failure"),
        ("pre-commit-data-has-no-final-name", Upload(), ("open", "chunk:3", "expose"), Upload(3, "temp"), "publish before commit"),
        ("publish-only-after-commit", Upload(), ("open", "chunk:3", "expose", "commit"), Upload(3, "committed"), "publish before commit"),
    ))
    yield from cases(STORAGE, "file-upload-stream-error", upload, (
        'except BaseException:', 'await asyncio.to_thread(handle.close)', 'await asyncio.to_thread(temp_path.unlink, True)',
    ), (
        ("stream-error-after-data-removes-temp", Upload(), ("open", "chunk:3", "stream-failed"), Upload(0, "absent", 400), "retain temp on failure"),
        ("stream-error-before-data-removes-temp", Upload(), ("open", "stream-failed"), Upload(0, "absent", 400), "retain temp on failure"),
    ))


class Multipart(NamedTuple):
    declared: str = ""
    content_type: str = "multipart/form-data"
    boundary: bool = True
    scanned: int = 0
    parts: int = 1
    metadata: int = 0
    file_parts: int = 1
    end_seen: bool = True
    file_done: bool = True


def multipart(state, _action, mutation):
    if state.declared:
        try:
            length = int(state.declared)
        except ValueError:
            if mutation != "ignore invalid length":
                return 400
        else:
            if length > (MAX_SCAN - 1 if mutation == "lower declared limit" else MAX_SCAN) and mutation != "ignore declared limit":
                return 413
    if state.content_type != "multipart/form-data" and mutation != "ignore media type":
        return 422
    if not state.boundary and mutation != "ignore boundary":
        return 422
    if state.scanned > (MAX_SCAN - 1 if mutation == "lower scanned limit" else MAX_SCAN) and mutation != "ignore scanned limit":
        return 413
    if state.parts > (7 if mutation == "lower part limit" else 8) and mutation != "ignore part limit":
        return 400
    if state.metadata > (65535 if mutation == "lower metadata limit" else 65536) and mutation != "ignore metadata limit":
        return 413
    if state.file_parts > 1 and mutation != "allow duplicate file":
        return 400
    if not state.file_parts and mutation != "allow missing file":
        return 422
    if (not state.end_seen or not state.file_done) and mutation != "accept incomplete parse":
        return 400
    return 200


def multipart_cases():
    yield from cases(MULTIPART, "multipart-header", multipart, (
        'self._max_scan_bytes = max_file_bytes + _MULTIPART_OVERHEAD_BYTES',
        'declared_length = int(content_length)', 'if declared_length > self._max_scan_bytes:',
        'boundary = options.get(b"boundary")',
        'if media_type != b"multipart/form-data" or not boundary:',
    ), samples((
        ("invalid-length", Multipart(declared="invalid"), 400, "ignore invalid length"),
        ("fractional-length", Multipart(declared="1.5"), 400, "ignore invalid length"),
        ("declared-length-at-cap", Multipart(declared=str(MAX_SCAN)), 200, "lower declared limit"),
        ("declared-length-over-cap", Multipart(declared=str(MAX_SCAN + 1)), 413, "ignore declared limit"),
        ("plain-media-type", Multipart(content_type="text/plain"), 422, "ignore media type"),
        ("json-media-type", Multipart(content_type="application/json"), 422, "ignore media type"),
        ("missing-multipart-boundary", Multipart(boundary=False), 422, "ignore boundary"),
    ), "parse"))
    yield from cases(MULTIPART, "multipart-scan", multipart, (
        'self._scanned_bytes += len(chunk)', 'if self._scanned_bytes > self._max_scan_bytes:',
    ), samples((
        ("scan-at-cap-without-length", Multipart(scanned=MAX_SCAN), 200, "lower scanned limit"),
        ("scan-over-cap-without-length", Multipart(scanned=MAX_SCAN + 1), 413, "ignore scanned limit"),
        ("scan-over-cap-despite-low-length", Multipart(declared="1", scanned=MAX_SCAN + 1), 413, "ignore scanned limit"),
    ), "parse"))
    yield from cases(MULTIPART, "multipart-parts", multipart, (
        'if self._part_count > _MAX_MULTIPART_PARTS:', 'if self._file_seen:',
        'self._non_file_bytes += len(chunk)', 'if self._non_file_bytes > _MAX_NON_FILE_BYTES:',
    ), samples((
        ("eight-parts-accepted", Multipart(parts=8), 200, "lower part limit"),
        ("nine-parts-rejected", Multipart(parts=9), 400, "ignore part limit"),
        ("metadata-at-64-kib", Multipart(metadata=65536), 200, "lower metadata limit"),
        ("metadata-over-64-kib", Multipart(metadata=65537), 413, "ignore metadata limit"),
        ("metadata-budget-across-parts", Multipart(parts=3, metadata=65537), 413, "ignore metadata limit"),
        ("duplicate-file-part", Multipart(parts=2, file_parts=2), 400, "allow duplicate file"),
    ), "parse"), gap=1500)
    yield from cases(MULTIPART, "multipart-completion", multipart, (
        'self._parser.finalize()', 'if not self._file_seen:', 'if not self._end_seen or not self._file_done:',
    ), samples((
        ("no-selected-file", Multipart(file_parts=0), 422, "allow missing file"),
        ("missing-terminal-boundary", Multipart(end_seen=False), 400, "accept incomplete parse"),
        ("unfinished-file-part", Multipart(file_done=False), 400, "accept incomplete parse"),
        ("unfinished-file-and-body", Multipart(end_seen=False, file_done=False), 400, "accept incomplete parse"),
    ), "parse"))


def room_role(state, action, mutation):
    room, role = state
    if room != "active" and mutation != "ignore room state":
        return "denied"
    if role not in RANK and mutation != "accept unknown membership":
        return "denied"
    rank = RANK.get(role, 2)
    if mutation == "lower role floor":
        return "allowed"
    if mutation == "require one tier higher":
        rank -= 1
    return "allowed" if rank >= RANK[action] else "denied"


def role_cases():
    fragments = (
        'if permission is None or permission.role not in _ROLE_HIERARCHY or not room or not room.is_active:',
        'if _ROLE_HIERARCHY[permission.role] < _ROLE_HIERARCHY.get(min_role, 0):',
    )
    for minimum in ("viewer", "member", "owner"):
        yield from cases(ROLES, f"room-{minimum}-floor", room_role, fragments, samples((
            ("missing-room", ("missing", "owner"), "denied", "ignore room state"),
            ("inactive-room", ("inactive", "owner"), "denied", "ignore room state"),
            ("no-membership", ("active", None), "denied", "accept unknown membership"),
            ("unrecognized-membership", ("active", "admin"), "denied", "accept unknown membership"),
            ("exact-floor", ("active", minimum), "allowed", "require one tier higher"),
        ), minimum))
    yield from cases(ROLES, "room-owner-floor", room_role, fragments, samples((
        ("viewer-denied", ("active", "viewer"), "denied", "lower role floor"),
        ("member-denied", ("active", "member"), "denied", "lower role floor"),
    ), "owner"))


class Member(NamedTuple):
    actor: str = "owner"
    active_room: bool = True
    target: str | None = "member"
    active_other_owners: int = 1
    inactive_other_owners: int = 0
    status: int = 0


def membership(state, action, mutation):
    if (not state.active_room or state.actor != "owner") and mutation != "ignore actor role":
        return state._replace(status=403)
    if state.target is None and mutation != "succeed when target missing":
        return state._replace(status=404)
    requested = None if action == "remove" else action
    if state.target == "owner" and requested != "owner":
        other = state.active_other_owners
        if mutation == "count inactive co-owners":
            other += state.inactive_other_owners
        if not other and mutation != "allow final owner loss":
            return state._replace(status=400)
    return state._replace(target=requested, status=200)


def membership_cases():
    for action, method, fragments in (
        ("remove", "delete-member", (
            'async def remove_member(', 'await _lock_room_for_owner_transition(db, room_id)',
            'await require_role(room_id, current_user, db, min_role="owner")',
            'if perm is None:', 'if perm.role == "owner":', 'if owner_count <= 1:',
            'await db.delete(perm)',
        )),
        ("viewer", "demote-member", (
            'async def update_role(', 'await _lock_room_for_owner_transition(db, room_id)',
            'await require_role(room_id, current_user, db, min_role="owner")',
            'if perm is None:', 'if perm.role == "owner" and payload.role != "owner":',
            'if owner_count <= 1:', 'perm.role = payload.role',
        )),
    ):
        yield from cases(PERMISSIONS, method, membership, fragments, samples((
            ("non-member-cannot-change", Member(actor="none"), Member(actor="none", status=403), "ignore actor role"),
            ("viewer-cannot-change", Member(actor="viewer"), Member(actor="viewer", status=403), "ignore actor role"),
            ("member-cannot-change", Member(actor="member"), Member(actor="member", status=403), "ignore actor role"),
            ("closed-room-denied", Member(active_room=False), Member(active_room=False, status=403), "ignore actor role"),
            ("missing-target-404", Member(target=None), Member(target=None, status=404), "succeed when target missing"),
            ("last-owner-protected", Member(target="owner", active_other_owners=0), Member(target="owner", active_other_owners=0, status=400), "allow final owner loss"),
            ("inactive-co-owner-does-not-satisfy-floor",
             Member(target="owner", active_other_owners=0, inactive_other_owners=1),
             Member(target="owner", active_other_owners=0, inactive_other_owners=1, status=400),
             "count inactive co-owners"),
        ), action), gap=2700)
    yield from cases(PERMISSIONS, "delete-member", membership, (
        'async def remove_member(', 'if perm is None:', 'await db.delete(perm)', 'await db.commit()',
    ), (
        ("repeated-removal-keeps-target-absent-with-404", Member(), ("remove", "remove"),
         Member(target=None, status=404), "succeed when target missing"),
    ), gap=3000)


class RoomCreate(NamedTuple):
    transport: str = "xmtp"
    name_size: int = 1
    name_visible: bool = True
    description_size: int = 0


def room_create(state, _action, mutation):
    if state.transport != "xmtp" and mutation != "allow legacy transport on create":
        return 422
    if not 1 <= state.name_size <= (119 if mutation == "lower name limit" else 120) and mutation != "ignore name length":
        return 422
    if not state.name_visible and mutation != "accept invisible name":
        return 422
    if state.description_size > (1023 if mutation == "lower description limit" else 1024) and mutation != "ignore description limit":
        return 422
    return state.transport, "member" if mutation == "assign member instead of owner" else "owner"


def create_cases():
    yield from cases(ROOMS, "create-room-schema", room_create, (
        'name: str = Field(min_length=1, max_length=120)', 'transport: Literal["xmtp"] = "xmtp"',
        'cleaned = normalize_visible_name(value)', 'if cleaned is None:', 'if len(value) > 1024:',
    ), samples((
        ("legacy-hub-rejected", RoomCreate("hub"), 422, "allow legacy transport on create"),
        ("unknown-transport-rejected", RoomCreate("unknown"), 422, "allow legacy transport on create"),
        ("empty-name-rejected", RoomCreate(name_size=0), 422, "ignore name length"),
        ("invisible-name-rejected", RoomCreate(name_visible=False), 422, "accept invisible name"),
        ("name-over-limit", RoomCreate(name_size=121), 422, "ignore name length"),
        ("name-at-limit", RoomCreate(name_size=120), ("xmtp", "owner"), "lower name limit"),
        ("description-over-limit", RoomCreate(description_size=1025), 422, "ignore description limit"),
        ("description-at-limit", RoomCreate(description_size=1024), ("xmtp", "owner"), "lower description limit"),
    ), "create"))
    yield from cases(ROOMS, "create-room-owner", room_create, (
        'created_by=current_user.id,', 'transport=payload.transport,',
        'await db.flush()', 'room_id=room.id,', 'user_id=current_user.id,', 'role="owner",',
        'db.add(perm)', 'await db.commit()',
    ), samples((
        ("new-room-assigns-creator-owner", RoomCreate(), ("xmtp", "owner"), "assign member instead of owner"),
    ), "create"))


class RoomInvite(NamedTuple):
    used: int = 0
    capacity: int = 1
    legacy_used: bool = False
    revoked: bool = False
    expiry: int = 10
    active: bool = True
    matched: bool = True
    outcome: str = ""


def consume_invite(state, action, mutation):
    now = int(action.partition(":")[2])
    blocked = (
        (not state.matched and mutation != "ignore exact token")
        or (state.used >= state.capacity and mutation != "ignore capacity")
        or (state.capacity == 1 and state.used == 0 and state.legacy_used and mutation != "ignore legacy single use")
        or (state.legacy_used and state.capacity > 1 and mutation == "apply legacy marker to multi-use")
        or (state.revoked and mutation != "ignore revocation")
        or (state.expiry <= now and mutation != "ignore expiry")
        or (state.expiry == now + 1 and mutation == "close one tick early")
        or (not state.active and mutation != "ignore active-room write lock")
    )
    if blocked:
        return state._replace(outcome="denied")
    return state._replace(used=state.used + 1, outcome="consumed")


def invite_cases():
    yield from cases(INVITES, "room-invite-capacity", consume_invite, (
        'RoomInvite.token == token,', 'RoomInvite.use_count < RoomInvite.max_uses,',
        'RoomInvite.max_uses > 1,', 'RoomInvite.use_count > 0,', 'RoomInvite.used_at.is_(None),',
        'RoomInvite.revoked_at.is_(None),', 'RoomInvite.expires_at > now,',
        'select(Room.id)', '.where(Room.id == room_id, Room.is_active.is_(True))',
        'return result.rowcount == 1',
    ), (
        ("wrong-token", RoomInvite(matched=False), ("redeem:9",), RoomInvite(matched=False, outcome="denied"), "ignore exact token"),
        ("expired-at-equality", RoomInvite(), ("redeem:10",), RoomInvite(outcome="denied"), "ignore expiry"),
        ("expired-past-deadline", RoomInvite(), ("redeem:11",), RoomInvite(outcome="denied"), "ignore expiry"),
        ("live-one-tick-before-deadline", RoomInvite(), ("redeem:9",), RoomInvite(used=1, outcome="consumed"), "close one tick early"),
        ("revoked-single-use", RoomInvite(revoked=True), ("redeem:9",), RoomInvite(revoked=True, outcome="denied"), "ignore revocation"),
        ("revoked-multiple-use", RoomInvite(used=1, capacity=3, revoked=True), ("redeem:9",), RoomInvite(used=1, capacity=3, revoked=True, outcome="denied"), "ignore revocation"),
        ("legacy-uncounted-single-use-is-exhausted", RoomInvite(legacy_used=True), ("redeem:9",), RoomInvite(legacy_used=True, outcome="denied"), "ignore legacy single use"),
        ("legacy-marker-does-not-exhaust-multi-use", RoomInvite(legacy_used=True, capacity=2), ("redeem:9",), RoomInvite(used=1, capacity=2, legacy_used=True, outcome="consumed"), "apply legacy marker to multi-use"),
        ("single-use-second-consumption-denied", RoomInvite(), ("redeem:8", "redeem:9"), RoomInvite(used=1, outcome="denied"), "ignore capacity"),
        ("last-slot-then-capacity-denial", RoomInvite(used=1, capacity=2), ("redeem:8", "redeem:9"), RoomInvite(used=2, capacity=2, outcome="denied"), "ignore capacity"),
        ("retry-order-cannot-exceed-single-slot", RoomInvite(),
         (("redeem:7", "redeem:8"), ("redeem:8", "redeem:9")),
         RoomInvite(used=1, outcome="denied"), "ignore capacity"),
        ("outside-capacity-denied", RoomInvite(used=2, capacity=1), ("redeem:9",), RoomInvite(used=2, outcome="denied"), "ignore capacity"),
        ("closed-room-denies-consumption", RoomInvite(active=False), ("redeem:9",), RoomInvite(active=False, outcome="denied"), "ignore active-room write lock"),
    ), gap=800)


def replay_membership(state, _action, mutation):
    existing, revoked, role = state
    if not existing and revoked and mutation != "restore removed member":
        return 409
    return role if mutation != "replace replayed role" else "owner"


def replay_cases():
    yield from cases(REDEEM, "room-invite-replay", replay_membership, (
        'existing = await get_room_permission(room_id, user, db)',
        'if existing is None and await member_revocation_exists(db, room_id, user.id):',
        'return await _ensure_member_permission(', 'role=role, xmtp_address=xmtp_address,',
    ), samples((
        ("removed-member-cannot-rejoin", (False, True, "member"), 409, "restore removed member"),
        ("removed-viewer-cannot-rejoin", (False, True, "viewer"), 409, "restore removed member"),
        ("non-revoked-member-recovers-permission", (False, False, "member"), "member", "replace replayed role"),
        ("non-revoked-viewer-recovers-permission", (False, False, "viewer"), "viewer", "replace replayed role"),
        ("existing-permission-can-replay", (True, True, "member"), "member", "replace replayed role"),
    ), "replay"))


class Binding(NamedTuple):
    status: str = "open"
    bound_owner: str = ""
    issuer: str = "owner-a"
    target: str = ""
    expires: int = 10
    outcome: int = 0


def binding(state, action, mutation):
    operation, actor, value = action.split(":")
    if operation == "revoke":
        if actor != state.issuer and mutation != "ignore issuer scope":
            return state._replace(outcome=404)
        if state.status != "open" and mutation != "rewrite terminal invitation":
            return state._replace(outcome=409)
        return state._replace(status="revoked", outcome=200)
    if operation == "bad-secret" and mutation != "ignore code digest":
        return state._replace(outcome=409)
    if operation == "non-agent" and mutation != "allow non-agent claim":
        return state._replace(outcome=403)
    if not state.issuer and mutation != "ignore unavailable issuer":
        return state._replace(outcome=409)
    if state.status != "open" and mutation != "ignore invite terminal state":
        return state._replace(outcome=409)
    if int(value) >= state.expires and mutation != "ignore expiry":
        return state._replace(outcome=409)
    if state.target and state.target != actor and mutation != "ignore target scope":
        return state._replace(outcome=409)
    if state.bound_owner and mutation != "overwrite binding":
        status = "consumed" if mutation == "commit invitation before binding succeeds" else state.status
        return state._replace(status=status, outcome=409)
    return state._replace(
        status="consumed",
        bound_owner=actor if mutation == "derive owner from claimant" else state.issuer,
        outcome=200,
    )


def binding_cases():
    yield from cases(BINDINGS, "binding-claim-auth", binding, (
        'await authorize_agent_registration(db, user, user.username)',
        'if invite is None or not hmac.compare_digest(_digest(code, invite.token_salt), invite.token_hash):',
        'owner_id = invite.issuer_user_id',
        'if db.get_bind().dialect.name == "postgresql":',
        'select(User)\n            .where(User.id == owner_id)\n            .with_for_update()',
        '.execution_options(populate_existing=True)',
        'else:\n        owner = await db.get(User, owner_id, populate_existing=True)',
        'if owner is None or owner.user_type != "human" or not owner.is_active:\n        _reject_claim()',
        'consumed = await db.execute(update(AgentBindingInvite).where(',
    ), (
        ("incorrect-code-cannot-claim-open-invitation", Binding(), ("bad-secret:agent-a:9",), Binding(outcome=409), "ignore code digest"),
        ("incorrect-code-cannot-claim-targeted-invitation", Binding(target="agent-a"), ("bad-secret:agent-a:9",), Binding(target="agent-a", outcome=409), "ignore code digest"),
        ("human-cannot-claim", Binding(), ("non-agent:human:9",), Binding(outcome=403), "allow non-agent claim"),
        ("missing-issuer-cannot-bind", Binding(issuer=""), ("claim:agent-a:9",), Binding(issuer="", outcome=409), "ignore unavailable issuer"),
        ("ownership-derived-from-issuer", Binding(), ("claim:agent-a:9",),
         Binding(status="consumed", bound_owner="owner-a", outcome=200), "derive owner from claimant"),
    ), gap=420)
    yield from cases(BINDINGS, "binding-claim-state", binding, (
        'AgentBindingInvite.consumed_at.is_(None), AgentBindingInvite.revoked_at.is_(None),',
        'AgentBindingInvite.expires_at > now,',
        'or_(AgentBindingInvite.target_agent_user_id.is_(None),',
        'AgentBindingInvite.target_agent_user_id == agent_id)',
        'if consumed.rowcount != 1:', 'User.owner_user_id.is_(None)',
        'if bound.rowcount != 1:', 'await db.rollback()', 'await db.commit()',
    ), (
        ("expires-at-now", Binding(), ("claim:agent-a:10",), Binding(outcome=409), "ignore expiry"),
        ("expires-before-now", Binding(), ("claim:agent-a:11",), Binding(outcome=409), "ignore expiry"),
        ("expired-targeted-invite", Binding(target="agent-a"), ("claim:agent-a:11",), Binding(target="agent-a", outcome=409), "ignore expiry"),
        ("wrong-target-cannot-consume", Binding(target="agent-b"), ("claim:agent-a:9",), Binding(target="agent-b", outcome=409), "ignore target scope"),
        ("target-mismatch-then-right-target", Binding(target="agent-b"),
         ("claim:agent-a:8", "claim:agent-b:9"), Binding("consumed", "owner-a", target="agent-b", outcome=200), "ignore target scope"),
        ("revoked-cannot-claim", Binding("revoked"), ("claim:agent-a:9",), Binding("revoked", outcome=409), "ignore invite terminal state"),
        ("consumed-token-cannot-bind-other-agent", Binding("consumed"), ("claim:agent-b:9",),
         Binding("consumed", outcome=409), "ignore invite terminal state"),
        ("already-bound-agent-cannot-change-owner", Binding(bound_owner="owner-b"), ("claim:agent-a:9",),
         Binding(bound_owner="owner-b", outcome=409), "overwrite binding"),
        ("already-bound-agent-cannot-consume-same-owner-invite", Binding(bound_owner="owner-a"), ("claim:agent-a:9",),
         Binding(bound_owner="owner-a", outcome=409), "overwrite binding"),
        ("already-bound-agent-rolls-back-invitation", Binding(bound_owner="owner-b"), ("claim:agent-a:9",),
         Binding(bound_owner="owner-b", outcome=409), "commit invitation before binding succeeds"),
        ("already-bound-target-rolls-back-invitation", Binding(bound_owner="owner-b", target="agent-a"), ("claim:agent-a:9",),
         Binding(bound_owner="owner-b", target="agent-a", outcome=409), "commit invitation before binding succeeds"),
    ), gap=500)
    yield from cases(BINDINGS, "binding-revoke-state", binding, (
        'AgentBindingInvite.id == invite_id, AgentBindingInvite.issuer_user_id == owner.id',
        'if found is None:', 'AgentBindingInvite.consumed_at.is_(None), AgentBindingInvite.revoked_at.is_(None)',
        'if changed.rowcount != 1:',
    ), (
        ("other-human-cannot-revoke", Binding(), ("revoke:owner-b:9",), Binding(outcome=404), "ignore issuer scope"),
        ("other-human-cannot-revoke-targeted-invite", Binding(target="agent-a"), ("revoke:owner-b:9",),
         Binding(target="agent-a", outcome=404), "ignore issuer scope"),
        ("revocation-repeat-is-conflict", Binding(), ("revoke:owner-a:8", "revoke:owner-a:9"),
         Binding("revoked", outcome=409), "rewrite terminal invitation"),
        ("revocation-after-claim-is-conflict", Binding(), ("claim:agent-a:8", "revoke:owner-a:9"),
         Binding("consumed", "owner-a", outcome=409), "rewrite terminal invitation"),
        ("successful-claim-closes-revoke-at-either-later-time", Binding(),
         ("claim:agent-a:7", ("revoke:owner-a:8", "revoke:owner-a:11")),
         Binding("consumed", "owner-a", outcome=409), "rewrite terminal invitation"),
        ("foreign-revoke-after-owner-revoke-is-not-found", Binding(),
         ("revoke:owner-a:8", "revoke:owner-b:9"), Binding("revoked", outcome=404), "ignore issuer scope"),
    ), gap=400)


class RoomShare(NamedTuple):
    valid_token: bool = True
    creator_active: bool = True
    creator_role: str = "owner"
    room_active: bool = True
    transport: str = "hub"
    available_messages: int = 1


def room_share(state, _action, mutation):
    if not state.valid_token and mutation != "ignore token validity":
        return (404, "share unavailable")
    if not state.creator_active and mutation != "ignore inactive creator":
        return (404, "share unavailable")
    if state.creator_role not in ("owner", "member") and mutation != "ignore creator role":
        return (404, "share unavailable")
    if not state.room_active and mutation != "ignore room state":
        return (404, "room unavailable")
    if state.transport == "xmtp" and mutation != "allow encrypted body reads":
        return (200, 0)
    cap = 101 if mutation == "raise message limit" else 100
    return (200, min(state.available_messages, cap))


def room_share_cases():
    yield from cases(ROOMS, "room-shared-messages", room_share, (
        'RoomShareToken.expires_at > datetime.now(timezone.utc)', 'if row is None:',
        'if creator_active is not True or not creator_perm or creator_perm.role not in ("owner", "member"):',
        'if room is None or not room.is_active:',
        'messages = [] if room.transport == "xmtp" else await list_messages(db, share.room_id, page=1, limit=100)',
    ), samples((
        ("expired-or-unknown-token", RoomShare(valid_token=False), (404, "share unavailable"), "ignore token validity"),
        ("inactive-creator", RoomShare(creator_active=False), (404, "share unavailable"), "ignore inactive creator"),
        ("demoted-creator", RoomShare(creator_role="viewer"), (404, "share unavailable"), "ignore creator role"),
        ("removed-creator", RoomShare(creator_role="none"), (404, "share unavailable"), "ignore creator role"),
        ("closed-room", RoomShare(room_active=False), (404, "room unavailable"), "ignore room state"),
        ("existing-xmtp-share-has-no-body", RoomShare(transport="xmtp"), (200, 0), "allow encrypted body reads"),
        ("legacy-hub-payload-is-bounded", RoomShare(available_messages=101), (200, 100), "raise message limit"),
    ), "fetch"))


TRANSITIONS = (
    *filename_cases(),
    *access_cases(),
    *upload_cases(),
    *multipart_cases(),
    *role_cases(),
    *membership_cases(),
    *create_cases(),
    *invite_cases(),
    *replay_cases(),
    *binding_cases(),
    *room_share_cases(),
)
SOURCE_ANCHORS = defaultdict(list)
for transition in TRANSITIONS:
    SOURCE_ANCHORS[transition.path].append(transition.source)


def run_checks(*, mutate=False):
    return [transition.run(MODEL, mutate=mutate) for transition in TRANSITIONS]
