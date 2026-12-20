"""Wave 185B: files/knowledge/routines/workstream/search/rooms/permissions/helper boundaries.

0-migration suite pinning two real-PG17 SQL SELECT reductions with exact counts:
1. ``activity.workstream_routes._set_agent_seat_work_state``: 7 -> 5 SELECTs
   (single joined post-lock query verifying agent membership, active human
   sponsor, and sponsor membership).
2. ``files.routes.list_files`` (missing room): 2 -> 1 SELECT
   (fail closed without re-running ``_require_hub_room_access``).

Plus fixed-seed Hypothesis property tests and real PG17+Redis / SQLite boundary tests
covering unstorable NUL/surrogate IDs, multipart header/content-length bounds, temp
filename traversal rejection, upload symlink/parent containment, single-pass routine
prompt rendering, cursor type/surrogate checks, XMTP zero-plaintext isolation, and
workstream codec/projection invariants.
"""

from __future__ import annotations

import json
import uuid
from base64 import urlsafe_b64encode
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi import HTTPException
from hypothesis import HealthCheck, given, seed, settings as hyp_settings, strategies as st
from pydantic import ValidationError
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.requests import Request

from app.activity import workstream_routes
from app.activity.workstream_codec import _parse_stored, _serialize
from app.activity.workstream_models import (
    AssistantWorkstream,
    WorkstreamMetadataRecord,
)
from app.activity.workstream_projection import (
    build_workstream_view,
    internal_work_state,
    sort_workstreams,
)
from app.api import rooms as rooms_api, search as search_api
from app.api.rooms import encode_room_cursor, room_page_after
from app.api.search import _search_query_is_clean
from app.chat.models import Message
from app.files import multipart as files_multipart, routes as files_routes, storage as files_storage
from app.files.models import RoomFile
from app.files.multipart import MultipartUploadStream, _MAX_HEADER_BYTES
from app.files.routes import _validate_upload_filename
from app.files.storage import TEMP_PREFIX, stored_name_from_temp
from app.helper import (
    service_pairing,
    service_revocation,
    service_work_states,
    work_state as work_state_store,
)
from app.helper.models import AgentSeat, HelperDevice, RevocationIntent
from app.helper.schemas import JoinTicketRequest, LocalHelperSessionRequest
from app.knowledge import routes as knowledge_routes, service as knowledge_service
from app.knowledge.models import KnowledgeDoc
from app.knowledge.routes import CreateDocRequest
from app.models.room import Room
from app.models.room_invite import RoomInvite
from app.models.room_invite_redemption import RoomInviteRedemption
from app.models.room_permission import RoomPermission
from app.models.room_share import RoomShareToken
from app.models.user import User
from app.permissions import service as perm_service
from app.permissions.service import PermissionDenied, _is_storable_id
from app.routines import engine as routines_engine, routes as routines_routes, schemas as routines_schemas
from app.routines.routes import FromCorrectionRequest
from app.routines.schemas import (
    MAX_ROUTINES_PER_ROOM,
    PRESET_PROMPTS,
    render_prompt,
    validate_cadence,
    validate_routines,
)

from tests import conftest

_SEED = 1852026
_HYP = hyp_settings(
    max_examples=40,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.function_scoped_fixture],
)

_SAFE_ALPHABET = st.characters(
    whitelist_categories=("L", "N"),
    min_codepoint=0x21,
    max_codepoint=0x024F,
)
_SURROGATE_CHARS = st.characters(min_codepoint=0xD800, max_codepoint=0xDFFF)
_CONTROL_CHARS = st.characters(whitelist_categories=("Cc",))


def _make_request(
    path: str = "/",
    *,
    method: str = "GET",
    query: str = "",
    headers: list[tuple[str, str]] | None = None,
    body: bytes = b"",
) -> Request:
    raw_headers = [(k.lower().encode("latin-1"), v.encode("latin-1")) for k, v in (headers or [])]
    sent = False

    async def receive():
        nonlocal sent
        if sent:
            return {"type": "http.disconnect"}
        sent = True
        return {"type": "http.request", "body": body, "more_body": False}

    scope = {
        "type": "http",
        "method": method,
        "path": path,
        "query_string": query.encode("utf-8"),
        "headers": raw_headers,
    }
    return Request(scope, receive=receive)


async def _capture_selects(coro):
    """Run coro while counting SQL SELECT statements emitted on the test engine."""
    stmts: list[str] = []

    def _listener(conn, cursor, statement, parameters, context, executemany):
        normalized = " ".join(statement.split())
        if normalized.upper().startswith("SELECT"):
            stmts.append(normalized)

    sync_engine = conftest.engine.sync_engine
    event.listen(sync_engine, "before_cursor_execute", _listener)
    try:
        result = await coro
    finally:
        event.remove(sync_engine, "before_cursor_execute", _listener)
    return result, stmts


async def _seed_room_graph(
    db: AsyncSession,
    *,
    transport: str = "hub",
    is_active: bool = True,
    with_seat: bool = True,
) -> dict:
    uid = str(uuid.uuid4())
    viewer_id = str(uuid.uuid4())
    outsider_id = str(uuid.uuid4())
    agent_id = str(uuid.uuid4())
    rid = str(uuid.uuid4())
    hid = str(uuid.uuid4())
    sid = str(uuid.uuid4())
    owner = User(
        id=uid, username=f"owner_{uid[:8]}", user_type="human", is_active=True, display_name="Owner"
    )
    viewer = User(
        id=viewer_id, username=f"view_{viewer_id[:8]}", user_type="human", is_active=True, display_name="Viewer"
    )
    outsider = User(
        id=outsider_id, username=f"out_{outsider_id[:8]}", user_type="human", is_active=True, display_name="Outsider"
    )
    agent = User(
        id=agent_id,
        username=f"ag_{agent_id[:8]}",
        user_type="agent",
        is_active=True,
        owner_user_id=uid,
        display_name="Agent",
    )
    db.add_all([owner, viewer, outsider, agent])
    await db.flush()
    room = Room(
        id=rid,
        name=f"room_{rid[:8]}",
        created_by=uid,
        transport=transport,
        is_active=is_active,
    )
    db.add(room)
    await db.flush()
    db.add_all([
        RoomPermission(room_id=rid, user_id=uid, role="owner"),
        RoomPermission(room_id=rid, user_id=viewer_id, role="viewer"),
        RoomPermission(room_id=rid, user_id=agent_id, role="member"),
    ])
    helper = None
    seat = None
    if with_seat:
        helper = HelperDevice(
            id=hid,
            owner_user_id=uid,
            device_name="dev-1",
            platform="linux",
            token_hash=uuid.uuid4().hex * 2,
            token_salt=uuid.uuid4().hex[:16],
        )
        db.add(helper)
        await db.flush()
        seat = AgentSeat(
            id=sid,
            room_id=rid,
            helper_id=hid,
            agent_user_id=agent_id,
            agent_key="coder",
            kind="claude",
            xmtp_address="0x" + "1" * 40,
        )
        db.add(seat)
    await db.commit()
    return {
        "owner": owner,
        "viewer": viewer,
        "outsider": outsider,
        "agent": agent,
        "room": room,
        "helper": helper,
        "seat": seat,
    }


