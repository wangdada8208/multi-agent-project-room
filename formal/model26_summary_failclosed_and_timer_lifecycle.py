"""Model 26 — encrypted-summary fail-closed rendering and owned UI callback lifecycle.

Grounding (real code, Wave 81B on origin/main de87a78):

- ``AssistantStatusStrip`` treats an encrypted room as locked whenever the
  encryption badge exists and its ``data-state`` is not exactly ``ready``, or
  while ``document.body`` carries ``parlor-room-locking``.  A missing badge is
  the ordinary unencrypted-room case.  Locked rows drop ``activity`` before the
  strip or Level-1 inspector derives a summary:
  ``frontend/src/components/room/AssistantStatusStrip.tsx`` and
  ``frontend/src/components/room/RoomInspector.tsx``.
- ``CommandPalette`` owns keyed retry timers in ``PaletteTimerRegistry``,
  replaces an old keyed timer before registering its replacement, removes each
  timer from the registry before running it, clears the registry on unmount,
  and cancels its opening animation frame:
  ``frontend/src/components/layout/CommandPalette.tsx``.
- ``MobileCommandDeck`` owns completion-restore timers in one effect-local set,
  removes the window listener on cleanup, and clears every pending timer on
  unmount: ``frontend/src/components/room/MobileCommandDeck.tsx``.
- ``RoomPage`` owns delayed DOM callbacks through ``useOwnedDomCallbacks``;
  timeout and animation-frame handles delete themselves before running and all
  surviving handles are canceled on unmount: ``frontend/src/pages/RoomPage.tsx``.

Finite scope: the summary machine covers one encryption badge, the five named
data states plus one representative unknown value, the locking class, one
Level-0 strip, and one Level-1 inspector surface.  The ``unknown`` value stands
for any present but unrecognized ``data-state`` such as the current
``connecting`` transition.  The timer machine covers one keyed timer channel
with two generations, two independent unkeyed timers, and one animation frame.
That is the smallest shape that exercises keyed replacement, independent
unkeyed ownership, rAF cancellation, unmount cleanup, and post-destruction time
advancement.  React state batching is not modeled; a dirty view means the
MutationObserver/effect flush has not yet produced a settled render.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

SummaryMutation = Literal[
    "none",
    "missing-state-fails-open",
    "unlocking-state-fails-open",
    "locking-class-ignored",
]
TimerMutation = Literal[
    "none",
    "rekey-without-clear",
    "timer-not-cancelled-on-unmount",
    "raf-not-cancelled-on-unmount",
    "unmount-skips-cleanup",
    "callback-does-not-unregister",
]

SUMMARY_MODEL = "encrypted-summary-fail-closed"
TIMER_MODEL = "ui-owned-timer-unmount-lifecycle"

DATA_STATES = ("missing", "locked", "unlocking", "ready", "error", "unknown")


# ── Encrypted assistant-summary fail-closed boundary ───────────────────────


@dataclass(frozen=True)
class SummaryState:
    badge_present: bool
    data_state: str
    locking: bool
    plaintext_available: bool
    level_one_open: bool
    strip_rendered: bool
    strip_plaintext: bool
    strip_dirty: bool
    level_one_rendered: bool
    level_one_plaintext: bool
    level_one_dirty: bool


SUMMARY_INITIAL = SummaryState(
    badge_present=False,
    data_state="missing",
    locking=False,
    plaintext_available=False,
    level_one_open=False,
    strip_rendered=False,
    strip_plaintext=False,
    strip_dirty=False,
    level_one_rendered=False,
    level_one_plaintext=False,
    level_one_dirty=False,
)


def invalidate_summary_views(state: SummaryState, **changes) -> SummaryState:
    return replace(state, strip_dirty=True, level_one_dirty=True, **changes)


def summary_unlocked(state: SummaryState, mutation: SummaryMutation) -> bool:
    if not state.badge_present:
        return True
    locked = state.data_state != "ready"
    if mutation == "missing-state-fails-open" and state.data_state == "missing":
        locked = False
    if mutation == "unlocking-state-fails-open" and state.data_state == "unlocking":
        locked = False
    if state.locking and mutation != "locking-class-ignored":
        locked = True
    return not locked


def summary_plaintext_visible(state: SummaryState, mutation: SummaryMutation) -> bool:
    return state.plaintext_available and summary_unlocked(state, mutation)


def render_strip(state: SummaryState, mutation: SummaryMutation) -> SummaryState:
    return replace(
        state,
        strip_rendered=True,
        strip_plaintext=summary_plaintext_visible(state, mutation),
        strip_dirty=False,
    )


def render_level_one(state: SummaryState, mutation: SummaryMutation) -> SummaryState:
    return replace(
        state,
        level_one_rendered=True,
        level_one_plaintext=summary_plaintext_visible(state, mutation),
        level_one_dirty=False,
    )


def summary_steps(state: SummaryState, mutation: SummaryMutation) -> Iterable[tuple[str, SummaryState]]:
    if not state.badge_present:
        yield "encrypted room mounts its badge before any data-state is assigned", invalidate_summary_views(
            state,
            badge_present=True,
            data_state="missing",
            locking=False,
        )
    else:
        for next_state in DATA_STATES:
            if next_state == state.data_state:
                continue
            yield f"encryption badge data-state becomes {next_state}", invalidate_summary_views(
                state,
                data_state=next_state,
            )
        if state.locking:
            yield "lock transition removes parlor-room-locking", invalidate_summary_views(
                state,
                locking=False,
            )
        else:
            yield "lock transition adds parlor-room-locking", invalidate_summary_views(
                state,
                locking=True,
            )

    if not state.plaintext_available:
        yield "an assistant plaintext summary becomes available in the rendered room stream", invalidate_summary_views(
            state,
            plaintext_available=True,
        )

    if state.level_one_open:
        yield "Level 1 inspector closes and drops its rendered summary surface", replace(
            state,
            level_one_open=False,
            level_one_rendered=False,
            level_one_plaintext=False,
            level_one_dirty=False,
        )
    else:
        yield "Level 1 inspector opens", replace(
            state,
            level_one_open=True,
            level_one_dirty=True,
        )

    expected_strip = summary_plaintext_visible(state, mutation)
    if not state.strip_rendered or state.strip_dirty or state.strip_plaintext != expected_strip:
        yield "AssistantStatusStrip flushes a settled Level-0 summary render", render_strip(state, mutation)

    if state.level_one_open:
        expected_level_one = summary_plaintext_visible(state, mutation)
        if (
            not state.level_one_rendered
            or state.level_one_dirty
            or state.level_one_plaintext != expected_level_one
        ):
            yield "RoomInspector flushes a settled Level-1 summary render", render_level_one(state, mutation)


def settled_summary_plaintexts(state: SummaryState) -> tuple[bool, ...]:
    values = []
    if state.strip_rendered and not state.strip_dirty:
        values.append(state.strip_plaintext)
    if state.level_one_open and state.level_one_rendered and not state.level_one_dirty:
        values.append(state.level_one_plaintext)
    return tuple(values)


def encrypted_nonready_state_never_exposes_summary_plaintext(state: SummaryState) -> bool:
    if not state.badge_present or state.data_state == "ready":
        return True
    return not any(settled_summary_plaintexts(state))


def locking_transition_never_exposes_summary_plaintext(state: SummaryState) -> bool:
    if not state.badge_present or not state.locking:
        return True
    return not any(settled_summary_plaintexts(state))


def summary_plaintext_only_in_plain_room_or_ready_nonlocking_encrypted_room(state: SummaryState) -> bool:
    for plaintext in settled_summary_plaintexts(state):
        if plaintext and state.badge_present and (state.data_state != "ready" or state.locking):
            return False
    return True


def settled_ready_nonlocking_encrypted_render_is_not_overlocked(state: SummaryState) -> bool:
    if not (
        state.plaintext_available
        and state.badge_present
        and state.data_state == "ready"
        and not state.locking
    ):
        return True
    if state.strip_rendered and not state.strip_dirty and not state.strip_plaintext:
        return False
    if (
        state.level_one_open
        and state.level_one_rendered
        and not state.level_one_dirty
        and not state.level_one_plaintext
    ):
        return False
    return True


def settled_plain_room_render_is_not_overlocked(state: SummaryState) -> bool:
    if state.badge_present or not state.plaintext_available:
        return True
    if state.strip_rendered and not state.strip_dirty and not state.strip_plaintext:
        return False
    if (
        state.level_one_open
        and state.level_one_rendered
        and not state.level_one_dirty
        and not state.level_one_plaintext
    ):
        return False
    return True


def fmt_summary(state: SummaryState) -> str:
    return (
        f"badge={state.badge_present}, dataState={state.data_state}, locking={state.locking}, "
        f"plaintextAvailable={state.plaintext_available}, levelOneOpen={state.level_one_open}, "
        f"strip=(rendered={state.strip_rendered}, plaintext={state.strip_plaintext}, dirty={state.strip_dirty}), "
        f"levelOne=(rendered={state.level_one_rendered}, plaintext={state.level_one_plaintext}, dirty={state.level_one_dirty})"
    )


# ── Owned timer/rAF unmount lifecycle ──────────────────────────────────────


# kind, channel, accesses-dom
HANDLE_SPECS = {
    "keyed-focus-0": ("timer", "keyed", True),
    "keyed-focus-1": ("timer", "keyed", True),
    "unkeyed-completion-0": ("timer", "unkeyed", False),
    "unkeyed-highlight-1": ("timer", "unkeyed", True),
    "raf-focus-0": ("raf", "raf", True),
}
KEYED_HANDLES = tuple(handle for handle, (_kind, channel, _dom) in HANDLE_SPECS.items() if channel == "keyed")
UNKEYED_HANDLES = tuple(handle for handle, (_kind, channel, _dom) in HANDLE_SPECS.items() if channel == "unkeyed")
RAF_HANDLES = tuple(handle for handle, (_kind, channel, _dom) in HANDLE_SPECS.items() if channel == "raf")
COUNTER_CAP = 8


@dataclass(frozen=True)
class TimerLifecycleState:
    mounted: bool
    ever_mounted: bool
    dom_destroyed: bool
    live_handles: frozenset[str]
    fired_handles: frozenset[str]
    next_keyed: int
    next_unkeyed: int
    next_raf: int
    callback_runs: int
    post_unmount_runs: int
    destroyed_dom_accesses: int
    duplicate_runs: int


TIMER_INITIAL = TimerLifecycleState(
    mounted=False,
    ever_mounted=False,
    dom_destroyed=False,
    live_handles=frozenset(),
    fired_handles=frozenset(),
    next_keyed=0,
    next_unkeyed=0,
    next_raf=0,
    callback_runs=0,
    post_unmount_runs=0,
    destroyed_dom_accesses=0,
    duplicate_runs=0,
)


def handle_kind(handle: str) -> str:
    return HANDLE_SPECS[handle][0]


def handle_accesses_dom(handle: str) -> bool:
    return HANDLE_SPECS[handle][2]


def handles_of_kind(handles: Iterable[str], kind: str) -> frozenset[str]:
    return frozenset(handle for handle in handles if handle_kind(handle) == kind)


def capped(value: int) -> int:
    return min(value, COUNTER_CAP)


def fire_handles(state: TimerLifecycleState, kind: str, mutation: TimerMutation) -> TimerLifecycleState:
    live = set(state.live_handles)
    fired = set(state.fired_handles)
    callback_runs = state.callback_runs
    post_unmount_runs = state.post_unmount_runs
    destroyed_dom_accesses = state.destroyed_dom_accesses
    duplicate_runs = state.duplicate_runs
    for handle in sorted(handles_of_kind(state.live_handles, kind)):
        if handle in fired:
            duplicate_runs = capped(duplicate_runs + 1)
        fired.add(handle)
        callback_runs = capped(callback_runs + 1)
        if not state.mounted:
            post_unmount_runs = capped(post_unmount_runs + 1)
        if state.dom_destroyed and handle_accesses_dom(handle):
            destroyed_dom_accesses = capped(destroyed_dom_accesses + 1)
        if mutation != "callback-does-not-unregister":
            live.remove(handle)
    return replace(
        state,
        live_handles=frozenset(live),
        fired_handles=frozenset(fired),
        callback_runs=callback_runs,
        post_unmount_runs=post_unmount_runs,
        destroyed_dom_accesses=destroyed_dom_accesses,
        duplicate_runs=duplicate_runs,
    )


def timer_lifecycle_steps(
    state: TimerLifecycleState,
    mutation: TimerMutation,
) -> Iterable[tuple[str, TimerLifecycleState]]:
    if not state.ever_mounted:
        yield "component mounts with a live jsdom document", replace(
            state,
            mounted=True,
            ever_mounted=True,
        )

    if state.mounted:
        if state.next_keyed < len(KEYED_HANDLES):
            handle = KEYED_HANDLES[state.next_keyed]
            live = set(state.live_handles)
            replacing = state.next_keyed > 0
            if mutation == "rekey-without-clear" and replacing:
                label = "mutation: keyed retry re-registration keeps the replaced timer alive"
            else:
                live.difference_update(KEYED_HANDLES)
                label = (
                    "keyed retry re-registration clears the replaced timer"
                    if replacing
                    else "component registers the first keyed retry timer"
                )
            live.add(handle)
            yield label, replace(
                state,
                live_handles=frozenset(live),
                next_keyed=state.next_keyed + 1,
            )

        if state.next_unkeyed < len(UNKEYED_HANDLES):
            handle = UNKEYED_HANDLES[state.next_unkeyed]
            yield "component registers an independent unkeyed timeout", replace(
                state,
                live_handles=state.live_handles | {handle},
                next_unkeyed=state.next_unkeyed + 1,
            )

        if state.next_raf < len(RAF_HANDLES):
            handle = RAF_HANDLES[state.next_raf]
            yield "component registers an owned animation frame", replace(
                state,
                live_handles=state.live_handles | {handle},
                next_raf=state.next_raf + 1,
            )

        if mutation == "unmount-skips-cleanup":
            keep = set(state.live_handles)
            label = "mutation: component unmount skips every owned-callback cleanup"
        elif mutation == "timer-not-cancelled-on-unmount":
            keep = set(handles_of_kind(state.live_handles, "timer"))
            label = "mutation: component unmount leaves owned timeouts pending"
        elif mutation == "raf-not-cancelled-on-unmount":
            keep = set(handles_of_kind(state.live_handles, "raf"))
            label = "mutation: component unmount leaves the animation frame pending"
        else:
            keep = set()
            label = "component unmount clears every owned timeout and animation frame"
        yield label, replace(
            state,
            mounted=False,
            live_handles=frozenset(keep),
        )

    if state.ever_mounted and not state.mounted and not state.dom_destroyed:
        yield "jsdom destroys the document after component unmount", replace(
            state,
            dom_destroyed=True,
        )

    if handles_of_kind(state.live_handles, "timer"):
        yield "time advances and every pending timeout reaches its deadline", fire_handles(state, "timer", mutation)

    if handles_of_kind(state.live_handles, "raf"):
        yield "the browser advances one animation frame", fire_handles(state, "raf", mutation)


def unmounted_component_has_no_live_owned_handles(state: TimerLifecycleState) -> bool:
    return state.mounted or not state.live_handles


def no_owned_callback_runs_after_unmount(state: TimerLifecycleState) -> bool:
    return state.post_unmount_runs == 0


def no_callback_accesses_destroyed_dom(state: TimerLifecycleState) -> bool:
    return state.destroyed_dom_accesses == 0


def keyed_reentry_leaves_at_most_one_live_handle(state: TimerLifecycleState) -> bool:
    return sum(1 for handle in state.live_handles if handle in KEYED_HANDLES) <= 1


def every_owned_callback_runs_at_most_once(state: TimerLifecycleState) -> bool:
    return state.duplicate_runs == 0


def fmt_timer(state: TimerLifecycleState) -> str:
    live = ",".join(sorted(state.live_handles)) or "none"
    fired = ",".join(sorted(state.fired_handles)) or "none"
    return (
        f"mounted={state.mounted}, domDestroyed={state.dom_destroyed}, live={live}, fired={fired}, "
        f"postUnmountRuns={state.post_unmount_runs}, destroyedDomAccesses={state.destroyed_dom_accesses}, "
        f"duplicateRuns={state.duplicate_runs}"
    )


# ── Harness registration ───────────────────────────────────────────────────


def _summary_check(invariant: str, predicate, mutation: SummaryMutation = "none"):
    return bfs_check(
        model=SUMMARY_MODEL if mutation == "none" else f"{SUMMARY_MODEL}/{mutation}",
        invariant=invariant,
        initial=(SUMMARY_INITIAL,),
        successors=lambda state: summary_steps(state, mutation),
        holds=predicate,
    )


def _timer_check(invariant: str, predicate, mutation: TimerMutation = "none"):
    return bfs_check(
        model=TIMER_MODEL if mutation == "none" else f"{TIMER_MODEL}/{mutation}",
        invariant=invariant,
        initial=(TIMER_INITIAL,),
        successors=lambda state: timer_lifecycle_steps(state, mutation),
        holds=predicate,
    )


SUMMARY_SPECS = (
    (
        "encrypted missing or non-ready data-state never exposes settled summary plaintext",
        encrypted_nonready_state_never_exposes_summary_plaintext,
    ),
    (
        "parlor-room-locking never exposes settled summary plaintext even when data-state is ready",
        locking_transition_never_exposes_summary_plaintext,
    ),
    (
        "summary plaintext is confined to plain rooms or ready non-locking encrypted rooms",
        summary_plaintext_only_in_plain_room_or_ready_nonlocking_encrypted_room,
    ),
    (
        "a settled ready non-locking encrypted render is not overlocked when plaintext exists",
        settled_ready_nonlocking_encrypted_render_is_not_overlocked,
    ),
    (
        "a settled plain-room render without an encryption badge is not overlocked",
        settled_plain_room_render_is_not_overlocked,
    ),
)

TIMER_SPECS = (
    (
        "an unmounted component has no live owned timeout or animation-frame handle",
        unmounted_component_has_no_live_owned_handles,
    ),
    (
        "no owned timer or animation-frame callback runs after component unmount",
        no_owned_callback_runs_after_unmount,
    ),
    (
        "no owned callback accesses the jsdom document after it is destroyed",
        no_callback_accesses_destroyed_dom,
    ),
    (
        "keyed timer re-entry leaves at most one live handle for that key",
        keyed_reentry_leaves_at_most_one_live_handle,
    ),
    (
        "every registered owned callback runs at most once",
        every_owned_callback_runs_at_most_once,
    ),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [
            (_summary_check(name, predicate), fmt_summary, "proved")
            for name, predicate in SUMMARY_SPECS
        ]
        checks.extend(
            (_timer_check(name, predicate), fmt_timer, "proved")
            for name, predicate in TIMER_SPECS
        )
        return checks

    summary_variants = (
        (
            "missing-state-fails-open",
            "mutation treating a missing encryption data-state as unlocked exposes summary plaintext",
            encrypted_nonready_state_never_exposes_summary_plaintext,
        ),
        (
            "unlocking-state-fails-open",
            "mutation treating the unlocking transition as ready exposes summary plaintext",
            encrypted_nonready_state_never_exposes_summary_plaintext,
        ),
        (
            "locking-class-ignored",
            "mutation ignoring parlor-room-locking exposes summary plaintext during lock exit",
            locking_transition_never_exposes_summary_plaintext,
        ),
    )
    timer_variants = (
        (
            "rekey-without-clear",
            "mutation failing to clear a replaced keyed timer leaves two live handles",
            keyed_reentry_leaves_at_most_one_live_handle,
        ),
        (
            "timer-not-cancelled-on-unmount",
            "mutation leaving an owned timeout pending lets it run after unmount",
            no_owned_callback_runs_after_unmount,
        ),
        (
            "raf-not-cancelled-on-unmount",
            "mutation leaving an animation frame pending lets it run after unmount",
            no_owned_callback_runs_after_unmount,
        ),
        (
            "unmount-skips-cleanup",
            "mutation skipping unmount cleanup lets a callback access destroyed DOM",
            no_callback_accesses_destroyed_dom,
        ),
        (
            "callback-does-not-unregister",
            "mutation keeping a fired handle registered executes the owned callback twice",
            every_owned_callback_runs_at_most_once,
        ),
    )

    checks = []
    for mutation, invariant, predicate in summary_variants:
        checks.append((_summary_check(invariant, predicate, mutation), fmt_summary, "counterexample"))
    for mutation, invariant, predicate in timer_variants:
        checks.append((_timer_check(invariant, predicate, mutation), fmt_timer, "counterexample"))
    return checks
