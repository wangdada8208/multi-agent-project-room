"""Model 53 — Wave 107B backend auth, files, helper, analytics, and settings bounds.

Grounding in Wave 107B (PR #336) on origin/main:

- the human seat write routes first call ``require_seat_write_room``.  Outsiders
  and viewers receive the same closed no-access response for valid and missing
  seats, so seat existence is not an oracle.  Room-level passage does not replace
  the later seat-specific manage check.
- room settings refuse to increment an ``INT4_MAX`` settings version before any
  room update, avoiding signed integer wraparound and partial writes.
- analytics tracking is privacy-scoped: a closed discriminated union, exact
  metadata shapes, ``room_id`` length 36, room viewer authorization before insert,
  and no global stats endpoint.
- file uploads persist the stable ``username`` as uploader identity rather than
  mutable or overlong display names.
- pairing-code issuance validates the human owner row, uses PostgreSQL
  ``SELECT ... FOR UPDATE`` before counting existing codes, performs no noop user
  update, and rolls back the ten-code window cap.

Finite scope: HTTP/database behavior is abstracted to the ordering and terminal
facts asserted by the Wave 107B regression tests.  These machines do not model
SQLAlchemy internals or unrelated business logic.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

SEAT_MODEL = "wave107b-backend-seat-write-room-before-seat-oracle-boundary"
SETTINGS_MODEL = "wave107b-backend-room-settings-int4max-failclosed-boundary"
ANALYTICS_MODEL = "wave107b-backend-analytics-privacy-scoped-track-boundary"
FILE_MODEL = "wave107b-backend-file-upload-stable-uploader-identity-boundary"
PAIRING_MODEL = "wave107b-backend-pairing-rowlock-noopwrite-cap-boundary"

SeatMutation = Literal["none", "seat-before-room", "viewer-room-gate-bypassed", "manage-check-dropped"]
SettingsMutation = Literal["none", "overflow-check-missing", "write-before-overflow-check", "double-increment"]
AnalyticsMutation = Literal["none", "overlong-roomid-queries-db", "extra-metadata-accepted", "membership-check-skipped", "stats-endpoint-exposed"]
FileMutation = Literal["none", "display-name-persisted"]
PairingMutation = Literal["none", "noop-user-update", "pg-lock-missing", "cap-ignored"]

INT4_MAX = 2**31 - 1


# ── Machine 1: room authorization closes the seat-existence oracle ──────

# case -> (room role, seat state, caller can manage the seat)
SEAT_CASES = {
    "outsider-valid": ("outsider", "valid", False),
    "outsider-missing": ("outsider", "missing", False),
    "viewer-valid": ("viewer", "valid", False),
    "viewer-missing": ("viewer", "missing", False),
    "member-valid-manageable": ("member", "valid", True),
    "member-valid-unmanageable": ("member", "valid", False),
    "member-missing": ("member", "missing", False),
    "owner-valid-manageable": ("owner", "valid", True),
    "owner-missing": ("owner", "missing", False),
}


@dataclass(frozen=True)
class SeatState:
    case: str
    stage: str = "start"  # start / seat / terminal
    terminal: bool = False
    room_checked: bool = False
    seat_lookup: bool = False
    order_violation: bool = False
    status: int = 0
    body: str = ""
    write_occurred: bool = False


SEAT_INITIAL = tuple(SeatState(case) for case in SEAT_CASES)


def seat_steps(state: SeatState, mutation: SeatMutation) -> Iterable[tuple[str, SeatState]]:
    if state.terminal:
        return
    role, seat_state, manageable = SEAT_CASES[state.case]
    room_allowed = role in {"owner", "member"}
    if mutation == "viewer-room-gate-bypassed" and role == "viewer":
        room_allowed = True

    if state.stage == "start":
        lookup_first = mutation == "seat-before-room"
        if lookup_first and not room_allowed:
            if seat_state == "missing":
                yield "mutation: missing seat is resolved to 404 before the room boundary", replace(
                    state,
                    stage="terminal",
                    terminal=True,
                    seat_lookup=True,
                    order_violation=True,
                    status=404,
                    body="seat-not-found",
                )
                return
            yield "mutation: an existing seat is inspected before the room boundary", replace(
                state,
                stage="terminal",
                terminal=True,
                seat_lookup=True,
                order_violation=True,
                status=403,
                body="requires-seat-owner-or-room-owner",
            )
            return
        if not room_allowed:
            yield "the room write boundary rejects outsiders and viewers before seat lookup", replace(
                state,
                stage="terminal",
                terminal=True,
                room_checked=True,
                status=403,
                body="no-access",
            )
            return
        yield "owner or member passes the room write boundary before seat lookup", replace(
            state,
            stage="seat",
            room_checked=True,
        )
        return

    if state.stage == "seat":
        if seat_state == "missing":
            yield "an authorized room writer receives seat not-found only after room authorization", replace(
                state,
                stage="terminal",
                terminal=True,
                seat_lookup=True,
                status=404,
                body="seat-not-found",
            )
            return
        manage_ok = manageable or mutation == "manage-check-dropped"
        if not manage_ok:
            yield "passing the room boundary does not replace the seat-specific manage check", replace(
                state,
                stage="terminal",
                terminal=True,
                seat_lookup=True,
                status=403,
                body="requires-seat-owner-or-room-owner",
            )
            return
        yield "an existing manageable seat reaches the requested write", replace(
            state,
            stage="terminal",
            terminal=True,
            seat_lookup=True,
            status=204,
            body="",
            write_occurred=True,
        )


def seat_write_room_boundary_is_evaluated_before_seat_lookup(state: SeatState) -> bool:
    if not state.terminal:
        return True
    return not state.order_violation and (state.room_checked or not state.seat_lookup)


def seat_write_valid_and_missing_seats_are_indistinguishable_to_outsiders(state: SeatState) -> bool:
    if not state.terminal:
        return True
    role, _seat_state, _manageable = SEAT_CASES[state.case]
    if role not in {"outsider", "viewer"}:
        return True
    return state.status == 403 and state.body == "no-access" and not state.seat_lookup and not state.write_occurred


def viewers_and_outsiders_never_write_seats(state: SeatState) -> bool:
    if not state.terminal:
        return True
    role, _seat_state, _manageable = SEAT_CASES[state.case]
    if role in {"owner", "member"}:
        return True
    return not state.write_occurred and state.status != 204


def successful_seat_writes_require_existing_manageable_seats(state: SeatState) -> bool:
    if not state.terminal or not state.write_occurred:
        return True
    _role, seat_state, manageable = SEAT_CASES[state.case]
    return seat_state == "valid" and manageable and state.room_checked


def fmt_seat(state: SeatState) -> str:
    return f"seatwrite[{state.case}/{state.stage}, status={state.status}, room={state.room_checked}, lookup={state.seat_lookup}, write={state.write_occurred}]"


# ── Machine 2: settings version refuses signed-int overflow before write ─

# case -> (current version, payload valid)
SETTINGS_CASES = {
    "low-valid": (41, True),
    "max-valid": (INT4_MAX, True),
    "low-invalid": (42, False),
    "max-invalid": (INT4_MAX, False),
}


@dataclass(frozen=True)
class SettingsState:
    case: str
    terminal: bool = False
    status: int = 0
    payload_validated: bool = False
    version_checked: bool = False
    write_started: bool = False
    settings_written: bool = False
    final_version: int = 0
    events: tuple[str, ...] = ()


SETTINGS_INITIAL = tuple(SettingsState(case) for case in SETTINGS_CASES)


def settings_steps(state: SettingsState, mutation: SettingsMutation) -> Iterable[tuple[str, SettingsState]]:
    if state.terminal:
        return
    version, valid = SETTINGS_CASES[state.case]
    if not valid:
        yield "invalid settings input is rejected before any version mutation or room write", replace(
            state,
            terminal=True,
            status=422,
            payload_validated=True,
            final_version=version,
            events=("invalid-payload-rejected",),
        )
        return

    overflow = version >= INT4_MAX
    write_before_check = mutation == "write-before-overflow-check" and overflow
    if overflow and mutation != "overflow-check-missing":
        yield "INT4_MAX settings version fails closed before the room update", replace(
            state,
            terminal=True,
            status=409,
            payload_validated=True,
            version_checked=True,
            write_started=write_before_check,
            settings_written=write_before_check,
            final_version=version,
            events=("mutation-write-before-overflow-check",) if write_before_check else ("overflow-rejected-before-write",),
        )
        return

    increment = 2 if mutation == "double-increment" else 1
    wrapped_version = 0 if overflow else version + increment
    yield "a valid below-limit settings write increments the version once", replace(
        state,
        terminal=True,
        status=200,
        payload_validated=True,
        version_checked=True,
        write_started=True,
        settings_written=True,
        final_version=wrapped_version,
        events=("settings-written-and-version-incremented",) + (("mutation-overflow-write-wraps",) if overflow else ()) + (("mutation-double-increment",) if increment == 2 else ()),
    )


def int4max_settings_version_fails_closed_without_a_room_write(state: SettingsState) -> bool:
    if not state.terminal:
        return True
    version, valid = SETTINGS_CASES[state.case]
    if version != INT4_MAX or not valid:
        return True
    return state.status == 409 and not state.write_started and not state.settings_written and state.final_version == INT4_MAX


def valid_below_limit_settings_writes_increment_exactly_once(state: SettingsState) -> bool:
    if not state.terminal:
        return True
    version, valid = SETTINGS_CASES[state.case]
    if not valid or version >= INT4_MAX:
        return True
    return state.status == 200 and state.settings_written and state.final_version == version + 1


def invalid_settings_input_is_rejected_before_version_or_write_effects(state: SettingsState) -> bool:
    if not state.terminal:
        return True
    version, valid = SETTINGS_CASES[state.case]
    if valid:
        return True
    return state.status == 422 and state.payload_validated and not state.version_checked and not state.write_started and state.final_version == version


def fmt_settings(state: SettingsState) -> str:
    return f"settings[{state.case}, status={state.status}, write={state.settings_written}, version={state.final_version}]"


# ── Machine 3: privacy-scoped analytics track and no global stats ───────

# case -> (event, metadata shape, room shape, room role)
ANALYTICS_CASES = {
    "enter-no-room": ("room_enter", "empty", "absent", "none"),
    "enter-room-member": ("room_enter", "empty", "valid36", "viewer"),
    "enter-room-outsider": ("room_enter", "empty", "valid36", "outsider"),
    "enter-room-overlong": ("room_enter", "empty", "overlong", "viewer"),
    "enter-extra-metadata": ("room_enter", "extra-key", "absent", "none"),
    "create-valid": ("room_create", "valid-via", "absent", "none"),
    "create-wrong-via": ("room_create", "wrong-via", "absent", "none"),
    "send-valid": ("message_send", "valid-sender", "absent", "none"),
    "send-extra-metadata": ("message_send", "extra-key", "absent", "none"),
    "unknown-event": ("unknown", "empty", "absent", "none"),
    "stats-request": ("stats", "none", "absent", "none"),
}


@dataclass(frozen=True)
class AnalyticsState:
    case: str
    terminal: bool = False
    status: int = 0
    schema_validated: bool = False
    room_lookup: bool = False
    membership_checked: bool = False
    insert_occurred: bool = False
    aggregate_response: bool = False
    metadata_json_size: int = 0
    events: tuple[str, ...] = ()


ANALYTICS_INITIAL = tuple(AnalyticsState(case) for case in ANALYTICS_CASES)


def analytics_steps(state: AnalyticsState, mutation: AnalyticsMutation) -> Iterable[tuple[str, AnalyticsState]]:
    if state.terminal:
        return
    event, metadata, room, role = ANALYTICS_CASES[state.case]

    if event == "stats":
        exposed = mutation == "stats-endpoint-exposed"
        yield "the removed global analytics stats endpoint remains absent", replace(
            state,
            terminal=True,
            status=200 if exposed else 404,
            aggregate_response=exposed,
            events=("mutation-stats-endpoint-exposed",) if exposed else ("stats-endpoint-not-found",),
        )
        return

    schema_ok = event in {"room_enter", "room_create", "message_send"} and metadata in {"empty", "valid-via", "valid-sender"} and room != "overlong"
    if event == "room_enter" and metadata != "empty":
        schema_ok = False
    if event == "room_create" and metadata not in {"empty", "valid-via"}:
        schema_ok = False
    if event == "message_send" and metadata not in {"empty", "valid-sender"}:
        schema_ok = False
    if mutation == "extra-metadata-accepted" and metadata == "extra-key":
        schema_ok = True
    overlong_bypass = mutation == "overlong-roomid-queries-db" and room == "overlong"
    if overlong_bypass:
        schema_ok = True

    if not schema_ok:
        yield "the closed analytics schema rejects unknown events extra metadata and overlong room ids before SQL", replace(
            state,
            terminal=True,
            status=422,
            schema_validated=True,
            events=("schema-rejected-before-sql",),
        )
        return

    membership_required = room != "absent"
    membership_ok = not membership_required or role == "viewer"
    if mutation == "membership-check-skipped" and membership_required:
        membership_ok = True
    if membership_required and not membership_ok:
        yield "a room-scoped analytics event requires viewer membership before insert", replace(
            state,
            terminal=True,
            status=403,
            schema_validated=True,
            room_lookup=True,
            membership_checked=True,
            events=("membership-rejected",),
        )
        return

    yield "a closed in-scope analytics event is inserted", replace(
        state,
        terminal=True,
        status=200,
        schema_validated=True,
        room_lookup=membership_required,
        membership_checked=membership_required,
        insert_occurred=True,
        metadata_json_size=2 if metadata == "empty" else 64,
        events=("analytics-inserted",) + (("mutation-overlong-roomid-queries-db",) if overlong_bypass else ()) + (("mutation-extra-metadata-accepted",) if mutation == "extra-metadata-accepted" and metadata == "extra-key" else ()) + (("mutation-membership-check-skipped",) if mutation == "membership-check-skipped" and membership_required else ()),
    )


def analytics_room_id_shape_is_validated_before_any_room_sql(state: AnalyticsState) -> bool:
    if not state.terminal:
        return True
    _event, _metadata, room, _role = ANALYTICS_CASES[state.case]
    if room != "overlong":
        return True
    return state.status == 422 and state.schema_validated and not state.room_lookup and not state.insert_occurred


def analytics_schema_is_closed_to_event_types_and_exact_metadata(state: AnalyticsState) -> bool:
    if not state.terminal or not state.insert_occurred:
        return True
    event, metadata, _room, _role = ANALYTICS_CASES[state.case]
    valid_event = event in {"room_enter", "room_create", "message_send"}
    valid_metadata = metadata in {"empty", "valid-via", "valid-sender"}
    return valid_event and valid_metadata and state.metadata_json_size <= 4096 and "mutation-extra-metadata-accepted" not in state.events


def room_scoped_analytics_requires_viewer_membership_before_insert(state: AnalyticsState) -> bool:
    if not state.terminal:
        return True
    _event, _metadata, room, role = ANALYTICS_CASES[state.case]
    if room == "absent":
        return True
    if role != "viewer":
        return not state.insert_occurred and state.membership_checked
    return state.membership_checked or not state.insert_occurred


def global_analytics_stats_are_not_exposed(state: AnalyticsState) -> bool:
    if not state.terminal:
        return True
    event, _metadata, _room, _role = ANALYTICS_CASES[state.case]
    if event != "stats":
        return True
    return state.status == 404 and not state.aggregate_response


def fmt_analytics(state: AnalyticsState) -> str:
    return f"analytics[{state.case}, status={state.status}, lookup={state.room_lookup}, insert={state.insert_occurred}]"


# ── Machine 4: upload identity is the stable username ───────────────────

FILE_CASES = {
    "ordinary-display": ("uploader", "Uploader"),
    "long-display": ("uploader", "D" * 128),
    "empty-display": ("uploader", ""),
}


@dataclass(frozen=True)
class FileState:
    case: str
    terminal: bool = False
    upload_succeeded: bool = False
    uploaded_by: str = ""
    display_name_copied: bool = False


FILE_INITIAL = tuple(FileState(case) for case in FILE_CASES)


def file_steps(state: FileState, mutation: FileMutation) -> Iterable[tuple[str, FileState]]:
    if state.terminal:
        return
    username, display = FILE_CASES[state.case]
    use_display = mutation == "display-name-persisted" and bool(display)
    uploaded_by = display if use_display else username
    yield "the upload transaction records uploader identity", replace(
        state,
        terminal=True,
        upload_succeeded=True,
        uploaded_by=uploaded_by,
        display_name_copied=use_display,
    )


def file_upload_records_the_stable_username_not_display_name(state: FileState) -> bool:
    if not state.terminal:
        return True
    username, _display = FILE_CASES[state.case]
    return state.uploaded_by == username and not state.display_name_copied


def long_or_empty_display_names_do_not_change_upload_identity_or_success(state: FileState) -> bool:
    if not state.terminal:
        return True
    username, _display = FILE_CASES[state.case]
    return state.upload_succeeded and state.uploaded_by == username


def fmt_file(state: FileState) -> str:
    return f"fileupload[{state.case}, by={state.uploaded_by or '-'}, displaycopied={state.display_name_copied}]"


# ── Machine 5: pairing issuance row lock, no noop write, and ten-code cap ─

# case -> (dialect, live codes in window, owner row exists)
PAIRING_CASES = {
    "pg-empty": ("postgresql", 0, True),
    "pg-cap": ("postgresql", 10, True),
    "pg-missing-owner": ("postgresql", 0, False),
    "sqlite-empty": ("sqlite", 0, True),
    "sqlite-cap": ("sqlite", 10, True),
    "sqlite-missing-owner": ("sqlite", 0, False),
}


@dataclass(frozen=True)
class PairingState:
    case: str
    stage: str = "start"  # start / count / terminal
    terminal: bool = False
    status: int = 0
    owner_selected: bool = False
    for_update: bool = False
    noop_user_update: bool = False
    count_checked: bool = False
    insert_occurred: bool = False
    rollback_occurred: bool = False
    events: tuple[str, ...] = ()


PAIRING_INITIAL = tuple(PairingState(case) for case in PAIRING_CASES)


def pairing_steps(state: PairingState, mutation: PairingMutation) -> Iterable[tuple[str, PairingState]]:
    if state.terminal:
        return
    dialect, count, owner_exists = PAIRING_CASES[state.case]
    if state.stage == "start":
        lock = dialect == "postgresql" and mutation != "pg-lock-missing"
        noop_update = mutation == "noop-user-update"
        if not owner_exists:
            yield "pairing issuance rejects a missing or non-human owner before counting codes", replace(
                state,
                stage="terminal",
                terminal=True,
                status=403,
                owner_selected=True,
                for_update=lock,
                noop_user_update=noop_update,
                events=("owner-lock-select",) + (("mutation-noop-user-update",) if noop_update else ()) + (("owner-unavailable",)),
            )
            return
        yield "the owner row is selected and locked before counting live pairing codes", replace(
            state,
            stage="count",
            owner_selected=True,
            for_update=lock,
            noop_user_update=noop_update,
            events=("owner-lock-select",) + (("mutation-noop-user-update",) if noop_update else ()),
        )
        return

    if count >= 10 and mutation != "cap-ignored":
        yield "ten live pairing codes in the window cause a rollback and closed 429", replace(
            state,
            stage="terminal",
            terminal=True,
            status=429,
            count_checked=True,
            rollback_occurred=True,
            events=state.events + ("count-checked", "cap-rollback"),
        )
        return

    yield "a below-cap issuance inserts and commits one new pairing code", replace(
        state,
        stage="terminal",
        terminal=True,
        status=201,
        count_checked=True,
        insert_occurred=True,
        events=state.events + ("count-checked",) + (("mutation-cap-ignored-insert",) if count >= 10 else ("insert-pairing-code",)),
    )


def postgres_pairing_issuance_locks_owner_row_before_count_or_insert(state: PairingState) -> bool:
    if not state.terminal:
        return True
    dialect, _count, owner_exists = PAIRING_CASES[state.case]
    if dialect != "postgresql":
        return True
    if not state.owner_selected:
        return False
    if state.count_checked or state.insert_occurred or not owner_exists:
        return state.for_update
    return state.for_update


def successful_pairing_issuance_writes_no_dead_user_update(state: PairingState) -> bool:
    if not state.terminal or not state.insert_occurred:
        return True
    return not state.noop_user_update


def pairing_code_window_cap_rolls_back_without_insert(state: PairingState) -> bool:
    if not state.terminal:
        return True
    _dialect, count, owner_exists = PAIRING_CASES[state.case]
    if count < 10 or not owner_exists:
        return True
    return state.status == 429 and state.rollback_occurred and not state.insert_occurred and state.count_checked


def pairing_owner_row_is_validated_before_count_or_insert(state: PairingState) -> bool:
    if not state.terminal:
        return True
    _dialect, _count, owner_exists = PAIRING_CASES[state.case]
    if owner_exists:
        return state.owner_selected and (not state.count_checked or state.owner_selected)
    return state.status == 403 and state.owner_selected and not state.count_checked and not state.insert_occurred


def fmt_pairing(state: PairingState) -> str:
    return f"pairing[{state.case}/{state.stage}, status={state.status}, lock={state.for_update}, update={state.noop_user_update}, insert={state.insert_occurred}]"


# ── Harness ─────────────────────────────────────────────────────────────


def _seat_check(invariant: str, predicate, mutation: SeatMutation = "none"):
    return bfs_check(model=SEAT_MODEL if mutation == "none" else f"{SEAT_MODEL}/{mutation}", invariant=invariant, initial=SEAT_INITIAL, successors=lambda state: seat_steps(state, mutation), holds=predicate)


def _settings_check(invariant: str, predicate, mutation: SettingsMutation = "none"):
    return bfs_check(model=SETTINGS_MODEL if mutation == "none" else f"{SETTINGS_MODEL}/{mutation}", invariant=invariant, initial=SETTINGS_INITIAL, successors=lambda state: settings_steps(state, mutation), holds=predicate)


def _analytics_check(invariant: str, predicate, mutation: AnalyticsMutation = "none"):
    return bfs_check(model=ANALYTICS_MODEL if mutation == "none" else f"{ANALYTICS_MODEL}/{mutation}", invariant=invariant, initial=ANALYTICS_INITIAL, successors=lambda state: analytics_steps(state, mutation), holds=predicate)


def _file_check(invariant: str, predicate, mutation: FileMutation = "none"):
    return bfs_check(model=FILE_MODEL if mutation == "none" else f"{FILE_MODEL}/{mutation}", invariant=invariant, initial=FILE_INITIAL, successors=lambda state: file_steps(state, mutation), holds=predicate)


def _pairing_check(invariant: str, predicate, mutation: PairingMutation = "none"):
    return bfs_check(model=PAIRING_MODEL if mutation == "none" else f"{PAIRING_MODEL}/{mutation}", invariant=invariant, initial=PAIRING_INITIAL, successors=lambda state: pairing_steps(state, mutation), holds=predicate)


SEAT_SPECS = (
    ("seat write room boundary is evaluated before seat lookup", seat_write_room_boundary_is_evaluated_before_seat_lookup),
    ("seat write valid and missing seats are indistinguishable to outsiders", seat_write_valid_and_missing_seats_are_indistinguishable_to_outsiders),
    ("viewers and outsiders never write seats", viewers_and_outsiders_never_write_seats),
    ("successful seat writes require existing manageable seats", successful_seat_writes_require_existing_manageable_seats),
)

SETTINGS_SPECS = (
    ("INT4_MAX settings version fails closed without a room write", int4max_settings_version_fails_closed_without_a_room_write),
    ("valid below-limit settings writes increment exactly once", valid_below_limit_settings_writes_increment_exactly_once),
    ("invalid settings input is rejected before version or write effects", invalid_settings_input_is_rejected_before_version_or_write_effects),
)

ANALYTICS_SPECS = (
    ("analytics room id shape is validated before any room SQL", analytics_room_id_shape_is_validated_before_any_room_sql),
    ("analytics schema is closed to event types and exact metadata", analytics_schema_is_closed_to_event_types_and_exact_metadata),
    ("room-scoped analytics requires viewer membership before insert", room_scoped_analytics_requires_viewer_membership_before_insert),
    ("global analytics stats are not exposed", global_analytics_stats_are_not_exposed),
)

FILE_SPECS = (
    ("file upload records the stable username not display name", file_upload_records_the_stable_username_not_display_name),
    ("long or empty display names do not change upload identity or success", long_or_empty_display_names_do_not_change_upload_identity_or_success),
)

PAIRING_SPECS = (
    ("postgres pairing issuance locks owner row before count or insert", postgres_pairing_issuance_locks_owner_row_before_count_or_insert),
    ("successful pairing issuance writes no dead user update", successful_pairing_issuance_writes_no_dead_user_update),
    ("pairing code window cap rolls back without insert", pairing_code_window_cap_rolls_back_without_insert),
    ("pairing owner row is validated before count or insert", pairing_owner_row_is_validated_before_count_or_insert),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [(_seat_check(name, predicate), fmt_seat, "proved") for name, predicate in SEAT_SPECS]
        checks.extend((_settings_check(name, predicate), fmt_settings, "proved") for name, predicate in SETTINGS_SPECS)
        checks.extend((_analytics_check(name, predicate), fmt_analytics, "proved") for name, predicate in ANALYTICS_SPECS)
        checks.extend((_file_check(name, predicate), fmt_file, "proved") for name, predicate in FILE_SPECS)
        checks.extend((_pairing_check(name, predicate), fmt_pairing, "proved") for name, predicate in PAIRING_SPECS)
        return checks

    seat_variants = (
        ("seat-before-room", "mutation inspecting seats before room authz reopens the seat oracle", seat_write_room_boundary_is_evaluated_before_seat_lookup),
        ("viewer-room-gate-bypassed", "mutation letting viewers pass the room write boundary reopens the seat oracle", seat_write_valid_and_missing_seats_are_indistinguishable_to_outsiders),
        ("manage-check-dropped", "mutation dropping the manage check enables cross-seat writes", successful_seat_writes_require_existing_manageable_seats),
    )
    settings_variants = (
        ("overflow-check-missing", "mutation omitting the INT4_MAX guard wraps the settings version", int4max_settings_version_fails_closed_without_a_room_write),
        ("write-before-overflow-check", "mutation writing before the overflow guard leaves a partial room write", int4max_settings_version_fails_closed_without_a_room_write),
        ("double-increment", "mutation incrementing twice breaks monotonic single-write versioning", valid_below_limit_settings_writes_increment_exactly_once),
    )
    analytics_variants = (
        ("overlong-roomid-queries-db", "mutation accepting overlong room ids reaches SQL before shape validation", analytics_room_id_shape_is_validated_before_any_room_sql),
        ("extra-metadata-accepted", "mutation accepting extra analytics metadata breaks the privacy schema", analytics_schema_is_closed_to_event_types_and_exact_metadata),
        ("membership-check-skipped", "mutation skipping analytics room membership inserts cross-room events", room_scoped_analytics_requires_viewer_membership_before_insert),
        ("stats-endpoint-exposed", "mutation exposing global stats reveals aggregate user counts", global_analytics_stats_are_not_exposed),
    )
    file_variants = (
        ("display-name-persisted", "mutation persisting display names breaks stable uploader identity", file_upload_records_the_stable_username_not_display_name),
    )
    pairing_variants = (
        ("noop-user-update", "mutation restoring the noop user update writes dead rows during issuance", successful_pairing_issuance_writes_no_dead_user_update),
        ("pg-lock-missing", "mutation omitting PostgreSQL FOR UPDATE reopens the pairing count race", postgres_pairing_issuance_locks_owner_row_before_count_or_insert),
        ("cap-ignored", "mutation ignoring the ten-code window inserts over the cap", pairing_code_window_cap_rolls_back_without_insert),
    )

    checks = []
    for mutation, invariant, predicate in seat_variants:
        checks.append((_seat_check(invariant, predicate, mutation), fmt_seat, "counterexample"))
    for mutation, invariant, predicate in settings_variants:
        checks.append((_settings_check(invariant, predicate, mutation), fmt_settings, "counterexample"))
    for mutation, invariant, predicate in analytics_variants:
        checks.append((_analytics_check(invariant, predicate, mutation), fmt_analytics, "counterexample"))
    for mutation, invariant, predicate in file_variants:
        checks.append((_file_check(invariant, predicate, mutation), fmt_file, "counterexample"))
    for mutation, invariant, predicate in pairing_variants:
        checks.append((_pairing_check(invariant, predicate, mutation), fmt_pairing, "counterexample"))
    return checks