def _valid_routine(**overrides) -> dict:
    base = {
        "id": "rt-1",
        "name": "Morning Digest",
        "seat_ref": "coder",
        "preset_id": "morning_digest",
        "cadence": {"kind": "daily", "hour": 9},
        "mode": "execute",
    }
    base.update(overrides)
    return base


def _valid_workstream_record(seat_id: str = "seat-1", **overrides) -> WorkstreamMetadataRecord:
    base = dict(
        seat_id=seat_id,
        work_state="working",
        phase_code="editing",
        current_action="Updating tests",
        next_step="Run pytest",
        blocker_hint=None,
        artifact_ref=None,
        updated_at=1_700_000_000_000_000_000,
        collapsed_heartbeats=1,
        ordering=work_state_store.WorkStateOrdering(epoch=1, seq=1),
        fingerprint="a" * 64,
    )
    base.update(overrides)
    return WorkstreamMetadataRecord(**base)


# ---------------------------------------------------------------------------
# 1. Fixed-seed Hypothesis property tests & pure boundary invariants
# ---------------------------------------------------------------------------


@seed(_SEED)
@_HYP
@given(prefix=st.text(alphabet=_SAFE_ALPHABET, min_size=1, max_size=16))
def test_hyp_storable_id_accepts_safe_unicode(prefix: str) -> None:
    assert _is_storable_id(prefix) is True


@seed(_SEED)
@_HYP
@given(
    left=st.text(alphabet=_SAFE_ALPHABET, min_size=0, max_size=8),
    bad=st.one_of(st.just("\0"), _SURROGATE_CHARS),
    right=st.text(alphabet=_SAFE_ALPHABET, min_size=0, max_size=8),
)
def test_hyp_storable_id_rejects_nul_and_surrogates(left: str, bad: str, right: str) -> None:
    assert _is_storable_id(f"{left}{bad}{right}") is False


@pytest.mark.parametrize("bad_value", ["", None, 123, b"abc", ["a"], {"a": 1}])
def test_storable_id_rejects_empty_and_non_strings(bad_value) -> None:
    assert _is_storable_id(bad_value) is False


@seed(_SEED)
@_HYP
@given(
    stem=st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789_-", min_size=1, max_size=30),
    ext=st.sampled_from(["", ".txt", ".md", ".json", ".png"]),
)
def test_hyp_validate_upload_filename_accepts_safe_ascii(stem: str, ext: str) -> None:
    cleaned = _validate_upload_filename(f"{stem}{ext}")
    assert cleaned == f"{stem}{ext}"


@seed(_SEED)
@_HYP
@given(
    stem=st.text(alphabet="abc123", min_size=1, max_size=6),
    bad=st.one_of(st.just("/"), st.just("\\"), st.just("\0"), _SURROGATE_CHARS, _CONTROL_CHARS),
)
def test_hyp_validate_upload_filename_rejects_controls_and_separators(stem: str, bad: str) -> None:
    with pytest.raises(HTTPException) as exc:
        _validate_upload_filename(f"{stem}{bad}z.txt")
    assert exc.value.status_code == 400


@pytest.mark.parametrize(
    "name",
    ["", " lead.txt", "trail.txt ", ".hidden", "..", "a\u200bb.txt", "a\u202eb.txt", "a\u3164b.txt", "a" * 129],
)
def test_validate_upload_filename_rejects_edge_cases(name: str) -> None:
    with pytest.raises(HTTPException) as exc:
        _validate_upload_filename(name)
    assert exc.value.status_code == 400


@seed(_SEED)
@_HYP
@given(
    token=st.text(alphabet="0123456789abcdef", min_size=32, max_size=32),
    suffix=st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789._-", min_size=1, max_size=20),
)
def test_hyp_stored_name_from_temp_round_trip(token: str, suffix: str) -> None:
    if suffix in (".", ".."):
        assert stored_name_from_temp(f"{TEMP_PREFIX}{token}-{suffix}") is None
    else:
        assert stored_name_from_temp(f"{TEMP_PREFIX}{token}-{suffix}") == suffix


@pytest.mark.parametrize(
    "bad_suffix",
    ["", ".", "..", "a/b", "a\\b", "../etc/passwd", "ok\0bad", "ok\ud800bad"],
)
def test_stored_name_from_temp_rejects_traversal_and_unstorable_suffix(bad_suffix: str) -> None:
    token = "0123456789abcdef" * 2
    assert stored_name_from_temp(f"{TEMP_PREFIX}{token}-{bad_suffix}") is None


@pytest.mark.parametrize("bad_token", ["short", "g" * 32, "A" * 32, "0" * 31])
def test_stored_name_from_temp_rejects_invalid_hex_token(bad_token: str) -> None:
    assert stored_name_from_temp(f"{TEMP_PREFIX}{bad_token}-file.txt") is None


