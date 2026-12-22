"""Model 63 — room revocation, multi-seat crash recovery, and cloud seat lifecycle.

Grounding: ``backend/app/api/permissions.py`` serializes role/removal writes on
the room row, preserves the final owner, converts encrypted-room membership
removal into durable member/seat revocation debt before Hub deletion, blocks
reinvite while that debt is active, and pins confirmation to generation,
physical group, and target address.  ``workers/xmtp-member/src/helper/seats.ts``
bounds crash restart recovery, stale exit handling, stop cancellation, SIGKILL
escalation, and secret-free output classification.  ``helper/cloudSeat.ts``
distinguishes confirmed removal, ambiguous fail-closed removal, unknown
connectivity, paused seats, and active-only token renewal.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary

MODEL = "wave120a-room-revocation-seat-cloud-lifecycle-boundary"
CASES = (
    "role-lock-order",
    "owner-demotion-under-lock",
    "final-owner-demotion-rejected",
    "ordinary-role-update",
    "removal-lock-order",
    "final-owner-removal-rejected",
    "human-removal-intent-delete-atomic",
    "agent-seat-order",
    "agent-seat-no-redundant-member-intent",
    "bound-address-member-intent",
    "bind-nonce-before-write",
    "confirm-pinned-fields",
    "confirm-replay-idempotent",
    "stable-run-resets-failures",
    "five-failures-exhaust",
    "missing-identity-no-restart",
    "sigterm-sigkill-grace",
    "stderr-redacted-bytecount",
    "stop-cancels-inflight-start",
    "stale-exit-ignored",
    "cloud-explicit-removal-cleanup",
    "cloud-ambiguous-removal-no-cleanup",
    "cloud-unknown-does-not-stop",
    "cloud-renew-active-only",
)


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    lock_first: bool = True
    owner_count_under_lock: bool = True
    write_attempted: bool = False
    role_final: str = ""
    rejected: bool = False
    delete_committed: bool = False
    intent_created: bool = False
    member_intent: bool = False
    retire_order: tuple[str, ...] = ()
    atomic: bool = True
    generation_pinned: bool = True
    group_pinned: bool = True
    address_pinned: bool = True
    status_final: str = ""
    confirm_writes: int = 0
    failure_count: int = 0
    restart_scheduled: bool = False
    error_code: str = ""
    sigterm: bool = False
    sigkill: bool = False
    grace_ms: int = 0
    stderr_contains_secret: bool = False
    diagnostic_contains_text: bool = False
    diagnostic_contains_bytecount: bool = False
    cancellation_before_wait: bool = False
    generation_invalidated: bool = False
    spawned: bool = False
    stale_overwrites: bool = False
    seat_status: str = ""
    cloud_state: str = ""
    cleanup_confirmed: bool = False
    polling_stopped: bool = False
    token_call: bool = False
    token_renewed: bool = False
    events: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASES)


def _simulate(case: str, mutation: str) -> dict:
    events: list[str] = []
    base = {"terminal": True, "outcome": "done", "events": ()}

    if case == "role-lock-order":
        bad = mutation == "role-write-before-lock"
        events.append("room-row-lock-precedes-role-write" if not bad else "mutation-role-write-before-lock")
        base.update(lock_first=not bad, write_attempted=True)
    elif case == "owner-demotion-under-lock":
        bad = mutation == "owner-count-before-lock"
        events.append("owner-count-read-inside-room-lock" if not bad else "mutation-owner-count-before-lock")
        base.update(owner_count_under_lock=not bad, lock_first=True)
    elif case == "final-owner-demotion-rejected":
        bad = mutation == "final-owner-demoted"
        events.append("final-owner-demotion-rejected-before-write" if not bad else "mutation-final-owner-demoted")
        base.update(rejected=not bad, write_attempted=bad, role_final="member" if bad else "owner")
    elif case == "ordinary-role-update":
        bad = mutation == "ordinary-role-no-write"
        events.append("ordinary-role-update-commits-exact-role" if not bad else "mutation-role-update-lost")
        base.update(rejected=False, write_attempted=not bad, role_final="member" if not bad else "viewer")
    elif case == "removal-lock-order":
        bad = mutation == "removal-write-before-lock"
        events.append("room-row-lock-precedes-removal-read-write" if not bad else "mutation-removal-write-before-lock")
        base.update(lock_first=not bad, delete_committed=True)
    elif case == "final-owner-removal-rejected":
        bad = mutation == "final-owner-removed"
        events.append("final-owner-removal-rejected-before-delete-or-debt" if not bad else "mutation-final-owner-removed")
        base.update(rejected=not bad, delete_committed=bad, intent_created=bad)
    elif case == "human-removal-intent-delete-atomic":
        bad = mutation == "human-removal-delete-without-intent"
        events.append("human-removal-creates-member-debt-and-deletes-hub-access-atomically" if not bad else "mutation-human-hub-access-deleted-without-xmtp-debt")
        base.update(intent_created=not bad, member_intent=not bad, delete_committed=True, atomic=True)
    elif case == "agent-seat-order":
        bad = mutation == "agent-seat-retire-reordered"
        order = ("seat2", "seat1") if bad else ("seat1", "seat2")
        events.append("live-seats-retire-in-created-id-order" if not bad else "mutation-seat-retirement-reordered")
        base.update(retire_order=order, delete_committed=True)
    elif case == "agent-seat-no-redundant-member-intent":
        bad = mutation == "agent-seat-creates-redundant-member-intent"
        events.append("seat-only-agent-removal-avoids-redundant-member-debt" if not bad else "mutation-redundant-member-debt-created")
        base.update(intent_created=True, member_intent=bad, delete_committed=True)
    elif case == "bound-address-member-intent":
        bad = mutation == "bound-address-member-intent-omitted"
        events.append("bound-member-address-gets-member-debt-even-with-seats" if not bad else "mutation-bound-member-address-debt-omitted")
        base.update(intent_created=not bad, member_intent=not bad, delete_committed=True)
    elif case == "bind-nonce-before-write":
        bad = mutation == "bind-write-before-nonce"
        events.append("signed-single-use-nonce-verifies-before-address-write" if not bad else "mutation-address-written-before-nonce")
        base.update(rejected=not bad, write_attempted=bad)
    elif case == "confirm-pinned-fields":
        bad = mutation == "confirm-ignores-pinned-address"
        events.append("confirmation-pinned-to-generation-group-and-address" if not bad else "mutation-confirmation-ignores-address")
        base.update(generation_pinned=True, group_pinned=True, address_pinned=not bad, rejected=not bad, write_attempted=bad)
    elif case == "confirm-replay-idempotent":
        bad = mutation == "confirm-replay-writes-again"
        writes = 2 if bad else 1
        events.append("same-generation-confirmation-replay-is-idempotent" if not bad else "mutation-confirmation-replay-double-writes")
        base.update(status_final="revoked", confirm_writes=writes)
    elif case == "stable-run-resets-failures":
        bad = mutation == "stable-run-keeps-failure-count"
        events.append("stable-run-crash-restarts-failure-count-at-one" if not bad else "mutation-stable-crash-accumulates-old-failures")
        base.update(failure_count=4 if bad else 1, restart_scheduled=True)
    elif case == "five-failures-exhaust":
        bad = mutation == "sixth-crash-restarts"
        events.append("fifth-consecutive-crash-exhausts-restart" if not bad else "mutation-sixth-crash-restarts")
        base.update(failure_count=6 if bad else 5, restart_scheduled=bad, error_code="member_restarts_exhausted" if not bad else "member_exited")
    elif case == "missing-identity-no-restart":
        bad = mutation == "missing-identity-restarts"
        events.append("missing-identity-update-is-not-retried" if not bad else "mutation-missing-identity-restart-loop")
        base.update(restart_scheduled=bad, error_code="identity_store_corrupt", seat_status="crashed")
    elif case == "sigterm-sigkill-grace":
        bad = mutation == "stop-never-escalates-sigkill"
        events.append("stop-sigterm-then-sigkill-after-five-second-grace" if not bad else "mutation-no-sigkill-escalation")
        base.update(sigterm=True, sigkill=not bad, grace_ms=0 if bad else 5000, seat_status="stopped")
    elif case == "stderr-redacted-bytecount":
        bad = mutation == "diagnostic-logs-member-output-text"
        events.append("member-output-redacted-and-diagnostic-keeps-bytecount-only" if not bad else "mutation-member-output-text-logged")
        base.update(stderr_contains_secret=bad, diagnostic_contains_text=bad, diagnostic_contains_bytecount=not bad)
    elif case == "stop-cancels-inflight-start":
        bad = mutation == "cancelled-start-still-lands"
        events.append("stop-invalidates-start-before-waiting" if not bad else "mutation-cancelled-start-lands-child")
        base.update(cancellation_before_wait=True, generation_invalidated=True, spawned=bad)
    elif case == "stale-exit-ignored":
        bad = mutation == "stale-exit-overwrites-new-child"
        events.append("stale-child-exit-cannot-overwrite-replacement" if not bad else "mutation-stale-exit-overwrites-replacement")
        base.update(stale_overwrites=bad, seat_status="crashed" if bad else "running")
    elif case == "cloud-explicit-removal-cleanup":
        bad = mutation == "confirmed-removal-without-cleanup"
        events.append("confirmed-cloud-removal-permits-credential-cleanup-and-stops" if not bad else "mutation-confirmed-removal-leaves-credentials")
        base.update(cloud_state="removed", cleanup_confirmed=not bad, polling_stopped=True)
    elif case == "cloud-ambiguous-removal-no-cleanup":
        bad = mutation == "ambiguous-removal-cleans-credentials"
        events.append("ambiguous-403-404-fail-closed-without-confirmed-cleanup" if not bad else "mutation-ambiguous-removal-deletes-credentials")
        base.update(cloud_state="removed", cleanup_confirmed=bad, polling_stopped=True)
    elif case == "cloud-unknown-does-not-stop":
        bad = mutation == "unknown-cloud-state-stops-polling"
        events.append("unknown-cloud-state-is-retried-not-terminal" if not bad else "mutation-network-error-stops-seat")
        base.update(cloud_state="unknown", polling_stopped=bad)
    elif case == "cloud-renew-active-only":
        bad = mutation == "renew-cloud-token-when-paused"
        events.append("cloud-token-renews-only-after-active-seat-check" if not bad else "mutation-paused-seat-token-renewed")
        base.update(cloud_state="paused" if bad else "active", token_call=True, token_renewed=not bad)
    else:
        raise AssertionError(case)
    base["events"] = tuple(events)
    return base


def fmt(s: S) -> str:
    return f"lifecycle63[{s.case}, out={s.outcome}, rejected={s.rejected}, status={s.seat_status or s.cloud_state or s.status_final or '-'}]"


def role_writes_follow_room_lock(s: S) -> bool:
    return not s.terminal or s.case != "role-lock-order" or (s.lock_first and s.write_attempted)


def owner_demotion_count_is_read_under_room_lock(s: S) -> bool:
    return not s.terminal or s.case != "owner-demotion-under-lock" or (s.lock_first and s.owner_count_under_lock)


def final_owner_demotion_is_rejected_before_write(s: S) -> bool:
    return not s.terminal or s.case != "final-owner-demotion-rejected" or (s.rejected and not s.write_attempted and s.role_final == "owner")


def ordinary_role_update_commits_the_requested_role(s: S) -> bool:
    return not s.terminal or s.case != "ordinary-role-update" or (not s.rejected and s.write_attempted and s.role_final == "member")


def member_removal_follows_room_lock(s: S) -> bool:
    return not s.terminal or s.case != "removal-lock-order" or (s.lock_first and s.delete_committed)


def final_owner_removal_is_rejected_before_delete_or_revocation_debt(s: S) -> bool:
    return not s.terminal or s.case != "final-owner-removal-rejected" or (s.rejected and not s.delete_committed and not s.intent_created)


def human_removal_creates_member_debt_and_deletes_hub_access_atomically(s: S) -> bool:
    return not s.terminal or s.case != "human-removal-intent-delete-atomic" or (s.member_intent and s.delete_committed and s.atomic)


def live_agent_seats_retire_in_created_id_order(s: S) -> bool:
    return not s.terminal or s.case != "agent-seat-order" or s.retire_order == ("seat1", "seat2")


def seat_only_agent_removal_avoids_redundant_member_debt(s: S) -> bool:
    return not s.terminal or s.case != "agent-seat-no-redundant-member-intent" or (s.intent_created and not s.member_intent)


def bound_member_address_gets_member_debt_even_with_seats(s: S) -> bool:
    return not s.terminal or s.case != "bound-address-member-intent" or (s.member_intent and s.delete_committed)


def signed_single_use_nonce_verifies_before_address_write(s: S) -> bool:
    return not s.terminal or s.case != "bind-nonce-before-write" or (s.rejected and not s.write_attempted)


def revocation_confirmation_is_pinned_to_generation_group_and_address(s: S) -> bool:
    return not s.terminal or s.case != "confirm-pinned-fields" or (s.generation_pinned and s.group_pinned and s.address_pinned and s.rejected and not s.write_attempted)


def same_generation_confirmation_replay_is_idempotent(s: S) -> bool:
    return not s.terminal or s.case != "confirm-replay-idempotent" or (s.status_final == "revoked" and s.confirm_writes == 1)


def stable_run_crash_resets_restart_failure_count(s: S) -> bool:
    return not s.terminal or s.case != "stable-run-resets-failures" or (s.failure_count == 1 and s.restart_scheduled)


def fifth_consecutive_crash_exhausts_restart(s: S) -> bool:
    return not s.terminal or s.case != "five-failures-exhaust" or (s.failure_count == 5 and not s.restart_scheduled and s.error_code == "member_restarts_exhausted")


def missing_identity_update_never_restart_loops(s: S) -> bool:
    return not s.terminal or s.case != "missing-identity-no-restart" or (not s.restart_scheduled and s.error_code == "identity_store_corrupt" and s.seat_status == "crashed")


def stop_escalates_sigterm_to_sigkill_after_five_seconds(s: S) -> bool:
    return not s.terminal or s.case != "sigterm-sigkill-grace" or (s.sigterm and s.sigkill and s.grace_ms == 5000 and s.seat_status == "stopped")


def member_output_diagnostics_keep_redacted_bytecounts_not_text(s: S) -> bool:
    return not s.terminal or s.case != "stderr-redacted-bytecount" or (not s.stderr_contains_secret and not s.diagnostic_contains_text and s.diagnostic_contains_bytecount)


def stop_cancellation_is_visible_before_an_inflight_start_can_land(s: S) -> bool:
    return not s.terminal or s.case != "stop-cancels-inflight-start" or (s.cancellation_before_wait and s.generation_invalidated and not s.spawned)


def stale_child_exit_never_overwrites_replacement_state(s: S) -> bool:
    return not s.terminal or s.case != "stale-exit-ignored" or (not s.stale_overwrites and s.seat_status == "running")


def confirmed_cloud_removal_allows_cleanup_and_stops_polling(s: S) -> bool:
    return not s.terminal or s.case != "cloud-explicit-removal-cleanup" or (s.cloud_state == "removed" and s.cleanup_confirmed and s.polling_stopped)


def ambiguous_cloud_removal_fails_closed_without_confirmed_cleanup(s: S) -> bool:
    return not s.terminal or s.case != "cloud-ambiguous-removal-no-cleanup" or (s.cloud_state == "removed" and not s.cleanup_confirmed and s.polling_stopped)


def unknown_cloud_state_is_retried_not_terminal(s: S) -> bool:
    return not s.terminal or s.case != "cloud-unknown-does-not-stop" or (s.cloud_state == "unknown" and not s.polling_stopped)


def cloud_token_renews_only_after_active_seat_check(s: S) -> bool:
    return not s.terminal or s.case != "cloud-renew-active-only" or (s.cloud_state == "active" and s.token_call and s.token_renewed)


SPECS = (
    ("role writes follow the room lock", role_writes_follow_room_lock),
    ("owner demotion count is read under the room lock", owner_demotion_count_is_read_under_room_lock),
    ("final-owner demotion is rejected before write", final_owner_demotion_is_rejected_before_write),
    ("ordinary role update commits the requested role", ordinary_role_update_commits_the_requested_role),
    ("member removal follows the room lock", member_removal_follows_room_lock),
    ("final-owner removal is rejected before delete or revocation debt", final_owner_removal_is_rejected_before_delete_or_revocation_debt),
    ("human removal creates member debt and deletes Hub access atomically", human_removal_creates_member_debt_and_deletes_hub_access_atomically),
    ("live agent seats retire in created-id order", live_agent_seats_retire_in_created_id_order),
    ("seat-only agent removal avoids redundant member debt", seat_only_agent_removal_avoids_redundant_member_debt),
    ("a bound member address gets member debt even with seats", bound_member_address_gets_member_debt_even_with_seats),
    ("signed single-use nonce verifies before address write", signed_single_use_nonce_verifies_before_address_write),
    ("revocation confirmation is pinned to generation group and address", revocation_confirmation_is_pinned_to_generation_group_and_address),
    ("same-generation confirmation replay is idempotent", same_generation_confirmation_replay_is_idempotent),
    ("stable-run crash resets the restart failure count", stable_run_crash_resets_restart_failure_count),
    ("the fifth consecutive crash exhausts restart", fifth_consecutive_crash_exhausts_restart),
    ("missing identity update never restart-loops", missing_identity_update_never_restart_loops),
    ("stop escalates SIGTERM to SIGKILL after five seconds", stop_escalates_sigterm_to_sigkill_after_five_seconds),
    ("member output diagnostics keep redacted bytecounts not text", member_output_diagnostics_keep_redacted_bytecounts_not_text),
    ("stop cancellation is visible before an in-flight start can land", stop_cancellation_is_visible_before_an_inflight_start_can_land),
    ("stale child exit never overwrites replacement state", stale_child_exit_never_overwrites_replacement_state),
    ("confirmed cloud removal allows cleanup and stops polling", confirmed_cloud_removal_allows_cleanup_and_stops_polling),
    ("ambiguous cloud removal fails closed without confirmed cleanup", ambiguous_cloud_removal_fails_closed_without_confirmed_cleanup),
    ("unknown cloud state is retried not terminal", unknown_cloud_state_is_retried_not_terminal),
    ("cloud token renews only after an active seat check", cloud_token_renews_only_after_active_seat_check),
)


def run_checks(*, mutate: bool = False):
    variants = (
        ("role-write-before-lock", "mutation writing a role before the room lock races owner and membership transitions", role_writes_follow_room_lock),
        ("owner-count-before-lock", "mutation counting owners outside the lock can demote the final owner through a race", owner_demotion_count_is_read_under_room_lock),
        ("final-owner-demoted", "mutation demoting the final owner strands the room without an owner", final_owner_demotion_is_rejected_before_write),
        ("ordinary-role-no-write", "mutation losing an ordinary role write silently keeps stale authorization", ordinary_role_update_commits_the_requested_role),
        ("removal-write-before-lock", "mutation deleting membership before the room lock races concurrent owner changes", member_removal_follows_room_lock),
        ("final-owner-removed", "mutation removing the final owner strands the room and creates revocation debt", final_owner_removal_is_rejected_before_delete_or_revocation_debt),
        ("human-removal-delete-without-intent", "mutation deleting Hub access without member debt leaves encrypted-room access behind", human_removal_creates_member_debt_and_deletes_hub_access_atomically),
        ("agent-seat-retire-reordered", "mutation reordering seat retirement makes multi-seat recovery nondeterministic", live_agent_seats_retire_in_created_id_order),
        ("agent-seat-creates-redundant-member-intent", "mutation adding redundant member debt can double-remove or confuse seat-only agents", seat_only_agent_removal_avoids_redundant_member_debt),
        ("bound-address-member-intent-omitted", "mutation omitting bound-address debt leaves a separately bound member inside XMTP", bound_member_address_gets_member_debt_even_with_seats),
        ("bind-write-before-nonce", "mutation writing the XMTP address before nonce verification lets unsigned address squatting succeed", signed_single_use_nonce_verifies_before_address_write),
        ("confirm-ignores-pinned-address", "mutation ignoring the pinned target address lets a confirmation attest the wrong identity", revocation_confirmation_is_pinned_to_generation_group_and_address),
        ("confirm-replay-writes-again", "mutation writing again on replay breaks idempotent revocation confirmation", same_generation_confirmation_replay_is_idempotent),
        ("stable-run-keeps-failure-count", "mutation retaining old failures after a stable run exhausts restart too early", stable_run_crash_resets_restart_failure_count),
        ("sixth-crash-restarts", "mutation restarting after five consecutive crashes removes the exhaustion bound", fifth_consecutive_crash_exhausts_restart),
        ("missing-identity-restarts", "mutation retrying missing identity updates loops on a nonretryable corrupted store", missing_identity_update_never_restart_loops),
        ("stop-never-escalates-sigkill", "mutation omitting SIGKILL lets a wedged member process survive stop", stop_escalates_sigterm_to_sigkill_after_five_seconds),
        ("diagnostic-logs-member-output-text", "mutation logging member output text can persist encrypted-room plaintext", member_output_diagnostics_keep_redacted_bytecounts_not_text),
        ("cancelled-start-still-lands", "mutation landing a cancelled start resurrects a seat after stop", stop_cancellation_is_visible_before_an_inflight_start_can_land),
        ("stale-exit-overwrites-new-child", "mutation letting a stale exit overwrite its replacement corrupts multi-seat recovery state", stale_child_exit_never_overwrites_replacement_state),
        ("confirmed-removal-without-cleanup", "mutation skipping cleanup after confirmed removal leaves dead cloud credentials behind", confirmed_cloud_removal_allows_cleanup_and_stops_polling),
        ("ambiguous-removal-cleans-credentials", "mutation deleting credentials on an ambiguous response destroys recovery evidence", ambiguous_cloud_removal_fails_closed_without_confirmed_cleanup),
        ("unknown-cloud-state-stops-polling", "mutation treating network failure as terminal removal stops a healthy seat", unknown_cloud_state_is_retried_not_terminal),
        ("renew-cloud-token-when-paused", "mutation renewing a paused seat token revives credentials despite the pause boundary", cloud_token_renews_only_after_active_seat_check),
    )
    return run_case_boundary(
        model=MODEL,
        initial=INITIAL,
        simulate=_simulate,
        formatter=fmt,
        specs=SPECS,
        variants=variants,
        mutate=mutate,
        action="evaluate the room revocation and seat lifecycle boundary",
    )
