"""Model 21 — approval decisions, ActionGrant consumption, and invite boundaries.

Grounding (real code, Wave 69C worktree):

- ``decide_approval`` moves ``approvals.status`` with one conditional UPDATE
  whose predicate requires the row still be ``pending``.  A repeated same-value
  decision is idempotent, while a terminal opposite decision raises
  ``ApprovalDecisionConflict``: backend/app/approval/service.py.
- ``verify_and_consume_grant`` rejects a consumed grant, rejects ``now >
  expires_at``, and then consumes through one conditional UPDATE whose
  predicate requires ``consumed_at IS NULL``.  The model treats the successful
  return of that function as the single gate at which external execution may
  start: backend/app/approval/service.py.
- Invite capacity is consumed by one conditional UPDATE requiring
  ``use_count < max_uses``, no revocation, and ``expires_at > now``.  Approval
  of a pending invite redemption uses the same capacity claim and then flips
  the redemption with a conditional UPDATE requiring ``status='pending'`` and
  an unexpired redemption: backend/app/api/invites.py.
- The invite API contract treats ``now == expires_at`` as expired.  The
  composition boundary in ``backend/app/api/invites.py`` rejects the accept
  path at that boundary before entering the redemption implementation.

Finite scope: one approval with six bounded decision requests (first clicks,
retries, and two owners), one grant with two concurrent consume requests plus
one late replay, and one invite of capacity one with a requires-approval
request, two direct redemption attempts, and two owner approval attempts.  The
clock has three ticks: before expiry, exactly at expiry, and after expiry.
Every in-flight request may commit in any order, which is the finite network
reordering relevant to these single-row conditional updates.  Database row
locks and isolation internals are outside the model; the conditional UPDATE is
the atomic commit boundary stated by the source contract.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

Mutation = Literal[
    "none",
    "approval-unconditional-write",
    "grant-no-consume-mark",
    "grant-ignores-expiry",
    "invite-expiry-comparison-lt",
    "invite-no-capacity-check",
]

TERMINAL_APPROVALS = {"approved", "rejected"}
GRANT_EXPIRY_TICK = 1
INVITE_EXPIRY_TICK = 1
MAX_CLOCK_TICK = 2
INVITE_CAPACITY = 1


# ── Approval decision state machine ────────────────────────────────────────


DECISION_REQUESTS = (
    ("owner-a-approve-first", "approved"),
    ("owner-a-approve-retry", "approved"),
    ("owner-a-reject-first", "rejected"),
    ("owner-a-reject-retry", "rejected"),
    ("owner-b-approve", "approved"),
    ("owner-b-reject", "rejected"),
)
DECISION_BY_REQUEST = dict(DECISION_REQUESTS)


@dataclass(frozen=True)
class ApprovalDecisionState:
    status: str
    terminal_history: frozenset[str]
    started: frozenset[str]
    inflight: frozenset[str]
    winning_commits: int


APPROVAL_INITIAL = ApprovalDecisionState(
    status="pending",
    terminal_history=frozenset(),
    started=frozenset(),
    inflight=frozenset(),
    winning_commits=0,
)


def approval_steps(
    state: ApprovalDecisionState,
    mutation: Mutation,
) -> Iterable[tuple[str, ApprovalDecisionState]]:
    for request, decision in DECISION_REQUESTS:
        if request not in state.started:
            yield f"{request} is sent ({decision})", replace(
                state,
                started=state.started | {request},
                inflight=state.inflight | {request},
            )

    for request in sorted(state.inflight):
        decision = DECISION_BY_REQUEST[request]
        remaining = state.inflight - {request}
        if mutation == "approval-unconditional-write":
            history = state.terminal_history | {decision}
            yield f"mutation: {request} writes {decision} without checking the current terminal", replace(
                state,
                status=decision,
                terminal_history=history,
                inflight=remaining,
                winning_commits=state.winning_commits + 1,
            )
            continue

        if state.status == "pending":
            history = state.terminal_history | {decision}
            yield f"{request} wins the pending-row conditional update as {decision}", replace(
                state,
                status=decision,
                terminal_history=history,
                inflight=remaining,
                winning_commits=state.winning_commits + 1,
            )
        elif state.status == decision:
            yield f"{request} observes the same {decision} terminal and is an idempotent retry", replace(
                state,
                inflight=remaining,
            )
        else:
            yield f"{request} observes the opposite {state.status} terminal and is rejected", replace(
                state,
                inflight=remaining,
            )


def approval_has_no_contradictory_terminal(state: ApprovalDecisionState) -> bool:
    return not TERMINAL_APPROVALS <= state.terminal_history


def approval_terminal_is_written_at_most_once(state: ApprovalDecisionState) -> bool:
    return state.winning_commits <= 1


def fmt_approval(state: ApprovalDecisionState) -> str:
    history = ",".join(sorted(state.terminal_history)) or "none"
    inflight = ",".join(sorted(state.inflight)) or "none"
    return (
        f"approval={state.status}, terminalHistory={history}, inflight={inflight}, "
        f"winningCommits={state.winning_commits}"
    )


# ── ActionGrant consumption state machine ──────────────────────────────────


GRANT_REQUESTS = ("first-consume", "concurrent-consume", "late-replay")


@dataclass(frozen=True)
class ActionGrantState:
    clock: int
    consumed: bool
    successful_consumptions: int
    external_executions: int
    executed_after_expiry: bool
    started: frozenset[str]
    inflight: frozenset[str]


GRANT_INITIAL = ActionGrantState(
    clock=0,
    consumed=False,
    successful_consumptions=0,
    external_executions=0,
    executed_after_expiry=False,
    started=frozenset(),
    inflight=frozenset(),
)


def grant_steps(state: ActionGrantState, mutation: Mutation) -> Iterable[tuple[str, ActionGrantState]]:
    if state.clock < MAX_CLOCK_TICK:
        yield "grant clock advances one tick", replace(state, clock=state.clock + 1)

    for request in GRANT_REQUESTS:
        if request in state.started:
            continue
        if request == "late-replay" and state.successful_consumptions == 0:
            continue
        yield f"{request} is sent to the ActionGrant execution gate", replace(
            state,
            started=state.started | {request},
            inflight=state.inflight | {request},
        )

    for request in sorted(state.inflight):
        remaining = state.inflight - {request}
        expired = state.clock > GRANT_EXPIRY_TICK
        time_valid = not expired or mutation == "grant-ignores-expiry"
        consumption_open = not state.consumed or mutation == "grant-no-consume-mark"
        if time_valid and consumption_open:
            consumed = state.consumed if mutation == "grant-no-consume-mark" else True
            yield f"{request} passes verification, consumes the grant, and starts external execution", replace(
                state,
                consumed=consumed,
                successful_consumptions=state.successful_consumptions + 1,
                external_executions=state.external_executions + 1,
                executed_after_expiry=state.executed_after_expiry or expired,
                inflight=remaining,
            )
        else:
            reason = "expired" if expired and mutation != "grant-ignores-expiry" else "already-consumed"
            yield f"{request} is rejected as {reason}", replace(state, inflight=remaining)


def grant_triggers_at_most_one_external_execution(state: ActionGrantState) -> bool:
    return state.external_executions <= 1


def consumed_grant_record_never_reopens(state: ActionGrantState) -> bool:
    return state.successful_consumptions == 0 or state.consumed


def expired_grant_never_executes(state: ActionGrantState) -> bool:
    return not state.executed_after_expiry


def fmt_grant(state: ActionGrantState) -> str:
    inflight = ",".join(sorted(state.inflight)) or "none"
    return (
        f"grantClock={state.clock}, consumed={state.consumed}, inflight={inflight}, "
        f"successfulConsumptions={state.successful_consumptions}, "
        f"externalExecutions={state.external_executions}, executedAfterExpiry={state.executed_after_expiry}"
    )


# ── Invite expiry and capacity state machine ───────────────────────────────


DIRECT_INVITE_REQUESTS = ("direct-redeem-a", "direct-redeem-b")
APPROVAL_INVITE_REQUESTS = ("owner-approve-a", "owner-approve-b")
INVITE_REQUESTS = DIRECT_INVITE_REQUESTS + APPROVAL_INVITE_REQUESTS


@dataclass(frozen=True)
class InviteBoundaryState:
    clock: int
    use_count: int
    approval_status: str
    direct_consumed: int
    started: frozenset[str]
    inflight: frozenset[str]
    admission_ticks: tuple[int, ...]
    consumption_ticks: tuple[int, ...]


INVITE_INITIAL = InviteBoundaryState(
    clock=0,
    use_count=0,
    approval_status="none",
    direct_consumed=0,
    started=frozenset(),
    inflight=frozenset(),
    admission_ticks=(),
    consumption_ticks=(),
)


def _invite_time_open(clock: int, mutation: Mutation) -> bool:
    if mutation == "invite-expiry-comparison-lt":
        return clock <= INVITE_EXPIRY_TICK
    return clock < INVITE_EXPIRY_TICK


def _invite_capacity_open(state: InviteBoundaryState, mutation: Mutation) -> bool:
    return mutation == "invite-no-capacity-check" or state.use_count < INVITE_CAPACITY


def invite_steps(state: InviteBoundaryState, mutation: Mutation) -> Iterable[tuple[str, InviteBoundaryState]]:
    if state.clock < MAX_CLOCK_TICK:
        yield "invite clock advances one tick", replace(state, clock=state.clock + 1)

    if state.approval_status == "none" and _invite_time_open(state.clock, mutation):
        yield "joiner files the requires-approval invite redemption", replace(
            state,
            approval_status="pending",
            admission_ticks=state.admission_ticks + (state.clock,),
        )

    for request in INVITE_REQUESTS:
        if request in state.started:
            continue
        if request in APPROVAL_INVITE_REQUESTS and state.approval_status != "pending":
            continue
        yield f"{request} is sent against the invite", replace(
            state,
            started=state.started | {request},
            inflight=state.inflight | {request},
        )

    for request in sorted(state.inflight):
        remaining = state.inflight - {request}
        if request in DIRECT_INVITE_REQUESTS:
            if _invite_time_open(state.clock, mutation) and _invite_capacity_open(state, mutation):
                yield f"{request} wins the atomic invite capacity claim", replace(
                    state,
                    use_count=state.use_count + 1,
                    direct_consumed=state.direct_consumed + 1,
                    inflight=remaining,
                    admission_ticks=state.admission_ticks + (state.clock,),
                    consumption_ticks=state.consumption_ticks + (state.clock,),
                )
            else:
                yield f"{request} loses because the invite is expired, closed, or full", replace(
                    state,
                    inflight=remaining,
                )
            continue

        if state.approval_status != "pending":
            yield f"{request} finds the redemption already terminal", replace(state, inflight=remaining)
            continue
        if not _invite_time_open(state.clock, mutation):
            yield f"{request} reaches the exact-or-later expiry boundary and expires the redemption", replace(
                state,
                approval_status="expired",
                inflight=remaining,
            )
            continue
        if _invite_capacity_open(state, mutation):
            yield f"{request} atomically consumes invite capacity and approves the redemption", replace(
                state,
                use_count=state.use_count + 1,
                approval_status="consumed",
                inflight=remaining,
                consumption_ticks=state.consumption_ticks + (state.clock,),
            )
        else:
            yield f"{request} finds capacity exhausted and denies the pending redemption", replace(
                state,
                approval_status="denied",
                inflight=remaining,
            )


def expired_invite_never_enters_or_completes_redemption(state: InviteBoundaryState) -> bool:
    ticks = state.admission_ticks + state.consumption_ticks
    return all(tick < INVITE_EXPIRY_TICK for tick in ticks)


def invite_capacity_never_exceeds_one(state: InviteBoundaryState) -> bool:
    return state.use_count <= INVITE_CAPACITY


def fmt_invite(state: InviteBoundaryState) -> str:
    inflight = ",".join(sorted(state.inflight)) or "none"
    return (
        f"inviteClock={state.clock}, useCount={state.use_count}, approval={state.approval_status}, "
        f"directConsumed={state.direct_consumed}, inflight={inflight}, "
        f"admissionTicks={state.admission_ticks or 'none'}, consumptionTicks={state.consumption_ticks or 'none'}"
    )


# ── Harness registration ───────────────────────────────────────────────────


def _approval_check(model: str, invariant: str, mutation: Mutation, predicate):
    return bfs_check(
        model=model,
        invariant=invariant,
        initial=(APPROVAL_INITIAL,),
        successors=lambda state: approval_steps(state, mutation),
        holds=predicate,
    )


def _grant_check(model: str, invariant: str, mutation: Mutation, predicate):
    return bfs_check(
        model=model,
        invariant=invariant,
        initial=(GRANT_INITIAL,),
        successors=lambda state: grant_steps(state, mutation),
        holds=predicate,
    )


def _invite_check(model: str, invariant: str, mutation: Mutation, predicate):
    return bfs_check(
        model=model,
        invariant=invariant,
        initial=(INVITE_INITIAL,),
        successors=lambda state: invite_steps(state, mutation),
        holds=predicate,
    )


APPROVAL_SPECS = (
    (
        "approval-terminal-exclusion",
        "one approval never enters both approved and rejected terminal states",
        approval_has_no_contradictory_terminal,
    ),
    (
        "approval-terminal-single-write",
        "one approval has at most one winning terminal conditional update",
        approval_terminal_is_written_at_most_once,
    ),
)

GRANT_SPECS = (
    (
        "action-grant-single-external-execution",
        "one ActionGrant triggers at most one external execution",
        grant_triggers_at_most_one_external_execution,
    ),
    (
        "action-grant-consumption-record-durable",
        "a successful ActionGrant consumption never reopens the consumed record",
        consumed_grant_record_never_reopens,
    ),
    (
        "action-grant-expired-never-executes",
        "an expired ActionGrant never executes or revives",
        expired_grant_never_executes,
    ),
)

INVITE_SPECS = (
    (
        "invite-exact-expiry-no-redemption",
        "an invite at or past the exact expires_at boundary never enters or completes redemption",
        expired_invite_never_enters_or_completes_redemption,
    ),
    (
        "invite-capacity-single-winner",
        "concurrent invite redemption and approval paths never exceed capacity one",
        invite_capacity_never_exceeds_one,
    ),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [
            (_approval_check(model, invariant, "none", predicate), fmt_approval, "proved")
            for model, invariant, predicate in APPROVAL_SPECS
        ]
        checks.extend(
            (_grant_check(model, invariant, "none", predicate), fmt_grant, "proved")
            for model, invariant, predicate in GRANT_SPECS
        )
        checks.extend(
            (_invite_check(model, invariant, "none", predicate), fmt_invite, "proved")
            for model, invariant, predicate in INVITE_SPECS
        )
        return checks

    variants = (
        (
            "approval-terminal-exclusion/unconditional-write",
            "mutation removing the pending-row conditional write produces a contradictory-terminal witness",
            "approval-unconditional-write",
            approval_has_no_contradictory_terminal,
            "approval",
        ),
        (
            "approval-terminal-single-write/unconditional-write",
            "mutation removing the pending-row conditional write produces multiple winning terminal writes",
            "approval-unconditional-write",
            approval_terminal_is_written_at_most_once,
            "approval",
        ),
        (
            "action-grant-single-external-execution/no-consume-mark",
            "mutation omitting the consumption mark produces two external executions",
            "grant-no-consume-mark",
            grant_triggers_at_most_one_external_execution,
            "grant",
        ),
        (
            "action-grant-consumption-record-durable/no-consume-mark",
            "mutation omitting the consumption mark immediately reopens a consumed grant record",
            "grant-no-consume-mark",
            consumed_grant_record_never_reopens,
            "grant",
        ),
        (
            "action-grant-expired-never-executes/ignore-expiry",
            "mutation ignoring expiry produces an after-expiry execution witness",
            "grant-ignores-expiry",
            expired_grant_never_executes,
            "grant",
        ),
        (
            "invite-exact-expiry-no-redemption/expiry-comparison-lt",
            "mutation changing the expiry guard from <= to < admits the exact-boundary redemption witness",
            "invite-expiry-comparison-lt",
            expired_invite_never_enters_or_completes_redemption,
            "invite",
        ),
        (
            "invite-capacity-single-winner/no-capacity-check",
            "mutation removing the capacity predicate lets two redemptions consume one slot",
            "invite-no-capacity-check",
            invite_capacity_never_exceeds_one,
            "invite",
        ),
    )
    checks = []
    for model, invariant, mutation, predicate, family in variants:
        if family == "approval":
            result = _approval_check(model, invariant, mutation, predicate)
            formatter = fmt_approval
        elif family == "grant":
            result = _grant_check(model, invariant, mutation, predicate)
            formatter = fmt_grant
        else:
            result = _invite_check(model, invariant, mutation, predicate)
            formatter = fmt_invite
        checks.append((result, formatter, "counterexample"))
    return checks