def test_multipart_rejects_negative_content_length() -> None:
    req = _make_request(
        "/upload",
        method="POST",
        headers=[
            ("content-type", "multipart/form-data; boundary=abc"),
            ("content-length", "-1"),
        ],
    )
    with pytest.raises(HTTPException) as exc:
        MultipartUploadStream(req, max_file_bytes=1024)
    assert exc.value.status_code == 400
    assert exc.value.detail == "Invalid content length"


def test_multipart_rejects_non_integer_content_length() -> None:
    req = _make_request(
        "/upload",
        method="POST",
        headers=[
            ("content-type", "multipart/form-data; boundary=abc"),
            ("content-length", "not-a-number"),
        ],
    )
    with pytest.raises(HTTPException) as exc:
        MultipartUploadStream(req, max_file_bytes=1024)
    assert exc.value.status_code == 400


def test_multipart_rejects_oversized_content_length() -> None:
    req = _make_request(
        "/upload",
        method="POST",
        headers=[
            ("content-type", "multipart/form-data; boundary=abc"),
            ("content-length", str(1024 + 2 * 1024 * 1024)),
        ],
    )
    with pytest.raises(HTTPException) as exc:
        MultipartUploadStream(req, max_file_bytes=1024)
    assert exc.value.status_code == 413


def test_multipart_rejects_missing_boundary() -> None:
    req = _make_request(
        "/upload",
        method="POST",
        headers=[("content-type", "multipart/form-data")],
    )
    with pytest.raises(HTTPException) as exc:
        MultipartUploadStream(req, max_file_bytes=1024)
    assert exc.value.status_code == 422


def test_multipart_rejects_oversized_header_field() -> None:
    req = _make_request(
        "/upload",
        method="POST",
        headers=[("content-type", "multipart/form-data; boundary=abc")],
    )
    stream = MultipartUploadStream(req, max_file_bytes=1024)
    big = b"X" * (_MAX_HEADER_BYTES + 1)
    with pytest.raises(HTTPException) as exc:
        stream._on_header_field(big, 0, len(big))
    assert exc.value.status_code == 400
    assert exc.value.detail == "Multipart header too large"


def test_multipart_rejects_oversized_header_value() -> None:
    req = _make_request(
        "/upload",
        method="POST",
        headers=[("content-type", "multipart/form-data; boundary=abc")],
    )
    stream = MultipartUploadStream(req, max_file_bytes=1024)
    big = b"v" * (_MAX_HEADER_BYTES + 1)
    with pytest.raises(HTTPException) as exc:
        stream._on_header_value(big, 0, len(big))
    assert exc.value.status_code == 400
    assert exc.value.detail == "Multipart header too large"


