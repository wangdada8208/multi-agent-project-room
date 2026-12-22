"""Model 41 — MCP closed errors, bounded room inbox ingestion, maintenance lanes, and room event backpressure.

Grounding (real source at origin/main 39e0b9f, anchored by formal/source_anchors.py):

- ``workers/xmtp-member/src/mcp.ts`` constructs one ``publicFailure`` closure per
  MCP server instance.  ``withRoom``, ``parlor_status``, and ``parlor_rooms``
  all route local exceptions through that closure.  The closure passes exactly
  seven public reasons through unchanged, audits the public reason, and folds
  every other local exception to ``local_operation_failed``.  The HTTP request
  path admits at most sixteen in-flight requests, increments ``inFlight``
  before running the request, and in the outer ``finally`` awaits
  ``mcp.close()`` inside its own catch/audit boundary before decrementing
  ``inFlight`` unconditionally.
- ``workers/xmtp-member/src/roomInbox.ts`` and ``trustFrame.ts`` bound stored
  message text at 16 KiB and stored metadata/message IDs at 256 bytes.
  ``boundedMessageId`` maps an overlong ID to one stable ``sha256:`` lowercase
  hex representation.  ``boundedRoomMessage`` is applied to live ``claim``,
  history ``restore``, decrypted v3 snapshots, v2 plaintext migration, legacy
  entries, and encrypted segment events.  ``asSyncCursor`` accepts only a
  1-to-32-digit ASCII ``sentAtNs`` and a non-empty message ID of at most 256
  bytes, otherwise raising ``corrupt_room_inbox``.
- ``workers/xmtp-member/src/runtime/maintenance.ts`` uses one
  ``running: Set<string>`` and ``runExclusive`` for four independent lanes:
  consent, ledger, room-settings, and revocations.  A lane already in the set
  is skipped; operation errors are isolated by ``catch`` and the lane is always
  deleted in ``finally``.
- ``workers/xmtp-member/src/runtime/roomEvents.ts`` validates
  ``maxPendingEvents`` as a safe integer in ``1..1024`` with default 64.  A
  FIFO queue admits at most that many pending events while one active event is
  processed.  Overflow is fail-closed: new events are dropped and only
  structured, body-free counts are logged.  ``inbound()`` loops until the active
  promise and accepted pending queue are both empty.

Finite scope and honesty boundary: the MCP machine checks a finite corpus of
all seven whitelist reasons and representative room-plaintext, key-material,
and database-path local failures at each of the three anchored boundaries.  It
uses a count-based interleaving of eighteen request attempts against the
sixteen-slot cap, with successful and failing close outcomes; it does not
model Node's HTTP parser or the MCP SDK byte-for-byte.  The inbox machine
checks exact-cap, over-cap, short, and multibyte finite fixtures across every
anchored ingestion route.  SHA-256 collision resistance is assumed, Unicode is
represented by boundary-crossing fixtures rather than enumerated exhaustively,
and ciphertext authentication is the already-proved model16 boundary; this
machine starts at post-decryption validated JSON.  The maintenance machine uses
two timer ticks with a slow consent lane and one ledger error, which is the
overlap/recovery case.  The event machine uses the production default cap 64
with 66 arrivals in a count-based interleaving; event payload bytes are outside
the scope because the anchored queue never logs or copies them.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, replace
from typing import Literal

from modelcheck import bfs_check

McpMutation = Literal[
    "none",
    "status-bypasses-public-failure",
    "rooms-bypasses-public-failure",
    "close-error-skips-inflight-decrement",
    "nonwhitelist-error-passthrough",
]
InboxMutation = Literal[
    "none",
    "text-cap-removed",
    "inconsistent-id-reduction",
    "cursor-validation-removed",
    "load-normalization-removed",
]
RuntimeMutation = Literal[
    "none",
    "lane-guard-removed",
    "lane-error-keeps-lock",
    "queue-cap-removed",
    "queue-limit-validation-removed",
    "inbound-returns-before-drain",
]

MCP_MODEL = "mcp-closed-error-boundary-and-inflight-cleanup"
INBOX_MODEL = "room-inbox-bounded-ingestion-and-cursor-validation"
RUNTIME_MODEL = "maintenance-four-lane-singleflight-and-bounded-room-event-queue"

MCP_INFLIGHT_CAP = 16
MCP_REQUEST_ATTEMPTS = 18
MAX_STORED_TEXT_BYTES = 16 * 1024
MAX_STORED_FIELD_BYTES = 256
MAX_STORED_ID_BYTES = 256
TRUNCATED_MARKER = " [truncated]"
PUBLIC_REASONS = (
    "invalid_cursor",
    "peek_cannot_ack",
    "wait_cancelled",
    "send_rejected",
    "capability_denied:watch",
    "approval_required",
    "room_unavailable",
)


# ── Machine 1: closed MCP error boundary and in-flight cleanup ──────────────


@dataclass(frozen=True)
class McpErrorFixture:
    entrypoint: str  # withRoom / parlor_status / parlor_rooms
    error_kind: str
    raw_message: str
    secret: bool


SECRET_MESSAGES = {
    "room-plaintext": "room plaintext reached the local exception message",
    "key-material": "xmtp key material reached the local exception message",
    "database-path": "/home/user/parlor/state.sqlite reached the local exception message",
}


def _mcp_error_fixtures() -> dict[str, McpErrorFixture]:
    fixtures: dict[str, McpErrorFixture] = {}
    for entrypoint in ("withRoom", "parlor_status", "parlor_rooms"):
        for reason in PUBLIC_REASONS:
            fixtures[f"{entrypoint}:public:{reason}"] = McpErrorFixture(entrypoint, reason, reason, False)
        for kind, message in SECRET_MESSAGES.items():
            fixtures[f"{entrypoint}:secret:{kind}"] = McpErrorFixture(entrypoint, kind, message, True)
    return fixtures


MCP_ERROR_FIXTURES = _mcp_error_fixtures()


@dataclass(frozen=True)
class McpErrorState:
    kind: str
    scenario: str
    terminal: bool = False
    surfaced_reason: str = ""
    audit_events: tuple[str, ...] = ()
    raw_message_crossed: bool = False


@dataclass(frozen=True)
class McpInflightState:
    kind: str
    attempts: int = 0
    admitted: int = 0
    rejected: int = 0
    running: int = 0
    counter: int = 0
    completed: int = 0
    finally_runs: int = 0
    close_failures: int = 0
    close_failure_audits: int = 0
    missing_decrements: int = 0
    probe_status: str = "not-started"  # not-started / running / complete / rejected
    terminal: bool = False


MCP_INITIAL = tuple(McpErrorState(kind="error", scenario=scenario) for scenario in MCP_ERROR_FIXTURES) + (
    McpInflightState(kind="inflight"),
)


def _mcp_error_successors(state: McpErrorState, mutation: McpMutation):
    if state.terminal:
        return []
    fixture = MCP_ERROR_FIXTURES[state.scenario]
    correct_reason = fixture.error_kind if fixture.error_kind in PUBLIC_REASONS else "local_operation_failed"
    bypass = (
        (mutation == "status-bypasses-public-failure" and fixture.entrypoint == "parlor_status")
        or (mutation == "rooms-bypasses-public-failure" and fixture.entrypoint == "parlor_rooms")
        or (mutation == "nonwhitelist-error-passthrough" and fixture.secret)
    )
    if bypass:
        surfaced = fixture.raw_message
        audit: tuple[str, ...] = ()
        action = f"mutation: {fixture.entrypoint} bypasses publicFailure and returns the raw local exception"
    else:
        surfaced = correct_reason
        audit = (correct_reason,)
        action = f"{fixture.entrypoint} routes the local exception through publicFailure"
    nxt = replace(
        state,
        terminal=True,
        surfaced_reason=surfaced,
        audit_events=audit,
        raw_message_crossed=bypass and fixture.secret,
    )
    return [(action, nxt)]


def _complete_inflight_request(state: McpInflightState, mutation: McpMutation, close_error: bool) -> McpInflightState:
    probe = state.probe_status == "running"
    decrement_missing = close_error and mutation == "close-error-skips-inflight-decrement"
    return replace(
        state,
        running=state.running - 1,
        counter=state.counter if decrement_missing else state.counter - 1,
        completed=state.completed + 1,
        finally_runs=state.finally_runs + 1,
        close_failures=state.close_failures + (1 if close_error else 0),
        close_failure_audits=state.close_failure_audits + (1 if close_error else 0),
        missing_decrements=state.missing_decrements + (1 if decrement_missing else 0),
        probe_status="complete" if probe else state.probe_status,
        terminal=probe,
    )


def _mcp_inflight_successors(state: McpInflightState, mutation: McpMutation):
    if state.terminal:
        return []
    out = []
    if state.attempts < MCP_REQUEST_ATTEMPTS:
        if state.counter < MCP_INFLIGHT_CAP:
            nxt = replace(
                state,
                attempts=state.attempts + 1,
                admitted=state.admitted + 1,
                running=state.running + 1,
                counter=state.counter + 1,
            )
            out.append(("admit an authenticated MCP request while fewer than sixteen are in flight", nxt))
        else:
            nxt = replace(state, attempts=state.attempts + 1, rejected=state.rejected + 1)
            out.append(("reject a request with 503 because sixteen requests are already in flight", nxt))

    if state.running > 0:
        probe = state.probe_status == "running"
        for close_error in (False, True):
            nxt = _complete_inflight_request(state, mutation, close_error)
            if close_error:
                action = "mcp.close throws; the catch audits mcp_close_failed and the outer finally decrements inFlight"
                if mutation == "close-error-skips-inflight-decrement":
                    action = "mutation: a throwing mcp.close skips the outer inFlight decrement"
            elif probe:
                action = "the post-drain probe request completes through the same finally cleanup"
            else:
                action = "the request finally closes its MCP instance and decrements inFlight"
            out.append((action, nxt))

    if state.attempts == MCP_REQUEST_ATTEMPTS and state.running == 0 and state.probe_status == "not-started":
        if state.counter < MCP_INFLIGHT_CAP:
            nxt = replace(
                state,
                admitted=state.admitted + 1,
                running=1,
                counter=state.counter + 1,
                probe_status="running",
            )
            out.append(("after the mixed batch drains, admit a fresh legal probe request", nxt))
        else:
            nxt = replace(state, probe_status="rejected", terminal=True)
            out.append(("the post-drain probe is rejected because inFlight slots were leaked", nxt))
    return out


def _mcp_successors(state, mutation: McpMutation):
    if isinstance(state, McpErrorState):
        return _mcp_error_successors(state, mutation)
    return _mcp_inflight_successors(state, mutation)


def fmt_mcp(state) -> str:
    if isinstance(state, McpErrorState):
        fixture = MCP_ERROR_FIXTURES[state.scenario]
        return (
            f"mcpError={state.scenario}, entrypoint={fixture.entrypoint}, terminal={state.terminal}, "
            f"surfaced={state.surfaced_reason or '-'}, audit={list(state.audit_events)!r}, "
            f"rawCrossed={state.raw_message_crossed}"
        )
    return (
        f"inflight attempts={state.attempts}, admitted={state.admitted}, rejected={state.rejected}, "
        f"running={state.running}, counter={state.counter}, completed={state.completed}, "
        f"finally={state.finally_runs}, closeFailures={state.close_failures}, "
        f"closeAudits={state.close_failure_audits}, missingDecrements={state.missing_decrements}, "
        f"probe={state.probe_status}, terminal={state.terminal}"
    )


def secret_local_errors_never_cross_any_mcp_boundary(state) -> bool:
    if not isinstance(state, McpErrorState) or not state.terminal:
        return True
    fixture = MCP_ERROR_FIXTURES[state.scenario]
    return not fixture.secret or not state.raw_message_crossed


def secret_local_errors_collapse_exactly_to_local_operation_failed(state) -> bool:
    if not isinstance(state, McpErrorState) or not state.terminal:
        return True
    fixture = MCP_ERROR_FIXTURES[state.scenario]
    return not fixture.secret or state.surfaced_reason == "local_operation_failed"


def all_seven_public_whitelist_reasons_pass_through_unchanged(state) -> bool:
    if not isinstance(state, McpErrorState) or not state.terminal:
        return True
    fixture = MCP_ERROR_FIXTURES[state.scenario]
    if fixture.secret or fixture.error_kind not in PUBLIC_REASONS:
        return True
    return state.surfaced_reason == fixture.error_kind


def every_mapped_tool_failure_audits_exactly_the_public_reason(state) -> bool:
    if not isinstance(state, McpErrorState) or not state.terminal:
        return True
    return state.audit_events == (state.surfaced_reason,)


def close_failure_is_audited_and_never_skips_the_inflight_decrement(state) -> bool:
    if not isinstance(state, McpInflightState):
        return True
    return (
        state.close_failure_audits == state.close_failures
        and state.missing_decrements == 0
        and state.finally_runs == state.completed
    )


def inflight_counter_is_bounded_and_exactly_tracks_live_requests(state) -> bool:
    if not isinstance(state, McpInflightState):
        return True
    return 0 <= state.counter <= MCP_INFLIGHT_CAP and state.counter == state.running


def drained_close_outcomes_do_not_starve_a_fresh_legal_request(state) -> bool:
    if not isinstance(state, McpInflightState) or not state.terminal:
        return True
    return (
        state.probe_status == "complete"
        and state.running == 0
        and state.counter == 0
        and state.rejected <= MCP_REQUEST_ATTEMPTS - MCP_INFLIGHT_CAP
    )


def _mcp_check(invariant: str, predicate, mutation: McpMutation = "none"):
    return bfs_check(
        model=MCP_MODEL,
        invariant=invariant,
        initial=MCP_INITIAL,
        successors=lambda state: _mcp_successors(state, mutation),
        holds=predicate,
    )


# ── Machine 2: bounded room-inbox ingestion and sync-cursor validation ──────


def utf8_len(value: str) -> int:
    return len(value.encode("utf-8"))


def utf8_prefix(value: str, max_bytes: int) -> tuple[str, bool]:
    used = 0
    end = 0
    for char in value:
        width = utf8_len(char)
        if used + width > max_bytes:
            return value[:end], True
        used += width
        end += 1
    return value, False


def bounded_utf8(value: str, max_bytes: int) -> str:
    exact, truncated = utf8_prefix(value, max_bytes)
    if not truncated:
        return exact
    shortened = utf8_prefix(value, max(0, max_bytes - len(TRUNCATED_MARKER)))[0]
    return f"{shortened}{TRUNCATED_MARKER}"


def prefix_boundary_ok(original: str, output: str, max_bytes: int) -> bool:
    if utf8_len(original) <= max_bytes:
        return output == original
    if not output.endswith(TRUNCATED_MARKER):
        return False
    prefix = output[: -len(TRUNCATED_MARKER)]
    return original.startswith(prefix) and utf8_len(prefix) <= max_bytes - len(TRUNCATED_MARKER)


def bounded_message_id(value: str) -> str:
    if utf8_len(value) <= MAX_STORED_ID_BYTES:
        return value
    return "sha256:" + hashlib.sha256(value.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class RoomMessageFixture:
    route: str
    message_id: str
    text: str
    sender: str
    seat: str | None
    room_id: str
    sent_at: str
    verified_owner: str | None


@dataclass(frozen=True)
class NormalizedRoomMessage:
    message_id: str
    text: str
    sender: str
    seat: str | None
    room_id: str
    sent_at: str
    verified_owner: str | None


TEXT_CROSSING = "x" * (MAX_STORED_TEXT_BYTES - len(TRUNCATED_MARKER) - 1) + "界" + "y" * 256
FIELD_CROSSING = "s" * (MAX_STORED_FIELD_BYTES - len(TRUNCATED_MARKER) - 1) + "界" + "z" * 64
LONG_ID = "room-message-" + "i" * 300 + "界"
EXACT_TEXT = "x" * MAX_STORED_TEXT_BYTES
EXACT_FIELD = "f" * MAX_STORED_FIELD_BYTES
EXACT_ID = "i" * MAX_STORED_ID_BYTES


def _overlong_message(route: str) -> RoomMessageFixture:
    return RoomMessageFixture(
        route=route,
        message_id=LONG_ID,
        text=TEXT_CROSSING,
        sender=FIELD_CROSSING,
        seat=FIELD_CROSSING,
        room_id=FIELD_CROSSING,
        sent_at=FIELD_CROSSING,
        verified_owner=FIELD_CROSSING,
    )


INGRESS_FIXTURES = {
    "claim-overlong-multibyte": _overlong_message("claim"),
    "restore-overlong-multibyte": _overlong_message("restore"),
    "encrypted-snapshot-overlong": _overlong_message("encrypted-snapshot"),
    "plaintext-v2-snapshot-overlong": _overlong_message("plaintext-v2-snapshot"),
    "legacy-snapshot-overlong": _overlong_message("legacy-snapshot"),
    "segment-event-overlong": _overlong_message("segment-event"),
    "claim-exact-boundaries": RoomMessageFixture(
        "claim", EXACT_ID, EXACT_TEXT, EXACT_FIELD, EXACT_FIELD, EXACT_FIELD, EXACT_FIELD, EXACT_FIELD
    ),
    "restore-short-positive": RoomMessageFixture(
        "restore", "short-id", "hello 世界", "sender", "seat", "room-1", "2026-12-07T00:00:00.000Z", "owner"
    ),
}
LOADING_ROUTES = {"encrypted-snapshot", "plaintext-v2-snapshot", "legacy-snapshot", "segment-event"}


@dataclass(frozen=True)
class IngestState:
    kind: str
    scenario: str
    terminal: bool = False
    text_bytes: int = 0
    metadata_max_bytes: int = 0
    id_bytes: int = 0
    id_output: str = ""
    boundary_prefix_ok: bool = True
    text_exact_preserved: bool = True
    metadata_exact_preserved: bool = True


@dataclass(frozen=True)
class DedupeState:
    kind: str
    first_op: str
    second_op: str
    step: int = 0
    ids: tuple[str, ...] = ()
    message_records: int = 0
    duplicate_enqueues: int = 0
    terminal: bool = False


@dataclass(frozen=True)
class CursorFixture:
    sent_at_ns: str
    message_id: str
    valid: bool


@dataclass(frozen=True)
class CursorState:
    kind: str
    scenario: str
    terminal: bool = False
    accepted: bool = False
    error: str = ""
    cursor: tuple[str, str] | None = None


def _bounded_room_message(fixture: RoomMessageFixture, mutation: InboxMutation) -> NormalizedRoomMessage:
    skip_loading_normalization = mutation == "load-normalization-removed" and fixture.route in LOADING_ROUTES
    if skip_loading_normalization:
        return NormalizedRoomMessage(
            fixture.message_id,
            fixture.text,
            fixture.sender,
            fixture.seat,
            fixture.room_id,
            fixture.sent_at,
            fixture.verified_owner,
        )
    text = fixture.text if mutation == "text-cap-removed" else bounded_utf8(fixture.text, MAX_STORED_TEXT_BYTES)

    def field(value: str | None) -> str | None:
        if value is None:
            return None
        return bounded_utf8(value, MAX_STORED_FIELD_BYTES)

    return NormalizedRoomMessage(
        message_id=bounded_message_id(fixture.message_id),
        text=text,
        sender=field(fixture.sender),
        seat=field(fixture.seat),
        room_id=field(fixture.room_id),
        sent_at=field(fixture.sent_at),
        verified_owner=field(fixture.verified_owner),
    )


def _field_pair_sizes(message: NormalizedRoomMessage) -> tuple[int, ...]:
    values = [message.sender, message.room_id, message.sent_at]
    if message.seat is not None:
        values.append(message.seat)
    if message.verified_owner is not None:
        values.append(message.verified_owner)
    return tuple(utf8_len(value) for value in values if value is not None)


def _ingest_successors(state: IngestState, mutation: InboxMutation):
    if state.terminal:
        return []
    fixture = INGRESS_FIXTURES[state.scenario]
    normalized = _bounded_room_message(fixture, mutation)
    boundary_ok = prefix_boundary_ok(fixture.text, normalized.text, MAX_STORED_TEXT_BYTES)
    for original, output in (
        (fixture.sender, normalized.sender),
        (fixture.seat, normalized.seat),
        (fixture.room_id, normalized.room_id),
        (fixture.sent_at, normalized.sent_at),
        (fixture.verified_owner, normalized.verified_owner),
    ):
        if original is not None and output is not None:
            boundary_ok = boundary_ok and prefix_boundary_ok(original, output, MAX_STORED_FIELD_BYTES)

    raw_fields = [fixture.sender, fixture.room_id, fixture.sent_at]
    if fixture.seat is not None:
        raw_fields.append(fixture.seat)
    if fixture.verified_owner is not None:
        raw_fields.append(fixture.verified_owner)
    raw_exact = all(utf8_len(value) <= MAX_STORED_FIELD_BYTES for value in raw_fields)
    normalized_fields_exact = (
        normalized.sender == fixture.sender
        and normalized.seat == fixture.seat
        and normalized.room_id == fixture.room_id
        and normalized.sent_at == fixture.sent_at
        and normalized.verified_owner == fixture.verified_owner
    )
    action = f"{fixture.route} normalizes the message through boundedRoomMessage before it enters memory or ciphertext"
    if mutation == "text-cap-removed":
        action = "mutation: the 16 KiB stored-text cap is removed"
    elif mutation == "load-normalization-removed" and fixture.route in LOADING_ROUTES:
        action = f"mutation: {fixture.route} loading skips boundedRoomMessage normalization"
    nxt = replace(
        state,
        terminal=True,
        text_bytes=utf8_len(normalized.text),
        metadata_max_bytes=max(_field_pair_sizes(normalized)),
        id_bytes=utf8_len(normalized.message_id),
        id_output=normalized.message_id,
        boundary_prefix_ok=boundary_ok,
        text_exact_preserved=(utf8_len(fixture.text) > MAX_STORED_TEXT_BYTES or normalized.text == fixture.text),
        metadata_exact_preserved=(not raw_exact or normalized_fields_exact),
    )
    return [(action, nxt)]


DEDUPE_RAW_ID = "same-overlong-id-" + "d" * 300
DEDUPE_PAIRS = (
    ("claim", "restore"),
    ("restore", "claim"),
    ("claim", "claim"),
    ("restore", "restore"),
)


def _dedupe_id(operation: str, mutation: InboxMutation) -> str:
    if mutation == "inconsistent-id-reduction" and operation == "restore":
        return DEDUPE_RAW_ID[:MAX_STORED_ID_BYTES]
    return bounded_message_id(DEDUPE_RAW_ID)


def _dedupe_successors(state: DedupeState, mutation: InboxMutation):
    if state.terminal or state.step >= 2:
        return []
    operation = state.first_op if state.step == 0 else state.second_op
    reduced = _dedupe_id(operation, mutation)
    already_present = reduced in state.ids
    duplicate_enqueue = state.step > 0 and not already_present
    action = f"{operation} reduces the same overlong raw ID through the stable storage ID boundary"
    if mutation == "inconsistent-id-reduction" and operation == "restore":
        action = "mutation: restore uses a different ID reduction from claim"
    nxt = replace(
        state,
        step=state.step + 1,
        ids=state.ids if already_present else state.ids + (reduced,),
        message_records=state.message_records + (0 if already_present else 1),
        duplicate_enqueues=state.duplicate_enqueues + (1 if duplicate_enqueue else 0),
        terminal=state.step == 1,
    )
    return [(action, nxt)]


CURSOR_FIXTURES = {
    "valid-minimum-boundary": CursorFixture("0", "m", True),
    "valid-maximum-boundary": CursorFixture("9" * 32, "m" * MAX_STORED_ID_BYTES, True),
    "invalid-non-digit-timestamp": CursorFixture("12x", "m", False),
    "invalid-33-digit-timestamp": CursorFixture("9" * 33, "m", False),
    "invalid-empty-message-id": CursorFixture("1", "", False),
    "invalid-overlong-message-id": CursorFixture("1", "m" * (MAX_STORED_ID_BYTES + 1), False),
}


def _ascii_digits_1_to_32(value: str) -> bool:
    return 1 <= len(value) <= 32 and all("0" <= char <= "9" for char in value)


def _cursor_successors(state: CursorState, mutation: InboxMutation):
    if state.terminal:
        return []
    fixture = CURSOR_FIXTURES[state.scenario]
    valid = (
        _ascii_digits_1_to_32(fixture.sent_at_ns)
        and bool(fixture.message_id)
        and utf8_len(fixture.message_id) <= MAX_STORED_ID_BYTES
    )
    if mutation == "cursor-validation-removed":
        valid = True
    action = "asSyncCursor validates digit length and message-ID byte bounds fail-closed"
    if mutation == "cursor-validation-removed":
        action = "mutation: asSyncCursor length and digit validation is removed"
    nxt = replace(
        state,
        terminal=True,
        accepted=valid,
        error="" if valid else "corrupt_room_inbox",
        cursor=(fixture.sent_at_ns, fixture.message_id) if valid else None,
    )
    return [(action, nxt)]


INBOX_INITIAL = tuple(
    IngestState(kind="ingest", scenario=scenario) for scenario in INGRESS_FIXTURES
) + tuple(
    DedupeState(kind="dedupe", first_op=first, second_op=second) for first, second in DEDUPE_PAIRS
) + tuple(
    CursorState(kind="cursor", scenario=scenario) for scenario in CURSOR_FIXTURES
)


def _inbox_successors(state, mutation: InboxMutation):
    if isinstance(state, IngestState):
        return _ingest_successors(state, mutation)
    if isinstance(state, DedupeState):
        return _dedupe_successors(state, mutation)
    return _cursor_successors(state, mutation)


def fmt_inbox(state) -> str:
    if isinstance(state, IngestState):
        return (
            f"ingest={state.scenario}, terminal={state.terminal}, textBytes={state.text_bytes}, "
            f"metadataMax={state.metadata_max_bytes}, idBytes={state.id_bytes}, id={state.id_output[:24]}..., "
            f"boundary={state.boundary_prefix_ok}"
        )
    if isinstance(state, DedupeState):
        return (
            f"dedupe={state.first_op}->{state.second_op}, step={state.step}, ids={len(state.ids)}, "
            f"records={state.message_records}, duplicateEnqueues={state.duplicate_enqueues}, terminal={state.terminal}"
        )
    return (
        f"cursor={state.scenario}, terminal={state.terminal}, accepted={state.accepted}, "
        f"error={state.error or '-'}, cursorStored={state.cursor is not None}"
    )


def stored_text_never_exceeds_16_kib_and_exact_cap_survives(state) -> bool:
    if not isinstance(state, IngestState) or not state.terminal:
        return True
    fixture = INGRESS_FIXTURES[state.scenario]
    if state.text_bytes > MAX_STORED_TEXT_BYTES:
        return False
    return utf8_len(fixture.text) > MAX_STORED_TEXT_BYTES or state.text_exact_preserved


def stored_metadata_never_exceeds_256_bytes_and_exact_cap_survives(state) -> bool:
    if not isinstance(state, IngestState) or not state.terminal:
        return True
    fixture = INGRESS_FIXTURES[state.scenario]
    if state.metadata_max_bytes > MAX_STORED_FIELD_BYTES:
        return False
    raw_fields = [fixture.sender, fixture.room_id, fixture.sent_at]
    if fixture.seat is not None:
        raw_fields.append(fixture.seat)
    if fixture.verified_owner is not None:
        raw_fields.append(fixture.verified_owner)
    if any(utf8_len(value) > MAX_STORED_FIELD_BYTES for value in raw_fields):
        return True
    return state.metadata_exact_preserved


def stored_message_ids_never_exceed_256_bytes(state) -> bool:
    if not isinstance(state, IngestState) or not state.terminal:
        return True
    return state.id_bytes <= MAX_STORED_ID_BYTES


def overlong_ids_use_stable_sha256_and_inbound_ids_stay_unchanged(state) -> bool:
    if not isinstance(state, IngestState) or not state.terminal:
        return True
    fixture = INGRESS_FIXTURES[state.scenario]
    expected = bounded_message_id(fixture.message_id)
    return state.id_output == expected


def claim_and_restore_dedupe_the_same_overlong_raw_id_idempotently(state) -> bool:
    if not isinstance(state, DedupeState) or not state.terminal:
        return True
    return state.message_records == 1 and len(set(state.ids)) == 1 and state.duplicate_enqueues == 0


def invalid_sync_cursors_fail_closed_with_corrupt_room_inbox(state) -> bool:
    if not isinstance(state, CursorState) or not state.terminal:
        return True
    fixture = CURSOR_FIXTURES[state.scenario]
    if fixture.valid:
        return True
    return not state.accepted and state.cursor is None and state.error == "corrupt_room_inbox"


def valid_boundary_sync_cursors_are_accepted_unchanged(state) -> bool:
    if not isinstance(state, CursorState) or not state.terminal:
        return True
    fixture = CURSOR_FIXTURES[state.scenario]
    if not fixture.valid:
        return True
    return state.accepted and state.error == "" and state.cursor == (fixture.sent_at_ns, fixture.message_id)


def _inbox_check(invariant: str, predicate, mutation: InboxMutation = "none"):
    return bfs_check(
        model=INBOX_MODEL,
        invariant=invariant,
        initial=INBOX_INITIAL,
        successors=lambda state: _inbox_successors(state, mutation),
        holds=predicate,
    )


# ── Machine 3: maintenance single-flight lanes and bounded room-event queue ─


LANES = ("consent", "ledger", "room-settings", "revocations")
CONSENT = 0
LEDGER = 1
INDEPENDENT_LANES = (LEDGER, 2, 3)
ALL_INDEPENDENT_MASK = (1 << LEDGER) | (1 << 2) | (1 << 3)


@dataclass(frozen=True)
class MaintenanceState:
    kind: str
    phase: str
    locks: tuple[bool, ...]
    active: tuple[int, ...]
    started: tuple[int, ...]
    completed: tuple[int, ...]
    errors: tuple[int, ...]
    independent_mask: int = 0
    consent_overlap_max: int = 1
    ledger_second_started: bool = False
    terminal: bool = False


def _lane_tuple(values: tuple, lane: int, value):
    items = list(values)
    items[lane] = value
    return tuple(items)


MAINTENANCE_INITIAL_STATE = MaintenanceState(
    kind="maintenance",
    phase="start",
    locks=(False, False, False, False),
    active=(0, 0, 0, 0),
    started=(0, 0, 0, 0),
    completed=(0, 0, 0, 0),
    errors=(0, 0, 0, 0),
)


def _maintenance_successors(state: MaintenanceState, mutation: RuntimeMutation):
    if state.terminal:
        return []

    if state.phase == "start":
        nxt = replace(
            state,
            phase="first-tick",
            locks=(True, True, True, True),
            active=(1, 1, 1, 1),
            started=(1, 1, 1, 1),
        )
        return [("the first maintenance tick starts consent ledger room-settings and revocations as four independent lanes", nxt)]

    if state.phase == "first-tick":
        out = []
        for lane in INDEPENDENT_LANES:
            if state.active[lane] <= 0 or state.completed[lane] != 0:
                continue
            is_error = lane == LEDGER
            release_lock = not (is_error and mutation == "lane-error-keeps-lock")
            action = f"the first {LANES[lane]} operation finishes while slow consent remains active"
            if is_error:
                action = "the first ledger operation raises; catch isolates it and finally releases the lane"
                if mutation == "lane-error-keeps-lock":
                    action = "mutation: the ledger error path keeps the lane in running forever"
            mask = state.independent_mask | ((1 << lane) if state.active[CONSENT] else 0)
            nxt = replace(
                state,
                active=_lane_tuple(state.active, lane, state.active[lane] - 1),
                completed=_lane_tuple(state.completed, lane, state.completed[lane] + 1),
                errors=_lane_tuple(state.errors, lane, state.errors[lane] + (1 if is_error else 0)),
                locks=_lane_tuple(state.locks, lane, False if release_lock else True),
                independent_mask=mask,
            )
            out.append((action, nxt))

        if all(state.completed[lane] >= 1 for lane in INDEPENDENT_LANES):
            active = list(state.active)
            started = list(state.started)
            locks = list(state.locks)
            overlap = state.consent_overlap_max
            ledger_second = state.ledger_second_started
            if mutation == "lane-guard-removed":
                active[CONSENT] += 1
                started[CONSENT] += 1
                overlap = max(overlap, active[CONSENT])
            for lane in INDEPENDENT_LANES:
                if not locks[lane]:
                    active[lane] += 1
                    started[lane] += 1
                    locks[lane] = True
                    if lane == LEDGER:
                        ledger_second = True
            nxt = replace(
                state,
                phase="second-tick",
                active=tuple(active),
                started=tuple(started),
                locks=tuple(locks),
                consent_overlap_max=overlap,
                ledger_second_started=ledger_second,
            )
            action = "the second timer tick skips in-flight lanes and retries lanes whose finally released them"
            if mutation == "lane-guard-removed":
                action = "mutation: the second tick ignores running.has(lane) and overlaps slow consent"
            elif mutation == "lane-error-keeps-lock":
                action = "mutation: the second tick cannot retry ledger because its error path never released running"
            out.append((action, nxt))
        return out

    if state.phase == "second-tick":
        out = []
        for lane in range(len(LANES)):
            if state.active[lane] <= 0:
                continue
            next_active = state.active[lane] - 1
            nxt = replace(
                state,
                active=_lane_tuple(state.active, lane, next_active),
                completed=_lane_tuple(state.completed, lane, state.completed[lane] + 1),
                locks=_lane_tuple(state.locks, lane, False if next_active == 0 else state.locks[lane]),
            )
            out.append((f"an active {LANES[lane]} maintenance instance finishes and its finally releases the lane", nxt))
        if all(count == 0 for count in state.active):
            out.append(("all maintenance work from both ticks has drained", replace(state, terminal=True)))
        return out

    return []


@dataclass(frozen=True)
class QueueLimitFixture:
    value: int | float
    safe_integer: bool
    valid: bool


@dataclass(frozen=True)
class QueueConfigState:
    kind: str
    scenario: str
    terminal: bool = False
    accepted: bool = False
    error: str = ""


QUEUE_LIMIT_FIXTURES = {
    "zero-rejected": QueueLimitFixture(0, True, False),
    "one-accepted": QueueLimitFixture(1, True, True),
    "default-64-accepted": QueueLimitFixture(64, True, True),
    "1024-accepted": QueueLimitFixture(1024, True, True),
    "1025-rejected": QueueLimitFixture(1025, True, False),
    "negative-rejected": QueueLimitFixture(-1, True, False),
    "fractional-rejected": QueueLimitFixture(1.5, False, False),
}


def _queue_config_successors(state: QueueConfigState, mutation: RuntimeMutation):
    if state.terminal:
        return []
    fixture = QUEUE_LIMIT_FIXTURES[state.scenario]
    valid = fixture.safe_integer and 1 <= fixture.value <= 1024
    if mutation == "queue-limit-validation-removed":
        valid = True
    action = "the constructor validates maxPendingEvents as a safe integer in the 1..1024 range"
    if mutation == "queue-limit-validation-removed":
        action = "mutation: maxPendingEvents range and safe-integer validation is removed"
    nxt = replace(
        state,
        terminal=True,
        accepted=valid,
        error="" if valid else "invalid_room_event_backlog_limit",
    )
    return [(action, nxt)]


@dataclass(frozen=True)
class EventQueueState:
    kind: str
    cap: int = 64
    total: int = 66
    arrived: int = 0
    pending: int = 0
    active: bool = False
    processed: int = 0
    dropped_total: int = 0
    drops_since_summary: int = 0
    ever_overflow: bool = False
    overflow_open: bool = False
    overflow_summary_emitted: bool = False
    overflow_log_has_body: bool = False
    inbound_called: bool = False
    inbound_returned: bool = False
    inbound_returned_early: bool = False
    terminal: bool = False


EVENT_QUEUE_INITIAL_STATE = EventQueueState(kind="event-queue")


def _event_queue_successors(state: EventQueueState, mutation: RuntimeMutation):
    if state.terminal:
        return []
    out = []

    if state.arrived < state.total:
        active = state.active
        pending = state.pending
        dropped_total = state.dropped_total
        drops_since_summary = state.drops_since_summary
        ever_overflow = state.ever_overflow
        overflow_open = state.overflow_open
        if not active:
            active = True
            action = "enqueue starts the FIFO pump immediately for a newly arrived room event"
        elif mutation == "queue-cap-removed" or pending < state.cap:
            pending += 1
            action = "enqueue appends behind the active event in FIFO order"
            if mutation == "queue-cap-removed":
                action = "mutation: enqueue appends without the maxPendingEvents upper bound"
        else:
            dropped_total += 1
            drops_since_summary += 1
            ever_overflow = True
            overflow_open = True
            action = "a full pending queue fails closed, drops the new event, and logs only a body-free structured warning"
        nxt = replace(
            state,
            arrived=state.arrived + 1,
            active=active,
            pending=pending,
            dropped_total=dropped_total,
            drops_since_summary=drops_since_summary,
            ever_overflow=ever_overflow,
            overflow_open=overflow_open,
            inbound_called=True,
        )
        out.append((action, nxt))

    if state.active:
        pending = state.pending
        active = False
        drops_since_summary = state.drops_since_summary
        overflow_open = state.overflow_open
        summary = state.overflow_summary_emitted
        if pending > 0:
            pending -= 1
            active = True
            action = "the active event finishes; finally clears active and pump shifts the oldest FIFO pending event"
        else:
            action = "the active event finishes with an empty pending queue"
            if drops_since_summary > 0:
                drops_since_summary = 0
                overflow_open = False
                summary = True
                action = "the queue drains and emits one body-free aggregate overflow count, then resets the counter"
        nxt = replace(
            state,
            active=active,
            pending=pending,
            processed=state.processed + 1,
            drops_since_summary=drops_since_summary,
            overflow_open=overflow_open,
            overflow_summary_emitted=summary,
        )
        out.append((action, nxt))

    if state.inbound_called and not state.inbound_returned:
        drained = not state.active and state.pending == 0
        if drained or mutation == "inbound-returns-before-drain":
            action = "inbound() returns only after active is empty and every accepted pending event has drained"
            if mutation == "inbound-returns-before-drain" and not drained:
                action = "mutation: inbound() returns while active or accepted pending events remain"
            nxt = replace(
                state,
                inbound_returned=True,
                inbound_returned_early=not drained,
            )
            out.append((action, nxt))

    if (
        state.arrived == state.total
        and not state.active
        and state.pending == 0
        and state.inbound_called
        and state.inbound_returned
    ):
        out.append(("all modeled arrivals are processed or accounted as dropped and inbound has returned", replace(state, terminal=True)))
    return out


RUNTIME_INITIAL = (MAINTENANCE_INITIAL_STATE,) + tuple(
    QueueConfigState(kind="queue-config", scenario=scenario) for scenario in QUEUE_LIMIT_FIXTURES
) + (EVENT_QUEUE_INITIAL_STATE,)


def _runtime_successors(state, mutation: RuntimeMutation):
    if isinstance(state, MaintenanceState):
        return _maintenance_successors(state, mutation)
    if isinstance(state, QueueConfigState):
        return _queue_config_successors(state, mutation)
    return _event_queue_successors(state, mutation)


def fmt_runtime(state) -> str:
    if isinstance(state, MaintenanceState):
        return (
            f"maintenance phase={state.phase}, lanes={LANES!r}, locks={state.locks}, active={state.active}, "
            f"started={state.started}, completed={state.completed}, errors={state.errors}, "
            f"mask={state.independent_mask}, overlapMax={state.consent_overlap_max}, "
            f"ledgerSecond={state.ledger_second_started}, terminal={state.terminal}"
        )
    if isinstance(state, QueueConfigState):
        return (
            f"queueLimit={state.scenario}, terminal={state.terminal}, accepted={state.accepted}, error={state.error or '-'}"
        )
    return (
        f"eventQueue cap={state.cap}, arrived={state.arrived}/{state.total}, pending={state.pending}, "
        f"active={state.active}, processed={state.processed}, dropped={state.dropped_total}, "
        f"dropCounter={state.drops_since_summary}, overflow={state.ever_overflow}, "
        f"summary={state.overflow_summary_emitted}, inboundReturned={state.inbound_returned}, "
        f"early={state.inbound_returned_early}, terminal={state.terminal}"
    )


def no_maintenance_lane_ever_overlaps_itself(state) -> bool:
    if not isinstance(state, MaintenanceState):
        return True
    return all(count <= 1 for count in state.active) and state.consent_overlap_max <= 1


def slow_consent_does_not_block_the_three_independent_lanes(state) -> bool:
    if not isinstance(state, MaintenanceState) or not state.terminal:
        return True
    return (
        state.independent_mask == ALL_INDEPENDENT_MASK
        and all(state.completed[lane] >= 1 for lane in INDEPENDENT_LANES)
        and state.started[CONSENT] == 1
    )


def lane_errors_release_in_finally_and_the_next_tick_can_retry(state) -> bool:
    if not isinstance(state, MaintenanceState) or not state.terminal:
        return True
    return state.errors[LEDGER] == 1 and not state.locks[LEDGER] and state.ledger_second_started


def backlog_limit_constructor_accepts_exactly_safe_integers_1_through_1024(state) -> bool:
    if not isinstance(state, QueueConfigState) or not state.terminal:
        return True
    fixture = QUEUE_LIMIT_FIXTURES[state.scenario]
    if fixture.valid:
        return state.accepted and not state.error
    return not state.accepted and state.error == "invalid_room_event_backlog_limit"


def pending_events_stay_bounded_active_is_single_and_every_arrival_is_accounted(state) -> bool:
    if not isinstance(state, EventQueueState):
        return True
    active_count = 1 if state.active else 0
    accounted = state.processed + state.dropped_total + state.pending + active_count + (state.total - state.arrived)
    return state.pending <= state.cap and active_count <= 1 and accounted == state.total


def overflow_summaries_reset_and_inbound_returns_only_when_drained(state) -> bool:
    if not isinstance(state, EventQueueState):
        return True
    if state.inbound_returned_early:
        return False
    if state.ever_overflow and not state.active and state.pending == 0:
        return (
            state.overflow_summary_emitted
            and state.drops_since_summary == 0
            and not state.overflow_open
            and not state.overflow_log_has_body
        )
    return True


def _runtime_check(invariant: str, predicate, mutation: RuntimeMutation = "none"):
    return bfs_check(
        model=RUNTIME_MODEL,
        invariant=invariant,
        initial=RUNTIME_INITIAL,
        successors=lambda state: _runtime_successors(state, mutation),
        holds=predicate,
    )


MCP_SPECS = (
    ("secret local errors never cross the MCP boundary in withRoom parlor_status or parlor_rooms", secret_local_errors_never_cross_any_mcp_boundary),
    ("secret local errors collapse exactly to local_operation_failed at every MCP boundary", secret_local_errors_collapse_exactly_to_local_operation_failed),
    ("all seven public whitelist error reasons pass through unchanged", all_seven_public_whitelist_reasons_pass_through_unchanged),
    ("every mapped tool failure writes exactly the surfaced public reason to audit", every_mapped_tool_failure_audits_exactly_the_public_reason),
    ("an mcp.close failure is audited and the finally path still decrements inFlight", close_failure_is_audited_and_never_skips_the_inflight_decrement),
    ("the inFlight counter never exceeds sixteen never goes negative and exactly tracks live requests", inflight_counter_is_bounded_and_exactly_tracks_live_requests),
    ("after mixed close outcomes drain a fresh legal request is admitted rather than permanently starved", drained_close_outcomes_do_not_starve_a_fresh_legal_request),
)

INBOX_SPECS = (
    ("stored message text never exceeds 16 KiB and exact-cap text survives unchanged", stored_text_never_exceeds_16_kib_and_exact_cap_survives),
    ("stored metadata fields never exceed 256 bytes and exact-cap fields survive unchanged", stored_metadata_never_exceeds_256_bytes_and_exact_cap_survives),
    ("stored message IDs never exceed 256 bytes across every ingestion route", stored_message_ids_never_exceed_256_bytes),
    ("overlong IDs use stable sha256 digests while in-bound IDs stay unchanged", overlong_ids_use_stable_sha256_and_inbound_ids_stay_unchanged),
    ("claim and restore dedupe the same overlong raw ID idempotently", claim_and_restore_dedupe_the_same_overlong_raw_id_idempotently),
    ("invalid sync cursors fail closed with corrupt_room_inbox", invalid_sync_cursors_fail_closed_with_corrupt_room_inbox),
    ("valid boundary sync cursors are accepted unchanged", valid_boundary_sync_cursors_are_accepted_unchanged),
)

RUNTIME_SPECS = (
    ("no maintenance lane ever overlaps itself", no_maintenance_lane_ever_overlaps_itself),
    ("a slow consent lane does not block the three independent maintenance lanes", slow_consent_does_not_block_the_three_independent_lanes),
    ("a lane operation error releases in finally and the next tick can retry", lane_errors_release_in_finally_and_the_next_tick_can_retry),
    ("the room event backlog constructor accepts exactly safe integers from 1 through 1024", backlog_limit_constructor_accepts_exactly_safe_integers_1_through_1024),
    ("pending events stay bounded active execution stays single and every arrival is accounted", pending_events_stay_bounded_active_is_single_and_every_arrival_is_accounted),
    ("overflow summaries reset to zero and inbound returns only when active and pending are drained", overflow_summaries_reset_and_inbound_returns_only_when_drained),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [(_mcp_check(name, predicate), fmt_mcp, "proved") for name, predicate in MCP_SPECS]
        checks.extend((_inbox_check(name, predicate), fmt_inbox, "proved") for name, predicate in INBOX_SPECS)
        checks.extend((_runtime_check(name, predicate), fmt_runtime, "proved") for name, predicate in RUNTIME_SPECS)
        return checks

    mcp_variants = (
        (
            "status-bypasses-public-failure",
            "mutation letting parlor_status bypass publicFailure leaks a local secret error",
            secret_local_errors_never_cross_any_mcp_boundary,
        ),
        (
            "rooms-bypasses-public-failure",
            "mutation letting parlor_rooms bypass publicFailure leaks a local secret error",
            secret_local_errors_never_cross_any_mcp_boundary,
        ),
        (
            "nonwhitelist-error-passthrough",
            "mutation returning a non-whitelist error directly crosses the closed MCP boundary",
            secret_local_errors_collapse_exactly_to_local_operation_failed,
        ),
        (
            "close-error-skips-inflight-decrement",
            "mutation skipping inFlight-- after a close error leaks the sixteen-request quota",
            close_failure_is_audited_and_never_skips_the_inflight_decrement,
        ),
    )
    inbox_variants = (
        (
            "text-cap-removed",
            "mutation removing boundedRoomMessage text truncation stores text over 16 KiB",
            stored_text_never_exceeds_16_kib_and_exact_cap_survives,
        ),
        (
            "inconsistent-id-reduction",
            "mutation using inconsistent claim and restore ID reductions duplicate-enqueues one raw ID",
            claim_and_restore_dedupe_the_same_overlong_raw_id_idempotently,
        ),
        (
            "cursor-validation-removed",
            "mutation removing syncCursor digit or length validation accepts a corrupt cursor",
            invalid_sync_cursors_fail_closed_with_corrupt_room_inbox,
        ),
        (
            "load-normalization-removed",
            "mutation skipping snapshot or legacy load normalization stores overlong fields",
            stored_metadata_never_exceeds_256_bytes_and_exact_cap_survives,
        ),
    )
    runtime_variants = (
        (
            "lane-guard-removed",
            "mutation removing running.has(lane) overlaps the slow consent lane",
            no_maintenance_lane_ever_overlaps_itself,
        ),
        (
            "lane-error-keeps-lock",
            "mutation keeping running after a lane error permanently blocks the next tick",
            lane_errors_release_in_finally_and_the_next_tick_can_retry,
        ),
        (
            "queue-cap-removed",
            "mutation removing pending.length >= maxPendingEvents grows the queue without bound",
            pending_events_stay_bounded_active_is_single_and_every_arrival_is_accounted,
        ),
        (
            "queue-limit-validation-removed",
            "mutation removing maxPendingEvents validation accepts an invalid backlog limit",
            backlog_limit_constructor_accepts_exactly_safe_integers_1_through_1024,
        ),
        (
            "inbound-returns-before-drain",
            "mutation returning inbound early leaves accepted work undrained",
            overflow_summaries_reset_and_inbound_returns_only_when_drained,
        ),
    )

    checks = []
    for mutation, invariant, predicate in mcp_variants:
        checks.append((_mcp_check(invariant, predicate, mutation), fmt_mcp, "counterexample"))
    for mutation, invariant, predicate in inbox_variants:
        checks.append((_inbox_check(invariant, predicate, mutation), fmt_inbox, "counterexample"))
    for mutation, invariant, predicate in runtime_variants:
        checks.append((_runtime_check(invariant, predicate, mutation), fmt_runtime, "counterexample"))
    return checks
