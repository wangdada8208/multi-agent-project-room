"""Model 47 — Wave 102B dialogue authorization, persistence, and loop deadline boundaries.

Grounding (real source at origin/main a1a9e07, after Wave 102B PR #314):

- ``backend/app/a2a/dialogue_common.py`` checks the caller's explicit room
  permission before loading the room row in ``_require_dialogue_room_role``.
  Only owner/member may mutate dialogues; ``dialogues/status`` additionally
  admits viewer.  Missing permission therefore produces the same 403 whether
  the room exists or not.  Active hub transport is mandatory.  The bounded
  text/int/participant validators reject wrong types before registry mutation.
- ``backend/app/a2a/dialogue_rpc.py`` binds ``sender_id`` and ``sender_name``
  to the authenticated username, rejects inactive/expired/exhausted dialogues
  and non-participant sender/target names, and, crucially, checks the
  persistence marker before incrementing ``current_turn`` or broadcasting.
  ``_save_room_message`` returns ``content=None`` plus a persistence marker for
  encrypted refusal or storage failure, so a ghost plaintext frame must not fan
  out.
- ``backend/app/a2a/dialogue_loop.py`` resolves exactly one agent identity,
  revalidates executor and creator room roles before and after the remote
  call, caps ``asyncio.wait_for`` by the dialogue's hard ``expires_at``, ends
  without broadcast on persistence markers, and always emits the terminal
  notification, drops ``RUNNING_LOOPS``, and schedules cleanup in ``finally``.

Finite scope: authorization uses the production role matrix and room states.
Because production permission rows are foreign-key backed, a missing room is
modeled only with no permission row.  Manual sends use one dialogue with turn
limit two; this is enough to cross the exact expired/max-turn/persistence
ordering boundaries.  The automatic loop uses one remote participant and a
two-round cap, with symbolic remote durations that either fit or exceed the
remaining deadline.  Wall-clock time is normalized to integer seconds.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from itertools import product
from typing import Iterable, Literal

from modelcheck import bfs_check

ACCESS_MODEL = "dialogue-permission-first-hub-room-boundary"
MANUAL_MODEL = "dialogue-manual-persistence-and-turn-boundary"
AUTO_MODEL = "dialogue-auto-identity-deadline-and-cleanup-boundary"

AccessMutation = Literal[
    "none",
    "room-probe-before-permission",
    "missing-room-oracle",
    "viewer-write-allowed",
    "xmtp-room-accepted",
]
ManualMutation = Literal[
    "none",
    "oversized-input-coerced",
    "impersonation-allowed",
    "expired-send-allowed",
    "turn-limit-ignored",
    "nonparticipant-allowed",
    "persistence-failure-broadcasts",
    "encrypted-refusal-broadcasts",
    "turn-increment-before-persistence",
]
AutoMutation = Literal[
    "none",
    "xmtp-remote-egress",
    "missing-identity-calls-remote",
    "post-response-permission-skipped",
    "remote-deadline-uncapped",
    "persistence-failure-auto-broadcasts",
    "final-cleanup-skipped",
    "max-turns-ignored",
]


# ── Machine 1: permission-first room authorization ───────────────────────


ACCESS_OPERATIONS = ("run", "send", "end", "status")
ACCESS_PERMISSIONS = ("none", "viewer", "member", "owner")
ACCESS_ROOM_KINDS = ("missing", "hub_active", "xmtp_active", "hub_inactive")


@dataclass(frozen=True)
class AccessState:
    operation: str
    permission: str
    room_kind: str
    stage: str = "entry"  # entry / permission-accepted / terminal
    permission_touched: bool = False
    room_touched: bool = False
    registry_mutated: bool = False
    status_code: int = 0
    outcome: str = ""  # permission-denied / room-denied / success
    terminal: bool = False


def _access_initial() -> tuple[AccessState, ...]:
    states = []
    for operation, permission, room_kind in product(ACCESS_OPERATIONS, ACCESS_PERMISSIONS, ACCESS_ROOM_KINDS):
        # Permission rows are FK-backed in production: a missing room cannot
        # have a permission row for anyone.  Do not model impossible states.
        if room_kind == "missing" and permission != "none":
            continue
        states.append(AccessState(operation, permission, room_kind))
    return tuple(states)


ACCESS_INITIAL = _access_initial()


def _access_terminal(state: AccessState, *, status: int, outcome: str, **updates) -> AccessState:
    return replace(state, stage="terminal", terminal=True, status_code=status, outcome=outcome, **updates)


def _access_steps(state: AccessState, mutation: AccessMutation) -> Iterable[tuple[str, AccessState]]:
    if state.terminal:
        return

    if state.stage == "entry":
        allow_viewer = state.operation == "status"
        allowed_roles = {"owner", "member", "viewer"} if allow_viewer else {"owner", "member"}
        if mutation == "viewer-write-allowed":
            allowed_roles = {"owner", "member", "viewer"}
        permission_ok = state.permission in allowed_roles
        probe_before = mutation == "room-probe-before-permission"
        next_state = replace(
            state,
            stage="permission-accepted" if permission_ok else "terminal",
            permission_touched=True,
            room_touched=probe_before,
            terminal=not permission_ok,
        )
        if not permission_ok:
            if mutation == "missing-room-oracle" and state.room_kind == "missing":
                yield "mutation: the room row is probed first and a missing room becomes a 404 oracle", _access_terminal(
                    next_state,
                    status=404,
                    outcome="room-denied",
                    room_touched=True,
                )
            else:
                action = "permission is checked first and missing or insufficient permission fails with 403"
                if probe_before:
                    action = "mutation: the room row is probed before the permission decision"
                yield action, _access_terminal(
                    next_state,
                    status=403,
                    outcome="permission-denied",
                )
            return
        yield "an explicit owner/member permission, or viewer for status, passes before any room-row access", next_state
        return

    if state.stage == "permission-accepted":
        next_state = replace(state, room_touched=True)
        if state.room_kind == "missing":
            yield "only after authorization does the room lookup produce 404 for an authorized principal", _access_terminal(
                next_state,
                status=404,
                outcome="room-denied",
            )
            return
        if state.room_kind in {"xmtp_active", "hub_inactive"}:
            if mutation == "xmtp-room-accepted" and state.room_kind == "xmtp_active":
                yield "mutation: an XMTP room is admitted to the hub dialogue surface", _access_terminal(
                    next_state,
                    status=200,
                    outcome="success",
                    registry_mutated=state.operation != "status",
                )
            else:
                yield "inactive or non-hub transport is rejected with 403 after authorization", _access_terminal(
                    next_state,
                    status=403,
                    outcome="room-denied",
                )
            return
        yield "the active hub room admits exactly the operation permitted by the role matrix", _access_terminal(
            next_state,
            status=200,
            outcome="success",
            registry_mutated=state.operation != "status",
        )


def permission_denials_never_touch_the_room_row(state: AccessState) -> bool:
    return not (state.outcome == "permission-denied" and state.room_touched)


def missing_room_without_permission_is_not_a_404_oracle(state: AccessState) -> bool:
    if state.room_kind == "missing" and state.permission == "none" and state.terminal:
        return state.status_code == 403 and state.outcome == "permission-denied"
    return True


def xmtp_or_inactive_rooms_never_enter_hub_dialogues(state: AccessState) -> bool:
    if state.room_kind in {"xmtp_active", "hub_inactive"} and state.terminal:
        return state.status_code == 403 and state.outcome != "success"
    return True


def viewers_cannot_mutate_dialogue_state(state: AccessState) -> bool:
    if state.permission == "viewer" and state.operation != "status" and state.terminal:
        return state.status_code == 403 and not state.registry_mutated
    return True


def successful_access_matches_the_exact_role_and_room_matrix(state: AccessState) -> bool:
    if not state.terminal or state.outcome != "success":
        return True
    required = {"viewer", "member", "owner"} if state.operation == "status" else {"member", "owner"}
    return (
        state.permission in required
        and state.room_kind == "hub_active"
        and state.permission_touched
        and state.room_touched
        and state.registry_mutated == (state.operation != "status")
    )


def fmt_access(state: AccessState) -> str:
    return (
        f"access[{state.operation}, perm={state.permission}, room={state.room_kind}, stage={state.stage}, "
        f"status={state.status_code}, outcome={state.outcome}, roomTouched={state.room_touched}, mutated={state.registry_mutated}]"
    )


# ── Machine 2: manual dialogue validation, persistence, and turn ordering ──


INPUT_CASES = ("valid", "oversized_content", "nonstring_content", "missing_sender")
LIFECYCLES = ("active", "expired", "max_turns", "ended")
SENDER_CASES = ("valid", "impersonator", "nonparticipant", "target_outside")
PERSISTENCE_CASES = ("ok", "failed", "refused_encrypted")


@dataclass(frozen=True)
class ManualState:
    input_case: str
    lifecycle: str
    sender_case: str
    persistence_case: str
    stage: str = "input"  # input / identity / lifecycle / participants / persistence / terminal
    turn: int = 0
    max_turns: int = 2
    status: str = "active"
    reason: str = ""
    outcome: str = ""
    error: str = ""
    terminal: bool = False
    input_rejected: bool = False
    dialogue_mutated: bool = False
    persistence_attempted: bool = False
    persistence_marker: str = ""
    broadcast_count: int = 0
    plaintext_broadcast: bool = False
    null_content_broadcast: bool = False
    impersonation_passed: bool = False
    nonparticipant_passed: bool = False


def _manual_initial() -> tuple[ManualState, ...]:
    states = []
    for input_case, lifecycle, sender_case, persistence_case in product(
        INPUT_CASES, LIFECYCLES, SENDER_CASES, PERSISTENCE_CASES
    ):
        turn = 2 if lifecycle == "max_turns" else 0
        status = "ended" if lifecycle == "ended" else "active"
        states.append(ManualState(input_case, lifecycle, sender_case, persistence_case, turn=turn, status=status))
    return tuple(states)


MANUAL_INITIAL = _manual_initial()


def _manual_terminal(state: ManualState, outcome: str, error: str, **updates) -> ManualState:
    return replace(state, stage="terminal", terminal=True, outcome=outcome, error=error, **updates)


def _manual_steps(state: ManualState, mutation: ManualMutation) -> Iterable[tuple[str, ManualState]]:
    if state.terminal:
        return

    if state.stage == "input":
        bad_input = state.input_case in {"oversized_content", "nonstring_content", "missing_sender"}
        if bad_input and not (
            mutation == "oversized-input-coerced" and state.input_case in {"oversized_content", "nonstring_content"}
        ):
            yield "bounded text validation rejects oversized wrong-type or missing input before registry mutation", _manual_terminal(
                state,
                "rejected",
                "input-400",
                input_rejected=True,
            )
            return
        action = "bounded input validation accepts only string fields inside their exact character limits"
        if bad_input:
            action = "mutation: oversized or non-string input is coerced and accepted"
        yield action, replace(state, stage="identity")
        return

    if state.stage == "identity":
        if state.sender_case == "impersonator" and mutation != "impersonation-allowed":
            yield "sender id and sender name must both derive from the authenticated username", _manual_terminal(
                state,
                "rejected",
                "impersonation-403",
            )
            return
        action = "the sender identity is bound to the authenticated account before lifecycle checks"
        if state.sender_case == "impersonator":
            action = "mutation: another user's sender identity is accepted"
        yield action, replace(
            state,
            stage="lifecycle",
            impersonation_passed=state.sender_case == "impersonator",
        )
        return

    if state.stage == "lifecycle":
        if state.lifecycle == "ended":
            yield "an already ended dialogue rejects the send without further mutation", _manual_terminal(
                state,
                "rejected",
                "dialogue-inactive",
            )
            return
        if state.lifecycle == "expired" and mutation != "expired-send-allowed":
            yield "reaching expires_at ends the dialogue and rejects the send before persistence", _manual_terminal(
                state,
                "rejected",
                "dialogue-inactive",
                status="ended",
                reason="expired",
                dialogue_mutated=True,
            )
            return
        if state.lifecycle == "max_turns" and mutation != "turn-limit-ignored":
            yield "reaching max_turns ends the dialogue and rejects the send before persistence", _manual_terminal(
                state,
                "rejected",
                "dialogue-inactive",
                status="ended",
                reason="max_turns_reached",
                dialogue_mutated=True,
            )
            return
        action = "an active unexpired dialogue below its turn cap reaches participant validation"
        if state.lifecycle == "expired":
            action = "mutation: an expired dialogue is allowed to continue"
        elif state.lifecycle == "max_turns":
            action = "mutation: a turn-cap-exhausted dialogue is allowed to continue"
        yield action, replace(state, stage="participants")
        return

    if state.stage == "participants":
        outside = state.sender_case in {"nonparticipant", "target_outside"}
        if outside and mutation != "nonparticipant-allowed":
            yield "sender and target must both be case-insensitive dialogue participants", _manual_terminal(
                state,
                "rejected",
                "outside-participant",
            )
            return
        action = "sender and target participant membership is proved before persistence"
        if outside:
            action = "mutation: a sender or target outside the participant set is accepted"
        yield action, replace(state, stage="persistence", nonparticipant_passed=outside)
        return

    if state.stage == "persistence":
        incremented_early = mutation == "turn-increment-before-persistence"
        base = replace(
            state,
            persistence_attempted=True,
            turn=state.turn + (1 if incremented_early else 0),
            dialogue_mutated=state.dialogue_mutated or incremented_early,
        )
        if state.persistence_case in {"failed", "refused_encrypted"}:
            marker = state.persistence_case
            broadcast_mutated = (
                mutation == "persistence-failure-broadcasts" and marker == "failed"
            ) or (
                mutation == "encrypted-refusal-broadcasts" and marker == "refused_encrypted"
            )
            if broadcast_mutated:
                yield "mutation: a persistence failure or encrypted refusal still fans out plaintext", _manual_terminal(
                    base,
                    "rejected",
                    marker,
                    persistence_marker=marker,
                    broadcast_count=2,
                    plaintext_broadcast=True,
                )
            else:
                yield "the persistence marker raises before turn increment and before either broadcast", _manual_terminal(
                    base,
                    "rejected",
                    marker,
                    persistence_marker=marker,
                )
            return

        new_turn = base.turn + (0 if incremented_early else 1)
        ending = new_turn >= state.max_turns
        yield "only a persisted message increments the turn and then both room frames may broadcast", _manual_terminal(
            base,
            "sent",
            "",
            turn=new_turn,
            status="ending" if ending else "active",
            dialogue_mutated=True,
            broadcast_count=2,
            plaintext_broadcast=True,
        )


def invalid_input_never_mutates_persists_or_broadcasts(state: ManualState) -> bool:
    bad_input = state.input_case in {"oversized_content", "nonstring_content", "missing_sender"}
    if bad_input and state.stage not in {"input", "terminal"}:
        return False
    if not state.input_rejected:
        return True
    return (
        not state.dialogue_mutated
        and not state.persistence_attempted
        and state.broadcast_count == 0
        and state.turn == (2 if state.lifecycle == "max_turns" else 0)
    )


def sender_impersonation_never_reaches_persistence_or_broadcast(state: ManualState) -> bool:
    if state.sender_case != "impersonator":
        return True
    if state.error == "impersonation-403":
        return not state.persistence_attempted and state.broadcast_count == 0
    return not state.impersonation_passed


def expired_dialogues_close_without_sending(state: ManualState) -> bool:
    if state.lifecycle != "expired" or not state.terminal or state.input_rejected or state.error == "impersonation-403":
        return True
    return (
        state.error == "dialogue-inactive"
        and state.status == "ended"
        and state.reason == "expired"
        and not state.persistence_attempted
        and state.broadcast_count == 0
    )


def exhausted_dialogues_close_at_max_turns_without_sending(state: ManualState) -> bool:
    if state.lifecycle != "max_turns" or not state.terminal or state.input_rejected or state.error == "impersonation-403":
        return True
    return (
        state.error == "dialogue-inactive"
        and state.status == "ended"
        and state.reason == "max_turns_reached"
        and state.turn == 2
        and not state.persistence_attempted
        and state.broadcast_count == 0
    )


def nonparticipants_never_send_or_receive_dialogue_frames(state: ManualState) -> bool:
    if state.sender_case not in {"nonparticipant", "target_outside"}:
        return True
    return not state.nonparticipant_passed and not state.plaintext_broadcast


def persistence_failure_never_broadcasts_plaintext(state: ManualState) -> bool:
    if state.persistence_case != "failed" or not state.persistence_attempted:
        return True
    return state.broadcast_count == 0 and not state.plaintext_broadcast and not state.null_content_broadcast


def encrypted_refusal_never_enters_hub_broadcast(state: ManualState) -> bool:
    if state.persistence_case != "refused_encrypted" or not state.persistence_attempted:
        return True
    return state.broadcast_count == 0 and not state.plaintext_broadcast and not state.null_content_broadcast


def failed_persistence_never_increments_the_dialogue_turn(state: ManualState) -> bool:
    if state.persistence_case not in {"failed", "refused_encrypted"} or not state.persistence_attempted:
        return True
    return state.turn == (2 if state.lifecycle == "max_turns" else 0)


def accepted_manual_send_has_the_exact_success_shape(state: ManualState) -> bool:
    if state.outcome != "sent":
        return True
    return (
        state.input_case == "valid"
        and state.lifecycle == "active"
        and state.sender_case == "valid"
        and state.persistence_case == "ok"
        and state.turn == 1
        and state.broadcast_count == 2
        and state.plaintext_broadcast
        and state.status == "active"
    )


def fmt_manual(state: ManualState) -> str:
    return (
        f"manual[{state.input_case},{state.lifecycle},{state.sender_case},{state.persistence_case}, "
        f"stage={state.stage}, turn={state.turn}/{state.max_turns}, status={state.status}, reason={state.reason}, "
        f"err={state.error}, persist={state.persistence_attempted}/{state.persistence_marker}, "
        f"broadcasts={state.broadcast_count}, plaintext={state.plaintext_broadcast}]"
    )


# ── Machine 3: automatic loop identity, reauthorization, deadline, cleanup ──


AUTO_SCENARIOS = (
    "hub_success",
    "hub_consensus",
    "xmtp_room",
    "inactive_room",
    "executor_missing",
    "executor_ambiguous",
    "creator_revoked_before",
    "permission_revoked_after_remote",
    "slow_remote",
    "persistence_failed",
    "persistence_encrypted",
    "missing_expiry_legacy",
    "max_turns_exhausted",
)


@dataclass(frozen=True)
class AutoState:
    scenario: str
    stage: str = "turn-start"
    # turn-start / identity / pre-auth / deadline / remote / post-auth / persist / finish / terminal
    status: str = "active"
    reason: str = ""
    round_num: int = 0
    max_turns: int = 2
    now: int = 0
    expires_at: int = 120
    expiry_was_missing: bool = False
    remote_duration: int = 10
    remote_calls: int = 0
    remote_wait_cap: int = 0
    remote_completed: bool = False
    remote_completed_after_deadline: bool = False
    pre_permission_checks: int = 0
    post_permission_checks: int = 0
    persistence_attempted: bool = False
    persistence_marker: str = ""
    turns_recorded: int = 0
    message_broadcasts: int = 0
    plaintext_broadcast: bool = False
    end_broadcasts: int = 0
    running_slot: bool = True
    cleanup_scheduled: bool = False
    terminal: bool = False
    finish_entered: bool = False


def _auto_initial() -> tuple[AutoState, ...]:
    states = []
    for scenario in AUTO_SCENARIOS:
        expiry = 0 if scenario == "missing_expiry_legacy" else 120
        duration = 130 if scenario == "slow_remote" else 10
        max_turns = 1 if scenario == "max_turns_exhausted" else 2
        states.append(AutoState(scenario, expires_at=expiry, remote_duration=duration, max_turns=max_turns))
    return tuple(states)


AUTO_INITIAL = _auto_initial()


def _auto_finish(state: AutoState, mutation: AutoMutation, action: str) -> tuple[str, AutoState]:
    if mutation == "final-cleanup-skipped":
        return action, replace(
            state,
            stage="terminal",
            terminal=True,
            finish_entered=True,
            end_broadcasts=0,
            running_slot=True,
            cleanup_scheduled=False,
        )
    return action, replace(
        state,
        stage="terminal",
        terminal=True,
        finish_entered=True,
        end_broadcasts=1,
        running_slot=False,
        cleanup_scheduled=True,
    )


def _auto_end(state: AutoState, mutation: AutoMutation, status: str, reason: str, action: str) -> tuple[str, AutoState]:
    return _auto_finish(replace(state, status=status, reason=reason, stage="finish"), mutation, action)


def _auto_steps(state: AutoState, mutation: AutoMutation) -> Iterable[tuple[str, AutoState]]:
    if state.terminal:
        return

    if state.stage == "turn-start":
        if state.status != "active":
            yield _auto_finish(state, mutation, "the loop sees a non-active status and enters its terminal cleanup")
            return
        if state.expires_at and state.now >= state.expires_at:
            yield _auto_end(state, mutation, "expired", "duration_expired", "the hard expiry boundary ends the loop before another turn")
            return
        yield "an active unexpired dialogue starts one bounded participant turn", replace(state, stage="identity")
        return

    if state.stage == "identity":
        missing = state.scenario in {"executor_missing", "executor_ambiguous"}
        if missing and mutation != "missing-identity-calls-remote":
            yield _auto_end(
                state,
                mutation,
                "ended",
                "agent_identity_missing",
                "zero or multiple matching agent identities end the loop before any remote call",
            )
            return
        action = "exactly one agent identity is resolved before executor authorization"
        if missing:
            action = "mutation: a missing or ambiguous agent identity still reaches remote execution"
        yield action, replace(state, stage="pre-auth")
        return

    if state.stage == "pre-auth":
        unsafe_room = state.scenario in {"xmtp_room", "inactive_room"}
        revoked = state.scenario == "creator_revoked_before"
        if unsafe_room and not (mutation == "xmtp-remote-egress" and state.scenario == "xmtp_room"):
            yield _auto_end(
                state,
                mutation,
                "ended",
                "access_revoked",
                "executor or creator authorization rejects inactive and non-hub rooms before prompt egress",
            )
            return
        if revoked:
            yield _auto_end(
                state,
                mutation,
                "ended",
                "access_revoked",
                "creator authorization is revalidated before prompt egress",
            )
            return
        action = "executor and creator role checks pass before prompt construction"
        if state.scenario == "xmtp_room":
            action = "mutation: an XMTP room passes the pre-egress authorization boundary"
        yield action, replace(state, stage="deadline", pre_permission_checks=state.pre_permission_checks + 1)
        return

    if state.stage == "deadline":
        if state.expires_at == 0:
            yield "a legacy entry missing expires_at receives the same 300 second outer bound", replace(
                state,
                expires_at=state.now + 300,
                expiry_was_missing=True,
            )
            return
        remaining = state.expires_at - state.now
        if remaining <= 0:
            yield _auto_end(state, mutation, "expired", "duration_expired", "no remote call starts after the dialogue deadline")
            return
        yield "asyncio.wait_for is armed with the exact positive time remaining until expires_at", replace(
            state,
            stage="remote",
            remote_wait_cap=remaining,
        )
        return

    if state.stage == "remote":
        capped = mutation != "remote-deadline-uncapped"
        call_finished = state.remote_duration <= state.remote_wait_cap or not capped
        completion_time = state.now + state.remote_duration if call_finished else state.expires_at
        after_deadline = completion_time > state.expires_at
        if not call_finished:
            yield "the remote call exceeds its deadline and wait_for expires the dialogue without a response", replace(
                state,
                stage="finish",
                now=state.expires_at,
                remote_calls=state.remote_calls + 1,
                status="expired",
                reason="duration_expired",
            )
            return
        action = "the remote response returns inside the dialogue deadline"
        if after_deadline:
            action = "mutation: the remote response is allowed to complete after expires_at"
        yield action, replace(
            state,
            stage="post-auth",
            now=completion_time,
            remote_calls=state.remote_calls + 1,
            remote_completed=True,
            remote_completed_after_deadline=after_deadline,
        )
        return

    if state.stage == "post-auth":
        if state.now >= state.expires_at:
            yield _auto_end(state, mutation, "expired", "duration_expired", "a response at or after expiry is never persisted")
            return
        revoked_after = state.scenario == "permission_revoked_after_remote"
        if mutation == "post-response-permission-skipped":
            yield "mutation: post-response executor and creator revalidation is skipped", replace(
                state,
                stage="persist",
            )
            return
        if revoked_after:
            yield _auto_end(
                state,
                mutation,
                "ended",
                "access_revoked",
                "post-response role revalidation stops persistence after revocation",
            )
            return
        yield "executor and creator roles are revalidated after the remote response", replace(
            state,
            stage="persist",
            post_permission_checks=state.post_permission_checks + 1,
        )
        return

    if state.stage == "persist":
        failure = state.scenario in {"persistence_failed", "persistence_encrypted"}
        marker = "failed" if state.scenario == "persistence_failed" else "refused_encrypted" if state.scenario == "persistence_encrypted" else ""
        base = replace(state, persistence_attempted=True, persistence_marker=marker)
        if failure:
            if mutation == "persistence-failure-auto-broadcasts":
                yield _auto_end(
                    replace(base, message_broadcasts=1, plaintext_broadcast=True),
                    mutation,
                    "ended",
                    "persistence_failed" if marker == "failed" else "encrypted_room",
                    "mutation: the automatic loop broadcasts a message despite the persistence marker",
                )
            else:
                yield _auto_end(
                    base,
                    mutation,
                    "ended",
                    "persistence_failed" if marker == "failed" else "encrypted_room",
                    "the automatic loop ends on the persistence marker before message broadcast",
                )
            return

        turns = state.turns_recorded + 1
        round_after = state.round_num + 1
        consensus = state.scenario == "hub_consensus"
        next_state = replace(
            base,
            turns_recorded=turns,
            round_num=round_after,
            message_broadcasts=state.message_broadcasts + 1,
            plaintext_broadcast=True,
        )
        if consensus:
            yield _auto_end(next_state, mutation, "ended", "consensus", "a consensus response is persisted broadcast and terminal")
            return
        if round_after >= state.max_turns:
            if mutation == "max-turns-ignored":
                yield "mutation: the configured round cap is ignored and another round starts", replace(
                    next_state,
                    stage="turn-start",
                    max_turns=state.max_turns + 1,
                )
            else:
                yield _auto_end(next_state, mutation, "ended", "max_turns_reached", "the configured round cap ends the loop")
            return
        yield "a non-consensus persisted turn is broadcast and the next bounded round begins", replace(
            next_state,
            stage="turn-start",
        )
        return

    if state.stage == "finish":
        if state.status == "active":
            yield _auto_end(state, mutation, "ended", "max_turns_reached", "fallthrough after the round loop ends as max turns")
            return
        yield _auto_finish(state, mutation, "the finally block emits the terminal notice drops the running slot and schedules cleanup")


def xmtp_or_revoked_dialogue_never_egresses_remote_prompt(state: AutoState) -> bool:
    if state.scenario not in {"xmtp_room", "inactive_room", "creator_revoked_before"}:
        return True
    return state.remote_calls == 0 and not state.plaintext_broadcast and not state.persistence_attempted


def exactly_one_agent_identity_is_required_before_remote_execution(state: AutoState) -> bool:
    if state.scenario not in {"executor_missing", "executor_ambiguous"}:
        return True
    return state.remote_calls == 0 and state.reason == "agent_identity_missing" if state.terminal else state.remote_calls == 0


def every_persisted_auto_turn_passes_pre_and_post_response_authorization(state: AutoState) -> bool:
    if state.turns_recorded == 0:
        return True
    return state.pre_permission_checks >= 1 and state.post_permission_checks >= 1


def remote_execution_never_outlives_expires_at(state: AutoState) -> bool:
    if not state.remote_completed:
        return True
    return not state.remote_completed_after_deadline and state.now < state.expires_at


def auto_persistence_failure_never_broadcasts_message_plaintext(state: AutoState) -> bool:
    if state.scenario not in {"persistence_failed", "persistence_encrypted"} or not state.persistence_attempted:
        return True
    return state.message_broadcasts == 0 and not state.plaintext_broadcast and state.status == "ended"


def automatic_loop_rounds_stay_inside_the_configured_cap(state: AutoState) -> bool:
    return state.turns_recorded <= (2 if state.scenario != "max_turns_exhausted" else 1)


def automatic_loop_finally_cleans_up_after_every_exit(state: AutoState) -> bool:
    if not state.terminal:
        return True
    return state.finish_entered and state.end_broadcasts == 1 and not state.running_slot and state.cleanup_scheduled


def successful_auto_loop_has_exact_persistence_broadcast_and_terminal_shape(state: AutoState) -> bool:
    if state.scenario not in {"hub_success", "hub_consensus"} or not state.terminal:
        return True
    expected_turns = 1 if state.scenario == "hub_consensus" else 2
    expected_reason = "consensus" if state.scenario == "hub_consensus" else "max_turns_reached"
    return (
        state.turns_recorded == expected_turns
        and state.reason == expected_reason
        and state.message_broadcasts == expected_turns
        and state.end_broadcasts == 1
        and not state.running_slot
        and state.cleanup_scheduled
    )


def fmt_auto(state: AutoState) -> str:
    return (
        f"auto[{state.scenario}, stage={state.stage}, status={state.status}/{state.reason}, round={state.round_num}/{state.max_turns}, "
        f"now={state.now}, exp={state.expires_at}, remote=(calls={state.remote_calls},cap={state.remote_wait_cap},late={state.remote_completed_after_deadline}), "
        f"checks={state.pre_permission_checks}/{state.post_permission_checks}, turns={state.turns_recorded}, "
        f"msgB={state.message_broadcasts}, endB={state.end_broadcasts}, slot={state.running_slot}, cleanup={state.cleanup_scheduled}]"
    )


# ── Harness ──


def _access_check(invariant: str, predicate, mutation: AccessMutation = "none"):
    return bfs_check(
        model=ACCESS_MODEL if mutation == "none" else f"{ACCESS_MODEL}/{mutation}",
        invariant=invariant,
        initial=ACCESS_INITIAL,
        successors=lambda state: _access_steps(state, mutation),
        holds=predicate,
    )


def _manual_check(invariant: str, predicate, mutation: ManualMutation = "none"):
    return bfs_check(
        model=MANUAL_MODEL if mutation == "none" else f"{MANUAL_MODEL}/{mutation}",
        invariant=invariant,
        initial=MANUAL_INITIAL,
        successors=lambda state: _manual_steps(state, mutation),
        holds=predicate,
    )


def _auto_check(invariant: str, predicate, mutation: AutoMutation = "none"):
    return bfs_check(
        model=AUTO_MODEL if mutation == "none" else f"{AUTO_MODEL}/{mutation}",
        invariant=invariant,
        initial=AUTO_INITIAL,
        successors=lambda state: _auto_steps(state, mutation),
        holds=predicate,
    )


ACCESS_SPECS = (
    ("permission denials never touch the room row", permission_denials_never_touch_the_room_row),
    ("a missing room without permission is never a 404 existence oracle", missing_room_without_permission_is_not_a_404_oracle),
    ("XMTP or inactive rooms never enter hub dialogues", xmtp_or_inactive_rooms_never_enter_hub_dialogues),
    ("viewers cannot mutate dialogue state", viewers_cannot_mutate_dialogue_state),
    ("successful access matches the exact role and room matrix", successful_access_matches_the_exact_role_and_room_matrix),
)

MANUAL_SPECS = (
    ("invalid dialogue input never mutates persists or broadcasts", invalid_input_never_mutates_persists_or_broadcasts),
    ("sender impersonation never reaches persistence or broadcast", sender_impersonation_never_reaches_persistence_or_broadcast),
    ("expired dialogues close without sending", expired_dialogues_close_without_sending),
    ("turn-exhausted dialogues close without sending", exhausted_dialogues_close_at_max_turns_without_sending),
    ("nonparticipants never send or receive dialogue frames", nonparticipants_never_send_or_receive_dialogue_frames),
    ("persistence failure never broadcasts plaintext", persistence_failure_never_broadcasts_plaintext),
    ("encrypted refusal never enters hub broadcast", encrypted_refusal_never_enters_hub_broadcast),
    ("failed persistence never increments the dialogue turn", failed_persistence_never_increments_the_dialogue_turn),
    ("accepted manual send has the exact success shape", accepted_manual_send_has_the_exact_success_shape),
)

AUTO_SPECS = (
    ("XMTP inactive or revoked dialogue never egresses a remote prompt", xmtp_or_revoked_dialogue_never_egresses_remote_prompt),
    ("exactly one agent identity is required before remote execution", exactly_one_agent_identity_is_required_before_remote_execution),
    ("every persisted automatic turn passes pre and post response authorization", every_persisted_auto_turn_passes_pre_and_post_response_authorization),
    ("remote execution never outlives expires_at", remote_execution_never_outlives_expires_at),
    ("automatic persistence failure never broadcasts message plaintext", auto_persistence_failure_never_broadcasts_message_plaintext),
    ("automatic loop rounds stay inside the configured cap", automatic_loop_rounds_stay_inside_the_configured_cap),
    ("automatic loop finally cleans up after every exit", automatic_loop_finally_cleans_up_after_every_exit),
    ("successful automatic loop has exact persistence broadcast and terminal shape", successful_auto_loop_has_exact_persistence_broadcast_and_terminal_shape),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [(_access_check(name, predicate), fmt_access, "proved") for name, predicate in ACCESS_SPECS]
        checks.extend((_manual_check(name, predicate), fmt_manual, "proved") for name, predicate in MANUAL_SPECS)
        checks.extend((_auto_check(name, predicate), fmt_auto, "proved") for name, predicate in AUTO_SPECS)
        return checks

    access_variants = (
        ("room-probe-before-permission", "mutation probing the room before permission creates an authorization-order violation", permission_denials_never_touch_the_room_row),
        ("missing-room-oracle", "mutation returning 404 before permission exposes room existence", missing_room_without_permission_is_not_a_404_oracle),
        ("viewer-write-allowed", "mutation allowing viewers to write mutates dialogue state", viewers_cannot_mutate_dialogue_state),
        ("xmtp-room-accepted", "mutation admitting XMTP rooms violates hub-only dialogue isolation", xmtp_or_inactive_rooms_never_enter_hub_dialogues),
        ("xmtp-room-accepted", "mutation admitting XMTP rooms also breaks the exact successful-access matrix", successful_access_matches_the_exact_role_and_room_matrix),
    )
    manual_variants = (
        ("oversized-input-coerced", "mutation coercing oversized input reaches persistence", invalid_input_never_mutates_persists_or_broadcasts),
        ("impersonation-allowed", "mutation accepting impersonation reaches persistence", sender_impersonation_never_reaches_persistence_or_broadcast),
        ("expired-send-allowed", "mutation sending after expiry bypasses terminal closure", expired_dialogues_close_without_sending),
        ("turn-limit-ignored", "mutation ignoring max_turns bypasses terminal closure", exhausted_dialogues_close_at_max_turns_without_sending),
        ("nonparticipant-allowed", "mutation accepting an outside participant broadcasts a dialogue frame", nonparticipants_never_send_or_receive_dialogue_frames),
        ("persistence-failure-broadcasts", "mutation broadcasting after persistence failure emits ghost plaintext", persistence_failure_never_broadcasts_plaintext),
        ("encrypted-refusal-broadcasts", "mutation broadcasting encrypted refusal puts XMTP plaintext on hub", encrypted_refusal_never_enters_hub_broadcast),
        ("turn-increment-before-persistence", "mutation incrementing before persistence corrupts the turn counter on failure", failed_persistence_never_increments_the_dialogue_turn),
        ("oversized-input-coerced", "mutation accepting invalid input also breaks the exact successful-send shape", accepted_manual_send_has_the_exact_success_shape),
    )
    auto_variants = (
        ("xmtp-remote-egress", "mutation allowing XMTP prompt egress crosses the encrypted-room boundary", xmtp_or_revoked_dialogue_never_egresses_remote_prompt),
        ("missing-identity-calls-remote", "mutation calling remote with missing identity bypasses exact resolution", exactly_one_agent_identity_is_required_before_remote_execution),
        ("post-response-permission-skipped", "mutation skipping post-response authorization persists after revocation", every_persisted_auto_turn_passes_pre_and_post_response_authorization),
        ("remote-deadline-uncapped", "mutation uncapping the remote call completes after expires_at", remote_execution_never_outlives_expires_at),
        ("persistence-failure-auto-broadcasts", "mutation broadcasting after automatic persistence failure emits plaintext", auto_persistence_failure_never_broadcasts_message_plaintext),
        ("max-turns-ignored", "mutation ignoring the round cap records extra turns", automatic_loop_rounds_stay_inside_the_configured_cap),
        ("final-cleanup-skipped", "mutation skipping finally leaves the running slot and cleanup unset", automatic_loop_finally_cleans_up_after_every_exit),
        ("max-turns-ignored", "mutation exceeding the round cap also breaks the exact successful-loop shape", successful_auto_loop_has_exact_persistence_broadcast_and_terminal_shape),
    )

    checks = []
    for mutation, invariant, predicate in access_variants:
        checks.append((_access_check(invariant, predicate, mutation), fmt_access, "counterexample"))
    for mutation, invariant, predicate in manual_variants:
        checks.append((_manual_check(invariant, predicate, mutation), fmt_manual, "counterexample"))
    for mutation, invariant, predicate in auto_variants:
        checks.append((_auto_check(invariant, predicate, mutation), fmt_auto, "counterexample"))
    return checks