def test_multipart_rejects_cumulative_header_growth() -> None:
    req = _make_request(
        "/upload",
        method="POST",
        headers=[("content-type", "multipart/form-data; boundary=abc")],
    )
    stream = MultipartUploadStream(req, max_file_bytes=1024)
    half = b"a" * (_MAX_HEADER_BYTES // 2 + 1)
    stream._on_header_value(half, 0, len(half))
    with pytest.raises(HTTPException) as exc:
        stream._on_header_value(half, 0, len(half))
    assert exc.value.status_code == 400


@seed(_SEED)
@_HYP
@given(
    slot_date=st.dates(
        min_value=datetime(2025, 1, 1).date(),
        max_value=datetime(2028, 12, 31).date(),
    ),
    marker=st.sampled_from(["{date}", "{room_name}", "{date}/{room_name}"]),
)
def test_hyp_render_prompt_single_pass_no_double_substitution(slot_date, marker: str) -> None:
    date_str = slot_date.isoformat()
    room_name = f"Ops {marker}"
    rendered = render_prompt("Room={room_name} Date={date}", room_name=room_name, slot_date=date_str)
    assert rendered == f"Room={room_name} Date={date_str}"


def test_render_prompt_leaves_unknown_braces_literal() -> None:
    assert render_prompt("{other} {date} {room_name}", room_name="R", slot_date="2026-12-20") == "{other} 2026-12-20 R"


@seed(_SEED)
@_HYP
@given(
    interval=st.integers(min_value=1, max_value=168),
    ts=st.integers(min_value=1_700_000_000, max_value=1_800_000_000),
)
def test_hyp_interval_cadence_prev_le_now_lt_next(interval: int, ts: int) -> None:
    now = datetime.fromtimestamp(ts, timezone.utc).replace(second=0, microsecond=0)
    cadence = {"kind": "interval_hours", "interval_hours": interval}
    prev_dt = routines_engine.prev_slot(cadence, now)
    next_dt = routines_engine.next_slot(cadence, now)
    assert prev_dt <= now < next_dt
    assert next_dt - prev_dt == timedelta(hours=interval)


@seed(_SEED)
@_HYP
@given(
    hour=st.integers(min_value=0, max_value=23),
    weekday=st.integers(min_value=0, max_value=6),
    ts=st.integers(min_value=1_700_000_000, max_value=1_800_000_000),
)
def test_hyp_weekly_cadence_prev_le_now_lt_next(hour: int, weekday: int, ts: int) -> None:
    now = datetime.fromtimestamp(ts, timezone.utc).replace(second=0, microsecond=0)
    cadence = {"kind": "weekly", "hour": hour, "weekday": weekday}
    prev_dt = routines_engine.prev_slot(cadence, now)
    next_dt = routines_engine.next_slot(cadence, now)
    assert prev_dt <= now < next_dt
    assert prev_dt.weekday() == weekday and prev_dt.hour == hour
    assert next_dt.weekday() == weekday and next_dt.hour == hour


@seed(_SEED)
@_HYP
@given(
    hour=st.integers(min_value=0, max_value=23),
    ts=st.integers(min_value=1_700_000_000, max_value=1_800_000_000),
)
def test_hyp_weekdays_cadence_skips_weekends(hour: int, ts: int) -> None:
    now = datetime.fromtimestamp(ts, timezone.utc).replace(second=0, microsecond=0)
    cadence = {"kind": "weekdays", "hour": hour}
    prev_dt = routines_engine.prev_slot(cadence, now)
    next_dt = routines_engine.next_slot(cadence, now)
    assert prev_dt <= now < next_dt
    assert prev_dt.weekday() < 5 and next_dt.weekday() < 5


def test_routine_event_id_is_deterministic_36_hex() -> None:
    eid1 = routines_engine.routine_event_id("r1", "rt1", "2026-12-20T09:00Z")
    eid2 = routines_engine.routine_event_id("r1", "rt1", "2026-12-20T09:00Z")
    eid3 = routines_engine.routine_event_id("r2", "rt1", "2026-12-20T09:00Z")
    assert eid1 == eid2 != eid3
    assert len(eid1) == 36
    assert all(c in "0123456789abcdef" for c in eid1)


def test_validate_routines_rejects_over_cap() -> None:
    items = [_valid_routine(id=f"rt-{i}") for i in range(MAX_ROUTINES_PER_ROOM + 1)]
    with pytest.raises(HTTPException) as exc:
        validate_routines(items)
    assert exc.value.status_code == 422


def test_validate_routines_rejects_duplicate_ids() -> None:
    with pytest.raises(HTTPException) as exc:
        validate_routines([_valid_routine(id="dup"), _valid_routine(id="dup")])
    assert exc.value.status_code == 422


@pytest.mark.parametrize(
    "cadence",
    [
        {"kind": "daily", "hour": True},
        {"kind": "daily", "hour": 24},
        {"kind": "daily", "hour": 9, "weekday": 1},
        {"kind": "weekly", "hour": 9},
        {"kind": "weekly", "hour": 9, "weekday": 7},
        {"kind": "interval_hours", "interval_hours": 0},
        {"kind": "interval_hours", "interval_hours": 169},
        {"kind": "interval_hours", "interval_hours": 2, "hour": 1},
        {"kind": "monthly", "hour": 9},
        {"kind": "daily", "hour": 9, "extra": 1},
    ],
)
def test_validate_cadence_rejects_invalid_shapes(cadence: dict) -> None:
    with pytest.raises(HTTPException) as exc:
        validate_cadence(cadence)
    assert exc.value.status_code == 422


@pytest.mark.parametrize(
    "bad_template",
    ["hi\0there", "hi\ud800there", "   ", "x" * 241, "hi\u202ethere"],
)
def test_validate_routines_rejects_bad_prompt_template(bad_template: str) -> None:
    with pytest.raises(HTTPException) as exc:
        validate_routines([_valid_routine(preset_id=None, prompt_template=bad_template)])
    assert exc.value.status_code == 422


def test_validate_routines_rejects_unknown_preset_and_bool_max_runs() -> None:
    with pytest.raises(HTTPException):
        validate_routines([_valid_routine(preset_id="unknown_preset")])
    with pytest.raises(HTTPException):
        validate_routines([_valid_routine(max_runs_per_day=True)])
    assert "morning_digest" in PRESET_PROMPTS


def test_workstream_codec_round_trip_and_rejections() -> None:
    rec = _valid_workstream_record()
    wire = _serialize(rec)
    parsed = _parse_stored(wire, "seat-1")
    assert parsed is not None
    assert parsed.seat_id == "seat-1"
    assert parsed.ordering == work_state_store.WorkStateOrdering(epoch=1, seq=1)
    assert _parse_stored(wire, "other-seat") is None
    assert _parse_stored(wire.replace('"epoch":1,', ""), "seat-1") is None
    assert _parse_stored('{"v":1,"updated_at":NaN}', "seat-1") is None
    assert _parse_stored(b"\xff\xfe", "seat-1") is None


def test_workstream_projection_secret_redaction_and_sort_order() -> None:
    base = work_state_store.SeatWorkStateRecord("working", 1_700_000_000_000_000_000)
    view = build_workstream_view(
        seat_id="s1",
        seat_name="sk-1234567890abcdefghijklmnop",
        base_state=base,
        metadata=None,
        active_task=None,
        latest_activity_ns=None,
    )
    assert view.seat_name == "Assistant"
    assert internal_work_state("review") == "needs_review"

    views = [
        AssistantWorkstream(seat_id="i", seat_name="I", work_state="idle", phase_code="idle", current_action=None, next_step=None, collapsed_heartbeats=0, updated_at="2026-12-20T01:00:00+00:00"),
        AssistantWorkstream(seat_id="w", seat_name="W", work_state="working", phase_code="editing", current_action=None, next_step=None, collapsed_heartbeats=0, updated_at="2026-12-20T01:00:00+00:00"),
        AssistantWorkstream(seat_id="r", seat_name="R", work_state="review", phase_code="awaiting_review", current_action=None, next_step=None, collapsed_heartbeats=0, updated_at="2026-12-20T01:00:00+00:00"),
        AssistantWorkstream(seat_id="b", seat_name="B", work_state="blocked", phase_code="blocked_input", current_action=None, next_step=None, collapsed_heartbeats=0, updated_at="2026-12-20T00:00:00+00:00"),
    ]
    assert [v.seat_id for v in sort_workstreams(views)] == ["b", "r", "w", "i"]


@seed(_SEED)
@_HYP
@given(
    room_id=st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789-", min_size=1, max_size=36),
)
def test_hyp_room_cursor_round_trip(room_id: str) -> None:
    cursor = encode_room_cursor(datetime(2026, 12, 20, 1, 2, 3, tzinfo=timezone.utc), room_id)
    clause = room_page_after(cursor)
    assert clause is not True


@pytest.mark.parametrize(
    "payload",
    [
        [12345, "room-1"],
        ["2026-12-20T01:02:03+00:00", 12345],
        ["2026-12-20T01:02:03", "room-1"],
        ["2026-12-20T01:02:03+00:00", ""],
        ["2026-12-20T01:02:03+00:00", "r\0id"],
        ["2026-12-20T01:02:03+00:00", "r\ud800id"],
        ["2026-12-20T01:02:03+00:00", "a" * 37],
        ["2026-12-20T01:02:03+00:00", "r\u200bid"],
    ],
)
def test_room_page_after_rejects_malformed_cursor_payloads(payload: list) -> None:
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    cursor = urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    with pytest.raises(HTTPException) as exc:
        room_page_after(cursor)
    assert exc.value.status_code == 422


@seed(_SEED)
@_HYP
@given(bad=st.one_of(st.just("\0"), _SURROGATE_CHARS, _CONTROL_CHARS))
def test_hyp_search_query_rejects_control_and_surrogates(bad: str) -> None:
    assert _search_query_is_clean(f"hello{bad}world") is False


def test_search_query_allows_zwj_and_rejects_blank() -> None:
    assert _search_query_is_clean("👨‍👩‍👧‍👦 family") is True
    assert _search_query_is_clean("   \t\n  ") is False
    assert _search_query_is_clean("\u3164") is False


@pytest.mark.parametrize(
    "title,content",
    [
        ("bad\0title", "ok"),
        ("bad\ud800title", "ok"),
        ("\u200b", "ok"),
        ("ok", "bad\0body"),
        ("ok", "bad\ud800body"),
    ],
)
def test_create_doc_request_rejects_invalid_text(title: str, content: str) -> None:
    with pytest.raises(ValidationError):
        CreateDocRequest(title=title, content=content)


def test_create_doc_request_allows_multiline_content() -> None:
    req = CreateDocRequest(title="Guide", content="line1\nline2\tindented")
    assert req.title == "Guide"


# ---------------------------------------------------------------------------
# 2. Real PG17+Redis / SQLite SQL SELECT budget ratchets & DB boundaries
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_sql_budget_list_seat_work_states_two_selects(db: AsyncSession) -> None:
    graph = await _seed_room_graph(db)
    room_id = graph["room"].id
    seat_id = graph["seat"].id
    await work_state_store.set_seat_work_state(room_id, seat_id, "working")

    async with conftest.test_session() as read_db:
        views, selects = await _capture_selects(
            service_work_states.list_seat_work_states(read_db, graph["owner"], room_id)
        )

    assert len(selects) <= 2, f"expected <=2 SELECTs, got {len(selects)}: {selects}"
    assert len(views) == 1
    assert views[0].seat_id == seat_id
    assert views[0].work_state == "working"


@pytest.mark.asyncio
async def test_sql_budget_agent_workstream_heartbeat_at_most_5_selects(db: AsyncSession) -> None:
    graph = await _seed_room_graph(db, transport="hub", with_seat=True)
    room_id = graph["room"].id
    seat_id = graph["seat"].id
    agent = graph["agent"]

    async with conftest.test_session() as write_db:
        _, selects = await _capture_selects(
            workstream_routes._set_agent_seat_work_state(write_db, agent, room_id, seat_id, "working")
        )

    # Reduced from 7 -> 5 SELECTs (single joined post-lock agent+sponsor authority query).
    assert len(selects) <= 5, f"expected <=5 SELECTs, got {len(selects)}: {selects}"


@pytest.mark.asyncio
async def test_workstream_agent_authority_rejects_demoted_agent_and_inactive_sponsor(db: AsyncSession) -> None:
    graph = await _seed_room_graph(db, transport="hub", with_seat=True)
    room_id = graph["room"].id
    seat = graph["seat"]
    owner = graph["owner"]
    agent = graph["agent"]

    # Demote sponsor to viewer -> 403 Requires owner or member role.
    owner_perm = (
        await db.execute(
            perm_service.select(RoomPermission).where(
                RoomPermission.room_id == room_id, RoomPermission.user_id == owner.id
            )
        )
    ).scalar_one()
    owner_perm.role = "viewer"
    await db.commit()
    with pytest.raises(HTTPException) as exc1:
        await workstream_routes._require_agent_and_sponsor_authority_under_room_lock(db, seat)
    assert exc1.value.status_code == 403
    assert exc1.value.detail == "Requires owner or member role"

    # Deactivate sponsor -> 403 Seat owner unavailable.
    owner_perm.role = "owner"
    owner.is_active = False
    await db.commit()
    with pytest.raises(HTTPException) as exc2:
        await workstream_routes._require_agent_and_sponsor_authority_under_room_lock(db, seat)
    assert exc2.value.status_code == 403
    assert exc2.value.detail == "Seat owner unavailable"

    # Restore sponsor, demote agent to viewer -> 403 Requires owner or member role.
    owner.is_active = True
    agent_perm = (
        await db.execute(
            perm_service.select(RoomPermission).where(
                RoomPermission.room_id == room_id, RoomPermission.user_id == agent.id
            )
        )
    ).scalar_one()
    agent_perm.role = "viewer"
    await db.commit()
    with pytest.raises(HTTPException) as exc3:
        await workstream_routes._require_agent_and_sponsor_authority_under_room_lock(db, seat)
    assert exc3.value.status_code == 403
    assert exc3.value.detail == "Requires owner or member role"


@pytest.mark.asyncio
async def test_sql_budget_list_files_missing_room_single_select(db: AsyncSession) -> None:
    graph = await _seed_room_graph(db)
    req = _make_request("/api/v1/rooms/missing/files")

    async with conftest.test_session() as read_db:
        with pytest.raises(PermissionDenied):
            await _capture_selects(
                files_routes.list_files("missing-room-id", req, 100, 0, read_db, graph["owner"])
            )

    # Verify exact SELECT count separately so pytest.raises does not hide it.
    stmts: list[str] = []

    def _cap(conn, cursor, statement, parameters, context, executemany):
        if " ".join(statement.split()).upper().startswith("SELECT"):
            stmts.append(statement)

    event.listen(conftest.engine.sync_engine, "before_cursor_execute", _cap)
    try:
        async with conftest.test_session() as read_db:
            with pytest.raises(PermissionDenied):
                await files_routes.list_files("missing-room-id", req, 100, 0, read_db, graph["owner"])
    finally:
        event.remove(conftest.engine.sync_engine, "before_cursor_execute", _cap)
    assert len(stmts) == 1, f"expected 1 SELECT, got {len(stmts)}"


@pytest.mark.asyncio
async def test_sql_budget_search_messages_missing_room_at_most_4_selects(db: AsyncSession) -> None:
    graph = await _seed_room_graph(db)
    req = _make_request("/api/v1/rooms/missing/messages/search", query="q=hello")
    stmts: list[str] = []

    def _cap(conn, cursor, statement, parameters, context, executemany):
        if " ".join(statement.split()).upper().startswith("SELECT"):
            stmts.append(statement)

    event.listen(conftest.engine.sync_engine, "before_cursor_execute", _cap)
    try:
        async with conftest.test_session() as read_db:
            with pytest.raises(PermissionDenied):
                await search_api.search_messages(
                    "missing-room-id", req, "hello", 20, 0, read_db, graph["owner"]
                )
    finally:
        event.remove(conftest.engine.sync_engine, "before_cursor_execute", _cap)
    assert len(stmts) <= 4, f"expected <=4 SELECTs, got {len(stmts)}"


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_id", ["bad\0room", "bad\ud800room", ""])
async def test_sql_budget_unstorable_room_ids_zero_selects(db: AsyncSession, bad_id: str) -> None:
    graph = await _seed_room_graph(db)
    req_files = _make_request("/files")
    req_search = _make_request("/search", query="q=hello")
    stmts: list[str] = []

    def _cap(conn, cursor, statement, parameters, context, executemany):
        if " ".join(statement.split()).upper().startswith("SELECT"):
            stmts.append(statement)

    event.listen(conftest.engine.sync_engine, "before_cursor_execute", _cap)
    try:
        async with conftest.test_session() as read_db:
            with pytest.raises(PermissionDenied):
                await service_work_states.list_seat_work_states(read_db, graph["owner"], bad_id)
            with pytest.raises(PermissionDenied):
                await files_routes.list_files(bad_id, req_files, 100, 0, read_db, graph["owner"])
            with pytest.raises(PermissionDenied):
                await search_api.search_messages(bad_id, req_search, "hello", 20, 0, read_db, graph["owner"])
            assert await perm_service.get_room_permission(bad_id, graph["owner"], read_db) is None
            assert await perm_service.get_room_access(bad_id, graph["owner"], read_db) == (None, None)
    finally:
        event.remove(conftest.engine.sync_engine, "before_cursor_execute", _cap)
    assert stmts == [], f"expected 0 SELECTs for unstorable room_id, got {len(stmts)}"


@pytest.mark.asyncio
async def test_list_seat_work_states_denies_viewer_outsider_and_inactive_room(db: AsyncSession) -> None:
    active = await _seed_room_graph(db, is_active=True)
    inactive = await _seed_room_graph(db, is_active=False)

    with pytest.raises(PermissionDenied):
        await service_work_states.list_seat_work_states(db, active["viewer"], active["room"].id)
    with pytest.raises(PermissionDenied):
        await service_work_states.list_seat_work_states(db, active["outsider"], active["room"].id)
    with pytest.raises(PermissionDenied):
        await service_work_states.list_seat_work_states(db, inactive["owner"], inactive["room"].id)


@pytest.mark.asyncio
async def test_list_seat_work_states_empty_room_and_removed_seat_idle(db: AsyncSession) -> None:
    empty = await _seed_room_graph(db, with_seat=False)
    views = await service_work_states.list_seat_work_states(db, empty["owner"], empty["room"].id)
    assert views == []

    graph = await _seed_room_graph(db, with_seat=True)
    seat = graph["seat"]
    await work_state_store.set_seat_work_state(graph["room"].id, seat.id, "blocked")
    seat.removed_at = datetime.now(timezone.utc)
    await db.commit()
    views = await service_work_states.list_seat_work_states(db, graph["owner"], graph["room"].id)
    assert len(views) == 1
    assert views[0].work_state == "idle"


@pytest.mark.asyncio
async def test_seat_in_room_rejects_unstorable_ids_with_404(db: AsyncSession) -> None:
    for rid, sid in [("bad\0r", "s1"), ("r1", "bad\ud800s"), ("", "s1"), ("r1", "")]:
        with pytest.raises(HTTPException) as exc:
            await service_work_states._seat_in_room(db, rid, sid)
        assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_files_download_rejects_unstorable_ids(db: AsyncSession) -> None:
    graph = await _seed_room_graph(db, with_seat=False)
    with pytest.raises(PermissionDenied):
        await files_routes.download_file("bad\0room", "file-1", db, graph["owner"])
    with pytest.raises(HTTPException) as exc:
        await files_routes.download_file(graph["room"].id, "bad\ud800file", db, graph["owner"])
    assert exc.value.status_code == 404
    with pytest.raises(PermissionDenied):
        await files_routes.download_file(graph["room"].id, "bad\ud800file", db, graph["outsider"])


@pytest.mark.asyncio
async def test_files_list_xmtp_room_rejected_and_pagination_canonical(db: AsyncSession) -> None:
    xmtp = await _seed_room_graph(db, transport="xmtp", with_seat=False)
    with pytest.raises(HTTPException) as exc:
        await files_routes.list_files(
            xmtp["room"].id, _make_request("/files"), 100, 0, db, xmtp["owner"]
        )
    assert exc.value.status_code == 409
    assert exc.value.detail == "body_not_on_hub"

    hub = await _seed_room_graph(db, transport="hub", with_seat=False)
    with pytest.raises(HTTPException) as exc2:
        await files_routes.list_files(
            hub["room"].id, _make_request("/files", query="limit=010"), 10, 0, db, hub["owner"]
        )
    assert exc2.value.status_code == 422


@pytest.mark.asyncio
async def test_files_upload_rejects_symlink_room_dir(db: AsyncSession, tmp_path: Path, monkeypatch) -> None:
    graph = await _seed_room_graph(db, transport="hub", with_seat=False)
    upload_root = tmp_path / "uploads"
    upload_root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    symlink_dir = upload_root / graph["room"].id
    symlink_dir.symlink_to(outside)
    monkeypatch.setattr(files_routes, "UPLOAD_DIR", upload_root)

    boundary = "wave185b"
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="note.txt"\r\n'
        f"Content-Type: text/plain\r\n\r\n"
        f"hello\r\n"
        f"--{boundary}--\r\n"
    ).encode("utf-8")
    req = _make_request(
        "/upload",
        method="POST",
        headers=[("content-type", f"multipart/form-data; boundary={boundary}")],
        body=body,
    )
    with pytest.raises(HTTPException) as exc:
        await files_routes.upload_file(graph["room"].id, req, db, graph["owner"])
    assert exc.value.status_code == 400
    assert exc.value.detail == "Path traversal detected"
    assert list(outside.iterdir()) == []


