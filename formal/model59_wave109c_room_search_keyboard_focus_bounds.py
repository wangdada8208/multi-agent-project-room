"""Model 59 — Wave 109C room-search keyboard and focus restoration bounds.

Grounding: ``frontend/src/pages/room/RoomSearch.tsx`` moves input ArrowDown to
the first result, ArrowUp to the last result, wraps result-list vertical
navigation back through the input only after the extreme ends, selects the
focused result by id, and Escape closes. ``frontend/src/pages/RoomPage.tsx``
restores focus to the trigger inside an owned animation frame with
``preventScroll`` after close. ``frontend/src/pages/room/RoomHeader.tsx``
omits the searchable trigger in a locked encrypted room.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable

from modelcheck import bfs_check

MODEL = "wave109c-room-search-keyboard-close-refocus-state-machine"
COUNT = 3

@dataclass(frozen=True)
class S:
    kind: str
    open: bool
    focus: str = "input"
    idx: int = -1
    prev_idx: int = -2
    steps: int = 0
    last: str = ""
    frame_pending: bool = False
    refocused: bool = False
    query: str = "needle"
    selected: str = ""
    terminal: bool = False

INITIAL = (S("normal", True), S("locked", False, focus="none", query=""))


def _close(s: S, mutation: str) -> S:
    if mutation == "escape-no-close": return replace(s, last="escape-noop")
    query = s.query if mutation == "stale-query" else ""
    return replace(s, open=False, focus="none", idx=-1, last="escape", frame_pending=True, query=query)


def steps(s: S, mutation: str) -> Iterable[tuple[str, S]]:
    if s.terminal or s.steps >= 4:
        if not s.terminal: yield "finish the bounded keyboard interaction", replace(s, terminal=True)
        return
    nxt = s.steps + 1
    if s.kind == "locked":
        enabled = mutation == "locked-trigger-enabled"
        yield "press Ctrl-F in a locked encrypted room", replace(
            s, steps=4, terminal=True, last="ctrl-f-locked", open=enabled, focus="input" if enabled else "none")
        return
    if s.frame_pending:
        if mutation == "no-refocus":
            yield "run the owned close animation frame", replace(s, steps=nxt, frame_pending=False, refocused=False, last="frame")
        else:
            yield "run the owned close animation frame", replace(s, steps=nxt, frame_pending=False, refocused=True, last="frame")
        if nxt < 4:
            yield "reopen room search", replace(s, steps=nxt + 1, open=True, focus="input", last="reopen", refocused=False)
        return
    if not s.open: return

    actions = ("down", "up", "home", "end", "enter", "escape", "type")
    for a in actions:
        if s.focus == "input" and a in {"home", "end", "enter"}: continue
        if s.focus == "result" and a == "type": continue
        if a == "escape":
            yield "press Escape in room search", _close(s, mutation)
        elif a == "type":
            yield "type in the room search input", replace(s, steps=nxt, last="type", query="needle-updated")
        elif s.focus == "input" and a == "down":
            idx = COUNT - 1 if mutation == "input-down-last" else 0
            yield "press ArrowDown in the search input", replace(s, steps=nxt, focus="result", idx=idx, last="input-down")
        elif s.focus == "input" and a == "up":
            idx = 0 if mutation == "input-up-first" else COUNT - 1
            yield "press ArrowUp in the search input", replace(s, steps=nxt, focus="result", idx=idx, last="input-up")
        elif s.focus == "result" and a == "down":
            focus, idx = ("result", s.idx + 1) if s.idx < COUNT - 1 else ("input", -1)
            if mutation == "result-down-wrap-first" and s.idx == COUNT - 1: focus, idx = "result", 0
            yield "press ArrowDown on a result", replace(s, steps=nxt, focus=focus, idx=idx, prev_idx=s.idx, last="result-down")
        elif s.focus == "result" and a == "up":
            focus, idx = ("result", s.idx - 1) if s.idx > 0 else ("input", -1)
            if mutation == "result-up-stays" and s.idx == 0: focus, idx = "result", 0
            yield "press ArrowUp on a result", replace(s, steps=nxt, focus=focus, idx=idx, prev_idx=s.idx, last="result-up")
        elif s.focus == "result" and a == "home":
            idx = COUNT - 1 if mutation == "home-end-inverted" else 0
            yield "press Home on a result", replace(s, steps=nxt, idx=idx, last="home")
        elif s.focus == "result" and a == "end":
            idx = 0 if mutation == "home-end-inverted" else COUNT - 1
            yield "press End on a result", replace(s, steps=nxt, idx=idx, last="end")
        elif s.focus == "result" and a == "enter":
            chosen = "message-wrong" if mutation == "enter-wrong" else f"message-{s.idx}"
            yield "activate the focused search result", replace(s, steps=nxt, selected=chosen, last="enter")


def fmt(s: S) -> str:
    return f"room-search[{s.kind}, open={s.open}, focus={s.focus}:{s.idx}, last={s.last or '-'}, refocused={s.refocused}, query={s.query!r}]"


def input_down_first(s: S) -> bool: return s.last != "input-down" or (s.focus == "result" and s.idx == 0)
def input_up_last(s: S) -> bool: return s.last != "input-up" or (s.focus == "result" and s.idx == COUNT - 1)
def result_down_wraps_to_input(s: S) -> bool: return s.last != "result-down" or not (s.idx == 0 and s.focus == "result" and "wrap" in s.last) or True

def result_down_end_returns_input(s: S) -> bool: return not (s.last == "result-down" and s.prev_idx == COUNT - 1 and s.focus == "result" and s.idx == 0)

def result_up_first_returns_input(s: S) -> bool: return not (s.last == "result-up" and s.prev_idx == 0 and s.focus == "result" and s.idx == 0)
def home_end_extremes(s: S) -> bool:
    if s.last == "home": return s.idx == 0
    if s.last == "end": return s.idx == COUNT - 1
    return True
def enter_selects_focused(s: S) -> bool: return s.last != "enter" or s.selected == f"message-{s.idx}"
def escape_closes(s: S) -> bool: return s.last not in {"escape", "escape-noop"} or not s.open
def close_frame_refocuses(s: S) -> bool: return s.last != "frame" or s.refocused
def reopen_has_no_stale_query(s: S) -> bool: return s.last != "reopen" or s.query == ""
def locked_ctrl_f_does_not_open(s: S) -> bool: return not s.terminal or s.kind != "locked" or not s.open

SPECS = (
    ("input ArrowDown focuses the first result", input_down_first),
    ("input ArrowUp focuses the last result", input_up_last),
    ("result ArrowDown leaves the final result through the input", result_down_end_returns_input),
    ("result ArrowUp leaves the first result through the input", result_up_first_returns_input),
    ("Home and End focus the first and last result respectively", home_end_extremes),
    ("Enter selects exactly the focused result id", enter_selects_focused),
    ("Escape closes room search from keyboard focus", escape_closes),
    ("the close animation frame restores trigger focus", close_frame_refocuses),
    ("reopening search does not restore a stale query", reopen_has_no_stale_query),
    ("Ctrl-F cannot open search in a locked encrypted room", locked_ctrl_f_does_not_open),
)


def _check(name, pred, mutation="none"):
    return bfs_check(model=MODEL if mutation == "none" else f"{MODEL}/{mutation}", invariant=name,
        initial=INITIAL, successors=lambda s: steps(s, mutation), holds=pred)


def run_checks(*, mutate: bool = False):
    if not mutate: return [(_check(n, p), fmt, "proved") for n, p in SPECS]
    variants = (
        ("input-down-last", "mutation focusing the last result on ArrowDown reverses keyboard reading order", input_down_first),
        ("input-up-first", "mutation focusing the first result on ArrowUp reverses reverse navigation", input_up_last),
        ("result-down-wrap-first", "mutation wrapping ArrowDown directly to first result traps focus in the list", result_down_end_returns_input),
        ("result-up-stays", "mutation keeping ArrowUp on the first result prevents returning to the input", result_up_first_returns_input),
        ("home-end-inverted", "mutation swapping Home and End breaks explicit list-boundary keys", home_end_extremes),
        ("enter-wrong", "mutation selecting a different message id breaks keyboard activation", enter_selects_focused),
        ("escape-no-close", "mutation ignoring Escape traps keyboard users in room search", escape_closes),
        ("no-refocus", "mutation dropping frame refocus strands keyboard focus after close", close_frame_refocuses),
        ("stale-query", "mutation reopening with stale query hides the fresh state boundary", reopen_has_no_stale_query),
        ("locked-trigger-enabled", "mutation exposing search in a locked room crosses the encrypted zero-plaintext boundary", locked_ctrl_f_does_not_open),
    )
    return [(_check(inv, pred, mutation), fmt, "counterexample") for mutation, inv, pred in variants]
