"""Model 52 — Wave 106B backend authorization and input hardening bounds.

Grounding in Wave 106B (PR #330) on origin/main:

- approval creation/listing and A2A room-task listing must not expose whether a
  room exists before the caller's room role is evaluated; missing and foreign
  rooms share the same no-access response for outsiders.
- workstream state writes evaluate room membership before seat lookup.  A
  revoked agent cannot write merely because its historical seat row remains;
  agents, helpers, and humans then pass their own ownership/binding checks and
  removed or paused seats still fail closed.
- artifact labels are fixed metadata selected by the closed artifact kind, not
  caller-controlled text.  WebSocket ``parent_id`` is validated as an absent,
  null, or 1..128 character string before message persistence.
- delivery lease/progress control validates the lease owner, lease expiry, and
  progress payload before the conditional write.  Successful responses use the
  lease deadline computed for that write rather than reading the row back.

Finite scope: these machines model authorization/input ordering and terminal
responses at the Wave 106B boundary, not complete application business logic.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

ROOM_MODEL = "wave106b-room-approval-a2a-existence-oracle-boundary"
WORKSTREAM_MODEL = "wave106b-workstream-membership-before-seat-write-boundary"
METADATA_MODEL = "wave106b-artifact-label-and-ws-parent-input-boundary"
DELIVERY_MODEL = "wave106b-delivery-lease-progress-conditional-write-boundary"

RoomMutation = Literal["none", "room-existence-first", "outsider-allowed", "missing-reveals-detail"]
WorkstreamMutation = Literal["none", "seat-before-permission", "revoked-agent-writes", "ownership-check-dropped"]
ArtifactMutation = Literal["none", "caller-label-sanitized", "kind-mapping-dropped"]
ParentMutation = Literal["none", "parent-unvalidated", "parent-type-coerced"]
DeliveryMutation = Literal["none", "validate-progress-after-write", "invalid-progress-accepted", "stale-row-readback", "lease-owner-not-required"]


# ── Machine 1: approval/A2A room-existence oracle closure ───────────────

# case -> (endpoint, role, room exists)
ROOM_CASES = {
    "approval-outsider-existing": ("approval", "outsider", True),
    "approval-outsider-missing": ("approval", "outsider", False),
    "approval-member-existing": ("approval", "member", True),
    "approval-member-missing": ("approval", "member", False),
    "a2a-outsider-existing": ("a2a", "outsider", True),
    "a2a-outsider-missing": ("a2a", "outsider", False),
    "a2a-viewer-existing": ("a2a", "viewer", True),
    "a2a-viewer-missing": ("a2a", "viewer", False),
}


@dataclass(frozen=True)
class RoomState:
    case: str
    terminal: bool = False
    status: int = 0
    body: str = ""
    permission_checked: bool = False
    existence_revealed_before_permission: bool = False
    handler_reached: bool = False
    room_data_returned: bool = False


ROOM_INITIAL = tuple(RoomState(case) for case in ROOM_CASES)


def room_steps(state: RoomState, mutation: RoomMutation) -> Iterable[tuple[str, RoomState]]:
    if state.terminal:
        return
    endpoint, role, exists = ROOM_CASES[state.case]
    privileged = role in {"member", "viewer"}
    if mutation == "outsider-allowed" and role == "outsider":
        privileged = True

    if not exists and mutation == "room-existence-first":
        yield "mutation resolves a missing room to 404 before evaluating the caller role", replace(
            state,
            terminal=True,
            status=404,
            body="missing-room-detail",
            existence_revealed_before_permission=True,
        )
        return

    if not privileged:
        detail = "missing-room-detail" if not exists and mutation == "missing-reveals-detail" else "no-access"
        yield "the caller role is evaluated before any room existence or room data is exposed", replace(
            state,
            terminal=True,
            status=403,
            body=detail,
            permission_checked=True,
        )
        return

    if not exists:
        yield "an authorized caller receives not-found only after the room role check", replace(
            state,
            terminal=True,
            status=404,
            body="room-not-found",
            permission_checked=True,
        )
        return

    yield "an authorized caller reaches the approval or task-list handler for an existing room", replace(
        state,
        terminal=True,
        status=200,
        body=f"{endpoint}-result",
        permission_checked=True,
        handler_reached=True,
        room_data_returned=True,
    )


def outsiders_cannot_distinguish_missing_from_foreign_rooms(state: RoomState) -> bool:
    if not state.terminal:
        return True
    endpoint, role, _exists = ROOM_CASES[state.case]
    if role != "outsider":
        return True
    peer_exists = ROOM_CASES[f"{endpoint}-outsider-existing"]
    peer_missing = ROOM_CASES[f"{endpoint}-outsider-missing"]
    _endpoint, _role, exists = ROOM_CASES[state.case]
    if exists not in {peer_exists[2], peer_missing[2]}:
        return True
    return state.status == 403 and state.body == "no-access" and not state.room_data_returned and not state.handler_reached


def room_permission_is_evaluated_before_existence_or_data(state: RoomState) -> bool:
    if not state.terminal:
        return True
    if state.existence_revealed_before_permission:
        return False
    return state.permission_checked


def authorized_existing_rooms_reach_handlers_and_missing_rooms_are_not_found_after_authz(state: RoomState) -> bool:
    if not state.terminal:
        return True
    _endpoint, role, exists = ROOM_CASES[state.case]
    if role not in {"member", "viewer"}:
        return True
    if exists:
        return state.status == 200 and state.handler_reached and state.room_data_returned
    return state.status == 404 and state.permission_checked and not state.room_data_returned


def room_no_access_responses_carry_no_room_or_task_detail(state: RoomState) -> bool:
    if not state.terminal or state.status != 403:
        return True
    return state.body == "no-access" and not state.room_data_returned and not state.handler_reached


def fmt_room(state: RoomState) -> str:
    return f"roomaccess[{state.case}, status={state.status}, body={state.body or '-'}, authz={state.permission_checked}, data={state.room_data_returned}]"


# ── Machine 2: workstream membership before seat-specific writes ────────

# case -> (actor, membership, seat exists, relation, seat removed)
WORKSTREAM_CASES = {
    "agent-member-own-live": ("agent", "member", True, "own", False),
    "agent-member-own-removed": ("agent", "member", True, "own", True),
    "agent-member-other-live": ("agent", "member", True, "other", False),
    "agent-member-missing-seat": ("agent", "member", False, "none", False),
    "agent-outsider-own-live": ("agent", "outsider", True, "own", False),
    "agent-outsider-missing-seat": ("agent", "outsider", False, "none", False),
    "agent-revoked-own-live": ("agent", "revoked", True, "own", False),
    "helper-member-bound-live": ("helper", "member", True, "bound", False),
    "helper-member-unbound": ("helper", "member", True, "unbound", False),
    "helper-outsider-bound-live": ("helper", "outsider", True, "bound", False),
    "helper-outsider-missing-seat": ("helper", "outsider", False, "none", False),
    "human-member-manageable": ("human", "member", True, "manageable", False),
    "human-member-unmanageable": ("human", "member", True, "unmanageable", False),
    "human-outsider-missing-seat": ("human", "outsider", False, "none", False),
}


@dataclass(frozen=True)
class WorkstreamState:
    case: str
    terminal: bool = False
    status: int = 0
    permission_checked: bool = False
    seat_lookup_performed: bool = False
    seat_oracle_before_permission: bool = False
    ownership_checked: bool = False
    write_committed: bool = False


WORKSTREAM_INITIAL = tuple(WorkstreamState(case) for case in WORKSTREAM_CASES)


def workstream_steps(state: WorkstreamState, mutation: WorkstreamMutation) -> Iterable[tuple[str, WorkstreamState]]:
    if state.terminal:
        return
    actor, membership, seat_exists, relation, removed = WORKSTREAM_CASES[state.case]
    active_member = membership == "member"
    if mutation == "revoked-agent-writes" and actor == "agent" and membership == "revoked":
        active_member = True

    if not active_member:
        if mutation == "seat-before-permission" and not seat_exists:
            yield "mutation reveals seat absence before evaluating room membership", replace(
                state,
                terminal=True,
                status=404,
                seat_lookup_performed=True,
                seat_oracle_before_permission=True,
            )
            return
        yield "room membership is required before any seat existence or ownership detail", replace(
            state,
            terminal=True,
            status=403,
            permission_checked=True,
            seat_lookup_performed=mutation == "seat-before-permission",
        )
        return

    if not seat_exists:
        yield "an authorized member receives seat not-found only after membership is checked", replace(
            state,
            terminal=True,
            status=404,
            permission_checked=True,
            seat_lookup_performed=True,
        )
        return

    ownership_ok = (
        (actor == "agent" and relation == "own")
        or (actor == "helper" and relation == "bound")
        or (actor == "human" and relation == "manageable")
    )
    if mutation == "ownership-check-dropped":
        ownership_ok = True
    if not ownership_ok:
        yield "the actor-specific seat ownership binding or manageability check fails closed", replace(
            state,
            terminal=True,
            status=403 if actor == "human" else 404,
            permission_checked=True,
            seat_lookup_performed=True,
            ownership_checked=True,
        )
        return

    if removed:
        yield "a removed seat remains closed even for its otherwise authorized actor", replace(
            state,
            terminal=True,
            status=409,
            permission_checked=True,
            seat_lookup_performed=True,
            ownership_checked=True,
        )
        return

    yield "an active member writes only its own bound manageable live seat", replace(
        state,
        terminal=True,
        status=204,
        permission_checked=True,
        seat_lookup_performed=True,
        ownership_checked=True,
        write_committed=True,
    )


def workstream_seat_existence_is_not_an_oracle_before_permission(state: WorkstreamState) -> bool:
    if not state.terminal:
        return True
    _actor, membership, _seat_exists, _relation, _removed = WORKSTREAM_CASES[state.case]
    if membership == "member":
        return True
    return (
        state.status == 403
        and state.permission_checked
        and not state.seat_oracle_before_permission
        and not state.write_committed
    )


def revoked_or_absent_membership_cannot_write_workstream_state(state: WorkstreamState) -> bool:
    if not state.terminal:
        return True
    _actor, membership, _seat_exists, _relation, _removed = WORKSTREAM_CASES[state.case]
    if membership == "member":
        return True
    return not state.write_committed and state.status == 403


def workstream_writes_require_the_actor_specific_live_seat_relation(state: WorkstreamState) -> bool:
    if not state.terminal or not state.write_committed:
        return True
    actor, membership, seat_exists, relation, removed = WORKSTREAM_CASES[state.case]
    expected = (
        (actor == "agent" and relation == "own")
        or (actor == "helper" and relation == "bound")
        or (actor == "human" and relation == "manageable")
    )
    return membership == "member" and seat_exists and expected and not removed and state.permission_checked and state.ownership_checked


def workstream_failure_order_never_writes_through_lookup_or_lifecycle_failures(state: WorkstreamState) -> bool:
    if not state.terminal:
        return True
    if state.status in {403, 404, 409}:
        return not state.write_committed
    return state.status == 204 and state.write_committed


def fmt_workstream(state: WorkstreamState) -> str:
    return (
        f"workstream[{state.case}, status={state.status}, authz={state.permission_checked}, "
        f"lookup={state.seat_lookup_performed}, write={state.write_committed}]"
    )


# ── Machine 3: fixed artifact labels ────────────────────────────────────

FIXED_LABELS = {
    "checklist_item": "验收清单条目",
    "encrypted_attachment": "加密附件",
    "link_meta": "链接信息",
}

# case -> (kind, label shape)
ARTIFACT_CASES = {
    "checklist-exact": ("checklist_item", "exact"),
    "checklist-wrong-fixed": ("checklist_item", "wrong-fixed"),
    "checklist-empty": ("checklist_item", "empty"),
    "attachment-exact": ("encrypted_attachment", "exact"),
    "attachment-caller-text": ("encrypted_attachment", "caller-text"),
    "link-exact": ("link_meta", "exact"),
    "link-wrong-fixed": ("link_meta", "wrong-fixed"),
    "link-long-caller-text": ("link_meta", "long-caller-text"),
}


@dataclass(frozen=True)
class ArtifactState:
    case: str
    terminal: bool = False
    accepted: bool = False
    stored_label: str = ""
    caller_text_stored: bool = False


ARTIFACT_INITIAL = tuple(ArtifactState(case) for case in ARTIFACT_CASES)


def _artifact_label(kind: str, shape: str) -> str:
    if shape == "exact":
        return FIXED_LABELS[kind]
    if shape == "wrong-fixed":
        return FIXED_LABELS["link_meta" if kind != "link_meta" else "checklist_item"]
    if shape == "empty":
        return ""
    if shape == "long-caller-text":
        return "caller controlled " + "x" * 70
    return "caller controlled artifact name"


def artifact_steps(state: ArtifactState, mutation: ArtifactMutation) -> Iterable[tuple[str, ArtifactState]]:
    if state.terminal:
        return
    kind, shape = ARTIFACT_CASES[state.case]
    label = _artifact_label(kind, shape)
    fixed = FIXED_LABELS[kind]
    accepted = label == fixed
    stored = fixed if accepted else ""
    caller_text = False
    if mutation == "caller-label-sanitized":
        accepted = bool(label) and len(label) <= 80
        stored = label if accepted else ""
        caller_text = accepted and label != fixed
    elif mutation == "kind-mapping-dropped" and shape == "wrong-fixed":
        accepted = True
        stored = label
        caller_text = True
    yield "validate the artifact label as fixed metadata selected by the closed kind", replace(
        state,
        terminal=True,
        accepted=accepted,
        stored_label=stored,
        caller_text_stored=caller_text,
    )


def artifact_labels_are_exact_fixed_metadata_for_their_kind(state: ArtifactState) -> bool:
    if not state.terminal or not state.accepted:
        return True
    kind, _shape = ARTIFACT_CASES[state.case]
    return state.stored_label == FIXED_LABELS[kind] and not state.caller_text_stored


def wrong_empty_or_caller_supplied_artifact_labels_are_rejected(state: ArtifactState) -> bool:
    if not state.terminal:
        return True
    kind, shape = ARTIFACT_CASES[state.case]
    if shape == "exact":
        return state.accepted and state.stored_label == FIXED_LABELS[kind]
    return not state.accepted and not state.stored_label and not state.caller_text_stored


def fmt_artifact(state: ArtifactState) -> str:
    return f"artifact[{state.case}, accepted={state.accepted}, label={state.stored_label or '-'}, caller={state.caller_text_stored}]"


# ── Machine 4: WebSocket parent_id validation before persistence ────────

# case -> (shape, length)
PARENT_CASES = {
    "absent": ("absent", 0),
    "null": ("null", 0),
    "empty-string": ("string", 0),
    "one-char": ("string", 1),
    "max-128": ("string", 128),
    "over-129": ("string", 129),
    "object": ("object", 0),
    "array": ("array", 0),
    "number": ("number", 0),
}


@dataclass(frozen=True)
class ParentState:
    case: str
    terminal: bool = False
    accepted: bool = False
    error_code: str = ""
    persist_attempted: bool = False
    raw_invalid_value_reached_persistence: bool = False


PARENT_INITIAL = tuple(ParentState(case) for case in PARENT_CASES)


def parent_steps(state: ParentState, mutation: ParentMutation) -> Iterable[tuple[str, ParentState]]:
    if state.terminal:
        return
    shape, length = PARENT_CASES[state.case]
    valid_type = shape in {"absent", "null", "string"}
    valid = valid_type and (shape != "string" or 1 <= length <= 128)
    if mutation == "parent-unvalidated":
        valid = True
    elif mutation == "parent-type-coerced" and shape in {"object", "array", "number"}:
        valid = True

    if not valid:
        yield "invalid parent_id receives the closed websocket error before any persistence lookup", replace(
            state,
            terminal=True,
            error_code="invalid_parent_id",
        )
        return
    invalid_raw = shape not in {"absent", "null", "string"} or (shape == "string" and not 1 <= length <= 128)
    yield "a valid absent null or bounded string parent_id reaches message persistence", replace(
        state,
        terminal=True,
        accepted=True,
        persist_attempted=True,
        raw_invalid_value_reached_persistence=invalid_raw,
    )


def websocket_parent_id_accepts_only_absent_null_or_bounded_strings(state: ParentState) -> bool:
    if not state.terminal or not state.accepted:
        return True
    shape, length = PARENT_CASES[state.case]
    return shape in {"absent", "null"} or (shape == "string" and 1 <= length <= 128)


def invalid_websocket_parent_id_is_rejected_before_persistence(state: ParentState) -> bool:
    if not state.terminal:
        return True
    shape, length = PARENT_CASES[state.case]
    invalid = shape not in {"absent", "null", "string"} or (shape == "string" and not 1 <= length <= 128)
    if not invalid:
        return state.persist_attempted and not state.error_code
    return (
        state.error_code == "invalid_parent_id"
        and not state.accepted
        and not state.persist_attempted
        and not state.raw_invalid_value_reached_persistence
    )


def fmt_parent(state: ParentState) -> str:
    return f"parent[{state.case}, accepted={state.accepted}, error={state.error_code or '-'}, persist={state.persist_attempted}]"


# ── Machine 5: delivery lease/progress conditional write ordering ───────

# case -> (kind, delivery state, owner matches, lease valid, phase, percent kind, percent in range)
DELIVERY_CASES = {
    "ack-pending-valid": ("ack", "pending", True, True, "", "int", True),
    "ack-pending-expired": ("ack", "pending", True, False, "", "int", True),
    "ack-already-acked": ("ack", "acked", True, True, "", "int", True),
    "lease-valid": ("lease", "acked", True, True, "", "int", True),
    "lease-wrong-owner": ("lease", "acked", False, True, "", "int", True),
    "lease-expired": ("lease", "acked", True, False, "", "int", True),
    "progress-valid": ("progress", "acked", True, True, "running", "int", True),
    "progress-bad-phase": ("progress", "acked", True, True, "done", "int", True),
    "progress-bool-percent": ("progress", "acked", True, True, "running", "bool", True),
    "progress-out-of-range": ("progress", "acked", True, True, "running", "int", False),
}


@dataclass(frozen=True)
class DeliveryState:
    case: str
    terminal: bool = False
    accepted: bool = False
    denied: bool = False
    write_committed: bool = False
    invalid_progress_written: bool = False
    response_deadline: str = ""
    response_uses_computed_lease: bool = False
    row_read_back: bool = False


DELIVERY_INITIAL = tuple(DeliveryState(case) for case in DELIVERY_CASES)


def delivery_steps(state: DeliveryState, mutation: DeliveryMutation) -> Iterable[tuple[str, DeliveryState]]:
    if state.terminal:
        return
    kind, delivery_state, owner_ok, lease_valid, phase, percent_kind, percent_in_range = DELIVERY_CASES[state.case]
    owner_ok = owner_ok or mutation == "lease-owner-not-required"
    valid_progress = phase in {"", "queued", "running", "waiting", "finishing"} and percent_kind == "int" and percent_in_range
    if mutation == "invalid-progress-accepted" and kind == "progress":
        valid_progress = True

    if kind == "ack":
        admitted = delivery_state == "pending" and lease_valid
    else:
        admitted = delivery_state == "acked" and owner_ok and lease_valid
    if not admitted:
        yield "stale state wrong ownership or expired lease is denied before mutation", replace(
            state,
            terminal=True,
            denied=True,
        )
        return

    if kind == "progress" and not valid_progress:
        wrote_first = mutation == "validate-progress-after-write"
        yield "invalid progress is denied without an accepted lease-extending write", replace(
            state,
            terminal=True,
            denied=True,
            write_committed=wrote_first,
            invalid_progress_written=wrote_first,
        )
        return

    readback = mutation == "stale-row-readback"
    deadline = "stale-row-deadline" if readback else "computed-write-deadline"
    yield "the conditional lease write succeeds once and the response uses the computed committed deadline", replace(
        state,
        terminal=True,
        accepted=True,
        write_committed=True,
        response_deadline=deadline,
        response_uses_computed_lease=not readback,
        row_read_back=readback,
    )


def delivery_control_denies_stale_state_wrong_owner_or_expired_lease(state: DeliveryState) -> bool:
    if not state.terminal:
        return True
    kind, delivery_state, owner_ok, lease_valid, _phase, _percent_kind, _percent_range = DELIVERY_CASES[state.case]
    if kind == "ack":
        invalid = delivery_state != "pending" or not lease_valid
    else:
        invalid = delivery_state != "acked" or not owner_ok or not lease_valid
    if not invalid:
        return True
    return state.denied and not state.accepted and not state.write_committed


def invalid_progress_is_validated_before_any_lease_extending_write(state: DeliveryState) -> bool:
    if not state.terminal:
        return True
    kind, _delivery_state, _owner_ok, _lease_valid, phase, percent_kind, percent_in_range = DELIVERY_CASES[state.case]
    invalid = kind == "progress" and not (phase in {"", "queued", "running", "waiting", "finishing"} and percent_kind == "int" and percent_in_range)
    if not invalid:
        return True
    return state.denied and not state.accepted and not state.write_committed and not state.invalid_progress_written


def accepted_delivery_control_responses_use_the_computed_committed_lease_deadline(state: DeliveryState) -> bool:
    if not state.terminal or not state.accepted:
        return True
    return (
        state.write_committed
        and state.response_deadline == "computed-write-deadline"
        and state.response_uses_computed_lease
        and not state.row_read_back
    )


def valid_delivery_control_extends_the_lease_exactly_through_the_conditional_write(state: DeliveryState) -> bool:
    if not state.terminal:
        return True
    kind, delivery_state, owner_ok, lease_valid, phase, percent_kind, percent_in_range = DELIVERY_CASES[state.case]
    valid_progress = phase in {"", "queued", "running", "waiting", "finishing"} and percent_kind == "int" and percent_in_range
    should_accept = (delivery_state == "pending" and lease_valid) if kind == "ack" else (
        delivery_state == "acked" and owner_ok and lease_valid and (kind != "progress" or valid_progress)
    )
    return state.accepted == should_accept and state.write_committed == should_accept


def fmt_delivery(state: DeliveryState) -> str:
    return (
        f"delivery[{state.case}, accepted={state.accepted}, denied={state.denied}, write={state.write_committed}, "
        f"deadline={state.response_deadline or '-'}, readback={state.row_read_back}]"
    )


# ── Harness ─────────────────────────────────────────────────────────────


def _room_check(invariant: str, predicate, mutation: RoomMutation = "none"):
    return bfs_check(
        model=ROOM_MODEL if mutation == "none" else f"{ROOM_MODEL}/{mutation}",
        invariant=invariant,
        initial=ROOM_INITIAL,
        successors=lambda state: room_steps(state, mutation),
        holds=predicate,
    )


def _workstream_check(invariant: str, predicate, mutation: WorkstreamMutation = "none"):
    return bfs_check(
        model=WORKSTREAM_MODEL if mutation == "none" else f"{WORKSTREAM_MODEL}/{mutation}",
        invariant=invariant,
        initial=WORKSTREAM_INITIAL,
        successors=lambda state: workstream_steps(state, mutation),
        holds=predicate,
    )


def _artifact_check(invariant: str, predicate, mutation: ArtifactMutation = "none"):
    return bfs_check(
        model=METADATA_MODEL if mutation == "none" else f"{METADATA_MODEL}/{mutation}",
        invariant=invariant,
        initial=ARTIFACT_INITIAL,
        successors=lambda state: artifact_steps(state, mutation),
        holds=predicate,
    )


def _parent_check(invariant: str, predicate, mutation: ParentMutation = "none"):
    return bfs_check(
        model=f"{METADATA_MODEL}-parent" if mutation == "none" else f"{METADATA_MODEL}-parent/{mutation}",
        invariant=invariant,
        initial=PARENT_INITIAL,
        successors=lambda state: parent_steps(state, mutation),
        holds=predicate,
    )


def _delivery_check(invariant: str, predicate, mutation: DeliveryMutation = "none"):
    return bfs_check(
        model=DELIVERY_MODEL if mutation == "none" else f"{DELIVERY_MODEL}/{mutation}",
        invariant=invariant,
        initial=DELIVERY_INITIAL,
        successors=lambda state: delivery_steps(state, mutation),
        holds=predicate,
    )


ROOM_SPECS = (
    ("outsiders cannot distinguish missing from foreign rooms", outsiders_cannot_distinguish_missing_from_foreign_rooms),
    ("room permission is evaluated before existence or data", room_permission_is_evaluated_before_existence_or_data),
    ("authorized existing rooms reach handlers and missing rooms are not-found after authz", authorized_existing_rooms_reach_handlers_and_missing_rooms_are_not_found_after_authz),
    ("room no-access responses carry no room or task detail", room_no_access_responses_carry_no_room_or_task_detail),
)

WORKSTREAM_SPECS = (
    ("workstream seat existence is not an oracle before permission", workstream_seat_existence_is_not_an_oracle_before_permission),
    ("revoked or absent membership cannot write workstream state", revoked_or_absent_membership_cannot_write_workstream_state),
    ("workstream writes require the actor-specific live seat relation", workstream_writes_require_the_actor_specific_live_seat_relation),
    ("workstream failure order never writes through lookup or lifecycle failures", workstream_failure_order_never_writes_through_lookup_or_lifecycle_failures),
)

ARTIFACT_SPECS = (
    ("artifact labels are exact fixed metadata for their kind", artifact_labels_are_exact_fixed_metadata_for_their_kind),
    ("wrong empty or caller-supplied artifact labels are rejected", wrong_empty_or_caller_supplied_artifact_labels_are_rejected),
)

PARENT_SPECS = (
    ("websocket parent id accepts only absent null or bounded strings", websocket_parent_id_accepts_only_absent_null_or_bounded_strings),
    ("invalid websocket parent id is rejected before persistence", invalid_websocket_parent_id_is_rejected_before_persistence),
)

DELIVERY_SPECS = (
    ("delivery control denies stale state wrong owner or expired lease", delivery_control_denies_stale_state_wrong_owner_or_expired_lease),
    ("invalid progress is validated before any lease-extending write", invalid_progress_is_validated_before_any_lease_extending_write),
    ("accepted delivery control responses use the computed committed lease deadline", accepted_delivery_control_responses_use_the_computed_committed_lease_deadline),
    ("valid delivery control extends the lease exactly through the conditional write", valid_delivery_control_extends_the_lease_exactly_through_the_conditional_write),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [(_room_check(name, predicate), fmt_room, "proved") for name, predicate in ROOM_SPECS]
        checks.extend((_workstream_check(name, predicate), fmt_workstream, "proved") for name, predicate in WORKSTREAM_SPECS)
        checks.extend((_artifact_check(name, predicate), fmt_artifact, "proved") for name, predicate in ARTIFACT_SPECS)
        checks.extend((_parent_check(name, predicate), fmt_parent, "proved") for name, predicate in PARENT_SPECS)
        checks.extend((_delivery_check(name, predicate), fmt_delivery, "proved") for name, predicate in DELIVERY_SPECS)
        return checks

    room_variants = (
        ("room-existence-first", "mutation exposing missing rooms before authz reopens the existence oracle", outsiders_cannot_distinguish_missing_from_foreign_rooms),
        ("outsider-allowed", "mutation allowing outsiders leaks approval or task data", outsiders_cannot_distinguish_missing_from_foreign_rooms),
        ("missing-reveals-detail", "mutation changing missing-room detail breaks response indistinguishability", outsiders_cannot_distinguish_missing_from_foreign_rooms),
    )
    workstream_variants = (
        ("seat-before-permission", "mutation looking up seats before permission reopens the seat oracle", workstream_seat_existence_is_not_an_oracle_before_permission),
        ("revoked-agent-writes", "mutation treating revoked membership as active enables forbidden writes", revoked_or_absent_membership_cannot_write_workstream_state),
        ("ownership-check-dropped", "mutation dropping ownership enables cross-seat writes", workstream_writes_require_the_actor_specific_live_seat_relation),
    )
    artifact_variants = (
        ("caller-label-sanitized", "mutation restoring sanitized caller labels admits attacker-controlled metadata", artifact_labels_are_exact_fixed_metadata_for_their_kind),
        ("kind-mapping-dropped", "mutation dropping kind mapping accepts wrong fixed labels", wrong_empty_or_caller_supplied_artifact_labels_are_rejected),
    )
    parent_variants = (
        ("parent-unvalidated", "mutation removing parent validation sends invalid values to persistence", invalid_websocket_parent_id_is_rejected_before_persistence),
        ("parent-type-coerced", "mutation coercing parent types breaks the closed websocket input boundary", websocket_parent_id_accepts_only_absent_null_or_bounded_strings),
    )
    delivery_variants = (
        ("validate-progress-after-write", "mutation validating progress after the write leaves a partial lease mutation", invalid_progress_is_validated_before_any_lease_extending_write),
        ("invalid-progress-accepted", "mutation accepting invalid progress violates the closed payload boundary", valid_delivery_control_extends_the_lease_exactly_through_the_conditional_write),
        ("stale-row-readback", "mutation using readback state can return a stale lease deadline", accepted_delivery_control_responses_use_the_computed_committed_lease_deadline),
        ("lease-owner-not-required", "mutation dropping lease ownership enables cross-connection control", delivery_control_denies_stale_state_wrong_owner_or_expired_lease),
    )

    checks = []
    for mutation, invariant, predicate in room_variants:
        checks.append((_room_check(invariant, predicate, mutation), fmt_room, "counterexample"))
    for mutation, invariant, predicate in workstream_variants:
        checks.append((_workstream_check(invariant, predicate, mutation), fmt_workstream, "counterexample"))
    for mutation, invariant, predicate in artifact_variants:
        checks.append((_artifact_check(invariant, predicate, mutation), fmt_artifact, "counterexample"))
    for mutation, invariant, predicate in parent_variants:
        checks.append((_parent_check(invariant, predicate, mutation), fmt_parent, "counterexample"))
    for mutation, invariant, predicate in delivery_variants:
        checks.append((_delivery_check(invariant, predicate, mutation), fmt_delivery, "counterexample"))
    return checks