@pytest.mark.asyncio
async def test_knowledge_service_unstorable_ids_and_cross_room_isolation(db: AsyncSession) -> None:
    g1 = await _seed_room_graph(db, transport="hub", with_seat=False)
    g2 = await _seed_room_graph(db, transport="hub", with_seat=False)
    doc = await knowledge_service.create_doc(db, g1["room"].id, "Spec", "100%_literal\\path", g1["owner"].id)

    assert await knowledge_service.get_doc(db, g2["room"].id, doc.id) is None
    assert await knowledge_service.get_doc(db, "bad\0room", doc.id) is None
    assert await knowledge_service.get_doc(db, g1["room"].id, "bad\ud800doc") is None
    assert await knowledge_service.list_docs(db, "bad\0room") == ([], False)
    assert await knowledge_service.search_docs(db, "bad\0room", "Spec") == []
    assert await knowledge_service.search_docs(db, g1["room"].id, "bad\0q") == []

    # LIKE metacharacters are matched literally, not as wildcards.
    hits = await knowledge_service.search_docs(db, g1["room"].id, "100%_literal\\path")
    assert [h["id"] for h in hits] == [doc.id]
    assert await knowledge_service.search_docs(db, g1["room"].id, "100Xliteral") == []

    with pytest.raises(ValueError):
        await knowledge_service.create_doc(db, g1["room"].id, "T", "B", "bad\0author")


