"""Model 5 — home attention queue projection, ordering, and observer isolation.

Grounding (current real code):
- ``/api/v1/home-summary`` only selects rooms through the requester's own
  permission row: backend/app/api/home_summary.py:113-122.
- Work-state rows are collected only for rooms whose role is owner or member:
  backend/app/api/home_summary.py:162-186.  Pending approvals are queried only
  for owner rooms: backend/app/api/home_summary.py:188-208.  Non-members have
  no room row at all; viewers have room metadata but neither sensitive list.
- The frontend applies a second role boundary: approvals only for owners and
  work states not at all for viewers: frontend/src/lib/domain/attentionQueue.ts:144-162.
- Queue entries are approval, blocked, and needs-review only.  Working remains
  a quiet room-status pill and idle has no pill: attentionQueue.ts:102-123.
  ``HomeAttention`` returns null when both the active and snoozed queues are
  empty: frontend/src/components/home/HomeAttention.tsx:90.

Finite scope: one room, one requester, at most one item in each attention
category.  That is the smallest shape that exercises every priority pair and
every role boundary.  The projection/derivation/rendering pipeline is modeled
as atomic checkpoints; the input bits are chosen before projection, so BFS
covers the full cartesian product of roles and presence bits.
"""
from __future__ import annotations

from typing import Iterable

from modelcheck import bfs_check

ROLES = ("owner", "member", "viewer", "nonmember")
FACT_NAMES = ("pending", "blocked", "review", "working", "idle")
REAL_RANKS = {
    "needs_decision": 0,
    "blocked": 1,
    "needs_review": 2,
    "working": 3,
    "idle": 4,
}
MUTATION_RANKS = {
    "working": 0,
    "idle": 1,
    "needs_review": 2,
    "blocked": 3,
    "needs_decision": 4,
}

Facts = tuple[bool, bool, bool, bool, bool]
AttentionState = tuple[
    str,             # role: unset | owner | member | viewer | nonmember
    str,             # phase: choose-role | choose-facts | project | derive | render | rendered
    int,             # next fact index while choosing inputs
    Facts,           # pending, blocked, review, working, idle presence in the real room
    bool,            # backend response includes this room for the requester
    bool,            # backend response includes at least one work-state row
    bool,            # backend response includes at least one pending-approval row
    tuple[str, ...], # homepage queue item kinds in display order
    str,             # room status pill: needs_decision/blocked/needs_review/working/idle
    bool,            # attention container is rendered
]

INITIAL: AttentionState = (
    "unset",
    "choose-role",
    0,
    (False, False, False, False, False),
    False,
    False,
    False,
    (),
    "idle",
    False,
)


def fact_map(facts: Facts) -> dict[str, bool]:
    return dict(zip(FACT_NAMES, facts))


def frontend_inputs(role: str, room_visible: bool, work_rows: bool, approval_rows: bool) -> tuple[bool, bool]:
    """Return whether approval/work rows survive the frontend role boundary."""
    approvals = room_visible and approval_rows and role == "owner"
    work = room_visible and work_rows and role in ("owner", "member")
    return approvals, work


def expected_pill(approvals: bool, facts: Facts, work_visible: bool) -> str:
    data = fact_map(facts)
    if approvals:
        return "needs_decision"
    if work_visible and data["blocked"]:
        return "blocked"
    if work_visible and data["review"]:
        return "needs_review"
    if work_visible and data["working"]:
        return "working"
    return "idle"


def real_queue(approvals: bool, facts: Facts, work_visible: bool) -> tuple[str, ...]:
    data = fact_map(facts)
    items: list[str] = []
    if approvals:
        items.append("needs_decision")
    if work_visible and data["blocked"]:
        items.append("blocked")
    if work_visible and data["review"]:
        items.append("needs_review")
    return tuple(sorted(items, key=lambda item: REAL_RANKS[item]))


def mutation_queue(approvals: bool, facts: Facts, work_visible: bool) -> tuple[str, ...]:
    data = fact_map(facts)
    items: list[str] = []
    if approvals:
        items.append("needs_decision")
    if work_visible and data["blocked"]:
        items.append("blocked")
    if work_visible and data["review"]:
        items.append("needs_review")
    # Mutation target: the two quiet states are incorrectly promoted into the
    # homepage triage queue.
    if work_visible and data["working"]:
        items.append("working")
    if work_visible and data["idle"]:
        items.append("idle")
    return tuple(sorted(items, key=lambda item: MUTATION_RANKS[item]))


def mutation_pill(approvals: bool, facts: Facts, work_visible: bool) -> str:
    data = fact_map(facts)
    # Mutation target: reverse the urgent end of the room-pill precedence.
    if work_visible and data["working"]:
        return "working"
    if work_visible and data["review"]:
        return "needs_review"
    if work_visible and data["blocked"]:
        return "blocked"
    if approvals:
        return "needs_decision"
    return "idle"


