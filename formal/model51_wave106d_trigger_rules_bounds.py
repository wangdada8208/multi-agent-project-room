"""Model 51 — Wave 106D trigger persistence and rules input boundaries.

Grounding in Wave 106D (PR #328): ``workers/xmtp-member/src/triggers.ts``
normalizes persisted trigger state through bounded text, timestamp, count, and
seen-id rules; rejects the whole store when any trigger is malformed; slices an
oversize valid store to the newest configured limit and rewrites it.  The poll
loop seeds a first-run baseline without enqueueing history and, when rate
limited, leaves later events unseen and withholds the history cursor.
``workers/xmtp-member/src/rulesEngine.ts`` bounds persisted house/actor rule
counts and key sizes, drops invalid shapes, and keeps Hub suggestions unable to
widen local authority.

Finite scope: triggers and rules are represented by their security-relevant
counts, validity classes, cursor visibility, and queue identity.  Gmail JSON and
consent queue internals are outside this boundary; the model covers ordering and
persistent state shape.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

STORE_MODEL = "wave106d-trigger-persisted-state-bounded-failclosed-store"
ENGINE_MODEL = "wave106d-trigger-baseline-rate-cursor-dedup-boundary"
RULES_MODEL = "wave106d-rules-bounded-input-and-hub-no-widening-boundary"

StoreMutation = Literal["none", "seen-unbounded", "corrupt-item-dropped"]
EngineMutation = Literal["none", "rate-limit-marks-seen-advances-cursor"]
RulesMutation = Literal["none", "rules-unbounded", "hub-allow-widens"]


# ── Machine 1: hostile persisted trigger state ──


@dataclass(frozen=True)
class TriggerStoreState:
    scenario: str  # hostile-valid / invalid-entry / overflow-store
    stage: str = "normalize"  # normalize / store / terminal
    terminal: bool = False
    success: bool = False
    seen_count: int = 0
    max_seen_chars: int = 0
    newest_seen_retained: bool = False
    history_cursor_defined: bool = False
    timestamps_defined: bool = False
    window_count: int = 0
    failure_count: int = 0
    items_in: int = 0
    items_out: int = 0
    rewrite_persisted: bool = False
    corrupt_rejected: bool = False
    invalid_dropped: bool = False
    events: tuple[str, ...] = ()


STORE_INITIAL = (
    TriggerStoreState("hostile-valid", items_in=1),
    TriggerStoreState("invalid-entry", items_in=1),
    TriggerStoreState("overflow-store", items_in=130),
)


def _store_terminal(state: TriggerStoreState, success: bool, events: tuple[str, ...], **updates) -> TriggerStoreState:
    return replace(state, stage="terminal", terminal=True, success=success, events=events, **updates)


def _store_steps(state: TriggerStoreState, mutation: StoreMutation) -> Iterable[tuple[str, TriggerStoreState]]:
    if state.terminal:
        return
    if state.stage == "normalize":
        if state.scenario == "invalid-entry":
            if mutation == "corrupt-item-dropped":
                yield "mutation: a malformed trigger is silently dropped and the rest load", replace(
                    state,
                    stage="store",
                    invalid_dropped=True,
                    items_out=1,
                    events=state.events + ("mutation-drop-invalid-trigger",),
                )
                return
            yield "one malformed trigger makes the whole store corrupt instead of loading a partial view", _store_terminal(
                state,
                False,
                state.events + ("normalizeState-null", "raw-count-mismatch", "throw-corrupt-store"),
                corrupt_rejected=True,
            )
            return
        bounded = mutation != "seen-unbounded"
        yield "normalize valid triggers through seen-id text timestamp and count bounds", replace(
            state,
            stage="store",
            seen_count=500 if bounded else 620,
            max_seen_chars=256 if bounded else 600,
            newest_seen_retained=True,
            history_cursor_defined=False,
            timestamps_defined=False,
            window_count=1000 if bounded else 999999999,
            failure_count=1024 if bounded else 999999999,
            items_out=state.items_in,
            events=state.events + ("boundedStoredText", "boundedStoredTimestamp", "boundedStoredCount", "slice-last-500-seen"),
        )
        return
    if state.stage == "store":
        if state.scenario == "overflow-store":
            yield "an over-limit valid store keeps the newest 128 triggers and persists the bounded rewrite", _store_terminal(
                state,
                True,
                state.events + ("slice-last-maxTriggers", "writeJsonSecure-bounded-store"),
                items_out=128,
                rewrite_persisted=True,
            )
            return
        yield "a valid bounded store loads without rewriting", _store_terminal(
            state,
            True,
            state.events + ("load-valid-store",),
        )


def valid_persisted_trigger_state_is_clamped_to_seen_text_time_and_count_bounds(state: TriggerStoreState) -> bool:
    if state.scenario != "hostile-valid" or not state.terminal or not state.success:
        return True
    return (
        state.seen_count <= 500
        and state.max_seen_chars <= 256
        and state.newest_seen_retained
        and not state.history_cursor_defined
        and not state.timestamps_defined
        and 0 <= state.window_count <= 1000
        and 0 <= state.failure_count <= 1024
    )


def malformed_triggers_fail_the_whole_store_and_overflow_rewrites_only_the_newest_bounded_valid_items(state: TriggerStoreState) -> bool:
    if state.invalid_dropped:
        return False
    if state.scenario == "invalid-entry":
        return not state.terminal or (not state.success and state.corrupt_rejected)
    if state.scenario == "overflow-store" and state.terminal:
        return state.success and state.items_out == 128 and state.rewrite_persisted
    return True


def fmt_store(state: TriggerStoreState) -> str:
    return f"trigstore[{state.scenario}/{state.stage}, seen={state.seen_count}/{state.max_seen_chars}, items={state.items_out}, corrupt={state.corrupt_rejected}]"


# ── Machine 2: baseline, rate-limit cursor withholding, and replay dedup ──


@dataclass(frozen=True)
class TriggerEngineState:
    scenario: str  # baseline / rate-limit
    stage: str = "first"  # first / second / terminal
    terminal: bool = False
    events_listed: tuple[str, ...] = ()
    seen: frozenset[str] = frozenset()
    queued: frozenset[str] = frozenset()
    queue_appends: tuple[str, ...] = ()
    window_count: int = 0
    max_per_hour: int = 2
    cursor_advanced: bool = False
    cursor_withheld: bool = False
    baseline_seeded: bool = False
    terminal_events: tuple[str, ...] = ()


ENGINE_INITIAL = (
    TriggerEngineState("baseline", events_listed=("old1", "old2")),
    TriggerEngineState("rate-limit", events_listed=("e1", "e2", "e3")),
)


def _engine_steps(state: TriggerEngineState, mutation: EngineMutation) -> Iterable[tuple[str, TriggerEngineState]]:
    if state.terminal:
        return
    if state.scenario == "baseline":
        yield "the first poll seeds current history as seen and stores the cursor without enqueueing old mail", replace(
            state,
            stage="terminal",
            terminal=True,
            seen=frozenset(state.events_listed),
            cursor_advanced=True,
            baseline_seeded=True,
        )
        return

    if state.stage == "first":
        first_two = frozenset(state.events_listed[:2])
        limited = state.events_listed[2]
        if mutation == "rate-limit-marks-seen-advances-cursor":
            yield "mutation: the rate-limited event is marked seen and the cursor advances", replace(
                state,
                stage="second",
                seen=first_two | {limited},
                queued=first_two,
                queue_appends=tuple(state.events_listed[:2]),
                window_count=2,
                cursor_advanced=True,
            )
            return
        yield "the hourly cutoff leaves the unprocessed event unseen and withholds the history cursor", replace(
            state,
            stage="second",
            seen=first_two,
            queued=first_two,
            queue_appends=tuple(state.events_listed[:2]),
            window_count=2,
            cursor_withheld=True,
            terminal_events=state.events_listed,
        )
        return

    if state.stage == "second":
        remaining = frozenset(state.events_listed) - state.seen
        yield "the next window replays only unseen events and appends each consent request once", replace(
            state,
            stage="terminal",
            terminal=True,
            seen=frozenset(state.events_listed),
            queued=state.queued | remaining,
            queue_appends=state.queue_appends + tuple(sorted(remaining)),
            window_count=len(remaining),
            cursor_advanced=bool(remaining) or state.cursor_advanced,
            terminal_events=state.events_listed,
        )


def first_trigger_poll_seeds_baseline_without_enqueueing_history(state: TriggerEngineState) -> bool:
    if state.scenario != "baseline" or not state.terminal:
        return True
    return state.baseline_seeded and state.cursor_advanced and state.seen == frozenset(state.events_listed) and not state.queued


def rate_limit_withholds_cursor_and_later_windows_reconsider_each_event_exactly_once(state: TriggerEngineState) -> bool:
    if state.scenario != "rate-limit":
        return True
    if state.stage == "second" and not state.cursor_withheld and not state.terminal:
        return False
    if not state.terminal:
        return True
    events = frozenset(state.events_listed)
    return (
        state.queued == events
        and frozenset(state.queue_appends) == events
        and len(state.queue_appends) == len(events)
        and state.seen == events
    )


def fmt_engine(state: TriggerEngineState) -> str:
    return f"trigengine[{state.scenario}/{state.stage}, seen={len(state.seen)}, queued={len(state.queued)}, cursor+={state.cursor_advanced}, withheld={state.cursor_withheld}]"


# ── Machine 3: bounded rules and Hub no-widening ──


@dataclass(frozen=True)
class RulesState:
    stage: str = "normalize"  # normalize / merge / terminal
    terminal: bool = False
    house_count: int = 0
    actor_count: int = 0
    max_actor_scope_count: int = 0
    invalid_shapes_dropped: bool = False
    long_keys_dropped: bool = False
    normalized_lowercase: bool = False
    hub_scope_count: int = 0
    hub_note_count: int = 0
    max_note_chars: int = 0
    markdown_chars: int = 0
    hub_allow_present: bool = False
    local_floor_cannot: bool = True
    local_scope_wins: bool = False
    actor_override_wins: bool = False
    hub_widened_local: bool = False
    events: tuple[str, ...] = ()


RULES_INITIAL = (RulesState(),)


def _rules_steps(state: RulesState, mutation: RulesMutation) -> Iterable[tuple[str, RulesState]]:
    if state.terminal:
        return
    if state.stage == "normalize":
        bounded = mutation != "rules-unbounded"
        yield "normalize house and actor rules through count key-length decision and normalization boundaries", replace(
            state,
            stage="merge",
            house_count=256 if bounded else 300,
            actor_count=128 if bounded else 150,
            max_actor_scope_count=256 if bounded else 300,
            invalid_shapes_dropped=bounded,
            long_keys_dropped=bounded,
            normalized_lowercase=True,
            events=state.events + ("boundedEntries-house-256", "boundedEntries-actors-128", "validRuleScope-and-isDecision"),
        )
        return
    if state.stage == "merge":
        widens = mutation == "hub-allow-widens"
        yield "normalize Hub suggestions, downgrade remote allow, merge them below local rules and the local cannot floor", replace(
            state,
            stage="terminal",
            terminal=True,
            hub_scope_count=64,
            hub_note_count=32,
            max_note_chars=280,
            markdown_chars=4096,
            hub_allow_present=widens,
            local_scope_wins=not widens,
            actor_override_wins=True,
            hub_widened_local=widens,
            events=state.events + ("normalizeHubRoomSettings", "remote-allow-becomes-ask", "mergeHubHouseRules-local-priority"),
        )


def rules_inputs_are_bounded_and_hub_suggestions_never_widen_local_authority(state: RulesState) -> bool:
    if state.house_count > 256 or state.actor_count > 128 or state.max_actor_scope_count > 256:
        return False
    if state.hub_widened_local or state.hub_allow_present:
        return False
    if not state.terminal:
        return True
    return (
        state.invalid_shapes_dropped
        and state.long_keys_dropped
        and state.normalized_lowercase
        and state.hub_scope_count <= 64
        and state.hub_note_count <= 32
        and state.max_note_chars <= 280
        and state.markdown_chars <= 4096
        and state.local_floor_cannot
        and state.local_scope_wins
        and state.actor_override_wins
    )


def fmt_rules(state: RulesState) -> str:
    return f"rules[{state.stage}, house={state.house_count}, actors={state.actor_count}, huballow={state.hub_allow_present}, widen={state.hub_widened_local}]"


# ── Harness ──


def _store_check(invariant: str, predicate, mutation: StoreMutation = "none"):
    return bfs_check(model=STORE_MODEL if mutation == "none" else f"{STORE_MODEL}/{mutation}", invariant=invariant,
        initial=STORE_INITIAL, successors=lambda state: _store_steps(state, mutation), holds=predicate)


def _engine_check(invariant: str, predicate, mutation: EngineMutation = "none"):
    return bfs_check(model=ENGINE_MODEL if mutation == "none" else f"{ENGINE_MODEL}/{mutation}", invariant=invariant,
        initial=ENGINE_INITIAL, successors=lambda state: _engine_steps(state, mutation), holds=predicate)


def _rules_check(invariant: str, predicate, mutation: RulesMutation = "none"):
    return bfs_check(model=RULES_MODEL if mutation == "none" else f"{RULES_MODEL}/{mutation}", invariant=invariant,
        initial=RULES_INITIAL, successors=lambda state: _rules_steps(state, mutation), holds=predicate)


STORE_SPECS = (
    ("valid persisted trigger state is clamped to seen text time and count bounds", valid_persisted_trigger_state_is_clamped_to_seen_text_time_and_count_bounds),
    ("malformed triggers fail the whole store and overflow rewrites only the newest bounded valid items", malformed_triggers_fail_the_whole_store_and_overflow_rewrites_only_the_newest_bounded_valid_items),
)
ENGINE_SPECS = (
    ("first trigger poll seeds baseline without enqueueing history", first_trigger_poll_seeds_baseline_without_enqueueing_history),
    ("rate limit withholds cursor and later windows reconsider each event exactly once", rate_limit_withholds_cursor_and_later_windows_reconsider_each_event_exactly_once),
)
RULES_SPECS = (
    ("rules inputs are bounded and hub suggestions never widen local authority", rules_inputs_are_bounded_and_hub_suggestions_never_widen_local_authority),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [(_store_check(name, predicate), fmt_store, "proved") for name, predicate in STORE_SPECS]
        checks.extend((_engine_check(name, predicate), fmt_engine, "proved") for name, predicate in ENGINE_SPECS)
        checks.extend((_rules_check(name, predicate), fmt_rules, "proved") for name, predicate in RULES_SPECS)
        return checks
    checks = []
    for mutation, invariant, predicate in (
        ("seen-unbounded", "mutation removing persisted trigger bounds accepts hostile oversized state", valid_persisted_trigger_state_is_clamped_to_seen_text_time_and_count_bounds),
        ("corrupt-item-dropped", "mutation dropping malformed trigger items violates fail-closed store loading", malformed_triggers_fail_the_whole_store_and_overflow_rewrites_only_the_newest_bounded_valid_items),
    ):
        checks.append((_store_check(invariant, predicate, mutation), fmt_store, "counterexample"))
    checks.append((_engine_check(
        "mutation marking a rate-limited event seen and advancing cursor loses pending work",
        rate_limit_withholds_cursor_and_later_windows_reconsider_each_event_exactly_once,
        "rate-limit-marks-seen-advances-cursor",
    ), fmt_engine, "counterexample"))
    for mutation, invariant in (
        ("rules-unbounded", "mutation removing rules input bounds accepts oversized authority data"),
        ("hub-allow-widens", "mutation treating Hub allow as authority widens local control"),
    ):
        checks.append((_rules_check(invariant, rules_inputs_are_bounded_and_hub_suggestions_never_widen_local_authority, mutation), fmt_rules, "counterexample"))
    return checks