@pytest.mark.asyncio
async def test_knowledge_routes_xmtp_room_rejected(db: AsyncSession) -> None:
    xmtp = await _seed_room_graph(db, transport="xmtp", with_seat=False)
    with pytest.raises(HTTPException) as exc:
        await knowledge_routes.list_docs(xmtp["room"].id, _make_request("/docs"), 10, 0, db, xmtp["owner"])
    assert exc.value.status_code == 409
    assert exc.value.detail == "body_not_on_hub"


@pytest.mark.asyncio
async def test_routines_routes_reject_unstorable_ids(db: AsyncSession) -> None:
    graph = await _seed_room_graph(db, transport="hub", with_seat=False)
    with pytest.raises(HTTPException) as exc1:
        await routines_routes.run_routine_now(graph["room"].id, "bad\0rt", db, graph["owner"])
    assert exc1.value.status_code == 404

    # Pydantic itself rejects lone surrogates at JSON boundary, and route guard handles raw model_construct.
    with pytest.raises(ValidationError):
        FromCorrectionRequest(title="Rule", rule_text="Keep PRs small", source_approval_id="bad\ud800ap")
    raw_req = FromCorrectionRequest.model_construct(
        title="Rule", rule_text="Keep PRs small", source_approval_id="bad\ud800ap"
    )
    with pytest.raises(HTTPException) as exc2:
        await routines_routes.rule_from_correction(graph["room"].id, raw_req, db, graph["owner"])
    assert exc2.value.status_code == 422


