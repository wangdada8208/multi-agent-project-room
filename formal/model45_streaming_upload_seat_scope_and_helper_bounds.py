"""Model 45 — post-auth streaming multipart uploads, room-scoped seat management, and helper bounds.

Grounding (real source at the Wave 102A base, origin/main after Wave 100B):

- ``backend/app/files/routes.py`` orders ``require_role(..., min_role="member")``
  and ``_reject_encrypted_room`` before constructing ``MultipartUploadStream``.
  The route waits for the zero-length filename-ready sentinel, validates the
  filename, and only then forwards the stream into the bounded temporary-file
  writer.  ``backend/app/files/multipart.py`` bounds declared and scanned bytes,
  multipart part count, non-file part data, file-part cardinality, malformed
  input, and incomplete streams.
- ``backend/app/helper/service_seats.py`` resolves the caller's permission in
  the seat's own room before falling back to seat ownership.  A room owner can
  manage seats in that room; a room member can manage only a seat whose helper
  or cloud-agent owner is that same member.
- ``backend/app/helper/work_state.py`` bounds client-supplied ordering integers
  to strict positive integers through ``2**53 - 1``.  ``backend/app/helper/schemas.py``
  caps ``agent_key`` at 45 characters, normalizes visible device names, and
  limits heartbeat seat IDs to 1..64 characters.

Finite scope and honesty boundary: multipart input is represented by focused
symbolic bodies at the exact security boundaries (headers, part cardinality,
metadata size, file chunks, duplicate/terminal structure).  The model does not
re-implement the byte-level RFC multipart parser; source anchors pin the real
parser guards.  Temporary writes are distinguished from published files because
the real streaming writer can remove a partial temporary file after a later
parse error.  Database and permission lookups are modeled at their stable
room-scoped boolean outcomes, not by re-proving SQLAlchemy internals.  Schema
validation uses representative boundary values for the anchored regular
expressions and Unicode visibility cleanup rather than enumerating every
Unicode string.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import Literal

from modelcheck import bfs_check

UploadMutation = Literal[
    "none",
    "parse-before-auth",
    "encrypted-room-guard-removed",
    "part-limit-removed",
    "metadata-limit-removed",
    "truncated-accepted",
    "duplicate-file-accepted",
]
SeatMutation = Literal[
    "none",
    "owner-check-before-room-permission",
    "viewer-manages-own-seat",
    "member-manages-any-seat",
    "room-permission-check-skipped",
]
HelperMutation = Literal[
    "none",
    "ordering-max-removed",
    "bool-ordering-accepted",
    "agent-key-length-removed",
    "device-normalization-removed",
]

FILES_MODEL = "files-post-auth-streaming-multipart-bounds"
SEAT_MODEL = "helper-room-scoped-seat-management-gate"
HELPER_MODEL = "helper-work-state-ordering-and-schema-bounds"

MAX_FILE_BYTES = 50 * 1024 * 1024
MULTIPART_OVERHEAD_BYTES = 1024 * 1024
MAX_SCAN_BYTES = MAX_FILE_BYTES + MULTIPART_OVERHEAD_BYTES
MAX_MULTIPART_PARTS = 8
MAX_NON_FILE_BYTES = 64 * 1024
MAX_ORDERING_INTEGER = 2**53 - 1
USERNAME_MAX_CHARS = 64
AGENT_USERNAME_PREFIX_CHARS = len("agent-") + 12 + len("-")


# ── Machine 1: post-auth streaming multipart upload boundary ──


@dataclass(frozen=True)
class MultipartBodyProfile:
    parts: int
    non_file_bytes: int
    file_parts: int
    missing_name: bool = False
    malformed: bool = False
    complete: bool = True
    file_done: bool = True
    filename_kind: str = "valid"  # valid / empty
    payload_chunks: tuple[int, ...] = (128,)
    pre_scan_bytes: int = 160
    chunk_scan_bytes: tuple[int, ...] = (132,)
    end_scan_bytes: int = 40
    declared_length: str = "valid"  # valid / absent / invalid / over-limit
    media: str = "valid"  # valid / wrong-type / missing-boundary


BODY_PROFILES = {
    "valid-small": MultipartBodyProfile(
        parts=1,
        non_file_bytes=0,
        file_parts=1,
        payload_chunks=(64, 64),
        chunk_scan_bytes=(68, 68),
    ),
    "valid-empty": MultipartBodyProfile(
        parts=1,
        non_file_bytes=0,
        file_parts=1,
        payload_chunks=(),
        chunk_scan_bytes=(),
    ),
    "valid-max-file": MultipartBodyProfile(
        parts=1,
        non_file_bytes=0,
        file_parts=1,
        payload_chunks=(20 * 1024 * 1024, 30 * 1024 * 1024),
        pre_scan_bytes=500_000,
        chunk_scan_bytes=(20 * 1024 * 1024, 30 * 1024 * 1024),
        end_scan_bytes=548_576,
    ),
    "valid-part-metadata-boundary": MultipartBodyProfile(
        parts=MAX_MULTIPART_PARTS,
        non_file_bytes=MAX_NON_FILE_BYTES,
        file_parts=1,
        payload_chunks=(16,),
        chunk_scan_bytes=(20,),
    ),
    "too-many-parts": MultipartBodyProfile(
        parts=MAX_MULTIPART_PARTS + 1,
        non_file_bytes=0,
        file_parts=1,
    ),
    "metadata-over": MultipartBodyProfile(
        parts=2,
        non_file_bytes=MAX_NON_FILE_BYTES + 1,
        file_parts=1,
    ),
    "duplicate-file": MultipartBodyProfile(
        parts=2,
        non_file_bytes=0,
        file_parts=2,
        payload_chunks=(64, 64),
        chunk_scan_bytes=(68, 68),
    ),
    "missing-name": MultipartBodyProfile(
        parts=1,
        non_file_bytes=0,
        file_parts=1,
        missing_name=True,
    ),
    "malformed": MultipartBodyProfile(
        parts=1,
        non_file_bytes=0,
        file_parts=1,
        malformed=True,
    ),
    "no-file": MultipartBodyProfile(
        parts=1,
        non_file_bytes=0,
        file_parts=0,
        payload_chunks=(),
        chunk_scan_bytes=(),
    ),
    "truncated-file": MultipartBodyProfile(
        parts=1,
        non_file_bytes=0,
        file_parts=1,
        complete=False,
        file_done=False,
        payload_chunks=(64,),
        chunk_scan_bytes=(68,),
    ),
    "actual-scan-over": MultipartBodyProfile(
        parts=1,
        non_file_bytes=0,
        file_parts=1,
        pre_scan_bytes=MAX_SCAN_BYTES + 1,
        payload_chunks=(1,),
        chunk_scan_bytes=(1,),
    ),
    "declared-over": MultipartBodyProfile(
        parts=1,
        non_file_bytes=0,
        file_parts=1,
        declared_length="over-limit",
    ),
    "invalid-content-length": MultipartBodyProfile(
        parts=1,
        non_file_bytes=0,
        file_parts=1,
        declared_length="invalid",
    ),
    "wrong-media": MultipartBodyProfile(
        parts=1,
        non_file_bytes=0,
        file_parts=1,
        media="wrong-type",
    ),
    "missing-boundary": MultipartBodyProfile(
        parts=1,
        non_file_bytes=0,
        file_parts=1,
        media="missing-boundary",
    ),
    "empty-filename": MultipartBodyProfile(
        parts=1,
        non_file_bytes=0,
        file_parts=1,
        filename_kind="empty",
    ),
}


@dataclass(frozen=True)
class UploadFixture:
    role: str  # outsider / viewer / member / owner
    room: str  # active / inactive / missing
    transport: str  # hub / xmtp
    body: str


def _upload_fixtures() -> dict[str, UploadFixture]:
    fixtures = {
        "outsider-valid-small": UploadFixture("outsider", "active", "hub", "valid-small"),
        "viewer-valid-small": UploadFixture("viewer", "active", "hub", "valid-small"),
        "member-missing-room": UploadFixture("member", "missing", "hub", "valid-small"),
        "member-inactive-room": UploadFixture("member", "inactive", "hub", "valid-small"),
        "member-xmtp-valid-small": UploadFixture("member", "active", "xmtp", "valid-small"),
        "member-hub-valid-small": UploadFixture("member", "active", "hub", "valid-small"),
        "owner-hub-valid-small": UploadFixture("owner", "active", "hub", "valid-small"),
        "member-hub-valid-empty": UploadFixture("member", "active", "hub", "valid-empty"),
        "member-hub-valid-max-file": UploadFixture("member", "active", "hub", "valid-max-file"),
        "member-hub-valid-part-metadata-boundary": UploadFixture("member", "active", "hub", "valid-part-metadata-boundary"),
    }
    for body in (
        "too-many-parts",
        "metadata-over",
        "duplicate-file",
        "missing-name",
        "malformed",
        "no-file",
        "truncated-file",
        "actual-scan-over",
        "declared-over",
        "invalid-content-length",
        "wrong-media",
        "missing-boundary",
        "empty-filename",
    ):
        fixtures[f"member-hub-{body}"] = UploadFixture("member", "active", "hub", body)
    return fixtures


UPLOAD_FIXTURES = _upload_fixtures()


@dataclass(frozen=True)
class UploadState:
    scenario: str
    stage: str = "entry"  # entry / after-auth / after-transport / scan-start / filename / streaming / terminal
    events: tuple[str, ...] = ()
    status: str = ""
    parser_constructed: bool = False
    body_bytes_read: int = 0
    scanned_bytes: int = 0
    sentinel_yielded: bool = False
    filename_checked: bool = False
    file_bytes_forwarded: int = 0
    write_index: int = 0
    temp_bytes_written: int = 0
    temp_present: bool = False
    final_visible_bytes: int = 0


def _upload_parts(state: UploadState) -> tuple[UploadFixture, MultipartBodyProfile]:
    fixture = UPLOAD_FIXTURES[state.scenario]
    return fixture, BODY_PROFILES[fixture.body]


def _constructor_rejection(profile: MultipartBodyProfile) -> str:
    if profile.declared_length == "invalid":
        return "400:invalid-content-length"
    if profile.declared_length == "over-limit":
        return "413:declared-content-length"
    if profile.media in {"wrong-type", "missing-boundary"}:
        return "422:no-file"
    return ""


def _pre_file_rejection(profile: MultipartBodyProfile, mutation: UploadMutation) -> str:
    if profile.parts > MAX_MULTIPART_PARTS and mutation != "part-limit-removed":
        return "400:too-many-parts"
    if profile.non_file_bytes > MAX_NON_FILE_BYTES and mutation != "metadata-limit-removed":
        return "413:metadata-too-large"
    if profile.missing_name:
        return "400:missing-name"
    if profile.malformed:
        return "400:invalid-multipart"
    return ""


def _upload_terminal(
    state: UploadState,
    events: tuple[str, ...],
    status: str,
    **updates,
) -> UploadState:
    return replace(
        state,
        stage="terminal",
        events=events,
        status=status,
        temp_present=False,
        final_visible_bytes=0,
        **updates,
    )


def _upload_authorized(fixture: UploadFixture) -> tuple[bool, str]:
    if fixture.room != "active" or fixture.role == "outsider":
        return False, "403:no-access"
    if fixture.role == "viewer":
        return False, "403:requires-member"
    return True, ""


def _upload_steps(state: UploadState, mutation: UploadMutation):
    if state.stage == "terminal":
        return []
    fixture, profile = _upload_parts(state)

    if state.stage == "entry":
        if mutation == "parse-before-auth" and "pre-auth-body-parse" not in state.events:
            return [(
                "mutation: the request body enters the multipart parser before require_role",
                replace(
                    state,
                    events=state.events + ("pre-auth-body-parse",),
                    parser_constructed=True,
                    body_bytes_read=1,
                    scanned_bytes=1,
                ),
            )]
        allowed, denial = _upload_authorized(fixture)
        events = state.events + ("require-role",)
        action = "require_role(member) is the first upload authorization boundary"
        if not allowed:
            return [(action, _upload_terminal(state, events, denial))]
        return [(action, replace(state, stage="after-auth", events=events))]

    if state.stage == "after-auth":
        guard_removed = mutation == "encrypted-room-guard-removed"
        events = state.events if guard_removed else state.events + ("reject-encrypted-room",)
        action = "_reject_encrypted_room runs before multipart parser construction"
        if guard_removed:
            action = "mutation: the encrypted-room upload guard is removed"
        if fixture.transport == "xmtp" and not guard_removed:
            return [(action, _upload_terminal(state, events, "409:body-not-on-hub"))]
        return [(action, replace(state, stage="after-transport", events=events))]

    if state.stage == "after-transport":
        events = state.events + ("construct-parser",)
        rejection = _constructor_rejection(profile)
        action = "MultipartUploadStream validates declared length and media headers before body consumption"
        if rejection:
            return [(action, _upload_terminal(state, events, rejection, parser_constructed=False))]
        return [(action, replace(
            state,
            stage="scan-start",
            events=events,
            parser_constructed=True,
        ))]

    if state.stage == "scan-start":
        scanned = state.scanned_bytes + profile.pre_scan_bytes
        body_read = state.body_bytes_read + profile.pre_scan_bytes
        events = state.events + ("read-body",)
        if scanned > MAX_SCAN_BYTES:
            return [(
                "the first network chunk crosses the max_file_bytes plus multipart-overhead scan ceiling",
                _upload_terminal(
                    state,
                    events + ("scan-limit-reject",),
                    "413:scan-limit",
                    body_bytes_read=body_read,
                    scanned_bytes=scanned,
                ),
            )]
        pre_rejection = _pre_file_rejection(profile, mutation)
        if pre_rejection:
            action = "the streaming parser rejects invalid multipart structure before a file sink exists"
            if mutation == "part-limit-removed" and profile.parts > MAX_MULTIPART_PARTS:
                action = "mutation: the eighth-part ceiling is removed"
            elif mutation == "metadata-limit-removed" and profile.non_file_bytes > MAX_NON_FILE_BYTES:
                action = "mutation: the 64 KiB non-file metadata ceiling is removed"
            return [(action, _upload_terminal(
                state,
                events + ("parse-reject",),
                pre_rejection,
                body_bytes_read=body_read,
                scanned_bytes=scanned,
            ))]
        if profile.file_parts == 0:
            scanned += profile.end_scan_bytes
            body_read += profile.end_scan_bytes
            return [(
                "the complete multipart stream ends without any file part",
                _upload_terminal(
                    state,
                    events + ("finalize-parser",),
                    "422:no-file",
                    body_bytes_read=body_read,
                    scanned_bytes=scanned,
                ),
            )]
        return [(
            "the file header is recognized and the zero-length filename-ready sentinel is yielded",
            replace(
                state,
                stage="filename",
                events=events + ("yield-sentinel",),
                body_bytes_read=body_read,
                scanned_bytes=scanned,
                sentinel_yielded=True,
            ),
        )]

    if state.stage == "filename":
        events = state.events + ("validate-filename",)
        if profile.filename_kind != "valid":
            return [(
                "an empty multipart filename is rejected before any file byte reaches the writer",
                _upload_terminal(
                    state,
                    events,
                    "400:no-filename",
                    filename_checked=True,
                ),
            )]
        return [(
            "the sentinel filename passes route validation before streaming into the temporary writer",
            replace(state, stage="streaming", events=events, filename_checked=True),
        )]

    if state.stage == "streaming":
        chunks = profile.payload_chunks
        if state.write_index < len(chunks):
            index = state.write_index
            scanned = state.scanned_bytes + profile.chunk_scan_bytes[index]
            body_read = state.body_bytes_read + profile.chunk_scan_bytes[index]
            events = state.events + ("read-body",)
            if scanned > MAX_SCAN_BYTES:
                return [(
                    "streaming crosses the scan ceiling before the offending bytes are parsed or written",
                    _upload_terminal(
                        state,
                        events + ("scan-limit-reject",),
                        "413:scan-limit",
                        body_bytes_read=body_read,
                        scanned_bytes=scanned,
                    ),
                )]
            payload = chunks[index]
            forwarded = state.file_bytes_forwarded + payload
            if forwarded > MAX_FILE_BYTES:
                return [(
                    "the bounded temporary writer rejects the chunk that crosses the exact file-size ceiling",
                    _upload_terminal(
                        state,
                        events + ("forward-file-chunk", "writer-size-reject"),
                        "413:file-too-large",
                        body_bytes_read=body_read,
                        scanned_bytes=scanned,
                        file_bytes_forwarded=forwarded,
                    ),
                )]
            return [(
                "one validated file chunk is streamed to the hidden temporary file",
                replace(
                    state,
                    events=events + ("forward-file-chunk", "write-temp-chunk"),
                    body_bytes_read=body_read,
                    scanned_bytes=scanned,
                    file_bytes_forwarded=forwarded,
                    write_index=index + 1,
                    temp_bytes_written=state.temp_bytes_written + payload,
                    temp_present=True,
                ),
            )]

        scanned = state.scanned_bytes + profile.end_scan_bytes
        body_read = state.body_bytes_read + profile.end_scan_bytes
        events = state.events + ("read-body", "finalize-parser")
        if scanned > MAX_SCAN_BYTES:
            return [(
                "the terminal network bytes cross the scan ceiling",
                _upload_terminal(
                    state,
                    events + ("scan-limit-reject",),
                    "413:scan-limit",
                    body_bytes_read=body_read,
                    scanned_bytes=scanned,
                ),
            )]
        if profile.file_parts > 1 and mutation != "duplicate-file-accepted":
            return [(
                "a second file part rejects the stream and controlled writer cleanup removes the partial temporary file",
                _upload_terminal(
                    state,
                    events + ("duplicate-file-reject",),
                    "400:duplicate-file",
                    body_bytes_read=body_read,
                    scanned_bytes=scanned,
                ),
            )]
        incomplete = not profile.complete or not profile.file_done
        if incomplete and mutation != "truncated-accepted":
            return [(
                "an unterminated multipart stream rejects after controlled writer cleanup",
                _upload_terminal(
                    state,
                    events + ("incomplete-stream-reject",),
                    "400:incomplete-multipart",
                    body_bytes_read=body_read,
                    scanned_bytes=scanned,
                ),
            )]
        action = "a complete single-file stream is committed and published"
        if mutation == "duplicate-file-accepted" and profile.file_parts > 1:
            action = "mutation: a duplicate file part is accepted into the published upload"
        elif mutation == "truncated-accepted" and incomplete:
            action = "mutation: an unterminated multipart stream is accepted as complete"
        elif mutation == "part-limit-removed" and profile.parts > MAX_MULTIPART_PARTS:
            action = "mutation: a nine-part body is accepted after the part ceiling is removed"
        elif mutation == "metadata-limit-removed" and profile.non_file_bytes > MAX_NON_FILE_BYTES:
            action = "mutation: oversized non-file metadata is accepted after the metadata ceiling is removed"
        return [(action, replace(
            state,
            stage="terminal",
            events=events + ("publish-file",),
            status="200",
            body_bytes_read=body_read,
            scanned_bytes=scanned,
            temp_present=False,
            final_visible_bytes=sum(chunks),
        ))]

    return []


UPLOAD_INITIAL = tuple(UploadState(name) for name in UPLOAD_FIXTURES)


def _terminal_upload(state: UploadState) -> bool:
    return state.stage == "terminal"


def post_auth_gates_precede_parser_body_consumption_and_any_disk_write(state) -> bool:
    if not isinstance(state, UploadState) or not state.events:
        return True
    if state.events[0] != "require-role":
        return False
    if "construct-parser" in state.events and state.events.index("require-role") > state.events.index("construct-parser"):
        return False
    if "read-body" in state.events:
        if state.events.index("require-role") > state.events.index("read-body"):
            return False
        if "construct-parser" in state.events and state.events.index("construct-parser") > state.events.index("read-body"):
            return False
    if ("write-temp-chunk" in state.events or state.final_visible_bytes) and "validate-filename" not in state.events:
        return False
    if state.status in {"403:no-access", "403:requires-member", "409:body-not-on-hub"}:
        return (
            not state.parser_constructed
            and state.body_bytes_read == 0
            and state.scanned_bytes == 0
            and state.temp_bytes_written == 0
            and state.final_visible_bytes == 0
        )
    return True


def upload_admission_is_exactly_active_hub_member_or_owner(state) -> bool:
    if not isinstance(state, UploadState) or not _terminal_upload(state):
        return True
    fixture, profile = _upload_parts(state)
    if profile != BODY_PROFILES["valid-small"]:
        return True
    if fixture.role == "outsider" or fixture.room != "active":
        return state.status == "403:no-access" and not state.parser_constructed and not state.final_visible_bytes
    if fixture.role == "viewer":
        return state.status == "403:requires-member" and not state.parser_constructed and not state.final_visible_bytes
    if fixture.transport == "xmtp":
        return state.status == "409:body-not-on-hub" and not state.parser_constructed and not state.final_visible_bytes
    return fixture.role in {"member", "owner"} and state.status == "200" and state.final_visible_bytes == sum(profile.payload_chunks)


def constructor_header_rejections_are_exact_and_consume_no_body(state) -> bool:
    if not isinstance(state, UploadState) or not _terminal_upload(state):
        return True
    fixture, profile = _upload_parts(state)
    if fixture.transport != "hub" or fixture.role not in {"member", "owner"}:
        return True
    expected = _constructor_rejection(profile)
    if not expected:
        return True
    return (
        state.status == expected
        and not state.parser_constructed
        and state.body_bytes_read == 0
        and state.scanned_bytes == 0
        and not state.sentinel_yielded
        and state.temp_bytes_written == 0
        and state.final_visible_bytes == 0
    )


def declared_and_streamed_scan_bytes_are_capped_at_file_plus_overhead(state) -> bool:
    if not isinstance(state, UploadState):
        return True
    fixture, profile = _upload_parts(state)
    if state.scanned_bytes > MAX_SCAN_BYTES:
        if not _terminal_upload(state) or state.status != "413:scan-limit":
            return False
        if state.temp_present or state.final_visible_bytes:
            return False
    if _terminal_upload(state) and fixture.body == "declared-over":
        return state.status == "413:declared-content-length" and state.body_bytes_read == 0
    if _terminal_upload(state) and fixture.body == "actual-scan-over":
        return state.status == "413:scan-limit" and state.temp_bytes_written == 0 and state.final_visible_bytes == 0
    if _terminal_upload(state) and state.status == "200":
        return state.scanned_bytes <= MAX_SCAN_BYTES
    return True


def multipart_part_and_non_file_metadata_bounds_are_exact(state) -> bool:
    if not isinstance(state, UploadState) or not _terminal_upload(state):
        return True
    fixture, profile = _upload_parts(state)
    if fixture.body == "valid-part-metadata-boundary":
        return state.status == "200" and state.final_visible_bytes == sum(profile.payload_chunks)
    if fixture.body == "too-many-parts":
        return state.status == "400:too-many-parts" and state.final_visible_bytes == 0 and not state.temp_present
    if fixture.body == "metadata-over":
        return state.status == "413:metadata-too-large" and state.final_visible_bytes == 0 and not state.temp_present
    return True


def malformed_missing_duplicate_and_incomplete_multipart_never_publish_a_file(state) -> bool:
    if not isinstance(state, UploadState) or not _terminal_upload(state):
        return True
    fixture, profile = _upload_parts(state)
    expected = {
        "missing-name": "400:missing-name",
        "malformed": "400:invalid-multipart",
        "duplicate-file": "400:duplicate-file",
        "truncated-file": "400:incomplete-multipart",
    }.get(fixture.body)
    if expected is None:
        return True
    return (
        state.status == expected
        and state.final_visible_bytes == 0
        and not state.temp_present
    )


def file_part_cardinality_is_exactly_one_for_a_successful_upload(state) -> bool:
    if not isinstance(state, UploadState) or not _terminal_upload(state):
        return True
    fixture, profile = _upload_parts(state)
    if fixture.body == "no-file":
        return state.status == "422:no-file" and not state.sentinel_yielded and state.final_visible_bytes == 0
    if fixture.body == "duplicate-file":
        return state.status == "400:duplicate-file" and state.final_visible_bytes == 0
    if state.status == "200":
        return profile.file_parts == 1 and state.sentinel_yielded
    return True


def sentinel_and_filename_validation_precede_every_file_byte_write(state) -> bool:
    if not isinstance(state, UploadState):
        return True
    has_write_or_file_bytes = (
        state.temp_bytes_written > 0
        or state.file_bytes_forwarded > 0
        or state.final_visible_bytes > 0
        or "write-temp-chunk" in state.events
    )
    if has_write_or_file_bytes:
        if not state.sentinel_yielded or not state.filename_checked:
            return False
        if "yield-sentinel" not in state.events or "validate-filename" not in state.events:
            return False
        sentinel_at = state.events.index("yield-sentinel")
        filename_at = state.events.index("validate-filename")
        if not sentinel_at < filename_at:
            return False
        if "write-temp-chunk" in state.events and filename_at > state.events.index("write-temp-chunk"):
            return False
    if _terminal_upload(state) and _upload_parts(state)[0].body == "empty-filename":
        return (
            state.status == "400:no-filename"
            and state.sentinel_yielded
            and state.filename_checked
            and state.file_bytes_forwarded == 0
            and state.temp_bytes_written == 0
            and state.final_visible_bytes == 0
        )
    return True


def successful_streams_preserve_exact_file_bytes_and_only_complete_uploads_are_visible(state) -> bool:
    if not isinstance(state, UploadState) or not _terminal_upload(state):
        return True
    fixture, profile = _upload_parts(state)
    payload = sum(profile.payload_chunks)
    if state.status == "200":
        return (
            state.final_visible_bytes == payload
            and state.file_bytes_forwarded == payload
            and state.temp_bytes_written == payload
            and not state.temp_present
            and state.scanned_bytes <= MAX_SCAN_BYTES
        )
    return state.final_visible_bytes == 0 and not state.temp_present


# ── Machine 2: room-scoped helper/cloud seat management gate ──


@dataclass(frozen=True)
class SeatFixture:
    role_in_seat_room: str  # none / viewer / member / owner
    owns_seat: bool
    owner_resolvable: bool = True
    operation: str = "pause"  # pause / mark-added
    seat_removed: bool = False
    initially_paused: bool = False
    initial_group_status: str = "pending"
    seat_kind: str = "cloud"  # cloud / helper
    external_room_power: str = "none"  # none / member / owner


SEAT_FIXTURES = {
    "removed-member-still-owns-helper-seat": SeatFixture("none", True, operation="pause", seat_kind="helper"),
    "never-member-owns-cloud-seat": SeatFixture("none", True, operation="pause"),
    "viewer-owns-cloud-seat": SeatFixture("viewer", True, operation="pause"),
    "member-owns-cloud-seat-pause": SeatFixture("member", True, operation="pause"),
    "member-owns-helper-seat-mark-added": SeatFixture("member", True, operation="mark-added", seat_kind="helper"),
    "member-other-cloud-seat": SeatFixture("member", False, operation="pause"),
    "member-unresolvable-owner-seat": SeatFixture("member", False, owner_resolvable=False, operation="pause", seat_kind="helper"),
    "owner-other-cloud-seat-pause": SeatFixture("owner", False, operation="pause"),
    "owner-helper-seat-mark-added": SeatFixture("owner", False, operation="mark-added", seat_kind="helper"),
    "cross-room-owner-cannot-manage-here": SeatFixture("none", False, operation="pause", external_room_power="owner"),
    "cross-room-member-owns-same-cloud-identity": SeatFixture("none", True, operation="pause", external_room_power="member"),
    "outsider-other-seat": SeatFixture("none", False, operation="pause"),
    "owner-removed-seat-conflict": SeatFixture("owner", False, operation="pause", seat_removed=True),
    "member-own-removed-seat-conflict": SeatFixture("member", True, operation="pause", seat_removed=True),
    "member-idempotent-added": SeatFixture("member", True, operation="mark-added", initial_group_status="added"),
}


@dataclass(frozen=True)
class SeatState:
    scenario: str
    stage: str = "entry"  # entry / gate / operation / terminal
    events: tuple[str, ...] = ()
    status: str = ""
    gate_result: bool | None = None
    paused: bool = False
    group_status: str = "pending"
    lifecycle_writes: int = 0


SEAT_INITIAL = tuple(
    SeatState(
        name,
        paused=fixture.initially_paused,
        group_status=fixture.initial_group_status,
    )
    for name, fixture in SEAT_FIXTURES.items()
)


def _seat_gate(fixture: SeatFixture, mutation: SeatMutation) -> tuple[bool, tuple[str, ...], str]:
    if mutation == "owner-check-before-room-permission":
        events = ("seat-owner-resolution",)
        if fixture.owner_resolvable and fixture.owns_seat:
            return True, events, "mutation: seat ownership is checked before room membership and admits a removed member"
        events = events + ("room-permission-lookup",)
        return fixture.role_in_seat_room == "owner", events, "mutation: non-owner fallback reaches the room owner check"
    if mutation == "room-permission-check-skipped":
        return (
            fixture.owner_resolvable and fixture.owns_seat,
            ("seat-owner-resolution",),
            "mutation: the seat-room permission lookup is skipped",
        )

    events = ("room-permission-lookup",)
    if fixture.role_in_seat_room == "owner":
        return True, events, "room owner may manage this room's seat"
    action = "room member may manage only a seat owned by the same user in that room"
    if mutation == "viewer-manages-own-seat" and fixture.role_in_seat_room == "viewer":
        allowed = fixture.owner_resolvable and fixture.owns_seat
        return allowed, events + ("seat-owner-resolution",), "mutation: a viewer may manage their own seat"
    if mutation == "member-manages-any-seat" and fixture.role_in_seat_room == "member":
        return True, events, "mutation: a room member may manage another user's seat"
    if fixture.role_in_seat_room != "member":
        return False, events, action
    allowed = fixture.owner_resolvable and fixture.owns_seat
    return allowed, events + ("seat-owner-resolution",), action


def _seat_steps(state: SeatState, mutation: SeatMutation):
    if state.stage == "terminal":
        return []
    fixture = SEAT_FIXTURES[state.scenario]
    if state.stage == "entry":
        return [(
            "the seat row is pinned to the room in the request path before management authorization",
            replace(state, stage="gate", events=state.events + ("seat-room-match",)),
        )]
    if state.stage == "gate":
        allowed, gate_events, action = _seat_gate(fixture, mutation)
        events = state.events + gate_events + ("can-manage-decision",)
        if not allowed:
            return [(action, replace(
                state,
                stage="terminal",
                events=events,
                status="403:seat-management-denied",
                gate_result=False,
            ))]
        return [(action, replace(
            state,
            stage="operation",
            events=events,
            gate_result=True,
        ))]
    if state.stage == "operation":
        if fixture.seat_removed:
            return [(
                "even an authorized manager receives a conflict for a removed seat",
                replace(
                    state,
                    stage="terminal",
                    events=state.events + ("removed-seat-conflict",),
                    status="409:seat-removed",
                ),
            )]
        if fixture.operation == "pause":
            writes = state.lifecycle_writes + (0 if state.paused else 1)
            return [(
                "the authorized pause operation mutates only this room-scoped seat",
                replace(
                    state,
                    stage="terminal",
                    events=state.events + ("pause-seat",),
                    status="204",
                    paused=True,
                    lifecycle_writes=writes,
                ),
            )]
        writes = state.lifecycle_writes + (0 if state.group_status == "added" else 1)
        return [(
            "the authorized group-added report mutates only this room-scoped seat",
            replace(
                state,
                stage="terminal",
                events=state.events + ("mark-group-added",),
                status="204",
                group_status="added",
                lifecycle_writes=writes,
            ),
        )]
    return []


def _terminal_seat(state: SeatState) -> bool:
    return state.stage == "terminal"


def room_permission_lookup_precedes_seat_owner_resolution(state) -> bool:
    if not isinstance(state, SeatState) or "can-manage-decision" not in state.events:
        return True
    if "seat-owner-resolution" not in state.events:
        return True
    if "room-permission-lookup" not in state.events:
        return False
    return state.events.index("room-permission-lookup") < state.events.index("seat-owner-resolution")


def removed_or_never_member_seat_owners_never_pass_the_gate(state) -> bool:
    if not isinstance(state, SeatState) or not _terminal_seat(state):
        return True
    fixture = SEAT_FIXTURES[state.scenario]
    if fixture.role_in_seat_room != "none" or not fixture.owns_seat:
        return True
    return (
        state.gate_result is False
        and state.status == "403:seat-management-denied"
        and state.lifecycle_writes == 0
        and not state.paused
        and state.group_status == fixture.initial_group_status
    )


def viewer_seat_owners_never_pass_the_gate(state) -> bool:
    if not isinstance(state, SeatState) or not _terminal_seat(state):
        return True
    fixture = SEAT_FIXTURES[state.scenario]
    if fixture.role_in_seat_room != "viewer" or not fixture.owns_seat:
        return True
    return (
        state.gate_result is False
        and state.status == "403:seat-management-denied"
        and state.lifecycle_writes == 0
        and not state.paused
    )


def member_management_boundary_is_exactly_same_room_seat_ownership(state) -> bool:
    if not isinstance(state, SeatState) or not _terminal_seat(state):
        return True
    fixture = SEAT_FIXTURES[state.scenario]
    if fixture.role_in_seat_room != "member" or fixture.seat_removed:
        return True
    should_allow = fixture.owns_seat and fixture.owner_resolvable
    if should_allow:
        return state.gate_result is True and state.status == "204"
    return (
        state.gate_result is False
        and state.status == "403:seat-management-denied"
        and state.lifecycle_writes == 0
    )


def room_owner_manages_only_seats_in_that_same_room(state) -> bool:
    if not isinstance(state, SeatState) or not _terminal_seat(state):
        return True
    fixture = SEAT_FIXTURES[state.scenario]
    if state.scenario == "cross-room-owner-cannot-manage-here":
        return state.gate_result is False and state.status == "403:seat-management-denied" and state.lifecycle_writes == 0
    if fixture.role_in_seat_room != "owner" or fixture.seat_removed:
        return True
    return state.gate_result is True and state.status == "204"


def outsiders_and_cross_room_power_never_manage_the_seat(state) -> bool:
    if not isinstance(state, SeatState) or not _terminal_seat(state):
        return True
    fixture = SEAT_FIXTURES[state.scenario]
    if fixture.role_in_seat_room != "none":
        return True
    return (
        state.gate_result is False
        and state.status == "403:seat-management-denied"
        and state.lifecycle_writes == 0
        and not state.paused
        and state.group_status == fixture.initial_group_status
    )


def denied_seat_management_never_mutates_pause_or_group_lifecycle(state) -> bool:
    if not isinstance(state, SeatState) or not _terminal_seat(state):
        return True
    fixture = SEAT_FIXTURES[state.scenario]
    if state.status != "403:seat-management-denied":
        return True
    return (
        state.gate_result is False
        and state.lifecycle_writes == 0
        and state.paused == fixture.initially_paused
        and state.group_status == fixture.initial_group_status
        and "pause-seat" not in state.events
        and "mark-group-added" not in state.events
    )


def authorized_operations_mutate_exactly_the_requested_active_seat(state) -> bool:
    if not isinstance(state, SeatState) or not _terminal_seat(state):
        return True
    fixture = SEAT_FIXTURES[state.scenario]
    if state.gate_result is not True:
        return True
    if fixture.seat_removed:
        return state.status == "409:seat-removed" and state.lifecycle_writes == 0
    if state.status != "204":
        return False
    if fixture.operation == "pause":
        return state.paused and (state.lifecycle_writes == (0 if fixture.initially_paused else 1))
    return state.group_status == "added" and (state.lifecycle_writes == (0 if fixture.initial_group_status == "added" else 1))


def lifecycle_mutation_never_precedes_the_room_scoped_gate_decision(state) -> bool:
    if not isinstance(state, SeatState):
        return True
    lifecycle_events = [name for name in ("pause-seat", "mark-group-added") if name in state.events]
    if not lifecycle_events:
        return state.lifecycle_writes == 0
    if "can-manage-decision" not in state.events:
        return False
    decision = state.events.index("can-manage-decision")
    return all(decision < state.events.index(name) for name in lifecycle_events)


# ── Machine 3: helper ordering integer and schema bounds ──


@dataclass(frozen=True)
class OrderingFixture:
    epoch: object
    seq: object
    epoch_supplied: bool = True
    seq_supplied: bool = True


ORDERING_FIXTURES = {
    "valid-minimum-pair": OrderingFixture(1, 1),
    "valid-maximum-pair": OrderingFixture(MAX_ORDERING_INTEGER, MAX_ORDERING_INTEGER),
    "valid-ordinary-pair": OrderingFixture(17, 42),
    "zero-pair": OrderingFixture(0, 0),
    "negative-pair": OrderingFixture(-1, -1),
    "over-max-pair": OrderingFixture(2**53, 2**53),
    "bool-true-pair": OrderingFixture(True, True),
    "bool-false-pair": OrderingFixture(False, False),
    "float-integral-pair": OrderingFixture(1.0, 1.0),
    "float-fractional-pair": OrderingFixture(1.5, 1.5),
    "string-pair": OrderingFixture("1", "1"),
    "explicit-none-pair": OrderingFixture(None, None),
    "epoch-only": OrderingFixture(7, None, True, False),
    "seq-only": OrderingFixture(None, 9, False, True),
    "neither-supplied": OrderingFixture(None, None, False, False),
}


@dataclass(frozen=True)
class OrderingState:
    scenario: str
    stage: str = "entry"
    update_accepted: bool = False
    ordering_accepted: bool = False
    rejection: str = ""
    epoch_out: object = None
    seq_out: object = None
    ordering_present: bool = False


ORDERING_INITIAL = tuple(OrderingState(name) for name in ORDERING_FIXTURES)


def _ordering_value_valid(value: object, mutation: HelperMutation) -> bool:
    integer = isinstance(value, int) if mutation == "bool-ordering-accepted" else type(value) is int
    if not integer or value <= 0:
        return False
    return mutation == "ordering-max-removed" or value <= MAX_ORDERING_INTEGER


def _ordering_value_expected(value: object) -> bool:
    return type(value) is int and 1 <= value <= MAX_ORDERING_INTEGER


def _ordering_steps(state: OrderingState, mutation: HelperMutation):
    if state.stage != "entry":
        return []
    fixture = ORDERING_FIXTURES[state.scenario]
    supplied = []
    if fixture.epoch_supplied:
        supplied.append(("epoch", fixture.epoch))
    if fixture.seq_supplied:
        supplied.append(("seq", fixture.seq))
    values_valid = all(_ordering_value_valid(value, mutation) for _, value in supplied)
    paired = fixture.epoch_supplied == fixture.seq_supplied
    update_accepted = paired and values_valid
    ordering_accepted = paired and fixture.epoch_supplied and values_valid
    rejection = ""
    if not paired:
        rejection = "epoch-and-seq-must-be-paired"
    elif not values_valid:
        rejection = "invalid-ordering-integer"
    action = "WorkStateUpdate and WorkStateOrdering enforce strict positive bounded integers"
    if mutation == "ordering-max-removed" and any(isinstance(value, int) and value > MAX_ORDERING_INTEGER for _, value in supplied):
        action = "mutation: ordering integers lose the 2**53 - 1 ceiling"
    elif mutation == "bool-ordering-accepted" and any(type(value) is bool and value for _, value in supplied):
        action = "mutation: bool is accepted as an ordering integer"
    return [(action, replace(
        state,
        stage="terminal",
        update_accepted=update_accepted,
        ordering_accepted=ordering_accepted,
        rejection=rejection,
        epoch_out=fixture.epoch if update_accepted and fixture.epoch_supplied else None,
        seq_out=fixture.seq if update_accepted and fixture.seq_supplied else None,
        ordering_present=update_accepted and fixture.epoch_supplied,
    ))]


_AGENT_KEY_RE = re.compile(r"^([a-z0-9][a-z0-9-]{0,62}|magpie:[a-z0-9][a-z0-9-]{0,62}|manual:[0-9a-f-]{36})$")
_MEANINGFUL_JOINERS = {"\u200c", "\u200d"}


@dataclass(frozen=True)
class SchemaFixture:
    category: str  # agent-key / device-name / heartbeat-seat
    value: str


def _schema_fixtures() -> dict[str, SchemaFixture]:
    manual_key = "manual:123e4567-e89b-42d3-a456-426614174000"
    return {
        "agent-bare-one": SchemaFixture("agent-key", "a"),
        "agent-bare-44": SchemaFixture("agent-key", "a" * 44),
        "agent-bare-45": SchemaFixture("agent-key", "a" * 45),
        "agent-bare-46": SchemaFixture("agent-key", "a" * 46),
        "agent-bare-63": SchemaFixture("agent-key", "a" * 63),
        "agent-uppercase": SchemaFixture("agent-key", "Abc"),
        "agent-path-separator": SchemaFixture("agent-key", "a/b"),
        "agent-colon-bare": SchemaFixture("agent-key", "a:b"),
        "agent-magpie-45-total": SchemaFixture("agent-key", "magpie:" + "m" * 38),
        "agent-magpie-46-total": SchemaFixture("agent-key", "magpie:" + "m" * 39),
        "agent-manual-valid": SchemaFixture("agent-key", manual_key),
        "agent-manual-bad-shape": SchemaFixture("agent-key", "manual:not-a-uuid"),
        "device-visible-simple": SchemaFixture("device-name", "My Laptop"),
        "device-visible-collapse": SchemaFixture("device-name", "  My\tLaptop\n"),
        "device-whitespace-only": SchemaFixture("device-name", " \t\r\n "),
        "device-zero-width-mix": SchemaFixture("device-name", " \u200b\t "),
        "device-control-only": SchemaFixture("device-name", "\x00\x1f"),
        "device-joiner-only": SchemaFixture("device-name", "\u200d"),
        "device-emoji-zwj": SchemaFixture("device-name", "helper 👩\u200d💻"),
        "heartbeat-empty": SchemaFixture("heartbeat-seat", ""),
        "heartbeat-one": SchemaFixture("heartbeat-seat", "s"),
        "heartbeat-64": SchemaFixture("heartbeat-seat", "s" * 64),
        "heartbeat-65": SchemaFixture("heartbeat-seat", "s" * 65),
        "heartbeat-unicode-64": SchemaFixture("heartbeat-seat", "席" * 64),
    }


SCHEMA_FIXTURES = _schema_fixtures()


@dataclass(frozen=True)
class SchemaState:
    scenario: str
    stage: str = "entry"
    accepted: bool = False
    rejection: str = ""
    username_length: int = 0
    normalized_output: str = ""
    seat_id_length: int = 0


SCHEMA_INITIAL = tuple(SchemaState(name) for name in SCHEMA_FIXTURES)


def _agent_key_accepted_model(value: str, mutation: HelperMutation) -> bool:
    if not _AGENT_KEY_RE.match(value):
        return False
    return mutation == "agent-key-length-removed" or len(value) <= 45


def _agent_key_expected(value: str) -> bool:
    return bool(_AGENT_KEY_RE.match(value)) and len(value) <= 45


def _normalize_visible_name_model(value: str) -> str | None:
    printable = "".join(
        ch if (ch.isprintable() or ch.isspace() or ch in _MEANINGFUL_JOINERS) else " "
        for ch in value
    )
    cleaned = re.sub(r"\s+", " ", printable).strip()
    if not any(ch.isprintable() and not ch.isspace() for ch in cleaned):
        return None
    return cleaned


def _schema_steps(state: SchemaState, mutation: HelperMutation):
    if state.stage != "entry":
        return []
    fixture = SCHEMA_FIXTURES[state.scenario]
    accepted = False
    rejection = ""
    username_length = 0
    normalized = ""
    seat_id_length = 0
    action = "helper schema boundary validates exact input shape and length"
    if fixture.category == "agent-key":
        accepted = _agent_key_accepted_model(fixture.value, mutation)
        rejection = "" if accepted else "invalid-agent-key"
        username_length = AGENT_USERNAME_PREFIX_CHARS + len(fixture.value) if accepted else 0
        if mutation == "agent-key-length-removed" and len(fixture.value) > 45 and _AGENT_KEY_RE.match(fixture.value):
            action = "mutation: the agent_key 45-character ceiling is removed"
    elif fixture.category == "device-name":
        if mutation == "device-normalization-removed":
            normalized = fixture.value
            accepted = 1 <= len(fixture.value) <= 64
        else:
            cleaned = _normalize_visible_name_model(fixture.value)
            accepted = cleaned is not None and 1 <= len(fixture.value) <= 64
            normalized = cleaned or ""
        rejection = "" if accepted else "invisible-device-name"
        if mutation == "device-normalization-removed" and _normalize_visible_name_model(fixture.value) is None:
            action = "mutation: whitespace-only or invisible device names are accepted"
    else:
        seat_id_length = len(fixture.value)
        accepted = 1 <= seat_id_length <= 64
        rejection = "" if accepted else "invalid-seat-id-length"
    return [(action, replace(
        state,
        stage="terminal",
        accepted=accepted,
        rejection=rejection,
        username_length=username_length,
        normalized_output=normalized,
        seat_id_length=seat_id_length,
    ))]


def _ordering_terminal(state: OrderingState) -> bool:
    return state.stage == "terminal"


def ordering_integer_type_and_range_are_exact(state) -> bool:
    if not isinstance(state, OrderingState) or not _ordering_terminal(state):
        return True
    fixture = ORDERING_FIXTURES[state.scenario]
    supplied = []
    if fixture.epoch_supplied:
        supplied.append(fixture.epoch)
    if fixture.seq_supplied:
        supplied.append(fixture.seq)
    expected_values = all(_ordering_value_expected(value) for value in supplied)
    expected_update = fixture.epoch_supplied == fixture.seq_supplied and expected_values
    return state.update_accepted == expected_update


def ordering_boundary_values_accept_one_and_max_but_reject_zero_negative_over_bool_and_noninteger(state) -> bool:
    if not isinstance(state, OrderingState) or not _ordering_terminal(state):
        return True
    name = state.scenario
    positive = {"valid-minimum-pair", "valid-maximum-pair", "valid-ordinary-pair"}
    negative = {
        "zero-pair",
        "negative-pair",
        "over-max-pair",
        "bool-true-pair",
        "bool-false-pair",
        "float-integral-pair",
        "float-fractional-pair",
        "string-pair",
        "explicit-none-pair",
    }
    if name in positive:
        return state.update_accepted and state.ordering_accepted
    if name in negative:
        return not state.update_accepted and not state.ordering_accepted and state.rejection == "invalid-ordering-integer"
    return True


def epoch_and_seq_are_accepted_only_as_a_pair(state) -> bool:
    if not isinstance(state, OrderingState) or not _ordering_terminal(state):
        return True
    if state.scenario == "neither-supplied":
        return state.update_accepted and not state.ordering_present
    if state.scenario in {"epoch-only", "seq-only"}:
        return not state.update_accepted and state.rejection == "epoch-and-seq-must-be-paired"
    return True


def update_schema_and_ordering_value_object_agree_for_supplied_pairs(state) -> bool:
    if not isinstance(state, OrderingState) or not _ordering_terminal(state):
        return True
    fixture = ORDERING_FIXTURES[state.scenario]
    if not fixture.epoch_supplied or not fixture.seq_supplied:
        return True
    if state.update_accepted != state.ordering_accepted:
        return False
    if state.update_accepted:
        return state.epoch_out == fixture.epoch and state.seq_out == fixture.seq and state.ordering_present
    return True


def accepted_agent_keys_never_overflow_username_storage_and_length_boundary_is_exact(state) -> bool:
    if not isinstance(state, SchemaState) or state.stage != "terminal":
        return True
    fixture = SCHEMA_FIXTURES[state.scenario]
    if fixture.category != "agent-key":
        return True
    expected = _agent_key_expected(fixture.value)
    if state.accepted != expected:
        return False
    if state.accepted and state.username_length > USERNAME_MAX_CHARS:
        return False
    if state.scenario == "agent-bare-45":
        return state.accepted and state.username_length == USERNAME_MAX_CHARS
    if state.scenario in {"agent-bare-46", "agent-magpie-46-total"}:
        return not state.accepted
    return True


def agent_key_syntax_admits_only_the_three_bounded_key_shapes(state) -> bool:
    if not isinstance(state, SchemaState) or state.stage != "terminal":
        return True
    fixture = SCHEMA_FIXTURES[state.scenario]
    if fixture.category != "agent-key":
        return True
    valid_names = {
        "agent-bare-one",
        "agent-bare-44",
        "agent-bare-45",
        "agent-magpie-45-total",
        "agent-manual-valid",
    }
    invalid_names = {
        "agent-bare-46",
        "agent-bare-63",
        "agent-uppercase",
        "agent-path-separator",
        "agent-colon-bare",
        "agent-magpie-46-total",
        "agent-manual-bad-shape",
    }
    if state.scenario in valid_names:
        return state.accepted
    if state.scenario in invalid_names:
        return not state.accepted
    return True


def device_names_are_visible_single_line_text_or_rejected(state) -> bool:
    if not isinstance(state, SchemaState) or state.stage != "terminal":
        return True
    fixture = SCHEMA_FIXTURES[state.scenario]
    if fixture.category != "device-name":
        return True
    expected = _normalize_visible_name_model(fixture.value)
    if expected is None:
        return not state.accepted and state.rejection == "invisible-device-name"
    if not state.accepted:
        return False
    return state.normalized_output == expected


def heartbeat_seat_id_length_is_exactly_one_to_64_characters(state) -> bool:
    if not isinstance(state, SchemaState) or state.stage != "terminal":
        return True
    fixture = SCHEMA_FIXTURES[state.scenario]
    if fixture.category != "heartbeat-seat":
        return True
    expected = 1 <= len(fixture.value) <= 64
    return state.accepted == expected and state.seat_id_length == len(fixture.value)


# ── Formatters, check constructors, and mutation matrix ──


def fmt_upload_state(state) -> str:
    if isinstance(state, UploadState):
        return (
            f"upload={state.scenario}, stage={state.stage}, status={state.status}, "
            f"events={list(state.events)}, scanned={state.scanned_bytes}, "
            f"sentinel={state.sentinel_yielded}, filename_checked={state.filename_checked}, "
            f"forwarded={state.file_bytes_forwarded}, temp={state.temp_bytes_written}/{state.temp_present}, "
            f"final={state.final_visible_bytes}"
        )
    return repr(state)


def fmt_seat_state(state) -> str:
    if isinstance(state, SeatState):
        return (
            f"seat={state.scenario}, stage={state.stage}, status={state.status}, "
            f"gate={state.gate_result}, events={list(state.events)}, paused={state.paused}, "
            f"group_status={state.group_status}, writes={state.lifecycle_writes}"
        )
    return repr(state)


def fmt_helper_state(state) -> str:
    if isinstance(state, OrderingState):
        return (
            f"ordering={state.scenario}, stage={state.stage}, update={state.update_accepted}, "
            f"ordering={state.ordering_accepted}, rejection={state.rejection}"
        )
    if isinstance(state, SchemaState):
        return (
            f"schema={state.scenario}, stage={state.stage}, accepted={state.accepted}, "
            f"rejection={state.rejection}, username_length={state.username_length}, "
            f"normalized={state.normalized_output!r}, seat_len={state.seat_id_length}"
        )
    return repr(state)


def _upload_successors(mutation: UploadMutation):
    def steps(state):
        if isinstance(state, UploadState):
            return _upload_steps(state, mutation)
        return []
    return steps


def _seat_successors(mutation: SeatMutation):
    def steps(state):
        if isinstance(state, SeatState):
            return _seat_steps(state, mutation)
        return []
    return steps


def _helper_successors(mutation: HelperMutation):
    def steps(state):
        if isinstance(state, OrderingState):
            return _ordering_steps(state, mutation)
        if isinstance(state, SchemaState):
            return _schema_steps(state, mutation)
        return []
    return steps


def _upload_check(invariant: str, predicate, mutation: UploadMutation = "none"):
    return bfs_check(
        model=FILES_MODEL,
        invariant=invariant,
        initial=UPLOAD_INITIAL,
        successors=_upload_successors(mutation),
        holds=predicate,
    )


def _seat_check(invariant: str, predicate, mutation: SeatMutation = "none"):
    return bfs_check(
        model=SEAT_MODEL,
        invariant=invariant,
        initial=SEAT_INITIAL,
        successors=_seat_successors(mutation),
        holds=predicate,
    )


def _helper_check(invariant: str, predicate, mutation: HelperMutation = "none"):
    initial = ORDERING_INITIAL + SCHEMA_INITIAL
    return bfs_check(
        model=HELPER_MODEL,
        invariant=invariant,
        initial=initial,
        successors=_helper_successors(mutation),
        holds=predicate,
    )


UPLOAD_SPECS = (
    ("require_role and the encrypted-room rejection precede parser construction body consumption and disk writes", post_auth_gates_precede_parser_body_consumption_and_any_disk_write),
    ("upload admission is exactly an active Hub room member or owner", upload_admission_is_exactly_active_hub_member_or_owner),
    ("constructor header rejections are exact and consume no request body", constructor_header_rejections_are_exact_and_consume_no_body),
    ("declared and streamed scan bytes are capped at max file bytes plus multipart overhead", declared_and_streamed_scan_bytes_are_capped_at_file_plus_overhead),
    ("multipart part count and non-file metadata byte bounds are exact", multipart_part_and_non_file_metadata_bounds_are_exact),
    ("malformed missing duplicate and incomplete multipart inputs never publish a file", malformed_missing_duplicate_and_incomplete_multipart_never_publish_a_file),
    ("a successful upload contains exactly one file part", file_part_cardinality_is_exactly_one_for_a_successful_upload),
    ("the filename sentinel and filename validation precede every file byte write", sentinel_and_filename_validation_precede_every_file_byte_write),
    ("successful streaming preserves exact file bytes and only complete uploads become visible", successful_streams_preserve_exact_file_bytes_and_only_complete_uploads_are_visible),
)

SEAT_SPECS = (
    ("seat-room permission lookup precedes seat-owner resolution", room_permission_lookup_precedes_seat_owner_resolution),
    ("removed or never-member seat owners never pass the room-scoped gate", removed_or_never_member_seat_owners_never_pass_the_gate),
    ("viewer seat owners never pass the room-scoped gate", viewer_seat_owners_never_pass_the_gate),
    ("members manage exactly seats they own in the same room", member_management_boundary_is_exactly_same_room_seat_ownership),
    ("room owners manage seats only in that same room", room_owner_manages_only_seats_in_that_same_room),
    ("outsiders and power in unrelated rooms never manage the seat", outsiders_and_cross_room_power_never_manage_the_seat),
    ("denied seat management never mutates pause or group lifecycle state", denied_seat_management_never_mutates_pause_or_group_lifecycle),
    ("authorized operations mutate exactly the requested active seat", authorized_operations_mutate_exactly_the_requested_active_seat),
    ("seat lifecycle mutation never precedes the room-scoped gate decision", lifecycle_mutation_never_precedes_the_room_scoped_gate_decision),
)

HELPER_SPECS = (
    ("ordering integer type and positive bounded range are exact", ordering_integer_type_and_range_are_exact),
    ("ordering boundaries accept one and max but reject zero negative overmax bool and noninteger values", ordering_boundary_values_accept_one_and_max_but_reject_zero_negative_over_bool_and_noninteger),
    ("epoch and seq are accepted only as a pair", epoch_and_seq_are_accepted_only_as_a_pair),
    ("the update schema and ordering value object agree for supplied pairs", update_schema_and_ordering_value_object_agree_for_supplied_pairs),
    ("accepted agent keys never overflow username storage and the 45-character boundary is exact", accepted_agent_keys_never_overflow_username_storage_and_length_boundary_is_exact),
    ("agent key syntax admits only the three bounded key shapes", agent_key_syntax_admits_only_the_three_bounded_key_shapes),
    ("device names are visible single-line text or rejected", device_names_are_visible_single_line_text_or_rejected),
    ("heartbeat seat IDs are exactly one to sixty-four characters", heartbeat_seat_id_length_is_exactly_one_to_64_characters),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [(_upload_check(name, predicate), fmt_upload_state, "proved") for name, predicate in UPLOAD_SPECS]
        checks.extend((_seat_check(name, predicate), fmt_seat_state, "proved") for name, predicate in SEAT_SPECS)
        checks.extend((_helper_check(name, predicate), fmt_helper_state, "proved") for name, predicate in HELPER_SPECS)
        return checks

    upload_variants = (
        (
            "parse-before-auth",
            "mutation parsing multipart before require_role consumes body bytes for an unauthorized upload",
            post_auth_gates_precede_parser_body_consumption_and_any_disk_write,
        ),
        (
            "encrypted-room-guard-removed",
            "mutation removing the encrypted-room guard reaches parser construction for an XMTP room",
            upload_admission_is_exactly_active_hub_member_or_owner,
        ),
        (
            "part-limit-removed",
            "mutation removing the eight-part ceiling accepts a nine-part upload",
            multipart_part_and_non_file_metadata_bounds_are_exact,
        ),
        (
            "metadata-limit-removed",
            "mutation removing the 64 KiB metadata ceiling accepts oversized non-file multipart data",
            multipart_part_and_non_file_metadata_bounds_are_exact,
        ),
        (
            "truncated-accepted",
            "mutation accepting an unterminated multipart stream publishes an incomplete upload",
            malformed_missing_duplicate_and_incomplete_multipart_never_publish_a_file,
        ),
        (
            "duplicate-file-accepted",
            "mutation accepting a duplicate file part publishes a multi-file upload",
            file_part_cardinality_is_exactly_one_for_a_successful_upload,
        ),
    )
    seat_variants = (
        (
            "owner-check-before-room-permission",
            "mutation checking seat ownership before room permission readmits a removed member",
            removed_or_never_member_seat_owners_never_pass_the_gate,
        ),
        (
            "viewer-manages-own-seat",
            "mutation allowing viewers to manage their own seats weakens the room role boundary",
            viewer_seat_owners_never_pass_the_gate,
        ),
        (
            "member-manages-any-seat",
            "mutation allowing members to manage any seat crosses ownership inside the room",
            member_management_boundary_is_exactly_same_room_seat_ownership,
        ),
        (
            "room-permission-check-skipped",
            "mutation skipping the seat-room permission check admits power from outside the room",
            outsiders_and_cross_room_power_never_manage_the_seat,
        ),
    )
    helper_variants = (
        (
            "ordering-max-removed",
            "mutation removing the 2**53 - 1 ordering ceiling accepts a JSON-inexact integer",
            ordering_integer_type_and_range_are_exact,
        ),
        (
            "bool-ordering-accepted",
            "mutation accepting bool as an ordering integer admits True as epoch and seq",
            ordering_integer_type_and_range_are_exact,
        ),
        (
            "agent-key-length-removed",
            "mutation removing the agent_key length ceiling overflows the 64-character username column",
            accepted_agent_keys_never_overflow_username_storage_and_length_boundary_is_exact,
        ),
        (
            "device-normalization-removed",
            "mutation removing visible-name normalization accepts a whitespace or invisible device name",
            device_names_are_visible_single_line_text_or_rejected,
        ),
    )

    checks = []
    for mutation, invariant, predicate in upload_variants:
        checks.append((_upload_check(invariant, predicate, mutation), fmt_upload_state, "counterexample"))
    for mutation, invariant, predicate in seat_variants:
        checks.append((_seat_check(invariant, predicate, mutation), fmt_seat_state, "counterexample"))
    for mutation, invariant, predicate in helper_variants:
        checks.append((_helper_check(invariant, predicate, mutation), fmt_helper_state, "counterexample"))
    return checks