def successors(state: AttentionState, *, mutate: bool = False) -> Iterable[tuple[str, AttentionState]]:
    (
        role,
        phase,
        fact_index,
        facts,
        room_visible,
        work_rows,
        approval_rows,
        queue,
        pill,
        strip_visible,
    ) = state

    if phase == "choose-role":
        for candidate in ROLES:
            yield f"requester role is {candidate}", (
                candidate, "choose-facts", 0, facts,
                room_visible, work_rows, approval_rows, queue, pill, strip_visible,
            )
        return

    if phase == "choose-facts":
        name = FACT_NAMES[fact_index]
        for present in (False, True):
            next_facts = list(facts)
            next_facts[fact_index] = present
            next_index = fact_index + 1
            next_phase = "project" if next_index == len(FACT_NAMES) else "choose-facts"
            yield f"room fact {name}={'present' if present else 'absent'}", (
                role, next_phase, next_index, tuple(next_facts),
                room_visible, work_rows, approval_rows, queue, pill, strip_visible,
            )
        return

    if phase == "project":
        data = fact_map(facts)
        any_work_row = data["blocked"] or data["review"] or data["working"] or data["idle"]
        if mutate:
            # Mutation target: the backend role projection is flattened, so a
            # viewer and even a non-member can receive rows that only members
            # or owners should see.
            next_room_visible = True
            next_work_rows = any_work_row
            next_approval_rows = data["pending"]
            action = "mutation: backend flattens role filtering in home-summary"
        else:
            next_room_visible = role != "nonmember"
            next_work_rows = next_room_visible and role in ("owner", "member") and any_work_row
            next_approval_rows = next_room_visible and role == "owner" and data["pending"]
            action = "backend projects home-summary through owner/member/viewer roles"
        yield action, (
            role, "derive", fact_index, facts,
            next_room_visible, next_work_rows, next_approval_rows,
            queue, pill, strip_visible,
        )
        return

    if phase == "derive":
        approvals_visible, work_visible = frontend_inputs(role, room_visible, work_rows, approval_rows)
        if mutate:
            next_queue = mutation_queue(approvals_visible, facts, work_visible)
            next_pill = mutation_pill(approvals_visible, facts, work_visible)
            action = "mutation: frontend promotes quiet states and reverses priority"
        else:
            next_queue = real_queue(approvals_visible, facts, work_visible)
            next_pill = expected_pill(approvals_visible, facts, work_visible)
            action = "frontend derives queue and room pill with quiet-state boundary"
        yield action, (
            role, "render", fact_index, facts,
            room_visible, work_rows, approval_rows,
            next_queue, next_pill, strip_visible,
        )
        return

    if phase == "render":
        yield "homepage renders HomeAttention only when the queue is non-empty", (
            role, "rendered", fact_index, facts,
            room_visible, work_rows, approval_rows,
            queue, pill, bool(queue),
        )


def rendered(state: AttentionState) -> bool:
    return state[1] == "rendered"


def sensitive_rows_never_reach_observers(state: AttentionState) -> bool:
    if not rendered(state):
        return True
    role, _phase, _index, _facts, room_visible, work_rows, approval_rows, _queue, _pill, _strip = state
    if role == "nonmember":
        return not room_visible and not work_rows and not approval_rows
    if role == "viewer":
        return not work_rows and not approval_rows
    if role == "member":
        return not approval_rows
    return True


def quiet_states_stay_out_of_hidden_empty_queue(state: AttentionState) -> bool:
    if not rendered(state):
        return True
    queue = state[7]
    strip_visible = state[9]
    quiet_excluded = "working" not in queue and "idle" not in queue
    return quiet_excluded and strip_visible == bool(queue)


def priority_order_is_total_and_applied(state: AttentionState) -> bool:
    if not rendered(state):
        return True
    role, _phase, _index, facts, room_visible, work_rows, approval_rows, queue, pill, _strip = state
    expected_order = ["needs_decision", "blocked", "needs_review", "working", "idle"]
    if [REAL_RANKS[kind] for kind in expected_order] != [0, 1, 2, 3, 4]:
        return False
    if [REAL_RANKS[kind] for kind in queue] != sorted(REAL_RANKS[kind] for kind in queue):
        return False
    approvals_visible, work_visible = frontend_inputs(role, room_visible, work_rows, approval_rows)
    return pill == expected_pill(approvals_visible, facts, work_visible)


def fmt(state: AttentionState) -> str:
    role, phase, _index, facts, room_visible, work_rows, approval_rows, queue, pill, strip_visible = state
    data = fact_map(facts)
    fact_text = ",".join(name for name in FACT_NAMES if data[name]) or "none"
    return (
        f"role={role}, phase={phase}, facts={fact_text}, roomVisible={room_visible}, "
        f"workRows={work_rows}, approvalRows={approval_rows}, queue={queue or 'empty'}, "
        f"pill={pill}, stripVisible={strip_visible}"
    )


def run_checks(*, mutate: bool = False):
    specs = [
        (
            "observers and non-members receive no work-state or pending-approval rows",
            sensitive_rows_never_reach_observers,
        ),
        (
            "idle and ordinary working never enter the homepage queue, and an empty queue is hidden",
            quiet_states_stay_out_of_hidden_empty_queue,
        ),
        (
            "needs_decision > blocked > needs_review > working > idle is the applied total priority order",
            priority_order_is_total_and_applied,
        ),
    ]
    out = []
    for name, predicate in specs:
        result = bfs_check(
            model="attention-queue-isolation",
            invariant=name,
            initial=(INITIAL,),
            successors=lambda s: successors(s, mutate=mutate),
            holds=predicate,
        )
        out.append((result, fmt, "counterexample" if mutate else "proved"))
    return out