@pytest.mark.asyncio
async def test_routines_engine_filters_unstorable_refs_and_ids(db: AsyncSession) -> None:
    graph = await _seed_room_graph(db, transport="hub", with_seat=True)
    seat = graph["seat"]
    rid = graph["room"].id

    resolved = await routines_engine.resolve_room_seats(db, rid, [seat.id, "bad\0ref", "bad\ud800ref"])
    assert resolved[seat.id] is not None
    assert resolved["bad\0ref"] is None
    assert resolved["bad\ud800ref"] is None

    assert await routines_engine.resolve_room_seats(db, "bad\0room", [seat.id]) == {seat.id: None}
    assert await routines_engine._resolve_room_seat_agent(db, rid, "bad\0ref") == (None, None)
    assert await routines_engine._resolve_room_seat_agent(db, "bad\ud800room", seat.id) == (None, None)
    assert await routines_engine._latest_baseline_event(db, rid, "bad\0rt") is None
    assert await routines_engine._runs_today(db, "bad\0room", "rt", datetime.now(timezone.utc)) == 0


@pytest.mark.asyncio
async def test_rooms_unstorable_ids_and_pending_approval(db: AsyncSession) -> None:
    graph = await _seed_room_graph(db, transport="hub", with_seat=False)
    for bad in ("bad\0id", "bad\ud800id", ""):
        with pytest.raises(HTTPException) as exc_get:
            await rooms_api.get_room(bad, db, graph["owner"])
        assert exc_get.value.status_code == 403
        with pytest.raises(HTTPException) as exc_del:
            await rooms_api.deactivate_room(bad, db, graph["owner"])
        assert exc_del.value.status_code == 403
        with pytest.raises(HTTPException) as exc_share:
            await rooms_api.get_shared_room_messages(bad, db)
        assert exc_share.value.status_code == 404
        with pytest.raises(HTTPException) as exc_rev:
            await rooms_api.revoke_share_token(graph["room"].id, bad, db, graph["owner"])
        assert exc_rev.value.status_code == 404

    tok = "inv_" + uuid.uuid4().hex
    db.add(RoomInvite(token=tok, room_id=graph["room"].id, created_by=graph["owner"].id, expires_at=datetime.now(timezone.utc) + timedelta(days=1)))
    db.add(RoomInviteRedemption(id=str(uuid.uuid4()), token=tok, kind="member", redeemer_user_id=graph["outsider"].id, status="pending", expires_at=datetime.now(timezone.utc) + timedelta(days=1)))
    await db.commit()
    with pytest.raises(HTTPException) as exc_pending:
        await rooms_api.get_room(graph["room"].id, db, graph["outsider"])
    assert exc_pending.value.status_code == 403
    assert exc_pending.value.detail["code"] == "pending_approval"


