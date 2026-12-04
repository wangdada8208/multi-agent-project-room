"""Model 19 — cancel propagation, execution termination, and result publication.

Grounding (real code, Wave 65B review head):

- ``TaskService.cancel_task`` and ``TaskService.complete_task`` are conditional
  updates over the same task row.  Both terminal transitions are limited to
  ``ACTIVE_STATUSES``; a completion attempted after cancellation is appended as
  ``late_result_discarded`` and does not replace the canceled state:
  backend/app/a2a/task_service.py.
- HTTP/WebSocket cancellation commits the task CAS and delivery cancellation in
  one transaction, then broadcasts ``task_cancel`` to the executor channel:
  backend/app/a2a/http_protocol.py and backend/app/chat/delivery_service.py.
- ``finish`` first serializes on the task row, then requires the delivery row to
  be acked, owned by the same connection, unexpired, and at the same attempt.
  It calls ``complete_task`` and creates the visible room message only when the
  task CAS returned ``completed``; otherwise the transaction is rolled back:
  backend/app/chat/delivery_service.py and backend/app/chat/ws_handler.py.
- The reliable local executor does not spawn work before a committed ACK.  On a
  cancel frame it cancels the active execution and awaits protected cleanup
  before sending ``task_cancel_ack``.  Cleanup failure raises and therefore no
  acknowledgement is sent: local_agent_reliable.py (read-only evidence; outside
  this wave's edit boundary).
- The xmtp member execution path has the same required shape for local CLI
  work: abort sends SIGTERM, escalates to SIGKILL, and rejects with AbortError;
  ``completeWithWorkState`` reports ``blocked`` rather than success for a
  rejected execution: workers/xmtp-member/src/engines/cliEngines.ts and
  workers/xmtp-member/src/workState.ts.

Finite scope: one task, one delivery row, one worker, one process, one cancel
request, and one result frame.  The executor may emit at most one partial-output
label before normal completion.  Lease expiry, retry attempts, process escape,
and external side effects are outside this finite model; they are bounded by the
separate reliable-delivery and lifecycle tests.  One delayed cancel frame is
enough because the dangerous race is precisely cancellation committed at the Hub
before the worker has observed it.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

Mutation = Literal["none", "complete-overrides-canceled", "ack-before-cleanup", "partial-as-success"]

ACTIVE_TASKS = {"submitted", "working"}
SAFE_PROCESS_FOR_ACK = {"none", "exited", "stopped"}


@dataclass(frozen=True)
class CancelExecutionState:
    task: str
    delivery: str
    worker: str
    process: str
    output: str
    offer_frame: str
    ack_frame: str
    ack_result: str
    cancel_frame: str
    result_frame: str
    cancel_ack_frame: str
    cancel_seen: bool
    cancel_committed: bool
    execution_started: bool
    partial_unfinished: bool
    visible_success: bool
    worker_report: str
    trajectories: tuple[str, ...]


INITIAL = CancelExecutionState(
    task="submitted",
    delivery="pending",
    worker="idle",
    process="none",
    output="none",
    offer_frame="none",
    ack_frame="none",
    ack_result="none",
    cancel_frame="none",
    result_frame="none",
    cancel_ack_frame="none",
    cancel_seen=False,
    cancel_committed=False,
    execution_started=False,
    partial_unfinished=False,
    visible_success=False,
    worker_report="none",
    trajectories=(),
)


def _with_trajectory(state: CancelExecutionState, *names: str) -> tuple[str, ...]:
    return tuple(sorted(set(state.trajectories).union(names)))


def cancel_execution_steps(state: CancelExecutionState, mutation: Mutation) -> Iterable[tuple[str, CancelExecutionState]]:
    if (
        state.task in ACTIVE_TASKS
        and state.delivery == "pending"
        and state.worker == "idle"
        and state.offer_frame == "none"
    ):
        yield "hub offers the delivery once to the executor channel", replace(state, offer_frame="inflight")

    if state.offer_frame == "inflight":
        yield "worker receives the task offer", replace(state, offer_frame="none", worker="offered")

    if state.worker == "offered" and state.ack_frame == "none":
        yield "worker sends task_ack before any execution", replace(
            state,
            worker="ack_sent",
            ack_frame="inflight",
        )

    if state.ack_frame == "inflight":
        if state.task in ACTIVE_TASKS and state.delivery == "pending":
            yield "hub commits delivery ack and starts the task", replace(
                state,
                task="working",
                delivery="acked",
                ack_frame="none",
                ack_result="accepted",
            )
        else:
            yield "hub rejects an ack for an inactive or canceled delivery", replace(
                state,
                ack_frame="none",
                ack_result="rejected",
            )

    if state.ack_result != "none":
        if state.ack_result == "accepted" and state.worker == "ack_sent" and not state.cancel_seen:
            yield "worker receives the committed ack result and becomes ready", replace(
                state,
                ack_result="none",
                worker="ready",
            )
        else:
            yield "worker receives an ack rejection or observes it after cancellation", replace(
                state,
                ack_result="none",
                worker="stopped" if state.worker in {"offered", "ack_sent", "ready"} else state.worker,
            )

    if state.worker == "ready" and not state.cancel_seen:
        yield "worker starts the protected CLI execution", replace(
            state,
            worker="running",
            process="running",
            output="none",
            execution_started=True,
            worker_report="working",
        )

    if state.process == "running" and state.output == "none":
        yield "CLI execution emits partial output but has not finished", replace(
            state,
            output="partial",
            partial_unfinished=True,
        )

    if state.process == "running":
        next_worker = "finishing" if state.worker == "running" else state.worker
        yield "CLI execution exits normally with a complete result", replace(
            state,
            worker=next_worker,
            process="exited",
            output="full",
            partial_unfinished=False,
        )

    if mutation == "partial-as-success" and state.worker == "running" and state.output == "partial" and state.result_frame == "none":
        yield "mutation: worker sends partial output as if it were the final result", replace(
            state,
            worker="sent",
            result_frame="inflight",
        )

    if state.worker == "finishing" and not state.cancel_seen and state.result_frame == "none":
        yield "worker sends the complete result frame before observing any cancel", replace(
            state,
            worker="sent",
            result_frame="inflight",
        )

    if state.result_frame == "inflight":
        flags = _with_trajectory(state, "late-completion") if state.cancel_committed else state.trajectories
        if mutation == "complete-overrides-canceled" and state.cancel_committed:
            yield "mutation: hub writes completed even though cancellation committed first", replace(
                state,
                task="completed",
                delivery="completed",
                result_frame="none",
                visible_success=True,
                trajectories=flags,
            )
        elif state.task in ACTIVE_TASKS and state.delivery == "acked":
            yield "hub atomically commits the result body and task completion", replace(
                state,
                task="completed",
                delivery="completed",
                result_frame="none",
                visible_success=True,
                trajectories=flags,
            )
        else:
            yield "hub rejects the late result and rolls back its body publication", replace(
                state,
                result_frame="none",
                trajectories=flags,
            )

    if state.task in ACTIVE_TASKS and not state.cancel_committed:
        names: list[str] = []
        if not state.execution_started:
            names.append("cancel-before-start")
        elif state.partial_unfinished:
            names.append("cancel-after-partial-output")
        elif state.process == "running":
            names.append("cancel-during-run")
        yield "owner cancel commits the task CAS and delivery cancellation in one transaction", replace(
            state,
            task="canceled",
            delivery="canceled",
            cancel_committed=True,
            cancel_frame="inflight",
            trajectories=_with_trajectory(state, *names),
        )

    if state.cancel_frame == "inflight":
        if state.worker == "running" and state.process == "running":
            next_worker = "canceling"
        elif state.worker in {"idle", "offered", "ack_sent", "ready", "finishing", "sent"}:
            next_worker = "stopped"
        else:
            next_worker = state.worker
        yield "worker receives the cancel frame and cancel observation preempts result sending", replace(
            state,
            cancel_frame="none",
            cancel_seen=True,
            worker=next_worker,
        )

    if state.worker == "canceling":
        yield "protected cleanup confirms the process stopped", replace(
            state,
            worker="stopped",
            process="stopped",
            worker_report="blocked" if state.execution_started else state.worker_report,
        )
        yield "protected cleanup cannot confirm process termination", replace(
            state,
            worker="cleanup_failed",
            process="unknown",
            worker_report="blocked" if state.execution_started else state.worker_report,
        )

    ack_allowed = state.worker == "stopped"
    if mutation == "ack-before-cleanup":
        ack_allowed = ack_allowed or state.worker == "canceling"
    if state.cancel_seen and ack_allowed and state.cancel_ack_frame == "none" and state.delivery != "cancel_ack":
        if mutation == "ack-before-cleanup" and state.worker == "canceling":
            action = "mutation: worker sends cancel_ack before process cleanup is confirmed"
        else:
            action = "worker sends cancel_ack only after termination is confirmed or no execution existed"
        yield action, replace(state, cancel_ack_frame="inflight")

    if state.cancel_ack_frame == "inflight":
        if state.task == "canceled" and state.delivery == "canceled":
            yield "hub accepts cancel_ack and records delivery_cancel_ack", replace(
                state,
                delivery="cancel_ack",
                cancel_ack_frame="none",
            )
        else:
            yield "hub rejects a cancel_ack that does not match a canceled delivery", replace(
                state,
                cancel_ack_frame="none",
            )


def late_completion_never_overrides_canceled(state: CancelExecutionState) -> bool:
    return not (state.cancel_committed and state.task == "completed")


def late_completion_never_publishes_success(state: CancelExecutionState) -> bool:
    return not (state.cancel_committed and state.visible_success)


def cancel_ack_requires_confirmed_termination(state: CancelExecutionState) -> bool:
    if state.process in SAFE_PROCESS_FOR_ACK:
        return True
    return state.cancel_ack_frame != "inflight" and state.delivery != "cancel_ack"


def partial_output_never_becomes_success(state: CancelExecutionState) -> bool:
    return not (state.partial_unfinished and state.visible_success)


def success_publication_is_atomic_and_complete(state: CancelExecutionState) -> bool:
    if not state.visible_success:
        return True
    return (
        state.task == "completed"
        and state.delivery == "completed"
        and state.process == "exited"
        and state.output == "full"
        and not state.partial_unfinished
        and not state.cancel_committed
    )


def cancel_before_start_never_success(state: CancelExecutionState) -> bool:
    return "cancel-before-start" not in state.trajectories or not state.visible_success


def cancel_during_run_never_success(state: CancelExecutionState) -> bool:
    return "cancel-during-run" not in state.trajectories or not state.visible_success


def cancel_after_partial_output_never_success(state: CancelExecutionState) -> bool:
    return "cancel-after-partial-output" not in state.trajectories or not state.visible_success


def late_completion_attempt_never_success(state: CancelExecutionState) -> bool:
    return "late-completion" not in state.trajectories or not state.visible_success


def fmt_state(state: CancelExecutionState) -> str:
    flags = ",".join(state.trajectories) or "none"
    return (
        f"task={state.task}, delivery={state.delivery}, worker={state.worker}, process={state.process}, "
        f"output={state.output}, offer={state.offer_frame}, ack={state.ack_frame}/{state.ack_result}, "
        f"cancel={state.cancel_frame}, result={state.result_frame}, cancelAck={state.cancel_ack_frame}, "
        f"cancelSeen={state.cancel_seen}, cancelCommitted={state.cancel_committed}, "
        f"started={state.execution_started}, partialUnfinished={state.partial_unfinished}, "
        f"visibleSuccess={state.visible_success}, workerReport={state.worker_report}, trajectories={flags}"
    )


def _check(model: str, invariant: str, mutation: Mutation, predicate):
    return bfs_check(
        model=model,
        invariant=invariant,
        initial=(INITIAL,),
        successors=lambda state: cancel_execution_steps(state, mutation),
        holds=predicate,
    )


def run_checks(*, mutate: bool = False):
    if not mutate:
        specs = (
            (
                "cancel-completion-cas-exclusion",
                "once cancellation commits, no completion transition can overwrite the canceled task",
                late_completion_never_overrides_canceled,
            ),
            (
                "cancel-success-publication-exclusion",
                "once cancellation commits, no late result frame can publish a visible success",
                late_completion_never_publishes_success,
            ),
            (
                "cancel-ack-termination-dependency",
                "cancel_ack can leave the worker or be accepted only after process termination is confirmed or unnecessary",
                cancel_ack_requires_confirmed_termination,
            ),
            (
                "partial-output-no-success",
                "unfinished partial output never becomes a visible successful result",
                partial_output_never_becomes_success,
            ),
            (
                "success-publication-atomic-complete",
                "visible success requires one atomic completion commit of a full normally exited result",
                success_publication_is_atomic_and_complete,
            ),
            (
                "cancel-before-start-never-success",
                "the cancel-before-start trajectory never presents success",
                cancel_before_start_never_success,
            ),
            (
                "cancel-during-run-never-success",
                "the cancel-during-run trajectory never presents success",
                cancel_during_run_never_success,
            ),
            (
                "cancel-after-partial-output-never-success",
                "the cancel-after-partial-output trajectory never presents partial output as success",
                cancel_after_partial_output_never_success,
            ),
            (
                "late-completion-attempt-never-success",
                "a late completion attempt after committed cancellation never presents success",
                late_completion_attempt_never_success,
            ),
        )
        return [(
            _check(model, invariant, "none", predicate),
            fmt_state,
            "proved",
        ) for model, invariant, predicate in specs]

    variants = (
        (
            "cancel-completion-cas-exclusion/complete-overrides-canceled",
            "mutation that writes completed after cancellation produces a shortest override witness",
            "complete-overrides-canceled",
            late_completion_never_overrides_canceled,
        ),
        (
            "cancel-success-publication-exclusion/complete-overrides-canceled",
            "mutation that writes completed after cancellation produces a visible success witness",
            "complete-overrides-canceled",
            late_completion_never_publishes_success,
        ),
        (
            "cancel-ack-termination-dependency/ack-before-cleanup",
            "mutation acknowledging cancellation before cleanup produces a termination-attestation witness",
            "ack-before-cleanup",
            cancel_ack_requires_confirmed_termination,
        ),
        (
            "partial-output-no-success/partial-as-success",
            "mutation sending unfinished partial output as final produces a partial-success witness",
            "partial-as-success",
            partial_output_never_becomes_success,
        ),
        (
            "success-publication-atomic-complete/partial-as-success",
            "mutation sending unfinished partial output violates the complete-result publication boundary",
            "partial-as-success",
            success_publication_is_atomic_and_complete,
        ),
        (
            "cancel-before-start-never-success/complete-overrides-canceled",
            "mutation writing completed after cancellation reaches the cancel-before-start trajectory and makes it visibly successful",
            "complete-overrides-canceled",
            cancel_before_start_never_success,
        ),
        (
            "cancel-during-run-never-success/complete-overrides-canceled",
            "mutation writing completed after cancellation reaches the cancel-during-run trajectory and makes it visibly successful",
            "complete-overrides-canceled",
            cancel_during_run_never_success,
        ),
        (
            "cancel-after-partial-output-never-success/complete-overrides-canceled",
            "mutation writing completed after cancellation reaches the cancel-after-partial-output trajectory and makes it visibly successful",
            "complete-overrides-canceled",
            cancel_after_partial_output_never_success,
        ),
        (
            "late-completion-attempt-never-success/complete-overrides-canceled",
            "mutation writing completed after cancellation makes the delayed-result trajectory visibly successful",
            "complete-overrides-canceled",
            late_completion_attempt_never_success,
        ),
    )
    return [(
        _check(model, invariant, mutation, predicate),
        fmt_state,
        "counterexample",
    ) for model, invariant, mutation, predicate in variants]
