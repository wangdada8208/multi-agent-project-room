"""Model 63 — Wave 118D member envelope, registry, policy, and sender bounds.

Grounding: ``workers/xmtp-member/src`` validates disclosure timestamps as real
canonical UTC instants, rejects malformed receipt text and hashes, loads the
outgoing-request registry all-or-nothing, serializes registration/response
marks with rollback, treats expiry equality as expired, keeps hard-forbidden
scopes ahead of local rules, downgrades Hub suggestions, and re-checks revoked
group senders without trusting a roster read that crossed an invalidation.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary

MODEL = "wave118d-member-registry-policy-sender-boundary"
CASES = (
    "iso-invalid-calendar-day",
    "iso-hour-24",
    "iso-timezone-offset",
    "receipt-control-subject",
    "receipt-overlong-subject",
    "receipt-null-attachment",
    "receipt-uppercase-sha",
    "busy-exact-cap",
    "registry-duplicate-id",
    "registry-malformed-entry",
    "registry-evict-responded-first",
    "registry-cap-no-eviction",
    "registry-save-rollback",
    "registry-mark-once",
    "registry-mark-rollback",
    "response-claim-singleflight",
    "expiry-equality",
    "hard-forbidden-normalized",
    "legacy-data-ask",
    "hub-allow-downgraded",
    "sender-revoked-epoch-failclosed",
    "dm-no-roster",
)


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    accepted: bool = False
    rejected: bool = False
    busy_slots: int = 0
    loaded_entries: int = 0
    corrupt_load: bool = False
    duplicate_rejected: bool = False
    writes: int = 0
    memory_len: int = 0
    memory_rolled_back: bool = False
    evicted_kind: str = ""
    responded_marks: int = 0
    grant_overwritten: bool = False
    claim_first: bool = False
    claim_second: bool = False
    release_reclaim: bool = False
    expired: bool = False
    decision: str = ""
    rule: str = ""
    roster_calls: int = 0
    authorized: bool = False
    epoch_changed: bool = False
    events: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASES)


def _simulate(case: str, mutation: str) -> dict:
    events: list[str] = []
    base = {"terminal": True, "outcome": "done", "events": ()}

    if case == "iso-invalid-calendar-day":
        bad = mutation == "accept-invalid-calendar-day"
        events.append("real-calendar-date-required" if not bad else "mutation-feb30-accepted")
        base.update(accepted=bad, rejected=not bad)
    elif case == "iso-hour-24":
        bad = mutation == "accept-hour-24"
        events.append("utc-hour-must-stay-below-24" if not bad else "mutation-hour24-accepted")
        base.update(accepted=bad, rejected=not bad)
    elif case == "iso-timezone-offset":
        bad = mutation == "accept-timezone-offset"
        events.append("only-canonical-zulu-timestamp-shape" if not bad else "mutation-offset-zone-accepted")
        base.update(accepted=bad, rejected=not bad)
    elif case == "receipt-control-subject":
        bad = mutation == "allow-control-subject"
        events.append("receipt-subject-rejects-control-characters" if not bad else "mutation-control-subject-accepted")
        base.update(accepted=bad, rejected=not bad)
    elif case == "receipt-overlong-subject":
        bad = mutation == "allow-overlong-subject"
        events.append("receipt-subject-capped-at-200-chars" if not bad else "mutation-overlong-subject-accepted")
        base.update(accepted=bad, rejected=not bad)
    elif case == "receipt-null-attachment":
        bad = mutation == "reject-null-attachment"
        events.append("null-attachment-name-is-an-explicit-absent-value" if not bad else "mutation-null-attachment-rejected")
        base.update(accepted=not bad, rejected=bad)
    elif case == "receipt-uppercase-sha":
        bad = mutation == "accept-uppercase-sha"
        events.append("sha256-must-be-lowercase-hex" if not bad else "mutation-uppercase-sha-accepted")
        base.update(accepted=bad, rejected=not bad)
    elif case == "busy-exact-cap":
        bad = mutation == "reject-exact-busy-cap"
        events.append("exactly-1024-busy-slots-accepted" if not bad else "mutation-exact-cap-rejected")
        base.update(accepted=not bad, rejected=bad, busy_slots=1024)
    elif case == "registry-duplicate-id":
        bad = mutation == "load-duplicate-registry"
        events.append("duplicate-request-id-fails-entire-load" if not bad else "mutation-duplicate-registry-loaded")
        base.update(accepted=False, corrupt_load=not bad, duplicate_rejected=not bad, loaded_entries=2 if bad else 0)
    elif case == "registry-malformed-entry":
        bad = mutation == "load-partial-malformed-registry"
        events.append("one-malformed-entry-invalidates-all" if not bad else "mutation-partial-registry-trusted")
        base.update(corrupt_load=not bad, loaded_entries=1 if bad else 0)
    elif case == "registry-evict-responded-first":
        bad = mutation == "evict-active-before-responded"
        events.append("cap-evicts-responded-or-expired-first" if not bad else "mutation-active-entry-evicted-first")
        base.update(accepted=True, evicted_kind="active" if bad else "responded", writes=1)
    elif case == "registry-cap-no-eviction":
        bad = mutation == "overwrite-active-at-cap"
        events.append("full-active-registry-false-without-write" if not bad else "mutation-active-entry-overwritten-at-cap")
        base.update(accepted=bad, writes=1 if bad else 0, memory_len=1000)
    elif case == "registry-save-rollback":
        bad = mutation == "keep-memory-after-save-failure"
        events.append("failed-registration-save-restores-prior-memory" if not bad else "mutation-failed-save-keeps-memory-entry")
        base.update(writes=1, memory_len=1 if bad else 0, memory_rolled_back=not bad, outcome="save-error")
    elif case == "registry-mark-once":
        bad = mutation == "duplicate-terminal-mark-overwrites"
        marks = 2 if bad else 1
        events.append("first-terminal-response-mark-wins-once" if not bad else "mutation-second-response-overwrites-terminal-mark")
        base.update(responded_marks=marks, grant_overwritten=bad, writes=1)
    elif case == "registry-mark-rollback":
        bad = mutation == "mark-failure-keeps-fields"
        events.append("failed-response-mark-save-restores-unset-fields" if not bad else "mutation-failed-mark-keeps-terminal-fields")
        base.update(writes=1, responded_marks=1 if bad else 0, memory_rolled_back=not bad, outcome="save-error")
    elif case == "response-claim-singleflight":
        bad = mutation == "concurrent-response-claims-both-win"
        events.append("in-memory-response-claim-is-singleflight" if not bad else "mutation-two-claimants-both-win")
        base.update(claim_first=True, claim_second=bad, release_reclaim=True)
    elif case == "expiry-equality":
        bad = mutation == "expiry-equality-not-expired"
        events.append("expires-at-equal-to-now-is-expired" if not bad else "mutation-expiry-equality-still-accepts")
        base.update(expired=not bad)
    elif case == "hard-forbidden-normalized":
        bad = mutation == "house-allow-beats-hard-forbidden"
        events.append("normalized-hard-forbidden-scope-fails-before-house-rules" if not bad else "mutation-house-allow-beats-hard-forbidden")
        base.update(decision="allow" if bad else "cannot", rule="house:payment.send=allow" if bad else "hard_cannot:payment.send")
    elif case == "legacy-data-ask":
        bad = mutation == "legacy-data-allows-without-approval"
        events.append("legacy-data-allow-only-means-ask" if not bad else "mutation-legacy-data-allow-auto-executes")
        base.update(decision="allow" if bad else "ask", rule="legacy_allow:calendar.free_busy")
    elif case == "hub-allow-downgraded":
        bad = mutation == "hub-allow-stays-allow"
        events.append("hub-allow-suggestion-downgrades-to-ask" if not bad else "mutation-hub-allow-auto-executes")
        base.update(decision="allow" if bad else "ask")
    elif case == "sender-revoked-epoch-failclosed":
        bad = mutation == "ignore-epoch-change-after-revocation"
        events.append("revoked-sender-force-refresh-and-epoch-recheck" if not bad else "mutation-stale-epoch-result-trusted")
        base.update(roster_calls=1, epoch_changed=True, authorized=bad)
    elif case == "dm-no-roster":
        bad = mutation == "dm-consults-group-roster"
        events.append("direct-message-authorization-never-queries-group-roster" if not bad else "mutation-dm-queries-group-roster")
        base.update(roster_calls=1 if bad else 0, authorized=True)
    else:
        raise AssertionError(case)
    base["events"] = tuple(events)
    return base


def fmt(s: S) -> str:
    return f"wave118d[{s.case}, out={s.outcome}, accepted={s.accepted}, decision={s.decision or '-'}, writes={s.writes}]"


def invalid_calendar_day_is_rejected(s: S) -> bool:
    return not s.terminal or s.case != "iso-invalid-calendar-day" or s.rejected


def hour_24_is_rejected(s: S) -> bool:
    return not s.terminal or s.case != "iso-hour-24" or s.rejected


def timezone_offsets_are_rejected(s: S) -> bool:
    return not s.terminal or s.case != "iso-timezone-offset" or s.rejected


def receipt_subject_control_characters_are_rejected(s: S) -> bool:
    return not s.terminal or s.case != "receipt-control-subject" or s.rejected


def overlong_receipt_subjects_are_rejected(s: S) -> bool:
    return not s.terminal or s.case != "receipt-overlong-subject" or s.rejected


def null_attachment_name_is_a_valid_absent_value(s: S) -> bool:
    return not s.terminal or s.case != "receipt-null-attachment" or s.accepted


def uppercase_receipt_hashes_are_rejected(s: S) -> bool:
    return not s.terminal or s.case != "receipt-uppercase-sha" or s.rejected


def exactly_1024_busy_slots_are_accepted(s: S) -> bool:
    return not s.terminal or s.case != "busy-exact-cap" or (s.accepted and s.busy_slots == 1024)


def duplicate_registry_request_ids_fail_the_entire_load(s: S) -> bool:
    return not s.terminal or s.case != "registry-duplicate-id" or (s.corrupt_load and s.duplicate_rejected and s.loaded_entries == 0)


def one_malformed_registry_entry_invalidates_the_whole_file(s: S) -> bool:
    return not s.terminal or s.case != "registry-malformed-entry" or (s.corrupt_load and s.loaded_entries == 0)


def registry_cap_evicts_responded_or_expired_before_active_entries(s: S) -> bool:
    return not s.terminal or s.case != "registry-evict-responded-first" or (s.accepted and s.evicted_kind == "responded")


def a_full_active_registry_refuses_without_a_write(s: S) -> bool:
    return not s.terminal or s.case != "registry-cap-no-eviction" or (not s.accepted and s.writes == 0 and s.memory_len == 1000)


def failed_registration_save_rolls_back_memory(s: S) -> bool:
    return not s.terminal or s.case != "registry-save-rollback" or (s.memory_rolled_back and s.memory_len == 0)


def terminal_response_is_marked_exactly_once(s: S) -> bool:
    return not s.terminal or s.case != "registry-mark-once" or (s.responded_marks == 1 and not s.grant_overwritten)


def failed_terminal_mark_save_restores_unset_fields(s: S) -> bool:
    return not s.terminal or s.case != "registry-mark-rollback" or (s.memory_rolled_back and s.responded_marks == 0)


def response_processing_claim_is_singleflight_until_release(s: S) -> bool:
    return not s.terminal or s.case != "response-claim-singleflight" or (s.claim_first and not s.claim_second and s.release_reclaim)


def expiry_equal_to_now_is_expired(s: S) -> bool:
    return not s.terminal or s.case != "expiry-equality" or s.expired


def normalized_hard_forbidden_scope_beats_house_allow(s: S) -> bool:
    return not s.terminal or s.case != "hard-forbidden-normalized" or (s.decision == "cannot" and s.rule.startswith("hard_cannot:"))


def legacy_data_allow_maps_to_ask_not_execution(s: S) -> bool:
    return not s.terminal or s.case != "legacy-data-ask" or (s.decision == "ask" and s.rule.startswith("legacy_allow:"))


def hub_allow_suggestions_never_execute_without_approval(s: S) -> bool:
    return not s.terminal or s.case != "hub-allow-downgraded" or s.decision == "ask"


def revoked_sender_authorization_fails_closed_across_roster_epoch_change(s: S) -> bool:
    return not s.terminal or s.case != "sender-revoked-epoch-failclosed" or (not s.authorized and s.roster_calls == 1 and s.epoch_changed)


def direct_message_authorization_never_queries_a_group_roster(s: S) -> bool:
    return not s.terminal or s.case != "dm-no-roster" or (s.authorized and s.roster_calls == 0)


SPECS = (
    ("an invalid calendar day is rejected", invalid_calendar_day_is_rejected),
    ("hour 24 is rejected", hour_24_is_rejected),
    ("timezone offsets are rejected", timezone_offsets_are_rejected),
    ("receipt subject control characters are rejected", receipt_subject_control_characters_are_rejected),
    ("overlong receipt subjects are rejected", overlong_receipt_subjects_are_rejected),
    ("a null attachment name is a valid absent value", null_attachment_name_is_a_valid_absent_value),
    ("uppercase receipt hashes are rejected", uppercase_receipt_hashes_are_rejected),
    ("exactly 1024 busy slots are accepted", exactly_1024_busy_slots_are_accepted),
    ("duplicate registry request ids fail the entire load", duplicate_registry_request_ids_fail_the_entire_load),
    ("one malformed registry entry invalidates the whole file", one_malformed_registry_entry_invalidates_the_whole_file),
    ("the registry cap evicts responded or expired entries before active entries", registry_cap_evicts_responded_or_expired_before_active_entries),
    ("a full active registry refuses without a write", a_full_active_registry_refuses_without_a_write),
    ("failed registration save rolls back memory", failed_registration_save_rolls_back_memory),
    ("a terminal response is marked exactly once", terminal_response_is_marked_exactly_once),
    ("failed terminal-mark save restores unset fields", failed_terminal_mark_save_restores_unset_fields),
    ("response processing claim is singleflight until release", response_processing_claim_is_singleflight_until_release),
    ("expiry equal to now is expired", expiry_equal_to_now_is_expired),
    ("a normalized hard-forbidden scope beats house allow", normalized_hard_forbidden_scope_beats_house_allow),
    ("legacy data allow maps to ask rather than execution", legacy_data_allow_maps_to_ask_not_execution),
    ("Hub allow suggestions never execute without approval", hub_allow_suggestions_never_execute_without_approval),
    ("revoked sender authorization fails closed across a roster epoch change", revoked_sender_authorization_fails_closed_across_roster_epoch_change),
    ("direct-message authorization never queries a group roster", direct_message_authorization_never_queries_a_group_roster),
)


def run_checks(*, mutate: bool = False):
    variants = (
        ("accept-invalid-calendar-day", "mutation accepting a nonexistent calendar day validates impossible disclosure times", invalid_calendar_day_is_rejected),
        ("accept-hour-24", "mutation accepting hour 24 validates a noncanonical UTC instant", hour_24_is_rejected),
        ("accept-timezone-offset", "mutation accepting timezone offsets weakens the exact Zulu timestamp contract", timezone_offsets_are_rejected),
        ("allow-control-subject", "mutation allowing control characters smuggles terminal-control text into receipts", receipt_subject_control_characters_are_rejected),
        ("allow-overlong-subject", "mutation allowing overlong subjects breaks the bounded receipt schema", overlong_receipt_subjects_are_rejected),
        ("reject-null-attachment", "mutation rejecting null attachment names breaks the explicit absent-value schema", null_attachment_name_is_a_valid_absent_value),
        ("accept-uppercase-sha", "mutation accepting uppercase hashes weakens canonical receipt integrity", uppercase_receipt_hashes_are_rejected),
        ("reject-exact-busy-cap", "mutation rejecting the exact busy-slot cap breaks valid boundary disclosures", exactly_1024_busy_slots_are_accepted),
        ("load-duplicate-registry", "mutation loading duplicate request ids makes response attribution ambiguous", duplicate_registry_request_ids_fail_the_entire_load),
        ("load-partial-malformed-registry", "mutation trusting valid entries beside malformed ones converts corruption into authorization state", one_malformed_registry_entry_invalidates_the_whole_file),
        ("evict-active-before-responded", "mutation evicting active entries before completed or expired ones drops live response validation", registry_cap_evicts_responded_or_expired_before_active_entries),
        ("overwrite-active-at-cap", "mutation overwriting an active entry at capacity silently rewrites outbound request history", a_full_active_registry_refuses_without_a_write),
        ("keep-memory-after-save-failure", "mutation keeping memory after a failed save diverges memory from durable state", failed_registration_save_rolls_back_memory),
        ("duplicate-terminal-mark-overwrites", "mutation letting a second terminal response overwrite the first destroys idempotent response semantics", terminal_response_is_marked_exactly_once),
        ("mark-failure-keeps-fields", "mutation keeping terminal fields after a failed mark save creates an undurable half-state", failed_terminal_mark_save_restores_unset_fields),
        ("concurrent-response-claims-both-win", "mutation letting two response claimants win duplicates terminal processing", response_processing_claim_is_singleflight_until_release),
        ("expiry-equality-not-expired", "mutation accepting expiry equality extends a request beyond its stated lifetime", expiry_equal_to_now_is_expired),
        ("house-allow-beats-hard-forbidden", "mutation letting house allow beat hard-forbidden scopes opens payment and credential execution", normalized_hard_forbidden_scope_beats_house_allow),
        ("legacy-data-allows-without-approval", "mutation treating legacy data allow as execution bypasses owner approval", legacy_data_allow_maps_to_ask_not_execution),
        ("hub-allow-stays-allow", "mutation preserving Hub allow lets remote room metadata widen local authority", hub_allow_suggestions_never_execute_without_approval),
        ("ignore-epoch-change-after-revocation", "mutation trusting a roster read across invalidation resurrects a revoked sender", revoked_sender_authorization_fails_closed_across_roster_epoch_change),
        ("dm-consults-group-roster", "mutation consulting a group roster for direct messages cross-contaminates authorization domains", direct_message_authorization_never_queries_a_group_roster),
    )
    return run_case_boundary(
        model=MODEL,
        initial=INITIAL,
        simulate=_simulate,
        formatter=fmt,
        specs=SPECS,
        variants=variants,
        mutate=mutate,
        action="evaluate the Wave118D member boundary",
    )
