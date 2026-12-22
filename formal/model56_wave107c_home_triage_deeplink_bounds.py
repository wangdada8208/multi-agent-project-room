"""Model 56 — Wave 107C home triage isolation and room deep-link boundaries.

Grounding in Wave 107C (PR #340) on origin/main:

- ``frontend/src/lib/domain/homeTriage.ts`` builds the new working/completion
  pulse lanes outside the actionable attention queue.  Viewer rooms are
  excluded, only ``working`` seats enter the working lane, and completion rows
  are successful completion metadata with direct activity links.
- ``frontend/src/components/home/HomeAttention.tsx`` still returns ``null``
  when active and snoozed actionable items are both empty.  ``HomeTriagePulse``
  is a separate component rendered by ``HomePage`` so overview rows cannot
  resurrect the empty queue container.
- ``frontend/src/lib/domain/attentionQueue.ts`` encodes approval, blocked, and
  review deep links into room routes with exact focus parameters.
- ``frontend/src/pages/RoomPage.tsx`` waits for room data, handles only known
  focus intents and existing seat/redemption targets, routes review to the
  checklist, assistant rows to peek/checklist plus exact-seat focus, approval
  rows to the decision surface, and uses a composite handled key to avoid
  duplicate handling.

Finite scope: React rendering is represented by mount/null facts and navigation
actions.  URL encoding is checked at the boundary shape; browser scrolling and
focus timing are represented as ordered action events rather than layout pixels.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal
from urllib.parse import quote

from modelcheck import bfs_check

HOME_MODEL = "wave107c-home-triage-pulse-empty-attention-isolation"
HREF_MODEL = "wave107c-attention-deep-link-href-shape-encoding"
ROOM_LINK_MODEL = "wave107c-room-focus-deep-link-routing-once-boundary"

# ── Machine 1: pulse construction and empty-queue isolation ───────────────

# case -> scenario kind
HOME_CASES = {
    "owner-working": "owner-working",
    "owner-blocked-not-working": "owner-blocked",
    "viewer-working": "viewer-working",
    "completion-ok": "completion-ok",
    "completion-failed": "completion-failed",
    "completion-verdict-approved": "completion-approved",
    "viewer-completion": "viewer-completion",
    "empty-all": "empty",
}

HomeMutation = Literal[
    "none",
    "viewer-rows-included",
    "blocked-in-working-lane",
    "href-unencoded",
    "failed-completion-included",
    "pulse-inside-attention",
    "empty-attention-rendered",
]


@dataclass(frozen=True)
class HomeTriageState:
    case: str
    terminal: bool = False
    working_count: int = 0
    completion_count: int = 0
    working_href: str = ""
    completion_href: str = ""
    lane_sorted: bool = True
    pulse_mounted: bool = False
    pulse_inside_attention: bool = False
    attention_mounted: bool = False
    attention_item_count: int = 0
    snoozed_item_count: int = 0
    events: tuple[str, ...] = ()


HOME_INITIAL = tuple(HomeTriageState(case) for case in HOME_CASES)


def home_triage_steps(state: HomeTriageState, mutation: HomeMutation) -> Iterable[tuple[str, HomeTriageState]]:
    if state.terminal:
        return
    kind = HOME_CASES[state.case]
    events = ["read-home-summary"]
    working_count = 0
    completion_count = 0
    working_href = ""
    completion_href = ""

    include_working = kind == "owner-working"
    if mutation == "viewer-rows-included" and kind == "viewer-working":
        include_working = True
    if mutation == "blocked-in-working-lane" and kind == "owner-blocked":
        include_working = True
    if include_working:
        working_count = 1
        if mutation == "href-unencoded":
            working_href = "/rooms/room 1?focus=assistant&seat=seat 1"
            events.append("mutation-unencoded-assistant-href")
        else:
            working_href = assistant_href("room 1", "seat 1")
            events.append("working-row-direct-assistant-focus-href")

    include_completion = kind in {"completion-ok", "completion-approved"}
    if mutation == "failed-completion-included" and kind == "completion-failed":
        include_completion = True
    if mutation == "viewer-rows-included" and kind == "viewer-completion":
        include_completion = True
    if include_completion:
        completion_count = 1
        completion_href = f"/rooms/{quote('room 1', safe='')}?panel=activity"
        events.append("completion-row-success-metadata-activity-href")

    pulse_inside = mutation == "pulse-inside-attention"
    attention_mounted = mutation == "empty-attention-rendered" and kind == "empty"
    pulse_mounted = bool(working_count or completion_count)
    if pulse_mounted:
        events.append("mount-triage-pulse-outside-attention")
    if attention_mounted:
        events.append("mutation-empty-attention-rendered")
    elif kind == "empty-all":
        events.append("empty-attention-returns-null")

    yield "derive pulse lanes separately from the actionable attention queue", replace(
        state,
        terminal=True,
        working_count=working_count,
        completion_count=completion_count,
        working_href=working_href,
        completion_href=completion_href,
        pulse_mounted=pulse_mounted,
        pulse_inside_attention=pulse_inside,
        attention_mounted=attention_mounted,
        events=tuple(events),
    )


def assistant_href(room_id: str, seat_id: str) -> str:
    return f"/rooms/{quote(room_id, safe='')}?focus=assistant&seat={quote(seat_id, safe='')}"


def home_working_lane_excludes_viewer_rooms_and_nonworking_states(state: HomeTriageState) -> bool:
    if not state.terminal or state.case not in {"viewer-working", "owner-blocked-not-working"}:
        return True
    return state.working_count == 0


def home_working_lane_contains_only_working_rows_with_encoded_focus_links(state: HomeTriageState) -> bool:
    if not state.terminal or state.working_count == 0:
        return True
    return state.working_href == assistant_href("room 1", "seat 1")


def home_completion_lane_excludes_failed_and_viewer_rows(state: HomeTriageState) -> bool:
    if not state.terminal or state.case not in {"completion-failed", "viewer-completion"}:
        return True
    return state.completion_count == 0


def home_completion_rows_link_to_activity_panel_metadata(state: HomeTriageState) -> bool:
    if not state.terminal or state.completion_count == 0:
        return True
    return state.completion_href == "/rooms/room%201?panel=activity"


def triage_pulse_is_separate_from_actionable_attention_queue(state: HomeTriageState) -> bool:
    if not state.terminal or not state.pulse_mounted:
        return True
    return not state.pulse_inside_attention and "mount-triage-pulse-outside-attention" in state.events


def empty_attention_queue_stays_unmounted_even_when_pulse_is_empty(state: HomeTriageState) -> bool:
    if not state.terminal or state.case != "empty-all":
        return True
    return not state.attention_mounted and state.attention_item_count == 0 and state.snoozed_item_count == 0


def empty_triage_pulse_returns_null(state: HomeTriageState) -> bool:
    if not state.terminal or state.case != "empty-all":
        return True
    return not state.pulse_mounted and state.working_count == 0 and state.completion_count == 0


def fmt_home_triage(state: HomeTriageState) -> str:
    return f"home[{state.case}, working={state.working_count}, done={state.completion_count}, attention={state.attention_mounted}]"


# ── Machine 2: attention deep-link href shape and encoding ────────────────

HREF_CASES = {
    "approval-spaces": ("approval", "room 1", "seat 1", "redemption 1"),
    "blocked-spaces": ("blocked", "room 1", "seat 1", ""),
    "review-plain": ("review", "room-1", "", ""),
    "approval-slash": ("approval", "room/1", "", "redemption/1"),
}

HrefMutation = Literal[
    "none",
    "approval-focus-missing",
    "seat-unencoded",
    "review-wrong-target",
    "room-unencoded",
]


@dataclass(frozen=True)
class AttentionHrefState:
    case: str
    terminal: bool = False
    href: str = ""
    events: tuple[str, ...] = ()


HREF_INITIAL = tuple(AttentionHrefState(case) for case in HREF_CASES)


def expected_href(kind: str, room: str, seat: str, redemption: str) -> str:
    room_part = quote(room, safe="")
    if kind == "approval":
        return f"/rooms/{room_part}?panel=members&focus=approval&redemption={quote(redemption, safe='')}"
    if kind == "blocked":
        return f"/rooms/{room_part}?focus=assistant&seat={quote(seat, safe='')}"
    return f"/rooms/{room_part}?focus=review"


def attention_href_steps(state: AttentionHrefState, mutation: HrefMutation) -> Iterable[tuple[str, AttentionHrefState]]:
    if state.terminal:
        return
    kind, room, seat, redemption = HREF_CASES[state.case]
    href = expected_href(kind, room, seat, redemption)
    events = ["build-attention-href-with-urlsearchparams"]
    if mutation == "approval-focus-missing" and kind == "approval":
        href = f"/rooms/{quote(room, safe='')}?panel=members"
        events.append("mutation-approval-focus-missing")
    elif mutation == "seat-unencoded" and kind == "blocked":
        href = f"/rooms/{quote(room, safe='')}?focus=assistant&seat={seat}"
        events.append("mutation-seat-unencoded")
    elif mutation == "review-wrong-target" and kind == "review":
        href = f"/rooms/{quote(room, safe='')}"
        events.append("mutation-review-wrong-target")
    elif mutation == "room-unencoded":
        href = href.replace(quote(room, safe=''), room, 1)
        events.append("mutation-room-unencoded")
    yield "construct the encoded attention deep link", replace(state, terminal=True, href=href, events=tuple(events))


def approval_deep_links_include_members_panel_focus_and_encoded_redemption(state: AttentionHrefState) -> bool:
    if not state.terminal or HREF_CASES[state.case][0] != "approval":
        return True
    _, room, _, redemption = HREF_CASES[state.case]
    return state.href == expected_href("approval", room, "", redemption)


def blocked_deep_links_include_encoded_assistant_focus_and_seat(state: AttentionHrefState) -> bool:
    if not state.terminal or HREF_CASES[state.case][0] != "blocked":
        return True
    _, room, seat, _ = HREF_CASES[state.case]
    return state.href == expected_href("blocked", room, seat, "")


def review_deep_links_target_review_focus_directly(state: AttentionHrefState) -> bool:
    if not state.terminal or HREF_CASES[state.case][0] != "review":
        return True
    room = HREF_CASES[state.case][1]
    return state.href == expected_href("review", room, "", "")


def attention_deep_links_encode_room_path_and_query_components(state: AttentionHrefState) -> bool:
    if not state.terminal:
        return True
    kind, room, seat, redemption = HREF_CASES[state.case]
    return state.href == expected_href(kind, room, seat, redemption)


def fmt_attention_href(state: AttentionHrefState) -> str:
    return f"href[{state.case}, href={state.href or '-'}]"


# ── Machine 3: room focus deep-link routing ───────────────────────────────

# case -> (intent, target exists, work state, room loaded)
ROOM_LINK_CASES = {
    "review-loaded": ("review", True, "", True),
    "assistant-working-existing": ("assistant", True, "working", True),
    "assistant-review-existing": ("assistant", True, "needs_review", True),
    "assistant-missing": ("assistant", False, "", True),
    "approval-existing": ("approval", True, "", True),
    "approval-missing": ("approval", False, "", True),
    "unknown-intent": ("unknown", False, "", True),
    "room-not-loaded": ("assistant", True, "working", False),
    "repeat-review": ("review", True, "", True),
}

RoomLinkMutation = Literal[
    "none",
    "handle-before-room-load",
    "missing-target-navigates",
    "review-opens-wrong-surface",
    "unknown-intent-handled",
    "repeat-handled-twice",
]


@dataclass(frozen=True)
class RoomLinkState:
    case: str
    terminal: bool = False
    room_loaded: bool = True
    handled: bool = False
    handle_count: int = 0
    checklist_opened: bool = False
    peek_opened: bool = False
    members_focused: bool = False
    decision_focused: bool = False
    exact_seat_scrolled: bool = False
    no_action: bool = False
    events: tuple[str, ...] = ()


ROOM_INITIAL = tuple(RoomLinkState(case) for case in ROOM_LINK_CASES)


def room_link_steps(state: RoomLinkState, mutation: RoomLinkMutation) -> Iterable[tuple[str, RoomLinkState]]:
    if state.terminal:
        return
    intent, exists, work_state, loaded = ROOM_LINK_CASES[state.case]
    events: list[str] = []
    if not loaded and mutation != "handle-before-room-load":
        yield "wait for room data before interpreting focus query parameters", replace(
            state,
            terminal=True,
            room_loaded=False,
            no_action=True,
            events=("room-not-loaded-no-deep-link-action",),
        )
        return
    if not loaded:
        events.append("mutation-handle-before-room-load")

    if intent == "review":
        count = 2 if state.case == "repeat-review" and mutation == "repeat-handled-twice" else 1
        if mutation == "review-opens-wrong-surface":
            yield "mutation: route review focus to peek instead of the checklist", replace(
                state,
                terminal=True,
                room_loaded=loaded,
                handled=True,
                handle_count=count,
                peek_opened=True,
                events=tuple(events + ["mutation-review-opens-peek"] * count),
            )
            return
        yield "route review focus to the room checklist once", replace(
            state,
            terminal=True,
            room_loaded=loaded,
            handled=True,
            handle_count=count,
            checklist_opened=True,
            events=tuple(events + ["open-room-checklist", "mark-deep-link-key-handled"] + (["duplicate-handled"] if count == 2 else [])),
        )
        return

    if intent == "assistant":
        if not exists:
            if mutation == "missing-target-navigates":
                yield "mutation: navigate assistant focus even when the seat target is absent", replace(
                    state,
                    terminal=True,
                    room_loaded=loaded,
                    handled=True,
                    handle_count=1,
                    peek_opened=True,
                    events=tuple(events + ["mutation-missing-seat-opens-peek"]),
                )
                return
            yield "leave an assistant deep link unhandled when the exact seat row does not exist", replace(
                state,
                terminal=True,
                room_loaded=loaded,
                no_action=True,
                events=tuple(events + ["seat-row-missing-no-action"]),
            )
            return
        if work_state == "needs_review":
            yield "route an assistant row needing review to the checklist", replace(
                state,
                terminal=True,
                room_loaded=loaded,
                handled=True,
                handle_count=1,
                checklist_opened=True,
                exact_seat_scrolled=True,
                events=tuple(events + ["assistant-needs-review-open-checklist", "scroll-focus-exact-seat", "mark-deep-link-key-handled"]),
            )
            return
        yield "route a working assistant deep link to peek and exact-seat focus", replace(
            state,
            terminal=True,
            room_loaded=loaded,
            handled=True,
            handle_count=1,
            peek_opened=True,
            exact_seat_scrolled=True,
            events=tuple(events + ["assistant-working-open-peek", "scroll-focus-exact-seat", "mark-deep-link-key-handled"]),
        )
        return

    if intent == "approval":
        if not exists:
            if mutation == "missing-target-navigates":
                yield "mutation: navigate approval focus even when the redemption target is absent", replace(
                    state,
                    terminal=True,
                    room_loaded=loaded,
                    handled=True,
                    handle_count=1,
                    members_focused=True,
                    events=tuple(events + ["mutation-missing-redemption-opens-members"]),
                )
                return
            yield "leave an approval deep link unhandled when the redemption no longer exists", replace(
                state,
                terminal=True,
                room_loaded=loaded,
                no_action=True,
                events=tuple(events + ["redemption-missing-no-action"]),
            )
            return
        yield "route an existing approval deep link to its decision card", replace(
            state,
            terminal=True,
            room_loaded=loaded,
            handled=True,
            handle_count=1,
            decision_focused=True,
            events=tuple(events + ["find-decision-card", "scroll-focus-decision-action", "mark-deep-link-key-handled"]),
        )
        return

    if mutation == "unknown-intent-handled":
        yield "mutation: handle an unknown focus intent as if it were trusted", replace(
            state,
            terminal=True,
            room_loaded=loaded,
            handled=True,
            handle_count=1,
            peek_opened=True,
            events=tuple(events + ["mutation-unknown-intent-handled"]),
        )
        return
    yield "ignore unknown focus intents without navigation", replace(
        state,
        terminal=True,
        room_loaded=loaded,
        no_action=True,
        events=tuple(events + ["unknown-focus-intent-ignored"]),
    )


def room_focus_deep_links_wait_for_room_loaded(state: RoomLinkState) -> bool:
    if not state.terminal or state.case != "room-not-loaded":
        return True
    return state.no_action and not state.handled and not state.checklist_opened and not state.peek_opened and not state.decision_focused


def review_focus_opens_room_checklist_once(state: RoomLinkState) -> bool:
    if not state.terminal or ROOM_LINK_CASES[state.case][0] != "review":
        return True
    return state.checklist_opened and not state.peek_opened and state.handle_count == 1


def assistant_focus_routes_by_real_row_state_and_targets_exact_seat(state: RoomLinkState) -> bool:
    if not state.terminal or state.case not in {"assistant-working-existing", "assistant-review-existing"}:
        return True
    if state.case == "assistant-working-existing":
        return state.peek_opened and not state.checklist_opened and state.exact_seat_scrolled
    return state.checklist_opened and not state.peek_opened and state.exact_seat_scrolled


def missing_or_unknown_focus_targets_never_navigate(state: RoomLinkState) -> bool:
    if not state.terminal or state.case not in {"assistant-missing", "approval-missing", "unknown-intent"}:
        return True
    return state.no_action and not state.handled and not state.peek_opened and not state.checklist_opened and not state.members_focused and not state.decision_focused


def existing_approval_focus_reaches_the_decision_surface(state: RoomLinkState) -> bool:
    if not state.terminal or state.case != "approval-existing":
        return True
    return state.decision_focused and state.handled


def repeated_focus_query_key_is_handled_at_most_once(state: RoomLinkState) -> bool:
    if not state.terminal or state.case != "repeat-review":
        return True
    return state.handle_count == 1 and "duplicate-handled" not in state.events


def fmt_room_link(state: RoomLinkState) -> str:
    return f"roomlink[{state.case}, handled={state.handled}/{state.handle_count}, checklist={state.checklist_opened}, peek={state.peek_opened}]"


# ── Check wiring ───────────────────────────────────────────────────────────

def _check(model: str, invariant: str, initial, successors, predicate, mutation: str = "none"):
    return bfs_check(
        model=model if mutation == "none" else f"{model}/{mutation}",
        invariant=invariant,
        initial=initial,
        successors=lambda state: successors(state, mutation),
        holds=predicate,
    )


HOME_SPECS = (
    ("home working lane excludes viewer rooms and nonworking states", home_working_lane_excludes_viewer_rooms_and_nonworking_states),
    ("home working lane contains only working rows with encoded focus links", home_working_lane_contains_only_working_rows_with_encoded_focus_links),
    ("home completion lane excludes failed and viewer rows", home_completion_lane_excludes_failed_and_viewer_rows),
    ("home completion rows link to activity panel metadata", home_completion_rows_link_to_activity_panel_metadata),
    ("triage pulse is separate from actionable attention queue", triage_pulse_is_separate_from_actionable_attention_queue),
    ("empty attention queue stays unmounted even when pulse is empty", empty_attention_queue_stays_unmounted_even_when_pulse_is_empty),
    ("empty triage pulse returns null", empty_triage_pulse_returns_null),
)

HREF_SPECS = (
    ("approval deep links include members panel focus and encoded redemption", approval_deep_links_include_members_panel_focus_and_encoded_redemption),
    ("blocked deep links include encoded assistant focus and seat", blocked_deep_links_include_encoded_assistant_focus_and_seat),
    ("review deep links target review focus directly", review_deep_links_target_review_focus_directly),
    ("attention deep links encode room path and query components", attention_deep_links_encode_room_path_and_query_components),
)

ROOM_SPECS = (
    ("room focus deep links wait for room loaded", room_focus_deep_links_wait_for_room_loaded),
    ("review focus opens room checklist once", review_focus_opens_room_checklist_once),
    ("assistant focus routes by real row state and targets exact seat", assistant_focus_routes_by_real_row_state_and_targets_exact_seat),
    ("missing or unknown focus targets never navigate", missing_or_unknown_focus_targets_never_navigate),
    ("existing approval focus reaches the decision surface", existing_approval_focus_reaches_the_decision_surface),
    ("repeated focus query key is handled at most once", repeated_focus_query_key_is_handled_at_most_once),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [
            (_check(HOME_MODEL, name, HOME_INITIAL, home_triage_steps, predicate), fmt_home_triage, "proved")
            for name, predicate in HOME_SPECS
        ]
        checks.extend(
            (_check(HREF_MODEL, name, HREF_INITIAL, attention_href_steps, predicate), fmt_attention_href, "proved")
            for name, predicate in HREF_SPECS
        )
        checks.extend(
            (_check(ROOM_LINK_MODEL, name, ROOM_INITIAL, room_link_steps, predicate), fmt_room_link, "proved")
            for name, predicate in ROOM_SPECS
        )
        return checks

    checks = []
    home_variants = (
        ("viewer-rows-included", "mutation including viewer rows breaks home lane isolation", home_working_lane_excludes_viewer_rooms_and_nonworking_states),
        ("blocked-in-working-lane", "mutation putting blocked rows in the working lane corrupts lane semantics", home_working_lane_excludes_viewer_rooms_and_nonworking_states),
        ("href-unencoded", "mutation leaving href components unencoded corrupts deep links", home_working_lane_contains_only_working_rows_with_encoded_focus_links),
        ("failed-completion-included", "mutation including failed completions corrupts completion lane semantics", home_completion_lane_excludes_failed_and_viewer_rows),
        ("pulse-inside-attention", "mutation nesting pulse inside attention resurrects empty queue coupling", triage_pulse_is_separate_from_actionable_attention_queue),
        ("empty-attention-rendered", "mutation rendering empty attention breaks quiet home isolation", empty_attention_queue_stays_unmounted_even_when_pulse_is_empty),
    )
    checks.extend(
        (_check(HOME_MODEL, invariant, HOME_INITIAL, home_triage_steps, predicate, mutation), fmt_home_triage, "counterexample")
        for mutation, invariant, predicate in home_variants
    )
    href_variants = (
        ("approval-focus-missing", "mutation dropping approval focus loses the decision target", approval_deep_links_include_members_panel_focus_and_encoded_redemption),
        ("seat-unencoded", "mutation leaving seat unencoded corrupts assistant deep links", blocked_deep_links_include_encoded_assistant_focus_and_seat),
        ("review-wrong-target", "mutation routing review to the room root loses the review surface", review_deep_links_target_review_focus_directly),
        ("room-unencoded", "mutation leaving room id unencoded corrupts route boundaries", attention_deep_links_encode_room_path_and_query_components),
    )
    checks.extend(
        (_check(HREF_MODEL, invariant, HREF_INITIAL, attention_href_steps, predicate, mutation), fmt_attention_href, "counterexample")
        for mutation, invariant, predicate in href_variants
    )
    room_variants = (
        ("handle-before-room-load", "mutation handling focus before room load acts on absent data", room_focus_deep_links_wait_for_room_loaded),
        ("missing-target-navigates", "mutation navigating missing targets creates misleading deep-link behavior", missing_or_unknown_focus_targets_never_navigate),
        ("review-opens-wrong-surface", "mutation opening peek for review loses the checklist target", review_focus_opens_room_checklist_once),
        ("unknown-intent-handled", "mutation trusting unknown focus intents widens the route surface", missing_or_unknown_focus_targets_never_navigate),
        ("repeat-handled-twice", "mutation handling the same key twice duplicates navigation side effects", repeated_focus_query_key_is_handled_at_most_once),
    )
    checks.extend(
        (_check(ROOM_LINK_MODEL, invariant, ROOM_INITIAL, room_link_steps, predicate, mutation), fmt_room_link, "counterexample")
        for mutation, invariant, predicate in room_variants
    )
    return checks
