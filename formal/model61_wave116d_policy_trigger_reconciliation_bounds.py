"""Model 61 — Wave 116D policy, state-file, trigger, and recovery boundaries.

Grounding: the merged Wave 116D worker hardening routes policy, loop, and
pending-revocation state through bounded no-follow reads; clamps low
``max_range_days`` inward rather than widening to the default; treats Unicode
name suffixes as mention continuations; makes Gmail incremental reconciliation
query-aware and truncation-safe; rechecks trigger liveness around in-flight
work; and fails closed on duplicate durable revocation keys.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable

from modelcheck import bfs_check

MODEL = "wave116d-policy-trigger-recovery-nofollow-reconciliation-boundary"
MAX_POLICY_BYTES = 64 * 1024

# case -> (domain, variant)
CASES = {
    # Bounded no-follow policy/state reads and policy normalization.
    "policy-missing": ("policy", "missing"),
    "policy-valid5": ("policy", "valid5"),
    "policy-symlink": ("policy", "symlink"),
    "policy-nonregular": ("policy", "nonregular"),
    "policy-oversized": ("policy", "oversized"),
    "policy-negative": ("policy", "negative"),
    "policy-fractional": ("policy", "fractional"),
    "policy-high": ("policy", "high"),
    # Persisted loop indexes.
    "loop-valid": ("loop", "valid"),
    "loop-negative": ("loop", "negative"),
    "loop-fractional": ("loop", "fractional"),
    # Unicode mention and malformed turn-index behavior.
    "mention-unicode-self": ("mention", "unicode-self"),
    "mention-unicode-broadcast": ("mention", "unicode-broadcast"),
    "mention-exact-self": ("mention", "exact-self"),
    "runtime-negative-turn": ("turn", "negative"),
    # Durable pending-revocation recovery.
    "revocation-valid-canonical": ("revocation", "valid-canonical"),
    "revocation-malformed-address": ("revocation", "malformed-address"),
    "revocation-duplicate-exact": ("revocation", "duplicate-exact"),
    "revocation-overcap": ("revocation", "overcap"),
    # Gmail trigger reconciliation and liveness.
    "trigger-truncated": ("trigger", "truncated"),
    "trigger-untruncated": ("trigger", "untruncated"),
    "trigger-query-filter": ("trigger", "query-filter"),
    "trigger-disabled-before": ("trigger", "disabled-before"),
    "trigger-remove-inflight": ("trigger", "remove-inflight"),
    "trigger-disable-inflight": ("trigger", "disable-inflight"),
    "trigger-queue-full": ("trigger", "queue-full"),
    "trigger-autoallow-active": ("trigger", "autoallow-active"),
    "trigger-disable-before-approve": ("trigger", "disable-before-approve"),
    "trigger-duplicate-candidates": ("trigger", "duplicate-candidates"),
}
CASE_ORDER = tuple(CASES)


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    error: str = ""
    max_range_days: int = 0
    reply: bool = False
    loaded_entries: int = 0
    loaded_addresses: tuple[str, ...] = ()
    fetch_count: int = 0
    queued_ids: tuple[str, ...] = ()
    approval_count: int = 0
    candidates_processed: int = 0
    cursor: str = ""
    cursor_withheld: bool = False
    unprocessed_ids: tuple[str, ...] = ()
    seen_marks: int = 0
    events: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASE_ORDER)


def _policy_steps(variant: str, mutation: str, events: list[str]):
    events.append("open-state-file-o-no-follow")
    if variant == "missing":
        if mutation == "missing-policy-error":
            return {"outcome": "rejected", "error": "missing-policy", "events": tuple(events + ["mutation-missing-policy-error"])}
        return {"outcome": "default-loaded", "max_range_days": 14, "events": tuple(events + ["missing-policy-uses-default"])}
    if variant == "symlink" and mutation != "follow-symlink":
        return {"outcome": "rejected", "error": "symlink", "events": tuple(events + ["reject-eloop-symlink-before-parse"])}
    if variant == "symlink":
        events.append("mutation-follow-symlink")
    if variant == "nonregular" and mutation != "skip-fstat-regular-check":
        return {"outcome": "rejected", "error": "not-regular", "events": tuple(events + ["fstat-reject-nonregular-file"])}
    if variant == "nonregular":
        events.append("mutation-fstat-regular-check-skipped")
    if variant == "oversized" and mutation != "ignore-size-limit":
        return {"outcome": "rejected", "error": "too-large", "events": tuple(events + ["reject-state-file-over-64k"])}
    if variant == "oversized":
        events.append("mutation-oversized-state-accepted")
    events.append("parse-json-after-nofollow-fstat-and-byte-cap")

    days_value = {
        "valid5": 5, "negative": -2, "fractional": 5.9, "high": 32,
        "symlink": 1, "nonregular": 1, "oversized": 1,
    }.get(variant, 5)
    if mutation == "low-clamp-default" and days_value < 1:
        days = 14
        events.append("mutation-low-range-widens-to-default")
    elif days_value < 1:
        days = 1
    elif days_value <= 31:
        days = max(1, int(days_value))
    else:
        days = 14
    return {"outcome": "loaded", "max_range_days": days, "events": tuple(events)}


def _trigger_steps(variant: str, mutation: str, events: list[str]):
    enabled = variant not in {"disabled-before"}
    removed = False
    fetched = 0
    queued: list[str] = []
    approvals = 0
    candidates = 0
    seen_marks = 0
    cursor = ""
    withheld = False
    unprocessed: list[str] = []

    events.append("re-read-trigger-enabled-state-before-work")
    if mutation == "skip-start-recheck":
        enabled = True
        events.append("mutation-start-liveness-recheck-skipped")
    if not enabled:
        return {
            "outcome": "inactive-before-work", "fetch_count": 0, "queued_ids": (),
            "cursor": "H0", "cursor_withheld": True, "events": tuple(events + ["return-before-account-or-network-work"]),
        }

    # Network/history phase.  The truncated fixture has three processed records
    # and a fourth behind an unread next page token.
    fetched = 1
    events.append("fetch-gmail-history-or-messages")
    if variant == "truncated":
        ids = ["h1", "h2", "h3"]
        listed_cursor = "H3" if mutation != "truncate-final-cursor" else "Hfinal"
        if mutation == "drop-cursor-truncated":
            listed_cursor = ""
        unprocessed = ["h4"]
        events.append("history-page-limit-keeps-last-processed-record")
    elif variant == "untruncated":
        ids = ["h1"]
        listed_cursor = "Hfinal"
    elif variant == "query-filter":
        ids = ["matching", "unrelated"]
        listed_cursor = "H2"
    elif variant == "duplicate-candidates":
        ids = ["e1"] if mutation != "no-candidate-dedup" else ["e1", "e1"]
        listed_cursor = "H2"
    else:
        ids = ["late-event"]
        listed_cursor = "H2"

    if variant == "query-filter":
        if mutation == "skip-query-filter":
            events.append("mutation-incremental-history-not-query-filtered")
        else:
            ids = [mid for mid in ids if mid == "matching"]
            events.append("filter-incremental-ids-through-messages-query")

    if variant in {"remove-inflight", "disable-inflight"}:
        removed = variant == "remove-inflight"
        enabled = False
        events.append("store-changes-while-network-fetch-in-flight")

    full = variant == "queue-full"
    for event_id in ids:
        candidates += 1
        if full:
            withheld = True
            unprocessed.append(event_id)
            events.append("queue-full-withholds-cursor-and-event")
            break
        if variant in {"remove-inflight", "disable-inflight"} and mutation != "skip-inflight-recheck":
            withheld = True
            unprocessed.append(event_id)
            events.append("inflight-inactive-recheck-before-queue")
            break
        if variant in {"remove-inflight", "disable-inflight"}:
            events.append("mutation-inflight-inactive-still-queued")
        if mutation == "commit-cursor-before-events":
            cursor = listed_cursor
            events.append("mutation-cursor-commit-before-event-processing")
        queued.append(event_id)
        seen_marks += 1
        events.append(f"queue-trigger-event-{event_id}")
        if variant == "autoallow-active":
            approvals += 1
            events.append("autoapprove-through-standard-action-path")
        if variant == "disable-before-approve":
            if mutation == "skip-autoapprove-recheck":
                approvals += 1
                events.append("mutation-disabled-trigger-autoapproved")
            else:
                events.append("recheck-enabled-before-autoapprove")

    if not withheld and mutation != "advance-cursor-on-full":
        if not cursor:
            cursor = listed_cursor
            events.append("advance-cursor-after-processed-events")
    if mutation == "advance-cursor-on-full" and full:
        cursor = listed_cursor
        withheld = False
        events.append("mutation-cursor-advances-despite-full-queue")
    if mutation == "commit-cursor-before-events" and not queued:
        cursor = listed_cursor
    return {
        "outcome": "polled", "fetch_count": fetched, "queued_ids": tuple(queued),
        "approval_count": approvals, "candidates_processed": candidates,
        "cursor": cursor, "cursor_withheld": withheld,
        "unprocessed_ids": tuple(unprocessed), "seen_marks": seen_marks,
        "events": tuple(events),
    }


def steps(state: S, mutation: str) -> Iterable[tuple[str, S]]:
    if state.terminal:
        return
    domain, variant = CASES[state.case]
    events: list[str] = []
    result: dict
    if domain == "policy":
        result = _policy_steps(variant, mutation, events)
    elif domain == "loop":
        events.append("read-loop-state-through-nofollow-byte-cap")
        valid = variant == "valid"
        if not valid and mutation == "accept-invalid-loop-index":
            valid = True
            events.append("mutation-invalid-loop-index-accepted")
        result = {
            "outcome": "loaded" if valid else "rejected",
            "error": "" if valid else "invalid-loop-state",
            "events": tuple(events + (["safe-nonnegative-integer-indexes"] if valid else ["reject-unsafe-persisted-loop-index"])),
        }
    elif domain == "mention":
        unicode_boundary = mutation != "ascii-mention-boundary"
        if variant == "exact-self":
            reply = True
        elif variant in {"unicode-self", "unicode-broadcast"} and unicode_boundary:
            reply = False
        elif variant in {"unicode-self", "unicode-broadcast"}:
            reply = True
            events.append("mutation-ascii-only-mention-boundary")
        else:
            reply = False
        result = {"outcome": "decided", "reply": reply, "events": tuple(events + ["evaluate-unicode-aware-mention-boundary"])}
    elif domain == "turn":
        if mutation == "unsafe-negative-turn":
            reply = False
            events.append("mutation-negative-turn-index-indexes-before-array")
        else:
            reply = True
            events.append("malformed-turn-index-falls-back-to-zero")
        result = {"outcome": "decided", "reply": reply, "events": tuple(events)}
    elif domain == "revocation":
        events.append("read-pending-revocations-through-nofollow")
        if variant == "valid-canonical":
            result = {
                "outcome": "loaded", "loaded_entries": 1, "loaded_addresses": ("0x" + "2" * 40,),
                "events": tuple(events + ["normalize-address-and-restore-unique-key"]),
            }
        elif variant == "malformed-address":
            accepted = mutation == "accept-malformed-revocations"
            result = {
                "outcome": "loaded" if accepted else "rejected",
                "error": "" if accepted else "corrupt-malformed-entry",
                "loaded_entries": 1 if accepted else 0,
                "events": tuple(events + (["mutation-malformed-revocation-accepted"] if accepted else ["reject-malformed-revocation-entry"])),
            }
        elif variant == "overcap":
            ok = mutation == "ignore-revocation-cap"
            result = {
                "outcome": "loaded" if ok else "rejected", "error": "" if ok else "corrupt-overcap",
                "loaded_entries": 101 if ok else 0,
                "events": tuple(events + (["mutation-overcap-store-loaded"] if ok else ["reject-overcap-pending-store"])),
            }
        else:
            duplicates = variant == "duplicate-exact"
            if duplicates and mutation == "allow-duplicate-revocations":
                duplicates = False
                events.append("mutation-duplicate-revocations-last-write-wins")
            result = {
                "outcome": "rejected" if duplicates else "loaded",
                "error": "corrupt-duplicate-key" if duplicates else "",
                "loaded_entries": 0 if duplicates else 1,
                "events": tuple(events + (["reject-duplicate-normalized-pending-key"] if duplicates else ["overwrite-duplicate-pending-key"])),
            }
    else:
        result = _trigger_steps(variant, mutation, events)

    yield "evaluate the Wave116D boundary", replace(state, terminal=True, **result)


def fmt(s: S) -> str:
    return f"wave116d[{s.case}, out={s.outcome}, err={s.error or '-'}, q={len(s.queued_ids)}, cursor={s.cursor or '-'}]"


def missing_policy_uses_default_range(s: S) -> bool:
    return not s.terminal or s.case != "policy-missing" or (s.outcome == "default-loaded" and s.max_range_days == 14)


def policy_symlink_rejected_before_parse(s: S) -> bool:
    return not s.terminal or s.case != "policy-symlink" or (s.outcome == "rejected" and s.error == "symlink" and s.max_range_days == 0)


def nonregular_state_file_rejected_by_fstat(s: S) -> bool:
    return not s.terminal or s.case != "policy-nonregular" or (s.outcome == "rejected" and s.error == "not-regular")


def oversized_policy_rejected_before_parse(s: S) -> bool:
    return not s.terminal or s.case != "policy-oversized" or (s.outcome == "rejected" and s.error == "too-large")


def low_policy_range_clamps_inward_never_widens(s: S) -> bool:
    return not s.terminal or s.case != "policy-negative" or s.max_range_days == 1


def fractional_positive_policy_range_floors(s: S) -> bool:
    return not s.terminal or s.case != "policy-fractional" or s.max_range_days == 5


def high_policy_range_returns_conservative_default(s: S) -> bool:
    return not s.terminal or s.case != "policy-high" or s.max_range_days == 14


def unsafe_persisted_loop_indexes_fail_closed(s: S) -> bool:
    return not s.terminal or s.case not in {"loop-negative", "loop-fractional"} or (
        s.outcome == "rejected" and s.error == "invalid-loop-state"
    )


def unicode_name_suffixes_are_not_mention_boundaries(s: S) -> bool:
    return not s.terminal or s.case not in {"mention-unicode-self", "mention-unicode-broadcast"} or not s.reply


def exact_self_mention_still_replies(s: S) -> bool:
    return not s.terminal or s.case != "mention-exact-self" or s.reply


def malformed_runtime_turn_index_falls_back_safely(s: S) -> bool:
    return not s.terminal or s.case != "runtime-negative-turn" or (
        s.reply and "malformed-turn-index-falls-back-to-zero" in s.events
    )


def duplicate_revocation_keys_fail_closed(s: S) -> bool:
    return not s.terminal or s.case != "revocation-duplicate-exact" or (
        s.outcome == "rejected" and s.error == "corrupt-duplicate-key" and s.loaded_entries == 0
    )


def malformed_revocation_entries_fail_closed(s: S) -> bool:
    return not s.terminal or s.case != "revocation-malformed-address" or (
        s.outcome == "rejected" and s.error == "corrupt-malformed-entry" and s.loaded_entries == 0
    )


def valid_revocation_entry_restores_canonical_address(s: S) -> bool:
    return not s.terminal or s.case != "revocation-valid-canonical" or (
        s.outcome == "loaded" and s.loaded_entries == 1 and s.loaded_addresses == ("0x" + "2" * 40,)
    )


def overcap_revocation_store_fails_closed(s: S) -> bool:
    return not s.terminal or s.case != "revocation-overcap" or (s.outcome == "rejected" and s.loaded_entries == 0)


def truncated_history_cursor_is_last_processed_not_mailbox_final(s: S) -> bool:
    return not s.terminal or s.case != "trigger-truncated" or (
        s.cursor == "H3" and s.unprocessed_ids == ("h4",) and s.cursor != "Hfinal"
    )


def untruncated_history_cursor_can_reach_final(s: S) -> bool:
    return not s.terminal or s.case != "trigger-untruncated" or s.cursor == "Hfinal"


def incremental_history_is_filtered_by_configured_query(s: S) -> bool:
    return not s.terminal or s.case != "trigger-query-filter" or s.queued_ids == ("matching",)


def disabled_before_poll_never_fetches_or_queues(s: S) -> bool:
    return not s.terminal or s.case != "trigger-disabled-before" or (
        s.fetch_count == 0 and not s.queued_ids and s.outcome == "inactive-before-work"
    )


def inflight_removal_or_disable_cannot_queue_and_withholds_cursor(s: S) -> bool:
    return not s.terminal or s.case not in {"trigger-remove-inflight", "trigger-disable-inflight"} or (
        not s.queued_ids and s.cursor_withheld and s.unprocessed_ids == ("late-event",)
    )


def full_queue_withholds_cursor_and_keeps_event_unprocessed(s: S) -> bool:
    return not s.terminal or s.case != "trigger-queue-full" or (
        s.cursor_withheld and not s.queued_ids and s.unprocessed_ids == ("late-event",) and s.seen_marks == 0
    )


def active_autoallow_uses_standard_approval_once(s: S) -> bool:
    return not s.terminal or s.case != "trigger-autoallow-active" or (
        s.queued_ids == ("late-event",) and s.approval_count == 1
    )


def disabled_before_autoapprove_queues_but_never_executes(s: S) -> bool:
    return not s.terminal or s.case != "trigger-disable-before-approve" or (
        s.queued_ids == ("late-event",) and s.approval_count == 0
    )


def duplicate_candidates_are_deduplicated_before_processing(s: S) -> bool:
    return not s.terminal or s.case != "trigger-duplicate-candidates" or (
        s.candidates_processed == 1 and s.queued_ids == ("e1",)
    )


def cursor_advances_only_after_event_processing(s: S) -> bool:
    if not s.terminal or s.case not in {"trigger-untruncated", "trigger-autoallow-active", "trigger-duplicate-candidates"}:
        return True
    if "mutation-cursor-commit-before-event-processing" in s.events:
        return False
    queue_events = [event for event in s.events if event.startswith("queue-trigger-event-")]
    return bool(queue_events) and "advance-cursor-after-processed-events" in s.events and s.events.index(queue_events[-1]) < s.events.index("advance-cursor-after-processed-events")


SPECS = (
    ("missing policy uses the default range", missing_policy_uses_default_range),
    ("policy symlinks are rejected before parsing", policy_symlink_rejected_before_parse),
    ("nonregular state files are rejected by fstat", nonregular_state_file_rejected_by_fstat),
    ("oversized policy state is rejected before parsing", oversized_policy_rejected_before_parse),
    ("low policy ranges clamp inward and never widen", low_policy_range_clamps_inward_never_widens),
    ("positive fractional policy ranges floor", fractional_positive_policy_range_floors),
    ("high policy ranges return the conservative default", high_policy_range_returns_conservative_default),
    ("unsafe persisted loop indexes fail closed", unsafe_persisted_loop_indexes_fail_closed),
    ("Unicode name suffixes are not mention boundaries", unicode_name_suffixes_are_not_mention_boundaries),
    ("an exact self mention still replies", exact_self_mention_still_replies),
    ("a malformed runtime turn index falls back safely", malformed_runtime_turn_index_falls_back_safely),
    ("duplicate revocation keys fail closed", duplicate_revocation_keys_fail_closed),
    ("malformed revocation entries fail closed", malformed_revocation_entries_fail_closed),
    ("a valid revocation entry restores its canonical address", valid_revocation_entry_restores_canonical_address),
    ("an over-cap revocation store fails closed", overcap_revocation_store_fails_closed),
    ("truncated history advances only to the last processed record", truncated_history_cursor_is_last_processed_not_mailbox_final),
    ("untruncated history may reach the final cursor", untruncated_history_cursor_can_reach_final),
    ("incremental history is filtered by the configured query", incremental_history_is_filtered_by_configured_query),
    ("a trigger disabled before polling never fetches or queues", disabled_before_poll_never_fetches_or_queues),
    ("in-flight removal or disable cannot queue and withholds the cursor", inflight_removal_or_disable_cannot_queue_and_withholds_cursor),
    ("a full queue withholds the cursor and keeps the event unprocessed", full_queue_withholds_cursor_and_keeps_event_unprocessed),
    ("active auto-allow uses the standard approval path once", active_autoallow_uses_standard_approval_once),
    ("disable before auto-approve queues but never executes", disabled_before_autoapprove_queues_but_never_executes),
    ("duplicate candidates are deduplicated before processing", duplicate_candidates_are_deduplicated_before_processing),
    ("the cursor advances only after event processing", cursor_advances_only_after_event_processing),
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
        ("missing-policy-error", "mutation treating missing policy as an error blocks first-run safe defaults", missing_policy_uses_default_range),
        ("follow-symlink", "mutation following a policy symlink trusts a replaced path", policy_symlink_rejected_before_parse),
        ("skip-fstat-regular-check", "mutation skipping fstat admits nonregular state files", nonregular_state_file_rejected_by_fstat),
        ("ignore-size-limit", "mutation ignoring the byte cap admits unbounded policy state", oversized_policy_rejected_before_parse),
        ("low-clamp-default", "mutation widening a low range to default expands data exposure", low_policy_range_clamps_inward_never_widens),
        ("accept-invalid-loop-index", "mutation accepting unsafe loop indexes imports corrupt persisted scheduling state", unsafe_persisted_loop_indexes_fail_closed),
        ("ascii-mention-boundary", "mutation using ASCII-only boundaries treats Unicode suffixes as separate mentions", unicode_name_suffixes_are_not_mention_boundaries),
        ("unsafe-negative-turn", "mutation using a negative turn index misschedules the speaker", malformed_runtime_turn_index_falls_back_safely),
        ("allow-duplicate-revocations", "mutation letting duplicate revocation keys overwrite each other loses recovery debt", duplicate_revocation_keys_fail_closed),
        ("accept-malformed-revocations", "mutation accepting malformed revocation entries imports corrupt recovery state", malformed_revocation_entries_fail_closed),
        ("ignore-revocation-cap", "mutation ignoring the pending cap admits unbounded recovery state", overcap_revocation_store_fails_closed),
        ("truncate-final-cursor", "mutation using the mailbox final cursor skips unread history pages", truncated_history_cursor_is_last_processed_not_mailbox_final),
        ("drop-cursor-truncated", "mutation dropping the truncated cursor forces unsafe replay or reconciliation drift", truncated_history_cursor_is_last_processed_not_mailbox_final),
        ("skip-query-filter", "mutation skipping query filtering queues unrelated Gmail history", incremental_history_is_filtered_by_configured_query),
        ("skip-start-recheck", "mutation skipping the initial liveness recheck runs disabled trigger work", disabled_before_poll_never_fetches_or_queues),
        ("skip-inflight-recheck", "mutation skipping the in-flight liveness recheck queues removed trigger work", inflight_removal_or_disable_cannot_queue_and_withholds_cursor),
        ("advance-cursor-on-full", "mutation advancing the cursor on a full queue drops unprocessed events", full_queue_withholds_cursor_and_keeps_event_unprocessed),
        ("skip-autoapprove-recheck", "mutation skipping the pre-approval recheck executes a disabled trigger", disabled_before_autoapprove_queues_but_never_executes),
        ("no-candidate-dedup", "mutation failing to deduplicate candidates processes one Gmail event twice", duplicate_candidates_are_deduplicated_before_processing),
        ("commit-cursor-before-events", "mutation committing the cursor before processing loses events after a crash", cursor_advances_only_after_event_processing),
    )
    return [(_check(inv, pred, mutation), fmt, "counterexample") for mutation, inv, pred in variants]
