"""Model 60 — Wave 112B room storage path boundary.

Grounding: ``backend/app/a2a/dialogue_common.py`` validates dialogue room ids
with ``^[A-Za-z0-9][A-Za-z0-9._-]{0,35}$`` before any room SQL, and both
``dialogue_rpc.py`` and ``dialogue_loop.py`` use that shared validator.
``backend/app/files/routes.py`` uses the same storage-shape grammar before
constructing upload or download paths.  File authorization and record lookups
may happen first, but no directory creation, byte write, or file read happens
before validation.  The model represents filesystems as path-containment
facts; it does not model Linux path resolution or multipart parsing.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable

from modelcheck import bfs_check

MODEL = "wave112b-shared-room-storage-id-path-containment-boundary"
MAX_LEN = 36

# case -> (surface, supplied room id after HTTP decoding and text bounding)
CASES = {
    "create-valid-simple": ("create", "room123"),
    "run-valid-simple": ("run", "room123"),
    "upload-valid-simple": ("upload", "room123"),
    "download-valid-simple": ("download", "room123"),
    "create-valid-max36": ("create", "a" + "1" * 35),
    "upload-valid-max36": ("upload", "a" + "1" * 35),
    "create-valid-inner-punctuation": ("create", "a.b_c-d9"),
    "upload-valid-inner-punctuation": ("upload", "a.b_c-d9"),
    "create-empty": ("create", ""),
    "create-dot": ("create", "."),
    "create-dotdot": ("create", ".."),
    "upload-dotdot": ("upload", ".."),
    "download-dotdot": ("download", ".."),
    "upload-forward-slash": ("upload", "a/b"),
    "download-forward-slash": ("download", "a/b"),
    "upload-backslash": ("upload", "a\\b"),
    "upload-nul": ("upload", "nul\x00id"),
    "upload-whitespace": ("upload", "white space"),
    "upload-unicode": ("upload", "房间abc"),
    "create-leading-hyphen": ("create", "-abc"),
    "create-leading-underscore": ("create", "_abc"),
    "create-leading-dot": ("create", ".abc"),
    "create-overlong37": ("create", "a" + "1" * 36),
    "upload-overlong37": ("upload", "a" + "1" * 36),
    "run-dotdot": ("run", ".."),
}


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    accepted: bool = False
    status: int = 0
    path: str = ""
    escapes_upload_tree: bool = False
    sql_touched: bool = False
    path_constructed: bool = False
    mkdir: bool = False
    wrote_bytes: bool = False
    read_file: bool = False
    events: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASES)


def _ascii_alnum(ch: str) -> bool:
    return ("a" <= ch <= "z") or ("A" <= ch <= "Z") or ("0" <= ch <= "9")


def _real_valid(room_id: str) -> bool:
    return (
        1 <= len(room_id) <= MAX_LEN
        and _ascii_alnum(room_id[0])
        and all(_ascii_alnum(ch) or ch in "._-" for ch in room_id[1:])
    )


def _valid(room_id: str, mutation: str) -> bool:
    valid = _real_valid(room_id)
    if mutation == "boundary-off-by-one" and len(room_id) == MAX_LEN and valid:
        return False
    if valid:
        return True
    if mutation == "accept-dotdot" and room_id in {".", ".."}:
        return True
    if mutation == "accept-separator" and ("/" in room_id or "\\" in room_id):
        return True
    if mutation == "accept-control-unicode" and (
        "\x00" in room_id or any(ch.isspace() for ch in room_id) or any(ord(ch) > 127 for ch in room_id)
    ):
        return bool(room_id)
    if mutation == "accept-leading-punctuation" and room_id[:1] in {".", "-", "_"} and len(room_id) <= MAX_LEN:
        return True
    if mutation == "accept-overlong" and len(room_id) == MAX_LEN + 1 and _ascii_alnum(room_id[0]):
        return True
    return False


def _would_escape(room_id: str) -> bool:
    return room_id in {".", ".."} or ".." in room_id or "/" in room_id or "\\" in room_id or "\x00" in room_id


def steps(state: S, mutation: str) -> Iterable[tuple[str, S]]:
    if state.terminal:
        return
    surface, room_id = CASES[state.case]
    events: list[str] = []
    sql_touched = False

    if surface in {"upload", "download"}:
        events.extend(("file-permission-sql", "encrypted-room-check"))
        sql_touched = True
        if surface == "download":
            events.append("file-record-lookup")

    if mutation == "run-validation-missing" and surface == "run":
        accepted = True
    elif mutation == "download-validation-missing" and surface == "download":
        accepted = True
    else:
        accepted = _valid(room_id, mutation)

    if mutation == "sql-before-validation" and surface in {"create", "run"}:
        events.append("room-sql-before-validation")
        sql_touched = True

    mkdir = False
    wrote = False
    read_file = False
    path_constructed = False
    if surface == "upload" and mutation == "mkdir-before-validation":
        events.append("mkdir-before-validation")
        mkdir = True
    events.append("validate-room-storage-id")
    if not accepted:
        events.append("reject-400-invalid-room-storage-path")
        yield "validate the shared room storage id before path use", replace(
            state,
            terminal=True,
            accepted=False,
            status=400,
            sql_touched=sql_touched,
            mkdir=mkdir,
            wrote_bytes=wrote,
            read_file=False,
            events=tuple(events),
        )
        return

    if surface in {"create", "run"}:
        sql_touched = True
        events.append("room-sql-after-validation")
    if surface in {"upload", "download"}:
        path_constructed = True
        path = f"uploads/{room_id}"
        events.append("construct-path-inside-upload-root")
    if surface == "upload":
        mkdir = True
        wrote = True
        events.extend(("mkdir-after-validation", "write-upload-after-validation"))
    elif surface == "download":
        read_file = True
        events.append("read-download-after-validation")

    yield "use the validated room storage id for the surface-specific operation", replace(
        state,
        terminal=True,
        accepted=True,
        status=200,
        path=path if surface in {"upload", "download"} else "",
        escapes_upload_tree=surface in {"upload", "download"} and _would_escape(room_id),
        sql_touched=sql_touched,
        path_constructed=path_constructed,
        mkdir=mkdir,
        wrote_bytes=wrote,
        read_file=read_file,
        events=tuple(events),
    )


def fmt(state: S) -> str:
    surface, room_id = CASES[state.case]
    return f"room-path[{state.case}, surface={surface}, id={room_id!r}, status={state.status}, escape={state.escapes_upload_tree}]"


def valid_room_ids_are_accepted_on_create_run_upload_and_download(s: S) -> bool:
    if not s.terminal or "valid" not in s.case:
        return True
    return s.accepted and s.status == 200


def dot_and_dotdot_never_validate(s: S) -> bool:
    if not s.terminal or s.case not in {"create-dot", "create-dotdot", "upload-dotdot", "download-dotdot", "run-dotdot"}:
        return True
    return not s.accepted and s.status == 400


def path_separators_and_nul_never_validate(s: S) -> bool:
    if not s.terminal or s.case not in {"upload-forward-slash", "download-forward-slash", "upload-backslash", "upload-nul"}:
        return True
    return not s.accepted and s.status == 400


def whitespace_and_unicode_do_not_enter_the_portable_storage_grammar(s: S) -> bool:
    if not s.terminal or s.case not in {"upload-whitespace", "upload-unicode"}:
        return True
    return not s.accepted and s.status == 400


def first_character_must_be_ascii_alphanumeric(s: S) -> bool:
    if not s.terminal or s.case not in {"create-leading-hyphen", "create-leading-underscore", "create-leading-dot"}:
        return True
    return not s.accepted and s.status == 400


def length_36_is_inclusive_and_length_37_is_rejected(s: S) -> bool:
    if not s.terminal:
        return True
    if s.case in {"create-valid-max36", "upload-valid-max36"}:
        return s.accepted
    if s.case in {"create-overlong37", "upload-overlong37"}:
        return not s.accepted and s.status == 400
    return True


def rejected_dialogue_ids_never_touch_room_sql(s: S) -> bool:
    if not s.terminal or not s.case.startswith(("create-", "run-")) or s.accepted:
        return True
    if "valid" in s.case:
        return True
    return not s.sql_touched and "room-sql-before-validation" not in s.events


def rejected_upload_ids_never_create_directories_or_write_bytes(s: S) -> bool:
    if not s.terminal or not s.case.startswith("upload-") or s.accepted:
        return True
    return not s.mkdir and not s.wrote_bytes


def unsafe_download_ids_never_read_file_bytes_even_with_a_record(s: S) -> bool:
    if not s.terminal or s.case not in {"download-dotdot", "download-forward-slash"}:
        return True
    return not s.read_file and "file-record-lookup" in s.events


def accepted_file_paths_stay_inside_the_upload_tree(s: S) -> bool:
    if not s.terminal or not s.case.startswith(("upload-", "download-")) or not s.accepted:
        return True
    return s.path_constructed and not s.escapes_upload_tree


def create_and_run_share_the_same_validation_result(s: S) -> bool:
    if not s.terminal or s.case not in {"create-dotdot", "run-dotdot", "create-valid-simple", "run-valid-simple"}:
        return True
    paired = {
        "create-dotdot": False,
        "run-dotdot": False,
        "create-valid-simple": True,
        "run-valid-simple": True,
    }
    return s.accepted is paired[s.case]


SPECS = (
    ("valid room ids are accepted on create run upload and download", valid_room_ids_are_accepted_on_create_run_upload_and_download),
    ("dot and dotdot never validate as room storage ids", dot_and_dotdot_never_validate),
    ("path separators and NUL never validate as room storage ids", path_separators_and_nul_never_validate),
    ("whitespace and unicode stay outside the portable storage grammar", whitespace_and_unicode_do_not_enter_the_portable_storage_grammar),
    ("the first room id character must be ASCII alphanumeric", first_character_must_be_ascii_alphanumeric),
    ("length 36 is inclusive and length 37 is rejected", length_36_is_inclusive_and_length_37_is_rejected),
    ("rejected dialogue ids never touch room SQL", rejected_dialogue_ids_never_touch_room_sql),
    ("rejected upload ids never create directories or write bytes", rejected_upload_ids_never_create_directories_or_write_bytes),
    ("unsafe download ids never read file bytes even with a record", unsafe_download_ids_never_read_file_bytes_even_with_a_record),
    ("accepted file paths stay inside the upload tree", accepted_file_paths_stay_inside_the_upload_tree),
    ("dialogue create and run share the same validation result", create_and_run_share_the_same_validation_result),
)


def _check(name, pred, mutation="none"):
    return bfs_check(
        model=MODEL if mutation == "none" else f"{MODEL}/{mutation}",
        invariant=name,
        initial=INITIAL,
        successors=lambda s: steps(s, mutation),
        holds=pred,
    )


def run_checks(*, mutate: bool = False):
    if not mutate:
        return [(_check(n, p), fmt, "proved") for n, p in SPECS]
    variants = (
        ("accept-dotdot", "mutation accepting dotdot reopens upload root escape", dot_and_dotdot_never_validate),
        ("accept-separator", "mutation accepting separators reopens nested path traversal", path_separators_and_nul_never_validate),
        ("accept-control-unicode", "mutation accepting control whitespace or unicode widens the portable storage grammar", whitespace_and_unicode_do_not_enter_the_portable_storage_grammar),
        ("accept-leading-punctuation", "mutation accepting leading punctuation weakens the first character boundary", first_character_must_be_ascii_alphanumeric),
        ("accept-overlong", "mutation accepting length 37 breaks the storage id ceiling", length_36_is_inclusive_and_length_37_is_rejected),
        ("boundary-off-by-one", "mutation rejecting length 36 breaks the inclusive boundary", length_36_is_inclusive_and_length_37_is_rejected),
        ("sql-before-validation", "mutation doing dialogue SQL before validation reverses the boundary", rejected_dialogue_ids_never_touch_room_sql),
        ("mkdir-before-validation", "mutation creating directories before validation leaves filesystem effects", rejected_upload_ids_never_create_directories_or_write_bytes),
        ("download-validation-missing", "mutation removing download validation reads legacy unsafe room paths", unsafe_download_ids_never_read_file_bytes_even_with_a_record),
        ("accept-dotdot", "mutation accepting dotdot escapes the upload tree", accepted_file_paths_stay_inside_the_upload_tree),
        ("run-validation-missing", "mutation removing run validation diverges from create validation", create_and_run_share_the_same_validation_result),
    )
    return [(_check(inv, pred, mutation), fmt, "counterexample") for mutation, inv, pred in variants]