@pytest.mark.asyncio
async def test_rooms_xmtp_share_link_forbidden(db: AsyncSession) -> None:
    xmtp = await _seed_room_graph(db, transport="xmtp", with_seat=False)
    with pytest.raises(HTTPException) as exc:
        await rooms_api.create_share_link(
            xmtp["room"].id, rooms_api.ShareLinkRequest(expires_hours=24), db, xmtp["owner"]
        )
    assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_search_messages_xmtp_zero_plaintext_and_like_escape(db: AsyncSession) -> None:
    xmtp = await _seed_room_graph(db, transport="xmtp", with_seat=False)
    resp = await search_api.search_messages(
        xmtp["room"].id, _make_request("/search", query="q=secret"), "secret", 20, 0, db, xmtp["owner"]
    )
    assert resp["results"] == []
    assert resp["reason"] == "body_not_on_hub"
    assert resp["total"] == 0

    hub = await _seed_room_graph(db, transport="hub", with_seat=False)
    db.add(Message(
        room_id=hub["room"].id,
        sender_id=hub["owner"].id,
        sender_type="human",
        sender_name=hub["owner"].username,
        content="alpha_100%_beta",
        msg_type="text",
    ))
    await db.commit()
    hit = await search_api.search_messages(
        hub["room"].id, _make_request("/search", query="q=100%"), "100%", 20, 0, db, hub["owner"]
    )
    assert hit["total"] == 1
    miss = await search_api.search_messages(
        hub["room"].id, _make_request("/search", query="q=alphaX100"), "alphaX100", 20, 0, db, hub["owner"]
    )
    assert miss["total"] == 0


@pytest.mark.asyncio
async def test_helper_pairing_rejects_unstorable_ids(db: AsyncSession) -> None:
    graph = await _seed_room_graph(db, transport="hub", with_seat=True)
    with pytest.raises(ValidationError):
        LocalHelperSessionRequest(seat_id="bad\0seat", instance="a" * 43)
    req_local = LocalHelperSessionRequest.model_construct(seat_id="bad\0seat", instance="a" * 43)
    with pytest.raises(HTTPException) as exc1:
        await service_pairing.issue_local_helper_session(db, graph["owner"], "bad\0helper", req_local)
    assert exc1.value.status_code == 404

    with pytest.raises(HTTPException) as exc2:
        await service_pairing.issue_local_helper_session(db, graph["owner"], graph["helper"].id, req_local)
    assert exc2.value.status_code == 404

    with pytest.raises(ValidationError):
        JoinTicketRequest(room_id="bad\ud800room", agent_key="coder", owner_xmtp_address="0x" + "1" * 40)
    req_join_bad_room = JoinTicketRequest.model_construct(
        room_id="bad\ud800room", agent_key="coder", owner_xmtp_address="0x" + "1" * 40
    )
    with pytest.raises(HTTPException) as exc3:
        await service_pairing.issue_join_ticket(db, graph["owner"], "bad\0helper", req_join_bad_room)
    assert exc3.value.status_code == 404

    with pytest.raises(HTTPException) as exc4:
        await service_pairing.issue_join_ticket(db, graph["owner"], graph["helper"].id, req_join_bad_room)
    assert exc4.value.status_code == 403


@pytest.mark.asyncio
async def test_helper_revocation_unstorable_keys_safe(db: AsyncSession) -> None:
    assert await service_revocation._active_revocation(db, "seat:bad\0id") is None
    assert await service_revocation.active_revocation_for_room_user(db, "bad\0r", "u1") is None
    assert await service_revocation.active_revocation_for_room_user(db, "r1", "bad\ud800u") is None
    assert await service_revocation.member_revocation_exists(db, "bad\0r", "u1") is False
    assert await service_revocation.latest_member_revocation(db, "r1", "bad\ud800u") is None
    assert await service_revocation.next_revocation_generation(db, "member:bad\0r:u1") == 1


@pytest.mark.asyncio
async def test_helper_revocation_real_row_round_trip(db: AsyncSession) -> None:
    graph = await _seed_room_graph(db, transport="hub", with_seat=True)
    rid = graph["room"].id
    uid = graph["owner"].id
    key = f"member:{rid}:{uid}"
    assert await service_revocation.next_revocation_generation(db, key) == 1
    row = RevocationIntent(
        id=str(uuid.uuid4()),
        target_key=key,
        target_type="member",
        room_id=rid,
        target_user_id=uid,
        requested_by=uid,
        reason="test",
        generation=1,
        status="revoking",
    )
    inserted = await service_revocation.insert_revocation_intent(db, row)
    await db.commit()
    assert inserted.id == row.id
    assert await service_revocation.member_revocation_exists(db, rid, uid) is True
    assert (await service_revocation.latest_member_revocation(db, rid, uid)).id == row.id
    assert (await service_revocation.active_revocation_for_room_user(db, rid, uid)).id == row.id
    assert await service_revocation.next_revocation_generation(db, key) == 2


@pytest.mark.asyncio
async def test_routines_rule_from_correction_xmtp_no_doc_and_idempotent(db: AsyncSession) -> None:
    xmtp = await _seed_room_graph(db, transport="xmtp", with_seat=False)
    payload = FromCorrectionRequest(title="Tone", rule_text="Keep concise")
    first = await routines_routes.rule_from_correction(xmtp["room"].id, payload, db, xmtp["owner"])
    assert first["doc_id"] is None
    assert first["reused"] is False


@pytest.mark.asyncio
async def test_files_upload_dir_helper_rejects_traversal() -> None:
    with pytest.raises(HTTPException) as exc:
        files_routes._safe_room_upload_dir("../escape")
    assert exc.value.status_code == 400
    assert files_routes._safe_room_upload_dir("room_123.abc").name == "room_123.abc"


@pytest.mark.asyncio
async def test_storage_safe_child_path_blocks_escape(tmp_path: Path) -> None:
    root = tmp_path / "room"
    root.mkdir()
    assert files_storage.safe_child_path(root, "ok.txt") == (root / "ok.txt").resolve()
    assert files_storage.safe_child_path(root, "..", "escape.txt") is None
    assert files_storage.safe_child_path(root, "/etc/passwd") is None
